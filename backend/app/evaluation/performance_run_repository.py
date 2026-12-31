"""Owner-scoped durable performance dispatch ledger; contains no transport code."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import math
import secrets
import time
from collections import Counter
from collections.abc import Mapping
from datetime import datetime
from uuid import uuid4

from devpilot.qa_json_binding import QAJSONBinding
from sqlalchemy import case, func, insert, null, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.evaluation import tables as t
from app.evaluation.datasets import QASample, dataset_hash
from app.evaluation.performance_metrics import build_metrics_envelope, summarize_performance_dispatches
from app.evaluation.performance_scenario_repository import PerformanceScenarioRepository
from app.evaluation.performance_scenarios import PerformanceProfile, build_case_manifest
from app.evaluation.plan_repository import PlanRepository
from app.evaluation.plan_snapshots import resolve_plan_snapshots
from app.evaluation.qa_artifact_store import ResponseArtifactStore
from app.evaluation.qa_evidence import EvidenceAccessCreate
from app.evaluation.references import input_snapshot_hash
from app.evaluation.registry import fingerprint
from app.evaluation.repository import Conflict, EvaluationRepository, NotFound, now
from app.evaluation.request_protection import RequestProtectionError
from app.evaluation.request_version_repository import RequestVersionRepository


def _verify_v2_pinned_inputs_and_render_requests(sample_rows, case_order, expected_input_hash, binding, frozen, manifest, profile):
    """Verify immutable v2 input rows and render requests without touching v1 gold storage."""
    try:
        samples = [QASample.model_validate(dict(row)) for row in sample_rows]
    except (TypeError, ValueError):
        raise ValueError from None
    if not samples or [sample.sample_id for sample in samples] != case_order or input_snapshot_hash(samples) != expected_input_hash:
        raise ValueError
    inputs = {sample.sample_id: sample.input for sample in samples}
    requests = {case_id: binding.render(frozen, inputs[case_id]) for case_id in case_order}
    for request in requests.values():
        if len(request.body.encode("utf-8")) > profile.max_request_bytes:
            raise ValueError
    expanded_bytes = sum(len(requests[entry["case_id"]].body.encode("utf-8")) for entry in manifest)
    if expanded_bytes > profile.max_total_bytes:
        raise ValueError
    return requests


def _verify_frozen_dataset_and_render_requests(dataset, sample_rows, reference_rows, case_order, expected_dataset_hash, binding, frozen, manifest, profile):
    """Run bounded but CPU-heavy frozen input verification and rendering off-loop."""
    expected_by_id = {row["sample_id"]: row["expected"] for row in reference_rows}
    inputs = {row["sample_id"]: row["input"] for row in sample_rows}
    if len(sample_rows) != dataset["sample_count"] or list(inputs) != case_order or not set(expected_by_id).issubset(inputs):
        raise ValueError
    integrity_samples = [QASample.model_validate({**dict(row), "expected": expected_by_id.get(row["sample_id"])}) for row in sample_rows]
    if dataset_hash(dataset["source"], dataset["purpose"], integrity_samples) != expected_dataset_hash:
        raise ValueError

    requests = {case_id: binding.render(frozen, value) for case_id, value in inputs.items()}
    for request in requests.values():
        if len(request.body.encode("utf-8")) > profile.max_request_bytes:
            raise ValueError
    expanded_bytes = sum(len(requests[entry["case_id"]].body.encode("utf-8")) for entry in manifest)
    if expanded_bytes > profile.max_total_bytes:
        raise ValueError
    return requests


class ExecutionSnapshotInvalid(Conflict):
    """Frozen inputs failed integrity checks before any dispatch could start."""


_TERMINAL = {"succeeded", "failed", "timeout", "unknown", "not_dispatched"}
_RUN_STATES = ("pending", "dispatched", "succeeded", "failed", "timeout", "unknown", "not_dispatched")


def _bounded_int(value, *, minimum=0, maximum=1_048_576):
    if type(value) is not int or not minimum <= value <= maximum:
        raise Conflict
    return value


def _hash_or_none(value):
    if value is None:
        return None
    if type(value) is not str or len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
        raise Conflict
    return value


def _scenario_run_definition(definition, matrix_slot_id):
    if matrix_slot_id is None:
        if "matrix" in definition:
            raise ValueError
        profile = PerformanceProfile.model_validate(definition["profile"])
        manifest = definition["manifest"]
    else:
        matrix = definition["matrix"]
        slot = next(item for item in matrix["slots"] if item["slot_id"] == matrix_slot_id)
        profile = PerformanceProfile.model_validate(matrix["profiles"][slot["step"]])
        if fingerprint(profile.model_dump(mode="json")) != slot["profile_hash"]:
            raise ValueError
        manifest = build_case_manifest(
            definition["case_order"],
            warmup_count=profile.warmup_request_count,
            measured_count=profile.measured_request_count,
        )
    expected_manifest = build_case_manifest(
        definition["case_order"],
        warmup_count=profile.warmup_request_count,
        measured_count=profile.measured_request_count,
    )
    if manifest != expected_manifest:
        raise ValueError
    return profile, manifest


class PerformanceRunRepository(EvaluationRepository):
    _MAX_RUN_POPULATION = 11_000
    _MAX_CAPTURED_RESPONSE_BYTES = 1_048_576
    _MAX_OBSERVED_RESPONSE_BYTES = 10_000_001

    def __init__(self, sf, *, response_artifact_store=None, request_protection=None):
        super().__init__(sf)
        self.response_artifact_store = response_artifact_store
        self.request_protection = request_protection

    def _response_artifact_store(self):
        return self.response_artifact_store if self.response_artifact_store is not None else ResponseArtifactStore.from_environment()

    @classmethod
    def _capture_response(cls, *, status, body, response_status, response_bytes, response_hash, content_type, content_encoding):
        body_was_provided = body is not None
        if body is None:
            body = b""
        if (
            type(body) is not bytes
            or len(body) > cls._MAX_CAPTURED_RESPONSE_BYTES
            or (status is not None and type(status) is not str)
            or (content_type is not None and (type(content_type) is not str or not 1 <= len(content_type) <= 127))
            or (content_encoding is not None and (type(content_encoding) is not str or content_encoding not in {"identity", "gzip", "deflate", "br", "zstd", "compress", "other"}))
        ):
            raise Conflict
        if status is None:
            status = "complete" if body_was_provided else ("policy_skipped" if response_status is not None or response_bytes not in (None, 0) or response_hash is not None else "not_received")
        if status in {"not_received", "policy_skipped"}:
            if body:
                raise Conflict
            observed = response_bytes or 0
            if type(observed) is not int or not 0 <= observed <= cls._MAX_OBSERVED_RESPONSE_BYTES:
                raise Conflict
            if status == "not_received" and (response_status is not None or response_hash is not None or observed != 0 or content_type is not None or content_encoding is not None):
                raise Conflict
            if status == "policy_skipped" and response_status is None:
                raise Conflict
            return status, body, "none", None, observed, content_type, content_encoding
        if status not in {"complete", "partial", "truncated"}:
            raise Conflict
        digest = hashlib.sha256(body).hexdigest()
        observed = len(body) if response_bytes is None else response_bytes
        scope = "full" if status == "complete" else "prefix"
        if (
            type(response_status) is not int
            or not 100 <= response_status <= 599
            or type(observed) is not int
            or not len(body) <= observed <= cls._MAX_OBSERVED_RESPONSE_BYTES
            or (status == "complete" and observed != len(body))
            or (status == "truncated" and observed <= len(body))
            or (status == "complete" and response_hash not in (None, digest))
        ):
            raise Conflict
        return status, body, scope, digest, observed, content_type, content_encoding

    async def create_run(self, owner, project_id, scenario_id, expected_scenario_hash, *, confirmed, run_id=None, matrix_slot_id=None):
        if confirmed is not True or type(expected_scenario_hash) is not str or len(expected_scenario_hash) != 64:
            raise Conflict
        if run_id is None:
            run_id = uuid4().hex
        elif type(run_id) is not str or len(run_id) != 32 or any(char not in "0123456789abcdef" for char in run_id):
            raise Conflict
        if matrix_slot_id is not None and (type(matrix_slot_id) is not str or len(matrix_slot_id) != 64 or any(char not in "0123456789abcdef" for char in matrix_slot_id)):
            raise Conflict
        created_at = now()
        async with self.sf.begin() as session:
            await self._project(session, owner, project_id)
            scenario_row = (
                (
                    await session.execute(
                        select(t.performance_scenarios).where(
                            t.performance_scenarios.c.project_id == project_id,
                            t.performance_scenarios.c.id == scenario_id,
                        )
                    )
                )
                .mappings()
                .first()
            )
            if scenario_row is None:
                raise NotFound
            scenario = PerformanceScenarioRepository._public(dict(scenario_row))
            if not hmac.compare_digest(scenario["definition_hash"], expected_scenario_hash):
                raise Conflict
            definition = scenario["definition"]
            if definition.get("schema") == "devpilot-performance-scenario.v2":
                plan_row = (
                    (
                        await session.execute(
                            select(t.plans).where(
                                t.plans.c.project_id == project_id,
                                t.plans.c.id == definition.get("plan_id"),
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                if plan_row is None:
                    raise Conflict
                plan = PlanRepository._public_plan(dict(plan_row))
                plan_definition = plan["definition"]
                if (
                    plan["definition_hash"] != definition.get("plan_hash")
                    or plan_definition.get("input_revision_id") != definition.get("input_revision_id")
                    or plan_definition.get("input_hash") != definition.get("input_hash")
                    or plan_definition.get("reference_set_id") != definition.get("reference_set_id")
                    or plan_definition.get("reference_set_revision") != definition.get("reference_set_revision")
                    or plan_definition.get("reference_set_hash") != definition.get("reference_set_hash")
                ):
                    raise Conflict
                resolved = await resolve_plan_snapshots(session, project_id, plan_definition)
                if resolved is None or list(resolved["input_sample_ids"]) != definition.get("case_order"):
                    raise Conflict
            try:
                profile, manifest = _scenario_run_definition(definition, matrix_slot_id)
                if not 1 <= len(manifest) <= self._MAX_RUN_POPULATION:
                    raise ValueError
            except (KeyError, StopIteration, TypeError, ValueError):
                raise Conflict from None
            profile_hash = fingerprint(profile.model_dump(mode="json"))
            manifest_hash = fingerprint(manifest)
            row = {
                "id": run_id,
                "project_id": project_id,
                "scenario_id": scenario_id,
                "matrix_slot_id": matrix_slot_id,
                "owner_id": owner,
                "scenario_hash": scenario["definition_hash"],
                "profile_hash": profile_hash,
                "manifest_hash": manifest_hash,
                "population_count": len(manifest),
                "status": "created",
                "window_start_ns": None,
                "window_end_ns": None,
                "created_at": created_at,
                "finished_at": None,
            }
            try:
                await session.execute(insert(t.performance_runs).values(**row))
            except IntegrityError:
                if matrix_slot_id is not None:
                    raise Conflict from None
                raise
            dispatches = [
                {
                    "id": uuid4().hex,
                    "project_id": project_id,
                    "run_id": run_id,
                    **entry,
                    "dispatch_id": uuid4().hex,
                    "state": "pending",
                    "lease_worker_id": None,
                    "lease_epoch": 0,
                    "lease_expires_at_ms": None,
                    "created_at": created_at,
                }
                for entry in manifest
            ]
            await session.execute(insert(t.performance_dispatches), dispatches)
            await self._append_audit(
                session,
                project_id,
                run_id,
                owner,
                "run_created",
                {"scenario_hash": row["scenario_hash"], "manifest_hash": manifest_hash, "population_count": len(manifest), "matrix_slot_id": matrix_slot_id},
            )
        return await self.get_run(owner, project_id, run_id)

    async def admit_run(self, owner, project_id, run_id, *, confirmed):
        """Durably authorize a frozen run without claiming or sending a dispatch."""
        if confirmed is not True:
            raise Conflict
        async with self.sf.begin() as session:
            run = await self._run(session, owner, project_id, run_id, lock=True)
            if run["status"] == "running":
                pass
            elif run["status"] != "created":
                raise Conflict
            else:
                scenario_row = (
                    (
                        await session.execute(
                            select(t.performance_scenarios).where(
                                t.performance_scenarios.c.project_id == project_id,
                                t.performance_scenarios.c.id == run["scenario_id"],
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                if scenario_row is None:
                    raise Conflict
                scenario = PerformanceScenarioRepository._public(dict(scenario_row))
                if not hmac.compare_digest(scenario["definition_hash"], run["scenario_hash"]):
                    raise Conflict
                definition = scenario["definition"]
                try:
                    profile, manifest = _scenario_run_definition(definition, run["matrix_slot_id"])
                    expected_manifest = build_case_manifest(
                        definition["case_order"],
                        warmup_count=profile.warmup_request_count,
                        measured_count=profile.measured_request_count,
                    )
                    if manifest != expected_manifest or len(manifest) != run["population_count"] or fingerprint(profile.model_dump(mode="json")) != run["profile_hash"] or fingerprint(manifest) != run["manifest_hash"]:
                        raise ValueError
                except (KeyError, StopIteration, TypeError, ValueError):
                    raise Conflict from None
                await session.execute(
                    update(t.performance_runs)
                    .where(
                        t.performance_runs.c.project_id == project_id,
                        t.performance_runs.c.id == run_id,
                        t.performance_runs.c.status == "created",
                    )
                    .values(status="running")
                )
                await self._append_audit(
                    session,
                    project_id,
                    run_id,
                    owner,
                    "run_admitted",
                    {
                        "admission_version": "performance-admission.v1",
                        "profile_hash": run["profile_hash"],
                        "manifest_hash": run["manifest_hash"],
                        "population_count": run["population_count"],
                    },
                )
        return await self.get_run(owner, project_id, run_id)

    async def mark_synthetic_execution(self, owner, project_id, run_id):
        """Irreversibly label an admitted run synthetic before its first dispatch."""
        async with self.sf.begin() as session:
            run = await self._run(session, owner, project_id, run_id, lock=True)
            if run["status"] != "running":
                raise Conflict
            if run["execution_mode"] == "synthetic_only":
                return
            if run["execution_mode"] != "target":
                raise Conflict
            pending = (
                await session.execute(
                    select(func.count())
                    .select_from(t.performance_dispatches)
                    .where(
                        t.performance_dispatches.c.project_id == project_id,
                        t.performance_dispatches.c.run_id == run_id,
                        t.performance_dispatches.c.state != "pending",
                    )
                )
            ).scalar_one()
            if pending:
                raise Conflict
            await session.execute(update(t.performance_runs).where(t.performance_runs.c.project_id == project_id, t.performance_runs.c.id == run_id, t.performance_runs.c.execution_mode == "target").values(execution_mode="synthetic_only"))
            await self._append_audit(session, project_id, run_id, owner, "synthetic_mode_selected", {"execution_mode": "synthetic_only"})

    async def get_execution_snapshot(self, owner, project_id, run_id):
        """Return verified frozen inputs and private rendered bodies for synthetic dispatch."""
        return await self._get_execution_snapshot(owner, project_id, run_id, required_status="running")

    async def get_workload_preflight(self, owner, project_id, run_id, *, confirmed):
        """Explicitly authorize sensitive opening, then verify a created workload without dispatching it."""
        if confirmed is not True:
            raise Conflict
        snapshot = await self._get_execution_snapshot(owner, project_id, run_id, required_status="created", lock_run=True)
        requests = snapshot["requests"]
        rendered_request_bytes = sum(len(requests[entry["case_id"]].body.encode("utf-8")) for entry in snapshot["manifest"])
        return {
            "run_id": snapshot["run_id"],
            "matrix_slot_id": snapshot["matrix_slot_id"],
            "scenario_hash": snapshot["scenario_hash"],
            "profile_hash": snapshot["profile_hash"],
            "manifest_hash": snapshot["manifest_hash"],
            "unique_rendered_request_count": len(requests),
            "expanded_request_count": len(snapshot["manifest"]),
            "rendered_request_bytes": rendered_request_bytes,
            "scope": "local_render_only",
            "target_contacted": False,
            "execution_authorized": False,
            "admission_changed": False,
            "dispatches_written": False,
        }

    async def _get_execution_snapshot(self, owner, project_id, run_id, *, required_status, lock_run=False):
        async with self.sf.begin() as session:
            run = await self._run(session, owner, project_id, run_id, lock=lock_run)
            if run["status"] != required_status:
                raise Conflict
            scenario_row = (
                (
                    await session.execute(
                        select(t.performance_scenarios).where(
                            t.performance_scenarios.c.project_id == project_id,
                            t.performance_scenarios.c.id == run["scenario_id"],
                        )
                    )
                )
                .mappings()
                .first()
            )
            try:
                if scenario_row is None:
                    raise ValueError
                scenario = PerformanceScenarioRepository._public(dict(scenario_row))
                if not hmac.compare_digest(scenario["definition_hash"], run["scenario_hash"]):
                    raise ValueError
                definition = scenario["definition"]
                profile, manifest = _scenario_run_definition(definition, run["matrix_slot_id"])
                expected_manifest = build_case_manifest(
                    definition["case_order"],
                    warmup_count=profile.warmup_request_count,
                    measured_count=profile.measured_request_count,
                )
                if manifest != expected_manifest or len(manifest) != run["population_count"] or fingerprint(profile.model_dump(mode="json")) != run["profile_hash"] or fingerprint(manifest) != run["manifest_hash"]:
                    raise ValueError

                plan_row = (
                    (
                        await session.execute(
                            select(t.plans).where(
                                t.plans.c.project_id == project_id,
                                t.plans.c.id == definition["plan_id"],
                                t.plans.c.component_id == definition["component_id"],
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                if plan_row is None:
                    raise ValueError
                plan = PlanRepository._public_plan(dict(plan_row))
                plan_definition = plan["definition"]
                if (
                    not hmac.compare_digest(plan["definition_hash"], definition["plan_hash"])
                    or plan["dataset_id"] != definition["dataset_id"]
                    or plan["component_id"] != definition["component_id"]
                    or plan_definition["dataset_revision"] != definition["dataset_revision"]
                    or plan_definition["dataset_hash"] != definition["dataset_hash"]
                    or plan_definition["limits"]["mode"] != "performance"
                    or plan_definition["limits"]["request_count"] != profile.measured_request_count
                ):
                    raise ValueError

                is_v2 = plan_definition.get("input_revision_id") is not None
                if is_v2:
                    for key in ("input_revision_id", "input_hash", "reference_set_id", "reference_set_revision", "reference_set_hash"):
                        if definition.get(key) != plan_definition.get(key):
                            raise ValueError
                    resolved = await resolve_plan_snapshots(session, project_id, plan_definition)
                    if resolved is None or list(resolved["input_sample_ids"]) != definition["case_order"]:
                        raise ValueError
                    sample_rows = resolved["input_samples"]
                    reference_rows = []
                    dataset = {"sample_count": len(sample_rows)}
                else:
                    dataset = (
                        (
                            await session.execute(
                                select(t.datasets).where(
                                    t.datasets.c.project_id == project_id,
                                    t.datasets.c.id == definition["dataset_id"],
                                )
                            )
                        )
                        .mappings()
                        .first()
                    )
                    if dataset is None or dataset["status"] != "frozen" or dataset["revision"] != definition["dataset_revision"] or dataset["content_hash"] != definition["dataset_hash"]:
                        raise ValueError
                    sample_rows = (
                        (
                            await session.execute(
                                select(
                                    t.samples.c.sample_id,
                                    t.samples.c.input,
                                    t.samples.c.source_ref,
                                    t.samples.c.slice_tag,
                                )
                                .where(t.samples.c.dataset_id == definition["dataset_id"])
                                .order_by(t.samples.c.sample_id)
                            )
                        )
                        .mappings()
                        .all()
                    )
                    reference_rows = (await session.execute(select(t.references.c.sample_id, t.references.c.expected).where(t.references.c.dataset_id == definition["dataset_id"]).order_by(t.references.c.sample_id))).mappings().all()

                version_row = (
                    (
                        await session.execute(
                            select(t.request_versions).where(
                                t.request_versions.c.project_id == project_id,
                                t.request_versions.c.component_id == definition["component_id"],
                                t.request_versions.c.id == plan["request_version_id"],
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                if version_row is None or version_row["protected_hash"] != plan_definition["request_protected_hash"]:
                    raise ValueError
                request_versions = RequestVersionRepository(self.sf, protection=self.request_protection)
                frozen = await request_versions._open_request_row(session, owner, dict(version_row))
                if frozen.template.fingerprint != plan_definition["request_template_fingerprint"]:
                    raise ValueError
                binding = QAJSONBinding.from_dict(plan_definition["binding"])
                if is_v2:
                    requests = await asyncio.to_thread(
                        _verify_v2_pinned_inputs_and_render_requests,
                        sample_rows,
                        definition["case_order"],
                        definition["input_hash"],
                        binding,
                        frozen,
                        manifest,
                        profile,
                    )
                else:
                    requests = await asyncio.to_thread(
                        _verify_frozen_dataset_and_render_requests,
                        dict(dataset),
                        sample_rows,
                        reference_rows,
                        definition["case_order"],
                        definition["dataset_hash"],
                        binding,
                        frozen,
                        manifest,
                        profile,
                    )
            except (KeyError, StopIteration, TypeError, ValueError, Conflict, RequestProtectionError):
                raise ExecutionSnapshotInvalid from None
            return {
                "run_id": run_id,
                "matrix_slot_id": run["matrix_slot_id"],
                "scenario_hash": run["scenario_hash"],
                "profile_hash": run["profile_hash"],
                "manifest_hash": run["manifest_hash"],
                "profile": profile,
                "manifest": [dict(entry) for entry in manifest],
                "requests": requests,
            }

    async def _run(self, session, owner, project_id, run_id, *, lock=False):
        statement = select(t.performance_runs).where(
            t.performance_runs.c.project_id == project_id,
            t.performance_runs.c.id == run_id,
            t.performance_runs.c.owner_id == owner,
        )
        if lock:
            statement = statement.with_for_update()
        row = (await session.execute(statement)).mappings().first()
        if row is None:
            raise NotFound
        return dict(row)

    async def _append_audit(self, session, project_id, run_id, actor, action, details):
        sequence = (await session.execute(select(func.coalesce(func.max(t.performance_run_audit.c.sequence), 0) + 1).where(t.performance_run_audit.c.run_id == run_id))).scalar_one()
        await session.execute(
            insert(t.performance_run_audit).values(
                project_id=project_id,
                run_id=run_id,
                sequence=sequence,
                actor=actor,
                action=action,
                details=details,
                created_at=now(),
            )
        )

    @staticmethod
    def _worker_id(value):
        if type(value) is not str or not 1 <= len(value) <= 64:
            raise Conflict
        return value

    @staticmethod
    def _lease_epoch(value):
        if type(value) is not int or isinstance(value, bool) or not 1 <= value <= 2_147_483_647:
            raise Conflict
        return value

    async def request_cancel(self, owner, project_id, run_id, *, confirmed):
        """Persist one owner-scoped cancellation request for an admitted run."""
        if confirmed is not True:
            raise Conflict
        async with self.sf.begin() as session:
            run = await self._run(session, owner, project_id, run_id, lock=True)
            if run["status"] == "cancel_requested":
                pass
            elif run["status"] != "running":
                raise Conflict
            else:
                changed = await session.execute(
                    update(t.performance_runs)
                    .where(
                        t.performance_runs.c.project_id == project_id,
                        t.performance_runs.c.id == run_id,
                        t.performance_runs.c.owner_id == owner,
                        t.performance_runs.c.status == "running",
                    )
                    .values(status="cancel_requested")
                )
                if changed.rowcount != 1:
                    raise Conflict
                await self._append_audit(session, project_id, run_id, owner, "run_cancel_requested", {})
        return await self.get_run(owner, project_id, run_id)

    async def cancellation_requested(self, owner, project_id, run_id):
        """Read the durable stop fence without changing run state."""
        async with self.sf() as session:
            run = await self._run(session, owner, project_id, run_id)
            return run["status"] == "cancel_requested"

    async def claim_dispatch(self, owner, project_id, run_id, ordinal, *, worker_id, lease_expires_at_ms):
        """Atomically lease one pending ordinal; claiming never means transport started."""
        _bounded_int(ordinal, maximum=10_999)
        worker_id = self._worker_id(worker_id)
        _bounded_int(lease_expires_at_ms, minimum=1, maximum=2_534_023_007_99000)
        now_ms = int(time.time() * 1000)
        if lease_expires_at_ms <= now_ms:
            raise Conflict
        async with self.sf.begin() as session:
            # Do the conditional write before any read in this transaction.  This
            # is a real serialization point on PostgreSQL and on SQLite, where
            # SELECT ... FOR UPDATE is only advisory.  A concurrent claimant can
            # therefore never both observe epoch N and publish epoch N+1.
            eligible = or_(
                t.performance_dispatches.c.lease_worker_id.is_(None),
                t.performance_dispatches.c.lease_expires_at_ms.is_(None),
                t.performance_dispatches.c.lease_expires_at_ms <= now_ms,
                t.performance_dispatches.c.lease_worker_id == worker_id,
            )
            active_same_worker = (t.performance_dispatches.c.lease_worker_id == worker_id) & (t.performance_dispatches.c.lease_expires_at_ms > now_ms)
            changed = await session.execute(
                update(t.performance_dispatches)
                .where(
                    t.performance_dispatches.c.project_id == project_id,
                    t.performance_dispatches.c.run_id == run_id,
                    t.performance_dispatches.c.ordinal == ordinal,
                    t.performance_dispatches.c.state == "pending",
                    eligible,
                )
                .values(
                    lease_worker_id=worker_id,
                    lease_epoch=case(
                        (active_same_worker, t.performance_dispatches.c.lease_epoch),
                        else_=t.performance_dispatches.c.lease_epoch + 1,
                    ),
                    lease_expires_at_ms=lease_expires_at_ms,
                )
                .returning(*t.performance_dispatches.c),
            )
            dispatch = changed.mappings().first()
            if dispatch is None:
                raise Conflict
            run = await self._run(session, owner, project_id, run_id, lock=True)
            if run["status"] not in {"created", "running"}:
                raise Conflict
            # The returned row contains the database-computed epoch; do not
            # reconstruct it from the caller's snapshot.
            epoch = dispatch["lease_epoch"]
            await self._append_audit(
                session,
                project_id,
                run_id,
                owner,
                "dispatch_claimed",
                {"ordinal": ordinal, "worker_id": worker_id, "lease_epoch": epoch},
            )
            return {
                "run_id": run_id,
                "ordinal": ordinal,
                "dispatch_id": dispatch["dispatch_id"],
                "worker_id": worker_id,
                "lease_epoch": epoch,
                "lease_expires_at_ms": lease_expires_at_ms,
            }

    async def acknowledge_dispatch(self, owner, project_id, run_id, ordinal, *, send_started_ns=None, worker_id=None, lease_epoch=None, request_bytes=None, request_hash=None):
        """Reserve a stable ticket; transport starts only in ``start_dispatch``."""
        if send_started_ns is not None:
            if worker_id is not None or lease_epoch is not None:
                raise Conflict
            legacy_worker = ("legacy-" + owner)[:64]
            lease = await self.claim_dispatch(owner, project_id, run_id, ordinal, worker_id=legacy_worker, lease_expires_at_ms=int(time.time() * 1000) + 300_000)
            ticket = await self.acknowledge_dispatch(owner, project_id, run_id, ordinal, worker_id=legacy_worker, lease_epoch=lease["lease_epoch"], request_bytes=request_bytes, request_hash=request_hash)
            return await self.start_dispatch(owner, project_id, run_id, ticket, worker_id=legacy_worker, lease_epoch=lease["lease_epoch"], send_started_ns=send_started_ns)
        worker_id = self._worker_id(worker_id)
        lease_epoch = self._lease_epoch(lease_epoch)
        _bounded_int(ordinal, maximum=10_999)
        _bounded_int(request_bytes, maximum=1_048_576) if request_bytes is not None else None
        request_hash = _hash_or_none(request_hash)
        now_ms = int(time.time() * 1000)
        async with self.sf.begin() as session:
            run = await self._run(session, owner, project_id, run_id, lock=True)
            dispatch = (
                (
                    await session.execute(
                        select(t.performance_dispatches).where(t.performance_dispatches.c.project_id == project_id, t.performance_dispatches.c.run_id == run_id, t.performance_dispatches.c.ordinal == ordinal).with_for_update()
                    )
                )
                .mappings()
                .first()
            )
            if run["status"] not in {"created", "running"} or dispatch is None or dispatch["state"] != "pending":
                raise Conflict
            if dispatch["lease_worker_id"] != worker_id or dispatch["lease_epoch"] != lease_epoch or dispatch["lease_expires_at_ms"] is None or dispatch["lease_expires_at_ms"] <= now_ms:
                raise Conflict
            artifact = (
                (
                    await session.execute(
                        select(t.performance_response_artifacts).where(t.performance_response_artifacts.c.project_id == project_id, t.performance_response_artifacts.c.run_id == run_id, t.performance_response_artifacts.c.ordinal == ordinal)
                    )
                )
                .mappings()
                .first()
            )
            if artifact is not None:
                if artifact["dispatch_id"] != dispatch["dispatch_id"] or dispatch["request_bytes"] != request_bytes or dispatch["request_hash"] != request_hash:
                    raise Conflict
                return {"run_id": run_id, "ordinal": ordinal, "dispatch_id": dispatch["dispatch_id"], "response_artifact_id": artifact["id"]}
            response_artifact_id = uuid4().hex
            at_ms = int(time.time() * 1000)
            await session.execute(
                insert(t.performance_response_artifacts).values(
                    id=response_artifact_id,
                    project_id=project_id,
                    run_id=run_id,
                    ordinal=ordinal,
                    dispatch_id=dispatch["dispatch_id"],
                    status="pending",
                    hash_scope="none",
                    captured_bytes=0,
                    observed_bytes=0,
                    created_at_ms=at_ms,
                    updated_at_ms=at_ms,
                )
            )
            changed = await session.execute(
                update(t.performance_dispatches)
                .where(t.performance_dispatches.c.id == dispatch["id"], t.performance_dispatches.c.state == "pending", t.performance_dispatches.c.lease_worker_id == worker_id, t.performance_dispatches.c.lease_epoch == lease_epoch)
                .values(request_bytes=request_bytes, request_hash=request_hash)
            )
            if changed.rowcount != 1:
                raise Conflict
            await self._append_audit(session, project_id, run_id, owner, "dispatch_acknowledged", {"ordinal": ordinal, "phase": dispatch["phase"], "lease_epoch": lease_epoch})
            return {"run_id": run_id, "ordinal": ordinal, "dispatch_id": dispatch["dispatch_id"], "response_artifact_id": response_artifact_id}

    async def start_dispatch(self, owner, project_id, run_id, ticket, *, worker_id, lease_epoch, send_started_ns):
        """Cross the one-way transport boundary under the current lease fence."""
        if not isinstance(ticket, Mapping) or set(ticket) != {"run_id", "ordinal", "dispatch_id", "response_artifact_id"} or ticket["run_id"] != run_id:
            raise Conflict
        worker_id = self._worker_id(worker_id)
        lease_epoch = self._lease_epoch(lease_epoch)
        _bounded_int(ticket["ordinal"], maximum=10_999)
        _bounded_int(send_started_ns, maximum=9_223_372_036_854_775_807)
        async with self.sf.begin() as session:
            run = await self._run(session, owner, project_id, run_id, lock=True)
            dispatch = (
                (
                    await session.execute(
                        select(t.performance_dispatches).where(t.performance_dispatches.c.project_id == project_id, t.performance_dispatches.c.run_id == run_id, t.performance_dispatches.c.ordinal == ticket["ordinal"]).with_for_update()
                    )
                )
                .mappings()
                .first()
            )
            artifact = (await session.execute(select(t.performance_response_artifacts).where(t.performance_response_artifacts.c.id == ticket["response_artifact_id"]))).mappings().first()
            if (
                run["status"] not in {"created", "running"}
                or dispatch is None
                or dispatch["dispatch_id"] != ticket["dispatch_id"]
                or dispatch["state"] != "pending"
                or artifact is None
                or artifact["dispatch_id"] != dispatch["dispatch_id"]
                or dispatch["lease_worker_id"] != worker_id
                or dispatch["lease_epoch"] != lease_epoch
                or dispatch["lease_expires_at_ms"] is None
                or dispatch["lease_expires_at_ms"] <= int(time.time() * 1000)
            ):
                raise Conflict
            if run["window_end_ns"] is not None and dispatch["phase"] == "measurement" and send_started_ns >= run["window_end_ns"]:
                raise Conflict
            if dispatch["phase"] == "measurement" and run["window_start_ns"] is not None and send_started_ns < run["window_start_ns"]:
                raise Conflict
            changed = await session.execute(
                update(t.performance_dispatches)
                .where(t.performance_dispatches.c.id == dispatch["id"], t.performance_dispatches.c.state == "pending", t.performance_dispatches.c.lease_epoch == lease_epoch)
                .values(state="dispatched", send_started_ns=send_started_ns)
            )
            if changed.rowcount != 1:
                raise Conflict
            values = {"status": "running"}
            if dispatch["phase"] == "measurement" and run["window_start_ns"] is None:
                values["window_start_ns"] = send_started_ns
            await session.execute(update(t.performance_runs).where(t.performance_runs.c.id == run_id).values(**values))
            await self._append_audit(
                session,
                project_id,
                run_id,
                owner,
                "dispatch_started",
                {"ordinal": ticket["ordinal"], "worker_id": worker_id, "lease_epoch": lease_epoch, "send_started_ns": send_started_ns},
            )
            return {
                "run_id": run_id,
                "ordinal": ticket["ordinal"],
                "dispatch_id": ticket["dispatch_id"],
                "response_artifact_id": ticket["response_artifact_id"],
                "worker_id": worker_id,
                "lease_epoch": lease_epoch,
            }

    async def close_measurement_window(self, owner, project_id, run_id, *, window_end_ns):
        _bounded_int(window_end_ns, maximum=9_223_372_036_854_775_807)
        async with self.sf.begin() as session:
            run = await self._run(session, owner, project_id, run_id, lock=True)
            if run["status"] not in {"running", "cancel_requested"} or run["window_start_ns"] is None or run["window_end_ns"] is not None or window_end_ns < run["window_start_ns"]:
                raise Conflict
            pending = (await session.execute(select(t.performance_dispatches.c.ordinal).where(t.performance_dispatches.c.run_id == run_id, t.performance_dispatches.c.state == "pending").limit(1))).first()
            late = (
                await session.execute(
                    select(t.performance_dispatches.c.ordinal)
                    .where(
                        t.performance_dispatches.c.run_id == run_id,
                        t.performance_dispatches.c.phase == "measurement",
                        t.performance_dispatches.c.send_started_ns >= window_end_ns,
                    )
                    .limit(1)
                )
            ).first()
            if pending is not None or late is not None:
                raise Conflict
            await session.execute(update(t.performance_runs).where(t.performance_runs.c.id == run_id).values(window_end_ns=window_end_ns))
            await self._append_audit(session, project_id, run_id, owner, "measurement_window_closed", {"window_end_ns": window_end_ns})
            unfinished = (
                await session.execute(
                    select(func.count())
                    .select_from(t.performance_dispatches)
                    .where(
                        t.performance_dispatches.c.run_id == run_id,
                        t.performance_dispatches.c.state.in_(["pending", "dispatched"]),
                    )
                )
            ).scalar_one()
            if unfinished == 0:
                if run["status"] == "cancel_requested":
                    await self._interrupt(session, run, owner, window_end_ns, reason="cancelled")
                else:
                    await session.execute(update(t.performance_runs).where(t.performance_runs.c.id == run_id, t.performance_runs.c.status == "running").values(status="completed", finished_at=now()))
                    await self._append_audit(session, project_id, run_id, owner, "run_finished", {"population_count": run["population_count"]})

    async def record_observation(
        self,
        owner,
        project_id,
        ticket: Mapping,
        *,
        state,
        finished_ns,
        elapsed_ms,
        response_status=None,
        response_bytes=None,
        response_hash=None,
        response_body=None,
        response_capture_status=None,
        response_content_type=None,
        response_content_encoding=None,
        evidence_ref=None,
        output_tokens=None,
        token_source=None,
    ):
        if not isinstance(ticket, Mapping) or set(ticket) != {
            "run_id",
            "ordinal",
            "dispatch_id",
            "response_artifact_id",
            "worker_id",
            "lease_epoch",
        }:
            raise Conflict
        run_id, ordinal, dispatch_id = ticket["run_id"], ticket["ordinal"], ticket["dispatch_id"]
        worker_id = self._worker_id(ticket["worker_id"])
        lease_epoch = self._lease_epoch(ticket["lease_epoch"])
        _bounded_int(ordinal, maximum=10_999)
        _bounded_int(finished_ns, maximum=9_223_372_036_854_775_807)
        if state not in {"succeeded", "failed", "timeout", "unknown"}:
            raise Conflict
        if type(elapsed_ms) not in {int, float} or not math.isfinite(elapsed_ms) or elapsed_ms < 0:
            raise Conflict
        response_bytes = _bounded_int(response_bytes, maximum=self._MAX_OBSERVED_RESPONSE_BYTES) if response_bytes is not None else None
        response_status = _bounded_int(response_status, minimum=100, maximum=599) if response_status is not None else None
        response_hash = _hash_or_none(response_hash)
        capture_status, captured_body, hash_scope, body_hash, observed_bytes, content_type, content_encoding = self._capture_response(
            status=response_capture_status,
            body=response_body,
            response_status=response_status,
            response_bytes=response_bytes,
            response_hash=response_hash,
            content_type=response_content_type,
            content_encoding=response_content_encoding,
        )
        if state == "unknown" and capture_status not in {"not_received", "policy_skipped"}:
            raise Conflict
        if evidence_ref is not None and (type(evidence_ref) is not str or not 1 <= len(evidence_ref) <= 128):
            raise Conflict
        if output_tokens is not None:
            _bounded_int(output_tokens, maximum=2_147_483_647)
            if state != "succeeded" or token_source is None:
                raise Conflict
        if token_source is not None and (type(token_source) is not str or not 1 <= len(token_source) <= 40):
            raise Conflict
        artifact_id = None
        binding = None
        artifact_metadata = None
        async with self.sf.begin() as session:
            run = await self._run(session, owner, project_id, run_id, lock=True)
            dispatch = (await session.execute(select(t.performance_dispatches).where(t.performance_dispatches.c.run_id == run_id, t.performance_dispatches.c.ordinal == ordinal).with_for_update())).mappings().first()
            if (
                run["status"] not in {"running", "cancel_requested"}
                or dispatch is None
                or dispatch["dispatch_id"] != dispatch_id
                or dispatch["state"] != "dispatched"
                or dispatch["send_started_ns"] is None
                or finished_ns < dispatch["send_started_ns"]
                or dispatch["lease_worker_id"] != worker_id
                or dispatch["lease_epoch"] != lease_epoch
                or dispatch["lease_expires_at_ms"] is None
                or dispatch["lease_expires_at_ms"] <= int(time.time() * 1000)
            ):
                raise Conflict
            artifact = (
                (
                    await session.execute(
                        select(t.performance_response_artifacts).where(
                            t.performance_response_artifacts.c.project_id == project_id,
                            t.performance_response_artifacts.c.run_id == run_id,
                            t.performance_response_artifacts.c.ordinal == ordinal,
                        )
                    )
                )
                .mappings()
                .first()
            )
            if artifact is None or artifact["dispatch_id"] != dispatch_id or ("response_artifact_id" in ticket and artifact["id"] != ticket["response_artifact_id"]):
                raise Conflict
            values = {
                "state": state,
                "finished_ns": finished_ns,
                "elapsed_ms": float(elapsed_ms),
                "response_status": response_status,
                "response_bytes": response_bytes if response_bytes is not None else (observed_bytes if state != "unknown" else None),
                "response_hash": response_hash or (body_hash if hash_scope == "full" else None),
                "evidence_ref": evidence_ref,
                "output_tokens": output_tokens,
                "token_source": token_source,
            }
            await session.execute(update(t.performance_dispatches).where(t.performance_dispatches.c.id == dispatch["id"]).values(**values))
            if state != "unknown":
                at_ms = int(time.time() * 1000)
                artifact_values = {
                    "status": capture_status if capture_status in {"not_received", "policy_skipped"} else "write_unknown",
                    "hash_scope": hash_scope,
                    "response_sha256": (response_hash or body_hash) if hash_scope == "full" else None,
                    "captured_prefix_sha256": body_hash if hash_scope == "prefix" else None,
                    "captured_bytes": len(captured_body),
                    "observed_bytes": observed_bytes,
                    "content_type": content_type,
                    "content_encoding": content_encoding,
                    "updated_at_ms": at_ms,
                }
                await session.execute(update(t.performance_response_artifacts).where(t.performance_response_artifacts.c.id == artifact["id"], t.performance_response_artifacts.c.status == "pending").values(**artifact_values))
                if capture_status in {"complete", "partial", "truncated"}:
                    artifact_id = artifact["id"]
                    binding = {
                        "owner_id": owner,
                        "project_id": project_id,
                        "run_id": run_id,
                        "ordinal": ordinal,
                        "dispatch_id": dispatch_id,
                        "scenario_hash": run["scenario_hash"],
                    }
                    artifact_metadata = {
                        "capture_status": capture_status,
                        "hash_scope": hash_scope,
                        "body_sha256": body_hash,
                        "observed_bytes": observed_bytes,
                        "http_status": response_status,
                        "content_type": content_type,
                        "content_encoding": content_encoding,
                    }
            await self._append_audit(session, project_id, run_id, owner, "observation_recorded", {"ordinal": ordinal, "state": state})
            if state == "unknown":
                await self._interrupt(session, run, owner, finished_ns)
            else:
                remaining = (
                    await session.execute(
                        select(func.count())
                        .select_from(t.performance_dispatches)
                        .where(
                            t.performance_dispatches.c.run_id == run_id,
                            t.performance_dispatches.c.state.in_(["pending", "dispatched"]),
                        )
                    )
                ).scalar_one()
                if remaining == 0 and run["window_end_ns"] is not None:
                    await session.execute(update(t.performance_runs).where(t.performance_runs.c.id == run_id).values(status="completed", finished_at=now()))
                    await self._append_audit(session, project_id, run_id, owner, "run_finished", {"population_count": run["population_count"]})

        if artifact_id is not None:
            try:
                receipt = await asyncio.to_thread(self._response_artifact_store().publish, artifact_id, captured_body, binding, artifact_metadata)
            except Exception:
                return
            async with self.sf.begin() as session:
                await self._run(session, owner, project_id, run_id, lock=True)
                current = (await session.execute(select(t.performance_response_artifacts).where(t.performance_response_artifacts.c.id == artifact_id).with_for_update())).mappings().first()
                if current is None or current["status"] != "write_unknown":
                    raise Conflict
                await session.execute(
                    update(t.performance_response_artifacts)
                    .where(t.performance_response_artifacts.c.id == artifact_id, t.performance_response_artifacts.c.status == "write_unknown")
                    .values(
                        status=capture_status,
                        key_version=receipt["key_version"],
                        sealed_sha256=receipt["sealed_sha256"],
                        sealed_bytes=receipt["sealed_bytes"],
                        receipt_hash=fingerprint(receipt),
                        updated_at_ms=int(time.time() * 1000),
                    )
                )

    async def reconcile_response_artifact(self, owner, project_id, run_id, ordinal):
        _bounded_int(ordinal, maximum=10_999)
        async with self.sf() as session:
            run = await self._run(session, owner, project_id, run_id)
            artifact = (
                (
                    await session.execute(
                        select(t.performance_response_artifacts).where(
                            t.performance_response_artifacts.c.project_id == project_id,
                            t.performance_response_artifacts.c.run_id == run_id,
                            t.performance_response_artifacts.c.ordinal == ordinal,
                        )
                    )
                )
                .mappings()
                .first()
            )
            dispatch = (
                (
                    await session.execute(
                        select(t.performance_dispatches).where(
                            t.performance_dispatches.c.project_id == project_id,
                            t.performance_dispatches.c.run_id == run_id,
                            t.performance_dispatches.c.ordinal == ordinal,
                        )
                    )
                )
                .mappings()
                .first()
            )
        if artifact is None or dispatch is None:
            raise Conflict
        if artifact["status"] != "write_unknown":
            return {"artifact_id": artifact["id"], "status": artifact["status"], "reconciled": False}
        binding = {
            "owner_id": owner,
            "project_id": project_id,
            "run_id": run_id,
            "ordinal": ordinal,
            "dispatch_id": dispatch["dispatch_id"],
            "scenario_hash": run["scenario_hash"],
        }
        receipt = await asyncio.to_thread(self._response_artifact_store().inspect, artifact["id"], binding)
        if receipt is not None:
            stored_hash = artifact["response_sha256"] if artifact["hash_scope"] == "full" else artifact["captured_prefix_sha256"]
            if (
                receipt["capture_status"] not in {"complete", "partial", "truncated"}
                or receipt["hash_scope"] != artifact["hash_scope"]
                or receipt["body_sha256"] != stored_hash
                or receipt["body_bytes"] != artifact["captured_bytes"]
                or receipt["observed_bytes"] != artifact["observed_bytes"]
                or receipt["http_status"] != dispatch["response_status"]
                or receipt["content_type"] != artifact["content_type"]
                or receipt["content_encoding"] != artifact["content_encoding"]
            ):
                raise Conflict
        async with self.sf.begin() as session:
            await self._run(session, owner, project_id, run_id, lock=True)
            current = (await session.execute(select(t.performance_response_artifacts).where(t.performance_response_artifacts.c.id == artifact["id"]).with_for_update())).mappings().first()
            if current is None:
                raise Conflict
            if current["status"] != "write_unknown":
                return {"artifact_id": current["id"], "status": current["status"], "reconciled": False}
            at_ms = int(time.time() * 1000)
            if receipt is None:
                values = {
                    "status": "write_failed",
                    "hash_scope": "none",
                    "response_sha256": None,
                    "captured_prefix_sha256": None,
                    "captured_bytes": 0,
                    "observed_bytes": 0,
                    "content_type": None,
                    "content_encoding": None,
                    "key_version": None,
                    "sealed_sha256": None,
                    "sealed_bytes": None,
                    "receipt_hash": None,
                    "updated_at_ms": at_ms,
                }
                final_status = "write_failed"
            else:
                scope = receipt["hash_scope"]
                values = {
                    "status": receipt["capture_status"],
                    "hash_scope": scope,
                    "response_sha256": receipt["body_sha256"] if scope == "full" else None,
                    "captured_prefix_sha256": receipt["body_sha256"] if scope == "prefix" else None,
                    "captured_bytes": receipt["body_bytes"],
                    "observed_bytes": receipt["observed_bytes"],
                    "content_type": receipt["content_type"],
                    "content_encoding": receipt["content_encoding"],
                    "key_version": receipt["key_version"],
                    "sealed_sha256": receipt["sealed_sha256"],
                    "sealed_bytes": receipt["sealed_bytes"],
                    "receipt_hash": fingerprint(receipt),
                    "updated_at_ms": at_ms,
                }
                final_status = receipt["capture_status"]
            await session.execute(update(t.performance_response_artifacts).where(t.performance_response_artifacts.c.id == current["id"], t.performance_response_artifacts.c.status == "write_unknown").values(**values))
        return {"artifact_id": artifact["id"], "status": final_status, "reconciled": True}

    async def _interrupt(self, session, run, actor, at_ns, reason="delivery_unknown"):
        run_id = run["id"]
        await session.execute(
            update(t.performance_response_artifacts)
            .where(
                t.performance_response_artifacts.c.project_id == run["project_id"],
                t.performance_response_artifacts.c.run_id == run_id,
                t.performance_response_artifacts.c.status == "pending",
                t.performance_response_artifacts.c.ordinal.in_(
                    select(t.performance_dispatches.c.ordinal).where(
                        t.performance_dispatches.c.project_id == run["project_id"],
                        t.performance_dispatches.c.run_id == run_id,
                        t.performance_dispatches.c.state.in_(["dispatched", "unknown"]),
                    )
                ),
            )
            .values(status="write_unknown", updated_at_ms=int(time.time() * 1000))
        )
        await session.execute(update(t.performance_dispatches).where(t.performance_dispatches.c.run_id == run_id, t.performance_dispatches.c.state == "pending").values(state="not_dispatched"))
        await session.execute(update(t.performance_dispatches).where(t.performance_dispatches.c.run_id == run_id, t.performance_dispatches.c.state == "dispatched").values(state="unknown"))
        await session.execute(update(t.performance_runs).where(t.performance_runs.c.id == run_id).values(status="interrupted", window_end_ns=run["window_end_ns"] if run["window_end_ns"] is not None else at_ns, finished_at=now()))
        await self._append_audit(session, run["project_id"], run_id, actor, "run_interrupted", {"reason": reason, "at_ns": at_ns})

    async def interrupt_run(self, owner, project_id, run_id, *, at_ns, reason="delivery_unknown"):
        _bounded_int(at_ns, maximum=9_223_372_036_854_775_807)
        if type(reason) is not str or reason not in {
            "delivery_unknown",
            "preflight_invalid",
            "duration_limit",
            "wall_time_limit",
            "request_byte_budget",
            "response_byte_budget",
            "aggregate_byte_budget",
            "evidence_write_failed",
            "cancelled",
        }:
            raise Conflict
        async with self.sf.begin() as session:
            run = await self._run(session, owner, project_id, run_id, lock=True)
            if run["status"] not in {"created", "running", "cancel_requested"}:
                return False
            await self._interrupt(session, run, owner, at_ns, reason)
        return True

    @staticmethod
    def _metric_revision_document(row):
        document = {
            key: row[key]
            for key in (
                "id",
                "project_id",
                "owner_id",
                "schema_version",
                "applicability",
                "run_id",
                "scenario_hash",
                "profile_hash",
                "manifest_hash",
                "window_start_ns",
                "window_end_ns",
                "population_sha256",
                "status_counts",
                "metrics",
                "snapshot_sha256",
                "receipt_sha256",
                "created_at",
                "created_by",
            )
        }
        snapshot = {
            key: document[key]
            for key in ("project_id", "owner_id", "schema_version", "applicability", "run_id", "scenario_hash", "profile_hash", "manifest_hash", "window_start_ns", "window_end_ns", "population_sha256", "status_counts", "metrics")
        }
        canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        snapshot_hash = hashlib.sha256(canonical).hexdigest()
        receipt_hash = hashlib.sha256(json.dumps({"id": document["id"], "snapshot_sha256": snapshot_hash}, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
        if document["id"] != snapshot_hash or document["snapshot_sha256"] != snapshot_hash or document["receipt_sha256"] != receipt_hash:
            raise Conflict
        return document

    async def create_metrics_revision(self, owner, project_id, run_id, *, actor, confirmed, revision_id=None):
        if confirmed is not True or (revision_id is not None and (type(revision_id) is not str or len(revision_id) != 64 or any(char not in "0123456789abcdef" for char in revision_id))):
            raise Conflict
        async with self.sf.begin() as session:
            run = await self._run(session, owner, project_id, run_id, lock=True)
            if run["status"] not in {"completed", "interrupted", "failed"}:
                raise Conflict
            rows = (
                (
                    await session.execute(
                        select(
                            t.performance_dispatches.c.ordinal,
                            t.performance_dispatches.c.phase,
                            t.performance_dispatches.c.state,
                            t.performance_dispatches.c.send_started_ns,
                            t.performance_dispatches.c.finished_ns,
                            t.performance_dispatches.c.elapsed_ms,
                            t.performance_dispatches.c.output_tokens,
                            t.performance_dispatches.c.token_source,
                        )
                        .where(t.performance_dispatches.c.project_id == project_id, t.performance_dispatches.c.run_id == run_id)
                        .order_by(t.performance_dispatches.c.ordinal)
                    )
                )
                .mappings()
                .all()
            )
            if len(rows) != run["population_count"] or any(row["state"] in {"pending", "dispatched"} for row in rows):
                raise Conflict
            counts = Counter({state: 0 for state in _RUN_STATES})
            counts.update(row["state"] for row in rows)
            if sum(counts.values()) != run["population_count"]:
                raise Conflict
            run_view = {**run, "metrics": None}
            metrics = None
            if run["execution_mode"] == "target" and run["window_start_ns"] is not None and run["window_end_ns"] is not None:
                metrics = summarize_performance_dispatches([dict(row) for row in rows], window_start_ns=run["window_start_ns"], window_end_ns=run["window_end_ns"])
                run_view["metrics"] = metrics
            envelope = build_metrics_envelope(run_view)
            population_value = (
                metrics["population_sha256"]
                if metrics is not None
                else hashlib.sha256(
                    json.dumps(
                        [
                            {
                                key: row[key]
                                for key in (
                                    "ordinal",
                                    "phase",
                                    "state",
                                    "send_started_ns",
                                    "finished_ns",
                                    "elapsed_ms",
                                    "output_tokens",
                                    "token_source",
                                )
                            }
                            for row in rows
                        ],
                        sort_keys=True,
                        separators=(",", ":"),
                        ensure_ascii=True,
                    ).encode("ascii")
                ).hexdigest()
            )
            snapshot = {
                "project_id": project_id,
                "owner_id": owner,
                "schema_version": envelope["schema_version"],
                "applicability": envelope["applicability"],
                "run_id": run_id,
                "scenario_hash": run["scenario_hash"],
                "profile_hash": run["profile_hash"],
                "manifest_hash": run["manifest_hash"],
                "window_start_ns": run["window_start_ns"],
                "window_end_ns": run["window_end_ns"],
                "population_sha256": population_value,
                "status_counts": {state: counts[state] for state in _RUN_STATES},
                "metrics": envelope["metrics"],
            }
            encoded = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
            snapshot_hash = hashlib.sha256(encoded).hexdigest()
            if revision_id is not None and revision_id != snapshot_hash:
                raise Conflict
            receipt_hash = hashlib.sha256(json.dumps({"id": snapshot_hash, "snapshot_sha256": snapshot_hash}, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
            existing = (await session.execute(select(t.performance_metric_revisions).where(t.performance_metric_revisions.c.id == snapshot_hash))).mappings().first()
            if existing is not None:
                return self._metric_revision_document(dict(existing))
            created_at = now()
            row = {
                **snapshot,
                "id": snapshot_hash,
                "project_id": project_id,
                "owner_id": owner,
                "created_by": actor,
                "snapshot_sha256": snapshot_hash,
                "receipt_sha256": receipt_hash,
                "created_at": created_at,
            }
            insert_row = {**row, "metrics": row["metrics"] if row["metrics"] is not None else null()}
            await session.execute(insert(t.performance_metric_revisions).values(**insert_row))
            await self._append_audit(
                session,
                project_id,
                run_id,
                actor,
                "metrics_revision_created",
                {"revision_id": snapshot_hash, "snapshot_sha256": snapshot_hash},
            )
            return self._metric_revision_document(row)

    async def list_metrics_revisions(self, owner, project_id, run_id):
        async with self.sf() as session:
            await self._run(session, owner, project_id, run_id)
            rows = (
                (
                    await session.execute(
                        select(t.performance_metric_revisions)
                        .where(t.performance_metric_revisions.c.project_id == project_id, t.performance_metric_revisions.c.run_id == run_id, t.performance_metric_revisions.c.owner_id == owner)
                        .order_by(t.performance_metric_revisions.c.created_at, t.performance_metric_revisions.c.id)
                        .limit(100)
                    )
                )
                .mappings()
                .all()
            )
            return [self._metric_revision_document(dict(row)) for row in rows]

    async def get_metrics_revision(self, owner, project_id, run_id, revision_id):
        if type(revision_id) is not str or len(revision_id) != 64 or any(char not in "0123456789abcdef" for char in revision_id):
            raise NotFound
        async with self.sf() as session:
            row = (
                (
                    await session.execute(
                        select(t.performance_metric_revisions).where(
                            t.performance_metric_revisions.c.project_id == project_id,
                            t.performance_metric_revisions.c.run_id == run_id,
                            t.performance_metric_revisions.c.owner_id == owner,
                            t.performance_metric_revisions.c.id == revision_id,
                        )
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                raise NotFound
            return self._metric_revision_document(dict(row))

    async def select_matrix_slot_revision(self, owner, project_id, scenario_id, slot_id, run_id, revision_id, *, actor, confirmed):
        ids = (slot_id, revision_id)
        if confirmed is not True or type(actor) is not str or not 1 <= len(actor) <= 64 or any(type(value) is not str or len(value) != 64 or any(char not in "0123456789abcdef" for char in value) for value in ids):
            raise Conflict
        try:
            async with self.sf.begin() as session:
                await self._project(session, owner, project_id)
                scenario_row = (
                    (
                        await session.execute(
                            select(t.performance_scenarios).where(
                                t.performance_scenarios.c.project_id == project_id,
                                t.performance_scenarios.c.id == scenario_id,
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                if scenario_row is None:
                    raise NotFound
                scenario = PerformanceScenarioRepository._public(dict(scenario_row))
                definition = scenario["definition"]
                matrix = definition.get("matrix")
                if matrix is None:
                    raise Conflict
                slot = next((item for item in matrix["slots"] if item["slot_id"] == slot_id), None)
                if slot is None:
                    raise Conflict

                run = await self._run(session, owner, project_id, run_id, lock=True)
                if run["scenario_id"] != scenario_id or run["matrix_slot_id"] != slot_id or run["scenario_hash"] != scenario["definition_hash"]:
                    raise Conflict
                if run["status"] not in {"completed", "interrupted", "failed"}:
                    raise Conflict
                try:
                    profile, manifest = _scenario_run_definition(definition, slot_id)
                except (KeyError, StopIteration, TypeError, ValueError):
                    raise Conflict from None
                if run["profile_hash"] != fingerprint(profile.model_dump(mode="json")) or run["manifest_hash"] != fingerprint(manifest) or run["population_count"] != len(manifest):
                    raise Conflict

                revision_row = (
                    (
                        await session.execute(
                            select(t.performance_metric_revisions).where(
                                t.performance_metric_revisions.c.project_id == project_id,
                                t.performance_metric_revisions.c.run_id == run_id,
                                t.performance_metric_revisions.c.owner_id == owner,
                                t.performance_metric_revisions.c.id == revision_id,
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                if revision_row is None:
                    raise NotFound
                revision = self._metric_revision_document(dict(revision_row))
                if revision["scenario_hash"] != run["scenario_hash"] or revision["profile_hash"] != run["profile_hash"] or revision["manifest_hash"] != run["manifest_hash"]:
                    raise Conflict

                existing = (
                    (
                        await session.execute(
                            select(t.performance_matrix_selections).where(
                                t.performance_matrix_selections.c.project_id == project_id,
                                t.performance_matrix_selections.c.scenario_id == scenario_id,
                                t.performance_matrix_selections.c.matrix_slot_id == slot_id,
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                if existing is not None:
                    if existing["run_id"] != run_id or existing["metrics_revision_id"] != revision_id:
                        raise Conflict
                    return dict(existing)
                row = {
                    "project_id": project_id,
                    "scenario_id": scenario_id,
                    "matrix_slot_id": slot_id,
                    "run_id": run_id,
                    "metrics_revision_id": revision_id,
                    "selected_by": actor,
                    "selected_at": now(),
                }
                await session.execute(insert(t.performance_matrix_selections).values(**row))
                return row
        except IntegrityError:
            async with self.sf() as session:
                existing = (
                    (
                        await session.execute(
                            select(t.performance_matrix_selections).where(
                                t.performance_matrix_selections.c.project_id == project_id,
                                t.performance_matrix_selections.c.scenario_id == scenario_id,
                                t.performance_matrix_selections.c.matrix_slot_id == slot_id,
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
            if existing is not None and existing["run_id"] == run_id and existing["metrics_revision_id"] == revision_id:
                return dict(existing)
            raise Conflict from None

    async def get_matrix_projection(self, owner, project_id, scenario_id):
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            scenario_row = (
                (
                    await session.execute(
                        select(t.performance_scenarios).where(
                            t.performance_scenarios.c.project_id == project_id,
                            t.performance_scenarios.c.id == scenario_id,
                        )
                    )
                )
                .mappings()
                .first()
            )
            if scenario_row is None:
                raise NotFound
            scenario = PerformanceScenarioRepository._public(dict(scenario_row))
            definition = scenario["definition"]
            matrix = definition.get("matrix")
            if matrix is None:
                raise Conflict

            run_rows = (
                (
                    await session.execute(
                        select(t.performance_runs).where(
                            t.performance_runs.c.project_id == project_id,
                            t.performance_runs.c.scenario_id == scenario_id,
                        )
                    )
                )
                .mappings()
                .all()
            )
            runs_by_slot = {}
            valid_slot_ids = {slot["slot_id"] for slot in matrix["slots"]}
            for row in run_rows:
                run = dict(row)
                if run["matrix_slot_id"] is None:
                    continue
                slot_id = run["matrix_slot_id"]
                if slot_id not in valid_slot_ids or slot_id in runs_by_slot or run["owner_id"] != owner or run["scenario_hash"] != scenario["definition_hash"]:
                    raise Conflict
                try:
                    profile, manifest = _scenario_run_definition(definition, slot_id)
                except (KeyError, StopIteration, TypeError, ValueError):
                    raise Conflict from None
                if run["profile_hash"] != fingerprint(profile.model_dump(mode="json")) or run["manifest_hash"] != fingerprint(manifest) or run["population_count"] != len(manifest):
                    raise Conflict
                runs_by_slot[slot_id] = run

            selection_columns = [column.label(f"selection_{column.name}") for column in t.performance_matrix_selections.c]
            revision_columns = [column.label(f"revision_{column.name}") for column in t.performance_metric_revisions.c]
            joined = (
                (
                    await session.execute(
                        select(*selection_columns, *revision_columns)
                        .join(
                            t.performance_metric_revisions,
                            (t.performance_matrix_selections.c.project_id == t.performance_metric_revisions.c.project_id)
                            & (t.performance_matrix_selections.c.run_id == t.performance_metric_revisions.c.run_id)
                            & (t.performance_matrix_selections.c.metrics_revision_id == t.performance_metric_revisions.c.id),
                        )
                        .where(
                            t.performance_matrix_selections.c.project_id == project_id,
                            t.performance_matrix_selections.c.scenario_id == scenario_id,
                            t.performance_metric_revisions.c.owner_id == owner,
                        )
                    )
                )
                .mappings()
                .all()
            )
            selections = {}
            for row in joined:
                selection = {column.name: row[f"selection_{column.name}"] for column in t.performance_matrix_selections.c}
                revision_values = {column.name: row[f"revision_{column.name}"] for column in t.performance_metric_revisions.c}
                run = runs_by_slot.get(selection["matrix_slot_id"])
                if run is None or run["id"] != selection["run_id"]:
                    raise Conflict
                revision = self._metric_revision_document(revision_values)
                if revision["run_id"] != run["id"] or revision["scenario_hash"] != run["scenario_hash"] or revision["profile_hash"] != run["profile_hash"] or revision["manifest_hash"] != run["manifest_hash"]:
                    raise Conflict
                selections[selection["matrix_slot_id"]] = (selection, revision)

            slots = []
            for frozen_slot in matrix["slots"]:
                slot_id = frozen_slot["slot_id"]
                run = runs_by_slot.get(slot_id)
                chosen = selections.get(slot_id)
                if run is None:
                    status = "missing_run"
                elif chosen is None:
                    status = "revision_not_selected"
                else:
                    applicability = chosen[1]["applicability"]
                    status = "selected_available" if applicability == "available" else f"selected_{applicability}"
                slots.append(
                    {
                        **frozen_slot,
                        "status": status,
                        "run": None
                        if run is None
                        else {
                            "id": run["id"],
                            "status": run["status"],
                            "profile_hash": run["profile_hash"],
                            "manifest_hash": run["manifest_hash"],
                            "population_count": run["population_count"],
                        },
                        "selection": None
                        if chosen is None
                        else {
                            "metrics_revision_id": chosen[0]["metrics_revision_id"],
                            "selected_by": chosen[0]["selected_by"],
                            "selected_at": chosen[0]["selected_at"],
                            "applicability": chosen[1]["applicability"],
                            "status_counts": chosen[1]["status_counts"],
                            "metrics": chosen[1]["metrics"],
                            "population_sha256": chosen[1]["population_sha256"],
                            "snapshot_sha256": chosen[1]["snapshot_sha256"],
                        },
                    }
                )
            return {
                "scenario_id": scenario_id,
                "scenario_hash": scenario["definition_hash"],
                "matrix_id": matrix["matrix_id"],
                "matrix_hash": matrix["matrix_hash"],
                "slot_count": len(slots),
                "selected_count": len(selections),
                "slots": slots,
            }

    async def get_run(self, owner, project_id, run_id):
        async with self.sf() as session:
            run = await self._run(session, owner, project_id, run_id)
            grouped = await session.execute(
                select(t.performance_dispatches.c.state, func.count()).where(t.performance_dispatches.c.project_id == project_id, t.performance_dispatches.c.run_id == run_id).group_by(t.performance_dispatches.c.state)
            )
            counts = Counter({state: count for state, count in grouped})
            if sum(counts.values()) != run["population_count"]:
                raise Conflict
            result = {**run, "state_counts": {state: counts.get(state, 0) for state in _RUN_STATES}, "metrics": None}
            if run["execution_mode"] == "target" and run["window_start_ns"] is not None and run["window_end_ns"] is not None:
                dispatches = await session.execute(
                    select(
                        t.performance_dispatches.c.ordinal,
                        t.performance_dispatches.c.phase,
                        t.performance_dispatches.c.state,
                        t.performance_dispatches.c.send_started_ns,
                        t.performance_dispatches.c.finished_ns,
                        t.performance_dispatches.c.elapsed_ms,
                        t.performance_dispatches.c.output_tokens,
                        t.performance_dispatches.c.token_source,
                    )
                    .where(t.performance_dispatches.c.project_id == project_id, t.performance_dispatches.c.run_id == run_id)
                    .order_by(t.performance_dispatches.c.ordinal)
                )
                result["metrics"] = summarize_performance_dispatches(
                    [dict(row) for row in dispatches.mappings()],
                    window_start_ns=run["window_start_ns"],
                    window_end_ns=run["window_end_ns"],
                )
            return result

    @staticmethod
    def _decode_run_cursor(cursor):
        if type(cursor) is not str or not 1 <= len(cursor) <= 256:
            raise ValueError("Invalid performance run cursor")
        try:
            raw = base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True)
            values = json.loads(raw)
            if not isinstance(values, list) or len(values) != 2 or any(type(value) is not str for value in values) or not 1 <= len(values[0]) <= 40 or not 1 <= len(values[1]) <= 64 or datetime.fromisoformat(values[0]).tzinfo is None:
                raise ValueError
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("Invalid performance run cursor") from None
        return values[0], values[1]

    @staticmethod
    def _encode_run_cursor(created_at, run_id):
        raw = json.dumps([created_at, run_id], separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    async def list_runs(self, owner, project_id, *, limit=50, cursor=None):
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("Invalid performance run page")
        cursor_values = self._decode_run_cursor(cursor) if cursor is not None else None
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            filters = [
                t.performance_runs.c.project_id == project_id,
                t.performance_runs.c.owner_id == owner,
            ]
            total = await session.scalar(select(func.count()).select_from(t.performance_runs).where(*filters))
            statement = select(t.performance_runs).where(*filters)
            if cursor_values is not None:
                created_at, run_id = cursor_values
                statement = statement.where((t.performance_runs.c.created_at < created_at) | ((t.performance_runs.c.created_at == created_at) & (t.performance_runs.c.id < run_id)))
            rows = await session.execute(statement.order_by(t.performance_runs.c.created_at.desc(), t.performance_runs.c.id.desc()).limit(limit + 1))
            items = [dict(row) for row in rows.mappings()]
            has_more = len(items) > limit
            items = items[:limit]
            next_cursor = self._encode_run_cursor(items[-1]["created_at"], items[-1]["id"]) if has_more and items else None
            return {"items": items, "total": total, "next_cursor": next_cursor}

    async def list_dispatch_page(self, owner, project_id, run_id, *, offset=0, limit=100, phase=None, state=None, sample_id=None):
        if type(offset) is not int or not 0 <= offset < self._MAX_RUN_POPULATION:
            raise ValueError("Invalid performance dispatch page")
        _bounded_int(limit, minimum=1, maximum=200)
        if phase not in (None, "warmup", "measurement"):
            raise ValueError("Invalid performance dispatch phase")
        if state not in (None, "pending", "dispatched", "succeeded", "failed", "timeout", "unknown", "not_dispatched"):
            raise ValueError("Invalid performance dispatch state")
        if sample_id is not None and (not sample_id.strip() or len(sample_id) > 80):
            raise ValueError("Invalid performance dispatch sample filter")
        async with self.sf() as session:
            run = await self._run(session, owner, project_id, run_id)
            filters = [t.performance_dispatches.c.project_id == project_id, t.performance_dispatches.c.run_id == run_id]
            if phase is not None:
                filters.append(t.performance_dispatches.c.phase == phase)
            if state is not None:
                filters.append(t.performance_dispatches.c.state == state)
            if sample_id is not None:
                escaped_sample_id = sample_id.strip().replace("!", "!!").replace("%", "!%").replace("_", "!_")
                filters.append(t.performance_dispatches.c.case_id.ilike(f"%{escaped_sample_id}%", escape="!"))
            rows = await session.execute(select(t.performance_dispatches).where(*filters).order_by(t.performance_dispatches.c.ordinal).offset(offset).limit(limit + 1))
            fetched = [dict(row) for row in rows.mappings()]
            has_more = len(fetched) > limit
            result = fetched[:limit]
            for dispatch in result:
                dispatch["sample_id"] = dispatch.pop("case_id")
            if offset == 0 and phase is None and state is None and sample_id is None and len(result) < min(limit, run["population_count"]):
                raise Conflict
            return {"dispatches": result, "has_more": has_more, "next_offset": offset + len(result)}

    async def list_dispatches(self, owner, project_id, run_id, **options):
        page = await self.list_dispatch_page(owner, project_id, run_id, **options)
        return page["dispatches"]

    async def run_audit(self, owner, project_id, run_id):
        async with self.sf() as session:
            await self._run(session, owner, project_id, run_id)
            rows = await session.execute(select(t.performance_run_audit).where(t.performance_run_audit.c.project_id == project_id, t.performance_run_audit.c.run_id == run_id).order_by(t.performance_run_audit.c.sequence))
            return [dict(row) for row in rows.mappings()]

    async def create_response_evidence_access(self, actor, project_id, run_id, ordinal, payload: EvidenceAccessCreate):
        payload = EvidenceAccessCreate.model_validate(payload.model_dump())
        if payload.kind != "response":
            raise Conflict
        _bounded_int(ordinal, maximum=10_999)
        async with self.sf() as session:
            run = await self._run(session, actor, project_id, run_id)
            dispatch = (
                (
                    await session.execute(
                        select(t.performance_dispatches).where(
                            t.performance_dispatches.c.project_id == project_id,
                            t.performance_dispatches.c.run_id == run_id,
                            t.performance_dispatches.c.ordinal == ordinal,
                        )
                    )
                )
                .mappings()
                .first()
            )
            artifact = (
                (
                    await session.execute(
                        select(t.performance_response_artifacts).where(
                            t.performance_response_artifacts.c.project_id == project_id,
                            t.performance_response_artifacts.c.run_id == run_id,
                            t.performance_response_artifacts.c.ordinal == ordinal,
                        )
                    )
                )
                .mappings()
                .first()
            )
        if dispatch is None or artifact is None or artifact["dispatch_id"] != dispatch["dispatch_id"]:
            raise NotFound
        if artifact["status"] != "complete" or artifact["hash_scope"] != "full" or artifact["response_sha256"] != payload.evidence_hash or artifact["sealed_sha256"] is None or artifact["receipt_hash"] is None:
            raise Conflict
        binding = {
            "owner_id": actor,
            "project_id": project_id,
            "run_id": run_id,
            "ordinal": ordinal,
            "dispatch_id": dispatch["dispatch_id"],
            "scenario_hash": run["scenario_hash"],
        }
        receipt = await asyncio.to_thread(self._response_artifact_store().inspect, artifact["id"], binding)
        if receipt is None or receipt["capture_status"] != "complete" or receipt["body_sha256"] != payload.evidence_hash or receipt["sealed_sha256"] != artifact["sealed_sha256"] or fingerprint(receipt) != artifact["receipt_hash"]:
            raise RequestProtectionError("Response artifact integrity check failed")
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        at = int(time.time() * 1000)
        expires = at + 300_000
        async with self.sf.begin() as session:
            run = await self._run(session, actor, project_id, run_id, lock=True)
            current = (
                (
                    await session.execute(
                        select(t.performance_response_artifacts)
                        .where(
                            t.performance_response_artifacts.c.id == artifact["id"],
                        )
                        .with_for_update()
                    )
                )
                .mappings()
                .first()
            )
            if current is None or any(current[key] != artifact[key] for key in ("status", "response_sha256", "sealed_sha256", "receipt_hash")):
                raise Conflict
            await session.execute(
                insert(t.performance_evidence_access_grants).values(
                    token_hash=token_hash,
                    project_id=project_id,
                    run_id=run_id,
                    ordinal=ordinal,
                    dispatch_id=dispatch["dispatch_id"],
                    artifact_id=artifact["id"],
                    actor_id=actor,
                    evidence_hash=payload.evidence_hash,
                    created_at_ms=at,
                    expires_at_ms=expires,
                )
            )
            await self._append_audit(session, project_id, run_id, actor, "response_access_granted", {"ordinal": ordinal, "evidence_hash": payload.evidence_hash})
        return {"access_id": token, "expires_at_ms": expires, "evidence_kind": "response", "evidence_hash": payload.evidence_hash}

    async def read_response_evidence_access(self, actor, access_id, range_header=None, *, project_id=None):
        if type(access_id) is not str or not 32 <= len(access_id) <= 128 or not access_id.isascii() or any(not (character.isalnum() or character in "_-") for character in access_id):
            raise NotFound
        token_hash = hashlib.sha256(access_id.encode("ascii", errors="ignore")).hexdigest()
        at = int(time.time() * 1000)
        async with self.sf() as session:
            query = select(t.performance_evidence_access_grants).where(
                t.performance_evidence_access_grants.c.token_hash == token_hash,
                t.performance_evidence_access_grants.c.actor_id == actor,
                t.performance_evidence_access_grants.c.consumed_at_ms.is_(None),
                t.performance_evidence_access_grants.c.revoked_at_ms.is_(None),
                t.performance_evidence_access_grants.c.expires_at_ms > at,
            )
            grant = (await session.execute(query)).mappings().first()
            if grant is None or (project_id is not None and grant["project_id"] != project_id):
                raise NotFound
            project_id, run_id, ordinal = grant["project_id"], grant["run_id"], grant["ordinal"]
            run = await self._run(session, actor, project_id, run_id)
            dispatch = (
                (
                    await session.execute(
                        select(t.performance_dispatches).where(
                            t.performance_dispatches.c.project_id == project_id,
                            t.performance_dispatches.c.run_id == run_id,
                            t.performance_dispatches.c.ordinal == ordinal,
                            t.performance_dispatches.c.dispatch_id == grant["dispatch_id"],
                        )
                    )
                )
                .mappings()
                .first()
            )
            artifact = (
                (
                    await session.execute(
                        select(t.performance_response_artifacts).where(
                            t.performance_response_artifacts.c.id == grant["artifact_id"],
                            t.performance_response_artifacts.c.project_id == project_id,
                            t.performance_response_artifacts.c.run_id == run_id,
                            t.performance_response_artifacts.c.ordinal == ordinal,
                            t.performance_response_artifacts.c.dispatch_id == grant["dispatch_id"],
                        )
                    )
                )
                .mappings()
                .first()
            )
        if dispatch is None or artifact is None or artifact["status"] != "complete" or artifact["response_sha256"] != grant["evidence_hash"]:
            raise Conflict
        binding = {
            "owner_id": actor,
            "project_id": project_id,
            "run_id": run_id,
            "ordinal": ordinal,
            "dispatch_id": dispatch["dispatch_id"],
            "scenario_hash": run["scenario_hash"],
        }
        store = self._response_artifact_store()
        receipt = await asyncio.to_thread(store.inspect, artifact["id"], binding)
        if receipt is None or receipt["body_sha256"] != grant["evidence_hash"] or receipt["sealed_sha256"] != artifact["sealed_sha256"] or fingerprint(receipt) != artifact["receipt_hash"]:
            raise RequestProtectionError("Response artifact integrity check failed")
        metadata, body, content_range = await asyncio.to_thread(store.open_range, artifact["id"], binding, range_header)
        if metadata["capture_status"] != "complete":
            raise Conflict
        async with self.sf.begin() as session:
            await self._run(session, actor, project_id, run_id, lock=True)
            current = (await session.execute(select(t.performance_response_artifacts).where(t.performance_response_artifacts.c.id == artifact["id"]))).mappings().first()
            if current is None or any(current[key] != artifact[key] for key in ("status", "response_sha256", "sealed_sha256", "receipt_hash")):
                raise Conflict
            consumed_at = int(time.time() * 1000)
            updated = await session.execute(
                update(t.performance_evidence_access_grants)
                .where(
                    t.performance_evidence_access_grants.c.token_hash == token_hash,
                    t.performance_evidence_access_grants.c.actor_id == actor,
                    t.performance_evidence_access_grants.c.consumed_at_ms.is_(None),
                    t.performance_evidence_access_grants.c.revoked_at_ms.is_(None),
                    t.performance_evidence_access_grants.c.expires_at_ms > consumed_at,
                )
                .values(consumed_at_ms=consumed_at)
            )
            if updated.rowcount != 1:
                raise NotFound
            await self._append_audit(session, project_id, run_id, actor, "response_access_read", {"ordinal": ordinal, "evidence_hash": grant["evidence_hash"]})
        return {"body": body, "content_type": "application/octet-stream", "status_code": 206 if content_range else 200, "content_range": content_range}

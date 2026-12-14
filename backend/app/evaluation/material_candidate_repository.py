"""Owner-scoped persistence for immutable, encrypted material candidates."""

from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from app.evaluation import tables as t
from app.evaluation.datasets import QASample, SourceDeclaration, dataset_hash
from app.evaluation.material_artifact_store import MaterialArtifactConflict, MaterialArtifactStorageError, MaterialArtifactStore
from app.evaluation.material_candidate_store import CandidateArtifactBinding, CandidateArtifactStoreError, MaterialCandidateArtifactStore
from app.evaluation.material_candidates import (
    CANDIDATE_QUALITY_RULES_VERSION,
    CandidateBatchArchiveCreate,
    CandidateBatchArchiveMetadata,
    CandidateComponentArchiveMetadata,
    CandidateContentReceipt,
    CandidateInputRow,
    CandidateIssueSummary,
    CandidateOperationReceipt,
    CandidateQualitySummary,
    CandidateReviewDecisionCreate,
    CandidateReviewDecisionMetadata,
    CandidateRevisionCreate,
    CandidateRevisionMetadata,
    CandidateRevisionSummary,
    CandidateSourceBinding,
    MaterialBuildOperationReceipt,
    assess_candidate,
    candidate_hash,
)
from app.evaluation.material_parser import parse_material
from app.evaluation.references import operation_receipt_hash, operation_request_hash
from app.evaluation.repository import Conflict, NotFound

_MANIFEST_VERSION = 1
_CANDIDATE_SCHEMA = "material-candidate.v1"


@dataclass(frozen=True)
class CandidateContentTarget:
    """Private storage binding; never serialize or log this projection."""

    artifact_id: str
    batch_id: str
    component_id: str
    candidate_kind: Literal["input", "reference"]
    revision: int
    content_sha256: str
    size_bytes: int
    retention_until: str


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError
    return parsed.astimezone(UTC)


def _canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _quality_summary(row) -> CandidateQualitySummary:
    raw_issues = row["issue_codes"]
    if isinstance(raw_issues, str):
        raw_issues = json.loads(raw_issues)
    issues = [CandidateIssueSummary.model_validate(issue) for issue in raw_issues]
    return CandidateQualitySummary(
        status=row["status"],
        rules_version=row["rules_version"],
        report_sha256=row["report_sha256"],
        issues=issues,
    )


def _linked_values(row) -> tuple[str | None, str | None]:
    if row["candidate_kind"] == "input":
        return None, None
    return row["linked_input_candidate_id"], row["linked_input_sha256"]


class MaterialCandidateRepository:
    """Persist metadata and quality records while keeping candidate content encrypted."""

    def __init__(self, session_factory, artifact_store: MaterialCandidateArtifactStore, source_store: MaterialArtifactStore | None = None):
        self.sf = session_factory
        self.artifact_store = artifact_store
        self.source_store = source_store

    async def _source_rows(
        self,
        session,
        owner: str,
        batch_id: str,
        component_id: str,
        bindings: list[CandidateSourceBinding],
        retention_until: datetime,
    ) -> dict[str, object]:
        batch = (await session.execute(select(t.material_batches.c.id, t.material_batches.c.status).where(t.material_batches.c.id == batch_id, t.material_batches.c.owner_id == owner))).mappings().first()
        if batch is None:
            raise NotFound
        if batch["status"] != "open":
            raise Conflict
        component = (
            (
                await session.execute(
                    select(t.material_components.c.status).where(
                        t.material_components.c.batch_id == batch_id,
                        t.material_components.c.component_id == component_id,
                    )
                )
            )
            .mappings()
            .first()
        )
        if component is None:
            raise NotFound
        if component["status"] not in {"parsed", "candidate"}:
            raise Conflict

        artifact_ids = [binding.artifact_id for binding in bindings]
        if len(set(artifact_ids)) != len(artifact_ids):
            raise Conflict
        result = await session.execute(
            select(
                t.material_artifacts.c.id,
                t.material_artifacts.c.status,
                t.material_artifacts.c.parse_status,
                t.material_artifacts.c.sha256,
                t.material_artifacts.c.parser_version,
                t.material_artifacts.c.retention_until,
            )
            .select_from(
                t.material_artifacts.join(
                    t.material_artifact_components,
                    (t.material_artifacts.c.batch_id == t.material_artifact_components.c.batch_id) & (t.material_artifacts.c.id == t.material_artifact_components.c.artifact_id),
                )
            )
            .where(
                t.material_artifacts.c.batch_id == batch_id,
                t.material_artifact_components.c.component_id == component_id,
                t.material_artifacts.c.id.in_(artifact_ids),
            )
        )
        artifact_rows = {row["id"]: row for row in result.mappings()}
        if len(artifact_rows) != len(bindings):
            raise Conflict

        now = _now()
        if retention_until.tzinfo is None or retention_until.utcoffset() is None or retention_until <= now:
            raise Conflict
        for binding in bindings:
            source = artifact_rows.get(binding.artifact_id)
            if source is None or source["status"] != "uploaded" or source["parse_status"] != "parsed" or source["sha256"] != binding.artifact_sha256 or source["parser_version"] != binding.parser_version:
                raise Conflict
            try:
                source_retention = _datetime(source["retention_until"])
            except (TypeError, ValueError):
                raise Conflict from None
            if retention_until > source_retention:
                raise Conflict
        return artifact_rows

    async def _linked_input(self, session, owner: str, batch_id: str, component_id: str, payload: CandidateRevisionCreate):
        if payload.candidate_kind == "input":
            return None
        row = (
            (
                await session.execute(
                    select(t.material_candidate_revisions).where(
                        t.material_candidate_revisions.c.id == payload.input_revision_id,
                        t.material_candidate_revisions.c.content_sha256 == payload.input_revision_hash,
                        t.material_candidate_revisions.c.owner_id == owner,
                        t.material_candidate_revisions.c.batch_id == batch_id,
                        t.material_candidate_revisions.c.component_id == component_id,
                        t.material_candidate_revisions.c.candidate_kind == "input",
                    )
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise Conflict
        return dict(row)

    async def _latest_revision(self, session, batch_id: str, component_id: str, kind: str) -> int:
        rows = await session.execute(
            select(t.material_candidate_revisions.c.revision).where(
                t.material_candidate_revisions.c.batch_id == batch_id,
                t.material_candidate_revisions.c.component_id == component_id,
                t.material_candidate_revisions.c.candidate_kind == kind,
            )
        )
        return max((row[0] for row in rows), default=0)

    async def _operation_available(self, session, operation_id: UUID) -> None:
        value = str(operation_id)
        candidate = (await session.execute(select(t.material_candidate_revisions.c.id).where(t.material_candidate_revisions.c.operation_id == value))).first()
        opened = (await session.execute(select(t.material_candidate_content_receipts.c.operation_id).where(t.material_candidate_content_receipts.c.operation_id == value))).first()
        if candidate is not None or opened is not None:
            raise Conflict

    @staticmethod
    def _manifest(bindings: list[CandidateSourceBinding]) -> tuple[dict, str]:
        artifact_ids = [binding.artifact_id for binding in bindings]
        if len(set(artifact_ids)) != len(artifact_ids):
            raise Conflict
        manifest_bindings = []
        for binding in bindings:
            locations = [location.model_dump() if hasattr(location, "model_dump") else dict(location) for location in binding.source_locations]
            canonical_locations = [(_canonical(location), location) for location in locations]
            canonical_locations.sort(key=lambda item: item[0])
            if len({encoded for encoded, _ in canonical_locations}) != len(canonical_locations):
                raise Conflict
            manifest_bindings.append(
                {
                    "artifact_id": binding.artifact_id,
                    "artifact_sha256": binding.artifact_sha256,
                    "parser_version": binding.parser_version,
                    "source_locations": [location for _, location in canonical_locations],
                }
            )
        manifest_bindings.sort(key=lambda item: item["artifact_id"])
        manifest = {"version": _MANIFEST_VERSION, "bindings": manifest_bindings}
        return manifest, hashlib.sha256(_canonical(manifest)).hexdigest()

    async def create_revision(
        self,
        owner: str,
        batch_id: str,
        component_id: str,
        payload: CandidateRevisionCreate,
        *,
        actor_id: str,
    ) -> CandidateRevisionMetadata:
        if not isinstance(payload, CandidateRevisionCreate):
            raise ValueError("Invalid candidate request")
        if not actor_id or len(actor_id) > 64:
            raise ValueError("Invalid actor")
        manifest, manifest_hash = self._manifest(payload.source_bindings)
        rows = payload.input_rows if payload.candidate_kind == "input" else payload.reference_rows
        if rows is None:
            raise ValueError("Invalid candidate request")

        async with self.sf() as session:
            await self._source_rows(session, owner, batch_id, component_id, payload.source_bindings, payload.retention_until)
            current_revision = await self._latest_revision(session, batch_id, component_id, payload.candidate_kind)
            if current_revision != payload.expected_previous_revision:
                raise Conflict
            await self._operation_available(session, payload.operation_id)
            linked_input = await self._linked_input(session, owner, batch_id, component_id, payload)

        linked_input_ids: set[str] | None = None
        if linked_input is not None:
            input_binding = CandidateArtifactBinding(
                owner_id=owner,
                batch_id=batch_id,
                component_id=component_id,
                candidate_kind="input",
                revision=linked_input["revision"],
            )
            input_bytes = await asyncio.to_thread(
                self.artifact_store.read,
                linked_input["artifact_id"],
                linked_input["content_sha256"],
                linked_input["size_bytes"],
                input_binding,
            )
            try:
                input_document = json.loads(input_bytes)
                if input_document.get("schema") != _CANDIDATE_SCHEMA or input_document.get("candidate_kind") != "input":
                    raise ValueError
                input_rows = input_document["rows"]
                linked_input_ids = {row["sample_id"] for row in input_rows if isinstance(row.get("sample_id"), str)}
                if len(linked_input_ids) != len(input_rows):
                    raise ValueError
            except (UnicodeDecodeError, json.JSONDecodeError, AttributeError, KeyError, TypeError, ValueError):
                raise Conflict from None

        linked_revision_id = linked_input["id"] if linked_input else None
        linked_hash = linked_input["content_sha256"] if linked_input else None
        independently_computed_hash = candidate_hash(
            payload.candidate_kind,
            rows,
            manifest_hash,
            linked_input_revision_id=linked_revision_id,
            linked_input_hash=linked_hash,
        )
        quality = assess_candidate(
            payload.candidate_kind,
            rows,
            source_manifest_hash=manifest_hash,
            linked_input_sample_ids=linked_input_ids,
            linked_input_revision_id=linked_revision_id,
            linked_input_hash=linked_hash,
            rules_version=CANDIDATE_QUALITY_RULES_VERSION,
        )
        if quality.candidate_hash != independently_computed_hash or quality.rules_version != CANDIDATE_QUALITY_RULES_VERSION:
            raise Conflict

        canonical_document = {
            "schema": _CANDIDATE_SCHEMA,
            "candidate_kind": payload.candidate_kind,
            "rows": [row.model_dump(mode="json", exclude_none=True) for row in rows],
            "source_locator_manifest": manifest,
        }
        plaintext = _canonical(canonical_document)
        artifact_id = f"cand_{secrets.token_hex(16)}"
        revision = payload.expected_previous_revision + 1
        artifact_binding = CandidateArtifactBinding(
            owner_id=owner,
            batch_id=batch_id,
            component_id=component_id,
            candidate_kind=payload.candidate_kind,
            revision=revision,
        )
        artifact_receipt = await asyncio.to_thread(self.artifact_store.write, artifact_id, plaintext, artifact_binding)
        expected_size = len(plaintext)
        expected_content_hash = hashlib.sha256(plaintext).hexdigest()
        if artifact_receipt.get("artifact_id") != artifact_id or artifact_receipt.get("sha256") != expected_content_hash or artifact_receipt.get("size_bytes") != expected_size or not isinstance(artifact_receipt.get("key_version"), str):
            raise Conflict

        revision_id = uuid4().hex
        created_at = _iso(_now())
        issue_codes = [CandidateIssueSummary(code=issue.code, sample_id=issue.sample_id).model_dump(mode="json", exclude_none=True) for issue in quality.issues]
        revision_values = {
            "id": revision_id,
            "batch_id": batch_id,
            "component_id": component_id,
            "candidate_kind": payload.candidate_kind,
            "revision": revision,
            "operation_id": str(payload.operation_id),
            "owner_id": owner,
            "artifact_id": artifact_id,
            "content_sha256": expected_content_hash,
            "size_bytes": expected_size,
            "key_version": artifact_receipt["key_version"],
            "source_manifest_version": _MANIFEST_VERSION,
            "source_manifest_sha256": manifest_hash,
            "authorization_basis": payload.authorization_basis,
            "purpose": payload.purpose,
            "sensitivity": payload.sensitivity,
            "retention_until": _iso(payload.retention_until),
            "actor_id": actor_id,
            "created_at": created_at,
            "linked_input_candidate_id": linked_revision_id,
            "linked_input_kind": "input" if linked_input is not None else None,
            "linked_input_revision": linked_input["revision"] if linked_input is not None else None,
            "linked_input_sha256": linked_hash,
        }
        report_values = {
            "id": uuid4().hex,
            "candidate_revision_id": revision_id,
            "candidate_revision": revision,
            "candidate_content_sha256": artifact_receipt["sha256"],
            "candidate_kind": payload.candidate_kind,
            "linked_input_sha256": linked_hash,
            "rules_version": quality.rules_version,
            "report_sha256": quality.report_hash,
            "status": quality.status,
            "issue_codes": issue_codes,
            "actor_id": actor_id,
            "created_at": created_at,
        }

        try:
            async with self.sf() as session:
                async with session.begin():
                    await self._source_rows(session, owner, batch_id, component_id, payload.source_bindings, payload.retention_until)
                    latest = await self._latest_revision(session, batch_id, component_id, payload.candidate_kind)
                    if latest != payload.expected_previous_revision:
                        raise Conflict
                    await self._operation_available(session, payload.operation_id)
                    if linked_input is not None:
                        current_input = await self._linked_input(session, owner, batch_id, component_id, payload)
                        if current_input is None or current_input["id"] != linked_input["id"]:
                            raise Conflict
                    await session.execute(insert(t.material_candidate_revisions).values(**revision_values))
                    await session.execute(insert(t.material_quality_reports).values(**report_values))
                    if payload.candidate_kind == "input":
                        result = await session.execute(
                            update(t.material_components)
                            .where(
                                t.material_components.c.batch_id == batch_id,
                                t.material_components.c.component_id == component_id,
                                t.material_components.c.status.in_(["parsed", "candidate"]),
                            )
                            .values(status="candidate")
                        )
                        if result.rowcount != 1:
                            raise Conflict
        except IntegrityError:
            # The encrypted immutable artifact is intentionally retained for GET-only reconciliation.
            raise Conflict from None

        return self._metadata(revision_values, report_values)

    @staticmethod
    def _metadata(candidate, report) -> CandidateRevisionMetadata:
        linked_id, linked_hash = _linked_values(candidate)
        return CandidateRevisionMetadata(
            revision_id=candidate["id"],
            batch_id=candidate["batch_id"],
            component_id=candidate["component_id"],
            candidate_kind=candidate["candidate_kind"],
            revision=candidate["revision"],
            operation_id=UUID(candidate["operation_id"]),
            content_sha256=candidate["content_sha256"],
            size_bytes=candidate["size_bytes"],
            key_version=candidate["key_version"],
            source_manifest_version=candidate["source_manifest_version"],
            source_manifest_sha256=candidate["source_manifest_sha256"],
            authorization_basis=candidate["authorization_basis"],
            purpose=candidate["purpose"],
            sensitivity=candidate["sensitivity"],
            retention_until=_datetime(candidate["retention_until"]),
            actor_id=candidate["actor_id"],
            created_at=_datetime(candidate["created_at"]),
            linked_input_revision_id=linked_id,
            linked_input_hash=linked_hash,
            quality=CandidateQualitySummary(
                status=report["status"],
                rules_version=report["rules_version"],
                report_sha256=report["report_sha256"],
                issues=[CandidateIssueSummary.model_validate(issue) for issue in report["issue_codes"]],
            ),
        )

    @staticmethod
    def _review_metadata(row) -> CandidateReviewDecisionMetadata:
        return CandidateReviewDecisionMetadata(
            id=row["id"],
            operation_id=UUID(row["operation_id"]),
            batch_id=row["batch_id"],
            component_id=row["component_id"],
            revision=row["revision"],
            decision=row["decision"],
            candidate_revision_id=row["candidate_revision_id"],
            candidate_revision=row["candidate_revision"],
            candidate_hash=row["candidate_sha256"],
            quality_report_hash=row["quality_report_sha256"],
            project_id=row["project_id"],
            project_component_id=row["project_component_id"],
            reason=row["reason"],
            actor_id=row["actor_id"],
            created_at=_datetime(row["created_at"]),
        )

    async def record_review_decision(
        self,
        owner: str,
        batch_id: str,
        component_id: str,
        payload: CandidateReviewDecisionCreate | dict,
        *,
        actor_id: str,
    ) -> CandidateReviewDecisionMetadata:
        if not actor_id or len(actor_id) > 64:
            raise ValueError("Invalid actor")
        if not isinstance(payload, CandidateReviewDecisionCreate):
            payload = CandidateReviewDecisionCreate.model_validate(payload)
        operation_id = str(payload.operation_id)
        request_document = {
            "kind": "review_decision",
            "batch_id": batch_id,
            "component_id": component_id,
            **payload.model_dump(mode="json", exclude={"operation_id"}),
        }
        request_sha256 = operation_request_hash(request_document)
        decision_id = uuid4().hex
        created_at = _iso(_now())

        try:
            async with self.sf() as session:
                async with session.begin():
                    batch = (await session.execute(select(t.material_batches.c.status).where(t.material_batches.c.id == batch_id, t.material_batches.c.owner_id == owner).with_for_update())).mappings().first()
                    if batch is None:
                        raise NotFound
                    if batch["status"] != "open":
                        raise Conflict
                    component = (
                        await session.execute(
                            select(t.material_components.c.component_id).where(
                                t.material_components.c.batch_id == batch_id,
                                t.material_components.c.component_id == component_id,
                            )
                        )
                    ).first()
                    if component is None:
                        raise NotFound
                    prior = (
                        (
                            await session.execute(
                                select(t.material_candidate_review_decisions.c.revision).where(
                                    t.material_candidate_review_decisions.c.batch_id == batch_id,
                                    t.material_candidate_review_decisions.c.component_id == component_id,
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    current_revision = max(prior, default=0)
                    if current_revision != payload.expected_previous_revision:
                        raise Conflict

                    if payload.candidate_revision_id is not None:
                        candidate = (
                            (
                                await session.execute(
                                    select(t.material_candidate_revisions).where(
                                        t.material_candidate_revisions.c.id == payload.candidate_revision_id,
                                        t.material_candidate_revisions.c.batch_id == batch_id,
                                        t.material_candidate_revisions.c.component_id == component_id,
                                        t.material_candidate_revisions.c.owner_id == owner,
                                        t.material_candidate_revisions.c.candidate_kind == "input",
                                        t.material_candidate_revisions.c.revision == payload.candidate_revision,
                                        t.material_candidate_revisions.c.content_sha256 == payload.candidate_hash,
                                    )
                                )
                            )
                            .mappings()
                            .first()
                        )
                        if candidate is None:
                            raise Conflict
                        latest_candidate_revision = await self._latest_revision(session, batch_id, component_id, "input")
                        if latest_candidate_revision != payload.candidate_revision:
                            raise Conflict
                        report = (
                            (
                                await session.execute(
                                    select(t.material_quality_reports).where(
                                        t.material_quality_reports.c.candidate_revision_id == payload.candidate_revision_id,
                                        t.material_quality_reports.c.candidate_content_sha256 == payload.candidate_hash,
                                        t.material_quality_reports.c.report_sha256 == payload.quality_report_hash,
                                    )
                                )
                            )
                            .mappings()
                            .first()
                        )
                        if report is None or (payload.decision == "approved" and report["status"] == "blocked"):
                            raise Conflict
                        if _datetime(candidate["retention_until"]) <= _now():
                            raise Conflict

                    if payload.project_id is not None:
                        target = (
                            await session.execute(
                                select(t.project_components.c.id)
                                .select_from(t.project_components.join(t.projects, t.projects.c.id == t.project_components.c.project_id))
                                .where(
                                    t.project_components.c.project_id == payload.project_id,
                                    t.project_components.c.id == payload.project_component_id,
                                    t.projects.c.owner_id == owner,
                                )
                            )
                        ).first()
                        if target is None:
                            raise NotFound

                    collisions = (await session.execute(select(t.material_candidate_operations.c.operation_id).where(t.material_candidate_operations.c.operation_id == operation_id))).first()
                    if collisions is None:
                        collisions = (await session.execute(select(t.evaluation_dat02_operations.c.operation_id).where(t.evaluation_dat02_operations.c.operation_id == operation_id))).first()
                    if collisions is None:
                        collisions = (await session.execute(select(t.evaluation_dat02_operation_claims.c.operation_id).where(t.evaluation_dat02_operation_claims.c.operation_id == operation_id))).first()
                    if collisions is not None:
                        raise Conflict
                    if (await session.execute(select(t.material_build_operations.c.operation_id).where(t.material_build_operations.c.operation_id == operation_id))).first() is not None:
                        raise Conflict

                    row = {
                        "id": decision_id,
                        "operation_id": operation_id,
                        "batch_id": batch_id,
                        "component_id": component_id,
                        "revision": current_revision + 1,
                        "owner_id": owner,
                        "decision": payload.decision,
                        "candidate_revision_id": payload.candidate_revision_id,
                        "candidate_revision": payload.candidate_revision,
                        "candidate_sha256": payload.candidate_hash,
                        "quality_report_sha256": payload.quality_report_hash,
                        "project_id": payload.project_id,
                        "project_component_id": payload.project_component_id,
                        "reason": payload.reason,
                        "actor_id": actor_id,
                        "request_sha256": request_sha256,
                        "created_at": created_at,
                    }
                    receipt_document = {
                        "operation_id": operation_id,
                        "operation_kind": "review_decision",
                        "owner_id": owner,
                        "batch_id": batch_id,
                        "resource_id": decision_id,
                        "request_sha256": request_sha256,
                        "outcome": "committed",
                        "created_at": created_at,
                    }
                    row["receipt_sha256"] = operation_receipt_hash(receipt_document)
                    await session.execute(insert(t.material_candidate_review_decisions).values(**row))
                    await session.execute(
                        insert(t.material_build_operations).values(
                            operation_id=operation_id,
                            operation_kind="review_decision",
                            owner_id=owner,
                            batch_id=batch_id,
                            resource_id=decision_id,
                            request_sha256=request_sha256,
                            outcome="committed",
                            receipt_sha256=row["receipt_sha256"],
                            created_at=created_at,
                        )
                    )
        except IntegrityError:
            raise Conflict from None
        return self._review_metadata(row)

    async def list_review_decisions(self, owner: str, batch_id: str, component_id: str) -> list[CandidateReviewDecisionMetadata]:
        async with self.sf() as session:
            batch = (await session.execute(select(t.material_batches.c.id).where(t.material_batches.c.id == batch_id, t.material_batches.c.owner_id == owner))).first()
            if batch is None:
                raise NotFound
            component = (await session.execute(select(t.material_components.c.component_id).where(t.material_components.c.batch_id == batch_id, t.material_components.c.component_id == component_id))).first()
            if component is None:
                raise NotFound
            rows = (
                (
                    await session.execute(
                        select(t.material_candidate_review_decisions)
                        .where(t.material_candidate_review_decisions.c.batch_id == batch_id, t.material_candidate_review_decisions.c.component_id == component_id)
                        .order_by(t.material_candidate_review_decisions.c.revision)
                    )
                )
                .mappings()
                .all()
            )
            return [self._review_metadata(row) for row in rows]

    async def archive_batch(
        self,
        owner: str,
        batch_id: str,
        payload: CandidateBatchArchiveCreate | dict,
        *,
        actor_id: str,
    ) -> CandidateBatchArchiveMetadata:
        if not isinstance(payload, CandidateBatchArchiveCreate):
            payload = CandidateBatchArchiveCreate.model_validate(payload)
        if not owner or not actor_id or len(owner) > 64 or len(actor_id) > 64:
            raise ValueError("Invalid archive actor")
        operation_id = str(payload.operation_id)
        request_sha = operation_request_hash(
            {
                "kind": "batch_archive",
                "batch_id": batch_id,
                "project_id": payload.project_id,
                "purpose": payload.purpose,
                "confirmed": payload.confirmed,
            }
        )
        if self.source_store is None:
            raise Conflict

        prepared: list[dict] = []
        reference_candidate_revisions = 0
        async with self.sf() as session:
            operation = (await session.execute(select(t.material_build_operations).where(t.material_build_operations.c.operation_id == operation_id))).mappings().first()
            if operation is not None:
                # Unknown or repeated writes are never replayed. Receipt recovery is GET-only.
                if operation["owner_id"] != owner or operation["operation_kind"] != "batch_archive" or operation["request_sha256"] != request_sha:
                    raise Conflict
                raise Conflict

            batch = (await session.execute(select(t.material_batches).where(t.material_batches.c.id == batch_id, t.material_batches.c.owner_id == owner))).mappings().first()
            if batch is None:
                raise NotFound
            if batch["status"] != "open":
                raise Conflict
            project = (
                await session.execute(
                    select(t.projects.c.id).where(
                        t.projects.c.id == payload.project_id,
                        t.projects.c.owner_id == owner,
                    )
                )
            ).first()
            if project is None:
                raise NotFound
            components = (await session.execute(select(t.material_components).where(t.material_components.c.batch_id == batch_id).order_by(t.material_components.c.component_id))).mappings().all()
            if len(components) != batch["component_count"] or not components:
                raise Conflict

            for component in components:
                decisions = (
                    (
                        await session.execute(
                            select(t.material_candidate_review_decisions)
                            .where(
                                t.material_candidate_review_decisions.c.batch_id == batch_id,
                                t.material_candidate_review_decisions.c.component_id == component["component_id"],
                            )
                            .order_by(t.material_candidate_review_decisions.c.revision)
                        )
                    )
                    .mappings()
                    .all()
                )
                latest = dict(decisions[-1]) if decisions else None
                if latest is None or latest["revision"] != len(decisions) or latest["decision"] not in {"approved", "excluded"}:
                    raise Conflict
                if latest["owner_id"] != owner:
                    raise Conflict
                reference_candidates = (
                    await session.execute(
                        select(t.material_candidate_revisions.c.id).where(
                            t.material_candidate_revisions.c.batch_id == batch_id,
                            t.material_candidate_revisions.c.component_id == component["component_id"],
                            t.material_candidate_revisions.c.candidate_kind == "reference",
                        )
                    )
                ).all()
                reference_candidate_revisions += len(reference_candidates)
                if latest["decision"] == "excluded":
                    prepared.append({"component": dict(component), "decision": latest, "outcome": "excluded"})
                    continue
                if latest["project_id"] != payload.project_id:
                    raise Conflict
                target = (
                    (
                        await session.execute(
                            select(t.project_components.c.id, t.project_components.c.kind).where(
                                t.project_components.c.project_id == payload.project_id,
                                t.project_components.c.id == latest["project_component_id"],
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                if target is None or target["kind"] != component["kind"]:
                    raise Conflict
                candidate = (
                    (
                        await session.execute(
                            select(t.material_candidate_revisions).where(
                                t.material_candidate_revisions.c.id == latest["candidate_revision_id"],
                                t.material_candidate_revisions.c.owner_id == owner,
                                t.material_candidate_revisions.c.batch_id == batch_id,
                                t.material_candidate_revisions.c.component_id == component["component_id"],
                                t.material_candidate_revisions.c.candidate_kind == "input",
                                t.material_candidate_revisions.c.revision == latest["candidate_revision"],
                                t.material_candidate_revisions.c.content_sha256 == latest["candidate_sha256"],
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                report = (
                    (
                        await session.execute(
                            select(t.material_quality_reports).where(
                                t.material_quality_reports.c.candidate_revision_id == latest["candidate_revision_id"],
                                t.material_quality_reports.c.candidate_content_sha256 == latest["candidate_sha256"],
                                t.material_quality_reports.c.report_sha256 == latest["quality_report_sha256"],
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                if candidate is None or report is None or report["status"] == "blocked":
                    raise Conflict
                if await self._latest_revision(session, batch_id, component["component_id"], "input") != candidate["revision"]:
                    raise Conflict
                source_bindings = (
                    (
                        await session.execute(
                            select(
                                t.material_artifacts.c.id,
                                t.material_artifacts.c.file_name,
                                t.material_artifacts.c.status,
                                t.material_artifacts.c.parse_status,
                                t.material_artifacts.c.parser_version,
                                t.material_artifacts.c.retention_until,
                                t.material_artifacts.c.sha256,
                                t.material_artifacts.c.size_bytes,
                            )
                            .select_from(
                                t.material_artifact_components.join(
                                    t.material_artifacts,
                                    (t.material_artifacts.c.batch_id == t.material_artifact_components.c.batch_id) & (t.material_artifacts.c.id == t.material_artifact_components.c.artifact_id),
                                )
                            )
                            .where(
                                t.material_artifact_components.c.batch_id == batch_id,
                                t.material_artifact_components.c.component_id == component["component_id"],
                            )
                        )
                    )
                    .mappings()
                    .all()
                )
                prepared.append(
                    {
                        "component": dict(component),
                        "decision": latest,
                        "outcome": "included",
                        "project_component_id": target["id"],
                        "candidate": dict(candidate),
                        "report": dict(report),
                        "source_rows": {row["id"]: dict(row) for row in source_bindings},
                    }
                )

        included = [item for item in prepared if item["outcome"] == "included"]
        if not included:
            raise Conflict
        now_value = _now()
        for item in included:
            candidate = item["candidate"]
            if _datetime(candidate["retention_until"]) <= now_value:
                raise Conflict
            binding = CandidateArtifactBinding(
                owner_id=owner,
                batch_id=batch_id,
                component_id=item["component"]["component_id"],
                candidate_kind="input",
                revision=candidate["revision"],
            )
            try:
                raw = await asyncio.to_thread(
                    self.artifact_store.read,
                    candidate["artifact_id"],
                    candidate["content_sha256"],
                    candidate["size_bytes"],
                    binding,
                )
            except CandidateArtifactStoreError:
                raise Conflict from None
            try:
                document = json.loads(raw)
                manifest = document["source_locator_manifest"]
                if (
                    document.get("schema") != _CANDIDATE_SCHEMA
                    or document.get("candidate_kind") != "input"
                    or manifest.get("version") != candidate["source_manifest_version"]
                    or hashlib.sha256(_canonical(manifest)).hexdigest() != candidate["source_manifest_sha256"]
                    or not isinstance(manifest.get("bindings"), list)
                ):
                    raise ValueError
                rows = [CandidateInputRow.model_validate(row) for row in document["rows"]]
                if not rows:
                    raise ValueError
                quality = assess_candidate("input", rows, source_manifest_hash=candidate["source_manifest_sha256"])
                if quality.status == "blocked" or quality.report_hash != item["report"]["report_sha256"] or quality.candidate_hash != candidate_hash("input", rows, candidate["source_manifest_sha256"]):
                    raise ValueError
            except (ValueError, TypeError, KeyError):
                raise Conflict from None

            for source in manifest["bindings"]:
                source_row = item["source_rows"].get(source["artifact_id"])
                if (
                    source_row is None
                    or source_row["status"] != "uploaded"
                    or source_row["parse_status"] != "parsed"
                    or source_row["parser_version"] != source["parser_version"]
                    or source_row["sha256"] != source["artifact_sha256"]
                    or datetime.fromisoformat(source_row["retention_until"].replace("Z", "+00:00")).astimezone(UTC) <= now_value
                ):
                    raise Conflict
                try:
                    source_bytes = await asyncio.to_thread(
                        self.source_store.read,
                        source["artifact_id"],
                        expected_sha256=source["artifact_sha256"],
                        expected_size_bytes=source_row["size_bytes"],
                    )
                except (MaterialArtifactConflict, MaterialArtifactStorageError):
                    raise Conflict from None
                parsed = await asyncio.to_thread(parse_material, source_row["file_name"], source_bytes)
                if parsed.status != "parsed":
                    raise Conflict
                available = {_canonical(block.source_location) for block in parsed.blocks}
                if not {_canonical(location) for location in source["source_locations"]} <= available:
                    raise Conflict
            item["rows"] = rows
            item["manifest"] = manifest

        archive_id = uuid4().hex
        dataset_rows = []
        archive_component_rows = []
        for item in prepared:
            decision = item["decision"]
            if item["outcome"] == "excluded":
                archive_component_rows.append(
                    {
                        "archive_id": archive_id,
                        "batch_id": batch_id,
                        "component_id": item["component"]["component_id"],
                        "outcome": "excluded",
                        "project_id": payload.project_id,
                        "project_component_id": None,
                        "dataset_id": None,
                        "review_decision_id": decision["id"],
                        "candidate_revision_id": None,
                        "candidate_sha256": None,
                        "dataset_revision": None,
                        "dataset_hash": None,
                        "reason": decision["reason"],
                    }
                )
                continue
            candidate = item["candidate"]
            source_declaration = SourceDeclaration(
                label=f"Reviewed material batch {batch_id[:8]}",
                reference=f"material-batch:{batch_id}/component:{item['component']['component_id']}",
                authorization_basis="Explicit human review; immutable source mapping retained in the archive receipt",
                attested=True,
            )
            samples = [
                QASample(
                    sample_id=row.sample_id,
                    input=row.input,
                    expected=None,
                    source_ref=row.source_ref,
                    slice_tag=row.slice_tag,
                )
                for row in item["rows"]
            ]
            dataset_id = uuid4().hex
            source_document = source_declaration.model_dump(mode="json")
            content_hash = dataset_hash(source_document, payload.purpose, samples)
            dataset_row = {
                "id": dataset_id,
                "project_id": payload.project_id,
                "name": f"{item['component']['name']} - {batch_id[:8]}",
                "purpose": payload.purpose,
                "source": source_document,
                "revision": 1,
                "status": "draft",
                "sample_count": len(samples),
                "content_hash": content_hash,
                "created_at": _iso(now_value),
                "frozen_at": None,
                "frozen_by": None,
            }
            dataset_rows.append(dataset_row)
            archive_component_rows.append(
                {
                    "archive_id": archive_id,
                    "batch_id": batch_id,
                    "component_id": item["component"]["component_id"],
                    "outcome": "included",
                    "project_id": payload.project_id,
                    "project_component_id": item["project_component_id"],
                    "dataset_id": dataset_id,
                    "review_decision_id": decision["id"],
                    "candidate_revision_id": candidate["id"],
                    "candidate_sha256": candidate["content_sha256"],
                    "dataset_revision": 1,
                    "dataset_hash": content_hash,
                    "reason": decision["reason"],
                }
            )
            item["dataset_row"] = dataset_row
            item["samples"] = samples

        manifest_document = {
            "schema": "material-batch-archive.v1",
            "batch_id": batch_id,
            "project_id": payload.project_id,
            "manifest_component_count": len(prepared),
            "included_component_count": len(included),
            "excluded_component_count": len(prepared) - len(included),
            "unarchived_reference_candidate_revision_count": reference_candidate_revisions,
            "components": [
                {
                    key: row[key]
                    for key in (
                        "component_id",
                        "outcome",
                        "project_id",
                        "project_component_id",
                        "dataset_id",
                        "review_decision_id",
                        "candidate_revision_id",
                        "candidate_sha256",
                        "dataset_revision",
                        "dataset_hash",
                        "reason",
                    )
                }
                for row in archive_component_rows
            ],
        }
        archive_sha = hashlib.sha256(_canonical(manifest_document)).hexdigest()
        now_text = _iso(now_value)
        archive_row = {
            "id": archive_id,
            "batch_id": batch_id,
            "owner_id": owner,
            "operation_id": operation_id,
            "project_id": payload.project_id,
            "manifest_component_count": len(prepared),
            "included_component_count": len(included),
            "excluded_component_count": len(prepared) - len(included),
            "unarchived_reference_candidate_count": reference_candidate_revisions,
            "archive_sha256": archive_sha,
            "created_by": actor_id,
            "created_at": now_text,
        }
        operation_document = {
            "operation_id": operation_id,
            "operation_kind": "batch_archive",
            "owner_id": owner,
            "batch_id": batch_id,
            "resource_id": archive_id,
            "request_sha256": request_sha,
            "outcome": "committed",
            "created_at": now_text,
        }
        operation_receipt_hash_value = operation_receipt_hash(operation_document)

        try:
            async with self.sf() as session:
                async with session.begin():
                    batch = (await session.execute(select(t.material_batches).where(t.material_batches.c.id == batch_id, t.material_batches.c.owner_id == owner).with_for_update())).mappings().first()
                    if batch is None:
                        raise NotFound
                    if batch["status"] != "open" or batch["component_count"] != len(prepared):
                        raise Conflict
                    current_project = (
                        await session.execute(
                            select(t.projects.c.id).where(
                                t.projects.c.id == payload.project_id,
                                t.projects.c.owner_id == owner,
                            )
                        )
                    ).first()
                    if current_project is None:
                        raise NotFound
                    existing_operation = (await session.execute(select(t.material_build_operations).where(t.material_build_operations.c.operation_id == operation_id))).first()
                    if existing_operation is not None:
                        raise Conflict
                    candidate_operation = (await session.execute(select(t.material_candidate_operations.c.operation_id).where(t.material_candidate_operations.c.operation_id == operation_id))).first()
                    dat02_operation = (await session.execute(select(t.evaluation_dat02_operations.c.operation_id).where(t.evaluation_dat02_operations.c.operation_id == operation_id))).first()
                    dat02_claim = (await session.execute(select(t.evaluation_dat02_operation_claims.c.operation_id).where(t.evaluation_dat02_operation_claims.c.operation_id == operation_id))).first()
                    if candidate_operation is not None or dat02_operation is not None or dat02_claim is not None:
                        raise Conflict
                    current_components = (await session.execute(select(t.material_components).where(t.material_components.c.batch_id == batch_id).order_by(t.material_components.c.component_id))).mappings().all()
                    if [row["component_id"] for row in current_components] != [item["component"]["component_id"] for item in prepared]:
                        raise Conflict
                    for item in prepared:
                        decision = (
                            (
                                await session.execute(
                                    select(t.material_candidate_review_decisions)
                                    .where(
                                        t.material_candidate_review_decisions.c.batch_id == batch_id,
                                        t.material_candidate_review_decisions.c.component_id == item["component"]["component_id"],
                                    )
                                    .order_by(t.material_candidate_review_decisions.c.revision.desc())
                                    .limit(1)
                                    .with_for_update()
                                )
                            )
                            .mappings()
                            .first()
                        )
                        if decision is None or decision["id"] != item["decision"]["id"]:
                            raise Conflict
                        if item["outcome"] == "included":
                            candidate = (
                                (
                                    await session.execute(
                                        select(t.material_candidate_revisions)
                                        .where(
                                            t.material_candidate_revisions.c.id == item["candidate"]["id"],
                                            t.material_candidate_revisions.c.owner_id == owner,
                                            t.material_candidate_revisions.c.batch_id == batch_id,
                                            t.material_candidate_revisions.c.component_id == item["component"]["component_id"],
                                            t.material_candidate_revisions.c.candidate_kind == "input",
                                            t.material_candidate_revisions.c.revision == item["candidate"]["revision"],
                                            t.material_candidate_revisions.c.content_sha256 == item["candidate"]["content_sha256"],
                                        )
                                        .with_for_update()
                                    )
                                )
                                .mappings()
                                .first()
                            )
                            report = (
                                (
                                    await session.execute(
                                        select(t.material_quality_reports).where(
                                            t.material_quality_reports.c.candidate_revision_id == item["candidate"]["id"],
                                            t.material_quality_reports.c.candidate_content_sha256 == item["candidate"]["content_sha256"],
                                            t.material_quality_reports.c.report_sha256 == item["report"]["report_sha256"],
                                        )
                                    )
                                )
                                .mappings()
                                .first()
                            )
                            if candidate is None or report is None or report["status"] == "blocked":
                                raise Conflict
                            if await self._latest_revision(session, batch_id, item["component"]["component_id"], "input") != candidate["revision"]:
                                raise Conflict
                            source_ids = [binding["artifact_id"] for binding in item["manifest"]["bindings"]]
                            source_rows = (
                                (
                                    await session.execute(
                                        select(t.material_artifacts.c.id, t.material_artifacts.c.status, t.material_artifacts.c.parse_status, t.material_artifacts.c.sha256, t.material_artifacts.c.retention_until)
                                        .where(t.material_artifacts.c.batch_id == batch_id, t.material_artifacts.c.id.in_(source_ids))
                                        .with_for_update()
                                    )
                                )
                                .mappings()
                                .all()
                            )
                            by_id = {row["id"]: row for row in source_rows}
                            for binding in item["manifest"]["bindings"]:
                                source_row = by_id.get(binding["artifact_id"])
                                if (
                                    source_row is None
                                    or source_row["status"] != "uploaded"
                                    or source_row["parse_status"] != "parsed"
                                    or source_row["sha256"] != binding["artifact_sha256"]
                                    or _datetime(source_row["retention_until"]) <= now_value
                                ):
                                    raise Conflict
                    await session.execute(insert(t.datasets), dataset_rows)
                    for item in prepared:
                        if item["outcome"] == "included":
                            dataset_row = item["dataset_row"]
                            await session.execute(insert(t.samples), [{"dataset_id": dataset_row["id"], **sample.model_dump(exclude={"expected"})} for sample in item["samples"]])
                    await session.execute(insert(t.material_batch_archives).values(**archive_row))
                    await session.execute(insert(t.material_component_archives), archive_component_rows)
                    await session.execute(insert(t.material_build_operations).values(**operation_document, receipt_sha256=operation_receipt_hash_value))
                    archived = await session.execute(
                        update(t.material_batches)
                        .where(t.material_batches.c.id == batch_id, t.material_batches.c.owner_id == owner, t.material_batches.c.status == "open")
                        .values(status="archived", archived_at=now_text, updated_at=now_text)
                    )
                    if archived.rowcount != 1:
                        raise Conflict
                    for item in prepared:
                        await session.execute(
                            update(t.material_components)
                            .where(t.material_components.c.batch_id == batch_id, t.material_components.c.component_id == item["component"]["component_id"], t.material_components.c.status != "archived")
                            .values(status="archived", reason=item["decision"]["reason"] if item["outcome"] == "excluded" else None)
                        )
                    for row in dataset_rows:
                        await session.execute(insert(t.audit).values(id=uuid4().hex, project_id=payload.project_id, dataset_id=row["id"], actor=owner, action="dataset_archived_from_material_batch", revision=1, at=now_text))
        except IntegrityError:
            raise Conflict from None
        return await self.get_batch_archive_receipt(owner, payload.operation_id, request_sha)

    async def get_batch_archive_receipt(self, owner: str, operation_id: UUID, expected_request_sha256: str | None = None) -> CandidateBatchArchiveMetadata:
        if not isinstance(operation_id, UUID):
            raise ValueError("Invalid operation ID")
        async with self.sf() as session:
            operation = (
                (
                    await session.execute(
                        select(t.material_build_operations).where(
                            t.material_build_operations.c.operation_id == str(operation_id),
                            t.material_build_operations.c.owner_id == owner,
                            t.material_build_operations.c.operation_kind == "batch_archive",
                        )
                    )
                )
                .mappings()
                .first()
            )
            if operation is None:
                raise NotFound
            if expected_request_sha256 is not None and operation["request_sha256"] != expected_request_sha256:
                raise Conflict
            archive = (await session.execute(select(t.material_batch_archives).where(t.material_batch_archives.c.id == operation["resource_id"], t.material_batch_archives.c.owner_id == owner))).mappings().first()
            if archive is None:
                raise Conflict
            rows = (await session.execute(select(t.material_component_archives).where(t.material_component_archives.c.archive_id == archive["id"]).order_by(t.material_component_archives.c.component_id))).mappings().all()
            manifest_document = {
                "schema": "material-batch-archive.v1",
                "batch_id": archive["batch_id"],
                "project_id": archive["project_id"],
                "manifest_component_count": archive["manifest_component_count"],
                "included_component_count": archive["included_component_count"],
                "excluded_component_count": archive["excluded_component_count"],
                "unarchived_reference_candidate_revision_count": archive["unarchived_reference_candidate_count"],
                "components": [
                    {
                        key: row[key]
                        for key in (
                            "component_id",
                            "outcome",
                            "project_id",
                            "project_component_id",
                            "dataset_id",
                            "review_decision_id",
                            "candidate_revision_id",
                            "candidate_sha256",
                            "dataset_revision",
                            "dataset_hash",
                            "reason",
                        )
                    }
                    for row in rows
                ],
            }
            receipt_document = {key: operation[key] for key in ("operation_id", "operation_kind", "owner_id", "batch_id", "resource_id", "request_sha256", "outcome", "created_at")}
            if (
                operation_receipt_hash(receipt_document) != operation["receipt_sha256"]
                or operation["batch_id"] != archive["batch_id"]
                or hashlib.sha256(_canonical(manifest_document)).hexdigest() != archive["archive_sha256"]
                or len(rows) != archive["manifest_component_count"]
                or sum(row["outcome"] == "included" for row in rows) != archive["included_component_count"]
                or sum(row["outcome"] == "excluded" for row in rows) != archive["excluded_component_count"]
            ):
                raise Conflict
            components = [
                CandidateComponentArchiveMetadata(
                    component_id=row["component_id"],
                    outcome=row["outcome"],
                    project_id=row["project_id"],
                    project_component_id=row["project_component_id"],
                    dataset_id=row["dataset_id"],
                    review_decision_id=row["review_decision_id"],
                    candidate_revision_id=row["candidate_revision_id"],
                    candidate_hash=row["candidate_sha256"],
                    input_revision_id=None,
                    input_hash=None,
                    dataset_hash=row["dataset_hash"],
                    reason=row["reason"],
                )
                for row in rows
            ]
            result = CandidateBatchArchiveMetadata(
                id=archive["id"],
                operation_id=UUID(operation["operation_id"]),
                batch_id=archive["batch_id"],
                project_id=archive["project_id"],
                manifest_component_count=archive["manifest_component_count"],
                included_component_count=archive["included_component_count"],
                excluded_component_count=archive["excluded_component_count"],
                unarchived_reference_candidate_count=archive["unarchived_reference_candidate_count"],
                archive_sha256=archive["archive_sha256"],
                components=components,
                created_at=_datetime(archive["created_at"]),
            )
            return result

    async def get_build_operation_receipt(self, owner: str, operation_id: UUID) -> MaterialBuildOperationReceipt:
        if not isinstance(operation_id, UUID):
            raise ValueError("Invalid operation ID")
        async with self.sf() as session:
            row = (await session.execute(select(t.material_build_operations).where(t.material_build_operations.c.operation_id == str(operation_id), t.material_build_operations.c.owner_id == owner))).mappings().first()
            if row is None:
                raise NotFound
            row = dict(row)
            if operation_receipt_hash({key: row[key] for key in ("operation_id", "operation_kind", "owner_id", "batch_id", "resource_id", "request_sha256", "outcome", "created_at")}) != row["receipt_sha256"]:
                raise Conflict
            return MaterialBuildOperationReceipt(
                operation_id=UUID(row["operation_id"]),
                operation_kind=row["operation_kind"],
                batch_id=row["batch_id"],
                resource_id=row["resource_id"],
                outcome=row["outcome"],
                created_at=_datetime(row["created_at"]),
            )

    async def list_revisions(
        self,
        owner: str,
        batch_id: str,
        component_id: str,
        kind: Literal["input", "reference"],
    ) -> list[CandidateRevisionSummary]:
        async with self.sf() as session:
            exists = (
                await session.execute(
                    select(t.material_batches.c.id)
                    .select_from(
                        t.material_batches.join(
                            t.material_components,
                            t.material_batches.c.id == t.material_components.c.batch_id,
                        )
                    )
                    .where(
                        t.material_batches.c.id == batch_id,
                        t.material_batches.c.owner_id == owner,
                        t.material_components.c.component_id == component_id,
                    )
                )
            ).first()
            if exists is None:
                raise NotFound
            candidates = (
                (
                    await session.execute(
                        select(t.material_candidate_revisions)
                        .where(
                            t.material_candidate_revisions.c.owner_id == owner,
                            t.material_candidate_revisions.c.batch_id == batch_id,
                            t.material_candidate_revisions.c.component_id == component_id,
                            t.material_candidate_revisions.c.candidate_kind == kind,
                        )
                        .order_by(t.material_candidate_revisions.c.revision)
                    )
                )
                .mappings()
                .all()
            )
            summaries = []
            for candidate in candidates:
                report = (await session.execute(select(t.material_quality_reports).where(t.material_quality_reports.c.candidate_revision_id == candidate["id"]))).mappings().first()
                if report is None:
                    raise Conflict
                metadata = self._metadata(candidate, report)
                summaries.append(
                    CandidateRevisionSummary(
                        revision_id=metadata.revision_id,
                        batch_id=metadata.batch_id,
                        component_id=metadata.component_id,
                        candidate_kind=metadata.candidate_kind,
                        revision=metadata.revision,
                        operation_id=metadata.operation_id,
                        content_sha256=metadata.content_sha256,
                        source_manifest_version=metadata.source_manifest_version,
                        source_manifest_sha256=metadata.source_manifest_sha256,
                        authorization_basis=metadata.authorization_basis,
                        purpose=metadata.purpose,
                        sensitivity=metadata.sensitivity,
                        retention_until=metadata.retention_until,
                        actor_id=metadata.actor_id,
                        created_at=metadata.created_at,
                        linked_input_revision_id=metadata.linked_input_revision_id,
                        linked_input_hash=metadata.linked_input_hash,
                        quality=metadata.quality,
                    )
                )
            return summaries

    async def get_revision_metadata(self, owner: str, batch_id: str, revision_id: str) -> CandidateRevisionMetadata:
        async with self.sf() as session:
            candidate = (
                (
                    await session.execute(
                        select(t.material_candidate_revisions).where(
                            t.material_candidate_revisions.c.owner_id == owner,
                            t.material_candidate_revisions.c.batch_id == batch_id,
                            t.material_candidate_revisions.c.id == revision_id,
                        )
                    )
                )
                .mappings()
                .first()
            )
            if candidate is None:
                raise NotFound
            report = (await session.execute(select(t.material_quality_reports).where(t.material_quality_reports.c.candidate_revision_id == revision_id))).mappings().first()
            if report is None:
                raise Conflict
            return self._metadata(candidate, report)

    async def get_content_target(self, owner: str, revision_id: str) -> CandidateContentTarget:
        """Return the private storage binding needed after a durable open receipt."""
        async with self.sf() as session:
            row = (
                (
                    await session.execute(
                        select(
                            t.material_candidate_revisions.c.batch_id,
                            t.material_candidate_revisions.c.component_id,
                            t.material_candidate_revisions.c.candidate_kind,
                            t.material_candidate_revisions.c.revision,
                            t.material_candidate_revisions.c.artifact_id,
                            t.material_candidate_revisions.c.content_sha256,
                            t.material_candidate_revisions.c.size_bytes,
                            t.material_candidate_revisions.c.retention_until,
                        ).where(
                            t.material_candidate_revisions.c.owner_id == owner,
                            t.material_candidate_revisions.c.id == revision_id,
                        )
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                raise NotFound
            return CandidateContentTarget(**dict(row))

    async def record_content_open(
        self,
        owner: str,
        revision_id: str,
        operation_id: UUID,
        *,
        actor_id: str,
    ) -> CandidateContentReceipt:
        if not isinstance(operation_id, UUID) or not actor_id or len(actor_id) > 64:
            raise ValueError("Invalid content-open receipt")
        now = _iso(_now())
        try:
            async with self.sf() as session:
                async with session.begin():
                    candidate = (
                        (
                            await session.execute(
                                select(t.material_candidate_revisions).where(
                                    t.material_candidate_revisions.c.id == revision_id,
                                    t.material_candidate_revisions.c.owner_id == owner,
                                )
                            )
                        )
                        .mappings()
                        .first()
                    )
                    if candidate is None:
                        raise NotFound
                    await self._operation_available(session, operation_id)
                    receipt_values = {
                        "operation_id": str(operation_id),
                        "candidate_revision_id": revision_id,
                        "owner_id": owner,
                        "content_sha256": candidate["content_sha256"],
                        "actor_id": actor_id,
                        "created_at": now,
                    }
                    await session.execute(insert(t.material_candidate_content_receipts).values(**receipt_values))
        except IntegrityError:
            raise Conflict from None
        return CandidateContentReceipt(
            operation_id=operation_id,
            revision_id=revision_id,
            content_sha256=receipt_values["content_sha256"],
            actor_id=actor_id,
            created_at=_datetime(now),
        )

    async def get_operation_receipt(self, owner: str, operation_id: UUID) -> CandidateOperationReceipt:
        if not isinstance(operation_id, UUID):
            raise ValueError("Invalid operation id")
        operation = str(operation_id)
        async with self.sf() as session:
            candidate = (
                (
                    await session.execute(
                        select(t.material_candidate_revisions).where(
                            t.material_candidate_revisions.c.owner_id == owner,
                            t.material_candidate_revisions.c.operation_id == operation,
                        )
                    )
                )
                .mappings()
                .first()
            )
            if candidate is not None:
                return CandidateOperationReceipt(
                    operation_id=operation_id,
                    operation_kind="candidate_create",
                    candidate_revision_id=candidate["id"],
                    content_sha256=candidate["content_sha256"],
                    actor_id=candidate["actor_id"],
                    created_at=_datetime(candidate["created_at"]),
                )
            opened = (
                (
                    await session.execute(
                        select(t.material_candidate_content_receipts).where(
                            t.material_candidate_content_receipts.c.owner_id == owner,
                            t.material_candidate_content_receipts.c.operation_id == operation,
                        )
                    )
                )
                .mappings()
                .first()
            )
            if opened is None:
                raise NotFound
            return CandidateOperationReceipt(
                operation_id=operation_id,
                operation_kind="content_open",
                candidate_revision_id=opened["candidate_revision_id"],
                content_sha256=opened["content_sha256"],
                actor_id=opened["actor_id"],
                created_at=_datetime(opened["created_at"]),
            )

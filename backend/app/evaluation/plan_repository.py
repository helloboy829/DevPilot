"""Owner-scoped immutable QA plans; preflight only, never HTTP execution."""

import asyncio
import hmac
from uuid import uuid4

from devpilot.qa_json_binding import QAJSONBinding
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from app.evaluation import tables as t
from app.evaluation.datasets import QASample, dataset_hash
from app.evaluation.plans import (
    AcceptancePlanCreate,
    AcceptancePlanDefinition,
    PlanCreate,
    PlanDefinition,
    PlanPreflightError,
    SnapshotAcceptancePlanDefinition,
    SnapshotPlanDefinition,
)
from app.evaluation.reference_repository import ReferenceRepository
from app.evaluation.references import ReferenceSetItem, input_snapshot_hash, reference_set_hash
from app.evaluation.registry import fingerprint, version_key
from app.evaluation.repository import Conflict, NotFound, now
from app.evaluation.request_version_repository import RequestVersionRepository


def _verified_inputs(dataset, rows):
    """Verify gold-bound integrity separately; only input text goes to render()."""
    try:
        samples = [QASample.model_validate(dict(row)) for row in rows]
        if not 1 <= len(samples) <= 500 or len(samples) != dataset["sample_count"] or dataset_hash(dataset["source"], dataset["purpose"], samples) != dataset["content_hash"]:
            raise ValueError
        if len({sample.sample_id for sample in samples}) != len(samples):
            raise ValueError
        return tuple(sample.input for sample in sorted(samples, key=lambda sample: sample.sample_id))
    except (ValueError, TypeError, KeyError):
        raise Conflict from None


async def resolve_input_snapshot(session, project_id: str, input_revision_id: str, expected_hash: str, dataset_id: str, dataset_revision: int, source_dataset_hash: str):
    revision = (
        (
            await session.execute(
                select(t.evaluation_input_revisions).where(
                    t.evaluation_input_revisions.c.id == input_revision_id,
                    t.evaluation_input_revisions.c.project_id == project_id,
                    t.evaluation_input_revisions.c.dataset_id == dataset_id,
                )
            )
        )
        .mappings()
        .first()
    )
    if revision is None or revision["input_hash"] != expected_hash or revision["revision"] != dataset_revision or revision["source_dataset_hash"] != source_dataset_hash or revision["schema_version"] != "qa-input-snapshot.v2":
        raise Conflict
    rows = (
        (
            await session.execute(
                select(t.evaluation_input_revision_samples)
                .where(
                    t.evaluation_input_revision_samples.c.input_revision_id == input_revision_id,
                    t.evaluation_input_revision_samples.c.project_id == project_id,
                )
                .order_by(t.evaluation_input_revision_samples.c.sample_id)
                .limit(501)
            )
        )
        .mappings()
        .all()
    )
    try:
        samples = [QASample.model_validate({key: row[key] for key in ("sample_id", "input", "source_ref", "slice_tag")}) for row in rows]
    except (ValueError, TypeError):
        raise Conflict from None
    if len(samples) != revision["sample_count"] or not samples or len({sample.sample_id for sample in samples}) != len(samples) or input_snapshot_hash(samples) != expected_hash:
        raise Conflict
    return revision, tuple(sample.input for sample in samples), tuple(sample.sample_id for sample in samples), tuple(sample.model_dump(exclude={"expected"}) for sample in samples)


async def validate_reference_binding(session, project_id: str, input_revision_id: str, expected_set_id: str, expected_revision: int, expected_hash: str, required: bool, *, historical: bool = False):
    reference_set = (
        (
            await session.execute(
                select(t.evaluation_reference_sets).where(
                    t.evaluation_reference_sets.c.id == expected_set_id,
                    t.evaluation_reference_sets.c.project_id == project_id,
                    t.evaluation_reference_sets.c.input_revision_id == input_revision_id,
                    t.evaluation_reference_sets.c.revision == expected_revision,
                    t.evaluation_reference_sets.c.reference_set_hash == expected_hash,
                )
            )
        )
        .mappings()
        .first()
    )
    if reference_set is None:
        raise Conflict
    item_rows = (
        (
            await session.execute(
                select(t.evaluation_reference_set_items)
                .where(
                    t.evaluation_reference_set_items.c.reference_set_id == expected_set_id,
                    t.evaluation_reference_set_items.c.project_id == project_id,
                    t.evaluation_reference_set_items.c.input_revision_id == input_revision_id,
                )
                .order_by(t.evaluation_reference_set_items.c.sample_id)
            )
        )
        .mappings()
        .all()
    )
    try:
        items = [
            ReferenceSetItem(
                sample_id=row["sample_id"],
                reference_revision_id=row["reference_revision_id"],
                status=row["status"],
                content_sha256=row["content_sha256"],
            )
            for row in item_rows
        ]
    except ValueError:
        raise Conflict from None
    input_sample_ids = (
        (
            await session.execute(
                select(t.evaluation_input_revision_samples.c.sample_id)
                .where(
                    t.evaluation_input_revision_samples.c.input_revision_id == input_revision_id,
                    t.evaluation_input_revision_samples.c.project_id == project_id,
                )
                .order_by(t.evaluation_input_revision_samples.c.sample_id)
            )
        )
        .scalars()
        .all()
    )
    if len(items) != reference_set["item_count"] or tuple(item.sample_id for item in items) != tuple(input_sample_ids) or reference_set_hash(items) != expected_hash:
        raise Conflict
    for item in items:
        if item.reference_revision_id is None:
            if required:
                raise Conflict
            continue
        revision = (
            (
                await session.execute(
                    select(t.evaluation_reference_revisions).where(
                        t.evaluation_reference_revisions.c.id == item.reference_revision_id,
                        t.evaluation_reference_revisions.c.project_id == project_id,
                        t.evaluation_reference_revisions.c.input_revision_id == input_revision_id,
                        t.evaluation_reference_revisions.c.sample_id == item.sample_id,
                        t.evaluation_reference_revisions.c.content_sha256 == item.content_sha256,
                    )
                )
            )
            .mappings()
            .first()
        )
        if revision is None:
            raise Conflict
        status, _decision_revision = await ReferenceRepository._decision_state(session, dict(revision))
        if required and item.status != "approved":
            raise Conflict
        if not historical and (status == "revoked" or (required and status != "approved")):
            raise Conflict
    return reference_set


async def resolve_plan_snapshots(session, project_id: str, definition: dict, *, historical: bool = False):
    """Resolve and re-verify v2 snapshots; legacy definitions keep their v1 path."""
    input_revision_id = definition.get("input_revision_id")
    if input_revision_id is None:
        if definition.get("schema") in {"qa-json-plan.v3", "qa-json-plan.v4"}:
            raise Conflict
        return None
    revision, inputs, sample_ids, input_rows = await resolve_input_snapshot(
        session,
        project_id,
        input_revision_id,
        definition.get("input_hash"),
        definition.get("dataset_id"),
        definition.get("dataset_revision"),
        definition.get("dataset_hash"),
    )
    reference_set = None
    reference_status_by_sample: dict[str, str] = {}
    reference_set_id = definition.get("reference_set_id")
    if reference_set_id is not None:
        reference_set = await validate_reference_binding(
            session,
            project_id,
            input_revision_id,
            reference_set_id,
            definition.get("reference_set_revision"),
            definition.get("reference_set_hash"),
            definition.get("reference_required") is True,
            historical=historical,
        )
        rows = (
            (
                await session.execute(
                    select(t.evaluation_reference_set_items).where(
                        t.evaluation_reference_set_items.c.reference_set_id == reference_set_id,
                        t.evaluation_reference_set_items.c.project_id == project_id,
                        t.evaluation_reference_set_items.c.input_revision_id == input_revision_id,
                    )
                )
            )
            .mappings()
            .all()
        )
        for row in rows:
            status = row["status"]
            if row["reference_revision_id"] is not None:
                revision_row = (
                    (
                        await session.execute(
                            select(t.evaluation_reference_revisions).where(
                                t.evaluation_reference_revisions.c.id == row["reference_revision_id"],
                                t.evaluation_reference_revisions.c.project_id == project_id,
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                if revision_row is None:
                    raise Conflict
                current_status, _ = await ReferenceRepository._decision_state(session, dict(revision_row))
                if current_status == "revoked":
                    status = "revoked"
            reference_status_by_sample[row["sample_id"]] = status
    return {
        "input_revision": dict(revision),
        "input_samples": input_rows,
        "input_sample_ids": sample_ids,
        "input_hash": definition["input_hash"],
        "reference_set": dict(reference_set) if reference_set is not None else None,
        "reference_set_hash": definition.get("reference_set_hash"),
        "reference_status_by_sample": reference_status_by_sample,
    }


def _preflight(frozen, inputs, payload):
    try:
        count, requested = len(inputs), payload.limits.request_count
        if requested < count or (payload.limits.mode == "effectiveness" and requested != count):
            raise ValueError
        binding = QAJSONBinding.from_dict(payload.binding)
        cycles, remainder = divmod(requested, count)
        total = 0
        for index, question in enumerate(inputs):
            prepared = binding.render(frozen, question)
            total += len(prepared.body.encode("utf-8")) * (cycles + (index < remainder))
            if total > payload.limits.max_total_body_bytes:
                raise ValueError
        return {"sample_count": count, "request_count": requested, "total_body_bytes": total}
    except (ValueError, TypeError, UnicodeError):
        raise PlanPreflightError from None


class PlanRepository(RequestVersionRepository):
    @staticmethod
    async def _advance_owner_result_revision(session, project_id):
        await session.execute(update(t.projects).where(t.projects.c.id == project_id).values(result_revision=t.projects.c.result_revision + 1))

    async def create_plan(self, owner, project_id, component_id, payload: PlanCreate | AcceptancePlanCreate):
        with_criteria = isinstance(payload, AcceptancePlanCreate)
        create_model = AcceptancePlanCreate if with_criteria else PlanCreate
        if payload.input_revision_id is not None:
            definition_model = SnapshotAcceptancePlanDefinition if with_criteria else SnapshotPlanDefinition
        else:
            definition_model = AcceptancePlanDefinition if with_criteria else PlanDefinition
        payload = create_model.model_validate(payload.model_dump(by_alias=True, exclude_none=True))
        try:
            async with self.sf.begin() as session:
                await self._linked_component(session, owner, project_id, component_id)
                version = await self._request_version(session, owner, project_id, payload.request_version_id, protected=True)
                if version["component_id"] != component_id:
                    raise NotFound
                dataset = await self._dataset(session, owner, project_id, payload.dataset_id)
                if version["protected_hash"] != payload.request_protected_hash:
                    raise Conflict
                if payload.input_revision_id is None:
                    if dataset["status"] != "frozen" or dataset["revision"] != payload.dataset_revision or dataset["content_hash"] != payload.dataset_hash:
                        raise Conflict
                    # The legacy path deliberately preserves its v1 expected-inclusive hash behavior.
                    rows = (
                        (
                            await session.execute(
                                select(t.samples.c.sample_id, t.samples.c.input, t.samples.c.source_ref, t.samples.c.slice_tag, t.references.c.expected)
                                .outerjoin(t.references, (t.samples.c.dataset_id == t.references.c.dataset_id) & (t.samples.c.sample_id == t.references.c.sample_id))
                                .where(t.samples.c.dataset_id == dataset["id"])
                                .limit(501)
                            )
                        )
                        .mappings()
                        .all()
                    )
                    inputs = await asyncio.to_thread(_verified_inputs, dataset, rows)
                    sample_ids = ()
                else:
                    _input_revision, inputs, sample_ids, _input_rows = await resolve_input_snapshot(
                        session,
                        project_id,
                        payload.input_revision_id,
                        payload.input_hash,
                        dataset["id"],
                        payload.dataset_revision,
                        payload.dataset_hash,
                    )
                    if payload.reference_set_id is not None:
                        await validate_reference_binding(
                            session,
                            project_id,
                            payload.input_revision_id,
                            payload.reference_set_id,
                            payload.reference_set_revision,
                            payload.reference_set_hash,
                            payload.reference_required is True,
                        )
                    elif payload.reference_required is True:
                        raise Conflict
                frozen = await self._open_request_row(session, owner, version)
                checked = await asyncio.to_thread(_preflight, frozen, inputs, payload)
                definition = definition_model.model_validate(
                    {
                        **payload.model_dump(exclude={"confirmed"}, by_alias=True, exclude_none=True),
                        "schema": ("qa-json-plan.v4" if payload.input_revision_id is not None and with_criteria else "qa-json-plan.v3" if payload.input_revision_id is not None else "qa-json-plan.v2" if with_criteria else "qa-json-plan.v1"),
                        **(
                            {
                                "input_snapshot_schema_version": "qa-input-snapshot.v2",
                                "reference_set_schema_version": "qa-reference-set.v2" if payload.reference_set_id is not None else None,
                            }
                            if payload.input_revision_id is not None
                            else {}
                        ),
                        "scope": "frozen_definition_only",
                        "project_id": project_id,
                        "component_id": component_id,
                        "request_template_fingerprint": frozen.template.fingerprint,
                        "dataset_purpose": dataset["purpose"],
                        "sample_order": "sample_id_ascending_cycle.v1",
                        "evaluation_policy": "human_review_required.v1",
                        "preflight": checked,
                    }
                ).model_dump(by_alias=True, exclude_none=True)
                row = {
                    "id": uuid4().hex,
                    "project_id": project_id,
                    "component_id": component_id,
                    "request_version_id": version["id"],
                    "dataset_id": dataset["id"],
                    "version_label": payload.version_label,
                    "label_key": version_key(payload.version_label),
                    "scope": "frozen_definition_only",
                    "definition": definition,
                    "definition_hash": fingerprint(definition),
                    "created_by": owner,
                    "created_at": now(),
                }
                await session.execute(insert(t.plans).values(**row))
                await session.execute(insert(t.plan_audit).values(id=uuid4().hex, project_id=project_id, plan_id=row["id"], actor=owner, action="plan_frozen", at=now()))
            return self._public_plan(row)
        except IntegrityError:
            raise Conflict from None

    @staticmethod
    def _public_plan(row):
        try:
            definition = row["definition"]
            if not isinstance(definition, dict):
                raise ValueError
            model = {
                "qa-json-plan.v1": PlanDefinition,
                "qa-json-plan.v2": AcceptancePlanDefinition,
                "qa-json-plan.v3": SnapshotPlanDefinition,
                "qa-json-plan.v4": SnapshotAcceptancePlanDefinition,
            }.get(definition.get("schema"))
            if model is None:
                raise ValueError
            validated = model.model_validate(definition).model_dump(by_alias=True, exclude_none=True)
            if definition != validated or not hmac.compare_digest(fingerprint(validated), row["definition_hash"]):
                raise ValueError
            for name in ("project_id", "component_id", "request_version_id", "dataset_id", "version_label", "scope"):
                if row[name] != validated[name]:
                    raise ValueError
            return {key: value for key, value in row.items() if key != "label_key"}
        except (ValueError, TypeError, KeyError):
            raise Conflict from None

    async def list_plans(self, owner, project_id, component_id):
        async with self.sf() as session:
            await self._linked_component(session, owner, project_id, component_id)
            rows = await session.execute(select(t.plans).where(t.plans.c.project_id == project_id, t.plans.c.component_id == component_id).order_by(t.plans.c.created_at, t.plans.c.id))
            return [self._public_plan(dict(row)) for row in rows.mappings()]

    async def _plan(self, session, owner, project_id, plan_id):
        await self._project(session, owner, project_id)
        row = (await session.execute(select(t.plans).where(t.plans.c.project_id == project_id, t.plans.c.id == plan_id))).mappings().first()
        if row is None:
            raise NotFound
        return self._public_plan(dict(row))

    async def get_plan(self, owner, project_id, plan_id):
        async with self.sf() as session:
            return await self._plan(session, owner, project_id, plan_id)

    async def plan_audit(self, owner, project_id, plan_id):
        async with self.sf() as session:
            await self._plan(session, owner, project_id, plan_id)
            rows = await session.execute(select(t.plan_audit).where(t.plan_audit.c.project_id == project_id, t.plan_audit.c.plan_id == plan_id).order_by(t.plan_audit.c.at, t.plan_audit.c.id))
            return [dict(row) for row in rows.mappings()]

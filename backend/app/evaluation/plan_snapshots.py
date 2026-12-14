"""Shared immutable plan snapshot resolution and consumer gates."""

from __future__ import annotations

from sqlalchemy import select

from app.evaluation import tables as t
from app.evaluation.datasets import QASample
from app.evaluation.reference_repository import ReferenceRepository
from app.evaluation.references import ReferenceSetItem, input_snapshot_hash, reference_set_hash
from app.evaluation.repository import Conflict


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
        revision_statement = select(t.evaluation_reference_revisions).where(
            t.evaluation_reference_revisions.c.id == item.reference_revision_id,
            t.evaluation_reference_revisions.c.project_id == project_id,
            t.evaluation_reference_revisions.c.input_revision_id == input_revision_id,
            t.evaluation_reference_revisions.c.sample_id == item.sample_id,
            t.evaluation_reference_revisions.c.content_sha256 == item.content_sha256,
        )
        if not historical:
            # Approval/revocation events lock this same immutable revision row.
            # Serializing new-use validation with a concurrent decision ensures
            # a new plan/run cannot slip past an already-committed revocation.
            revision_statement = revision_statement.with_for_update()
        revision = (await session.execute(revision_statement)).mappings().first()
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
    reference_revision_ids: list[str] = []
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
                reference_revision_ids.append(row["reference_revision_id"])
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
        "reference_revision_ids": tuple(sorted(reference_revision_ids)),
    }

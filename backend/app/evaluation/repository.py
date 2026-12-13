"""Owner-scoped data service. All changes and metadata-only audit commit together."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.evaluation import tables as t
from app.evaluation.datasets import QASample, SourceDeclaration, dataset_hash
from app.evaluation.references import input_snapshot_hash, operation_receipt_hash, operation_request_hash


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def now():
    return datetime.now(UTC).isoformat()


class EvaluationRepository:
    def __init__(self, session_factory):
        self.sf = session_factory

    @staticmethod
    async def _project(session, owner, project_id):
        row = (
            (
                await session.execute(
                    select(t.projects.c.id, t.projects.c.owner_id, t.projects.c.name, t.projects.c.created_at).where(
                        t.projects.c.id == project_id,
                        t.projects.c.owner_id == owner,
                    )
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise NotFound
        return dict(row)

    async def _dataset(self, session, owner, project_id, dataset_id):
        await self._project(session, owner, project_id)
        row = (await session.execute(select(t.datasets).where(t.datasets.c.id == dataset_id, t.datasets.c.project_id == project_id))).mappings().first()
        if row is None:
            raise NotFound
        return dict(row)

    @staticmethod
    async def _audit(session, owner, dataset, action):
        await session.execute(insert(t.audit).values(id=uuid4().hex, project_id=dataset["project_id"], dataset_id=dataset["id"], actor=owner, action=action, revision=dataset["revision"], at=now()))

    async def create_project(self, owner: str, name: str):
        row = {"id": uuid4().hex, "owner_id": owner, "name": name, "created_at": now()}
        async with self.sf.begin() as session:
            await session.execute(insert(t.projects).values(**row))
        return row

    async def list_projects(self, owner):
        async with self.sf() as session:
            rows = await session.execute(select(t.projects).where(t.projects.c.owner_id == owner).order_by(t.projects.c.created_at, t.projects.c.id))
            return [dict(row) for row in rows.mappings()]

    async def create_dataset(self, owner, project_id, name, purpose, source: SourceDeclaration):
        row = {
            "id": uuid4().hex,
            "project_id": project_id,
            "name": name,
            "purpose": purpose,
            "source": source.model_dump(),
            "revision": 1,
            "status": "draft",
            "sample_count": 0,
            "content_hash": None,
            "created_at": now(),
            "frozen_at": None,
            "frozen_by": None,
        }
        async with self.sf.begin() as session:
            await self._project(session, owner, project_id)
            await session.execute(insert(t.datasets).values(**row))
            await self._audit(session, owner, row, "dataset_created")
        return row

    async def list_datasets(self, owner, project_id):
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            rows = await session.execute(select(t.datasets).where(t.datasets.c.project_id == project_id).order_by(t.datasets.c.created_at, t.datasets.c.id))
            return [dict(row) for row in rows.mappings()]

    async def get_dataset(self, owner, project_id, dataset_id):
        async with self.sf() as session:
            return await self._dataset(session, owner, project_id, dataset_id)

    async def read_samples(self, owner, project_id, dataset_id, *, references=False):
        async with self.sf.begin() as session:
            dataset = await self._dataset(session, owner, project_id, dataset_id)
            statement = select(t.samples)
            if references:
                statement = select(t.samples, t.references.c.expected).outerjoin(t.references, (t.samples.c.dataset_id == t.references.c.dataset_id) & (t.samples.c.sample_id == t.references.c.sample_id))
                await self._audit(session, owner, dataset, "references_read")
            rows = await session.execute(statement.where(t.samples.c.dataset_id == dataset_id).order_by(t.samples.c.sample_id))
            return [dict(row) for row in rows.mappings()]

    async def replace_samples(self, owner, project_id, dataset_id, revision: int, samples: list[QASample]):
        async with self.sf.begin() as session:
            dataset = await self._dataset(session, owner, project_id, dataset_id)
            digest = dataset_hash(dataset["source"], dataset["purpose"], samples)
            changed = await session.execute(
                update(t.datasets).where(t.datasets.c.id == dataset_id, t.datasets.c.revision == revision, t.datasets.c.status == "draft").values(revision=revision + 1, sample_count=len(samples), content_hash=digest)
            )
            if changed.rowcount != 1:
                raise Conflict
            await session.execute(delete(t.references).where(t.references.c.dataset_id == dataset_id))
            await session.execute(delete(t.samples).where(t.samples.c.dataset_id == dataset_id))
            await session.execute(insert(t.samples), [{"dataset_id": dataset_id, **s.model_dump(exclude={"expected"})} for s in samples])
            references = [{"dataset_id": dataset_id, "sample_id": s.sample_id, "expected": s.expected} for s in samples if s.expected is not None]
            if references:
                await session.execute(insert(t.references), references)
            dataset.update(revision=revision + 1, sample_count=len(samples), content_hash=digest)
            await self._audit(session, owner, dataset, "samples_replaced")
        return dataset

    async def get_input_snapshot_by_operation_id(self, owner, project_id, operation_id: str):
        """Read-only reconciliation for a previously submitted v2 snapshot freeze."""
        try:
            operation_id = str(UUID(operation_id))
        except (ValueError, AttributeError, TypeError):
            return None
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            receipt = (
                (
                    await session.execute(
                        select(t.evaluation_dat02_operations).where(
                            t.evaluation_dat02_operations.c.project_id == project_id,
                            t.evaluation_dat02_operations.c.operation_id == operation_id,
                        )
                    )
                )
                .mappings()
                .first()
            )
            if receipt is None:
                claim = (
                    (
                        await session.execute(
                            select(t.evaluation_dat02_operation_claims).where(
                                t.evaluation_dat02_operation_claims.c.project_id == project_id,
                                t.evaluation_dat02_operation_claims.c.operation_id == operation_id,
                                t.evaluation_dat02_operation_claims.c.actor_id == owner,
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                if claim is None or claim["operation_kind"] != "input_snapshot_freeze":
                    return None
                claim_document = {key: claim[key] for key in ("operation_id", "project_id", "operation_kind", "resource_id", "request_sha256", "actor_id", "created_at")}
                if operation_receipt_hash(claim_document) != claim["receipt_sha256"]:
                    raise Conflict
                return {
                    "operation_id": claim["operation_id"],
                    "id": claim["resource_id"],
                    "project_id": project_id,
                    "created_by": owner,
                    "schema_version": "qa-input-snapshot.v2",
                    "input_hash": None,
                    "sample_count": 0,
                    "created_at": claim["created_at"],
                    "source_dataset_hash": None,
                    "dataset_id": None,
                    "revision": 0,
                    "status": "unresolved",
                }
            if receipt["operation_kind"] != "input_snapshot_freeze":
                return None
            receipt_document = {key: receipt[key] for key in ("operation_id", "project_id", "operation_kind", "resource_id", "resource_sha256", "request_sha256", "actor_id", "outcome", "created_at")}
            if operation_receipt_hash(receipt_document) != receipt["receipt_sha256"]:
                raise Conflict
            row = (
                (
                    await session.execute(
                        select(t.evaluation_input_revisions).where(
                            t.evaluation_input_revisions.c.project_id == project_id,
                            t.evaluation_input_revisions.c.operation_id == operation_id,
                            t.evaluation_input_revisions.c.id == receipt["resource_id"],
                        )
                    )
                )
                .mappings()
                .first()
            )
            return dict(row) if row is not None else None

    async def list_input_snapshots(self, owner, project_id, dataset_id):
        async with self.sf() as session:
            await self._dataset(session, owner, project_id, dataset_id)
            rows = (
                (
                    await session.execute(
                        select(t.evaluation_input_revisions)
                        .where(t.evaluation_input_revisions.c.project_id == project_id, t.evaluation_input_revisions.c.dataset_id == dataset_id)
                        .order_by(t.evaluation_input_revisions.c.revision, t.evaluation_input_revisions.c.id)
                    )
                )
                .mappings()
                .all()
            )
            return [dict(row) for row in rows]

    async def freeze_input_snapshot(self, owner, project_id, dataset_id, revision: int, input_hash: str, operation_id: str):
        """Persist an immutable v2 input snapshot without changing the v1 dataset freeze state."""
        try:
            operation_id = str(UUID(operation_id))
        except (ValueError, AttributeError, TypeError) as exc:
            raise Conflict from exc
        request_sha256 = operation_request_hash(
            {
                "kind": "input_snapshot_freeze",
                "project_id": project_id,
                "dataset_id": dataset_id,
                "revision": revision,
                "input_hash": input_hash,
            }
        )
        try:
            async with self.sf.begin() as session:
                await self._project(session, owner, project_id)
                existing_operation = (await session.execute(select(t.evaluation_dat02_operations).where(t.evaluation_dat02_operations.c.operation_id == operation_id))).mappings().first()
                if existing_operation is not None:
                    receipt_document = {key: existing_operation[key] for key in ("operation_id", "project_id", "operation_kind", "resource_id", "resource_sha256", "request_sha256", "actor_id", "outcome", "created_at")}
                    if (
                        operation_receipt_hash(receipt_document) != existing_operation["receipt_sha256"]
                        or existing_operation["project_id"] != project_id
                        or existing_operation["actor_id"] != owner
                        or existing_operation["operation_kind"] != "input_snapshot_freeze"
                        or existing_operation["request_sha256"] != request_sha256
                    ):
                        raise Conflict
                    prior = (
                        (
                            await session.execute(
                                select(t.evaluation_input_revisions).where(
                                    t.evaluation_input_revisions.c.id == existing_operation["resource_id"], t.evaluation_input_revisions.c.project_id == project_id, t.evaluation_input_revisions.c.operation_id == operation_id
                                )
                            )
                        )
                        .mappings()
                        .first()
                    )
                    if prior is None:
                        raise Conflict
                    return dict(prior)
                existing_claim = (await session.execute(select(t.evaluation_dat02_operation_claims).where(t.evaluation_dat02_operation_claims.c.operation_id == operation_id))).mappings().first()
                if existing_claim is not None:
                    raise Conflict
                dataset = (await session.execute(select(t.datasets).where(t.datasets.c.id == dataset_id, t.datasets.c.project_id == project_id).with_for_update())).mappings().first()
                if dataset is None:
                    raise NotFound
                dataset = dict(dataset)
                if dataset["status"] != "draft" or dataset["revision"] != revision or dataset["sample_count"] <= 0 or dataset["content_hash"] is None:
                    raise Conflict

                rows = (
                    (
                        await session.execute(
                            select(t.samples, t.references.c.expected)
                            .outerjoin(
                                t.references,
                                (t.samples.c.dataset_id == t.references.c.dataset_id) & (t.samples.c.sample_id == t.references.c.sample_id),
                            )
                            .where(t.samples.c.dataset_id == dataset_id)
                            .order_by(t.samples.c.sample_id)
                        )
                    )
                    .mappings()
                    .all()
                )
                try:
                    persisted = [QASample.model_validate({key: value for key, value in row.items() if key != "dataset_id"}) for row in rows]
                except ValidationError:
                    raise Conflict from None

                if len(persisted) != dataset["sample_count"]:
                    raise Conflict
                if dataset_hash(dataset["source"], dataset["purpose"], persisted) != dataset["content_hash"]:
                    raise Conflict
                if input_snapshot_hash(persisted) != input_hash:
                    raise Conflict

                snapshot_id = uuid4().hex
                snapshot = {
                    "id": snapshot_id,
                    "operation_id": operation_id,
                    "project_id": project_id,
                    "dataset_id": dataset_id,
                    "revision": revision,
                    "source_dataset_hash": dataset["content_hash"],
                    "input_hash": input_hash,
                    "sample_count": len(persisted),
                    "schema_version": "qa-input-snapshot.v2",
                    "created_by": owner,
                    "created_at": now(),
                }
                claim_document = {
                    "operation_id": operation_id,
                    "project_id": project_id,
                    "operation_kind": "input_snapshot_freeze",
                    "resource_id": snapshot_id,
                    "request_sha256": request_sha256,
                    "actor_id": owner,
                    "created_at": snapshot["created_at"],
                }
                await session.execute(
                    insert(t.evaluation_dat02_operation_claims).values(
                        **claim_document,
                        receipt_sha256=operation_receipt_hash(claim_document),
                    )
                )
                await session.execute(insert(t.evaluation_input_revisions).values(**snapshot))
                sample_rows = [
                    {
                        "input_revision_id": snapshot_id,
                        "project_id": project_id,
                        **sample.model_dump(exclude={"expected"}),
                    }
                    for sample in persisted
                ]
                await session.execute(insert(t.evaluation_input_revision_samples), sample_rows)
                operation_document = {
                    "operation_id": operation_id,
                    "project_id": project_id,
                    "operation_kind": "input_snapshot_freeze",
                    "resource_id": snapshot_id,
                    "resource_sha256": input_hash,
                    "request_sha256": request_sha256,
                    "actor_id": owner,
                    "outcome": "committed",
                    "created_at": snapshot["created_at"],
                }
                await session.execute(
                    insert(t.evaluation_dat02_operations).values(
                        **operation_document,
                        receipt_sha256=operation_receipt_hash(operation_document),
                    )
                )
                return snapshot
        except IntegrityError as exc:
            # The (dataset_id, source revision) unique constraint fences concurrent/duplicate freezes.
            raise Conflict from exc

    async def freeze(self, owner, project_id, dataset_id, revision, content_hash):
        async with self.sf.begin() as session:
            dataset = await self._dataset(session, owner, project_id, dataset_id)
            timestamp = now()
            changed = await session.execute(
                update(t.datasets)
                .where(t.datasets.c.id == dataset_id, t.datasets.c.revision == revision, t.datasets.c.status == "draft", t.datasets.c.sample_count > 0, t.datasets.c.content_hash == content_hash)
                .values(status="frozen", revision=revision + 1, frozen_at=timestamp, frozen_by=owner)
            )
            if changed.rowcount != 1:
                raise Conflict
            # Recompute from the locked, persisted rows, not client assertions.
            rows = (
                (
                    await session.execute(
                        select(t.samples, t.references.c.expected)
                        .outerjoin(t.references, (t.samples.c.dataset_id == t.references.c.dataset_id) & (t.samples.c.sample_id == t.references.c.sample_id))
                        .where(t.samples.c.dataset_id == dataset_id)
                    )
                )
                .mappings()
                .all()
            )
            try:
                persisted = [QASample.model_validate({k: v for k, v in row.items() if k != "dataset_id"}) for row in rows]
            except ValidationError:
                raise Conflict from None
            if len(persisted) != dataset["sample_count"] or dataset_hash(dataset["source"], dataset["purpose"], persisted) != content_hash:
                raise Conflict
            dataset.update(status="frozen", revision=revision + 1, frozen_at=timestamp, frozen_by=owner)
            await self._audit(session, owner, dataset, "dataset_frozen")
        return dataset

    async def audit(self, owner, project_id, dataset_id):
        async with self.sf() as session:
            await self._dataset(session, owner, project_id, dataset_id)
            rows = await session.execute(select(t.audit).where(t.audit.c.dataset_id == dataset_id).order_by(t.audit.c.at, t.audit.c.id))
            return [dict(row) for row in rows.mappings()]

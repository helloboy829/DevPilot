"""Owner-scoped immutable reference revisions, decisions, snapshots, and audited reveal."""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError

from app.evaluation import tables as t
from app.evaluation.datasets import QASample
from app.evaluation.material_candidate_store import (
    CandidateArtifactBinding,
    CandidateArtifactStoreError,
    MaterialCandidateArtifactStore,
)
from app.evaluation.references import (
    ReferenceContentInput,
    ReferenceDecisionDTO,
    ReferenceMetadataDTO,
    ReferenceOperationDTO,
    ReferenceRevisionDocument,
    ReferenceSetDTO,
    ReferenceSetItem,
    ReferenceSourceDTO,
    ReferenceStatus,
    input_snapshot_hash,
    operation_receipt_hash,
    operation_request_hash,
    reference_revision_hash,
    reference_set_hash,
)
from app.evaluation.repository import Conflict, NotFound

_MAX_CONTENT_BYTES = 1_048_576
_CONTENT_SCHEMA = "qa-reference-content.v2"
_ALLOWED_PURPOSES = {"reference_review", "automatic_evaluation", "manual_assessment"}


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError
    return parsed.astimezone(UTC)


def _canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _operation(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise Conflict from None


def _artifact_component(input_revision_id: str, sample_id: str) -> str:
    return _sha256(f"{input_revision_id}\0{sample_id}".encode())


def _content_payload(body: str, source: ReferenceSourceDTO) -> bytes:
    return _canonical(
        {
            "schema": _CONTENT_SCHEMA,
            "body": body,
            "source": source.model_dump(mode="json"),
        }
    )


def _decode_content(payload: bytes, expected_source_sha256: str) -> str:
    document = json.loads(payload.decode("utf-8"))
    if not isinstance(document, dict) or set(document) != {"schema", "body", "source"}:
        raise ValueError
    if document["schema"] != _CONTENT_SCHEMA or not isinstance(document["body"], str):
        raise ValueError
    source = ReferenceSourceDTO.model_validate(document["source"])
    if _sha256(_canonical(source.model_dump(mode="json"))) != expected_source_sha256:
        raise ValueError
    if _content_payload(document["body"], source) != payload:
        raise ValueError
    return document["body"]


def self_claim_invalid(terminal, claim) -> bool:
    claim_document = {key: claim[key] for key in ("operation_id", "project_id", "operation_kind", "resource_id", "request_sha256", "actor_id", "created_at")}
    return (
        operation_receipt_hash(claim_document) != claim["receipt_sha256"]
        or claim["project_id"] != terminal["project_id"]
        or claim["operation_kind"] != terminal["operation_kind"]
        or claim["resource_id"] != terminal["resource_id"]
        or claim["request_sha256"] != terminal["request_sha256"]
        or claim["actor_id"] != terminal["actor_id"]
    )


def _artifact_binding(owner: str, project_id: str, input_revision_id: str, sample_id: str, revision: int) -> CandidateArtifactBinding:
    return CandidateArtifactBinding(
        owner_id=owner,
        batch_id=project_id,
        component_id=_artifact_component(input_revision_id, sample_id),
        candidate_kind="reference",
        revision=revision,
    )


class ReferenceRepository:
    def __init__(self, session_factory, artifact_store: MaterialCandidateArtifactStore):
        self.sf = session_factory
        self.artifact_store = artifact_store

    @staticmethod
    async def _record_operation(
        session,
        *,
        operation_id: str,
        project_id: str,
        operation_kind: str,
        resource_id: str,
        resource_sha256: str | None,
        actor_id: str,
        outcome: str,
        created_at: str,
        request_sha256: str,
    ) -> None:
        receipt_document = {
            "operation_id": operation_id,
            "project_id": project_id,
            "operation_kind": operation_kind,
            "resource_id": resource_id,
            "resource_sha256": resource_sha256,
            "request_sha256": request_sha256,
            "actor_id": actor_id,
            "outcome": outcome,
            "created_at": created_at,
        }
        await session.execute(
            insert(t.evaluation_dat02_operations).values(
                **receipt_document,
                receipt_sha256=operation_receipt_hash(receipt_document),
            )
        )

    @staticmethod
    def _verify_claim_binding(terminal: dict, claim: dict) -> None:
        claim_document = {key: claim[key] for key in ("operation_id", "project_id", "operation_kind", "resource_id", "request_sha256", "actor_id", "created_at")}
        if (
            operation_receipt_hash(claim_document) != claim["receipt_sha256"]
            or claim["operation_id"] != terminal["operation_id"]
            or claim["project_id"] != terminal["project_id"]
            or claim["operation_kind"] != terminal["operation_kind"]
            or claim["resource_id"] != terminal["resource_id"]
            or claim["request_sha256"] != terminal["request_sha256"]
            or claim["actor_id"] != terminal["actor_id"]
        ):
            raise Conflict

    async def get_operation_receipt(self, owner: str, project_id: str, operation_id: str) -> ReferenceOperationDTO | None:
        operation_id = _operation(operation_id)
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            row = (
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
            if row is None:
                claim = (
                    (
                        await session.execute(
                            select(t.evaluation_dat02_operation_claims).where(
                                t.evaluation_dat02_operation_claims.c.operation_id == operation_id,
                                t.evaluation_dat02_operation_claims.c.project_id == project_id,
                                t.evaluation_dat02_operation_claims.c.actor_id == owner,
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                if claim is None:
                    return None
                claim_document = {key: claim[key] for key in ("operation_id", "project_id", "operation_kind", "resource_id", "request_sha256", "actor_id", "created_at")}
                if operation_receipt_hash(claim_document) != claim["receipt_sha256"]:
                    raise Conflict
                return ReferenceOperationDTO(
                    operation_id=claim["operation_id"],
                    project_id=claim["project_id"],
                    operation_kind=claim["operation_kind"],
                    resource_id=claim["resource_id"],
                    resource_sha256=None,
                    request_sha256=claim["request_sha256"],
                    actor_id=claim["actor_id"],
                    outcome="unresolved",
                    receipt_sha256=claim["receipt_sha256"],
                    created_at=_parse_time(claim["created_at"]),
                )
            receipt = {key: row[key] for key in ("operation_id", "project_id", "operation_kind", "resource_id", "resource_sha256", "request_sha256", "actor_id", "outcome", "created_at")}
            if operation_receipt_hash(receipt) != row["receipt_sha256"]:
                raise Conflict
            claim = (await session.execute(select(t.evaluation_dat02_operation_claims).where(t.evaluation_dat02_operation_claims.c.operation_id == operation_id))).mappings().first()
            if claim is None:
                raise Conflict
            self._verify_claim_binding(dict(row), dict(claim))
            return ReferenceOperationDTO(
                operation_id=row["operation_id"],
                project_id=row["project_id"],
                operation_kind=row["operation_kind"],
                resource_id=row["resource_id"],
                resource_sha256=row["resource_sha256"],
                request_sha256=row["request_sha256"],
                actor_id=row["actor_id"],
                outcome=row["outcome"],
                receipt_sha256=row["receipt_sha256"],
                created_at=_parse_time(row["created_at"]),
            )

    async def _existing_operation(self, session, owner: str, project_id: str, operation_id: str, operation_kind: str, request_sha256: str):
        row = (await session.execute(select(t.evaluation_dat02_operations).where(t.evaluation_dat02_operations.c.operation_id == operation_id))).mappings().first()
        if row is None:
            claim = (await session.execute(select(t.evaluation_dat02_operation_claims).where(t.evaluation_dat02_operation_claims.c.operation_id == operation_id))).mappings().first()
            if claim is None:
                return None
            claim_document = {key: claim[key] for key in ("operation_id", "project_id", "operation_kind", "resource_id", "request_sha256", "actor_id", "created_at")}
            if operation_receipt_hash(claim_document) != claim["receipt_sha256"] or claim["project_id"] != project_id or claim["actor_id"] != owner:
                raise Conflict
            # Existing pre-write claim without terminal receipt is unresolved. Never replay this operation.
            raise Conflict
        receipt = {key: row[key] for key in ("operation_id", "project_id", "operation_kind", "resource_id", "resource_sha256", "request_sha256", "actor_id", "outcome", "created_at")}
        if operation_receipt_hash(receipt) != row["receipt_sha256"]:
            raise Conflict
        claim = (await session.execute(select(t.evaluation_dat02_operation_claims).where(t.evaluation_dat02_operation_claims.c.operation_id == operation_id))).mappings().first()
        if claim is None:
            raise Conflict
        self._verify_claim_binding(dict(row), dict(claim))
        if row["project_id"] != project_id or row["actor_id"] != owner or row["operation_kind"] != operation_kind or row["request_sha256"] != request_sha256:
            raise Conflict
        return dict(row)

    @staticmethod
    async def _project(session, owner: str, project_id: str) -> None:
        row = (await session.execute(select(t.projects.c.id).where(t.projects.c.id == project_id, t.projects.c.owner_id == owner))).first()
        if row is None:
            raise NotFound

    @staticmethod
    async def _reference(session, project_id: str, reference_revision_id: str, *, lock: bool = False):
        statement = select(t.evaluation_reference_revisions).where(
            t.evaluation_reference_revisions.c.id == reference_revision_id,
            t.evaluation_reference_revisions.c.project_id == project_id,
        )
        if lock:
            statement = statement.with_for_update()
        row = (await session.execute(statement)).mappings().first()
        if row is None:
            raise NotFound
        return dict(row)

    @staticmethod
    async def _latest_reference(session, input_revision_id: str, sample_id: str):
        row = (
            (
                await session.execute(
                    select(t.evaluation_reference_revisions)
                    .where(
                        t.evaluation_reference_revisions.c.input_revision_id == input_revision_id,
                        t.evaluation_reference_revisions.c.sample_id == sample_id,
                    )
                    .order_by(t.evaluation_reference_revisions.c.revision.desc())
                    .limit(1)
                )
            )
            .mappings()
            .first()
        )
        return dict(row) if row is not None else None

    @staticmethod
    async def _decision_state(session, revision: dict) -> tuple[ReferenceStatus, int]:
        rows = (await session.execute(select(t.evaluation_reference_decisions).where(t.evaluation_reference_decisions.c.reference_revision_id == revision["id"]).order_by(t.evaluation_reference_decisions.c.revision))).mappings().all()
        if not rows:
            return "candidate", 0
        previous_status: ReferenceStatus = "candidate"
        for expected_revision, decision in enumerate(rows, start=1):
            if decision["revision"] != expected_revision or decision["reference_revision_id"] != revision["id"] or decision["content_sha256"] != revision["content_sha256"]:
                raise Conflict
            allowed = (previous_status == "candidate" and decision["decision"] in {"approved", "rejected"}) or (previous_status == "approved" and decision["decision"] == "revoked")
            receipt_document = {
                "decision_id": decision["id"],
                "reference_revision_id": decision["reference_revision_id"],
                "revision": decision["revision"],
                "content_sha256": decision["content_sha256"],
                "decision": decision["decision"],
                "actor_id": decision["actor_id"],
                "reason": decision["reason"],
                "operation_id": decision["operation_id"],
                "created_at": decision["created_at"],
            }
            operation = (await session.execute(select(t.evaluation_dat02_operations).where(t.evaluation_dat02_operations.c.operation_id == decision["operation_id"]))).mappings().first()
            if operation is None:
                raise Conflict
            operation_document = {
                key: operation[key]
                for key in (
                    "operation_id",
                    "project_id",
                    "operation_kind",
                    "resource_id",
                    "resource_sha256",
                    "request_sha256",
                    "actor_id",
                    "outcome",
                    "created_at",
                )
            }
            claim = (await session.execute(select(t.evaluation_dat02_operation_claims).where(t.evaluation_dat02_operation_claims.c.operation_id == decision["operation_id"]))).mappings().first()
            expected_request = operation_request_hash(
                {
                    "kind": "decision",
                    "project_id": revision["project_id"],
                    "reference_revision_id": revision["id"],
                    "expected_revision": decision["revision"] - 1,
                    "decision": decision["decision"],
                    "reason_sha256": _sha256(decision["reason"].encode("utf-8")),
                }
            )
            if (
                not allowed
                or _sha256(_canonical(receipt_document)) != decision["receipt_sha256"]
                or operation_receipt_hash(operation_document) != operation["receipt_sha256"]
                or claim is None
                or operation["operation_kind"] != "decision"
                or operation["project_id"] != revision["project_id"]
                or operation["resource_id"] != revision["id"]
                or operation["resource_sha256"] != revision["content_sha256"]
                or operation["actor_id"] != decision["actor_id"]
                or operation["request_sha256"] != expected_request
                or operation["outcome"] != "committed"
                or self_claim_invalid(operation, claim)
            ):
                raise Conflict
            previous_status = decision["decision"]
        return previous_status, rows[-1]["revision"]

    @staticmethod
    def _metadata(revision: dict, status: ReferenceStatus, decision_revision: int) -> ReferenceMetadataDTO:
        return ReferenceMetadataDTO(
            id=revision["id"],
            project_id=revision["project_id"],
            input_revision_id=revision["input_revision_id"],
            sample_id=revision["sample_id"],
            revision=revision["revision"],
            status=status,
            content_sha256=revision["content_sha256"],
            content_bytes=revision["content_bytes"],
            source_sha256=revision["source_sha256"],
            created_by=revision["created_by"],
            created_at=_parse_time(revision["created_at"]),
            decision_revision=decision_revision,
        )

    async def list_input_snapshot_sample_ids(self, owner: str, project_id: str, input_revision_id: str) -> tuple[str, ...]:
        """Return only sample IDs from an integrity-checked immutable input snapshot."""
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            revision = (
                (
                    await session.execute(
                        select(t.evaluation_input_revisions).where(
                            t.evaluation_input_revisions.c.id == input_revision_id,
                            t.evaluation_input_revisions.c.project_id == project_id,
                        )
                    )
                )
                .mappings()
                .first()
            )
            if revision is None:
                raise NotFound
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
            except (TypeError, ValueError):
                raise Conflict from None
            if len(samples) != revision["sample_count"] or not samples or input_snapshot_hash(samples) != revision["input_hash"]:
                raise Conflict
            return tuple(sample.sample_id for sample in samples)

    async def list_reference_metadata(self, owner: str, project_id: str, input_revision_id: str | None = None) -> list[ReferenceMetadataDTO]:
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            statement = select(t.evaluation_reference_revisions).where(t.evaluation_reference_revisions.c.project_id == project_id)
            if input_revision_id is not None:
                statement = statement.where(t.evaluation_reference_revisions.c.input_revision_id == input_revision_id)
            statement = statement.order_by(
                t.evaluation_reference_revisions.c.input_revision_id,
                t.evaluation_reference_revisions.c.sample_id,
                t.evaluation_reference_revisions.c.revision,
            )
            rows = (await session.execute(statement)).mappings().all()
            results = []
            for row in rows:
                revision = dict(row)
                status, decision_revision = await self._decision_state(session, revision)
                results.append(self._metadata(revision, status, decision_revision))
            return results

    async def list_reference_sets(self, owner: str, project_id: str, input_revision_id: str) -> list[ReferenceSetDTO]:
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            input_revision = (
                await session.execute(
                    select(t.evaluation_input_revisions.c.id).where(
                        t.evaluation_input_revisions.c.id == input_revision_id,
                        t.evaluation_input_revisions.c.project_id == project_id,
                    )
                )
            ).first()
            if input_revision is None:
                raise NotFound
            headers = (
                (
                    await session.execute(
                        select(t.evaluation_reference_sets)
                        .where(
                            t.evaluation_reference_sets.c.project_id == project_id,
                            t.evaluation_reference_sets.c.input_revision_id == input_revision_id,
                        )
                        .order_by(t.evaluation_reference_sets.c.revision)
                    )
                )
                .mappings()
                .all()
            )
            result = []
            for row in headers:
                item_rows = (await session.execute(select(t.evaluation_reference_set_items).where(t.evaluation_reference_set_items.c.reference_set_id == row["id"]).order_by(t.evaluation_reference_set_items.c.sample_id))).mappings().all()
                items = [
                    ReferenceSetItem(
                        sample_id=item["sample_id"],
                        status=item["status"],
                        reference_revision_id=item["reference_revision_id"],
                        content_sha256=item["content_sha256"],
                    )
                    for item in item_rows
                ]
                if len(items) != row["item_count"] or reference_set_hash(items) != row["reference_set_hash"]:
                    raise Conflict
                result.append(
                    ReferenceSetDTO(
                        id=row["id"],
                        project_id=project_id,
                        input_revision_id=input_revision_id,
                        revision=row["revision"],
                        operation_id=row["operation_id"],
                        reference_set_hash=row["reference_set_hash"],
                        item_count=row["item_count"],
                        items=items,
                        created_by=row["created_by"],
                        created_at=_parse_time(row["created_at"]),
                    )
                )
            return result

    async def get_reference_set(self, owner: str, project_id: str, reference_set_id: str) -> ReferenceSetDTO:
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            row = (
                (
                    await session.execute(
                        select(t.evaluation_reference_sets).where(
                            t.evaluation_reference_sets.c.id == reference_set_id,
                            t.evaluation_reference_sets.c.project_id == project_id,
                        )
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                raise NotFound
            item_rows = (await session.execute(select(t.evaluation_reference_set_items).where(t.evaluation_reference_set_items.c.reference_set_id == reference_set_id).order_by(t.evaluation_reference_set_items.c.sample_id))).mappings().all()
            items = [
                ReferenceSetItem(
                    sample_id=item["sample_id"],
                    status=item["status"],
                    reference_revision_id=item["reference_revision_id"],
                    content_sha256=item["content_sha256"],
                )
                for item in item_rows
            ]
            if len(items) != row["item_count"] or reference_set_hash(items) != row["reference_set_hash"]:
                raise Conflict
            return ReferenceSetDTO(
                id=row["id"],
                project_id=row["project_id"],
                input_revision_id=row["input_revision_id"],
                revision=row["revision"],
                operation_id=row["operation_id"],
                reference_set_hash=row["reference_set_hash"],
                item_count=row["item_count"],
                items=items,
                created_by=row["created_by"],
                created_at=_parse_time(row["created_at"]),
            )

    async def get_reference_metadata(self, owner: str, project_id: str, reference_revision_id: str) -> ReferenceMetadataDTO:
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            revision = await self._reference(session, project_id, reference_revision_id)
            status, decision_revision = await self._decision_state(session, revision)
            return self._metadata(revision, status, decision_revision)

    async def _claim_operation(
        self,
        owner: str,
        project_id: str,
        operation_id: str,
        operation_kind: str,
        resource_id: str,
        request_sha256: str,
    ) -> None:
        created_at = _iso(_now())
        document = {
            "operation_id": operation_id,
            "project_id": project_id,
            "operation_kind": operation_kind,
            "resource_id": resource_id,
            "request_sha256": request_sha256,
            "actor_id": owner,
            "created_at": created_at,
        }
        try:
            async with self.sf.begin() as session:
                await self._project(session, owner, project_id)
                await session.execute(
                    insert(t.evaluation_dat02_operation_claims).values(
                        **document,
                        receipt_sha256=operation_receipt_hash(document),
                    )
                )
        except IntegrityError as exc:
            # An occupied operation ID is resolved by its receipt only. Never repeat the artifact write.
            raise Conflict from exc

    async def _create_revision(
        self,
        owner: str,
        project_id: str,
        input_revision_id: str,
        sample_id: str,
        expected_previous_revision: int,
        operation_id: str,
        content: ReferenceContentInput,
        source: ReferenceSourceDTO,
    ) -> ReferenceMetadataDTO:
        if not isinstance(content, ReferenceContentInput) or not isinstance(source, ReferenceSourceDTO):
            raise ValueError("Invalid reference candidate")
        operation_id = _operation(operation_id)
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            input_revision = (
                (
                    await session.execute(
                        select(t.evaluation_input_revisions)
                        .where(
                            t.evaluation_input_revisions.c.id == input_revision_id,
                            t.evaluation_input_revisions.c.project_id == project_id,
                        )
                        .with_for_update()
                    )
                )
                .mappings()
                .first()
            )
            if input_revision is None:
                raise NotFound
            sample = (
                await session.execute(
                    select(t.evaluation_input_revision_samples.c.sample_id).where(
                        t.evaluation_input_revision_samples.c.input_revision_id == input_revision_id,
                        t.evaluation_input_revision_samples.c.project_id == project_id,
                        t.evaluation_input_revision_samples.c.sample_id == sample_id,
                    )
                )
            ).first()
            if sample is None:
                raise NotFound
            latest = await self._latest_reference(session, input_revision_id, sample_id)
            previous_revision = latest["revision"] if latest is not None else 0
            revision_number = expected_previous_revision + 1

        binding = _artifact_binding(owner, project_id, input_revision_id, sample_id, revision_number)
        artifact_id = content.artifact_id
        source_sha256 = _sha256(_canonical(source.model_dump(mode="json")))
        if content.plain_text is not None:
            payload = _content_payload(content.plain_text, source)
            if len(payload) > _MAX_CONTENT_BYTES:
                raise ValueError("Reference content exceeds limit")
            content_sha256 = _sha256(payload)
            content_bytes = len(payload)
            request_sha256 = operation_request_hash(
                {
                    "kind": "candidate_create" if expected_previous_revision == 0 else "candidate_replace",
                    "project_id": project_id,
                    "input_revision_id": input_revision_id,
                    "sample_id": sample_id,
                    "expected_previous_revision": expected_previous_revision,
                    "content_sha256": content_sha256,
                    "source_sha256": source_sha256,
                }
            )
        else:
            content_sha256 = content.artifact_sha256
            content_bytes = content.artifact_size_bytes
            request_sha256 = operation_request_hash(
                {
                    "kind": "candidate_create" if expected_previous_revision == 0 else "candidate_replace",
                    "project_id": project_id,
                    "input_revision_id": input_revision_id,
                    "sample_id": sample_id,
                    "expected_previous_revision": expected_previous_revision,
                    "content_sha256": content_sha256,
                    "content_bytes": content_bytes,
                    "artifact_id": artifact_id,
                    "source_sha256": source_sha256,
                }
            )
        operation_kind = "candidate_create" if expected_previous_revision == 0 else "candidate_replace"
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            existing = await self._existing_operation(session, owner, project_id, operation_id, operation_kind, request_sha256)
            if existing is not None:
                existing_revision = await self._reference(session, project_id, existing["resource_id"])
                status, decision_revision = await self._decision_state(session, existing_revision)
                return self._metadata(existing_revision, status, decision_revision)
        if previous_revision != expected_previous_revision:
            raise Conflict
        revision_id = uuid4().hex
        await self._claim_operation(owner, project_id, operation_id, operation_kind, revision_id, request_sha256)

        if content.plain_text is not None:
            artifact_id = f"cand_{uuid4().hex}"
            try:
                receipt = await asyncio.to_thread(self.artifact_store.write, artifact_id, payload, binding)
            except CandidateArtifactStoreError:
                raise Conflict from None
            if receipt.get("sha256") != content_sha256 or receipt.get("size_bytes") != content_bytes:
                raise Conflict
        else:
            try:
                payload = await asyncio.to_thread(
                    self.artifact_store.read,
                    artifact_id,
                    content.artifact_sha256,
                    content.artifact_size_bytes,
                    binding,
                )
                _decode_content(payload, source_sha256)
            except (CandidateArtifactStoreError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                raise Conflict from None

        created_at = _iso(_now())
        revision_doc = ReferenceRevisionDocument(
            schema_version="qa-reference-revision.v2",
            reference_revision_id=revision_id,
            input_revision_id=input_revision_id,
            sample_id=sample_id,
            revision=revision_number,
            content_sha256=content_sha256,
            content_bytes=content_bytes,
            artifact_id=artifact_id,
            source_sha256=source_sha256,
        )
        reference_revision_hash(revision_doc)
        row = {
            "id": revision_id,
            "operation_id": operation_id,
            "project_id": project_id,
            "input_revision_id": input_revision_id,
            "sample_id": sample_id,
            "revision": revision_number,
            "content_sha256": content_sha256,
            "content_bytes": content_bytes,
            "artifact_id": artifact_id,
            "source_sha256": source_sha256,
            "created_by": owner,
            "created_at": created_at,
        }
        try:
            async with self.sf.begin() as session:
                await self._project(session, owner, project_id)
                current_input = (
                    await session.execute(
                        select(t.evaluation_input_revisions.c.id)
                        .where(
                            t.evaluation_input_revisions.c.id == input_revision_id,
                            t.evaluation_input_revisions.c.project_id == project_id,
                        )
                        .with_for_update()
                    )
                ).first()
                if current_input is None:
                    raise NotFound
                latest = await self._latest_reference(session, input_revision_id, sample_id)
                current_revision = latest["revision"] if latest is not None else 0
                if current_revision != expected_previous_revision:
                    raise Conflict
                await session.execute(insert(t.evaluation_reference_revisions).values(**row))
                await self._record_operation(
                    session,
                    operation_id=operation_id,
                    project_id=project_id,
                    operation_kind="candidate_create" if expected_previous_revision == 0 else "candidate_replace",
                    resource_id=revision_id,
                    resource_sha256=content_sha256,
                    actor_id=owner,
                    outcome="committed",
                    created_at=created_at,
                    request_sha256=request_sha256,
                )
        except IntegrityError as exc:
            raise Conflict from exc
        return await self.get_reference_metadata(owner, project_id, revision_id)

    async def create_reference_candidate(
        self,
        owner: str,
        project_id: str,
        input_revision_id: str,
        sample_id: str,
        operation_id: str,
        content: ReferenceContentInput,
        source: ReferenceSourceDTO,
    ) -> ReferenceMetadataDTO:
        return await self._create_revision(owner, project_id, input_revision_id, sample_id, 0, operation_id, content, source)

    async def replace_reference_candidate(
        self,
        owner: str,
        project_id: str,
        reference_revision_id: str,
        expected_previous_revision: int,
        operation_id: str,
        content: ReferenceContentInput,
        source: ReferenceSourceDTO,
    ) -> ReferenceMetadataDTO:
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            previous = await self._reference(session, project_id, reference_revision_id)
        if previous["revision"] != expected_previous_revision:
            raise Conflict
        return await self._create_revision(
            owner,
            project_id,
            previous["input_revision_id"],
            previous["sample_id"],
            expected_previous_revision,
            operation_id,
            content,
            source,
        )

    async def _latest_revision_number(self, project_id: str, input_revision_id: str, sample_id: str) -> int:
        async with self.sf() as session:
            latest = await self._latest_reference(session, input_revision_id, sample_id)
            if latest is None or latest["project_id"] != project_id:
                raise NotFound
            return latest["revision"]

    async def record_reference_decision(
        self,
        owner: str,
        project_id: str,
        reference_revision_id: str,
        expected_revision: int,
        decision: str,
        reason: str,
        operation_id: str,
    ) -> ReferenceDecisionDTO:
        operation_id = _operation(operation_id)
        if decision not in {"approved", "rejected", "revoked"} or not isinstance(reason, str) or not reason.strip() or len(reason) > 1000:
            raise ValueError("Invalid reference decision")
        normalized_reason = reason.strip()
        request_sha256 = operation_request_hash(
            {
                "kind": "decision",
                "project_id": project_id,
                "reference_revision_id": reference_revision_id,
                "expected_revision": expected_revision,
                "decision": decision,
                "reason_sha256": _sha256(normalized_reason.encode("utf-8")),
            }
        )
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            existing = await self._existing_operation(session, owner, project_id, operation_id, "decision", request_sha256)
            if existing is not None:
                row = (await session.execute(select(t.evaluation_reference_decisions).where(t.evaluation_reference_decisions.c.operation_id == operation_id))).mappings().first()
                if row is None:
                    raise Conflict
                return ReferenceDecisionDTO(
                    id=row["id"],
                    reference_revision_id=row["reference_revision_id"],
                    revision=row["revision"],
                    decision=row["decision"],
                    content_sha256=row["content_sha256"],
                    actor_id=row["actor_id"],
                    reason=row["reason"],
                    operation_id=row["operation_id"],
                    receipt_sha256=row["receipt_sha256"],
                    created_at=_parse_time(row["created_at"]),
                )
        row_id = uuid4().hex
        created_at = _iso(_now())
        try:
            async with self.sf.begin() as session:
                await self._project(session, owner, project_id)
                revision = await self._reference(session, project_id, reference_revision_id, lock=True)
                current_status, current_revision = await self._decision_state(session, revision)
                if current_revision != expected_revision:
                    raise Conflict
                allowed = (current_status == "candidate" and decision in {"approved", "rejected"}) or (current_status == "approved" and decision == "revoked")
                if not allowed:
                    raise Conflict
                next_revision = current_revision + 1
                receipt_doc = {
                    "decision_id": row_id,
                    "reference_revision_id": reference_revision_id,
                    "revision": next_revision,
                    "content_sha256": revision["content_sha256"],
                    "decision": decision,
                    "actor_id": owner,
                    "reason": normalized_reason,
                    "operation_id": operation_id,
                    "created_at": created_at,
                }
                receipt_sha256 = _sha256(_canonical(receipt_doc))
                row = {
                    "id": row_id,
                    "revision": next_revision,
                    "project_id": project_id,
                    "reference_revision_id": reference_revision_id,
                    "content_sha256": revision["content_sha256"],
                    "decision": decision,
                    "actor_id": owner,
                    "reason": normalized_reason,
                    "operation_id": operation_id,
                    "receipt_sha256": receipt_sha256,
                    "created_at": created_at,
                }
                claim_document = {
                    "operation_id": operation_id,
                    "project_id": project_id,
                    "operation_kind": "decision",
                    "resource_id": reference_revision_id,
                    "request_sha256": request_sha256,
                    "actor_id": owner,
                    "created_at": created_at,
                }
                claim_document = {
                    "operation_id": operation_id,
                    "project_id": project_id,
                    "operation_kind": "decision",
                    "resource_id": reference_revision_id,
                    "request_sha256": request_sha256,
                    "actor_id": owner,
                    "created_at": created_at,
                }
                await session.execute(
                    insert(t.evaluation_dat02_operation_claims).values(
                        **claim_document,
                        receipt_sha256=operation_receipt_hash(claim_document),
                    )
                )
                await session.execute(insert(t.evaluation_reference_decisions).values(**row))
                await self._record_operation(
                    session,
                    operation_id=operation_id,
                    project_id=project_id,
                    operation_kind="decision",
                    resource_id=reference_revision_id,
                    resource_sha256=revision["content_sha256"],
                    actor_id=owner,
                    outcome="committed",
                    created_at=created_at,
                    request_sha256=request_sha256,
                )
        except IntegrityError as exc:
            raise Conflict from exc
        return ReferenceDecisionDTO(
            id=row["id"],
            reference_revision_id=row["reference_revision_id"],
            revision=row["revision"],
            decision=row["decision"],
            content_sha256=row["content_sha256"],
            actor_id=row["actor_id"],
            reason=row["reason"],
            operation_id=row["operation_id"],
            receipt_sha256=row["receipt_sha256"],
            created_at=_parse_time(row["created_at"]),
        )

    async def read_reference_body(
        self,
        owner: str,
        project_id: str,
        reference_revision_id: str,
        purpose: str,
        operation_id: str,
    ) -> str:
        operation_id = _operation(operation_id)
        if purpose not in _ALLOWED_PURPOSES:
            raise ValueError("Invalid reference access purpose")
        request_sha256 = operation_request_hash(
            {
                "kind": "body_reveal",
                "project_id": project_id,
                "reference_revision_id": reference_revision_id,
                "purpose": purpose,
            }
        )
        # Reconcile the caller's exact ID before any artifact read. A committed
        # reveal receipt is deliberately not permission to disclose the body again.
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            existing = await self._existing_operation(session, owner, project_id, operation_id, "body_reveal", request_sha256)
            if existing is not None:
                raise Conflict
            revision = await self._reference(session, project_id, reference_revision_id)
            status, _ = await self._decision_state(session, revision)
        await self._claim_operation(
            owner,
            project_id,
            operation_id,
            "body_reveal",
            reference_revision_id,
            request_sha256,
        )
        was_authorized = status != "revoked" and (purpose != "automatic_evaluation" or status == "approved")
        body: str | None = None
        artifact_integrity_ok = False
        if was_authorized:
            binding = _artifact_binding(owner, project_id, revision["input_revision_id"], revision["sample_id"], revision["revision"])
            try:
                payload = await asyncio.to_thread(
                    self.artifact_store.read,
                    revision["artifact_id"],
                    revision["content_sha256"],
                    revision["content_bytes"],
                    binding,
                )
                body = _decode_content(payload, revision["source_sha256"])
                artifact_integrity_ok = _sha256(payload) == revision["content_sha256"] and len(payload) == revision["content_bytes"]
            except (CandidateArtifactStoreError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                artifact_integrity_ok = False

        # Re-lock and re-evaluate authorization after off-DB artifact IO. Commit
        # both audit and one-shot operation receipt before releasing plaintext.
        allowed = False
        access_created_at = _iso(_now())
        try:
            async with self.sf.begin() as session:
                await self._project(session, owner, project_id)
                current = await self._reference(session, project_id, reference_revision_id, lock=True)
                current_status, _decision_revision = await self._decision_state(session, current)
                still_authorized = current_status != "revoked" and (purpose != "automatic_evaluation" or current_status == "approved")
                allowed = was_authorized and still_authorized and artifact_integrity_ok and body is not None
                await session.execute(
                    insert(t.evaluation_reference_access_audit).values(
                        id=uuid4().hex,
                        project_id=project_id,
                        reference_revision_id=reference_revision_id,
                        content_sha256=current["content_sha256"],
                        actor_id=owner,
                        purpose=purpose,
                        operation_id=operation_id,
                        outcome="allowed" if allowed else "denied",
                        created_at=access_created_at,
                    )
                )
                await self._record_operation(
                    session,
                    operation_id=operation_id,
                    project_id=project_id,
                    operation_kind="body_reveal",
                    resource_id=reference_revision_id,
                    resource_sha256=current["content_sha256"],
                    actor_id=owner,
                    outcome="allowed" if allowed else "denied",
                    created_at=access_created_at,
                    request_sha256=request_sha256,
                )
        except IntegrityError as exc:
            raise Conflict from exc
        if not allowed or body is None:
            raise Conflict
        return body

    async def build_reference_set(
        self,
        owner: str,
        project_id: str,
        input_revision_id: str,
        required_sample_ids: tuple[str, ...],
        operation_id: str,
    ) -> ReferenceSetDTO:
        operation_id = _operation(operation_id)
        normalized_case_ids = tuple(sorted(required_sample_ids))
        request_sha256 = operation_request_hash(
            {
                "kind": "reference_set_create",
                "project_id": project_id,
                "input_revision_id": input_revision_id,
                "required_sample_ids": list(normalized_case_ids),
            }
        )
        async with self.sf() as session:
            await self._project(session, owner, project_id)
            existing = await self._existing_operation(session, owner, project_id, operation_id, "reference_set_create", request_sha256)
            if existing is not None:
                return await self.get_reference_set(owner, project_id, existing["resource_id"])
        try:
            async with self.sf.begin() as session:
                await self._project(session, owner, project_id)
                input_revision = (
                    (
                        await session.execute(
                            select(t.evaluation_input_revisions)
                            .where(
                                t.evaluation_input_revisions.c.id == input_revision_id,
                                t.evaluation_input_revisions.c.project_id == project_id,
                            )
                            .with_for_update()
                        )
                    )
                    .mappings()
                    .first()
                )
                if input_revision is None:
                    raise NotFound
                samples = (
                    await session.execute(select(t.evaluation_input_revision_samples.c.sample_id).where(t.evaluation_input_revision_samples.c.input_revision_id == input_revision_id).order_by(t.evaluation_input_revision_samples.c.sample_id))
                ).all()
                sample_ids = tuple(row[0] for row in samples)
                if tuple(sorted(required_sample_ids)) != sample_ids or len(set(required_sample_ids)) != len(required_sample_ids):
                    raise Conflict

                items: list[ReferenceSetItem] = []
                for sample_id in sample_ids:
                    latest = await self._latest_reference(session, input_revision_id, sample_id)
                    if latest is None:
                        items.append(ReferenceSetItem(sample_id=sample_id, status="not_provided"))
                        continue
                    status, _decision_revision = await self._decision_state(session, latest)
                    if status == "revoked":
                        raise Conflict
                    items.append(
                        ReferenceSetItem(
                            sample_id=sample_id,
                            reference_revision_id=latest["id"],
                            status=status,
                            content_sha256=latest["content_sha256"],
                        )
                    )

                revision = (
                    await session.execute(select(t.evaluation_reference_sets.c.revision).where(t.evaluation_reference_sets.c.input_revision_id == input_revision_id).order_by(t.evaluation_reference_sets.c.revision.desc()).limit(1))
                ).scalar_one_or_none()
                next_revision = (revision or 0) + 1
                set_id = uuid4().hex
                digest = reference_set_hash(items)
                created_at = _iso(_now())
                claim_document = {
                    "operation_id": operation_id,
                    "project_id": project_id,
                    "operation_kind": "reference_set_create",
                    "resource_id": set_id,
                    "request_sha256": request_sha256,
                    "actor_id": owner,
                    "created_at": created_at,
                }
                claim_document = {
                    "operation_id": operation_id,
                    "project_id": project_id,
                    "operation_kind": "reference_set_create",
                    "resource_id": set_id,
                    "request_sha256": request_sha256,
                    "actor_id": owner,
                    "created_at": created_at,
                }
                await session.execute(
                    insert(t.evaluation_dat02_operation_claims).values(
                        **claim_document,
                        receipt_sha256=operation_receipt_hash(claim_document),
                    )
                )
                await session.execute(
                    insert(t.evaluation_reference_sets).values(
                        id=set_id,
                        operation_id=operation_id,
                        project_id=project_id,
                        input_revision_id=input_revision_id,
                        revision=next_revision,
                        reference_set_hash=digest,
                        item_count=len(items),
                        created_by=owner,
                        created_at=created_at,
                    )
                )
                await session.execute(
                    insert(t.evaluation_reference_set_items),
                    [
                        {
                            "reference_set_id": set_id,
                            "project_id": project_id,
                            "input_revision_id": input_revision_id,
                            "sample_id": item.sample_id,
                            "status": item.status,
                            "reference_revision_id": item.reference_revision_id,
                            "content_sha256": item.content_sha256,
                        }
                        for item in items
                    ],
                )
                await self._record_operation(
                    session,
                    operation_id=operation_id,
                    project_id=project_id,
                    operation_kind="reference_set_create",
                    resource_id=set_id,
                    resource_sha256=digest,
                    actor_id=owner,
                    outcome="committed",
                    created_at=created_at,
                    request_sha256=request_sha256,
                )
        except IntegrityError as exc:
            raise Conflict from exc
        return ReferenceSetDTO(
            id=set_id,
            project_id=project_id,
            input_revision_id=input_revision_id,
            revision=next_revision,
            operation_id=operation_id,
            reference_set_hash=digest,
            item_count=len(items),
            items=items,
            created_by=owner,
            created_at=_parse_time(created_at),
        )

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import threading
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.evaluation import tables as t
from app.evaluation.datasets import DatasetImport, SourceDeclaration, parse_samples
from app.evaluation.material_candidate_store import CandidateArtifactBinding, CandidateArtifactStoreError, MaterialCandidateArtifactStore
from app.evaluation.plan_snapshots import validate_reference_binding
from app.evaluation.reference_repository import ReferenceRepository
from app.evaluation.references import ReferenceContentInput, ReferenceSourceDTO, input_snapshot_hash
from app.evaluation.repository import Conflict, EvaluationRepository, NotFound
from app.evaluation.schema import upgrade_evaluation_schema


def operation_id() -> str:
    return str(uuid4())


def reference_source() -> ReferenceSourceDTO:
    return ReferenceSourceDTO(
        label="Synthetic adjudication",
        reference="fixture:gold-answer-1",
        authorization_basis="Synthetic data owned by tester",
        attested=True,
    )


@pytest_asyncio.fixture
async def reference_env(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'reference-repository.db'}")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    await upgrade_evaluation_schema(engine)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    store = MaterialCandidateArtifactStore(tmp_path / "reference-artifacts", base64.b64encode(b"r" * 32))
    repository = ReferenceRepository(sessions, store)
    datasets = EvaluationRepository(sessions)
    project = await datasets.create_project("owner", "Synthetic reference project")
    dataset = await datasets.create_dataset(
        "owner",
        project["id"],
        "Synthetic QA",
        "baseline",
        SourceDeclaration(
            label="Synthetic source",
            reference="fixture:qa-v1",
            authorization_basis="Synthetic data owned by tester",
            attested=True,
        ),
    )
    samples = parse_samples(
        DatasetImport(
            revision=1,
            format="json",
            content=json.dumps(
                [
                    {"sample_id": "q1", "input": "Question one", "source_ref": "record:1"},
                    {"sample_id": "q2", "input": "Question two", "source_ref": "record:2"},
                ]
            ),
        )
    )
    imported = await datasets.replace_samples("owner", project["id"], dataset["id"], dataset["revision"], samples)
    input_revision = await datasets.freeze_input_snapshot("owner", project["id"], dataset["id"], imported["revision"], input_snapshot_hash(samples), operation_id())
    try:
        yield repository, sessions, store, project, dataset, input_revision
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_candidate_content_is_encrypted_and_metadata_never_returns_body(reference_env):
    repository, sessions, store, project, _dataset, input_revision = reference_env
    answer = "SYNTHETIC_PRIVATE_REFERENCE_ANSWER"

    create_operation = operation_id()
    candidate = await repository.create_reference_candidate(
        "owner",
        project["id"],
        input_revision["id"],
        "q1",
        create_operation,
        ReferenceContentInput(plain_text=answer),
        reference_source(),
    )
    with pytest.raises(Conflict):
        await repository.create_reference_candidate(
            "owner",
            project["id"],
            input_revision["id"],
            "q2",
            create_operation,
            ReferenceContentInput(plain_text="another answer"),
            reference_source(),
        )

    assert candidate.status == "candidate"
    assert candidate.revision == 1
    assert candidate.content_sha256
    metadata = await repository.get_reference_metadata("owner", project["id"], candidate.id)
    assert metadata.status == "candidate"
    assert not hasattr(metadata, "body")
    async with sessions() as session:
        row = (await session.execute(select(t.evaluation_reference_revisions).where(t.evaluation_reference_revisions.c.id == candidate.id))).mappings().one()
        assert "status" not in row
        assert answer not in json.dumps(dict(row))
    artifact_path = next((store.root).rglob("*.bin"))
    assert answer.encode() not in artifact_path.read_bytes()
    assert await repository.read_reference_body("owner", project["id"], candidate.id, "reference_review", operation_id()) == answer
    with pytest.raises(Conflict):
        await repository.read_reference_body("owner", project["id"], candidate.id, "automatic_evaluation", operation_id())


@pytest.mark.asyncio
async def test_approval_revocation_is_append_only_and_permanently_blocks_body_reveal(reference_env):
    repository, sessions, _store, project, _dataset, input_revision = reference_env
    candidate = await repository.create_reference_candidate("owner", project["id"], input_revision["id"], "q1", operation_id(), ReferenceContentInput(plain_text="Answer"), reference_source())
    approval = await repository.record_reference_decision("owner", project["id"], candidate.id, 0, "approved", "independent synthetic review", operation_id())
    assert approval.revision == 1
    approved = await repository.get_reference_metadata("owner", project["id"], candidate.id)
    assert approved.status == "approved"
    assert await repository.read_reference_body("owner", project["id"], candidate.id, "automatic_evaluation", operation_id()) == "Answer"

    revocation = await repository.record_reference_decision("owner", project["id"], candidate.id, 1, "revoked", "source authorization withdrawn", operation_id())
    assert revocation.revision == 2
    revoked = await repository.get_reference_metadata("owner", project["id"], candidate.id)
    assert revoked.status == "revoked"
    with pytest.raises(Conflict):
        await repository.read_reference_body("owner", project["id"], candidate.id, "reference_review", operation_id())
    with pytest.raises(Conflict):
        await repository.record_reference_decision("owner", project["id"], candidate.id, 2, "approved", "cannot restore revoked revision", operation_id())

    async with sessions() as session:
        decisions = (await session.execute(select(t.evaluation_reference_decisions).where(t.evaluation_reference_decisions.c.reference_revision_id == candidate.id).order_by(t.evaluation_reference_decisions.c.revision))).mappings().all()
        audit = (await session.execute(select(t.evaluation_reference_access_audit).where(t.evaluation_reference_access_audit.c.reference_revision_id == candidate.id))).mappings().all()
        assert [item["decision"] for item in decisions] == ["approved", "revoked"]
        assert [item["outcome"] for item in audit] == ["allowed", "denied"]
        assert all("body" not in item and "expected" not in item for item in audit)


@pytest.mark.asyncio
async def test_reveal_is_denied_if_reference_is_revoked_during_artifact_read(reference_env, monkeypatch):
    repository, sessions, store, project, _dataset, input_revision = reference_env
    candidate = await repository.create_reference_candidate(
        "owner",
        project["id"],
        input_revision["id"],
        "q1",
        operation_id(),
        ReferenceContentInput(plain_text="One-time synthetic answer"),
        reference_source(),
    )
    await repository.record_reference_decision("owner", project["id"], candidate.id, 0, "approved", "Independent synthetic approval", operation_id())

    read_started = threading.Event()
    continue_read = threading.Event()
    original_read = store.read

    def pause_artifact_read(*args, **kwargs):
        read_started.set()
        if not continue_read.wait(timeout=5):
            raise TimeoutError("synthetic reveal barrier timed out")
        return original_read(*args, **kwargs)

    monkeypatch.setattr(store, "read", pause_artifact_read)
    reveal_operation = operation_id()
    reveal = asyncio.create_task(repository.read_reference_body("owner", project["id"], candidate.id, "automatic_evaluation", reveal_operation))
    try:
        assert await asyncio.to_thread(read_started.wait, 5)
        await repository.record_reference_decision("owner", project["id"], candidate.id, 1, "revoked", "Synthetic authorization withdrawn during reveal", operation_id())
    finally:
        continue_read.set()

    with pytest.raises(Conflict):
        await reveal
    receipt = await repository.get_operation_receipt("owner", project["id"], reveal_operation)
    assert receipt is not None and receipt.operation_kind == "body_reveal" and receipt.outcome == "denied"
    async with sessions() as session:
        audit = (await session.execute(select(t.evaluation_reference_access_audit).where(t.evaluation_reference_access_audit.c.operation_id == reveal_operation))).mappings().one()
        assert audit["outcome"] == "denied"


@pytest.mark.asyncio
async def test_new_reference_dependent_plan_validation_locks_each_decision_revision(reference_env, monkeypatch):
    repository, sessions, _store, project, _dataset, input_revision = reference_env
    candidate = await repository.create_reference_candidate(
        "owner",
        project["id"],
        input_revision["id"],
        "q1",
        operation_id(),
        ReferenceContentInput(plain_text="Approved synthetic answer"),
        reference_source(),
    )
    await repository.record_reference_decision("owner", project["id"], candidate.id, 0, "approved", "Independent synthetic approval", operation_id())
    candidate_two = await repository.create_reference_candidate(
        "owner",
        project["id"],
        input_revision["id"],
        "q2",
        operation_id(),
        ReferenceContentInput(plain_text="Second approved synthetic answer"),
        reference_source(),
    )
    await repository.record_reference_decision("owner", project["id"], candidate_two.id, 0, "approved", "Independent synthetic approval", operation_id())
    reference_set = await repository.build_reference_set("owner", project["id"], input_revision["id"], ("q1", "q2"), operation_id())

    async with sessions() as session:
        statements = []
        original_execute = session.execute

        async def observe(statement, *args, **kwargs):
            if any(getattr(source, "name", None) == "evaluation_reference_revisions" for source in statement.get_final_froms()):
                statements.append(statement)
            return await original_execute(statement, *args, **kwargs)

        monkeypatch.setattr(session, "execute", observe)
        await validate_reference_binding(
            session,
            project["id"],
            input_revision["id"],
            reference_set.id,
            reference_set.revision,
            reference_set.reference_set_hash,
            required=True,
        )
        assert statements
        assert all(statement._for_update_arg is not None for statement in statements)


@pytest.mark.asyncio
async def test_reference_sets_pin_exact_revision_and_revocation_blocks_rebuild(reference_env):
    repository, sessions, _store, project, _dataset, input_revision = reference_env
    candidate = await repository.create_reference_candidate("owner", project["id"], input_revision["id"], "q1", operation_id(), ReferenceContentInput(plain_text="Answer one"), reference_source())
    await repository.record_reference_decision("owner", project["id"], candidate.id, 0, "approved", "synthetic approval", operation_id())
    set_operation_id = operation_id()
    initial_set = await repository.build_reference_set("owner", project["id"], input_revision["id"], ("q1", "q2"), set_operation_id)
    replayed_set = await repository.build_reference_set("owner", project["id"], input_revision["id"], ("q1", "q2"), set_operation_id)
    assert replayed_set.id == initial_set.id
    assert initial_set.item_count == 2
    assert {item.sample_id: item.status for item in initial_set.items} == {"q1": "approved", "q2": "not_provided"}

    await repository.record_reference_decision("owner", project["id"], candidate.id, 1, "revoked", "synthetic revocation", operation_id())
    with pytest.raises(Conflict):
        await repository.build_reference_set("owner", project["id"], input_revision["id"], ("q1", "q2"), operation_id())
    async with sessions() as session:
        stored_set = (await session.execute(select(t.evaluation_reference_sets).where(t.evaluation_reference_sets.c.id == initial_set.id))).mappings().one()
        items = (await session.execute(select(t.evaluation_reference_set_items).where(t.evaluation_reference_set_items.c.reference_set_id == initial_set.id).order_by(t.evaluation_reference_set_items.c.sample_id))).mappings().all()
        assert stored_set["reference_set_hash"] == initial_set.reference_set_hash
        assert [item["reference_revision_id"] for item in items] == [candidate.id, None]

    replacement = await repository.replace_reference_candidate("owner", project["id"], candidate.id, 1, operation_id(), ReferenceContentInput(plain_text="Answer two"), reference_source())
    assert replacement.revision == 2
    assert replacement.status == "candidate"
    await repository.record_reference_decision("owner", project["id"], replacement.id, 0, "approved", "replacement approved", operation_id())
    new_set = await repository.build_reference_set("owner", project["id"], input_revision["id"], ("q1", "q2"), operation_id())
    assert new_set.items[0].reference_revision_id == replacement.id


@pytest.mark.asyncio
async def test_staged_encrypted_artifact_candidate_is_verified_against_exact_binding(reference_env):
    repository, _sessions, store, project, _dataset, input_revision = reference_env
    source = reference_source()
    body = "Encrypted uploaded answer"
    payload = json.dumps(
        {"schema": "qa-reference-content.v2", "body": body, "source": source.model_dump(mode="json")},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    component_id = hashlib.sha256(f"{input_revision['id']}\0q1".encode()).hexdigest()
    binding = CandidateArtifactBinding(
        owner_id="owner",
        batch_id=project["id"],
        component_id=component_id,
        candidate_kind="reference",
        revision=1,
    )
    artifact_id = f"cand_{uuid4().hex}"
    receipt = store.write(artifact_id, payload, binding)
    candidate = await repository.create_reference_candidate(
        "owner",
        project["id"],
        input_revision["id"],
        "q1",
        operation_id(),
        ReferenceContentInput(
            artifact_id=artifact_id,
            artifact_sha256=receipt["sha256"],
            artifact_size_bytes=receipt["size_bytes"],
        ),
        source,
    )
    assert await repository.read_reference_body("owner", project["id"], candidate.id, "reference_review", operation_id()) == body


@pytest.mark.asyncio
async def test_rejection_is_terminal_and_invalid_decision_receipts_are_not_projected(reference_env):
    repository, sessions, _store, project, _dataset, input_revision = reference_env
    candidate = await repository.create_reference_candidate("owner", project["id"], input_revision["id"], "q1", operation_id(), ReferenceContentInput(plain_text="Answer"), reference_source())
    await repository.record_reference_decision("owner", project["id"], candidate.id, 0, "rejected", "does not meet criteria", operation_id())
    assert (await repository.get_reference_metadata("owner", project["id"], candidate.id)).status == "rejected"
    with pytest.raises(Conflict):
        await repository.record_reference_decision("owner", project["id"], candidate.id, 1, "approved", "rejected revisions require replacement", operation_id())

    corrupt = await repository.create_reference_candidate("owner", project["id"], input_revision["id"], "q2", operation_id(), ReferenceContentInput(plain_text="Other answer"), reference_source())
    async with sessions.begin() as session:
        await session.execute(
            t.evaluation_reference_decisions.insert().values(
                id=uuid4().hex,
                revision=1,
                project_id=project["id"],
                reference_revision_id=corrupt.id,
                content_sha256=corrupt.content_sha256,
                decision="approved",
                actor_id="owner",
                reason="synthetic invalid receipt",
                operation_id=operation_id(),
                receipt_sha256="f" * 64,
                created_at="2026-12-12T00:00:00+00:00",
            )
        )
    with pytest.raises(Conflict):
        await repository.get_reference_metadata("owner", project["id"], corrupt.id)


@pytest.mark.asyncio
async def test_operation_receipt_is_read_only_and_operation_ids_are_global(reference_env):
    repository, sessions, _store, project, _dataset, input_revision = reference_env
    create_operation = operation_id()
    candidate = await repository.create_reference_candidate("owner", project["id"], input_revision["id"], "q1", create_operation, ReferenceContentInput(plain_text="Answer"), reference_source())
    receipt = await repository.get_operation_receipt("owner", project["id"], create_operation)
    assert receipt.outcome == "committed"
    assert receipt.operation_kind == "candidate_create"
    assert receipt.resource_id == candidate.id
    assert await repository.get_operation_receipt("owner", project["id"], operation_id()) is None

    with pytest.raises(Conflict):
        await repository.record_reference_decision("owner", project["id"], candidate.id, 0, "approved", "reuse forbidden across operation kinds", create_operation)
    async with sessions() as session:
        operation_rows = (await session.execute(select(t.evaluation_dat02_operations).where(t.evaluation_dat02_operations.c.operation_id == create_operation))).mappings().all()
        claim_rows = (await session.execute(select(t.evaluation_dat02_operation_claims).where(t.evaluation_dat02_operation_claims.c.operation_id == create_operation))).mappings().all()
        assert len(operation_rows) == 1
        assert len(claim_rows) == 1
        assert operation_rows[0]["operation_kind"] == "candidate_create"
        assert claim_rows[0]["resource_id"] == candidate.id
        assert claim_rows[0]["request_sha256"] == operation_rows[0]["request_sha256"]


@pytest.mark.asyncio
async def test_exact_create_and_decision_retries_reconcile_without_rewriting(reference_env):
    repository, sessions, _store, project, _dataset, input_revision = reference_env
    create_op = operation_id()
    create_args = ("owner", project["id"], input_revision["id"], "q1", create_op, ReferenceContentInput(plain_text="Exact immutable answer"), reference_source())
    original = await repository.create_reference_candidate(*create_args)
    replay = await repository.create_reference_candidate(*create_args)
    assert replay.id == original.id
    with pytest.raises(Conflict):
        await repository.create_reference_candidate("owner", project["id"], input_revision["id"], "q1", create_op, ReferenceContentInput(plain_text="Different answer"), reference_source())

    decision_op = operation_id()
    first = await repository.record_reference_decision("owner", project["id"], original.id, 0, "approved", "exact approval reason", decision_op)
    replay_decision = await repository.record_reference_decision("owner", project["id"], original.id, 0, "approved", "exact approval reason", decision_op)
    assert replay_decision.id == first.id
    with pytest.raises(Conflict):
        await repository.record_reference_decision("owner", project["id"], original.id, 0, "approved", "different reason", decision_op)
    async with sessions() as session:
        decision_count = len((await session.execute(select(t.evaluation_reference_decisions).where(t.evaluation_reference_decisions.c.reference_revision_id == original.id))).all())
        assert decision_count == 1


@pytest.mark.asyncio
async def test_reveal_replay_never_rediscloses_body_and_receipt_fences_payload(reference_env):
    repository, sessions, _store, project, _dataset, input_revision = reference_env
    candidate = await repository.create_reference_candidate("owner", project["id"], input_revision["id"], "q1", operation_id(), ReferenceContentInput(plain_text="One-time answer"), reference_source())
    reveal_op = operation_id()
    assert await repository.read_reference_body("owner", project["id"], candidate.id, "reference_review", reveal_op) == "One-time answer"
    with pytest.raises(Conflict):
        await repository.read_reference_body("owner", project["id"], candidate.id, "reference_review", reveal_op)
    receipt = await repository.get_operation_receipt("owner", project["id"], reveal_op)
    assert receipt is not None and receipt.operation_kind == "body_reveal" and receipt.outcome == "allowed"
    with pytest.raises(Conflict):
        await repository.read_reference_body("owner", project["id"], candidate.id, "manual_assessment", reveal_op)
    async with sessions() as session:
        audits = (await session.execute(select(t.evaluation_reference_access_audit).where(t.evaluation_reference_access_audit.c.operation_id == reveal_op))).all()
        assert len(audits) == 1


@pytest.mark.asyncio
async def test_uncertain_candidate_artifact_write_claim_is_read_only_and_never_replayed(reference_env, monkeypatch):
    repository, _sessions, store, project, _dataset, input_revision = reference_env
    original_write = store.write
    writes = 0

    def publish_then_raise(artifact_id, payload, binding):
        nonlocal writes
        writes += 1
        original_write(artifact_id, payload, binding)
        raise CandidateArtifactStoreError("synthetic lost acknowledgement")

    monkeypatch.setattr(store, "write", publish_then_raise)
    op_id = operation_id()
    args = (
        "owner",
        project["id"],
        input_revision["id"],
        "q1",
        op_id,
        ReferenceContentInput(plain_text="Never replay after uncertain publish"),
        reference_source(),
    )
    with pytest.raises(Conflict):
        await repository.create_reference_candidate(*args)
    unresolved = await repository.get_operation_receipt("owner", project["id"], op_id)
    assert unresolved is not None and unresolved.outcome == "unresolved"
    assert unresolved.operation_kind == "candidate_create"
    with pytest.raises(Conflict):
        await repository.create_reference_candidate(*args)
    from app.evaluation.repository import EvaluationRepository

    with pytest.raises(Conflict):
        await EvaluationRepository(repository.sf).freeze_input_snapshot("owner", project["id"], _dataset["id"], input_revision["revision"], input_revision["input_hash"], op_id)
    assert writes == 1
    assert await repository.get_operation_receipt("owner", project["id"], op_id) == unresolved


@pytest.mark.asyncio
async def test_reference_repository_hides_metadata_across_owners(reference_env):
    repository, _sessions, _store, project, _dataset, input_revision = reference_env
    candidate = await repository.create_reference_candidate("owner", project["id"], input_revision["id"], "q1", operation_id(), ReferenceContentInput(plain_text="Answer"), reference_source())
    with pytest.raises(NotFound):
        await repository.get_reference_metadata("other", project["id"], candidate.id)
    with pytest.raises(NotFound):
        await repository.read_reference_body("other", project["id"], candidate.id, "reference_review", operation_id())

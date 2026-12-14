from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import threading
import uuid
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import event, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.evaluation import tables as t
from app.evaluation.datasets import QASample
from app.evaluation.material_artifact_store import MaterialArtifactStore
from app.evaluation.material_candidate_store import CandidateArtifactBinding, MaterialCandidateArtifactStore
from app.evaluation.material_candidates import CandidateRevisionCreate, assess_candidate
from app.evaluation.references import input_snapshot_hash
from app.evaluation.repository import Conflict, EvaluationRepository, NotFound
from app.evaluation.schema import upgrade_evaluation_schema


@pytest_asyncio.fixture
async def candidate_env(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'candidate-repository.db'}")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    await upgrade_evaluation_schema(engine)
    async with engine.begin() as connection:
        await connection.execute(
            insert(t.material_batches).values(
                id="batch-a",
                owner_id="owner-a",
                name="batch",
                status="open",
                component_count=1,
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            )
        )
        await connection.execute(
            insert(t.material_components).values(
                batch_id="batch-a",
                component_id="component-a",
                name="component",
                kind="llm",
                purpose="evaluation",
                status="parsed",
            )
        )
        await _insert_source(connection, "artifact-a", "batch-a", "component-a")

    sessions = async_sessionmaker(engine, expire_on_commit=False)
    store = MaterialCandidateArtifactStore(tmp_path / "candidate-artifacts", base64.b64encode(b"k" * 32))
    from app.evaluation.material_candidate_repository import MaterialCandidateRepository

    repository = MaterialCandidateRepository(sessions, store)
    try:
        yield repository, sessions, store
    finally:
        await engine.dispose()


async def _insert_source(connection, artifact_id: str, batch_id: str, component_id: str) -> None:
    await connection.execute(
        insert(t.material_artifacts).values(
            id=artifact_id,
            batch_id=batch_id,
            file_name="source.txt",
            authorization_basis="user_provided",
            purpose="evaluation",
            sensitivity="internal",
            retention_until="2099-01-01T00:00:00+00:00",
            status="uploaded",
            storage_key=artifact_id,
            sha256=hashlib.sha256(artifact_id.encode()).hexdigest(),
            size_bytes=12,
            created_at="2026-01-01T00:00:00+00:00",
            uploaded_at="2026-01-01T00:00:00+00:00",
            parse_status="parsed",
            parser_version="parser-v1",
            parse_result_hash="b" * 64,
            parsed_at="2026-01-01T00:00:00+00:00",
        )
    )
    await connection.execute(
        insert(t.material_artifact_components).values(
            batch_id=batch_id,
            artifact_id=artifact_id,
            component_id=component_id,
        )
    )


def _input_request(*, operation_id=None, expected_previous_revision=0, retention_until=None, source_bindings=None, input_text="Question one"):
    source_id = "artifact-a"
    return CandidateRevisionCreate.model_validate(
        {
            "operation_id": operation_id or uuid.uuid4(),
            "candidate_kind": "input",
            "persist_content": True,
            "authorization_basis": "user_provided",
            "purpose": "evaluation input set",
            "sensitivity": "internal",
            "retention_until": retention_until or datetime.now(UTC) + timedelta(days=30),
            "expected_previous_revision": expected_previous_revision,
            "source_bindings": source_bindings
            or [
                {
                    "artifact_id": source_id,
                    "artifact_sha256": hashlib.sha256(source_id.encode()).hexdigest(),
                    "parser_version": "parser-v1",
                    "source_locations": [{"line": 1}],
                }
            ],
            "input_rows": [{"sample_id": "sample-1", "input": input_text, "source_ref": "source:1"}],
        }
    )


def test_candidate_purpose_rejects_values_over_database_limit():
    with pytest.raises(ValueError):
        CandidateRevisionCreate.model_validate({**_input_request().model_dump(), "purpose": "p" * 501})


def test_candidate_purpose_accepts_exact_database_limit():
    bounded = CandidateRevisionCreate.model_validate({**_input_request().model_dump(), "purpose": "p" * 500})
    assert len(bounded.purpose) == 500


def _reference_request(input_revision, *, operation_id=None, expected_previous_revision=0):
    return CandidateRevisionCreate.model_validate(
        {
            "operation_id": operation_id or uuid.uuid4(),
            "candidate_kind": "reference",
            "persist_content": True,
            "authorization_basis": "user_provided",
            "purpose": "reference answers",
            "sensitivity": "internal",
            "retention_until": datetime.now(UTC) + timedelta(days=20),
            "expected_previous_revision": expected_previous_revision,
            "source_bindings": [
                {
                    "artifact_id": "artifact-a",
                    "artifact_sha256": hashlib.sha256(b"artifact-a").hexdigest(),
                    "parser_version": "parser-v1",
                    "source_locations": [{"line": 2}],
                }
            ],
            "input_revision_id": input_revision.revision_id,
            "input_revision_hash": input_revision.content_sha256,
            "reference_rows": [{"sample_id": "sample-1", "expected": "Answer", "source_ref": "source:2"}],
        }
    )


@pytest.mark.asyncio
async def test_create_persists_encrypted_candidate_and_repository_computed_quality(candidate_env):
    repository, sessions, store = candidate_env
    request = _input_request()

    metadata = await repository.create_revision("owner-a", "batch-a", "component-a", request, actor_id="actor-a")

    assert metadata.revision == 1
    assert metadata.purpose == request.purpose
    assert metadata.candidate_kind == "input"
    assert metadata.operation_id == request.operation_id
    assert metadata.quality.status == "pass"
    assert metadata.quality.rules_version == "dat03-candidate-quality-v1"
    assert len(metadata.content_sha256) == 64
    assert metadata.source_manifest_version == 1
    assert "artifact_id" not in metadata.model_dump()
    receipt = await repository.get_operation_receipt("owner-a", request.operation_id)
    assert receipt.candidate_revision_id == metadata.revision_id
    assert receipt.operation_kind == "candidate_create"
    assert not ({"payload", "artifact_id", "path", "source_manifest"} & set(receipt.model_dump()))

    async with sessions() as session:
        report = (await session.execute(select(t.material_quality_reports))).mappings().one()
        batch = (await session.execute(select(t.material_batches))).mappings().one()
        component = (await session.execute(select(t.material_components))).mappings().one()
        stored = (await session.execute(select(t.material_candidate_revisions))).mappings().one()
    manifest = {
        "version": 1,
        "bindings": [
            {
                "artifact_id": "artifact-a",
                "artifact_sha256": hashlib.sha256(b"artifact-a").hexdigest(),
                "parser_version": "parser-v1",
                "source_locations": [{"line": 1}],
            }
        ],
    }
    manifest_hash = hashlib.sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    logical_quality = assess_candidate("input", request.input_rows, source_manifest_hash=manifest_hash)
    assert report["candidate_content_sha256"] == metadata.content_sha256
    assert logical_quality.candidate_hash != report["candidate_content_sha256"]
    assert report["candidate_kind"] == "input"
    assert report["rules_version"] == metadata.quality.rules_version
    assert report["report_sha256"] == metadata.quality.report_sha256 == logical_quality.report_hash
    assert json.loads(report["issue_codes"]) == [] if isinstance(report["issue_codes"], str) else report["issue_codes"] == []
    assert batch["component_count"] == 1
    assert component["status"] == "candidate"
    binding = store_binding = __import__("app.evaluation.material_candidate_store", fromlist=["CandidateArtifactBinding"]).CandidateArtifactBinding(
        owner_id="owner-a", batch_id="batch-a", component_id="component-a", candidate_kind="input", revision=1
    )
    plaintext = store.read(stored["artifact_id"], stored["content_sha256"], stored["size_bytes"], binding)
    assert b"Question one" in plaintext
    assert b"Question one" not in json.dumps(metadata.model_dump(mode="json")).encode()
    assert store_binding.revision == 1


@pytest.mark.asyncio
async def test_quality_issue_source_ref_is_not_persisted_or_returned(candidate_env):
    repository, sessions, store = candidate_env
    sentinel = "BODY_SENTINEL_NEVER_PLAINTEXT_IN_REPORTS"
    payload = _input_request(input_text="duplicate body").model_dump(mode="python")
    payload["input_rows"] = [
        {"sample_id": "sample-1", "input": "duplicate body", "source_ref": "source:1"},
        {"sample_id": "sample-2", "input": "duplicate body", "source_ref": sentinel},
    ]
    request = CandidateRevisionCreate.model_validate(payload)

    metadata = await repository.create_revision("owner-a", "batch-a", "component-a", request, actor_id="actor-a")

    async with sessions() as session:
        report = (await session.execute(select(t.material_quality_reports).where(t.material_quality_reports.c.candidate_revision_id == metadata.revision_id))).mappings().one()
        candidate = (await session.execute(select(t.material_candidate_revisions).where(t.material_candidate_revisions.c.id == metadata.revision_id))).mappings().one()
    issue_codes = json.loads(report["issue_codes"]) if isinstance(report["issue_codes"], str) else report["issue_codes"]
    metadata_json = json.dumps(metadata.model_dump(mode="json"))
    encrypted_candidate = store.read(
        candidate["artifact_id"],
        metadata.content_sha256,
        metadata.size_bytes,
        CandidateArtifactBinding(
            owner_id="owner-a",
            batch_id="batch-a",
            component_id="component-a",
            candidate_kind="input",
            revision=metadata.revision,
        ),
    )
    assert sentinel.encode() in encrypted_candidate
    assert sentinel not in json.dumps(issue_codes)
    assert sentinel not in metadata_json
    assert issue_codes == [{"code": "duplicate_normalized_input", "sample_id": "sample-2"}]
    assert metadata.quality.issues[0].model_dump(mode="json", exclude_none=True) == {
        "code": "duplicate_normalized_input",
        "sample_id": "sample-2",
    }
    full_quality = assess_candidate(
        "input",
        request.input_rows,
        source_manifest_hash=metadata.source_manifest_sha256,
    )
    assert full_quality.issues[0].source_ref == sentinel
    assert metadata.quality.report_sha256 == full_quality.report_hash


@pytest.mark.asyncio
async def test_uncertain_artifact_write_is_preserved_and_only_reconciled_by_receipt(candidate_env, monkeypatch):
    repository, _, store = candidate_env
    original_write = store.write
    write_receipts = []

    def write_then_report_unknown(artifact_id, payload, binding):
        receipt = original_write(artifact_id, payload, binding)
        write_receipts.append((receipt, payload, binding))
        raise RuntimeError("simulated unknown write result")

    monkeypatch.setattr(store, "write", write_then_report_unknown)
    request = _input_request()
    with pytest.raises(RuntimeError, match="unknown write result"):
        await repository.create_revision("owner-a", "batch-a", "component-a", request, actor_id="actor-a")

    assert len(write_receipts) == 1
    receipt, payload, binding = write_receipts[0]
    assert store.read(receipt["artifact_id"], receipt["sha256"], receipt["size_bytes"], binding) == payload
    with pytest.raises(NotFound):
        await repository.get_operation_receipt("owner-a", request.operation_id)


@pytest.mark.asyncio
async def test_owner_scope_hides_metadata_and_receipts(candidate_env):
    repository, _, _ = candidate_env
    metadata = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(), actor_id="actor-a")

    with pytest.raises(NotFound):
        await repository.get_revision_metadata("owner-b", "batch-a", metadata.revision_id)
    with pytest.raises(NotFound):
        await repository.get_operation_receipt("owner-b", metadata.operation_id)
    with pytest.raises(NotFound):
        await repository.list_revisions("owner-b", "batch-a", "component-a", "input")


@pytest.mark.asyncio
async def test_batch_component_and_source_mapping_are_exact(candidate_env):
    repository, sessions, _ = candidate_env
    with pytest.raises((NotFound, Conflict)):
        await repository.create_revision("owner-a", "batch-a", "component-other", _input_request(), actor_id="actor-a")

    async with sessions.begin() as session:
        await session.execute(
            insert(t.material_batches).values(
                id="batch-b",
                owner_id="owner-a",
                name="other",
                status="open",
                component_count=1,
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            )
        )
        await session.execute(
            insert(t.material_components).values(
                batch_id="batch-b",
                component_id="component-a",
                name="component",
                kind="llm",
                purpose="evaluation",
                status="parsed",
            )
        )
    with pytest.raises((NotFound, Conflict)):
        await repository.create_revision("owner-a", "batch-b", "component-a", _input_request(), actor_id="actor-a")


@pytest.mark.asyncio
async def test_unmapped_or_unparsed_or_mismatched_source_is_rejected(candidate_env):
    repository, sessions, _ = candidate_env
    bad_hash = _input_request(source_bindings=[{"artifact_id": "artifact-a", "artifact_sha256": "c" * 64, "parser_version": "parser-v1", "source_locations": [{"line": 1}]}])
    with pytest.raises(Conflict):
        await repository.create_revision("owner-a", "batch-a", "component-a", bad_hash, actor_id="actor-a")

    async with sessions.begin() as session:
        await session.execute(update(t.material_artifacts).where(t.material_artifacts.c.id == "artifact-a").values(parse_status="blocked"))
    with pytest.raises(Conflict):
        await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(), actor_id="actor-a")


@pytest.mark.asyncio
async def test_reference_requires_and_links_exact_input_revision(candidate_env):
    repository, sessions, _ = candidate_env
    input_revision = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(), actor_id="actor-a")
    reference = await repository.create_revision("owner-a", "batch-a", "component-a", _reference_request(input_revision), actor_id="actor-a")
    assert reference.revision == 1
    assert reference.linked_input_revision_id == input_revision.revision_id
    assert reference.linked_input_hash == input_revision.content_sha256

    async with sessions() as session:
        stored = (await session.execute(select(t.material_candidate_revisions).where(t.material_candidate_revisions.c.id == reference.revision_id))).mappings().one()
    assert stored["linked_input_candidate_id"] == input_revision.revision_id
    assert stored["linked_input_kind"] == "input"
    assert stored["linked_input_revision"] == input_revision.revision
    assert stored["linked_input_sha256"] == input_revision.content_sha256


@pytest.mark.asyncio
async def test_input_and_reference_revisions_are_independent_and_append_only(candidate_env):
    repository, sessions, _ = candidate_env
    input_one = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(), actor_id="actor-a")
    ref_one = await repository.create_revision("owner-a", "batch-a", "component-a", _reference_request(input_one), actor_id="actor-a")
    input_two = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(expected_previous_revision=1, input_text="Question two"), actor_id="actor-a")
    assert (input_one.revision, ref_one.revision, input_two.revision) == (1, 1, 2)
    assert input_one.content_sha256 != input_two.content_sha256
    async with sessions() as session:
        stored = (await session.execute(select(t.material_candidate_revisions).order_by(t.material_candidate_revisions.c.candidate_kind, t.material_candidate_revisions.c.revision))).mappings().all()
    assert len(stored) == 3


@pytest.mark.asyncio
async def test_retention_must_be_aware_future_and_no_later_than_sources(candidate_env):
    repository, _, _ = candidate_env
    with pytest.raises((Conflict, ValueError)):
        await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(retention_until=datetime.now(UTC) - timedelta(seconds=1)), actor_id="actor-a")
    with pytest.raises((Conflict, ValueError)):
        await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(retention_until=datetime(2099, 1, 2, tzinfo=UTC)), actor_id="actor-a")
    with pytest.raises((Conflict, ValueError)):
        await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(retention_until=datetime(2030, 1, 1)), actor_id="actor-a")


@pytest.mark.asyncio
async def test_stale_expected_revision_conflicts_without_overwriting(candidate_env):
    repository, sessions, _ = candidate_env
    first = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(), actor_id="actor-a")
    with pytest.raises(Conflict):
        await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(), actor_id="actor-a")
    async with sessions() as session:
        rows = (await session.execute(select(t.material_candidate_revisions))).mappings().all()
    assert len(rows) == 1
    assert rows[0]["content_sha256"] == first.content_sha256


@pytest.mark.asyncio
async def test_duplicate_operation_id_conflicts_and_create_receipt_is_get_only(candidate_env):
    repository, _, _ = candidate_env
    operation_id = uuid.uuid4()
    metadata = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(operation_id=operation_id), actor_id="actor-a")
    with pytest.raises(Conflict):
        await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(operation_id=operation_id, expected_previous_revision=1), actor_id="actor-a")
    receipt = await repository.get_operation_receipt("owner-a", operation_id)
    assert receipt.candidate_revision_id == metadata.revision_id
    assert receipt.content_sha256 == metadata.content_sha256
    assert not any("artifact" in key or "path" in key or "payload" in key for key in receipt.model_dump())


@pytest.mark.asyncio
async def test_content_open_receipt_is_one_shot_and_separate(candidate_env):
    repository, _, _ = candidate_env
    metadata = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(), actor_id="actor-a")
    operation_id = uuid.uuid4()
    opened = await repository.record_content_open("owner-a", metadata.revision_id, operation_id, actor_id="actor-a")
    assert opened.operation_id == operation_id
    assert opened.revision_id == metadata.revision_id
    assert opened.content_sha256 == metadata.content_sha256
    assert not any("artifact" in key or "path" in key or "payload" in key for key in opened.model_dump())
    with pytest.raises(Conflict):
        await repository.record_content_open("owner-a", metadata.revision_id, operation_id, actor_id="actor-a")
    receipt = await repository.get_operation_receipt("owner-a", operation_id)
    assert receipt.operation_kind == "content_open"


@pytest.mark.asyncio
async def test_create_operation_id_cannot_be_reused_for_content_open(candidate_env):
    repository, _, _ = candidate_env
    operation_id = uuid.uuid4()
    metadata = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(operation_id=operation_id), actor_id="actor-a")
    with pytest.raises(Conflict):
        await repository.record_content_open("owner-a", metadata.revision_id, operation_id, actor_id="actor-a")


@pytest.mark.asyncio
async def test_concurrent_cross_kind_operation_id_reuse_has_one_winner(candidate_env, monkeypatch):
    repository, _, store = candidate_env
    initial = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(), actor_id="actor-a")
    operation_id = uuid.uuid4()
    write_started = threading.Event()
    allow_write = threading.Event()
    both_checks_completed = asyncio.Event()
    call_count = 0
    arrivals = 0
    original_write = store.write
    original_available = repository._operation_available

    def gated_write(*args, **kwargs):
        write_started.set()
        allow_write.wait()
        return original_write(*args, **kwargs)

    async def synchronized_available(session, checked_operation_id):
        nonlocal call_count, arrivals
        await original_available(session, checked_operation_id)
        call_count += 1
        if call_count > 1:
            arrivals += 1
            if arrivals == 2:
                both_checks_completed.set()
            await both_checks_completed.wait()

    monkeypatch.setattr(store, "write", gated_write)
    monkeypatch.setattr(repository, "_operation_available", synchronized_available)
    create_task = asyncio.create_task(
        repository.create_revision(
            "owner-a",
            "batch-a",
            "component-a",
            _input_request(operation_id=operation_id, expected_previous_revision=1),
            actor_id="actor-a",
        )
    )
    assert await asyncio.to_thread(write_started.wait, 10)
    open_task = asyncio.create_task(repository.record_content_open("owner-a", initial.revision_id, operation_id, actor_id="actor-a"))
    await asyncio.sleep(0)
    allow_write.set()
    results = await asyncio.gather(create_task, open_task, return_exceptions=True)
    assert sum(not isinstance(result, Exception) for result in results) == 1
    assert sum(isinstance(result, Conflict) for result in results) == 1


@pytest.mark.asyncio
async def test_report_is_immutable_and_payload_cannot_inject_quality(candidate_env):
    repository, sessions, _ = candidate_env
    request = _input_request()
    with pytest.raises(Exception):
        CandidateRevisionCreate.model_validate({**request.model_dump(), "quality_report": {"status": "pass"}})
    metadata = await repository.create_revision("owner-a", "batch-a", "component-a", request, actor_id="actor-a")
    async with sessions.begin() as session:
        with pytest.raises(Exception):
            await session.execute(update(t.material_quality_reports).where(t.material_quality_reports.c.candidate_revision_id == metadata.revision_id).values(status="blocked"))


@pytest.mark.asyncio
async def test_component_count_is_unchanged_for_reference_and_no_input(candidate_env):
    repository, sessions, _ = candidate_env
    input_revision = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(), actor_id="actor-a")
    await repository.create_revision("owner-a", "batch-a", "component-a", _reference_request(input_revision), actor_id="actor-a")
    async with sessions() as session:
        batch = (await session.execute(select(t.material_batches))).mappings().one()
        component = (await session.execute(select(t.material_components))).mappings().one()
    assert batch["component_count"] == 1
    assert component["status"] == "candidate"


@pytest.mark.asyncio
async def test_private_content_target_is_owner_scoped_and_contains_only_storage_binding(candidate_env):
    repository, _, _ = candidate_env
    metadata = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(), actor_id="actor-a")

    target = await repository.get_content_target("owner-a", metadata.revision_id)

    target_fields = asdict(target)
    assert set(target_fields) == {
        "artifact_id",
        "batch_id",
        "component_id",
        "candidate_kind",
        "revision",
        "content_sha256",
        "size_bytes",
        "retention_until",
    }
    assert target_fields["artifact_id"].startswith("cand_")
    assert target_fields["batch_id"] == "batch-a"
    assert target_fields["component_id"] == "component-a"
    assert target_fields["candidate_kind"] == "input"
    assert target_fields["revision"] == 1
    assert target_fields["content_sha256"] == metadata.content_sha256
    assert target_fields["size_bytes"] == metadata.size_bytes
    assert target_fields["retention_until"] == metadata.retention_until.isoformat()
    with pytest.raises(NotFound):
        await repository.get_content_target("owner-b", metadata.revision_id)


async def _seed_archive_target(sessions):
    async with sessions.begin() as session:
        await session.execute(
            insert(t.projects).values(
                id="project-a",
                owner_id="owner-a",
                name="Synthetic project",
                created_at="2026-01-01T00:00:00+00:00",
                result_revision=0,
            )
        )
        await session.execute(
            insert(t.project_components).values(
                id="project-component-a",
                project_id="project-a",
                source_component_id="source-component-a",
                name_at_link="Synthetic component",
                kind="llm",
                created_at="2026-01-01T00:00:00+00:00",
            )
        )


@pytest.mark.asyncio
async def test_review_decision_binds_exact_candidate_quality_and_project_mapping(candidate_env):
    repository, sessions, _ = candidate_env
    await _seed_archive_target(sessions)
    candidate = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(), actor_id="actor-a")

    decision = await repository.record_review_decision(
        "owner-a",
        "batch-a",
        "component-a",
        {
            "operation_id": uuid.uuid4(),
            "expected_previous_revision": 0,
            "decision": "approved",
            "candidate_revision_id": candidate.revision_id,
            "candidate_revision": candidate.revision,
            "candidate_hash": candidate.content_sha256,
            "quality_report_hash": candidate.quality.report_sha256,
            "project_id": "project-a",
            "project_component_id": "project-component-a",
            "reason": "Reviewed synthetic input and source mapping",
        },
        actor_id="actor-a",
    )

    assert decision.revision == 1
    assert decision.decision == "approved"
    assert decision.candidate_revision_id == candidate.revision_id
    assert decision.candidate_hash == candidate.content_sha256
    assert decision.quality_report_hash == candidate.quality.report_sha256
    assert decision.project_id == "project-a"
    assert decision.project_component_id == "project-component-a"
    assert "input" not in decision.model_dump() and "expected" not in decision.model_dump()
    receipt = await repository.get_build_operation_receipt("owner-a", decision.operation_id)
    assert receipt.operation_kind == "review_decision"
    assert receipt.resource_id == decision.id
    assert "input" not in receipt.model_dump() and "expected" not in receipt.model_dump()
    with pytest.raises(Conflict):
        await repository.record_review_decision(
            "owner-a",
            "batch-a",
            "component-a",
            {
                "operation_id": decision.operation_id,
                "expected_previous_revision": 1,
                "decision": "approved",
                "candidate_revision_id": candidate.revision_id,
                "candidate_revision": candidate.revision,
                "candidate_hash": candidate.content_sha256,
                "quality_report_hash": candidate.quality.report_sha256,
                "project_id": "project-a",
                "project_component_id": "project-component-a",
                "reason": "Do not replay a committed review write",
            },
            actor_id="actor-a",
        )


@pytest.mark.asyncio
async def test_review_decisions_are_append_only_and_reject_stale_revision(candidate_env):
    repository, sessions, _ = candidate_env
    await _seed_archive_target(sessions)
    candidate = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(), actor_id="actor-a")
    first = {
        "expected_previous_revision": 0,
        "decision": "approved",
        "candidate_revision_id": candidate.revision_id,
        "candidate_revision": candidate.revision,
        "candidate_hash": candidate.content_sha256,
        "quality_report_hash": candidate.quality.report_sha256,
        "project_id": "project-a",
        "project_component_id": "project-component-a",
        "reason": "Reviewed synthetic input",
    }
    await repository.record_review_decision("owner-a", "batch-a", "component-a", {**first, "operation_id": uuid.uuid4()}, actor_id="actor-a")
    with pytest.raises(Conflict):
        await repository.record_review_decision("owner-a", "batch-a", "component-a", {**first, "operation_id": uuid.uuid4()}, actor_id="actor-a")
    async with sessions() as session:
        decisions = (await session.execute(select(t.material_candidate_review_decisions))).mappings().all()
    assert len(decisions) == 1 and decisions[0]["decision"] == "approved"
    with pytest.raises(IntegrityError):
        async with sessions.begin() as session:
            await session.execute(update(t.material_candidate_review_decisions).where(t.material_candidate_review_decisions.c.id == decisions[0]["id"]).values(decision="rejected"))


@pytest.mark.asyncio
async def test_exclusion_is_explicit_and_has_no_candidate_or_project_binding(candidate_env):
    repository, sessions, _ = candidate_env
    await _seed_archive_target(sessions)
    decision = await repository.record_review_decision(
        "owner-a",
        "batch-a",
        "component-a",
        {
            "operation_id": uuid.uuid4(),
            "expected_previous_revision": 0,
            "decision": "excluded",
            "reason": "Source material is not authorized for this evaluation",
        },
        actor_id="actor-a",
    )
    assert decision.decision == "excluded"
    assert decision.candidate_revision_id is None
    assert decision.project_id is None
    async with sessions() as session:
        row = (await session.execute(select(t.material_candidate_review_decisions))).mappings().one()
    assert row["decision"] == "excluded" and row["reason"]


@pytest.mark.asyncio
async def test_review_decision_cannot_bind_another_owners_project_component(candidate_env):
    repository, sessions, _ = candidate_env
    await _seed_archive_target(sessions)
    async with sessions.begin() as session:
        await session.execute(insert(t.projects).values(id="project-other", owner_id="other-owner", name="Other", created_at="2026-01-01T00:00:00+00:00", result_revision=0))
        await session.execute(
            insert(t.project_components).values(id="project-component-other", project_id="project-other", source_component_id="source-other", name_at_link="Other component", kind="llm", created_at="2026-01-01T00:00:00+00:00")
        )
    candidate = await repository.create_revision("owner-a", "batch-a", "component-a", _input_request(), actor_id="actor-a")
    with pytest.raises(NotFound):
        await repository.record_review_decision(
            "owner-a",
            "batch-a",
            "component-a",
            {
                "operation_id": uuid.uuid4(),
                "expected_previous_revision": 0,
                "decision": "approved",
                "candidate_revision_id": candidate.revision_id,
                "candidate_revision": candidate.revision,
                "candidate_hash": candidate.content_sha256,
                "quality_report_hash": candidate.quality.report_sha256,
                "project_id": "project-other",
                "project_component_id": "project-component-other",
                "reason": "Cross-owner mapping is forbidden",
            },
            actor_id="actor-a",
        )
    async with sessions() as session:
        assert not (await session.execute(select(t.material_candidate_review_decisions))).all()


@pytest.mark.asyncio
async def test_blocked_candidate_quality_cannot_be_human_approved(candidate_env):
    repository, sessions, _ = candidate_env
    await _seed_archive_target(sessions)
    request = CandidateRevisionCreate.model_validate(
        {**_input_request().model_dump(mode="python"), "input_rows": [{"sample_id": "same", "input": "Question", "source_ref": "source:1"}, {"sample_id": "same", "input": "Other question", "source_ref": "source:2"}]}
    )
    candidate = await repository.create_revision("owner-a", "batch-a", "component-a", request, actor_id="actor-a")
    assert candidate.quality.status == "blocked"
    with pytest.raises(Conflict):
        await repository.record_review_decision(
            "owner-a",
            "batch-a",
            "component-a",
            {
                "operation_id": uuid.uuid4(),
                "expected_previous_revision": 0,
                "decision": "approved",
                "candidate_revision_id": candidate.revision_id,
                "candidate_revision": candidate.revision,
                "candidate_hash": candidate.content_sha256,
                "quality_report_hash": candidate.quality.report_sha256,
                "project_id": "project-a",
                "project_component_id": "project-component-a",
                "reason": "Must not override deterministic blocker",
            },
            actor_id="actor-a",
        )


async def _seed_archive_source(sessions, source_store):
    artifact_id = "mat_" + "a" * 32
    source_bytes = b"Question one\n"
    digest = hashlib.sha256(source_bytes).hexdigest()
    source_store.write(artifact_id, io.BytesIO(source_bytes))
    async with sessions.begin() as session:
        await session.execute(
            insert(t.material_artifacts).values(
                id=artifact_id,
                batch_id="batch-a",
                file_name="source.txt",
                authorization_basis="user_provided",
                purpose="evaluation",
                sensitivity="internal",
                retention_until="2099-01-01T00:00:00+00:00",
                status="uploaded",
                storage_key=artifact_id,
                sha256=digest,
                size_bytes=len(source_bytes),
                created_at="2026-01-01T00:00:00+00:00",
                uploaded_at="2026-01-01T00:00:00+00:00",
                parse_status="parsed",
                parser_version="material-parser-v1",
                parse_result_hash="c" * 64,
                parse_block_count=1,
                parsed_at="2026-01-01T00:00:00+00:00",
            )
        )
        await session.execute(insert(t.material_artifact_components).values(batch_id="batch-a", artifact_id=artifact_id, component_id="component-a"))
    return artifact_id, digest


def _archive_input_request(source_id, source_hash):
    return _input_request(
        source_bindings=[
            {
                "artifact_id": source_id,
                "artifact_sha256": source_hash,
                "parser_version": "material-parser-v1",
                "source_locations": [{"line": 1}],
            }
        ]
    )


@pytest.mark.asyncio
async def test_archive_requires_explicit_review_of_every_manifest_component(candidate_env):
    repository, sessions, _ = candidate_env
    await _seed_archive_target(sessions)
    with pytest.raises(Conflict):
        await repository.archive_batch(
            "owner-a",
            "batch-a",
            {
                "operation_id": uuid.uuid4(),
                "project_id": "project-a",
                "purpose": "acceptance",
                "confirmed": True,
            },
            actor_id="actor-a",
        )
    async with sessions() as session:
        assert not (await session.execute(select(t.datasets))).all()
        assert not (await session.execute(select(t.material_batch_archives))).all()


@pytest.mark.asyncio
async def test_archive_creates_new_input_dataset_and_v2_snapshot_is_a_separate_action(candidate_env, tmp_path):
    repository, sessions, candidate_store = candidate_env
    await _seed_archive_target(sessions)
    source_store = MaterialArtifactStore(tmp_path / "archive-sources")
    source_id, source_hash = await _seed_archive_source(sessions, source_store)
    repository.source_store = source_store
    candidate = await repository.create_revision("owner-a", "batch-a", "component-a", _archive_input_request(source_id, source_hash), actor_id="actor-a")
    decision = await repository.record_review_decision(
        "owner-a",
        "batch-a",
        "component-a",
        {
            "operation_id": uuid.uuid4(),
            "expected_previous_revision": 0,
            "decision": "approved",
            "candidate_revision_id": candidate.revision_id,
            "candidate_revision": candidate.revision,
            "candidate_hash": candidate.content_sha256,
            "quality_report_hash": candidate.quality.report_sha256,
            "project_id": "project-a",
            "project_component_id": "project-component-a",
            "reason": "Synthetic input reviewed",
        },
        actor_id="actor-a",
    )
    reference_candidate = await repository.create_revision("owner-a", "batch-a", "component-a", _reference_request(candidate), actor_id="actor-a")

    operation_id = uuid.uuid4()
    receipt = await repository.archive_batch(
        "owner-a",
        "batch-a",
        {
            "operation_id": operation_id,
            "project_id": "project-a",
            "purpose": "acceptance",
            "confirmed": True,
        },
        actor_id="actor-a",
    )

    assert receipt.operation_id == operation_id
    assert receipt.manifest_component_count == 1
    assert receipt.included_component_count == 1 and receipt.excluded_component_count == 0
    assert receipt.unarchived_reference_candidate_count == 1
    archived = receipt.components[0]
    assert archived.outcome == "included"
    assert archived.review_decision_id == decision.id
    assert archived.candidate_revision_id == candidate.revision_id
    dataset = await EvaluationRepository(sessions).get_dataset("owner-a", "project-a", archived.dataset_id)
    assert dataset["status"] == "draft" and dataset["sample_count"] == 1
    samples = await EvaluationRepository(sessions).read_samples("owner-a", "project-a", archived.dataset_id, references=True)
    assert samples == [{"dataset_id": archived.dataset_id, "sample_id": "sample-1", "input": "Question one", "source_ref": "source:1", "slice_tag": "default", "expected": None}]
    async with sessions() as session:
        assert not (await session.execute(select(t.evaluation_input_revisions).where(t.evaluation_input_revisions.c.dataset_id == archived.dataset_id))).all()
        assert not (await session.execute(select(t.references).where(t.references.c.dataset_id == archived.dataset_id))).all()
        archive_row = (await session.execute(select(t.material_batch_archives).where(t.material_batch_archives.c.id == receipt.id))).mappings().one()
        assert archive_row["unarchived_reference_candidate_count"] == 1
        component_row = (await session.execute(select(t.material_components).where(t.material_components.c.batch_id == "batch-a", t.material_components.c.component_id == "component-a"))).mappings().one()
        assert component_row["status"] == "archived"
    replay = await repository.get_batch_archive_receipt("owner-a", operation_id)
    assert replay == receipt
    with pytest.raises(Conflict):
        await repository.archive_batch("owner-a", "batch-a", {"operation_id": uuid.uuid4(), "project_id": "project-a", "purpose": "acceptance", "confirmed": True}, actor_id="actor-a")

    snapshot_repository = EvaluationRepository(sessions)
    snapshot = await snapshot_repository.freeze_input_snapshot(
        "owner-a",
        "project-a",
        archived.dataset_id,
        dataset["revision"],
        input_snapshot_hash([QASample(sample_id="sample-1", input="Question one", source_ref="source:1")]),
        str(uuid.uuid4()),
    )
    assert snapshot["sample_count"] == 1
    assert snapshot["input_hash"] == input_snapshot_hash([QASample(sample_id="sample-1", input="Question one", source_ref="source:1")])
    async with sessions() as session:
        stored_snapshot = (await session.execute(select(t.evaluation_input_revisions).where(t.evaluation_input_revisions.c.dataset_id == archived.dataset_id))).mappings().one()
    assert stored_snapshot["input_hash"] == snapshot["input_hash"]
    assert reference_candidate.revision_id != candidate.revision_id


@pytest.mark.asyncio
async def test_archive_fails_closed_when_candidate_or_source_changes_after_review(candidate_env, tmp_path):
    repository, sessions, _ = candidate_env
    await _seed_archive_target(sessions)
    source_store = MaterialArtifactStore(tmp_path / "archive-source-changed")
    source_id, source_hash = await _seed_archive_source(sessions, source_store)
    repository.source_store = source_store
    candidate = await repository.create_revision("owner-a", "batch-a", "component-a", _archive_input_request(source_id, source_hash), actor_id="actor-a")
    await repository.record_review_decision(
        "owner-a",
        "batch-a",
        "component-a",
        {
            "operation_id": uuid.uuid4(),
            "expected_previous_revision": 0,
            "decision": "approved",
            "candidate_revision_id": candidate.revision_id,
            "candidate_revision": candidate.revision,
            "candidate_hash": candidate.content_sha256,
            "quality_report_hash": candidate.quality.report_sha256,
            "project_id": "project-a",
            "project_component_id": "project-component-a",
            "reason": "Reviewed",
        },
        actor_id="actor-a",
    )
    path = source_store._path(source_id)
    path.write_bytes(b"tampered source")
    with pytest.raises(Conflict):
        await repository.archive_batch("owner-a", "batch-a", {"operation_id": uuid.uuid4(), "project_id": "project-a", "purpose": "acceptance", "confirmed": True}, actor_id="actor-a")
    async with sessions() as session:
        assert not (await session.execute(select(t.datasets))).all()
        assert not (await session.execute(select(t.material_batch_archives))).all()

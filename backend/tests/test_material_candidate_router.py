from __future__ import annotations

import base64
import hashlib
import io
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.evaluation import tables as t
from app.evaluation.material_artifact_store import MaterialArtifactStore
from app.evaluation.material_candidate_repository import MaterialCandidateRepository
from app.evaluation.material_candidate_store import MaterialCandidateArtifactStore
from app.evaluation.material_repository import MaterialIntakeRepository
from app.evaluation.schema import upgrade_evaluation_schema
from app.gateway.auth.models import User
from app.gateway.auth_disabled import AUTH_SOURCE_AUTH_DISABLED, AUTH_SOURCE_INTERNAL
from app.gateway.authz import AuthContext, Permissions
from app.gateway.routers import evaluation_candidates, evaluation_materials


@pytest_asyncio.fixture
async def api(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'candidate-router.db'}")
    await upgrade_evaluation_schema(engine)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    material_store = MaterialArtifactStore(tmp_path / "source", max_file_size_bytes=1024)
    candidate_store = MaterialCandidateArtifactStore(tmp_path / "candidates", base64.b64encode(b"c" * 32))
    source = b"Question one\n"
    source_hash = hashlib.sha256(source).hexdigest()
    material_store.write("mat_" + "a" * 32, io.BytesIO(source))
    async with engine.begin() as connection:
        await connection.execute(insert(t.material_batches).values(id="batch-a", owner_id=str(UUID(int=1)), name="Synthetic", status="open", component_count=1, created_at="2026-01-01T00:00:00+00:00", updated_at="2026-01-01T00:00:00+00:00"))
        await connection.execute(insert(t.material_components).values(batch_id="batch-a", component_id="component-a", name="Synthetic", kind="llm", purpose="test", status="parsed"))
        await connection.execute(
            insert(t.material_artifacts).values(
                id="mat_" + "a" * 32,
                batch_id="batch-a",
                file_name="source.txt",
                authorization_basis="user_provided",
                purpose="test",
                sensitivity="internal",
                retention_until="2099-01-01T00:00:00+00:00",
                status="uploaded",
                storage_key="mat_" + "a" * 32,
                sha256=source_hash,
                size_bytes=len(source),
                created_at="2026-01-01T00:00:00+00:00",
                uploaded_at="2026-01-01T00:00:00+00:00",
                parse_status="parsed",
                parser_version="material-parser-v1",
                parse_result_hash="b" * 64,
                parsed_at="2026-01-01T00:00:00+00:00",
            )
        )
        await connection.execute(insert(t.material_artifact_components).values(batch_id="batch-a", artifact_id="mat_" + "a" * 32, component_id="component-a"))
    app = FastAPI()
    app.state.actor = 1
    app.state.internal = False
    app.state.permissions = [Permissions.EVALUATION_PROJECTS_READ, Permissions.EVALUATION_PROJECTS_WRITE]
    app.state.evaluation_material_repo = MaterialIntakeRepository(sessions)
    app.state.evaluation_material_store = material_store
    app.state.evaluation_material_candidate_store = candidate_store
    app.state.evaluation_material_candidate_repo = MaterialCandidateRepository(sessions, candidate_store, material_store)

    @app.middleware("http")
    async def auth(request: Request, call_next):
        if app.state.actor:
            user = User(id=UUID(int=app.state.actor), email="synthetic@example.com", password_hash="x", system_role="user", needs_setup=getattr(app.state, "needs_setup", False))
            request.state.user = user
            request.state.auth_source = AUTH_SOURCE_INTERNAL if app.state.internal else AUTH_SOURCE_AUTH_DISABLED
            request.state.auth = AuthContext(user=user, permissions=app.state.permissions)
        return await call_next(request)

    app.include_router(evaluation_materials.router)
    app.include_router(evaluation_candidates.router)
    async with AsyncClient(transport=ASGITransport(app), base_url="http://fixture") as client:
        yield client, app, sessions, candidate_store
    await engine.dispose()


def create_payload(**overrides):
    payload = {
        "operation_id": str(uuid4()),
        "candidate_kind": "input",
        "persist_content": True,
        "authorization_basis": "explicit_consent",
        "purpose": "synthetic evaluation",
        "sensitivity": "internal",
        "retention_until": (datetime.now(UTC) + timedelta(days=2)).isoformat(),
        "expected_previous_revision": 0,
        "source_bindings": [{"artifact_id": "mat_" + "a" * 32, "artifact_sha256": hashlib.sha256(b"Question one\n").hexdigest(), "parser_version": "material-parser-v1", "source_locations": [{"line": 1}]}],
        "input_rows": [{"sample_id": "s1", "input": "Question one", "source_ref": "source:1"}],
    }
    return {**payload, **overrides}


BASE = "/api/evaluation/material-batches/batch-a/components/component-a/candidates"


@pytest.mark.asyncio
async def test_candidate_api_requires_human_authenticated_caller_and_configured_services(api):
    client, app, _, _ = api
    app.state.actor = 0
    assert (await client.get(BASE)).status_code == 401
    app.state.actor = 1
    app.state.internal = True
    assert (await client.get(BASE)).status_code == 403
    app.state.internal = False
    app.state.needs_setup = True
    assert (await client.get(BASE)).status_code == 403
    app.state.needs_setup = False
    app.state.evaluation_material_candidate_repo = None
    assert (await client.get(BASE)).status_code == 503
    app.state.evaluation_material_candidate_repo = object()
    app.state.evaluation_material_candidate_store = None
    assert (await client.post(BASE, json=create_payload())).status_code == 503


@pytest.mark.asyncio
async def test_create_list_and_content_open_are_metadata_safe_and_receipt_precedes_decrypt(api, monkeypatch):
    client, app, sessions, store = api
    created = await client.post(BASE, json=create_payload())
    assert created.status_code == 201, created.text
    metadata = created.json()
    metadata_text = json.dumps(metadata)
    assert all(value not in metadata_text for value in ("Question one", "storage_key", "artifact_id", "owner_id", "actor_id", str(UUID(int=1)), "cand_"))
    create_receipt = await client.get(f"/api/evaluation/material-candidates/operations/{metadata['operation_id']}")
    assert create_receipt.status_code == 200
    assert all(value not in create_receipt.text for value in ("cand_", "storage_key", "Question one", "actor_id", str(UUID(int=1))))
    app.state.actor = 2
    cross_owner_receipt = await client.get(f"/api/evaluation/material-candidates/operations/{metadata['operation_id']}")
    assert cross_owner_receipt.status_code == 404
    app.state.actor = 1
    listed = await client.get(BASE)
    assert listed.status_code == 200
    assert all(value not in listed.text for value in ("Question one", "owner_id", "actor_id", str(UUID(int=1))))
    assert "no-store" in listed.headers["cache-control"]
    invalid_sentinel = "PRIVATE_INPUT_SENTINEL"
    invalid = await client.post(BASE, json=create_payload(operation_id=invalid_sentinel))
    assert invalid.status_code == 422 and invalid_sentinel not in invalid.text
    revision_id = metadata["revision_id"]
    content_url = f"/api/evaluation/material-candidates/{revision_id}/content"
    denied = await client.post(content_url, json={"operation_id": str(uuid4()), "open_content": False})
    assert denied.status_code == 422
    assert "no-store" in denied.headers["cache-control"]

    operation_id = uuid4()
    original_open = app.state.evaluation_material_candidate_repo.record_content_open
    opened = False

    async def check_committed_open(*args, **kwargs):
        nonlocal opened
        result = await original_open(*args, **kwargs)
        async with sessions() as session:
            receipt = (await session.execute(select(t.material_candidate_content_receipts).where(t.material_candidate_content_receipts.c.operation_id == str(operation_id)))).first()
        assert receipt is not None
        opened = True
        return result

    original_read = store.read

    def check_receipt_before_decrypt(*args, **kwargs):
        assert opened
        return original_read(*args, **kwargs)

    monkeypatch.setattr(app.state.evaluation_material_candidate_repo, "record_content_open", check_committed_open)
    monkeypatch.setattr(store, "read", check_receipt_before_decrypt)
    response = await client.post(content_url, json={"operation_id": str(operation_id), "open_content": True})
    assert response.status_code == 200, response.text
    assert "private" in response.headers["cache-control"] and "no-store" in response.headers["cache-control"]
    assert response.json()["rows"][0]["input"] == "Question one"
    replay = await client.post(content_url, json={"operation_id": str(operation_id), "open_content": True})
    assert replay.status_code == 409 and "Question one" not in replay.text
    receipt = await client.get(f"/api/evaluation/material-candidates/operations/{operation_id}")
    assert receipt.status_code == 200 and "Question one" not in receipt.text
    assert "actor_id" not in receipt.text and str(UUID(int=1)) not in receipt.text
    assert "private" in receipt.headers["cache-control"] and "no-store" in receipt.headers["cache-control"]


@pytest.mark.asyncio
async def test_candidate_routes_hide_other_owners_and_reject_unmapped_source_and_oversize_body(api):
    client, app, _, _ = api
    await client.post(BASE, json=create_payload())
    revision_id = (await client.get(BASE)).json()["input"][0]["revision_id"]
    app.state.actor = 2
    hidden = await client.get(BASE)
    assert hidden.status_code == 404
    hidden_content = await client.post(
        f"/api/evaluation/material-candidates/{revision_id}/content",
        json={"operation_id": str(uuid4()), "open_content": True},
    )
    assert hidden_content.status_code == 404
    app.state.actor = 1
    invalid = create_payload(source_bindings=[{"artifact_id": "missing", "artifact_sha256": "0" * 64, "parser_version": "material-parser-v1", "source_locations": [{"line": 1}]}])
    assert (await client.post(BASE, json=invalid)).status_code in {404, 409}
    oversized = b"{" + b" " * (10 * 1024 * 1024 + 128 * 1024)
    response = await client.post(BASE, content=oversized, headers={"content-type": "application/json"})
    assert response.status_code == 413
    assert "no-store" in response.headers["cache-control"]
    content_response = await client.post(
        "/api/evaluation/material-candidates/cand_" + "a" * 32 + "/content",
        content=b" " * 4097,
        headers={"content-type": "application/json"},
    )
    assert content_response.status_code == 413
    assert "no-store" in content_response.headers["cache-control"]


@pytest.mark.asyncio
async def test_expired_candidate_content_open_consumes_receipt_and_never_replays(api):
    client, app, _, _ = api
    created = await client.post(BASE, json=create_payload())
    assert created.status_code == 201
    revision_id = created.json()["revision_id"]
    async with app.state.evaluation_material_candidate_repo.sf.begin() as session:
        await session.execute(t.material_candidate_revisions.update().where(t.material_candidate_revisions.c.id == revision_id).values(retention_until=(datetime.now(UTC) - timedelta(minutes=1)).isoformat()))
    operation_id = uuid4()
    url = f"/api/evaluation/material-candidates/{revision_id}/content"
    expired = await client.post(url, json={"operation_id": str(operation_id), "open_content": True})
    assert expired.status_code == 410
    assert "Question one" not in expired.text
    replay = await client.post(url, json={"operation_id": str(operation_id), "open_content": True})
    assert replay.status_code == 409
    receipt = await client.get(f"/api/evaluation/material-candidates/operations/{operation_id}")
    assert receipt.status_code == 200 and "Question one" not in receipt.text


@pytest.mark.asyncio
@pytest.mark.parametrize("corruption", ["tag", "hash"])
async def test_corrupt_ciphertext_consumes_open_operation_and_never_replays(api, corruption):
    client, app, _, store = api
    created = await client.post(BASE, json=create_payload())
    assert created.status_code == 201
    revision_id = created.json()["revision_id"]
    target = await app.state.evaluation_material_candidate_repo.get_content_target(str(UUID(int=1)), revision_id)
    if corruption == "tag":
        path = store._artifact_path(target.artifact_id)
        sealed = bytearray(path.read_bytes())
        sealed[-1] ^= 1
        path.write_bytes(sealed)
    else:
        async with app.state.evaluation_material_candidate_repo.sf.begin() as session:
            await session.execute(t.material_candidate_revisions.update().where(t.material_candidate_revisions.c.id == revision_id).values(content_sha256="0" * 64))
    operation_id = uuid4()
    url = f"/api/evaluation/material-candidates/{revision_id}/content"
    failed = await client.post(url, json={"operation_id": str(operation_id), "open_content": True})
    assert failed.status_code == 503
    assert "no-store" in failed.headers["cache-control"]
    assert "Question one" not in failed.text
    replay = await client.post(url, json={"operation_id": str(operation_id), "open_content": True})
    assert replay.status_code == 409
    receipt = await client.get(f"/api/evaluation/material-candidates/operations/{operation_id}")
    assert receipt.status_code == 200 and "Question one" not in receipt.text


@pytest.mark.asyncio
async def test_review_and_archive_routes_are_explicit_metadata_only_and_reconcile_exact_id(api):
    client, app, sessions, _ = api
    async with sessions.begin() as session:
        await session.execute(insert(t.projects).values(id="project-review", owner_id=str(UUID(int=1)), name="Synthetic review target", created_at="2026-01-01T00:00:00+00:00", result_revision=0))
        await session.execute(
            insert(t.project_components).values(
                id="component-review", project_id="project-review", source_component_id="source-component-review", name_at_link="Synthetic review component", kind="llm", created_at="2026-01-01T00:00:00+00:00"
            )
        )

    created = await client.post(BASE, json=create_payload())
    assert created.status_code == 201, created.text
    candidate = created.json()
    review_url = "/api/evaluation/material-batches/batch-a/components/component-a/review-decisions"
    review_operation = uuid4()
    review_payload = {
        "operation_id": str(review_operation),
        "expected_previous_revision": 0,
        "decision": "approved",
        "candidate_revision_id": candidate["revision_id"],
        "candidate_revision": candidate["revision"],
        "candidate_hash": candidate["content_sha256"],
        "quality_report_hash": candidate["quality"]["report_sha256"],
        "project_id": "project-review",
        "project_component_id": "component-review",
        "reason": "Synthetic reviewer verified the exact candidate",
    }
    decided = await client.post(review_url, json=review_payload)
    assert decided.status_code == 201, decided.text
    assert decided.json()["candidate_hash"] == candidate["content_sha256"]
    assert "input" not in decided.text and "expected" not in decided.text
    history = await client.get(review_url)
    assert history.status_code == 200 and len(history.json()["decisions"]) == 1

    archive_url = "/api/evaluation/material-batches/batch-a/archive"
    archive_operation = uuid4()
    archive_payload = {"operation_id": str(archive_operation), "project_id": "project-review", "purpose": "acceptance", "confirmed": True}
    archived = await client.post(archive_url, json=archive_payload)
    assert archived.status_code == 201, archived.text
    document = archived.json()
    assert document["manifest_component_count"] == 1 and document["included_component_count"] == 1
    assert document["components"][0]["dataset_id"]
    assert "Question one" not in archived.text and "Answer" not in archived.text
    receipt = await client.get(f"/api/evaluation/material-batches/archive-operations/{archive_operation}")
    assert receipt.status_code == 200 and receipt.json() == document
    assert "Question one" not in receipt.text and "expected" not in receipt.text
    replay = await client.post(archive_url, json=archive_payload)
    assert replay.status_code == 409


@pytest.mark.asyncio
async def test_archive_api_rejects_batch_without_an_explicit_decision(api):
    client, _, _, _ = api
    response = await client.post(
        "/api/evaluation/material-batches/batch-a/archive",
        json={"operation_id": str(uuid4()), "project_id": "missing", "purpose": "acceptance", "confirmed": True},
    )
    assert response.status_code == 404

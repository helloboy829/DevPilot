from __future__ import annotations

import base64
import json
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.evaluation.datasets import DatasetImport, SourceDeclaration, parse_samples
from app.evaluation.material_candidate_store import MaterialCandidateArtifactStore
from app.evaluation.reference_repository import ReferenceRepository
from app.evaluation.references import input_snapshot_hash
from app.evaluation.repository import EvaluationRepository
from app.evaluation.schema import upgrade_evaluation_schema
from app.gateway.auth.models import User
from app.gateway.auth_disabled import AUTH_SOURCE_AUTH_DISABLED, AUTH_SOURCE_INTERNAL
from app.gateway.authz import AuthContext, Permissions
from app.gateway.routers import evaluation_references


@pytest_asyncio.fixture
async def api(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'dat02-reference-api.db'}")
    await upgrade_evaluation_schema(engine)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    artifact_store = MaterialCandidateArtifactStore(tmp_path / "reference-artifacts", base64.b64encode(b"a" * 32))
    repository = ReferenceRepository(sessions, artifact_store)
    datasets = EvaluationRepository(sessions)
    owner = str(UUID(int=101))
    project = await datasets.create_project(owner, "Synthetic API project")
    dataset = await datasets.create_dataset(
        owner,
        project["id"],
        "Synthetic QA",
        "baseline",
        SourceDeclaration(label="Fixture", reference="fixture:qa", authorization_basis="Synthetic owned", attested=True),
    )
    samples = parse_samples(DatasetImport(revision=1, format="json", content=json.dumps([{"sample_id": "q1", "input": "Question", "source_ref": "record:1"}])))
    imported = await datasets.replace_samples(owner, project["id"], dataset["id"], dataset["revision"], samples)
    input_revision = await datasets.freeze_input_snapshot(owner, project["id"], dataset["id"], imported["revision"], input_snapshot_hash(samples), str(uuid4()))

    app = FastAPI()
    app.state.evaluation_reference_repo = repository
    app.state.evaluation_repo = datasets
    app.state.actor = 101
    app.state.internal = False
    app.state.permissions = [Permissions.EVALUATION_PROJECTS_READ, Permissions.EVALUATION_PROJECTS_WRITE, Permissions.EVALUATION_PROJECTS_REVIEW]

    @app.middleware("http")
    async def auth(request: Request, call_next):
        if app.state.actor:
            user = User(id=UUID(int=app.state.actor), email="fixture@example.com", password_hash="x", system_role="user", needs_setup=False)
            request.state.user = user
            request.state.auth_source = AUTH_SOURCE_INTERNAL if app.state.internal else AUTH_SOURCE_AUTH_DISABLED
            request.state.auth = AuthContext(user=user, permissions=app.state.permissions)
        return await call_next(request)

    app.include_router(evaluation_references.router)
    base = f"/api/evaluation/projects/{project['id']}"
    async with AsyncClient(transport=ASGITransport(app), base_url="http://fixture") as client:
        yield client, app, owner, project, input_revision, base
    await engine.dispose()


@pytest.mark.asyncio
async def test_input_snapshot_api_freezes_and_reconciles_original_operation(api):
    client, app, _owner, _project, _initial_revision, base = api
    dataset = await app.state.evaluation_repo.create_dataset(
        str(UUID(int=101)),
        base.rsplit("/", 1)[1],
        "Snapshot API dataset",
        "baseline",
        SourceDeclaration(label="Synthetic", reference="fixture:snapshot", authorization_basis="Synthetic owned", attested=True),
    )
    samples = parse_samples(DatasetImport(revision=1, format="json", content=json.dumps([{"sample_id": "q1", "input": "API pinned input", "source_ref": "record:api"}])))
    imported = await app.state.evaluation_repo.replace_samples(str(UUID(int=101)), base.rsplit("/", 1)[1], dataset["id"], dataset["revision"], samples)
    from app.evaluation.references import input_snapshot_hash

    path = f"{base}/datasets/{dataset['id']}/input-revisions"
    operation_id = str(uuid4())
    invalid = await client.post(path, json={"revision": imported["revision"], "input_hash": "a" * 64, "operation_id": str(uuid4())})
    assert invalid.status_code == 409
    payload = {"revision": imported["revision"], "input_hash": input_snapshot_hash(samples), "operation_id": operation_id}
    created = await client.post(path, json=payload)
    assert created.status_code == 200
    assert created.json()["input_revision"]["input_hash"] == payload["input_hash"]
    assert created.json()["operation"]["operation_id"] == operation_id
    assert len((await client.get(path)).json()["input_revisions"]) == 1
    duplicate = await client.post(path, json=payload)
    assert duplicate.status_code == 200
    assert duplicate.json()["input_revision"]["id"] == created.json()["input_revision"]["id"]
    receipt = await client.get(base + "/reference-operations/" + operation_id)
    assert receipt.status_code == 200 and receipt.json()["operation"]["resource_id"] == created.json()["input_revision"]["id"]


@pytest.mark.asyncio
async def test_input_snapshot_sample_index_exposes_only_owner_scoped_ids_for_reference_authoring(api):
    client, app, _owner, _project, input_revision, base = api
    path = f"{base}/input-revisions/{input_revision['id']}/samples"
    response = await client.get(path)
    assert response.status_code == 200
    assert response.json() == {"sample_ids": ["q1"]}
    assert "Question" not in response.text and "expected" not in response.text

    app.state.actor = 202
    cross_owner = await client.get(path)
    assert cross_owner.status_code == 404
    assert "q1" not in cross_owner.text


def candidate_payload(input_revision_id: str, op_id: str | None = None, text: str = "SYNTHETIC_PRIVATE_REFERENCE"):
    return {
        "input_revision_id": input_revision_id,
        "sample_id": "q1",
        "operation_id": op_id or str(uuid4()),
        "content": {"plain_text": text},
        "source": {
            "label": "Synthetic review",
            "reference": "fixture:gold-q1",
            "authorization_basis": "Synthetic data owned by tester",
            "attested": True,
        },
    }


@pytest.mark.asyncio
async def test_reference_api_creation_lists_metadata_and_reconciles_exact_operation(api):
    client, _app, _owner, _project, input_revision, base = api
    path = base + "/reference-revisions"
    op_id = str(uuid4())
    created = await client.post(path, json=candidate_payload(input_revision["id"], op_id))
    assert created.status_code == 200
    assert "private" in created.headers["cache-control"] and "no-store" in created.headers["cache-control"]
    assert created.json()["reference"]["status"] == "candidate"
    assert "body" not in created.json()["reference"]
    assert "SYNTHETIC_PRIVATE_REFERENCE" not in created.text
    assert created.json()["operation"]["operation_id"] == op_id
    assert created.json()["operation"]["outcome"] == "committed"

    listed = await client.get(path, params={"input_revision_id": input_revision["id"]})
    assert listed.status_code == 200
    assert "no-store" in listed.headers["cache-control"]
    assert len(listed.json()["references"]) == 1
    assert "body" not in listed.json()["references"][0]

    reconciled = await client.get(base + "/reference-operations/" + op_id)
    assert reconciled.status_code == 200
    assert reconciled.json()["status"] == "committed"
    assert reconciled.json()["operation"]["outcome"] == "committed"
    unknown = await client.get(base + "/reference-operations/" + str(uuid4()))
    assert unknown.status_code == 200 and unknown.json()["status"] == "unknown"


@pytest.mark.asyncio
async def test_reference_api_approves_reveals_revokes_and_never_reveals_after_revoke(api):
    client, _app, _owner, _project, input_revision, base = api
    candidate = await client.post(base + "/reference-revisions", json=candidate_payload(input_revision["id"]))
    assert candidate.status_code == 200
    revision_id = candidate.json()["reference"]["id"]

    review = await client.post(
        f"{base}/reference-revisions/{revision_id}/reveal",
        json={"purpose": "reference_review", "operation_id": str(uuid4())},
    )
    assert review.status_code == 200 and review.json()["body"] == "SYNTHETIC_PRIVATE_REFERENCE"
    assert "no-store" in review.headers["cache-control"]

    decision = await client.post(
        f"{base}/reference-revisions/{revision_id}/decisions",
        json={"expected_revision": 0, "decision": "approved", "reason": "Synthetic review", "operation_id": str(uuid4())},
    )
    assert decision.status_code == 200
    assert decision.json()["reference"]["status"] == "approved"

    plan_set = await client.post(
        base + "/reference-sets",
        json={"input_revision_id": input_revision["id"], "required_sample_ids": ["q1"], "operation_id": str(uuid4())},
    )
    assert plan_set.status_code == 200
    set_id = plan_set.json()["reference_set"]["id"]
    assert plan_set.json()["reference_set"]["items"][0]["reference_revision_id"] == revision_id

    revoke = await client.post(
        f"{base}/reference-revisions/{revision_id}/decisions",
        json={"expected_revision": 1, "decision": "revoked", "reason": "Synthetic source withdrawal", "operation_id": str(uuid4())},
    )
    assert revoke.status_code == 200
    assert revoke.json()["reference"]["status"] == "revoked"

    hidden = await client.post(
        f"{base}/reference-revisions/{revision_id}/reveal",
        json={"purpose": "reference_review", "operation_id": str(uuid4())},
    )
    assert hidden.status_code == 404
    assert "SYNTHETIC_PRIVATE_REFERENCE" not in hidden.text
    old_set = await client.get(f"{base}/reference-sets/{set_id}")
    assert old_set.status_code == 200
    assert old_set.json()["reference_set"]["items"][0]["reference_revision_id"] == revision_id
    blocked_set = await client.post(
        base + "/reference-sets",
        json={"input_revision_id": input_revision["id"], "required_sample_ids": ["q1"], "operation_id": str(uuid4())},
    )
    assert blocked_set.status_code == 409


@pytest.mark.asyncio
async def test_reference_api_replacement_creates_new_candidate_revision(api):
    client, _app, _owner, _project, input_revision, base = api
    created = await client.post(base + "/reference-revisions", json=candidate_payload(input_revision["id"], text="First answer"))
    assert created.status_code == 200
    first_id = created.json()["reference"]["id"]
    replacement = await client.post(
        f"{base}/reference-revisions/{first_id}/revisions",
        json={
            "expected_previous_revision": 1,
            "operation_id": str(uuid4()),
            "content": {"plain_text": "Replacement answer"},
            "source": candidate_payload(input_revision["id"])["source"],
        },
    )
    assert replacement.status_code == 200
    assert replacement.json()["reference"]["id"] != first_id
    assert replacement.json()["reference"]["revision"] == 2
    assert replacement.json()["reference"]["status"] == "candidate"
    assert "Replacement answer" not in replacement.text


@pytest.mark.asyncio
async def test_reference_api_hides_cross_owner_and_internal_reveal_errors(api):
    client, app, _owner, _project, input_revision, base = api
    created = await client.post(base + "/reference-revisions", json=candidate_payload(input_revision["id"]))
    revision_id = created.json()["reference"]["id"]

    app.state.actor = 202
    other_owner = await client.post(
        f"{base}/reference-revisions/{revision_id}/reveal",
        json={"purpose": "reference_review", "operation_id": str(uuid4())},
    )
    assert other_owner.status_code == 404
    assert "SYNTHETIC_PRIVATE_REFERENCE" not in other_owner.text

    app.state.actor = 101
    app.state.internal = True
    internal = await client.get(base + "/reference-revisions/" + revision_id)
    assert internal.status_code == 403
    app.state.internal = False
    app.state.actor = 0
    unauthenticated = await client.get(base + "/reference-revisions")
    assert unauthenticated.status_code == 401


@pytest.mark.asyncio
async def test_reference_api_enforces_strict_request_limits(api):
    client, _app, _owner, _project, input_revision, base = api
    payload = candidate_payload(input_revision["id"])
    payload["content"] = {"plain_text": "x" * 10_001}
    too_large = await client.post(base + "/reference-revisions", json=payload)
    assert too_large.status_code == 422
    invalid = await client.post(base + "/reference-revisions", json={**candidate_payload(input_revision["id"]), "unexpected": True})
    assert invalid.status_code == 422

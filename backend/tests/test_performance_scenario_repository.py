import base64
import json
from uuid import uuid4

import pytest
from sqlalchemy import select, update
from test_dispatch_journal import prepared as prepared
from test_evaluation_plans import draft, limits

from app.evaluation import tables as t
from app.evaluation.datasets import DatasetImport, QASample, SourceDeclaration, parse_samples
from app.evaluation.material_candidate_store import MaterialCandidateArtifactStore
from app.evaluation.performance_run_repository import PerformanceRunRepository
from app.evaluation.performance_scenario_repository import PerformanceScenarioRepository
from app.evaluation.performance_scenarios import PerformanceProfile
from app.evaluation.plans import PlanCreate
from app.evaluation.reference_repository import ReferenceRepository
from app.evaluation.references import ReferenceContentInput, ReferenceSourceDTO, input_snapshot_hash
from app.evaluation.registry import fingerprint
from app.evaluation.repository import Conflict, NotFound


def profile(**changes):
    return PerformanceProfile.model_validate(
        {
            "concurrency": 2,
            "measured_request_count": 5,
            "warmup_request_count": 1,
            "duration_limit_seconds": None,
            "request_timeout_ms": 1000,
            "max_in_flight": 2,
            "wall_time_limit_seconds": 60,
            "drain_limit_seconds": 10,
            "max_request_bytes": 10000,
            "max_response_bytes": 10000,
            "max_total_bytes": 100000,
            **changes,
        }
    )


@pytest.mark.asyncio
async def test_scenario_freezes_sorted_manifest_owner_scope_and_audit(prepared):
    repo, _, project, source_plan, _ = prepared
    project_id = project
    source = source_plan["definition"]
    component_id = source_plan["component_id"]
    version = {"id": source["request_version_id"], "protected_hash": source["request_protected_hash"]}
    dataset = {key: source[key] for key in ("dataset_id", "dataset_revision", "dataset_hash")}
    dataset = {"id": dataset["dataset_id"], "revision": dataset["dataset_revision"], "content_hash": dataset["dataset_hash"]}
    plan = await repo.create_plan("owner", project_id, component_id, PlanCreate.model_validate(draft(version, dataset, limits=limits(mode="performance", request_count=5))))
    scenarios = PerformanceScenarioRepository(repo.sf)
    result = await scenarios.create("owner", project_id, component_id, plan["id"], profile())
    definition = result["definition"]
    assert [(entry["phase"], entry["case_id"], entry["iteration"]) for entry in definition["manifest"]] == [
        ("warmup", "a", 0),
        ("measurement", "a", 0),
        ("measurement", "z", 0),
        ("measurement", "a", 1),
        ("measurement", "z", 1),
        ("measurement", "a", 2),
    ]
    assert "expected" not in json.dumps(result)
    assert await scenarios.get("owner", project_id, result["id"]) == result
    async with repo.sf() as session:
        events = (await session.execute(select(t.performance_scenario_audit.c.action))).scalars().all()
    assert events == ["scenario_frozen"]
    with pytest.raises(NotFound):
        await scenarios.get("another-owner", project_id, result["id"])


@pytest.mark.asyncio
async def test_scenario_persists_and_revalidates_frozen_concurrency_matrix(prepared):
    repo, _, project_id, source_plan, _ = prepared
    source = source_plan["definition"]
    version = {"id": source["request_version_id"], "protected_hash": source["request_protected_hash"]}
    dataset = {"id": source["dataset_id"], "revision": source["dataset_revision"], "content_hash": source["dataset_hash"]}
    plan = await repo.create_plan(
        "owner",
        project_id,
        source_plan["component_id"],
        PlanCreate.model_validate(draft(version, dataset, limits=limits(mode="performance", request_count=5))),
    )

    scenario = await PerformanceScenarioRepository(repo.sf).create("owner", project_id, source_plan["component_id"], plan["id"], profile(max_in_flight=8), concurrency_steps=[1, 2, 4], repeats=2)

    matrix = scenario["definition"]["matrix"]
    assert matrix["schema"] == "devpilot-performance-matrix.v1"
    assert len(matrix["slots"]) == 6
    assert matrix["planned_request_count_total"] == 36
    assert len({slot["slot_id"] for slot in matrix["slots"]}) == 6
    assert await PerformanceScenarioRepository(repo.sf).get("owner", project_id, scenario["id"]) == scenario
    changed = {**scenario["definition"], "matrix": {**matrix, "repeats": 3}}
    async with repo.sf.begin() as session:
        await session.execute(update(t.performance_scenarios).where(t.performance_scenarios.c.id == scenario["id"]).values(definition=changed, definition_hash=fingerprint(changed)))
    with pytest.raises(Conflict):
        await PerformanceScenarioRepository(repo.sf).get("owner", project_id, scenario["id"])


@pytest.mark.asyncio
async def test_v2_scenario_uses_pinned_cases_and_blocks_new_scenario_after_reference_revocation(prepared):
    repo, _, project_id, old_plan, _ = prepared
    source = old_plan["definition"]
    component_id = old_plan["component_id"]
    version = {"id": source["request_version_id"], "protected_hash": source["request_protected_hash"]}
    dataset = await repo.create_dataset("owner", project_id, "v2 performance", "baseline", SourceDeclaration(label="Synthetic", reference="fixture:perf", authorization_basis="Synthetic", attested=True))
    frozen_samples = [QASample(sample_id="q1", input="Pinned first", source_ref="record:1"), QASample(sample_id="q2", input="Pinned second", source_ref="record:2")]
    imported = await repo.replace_samples("owner", project_id, dataset["id"], dataset["revision"], frozen_samples)
    input_revision = await repo.freeze_input_snapshot("owner", project_id, dataset["id"], imported["revision"], input_snapshot_hash(frozen_samples), str(uuid4()))
    artifact_store = MaterialCandidateArtifactStore(__import__("pathlib").Path(repo.sf.kw["bind"].url.database).parent / "performance-reference-artifacts", base64.b64encode(b"w" * 32))
    references = ReferenceRepository(repo.sf, artifact_store)
    source_declaration = ReferenceSourceDTO(label="Synthetic review", reference="fixture:perf-gold", authorization_basis="Synthetic", attested=True)
    ref_ids = []
    for sample_id in ("q1", "q2"):
        candidate = await references.create_reference_candidate("owner", project_id, input_revision["id"], sample_id, str(uuid4()), ReferenceContentInput(plain_text=f"answer-{sample_id}"), source_declaration)
        await references.record_reference_decision("owner", project_id, candidate.id, 0, "approved", "Synthetic approval", str(uuid4()))
        ref_ids.append(candidate.id)
    reference_set = await references.build_reference_set("owner", project_id, input_revision["id"], ("q1", "q2"), str(uuid4()))
    plan_payload = draft(
        version,
        {"id": dataset["id"], "revision": imported["revision"], "content_hash": imported["content_hash"]},
        limits=limits(mode="performance", request_count=5),
        input_revision_id=input_revision["id"],
        input_hash=input_revision["input_hash"],
        reference_set_id=reference_set.id,
        reference_set_revision=reference_set.revision,
        reference_set_hash=reference_set.reference_set_hash,
        reference_required=True,
    )
    plan = await repo.create_plan("owner", project_id, component_id, PlanCreate.model_validate(plan_payload))
    await repo.replace_samples(
        "owner",
        project_id,
        dataset["id"],
        imported["revision"],
        parse_samples(
            DatasetImport(
                revision=1, format="json", content=json.dumps([{"sample_id": "q1", "input": "Changed latest draft", "source_ref": "record:changed"}, {"sample_id": "q2", "input": "Changed latest draft two", "source_ref": "record:changed2"}])
            )
        ),
    )
    scenarios = PerformanceScenarioRepository(repo.sf)
    scenario = await scenarios.create("owner", project_id, component_id, plan["id"], profile())
    assert scenario["definition"]["case_order"] == ["q1", "q2"]
    assert scenario["definition"]["input_revision_id"] == input_revision["id"]
    assert "answer-q1" not in json.dumps(scenario)

    await references.record_reference_decision("owner", project_id, ref_ids[0], 1, "revoked", "Synthetic source withdrawn", str(uuid4()))
    with pytest.raises(Conflict):
        await scenarios.create("owner", project_id, component_id, plan["id"], profile())
    with pytest.raises(Conflict):
        await PerformanceRunRepository(repo.sf).create_run("owner", project_id, scenario["id"], scenario["definition_hash"], confirmed=True)
    assert await scenarios.get("owner", project_id, scenario["id"]) == scenario


@pytest.mark.asyncio
async def test_scenario_rejects_measurement_count_different_from_frozen_plan(prepared):
    repo, _, project_id, plan, _ = prepared
    source = plan["definition"]
    performance_plan = await repo.create_plan(
        "owner",
        project_id,
        plan["component_id"],
        PlanCreate.model_validate(
            draft(
                {"id": source["request_version_id"], "protected_hash": source["request_protected_hash"]},
                {"id": source["dataset_id"], "revision": source["dataset_revision"], "content_hash": source["dataset_hash"]},
                limits=limits(mode="performance", request_count=3),
            )
        ),
    )
    with pytest.raises(Conflict):
        await PerformanceScenarioRepository(repo.sf).create("owner", project_id, plan["component_id"], performance_plan["id"], profile(measured_request_count=5))


@pytest.mark.asyncio
async def test_scenario_rejects_effectiveness_plan(prepared):
    repo, _, project, source_plan, _ = prepared
    project_id = project
    source = source_plan["definition"]
    component_id = source_plan["component_id"]
    version = {"id": source["request_version_id"], "protected_hash": source["request_protected_hash"]}
    dataset = {"id": source["dataset_id"], "revision": source["dataset_revision"], "content_hash": source["dataset_hash"]}
    plan = await repo.create_plan("owner", project_id, component_id, PlanCreate.model_validate(draft(version, dataset)))
    with pytest.raises(Conflict):
        await PerformanceScenarioRepository(repo.sf).create("owner", project_id, component_id, plan["id"], profile())

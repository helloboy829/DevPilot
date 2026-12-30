import pytest
from pydantic import ValidationError

from app.evaluation.performance_scenarios import PerformanceProfile, PerformanceScenarioCreate, build_case_manifest, build_scenario_matrix


def test_manifest_cycles_sorted_cases_and_preserves_each_ordinal():
    manifest = build_case_manifest(["case-b", "case-a"], warmup_count=1, measured_count=5)

    assert manifest == [
        {"ordinal": 0, "phase": "warmup", "case_id": "case-a", "iteration": 0},
        {"ordinal": 1, "phase": "measurement", "case_id": "case-a", "iteration": 0},
        {"ordinal": 2, "phase": "measurement", "case_id": "case-b", "iteration": 0},
        {"ordinal": 3, "phase": "measurement", "case_id": "case-a", "iteration": 1},
        {"ordinal": 4, "phase": "measurement", "case_id": "case-b", "iteration": 1},
        {"ordinal": 5, "phase": "measurement", "case_id": "case-a", "iteration": 2},
    ]


@pytest.mark.parametrize("case_ids", [[], ["same", "same"], [""]])
def test_manifest_rejects_empty_or_ambiguous_case_scope(case_ids):
    with pytest.raises(ValueError):
        build_case_manifest(case_ids, warmup_count=0, measured_count=1)


@pytest.mark.parametrize(
    "changes",
    [
        {"concurrency": 0},
        {"concurrency": 65},
        {"measured_request_count": 0},
        {"measured_request_count": 10_001},
        {"max_in_flight": 65},
        {"wall_time_limit_seconds": 30, "request_timeout_ms": 30_001},
        {"duration_limit_seconds": 0},
        {"max_total_bytes": 0},
    ],
)
def test_profile_rejects_unbounded_or_contradictory_limits(changes):
    payload = {
        "concurrency": 4,
        "measured_request_count": 20,
        "warmup_request_count": 2,
        "duration_limit_seconds": None,
        "request_timeout_ms": 30_000,
        "max_in_flight": 4,
        "wall_time_limit_seconds": 300,
        "drain_limit_seconds": 30,
        "max_request_bytes": 1_000_000,
        "max_response_bytes": 1_000_000,
        "max_total_bytes": 10_000_000,
    }
    payload.update(changes)

    with pytest.raises(ValidationError):
        PerformanceProfile.model_validate(payload)


@pytest.mark.parametrize(
    "matrix_fields",
    [
        {"concurrency_steps": [1, 2]},
        {"repeats": 2},
        {"concurrency_steps": [1, 2], "repeats": True},
        {"concurrency_steps": [1, True], "repeats": 2},
        {"concurrency_steps": [1], "repeats": 2},
        {"concurrency_steps": [1, 2, 3], "repeats": 2},
        {"concurrency_steps": [-1, 2], "repeats": 2},
    ],
)
def test_scenario_create_rejects_partial_or_invalid_matrix_fields(matrix_fields):
    with pytest.raises(ValidationError):
        PerformanceScenarioCreate.model_validate(
            {
                "plan_id": "plan-a",
                "profile": {
                    "concurrency": 1,
                    "measured_request_count": 20,
                    "warmup_request_count": 0,
                    "request_timeout_ms": 1000,
                    "max_in_flight": 2,
                    "wall_time_limit_seconds": 60,
                    "drain_limit_seconds": 10,
                    "max_request_bytes": 10000,
                    "max_response_bytes": 10000,
                    "max_total_bytes": 100000,
                },
                "confirmed": True,
                **matrix_fields,
            }
        )


def test_duration_is_optional_but_measured_count_remains_finite():
    profile = PerformanceProfile.model_validate(
        {
            "concurrency": 4,
            "measured_request_count": 20,
            "warmup_request_count": 2,
            "duration_limit_seconds": None,
            "request_timeout_ms": 30_000,
            "max_in_flight": 4,
            "wall_time_limit_seconds": 300,
            "drain_limit_seconds": 30,
            "max_request_bytes": 1_000_000,
            "max_response_bytes": 1_000_000,
            "max_total_bytes": 10_000_000,
        }
    )

    assert profile.measured_request_count == 20
    assert profile.duration_limit_seconds is None


def test_matrix_freezes_ordered_concurrency_steps_and_stable_slot_identity():
    base = PerformanceProfile.model_validate(
        {
            "concurrency": 1,
            "measured_request_count": 20,
            "warmup_request_count": 2,
            "duration_limit_seconds": None,
            "request_timeout_ms": 1000,
            "max_in_flight": 8,
            "wall_time_limit_seconds": 60,
            "drain_limit_seconds": 10,
            "max_request_bytes": 10000,
            "max_response_bytes": 10000,
            "max_total_bytes": 100000,
        }
    )

    matrix = build_scenario_matrix("a" * 64, base, concurrency_steps=[1, 2, 4], repeats=2)

    assert matrix["schema"] == "devpilot-performance-matrix.v1"
    assert [(slot["step"], slot["repeat"]) for slot in matrix["slots"]] == [(0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1)]
    assert len({slot["profile_hash"] for slot in matrix["slots"][:2]}) == 1
    assert len({slot["profile_hash"] for slot in matrix["slots"][2:4]}) == 1
    assert len({slot["profile_hash"] for slot in matrix["slots"][4:]}) == 1
    assert [profile["concurrency"] for profile in matrix["profiles"]] == [1, 2, 4]
    assert matrix["planned_request_count_total"] == 132
    assert matrix["max_total_bytes_total"] == 600000
    assert matrix["matrix_hash"] == build_scenario_matrix("a" * 64, base, concurrency_steps=[1, 2, 4], repeats=2)["matrix_hash"]
    assert matrix["matrix_hash"] != build_scenario_matrix("b" * 64, base, concurrency_steps=[1, 2, 4], repeats=2)["matrix_hash"]
    assert matrix["slots"][0]["slot_id"] != build_scenario_matrix("a" * 64, base, concurrency_steps=[1, 2, 4], repeats=3)["slots"][0]["slot_id"]


@pytest.mark.parametrize(
    "steps,repeats",
    [
        ([1], 1),
        ([1, 1], 1),
        ([2, 1], 1),
        ([0, 2], 1),
        ([1, 65], 1),
        ([1, 2], 0),
        ([1, 2], 101),
    ],
)
def test_matrix_rejects_invalid_or_unbounded_concurrency_steps(steps, repeats):
    base = PerformanceProfile.model_validate(
        {
            "concurrency": 1,
            "measured_request_count": 20,
            "warmup_request_count": 0,
            "request_timeout_ms": 1000,
            "max_in_flight": 64,
            "wall_time_limit_seconds": 60,
            "drain_limit_seconds": 10,
            "max_request_bytes": 10000,
            "max_response_bytes": 10000,
            "max_total_bytes": 100000,
        }
    )

    with pytest.raises(ValueError):
        build_scenario_matrix("a" * 64, base, concurrency_steps=steps, repeats=repeats)


@pytest.mark.parametrize(
    "measured_count,warmup_count,max_total_bytes,repeats",
    [
        (10_000, 1_000, 1_000_000_000, 5),
        (100, 0, 600_000_000, 2),
    ],
)
def test_matrix_rejects_aggregate_request_or_byte_budget_overflow(measured_count, warmup_count, max_total_bytes, repeats):
    base = PerformanceProfile.model_validate(
        {
            "concurrency": 1,
            "measured_request_count": measured_count,
            "warmup_request_count": warmup_count,
            "request_timeout_ms": 1000,
            "max_in_flight": 64,
            "wall_time_limit_seconds": 60,
            "drain_limit_seconds": 10,
            "max_request_bytes": 10000,
            "max_response_bytes": 10000,
            "max_total_bytes": max_total_bytes,
        }
    )

    with pytest.raises(ValueError, match="aggregate matrix budget"):
        build_scenario_matrix("a" * 64, base, concurrency_steps=[1, 2], repeats=repeats)

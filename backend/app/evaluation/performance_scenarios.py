"""Bounded, immutable performance scenario contracts. No requests are sent here."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, StrictInt, field_validator, model_validator

from app.evaluation.datasets import StrictDTO
from app.evaluation.registry import fingerprint

_CASE_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


class PerformanceProfile(StrictDTO):
    concurrency: int = Field(ge=1, le=64)
    measured_request_count: int = Field(ge=1, le=10_000)
    warmup_request_count: int = Field(ge=0, le=1_000)
    duration_limit_seconds: int | None = Field(default=None, ge=1, le=3_600)
    request_timeout_ms: int = Field(ge=100, le=300_000)
    max_in_flight: int = Field(ge=1, le=64)
    wall_time_limit_seconds: int = Field(ge=1, le=7_200)
    drain_limit_seconds: int = Field(ge=1, le=300)
    max_request_bytes: int = Field(ge=1, le=10_000_000)
    max_response_bytes: int = Field(ge=1, le=10_000_000)
    max_total_bytes: int = Field(ge=1, le=1_000_000_000)

    @model_validator(mode="after")
    def validate_budget(self):
        if self.max_in_flight < self.concurrency:
            raise ValueError("max_in_flight must cover configured concurrency")
        if self.request_timeout_ms > self.wall_time_limit_seconds * 1000:
            raise ValueError("request timeout exceeds wall-time limit")
        if self.drain_limit_seconds > self.wall_time_limit_seconds:
            raise ValueError("drain limit exceeds wall-time limit")
        if self.max_total_bytes < self.max_request_bytes + self.max_response_bytes:
            raise ValueError("total byte budget must cover one bounded request and response")
        return self


class ManifestEntry(StrictDTO):
    ordinal: int = Field(ge=0)
    phase: Literal["warmup", "measurement"]
    case_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    iteration: int = Field(ge=0)


def build_case_manifest(case_ids: list[str] | tuple[str, ...], *, warmup_count: int, measured_count: int) -> list[dict]:
    """Freeze sorted case cycling with independent phase iteration origins."""
    if not case_ids or any(not isinstance(case_id, str) or not _CASE_ID.fullmatch(case_id) for case_id in case_ids):
        raise ValueError("Invalid case scope")
    if len(set(case_ids)) != len(case_ids):
        raise ValueError("Duplicate case IDs")
    if not isinstance(warmup_count, int) or isinstance(warmup_count, bool) or warmup_count < 0:
        raise ValueError("Invalid warmup count")
    if not isinstance(measured_count, int) or isinstance(measured_count, bool) or measured_count < 1:
        raise ValueError("Invalid measured count")

    ordered = sorted(case_ids)
    entries = []
    ordinal = 0
    for phase, count in (("warmup", warmup_count), ("measurement", measured_count)):
        for index in range(count):
            entries.append(
                ManifestEntry(
                    ordinal=ordinal,
                    phase=phase,
                    case_id=ordered[index % len(ordered)],
                    iteration=index // len(ordered),
                ).model_dump()
            )
            ordinal += 1
    return entries


_MAX_MATRIX_STEPS = 16
_MAX_MATRIX_REPEATS = 100
_MAX_MATRIX_SLOTS = _MAX_MATRIX_STEPS * _MAX_MATRIX_REPEATS
_MAX_MATRIX_REQUESTS = 100_000
_MAX_MATRIX_BYTES = 1_000_000_000


def build_scenario_matrix(base_scenario_hash: str, base_profile: PerformanceProfile, *, concurrency_steps: list[int] | tuple[int, ...], repeats: int) -> dict:
    """Freeze a bounded concurrency matrix without creating or dispatching runs."""
    if not isinstance(base_scenario_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", base_scenario_hash):
        raise ValueError("Invalid base scenario hash")
    if not isinstance(base_profile, PerformanceProfile):
        raise ValueError("Invalid base profile")
    if not isinstance(concurrency_steps, (list, tuple)) or not 2 <= len(concurrency_steps) <= _MAX_MATRIX_STEPS:
        raise ValueError("Invalid matrix step count")
    if type(repeats) is not int or not 1 <= repeats <= _MAX_MATRIX_REPEATS:
        raise ValueError("Invalid matrix repeat count")

    steps = list(concurrency_steps)
    if any(type(step) is not int or not 1 <= step <= base_profile.max_in_flight for step in steps):
        raise ValueError("Concurrency steps must fit the frozen in-flight bound")
    if any(left >= right for left, right in zip(steps, steps[1:])):
        raise ValueError("Concurrency steps must be strictly increasing")
    if len(steps) * repeats > _MAX_MATRIX_SLOTS:
        raise ValueError("Matrix slot budget exceeded")

    profiles = []
    step_profiles = []
    for concurrency in steps:
        profile_data = base_profile.model_dump(mode="json")
        profile_data["concurrency"] = concurrency
        profile = PerformanceProfile.model_validate(profile_data).model_dump(mode="json")
        profiles.append(profile)
        step_profiles.append({"concurrency": concurrency, "profile_hash": fingerprint(profile)})

    matrix_identity = {
        "schema": "devpilot-performance-matrix.v1",
        "base_scenario_hash": base_scenario_hash,
        "repeats": repeats,
        "steps": step_profiles,
    }
    matrix_id = fingerprint(matrix_identity)
    slots = []
    for step_index, step_profile in enumerate(step_profiles):
        for repeat_index in range(repeats):
            slot_identity = {
                "matrix_id": matrix_id,
                "step": step_index,
                "concurrency": step_profile["concurrency"],
                "repeat": repeat_index,
                "profile_hash": step_profile["profile_hash"],
            }
            slots.append({**slot_identity, "slot_id": fingerprint(slot_identity)})

    planned_request_count_total = sum((profile["measured_request_count"] + profile["warmup_request_count"]) * repeats for profile in profiles)
    max_total_bytes_total = sum(profile["max_total_bytes"] * repeats for profile in profiles)
    if planned_request_count_total > _MAX_MATRIX_REQUESTS or max_total_bytes_total > _MAX_MATRIX_BYTES:
        raise ValueError("aggregate matrix budget exceeded")

    definition = {
        **matrix_identity,
        "matrix_id": matrix_id,
        "profiles": profiles,
        "slots": slots,
        "planned_request_count_total": planned_request_count_total,
        "max_total_bytes_total": max_total_bytes_total,
    }
    return {**definition, "matrix_hash": fingerprint(definition)}


class PerformanceScenarioCreate(StrictDTO):
    plan_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    profile: PerformanceProfile
    concurrency_steps: list[StrictInt] | None = Field(default=None, min_length=2, max_length=_MAX_MATRIX_STEPS)
    repeats: StrictInt | None = Field(default=None, ge=1, le=_MAX_MATRIX_REPEATS)
    confirmed: Literal[True]

    @model_validator(mode="after")
    def matrix_fields_are_paired_and_ordered(self):
        if (self.concurrency_steps is None) != (self.repeats is None):
            raise ValueError("Concurrency steps and repeats must be supplied together")
        if self.concurrency_steps is not None:
            if any(not 1 <= step <= 64 for step in self.concurrency_steps):
                raise ValueError("Concurrency steps are out of bounds")
            if any(left >= right for left, right in zip(self.concurrency_steps, self.concurrency_steps[1:])):
                raise ValueError("Concurrency steps must be strictly increasing")
            if self.concurrency_steps[-1] > self.profile.max_in_flight:
                raise ValueError("Concurrency steps exceed the frozen in-flight bound")
        return self

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit boolean confirmation required")
        return value


class PerformanceRunCreate(StrictDTO):
    run_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    scenario_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    scenario_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    matrix_slot_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit boolean confirmation required")
        return value


class PerformanceRunAdmission(StrictDTO):
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit boolean confirmation required")
        return value


class PerformanceWorkloadPreflight(StrictDTO):
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit sensitive-open confirmation required")
        return value


class PerformanceMetricsRevisionCreate(StrictDTO):
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit boolean confirmation required")
        return value


class PerformanceMatrixSelectionCreate(StrictDTO):
    slot_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    run_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    metrics_revision_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit boolean confirmation required")
        return value

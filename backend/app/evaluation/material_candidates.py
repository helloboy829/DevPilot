"""Deterministic, content-safe candidate revision contracts and quality reports."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from devpilot.datasets import MAX_SAMPLES, normalized_question
from pydantic import BaseModel, Field, field_validator, model_validator

from app.evaluation.datasets import StrictDTO

CANDIDATE_QUALITY_RULES_VERSION = "dat03-candidate-quality-v1"
_INVALID_STRUCTURE = "Invalid candidate structure"
_SAMPLE_ID_PATTERN = r"^[A-Za-z0-9_-]{1,80}$"
_SHA256_PATTERN = r"^[0-9a-f]{64}$"


class CandidateInputRow(StrictDTO):
    sample_id: str = Field(pattern=_SAMPLE_ID_PATTERN)
    input: str = Field(min_length=1, max_length=10_000)
    source_ref: str = Field(min_length=1, max_length=500)
    slice_tag: str = Field(default="default", min_length=1, max_length=80)


class CandidateReferenceRow(StrictDTO):
    sample_id: str = Field(pattern=_SAMPLE_ID_PATTERN)
    expected: str = Field(min_length=1, max_length=10_000)
    source_ref: str = Field(min_length=1, max_length=500)


class CandidateSourceBinding(StrictDTO):
    artifact_id: str = Field(min_length=1, max_length=200)
    artifact_sha256: str = Field(pattern=_SHA256_PATTERN)
    parser_version: str = Field(min_length=1, max_length=100)
    source_locations: list[dict[str, str | int]] = Field(min_length=1)

    @model_validator(mode="after")
    def locations_are_present(self) -> CandidateSourceBinding:
        if any(not location for location in self.source_locations):
            raise ValueError("Source locations are required")
        return self


class CandidateRevisionCreate(StrictDTO):
    operation_id: UUID
    candidate_kind: Literal["input", "reference"]
    persist_content: Literal[True]
    authorization_basis: Literal["user_provided", "public_domain", "license", "contract", "explicit_consent"]
    purpose: str = Field(min_length=1, max_length=500)
    sensitivity: Literal["public", "internal", "confidential", "restricted"]
    retention_until: datetime
    expected_previous_revision: int = Field(ge=0)
    source_bindings: list[CandidateSourceBinding] = Field(min_length=1)
    input_revision_id: str | None = Field(default=None, min_length=1, max_length=200)
    input_revision_hash: str | None = Field(default=None, pattern=_SHA256_PATTERN)
    input_rows: list[CandidateInputRow] | None = None
    reference_rows: list[CandidateReferenceRow] | None = None

    @model_validator(mode="after")
    def validate_candidate_shape(self) -> CandidateRevisionCreate:
        expected_input = self.candidate_kind == "input"
        rows = self.input_rows if expected_input else self.reference_rows
        other_rows = self.reference_rows if expected_input else self.input_rows
        if rows is None or other_rows is not None or not 1 <= len(rows) <= MAX_SAMPLES:
            raise ValueError(_INVALID_STRUCTURE)
        if expected_input:
            if self.input_revision_id is not None or self.input_revision_hash is not None:
                raise ValueError(_INVALID_STRUCTURE)
        elif not self.input_revision_id or not self.input_revision_hash:
            raise ValueError(_INVALID_STRUCTURE)
        return self


class CandidateReviewDecisionCreate(StrictDTO):
    operation_id: UUID
    expected_previous_revision: int = Field(ge=0)
    decision: Literal["approved", "rejected", "changes_requested", "excluded"]
    candidate_revision_id: str | None = Field(default=None, min_length=1, max_length=32)
    candidate_revision: int | None = Field(default=None, ge=1)
    candidate_hash: str | None = Field(default=None, pattern=_SHA256_PATTERN)
    quality_report_hash: str | None = Field(default=None, pattern=_SHA256_PATTERN)
    project_id: str | None = Field(default=None, min_length=1, max_length=64)
    project_component_id: str | None = Field(default=None, min_length=1, max_length=64)
    reason: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def coherent_binding(self):
        candidate_fields = (self.candidate_revision_id, self.candidate_revision, self.candidate_hash, self.quality_report_hash)
        project_fields = (self.project_id, self.project_component_id)
        if self.decision == "excluded":
            if any(value is not None for value in (*candidate_fields, *project_fields)):
                raise ValueError("Excluded components cannot bind a candidate or project component")
        elif any(value is None for value in candidate_fields):
            raise ValueError("Candidate review must bind its exact candidate and quality report")
        if self.decision == "approved" and any(value is None for value in project_fields):
            raise ValueError("Approval must bind an explicit project component")
        if (self.project_id is None) != (self.project_component_id is None):
            raise ValueError("Project and project component must be bound together")
        return self


class CandidateReviewDecisionMetadata(StrictDTO):
    id: str = Field(min_length=1, max_length=32)
    operation_id: UUID
    batch_id: str = Field(min_length=1, max_length=32)
    component_id: str = Field(min_length=1, max_length=80)
    revision: int = Field(ge=1)
    decision: Literal["approved", "rejected", "changes_requested", "excluded"]
    candidate_revision_id: str | None = Field(default=None, min_length=1, max_length=32)
    candidate_revision: int | None = Field(default=None, ge=1)
    candidate_hash: str | None = Field(default=None, pattern=_SHA256_PATTERN)
    quality_report_hash: str | None = Field(default=None, pattern=_SHA256_PATTERN)
    project_id: str | None = Field(default=None, min_length=1, max_length=64)
    project_component_id: str | None = Field(default=None, min_length=1, max_length=64)
    reason: str = Field(min_length=1, max_length=1000)
    actor_id: str = Field(min_length=1, max_length=64)
    created_at: datetime


class MaterialBuildOperationReceipt(StrictDTO):
    operation_id: UUID
    operation_kind: Literal["review_decision", "batch_archive"]
    batch_id: str = Field(min_length=1, max_length=32)
    resource_id: str = Field(min_length=1, max_length=32)
    outcome: Literal["committed"]
    created_at: datetime


class CandidateBatchArchiveCreate(StrictDTO):
    operation_id: UUID
    project_id: str = Field(min_length=1, max_length=64)
    purpose: Literal["baseline", "acceptance"]
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def explicit_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit archive confirmation required")
        return value


class CandidateComponentArchiveMetadata(StrictDTO):
    component_id: str = Field(min_length=1, max_length=80)
    outcome: Literal["included", "excluded"]
    project_id: str
    project_component_id: str | None
    dataset_id: str | None
    review_decision_id: str
    candidate_revision_id: str | None
    candidate_hash: str | None
    input_revision_id: str | None
    input_hash: str | None
    dataset_hash: str | None
    reason: str


class CandidateBatchArchiveMetadata(StrictDTO):
    id: str = Field(min_length=1, max_length=32)
    operation_id: UUID
    batch_id: str = Field(min_length=1, max_length=32)
    project_id: str = Field(min_length=1, max_length=64)
    manifest_component_count: int = Field(ge=1)
    included_component_count: int = Field(ge=1)
    excluded_component_count: int = Field(ge=0)
    unarchived_reference_candidate_count: int = Field(ge=0)
    archive_sha256: str = Field(pattern=_SHA256_PATTERN)
    components: list[CandidateComponentArchiveMetadata]
    created_at: datetime


class CandidateIssue(StrictDTO):
    code: str = Field(pattern=r"^[a-z][a-z0-9_]{0,79}$")
    sample_id: str | None = Field(default=None, pattern=_SAMPLE_ID_PATTERN)
    source_ref: str | None = Field(default=None, min_length=1, max_length=500)


class CandidateQualityReport(StrictDTO):
    status: Literal["pass", "warning", "blocked"]
    rules_version: str = Field(min_length=1, max_length=100)
    candidate_hash: str = Field(pattern=_SHA256_PATTERN)
    report_hash: str = Field(pattern=_SHA256_PATTERN)
    issues: list[CandidateIssue]


def _digest(value: object) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _row_payload(row: CandidateInputRow | CandidateReferenceRow | dict) -> dict:
    if isinstance(row, BaseModel):
        return row.model_dump(mode="json", exclude_none=True)
    if isinstance(row, dict):
        return row
    raise ValueError(_INVALID_STRUCTURE)


def candidate_hash(
    kind: Literal["input", "reference"],
    rows: list[CandidateInputRow | CandidateReferenceRow] | list[dict],
    source_manifest_hash: str,
    *,
    linked_input_revision_id: str | None = None,
    linked_input_hash: str | None = None,
) -> str:
    if kind not in ("input", "reference") or not isinstance(source_manifest_hash, str):
        raise ValueError(_INVALID_STRUCTURE)
    if kind == "input" and (linked_input_revision_id is not None or linked_input_hash is not None):
        raise ValueError(_INVALID_STRUCTURE)
    if kind == "reference" and ((linked_input_revision_id is None) != (linked_input_hash is None)):
        raise ValueError(_INVALID_STRUCTURE)
    if linked_input_hash is not None and re.fullmatch(_SHA256_PATTERN, linked_input_hash) is None:
        raise ValueError(_INVALID_STRUCTURE)
    try:
        payload = {
            "kind": kind,
            "rows": [_row_payload(row) for row in rows],
            "source_manifest_hash": source_manifest_hash,
        }
    except (TypeError, ValueError):
        raise ValueError(_INVALID_STRUCTURE) from None
    if kind == "reference":
        payload["linked_input_revision_id"] = linked_input_revision_id
        payload["linked_input_hash"] = linked_input_hash
    return _digest(payload)


def assess_candidate(
    kind: Literal["input", "reference"],
    rows: list[CandidateInputRow] | list[CandidateReferenceRow],
    *,
    source_manifest_hash: str,
    linked_input_sample_ids: set[str] | None = None,
    linked_input_revision_id: str | None = None,
    linked_input_hash: str | None = None,
    rules_version: str = CANDIDATE_QUALITY_RULES_VERSION,
) -> CandidateQualityReport:
    """Assess one revision; reference checks membership and requires linked ID and hash.

    Both reference linkage values are included in the candidate digest, which also
    binds the resulting report digest to that immutable input revision.
    """
    if kind not in ("input", "reference") or not isinstance(rows, list) or not 1 <= len(rows) <= MAX_SAMPLES:
        raise ValueError(_INVALID_STRUCTURE)
    if not isinstance(rules_version, str) or not rules_version.strip() or len(rules_version) > 100:
        raise ValueError(_INVALID_STRUCTURE)
    expected_type = CandidateInputRow if kind == "input" else CandidateReferenceRow
    if any(not isinstance(row, expected_type) for row in rows):
        raise ValueError(_INVALID_STRUCTURE)
    if kind == "reference":
        if linked_input_sample_ids is None or not isinstance(linked_input_revision_id, str) or not linked_input_revision_id.strip() or not isinstance(linked_input_hash, str) or not linked_input_hash.strip():
            raise ValueError(_INVALID_STRUCTURE)
    elif linked_input_revision_id is not None or linked_input_hash is not None:
        raise ValueError(_INVALID_STRUCTURE)

    issues: list[CandidateIssue] = []
    seen_ids: set[str] = set()
    seen_questions: set[str] = set()
    for row in rows:
        if row.sample_id in seen_ids:
            issues.append(CandidateIssue(code="duplicate_sample_id" if kind == "input" else "duplicate_reference_id", sample_id=row.sample_id, source_ref=row.source_ref))
        seen_ids.add(row.sample_id)

        if kind == "input":
            question = normalized_question(row.input)
            if question in seen_questions:
                issues.append(CandidateIssue(code="duplicate_normalized_input", sample_id=row.sample_id, source_ref=row.source_ref))
            seen_questions.add(question)
        elif row.sample_id not in linked_input_sample_ids:
            issues.append(CandidateIssue(code="reference_sample_not_in_input", sample_id=row.sample_id, source_ref=row.source_ref))

    candidate_digest = candidate_hash(
        kind,
        rows,
        source_manifest_hash,
        linked_input_revision_id=linked_input_revision_id,
        linked_input_hash=linked_input_hash,
    )
    status: Literal["pass", "warning", "blocked"] = "blocked" if issues else "pass"
    issue_payload = [issue.model_dump(mode="json", exclude_none=True) for issue in issues]
    report_digest = _digest(
        {
            "candidate_hash": candidate_digest,
            "issues": issue_payload,
            "rules_version": rules_version,
            "status": status,
        }
    )
    return CandidateQualityReport(
        status=status,
        rules_version=rules_version,
        candidate_hash=candidate_digest,
        report_hash=report_digest,
        issues=issues,
    )


class CandidateIssueSummary(StrictDTO):
    """Safe issue metadata; source references remain only in encrypted content."""

    code: str = Field(pattern=r"^[a-z][a-z0-9_]{0,79}$")
    sample_id: str | None = Field(default=None, pattern=_SAMPLE_ID_PATTERN)


class CandidateQualitySummary(StrictDTO):
    status: Literal["pass", "warning", "blocked"]
    rules_version: str = Field(min_length=1, max_length=64)
    report_sha256: str = Field(pattern=_SHA256_PATTERN)
    issues: list[CandidateIssueSummary]


class CandidateRevisionMetadata(StrictDTO):
    revision_id: str = Field(min_length=1, max_length=32)
    batch_id: str = Field(min_length=1, max_length=32)
    component_id: str = Field(min_length=1, max_length=80)
    candidate_kind: Literal["input", "reference"]
    revision: int = Field(ge=1)
    operation_id: UUID
    content_sha256: str = Field(pattern=_SHA256_PATTERN)
    size_bytes: int = Field(ge=0, le=100 * 1024 * 1024)
    key_version: str = Field(min_length=1, max_length=64)
    source_manifest_version: int = Field(ge=1)
    source_manifest_sha256: str = Field(pattern=_SHA256_PATTERN)
    authorization_basis: Literal["user_provided", "public_domain", "license", "contract", "explicit_consent"]
    purpose: str = Field(min_length=1, max_length=500)
    sensitivity: Literal["public", "internal", "confidential", "restricted"]
    retention_until: datetime
    actor_id: str = Field(min_length=1, max_length=64)
    created_at: datetime
    linked_input_revision_id: str | None = Field(default=None, min_length=1, max_length=32)
    linked_input_hash: str | None = Field(default=None, pattern=_SHA256_PATTERN)
    quality: CandidateQualitySummary


class CandidateRevisionSummary(StrictDTO):
    revision_id: str = Field(min_length=1, max_length=32)
    batch_id: str = Field(min_length=1, max_length=32)
    component_id: str = Field(min_length=1, max_length=80)
    candidate_kind: Literal["input", "reference"]
    revision: int = Field(ge=1)
    operation_id: UUID
    content_sha256: str = Field(pattern=_SHA256_PATTERN)
    source_manifest_version: int = Field(ge=1)
    source_manifest_sha256: str = Field(pattern=_SHA256_PATTERN)
    authorization_basis: Literal["user_provided", "public_domain", "license", "contract", "explicit_consent"]
    purpose: str = Field(min_length=1, max_length=500)
    sensitivity: Literal["public", "internal", "confidential", "restricted"]
    retention_until: datetime
    actor_id: str = Field(min_length=1, max_length=64)
    created_at: datetime
    linked_input_revision_id: str | None = Field(default=None, min_length=1, max_length=32)
    linked_input_hash: str | None = Field(default=None, pattern=_SHA256_PATTERN)
    quality: CandidateQualitySummary


class CandidateContentReceipt(StrictDTO):
    operation_id: UUID
    revision_id: str = Field(min_length=1, max_length=32)
    content_sha256: str = Field(pattern=_SHA256_PATTERN)
    actor_id: str = Field(min_length=1, max_length=64)
    created_at: datetime


class CandidateOperationReceipt(StrictDTO):
    operation_id: UUID
    operation_kind: Literal["candidate_create", "content_open"]
    candidate_revision_id: str = Field(min_length=1, max_length=32)
    content_sha256: str = Field(pattern=_SHA256_PATTERN)
    actor_id: str = Field(min_length=1, max_length=64)
    created_at: datetime

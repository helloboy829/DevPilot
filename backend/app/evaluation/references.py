"""DAT-02 reference lifecycle models and canonical snapshot hashes."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.evaluation.datasets import QASample, dataset_hash

ReferenceStatus = Literal["not_provided", "candidate", "approved", "rejected", "revoked"]
_HASH = r"^[0-9a-f]{64}$"
_MAX_REFERENCE_TEXT = 10_000
_MAX_REFERENCE_BYTES = 1_048_576


class _StrictDTO(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True, hide_input_in_errors=True)


class ReferenceSourceDTO(_StrictDTO):
    label: str = Field(min_length=1, max_length=160)
    reference: str = Field(min_length=1, max_length=500)
    authorization_basis: str = Field(min_length=1, max_length=1000)
    attested: Literal[True]


class ReferenceContentInput(_StrictDTO):
    plain_text: str | None = Field(default=None, min_length=1, max_length=_MAX_REFERENCE_TEXT)
    artifact_id: str | None = Field(default=None, min_length=1, max_length=128)
    artifact_sha256: str | None = Field(default=None, pattern=_HASH)
    artifact_size_bytes: int | None = Field(default=None, ge=1, le=_MAX_REFERENCE_BYTES)

    @model_validator(mode="after")
    def validate_exactly_one_storage_form(self) -> ReferenceContentInput:
        has_text = self.plain_text is not None
        has_artifact = self.artifact_id is not None or self.artifact_sha256 is not None or self.artifact_size_bytes is not None
        if has_text == has_artifact:
            raise ValueError("exactly one reference content storage form is required")
        if has_artifact and (self.artifact_id is None or self.artifact_sha256 is None or self.artifact_size_bytes is None):
            raise ValueError("artifact reference requires id, sha256 and size")
        return self


class ReferenceRevisionDocument(_StrictDTO):
    schema_version: Literal["qa-reference-revision.v2"]
    reference_revision_id: str = Field(min_length=1, max_length=64)
    input_revision_id: str = Field(min_length=1, max_length=64)
    sample_id: str = Field(min_length=1, max_length=80)
    revision: int = Field(ge=1)
    content_sha256: str = Field(pattern=_HASH)
    content_bytes: int = Field(ge=1, le=_MAX_REFERENCE_BYTES)
    artifact_id: str = Field(min_length=1, max_length=64)
    source_sha256: str = Field(pattern=_HASH)


class ReferenceMetadataDTO(_StrictDTO):
    id: str
    project_id: str
    input_revision_id: str
    sample_id: str
    revision: int
    status: ReferenceStatus
    content_sha256: str
    content_bytes: int
    source_sha256: str
    created_by: str
    created_at: datetime
    decision_revision: int


class ReferenceDecisionDTO(_StrictDTO):
    id: str
    reference_revision_id: str
    revision: int
    decision: Literal["approved", "rejected", "revoked"]
    content_sha256: str
    actor_id: str
    reason: str
    operation_id: str
    receipt_sha256: str
    created_at: datetime


class ReferenceSetItem(_StrictDTO):
    sample_id: str = Field(min_length=1, max_length=80)
    reference_revision_id: str | None = Field(default=None, min_length=1, max_length=64)
    status: ReferenceStatus
    content_sha256: str | None = Field(default=None, pattern=_HASH)

    @model_validator(mode="after")
    def validate_status_binding(self) -> ReferenceSetItem:
        if self.status == "not_provided":
            if self.reference_revision_id is not None or self.content_sha256 is not None:
                raise ValueError("not_provided cannot bind a reference revision")
        elif self.reference_revision_id is None or self.content_sha256 is None:
            raise ValueError("reference status requires revision and content hash")
        return self


class ReferenceOperationDTO(_StrictDTO):
    operation_id: str
    project_id: str
    operation_kind: Literal["input_snapshot_freeze", "candidate_create", "candidate_replace", "decision", "reference_set_create", "body_reveal"]
    resource_id: str
    resource_sha256: str | None
    request_sha256: str
    actor_id: str
    outcome: Literal["committed", "allowed", "denied", "unresolved"]
    receipt_sha256: str
    created_at: datetime


class ReferenceSetDTO(_StrictDTO):
    id: str
    project_id: str
    input_revision_id: str
    revision: int
    operation_id: str
    reference_set_hash: str
    item_count: int
    items: list[ReferenceSetItem]
    created_by: str
    created_at: datetime


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def operation_receipt_hash(document: dict[str, Any]) -> str:
    """Hash immutable operation metadata only; never include body contents."""
    return _canonical_hash(document)


def operation_request_hash(document: dict[str, Any]) -> str:
    """Fingerprint the exact requested operation without storing request content."""
    return _canonical_hash(document)


def legacy_dataset_hash(source: dict, purpose: str, samples: list[QASample]) -> str:
    """Return the unchanged v1 hash, including expected/reference text."""
    return dataset_hash(source, purpose, samples)


def input_snapshot_hash(samples: Iterable[QASample]) -> str:
    """Hash only input/provenance fields; reference text cannot affect this digest."""
    snapshot = {
        "schema": "qa-input-snapshot.v2",
        "samples": sorted(
            [sample.model_dump(exclude={"expected"}) for sample in samples],
            key=lambda sample: sample["sample_id"],
        ),
    }
    return _canonical_hash(snapshot)


def reference_revision_hash(document: ReferenceRevisionDocument | dict) -> str:
    """Hash the immutable content binding; lifecycle decisions are hashed separately."""
    revision = ReferenceRevisionDocument.model_validate(document)
    return _canonical_hash(revision.model_dump(mode="json"))


def reference_set_hash(items: Iterable[ReferenceSetItem]) -> str:
    """Hash a deterministic case-to-reference snapshot, independent of item order."""
    normalized = [ReferenceSetItem.model_validate(item).model_dump(mode="json") for item in items]
    return _canonical_hash({"schema": "qa-reference-set.v2", "items": sorted(normalized, key=lambda item: item["sample_id"])})

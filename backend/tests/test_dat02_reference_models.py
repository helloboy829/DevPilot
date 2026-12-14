from __future__ import annotations

import pytest

from app.evaluation.datasets import QASample, SourceDeclaration
from app.evaluation.references import (
    ReferenceContentInput,
    ReferenceSetItem,
    ReferenceStatus,
    input_snapshot_hash,
    legacy_dataset_hash,
    reference_revision_hash,
    reference_set_hash,
)


def source() -> dict:
    return SourceDeclaration(
        label="Synthetic source",
        reference="fixture:qa-v1",
        authorization_basis="Synthetic data owned by tester",
        attested=True,
    ).model_dump()


def sample(sample_id: str, question: str, expected: str | None = None) -> QASample:
    payload = {
        "sample_id": sample_id,
        "input": question,
        "source_ref": "record:1",
    }
    if expected is not None:
        payload["expected"] = expected
    return QASample.model_validate(payload)


def test_legacy_dataset_hash_remains_the_current_v1_hash():
    samples = [sample("q1", "Synthetic question", "Synthetic answer")]

    assert legacy_dataset_hash(source(), "baseline", samples) == ("bb167cecef15bf51dfaa235c6f2bdf83d4872fe3a036d9a40d133fbb1bc7cc52")


def test_input_snapshot_hash_excludes_reference_and_is_order_independent():
    with_reference = [sample("q2", "second", "answer-2"), sample("q1", "first", "answer-1")]
    changed_reference = [sample("q1", "first", "different"), sample("q2", "second", None)]

    assert input_snapshot_hash(with_reference) == input_snapshot_hash(changed_reference)
    assert input_snapshot_hash(with_reference) == input_snapshot_hash(list(reversed(with_reference)))


def test_input_snapshot_hash_matches_frontend_unicode_golden_vector():
    samples = [sample("q1", "中🙂")]

    assert input_snapshot_hash(samples) == "56ff69f07fb70130641a4e3998e42a15e3a1edc1d1aa76cdd7d41606a4dfb45f"


def test_v1_expected_changes_legacy_hash_but_never_the_v2_input_hash():
    without_reference = [sample("q1", "Synthetic question")]
    with_reference = [sample("q1", "Synthetic question", "Synthetic answer")]

    assert legacy_dataset_hash(source(), "baseline", without_reference) != legacy_dataset_hash(source(), "baseline", with_reference)
    assert input_snapshot_hash(without_reference) == input_snapshot_hash(with_reference)


def test_reference_revision_hash_binds_immutable_content_not_lifecycle_decision():
    revision = {
        "schema_version": "qa-reference-revision.v2",
        "reference_revision_id": "ref-rev-1",
        "sample_id": "q1",
        "input_revision_id": "input-rev-1",
        "revision": 1,
        "content_sha256": "a" * 64,
        "content_bytes": 7,
        "artifact_id": "ref-artifact-1",
        "source_sha256": "b" * 64,
    }

    assert reference_revision_hash(revision) == reference_revision_hash(dict(revision))
    assert reference_revision_hash(revision) != reference_revision_hash({**revision, "revision": 2})


def test_reference_set_hash_is_order_independent_but_binds_status_and_hash():
    items = [
        ReferenceSetItem(sample_id="q2", reference_revision_id="r2", status="approved", content_sha256="b" * 64),
        ReferenceSetItem(sample_id="q1", reference_revision_id="r1", status="approved", content_sha256="a" * 64),
    ]
    reordered = list(reversed(items))
    revoked = [items[0], items[1].model_copy(update={"status": "revoked"})]

    assert reference_set_hash(items) == reference_set_hash(reordered)
    assert reference_set_hash(items) != reference_set_hash(revoked)


def test_reference_content_input_requires_exactly_one_storage_form():
    assert ReferenceContentInput(plain_text="answer").plain_text == "answer"
    assert (
        ReferenceContentInput(
            artifact_id="ref-artifact-1",
            artifact_sha256="c" * 64,
            artifact_size_bytes=6,
        ).artifact_id
        == "ref-artifact-1"
    )

    with pytest.raises(ValueError):
        ReferenceContentInput()
    with pytest.raises(ValueError):
        ReferenceContentInput(plain_text="answer", artifact_id="artifact")


def test_reference_status_is_closed_and_strict():
    assert set(ReferenceStatus.__args__) == {"not_provided", "candidate", "approved", "rejected", "revoked"}
    with pytest.raises(ValueError):
        ReferenceSetItem(
            sample_id="q1",
            reference_revision_id="r1",
            status="provided",
            content_sha256="a" * 64,
        )

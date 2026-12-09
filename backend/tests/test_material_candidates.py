from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.evaluation.material_candidates import (
    CANDIDATE_QUALITY_RULES_VERSION,
    CandidateInputRow,
    CandidateReferenceRow,
    CandidateRevisionCreate,
    CandidateSourceBinding,
    assess_candidate,
    candidate_hash,
)

SECRET = "SENSITIVE-CANDIDATE-CONTENT"


def binding(*, locations=None):
    return CandidateSourceBinding(
        artifact_id="artifact-1",
        artifact_sha256="a" * 64,
        parser_version="material-parser-v1",
        source_locations=locations if locations is not None else [{"line": 1}],
    )


def revision_payload(kind="input", **overrides):
    payload = {
        "operation_id": uuid4(),
        "candidate_kind": kind,
        "persist_content": True,
        "authorization_basis": "user_provided",
        "purpose": "evaluation",
        "sensitivity": "internal",
        "retention_until": datetime(2030, 1, 1, tzinfo=UTC),
        "expected_previous_revision": 0,
        "source_bindings": [binding().model_dump()],
        "input_rows": [CandidateInputRow(sample_id="q1", input="question", source_ref="src-1").model_dump()] if kind == "input" else None,
        "reference_rows": [CandidateReferenceRow(sample_id="q1", expected="answer", source_ref="src-1").model_dump()] if kind == "reference" else None,
    }
    payload.update(overrides)
    return payload


def test_input_revision_dto_accepts_rows_and_defaults_slice_tag():
    candidate = CandidateRevisionCreate.model_validate(revision_payload())
    assert candidate.input_rows[0].slice_tag == "default"
    assert candidate.reference_rows is None


def test_reference_revision_requires_input_revision_binding_and_own_rows():
    with pytest.raises(ValidationError):
        CandidateRevisionCreate.model_validate(revision_payload("reference"))

    candidate = CandidateRevisionCreate.model_validate(
        revision_payload(
            "reference",
            input_revision_id="input-rev-7",
            input_revision_hash="b" * 64,
        )
    )
    assert candidate.input_revision_id == "input-rev-7"
    assert candidate.reference_rows[0].expected == "answer"
    assert candidate.input_rows is None


@pytest.mark.parametrize(
    "payload",
    [
        {"input_rows": []},
        {"input_rows": [{"sample_id": "q1", "input": SECRET + "x" * 10_001, "source_ref": "src"}]},
        {"input_rows": [{"sample_id": "bad id", "input": "question", "source_ref": "src"}]},
        {"input_rows": [{"sample_id": "q1", "input": "question", "source_ref": " "}]},
        {"source_bindings": [{**binding().model_dump(), "source_locations": []}]},
        {"input_rows": [{"sample_id": "q1", "input": "x" * 10_001, "source_ref": "src"}]},
        {"input_rows": [{"sample_id": "q1", "input": "question", "source_ref": "s" * 501}]},
        {"input_rows": [{"sample_id": "q1", "input": "question", "source_ref": "src", "slice_tag": "t" * 81}]},
        {"reference_rows": [{"sample_id": "q1", "expected": "x" * 10_001, "source_ref": "src"}]},
    ],
)
def test_revision_dto_rejects_invalid_structure_without_echoing_content(payload):
    with pytest.raises(ValidationError) as error:
        CandidateRevisionCreate.model_validate(revision_payload(**payload))
    assert SECRET not in str(error.value)


def test_revision_dto_enforces_batch_upper_bound_and_matching_collection():
    too_many = [{"sample_id": f"q{i}", "input": "question", "source_ref": "src"} for i in range(501)]
    with pytest.raises(ValidationError):
        CandidateRevisionCreate.model_validate(revision_payload(input_rows=too_many))
    with pytest.raises(ValidationError):
        CandidateRevisionCreate.model_validate(revision_payload(reference_rows=[{"sample_id": "r", "expected": "a", "source_ref": "s"}]))


def test_quality_report_blocks_duplicate_normalized_questions_and_hides_text():
    rows = [
        CandidateInputRow(sample_id="q1", input=SECRET, source_ref="source-a"),
        CandidateInputRow(sample_id="q2", input=f"  {SECRET.casefold()}  ", source_ref="source-b"),
    ]
    report = assess_candidate("input", rows, source_manifest_hash="c" * 64)
    assert report.status == "blocked"
    assert [issue.code for issue in report.issues] == ["duplicate_normalized_input"]
    assert report.issues[0].sample_id == "q2"
    assert report.issues[0].source_ref == "source-b"
    assert SECRET not in str(report.model_dump())
    assert SECRET.casefold() not in str(report.model_dump())


def test_reference_report_blocks_unbound_and_duplicate_ids_without_combining_inputs():
    rows = [
        CandidateReferenceRow(sample_id="unknown", expected=SECRET, source_ref="source-r"),
        CandidateReferenceRow(sample_id="unknown", expected="another answer", source_ref="source-r2"),
    ]
    report = assess_candidate(
        "reference",
        rows,
        source_manifest_hash="c" * 64,
        linked_input_sample_ids={"q1"},
        linked_input_revision_id="input-rev-1",
        linked_input_hash="d" * 64,
    )
    assert report.status == "blocked"
    assert [issue.code for issue in report.issues] == ["reference_sample_not_in_input", "duplicate_reference_id", "reference_sample_not_in_input"]
    assert all(issue.sample_id == "unknown" for issue in report.issues)
    assert SECRET not in str(report.model_dump())


def test_reference_assessment_hashes_bind_input_revision_id_and_hash():
    rows = [CandidateReferenceRow(sample_id="q1", expected="answer", source_ref="source-r")]
    shared = {
        "kind": "reference",
        "rows": rows,
        "source_manifest_hash": "c" * 64,
        "linked_input_sample_ids": {"q1"},
        "linked_input_revision_id": "input-rev-1",
        "linked_input_hash": "d" * 64,
    }
    baseline = assess_candidate(**shared)
    changed_revision = assess_candidate(**{**shared, "linked_input_revision_id": "input-rev-2"})
    changed_hash = assess_candidate(**{**shared, "linked_input_hash": "e" * 64})

    for changed in (changed_revision, changed_hash):
        assert changed.candidate_hash != baseline.candidate_hash
        assert changed.report_hash != baseline.report_hash

    for missing in (
        {"linked_input_revision_id": None, "linked_input_hash": None},
        {"linked_input_revision_id": "input-rev-1", "linked_input_hash": None},
        {"linked_input_revision_id": None, "linked_input_hash": "d" * 64},
        {"linked_input_revision_id": " ", "linked_input_hash": "d" * 64},
    ):
        with pytest.raises(ValueError, match="^Invalid candidate structure$"):
            assess_candidate(**{**shared, **missing})


def test_input_assessment_rejects_reference_linkage():
    rows = [CandidateInputRow(sample_id="q1", input="question", source_ref="source-q")]

    with pytest.raises(ValueError, match="^Invalid candidate structure$"):
        assess_candidate(
            "input",
            rows,
            source_manifest_hash="c" * 64,
            linked_input_revision_id="input-rev-1",
            linked_input_hash="d" * 64,
        )


def test_input_quality_can_pass_without_any_reference_rows():
    report = assess_candidate(
        "input",
        [CandidateInputRow(sample_id="q1", input="question", source_ref="src")],
        source_manifest_hash="c" * 64,
    )
    assert report.status == "pass"
    assert report.issues == []


def test_structural_errors_have_fixed_non_content_bearing_value_error():
    for rows in ([], [CandidateInputRow(sample_id="q1", input=SECRET, source_ref="src")] * 501):
        with pytest.raises(ValueError, match="^Invalid candidate structure$") as error:
            assess_candidate("input", rows, source_manifest_hash="c" * 64)
        assert SECRET not in str(error.value)


def test_candidate_hash_is_canonical_and_sensitive_to_kind_source_and_linkage():
    rows = [
        CandidateInputRow(sample_id="q1", input="question", source_ref="src"),
        CandidateInputRow(sample_id="q2", input="another", source_ref="src-2"),
    ]
    base = candidate_hash("input", rows, "a" * 64)
    assert base == candidate_hash("input", rows, "a" * 64)
    assert base != candidate_hash("input", list(reversed(rows)), "a" * 64)
    assert base != candidate_hash("reference", rows, "a" * 64, linked_input_revision_id="rev-1", linked_input_hash="b" * 64)
    reference_hash = candidate_hash("reference", rows, "a" * 64, linked_input_revision_id="rev-1", linked_input_hash="b" * 64)
    assert reference_hash != candidate_hash("reference", rows, "changed", linked_input_revision_id="rev-1", linked_input_hash="b" * 64)
    assert reference_hash != candidate_hash("reference", rows, "a" * 64, linked_input_revision_id="rev-2", linked_input_hash="b" * 64)
    assert reference_hash != candidate_hash("reference", rows, "a" * 64, linked_input_revision_id="rev-1", linked_input_hash="d" * 64)


def test_report_hash_binds_candidate_hash_rules_and_stable_issues():
    rows = [
        CandidateInputRow(sample_id="q1", input="same", source_ref="a"),
        CandidateInputRow(sample_id="q2", input="same", source_ref="b"),
    ]
    first = assess_candidate("input", rows, source_manifest_hash="c" * 64)
    second = assess_candidate("input", rows, source_manifest_hash="c" * 64)
    changed_rules = assess_candidate("input", rows, source_manifest_hash="c" * 64, rules_version="v-next")
    assert first.report_hash == second.report_hash
    assert first.candidate_hash == second.candidate_hash
    assert first.report_hash != changed_rules.report_hash
    assert first.rules_version == CANDIDATE_QUALITY_RULES_VERSION
    assert first.candidate_hash == changed_rules.candidate_hash
    assert len(first.report_hash) == 64
    assert len(first.candidate_hash) == 64

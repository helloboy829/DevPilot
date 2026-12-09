# DAT-03A Task 3 report

Date: 2026-12-10
Scope: candidate DTOs, canonical hashes, and deterministic quality assessment only.
Base: `c8e5e560efbc972335d1d1d550e606b2e5d1fc0d`

## Implemented

- Added strict, bounded input/reference row, source binding, revision-create, issue, and quality-report DTOs. Reference revisions must identify an input revision and its SHA-256; row collections must match the candidate kind and contain 1–500 rows.
- Added canonical SHA-256 candidate hashing over kind, ordered row payloads, source-manifest hash, and reference linkage fields; report hashing binds candidate hash, rules version, status, and ordered content-free issues.
- Added pure, separate input/reference assessment using `devpilot.datasets.normalized_question`. Duplicate normalized inputs, duplicate IDs, and references outside the supplied bound input ID set produce blocked issue codes containing only IDs/source locators, not row text. Reference assessment requires both `linked_input_revision_id` and `linked_input_hash`; both feed the candidate digest and therefore bind the report digest, while the supplied input sample-ID set remains an additional membership check.
- Left `material_parser.py` unchanged. No persistence, repository, store, route, provider, or frontend changes were made.

## Verification

- RED: `uv run --no-sync pytest tests/test_material_candidates.py -q` failed at collection because `app.evaluation.material_candidates` did not yet exist.
- GREEN/focused regression: `uv run --no-sync pytest tests/test_material_candidates.py tests/test_material_parser.py -q` — 30 passed.
- `uv run --no-sync ruff check app/evaluation/material_candidates.py tests/test_material_candidates.py` — passed.
- `uv run --no-sync ruff format --check app/evaluation/material_candidates.py tests/test_material_candidates.py` — passed.

The full backend suite was intentionally not run. No push, deployment, live model/provider call, Docker operation, or secret/config access was performed.

## Round 1 review fix

- Added an assessment-level regression proving that changing either linked input revision ID or linked input hash changes both `candidate_hash` and `report_hash`; reference assessment also rejects absent or partial linkage with the fixed structural error.
- Updated `assess_candidate` contract and implementation to pass both required reference linkage values into `candidate_hash`; sample-ID membership validation remains independent.
- RED: before the fix, the new assessment regression failed because `assess_candidate` did not accept the linkage keyword arguments.
- GREEN/focused regression: `uv run --no-sync pytest tests/test_material_candidates.py tests/test_material_parser.py -q` — 31 passed. Ruff check, Ruff format check, and `git diff --check` passed.

## Round 2 review fix

- Added a regression asserting input assessment rejects supplied `linked_input_revision_id` and `linked_input_hash` with the fixed `Invalid candidate structure` error. No production code change was needed.
- RED: a temporary mutation disabling both input-linkage guards made the new test fail with `DID NOT RAISE`; source was restored byte-for-byte before GREEN verification.
- GREEN/focused candidate/parser: `uv run --no-sync pytest tests/test_material_candidates.py tests/test_material_parser.py -q` — 32 passed. Ruff check, Ruff format check, and `git diff --check` passed.

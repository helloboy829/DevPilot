# DAT-03A Task 4 implementation report

**Date:** 2026-12-10
**Worktree:** `C:\Users\hasee\.codex\worktrees\dat03-design\DevPilot`
**Starting HEAD:** `6e1f77c45bfd37dd38563bfc2a291472241cf7a0`

## Implementation

- Added `MaterialCandidateRepository` for owner-scoped candidate creation, metadata/list reads, and separate create/content-open operation receipts.
- Candidate creation follows the short database read, out-of-transaction reference decrypt/quality calculation/encrypted artifact write, then short transactional revalidation/CAS and persistence flow. It preserves the immutable artifact if a write result is uncertain, does not auto-retry, and leaves reconciliation to the original operation receipt.
- Validated source artifact mappings, uploaded/parsed state, source hash/parser version, retention bounds, and reference input revision identity/hash. Quality reports are computed from validated candidate rows in the repository; caller-supplied reports are rejected. Component count is not changed.
- Persisted `material_quality_reports.candidate_content_sha256` from the encrypted artifact write receipt SHA-256, satisfying the corrected Task 1 schema FK. The logical quality candidate hash remains an input to `assess_candidate`'s report digest; the repository regression test independently recomputes and checks that report digest while confirming the logical candidate hash differs from the canonical artifact content hash.
- Quality report JSON and metadata summaries persist/return only issue `code` and safe `sample_id`; free-form `source_ref` remains bound by the report digest and inside the encrypted candidate artifact, but is never copied into plaintext report JSON. A sentinel-body regression verifies this DB/metadata redaction and the unchanged full report hash commitment.
- Added repository tests for encrypted persistence, source validation, owner isolation, reference linkage, independent append-only revisions, retention, stale revisions, immutable reports, metadata/receipt redaction, one-shot receipts, unchanged component count, and uncertain artifact-write preservation.

## Verification

- **TDD RED:** The new report-binding assertion first failed with SQLAlchemy `CompileError: Unconsumed column names: candidate_sha256` against the corrected schema field. After changing persistence to `candidate_content_sha256`, the focused regression passed.
- `uv run --no-sync pytest tests/test_material_candidate_repository.py tests/test_material_intake.py tests/test_material_repository.py tests/test_material_candidates_migrations.py -q --tb=short` — **42 passed, 1 skipped**. The skipped test is PostgreSQL migration parity because `TEST_POSTGRES_URI` is not configured.
- `uv run --no-sync ruff check app/evaluation/material_candidate_repository.py app/evaluation/material_candidates.py tests/test_material_candidate_repository.py` — passed.
- `uv run --no-sync ruff format --check app/evaluation/material_candidate_repository.py app/evaluation/material_candidates.py tests/test_material_candidate_repository.py` — passed.
- `git diff --check` — passed.

No full suite, Docker, push, or subagents were used. `.pytest-tmp/` was retained and not included in the Task 4 commit.

## Controller security review follow-up

- TDD RED: the sentinel regression initially failed because `issue_codes` contained the `source_ref` string. Added a safe `CandidateIssueSummary` DTO and projected report issue persistence to `code`/`sample_id`; the full report digest still binds the original quality issues, including the encrypted-only source reference.
- Focused repository/intake/migration tests after the correction: **42 passed, 1 skipped**.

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

## Review-driven corrections and final Task 4 verification (2026-12-10)

- Added `eval_0033_material_candidate_operation_registry`: one primary-key namespace for candidate-create and content-open UUIDs. The migration checks for historical cross-kind collisions before backfill, backfills both receipt tables, then installs SQLite/PostgreSQL AFTER INSERT triggers. Registry uniqueness is the database race fence; `_operation_available` remains an early conflict response only. The trigger insertion and underlying candidate/receipt write share the same DB transaction.
- Purpose is now limited to 500 characters at the create DTO boundary, matching SQL storage; repository persists the accepted value verbatim (no slicing). Tests cover over-limit reject and exact persisted purpose.
- Quality issue summaries persist/expose only stable issue code and sample ID; free-form `source_ref` remains inside the encrypted candidate artifact and full report digest commitment, never plaintext `issue_codes`. Sentinel text regression passed.
- Repository writes `candidate_content_sha256` from encrypted artifact receipt, while Task 3 logical candidate hash remains inside deterministic `report_sha256` computation.
- Updated migration current-head assertions to `eval_0033`; preserved explicit historical downgrade targets and updated synthetic recovery expectations.

Final focused evidence after these corrections:
- `tests/test_material_candidate_repository.py`, `test_material_candidates_migrations.py`, `test_material_intake.py`, `test_material_repository.py`, `test_material_intake_migrations.py`, `test_candidate_upgrade_recovery.py`: **55 passed, 2 skipped** in 107.99s. Skips are optional PostgreSQL runs (`TEST_POSTGRES_URI` absent).
- Nine affected current-head consumer suites (`dispatch_journal`, `evaluation_datasets`, `evaluation_plans`, `evaluation_registry`, `performance_run_ledger_migrations`, `qa_independent_archives_migrations`, `qa_report_archives`, `qa_retests`, `request_version_repository`): **214 passed, 2 skipped**.
- Five migration downgrade/upgrade snapshot cases initially failed because snapshots incorrectly included newer DAT-03 tables when downgrading before their introduction. Excluded those post-target tables from legacy-row snapshots; reran the exact five cases: **5 passed**.
- A broader Windows candidate-head batch had **214 passed / 2 skipped / 25 failed** before the snapshot test adjustment. The five migration snapshot failures above are now individually green; QA response-artifact/evidence tests in the batch fail on Windows because durable POSIX directory `fsync` is unsupported. This is not claimed as a complete passing suite and Linux acceptance remains open.
- Ruff check passed across all changed Python files, Ruff format check: **24 files already formatted**, and `git diff --check` passed. PostgreSQL trigger/backfill behavior remains unexecuted locally because no dedicated `TEST_POSTGRES_URI` is configured.

Task 4 remains an implementation candidate only: no push, Actions, merge, deployment, or user acceptance.

Task 1 schema correction (quality hash domains) complete in `6e1f77c`; review approved. Task 4 final implementation now includes `eval_0033` operation registry and all review fixes. Focused run: 55 passed/2 skipped; targeted current-head subset: 214 passed/2 skipped; five legacy downgrade preservation cases: 5 passed after excluding post-target DAT03 tables. Ruff/format/diff pass. PostgreSQL skip. Windows broader batch remains 25 failures due POSIX fsync and stale historical-row snapshot expectations; those five migration cases were fixed/retested, full Linux gate is outstanding. No push yet.

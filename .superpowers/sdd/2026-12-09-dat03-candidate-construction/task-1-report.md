# DAT-03A Task 1 report

**Scope:** Additive candidate migration and SQLAlchemy Core metadata only, in the assigned linked worktree, based on `64785262dde16b28e89f8b17097ebca91718a4e8`. No push, provider/model call, formal dataset/reference/approval write, Docker/service operation, or private configuration change was performed.

## Implementation

- Added `eval_0032` after `eval_0031`, creating only `material_candidate_revisions`, `material_quality_reports`, and `material_candidate_content_receipts`; downgrade drops only those tables and their indexes.
- Added matching SQLAlchemy Core metadata. Candidate rows retain encrypted-artifact metadata, content/source-manifest hashes, a versioned source-locator manifest slot, authorization/purpose/sensitivity/retention and actor/time. There is no candidate-body/plaintext column. The unique create operation ID is recorded on the candidate; the one-shot content receipt contains only operation/candidate/owner/hash/actor/time metadata.
- Added explicit hash/status/kind/revision checks, per-component/kind revision and operation uniqueness, component/batch and artifact/batch foreign keys, same-batch/component input-revision linkage for references, immutable report binding, and owner-bound content-receipt FK.
- Updated only tests whose expected revision denotes the then-current head, and extended the synthetic migration-recovery ledger for the new revision. Historical downgrade targets remain `eval_0031` where intended. The actual helper `backend/tests/_migration_snapshot.py` was used unchanged.

## Verification

- **TDD red:** The new SQLite regression reached head and failed because all three candidate tables were absent. This was the expected missing-feature failure before the migration/metadata implementation.
- **Focused green:** `uv run --no-sync pytest tests/test_material_candidates_migrations.py tests/test_candidate_upgrade_recovery.py tests/test_material_intake_migrations.py -q --tb=short` — **10 passed, 2 skipped**. This covers additive schema/legacy row preservation, SQLAlchemy metadata parity, checks/unique/FKs, downgrade to `eval_0031` dropping only the three candidate tables, re-upgrade, and synthetic recovery.
- PostgreSQL parity test is present and explicitly skips without `TEST_POSTGRES_URI`; it was **not run** because that variable was unset. No Docker attempt or host service change was made.
- Targeted `ruff check` and `ruff format --check` passed for the three Task 1 production/test files. `git diff --check` passed (Git emitted only expected CRLF-to-LF normalization warnings for modified Windows checkout files).
- Baseline domain unittest runs before implementation: evaluation **77 run, OK (2 skipped)**; toolkit **58 run, OK**.
- The pre-implementation full backend pytest attempt completed with **9,771 passed, 138 skipped, 11 deselected, 47 failed, 4,041 errors, 7 subtests passed**. The errors included Windows `PermissionError [WinError 5]` while pytest tried to create its default temp root under `C:\Users\hasee\AppData\Local\Temp\pytest-of-hasee`. Per instruction, no further baseline/full-suite run was made. These full-suite numbers are not evidence of Task 1 acceptance.

## Changed paths

- `backend/app/evaluation/tables.py`
- `backend/app/evaluation/migrations/versions/eval_0032_material_candidates.py`
- `backend/tests/test_material_candidates_migrations.py`
- `backend/tests/test_candidate_upgrade_recovery.py`
- Current-head assertion updates: `backend/tests/test_approval_requests_migrations.py`, `test_dispatch_journal.py`, `test_evaluation_datasets.py`, `test_evaluation_plans.py`, `test_evaluation_registry.py`, `test_external_qa_quarantine_migrations.py`, `test_formal_approval_migrations.py`, `test_material_intake_migrations.py`, `test_performance_run_ledger_migrations.py`, `test_qa_assessments_migrations.py`, `test_qa_evidence.py`, `test_qa_execution.py`, `test_qa_independent_archives_migrations.py`, `test_qa_report_archives.py`, `test_qa_retests.py`, `test_request_version_repository.py`, and `test_review_tasks_migrations.py`.

## Remaining boundaries / concerns

The source manifest is represented as versioned JSON plus a digest; safe-locator shape/content sanitization belongs to the later application/repository task, not this schema-only slice. No formal dataset promotion, approval, or provider behavior is implemented. PostgreSQL parity and the full backend suite remain unverified in this environment. Push, CI, merge, deployment, and user acceptance are not claimed.

# DAT-03A Task 1 hash schema correction report

**Date:** 2026-12-10
**Worktree:** `C:\Users\hasee\.codex\worktrees\dat03-design\DevPilot`
**Parent:** `1da5309599c9ab174431b1dd221aeea4cfd96c7c`

## Correction

- Renamed `material_quality_reports.candidate_sha256` to `candidate_content_sha256` in SQLAlchemy metadata and the unpublished `eval_0032` migration. The value is the full canonical encrypted-payload digest and references `material_candidate_revisions.content_sha256`; the check is now `ck_material_quality_candidate_content_hash`.
- Retained the existing composite FK binding revision/hash/kind/reference-input provenance. During test-first verification, SQLite accepted an input report with the wrong hash because the old composite FK also included nullable `linked_input_sha256`; under SQLite/PostgreSQL MATCH SIMPLE behavior, a NULL component disables that composite FK. To make the brief's required mismatch rejection true for input reports too, added a mandatory composite FK `(candidate_revision_id, candidate_content_sha256)` to candidate `(id, content_sha256)`, backed by an explicit unique target. The original composite FK and all owner/component/reference/artifact-ID/report guards are retained.
- Updated Task 1 and Task 3 plan wording to distinguish full encrypted payload `content_sha256` from logical `candidate_hash`, which remains part of the repository-computed `report_sha256` contract.

## TDD and verification

- **RED:** Before schema changes, the new test failed compiling the new `candidate_content_sha256` report field (`Unconsumed column names`). After renaming the field but before adding the mandatory FK, the input-hash mismatch assertion still failed because nullable `linked_input_sha256` caused the wider composite FK to be bypassed. Both were expected failures that informed the bounded schema fix.
- **GREEN:** `uv run --no-sync pytest tests/test_material_candidates_migrations.py tests/test_candidate_upgrade_recovery.py tests/test_material_intake_migrations.py -q --tb=short` — **16 passed, 2 skipped**. The new regression inserts a report with the correct payload digest, then proves a distinct logical candidate hash is rejected by the DB FK. Migration metadata parity, owner/reference/report guards, additive behavior, downgrade/re-upgrade, and recovery coverage passed.
- `ruff check` passed for the three Task 1 Python files. `ruff format --check` and `git diff --check` are the final gates for this commit. PostgreSQL parity skipped because `TEST_POSTGRES_URI` is unset; no PostgreSQL run is claimed.
- No full suite, push, Docker/service, or secret/config operation was performed.

## Changed paths

- `backend/app/evaluation/tables.py`
- `backend/app/evaluation/migrations/versions/eval_0032_material_candidates.py`
- `backend/tests/test_material_candidates_migrations.py`
- `docs/superpowers/plans/2026-12-09-dat03-candidate-construction.md`
- This correction report.

All pre-existing uncommitted Task 4 files and artifacts were preserved and not edited. **Integration follow-up:** the uncommitted `material_candidate_repository.py` currently writes the old `candidate_sha256` key from logical `quality.candidate_hash`, and its uncommitted test reads that old column. Those Task 4 paths must later write/read `candidate_content_sha256` from candidate metadata's full-payload `content_sha256`, while continuing to fold the logical `candidate_hash` into `report_sha256`. They are intentionally untouched in this Task 1-only correction.

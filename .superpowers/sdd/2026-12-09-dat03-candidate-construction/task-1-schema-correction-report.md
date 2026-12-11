# DAT-03A Task 1 schema correction report

**Date:** 2026-12-10
**Worktree:** `C:\Users\hasee\.codex\worktrees\dat03-design\DevPilot`
**Parent:** `27ea6ddf1a729aed3d9220e29019da1aa2ac0a61`

## Correction

Task 4 confirmed that `material_candidate_revisions.artifact_id` is the generated encrypted-store ID (`cand_` plus 32 lowercase hexadecimal characters), not the uploaded source artifact ID. Removed only the candidate-to-`evaluation_material_artifacts` FK from `eval_0032` and SQLAlchemy metadata. Candidate source artifact bindings remain in the authenticated encrypted locator manifest and are validated by repository/API logic against same-batch/component uploaded sources.

Added a portable SQL check requiring the exact generated ID form using `length`, `substr`, `lower`, and nested standard `replace` calls (no dialect-specific regex/GLOB operators). Batch-owner, batch-component, reference-input-revision, report binding, and report immutability guards remain in place. Updated the implementation plan to make the ID/FK boundary explicit for Task 1 and Task 4 repository behavior.

## TDD and verification

- **RED:** Added tests first. The generated `cand_0123456789abcdef0123456789abcdef` candidate ID, without any uploaded-source row for that ID, failed insertion on the old FK. The malformed source-style `artifact-a` ID was accepted by the old schema (expected constraint-missing failure).
- **GREEN:** `uv run --no-sync pytest tests/test_material_candidates_migrations.py tests/test_candidate_upgrade_recovery.py tests/test_material_intake_migrations.py -q --tb=short` — **15 passed, 2 skipped**. The SQLite metadata-parity check passed; the new ID-form tests pass; existing owner mismatch, report UPDATE/DELETE, manifest-column absence, legacy-preservation, downgrade cleanup, and re-upgrade coverage passed. PostgreSQL parity was skipped because `TEST_POSTGRES_URI` is unset.
- `ruff check` passed for `tables.py`, the `eval_0032` migration, and the candidate migration tests. `ruff format --check` passed for the three Python files. `git diff --check` passed.
- No full suite, Docker/service, or push was run.

## Changed paths

- `backend/app/evaluation/tables.py`
- `backend/app/evaluation/migrations/versions/eval_0032_material_candidates.py`
- `backend/tests/test_material_candidates_migrations.py`
- `docs/superpowers/plans/2026-12-09-dat03-candidate-construction.md`
- This correction report.

No controller, router, repository, candidate store, frontend, or unrelated files were touched. Source ID-to-component validation remains application/repository responsibility as specified; it is not represented by the removed candidate artifact FK.

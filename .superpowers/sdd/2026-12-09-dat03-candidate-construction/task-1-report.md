# DAT-03A Task 1 report

**Worktree:** `C:\Users\hasee\.codex\worktrees\dat03-design\DevPilot`
**Base:** `64785262dde16b28e89f8b17097ebca91718a4e8`
**Round 1 commit:** `464c5b62007af78e6302ff6431255a0f11796dab`
**Review-fix commit subject:** `fix(dat03): enforce candidate schema boundaries`

## Round 1 review fixes

Applied the three blocking rulings from `task-1-review.md` and the ledger in `progress.md`:

1. **Batch owner is database-bound.** Added a unique `(evaluation_material_batches.id, owner_id)` index, then a candidate composite FK `(batch_id, owner_id)` to that target. A regression inserts a candidate with the wrong owner and expects the database FK to reject it. The additive index is checked on upgrade and removed on downgrade; the synthetic recovery test accounts for this one new legacy-table index.
2. **Quality reports are append-only.** Added SQLite BEFORE UPDATE/DELETE triggers and PostgreSQL BEFORE UPDATE/DELETE triggers backed by a rejecting PL/pgSQL function. Regression tests attempt both UPDATE and DELETE and require rejection. Downgrade explicitly removes SQLite triggers or PostgreSQL triggers/function; tests check guard cleanup and that re-upgrade restores the guards.
3. **No plaintext-capable manifest JSON remains.** Removed `source_manifest` from candidate metadata. The DB retains only `source_manifest_version` and `source_manifest_sha256`; the full versioned locator manifest belongs inside the authenticated encrypted candidate payload. A regression verifies the JSON column is absent and the version/hash fields remain.

The migration remains additive. It creates the three candidate tables and the composite unique owner index; downgrade drops the triggers/function, candidate tables/indexes, and that added index. No existing columns or rows are rewritten. The existing migration snapshot helper remains unchanged. No controller/router, candidate application service, repository, crypto/store, frontend, or unrelated files were touched in this fix round.

## Verification

- **TDD red:** Before implementation, the three new regressions failed as expected: mismatched batch owner was accepted, `source_manifest` was present, and quality-report UPDATE was accepted. The initial immutable test stops on the UPDATE assertion; after the fix, both UPDATE and DELETE rejection assertions execute and pass.
- **Focused green:** `uv run --no-sync pytest tests/test_material_candidates_migrations.py tests/test_candidate_upgrade_recovery.py tests/test_material_intake_migrations.py -q --tb=short` — **13 passed, 2 skipped**. Covers SQLite migration/metadata parity, additive batch-owner index, owner FK rejection, absent manifest JSON, report UPDATE/DELETE rejection, downgrade cleanup and re-upgrade, and migration recovery.
- A dedicated PostgreSQL test exercises metadata parity, owner-scoped candidate insertion, report UPDATE/DELETE rejection, and trigger/function cleanup/recreation. It was **skipped**, not run, because `TEST_POSTGRES_URI` is unset; no PostgreSQL or Docker service was started.
- `ruff check` and `ruff format --check` passed for the four touched backend source/test files. `git diff --check` passed; Git emitted only CRLF-to-LF normalization warnings for modified Windows checkout files.
- Per the prior instruction, no full suite was run in this fix round. The earlier pre-implementation full backend attempt recorded 9,771 passed, 138 skipped, 11 deselected, 47 failed, 4,041 errors, and 7 subtests passed, including Windows `PermissionError [WinError 5]` creating pytest's default temp root. Those results are not Task 1 acceptance evidence.

## Fix-round changed paths

- `backend/app/evaluation/tables.py`
- `backend/app/evaluation/migrations/versions/eval_0032_material_candidates.py`
- `backend/tests/test_material_candidates_migrations.py`
- `backend/tests/test_candidate_upgrade_recovery.py`
- This report.

The changes are limited to Task 1 schema/migration/recovery verification. No push, provider/model call, formal dataset/reference/approval write, deployment, or host service operation was performed. PostgreSQL parity, CI, merge, deployment, and user acceptance remain unverified.

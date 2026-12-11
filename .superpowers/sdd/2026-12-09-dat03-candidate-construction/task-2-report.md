# DAT-03A Task 2 report

Date: 2026-12-09
Worktree: `C:\Users\hasee\.codex\worktrees\dat03-design\DevPilot`
Baseline: `3f348e9d6e367e385186ec9dcf8735799e68ab4b` plus the controller-owned, uncommitted Task 1 plan-file edit.

## Scope delivered

- Added `backend/app/evaluation/material_candidate_store.py`: bounded canonical JSON payload validation; AES-256-GCM encryption; AAD binds artifact ID, owner, batch, component, candidate kind, and revision; immutable/idempotent publication; integrity receipt; bounded reads; symlink rejection; sanitized storage errors.
- Added focused store and configuration tests. Test keys are synthetic and injected by tests only.
- Wired startup to `app.state.evaluation_material_candidate_store`. Missing configuration returns an unavailable (`None`) store; invalid configuration also fails closed. There is no plaintext fallback.
- Updated `docs/DevPilot_部署与运维设计.md` with variable names, synthetic key generation guidance, secret handling, backup pairing, and the current single-key rotation limitation. No secret values were read or written.
- The full versioned source-locator manifest remains in the authenticated encrypted payload; Task 1's DB representation remains version/digest only.
- No API, repository, route, provider, UI, or formal dataset writes were added.

## Focused verification

From `backend/`:

- `uv run pytest tests/test_material_candidate_store.py tests/test_material_candidate_store_config.py -q --tb=short --basetemp='C:\Users\hasee\.codex\worktrees\dat03-design\DevPilot\.tmp\task2-pytest'` — **28 passed**.
- `uv run ruff check app/evaluation/material_candidate_store.py app/gateway/deps.py tests/test_material_candidate_store.py tests/test_material_candidate_store_config.py` — **passed**.
- `uv run ruff format --check app/evaluation/material_candidate_store.py app/gateway/deps.py tests/test_material_candidate_store.py tests/test_material_candidate_store_config.py` — **passed; 4 files already formatted**.

From the worktree root:

- `git diff --check` — **passed** after removing an extra blank line at EOF in the authorized deployment document.

The first focused pytest invocation could not create its basetemp because its parent directory did not exist; after creating the worktree-local temp root, the complete focused run passed. The full suite was intentionally not run per request and known Windows temp-root limitations.

## Stray file and preserved edit

Inspected the exact untracked root path `tests/test_material_candidate_store.py`: it was a zero-byte duplicate, while the intended `backend/tests/test_material_candidate_store.py` contained the tests. Removed only the exact root stray. The controller-owned `docs/superpowers/plans/2026-12-09-dat03-candidate-construction.md` edit was left untouched and is not to be staged.

## Commit

Requested commit message: `feat(dat03): encrypt candidate artifacts at rest`

The exact commit SHA is included in the completion summary.

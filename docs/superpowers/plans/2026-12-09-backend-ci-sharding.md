# Backend CI Sharding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep the complete backend offline test contract while splitting the pytest workload into deterministic parallel CI shards that fit the existing 20-minute per-job ceiling.

**Architecture:** Add a small pytest plugin that assigns every collected non-live test file path to exactly one shard using a stable SHA-256 mapping, keeping randomized parametrized node IDs together. Run the two DevPilot unittest suites once in a dedicated job, run four pytest shards with the same Python 3.12, PostgreSQL/Redis services, locked dependencies and environment as today, and keep a `backend-unit-tests` aggregate job as the single full-suite gate.

**Tech Stack:** Python 3.12, pytest, GitHub Actions YAML, uv frozen lock.

**Spec:** `.github/workflows/backend-unit-tests.yml`, `backend/Makefile` (`test` and `test-devpilot`), and root `AGENTS.md` full-backend offline test requirement.

## Global Constraints

- Run the full offline backend suite; no new skip, deselection, assertion weakening, or timeout increase.
- Preserve Python 3.12, `uv sync --frozen --group dev --extra postgres`, PostgreSQL 17 and Redis 7 test services, and `DEDUPE_TEST_POSTGRES_URL` mapping.
- Preserve the `not live` pytest marker selection and all existing test files, including `tests/blocking_io` in the full suite.
- Keep `backend-unit-tests` as the aggregate check name; it succeeds only when the domain unittest job and every pytest shard succeed.

---

### Task 1: Stable shard assignment unit

**Files:**
- Create: `backend/pytest_ci_shard.py`
- Test: `backend/tests/test_ci_pytest_shard.py`

**Interfaces:**
- `shard_for_nodeid(nodeid: str, shard_count: int) -> int` returns the stable shard index in `[0, shard_count)`.
- Pytest options `--ci-shard-index` and `--ci-shard-count` must be supplied together; invalid bounds fail as pytest usage errors.

- [x] Write tests for deterministic file-path assignment, randomized parameter node IDs sharing a shard, invalid shard count/index, complete disjoint partitioning of generated node IDs, and the actual collection hook retaining only the selected shard.
- [x] Run the focused tests before implementation; they failed on unstable whole-node-ID hashing / missing implementation as expected.
- [x] Implement SHA-256 file-path assignment and `pytest_collection_modifyitems` with `pytest_deselected` notification.
- [x] Re-run focused tests (6 passed), then collect the full non-live suite for each shard; verified 13,998 selected items across 647 stable test files, complete file coverage, no overlap, and four shard counts 4,037 / 3,398 / 3,300 / 3,263. Randomized parametrized node IDs are intentionally not used as identity.

### Task 2: Split the full backend workflow without changing its test denominator

**Files:**
- Modify: `.github/workflows/backend-unit-tests.yml`

- [x] Add a Linux domain-unittest job running the existing `make test-devpilot` target under Python 3.12 and the frozen dev/PostgreSQL dependency set.
- [x] Replace the single full-suite execution with a four-entry matrix job using PostgreSQL 17, Redis 7, `DEDUPE_TEST_POSTGRES_URL`, `PYTHONPATH=.`, the same `not live` marker expression, and the pytest shard plugin.
- [x] Give each shard a unique JUnit XML path and preserve failure-name annotations per shard.
- [x] Turn `backend-unit-tests` into an always-evaluated aggregate that fails if the domain job or any matrix shard did not succeed.
- [x] Parse workflow YAML and inspect the diff; verified Python 3.12, Postgres/Redis, DSN mapping, all tests, marker, same 20-minute ceiling, and aggregate status gate are retained.

### Task 3: Verify and deliver

**Files:**
- No additional source files.

- [x] Run the plugin unit tests: red confirmed missing/stale node-ID behavior; green is 6 passed.
- [x] Run the full non-live collection as baseline and through all four shard selections; exact stable-file union and non-overlap verified for 13,998 items.
- [x] Run the two `make test-devpilot` unittest commands directly because GNU make is unavailable in PowerShell (77 tests / 2 platform skips and 58 tests passed), full backend Ruff check/format, workflow validation, and `git diff --check`.
- [x] Commit the CI fix separately from the ledger-browser feature (`dc89055cbf47f580fc2d180fbde2994da0b36671`), push the existing PR branch, and inspect GitHub Actions: run `48285624572` attempt 2 succeeded on this exact SHA (16/16 checks).
- [ ] Do not merge while any exact-SHA required check is pending, cancelled or failed; report deployment and acceptance as untouched.

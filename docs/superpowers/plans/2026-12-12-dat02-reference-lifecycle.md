# DAT-02 Reference Lifecycle and Dual-Snapshot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an additive, versioned reference lifecycle and dual input/reference snapshot binding while preserving every legacy v1 dataset/plan/run hash and historical result.

**Architecture:** Keep v1 dataset storage and canonical hashing readable through an explicit compatibility adapter. Add immutable v2 input/reference revision and reference-set records with append-only decisions; bind approved reference sets to new plan definitions without mutating old plans. Enforce the same binding at every consumer (plan, performance, execution, evidence, result, registry, export) and expose reference metadata/body only through separate owner-scoped and audited authorization paths.

**Tech Stack:** Python 3.12, FastAPI, Pydantic, SQLAlchemy Core, Alembic, SQLite/PostgreSQL, pytest, frontend TypeScript/Next.js/Rstest/Playwright.

**Spec:** `docs/superpowers/specs/2026-12-12-dat02-reference-lifecycle-design.md`

## Global Constraints

- Preserve legacy v1 dataset/plan/run hashes byte-for-byte; never rewrite or auto-approve historical `expected`.
- New v2 input hashes exclude reference text, status, revision, and reference hash.
- Reference revisions and decisions are immutable/append-only; edits create new revisions.
- Revocation retains historical bindings but blocks new plans, runs, evaluation, and ordinary reference-body display.
- Missing/candidate/rejected/revoked references never shrink the frozen denominator.
- No reference text enters a component request; blind-review DTOs do not expose reference body/status before the reveal gate.
- Unknown writes reconcile by the original ID only; no automatic resend, replacement ID, or replay.
- App/Harness dependency direction and owner/project isolation remain unchanged.
- No real model/target calls, deployment, production key generation, or schema change outside the DAT-02 worktree.
- Every task ends with focused tests, `git diff --check`, and a small commit; full gates are recorded separately from focused gates.

---

## File Map and Ownership

### Contract and migration files

- Modify: `docs/DevPilot_数据集与指标规范.md` and `docs/DevPilot_评测数据构建工作流.md` only after implementation evidence exists; the approved spec remains the semantic owner.
- Create: `backend/app/evaluation/migrations/versions/eval_0034_dat02_reference_lifecycle.py` for additive schema and reversible downgrade; the migration head must remain `eval_0034` after this feature.
- Modify: `backend/app/evaluation/tables.py` for new tables/constraints/indexes; add `evaluation_input_revision_samples`; retain legacy `evaluation_references` and `evaluation_samples` unchanged for v1.
- Test: `backend/tests/test_dat02_reference_migrations.py`, `backend/tests/test_candidate_upgrade_recovery.py` extensions, and PostgreSQL parity fixtures.

### Canonical models and persistence

- Modify: `backend/app/evaluation/datasets.py` for v1/v2 hash adapters and input/reference DTOs.
- Create: `backend/app/evaluation/references.py` for lifecycle DTOs, canonical documents, status transitions, and authorization projections.
- Create: `backend/app/evaluation/reference_repository.py` for owner/project-scoped revision, decision, set, and reveal operations.
- Modify: `backend/app/evaluation/repository.py` only to route v1/v2 dataset reads without changing legacy behavior; v2 freeze materializes and verifies immutable input-revision sample rows.
- Test: `backend/tests/test_dat02_reference_models.py`, `backend/tests/test_dat02_reference_repository.py`, `backend/tests/test_evaluation_datasets.py`.

### API, plan, and consumer gates

- Create: `backend/app/gateway/routers/evaluation_references.py` for reference revision/set/decision routes.
- Modify: `backend/app/gateway/routers/evaluation_projects.py` for plan payload validation.
- Modify: `backend/app/evaluation/plans.py` and `backend/app/evaluation/plan_repository.py` for optional v2 input/reference bindings.
- Modify: `backend/app/evaluation/performance_scenario_repository.py`, `performance_run_repository.py`, `execution.py`, `qa_evidence.py`, `qa_results.py`, `registry_repository.py`, and `authorized_exports.py` to validate the correct snapshot version and reference authorization.
- Test: existing domain/router suites plus new DAT-02 API/consumer regressions.

### Frontend and browser authorization

- Modify: `frontend/src/core/evaluation/plan-types.ts`, `plan-form.ts`, and API wrappers for v2 plan/reference metadata.
- Modify: `frontend/src/components/workspace/evaluation-plan-panel.tsx` and `evaluation-results-workspace.tsx` to render status without leaking unauthorized reference text.
- Create/modify: reference review metadata/reveal UI components only where the current workspace has an explicit authorization boundary.
- Test: frontend unit/API tests and browser regressions for stale revisions, revocation, status display, no body leakage, and no resend.

---

## Task 1: Freeze Canonical v1/v2 Hash Contracts

**Files:**
- Modify: `backend/app/evaluation/datasets.py`
- Create: `backend/app/evaluation/references.py`
- Test: `backend/tests/test_dat02_reference_models.py`, `backend/tests/test_evaluation_datasets.py`

**Interfaces:**
- Produce `legacy_dataset_hash(source: dict, purpose: str, samples: list[QASample]) -> str` that is byte-compatible with current `dataset_hash`.
- Produce `input_snapshot_hash(samples: Iterable[InputSnapshotSample]) -> str` that excludes all reference fields.
- Produce `reference_revision_hash(document: ReferenceRevisionDocument) -> str` over immutable content metadata (never mutable status/decisions), and `reference_set_hash(items: Iterable[ReferenceSetItem]) -> str` from canonical JSON.
- Produce `ReferenceStatus = Literal["not_provided", "candidate", "approved", "rejected", "revoked"]` for projections; `revoked` is derived from an append-only decision and is not a mutable body state.
- Produce `ReferenceContentInput` with exactly one of `plain_text: str` or `artifact_id: str` plus `artifact_sha256: str` and `artifact_size_bytes: int`; reject both/none and enforce the existing bounded content limits.

- [x] **Step 1: Add failing hash compatibility tests.**

  Add tests that import the current fixture and assert the existing fixed v1 digest remains `bb167cecef15bf51dfaa235c6f2bdf83d4872fe3a036d9a40d133fbb1bc7cc52`. Add a test where changing only `expected` changes the legacy hash but leaves `input_snapshot_hash` unchanged.

- [ ] **Step 2: Run the focused tests and verify the new v2 assertions fail.**

  The implementation/test commit `9aa4562` contains the canonical adapter and its tests together. The current rerun below verifies behavior, but no contemporaneous failing-test output proving the planned RED phase was found in the retained worktree history; keep this TDD evidence gap explicit rather than retroactively claiming it.

- [x] **Step 3: Implement canonical adapters and strict DTOs.**

  Keep `dataset_hash` as the v1 public compatibility function, implement the new v2 functions beside it, reject unknown fields, require lowercase 64-hex hashes, and canonicalize status/revision/item ordering by sample ID. Never include reference body or status in `input_snapshot_hash`.

- [x] **Step 4: Run focused tests and inspect canonical documents.**

  Re-run the command above and add assertions that equivalent item order produces the same v2 hash, while changing a reference revision/hash changes only `reference_set_hash`. Current Windows reruns on 2026-12-13: **8 passed** across DAT-02 hash/model tests and **8 passed** for the model suite after adding a shared backend/frontend Unicode golden vector. Coverage includes the fixed v1 digest, `expected` changing only the legacy hash, and matching ASCII-escaped Unicode input-snapshot digest across Python/TypeScript.

- [x] **Step 5: Commit.**

  ```powershell
  git add backend/app/evaluation/datasets.py backend/app/evaluation/references.py backend/tests/test_dat02_reference_models.py backend/tests/test_evaluation_datasets.py
  git commit -m "feat(dat02): add v1 and v2 snapshot hash contracts"
  ```

## Task 2: Add Additive Schema and Migration Recovery

**Files:**
- Modify: `backend/app/evaluation/tables.py`
- Modify: `backend/app/evaluation/repository.py` for transactional v2 input snapshot creation while preserving the existing v1 freeze path.
- Modify: `backend/app/evaluation/migrations/versions/eval_0034_dat02_reference_lifecycle.py`
- Modify: `backend/tests/test_dat02_reference_migrations.py`
- Modify: `backend/tests/test_evaluation_datasets.py` for the v2 snapshot repository contract.
- Modify: `backend/tests/test_candidate_upgrade_recovery.py`

**Interfaces:**
- `freeze_input_snapshot(owner, project_id, dataset_id, revision, input_hash, operation_id: UUID) -> InputRevisionDTO` creates one immutable snapshot in a single transaction without mutating the legacy dataset state.
- `get_input_snapshot_by_operation_id(owner, project_id, operation_id: UUID) -> InputRevisionDTO | None` is read-only reconciliation; it never retries or creates a missing operation.
- Create additive tables with composite owner/project foreign keys:
  - `evaluation_input_revisions`: immutable input snapshot identity, source dataset/revision, `input_hash`, sample count, creation actor/time, schema version, and unique `operation_id` for exact-ID reconciliation.
  - `evaluation_input_revision_samples`: immutable rows containing exactly `input_revision_id`, `project_id`, `sample_id`, `input`, `source_ref`, and `slice_tag`; PK `(input_revision_id, sample_id)`, unique `(input_revision_id, project_id, sample_id)`, and composite FK to the revision. Canonical hash JSON is exactly specified in the design doc; v2 consumers read these rows only.
  - `evaluation_reference_revisions`: immutable content revision bound by composite FK to `(input_revision_id, sample_id)` in the immutable input sample table; content hash/size, protected artifact binding, creation metadata, and unique `operation_id` for exact-ID reconciliation only. Current approval/rejection/revocation is derived from decisions, never updated on the revision row.
  - `evaluation_reference_decisions`: append-only approval/rejection/revocation decisions bound to exact revision/hash, actor/time, reason, operation UUID, and integrity receipt. Effective status is projected from the decision history.
  - `evaluation_reference_sets`: immutable plan-bindable set revision, unique `operation_id`, and `reference_set_hash`.
  - `evaluation_reference_access_audit`: append-only actor/purpose/operation/revision/hash/time/outcome record for each authorized body reveal; never stores body text.
  - `evaluation_reference_set_items`: set-to-case-to-reference revision bindings with the status/hash captured at set creation; `not_provided` carries no revision/hash. `revoked` is a current status overlay from the decisions ledger and is never written into the immutable set item/hash.
- Keep `evaluation_references` and all v1 columns/constraints untouched for legacy reads.

- [x] **Step 1: Write migration invariant tests first.**

  Cover additive table names, lowercase hash checks, allowed status projections, revision constraints, owner/project/sample isolation, immutable input sample membership, content-revision/decision/set/access audit append-only triggers, access audit without body columns, set item foreign keys, and downgrade removal without deleting v1 tables/rows.

- [x] **Step 2: Run migration tests to verify the new schema is absent.**

  Run:
  ```powershell
  cd backend
  $env:PYTHONPATH='.'
  uv run pytest tests/test_dat02_reference_migrations.py -q --tb=short
  ```
  Initial TDD red observed: the existing `eval_0034` upgraded, but the regression failed because immutable input-sample and reference-access-audit tables/constraints were missing. Do not expect the migration revision itself to be absent.

- [x] **Step 3: Implement table definitions and Alembic upgrade/downgrade.**

  Use the repository’s existing migration helpers and naming conventions. The upgrade must create only additive objects and indexes; the downgrade must drop only DAT-02 objects in reverse dependency order. Add database-level UPDATE/DELETE guards to every immutable snapshot/decision/set/access table using the repository-supported SQLite and PostgreSQL patterns. Do not backfill historical `expected` to `approved`.

- [x] **Step 4: Implement the transactional input-snapshot freeze.**

  In the same transaction, validate the exact owner-scoped draft revision/hash, insert the revision and all sample rows, recompute the canonical hash from those rows, and commit only on exact match. Add failure-injection coverage proving rollback leaves no partial revision/sample rows.

- [x] **Step 5: Run migration/recovery tests and inspect the migration chain.**

  Run the focused migration suite plus candidate upgrade/recovery tests. Assert old v1 rows survive head upgrade/downgrade/re-upgrade; v2 input revisions retain exact sample rows after source draft changes; a repeated create operation ID never creates another revision; a read-only lookup reconciles only the original operation ID; and a mid-chain failure restores a verified backup without losing old tables. PostgreSQL parity is explicitly skipped if no isolated `TEST_POSTGRES_URI` is configured.

- [x] **Step 6: Commit.**

  ```powershell
  git add backend/app/evaluation/tables.py backend/app/evaluation/migrations/versions/eval_0034_dat02_reference_lifecycle.py backend/tests/test_dat02_reference_migrations.py backend/tests/test_candidate_upgrade_recovery.py
  git commit -m "feat(dat02): add additive reference lifecycle schema"
  ```

## Task 3: Implement Reference Revision Repository and Append-Only Decisions

**Files:**
- Modify: `backend/app/evaluation/references.py` for strict source/metadata/decision/set DTOs.
- Modify: `backend/app/evaluation/tables.py` and `backend/app/evaluation/migrations/versions/eval_0034_dat02_reference_lifecycle.py` for per-reference decision revisions and constrained access purposes.
- Create: `backend/app/evaluation/reference_repository.py`; reuse the existing encrypted `MaterialCandidateArtifactStore` with a deterministic input-revision/sample binding.
- Test: `backend/tests/test_dat02_reference_repository.py`

**Interfaces:**
- `create_reference_candidate(owner, project_id, input_revision_id, sample_id, operation_id, content: ReferenceContentInput, source: ReferenceSourceDTO) -> ReferenceRevisionDTO`
- `replace_reference_candidate(owner, project_id, reference_revision_id, expected_previous_revision: int, operation_id, content: ReferenceContentInput, source: ReferenceSourceDTO) -> ReferenceRevisionDTO`
- `record_reference_decision(owner, project_id, reference_revision_id, expected_revision, decision: Literal["approved", "rejected", "revoked"], reason, operation_id) -> ReferenceDecisionDTO`
- `get_reference_metadata(owner, project_id, reference_revision_id) -> ReferenceMetadataDTO`
- `read_reference_body(owner, project_id, reference_revision_id, purpose, operation_id) -> no-store body projection`
- `build_reference_set(owner, project_id, input_revision_id, required_sample_ids: tuple[str, ...], operation_id) -> ReferenceSetDTO`
- All writes use owner/project checks, optimistic revision checks, operation UUID uniqueness, canonical receipt verification, and no replay after uncertain outcomes.

- [x] **Step 1: Write failing repository tests.**

  Add tests for candidate creation/encrypted storage, source/content hash stability, replacement creating a new revision, approval bound to the exact hash, rejected/revoked terminal transitions, decision receipt verification, duplicate operation IDs, cross-owner not-found behavior, and historical metadata retention. Reveal tests verify purpose-specific access audit and prove that revocation blocks all later body reads and new reference sets while old set metadata remains immutable.

- [x] **Step 2: Run repository tests to verify absence of the repository/service.**

  Run:
  ```powershell
  cd backend
  $env:PYTHONPATH='.'
  uv run pytest tests/test_dat02_reference_repository.py -q --tb=short
  ```
  Initial TDD red observed: test collection failed on the missing strict `ReferenceSourceDTO` and repository module.

- [x] **Step 3: Implement immutable revision creation and decision transitions.**

  Store only bounded/protected content according to existing artifact-store policy. Derive `revoked` in current projections from the latest valid decision chain; do not update the original approved revision row. Enforce: candidate -> approved/rejected; approved -> revoked; revoked/rejected -> no direct approval without a new revision.

- [x] **Step 4: Implement metadata-only and explicit reveal projections.**

  Metadata reads return ID, sample ID, input revision binding, status, hashes, decision revision, and audit timestamps but never body text. Body reads require an explicit purpose, owner scope, operation ID, current authorization, and append-only access audit; revoked bodies are not returned through ordinary result/evidence paths.

- [x] **Step 5: Run repository tests and commit.**

  ```powershell
  uv run pytest tests/test_dat02_reference_repository.py -q --tb=short
  git add backend/app/evaluation/references.py backend/app/evaluation/reference_repository.py backend/tests/test_dat02_reference_repository.py
  git commit -m "feat(dat02): implement reference revisions and decisions"
  ```

## Task 4: Add Owner-Scoped Reference APIs and Unknown-Write Recovery

**Files:**
- Modify: `backend/app/gateway/routers/evaluation_projects.py` or create a focused `backend/app/gateway/routers/evaluation_references.py` following router registration conventions.
- Modify: `backend/app/gateway/app.py` to register `evaluation_references.py`.
- Test: `backend/tests/test_dat02_reference_router.py`, `backend/tests/test_evaluation_member_access.py`

**Interfaces:**
- `GET /api/evaluation/projects/{project_id}/reference-revisions`
- `GET /api/evaluation/projects/{project_id}/reference-revisions/{revision_id}` (metadata only)
- `POST /api/evaluation/projects/{project_id}/reference-revisions` (candidate creation)
- `POST /api/evaluation/projects/{project_id}/reference-revisions/{revision_id}/revisions` (create a replacement candidate revision)
- `GET /api/evaluation/projects/{project_id}/reference-operations/{operation_id}` (read-only exact-ID reconciliation)
- `POST /api/evaluation/projects/{project_id}/reference-revisions/{revision_id}/decisions` (approve/reject/revoke)
- `POST /api/evaluation/projects/{project_id}/reference-sets` (freeze a set snapshot)
- `GET /api/evaluation/projects/{project_id}/reference-sets/{set_id}` (metadata/items, no body)
- Explicit reveal route must be separate from ordinary result routes and require a purpose/operation ID; once revoked, it must deny the body even for historical bindings.

- [x] **Step 1: Add failing API tests.**

  Test authenticated human owner access, cross-owner not-found behavior, strict body limits, exact operation ID retention, no automatic retry, approval/revocation status responses, metadata-only body omission, and generic errors for unauthorized reveal.

- [x] **Step 2: Run router tests to verify routes are absent or reject the new DTOs.**

  ```powershell
  cd backend
  $env:PYTHONPATH='.'
  uv run pytest tests/test_dat02_reference_router.py tests/test_evaluation_member_access.py -q --tb=short
  ```
  Initial TDD red observed: test collection failed because the new `evaluation_references` router did not exist.

- [x] **Step 3: Implement Pydantic payloads and routes.**

  Use the existing human-member dependency and project scope checks. Return bounded safe DTOs, `Cache-Control: private, no-store` for sensitive reads, and stable error categories. A POST with unknown outcome returns an operation receipt; the client may only GET that exact operation ID.

- [x] **Step 4: Run API tests and commit.**

  ```powershell
  uv run pytest tests/test_dat02_reference_router.py tests/test_evaluation_member_access.py -q --tb=short
  git add backend/app/gateway/routers backend/app/gateway/app.py backend/tests/test_dat02_reference_router.py backend/tests/test_evaluation_member_access.py
  git commit -m "feat(dat02): add scoped reference lifecycle APIs"
  ```

## Task 5: Bind v2 Input/Reference Snapshots to Plans and Freeze Gates

**Files:**
- Modify: `backend/app/evaluation/plans.py`, `backend/app/evaluation/plan_repository.py`, `backend/app/gateway/routers/evaluation_projects.py`
- Test: `backend/tests/test_dat02_plan_binding.py`, `backend/tests/test_evaluation_plans.py`, `backend/tests/test_evaluation_plans_router.py`

**Interfaces:**
- Extend v2 `PlanCreate`/`AcceptancePlanCreate` with optional `input_revision_id/input_hash` and `reference_set_id/reference_set_revision/reference_set_hash`.
- Keep v1 plan DTOs and `qa-json-plan.v1/v2` interpretation intact.
- Add `resolve_input_snapshot(session, owner, project_id, input_revision_id, expected_hash) -> InputSnapshot` that reads only `evaluation_input_revision_samples`, recomputes the pinned hash, and never falls back to latest legacy samples for v2.
- Add `validate_reference_binding(session, owner, project_id, definition) -> ReferenceSetDTO` and validate exact input revision/set ID/revision/hash, complete denominator membership, each exact input-revision/sample binding, and current append-only approval/revocation decisions.

- [x] **Step 1: Add failing plan tests.**

  Cover optional reference-independent plans, reference-required plans with approved items, candidate/rejected/revoked rejection, missing required items yielding `UNAVAILABLE/BLOCKED` metadata rather than denominator shrinkage, stale set hash conflicts, and v1 plan read compatibility.

- [x] **Step 2: Run plan tests before implementation.**

  ```powershell
  cd backend
  $env:PYTHONPATH='.'
  uv run pytest tests/test_dat02_plan_binding.py tests/test_evaluation_plans.py tests/test_evaluation_plans_router.py -q --tb=short
  ```
  Initial TDD red observed: the new v2 snapshot fields were rejected as unknown by the existing strict plan DTO.

- [x] **Step 3: Implement v2 plan definition and binding validation.**

  Validate the input revision/hash independently from the reference set. For reference-dependent acceptance metrics, require every required sample to be approved in the bound set at freeze time. Keep the frozen denominator based on input case count, not approved reference count.

- [x] **Step 4: Verify v1/v2 serialization and commit.**

  Assert v1 plans remain byte-for-byte unchanged in the existing serialization regressions; v2 plan definitions bind pinned input/reference IDs, revisions and hashes, and compute their denominator from immutable input rows. A reference-required plan fails if any current decision is revoked. New-use validation acquires a row lock on each exact reference revision before checking append-only decisions, serializing plan/scenario/run admission against a concurrent revoke; historical reads do not take that authorization lock. A regression spy verified the lock-bearing query for the new-use path; live PostgreSQL concurrency remains part of the outstanding external parity run.

## Task 6: Enforce Snapshot and Reference Gates in All Consumers

**Files:**
- Modify: `backend/app/evaluation/performance_scenario_repository.py`
- Modify: `backend/app/evaluation/performance_run_repository.py`
- Modify: `backend/app/evaluation/execution.py`
- Modify: `backend/app/evaluation/qa_evidence.py`
- Modify: `backend/app/evaluation/qa_results.py`
- Modify: `backend/app/evaluation/registry_repository.py`
- Modify: `backend/app/evaluation/authorized_exports.py`
- Modify: `backend/app/evaluation/registry_repository.py` and `backend/app/evaluation/registry.py` for inventory-only v2 snapshot binding via a new append-only child table; retain legacy submission table schema and v1 hash behavior unchanged.
- Test: Add v2 consumer regressions to existing domain files: `backend/tests/test_evaluation_plans.py`, `test_performance_scenario_repository.py`, `test_performance_run_repository.py`, `test_dispatch_journal.py`, `test_qa_execution.py`, `test_qa_results.py`, `test_qa_evidence.py`, and `test_authorized_qa_exports.py`; cover registry inventory v2 in `test_evaluation_registry_router.py`. No standalone `test_dat02_consumer_gates.py` is created.

**Interfaces:**
- Add one shared validator such as `resolve_plan_snapshots(session, owner, project_id, plan) -> {input_snapshot, reference_set_or_none}`; every consumer calls it before loading reference body.
- Add `reference_status` projection values `not_provided/candidate/approved/rejected/revoked`; retain v1 `provided/absent` only under v1 compatibility projections.

- [x] **Step 1: Add failing cross-consumer regressions.**

  Added synthetic regressions for pinned performance cases and post-revocation scenario/run admission, v2 execution admission, historical result status/body concealment, evidence review, independent assessment, v2 same-benchmark retest/recomputation, authorized-export revocation, and inventory-only registry v2 snapshot/reference binding. The registry addition is an append-only child binding table; it does not alter the legacy submission parent schema or v1 fingerprint.

- [x] **Step 2: Run the focused consumer tests before changes.**

  ```powershell
  cd backend
  $env:PYTHONPATH='.'
  uv run pytest tests/test_evaluation_plans.py tests/test_performance_scenario_repository.py tests/test_dispatch_journal.py tests/test_qa_execution.py tests/test_qa_results.py tests/test_qa_evidence.py tests/test_authorized_qa_exports.py tests/test_qa_acceptance_criteria.py tests/test_evaluation_registry_router.py tests/test_evaluation_datasets.py -k v2 -q --tb=short
  ```
  Initial TDD reds observed: v2 scenario creation failed on the mutable draft gate; journal run creation failed on the same legacy-only check; historical result lookup failed because it required a still-frozen source dataset. During follow-up, added the missing performance worker-snapshot regression first; it failed before the patch because the performance run worker attempted the v1 frozen-dataset/hash path for a v2 draft dataset.

- [x] **Step 3: Implement the shared resolver and consumer-specific guards.**

  Implemented the shared resolver at plan, scenario, performance-run admission, dispatch-journal, execution-admission, effectiveness-result, human-evidence, and authorized-export entry points. The performance execution worker now re-resolves the plan's exact input/reference binding, verifies immutable input rows/hash, renders requests from pinned inputs only, and rejects revoked required references before dispatch; the v1 worker retains its expected-inclusive compatibility path. The human evidence review mutation now rechecks current v2 reference status and blocks appending a new case reassessment after the bound reference is revoked. V2 blind case-open DTOs omit lifecycle status as well as body text; the internal verified snapshot retains current status solely for server-side authorization/revocation gates. Independent assessment preview/archive and creation fail closed whenever a historical v2 run resolves a revoked reference. New same-benchmark retest archives are likewise rejected before recomputation if either v2 source run carries any revoked reference; the final archive transaction locks the exact immutable reference-revision rows and revalidates current decisions to fence concurrent revocation. Retest benchmark identity now includes v2 input revision/hash, reference-set binding and reference-required policy while leaving legacy v1 benchmark payloads unchanged. Existing archived assessments/retests and ordinary history remain readable as immutable history with status metadata and concealed body. V2 reads immutable input rows, keeps the input denominator, blocks revoked bindings for new work and any later body reveal, and projects status-only metadata for history. Follow-up inspection found that historical results/evidence remained readable after revocation, but the human review endpoint still allowed a new review to be appended against that historical run. The review mutation is now explicitly rejected for a v2 case whose resolved current reference status is `revoked`; v1 historical review compatibility is unchanged. Existing report/evidence archives remain immutable; ordinary projections and export packages carry no reference body. The inventory-only registry consumer has an additive append-only child binding table for v2 input/reference snapshot identities; the legacy `evaluation_submissions` parent schema and v1 fingerprint behavior remain unchanged. Registry submission creation validates the v2 snapshot and current reference authorization, while the inventory remains non-executable and exposes no reference body.

- [x] **Step 4: Run adjacent suites and commit.**

  Windows evidence through 2026-12-14, focused slices only (this step remains open pending full required gates):

  - Initial migration/recovery/plan/reference/router/registry/export/performance/results/evidence bundle: **272 passed / 1 skipped** (PostgreSQL parity omitted because `TEST_POSTGRES_URI` was unavailable).
  - Fresh v2 consumer matrix including performance execution: **12 passed / 336 deselected** when excluding the acceptance-criteria worker test blocked by Windows directory `fsync`; the unexcluded v2 selection was **11 passed / 1 failed** for that platform limitation. The full performance-run repository suite was **31 passed**. The plan/reference row-lock regression and adjacent reference/plan/performance-scenario suite passed **64 tests** locally. A consolidated 2026-12-14 selection across v2 model/API/plan/performance/dispatch/evidence/retest/export/registry/dataset cases passed **21 / 384 deselected** with the same single fsync-blocked acceptance-criteria worker test excluded.
  - Revocation/reassessment follow-ups: the evidence + assessment/review compatibility suite was **110 passed**; full `test_qa_retests.py` was **29 passed**. A four-run v2 retest integration preserves an existing archive, blocks recomputation after revocation, and was proven red by temporarily removing the revocation guards. The final archive transaction locks exact bound revision rows to fence concurrent revocation. Benchmark matching now pins v2 input/reference bindings while preserving v1 matching.
  - Migration/recovery/registry bundle: **31 passed / 1 PostgreSQL-only skip**; DAT-02 model/router/repository/migration bundle: **27 passed / 1 PostgreSQL-only skip**. The owner-scoped snapshot sample-ID endpoint returns no input/reference body to non-owners.
  - Reveal/revoke race follow-up on `8c7e0c53543b6beac40b37cc00fd073d8b66461d`: repository + router suites **19 passed**; the barrier regression confirms an in-flight reveal is denied and audited if revocation commits during artifact read. Actions run `49168612782` passed both lint jobs for that exact source SHA; functional checks were skipped while PR #11 remained draft.
  - Full Linux/Python 3.12 consumer revalidation: run `49325421383` on `c2a9d6873f1aa300ff68145324a3a85155ff2703` passed **17/17 checks**; four backend pytest shards **14,115 passed / 34 skipped / 0 failed**, Blocking IO, domain, frontend, E2E, and PostgreSQL checks included. The same run passed the synchronized cancellation-drain regression and DAT-02 PostgreSQL migration parity. The prior docs-only SHA `12fabe2b62019d6488ee6b5427a048a6f15ebe6d` exposed an ordering-sensitive assertion; a cleanup barrier now proves the quota-held-during-drain invariant without a scheduler race.
  - Revalidated on exact source SHA `20caf76a901d807e3139dfb016d2270c17a7a912`: Actions run `49331808711` passed **17/17**, with **14,115 pytest passes / 34 skips / 0 failures** across four Ubuntu/Python 3.12 shards. The barrier regression passed with real worker concurrency; DAT-02 PostgreSQL parity, frontend, E2E, Blocking IO, domain and lint gates also passed.
  - Full `test_qa_evidence.py`: **54 passed / 2 failed** due Windows directory-fsync behavior in the existing encrypted-artifact writer; the new revoked-review/assessment regression passes. Ruff check/format and `git diff --check` passed for touched backend code.

  Current full consumer acceptance: exact source SHA `20caf76a901d807e3139dfb016d2270c17a7a912`, Actions run `49331808711`, **17/17 checks successful**, including Ubuntu/Python 3.12 backend shards, Blocking IO, PostgreSQL 17 migration parity, frontend and E2E. Earlier Windows failures above are retained as platform-specific evidence, not used to negate the successful Linux gates. No deployment or user acceptance is claimed.

## Task 7: Add Frontend Status, Plan Binding, and Reveal Boundaries

**Files:**
- Modify: `frontend/src/core/evaluation/plan-types.ts`, `plan-form.ts`, `results-api.ts`, `result-types.ts`.
- Modify: `frontend/src/components/workspace/evaluation-plan-panel.tsx`, `evaluation-results-workspace.tsx`, and the owning API module.
- Test: `frontend/tests/unit/core/evaluation/dat02-reference.test.ts`, relevant component DOM tests, `frontend/tests/e2e/evaluation-plans.spec.ts`, `frontend/tests/e2e/evaluation-results.spec.ts`.

**Interfaces:**
- Render reference status and revision/hash metadata without body text in ordinary plan/results views.
- Require an explicit reference-set selection and fresh confirmation for reference-dependent plans.
- Render `UNAVAILABLE`, `BLOCKED`, and `NOT_EVALUATED` distinctly; never equate `approved` with overall PASS.
- Add explicit reveal action only where the backend grant/purpose contract exists; no auto-fetch, retry, or localStorage persistence of reference body.

- [x] **Step 1: Add failing unit/DOM/browser tests.**

  Frontend unit tests now cover v1/v2 status choices, v2 plan binding, canonical input-snapshot hashing and exact-ID pending-operation journal behavior. Plan-panel DOM tests cover explicit input snapshot creation and plan binding, candidate creation, metadata-only ordinary rendering, explicit audited reveal/close, approval, reference-set freezing and current-status revocation gating. Results DOM verifies v2 revoked status/count rendering, filter options, and that even an unexpected body field is not displayed. Plan DOM verifies account/dataset reveal cleanup, exact-ID reveal/write reconciliation, replacement-without-approval, and freeze blocking after a required reference is revoked. Backend evidence tests verify the blind v2 case-open projection contains neither reference body nor lifecycle status; a RED regression exposed the status leak before its projection was stripped. Revoked historical body concealment is also covered by backend projection tests. Reference-operation unknown-write exact-ID reconciliation and no-replay behavior now have DOM regressions for candidate writes and audited body reveals; candidate replacement has a DOM regression proving a fresh revision receives no approval carryover.

- [ ] **Step 2: Run frontend focused tests to verify failures.**

  ```powershell
  cd ..
  python scripts/pnpm.py exec rstest tests/unit/core/evaluation/dat02-reference.test.ts tests/unit/components/workspace/evaluation-results-workspace.dom.test.tsx
  ```
  Expected: v2 fields/statuses and revoked-state rendering are absent.

- [x] **Step 3: Implement the minimal typed DTO and UI changes.**

  Typed v2 plan/result metadata and input snapshot/reference-set selection are implemented; old `provided/absent` status options remain distinct for v1. The plan UI can bind a reference set and require current approvals, and the results UI projects status and snapshot metadata without loading body text. Immutable-snapshot sample-ID listing, candidate creation/replacement APIs, approval/rejection/revocation controls, reference-set freezing, and explicit audited reveal/close UI are implemented. Bodies are omitted from metadata reads, cleared from the editor after confirmed writes, never journaled, and shown only after an explicit audited request; changing project/dataset/input revision clears page reveal state. Unknown reference-write reconciliation has exact-ID UI, generic account-keyed journaling, and a DOM regression proving recovery without replay; replacement has a DOM regression proving a fresh unapproved revision. DOM regressions confirm revealed content clears on dataset change and immediately when revocation is requested, and that a revoked required set disables plan freeze. A dedicated synthetic Playwright flow now verifies candidate creation, approval, reference-set binding, revocation, and prevention of the subsequent reference-dependent plan freeze. Use page memory only for explicitly authorized reveal content and clear on close/unmount.

- [x] **Step 4: Run unit, check, format, and browser tests; commit.**

  ```powershell
  cd ..
  python scripts/pnpm.py check
  python scripts/pnpm.py format
  python scripts/pnpm.py test
  ```
  Evidence history (Windows-focused runs and exact-SHA CI; focused runs below retain their original scope):

  - Frontend: full Rstest **1523 passed / 0 failed / 0 skipped**, `python scripts/pnpm.py check` and Prettier passed. Synthetic plan/results/reference Playwright **14 passed** on `c3ac47dc3fce6216273e482974f56e11bab2c03f` with the local Next dev server. The default production-build webServer startup separately timed out; it is not a pass.
  - Reference API/repository/models/migration: **27 passed / 1 PostgreSQL-only skip**. Migration/recovery/registry child-binding slice: **31 passed / 1 PostgreSQL-only skip**. PostgreSQL was not configured; these skips are missing evidence.
  - Consumer gates: performance-run repository **31 passed**; evidence/assessment/review compatibility **110 passed**; same-benchmark retests **29 passed**. The integrated v2 consumer selection **21 passed / 384 deselected** excludes only the worker acceptance-criteria case blocked by Windows directory `fsync`. Focused v2 blind case DTO + evidence-router suite: **16 passed**, including a regression whose RED observed `reference_status` leaking from `open_case`. Full evidence suite **54 passed / 2 failed** for the existing Windows directory-fsync artifact durability expectations.
  - Added concurrency/authorization hardening: v2 plan/use validation row-locks exact reference revisions while reading append-only decisions, serializing new admission with revoke; historical reads do not take that new-use lock. A regression spy plus adjacent plan/reference/scenario suite passed **64 tests**. Retests preserve an old archive and block v2 recomputation when a reference is revoked, including a concurrency-barrier race test; benchmark equivalence pins dual-snapshot IDs/hashes/policy while preserving v1.
  - Exact-SHA CI now completed on ready-for-review PR #11: `20caf76a901d807e3139dfb016d2270c17a7a912`, Actions run `49331808711`, **17/17 checks successful**. This includes frontend unit/check, Chromium E2E, Ubuntu/Python 3.12 backend shards, Blocking IO, and PostgreSQL 17 DAT-02 migration parity. A subsequent CI run on a documentation-only descendant exposed a scheduler-sensitive quota-drain test assertion; its barrier was adjusted for the actual two-worker concurrency and this exact current source SHA passed all checks.

  Task 6 consumer gates and Task 8 migration/Linux/PostgreSQL verification steps 1–3 are complete on the cited exact source SHAs. Review/merge, deployment and user acceptance remain separate, outstanding gates; no target/model call was performed.

## Task 8: SQLite/PostgreSQL/Browser Compatibility and Documentation

**Files:**
- Modify: `backend/tests/test_candidate_upgrade_recovery.py` and the existing SQLite/PostgreSQL migration parity fixtures; add only the consumer regression files named in Tasks 2 and 6.
- Modify: `docs/DevPilot_数据集与指标规范.md`, `docs/DevPilot_评测数据构建工作流.md`, `docs/DevPilot_数据库详细设计.md`, `docs/DevPilot_Feature_Implementation_Spec.md`, `docs/DevPilot_Delivery_Status.md`, and README only after implementation evidence exists.
- Test: full relevant backend suite, `tests/blocking_io`, PostgreSQL integration, frontend full suite, browser regressions, exact-SHA Actions.

- [x] **Step 1: Add migration/recovery matrix cases.**

  Verified v1/history preservation and DAT-02 additive upgrade/downgrade/re-upgrade plus failed-migration recovery in SQLite; the GitHub Actions Ubuntu job used its isolated PostgreSQL 17 `TEST_POSTGRES_URI`. `test_dat02_postgresql_migration_parity_and_reversible_upgrade` passed, including metadata parity, immutable triggers, downgrade to `eval_0033`, and re-upgrade. Exact source SHA `5aa58bb9b15c2d6dca22bdc3b2890f95cd628ade`, run `49313308654`; all four backend shards passed. The workflow-owned temporary database is dropped by the fixture.

- [x] **Step 2: Run Linux/Python 3.12 and local platform gates.**

  Exact-SHA Ubuntu Actions run `49313308654` on `5aa58bb9b15c2d6dca22bdc3b2890f95cd628ade` completed **17/17 checks successfully**, including four Python 3.12 backend pytest shards (**14,115 passed / 34 skipped / 0 failed**), backend domain tests, Blocking IO, Ruff/format, frontend checks/tests, and Chromium E2E. PostgreSQL 17 parity passed in that workflow. Windows-only focused artifact tests still expose the separately documented directory-fsync platform boundary; this is not used to waive Linux acceptance.

- [x] **Step 3: Update current-state documentation from actual evidence.**

  Updated `docs/DevPilot_Delivery_Status.md` and this plan with exact source SHAs, initial CI failures and fixes, Linux/Python 3.12 and PostgreSQL 17 results, and 17/17 Actions evidence on `20caf76a901d807e3139dfb016d2270c17a7a912` (run `49331808711`). Explicit remaining boundaries are recorded: PR #11 is ready/open/mergeable but unmerged; no individual reviewer is assigned, and deployment/user acceptance remain outstanding. Source-SHA checks are not attributed to a future merge SHA.

- [x] **Step 4: Commit documentation and make the PR ready for review.**

  ```powershell
  git diff --check
  git add docs README.md README_zh.md
  git commit -m "docs(dat02): record reference lifecycle delivery evidence"
  ```

  The updated status and plan are committed on this isolated branch. PR #11 was moved to ready-for-review with user authorization; it is open and mergeable. No individual reviewer was assigned.

## Implementation Order and Exit Gates

1. Task 1 canonical contracts.
2. Task 2 additive migration and recovery.
3. Task 3 repository and append-only decisions.
4. Task 4 owner-scoped APIs and exact-ID recovery.
5. Task 5 plan dual-snapshot binding.
6. Task 6 all backend consumer gates.
7. Task 7 frontend status/reveal boundaries.
8. Task 8 parity, full verification, and evidence documentation.

A task is not complete because its focused tests pass. The DAT-02 delivery exit requires every required regression, SQLite/PostgreSQL parity, Linux/Python 3.12 backend gates, frontend/browser gates, exact-SHA Actions, merge, deployment, and user acceptance to be reported separately. No real target/model call is part of this implementation plan.
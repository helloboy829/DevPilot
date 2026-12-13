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

  Assert v1 plans remain byte-for-byte unchanged in the existing serialization regressions; v2 plan definitions bind pinned input/reference IDs, revisions and hashes, and compute their denominator from immutable input rows. A reference-required plan fails if any current decision is revoked. Focused tests passed; PostgreSQL parity remains a separate gate.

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
- Test: `backend/tests/test_dat02_consumer_gates.py` plus existing consumer suites.

**Interfaces:**
- Add one shared validator such as `resolve_plan_snapshots(session, owner, project_id, plan) -> {input_snapshot, reference_set_or_none}`; every consumer calls it before loading reference body.
- Add `reference_status` projection values `not_provided/candidate/approved/rejected/revoked`; retain v1 `provided/absent` only under v1 compatibility projections.

- [x] **Step 1: Add failing cross-consumer regressions.**

  Added synthetic regressions for pinned performance cases and post-revocation scenario/run admission, v2 execution admission, historical result status/body concealment, evidence review, independent assessment, v2 same-benchmark retest/recomputation, and authorized-export revocation gates. A proposed v2 registry-inventory change was explicitly removed as out of scope; the pre-existing registry-v1 suite remains covered.

- [x] **Step 2: Run the focused consumer tests before changes.**

  ```powershell
  cd backend
  $env:PYTHONPATH='.'
  uv run pytest tests/test_evaluation_plans.py tests/test_performance_scenario_repository.py tests/test_dispatch_journal.py tests/test_qa_execution.py tests/test_qa_results.py tests/test_qa_evidence.py tests/test_authorized_qa_exports.py tests/test_qa_acceptance_criteria.py tests/test_evaluation_registry_router.py tests/test_evaluation_datasets.py -k v2 -q --tb=short
  ```
  Initial TDD reds observed: v2 scenario creation failed on the mutable draft gate; journal run creation failed on the same legacy-only check; historical result lookup failed because it required a still-frozen source dataset. During follow-up, added the missing performance worker-snapshot regression first; it failed before the patch because the performance run worker attempted the v1 frozen-dataset/hash path for a v2 draft dataset.

- [x] **Step 3: Implement the shared resolver and consumer-specific guards.**

  Implemented the shared resolver at plan, scenario, performance-run admission, dispatch-journal, execution-admission, effectiveness-result, human-evidence, and authorized-export entry points. The performance execution worker now re-resolves the plan's exact input/reference binding, verifies immutable input rows/hash, renders requests from pinned inputs only, and rejects revoked required references before dispatch; the v1 worker retains its expected-inclusive compatibility path. The human evidence review mutation now rechecks current v2 reference status and blocks appending a new case reassessment after the bound reference is revoked. Independent assessment preview/archive and creation fail closed whenever a historical v2 run resolves a revoked reference. New same-benchmark retest archives are likewise rejected before recomputation if either v2 source run carries any revoked reference; the final archive transaction locks the exact immutable reference-revision rows and revalidates current decisions to fence concurrent revocation. Retest benchmark identity now includes v2 input revision/hash, reference-set binding and reference-required policy while leaving legacy v1 benchmark payloads unchanged. Existing archived assessments/retests and ordinary history remain readable as immutable history with status metadata and concealed body. V2 reads immutable input rows, keeps the input denominator, blocks revoked bindings for new work and any later body reveal, and projects status-only metadata for history. Follow-up inspection found that historical results/evidence remained readable after revocation, but the human review endpoint still allowed a new review to be appended against that historical run. The review mutation is now explicitly rejected for a v2 case whose resolved current reference status is `revoked`; v1 historical review compatibility is unchanged. Existing report/evidence archives remain immutable; ordinary projections and export packages carry no reference body. The temporary registry-v2 extension was removed because the inventory-only `evaluation_submissions` module is outside this approved consumer scope; its v1 schema/hash behavior stays unchanged.

- [ ] **Step 4: Run adjacent suites and commit.**

  Earlier focused migration/recovery/plan/reference/router/registry/export/performance/results/evidence bundle: **272 passed / 1 skipped** (PostgreSQL parity skipped because `TEST_POSTGRES_URI` is absent). Six v2-specific consumer regressions: **6 passed**. On 2026-12-13, Task 2/3/4 focused tests passed **49 passed / 1 skipped** and the updated registry/migration slice passed **23 passed / 1 skipped** after restoring the additive registry binding table. On 2026-12-14, the full performance-run repository suite including the new v2 worker snapshot regression passed **31 tests**; the regression verifies execution uses the immutable v2 input after mutable draft replacement, excludes reference text from request bodies, and blocks snapshot creation after required-reference revocation. The cross-consumer v2 selection first passed **11 tests / 306 deselected** when excluding the acceptance-criteria worker case that is blocked by Windows directory-fsync support. After adding the performance execution worker regression, a consolidated consumer selection covering plans, performance scenario and run, dispatch journal, execution, results, evidence, exports, registry API and datasets passed **12 / 336 deselected** with only that platform-blocked worker case excluded; the unexcluded selection remains **11 passed / 1 failed** for the same Windows durability reason. On 2026-12-14, added the inventory snapshot child table to the migration contract's table inventory and verified its exact columns, downgrade removal, re-upgrade recreation and historical registry table preservation; migration/recovery/registry bundle **31 passed / 1 PostgreSQL-only skip**. The refreshed Windows v2 consumer selection above completed **11 passed / 1 failed**: the sole failure was `test_v2_criteria_survive_separate_admission_worker_and_human_review`, blocked in this Windows host by the existing directory-fsync durability check. It is a platform limitation, not a pass. After the performance worker fix, a broader v2-focused matrix including performance runs completed **12 passed / 336 deselected** when that one platform-blocked criteria-worker test was excluded. Evidence regressions first failed because `review_case` accepted a new `uncertain` review and independent assessment preview/archive creation accepted new output after reference revocation; the v2 test now checks preview, fresh assessment creation and zero review/archive writes. This reassessment regression first failed when `AssessmentRepository.get_preview` returned normally; after adding the revocation gate, preview and fresh assessment creation both raise and the test asserts no review or assessment rows were added. A four-run end-to-end synthetic v2 retest setup preserves one already-created archive across revoke and refuses a new comparison of two revoked-source runs; a guard-removal mutation made the test fail by permitting the new archive. A separate concurrency barrier pauses retest recomputation after its source snapshots, revokes the reference mid-flight, and verifies the final transactional row lock/recheck aborts the write while preserving the old archive. The final archive transaction locks and rechecks the exact input reference-revision rows against concurrent revocation; the concurrency-barrier regression passed with the guard and failed after both revocation guards were temporarily removed. Benchmark equivalence also pins v2 input revision/hash and optional reference-set identity/revision/hash plus `reference_required`; tests caught the prior omission and verify v1 payload compatibility. On 2026-12-14, full `test_qa_retests.py`: **29 passed**; focused v2 evidence/review/assessment compatibility: **23 passed**. Full `test_qa_evidence.py`: **54 passed / 2 failed**, solely because the Windows host reports `write_unknown`/`write_failed` for existing encrypted-artifact directory-fsync durability expectations. Exact SHA `352eccfc686b01258eb9a6565305656507595128` GitHub Actions run `49119541781` completed both lint jobs successfully. Subsequent exact HEAD `7bea35e43c424aa6384e0c77132de04a3eb93d3e` also had both lint jobs successful; this remains lint-only evidence, with functional jobs skipped while the PR is draft. The earlier broad Windows bundle also exposed legacy execution/evidence fsync failures; Linux exact-SHA CI remains required for full consumer acceptance. Exact SHA `7bea35e43c424aa6384e0c77132de04a3eb93d3e` completed both lint jobs in run `49121228770`; `867e78cb1173bc5a5953feab8ce57c2f02bbc74e` completed both in run `49136338644`; `bebb32dab8f463feac494bc425ed61a20b6a85f4` completed both in run `49108539133`; candidate source/test SHA `ca9818a4272f3f07d2ed4bea562568b89630d245` completed both in run `49136824279`; latest current SHA `fefc11bceb61a9ecf45025c5e64a1f60dd8ac28f` completed both in run `49137302251`; reassessment/retest follow-up head `e69bde7219a12ba3af021467f3a7952dba7a5295` completed both in run `49139438034`; current docs/test heads `5850638c68506e26a368f05b093ae4ccf11cf623`, `15eb13b27b5f0fb23eabb220b857bfc3c1d1bab9`, `3bd06553f6f41540edf5d3a300b3f0e0accbc404`, and `1db770e9a3451f23f2e7433f0a08b864cd83887d` and latest candidate head `7578be435bb194b807cecb0a96e709092673d57b` and latest candidate head `194bb5572635f661db5d2c084b418173e22888dc` completed both in runs `49139903633`, `49140350027`, `49140664517`, `49141059273`, `49141515879`, and `49141831937`, respectively. Functional Actions continue to be skipped because PR #11 is draft.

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

  Frontend unit tests now cover v1/v2 status choices, v2 plan binding, canonical input-snapshot hashing and exact-ID pending-operation journal behavior. Plan-panel DOM tests cover explicit input snapshot creation and plan binding, candidate creation, metadata-only ordinary rendering, explicit audited reveal/close, approval, reference-set freezing and current-status revocation gating. A new results DOM regression verifies v2 revoked status/count rendering, filter options, and that even an unexpected body field is not displayed. Revoked historical body concealment remains covered by backend projection tests. Reference-operation unknown-write exact-ID reconciliation and no-replay behavior now have DOM regressions for candidate writes and audited body reveals; candidate replacement has a DOM regression proving a fresh revision receives no approval carryover.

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
  Windows evidence (2026-12-13): full frontend Rstest **1522 passed / 0 failed / 0 skipped**, `python scripts/pnpm.py check` and Prettier check passed. Focused plan/results Playwright **14 passed** on source tree `c3ac47dc3fce6216273e482974f56e11bab2c03f`, including the synthetic reference-lifecycle flow for candidate creation, approval, set binding, revocation and blocked plan freeze without body reads; run with a local Next dev server (`PLAYWRIGHT_SKIP_WEB_SERVER=1`, `--workers=1`). The default Playwright webServer production-build startup separately timed out at 120 seconds; that attempt is not a pass. Backend reference repository/router/migration slice had **19 passed / 1 PostgreSQL-only skip**; a later expanded repository/router/migration/model rerun, including the owner-scoped sample-ID-only endpoint regression, passed **27 / 1 PostgreSQL-only skip**; Ruff and format checks passed. Further DOM coverage now includes v1/v2 expected-hash separation, revoked-result metadata/body concealment, revealed-body clearing on dataset/account changes and immediate revoke, reveal exact-ID reconciliation without plaintext replay, and disabled plan freeze for a revoked required reference set. Consumer v2 Windows selection was **11 passed / 1 failed**, solely due the existing directory-fsync durability check on Windows; rerunning the same v2 selection without that blocked acceptance-criteria test produced **11 passed / 306 deselected**. GitHub Actions for source/test SHAs `d50ccd4938312e2fcedfdb9476703f4fed2111b9`, `30c580bfe2d8af3c43f4c9929bfcc5b583768e12`, `c3ac47dc3fce6216273e482974f56e11bab2c03f`, and `7fd8c05b204f3abbd0e4c6eef4535fdc67f455be` reports both lint checks successful. On source/test SHA `30c7cdbfb99786b4c6e89372451f799e1e55bc10`, both lint jobs completed successfully. On source/test SHA `f29d0bf41eed480d64c5db87f6bda94358ccd7be`, both lint jobs completed successfully (workflow run `49107270375`). Subsequent performance-run and migration evidence commits were pushed; on PR head `bebb32dab8f463feac494bc425ed61a20b6a85f4`, both lint jobs completed successfully in workflow run `49108539133`; all other workflows are skipped because PR #11 remains draft. Linux execution is unavailable here (only the `docker-desktop` WSL distro is listed and the Docker Engine pipe is down); `TEST_POSTGRES_URI` is not configured. No Linux or PostgreSQL parity evidence is claimed.

## Task 8: SQLite/PostgreSQL/Browser Compatibility and Documentation

**Files:**
- Modify: `backend/tests/test_candidate_upgrade_recovery.py` and the existing SQLite/PostgreSQL migration parity fixtures; add only the consumer regression files named in Tasks 2 and 6.
- Modify: `docs/DevPilot_数据集与指标规范.md`, `docs/DevPilot_评测数据构建工作流.md`, `docs/DevPilot_数据库详细设计.md`, `docs/DevPilot_Feature_Implementation_Spec.md`, `docs/DevPilot_Delivery_Status.md`, and README only after implementation evidence exists.
- Test: full relevant backend suite, `tests/blocking_io`, PostgreSQL integration, frontend full suite, browser regressions, exact-SHA Actions.

- [ ] **Step 1: Add migration/recovery matrix cases.**

  Verify v1 rows/plan/run/report preservation, v2 upgrade, downgrade, re-upgrade, failed migration recovery, and PostgreSQL constraints/indexes. Use an isolated `TEST_POSTGRES_URI`; a skip is recorded as missing evidence, not pass.

- [ ] **Step 2: Run Linux/Python 3.12 and local platform gates.**

  Run backend domain tests, full offline pytest, Blocking IO, Ruff/format, frontend check/format/full tests, and browser regressions with exact commands from `AGENTS.md`. Record platform-specific Windows failures separately.

- [ ] **Step 3: Update current-state documentation from actual evidence.**

  State exactly which tasks are implemented, which are candidate, which checks ran, exact commit SHA, PostgreSQL result, Actions result, merge, deployment, and user acceptance. Do not reuse source-SHA results for a merge SHA.

- [ ] **Step 4: Commit documentation and request review.**

  ```powershell
  git diff --check
  git add docs README.md README_zh.md
  git commit -m "docs(dat02): record reference lifecycle delivery evidence"
  ```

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
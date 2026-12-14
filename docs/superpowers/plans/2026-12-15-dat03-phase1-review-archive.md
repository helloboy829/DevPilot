# DAT-03 Phase 1: Human Review to Evaluation-Ready Dataset Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the minimal deterministic DAT-03 build loop from existing encrypted material candidates to explicit human-confirmed, owner-scoped project datasets and DAT-02 v2 input snapshots usable by evaluation plans.

**Architecture:** Reuse merged DAT-03A intake/parser/candidate storage and DAT-02 immutable v2 input snapshots. Add append-only per-component review/exclusion decisions and one immutable single-project archive receipt for the frozen manifest denominator. Archive only approved input candidates into new draft project datasets; then require a separate explicit operation to create each evaluation input snapshot. Reference candidates remain encrypted project-external candidates and are not copied or auto-approved; DAT-02 continues to own reference revisions/approval/revocation.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy Core/Alembic (`eval_0035` additive), SQLite/PostgreSQL, pytest/pytest-asyncio, AES-GCM material candidate store, Next.js/TypeScript/Rstest/Playwright.

**Spec:** `docs/superpowers/specs/2026-12-09-dat03-candidate-review-archive-design.md` (approved two-phase direction; this plan bounds the first minimal end-to-end input-data slice).

## Global Constraints

- Preserve all existing datasets/plans/runs/hashes and prior candidate revisions as history; never mutate/freeze-overwrite historical datasets.
- Every material-manifest component must end with an explicit approved-input or excluded decision before archive; no silent denominator reduction.
- Reviewer approval binds exact candidate revision, candidate hash, quality-report hash, source authorization metadata, destination project and explicit project-component mapping.
- A rule-quality `pass` is not human approval. Blocked quality reports cannot be approved. Rejections/changes do not replace or edit candidate revisions.
- Archive only input candidate rows in this phase. Do not archive reference candidate bodies; keep reference lifecycle, approval, revoke and reveal under DAT-02.
- Archival creates a new project dataset containing approved input rows and no `expected`; separately excluded components are recorded in the immutable archive manifest and not turned into samples.
- Archive is one explicit, owner-scoped, single-project action and is immutable. Candidate/reference source data stays in its encrypted project-external store.
- Archive unknown outcomes are reconciled by GET of the original operation ID only. Never repeat POST, generate replacement IDs, or delete candidate/source artifacts to “repair” uncertain outcomes.
- After archive, create each DAT-02 immutable v2 input snapshot with its existing separate explicit operation/receipt; only that snapshot is evaluation-plan eligible. Do not call plan/run APIs during archive.
- No provider/Agent calls, real models/targets, network side effects, deployment, production configuration/key access, or production-data migration.
- Test SQLite and isolated PostgreSQL parity; do not use `DATABASE_URL` as a test database. Run Linux/Python 3.12 full relevant backend, Blocking IO, frontend and browser gates; exact-SHA Actions, merge, deployment and user acceptance are distinct.

## Boundaries and Exit Criteria

**Included:** append-only human decisions (`approved`, `rejected`, `changes_requested`, `excluded`); explicit target project/project-component binding for approvals; single-project immutable batch archive; per-component included/excluded receipt mapping; project datasets created only from exact approved input candidates; a separate explicit UI action for DAT-02 v2 input snapshot creation; metadata-only archive/decision APIs, exact-ID reconciliation UI, minimal batch UI for decision/map/archive and links to the created dataset/snapshot flow.

**Not included:** reference candidate archival/approval, automatic reference promotion, Agent/provider/OCR/target calls, quality rule expansion, cross-project or partial silent archive, project/component auto-creation, amendments to existing frozen datasets, assessment/retest, performance execution, deployment or production acceptance.

**Exit criteria:** (1) backend red/green regressions for exact-revision approval, reject/replacement history, exclusion denominator, cross-owner/project/component isolation, all-components completeness, single-project archive, reference omission, idempotent/unknown write no-replay, immutable archive and frozen v2 input snapshot eligibility; (2) additive migration upgrade/downgrade/re-upgrade and recovery with no legacy row/hash changes; SQLite/PostgreSQL parity; (3) frontend unit/DOM/browser covers explicit consent, archive summary, exact original receipt GET-only reconciliation, no POST replay, no reference-body display; (4) backend focused/full offline + Blocking IO + Ruff, frontend check/format/full tests + Chromium E2E on Linux/Python 3.12; (5) small commits/pushes, exact SHA Actions green; (6) PR merged and merge-SHA CI separately verified. Do not claim deployment/user acceptance.

## File Ownership Map

- Modify `backend/app/evaluation/tables.py`; add `eval_0035_dat03_review_archive.py` for immutable decisions, archive receipt and per-component mapping.
- Modify `backend/app/evaluation/material_candidate_repository.py` (or add a narrowly scoped archive repository if transaction ownership requires it) to revalidate/decrypt exact approved input candidates off-transaction, then atomically append decisions/archive datasets/manifest; add only safe metadata DTOs.
- Modify `backend/app/gateway/routers/evaluation_candidates.py` for owner-scoped review, explicit archive, receipt GET, and dataset/snapshot metadata; retain bounded bodies and safe non-content errors.
- Reuse `EvaluationRepository.create_dataset`/`replace_samples` semantics, `dataset_hash`, `input_snapshot_hash`, `freeze_input_snapshot`, and existing operation receipt routes; add no new v1 hash algorithm.
- Modify `frontend/src/core/evaluation/material-batches.ts`, candidate pending journal if necessary, and `frontend/src/app/workspace/material-batches/page.tsx`; add Rstest/DOM/E2E tests next to existing material batch suites.
- Update `docs/DevPilot_Delivery_Status.md`, `docs/DevPilot_评测数据构建工作流.md`, `docs/DevPilot_数据集与指标规范.md`, feature matrix/implementation ledger, and this plan only with observed evidence.

## Tasks

### Task 1: Append-only review and explicit exclusion records

- [x] Add failing repository/API-contract and migration tests first: approval pins exact input candidate revision/hash/quality report/project-component mapping; blocked quality cannot approve; stale revision conflicts; exclusion is explicit without candidate/project binding; cross-owner target is hidden; receipts are metadata-only and POST replay conflicts; review rows reject UPDATE; migration is additive, immutable and metadata-parity clean.
- [x] Run tests and verify expected RED. Repository regressions failed because `record_review_decision` was absent; the schema regression failed because all four DAT-03B tables were absent at `eval_0034`.
- [x] Implement additive `eval_0035`, immutable review/build-operation/archive metadata tables, strict review DTOs, owner/project/candidate/report validation, append-only decision receipts and exact-ID GET reconciliation. No review API/UI is wired yet; Task 3 owns that work.
- [x] Run focused verification: `tests/test_material_candidate_repository.py` plus `tests/test_material_review_archive_migrations.py` **26 passed**; SQLite downgrade/re-upgrade, trigger and SQLAlchemy metadata parity passed; Ruff check and format passed.
- [ ] Commit and push the review/migration foundation as a bounded change.

### Task 2: Atomic single-project archive into new draft datasets

- [ ] Add RED integration tests: all components in original manifest are exactly approved or explicitly excluded; all approved mappings target components in one existing owner-authorized project; one missing/stale/blocked component aborts the whole archive; reference candidate stays encrypted/external and never writes a row to legacy `evaluation_references`; exact approved input rows become new datasets with no expected; source candidate revisions and earlier datasets remain unchanged; archive receipt hash pins denominator, decisions, mappings, dataset IDs/revisions/hashes and excluded reasons.
- [ ] Verify RED before implementation.
- [ ] Implement archive as a two-part safe sequence: (a) outside DB transaction, recheck retention/source metadata and decrypt/validate each approved input artifact; (b) in one DB transaction, recheck current candidate/report/decision revisions and source ownership/retention, project-component mappings and batch state; create all new draft datasets/sample rows, the immutable per-component archive manifest/receipt and one stable operation receipt; set batch archived only if the transaction commits. Database uncertainty is read-only reconciled by the original receipt ID. Never retry/repair the POST.
- [ ] Include exactly the frozen original component count, included count, excluded count and explicit per-component outcomes. Fail closed on duplicate operation IDs or archive attempts with different IDs.
- [ ] Run backend candidate/archive tests, migration upgrade/reopen/recovery tests, Ruff/format; commit and push.

### Task 3: Separate v2 evaluation-snapshot action and safe API/UI

- [ ] Add failing route/client tests for archive status, exact original archive-receipt GET, and reference non-disclosure. Add UI test requiring explicit archive confirmation and displaying all included/excluded outcomes. Unknown archive write recovery must only GET its original ID and must not repeat POST. Snapshot creation remains a distinct explicit action using the existing DAT-02 snapshot endpoint and operation UUID.
- [ ] Implement only metadata-safe endpoints/DTOs and UI. Do not expose archive/reference plaintext through list/detail/receipt. After archive confirmation, show created dataset IDs and direct the user to the existing plan panel to explicitly create v2 input snapshots; do not silently freeze, plan, run or evaluate.
- [ ] Run focused frontend Rstest, full `check`/format, material batch Chromium E2E and touched backend route regressions; commit and push.

### Task 4: Documentation, full gates and delivery

- [ ] Update current status and workflow contracts to identify DAT-03A (already merged), this DAT-03B minimal input-only phase, reference non-archival, and the remaining later phases. Correct stale DAT-02 statements only when they can be tied to current merged SHA evidence.
- [ ] Run SQLite and isolated PostgreSQL `eval_0035` upgrade/downgrade/re-upgrade, historical dataset/plan/run hash preservation, repository/route tests, Linux/Python 3.12 full backend, Blocking IO, Ruff, frontend check/format/full tests and Chromium E2E.
- [ ] Push each bounded fix and verify Actions for its exact SHA; do not count skipped or previous-SHA checks as green.
- [ ] Merge to main only after the exact feature head is fully green and reviewable. Verify the merge commit and its checks separately. Do not deploy; no deployment/user acceptance is authorized by this phase.
- [ ] Clean only artifacts/branches/worktrees/PRs created for this phase after checking exact paths, diffs, PR IDs and remote state. Preserve unrelated candidate design worktree `codex/dat03-candidate-flow-design` and all pre-existing local state.
- [ ] Final report: merge SHA/CI, local/remote cleanup inventory, DAT-03A+03B delivered evidence, and explicit remaining functionality (later result/review enhancements, synthetic performance, real target/production).

## Delivery record (2026-12-15)

- [x] DAT-03B review/archive implementation, migration, API/UI and regression coverage completed.
- [x] Feature head `8c43eb9114bd598f7201f0cc63ec30e074952ea7` pushed; exact-SHA Actions **17/17 success**.
- [x] PR #12 merged into `main` as `af9071cdd03445f081297380425f0cced4ce4d31`; merge-SHA Actions **17/17 success**.
- [x] Local phase evidence recorded above and in `DevPilot_Delivery_Status.md`.
- [x] Phase boundary preserved: no result review, synthetic performance, real target, deployment or production/user acceptance.
- [x] Phase worktree/branch cleanup is performed after this delivery record; preserve unrelated `codex/dat03-candidate-flow-design` and pre-existing worktrees.

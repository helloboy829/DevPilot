# AGENTS.md

## DAT-03A pending receipt recovery (merged into main 2026-12-11; not deployed)

For material candidate-create and one-shot content-open requests, persist the caller-generated operation UUID and operation kind in an account-keyed `localStorage` journal **before** sending the POST. Store no candidate rows, reference answers, source excerpts, request body, or plaintext. Reload restores entries as unresolved but never auto-fetches or retries; only an explicit user action may GET the exact original operation ID, and removal requires both ID and operation-kind match. If storage is unavailable/corrupt/full, block candidate/content writes and retain any existing ID; reject duplicate operation UUIDs and fail closed on kind collisions. For bounded candidate-create responses, deterministic non-retryable 4xx (except 408/425/429) are rejections, not unknown writes; keep the editor body and only clear the pre-write ID after confirmed rejection. Because 409 may also mean the POST committed under the same UUID, explicitly GET that exact UUID: matching `candidate_create` receipt confirms the write, 404 confirms no owner-scoped receipt, and any other result stays unresolved. Network/5xx/invalid-success responses remain unknown and GET-only; never replay a write. Quality notices must render the returned `pass`/`warning`/`blocked` state and never equate it with human approval. These safety requirements apply to the merged source; deployment and user acceptance remain unverified. See the delivery status.

## 当前本机运行（2026-11-17）

当前 `deer-flow` 栈已按用户要求重建至 `b9a2f8d` / `eval_0016`。前端重新生产构建、559 项源码与配置指纹、原环境/挂载及登录入口核验通过；完整业务运行验收仍开放。下方各日期的未部署/旧运行版本段落保留历史范围，不能覆盖[当前交付状态](../docs/DevPilot_Delivery_Status.md)。运行时继续只启动预编译 Node 服务，执行与调度保持关闭。

## 所有用户均可审核（2026-11-16）

项目操作与复核面向所有已登录并完成初始化的用户，不按管理员/审核人角色隐藏入口，不要求单独开通 review 权限。复核中心仅显示本人发起或明确指派的任务；盲审和仲裁是任务分工，保留双盲、项目隔离和运行内职责分离。Linux／容器为本轮主要运行验收环境，Windows 兼容性单独追踪。见[当前接续](../docs/DevPilot_Equal_Review_and_Linux_Acceptance.md)。

## Read-only scheduling admission section (2026-11-15)

`ExecutionOperationsPanel` renders the scheduling-admission diagnostic in its own account-keyed section with an independent request lock, abort controller and post-await fences. Only an explicit admin click may call `GET /api/evaluation/operations/scheduling-admission`; the client requires the fixed `qa-scheduling-admission.v1` scope, `component_tests_only`, three literal `false` authorities and a unique allowlisted blocker list over the shared 16-KiB bounded JSON reader. Keep the fixed-denial text and blockers literal, never add dispatch/release/retry controls, retries, polling or persistence, and keep errors generic. [Contract](../docs/DevPilot_Scheduling_Admission.md).

## Formal approval chain integrity panel (2026-11-15)

`EvaluationApprovalPanel` exposes separate "Check approval chain integrity", "Check project approval chains", "Check approver sign-off progress", "Load run assessments" and "Load approval capabilities" actions next to the explicit run-approval load. The capability action reads only the fixed not-implemented/advisory projection and must never imply login, notification, enforcement or export support. Assessment loading reads only id/revision/summary_hash/assessment_hash metadata; choosing a revision fills the pinned assessment ID/hash, clears preflight output and revokes consent, and must never fetch assessment documents. The run action requires a 32-hex run ID and calls only the metadata-only `qa-approval-chain.v1` GET; the project action calls only the aggregate `qa-approval-chain-summary.v1` GET; sign-off calls only `qa-approval-signoff.v1`; an optional proposed approver count may add a caller-supplied advisory requirement; a stored project policy may add a `stored_advisory` requirement and its revision, both explicitly non-enforced. Never present either as multi-level approval. Keep `policy=not_defined`, `multi_level_satisfied=null` and the fixed blockers, never presenting multiple approvers as satisfied multi-level sign-off. They render counts or fixed blockers and clear whenever project/run changes. They never fetch approval documents, notes, Q/A or evidence, never write on failure, and never retry. A project change clears the project index, run, and assessment/approver inputs; a run change clears run-level results; editing the assessment ID/hash or approver clears stale preflight output, old error/notice text and revokes the explicit confirmation checkbox. An explicit run reload clears a pending unknown-write ID only after the exact-ID metadata GET confirms that original ID, independently of the capped list; successful reconciliation also clears consent and the project index, requiring explicit reload and fresh confirmation, and any successful write or reconciliation invalidates preflight, sign-off progress and both chain summaries; an explicit run reload also invalidates displayed chain/sign-off snapshots. A successful write updates an already-loaded project index entry locally (latest revision/decision) without another request; never fetch the index automatically. Never auto-retry or replace the ID. Keep the explicit-click boundary: mounting the panel must not call these endpoints. [Contract](../docs/DevPilot_Formal_Approval.md).

## Explicit real file/hash test synchronization (2026-11-11)

The external QA DOM setup must call through to the real bounded file reader/WebCrypto and drain both returned promises inside React `act`, then assert both fixture hashes. A delayed-file regression must keep inspection disabled until both reads finish. Preserve the original failed full-run log; do not substitute hashes, weaken assertions, add retries or increase timeouts. The final full suite has 1,360 passing tests; business UI behavior is unchanged. [Module verification](../docs/DevPilot_Local_QA_Protected_Output.md).

## External QA technical quarantine workspace candidate (2026-11-11)

`ExternalQAPanel` explicitly opens an exact historical complete-baseline export and frozen plan, then two bounded UTF-8 technical files and three separate consents. Keep ALL source/count/budget/hash bindings, parent page-memory metadata-only pending IDs, cross-project write refs, unmount/file/hash fences and same-ID GET-only reconciliation including GET404. Unknown writes never resend or replace IDs. Historical receipts/audit are explicit literal text, never latest/policy/bundle/gold/output lookup or evidence/approval/send authority. Backend-generated synthetic fixtures and desktop/mobile regressions must verify the same contract. No dependency/migration/deployment/execution change. Local gates passed: frontend 1,359; backend 13,334; zero-retry Chromium 242 and auth recovery 2. Verify new-SHA CI separately. [Contract](../docs/DevPilot_External_QA_Quarantine_Workspace.md).

## Authorized QA configuration export workspace (2026-11-10)

`AuthorizedExportPanel` on datasets requires explicit scoped policy/grant/source loads, three independent creation consents and another download consent. Parent page-memory pending IDs/ref write lock, same-ID GET-only after unknown PUT or GET404, strict source/schema/ALL-count/software binding, expiry checks at click/before/after binary await and unmount fences must remain. No automatic fetch/retry/polling/software retrieval, persistent sensitive cache or target/model calls. Keep authenticated no-store bounded ZIP response pins, transient Blob/URL cleanup, explicit historical reads and sequence-ordered audit. Synthetic browser fixture uses real API ZIP bytes with backend contract verification; no deployment or approval authority. [Contract](../docs/DevPilot_Authorized_QA_Export_Workspace.md).

## Route asset ownership and content page-map builds (2026-11-10)

Keep the unchanged six-route `pnpm perf:check` gate. Nextra content page maps must not import unrelated App runtimes: the narrow AST post-loader applies only to the exact generated placeholder in Turbopack/Webpack, preserves MDX metadata/topology and fails closed on unknown shapes. Check both actual production builds after upgrades. Tailwind sources are explicit runtime/public plus complete Streamdown/code/mermaid chunks, not tests/build output. Do not delete the historical raw-HTML safelist: it belongs to lazy Markdown artifact/memory previews with source-free shared theme tokens, never an unconditional iframe/editor import or a reference back to source-bearing globals. Preserve raw-HTML sanitization, citations, code/math, locales and auth. [Contract and evidence limits](../docs/DevPilot_Route_Resource_Budgets.md).

## Read-only execution diagnostics workspace candidate (2026-11-15)

`/workspace/operations` and its role-only stable sidebar entry manually read the fixed aggregate GET via authenticated no-store fetch. Reject unknown fields, unsafe/incoherent counts, authority changes and oversized/invalid streams; retain all held states and occupancy above local policy. The strict snapshot schema also requires the aggregate `safety` projection (`aggregate_held_reservation_states` plus six fixed counts) and cross-checks its deadline splits, cancel/interrupted mapping and total against the five held states; never drop it, render it as authority, or accept incoherent numbers. Account-keyed child state, layout abort and post-await fences clear snapshots on identity/role/auth-refresh/unmount changes; no polling, retry, cache/export, release/reclaim/dispatch controls or real calls. UI gates never replace server admin + permission. [Contract](../docs/DevPilot_Execution_Diagnostics_Workspace.md).

## Independent historical PDF candidate (2026-11-09)

`independent-qa-pdf-v1` / `independent-retest-pdf-v1` consume only pinned internal Word-v1 historical public projections, never client XML/HTML or current sources. Keep human owner read/review + viewed hash, off-loop checks/rendering, ALL frozen populations, literal bounded whole-document rejection, fixed engine/embedded OFL font and frontend no-store/ref locks/late-response fences. Unsupported glyph/complex direction fails closed; no system-font/network fallback. Preserve legacy archives/Word/hash. Font rebuild is build-only; the Tenki source override retains the exact old official wheel/hash, not a new SDK. No migration/deployment/execution/model/approval authority. [Contract](../docs/DevPilot_Independent_PDF_Drafts.md).

## Independent historical retest Word candidate (2026-11-09)

`independent-retest-docx-v1` exports a pinned bilingual projection of stored public comparison facts, NOT stored Markdown (retests have none). Human owner read/review + viewed archive hash; integrity and rendering off-loop, no current sources/keys or metric/criteria recomputation. Preserve ALL frozen samples/task commitments, strict bounded whole-document rejection, literal text and separate namespaces. UI downloads explicitly with ref locks/late-response fences; no retry. No migration/dependency/deployment/approval authority; old report/Word bytes unchanged. [Contract](../docs/DevPilot_Independent_Retest_Word_Drafts.md).

## Independent historical Word candidate (2026-11-09)

Only explicitly opened independent reports offer Word download through the authenticated no-store fetcher and separate `independent-qa-docx-v1` renderer. Validate MIME/header/stream bounds/ZIP prefix, revoke Blob URLs, preserve ref locks and unmount/scope fences. Never use legacy owner Word or auto-retry. Unknown archive writes still reconcile by same-ID GET only. Desktop/mobile synthetic coverage: `independent-word.spec.ts`; see [contract](../docs/DevPilot_Independent_Word_Drafts.md).

## Independent historical archive workspace candidate (2026-11-09)

`IndependentArchivePanel` on reports/retests explicitly loads immutable assessment history and requires a selected historical revision, separate source staging and write consent. Keep independent namespaces/templates separate from legacy owner reports. Receipt checks bind exact sources, report parent/root/revision and retest ALL-sample counts/criteria; do not implement a browser threshold engine. Page-memory pending IDs survive project/locale switches, late responses are fenced and unknown writes only GET the same ID, including 404. Open stored Markdown as literal text and export only explicit MD/JSON; do not reuse the legacy Word route. No sensitive Q/A/gold/current-task reads or execution calls. Candidate `eval_0012` remains undeployed. [Contract and gates](../docs/DevPilot_Independent_Report_Retest_Archives.md).

## Independent all-sample assessment UI candidate (2026-11-09)

`IndependentAssessmentPanel` in `/workspace/datasets` explicitly reads independent preview/history and appends immutable assessment revisions using viewed hash + revision CAS and separate consent. Keep strict scoped DTO validation, all frozen denominators, no client threshold engine, synchronous page-memory pending IDs, write locks and late-response fences. Unknown writes reconcile only by same-ID GET, including 404; never resend or generate a replacement ID. History opens pinned archives without recalculating current review. Provisional archives are not approval. Candidate `eval_0011` remains undeployed; legacy report/retest binding and formal approval remain unfinished. [Contract and verification](../docs/DevPilot_Independent_Assessments.md).

## Independent case review workspace candidate (2026-11-09)

`/workspace/reviews` and the datasets inline assignment/detail reuse the same human-only task APIs: explicit metadata loads/claims/case opens, two blind reviewers, a separate arbitrator and immutable owner round results. Three exact account UUIDs and separate sharing/creation consent are required; no account directory or project membership grant. Keep page-memory pending creation IDs across project switches, same-ID GET-only reconciliation, write locks, unmount fences and post-await lease checks; no polling, automatic retry, persistent sensitive caching or target/model calls. Reasons/edits revoke consent, missing evidence cannot PASS, expired leases close evidence without renewal. Candidate `eval_0010` remains undeployed; assessment/summary/report integration and formal approval are unfinished. [Scope and verification](../docs/DevPilot_Independent_Case_Review.md).

## Current status versus historical slices (2026-11-09)

Use the [current delivery matrix](../docs/DevPilot_Delivery_Status.md) to distinguish implemented code, verified deployment and unfinished work. Earlier slice notes below preserve their original boundaries; they do not override later admitted QA execution, evidence, report archives or retesting. Independent approval and the complete platform are still unfinished.

## Frozen pre-run effectiveness criteria (2026-11-08)

`qa-json-plan.v2` binds strict plan-scoped basis-point criteria to the existing definition hash. v1 serialization/hashes remain unchanged; no migration. Verified summaries use ALL frozen samples and integer comparison; incomplete/uncertain evidence blocks even zero thresholds, and `met` is never approval. Template 1.1.0 adds criteria; 1.0.0/historical archives remain immutable, and v2 sources cannot silently use old layouts. Retests require identical schema/criteria. No additional model/target calls or auto-enabled execution. [Scope, contracts and exclusions](../docs/DevPilot_Frozen_Effectiveness_Criteria.md).

## Local Docker image hygiene

After building and independently verifying a replacement, remove obsolete **DevPilot-only** images that no container (including stopped containers) references. Use exact image references, no force, global prune, volume deletion or unrelated-project cleanup. Keep the current deployment and pre-upgrade rollback image until verification succeeds; do not build at service startup. Dangling images require proven build provenance; absence of a tag alone is not ownership. Image deletion may share layers and does not prove host VHDX compaction. [Operations](../docs/DevPilot_Docker_Diagnostics.md#镜像清理与空间维护)。

## Same-benchmark QA retest archives (2026-11-08)

`app.evaluation.qa_retests` and `/workspace/retests` add immutable, owner/human-only comparisons of fully reviewed effectiveness runs. Strict frozen benchmark/budget equality, distinct version declarations and non-overlapping chronology are required. Off-loop verification precedes final ordered locks and atomic append/two-run audit. Unknown writes only reconcile the same ID by GET, never auto-resend. UI retains pending IDs across project switches, fences late responses and opens paired Q/A separately; current review revisions do not rewrite frozen decisions. App head `eval_0009` is additive and is now backed up, deployed and independently verified locally. No execution/model calls, approval or automatic notification. [Scope, privacy, tests and exclusions](../docs/DevPilot_Same_Benchmark_Retesting.md).

## Verified local recovery and deployment (2026-11-08)

Latest verified runtime deployment is `0fd689da83a4ac7646250447fb6d044599a823c5`, App head `eval_0009`; all six triggered Actions succeeded for that exact SHA. An online consistent backup preceded gateway/frontend-only replacement and nginx reload; no Docker Desktop restart. All 24 checked account/evaluation/ledger tables, four config hashes, mounts and unrelated containers were preserved, with integrity/foreign-key checks. All 626 runtime Python sources and 528 frontend source files matched the manifest. Every existing account passed desktop/mobile read-only retest, assistant, dataset, report and model-page smoke, with no writes or model/target calls. After verification, the two old `qa-retests-3a5cd38fc99d` image tags were precisely removed; referenced legacy test images were retained, with no force/prune/container/volume deletion. Post-cleanup services are healthy. Assistants remain available privately to all authenticated users; model/request keys remain unconfigured and execution disabled. [Procedure and evidence limits](../docs/DevPilot_Local_Recovery_and_Upgrade.md). This supersedes earlier deployment status, not historical evidence or feature exclusions. Follow-up commits need their own CI; the Windows full suite still has separately tracked failures.

## Frozen QA Word drafts (2026-11-08)

`VerifiedProjectReportPanel` explicitly downloads the opened archive through `evaluationReportDocx` and the pinned `qa-docx-v1` endpoint. Reuse authenticated/no-store fetch, check MIME/renderer/512-KiB streaming bound/ZIP prefix, never save an error/login page or auto-retry. Retain busy and project/unmount epoch fences; errors keep frozen text. `tests/fixtures/synthetic-qa-docx-v1.json` contains real synthetic renderer output; backend tests verify its XML parts, browser tests verify downloaded bytes at desktop/mobile widths. This is draft export, not approval, arbitrary template upload or Office visual acceptance. No App migration. [Scope](../docs/DevPilot_QA_Word_Draft_Export.md).

## Immutable platform QA report drafts (2026-11-08)

`app.evaluation.qa_reports` appends reverified multi-component server summaries, full template/layout versions and rendered Markdown to `evaluation_report_archives` (`eval_0008`). Owner-only human read/review; write also requires write permission and separate confirmation. Sources are IDs + viewed hashes, never client metrics. Complete review is required, not all-PASS or approval. Crypto runs off-loop; final ordered run locks recheck every snapshot, with archive/audits atomic. Same-ID receipts are immutable; unknown writes only reconcile by GET, never retry/new-ID automatically. `VerifiedProjectReportPanel` explicitly loads data, retains pending IDs across project switches in page memory, fences unmounts and opens old documents without rerendering current templates. Manual/Agent suggestions stay separate and unverified. No formal approval, DOCX/PDF or target/model calls. Local last confirmed head remains `eval_0006`; preserve accounts/config/mounts and back up before deployment. [Scope and gates](../docs/DevPilot_Immutable_QA_Report_Archives.md). Earlier notes below retain their historical boundaries.

## Verified human summary preview (2026-11-08)

`app.evaluation.qa_summary` authenticates shared frozen sources, each output and only the latest encrypted human decision off-loop, then rechecks the whole snapshot under the run lock before audit/return. Denominator is ALL frozen effectiveness samples, never the reviewed/successful subset. Performance repetitions are rejected. Complete review is not acceptance; no report snapshot is persisted. No migration; code head remains `eval_0007`, local confirmed head `eval_0006`. [Scope and gates](../docs/DevPilot_Verified_QA_Summaries.md).

Frontend note: `EvaluationReviewSummary` is nested in the review panel and keyed by project/run/operation generation. Every parent case operation invalidates its preview. Explicit load only, ref-locked reads, unmount fencing, memory-only data; errors clear old numbers.

## Authorized QA execution UI (2026-11-08)

`EvaluationExecutionPanel` is mounted with the project key between plan confirmation and human review. It loads only metadata on explicit clicks, requires two fresh human confirmations, generates one execution ID before PUT, and reconciles unknown results by GET of that same ID. No automatic run creation, write retries, polling, browser persistence or plaintext request/Q/A/gold access. Keep the synchronous lock and unmount epoch guard. Operator policy is read-only; disabled execution cannot be enabled by the UI. Technical collection is not quality acceptance or TTFT. Execution/review DOM tests and full fixture-backed browser suite pass; local deployment remains pending. Empty review state directs users to separate execution authorization, not automatic runs. See [scope/status](../docs/DevPilot_Admitted_QA_Execution.md).

## Human result review workspace (2026-11-08)

`EvaluationReviewPanel` is embedded in `/workspace/datasets` with a project-specific review key, not a duplicate sidebar entry. Explicit run/case metadata reads precede a separately authorized sensitive case open; display component/plan/sample, Q, actual A, reference, source, technical status and review history as plain text. Source references must not auto-fetch. Human decisions append with case hash, expected revision, reason and separate consent; missing evidence disables PASS. Editing/reloading/submitting revokes consent; ref locking prevents double submissions, and unknown writes require explicit case reload, not retry. Page-memory-only sensitive state, unmount epochs and project keys prevent stale cross-project display. No target/model calls, run creation, browser storage or chat persistence. Counts are not accuracy; empty state explains the Worker gap. Tests: `evaluation-review-panel.dom.test.tsx`, `evaluation-review.spec.ts`. See [scope](../docs/DevPilot_QA_Evidence_Review.md).

## Frozen QA plan workspace (2026-11-08)

`EvaluationPlanPanel` on `/workspace/datasets` is keyed by project. Use distinct sibling key namespaces (`registry:` / `plan:`); duplicate keys can duplicate old controls during project transitions. Explicit source reads load only request/QA/plan metadata. Strict `plan-form` builds the existing frozen-definition DTO; edits, refresh and submission revoke confirmation. Keep page-memory-only state, write ref locking, stale-response tokens, and an explicit metadata refresh after any failed/unknown write. No target calls, gold reads, auto-retry, execution authority or model requirement. Root-string output is opt-in; pointer whitespace is literal. See [UI scope](../docs/DevPilot_Frozen_QA_Plan_UI.md).

## Request-version save / metadata UI (2026-11-08)

RequestDebugger opens RequestVersionDialog with a snapshot of the current edited request, or null for metadata-only browsing. Explicit project loading and owner-scoped component selection use evaluationApi with no-store; never persist complete values in browser storage or chat. Writes require separate explicit storage confirmation, with locked fields/dismissal, generic errors and no retries. Scope/label changes, failures and refresh revoke confirmation; scope switches clear old metadata. Metadata reads never request plaintext/ciphertext. Key provisioning remains operator-owned; missing-key save failures are not successful tests. Tests: request-version-dialog.dom.test.tsx and request-versions.spec.ts. See [delivery](../docs/DevPilot_Request_Version_UI.md).

## Stable navigation / workspace styles (2026-11-08)

Keep brand and product navigation stable across evaluation/chat/assistant routes. Creation lives in the relevant page, not a conditional row above the product menu. Group labels, collapsed tooltips, aria-current and mobile route-close remain accessible. Only actual chat routes show history/channels. `core/appearance` owns five allowlisted visual presets, a browser-only preference and a workspace-only root attribute; `next-themes` still exclusively owns light/dark/system. Never store evaluation facts here or change verdict semantics through a theme. Radio cards support roving focus, arrows, Home/End and Space; palettes must pass contrast regressions in both modes. Run `python scripts/pnpm.py format` for the whole frontend (including this guide), not only modified TS files. See [delivery](../docs/DevPilot_Workspace_Styles_CI.md).

## Right-panel animation lifecycle (2026-11-08)

ChatBox pins content before paint and releases it after the root panel's actual animations finish, not a wall-clock timer. Cancel stale completions on toggle/unmount; close content is retained through completion. Reduced motion skips temporary width pinning entirely, avoiding a second layout at release. Preserve ordinary, deliberately slow and reduced-motion scroll regressions without relaxing their assertions.

## Manual evaluation assistant configuration (2026-11-08)

AgentGallery offers both existing conversation-based creation and a manual dialog using the existing owner-scoped create API. Three bilingual advisory presets live in core/agents/evaluation-presets. Saving does not call a model; model=null uses existing default resolution. Empty configured tool groups/skills do NOT disable built-ins, MCP or memory. Never describe these presets as a tool-free sandbox or approved executors. Page-memory-only fields, bounded validation, request lock/disabled edits, generic errors and no automatic retry preserve user review. Tests cover member access, conflict retry, no stream call and double-submit locking.

## Authenticated assistants / request-template slice (2026-11-07)

Custom assistants default on for all signed-in users, with private-account copy. Keep feature discovery and sticky-disabled outage behavior; a live enabled response must override an old cached disabled value. Operator opt-out still hides the link and gates direct navigation. Enabling management is not model readiness.

`RequestDebugger` exports a parameterized template from the current edited spec/headers through the authenticated no-store API. Download only structural configuration; never include raw values in filenames, browser persistence or generated templates. Explicitly label origin/header names as retained metadata and the artifact as non-executable, non-evidence, non-persisted configuration. Export must not call `/send`, consume send consent or claim success. Tests: `agents-feature-enabled.spec.ts`, `evaluation-workspace.spec.ts`. See [delivery](../docs/DevPilot_Assistants_Request_Templates.md).

Browser E2E locale cookies must use the Playwright `baseURL` fixture, never a hard-coded host, so isolated alternate-origin builds exercise the same UI.

## Navigation / shared outbound slice (2026-11-07)

Evaluation pages render the component-tests entry only in WorkspaceNavChatList, not the header shortcut. Preserve new-chat on conversation pages. WorkspaceSidebar closes the mobile drawer on pathname changes; keep the route-change regression. Custom assistants appear only when the operator feature is enabled and discovery is no longer pending; do not bypass backend gates. The gallery explains advisory-only scope. The component page documents shared outbound admission. Desktop/mobile and direct-disabled-route regressions must stay covered. See [scope](../docs/DevPilot_导航与统一出站基线.md).

## Project component/submission registry (2026-11-07)

`ProjectRegistryPanel` is embedded in `/workspace/datasets`, keyed by project; explicit refresh loads safe legacy component candidates, links and datasets. Uses the authenticated no-store evaluationApi and page memory only. Confirm version/data fingerprints before creating immutable inventory-only bindings. No RequestSpec locks, test execution or report evidence. Edits/switches/errors/writes revoke confirmation; busy fieldset/ref lock prevents duplicate mutations. Missing/stale source fails closed on server. E2E: tests/e2e/project-registry.spec.ts. See [inventory design](../docs/DevPilot_项目组件与提测清单.md).

## Project / QA data page (2026-11-07)

`/workspace/datasets` manages owner-only projects and QA versions using core/datasets/types and the existing authenticated/CSRF/no-store evaluationApi. No localStorage, chat or persistent query cache. Source edits revoke attestation; sample edits, version/project switches and failures revoke review consent. Loading Q/reference/source is explicit and separately authorized. Freeze requires persisted revision/hash and self-review, not independent approval or a test verdict. Busy fieldset plus a request lock prevents duplicate mutations; stale lifecycle requests do not repopulate initial state. Errors remain visible; 409 requires reload/review rather than automatic retry. Content is text, never HTML/source retrieval. tests/e2e/datasets.spec.ts covers import/freeze, unavailable service, revoked consent/version conflict and mobile layout. No file upload, data-generation Agent, execution/run linkage or actual result-review tasks yet; non-executable component/submission bindings are documented above.

## Reports slice (2026-11-07)

`/workspace/reports` and `src/core/reports/` provide bilingual manual, unverified report drafts using the authenticated/CSRF-aware fetch wrapper. Template selection pins id+version. Clear previews/downloads after field, locale or template changes; lock edits during generation and discard stale responses. Keep facts out of localStorage, query persistence, URLs and chat; Markdown preview is text, not injected HTML. Downloads use fixed filenames and temporary Blob URLs. The optional report agent panel checks availability without invoking a model. Each request consumes explicit aggregate-metric consent. Advice is plain text and requires a separate inclusion confirmation; field/template/locale edits clear advice, confirmation and downloads. In-flight controls lock and stale responses are discarded. No server persistence, formal approval UI, DOCX/PDF or template editor. Tests live in `tests/unit/core/reports/` and `tests/e2e/reports.spec.ts`; see [report design](../docs/DevPilot_报告模块设计.md).

This file provides guidance to AI coding agents (Claude Code, Codex, and others) when working with the DevPilot frontend. It is the source of truth; the sibling `CLAUDE.md` imports it via `@AGENTS.md`.

## Material and CI calibration (2026-11-07)

Read [the sanitized material analysis](../docs/DevPilot_历史材料分析与设计校准.md) and [the isolated CI guide](../docs/DevPilot_CI修复与隔离开发环境.md).
Keep raw customer files, reference answers, credentials and internal endpoints out of Git and model context. BASELINE/ACCEPTANCE, metric populations and scoring fields in the new designs remain planned, not implemented API capabilities. Do not infer numerical accuracy from output shape or silently default acceptance thresholds.
The restored /[lang]/docs/[[...mdxPath]] route exposes only English/Chinese documentation. Scope Nextra/KaTeX CSS to its layout; localize page maps without adding non-doc application routes. Documentation feedback/edit links target this fork. Do not remove route regressions when simplifying the UI.

## DevPilot Evaluation UX Direction (2026-11-06)

Read [the documentation index](../docs/README.md) and
[the evaluation UI design](../docs/DevPilot_前端交互设计.md).
The component-tests page remains a prototype inside the workbench. cURL debugging,
evaluation scheduling, project drafts/intake and model management now have initial
workspace slices; see the implementation note below for their limits. The full
evaluation lifecycle is not implemented. New work should organize
around projects, submissions, interface debugging, datasets, frozen plans, runs,
a review center, optional script export, reports,
remediation/retests, and reviewed knowledge. Keep the assistant contextual,
separate execution status from acceptance verdict, and never render missing
metrics as zero or completed as PASS. Hide non-core navigation before removing
upstream routes; preserve authentication, artifact access, and legacy history.
Read [debug/export](../docs/DevPilot_接口调试与脚本导出设计.md) and
[human review](../docs/DevPilot_人工复核工作台设计.md). The review center and
inline result review share task state and reusable detail components, but each
view renders only the server-authorized projection for the current actor,
assignment and round. For independent review, the owner must explicitly grant
reference sharing when creating the task, and the assigned reviewer must hold a
valid lease and explicitly open the case before Q/A/reference/source evidence
is returned. The blind policy hides other reviewers' identities, reasons and
decisions; it does not defer an explicitly shared reference to arbitration.
An owner-side self-review grant does not expand an assignment. Keep
component/version, case context and authorized source evidence visible. The
current access contract is
[independent case review](../docs/DevPilot_Independent_Case_Review.md); this
clarifies the 2026-11-06 UX direction below for task-scoped visibility. Never
turn a technical error into PASS via a UI override. Export capability remains
disabled until standalone packaging and semantic-equivalence tests pass.
The I0 core-report contract (2026-11-07) adds pass_rate, not_run, metric sample
counts, check_reasons and assessment_version. They are optional in TypeScript
only because stored legacy reports lack them; never synthesize a primary rate
from legacy auto_pass_rate or imply that old PASS met the new guards.
Host commands in the tables below are shorthand: invoke them through the root
scripts/pnpm.py runner (for example, python scripts/pnpm.py check from repo root).

## Project Overview

DevPilot Frontend is a Next.js 16 web interface for an AI agent system. It communicates with a LangGraph-based backend to provide thread-based AI conversations with streaming responses, artifacts, and a skills/tools system.

**Stack**: Next.js 16, React 19, TypeScript 5.8, Tailwind CSS 4, pnpm 10.26.2. Requires Node.js 22+ and pnpm 10.26.2+.

### Core dependencies

- **LangGraph SDK** (`@langchain/langgraph-sdk` ^1.5.3) — Agent orchestration and streaming
- **LangChain Core** (`@langchain/core` ^1.1.15) — Fundamental AI building blocks
- **TanStack Query** (`@tanstack/react-query` ^5.90.17) — Server state management
- **UI**: Shadcn UI, MagicUI, React Bits, and Vercel AI SDK elements (generated from registries — see Code Style)

## Commands

Production Docker images compile in `builder` and run `node node_modules/next/dist/bin/next start` directly in `/app/frontend`, with explicit host/port and `NODE_ENV=production`. Do not install package managers in the runtime stage or override startup with a compiler. The `dev` target and developer `preview` command remain intentionally separate. `backend/tests/test_frontend_docker_runtime.py` guards the image/Compose contract; local deployment additionally verifies unchanged build ID/manifests across a frontend-only restart.

Both Compose templates now probe the existing unauthenticated loopback `/login` with Node's built-in HTTP client: require exact 200 headers, never follow redirects/read the body, fail quietly on error or a 3-second total deadline. This is only minimal HTTP responsiveness, not hydration, asset, login or model/target acceptance; do not put credentials or a compiler into the probe. `backend/tests/test_compose_service_health.py` pins the actual command and initial nginx startup gates. Applying template changes requires a separately verified container update.

| Command          | Purpose                                           |
| ---------------- | ------------------------------------------------- |
| `pnpm dev`       | Dev server with Turbopack (http://localhost:3000) |
| `pnpm build`     | Production build                                  |
| `pnpm check`     | Lint + type check (run before committing)         |
| `pnpm lint`      | ESLint only                                       |
| `pnpm lint:fix`  | ESLint with auto-fix                              |
| `pnpm format`    | Prettier check (`pnpm format:write` to apply)     |
| `pnpm test`      | Run unit tests with Rstest                        |
| `pnpm test:e2e`  | Run E2E tests with Playwright (Chromium)          |
| `pnpm typecheck` | TypeScript type check (`tsc --noEmit`)            |
| `pnpm start`     | Start production server                           |

Unit tests live under `tests/unit/` and mirror the `src/` layout (e.g., `tests/unit/core/api/stream-mode.test.ts` tests `src/core/api/stream-mode.ts`). Powered by Rstest; import source modules via the `@/` path alias.

Rstest runs them as two projects (`rstest.config.ts`). `*.test.ts` / `*.test.tsx` run in a plain **node** environment — that is nearly the whole suite, and it is the default for anything that is pure logic. `*.dom.test.ts` / `*.dom.test.tsx` run in **happy-dom**, for tests that need a document: hooks driven through `renderHook` from `@testing-library/react`, and components. Keep the split — a DOM environment costs roughly 3x the runtime of the node suite, so tests that do not render should not opt into it. A hook whose behavior only exists under real React (effect ordering, cleanup on unmount, re-render on store change) belongs in a `.dom.test.*` file rather than a node test that mocks `react` itself.

E2E tests live under `tests/e2e/` and use Playwright with Chromium. They mock all backend APIs via `page.route()` network interception and test real page interactions (navigation, chat input, streaming responses). Config: `playwright.config.ts`.

## Architecture

```
Frontend (Next.js) ──▶ LangGraph SDK ──▶ LangGraph Backend (lead_agent)
                                              ├── Sub-Agents
                                              └── Tools & Skills
```

The frontend is a stateful chat application. Users create **threads** (conversations), send messages, set thread-scoped `/goal` completion conditions, and receive streamed AI responses. The backend orchestrates agents that can produce **artifacts** (files/code), **todos**, and goal state updates.

### Source Layout (`src/`)

- **`app/`** — Next.js App Router. Routes include `/` (landing), `/showcase/[thread_id]` (allowlisted public read-only demos), `/workspace/chats/[thread_id]` (authenticated chat), `/workspace/agents/[agent_name]` and `/workspace/agents/new` (custom agents), `/blog/…`, the `(auth)/{login,setup,auth/callback}` flow, `/[lang]/docs/…`, and `/api/…` route handlers (e.g. `/api/memory`).
- **`components/`** — React components:
  - `ui/` — Shadcn UI primitives (auto-generated, ESLint-ignored)
  - `ai-elements/` — Vercel AI SDK elements (auto-generated, ESLint-ignored)
  - `workspace/` — Chat page components (messages, artifacts, settings)
  - `landing/` — Landing page sections
  - `docs/` — Docs / MDX rendering components
- **`core/`** — Business logic, the heart of the app. Domains include `threads/` (creation, streaming, state), `api/` (LangGraph client singleton), `agents/` (custom agents), `auth/` (authentication), `artifacts/`, `channels/` (IM connections), `integrations/` (managed third-party integration status/install clients such as Lark CLI), `i18n/` (en-US, zh-CN), `settings/`, `memory/`, `skills/`, `messages/`, `mcp/`, `models/`, `input-polish/` (pre-send draft rewrite API), `voice-input/` (browser speech-recognition helpers), `suggestions/`, `tasks/`, `todos/`, `tools/`, `workspace-changes/` (run-scoped changed-file summaries and diff fetching), `config/`, `notification/`, `blog/`, plus rendering helpers (`rehype/`, `streamdown/`) and `utils/`.
- **`hooks/`** — Shared React hooks
- **`lib/`** — Utilities (`cn()` from clsx + tailwind-merge)
- **`content/`** — MDX content (blog posts, docs) rendered by the app
- **`styles/`** — Global CSS with Tailwind v4 `@import` syntax and CSS variables for theming
- **`typings/`** — Ambient TypeScript declarations
- Root files: `env.js` (env validation), `mdx-components.ts` (MDX component map)

### Data Flow

1. Optional composer helpers such as `core/input-polish` can rewrite the local draft before submission, and `core/voice-input` can transcribe browser microphone input into that same local draft; confirmed user input then flows to thread hooks (`core/threads/hooks.ts`) → LangGraph SDK streaming
2. Stream events update thread state (messages, artifacts, todos, goal). The main thread stream uses the LangGraph SDK's `throttle: true` mode so updates received in the same macrotask coalesce before React is notified; do not replace it with a numeric delay without validating the SDK's trailing-debounce behavior on a continuous stream.
   File-tool artifact auto-open work must run in an effect with timer cleanup; never schedule timers while rendering streamed `write_file` or `str_replace` updates.
   `ThreadState.artifacts` remains the authoritative artifact list. The artifacts provider persists only thread-scoped panel UI state (`open`, selected path, and a refresh bootstrap cache) in session storage; an initial empty stream value must not overwrite that restored state before history finishes loading.
   Formal artifact content is refreshed once when the run finishes; transient `write-file:` previews remain message-driven.
   The detail view exposes explicit editing only for an already-opened formal UTF-8 text artifact under `/mnt/user-data/outputs`. Drafts stay in provider memory until Save so switching right-side panels cannot discard them, render in Markdown/HTML preview, and are protected from remote refreshes by the loaded SHA-256 revision. Saving is disabled during an active run; a changed revision preserves the draft and surfaces a conflict instead of overwriting agent output.
   Regular artifact text loads request at most the first 1 MiB through an HTTP
   byte range. A truncated preview must stay lightweight and expose an explicit
   full-file action; do not mount CodeMirror for that artifact until the user
   requests and receives the complete content. The Gateway retains range
   ownership and returns 206/416 through `FileResponse`.
3. `useThreadHistory` loads persisted conversation pages from `GET /api/threads/{id}/messages/page`, preserving the backend's thread-global event `seq`; rendering overlays checkpoint/live copies at their matching canonical identities (a summarized checkpoint may contain a protected early input plus a recent tail). Context-compaction rescue diffs every retained visible identity rather than slicing at the first anchor, and keeps a run-scoped ledger of committed visible messages so replacement updates and repeated rolling checkpoint windows cannot erase an already displayed step. The resolver suppresses checkpoint/transient prefixes whose canonical position is still behind an unloaded cursor page instead of collapsing that unknown gap before a recent anchor, then adds optimistic messages without timestamp re-sorting. History invalidation preserves already-loaded pages so their established ordering positions are not discarded. Dynamic context re-keys the submitted user message from `X` to `X__user`; UI identity matching normalizes that reserved suffix only for human messages so the submitted frame and checkpoint replacement remain one visible turn. A locally submitted turn also records its pre-submit identity baseline: if `messages-tuple` publishes new AI/tool steps before `values` publishes that turn's human message, render ordering moves only those non-baseline visible steps behind the new human while leaving history, hidden controls, and reconnected runs untouched. Keep that local order anchor through finish, stop, and stream error because the SDK's settled frame can retain transient event order; replace it on the next local submit and clear it on thread switch or replay-gap recovery.
4. Stop actions call the LangGraph SDK stream stop path; `core/threads/hooks.ts` invalidates current-thread, thread-history, token-usage, and sidebar/search caches immediately and schedules one follow-up refetch because SDK stop may finish via abort + fire-and-forget cancel before backend title finalization commits
5. TanStack Query manages server state; localStorage stores user settings. The
   Settings > Tools MCP switch calls the targeted `PATCH /api/mcp/config`
   mutation, disables switches until that mutation's success refetch completes,
   displays the backend error `detail` through a toast, and invalidates
   `["mcpConfig"]` only after success.
   Settings > Integrations uses a local generation only to suppress stale React
   callbacks; server-issued Lark flow generations must be passed through every
   config/auth completion and across switch-or-register to authorization chains
   so backend cross-tab ordering remains authoritative.
6. Components subscribe to thread state and render updates

The chat header's context-window control is intentionally persistent: while `context_usage` is unavailable, `ContextUsageBadge` renders a gauge placeholder rather than unmounting; once data arrives, the same position shows the percentage. `useThreadTokenUsage` retains placeholder data only when the response `thread_id` still matches the active route, so same-thread refetches do not flicker and cross-thread navigation never displays the previous chat's usage.

Run duration is run-scoped UI metadata even though the compatibility field `additional_kwargs.turn_duration` is repeated on historical AI messages. `core/messages/run-duration.ts` folds those copies into one display anchored after the run's last visible message group. `MessageList` owns the temporary client-side duration for a just-completed live turn until authoritative history arrives. The duration is total run wall-clock time, not per-message reasoning time; reasoning disclosure and run activity/duration are rendered separately.

The workspace-change card follows the same rule: it is resolved from `(threadId, runId)` alone, so every AI message of a run would render an identical copy. A run ends in more than one terminal assistant bubble whenever the model emits answer text that never gains a tool call, so `core/messages/workspace-change-anchor.ts` picks the run's last assistant bubble and `MessageListItem` renders the badge only for that anchor (#4555). Any future run-scoped display belongs in the same place — do not hang one off every message. The two anchor helpers deliberately differ in which group types they accept as a run's last position, because an anchor is only useful where the display is actually rendered: run duration is emitted by `MessageList` around every group, so it accepts any type, while the workspace-change card comes from `MessageListItem` and so restricts to `assistant`. Keep a new helper's candidate set matched to its own render site rather than unifying them.

Composer drafts are tab-scoped browser state. `core/threads/composer-draft.ts` stores only text plus the selected slash-skill name in `sessionStorage`, keyed by user, agent, and logical conversation scope. New-chat pages pass the stable scope `"new"` because their runtime `threadId` is a fresh UUID on every reload; established conversations use their real thread ID. `InputBox` waits for enabled skills before restoring a skill chip, degrades a missing/disabled skill back to editable slash text, and clears the stored draft through `SendMessageOptions.onSent` only after the send passes the in-flight guard. Attachments, sidecar quotes, voice state, and polish undo state are not persisted.

Auth UI note: the login page's "keep me signed in" option submits only `remember_me` to the Gateway and may persist only the email address through `core/auth/remember-login.ts`. Passwords and tokens must never be stored in frontend storage; the `HttpOnly access_token` and readable `csrf_token` cookies remain Gateway-owned.

`/goal` and `/compact` are built-in composer commands, not skill activations. `src/components/workspace/input-box.tsx` intercepts `/goal`, `/goal clear`, and `/goal <condition>` before normal chat submission, calling Gateway `GET/PUT/DELETE /api/threads/{thread_id}/goal`. Setting `/goal <condition>` also submits the condition text as the next user task so the agent starts running immediately; status and clear do not start a run. Goal and compact requests are tied to the current `threadId` with an `AbortController`, so switching threads or unmounting the composer aborts in-flight requests and stale responses cannot update the new thread's composer state. The chat pages render `GoalStatus` above the composer from `AgentThreadState.goal`, with local optimistic state until the next stream `values` update arrives. `/compact` calls `POST /api/threads/{thread_id}/compact` to summarize older active context while leaving the full visible chat history intact; it is skipped on new/empty threads and blocked server-side while a run is in flight. Thread rename uses the same serialized state-write route; the rename dialog stays open and surfaces the server error when an active run returns 409.

The `/` skill list stays reachable after a skill is selected: typing `/` in the editable text beside the chip reopens it, and picking an entry swaps the chip rather than adding a second one, because the wire format carries exactly one leading `/skill`. That list offers skills only while a chip is selected — a builtin command owns the whole composer line, so `/goal` behind a selected skill would submit as chat text instead of running the command. The trigger itself is unchanged: a slash only opens the list at the start of the input (`getLeadingSlashSkillQuery`), pinned by `tests/e2e/chat.spec.ts`.

Human input requests are a structured message protocol layered on normal chat history. The backend writes request payloads to `ToolMessage.artifact.human_input`, `src/core/messages/human-input.ts` owns the runtime validators/types, and `src/components/workspace/messages/human-input-card.tsx` renders the reusable card. The protocol is versioned on the request side only: v1 covers `free_text` / `choice_with_other`, and v2 adds `form` (typed fields — text/textarea/number/select/multi_select/checkbox/date — with required-field validation in the card). Replies deliberately stay on the v1 response protocol: the form card submits a `response_kind: "text"` reply whose value is the human-readable summary plus one JSON block keyed by stable field names (`buildHumanInputFormSubmissionValue` — the readable part alone is ambiguous because labels/values may contain the separators), so the model can reconstruct the submitted mapping without a structured response kind. The validators reject unknown versions/modes (and field names colliding with JS `Object.prototype` members) so future protocol bumps degrade to the plain-text ToolMessage fallback rather than rendering a broken card. Form values are read through own-property access only (`readHumanInputFormValue`); select fields stay controlled from their empty-string placeholder state through selection; checkbox fields are native `<input type="checkbox">` controls seeded to an explicit `false` (`buildInitialHumanInputFormValues`) so an untouched checkbox submits as "no" while a `required` checkbox keeps must-agree semantics (no HTML `required` attribute — native constraint validation would intercept the custom submit path), and form controls carry label/`htmlFor`, `aria-required` plus a visually-hidden localized "required" marker, and `aria-invalid`/error associations whose error node stays mounted while any field is still invalid. Composer-bypass closure: `deriveHumanInputThreadState` treats a visible plain human message as answering the latest unanswered request opened before it (only the latest — nothing guarantees a single outstanding request across runs, and closing all would silently swallow older decisions; an older request left open simply becomes the active card again). This lets current users bypass a structured form through the normal composer and preserves compatibility with old v1-only frontends that degrade a v2 request to plain text. `MessageList` owns answered/latest/pending state for visible cards, but derives answered responses from raw `thread.messages` because replies are hidden; pending cards clear when the hidden reply appears, when dispatch is dropped, or when a new `thread.error` reports an async stream failure. Page-level card submit callbacks must send a normal human message and put `hide_from_ui: true` plus the response payload in the fourth `sendMessage(..., options)` argument as `options.additionalKwargs`; the third argument remains run context such as `{ agent_name }`. Composer entry points remain enabled while a human-input request is open; a normal visible message intentionally bypasses the card and starts the next run without structured response metadata.

Tool-calling AI messages can contain user-visible text as well as `tool_calls`. `core/messages/utils.ts` keeps these turns in an `assistant:processing` group, and `components/workspace/messages/message-group.tsx` must render the visible text as a processing step instead of treating the message as only tool metadata. This preserves provider text such as error explanations or "trying another approach" notes during tool-heavy runs.
While the current turn is still loading, a content-only AI message after the latest visible human input also stays in that processing group until the turn settles: a provider may append tool-call chunks to the same message later, and classifying it as a final assistant bubble too early makes the text jump into the steps panel. `MessageGroup` therefore renders processing text even before the first tool call arrives.
The same rule applies after an earlier tool call: a later content-only AI message remains visible after the current last tool-call step while streaming, because that message may itself gain another tool call before the turn settles.
Because the same message is rendered by two different components over its lifetime, reasoning must sit above the answer text in both. `MessageListItem` paints the settled bubble's `<Reasoning>` disclosure above its content, so `MessageGroup` puts the trailing reasoning disclosure above the assistant text that follows it and `convertToSteps` emits a message's reasoning step before its content step — otherwise the two swap places the instant the turn settles (#4576). Assistant text emitted _before_ that reasoning keeps its earlier position; only the answer the reasoning produced moves below it.

Edit-and-rerun is deliberately latest-turn-only. `core/messages/utils.ts::getLatestEditableTurn()` exposes a human turn only when the transcript is idle and the most recent visible turn ends in a terminal assistant message. `core/threads/hooks.ts::editAndRegenerateMessage()` calls `POST /api/threads/{id}/runs/edit-regenerate/prepare`, submits the returned replacement message/checkpoint/metadata through the same LangGraph stream path as regenerate, optimistically hides the superseded message ids, and clears the optimistic replacement once the persisted replacement arrives.

`MessageGroup` builds its tool-result and browser-preview lookups once per processing group before converting messages to steps. The lookup preserves the first non-empty result and first screenshot-bearing browser view for each tool-call ID, matching the streamed-message display semantics without repeatedly scanning the full group for every tool call.

### Key Patterns

- **Server Components by default**, `"use client"` only for interactive components
- **Static root boundary** — `src/app/layout.tsx` must not read cookies or import
  chat-only KaTeX/Streamdown styles. Auth and workspace layouts own the cookie-derived
  locale provider; docs derive locale from their route, and blog owns its preference
  cookie. Public server routes load one dictionary at a time through
  `core/i18n/translations.ts`; the interactive auth/workspace client provider owns both
  formatter-bearing dictionaries because functions cannot cross the RSC boundary.
  Keep public `/` static and keep rich-content CSS on the routes that render it.
- **Thread hooks** (`useThreadStream`, `useSubmitThread`, `useThreads`) are the primary API interface
- **Thread routes** — construct Web UI chat paths through `core/threads/utils.ts::pathOfThread()`, which percent-encodes both custom agent names and thread IDs before inserting them into route segments
- **LangGraph client** is a singleton obtained via `getAPIClient()` in `core/api/`
- **Run stream options** are sanitized by `core/api/stream-mode.ts`: the Gateway-supported set is `values`, `messages-tuple`, `updates`, `debug`, `tasks`, `checkpoints`, and `custom`; any request containing an unsupported mode throws before HTTP instead of being partially forwarded or silently defaulting to `values`. `streamResumable` is retained by thread hooks only for SDK-side reconnect bookkeeping but stripped before the HTTP request because the Gateway does not accept that request option; actual replay uses the SSE `Last-Event-ID` cursor. Keep this boundary aligned with the backend request schema; `messages` and `events` are not supported and must not be forwarded.
- **SSE replay gaps** are handled in `core/api/api-client.ts`, which wraps both initial and joined run streams because the upstream SDK ignores unknown event names. An id-less backend `gap` control frame clears stale reconnect metadata, emits an internal `stream_replay_gap` custom event, reloads durable thread values, and rejoins after the server-provided retained tail, with up to five recovery rejoins after the original stream (six total stream calls on an all-gap exhaustion path). The wrapper remains a lazy async iterable because the SDK consumes it with `for await`. `core/threads/hooks.ts` clears optimistic/transient/subtask state, invalidates durable history caches, and shows the localized recovery warning; never let a gap fall through as a normal stream finish or cancel the still-running backend run.
- **Streaming Markdown rendering** is owned by `core/streamdown`: Streamdown's `animated` / `isAnimating` API handles incremental word animation, while the shared `streamdownRenderingPlugins` config registers the named code-highlighting and Mermaid plugins required by Streamdown 2.5. Keep wrappers and derived configs wired to that shared object; do not reintroduce a rehype plugin that wraps every word, because reparsing a growing block remounts old words and replays their animation.
- Citation links in message and artifact Markdown must derive their `citation:` label from the full `ReactNode` children tree, since Streamdown may provide element or array children during streaming rather than a plain string.
- **Environment validation** uses `@t3-oss/env-nextjs` with Zod schemas (`src/env.js`). Skip with `SKIP_ENV_VALIDATION=1`
- **Subtask step history and runtime metadata** (`core/tasks/`) — the subtask card shows a subagent's full step timeline (#3779): its assistant reasoning turns interleaved with the tools it ran. `Subtask.steps[]` is accumulated live from `task_running` events (appended via `mergeSteps`, not overwritten) and backfilled on expand for historical runs by `fetchSubtaskSteps`, which pages the events endpoint scoped to one task (GET `/runs/{runId}/events?event_types=subagent.step&task_id=…&after_seq=…`) until a short page, so the run-wide limit can't truncate the timeline. `task_started` carries the effective `model_name`; `task_running` carries a cumulative usage snapshot after each completed LLM call. `core/tasks/lifecycle.ts` normalizes these additive events, and `computeNextSubtask` keeps the largest cumulative total so replayed or late SSE frames cannot double-count or roll the folded card backward. Terminal ToolMessage metadata (`subagent_model_name` / `subagent_token_usage`) restores the same values from normal history after reload; no per-card event fetch is needed. `core/tasks/steps.ts` is the pure step model: `messageToStep` (live), `eventsToSteps` (reload), `mergeSteps` (dedup by `message_index`), and `stepsForDisplay` (what the card renders — keeps tool steps + AI steps with text, drops the trailing final-answer AI step when completed since it's shown as `result`). `core/tasks/context.tsx`'s `useUpdateSubtask` applies updates against a `tasksRef` mirroring the latest state (not a closure snapshot), so a late-resolving `fetchSubtaskSteps` backfill merges into current state instead of clobbering SSE steps or sibling subtasks that arrived meanwhile. The owning `run_id` is carried onto history content messages in `buildVisibleHistoryMessages` so the card can resolve the events endpoint.

### Interaction Ownership

- `src/app/workspace/chats/[thread_id]/page.tsx` owns composer busy-state wiring.
- `src/app/workspace/chats/[thread_id]/page.tsx` owns branch-from-turn submission and navigation; sidecar `MessageList` instances do not receive the branch action.
- `src/app/workspace/chats/[thread_id]/page.tsx` and `src/app/workspace/agents/[agent_name]/chats/[thread_id]/page.tsx` own edit-and-rerun submission wiring because the page must preserve normal/custom-agent run context; `MessageList` only detects the latest editable user turn and renders the inline editor.
- `src/app/workspace/chats/[thread_id]/page.tsx` gates the Workspace Browser trigger and browser right panel on `/api/features -> browser_control.enabled`; `src/app/workspace/agents/[agent_name]/chats/[thread_id]/page.tsx` applies the same capability gate and additionally requires the Custom Agent's tool groups to be unrestricted or include `browser`. Default/failed feature discovery hides the browser control so optional backend installs do not show a dead Live socket.
- `src/app/workspace/chats/[thread_id]/page.tsx` and `src/app/workspace/agents/[agent_name]/chats/[thread_id]/page.tsx` own active-goal display state for their composer overlays.
- `src/components/workspace/messages/message-list.tsx` owns human-input card answered/latest/pending gating; entry pages only translate a submitted card response into `sendMessage` calls.
- `src/components/workspace/browser-view/browser-view-panel.tsx` forwards each physical pointer click as one `click` input; do not also emit `down`/`up` for the same gesture because the remote Playwright click would run twice.
- `src/components/workspace/browser-view/use-browser-stream.ts` requests binary JPEG
  frames with `frame_format=binary`; status, URL, tabs, and navigation rejection
  messages remain JSON. `LatestBrowserFrameBuffer` keeps only the newest pending
  frame, publishes through `useSyncExternalStore` at most once per animation
  frame, and owns object-URL revocation. Keep the Gateway's legacy JSON/base64
  frame path for older clients.
- `src/core/threads/hooks.ts` owns pre-submit upload state and thread submission.
- `src/components/workspace/chats/chat-box.tsx` owns the desktop right-panel layout, and **all three** right panels (artifacts, sidecar, browser) share one `ResizablePanelGroup` — do not fork a non-resizable branch per panel kind, which is how the artifacts divider silently lost its drag handle (#4465). Open/close is `collapse()` / `resize()` on the side panel's imperative handle, not conditional rendering, so the width can animate. Three constraints hold that together: the size transition is applied from the group as `[&>[data-panel]]:transition-[flex-grow]` because the sized flex item is the library's own `[data-panel]` element rather than the child `className` lands on; it is applied only while an open/close is in flight, so a drag is not interpolated frame by frame; and during the animation the panel content is held at its final width in `cqw` and clipped, because a reflowing message list re-runs its scroll-to-bottom (pinned by `tests/e2e/sidecar-chat.spec.ts`'s no-animated-scroll test) and a re-wrapping composer changes which responsive labels it shows. Because the panel is `collapsible`, the library can also collapse it to `0%` on its own when a drag crosses `minSize`, without going through the state that owns it. `onResize` records the last positive size while the pointer moves, but the owning `sidecar` / `browserView` / `artifactsOpen` state must only mirror a final `0%` layout from `onLayoutChanged`, after pointer release; closing on the first `0%` resize frame breaks a continuous drag that reaches the edge and then reverses before release.

## Code Style

- **Imports**: Enforced ordering (builtin → external → internal → parent → sibling), alphabetized, newlines between groups. Use inline type imports: `import { type Foo }`.
- **Unused variables**: Prefix with `_`.
- **Class names**: Use `cn()` from `@/lib/utils` for conditional Tailwind classes.
- **Path alias**: `@/*` maps to `src/*`.
- **Components**: `ui/` and `ai-elements/` are generated from registries (Shadcn, MagicUI, React Bits, Vercel AI SDK) — don't manually edit these.

## Environment

Backend API URLs are optional; an nginx proxy is used by default:

```
NEXT_PUBLIC_BACKEND_BASE_URL=http://localhost:8001
NEXT_PUBLIC_LANGGRAPH_BASE_URL=http://localhost:8001/api
```

Leave these unset for the standard `make dev` / Docker flow, where nginx serves the public `/api/langgraph/*` prefix and rewrites it to Gateway's native `/api/*` routes.

To reach a dev server on anything other than localhost — a LAN address, or a proxied hostname — list the host in `DEER_FLOW_DEV_ALLOWED_ORIGINS` (comma-separated; a full URL is reduced to its host). It feeds Next's `allowedDevOrigins`, which gates `/_next/*`, fonts, and HMR. Without it those requests get a 403 and the page renders server-side but never hydrates, so nothing on it — including the login form — responds. Development only; production builds ignore it.

## Resources

- [LangGraph Documentation](https://langchain-ai.github.io/langgraph/)
- [LangChain Core Concepts](https://js.langchain.com/docs/concepts)
- [TanStack Query Documentation](https://tanstack.com/query/latest)
- [Next.js App Router](https://nextjs.org/docs/app)

## Contributing

When adding features:

1. Follow the established `src/` structure
2. Add TypeScript types and proper error handling
3. Write unit tests under `tests/unit/` (`pnpm test`) and E2E tests under `tests/e2e/` (`pnpm test:e2e`)
4. Run `pnpm check` and `pnpm format` before committing. The check command covers lint/types, not the separate CI formatting gate (which also checks Markdown).
5. Update this `AGENTS.md` when architecture, commands, or conventions change

Route asset budgets are enforced with `pnpm perf:check`. The command measures
`/login` from a normal production build, then builds in static-demo mode for the
fixture-backed workspace routes. It starts the production server on temporary local
ports, measures the unique JavaScript and CSS files referenced by representative
routes, writes the detailed result to `.next/performance-results.json`, and compares
totals with `performance-budgets.json`. Fix route ownership or split points when a
budget fails; do not raise a ceiling without documenting and reviewing the measured
regression.

## DevPilot evaluation workspace (2026-11-07)

User-facing branding is DevPilot; preserve upstream attribution and compatibility/storage keys. Primary scheduled navigation now points to `/workspace/evaluation-schedules`; the generic scheduled-chat page remains only for compatibility. `/workspace/models` manages administrator model catalog and role assignments. `core/evaluation/api.ts` must use the existing authenticated/CSRF fetcher with no-store. `RequestDebugger` keeps credentials in page memory, clears imports, requires explicit sending consent, and renders response text rather than HTML. `ProjectReportPanel` stages independent multi-component snapshots and explicit model field confirmation; no model output may overwrite measured metrics. Snapshots survive form edits by design, not page navigation; remove/restage when correcting them. Templates are pinned by ID/version, and project generation invalidates on snapshot/template edits. `tests/e2e/evaluation-workspace.spec.ts` covers debugger, model roles, multi-component confirmation and schedules; API wrapper tests live in `tests/unit/core/evaluation/`. See the delivery document for limitations, including no full Postman, DOCX, persistent report store or durable evaluation queue.

## Connection profiles and multi-turn intake (2026-11-07)

Managed model protocols are allowlisted OpenAI Chat, OpenAI Responses, Anthropic Messages and Gemini Developer API; keep the old openai_compatible wire ID. Only controlled ModelParameters are API-writable. Never copy credentials on duplication; endpoint/protocol changes require new credentials or explicit clear_credential. Preserve catalog_from_env/catalog_signature/overlay_models integration and role precedence. Responses uses store=false; Gemini explicitly disables Vertex mode.

Provider model IDs remain manually editable for custom relays. The model directory request is a separate admin-only action requiring fresh consent; never fetch on mount, profile save, or protocol/endpoint change. Keep the gateway as the only request origin, use the explicit auth-header flow, clear fetched options when provider/endpoint/key changes, and retain the custom-ID path when the provider has no compatible directory. Cover authorization, selection and manual override with synthetic browser/API tests only.

The model page's cURL import is a bounded browser-only parser. It may extract allowlisted protocol, endpoint, model ID and credential fields, but must never execute the command or send the raw command to Gateway. It may report a one-shot `-k`/`--insecure` marker without changing model TLS policy. If a copied JSON body is invalid only because of backslash-newline continuations or copied HTML-space indentation entities, normalize those narrowly, disclose the normalization and require preview review; do not evaluate the shell. Treat a whole-token POSIX `$NAME` / `${NAME}`, PowerShell `$env:NAME`, or cmd `%NAME%` credential reference as absent without expansion; accept only the documented safe line-continuation forms, and reject other shell syntax and unsupported options without echoing input. A keyless OpenAI-compatible profile must remain keyless through save and runtime configuration; Anthropic/Gemini require a credential.
For cURL TLS flags, recognize `-k`/`--insecure` as import metadata rather than a model setting. The interface debugger must show the certificate-validation risk and require a separate per-send confirmation in addition to normal send consent. The backend applies it only to that one send; never persist it in profiles, request versions or templates. Preserve target allowlist/DNS pinning, no proxies/redirects, and never execute the pasted shell command.

Report intake accepts bounded client-held message/proposal turns, not arbitrary roles: at most 10 rounds, current message 4000 characters, serialized context 24000 characters. Require fresh consent per round; suggestions are unverified and cannot update metrics. No memory/store/tools/persistent conversation. /workspace defaults to /workspace/evaluations; chat remains a secondary compatible route. Keep inventory counts distinct from acceptance statistics and label unfinished capabilities honestly. See the implementation matrix in docs for the remaining lifecycle gaps.

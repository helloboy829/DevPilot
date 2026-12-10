# DAT-03A 候选构建 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在项目外安全持久化可追溯的逐组件输入/reference 候选及确定性质量报告，交付 owner-scoped 的候选构建与浏览能力。

**Architecture:** 候选表和加密 artifact store 与 `evaluation_datasets`/`evaluation_samples`/`evaluation_references` 隔离；owner-scoped App API 使用追加修订、确定性质量报告和 operation receipt。此计划只实现 DAT-03A，DAT-03B 的目标映射、审核、归档和冻结必须等 DAT-02 reference 版本/hash 合同具备后另立获批计划；不实现 Agent/provider 调用。

**Tech Stack:** Python 3.12、FastAPI、Pydantic、SQLAlchemy Core、Alembic、PostgreSQL/SQLite migration parity、AES-GCM (`cryptography`)、pytest/pytest-asyncio、Next.js/React/TypeScript、现有 `scripts/pnpm.py` 前端命令。

**Spec:** [`docs/superpowers/specs/2026-12-09-dat03-candidate-review-archive-design.md`](../specs/2026-12-09-dat03-candidate-review-archive-design.md)

## Global Constraints

- 候选与正式 dataset/reference 分离；候选正文在正式归档前必须加密存储。
- 输入候选与 reference 候选使用不同类型、不同校验规则和独立修订；reference 可缺省，不能从输入自动推定。
- 第一版实现确定性转换、人工整理及候选持久化；不调用真实模型/provider，不以内部 Agent 绕过用户接口。
- 质量报告 `pass` 只表示规则通过，不是人工批准、正式数据质量批准或评测验收。
- 组件清单总数是处理分母；失败、待审或排除项不得静默丢弃。
- 一个材料批次最终只能归档到一个项目；目标项目/组件必须显式选择，不能按名称猜测或后台自动创建项目。
- 旧 Dataset、Plan、Run API/schema 和已记录 hash 保持向后兼容；不重写旧记录或冻结数据。
- 归档/冻结未知写结果只通过同一个稳定 operation ID 的 GET-only 回执对账，不重放 POST。
- Provider、模型目标、部署、生产数据写入均不在本计划授权范围内。

---

## 实施前硬门槛

当前 `docs/DevPilot_实现进度与下一步.md` 的 DAT-02 条目指出：当前 `dataset_hash()` 将 `expected` 纳入整体 hash，reference 没有独立批准状态/修订/hash，冻结快照与计划也没有输入/reference 双快照合同。本计划不实现 DAT-03B，也不得通过直接写 `evaluation_references` 绕开该边界。DAT-03A 完成后，只有 DAT-02 reference 版本/hash 合同已落地或另获用户批准的独立合同后，才启动 DAT-03B 设计与计划。

开始 DAT-03B 前：

1. 重新读取 `docs/DevPilot_实现进度与下一步.md`、`docs/DevPilot_数据集与指标规范.md` 和当前 `datasets.py`、`repository.py`、`plan_repository.py`；核验 DAT-02 已有可复用实现及其精确 API/hash 契约。
2. 由于当前 DAT-02 合同尚未提供输入/reference 独立修订与冻结接口，本计划范围固定在 DAT-03A；不写归档/冻结代码。后续 DAT-03B 必须先单独写设计/实施计划并获批。
3. 不把本计划当作 DAT-02 设计批准，也不为打通 DAT-03 而降低 reference 审批/授权要求。

## 文件与边界地图

| 文件 | 责任 |
| --- | --- |
| `backend/app/evaluation/tables.py` | 新增候选版本、质量报告和一次性内容读取回执的 SQLAlchemy Core 表定义；候选正文只存加密 artifact 元数据。 |
| `backend/app/evaluation/migrations/versions/eval_0032_material_candidates.py` | DAT-03A 候选/质量/一次性回执 schema 的追加迁移；升级/降级不得改写既有数据。 |
| `backend/app/evaluation/migrations/versions/eval_0033_material_candidate_operation_registry.py` | 跨 candidate-create/content-open operation UUID 的共享唯一注册表；事务触发器回填旧回执并原子拒绝跨类型复用。 |
| `backend/app/evaluation/material_candidate_store.py` | AES-GCM 加密、AAD 绑定、完整性校验、原子发布、生成 ID 路径及 bounded read。 |
| `backend/app/evaluation/material_candidates.py` | 严格 DTO、候选 hash、来源绑定、确定性质量规则与报告 DTO。 |
| `backend/app/evaluation/material_candidate_repository.py` | 批次/组件 owner-scoped 查询、追加候选修订、质量报告、operation receipt 和并发 revision 检查。 |
| `backend/app/gateway/routers/evaluation_candidates.py` | 候选构建、metadata 查询、显式正文打开、质量检查及原 operation receipt 路由。 |
| `docs/DevPilot_部署与运维设计.md` | 记录新候选 artifact root/key 环境变量名称与密钥保管要求，不写实际密钥。 |
| `backend/app/gateway/deps.py`, `backend/app/gateway/app.py` | 配置候选加密 store 和注册新路由；缺少 key/root 时保持失败关闭，不静默停用保护。 |
| `backend/tests/test_material_candidate_store.py`, `test_material_candidate_store_config.py`, `test_material_candidates.py`, `test_material_candidate_repository.py`, `test_material_candidate_router.py` | 加密、规则、持久化、owner/operation/API 安全回归。 |
| `frontend/src/core/evaluation/material-batches.ts` | 候选、质量报告、显式正文打开及 operation receipt DTO/API。 |
| `frontend/src/app/workspace/material-batches/page.tsx` | 逐组件候选构建/查看/质量检查交互；关闭/切换时清空候选明文。 |
| `frontend/tests/unit/core/evaluation/material-batches.test.ts`, `frontend/tests/e2e/material-batches.spec.ts` | API DTO 与浏览器交互/拒绝路径回归。 |
| `docs/DevPilot_实现进度与下一步.md`, `docs/DevPilot_Delivery_Status.md` | DAT-03A 状态、依赖、实际验证范围与 DAT-03B 未完成边界。 |

---

## DAT-03A：候选版本、加密存储与质量报告

### Task 1: 候选 schema 与可逆迁移

**Files:**
- Modify: `backend/app/evaluation/tables.py`
- Create: `backend/app/evaluation/migrations/versions/eval_0032_material_candidates.py`
- Create in Task 4: `backend/app/evaluation/migrations/versions/eval_0033_material_candidate_operation_registry.py` (shared operation UUID namespace)
- Create: `backend/tests/test_material_candidates_migrations.py`
- Update current-head assertions in these tests only: `backend/tests/test_approval_requests_migrations.py`, `test_candidate_upgrade_recovery.py`, `test_dispatch_journal.py`, `test_evaluation_datasets.py`, `test_evaluation_plans.py`, `test_evaluation_registry.py`, `test_external_qa_quarantine_migrations.py`, `test_formal_approval_migrations.py`, `test_material_intake_migrations.py`, `test_performance_run_ledger_migrations.py`, `test_qa_assessments_migrations.py`, `test_qa_evidence.py`, `test_qa_execution.py`, `test_qa_independent_archives_migrations.py`, `test_qa_report_archives.py`, `test_qa_retests.py`, `test_request_version_repository.py`, and `test_review_tasks_migrations.py`. Preserve explicit downgrade targets.

**Interfaces:**
- 新增 `material_candidate_revisions`：批次/组件/`candidate_kind`/单调 revision、唯一 operation UUID、密文 artifact ID、canonical 加密 payload SHA-256（`content_sha256`）、字节数、key version、来源清单 hash、授权依据、用途、敏感级别、保留期限、actor/time；唯一键 `(batch_id, component_id, candidate_kind, revision)`。
- 新增 `material_quality_reports`：candidate revision、`candidate_content_sha256`（非空复合 FK 始终绑定 revision 的加密 payload `content_sha256`；另一复合 FK 继续绑定 revision/kind/linked-input provenance）、规则版本、报告 hash、`pass|warning|blocked`、不含内容的 issue code 列表、actor/time；唯一键绑定 revision 与 rules version。Task 3 的逻辑 `candidate_hash` 与 payload digest 不同，仅由 repository 纳入并验证 `report_sha256`，不可要求二者相等。新增 `material_candidate_content_receipts`，仅保存已消费的一次性正文 operation UUID 和候选/owner/hash/actor/time，不存正文。
- `candidate_kind` 仅允许 `input` 或 `reference`；复合 FK 约束 batch owner、manifest component 和 reference 所绑定的同批次 input revision。`artifact_id` 是加密 candidate store 生成的 `cand_` + 32 位小写十六进制 ID，不引用上传源文件表；上传源文件映射保存在加密 source-locator manifest 中，并由 repository/API 校验。
- DB 只保存 source-manifest version/hash；完整 locator manifest 必须与 rows 一起存在 AES-GCM ciphertext 中，不得建可存正文的普通 JSON 字段。
- quality report 绑定必须 append-only；SQLite/PostgreSQL migration 都拒绝 UPDATE/DELETE，downgrade 移除对应 trigger/function。
- `eval_0032` 后把现有 current-head 断言更新为 `eval_0032`; Task 4 adds `eval_0033` registry, then all current-head assertions become `eval_0033`. Preserve explicit downgrade targets and historical revision targets.
- 此迁移不改 `evaluation_datasets`、`evaluation_samples`、`evaluation_references` 或旧 hash 字段。

- [x] **Step 1: 先写迁移红测**：Task 1 `eval_0032` 回归断言候选/质量/content receipt 三表和对应 constraints；覆盖 batch-owner mismatch、`cand_<32 lowercase hex>` encrypted-store artifact ID、无 source artifact FK、candidate metadata 无 source-manifest JSON、quality UPDATE/DELETE 拒绝、legacy rows/schema 不变、SQLite metadata parity 和 downgrade/re-upgrade。Task 4 的独立 migration tests 覆盖 `eval_0033` registry/backfill/triggers/cross-kind UUID 约束；current-head 断言更新到 `eval_0033`，显式 downgrade targets 保持原值。
- [x] **Step 2: 运行红测**

Run: `cd backend; uv run --no-sync pytest tests/test_material_candidates_migrations.py -q`
Expected: FAIL，因为新增表和 migration 尚不存在。

- [x] **Step 3: 实现 Core table 与 `eval_0032`**：依赖 `eval_0031`，用复合 owner FK、显式 check/unique/index；用 SQLite triggers 与 PostgreSQL trigger/function 对 quality report 增加 UPDATE/DELETE guards，并在 downgrade 对称删除；普通数据库列只保留 source-manifest version/hash，不写 locator manifest/body。
- [x] **Step 4: 复跑迁移回归**

Run: `cd backend; uv run --no-sync pytest tests/test_material_candidates_migrations.py -q`
Expected: SQLite 可逆升级及 `tables.metadata` parity 通过；PostgreSQL parity 在 `TEST_POSTGRES_URI` 未设置时明确 skip，不得报为已运行。

- [x] **Step 5: 定向格式门禁并提交**

Run: `cd backend; uv run --no-sync ruff check app/evaluation/tables.py app/evaluation/migrations/versions/eval_0032_material_candidates.py tests/test_material_candidates_migrations.py tests/test_candidate_upgrade_recovery.py; uv run --no-sync ruff format --check app/evaluation/tables.py app/evaluation/migrations/versions/eval_0032_material_candidates.py tests/test_material_candidates_migrations.py tests/test_candidate_upgrade_recovery.py`

Commit: `feat(dat03): add candidate revision schema`

### Task 2: AES-GCM 候选 artifact store 与 fail-closed 配置

**Files:**
- Create: `backend/app/evaluation/material_candidate_store.py`
- Create: `backend/tests/test_material_candidate_store.py`
- Create: `backend/tests/test_material_candidate_store_config.py`
- Modify: `backend/app/gateway/deps.py`
- Modify: `docs/DevPilot_部署与运维设计.md`

**Interfaces:**

Store contract: `CandidateArtifactBinding` is a frozen record containing `owner_id`, `batch_id`, `component_id`, `candidate_kind` (`input|reference`) and `revision`. `MaterialCandidateArtifactStore.write(artifact_id, payload, binding)` returns `artifact_id`, `sha256`, `size_bytes` and `key_version`; `read(artifact_id, expected_sha256, expected_size_bytes, binding)` returns authenticated plaintext bytes or raises a non-content-bearing store error. Payload is one bounded canonical JSON document containing candidate rows and the versioned source-locator manifest; the DB stores only manifest version/digest, never that JSON document.

- [x] **Step 1: 写失败安全测试**：AES-GCM round trip；磁盘 ciphertext 不包含输入 UTF-8 bytes；错误 AAD/binding、篡改 tag、错误 size/hash、无效 ID、路径 symlink、缺 key 均失败关闭；同 ID 同内容幂等、同 ID 异内容冲突；写入异常不留下可读半文件。
- [x] **Step 2: 运行红测**

Run: `cd backend; uv run pytest tests/test_material_candidate_store.py -q`
Expected: FAIL，因为 store module 不存在。

- [x] **Step 3: 实现 store**：复用 `qa_artifact_store.py` 的 AESGCM 与 AAD 模式，但使用独立的 `DEVPILOT_MATERIAL_CANDIDATE_DIR` 和 `DEVPILOT_MATERIAL_CANDIDATE_ENCRYPTION_KEY`；AAD 至少绑定 artifact ID、owner、batch、component、kind 和 revision。临时文件原子发布、限制文件权限、拒绝符号链接；数据库仅存密文引用与 hash/size/key version。
- [x] **Step 4: 在启动依赖中构造 store**：遵循现有 `evaluation_material_store` 模式建立 `app.state.evaluation_material_candidate_store`；路径/key 缺失或非法时不创建明文 fallback。测试通过临时 root 和合成 key 注入，不读取私有本机 config。
- [x] **Step 5: 运行回归和格式门禁**

Run: `cd backend; uv run pytest tests/test_material_candidate_store.py tests/test_material_candidate_store_config.py -q; uv run ruff check app/evaluation/material_candidate_store.py app/gateway/deps.py tests/test_material_candidate_store.py tests/test_material_candidate_store_config.py; uv run ruff format --check app/evaluation/material_candidate_store.py app/gateway/deps.py tests/test_material_candidate_store.py tests/test_material_candidate_store_config.py`

预期：列出的测试全通过；候选 store 配置测试使用 monkeypatch 隔离环境变量，不启动完整 Gateway lifespan。

- [x] **Step 6: 文档与提交**：写明仅变量名称、密钥生成方式/保管要求、备份与轮换前提，不写入真实值；运行 `git diff --check` 后提交 `feat(dat03): encrypt candidate artifacts at rest`。

### Task 3: 候选 DTO、hash、确定性质量规则

**Files:**
- Create: `backend/app/evaluation/material_candidates.py`
- Create: `backend/tests/test_material_candidates.py`
- Reuse without changing parser semantics: `backend/app/evaluation/material_parser.py`

**Interfaces:**

```python
class CandidateInputRow(BaseModel):
    sample_id: str
    input: str
    source_ref: str
    slice_tag: str = "default"

class CandidateReferenceRow(BaseModel):
    sample_id: str
    expected: str
    source_ref: str

class CandidateSourceBinding(BaseModel):
    artifact_id: str
    artifact_sha256: str
    parser_version: str
    source_locations: list[dict[str, str | int]]

class CandidateRevisionCreate(BaseModel):
    operation_id: UUID
    candidate_kind: Literal["input", "reference"]
    persist_content: Literal[True]
    authorization_basis: Literal["user_provided", "public_domain", "license", "contract", "explicit_consent"]
    purpose: str
    sensitivity: Literal["public", "internal", "confidential", "restricted"]
    retention_until: datetime
    expected_previous_revision: int
    source_bindings: list[CandidateSourceBinding]
    input_revision_id: str | None = None
    input_revision_hash: str | None = None
    input_rows: list[CandidateInputRow] | None = None
    reference_rows: list[CandidateReferenceRow] | None = None
```

`CandidateIssue` contains a stable issue `code`, optional `sample_id`, and optional `source_ref`; it never contains text. `CandidateQualityReport` is per one immutable candidate revision and contains `status` (`pass|warning|blocked`), `rules_version`, logical `candidate_hash`, `report_hash` and stable ordered issues. The logical `candidate_hash` covers normalized rows/source manifest/rules linkage and is distinct from the full canonical encrypted-payload digest stored as candidate `content_sha256`; `material_quality_reports.candidate_content_sha256` FK binds only to that payload digest, while repository logic folds/verifies the logical candidate hash in `report_hash`. `candidate_hash(kind, rows, source_manifest_hash, *, linked_input_revision_id=None, linked_input_hash=None) -> str` hashes canonical JSON with kind and (for references) the input revision binding. `assess_candidate(kind, rows, *, source_manifest_hash, linked_input_sample_ids=None, linked_input_revision_id=None, linked_input_hash=None, rules_version=CANDIDATE_QUALITY_RULES_VERSION) -> CandidateQualityReport` is a pure function: input checks row/ID/question uniqueness; reference checks unique IDs and membership in the supplied input sample-ID set. Structural invalidity raises one fixed non-content-bearing ValueError; data-quality findings return `blocked`/`warning` issue codes, never source prose. Input and reference reports are computed separately; the function never combines/saves them. `CandidateRevisionCreate` validation enforces exactly one row collection matching `candidate_kind`; reference candidates bind an existing input revision ID/hash and never infer expected text from inputs.

- [x] **Step 1: 写红测**：input assessments reject reference linkage; reference candidate/report hashes change when linked input revision ID or input hash changes. 使用项目已有边界（每批 1–500 行、ID `[A-Za-z0-9_-]{1,80}`、input/expected 最长 10,000 字符、source_ref 最长 500 字符、slice_tag 最长 80 字符）验证 DTO。input/reference 空集合、空/超长正文、非法/重复 ID 和缺失来源 locator 抛不回显正文的稳定错误；重复规范化 input、reference ID 不在已绑定 input ID 集中、reference 重复 ID 返回 `blocked` code。输入候选无 reference 仍可质量评估。固定 rows/order/source/rules/link 时 hash 相同；更换 candidate kind、source manifest hash、linked input revision/hash 或 rules version 时相应 hash/report hash 改变；issue 只含 code/ID/source locator，不含 input/expected 文本。分别调用 input 与 reference quality report，确保不存在合并/隐式联结行为。
- [x] **Step 2: 运行红测**

Run: `cd backend; uv run --no-sync pytest tests/test_material_candidates.py -q`
Expected: FAIL，DTO 和函数尚不存在。

- [x] **Step 3: 实现 strict DTO 与纯函数**：复用 `datasets.py` 的 `MAX_SAMPLES=500`、QASample 长度/ID 边界及 `normalized_question`；输入与 reference revision 独立校验与哈希，reference 检查只接收绑定 input revision 的 sample ID 集，不能读取/推定 expected；issue 顺序稳定、canonical hash 字段排序稳定，报告绑定 candidate hash + rules version，质量 pass 不写/不推断审核状态。
- [x] **Step 4: 运行域测试和格式门禁**

Run: `cd backend; uv run --no-sync pytest tests/test_material_candidates.py tests/test_material_parser.py -q; uv run --no-sync ruff check app/evaluation/material_candidates.py tests/test_material_candidates.py; uv run --no-sync ruff format --check app/evaluation/material_candidates.py tests/test_material_candidates.py`
Expected: 候选测试与现有 parser 回归通过；不得扩宽 parser 的允许格式或返回上限。

- [x] **Step 5: 提交**

Commit: `feat(dat03): validate candidate revisions deterministically`

### Task 4: Repository、来源追踪、追加修订与 quality report

**Files:**
- Create: `backend/app/evaluation/material_candidate_repository.py`
- Create: `backend/app/evaluation/migrations/versions/eval_0033_material_candidate_operation_registry.py`
- Modify: `backend/app/evaluation/tables.py` (shared operation-registry metadata)
- Modify: `backend/tests/test_material_candidate_repository.py`
- Modify: `backend/tests/test_material_candidates_migrations.py`, `backend/tests/test_candidate_upgrade_recovery.py`
- Update migration current-head assertions to `eval_0033`: `test_approval_requests_migrations.py`, `test_dispatch_journal.py`, `test_evaluation_datasets.py`, `test_evaluation_plans.py`, `test_evaluation_registry.py`, `test_external_qa_quarantine_migrations.py`, `test_formal_approval_migrations.py`, `test_material_intake_migrations.py`, `test_performance_run_ledger_migrations.py`, `test_qa_assessments_migrations.py`, `test_qa_evidence.py`, `test_qa_execution.py`, `test_qa_independent_archives_migrations.py`, `test_qa_report_archives.py`, `test_qa_retests.py`, `test_request_version_repository.py`, `test_review_tasks_migrations.py`; preserve historical and downgrade targets.
- Modify: `backend/app/evaluation/material_candidates.py` (metadata/receipt DTOs only)

```python
class MaterialCandidateRepository:
    def __init__(self, session_factory, artifact_store: MaterialCandidateArtifactStore): ...
    async def create_revision(self, owner: str, batch_id: str, component_id: str, payload: CandidateRevisionCreate, *, actor_id: str) -> CandidateRevisionMetadata: ...
    async def list_revisions(self, owner: str, batch_id: str, component_id: str, kind: Literal["input", "reference"]) -> list[CandidateRevisionSummary]: ...
    async def get_revision_metadata(self, owner: str, batch_id: str, revision_id: str) -> CandidateRevisionMetadata: ...
    async def get_content_target(self, owner: str, revision_id: str) -> CandidateContentTarget: ...  # private repository method; never serialize as a public DTO
    async def record_content_open(self, owner: str, revision_id: str, operation_id: UUID, *, actor_id: str) -> CandidateContentReceipt: ...
    async def get_operation_receipt(self, owner: str, operation_id: UUID) -> CandidateOperationReceipt: ...
```

Add `CandidateRevisionMetadata`, `CandidateRevisionSummary`, `CandidateContentReceipt`, and `CandidateOperationReceipt` to `material_candidates.py`; they are strict metadata-only DTOs. Candidate metadata includes IDs/batch/component/kind/revision, operation ID, content hash/size/key version, source-manifest version/digest, authorization basis/purpose/sensitivity/retention, actor/time, linked input revision/hash, and quality report summary. Summary omits encrypted artifact ID/path and all plaintext. `CandidateContentTarget` is an internal owner-scoped projection containing only the artifact ID, batch/component/kind/revision AAD binding, encrypted payload SHA/size and retention deadline; it is never returned by a route or logged. The content route must first commit `record_content_open`, then call this private method and decrypt. `CandidateContentReceipt` returns operation/revision/hash/actor/time only. `CandidateOperationReceipt` has operation kind, candidate revision ID, hash and time; it never returns payload, encryption key, storage path, or source manifest.

**Creation algorithm and transaction boundary:**

1. `CandidateRevisionCreate` is the request payload; canonical plaintext artifact is `{"schema":"material-candidate.v1","candidate_kind":kind,"rows":[...],"source_locator_manifest":{"version":1,"bindings":[...]}}`. The manifest hash is SHA-256 over its canonical UTF-8 JSON. Sort artifact bindings by artifact ID and each location list by canonical JSON before hashing; reject duplicate artifact bindings/locations and source fields outside the source-binding DTO.
2. In a short DB read, require owner-owned open batch, exact component, all explicitly bound source artifacts mapped to that component in the same batch, `status=uploaded`, `parse_status=parsed`, matching artifact SHA/parser version, and `payload.retention_until` timezone-aware/future/no later than any source retention. Candidate `artifact_id` is the generated encrypted-store ID and has no FK to `evaluation_material_artifacts`; the encrypted locator manifest carries the explicit source artifact bindings, which the repository/API validates against those same-batch/component rows. For reference, resolve the exact same-owner/batch/component `input` revision ID+hash, decrypt it outside any DB transaction using its stored AAD binding, and derive its sample-ID set for membership assessment.
3. Compute independent candidate and quality hashes using the validated payload and source manifest; verify the returned hashes agree with all reference bindings and versions. Generate a random `cand_<32 lowercase hex>` artifact ID and next revision=`expected_previous_revision+1`; write encrypted canonical payload outside DB transaction with `CandidateArtifactBinding(owner,batch,component,kind,revision)`.
4. In one short DB transaction, revalidate batch/component/source artifact statuses and retention, recheck current revision equals `expected_previous_revision`, recheck referenced input revision identity/hash, and ensure operation ID is unused; insert candidate metadata + immutable quality report and update component status to existing `candidate` only after successful input candidate persistence. Do not alter `component_count`. If filesystem write/DB commit is uncertain, leave the immutable encrypted artifact in place and use GET-only original operation receipt; never delete/rewrite or auto retry.

The `operation_id` on candidate revision is the candidate-create receipt. `record_content_open` inserts the separate one-shot `material_candidate_content_receipts` row; `eval_0033` triggers atomically reserve either UUID in one `material_candidate_operations` primary-key namespace, including backfilled receipts. Prechecks may return early conflicts but are not the uniqueness guarantee; trigger/registry insertion is the final race-safe invariant. The API route in Task 5 must consume this receipt before decrypting/responding, so a failed/unknown open cannot replay plaintext. DB report `issue_codes` serializes only `CandidateIssue` DTO fields (code/sample ID/source locator), never input/reference text.

- [x] **Step 1: 写红测**：owner 可读自己的 metadata；另一 owner 得统一 not-found；component/batch 错配拒绝；`input` 与 `reference` revision 序列独立；revision 单调追加、不覆盖旧 hash；重复 operation ID 冲突且 GET receipt 只返 metadata（candidate create 与 content-open operation 均覆盖），并以两个并发事务交错复现跨类型 UUID reuse 只有一个获胜；candidate `retention_until` 必须 timezone-aware、在未来且不晚于任何 source artifact retention；并发 `expected_previous_revision` 过期时 conflict；批次清单 `component_count` 保持不变；仅成功写入 input candidate 后把组件状态更新为既有允许值 `candidate`；仓储重新计算的 quality report 与 candidate hash/rules version 必须匹配；调用者不能注入或覆盖报告。
- [x] **Step 2: 运行红测**

Run: `cd backend; uv run pytest tests/test_material_candidate_repository.py -q`
Expected: FAIL，因为 repository module 不存在。

- [x] **Step 3: 实现短读 → 加密写 → 短事务**：按上方 creation algorithm 查询 owner/batch/component/source mappings、retention、parser/hash 和 reference linkage；候选行/locator manifest canonicalize、计算 quality、加密 ArtifactStore write 全都在 DB 事务外。随后一个 transaction 重验 owner/状态/expected revision/input FK/source retention、重复 operation UUID，插入候选元数据和不可变 report，并只在成功 input candidate 后把组件 status 改为既有 `candidate`；任何 `component_count` 均不写。未知文件/DB 结果保留 artifact，使用同一 operation ID GET-only 对账，不做 delete/rewrite/retry。
- [x] **Step 4: 测试迁移/仓储/现有 intake**

Run: `cd backend; uv run --no-sync pytest tests/test_material_candidate_repository.py tests/test_material_intake.py tests/test_material_repository.py tests/test_material_candidates_migrations.py tests/test_candidate_upgrade_recovery.py -q`
Expected: 全部通过；现有批次 API 与 manifest 不回归。

- [x] **Step 5: 格式与提交**

Run: `cd backend; uv run --no-sync ruff check app/evaluation/material_candidate_repository.py app/evaluation/material_candidates.py app/evaluation/tables.py app/evaluation/migrations/versions/eval_0033_material_candidate_operation_registry.py tests/test_material_candidate_repository.py tests/test_material_candidates_migrations.py tests/test_candidate_upgrade_recovery.py; uv run --no-sync ruff format --check app/evaluation/material_candidate_repository.py app/evaluation/material_candidates.py app/evaluation/tables.py app/evaluation/migrations/versions/eval_0033_material_candidate_operation_registry.py tests/test_material_candidate_repository.py tests/test_material_candidates_migrations.py tests/test_candidate_upgrade_recovery.py; git diff --check`

Commit: `feat(dat03): persist sourced candidate revisions`

### Task 5: Owner-scoped candidate routes 与正文显式访问

**Files:**
- Create: `backend/app/gateway/routers/evaluation_candidates.py`
- Modify: `backend/app/gateway/app.py`
- Modify: `backend/app/gateway/deps.py` (initialize candidate repository only after schema upgrade and only when encrypted candidate store is configured)
- Modify: `backend/tests/test_material_candidate_router.py`

**Interfaces:**
- `POST /api/evaluation/material-batches/{batch_id}/components/{component_id}/candidates`：传 `operation_id`、`candidate_kind`、显式 source artifact/locator 映射和规范化候选 rows；要求当前登录用户有批次访问权及显式文本持久化授权。
- `GET /api/evaluation/material-batches/{batch_id}/components/{component_id}/candidates`：metadata-only revisions/quality summaries，不返回 input/reference 明文。
- `POST /api/evaluation/material-candidates/{revision_id}/content`：请求 `open_content=true`、一次性 operation UUID；先在数据库原子消费跨类型全局唯一的 content-open receipt，再校验 owner、批次/组件、retention、密文 hash/size/AAD 并解密。receipt 必须在首次解密/响应前提交；即使解密失败或结果未知也不能重放正文。响应 `Cache-Control: private, no-store`。
- `GET /api/evaluation/material-candidates/operations/{operation_id}`：仅原 operation receipt metadata，用于未知 POST 对账。

- [x] **Step 1: 写红测**：跨 owner、Agent/internal caller、setup-required user、未显式 `open_content`、过期 candidate retention、密文篡改、重复 operation ID 均不能返回正文；正常 content 读取 no-store；create/list/operation DTO 不含实际 owner UUID、`actor_id`、`input`、`expected`、明文 source excerpt、storage path/key。项目合同下所有 initialized humans 统一有 evaluation_projects read/write membership，因此不伪造普通用户 missing-role fixture；验证内部调用/setup 拒绝及 owner-scope repository tests。
- [x] **Step 2: 运行红测**

Run: `cd backend; uv run pytest tests/test_material_candidate_router.py -q`
Expected: FAIL，因为 router/API 未注册。

- [x] **Step 3: 实现 route/bootstrap**：在 schema upgrade 后仅当 candidate encryption store 有效时初始化 `MaterialCandidateRepository`; router 遵循 `evaluation_materials.py` 的安全错误映射、权限依赖与 owner context，并给候选 JSON body 设置有界读取（不超过 encrypted store payload 上限加小的 DTO/JSON overhead）。候选写入前重新读取已映射附件并校验 owner、批次、component mapping、uploaded/parsed 状态、保留期限、字节数及 SHA-256，再按记录的 parser version 解析并验证 source locator 存在；content-open route 必须先 commit one-shot receipt 再解密/响应。内容解密/JSON parse 放入 `asyncio.to_thread`；日志只记录 operation ID/对象 ID/错误类别，不记录正文。
- [x] **Step 4: API 与 intake 回归**

Run: `cd backend; uv run pytest tests/test_material_candidate_router.py tests/test_material_repository.py tests/test_material_intake.py tests/test_material_parser.py -q`
Expected: 全通过；所有显式内容响应均设置 no-store。

- [x] **Step 5: Ruff/format 并提交**

Commit: `feat(dat03): expose owner-scoped candidate APIs`

### Task 6: 批次页面的候选/质量交互

**Files:**
- Modify: `frontend/src/core/evaluation/material-batches.ts`
- Modify: `frontend/src/app/workspace/material-batches/page.tsx`
- Create: `frontend/tests/unit/core/evaluation/material-batches.test.ts`
- Modify: `frontend/tests/e2e/material-batches.spec.ts`

- [x] **Step 1: 写 API/DOM 红测**：候选 GET 只呈现 metadata；POST 明确 operation UUID；质量 `pass` 标签显示“规则检查通过/待审核”而非“已批准”；reference 可缺省且不会显示为 PASS；切批次/关闭候选详情清除 input/expected；unknown POST 只 GET 原 receipt 不重放。
- [x] **Step 2: 运行指定测试**

Run: `python scripts/pnpm.py test tests/unit/core/evaluation/material-batches.test.ts`
Expected: FAIL，候选客户端方法与交互尚不存在。

- [x] **Step 3: 实现 TypeScript DTO/client**：metadata DTO 与一次性 plaintext DTO 分开；operation UUID 使用 `crypto.randomUUID()`；API 失败不缓存请求 body 或候选正文。
- [x] **Step 4: 实现页面状态**：按组件展示候选 revision、输入/reference 分区、来源 locator、质量问题代码和待人工状态；明确“生成/编辑并保存候选”确认；关闭面板、切换批次和卸载时清理正文状态。
- [x] **Step 5: 前端定向与现有 E2E**

Run: `python scripts/pnpm.py check; python scripts/pnpm.py test tests/unit/core/evaluation/material-batches.test.ts; python scripts/pnpm.py test:e2e --grep "material batches"`
Expected: typecheck、候选 API 单测与材料批次浏览器回归通过；在 Windows 若 Playwright webServer 的 POSIX executable launcher 失败，使用 `PLAYWRIGHT_SKIP_WEB_SERVER=1` 并通过 `python scripts/pnpm.py dev` 启动精确本地前端进程，运行结束按 exec session 停止并确认 3000 端口 free；不得忽略失败或弱化断言。最终 `python scripts/pnpm.py test` 全量 Rstest **1,499 passed / 0 failed / 0 skipped**，定向候选 API **5 passed**，材料批次 E2E **3 passed**（含未知 POST stale epoch 和 receipt 重试两个用例），`check` 和 Prettier 格式门禁通过。

- [x] **Step 6: 提交**

Commit: `feat(dat03): add candidate construction workspace`

---

### Task 7: DAT-03A 合同、状态与阶段交付收尾

**Files:**
- Modify: `docs/DevPilot_评测数据构建工作流.md`
- Modify: `docs/DevPilot_Feature_Implementation_Spec.md`
- Modify: `docs/DevPilot_实现进度与下一步.md`
- Modify: `docs/DevPilot_Delivery_Status.md`

- [x] **Step 1: 核对文档 owner 与当前实现**：将 DAT-03A 候选版本、加密存储、来源追踪、质量报告与 API 映射到实际源码/tests 路径；明确 DAT-03B 人工审核/项目归档/冻结仍待 DAT-02 合同和单独计划，DAT-03C provider 建议仍未授权。
- [x] **Step 2: 更新领域合同摘要**：只改候选构建与状态相关段落，不重写 DAT-02 的 reference hash/approval 语义；链接本设计规格，保持目标合同与交付状态分开。
- [x] **Step 3: 更新进度/交付状态**：报告逐项精确验证范围、是否推送、精确 SHA Actions 终态；没有完成的 full Linux/PostgreSQL/Actions/merge/deployment/user acceptance 明确标未完成。
- [x] **Step 4: 运行文档门禁**

Run: `git diff --check`

Expected: whitespace check passes; all new links resolve; only the four listed docs and DAT-03A files are in scope.

- [ ] **Step 5: DAT-03A 验证与交付**

Run: `cd backend; make lint; make test-blocking-io; make test`

Run: `python scripts/pnpm.py check; python scripts/pnpm.py format; python scripts/pnpm.py test`

Run PostgreSQL migration parity with isolated `TEST_POSTGRES_URI` per `backend/AGENTS.md`; verify `eval_0032`/`eval_0033` head, downgrade and re-upgrade. PostgreSQL execution is only claimed when isolated `TEST_POSTGRES_URI` is configured; otherwise record skipped. Do not use a business database.

- [x] **Step 6: 提交、推送和精确 SHA 核验**：Task 1–6 模块/审查修复及 Task 7 状态同步已分批提交并推送到 `codex/dat03-candidate-flow-design`；origin 核验 SHA `714ec840f321f6cb4b77d3db3f50acc61c590151` 与后续状态同步 `709449c0422230ef95eb63b9556881ac772f3654`。GitHub Actions API 对这两个精确 SHA 均返回 0 check runs/0 workflow runs；这是无 CI 结果，不是成功。full backend/PostgreSQL gates 未过/未运行，所以只推送候选分支，不创建 merge/deployment/acceptance 声明。CI 通过不等于 merge、部署或真实用户验收。

Commit: `docs(dat03): record candidate construction delivery evidence`

## Self-review / execution stop rules

- [x] 每个 DAT-03A task 有独立 RED/GREEN，候选正文加密且 metadata/API 分离。
- [x] DAT-03B 未包含在本计划；DAT-02 reference 版本/hash/审核门槛未满足前不创建归档/冻结接口。
- [x] 没有 provider、真实模型/目标、自动审批或自动冻结实现。
- [x] 旧 dataset/run hash、既有 DAT-03 preview one-shot/receipt-only 路径保持兼容。
- [ ] 全量测试、PostgreSQL parity、精确 SHA Actions、push、merge、deployment、acceptance 分开报告。

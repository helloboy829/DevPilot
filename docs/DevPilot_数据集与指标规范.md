> **最新交付记录（2026-12-15；以本段为准）**：DAT-02 reference lifecycle 已合并到 `main`（merge SHA `9807f3b821e7dadcfcd610f70a3be14103d67241`）。本期 DAT-03B 最小数据构建闭环已通过 PR #12 合并到 `main`：feature head `8c43eb9114bd598f7201f0cc63ec30e074952ea7`，merge SHA `af9071cdd03445f081297380425f0cced4ce4d31`；该 feature head 与 merge SHA 各自的 GitHub Actions 均为 **17/17 success**。本期包括 append-only 人工审核决定、明确排除、精确候选/质量绑定、单项目/组件显式映射、只归档批准的 input 候选为新 draft 数据集、reference 候选不复制/不展示正文、原 operation ID GET-only 对账，以及独立 DAT-02 v2 input snapshot 提示。归档不创建 plan/run、不冻结数据、不调用真实模型/目标、不部署。部署、真实用户验收、结果复核、合成性能执行、真实目标执行均不在本期。
>
> 本期本地/合成证据：后端 repository/router/migration **37 passed**；相关 Ruff/format 和 `git diff --check` 通过；前端 check/format 通过；材料批次相关 Rstest **17 passed**；材料批次 Chromium E2E **4 passed**；前端生产构建通过。Windows 宿主完整后端尝试仍有既有临时目录权限、文件权限和可选 Lark CLI 边界，不把该次失败写成 DAT-03 代码通过；GitHub exact-SHA CI 是本期 merge gate。历史事实、部署和真实验收不得由这些局部证据替代。
# DevPilot 数据集与指标规范 v1.0

## 当前实现范围与待开发项（2026-11-19）

[项目与 QA 数据最小闭环](DevPilot_QA数据最小闭环.md)已实现项目、来源/授权声明、严格 JSON/JSONL 导入与传统 v1 冻结。已部署基线要求 expected 非空。DAT-02 的 reference lifecycle 与双快照现已在隔离候选分支 `codex/dat02-reference-contract` 实现：包含兼容 v1 hash、不可变 v2 input/reference revision、追加式审批/撤销、计划及主要消费者门禁、owner-scoped API 与显式审核/reveal UI；PR #11 仍为 draft，尚未合并/部署。Windows 与合成浏览器局部验证不代表 Linux/Python 3.12、PostgreSQL parity、完整 Actions 或用户验收，精确状态见[交付状态](DevPilot_Delivery_Status.md)与[实施计划](superpowers/plans/2026-12-12-dat02-reference-lifecycle.md)。项目外材料批次和 DAT-03B/03C 仍单独追踪。

> 2026-11-06；**目标契约，待实现**。本文件为数据质量、计数、状态和通过判定的唯一规范；不得由 Prompt 或前端自行改写。

## 2026-11-07 材料校准补充（目标契约）

- 计划必须显式选择 evaluation_mode=BASELINE（摸底）或 ACCEPTANCE（验收）。BASELINE 可记录缺参考源/阈值等限制，不给总体验收 PASS/FAIL；合法性、权限与负载预算门禁不豁免。ACCEPTANCE 必须冻结批准阈值，缺阈值为 BLOCKED，不静默套用固定阈值。下文“通过条件”均指 ACCEPTANCE；它不是执行状态。
- 二值 case_pass_rate 与 rubric_score 分开。后者必须保存维度、权重、归一化和缺项规则；不能把半分/加权分称为“通过条数/总数”。二值通过率必须能与冻结分母及整数通过计数对账。
- 结构正确不等于语义/数值正确。分别记录 contract_valid、value_verified 和相应指标；参考答案为空或预测真值不存在时，依赖参考答案的准确性指标为 UNAVAILABLE，不因 JSON 完整或数值格式合格就 PASS。无金标仍可完成调用和原生响应采集，也可按已冻结规则、rubric 或人工证据评估；采集成功本身不等于效果通过。
- 新增时序预测任务：锚定日、预测跨度、时间分区、数据批次、未来信息隔离、独立真实值与单位；MAE/RMSE/MAPE 等各自定义，零值/缺失策略冻结。与参考模型的一致性不能冒充真实预测精度。
- 动态业务数据源绑定 as_of、时区、source_snapshot_id/业务批次和授权；“最近一次”不是固定金标。字段单位、容差、预期错误类型必须可审计。
- 明确 metric_population=successful_requests / all_attempts / failed_attempts。平均响应时间分别统计并保存样本数；超时记录实际观察时长并标截尾，不猜未知完成时长。验收阈值绑定其中一种人群，报告不得把 success 均值写成全部请求均值。
- 同一用例多轮/重试/重复运行使用 case_id、turn_id、attempt_id、run_id 分层；不增加冻结分母、不挑最好一轮。冻结数据版本变更须保留排除原因和审批；基于结果删除失败样本会破坏可比性。

详见[脱敏材料分析](DevPilot_历史材料分析与设计校准.md)。以上尚未整体落地，旧组件工具不因文档更新自动获得这些保证。

## 1. 从材料到可验收数据

本节是待开发的目标流程。任何模型输出均为候选材料，不得自动写入 reference/gold、approved 或 frozen acceptance set；数据来源、转换过程和人工决定必须可追溯。生命周期包含项目外构建批次、按清单逐组件处理、归档到一个项目、归档后审核与冻结，详见[工作流合同](DevPilot_评测数据构建工作流.md)。

1. 材料登记：保存来源、作者/提供方、授权范围、敏感级别、版本、内容 hash、用途与保留期限。
2. 任务建模：明确任务类型、业务分布、风险、允许输出、不可接受行为、正负例与边界。
3. 形成候选：历史真实记录优先，公开基准需授权和适用性审查；合成用于补覆盖。
4. 清洗：格式、文件可读性、重复/近重复、PII、标签冲突、时间与来源泄漏检查。
5. 标注：标签准则、可接受变体、数值容差、证据位置；高风险/争议双人独立复核。
6. 分层与隔离：开发/生成集、裁判校准集、冻结验收集按主体/来源/时间分组隔离，而非仅随机按行切分。
7. 质量评审：自动检查与人工抽检通过后批准；冻结 manifest、case ID、内容 hash 和审批记录。
8. 执行后：失败难例先进入候选池；经审核后发布下一数据版本，不能回写当前验收集。

候选生成记录应保留来源材料及定位、真实/合成/公开基准来源类别、生成器模型与版本、提示/规则版本、生成时间、转换记录和人工修订历史。自动检查至少覆盖 schema、必填标签、空值/格式、精确及语义近重复、敏感信息、来源/主体/时间泄漏、关键切片覆盖和样本分布；检查结果与人工审核分开记录。缺少来源证据、授权、输入映射或任务必需标签的样本须留在候选池或阻断处理。缺少独立参考答案本身不阻止已审核输入用例批准和冻结，但参考答案依赖指标不可用；验收效果仍须有预先冻结的独立规则、rubric 或人工证据。

提测方样例输出只是候选预期，不天然是金标；不能用被测模型自己的答案同时当 reference。关键标签应由独立授权来源/人工核验。固定公开 benchmark 也可能被目标训练见过，必须说明泄漏风险，不能将其得分直接当业务质量。

数据状态：draft → in_review → approved → frozen → retired。退回创建修订；frozen 内容不可修改，纠错创建新版本。外部大文件用受控 artifact 引用，不允许 cURL 指向任意本机路径。

## 2. 数据记录与质量卡

每条 case 至少：case_id、task_type、input、source_refs、origin(real/synthetic/benchmark)、split、slices、label_status、rubric_ref、sensitivity、content_hash；expected/reference 为可选的独立记录。reference revision 的持久状态由 append-only decision 派生；reference-set item 的冻结状态为 not_provided / candidate / approved / rejected，当前授权投影可额外派生 revoked。用例审核状态与参考答案审核状态分开。
label_status 采用 unreviewed / pending_review / approved / rejected；输入用例可在没有 expected 时用于请求和性能采集。冻结的效果评估项仍须冻结其判定依据；依赖 reference 的指标在 reference 缺失时为 UNAVAILABLE，不得按零分或 PASS 处理。

Reference 生命周期与完整性：reference 是独立版本化对象。每次创建/替换正文都生成新 revision 和 canonical content hash；审批决定绑定该 revision/hash、审核人、时间和决定。正文变化必须回到 candidate，不能覆盖既有审核记录；撤销批准也作为新决定/事件追加。`not_provided` 不创建正文/hash；candidate、rejected 均不能供金标指标使用。历史数据迁移若无独立审批证据，不得把旧 expected 自动标为 approved。

新版本用 `input_hash` 覆盖输入/来源字段（至少 case_id、task_type、input、source_refs、slice/split），不含 expected；reference-set 使用独立 revision/hash，`reference_set_hash` 覆盖 case_id、reference revision/status 与正文 hash。冻结计划绑定输入数据版本/hash 及可选 reference-set 版本/hash。只允许使用计划快照内 approved 的 reference。缺失、candidate、rejected 的 case 不得从冻结总体分母静默剔除：全量 reference 指标有必需项未批准时为 UNAVAILABLE，且必需依据缺失使总体 assessment BLOCKED；若计划评估子集，必须预先冻结 case ID 集合、hash 与分母。历史 v1 dataset/plan/run hash 按原序列化规则只读校验，不重算或覆盖；v1 到 v2 的映射见[数据构建工作流迁移说明](DevPilot_评测数据构建工作流.md)。

Reference 可见性属于独立用途授权：盲审决定提交并锁定前，盲审 DTO/API 不得返回 reference 正文、状态或可推断答案的信息。reference 审核、自动评估及人工 reveal 分别授权和审计；任何获准 reveal 均需记录用途。reference 不进入被测组件请求。
图像另记 asset ID/hash、尺寸、标注坐标约定、类别字典；多轮 Agent 另记初始环境、目标、轨迹约束与 reset 策略。

质量卡至少包含：

- 真实/合成比例、来源数、时间范围、样本数、类别与关键切片覆盖。
- 去重方法/阈值、train/calibration/acceptance 交叉泄漏结果。
- 标注版本、复核比例、独立一致性/冲突及裁决记录。
- 授权覆盖率、PII/敏感项处理、无法代表的业务范围。
- 各关键切片最小样本数、统计不确定性和审批人。

质量门槛由项目审批配置。格式、授权、输入映射或该任务必需标签缺失为硬阻断；不能以“生成了很多条”代替质量通过。样本量按业务风险、预期通过率和允许误差确定，报告区间及样本不足提示，不写死所有项目同一 N。

## 3. 场景构建要求

| 任务       | 必须覆盖                                                      | 参考标注 / 指标                                                           |
| ---------- | ------------------------------------------------------------- | ------------------------------------------------------------------------- |
| 图像分类   | 正负、各类别、难负例、模糊/遮挡、域外；来自真实业务的合法样本 | 类别、混淆矩阵、accuracy、precision/recall/F1；不均衡时报告宏平均与关键类 |
| 目标检测   | 空图、小/密集目标、遮挡、尺度变化                             | 类别/框、坐标与 IoU 匹配规则；mAP、precision/recall；阈值约定固定         |
| OCR        | 字体/语言、倾斜/噪声、版式和空白                              | 转录与归一化版本、CER/WER；字段完整性另测                                 |
| QA / RAG   | 可回答、不可回答、歧义、过时/冲突证据、多跳与拒答             | 答案要点、可接受变体、必需引用和证据段；事实/相关性/完整性/拒答           |
| 结构化模型 | 边界数值、缺字段、异常/无效输入                               | schema、字段约束、绝对/相对容差和单位                                     |
| Agent      | 多轮依赖、工具失败、无权限操作、状态复位                      | 任务成功、步骤/成本、副作用与越权；终态之外验证环境变化                   |

CV 图像增强不能凭空创造可信标签；生成图像须复核标签和域差异。不得把答案塞进目标组件请求；对 RAG 只传真实业务允许的检索上下文，reference answer 仅裁判可见。

## 4. 效果：计数与通过率

冻结数据中的有效验收项总数为 **N_total**，冻结前批准排除项必须留理由；执行后不能静默排除失败、超时或难例。
每项主 outcome 恰为以下之一：PASS、FAIL、ERROR、PENDING、NOT_RUN。

- PASS/FAIL：有效返回且完成判定。
- ERROR：超时、鉴权/网络/协议/目标异常等，错误类型单独记录。
- PENDING：已返回但待裁判/人工复核。
- NOT_RUN：尚未调用或取消前未执行。

恒等式：N_total = N_pass + N_fail + N_error + N_pending + N_not_run。

**业务通过率 pass_rate = N_pass / N_total**。N_total=0 时为 null，判 BLOCKED，不能当 0% 或 100%。
验收主通过率建议报告二项比例区间（如 Wilson 95% 区间，方法/置信水平随方案冻结）；存在同源/同主体相关样本时声明独立性假设不成立，必要时按组 bootstrap，不能用大规模近重复制造虚假窄区间。区间是额外证据，是否用区间下界作门槛由方案事先批准。

辅助：coverage=(N_total−N_not_run)/N_total；已判定质量率=N_pass/(N_pass+N_fail)，仅辅助，不能替代业务通过率；错误率=N_error/N_total。
所有结果同时展示分子分母、关键切片、ERROR/PENDING/NOT_RUN 和统计区间；比例存 0–1，UI 展示百分比。

规则判定优先；语义相近按审批 rubric，不要求逐字一致。数值容差如 abs(actual−expected) <= max(abs_tol, rel_tol×abs(expected))，单位与归一化版本必须固定。
LLM 裁判返回结构化维度、理由、证据与不确定性；对人工校准集测一致性与误放行，定期抽检 PASS/FAIL。裁判 API 失败不是目标答错，也不能由自报 confidence 自动通过。

## 5. 性能：测量口径

性能执行使用独立 run metric population：请求数大于冻结数据集 case 数时，依照冻结 `case_id` 顺序循环，重复 case 以每个 dispatch ordinal/iteration 分别统计；不得去重请求或覆盖前次 evidence。每次执行需冻结 warmup、测量窗口、停止条件、请求上限、超时、drain 和字节预算。完整 workbench 配置、stop semantics、evidence schema 与第三方工具 gate 见[AI 性能测试工作台设计](DevPilot_AI性能测试工作台设计.md)。

时间用客户端单调时钟；从 Worker 实际发起请求到完整解析业务终态，含网络和目标排队，不含平台待执行队列。另记平台排队耗时。跨服务无时钟对齐时不声称服务端纯推理时间。

| 指标                     | 定义与边界                                                                                                                                                 |
| ------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| latency_ms               | 请求发起到有效业务终态，报告 mean/p50/p95/p99；失败单列耗时/超时，不静默隐藏                                                                               |
| ttft_ms                  | 仅文本流式已启用且内容增量可观测：请求发起到首个非空可展示生成内容 delta；measurement_kind=first_content_delta，chunk 不等于单 token；忽略心跳/角色/元数据 |
| inter_token_latency_ms   | 有 token 时间戳时测间隔；chunk≠token，无 token 时间不得假装精确 ITL                                                                                        |
| tpot_ms                  | 可选：(末 token 时间−首 token 时间)/(输出 token 数−1)，需 >1 token；口径与 ITL 区分                                                                        |
| success_qps              | 测量窗内成功完成的请求数 / 测量窗秒数；attempt_qps 另报                                                                                                    |
| output_throughput_tok_s  | 测量窗内成功请求的输出 token 总数 / 测量窗秒数；是整体吞吐，不能均值化每请求 TPS 替代                                                                      |
| per_request_output_tok_s | 单请求输出 token / 明确约定时长；不同于整体 TPS                                                                                                            |

Token 来源标为 provider_usage / tokenizer / estimated，并记录 tokenizer 名与版本、输入/输出分开；不可用时 null，不能以字符数冒充精确 token。不同计数源不直接排名。
TTFT 不可观测记 NOT_APPLICABLE 或 UNAVAILABLE，不能记 0；前者为普通非流式/CV、未启用文本流式或仅进度/状态事件等不适用调用，后者为应可测却被缓冲、无内容或解析失败。不得以首 HTTP 字节/完整响应延迟替代。Agent 最终答案流另记 first_answer_delta_ms，不能与底层模型纯 TTFT 混比。旧接入检查通过不能替代当次测量。整流被缓冲后一次交付时可另存 client_first_content_ms（含缓冲）与 stream_valid 标记，但不反推服务端首 token 时间，默认不作为已验证的流式 TTFT 采信；例外口径须计划事前明确。服务端自报指标单独存 reported/server，不混入客户端分位数。

## 6. 负载设计

- 固定 workload 版本：输入长度/图像大小、输出上限、流式参数、缓存/会话、随机种子和业务比例。
- 首版封闭并发阶梯；到达率模式后续单独实现。并发 C 不等于每秒请求数。
- 每档配置 warmup、请求数或时长停止策略、drain 上限、超时、重复次数、冷却和授权窗口。
- 测量窗：warmup 后正式请求开始，到该档测量请求完成或按超时/drain 截断；记录实际边界，禁止跨档混算。
- 每档至少满足最小有效样本/时长要求；p99 小样本须警告；每次重复单列，并按事前批准规则汇总，不事后挑最好的一次。
- 默认重试 0；若允许，原请求与每次 attempt 都保存，成功/失败口径和耗时不因重试被美化。
- 阈值逐个必测档检查，不仅最高档；最大可承受并发是全部条件满足的已测档，不外推。
- 监控 Worker CPU/网络/事件循环，排除发生器瓶颈；性能任务中断不能拼接为一次有效连续压测。

## 7. 状态与判定契约

**执行 status**：queued、running、cancelling、completed、failed、cancelled、interrupted。
completed 仅表示执行流程完成，绝不等于验收通过；failed 是执行器错误，目标个别请求错误通常作为观测保留，执行可 completed。

**总体 assessment verdict**：NOT_EVALUATED、INFO_ONLY、PASS、FAIL、NEEDS_REVIEW、BLOCKED。INFO_ONLY 只表示完成摸底而未作验收；不表示安全、数据完整或质量达标。
**metric applicability**：APPLICABLE、NOT_APPLICABLE、UNAVAILABLE。

BASELINE 不执行验收通过判定，仅产生 INFO_ONLY 与限制/风险说明；运行异常照常保留执行状态。以下为 ACCEPTANCE 的确定性决策顺序：

1. 已确认的硬安全违规/硬失败可判 FAIL，保留缺证据说明。
2. 缺授权/必需指标/必要运行/最小样本、未执行项或中断 → BLOCKED。expected 缺失本身不构成无条件阻断；若缺少的参考答案指标是该方案声明的必要依据且没有等效的独立判定方法，则 BLOCKED。
3. 仅剩标签/语义争议或必需人工抽检未完成 → NEEDS_REVIEW。
4. 证据齐全后按冻结阈值判 PASS/FAIL。

明确的目标错误率/成功率失败即 FAIL；若全部调用失败，还缺延迟，绝不 PASS，可按成功率硬门槛 FAIL 并附缺指标。阈值不得静默默认成 0；方案必须显式定义成功率/错误预算及最小成功数。不适用指标不能成为必需阈值，方案审批时拒绝。
项目总 PASS 需要全部必需效果/性能运行通过、数据质量获批、无待审阻断、报告获批；两个分数加权平均不能掩盖一侧失败。

## 8. 复现与复测

运行快照保存：组件/endpoint 版本与指纹、dataset manifest hash、计划/阈值、adapter/extractor、rubric/裁判模型与参数、代码版本、环境、seed、每次观测与 artifact hash。
复测更换组件版本，但默认沿用冻结数据与方案；阈值/数据变更创建新基准并解释不可比原因。失败子集复测只能关闭对应缺陷，不能替代全量验收。指标与报告可离线重算，重判产生新版本，不覆盖旧证据。报告绑定 assessment_revision，不能随当前 run 摘要静默变化。

## 9. 人工复核与导出的一致性约束

ReviewTask.status 为 queued/in_review/escalated/resolved/cancelled；不等于 case outcome。自动 PASS 的必需抽检未完成时，保留 provisional outcome，但 run 不能正式 PASS；抽检只覆盖实际审核的样本。资料不足的决定不能解决为 PASS，目标 ERROR/NOT_RUN 不能用语义复核改通过；裁判服务故障且目标已有有效输出则为 PENDING。没有任何适用评估依据时 verdict 为 NOT_EVALUATED；必需证据缺失时为 BLOCKED；仅在已建立的人工/裁判复核尚待完成时使用 PENDING。
原始观察、自动 Judgment、人工 Decision、策略 Resolution 和 RunAssessmentRevision 分层。解析后的 outcome/计数仍以冻结 N_total 为分母，形成不可变 assessment；金标错误须新数据版本/基准，不修改旧 expected 刷分。性能复核不编辑测量值，无效测量补证或重跑。

调试、平台执行和导出遵循同版本 RequestSpec、adapter/extractor、结果 schema、聚合器和阈值；外部环境差异须披露。`execute_only` 导出可只采集结果，`verdict=NOT_EVALUATED`，不是完成效果评测；外部结果即使自报 PASS 仍需隔离验证/采信和完整门禁。详见[接口调试与脚本导出](DevPilot_接口调试与脚本导出设计.md)、[人工复核工作台](DevPilot_人工复核工作台设计.md)。

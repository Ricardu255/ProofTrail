# 设计决策记录

采用简短的 ADR 风格记录关键取舍，便于面试时解释“为什么这样做”。

## ADR-1 适配器作为唯一外部边界

**决策**：核心只认识 `ProjectAdapter(call_agent, read_trace, hard_gates, soft_quality)`；Agent 如何调用、原生 trace 长什么样由领域项目负责转换。

**原因**：评测框架最容易被业务细节污染——工具名、Prompt、API 形态各不同。把变化收敛到一个适配器后，执行、判定、指标、报告都可以独立测试和复用。离线回放与真实 Agent 使用同一套流水线。

**代价**：接入方需要写一个转换函数；我们用 `examples/adapters/` 和 README 给出可直接复制的模板。

## ADR-2 确定性门禁与 LLM 建议分离

**决策**：`hard` / `soft` / `candidate` 检查由确定性规则产生；LLM 语义评判写入独立的 `llm_review`，标记 `authoritative: false`，不进入 `checks`，不影响 `hard_pass`。

**原因**：LLM judge 有波动、可能误判、可能调用失败，如果参与发布门禁，回归信号会变得不可复现。评测框架的可信度来自“门禁可重复”，语义能力用于降低人工复核成本。

**实现保障**：评测语义评判的外层有异常隔离；monkeypatch reviewer 为持续 FAIL 时，硬门禁仍可通过（有集成测试覆盖）。

## ADR-3 规则 DSL 使用点路径而非固定字段

**决策**：`Rule(actual="fields.route", operator="eq", expected="route")` 从 `NormalizedTrace.as_mapping()` 读取；`expected` 指向用例 `expected` 中的路径，`value` 是常量。

**原因**：不同项目的核心字段差异极大，写死字段会导致每接一个项目改一次 judge。点路径 + 有限操作符（eq/ne/contains/not_contains/max/min/in/exists/regex）能覆盖大部分确定性断言，同时保持可配置、可解释（`actual` / `expected` 会原样写入报告）。缺失路径统一返回哨兵，避免 `None` 与“不存在”混淆。

## ADR-4 运行身份、manifest 与追加式恢复

**决策**：每次 run 记录 adapter、suite、source、稳定执行配置，以及每个 case 规范化后的 SHA-256。恢复时：
- 运行配置变化 → 拒绝；
- 历史 case 缺失或被修改 → 拒绝；
- 追加新 case → 允许，只执行新增部分；
- 没有 manifest 的旧 run → 拒绝恢复。

**原因**：断点恢复最容易产生的错误是“恢复时悄悄换了测试集或配置，把两次不同实验混成一次”。显式哈希校验把这类隐患变成启动前的硬错误。`run_identity` 单独标识被测 Agent 身份，`resume` 必须提供。

## ADR-5 有界在途并发与分批落盘

**决策**：线程池大小 = `min(workers, adapter.max_concurrency)`；同时在途任务不超过 `2 × workers`；每完成最多 32 条写一次 SQLite。

**原因**：一次性提交全部 case 会让 Future 对象和结果占满内存；逐条提交又会放大锁与事务开销。有界窗口兼顾内存与吞吐，分批提交让崩溃时最多重跑一个批次。SQLite 开启 WAL 并设置 busy_timeout，结果写入与 run 锁解耦。

## ADR-6 超时采用守护线程（已知边界）

**决策**：单次 Agent 调用在守护线程中执行，主线程 `join(timeout)`，超时后抛出 `TimeoutError` 并计入该 case 的硬失败。

**原因**：纯标准库下无法可靠杀死线程。这样至少保证框架不会因为单个卡死的调用阻塞整批评测，同时不引入进程池复杂度。

**已知边界**：被放弃的线程可能继续运行直到自然返回；高隔离需求应使用独立进程或容器 Runner（列入 future work）。`RunContext.timeout_seconds` 也会传给适配器，便于 HTTP/SDK 侧真正取消请求。

## ADR-7 指标统计：Wilson 区间与多次采样指标

**决策**：所有比例类指标附带 Wilson 95% 置信区间；多 trial 时计算两种口径：至少一次通过 `pass_at_k = 1 - C(n-c,k)/C(n,k)`，以及全部通过 `pass_all_at_k = C(c,k)/C(n,k)`。

**原因**：小样本下直接用通过率容易过度自信（例如 3/3 和 300/300 不应被同等看待）；`pass@k` 是代码/Agent 采样评测的主流口径，而「全部通过率」衡量稳定性（k 次全部成功），两者一起呈现“能力上限”与“可靠程度”。`pass_at_k` 在 `c > n-k` 时返回 1.0，避免浮点误差。

## ADR-8 JSON 为事实源，Markdown 为视图

**决策**：`results.json` 保存 run 信息、汇总指标与每个 case 的完整记录；`report.md` 只做渲染。`compare` 直接读取两份 `results.json`。

**原因**：人工阅读与机器消费解耦；指标可以在不重跑 Agent 的情况下从记录重算；回归对比与 CI 门禁都只需要稳定 JSON 结构。

## ADR-9 分层依赖：核心评估轻量，存储与接口可替换

**决策**：评测核心（models/rules/behavior/metrics）保持轻量、无外部服务依赖；存储层采用 SQLAlchemy 2.0 Core + Alembic（默认 SQLite，可选 PostgreSQL），本地 Web 层采用 FastAPI + Pydantic + Uvicorn，LLM 语义客户端仍使用标准库 `urllib`；真实 Agent SDK（openai/anthropic）作为可选依赖延迟导入。OTLP 导出与 Ragas/DeepEval 互操作只做数据格式转换，不把第三方评测框架引入核心判定。

**原因**：数据库/接口层使用成熟组件可以降低维护成本、提供迁移与 OpenAPI 等工程能力；同时把领域 Agent 接入、LLM 评判与第三方生态留在边界层，避免核心规则被框架绑定。

## ADR-10 不做自动演化、容器与 Diff 选测试

**决策**：当前版本聚焦“评测—门禁—回归对比”主链路，不内置自动 Prompt 演化、容器 Runner、Git diff 选测试。

**原因**：这些能力会显著扩大攻击面与维护成本，且对单人作品集项目会稀释核心叙事。架构上预留了适配器与存储扩展点，后续可以按需叠加。

## ADR-11 策略门禁独立于评测运行，人工结论独立于自动报告

**决策**：评测只产出事实（`results.json` / `summary`）；是否满足发布要求由 `policy.py` 独立计算，支持整体阈值、分场景要求与基线回归限制。`reviews` 表单独保存人工最终结论与理由，自动报告里的 `human_decision` 始终保持为空，由 `review` 命令和 `export` 流程写入、导出。

**原因**：阈值会随业务/场景调整，不应该重跑 Agent；场景级门禁可以防止小样本被整体平均值掩盖（例如安全场景只有 2 条，但必须 100% 通过）。人工结论与自动判定分开存储，便于后续统计误报/漏报和生成 regression 候选，同时避免“模型或脚本自动替人下结论”。

## ADR-12 版本对比必须带数据集身份、配对统计与差异证据

**决策**：每次 run 记录 `dataset_digest`（规范化 case manifest 的 SHA-256）；`compare_documents` 输出数据集匹配状态、配对差值置信区间（bootstrap）与精确 McNemar p 值、逐用例输出/工具调用 diff、以及多 trial 稳定性与 flaky 变化。`--require-same-dataset` 可在门禁中强制要求同一数据集。

**原因**：不同测试集或小样本噪声下，“变好/变差”很容易是假信号；同时只报一个总分无法说明原因。固定数据集 + 配对统计判断差异是否可信，case/check/dimension/metric 归因与输出/trace diff 说明变在哪里；这些仍是证据而非自动因果结论，根因诊断保持 advisory/人工复核。

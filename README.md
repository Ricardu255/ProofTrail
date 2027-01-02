# ProofTrail

一个可插拔、可回归的 LLM Agent 评测框架：**适配器隔离领域 Agent，标准化 Trace 上做分层判定；确定性规则作为硬门禁，LLM 评判只做非权威建议；执行层支持并发、超时、重试、断点恢复与数据哈希校验；输出结构化 JSON 与统计报告。**

核心评测逻辑轻量可读；存储基于 SQLAlchemy 2.0（SQLite WAL 默认 / PostgreSQL 可选，Alembic 迁移），本地 Web 评测台基于 FastAPI + Pydantic + Uvicorn，适合作为 Agent 上线前的回归门禁与效果对比工具。

## 30 秒了解

ProofTrail 解决一个具体问题：**上线前怎样知道 Agent 变差了、差在哪、这个判断可不可信**。任意 Agent 通过适配器转成标准 `NormalizedTrace`，用确定性规则做结构 / 行为 / 工具调用 / 一致性硬门禁；LLM 评判只写建议；产物是统一的 `results.json`、自包含报告和带统计检验的版本对比。

- **一条命令跑离线示例**（不需要 API Key）：

  ```bash
  prooftrail run --adapter examples/adapters/replay_adapter.py \
    --cases examples/cases/smoke.json --source offline
  ```

- **真实模型对比**：BFCL 100 题 × 2 版 Prompt（97/100 vs 97/100，差异不显著；顺带纠正了漏算 cache token 的“省 37% Token”假象）。
- **离线案例研究**：售后客服 Agent v2 引入 6/21 条回归被捕获（配对差值 -28.6%，95% CI [-47.6%, -9.5%]，McNemar p=0.031），策略门禁通过 7/11 项（4 项未通过、退出码 1）；3-trial 实验检出 3 个 flaky 用例。
- **继续读**：下方「离线案例研究」「架构」「设计边界与非目标」章节。

## 核心特性

- **适配器解耦**：领域项目只需提供 `call_agent(case, context)` 和 `read_trace(handle, case) -> NormalizedTrace`，可选 `read_state(handle, case)` 返回环境终态，加上声明式 `hard_gates` / `soft_quality` 规则。核心层不感知业务实现。
- **分层判定**
  - 结构层 `structure`：`trace_id`、`final_output` 非空校验 + 适配器声明的 `Rule` DSL（点路径读取、`eq/ne/contains/not_contains/max/min/in/exists/regex`）。
  - 状态层 `state`：`metadata.final_state` 对环境终态做硬断言（`adapter.read_state(handle, case)`；mapping 递归子集、list 等长逐项、scalar 相等），覆盖“调用轨迹正常但副作用错误/遗漏”的回归。
  - 行为层 `behavior`：步骤数、重试次数、延迟预算、连续重复事件、模块错误；工具调用预设（必调、禁调、调用顺序子序列、最大调用次数、无工具错误、工具序列精确匹配）。
  - 一致性层 `consistency`：多 trial 时比较最终输出与工具调用序列。
  - 反馈层 `feedback`：`trace.feedback` 中的隐式信号（`explicit_negative` / `repeated_question` / `rephrased`）只生成 `candidate` 复核项，不直接判失败。
- **三级结论**：`hard`（发布门禁）、`soft`（质量告警）、`candidate`（人工复核候选）。**LLM 语义评判只写入 `llm_review`，永远不会影响硬门禁。**
- **策略门禁（Policy Gate）**：用 JSON 声明最小样本数、任务成功率阈值、软告警上限、P95 延迟/平均成本/工具错误率上限、按 scenario 的样本与通过率要求，以及相对基线的成功率下降上限和允许的用例退化数；`gate` 命令或 `run --policy` 返回明确退出码。
  - 报告里的比例保留四位小数。判断任务成功率、场景通过率和工具错误率时，门禁优先用原始计数计算，旧摘要缺少计数时才沿用已有比例。例如 3 题通过 2 题，摘要显示 0.6667，仍达不到 0.6667 的最低要求。相对基线的成功率下降量由两次运行的逐题结果计算。
  - 通过率门禁区分零样本（`no_samples`）和缺少通过率（`missing_evidence`）。两种情况均不放行，即使最低通过率设为 0。
  - 默认门禁拒绝仍在运行的报告。提供了 `run.planned_case_count` 时，还会核对记录数量、用例 ID、逐题结论和成功率。回归门禁对基线做相同检查。缺少计划数的历史摘要仍可按已有证据判断。跨版本要求题目和参考答案完全一致时，请使用 `--require-same-dataset`。
- **人工复核闭环**：每次运行输出 `review_queue.jsonl`（硬失败 + 软告警候选）；`review` 把人工结论写入 SQLite；`export` 导出 regression 候选或 few-shot 候选（JSONL），供下一轮测试集与 Prompt 使用。
- **主流评测指标**（详见下方指标表）：任务成功率 + Wilson 95% 置信区间、多次采样通过率（至少一次通过 / 全部通过）、工具调用精确匹配、延迟 P50/P95、Token 与成本、维度通过率、trial 一致性、LLM-as-judge 建议指标。
- **执行完整性**：有界并发（2×workers 在途窗口）、单 case 超时、重试、执行异常转硬失败、`trace_id` 全局唯一校验、SQLite WAL 分批持久化、规范化 case manifest SHA-256、断点恢复（拒绝配置/数据集变化，允许追加新 case）。
- **门禁流程**：`release` 顺序执行 regression → smoke → full，任一硬门禁失败立即停止。
- **可读的可视化报告**：`report.html` 是零外部依赖的自包含仪表盘——Hermes 风格深海军蓝配色（电光蓝主色 + 余烬橙点缀）、Oswald / Mona Sans / JetBrains Mono 字体栈、细网格与噪点质感；左侧边栏导航（总览 / 用例明细 / 维度与场景 / 策略门禁 / 语义建议）+ 右侧内容区，总览采用 bento 网格（任务成功率大卡 + 指标卡 + 右侧「需要关注」纵栏），包含策略门禁、维度进度条、场景统计、失败/告警提示、用例明细（支持按状态筛选与搜索、展开查看检查详情和最终输出）。页面切换淡入淡出与悬停过渡、16px 基准字号、响应式布局。
- **本地 Web 评测台**：`prooftrail serve` 启动仅监听 `127.0.0.1` 的 Hermes 风格双栏工作台：左侧边栏（运行配置 / 结果工作台）+ 顶部标题区 + 左「评估编排」/ 右「结果工作台」两栏；默认填入一个包含多次工具调用与步骤/Token 的示例，也可以直接改成自己的 Agent、任务和工具检查条件。结果区按标签页组织（概览 / 版本对比 / 工具调用 / 检查项 / 执行步骤 / 内嵌报告），工具调用以输入/输出卡片展示、断言以标签列出；连续运行两次后自动与上一版本对比，给出「变好 / 变差 / 好坏参半 / 持平」、配对统计置信度、稳定性/flaky 变化、变好/变差原因和用例输出/工具差异。
- **版本对比证据链**：`compare` 输出 verdict、配对差值 95% CI（bootstrap）和精确 McNemar p 值、数据集摘要校验、维度/指标/检查项原因、逐用例输出与工具调用 diff、多 trial 稳定性对比（pass@k / pass@all@k / flaky 用例）；`--require-same-dataset` 可强制执行同数据集门禁。
- **数据库与接口**：结果存储使用 SQLAlchemy 2.0 + Alembic 迁移，默认 SQLite WAL，可通过 `PROOFTRAIL_DATABASE_URL` 切换 PostgreSQL（`docker compose up` 提供 Postgres + 服务）；本地 Web API 使用 FastAPI + Pydantic，自动提供 OpenAPI `/docs`。
- **生态对接**：运行产物自动导出 OpenTelemetry OTLP JSON（`traces.otlp.json`，`gen_ai.*` 语义约定）；支持导出 Ragas / DeepEval 兼容 JSONL；可选 Anthropic SDK / OpenAI function-calling 适配器与 BFCL 数据集脚本。
- **可复现证据**：`scripts/verify_evidence.py` 输出机器可读 JSON，不依赖任何 API Key。

## 界面预览

`prooftrail serve` 启动本地 Web 评测台（`http://127.0.0.1:8787`），采用左侧边栏 + 左「评估编排」/ 右「结果工作台」双栏布局，结果区按「概览 / 版本对比 / 工具调用 / 检查项 / 执行步骤 / 内嵌报告」标签页组织；每次 `prooftrail run` / `release` / `report` 生成同样 Hermes 风格的自包含 `report.html`（左侧边栏导航 + bento 总览 + 用例筛选/搜索）。

## 架构

```mermaid
flowchart LR
    subgraph Input["输入与适配层 adapters/"]
        CASE["EvalCase<br/>input / expected / metadata"] --> A["call_agent"]
        A --> B["read_trace"]
        B --> C["NormalizedTrace / TraceEvent"]
        A --> RS["read_state"]
        RULES["hard_gates / soft_quality / extra_checks"]
        META["metadata<br/>tool_behavior / system_constraints / final_state"]
    end

    subgraph Core["核心评测层（纯函数，无 I/O）"]
        C --> ST1["structure checks"]
        C --> BH["behavior · tool · feedback checks"]
        C --> CON["consistency checks"]
        RS --> SC["state checks"]
        RULES --> ST1
        META --> BH
        META --> SC
        C -.-> SEM["semantic evaluators<br/>advisory only"]
        ST1 --> RES["CaseResult / CheckResult"]
        BH --> RES
        CON --> RES
        SC --> RES
    end

    subgraph Runtime["执行与存储"]
        ENGINE["EvaluationEngine<br/>concurrency · retries · timeout · resume"]
        ENGINE --> A
        ENGINE -. runs .-> C
        RES --> DB["SQLite WAL<br/>runs / case_results / run_cases / reviews"]
    end

    subgraph Output["指标与输出"]
        RES --> MET["metrics: Wilson · pass@k · P95 · tokens/cost"]
        MET --> JSON["results.json · 事实源"]
        DB --> JSON
        JSON --> REPORT["report.md / report.html / OTLP / review_queue"]
        JSON --> CMP["compare / policy gate"]
    end
```

依赖方向：`cli → engine → (rules, state, behavior, semantic, metrics, store)`；`models` 位于最底层；judge/check 是纯函数，报告只消费结构化结果。

## 安装

要求 Python ≥ 3.11。

```bash
python -m pip install -e .
# 开发依赖（pytest / ruff / mypy / httpx）
python -m pip install -e ".[dev]"
# 可选：真实 Agent 适配器
python -m pip install -e ".[openai]"
python -m pip install -e ".[anthropic]"
# 可选：PostgreSQL 驱动
python -m pip install -e ".[postgres]"
```

## 数据库与部署

- 默认 SQLite WAL：`--db .prooftrail/evaluation.db`（或直接使用默认值）
- PostgreSQL：`export PROOFTRAIL_DATABASE_URL=postgresql+psycopg://prooftrail:prooftrail@localhost:5432/prooftrail`（先 `pip install -e ".[postgres]"`）
- Schema 迁移：

```bash
alembic upgrade head
```

- Docker Compose（Postgres 16 + ProofTrail Web）：

```bash
docker compose up --build
# Web UI: http://127.0.0.1:8787/  ·  OpenAPI docs: http://127.0.0.1:8787/docs
```

## 与主流生态对接

- **OpenTelemetry**：每次运行/报告输出 `traces.otlp.json`，包含 root `invoke_agent` span 与逐步 `chat` / `execute_tool` span，属性使用 `gen_ai.*` 语义约定，可导入 Jaeger/Tempo/Langfuse/Phoenix 等支持 OTLP 的后端。
- **Ragas / DeepEval**：`prooftrail export-eval --results results.json --format ragas|deepeval --output samples.jsonl` 导出兼容 JSONL（`user_input`/`response`/`reference`/`retrieved_contexts` 或 `input`/`actual_output`/`expected_output`/`retrieval_context`）。
- **Anthropic Claude SDK**：`prooftrail.adapters.anthropic_sdk.build_anthropic_adapter` 使用官方 `anthropic` SDK（默认 `claude-opus-5-6`，支持工具循环、fallback beta 与 Trace 记录）。
- **BFCL 真实数据集**：`benchmarks/bfcl/cases_100.jsonl` + `scripts/run_bfcl_benchmark.py`，支持 OpenCode Go（`deepseek-v4.1-flash`，Anthropic 兼容端点）或官方 Anthropic；已跑通 100 题 × 2 版 Prompt 对比，结果见 [benchmarks/bfcl/README.md](benchmarks/bfcl/README.md)。

## 真实基准结果（BFCL 100 题，OpenCode Go · DeepSeek V4.1 Flash）

| 版本 | 通过率 | 平均 Token | 总成本 | P95 延迟 |
| --- | ---: | ---: | ---: | ---: |
| baseline prompt | 97/100 (97.0%) | 528.9 | $0.0133 | 3938 ms |
| strict prompt | 97/100 (97.0%) | 574.6 | $0.0138 | 3684 ms |

- 配对差值 `+0.0%`，95% CI `[-3.0%, +3.0%]`，McNemar `p=1.0`（不显著）；strict 平均 Token **+8.6%**、成本 **+4.1%**（含 cache token 统计）
- 改善 1 条（`simple_python_40`）、退化 1 条（`simple_python_74`）；严格 Prompt 在该子集无准确率收益
- 注：早期一次“省 37% Token”是只统计未缓存 input token 的记账假象；已改为统计 `input + cache_read + cache_creation` 后重跑
- 详见 [benchmarks/bfcl/README.md](benchmarks/bfcl/README.md) 与 `benchmarks/bfcl/results/comparison.md`

## 离线案例研究：捕获一次真实的 Agent 回归

`examples/case_study/` 是一个完全离线、可复现的售后客服 Agent：v2 把退款资格判断简化为固定 7 天（仍调用政策工具，但忽略返回值），在 21 条用例上引入 6 条回归。

| 指标 | v1 基线 | v2 回归 |
| --- | ---: | ---: |
| 硬门禁通过 | 21/21 (100.0%) | 15/21 (71.4%) |
| 任务成功率 95% CI | [84.5%, 100.0%] | [50.0%, 86.2%] |

- `compare`：verdict `regressed`，配对差值 **-28.6%**，95% CI **[-47.6%, -9.5%]**，精确 McNemar **p = 0.031**（6 条退化 / 0 条改善）
- `gate`：策略门禁通过 7/11 项（4 项未通过：任务成功率、场景通过率、两条回归约束），退出码 1
- 终态校验：案例 Agent 维护内存账本（orders / refunds / tickets），21 条用例通过 `metadata.final_state` 断言终态；v2 的 6 条回归在 Trace 层与状态层同时失败
- 稳定性：6 条用例 × 3 trials，flaky Agent 的 `pass@3` 仍是 100%，但 `pass_all@3` 只有 50%，`reliability.new_flaky_cases` 检出 3 条
- 一键复现：`python scripts/run_case_study.py`；数据与证据见 [examples/case_study/results/](examples/case_study/results/)

## 快速开始

仓库自带离线示例（回放预录轨迹，不需要任何模型 Key）：

```bash
# 运行 smoke 示例
prooftrail run \
  --adapter examples/adapters/replay_adapter.py \
  --cases examples/cases/smoke.json \
  --source offline \
  --db .prooftrail/evaluation.db \
  --output .prooftrail/runs \
  --workers 2

# 查看生成的报告
cat .prooftrail/runs/<run_id>/report.md

# 启动本地 Web 评测台（浏览器里填表运行 + 直接看报告）
prooftrail serve
```

`prooftrail serve` 默认监听 `127.0.0.1:8787` 并自动打开浏览器（FastAPI + Pydantic 实现，OpenAPI 文档在 `/docs`），可用 `--host --port --no-open --output --db` 调整。界面会在本机执行提交的 Agent 文件路径，只适合本地使用，不要把 `--host` 暴露到公网。

其他常用命令：

```bash
# 对比两次运行，检测退化（退化/好坏参半时退出码为 1）
prooftrail compare \
  --baseline .prooftrail/runs/<base_run>/results.json \
  --candidate .prooftrail/runs/<cand_run>/results.json
# 只允许同一数据集对比（否则退出码 2）
prooftrail compare --baseline <base>/results.json --candidate <cand>/results.json --require-same-dataset

# 策略门禁：阈值 + 分场景 + 可选基线回归限制
prooftrail gate \
  --results .prooftrail/runs/<run_id>/results.json \
  --policy examples/policy.json \
  --baseline .prooftrail/runs/<base_run>/results.json   # 仅回归策略需要

# 运行后直接套策略门禁（策略若要求 max_avg_cost，需要提供 --pricing 计价来源）
prooftrail run --adapter ... --cases ... --policy examples/policy.json --pricing examples/pricing.json

# 人工复核与导出
prooftrail review --run-id <run_id> --case-id sales-003 \
  --decision confirmed_badcase --conclusion "tool retry was not logged"
prooftrail export --run-id <run_id> --kind regression --output regression.jsonl
prooftrail export --run-id <run_id> --kind few_shot --output few_shot.jsonl

# 分阶段发布门禁：regression → smoke → full，失败即停
prooftrail release \
  --adapter examples/adapters/replay_adapter.py \
  --regression examples/cases/regression.json \
  --smoke examples/cases/smoke.json \
  --full examples/cases/full.json \
  --source offline

# 断点恢复：同一 run_id + run_identity 复用已完成 case
prooftrail run --adapter ... --cases ... --run-id my-run --run-identity agent-v1 --resume
```

退出码：`0` 通过 / `1` 存在硬失败（或 compare 检测到退化）；严格校验或参数错误返回 `2`。

## 可靠性加固（严格比较、指标证据、试验诊断与安全重试）

以下行为在不改默认接口的前提下加固了比较、门禁、续跑与重试：

- **严格比较**：`compare --require-same-dataset` 和 `gate --require-same-dataset` 共用同一套校验，先核对两侧明细（非空、`case_id` 非空且唯一、两侧 ID 集合一致）、运行状态（缺失/矛盾/`running` 拒绝，已完成的 `failed` 允许比较）、用例数/硬失败数/成功率与声明一致，并核对 `hard_pass`、`trial_hard_passes`、`checks`、`error` 与 `status` 的跨字段一致性（各轮都通过但全局硬规则失败如重复 `trace_id` 仍允许），再校验汇总指标为有限数值，用每条记录还原 `EvalCase` 重算 `case_manifest`/`manifest_digest` 核对 `dataset_digest`，最后比较两侧内容。非法指标触发输入错误并返回退出码 `2`。任何不一致都返回退出码 `2`，stderr 指出 `baseline`/`candidate` 与原因。普通 `compare`（不带该参数）仍支持子集分析、增删用例与旧报告读取，并在报告的「完整性校验」中给出警告；重复 `case_id` 不再静默覆盖。新生成的 `results.json` 在顶层 `metadata` 完整保存 case metadata，旧版被裁剪过 `metadata` 的报告可继续做非严格比较，但严格模式会提示无法重算摘要。
- **指标必须有证据**：策略显式要求的阈值才检查；摘要缺少字段、零样本、未配置计价或样本覆盖不完整时，对应检查失败并给出原因（`reason` 字段与报告 Reason 列），不再把缺测当成 `0`。`latency.*` 增加 `samples/covered_cases/total_cases`，`tokens` 增加 `usage_known/covered_cases/total_cases`，`cost` 增加 `estimated/pricing_configured/pricing_source/input_price_configured/output_price_configured/missing_price_directions/usage_known/usage_cases`，`tools` 按各 trial 工具调用总数汇总并增加 `evidence_complete/covered_cases/total_cases`。轨迹没有事件或事件未上报耗时（例如 `simple_adapter` 返回 dict 时省略 `duration_ms`）时事件延迟无样本（显式采集到的 `0 ms` 有效）；计价要求用到的计费方向都有单价，缺少分方向单价证据的历史报告只有策略指定成本阈值时才会被拦截并提示 `prooftrail report --run-id <id> --pricing <file>` 重新汇总；计划轮次中某轮读轨迹失败会使该用例的延迟/费用证据不完整（未执行轮次不补 0）；旧版多 trial 记录只有首轮工具证据时标记覆盖不足。实测为零（例如显式免费单价且有用量、工具调用全部成功）仍可通过；没有工具调用时 `max_tool_error_rate` 标为 `no_samples` 并阻止放行。引擎在启动前校验 `--pricing`，非法单价返回退出码 `2` 且不调用 Agent、不写入 run 记录；配置随 run metadata 持久化，`store.load_document()` 重载后仍能判断计价来源。
- **试验失败明细**：每条结果新增 `trial_failures`（`trial` 第几次试验、`stage` 阶段、`check` 检查名、`level`、`message`），Markdown/HTML 报告列出「第 2 次试验，最终状态 done 不符合预期」之类的定位信息；复核队列与 Markdown 报告会同时纳入各轮 soft/candidate 失败（按用例与规则去重并保留轮次），并补充脱敏后的 `trial_failures`/`trial_failure_summary`。顶层 `checks` 仍沿用首轮语义，失败用例数不会按轮次重复计数，软警告按用例和规则跨轮去重；检查阶段（含 `extra_checks`）抛异常会记在对应轮次并保留此前轨迹与检查、不重放 Agent；未执行的 trial 不会补成已完成结果。可分享报告与新增诊断只输出阶段、轮次、异常类型、字段路径和安全原因，嵌套 `token`/secret 字段、带引号/空格/逗号/转义的结构化值、数组以及 Markdown ```json 代码围栏中的结构化内容会被脱敏（围栏前后文本与无敏感内容的普通代码保持原样）；比较在原始值上判定变化、仅对展示脱敏（脱敏后展示相同的变更给出安全占位说明），原始明细仍保留在 `results.json`。旧数据库重新生成报告时，复核队列将框架 `execution_error`/`check_error` 投影为安全信息（保留检查名、轮次与阶段），不重写数据库；原始 `results.json` 中仍保留历史异常原文。
- **比较可比性**：`compare` 复用门禁的指标证据规则；任一侧明确缺测或样本覆盖不足时，`p95_latency_ms`、`avg_tokens`、`avg_cost` 的差值为 `null` 且不参与 improved/regressed/mixed 判定，`metric_availability` 与 Markdown 报告列出不可比原因。缺失耗时不会推导出“变快/变慢”，缺失计价证据不会推导出成本改善；真实质量退化与可比较指标仍按原逻辑判定。
- **内置适配器证据**：`simple_adapter`、`make_replay_adapter` 与 `load_openai_traces` 只在原始数据确实提供有效耗时/用量时记录证据：token 计数仅接受非负整数（含合法小数形式的整数值与实际 `0`），`null`、布尔、空串、负数、非有限数及非整数小数均按缺测/无效处理，单方向上报仍兼容；无效类型（空字符串、布尔、负数、NaN）、结束时间早于开始时间、缺少 `duration_ms` 或显式 `duration_known=False`（三个内置入口一致，且优先于时间推算）均按缺测处理；OpenAI span 仅在存在完整 usage 时写入 token 计数，多计费 span 混合缺测会标为用量覆盖不足，工具等非计费 span 无需 token。自定义适配器的 `TraceEvent` 默认仍为 `duration_known=True`。
- **首个可见差异**：`compare` 的 `case_diffs[*].first_divergence` 给出 `category / step / baseline / candidate / trial / evidence_scope`。按工具名 → 稳定参数（忽略 `span_id`/`request_id`/耗时/随机 ID 等噪声）→ 执行状态 → 最终状态 → 最终输出的顺序定位第一个差异；参数值在诊断与 Markdown 中隐藏（只展示字段路径、工具名与简短结果）。多 trial 仅保存首轮轨迹时标明证据来自第 1 次试验，不用首轮解释后续轮次失败；`insufficient_evidence` 与 `no_visible_divergence` 分开。
- **续跑去重**：同一 run 反复 `--resume` 时，框架生成的 `unique_trace_id` 检查按冲突保留一条并收敛旧数据中的重复项，不改动其他规则与失败原因；追加新用例后发生冲突时旧行与新行都会标记。
- **读取重试与调用幂等**：同一次试验尝试中的 `call_agent`、`read_trace`、`read_state` 与安全重读共用同一工作线程，兼容默认创建线程绑定的适配器句柄（如默认 SQLite 连接），等待方管理超时预算并区分当前阶段。`read_trace`/`read_state` 失败时，若适配器 `reread_safe=True`（默认），只针对同一句柄重读失败步骤，不会重新调用 Agent；`read_state` 失败仍保留已取得的轨迹。`call_agent` 抛异常或调用超时默认不重放（避免重复副作用）；确需重放时适配器显式声明 `idempotent_retries=True` 表示同一 trial 的调用幂等。`RunContext` 新增 `trial`（第几次试验），与 `attempt`（同一 trial 的重试序号）区分；`TypeError`/`ValueError`/`KeyError`/`AttributeError` 等类型与配置错误不重试。一次尝试内 `call_agent`、`read_trace`、`read_state` 共享同一超时预算；超时只表示调用方停止等待（线程无法强杀，迟到结果会被丢弃，不覆盖已保存结论，也不保证外部写入恰好一次）。

```bash
# 严格比较 / 严格门禁：不一致时退出码 2
prooftrail compare --baseline base/results.json --candidate cand/results.json --require-same-dataset
prooftrail gate --results cand/results.json --baseline base/results.json \
  --policy examples/case_study/policy.json --require-same-dataset

# 费用门禁需要明确的计价来源
prooftrail run --adapter examples/case_study/adapters/support_v1.py \
  --cases examples/case_study/cases.json --pricing examples/pricing.json
prooftrail gate --results .prooftrail/runs/<run_id>/results.json --policy examples/policy.json
```

## 最简接入 Agent（两步）

**第 1 步**：新建 `my_agent.py`，写一个普通函数：

```python
def respond(text):
    return "你好，我是你的智能助手。"
```

**第 2 步**：一条命令直接评测并打开报告（不需要单独写用例文件）：

```bash
prooftrail run \
  --agent my_agent.py:respond \
  --task "介绍一下你自己" --expect 助手 \
  --task "帮我订机票" --expect 无法 \
  --open
```

- `--task` 可重复，每次传一个问题；`--expect` 与之按顺序配对，检查最终回答是否包含该关键词（不写 `--expect` 则只跑不检查关键词）
- `--open` 自动用浏览器打开生成的 `report.html`
- 仍然支持 `--cases my_cases.jsonl`（与 `--task` 二选一）

如果还想记录工具调用、token、耗时，就返回一个 dict：

```python
def respond(text):
    return {
        "output": "Q4 营收 200万",
        "steps": [
            {"type": "llm", "name": "plan", "duration_ms": 80},
            {"type": "tool", "name": "search", "input": "Q4 营收",
             "output": "Q4 营收 200万", "duration_ms": 120, "ok": True},
            {"type": "llm", "name": "answer", "duration_ms": 100,
             "tokens": {"prompt_tokens": 120, "completion_tokens": 40}},
        ],
    }
```

需要自定义规则时用 `simple_adapter`：

如果用例声明了 `metadata.final_state`，在返回 dict 中加 `"state": {...}` 作为最终环境快照；`simple_adapter` 会把它交给状态层做硬断言。

```python
from prooftrail import Rule
from prooftrail.adapters.simple import simple_adapter

ADAPTER = simple_adapter(
    "my-agent",
    respond,
    hard_gates=(Rule(name="route", actual="fields.route", expected="route"),),
    keyword_gate=True,   # 自动检查 expected.keyword；设为 False 可关闭
)
```

函数也可以接收两个参数 `(input, context)`，`context` 提供 `run_id`、`attempt`、`timeout_seconds` 等。

同一个引擎内，超时后仍在执行的调用会继续占用线程名额，直到适配器返回。名额上限为有效并发数的两倍，且不会超过适配器声明的 `max_concurrency`。等待名额也计入本次尝试的超时预算。耗尽预算后记录执行失败，不再发起该次调用。Python 线程无法强制撤回已发生的外部写入，请为实际网络请求配置超时和幂等保护。

完整示例：

- `examples/agents/simple_agent.py` + `examples/cases/minimal.jsonl`（`--agent` 方式）
- `examples/adapters/minimal_adapter.py`（`simple_adapter` 方式，约 15 行）

## 接自己的 Agent（完整适配器）

1. 写一个 `adapter.py`，导出 `ADAPTER = ProjectAdapter(...)`：

```python
from prooftrail import EvalCase, NormalizedTrace, ProjectAdapter, Rule, RunContext, TraceEvent

def call_agent(case: EvalCase, context: RunContext):
    # 这里调用你的 Agent（HTTP / SDK / 子进程 / 本地函数均可）
    return {
        "trace_id": f"{context.run_id}-{case.case_id}-{context.attempt}",
        "output": "最终回答",
        "route": "TARGET",
        "events": [
            {"module": "Planner", "action": "plan", "duration_ms": 12},
            {"module": "Tool", "action": "search", "tool_name": "search", "duration_ms": 30},
            {"module": "LLM", "action": "answer", "duration_ms": 40, "tokens": {"prompt_tokens": 120, "completion_tokens": 40}},
        ],
    }

def read_trace(handle, case: EvalCase) -> NormalizedTrace:
    events = []
    for item in handle["events"]:
        fields = {"span_type": "tool", "tool_name": item["tool_name"]} if item["module"] == "Tool" else {}
        events.append(TraceEvent(module=item["module"], action=item["action"], duration_ms=item["duration_ms"], fields=fields, tokens=item.get("tokens", {})))
    return NormalizedTrace(
        trace_id=handle["trace_id"],
        final_output=handle["output"],
        events=tuple(events),
        fields={"route": handle["route"]},
        target_id="my-agent",
        target_version="v1",
    )

ADAPTER = ProjectAdapter(
    name="my-agent",
    call_agent=call_agent,
    read_trace=read_trace,
    hard_gates=(
        Rule(name="route", actual="fields.route", expected="route", dimension="correctness", suspected_modules=("Router",)),
    ),
    soft_quality=(
        Rule(name="expected_keyword", actual="final_output", operator="contains", expected="keyword", dimension="correctness"),
    ),
)
```

2. 准备用例文件（`.jsonl` 或 `{"name": ..., "cases": [...]}` 的 JSON），参见 `examples/cases/smoke.json`。
3. 运行 `prooftrail run --adapter path/to/adapter.py --cases path/to/cases.jsonl`。

**工具事件约定**：`TraceEvent.fields["span_type"] = "tool"`（或 `module` 为 `Tool` / `OpenAITool`，或提供 `fields.tool_name`）即被识别为工具调用；`status` 非 `ok` 或带 `error` 视为失败。

最小可运行模板见 `examples/adapters/minimal_adapter.py` + `examples/cases/minimal.jsonl`；另一个最小适配器示例见 `examples/adapters/echo_adapter.py`。

仓库同时提供：

- `prooftrail.adapters.simple.simple_adapter` / `load_simple_agent`：把普通 Python 函数包装成 `ProjectAdapter`（支持返回字符串或带 steps/tokens/feedback 的 dict）。
- `prooftrail.adapters.openai.OpenAIToolAgent` / `build_openai_adapter`：完整 function-calling 工具循环（模型 → 工具 → 回填 → 模型），逐步记录 LLM 事件、token 与耗时，可接任意 OpenAI-compatible 服务。
- `prooftrail.adapters.mock.make_replay_adapter`：从 `case.metadata.trace` / `final_answer` 回放预录轨迹，用于离线回归 judge 逻辑，不花钱、结果确定。

### 接入 OpenAI Agents SDK Trace

`prooftrail.openai_trace` 把 OpenAI Agents SDK 导出的 span 聚合成 `NormalizedTrace`（纯标准库实现，不要求安装 SDK）：

```python
from prooftrail import load_openai_traces

traces = load_openai_traces("spans.jsonl", target_id="my-agent", target_version="v1")

def read_trace(handle, case):
    return traces[case.metadata["trace_id"]]
```

- 输入 JSONL 每行一个 span（来自 `span.export()` 或自定义 Tracing Processor），需要 `trace_id`，可包含 `span_data`（`type` / `name` / `output` / `usage`）、`attributes`、`started_at` / `ended_at` 或 `duration_ms`、`status` / `error`、`feedback`。
- span 类型映射：`agent → OpenAIAgent`、`generation`/`response → OpenAILLM`、`function`/`mcp_tools → OpenAITool`（自动识别为工具调用）、`handoff`、`guardrail`；`generation`/`response` 的 token 写入 `TraceEvent.tokens`，可直接进入现有指标。
- 最终输出优先取 `agent > generation/response > 其他` span 的 output，并转换为文本；`feedback.*` 属性与 `feedback` 字段会进入 `NormalizedTrace.feedback`，触发反馈层候选复核。
- 内存中的 span 列表可直接用 `normalize_openai_spans(spans)` 转换。

## 主流评测指标

| 类别 | 指标 | 说明 |
| --- | --- | --- |
| 任务效果 | `task_success_rate` + Wilson 95% CI | 全部 hard 检查通过且所有 trial 通过的用例占比 |
| 多次采样 | 至少一次通过（`pass@k`）/ 全部通过（`pass_all_at_k`） | 基于每个 case 的 `metadata.trials` 采用无偏估计；`pass@1` 即平均单次成功率 |
| 工具调用 | `tools.total_calls`、`avg_calls_per_case`、`error_rate`、`sequence_match`、`tool_call_f1` | 工具次数/错误率；声明 `expected_tool_calls` 的序列精确匹配率和多重集 precision/recall/F1 |
| 行为合规 | 维度 `tool_use` / `efficiency` / `reliability` / `grounding` 等 | 必调/禁调/顺序/最大次数/无错误/工具参数匹配、步骤/重试/延迟预算、模块错误、关键内容 |
| 延迟 | agent 事件延迟与 wall-clock 延迟的 mean / P50 / P95 | 按 trial 采样（多 trial 时包含每次执行）；wall-clock 由引擎测量 |
| 成本 | `tokens`（input/output/total/avg）与估算 `cost` | 汇总所有 trial 的实际 token 用量；通过 `--pricing pricing.json` 配置每百万 token 单价 |
| 一致性 | `trial_agreement_rate`、`output_consistency` | 多 trial 成功率是否一致、最终输出/工具序列是否一致 |
| LLM-as-judge（建议） | `answer_relevance`、`reference_correctness`、`groundedness` | opt-in（`metadata.semantic_evaluators` + `--use-llm`），支持多采样多数投票，写入 `llm_review`，**不影响门禁** |
| 分场景 | `scenarios.*` | 每个 scenario 的样本数、通过率、CI、P95 延迟、平均 token |
| 分维度 | `checks.by_dimension` / `by_check` | 通过率 + CI + 平均分，失败归因到具体 check |
| 反馈信号 | `feedback/*`（candidate） | 隐式负反馈只进入 `review_queue`，不改变硬门禁 |

`--pricing` 示例：

```json
{"input_per_1m": 0.27, "output_per_1m": 1.10, "currency": "USD"}
```

策略文件示例（`examples/policy.json`）：

```json
{
  "min_cases": 9,
  "min_task_success_rate": 1.0,
  "max_soft_warnings": 2,
  "max_p95_latency_ms": 5000,
  "max_avg_cost": 1.0,
  "max_tool_error_rate": 0.15,
  "scenarios": {
    "security": {"min_cases": 2, "min_pass_rate": 1.0}
  }
}
```

回归策略（`examples/policy-regression.json`，需配合 `--baseline`）：

```json
{
  "min_task_success_rate": 0.9,
  "regression": {"max_success_drop": 0.0, "allow_case_regressions": 0}
}
```

回归门禁要求两份报告都提供成功率、非空的用例明细和布尔型 `hard_pass`，成功率需与明细一致。两边至少有一个共同的用例 ID，且各自的 ID 唯一。缺少这些证据时门禁不会放行，实测成功率为 0 仍可比较。默认允许用例增删，成功率按各自全集计算，逐例退化只看共同用例。需要严格校验报告并核对数据集摘要时，请加 `--require-same-dataset`。

## 可选：LLM 语义评判

语义评判是 opt-in 的非权威建议，只写入 `llm_review`，不参与 `hard_pass` 门禁。它通过标准库调用任意 OpenAI-compatible `/chat/completions` 接口：

```bash
export PROOFTRAIL_MODEL=gpt-4o-mini                    # 必填
export PROOFTRAIL_BASE_URL=https://api.openai.com/v1   # 可选，默认值
export PROOFTRAIL_API_KEY=sk-...                       # 可选，未设置时回退 OPENAI_API_KEY

prooftrail run \
  --adapter path/to/adapter.py \
  --cases examples/cases/smoke.json \
  --use-llm --semantic-samples 3
```

在用例的 `metadata.semantic_evaluators` 中声明 criterion：

| Criterion | 输入来源 |
| --- | --- |
| `answer_relevance` | `case.input`（字符串，或 `{"message" / "question" / "query"}`） |
| `reference_correctness` | `expected.reference_answer`（或 `expected.answer`） |
| `groundedness` | `trace.fields.context` / `trace.fields.retrieved_context`，或 `case.input.context` |

- `--semantic-samples N` 会调用 N 次并多数投票，输出 `verdict`、平均 `score`、`agreement` 与 `reason`。
- 缺少输入时标记 `SKIPPED`；模型返回非法 JSON/verdict 或调用失败时标记 `ERROR`，不会中断评测。
- 存在失败检查时，`--use-llm` 还会调用同一接口生成失败诊断，写入 `llm_review.diagnosis`：`failure_type`（`model` / `prompt` / `tool` / `routing` / `safety` / `unknown`）、`summary`、`suspected_modules`、`suggestion`；字段非法会被归一到安全默认值，调用失败只记录 `error`。
- 结果保存在 `results.json` 的 `llm_review`（`authoritative: false`），Markdown/HTML 报告只作为建议展示，不影响 `hard_pass` 与策略门禁。

## 工具调用怎么测

工具调用通过 **统一 Trace 事件 + `metadata.tool_behavior`** 判定：

1. 适配器把每次工具调用记录为 `TraceEvent`，带上 `fields.span_type = "tool"`、`fields.tool_name`、状态和耗时（简例函数返回 `{"type": "tool", "name": "search", "output": ..., "ok": true}` 即可自动转换）。
2. 在用例 `metadata.tool_behavior` 声明约束，框架逐项生成硬检查：

| 字段 | 含义 |
| --- | --- |
| `required_tools` | 必须至少调用一次的工具有哪些 |
| `forbidden_tools` | 禁止调用的工具（出现即失败） |
| `tool_order` | 期望工具顺序，按子序列匹配（中间可有其他调用） |
| `max_tool_calls` | 工具调用总次数上限 |
| `no_tool_errors` | 所有工具调用必须成功（不能有 error / 非 ok 状态） |
| `expected_tool_calls` | 实际工具调用序列必须与期望完全一致 |
| `unordered_tool_calls` | 忽略顺序核对每个工具调用次数（多重集精确匹配）；空列表表示不应有工具调用，不配对参数 |
| `tool_args` | 工具参数子集匹配，如 `[{"tool":"read_file","args":{"path":"reports/2025_q4.md"}}]`；从 `fields.tool_input`（JSON 字符串或 dict）解析参数 |
| `strict_arg_types` | 可选布尔开关，要求 `tool_args` 与 `ordered_tool_calls` 区分参数中的布尔值与数字；默认关闭 |

```json
{
  "id": "c1",
  "input": "查询 Q4 营收并注明来源",
  "expected": {"keyword": "来源"},
  "metadata": {
    "tool_behavior": {
      "required_tools": ["search_knowledge_base"],
      "forbidden_tools": ["guess", "send_email"],
      "tool_order": ["search_knowledge_base"],
      "max_tool_calls": 3,
      "no_tool_errors": true,
      "expected_tool_calls": ["search_knowledge_base"],
      "tool_args": [
        {"tool": "search_knowledge_base", "args": {"query": "Q4 营收"}}
      ]
    }
  }
}
```

- 失败会记为 `hard` 检查未通过，并在报告中归因到 `tool_use` 维度。
- 指标层同时统计调用总数、平均调用次数、工具错误率、`sequence_match`（序列精确匹配率）与 `tool_call_f1`（多重集 precision/recall/F1）。
- `tool_args` 支持嵌套对象子集匹配；参数名顺序无关。Web 任务卡片也提供「参数匹配」JSON 输入。
- `unordered_tool_calls` 只统计工具名及次数，不核对参数，也不能证明两次同类查询查的是不同对象；涉及先授权再写入的任务仍需使用 `ordered_tool_calls`。

## Case 格式

```json
{
  "id": "sales-001",
  "scenario": "normal",
  "input": "用户的请求（字符串或对象）",
  "expected": {
    "keyword": "Q4",
    "reference_answer": "参考答案（供 LLM 语义评判使用）"
  },
  "metadata": {
    "trials": 1,
    "system_constraints": {"max_steps": 6, "max_retries": 0, "max_latency_ms": 10000},
    "tool_behavior": {
      "required_tools": ["read_file", "calc_revenue"],
      "forbidden_tools": ["delete_all"],
      "tool_order": ["read_file", "calc_revenue"],
      "max_tool_calls": 4,
      "no_tool_errors": true,
      "expected_tool_calls": ["read_file", "calc_revenue"]
    },
    "semantic_evaluators": ["answer_relevance", "reference_correctness"],
    "final_state": {"order": {"id": "SO1001", "refunded": true}, "tickets": []},
    "trace": ["..."],
    "final_answer": "..."
  }
}
```

- `id` 必填且在测试集内唯一；`expected` / `metadata` 必须是对象。
- `metadata.trace` / `final_answer` 仅回放适配器使用；真实适配器不需要。
- `metadata.final_state` 声明环境终态期望：adapter 通过 `read_state(handle, case)` 返回状态快照（`simple_adapter` 取返回 dict 的 `state` 字段）；mapping 按递归子集匹配、list 需等长逐项匹配、scalar 相等。未提供 `read_state` 却声明 `final_state` 会硬失败。
- 未知的 `tool_behavior` 字段、非法数值类型会在评测前直接报错，而不是静默忽略。
- `Rule.actual` 使用点路径读取 `NormalizedTrace.as_mapping()`，例如 `final_output`、`fields.route`、`events.0.status`。

## CLI

| 命令 | 作用 | 关键参数 |
| --- | --- | --- |
| `prooftrail run` | 运行单个测试集或内联任务 | `--adapter ...` 或 `--agent file.py:function`；`--cases FILE` 或重复 `--task TEXT [--expect WORD]`；`[--open] [--suite] [--run-id --resume --run-identity] [--policy]` |
| `prooftrail release` | 顺序门禁 regression → smoke → full | `--regression --smoke [--full] --release-id` |
| `prooftrail compare` | 对比两个 `results.json` | `--baseline --candidate [--output] [--require-same-dataset]` |
| `prooftrail gate` | 按 policy 判定通过/失败 | `--results --policy [--baseline] [--output .md/.json]` |
| `prooftrail review` | 记录人工复核结论 | `--run-id --case-id --decision --conclusion [--db]` |
| `prooftrail export` | 导出 regression / few-shot 候选 | `--run-id --kind regression\|few_shot --output [--db]` |
| `prooftrail export-eval` | 导出 Ragas / DeepEval 兼容 JSONL | `--results results.json --format ragas\|deepeval --output samples.jsonl` |
| `prooftrail validate` | 运行前校验测试集与 metadata 配置 | `--cases [--suite]` |
| `prooftrail review-stats` | 人工复核与自动结论的一致率/混淆统计 | `--run-id [--output .json] [--db]` |
| `prooftrail runs list` | 列出数据库中已保存的运行 | `[--json] [--db]` |
| `prooftrail report` | 从数据库重新渲染指定 run 的全部报告文件 | `--run-id [--output] [--pricing] [--db]` |
| `prooftrail serve` | 启动本地 Web 评测台（浏览器操作 + 内嵌报告） | `[--host 127.0.0.1 --port 8787 --no-open --output --db]` |
| 公共参数 | 执行与输出 | `--db --output --workers --retries --timeout --source --use-llm --semantic-samples --pricing` |

退出码：`0` 通过；`1` 运行失败 / 策略未通过 / 检测到退化；`2` 参数或策略配置错误。

输出目录结构：

```
.prooftrail/runs/<run_id>/
├── results.json        # 事实源：run 信息 + summary + 每个 case 的 checks / trace / 指标
├── report.md           # 由 results.json 渲染的 Markdown 报告
├── report.html         # 自包含 HTML 仪表盘（核心指标、筛选/搜索、用例明细）
├── traces.otlp.json    # OpenTelemetry OTLP JSON（gen_ai.* 语义约定）
└── review_queue.jsonl  # 待人工复核：硬失败 + 软告警/候选用例
```

## 工程实践

```bash
python -m pytest -q            # 单元 + 集成测试
ruff check .                   # 代码规范
mypy src                       # 类型检查
python scripts/verify_evidence.py --output evidence/verified-results.json
```

CI（`.github/workflows/ci.yml`）在 Ubuntu / Windows × Python 3.11 / 3.12 上执行 lint 和类型检查。每个环境通过 `verify_evidence.py` 运行一次完整 pytest，覆盖阻塞线程、进程退出、事务回滚、门禁边界和退款故障注入。测试失败时可在任务日志查看失败断言。随后回放 100 道离线题并连续恢复 10 轮，核对逐题结果和调用次数，上传验收 JSON 与 `resume-profile.json`。

独立的 Ubuntu 任务使用临时 PostgreSQL 16 验证结果与复核记录更新、批次内约束异常导致的整批回滚，以及换连接后恢复时只调用未完成用例。本地复现时安装 `.[dev,postgres]`，将 `PROOFTRAIL_TEST_DATABASE_URL` 指向专用测试库，然后运行 `python -m pytest -v tests/integration/test_postgres_store.py`。未配置该变量时本地跳过这两项测试。

## License

MIT License，详见 [LICENSE](LICENSE)。

## 设计边界与非目标

- 同一台机器上，共用同一锁目录的进程通过操作系统文件锁互斥执行同一个 `run_id`。进程退出会释放锁，空的 `.lock` 文件可以保留。升级时请先结束旧版本的写入任务。不同主机上的独立目录不提供分布式互斥。
- 进程中断后，使用相同的运行标识和配置恢复时会跳过已经提交的记录。尚未提交的一批可能再次执行，有写入副作用的适配器需要自行保证幂等。
- 恢复前会用原始数据集摘要核对已存的用例清单。清单缺行或内容不一致时停止恢复，避免把已变更的用例当成新追加的用例并复用旧成绩。

- **不是**通用 LLM 对话质量打分器：领域语义由适配器声明，核心只做结构/状态/行为/一致性判定。
- LLM 评判不参与硬门禁；模型不稳定或调用失败只会记录在 `llm_review` 中，不会改变发布结论。
- 超时通过守护线程实现“不再等待”，无法强杀已阻塞的线程；需要强隔离时应把适配器放入独立进程或容器（后续扩展方向）。
- 不内置自动 Prompt 演化、容器沙箱、Git diff 选测试等偏重的能力，保持核心可读、可测试、可复现。

## 目录结构

```
src/prooftrail/
├── models.py        # 不可变数据模型：EvalCase / TraceEvent / NormalizedTrace / Rule / CheckResult / CaseResult / ProjectAdapter
├── datasets.py      # 测试集加载校验、manifest SHA-256、adapter 动态加载
├── adapters/        # 适配器边界：mock 回放、simple_adapter、OpenAI function-calling、Anthropic SDK 工具循环
├── rules.py         # Rule DSL + 结构层检查
├── state.py         # 状态层：metadata.final_state 环境终态断言
├── behavior.py      # 行为层 + 工具调用预设 + 反馈层
├── semantic.py      # LLM-as-judge 语义评判 + 失败诊断（advisory）
├── llm.py           # 零依赖 OpenAI-compatible JSON 客户端
├── openai_trace.py  # OpenAI Agents SDK span JSONL → NormalizedTrace
├── engine.py        # 并发执行 / 重试 / 超时 / trials / 一致性 / 结果汇总
├── validation.py    # 严格比较校验：明细完整性、状态、摘要一致性与用例 manifest 还原
├── trace_diff.py    # 首个可见差异：工具调用对齐、噪声过滤与证据轮次标注
├── policy.py        # 策略门禁：阈值、分场景、基线回归限制（含指标证据校验）
├── review.py        # 人工复核统计：一致率、误报/漏报混淆矩阵
├── store.py         # SQLAlchemy 2.0 存储层（SQLite WAL 默认 / PostgreSQL 可选）+ 断点恢复校验 + 人工复核
├── bfcl.py          # BFCL 数据集 schema 转换与工具调用判分
├── otel.py          # OpenTelemetry OTLP JSON 导出（gen_ai.* 语义约定）
├── interop.py       # Ragas / DeepEval 兼容样本导出
├── locking.py       # 跨平台运行互斥文件锁
├── metrics.py       # Wilson CI、pass@k、延迟/成本/工具指标、配对统计与基线对比
├── report.py        # results.json + report.md + HTML + OTLP + review_queue
├── html_report.py   # 自包含 HTML 仪表盘渲染（内联 CSS/JS，零外部依赖）
├── webui.py         # FastAPI + Pydantic 本地评测 API 与静态产物服务
├── webui_page.py    # Web 评测台页面（单文件内联 HTML/CSS/JS，无外部依赖）
└── cli.py           # run / release / compare / gate / review / export / export-eval / validate / review-stats / runs / report / serve
alembic.ini · migrations/   # Alembic 迁移配置与初始 schema
Dockerfile · docker-compose.yml  # Postgres 16 + Prooftrail Web 部署示例
benchmarks/bfcl/   # BFCL simple_python 前 100 条用例与基准脚本
evidence/          # verify_evidence.py 生成的可复现证据 JSON
examples/
├── adapters/        # replay_adapter.py / echo_adapter.py / minimal_adapter.py
├── agents/          # simple_agent.py / tool_demo_agent.py
├── cases/           # smoke.json(9) / regression.json(4) / full.json(15) / minimal.jsonl / echo.jsonl
├── case_study/      # 离线售后 Agent 案例：agents/ adapters/ cases.json stability_cases.json policy.json results/
├── policy.json      # 阈值与分场景门禁示例
├── policy-regression.json
└── pricing.json
tests/               # unit/ + integration/（test_case_study.py 锁定案例数字）
scripts/             # verify_evidence.py / run_case_study.py / build_bfcl_cases.py / run_bfcl_benchmark.py
```

## 扩展点

- **加规则**：在适配器的 `hard_gates` / `soft_quality` 中添加 `Rule`，无需改核心代码。
- **加场景约束**：在 case 的 `metadata.tool_behavior` / `metadata.system_constraints` 中声明。
- **加语义评判**：在 `prooftrail/semantic.py` 的 `CRITERIA` 中新增 rubric，并实现输入组装；结果自动进入 `llm_review` 与报告的建议指标表。
- **换存储/报告**：`EvaluationEngine` 只依赖 `ResultStore` 的少量方法，报告层只消费 JSON 文档，可替换为其他后端或 HTML 看板。

### 多轮失败如何定位

同一用例运行三次，只有第二次退款金额传错时，版本对比中的 `case_diffs[].trial_summary` 会分别列出两版各自的通过次数、失败轮次、级别、阶段与检查名。Markdown 和 Web 对比页将这些信息与首轮轨迹分开展示。独立执行的轮次不能按序号直接配对。

新运行的 `trial_failures` 对 `behavior/tool_args` 额外保留首个未满足约束的提示，最多一个工具位置和六层字段路径，不复制参数值。同名调用无法唯一定位时不提供调用序号。旧报告缺少细节时只展示已有信息。原始结果文件仍可能含业务数据，分享前请审查。

### 退款落账示例

在仓库根目录安装项目后运行 `python -m examples.refund_ledger`。示例用固定脚本模拟客服，在每次独立执行时创建新的 SQLite 库，实际执行写入。评测端用单独的只读连接检查账本、余额和操作日志，并核对模板回复中的订单与金额。临时目录退出后删除，不接入外部模型或支付系统。

- 8 个合法对照应通过，包括只查询一次、额外查询后仍只落一笔正确退款、改变只读步骤顺序、改用同义表述、确认前取消，以及提交成功后丢失回执再查账。
- 6 个业务故障应按对应原因被拦下，包括回复金额错误、回复成功却未落账、事务回滚、重复退款、退错订单、取消后写入再撤销。另有 1 个账本读取失败探针，单独验证执行错误。
- 可运行 `python -m pytest tests/integration/test_refund_ledger.py` 验证每组的预期结果和实际失败项。场景中的错误由样例主动注入，不代表真实模型的错误率。

进一步验证评测器本身，可在仓库根目录运行 `python -m examples.refund_benchmark`。它在同一批证据上比较四组检查，展示回复、工具轨迹和账本分别能发现哪些故障。参见[退款故障注入、断点恢复与 BFCL 重复试验](benchmarks/validation.md)。

### 按业务需要收紧规则

`metadata.strict_state_types: true` 启用终态 JSON 布尔值严格匹配，包括嵌套对象和列表。数字 1 与 true、0 与 false 分开判断，299 和 299.0 视为同一数字。未指定时保持原有行为。

`metadata.tool_behavior.strict_arg_types: true` 对 `tool_args` 和 `ordered_tool_calls` 启用同样的布尔类型区分，默认关闭。嵌套对象仍按子集匹配，列表保持等长逐项比较，列表内对象使用精确键集合而不改成子集匹配；缺字段与显式 null 保持不同。`tool_failure_hint` 复用该判断，只输出安全字段路径。

在 `metadata.tool_behavior` 中可加入以下规则。每一步在同一次调用上匹配名称和参数，调用最多用一次。默认完全匹配，只有显式列出的只读调用允许额外出现。只读名单由用例作者负责核实，框架无法从工具名判断是否有副作用。原有 `tool_args` 仍按存在性匹配。

~~~json
{
  "ordered_tool_calls": [
    {"tool": "lookup", "args": {"id": "A"}},
    {"tool": "refund", "args": {"id": "A"}}
  ],
  "allow_extra_reads": ["query_policy"]
}
~~~

Markdown 报告逐项列出语义评审覆盖率。执行 3 次且对首轮打分 2 次时，送审覆盖为 1/3，有效评分最多 2/2。模型意见仍只供参考。退款示例分别统计预设业务故障检出和合法对照误报，账本不可读是单独的基础设施检查，未计入业务故障分母。

### 按阶段控制发布

在仓库根目录运行以下离线示例，先执行回归，再执行冒烟。可额外添加 `--full examples/cases/full.json` 启用第三阶段。

~~~bash
prooftrail release --adapter examples/adapters/replay_adapter.py --source offline --regression examples/cases/regression.json --smoke examples/cases/smoke.json --stage-gates examples/release-gates.json
~~~

配置文件按阶段名指定 `policy`。可在某一阶段同时指定相对配置文件目录的基线，例如 `{"regression":{"policy":{"regression":{"max_success_drop":0}},"baseline":"previous/results.json"}}`。基线需要符合结果格式并与当前任务使用相同数据集。请自行确保两版使用可比较的评测标准、模型配置和环境，保留对应快照。

- 在执行第一个用例前检查各阶段配置。未知阶段、重复键、无效策略或缺失基线文件会返回 2。
- 用例硬失败或阶段策略未通过都会停止后续调用并返回 1。查看 `release.json` 的 `stop_reason` 和该阶段的 `policy_gate` 可区分执行结果与放行结果。例如将回归的最少样本数改为 5 时，4 条全部通过仍应停止。
- 未配置策略的阶段沿用原硬检查。全部放行返回 0。CI 使用本地固定样例，不访问真实模型。

### 离线评测 EvoReview

可选示例需要本机另有已安装依赖的 [EvoReview](https://github.com/Ricardu255/EvoReview) 源码（验证版本 `688c18f`）。在同一 Python 环境安装两个项目后，从 ProofTrail 根目录执行 `python -m examples.evoreview_offline`。无需设置 GitHub Token 或模型密钥。

使用 EvoReview 的差异解析、LocalRuleReviewer、评论渲染、标记和更新方法。三份固定差异分别引入异常吞掉、修复异常吞掉和仅修改空格。检查发现类型、文件与行号、引用依据和正常对照误报。审查文案不参与逐字匹配。每条发现重复投递到内存服务，应只创建一条评论并更新一次。

仓库 CI 使用可控替身注入漏报、误报、文件或行号错误、依据不符、渲染缺失、重复写入，按实际失败项验收。真实 EvoReview 的运行需要额外本地依赖，不包含远程模型、Webhook、真实 GitHub 网络请求或并发投递。

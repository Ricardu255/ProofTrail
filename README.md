# ProofTrail

一个可插拔、可回归的 LLM Agent 评测框架：**适配器隔离领域 Agent，标准化 Trace 上做分层判定；确定性规则作为硬门禁，LLM 评判只做非权威建议；执行层支持并发、超时、重试、断点恢复与数据哈希校验；输出结构化 JSON 与统计报告。**

零运行时依赖（仅 Python 标准库），适合作为 Agent 上线前的回归门禁与效果对比工具。

## 核心特性

- **适配器解耦**：领域项目只需提供 `call_agent(case, context)` 和 `read_trace(handle, case) -> NormalizedTrace`，加上声明式 `hard_gates` / `soft_quality` 规则。核心层不感知业务实现。
- **分层判定**
  - 结构层 `structure`：`trace_id`、`final_output` 非空校验 + 适配器声明的 `Rule` DSL（点路径读取、`eq/ne/contains/not_contains/max/min/in/exists/regex`）。
  - 行为层 `behavior`：步骤数、重试次数、延迟预算、连续重复事件、模块错误；工具调用预设（必调、禁调、调用顺序子序列、最大调用次数、无工具错误、工具序列精确匹配）。
  - 一致性层 `consistency`：多 trial 时比较最终输出与工具调用序列。
- **三级结论**：`hard`（发布门禁）、`soft`（质量告警）、`candidate`（人工复核候选）。**LLM 语义评判只写入 `llm_review`，永远不会影响硬门禁。**
- **主流评测指标**（详见下方指标表）：任务成功率 + Wilson 95% 置信区间、pass@k / pass^k、工具调用精确匹配、延迟 P50/P95、Token 与成本、维度通过率、trial 一致性、LLM-as-judge 建议指标。
- **执行完整性**：有界并发（2×workers 在途窗口）、单 case 超时、重试、执行异常转硬失败、`trace_id` 全局唯一校验、SQLite WAL 分批持久化、规范化 case manifest SHA-256、断点恢复（拒绝配置/数据集变化，允许追加新 case）。
- **门禁流程**：`release` 顺序执行 regression → smoke → full，任一硬门禁失败立即停止。
- **可复现证据**：`scripts/verify_evidence.py` 输出机器可读 JSON，不依赖任何 API Key。

## 架构

```mermaid
flowchart LR
    subgraph Domain["领域适配层"]
        A[call_agent] --> B[read_trace]
        B --> C[NormalizedTrace / TraceEvent]
        D[hard_gates / soft_quality Rules]
    end

    subgraph Core["核心评测层"]
        C --> E[structure checks]
        C --> F[behavior & tool checks]
        C --> G[consistency checks]
        D --> E
        E --> H[CaseResult / CheckResult]
        F --> H
        G --> H
        C -.-> S[semantic evaluators<br/>advisory only]
    end

    subgraph Runtime["执行与存储"]
        R[EvaluationEngine<br/>bounded concurrency / retries / timeout] --> H
        H --> ST[(SQLite WAL<br/>runs / case_results / run_cases)]
    end

    subgraph Output["输出层"]
        ST --> M[metrics: Wilson, pass@k, P95, tokens/cost]
        M --> J[results.json · 事实源]
        J --> MD[report.md]
        J --> CMP[compare / baseline diff]
    end
```

依赖方向：`cli → engine → (rules, behavior, semantic, metrics, store)`；`models` 位于最底层；judge/check 是纯函数，报告只消费结构化结果。

更多设计说明见 [docs/architecture.md](docs/architecture.md) 与 [docs/design-decisions.md](docs/design-decisions.md)。

## 安装

要求 Python ≥ 3.11。

```bash
python -m pip install -e .
# 开发依赖（pytest / ruff / mypy）
python -m pip install -e ".[dev]"
# 可选：真实 OpenAI-compatible Agent 适配器
python -m pip install -e ".[openai]"
```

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
```

其他常用命令：

```bash
# 对比两次运行，检测基线退化（退化时退出码为 1）
prooftrail compare \
  --baseline .prooftrail/runs/<base_run>/results.json \
  --candidate .prooftrail/runs/<cand_run>/results.json

# 分阶段发布门禁：regression → smoke → full，失败即停
prooftrail release \
  --adapter examples/adapters/replay_adapter.py \
  --regression path/to/regression.jsonl \
  --smoke path/to/smoke.jsonl \
  --full path/to/full.jsonl \
  --source offline

# 断点恢复：同一 run_id + run_identity 复用已完成 case
prooftrail run --adapter ... --cases ... --run-id my-run --run-identity agent-v1 --resume
```

退出码：`0` 通过 / `1` 存在硬失败（或 compare 检测到退化）。

## 接自己的 Agent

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

仓库同时提供：

- `prooftrail.adapters.openai.OpenAIToolAgent` / `build_openai_adapter`：完整 function-calling 工具循环（模型 → 工具 → 回填 → 模型），逐步记录 LLM 事件、token 与耗时，可接任意 OpenAI-compatible 服务。
- `prooftrail.adapters.mock.make_replay_adapter`：从 `case.metadata.trace` / `final_answer` 回放预录轨迹，用于离线回归 judge 逻辑，不花钱、结果确定。

## 主流评测指标

| 类别 | 指标 | 说明 |
| --- | --- | --- |
| 任务效果 | `task_success_rate` + Wilson 95% CI | 全部 hard 检查通过且所有 trial 通过的用例占比 |
| 多次采样 | `pass@k` / `pass_all_at_k`（即 pass^k） | 基于每个 case 的 `metadata.trials` 采用无偏估计；`pass@1` 即平均单次成功率 |
| 工具调用 | `tools.total_calls`、`avg_calls_per_case`、`error_rate`、`sequence_match` | 工具次数/错误率；声明 `expected_tool_calls` 的序列精确匹配率 |
| 行为合规 | 维度 `tool_use` / `efficiency` / `reliability` / `grounding` 等 | 必调/禁调/顺序/最大次数/无错误、步骤/重试/延迟预算、模块错误、关键内容 |
| 延迟 | agent 事件延迟与 wall-clock 延迟的 mean / P50 / P95 | wall-clock 由引擎测量；事件延迟来自 Trace |
| 成本 | `tokens`（input/output/total/avg）与估算 `cost` | 通过 `--pricing pricing.json` 配置每百万 token 单价 |
| 一致性 | `trial_agreement_rate`、`output_consistency` | 多 trial 成功率是否一致、最终输出/工具序列是否一致 |
| LLM-as-judge（建议） | `answer_relevance`、`reference_correctness`、`groundedness` | opt-in（`metadata.semantic_evaluators` + `--use-llm`），支持多采样多数投票，写入 `llm_review`，**不影响门禁** |
| 分场景 | `scenarios.*` | 每个 scenario 的样本数、通过率、CI、P95 延迟、平均 token |
| 分维度 | `checks.by_dimension` / `by_check` | 通过率 + CI + 平均分，失败归因到具体 check |

`--pricing` 示例：

```json
{"input_per_1m": 0.27, "output_per_1m": 1.10, "currency": "USD"}
```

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
    "trace": ["..."],
    "final_answer": "..."
  }
}
```

- `id` 必填且在测试集内唯一；`expected` / `metadata` 必须是对象。
- `metadata.trace` / `final_answer` 仅回放适配器使用；真实适配器不需要。
- 未知的 `tool_behavior` 字段、非法数值类型会在评测前直接报错，而不是静默忽略。
- `Rule.actual` 使用点路径读取 `NormalizedTrace.as_mapping()`，例如 `final_output`、`fields.route`、`events.0.status`。

## CLI

| 命令 | 作用 | 关键参数 |
| --- | --- | --- |
| `prooftrail run` | 运行单个测试集 | `--adapter --cases [--suite] [--run-id --resume --run-identity]` |
| `prooftrail release` | 顺序门禁 regression → smoke → full | `--regression --smoke [--full] --release-id` |
| `prooftrail compare` | 对比两个 `results.json` | `--baseline --candidate [--output]` |
| 公共参数 | 执行与输出 | `--db --output --workers --retries --timeout --source --use-llm --semantic-samples --pricing` |

输出目录结构：

```
.prooftrail/runs/<run_id>/
├── results.json   # 事实源：run 信息 + summary + 每个 case 的 checks / trace / 指标
└── report.md      # 由 results.json 渲染的 Markdown 报告
```

## 工程实践

```bash
python -m pytest -q            # 单元 + 集成测试
ruff check .                   # 代码规范
mypy src                       # 类型检查
python scripts/verify_evidence.py --output evidence/verified-results.json
```

CI（`.github/workflows/ci.yml`）在 Ubuntu / Windows × Python 3.11 / 3.12 上执行 lint、类型检查、测试，并上传可复现证据 JSON。

## 设计边界与非目标

- **不是**通用 LLM 对话质量打分器：领域语义由适配器声明，核心只做结构/行为/一致性判定。
- LLM 评判不参与硬门禁；模型不稳定或调用失败只会记录在 `llm_review` 中，不会改变发布结论。
- 超时通过守护线程实现“不再等待”，无法强杀已阻塞的线程；需要强隔离时应把适配器放入独立进程或容器（后续扩展方向）。
- 不内置自动 Prompt 演化、容器沙箱、Git diff 选测试等偏重的能力，保持核心可读、可测试、可复现。

## 目录结构

```
src/prooftrail/
├── models.py        # 不可变数据模型：EvalCase / TraceEvent / NormalizedTrace / Rule / CheckResult / CaseResult
├── datasets.py      # 测试集加载校验、manifest SHA-256、adapter 动态加载
├── adapters/        # 适配器边界：mock 回放、OpenAI function-calling、示例
├── rules.py         # Rule DSL + 结构层检查
├── behavior.py      # 行为层 + 工具调用预设
├── semantic.py      # LLM-as-judge 语义评判（advisory）
├── llm.py           # 零依赖 OpenAI-compatible JSON 客户端
├── engine.py        # 并发执行 / 重试 / 超时 / trials / 一致性 / 结果汇总
├── store.py         # SQLite WAL 持久化 + 断点恢复校验
├── locking.py       # 跨平台运行互斥文件锁
├── metrics.py       # Wilson CI、pass@k、延迟/成本/工具指标、基线对比
├── report.py        # results.json + report.md + 对比报告
└── cli.py           # run / release / compare
examples/
├── adapters/        # replay_adapter.py / echo_adapter.py
└── cases/           # smoke.json / echo.jsonl
tests/               # unit/ + integration/
scripts/verify_evidence.py
```

## 扩展点

- **加规则**：在适配器的 `hard_gates` / `soft_quality` 中添加 `Rule`，无需改核心代码。
- **加场景约束**：在 case 的 `metadata.tool_behavior` / `metadata.system_constraints` 中声明。
- **加语义评判**：在 `prooftrail/semantic.py` 的 `CRITERIA` 中新增 rubric，并实现输入组装；结果自动进入 `llm_review` 与报告的建议指标表。
- **换存储/报告**：`EvaluationEngine` 只依赖 `ResultStore` 的少量方法，报告层只消费 JSON 文档，可替换为其他后端或 HTML 看板。

# 架构说明

## 1. 分层与依赖方向

```text
CLI (cli.py)
  └─> 编排层 engine.py
        ├─> 判定层 rules.py / behavior.py / semantic.py
        ├─> 指标层 metrics.py
        ├─> 存储层 store.py / locking.py
        └─> 数据模型 models.py（最底层，无内部依赖）

report.py 只消费 engine 产出的 JSON 文档；adapters/ 是唯一外部边界。
```

约束：

- `models.py` 只包含不可变数据模型与序列化工具，不导入任何内部业务模块。
- `rules.py` / `behavior.py` 是纯函数：输入 `(EvalCase, NormalizedTrace)`，输出 `list[CheckResult]`，不做 I/O。
- `semantic.py` 依赖注入的 `reviewer` 协议，不直接读取环境变量或发起网络请求；网络细节在 `llm.py`。
- `engine.py` 不依赖 CLI、报告格式或具体 Agent 实现；结果以 JSON 可序列化字典返回。
- 报告层不重新计算判定，只读取 `results.json` 的结构化事实。

## 2. 数据模型

| 模型 | 作用 |
| --- | --- |
| `EvalCase` | 一条用例：`case_id`、`input`、`expected`、`scenario`、`metadata`、`suite` |
| `TraceEvent` | 一步执行：`module`、`action`、`status`、`duration_ms`、`error`、`fields`、`tokens`、`reason` |
| `NormalizedTrace` | 标准化轨迹：`trace_id`、`final_output`、`events`、`fields`、`feedback`、目标版本 |
| `Rule` | 声明式规则：`actual` 点路径、`operator`、`expected`（用例字段路径）或 `value`、`dimension`、疑似模块 |
| `CheckResult` | 单条判定：`layer`、`level`（hard/soft/candidate）、`name`、`passed`、`actual`、`expected`、`message`、`dimension`、`score` |
| `CaseResult` | 单用例完整产物，可序列化为记录（`to_record`）；含 `state` / `trial_states` 终态快照 |
| `ProjectAdapter` | 适配器契约：`call_agent`、`read_trace`、`hard_gates`、`soft_quality`、`max_concurrency`、`extra_checks`、可选 `read_state(handle, case) -> final state` |
| `RunContext` | 执行上下文：`run_id`、`suite`、`source`、`attempt`、`timeout_seconds` |

工具调用识别规则（`TraceEvent.is_tool`）：`fields.span_type == "tool"`、`fields.kind == "tool"`、`module in {"Tool","OpenAITool"}` 或存在 `fields.tool_name`。

## 3. 执行流程

1. `load_cases` 解析 JSON/JSONL，校验必填字段与唯一 `case_id`，生成规范化 `case_manifest`（每个 case 的 SHA-256）。
2. `EvaluationEngine.run_suite` 获取 run 级文件锁，调用 `store.start_run`：
   - 新建 run 时写入运行元数据与全部 case 哈希；
   - `resume=True` 时校验 adapter / suite / source / 稳定执行配置一致，且历史 case 不缺失、不变化（允许追加新 case）。
3. 仅对未完成 case 提交任务到 `ThreadPoolExecutor`，在途窗口固定为 `2 × workers`，完成一批（最多 32 条）就写入 SQLite。
4. 单 case 执行：
   - 按 `metadata.trials` 收集多次轨迹；每次调用受 `retries` 与 `timeout_seconds` 约束；
   - 每次调用经守护线程执行以支持超时不再等待；
   - 失败重试耗尽后生成 `execution_error` 硬失败记录，不中断其他 case。
5. 对每条轨迹运行结构、行为、工具预设、反馈与状态检查（用例声明 `metadata.final_state` 时，通过 `adapter.read_state(handle, case)` 取环境终态并做硬断言）；多 trial 追加一致性 `candidate` 检查；可选运行语义评判，结果写入 `llm_review`。
6. 全部结束后检查 `trace_id` 全局唯一性（重复则在两个 case 上追加硬失败 `unique_trace_id`），`finish_run`，计算指标并返回文档。
7. CLI 把文档写入 `results.json`、`report.md`、`report.html`、`traces.otlp.json` 与 `review_queue.jsonl`；`html_report.py` 只消费文档渲染仪表盘，`otel.py` 把记录转换为 OTLP/GenAI spans，`interop.py` 导出 Ragas/DeepEval 样本。`compare` 对比两份 `results.json`，`gate` 用策略文件判定阈值/分场景/回归，`review` 记录人工结论，`export` 导出 regression 或 few-shot 候选。

## 4. 存储模型

`store.py` 使用 SQLAlchemy 2.0 Core 定义元数据，默认 SQLite（WAL、`check_same_thread=False`、线程内加锁），也可通过 `PROOFTRAIL_DATABASE_URL` 或 `ResultStore(url=...)` 指向 PostgreSQL；Alembic 位于 `migrations/`：

- `runs(run_id PK, adapter, suite, source, status, started_at, finished_at, metadata_json)`
- `case_results(id PK, run_id, case_id, hard_pass, soft_warning_count, result_json, UNIQUE(run_id, case_id))`
- `run_cases(run_id, case_id, case_sha256, PK(run_id, case_id))`
- `reviews(run_id, case_id, decision, conclusion, reviewed_at, PK(run_id, case_id))`（人工最终结论，与自动报告分开保存）

run 级互斥通过 `.<db>.locks/<run_id>.lock` 的 `O_CREAT|O_EXCL` 文件锁实现（单机场景），进程退出自动释放策略基于 TTL。写入通过 SQLAlchemy 事务与 dialect upsert（SQLite/PostgreSQL）；本地 Web 层基于 FastAPI + Pydantic，`create_app()` 暴露页面、`/api/run`、`/api/health`、`/openapi.json` 与 `/runs/{path}` 静态产物。

## 5. 判定分层

| 层 | 级别 | 内容 | 来源 |
| --- | --- | --- | --- |
| `structure` | hard | `trace_id` 非空、`final_output` 非空、适配器 `hard_gates` | 内置 + `Rule` |
| `structure` | soft | 适配器 `soft_quality` | `Rule` |
| `state` | hard | `metadata.final_state` 期望的环境终态子集（mapping 递归子集、list 等长逐项、scalar 相等） | adapter `read_state(handle, case)` |
| `behavior` | hard | `max_steps`、`max_retries`、`max_latency_ms`、工具预设（含 `tool_args` 参数子集匹配） | `metadata.system_constraints` / `metadata.tool_behavior` |
| `behavior` | candidate | 连续重复事件、模块错误 | 自动推导 |
| `consistency` | candidate | 多 trial 输出/工具序列一致性 | 自动推导 |
| `feedback` | candidate | 隐式负反馈（explicit_negative / repeated_question / rephrased） | `trace.feedback` |
| — | advisory | 语义评判（相关性/参考一致性/上下文支撑） | `metadata.semantic_evaluators` + `--use-llm` |

状态层按 `metadata.final_state` 的顶层 key 各输出一条检查（如 `final_state:orders`），便于定位是哪部分环境状态漂移；adapter 未提供 `read_state` 却有用例声明 `final_state` 时直接硬失败，不会静默跳过。`simple_adapter` 约定：agent 返回 dict 中的 `state` 字段就是终态快照，会原样进入记录并在 `state` 层校验。

`CaseResult.hard_pass` 要求无执行错误、所有 hard 检查通过、所有 trial 均通过。`soft` 与 `candidate` 只计入 `soft_warning_count`。

## 6. 指标计算

`metrics.summarize_records(records)` 仅依赖记录字典，便于离线重算与测试：

- 任务级：`task_success_rate` + Wilson 95% 区间；
- 多次采样：对每个 k 计算「至少一次通过」（`pass_at_k`）与「全部通过」（`pass_all_at_k`）；
- 检查聚合：按维度 / 层 / 检查名聚合通过率、CI、平均分；
- 工具：调用次数、错误率、序列精确匹配率、`tool_call_f1`（需要 `metadata.tool_behavior.expected_tool_calls`）；
- 性能与成本：agent 事件延迟与 wall-clock 延迟 P50/P95、token 汇总、按单价估算成本；
- 一致性：trial 结果一致率、output/tool 一致性检查通过率；
- 语义建议指标：按 criterion 聚合 PASS 率与平均分（跳过 SKIPPED）；
- 场景：按 scenario 聚合样本数、通过率、CI、P95 延迟、平均 token。

## 6.5 版本对比证据（compare）

`metrics.compare_documents(baseline, candidate)` 除 verdict、指标/维度 delta 与原因列表外，还产出：

- `dataset`：双方 run 元数据中的 `dataset_digest`（由规范化 case manifest 计算）；不一致或缺字段时给出 warnings；`compare` / `gate --require-same-dataset` 在未确认为同一数据集时返回 2。
- `statistics`：共同用例上的配对差值（hard_pass 0/1）、`paired_bootstrap_ci` 95% CI（固定 seed、2000 次重采样）、精确 McNemar p 值与 `significant`（p<0.05）。
- `case_diffs`：每个修复/退化/输出或工具变化的用例，记录 baseline/candidate 输出、unified diff、工具调用序列（名称/输入/输出/成功/耗时）、修复/新增失败检查。
- `reliability`：最大 trial 次数变化、trial 一致率变化、pass@k/pass_all_at_k 对比、flaky 用例（同一 case 多 trial 通过结果不一致）及新增/已稳定列表。

## 6.6 策略门禁与人工复核

`policy.evaluate_policy(document, policy, baseline)` 只消费 `results.json` 结构：

- 整体阈值：`min_cases`、`min_task_success_rate`、`max_soft_warnings`、`max_p95_latency_ms`、`max_avg_cost`、`max_tool_error_rate`；
- 分场景：`scenarios.<name>.{min_cases, min_pass_rate}`（缺失场景按 0 样本处理）；
- 回归：`regression.{max_success_drop, allow_case_regressions}`，需要同一套用例的 baseline 文档。

`report.build_review_queue` 把硬失败与带软告警/候选的用例写入 `review_queue.jsonl`，人工通过 `review` 写入 `reviews` 表，`export` 从已审核记录生成 regression 候选（`confirmed_badcase`）或 few-shot 候选（`confirmed_good`）。框架不会自动修改测试集或生成模板之外的内容。

## 7. 扩展点

- 新规则：在适配器里增加 `Rule`，或在 case 中使用已有 metadata 预设。
- 新检查器：在 `behavior.py` / `rules.py` 增加纯函数并在 `engine._checks` 汇总。
- 新语义 criterion：在 `semantic.py` 的 `CRITERIA` 增加 rubric 和输入组装逻辑。
- 新适配器：实现 `ProjectAdapter`；真实 Agent 适配器参考 `adapters/openai.py`，回放适配器参考 `adapters/mock.py`。
- 新存储/报告后端：替换 `ResultStore` 或从 `results.json` 派生其他渲染格式。

# 面试 / 评审深挖提纲

这份文档不是功能介绍，而是把项目里**最容易被追问的 3 个深挖点**和常见问题整理成可以直接练习的答案。所有数字都能在仓库里复现。

## 30 秒项目陈述

> ProofTrail 是一个给 LLM Agent 做上线前回归门禁的评测框架。领域 Agent 通过一个适配器接入，统一输出标准化 Trace；框架用确定性规则做结构、行为、工具调用、一致性与环境终态检查，作为硬门禁；LLM 语义评判只写建议、不影响通过与否。它支持断点恢复、版本对比（配对 bootstrap CI + 精确 McNemar）、策略门禁和人工复核闭环，并附带两个可复现实验：BFCL 100 题真实模型对比，以及一个离线售后 Agent 案例——v2 把退款资格判断改成固定 7 天后，21 条用例里 6 条回归被捕获（Δ -28.6%，p=0.031），门禁 11 项里 4 项失败（退出码 1）。

## 2 分钟讲清主链路

`cli.run` → `datasets.load_cases`（校验 + 每 case SHA-256 manifest）→ `EvaluationEngine.run_suite`（run 级文件锁）→ `store.start_run`（写元数据、校验 resume）→ `ThreadPoolExecutor` 有界并发执行每个 case → 每 case 内按 `metadata.trials` 多次调用 Agent，每次调用受 `retries` / `timeout_seconds` 约束 → 对每条 Trace 跑 `structure_checks` / `behavior_checks` / `tool_behavior_checks` / `feedback_checks`，并按 `metadata.final_state` 用 `state_checks` 校验 `adapter.read_state` 提供的环境终态（可选语义评判只写 `llm_review`）→ 结果分批写入 SQLite（SQLAlchemy Core）→ 汇总 `metrics.summarize_records` → 输出 `results.json`（事实源），再派生 `report.md`、`report.html`、`traces.otlp.json`、`review_queue.jsonl`。

依赖方向是单向的：`cli → engine → (rules, state, behavior, semantic, metrics, store)`，`models` 最底层无内部依赖；`report.py` 只消费 JSON。细节见 [docs/architecture.md](architecture.md)。

## 深挖点一：执行完整性

**关键文件**：`src/prooftrail/engine.py`、`src/prooftrail/store.py`、`src/prooftrail/locking.py`、`src/prooftrail/datasets.py`

- **有界并发**（`engine.py` `run_suite` / `_run_suite_locked`）：线程池 = `min(workers, adapter.max_concurrency)`；在途窗口 `max_in_flight = 2 × workers`；每完成最多 32 条批量写库。原因：一次性提交全部 case 会让 Future 与结果占满内存，逐条提交又放大事务开销；分批写入让崩溃时最多重跑一批（ADR-5）。
- **超时**（`_call_with_timeout`）：标准库下用守护线程执行调用，主线程 `join(timeout)`，超时抛 `TimeoutError` 并转为该 case 的 `execution_error` 硬失败，不会阻塞其他 case。**已知边界**：被放弃的线程无法强杀，可能继续运行到自然返回；需要强隔离时应使用独立进程/容器 Runner（ADR-6）。`RunContext.timeout_seconds` 会传给适配器，让 HTTP/SDK 侧可以真正取消请求。
- **重试**（`_collect_trace`）：只对单次调用重试 `retries + 1` 次，耗尽后生成硬失败记录，`Context.attempt` 写入 trace_id，可审计。
- **断点恢复**（`start_run` + `datasets.case_manifest` / `manifest_digest`）：每个 case 规范化 JSON 的 SHA-256 组成 manifest，再算整体 digest。`resume=True` 时必须显式提供 `run_id` 和 `run_identity`；如果 adapter / suite / source / 稳定配置变化，或历史 case 缺失/被篡改，启动前直接 `ValueError` 拒绝；允许追加新 case，只执行未完成部分；没有 manifest 的旧 run 不允许恢复（ADR-4）。
- **并发安全**：SQLite 开 WAL + `busy_timeout`；`ResultStore` 内部线程锁；run 级互斥用 `.<db>.locks/<run_id>.lock` 的 `O_CREAT|O_EXCL` 文件锁（带 TTL 清理）。`trace_id` 全局唯一性在全部 case 结束后检查，重复则在相关 case 上追加 `unique_trace_id` 硬失败。
- **可验证**：`scripts/verify_evidence.py` 里 `check_concurrency_and_retry`（120 case、8 workers、验证最大并发 ≤8 与重试次数）和 `check_resume_integrity`（篡改 case 被拒、改变 run_identity 被拒、追加 case 只跑新增部分）都不需要 API Key。

如果被问“为什么不用进程池 / 信号超时”：线程最简单、零序列化成本；Python 标准库无法可靠杀死线程，这是明确写进 ADR 的取舍，不是不知道。若要求硬隔离，下一步是独立进程 Runner。

## 深挖点二：统计口径

**关键文件**：`src/prooftrail/metrics.py`、`src/prooftrail/policy.py`

- **Wilson 95% 区间**（`wilson_interval`）：比例型指标在小样本或接近 0/1 时，正态近似会给出越界或过窄的区间；Wilson 用观测比例和样本量直接解二次方程，适合 21 条、100 条这种评测规模。案例里 21/21 的区间是 [84.5%, 100%]，而不是假装 100% 确定。
- **`pass@k` 与 `pass_all@k`**（`pass_at_k` / `pass_all_at_k`）：n 次 trial 中 c 次通过，
  - `pass@k = 1 - C(n-c, k) / C(n, k)`：k 次里**至少一次**通过，衡量能力上限；
  - `pass_all@k = C(c, k) / C(n, k)`：k 次**全部**通过，衡量稳定性。
  当 `c > n - k` 时 `pass@k` 直接返回 1.0 避免浮点误差。案例中 flaky Agent 的 `pass@3 = 100%` 但 `pass_all@3 = 50%`，只看前者会漏掉问题。
- **版本对比**（`compare_documents`）：
  1. 先校验 `dataset_digest`，不同数据集时 `compare` / `gate --require-same-dataset` 返回退出码 2；
  2. 只在共同用例上计算配对差值（hard_pass 0/1）；
  3. `paired_bootstrap_ci`：固定 seed（20260101）、2000 次重采样，给 95% CI；
  4. `mcnemar_exact_p(regressions, improvements)`：只看不一致对（b=退化数，c=改善数），双侧精确二项检验 `2 × Σ_{i=0}^{min(b,c)} C(b+c, i) / 2^(b+c)`。案例 6 条退化、0 条改善 → `2 × 1/64 = 0.03125` 显著；稳定性实验 3 条退化 → `2 × 1/8 = 0.25` 不显著（6 条样本太少）。
  5. **verdict 与统计显著性分开**：`verdict` 是保守的发布判断（只要用例有退化就是 `regressed`），`statistics.significant` 告诉你样本量是否支撑这个结论。这避免“小样本 1 条退化就宣布回归”和“大样本微小退化被忽视”两个极端。
- **维度/场景/检查项归因**：`metric_deltas`、`dimension_deltas`、`reasons`（变好/变差原因）、`case_diffs`（输出 unified diff、工具调用序列、新增/修复的失败检查）、`reliability`（trial 一致率、flaky 用例、pass@k 对比）。
- 可以说出的不足：bootstrap 只重采样共同用例，不考虑 trial 内相关性；更多 trial / 多种子 / 功效分析是后续可补的方向。

## 深挖点三：prompt cache token 记账 bug

这是项目里最真实的“调试故事”，比任何功能列表都好讲，事实见 `benchmarks/bfcl/README.md` 与提交 `cf073b3`。

1. **现象**：BFCL 100 题两版 Prompt 对比，第一次跑出来 strict Prompt “省了 37% Token”。
2. **排查**：发现 `adapters/anthropic_sdk.py` 只记录 `usage.input_tokens`，忽略了 `cache_read_input_tokens` 和 `cache_creation_input_tokens`。Anthropic 的 prompt cache 会把重复前缀（这里两版共用同一批工具 Schema）计入 cache token；strict 在 baseline 之后运行，命中了缓存，所以“只用未缓存 input token”看起来大幅下降。
3. **修复**：把 `prompt_tokens` 改为 `input_tokens + cache_read_input_tokens + cache_creation_input_tokens`，同时保留三个分项字段；补了单元测试（`tests/unit/test_anthropic_adapter.py`）。
4. **重跑结论**：两版通过率都是 97/100（McNemar p=1.0，不显著），strict 平均 Token **+8.6%**、成本 **+4.1%**——之前那个“省 Token 的优化”根本不存在。
5. **可讲的迁移**：评测工具本身的指标定义与运行顺序会制造假收益；对比必须把 cache token 计入、保持公平顺序，并给指标口径写测试。

## 高频追问 Q&A

| 问题 | 回答要点 |
| --- | --- |
| 为什么不直接用 Ragas / DeepEval / LangSmith？ | 它们分别偏 LLM 输出质量评估、追踪平台；本项目重点是**确定性硬门禁 + 回归对比 + 自托管**。同时提供 `export-eval` 导出 Ragas/DeepEval JSONL 和 OTLP 导出，不重复造生态（ADR-9/10）。 |
| 为什么 LLM judge 不参与门禁？ | 有波动、可能误判、可能调用失败，参与门禁会破坏可复现性；所以只写 `llm_review` 且标 `authoritative: false`。测试里用持续返回 FAIL 的 reviewer 验证硬门禁仍然通过（`verify_evidence.py` 的 `check_semantic_advisory_isolation`）。 |
| 断点恢复怎么保证没换测试集？ | 每 case 规范化内容 SHA-256 + 整体 digest + 配置/`run_identity` 校验；不一致直接拒绝；允许追加新 case；证据脚本覆盖篡改和身份变更两种情况。 |
| 工具调用评测是不是只有轨迹、没有终态？ | 已补状态层：用例用 `metadata.final_state` 声明环境终态期望，adapter 通过 `read_state(handle, case)` 返回快照；mapping 递归子集、list 等长逐项匹配。案例售后 Agent 维护内存账本（orders/refunds/tickets），v2 的 6 条回归在 Trace 与终态两层同时失败；adapter 未提供 `read_state` 却声明 `final_state` 会硬失败而不是静默跳过。 |
| 为什么用 SQLAlchemy + Alembic + FastAPI？ | 默认 SQLite 零依赖，需要时切 PostgreSQL；SQLAlchemy Core 提供事务与 dialect upsert；Alembic 管 schema 版本；FastAPI 自动 OpenAPI `/docs`。核心判定层不依赖它们（ADR-9）。 |
| 超时后线程杀不掉怎么办？ | 承认边界：守护线程只是不再等待，不能强杀；适配器可按 `RunContext.timeout_seconds` 主动取消 HTTP 请求；硬隔离应换进程/容器 Runner（ADR-6、未来工作）。 |
| 为什么在途窗口是 2×workers、每 32 条落盘？ | 内存有界 + 吞吐与事务开销平衡 + 崩溃最多重跑一个批次（ADR-5）。 |
| 21 条用例的统计结果可信吗？ | 21 条 + 6 条回归给出 p=0.031，结论仅针对这个固定测试集；框架另外输出 Wilson CI 与 bootstrap CI，并明确区分 verdict（保守）和显著性。真实使用应扩大测试集与 trial 数。 |
| 这个项目最大的不足？ | 没有真实线上/大型 Agent 的规模验证；BFCL 只跑了 `simple_python` 100 条、单 trial；Web 前端是 Python 字符串内嵌 HTML/JS；超时不能强杀。 |
| 开发过程 / 用了 AI 吗？ | 如实说明开发方式；重点放在能解释每个模块的取舍（看 ADR），以及复现实验和测试。不要否认，也不要夸大。 |

## 建议主动承认的边界

- 这是一个**评测框架**，不是新的 Agent 框架；不内置自动 Prompt 演化、容器 Runner、Git diff 选测试（ADR-10）。
- BFCL 成绩是 100 条 `simple_python` 子集自测，不是官方榜单。
- 离线案例的 Agent 是确定性规则 Agent、回归是刻意埋入，用于证明检测链路，不证明真实模型质量。
- 时间/资源有限，分布式执行、强超时隔离、多模型多 trial 基准是明确的后续方向。

## 面试前 10 分钟自查

```bash
python -m pytest -q                 # 全部测试
ruff check . && mypy src            # 规范与类型
python scripts/run_case_study.py    # 重跑离线案例，记住 6/21、p=0.03125、门禁 7/11
prooftrail serve                    # 本地 Web 评测台（可选）
```

能不看稿说清这三件事就够用：**一次回归是怎么被拦住的**（案例研究）、**为什么这个结论可信**（统计口径）、**一次指标错账是怎么发现的**（cache token bug）。

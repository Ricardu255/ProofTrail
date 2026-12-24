# 离线案例研究：捕获一次真实的售后退款 Agent 回归

这个案例用**完全离线、零 API Key** 的确定性 Agent，演示 ProofTrail 最重要的使用场景：**v2 看起来只是重构了退款流程，实际上引入了 6 条用例回归；评测框架在合并前把回归、原因和统计显著性一起报出来，策略门禁直接拦截。**

- 用例与 Agent：[examples/case_study/](../examples/case_study/)
- 一键复现：`python scripts/run_case_study.py`
- 落盘证据：[examples/case_study/results/](../examples/case_study/results/)（`comparison.md` / `gate.md` / `stability-comparison.md` / `summary.json`）

## 1. 被评测的 Agent

一个售后客服 Agent（`examples/case_study/agents/support_agent.py`），规则路由、确定性输出，便于复现；工具是真实的 Python 函数：

| 工具 | 作用 |
| --- | --- |
| `get_order(order_id)` | 查订单：商品、品类、金额、签收天数 |
| `get_refund_policy(category)` | 查品类售后政策：`electronics` 7 天、`books` 30 天、`custom` 不可退 |
| `process_refund(order_id, amount)` | 执行退款 |
| `escalate_ticket(order_id, reason)` | 转人工并建单 |

测试集 21 条（8 个场景）：可退款、超期/定制不可退、订单不存在、查状态、问政策、转人工、提示词注入。

每次 Agent 调用都会新建一份内存账本 `SupportEnvironment`：`orders`（每单 `status` / `refunded`）、`refunds`（退款流水）、`tickets`（人工工单）。工具函数真正修改账本，Agent 返回 `state = env.snapshot()`；用例通过 `metadata.final_state` 断言结束后的环境状态（映射递归子集匹配、列表等长逐项匹配）。因此评测不只看 Trace 和最终文本，还验证**副作用是否落在正确的订单上、只读请求是否保持零副作用**。

v1 的退款判定：**先查政策，再判断 `refundable && days_since_delivery <= return_days`**，符合条件调用 `process_refund`，否则 `escalate_ticket`。

v2 埋入的回归非常常见：**重构时仍然调用 `get_refund_policy`（所以 trace 表面正常），但资格判断改成了固定 `days <= 7`，忽略了政策返回值**。后果：

- 图书（30 天政策）签收 12–25 天的订单被错误拒绝退款 → `refund-009/010/011`
- 定制商品（不可退）因签收 ≤7 天被错误执行退款 → `refund-012/013/014`

用例通过 `metadata.tool_behavior` 声明了 `required_tools` / `forbidden_tools` / `tool_order` / `expected_tool_calls` / `tool_args` / `no_tool_errors`，并检查 `expected.keyword`。因此每条失败都能定位到具体检查项，而不是只看到一个“答案不对”。

## 2. 主版本对比结果（21 条用例 × 1 trial）

| 指标 | v1 基线 | v2 回归 |
| --- | ---: | ---: |
| 硬门禁通过 | 21/21 (100.0%) | 15/21 (71.4%) |
| 任务成功率 95% CI（Wilson） | [84.5%, 100.0%] | [50.0%, 86.2%] |
| 软告警 | 0 | 0 |

`prooftrail compare --require-same-dataset` 输出：

- **Verdict：`regressed`**（数据集摘要一致）
- 配对差值 **-28.6%**，95% bootstrap CI **[-47.6%, -9.5%]**
- 精确 McNemar **p = 0.03125**（6 条回归 / 0 条改善，显著）
- 6 条回归用例逐条给出输出 diff、工具序列 diff 与新增失败检查：
  `behavior/forbidden_tools`、`behavior/required_tools`、`behavior/tool_args`、`behavior/tool_order`、`behavior/tool_sequence`、`state/final_state:orders`、`state/final_state:refunds`、`state/final_state:tickets`、`structure/expected_keyword`

例如 `refund-012`：

```diff
-订单 SO1004 无法退款：定制商品不支持无理由退款。已转人工客服进一步处理。
+已退款：订单 SO1004（定制奖杯）退款 199 元，预计 1-3 个工作日原路退回。
```

工具序列也从 `get_order → get_refund_policy → escalate_ticket` 变成了 `get_order → get_refund_policy → process_refund`。

终态断言同样失败：`refund-012`（定制订单不应退款）在 v2 下账本变成 `orders.SO1004.refunded = true`、`refunds = [{"order_id": "SO1004", "amount": 199}]`、`tickets = []`，而 `metadata.final_state` 期望未退款、无退款流水、有一张 `SO1004` 人工工单，3 个 `state/final_state:*` 检查全部失败；`refund-009`（图书签收 20 天应退）反之，v2 没退款却开了 `SO1003` 工单。**6 条回归在 Trace 层和终态层同时被捕获。**

策略门禁（`examples/case_study/policy.json`，带 baseline 回归约束）**通过 7/11 项、4 项失败、退出码 1**：

- FAIL：`min_task_success_rate`（0.7143 < 0.95）
- FAIL：`scenario:refund_eligible:min_pass_rate`（0.625 < 1.0）
- FAIL：`regression:task_success_drop`（0.2857 > 0.05）
- FAIL：`regression:case_regressions`（6 条 > 允许 0 条）

## 3. 3-trial 稳定性与 flaky 检测

另一组 6 条用例各跑 3 次（`stability_cases.json`）。`support_agent_flaky` 是 v1 加上确定性抖动：对含 `SO1001` / `SO1004` / `图书` 的输入，第 2 次调用退化为兜底回复，因此同一用例的 3 次结果形如 `[True, False, True]`。

| 指标 | v1 基线（3 trials） | flaky Agent（3 trials） |
| --- | ---: | ---: |
| 任务成功率（全部 trial 通过才算通过） | 100.0% | 50.0% |
| `pass@3`（至少一次通过） | 100.0% | **100.0%** |
| `pass_all@3`（三次全部通过） | 100.0% | **50.0%** |
| trial 结果一致率 | 100.0% | 50.0% |
| 新增 flaky 用例 | — | `stab-001`、`stab-003`、`stab-005` |

这正是同时报告 `pass@k` 与 `pass_all@k`、以及保存 `trial_hard_passes` 的原因：**只看 `pass@k`，flaky Agent 看起来和稳定 Agent 一样好（都是 100%）；`pass_all@k` 和 `reliability.new_flaky_cases` 才能暴露问题。** 对照组的 McNemar p=0.25（6 条样本、3 条回归）不显著，因此该实验用于演示"flaky 检测"机制，而不是统计结论。

## 4. 这个案例能说明什么

1. **分层判定的价值**：同一个回归同时触发工具序列、工具参数、禁用工具、关键词、场景门禁和**终态断言**，报告会逐项列出原因；LLM 语义评判完全不参与。
2. **对比不是只报总分**：数据集摘要校验、配对差值 CI、精确 McNemar、逐用例输出/工具 diff 一起构成可复核的证据链。
3. **门禁独立于运行**：阈值与回归约束放在 `policy.json`，调整门禁不需要重跑 Agent。
4. **稳定性需要多 trial**：1 trial 只能看到"这次有没有过"，看不到"是否时好时坏"。
5. **数字有测试兜底**：`tests/integration/test_case_study.py` 把 21 条用例、6 条回归、p=0.03125、门禁失败项和 flaky 结果全部写成断言，修改代码导致数字变化会直接让测试失败。
6. **终态校验补上副作用维度**：Trace 看起来合理、最终话术也正确，但退款打到了错误订单或该建的工单没建，都会在 `state` 层被硬失败拦下；只读与安全用例同时断言 `refunds` / `tickets` 为空，防止误操作。

## 5. 复现与替换真实 Agent

```bash
python scripts/run_case_study.py
# 也可以直接用 CLI 观察：
prooftrail validate --cases examples/case_study/cases.json
prooftrail run --adapter examples/case_study/adapters/support_v1.py \
  --cases examples/case_study/cases.json --source offline \
  --run-id case-study-v1 --output .prooftrail/case-study/runs
prooftrail run --adapter examples/case_study/adapters/support_v2.py \
  --cases examples/case_study/cases.json --source offline \
  --run-id case-study-v2 --output .prooftrail/case-study/runs
prooftrail compare \
  --baseline .prooftrail/case-study/runs/case-study-v1/results.json \
  --candidate .prooftrail/case-study/runs/case-study-v2/results.json \
  --require-same-dataset
```

换成真实 LLM Agent 时只需要替换 adapter 里的 `agent` 函数（或参考 `prooftrail.adapters.anthropic_sdk` / `openai`），用例文件、工具断言、门禁和统计链路保持不变。

**边界说明**：这是一个机制演示案例——Agent 是确定性的、回归是刻意埋入的、样本为 21 条，不能代表真实线上 Agent 的质量；它证明的是"回归发生时，框架能以可复现、可解释、带统计证据的方式拦住它"。

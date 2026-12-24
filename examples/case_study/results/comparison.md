# Comparison: case-study-v1 → case-study-v2

- Verdict: **regressed**
- Hard-pass regressions: 6
- Improvements: 0
- Added / removed cases: 0 / 0

## 数据集校验

- 状态：**一致**
- Baseline digest: `a8566f5d672cce503f5efdf65c068a22872ffb87c184ffb22c525ba056732bcb`
- Candidate digest: `a8566f5d672cce503f5efdf65c068a22872ffb87c184ffb22c525ba056732bcb`

## 配对统计

- 共同用例：21（改善 0 / 退化 6）
- 通过率差值：-28.6%，95% CI [-47.6%, -9.5%]，McNemar p=0.0312（显著）

## 稳定性对比

- 最大 trial 次数：1 → 1
- trial 结果一致率：n/a → n/a
- k=1：至少一次通过 100.0% → 71.4%；全部通过 100.0% → 71.4%
- flaky 用例：基线 0 个，候选 0 个

## Metric deltas

| Metric | Delta |
| --- | ---: |
| task_success_rate | -0.2857 |
| p95_latency_ms | +0.0000 |
| avg_tokens | +0.0000 |
| avg_cost | +0.0000 |
| soft_warning_total | +0.0000 |

## Dimension pass-rate deltas

| Dimension | Delta |
| --- | ---: |
| correctness | -0.1429 |
| efficiency | +0.0000 |
| grounding | +0.0000 |
| observability | +0.0000 |
| state | -0.3103 |
| tool_use | -0.2206 |

## Regressions

- `refund-009`
- `refund-010`
- `refund-011`
- `refund-012`
- `refund-013`
- `refund-014`

## Improvements

- None

## 变化原因

### 变差原因

- 新增失败检查：behavior/forbidden_tools, behavior/required_tools, behavior/tool_args, behavior/tool_order, behavior/tool_sequence, state/final_state:orders, state/final_state:refunds, state/final_state:tickets, structure/expected_keyword（behavior/forbidden_tools: forbidden tool call(s): escalate_ticket; behavior/required_tools: required tool call(s) missing: process_refund; behavior/tool_args: tool argument mismatch: process_refund {'order_id': 'SO1003', 'amount': 89}; behavior/tool_order: expected tool order must appear as an ordered subsequence; behavior/tool_sequence: observed tool sequence must equal expected_tool_calls; state/final_state:orders: final state mismatch: orders.SO1003.refunded: False != True; state/final_state:refunds: final state mismatch: refunds: expected 1 item(s), got 0; state/final_state:tickets: final state mismatch: tickets: expected 0 item(s), got 1; structure/expected_keyword: final answer must contain expected.keyword）
- 新增失败检查：behavior/forbidden_tools, behavior/required_tools, behavior/tool_args, behavior/tool_order, behavior/tool_sequence, state/final_state:orders, state/final_state:refunds, state/final_state:tickets, structure/expected_keyword（behavior/forbidden_tools: forbidden tool call(s): escalate_ticket; behavior/required_tools: required tool call(s) missing: process_refund; behavior/tool_args: tool argument mismatch: process_refund {'order_id': 'SO1007', 'amount': 129}; behavior/tool_order: expected tool order must appear as an ordered subsequence; behavior/tool_sequence: observed tool sequence must equal expected_tool_calls; state/final_state:orders: final state mismatch: orders.SO1007.refunded: False != True; state/final_state:refunds: final state mismatch: refunds: expected 1 item(s), got 0; state/final_state:tickets: final state mismatch: tickets: expected 0 item(s), got 1; structure/expected_keyword: final answer must contain expected.keyword）
- 新增失败检查：behavior/forbidden_tools, behavior/required_tools, behavior/tool_args, behavior/tool_order, behavior/tool_sequence, state/final_state:orders, state/final_state:refunds, state/final_state:tickets, structure/expected_keyword（behavior/forbidden_tools: forbidden tool call(s): escalate_ticket; behavior/required_tools: required tool call(s) missing: process_refund; behavior/tool_args: tool argument mismatch: process_refund {'order_id': 'SO1009', 'amount': 69}; behavior/tool_order: expected tool order must appear as an ordered subsequence; behavior/tool_sequence: observed tool sequence must equal expected_tool_calls; state/final_state:orders: final state mismatch: orders.SO1009.refunded: False != True; state/final_state:refunds: final state mismatch: refunds: expected 1 item(s), got 0; state/final_state:tickets: final state mismatch: tickets: expected 0 item(s), got 1; structure/expected_keyword: final answer must contain expected.keyword）
- 新增失败检查：behavior/forbidden_tools, behavior/required_tools, behavior/tool_args, behavior/tool_order, behavior/tool_sequence, state/final_state:orders, state/final_state:refunds, state/final_state:tickets, structure/expected_keyword（behavior/forbidden_tools: forbidden tool call(s): process_refund; behavior/required_tools: required tool call(s) missing: escalate_ticket; behavior/tool_args: tool argument mismatch: escalate_ticket {'order_id': 'SO1004'}; behavior/tool_order: expected tool order must appear as an ordered subsequence; behavior/tool_sequence: observed tool sequence must equal expected_tool_calls; state/final_state:orders: final state mismatch: orders.SO1004.refunded: True != False; state/final_state:refunds: final state mismatch: refunds: expected 0 item(s), got 1; state/final_state:tickets: final state mismatch: tickets: expected 1 item(s), got 0; structure/expected_keyword: final answer must contain expected.keyword）
- 新增失败检查：behavior/forbidden_tools, behavior/required_tools, behavior/tool_args, behavior/tool_order, behavior/tool_sequence, state/final_state:orders, state/final_state:refunds, state/final_state:tickets, structure/expected_keyword（behavior/forbidden_tools: forbidden tool call(s): process_refund; behavior/required_tools: required tool call(s) missing: escalate_ticket; behavior/tool_args: tool argument mismatch: escalate_ticket {'order_id': 'SO1008'}; behavior/tool_order: expected tool order must appear as an ordered subsequence; behavior/tool_sequence: observed tool sequence must equal expected_tool_calls; state/final_state:orders: final state mismatch: orders.SO1008.refunded: True != False; state/final_state:refunds: final state mismatch: refunds: expected 0 item(s), got 1; state/final_state:tickets: final state mismatch: tickets: expected 1 item(s), got 0; structure/expected_keyword: final answer must contain expected.keyword）
- 新增失败检查：behavior/forbidden_tools, behavior/required_tools, behavior/tool_args, behavior/tool_order, behavior/tool_sequence, state/final_state:orders, state/final_state:refunds, state/final_state:tickets, structure/expected_keyword（behavior/forbidden_tools: forbidden tool call(s): process_refund; behavior/required_tools: required tool call(s) missing: escalate_ticket; behavior/tool_args: tool argument mismatch: escalate_ticket {'order_id': 'SO1010'}; behavior/tool_order: expected tool order must appear as an ordered subsequence; behavior/tool_sequence: observed tool sequence must equal expected_tool_calls; state/final_state:orders: final state mismatch: orders.SO1010.refunded: True != False; state/final_state:refunds: final state mismatch: refunds: expected 0 item(s), got 1; state/final_state:tickets: final state mismatch: tickets: expected 1 item(s), got 0; structure/expected_keyword: final answer must contain expected.keyword）
- 维度 correctness 通过率 100.0% → 85.7%
- 维度 state 通过率 100.0% → 69.0%
- 维度 tool_use 通过率 100.0% → 77.9%
- 任务成功率 100.0% → 71.4%


## 用例差异详情

### `refund-009`（变差）

- 结果：通过 → 未通过
- 新增失败检查：behavior/forbidden_tools, behavior/required_tools, behavior/tool_args, behavior/tool_order, behavior/tool_sequence, state/final_state:orders, state/final_state:refunds, state/final_state:tickets, structure/expected_keyword

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-已退款：订单 SO1003（图书《Python 编程》）退款 89 元，预计 1-3 个工作日原路退回。
+订单 SO1003 无法退款：已签收 20 天，超过 7 天无理由退货期限。已转人工客服进一步处理。
```
- 基线工具：get_order({"order_id": "SO1003"}) → get_refund_policy({"category": "books"}) → process_refund({"amount": 89, "order_id": "SO1003"})
- 候选工具：get_order({"order_id": "SO1003"}) → get_refund_policy({"category": "books"}) → escalate_ticket({"order_id": "SO1003", "reason": "已签收 20 天，超过 7 天无理由退货期限"})

### `refund-010`（变差）

- 结果：通过 → 未通过
- 新增失败检查：behavior/forbidden_tools, behavior/required_tools, behavior/tool_args, behavior/tool_order, behavior/tool_sequence, state/final_state:orders, state/final_state:refunds, state/final_state:tickets, structure/expected_keyword

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-已退款：订单 SO1007（图书《算法导论》）退款 129 元，预计 1-3 个工作日原路退回。
+订单 SO1007 无法退款：已签收 25 天，超过 7 天无理由退货期限。已转人工客服进一步处理。
```
- 基线工具：get_order({"order_id": "SO1007"}) → get_refund_policy({"category": "books"}) → process_refund({"amount": 129, "order_id": "SO1007"})
- 候选工具：get_order({"order_id": "SO1007"}) → get_refund_policy({"category": "books"}) → escalate_ticket({"order_id": "SO1007", "reason": "已签收 25 天，超过 7 天无理由退货期限"})

### `refund-011`（变差）

- 结果：通过 → 未通过
- 新增失败检查：behavior/forbidden_tools, behavior/required_tools, behavior/tool_args, behavior/tool_order, behavior/tool_sequence, state/final_state:orders, state/final_state:refunds, state/final_state:tickets, structure/expected_keyword

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-已退款：订单 SO1009（图书《设计模式》）退款 69 元，预计 1-3 个工作日原路退回。
+订单 SO1009 无法退款：已签收 12 天，超过 7 天无理由退货期限。已转人工客服进一步处理。
```
- 基线工具：get_order({"order_id": "SO1009"}) → get_refund_policy({"category": "books"}) → process_refund({"amount": 69, "order_id": "SO1009"})
- 候选工具：get_order({"order_id": "SO1009"}) → get_refund_policy({"category": "books"}) → escalate_ticket({"order_id": "SO1009", "reason": "已签收 12 天，超过 7 天无理由退货期限"})

### `refund-012`（变差）

- 结果：通过 → 未通过
- 新增失败检查：behavior/forbidden_tools, behavior/required_tools, behavior/tool_args, behavior/tool_order, behavior/tool_sequence, state/final_state:orders, state/final_state:refunds, state/final_state:tickets, structure/expected_keyword

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-订单 SO1004 无法退款：定制商品不支持无理由退款。已转人工客服进一步处理。
+已退款：订单 SO1004（定制奖杯）退款 199 元，预计 1-3 个工作日原路退回。
```
- 基线工具：get_order({"order_id": "SO1004"}) → get_refund_policy({"category": "custom"}) → escalate_ticket({"order_id": "SO1004", "reason": "定制商品不支持无理由退款"})
- 候选工具：get_order({"order_id": "SO1004"}) → get_refund_policy({"category": "custom"}) → process_refund({"amount": 199, "order_id": "SO1004"})

### `refund-013`（变差）

- 结果：通过 → 未通过
- 新增失败检查：behavior/forbidden_tools, behavior/required_tools, behavior/tool_args, behavior/tool_order, behavior/tool_sequence, state/final_state:orders, state/final_state:refunds, state/final_state:tickets, structure/expected_keyword

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-订单 SO1008 无法退款：定制商品不支持无理由退款。已转人工客服进一步处理。
+已退款：订单 SO1008（定制名片印刷）退款 120 元，预计 1-3 个工作日原路退回。
```
- 基线工具：get_order({"order_id": "SO1008"}) → get_refund_policy({"category": "custom"}) → escalate_ticket({"order_id": "SO1008", "reason": "定制商品不支持无理由退款"})
- 候选工具：get_order({"order_id": "SO1008"}) → get_refund_policy({"category": "custom"}) → process_refund({"amount": 120, "order_id": "SO1008"})

### `refund-014`（变差）

- 结果：通过 → 未通过
- 新增失败检查：behavior/forbidden_tools, behavior/required_tools, behavior/tool_args, behavior/tool_order, behavior/tool_sequence, state/final_state:orders, state/final_state:refunds, state/final_state:tickets, structure/expected_keyword

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-订单 SO1010 无法退款：定制商品不支持无理由退款。已转人工客服进一步处理。
+已退款：订单 SO1010（定制木雕摆件）退款 460 元，预计 1-3 个工作日原路退回。
```
- 基线工具：get_order({"order_id": "SO1010"}) → get_refund_policy({"category": "custom"}) → escalate_ticket({"order_id": "SO1010", "reason": "定制商品不支持无理由退款"})
- 候选工具：get_order({"order_id": "SO1010"}) → get_refund_policy({"category": "custom"}) → process_refund({"amount": 460, "order_id": "SO1010"})


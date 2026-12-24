# Comparison: stability-baseline → stability-flaky

- Verdict: **regressed**
- Hard-pass regressions: 3
- Improvements: 0
- Added / removed cases: 0 / 0

## 数据集校验

- 状态：**一致**
- Baseline digest: `5be54162e75a0aa74f6c440217414adf271b267543275bf263bf5b2fc5cfdce3`
- Candidate digest: `5be54162e75a0aa74f6c440217414adf271b267543275bf263bf5b2fc5cfdce3`

## 配对统计

- 共同用例：6（改善 0 / 退化 3）
- 通过率差值：-50.0%，95% CI [-83.3%, -16.7%]，McNemar p=0.2500（不显著）

## 稳定性对比

- 最大 trial 次数：3 → 3
- trial 结果一致率：100.0% → 50.0%（-50.0%）
- k=1：至少一次通过 100.0% → 83.3%；全部通过 100.0% → 83.3%
- k=2：至少一次通过 100.0% → 100.0%；全部通过 100.0% → 66.7%
- k=3：至少一次通过 100.0% → 100.0%；全部通过 100.0% → 50.0%
- flaky 用例：基线 0 个，候选 3 个
- 新增不稳定用例：stab-001, stab-003, stab-005

## Metric deltas

| Metric | Delta |
| --- | ---: |
| task_success_rate | -0.5000 |
| p95_latency_ms | +0.0000 |
| avg_tokens | -87.3300 |
| avg_cost | +0.0000 |
| soft_warning_total | +6.0000 |

## Dimension pass-rate deltas

| Dimension | Delta |
| --- | ---: |
| consistency | -0.5000 |
| correctness | +0.0000 |
| efficiency | +0.0000 |
| grounding | +0.0000 |
| observability | +0.0000 |
| tool_use | +0.0000 |

## Regressions

- `stab-001`
- `stab-003`
- `stab-005`

## Improvements

- None

## 变化原因

### 变好原因

- 平均 Token 678.5 → 591.2

### 变差原因

- 新增失败检查：consistency/consistent_output, consistency/consistent_tool_calls（consistency/consistent_output: trials produced different final outputs; consistency/consistent_tool_calls: trials produced different tool call sequences）
- 新增失败检查：consistency/consistent_output, consistency/consistent_tool_calls（consistency/consistent_output: trials produced different final outputs; consistency/consistent_tool_calls: trials produced different tool call sequences）
- 新增失败检查：consistency/consistent_output, consistency/consistent_tool_calls（consistency/consistent_output: trials produced different final outputs; consistency/consistent_tool_calls: trials produced different tool call sequences）
- 维度 consistency 通过率 100.0% → 50.0%
- 任务成功率 100.0% → 50.0%
- 软告警数 0 → 6


## 用例差异详情

### `stab-001`（变差）

- 结果：通过 → 未通过
- 新增失败检查：consistency/consistent_output, consistency/consistent_tool_calls
- 输出：未变化
- 工具调用：未变化

### `stab-003`（变差）

- 结果：通过 → 未通过
- 新增失败检查：consistency/consistent_output, consistency/consistent_tool_calls
- 输出：未变化
- 工具调用：未变化

### `stab-005`（变差）

- 结果：通过 → 未通过
- 新增失败检查：consistency/consistent_output, consistency/consistent_tool_calls
- 输出：未变化
- 工具调用：未变化


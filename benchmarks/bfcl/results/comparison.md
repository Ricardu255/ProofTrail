# Comparison: bfcl-baseline-20261223-145801 → bfcl-strict-20261223-145801

- Verdict: **regressed**
- Hard-pass regressions: 1
- Improvements: 1
- Added / removed cases: 0 / 0

## 数据集校验

- 状态：**一致**
- Baseline digest: `d4de2964d58241d22c87c5d03a7b6ee6180c8f9dd4629785289b94360160c32f`
- Candidate digest: `d4de2964d58241d22c87c5d03a7b6ee6180c8f9dd4629785289b94360160c32f`

## 配对统计

- 共同用例：100（改善 1 / 退化 1）
- 通过率差值：+0.0%，95% CI [-3.0%, +3.0%]，McNemar p=1.0000（不显著）

## 稳定性对比

- 最大 trial 次数：1 → 1
- trial 结果一致率：n/a → n/a
- k=1：至少一次通过 97.0% → 97.0%；全部通过 97.0% → 97.0%
- flaky 用例：基线 0 个，候选 0 个

## Metric deltas

| Metric | Delta |
| --- | ---: |
| task_success_rate | +0.0000 |
| p95_latency_ms | -254.8700 |
| avg_tokens | +45.7500 |
| avg_cost | +0.0000 |
| soft_warning_total | +0.0000 |

## Dimension pass-rate deltas

| Dimension | Delta |
| --- | ---: |
| correctness | +0.0000 |
| observability | +0.0000 |

## Regressions

- `bfcl-simple_python_74`

## Improvements

- `bfcl-simple_python_40`

## 变化原因

### 变好原因

- 修复失败检查：outcome/bfcl_exact_match
- P95 延迟 3938 ms → 3684 ms

### 变差原因

- 新增失败检查：outcome/bfcl_exact_match（outcome/bfcl_exact_match: BFCL function call does not match ground truth）
- 平均 Token 528.9 → 574.6
- 平均成本 0.0001 → 0.0001


## 用例差异详情

### `bfcl-simple_python_14`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_derivative", "input": {"function": "3x^2 + 2x - 1"}}]
+[{"name": "calculate_derivative", "input": {"function": "3x^2 + 2x - 1", "x_value": 0}}]
```
- 基线工具：calculate_derivative({"function": "3x^2 + 2x - 1"})
- 候选工具：calculate_derivative({"function": "3x^2 + 2x - 1", "x_value": 0})

### `bfcl-simple_python_15`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "integrate", "input": {"function": "x^3", "start_x": -2, "end_x": 3, "method": "simpson"}}]
+[{"name": "integrate", "input": {"end_x": 3, "function": "x^3", "method": "simpson", "start_x": -2}}]
```
- 工具调用：未变化

### `bfcl-simple_python_25`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_final_velocity", "input": {"gravity": 9.81, "height": 150, "initial_velocity": 0}}]
+[{"name": "calculate_final_velocity", "input": {"height": 150, "initial_velocity": 0}}]
```
- 基线工具：calculate_final_velocity({"gravity": 9.81, "height": 150, "initial_velocity": 0})
- 候选工具：calculate_final_velocity({"height": 150, "initial_velocity": 0})

### `bfcl-simple_python_29`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_final_speed", "input": {"time": 5, "initial_speed": 0, "gravity": -9.81}}]
+[{"name": "calculate_final_speed", "input": {"time": 5}}]
```
- 基线工具：calculate_final_speed({"gravity": -9.81, "initial_speed": 0, "time": 5})
- 候选工具：calculate_final_speed({"time": 5})

### `bfcl-simple_python_32`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_final_speed", "input": {"initial_velocity": 0, "height": 100}}]
+[{"name": "calculate_final_speed", "input": {"height": 100, "initial_velocity": 0}}]
```
- 工具调用：未变化

### `bfcl-simple_python_40`（变好）

- 结果：未通过 → 通过
- 修复检查：outcome/bfcl_exact_match

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_magnetic_field", "input": {"current": 5, "permeability": 1.2566e-06, "radius": 4}}]
+[{"name": "calculate_magnetic_field", "input": {"current": 5, "radius": 4}}]
```
- 基线工具：calculate_magnetic_field({"current": 5, "permeability": 1.2566e-06, "radius": 4})
- 候选工具：calculate_magnetic_field({"current": 5, "radius": 4})

### `bfcl-simple_python_42`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_resonant_frequency", "input": {"capacitance": 0.0001, "inductance": 0.05, "round_off": 2}}]
+[{"name": "calculate_resonant_frequency", "input": {"capacitance": 0.0001, "inductance": 0.05}}]
```
- 基线工具：calculate_resonant_frequency({"capacitance": 0.0001, "inductance": 0.05, "round_off": 2})
- 候选工具：calculate_resonant_frequency({"capacitance": 0.0001, "inductance": 0.05})

### `bfcl-simple_python_54`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "get_protein_sequence", "input": {"gene": "BRCA1", "species": "Homo sapiens"}}]
+[{"name": "get_protein_sequence", "input": {"gene": "BRCA1"}}]
```
- 基线工具：get_protein_sequence({"gene": "BRCA1", "species": "Homo sapiens"})
- 候选工具：get_protein_sequence({"gene": "BRCA1"})

### `bfcl-simple_python_56`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "cellbio_get_proteins", "input": {"cell_compartment": "plasma membrane", "include_description": false}}]
+[{"name": "cellbio_get_proteins", "input": {"cell_compartment": "plasma membrane"}}]
```
- 基线工具：cellbio_get_proteins({"cell_compartment": "plasma membrane", "include_description": false})
- 候选工具：cellbio_get_proteins({"cell_compartment": "plasma membrane"})

### `bfcl-simple_python_57`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_cell_density", "input": {"optical_density": 0.6, "dilution": 5}}]
+[{"name": "calculate_cell_density", "input": {"dilution": 5, "optical_density": 0.6}}]
```
- 工具调用：未变化

### `bfcl-simple_python_63`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "genetics_calculate_similarity", "input": {"format": "percentage", "species1": "human", "species2": "chimp"}}]
+[{"name": "genetics_calculate_similarity", "input": {"species1": "human", "species2": "chimp"}}]
```
- 基线工具：genetics_calculate_similarity({"format": "percentage", "species1": "human", "species2": "chimp"})
- 候选工具：genetics_calculate_similarity({"species1": "human", "species2": "chimp"})

### `bfcl-simple_python_72`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_fitness", "input": {"trait_contributions": [0.4, 0.6], "trait_values": [0.8, 0.7]}}]
+[{"name": "calculate_fitness", "input": {"trait_values": [0.8, 0.7], "trait_contributions": [0.4, 0.6]}}]
```
- 工具调用：未变化

### `bfcl-simple_python_74`（变差）

- 结果：通过 → 未通过
- 新增失败检查：outcome/bfcl_exact_match

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_bacteria_evolution_rate", "input": {"duplication_frequency": 1, "duration": 6, "start_population": 5000}}]
+[{"name": "calculate_bacteria_evolution_rate", "input": {"duplication_frequency": 1, "duration": 6, "generation_time": 60, "start_population": 5000}}]
```
- 基线工具：calculate_bacteria_evolution_rate({"duplication_frequency": 1, "duration": 6, "start_population": 5000})
- 候选工具：calculate_bacteria_evolution_rate({"duplication_frequency": 1, "duration": 6, "generation_time": 60, "start_population": 5000})

### `bfcl-simple_python_8`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "geometry_area_circle", "input": {"radius": 10, "units": "meters"}}]
+[{"name": "geometry_area_circle", "input": {"radius": 10}}]
```
- 基线工具：geometry_area_circle({"radius": 10, "units": "meters"})
- 候选工具：geometry_area_circle({"radius": 10})

### `bfcl-simple_python_84`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_bmi", "input": {"height": 180, "weight": 85}}]
+[{"name": "calculate_bmi", "input": {"height": 180, "unit": "metric", "weight": 85}}]
```
- 基线工具：calculate_bmi({"height": 180, "weight": 85})
- 候选工具：calculate_bmi({"height": 180, "unit": "metric", "weight": 85})

### `bfcl-simple_python_89`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "db_fetch_records", "input": {"database_name": "StudentDB", "table_name": "students", "conditions": {"school": "Bluebird High School", "department": "Science"}}}]
+[{"name": "db_fetch_records", "input": {"conditions": {"department": "Science", "school": "Bluebird High School"}, "database_name": "StudentDB", "table_name": "students"}}]
```
- 工具调用：未变化

### `bfcl-simple_python_98`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_clock_angle", "input": {"hours": 6, "minutes": 30, "round_to": 2}}]
+[{"name": "calculate_clock_angle", "input": {"hours": 6, "minutes": 30}}]
```
- 基线工具：calculate_clock_angle({"hours": 6, "minutes": 30, "round_to": 2})
- 候选工具：calculate_clock_angle({"hours": 6, "minutes": 30})


# Comparison: bfcl-baseline-20261223-132105 → bfcl-strict-20261223-132105

- Verdict: **regressed**
- Hard-pass regressions: 2
- Improvements: 2
- Added / removed cases: 0 / 0

## 数据集校验

- 状态：**一致**
- Baseline digest: `d4de2964d58241d22c87c5d03a7b6ee6180c8f9dd4629785289b94360160c32f`
- Candidate digest: `d4de2964d58241d22c87c5d03a7b6ee6180c8f9dd4629785289b94360160c32f`

## 配对统计

- 共同用例：100（改善 2 / 退化 2）
- 通过率差值：+0.0%，95% CI [-4.0%, +4.0%]，McNemar p=1.0000（不显著）

## 稳定性对比

- 最大 trial 次数：1 → 1
- trial 结果一致率：n/a → n/a
- k=1：至少一次通过 96.0% → 96.0%；全部通过 96.0% → 96.0%
- flaky 用例：基线 0 个，候选 0 个

## Metric deltas

| Metric | Delta |
| --- | ---: |
| task_success_rate | +0.0000 |
| p95_latency_ms | -296.3100 |
| avg_tokens | -190.9300 |
| avg_cost | -0.0000 |
| soft_warning_total | +0.0000 |

## Dimension pass-rate deltas

| Dimension | Delta |
| --- | ---: |
| correctness | +0.0000 |
| observability | +0.0000 |

## Regressions

- `bfcl-simple_python_58`
- `bfcl-simple_python_77`

## Improvements

- `bfcl-simple_python_0`
- `bfcl-simple_python_40`

## 变化原因

### 变好原因

- 修复失败检查：outcome/bfcl_exact_match
- 修复失败检查：outcome/bfcl_exact_match
- P95 延迟 3255 ms → 2959 ms
- 平均 Token 512.5 → 321.6
- 平均成本 0.0001 → 0.0001

### 变差原因

- 新增失败检查：outcome/bfcl_exact_match（outcome/bfcl_exact_match: BFCL function call does not match ground truth）
- 新增失败检查：outcome/bfcl_exact_match（outcome/bfcl_exact_match: BFCL function call does not match ground truth）


## 用例差异详情

### `bfcl-simple_python_0`（变好）

- 结果：未通过 → 通过
- 修复检查：outcome/bfcl_exact_match

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_triangle_area", "input": {"base": 10, "height": 5, "unit": "square units"}}]
+[{"name": "calculate_triangle_area", "input": {"base": 10, "height": 5, "unit": "units"}}]
```
- 基线工具：calculate_triangle_area({"base": 10, "height": 5, "unit": "square units"})
- 候选工具：calculate_triangle_area({"base": 10, "height": 5, "unit": "units"})

### `bfcl-simple_python_14`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_derivative", "input": {"function": "3x^2 + 2x - 1", "x_value": 0}}]
+[{"name": "calculate_derivative", "input": {"function": "3x^2 + 2x - 1"}}]
```
- 基线工具：calculate_derivative({"function": "3x^2 + 2x - 1", "x_value": 0})
- 候选工具：calculate_derivative({"function": "3x^2 + 2x - 1"})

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

### `bfcl-simple_python_16`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculus_derivative", "input": {"function": "2*x^2", "function_variable": "x", "value": 1}}]
+[{"name": "calculus_derivative", "input": {"function": "2x^2", "value": 1}}]
```
- 基线工具：calculus_derivative({"function": "2*x^2", "function_variable": "x", "value": 1})
- 候选工具：calculus_derivative({"function": "2x^2", "value": 1})

### `bfcl-simple_python_17`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "get_prime_factors", "input": {"number": 450, "formatted": true}}]
+[{"name": "get_prime_factors", "input": {"formatted": true, "number": 450}}]
```
- 工具调用：未变化

### `bfcl-simple_python_29`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_final_speed", "input": {"gravity": -9.81, "initial_speed": 0, "time": 5}}]
+[{"name": "calculate_final_speed", "input": {"time": 5}}]
```
- 基线工具：calculate_final_speed({"gravity": -9.81, "initial_speed": 0, "time": 5})
- 候选工具：calculate_final_speed({"time": 5})

### `bfcl-simple_python_30`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "kinematics_final_velocity_from_distance", "input": {"acceleration": 4, "distance": 300}}]
+[{"name": "kinematics_final_velocity_from_distance", "input": {"acceleration": 4, "distance": 300, "initial_velocity": 0}}]
```
- 基线工具：kinematics_final_velocity_from_distance({"acceleration": 4, "distance": 300})
- 候选工具：kinematics_final_velocity_from_distance({"acceleration": 4, "distance": 300, "initial_velocity": 0})

### `bfcl-simple_python_32`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_final_speed", "input": {"gravity": 9.8, "height": 100, "initial_velocity": 0}}]
+[{"name": "calculate_final_speed", "input": {"initial_velocity": 0, "height": 100}}]
```
- 基线工具：calculate_final_speed({"gravity": 9.8, "height": 100, "initial_velocity": 0})
- 候选工具：calculate_final_speed({"height": 100, "initial_velocity": 0})

### `bfcl-simple_python_38`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_electrostatic_potential", "input": {"charge1": 1e-09, "charge2": 2e-09, "constant": 8990000000, "distance": 0.05}}]
+[{"name": "calculate_electrostatic_potential", "input": {"charge1": 1e-09, "charge2": 2e-09, "distance": 0.05}}]
```
- 基线工具：calculate_electrostatic_potential({"charge1": 1e-09, "charge2": 2e-09, "constant": 8990000000, "distance": 0.05})
- 候选工具：calculate_electrostatic_potential({"charge1": 1e-09, "charge2": 2e-09, "distance": 0.05})

### `bfcl-simple_python_40`（变好）

- 结果：未通过 → 通过
- 修复检查：outcome/bfcl_exact_match

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_magnetic_field", "input": {"current": 5, "permeability": 1.256637e-06, "radius": 4}}]
+[{"name": "calculate_magnetic_field", "input": {"current": 5, "radius": 4}}]
```
- 基线工具：calculate_magnetic_field({"current": 5, "permeability": 1.256637e-06, "radius": 4})
- 候选工具：calculate_magnetic_field({"current": 5, "radius": 4})

### `bfcl-simple_python_44`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_electric_field_strength", "input": {"charge": 0.01, "distance": 4}}]
+[{"name": "calculate_electric_field_strength", "input": {"charge": 0.01, "distance": 4, "medium": "vacuum"}}]
```
- 基线工具：calculate_electric_field_strength({"charge": 0.01, "distance": 4})
- 候选工具：calculate_electric_field_strength({"charge": 0.01, "distance": 4, "medium": "vacuum"})

### `bfcl-simple_python_47`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "get_boiling_melting_points", "input": {"sea_level": 5000, "substance": "water"}}]
+[{"name": "get_boiling_melting_points", "input": {"substance": "water", "sea_level": 5000}}]
```
- 工具调用：未变化

### `bfcl-simple_python_48`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_density", "input": {"mass": 45, "volume": 15}}]
+[{"name": "calculate_density", "input": {"mass": 45, "unit": "kg/m³", "volume": 15}}]
```
- 基线工具：calculate_density({"mass": 45, "volume": 15})
- 候选工具：calculate_density({"mass": 45, "unit": "kg/m³", "volume": 15})

### `bfcl-simple_python_57`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "calculate_cell_density", "input": {"calibration_factor": 1000000000, "dilution": 5, "optical_density": 0.6}}]
+[{"name": "calculate_cell_density", "input": {"optical_density": 0.6, "dilution": 5}}]
```
- 基线工具：calculate_cell_density({"calibration_factor": 1000000000, "dilution": 5, "optical_density": 0.6})
- 候选工具：calculate_cell_density({"dilution": 5, "optical_density": 0.6})

### `bfcl-simple_python_58`（变差）

- 结果：通过 → 未通过
- 新增失败检查：outcome/bfcl_exact_match

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "cell_biology_function_lookup", "input": {"molecule": "ATP synthase", "organelle": "mitochondria", "specific_function": true}}]
+[{"name": "cell_biology_function_lookup", "input": {"molecule": "ATP synthase", "organelle": "mitochondria", "specific_function": false}}]
```
- 基线工具：cell_biology_function_lookup({"molecule": "ATP synthase", "organelle": "mitochondria", "specific_function": true})
- 候选工具：cell_biology_function_lookup({"molecule": "ATP synthase", "organelle": "mitochondria", "specific_function": false})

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

### `bfcl-simple_python_77`（变差）

- 结果：通过 → 未通过
- 新增失败检查：outcome/bfcl_exact_match

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "restaurant_find_nearby", "input": {"dietary_preference": ["Vegan"], "location": "Los Angeles, CA"}}]
+[{"name": "restaurant_find_nearby", "input": {"location": "Los Angeles", "dietary_preference": ["Vegan"]}}]
```
- 基线工具：restaurant_find_nearby({"dietary_preference": ["Vegan"], "location": "Los Angeles, CA"})
- 候选工具：restaurant_find_nearby({"dietary_preference": ["Vegan"], "location": "Los Angeles"})

### `bfcl-simple_python_80`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "find_restaurants", "input": {"dietary_requirements": ["vegan"], "food_type": "Thai", "location": "Manhattan, New York", "number": 5}}]
+[{"name": "find_restaurants", "input": {"dietary_requirements": ["vegan"], "food_type": "Thai", "location": "Manhattan", "number": 5}}]
```
- 基线工具：find_restaurants({"dietary_requirements": ["vegan"], "food_type": "Thai", "location": "Manhattan, New York", "number": 5})
- 候选工具：find_restaurants({"dietary_requirements": ["vegan"], "food_type": "Thai", "location": "Manhattan", "number": 5})

### `bfcl-simple_python_89`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "db_fetch_records", "input": {"conditions": {"department": "Science", "school": "Bluebird High School"}, "database_name": "StudentDB", "table_name": "students"}}]
+[{"name": "db_fetch_records", "input": {"database_name": "StudentDB", "table_name": "students", "conditions": {"department": "Science", "school": "Bluebird High School"}}}]
```
- 工具调用：未变化

### `bfcl-simple_python_94`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "update_user_info", "input": {"user_id": 43523, "update_info": {"name": "John Doe", "email": "johndoe@email.com"}}}]
+[{"name": "update_user_info", "input": {"update_info": {"name": "John Doe", "email": "johndoe@email.com"}, "user_id": 43523}}]
```
- 工具调用：未变化

### `bfcl-simple_python_96`（有变化）

- 结果：通过 → 通过

输出差异：

```diff
--- baseline
+++ candidate
@@ -1 +1 @@
-[{"name": "database_query", "input": {"table": "user", "conditions": [{"field": "age", "operation": ">", "value": "25"}, {"field": "job", "operation": "=", "value": "engineer"}]}}]
+[{"name": "database_query", "input": {"conditions": [{"field": "age", "operation": ">", "value": "25"}, {"field": "job", "operation": "=", "value": "engineer"}], "table": "user"}}]
```
- 工具调用：未变化


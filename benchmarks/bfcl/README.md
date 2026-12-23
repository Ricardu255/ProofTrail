# BFCL 真实基准评测（简单工具调用）

数据来自 Berkeley Function Calling Leaderboard（BFCL）`BFCL_v4_simple_python` 前 100 条
（`ShishirPatil/gorilla` 仓库 `berkeley-function-call-leaderboard/bfcl_eval/data`），用于验证
ProofTrail 在真实模型、真实函数 Schema 和真实工具调用题目上的端到端执行与版本对比链路。

- 任务：单轮函数调用，模型需从提供的工具中选出正确函数并给出参数（AST/参数判定）
- 用例文件：`benchmarks/bfcl/cases_100.jsonl`（每行包含函数 Schema、问题与多个可接受 ground truth）
- 判分器：`prooftrail.bfcl.bfcl_check`
  - 工具名经清洗/映射还原后精确匹配
  - 参数按 BFCL 规则做字符串宽松比较（大小写/空格/常见数学符号归一化）、可选参数与嵌套 dict/list 子集匹配
- 被测模型：OpenCode Go 网关，`deepseek-v4.1-flash`（Anthropic Messages 兼容端点 `https://opencode.ai/inference/go/anthropic`）
- 对比版本：`baseline` vs `strict` Prompt（差量约束提示词，见 `scripts/run_bfcl_benchmark.py`）
- 运行参数：100 用例 × 2 版本 × 1 trial，workers=4，effort=low

## 结果（2026-12-23）

| 版本 | 通过率 | 平均 Token | 总成本 | P95 延迟 |
| --- | ---: | ---: | ---: | ---: |
| baseline | 96/100 (96.0%) | 512.5 | $0.0128 | 3255 ms |
| strict | 96/100 (96.0%) | 321.6 | $0.0098 | 2959 ms |

配对对比（相同数据集摘要 `d4de2964...`）：

- 共同用例 100；pass 差值 `+0.0%`，95% bootstrap CI `[-4.0%, +4.0%]`，精确 McNemar `p = 1.0000`（不显著）
- 改善用例 2 条：`simple_python_0`、`simple_python_40`；退化用例 2 条：`simple_python_58`、`simple_python_77`
- strict 平均 Token 降低 **37.3%**（51250 → 32157），成本降低 **23.1%**（$0.0128 → $0.0098）
- 评测框架保守策略：存在用例退化时 verdict 为 `regressed`；统计检验显示通过率无显著差异

失败样例（baseline 4 条 / strict 4 条）：

- 两者共有：`simple_python_51`（`isothermal` 默认 True，模型给 False）、`simple_python_55`（`cell_type` 给 "human cell" 而非 "human"）
- strict 额外：`simple_python_58`（`specific_function` 给 False）、`simple_python_77`
- baseline 额外：`simple_python_0`、`simple_python_40`

完整结果：`results/baseline/`、`results/strict/`、`results/comparison.md`、`results/comparison.json`。

## 复现

```bash
# 1) 从 BFCL 原始数据生成前 100 条用例（可选，仓库已带 cases_100.jsonl）
python scripts/build_bfcl_cases.py --limit 100

# 2) 使用 OpenCode Go + DeepSeek Flash 运行（ANTHROPIC_API_KEY 中为 oc_sk_ 开头 key）
python scripts/run_bfcl_benchmark.py --provider opencode-go \
  --limit 100 --workers 4 --output-dir benchmarks/bfcl/results

# 3) 也可以用官方 Anthropic（需要有效 Anthropic key）
python scripts/run_bfcl_benchmark.py --provider anthropic --model claude-opus-5-6 --limit 5
```

说明：这是 BFCL `simple_python` 100 条子集的自测，不是 BFCL 官方完整排行榜成绩；单 trial、每版 Prompt 仅一次运行，结论仅适用于本子集。

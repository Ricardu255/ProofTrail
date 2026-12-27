# BFCL 真实基准评测（简单工具调用）

数据来自 Berkeley Function Calling Leaderboard（BFCL）`BFCL_v4_simple_python` 前 100 条
（`ShishirPatil/gorilla` 仓库 `berkeley-function-call-leaderboard/bfcl_eval/data`），用于验证
ProofTrail 在真实模型、真实函数 Schema 和真实工具调用题目上的端到端执行与版本对比链路。

构建数据集时，所选题目的 ID 和答案文件中的 ID 各自必须非空且唯一。每题至少要有一条有效参考调用，缺少答案时停止构建，保留已有输出。离线构建请同时指定 `--tasks-file` 和 `--answers-file`，指定的文件不存在时会报错。

运行脚本会在读取模型配置之前校验所选用例的参考调用。用例有误时，可按报错中的题号检查 `expected.bfcl_ground_truth`。`--limit` 必须为正整数，`--variants` 中的提示词版本不能留空或重复。

- 任务：单轮函数调用，模型需从提供的工具中选出正确函数并给出参数（AST/参数判定）
- 用例文件：`benchmarks/bfcl/cases_100.jsonl`（每行包含函数 Schema、问题与多个可接受 ground truth）
- 判分器：`prooftrail.bfcl.bfcl_check`
  - 工具名经清洗/映射还原后精确匹配
  - 参数按 BFCL 规则做字符串宽松比较（大小写/空格/常见数学符号归一化）、可选参数与嵌套 dict/list 子集匹配
- 被测模型：OpenCode Go 网关，`deepseek-v4.1-flash`（Anthropic Messages 兼容端点 `https://opencode.ai/inference/go/anthropic`）
- 对比版本：`baseline` vs `strict` Prompt（差量约束提示词，见 `scripts/run_bfcl_benchmark.py`）
  - `baseline`：通用 helpful assistant + 需要时调用工具
  - `strict`：要求选唯一最佳工具、严格抽取必需参数、可选参数仅在工具说明有默认或用户明确暗示时填写、禁止编造/无关调用/凭记忆回答
- 运行参数：100 用例 × 2 版本 × 1 trial，workers=4，effort=low
- Token 统计包含 `input_tokens + cache_read_input_tokens + cache_creation_input_tokens`，成本按 DeepSeek Flash 输入/输出单价估算

## 结果（2026-12-23）

| 版本 | 通过率 | 平均 Token | 总成本 | P95 延迟 |
| --- | ---: | ---: | ---: | ---: |
| baseline | 97/100 (97.0%) | 528.9 | $0.0133 | 3938 ms |
| strict | 97/100 (97.0%) | 574.6 | $0.0138 | 3684 ms |

配对对比（相同数据集摘要一致）：

- 共同用例 100；pass 差值 `+0.0%`，95% bootstrap CI `[-3.0%, +3.0%]`，精确 McNemar `p = 1.0000`（不显著）
- 改善 1 条：`simple_python_40`；退化 1 条：`simple_python_74`
- strict Prompt 平均 Token **+8.6%**（528.9 → 574.6），成本 **+4.1%**（$0.0133 → $0.0138）
- strict 平均延迟略低（单 trial 噪声，不构成显著结论）
- 评测框架保守策略：存在用例退化时 verdict 为 `regressed`；统计检验显示通过率无显著差异

失败样例：

- 两者共有：`simple_python_51`（`isothermal` 默认 True，模型给 False）、`simple_python_55`（`cell_type` 给 "human cell" 而非 "human"）
- baseline 额外：`simple_python_40`
- strict 额外：`simple_python_74`（缺少 optional 参数 `generation_time`）

**关键发现**

1. strict 这类“更谨慎”的 Prompt 在该子集上没有提升准确率（97% vs 97%，差异不显著），反而因为提示词更长/额外约束增加了约 8.6% Token。
2. 早先一次运行看到“strict 省 37% Token”是 **prompt cache 记账假象**：之前只记录 `input_tokens` 而忽略 `cache_read_input_tokens`，且 strict 因在 baseline 之后运行命中了相同工具 schema 的缓存。现已改为记录全部 input + cache token，并验证 token 实际略升。
3. 这说明评测工具的“缓存/顺序偏差”会和真实改动混淆；对比时必须把 cache token 计入并保持公平顺序（本次 2 版同题同 schema 重复运行）。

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

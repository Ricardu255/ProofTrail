"""JSON (source of truth) and Markdown report rendering."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .html_report import render_html
from .otel import write_otlp_export
from .redact import redact_text, sanitize_text, sanitize_value

_SAFE_EXECUTION_MESSAGE_RE = re.compile(
    r"framework or adapter execution failed( \((?:call_agent|read_trace|read_state)\))?"
)


def _safe_review_check(check: Mapping[str, Any]) -> Mapping[str, Any]:
    sanitized = sanitize_value(check)
    if not isinstance(sanitized, Mapping):
        return sanitized
    name = str(sanitized.get("name") or "")
    if name == "execution_error":
        message = str(sanitized.get("message") or "")
        if not _SAFE_EXECUTION_MESSAGE_RE.fullmatch(message):
            message = "framework or adapter execution failed"
        return {
            **sanitized,
            "actual": "execution failed",
            "message": message,
        }
    if name == "check_error":
        return {
            **sanitized,
            "actual": "checks failed",
            "message": "framework check evaluation failed",
        }
    return sanitized


def _safe_review_trial_failure(item: Mapping[str, Any]) -> Mapping[str, Any]:
    sanitized = sanitize_value(item)
    if not isinstance(sanitized, Mapping):
        return sanitized
    stage = str(sanitized.get("stage") or "")
    check = str(sanitized.get("check") or "")
    if stage == "execution" and check == "execution_error":
        return {**sanitized, "message": "framework or adapter execution failed"}
    if stage == "checks" and check == "check_error":
        return {**sanitized, "message": "framework check evaluation failed"}
    return sanitized


def _soft_review_items(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Soft/candidate failures across all trials, deduplicated per rule.

    Top-level ``checks`` only describe the first trial (and consistency
    checks); ``trial_failures`` carries every trial. Both are merged here so
    the review queue and Markdown report share one selection rule.
    """
    items: dict[tuple[str, str, str], dict[str, Any]] = {}
    for check in record.get("checks", []) or []:
        if not isinstance(check, Mapping):
            continue
        level = str(check.get("level") or "")
        if level in {"soft", "candidate"} and not check.get("passed"):
            stage = str(check.get("layer") or "")
            name = str(check.get("name") or "")
            items.setdefault(
                (stage, name, level),
                {
                    "stage": stage,
                    "check": name,
                    "level": level,
                    "message": sanitize_text(check.get("message") or check.get("actual") or ""),
                    "trials": [],
                },
            )
    for item in record.get("trial_failures") or []:
        if not isinstance(item, Mapping):
            continue
        level = str(item.get("level") or "")
        if level not in {"soft", "candidate"}:
            continue
        stage = str(item.get("stage") or "")
        name = str(item.get("check") or "")
        entry = items.setdefault(
            (stage, name, level),
            {
                "stage": stage,
                "check": name,
                "level": level,
                "message": sanitize_text(item.get("message") or ""),
                "trials": [],
            },
        )
        if item.get("message"):
            entry["message"] = sanitize_text(item["message"])
        trial = item.get("trial")
        if trial not in entry["trials"]:
            entry["trials"].append(trial)
    return list(items.values())


def build_review_queue(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Rows for human review: hard failures and cases with soft/candidate warnings."""
    run = document.get("run") or {}
    rows: list[dict[str, Any]] = []
    for record in document.get("results") or []:
        failed_checks = [check for check in record.get("checks", []) if not check.get("passed")]
        hard_failure = not record.get("hard_pass")
        soft_items = _soft_review_items(record)
        if not failed_checks and not hard_failure and not soft_items:
            continue
        case = record.get("case") or {}
        trial_failures = [
            _safe_review_trial_failure(item)
            for item in (record.get("trial_failures") or [])
            if isinstance(item, Mapping)
        ]
        trial_summary = "; ".join(
            _format_trial_failure(item)
            for item in trial_failures
            if isinstance(item, Mapping)
        )
        rows.append(
            {
                "run_id": run.get("run_id"),
                "case_id": case.get("case_id"),
                "scenario": case.get("scenario"),
                "auto_result": "hard_failure" if hard_failure else "review_candidate",
                "failed_checks": [
                    _safe_review_check(check)
                    for check in failed_checks
                    if isinstance(check, Mapping)
                ],
                "trial_failures": trial_failures,
                "trial_failure_summary": trial_summary,
                "llm_review": sanitize_value(record.get("llm_review") or {}),
                "human_decision": "",
                "human_conclusion": "",
            }
        )
    return rows


def write_run_artifacts(document: Mapping[str, Any], output_dir: str | Path) -> dict[str, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    results_path = out / "results.json"
    report_path = out / "report.md"
    html_path = out / "report.html"
    otlp_path = out / "traces.otlp.json"
    review_queue_path = out / "review_queue.jsonl"
    results_path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    report_path.write_text(render_markdown(document), encoding="utf-8")
    html_path.write_text(render_html(document), encoding="utf-8")
    review_rows = build_review_queue(document)
    review_queue_path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in review_rows),
        encoding="utf-8",
    )
    write_otlp_export(document, otlp_path)
    return {
        "results": results_path,
        "report": report_path,
        "html": html_path,
        "otlp": otlp_path,
        "review_queue": review_queue_path,
    }


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _ci(ci: Any) -> str:
    if isinstance(ci, (list, tuple)) and len(ci) == 2:
        return f"[{ci[0]:.2f}, {ci[1]:.2f}]"
    return ""


def render_markdown(document: Mapping[str, Any]) -> str:
    run = document.get("run") or {}
    summary = document.get("summary") or {}
    results = document.get("results") or []

    lines: list[str] = [
        f"# Agent Evaluation Report — {run.get('run_id', 'unknown')}",
        "",
        f"- Adapter: `{run.get('adapter', 'unknown')}`",
        f"- Suite: `{run.get('suite', 'unknown')}`",
        f"- Source: `{run.get('source', 'unknown')}`",
        f"- Status: **{run.get('status', 'unknown')}**",
        f"- Cases: {summary.get('cases', 0)}",
        f"- Hard failures: {run.get('hard_failures', 0)}",
        f"- Soft/review warnings: {run.get('soft_warnings', 0)}",
    ]
    if run.get("run_identity"):
        lines.append(f"- Run identity: `{run.get('run_identity')}`")
    if run.get("framework_version"):
        lines.append(f"- Framework version: `{run.get('framework_version')}`")

    latency = summary.get("latency") or {}
    agent_latency = latency.get("agent") or {}
    wall_latency = latency.get("wall") or {}
    tokens = summary.get("tokens") or {}
    cost = summary.get("cost") or {}
    tools = summary.get("tools") or {}
    reliability = summary.get("reliability") or {}
    sequence = tools.get("sequence_match") or {}
    pricing_configured = cost.get("pricing_configured")
    if pricing_configured is None and "pricing_source" in cost:
        pricing_configured = cost.get("pricing_source") == "configured"
    pricing_label = (
        "configured" if pricing_configured is True
        else ("unconfigured" if pricing_configured is False else "unknown")
    )
    usage_known = tokens.get("usage_known", cost.get("usage_known"))
    usage_label = (
        "known" if usage_known is True
        else ("unknown" if usage_known is False else "unknown")
    )

    lines += [
        "",
        "## Headline metrics",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        (
            f"| Task success rate | {_pct(float(summary.get('task_success_rate', 0.0)))} "
            f"({summary.get('hard_passes', 0)}/{summary.get('cases', 0)}) "
            f"95% CI {_ci(summary.get('task_success_ci95'))} |"
        ),
        f"| Soft / review warnings | {summary.get('soft_warning_total', 0)} |",
        (
            f"| Latency (agent events) | mean {agent_latency.get('mean_ms', 0)}ms, "
            f"P50 {agent_latency.get('p50_ms', 0)}ms, P95 {agent_latency.get('p95_ms', 0)}ms |"
        ),
        (
            f"| Latency (wall clock) | P50 {wall_latency.get('p50_ms', 0)}ms, "
            f"P95 {wall_latency.get('p95_ms', 0)}ms |"
        ),
        (
            f"| Tokens | input {tokens.get('input', 0)}, output {tokens.get('output', 0)}, "
            f"avg/case {tokens.get('avg_total', 0)} |"
        ),
        (
            f"| Estimated cost (by configured pricing) | total {cost.get('total', 0)} "
            f"{cost.get('currency', '')}, avg/case {cost.get('avg', 0)} "
            f"· pricing={pricing_label} · usage={usage_label} |"
        ),
        (
            f"| Tool usage | calls {tools.get('total_calls', 0)}, "
            f"avg/case {tools.get('avg_calls_per_case', 0)}, error rate {_pct(float(tools.get('error_rate', 0.0)))} |"
        ),
        (
            "| Tool sequence exact match | "
            + (
                f"{_pct(float(sequence.get('rate', 0.0)))} "
                f"({sequence.get('matched', 0)}/{sequence.get('total', 1000 if sequence else 0)})"
                if sequence.get("total")
                else "n/a"
            )
            + " |"
        ),
    ]
    for row in summary.get("pass_at_k") or []:
        lines.append(
            f"| 多次采样（{row['k']} 次） | 至少一次通过 {_pct(float(row['pass_at_k']))} · "
            f"全部通过 {_pct(float(row['pass_all_at_k']))} · {row['cases']} 个用例参与 |"
        )
    if reliability.get("trial_agreement_rate") is not None:
        lines.append(
            f"| Trial success agreement | {_pct(float(reliability['trial_agreement_rate']))} |"
        )
    consistency = reliability.get("output_consistency")
    if consistency:
        lines.append(
            f"| Output consistency checks | {_pct(float(consistency['pass_rate']))} "
            f"({consistency['passed']}/{consistency['total']}) |"
        )

    policy_gate = document.get("policy_gate") or {}
    if policy_gate:
        lines += [
            "",
            "## Policy gate",
            "",
            f"- Status: **{policy_gate.get('status', 'unknown')}** "
            f"({policy_gate.get('passed', 0)}/{policy_gate.get('total', 0)})",
            "",
            "| Check | Result | Actual | Expected | Reason |",
            "| --- | --- | ---: | ---: | --- |",
        ]
        for check in policy_gate.get("checks") or []:
            result_label = "PASS" if check.get("passed") else "FAIL"
            message = str(check.get("message") or "").replace("|", "\\|")
            lines.append(
                f"| {check.get('name')} | {result_label} | {check.get('actual')} | "
                f"{check.get('expected')} | {message} |"
            )

    dimension_stats = (summary.get("checks") or {}).get("by_dimension") or {}
    lines += ["", "## Dimension breakdown", ""]
    if dimension_stats:
        lines += [
            "| Dimension | Checks | Pass rate | Avg score | 95% CI |",
            "| --- | ---: | ---: | ---: | --- |",
        ]
        for dimension, stats in dimension_stats.items():
            lines.append(
                f"| {dimension} | {stats['total']} | {_pct(float(stats['pass_rate']))} "
                f"| {stats['avg_score']:.3f} | {_ci(stats.get('ci95'))} |"
            )
    else:
        lines.append("_No deterministic checks recorded._")

    check_stats = (summary.get("checks") or {}).get("by_check") or {}
    if check_stats:
        lines += ["", "### Check breakdown", "", "| Check | Passed | Pass rate |", "| --- | ---: | ---: |"]
        for name, stats in check_stats.items():
            lines.append(f"| `{name}` | {stats['passed']}/{stats['total']} | {_pct(float(stats['pass_rate']))} |")

    scenarios = summary.get("scenarios") or {}
    if scenarios:
        lines += [
            "",
            "## Scenario statistics",
            "",
            "| Scenario | Cases | Pass rate | 95% CI | P95 latency | Avg tokens |",
            "| --- | ---: | ---: | --- | ---: | ---: |",
        ]
        for scenario, stats in scenarios.items():
            lines.append(
                f"| {scenario} | {stats['cases']} | {_pct(float(stats['pass_rate']))} "
                f"| {_ci(stats.get('ci95'))} | {stats['p95_latency_ms']}ms | {stats['avg_tokens']} |"
            )

    semantic = summary.get("semantic_advisory") or {}
    if semantic:
        lines += [
            "",
            "## Semantic advisory (non-authoritative)",
            "",
            "| Criterion | Judged | Pass rate | Avg score |",
            "| --- | ---: | ---: | ---: |",
        ]
        for name, stats in semantic.items():
            lines.append(
                f"| {name} | {stats['judged']} | {_pct(float(stats['pass_rate']))} "
                f"| {stats['avg_score']:.3f} |"
            )

    coverage = []
    for record in results:
        review = record.get("llm_review") or {}
        scope = review.get("semantic_scope")
        if not scope:
            continue
        case_id = (record.get("case") or {}).get("case_id", "?")
        total = scope["executions"]
        requested = scope["samples_per_criterion"]
        rows = review.get("semantic_evaluators") or []
        if not rows:
            reason = "no trace" if not scope["selected_trial"] else "evaluation unavailable"
            coverage.append(f"- {case_id}: 0/{total} ({reason})")
        for row in rows:
            valid = row.get("samples", 0)
            sent = bool(valid or row.get("errors"))
            note = "trial 1 only" if sent else row.get("reason", "skipped")
            coverage.append(
                f"- {case_id} / {row['name']}: submitted {int(sent)}/{total} trials ({note}), "
                f"valid scores {valid}/{requested} requested"
            )
    if coverage:
        lines += ["", "### Semantic coverage (first trace only)", "", *coverage]

    modules: Counter[str] = Counter()
    failure_lines: list[str] = []
    review_lines: list[str] = []
    for record in results:
        case_id = (record.get("case") or {}).get("case_id", "?")
        scenario = (record.get("case") or {}).get("scenario", "default")
        failed_checks = [c for c in record.get("checks", []) if not c.get("passed")]
        for check in failed_checks:
            modules.update(check.get("suspected_modules") or [])
        trial_failures = record.get("trial_failures") or []
        if not record.get("hard_pass"):
            if trial_failures:
                details = "; ".join(_format_trial_failure(item) for item in trial_failures)
            else:
                details = "; ".join(
                    f"{c.get('layer')}/{c.get('name')}: "
                    f"{sanitize_text(c.get('message') or c.get('actual'))}"
                    for c in failed_checks
                )
            failure_lines.append(
                f"- `{case_id}` ({scenario}): {details or record.get('error') or 'failed'}"
            )
        soft_items = _soft_review_items(record)
        if soft_items:
            parts = []
            for item in soft_items:
                trials = [trial for trial in item.get("trials") or [] if trial is not None]
                trial_label = (
                    "第 " + "、".join(map(str, sorted(trials))) + " 次试验，"
                    if trials
                    else ""
                )
                parts.append(
                    f"{trial_label}{item.get('stage')}/{item.get('check')}: "
                    f"{item.get('message')}"
                )
            review_lines.append(f"- `{case_id}` ({scenario}): " + "; ".join(parts))

    lines += ["", "## Failed cases", ""]
    lines.extend(failure_lines or ["- None"])
    trial_rows = []
    for record in results:
        case_id = (record.get("case") or {}).get("case_id", "?")
        for item in record.get("trial_failures") or []:
            safe_message = str(item.get("message", "")).replace("|", "\\|")
            trial_rows.append(
                f"| `{case_id}` | 第 {item.get('trial', '?')} 次 | {item.get('stage', '')} | "
                f"{item.get('check', '')} | {safe_message} |"
            )
    if trial_rows:
        lines += [
            "",
            "## Trial failures",
            "",
            "| Case | Trial | Stage | Check | Reason |",
            "| --- | ---: | --- | --- | --- |",
            *trial_rows,
        ]
    lines += ["", "## Soft / review candidates", ""]
    lines.extend(review_lines or ["- None"])
    lines += ["", "## Suspected modules", ""]
    lines.extend([f"- `{name}`: {count}" for name, count in modules.most_common()] or ["- None"])
    lines.append("")
    return redact_text("\n".join(lines))


def _format_compare_tools(tools: Any) -> str:
    if not isinstance(tools, list) or not tools:
        return "无工具调用"
    parts = []
    for call in tools:
        if not isinstance(call, Mapping):
            continue
        name = str(call.get("name") or "tool")
        suffix = "" if call.get("ok", True) else "（失败）"
        # Tool arguments can contain user data or secrets; reports show tool
        # names and status only (the raw values remain in results.json).
        parts.append(f"{name}{suffix}")
    return " → ".join(parts) or "无工具调用"


def render_compare(comparison: Mapping[str, Any]) -> str:
    lines = [
        f"# Comparison: {comparison.get('baseline_run_id')} → {comparison.get('candidate_run_id')}",
        "",
        f"- Verdict: **{comparison.get('verdict')}**",
        f"- Hard-pass regressions: {len(comparison.get('regressions') or [])}",
        f"- Improvements: {len(comparison.get('improvements') or [])}",
        f"- Added / removed cases: {len(comparison.get('added') or [])} / {len(comparison.get('removed') or [])}",
        "",
        "## 数据集校验",
        "",
    ]
    dataset = comparison.get("dataset") or {}
    match = dataset.get("match")
    match_label = "一致" if match is True else ("不一致" if match is False else "未知")
    lines += [
        f"- 状态：**{match_label}**",
        f"- Baseline digest: `{dataset.get('baseline_digest') or 'unknown'}`",
        f"- Candidate digest: `{dataset.get('candidate_digest') or 'unknown'}`",
    ]
    for warning in dataset.get("warnings") or []:
        lines.append(f"- ⚠ {warning}")
    integrity = comparison.get("integrity") or {}
    if integrity:
        lines += ["", "## 完整性校验", ""]
        integrity_warnings = integrity.get("warnings") or []
        if integrity_warnings:
            for warning in integrity_warnings:
                lines.append(f"- ⚠ {warning}")
        else:
            lines.append("- 明细与摘要一致")
    statistics = comparison.get("statistics") or {}
    if statistics:
        ci = statistics.get("ci95") or [0.0, 0.0]
        significance = "显著" if statistics.get("significant") else "不显著"
        lines += [
            "",
            "## 配对统计",
            "",
            f"- 共同用例：{statistics.get('paired_cases', 0)}"
            f"（改善 {statistics.get('improvements', 0)} / 退化 {statistics.get('regressions', 0)}）",
            f"- 通过率差值：{float(statistics.get('delta', 0.0)) * 100:+.1f}%，"
            f"95% CI [{float(ci[0]) * 100:+.1f}%, {float(ci[1]) * 100:+.1f}%]，"
            f"McNemar p={float(statistics.get('p_value', 1.0)):.4f}（{significance}）",
        ]
    reliability = comparison.get("reliability") or {}
    if reliability:
        def _rate(value: Any) -> str:
            return "n/a" if value is None else f"{float(value) * 100:.1f}%"

        lines += ["", "## 稳定性对比", ""]
        lines.append(
            f"- 最大 trial 次数：{reliability.get('max_trials_before', 1)} → "
            f"{reliability.get('max_trials_after', 1)}"
        )
        agreement = (
            f"- trial 结果一致率：{_rate(reliability.get('trial_agreement_before'))} → "
            f"{_rate(reliability.get('trial_agreement_after'))}"
        )
        if reliability.get("trial_agreement_delta") is not None:
            agreement += f"（{float(reliability['trial_agreement_delta']) * 100:+.1f}%）"
        lines.append(agreement)
        for row in reliability.get("pass_at_k") or []:
            lines.append(
                f"- k={row.get('k')}：至少一次通过 "
                f"{_rate(row.get('baseline_pass_at_k'))} → {_rate(row.get('candidate_pass_at_k'))}；"
                f"全部通过 {_rate(row.get('baseline_pass_all_at_k'))} → "
                f"{_rate(row.get('candidate_pass_all_at_k'))}"
            )
        before_flaky = reliability.get("flaky_cases_before") or []
        after_flaky = reliability.get("flaky_cases_after") or []
        lines.append(f"- flaky 用例：基线 {len(before_flaky)} 个，候选 {len(after_flaky)} 个")
        if reliability.get("new_flaky_cases"):
            lines.append(
                "- 新增不稳定用例：" + ", ".join(map(str, reliability["new_flaky_cases"]))
            )
        if reliability.get("fixed_flaky_cases"):
            lines.append(
                "- 已稳定用例：" + ", ".join(map(str, reliability["fixed_flaky_cases"]))
            )
    lines += [
        "",
        "## Metric deltas",
        "",
        "| Metric | Delta |",
        "| --- | ---: |",
    ]
    for metric, delta in (comparison.get("metric_deltas") or {}).items():
        if delta is None:
            lines.append(f"| {metric} | n/a |")
        else:
            lines.append(f"| {metric} | {delta:+.4f} |")
    availability = comparison.get("metric_availability") or {}
    unavailable = [
        (metric, info.get("reason") or "unavailable")
        for metric, info in availability.items()
        if isinstance(info, Mapping) and not info.get("comparable", True)
    ]
    if unavailable:
        lines += ["", "### 不可比指标", ""]
        for metric, reason in unavailable:
            lines.append(f"- `{metric}`: {reason}")
    lines += ["", "## Dimension pass-rate deltas", ""]
    dims = comparison.get("dimension_deltas") or {}
    if dims:
        lines += ["| Dimension | Delta |", "| --- | ---: |"]
        for dim, delta in dims.items():
            lines.append(f"| {dim} | {delta:+.4f} |")
    else:
        lines.append("- None")
    for label, key in (("Regressions", "regressions"), ("Improvements", "improvements")):
        lines += ["", f"## {label}", ""]
        items = comparison.get(key) or []
        lines.extend([f"- `{case_id}`" for case_id in items] or ["- None"])
    reasons = comparison.get("reasons") or {}
    lines += ["", "## 变化原因", ""]
    has_reason = False
    for title, key in (("变好原因", "improved"), ("变差原因", "regressed")):
        entries = reasons.get(key) or []
        if not entries:
            continue
        has_reason = True
        lines += [f"### {title}", ""]
        for entry in entries:
            detail = str(entry.get("detail") or "")
            if entry.get("type") == "case" and entry.get("new_failed_checks"):
                details = "; ".join(
                    f"{check.get('name')}: {check.get('message')}"
                    for check in entry["new_failed_checks"]
                )
                if details:
                    detail = f"{detail}（{details}）"
            lines.append(f"- {detail}")
        lines.append("")
    if not has_reason:
        lines.append("- 无变化")
    case_diffs = comparison.get("case_diffs") or []
    if case_diffs:
        lines += ["", "## 用例差异详情", ""]
        direction_label = {"regressed": "变差", "improved": "变好", "changed": "有变化"}
        for diff in case_diffs:
            case_id = diff.get("case_id", "?")
            label = direction_label.get(str(diff.get("direction")), str(diff.get("direction")))
            before_state = "通过" if diff.get("hard_pass_before") else "未通过"
            after_state = "通过" if diff.get("hard_pass_after") else "未通过"
            lines += [
                f"### `{case_id}`（{label}）",
                "",
                f"- 结果：{before_state} → {after_state}",
            ]
            if trials := diff.get("trial_summary"):
                for side, title in (("baseline", "基线"), ("candidate", "候选")):
                    summary = trials[side]
                    count = f"{summary['passed']}/{summary['total']}" if summary["total"] else "未知"
                    lines.append(f"- {title}逐轮硬检查通过：{count}")
                    for failure in summary["failures"]:
                        name = (f"{failure['stage']}/{failure['check']}"
                                if "check" in failure else "缺少检查明细")
                        if failure.get("hint"):
                            name += " · " + failure["hint"]
                        lines.append(f"  - 第 {failure['trial']} 次试验 · {failure['level']} · {name}")
                lines += ["", "**轨迹对比（仅首轮，不推断其他轮次的原因）**", ""]
            divergence = diff.get("first_divergence")
            if isinstance(divergence, Mapping) and divergence:
                lines.append(f"- 首个可见差异：{_format_first_divergence(divergence)}")
            if diff.get("fixed_checks"):
                lines.append("- 修复检查：" + ", ".join(map(str, diff["fixed_checks"])))
            if diff.get("new_failed_checks"):
                lines.append("- 新增失败检查：" + ", ".join(map(str, diff["new_failed_checks"])))
            if diff.get("output_changed"):
                diff_lines = diff.get("output_diff") or []
                if not diff_lines:
                    diff_lines = [
                        f"- {diff.get('baseline_output', '')}",
                        f"+ {diff.get('candidate_output', '')}",
                    ]
                lines += ["", "输出差异：", "", "```diff", *map(str, diff_lines), "```"]
            else:
                lines.append("- 输出：未变化")
            if diff.get("tools_changed"):
                lines.append(
                    "- 基线工具：" + _format_compare_tools(diff.get("baseline_tools"))
                )
                lines.append(
                    "- 候选工具：" + _format_compare_tools(diff.get("candidate_tools"))
                )
            else:
                lines.append("- 工具调用：未变化")
            lines.append("")
    lines.append("")
    return redact_text("\n".join(lines))


def _format_trial_failure(item: Mapping[str, Any]) -> str:
    trial = item.get("trial", "?")
    stage = item.get("stage", "")
    check = str(item.get("check") or "")
    message = str(item.get("message") or "").strip()
    if stage == "state" and check.startswith("final_state:"):
        key = check.split(":", 1)[1]
        detail = f"{check}: {message}" if message else check
        return f"第 {trial} 次试验，最终状态 {key} 不符合预期（{detail}）"
    prefix = f"第 {trial} 次试验，{stage}/{check}" if stage else f"第 {trial} 次试验，{check}"
    return f"{prefix}: {message}" if message else prefix


def _format_first_divergence(divergence: Mapping[str, Any]) -> str:
    category = str(divergence.get("category") or "unknown")
    step = divergence.get("step")
    prefix = f"第 {step} 步 · " if isinstance(step, int) else ""
    baseline = str(divergence.get("baseline") or "")
    candidate = str(divergence.get("candidate") or "")
    line = f"{prefix}{category} · {baseline} → {candidate}"
    if divergence.get("changed_paths") and category not in {"tool_args", "final_state"}:
        line += " · 路径: " + ", ".join(map(str, divergence["changed_paths"]))
    trial = divergence.get("trial")
    if divergence.get("evidence_scope") == "first_trial_only":
        line += f"（证据来自第 {trial if trial is not None else 1} 次试验轨迹；仅保存首轮轨迹）"
    reason = str(divergence.get("reason") or "").strip()
    if reason and category == "insufficient_evidence":
        line += f"（{reason}）"
    return line

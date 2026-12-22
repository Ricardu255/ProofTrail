"""JSON (source of truth) and Markdown report rendering."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from html import escape
from pathlib import Path
from typing import Any


def build_review_queue(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Rows for human review: hard failures and cases with soft/candidate warnings."""
    run = document.get("run") or {}
    rows: list[dict[str, Any]] = []
    for record in document.get("results") or []:
        failed_checks = [check for check in record.get("checks", []) if not check.get("passed")]
        hard_failure = not record.get("hard_pass")
        if not failed_checks and not hard_failure:
            continue
        case = record.get("case") or {}
        rows.append(
            {
                "run_id": run.get("run_id"),
                "case_id": case.get("case_id"),
                "scenario": case.get("scenario"),
                "auto_result": "hard_failure" if hard_failure else "review_candidate",
                "failed_checks": failed_checks,
                "llm_review": record.get("llm_review") or {},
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
    return {
        "results": results_path,
        "report": report_path,
        "html": html_path,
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
        f"| Estimated cost | total {cost.get('total', 0)} {cost.get('currency', '')}, avg/case {cost.get('avg', 0)} |",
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
            f"| pass@{row['k']} / pass^{row['k']} | "
            f"{_pct(float(row['pass_at_k']))} / {_pct(float(row['pass_all_at_k']))} "
            f"({row['cases']} cases) |"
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
            "| Check | Result | Actual | Expected |",
            "| --- | --- | ---: | ---: |",
        ]
        for check in policy_gate.get("checks") or []:
            result_label = "PASS" if check.get("passed") else "FAIL"
            lines.append(
                f"| {check.get('name')} | {result_label} | {check.get('actual')} | {check.get('expected')} |"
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

    modules: Counter[str] = Counter()
    failure_lines: list[str] = []
    review_lines: list[str] = []
    for record in results:
        case_id = (record.get("case") or {}).get("case_id", "?")
        scenario = (record.get("case") or {}).get("scenario", "default")
        failed_checks = [c for c in record.get("checks", []) if not c.get("passed")]
        for check in failed_checks:
            modules.update(check.get("suspected_modules") or [])
        if not record.get("hard_pass"):
            details = "; ".join(
                f"{c.get('layer')}/{c.get('name')}: {c.get('message') or c.get('actual')}"
                for c in failed_checks
            )
            failure_lines.append(
                f"- `{case_id}` ({scenario}): {details or record.get('error') or 'failed'}"
            )
        soft_failed = [
            c
            for c in failed_checks
            if c.get("level") in {"soft", "candidate"}
        ]
        if soft_failed:
            details = "; ".join(
                f"{c.get('layer')}/{c.get('name')}: {c.get('message') or c.get('actual')}"
                for c in soft_failed
            )
            review_lines.append(f"- `{case_id}` ({scenario}): {details}")

    lines += ["", "## Failed cases", ""]
    lines.extend(failure_lines or ["- None"])
    lines += ["", "## Soft / review candidates", ""]
    lines.extend(review_lines or ["- None"])
    lines += ["", "## Suspected modules", ""]
    lines.extend([f"- `{name}`: {count}" for name, count in modules.most_common()] or ["- None"])
    lines.append("")
    return "\n".join(lines)


_HTML_CSS = """
body{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;margin:2rem auto;
max-width:1100px;padding:0 1rem;color:#1f2328;background:#fff;line-height:1.5}
h1{font-size:1.6rem;margin-bottom:.3rem}h2{font-size:1.15rem;margin-top:2rem;
border-bottom:1px solid #e5e7eb;padding-bottom:.25rem}
table{border-collapse:collapse;width:100%;margin:.75rem 0;font-size:.92rem}
th,td{border:1px solid #d0d7de;padding:.4rem .6rem;text-align:left}
th{background:#f6f8fa}td.num{text-align:right;font-variant-numeric:tabular-nums}
.badge{display:inline-block;padding:.1rem .55rem;border-radius:999px;font-weight:600;font-size:.85rem}
.pass{background:#dafbe1;color:#116329}.fail{background:#ffebe9;color:#a40e26}
.muted{color:#57606a}.meta{list-style:none;padding:0;display:flex;flex-wrap:wrap;gap:.35rem 1.5rem}
code{background:#f6f8fa;padding:.05rem .3rem;border-radius:4px}
"""


def _esc(value: Any) -> str:
    return escape(str(value))


def _html_table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    head = "".join(f"<th>{_esc(cell)}</th>" for cell in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{_esc(cell)}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _status_badge(status: str) -> str:
    css = "pass" if status == "passed" else "fail"
    return f'<span class="badge {css}">{_esc(status)}</span>'


def render_html(document: Mapping[str, Any]) -> str:
    """Render a self-contained HTML report from the same structured document."""
    run = document.get("run") or {}
    summary = document.get("summary") or {}
    results = document.get("results") or []
    title = f"ProofTrail Report — {run.get('run_id', 'unknown')}"
    parts: list[str] = [
        "<!doctype html>",
        '<html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{_esc(title)}</title><style>{_HTML_CSS}</style></head><body>",
        f"<h1>{_esc(title)}</h1>",
        f"<p>Status {_status_badge(str(run.get('status', 'unknown')))}</p>",
        "<ul class='meta'>",
    ]
    for label, value in [
        ("Adapter", run.get("adapter", "unknown")),
        ("Suite", run.get("suite", "unknown")),
        ("Source", run.get("source", "unknown")),
        ("Cases", summary.get("cases", 0)),
        ("Hard failures", run.get("hard_failures", 0)),
        ("Soft warnings", run.get("soft_warnings", 0)),
        ("Framework", run.get("framework_version", "unknown")),
    ]:
        parts.append(f"<li><strong>{_esc(label)}:</strong> {_esc(value)}</li>")
    parts.append("</ul>")

    latency = summary.get("latency") or {}
    agent_latency = latency.get("agent") or {}
    wall_latency = latency.get("wall") or {}
    tokens = summary.get("tokens") or {}
    cost = summary.get("cost") or {}
    tools = summary.get("tools") or {}
    sequence = tools.get("sequence_match") or {}
    headline_rows: list[tuple[str, str]] = [
        (
            "Task success rate",
            f"{_pct(float(summary.get('task_success_rate', 0.0)))} "
            f"({summary.get('hard_passes', 0)}/{summary.get('cases', 0)}) "
            f"95% CI {_ci(summary.get('task_success_ci95'))}",
        ),
        ("Soft / review warnings", str(summary.get("soft_warning_total", 0))),
        (
            "Latency (agent events)",
            f"mean {agent_latency.get('mean_ms', 0)}ms, P50 {agent_latency.get('p50_ms', 0)}ms, "
            f"P95 {agent_latency.get('p95_ms', 0)}ms",
        ),
        (
            "Latency (wall clock)",
            f"P50 {wall_latency.get('p50_ms', 0)}ms, P95 {wall_latency.get('p95_ms', 0)}ms",
        ),
        (
            "Tokens",
            f"input {tokens.get('input', 0)}, output {tokens.get('output', 0)}, "
            f"avg/case {tokens.get('avg_total', 0)}",
        ),
        (
            "Estimated cost",
            f"total {cost.get('total', 0)} {cost.get('currency', '')}, avg/case {cost.get('avg', 0)}",
        ),
        (
            "Tool usage",
            f"calls {tools.get('total_calls', 0)}, error rate "
            f"{_pct(float(tools.get('error_rate', 0.0)))}",
        ),
        (
            "Tool sequence exact match",
            f"{_pct(float(sequence.get('rate', 0.0)))} ({sequence.get('matched', 0)}/"
            f"{sequence.get('total', 0)})" if sequence.get("total") else "n/a",
        ),
    ]
    for row in summary.get("pass_at_k") or []:
        headline_rows.append(
            (
                f"pass@{row['k']} / pass^{row['k']}",
                f"{_pct(float(row['pass_at_k']))} / {_pct(float(row['pass_all_at_k']))} "
                f"({row['cases']} cases)",
            )
        )
    parts.append("<h2>Headline metrics</h2>")
    parts.append(_html_table(["Metric", "Value"], headline_rows))

    policy_gate = document.get("policy_gate") or {}
    if policy_gate:
        parts.append("<h2>Policy gate</h2>")
        parts.append(
            f"<p>Status {_status_badge(str(policy_gate.get('status', 'unknown')))} "
            f"({policy_gate.get('passed', 0)}/{policy_gate.get('total', 0)})</p>"
        )
        parts.append(
            _html_table(
                ["Check", "Result", "Actual", "Expected"],
                [
                    [
                        check.get("name"),
                        "PASS" if check.get("passed") else "FAIL",
                        check.get("actual"),
                        check.get("expected"),
                    ]
                    for check in policy_gate.get("checks") or []
                ],
            )
        )

    dimensions = (summary.get("checks") or {}).get("by_dimension") or {}
    if dimensions:
        parts.append("<h2>Dimension breakdown</h2>")
        parts.append(
            _html_table(
                ["Dimension", "Checks", "Pass rate", "Avg score", "95% CI"],
                [
                    [
                        name,
                        stats["total"],
                        _pct(float(stats["pass_rate"])),
                        f"{stats['avg_score']:.3f}",
                        _ci(stats.get("ci95")),
                    ]
                    for name, stats in dimensions.items()
                ],
            )
        )

    scenarios = summary.get("scenarios") or {}
    if scenarios:
        parts.append("<h2>Scenario statistics</h2>")
        parts.append(
            _html_table(
                ["Scenario", "Cases", "Pass rate", "95% CI", "P95 latency", "Avg tokens"],
                [
                    [
                        name,
                        stats["cases"],
                        _pct(float(stats["pass_rate"])),
                        _ci(stats.get("ci95")),
                        f"{stats['p95_latency_ms']}ms",
                        stats["avg_tokens"],
                    ]
                    for name, stats in scenarios.items()
                ],
            )
        )

    semantic = summary.get("semantic_advisory") or {}
    if semantic:
        parts.append("<h2>Semantic advisory (non-authoritative)</h2>")
        parts.append(
            _html_table(
                ["Criterion", "Judged", "Pass rate", "Avg score"],
                [
                    [
                        name,
                        stats["judged"],
                        _pct(float(stats["pass_rate"])),
                        f"{stats['avg_score']:.3f}",
                    ]
                    for name, stats in semantic.items()
                ],
            )
        )

    failures = []
    reviews = []
    modules: Counter[str] = Counter()
    for record in results:
        case = record.get("case") or {}
        failed = [check for check in record.get("checks", []) if not check.get("passed")]
        for check in failed:
            modules.update(check.get("suspected_modules") or [])
        details = "; ".join(
            f"{check.get('layer')}/{check.get('name')}: {check.get('message')}"
            for check in failed
        )
        if not record.get("hard_pass"):
            failures.append([case.get("case_id"), case.get("scenario"), record.get("error") or details])
        soft = [check for check in failed if check.get("level") in {"soft", "candidate"}]
        if soft:
            reviews.append(
                [
                    case.get("case_id"),
                    case.get("scenario"),
                    "; ".join(
                        f"{check.get('layer')}/{check.get('name')}: {check.get('message')}"
                        for check in soft
                    ),
                ]
            )
    parts.append("<h2>Failed cases</h2>")
    if failures:
        parts.append(_html_table(["Case", "Scenario", "Details"], failures))
    else:
        parts.append("<p class='muted'>None</p>")
    parts.append("<h2>Soft / review candidates</h2>")
    if reviews:
        parts.append(_html_table(["Case", "Scenario", "Details"], reviews))
    else:
        parts.append("<p class='muted'>None</p>")
    parts.append("<h2>Suspected modules</h2>")
    if modules:
        parts.append(
            _html_table(["Module", "Count"], [[name, count] for name, count in modules.most_common()])
        )
    else:
        parts.append("<p class='muted'>None</p>")
    parts.append("</body></html>")
    return "\n".join(parts)


def render_compare(comparison: Mapping[str, Any]) -> str:
    lines = [
        f"# Comparison: {comparison.get('baseline_run_id')} → {comparison.get('candidate_run_id')}",
        "",
        f"- Verdict: **{comparison.get('verdict')}**",
        f"- Hard-pass regressions: {len(comparison.get('regressions') or [])}",
        f"- Improvements: {len(comparison.get('improvements') or [])}",
        f"- Added / removed cases: {len(comparison.get('added') or [])} / {len(comparison.get('removed') or [])}",
        "",
        "## Metric deltas",
        "",
        "| Metric | Delta |",
        "| --- | ---: |",
    ]
    for metric, delta in (comparison.get("metric_deltas") or {}).items():
        lines.append(f"| {metric} | {delta:+.4f} |")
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
    lines.append("")
    return "\n".join(lines)

"""Policy gates: thresholds, per-scenario requirements and baseline regression limits."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from .metrics import compare_documents

_TOP_LEVEL_KEYS = {
    "min_cases",
    "min_task_success_rate",
    "max_soft_warnings",
    "max_p95_latency_ms",
    "max_avg_cost",
    "max_tool_error_rate",
    "scenarios",
    "regression",
}
_SCENARIO_KEYS = {"min_cases", "min_pass_rate"}
_REGRESSION_KEYS = {"max_success_drop", "allow_case_regressions"}


def evaluate_policy(
    document: Mapping[str, Any],
    policy: Mapping[str, Any],
    baseline: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate a run document against a policy and return pass/fail checks.

    Only metrics explicitly requested by the policy are checked. A required
    metric without evidence (missing summary field, zero samples, unconfigured
    pricing or incomplete coverage) fails the check instead of being treated as
    zero. Measured zero values still pass.
    """
    if not isinstance(document, Mapping):
        raise ValueError("document must be a JSON object")
    if not isinstance(policy, Mapping):
        raise ValueError("policy must be a JSON object")
    unknown = set(policy) - _TOP_LEVEL_KEYS
    if unknown:
        raise ValueError(f"unknown policy key(s): {', '.join(sorted(map(str, unknown)))}")

    summary_raw = document.get("summary")
    if summary_raw is None:
        summary: Mapping[str, Any] = {}
    elif not isinstance(summary_raw, Mapping):
        raise ValueError("summary must be a JSON object")
    else:
        summary = summary_raw
    checks: list[dict[str, Any]] = []

    def add(
        name: str,
        passed: bool,
        actual: Any,
        expected: str,
        message: str = "",
        reason: str = "",
    ) -> None:
        checks.append(
            {
                "name": name,
                "passed": bool(passed),
                "actual": actual,
                "expected": expected,
                "message": message
                or ("passed" if passed else f"actual={actual!r} expected {expected}"),
                "reason": reason or ("ok" if passed else "threshold"),
            }
        )

    def add_missing(name: str, expected: str, reason: str, message: str) -> None:
        add(name, False, None, expected, message=message, reason=reason)

    if "min_cases" in policy:
        minimum = _non_negative_int(policy["min_cases"], "min_cases")
        if "cases" not in summary or summary["cases"] is None:
            add_missing(
                "min_cases",
                f">= {minimum}",
                "missing_evidence",
                "missing evidence: summary.cases is unavailable",
            )
        else:
            actual_cases = _metric_int(summary["cases"], "summary.cases")
            add("min_cases", actual_cases >= minimum, actual_cases, f">= {minimum}")

    if "min_task_success_rate" in policy:
        threshold = _ratio(policy["min_task_success_rate"], "min_task_success_rate")
        if "task_success_rate" not in summary or summary["task_success_rate"] is None:
            add_missing(
                "min_task_success_rate",
                f">= {threshold}",
                "missing_evidence",
                "missing evidence: summary.task_success_rate is unavailable",
            )
        else:
            rate = _metric_ratio(
                summary["task_success_rate"], "summary.task_success_rate"
            )
            add("min_task_success_rate", rate >= threshold, rate, f">= {threshold}")

    if "max_soft_warnings" in policy:
        maximum = _non_negative_int(policy["max_soft_warnings"], "max_soft_warnings")
        if "soft_warning_total" not in summary or summary["soft_warning_total"] is None:
            add_missing(
                "max_soft_warnings",
                f"<= {maximum}",
                "missing_evidence",
                "missing evidence: summary.soft_warning_total is unavailable",
            )
        else:
            warnings = _metric_int(
                summary["soft_warning_total"], "summary.soft_warning_total"
            )
            add("max_soft_warnings", warnings <= maximum, warnings, f"<= {maximum}")

    if "max_p95_latency_ms" in policy:
        maximum_ms = _number(policy["max_p95_latency_ms"], "max_p95_latency_ms")
        latency, reason, message = _latency_evidence(summary)
        if latency is None:
            add_missing("max_p95_latency_ms", f"<= {maximum_ms}", reason, message)
        else:
            add("max_p95_latency_ms", latency <= maximum_ms, latency, f"<= {maximum_ms}")

    if "max_avg_cost" in policy:
        maximum_cost = _number(policy["max_avg_cost"], "max_avg_cost")
        avg_cost, reason, message = _cost_evidence(summary)
        if avg_cost is None:
            add_missing("max_avg_cost", f"<= {maximum_cost}", reason, message)
        else:
            add(
                "max_avg_cost",
                avg_cost <= maximum_cost,
                avg_cost,
                f"<= {maximum_cost}",
                message=message,
            )

    if "max_tool_error_rate" in policy:
        maximum_rate = _ratio(policy["max_tool_error_rate"], "max_tool_error_rate")
        error_rate, reason, message = _tool_error_evidence(summary)
        if error_rate is None:
            add_missing("max_tool_error_rate", f"<= {maximum_rate}", reason, message)
        else:
            add("max_tool_error_rate", error_rate <= maximum_rate, error_rate, f"<= {maximum_rate}")

    if "scenarios" in policy:
        scenarios = policy["scenarios"]
        if not isinstance(scenarios, Mapping):
            raise ValueError("policy.scenarios must be an object")
        scenario_stats = summary.get("scenarios") or {}
        for scenario, rules in scenarios.items():
            if not isinstance(rules, Mapping):
                raise ValueError(f"policy.scenarios.{scenario} must be an object")
            unknown_rules = set(rules) - _SCENARIO_KEYS
            if unknown_rules:
                raise ValueError(
                    f"unknown policy key(s) in scenarios.{scenario}: "
                    + ", ".join(sorted(map(str, unknown_rules)))
                )
            stats = scenario_stats.get(scenario) or {"cases": 0, "pass_rate": 0.0}
            if "min_cases" in rules:
                minimum = _non_negative_int(rules["min_cases"], f"scenarios.{scenario}.min_cases")
                actual_cases = int(stats.get("cases", 0))
                add(
                    f"scenario:{scenario}:min_cases",
                    actual_cases >= minimum,
                    actual_cases,
                    f">= {minimum}",
                )
            if "min_pass_rate" in rules:
                threshold = _ratio(rules["min_pass_rate"], f"scenarios.{scenario}.min_pass_rate")
                rate = float(stats.get("pass_rate", 0.0))
                add(
                    f"scenario:{scenario}:min_pass_rate",
                    rate >= threshold,
                    rate,
                    f">= {threshold}",
                )

    if "regression" in policy:
        if baseline is None:
            raise ValueError("policy.regression requires a baseline document")
        rules = policy["regression"]
        if not isinstance(rules, Mapping):
            raise ValueError("policy.regression must be an object")
        unknown_rules = set(rules) - _REGRESSION_KEYS
        if unknown_rules:
            raise ValueError(
                "unknown policy key(s) in regression: " + ", ".join(sorted(map(str, unknown_rules)))
            )
        max_drop = _ratio(rules.get("max_success_drop", 0.0), "regression.max_success_drop")
        allow_regressions = _non_negative_int(
            rules.get("allow_case_regressions", 0), "regression.allow_case_regressions"
        )
        comparison = compare_documents(baseline, document)
        delta = float(comparison["metric_deltas"]["task_success_rate"])
        drop = round(-delta, 4)
        add(
            "regression:task_success_drop",
            delta >= -max_drop,
            drop,
            f"<= {max_drop}",
        )
        regressions = comparison.get("regressions") or []
        add(
            "regression:case_regressions",
            len(regressions) <= allow_regressions,
            regressions,
            f"<= {allow_regressions} case(s)",
        )

    passed = sum(1 for check in checks if check["passed"])
    return {
        "status": "passed" if passed == len(checks) else "failed",
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }


def _latency_evidence(summary: Mapping[str, Any]) -> tuple[float | None, str, str]:
    latency = summary.get("latency")
    if not isinstance(latency, Mapping):
        return None, "missing_evidence", "missing evidence: summary.latency is unavailable"
    agent = latency.get("agent")
    if not isinstance(agent, Mapping):
        return None, "missing_evidence", "missing evidence: summary.latency.agent is unavailable"
    if "p95_ms" not in agent or agent["p95_ms"] is None:
        return (
            None,
            "missing_evidence",
            "missing evidence: summary.latency.agent.p95_ms is unavailable",
        )
    p95 = _metric_non_negative_number(agent["p95_ms"], "summary.latency.agent.p95_ms")
    if "samples" in agent and agent["samples"] is not None:
        samples = _metric_int(agent["samples"], "summary.latency.agent.samples")
        if samples <= 0:
            return None, "missing_evidence", "missing evidence: latency has 0 observed samples"
        covered = agent.get("covered_cases")
        total_cases = agent.get("total_cases")
        if covered is not None:
            covered = _metric_int(covered, "summary.latency.agent.covered_cases")
        if total_cases is not None:
            total_cases = _metric_int(total_cases, "summary.latency.agent.total_cases")
        if total_cases is not None:
            if total_cases <= 0:
                return None, "missing_evidence", "missing evidence: run has no cases"
            if covered is not None and covered != total_cases:
                return (
                    None,
                    "incomplete_samples",
                    f"latency evidence is incomplete: covered_cases={covered}/{total_cases}",
                )
        return p95, "ok", ""
    # Older reports have no per-case coverage, but events_total can still prove
    # that latency events were observed (including a measured zero).
    if "events_total" in summary and summary["events_total"] is not None:
        events_total = _metric_int(summary["events_total"], "summary.events_total")
        if events_total <= 0:
            return (
                None,
                "missing_evidence",
                "missing evidence: latency has 0 observed events (events_total=0)",
            )
        return p95, "ok", ""
    return (
        None,
        "missing_evidence",
        "missing evidence: latency sample coverage is not recorded in this report",
    )


def _cost_evidence(summary: Mapping[str, Any]) -> tuple[float | None, str, str]:
    cost = summary.get("cost")
    if not isinstance(cost, Mapping):
        return None, "missing_evidence", "missing evidence: summary.cost is unavailable"
    if "avg" not in cost or cost["avg"] is None:
        return None, "missing_evidence", "missing evidence: summary.cost.avg is unavailable"
    avg_cost = _metric_non_negative_number(cost["avg"], "summary.cost.avg")

    if "pricing_configured" in cost and cost["pricing_configured"] is not None:
        pricing_configured = cost["pricing_configured"]
        if not isinstance(pricing_configured, bool):
            raise ValueError("summary.cost.pricing_configured must be a boolean")
    elif "pricing_source" in cost and cost["pricing_source"] is not None:
        source = cost["pricing_source"]
        if not isinstance(source, str):
            raise ValueError("summary.cost.pricing_source must be a string")
        pricing_configured = source == "configured"
    else:
        return (
            None,
            "missing_pricing",
            "missing pricing evidence: report does not record whether unit prices were configured",
        )
    if not pricing_configured:
        return (
            None,
            "missing_pricing",
            "cost is not a configured estimate: pricing_source=unconfigured",
        )

    tokens = summary.get("tokens")
    tokens_map = tokens if isinstance(tokens, Mapping) else {}
    usage_known: bool | None = None
    if "usage_known" in cost and cost["usage_known"] is not None:
        flag = cost["usage_known"]
        if not isinstance(flag, bool):
            raise ValueError("summary.cost.usage_known must be a boolean")
        usage_known = flag
    elif "usage_known" in tokens_map and tokens_map["usage_known"] is not None:
        flag = tokens_map["usage_known"]
        if not isinstance(flag, bool):
            raise ValueError("summary.tokens.usage_known must be a boolean")
        usage_known = flag
    if usage_known is None:
        return (
            None,
            "missing_evidence",
            "missing usage evidence: report does not record token usage coverage",
        )
    cost_covered = cost.get("usage_cases")
    tokens_covered = tokens_map.get("covered_cases")
    total_cases = tokens_map.get("total_cases")
    if cost_covered is not None:
        cost_covered = _metric_int(cost_covered, "summary.cost.usage_cases")
    if tokens_covered is not None:
        tokens_covered = _metric_int(tokens_covered, "summary.tokens.covered_cases")
    if total_cases is not None:
        total_cases = _metric_int(total_cases, "summary.tokens.total_cases")
    covered = cost_covered if cost_covered is not None else tokens_covered
    if not usage_known:
        detail = (
            f" (covered_cases={covered}/{total_cases})"
            if covered is not None and total_cases is not None
            else ""
        )
        return (
            None,
            "incomplete_samples",
            "token usage evidence is incomplete" + detail,
        )
    if total_cases is not None and total_cases > 0:
        for value in (cost_covered, tokens_covered):
            if value is not None and value != total_cases:
                return (
                    None,
                    "incomplete_samples",
                    f"token usage evidence is incomplete: covered_cases={value}/{total_cases}",
                )
    return avg_cost, "ok", "cost estimated from configured pricing"


def _tool_error_evidence(summary: Mapping[str, Any]) -> tuple[float | None, str, str]:
    tools = summary.get("tools")
    if not isinstance(tools, Mapping):
        return None, "missing_evidence", "missing evidence: summary.tools is unavailable"
    if "total_calls" not in tools or tools["total_calls"] is None:
        return (
            None,
            "missing_evidence",
            "missing evidence: summary.tools.total_calls is unavailable",
        )
    total_calls = _metric_int(tools["total_calls"], "summary.tools.total_calls")
    if total_calls == 0:
        return (
            None,
            "no_samples",
            "no tool calls recorded (total_calls=0); tool error rate has no samples",
        )
    if "error_rate" not in tools or tools["error_rate"] is None:
        return (
            None,
            "missing_evidence",
            "missing evidence: summary.tools.error_rate is unavailable",
        )
    error_rate = _metric_ratio(tools["error_rate"], "summary.tools.error_rate")
    return error_rate, "ok", ""


def render_policy(result: Mapping[str, Any]) -> str:
    lines = [
        f"# Policy Gate — {result.get('status', 'unknown')}",
        "",
        "| Check | Result | Actual | Expected | Reason |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for check in result.get("checks") or []:
        status = "PASS" if check["passed"] else "FAIL"
        message = str(check.get("message") or "").replace("|", "\\|")
        lines.append(
            f"| {check['name']} | {status} | {check['actual']} | {check['expected']} | {message} |"
        )
    lines.append("")
    lines.append(f"Passed {result.get('passed', 0)}/{result.get('total', 0)} policy checks.")
    lines.append("")
    return "\n".join(lines)


def _non_negative_int(value: Any, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ValueError(f"{name} must be a non-negative number")
    if not math.isfinite(float(value)):
        raise ValueError(f"{name} must be a finite non-negative number")
    return float(value)


def _ratio(value: Any, name: str) -> float:
    number = _number(value, name)
    if number > 1:
        raise ValueError(f"{name} must be between 0 and 1")
    return number


def _metric_int(value: Any, path: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{path} must be a non-negative integer")
    return value


def _metric_non_negative_number(value: Any, path: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{path} must be a non-negative number")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{path} must be a non-negative finite number")
    return number


def _metric_ratio(value: Any, path: str) -> float:
    number = _metric_non_negative_number(value, path)
    if number > 1:
        raise ValueError(f"{path} must be between 0 and 1")
    return number

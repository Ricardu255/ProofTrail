"""Policy gates: thresholds, per-scenario requirements and baseline regression limits."""

from __future__ import annotations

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
    """Evaluate a run document against a policy and return pass/fail checks."""
    if not isinstance(policy, Mapping):
        raise ValueError("policy must be a JSON object")
    unknown = set(policy) - _TOP_LEVEL_KEYS
    if unknown:
        raise ValueError(f"unknown policy key(s): {', '.join(sorted(map(str, unknown)))}")

    summary = document.get("summary") or {}
    checks: list[dict[str, Any]] = []

    def add(name: str, passed: bool, actual: Any, expected: str, message: str = "") -> None:
        checks.append(
            {
                "name": name,
                "passed": bool(passed),
                "actual": actual,
                "expected": expected,
                "message": message or ("passed" if passed else f"actual={actual!r} expected {expected}"),
            }
        )

    if "min_cases" in policy:
        minimum = _non_negative_int(policy["min_cases"], "min_cases")
        actual_cases = int(summary.get("cases", 0))
        add("min_cases", actual_cases >= minimum, actual_cases, f">= {minimum}")

    if "min_task_success_rate" in policy:
        threshold = _ratio(policy["min_task_success_rate"], "min_task_success_rate")
        rate = float(summary.get("task_success_rate", 0.0))
        add("min_task_success_rate", rate >= threshold, rate, f">= {threshold}")

    if "max_soft_warnings" in policy:
        maximum = _non_negative_int(policy["max_soft_warnings"], "max_soft_warnings")
        warnings = int(summary.get("soft_warning_total", 0))
        add("max_soft_warnings", warnings <= maximum, warnings, f"<= {maximum}")

    if "max_p95_latency_ms" in policy:
        maximum_ms = _number(policy["max_p95_latency_ms"], "max_p95_latency_ms")
        latency = float(((summary.get("latency") or {}).get("agent") or {}).get("p95_ms", 0.0))
        add("max_p95_latency_ms", latency <= maximum_ms, latency, f"<= {maximum_ms}")

    if "max_avg_cost" in policy:
        maximum_cost = _number(policy["max_avg_cost"], "max_avg_cost")
        avg_cost = float((summary.get("cost") or {}).get("avg", 0.0))
        add("max_avg_cost", avg_cost <= maximum_cost, avg_cost, f"<= {maximum_cost}")

    if "max_tool_error_rate" in policy:
        maximum_rate = _ratio(policy["max_tool_error_rate"], "max_tool_error_rate")
        error_rate = float((summary.get("tools") or {}).get("error_rate", 0.0))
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


def render_policy(result: Mapping[str, Any]) -> str:
    lines = [
        f"# Policy Gate — {result.get('status', 'unknown')}",
        "",
        "| Check | Result | Actual | Expected |",
        "| --- | --- | ---: | ---: |",
    ]
    for check in result.get("checks") or []:
        status = "PASS" if check["passed"] else "FAIL"
        lines.append(
            f"| {check['name']} | {status} | {check['actual']} | {check['expected']} |"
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
    return float(value)


def _ratio(value: Any, name: str) -> float:
    number = _number(value, name)
    if number > 1:
        raise ValueError(f"{name} must be between 0 and 1")
    return number

"""Policy gates: thresholds, per-scenario requirements and baseline regression limits."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from .metrics import (
    compare_documents,
    cost_evidence,
    latency_evidence,
    metric_int,
    metric_ratio,
    regression_evidence_error,
    tool_error_evidence,
)
from .validation import collect_document_issues, validate_comparison_documents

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
            actual_cases = metric_int(summary["cases"], "summary.cases")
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
            rate = metric_ratio(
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
            warnings = metric_int(
                summary["soft_warning_total"], "summary.soft_warning_total"
            )
            add("max_soft_warnings", warnings <= maximum, warnings, f"<= {maximum}")

    if "max_p95_latency_ms" in policy:
        maximum_ms = _number(policy["max_p95_latency_ms"], "max_p95_latency_ms")
        latency, reason, message = latency_evidence(summary)
        if latency is None:
            add_missing("max_p95_latency_ms", f"<= {maximum_ms}", reason, message)
        else:
            add("max_p95_latency_ms", latency <= maximum_ms, latency, f"<= {maximum_ms}")

    if "max_avg_cost" in policy:
        maximum_cost = _number(policy["max_avg_cost"], "max_avg_cost")
        avg_cost, reason, message = cost_evidence(summary)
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
        error_rate, reason, message = tool_error_evidence(summary)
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
        drop_check = "regression:task_success_drop"
        case_check = "regression:case_regressions"
        drop_limit = f"<= {max_drop}"
        case_limit = f"<= {allow_regressions} case(s)"
        error = regression_evidence_error(baseline, document)
        if error:
            add_missing(drop_check, drop_limit, "missing_evidence", error)
            add_missing(case_check, case_limit, "missing_evidence", error)
        else:
            comparison = compare_documents(baseline, document)
            drop = -float(comparison["metric_deltas"]["task_success_rate"])
            add(drop_check, drop <= max_drop, drop, drop_limit)
            regressions = comparison["regressions"]
            add(case_check, len(regressions) <= allow_regressions, regressions, case_limit)

    passed = sum(1 for check in checks if check["passed"])
    return {
        "status": "passed" if passed == len(checks) else "failed",
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }


def validate_stage_gates(
    gates: Mapping[str, Any], suites: set[str]
) -> None:
    """Reject configuration errors in later stages before invoking the agent."""
    if not isinstance(gates, Mapping):
        raise ValueError("stage gates must be an object")
    for suite, gate in gates.items():
        if suite not in suites:
            raise ValueError(f"unknown release stage: {suite}")
        if not isinstance(gate, Mapping) or set(gate) - {"policy", "baseline"}:
            raise ValueError(f"{suite}: expected policy and optional baseline")
        policy = gate.get("policy")
        if not isinstance(policy, Mapping) or not policy:
            raise ValueError(f"{suite}: expected non-empty policy")
        if "baseline" in gate and (
            not isinstance(gate["baseline"], Mapping) or "regression" not in policy
        ):
            raise ValueError(f"{suite}: baseline requires a regression policy and run document")
        if "baseline" in gate:
            issues, _ = collect_document_issues(gate["baseline"], "baseline")
            if issues:
                raise ValueError(f"{suite}: invalid baseline ({issues[0]['code']})")
        # Reuse the gate parser with no observations. Missing evidence is evaluated
        # on the real run below, but invalid names, thresholds and types raise here.
        parsed = evaluate_policy({}, policy, gate.get("baseline"))
        if not parsed["total"]:
            raise ValueError(f"{suite}: policy has no checks")


def evaluate_stage_gate(document: Mapping[str, Any], gate: Mapping[str, Any]) -> dict[str, Any]:
    baseline = gate.get("baseline")
    if baseline is not None and validate_comparison_documents(baseline, document):
        return {
            "status": "failed", "passed": 0, "total": 1,
            "checks": [{
                "name": "require_same_dataset", "passed": False, "actual": None,
                "expected": "valid results on the same dataset",
                "reason": "incomparable_dataset",
                "message": "Baseline and candidate must be valid and cover identical cases.",
            }],
        }
    result = evaluate_policy(document, gate["policy"], baseline)
    if baseline is not None:
        result["baseline_run_id"] = baseline["run"].get("run_id")
    return result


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

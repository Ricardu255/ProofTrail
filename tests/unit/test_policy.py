from typing import Any

import pytest

from prooftrail.policy import evaluate_policy, render_policy


def _doc(**overrides: Any) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "cases": 10,
        "task_success_rate": 1.0,
        "soft_warning_total": 0,
        "latency": {
            "agent": {
                "p95_ms": 100.0,
                "samples": 10,
                "covered_cases": 10,
                "total_cases": 10,
            }
        },
        "tokens": {"usage_known": True, "covered_cases": 10, "total_cases": 10},
        "cost": {
            "avg": 0.0,
            "pricing_configured": True,
            "pricing_source": "configured",
            "input_price_configured": True,
            "output_price_configured": True,
            "usage_known": True,
            "usage_cases": 10,
        },
        "tools": {"total_calls": 5, "error_rate": 0.0},
        "scenarios": {
            "normal": {"cases": 6, "pass_rate": 1.0},
            "security": {"cases": 2, "pass_rate": 1.0},
        },
    }
    summary.update(overrides.pop("summary", {}))
    document: dict[str, Any] = {
        "run": {"run_id": overrides.pop("run_id", "run-1")},
        "summary": summary,
        "results": overrides.pop("results", []),
    }
    document.update(overrides)
    return document


def _case_result(case_id: str, passed: bool) -> dict[str, Any]:
    return {"case": {"case_id": case_id, "scenario": "normal"}, "hard_pass": passed}


def test_policy_all_checks_pass():
    policy = {
        "min_cases": 10,
        "min_task_success_rate": 1.0,
        "max_soft_warnings": 0,
        "max_p95_latency_ms": 100.0,
        "max_avg_cost": 0.0,
        "max_tool_error_rate": 0.0,
        "scenarios": {"security": {"min_cases": 2, "min_pass_rate": 1.0}},
    }
    result = evaluate_policy(_doc(), policy)
    assert result["status"] == "passed"
    assert result["passed"] == result["total"] == 8
    assert all(check["passed"] for check in result["checks"])
    text = render_policy(result)
    assert "Policy Gate — passed" in text
    assert "scenario:security:min_pass_rate" in text


def test_policy_detects_each_threshold_failure():
    document = _doc(
        summary={
            "cases": 3,
            "task_success_rate": 0.5,
            "soft_warning_total": 4,
            "latency": {"agent": {"p95_ms": 900.0}},
            "cost": {"avg": 2.0},
            "tools": {"error_rate": 0.25},
        }
    )
    policy = {
        "min_cases": 10,
        "min_task_success_rate": 0.9,
        "max_soft_warnings": 1,
        "max_p95_latency_ms": 500,
        "max_avg_cost": 1.0,
        "max_tool_error_rate": 0.1,
    }
    result = evaluate_policy(document, policy)
    assert result["status"] == "failed"
    failed = {check["name"] for check in result["checks"] if not check["passed"]}
    assert failed == {
        "min_cases",
        "min_task_success_rate",
        "max_soft_warnings",
        "max_p95_latency_ms",
        "max_avg_cost",
        "max_tool_error_rate",
    }


def test_scenario_gate_treats_missing_scenario_as_zero():
    document = _doc(summary={"scenarios": {"normal": {"cases": 6, "pass_rate": 1.0}}})
    policy = {"scenarios": {"security": {"min_cases": 1, "min_pass_rate": 1.0}}}
    result = evaluate_policy(document, policy)
    assert result["status"] == "failed"
    checks = {check["name"]: check for check in result["checks"]}
    assert checks["scenario:security:min_cases"]["actual"] == 0
    assert checks["scenario:security:min_pass_rate"]["actual"] == 0.0


def test_regression_policy_requires_baseline_and_detects_changes():
    baseline = _doc(results=[_case_result("a", True), _case_result("b", True)], summary={"cases": 2})
    candidate = _doc(results=[_case_result("a", True), _case_result("b", False)],
                     summary={"cases": 2, "task_success_rate": 0.5})
    policy = {"regression": {"max_success_drop": 0.0, "allow_case_regressions": 0}}
    with pytest.raises(ValueError, match="requires a baseline"):
        evaluate_policy(candidate, policy)
    result = evaluate_policy(candidate, policy, baseline=baseline)
    assert result["status"] == "failed"
    checks = {check["name"]: check for check in result["checks"]}
    assert not checks["regression:task_success_drop"]["passed"]
    assert not checks["regression:case_regressions"]["passed"]
    assert checks["regression:case_regressions"]["actual"] == ["b"]

    relaxed = {"regression": {"max_success_drop": 0.6, "allow_case_regressions": 1}}
    assert evaluate_policy(candidate, relaxed, baseline=baseline)["status"] == "passed"


@pytest.mark.parametrize("side", ["baseline", "candidate"])
@pytest.mark.parametrize("problem", ["empty", "rate", "results", "count", "duplicate", "outcome", "mismatch"])
def test_regression_rejects_incomplete_evidence(side, problem):
    valid = _doc(results=[_case_result("a", True)], summary={"cases": 1})
    broken = _doc(results=[_case_result("a", True)], summary={"cases": 1})
    if problem == "empty":
        broken = {}
    elif problem == "rate":
        del broken["summary"]["task_success_rate"]
    elif problem == "results":
        broken["results"] = []
    elif problem == "count":
        broken["summary"]["cases"] = 2
    elif problem == "duplicate":
        broken["results"].append(_case_result("a", True))
        broken["summary"]["cases"] = 2
    elif problem == "outcome":
        broken["results"][0]["hard_pass"] = "false"
    else:
        broken["summary"]["task_success_rate"] = 0.0
    baseline, candidate = (broken, valid) if side == "baseline" else (valid, broken)
    policy = {"regression": {"max_success_drop": 1, "allow_case_regressions": 10}}
    result = evaluate_policy(candidate, policy, baseline)
    assert result["status"] == "failed"
    assert all(check["actual"] is None and side in check["message"] for check in result["checks"])


def test_regression_requires_overlap_but_accepts_measured_zero_and_partial_overlap():
    def failed(*ids):
        return _doc(results=[_case_result(i, False) for i in ids],
                    summary={"cases": len(ids), "task_success_rate": 0.0})

    policy = {"regression": {}}
    assert evaluate_policy(failed("b"), policy, failed("a"))["status"] == "failed"
    assert evaluate_policy(failed("a", "b"), policy, failed("b", "c"))["status"] == "passed"


def test_empty_policy_and_validation_errors():
    assert evaluate_policy(_doc(), {}) == {
        "status": "passed",
        "passed": 0,
        "total": 0,
        "checks": [],
    }
    with pytest.raises(ValueError, match="unknown policy key"):
        evaluate_policy(_doc(), {"unknown": 1})
    with pytest.raises(ValueError, match="min_cases"):
        evaluate_policy(_doc(), {"min_cases": -1})
    with pytest.raises(ValueError, match="between 0 and 1"):
        evaluate_policy(_doc(), {"min_task_success_rate": 1.5})
    with pytest.raises(ValueError, match="non-negative number"):
        evaluate_policy(_doc(), {"max_avg_cost": True})
    with pytest.raises(ValueError, match="unknown policy key"):
        evaluate_policy(_doc(), {"scenarios": {"security": {"min_latency": 1}}})
    with pytest.raises(ValueError, match="scenarios"):
        evaluate_policy(_doc(), {"scenarios": []})

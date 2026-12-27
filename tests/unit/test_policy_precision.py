"""Regression checks for thresholds that fall inside a display rounding interval."""

import json

import pytest

from prooftrail.metrics import summarize_records
from prooftrail.policy import evaluate_policy


def document(passed, total):
    rows = [
        {"case": {"case_id": f"c{i}", "scenario": "refund"}, "hard_pass": i < passed}
        for i in range(total)
    ]
    return {"results": rows, "summary": summarize_records(rows)}


@pytest.mark.parametrize("passed, threshold, expected", [(2, 0.6667, False), (1, 0.33332, True)])
def test_global_and_scenario_gates_use_counts(passed, threshold, expected):
    candidate = document(passed, 3)
    before = candidate["summary"]["task_success_rate"]
    result = evaluate_policy(
        candidate,
        {"min_task_success_rate": threshold, "scenarios": {"refund": {"min_pass_rate": threshold}}},
    )
    assert len(result["checks"]) == 2
    for check in result["checks"]:
        assert check["passed"] is expected
        assert check["actual"] == passed / 3
    assert candidate["summary"]["task_success_rate"] == before == round(passed / 3, 4)


def test_zero_tool_errors_does_not_allow_one_failure_on_a_large_run():
    doc = {"summary": {"tools": {"total_calls": 20001, "failed_calls": 1, "error_rate": 0.0}}}
    result = evaluate_policy(doc, {"max_tool_error_rate": 0})
    assert result["status"] == "failed"
    assert result["checks"][0]["actual"] == 1 / 20001


@pytest.mark.parametrize(
    "base,current,total,limit,expected",
    [(3, 2, 3, 0.3333, False), (2, 1, 3, 0.33334, True), (8, 7, 10, 0.1, True)],
)
def test_drop_uses_paired_run_counts_even_at_equality(base, current, total, limit, expected):
    policy = {"regression": {"max_success_drop": limit, "allow_case_regressions": 1}}
    result = evaluate_policy(document(current, total), policy, document(base, total))
    drop, cases = result["checks"]
    assert drop["passed"] is expected
    assert drop["actual"] == (base - current) / total
    assert cases["passed"]


def test_old_summary_without_numerators_still_works():
    summary = {
        "task_success_rate": 0.75,
        "scenarios": {"refund": {"cases": 4, "pass_rate": 0.75}},
        "tools": {"total_calls": 4, "error_rate": 0.25},
    }
    policy = {
        "min_task_success_rate": 0.75,
        "scenarios": {"refund": {"min_pass_rate": 0.75}},
        "max_tool_error_rate": 0.25,
    }
    assert evaluate_policy({"summary": summary}, policy)["status"] == "passed"


@pytest.mark.parametrize("count", [4, -1, True, 1])
def test_reject_inconsistent_or_invalid_counts(count):
    doc = document(2, 3)
    doc["summary"]["hard_passes"] = count
    with pytest.raises(ValueError, match="hard_passes"):
        evaluate_policy(doc, {"min_task_success_rate": 0.5})


@pytest.mark.parametrize("reported", [0.0, 1.0])
def test_explicit_zero_sample_counts_cannot_satisfy_rate_gates(reported):
    doc = {
        "summary": {
            "cases": 0,
            "task_success_rate": reported,
            "scenarios": {"refund": {"cases": 0, "pass_rate": reported}},
        }
    }
    policy = {"min_task_success_rate": 0, "scenarios": {"refund": {"min_pass_rate": 0}}}
    result = evaluate_policy(doc, policy)
    assert [(c["passed"], c["reason"]) for c in result["checks"]] == [(False, "no_samples")] * 2


def test_missing_scenario_rate_is_not_a_measured_zero():
    policy = {"scenarios": {"refund": {"min_pass_rate": 0}}}
    for stats in ({"cases": 1}, {"cases": 1, "pass_rate": None}):
        result = evaluate_policy({"summary": {"scenarios": {"refund": stats}}}, policy)
        assert result["status"] == "failed"
        assert result["checks"][0]["reason"] == "missing_evidence"
    assert evaluate_policy(document(0, 1), policy)["status"] == "passed"


def test_cli_gate_reports_actual_unrounded_value_and_blocks(tmp_path):
    from prooftrail.cli import main

    results, policy, report = [tmp_path / f"{name}.json" for name in ("results", "policy", "out")]
    results.write_text(json.dumps(document(2, 3)), encoding="utf8")
    policy.write_text('{"min_task_success_rate": 0.6667}', encoding="utf8")
    args = ["gate", "--results", str(results), "--policy", str(policy), "--output", str(report)]
    assert main(args) == 1
    assert json.loads(report.read_text(encoding="utf8"))["checks"][0]["actual"] == 2 / 3
    policy.write_text('{"min_task_success_rate": 0.6666}', encoding="utf8")
    assert main(args) == 0

"""A green prefix of an unfinished run is not release evidence."""

import json

import pytest

from prooftrail.cli import main
from prooftrail.policy import evaluate_policy


def _report():
    return {
        "status": "passed",
        "run": {"status": "passed", "planned_case_count": 1},
        "summary": {"cases": 1, "hard_passes": 1, "task_success_rate": 1.0},
        "results": [{"case": {"case_id": "one"}, "hard_pass": True}],
    }


@pytest.mark.parametrize(
    "field", ["running", "truncated", "unfinished", "duplicate", "contradiction"]
)
@pytest.mark.parametrize("side", ["candidate", "baseline"])
def test_incomplete_run_cannot_pass_gate(field, side):
    baseline, candidate = _report(), _report()
    doc = candidate if side == "candidate" else baseline
    if field == "running":
        doc["run"]["status"] = doc["status"] = "running"
    elif field == "truncated":
        doc["results"] = []
    elif field == "unfinished":
        doc["run"]["planned_case_count"] = 2
    elif field == "duplicate":
        doc["results"] *= 2
        doc["summary"].update(cases=2, hard_passes=2)
        doc["run"]["planned_case_count"] = 2
    else:
        doc["status"] = "failed"
    policy = {"min_task_success_rate": 1}
    if side == "baseline":
        policy["regression"] = {}
    result = evaluate_policy(candidate, policy, baseline)
    assert result["status"] == "failed"
    assert any(c["name"] == f"{side}:completeness" and not c["passed"] for c in result["checks"])


def test_completed_failures_remain_evaluable_and_legacy_summaries_work():
    doc = _report()
    doc["run"]["status"] = doc["status"] = "failed"
    doc["results"][0]["hard_pass"] = False
    doc["summary"].update(hard_passes=0, task_success_rate=0)
    for report in [doc, {"summary": doc["summary"]}]:
        assert evaluate_policy(report, {"min_task_success_rate": 0})["status"] == "passed"


def test_default_cli_gate_blocks_an_incomplete_run_without_strict_comparison(tmp_path):
    doc = _report()
    doc["run"]["planned_case_count"] = 2
    results, policy = tmp_path / "results.json", tmp_path / "policy.json"
    results.write_text(json.dumps(doc), encoding="utf8")
    policy.write_text('{"min_task_success_rate":1}', encoding="utf8")
    assert main(["gate", "--results", str(results), "--policy", str(policy)]) == 1


@pytest.mark.parametrize("change", ["wrong_count", "wrong_rate", "bad_outcome", "wrong_status"])
def test_outcomes_must_support_the_reported_success(change):
    doc = _report()
    if change == "wrong_count":
        doc["summary"]["hard_passes"] = 0
        doc["summary"]["task_success_rate"] = 0
    elif change == "wrong_rate":
        doc["summary"].pop("hard_passes")
        doc["summary"]["task_success_rate"] = 0
    elif change == "bad_outcome":
        doc["results"][0]["hard_pass"] = 1
    else:
        doc["status"] = doc["run"]["status"] = "failed"
    assert evaluate_policy(doc, {"min_task_success_rate": 0})["status"] == "failed"

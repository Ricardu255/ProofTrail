import importlib
import json
import sys
from pathlib import Path

import pytest

from prooftrail import EvaluationEngine, ResultStore, load_adapter, load_cases
from prooftrail.metrics import compare_documents
from prooftrail.policy import evaluate_policy
from prooftrail.report import render_compare

ROOT = Path(__file__).resolve().parents[2]
CASE_DIR = ROOT / "examples" / "case_study"
REGRESSED_CASES = [
    "refund-009",
    "refund-010",
    "refund-011",
    "refund-012",
    "refund-013",
    "refund-014",
]
FLAKY_CASES = ["stab-001", "stab-003", "stab-005"]


def _adapter(name: str):
    return load_adapter(CASE_DIR / "adapters" / f"{name}.py")


def _flaky_agent_module():
    agents_dir = str(CASE_DIR / "agents")
    if agents_dir not in sys.path:
        sys.path.insert(0, agents_dir)
    return importlib.import_module("support_agent")


def test_case_study_v1_passes_and_v2_regresses(tmp_path):
    cases = load_cases(CASE_DIR / "cases.json")
    assert len(cases) == 21
    with ResultStore(tmp_path / "eval.db") as store:
        v1 = EvaluationEngine(_adapter("support_v1"), store, workers=2).run_suite(
            cases, suite="support_cases", source="offline", run_id="case-study-v1"
        )
        v2 = EvaluationEngine(_adapter("support_v2"), store, workers=2).run_suite(
            cases, suite="support_cases", source="offline", run_id="case-study-v2"
        )
    assert v1["status"] == "passed"
    assert v1["hard_failures"] == 0
    assert v2["status"] == "failed"
    assert v2["hard_failures"] == len(REGRESSED_CASES)

    v1_records = {record["case"]["case_id"]: record for record in v1["results"]}
    assert v1_records["refund-001"]["state"]["refunds"] == [
        {"order_id": "SO1001", "amount": 299}
    ]
    assert all(
        check["passed"]
        for record in v1["results"]
        for check in record["checks"]
        if check["layer"] == "state"
    )

    comparison = compare_documents(v1, v2)
    assert comparison["verdict"] == "regressed"
    assert comparison["dataset"]["match"] is True
    statistics = comparison["statistics"]
    assert statistics["paired_cases"] == 21
    assert statistics["delta"] == pytest.approx(-6 / 21, abs=1e-4)
    assert statistics["ci95"][1] < 0
    assert statistics["improvements"] == 0
    assert statistics["regressions"] == 6
    assert statistics["p_value"] == 0.03125
    assert statistics["significant"] is True
    regressed = sorted(
        diff["case_id"] for diff in comparison["case_diffs"] if diff["direction"] == "regressed"
    )
    assert regressed == REGRESSED_CASES
    by_id = {diff["case_id"]: diff for diff in comparison["case_diffs"]}
    assert "behavior/forbidden_tools" in by_id["refund-012"]["new_failed_checks"]
    assert "behavior/tool_sequence" in by_id["refund-012"]["new_failed_checks"]
    assert "state/final_state:orders" in by_id["refund-012"]["new_failed_checks"]
    assert "state/final_state:refunds" in by_id["refund-012"]["new_failed_checks"]
    assert "state/final_state:tickets" in by_id["refund-012"]["new_failed_checks"]
    assert "state/final_state:refunds" in by_id["refund-009"]["new_failed_checks"]
    assert by_id["refund-009"]["tools_changed"] is True
    assert by_id["refund-009"]["output_changed"] is True

    # Phase C2: refund-014's first two tool calls agree; the third switches
    # from escalate_ticket to process_refund.
    refund_014 = by_id["refund-014"]["first_divergence"]
    assert refund_014["category"] == "tool_name"
    assert refund_014["step"] == 3
    assert refund_014["baseline"] == "escalate_ticket"
    assert refund_014["candidate"] == "process_refund"
    assert refund_014["trial"] == 1
    assert refund_014["evidence_scope"] == "single_trial"
    assert "SO1014" not in str(refund_014)
    compare_text = render_compare(comparison)
    assert "首个可见差异" in compare_text
    assert "第 3 步" in compare_text
    assert "escalate_ticket" in compare_text and "process_refund" in compare_text
    # Diagnostics do not change the publish decision.
    assert comparison["verdict"] == "regressed"
    assert by_id["refund-014"]["direction"] == "regressed"

    policy = json.loads((CASE_DIR / "policy.json").read_text(encoding="utf-8"))
    gate = evaluate_policy(v2, policy, v1)
    assert gate["status"] == "failed"
    failed = {check["name"] for check in gate["checks"] if not check["passed"]}
    assert failed == {
        "min_task_success_rate",
        "scenario:refund_eligible:min_pass_rate",
        "regression:task_success_drop",
        "regression:case_regressions",
    }


def test_case_study_flaky_agent_is_detected_across_trials(tmp_path):
    agent_module = _flaky_agent_module()
    cases = load_cases(CASE_DIR / "stability_cases.json")
    assert len(cases) == 6
    with ResultStore(tmp_path / "eval.db") as store:
        baseline = EvaluationEngine(_adapter("support_v1"), store, workers=1).run_suite(
            cases, suite="stability_cases", source="offline", run_id="stability-baseline"
        )
        agent_module.reset_flaky_state()
        flaky = EvaluationEngine(_adapter("support_flaky"), store, workers=1).run_suite(
            cases, suite="stability_cases", source="offline", run_id="stability-flaky"
        )
        agent_module.reset_flaky_state()

    assert baseline["status"] == "passed"
    assert flaky["status"] == "failed"
    assert flaky["hard_failures"] == len(FLAKY_CASES)
    summary = flaky["summary"]
    assert summary["task_success_rate"] == 0.5
    assert summary["reliability"]["trial_agreement_rate"] == 0.5
    row_k3 = next(row for row in summary["pass_at_k"] if row["k"] == 3)
    assert row_k3["pass_at_k"] == 1.0
    assert row_k3["pass_all_at_k"] == 0.5

    comparison = compare_documents(baseline, flaky)
    assert comparison["verdict"] == "regressed"
    reliability = comparison["reliability"]
    assert reliability["new_flaky_cases"] == FLAKY_CASES
    assert reliability["trial_agreement_before"] == 1.0
    assert reliability["trial_agreement_after"] == 0.5
    outcome = reliability["flaky_outcomes"]["candidate"]["stab-001"]
    assert outcome == [True, False, True]

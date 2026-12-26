"""Strict comparison validation (Phase A) and non-strict compatibility."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from prooftrail import EvaluationEngine, ResultStore, load_adapter, load_cases
from prooftrail.cli import main
from prooftrail.metrics import compare_documents
from prooftrail.report import render_compare
from prooftrail.validation import validate_comparison_documents

ROOT = Path(__file__).resolve().parents[2]
CASE_DIR = ROOT / "examples" / "case_study"


def _run_doc(tmp_path: Path, adapter_name: str, run_id: str) -> dict:
    cases = load_cases(CASE_DIR / "cases.json")
    with ResultStore(tmp_path / f"{run_id}.db") as store:
        return EvaluationEngine(load_adapter(CASE_DIR / "adapters" / f"{adapter_name}.py"), store).run_suite(
            cases, suite="support_cases", source="offline", run_id=run_id
        )


@pytest.fixture(scope="module")
def case_study_docs(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("strict-compare")
    return _run_doc(tmp, "support_v1", "case-study-v1"), _run_doc(tmp, "support_v2", "case-study-v2")


def _write(path: Path, document: dict) -> Path:
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return path


def _cli_compare(baseline: Path, candidate: Path) -> int:
    return main(
        ["compare", "--baseline", str(baseline), "--candidate", str(candidate), "--require-same-dataset"]
    )


def _cli_gate(baseline: Path, results: Path) -> int:
    return main(
        [
            "gate",
            "--baseline",
            str(baseline),
            "--results",
            str(results),
            "--policy",
            str(CASE_DIR / "policy.json"),
            "--require-same-dataset",
        ]
    )


def _mutations(v1: dict) -> dict[str, dict]:
    deleted = copy.deepcopy(v1)
    deleted["results"] = deleted["results"][:-1]

    overwritten = copy.deepcopy(v1)
    overwritten["results"][-1] = copy.deepcopy(overwritten["results"][0])

    expected_changed = copy.deepcopy(v1)
    expected_changed["results"][-1]["expected"]["injected"] = True

    running = copy.deepcopy(v1)
    running["status"] = "running"
    running["run"]["status"] = "running"
    return {
        "deleted": deleted,
        "overwritten": overwritten,
        "expected_changed": expected_changed,
        "running": running,
    }


@pytest.mark.parametrize("mutation", ["deleted", "overwritten", "expected_changed", "running"])
@pytest.mark.parametrize("command", ["compare", "gate"])
def test_strict_commands_reject_inconsistent_candidate(
    case_study_docs, tmp_path, capsys, mutation, command
):
    v1, _ = case_study_docs
    baseline = _write(tmp_path / "baseline.json", v1)
    candidate = _write(tmp_path / f"{mutation}.json", _mutations(v1)[mutation])
    code = _cli_compare(baseline, candidate) if command == "compare" else _cli_gate(baseline, candidate)
    captured = capsys.readouterr()
    assert code == 2
    assert "candidate" in captured.err
    # Reasons are concise; raw case input text must not be echoed.
    assert "订单 SO1001" not in captured.err
    assert "蓝牙耳机" not in captured.err
    assert candidate.read_text(encoding="utf-8").split("\n", 1)[0] not in captured.err


@pytest.mark.parametrize("command", ["compare", "gate"])
def test_strict_commands_report_baseline_problems(case_study_docs, tmp_path, capsys, command):
    v1, _ = case_study_docs
    bad_baseline = copy.deepcopy(v1)
    bad_baseline["results"] = bad_baseline["results"][:-1]
    baseline = _write(tmp_path / "bad-baseline.json", bad_baseline)
    candidate = _write(tmp_path / "candidate.json", v1)
    code = _cli_compare(baseline, candidate) if command == "compare" else _cli_gate(baseline, candidate)
    captured = capsys.readouterr()
    assert code == 2
    assert "baseline" in captured.err


def test_strict_rejects_when_both_sides_miss_the_same_case(case_study_docs, tmp_path, capsys):
    v1, _ = case_study_docs
    missing = copy.deepcopy(v1)
    missing["results"] = missing["results"][:-1]
    baseline = _write(tmp_path / "base.json", missing)
    candidate = _write(tmp_path / "cand.json", missing)
    assert _cli_compare(baseline, candidate) == 2
    captured = capsys.readouterr()
    assert "baseline" in captured.err
    assert "candidate" in captured.err
    assert _cli_gate(baseline, candidate) == 2


def test_strict_rejects_summary_that_contradicts_results(case_study_docs, tmp_path, capsys):
    v1, _ = case_study_docs
    candidate_doc = copy.deepcopy(v1)
    candidate_doc["results"][0]["hard_pass"] = not candidate_doc["results"][0]["hard_pass"]
    # Keep the original summary (the tampering an attacker would try).
    baseline = _write(tmp_path / "base.json", v1)
    candidate = _write(tmp_path / "tampered.json", candidate_doc)
    assert _cli_compare(baseline, candidate) == 2
    assert "summary" in capsys.readouterr().err
    assert _cli_gate(baseline, candidate) == 2


def test_strict_accepts_reordered_results_and_keeps_verdicts(case_study_docs, tmp_path):
    v1, v2 = case_study_docs
    reordered_v1 = copy.deepcopy(v1)
    reordered_v1["results"] = list(reversed(reordered_v1["results"]))
    reordered_v2 = copy.deepcopy(v2)
    reordered_v2["results"] = list(reversed(reordered_v2["results"]))
    base = _write(tmp_path / "v1.json", v1)
    cand_v1 = _write(tmp_path / "v1-reordered.json", reordered_v1)
    cand_v2 = _write(tmp_path / "v2-reordered.json", reordered_v2)

    assert _cli_compare(base, cand_v1) == 0
    assert _cli_compare(base, cand_v2) == 1
    assert _cli_gate(base, cand_v1) == 0
    assert _cli_gate(base, cand_v2) == 1


def test_strict_v1_passes_gate_and_v2_is_blocked_by_policy(case_study_docs, tmp_path):
    v1, v2 = case_study_docs
    base = _write(tmp_path / "v1.json", v1)
    v2_path = _write(tmp_path / "v2.json", v2)

    assert _cli_compare(base, base) == 0
    assert _cli_gate(base, base) == 0
    # Regression / policy failure is exit code 1, not a validation error (2).
    assert _cli_compare(base, v2_path) == 1
    assert _cli_gate(base, v2_path) == 1


def test_legacy_report_is_still_readable_but_strict_mode_names_missing_fields(
    case_study_docs, tmp_path, capsys
):
    v1, _ = case_study_docs
    legacy = copy.deepcopy(v1)
    for record in legacy["results"]:
        record.pop("input", None)
        record.pop("expected", None)
        record.pop("metadata", None)
    base = _write(tmp_path / "v1.json", v1)
    legacy_path = _write(tmp_path / "legacy.json", legacy)

    # Non-strict comparison remains available with a warning.
    code = main(["compare", "--baseline", str(base), "--candidate", str(legacy_path)])
    captured = capsys.readouterr()
    assert code == 0
    assert "input" in captured.out or "missing" in captured.out.lower()

    # Strict comparison points at the side and the missing fields.
    code = _cli_compare(base, legacy_path)
    captured = capsys.readouterr()
    assert code == 2
    assert "candidate" in captured.err
    assert "expected" in captured.err
    assert "metadata" in captured.err


def test_comparison_reports_integrity_warnings_for_duplicate_ids(case_study_docs):
    v1, _ = case_study_docs
    duplicated = copy.deepcopy(v1)
    duplicated["results"][1] = copy.deepcopy(duplicated["results"][0])
    comparison = compare_documents(v1, duplicated)
    warnings = comparison["integrity"]["warnings"]
    assert any("duplicate" in item for item in warnings)
    # The duplicate must not silently replace the first record or crash comparison.
    text = render_compare(comparison)
    assert "duplicate" in text
    # Strict pair validation also reports it.
    issues = validate_comparison_documents(v1, duplicated)
    assert any(issue["side"] == "candidate" for issue in issues)


def test_validation_function_reports_summary_precision_and_non_finite_values(case_study_docs):
    v1, _ = case_study_docs
    assert validate_comparison_documents(v1, v1) == []

    bad_rate = copy.deepcopy(v1)
    bad_rate["summary"]["task_success_rate"] = 0.99
    issues = validate_comparison_documents(v1, bad_rate)
    assert any(issue["side"] == "candidate" and "task_success_rate" in issue["message"] for issue in issues)

    bad_status = copy.deepcopy(v1)
    bad_status["status"] = "failed"
    bad_status["run"]["status"] = "passed"
    issues = validate_comparison_documents(v1, bad_status)
    assert any("status" in issue["message"] for issue in issues)


def test_store_load_document_exposes_planned_case_count(tmp_path):
    with ResultStore(tmp_path / "eval.db") as store:
        store.start_run(
            "partial",
            "adapter",
            "suite",
            "online",
            {"case_count": 2},
            case_manifest={"a": "h1", "b": "h2"},
        )
        store.save_cases(
            "partial",
            [
                {
                    "case": {"case_id": "a", "scenario": "default", "suite": "suite"},
                    "hard_pass": True,
                    "soft_warning_count": 0,
                }
            ],
        )
        store.finish_run("partial", "passed")
        document = store.load_document("partial")
    assert document["run"]["planned_case_count"] == 2
    assert document["run"]["case_count"] == 1


def test_strict_validation_rejects_tampered_soft_counts_and_scenario_stats(case_study_docs):
    v1, _ = case_study_docs
    soft = copy.deepcopy(v1)
    soft["summary"]["soft_warning_total"] = 3
    issues = validate_comparison_documents(v1, soft)
    assert any(
        issue["side"] == "candidate" and "soft_warning_total" in issue["message"]
        for issue in issues
    )

    scenario = copy.deepcopy(v1)
    scenario["summary"]["scenarios"]["security"]["pass_rate"] = 0.5
    issues = validate_comparison_documents(v1, scenario)
    assert any(
        issue["side"] == "candidate" and "scenarios.security" in issue["message"]
        for issue in issues
    )

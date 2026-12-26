import json
from pathlib import Path

import pytest

from prooftrail import EvalCase, EvaluationEngine, NormalizedTrace, ProjectAdapter, ResultStore
from prooftrail.cli import main

ROOT = Path(__file__).resolve().parents[2]
STAGES = [("regression", [EvalCase("one", input="hello")]), ("smoke", [EvalCase("two")])]


def engine(store, calls):
    def invoke(case, ctx):
        calls.append(case.case_id)
        return case.case_id

    return EvaluationEngine(
        ProjectAdapter("agent", invoke, lambda h, c: NormalizedTrace(h, "done")), store
    )


@pytest.mark.parametrize(
    "policy,reason",
    [
        ({"min_cases": 2}, "threshold"),
        ({"max_avg_cost": 1}, "missing_pricing"),
    ],
)
def test_gate_stops_after_green_checks(tmp_path, policy, reason):
    calls = []
    with ResultStore(tmp_path / "result.db") as store:
        result = engine(store, calls).run_release(
            STAGES, stage_gates={"regression": {"policy": policy}}
        )
    assert calls == ["one"]
    assert result["status"] == "failed" and result["stages"][0]["hard_failures"] == 0
    assert result["stages"][0]["policy_gate"]["checks"][0]["reason"] == reason
    assert result["stop_reason"] == "policy_gate"


def test_matching_baseline_and_changed_data_with_same_id(tmp_path):
    calls = []
    with ResultStore(tmp_path / "result.db") as store:
        runner = engine(store, calls)
        base = runner.run_suite(STAGES[0][1], "regression")
        gates = {
            "regression": {"policy": {"regression": {"max_success_drop": 0}}, "baseline": base}
        }
        assert runner.run_release(STAGES, stage_gates=gates)["status"] == "passed"
        assert calls == ["one", "one", "two"]
        calls.clear()
        changed = [("regression", [EvalCase("one", input="different")]), STAGES[1]]
        result = runner.run_release(changed, stage_gates=gates)
        assert calls == ["one"] and result["status"] == "failed"
        assert result["stages"][0]["policy_gate"]["checks"][0]["reason"] == "incomparable_dataset"


@pytest.mark.parametrize(
    "gates",
    [
        {"smoke": {"policy": {"min_casses": 2}}},
        {"full": {"policy": {"min_cases": 1}}},
        {"smoke": {"policy": {"regression": {}}}},
        {"smoke": {"policy": {}}},
        {"smoke": {"policy": {"min_cases": 1}, "base": {}}},
        {"smoke": {"policy": {"min_cases": 1}, "baseline": {}}},
    ],
)
def test_all_stages_validated_before_first_call(tmp_path, gates):
    calls = []
    with ResultStore(tmp_path / "result.db") as store, pytest.raises(ValueError):
        engine(store, calls).run_release(STAGES, stage_gates=gates)
    assert calls == []


def cli(tmp_path, gates, name):
    path = tmp_path / "gates.json"
    path.write_text(json.dumps(gates), encoding="utf8")
    return main(
        [
            "release",
            "--adapter",
            str(ROOT / "examples/adapters/replay_adapter.py"),
            "--regression",
            str(ROOT / "examples/cases/regression.json"),
            "--smoke",
            str(ROOT / "examples/cases/smoke.json"),
            "--stage-gates",
            str(path),
            "--source",
            "offline",
            "--db",
            str(tmp_path / "eval.db"),
            "--output",
            str(tmp_path),
            "--release-id",
            name,
        ]
    )


def test_cli_artifacts_relative_baseline_and_errors(tmp_path):
    assert cli(tmp_path, {"regression": {"policy": {"min_cases": 5}}}, "blocked") == 1
    directory = tmp_path / "blocked"
    release = json.loads((directory / "release.json").read_text(encoding="utf8"))
    assert release["status"] == "failed" and len(release["stages"]) == 1
    assert release["stages"][0]["policy_gate"]["status"] == "failed"
    report = (directory / "blocked-regression" / "report.md").read_text(encoding="utf8")
    assert "min_cases" in report and "FAIL" in report
    config = {
        "regression": {
            "policy": {"regression": {}},
            "baseline": "blocked/blocked-regression/results.json",
        }
    }
    assert cli(tmp_path, config, "allowed") == 0
    config["regression"]["baseline"] = "missing.json"
    assert cli(tmp_path, config, "bad") == 2
    assert not (tmp_path / "bad").exists()


def test_stage_policy_cannot_override_hard_failure(tmp_path):
    calls = []
    failure = EvalCase("one", metadata={"final_state": {"done": True}})
    with ResultStore(tmp_path / "result.db") as store:
        result = engine(store, calls).run_release(
            [("regression", [failure]), STAGES[1]],
            stage_gates={"regression": {"policy": {"min_cases": 1}}},
        )
    assert calls == ["one"]
    assert result["status"] == "failed" and result["stop_reason"] == "hard_failures"
    assert result["stages"][0]["policy_gate"]["status"] == "passed"


def test_bad_baseline_document_prevents_earlier_calls(tmp_path):
    calls = []
    with ResultStore(tmp_path / "result.db") as store, pytest.raises(ValueError):
        engine(store, calls).run_release(
            STAGES, stage_gates={"smoke": {"policy": {"regression": {}}, "baseline": {}}}
        )
    assert not calls


def test_duplicate_policy_key_is_not_silently_overwritten(tmp_path):
    from prooftrail.cli import _read_stage_gates

    path = tmp_path / "config.json"
    path.write_text('{"smoke":{"policy":{"min_cases":3,"min_cases":0}}}', encoding="utf8")
    with pytest.raises(ValueError, match="duplicate"):
        _read_stage_gates(path)

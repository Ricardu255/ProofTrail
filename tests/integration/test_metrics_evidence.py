"""Phase B integration: adapter -> SQLite -> reload -> policy gate / CLI."""

from __future__ import annotations

import json
import math
from pathlib import Path

from prooftrail import (
    EvalCase,
    EvaluationEngine,
    NormalizedTrace,
    ProjectAdapter,
    ResultStore,
    TraceEvent,
)
from prooftrail.adapters.simple import simple_adapter
from prooftrail.cli import main
from prooftrail.policy import evaluate_policy
from prooftrail.report import render_markdown, write_run_artifacts


def _case(case_id: str = "c1", text: str = "x") -> EvalCase:
    return EvalCase.from_dict({"id": case_id, "input": text})


def _token_agent(text):
    steps = [
        {
            "type": "llm",
            "name": "answer",
            "output": "ok",
            "tokens": {"prompt_tokens": 100, "completion_tokens": 50},
            "duration_ms": 10.0,
        }
    ]
    if text == "with-tool":
        steps.append(
            {
                "type": "tool",
                "name": "charge",
                "input": {"order": "A"},
                "output": {"ok": True},
                "duration_ms": 5.0,
                "ok": True,
            }
        )
    return {"output": "ok", "steps": steps}


def _gate_args(results: Path, policy: Path) -> list[str]:
    return ["gate", "--results", str(results), "--policy", str(policy)]


def test_free_pricing_with_usage_roundtrips_store_and_passes_gate(tmp_path, capsys):
    adapter = simple_adapter("agent", _token_agent, keyword_gate=False)
    pricing = {"input_per_1m": 0.0, "output_per_1m": 0.0, "currency": "CNY"}
    db = tmp_path / "eval.db"
    with ResultStore(db) as store:
        document = EvaluationEngine(adapter, store, pricing=pricing).run_suite(
            [_case(text="with-tool")], suite="s", run_id="free-run"
        )
    with ResultStore(db) as reopened:
        reloaded = reopened.load_document("free-run")

    for doc in (document, reloaded):
        summary = doc["summary"]
        assert summary["cost"]["avg"] == 0.0
        assert summary["cost"]["pricing_configured"] is True
        assert summary["cost"]["pricing_source"] == "configured"
        assert summary["cost"]["estimated"] is True
        assert summary["cost"]["usage_known"] is True
        assert summary["tokens"]["usage_known"] is True
        assert summary["tokens"]["total"] == 150
        assert summary["latency"]["agent"]["samples"] == 1
        assert summary["latency"]["agent"]["covered_cases"] == 1
        assert summary["latency"]["agent"]["total_cases"] == 1
        assert summary["tools"]["total_calls"] == 1
        assert summary["tools"]["failed_calls"] == 0

    policy = {"max_p95_latency_ms": 100.0, "max_avg_cost": 0.0, "max_tool_error_rate": 0.0}
    direct = evaluate_policy(reloaded, policy)
    assert direct["status"] == "passed"
    assert direct["passed"] == direct["total"] == 3

    artifacts = write_run_artifacts(reloaded, tmp_path / "out")
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(policy), encoding="utf-8")
    out_md = tmp_path / "gate.md"
    assert main(_gate_args(artifacts["results"], policy_path) + ["--output", str(out_md)]) == 0
    assert "configured pricing" in out_md.read_text(encoding="utf-8")


def test_unconfigured_pricing_is_reported_as_unknown_not_zero(tmp_path, capsys):
    adapter = simple_adapter("agent", _token_agent, keyword_gate=False)
    with ResultStore(tmp_path / "eval.db") as store:
        document = EvaluationEngine(adapter, store).run_suite(
            [_case(text="with-tool")], suite="s", run_id="unpriced"
        )
        reloaded = store.load_document("unpriced")
    for doc in (document, reloaded):
        summary = doc["summary"]
        assert summary["cost"]["avg"] == 0.0
        assert summary["cost"]["pricing_configured"] is False
        assert summary["cost"]["pricing_source"] == "unconfigured"
        assert summary["tokens"]["usage_known"] is True
    policy = {"max_avg_cost": 0.2}
    direct = evaluate_policy(reloaded, policy)
    assert direct["status"] == "failed"
    assert direct["checks"][0]["reason"] == "missing_pricing"
    assert "pricing" in render_markdown(reloaded).lower()

    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(policy), encoding="utf-8")
    results = write_run_artifacts(reloaded, tmp_path / "out")["results"]
    assert main(_gate_args(results, policy_path)) == 1
    printed = capsys.readouterr().out
    assert "FAIL" in printed
    assert "missing_pricing" not in printed  # reason codes are JSON-only
    assert "unconfigured" in printed.lower()


def test_unknown_token_usage_and_no_tool_calls_fail_with_reasons(tmp_path, capsys):
    def agent(text):
        if text == "tools":
            return {
                "output": "ok",
                "steps": [
                    {
                        "type": "tool",
                        "name": "charge",
                        "input": {},
                        "output": {},
                        "duration_ms": 1.0,
                        "ok": True,
                    }
                ],
            }
        return "ok"

    adapter = simple_adapter("agent", agent, keyword_gate=False)
    pricing = {"input_per_1m": 0.0, "output_per_1m": 0.0}
    with ResultStore(tmp_path / "eval.db") as store:
        doc_tools = EvaluationEngine(adapter, store, pricing=pricing).run_suite(
            [_case("tools", "tools")], suite="s", run_id="tools-only"
        )
        doc_none = EvaluationEngine(adapter, store, pricing=pricing).run_suite(
            [_case("none", "plain")], suite="s", run_id="no-tools"
        )
    assert doc_tools["summary"]["tokens"]["usage_known"] is False
    assert doc_tools["summary"]["cost"]["usage_known"] is False
    assert doc_tools["summary"]["tools"]["total_calls"] == 1
    assert doc_none["summary"]["tools"]["total_calls"] == 0
    assert doc_none["summary"]["tokens"]["usage_known"] is False

    cost_policy = {"max_avg_cost": 1.0}
    cost_result = evaluate_policy(doc_tools, cost_policy)
    assert cost_result["status"] == "failed"
    assert cost_result["checks"][0]["reason"] == "incomplete_samples"
    assert "0/1" in cost_result["checks"][0]["message"]

    tool_policy = {"max_tool_error_rate": 0.05}
    no_calls = evaluate_policy(doc_none, tool_policy)
    assert no_calls["status"] == "failed"
    assert no_calls["checks"][0]["reason"] == "no_samples"

    policy_path = tmp_path / "tool-policy.json"
    policy_path.write_text(json.dumps(tool_policy), encoding="utf-8")
    results = write_run_artifacts(doc_none, tmp_path / "out")["results"]
    assert main(_gate_args(results, policy_path)) == 1
    assert "no tool calls" in capsys.readouterr().out.lower()


def test_partial_missing_evidence_from_adapter_failures(tmp_path):
    def call_agent(case, context):
        if case.case_id == "bad":
            raise RuntimeError("agent failed before producing a trace")
        return {"trace_id": case.case_id, "output": "ok"}

    def read_trace(handle, case):
        return NormalizedTrace(
            trace_id=handle["trace_id"],
            final_output=handle["output"],
            events=(TraceEvent(module="LLM", action="answer", duration_ms=10.0),),
        )

    adapter = ProjectAdapter(name="partial", call_agent=call_agent, read_trace=read_trace)
    with ResultStore(tmp_path / "eval.db") as store:
        document = EvaluationEngine(adapter, store).run_suite(
            [_case("good"), _case("bad")], suite="s", run_id="partial"
        )
    summary = document["summary"]
    assert summary["cases"] == 2
    assert summary["latency"]["agent"]["samples"] == 1
    assert summary["latency"]["agent"]["covered_cases"] == 1
    assert summary["latency"]["agent"]["total_cases"] == 2
    assert summary["tokens"]["usage_known"] is False
    assert summary["cost"]["usage_cases"] == 0
    result = evaluate_policy(document, {"max_p95_latency_ms": 1000.0})
    assert result["status"] == "failed"
    assert result["checks"][0]["reason"] == "incomplete_samples"
    assert "1/2" in result["checks"][0]["message"]


def test_gate_cli_matches_direct_policy_and_reports_invalid_values(tmp_path, capsys):
    adapter = simple_adapter("agent", _token_agent, keyword_gate=False)
    with ResultStore(tmp_path / "eval.db") as store:
        document = EvaluationEngine(adapter, store).run_suite(
            [_case(text="with-tool")], suite="s", run_id="gate-parity"
        )
    policy = {"max_p95_latency_ms": 100.0, "max_avg_cost": 1.0, "max_tool_error_rate": 0.0}
    direct = evaluate_policy(document, policy)
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(policy), encoding="utf-8")
    results = write_run_artifacts(document, tmp_path / "out")["results"]
    code = main(_gate_args(results, policy_path))
    assert code == (0 if direct["status"] == "passed" else 1)
    capsys.readouterr()

    bad_doc = json.loads(results.read_text(encoding="utf-8"))
    bad_doc["summary"]["latency"]["agent"]["p95_ms"] = "not-a-number"
    bad_path = tmp_path / "bad.json"
    bad_path.write_text(json.dumps(bad_doc), encoding="utf-8")
    assert main(_gate_args(bad_path, policy_path)) == 2
    err = capsys.readouterr().err
    assert "policy error" in err
    assert "p95_ms" in err

    nan_doc = json.loads(results.read_text(encoding="utf-8"))
    nan_doc["summary"]["cost"]["avg"] = math.nan
    nan_path = tmp_path / "nan.json"
    nan_path.write_text(json.dumps(nan_doc), encoding="utf-8")
    assert main(_gate_args(nan_path, policy_path)) == 2
    err = capsys.readouterr().err
    assert "policy error" in err
    assert "finite" in err

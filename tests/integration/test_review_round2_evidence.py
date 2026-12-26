"""Second-review item 2: evidence edge cases and early pricing validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from prooftrail import (
    EvalCase,
    EvaluationEngine,
    NormalizedTrace,
    ProjectAdapter,
    ResultStore,
    TraceEvent,
)
from prooftrail.cli import main
from prooftrail.metrics import summarize_records
from prooftrail.policy import evaluate_policy


def _trace(trace_id: str, *, output_tokens: int = 1000, fail: bool = False) -> NormalizedTrace:
    return NormalizedTrace(
        trace_id=trace_id,
        final_output="ok",
        events=(
            TraceEvent(
                module="Tool",
                action="search",
                status="error" if fail else "ok",
                duration_ms=1,
                tokens={"input_tokens": 0, "output_tokens": output_tokens},
            ),
        ),
    )


def _case(case_id: str = "x", metadata=None) -> EvalCase:
    return EvalCase.from_dict({"id": case_id, "input": "go", "metadata": metadata or {}})


def _run(tmp_path: Path, name: str, reader, *, metadata=None, pricing=None, extra=None, state=None):
    adapter = ProjectAdapter(
        name="X",
        call_agent=lambda case, context: context.trial,
        read_trace=reader,
        extra_checks=extra,
        read_state=state,
    )
    db = tmp_path / f"{name}.db"
    with ResultStore(db) as store:
        EvaluationEngine(
            adapter, store, pricing=pricing, workers=1, run_identity="id"
        ).run_suite([_case(metadata=metadata)], suite="s", run_id=name)
    with ResultStore(db) as reopened:
        return reopened.load_document(name)


def test_no_event_trace_has_no_latency_samples_but_measured_zero_passes(tmp_path):
    doc = _run(tmp_path, "empty", lambda handle, case: NormalizedTrace(trace_id="t", final_output="ok"))
    latency = doc["summary"]["latency"]["agent"]
    assert latency["samples"] == 0
    assert latency["covered_cases"] == 0
    assert latency["total_cases"] == 1
    blocked = evaluate_policy(doc, {"max_p95_latency_ms": 0})
    assert blocked["status"] == "failed"
    assert blocked["checks"][0]["reason"] == "missing_evidence"

    measured_zero = _run(
        tmp_path,
        "zero-ms",
        lambda handle, case: NormalizedTrace(
            trace_id="t",
            final_output="ok",
            events=(TraceEvent(module="LLM", action="answer", duration_ms=0.0),),
        ),
    )
    zero_latency = measured_zero["summary"]["latency"]["agent"]
    assert zero_latency["samples"] == 1
    assert zero_latency["p95_ms"] == 0.0
    assert evaluate_policy(measured_zero, {"max_p95_latency_ms": 0})["status"] == "passed"


def test_used_token_direction_requires_its_own_price(tmp_path):
    doc = _run(
        tmp_path,
        "partial-price",
        lambda handle, case: _trace(handle),
        pricing={"input_per_1m": 1},
    )
    cost = doc["summary"]["cost"]
    assert cost["output_price_configured"] is False
    assert cost["pricing_configured"] is False
    assert cost["pricing_source"] != "configured"
    result = evaluate_policy(doc, {"max_avg_cost": 0})
    assert result["status"] == "failed"
    check = result["checks"][0]
    assert check["reason"] == "missing_pricing"
    assert "output_per_1m" in check["message"]

    explicit_free = _run(
        tmp_path,
        "explicit-free",
        lambda handle, case: _trace(handle),
        pricing={"input_per_1m": 1, "output_per_1m": 0},
    )
    free_cost = explicit_free["summary"]["cost"]
    assert free_cost["pricing_configured"] is True
    assert free_cost["output_price_configured"] is True
    assert free_cost["avg"] == 0.0
    assert evaluate_policy(explicit_free, {"max_avg_cost": 0})["status"] == "passed"

    input_only_usage = _run(
        tmp_path,
        "input-usage",
        lambda handle, case: NormalizedTrace(
            trace_id=handle,
            final_output="ok",
            events=(
                TraceEvent(
                    module="LLM",
                    action="answer",
                    duration_ms=1,
                    tokens={"input_tokens": 100, "output_tokens": 0},
                ),
            ),
        ),
        pricing={"input_per_1m": 2},
    )
    assert input_only_usage["summary"]["cost"]["pricing_configured"] is True
    assert evaluate_policy(input_only_usage, {"max_avg_cost": 1})["status"] == "passed"


def test_partial_trial_read_failure_blocks_latency_and_cost_without_padding_trial3(tmp_path):
    doc = _run(
        tmp_path,
        "partial-trial",
        lambda handle, case: (
            _trace(handle) if handle == 1 else (_ for _ in ()).throw(RuntimeError("request failed"))
        ),
        metadata={"trials": 3},
        pricing={"input_per_1m": 1, "output_per_1m": 1},
    )
    record = doc["results"][0]
    assert record["trial_hard_passes"] == [True, False]
    # Only attempted trials are recorded; the unexecuted third trial is not padded.
    assert len(record["trial_metrics"]) == 2
    latency = doc["summary"]["latency"]["agent"]
    assert latency["samples"] == 1
    assert latency["covered_cases"] == 0
    cost = doc["summary"]["cost"]
    assert cost["usage_known"] is False
    assert cost["usage_cases"] == 0
    latency_gate = evaluate_policy(doc, {"max_p95_latency_ms": 10})
    assert latency_gate["status"] == "failed"
    assert latency_gate["checks"][0]["reason"] == "incomplete_samples"
    cost_gate = evaluate_policy(doc, {"max_avg_cost": 1})
    assert cost_gate["status"] == "failed"
    assert cost_gate["checks"][0]["reason"] == "incomplete_samples"
    # Unrelated policy requirements are not failed by missing trace evidence.
    assert evaluate_policy(doc, {"max_soft_warnings": 0})["status"] == "passed"


@pytest.mark.parametrize("fail_position", [1, 2])
def test_tool_error_rate_aggregates_all_trials_for_either_failure_position(tmp_path, fail_position):
    def reader(handle, case):
        return _trace(str(handle), fail=handle == fail_position)

    doc = _run(tmp_path, f"tools-{fail_position}", reader, metadata={"trials": 2})
    tools = doc["summary"]["tools"]
    assert tools["total_calls"] == 2
    assert tools["failed_calls"] == 1
    assert tools["error_rate"] == 0.5
    assert tools["evidence_complete"] is True
    gate = evaluate_policy(doc, {"max_tool_error_rate": 0})
    assert gate["status"] == "failed"
    assert gate["checks"][0]["actual"] == 0.5


def test_legacy_multi_trial_tool_evidence_is_marked_incomplete():
    record = {
        "case": {"case_id": "c1", "scenario": "normal", "suite": "s"},
        "hard_pass": True,
        "soft_warning_count": 0,
        "trial_hard_passes": [True, True],
        "trial_metrics": [
            {"tokens_input": 1, "tokens_output": 1, "event_latency_ms": 1.0, "wall_ms": 2.0},
            {"tokens_input": 1, "tokens_output": 1, "event_latency_ms": 1.0, "wall_ms": 2.0},
        ],
        "trace": {
            "trace_id": "c1",
            "final_output": "ok",
            "events": [
                {
                    "module": "Tool",
                    "action": "search",
                    "status": "ok",
                    "duration_ms": 1.0,
                    "fields": {"span_type": "tool", "tool_name": "search"},
                    "tokens": {},
                }
            ],
        },
        "checks": [],
    }
    summary = summarize_records([record])
    assert summary["tools"]["evidence_complete"] is False
    doc = {"run": {"run_id": "r"}, "summary": summary, "results": [record]}
    gate = evaluate_policy(doc, {"max_tool_error_rate": 1.0})
    assert gate["status"] == "failed"
    assert gate["checks"][0]["reason"] == "incomplete_samples"


def test_invalid_pricing_is_rejected_before_agent_call_or_run_record(tmp_path):
    calls = []

    def call_agent(case, context):
        calls.append(case.case_id)
        return 1

    def read_trace(handle, case):
        return _trace(str(handle))

    adapter = ProjectAdapter(name="cost", call_agent=call_agent, read_trace=read_trace)
    db = tmp_path / "bad.db"
    with ResultStore(db) as store:
        with pytest.raises(ValueError, match="pricing.input_per_1m"):
            EvaluationEngine(adapter, store, pricing={"input_per_1m": -1}).run_suite(
                [_case("p")], suite="s", run_id="badpricing"
            )
        assert calls == []
        assert store.list_runs() == []


def test_invalid_pricing_cli_returns_2_without_agent_call_or_run(tmp_path, capsys):
    agent_file = tmp_path / "agent.py"
    count_file = tmp_path / "calls.txt"
    agent_file.write_text(
        "from pathlib import Path\n"
        f"COUNT = Path({str(count_file)!r})\n"
        "def run(text):\n"
        "    with COUNT.open('a', encoding='utf-8') as handle:\n"
        "        handle.write('call\\n')\n"
        "    return 'ok'\n",
        encoding="utf-8",
    )
    pricing = tmp_path / "pricing.json"
    pricing.write_text(json.dumps({"input_per_1m": -1}), encoding="utf-8")
    db = tmp_path / "cli.db"
    output = tmp_path / "runs"
    code = main(
        [
            "run",
            "--agent",
            f"{agent_file}:run",
            "--task",
            "hello",
            "--pricing",
            str(pricing),
            "--db",
            str(db),
            "--output",
            str(output),
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert "pricing.input_per_1m" in captured.err
    assert not count_file.exists()
    with ResultStore(db) as store:
        assert store.list_runs() == []
    assert not output.exists()

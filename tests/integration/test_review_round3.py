"""Third-review regression tests: worker cleanup, redaction, latency, legacy cost and soft review."""

from __future__ import annotations

import json
import threading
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
from prooftrail.adapters.simple import simple_adapter
from prooftrail.cli import main
from prooftrail.metrics import compare_documents, summarize_records
from prooftrail.models import CheckResult
from prooftrail.policy import evaluate_policy
from prooftrail.report import (
    build_review_queue,
    render_compare,
    render_markdown,
    write_run_artifacts,
)
from prooftrail.trace_diff import first_divergence

MARKER = "ONLY_FAKE_123"


def _case(case_id: str = "case1", metadata=None):
    return EvalCase.from_dict({"id": case_id, "input": "go", "metadata": metadata or {}})


def _reader(i, case):
    return NormalizedTrace(
        trace_id=str(i),
        final_output="ok",
        events=(
            TraceEvent(
                module="LLM",
                action="answer",
                duration_ms=1,
                tokens={"input_tokens": 0, "output_tokens": 1000},
            ),
        ),
    )


def _adapter(read=_reader, check=None, name="probe"):
    return ProjectAdapter(
        name=name,
        call_agent=lambda case, context: context.trial,
        read_trace=read,
        extra_checks=check,
    )


def _run(tmp_path, key, adapter, *, trials=1, pricing=None):
    db = tmp_path / f"{key}.db"
    with ResultStore(db) as store:
        EvaluationEngine(
            adapter,
            store,
            pricing=pricing or {"input_per_1m": 1, "output_per_1m": 1},
            workers=1,
        ).run_suite(
            [_case(metadata={"trials": trials})], suite="probe", run_id=key
        )
    with ResultStore(db) as reopened:
        return reopened.load_document(key)


@pytest.mark.parametrize(
    ("key", "expected_status", "expected_attempts"),
    [
        ("wait_then_ok", "passed", 2),
        ("wait_then_error", "failed", 2),
        ("no_replay", "failed", 1),
    ],
)
def test_idempotent_retry_workers_exit_and_do_not_leak(tmp_path, key, expected_status, expected_attempts):
    releases = threading.Event()
    attempts = []

    def call(case, context):
        attempts.append(threading.current_thread())
        if len(attempts) == 1:
            releases.wait(2)
        elif key == "wait_then_error":
            raise ValueError("synthetic error")
        return context.attempt

    adapter = ProjectAdapter(
        name="retry",
        call_agent=call,
        read_trace=_reader,
        idempotent_retries=key != "no_replay",
    )
    with ResultStore(tmp_path / "trial.db") as store:
        engine = EvaluationEngine(
            adapter, store, workers=1, retries=1, timeout_seconds=0.18
        )
        try:
            document = engine.run_suite([_case("x")], suite="probe", run_id=key)
        finally:
            releases.set()
    for thread in attempts:
        thread.join(timeout=1.0)
    assert len(attempts) == expected_attempts
    assert not any(thread.is_alive() for thread in attempts)
    assert document["status"] == expected_status


def test_exception_marker_is_absent_from_shareable_artifacts(tmp_path):
    messages = {
        "plain": "internal detail " + MARKER,
        "known": "token=" + MARKER,
        "quoted": 'password="test ' + MARKER + '"',
        "json": json.dumps({"token": "fake," + MARKER}),
    }
    for key, message in messages.items():

        def broken(handle, case, msg=message):
            raise RuntimeError(msg)

        document = _run(tmp_path, key, _adapter(broken))
        artifacts = write_run_artifacts(document, tmp_path / key)
        for name in ("report", "html", "review_queue"):
            assert MARKER not in Path(artifacts[name]).read_text(encoding="utf-8"), (key, name)
        queue = build_review_queue(document)
        assert MARKER not in json.dumps(queue, ensure_ascii=False)
        assert MARKER not in json.dumps(document["results"][0]["trial_failures"], ensure_ascii=False)
        # Raw detail remains in the source-of-truth result record for debugging.
        assert MARKER in (document["results"][0]["error"] or "")


@pytest.mark.parametrize(
    "message",
    [
        'password="test ' + MARKER + '"',
        json.dumps({"token": "fake," + MARKER}),
    ],
)
def test_string_output_marker_is_absent_from_html(tmp_path, message):

    def output(handle, case):
        return NormalizedTrace(trace_id="1", final_output=message)

    document = _run(tmp_path, "output", _adapter(output))
    artifacts = write_run_artifacts(document, tmp_path / "out")
    assert MARKER not in Path(artifacts["html"]).read_text(encoding="utf-8")
    assert MARKER not in Path(artifacts["report"]).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "item",
    [
        MARKER,
        "sample " + MARKER,
        {"value": MARKER},
    ],
)
def test_compare_tool_argument_markers_are_absent_from_json_and_markdown(tmp_path, item):
    base_doc = _run(tmp_path, "base", _adapter())
    candidate_doc = json.loads(json.dumps(base_doc))
    for document, arg in ((base_doc, "old"), (candidate_doc, item)):
        event = document["results"][0]["trace"]["events"][0]
        event.update(
            module="Tool",
            action="lookup",
            fields={"tool_args": {"token": arg}},
        )
    comparison = compare_documents(base_doc, candidate_doc)
    assert len(comparison["case_diffs"]) == 1
    assert MARKER not in json.dumps(comparison, ensure_ascii=False)
    assert MARKER not in render_compare(comparison)


def test_compare_keeps_output_change_while_redacting_values(tmp_path):
    first = _run(tmp_path, "first", _adapter())
    second = json.loads(json.dumps(first))
    first["results"][0]["trace"]["final_output"] = {"token": "FAKE_BEFORE"}
    second["results"][0]["trace"]["final_output"] = {"token": "FAKE_AFTER"}
    direct = first_divergence(first["results"][0], second["results"][0])
    assert direct["category"] == "final_output"
    comparison = compare_documents(first, second)
    assert comparison["verdict"] == "unchanged"
    assert len(comparison["case_diffs"]) == 1
    diff = comparison["case_diffs"][0]
    assert diff["output_changed"] is True
    assert diff["first_divergence"]["category"] == "final_output"
    assert diff["output_diff"]
    assert "FAKE_" not in json.dumps(diff["output_diff"])
    dumped = json.dumps(comparison, ensure_ascii=False)
    assert "FAKE_BEFORE" not in dumped
    assert "FAKE_AFTER" not in dumped
    assert "FAKE_" not in render_compare(comparison)


@pytest.mark.parametrize(
    ("key", "values", "expected"),
    [
        ("omitted", {}, "failed"),
        ("zero", {"duration_ms": 0}, "passed"),
        ("measured", {"duration_ms": 10}, "failed"),
    ],
)
def test_simple_adapter_latency_requires_reported_duration(tmp_path, key, values, expected):
    def agent(_):
        return {
            "output": "ok",
            "tokens": {"input_tokens": 1, "output_tokens": 1},
            **values,
        }

    document = _run(tmp_path, key, simple_adapter(key, agent))
    result = evaluate_policy(document, {"max_p95_latency_ms": 0})
    assert result["status"] == expected
    if key == "omitted":
        assert document["summary"]["latency"]["agent"]["samples"] == 0
        assert result["checks"][0]["reason"] == "missing_evidence"
    elif key == "zero":
        assert document["summary"]["latency"]["agent"]["samples"] == 1
        assert document["summary"]["latency"]["agent"]["p95_ms"] == 0.0
    else:
        assert document["summary"]["latency"]["agent"]["p95_ms"] == 10.0
        assert result["checks"][0]["reason"] == "threshold"


def test_mixed_events_without_duration_block_only_latency_after_reload(tmp_path):
    def agent(_):
        return {
            "output": "ok",
            "steps": [
                {
                    "type": "llm",
                    "name": "answer",
                    "output": "ok",
                    "duration_ms": 5,
                    "tokens": {"input_tokens": 10, "output_tokens": 10},
                },
                {"type": "tool", "name": "lookup", "input": "q", "output": "r"},
            ],
        }

    document = _run(
        tmp_path,
        "mixed",
        simple_adapter("mixed", agent),
        pricing={"input_per_1m": 0, "output_per_1m": 0},
    )
    assert document["summary"]["latency"]["agent"]["samples"] == 0
    assert document["summary"]["latency"]["agent"]["covered_cases"] == 0
    latency_gate = evaluate_policy(document, {"max_p95_latency_ms": 1000})
    assert latency_gate["status"] == "failed"
    assert latency_gate["checks"][0]["reason"] == "missing_evidence"
    # Token/tool evidence is unaffected by the missing duration.
    assert document["summary"]["tokens"]["usage_known"] is True
    assert document["summary"]["tools"]["evidence_complete"] is True
    assert evaluate_policy(
        document, {"max_avg_cost": 0, "max_tool_error_rate": 0}
    )["status"] == "passed"


def test_legacy_cost_report_without_direction_evidence_is_blocked_with_guidance(tmp_path):
    document = _run(tmp_path, "legacy", _adapter(), pricing={"input_per_1m": 1})
    legacy = json.loads(json.dumps(document))
    legacy["summary"]["cost"] = {
        "total": 0.0,
        "avg": 0.0,
        "currency": "USD",
        "estimated": True,
        "pricing_configured": True,
        "pricing_source": "configured",
        "usage_known": True,
        "usage_cases": 1,
    }
    result = evaluate_policy(legacy, {"max_avg_cost": 0})
    assert result["status"] == "failed"
    check = result["checks"][0]
    assert check["reason"] == "missing_pricing"
    assert "legacy" in check["message"].lower()
    assert "prooftrail report" in check["message"]

    recalculated = summarize_records(legacy["results"], pricing={"input_per_1m": 1})
    assert recalculated["cost"]["output_price_configured"] is False
    recalculated_doc = {**legacy, "summary": recalculated}
    assert evaluate_policy(recalculated_doc, {"max_avg_cost": 0})["status"] == "failed"

    explicit_free = summarize_records(
        legacy["results"], pricing={"input_per_1m": 1, "output_per_1m": 0}
    )
    assert evaluate_policy({**legacy, "summary": explicit_free}, {"max_avg_cost": 0})["status"] == "passed"

    results_path = tmp_path / "legacy.json"
    results_path.write_text(json.dumps(legacy, ensure_ascii=False), encoding="utf-8")
    policy_path = tmp_path / "cap.json"
    policy_path.write_text(json.dumps({"max_avg_cost": 0}), encoding="utf-8")
    assert main(["gate", "--results", str(results_path), "--policy", str(policy_path)]) == 1
    assert (
        main(
            [
                "gate",
                "--results",
                str(results_path),
                "--baseline",
                str(results_path),
                "--require-same-dataset",
                "--policy",
                str(policy_path),
            ]
        )
        == 1
    )


@pytest.mark.parametrize("soft_fail_position", [1, 2])
def test_soft_warning_in_second_trial_enters_review_queue_and_markdown(tmp_path, soft_fail_position):
    def check(case, trace):
        return [
            CheckResult(
                layer="quality",
                name="soft_check",
                level="soft",
                passed=int(trace.trace_id) != soft_fail_position,
                message="soft rule failed",
            )
        ]

    document = _run(tmp_path, f"soft-{soft_fail_position}", _adapter(check=check), trials=2)
    rows = build_review_queue(document)
    assert len(rows) == 1
    assert rows[0]["case_id"] == "case1"
    assert rows[0]["trial_failures"][0]["trial"] == soft_fail_position
    text = (
        render_markdown(document)
        .split("## Soft / review candidates")[-1]
        .split("## Suspected modules")[0]
    )
    assert "case1" in text
    assert "quality/soft_check" in text
    assert f"第 {soft_fail_position} 次试验" in text


def test_both_trials_failing_same_soft_rule_enter_queue_once(tmp_path):
    def check(case, trace):
        return [CheckResult(layer="quality", name="soft_check", level="soft", passed=False)]

    document = _run(tmp_path, "soft-both", _adapter(check=check), trials=2)
    rows = build_review_queue(document)
    assert len(rows) == 1
    assert document["summary"]["soft_warning_total"] == 1
    text = render_markdown(document)
    section = text.split("## Soft / review candidates")[-1].split("## Suspected modules")[0]
    assert section.count("case1") == 1
    assert "第 1、2 次试验" in section

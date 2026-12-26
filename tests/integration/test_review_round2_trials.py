"""Second-review items 3 and 4: later-trial evidence, soft warnings and safe text."""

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
from prooftrail.html_report import render_html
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

MARKER = "FAKE_MARKER_123"


def _trace(trace_id: str, *, output_tokens: int = 1000, output=None, fail: bool = False) -> NormalizedTrace:
    return NormalizedTrace(
        trace_id=trace_id,
        final_output="ok" if output is None else output,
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
        ).run_suite(
            [EvalCase(case_id="x", input="go", metadata=metadata or {})],
            suite="s",
            run_id=name,
        )
    with ResultStore(db) as reopened:
        return reopened.load_document(name)


def test_check_phase_exception_is_recorded_on_that_trial_and_keeps_evidence(tmp_path):
    calls = []

    def reader(handle, case):
        return _trace(str(handle))

    def flaky_check(case, trace):
        if trace.trace_id == "2":
            raise RuntimeError(f"check failed with token={MARKER}")
        return []

    adapter = ProjectAdapter(
        name="X",
        call_agent=lambda case, context: calls.append(context.trial) or context.trial,
        read_trace=reader,
        extra_checks=flaky_check,
    )
    with ResultStore(tmp_path / "check.db") as store:
        document = EvaluationEngine(adapter, store, workers=1).run_suite(
            [EvalCase.from_dict({"id": "x", "input": "go", "metadata": {"trials": 3}})],
            suite="s",
            run_id="check-raise",
        )
    record = document["results"][0]
    assert document["status"] == "failed"
    assert document["hard_failures"] == 1
    assert calls == [1, 2]  # trial 3 was never started; the agent was not replayed
    assert record["traces_count"] == 2
    assert record["trial_hard_passes"] == [True, False]
    assert record["case"]["case_id"] == "x"  # record identity intact
    assert record["trace"]["trace_id"] == "1"
    failures = record["trial_failures"]
    assert len(failures) == 1
    assert failures[0]["trial"] == 2
    assert failures[0]["stage"] == "checks"
    assert failures[0]["level"] == "hard"
    assert MARKER not in failures[0]["message"]
    assert any(
        not check["passed"] and check["name"] == "check_error" for check in record["checks"]
    )


@pytest.mark.parametrize("soft_fail_trial", [1, 2])
def test_soft_warnings_cover_all_trials_deduplicate_and_are_order_independent(tmp_path, soft_fail_trial):
    def reader(handle, case):
        return _trace(str(handle))

    def soft_check(case, trace):
        passed = trace.trace_id != str(soft_fail_trial)
        return [
            CheckResult(
                layer="quality",
                name="soft_check",
                level="soft",
                passed=passed,
                message="soft rule failed",
            )
        ]

    doc = _run(tmp_path, f"soft-{soft_fail_trial}", reader, metadata={"trials": 2}, extra=soft_check)
    record = doc["results"][0]
    assert record["hard_pass"] is True
    assert doc["status"] == "passed"
    assert record["soft_warning_count"] == 1
    assert doc["summary"]["soft_warning_total"] == 1
    assert any(
        item["trial"] == soft_fail_trial and item["check"] == "soft_check"
        for item in record["trial_failures"]
    )
    gate = evaluate_policy(doc, {"max_soft_warnings": 0})
    assert gate["status"] == "failed"
    # Top-level checks retain their first-trial semantics.
    top_soft = [check for check in record["checks"] if check["name"] == "soft_check"]
    assert len(top_soft) == 1
    assert top_soft[0]["passed"] is (soft_fail_trial != 1)

    # Both trials failing the same rule is still one warning per case/rule.
    always_fail = _run(
        tmp_path,
        f"soft-both-{soft_fail_trial}",
        reader,
        metadata={"trials": 2},
        extra=lambda case, trace: [
            CheckResult(layer="quality", name="soft_check", level="soft", passed=False)
        ],
    )
    assert always_fail["summary"]["soft_warning_total"] == 1
    assert evaluate_policy(always_fail, {"max_soft_warnings": 0})["status"] == "failed"


def test_review_queue_has_sanitized_trial_summary_for_second_trial_state_failure(tmp_path):
    doc = _run(
        tmp_path,
        "state2",
        lambda handle, case: _trace(str(handle)),
        metadata={"trials": 2, "final_state": {"done": True}},
        state=lambda handle, case: {"done": handle == 1},
    )
    queue = build_review_queue(doc)
    assert len(queue) == 1
    row = queue[0]
    assert row["failed_checks"] == []
    assert row["auto_result"] == "hard_failure"
    assert any(
        item["trial"] == 2 and item["check"] == "final_state:done"
        for item in row["trial_failures"]
    )
    assert "第 2 次" in row["trial_failure_summary"] or "trial 2" in row["trial_failure_summary"].lower()
    json.dumps(row, ensure_ascii=False)


def test_marker_in_adapter_exception_and_outputs_is_absent_from_reports(tmp_path):
    def broken_reader(handle, case):
        if handle == 2:
            raise RuntimeError(f"request failed with token={MARKER}")
        return _trace(str(handle))

    doc = _run(
        tmp_path,
        "marker",
        broken_reader,
        metadata={"trials": 3},
        pricing={"input_per_1m": 1, "output_per_1m": 1},
    )
    record = doc["results"][0]
    assert MARKER not in json.dumps(record["trial_failures"], ensure_ascii=False)
    assert MARKER not in render_markdown(doc)
    assert MARKER not in render_html(doc)
    artifacts = write_run_artifacts(doc, tmp_path / "out")
    assert MARKER not in Path(artifacts["report"]).read_text(encoding="utf-8")
    assert MARKER not in Path(artifacts["html"]).read_text(encoding="utf-8")
    assert MARKER not in Path(artifacts["review_queue"]).read_text(encoding="utf-8")

    # Structured output with a nested token key must not leak through HTML output
    # or the new divergence diagnostics.
    output_doc = _run(
        tmp_path,
        "output-marker",
        lambda handle, case: _trace(
            str(handle), output={"meta": {"token": MARKER}, "answer": "ok"}
        ),
    )
    assert MARKER not in render_html(output_doc)
    assert MARKER not in render_markdown(output_doc)
    divergence = first_divergence(
        {"trace": {"final_output": "ok"}},
        {"trace": {"final_output": {"meta": {"token": MARKER}}}},
    )
    assert divergence["category"] == "final_output"
    assert MARKER not in json.dumps(divergence, ensure_ascii=False)

    failed_check_doc = _run(
        tmp_path,
        "check-marker",
        lambda handle, case: _trace(str(handle), output={"meta": {"token": MARKER}}),
        extra=lambda case, trace: [
            CheckResult(
                layer="quality",
                name="leak",
                level="hard",
                passed=False,
                actual=f"token={MARKER}",
                message=f"upstream error token={MARKER}",
            )
        ],
    )
    queue = build_review_queue(failed_check_doc)
    assert MARKER not in json.dumps(queue, ensure_ascii=False)
    assert MARKER not in render_markdown(failed_check_doc)
    assert MARKER not in render_html(failed_check_doc)


def test_compare_report_redacts_structured_outputs_and_arguments(tmp_path):
    def record(case_id, output, tool_args):
        return {
            "case": {"case_id": case_id, "scenario": "normal", "suite": "s"},
            "hard_pass": True,
            "soft_warning_count": 0,
            "trial_hard_passes": [True],
            "trace": {
                "trace_id": case_id,
                "final_output": output,
                "events": [
                    {
                        "module": "Tool",
                        "action": "query_order",
                        "status": "ok",
                        "duration_ms": 1,
                        "fields": {
                            "span_type": "tool",
                            "tool_name": "query_order",
                            "tool_input": {"order_id": tool_args},
                        },
                        "tokens": {},
                    }
                ],
            },
            "checks": [],
            "metadata": {},
            "wall_ms": 1.0,
        }

    base_record = record("c1", "ok", "A")
    cand_record = record("c1", {"token": MARKER}, "B")
    comparison = compare_documents(
        {"run": {"run_id": "b"}, "summary": summarize_records([base_record]), "results": [base_record]},
        {"run": {"run_id": "c"}, "summary": summarize_records([cand_record]), "results": [cand_record]},
    )
    assert comparison["verdict"] == "unchanged"
    assert MARKER not in json.dumps(comparison["case_diffs"], ensure_ascii=False)
    text = render_compare(comparison)
    assert MARKER not in text
    assert "首个可见差异" in text


@pytest.mark.parametrize("count", [0, 1, 2])
def test_trial_evidence_survives_storage_without_guessing_repeated_calls(tmp_path, count):
    def reader(handle, case):
        calls = count if handle == 2 else 1
        return NormalizedTrace(
            trace_id=str(handle), final_output="ok",
            events=tuple(TraceEvent(
                module="Tool", action="refund", status="ok", duration_ms=1,
                fields={"tool_input": {"order": {"amount": MARKER if handle == 2 else 299}}},
            ) for _ in range(calls)),
        )

    metadata = {"trials": 3, "tool_behavior": {"tool_args": [
        {"tool": "refund", "args": {"order": {"amount": 299}}}
    ]}}
    base = _run(tmp_path, "base", lambda handle, case: reader(1, case), metadata=metadata)
    new = _run(tmp_path, "new", reader, metadata=metadata)
    record = new["results"][0]
    assert record["trial_hard_passes"] == [True, False, True]
    failure = next(row for row in record["trial_failures"] if row["check"] == "tool_args")
    assert failure["trial"] == 2
    hint = failure["evidence"]
    assert hint["tool"] == "refund"
    assert MARKER not in json.dumps(hint)
    text = render_compare(compare_documents(base, new))
    assert MARKER not in text
    if count == 1:
        assert hint["path"] == ["order", "amount"]
        assert "第 1 次工具调用 refund" in text and "order.amount" in text
    else:
        assert "position" not in hint
        assert ("无法唯一定位" if count else "未调用") in text

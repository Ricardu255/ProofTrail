"""Phase C2: first visible divergence between baseline and candidate traces."""

from __future__ import annotations

import json

from prooftrail.metrics import compare_documents, summarize_records
from prooftrail.report import render_compare
from prooftrail.trace_diff import first_divergence


def _tool(name: str, input_value=None, *, ok: bool = True, status: str | None = None, error=None, duration=10.0):
    fields = {"span_type": "tool", "tool_name": name}
    if input_value is not None:
        fields["tool_input"] = input_value
    return {
        "module": "Tool",
        "action": name,
        "status": status if status is not None else ("ok" if ok else "error"),
        "duration_ms": duration,
        "error": error,
        "fields": fields,
        "tokens": {},
    }


def _record(
    case_id: str = "c1",
    *,
    events=None,
    output="done",
    state=None,
    passed=True,
    trials=None,
    output_events=False,
):
    trace = {
        "trace_id": case_id,
        "final_output": output,
        "events": events or [],
        "fields": {},
    }
    if output_events:
        trace["events"] = trace["events"] or []
    record = {
        "case": {"case_id": case_id, "scenario": "normal", "suite": "s"},
        "hard_pass": passed,
        "soft_warning_count": 0,
        "trial_hard_passes": trials or [passed],
        "trace": trace,
        "traces_count": len(trials) if trials else 1,
        "checks": [],
        "metadata": {},
        "wall_ms": 5.0,
    }
    if state is not None:
        record["state"] = state
    return record


def _doc(run_id, records):
    return {"run": {"run_id": run_id}, "summary": summarize_records(records), "results": records}


def test_tool_name_change_is_reported_at_the_step():
    baseline = _record(
        events=[
            _tool("get_order", {"order_id": "SO1014"}),
            _tool("get_refund_policy", {"category": "electronics"}),
            _tool("escalate_ticket", {"order_id": "SO1014", "reason": "too old"}),
        ]
    )
    candidate = _record(
        events=[
            _tool("get_order", {"order_id": "SO1014"}),
            _tool("get_refund_policy", {"category": "electronics"}),
            _tool("process_refund", {"order_id": "SO1014", "amount": 159}),
        ]
    )
    diff = first_divergence(baseline, candidate)
    assert diff["category"] == "tool_name"
    assert diff["step"] == 3
    assert diff["baseline"] == "escalate_ticket"
    assert diff["candidate"] == "process_refund"
    assert diff["trial"] == 1
    assert diff["evidence_scope"] == "single_trial"


def test_inserted_tool_does_not_cascade_into_later_steps():
    baseline = _record(events=[_tool("plan_a"), _tool("query_order", {"order_id": "A1"}), _tool("final")])
    candidate = _record(
        events=[
            _tool("plan_a"),
            _tool("extra_lookup", {"order_id": "A1"}),
            _tool("query_order", {"order_id": "A1"}),
            _tool("final"),
        ]
    )
    diff = first_divergence(baseline, candidate)
    assert diff["category"] == "tool_added"
    assert diff["step"] == 2
    assert diff["candidate"] == "extra_lookup"
    assert diff["baseline_step"] is None or diff["baseline_step"] == 2
    assert diff["candidate_step"] == 2


def test_removed_tool_is_reported_once():
    baseline = _record(
        events=[
            _tool("plan_a"),
            _tool("query_order", {"order_id": "A1"}),
            _tool("final"),
        ]
    )
    candidate = _record(events=[_tool("plan_a"), _tool("final")])
    diff = first_divergence(baseline, candidate)
    assert diff["category"] == "tool_removed"
    assert diff["step"] == 2
    assert diff["baseline"] == "query_order"
    assert diff["baseline_step"] == 2
    assert diff["candidate_step"] is None


def test_duplicate_calls_insertion_and_ambiguous_order():
    baseline = _record(events=[_tool("plan_a"), _tool("query_order"), _tool("final")])
    duplicated = _record(
        events=[_tool("plan_a"), _tool("query_order"), _tool("query_order"), _tool("final")]
    )
    added = first_divergence(baseline, duplicated)
    assert added["category"] == "tool_added"
    assert added["step"] == 3
    assert added["candidate"] == "query_order"

    reordered_baseline = _record(
        events=[_tool("plan_a"), _tool("plan_a"), _tool("final")]
    )
    reordered_candidate = _record(
        events=[_tool("plan_a"), _tool("final"), _tool("plan_a")]
    )
    # [plan_a, plan_a, final] vs [plan_a, final, plan_a] is ambiguous between
    # removal and reordering; only report the first observed position without
    # inventing a cause.
    ambiguous = first_divergence(reordered_baseline, reordered_candidate)
    assert ambiguous["category"] == "tool_sequence"
    assert ambiguous["step"] == 2
    assert ambiguous["baseline"] == "plan_a"
    assert ambiguous["candidate"] == "final"

    # A plain reorder that can be explained by a single insertion is reported
    # as an insertion without cascading the later steps.
    reordered = _record(
        events=[_tool("query_order"), _tool("plan_a"), _tool("query_order"), _tool("final")]
    )
    insertion = first_divergence(baseline, reordered)
    assert insertion["category"] == "tool_added"
    assert insertion["step"] == 1
    assert insertion["candidate"] == "query_order"


def test_argument_change_reports_field_path_without_raw_values():
    baseline = _record(
        events=[_tool("query_order", {"order_id": "A1001", "amount": 100})]
    )
    candidate = _record(
        events=[_tool("query_order", {"order_id": "A1002", "amount": 100})]
    )
    diff = first_divergence(baseline, candidate)
    assert diff["category"] == "tool_args"
    assert diff["step"] == 1
    assert diff["changed_paths"] == ["order_id"]
    assert diff["tool"] == "query_order"
    dumped = json.dumps(diff, ensure_ascii=False)
    assert "A1001" not in dumped
    assert "A1002" not in dumped
    assert "order_id" in diff["baseline"]
    assert "order_id" in diff["candidate"]


def test_volatile_noise_and_duration_changes_are_ignored():
    baseline = _record(
        events=[
            _tool(
                "query_order",
                {"order_id": "A1", "span_id": "span-a", "response_id": "r-1", "timestamp": 1},
                duration=10.0,
            )
        ]
    )
    candidate = _record(
        events=[
            _tool(
                "query_order",
                {"order_id": "A1", "span_id": "span-b", "response_id": "r-2", "timestamp": 2},
                duration=999.0,
            )
        ]
    )
    diff = first_divergence(baseline, candidate)
    assert diff["category"] == "no_visible_divergence"
    assert diff["step"] is None


def test_execution_status_change_precedes_arguments():
    baseline = _record(events=[_tool("query_order", {"order_id": "A1"})])
    candidate = _record(
        events=[_tool("query_order", {"order_id": "A2"}, ok=False, status="error", error="upstream timeout")]
    )
    diff = first_divergence(baseline, candidate)
    assert diff["category"] == "tool_args"

    status_only = _record(
        events=[_tool("query_order", {"order_id": "A1"}, ok=False, status="error", error="upstream timeout")]
    )
    status_diff = first_divergence(baseline, status_only)
    assert status_diff["category"] == "tool_status"
    assert status_diff["step"] == 1
    assert "ok" in status_diff["baseline"]
    assert "error" in status_diff["candidate"] or "upstream timeout" in status_diff["candidate"]


def test_final_state_is_checked_before_final_output():
    baseline = _record(events=[_tool("process_refund", {"order_id": "A1"})], output="old", state={"refunds": []})
    candidate = _record(
        events=[_tool("process_refund", {"order_id": "A1"})], output="new", state={"refunds": ["r1"]}
    )
    diff = first_divergence(baseline, candidate)
    assert diff["category"] == "final_state"
    assert diff["changed_paths"] == ["refunds"]
    assert diff["step"] is None

    same_state = _record(
        events=[_tool("process_refund", {"order_id": "A1"})], output="new", state={"refunds": []}
    )
    output_diff = first_divergence(baseline, same_state)
    assert output_diff["category"] == "final_output"
    assert "old" not in json.dumps(output_diff)
    assert "new" not in json.dumps(output_diff)
    assert "value hidden" in output_diff["baseline"]


def test_missing_trace_and_identical_trace_are_different():
    identical = _record(events=[_tool("plan_a")])
    assert first_divergence(identical, identical)["category"] == "no_visible_divergence"

    missing = _record(events=[_tool("plan_a")])
    missing["trace"] = None
    missing["traces_count"] = 0
    diff = first_divergence(identical, missing)
    assert diff["category"] == "insufficient_evidence"
    assert "candidate" in diff["reason"].lower()


def test_first_trial_only_evidence_never_explains_later_trial_failure():
    baseline = _record(events=[_tool("plan_a")], trials=[True, True])
    candidate = _record(events=[_tool("plan_a")], trials=[True, False])
    diff = first_divergence(baseline, candidate)
    assert diff["category"] == "insufficient_evidence"
    assert diff["trial"] == 1
    assert diff["evidence_scope"] == "first_trial_only"
    assert "first trial" in diff["reason"].lower() or "第 1 次试验" in diff["reason"]

    changed_first = _record(events=[_tool("other_tool")], trials=[True, False])
    visible = first_divergence(baseline, changed_first)
    assert visible["category"] == "tool_name"
    assert visible["trial"] == 1
    assert visible["evidence_scope"] == "first_trial_only"


def test_compare_documents_embeds_first_divergence_without_changing_verdict():
    baseline = _record(
        events=[_tool("get_order", {"order_id": "SO1"}), _tool("escalate_ticket", {"order_id": "SO1"})]
    )
    candidate = _record(
        events=[_tool("get_order", {"order_id": "SO1"}), _tool("process_refund", {"order_id": "SO1"})],
        passed=False,
    )
    comparison = compare_documents(_doc("base", [baseline]), _doc("cand", [candidate]))
    assert comparison["verdict"] == "regressed"
    diff = comparison["case_diffs"][0]
    assert diff["first_divergence"]["category"] == "tool_name"
    assert diff["first_divergence"]["step"] == 2
    text = render_compare(comparison)
    assert "首个可见差异" in text
    assert "escalate_ticket → process_refund" in text or "escalate_ticket" in text and "process_refund" in text
    json.dumps(comparison, ensure_ascii=False)

    # A state-only change is included in case_diffs with a state divergence,
    # but it does not turn an otherwise unchanged comparison into "regressed".
    baseline_state = _record(events=[_tool("get_order")], state={"done": True})
    candidate_state = _record(events=[_tool("get_order")], state={"done": False})
    state_comparison = compare_documents(
        _doc("base2", [baseline_state]), _doc("cand2", [candidate_state])
    )
    assert state_comparison["verdict"] == "unchanged"
    state_diff = state_comparison["case_diffs"][0]
    assert state_diff["first_divergence"]["category"] == "final_state"
    assert state_diff["state_changed"] is True


def test_latency_only_change_is_ignored_by_trace_diagnostics():
    baseline = _record(
        events=[_tool("query_order", {"order_id": "A1"}, duration=10.0)]
    )
    candidate = _record(
        events=[_tool("query_order", {"order_id": "A1"}, duration=900.0)]
    )
    assert (
        first_divergence(baseline, candidate)["category"] == "no_visible_divergence"
    )
    comparison = compare_documents(_doc("base", [baseline]), _doc("cand", [candidate]))
    # The aggregate latency metric changes, so the comparison still reports the
    # performance regression; the trace diagnostic ignores duration noise and
    # does not invent a visible case difference.
    assert comparison["metric_deltas"]["p95_latency_ms"] > 0
    assert comparison["verdict"] == "regressed"
    assert comparison["case_diffs"] == []


def test_argument_only_change_through_compare_never_leaks_raw_values():
    baseline = _record(events=[_tool("query_order", {"order_id": "SECRET-A1"})])
    candidate = _record(events=[_tool("query_order", {"order_id": "SECRET-A2"})])
    comparison = compare_documents(_doc("base", [baseline]), _doc("cand", [candidate]))
    assert comparison["verdict"] == "unchanged"
    diff = comparison["case_diffs"][0]
    assert diff["tools_changed"] is True
    divergence = diff["first_divergence"]
    assert divergence["category"] == "tool_args"
    assert divergence["changed_paths"] == ["order_id"]
    assert "SECRET-A1" not in json.dumps(divergence)
    assert "SECRET-A2" not in json.dumps(divergence)
    text = render_compare(comparison)
    assert "首个可见差异" in text
    assert "SECRET-A1" not in text.split("## 用例差异详情")[-1]

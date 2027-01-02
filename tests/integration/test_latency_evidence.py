"""Single-case max_latency_ms must distinguish missing evidence from an overrun."""

from __future__ import annotations

from prooftrail import (
    EvalCase,
    EvaluationEngine,
    ResultStore,
    simple_adapter,
    validate_cases,
)
from prooftrail.report import render_markdown

LIMIT = 10
STEPS = {
    "empty": [],
    "missing_all": [{"name": "a"}],
    "partial_5ms": [{"duration_ms": 5}, {"name": "b"}],
    "explicit_zero": [{"duration_ms": 0}],
    "exact_10ms": [{"duration_ms": 10}],
    "exact_sum_10ms": [{"duration_ms": 4}, {"duration_ms": 6}],
    "over_11ms": [{"duration_ms": 11}],
    "sum_over_10_01ms": [{"duration_ms": 5}, {"duration_ms": 5.01}],
    "flag_false_with_5ms": [{"duration_ms": 5, "duration_known": False}],
    "unknown_over_11ms": [{"duration_ms": 11, "duration_known": False}],
    "partial_over_11ms": [{"duration_ms": 11}, {"name": "b"}],
    "partial_zero_plus_missing": [{"duration_ms": 0}, {"name": "b"}],
}
EXPECTED = {
    "empty": (False, None, "no event durations reported"),
    "missing_all": (False, None, "1/1 event(s) missing duration"),
    "partial_5ms": (False, 5.0, "1/2 event(s) missing duration"),
    "explicit_zero": (True, 0.0, "event latency 0ms / limit 10ms"),
    "exact_10ms": (True, 10.0, "event latency 10ms / limit 10ms"),
    "exact_sum_10ms": (True, 10.0, "event latency 10ms / limit 10ms"),
    "over_11ms": (False, 11.0, "event latency 11ms / limit 10ms"),
    "sum_over_10_01ms": (False, 10.01, "event latency 10.01ms / limit 10ms"),
    "flag_false_with_5ms": (False, None, "1/1 event(s) missing duration"),
    "unknown_over_11ms": (False, None, "1/1 event(s) missing duration"),
    "partial_over_11ms": (False, 11.0, "event latency 11ms / limit 10ms"),
    "partial_zero_plus_missing": (False, 0.0, "1/2 event(s) missing duration"),
}


def _agent(text: str) -> dict[str, object]:
    return {"output": "ok", "steps": STEPS[text]}


def _cases() -> list[EvalCase]:
    return [
        EvalCase(
            case_id=name,
            input=name,
            metadata={"system_constraints": {"max_latency_ms": LIMIT}},
        )
        for name in STEPS
    ]


def test_single_case_latency_distinguishes_missing_evidence_from_overrun(tmp_path):
    adapter = simple_adapter("agent", _agent, keyword_gate=False)
    with ResultStore(tmp_path / "eval.db") as store:
        document = EvaluationEngine(adapter, store).run_suite(
            _cases(), suite="latency", run_id="latency"
        )

    assert document["run"]["status"] == "failed"
    assert document["run"]["hard_failures"] == 9
    by_id = {row["case"]["case_id"]: row for row in document["results"]}
    for case_id, (passed, actual, message_part) in EXPECTED.items():
        record = by_id[case_id]
        check = next(
            item for item in record["checks"]
            if item["layer"] == "behavior" and item["name"] == "max_latency_ms"
        )
        assert check["passed"] is passed
        assert check["actual"] == actual
        assert message_part in check["message"]
        if "incomplete" in message_part:
            assert "event latency" not in check["message"]
        assert record["hard_pass"] is passed
        if not passed:
            failure = next(
                item for item in record["trial_failures"] if item["check"] == "max_latency_ms"
            )
            assert failure["message"] == check["message"]

    markdown = render_markdown(document)
    assert "latency evidence incomplete" in markdown
    assert "no event durations reported" in markdown
    assert "1/2 event(s) missing duration" in markdown
    assert "event latency 11ms / limit 10ms" in markdown
    assert "event latency 10.01ms / limit 10ms" in markdown
    for case_id in ("explicit_zero", "exact_10ms", "exact_sum_10ms"):
        assert f"- `{case_id}`" not in markdown
    for case_id in (
        "empty",
        "missing_all",
        "partial_5ms",
        "over_11ms",
        "sum_over_10_01ms",
        "flag_false_with_5ms",
        "unknown_over_11ms",
        "partial_over_11ms",
        "partial_zero_plus_missing",
    ):
        assert f"- `{case_id}`" in markdown


def test_latency_constraint_still_validates_with_empty_trace():
    assert validate_cases(_cases()) == []

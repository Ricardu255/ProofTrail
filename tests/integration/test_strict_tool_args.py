"""Integration: strict tool argument types flow from metadata into failure hints."""

from __future__ import annotations

from prooftrail import (
    EvalCase,
    EvaluationEngine,
    NormalizedTrace,
    ProjectAdapter,
    ResultStore,
    TraceEvent,
)


def _adapter(raw_args: object) -> ProjectAdapter:
    def call_agent(case, context):
        return "handle"

    def read_trace(handle, case):
        return NormalizedTrace(
            trace_id=handle,
            final_output="ok",
            events=(
                TraceEvent(
                    module="Tool",
                    action="submit",
                    fields={"span_type": "tool", "tool_input": raw_args},
                ),
            ),
        )

    return ProjectAdapter("strict-args", call_agent, read_trace)


def test_engine_trial_failure_hint_uses_strict_arg_types(tmp_path):
    case = EvalCase(
        "strict",
        metadata={
            "tool_behavior": {
                "strict_arg_types": True,
                "tool_args": [
                    {"tool": "submit", "args": {"payload": {"flag": True}}}
                ],
            }
        },
    )
    with ResultStore(tmp_path / "eval.db") as store:
        document = EvaluationEngine(
            _adapter({"payload": {"flag": 1}}), store
        ).run_suite([case], suite="strict")
    record = document["results"][0]
    assert record["hard_pass"] is False
    failure = next(
        item for item in record["trial_failures"] if item["check"] == "tool_args"
    )
    assert failure["evidence"] == {
        "tool": "submit",
        "source": "tool_args",
        "position": 1,
        "kind": "argument_mismatch",
        "path": ["payload", "flag"],
    }


def test_engine_legacy_mode_keeps_boolean_number_compatibility(tmp_path):
    case = EvalCase(
        "legacy",
        metadata={
            "tool_behavior": {
                "tool_args": [{"tool": "submit", "args": {"flag": True}}],
            }
        },
    )
    with ResultStore(tmp_path / "eval.db") as store:
        document = EvaluationEngine(
            _adapter({"flag": 1}), store
        ).run_suite([case], suite="legacy")
    record = document["results"][0]
    assert record["hard_pass"] is True
    assert record["trial_failures"] == []


def test_engine_strict_arg_types_handles_json_string_tool_input(tmp_path):
    def call_agent(case, context):
        return case.input

    def read_trace(handle, case):
        return NormalizedTrace(
            trace_id=str(handle),
            final_output="ok",
            events=(
                TraceEvent(
                    module="Tool",
                    action="submit",
                    fields={"span_type": "tool", "tool_input": handle},
                ),
            ),
        )

    adapter = ProjectAdapter("json-args", call_agent, read_trace)
    cases = [
        EvalCase(
            "json-bad",
            input='{"flag": 1}',
            metadata={
                "tool_behavior": {
                    "strict_arg_types": True,
                    "tool_args": [{"tool": "submit", "args": {"flag": True}}],
                }
            },
        ),
        EvalCase(
            "json-good",
            input='{"flag": true}',
            metadata={
                "tool_behavior": {
                    "strict_arg_types": True,
                    "tool_args": [{"tool": "submit", "args": {"flag": True}}],
                }
            },
        ),
    ]
    with ResultStore(tmp_path / "eval.db") as store:
        document = EvaluationEngine(adapter, store).run_suite(cases, suite="json")
    by_id = {row["case"]["case_id"]: row for row in document["results"]}
    assert by_id["json-bad"]["hard_pass"] is False
    assert by_id["json-good"]["hard_pass"] is True
    failure = next(
        item
        for item in by_id["json-bad"]["trial_failures"]
        if item["check"] == "tool_args"
    )
    assert failure["evidence"]["path"] == ["flag"]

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


def _adapter(raw_args: dict[str, object]) -> ProjectAdapter:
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

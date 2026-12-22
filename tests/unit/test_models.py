import pytest

from prooftrail.models import (
    CheckResult,
    EvalCase,
    NormalizedTrace,
    ProjectAdapter,
    Rule,
    TraceEvent,
    to_jsonable,
)


def test_eval_case_from_dict_accepts_task_alias_and_metadata():
    case = EvalCase.from_dict({"id": " c1 ", "task": "do it", "expected": {"k": 1}, "scenario": "s"})
    assert case.case_id == "c1"
    assert case.input == "do it"
    assert case.scenario == "s"
    assert case.expected == {"k": 1}


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"id": ""},
        {"id": "x", "expected": []},
        {"id": "x", "metadata": "bad"},
        "not-a-mapping",
    ],
)
def test_eval_case_from_dict_rejects_invalid(raw):
    with pytest.raises(ValueError):
        EvalCase.from_dict(raw)


def test_rule_validation():
    with pytest.raises(ValueError):
        Rule(name="", actual="final_output")
    with pytest.raises(ValueError):
        Rule(name="x", actual="final_output", operator="unknown")
    with pytest.raises(ValueError):
        Rule(name="x", actual="final_output", expected="a", value="b")
    rule = Rule(name="x", actual="final_output")
    assert rule.dimension == "correctness"


def test_trace_event_tool_and_status_properties():
    tool = TraceEvent(module="Tool", action="search")
    assert tool.is_tool
    assert tool.tool_name == "search"
    assert tool.succeeded

    tagged = TraceEvent(module="Custom", action="x", fields={"span_type": "tool", "tool_name": " calc "})
    assert tagged.is_tool
    assert tagged.tool_name == "calc"

    failed = TraceEvent(module="LLM", action="answer", status="error", error="boom")
    assert not failed.succeeded
    assert not failed.is_tool


def test_check_result_score_and_validation():
    check = CheckResult(layer="structure", level="hard", name="n", passed=True)
    assert check.effective_score == 1.0
    soft = CheckResult(layer="structure", level="soft", name="n", passed=False, score=0.25)
    assert soft.effective_score == 0.25
    with pytest.raises(ValueError):
        CheckResult(layer="x", level="fatal", name="n", passed=False)


def test_to_jsonable_handles_nested_dataclasses():
    trace = NormalizedTrace(
        trace_id="t1",
        final_output={"a": 1},
        events=(TraceEvent(module="Tool", action="x", fields={"span_type": "tool"}),),
    )
    data = to_jsonable(trace)
    assert data["trace_id"] == "t1"
    assert data["events"][0]["fields"]["span_type"] == "tool"


def test_project_adapter_validation():
    with pytest.raises(ValueError):
        ProjectAdapter(name="", call_agent=lambda c, x: None, read_trace=lambda h, c: None)
    with pytest.raises(TypeError):
        ProjectAdapter(name="x", call_agent=None, read_trace=lambda h, c: None)
    with pytest.raises(ValueError):
        ProjectAdapter(
            name="x",
            call_agent=lambda c, x: None,
            read_trace=lambda h, c: None,
            max_concurrency=0,
        )

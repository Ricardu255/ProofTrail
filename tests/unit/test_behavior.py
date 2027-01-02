import pytest

from prooftrail.behavior import behavior_checks, feedback_checks, tool_behavior_checks
from prooftrail.models import EvalCase, NormalizedTrace, TraceEvent


def _tool(name, ok=True, duration=10.0, module="Tool"):
    return TraceEvent(
        module=module,
        action=name,
        status="ok" if ok else "error",
        duration_ms=duration,
        error=None if ok else "failed",
        fields={"span_type": "tool", "tool_name": name},
    )


def _llm(name="answer", duration=5.0, duration_known=True):
    return TraceEvent(
        module="LLM", action=name, duration_ms=duration, duration_known=duration_known
    )


def _trace(*events):
    return NormalizedTrace(trace_id="t", final_output="ok", events=tuple(events))


def test_behavior_constraints_pass_and_fail():
    case = EvalCase(
        case_id="c",
        metadata={
            "system_constraints": {
                "max_steps": 3,
                "max_retries": 0,
                "max_latency_ms": 500,
            }
        },
    )
    passing = _trace(_llm(), _tool("a", duration=100.0))
    checks = {check.name: check for check in behavior_checks(case, passing)}
    assert checks["max_steps"].passed
    assert checks["max_retries"].passed
    assert checks["max_latency_ms"].passed
    assert checks["max_latency_ms"].actual == 105.0

    failing = _trace(_tool("a", duration=600.0), _llm("retry"), _llm("b"), _llm("c"))
    checks = {check.name: check for check in behavior_checks(case, failing)}
    assert not checks["max_steps"].passed
    assert not checks["max_retries"].passed
    assert not checks["max_latency_ms"].passed


def test_behavior_emits_candidate_checks_for_repeats_and_errors():
    case = EvalCase(case_id="c", metadata={"system_constraints": {"max_consecutive_repeats": 1}})
    trace = _trace(_tool("a"), _tool("a"), _tool("b", ok=False))
    checks = {check.name: check for check in behavior_checks(case, trace)}
    assert not checks["repeated_event"].passed
    assert checks["repeated_event"].level == "candidate"
    assert checks["repeated_event"].suspected_modules == ("Tool",)
    assert not checks["module_error:Tool"].passed
    assert checks["module_error:Tool"].level == "candidate"


def test_max_latency_requires_known_duration_evidence():
    case = EvalCase(
        case_id="c",
        metadata={"system_constraints": {"max_latency_ms": 10}},
    )

    def latency_check(trace):
        return next(
            check for check in behavior_checks(case, trace) if check.name == "max_latency_ms"
        )

    empty = latency_check(_trace())
    assert empty.passed is False
    assert empty.actual is None
    assert "latency evidence incomplete" in empty.message
    assert "no event durations reported" in empty.message

    missing = latency_check(_trace(_llm(duration_known=False)))
    assert missing.passed is False
    assert missing.actual is None
    assert "1/1 event(s) missing duration" in missing.message

    partial = latency_check(_trace(_llm(duration=5.0), _llm("b", duration_known=False)))
    assert partial.passed is False
    assert partial.actual == 5.0
    assert "1/2 event(s) missing duration" in partial.message

    flag_false = latency_check(_trace(_llm(duration=5.0, duration_known=False)))
    assert flag_false.passed is False
    assert flag_false.actual is None

    over = latency_check(_trace(_llm(duration=11.0)))
    assert over.passed is False
    assert over.actual == 11.0
    assert over.message == "event latency 11ms / limit 10ms"

    partial_over = latency_check(_trace(_llm(duration=11.0), _llm("b", duration_known=False)))
    assert partial_over.passed is False
    assert partial_over.actual == 11.0
    assert partial_over.message == "event latency 11ms / limit 10ms"

    unknown_over = latency_check(_trace(_llm(duration=11.0, duration_known=False)))
    assert unknown_over.passed is False
    assert unknown_over.actual is None
    assert "latency evidence incomplete" in unknown_over.message
    assert "event latency" not in unknown_over.message

    partial_zero = latency_check(
        _trace(_llm(duration=0.0), _llm("b", duration_known=False))
    )
    assert partial_zero.passed is False
    assert partial_zero.actual == 0.0
    assert "1/2 event(s) missing duration" in partial_zero.message

    unknown_ignored = latency_check(
        _trace(_llm(duration=5.0), _llm("b", duration=100.0, duration_known=False))
    )
    assert unknown_ignored.passed is False
    assert unknown_ignored.actual == 5.0
    assert "latency evidence incomplete" in unknown_ignored.message

    assert latency_check(_trace(_llm(duration=0.0))).passed is True
    assert latency_check(_trace(_llm(duration=10.0))).passed is True
    exact_sum = latency_check(_trace(_llm(duration=4.0), _llm("b", duration=6.0)))
    assert exact_sum.passed is True and exact_sum.actual == 10.0
    just_over = latency_check(_trace(_llm(duration=5.0), _llm("b", duration=5.01)))
    assert just_over.passed is False
    assert just_over.actual == 10.01
    assert just_over.message == "event latency 10.01ms / limit 10ms"

    zero_limit = EvalCase(
        case_id="zero", metadata={"system_constraints": {"max_latency_ms": 0}}
    )
    assert next(
        check for check in behavior_checks(zero_limit, _trace(_llm(duration=0.0)))
        if check.name == "max_latency_ms"
    ).passed is True
    assert next(
        check for check in behavior_checks(zero_limit, _trace(_llm(duration=0.01)))
        if check.name == "max_latency_ms"
    ).passed is False
    assert next(
        check for check in behavior_checks(zero_limit, _trace())
        if check.name == "max_latency_ms"
    ).passed is False

    no_limit = EvalCase(case_id="c2", metadata={})
    names = {check.name for check in behavior_checks(no_limit, _trace(_llm()))}
    assert "max_latency_ms" not in names


def test_behavior_rejects_malformed_constraints():
    case = EvalCase(case_id="c", metadata={"system_constraints": {"max_steps": "3"}})
    with pytest.raises(ValueError):
        behavior_checks(case, _trace(_llm()))
    unknown = EvalCase(case_id="c", metadata={"system_constraints": {"step_limit": 3}})
    with pytest.raises(ValueError, match="unknown system_constraints"):
        behavior_checks(unknown, _trace(_llm()))


def test_tool_behavior_presets():
    case = EvalCase(
        case_id="c",
        metadata={
            "tool_behavior": {
                "required_tools": ["read", "calc"],
                "forbidden_tools": ["delete"],
                "tool_order": ["read", "calc"],
                "max_tool_calls": 2,
                "no_tool_errors": True,
                "expected_tool_calls": ["read", "calc"],
            }
        },
    )
    trace = _trace(_tool("read"), _tool("calc"))
    checks = {check.name: check for check in tool_behavior_checks(case, trace)}
    assert all(check.passed for check in checks.values())
    assert {check.dimension for check in checks.values()} == {"tool_use"}


def test_tool_behavior_detects_violations():
    case = EvalCase(
        case_id="c",
        metadata={
            "tool_behavior": {
                "required_tools": ["read", "calc"],
                "forbidden_tools": ["delete"],
                "tool_order": ["calc", "read"],
                "max_tool_calls": 2,
                "no_tool_errors": True,
                "expected_tool_calls": ["read", "calc"],
            }
        },
    )
    trace = _trace(_tool("read"), _tool("delete", ok=False))
    checks = {check.name: check for check in tool_behavior_checks(case, trace)}
    assert not checks["required_tools"].passed
    assert "calc" in checks["required_tools"].message
    assert not checks["forbidden_tools"].passed
    assert not checks["tool_order"].passed
    assert not checks["no_tool_errors"].passed
    assert not checks["tool_sequence"].passed
    assert checks["max_tool_calls"].passed


def test_tool_behavior_accepts_openai_style_tool_events():
    trace = _trace(
        TraceEvent(module="OpenAITool", action="search", fields={"tool_name": "search"}),
        TraceEvent(module="custom", action="anything", fields={"kind": "tool", "tool_name": "calc"}),
    )
    case = EvalCase(
        case_id="c",
        metadata={"tool_behavior": {"required_tools": ["search", "calc"], "max_tool_calls": 2}},
    )
    checks = tool_behavior_checks(case, trace)
    assert all(check.passed for check in checks)


def test_feedback_signals_only_produce_candidate_checks():
    trace = NormalizedTrace(
        trace_id="t",
        final_output="ok",
        feedback={"explicit_negative": True, "rephrased": True, "repeated_question": False},
    )
    checks = feedback_checks(trace)
    assert {check.name for check in checks} == {"explicit_negative", "rephrased"}
    assert all(check.layer == "feedback" and check.level == "candidate" for check in checks)
    assert all(not check.passed and check.dimension == "reliability" for check in checks)
    assert feedback_checks(NormalizedTrace(trace_id="t", final_output="ok")) == []


def test_tool_args_match_supports_json_string_and_failures():
    read_event = TraceEvent(
        module="Tool",
        action="read_file",
        fields={
            "span_type": "tool",
            "tool_name": "read_file",
            "tool_input": '{"path": "reports/2025_q4.md", "lines": 10}',
        },
    )
    case = EvalCase(
        case_id="c",
        metadata={
            "tool_behavior": {
                "tool_args": [
                    {"tool": "read_file", "args": {"path": "reports/2025_q4.md"}},
                    {"tool": "read_file", "args": {"lines": 10}},
                ]
            }
        },
    )
    checks = tool_behavior_checks(case, _trace(read_event))
    assert len(checks) == 1
    assert checks[0].name == "tool_args"
    assert checks[0].passed is True
    assert checks[0].dimension == "tool_use"

    wrong = EvalCase(
        case_id="c2",
        metadata={
            "tool_behavior": {
                "tool_args": [{"tool": "read_file", "args": {"path": "wrong.md"}}]
            }
        },
    )
    failed = tool_behavior_checks(wrong, _trace(read_event))[0]
    assert failed.passed is False
    assert "tool argument mismatch" in failed.message
    assert "read_file" in failed.message

    missing_tool = EvalCase(
        case_id="c3",
        metadata={
            "tool_behavior": {
                "tool_args": [{"tool": "search", "args": {"query": "x"}}]
            }
        },
    )
    assert tool_behavior_checks(missing_tool, _trace(read_event))[0].passed is False

    plain_text = TraceEvent(
        module="Tool",
        action="read_file",
        fields={"span_type": "tool", "tool_name": "read_file", "tool_input": "reports/a.md"},
    )
    assert tool_behavior_checks(case, _trace(plain_text))[0].passed is False

    with pytest.raises(ValueError, match="tool_args must be a list"):
        tool_behavior_checks(
            EvalCase(case_id="bad", metadata={"tool_behavior": {"tool_args": "x"}}),
            _trace(),
        )
    with pytest.raises(ValueError, match="must be an object"):
        tool_behavior_checks(
            EvalCase(
                case_id="bad",
                metadata={"tool_behavior": {"tool_args": [{"tool": "a", "args": []}]}},
            ),
            _trace(),
        )


def test_tool_args_match_with_mapping_input_and_nested_subset():
    event = TraceEvent(
        module="Tool",
        action="query_db",
        fields={
            "span_type": "tool",
            "tool_name": "query_db",
            "tool_input": {"filter": {"status": "paid"}, "limit": 5},
        },
    )
    case = EvalCase(
        case_id="c",
        metadata={
            "tool_behavior": {
                "tool_args": [
                    {"tool": "query_db", "args": {"filter": {"status": "paid"}}}
                ]
            }
        },
    )
    assert tool_behavior_checks(case, _trace(event))[0].passed is True


@pytest.mark.parametrize(
    "wanted,actual,passed",
    [
        (["A", "A", "B"], "BAA", True),
        (["A", "A", "B"], "ABA", True),
        (["A", "A", "B"], "AAB", True),
        (["A", "A", "B"], "AB", False),
        (["A", "A", "B"], "ABB", False),
        (["A", "A", "B"], "AAA", False),
        (["A", "A", "B"], "AABB", False),
        (["A", "A"], "AA", True),
        (["A", "A"], "A", False),
        (["A", "A"], "AAA", False),
        (["A", "B"], "BA", True),
        ([], "", True),
        ([], "A", False),
    ],
)
def test_unordered_tool_calls_match_counts_not_order(wanted, actual, passed):
    case = EvalCase(
        case_id="c",
        metadata={"tool_behavior": {"unordered_tool_calls": wanted}},
    )
    trace = _trace(*(_tool(name) for name in actual))
    checks = tool_behavior_checks(case, trace)
    assert [check.name for check in checks] == ["unordered_tool_calls"]
    assert checks[0].passed is passed
    assert checks[0].expected == wanted
    assert checks[0].actual == list(actual)


def test_unordered_tool_calls_strips_names_and_rejects_blank():
    case = EvalCase(
        case_id="c",
        metadata={"tool_behavior": {"unordered_tool_calls": [" A ", "B "]}},
    )
    assert tool_behavior_checks(case, _trace(_tool("A"), _tool("B")))[0].passed is True
    for bad in (["  "], None):
        bad_case = EvalCase(
            case_id="c", metadata={"tool_behavior": {"unordered_tool_calls": bad}}
        )
        with pytest.raises(ValueError):
            tool_behavior_checks(bad_case, _trace())


def test_unordered_tool_calls_keeps_ordered_constraints_separate():
    case = EvalCase(
        case_id="c",
        metadata={
            "tool_behavior": {
                "required_tools": ["A", "B"],
                "max_tool_calls": 3,
                "ordered_tool_calls": [
                    {"tool": "A", "args": {}},
                    {"tool": "B", "args": {}},
                ],
                "unordered_tool_calls": ["A", "A", "B"],
            }
        },
    )
    trace = _trace(_tool("B"), _tool("A"), _tool("A"))
    checks = {check.name: check for check in tool_behavior_checks(case, trace)}
    assert checks["required_tools"].passed is True
    assert checks["max_tool_calls"].passed is True
    assert checks["ordered_tool_calls"].passed is False
    assert checks["unordered_tool_calls"].passed is True


def test_tool_behavior_rejects_unknown_keys_and_bad_types():
    bad_key = EvalCase(case_id="c", metadata={"tool_behavior": {"unknown": []}})
    with pytest.raises(ValueError):
        tool_behavior_checks(bad_key, _trace())
    bad_type = EvalCase(case_id="c", metadata={"tool_behavior": {"required_tools": "read"}})
    with pytest.raises(ValueError):
        tool_behavior_checks(bad_type, _trace())
    bad_limit = EvalCase(case_id="c", metadata={"tool_behavior": {"max_tool_calls": -1}})
    with pytest.raises(ValueError):
        tool_behavior_checks(bad_limit, _trace())
    bad_unordered = EvalCase(
        case_id="c", metadata={"tool_behavior": {"unordered_tool_calls": "A"}}
    )
    with pytest.raises(ValueError):
        tool_behavior_checks(bad_unordered, _trace())
    bad_item = EvalCase(
        case_id="c", metadata={"tool_behavior": {"unordered_tool_calls": ["A", 1]}}
    )
    with pytest.raises(ValueError):
        tool_behavior_checks(bad_item, _trace())

import pytest

from prooftrail import (
    EvalCase,
    EvaluationEngine,
    NormalizedTrace,
    ProjectAdapter,
    ResultStore,
    TraceEvent,
    validate_cases,
)
from prooftrail.behavior import tool_behavior_checks, tool_failure_hint
from prooftrail.report import render_markdown
from prooftrail.state import state_checks


@pytest.mark.parametrize(
    "expected,actual,passed",
    [
        (True, 1, False),
        (0, False, False),
        (299, 299.0, True),
        (None, None, True),
        (False, False, True),
        ("1", 1, False),
    ],
)
def test_strict_state_preserves_json_types_in_nested_lists(expected, actual, passed):
    case = EvalCase(
        "s", metadata={"strict_state_types": True, "final_state": {"rows": [{"value": expected}]}}
    )
    assert state_checks(case, {"rows": [{"value": actual}]})[0].passed is passed
    assert not state_checks(case, {"rows": [{}]})[0].passed
    legacy = EvalCase("s", metadata={"final_state": {"value": True}})
    assert state_checks(legacy, {"value": 1})[0].passed


@pytest.mark.parametrize("path", ["tool_args", "ordered_tool_calls"])
@pytest.mark.parametrize(
    "expected,actual,passed",
    [
        (True, 1, False),
        (0, False, False),
        ([{"flag": False}], [{"flag": 0}], False),
        (True, True, True),
        (1, 1.0, True),
        (True, "true", False),
        (None, None, True),
        (0, None, False),
    ],
)
def test_strict_arg_types_separate_booleans_from_numbers(path, expected, actual, passed):
    case = EvalCase(
        "s",
        metadata={
            "tool_behavior": {
                "strict_arg_types": True,
                path: [{"tool": "submit", "args": {"x": expected}}],
            }
        },
    )
    trace = NormalizedTrace(
        "t",
        "ok",
        events=(
            TraceEvent("Tool", "submit", fields={"tool_input": {"x": actual}}),
        ),
    )
    (check,) = tool_behavior_checks(case, trace)
    assert check.name == path and check.passed is passed


@pytest.mark.parametrize("path", ["tool_args", "ordered_tool_calls"])
def test_strict_arg_types_defaults_off(path):
    case = EvalCase(
        "s",
        metadata={"tool_behavior": {path: [{"tool": "submit", "args": {"x": True}}]}},
    )
    trace = NormalizedTrace(
        "t", "ok", events=(TraceEvent("Tool", "submit", fields={"tool_input": {"x": 1}}),)
    )
    (check,) = tool_behavior_checks(case, trace)
    assert check.passed is True


@pytest.mark.parametrize("path", ["tool_args", "ordered_tool_calls"])
def test_strict_arg_types_explicit_false_keeps_legacy(path):
    case = EvalCase(
        "s",
        metadata={
            "tool_behavior": {
                "strict_arg_types": False,
                path: [{"tool": "submit", "args": {"x": True}}],
            }
        },
    )
    trace = NormalizedTrace(
        "t", "ok", events=(TraceEvent("Tool", "submit", fields={"tool_input": {"x": 1}}),)
    )
    (check,) = tool_behavior_checks(case, trace)
    assert check.passed is True


@pytest.mark.parametrize(
    "expected,actual,passed",
    [
        (
            {"filter": {"status": "paid"}, "items": [{"id": 1}]},
            {"filter": {"status": "paid", "extra": True}, "items": [{"id": 1}], "limit": 5},
            True,
        ),
        ({"items": [{"id": 1}]}, {"items": [{"id": 1, "extra": 2}]}, False),
        ({"items": [1]}, {"items": [1, 2]}, False),
        ({"items": [True]}, {"items": [1]}, False),
        ({"matrix": [[True], [1]]}, {"matrix": [[1], [1.0]]}, False),
        ({"matrix": [[1], [2]]}, {"matrix": [[1.0], [2.0]]}, True),
        (
            {"items": [{"a": 1, "b": [True]}]},
            {"items": [{"b": [1], "a": 1.0}]},
            False,
        ),
        ({"items": [{"a": 1}]}, {"items": [{"a": 1.0}]}, True),
        ({"flag": False}, {"flag": 0}, False),
        ({"x": None}, {}, False),
        ({"x": None}, {"x": None}, True),
        ({"x": 0}, {"x": None}, False),
    ],
)
def test_strict_arg_types_keep_subset_and_list_semantics(expected, actual, passed):
    case = EvalCase(
        "s",
        metadata={
            "tool_behavior": {
                "strict_arg_types": True,
                "tool_args": [{"tool": "submit", "args": expected}],
            }
        },
    )
    trace = NormalizedTrace(
        "t",
        "ok",
        events=(TraceEvent("Tool", "submit", fields={"tool_input": actual}),),
    )
    (check,) = tool_behavior_checks(case, trace)
    assert check.passed is passed


def test_strict_arg_types_read_json_string_tool_input():
    case = EvalCase(
        "s",
        metadata={
            "tool_behavior": {
                "strict_arg_types": True,
                "tool_args": [{"tool": "submit", "args": {"flag": True}}],
            }
        },
    )

    def run(raw):
        trace = NormalizedTrace(
            "t",
            "ok",
            events=(TraceEvent("Tool", "submit", fields={"tool_input": raw}),),
        )
        return tool_behavior_checks(case, trace)[0].passed

    assert run('{"flag": true}') is True
    assert run('{"flag": 1}') is False
    assert run('{"flag": "true"}') is False
    assert run("not json") is False
    assert run('[true]') is False


def test_tool_failure_hint_reuses_strict_arg_types():
    case = EvalCase(
        "s",
        metadata={
            "tool_behavior": {
                "strict_arg_types": True,
                "tool_args": [
                    {"tool": "submit", "args": {"payload": {"flag": True}}}
                ],
            }
        },
    )
    trace = NormalizedTrace(
        "t",
        "ok",
        events=(
            TraceEvent(
                "Tool",
                "submit",
                fields={"tool_input": {"payload": {"flag": 1, "token": "SECRET"}}},
            ),
        ),
    )
    (check,) = tool_behavior_checks(case, trace)
    assert not check.passed
    assert tool_failure_hint(check) is None
    hint = tool_failure_hint(check, strict_arg_types=True)
    assert hint == {
        "tool": "submit",
        "source": "tool_args",
        "position": 1,
        "kind": "argument_mismatch",
        "path": ["payload", "flag"],
    }
    assert "SECRET" not in str(hint)


def test_strict_tool_failure_hint_safe_paths_for_lists_and_sensitive_keys():
    list_case = EvalCase(
        "s",
        metadata={
            "tool_behavior": {
                "strict_arg_types": True,
                "tool_args": [
                    {"tool": "submit", "args": {"items": [{"flag": True}]}}
                ],
            }
        },
    )
    list_trace = NormalizedTrace(
        "t",
        "ok",
        events=(
            TraceEvent(
                "Tool", "submit", fields={"tool_input": {"items": [{"flag": 1}]}}
            ),
        ),
    )
    (list_check,) = tool_behavior_checks(list_case, list_trace)
    list_hint = tool_failure_hint(list_check, strict_arg_types=True)
    assert list_hint["kind"] == "argument_mismatch"
    assert list_hint["path"] == ["items"]

    secret_case = EvalCase(
        "s",
        metadata={
            "tool_behavior": {
                "strict_arg_types": True,
                "tool_args": [{"tool": "submit", "args": {"token": True}}],
            }
        },
    )
    secret_trace = NormalizedTrace(
        "t",
        "ok",
        events=(
            TraceEvent("Tool", "submit", fields={"tool_input": {"token": 1}}),
        ),
    )
    (secret_check,) = tool_behavior_checks(secret_case, secret_trace)
    secret_hint = tool_failure_hint(secret_check, strict_arg_types=True)
    assert secret_hint["path"] == ["[hidden]"]
    assert "token" not in str(secret_hint)


def test_strict_arg_types_with_ordered_rules_and_allowed_reads():
    case = EvalCase(
        "s",
        metadata={
            "tool_behavior": {
                "strict_arg_types": True,
                "ordered_tool_calls": [
                    {"tool": "write", "args": {"flag": True}},
                    {"tool": "write", "args": {"count": 1}},
                ],
                "allow_extra_reads": ["read"],
            }
        },
    )

    def run(flag, count):
        trace = NormalizedTrace(
            "t",
            "ok",
            events=(
                TraceEvent("Tool", "read", fields={"tool_input": {}}),
                TraceEvent("Tool", "write", fields={"tool_input": {"flag": flag}}),
                TraceEvent("Tool", "write", fields={"tool_input": {"count": count}}),
            ),
        )
        return tool_behavior_checks(case, trace)[0]

    assert run(True, 1.0).passed is True
    assert run(1, 1).passed is False


def test_strict_arg_types_and_strict_state_types_are_independent():
    state_case = EvalCase(
        "s", metadata={"strict_state_types": True, "final_state": {"ok": True}}
    )
    assert state_checks(state_case, {"ok": 1})[0].passed is False

    tool_case = EvalCase(
        "s",
        metadata={
            "strict_state_types": True,
            "tool_behavior": {
                "tool_args": [{"tool": "submit", "args": {"x": True}}]
            },
        },
    )
    trace = NormalizedTrace(
        "t", "ok", events=(TraceEvent("Tool", "submit", fields={"tool_input": {"x": 1}}),)
    )
    assert tool_behavior_checks(tool_case, trace)[0].passed is True

    state_legacy = EvalCase(
        "s",
        metadata={"tool_behavior": {"strict_arg_types": True}, "final_state": {"ok": True}},
    )
    assert state_checks(state_legacy, {"ok": 1})[0].passed is True


def _rules(order):
    return [{"tool": "lookup", "args": {"id": key}} for key in order]


@pytest.mark.parametrize(
    "wanted,actual,extra,expected",
    [
        ("AB", "AB", [], True),
        ("AB", "BA", [], False),
        ("AA", "AB", [], False),
        ("AA", "AA", [], True),
        ("AB", "ABC", [], False),
        ("AB", "ACB", ["lookup"], True),
        ("AB", "A!B", ["lookup"], False),
        ("AB", "A", [], False),
        ("AB", "CABZ", ["lookup"], True),
        ("AB", "AC", ["lookup"], False),
    ],
)
def test_ordered_rules_bind_arguments_to_distinct_calls(wanted, actual, extra, expected):
    options = {"ordered_tool_calls": _rules(wanted), "allow_extra_reads": extra}
    case = EvalCase("s", metadata={"tool_behavior": options})
    trace = NormalizedTrace(
        "trace",
        "ok",
        events=tuple(
            TraceEvent(
                "Tool", "write" if key == "!" else "lookup", fields={"tool_input": {"id": key}}
            )
            for key in actual
        ),
    )
    (check,) = tool_behavior_checks(case, trace)
    assert check.name == "ordered_tool_calls" and check.passed is expected
    if (wanted, actual) == ("AA", "AB"):
        legacy = EvalCase("s", metadata={"tool_behavior": {"tool_args": _rules(wanted)}})
        assert tool_behavior_checks(legacy, trace)[0].passed


@pytest.mark.parametrize(
    "metadata",
    [
        {"strict_state_types": "true"},
        {"tool_behavior": {"strict_arg_types": "true"}},
        {"tool_behavior": {"strict_arg_types": 1}},
        {"tool_behavior": {"strict_arg_types": None}},
        {"tool_behavior": {"allow_extra_reads": ["read"]}},
        {"tool_behavior": {"ordered_tool_calls": None}},
        {"tool_behavior": {"ordered_tool_calls": [{"tool": "read"}]}},
    ],
)
def test_invalid_modes_fail_validation(metadata):
    assert validate_cases([EvalCase("bad", metadata=metadata)])


@pytest.mark.parametrize("enabled", [True, False])
def test_judging_twice_is_not_running_twice(tmp_path, enabled):
    prompts = []

    class Judge:
        def request_json(self, prompt):
            prompts.append(prompt)
            return {"verdict": "FAIL"}

    case = EvalCase(
        "q", input="question", metadata={"trials": 3, "semantic_evaluators": ["answer_relevance"]}
    )
    adapter = ProjectAdapter(
        "demo", lambda c, ctx: ctx.trial, lambda n, c: NormalizedTrace(str(n), "answer")
    )
    with ResultStore(tmp_path / "results.db") as store:
        doc = EvaluationEngine(
            adapter, store, reviewer=Judge() if enabled else None, semantic_samples=2
        ).run_suite([case], suite="s")
    assert doc["hard_failures"] == 0
    assert len(prompts) == (2 if enabled else 0)
    text = render_markdown(doc)
    assert ("1/3" if enabled else "0/3") in text
    assert ("2/2" if enabled else "no reviewer configured") in text


def test_holdout_lookup_before_write_and_no_extra_writes():
    # Different domain from the lookup-only fixtures. This read is allowed anywhere.
    case = EvalCase(
        "stock",
        metadata={
            "tool_behavior": {
                "ordered_tool_calls": [
                    {"tool": "lookup", "args": {"sku": "tea"}},
                    {"tool": "reserve", "args": {"sku": "tea"}},
                ],
                "allow_extra_reads": ["availability"],
            }
        },
    )

    def accepted(*calls):
        events = tuple(
            TraceEvent("Tool", name, fields={"tool_input": {"sku": sku}}) for name, sku in calls
        )
        return tool_behavior_checks(case, NormalizedTrace("t", "ok", events=events))[0].passed

    lookup, reserve = ("lookup", "tea"), ("reserve", "tea")
    assert accepted(lookup, ("availability", "tea"), reserve)
    assert not accepted(reserve, lookup)
    assert not accepted(lookup, ("reserve", "coffee"))
    assert not accepted(lookup, reserve, reserve)

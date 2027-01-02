"""Integration: unordered tool call counts and the example extra_checks path."""

from __future__ import annotations

from pathlib import Path

from prooftrail import EvalCase, NormalizedTrace, TraceEvent, validate_cases
from prooftrail.behavior import tool_behavior_checks


def test_extra_checks_counter_and_builtin_unordered_calls_agree(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from examples.unordered_calls import run

    extra = run(tmp_path, use_builtin=False)
    builtin = run(tmp_path, use_builtin=True)
    expected = {
        "AB": False,
        "BAA": True,
        "ABA": True,
        "AAB": True,
        "ABB": False,
        "AAA": False,
        "AABB": False,
    }
    assert extra == expected
    assert builtin == expected


def test_existing_checks_keep_their_contracts():
    def trace(sequence: str) -> NormalizedTrace:
        return NormalizedTrace(
            "t",
            "ok",
            events=tuple(
                TraceEvent("Tool", name, duration_known=False)
                for name in sequence
            ),
        )

    for sequence in ("AB", "BAA", "AAB", "ABB"):
        case = EvalCase(
            "c",
            metadata={
                "tool_behavior": {
                    "required_tools": ["A", "B"],
                    "max_tool_calls": 3,
                }
            },
        )
        checks = tool_behavior_checks(case, trace(sequence))
        assert all(check.passed for check in checks), sequence

    ordered = EvalCase(
        "c",
        metadata={"tool_behavior": {"expected_tool_calls": ["A", "A", "B"]}},
    )
    passed = {
        sequence: tool_behavior_checks(ordered, trace(sequence))[0].passed
        for sequence in ("AB", "BAA", "ABA", "AAB", "ABB")
    }
    assert passed == {
        "AB": False,
        "BAA": False,
        "ABA": False,
        "AAB": True,
        "ABB": False,
    }


def test_unordered_tool_calls_reject_bad_config_and_allow_empty_list():
    assert validate_cases(
        [
            EvalCase(
                "bad",
                metadata={"tool_behavior": {"unordered_tool_calls": "A"}},
            )
        ]
    )
    assert validate_cases(
        [
            EvalCase(
                "bad-item",
                metadata={"tool_behavior": {"unordered_tool_calls": ["A", 1]}},
            )
        ]
    )
    empty_case = EvalCase(
        "empty",
        metadata={"tool_behavior": {"unordered_tool_calls": []}},
    )
    empty_trace = NormalizedTrace("t", "ok")
    assert tool_behavior_checks(empty_case, empty_trace)[0].passed is True
    one_call = NormalizedTrace(
        "t", "ok", events=(TraceEvent("Tool", "A", duration_known=False),)
    )
    assert tool_behavior_checks(empty_case, one_call)[0].passed is False

"""Offline demo: order-independent tool call counts.

Run with ``python -m examples.unordered_calls``. The same cases are checked
two ways: a custom ``extra_checks`` counter and the built-in
``metadata.tool_behavior.unordered_tool_calls`` rule. Tool arguments are not
paired, so equal counts do not prove the queries targeted different objects.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from prooftrail import (
    CheckResult,
    EvalCase,
    EvaluationEngine,
    NormalizedTrace,
    ProjectAdapter,
    ResultStore,
    TraceEvent,
)

# Two independent queries and one independent check; order should not matter.
EXPECTED = ["query", "query", "check"]
SEQUENCES = {
    "AB": ["query", "check"],
    "BAA": ["check", "query", "query"],
    "ABA": ["query", "check", "query"],
    "AAB": ["query", "query", "check"],
    "ABB": ["query", "check", "check"],
    "AAA": ["query", "query", "query"],
    "AABB": ["query", "query", "check", "check"],
}


def count_checks(case: EvalCase, trace: NormalizedTrace) -> list[CheckResult]:
    expected = case.expected["tool_counts"]
    actual = Counter(call.tool_name for call in trace.tool_calls())
    passed = actual == Counter(expected)
    return [
        CheckResult(
            layer="behavior",
            level="hard",
            name="tool_counts",
            passed=passed,
            actual=dict(sorted(actual.items())),
            expected=expected,
            message="tool call counts must match expected names and counts",
            dimension="tool_use",
        )
    ]


def _adapter(*, use_extra_checks: bool) -> ProjectAdapter:
    def call_agent(case: EvalCase, context: object) -> str:
        return case.case_id

    def read_trace(handle: str, case: EvalCase) -> NormalizedTrace:
        events = tuple(
            TraceEvent("Tool", name, duration_known=False)
            for name in SEQUENCES[case.case_id]
        )
        return NormalizedTrace(handle, "ok", events=events)

    return ProjectAdapter(
        "unordered-demo",
        call_agent,
        read_trace,
        extra_checks=count_checks if use_extra_checks else None,
    )


def run(root: Path, *, use_builtin: bool) -> dict[str, bool]:
    if use_builtin:
        cases = [
            EvalCase(
                case_id=name,
                input=name,
                metadata={"tool_behavior": {"unordered_tool_calls": EXPECTED}},
            )
            for name in SEQUENCES
        ]
    else:
        cases = [
            EvalCase(case_id=name, input=name, expected={"tool_counts": EXPECTED})
            for name in SEQUENCES
        ]
    adapter = _adapter(use_extra_checks=not use_builtin)
    db_name = "builtin.db" if use_builtin else "extra.db"
    with ResultStore(root / db_name) as store:
        document = EvaluationEngine(adapter, store).run_suite(
            cases, suite="unordered-calls", source="offline"
        )
    return {row["case"]["case_id"]: row["hard_pass"] for row in document["results"]}


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        extra = run(Path(folder), use_builtin=False)
        builtin = run(Path(folder), use_builtin=True)
        for name in SEQUENCES:
            print(
                f"{name}: expected_counts={EXPECTED} "
                f"extra_checks={'PASS' if extra[name] else 'FAIL'} "
                f"builtin={'PASS' if builtin[name] else 'FAIL'}"
            )
        if extra != builtin:
            raise SystemExit("extra_checks and built-in unordered_tool_calls disagree")

"""Declarative rule engine and structure-layer checks."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .models import CheckResult, EvalCase, NormalizedTrace, Rule

_MISSING = object()


def read_path(value: Any, path: str) -> Any:
    """Read a dotted path from nested mappings/sequences.

    ``""`` or ``"."`` returns the value itself. Missing values return a sentinel
    (callers should use :func:`path_exists` semantics via the ``exists`` operator).
    """
    if not path or path == ".":
        return value
    current = value
    for part in path.split("."):
        if part == "":
            continue
        if isinstance(current, Mapping):
            if part not in current:
                return _MISSING
            current = current[part]
        elif (
            isinstance(current, Sequence)
            and not isinstance(current, (str, bytes))
            and part.isdigit()
        ):
            index = int(part)
            if index >= len(current):
                return _MISSING
            current = current[index]
        else:
            return _MISSING
    return current


def matches(operator: str, actual: Any, expected: Any) -> bool:
    if operator == "exists":
        return actual is not _MISSING and actual is not None
    if actual is _MISSING:
        return False
    try:
        if operator == "eq":
            return actual == expected
        if operator == "ne":
            return actual != expected
        if operator == "contains":
            return isinstance(actual, str) and str(expected) in actual
        if operator == "not_contains":
            return isinstance(actual, str) and str(expected) not in actual
        if operator == "max":
            return actual <= expected
        if operator == "min":
            return actual >= expected
        if operator == "in":
            return actual in expected
        if operator == "regex":
            return isinstance(actual, str) and re.search(str(expected), actual) is not None
    except TypeError:
        return False
    raise ValueError(f"unsupported rule operator: {operator}")


def evaluate_rule(rule: Rule, level: str, case: EvalCase, trace: NormalizedTrace) -> CheckResult:
    data = trace.as_mapping()
    actual = read_path(data, rule.actual)
    if rule.expected is not None:
        expected = read_path(dict(case.expected), rule.expected)
        if expected is _MISSING and rule.skip_missing:
            return CheckResult(
                layer="structure",
                level=level,
                name=rule.name,
                passed=True,
                actual=None if actual is _MISSING else actual,
                expected=None,
                message=f"skipped: expected.{rule.expected} not provided",
                dimension=rule.dimension,
                suspected_modules=rule.suspected_modules,
            )
    else:
        expected = rule.value
    passed = matches(rule.operator, actual, expected)
    default_message = (
        f"{rule.actual} {rule.operator} {expected!r}"
        if passed
        else f"{rule.actual} failed {rule.operator}: actual={_render(actual)} expected={_render(expected)}"
    )
    return CheckResult(
        layer="structure",
        level=level,
        name=rule.name,
        passed=passed,
        actual=None if actual is _MISSING else actual,
        expected=None if expected is _MISSING else expected,
        message=rule.message or default_message,
        dimension=rule.dimension,
        suspected_modules=rule.suspected_modules,
    )


def _render(value: Any) -> str:
    return "<missing>" if value is _MISSING else repr(value)


def structure_checks(
    case: EvalCase,
    trace: NormalizedTrace,
    hard_gates: Iterable[Rule] = (),
    soft_quality: Iterable[Rule] = (),
) -> list[CheckResult]:
    checks = [
        CheckResult(
            layer="structure",
            level="hard",
            name="trace_id",
            passed=bool(str(trace.trace_id).strip()),
            actual=trace.trace_id,
            expected="non-empty",
            message="trace_id must not be empty",
            dimension="observability",
        ),
        CheckResult(
            layer="structure",
            level="hard",
            name="final_output",
            passed=trace.final_output is not None,
            actual=trace.final_output,
            expected="not null",
            message="final_output must not be null",
            dimension="observability",
        ),
    ]
    checks.extend(evaluate_rule(rule, "hard", case, trace) for rule in hard_gates)
    checks.extend(evaluate_rule(rule, "soft", case, trace) for rule in soft_quality)
    return checks

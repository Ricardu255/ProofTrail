"""State-layer checks: verify the environment's final state after an agent run.

Cases opt in with ``metadata.final_state``: an expected *subset* of the final
state snapshot returned by the adapter's ``read_state(handle, case)`` hook.
Mappings are matched as recursive subsets (extra actual keys are allowed); lists
must have the same length and match element-wise; scalars must be equal.

The snapshot is deliberately separate from the trace: a tool call can look right
while the environment ends up wrong (or a call can be missing while the state
still changes), which is why mainstream agent benchmarks grade final
environment state and not only transcripts.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .models import CheckResult, EvalCase

_MISSING = object()


def state_checks(case: EvalCase, state: Any, *, available: bool = True) -> list[CheckResult]:
    """Evaluate ``metadata.final_state`` against a final-state snapshot.

    Returns one hard check per top-level key of ``metadata.final_state`` so
    reports show exactly which part of the environment state drifted.
    """
    strict = case.metadata.get("strict_state_types", False)
    if type(strict) is not bool:
        raise ValueError("metadata.strict_state_types must be a boolean")
    expected = case.metadata.get("final_state")
    if expected is None:
        return []
    if not isinstance(expected, Mapping) or not expected:
        raise ValueError(f"case {case.case_id}: metadata.final_state must be a non-empty object")
    if not available:
        return [
            CheckResult(
                layer="state",
                level="hard",
                name="final_state",
                passed=False,
                actual=None,
                expected=dict(expected),
                message="adapter does not expose read_state for metadata.final_state",
                dimension="state",
            )
        ]
    if not isinstance(state, Mapping):
        return [
            CheckResult(
                layer="state",
                level="hard",
                name="final_state",
                passed=False,
                actual=state,
                expected=dict(expected),
                message="final state is missing or not an object",
                dimension="state",
            )
        ]
    checks: list[CheckResult] = []
    for key, expected_value in expected.items():
        actual_value = state.get(key, _MISSING)
        mismatch = _match_state(actual_value, expected_value, str(key), strict)
        checks.append(
            CheckResult(
                layer="state",
                level="hard",
                name=f"final_state:{key}",
                passed=mismatch is None,
                actual=None if actual_value is _MISSING else actual_value,
                expected=expected_value,
                message="final state matched" if mismatch is None else f"final state mismatch: {mismatch}",
                dimension="state",
            )
        )
    return checks


def _match_state(actual: Any, expected: Any, path: str, strict: bool = False) -> str | None:
    if isinstance(expected, Mapping):
        if actual is _MISSING:
            return f"{path}: missing"
        if not isinstance(actual, Mapping):
            return f"{path}: expected object, got {_short(actual)}"
        for key, value in expected.items():
            if key not in actual:
                return f"{path}.{key}: missing"
            problem = _match_state(actual[key], value, f"{path}.{key}", strict)
            if problem:
                return problem
        return None
    if isinstance(expected, list):
        if actual is _MISSING:
            return f"{path}: missing"
        if not isinstance(actual, list):
            return f"{path}: expected list, got {_short(actual)}"
        if len(actual) != len(expected):
            return f"{path}: expected {len(expected)} item(s), got {len(actual)}"
        for index, (actual_item, expected_item) in enumerate(zip(actual, expected, strict=True)):
            problem = _match_state(actual_item, expected_item, f"{path}[{index}]", strict)
            if problem:
                return problem
        return None
    if actual is _MISSING:
        return f"{path}: missing"
    # JSON numbers share one type, but booleans are distinct from 0 and 1.
    if strict and isinstance(actual, bool) != isinstance(expected, bool):
        return f"{path}: boolean type mismatch"
    if actual != expected:
        return f"{path}: {_short(actual)} != {_short(expected)}"
    return None


def _short(value: Any) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."

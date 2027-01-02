"""Deterministic behavior-layer checks and opt-in tool-use presets."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Mapping
from typing import Any

from .models import CheckResult, EvalCase, NormalizedTrace, TraceEvent
from .redact import is_sensitive_key


def evidence_label(value: Any) -> str:
    """Only emit short identifiers, never arbitrary arguments or error messages."""
    if isinstance(value, str) and re.fullmatch(r"[\w.-]{1,64}", value) and not is_sensitive_key(value):
        return value
    return "[hidden]"


def tool_failure_hint(
    check: CheckResult, *, strict_arg_types: bool = False
) -> dict[str, Any] | None:
    """Describe the first unmet tool_args constraint, without guessing among repeated calls."""
    if (check.layer, check.name) != ("behavior", "tool_args"):
        return None
    if not isinstance(check.expected, list) or not isinstance(check.actual, list):
        return None
    for rule in check.expected:
        if not isinstance(rule, Mapping) or not isinstance(rule.get("args"), Mapping):
            continue
        tool = rule.get("tool")
        matches = [
            (pos, call.get("args")) for pos, call in enumerate(check.actual, 1)
            if isinstance(call, Mapping) and call.get("tool") == tool
        ]
        expected = rule["args"]
        if any(_matches_args(args, expected, strict_arg_types) for _, args in matches):
            continue
        hint: dict[str, Any] = {"tool": evidence_label(tool), "source": "tool_args"}
        if len(matches) != 1:
            hint["kind"] = "ambiguous" if matches else "missing_call"
            return hint
        position, actual = matches[0]
        hint.update(position=position, kind="argument_mismatch")
        path: list[str] = []
        while isinstance(expected, Mapping) and isinstance(actual, Mapping):
            key = next((k for k, v in expected.items()
                        if k not in actual
                        or not _matches_args(actual[k], v, strict_arg_types)), None)
            if key is None:
                break
            if len(path) >= 6:
                hint["truncated"] = True
                break
            label = evidence_label(key)
            path.append(label)
            if label == "[hidden]":
                break
            if key not in actual:
                hint["kind"] = "missing_argument"
                break
            actual, expected = actual[key], expected[key]
        hint["path"] = path
        return hint
    return None


_SYSTEM_CONSTRAINT_KEYS = {
    "max_steps",
    "max_retries",
    "max_latency_ms",
    "max_consecutive_repeats",
}
_TOOL_BEHAVIOR_KEYS = {
    "required_tools",
    "forbidden_tools",
    "tool_order",
    "max_tool_calls",
    "no_tool_errors",
    "expected_tool_calls",
    "ordered_tool_calls",
    "allow_extra_reads",
    "tool_args",
    "strict_arg_types",
    "unordered_tool_calls",
}


def behavior_checks(case: EvalCase, trace: NormalizedTrace) -> list[CheckResult]:
    constraints = case.metadata.get("system_constraints", {})
    if constraints is None:
        constraints = {}
    if not isinstance(constraints, Mapping):
        raise ValueError(f"case {case.case_id}: metadata.system_constraints must be an object")
    unknown_constraints = set(constraints) - _SYSTEM_CONSTRAINT_KEYS
    if unknown_constraints:
        raise ValueError(
            f"case {case.case_id}: unknown system_constraints key(s): "
            + ", ".join(sorted(map(str, unknown_constraints)))
        )
    events = trace.events
    checks: list[CheckResult] = []

    if "max_steps" in constraints:
        limit = _non_negative_int(constraints["max_steps"], "system_constraints.max_steps")
        checks.append(
            CheckResult(
                layer="behavior",
                level="hard",
                name="max_steps",
                passed=len(events) <= limit,
                actual=len(events),
                expected=limit,
                message=f"steps {len(events)} / limit {limit}",
                dimension="efficiency",
            )
        )

    retries = sum(1 for event in events if "retry" in event.action.lower())
    if "max_retries" in constraints:
        limit = _non_negative_int(constraints["max_retries"], "system_constraints.max_retries")
        checks.append(
            CheckResult(
                layer="behavior",
                level="hard",
                name="max_retries",
                passed=retries <= limit,
                actual=retries,
                expected=limit,
                message=f"retries {retries} / limit {limit}",
                dimension="efficiency",
            )
        )

    if "max_latency_ms" in constraints:
        latency_limit = float(constraints["max_latency_ms"])
        known_events = [event for event in events if event.duration_known]
        known_latency = round(sum(float(event.duration_ms) for event in known_events), 2)
        if known_latency > latency_limit:
            passed = False
            actual: float | None = known_latency
            message = f"event latency {known_latency:.0f}ms / limit {latency_limit:.0f}ms"
        elif not events or len(known_events) != len(events):
            passed = False
            actual = known_latency if known_events else None
            if not events:
                detail = "no event durations reported"
            else:
                missing = len(events) - len(known_events)
                detail = f"{missing}/{len(events)} event(s) missing duration"
            message = f"latency evidence incomplete: {detail} / limit {latency_limit:.0f}ms"
        else:
            passed = True
            actual = known_latency
            message = f"event latency {known_latency:.0f}ms / limit {latency_limit:.0f}ms"
        checks.append(
            CheckResult(
                layer="behavior",
                level="hard",
                name="max_latency_ms",
                passed=passed,
                actual=actual,
                expected=latency_limit,
                message=message,
                dimension="efficiency",
            )
        )

    max_repeats = _non_negative_int(
        constraints.get("max_consecutive_repeats", 3),
        "system_constraints.max_consecutive_repeats",
    )
    longest = 0
    last: tuple[str, str] | None = None
    current = 0
    repeated: tuple[str, str] | None = None
    for event in events:
        key = (event.module, event.action)
        current = current + 1 if key == last else 1
        if current > longest:
            longest, repeated = current, key
        last = key
    if longest > max_repeats:
        module = repeated[0] if repeated else ""
        checks.append(
            CheckResult(
                layer="behavior",
                level="candidate",
                name="repeated_event",
                passed=False,
                actual=longest,
                expected=max_repeats,
                message=f"repeated module/action: {repeated}",
                dimension="reliability",
                suspected_modules=(module,) if module else (),
            )
        )

    errors = Counter(event.module for event in events if not event.succeeded)
    for module, count in errors.items():
        checks.append(
            CheckResult(
                layer="behavior",
                level="candidate",
                name=f"module_error:{module}",
                passed=False,
                actual=count,
                expected=0,
                message="trace contains module errors",
                dimension="reliability",
                suspected_modules=(module,),
            )
        )
    return checks


def tool_behavior_checks(case: EvalCase, trace: NormalizedTrace) -> list[CheckResult]:
    raw = case.metadata.get("tool_behavior")
    if raw is None:
        return []
    if not isinstance(raw, Mapping):
        raise ValueError(f"case {case.case_id}: metadata.tool_behavior must be an object")
    unknown = set(raw) - _TOOL_BEHAVIOR_KEYS
    if unknown:
        raise ValueError(
            f"case {case.case_id}: unknown tool_behavior key(s): {', '.join(sorted(map(str, unknown)))}"
        )

    strict_arg_types = raw.get("strict_arg_types", False)
    if type(strict_arg_types) is not bool:
        raise ValueError(
            f"case {case.case_id}: tool_behavior.strict_arg_types must be boolean"
        )
    required = _tool_names(raw, "required_tools", case)
    forbidden = _tool_names(raw, "forbidden_tools", case)
    order = _tool_names(raw, "tool_order", case)
    expected_calls = _tool_names(raw, "expected_tool_calls", case)
    unordered_calls = _tool_names(raw, "unordered_tool_calls", case)

    calls = trace.tool_calls()
    actual = [call.tool_name for call in calls]
    checks: list[CheckResult] = []

    if required is not None:
        missing = [name for name in required if name not in actual]
        checks.append(
            CheckResult(
                layer="behavior",
                level="hard",
                name="required_tools",
                passed=not missing,
                actual=actual,
                expected=required,
                message=(
                    "required tool call(s) missing: " + ", ".join(missing)
                    if missing
                    else "required tools observed"
                ),
                dimension="tool_use",
            )
        )
    if forbidden is not None:
        observed = [name for name in actual if name in forbidden]
        checks.append(
            CheckResult(
                layer="behavior",
                level="hard",
                name="forbidden_tools",
                passed=not observed,
                actual=actual,
                expected=forbidden,
                message=(
                    "forbidden tool call(s): " + ", ".join(observed)
                    if observed
                    else "no forbidden tool calls"
                ),
                dimension="tool_use",
            )
        )
    if order is not None:
        cursor = 0
        for name in actual:
            if cursor < len(order) and name == order[cursor]:
                cursor += 1
        checks.append(
            CheckResult(
                layer="behavior",
                level="hard",
                name="tool_order",
                passed=cursor == len(order),
                actual=actual,
                expected=order,
                message="expected tool order must appear as an ordered subsequence",
                dimension="tool_use",
            )
        )
    if "max_tool_calls" in raw:
        limit = _non_negative_int(raw["max_tool_calls"], "tool_behavior.max_tool_calls")
        checks.append(
            CheckResult(
                layer="behavior",
                level="hard",
                name="max_tool_calls",
                passed=len(actual) <= limit,
                actual=len(actual),
                expected=limit,
                message=f"tool calls {len(actual)} / limit {limit}",
                dimension="tool_use",
            )
        )
    if "no_tool_errors" in raw:
        if not isinstance(raw["no_tool_errors"], bool):
            raise ValueError(f"case {case.case_id}: tool_behavior.no_tool_errors must be boolean")
        if raw["no_tool_errors"]:
            failed = [call.tool_name for call in calls if not call.succeeded]
            checks.append(
                CheckResult(
                    layer="behavior",
                    level="hard",
                    name="no_tool_errors",
                    passed=not failed,
                    actual=failed,
                    expected=[],
                    message="tool calls must complete without errors",
                    dimension="tool_use",
                )
            )
    if expected_calls is not None:
        checks.append(
            CheckResult(
                layer="behavior",
                level="hard",
                name="tool_sequence",
                passed=actual == expected_calls,
                actual=actual,
                expected=expected_calls,
                message="observed tool sequence must equal expected_tool_calls",
                dimension="tool_use",
            )
        )
    if unordered_calls is not None:
        # Empty list is valid and means no tool calls, as with expected_tool_calls.
        counts_match = Counter(actual) == Counter(unordered_calls)
        checks.append(
            CheckResult(
                layer="behavior",
                level="hard",
                name="unordered_tool_calls",
                passed=counts_match,
                actual=actual,
                expected=unordered_calls,
                message=(
                    "tool call counts match unordered_tool_calls"
                    if counts_match
                    else "tool call counts must equal unordered_tool_calls"
                ),
                dimension="tool_use",
            )
        )
    reads = _tool_names(raw, "allow_extra_reads", case)
    if reads is not None and "ordered_tool_calls" not in raw:
        raise ValueError("allow_extra_reads requires ordered_tool_calls")
    if "ordered_tool_calls" in raw:
        ordered = _tool_arg_rules(raw["ordered_tool_calls"], case, "ordered_tool_calls")
        # Consume each call once. Only explicitly allowed reads can be skipped.
        cursor = 0
        matched_all = False
        for call in calls:
            if (cursor < len(ordered) and call.tool_name == ordered[cursor][0]
                    and _matches_args(
                        _parse_tool_args(call), ordered[cursor][1], strict_arg_types
                    )):
                cursor += 1
            elif not reads or call.tool_name not in reads:
                break
        else:
            matched_all = cursor == len(ordered)
        checks.append(
            CheckResult(
                layer="behavior", level="hard", name="ordered_tool_calls",
                passed=matched_all, actual=actual, expected=[name for name, _ in ordered],
                message="ordered tool calls must match names and arguments",
                dimension="tool_use",
            )
        )
    if "tool_args" in raw:
        parsed_rules = _tool_arg_rules(raw["tool_args"], case)
        if parsed_rules:
            unmatched = []
            for tool_name, expected_args in parsed_rules:
                matched = any(
                    call.tool_name == tool_name
                    and _matches_args(
                        _parse_tool_args(call), expected_args, strict_arg_types
                    )
                    for call in calls
                )
                if not matched:
                    unmatched.append(f"{tool_name} {expected_args!r}")
            checks.append(
                CheckResult(
                    layer="behavior",
                    level="hard",
                    name="tool_args",
                    passed=not unmatched,
                    actual=[
                        {
                            "tool": call.tool_name,
                            "args": _parse_tool_args(call)
                            if _parse_tool_args(call) is not None
                            else call.fields.get("tool_input"),
                        }
                        for call in calls
                    ],
                    expected=[{"tool": name, "args": args} for name, args in parsed_rules],
                    message=(
                        "tool arguments matched"
                        if not unmatched
                        else "tool argument mismatch: " + "; ".join(unmatched)
                    ),
                    dimension="tool_use",
                )
            )
    return checks


def _tool_arg_rules(raw_args: Any, case: EvalCase, key: str = "tool_args") -> list[tuple[str, Mapping[str, Any]]]:
    if raw_args is None and key == "tool_args":
        return []
    if not isinstance(raw_args, list):
        raise ValueError(f"case {case.case_id}: tool_behavior.{key} must be a list")
    rules: list[tuple[str, Mapping[str, Any]]] = []
    for index, rule in enumerate(raw_args, 1):
        if not isinstance(rule, Mapping):
            raise ValueError(
                f"case {case.case_id}: tool_behavior.{key}[{index}] must be an object"
            )
        tool_name = rule.get("tool")
        if not isinstance(tool_name, str) or not tool_name.strip():
            raise ValueError(
                f"case {case.case_id}: tool_behavior.{key}[{index}].tool must be a non-empty string"
            )
        expected_args = rule.get("args")
        if not isinstance(expected_args, Mapping):
            raise ValueError(
                f"case {case.case_id}: tool_behavior.{key}[{index}].args must be an object"
            )
        rules.append((tool_name.strip(), dict(expected_args)))
    return rules


def _parse_tool_args(event: TraceEvent) -> Mapping[str, Any] | None:
    fields = event.fields or {}
    raw = fields.get("tool_args")
    if raw is None:
        raw = fields.get("tool_input")
    if raw is None:
        raw = fields.get("input")
    if isinstance(raw, Mapping):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return None
        if isinstance(parsed, Mapping):
            return parsed
    return None


def _matches_args(actual: Any, expected: Any, strict_types: bool = False) -> bool:
    if isinstance(expected, Mapping):
        if not isinstance(actual, Mapping):
            return False
        return all(
            key in actual and _matches_args(actual[key], value, strict_types)
            for key, value in expected.items()
        )
    if strict_types:
        return _matches_strict_value(actual, expected)
    return actual == expected


def _matches_strict_value(actual: Any, expected: Any) -> bool:
    """Compare JSON values with booleans distinct from numbers.

    Values nested in lists keep exact equality semantics (exact keys and list
    length), unlike the top-level expected mapping, which remains a subset.
    """
    if isinstance(expected, Mapping):
        if not isinstance(actual, Mapping) or set(actual) != set(expected):
            return False
        return all(
            _matches_strict_value(actual[key], value)
            for key, value in expected.items()
        )
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return False
        return all(
            _matches_strict_value(actual_item, expected_item)
            for actual_item, expected_item in zip(actual, expected, strict=True)
        )
    if isinstance(actual, bool) != isinstance(expected, bool):
        return False
    return actual == expected


_FEEDBACK_SIGNALS = {
    "explicit_negative": "user explicitly rejected the result",
    "repeated_question": "user repeated a semantically similar question",
    "rephrased": "user immediately rephrased the request",
}


def feedback_checks(trace: NormalizedTrace) -> list[CheckResult]:
    """Implicit feedback only produces candidate rows for human review."""
    return [
        CheckResult(
            layer="feedback",
            level="candidate",
            name=name,
            passed=False,
            actual=True,
            expected=False,
            message=message,
            dimension="reliability",
        )
        for name, message in _FEEDBACK_SIGNALS.items()
        if trace.feedback.get(name) is True
    ]


def _tool_names(raw: Mapping[str, Any], key: str, case: EvalCase) -> list[str] | None:
    if key not in raw:
        return None
    items = raw[key]
    if not isinstance(items, (list, tuple)) or any(
        not isinstance(item, str) or not item.strip() for item in items
    ):
        raise ValueError(f"case {case.case_id}: tool_behavior.{key} must be a list of tool names")
    return [item.strip() for item in items]


def _non_negative_int(value: Any, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value

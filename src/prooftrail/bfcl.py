"""BFCL single-turn tool-calling benchmark helpers (schema conversion + grading)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from .models import CheckResult, EvalCase, NormalizedTrace

_TYPE_MAP = {
    "dict": "object",
    "tuple": "array",
    "list": "array",
    "float": "number",
    "str": "string",
    "int": "integer",
    "bool": "boolean",
}


def build_anthropic_tools(
    functions: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Convert BFCL function definitions into Anthropic tool specs.

    BFCL uses Python type names (dict/tuple/float) and dotted function names;
    this converts schemas to JSON Schema and sanitizes tool names while returning
    an ``api_name -> source_name`` mapping for grading.
    """
    tools: list[dict[str, Any]] = []
    name_map: dict[str, str] = {}
    used: set[str] = set()
    for function in functions:
        if not isinstance(function, Mapping):
            continue
        source_name = str(function.get("name") or "").strip()
        if not source_name:
            continue
        api_name = _unique_tool_name(source_name, used)
        name_map[api_name] = source_name
        raw_parameters = function.get("parameters")
        schema = _convert_schema(raw_parameters) if isinstance(raw_parameters, Mapping) else {}
        schema["type"] = "object"
        schema.setdefault("properties", {})
        tools.append(
            {
                "name": api_name,
                "description": str(function.get("description") or f"Call {source_name}"),
                "input_schema": schema,
            }
        )
    return tools, name_map


def _unique_tool_name(source_name: str, used: set[str]) -> str:
    base = re.sub(r"[^A-Za-z0-9_-]", "_", source_name) or "tool"
    base = base[:60]
    candidate = base
    index = 2
    while candidate in used:
        suffix = f"_{index}"
        candidate = f"{base[: 60 - len(suffix)]}{suffix}"
        index += 1
    used.add(candidate)
    return candidate


def _convert_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(schema)
    raw_type = schema.get("type")
    if isinstance(raw_type, str):
        out["type"] = _TYPE_MAP.get(raw_type.lower(), raw_type)
    elif isinstance(raw_type, list):
        out["type"] = [_TYPE_MAP.get(str(item).lower(), item) for item in raw_type]
    properties = schema.get("properties")
    if isinstance(properties, Mapping):
        out["properties"] = {
            str(key): _convert_schema(value) if isinstance(value, Mapping) else value
            for key, value in properties.items()
        }
    items = schema.get("items")
    if isinstance(items, Mapping):
        out["items"] = _convert_schema(items)
    return out


def validate_bfcl_case(case: EvalCase) -> None:
    """Single-turn tool tasks require at least one well-formed reference call."""
    answers = case.expected.get("bfcl_ground_truth")
    if not isinstance(answers, list) or not answers:
        raise ValueError(f"{case.case_id}: missing or empty bfcl_ground_truth")
    for answer in answers:
        if not isinstance(answer, Mapping) or not answer or any(
            not isinstance(name, str) or not name.strip() or not isinstance(params, Mapping)
            for name, params in answer.items()
        ):
            raise ValueError(f"{case.case_id}: invalid bfcl_ground_truth function or arguments")


def build_bfcl_cases(
    tasks: Sequence[Mapping[str, Any]],
    answers: Mapping[str, Any],
    limit: int = 100,
) -> list[EvalCase]:
    """Convert BFCL raw tasks/answers into ProofTrail EvalCases."""
    if limit < 1:
        raise ValueError("BFCL limit must be positive")
    cases: list[EvalCase] = []
    seen: set[str] = set()
    for task in tasks[:limit]:
        source_id = str(task.get("id") or "")
        if not source_id.strip() or source_id in seen:
            raise ValueError(f"missing or duplicate BFCL task id: {source_id!r}")
        seen.add(source_id)
        functions = task.get("function") or []
        tools, name_map = build_anthropic_tools(functions)
        question_turns = task.get("question") or []
        parts: list[str] = []
        for turn in question_turns:
            if isinstance(turn, list):
                for message in turn:
                    if isinstance(message, Mapping):
                        content = message.get("content")
                        if content is not None:
                            parts.append(str(content))
            elif isinstance(turn, Mapping) and turn.get("content") is not None:
                parts.append(str(turn["content"]))
            elif isinstance(turn, str):
                parts.append(turn)
        user_text = "\n".join(part for part in parts if part)
        case = EvalCase.from_dict(
            {
                "id": f"bfcl-{source_id}",
                "scenario": "single_tool",
                "input": user_text,
                "expected": {"bfcl_ground_truth": answers.get(source_id, [])},
                "metadata": {
                    "source_id": source_id,
                    "anthropic_tools": tools,
                    "bfcl_function_map": name_map,
                },
            },
            suite="bfcl",
        )
        validate_bfcl_case(case)
        cases.append(case)
    return cases


def bfcl_check(case: EvalCase, trace: NormalizedTrace) -> list[CheckResult]:
    """Hard outcome check: observed tool call(s) match any BFCL ground truth."""
    validate_bfcl_case(case)
    ground_truth = case.expected["bfcl_ground_truth"]
    name_map = case.metadata.get("bfcl_function_map") or {}
    actual_calls: list[dict[str, Any]] = []
    for event in trace.tool_calls():
        source_name = str(name_map.get(event.tool_name, event.tool_name))
        raw_input = event.fields.get("tool_input")
        if raw_input is None:
            raw_input = event.fields.get("input", {})
        if isinstance(raw_input, str):
            try:
                parsed = json.loads(raw_input)
            except json.JSONDecodeError:
                parsed = None
        else:
            parsed = raw_input
        actual_calls.append({"name": source_name, "input": parsed})
    passed = any(_matches_answer(actual_calls, answer) for answer in ground_truth)
    if passed:
        message = "BFCL function call matches ground truth"
    elif not actual_calls:
        message = "no tool call made"
    else:
        message = "BFCL function call does not match ground truth"
    return [
        CheckResult(
            layer="outcome",
            level="hard",
            name="bfcl_exact_match",
            passed=passed,
            actual=actual_calls,
            expected=ground_truth,
            message=message,
            dimension="correctness",
        )
    ]


def _matches_answer(actual_calls: list[dict[str, Any]], answer: Any) -> bool:
    if not isinstance(answer, Mapping) or len(actual_calls) != len(answer):
        return False
    remaining = list(actual_calls)
    for function_name, expected_params in answer.items():
        if not isinstance(expected_params, Mapping):
            return False
        matched_index = None
        for index, call in enumerate(remaining):
            if call.get("name") != function_name:
                continue
            if _args_match(call.get("input"), expected_params):
                matched_index = index
                break
        if matched_index is None:
            return False
        remaining.pop(matched_index)
    return not remaining


def _args_match(actual_args: Any, expected_params: Mapping[str, Any]) -> bool:
    if not isinstance(actual_args, Mapping):
        return False
    if any(str(key) not in expected_params for key in actual_args):
        return False
    for key, spec in expected_params.items():
        options = spec if isinstance(spec, list) else [spec]
        if key in actual_args:
            if not _matches_options(actual_args[key], options):
                return False
        elif not _allows_missing(options):
            return False
    return True


def _allows_missing(options: list[Any]) -> bool:
    return any(option == "" for option in options)


def _matches_options(actual: Any, options: list[Any]) -> bool:
    return any(_matches_option(actual, option) for option in options)


def _matches_option(actual: Any, option: Any) -> bool:
    if isinstance(option, Mapping):
        if not isinstance(actual, Mapping):
            return False
        if not set(actual).issubset(option):
            return False
        for key, spec in option.items():
            options = spec if isinstance(spec, list) else [spec]
            if key in actual:
                if not _matches_options(actual[key], options):
                    return False
            elif not _allows_missing(options):
                return False
        return True
    if isinstance(option, (list, tuple)):
        if not isinstance(actual, (list, tuple)) or len(actual) != len(option):
            return False
        return all(
            _matches_option(a, e) for a, e in zip(actual, option, strict=True)
        )
    return _value_equal(actual, option)


def _value_equal(actual: Any, expected: Any) -> bool:
    if isinstance(actual, str) and isinstance(expected, str):
        return _standardize_string(actual) == _standardize_string(expected)
    if isinstance(actual, bool) or isinstance(expected, bool):
        return actual is expected
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return float(actual) == float(expected)
    if isinstance(actual, list) and isinstance(expected, (list, tuple)):
        return len(actual) == len(expected) and all(
            _value_equal(a, e) for a, e in zip(actual, expected, strict=True)
        )
    if isinstance(actual, Mapping) and isinstance(expected, Mapping):
        return set(actual) == set(expected) and all(
            _value_equal(actual[key], expected[key]) for key in expected
        )
    return actual == expected


def _standardize_string(value: str) -> str:
    """Match BFCL's lenient string comparison (case/space/punctuation-insensitive)."""
    normalized = re.sub(r"[ ,./\-_*^]", "", value).lower()
    return normalized.replace("'", '"')

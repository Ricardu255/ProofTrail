"""Interop exports for mature evaluation frameworks (Ragas / DeepEval).

These functions convert ProofTrail records into the common single-turn sample
shapes used by Ragas and DeepEval, so teams can feed the same frozen dataset to
those libraries without coupling the core engine to either dependency.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(value)


def _user_input(record: Mapping[str, Any]) -> str:
    payload = record.get("input")
    if isinstance(payload, Mapping):
        if isinstance(payload.get("messages"), list):
            for message in reversed(payload["messages"]):
                if isinstance(message, Mapping) and message.get("role") == "user":
                    return _text(message.get("content"))
        for key in ("message", "question", "query", "prompt", "task"):
            if payload.get(key) is not None:
                return _text(payload[key])
    return _text(payload)


def _contexts(record: Mapping[str, Any]) -> list[str]:
    trace = record.get("trace") or {}
    fields = trace.get("fields") or {}
    context = fields.get("context", fields.get("retrieved_context"))
    if context is None and isinstance(record.get("input"), Mapping):
        context = record["input"].get("context")
    if context is None:
        return []
    if isinstance(context, list):
        return [_text(item) for item in context]
    return [_text(context)]


def _reference(record: Mapping[str, Any]) -> str:
    expected = record.get("expected") or {}
    if isinstance(expected, Mapping):
        for key in ("reference_answer", "answer", "reference"):
            if expected.get(key) is not None:
                return _text(expected[key])
    return ""


def to_ragas_samples(records: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Build Ragas ``SingleTurnSample`` dicts from run records."""
    samples: list[dict[str, Any]] = []
    for record in records:
        trace = record.get("trace") or {}
        sample: dict[str, Any] = {
            "user_input": _user_input(record),
            "response": _text(trace.get("final_output", "")),
        }
        reference = _reference(record)
        if reference:
            sample["reference"] = reference
        contexts = _contexts(record)
        if contexts:
            sample["retrieved_contexts"] = contexts
        samples.append(sample)
    return samples


def to_deepeval_cases(records: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Build DeepEval ``LLMTestCase``-compatible dicts from run records."""
    cases: list[dict[str, Any]] = []
    for record in records:
        trace = record.get("trace") or {}
        case = record.get("case") or {}
        item: dict[str, Any] = {
            "input": _user_input(record),
            "actual_output": _text(trace.get("final_output", "")),
            "expected_output": _reference(record),
            "retrieval_context": _contexts(record),
            "metadata": {
                "case_id": case.get("case_id"),
                "scenario": case.get("scenario"),
                "hard_pass": record.get("hard_pass"),
            },
        }
        cases.append(item)
    return cases


def export_interop_jsonl(
    document: Mapping[str, Any], fmt: str, output: str | Path
) -> Path:
    records = document.get("results") or []
    if fmt == "ragas":
        rows = to_ragas_samples(records)
    elif fmt == "deepeval":
        rows = to_deepeval_cases(records)
    else:
        raise ValueError(f"unsupported interop format: {fmt}")
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    return path

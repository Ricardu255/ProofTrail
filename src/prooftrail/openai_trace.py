"""Convert exported OpenAI Agents SDK spans (JSONL) into NormalizedTrace.

This module is stdlib-only and does not import the OpenAI Agents SDK. It accepts
span dictionaries produced by ``span.export()`` (or a tracing processor) with the
common fields ``trace_id``, ``span_data``, ``attributes``, timing and status.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import NormalizedTrace, TraceEvent, parse_duration_ms, parse_token_count

_SPAN_MODULE = {
    "agent": "OpenAIAgent",
    "generation": "OpenAILLM",
    "response": "OpenAILLM",
    "function": "OpenAITool",
    "mcp_tools": "OpenAITool",
    "handoff": "OpenAIHandoff",
    "guardrail": "OpenAIGuardrail",
}


def normalize_openai_spans(
    spans: Iterable[Mapping[str, Any]],
    *,
    target_id: str = "openai-agent",
    target_version: str = "unknown",
) -> NormalizedTrace:
    """Aggregate spans that share one ``trace_id`` into a NormalizedTrace."""
    items = [dict(span) for span in spans]
    if not items:
        raise ValueError("OpenAI trace requires at least one span")
    trace_ids = {_trace_id(item) for item in items}
    trace_ids.discard("")
    if len(trace_ids) != 1:
        raise ValueError("OpenAI trace spans must share exactly one trace_id")
    trace_id = trace_ids.pop()

    events: list[TraceEvent] = []
    span_types: list[str] = []
    outputs: list[tuple[int, int, str]] = []
    starts: list[float] = []
    ends: list[float] = []
    input_tokens = 0
    output_tokens = 0
    token_types = {"generation", "response"}

    for index, item in enumerate(items):
        span_type = _span_type(item)
        span_types.append(span_type)
        data = _span_data(item)
        attributes = _attributes(item)
        duration_ms, start, end, duration_known = _duration(item)
        if start is not None:
            starts.append(start)
        if end is not None:
            ends.append(end)
        error = _error_message(item)
        name = _span_name(item, span_type)
        fields: dict[str, Any] = {
            "span_type": span_type,
            "span_id": str(item.get("id") or item.get("span_id") or ""),
            "parent_span_id": str(item.get("parent_id") or item.get("parent_span_id") or ""),
        }
        if span_type in {"function", "mcp_tools"}:
            fields["tool_name"] = name
        tokens: dict[str, int] = {}
        if span_type in token_types and error is None:
            prompt_tokens, completion_tokens, usage_known = _usage(data, attributes, item)
            if usage_known:
                input_tokens += prompt_tokens
                output_tokens += completion_tokens
                tokens = {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                }
        events.append(
            TraceEvent(
                module=_SPAN_MODULE.get(span_type, "OpenAITrace"),
                action=name,
                status="error" if error else "ok",
                duration_ms=duration_ms,
                error=error,
                fields={**attributes, **fields},
                tokens=tokens,
                duration_known=duration_known,
            )
        )
        output = _span_output(data, attributes)
        if output is not None:
            priority = {"agent": 3, "generation": 2, "response": 2}.get(span_type, 1)
            text = _output_text(output)
            if text:
                outputs.append((priority, index, text))

    final_output = max(outputs, default=(0, 0, ""))[2]
    counts = {name: span_types.count(name) for name in set(span_types)}
    fields_out: dict[str, Any] = {
        "span_count": len(items),
        "agent_span_count": counts.get("agent", 0),
        "llm_call_count": counts.get("generation", 0) + counts.get("response", 0),
        "tool_call_count": counts.get("function", 0) + counts.get("mcp_tools", 0),
        "handoff_count": counts.get("handoff", 0),
        "error_count": sum(1 for event in events if event.error),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
    }
    if starts and ends:
        fields_out["duration_ms"] = round((max(ends) - min(starts)) * 1000, 4)
    first_attributes = _attributes(items[0])
    for source, name in (("agent.workflow.name", "workflow_name"), ("agent.workflow.group_id", "group_id")):
        if source in first_attributes:
            fields_out[name] = first_attributes[source]

    return NormalizedTrace(
        trace_id=trace_id,
        final_output=final_output,
        events=tuple(events),
        fields=fields_out,
        feedback=_feedback(items),
        target_type="agent",
        target_id=target_id,
        target_version=target_version,
        raw={"source": "openai-agents-sdk", "spans": items},
    )


def load_openai_traces(
    path: str | Path,
    *,
    target_id: str = "openai-agent",
    target_version: str = "unknown",
) -> dict[str, NormalizedTrace]:
    """Load a JSONL file of exported spans and group them by ``trace_id``."""
    source = Path(path)
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    with source.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"invalid OpenAI trace at {source}:{line_number}: {error}"
                ) from error
            if not isinstance(item, Mapping):
                raise ValueError(f"OpenAI trace at {source}:{line_number} must be an object")
            trace_id = _trace_id(item)
            if not trace_id:
                raise ValueError(f"OpenAI trace at {source}:{line_number} requires trace_id")
            grouped[trace_id].append(item)
    return {
        trace_id: normalize_openai_spans(
            spans, target_id=target_id, target_version=target_version
        )
        for trace_id, spans in grouped.items()
    }


def _trace_id(item: Mapping[str, Any]) -> str:
    return str(item.get("trace_id") or item.get("traceId") or "").strip()


def _span_data(item: Mapping[str, Any]) -> Mapping[str, Any]:
    value = item.get("span_data")
    return value if isinstance(value, Mapping) else {}


def _attributes(item: Mapping[str, Any]) -> Mapping[str, Any]:
    value = item.get("attributes")
    return value if isinstance(value, Mapping) else {}


def _span_type(item: Mapping[str, Any]) -> str:
    data = _span_data(item)
    if data.get("type"):
        return str(data["type"]).lower()
    kind = _attributes(item).get("inference.observation_kind") or _attributes(item).get(
        "openinference.span.kind"
    )
    return {
        "AGENT": "agent",
        "LLM": "generation",
        "TOOL": "function",
        "GUARDRAIL": "guardrail",
    }.get(str(kind).upper(), "custom")


def _span_name(item: Mapping[str, Any], span_type: str) -> str:
    data = _span_data(item)
    attributes = _attributes(item)
    return str(
        data.get("name")
        or item.get("name")
        or attributes.get("sdk.span.name")
        or attributes.get("tool.name")
        or span_type
    )


def _span_output(data: Mapping[str, Any], attributes: Mapping[str, Any]) -> Any:
    for value in (
        data.get("output"),
        data.get("output_messages"),
        attributes.get("output.value"),
        attributes.get("llm.output_messages"),
        attributes.get("llm.output"),
    ):
        if value is not None:
            return value
    return None


def _output_text(value: Any) -> str:
    """Best-effort conversion of span output (str / messages / object) into text."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, Mapping):
        for key in ("content", "text", "output"):
            if key in value:
                text = _output_text(value[key])
                if text:
                    return text
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if isinstance(value, list):
        for item in reversed(value):
            if isinstance(item, Mapping):
                role = item.get("role")
                if role in (None, "assistant"):
                    content = item.get("content")
                    text = _output_text(content)
                    if text:
                        return text
            elif isinstance(item, str) and item.strip():
                return item
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _error_message(item: Mapping[str, Any]) -> str | None:
    error = item.get("error")
    if isinstance(error, Mapping):
        return str(error.get("message") or "OpenAI span failed") if error else None
    if error:
        return str(error)
    status = item.get("status")
    if isinstance(status, Mapping):
        code = str(status.get("code") or status.get("status") or "").upper()
        if "ERROR" in code or code in {"FAILED", "FAILURE"}:
            return str(status.get("message") or "OpenAI span failed")
    return None


def _duration(item: Mapping[str, Any]) -> tuple[float, float | None, float | None, bool]:
    if item.get("duration_known") is False:
        return 0.0, None, None, False
    if "duration_ms" in item and item.get("duration_ms") is not None:
        parsed = parse_duration_ms(item.get("duration_ms"))
        if parsed is not None:
            return parsed, None, None, True
    start = _timestamp(item.get("started_at", item.get("start_time")))
    end = _timestamp(item.get("ended_at", item.get("end_time")))
    if start is None or end is None or end < start:
        return 0.0, start, end, False
    return (end - start) * 1000, start, end, True


def _timestamp(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        return number / 1000 if number > 10_000_000_000 else number
    if not value:
        return None
    text = str(value).strip().replace(" T", "T")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def _token_count(value: Any) -> int | None:
    return parse_token_count(value)


def _usage(
    data: Mapping[str, Any], attributes: Mapping[str, Any], item: Mapping[str, Any]
) -> tuple[int, int, bool]:
    usage = data.get("usage")
    if not isinstance(usage, Mapping):
        usage = item.get("usage")
    usage = usage if isinstance(usage, Mapping) else {}
    prompt_raw: Any = None
    completion_raw: Any = None
    prompt_present = False
    completion_present = False
    if "input_tokens" in usage and usage.get("input_tokens") is not None:
        prompt_raw = usage.get("input_tokens")
        prompt_present = True
    elif "prompt_tokens" in usage and usage.get("prompt_tokens") is not None:
        prompt_raw = usage.get("prompt_tokens")
        prompt_present = True
    if "output_tokens" in usage and usage.get("output_tokens") is not None:
        completion_raw = usage.get("output_tokens")
        completion_present = True
    elif "completion_tokens" in usage and usage.get("completion_tokens") is not None:
        completion_raw = usage.get("completion_tokens")
        completion_present = True
    if not prompt_present and "llm.token_count.prompt" in attributes:
        prompt_raw = attributes.get("llm.token_count.prompt")
        prompt_present = True
    if not completion_present and "llm.token_count.completion" in attributes:
        completion_raw = attributes.get("llm.token_count.completion")
        completion_present = True
    prompt = _token_count(prompt_raw)
    completion = _token_count(completion_raw)
    if not (prompt_present and completion_present) or prompt is None or completion is None:
        return 0, 0, False
    return prompt, completion, True


def _feedback(items: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    feedback: dict[str, Any] = {}
    for item in items:
        value = item.get("feedback")
        if isinstance(value, Mapping):
            feedback.update(value)
        for key, attribute in _attributes(item).items():
            if str(key).startswith("feedback."):
                feedback[str(key)[len("feedback.") :]] = attribute
    return feedback

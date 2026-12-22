"""Export ProofTrail records as OpenTelemetry OTLP JSON spans.

The output follows the OTLP JSON trace shape and GenAI semantic convention keys
(``gen_ai.*``) so it can be imported into collectors/backends such as Jaeger,
Tempo, Langfuse or Phoenix. No OpenTelemetry SDK dependency is required.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ._version import __version__


def _attr(key: str, value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    return {"key": key, "value": {"stringValue": str(value)}}


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(value)


def _trace_id(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:32]


def _span_id(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def _is_tool_event(event: Mapping[str, Any]) -> bool:
    fields = event.get("fields") or {}
    span_type = fields.get("span_type") or fields.get("kind")
    return (
        span_type == "tool"
        or event.get("module") in {"Tool", "OpenAITool"}
        or bool(fields.get("tool_name"))
    )


def _event_status(event: Mapping[str, Any]) -> dict[str, Any]:
    status_text = str(event.get("status") or "ok").lower()
    failed = bool(event.get("error")) or status_text in {"error", "failed", "failure"}
    if failed:
        message = str(event.get("error") or event.get("action") or "error")
        return {"code": 2, "message": message}
    return {"code": 1}


def trace_to_otlp_spans(
    trace: Any,
    *,
    case_id: str | None = None,
    start_time_ns: int | None = None,
) -> list[dict[str, Any]]:
    """Convert one normalized trace (mapping or NormalizedTrace) into spans."""
    data = trace.as_mapping() if hasattr(trace, "as_mapping") else dict(trace or {})
    original_trace_id = str(data.get("trace_id") or case_id or "trace")
    otlp_trace_id = _trace_id(original_trace_id)
    root_span_id = _span_id(f"{original_trace_id}:root")
    base_ns = start_time_ns if start_time_ns is not None else time.time_ns()
    events = list(data.get("events") or [])

    total_input = 0
    total_output = 0
    for event in events:
        tokens = event.get("tokens") or {}
        total_input += int(tokens.get("prompt_tokens", tokens.get("input_tokens", 0)) or 0)
        total_output += int(
            tokens.get("completion_tokens", tokens.get("output_tokens", 0)) or 0
        )

    spans: list[dict[str, Any]] = []
    cursor = base_ns
    for index, event in enumerate(events):
        duration_ns = max(0, int(float(event.get("duration_ms", 0.0) or 0.0) * 1_000_000))
        event_start = cursor
        event_end = cursor + duration_ns
        cursor = event_end
        fields = event.get("fields") or {}
        is_tool = _is_tool_event(event)
        attributes = [
            _attr("gen_ai.operation.name", "execute_tool" if is_tool else "chat"),
            _attr("prooftrail.module", str(event.get("module") or "")),
            _attr("prooftrail.action", str(event.get("action") or "")),
        ]
        if is_tool:
            tool_name = str(fields.get("tool_name") or event.get("action") or "tool")
            attributes.append(_attr("gen_ai.tool.name", tool_name))
            tool_input = fields.get("tool_input", fields.get("input"))
            if tool_input is not None:
                attributes.append(_attr("prooftrail.tool.input", _text(tool_input)))
            if fields.get("output") is not None:
                attributes.append(_attr("prooftrail.tool.output", _text(fields.get("output"))))
        else:
            tokens = event.get("tokens") or {}
            input_tokens = int(tokens.get("prompt_tokens", tokens.get("input_tokens", 0)) or 0)
            output_tokens = int(
                tokens.get("completion_tokens", tokens.get("output_tokens", 0)) or 0
            )
            if input_tokens or output_tokens:
                attributes.append(_attr("gen_ai.usage.input_tokens", input_tokens))
                attributes.append(_attr("gen_ai.usage.output_tokens", output_tokens))
            if event.get("reason"):
                attributes.append(_attr("prooftrail.reason", str(event.get("reason"))))
        if fields.get("output") is not None and not is_tool:
            attributes.append(_attr("prooftrail.output", _text(fields.get("output"))))
        spans.append(
            {
                "traceId": otlp_trace_id,
                "spanId": _span_id(f"{original_trace_id}:event:{index}"),
                "parentSpanId": root_span_id,
                "name": f"{event.get('module') or 'Step'}.{event.get('action') or 'step'}",
                "kind": 1,
                "startTimeUnixNano": str(event_start),
                "endTimeUnixNano": str(max(event_end, event_start + 1)),
                "attributes": attributes,
                "status": _event_status(event),
            }
        )

    root_attributes = [
        _attr("gen_ai.operation.name", "invoke_agent"),
        _attr("gen_ai.agent.name", str(data.get("target_id") or "agent")),
        _attr("gen_ai.agent.version", str(data.get("target_version") or "unknown")),
        _attr("prooftrail.trace_id", original_trace_id),
        _attr("prooftrail.final_output", _text(data.get("final_output", ""))),
        _attr("gen_ai.usage.input_tokens", total_input),
        _attr("gen_ai.usage.output_tokens", total_output),
    ]
    if case_id:
        root_attributes.append(_attr("prooftrail.case_id", case_id))
    if data.get("feedback"):
        root_attributes.append(_attr("prooftrail.feedback", _text(data.get("feedback"))))
    root_end = max(cursor, base_ns + 1)
    root_span = {
        "traceId": otlp_trace_id,
        "spanId": root_span_id,
        "name": f"invoke_agent {data.get('target_id') or 'agent'}",
        "kind": 1,
        "startTimeUnixNano": str(base_ns),
        "endTimeUnixNano": str(root_end),
        "attributes": root_attributes,
        "status": {"code": 1},
    }
    return [root_span, *spans]


def records_to_otlp(
    records: Sequence[Mapping[str, Any]],
    *,
    service_name: str = "prooftrail",
    start_time_ns: int | None = None,
) -> dict[str, Any]:
    """Convert run records (with ``trace`` mappings) into an OTLP JSON document."""
    base_ns = start_time_ns if start_time_ns is not None else time.time_ns()
    all_spans: list[dict[str, Any]] = []
    offset_ns = 0
    for record in records:
        trace = record.get("trace")
        if not trace:
            continue
        case = record.get("case") or {}
        spans = trace_to_otlp_spans(
            trace,
            case_id=str(case.get("case_id") or ""),
            start_time_ns=base_ns + offset_ns,
        )
        all_spans.extend(spans)
        offset_ns += max(1, len(spans)) * 1_000_000
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [_attr("service.name", service_name)]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "prooftrail", "version": __version__},
                        "spans": all_spans,
                    }
                ],
            }
        ]
    }


def write_otlp_export(
    document: Mapping[str, Any],
    path: str | Path,
    *,
    service_name: str = "prooftrail",
) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = records_to_otlp(
        document.get("results") or [],
        service_name=service_name,
    )
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return output

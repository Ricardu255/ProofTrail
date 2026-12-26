"""Offline replay adapter: turns a recorded trace stored in case metadata into a NormalizedTrace."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..models import (
    EvalCase,
    NormalizedTrace,
    ProjectAdapter,
    Rule,
    RunContext,
    TraceEvent,
    parse_duration_ms,
)


def _event_from_item(item: Mapping[str, Any]) -> TraceEvent:
    step_type = str(item.get("type") or item.get("kind") or "llm").lower()
    name = str(item.get("name") or item.get("action") or step_type)
    output = item.get("output", "")
    ok = bool(item.get("ok", True))
    error = item.get("error")
    if error is None and not ok:
        error = "tool reported failure"
    fields: dict[str, Any] = {}
    step_input = item.get("input")
    if step_type == "tool":
        fields["span_type"] = "tool"
        fields["tool_name"] = name
        if step_input is not None:
            fields["tool_input"] = step_input
    else:
        if step_input is not None:
            fields["input"] = step_input
    if output not in ("", None):
        fields["output"] = output
    module = item.get("module") or ("Tool" if step_type == "tool" else "LLM")
    parsed_duration = parse_duration_ms(item.get("duration_ms"))
    duration_known = parsed_duration is not None and item.get("duration_known") is not False
    raw_tokens = item.get("tokens")
    tokens = dict(raw_tokens) if isinstance(raw_tokens, Mapping) else {}
    return TraceEvent(
        module=str(module),
        action=name,
        status="ok" if ok else "error",
        duration_ms=parsed_duration if parsed_duration is not None else 0.0,
        error=error,
        fields=fields,
        tokens=tokens,
        reason=str(item.get("reason") or ""),
        duration_known=duration_known,
    )


def _replay_call_agent(case: EvalCase, context: RunContext) -> Mapping[str, Any]:
    metadata = case.metadata
    return {
        "trace_id": metadata.get("trace_id") or f"{case.case_id}-replay",
        "trace": metadata.get("trace") or [],
        "final_answer": metadata.get("final_answer", metadata.get("output", "")),
        "fields": metadata.get("trace_fields") or {},
        "feedback": metadata.get("feedback") or {},
        "target_type": metadata.get("target_type", "agent"),
        "target_id": metadata.get("target_id", "replay"),
        "target_version": metadata.get("target_version", "replay"),
    }


def _replay_read_trace(handle: Any, case: EvalCase) -> NormalizedTrace:
    data = dict(handle)
    events: Sequence[Mapping[str, Any]] = data.get("trace") or []
    return NormalizedTrace(
        trace_id=str(data["trace_id"]),
        final_output=data.get("final_answer", ""),
        events=tuple(_event_from_item(item) for item in events),
        fields=dict(data.get("fields") or {}),
        feedback=dict(data.get("feedback") or {}),
        target_type=str(data.get("target_type", "agent")),
        target_id=str(data.get("target_id", "replay")),
        target_version=str(data.get("target_version", "replay")),
    )


def make_replay_adapter(
    name: str = "replay",
    hard_gates: Sequence[Rule] = (),
    soft_quality: Sequence[Rule] = (),
    **kwargs: Any,
) -> ProjectAdapter:
    """Build a ProjectAdapter that replays ``metadata.trace`` / ``metadata.final_answer``."""
    call_agent: Callable[[EvalCase, RunContext], Any] = _replay_call_agent
    read_trace: Callable[[Any, EvalCase], NormalizedTrace] = _replay_read_trace
    return ProjectAdapter(
        name=name,
        call_agent=call_agent,
        read_trace=read_trace,
        hard_gates=tuple(hard_gates),
        soft_quality=tuple(soft_quality),
        **kwargs,
    )

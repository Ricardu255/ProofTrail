"""Simplified adapter factory: wrap a plain Python function as a ProjectAdapter.

Minimal usage::

    from prooftrail.adapters.simple import simple_adapter

    def my_agent(text: str) -> str:
        return "你好，我是助手"

    ADAPTER = simple_adapter("my-agent", my_agent)

The wrapped function receives ``case.input`` and may return:

- ``str``: the final answer (no steps recorded);
- ``dict``: ``{"output": str, "steps": [...], "fields": {...}, "feedback": {...},
  "state": {...}}`` where each step is ``{"type": "llm"|"tool", "name": ...,
  "duration_ms": ..., "tokens": {...}, "ok": ..., "input": ..., "output": ...,
  "reason": ...}``. ``state`` is the final environment snapshot used by
  ``metadata.final_state`` assertions.
"""

from __future__ import annotations

import importlib.util
import inspect
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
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

_OUTPUT_KEYS = ("output", "answer", "final_output", "text")
_STEP_KEYS = ("steps", "events")


def simple_adapter(
    name: str,
    agent: Callable[..., Any],
    *,
    hard_gates: Sequence[Rule] = (),
    soft_quality: Sequence[Rule] = (),
    keyword_gate: bool = True,
    max_concurrency: int | None = None,
    target_type: str = "agent",
    target_id: str | None = None,
    target_version: str = "unknown",
) -> ProjectAdapter:
    """Build a ProjectAdapter from a plain function ``agent(input)``."""
    if not callable(agent):
        raise TypeError("agent must be callable")
    gates = list(hard_gates)
    if keyword_gate:
        gates.append(
            Rule(
                name="expected_keyword",
                actual="final_output",
                operator="contains",
                expected="keyword",
                message="final answer must contain expected.keyword",
                dimension="correctness",
                skip_missing=True,
            )
        )
    takes_context = _takes_two_positional_args(agent)

    def call_agent(case: EvalCase, context: RunContext) -> dict[str, Any]:
        result = agent(case.input, context) if takes_context else agent(case.input)
        return _to_handle(
            result,
            case,
            context,
            target_type=target_type,
            target_id=target_id or name,
            target_version=target_version,
        )

    def read_trace(handle: Any, case: EvalCase) -> NormalizedTrace:
        return _handle_to_trace(handle)

    def read_state(handle: Any, case: EvalCase) -> Any:
        return handle.get("state") if isinstance(handle, Mapping) else None

    return ProjectAdapter(
        name=name,
        call_agent=call_agent,
        read_trace=read_trace,
        hard_gates=tuple(gates),
        soft_quality=tuple(soft_quality),
        max_concurrency=max_concurrency,
        read_state=read_state,
    )


def load_simple_agent(spec: str, **kwargs: Any) -> ProjectAdapter:
    """Load ``path/to/file.py:function`` and wrap it with :func:`simple_adapter`."""
    if ":" not in spec:
        raise ValueError("--agent must be formatted as path/to/file.py:function")
    file_part, func_name = spec.rsplit(":", 1)
    path = Path(file_part).resolve()
    if not path.exists():
        raise FileNotFoundError(f"agent module not found: {path}")
    module_spec = importlib.util.spec_from_file_location("prooftrail_simple_agent", path)
    if module_spec is None or module_spec.loader is None:
        raise ValueError(f"cannot load agent module: {path}")
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    fn = getattr(module, func_name, None)
    if not callable(fn):
        raise ValueError(f"{path} does not export a callable named {func_name!r}")
    kwargs.setdefault("name", f"simple:{func_name}")
    return simple_adapter(agent=fn, **kwargs)


def _takes_two_positional_args(fn: Callable[..., Any]) -> bool:
    try:
        signature = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    positional = [
        parameter
        for parameter in signature.parameters.values()
        if parameter.kind
        in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    return len(positional) >= 2


def _stringify(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(value)


def _to_handle(
    result: Any,
    case: EvalCase,
    context: RunContext,
    *,
    target_type: str,
    target_id: str,
    target_version: str,
) -> dict[str, Any]:
    default_trace_id = f"{context.run_id}-{case.case_id}-{context.attempt}"
    if isinstance(result, Mapping):
        output_raw = next((result[key] for key in _OUTPUT_KEYS if key in result), "")
        steps_raw: list[Any] = []
        for key in _STEP_KEYS:
            if isinstance(result.get(key), list):
                steps_raw = list(result[key])
                break
        if not steps_raw and ("duration_ms" in result or result.get("tokens")):
            inferred: dict[str, Any] = {
                "type": "llm",
                "name": "answer",
                "tokens": result.get("tokens") or {},
            }
            if "duration_ms" in result and result.get("duration_ms") is not None:
                inferred["duration_ms"] = result["duration_ms"]
            if "duration_known" in result:
                inferred["duration_known"] = result["duration_known"]
            steps_raw = [inferred]
        fields = dict(result.get("fields") or {})
        feedback = dict(result.get("feedback") or {})
        trace_id = str(result.get("trace_id") or default_trace_id)
        state = result.get("state")
    else:
        output_raw = result
        steps_raw = []
        fields = {}
        feedback = {}
        trace_id = default_trace_id
        state = None
    return {
        "trace_id": trace_id,
        "output": output_raw if isinstance(output_raw, str) else _stringify(output_raw),
        "steps": steps_raw,
        "fields": fields,
        "feedback": feedback,
        "state": state,
        "target_type": target_type,
        "target_id": target_id,
        "target_version": target_version,
    }


def _step_to_event(item: Any) -> TraceEvent:
    if not isinstance(item, Mapping):
        return TraceEvent(
            module="LLM",
            action="step",
            fields={"output": _stringify(item)},
            duration_known=False,
        )
    step_type = str(item.get("type") or item.get("kind") or "llm").lower()
    name = str(item.get("name") or item.get("action") or step_type)
    ok = bool(item.get("ok", True))
    status = str(item.get("status") or ("ok" if ok else "error"))
    error = item.get("error")
    if error is None and not ok:
        error = "step reported failure"
    fields = dict(item.get("fields") or {})
    if step_type == "tool":
        fields.setdefault("span_type", "tool")
        fields.setdefault("tool_name", name)
        if "input" in item:
            fields.setdefault("tool_input", item["input"])
        module = str(item.get("module") or "Tool")
    else:
        module = str(item.get("module") or "LLM")
    if item.get("output") not in (None, ""):
        fields.setdefault("output", item["output"])
    parsed_duration = parse_duration_ms(item.get("duration_ms"))
    duration_known = parsed_duration is not None and item.get("duration_known") is not False
    raw_tokens = item.get("tokens")
    tokens = dict(raw_tokens) if isinstance(raw_tokens, Mapping) else {}
    return TraceEvent(
        module=module,
        action=name,
        status=status,
        duration_ms=parsed_duration if parsed_duration is not None else 0.0,
        error=str(error) if error is not None else None,
        fields=fields,
        tokens=tokens,
        reason=str(item.get("reason") or ""),
        duration_known=duration_known,
    )


def _handle_to_trace(handle: Mapping[str, Any]) -> NormalizedTrace:
    steps = handle.get("steps") or []
    return NormalizedTrace(
        trace_id=str(handle["trace_id"]),
        final_output=handle.get("output", ""),
        events=tuple(_step_to_event(step) for step in steps),
        fields=dict(handle.get("fields") or {}),
        feedback=dict(handle.get("feedback") or {}),
        target_type=str(handle.get("target_type", "agent")),
        target_id=str(handle.get("target_id", "simple-agent")),
        target_version=str(handle.get("target_version", "unknown")),
    )

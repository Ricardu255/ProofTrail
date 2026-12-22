"""OpenAI-compatible function-calling agent adapter (optional dependency).

Install with ``pip install 'prooftrail[openai]'`` and set ``OPENAI_API_KEY``.
The full tool loop (model -> tool calls -> tool results -> model) is captured as
``NormalizedTrace`` events so every deterministic check and metric works unchanged.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..models import EvalCase, NormalizedTrace, ProjectAdapter, Rule, RunContext, TraceEvent

ToolFn = Callable[[Mapping[str, Any]], Any]


class OpenAIToolAgent:
    def __init__(
        self,
        model: str = "gpt-4o-mini",
        tools: Mapping[str, ToolFn] | None = None,
        tools_spec: Sequence[Mapping[str, Any]] | None = None,
        client: Any = None,
        base_url: str | None = None,
        api_key: str | None = None,
        max_steps: int = 8,
        target_id: str = "openai-agent",
        target_version: str = "unknown",
    ):
        if max_steps < 1:
            raise ValueError("max_steps must be >= 1")
        self.model = model
        self.tools: dict[str, ToolFn] = dict(tools or {})
        self.tools_spec = list(tools_spec or [])
        self._client = client
        self.base_url = base_url or os.environ.get("OPENAI_BASE_URL")
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        self.max_steps = max_steps
        self.target_id = target_id
        self.target_version = target_version

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                from openai import OpenAI
            except ImportError as error:  # pragma: no cover - optional dependency path
                raise RuntimeError(
                    "OpenAI SDK is not installed; run pip install 'prooftrail[openai]'"
                ) from error
            kwargs: dict[str, Any] = {}
            if self.base_url:
                kwargs["base_url"] = self.base_url
            if self.api_key:
                kwargs["api_key"] = self.api_key
            self._client = OpenAI(**kwargs)
        return self._client

    def _initial_messages(self, case: EvalCase) -> list[dict[str, Any]]:
        payload = case.input
        if isinstance(payload, Mapping) and isinstance(payload.get("messages"), list):
            return [dict(message) for message in payload["messages"]]
        messages: list[dict[str, Any]] = []
        if isinstance(payload, Mapping) and payload.get("system"):
            messages.append({"role": "system", "content": str(payload["system"])})
        if isinstance(payload, str):
            content = payload
        elif isinstance(payload, Mapping) and payload.get("message"):
            content = str(payload["message"])
        else:
            content = json.dumps(payload, ensure_ascii=False)
        messages.append({"role": "user", "content": content})
        return messages

    def call_agent(self, case: EvalCase, context: RunContext) -> dict[str, Any]:
        client = self._get_client()
        messages = self._initial_messages(case)
        events: list[dict[str, Any]] = []
        final_content = ""

        for step in range(1, self.max_steps + 1):
            request_kwargs: dict[str, Any] = {"model": self.model, "messages": messages}
            if self.tools_spec:
                request_kwargs["tools"] = self.tools_spec
                request_kwargs["tool_choice"] = "auto"
            started = time.perf_counter()
            response = client.chat.completions.create(**request_kwargs)
            duration_ms = (time.perf_counter() - started) * 1000
            usage = getattr(response, "usage", None)
            tokens = {}
            if usage is not None:
                tokens = {
                    "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                    "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
                }
            message = response.choices[0].message
            content = getattr(message, "content", None) or ""
            tool_calls = list(getattr(message, "tool_calls", None) or [])
            events.append(
                {
                    "kind": "llm",
                    "module": "LLM",
                    "action": f"step_{step}",
                    "output": content,
                    "duration_ms": duration_ms,
                    "tokens": tokens,
                    "reason": "tool_call" if tool_calls else "final_answer",
                }
            )
            assistant_message: dict[str, Any] = {"role": "assistant", "content": content}
            if tool_calls:
                assistant_message["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.function.name,
                            "arguments": call.function.arguments,
                        },
                    }
                    for call in tool_calls
                ]
            messages.append(assistant_message)
            if not tool_calls:
                final_content = content
                break

            for call in tool_calls:
                name = str(call.function.name)
                raw_args = getattr(call.function, "arguments", "") or "{}"
                tool_started = time.perf_counter()
                error_message: str | None = None
                parsed_args: Any = None
                try:
                    parsed_args = (
                        json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                    )
                except (json.JSONDecodeError, TypeError, ValueError) as error:
                    parsed_args = None
                    error_message = f"invalid JSON arguments: {error}"
                if parsed_args is not None and name not in self.tools:
                    error_message = f"unknown tool: {name}"
                if error_message is None:
                    try:
                        result = self.tools[name](parsed_args)
                        output = (
                            result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
                        )
                    except Exception as error:  # tool failures are fed back to the model
                        output = f"{type(error).__name__}: {error}"
                        error_message = output
                else:
                    output = error_message
                events.append(
                    {
                        "kind": "tool",
                        "module": "Tool",
                        "action": name,
                        "tool_name": name,
                        "input": raw_args,
                        "output": output,
                        "ok": error_message is None,
                        "error": error_message,
                        "duration_ms": (time.perf_counter() - tool_started) * 1000,
                    }
                )
                messages.append({"role": "tool", "tool_call_id": call.id, "content": output})

        return {
            "trace_id": f"{context.run_id}-{case.case_id}-{context.attempt}",
            "final_answer": final_content,
            "events": events,
            "fields": {},
            "feedback": {},
            "target_type": "agent",
            "target_id": self.target_id,
            "target_version": self.target_version,
        }

    def read_trace(self, handle: Any, case: EvalCase) -> NormalizedTrace:
        data = dict(handle)
        events = []
        for item in data.get("events", []):
            is_tool = item.get("kind") == "tool"
            fields: dict[str, Any] = {}
            if is_tool:
                fields["span_type"] = "tool"
                fields["tool_name"] = item.get("action")
                fields["tool_input"] = item.get("input")
            if item.get("output") not in ("", None):
                fields["output"] = item.get("output")
            events.append(
                TraceEvent(
                    module=str(item.get("module") or ("Tool" if is_tool else "LLM")),
                    action=str(item.get("action") or item.get("kind") or "step"),
                    status="ok" if item.get("ok", True) else "error",
                    duration_ms=float(item.get("duration_ms", 0.0)),
                    error=item.get("error"),
                    fields=fields,
                    tokens=dict(item.get("tokens") or {}),
                    reason=str(item.get("reason") or ""),
                )
            )
        return NormalizedTrace(
            trace_id=str(data["trace_id"]),
            final_output=data.get("final_answer", ""),
            events=tuple(events),
            fields=dict(data.get("fields") or {}),
            feedback=dict(data.get("feedback") or {}),
            target_type=str(data.get("target_type", "agent")),
            target_id=str(data.get("target_id", self.target_id)),
            target_version=str(data.get("target_version", self.target_version)),
        )


def build_openai_adapter(
    model: str = "gpt-4o-mini",
    tools: Mapping[str, ToolFn] | None = None,
    tools_spec: Sequence[Mapping[str, Any]] | None = None,
    client: Any = None,
    base_url: str | None = None,
    api_key: str | None = None,
    max_steps: int = 8,
    hard_gates: Sequence[Rule] = (),
    soft_quality: Sequence[Rule] = (),
    name: str = "openai-tool-agent",
    max_concurrency: int | None = None,
) -> ProjectAdapter:
    agent = OpenAIToolAgent(
        model=model,
        tools=tools,
        tools_spec=tools_spec,
        client=client,
        base_url=base_url,
        api_key=api_key,
        max_steps=max_steps,
        target_id=name,
    )
    return ProjectAdapter(
        name=name,
        call_agent=agent.call_agent,
        read_trace=agent.read_trace,
        hard_gates=tuple(hard_gates),
        soft_quality=tuple(soft_quality),
        max_concurrency=max_concurrency,
    )

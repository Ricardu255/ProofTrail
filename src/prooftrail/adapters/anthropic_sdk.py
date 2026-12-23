"""Anthropic Claude adapter using the official Anthropic Python SDK (optional dependency).

Install with ``pip install anthropic`` and set ``ANTHROPIC_API_KEY`` (or use an
``ant auth login`` profile / ``ANTHROPIC_AUTH_TOKEN``).

The adapter captures each model turn and tool-use block as normalized trace events
so deterministic checks, cost metrics, diffs and version comparison work unchanged.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..models import EvalCase, NormalizedTrace, ProjectAdapter, Rule, RunContext, TraceEvent

DEFAULT_MODEL = "claude-opus-5-6"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicToolAgent:
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        tools: Sequence[Mapping[str, Any]] | None = None,
        tools_provider: Callable[[EvalCase], Sequence[Mapping[str, Any]]] | None = None,
        tool_executor: Callable[[str, Mapping[str, Any]], Any] | None = None,
        client: Any = None,
        system_prompt: str | None = None,
        max_tokens: int = 16000,
        max_steps: int = 8,
        effort: str = "medium",
        fallbacks: bool = True,
        api_key: str | None = None,
        auth_token: str | None = None,
        headers: Mapping[str, str] | None = None,
        base_url: str | None = None,
        target_id: str = "claude-agent",
        target_version: str = "unknown",
    ):
        if max_steps < 1:
            raise ValueError("max_steps must be >= 1")
        if max_tokens < 1:
            raise ValueError("max_tokens must be >= 1")
        self.model = model
        self.tools = list(tools or [])
        self.tools_provider = tools_provider
        self.tool_executor = tool_executor
        self._client = client
        self.system_prompt = system_prompt
        self.max_tokens = max_tokens
        self.max_steps = max_steps
        self.effort = effort
        self.fallbacks = fallbacks
        self.api_key = api_key
        self.auth_token = auth_token
        self.headers = dict(headers or {})
        self.base_url = base_url if base_url is not None else os.environ.get("ANTHROPIC_BASE_URL")
        self.target_id = target_id
        self.target_version = target_version

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                import anthropic
            except ImportError as error:  # pragma: no cover - optional dependency path
                raise RuntimeError(
                    "Anthropic SDK is not installed; run pip install anthropic"
                ) from error
            kwargs: dict[str, Any] = {}
            if self.auth_token:
                kwargs["auth_token"] = self.auth_token
            elif self.api_key:
                kwargs["api_key"] = self.api_key
            elif os.environ.get("ANTHROPIC_AUTH_TOKEN"):
                kwargs["auth_token"] = os.environ["ANTHROPIC_AUTH_TOKEN"]
            elif os.environ.get("ANTHROPIC_API_KEY"):
                kwargs["api_key"] = os.environ["ANTHROPIC_API_KEY"]
            if self.base_url:
                kwargs["base_url"] = self.base_url
            if self.headers:
                kwargs["default_headers"] = self.headers
            self._client = anthropic.Anthropic(**kwargs)
        return self._client

    def _tools_for(self, case: EvalCase) -> list[dict[str, Any]]:
        source = (
            self.tools_provider(case) if self.tools_provider is not None else self.tools
        )
        return [dict(tool) for tool in source]

    def _initial_messages(self, case: EvalCase) -> list[dict[str, Any]]:
        payload = case.input
        if isinstance(payload, Mapping) and isinstance(payload.get("messages"), list):
            return [dict(message) for message in payload["messages"]]
        messages: list[dict[str, Any]] = []
        if isinstance(payload, Mapping) and payload.get("system"):
            messages.append({"role": "user", "content": str(payload["system"])})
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
        tools = self._tools_for(case)
        messages = self._initial_messages(case)
        events: list[dict[str, Any]] = []
        final_text = ""
        recorded_calls: list[dict[str, Any]] = []

        for step in range(1, self.max_steps + 1):
            request: dict[str, Any] = {
                "model": self.model,
                "max_tokens": self.max_tokens,
                "messages": messages,
                "output_config": {"effort": self.effort},
            }
            if self.system_prompt:
                request["system"] = self.system_prompt
            if tools:
                request["tools"] = tools

            started = time.perf_counter()
            if self.fallbacks:
                request["betas"] = [FALLBACK_BETA]
                request["fallbacks"] = "default"
                response = client.beta.messages.create(**request)
            else:
                response = client.messages.create(**request)
            duration_ms = (time.perf_counter() - started) * 1000
            usage = getattr(response, "usage", None)
            input_tokens = int(getattr(usage, "input_tokens", 0) or 0)
            output_tokens = int(getattr(usage, "output_tokens", 0) or 0)
            cache_read = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
            cache_creation = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
            tokens = {
                # Total processed input tokens (uncached + cache read + cache write).
                "prompt_tokens": input_tokens + cache_read + cache_creation,
                "completion_tokens": output_tokens,
                "input_tokens": input_tokens,
                "cache_read_input_tokens": cache_read,
                "cache_creation_input_tokens": cache_creation,
            }
            content = list(getattr(response, "content", None) or [])
            text_parts: list[str] = []
            tool_blocks: list[Any] = []
            for block in content:
                block_type = getattr(block, "type", None)
                if block_type == "text":
                    text_parts.append(str(getattr(block, "text", "") or ""))
                elif block_type == "tool_use":
                    tool_blocks.append(block)
            stop_reason = str(getattr(response, "stop_reason", "") or "")
            output_text = "\n".join(part for part in text_parts if part)
            events.append(
                {
                    "kind": "llm",
                    "module": "LLM",
                    "action": f"turn_{step}",
                    "output": output_text,
                    "duration_ms": duration_ms,
                    "tokens": tokens,
                    "reason": stop_reason or "unknown",
                    "stop_reason": stop_reason,
                    "request_id": str(getattr(response, "_request_id", "") or ""),
                }
            )
            if not tool_blocks:
                final_text = output_text
                break

            tool_results: list[dict[str, Any]] = []
            for block in tool_blocks:
                name = str(getattr(block, "name", "") or "")
                block_input = getattr(block, "input", {}) or {}
                tool_started = time.perf_counter()
                recorded_calls.append({"name": name, "input": block_input})
                output = ""
                ok = True
                try:
                    if self.tool_executor is not None:
                        result = self.tool_executor(name, block_input)
                        output = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
                    else:
                        output = "not executed"
                except Exception as error:  # tool failures are returned to the model
                    ok = False
                    output = f"{type(error).__name__}: {error}"
                events.append(
                    {
                        "kind": "tool",
                        "module": "Tool",
                        "action": name,
                        "tool_name": name,
                        "input": block_input,
                        "output": output,
                        "ok": ok,
                        "error": None if ok else output,
                        "duration_ms": (time.perf_counter() - tool_started) * 1000,
                    }
                )
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": str(getattr(block, "id", "") or ""),
                        "content": output,
                        **({"is_error": True} if not ok else {}),
                    }
                )

            if step >= self.max_steps:
                break
            messages.append({"role": "assistant", "content": content})
            messages.append({"role": "user", "content": tool_results})

        if not final_text and recorded_calls:
            final_text = json.dumps(recorded_calls, ensure_ascii=False)
        return {
            "trace_id": f"{context.run_id}-{case.case_id}-{context.attempt}",
            "final_output": final_text,
            "events": events,
            "fields": {},
            "feedback": {},
            "target_type": "agent",
            "target_id": self.target_id,
            "target_version": self.target_version,
        }

    def read_trace(self, handle: Any, case: EvalCase) -> NormalizedTrace:
        data = dict(handle)
        events: list[TraceEvent] = []
        for item in data.get("events", []):
            is_tool = item.get("kind") == "tool"
            fields: dict[str, Any] = {}
            if is_tool:
                fields["span_type"] = "tool"
                fields["tool_name"] = item.get("tool_name") or item.get("action")
                fields["tool_input"] = item.get("input", "")
            if item.get("output") not in ("", None):
                fields["output"] = item.get("output")
            if item.get("stop_reason"):
                fields["stop_reason"] = item.get("stop_reason")
            events.append(
                TraceEvent(
                    module=str(item.get("module") or ("Tool" if is_tool else "LLM")),
                    action=str(item.get("action") or item.get("kind") or "step"),
                    status="ok" if item.get("ok", True) else "error",
                    duration_ms=float(item.get("duration_ms", 0.0) or 0.0),
                    error=item.get("error"),
                    fields=fields,
                    tokens=dict(item.get("tokens") or {}),
                    reason=str(item.get("reason") or ""),
                )
            )
        return NormalizedTrace(
            trace_id=str(data["trace_id"]),
            final_output=data.get("final_output", ""),
            events=tuple(events),
            fields=dict(data.get("fields") or {}),
            feedback=dict(data.get("feedback") or {}),
            target_type=str(data.get("target_type", "agent")),
            target_id=str(data.get("target_id", self.target_id)),
            target_version=str(data.get("target_version", self.target_version)),
        )


def build_anthropic_adapter(
    model: str = DEFAULT_MODEL,
    *,
    tools: Sequence[Mapping[str, Any]] | None = None,
    tools_provider: Callable[[EvalCase], Sequence[Mapping[str, Any]]] | None = None,
    tool_executor: Callable[[str, Mapping[str, Any]], Any] | None = None,
    client: Any = None,
    system_prompt: str | None = None,
    max_tokens: int = 16000,
    max_steps: int = 8,
    effort: str = "medium",
    fallbacks: bool = True,
    api_key: str | None = None,
    auth_token: str | None = None,
    headers: Mapping[str, str] | None = None,
    base_url: str | None = None,
    hard_gates: Sequence[Rule] = (),
    soft_quality: Sequence[Rule] = (),
    extra_checks: Any = None,
    name: str = "claude-tool-agent",
    max_concurrency: int | None = None,
) -> ProjectAdapter:
    agent = AnthropicToolAgent(
        model=model,
        tools=tools,
        tools_provider=tools_provider,
        tool_executor=tool_executor,
        client=client,
        system_prompt=system_prompt,
        max_tokens=max_tokens,
        max_steps=max_steps,
        effort=effort,
        fallbacks=fallbacks,
        api_key=api_key,
        auth_token=auth_token,
        headers=headers,
        base_url=base_url,
        target_id=name,
    )
    return ProjectAdapter(
        name=name,
        call_agent=agent.call_agent,
        read_trace=agent.read_trace,
        hard_gates=tuple(hard_gates),
        soft_quality=tuple(soft_quality),
        max_concurrency=max_concurrency,
        extra_checks=extra_checks,
    )

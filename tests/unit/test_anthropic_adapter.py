import json
from types import SimpleNamespace

from prooftrail.adapters.anthropic_sdk import (
    FALLBACK_BETA,
    AnthropicToolAgent,
    build_anthropic_adapter,
)
from prooftrail.models import EvalCase, ProjectAdapter, Rule, RunContext


def _response(content, stop_reason="end_turn", input_tokens=10, output_tokens=5):
    usage = SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens)
    return SimpleNamespace(
        content=content,
        stop_reason=stop_reason,
        usage=usage,
        _request_id="req_test",
    )


def _text(value):
    return SimpleNamespace(type="text", text=value)


def _tool(name, tool_input, block_id="toolu_1"):
    return SimpleNamespace(type="tool_use", name=name, input=tool_input, id=block_id)


class FakeMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0)


class FakeBetaMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0)


class FakeClient:
    def __init__(self, responses):
        self.beta = SimpleNamespace(messages=FakeBetaMessages(responses))
        self.messages = FakeMessages([])
        self.batch = SimpleNamespace(messages=FakeBetaMessages(responses))


def _ctx():
    return RunContext(run_id="run-1", suite="s", source="online", attempt=0, timeout_seconds=5)


def test_anthropic_agent_captures_tool_use_and_fallback_request():
    fake = SimpleNamespace(
        beta=SimpleNamespace(
            messages=FakeBetaMessages(
                [_response([_text("thinking"), _tool("get_weather", {"city": "Paris"})], "tool_use", 100, 20)]
            )
        )
    )
    agent = AnthropicToolAgent(
        model="claude-opus-5-6",
        tools=[{"name": "get_weather", "description": "w", "input_schema": {"type": "object"}}],
        client=fake,
        system_prompt="be useful",
        max_steps=1,
        effort="low",
    )
    case = EvalCase(case_id="c1", input="Weather in Paris?")
    handle = agent.call_agent(case, _ctx())
    trace = agent.read_trace(handle, case)

    assert trace.final_output == json.dumps(
        [{"name": "get_weather", "input": {"city": "Paris"}}], ensure_ascii=False
    )
    assert trace.events[0].module == "LLM"
    assert trace.events[0].tokens["prompt_tokens"] == 100
    assert trace.events[0].tokens["completion_tokens"] == 20
    assert trace.events[0].tokens["cache_read_input_tokens"] == 0
    assert trace.events[1].is_tool
    assert trace.events[1].tool_name == "get_weather"
    assert trace.events[1].fields["tool_input"] == {"city": "Paris"}
    req = fake.beta.messages.requests[0]
    assert req["model"] == "claude-opus-5-6"
    assert req["betas"] == [FALLBACK_BETA]
    assert req["fallbacks"] == "default"
    assert req["output_config"] == {"effort": "low"}
    assert req["system"] == "be useful"
    assert req["tools"][0]["name"] == "get_weather"


def test_anthropic_agent_multi_step_loop_and_tool_executor():
    fake = SimpleNamespace(
        beta=SimpleNamespace(
            messages=FakeBetaMessages(
                [
                    _response([_tool("calc", {"x": 2})], "tool_use"),
                    _response([_text("result is 4")], "end_turn", 20, 8),
                ]
            )
        )
    )
    calls = []

    def executor(name, args):
        calls.append((name, args))
        return {"value": 4}

    agent = AnthropicToolAgent(
        model="claude-opus-5-6",
        tools=[{"name": "calc", "description": "calc", "input_schema": {"type": "object"}}],
        tool_executor=executor,
        client=fake,
        max_steps=3,
    )
    case = EvalCase(case_id="c", input="calc 2*2")
    handle = agent.call_agent(case, _ctx())
    trace = agent.read_trace(handle, case)
    assert calls == [("calc", {"x": 2})]
    assert trace.final_output == "result is 4"
    assert len(fake.beta.messages.requests) == 2
    second_messages = fake.beta.messages.requests[1]["messages"]
    assert second_messages[-1]["role"] == "user"
    assert second_messages[-1]["content"][0]["type"] == "tool_result"
    assert second_messages[-1]["content"][0]["content"] == '{"value": 4}'


def test_anthropic_agent_tool_failure_and_non_fallback_client():
    responses = [_response([_tool("boom", {})], "tool_use"), _response([_text("ok")])]
    client = SimpleNamespace(messages=FakeMessages(responses))
    agent = AnthropicToolAgent(
        tools=[{"name": "boom", "description": "b", "input_schema": {"type": "object"}}],
        tool_executor=lambda name, args: (_ for _ in ()).throw(RuntimeError("boom!")),
        client=client,
        fallbacks=False,
        max_steps=2,
    )
    trace = agent.read_trace(agent.call_agent(EvalCase(case_id="c", input="go"), _ctx()), EvalCase(case_id="c"))
    tool_event = [e for e in trace.events if e.is_tool][0]
    assert tool_event.status == "error"
    assert "boom!" in (tool_event.error or "")
    assert trace.final_output == "ok"
    assert "betas" not in client.messages.requests[0]


def test_build_anthropic_adapter_uses_tools_provider_and_extra_checks():
    fake = SimpleNamespace(
        beta=SimpleNamespace(
            messages=FakeBetaMessages([_response([_tool("search", {"q": "x"})], "tool_use")])
        )
    )
    seen = []

    def provider(case):
        seen.append(case.case_id)
        return [{"name": "search", "description": "s", "input_schema": {"type": "object"}}]

    adapter = build_anthropic_adapter(
        tools_provider=provider,
        client=fake,
        max_steps=1,
        hard_gates=(Rule(name="kw", actual="final_output", operator="contains", value="search"),),
    )
    assert isinstance(adapter, ProjectAdapter)
    handle = adapter.call_agent(EvalCase(case_id="c", input="q"), _ctx())
    assert seen == ["c"]
    assert adapter.read_trace(handle, EvalCase(case_id="c")).tool_calls()[0].tool_name == "search"
    assert adapter.extra_checks is None


def test_anthropic_agent_records_cache_tokens_in_prompt_total():
    usage = SimpleNamespace(
        input_tokens=100,
        output_tokens=20,
        cache_read_input_tokens=300,
        cache_creation_input_tokens=50,
    )
    response = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="ok")],
        stop_reason="end_turn",
        usage=usage,
        _request_id="req",
    )
    client = SimpleNamespace(
        beta=SimpleNamespace(messages=FakeBetaMessages([response])),
        messages=FakeMessages([]),
    )
    agent = AnthropicToolAgent(client=client)
    trace = agent.read_trace(agent.call_agent(EvalCase(case_id="c", input="x"), _ctx()), EvalCase(case_id="c"))
    tokens = trace.events[0].tokens
    assert tokens["prompt_tokens"] == 450
    assert tokens["completion_tokens"] == 20
    assert tokens["cache_read_input_tokens"] == 300
    assert tokens["cache_creation_input_tokens"] == 50

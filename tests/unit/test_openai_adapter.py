import copy
import json
from types import SimpleNamespace

from prooftrail.adapters.openai import OpenAIToolAgent, build_openai_adapter
from prooftrail.models import EvalCase, ProjectAdapter, Rule, RunContext


def _response(content=None, tool_calls=None, prompt_tokens=10, completion_tokens=5):
    message = SimpleNamespace(content=content, tool_calls=tool_calls or [])
    choice = SimpleNamespace(message=message)
    usage = SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)
    return SimpleNamespace(choices=[choice], usage=usage)


def _tool_call(call_id, name, arguments):
    return SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=arguments))


class FakeCompletions:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        return self.responses.pop(0)


class FakeClient:
    def __init__(self, responses):
        self.chat = SimpleNamespace(completions=FakeCompletions(responses))


def _context():
    return RunContext(run_id="run-1", suite="s", source="online", attempt=0, timeout_seconds=5)


def test_openai_agent_executes_tool_loop_and_records_trace():
    client = FakeClient(
        [
            _response(
                content=None,
                tool_calls=[_tool_call("call_1", "calculator", json.dumps({"expr": "6*7"}))],
            ),
            _response(content="The answer is 42"),
        ]
    )
    agent = OpenAIToolAgent(
        model="test-model",
        tools={"calculator": lambda args: str(eval(args["expr"]))},
        tools_spec=[{"type": "function", "function": {"name": "calculator"}}],
        client=client,
    )
    case = EvalCase(case_id="c1", input="What is 6*7?")
    handle = agent.call_agent(case, _context())
    trace = agent.read_trace(handle, case)

    assert trace.final_output == "The answer is 42"
    assert len(client.chat.completions.requests) == 2
    assert client.chat.completions.requests[0]["tools"]
    assert client.chat.completions.requests[1]["messages"][-1] == {
        "role": "tool",
        "tool_call_id": "call_1",
        "content": "42",
    }
    assert trace.tool_calls()[0].tool_name == "calculator"
    assert trace.tool_calls()[0].succeeded
    assert trace.trace_id == "run-1-c1-0"
    llm_events = [e for e in trace.events if not e.is_tool]
    assert llm_events[0].tokens == {"prompt_tokens": 10, "completion_tokens": 5}
    assert llm_events[0].reason == "tool_call"
    assert llm_events[1].reason == "final_answer"


def test_openai_agent_tool_failures_and_bad_arguments_are_recorded_not_fatal():
    client = FakeClient(
        [
            _response(
                tool_calls=[
                    _tool_call("c1", "explode", "{}"),
                    _tool_call("c2", "missing", "{}"),
                    _tool_call("c3", "calc", "not-json"),
                ]
            ),
            _response(content="recovered"),
        ]
    )

    def explode(args):
        raise RuntimeError("tool boom")

    agent = OpenAIToolAgent(
        model="m", tools={"explode": explode, "calc": lambda a: 1}, client=client
    )
    case = EvalCase(case_id="c", input={"message": "hi"})
    trace = agent.read_trace(agent.call_agent(case, _context()), case)
    calls = trace.tool_calls()
    assert [call.tool_name for call in calls] == ["explode", "missing", "calc"]
    assert not any(call.succeeded for call in calls)
    assert "tool boom" in (calls[0].error or "")
    assert "unknown tool" in (calls[1].error or "")
    assert "invalid JSON arguments" in (calls[2].error or "")
    assert trace.final_output == "recovered"


def test_openai_agent_without_tools_and_messages_input():
    client = FakeClient([_response(content="pong")])
    agent = OpenAIToolAgent(model="m", client=client)
    case = EvalCase(
        case_id="c",
        input={"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "ping"}]},
    )
    trace = agent.read_trace(agent.call_agent(case, _context()), case)
    assert trace.final_output == "pong"
    request = client.chat.completions.requests[0]
    assert "tools" not in request
    assert request["messages"][1]["content"] == "ping"


def test_openai_agent_max_steps_stops_tool_loop():
    client = FakeClient(
        [
            _response(tool_calls=[_tool_call("c1", "ping", "{}")]),
            _response(tool_calls=[_tool_call("c2", "ping", "{}")]),
        ]
    )
    agent = OpenAIToolAgent(model="m", tools={"ping": lambda a: "pong"}, client=client, max_steps=2)
    case = EvalCase(case_id="c", input="loop")
    trace = agent.read_trace(agent.call_agent(case, _context()), case)
    assert len(client.chat.completions.requests) == 2
    assert trace.final_output == ""


def test_build_openai_adapter_returns_project_adapter():
    adapter = build_openai_adapter(
        model="m",
        client=FakeClient([_response(content="ok")]),
        hard_gates=[Rule(name="kw", actual="final_output", operator="contains", value="ok")],
    )
    assert isinstance(adapter, ProjectAdapter)
    assert adapter.hard_gates[0].name == "kw"

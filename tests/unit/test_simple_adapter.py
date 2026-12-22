import json

import pytest

from prooftrail import EvalCase, EvaluationEngine, ResultStore
from prooftrail.adapters.simple import load_simple_agent, simple_adapter


@pytest.fixture
def store(tmp_path):
    st = ResultStore(tmp_path / "eval.db")
    yield st
    st.close()


def test_simple_adapter_wraps_plain_function_and_checks_keyword(store):
    adapter = simple_adapter("plain", lambda text: "你好，我是助手" if "介绍" in text else "不知道")
    cases = [
        EvalCase.from_dict({"id": "c1", "input": "介绍一下", "expected": {"keyword": "助手"}}),
        EvalCase.from_dict({"id": "c2", "input": "订机票", "expected": {"keyword": "无法"}}),
    ]
    doc = EvaluationEngine(adapter, store).run_suite(cases, suite="s")
    by_id = {record["case"]["case_id"]: record for record in doc["results"]}
    assert by_id["c1"]["hard_pass"] is True
    assert by_id["c2"]["hard_pass"] is False
    assert doc["summary"]["task_success_rate"] == 0.5


def test_simple_adapter_keyword_gate_can_be_disabled_and_skips_missing_keyword(store):
    adapter = simple_adapter("nogate", lambda text: "whatever", keyword_gate=False)
    case = EvalCase.from_dict({"id": "c1", "input": "x", "expected": {"keyword": "missing"}})
    doc = EvaluationEngine(adapter, store).run_suite([case], suite="s")
    assert doc["results"][0]["hard_pass"] is True

    auto = simple_adapter("auto", lambda text: "hello")
    no_keyword = EvalCase.from_dict({"id": "c2", "input": "x"})
    doc = EvaluationEngine(auto, store).run_suite([no_keyword], suite="s")
    assert doc["results"][0]["hard_pass"] is True
    checks = {c["name"]: c for c in doc["results"][0]["checks"]}
    assert "skipped" in checks["expected_keyword"]["message"]


def test_simple_adapter_supports_context_argument():
    seen = {}

    def agent(text, context):
        seen["text"] = text
        seen["run_id"] = context.run_id
        seen["attempt"] = context.attempt
        return f"echo: {text}"

    adapter = simple_adapter("ctx", agent, keyword_gate=False)

    class Ctx:
        run_id = "run-1"
        attempt = 0

    handle = adapter.call_agent(EvalCase.from_dict({"id": "c", "input": {"q": 1}}), Ctx())
    trace = adapter.read_trace(handle, EvalCase.from_dict({"id": "c"}))
    assert seen == {"text": {"q": 1}, "run_id": "run-1", "attempt": 0}
    assert trace.final_output == "echo: {'q': 1}"


def test_simple_adapter_accepts_dict_with_steps_tools_tokens_and_fields(store):
    def agent(text):
        return {
            "output": "Q4 营收 200万",
            "steps": [
                {
                    "type": "llm",
                    "name": "plan",
                    "duration_ms": 100,
                    "tokens": {"prompt_tokens": 10, "completion_tokens": 5},
                    "reason": "先调用搜索",
                },
                {
                    "type": "tool",
                    "name": "search",
                    "input": "Q4 营收",
                    "output": "Q4 营收 200万",
                    "duration_ms": 50,
                    "ok": True,
                },
                {
                    "type": "llm",
                    "name": "answer",
                    "duration_ms": 80,
                    "tokens": {"prompt_tokens": 20, "completion_tokens": 10},
                },
            ],
            "fields": {"route": "A"},
            "feedback": {"explicit_negative": False},
        }

    adapter = simple_adapter("steps", agent)
    case = EvalCase.from_dict(
        {
            "id": "c1",
            "input": "Q4 营收",
            "expected": {"keyword": "200万"},
            "metadata": {
                "tool_behavior": {
                    "required_tools": ["search"],
                    "expected_tool_calls": ["search"],
                    "no_tool_errors": True,
                }
            },
        }
    )
    doc = EvaluationEngine(adapter, store).run_suite([case], suite="s")
    record = doc["results"][0]
    assert record["hard_pass"] is True
    checks = {c["name"]: c for c in record["checks"]}
    assert checks["tool_sequence"]["passed"]
    assert checks["required_tools"]["passed"]
    assert doc["summary"]["tools"]["total_calls"] == 1
    assert doc["summary"]["tokens"]["input"] == 30
    assert doc["summary"]["tokens"]["output"] == 15
    trace = record["trace"]
    assert trace["fields"]["route"] == "A"
    tool_event = [e for e in trace["events"] if e["module"] == "Tool"][0]
    assert tool_event["fields"]["tool_name"] == "search"
    assert tool_event["fields"]["output"] == "Q4 营收 200万"


def test_simple_adapter_failed_tool_step_and_compact_tokens(store):
    def agent(text):
        return {
            "output": "failed",
            "steps": [{"type": "tool", "name": "read_file", "ok": False}],
        }

    adapter = simple_adapter("failing", agent, keyword_gate=False)
    doc = EvaluationEngine(adapter, store).run_suite([EvalCase.from_dict({"id": "c"})], suite="s")
    record = doc["results"][0]
    assert record["hard_pass"] is True
    failed_events = [
        e for e in record["trace"]["events"] if e["status"] == "error"
    ]
    assert len(failed_events) == 1
    assert failed_events[0]["error"] == "step reported failure"
    assert record["soft_warning_count"] >= 1

    compact = simple_adapter(
        "compact",
        lambda text: {"output": "ok", "duration_ms": 25, "tokens": {"input_tokens": 7, "output_tokens": 3}},
        keyword_gate=False,
    )
    doc = EvaluationEngine(compact, store).run_suite([EvalCase.from_dict({"id": "d"})], suite="s")
    trace = doc["results"][0]["trace"]
    assert len(trace["events"]) == 1
    assert trace["events"][0]["tokens"] == {"input_tokens": 7, "output_tokens": 3}
    assert doc["summary"]["tokens"]["total"] == 10


def test_load_simple_agent_from_file_and_errors(tmp_path):
    module_path = tmp_path / "my_agent.py"
    module_path.write_text(
        "def respond(text):\n"
        "    return 'hello ' + str(text)\n",
        encoding="utf-8",
    )
    adapter = load_simple_agent(f"{module_path}:respond")
    handle = adapter.call_agent(EvalCase.from_dict({"id": "c", "input": "world"}), _context())
    trace = adapter.read_trace(handle, EvalCase.from_dict({"id": "c"}))
    assert trace.final_output == "hello world"
    assert adapter.name == "simple:respond"

    with pytest.raises(ValueError, match="path/to/file.py:function"):
        load_simple_agent("no_colon_here")
    with pytest.raises(FileNotFoundError):
        load_simple_agent(f"{tmp_path / 'missing.py'}:respond")
    with pytest.raises(ValueError, match="does not export a callable"):
        load_simple_agent(f"{module_path}:nope")


def _context():
    from prooftrail import RunContext

    return RunContext(run_id="r", suite="s", source="online", attempt=0, timeout_seconds=5)


def test_simple_adapter_returns_json_string_for_non_string_output():
    adapter = simple_adapter(
        "obj", lambda text: {"output": {"k": [1, 2]}}, keyword_gate=False
    )
    handle = adapter.call_agent(EvalCase.from_dict({"id": "c"}), _context())
    trace = adapter.read_trace(handle, EvalCase.from_dict({"id": "c"}))
    assert json.loads(trace.final_output) == {"k": [1, 2]}

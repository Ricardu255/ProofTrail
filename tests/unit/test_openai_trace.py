import json

import pytest

from prooftrail.models import NormalizedTrace
from prooftrail.openai_trace import load_openai_traces, normalize_openai_spans


def _spans():
    return [
        {
            "id": "span-1",
            "trace_id": "trace-1",
            "span_data": {"type": "agent", "name": "SalesAgent"},
            "started_at": 1000,
            "ended_at": 1500,
            "attributes": {"agent.workflow.name": "sales-workflow"},
        },
        {
            "id": "span-2",
            "trace_id": "trace-1",
            "parent_id": "span-1",
            "span_data": {"type": "generation", "name": "plan"},
            "duration_ms": 200,
            "span_data_tokens": None,
            "attributes": {"llm.token_count.prompt": 100, "llm.token_count.completion": 50},
        },
        {
            "id": "span-3",
            "trace_id": "trace-1",
            "parent_id": "span-1",
            "span_data": {
                "type": "function",
                "name": "search",
                "output": "result text",
            },
            "duration_ms": 50,
        },
        {
            "id": "span-4",
            "trace_id": "trace-1",
            "span_data": {"type": "response", "name": "final"},
            "attributes": {
                "llm.output_messages": [
                    {"role": "assistant", "content": "Final answer"},
                ]
            },
            "usage": {"input_tokens": 20, "output_tokens": 10},
            "started_at": "2026-01-01T00:00:00Z",
            "ended_at": "2026-01-01T00:00:00.5Z",
            "feedback": {"explicit_negative": True},
        },
    ]


def test_normalize_openai_spans_builds_normalized_trace():
    trace = normalize_openai_spans(_spans(), target_id="sales", target_version="v2")
    assert isinstance(trace, NormalizedTrace)
    assert trace.trace_id == "trace-1"
    assert trace.final_output == "Final answer"
    assert trace.target_id == "sales"
    assert trace.target_version == "v2"
    assert trace.feedback == {"explicit_negative": True}
    assert trace.fields["span_count"] == 4
    assert trace.fields["llm_call_count"] == 2
    assert trace.fields["tool_call_count"] == 1
    assert trace.fields["input_tokens"] == 120
    assert trace.fields["output_tokens"] == 60
    assert trace.fields["total_tokens"] == 180
    assert trace.fields["workflow_name"] == "sales-workflow"

    tools = trace.tool_calls()
    assert len(tools) == 1
    assert tools[0].tool_name == "search"
    assert tools[0].succeeded
    assert trace.events[0].module == "OpenAIAgent"
    assert trace.events[1].module == "OpenAILLM"
    assert trace.events[1].tokens == {"prompt_tokens": 100, "completion_tokens": 50}
    response_event = trace.events[3]
    assert response_event.duration_ms == 500.0
    assert response_event.tokens == {"prompt_tokens": 20, "completion_tokens": 10}
    assert response_event.fields["span_id"] == "span-4"
    assert response_event.fields["parent_span_id"] == ""


def test_normalize_openai_spans_detects_errors_and_usage_in_span_data():
    spans = [
        {
            "trace_id": "trace-2",
            "span_data": {"type": "generation", "name": "answer", "usage": {"prompt_tokens": 7, "completion_tokens": 3}},
            "duration_ms": 10,
        },
        {
            "trace_id": "trace-2",
            "span_data": {"type": "function", "name": "flaky"},
            "status": {"code": "ERROR", "message": "tool exploded"},
        },
    ]
    trace = normalize_openai_spans(spans)
    assert trace.fields["error_count"] == 1
    assert trace.fields["input_tokens"] == 7
    assert trace.fields["output_tokens"] == 3
    failed = trace.tool_calls()[0]
    assert not failed.succeeded
    assert failed.error == "tool exploded"


def test_normalize_openai_spans_handles_observation_kind_and_feedback_attributes():
    spans = [
        {
            "trace_id": "trace-3",
            "span_data": {"name": "generate"},
            "attributes": {
                "inference.observation_kind": "LLM",
                "llm.output": "hello",
                "feedback.rephrased": True,
            },
        }
    ]
    trace = normalize_openai_spans(spans)
    assert trace.final_output == "hello"
    assert trace.events[0].module == "OpenAILLM"
    assert trace.events[0].action == "generate"
    assert trace.feedback == {"rephrased": True}


def test_normalize_openai_spans_validation():
    with pytest.raises(ValueError, match="at least one span"):
        normalize_openai_spans([])
    with pytest.raises(ValueError, match="exactly one trace_id"):
        normalize_openai_spans([{"trace_id": "a"}, {"trace_id": "b"}])
    with pytest.raises(ValueError, match="exactly one trace_id"):
        normalize_openai_spans([{"trace_id": ""}])


def test_load_openai_traces_groups_jsonl(tmp_path):
    path = tmp_path / "spans.jsonl"
    lines = _spans() + [
        {
            "trace_id": "trace-other",
            "span_data": {"type": "response", "name": "answer"},
            "attributes": {"llm.output": "other trace"},
        }
    ]
    path.write_text(
        "\n".join(json.dumps(item) for item in lines) + "\n", encoding="utf-8"
    )
    traces = load_openai_traces(path, target_id="shop")
    assert set(traces) == {"trace-1", "trace-other"}
    assert traces["trace-1"].final_output == "Final answer"
    assert traces["trace-other"].final_output == "other trace"
    assert traces["trace-1"].target_id == "shop"


def test_load_openai_traces_rejects_malformed_lines(tmp_path):
    bad_json = tmp_path / "bad.jsonl"
    bad_json.write_text("{not-json}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid OpenAI trace"):
        load_openai_traces(bad_json)

    not_object = tmp_path / "list.jsonl"
    not_object.write_text("[1, 2]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="must be an object"):
        load_openai_traces(not_object)

    missing = tmp_path / "missing.jsonl"
    missing.write_text('{"span_data": {"type": "agent"}}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="requires trace_id"):
        load_openai_traces(missing)

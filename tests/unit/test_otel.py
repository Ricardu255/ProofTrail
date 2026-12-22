import json

from prooftrail.models import NormalizedTrace, TraceEvent
from prooftrail.otel import records_to_otlp, trace_to_otlp_spans, write_otlp_export


def _attrs(span):
    result = {}
    for item in span["attributes"]:
        value = item["value"]
        key = item["key"]
        if "stringValue" in value:
            result[key] = value["stringValue"]
        elif "intValue" in value:
            result[key] = int(value["intValue"])
        elif "doubleValue" in value:
            result[key] = value["doubleValue"]
        elif "boolValue" in value:
            result[key] = value["boolValue"]
    return result


def _trace():
    return NormalizedTrace(
        trace_id="trace-abc",
        final_output="answer",
        target_id="my-agent",
        target_version="v2",
        events=(
            TraceEvent(
                module="LLM",
                action="plan",
                duration_ms=100.0,
                tokens={"prompt_tokens": 50, "completion_tokens": 20},
                reason="plan first",
                fields={"output": "need search"},
            ),
            TraceEvent(
                module="Tool",
                action="search",
                duration_ms=50.0,
                fields={
                    "span_type": "tool",
                    "tool_name": "search",
                    "tool_input": {"q": "x"},
                    "output": "result",
                },
            ),
        ),
    )


def test_trace_to_otlp_spans_structure_and_attributes():
    spans = trace_to_otlp_spans(_trace(), case_id="case-1", start_time_ns=1000)
    assert len(spans) == 3
    root = spans[0]
    assert len(root["traceId"]) == 32
    assert len(root["spanId"]) == 16
    assert "parentSpanId" not in root
    assert root["startTimeUnixNano"] == "1000"
    root_attrs = _attrs(root)
    assert root_attrs["gen_ai.operation.name"] == "invoke_agent"
    assert root_attrs["gen_ai.agent.name"] == "my-agent"
    assert root_attrs["gen_ai.agent.version"] == "v2"
    assert root_attrs["prooftrail.case_id"] == "case-1"
    assert root_attrs["gen_ai.usage.input_tokens"] == 50
    assert root_attrs["gen_ai.usage.output_tokens"] == 20

    llm_span, tool_span = spans[1], spans[2]
    assert llm_span["parentSpanId"] == root["spanId"]
    assert tool_span["traceId"] == root["traceId"]
    assert _attrs(llm_span)["gen_ai.operation.name"] == "chat"
    assert _attrs(llm_span)["gen_ai.usage.input_tokens"] == 50
    assert _attrs(llm_span)["prooftrail.reason"] == "plan first"
    tool_attrs = _attrs(tool_span)
    assert tool_attrs["gen_ai.operation.name"] == "execute_tool"
    assert tool_attrs["gen_ai.tool.name"] == "search"
    assert tool_attrs["prooftrail.tool.input"] == '{"q": "x"}'
    assert tool_attrs["prooftrail.tool.output"] == "result"
    assert llm_span["status"]["code"] == 1
    # deterministic IDs
    assert trace_to_otlp_spans(_trace(), start_time_ns=1)[0]["spanId"] == root["spanId"]


def test_trace_to_otlp_spans_error_status_and_records_export(tmp_path):
    error_trace = NormalizedTrace(
        trace_id="t2",
        final_output="",
        events=(
            TraceEvent(module="Tool", action="bad", status="error", error="boom", fields={"tool_name": "bad"}),
        ),
    )
    spans = trace_to_otlp_spans(error_trace, start_time_ns=0)
    assert spans[1]["status"]["code"] == 2
    assert "boom" in spans[1]["status"]["message"]

    document = {
        "results": [
            {"case": {"case_id": "c1"}, "trace": _trace().as_mapping()},
            {"case": {"case_id": "c2"}, "trace": None},
        ]
    }
    out = write_otlp_export(document, tmp_path / "traces.otlp.json")
    payload = json.loads(out.read_text(encoding="utf-8"))
    resource = payload["resourceSpans"][0]
    assert resource["resource"]["attributes"][0]["key"] == "service.name"
    spans = resource["scopeSpans"][0]["spans"]
    assert len(spans) == 3
    assert resource["scopeSpans"][0]["scope"]["name"] == "prooftrail"
    assert all(span["traceId"] == spans[0]["traceId"] for span in spans)


def test_records_to_otlp_offsets_cases():
    document = {
        "results": [
            {"case": {"case_id": "c1"}, "trace": _trace().as_mapping()},
            {"case": {"case_id": "c2"}, "trace": _trace().as_mapping()},
        ]
    }
    payload = records_to_otlp(document["results"], start_time_ns=0)
    spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert len(spans) == 6
    # second case starts after first case's spans
    assert int(spans[3]["startTimeUnixNano"]) >= int(spans[0]["startTimeUnixNano"])

"""Example adapter: a tiny real (in-process) agent with no external dependencies."""

from typing import Any

from prooftrail import EvalCase, NormalizedTrace, ProjectAdapter, Rule, RunContext, TraceEvent


def call_agent(case: EvalCase, context: RunContext) -> dict[str, Any]:
    payload = case.input if isinstance(case.input, dict) else {"message": str(case.input)}
    message = str(payload.get("message", ""))
    return {
        "trace_id": f"{context.run_id}-{case.case_id}-{context.attempt}",
        "output": f"echo: {message}",
        "route": "ECHO",
        "events": [{"module": "EchoAgent", "action": "reply", "duration_ms": 1.0}],
    }


def read_trace(handle: dict[str, Any], case: EvalCase) -> NormalizedTrace:
    return NormalizedTrace(
        trace_id=str(handle["trace_id"]),
        final_output=handle["output"],
        events=tuple(TraceEvent(**event) for event in handle["events"]),
        fields={"route": handle["route"]},
        target_id="echo",
        target_version="1",
    )


ADAPTER = ProjectAdapter(
    name="echo",
    call_agent=call_agent,
    read_trace=read_trace,
    hard_gates=(
        Rule(
            name="route",
            actual="fields.route",
            expected="route",
            dimension="correctness",
            suspected_modules=("Router",),
        ),
    ),
    soft_quality=(
        Rule(
            name="echo_prefix",
            actual="final_output",
            operator="contains",
            value="echo:",
            dimension="correctness",
        ),
    ),
)

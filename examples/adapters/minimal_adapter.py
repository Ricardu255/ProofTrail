"""最小可运行适配器示例：把你自己的 Agent 接入 ProofTrail。

只需要实现两件事：
1. call_agent(case, context)：拿用例输入去调用你的 Agent，返回结果；
2. read_trace(handle, case)：把 Agent 的结果转成标准轨迹 NormalizedTrace。
"""

import time

from prooftrail import EvalCase, NormalizedTrace, ProjectAdapter, Rule, RunContext, TraceEvent


class MyAgent:
    """这里假装是一个你自己的 Agent。"""

    def run(self, text: str) -> str:
        if "介绍" in text:
            return "你好，我是你的智能助手。"
        return "我不确定怎么回答。"


def call_agent(case: EvalCase, context: RunContext):
    started = time.perf_counter()
    answer = MyAgent().run(str(case.input))
    duration_ms = (time.perf_counter() - started) * 1000
    return {
        "trace_id": f"{context.run_id}-{case.case_id}",
        "answer": answer,
        "steps": [{"name": "answer", "duration_ms": duration_ms}],
    }


def read_trace(handle, case: EvalCase) -> NormalizedTrace:
    events = tuple(
        TraceEvent(module="LLM", action=step["name"], duration_ms=step["duration_ms"])
        for step in handle["steps"]
    )
    return NormalizedTrace(
        trace_id=handle["trace_id"],
        final_output=handle["answer"],
        events=events,
        target_id="minimal-agent",
        target_version="v1",
    )


ADAPTER = ProjectAdapter(
    name="minimal-agent",
    call_agent=call_agent,
    read_trace=read_trace,
    hard_gates=(
        Rule(
            name="expected_keyword",
            actual="final_output",
            operator="contains",
            expected="keyword",
            dimension="correctness",
        ),
    ),
)

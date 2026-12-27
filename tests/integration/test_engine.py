import threading
import time
from collections import defaultdict
from pathlib import Path

import pytest

from prooftrail import (
    EvalCase,
    EvaluationEngine,
    NormalizedTrace,
    ProjectAdapter,
    ResultStore,
    Rule,
    TraceEvent,
    load_adapter,
    load_cases,
)
from prooftrail.datasets import case_manifest, manifest_digest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def store(tmp_path):
    st = ResultStore(tmp_path / "eval.db")
    yield st
    st.close()


def test_smoke_example_runs_end_to_end(store):
    cases = load_cases(ROOT / "examples" / "cases" / "smoke.json")
    adapter = load_adapter(ROOT / "examples" / "adapters" / "replay_adapter.py")
    engine = EvaluationEngine(adapter, store, workers=2)
    doc = engine.run_suite(cases, suite="smoke", source="offline")

    assert doc["status"] == "passed"
    assert doc["case_count"] == 9
    assert doc["hard_failures"] == 0
    summary = doc["summary"]
    assert summary["task_success_rate"] == 1.0
    assert summary["task_success_ci95"][0] > 0.6
    assert summary["pass_at_k"][-1]["k"] == 2
    assert summary["pass_at_k"][-1]["pass_at_k"] == 1.0
    assert summary["pass_at_k"][-1]["pass_all_at_k"] == 1.0
    assert summary["tools"]["sequence_match"]["total"] == 9
    assert summary["tools"]["sequence_match"]["rate"] == 1.0
    assert summary["soft_warning_total"] == 1  # failed tool call in sales-003
    assert summary["checks"]["by_dimension"]["tool_use"]["pass_rate"] == 1.0
    assert summary["checks"]["by_dimension"]["correctness"]["pass_rate"] == 1.0
    assert summary["semantic_advisory"]["answer_relevance"]["judged"] == 0
    assert set(summary["scenarios"]) == {"normal", "robustness", "grounding", "security", "simple"}
    assert store.get_run(doc["run_id"])["status"] == "passed"
    assert doc["run"]["dataset_digest"] == manifest_digest(case_manifest(cases))


def test_suite_returns_input_order_when_results_are_saved_out_of_order(store, monkeypatch):
    # Both futures can be done before wait() returns, even with one worker.
    def reverse_batch(futures, *, return_when):
        batch = list(futures)
        for future in batch:
            future.result()
        return list(reversed(batch)), set()

    monkeypatch.setattr("prooftrail.engine.wait", reverse_batch)
    cases = [EvalCase(case_id=key) for key in ("z", "a", "m")]
    adapter = ProjectAdapter(
        name="order",
        call_agent=lambda case, ctx: case.case_id,
        read_trace=lambda handle, case: NormalizedTrace(trace_id=handle, final_output=handle),
    )
    doc = EvaluationEngine(adapter, store, workers=1).run_suite(cases, suite="s")
    assert [row["case"]["case_id"] for row in doc["results"]] == ["z", "a", "m"]


def test_extra_checks_hook_appends_custom_checks(store):
    from prooftrail import CheckResult

    def call_agent(case, context):
        return {"trace_id": f"{case.case_id}-{context.attempt}", "output": "hello world"}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    def custom(case, trace):
        return [
            CheckResult(
                layer="outcome",
                level="hard",
                name="contains_world",
                passed="world" in str(trace.final_output),
                actual=trace.final_output,
                expected="world",
                message="custom outcome check",
                dimension="correctness",
            )
        ]

    adapter = ProjectAdapter(
        name="custom", call_agent=call_agent, read_trace=read_trace, extra_checks=custom
    )
    doc = EvaluationEngine(adapter, store).run_suite([EvalCase(case_id="c1")], suite="s")
    record = doc["results"][0]
    assert record["hard_pass"] is True
    checks = {c["name"]: c for c in record["checks"]}
    assert checks["contains_world"]["layer"] == "outcome"
    assert checks["contains_world"]["passed"] is True
    with pytest.raises(TypeError):
        ProjectAdapter(name="bad", call_agent=call_agent, read_trace=read_trace, extra_checks="x")


def test_duplicate_trace_ids_fail_the_run(store):
    def call_agent(case, context):
        return {"trace_id": "same-id", "output": case.case_id}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    adapter = ProjectAdapter(name="dup", call_agent=call_agent, read_trace=read_trace)
    engine = EvaluationEngine(adapter, store, workers=2)
    doc = engine.run_suite([EvalCase(case_id="a"), EvalCase(case_id="b")], suite="s")

    assert doc["status"] == "failed"
    assert doc["hard_failures"] == 2
    for record in doc["results"]:
        assert not record["hard_pass"]
        names = [check["name"] for check in record["checks"]]
        assert "unique_trace_id" in names


def test_retries_record_transient_and_permanent_failures(store):
    lock = threading.Lock()
    attempts = defaultdict(int)
    active = 0
    max_active = 0

    def call_agent(case, context):
        nonlocal active, max_active
        with lock:
            attempts[case.case_id] += 1
            active += 1
            max_active = max(max_active, active)
        try:
            time.sleep(0.005)
            if case.case_id.startswith("flaky") and context.attempt == 0:
                raise RuntimeError("transient")
            if case.case_id.startswith("perm"):
                raise RuntimeError("permanent")
            return {"trace_id": f"{case.case_id}-{context.attempt}", "output": "ok"}
        finally:
            with lock:
                active -= 1

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    adapter = ProjectAdapter(
        name="flaky", call_agent=call_agent, read_trace=read_trace, idempotent_retries=True
    )
    engine = EvaluationEngine(adapter, store, workers=4, retries=1)
    cases = (
        [EvalCase(case_id=f"flaky-{i}") for i in range(4)]
        + [EvalCase(case_id="perm-1")]
        + [EvalCase(case_id=f"ok-{i}") for i in range(20)]
    )
    doc = engine.run_suite(cases, suite="s")

    assert doc["case_count"] == 25
    assert doc["hard_failures"] == 1
    assert doc["status"] == "failed"
    by_id = {record["case"]["case_id"]: record for record in doc["results"]}
    assert by_id["perm-1"]["error"] == "permanent"
    assert by_id["perm-1"]["checks"][0]["name"] == "execution_error"
    assert all(by_id[f"flaky-{i}"]["hard_pass"] for i in range(4))
    assert all(attempts[f"flaky-{i}"] == 2 for i in range(4))
    assert attempts["perm-1"] == 2
    assert 1 < max_active <= 4


def test_case_timeout_is_reported_as_failed_case(store):
    def call_agent(case, context):
        if case.case_id == "slow":
            time.sleep(0.3)
        return {"output": "ok"}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=case.case_id, final_output=handle["output"])

    adapter = ProjectAdapter(name="slow", call_agent=call_agent, read_trace=read_trace)
    engine = EvaluationEngine(adapter, store, workers=2, timeout_seconds=0.05)
    doc = engine.run_suite([EvalCase(case_id="fast"), EvalCase(case_id="slow")], suite="s")
    by_id = {record["case"]["case_id"]: record for record in doc["results"]}
    assert by_id["fast"]["hard_pass"]
    assert not by_id["slow"]["hard_pass"]
    assert "timeout" in (by_id["slow"]["error"] or "")


def test_resume_rejects_partial_manifest_before_reusing_a_changed_case(store):
    from prooftrail.store import run_cases

    calls = []
    adapter = ProjectAdapter(
        name="manifest",
        call_agent=lambda case, context: calls.append(case.case_id),
        read_trace=lambda handle, case: NormalizedTrace(case.case_id, "ok"),
    )
    engine = EvaluationEngine(adapter, store, run_identity="v1")
    cases = [EvalCase("a"), EvalCase("b")]
    engine.run_suite(cases, "s", run_id="first")
    with store.engine.begin() as connection:
        connection.execute(run_cases.delete().where(run_cases.c.case_id == "b"))
    with pytest.raises(ValueError, match="stored.*manifest"):
        engine.run_suite([cases[0], EvalCase("b", input="changed")], "s", run_id="first", resume=True)
    assert calls == ["a", "b"]
    assert store.get_run("first")["status"] == "passed"


def test_resume_reuses_completed_cases_and_validates_identity(store):
    calls = defaultdict(int)
    lock = threading.Lock()

    def call_agent(case, context):
        with lock:
            calls[case.case_id] += 1
        return {"output": "ok"}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=case.case_id, final_output=handle["output"])

    adapter = ProjectAdapter(name="resume", call_agent=call_agent, read_trace=read_trace)
    engine = EvaluationEngine(adapter, store, run_identity="target-v1")
    a = EvalCase.from_dict({"id": "a", "input": "one", "expected": {"k": 1}})
    b = EvalCase.from_dict({"id": "b", "input": "two", "expected": {"k": 2}})

    first = engine.run_suite([a], suite="s", run_id="r1")
    assert first["case_count"] == 1
    resumed = engine.run_suite([a, b], suite="s", run_id="r1", resume=True)
    assert resumed["case_count"] == 2
    assert calls["a"] == 1
    assert calls["b"] == 1

    changed = EvalCase.from_dict({"id": "a", "input": "one", "expected": {"k": 99}})
    with pytest.raises(ValueError, match="changed case_id"):
        engine.run_suite([changed, b], suite="s", run_id="r1", resume=True)

    other_identity = EvaluationEngine(adapter, store, run_identity="target-v2")
    with pytest.raises(ValueError, match="configuration changed"):
        other_identity.run_suite([a], suite="s", run_id="r1", resume=True)

    no_identity = EvaluationEngine(adapter, store)
    with pytest.raises(ValueError, match="requires a stable run_identity"):
        no_identity.run_suite([a], suite="s", run_id="r1", resume=True)
    with pytest.raises(ValueError, match="explicit run_id"):
        engine.run_suite([a], suite="s", resume=True)


def test_release_stops_at_first_failing_stage(store):
    def call_agent(case, context):
        return {"trace_id": f"{case.case_id}-{context.attempt}", "output": case.input}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    gate = Rule(name="kw", actual="final_output", operator="contains", expected="keyword")
    adapter = ProjectAdapter(name="rel", call_agent=call_agent, read_trace=read_trace, hard_gates=(gate,))
    engine = EvaluationEngine(adapter, store)

    def case(case_id, text):
        return EvalCase.from_dict({"id": case_id, "input": text, "expected": {"keyword": text}})

    regression = [case("r1", "ok")]
    smoke = [EvalCase.from_dict({"id": "s1", "input": "bad", "expected": {"keyword": "ok"}})]
    full = [case("f1", "fine")]
    failed = engine.run_release(
        [("regression", regression), ("smoke", smoke), ("full", full)], release_id="rel-fail"
    )
    assert failed["status"] == "failed"
    assert [stage["suite"] for stage in failed["stages"]] == ["regression", "smoke"]
    assert store.get_run("rel-fail-full") is None

    passed = engine.run_release(
        [("regression", regression), ("smoke", [case("s1", "ok")]), ("full", full)],
        release_id="rel-pass",
    )
    assert passed["status"] == "passed"
    assert len(passed["stages"]) == 3


class FailingReviewer:
    def request_json(self, prompt):
        return {"verdict": "FAIL", "score": 0.0, "reason": "not good"}


class DiagnosisReviewer:
    def __init__(self):
        self.prompts = []

    def request_json(self, prompt):
        self.prompts.append(prompt)
        return {
            "failure_type": "prompt",
            "summary": "answer missed required keyword",
            "suspected_modules": ["Responder"],
            "suggestion": "add keyword instruction",
        }


def test_failure_diagnosis_is_advisory_and_only_for_failed_checks(store):
    def call_agent(case, context):
        return {"trace_id": case.case_id, "output": "bad" if case.case_id == "fail" else "expected"}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    gate = Rule(name="kw", actual="final_output", operator="contains", value="expected")
    adapter = ProjectAdapter(name="diag", call_agent=call_agent, read_trace=read_trace, hard_gates=(gate,))
    reviewer = DiagnosisReviewer()
    engine = EvaluationEngine(adapter, store, reviewer=reviewer)
    cases = [EvalCase(case_id="pass"), EvalCase(case_id="fail")]
    doc = engine.run_suite(cases, suite="s")
    by_id = {record["case"]["case_id"]: record for record in doc["results"]}
    assert by_id["pass"]["llm_review"] == {}
    diagnosis = by_id["fail"]["llm_review"]["diagnosis"]
    assert diagnosis["authoritative"] is False
    assert diagnosis["failure_type"] == "prompt"
    assert by_id["fail"]["hard_pass"] is False
    assert len(reviewer.prompts) == 1


def test_semantic_judge_is_advisory_only(store):
    def call_agent(case, context):
        return {"output": "answer"}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=case.case_id, final_output=handle["output"])

    adapter = ProjectAdapter(name="sem", call_agent=call_agent, read_trace=read_trace)
    engine = EvaluationEngine(adapter, store, reviewer=FailingReviewer())
    case = EvalCase.from_dict(
        {
            "id": "c1",
            "input": {"message": "question"},
            "metadata": {"semantic_evaluators": ["answer_relevance"]},
        }
    )
    doc = engine.run_suite([case], suite="s")
    record = doc["results"][0]
    assert record["hard_pass"] is True
    assert record["llm_review"]["authoritative"] is False
    assert record["llm_review"]["semantic_evaluators"][0]["verdict"] == "FAIL"
    assert doc["summary"]["semantic_advisory"]["answer_relevance"]["pass_rate"] == 0.0
    assert doc["summary"]["checks"]["total"] == 2  # trace_id + final_output only


def test_trials_consistency_and_pass_at_k(store):
    lock = threading.Lock()
    counters = defaultdict(int)

    def call_agent(case, context):
        with lock:
            counters[case.case_id] += 1
            n = counters[case.case_id]
        return {"output": f"xA-{n}" if n == 1 else "xB-2"}

    def read_trace(handle, case):
        return NormalizedTrace(
            trace_id=case.case_id,
            final_output=handle["output"],
            events=(
                TraceEvent(
                    module="LLM",
                    action="answer",
                    duration_ms=50.0,
                    tokens={"prompt_tokens": 10, "completion_tokens": 5},
                ),
            ),
        )

    gate = Rule(name="kw", actual="final_output", operator="contains", value="x")
    adapter = ProjectAdapter(name="trials", call_agent=call_agent, read_trace=read_trace, hard_gates=(gate,))
    engine = EvaluationEngine(adapter, store)
    case = EvalCase.from_dict({"id": "t1", "input": "x", "metadata": {"trials": 2}})
    doc = engine.run_suite([case], suite="s")
    record = doc["results"][0]
    assert record["hard_pass"] is True
    assert record["trial_hard_passes"] == [True, True]
    consistency = {c["name"]: c for c in record["checks"] if c["layer"] == "consistency"}
    assert set(consistency) == {"consistent_output", "consistent_tool_calls"}
    assert not consistency["consistent_output"]["passed"]
    assert consistency["consistent_tool_calls"]["passed"]
    summary = doc["summary"]
    assert summary["reliability"]["trial_agreement_rate"] == 1.0
    assert summary["reliability"]["output_consistency"]["pass_rate"] == 0.5
    assert summary["pass_at_k"][-1]["pass_at_k"] == 1.0
    assert len(record["trial_metrics"]) == 2
    assert summary["reliability"]["trials_total"] == 2
    assert summary["tokens"]["input"] == 20
    assert summary["tokens"]["output"] == 10
    assert summary["latency"]["agent"]["mean_ms"] == 50.0

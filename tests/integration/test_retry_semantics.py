"""Phase E: separate call failure, read failure and unknown-outcome timeouts."""

from __future__ import annotations

import threading
import time
from collections import Counter

import pytest

from prooftrail import EvalCase, EvaluationEngine, NormalizedTrace, ProjectAdapter, ResultStore


def _case(case_id: str = "c1", metadata=None):
    return EvalCase.from_dict({"id": case_id, "input": "x", "metadata": metadata or {}})


def test_safe_reread_retries_failed_trace_read_on_same_handle(tmp_path):
    calls = 0
    reads = 0
    handles = []

    def call_agent(case, context):
        nonlocal calls
        calls += 1
        return {"handle": "h1"}

    def read_trace(handle, case):
        nonlocal reads
        reads += 1
        handles.append(handle)
        if reads == 1:
            raise RuntimeError("read_trace exploded")
        return NormalizedTrace(trace_id="t1", final_output="ok")

    adapter = ProjectAdapter(name="reread", call_agent=call_agent, read_trace=read_trace)
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store, retries=1).run_suite([_case()], suite="s")
    record = doc["results"][0]
    assert record["hard_pass"] is True
    assert calls == 1
    assert reads == 2
    assert handles == [{"handle": "h1"}, {"handle": "h1"}]
    assert record["trace"]["trace_id"] == "t1"


def test_read_state_failure_rereads_state_only_and_preserves_trace(tmp_path):
    state = {"calls": 0, "calls_total": 0}
    trace_reads = 0

    def call_agent(case, context):
        state["calls"] += 1
        return {"handle": 1}

    def read_trace(handle, case):
        nonlocal trace_reads
        trace_reads += 1
        return NormalizedTrace(trace_id="trace-1", final_output="ok")

    def read_state(handle, case):
        state["calls_total"] += 1
        if state["calls_total"] == 1:
            raise RuntimeError("state read failed")
        return {"done": True}

    adapter = ProjectAdapter(
        name="state-reread",
        call_agent=call_agent,
        read_trace=read_trace,
        read_state=read_state,
    )
    case = _case(metadata={"final_state": {"done": True}})
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store, retries=1).run_suite([case], suite="s")
    record = doc["results"][0]
    assert record["hard_pass"] is True
    assert state["calls"] == 1
    assert trace_reads == 1
    assert state["calls_total"] == 2
    assert record["state"] == {"done": True}

    # Exhausted state reads still keep the already obtained trace.
    state2 = {"calls": 0, "state_reads": 0}

    def call_agent2(case, context):
        state2["calls"] += 1
        return {"handle": 2}

    def read_trace2(handle, case):
        return NormalizedTrace(trace_id="trace-preserved", final_output="ok")

    def read_state2(handle, case):
        state2["state_reads"] += 1
        raise RuntimeError("state always broken")

    adapter2 = ProjectAdapter(
        name="state-fail",
        call_agent=call_agent2,
        read_trace=read_trace2,
        read_state=read_state2,
    )
    with ResultStore(tmp_path / "eval2.db") as store:
        doc2 = EvaluationEngine(adapter2, store, retries=1).run_suite([case], suite="s")
    record2 = doc2["results"][0]
    assert record2["hard_pass"] is False
    assert state2["calls"] == 1
    assert state2["state_reads"] == 2
    assert record2["trace"]["trace_id"] == "trace-preserved"
    assert record2["traces_count"] == 1
    assert "state always broken" in (record2["error"] or "")
    failure_messages = [item["message"] for item in record2["trial_failures"]]
    assert any("read_state failed (RuntimeError)" in message for message in failure_messages)
    assert any("retry budget exhausted" in message for message in failure_messages)
    assert all("state always broken" not in message for message in failure_messages)


def test_non_rereadable_adapter_stops_and_reports_reason(tmp_path):
    calls = 0
    reads = 0

    def call_agent(case, context):
        nonlocal calls
        calls += 1
        return {"handle": "h"}

    def read_trace(handle, case):
        nonlocal reads
        reads += 1
        raise RuntimeError("read failed")

    adapter = ProjectAdapter(
        name="no-reread",
        call_agent=call_agent,
        read_trace=read_trace,
        reread_safe=False,
    )
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store, retries=2).run_suite([_case()], suite="s")
    record = doc["results"][0]
    assert record["hard_pass"] is False
    assert calls == 1
    assert reads == 1
    message = (record["error"] or "") + " ".join(
        item["message"] for item in record["trial_failures"]
    )
    assert "safe re-read" in message.lower() or "reread_safe" in message.lower()


def test_zero_retry_does_not_reread(tmp_path):
    calls = 0
    reads = 0

    def call_agent(case, context):
        nonlocal calls
        calls += 1
        return {"handle": "h"}

    def read_trace(handle, case):
        nonlocal reads
        reads += 1
        raise RuntimeError("read failed")

    adapter = ProjectAdapter(name="zero-retry", call_agent=call_agent, read_trace=read_trace)
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store, retries=0).run_suite([_case()], suite="s")
    record = doc["results"][0]
    assert record["hard_pass"] is False
    assert calls == 1
    assert reads == 1
    assert "read failed" in (record["error"] or "")


def test_read_exception_is_retried_but_read_thread_timeout_is_terminal(tmp_path):
    # A read that raises TimeoutError is an ordinary failed read and may be re-read.
    reads = 0

    def call_agent(case, context):
        return {"handle": "h"}

    def read_raises(handle, case):
        nonlocal reads
        reads += 1
        if reads == 1:
            raise TimeoutError("adapter read timeout")
        return NormalizedTrace(trace_id="recovered", final_output="ok")

    adapter = ProjectAdapter(name="read-exc", call_agent=call_agent, read_trace=read_raises)
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store, retries=1).run_suite([_case()], suite="s")
    assert doc["results"][0]["hard_pass"] is True
    assert reads == 2

    # A read thread that is still running at the framework timeout is unknown,
    # so it is not retried; its late result must not overwrite the saved failure.
    release = threading.Event()
    read_started = threading.Event()
    late_done = threading.Event()
    calls = 0
    hung_reads = 0

    def call_agent2(case, context):
        nonlocal calls
        calls += 1
        return {"handle": "h2"}

    def read_hangs(handle, case):
        nonlocal hung_reads
        hung_reads += 1
        read_started.set()
        release.wait(timeout=5)
        late_done.set()
        return NormalizedTrace(trace_id="late-result", final_output="late")

    adapter2 = ProjectAdapter(name="read-hang", call_agent=call_agent2, read_trace=read_hangs)
    db = tmp_path / "hang.db"
    with ResultStore(db) as store:
        doc2 = EvaluationEngine(adapter2, store, retries=1, timeout_seconds=0.05).run_suite(
            [_case()], suite="s", run_id="hang-run"
        )
    record2 = doc2["results"][0]
    assert read_started.is_set()
    assert record2["hard_pass"] is False
    assert "timeout" in (record2["error"] or "").lower()
    assert calls == 1
    assert hung_reads == 1
    release.set()
    assert late_done.wait(timeout=5)
    time.sleep(0.05)
    with ResultStore(db) as reopened:
        reloaded = reopened.load_document("hang-run")["results"][0]
    assert reloaded["hard_pass"] is False
    assert reloaded["trace"] is None
    assert "timeout" in (reloaded["error"] or "").lower()
    assert calls == 1 and hung_reads == 1


def test_call_timeout_is_not_replayed_by_default_and_late_result_is_ignored(tmp_path):
    release = threading.Event()
    started = threading.Event()
    late_done = threading.Event()
    calls = 0

    def call_agent(case, context):
        nonlocal calls
        calls += 1
        started.set()
        release.wait(timeout=5)
        late_done.set()
        return {"trace_id": "late", "output": "late"}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    adapter = ProjectAdapter(name="call-hang", call_agent=call_agent, read_trace=read_trace)
    db = tmp_path / "eval.db"
    with ResultStore(db) as store:
        doc = EvaluationEngine(adapter, store, retries=1, timeout_seconds=0.05).run_suite(
            [_case()], suite="s", run_id="call-hang-run"
        )
    record = doc["results"][0]
    assert started.is_set()
    assert record["hard_pass"] is False
    assert "timeout" in (record["error"] or "").lower()
    assert calls == 1
    release.set()
    assert late_done.wait(timeout=5)
    time.sleep(0.05)
    with ResultStore(db) as reopened:
        reloaded = reopened.load_document("call-hang-run")["results"][0]
    assert reloaded["hard_pass"] is False
    assert reloaded["trace"] is None
    assert calls == 1


def test_opt_in_idempotent_replay_after_timeout_discards_late_result(tmp_path):
    release = threading.Event()
    started = threading.Event()
    late_done = threading.Event()
    calls = 0
    seen = []

    def call_agent(case, context):
        nonlocal calls
        calls += 1
        seen.append((context.trial, context.attempt))
        if calls == 1:
            started.set()
            release.wait(timeout=5)
            late_done.set()
            return {"trace_id": "late-first-attempt", "output": "late"}
        return {"trace_id": f"fresh-{context.attempt}", "output": "ok"}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    adapter = ProjectAdapter(
        name="idempotent",
        call_agent=call_agent,
        read_trace=read_trace,
        idempotent_retries=True,
    )
    db = tmp_path / "eval.db"
    with ResultStore(db) as store:
        doc = EvaluationEngine(adapter, store, retries=1, timeout_seconds=0.05).run_suite(
            [_case()], suite="s", run_id="replay-run"
        )
    record = doc["results"][0]
    assert started.is_set()
    assert record["hard_pass"] is True
    assert record["trace"]["trace_id"] == "fresh-1"
    assert calls == 2
    assert seen == [(1, 0), (1, 1)]
    release.set()
    assert late_done.wait(timeout=5)
    time.sleep(0.05)
    with ResultStore(db) as reopened:
        reloaded = reopened.load_document("replay-run")["results"][0]
    assert reloaded["hard_pass"] is True
    assert reloaded["trace"]["trace_id"] == "fresh-1"


def test_explicit_transient_and_permanent_failures_need_idempotent_adapter(tmp_path):
    attempts = Counter()

    def call_agent(case, context):
        attempts[case.case_id] += 1
        if case.case_id == "flaky" and context.attempt == 0:
            raise RuntimeError("transient")
        if case.case_id == "perm":
            raise RuntimeError("permanent")
        return {"trace_id": f"{case.case_id}-{context.attempt}", "output": "ok"}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    adapter = ProjectAdapter(
        name="idempotent",
        call_agent=call_agent,
        read_trace=read_trace,
        idempotent_retries=True,
    )
    cases = [_case("flaky"), _case("perm")]
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store, retries=1).run_suite(cases, suite="s")
    by_id = {record["case"]["case_id"]: record for record in doc["results"]}
    assert by_id["flaky"]["hard_pass"] is True
    assert by_id["perm"]["hard_pass"] is False
    assert by_id["perm"]["error"] == "permanent"
    assert attempts["flaky"] == 2
    assert attempts["perm"] == 2

    # Default adapters are not replayed after a call exception.
    calls = 0

    def unsafe_call(case, context):
        nonlocal calls
        calls += 1
        raise RuntimeError("maybe already wrote")

    adapter_unsafe = ProjectAdapter(
        name="unsafe", call_agent=unsafe_call, read_trace=read_trace
    )
    with ResultStore(tmp_path / "eval2.db") as store:
        doc2 = EvaluationEngine(adapter_unsafe, store, retries=2).run_suite(
            [_case("x")], suite="s"
        )
    record = doc2["results"][0]
    assert calls == 1
    assert record["hard_pass"] is False
    message = (record["error"] or "") + " ".join(
        item["message"] for item in record["trial_failures"]
    )
    assert "idempotent_retries" in message or "not retried" in message.lower()


@pytest.mark.parametrize(
    "failure",
    [
        "call_value_error",
        "call_type_error",
        "read_bad_type",
        "read_value_error",
    ],
)
def test_type_and_config_errors_are_not_retried(tmp_path, failure):
    calls = 0
    reads = 0

    def call_agent(case, context):
        nonlocal calls
        calls += 1
        if failure == "call_value_error":
            raise ValueError("bad config")
        if failure == "call_type_error":
            raise TypeError("bad type")
        return {"handle": "h"}

    def read_trace(handle, case):
        nonlocal reads
        reads += 1
        if failure == "read_bad_type":
            return "not a trace"  # type: ignore[return-value]
        if failure == "read_value_error":
            raise ValueError("bad read config")
        return NormalizedTrace(trace_id="t", final_output="ok")

    adapter = ProjectAdapter(
        name="non-retryable",
        call_agent=call_agent,
        read_trace=read_trace,
        idempotent_retries=True,
        reread_safe=True,
    )
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store, retries=2).run_suite([_case()], suite="s")
    record = doc["results"][0]
    assert record["hard_pass"] is False
    assert calls == 1
    if failure.startswith("read"):
        assert reads == 1


def test_two_trials_have_independent_budgets_and_distinct_context(tmp_path):
    seen_calls = []
    reads_per_handle = Counter()
    handles = {}

    def call_agent(case, context):
        seen_calls.append((context.trial, context.attempt))
        handle = f"h-{context.trial}"
        handles[handle] = context.trial
        return {"handle": handle}

    def read_trace(handle, case):
        key = handle["handle"]
        reads_per_handle[key] += 1
        if reads_per_handle[key] == 1:
            raise RuntimeError("first read fails per trial")
        return NormalizedTrace(
            trace_id=f"trace-trial-{handles[key]}", final_output="ok"
        )

    adapter = ProjectAdapter(name="trials", call_agent=call_agent, read_trace=read_trace)
    case = _case(metadata={"trials": 2})
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store, retries=1).run_suite([case], suite="s")
    record = doc["results"][0]
    assert record["hard_pass"] is True
    assert record["trial_hard_passes"] == [True, True]
    assert record["traces_count"] == 2
    assert seen_calls == [(1, 0), (2, 0)]
    assert reads_per_handle == {"h-1": 2, "h-2": 2}
    assert record["trial_metrics"][0]["tokens_known"] is False


def test_timeout_budget_is_shared_across_stages_within_one_attempt(tmp_path, monkeypatch):
    from unittest.mock import Mock

    from prooftrail import engine

    # Measure the waits requested by the engine, independent of DB and CI latency.
    clock = Mock(wraps=time)
    clock.monotonic.return_value = 0.0
    monkeypatch.setattr(engine, "time", clock)
    waits = []
    receive = engine._StageWorker.receive

    def receive_stage(worker, timeout):
        waits.append(timeout)
        if len(waits) == 2:
            return None  # simulate a read that exhausts its remaining budget
        return receive(worker, timeout)

    monkeypatch.setattr(engine._StageWorker, "receive", receive_stage)

    def call_agent(case, context):
        clock.monotonic.return_value = 4.0
        return {"handle": "h"}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id="t", final_output="ok")

    adapter = ProjectAdapter(name="slow-stages", call_agent=call_agent, read_trace=read_trace)
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store, retries=0, timeout_seconds=6).run_suite(
            [_case()], suite="s"
        )
    record = doc["results"][0]
    assert waits == [6.0, 2.0]
    assert record["hard_pass"] is False
    assert "read_trace timeout" in record["error"]

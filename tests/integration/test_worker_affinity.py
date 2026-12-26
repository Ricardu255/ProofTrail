"""Review item 1: stages of one attempt must share a worker thread."""

from __future__ import annotations

import sqlite3
import threading

from prooftrail import EvalCase, EvaluationEngine, NormalizedTrace, ProjectAdapter, ResultStore


def test_sqlite_handle_created_in_call_agent_is_readable_with_timeout(tmp_path):
    def call_agent(case, context):
        return sqlite3.connect(":memory:")

    def read_trace(conn, case):
        with conn:
            row = conn.execute("select 1").fetchone()
        conn.close()
        return NormalizedTrace(trace_id="test", final_output=str(row[0]))

    adapter = ProjectAdapter(name="db", call_agent=call_agent, read_trace=read_trace)
    with ResultStore(tmp_path / "results.db") as store:
        for timeout in (0, 5):
            document = EvaluationEngine(
                adapter, store, workers=1, retries=0, timeout_seconds=timeout
            ).run_suite([EvalCase(case_id=f"x-{timeout}")], suite="s")
            record = document["results"][0]
            assert document["status"] == "passed", (timeout, record.get("error"))
            assert record["error"] is None
            assert record["trace"]["final_output"] == "1"


def test_call_read_and_read_state_and_reread_stay_on_the_same_thread(tmp_path):
    threads: dict[str, set[int]] = {"call": set(), "read": set(), "state": set()}
    calls = 0
    reads = 0

    def call_agent(case, context):
        nonlocal calls
        calls += 1
        threads["call"].add(threading.get_ident())
        return sqlite3.connect(":memory:")

    def read_trace(conn, case):
        nonlocal reads
        reads += 1
        threads["read"].add(threading.get_ident())
        if reads == 1:
            raise RuntimeError("transient read failure")
        row = conn.execute("select 42").fetchone()
        return NormalizedTrace(trace_id="t1", final_output=str(row[0]))

    def read_state(conn, case):
        threads["state"].add(threading.get_ident())
        row = conn.execute("select 7").fetchone()
        conn.close()
        return {"value": row[0]}

    adapter = ProjectAdapter(
        name="db-reread", call_agent=call_agent, read_trace=read_trace, read_state=read_state
    )
    case = EvalCase.from_dict(
        {"id": "x", "input": "go", "metadata": {"final_state": {"value": 7}}}
    )
    with ResultStore(tmp_path / "results.db") as store:
        document = EvaluationEngine(
            adapter, store, workers=1, retries=1, timeout_seconds=5
        ).run_suite([case], suite="s")
    record = document["results"][0]
    assert document["status"] == "passed", record.get("error")
    assert calls == 1
    assert reads == 2
    assert len(threads["call"]) == 1
    assert threads["call"] == threads["read"] == threads["state"]
    assert record["trace"]["final_output"] == "42"
    assert record["state"] == {"value": 7}

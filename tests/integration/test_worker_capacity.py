"""A timeout must not free a permit while an adapter still owns it."""

import threading

import pytest

from prooftrail import EvalCase, EvaluationEngine, NormalizedTrace, ProjectAdapter, ResultStore


@pytest.mark.parametrize(("limit", "expected"), [(None, 2), (1, 1)])
def test_blocked_calls_are_bounded_across_runs_and_capacity_recovers(tmp_path, limit, expected):
    release = threading.Event()
    threads = []

    def call(case, context):
        threads.append(threading.current_thread())
        release.wait(10)
        return case.case_id

    adapter = ProjectAdapter(
        name="blocked",
        call_agent=call,
        read_trace=lambda handle, case: NormalizedTrace(handle, "ok"),
        max_concurrency=limit,
    )
    with ResultStore(tmp_path / "eval.db") as store:
        engine = EvaluationEngine(adapter, store, workers=1, timeout_seconds=0.15)
        try:
            results = [
                engine.run_suite([EvalCase(str(i))], suite="blocked")["results"][0]
                for i in range(4)
            ]
            assert len(threads) == expected
            assert all(not row["hard_pass"] for row in results)
            assert "capacity" in results[-1]["error"]
        finally:
            release.set()
            for thread in threads:
                thread.join(2)
                assert not thread.is_alive()
        recovered = engine.run_suite([EvalCase("healthy")], suite="ok")
        assert recovered["status"] == "passed"
        assert len(threads) == expected + 1


def test_idempotent_retry_cannot_bypass_adapter_limit(tmp_path):
    release = threading.Event()
    attempts = []

    def call(case, context):
        attempts.append(context.attempt)
        release.wait(10)
        return "late"

    adapter = ProjectAdapter(
        name="retry",
        call_agent=call,
        read_trace=lambda handle, case: NormalizedTrace(handle, "ok"),
        max_concurrency=1,
        idempotent_retries=True,
    )
    try:
        with ResultStore(tmp_path / "eval.db") as store:
            engine = EvaluationEngine(adapter, store, retries=3, timeout_seconds=0.2)
            row = engine.run_suite([EvalCase("one")], suite="retry")["results"][0]
            assert attempts == [0]
            assert not row["hard_pass"] and "capacity" in row["error"]
    finally:
        release.set()

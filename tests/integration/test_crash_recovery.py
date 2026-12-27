"""Exercise real process death and database rollback against isolated SQLite files."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import event
from sqlalchemy.exc import OperationalError

from prooftrail import EvalCase, EvaluationEngine, NormalizedTrace, ProjectAdapter, ResultStore
from prooftrail.locking import exclusive_file_lock


def _run(store, calls, resume=False):
    adapter = ProjectAdapter(
        name="recovery",
        call_agent=lambda case, context: calls.append(case.case_id),
        read_trace=lambda handle, case: NormalizedTrace(case.case_id, "ok"),
    )
    return EvaluationEngine(adapter, store, run_identity="same").run_suite(
        [EvalCase(str(i)) for i in range(5)], suite="suite", run_id="test", resume=resume
    )


def _resume(store):
    committed = {r["case"]["case_id"] for r in store.list_results("test")}
    assert len(committed) == 2
    calls = []
    doc = _run(store, calls, resume=True)
    assert doc["status"] == "passed"
    assert len(calls) == 3
    assert set(calls) == set("01234") - committed
    assert [r["case"]["case_id"] for r in doc["results"]] == list("01234")


def test_resume_immediately_after_process_exit(tmp_path, monkeypatch):
    monkeypatch.delenv("PROOFTRAIL_DATABASE_URL", raising=False)
    db = tmp_path / "crash.db"
    child = subprocess.run([sys.executable, str(Path(__file__).resolve()), str(db)], timeout=25)
    assert child.returncode == 42
    with ResultStore(db) as store:
        _resume(store)


def test_live_lock_cannot_be_stolen_after_stale_interval(tmp_path):
    path = tmp_path / "live.lock"
    with exclusive_file_lock(path):
        with pytest.raises(TimeoutError):
            with exclusive_file_lock(path, timeout=0.05, stale_after=0):
                pytest.fail("second writer acquired a live lock")


def test_second_process_cannot_resume_while_first_writer_is_active(tmp_path):
    path = tmp_path / "busy.lock"
    with exclusive_file_lock(path):
        child = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), str(path), "contend"], timeout=25
        )
        assert child.returncode == 43
    with exclusive_file_lock(path, timeout=0):
        pass


def test_database_failure_rolls_back_partial_batch_then_resumes(tmp_path, monkeypatch):
    monkeypatch.delenv("PROOFTRAIL_DATABASE_URL", raising=False)
    writes = 0

    def fail_after_insert(conn, cursor, statement, parameters, context, executemany):
        nonlocal writes
        if statement.startswith("INSERT INTO case_results"):
            writes += 1
            if writes == 3:
                raise OperationalError(statement, None, OSError("injected outage"))

    with ResultStore(tmp_path / "outage.db") as store:
        event.listen(store.engine, "after_cursor_execute", fail_after_insert)
        with pytest.raises(OperationalError, match="injected outage"):
            _run(store, [])
        event.remove(store.engine, "after_cursor_execute", fail_after_insert)
        _resume(store)


if __name__ == "__main__":
    if sys.argv[2:] == ["contend"]:
        try:
            with exclusive_file_lock(Path(sys.argv[1]), timeout=0.05):
                sys.exit(1)
        except TimeoutError:
            sys.exit(43)

    class CrashAfterCommit(ResultStore):
        def save_cases(self, run_id, records):
            super().save_cases(run_id, records)
            os._exit(42)  # Deliberately bypass context managers and Python finalizers.

    with CrashAfterCommit(sys.argv[1]) as store:
        _run(store, [])

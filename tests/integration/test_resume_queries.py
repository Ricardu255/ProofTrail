"""Resuming a run must not require a database round trip per case."""

import pytest
from sqlalchemy import event

from prooftrail import EvalCase, EvaluationEngine, NormalizedTrace, ProjectAdapter, ResultStore


@pytest.mark.parametrize("count", [2, 40])
def test_resume_queries_do_not_scale_with_case_count(tmp_path, monkeypatch, count):
    monkeypatch.delenv("PROOFTRAIL_DATABASE_URL", raising=False)
    calls = []
    queries = []
    manifest_inserts = []

    def count_queries(conn, cursor, statement, parameters, context, many):
        if "case_results" in statement and statement.startswith("SELECT"):
            queries.append(statement)
        if statement.startswith("INSERT INTO run_cases"):
            manifest_inserts.append(statement)

    adapter = ProjectAdapter(
        name="queries",
        call_agent=lambda case, ctx: calls.append(case.case_id),
        read_trace=lambda handle, case: NormalizedTrace(case.case_id, "ok"),
    )
    with ResultStore(tmp_path / "resume.db") as store:
        engine = EvaluationEngine(adapter, store, run_identity="same")
        cases = [EvalCase(str(i)) for i in range(count)]
        engine.run_suite(cases, "suite", run_id="initial")
        # An identical ID committed under a different run must still execute.
        extra = EvalCase("extra")
        engine.run_suite([extra], "suite", run_id="other")
        calls.clear()
        event.listen(store.engine, "before_cursor_execute", count_queries)
        doc = engine.run_suite(cases + [extra], "suite", run_id="initial", resume=True)
        assert calls == ["extra"]
        assert doc["case_count"] == count + 1
        assert len(queries) <= 3  # existing count, saved IDs, final rows
        assert len(manifest_inserts) == 1  # only the appended case


def test_replay_probe_ignores_external_database_settings(tmp_path, monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts.benchmark_replay import profile_resume

    monkeypatch.setenv("PROOFTRAIL_DATABASE_URL", "invalid://unreachable")
    probe = profile_resume(tmp_path / "probe.db", 2)
    assert probe["cases"] == 100 and probe["repeated_calls"] == 0
    assert probe["sql_per_round"].get("INSERT", 0) == 0
    assert probe["peak_python_bytes"] > 0

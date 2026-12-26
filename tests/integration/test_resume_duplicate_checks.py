"""Phase D: resuming a run must not accumulate duplicate unique_trace_id checks."""

from __future__ import annotations

import threading
from collections import defaultdict

from prooftrail import (
    EvalCase,
    EvaluationEngine,
    NormalizedTrace,
    ProjectAdapter,
    ResultStore,
    Rule,
)


def _duplicate_check_count(record):
    return sum(
        1
        for check in record.get("checks", [])
        if check.get("layer") == "structure" and check.get("name") == "unique_trace_id"
    )


def test_resume_converges_duplicate_trace_checks_to_one(tmp_path):
    calls = defaultdict(int)
    lock = threading.Lock()

    def call_agent(case, context):
        with lock:
            calls[case.case_id] += 1
        return {"trace_id": "same-id", "output": case.case_id}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    adapter = ProjectAdapter(name="dup", call_agent=call_agent, read_trace=read_trace)
    cases = [EvalCase(case_id="a"), EvalCase(case_id="b")]
    db = tmp_path / "eval.db"
    with ResultStore(db) as store:
        engine = EvaluationEngine(adapter, store, run_identity="target-v1")
        first = engine.run_suite(cases, suite="s", run_id="dup-run")
        records = {record["case"]["case_id"]: record for record in first["results"]}
        assert {cid: _duplicate_check_count(rec) for cid, rec in records.items()} == {"a": 1, "b": 1}
        assert first["status"] == "failed"
        assert first["hard_failures"] == 2
        assert calls["a"] == 1 and calls["b"] == 1

        second = engine.run_suite(cases, suite="s", run_id="dup-run", resume=True)
        records = {record["case"]["case_id"]: record for record in second["results"]}
        assert {cid: _duplicate_check_count(rec) for cid, rec in records.items()} == {"a": 1, "b": 1}
        assert second["status"] == "failed"
        assert second["hard_failures"] == 2
        assert calls["a"] == 1 and calls["b"] == 1

        third = engine.run_suite(cases, suite="s", run_id="dup-run", resume=True)
        records = {record["case"]["case_id"]: record for record in third["results"]}
        assert {cid: _duplicate_check_count(rec) for cid, rec in records.items()} == {"a": 1, "b": 1}
        assert len(records["a"]["checks"]) == len(records["b"]["checks"]) == 3
        assert all(not rec["hard_pass"] for rec in records.values())
        assert calls["a"] == 1 and calls["b"] == 1

    # Re-open the database and continue resuming; completed cases are not re-run.
    with ResultStore(db) as reopened:
        engine = EvaluationEngine(adapter, reopened, run_identity="target-v1")
        fourth = engine.run_suite(cases, suite="s", run_id="dup-run", resume=True)
        records = {record["case"]["case_id"]: record for record in fourth["results"]}
        assert {cid: _duplicate_check_count(rec) for cid, rec in records.items()} == {"a": 1, "b": 1}
        assert fourth["hard_failures"] == 2
        assert calls["a"] == 1 and calls["b"] == 1


def test_append_conflicting_case_marks_existing_and_new_rows(tmp_path):
    calls = defaultdict(int)

    def call_agent(case, context):
        calls[case.case_id] += 1
        trace_id = "t-a" if case.case_id in {"a", "c"} else "t-b"
        return {"trace_id": trace_id, "output": case.case_id}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    adapter = ProjectAdapter(name="append-dup", call_agent=call_agent, read_trace=read_trace)
    a, b, c = EvalCase(case_id="a"), EvalCase(case_id="b"), EvalCase(case_id="c")
    with ResultStore(tmp_path / "eval.db") as store:
        engine = EvaluationEngine(adapter, store, run_identity="target-v1")
        first = engine.run_suite([a, b], suite="s", run_id="append-run")
        assert first["status"] == "passed"
        assert calls["a"] == 1 and calls["b"] == 1

        resumed = engine.run_suite([a, b, c], suite="s", run_id="append-run", resume=True)
        records = {record["case"]["case_id"]: record for record in resumed["results"]}
        assert calls["a"] == 1 and calls["b"] == 1 and calls["c"] == 1
        assert _duplicate_check_count(records["a"]) == 1
        assert _duplicate_check_count(records["b"]) == 0
        assert _duplicate_check_count(records["c"]) == 1
        assert records["a"]["hard_pass"] is False
        assert records["c"]["hard_pass"] is False
        assert records["b"]["hard_pass"] is True
        assert resumed["status"] == "failed"
        assert resumed["hard_failures"] == 2


def test_old_duplicate_checks_converge_and_other_failures_are_protected(tmp_path):
    calls = defaultdict(int)

    def call_agent(case, context):
        calls[case.case_id] += 1
        return {"trace_id": "dup", "output": "bad"}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    gate = Rule(name="custom_gate", actual="final_output", operator="eq", value="expected")
    adapter = ProjectAdapter(
        name="preserve", call_agent=call_agent, read_trace=read_trace, hard_gates=(gate,)
    )
    cases = [EvalCase(case_id="a"), EvalCase(case_id="b")]
    with ResultStore(tmp_path / "eval.db") as store:
        engine = EvaluationEngine(adapter, store, run_identity="target-v1")
        first = engine.run_suite(cases, suite="s", run_id="preserve-run")
        assert first["hard_failures"] == 2
        # Simulate legacy data where the framework duplicate check accumulated 3 times.
        legacy_records = store.list_results("preserve-run")
        for record in legacy_records:
            framework = [
                check
                for check in record["checks"]
                if check["layer"] == "structure" and check["name"] == "unique_trace_id"
            ]
            assert len(framework) == 1
            record["checks"].extend([dict(framework[0]), dict(framework[0])])
        store.save_cases("preserve-run", legacy_records)

        resumed = engine.run_suite(cases, suite="s", run_id="preserve-run", resume=True)
        for record in resumed["results"]:
            names = [check["name"] for check in record["checks"]]
            assert names.count("unique_trace_id") == 1
            assert names.count("custom_gate") == 1
            assert record["hard_pass"] is False
            failed = [check["name"] for check in record["checks"] if not check["passed"]]
            assert sorted(failed) == ["custom_gate", "unique_trace_id"]
        assert calls["a"] == 1 and calls["b"] == 1
        assert resumed["hard_failures"] == 2


def test_duplicate_check_scope_stays_on_primary_trace_for_multi_trial_cases(tmp_path):
    def call_agent(case, context):
        trace_id = {
            ("a", 1): "trace-a",
            ("a", 2): "shared-later",
            ("b", 1): "trace-b",
            ("b", 2): "shared-later",
        }[(case.case_id, context.trial)]
        return {"trace_id": trace_id, "output": "ok"}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    adapter = ProjectAdapter(name="trials", call_agent=call_agent, read_trace=read_trace)
    cases = [
        EvalCase.from_dict({"id": "a", "metadata": {"trials": 2}}),
        EvalCase.from_dict({"id": "b", "metadata": {"trials": 2}}),
    ]
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store).run_suite(cases, suite="s")
    assert doc["status"] == "passed"
    assert all(_duplicate_check_count(record) == 0 for record in doc["results"])

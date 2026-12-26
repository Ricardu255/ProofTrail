from prooftrail import EvalCase, EvaluationEngine, NormalizedTrace, ProjectAdapter, ResultStore
from prooftrail.adapters.simple import simple_adapter
from prooftrail.report import render_markdown


def test_engine_runs_state_checks_and_records_state(tmp_path):
    def call_agent(case, context):
        state = {"refunds": []} if case.case_id == "good" else {"refunds": [{"id": 1}]}
        return {"output": "ok", "state": state}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=case.case_id, final_output=handle["output"])

    def read_state(handle, case):
        return handle["state"]

    adapter = ProjectAdapter(
        name="stateful", call_agent=call_agent, read_trace=read_trace, read_state=read_state
    )
    cases = [
        EvalCase.from_dict(
            {"id": "good", "input": "x", "metadata": {"final_state": {"refunds": []}}}
        ),
        EvalCase.from_dict(
            {"id": "bad", "input": "x", "metadata": {"final_state": {"refunds": []}}}
        ),
    ]
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store).run_suite(cases, suite="s", run_id="state-run")

    by_id = {record["case"]["case_id"]: record for record in doc["results"]}
    assert by_id["good"]["hard_pass"] is True
    assert by_id["good"]["state"] == {"refunds": []}
    good_checks = [check for check in by_id["good"]["checks"] if check["layer"] == "state"]
    assert [check["name"] for check in good_checks] == ["final_state:refunds"]
    assert good_checks[0]["passed"] is True

    assert by_id["bad"]["hard_pass"] is False
    bad_checks = [check for check in by_id["bad"]["checks"] if check["layer"] == "state"]
    assert bad_checks[0]["passed"] is False
    assert "refunds" in bad_checks[0]["message"]
    assert doc["hard_failures"] == 1


def test_missing_read_state_hook_fails_declared_final_state(tmp_path):
    def call_agent(case, context):
        return {"output": "ok"}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=case.case_id, final_output=handle["output"])

    adapter = ProjectAdapter(name="no-state", call_agent=call_agent, read_trace=read_trace)
    case = EvalCase.from_dict(
        {"id": "c1", "input": "x", "metadata": {"final_state": {"refunds": []}}}
    )
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store).run_suite([case], suite="s")

    record = doc["results"][0]
    assert record["hard_pass"] is False
    checks = [check for check in record["checks"] if check["layer"] == "state"]
    assert len(checks) == 1
    assert checks[0]["passed"] is False
    assert "read_state" in checks[0]["message"]


def test_state_checks_apply_per_trial(tmp_path):
    calls = {"count": 0}

    def call_agent(case, context):
        calls["count"] += 1
        state = {"refunds": []} if calls["count"] == 1 else {"refunds": [{"id": 1}]}
        return {"output": "ok", "state": state, "attempt": calls["count"]}

    def read_trace(handle, case):
        return NormalizedTrace(
            trace_id=f"{case.case_id}-{handle['attempt']}", final_output=handle["output"]
        )

    def read_state(handle, case):
        return handle["state"]

    adapter = ProjectAdapter(
        name="trials", call_agent=call_agent, read_trace=read_trace, read_state=read_state
    )
    case = EvalCase.from_dict(
        {
            "id": "c1",
            "input": "x",
            "metadata": {"trials": 2, "final_state": {"refunds": []}},
        }
    )
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store).run_suite([case], suite="s")

    record = doc["results"][0]
    assert record["trial_hard_passes"] == [True, False]
    assert record["hard_pass"] is False
    assert record["state"] == {"refunds": []}
    assert record["trial_states"] == [{"refunds": []}, {"refunds": [{"id": 1}]}]
    # Phase C1: the failed second trial is retained even though the top-level
    # checks come from the first (passing) trial.
    assert len(record["trial_failures"]) == 1
    failure = record["trial_failures"][0]
    assert failure["trial"] == 2
    assert failure["stage"] == "state"
    assert failure["check"] == "final_state:refunds"
    assert "不符合预期" in failure["message"]
    assert record["soft_warning_count"] == 0
    assert doc["hard_failures"] == 1
    summary = doc["summary"]
    row_k2 = next(row for row in summary["pass_at_k"] if row["k"] == 2)
    assert row_k2["pass_at_k"] == 1.0
    assert row_k2["pass_all_at_k"] == 0.0
    assert summary["reliability"]["trial_agreement_rate"] == 0.0
    report = render_markdown(doc)
    assert "第 2 次试验" in report
    assert "final_state:refunds" in report


def test_simple_adapter_passes_state_to_framework(tmp_path):
    def agent(text):
        if text == "good":
            return {"output": "ok", "state": {"refunds": []}}
        return {"output": "ok", "state": {"refunds": ["extra"]}}

    adapter = simple_adapter("simple-state", agent, keyword_gate=False)
    cases = [
        EvalCase.from_dict(
            {
                "id": "good",
                "input": "good",
                "metadata": {"final_state": {"refunds": []}},
            }
        ),
        EvalCase.from_dict(
            {
                "id": "bad",
                "input": "bad",
                "metadata": {"final_state": {"refunds": []}},
            }
        ),
    ]
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store).run_suite(cases, suite="s")

    by_id = {record["case"]["case_id"]: record for record in doc["results"]}
    assert by_id["good"]["hard_pass"] is True
    assert by_id["bad"]["hard_pass"] is False
    bad_checks = [check for check in by_id["bad"]["checks"] if check["layer"] == "state"]
    assert bad_checks[0]["message"].startswith("final state mismatch")


def test_state_checks_first_trial_failure_is_reported(tmp_path):
    calls = {"count": 0}

    def call_agent(case, context):
        calls["count"] += 1
        state = {"done": False} if calls["count"] == 1 else {"done": True}
        return {"output": "ok", "state": state, "attempt": calls["count"]}

    def read_trace(handle, case):
        return NormalizedTrace(
            trace_id=f"{case.case_id}-{handle['attempt']}", final_output=handle["output"]
        )

    def read_state(handle, case):
        return handle["state"]

    adapter = ProjectAdapter(
        name="first-fail", call_agent=call_agent, read_trace=read_trace, read_state=read_state
    )
    case = EvalCase.from_dict(
        {
            "id": "c1",
            "input": "x",
            "metadata": {"trials": 2, "final_state": {"done": True}},
        }
    )
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store).run_suite([case], suite="s")
    record = doc["results"][0]
    assert record["trial_hard_passes"] == [False, True]
    assert record["hard_pass"] is False
    assert record["trial_failures"] == [
        {
            "trial": 1,
            "stage": "state",
            "check": "final_state:done",
            "level": "hard",
            "message": record["trial_failures"][0]["message"],
        }
    ]
    failed_checks = [check["name"] for check in record["checks"] if not check["passed"]]
    assert "final_state:done" in failed_checks
    assert doc["hard_failures"] == 1


def test_state_checks_all_trials_passing_have_no_trial_failures(tmp_path):
    def call_agent(case, context):
        return {"output": "ok", "state": {"done": True}}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=case.case_id, final_output=handle["output"])

    def read_state(handle, case):
        return handle["state"]

    adapter = ProjectAdapter(
        name="all-pass", call_agent=call_agent, read_trace=read_trace, read_state=read_state
    )
    case = EvalCase.from_dict(
        {
            "id": "c1",
            "input": "x",
            "metadata": {"trials": 2, "final_state": {"done": True}},
        }
    )
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store).run_suite([case], suite="s")
    record = doc["results"][0]
    assert record["hard_pass"] is True
    assert record["trial_hard_passes"] == [True, True]
    assert record["trial_failures"] == []


def test_state_checks_later_trial_exception_preserves_earlier_evidence(tmp_path):
    calls = {"count": 0}

    def call_agent(case, context):
        calls["count"] += 1
        if calls["count"] == 2:
            raise RuntimeError("second trial crashed")
        return {"output": "ok", "state": {"done": True}, "attempt": calls["count"]}

    def read_trace(handle, case):
        return NormalizedTrace(
            trace_id=f"{case.case_id}-{handle['attempt']}",
            final_output=handle["output"],
            events=(),
        )

    def read_state(handle, case):
        return handle["state"]

    adapter = ProjectAdapter(
        name="crash", call_agent=call_agent, read_trace=read_trace, read_state=read_state
    )
    case = EvalCase.from_dict(
        {
            "id": "c1",
            "input": "x",
            "metadata": {"trials": 3, "final_state": {"done": True}},
        }
    )
    with ResultStore(tmp_path / "eval.db") as store:
        doc = EvaluationEngine(adapter, store).run_suite([case], suite="s")
    record = doc["results"][0]
    # Trial 3 was never executed: it must not be reported as a completed trial.
    assert calls["count"] == 2
    assert record["trial_hard_passes"] == [True, False]
    assert record["hard_pass"] is False
    assert record["traces_count"] == 1
    assert record["trace"]["trace_id"] == "c1-1"
    assert record["state"] == {"done": True}
    assert "second trial crashed" in (record["error"] or "")
    failures = record["trial_failures"]
    assert len(failures) == 1
    assert failures[0]["trial"] == 2
    assert failures[0]["stage"] == "execution"
    assert failures[0]["check"] == "execution_error"
    assert "call_agent failed (RuntimeError)" in failures[0]["message"]
    assert "not retried" in failures[0]["message"]
    assert "second trial crashed" not in failures[0]["message"]
    assert any(
        not check["passed"] and check["name"] == "execution_error"
        for check in record["checks"]
    )
    assert doc["hard_failures"] == 1
    assert doc["summary"]["tokens"]["usage_known"] is False
    report = render_markdown(doc)
    assert "第 2 次试验" in report
    assert "call_agent failed (RuntimeError)" in report
    assert "second trial crashed" not in report


def test_trial_failures_survive_store_reload_and_legacy_records_render(tmp_path):
    calls = {"count": 0}

    def call_agent(case, context):
        calls["count"] += 1
        state = {"done": False} if calls["count"] == 2 else {"done": True}
        return {"output": "ok", "state": state, "attempt": calls["count"]}

    def read_trace(handle, case):
        return NormalizedTrace(
            trace_id=f"{case.case_id}-{handle['attempt']}", final_output=handle["output"]
        )

    def read_state(handle, case):
        return handle["state"]

    adapter = ProjectAdapter(
        name="reload", call_agent=call_agent, read_trace=read_trace, read_state=read_state
    )
    case = EvalCase.from_dict(
        {
            "id": "c1",
            "input": "x",
            "metadata": {"trials": 2, "final_state": {"done": True}},
        }
    )
    db = tmp_path / "eval.db"
    with ResultStore(db) as store:
        doc = EvaluationEngine(adapter, store).run_suite(
            [case], suite="s", run_id="trial-failure-run"
        )
    with ResultStore(db) as reopened:
        reloaded = reopened.load_document("trial-failure-run")
    record = reloaded["results"][0]
    assert record["trial_failures"] == doc["results"][0]["trial_failures"]
    assert record["trial_failures"][0]["trial"] == 2
    report = render_markdown(reloaded)
    assert "第 2 次试验" in report
    assert "final_state:done" in report

    # Old reports have no trial_failures key at all; rendering stays readable.
    legacy = reloaded
    legacy_record = dict(record)
    legacy_record.pop("trial_failures", None)
    legacy["results"] = [legacy_record]
    legacy_md = render_markdown(legacy)
    assert "c1" in legacy_md

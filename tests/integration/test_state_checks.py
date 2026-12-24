from prooftrail import EvalCase, EvaluationEngine, NormalizedTrace, ProjectAdapter, ResultStore
from prooftrail.adapters.simple import simple_adapter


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

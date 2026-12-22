import pytest

from prooftrail.metrics import (
    compare_documents,
    latency_stats,
    mcnemar_exact_p,
    paired_bootstrap_ci,
    pass_all_at_k,
    pass_at_k,
    percentile,
    summarize_records,
    wilson_interval,
)


def test_wilson_interval_bounds_and_width():
    assert wilson_interval(0, 0) == [0.0, 0.0]
    low, high = wilson_interval(10, 10)
    assert 0.6 < low < 1.0
    assert high == 1.0
    low, high = wilson_interval(5, 10)
    assert 0.23 < low < 0.24
    assert 0.76 < high < 0.77


def test_pass_at_k_and_pass_all_at_k():
    assert pass_at_k(5, 2, 1) == pytest.approx(0.4)
    assert pass_at_k(5, 2, 2) == pytest.approx(0.7)
    assert pass_at_k(5, 0, 2) == 0.0
    assert pass_at_k(5, 5, 2) == 1.0
    assert pass_at_k(3, 2, 3) == pytest.approx(1.0)
    assert pass_all_at_k(5, 2, 2) == pytest.approx(0.1)
    assert pass_all_at_k(5, 1, 2) == 0.0
    with pytest.raises(ValueError):
        pass_at_k(2, 1, 3)


def test_percentile_and_latency_stats():
    assert percentile([], 0.95) == 0.0
    assert percentile([10], 0.5) == 10.0
    assert percentile([10, 20, 30, 40], 0.5) == 25.0
    stats = latency_stats([10, 20, 30, 40])
    assert stats["mean_ms"] == 25.0
    assert stats["p50_ms"] == 25.0
    assert stats["p95_ms"] == 38.5


def _record(case_id, passed=True, *, trials=None, scenario="normal", final="ok", checks=None, trace_events=None, metadata=None, llm_review=None):
    trace = {
        "trace_id": case_id,
        "final_output": final,
        "events": trace_events or [],
    }
    return {
        "case": {"case_id": case_id, "scenario": scenario, "suite": "s"},
        "hard_pass": passed,
        "soft_warning_count": sum(1 for c in (checks or []) if c["level"] != "hard" and not c["passed"]),
        "trial_hard_passes": trials or [passed],
        "trace": trace,
        "checks": checks or [],
        "metadata": metadata or {},
        "wall_ms": 5.0,
        "llm_review": llm_review or {},
    }


def test_summarize_records_computes_mainstream_metrics():
    tool_event = {
        "module": "Tool",
        "action": "search",
        "status": "ok",
        "duration_ms": 100.0,
        "fields": {"span_type": "tool", "tool_name": "search"},
        "tokens": {},
    }
    llm_event = {
        "module": "LLM",
        "action": "answer",
        "status": "ok",
        "duration_ms": 200.0,
        "fields": {},
        "tokens": {"prompt_tokens": 1000, "completion_tokens": 500},
    }
    records = [
        _record(
            "c1",
            True,
            scenario="normal",
            checks=[
                {"layer": "structure", "level": "hard", "name": "kw", "passed": True, "dimension": "correctness", "score": None},
                {"layer": "behavior", "level": "hard", "name": "required_tools", "passed": True, "dimension": "tool_use", "score": None},
            ],
            trace_events=[tool_event, llm_event],
            metadata={"tool_behavior": {"expected_tool_calls": ["search"]}},
            llm_review={"semantic_evaluators": [{"name": "answer_relevance", "verdict": "PASS", "score": 1.0}]},
        ),
        _record(
            "c2",
            False,
            scenario="security",
            checks=[
                {"layer": "structure", "level": "hard", "name": "kw", "passed": False, "dimension": "correctness", "score": None},
                {"layer": "behavior", "level": "candidate", "name": "repeated_event", "passed": False, "dimension": "reliability", "score": None},
            ],
            trace_events=[llm_event],
            metadata={"tool_behavior": {"expected_tool_calls": ["search"]}},
            llm_review={"semantic_evaluators": [{"name": "answer_relevance", "verdict": "FAIL", "score": 0.2}]},
        ),
    ]
    summary = summarize_records(
        records,
        pricing={"input_per_1m": 10.0, "output_per_1m": 20.0, "currency": "CNY"},
    )
    assert summary["cases"] == 2
    assert summary["hard_passes"] == 1
    assert summary["task_success_rate"] == 0.5
    assert summary["soft_warning_total"] == 1
    assert summary["checks"]["by_dimension"]["correctness"]["pass_rate"] == 0.5
    assert summary["checks"]["by_dimension"]["tool_use"]["passed"] == 1
    assert summary["tokens"]["input"] == 2000
    assert summary["tokens"]["output"] == 1000
    assert summary["tokens"]["total"] == 3000
    # cost = (2000*10 + 1000*20) / 1e6
    assert summary["cost"]["total"] == pytest.approx(0.04)
    assert summary["cost"]["currency"] == "CNY"
    assert summary["tools"]["total_calls"] == 1
    assert summary["tools"]["error_rate"] == 0.0
    assert summary["tools"]["sequence_match"]["total"] == 2
    assert summary["tools"]["sequence_match"]["rate"] == 0.5
    assert summary["latency"]["agent"]["p95_ms"] > summary["latency"]["agent"]["p50_ms"]
    assert summary["semantic_advisory"]["answer_relevance"]["judged"] == 2
    assert summary["semantic_advisory"]["answer_relevance"]["pass_rate"] == 0.5
    assert summary["scenarios"]["normal"]["cases"] == 1
    assert summary["scenarios"]["security"]["pass_rate"] == 0.0


def test_summarize_tool_call_f1_multiset():
    records = [
        _record(
            "c1",
            True,
            metadata={"tool_behavior": {"expected_tool_calls": ["a", "b"]}},
            trace_events=[
                {"module": "Tool", "action": n, "fields": {"span_type": "tool", "tool_name": n}}
                for n in ["a", "c"]
            ],
        ),
        _record(
            "c2",
            True,
            metadata={"tool_behavior": {"expected_tool_calls": ["a"]}},
            trace_events=[
                {"module": "Tool", "action": "a", "fields": {"span_type": "tool", "tool_name": "a"}}
            ],
        ),
        _record(
            "c3",
            True,
            metadata={"tool_behavior": {"expected_tool_calls": []}},
        ),
    ]
    f1 = summarize_records(records)["tools"]["tool_call_f1"]
    assert f1["cases"] == 3
    # c1: p=0.5, r=0.5, f1=0.5; c2: 1.0; c3: 1.0
    assert f1["precision"] == pytest.approx((0.5 + 1.0 + 1.0) / 3, abs=1e-4)
    assert f1["recall"] == pytest.approx((0.5 + 1.0 + 1.0) / 3, abs=1e-4)
    assert f1["f1"] == pytest.approx((0.5 + 1.0 + 1.0) / 3, abs=1e-4)
    assert summarize_records(records[:1])["tools"]["tool_call_f1"]["f1"] == 0.5


def test_summarize_pass_at_k_and_consistency():
    records = [
        _record(
            "c1",
            True,
            trials=[True, True],
            checks=[
                {"layer": "consistency", "level": "candidate", "name": "consistent_output", "passed": True, "dimension": "consistency", "score": None}
            ],
        ),
        _record("c2", True, trials=[True, False]),
    ]
    summary = summarize_records(records)
    rows = {row["k"]: row for row in summary["pass_at_k"]}
    assert rows[1]["pass_at_k"] == 0.75
    assert rows[2]["pass_at_k"] == 1.0
    assert rows[2]["pass_all_at_k"] == 0.5
    assert summary["reliability"]["trial_agreement_rate"] == 0.5
    assert summary["reliability"]["output_consistency"]["pass_rate"] == 1.0


def test_summarize_uses_per_trial_metrics_for_tokens_and_latency():
    record = _record("c1", True, trials=[True, True])
    record["trial_metrics"] = [
        {"tokens_input": 100, "tokens_output": 50, "event_latency_ms": 100.0, "wall_ms": 10.0},
        {"tokens_input": 200, "tokens_output": 100, "event_latency_ms": 300.0, "wall_ms": 20.0},
    ]
    summary = summarize_records(
        [record], pricing={"input_per_1m": 10.0, "output_per_1m": 20.0}
    )
    assert summary["tokens"]["input"] == 300
    assert summary["tokens"]["output"] == 150
    assert summary["tokens"]["total"] == 450
    assert summary["cost"]["total"] == pytest.approx((300 * 10 + 150 * 20) / 1_000_000)
    agent = summary["latency"]["agent"]
    assert agent["mean_ms"] == 200.0
    assert agent["p50_ms"] == 200.0
    assert agent["p95_ms"] == 290.0
    wall = summary["latency"]["wall"]
    assert wall["mean_ms"] == 15.0
    assert wall["p95_ms"] == 19.5
    assert summary["reliability"]["trials_total"] == 2
    assert summary["scenarios"]["normal"]["avg_tokens"] == 450.0
    assert summary["scenarios"]["normal"]["p95_latency_ms"] == 290.0


def _doc(run_id, records):
    return {"run": {"run_id": run_id}, "summary": summarize_records(records), "results": records}


def test_compare_documents_detects_regressions_and_improvements():
    failing = [
        {"layer": "structure", "level": "hard", "name": "kw", "passed": False, "dimension": "correctness", "score": None}
    ]
    baseline = _doc("base", [_record("c1", True), _record("c2", False, checks=failing), _record("gone", True)])
    candidate = _doc("cand", [_record("c1", False, checks=failing), _record("c2", True), _record("new", True)])
    comparison = compare_documents(baseline, candidate)
    assert comparison["verdict"] == "regressed"
    assert comparison["regressions"] == ["c1"]
    assert comparison["improvements"] == ["c2"]
    assert comparison["added"] == ["new"]
    assert comparison["removed"] == ["gone"]
    assert comparison["metric_deltas"]["task_success_rate"] == 0.0
    assert comparison["dimension_deltas"]["correctness"] == pytest.approx(0.0)


def test_compare_documents_explains_improvements_and_regressions():
    def rec(case_id, passed, duration, checks=None):
        record = _record(case_id, passed, checks=checks or [])
        record["trace"]["events"] = [
            {
                "module": "LLM",
                "action": "answer",
                "status": "ok",
                "duration_ms": duration,
                "fields": {},
                "tokens": {},
            }
        ]
        return record

    kw_fail = [
        {
            "layer": "structure",
            "level": "hard",
            "name": "expected_keyword",
            "passed": False,
            "message": "final answer must contain expected.keyword",
            "dimension": "correctness",
            "score": None,
        }
    ]
    tool_fail = [
        {
            "layer": "behavior",
            "level": "hard",
            "name": "required_tools",
            "passed": False,
            "message": "required tool call(s) missing: search",
            "dimension": "tool_use",
            "score": None,
        }
    ]
    kw_pass = [
        dict(kw_fail[0], passed=True, message="final answer must contain expected.keyword")
    ]
    tool_pass = [
        {
            "layer": "behavior",
            "level": "hard",
            "name": "required_tools",
            "passed": True,
            "message": "required tools observed",
            "dimension": "tool_use",
            "score": None,
        }
    ]
    baseline = _doc(
        "base",
        [
            rec("c1", False, 100, kw_fail),
            rec("c2", True, 100, kw_pass + tool_pass),
        ],
    )
    candidate = _doc(
        "cand",
        [
            rec("c1", True, 300, kw_pass),
            rec("c2", False, 300, kw_pass + tool_fail),
        ],
    )
    comparison = compare_documents(baseline, candidate)
    assert comparison["verdict"] == "regressed"
    improved = comparison["reasons"]["improved"]
    regressed = comparison["reasons"]["regressed"]
    improved_case = [r for r in improved if r["type"] == "case"][0]
    assert improved_case["case_id"] == "c1"
    assert improved_case["checks_fixed"] == ["structure/expected_keyword"]
    regressed_case = [r for r in regressed if r["type"] == "case"][0]
    assert regressed_case["case_id"] == "c2"
    assert regressed_case["new_failed_checks"][0]["name"] == "behavior/required_tools"
    assert "required tool call(s) missing: search" in regressed_case["new_failed_checks"][0]["message"]
    regressed_metrics = {r["metric"] for r in regressed if r["type"] == "metric"}
    assert "p95_latency_ms" in regressed_metrics
    regressed_dims = {r["name"] for r in regressed if r["type"] == "dimension"}
    assert "tool_use" in regressed_dims
    improved_dims = {r["name"] for r in improved if r["type"] == "dimension"}
    assert "correctness" in improved_dims


def test_compare_documents_mixed_when_quality_better_but_latency_worse():
    def rec(case_id, passed, duration, checks=None):
        record = _record(case_id, passed, checks=checks or [])
        record["trace"]["events"] = [
            {
                "module": "LLM",
                "action": "answer",
                "status": "ok",
                "duration_ms": duration,
                "fields": {},
                "tokens": {},
            }
        ]
        return record

    kw_fail = [
        {
            "layer": "structure",
            "level": "hard",
            "name": "expected_keyword",
            "passed": False,
            "message": "missing keyword",
            "dimension": "correctness",
            "score": None,
        }
    ]
    comparison = compare_documents(
        _doc("base", [rec("c1", False, 100, kw_fail)]),
        _doc("cand", [rec("c1", True, 400)]),
    )
    assert comparison["verdict"] == "mixed"
    assert "p95_latency_ms" in {
        r["metric"] for r in comparison["reasons"]["regressed"] if r["type"] == "metric"
    }
    assert "task_success_rate" in {
        r["metric"] for r in comparison["reasons"]["improved"] if r["type"] == "metric"
    }


def test_compare_documents_dataset_identity_and_warnings():
    baseline = _doc("base", [_record("c1", True)])
    baseline["run"]["dataset_digest"] = "digest-a"
    candidate = _doc("cand", [_record("c1", True)])
    candidate["run"]["dataset_digest"] = "digest-a"
    same = compare_documents(baseline, candidate)
    assert same["dataset"]["match"] is True
    assert same["dataset"]["warnings"] == []

    candidate["run"]["dataset_digest"] = "digest-b"
    different = compare_documents(baseline, candidate)
    assert different["dataset"]["match"] is False
    assert different["dataset"]["baseline_digest"] == "digest-a"
    assert different["dataset"]["candidate_digest"] == "digest-b"
    assert different["dataset"]["warnings"]

    legacy = _doc("old", [_record("c1", True)])
    unknown = compare_documents(legacy, candidate)
    assert unknown["dataset"]["match"] is None
    assert unknown["dataset"]["warnings"]


def test_paired_bootstrap_ci_and_mcnemar_helpers():
    ci = paired_bootstrap_ci([0, 1, 0, 1], [1, 1, 0, 1], resamples=500, seed=7)
    assert len(ci) == 2
    assert 0.0 <= ci[0] <= ci[1] <= 1.0
    assert ci == paired_bootstrap_ci([0, 1, 0, 1], [1, 1, 0, 1], resamples=500, seed=7)
    assert paired_bootstrap_ci([], []) == [0.0, 0.0]
    assert paired_bootstrap_ci([1, 1], [1, 1], resamples=100) == [0.0, 0.0]
    with pytest.raises(ValueError):
        paired_bootstrap_ci([1], [1, 2])
    with pytest.raises(ValueError):
        paired_bootstrap_ci([1], [2], resamples=0)

    assert mcnemar_exact_p(0, 0) == 1.0
    assert mcnemar_exact_p(0, 10) == pytest.approx(2 / 2**10, abs=1e-6)
    assert mcnemar_exact_p(5, 5) == 1.0
    with pytest.raises(ValueError):
        mcnemar_exact_p(-1, 0)


def test_compare_documents_paired_statistics_significance():
    baseline = _doc("base", [_record(f"c{i}", False) for i in range(10)])
    candidate = _doc("cand", [_record(f"c{i}", True) for i in range(10)])
    comparison = compare_documents(baseline, candidate)
    stats = comparison["statistics"]
    assert stats["metric"] == "hard_pass_rate"
    assert stats["paired_cases"] == 10
    assert stats["delta"] == 1.0
    assert stats["ci95"] == [1.0, 1.0]
    assert stats["improvements"] == 10
    assert stats["regressions"] == 0
    assert stats["p_value"] == mcnemar_exact_p(0, 10)
    assert stats["significant"] is True

    one_flip = compare_documents(
        _doc("base", [_record("c1", False)]), _doc("cand", [_record("c1", True)])
    )["statistics"]
    assert one_flip["paired_cases"] == 1
    assert one_flip["delta"] == 1.0
    assert one_flip["p_value"] == 1.0
    assert one_flip["significant"] is False


def test_compare_documents_reliability_and_flaky_cases():
    baseline = _doc(
        "base",
        [
            _record("c1", True, trials=[True, False]),
            _record("c2", True, trials=[True, True]),
        ],
    )
    candidate = _doc(
        "cand",
        [
            _record("c1", True, trials=[True, True]),
            _record("c2", True, trials=[True, False]),
        ],
    )
    reliability = compare_documents(baseline, candidate)["reliability"]
    assert reliability["max_trials_before"] == 2
    assert reliability["max_trials_after"] == 2
    assert reliability["trial_agreement_before"] == 0.5
    assert reliability["trial_agreement_after"] == 0.5
    assert reliability["trial_agreement_delta"] == 0.0
    assert reliability["flaky_cases_before"] == ["c1"]
    assert reliability["flaky_cases_after"] == ["c2"]
    assert reliability["new_flaky_cases"] == ["c2"]
    assert reliability["fixed_flaky_cases"] == ["c1"]
    assert reliability["flaky_outcomes"]["baseline"] == {"c1": [True, False]}
    assert reliability["flaky_outcomes"]["candidate"] == {"c2": [True, False]}
    assert len(reliability["pass_at_k"]) == 2
    assert reliability["pass_at_k"][-1]["k"] == 2
    assert reliability["pass_at_k"][-1]["baseline_pass_all_at_k"] == 0.5
    assert reliability["pass_at_k"][-1]["candidate_pass_all_at_k"] == 0.5


def test_compare_documents_case_output_and_tool_diffs():
    def rec(case_id, output, tool_name=None):
        record = _record(case_id, True, final=output)
        events = []
        if tool_name:
            events.append(
                {
                    "module": "Tool",
                    "action": tool_name,
                    "status": "ok",
                    "duration_ms": 50,
                    "fields": {
                        "span_type": "tool",
                        "tool_name": tool_name,
                        "tool_input": "Q4",
                        "output": "evidence",
                    },
                    "tokens": {},
                }
            )
        record["trace"]["events"] = events
        return record

    baseline = _doc("base", [rec("c1", "old answer"), rec("same", "same output", "search")])
    candidate = _doc("cand", [rec("c1", "new answer", "search"), rec("same", "same output", "search")])
    comparison = compare_documents(baseline, candidate)
    diffs = comparison["case_diffs"]
    assert len(diffs) == 1
    diff = diffs[0]
    assert diff["case_id"] == "c1"
    assert diff["direction"] == "changed"
    assert diff["output_changed"] is True
    assert diff["baseline_output"] == "old answer"
    assert diff["candidate_output"] == "new answer"
    assert any("-old answer" in line for line in diff["output_diff"])
    assert any("+new answer" in line for line in diff["output_diff"])
    assert diff["tools_changed"] is True
    assert diff["baseline_tools"] == []
    assert diff["candidate_tools"][0]["name"] == "search"
    assert diff["candidate_tools"][0]["input"] == "Q4"
    assert diff["candidate_tools"][0]["output"] == "evidence"

    same = compare_documents(baseline, baseline)
    assert all(d["case_id"] != "same" for d in same["case_diffs"])


def test_compare_documents_improved_and_unchanged():
    failing = [
        {"layer": "structure", "level": "hard", "name": "kw", "passed": False, "dimension": "correctness", "score": None}
    ]
    base = _doc("a", [_record("c1", False, checks=failing)])
    better = _doc("b", [_record("c1", True)])
    assert compare_documents(base, better)["verdict"] == "improved"
    assert compare_documents(better, better)["verdict"] == "unchanged"

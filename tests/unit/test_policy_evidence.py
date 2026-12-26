"""Phase B: required policy metrics must be backed by evidence."""

from __future__ import annotations

import math

import pytest

from prooftrail.metrics import summarize_records
from prooftrail.policy import evaluate_policy, render_policy


def _summary(**overrides):
    base = {
        "cases": 2,
        "hard_passes": 2,
        "task_success_rate": 1.0,
        "soft_warning_total": 0,
        "latency": {
            "agent": {
                "mean_ms": 10.0,
                "p50_ms": 10.0,
                "p95_ms": 10.0,
                "samples": 2,
                "covered_cases": 2,
                "total_cases": 2,
            }
        },
        "tokens": {
            "input": 100,
            "output": 50,
            "total": 150,
            "avg_total": 75.0,
            "usage_known": True,
            "covered_cases": 2,
            "total_cases": 2,
        },
        "cost": {
            "total": 0.0,
            "avg": 0.0,
            "currency": "USD",
            "estimated": True,
            "pricing_configured": True,
            "pricing_source": "configured",
            "input_price_configured": True,
            "output_price_configured": True,
            "usage_known": True,
            "usage_cases": 2,
        },
        "tools": {"total_calls": 2, "failed_calls": 0, "error_rate": 0.0},
    }
    base.update(overrides)
    return base


def _doc(summary):
    return {"run": {"run_id": "r1"}, "summary": summary, "results": []}


def test_missing_required_metrics_are_not_treated_as_zero():
    policy = {"max_p95_latency_ms": 42, "max_avg_cost": 0.2}
    result = evaluate_policy({"run": {"run_id": "r"}, "summary": {"cases": 1}, "results": []}, policy)
    assert result["status"] == "failed"
    checks = {check["name"]: check for check in result["checks"]}
    assert checks["max_p95_latency_ms"]["passed"] is False
    assert checks["max_p95_latency_ms"]["actual"] is None
    assert checks["max_p95_latency_ms"]["reason"] == "missing_evidence"
    assert "missing" in checks["max_p95_latency_ms"]["message"].lower()
    assert checks["max_avg_cost"]["passed"] is False
    assert checks["max_avg_cost"]["actual"] is None
    assert checks["max_avg_cost"]["reason"] == "missing_evidence"


def test_valid_zero_evidence_and_boundary_values_pass():
    policy = {
        "max_p95_latency_ms": 0.0,
        "max_avg_cost": 0.0,
        "max_tool_error_rate": 0.0,
    }
    result = evaluate_policy(
        _doc(
            _summary(
                latency={
                    "agent": {
                        "p95_ms": 0.0,
                        "samples": 2,
                        "covered_cases": 2,
                        "total_cases": 2,
                    }
                },
                cost={"avg": 0.0, "pricing_configured": True, "input_price_configured": True, "output_price_configured": True, "usage_known": True, "usage_cases": 2},
                tools={"total_calls": 3, "failed_calls": 0, "error_rate": 0.0},
            )
        ),
        policy,
    )
    assert result["status"] == "passed"
    assert result["passed"] == result["total"] == 3
    checks = {check["name"]: check for check in result["checks"]}
    assert "configured pricing" in checks["max_avg_cost"]["message"]

    at_limit = evaluate_policy(
        _doc(
            _summary(
                latency={
                    "agent": {
                        "p95_ms": 100.0,
                        "samples": 2,
                        "covered_cases": 2,
                        "total_cases": 2,
                    }
                },
                cost={"avg": 0.5, "pricing_configured": True, "input_price_configured": True, "output_price_configured": True, "usage_known": True, "usage_cases": 2},
                tools={"total_calls": 2, "error_rate": 0.05},
            )
        ),
        {"max_p95_latency_ms": 100.0, "max_avg_cost": 0.5, "max_tool_error_rate": 0.05},
    )
    assert at_limit["status"] == "passed"

    over = evaluate_policy(
        _doc(
            _summary(
                latency={
                    "agent": {
                        "p95_ms": 100.5,
                        "samples": 2,
                        "covered_cases": 2,
                        "total_cases": 2,
                    }
                },
                cost={"avg": 0.51, "pricing_configured": True, "input_price_configured": True, "output_price_configured": True, "usage_known": True, "usage_cases": 2},
                tools={"total_calls": 2, "error_rate": 0.06},
            )
        ),
        {"max_p95_latency_ms": 100.0, "max_avg_cost": 0.5, "max_tool_error_rate": 0.05},
    )
    assert over["status"] == "failed"
    for check in over["checks"]:
        assert check["passed"] is False
        assert check["reason"] == "threshold"


def test_zero_cost_distinguishes_configured_free_pricing_from_unconfigured_and_unknown_usage():
    policy = {"max_avg_cost": 0.1}
    free = evaluate_policy(
        _doc(
            _summary(
                cost={
                    "avg": 0.0,
                    "pricing_configured": True,
                    "pricing_source": "configured",
                    "input_price_configured": True,
                    "output_price_configured": True,
                    "usage_known": True,
                    "usage_cases": 2,
                }
            )
        ),
        policy,
    )
    assert free["status"] == "passed"

    unconfigured = evaluate_policy(
        _doc(
            _summary(
                cost={
                    "avg": 0.0,
                    "pricing_configured": False,
                    "pricing_source": "unconfigured",
                    "input_price_configured": False,
                    "output_price_configured": False,
                    "usage_known": True,
                    "usage_cases": 2,
                }
            )
        ),
        policy,
    )
    assert unconfigured["status"] == "failed"
    check = unconfigured["checks"][0]
    assert check["reason"] == "missing_pricing"
    assert "pricing" in check["message"].lower()

    unknown_usage = evaluate_policy(
        _doc(
            _summary(
                tokens={"usage_known": False, "covered_cases": 1, "total_cases": 2},
                cost={
                    "avg": 0.0,
                    "pricing_configured": True,
                    "input_price_configured": True,
                    "output_price_configured": True,
                    "usage_known": False,
                    "usage_cases": 1,
                },
            )
        ),
        policy,
    )
    assert unknown_usage["status"] == "failed"
    check = unknown_usage["checks"][0]
    assert check["reason"] == "incomplete_samples"
    assert "usage" in check["message"].lower()
    assert "1/2" in check["message"]

    legacy = evaluate_policy(_doc(_summary(cost={"avg": 0.0, "total": 0.0})), policy)
    assert legacy["status"] == "failed"
    assert legacy["checks"][0]["reason"] == "missing_pricing"


def test_partial_coverage_blocks_latency_and_cost():
    result = evaluate_policy(
        _doc(
            _summary(
                latency={
                    "agent": {
                        "p95_ms": 1.0,
                        "samples": 1,
                        "covered_cases": 1,
                        "total_cases": 2,
                    }
                },
                tokens={"usage_known": True, "covered_cases": 1, "total_cases": 2},
                cost={
                    "avg": 0.0,
                    "pricing_configured": True,
                    "input_price_configured": True,
                    "output_price_configured": True,
                    "usage_known": True,
                    "usage_cases": 1,
                },
            )
        ),
        {"max_p95_latency_ms": 100.0, "max_avg_cost": 1.0},
    )
    assert result["status"] == "failed"
    checks = {check["name"]: check for check in result["checks"]}
    assert checks["max_p95_latency_ms"]["reason"] == "incomplete_samples"
    assert checks["max_avg_cost"]["reason"] == "incomplete_samples"


def test_tool_error_rate_separates_successful_calls_from_no_samples():
    policy = {"max_tool_error_rate": 0.1}
    all_success = evaluate_policy(
        _doc(_summary(tools={"total_calls": 3, "failed_calls": 0, "error_rate": 0.0})), policy
    )
    assert all_success["status"] == "passed"

    no_calls = evaluate_policy(
        _doc(_summary(tools={"total_calls": 0, "failed_calls": 0, "error_rate": 0.0})), policy
    )
    assert no_calls["status"] == "failed"
    check = no_calls["checks"][0]
    assert check["reason"] == "no_samples"
    assert check["actual"] is None
    assert "no samples" in check["message"].lower()

    missing_sample_count = evaluate_policy(
        _doc(_summary(tools={"error_rate": 0.0})), policy
    )
    assert missing_sample_count["status"] == "failed"
    assert missing_sample_count["checks"][0]["reason"] == "missing_evidence"

    # Legacy reports that explicitly recorded sampled calls with zero errors stay compatible.
    legacy_zero = evaluate_policy(
        _doc(_summary(tools={"total_calls": 4, "error_rate": 0.0})), policy
    )
    assert legacy_zero["status"] == "passed"


def test_legacy_latency_zero_with_observed_events_stays_compatible():
    policy = {"max_p95_latency_ms": 0.0}
    legacy_zero = evaluate_policy(
        _doc(
            _summary(
                latency={"agent": {"mean_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0}},
                events_total=3,
            )
        ),
        policy,
    )
    assert legacy_zero["status"] == "passed"

    legacy_no_events = evaluate_policy(
        _doc(
            _summary(
                latency={"agent": {"mean_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0}},
                events_total=0,
            )
        ),
        policy,
    )
    assert legacy_no_events["status"] == "failed"
    assert legacy_no_events["checks"][0]["reason"] == "missing_evidence"

    legacy_unknown = evaluate_policy(
        _doc(_summary(latency={"agent": {"p95_ms": 0.0}})), policy
    )
    assert legacy_unknown["status"] == "failed"


def test_other_thresholds_require_present_summary_fields():
    policy = {
        "min_cases": 1,
        "min_task_success_rate": 0.5,
        "max_soft_warnings": 0,
    }
    result = evaluate_policy({"run": {"run_id": "r"}, "summary": {}, "results": []}, policy)
    assert result["status"] == "failed"
    checks = {check["name"]: check for check in result["checks"]}
    for name in ("min_cases", "min_task_success_rate", "max_soft_warnings"):
        assert checks[name]["reason"] == "missing_evidence"
        assert checks[name]["actual"] is None


@pytest.mark.parametrize(
    "summary",
    [
        _summary(latency={"agent": {"p95_ms": "10", "samples": 1, "covered_cases": 1, "total_cases": 1}}),
        _summary(latency={"agent": {"p95_ms": math.nan, "samples": 1, "covered_cases": 1, "total_cases": 1}}),
        _summary(latency={"agent": {"p95_ms": -1, "samples": 1, "covered_cases": 1, "total_cases": 1}}),
        _summary(latency={"agent": {"p95_ms": 1, "samples": True, "covered_cases": 1, "total_cases": 1}}),
        _summary(cost={"avg": "0", "pricing_configured": True, "usage_known": True}),
        _summary(cost={"avg": math.inf, "pricing_configured": True, "usage_known": True}),
        _summary(cost={"avg": 0, "pricing_configured": "yes", "usage_known": True}),
        _summary(tools={"total_calls": -1, "error_rate": 0.0}),
        _summary(tools={"total_calls": 1, "error_rate": 1.5}),
        _summary(tools={"total_calls": 1, "error_rate": math.nan}),
        _summary(cases=True),
        _summary(task_success_rate="1.0"),
        _summary(task_success_rate=math.nan),
    ],
)
def test_invalid_metric_values_raise_readable_value_error(summary):
    policy = {
        "min_cases": 1,
        "min_task_success_rate": 0.1,
        "max_p95_latency_ms": 100,
        "max_avg_cost": 1.0,
        "max_tool_error_rate": 0.5,
    }
    with pytest.raises(ValueError):
        evaluate_policy(_doc(summary), policy)


def test_summary_from_metrics_records_carries_evidence_fields():
    record = {
        "case": {"case_id": "c1", "scenario": "normal", "suite": "s"},
        "hard_pass": True,
        "soft_warning_count": 0,
        "trial_metrics": [
            {
                "tokens_input": 1000,
                "tokens_output": 500,
                "tokens_known": True,
                "event_latency_ms": 20.0,
                "wall_ms": 30.0,
            }
        ],
        "trace": {
            "trace_id": "c1",
            "final_output": "ok",
            "events": [
                {
                    "module": "Tool",
                    "action": "search",
                    "status": "ok",
                    "duration_ms": 20.0,
                    "fields": {"span_type": "tool", "tool_name": "search"},
                    "tokens": {},
                }
            ],
        },
        "checks": [],
    }
    free = summarize_records(
        [record], pricing={"input_per_1m": 0.0, "output_per_1m": 0.0, "currency": "CNY"}
    )
    assert free["latency"]["agent"]["samples"] == 1
    assert free["latency"]["agent"]["covered_cases"] == 1
    assert free["tokens"]["usage_known"] is True
    assert free["cost"]["pricing_configured"] is True
    assert free["cost"]["estimated"] is True
    assert free["cost"]["usage_known"] is True
    assert free["cost"]["currency"] == "CNY"
    assert free["tools"]["failed_calls"] == 0

    unpriced = summarize_records([record])
    assert unpriced["cost"]["pricing_configured"] is False
    assert unpriced["cost"]["pricing_source"] == "unconfigured"

    result = evaluate_policy(
        _doc(free), {"max_avg_cost": 0.0, "max_tool_error_rate": 0.0}
    )
    assert result["status"] == "passed"
    text = render_policy(result)
    assert "configured pricing" in text
    assert "Reason" in text


def test_pricing_validation_errors():
    with pytest.raises(ValueError, match="pricing"):
        summarize_records([], pricing="bad")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="input_per_1m"):
        summarize_records([], pricing={"input_per_1m": -1})
    with pytest.raises(ValueError, match="output_per_1m"):
        summarize_records([], pricing={"output_per_1m": math.nan})
    with pytest.raises(ValueError, match="currency"):
        summarize_records([], pricing={"input_per_1m": 1, "currency": ""})

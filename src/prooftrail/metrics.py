"""Mainstream evaluation metrics: task success, pass@k, tool use, latency, tokens/cost.

All aggregation functions operate on JSON-serializable case result records produced
by :meth:`prooftrail.models.CaseResult.to_record`.
"""

from __future__ import annotations

import difflib
import json
import math
import random
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .behavior import evidence_label
from .models import extract_token_counts, tokens_recorded
from .redact import sanitize_text, sanitize_value
from .trace_diff import first_divergence, tool_signature
from .validation import collect_document_issues

DEFAULT_PRICING = {"input_per_1m": 0.0, "output_per_1m": 0.0, "currency": "USD"}


def normalize_pricing(pricing: Mapping[str, Any] | None) -> tuple[dict[str, Any], dict[str, bool]]:
    """Validate pricing early and report which unit-price directions were configured."""
    price: dict[str, Any] = dict(DEFAULT_PRICING)
    flags = {"input_per_1m": False, "output_per_1m": False}
    if pricing is not None and not isinstance(pricing, Mapping):
        raise ValueError("pricing must be a JSON object")
    if pricing:
        for key in ("input_per_1m", "output_per_1m"):
            if key in pricing:
                price[key] = _pricing_number(pricing[key], f"pricing.{key}")
                flags[key] = True
        if "currency" in pricing:
            currency = pricing["currency"]
            if not isinstance(currency, str) or not currency.strip():
                raise ValueError("pricing.currency must be a non-empty string")
            price["currency"] = currency
        for key, value in pricing.items():
            if key not in price:
                price[key] = value
    return price, flags


def validate_pricing(pricing: Mapping[str, Any] | None) -> None:
    normalize_pricing(pricing)


def wilson_interval(successes: int, total: int, z: float = 1.959963984540054) -> list[float]:
    """95% Wilson score interval for a binomial proportion."""
    if total <= 0:
        return [0.0, 0.0]
    rate = successes / total
    denominator = 1 + z * z / total
    centre = rate + z * z / (2 * total)
    margin = z * math.sqrt((rate * (1 - rate) + z * z / (4 * total)) / total)
    return [round(max(0.0, (centre - margin) / denominator), 4), round(min(1.0, (centre + margin) / denominator), 4)]


def pass_at_k(n: int, c: int, k: int) -> float:
    """Unbiased estimator of pass@k given n samples and c correct samples."""
    if n <= 0 or c < 0 or k <= 0 or n < k:
        raise ValueError("pass_at_k requires n >= k >= 1 and 0 <= c <= n")
    c = min(c, n)
    if n - c < k:
        return 1.0
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


def pass_all_at_k(n: int, c: int, k: int) -> float:
    """Probability that all k sampled attempts pass (all-pass rate / reliability)."""
    if n <= 0 or c < 0 or k <= 0 or n < k:
        raise ValueError("pass_all_at_k requires n >= k >= 1 and 0 <= c <= n")
    c = min(c, n)
    if c < k:
        return 0.0
    return math.comb(c, k) / math.comb(n, k)


def percentile(values: Sequence[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(float(ordered[0]), 2)
    rank = (len(ordered) - 1) * p
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return round(float(ordered[lower]), 2)
    weight = rank - lower
    return round(ordered[lower] * (1 - weight) + ordered[upper] * weight, 2)


def paired_bootstrap_ci(
    baseline_values: Sequence[float],
    candidate_values: Sequence[float],
    *,
    resamples: int = 2000,
    seed: int = 20260101,
) -> list[float]:
    """95% CI for the mean paired difference (candidate - baseline).

    Resamples whole paired differences with replacement; deterministic for a seed.
    """
    if len(baseline_values) != len(candidate_values):
        raise ValueError("baseline_values and candidate_values must have the same length")
    if resamples < 1:
        raise ValueError("resamples must be >= 1")
    differences = [
        float(candidate) - float(baseline)
        for baseline, candidate in zip(baseline_values, candidate_values, strict=True)
    ]
    if not differences:
        return [0.0, 0.0]
    rng = random.Random(seed)
    n = len(differences)
    means = []
    for _ in range(resamples):
        total = 0.0
        for _ in range(n):
            total += differences[rng.randrange(n)]
        means.append(total / n)
    means.sort()
    lower = means[int(0.025 * (resamples - 1))]
    upper = means[int(0.975 * (resamples - 1))]
    return [round(lower, 4), round(upper, 4)]


def mcnemar_exact_p(regressions: int, improvements: int) -> float:
    """Two-sided exact McNemar p-value from discordant case counts (b, c)."""
    if regressions < 0 or improvements < 0:
        raise ValueError("discordant counts must be non-negative")
    discordant = regressions + improvements
    if discordant == 0:
        return 1.0
    tail = sum(
        math.comb(discordant, i) for i in range(0, min(regressions, improvements) + 1)
    ) / (2 ** discordant)
    return round(min(1.0, 2 * tail), 6)


def latency_stats(values: Sequence[float]) -> dict[str, Any]:
    if not values:
        return {"mean_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0, "samples": 0}
    return {
        "mean_ms": round(sum(values) / len(values), 2),
        "p50_ms": percentile(values, 0.50),
        "p95_ms": percentile(values, 0.95),
        "samples": len(values),
    }


def _aggregate(entries: Iterable[tuple[bool, float]]) -> dict[str, Any]:
    items = list(entries)
    total = len(items)
    passed = sum(1 for ok, _ in items if ok)
    avg_score = round(sum(score for _, score in items) / total, 4) if total else 0.0
    return {
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "ci95": wilson_interval(passed, total),
        "avg_score": avg_score,
    }


def _iter_tool_calls(trace: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    if not trace:
        return []
    calls = []
    for event in trace.get("events", []):
        fields = event.get("fields") or {}
        span_type = fields.get("span_type") or fields.get("kind")
        if span_type == "tool" or event.get("module") in {"Tool", "OpenAITool"} or fields.get("tool_name"):
            calls.append(event)
    return calls


def _event_succeeded(event: Mapping[str, Any]) -> bool:
    status = str(event.get("status") or "ok").lower()
    return not event.get("error") and status not in {"error", "failed", "failure"}


def _event_tokens(event: Mapping[str, Any]) -> tuple[int, int]:
    prompt, completion, _ = extract_token_counts(event.get("tokens"))
    return prompt, completion


def _row_latency_known(row: Mapping[str, Any]) -> bool:
    if "latency_known" in row:
        return row.get("latency_known") is True
    if "events_count" in row:
        count = row.get("events_count")
        return type(count) is int and count > 0
    # Legacy trial_metrics rows recorded event_latency_ms directly.
    return "event_latency_ms" in row


def _record_trials(record: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Per-trial metrics, falling back to the primary trace for legacy records.

    A record without a trace (for example an execution error) and without
    ``trial_metrics`` produced no observed trial; returning a synthetic zero row
    would turn missing measurements into measured zeros.
    """
    trials = record.get("trial_metrics")
    if isinstance(trials, list) and trials:
        return [trial for trial in trials if isinstance(trial, Mapping)]
    trace = record.get("trace")
    if not isinstance(trace, Mapping) or not trace:
        return []
    events = trace.get("events", [])
    if not isinstance(events, list):
        events = []
    prompt_tokens = 0
    completion_tokens = 0
    for event in events:
        if isinstance(event, Mapping):
            prompt, completion = _event_tokens(event)
            prompt_tokens += prompt
            completion_tokens += completion
    calls = _iter_tool_calls(trace)
    events_count = len(events)
    durations_known = events_count > 0 and all(
        isinstance(event, Mapping) and event.get("duration_known", True) is not False
        for event in events
    )
    return [
        {
            "tokens_input": prompt_tokens,
            "tokens_output": completion_tokens,
            "tokens_known": tokens_recorded(events),
            "events_count": events_count,
            "latency_known": durations_known,
            "tool_calls": len(calls),
            "failed_tool_calls": sum(1 for call in calls if not _event_succeeded(call)),
            "tool_calls_known": True,
            "event_latency_ms": sum(
                float(e.get("duration_ms", 0.0) or 0.0) for e in events if isinstance(e, Mapping)
            ),
            "wall_ms": float(record.get("wall_ms", 0.0) or 0.0),
        }
    ]


def _flaky_cases(records: Sequence[Mapping[str, Any]]) -> dict[str, list[bool]]:
    flaky: dict[str, list[bool]] = {}
    for record in records:
        outcomes = record.get("trial_hard_passes")
        if not isinstance(outcomes, list) or len(outcomes) <= 1:
            continue
        values = [bool(value) for value in outcomes]
        if len(set(values)) > 1:
            case_id = str((record.get("case") or {}).get("case_id", "?"))
            flaky[case_id] = values
    return flaky


def _pass_k_rows(summary: Mapping[str, Any]) -> dict[int, Mapping[str, Any]]:
    rows: dict[int, Mapping[str, Any]] = {}
    for row in summary.get("pass_at_k") or []:
        if isinstance(row, Mapping):
            try:
                rows[int(row.get("k", 0))] = row
            except (TypeError, ValueError):
                continue
    return rows


def _record_output(record: Mapping[str, Any]) -> str:
    trace = record.get("trace") or {}
    value = trace.get("final_output", "")
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(value)


def _value_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(value)


def _record_tools(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    trace = record.get("trace") or {}
    calls: list[dict[str, Any]] = []
    for event in trace.get("events", []) or []:
        fields = event.get("fields") or {}
        span_type = fields.get("span_type") or fields.get("kind")
        if not (
            span_type == "tool"
            or event.get("module") in {"Tool", "OpenAITool"}
            or fields.get("tool_name")
        ):
            continue
        status = str(event.get("status") or "ok")
        ok = not event.get("error") and status.lower() not in {"error", "failed", "failure"}
        raw_input = fields.get("tool_args")
        if raw_input is None:
            raw_input = fields.get("tool_input")
        if raw_input is None:
            raw_input = fields.get("input", "")
        calls.append(
            {
                "name": str(fields.get("tool_name") or event.get("action") or "tool"),
                "input": _value_text(raw_input),
                "output": _value_text(fields.get("output", "")),
                "ok": ok,
                "status": status,
                "duration_ms": round(float(event.get("duration_ms", 0.0) or 0.0), 2),
            }
        )
    return calls


def summarize_records(
    records: Sequence[Mapping[str, Any]],
    pricing: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute the full metric summary for a run's case result records."""
    price, price_flags = normalize_pricing(pricing)

    total = len(records)
    hard_passes = sum(1 for record in records if record.get("hard_pass"))
    soft_warnings = sum(int(record.get("soft_warning_count", 0)) for record in records)

    by_dimension: dict[str, list[tuple[bool, float]]] = defaultdict(list)
    by_layer: dict[str, list[tuple[bool, float]]] = defaultdict(list)
    by_check: dict[str, list[tuple[bool, float]]] = defaultdict(list)
    for record in records:
        for check in record.get("checks", []):
            passed = bool(check.get("passed"))
            score = check.get("score")
            score_value = float(score) if score is not None else (1.0 if passed else 0.0)
            by_dimension[check.get("dimension", "general")].append((passed, score_value))
            by_layer[check.get("layer", "unknown")].append((passed, score_value))
            by_check[f"{check.get('layer', 'unknown')}/{check.get('name', '?')}"].append(
                (passed, score_value)
            )

    # Task success / pass@k over trials.
    max_trials = 1
    trial_outcomes: list[list[bool]] = []
    for record in records:
        outcomes = [bool(value) for value in record.get("trial_hard_passes") or [record.get("hard_pass")]]
        trial_outcomes.append(outcomes)
        max_trials = max(max_trials, len(outcomes))
    pass_k_rows = []
    for k in range(1, max_trials + 1):
        eligible = [outcomes for outcomes in trial_outcomes if len(outcomes) >= k]
        if not eligible:
            continue
        pass_k = sum(pass_at_k(len(o), sum(o), k) for o in eligible) / len(eligible)
        all_k = sum(pass_all_at_k(len(o), sum(o), k) for o in eligible) / len(eligible)
        pass_k_rows.append(
            {"k": k, "cases": len(eligible), "pass_at_k": round(pass_k, 4), "pass_all_at_k": round(all_k, 4)}
        )

    event_latencies: list[float] = []
    wall_latencies: list[float] = []
    input_tokens = 0
    output_tokens = 0
    total_tool_calls = 0
    failed_tool_calls = 0
    sequence_expected = 0
    sequence_matched = 0
    f1_cases = 0
    f1_precision_sum = 0.0
    f1_recall_sum = 0.0
    f1_sum = 0.0
    aggregate_events = 0
    latency_covered_cases = 0
    token_covered_cases = 0
    tool_covered_cases = 0
    total_trials = 0

    for record in records:
        trace = record.get("trace")
        if not isinstance(trace, Mapping):
            trace = {}
        events = trace.get("events", [])
        if not isinstance(events, list):
            events = []
        aggregate_events += len(events)
        trials = _record_trials(record)
        total_trials += len(trials)
        if trials and all(_row_latency_known(trial) for trial in trials):
            latency_covered_cases += 1
        if trials and all(trial.get("tokens_known") is True for trial in trials):
            token_covered_cases += 1
        for trial in trials:
            if _row_latency_known(trial):
                event_latencies.append(float(trial.get("event_latency_ms", 0.0) or 0.0))
            wall_latencies.append(float(trial.get("wall_ms", 0.0) or 0.0))
            input_tokens += int(trial.get("tokens_input", 0) or 0)
            output_tokens += int(trial.get("tokens_output", 0) or 0)
        calls = _iter_tool_calls(trace)
        if trials and all(
            "tool_calls" in trial and "failed_tool_calls" in trial for trial in trials
        ):
            record_tool_calls = sum(int(trial.get("tool_calls", 0) or 0) for trial in trials)
            record_failed_calls = sum(
                int(trial.get("failed_tool_calls", 0) or 0) for trial in trials
            )
            record_tool_complete = all(trial.get("tool_calls_known") is True for trial in trials)
        elif trials:
            # Legacy trial_metrics without per-trial tool evidence: only a
            # single-trial trace is complete; multi-trial reports are partial.
            record_tool_calls = len(calls)
            record_failed_calls = sum(1 for call in calls if not _event_succeeded(call))
            record_tool_complete = len(trials) <= 1 and bool(trace)
        else:
            record_tool_calls = len(calls)
            record_failed_calls = sum(1 for call in calls if not _event_succeeded(call))
            record_tool_complete = False
        total_tool_calls += record_tool_calls
        failed_tool_calls += record_failed_calls
        if record_tool_complete:
            tool_covered_cases += 1
        behavior = (record.get("metadata") or {}).get("tool_behavior") or {}
        expected_calls = behavior.get("expected_tool_calls")
        if isinstance(expected_calls, list):
            sequence_expected += 1
            actual = []
            for call in calls:
                fields = call.get("fields") or {}
                actual.append(str(fields.get("tool_name") or call.get("action")))
            expected_names = [str(item) for item in expected_calls]
            if actual == expected_names:
                sequence_matched += 1
            f1_cases += 1
            if not actual and not expected_names:
                precision = recall = f1 = 1.0
            else:
                actual_counts = Counter(actual)
                expected_counts = Counter(expected_names)
                matched = sum(
                    min(count, actual_counts.get(name, 0))
                    for name, count in expected_counts.items()
                )
                precision = matched / len(actual) if actual else 0.0
                recall = matched / len(expected_names) if expected_names else 0.0
                f1 = (
                    2 * precision * recall / (precision + recall)
                    if precision + recall > 0
                    else 0.0
                )
            f1_precision_sum += precision
            f1_recall_sum += recall
            f1_sum += f1

    tokens_total = input_tokens + output_tokens
    input_price = float(price.get("input_per_1m", 0.0))
    output_price = float(price.get("output_per_1m", 0.0))
    cost_total = (input_tokens * input_price + output_tokens * output_price) / 1_000_000
    usage_known = total > 0 and total_trials > 0 and token_covered_cases == total
    used_price_directions: list[str] = []
    if input_tokens > 0:
        used_price_directions.append("input")
    if output_tokens > 0:
        used_price_directions.append("output")
    missing_price_directions = [
        f"{direction}_per_1m"
        for direction in used_price_directions
        if not price_flags[f"{direction}_per_1m"]
    ]
    any_price_configured = price_flags["input_per_1m"] or price_flags["output_per_1m"]
    pricing_configured = any_price_configured and not missing_price_directions
    if not any_price_configured:
        pricing_source = "unconfigured"
    elif missing_price_directions:
        pricing_source = "partial"
    else:
        pricing_source = "configured"

    # Trial reliability and semantic advisory scores.
    multi_trial = [outcomes for outcomes in trial_outcomes if len(outcomes) > 1]
    agreement = None
    if multi_trial:
        agreement = round(
            sum(1 for outcomes in multi_trial if len(set(outcomes)) == 1) / len(multi_trial), 4
        )
    consistency_entries = [
        (bool(check.get("passed")), 1.0 if check.get("passed") else 0.0)
        for record in records
        for check in record.get("checks", [])
        if check.get("layer") == "consistency"
    ]

    semantic_entries: dict[str, list[tuple[bool, float, str]]] = defaultdict(list)
    for record in records:
        review = record.get("llm_review") or {}
        for row in review.get("semantic_evaluators", []) or []:
            verdict = str(row.get("verdict") or "UNKNOWN")
            score = row.get("score")
            semantic_entries[str(row.get("name") or "?")].append(
                (
                    verdict == "PASS",
                    float(score) if score is not None else 0.0,
                    verdict,
                )
            )
    semantic: dict[str, Any] = {}
    for name, rows in semantic_entries.items():
        scored = [row for row in rows if row[2] != "SKIPPED"]
        semantic[name] = {
            "total": len(rows),
            "judged": len(scored),
            "passed": sum(1 for row in scored if row[0]),
            "pass_rate": round(sum(1 for row in scored if row[0]) / len(scored), 4) if scored else 0.0,
            "avg_score": round(sum(row[1] for row in scored) / len(scored), 4) if scored else 0.0,
        }

    scenarios: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for record in records:
        scenarios[str((record.get("case") or {}).get("scenario", "default"))].append(record)

    return {
        "cases": total,
        "hard_passes": hard_passes,
        "task_success_rate": round(hard_passes / total, 4) if total else 0.0,
        "task_success_ci95": wilson_interval(hard_passes, total),
        "soft_warning_total": soft_warnings,
        "pass_at_k": pass_k_rows,
        "checks": {
            "total": sum(len(values) for values in by_check.values()),
            "by_dimension": {key: _aggregate(values) for key, values in sorted(by_dimension.items())},
            "by_layer": {key: _aggregate(values) for key, values in sorted(by_layer.items())},
            "by_check": {key: _aggregate(values) for key, values in sorted(by_check.items())},
        },
        "latency": {
            "agent": {
                **latency_stats(event_latencies),
                "covered_cases": latency_covered_cases,
                "total_cases": total,
            },
            "wall": {
                **latency_stats(wall_latencies),
                "covered_cases": latency_covered_cases,
                "total_cases": total,
            },
        },
        "tokens": {
            "input": input_tokens,
            "output": output_tokens,
            "total": tokens_total,
            "avg_total": round(tokens_total / total, 2) if total else 0.0,
            "usage_known": usage_known,
            "covered_cases": token_covered_cases,
            "total_cases": total,
        },
        "cost": {
            "total": round(cost_total, 6),
            "avg": round(cost_total / total, 6) if total else 0.0,
            "currency": str(price.get("currency", "USD")),
            "estimated": True,
            "pricing_configured": pricing_configured,
            "pricing_source": pricing_source,
            "input_price_configured": price_flags["input_per_1m"],
            "output_price_configured": price_flags["output_per_1m"],
            "missing_price_directions": missing_price_directions,
            "usage_known": usage_known,
            "usage_cases": token_covered_cases,
        },
        "tools": {
            "total_calls": total_tool_calls,
            "failed_calls": failed_tool_calls,
            "avg_calls_per_case": round(total_tool_calls / total, 3) if total else 0.0,
            "error_rate": round(failed_tool_calls / total_tool_calls, 4) if total_tool_calls else 0.0,
            "evidence_complete": total > 0 and tool_covered_cases == total,
            "covered_cases": tool_covered_cases,
            "total_cases": total,
            "sequence_match": {
                "total": sequence_expected,
                "matched": sequence_matched,
                "rate": round(sequence_matched / sequence_expected, 4) if sequence_expected else None,
            },
            "tool_call_f1": {
                "cases": f1_cases,
                "precision": round(f1_precision_sum / f1_cases, 4) if f1_cases else None,
                "recall": round(f1_recall_sum / f1_cases, 4) if f1_cases else None,
                "f1": round(f1_sum / f1_cases, 4) if f1_cases else None,
            },
        },
        "reliability": {
            "max_trials": max_trials,
            "trials_total": total_trials,
            "trial_agreement_rate": agreement,
            "output_consistency": (
                _aggregate(consistency_entries) if consistency_entries else None
            ),
        },
        "semantic_advisory": semantic,
        "events_total": aggregate_events,
        "scenarios": {
            scenario: _scenario_summary(items) for scenario, items in sorted(scenarios.items())
        },
    }


def _pricing_number(value: Any, path: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{path} must be a non-negative number")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{path} must be a non-negative finite number")
    return number


def latency_evidence(summary: Mapping[str, Any]) -> tuple[float | None, str, str]:
    latency = summary.get("latency")
    if not isinstance(latency, Mapping):
        return None, "missing_evidence", "missing evidence: summary.latency is unavailable"
    agent = latency.get("agent")
    if not isinstance(agent, Mapping):
        return None, "missing_evidence", "missing evidence: summary.latency.agent is unavailable"
    if "p95_ms" not in agent or agent["p95_ms"] is None:
        return (
            None,
            "missing_evidence",
            "missing evidence: summary.latency.agent.p95_ms is unavailable",
        )
    p95 = metric_non_negative_number(agent["p95_ms"], "summary.latency.agent.p95_ms")
    if "samples" in agent and agent["samples"] is not None:
        samples = metric_int(agent["samples"], "summary.latency.agent.samples")
        if samples <= 0:
            return None, "missing_evidence", "missing evidence: latency has 0 observed samples"
        covered = agent.get("covered_cases")
        total_cases = agent.get("total_cases")
        if covered is not None:
            covered = metric_int(covered, "summary.latency.agent.covered_cases")
        if total_cases is not None:
            total_cases = metric_int(total_cases, "summary.latency.agent.total_cases")
        if total_cases is not None:
            if total_cases <= 0:
                return None, "missing_evidence", "missing evidence: run has no cases"
            if covered is not None and covered != total_cases:
                return (
                    None,
                    "incomplete_samples",
                    f"latency evidence is incomplete: covered_cases={covered}/{total_cases}",
                )
        return p95, "ok", ""
    # Older reports have no per-case coverage, but events_total can still prove
    # that latency events were observed (including a measured zero).
    if "events_total" in summary and summary["events_total"] is not None:
        events_total = metric_int(summary["events_total"], "summary.events_total")
        if events_total <= 0:
            return (
                None,
                "missing_evidence",
                "missing evidence: latency has 0 observed events (events_total=0)",
            )
        return p95, "ok", ""
    return (
        None,
        "missing_evidence",
        "missing evidence: latency sample coverage is not recorded in this report",
    )


def cost_evidence(summary: Mapping[str, Any]) -> tuple[float | None, str, str]:
    cost = summary.get("cost")
    if not isinstance(cost, Mapping):
        return None, "missing_evidence", "missing evidence: summary.cost is unavailable"
    if "avg" not in cost or cost["avg"] is None:
        return None, "missing_evidence", "missing evidence: summary.cost.avg is unavailable"
    avg_cost = metric_non_negative_number(cost["avg"], "summary.cost.avg")

    tokens = summary.get("tokens")
    tokens_map = tokens if isinstance(tokens, Mapping) else {}
    input_price_flag = cost.get("input_price_configured")
    output_price_flag = cost.get("output_price_configured")
    if input_price_flag is not None or output_price_flag is not None:
        input_configured = bool(input_price_flag) if isinstance(input_price_flag, bool) else False
        output_configured = bool(output_price_flag) if isinstance(output_price_flag, bool) else False
        if input_price_flag is not None and not isinstance(input_price_flag, bool):
            raise ValueError("summary.cost.input_price_configured must be a boolean")
        if output_price_flag is not None and not isinstance(output_price_flag, bool):
            raise ValueError("summary.cost.output_price_configured must be a boolean")
        input_tokens = tokens_map.get("input", 0)
        output_tokens = tokens_map.get("output", 0)
        if input_tokens is None:
            input_tokens = 0
        if output_tokens is None:
            output_tokens = 0
        input_tokens = metric_int(input_tokens, "summary.tokens.input")
        output_tokens = metric_int(output_tokens, "summary.tokens.output")
        missing: list[str] = []
        if input_tokens > 0 and not input_configured:
            missing.append("input_per_1m")
        if output_tokens > 0 and not output_configured:
            missing.append("output_per_1m")
        if not (input_configured or output_configured):
            return (
                None,
                "missing_pricing",
                "cost is not a configured estimate: pricing_source=unconfigured "
                "(missing input_per_1m, output_per_1m)",
            )
        if missing:
            return (
                None,
                "missing_pricing",
                "missing unit price for used direction(s): " + ", ".join(missing),
            )
    else:
        if "pricing_configured" in cost and cost["pricing_configured"] is not None:
            if not isinstance(cost["pricing_configured"], bool):
                raise ValueError("summary.cost.pricing_configured must be a boolean")
        if "pricing_source" in cost and cost["pricing_source"] is not None:
            if not isinstance(cost["pricing_source"], str):
                raise ValueError("summary.cost.pricing_source must be a string")
        return (
            None,
            "missing_pricing",
            "missing pricing evidence: legacy report lacks per-direction unit price "
            "evidence; re-summarize with configured pricing (for example "
            "`prooftrail report --run-id <id> --pricing <file>`) or rerun the evaluation",
        )

    usage_known: bool | None = None
    if "usage_known" in cost and cost["usage_known"] is not None:
        flag = cost["usage_known"]
        if not isinstance(flag, bool):
            raise ValueError("summary.cost.usage_known must be a boolean")
        usage_known = flag
    elif "usage_known" in tokens_map and tokens_map["usage_known"] is not None:
        flag = tokens_map["usage_known"]
        if not isinstance(flag, bool):
            raise ValueError("summary.tokens.usage_known must be a boolean")
        usage_known = flag
    if usage_known is None:
        return (
            None,
            "missing_evidence",
            "missing usage evidence: report does not record token usage coverage",
        )
    cost_covered = cost.get("usage_cases")
    tokens_covered = tokens_map.get("covered_cases")
    total_cases = tokens_map.get("total_cases")
    if cost_covered is not None:
        cost_covered = metric_int(cost_covered, "summary.cost.usage_cases")
    if tokens_covered is not None:
        tokens_covered = metric_int(tokens_covered, "summary.tokens.covered_cases")
    if total_cases is not None:
        total_cases = metric_int(total_cases, "summary.tokens.total_cases")
    covered = cost_covered if cost_covered is not None else tokens_covered
    if not usage_known:
        detail = (
            f" (covered_cases={covered}/{total_cases})"
            if covered is not None and total_cases is not None
            else ""
        )
        return (
            None,
            "incomplete_samples",
            "token usage evidence is incomplete" + detail,
        )
    if total_cases is not None and total_cases > 0:
        for value in (cost_covered, tokens_covered):
            if value is not None and value != total_cases:
                return (
                    None,
                    "incomplete_samples",
                    f"token usage evidence is incomplete: covered_cases={value}/{total_cases}",
                )
    return avg_cost, "ok", "cost estimated from configured pricing"


def tool_error_evidence(summary: Mapping[str, Any]) -> tuple[float | None, str, str]:
    tools = summary.get("tools")
    if not isinstance(tools, Mapping):
        return None, "missing_evidence", "missing evidence: summary.tools is unavailable"
    if "total_calls" not in tools or tools["total_calls"] is None:
        return (
            None,
            "missing_evidence",
            "missing evidence: summary.tools.total_calls is unavailable",
        )
    total_calls = metric_int(tools["total_calls"], "summary.tools.total_calls")
    if total_calls == 0:
        return (
            None,
            "no_samples",
            "no tool calls recorded (total_calls=0); tool error rate has no samples",
        )
    if "evidence_complete" in tools and tools["evidence_complete"] is not None:
        complete = tools["evidence_complete"]
        if not isinstance(complete, bool):
            raise ValueError("summary.tools.evidence_complete must be a boolean")
        if not complete:
            covered = tools.get("covered_cases")
            total_cases = tools.get("total_cases")
            detail = ""
            if covered is not None and total_cases is not None:
                covered = metric_int(covered, "summary.tools.covered_cases")
                total_cases = metric_int(total_cases, "summary.tools.total_cases")
                detail = f": covered_cases={covered}/{total_cases}"
            return (
                None,
                "incomplete_samples",
                "tool call evidence is incomplete" + detail,
            )
    if "error_rate" not in tools or tools["error_rate"] is None:
        return (
            None,
            "missing_evidence",
            "missing evidence: summary.tools.error_rate is unavailable",
        )
    error_rate = metric_ratio(tools["error_rate"], "summary.tools.error_rate")
    return error_rate, "ok", ""




def tokens_evidence(summary: Mapping[str, Any]) -> tuple[float | None, str, str]:
    tokens = summary.get("tokens")
    if not isinstance(tokens, Mapping):
        return None, "missing_evidence", "missing evidence: summary.tokens is unavailable"
    if "avg_total" not in tokens or tokens["avg_total"] is None:
        return None, "missing_evidence", "missing evidence: summary.tokens.avg_total is unavailable"
    avg_tokens = metric_non_negative_number(tokens["avg_total"], "summary.tokens.avg_total")
    usage_known: bool | None = None
    if "usage_known" in tokens and tokens["usage_known"] is not None:
        flag = tokens["usage_known"]
        if not isinstance(flag, bool):
            raise ValueError("summary.tokens.usage_known must be a boolean")
        usage_known = flag
    covered = tokens.get("covered_cases")
    total_cases = tokens.get("total_cases")
    if covered is not None:
        covered = metric_int(covered, "summary.tokens.covered_cases")
    if total_cases is not None:
        total_cases = metric_int(total_cases, "summary.tokens.total_cases")
    if usage_known is False:
        detail = (
            f" (covered_cases={covered}/{total_cases})"
            if covered is not None and total_cases is not None
            else ""
        )
        return None, "incomplete_samples", "token usage evidence is incomplete" + detail
    if total_cases is not None and total_cases > 0:
        if covered is not None and covered != total_cases:
            return (
                None,
                "incomplete_samples",
                f"token usage evidence is incomplete: covered_cases={covered}/{total_cases}",
            )
    return avg_tokens, "ok", ""


def metric_int(value: Any, path: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{path} must be a non-negative integer")
    return value


def metric_non_negative_number(value: Any, path: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{path} must be a non-negative number")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{path} must be a non-negative finite number")
    return number


def metric_ratio(value: Any, path: str) -> float:
    number = metric_non_negative_number(value, path)
    if number > 1:
        raise ValueError(f"{path} must be between 0 and 1")
    return number


def _scenario_summary(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    total = len(records)
    passes = sum(1 for record in records if record.get("hard_pass"))
    latencies = []
    tokens = 0
    for record in records:
        for trial in _record_trials(record):
            latencies.append(float(trial.get("event_latency_ms", 0.0) or 0.0))
            tokens += int(trial.get("tokens_input", 0) or 0) + int(
                trial.get("tokens_output", 0) or 0
            )
    return {
        "cases": total,
        "hard_passes": passes,
        "pass_rate": round(passes / total, 4) if total else 0.0,
        "ci95": wilson_interval(passes, total),
        "p95_latency_ms": latency_stats(latencies)["p95_ms"],
        "avg_tokens": round(tokens / total, 2) if total else 0.0,
    }


def _index_results(
    records: Sequence[Any],
) -> tuple[dict[str, Mapping[str, Any]], list[str]]:
    """Index records by case_id, keeping the first duplicate and reporting the rest."""
    indexed: dict[str, Mapping[str, Any]] = {}
    duplicates: list[str] = []
    for record in records:
        if not isinstance(record, Mapping):
            continue
        case = record.get("case")
        if not isinstance(case, Mapping):
            continue
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id:
            continue
        if case_id in indexed:
            duplicates.append(case_id)
            continue
        indexed[case_id] = record
    return indexed, duplicates


def completion_evidence_error(document: Mapping[str, Any]) -> str | None:
    """Check declared run completeness without requiring a full legacy manifest."""
    run = document.get("run", {})
    if not isinstance(run, Mapping):
        return "run must be an object"
    statuses = [obj["status"] for obj in (document, run) if "status" in obj]
    if any(status not in ("passed", "failed") for status in statuses):
        return "run has not completed"
    if len(set(statuses)) > 1:
        return "status contradicts run.status"
    planned = run.get("planned_case_count")
    if planned is None:
        return None  # Historical summaries may lack both the plan and individual results.
    rows = document.get("results")
    if type(planned) is not int or planned <= 0 or not isinstance(rows, list) or len(rows) != planned:
        return "results must cover the planned number of cases"
    indexed, duplicates = _index_results(rows)
    if duplicates or len(indexed) != planned or not all(key.strip() for key in indexed):
        return "planned cases require unique, non-empty result IDs"
    outcomes = [row.get("hard_pass") for row in rows]
    if not all(isinstance(value, bool) for value in outcomes):
        return "planned cases require boolean hard_pass outcomes"
    summary = document.get("summary")
    if not isinstance(summary, Mapping) or summary.get("cases") != planned:
        return "summary.cases does not match the plan"
    passed = outcomes.count(True)
    if statuses and (statuses[0] == "passed") != (passed == planned):
        return "run status does not match results"
    if "hard_passes" in summary and summary["hard_passes"] != passed:
        return "summary.hard_passes does not match results"
    rate = passed / planned
    if "task_success_rate" in summary and summary["task_success_rate"] not in (rate, round(rate, 4)):
        return "summary.task_success_rate does not match results"
    return None


def regression_evidence_error(
    baseline: Mapping[str, Any], candidate: Mapping[str, Any]
) -> str | None:
    """Require usable outcomes on both sides without requiring identical datasets."""
    case_ids = []
    for side, document in (("baseline", baseline), ("candidate", candidate)):
        summary = document.get("summary")
        if not isinstance(summary, Mapping) or summary.get("task_success_rate") is None:
            return f"{side}: summary.task_success_rate is unavailable"
        rate = metric_ratio(summary["task_success_rate"], f"{side}.summary.task_success_rate")
        records = document.get("results")
        if not isinstance(records, list) or not records:
            return f"{side}: non-empty results are required"
        indexed, duplicates = _index_results(records)
        if duplicates or len(indexed) != len(records) or not all(k.strip() for k in indexed):
            return f"{side}: results require unique, non-empty case IDs"
        if "cases" in summary and metric_int(summary["cases"], f"{side}.summary.cases") != len(records):
            return f"{side}: summary.cases does not match results"
        outcomes = [record.get("hard_pass") for record in indexed.values()]
        if not all(isinstance(value, bool) for value in outcomes):
            return f"{side}: each result requires a boolean hard_pass"
        if abs(rate - round(outcomes.count(True) / len(records), 4)) > 1e-9:
            return f"{side}: summary.task_success_rate does not match results"
        case_ids.append(indexed.keys())
    if case_ids[0].isdisjoint(case_ids[1]):
        return "baseline and candidate have no case IDs in common"
    return None


def _tool_hint_label(hint: Any) -> str:
    # Reports may also be loaded from disk. Never echo a free-form evidence blob.
    if not isinstance(hint, Mapping) or hint.get("source") != "tool_args":
        return ""
    kind = hint.get("kind")
    tool = evidence_label(hint.get("tool"))
    if kind == "missing_call":
        return f"{tool} 未调用"
    if kind == "ambiguous":
        return f"{tool} 多次调用均未满足约束，无法唯一定位"
    pos = hint.get("position")
    if kind not in ("argument_mismatch", "missing_argument") or type(pos) is not int or pos < 1:
        return ""
    path = hint.get("path")
    key = ".".join(evidence_label(k) for k in path[:6]) if isinstance(path, list) else ""
    if hint.get("truncated"):
        key += "…"
    label = "缺失" if kind == "missing_argument" else "不匹配"
    return f"第 {pos} 次工具调用 {tool} · 首个未满足的参数 {key}{label}"


def _trial_summary(record: Mapping[str, Any]) -> dict[str, Any]:
    """Keep per-run observations separate. Trial numbers are not pairing keys."""
    outcomes = record.get("trial_hard_passes") or []
    rows: dict[tuple[int, str, str], dict[str, Any]] = {}
    for item in record.get("trial_failures") or []:
        if not isinstance(item, Mapping):
            continue
        trial = item.get("trial")
        if type(trial) is not int or trial < 1 or (outcomes and trial > len(outcomes)):
            continue
        stage = sanitize_text(item.get("stage") or "?")
        check = sanitize_text(item.get("check") or "?")
        rows[trial, stage, check] = {
            "trial": trial, "stage": stage, "check": check,
            "level": sanitize_text(item.get("level") or "?"),
        }
        if check == "tool_args" and (label := _tool_hint_label(item.get("evidence"))):
            rows[trial, stage, check]["hint"] = label
    known = {row["trial"] for row in rows.values() if row["level"] in ("hard", "?")}
    for trial, passed in enumerate(outcomes, 1):
        if not passed and trial not in known:
            rows[trial, "", ""] = {"trial": trial, "level": "hard"}
    return {
        "passed": sum(bool(value) for value in outcomes),
        "total": len(outcomes),
        "failures": [rows[key] for key in sorted(rows)],
    }


def compare_documents(
    baseline: Mapping[str, Any], candidate: Mapping[str, Any]
) -> dict[str, Any]:
    """Compare two run documents written by the report layer (``results.json``)."""
    base_summary = baseline.get("summary") or {}
    cand_summary = candidate.get("summary") or {}
    base_results = baseline.get("results") or []
    cand_results = candidate.get("results") or []
    base_digest = (baseline.get("run") or {}).get("dataset_digest")
    cand_digest = (candidate.get("run") or {}).get("dataset_digest")
    if base_digest and cand_digest:
        dataset_match: bool | None = base_digest == cand_digest
        dataset_warnings = (
            []
            if dataset_match
            else ["数据集摘要不一致：基线与候选使用的测试内容不同，指标对比仅供参考"]
        )
    else:
        dataset_match = None
        dataset_warnings = ["缺少 dataset_digest，无法确认基线与候选使用同一数据集"]

    base_cases, base_duplicates = _index_results(base_results)
    cand_cases, cand_duplicates = _index_results(cand_results)
    base_issues, _ = collect_document_issues(baseline, "baseline")
    cand_issues, _ = collect_document_issues(candidate, "candidate")
    integrity_warnings = [
        f"{issue['side']}: {issue['message']}"
        for issue in base_issues + cand_issues
        if issue["code"] != "duplicate_case_id"
    ]
    for side, duplicates in (("baseline", base_duplicates), ("candidate", cand_duplicates)):
        if duplicates:
            integrity_warnings.append(
                f"{side}: duplicate case_id(s) ignored after first occurrence: "
                + ", ".join(sorted(set(duplicates)))
            )

    regressions: list[str] = []
    improvements: list[str] = []
    added: list[str] = []
    removed: list[str] = []
    unchanged = 0
    for case_id in sorted(set(base_cases) | set(cand_cases)):
        if case_id not in base_cases:
            added.append(case_id)
        elif case_id not in cand_cases:
            removed.append(case_id)
        else:
            before = bool(base_cases[case_id].get("hard_pass"))
            after = bool(cand_cases[case_id].get("hard_pass"))
            if before and not after:
                regressions.append(case_id)
            elif not before and after:
                improvements.append(case_id)
            else:
                unchanged += 1

    task_rate_before = float(base_summary.get("task_success_rate", 0.0))
    task_rate_after = float(cand_summary.get("task_success_rate", 0.0))
    base_latency, base_latency_reason, base_latency_msg = latency_evidence(base_summary)
    cand_latency, cand_latency_reason, cand_latency_msg = latency_evidence(cand_summary)
    base_cost, base_cost_reason, base_cost_msg = cost_evidence(base_summary)
    cand_cost, cand_cost_reason, cand_cost_msg = cost_evidence(cand_summary)
    base_tokens, base_tokens_reason, base_tokens_msg = tokens_evidence(base_summary)
    cand_tokens, cand_tokens_reason, cand_tokens_msg = tokens_evidence(cand_summary)

    def _availability(
        base_value: float | None,
        base_msg: str,
        cand_value: float | None,
        cand_msg: str,
    ) -> dict[str, Any]:
        parts = []
        if base_value is None:
            parts.append(f"baseline: {base_msg}")
        if cand_value is None:
            parts.append(f"candidate: {cand_msg}")
        return {"comparable": not parts, "reason": "; ".join(parts)}

    metric_availability = {
        "task_success_rate": {"comparable": True, "reason": ""},
        "p95_latency_ms": _availability(
            base_latency, base_latency_msg, cand_latency, cand_latency_msg
        ),
        "avg_tokens": _availability(
            base_tokens, base_tokens_msg, cand_tokens, cand_tokens_msg
        ),
        "avg_cost": _availability(base_cost, base_cost_msg, cand_cost, cand_cost_msg),
        "soft_warning_total": {"comparable": True, "reason": ""},
    }
    metric_deltas = {
        "task_success_rate": round(task_rate_after - task_rate_before, 4),
        "p95_latency_ms": (
            round(cand_latency - base_latency, 2)
            if base_latency is not None and cand_latency is not None
            else None
        ),
        "avg_tokens": (
            round(cand_tokens - base_tokens, 2)
            if base_tokens is not None and cand_tokens is not None
            else None
        ),
        "avg_cost": (
            round(cand_cost - base_cost, 6)
            if base_cost is not None and cand_cost is not None
            else None
        ),
        "soft_warning_total": int(cand_summary.get("soft_warning_total", 0))
        - int(base_summary.get("soft_warning_total", 0)),
    }

    base_dims = (base_summary.get("checks") or {}).get("by_dimension") or {}
    cand_dims = (cand_summary.get("checks") or {}).get("by_dimension") or {}
    dimension_deltas: dict[str, float] = {}
    for dim in sorted(set(base_dims) | set(cand_dims)):
        base_rate = float((base_dims.get(dim) or {}).get("pass_rate", 0.0))
        cand_rate = float((cand_dims.get(dim) or {}).get("pass_rate", 0.0))
        dimension_deltas[dim] = round(cand_rate - base_rate, 4)

    # Explain why: per-case check changes, dimension changes and metric changes.
    improved_reasons: list[dict[str, Any]] = []
    regressed_reasons: list[dict[str, Any]] = []

    def _failed(record: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
        return {
            f"{check.get('layer', '?')}/{check.get('name', '?')}": check
            for check in record.get("checks", [])
            if not check.get("passed")
        }

    for case_id in improvements:
        before_checks = _failed(base_cases[case_id])
        after_checks = _failed(cand_cases[case_id])
        fixed = sorted(set(before_checks) - set(after_checks))
        detail = (
            "修复失败检查：" + ", ".join(fixed)
            if fixed
            else "硬检查从失败变为全部通过"
        )
        improved_reasons.append(
            {
                "type": "case",
                "case_id": case_id,
                "checks_fixed": fixed,
                "detail": detail,
            }
        )
    for case_id in regressions:
        before_checks = _failed(base_cases[case_id])
        after_checks = _failed(cand_cases[case_id])
        new_keys = sorted(set(after_checks) - set(before_checks))
        persisting = sorted(set(after_checks) & set(before_checks))
        new_checks = [
            {
                "name": key,
                "message": str(after_checks[key].get("message") or ""),
            }
            for key in new_keys
        ]
        if new_keys:
            detail = "新增失败检查：" + ", ".join(new_keys)
        elif persisting:
            detail = "原有失败检查仍未修复：" + ", ".join(persisting)
        else:
            detail = "硬检查从通过变为失败"
        regressed_reasons.append(
            {
                "type": "case",
                "case_id": case_id,
                "new_failed_checks": new_checks,
                "persisting_failed_checks": persisting,
                "detail": detail,
            }
        )

    for dim, delta in dimension_deltas.items():
        if delta == 0:
            continue
        dim_before = float((base_dims.get(dim) or {}).get("pass_rate", 0.0))
        dim_after = float((cand_dims.get(dim) or {}).get("pass_rate", 0.0))
        entry = {
            "type": "dimension",
            "name": dim,
            "before": round(dim_before, 4),
            "after": round(dim_after, 4),
            "delta": delta,
            "detail": f"维度 {dim} 通过率 {dim_before:.1%} → {dim_after:.1%}",
        }
        (improved_reasons if delta > 0 else regressed_reasons).append(entry)

    metric_specs: list[tuple[str, str, bool, float | None, float | None, str]] = [
        (
            "task_success_rate",
            "任务成功率",
            True,
            task_rate_before,
            task_rate_after,
            "pct",
        ),
        ("p95_latency_ms", "P95 延迟", False, base_latency, cand_latency, "ms"),
        ("avg_tokens", "平均 Token", False, base_tokens, cand_tokens, "num"),
        ("avg_cost", "平均成本", False, base_cost, cand_cost, "cost"),
        (
            "soft_warning_total",
            "软告警数",
            False,
            float(base_summary.get("soft_warning_total", 0)),
            float(cand_summary.get("soft_warning_total", 0)),
            "int",
        ),
    ]

    def _fmt(value: float, kind: str) -> str:
        if kind == "pct":
            return f"{value * 100:.1f}%"
        if kind == "ms":
            return f"{value:.0f} ms"
        if kind == "num":
            return f"{value:.1f}"
        if kind == "cost":
            return f"{value:.4f}"
        return str(int(value))

    perf_worse = False
    perf_better = False
    for key, label, higher_better, base_value, cand_value, kind in metric_specs:
        metric_delta = metric_deltas[key]
        if metric_delta is None or metric_delta == 0:
            continue
        if base_value is None or cand_value is None:
            continue
        better = (metric_delta > 0) == higher_better
        if key != "task_success_rate":
            perf_worse = perf_worse or not better
            perf_better = perf_better or better
        entry = {
            "type": "metric",
            "metric": key,
            "label": label,
            "before": base_value,
            "after": cand_value,
            "delta": metric_delta,
            "detail": f"{label} {_fmt(base_value, kind)} → {_fmt(cand_value, kind)}",
        }
        (improved_reasons if better else regressed_reasons).append(entry)

    task_rate_delta = round(task_rate_after - task_rate_before, 4)
    quality_worse = bool(regressions) or task_rate_delta < 0
    quality_better = bool(improvements) or task_rate_delta > 0
    if quality_worse:
        verdict = "regressed"
    elif quality_better and perf_worse:
        verdict = "mixed"
    elif quality_better or (not quality_worse and perf_better and not perf_worse):
        verdict = "improved"
    elif perf_better and perf_worse:
        verdict = "mixed"
    elif perf_worse:
        verdict = "regressed"
    else:
        verdict = "unchanged"

    common_cases = sorted(set(base_cases) & set(cand_cases))
    case_diffs: list[dict[str, Any]] = []
    for case_id in common_cases:
        before_record = base_cases[case_id]
        after_record = cand_cases[case_id]
        before_pass = bool(before_record.get("hard_pass"))
        after_pass = bool(after_record.get("hard_pass"))
        raw_before_output = _record_output(before_record)
        raw_after_output = _record_output(after_record)
        before_output = sanitize_text(raw_before_output)
        after_output = sanitize_text(raw_after_output)
        before_tools = sanitize_value(_record_tools(before_record))
        after_tools = sanitize_value(_record_tools(after_record))
        output_changed = raw_before_output != raw_after_output
        tools_changed = tool_signature(before_record) != tool_signature(after_record)
        state_changed = before_record.get("state") != after_record.get("state")
        trials = {"baseline": _trial_summary(before_record), "candidate": _trial_summary(after_record)}
        multi = any(side["total"] > 1 or any(row["trial"] > 1 for row in side["failures"])
                    for side in trials.values())
        if (
            before_pass == after_pass
            and (not multi or trials["baseline"]["failures"] == trials["candidate"]["failures"])
            and not output_changed
            and not tools_changed
            and not state_changed
        ):
            continue
        before_failed = _failed(before_record)
        after_failed = _failed(after_record)
        output_diff: list[str] = []
        if output_changed:
            output_diff = [
                sanitize_text(line)
                for line in difflib.unified_diff(
                    before_output.splitlines(),
                    after_output.splitlines(),
                    fromfile="baseline",
                    tofile="candidate",
                    lineterm="",
                    n=1,
                )
            ]
            if not output_diff:
                output_diff = ["# output changed (sensitive values hidden)"]
        case_diffs.append(
            {
                "case_id": case_id,
                "direction": (
                    "regressed"
                    if before_pass and not after_pass
                    else ("improved" if not before_pass and after_pass else "changed")
                ),
                **({"trial_summary": trials} if multi else {}),
                "hard_pass_before": before_pass,
                "hard_pass_after": after_pass,
                "baseline_output": before_output,
                "candidate_output": after_output,
                "output_changed": output_changed,
                "output_diff": output_diff,
                "baseline_tools": before_tools,
                "candidate_tools": after_tools,
                "tools_changed": tools_changed,
                "state_changed": state_changed,
                "first_divergence": first_divergence(before_record, after_record),
                "new_failed_checks": sorted(set(after_failed) - set(before_failed)),
                "fixed_checks": sorted(set(before_failed) - set(after_failed)),
            }
        )
    base_outcomes = [1.0 if base_cases[cid].get("hard_pass") else 0.0 for cid in common_cases]
    cand_outcomes = [1.0 if cand_cases[cid].get("hard_pass") else 0.0 for cid in common_cases]
    paired_delta = (
        round(sum(c - b for b, c in zip(base_outcomes, cand_outcomes, strict=True)) / len(common_cases), 4)
        if common_cases
        else 0.0
    )
    ci95 = paired_bootstrap_ci(base_outcomes, cand_outcomes)
    p_value = mcnemar_exact_p(len(regressions), len(improvements))
    base_rel = base_summary.get("reliability") or {}
    cand_rel = cand_summary.get("reliability") or {}
    base_k_rows = _pass_k_rows(base_summary)
    cand_k_rows = _pass_k_rows(cand_summary)
    pass_k_comparison: list[dict[str, Any]] = []
    for k in sorted(set(base_k_rows) | set(cand_k_rows)):
        base_row = base_k_rows.get(k) or {}
        cand_row = cand_k_rows.get(k) or {}
        pass_k_comparison.append(
            {
                "k": k,
                "baseline_pass_at_k": base_row.get("pass_at_k"),
                "candidate_pass_at_k": cand_row.get("pass_at_k"),
                "baseline_pass_all_at_k": base_row.get("pass_all_at_k"),
                "candidate_pass_all_at_k": cand_row.get("pass_all_at_k"),
            }
        )
    base_flaky = _flaky_cases(base_results)
    cand_flaky = _flaky_cases(cand_results)
    base_agreement = base_rel.get("trial_agreement_rate")
    cand_agreement = cand_rel.get("trial_agreement_rate")
    reliability = {
        "max_trials_before": int(base_rel.get("max_trials", 1) or 1),
        "max_trials_after": int(cand_rel.get("max_trials", 1) or 1),
        "trial_agreement_before": base_agreement,
        "trial_agreement_after": cand_agreement,
        "trial_agreement_delta": (
            round(float(cand_agreement) - float(base_agreement), 4)
            if base_agreement is not None and cand_agreement is not None
            else None
        ),
        "pass_at_k": pass_k_comparison,
        "flaky_cases_before": sorted(base_flaky),
        "flaky_cases_after": sorted(cand_flaky),
        "new_flaky_cases": sorted(set(cand_flaky) - set(base_flaky)),
        "fixed_flaky_cases": sorted(set(base_flaky) - set(cand_flaky)),
        "flaky_outcomes": {"baseline": base_flaky, "candidate": cand_flaky},
    }
    statistics = {
        "metric": "hard_pass_rate",
        "paired_cases": len(common_cases),
        "delta": paired_delta,
        "ci95": ci95,
        "p_value": p_value,
        "significant": p_value < 0.05,
        "improvements": len(improvements),
        "regressions": len(regressions),
        "method": "paired_bootstrap_ci+exact_mcnemar",
        "resamples": 2000,
        "seed": 20260101,
    }
    return {
        "verdict": verdict,
        "baseline_run_id": (baseline.get("run") or {}).get("run_id"),
        "candidate_run_id": (candidate.get("run") or {}).get("run_id"),
        "metric_deltas": metric_deltas,
        "metric_availability": metric_availability,
        "dimension_deltas": dimension_deltas,
        "statistics": statistics,
        "reliability": reliability,
        "case_diffs": case_diffs,
        "regressions": regressions,
        "improvements": improvements,
        "added": added,
        "removed": removed,
        "unchanged": unchanged,
        "dataset": {
            "baseline_digest": base_digest,
            "candidate_digest": cand_digest,
            "match": dataset_match,
            "warnings": dataset_warnings,
        },
        "integrity": {
            "status": "warnings" if integrity_warnings else "ok",
            "warnings": integrity_warnings,
        },
        "reasons": {
            "improved": sanitize_value(improved_reasons),
            "regressed": sanitize_value(regressed_reasons),
        },
    }

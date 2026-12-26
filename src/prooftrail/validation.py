"""Strict validation of comparison documents before they are indexed by case id.

The validator is shared by the ``compare`` and ``gate`` CLI commands and by
:func:`prooftrail.metrics.compare_documents` (non-strict warnings). It checks
both sides independently and then cross-checks their case identities so a
truncated, duplicated, edited or still-running result file cannot pass a strict
comparison.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping
from typing import Any

from .datasets import (
    case_from_result_record,
    case_manifest,
    manifest_digest,
    missing_result_record_fields,
)
from .models import EvalCase

_COMPLETED_STATUSES = frozenset({"passed", "failed"})


def _issue(side: str, code: str, message: str) -> dict[str, str]:
    return {"side": side, "code": code, "message": message}


def _preview_ids(case_ids: list[str], limit: int = 5) -> str:
    shown = ", ".join(case_ids[:limit])
    if len(case_ids) > limit:
        shown += f", … (+{len(case_ids) - limit})"
    return shown


def _validate_status(document: Mapping[str, Any], run: Mapping[str, Any], side: str) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    top = document.get("status")
    run_status = run.get("status")
    if not isinstance(run_status, str) or not run_status.strip():
        issues.append(_issue(side, "missing_status", "run.status is missing"))
        run_status = None
    if not isinstance(top, str) or not top.strip():
        issues.append(_issue(side, "missing_status", "status is missing"))
        top = None
    if top is not None and run_status is not None and top != run_status:
        issues.append(
            _issue(
                side,
                "contradictory_status",
                f"status={top!r} contradicts run.status={run_status!r}",
            )
        )
    for label, value in (("status", top), ("run.status", run_status)):
        if value is None or value in _COMPLETED_STATUSES:
            continue
        if value == "running":
            issues.append(
                _issue(side, "run_incomplete", f"{label} is 'running'; only completed runs can be compared")
            )
        else:
            issues.append(
                _issue(
                    side,
                    "unfinished_status",
                    f"{label}={value!r} is not a completed status (expected passed or failed)",
                )
            )
    return issues


def _number_value(value: Any, path: str) -> tuple[float | None, str | None]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None, f"{path} must be a number"
    number = float(value)
    if not math.isfinite(number):
        return None, f"{path} must be finite"
    return number, None


def _validate_metric_number(
    value: Any, path: str, side: str, issues: list[dict[str, str]]
) -> None:
    number, error = _number_value(value, path)
    if error is not None or number is None:
        issues.append(_issue(side, "invalid_metric", error or f"{path} is invalid"))
        return
    if number < 0:
        issues.append(_issue(side, "invalid_metric", f"{path} must be a non-negative number"))


def collect_document_issues(
    document: Mapping[str, Any], side: str
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Validate one side and return ``(issues, info)``.

    ``info`` contains the reconstructed cases and manifest digest so callers
    can cross-check baseline vs candidate without reparsing the documents.
    """
    issues: list[dict[str, str]] = []
    info: dict[str, Any] = {
        "cases": [],
        "case_ids": [],
        "manifest": None,
        "digest": None,
        "declared_digest": None,
        "record_count": 0,
    }
    if not isinstance(document, Mapping):
        return [_issue(side, "invalid_document", "document must be a JSON object")], info

    results = document.get("results")
    if not isinstance(results, list):
        issues.append(_issue(side, "invalid_results", "results must be a list"))
        results = []
    elif not results:
        issues.append(_issue(side, "empty_results", "results is empty"))
    info["record_count"] = len(results)

    run = document.get("run")
    if not isinstance(run, Mapping):
        issues.append(_issue(side, "missing_run", "run object is missing"))
        run = {}
    issues.extend(_validate_status(document, run, side))

    cases: list[EvalCase] = []
    case_ids: list[str] = []
    seen: set[str] = set()
    missing_fields: Counter[str] = Counter()
    structural_problem = not results
    hard_pass_values: list[bool] = []

    for index, record in enumerate(results):
        if not isinstance(record, Mapping):
            issues.append(_issue(side, "invalid_record", f"results[{index}] must be an object"))
            structural_problem = True
            continue
        missing = missing_result_record_fields(record)
        if missing:
            missing_fields.update(missing)
            structural_problem = True
        else:
            try:
                case = case_from_result_record(record)
            except ValueError as error:
                issues.append(
                    _issue(side, "invalid_record", f"results[{index}]: {error}")
                )
                structural_problem = True
            else:
                if case.case_id in seen:
                    issues.append(
                        _issue(
                            side,
                            "duplicate_case_id",
                            f"duplicate case_id {case.case_id!r} at results[{index}]",
                        )
                    )
                    structural_problem = True
                else:
                    seen.add(case.case_id)
                    cases.append(case)
                    case_ids.append(case.case_id)
        hard_pass = record.get("hard_pass")
        if not isinstance(hard_pass, bool):
            issues.append(
                _issue(
                    side,
                    "invalid_hard_pass",
                    f"results[{index}].hard_pass must be a boolean",
                )
            )
            structural_problem = True
        else:
            hard_pass_values.append(hard_pass)
    if missing_fields:
        details = ", ".join(
            f"{field} ({count} record(s))" for field, count in sorted(missing_fields.items())
        )
        issues.append(
            _issue(side, "missing_record_fields", f"record(s) missing required field(s): {details}")
        )

    for index, record in enumerate(results):
        if not isinstance(record, Mapping):
            continue
        hard_pass = record.get("hard_pass")
        if not isinstance(hard_pass, bool):
            continue
        failure_evidence: list[str] = []
        record_error = record.get("error")
        if record_error is not None and record_error != "":
            failure_evidence.append("error")
        checks = record.get("checks")
        if isinstance(checks, list):
            for check in checks:
                if (
                    isinstance(check, Mapping)
                    and check.get("level") == "hard"
                    and not check.get("passed", False)
                ):
                    failure_evidence.append("checks")
                    break
        trial_outcomes = record.get("trial_hard_passes")
        trial_valid = False
        if "trial_hard_passes" in record:
            if (
                not isinstance(trial_outcomes, list)
                or not trial_outcomes
                or any(type(value) is not bool for value in trial_outcomes)
            ):
                issues.append(
                    _issue(
                        side,
                        "invalid_trial_hard_passes",
                        f"results[{index}].trial_hard_passes must be a non-empty list of booleans",
                    )
                )
            else:
                trial_valid = True
                if any(value is False for value in trial_outcomes):
                    failure_evidence.append("trial_hard_passes")
        if hard_pass is True and failure_evidence:
            issues.append(
                _issue(
                    side,
                    "hard_pass_conflict",
                    f"results[{index}].hard_pass=true contradicts "
                    + ", ".join(sorted(set(failure_evidence))),
                )
            )
        elif (
            hard_pass is False
            and not failure_evidence
            and isinstance(checks, list)
            and "trial_hard_passes" in record
            and trial_valid
            and trial_outcomes is not None
            and all(value is True for value in trial_outcomes)
        ):
            issues.append(
                _issue(
                    side,
                    "hard_pass_conflict",
                    f"results[{index}].hard_pass=false but no hard failure evidence is present",
                )
            )

    if not structural_problem and cases:
        manifest = case_manifest(cases)
        digest = manifest_digest(manifest)
        info["manifest"] = manifest
        info["digest"] = digest
    info["cases"] = cases
    info["case_ids"] = case_ids

    declared = run.get("dataset_digest")
    if "dataset_digest" not in run or declared is None:
        issues.append(_issue(side, "missing_dataset_digest", "run.dataset_digest is missing"))
    elif not isinstance(declared, str) or not declared.strip():
        issues.append(
            _issue(side, "invalid_dataset_digest", "run.dataset_digest must be a non-empty string")
        )
    else:
        info["declared_digest"] = declared
        if info["digest"] is not None and declared != info["digest"]:
            issues.append(
                _issue(
                    side,
                    "dataset_digest_mismatch",
                    "run.dataset_digest does not match the reconstructed case manifest",
                )
            )

    total = len(results)
    all_hard_valid = len(hard_pass_values) == total
    computed_passes = sum(1 for value in hard_pass_values if value)
    computed_failures = total - computed_passes
    effective_status = None
    run_status_value = run.get("status")
    top_status_value = document.get("status")
    if isinstance(run_status_value, str) and run_status_value in _COMPLETED_STATUSES:
        effective_status = run_status_value
    elif isinstance(top_status_value, str) and top_status_value in _COMPLETED_STATUSES:
        effective_status = top_status_value
    if effective_status == "failed" and all_hard_valid and computed_failures == 0:
        issues.append(
            _issue(
                side,
                "status_hard_failures_mismatch",
                "status is 'failed' but hard_failures is 0",
            )
        )
    elif effective_status == "passed" and all_hard_valid and computed_failures > 0:
        issues.append(
            _issue(
                side,
                "status_hard_failures_mismatch",
                f"status is 'passed' but hard_failures is {computed_failures}",
            )
        )

    run_case_count = run.get("case_count")
    if "case_count" not in run:
        issues.append(_issue(side, "missing_case_count", "run.case_count is missing"))
    elif type(run_case_count) is not int or run_case_count < 0:
        issues.append(_issue(side, "invalid_case_count", "run.case_count must be a non-negative integer"))
    elif run_case_count != total:
        issues.append(
            _issue(
                side,
                "case_count_mismatch",
                f"run.case_count={run_case_count} does not match results count {total}",
            )
        )
    planned = run.get("planned_case_count")
    if planned is not None:
        if type(planned) is not int or planned < 0:
            issues.append(
                _issue(
                    side,
                    "invalid_planned_case_count",
                    "run.planned_case_count must be a non-negative integer",
                )
            )
        elif planned != total:
            issues.append(
                _issue(
                    side,
                    "incomplete_results",
                    f"run.planned_case_count={planned} but only {total} result(s) were written",
                )
            )
    run_hard_failures = run.get("hard_failures")
    if "hard_failures" not in run:
        issues.append(_issue(side, "missing_hard_failures", "run.hard_failures is missing"))
    elif type(run_hard_failures) is not int or run_hard_failures < 0:
        issues.append(
            _issue(side, "invalid_hard_failures", "run.hard_failures must be a non-negative integer")
        )
    elif all_hard_valid and run_hard_failures != computed_failures:
        issues.append(
            _issue(
                side,
                "hard_failures_mismatch",
                f"run.hard_failures={run_hard_failures} does not match results count {computed_failures}",
            )
        )
    for key in ("case_count", "hard_failures"):
        if key not in document:
            continue
        value = document.get(key)
        if type(value) is not int or value < 0:
            issues.append(_issue(side, f"invalid_{key}", f"{key} must be a non-negative integer"))
        elif key == "case_count" and value != total:
            issues.append(
                _issue(
                    side,
                    "case_count_mismatch",
                    f"{key}={value} does not match results count {total}",
                )
            )
        elif key == "hard_failures" and all_hard_valid and value != computed_failures:
            issues.append(
                _issue(
                    side,
                    "hard_failures_mismatch",
                    f"{key}={value} does not match results count {computed_failures}",
                )
            )

    summary = document.get("summary")
    if not isinstance(summary, Mapping):
        issues.append(_issue(side, "missing_summary", "summary object is missing"))
    else:
        summary_cases = summary.get("cases")
        if "cases" not in summary:
            issues.append(_issue(side, "missing_summary_cases", "summary.cases is missing"))
        elif type(summary_cases) is not int or summary_cases < 0:
            issues.append(
                _issue(side, "invalid_summary_cases", "summary.cases must be a non-negative integer")
            )
        elif summary_cases != total:
            issues.append(
                _issue(
                    side,
                    "summary_cases_mismatch",
                    f"summary.cases={summary_cases} does not match results count {total}",
                )
            )
        summary_passes = summary.get("hard_passes")
        if "hard_passes" not in summary:
            issues.append(_issue(side, "missing_summary_hard_passes", "summary.hard_passes is missing"))
        elif type(summary_passes) is not int or summary_passes < 0:
            issues.append(
                _issue(
                    side,
                    "invalid_summary_hard_passes",
                    "summary.hard_passes must be a non-negative integer",
                )
            )
        elif all_hard_valid and summary_passes != computed_passes:
            issues.append(
                _issue(
                    side,
                    "summary_hard_passes_mismatch",
                    f"summary.hard_passes={summary_passes} does not match results count {computed_passes}",
                )
            )
        rate = summary.get("task_success_rate")
        if "task_success_rate" not in summary:
            issues.append(
                _issue(side, "missing_task_success_rate", "summary.task_success_rate is missing")
            )
        else:
            rate_number, rate_error = _number_value(rate, "summary.task_success_rate")
            if rate_error is not None or rate_number is None:
                issues.append(_issue(side, "invalid_task_success_rate", rate_error or "invalid rate"))
            elif all_hard_valid:
                expected_rate = round(computed_passes / total, 4) if total else 0.0
                if abs(rate_number - expected_rate) > 1e-9:
                    issues.append(
                        _issue(
                            side,
                            "summary_task_success_rate_mismatch",
                            f"summary.task_success_rate={rate_number} does not match "
                            f"results value {expected_rate}",
                        )
                    )
        latency_summary = summary.get("latency")
        if "latency" in summary and latency_summary is not None:
            if not isinstance(latency_summary, Mapping):
                issues.append(_issue(side, "invalid_metric", "summary.latency must be an object"))
            else:
                for group_name in ("agent", "wall"):
                    if group_name not in latency_summary:
                        continue
                    group = latency_summary.get(group_name)
                    if not isinstance(group, Mapping):
                        issues.append(
                            _issue(
                                side,
                                "invalid_metric",
                                f"summary.latency.{group_name} must be an object",
                            )
                        )
                        continue
                    for metric_key in ("mean_ms", "p50_ms", "p95_ms"):
                        if metric_key in group and group[metric_key] is not None:
                            _validate_metric_number(
                                group[metric_key],
                                f"summary.latency.{group_name}.{metric_key}",
                                side,
                                issues,
                            )
        tokens_summary = summary.get("tokens")
        if "tokens" in summary and tokens_summary is not None:
            if not isinstance(tokens_summary, Mapping):
                issues.append(_issue(side, "invalid_metric", "summary.tokens must be an object"))
            else:
                for metric_key in ("input", "output", "total", "avg_total"):
                    if metric_key in tokens_summary and tokens_summary[metric_key] is not None:
                        _validate_metric_number(
                            tokens_summary[metric_key],
                            f"summary.tokens.{metric_key}",
                            side,
                            issues,
                        )
        cost_summary = summary.get("cost")
        if "cost" in summary and cost_summary is not None:
            if not isinstance(cost_summary, Mapping):
                issues.append(_issue(side, "invalid_metric", "summary.cost must be an object"))
            else:
                for metric_key in ("total", "avg"):
                    if metric_key in cost_summary and cost_summary[metric_key] is not None:
                        _validate_metric_number(
                            cost_summary[metric_key],
                            f"summary.cost.{metric_key}",
                            side,
                            issues,
                        )
        checks_summary = summary.get("checks")
        if "checks" in summary and checks_summary is not None:
            if not isinstance(checks_summary, Mapping):
                issues.append(_issue(side, "invalid_metric", "summary.checks must be an object"))
            else:
                by_dimension = checks_summary.get("by_dimension")
                if by_dimension is not None and not isinstance(by_dimension, Mapping):
                    issues.append(
                        _issue(
                            side,
                            "invalid_metric",
                            "summary.checks.by_dimension must be an object",
                        )
                    )
                elif isinstance(by_dimension, Mapping):
                    for dim_name, dim_stats in by_dimension.items():
                        if not isinstance(dim_stats, Mapping):
                            issues.append(
                                _issue(
                                    side,
                                    "invalid_metric",
                                    f"summary.checks.by_dimension.{dim_name} must be an object",
                                )
                            )
                            continue
                        if "pass_rate" in dim_stats and dim_stats["pass_rate"] is not None:
                            _validate_metric_number(
                                dim_stats["pass_rate"],
                                f"summary.checks.by_dimension.{dim_name}.pass_rate",
                                side,
                                issues,
                            )
        if "soft_warning_total" in summary:
            soft_total = summary.get("soft_warning_total")
            if type(soft_total) is not int or soft_total < 0:
                issues.append(
                    _issue(
                        side,
                        "invalid_soft_warning_total",
                        "summary.soft_warning_total must be a non-negative integer",
                    )
                )
            elif not structural_problem and all_hard_valid:
                computed_soft = sum(
                    record.get("soft_warning_count", 0)
                    for record in results
                    if isinstance(record, Mapping)
                    and type(record.get("soft_warning_count", 0)) is int
                )
                if soft_total != computed_soft:
                    issues.append(
                        _issue(
                            side,
                            "summary_soft_warning_total_mismatch",
                            f"summary.soft_warning_total={soft_total} does not match "
                            f"results value {computed_soft}",
                        )
                    )
        if "scenarios" in summary and summary.get("scenarios") is not None:
            declared_scenarios = summary.get("scenarios")
            if not isinstance(declared_scenarios, Mapping):
                issues.append(
                    _issue(side, "invalid_summary_scenarios", "summary.scenarios must be an object")
                )
            elif not structural_problem and all_hard_valid and cases and len(results) == len(cases):
                computed_scenarios: dict[str, list[int]] = {}
                for case, record in zip(cases, results, strict=True):
                    bucket = computed_scenarios.setdefault(case.scenario, [0, 0])
                    bucket[0] += 1
                    bucket[1] += 1 if record.get("hard_pass") is True else 0
                for scenario, stats in declared_scenarios.items():
                    key = str(scenario)
                    if not isinstance(stats, Mapping):
                        issues.append(
                            _issue(
                                side,
                                "invalid_summary_scenario",
                                f"summary.scenarios.{key} must be an object",
                            )
                        )
                        continue
                    totals = computed_scenarios.get(key)
                    if totals is None:
                        issues.append(
                            _issue(
                                side,
                                "summary_scenario_mismatch",
                                f"summary.scenarios.{key} is not present in results",
                            )
                        )
                        continue
                    expected_rate = round(totals[1] / totals[0], 4) if totals[0] else 0.0
                    if stats.get("cases") != totals[0]:
                        issues.append(
                            _issue(
                                side,
                                "summary_scenario_mismatch",
                                f"summary.scenarios.{key}.cases={stats.get('cases')} "
                                f"does not match results count {totals[0]}",
                            )
                        )
                    rate_value, rate_error = _number_value(
                        stats.get("pass_rate"), f"summary.scenarios.{key}.pass_rate"
                    )
                    if rate_error is not None or rate_value is None:
                        issues.append(
                            _issue(
                                side,
                                "invalid_summary_scenario",
                                rate_error or f"summary.scenarios.{key}.pass_rate is invalid",
                            )
                        )
                    elif abs(rate_value - expected_rate) > 1e-9:
                        issues.append(
                            _issue(
                                side,
                                "summary_scenario_mismatch",
                                f"summary.scenarios.{key}.pass_rate={rate_value} "
                                f"does not match results value {expected_rate}",
                            )
                        )
                for scenario in sorted(set(computed_scenarios) - set(map(str, declared_scenarios))):
                    issues.append(
                        _issue(
                            side,
                            "summary_scenario_missing",
                            f"summary.scenarios is missing scenario {scenario!r}",
                        )
                    )
    return issues, info


def validate_comparison_documents(
    baseline: Mapping[str, Any], candidate: Mapping[str, Any]
) -> list[dict[str, str]]:
    """Strictly validate both sides and their relationship; returns issues."""
    base_issues, base_info = collect_document_issues(baseline, "baseline")
    cand_issues, cand_info = collect_document_issues(candidate, "candidate")
    issues = base_issues + cand_issues

    base_ids = set(base_info["case_ids"])
    cand_ids = set(cand_info["case_ids"])
    if base_ids != cand_ids:
        missing = sorted(base_ids - cand_ids)
        extra = sorted(cand_ids - base_ids)
        parts = []
        if missing:
            parts.append("missing case_id(s) from baseline: " + _preview_ids(missing))
        if extra:
            parts.append("extra case_id(s) not in baseline: " + _preview_ids(extra))
        issues.append(
            _issue("candidate", "case_ids_mismatch", "case_id set differs from baseline; " + "; ".join(parts))
        )

    base_manifest = base_info.get("manifest")
    cand_manifest = cand_info.get("manifest")
    if isinstance(base_manifest, Mapping) and isinstance(cand_manifest, Mapping):
        if base_info.get("digest") != cand_info.get("digest"):
            changed = sorted(
                case_id
                for case_id in set(base_manifest) & set(cand_manifest)
                if base_manifest[case_id] != cand_manifest[case_id]
            )
            message = "dataset content differs from baseline"
            if changed:
                message += "; changed case_id(s): " + _preview_ids(changed)
            issues.append(_issue("candidate", "dataset_mismatch", message))
    else:
        base_declared = base_info.get("declared_digest")
        cand_declared = cand_info.get("declared_digest")
        if (
            isinstance(base_declared, str)
            and isinstance(cand_declared, str)
            and base_declared != cand_declared
        ):
            issues.append(
                _issue(
                    "candidate",
                    "dataset_mismatch",
                    "run.dataset_digest differs from baseline",
                )
            )
    return issues


def format_issues(issues: list[dict[str, str]]) -> list[str]:
    """Format issues as ``<side>: <message>`` lines for stderr."""
    return [f"{issue['side']}: {issue['message']}" for issue in issues]

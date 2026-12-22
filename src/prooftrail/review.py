"""Human review statistics: agreement between automatic results and human decisions."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

DECISIONS = ("confirmed_badcase", "confirmed_good", "needs_followup")


def summarize_reviews(
    records: Sequence[Mapping[str, Any]], reviews: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """Compare automatic ``hard_pass`` outcomes with human decisions per case."""
    auto_by_case = {
        str(record["case"]["case_id"]): bool(record.get("hard_pass")) for record in records
    }
    review_by_case = {str(review["case_id"]): review for review in reviews}
    decision_counts: dict[str, int] = {decision: 0 for decision in DECISIONS}
    true_positive = false_positive = false_negative = true_negative = needs_followup = 0
    reviewed = 0
    for case_id, auto_pass in auto_by_case.items():
        review = review_by_case.get(case_id)
        if review is None:
            continue
        reviewed += 1
        decision = str(review.get("decision", ""))
        if decision in decision_counts:
            decision_counts[decision] += 1
        if decision == "confirmed_badcase":
            if auto_pass:
                false_negative += 1
            else:
                true_positive += 1
        elif decision == "confirmed_good":
            if auto_pass:
                true_negative += 1
            else:
                false_positive += 1
        elif decision == "needs_followup":
            needs_followup += 1
    decided = true_positive + false_positive + false_negative + true_negative
    auto_failures_decided = true_positive + false_positive
    auto_passes_decided = true_negative + false_negative
    return {
        "total_cases": len(auto_by_case),
        "reviewed_cases": reviewed,
        "unreviewed_cases": len(auto_by_case) - reviewed,
        "decisions": decision_counts,
        "confusion": {
            "true_positive": true_positive,
            "false_positive": false_positive,
            "false_negative": false_negative,
            "true_negative": true_negative,
            "needs_followup": needs_followup,
        },
        "agreement_rate": round((true_positive + true_negative) / decided, 4) if decided else None,
        "failure_confirm_rate": (
            round(true_positive / auto_failures_decided, 4) if auto_failures_decided else None
        ),
        "pass_confirm_rate": (
            round(true_negative / auto_passes_decided, 4) if auto_passes_decided else None
        ),
    }


def _percent(value: float | None) -> str:
    return f"{value * 100:.1f}%" if value is not None else "n/a"


def render_review_stats(run_id: str, stats: Mapping[str, Any]) -> str:
    confusion = stats.get("confusion") or {}
    decisions = stats.get("decisions") or {}
    lines = [
        f"# Review Stats — {run_id}",
        "",
        f"- Cases: {stats.get('total_cases', 0)} "
        f"(reviewed {stats.get('reviewed_cases', 0)}, unreviewed {stats.get('unreviewed_cases', 0)})",
        "- Decisions: " + ", ".join(f"{name}={count}" for name, count in decisions.items()),
        f"- Agreement rate: {_percent(stats.get('agreement_rate'))}",
        f"- Auto-failure confirmation rate: {_percent(stats.get('failure_confirm_rate'))}",
        f"- Auto-pass confirmation rate: {_percent(stats.get('pass_confirm_rate'))}",
        "",
        "| Auto result | Human decision | Count |",
        "| --- | --- | ---: |",
        f"| fail | confirmed_badcase | {confusion.get('true_positive', 0)} |",
        f"| fail | confirmed_good | {confusion.get('false_positive', 0)} |",
        f"| pass | confirmed_badcase | {confusion.get('false_negative', 0)} |",
        f"| pass | confirmed_good | {confusion.get('true_negative', 0)} |",
        f"| any | needs_followup | {confusion.get('needs_followup', 0)} |",
        "",
    ]
    return "\n".join(lines)

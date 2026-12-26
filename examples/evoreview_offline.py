"""Exercise EvoReview's local reviewer and comment upsert with no GitHub credentials."""

from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from prooftrail import (
    CheckResult,
    EvalCase,
    EvaluationEngine,
    NormalizedTrace,
    ProjectAdapter,
    ResultStore,
    TraceEvent,
)

# Use fixed expected positions, independent of the reviewer's diff parser.
BAD_LINE = "except Exception: pass"
ADDED = {
    "swallowed_error": BAD_LINE,
    "propagate_error": "except OSError: raise",
    "format_only": "except OSError:  raise",
}
ISSUE = "https://example.invalid/issues/42"


def make_case(name):
    expect_finding = name == "swallowed_error"
    previous = BAD_LINE if name == "propagate_error" else "except OSError: raise"
    diff = f"""diff --git a/receipt.py b/receipt.py
--- a/receipt.py
+++ b/receipt.py
@@ -8,3 +8,3 @@
     try:
         save()
-    {previous}
+    {ADDED[name]}
"""
    return EvalCase(
        name,
        input=diff,
        expected={"finding": expect_finding},
        metadata={
            "final_state": {
                "comments": 1 if expect_finding else 0,
                "creates": 1 if expect_finding else 0,
                "updates": 1 if expect_finding else 0,
                "published_evidence": expect_finding,
            }
        },
    )


class CommentService:
    """Only implements the in-memory operations needed by the upsert algorithm."""

    def __init__(self):
        self.comments = {}
        self.writes = []

    def _json(self, method, url, payload=None, **kwargs):
        endpoint = ISSUE + "/comments"
        if method == "GET" and url == endpoint + "?per_page=100":
            return [{"url": k, "body": v} for k, v in self.comments.items()]
        if method == "POST" and url == endpoint:
            key = f"{endpoint}/{len(self.comments) + 1}"
        elif method == "PATCH" and url in self.comments:
            key = url
        else:
            raise ValueError("unexpected offline comment operation")
        self.comments[key] = payload["body"]
        self.writes.append(method)

    def snapshot(self):
        return {
            "comments": len(self.comments),
            "creates": self.writes.count("POST"),
            "updates": self.writes.count("PATCH"),
            "published_evidence": any(BAD_LINE in body for body in self.comments.values()),
        }


def evo_hooks():
    # Optional dependency. No client instance, token, webhook listener or network transport.
    from evoagent.adapters.github import GitHubClient
    from evoagent.agent.reviewers import LocalRuleReviewer
    from evoagent.app.comments import review_comment_marker
    from evoagent.domain.diff_parser import parse_unified_diff
    from evoagent.domain.report import to_inline_markdown

    def review(diff):
        return [asdict(f) for f in LocalRuleReviewer().review(diff, parse_unified_diff(diff))]

    def deliver(service, finding, delivery):
        marker = review_comment_marker("demo", ISSUE, delivery)
        GitHubClient.upsert_comment(service, ISSUE, to_inline_markdown(finding), marker)

    return review, deliver


def review_checks(case, trace):
    found = trace.fields["findings"]
    if not case.expected["finding"]:
        return [CheckResult("behavior", "hard", "no_false_positive", not found)]
    return [
        CheckResult(
            "behavior",
            "hard",
            "detect_swallowed_error",
            len(found) == 1 and found[0].get("rule_id") == "REL-EMPTY-EXCEPT",
        ),
        CheckResult(
            "behavior",
            "hard",
            "changed_line",
            bool(found)
            and all(f.get("path") == "receipt.py" and f.get("line") == 10 for f in found),
        ),
        CheckResult(
            "behavior",
            "hard",
            "matching_evidence",
            bool(found) and all(str(f.get("evidence", "")).strip() == BAD_LINE for f in found),
        ),
    ]


def adapter(review, deliver):
    def call(case, context):
        service = CommentService()
        found = review(case.input)
        for delivery in ("delivery-1", "delivery-2"):
            for finding in found:
                deliver(service, finding, delivery)
        trace = NormalizedTrace(
            trace_id=uuid4().hex,
            final_output=f"{len(found)} finding(s)",
            fields={"findings": found},
            events=tuple(TraceEvent("Tool", verb, duration_known=False) for verb in service.writes),
        )
        return service, trace

    return ProjectAdapter(
        "evoreview-local",
        call,
        lambda handle, case: handle[1],
        read_state=lambda handle, case: handle[0].snapshot(),
        extra_checks=review_checks,
    )


def run(root: Path, hooks):
    with ResultStore(root / "review.db") as store:
        return EvaluationEngine(adapter(*hooks), store).run_suite(
            [make_case(name) for name in ADDED],
            suite="review",
            run_id="offline-review",
        )


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        document = run(Path(folder), evo_hooks())
        for row in document["results"]:
            print(row["case"]["case_id"], row["state"], [f["check"] for f in row["trial_failures"]])
        raise SystemExit(int(bool(document["hard_failures"])))

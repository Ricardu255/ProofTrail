"""Check the adapter independently of an installed EvoReview checkout."""

from pathlib import Path

import pytest


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from examples import evoreview_offline

    return evoreview_offline


def evaluate(tmp_path, demo, fault=None):
    def review(diff):
        target = "+    " + demo.BAD_LINE in diff
        if fault == "miss" or (not target and fault != "false_positive"):
            return []
        return [
            {
                "rule_id": "REL-EMPTY-EXCEPT",
                "path": "other.py" if fault == "file" else "receipt.py",
                "line": 9 if fault == "line" else 10,
                "evidence": "wrong" if fault == "evidence" else demo.BAD_LINE,
            }
        ]

    def deliver(service, finding, delivery):
        endpoint = demo.ISSUE + "/comments"
        comments = service._json("GET", endpoint + "?per_page=100")
        body = "no evidence" if fault == "render" else finding["evidence"]
        if not comments or fault == "duplicate":
            service._json("POST", endpoint, {"body": body})
        else:
            service._json("PATCH", comments[0]["url"], {"body": body})

    return {r["case"]["case_id"]: r for r in demo.run(tmp_path, (review, deliver))["results"]}


def test_review_replay_updates_one_comment_and_ignores_removed_code(tmp_path, demo):
    rows = evaluate(tmp_path, demo)
    assert len(rows) == 3 and all(r["hard_pass"] for r in rows.values())
    assert rows["swallowed_error"]["state"] == {
        "comments": 1,
        "creates": 1,
        "updates": 1,
        "published_evidence": True,
    }
    for key in ("propagate_error", "format_only"):
        assert rows[key]["state"]["comments"] == 0
        diff = demo.make_case(key).input
        assert diff.splitlines()[-2][1:] != diff.splitlines()[-1][1:]


@pytest.mark.parametrize(
    "fault,expected",
    [
        (
            "miss",
            {
                "detect_swallowed_error",
                "changed_line",
                "matching_evidence",
                "final_state:comments",
                "final_state:creates",
                "final_state:updates",
                "final_state:published_evidence",
            },
        ),
        ("line", {"changed_line"}),
        ("file", {"changed_line"}),
        ("evidence", {"matching_evidence", "final_state:published_evidence"}),
        ("render", {"final_state:published_evidence"}),
        ("duplicate", {"final_state:comments", "final_state:creates", "final_state:updates"}),
        (
            "false_positive",
            {
                "no_false_positive",
                "final_state:comments",
                "final_state:creates",
                "final_state:updates",
                "final_state:published_evidence",
            },
        ),
    ],
)
def test_injected_fault_is_detected_for_the_right_reason(tmp_path, demo, fault, expected):
    rows = evaluate(tmp_path, demo, fault)
    for name, row in rows.items():
        affected = (name == "swallowed_error") != (fault == "false_positive")
        assert row["hard_pass"] is not affected
        assert {f["check"] for f in row["trial_failures"]} == (expected if affected else set())

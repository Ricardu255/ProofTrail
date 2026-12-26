"""Later execution failures must be visible independently of the first trace."""

import json

from prooftrail.metrics import compare_documents, summarize_records
from prooftrail.report import render_compare


def doc(run, outcomes, failures=()):
    records = [
        {
            "case": {"case_id": "refund", "suite": "s", "scenario": "normal"},
            "hard_pass": all(outcomes),
            "trial_hard_passes": outcomes,
            "trace": {"trace_id": "t", "final_output": "done", "events": []},
            "traces_count": len(outcomes),
            "checks": [],
            "soft_warning_count": 0,
            "trial_failures": list(failures),
        }
    ]
    return {"run": {"run_id": run}, "results": records, "summary": summarize_records(records)}


def failure(n, name="tool_args", stage="behavior"):
    return {
        "trial": n,
        "stage": stage,
        "check": name,
        "message": "PRIVATE",
        "level": "hard",
        "actual": {"token": "PRIVATE"},
    }


def test_later_trial_is_visible_without_inventing_a_trace():
    base = doc("b", [True] * 3)
    cand = doc("c", [True, False, True], [failure(2), failure(2)])
    result = compare_documents(base, cand)
    diff = result["case_diffs"][0]
    assert result["verdict"] == "regressed"
    assert diff["first_divergence"]["evidence_scope"] == "first_trial_only"
    assert diff["new_failed_checks"] == []  # legacy check comparison remains first-trace based
    assert diff["trial_summary"]["candidate"]["passed"] == 2
    text = render_compare(result)
    assert text.count("第 2 次试验") == 1
    assert "behavior/tool_args" in text and "2/3" in text and "仅首轮" in text
    assert "PRIVATE" not in json.dumps(result)
    assert not compare_documents(base, base)["case_diffs"]


def test_changed_failure_rounds_sorted_even_if_both_versions_fail():
    old = doc("a", [False, True, True], [failure(1)])
    new = doc("b", [True, False, False], [failure(3, "timeout", "execute"), failure(2)])
    result = compare_documents(old, new)
    assert result["case_diffs"][0]["direction"] == "changed"
    text = render_compare(result)
    assert text.index("第 2 次试验") < text.index("第 3 次试验")
    assert "execute/timeout" in text
    assert not compare_documents(new, new)["case_diffs"]


def test_missing_legacy_failure_detail_does_not_invent_a_check():
    old = doc("a", [True, False])
    del old["results"][0]["trial_failures"]
    new = doc("b", [True, True])
    text = render_compare(compare_documents(old, new))
    assert "第 2 次试验" in text and "缺少检查明细" in text
    assert "tool_args" not in text


def test_secret_value_and_sensitive_path_are_not_reported():
    from prooftrail.behavior import tool_failure_hint
    from prooftrail.models import CheckResult

    check = CheckResult(
        "behavior", "hard", "tool_args", False,
        actual=[{"tool": "refund", "args": {"token": "SECRET"}}],
        expected=[{"tool": "refund", "args": {"token": "wanted"}}],
    )
    hint = tool_failure_hint(check)
    assert hint["path"] == ["[hidden]"]
    assert "SECRET" not in str(hint) and "wanted" not in str(hint)
    hint["raw"] = "SECRET"
    new = doc("c", [True, False], [{**failure(2), "evidence": hint}])
    assert "SECRET" not in json.dumps(compare_documents(doc("b",[True,True]), new))

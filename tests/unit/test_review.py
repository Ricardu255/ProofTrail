from prooftrail.review import render_review_stats, summarize_reviews


def _record(case_id, passed):
    return {"case": {"case_id": case_id}, "hard_pass": passed}


def _review(case_id, decision):
    return {"case_id": case_id, "decision": decision, "conclusion": "x"}


def test_summarize_reviews_confusion_and_rates():
    records = [
        _record("pass-ok", True),
        _record("fail-bad", False),
        _record("pass-bad", True),
        _record("fail-good", False),
        _record("unreviewed", True),
    ]
    reviews = [
        _review("pass-ok", "confirmed_good"),
        _review("fail-bad", "confirmed_badcase"),
        _review("pass-bad", "confirmed_badcase"),
        _review("fail-good", "confirmed_good"),
        _review("ghost", "confirmed_badcase"),
    ]
    stats = summarize_reviews(records, reviews)
    assert stats["total_cases"] == 5
    assert stats["reviewed_cases"] == 4
    assert stats["unreviewed_cases"] == 1
    assert stats["decisions"] == {
        "confirmed_badcase": 2,
        "confirmed_good": 2,
        "needs_followup": 0,
    }
    assert stats["confusion"] == {
        "true_positive": 1,
        "false_positive": 1,
        "false_negative": 1,
        "true_negative": 1,
        "needs_followup": 0,
    }
    assert stats["agreement_rate"] == 0.5
    assert stats["failure_confirm_rate"] == 0.5
    assert stats["pass_confirm_rate"] == 0.5


def test_summarize_reviews_needs_followup_and_empty_cases():
    stats = summarize_reviews(
        [_record("a", False)], [_review("a", "needs_followup")]
    )
    assert stats["decisions"]["needs_followup"] == 1
    assert stats["confusion"]["needs_followup"] == 1
    assert stats["agreement_rate"] is None
    assert stats["failure_confirm_rate"] is None
    assert stats["pass_confirm_rate"] is None

    empty = summarize_reviews([], [])
    assert empty["total_cases"] == 0
    assert empty["agreement_rate"] is None
    text = render_review_stats("run-1", empty)
    assert "Review Stats — run-1" in text
    assert "Agreement rate: n/a" in text

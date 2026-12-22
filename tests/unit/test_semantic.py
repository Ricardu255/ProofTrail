import pytest

from prooftrail.llm import extract_json_object
from prooftrail.models import CheckResult, EvalCase, NormalizedTrace
from prooftrail.semantic import diagnose_failure, evaluate_semantics


class FakeReviewer:
    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def request_json(self, prompt):
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _trace(**kwargs):
    defaults = dict(trace_id="t", final_output="180万", fields={"context": "Q3 营收 180万"})
    defaults.update(kwargs)
    return NormalizedTrace(**defaults)


def _case(**kwargs):
    defaults = dict(
        case_id="c",
        input={"message": "Q3 营收？"},
        expected={"reference_answer": "2026 Q3 营收 180万"},
    )
    defaults.update(kwargs)
    return EvalCase(**defaults)


def test_evaluate_semantics_all_criteria_pass():
    reviewer = FakeReviewer(
        [
            {"verdict": "PASS", "score": 0.9, "reason": "relevant"},
            {"verdict": "pass", "score": 1, "reason": "same meaning"},
            {"verdict": "PASS", "reason": "grounded"},
        ]
    )
    rows = evaluate_semantics(_case(), _trace(), reviewer)
    assert [row["name"] for row in rows] == ["answer_relevance", "reference_correctness", "groundedness"]
    assert all(row["verdict"] == "PASS" for row in rows)
    assert rows[0]["score"] == 0.9
    assert rows[2]["score"] == 1.0  # default inferred from PASS
    assert len(reviewer.prompts) == 3
    assert "Criterion (answer_relevance)" in reviewer.prompts[0]


def test_evaluate_semantics_reads_question_from_messages_input():
    case = _case(
        input={
            "messages": [
                {"role": "system", "content": "be concise"},
                {"role": "user", "content": "What was Q3 revenue?"},
            ]
        }
    )
    reviewer = FakeReviewer([{"verdict": "PASS", "score": 1.0, "reason": "relevant"}])
    rows = evaluate_semantics(case, _trace(), reviewer, ["answer_relevance"])
    assert rows[0]["verdict"] == "PASS"
    assert "What was Q3 revenue?" in reviewer.prompts[0]

    multimodal = _case(
        input={
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "part one"},
                        {"type": "text", "text": "part two"},
                    ],
                }
            ]
        }
    )
    reviewer2 = FakeReviewer([{"verdict": "PASS", "score": 1.0}])
    evaluate_semantics(multimodal, _trace(), reviewer2, ["answer_relevance"])
    assert "part one" in reviewer2.prompts[0]
    assert "part two" in reviewer2.prompts[0]


def test_evaluate_semantics_skips_missing_inputs_and_reviewer():
    rows = evaluate_semantics(_case(), _trace(), None)
    assert all(row["verdict"] == "SKIPPED" for row in rows)

    reviewer = FakeReviewer([])
    case = _case(expected={}, input={})
    trace = _trace(fields={})
    rows = evaluate_semantics(case, trace, reviewer, ["answer_relevance", "reference_correctness", "groundedness"])
    assert all(row["verdict"] == "SKIPPED" for row in rows)
    assert "missing user request" in rows[0]["reason"]
    assert "missing case.expected.reference_answer" in rows[1]["reason"]
    assert "missing retrieval context" in rows[2]["reason"]


def test_evaluate_semantics_majority_vote_and_agreement():
    reviewer = FakeReviewer(
        [
            {"verdict": "PASS", "score": 1.0},
            {"verdict": "FAIL", "score": 0.0},
            {"verdict": "PASS", "score": 0.8},
        ]
    )
    rows = evaluate_semantics(_case(), _trace(), reviewer, ["answer_relevance"], samples=3)
    row = rows[0]
    assert row["verdict"] == "PASS"
    assert row["score"] == pytest.approx(0.6)
    assert row["agreement"] == pytest.approx(0.6667, abs=1e-4)
    assert row["samples"] == 3


def test_evaluate_semantics_isolates_reviewer_errors():
    reviewer = FakeReviewer([RuntimeError("boom"), ValueError("bad json")])
    rows = evaluate_semantics(_case(), _trace(), reviewer, ["answer_relevance"], samples=2)
    assert rows[0]["verdict"] == "ERROR"
    assert "boom" in rows[0]["reason"]
    assert rows[0]["errors"] == ["boom", "bad json"]


def test_evaluate_semantics_validates_verdict_and_score():
    for reply, message in [
        ({"verdict": "MAYBE"}, "verdict"),
        ({"verdict": "PASS", "score": 1.5}, "score"),
        ({"verdict": "PASS", "score": "high"}, "score"),
    ]:
        rows = evaluate_semantics(_case(), _trace(), FakeReviewer([reply]), ["answer_relevance"])
        assert rows[0]["verdict"] == "ERROR"
        assert message in rows[0]["reason"]


def test_evaluate_semantics_rejects_bad_config():
    with pytest.raises(ValueError, match="unknown semantic evaluator"):
        evaluate_semantics(_case(), _trace(), None, ["nope"])
    with pytest.raises(ValueError, match="positive integer"):
        evaluate_semantics(_case(), _trace(), None, samples=0)


def test_extract_json_object_handles_code_fences_and_extra_text():
    assert extract_json_object('```json\n{"verdict": "PASS", "score": 1}\n```')["verdict"] == "PASS"
    assert extract_json_object('Here you go: {"a": 1} trailing')["a"] == 1
    with pytest.raises(ValueError):
        extract_json_object("")
    with pytest.raises(ValueError):
        extract_json_object("[1, 2]")


def _failed_check():
    return CheckResult(
        layer="structure",
        level="hard",
        name="keyword",
        passed=False,
        actual="nothing",
        expected="Q4",
        message="final_output failed contains",
        dimension="correctness",
    )


def test_diagnose_failure_parses_advisory_json_and_sends_evidence():
    reviewer = FakeReviewer(
        [
            {
                "failure_type": "TOOL",
                "summary": "search returned nothing",
                "suspected_modules": ["SearchTool", "Planner", ""],
                "suggestion": "check the search query builder",
            }
        ]
    )
    diagnosis = diagnose_failure(
        _case(), _trace(), [_failed_check()], reviewer
    )
    assert diagnosis == {
        "authoritative": False,
        "failure_type": "tool",
        "summary": "search returned nothing",
        "suspected_modules": ["SearchTool", "Planner"],
        "suggestion": "check the search query builder",
    }
    assert "final_output failed contains" in reviewer.prompts[0]
    assert '"task"' in reviewer.prompts[0]


def test_diagnose_failure_handles_no_failures_bad_types_and_errors():
    assert diagnose_failure(_case(), _trace(), [], FakeReviewer([])) == {}
    assert diagnose_failure(_case(), _trace(), [_failed_check()], None) == {}

    weird = FakeReviewer(
        [{"failure_type": "cosmic-ray", "summary": "x" * 900, "suspected_modules": "oops"}]
    )
    diagnosis = diagnose_failure(_case(), _trace(), [_failed_check()], weird)
    assert diagnosis["failure_type"] == "unknown"
    assert diagnosis["suspected_modules"] == []
    assert len(diagnosis["summary"]) == 500

    broken = diagnose_failure(
        _case(), _trace(), [_failed_check()], FakeReviewer([RuntimeError("boom")])
    )
    assert broken == {"authoritative": False, "error": "boom"}

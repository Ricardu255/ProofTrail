import json

from prooftrail.interop import (
    export_interop_jsonl,
    to_deepeval_cases,
    to_ragas_samples,
)


def _record():
    return {
        "case": {"case_id": "c1", "scenario": "rag"},
        "input": {"message": "年假几天？"},
        "expected": {"reference_answer": "10 天"},
        "trace": {
            "final_output": "年假为 10 天。",
            "fields": {"context": "员工年假 10 天"},
        },
        "hard_pass": True,
    }


def test_ragas_samples_export():
    rows = to_ragas_samples([_record()])
    assert rows == [
        {
            "user_input": "年假几天？",
            "response": "年假为 10 天。",
            "reference": "10 天",
            "retrieved_contexts": ["员工年假 10 天"],
        }
    ]


def test_deepeval_cases_export(tmp_path):
    rows = to_deepeval_cases([_record()])
    assert rows[0]["input"] == "年假几天？"
    assert rows[0]["actual_output"] == "年假为 10 天。"
    assert rows[0]["expected_output"] == "10 天"
    assert rows[0]["retrieval_context"] == ["员工年假 10 天"]
    assert rows[0]["metadata"] == {"case_id": "c1", "scenario": "rag", "hard_pass": True}

    out = export_interop_jsonl({"results": [_record()]}, "deepeval", tmp_path / "d.jsonl")
    lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 1 and lines[0]["metadata"]["case_id"] == "c1"
    with pytest.raises(ValueError):
        export_interop_jsonl({}, "unknown", tmp_path / "x.jsonl")


import pytest  # noqa: E402

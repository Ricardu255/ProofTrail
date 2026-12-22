import json
from pathlib import Path

import pytest

from prooftrail.datasets import case_manifest, load_cases, manifest_digest, validate_cases
from prooftrail.models import EvalCase

ROOT = Path(__file__).resolve().parents[2]


def test_load_cases_smoke_json():
    cases = load_cases(ROOT / "examples" / "cases" / "smoke.json")
    assert len(cases) == 9
    assert {case.suite for case in cases} == {"smoke"}
    assert len(case_manifest(cases)) == 9
    assert validate_cases(cases) == []


def test_load_cases_jsonl_and_validation_errors(tmp_path):
    path = tmp_path / "cases.jsonl"
    path.write_text(
        json.dumps({"id": "a", "input": "x"}) + "\n" + json.dumps({"id": "b", "input": "y"}) + "\n",
        encoding="utf-8",
    )
    cases = load_cases(path, "custom")
    assert [case.case_id for case in cases] == ["a", "b"]
    assert {case.suite for case in cases} == {"custom"}

    duplicate = tmp_path / "dup.jsonl"
    duplicate.write_text('{"id": "a"}\n{"id": "a"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate case_id"):
        load_cases(duplicate)

    bad = tmp_path / "bad.jsonl"
    bad.write_text("{not-json}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid JSON"):
        load_cases(bad)

    empty = tmp_path / "empty.jsonl"
    empty.write_text("\n", encoding="utf-8")
    with pytest.raises(ValueError, match="empty"):
        load_cases(empty)

    with pytest.raises(FileNotFoundError):
        load_cases(tmp_path / "missing.json")


def test_validate_cases_reports_metadata_errors():
    cases = [
        EvalCase.from_dict({"id": "a", "metadata": {"trials": 0}}),
        EvalCase.from_dict({"id": "b", "metadata": {"tool_behavior": {"bogus": 1}}}),
        EvalCase.from_dict({"id": "c", "metadata": {"semantic_evaluators": ["nope"]}}),
        EvalCase.from_dict({"id": "d", "metadata": {"system_constraints": {"step_limit": 1}}}),
        EvalCase.from_dict({"id": "e", "metadata": {"semantic_evaluators": "answer_relevance"}}),
    ]
    errors = validate_cases(cases)
    assert len(errors) == 5
    assert any("trials" in error for error in errors)
    assert any("unknown tool_behavior" in error for error in errors)
    assert any("unknown semantic evaluator" in error for error in errors)
    assert any("unknown system_constraints" in error for error in errors)
    assert any("must be a list" in error for error in errors)


def test_manifest_digest_is_stable_and_content_sensitive():
    manifest = case_manifest(
        [
            EvalCase.from_dict({"id": "a", "input": "x", "expected": {"k": 1}}),
            EvalCase.from_dict({"id": "b", "input": "y"}),
        ]
    )
    digest = manifest_digest(manifest)
    assert len(digest) == 64
    assert digest == manifest_digest(dict(reversed(list(manifest.items()))))
    changed = dict(manifest)
    changed["a"] = "0" * 64
    assert manifest_digest(changed) != digest
    assert manifest_digest({}) != digest


def test_case_manifest_changes_when_content_changes():
    a = EvalCase.from_dict({"id": "a", "input": "x", "expected": {"k": 1}})
    b = EvalCase.from_dict({"id": "a", "input": "x", "expected": {"k": 2}})
    assert case_manifest([a]) != case_manifest([b])
    assert case_manifest([a]) == case_manifest([a])

"""Second-review items 5, 6 and 7: strict consistency, input errors and unified diff."""

from __future__ import annotations

import copy
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

from prooftrail import (
    EvalCase,
    EvaluationEngine,
    NormalizedTrace,
    ProjectAdapter,
    ResultStore,
    load_adapter,
    load_cases,
)
from prooftrail.cli import main
from prooftrail.metrics import compare_documents, summarize_records
from prooftrail.report import render_compare
from prooftrail.trace_diff import first_divergence
from prooftrail.validation import validate_comparison_documents

ROOT = Path(__file__).resolve().parents[2]
CASE_DIR = ROOT / "examples" / "case_study"


def _run_doc(tmp: Path, adapter_name: str, run_id: str) -> dict:
    with ResultStore(tmp / f"{run_id}.db") as store:
        return EvaluationEngine(
            load_adapter(CASE_DIR / "adapters" / f"{adapter_name}.py"), store
        ).run_suite(
            load_cases(CASE_DIR / "cases.json"),
            suite="support_cases",
            source="offline",
            run_id=run_id,
        )


@pytest.fixture(scope="module")
def case_docs(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("review-validation")
    return _run_doc(tmp, "support_v1", "case-study-v1"), _run_doc(tmp, "support_v2", "case-study-v2")


def _write(path: Path, document: dict) -> Path:
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return path


def _compare(baseline: Path, candidate: Path) -> int:
    return main(
        ["compare", "--baseline", str(baseline), "--candidate", str(candidate), "--require-same-dataset"]
    )


def _gate(baseline: Path, results: Path) -> int:
    return main(
        [
            "gate",
            "--baseline",
            str(baseline),
            "--results",
            str(results),
            "--policy",
            str(CASE_DIR / "policy.json"),
            "--require-same-dataset",
        ]
    )


def test_strict_rejects_trial_hard_pass_conflict(case_docs, tmp_path, capsys):
    v1, _ = case_docs
    bad = copy.deepcopy(v1)
    bad["results"][0]["trial_hard_passes"] = [False]
    assert bad["results"][0]["hard_pass"] is True
    base = _write(tmp_path / "base.json", v1)
    candidate = _write(tmp_path / "conflict.json", bad)
    assert _compare(base, candidate) == 2
    err = capsys.readouterr().err
    assert "candidate" in err
    assert "hard_pass" in err or "trial_hard_passes" in err
    assert _gate(base, candidate) == 2
    assert any(
        issue["side"] == "candidate" and "hard_pass" in issue["message"]
        for issue in validate_comparison_documents(v1, bad)
    )


def test_strict_rejects_failed_status_without_hard_failures(case_docs, tmp_path, capsys):
    v1, _ = case_docs
    bad = copy.deepcopy(v1)
    bad["run"]["status"] = "failed"
    bad["status"] = "failed"
    base = _write(tmp_path / "base.json", v1)
    candidate = _write(tmp_path / "status.json", bad)
    assert _compare(base, candidate) == 2
    err = capsys.readouterr().err
    assert "candidate" in err
    assert "status" in err
    assert _gate(base, candidate) == 2
    assert any(
        issue["side"] == "candidate" and "status" in issue["message"]
        for issue in validate_comparison_documents(v1, bad)
    )


def test_strict_accepts_consistent_failed_run_with_global_hard_check(tmp_path):
    def call_agent(case, context):
        return {"trace_id": "dup", "output": "ok"}

    def read_trace(handle, case):
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    adapter = ProjectAdapter(name="dup", call_agent=call_agent, read_trace=read_trace)
    with ResultStore(tmp_path / "dup.db") as store:
        doc = EvaluationEngine(adapter, store).run_suite(
            [EvalCase(case_id="a"), EvalCase(case_id="b")], suite="s", run_id="dup-run"
        )
    assert doc["status"] == "failed"
    assert doc["hard_failures"] == 2
    for record in doc["results"]:
        assert record["hard_pass"] is False
        assert record["trial_hard_passes"] == [True]
        failed = [check["name"] for check in record["checks"] if not check["passed"]]
        assert failed == ["unique_trace_id"]
    assert validate_comparison_documents(doc, doc) == []
    path = _write(tmp_path / "dup.json", doc)
    assert _compare(path, path) == 0


def test_strict_compare_invalid_metric_values_return_2_with_side_and_path(case_docs, tmp_path, capsys):
    v1, v2 = case_docs
    base = _write(tmp_path / "base.json", v1)
    regression = _write(tmp_path / "regression.json", v2)
    assert _compare(base, regression) == 1

    for bad_value, label in [("oops", "str"), (math.nan, "nan"), ({"x": 1}, "dict"), (True, "bool")]:
        bad = copy.deepcopy(v1)
        bad["summary"]["latency"]["agent"]["p95_ms"] = bad_value
        candidate = _write(tmp_path / f"bad-{label}.json", bad)
        capsys.readouterr()
        assert _compare(base, candidate) == 2
        err = capsys.readouterr().err
        assert "candidate" in err
        assert "summary.latency.agent.p95_ms" in err
        assert "Traceback" not in err
        assert _gate(base, candidate) == 2

        bad_base = copy.deepcopy(v1)
        bad_base["summary"]["latency"]["agent"]["p95_ms"] = bad_value
        base_path = _write(tmp_path / f"bad-base-{label}.json", bad_base)
        capsys.readouterr()
        assert _compare(base_path, regression) == 2
        err = capsys.readouterr().err
        assert "baseline" in err
        assert "summary.latency.agent.p95_ms" in err


def test_strict_compare_invalid_metric_subprocess_returns_2_without_traceback(case_docs, tmp_path):
    v1, _ = case_docs
    base_src = _write(tmp_path / "v1.json", v1)
    bad = copy.deepcopy(v1)
    bad["summary"]["latency"]["agent"]["p95_ms"] = "oops"
    candidate = _write(tmp_path / "bad.json", bad)
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "prooftrail",
            "compare",
            "--baseline",
            str(base_src),
            "--candidate",
            str(candidate),
            "--require-same-dataset",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 2
    assert "candidate" in proc.stderr
    assert "summary.latency.agent.p95_ms" in proc.stderr
    assert "Traceback" not in proc.stderr


def _record_with_tool_fields(case_id: str, fields: dict) -> dict:
    return {
        "case": {"case_id": case_id, "scenario": "normal", "suite": "s"},
        "hard_pass": True,
        "soft_warning_count": 0,
        "trial_hard_passes": [True],
        "trace": {
            "trace_id": case_id,
            "final_output": "ok",
            "events": [
                {
                    "module": "Tool",
                    "action": "get_order",
                    "status": "ok",
                    "duration_ms": 1,
                    "fields": fields,
                    "tokens": {},
                }
            ],
        },
        "checks": [],
        "metadata": {},
        "wall_ms": 1.0,
    }


def _doc(record: dict) -> dict:
    return {
        "run": {"run_id": "r"},
        "summary": summarize_records([record]),
        "results": [record],
    }


def test_tool_args_field_is_seen_by_compare_and_report_without_raw_values():
    baseline = _record_with_tool_fields(
        "c1",
        {"span_type": "tool", "tool_name": "get_order", "tool_args": {"order_id": "RAW-SECRET-1"}},
    )
    candidate = _record_with_tool_fields(
        "c1",
        {"span_type": "tool", "tool_name": "get_order", "tool_args": {"order_id": "RAW-SECRET-2"}},
    )
    direct = first_divergence(baseline, candidate)
    assert direct["category"] == "tool_args"
    assert direct["changed_paths"] == ["order_id"]
    comparison = compare_documents(_doc(baseline), _doc(candidate))
    assert comparison["verdict"] == "unchanged"
    diffs = comparison["case_diffs"]
    assert len(diffs) == 1
    assert diffs[0]["first_divergence"]["category"] == "tool_args"
    assert diffs[0]["first_divergence"]["changed_paths"] == ["order_id"]
    text = render_compare(comparison)
    assert "首个可见差异" in text
    assert "order_id" in text
    assert "RAW-SECRET-1" not in text
    assert "RAW-SECRET-2" not in text


def test_uuid_like_business_id_change_is_detected_in_direct_and_compare():
    first_uuid = "00000000-0000-0000-0000-000000000001"
    second_uuid = "00000000-0000-0000-0000-000000000002"
    baseline = _record_with_tool_fields(
        "c1",
        {"span_type": "tool", "tool_name": "get_order", "tool_input": {"order_id": first_uuid}},
    )
    candidate = _record_with_tool_fields(
        "c1",
        {"span_type": "tool", "tool_name": "get_order", "tool_input": {"order_id": second_uuid}},
    )
    direct = first_divergence(baseline, candidate)
    assert direct["category"] == "tool_args"
    assert direct["changed_paths"] == ["order_id"]
    comparison = compare_documents(_doc(baseline), _doc(candidate))
    assert comparison["verdict"] == "unchanged"
    assert comparison["case_diffs"][0]["first_divergence"]["category"] == "tool_args"
    assert first_uuid not in json.dumps(comparison["case_diffs"][0]["first_divergence"])
    assert second_uuid not in json.dumps(comparison["case_diffs"][0]["first_divergence"])
    report = render_compare(comparison)
    assert "order_id" in report
    assert first_uuid not in report
    assert second_uuid not in report


def test_trace_noise_is_ignored_by_direct_and_compare_paths():
    baseline = _record_with_tool_fields(
        "c1",
        {
            "span_type": "tool",
            "tool_name": "get_order",
            "tool_input": {"order_id": "A1", "span_id": "span-a", "request_id": "req-1"},
        },
    )
    candidate = _record_with_tool_fields(
        "c1",
        {
            "span_type": "tool",
            "tool_name": "get_order",
            "tool_input": {"order_id": "A1", "span_id": "span-b", "request_id": "req-2"},
        },
    )
    assert first_divergence(baseline, candidate)["category"] == "no_visible_divergence"
    comparison = compare_documents(_doc(baseline), _doc(candidate))
    assert comparison["case_diffs"] == []
    assert comparison["verdict"] == "unchanged"

    # Duration changes are noise for the trace diagnostic; the aggregate
    # latency metric may still move the existing performance verdict.
    slow = _record_with_tool_fields(
        "c1",
        {
            "span_type": "tool",
            "tool_name": "get_order",
            "tool_input": {"order_id": "A1"},
        },
    )
    faster = _record_with_tool_fields(
        "c1",
        {
            "span_type": "tool",
            "tool_name": "get_order",
            "tool_input": {"order_id": "A1"},
        },
    )
    slow["trace"]["events"][0]["duration_ms"] = 900.0
    faster["trace"]["events"][0]["duration_ms"] = 1.0
    latency_comparison = compare_documents(_doc(slow), _doc(faster))
    assert latency_comparison["case_diffs"] == []

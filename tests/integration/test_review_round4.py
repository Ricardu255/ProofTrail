"""Third-review regression tests: compare redaction, built-in evidence, comparability and legacy queue."""

from __future__ import annotations

import copy
import json
import os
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
    load_openai_traces,
)
from prooftrail.adapters.mock import make_replay_adapter
from prooftrail.adapters.simple import simple_adapter
from prooftrail.html_report import render_html
from prooftrail.metrics import compare_documents
from prooftrail.policy import evaluate_policy
from prooftrail.report import (
    build_review_queue,
    render_compare,
    render_markdown,
    write_run_artifacts,
)

MARKER = "SYNTHETIC_R3_VALUE"
ROOT = Path(__file__).resolve().parents[2]


def _gate(doc, **policy):
    return evaluate_policy(doc, policy)["status"]


def _run(tmp_path: Path, key: str, adapter, *, metadata=None, pricing=None, **kwargs):
    db = tmp_path / f"{key}.db"
    with ResultStore(db) as store:
        EvaluationEngine(
            adapter,
            store,
            workers=1,
            pricing=pricing if pricing is not None else {"input_per_1m": 1, "output_per_1m": 2},
            **kwargs,
        ).run_suite(
            [EvalCase(case_id="example", input="go", metadata=metadata or {})],
            suite="probe",
            run_id=key,
        )
    with ResultStore(db) as reopened:
        return reopened.load_document(key)


def _norm(trace):
    return ProjectAdapter(
        name="probe", call_agent=lambda case, ctx: ctx.trial, read_trace=lambda i, c: trace
    )


@pytest.mark.parametrize(
    "value",
    [
        {"token": MARKER},
        {"token": {"name": "dummy", "value": MARKER}},
        json.dumps({"token": {"value": MARKER}}, indent=2),
        {"credential": ["dummy", MARKER]},
        'password="hello, ' + MARKER + '"',
        'password="hello \\" world, ' + MARKER + '"',
    ],
)
def test_compare_and_cli_redact_all_structured_output_channels(tmp_path, value):
    baseline = _run(
        tmp_path, "base", _norm(NormalizedTrace(trace_id="1", final_output="ok"))
    )
    candidate = _run(
        tmp_path, "cand", _norm(NormalizedTrace(trace_id="2", final_output=value))
    )
    comparison = compare_documents(baseline, candidate)
    diff = comparison["case_diffs"][0]
    assert diff["output_changed"] is True
    assert diff["first_divergence"]["category"] == "final_output"
    assert MARKER not in diff["candidate_output"]
    assert MARKER not in json.dumps(diff["output_diff"], ensure_ascii=False)
    assert MARKER not in json.dumps(comparison, ensure_ascii=False)
    assert MARKER not in render_compare(comparison)
    artifacts = write_run_artifacts(candidate, tmp_path / "artifacts")
    base_artifacts = write_run_artifacts(baseline, tmp_path / "base-artifacts")
    for name in ("report", "html", "review_queue"):
        assert MARKER not in Path(artifacts[name]).read_text(encoding="utf-8")

    # CLI compare writes safe terminal output and Markdown file.
    cli_out = tmp_path / "compare.md"
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "prooftrail",
            "compare",
            "--baseline",
            str(base_artifacts["results"]),
            "--candidate",
            str(artifacts["results"]),
            "--output",
            str(cli_out),
        ],
        cwd=ROOT,
        env={**os.environ, "PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0
    assert MARKER not in proc.stdout
    assert MARKER not in cli_out.read_text(encoding="utf-8")


def test_compare_redacted_output_change_keeps_safe_difference(tmp_path):
    first = _run(tmp_path, "first", _norm(NormalizedTrace(trace_id="1", final_output="ok")))
    second = copy.deepcopy(first)
    first["results"][0]["trace"]["final_output"] = {"token": "FAKE_BEFORE"}
    second["results"][0]["trace"]["final_output"] = {"token": "FAKE_AFTER"}
    comparison = compare_documents(first, second)
    assert len(comparison["case_diffs"]) == 1
    diff = comparison["case_diffs"][0]
    assert diff["output_changed"] is True
    assert comparison["verdict"] == "unchanged"
    assert diff["output_diff"]
    assert "FAKE_" not in json.dumps(comparison, ensure_ascii=False)
    assert "FAKE_" not in render_compare(comparison)


@pytest.mark.parametrize(
    ("step", "should_pass"),
    [
        ({}, False),
        ({"duration_ms": 0}, True),
        ({"duration_ms": ""}, False),
        ({"duration_ms": None}, False),
        ({"duration_ms": False}, False),
        ({"duration_ms": 0, "duration_known": False}, False),
    ],
)
def test_simple_adapter_duration_requires_valid_reported_number(tmp_path, step, should_pass):
    usage = {"input_tokens": 1, "output_tokens": 2}
    doc = _run(
        tmp_path,
        "simple",
        simple_adapter("simple", lambda _: dict(output="ok", tokens=usage, **step)),
    )
    observed = _gate(doc, max_p95_latency_ms=0)
    assert (observed == "passed") == should_pass
    if not should_pass:
        assert doc["summary"]["latency"]["agent"]["samples"] == 0
    else:
        assert doc["summary"]["latency"]["agent"]["samples"] == 1


def test_simple_adapter_string_step_is_missing_duration(tmp_path):
    doc = _run(
        tmp_path,
        "simple-string",
        simple_adapter("simple", lambda _: dict(output="ok", steps=["no timing"])),
    )
    assert _gate(doc, max_p95_latency_ms=0) == "failed"
    assert doc["summary"]["latency"]["agent"]["samples"] == 0


@pytest.mark.parametrize(
    ("step", "should_pass"),
    [
        ({}, False),
        ({"duration_ms": 0}, True),
        ({"duration_ms": 0, "duration_known": False}, False),
    ],
)
def test_replay_adapter_preserves_missing_duration_evidence(tmp_path, step, should_pass):
    usage = {"input_tokens": 1, "output_tokens": 2}
    doc = _run(
        tmp_path,
        "replay",
        make_replay_adapter(),
        metadata={"trace": [dict(type="llm", tokens=usage, **step)], "final_answer": "ok"},
    )
    assert (_gate(doc, max_p95_latency_ms=0) == "passed") == should_pass
    if not should_pass:
        assert doc["summary"]["latency"]["agent"]["samples"] == 0


@pytest.mark.parametrize(
    ("timing", "usage", "expected_latency", "expected_cost"),
    [
        ({}, {}, "failed", "failed"),
        (
            {"duration_ms": 0},
            {"usage": {"input_tokens": 0, "output_tokens": 0}},
            "passed",
            "passed",
        ),
        ({"duration_ms": 12}, {}, "passed", "failed"),
        ({}, {"usage": {"input_tokens": 1, "output_tokens": 2}}, "failed", "passed"),
        (
            {"started_at": 100, "ended_at": 99},
            {"usage": {"input_tokens": 1, "output_tokens": 2}},
            "failed",
            "passed",
        ),
        (
            {"started_at": 100, "ended_at": 100.01},
            {"usage": {"input_tokens": 1, "output_tokens": 2}},
            "passed",
            "passed",
        ),
    ],
)
def test_openai_trace_spans_distinguish_missing_and_measured_evidence(
    tmp_path, timing, usage, expected_latency, expected_cost
):
    src = tmp_path / "spans.jsonl"
    item = {
        "trace_id": "example",
        "span_data": {"type": "generation", "output": "hello", **usage},
        **timing,
    }
    src.write_text(json.dumps(item) + "\n", encoding="utf-8")
    doc = _run(tmp_path, "span", _norm(load_openai_traces(src)["example"]))
    assert _gate(doc, max_p95_latency_ms=20) == expected_latency
    assert _gate(doc, max_avg_cost=1) == expected_cost


def test_openai_mixed_billable_spans_require_complete_usage_but_not_tool_tokens(tmp_path):
    src = tmp_path / "spans.jsonl"
    spans = [
        {
            "trace_id": "mixed",
            "span_data": {"type": "generation", "output": "hello"},
            "usage": {"input_tokens": 1, "output_tokens": 2},
            "duration_ms": 5,
        },
        {
            "trace_id": "mixed",
            "span_data": {"type": "generation", "output": "more"},
            "duration_ms": 5,
        },
        {
            "trace_id": "mixed",
            "span_data": {"type": "function", "name": "lookup", "output": "result"},
            "duration_ms": 2,
        },
    ]
    src.write_text("\n".join(json.dumps(item) for item in spans) + "\n", encoding="utf-8")
    doc = _run(tmp_path, "mixed", _norm(load_openai_traces(src)["mixed"]))
    assert doc["summary"]["tokens"]["usage_known"] is False
    assert _gate(doc, max_avg_cost=1) == "failed"
    assert _gate(doc, max_p95_latency_ms=20) == "passed"

    complete = [
        spans[0],
        {**spans[1], "usage": {"input_tokens": 3, "output_tokens": 4}},
        spans[2],
    ]
    src2 = tmp_path / "spans2.jsonl"
    src2.write_text("\n".join(json.dumps(item) for item in complete) + "\n", encoding="utf-8")
    doc2 = _run(tmp_path, "complete", _norm(load_openai_traces(src2)["mixed"]))
    assert doc2["summary"]["tokens"]["usage_known"] is True
    assert _gate(doc2, max_avg_cost=1) == "passed"


def _timed(tmp_path, name, **values):
    usage = {"input_tokens": 1, "output_tokens": 2}
    return _run(
        tmp_path,
        name,
        simple_adapter("a", lambda _: dict(output="ok", tokens=usage, **values)),
    )


def test_compare_skips_incomparable_latency_and_explains(tmp_path):
    known = _timed(tmp_path, "ref", duration_ms=50)
    missing = _timed(tmp_path, "unknown")
    zero = _timed(tmp_path, "zero", duration_ms=0)
    normal = _timed(tmp_path, "normal", duration_ms=10)

    lost = compare_documents(known, missing)
    assert lost["verdict"] != "improved"
    assert lost["metric_deltas"]["p95_latency_ms"] is None
    assert lost["metric_availability"]["p95_latency_ms"]["comparable"] is False
    assert "candidate" in lost["metric_availability"]["p95_latency_ms"]["reason"]
    assert "不可比指标" in render_compare(lost)

    restored = compare_documents(missing, known)
    assert restored["verdict"] != "regressed"
    assert restored["metric_deltas"]["p95_latency_ms"] is None

    assert compare_documents(known, normal)["verdict"] == "improved"
    assert compare_documents(known, zero)["verdict"] == "improved"


def test_compare_skips_cost_when_price_evidence_is_missing_or_partial(tmp_path):
    with ResultStore(tmp_path / "known.db") as store:
        # Re-run with full pricing so the baseline cost estimate is comparable.
        EvaluationEngine(
            simple_adapter(
                "a",
                lambda _: dict(
                    output="ok",
                    tokens={"input_tokens": 1, "output_tokens": 2},
                    duration_ms=50,
                ),
            ),
            store,
            workers=1,
            pricing={"input_per_1m": 1, "output_per_1m": 2},
        ).run_suite([EvalCase(case_id="example")], suite="probe", run_id="priced")
        priced = store.load_document("priced")
    assert priced["summary"]["cost"]["pricing_configured"] is True

    def price_doc(key, price):
        with ResultStore(tmp_path / f"{key}.db") as store:
            EvaluationEngine(
                simple_adapter(
                    "a",
                    lambda _: dict(
                        output="ok",
                        tokens={"input_tokens": 1, "output_tokens": 2},
                        duration_ms=50,
                    ),
                ),
                store,
                workers=1,
                pricing=price,
            ).run_suite([EvalCase(case_id="example")], suite="probe", run_id=key)
            return store.load_document(key)

    for key, price in [
        ("missing-price", {}),
        ("partial-price", {"input_per_1m": 1}),
    ]:
        candidate = price_doc(key, price)
        comparison = compare_documents(priced, candidate)
        assert comparison["verdict"] != "improved"
        assert comparison["metric_deltas"]["avg_cost"] is None
        assert comparison["metric_availability"]["avg_cost"]["comparable"] is False

    free = price_doc("real-free", {"input_per_1m": 0, "output_per_1m": 0})
    comparison = compare_documents(priced, free)
    assert comparison["verdict"] == "improved"
    assert comparison["metric_deltas"]["avg_cost"] is not None


def test_compare_keeps_real_quality_regression_when_latency_missing(tmp_path):
    baseline = _timed(tmp_path, "missing", duration_ms=None)
    failing = copy.deepcopy(baseline)
    failing["results"][0]["hard_pass"] = False
    failing["results"][0]["trace"]["final_output"] = "different"
    failing["summary"]["hard_passes"] = 0
    failing["summary"]["task_success_rate"] = 0.0
    comparison = compare_documents(baseline, failing)
    assert comparison["verdict"] == "regressed"


def test_legacy_database_review_queue_projects_execution_error(tmp_path):
    record = {
        "run_id": "old-error",
        "suite": "probe",
        "source": "online",
        "case": {"case_id": "x", "scenario": "default", "suite": "probe"},
        "input": None,
        "expected": {},
        "metadata": {},
        "trace": None,
        "traces_count": 0,
        "trial_metrics": [],
        "checks": [
            {
                "layer": "structure",
                "level": "hard",
                "name": "execution_error",
                "passed": False,
                "actual": "SYNTHETIC_LEGACY_DETAIL",
                "expected": "successful execution and readable trace",
                "message": "framework or adapter execution failed (read_trace)",
                "dimension": "observability",
                "score": None,
            }
        ],
        "hard_pass": False,
        "soft_warning_count": 0,
        "trial_hard_passes": [False],
        "trial_failures": [
            {
                "trial": 1,
                "stage": "execution",
                "check": "execution_error",
                "level": "hard",
                "message": "read_trace failed (RuntimeError): retry budget exhausted",
            }
        ],
        "wall_ms": 1.0,
        "llm_review": {},
        "error": "SYNTHETIC_LEGACY_DETAIL",
    }
    db = tmp_path / "legacy.db"
    with ResultStore(db) as store:
        store.start_run("old-error", "old", "probe", "online", {"case_count": 1})
        store.save_cases("old-error", [record])
        store.finish_run("old-error", "failed")
        document = store.load_document("old-error")
    queue = build_review_queue(document)
    assert len(queue) == 1
    failed = queue[0]["failed_checks"][0]
    assert failed["name"] == "execution_error"
    assert "SYNTHETIC_LEGACY_DETAIL" not in json.dumps(failed, ensure_ascii=False)
    assert "SYNTHETIC_LEGACY_DETAIL" not in json.dumps(queue, ensure_ascii=False)
    assert queue[0]["trial_failures"][0]["trial"] == 1
    assert queue[0]["trial_failures"][0]["stage"] == "execution"
    assert queue[0]["trial_failures"][0]["check"] == "execution_error"
    artifacts = write_run_artifacts(document, tmp_path / "old-out")
    for name in ("report", "html", "review_queue"):
        assert "SYNTHETIC_LEGACY_DETAIL" not in Path(artifacts[name]).read_text(
            encoding="utf-8"
        )
    # Raw source-of-truth JSON keeps the original detail; the DB is not rewritten.
    assert "SYNTHETIC_LEGACY_DETAIL" in Path(artifacts["results"]).read_text(
        encoding="utf-8"
    )
    assert "SYNTHETIC_LEGACY_DETAIL" not in render_markdown(document)
    assert "SYNTHETIC_LEGACY_DETAIL" not in render_html(document)

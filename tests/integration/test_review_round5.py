"""Fourth-review regression tests: fenced redaction, invalid usage and OpenAI duration flag."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from prooftrail import (
    EvalCase,
    EvaluationEngine,
    ProjectAdapter,
    ResultStore,
    load_openai_traces,
)
from prooftrail.adapters.mock import make_replay_adapter
from prooftrail.adapters.simple import simple_adapter
from prooftrail.cli import main
from prooftrail.metrics import compare_documents
from prooftrail.policy import evaluate_policy
from prooftrail.redact import sanitize_text
from prooftrail.report import render_compare, write_run_artifacts

MARKER = "FICTIONAL_R4_MARKER"


def _gate(doc, **policy):
    return evaluate_policy(doc, policy)["status"]


def _run(tmp_path: Path, key: str, adapter, *, metadata=None, pricing=None, output="ok"):
    db = tmp_path / f"{key}.db"
    with ResultStore(db) as store:
        EvaluationEngine(
            adapter,
            store,
            workers=1,
            pricing=pricing if pricing is not None else {"input_per_1m": 5, "output_per_1m": 10},
        ).run_suite(
            [EvalCase(case_id="x", input="x", metadata=metadata or {})],
            suite="round4",
            run_id=key,
        )
    with ResultStore(db) as reopened:
        return reopened.load_document(key)


def _simple_output(value):
    return simple_adapter("offline", lambda _: {"output": value, "duration_ms": 15})


def test_json_with_code_fence_in_an_unrelated_field_still_redacts_nested_token():
    snippet = "```text\nhello\n```"
    output = {"example": snippet, "token": {"name": "sample", "value": MARKER}}
    cleaned = sanitize_text(json.dumps(output, indent=2))
    assert MARKER not in cleaned
    assert json.loads(cleaned)["example"] == snippet


def test_fenced_markdown_json_redaction_and_controls(tmp_path):
    obj = {"token": {"name": "sample", "value": MARKER}}
    fenced = "```json\n" + json.dumps(obj, indent=2) + "\n```"
    document = _run(tmp_path, "fenced", _simple_output(fenced))
    baseline = _run(tmp_path, "base", _simple_output("ok"))
    comparison = compare_documents(baseline, document)
    assert comparison["case_diffs"][0]["output_changed"] is True
    assert MARKER not in json.dumps(comparison, ensure_ascii=False)
    assert MARKER not in render_compare(comparison)
    artifacts = write_run_artifacts(document, tmp_path / "out")
    for name in ("report", "html", "review_queue"):
        assert MARKER not in Path(artifacts[name]).read_text(encoding="utf-8")

    # Fence surrounded by text and multiple fences.
    mixed = (
        "before text\n```json\n"
        + json.dumps(obj, indent=2)
        + "\n```\nbetween\n```json\n"
        + json.dumps({"item": {"credential": ["a", MARKER]}}, indent=2)
        + "\n```\nafter text"
    )
    cleaned = sanitize_text(mixed)
    assert MARKER not in cleaned
    assert "before text" in cleaned and "after text" in cleaned and "between" in cleaned
    assert cleaned.count("```") == 4

    # Nested arrays inside a fence.
    nested = "```json\n" + json.dumps({"items": [{"token": [MARKER]}]}) + "\n```"
    assert MARKER not in sanitize_text(nested)

    # Bare JSON still works; non-sensitive JSON and plain code stay unchanged.
    assert MARKER not in sanitize_text(json.dumps(obj, indent=2))
    plain_json = "```json\n" + json.dumps({"answer": "ok"}, indent=2) + "\n```"
    assert sanitize_text(plain_json) == plain_json
    code = "```python\nprint('hello')\n```"
    assert sanitize_text(code) == code

    # Malformed JSON in a fence must not break report rendering.
    malformed = 'text before\n```json\n{"token": {"value": "unterminated"\n```\ntext after'
    rendered = sanitize_text(malformed)
    assert "text before" in rendered and "text after" in rendered


@pytest.mark.parametrize(
    ("mode", "tokens", "expected_gate"),
    [
        ("simple", {"input_tokens": 0, "output_tokens": 0}, "passed"),
        ("simple", {"input_tokens": 100, "output_tokens": 200}, "failed"),
        ("simple", {"input_tokens": None, "output_tokens": None}, "failed"),
        ("simple", {"input_tokens": False, "output_tokens": False}, "failed"),
        ("simple", {"input_tokens": "", "output_tokens": ""}, "failed"),
        ("simple", {"input_tokens": 0.5, "output_tokens": 0.3}, "failed"),
        ("simple", {}, "failed"),
        ("mock", {"input_tokens": None, "output_tokens": None}, "failed"),
        ("mock", {"input_tokens": False, "output_tokens": False}, "failed"),
        ("mock", {"input_tokens": 0.5, "output_tokens": 0.3}, "failed"),
        ("mock", {"input_tokens": "", "output_tokens": ""}, "failed"),
        ("openai", {"input_tokens": 0.5, "output_tokens": 0.3}, "failed"),
        ("openai", {"input_tokens": 0, "output_tokens": 0}, "passed"),
        ("openai", {"input_tokens": None, "output_tokens": None}, "failed"),
    ],
)
def test_invalid_or_missing_usage_is_not_counted_as_zero(tmp_path, mode, tokens, expected_gate):
    if mode == "simple":
        adapter = simple_adapter(
            "offline", lambda _: {"output": "ok", "duration_ms": 15, "tokens": tokens}
        )
        metadata = None
    elif mode == "mock":
        adapter = make_replay_adapter()
        metadata = {"trace": [dict(type="llm", duration_ms=15, tokens=tokens)], "final_answer": "ok"}
    else:
        src = tmp_path / "span.jsonl"
        src.write_text(
            json.dumps(
                {
                    "trace_id": "x",
                    "duration_ms": 15,
                    "span_data": {"type": "generation", "output": "ok", "usage": tokens},
                }
            )
            + "\n",
            encoding="utf-8",
        )
        trace = load_openai_traces(src)["x"]
        adapter = ProjectAdapter(
            name="offline", call_agent=lambda c, ctx: 0, read_trace=lambda i, c: trace
        )
        metadata = None
    doc = _run(tmp_path, f"{mode}-{expected_gate}", adapter, metadata=metadata)
    assert _gate(doc, max_avg_cost=0) == expected_gate
    valid_zero = (
        tokens.get("input_tokens") == 0
        and tokens.get("output_tokens") == 0
        and all(type(value) is int for value in tokens.values())
    )
    if valid_zero:
        assert doc["summary"]["tokens"]["usage_known"] is True
    elif tokens in ({}, {"input_tokens": 100, "output_tokens": 200}):
        # paid valid usage is known but exceeds the zero cap; absent usage is unknown
        assert doc["summary"]["tokens"]["usage_known"] is (tokens != {})
    else:
        assert doc["summary"]["tokens"]["usage_known"] is False
    # Latency evidence stays independent from invalid usage.
    assert _gate(doc, max_p95_latency_ms=20) == "passed"


def test_invalid_usage_causes_incomparable_cost_and_token_deltas(tmp_path):
    base = _run(
        tmp_path,
        "base",
        simple_adapter(
            "offline",
            lambda _: {
                "output": "ok",
                "duration_ms": 15,
                "tokens": {"input_tokens": 100, "output_tokens": 200},
            },
        ),
    )
    invalid = _run(
        tmp_path,
        "invalid",
        simple_adapter(
            "offline",
            lambda _: {
                "output": "ok",
                "duration_ms": 15,
                "tokens": {"input_tokens": None, "output_tokens": None},
            },
        ),
    )
    comparison = compare_documents(base, invalid)
    assert comparison["metric_deltas"]["avg_cost"] is None
    assert comparison["metric_deltas"]["avg_tokens"] is None
    assert comparison["verdict"] != "improved"


def test_null_usage_gate_and_strict_gate_cli(tmp_path):
    base = _run(
        tmp_path,
        "base",
        simple_adapter(
            "offline",
            lambda _: {
                "output": "ok",
                "duration_ms": 15,
                "tokens": {"input_tokens": 100, "output_tokens": 200},
            },
        ),
    )
    null_doc = _run(
        tmp_path,
        "null",
        simple_adapter(
            "offline",
            lambda _: {
                "output": "ok",
                "duration_ms": 15,
                "tokens": {"input_tokens": None, "output_tokens": None},
            },
        ),
    )
    base_result = write_run_artifacts(base, tmp_path / "base-out")["results"]
    null_result = write_run_artifacts(null_doc, tmp_path / "null-out")["results"]
    policy = tmp_path / "policy.json"
    policy.write_text(json.dumps({"max_avg_cost": 0}), encoding="utf-8")
    assert main(["gate", "--results", str(null_result), "--policy", str(policy)]) == 1
    assert (
        main(
            [
                "gate",
                "--results",
                str(null_result),
                "--baseline",
                str(base_result),
                "--require-same-dataset",
                "--policy",
                str(policy),
            ]
        )
        == 1
    )


@pytest.mark.parametrize(
    ("duration_known", "expected_gate", "expected_samples"),
    [(False, "failed", 0), (True, "passed", 1)],
)
def test_openai_span_respects_explicit_duration_known_false(
    tmp_path, duration_known, expected_gate, expected_samples
):
    def make(key: str, known_value: bool):
        src = tmp_path / f"{key}.jsonl"
        src.write_text(
            json.dumps(
                {
                    "trace_id": "x",
                    "duration_ms": 0,
                    "duration_known": known_value,
                    "span_data": {
                        "type": "generation",
                        "output": "ok",
                        "usage": {"input_tokens": 1, "output_tokens": 2},
                    },
                }
            )
            + "\n",
            encoding="utf-8",
        )
        trace = load_openai_traces(src)["x"]
        adapter = ProjectAdapter(
            name="offline", call_agent=lambda c, ctx: 0, read_trace=lambda i, c: trace
        )
        return _run(tmp_path, key, adapter)

    doc = make("flag", duration_known)
    assert _gate(doc, max_p95_latency_ms=0) == expected_gate
    assert doc["summary"]["latency"]["agent"]["samples"] == expected_samples
    baseline = make("base", True)
    comparison = compare_documents(baseline, doc)
    if not duration_known:
        assert comparison["verdict"] != "improved"
        assert comparison["metric_deltas"]["p95_latency_ms"] is None

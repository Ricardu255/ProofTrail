"""Run the BFCL simple_python subset against real Claude API with two prompt versions.

Usage (requires ANTHROPIC_API_KEY or `ant auth login`):
    python scripts/run_bfcl_benchmark.py --limit 100 --workers 4 --output-dir benchmarks/bfcl/results
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from prooftrail import EvaluationEngine, ResultStore, load_cases  # noqa: E402
from prooftrail.adapters.anthropic_sdk import build_anthropic_adapter  # noqa: E402
from prooftrail.bfcl import bfcl_check  # noqa: E402
from prooftrail.metrics import compare_documents  # noqa: E402
from prooftrail.report import render_compare  # noqa: E402

DEFAULT_MODEL = "claude-opus-5-6"
DEFAULT_CASES = ROOT / "benchmarks" / "bfcl" / "cases_100.jsonl"
DEFAULT_OUTPUT_DIR = ROOT / "benchmarks" / "bfcl" / "results"
PRICING = {"input_per_1m": 4.0, "output_per_1m": 20.0, "currency": "USD"}

PROMPT_VARIANTS: dict[str, str] = {
    "baseline": (
        "You are a helpful assistant. Use the provided tools when needed to answer the "
        "user's request."
    ),
    "strict": (
        "You are a careful function-calling agent. Choose the single best matching tool "
        "and call it. Extract every required argument exactly as stated by the user. "
        "Include optional arguments only when the tool description defines a default or "
        "the user clearly implies a value. Never invent arguments or call unrelated tools. "
        "Always call the appropriate tool instead of answering from memory."
    ),
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run BFCL benchmark with Claude API")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--variants", default="baseline,strict")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--effort", default="low")
    parser.add_argument("--max-tokens", type=int, default=16000)
    args = parser.parse_args(argv)

    cases = load_cases(args.cases, "bfcl")
    if args.limit is not None:
        cases = cases[: args.limit]
    variants = [item.strip() for item in args.variants.split(",") if item.strip()]
    unknown = [item for item in variants if item not in PROMPT_VARIANTS]
    if unknown:
        raise SystemExit(f"unknown variants: {unknown}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    documents: dict[str, dict[str, Any]] = {}
    stamp = time.strftime("%Y%m%d-%H%M%S")
    with tempfile.TemporaryDirectory() as tmp:
        with ResultStore(Path(tmp) / "bfcl.db") as store:
            for variant in variants:
                adapter = build_anthropic_adapter(
                    model=args.model,
                    tools_provider=lambda case: case.metadata["anthropic_tools"],
                    system_prompt=PROMPT_VARIANTS[variant],
                    max_tokens=args.max_tokens,
                    max_steps=1,
                    effort=args.effort,
                    fallbacks=True,
                    extra_checks=bfcl_check,
                    name=f"claude-bfcl-{variant}",
                    max_concurrency=args.workers,
                )
                engine = EvaluationEngine(
                    adapter,
                    store,
                    workers=args.workers,
                    retries=1,
                    timeout_seconds=args.timeout,
                    pricing=PRICING,
                )
                started = time.perf_counter()
                document = engine.run_suite(
                    cases,
                    suite=f"bfcl-{variant}",
                    source="online",
                    run_id=f"bfcl-{variant}-{stamp}",
                )
                elapsed = time.perf_counter() - started
                documents[variant] = document
                write_variant_outputs(
                    args.output_dir,
                    variant,
                    document,
                    model=args.model,
                    effort=args.effort,
                    prompt=PROMPT_VARIANTS[variant],
                    elapsed_seconds=round(elapsed, 2),
                )
                print(
                    f"[{variant}] status={document['status']} "
                    f"task_success={document['summary']['task_success_rate']:.1%} "
                    f"tokens={document['summary']['tokens']['total']} "
                    f"cost=${document['summary']['cost']['total']:.4f} "
                    f"elapsed={elapsed:.1f}s"
                )

    if len(variants) >= 2:
        base_variant, cand_variant = variants[0], variants[1]
        comparison = compare_documents(documents[base_variant], documents[cand_variant])
        (args.output_dir / "comparison.json").write_text(
            json.dumps(comparison, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        (args.output_dir / "comparison.md").write_text(
            render_compare(comparison), encoding="utf-8"
        )
        print(f"[compare] verdict={comparison['verdict']} -> {args.output_dir / 'comparison.md'}")
    return 0


def _compact_calls(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    trace = record.get("trace") or {}
    calls: list[dict[str, Any]] = []
    for event in trace.get("events", []) or []:
        fields = event.get("fields") or {}
        span_type = fields.get("span_type") or fields.get("kind")
        if not (
            span_type == "tool"
            or event.get("module") in {"Tool", "OpenAITool"}
            or fields.get("tool_name")
        ):
            continue
        calls.append(
            {
                "name": fields.get("tool_name") or event.get("action"),
                "input": fields.get("tool_input", fields.get("input", "")),
                "status": event.get("status", "ok"),
            }
        )
    return calls


def write_variant_outputs(
    output_dir: Path,
    variant: str,
    document: Mapping[str, Any],
    *,
    model: str,
    effort: str,
    prompt: str,
    elapsed_seconds: float,
) -> None:
    variant_dir = output_dir / variant
    variant_dir.mkdir(parents=True, exist_ok=True)
    run = document.get("run") or {}
    summary = document.get("summary") or {}
    (variant_dir / "summary.json").write_text(
        json.dumps(
            {
                "variant": variant,
                "model": model,
                "effort": effort,
                "system_prompt": prompt,
                "run": run,
                "summary": summary,
                "elapsed_seconds": elapsed_seconds,
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )
    with (variant_dir / "cases.jsonl").open("w", encoding="utf-8") as handle:
        for record in document.get("results") or []:
            failed = [
                str(check.get("name"))
                for check in record.get("checks", [])
                if not check.get("passed")
            ]
            trace = record.get("trace") or {}
            handle.write(
                json.dumps(
                    {
                        "case_id": record["case"]["case_id"],
                        "hard_pass": bool(record.get("hard_pass")),
                        "failed_checks": failed,
                        "error": record.get("error"),
                        "tool_calls": _compact_calls(record),
                        "final_output": trace.get("final_output"),
                        "wall_ms": record.get("wall_ms"),
                        "trial_metrics": record.get("trial_metrics", []),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )


if __name__ == "__main__":
    raise SystemExit(main())

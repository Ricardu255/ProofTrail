"""Run the BFCL simple_python subset against real Claude API with two prompt versions.

Usage (requires ANTHROPIC_API_KEY or `ant auth login`):
    python scripts/run_bfcl_benchmark.py --limit 100 --workers 4 --output-dir benchmarks/bfcl/results
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from prooftrail import EvaluationEngine, ResultStore, load_cases  # noqa: E402
from prooftrail.adapters.anthropic_sdk import build_anthropic_adapter  # noqa: E402
from prooftrail.bfcl import bfcl_check, validate_bfcl_case  # noqa: E402
from prooftrail.metrics import compare_documents  # noqa: E402
from prooftrail.report import render_compare  # noqa: E402

DEFAULT_CASES = ROOT / "benchmarks" / "bfcl" / "cases_100.jsonl"
DEFAULT_OUTPUT_DIR = ROOT / "benchmarks" / "bfcl" / "results"

PROVIDERS: dict[str, dict[str, Any]] = {
    "opencode-go": {
        "model": "deepseek-v4.1-flash",
        "base_url": "https://opencode.ai/inference/go/anthropic",
        "price": {"input_per_1m": 0.15, "output_per_1m": 0.60, "currency": "USD"},
        "fallbacks": False,
        "token_envs": ("ANTHROPIC_AUTH_TOKEN", "OPENCODE_API_KEY", "ANTHROPIC_API_KEY"),
    },
    "anthropic": {
        "model": "claude-opus-5-6",
        "base_url": None,
        "price": {"input_per_1m": 4.0, "output_per_1m": 20.0, "currency": "USD"},
        "fallbacks": True,
        "token_envs": ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"),
    },
}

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


def _resolve_provider(
    provider: str, model_override: str | None, base_url_override: str | None
) -> tuple[dict[str, Any], str, str | None, str, str]:
    config = PROVIDERS[provider]
    model = model_override or str(config["model"])
    base_url = base_url_override or config["base_url"]
    token = ""
    token_env = ""
    for env_name in config["token_envs"]:
        if os.environ.get(env_name):
            token = os.environ[env_name]
            token_env = env_name
            break
    if not token:
        raise SystemExit(
            "missing API token; set one of: " + ", ".join(config["token_envs"])
        )
    return config, model, base_url, token, token_env


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run BFCL benchmark with Claude-compatible API")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--provider", choices=tuple(PROVIDERS), default="opencode-go")
    parser.add_argument("--model", default=None)
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--variants", default="baseline,strict")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--effort", default="low")
    parser.add_argument("--max-tokens", type=int, default=16000)
    args = parser.parse_args(argv)

    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    variants = [item.strip() for item in args.variants.split(",")]
    if not all(variants) or len(set(variants)) != len(variants):
        parser.error("--variants requires distinct, non-empty prompt variants")
    unknown = [item for item in variants if item not in PROMPT_VARIANTS]
    if unknown:
        parser.error(f"unknown variants: {unknown}")
    try:
        cases = load_cases(args.cases, "bfcl")[: args.limit]
        for case in cases:
            validate_bfcl_case(case)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    config, model, base_url, token, token_env = _resolve_provider(
        args.provider, args.model, args.base_url
    )
    pricing = dict(config["price"])
    headers = (
        {"x-opencode-session": str(uuid.uuid4())}
        if args.provider == "opencode-go"
        else None
    )
    if args.provider == "opencode-go":
        auth_kwargs: dict[str, Any] = {"auth_token": token, "api_key": None}
    elif token_env == "ANTHROPIC_AUTH_TOKEN":
        auth_kwargs = {"auth_token": token, "api_key": None}
    else:
        auth_kwargs = {"api_key": token, "auth_token": None}

    args.output_dir.mkdir(parents=True, exist_ok=True)
    documents: dict[str, dict[str, Any]] = {}
    stamp = time.strftime("%Y%m%d-%H%M%S")
    print(
        f"provider={args.provider} model={model} base_url={base_url or 'default'} "
        f"token_env={token_env}"
    )
    with tempfile.TemporaryDirectory() as tmp:
        with ResultStore(Path(tmp) / "bfcl.db") as store:
            for variant in variants:
                adapter = build_anthropic_adapter(
                    model=model,
                    tools_provider=lambda case: case.metadata["anthropic_tools"],
                    system_prompt=PROMPT_VARIANTS[variant],
                    max_tokens=args.max_tokens,
                    max_steps=1,
                    effort=args.effort,
                    fallbacks=bool(config["fallbacks"]),
                    headers=headers,
                    base_url=base_url,
                    **auth_kwargs,
                    extra_checks=bfcl_check,
                    name=f"{args.provider}-bfcl-{variant}",
                    max_concurrency=args.workers,
                )
                engine = EvaluationEngine(
                    adapter,
                    store,
                    workers=args.workers,
                    retries=1,
                    timeout_seconds=args.timeout,
                    pricing=pricing,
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
                    provider=args.provider,
                    model=model,
                    base_url=base_url,
                    pricing=pricing,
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
    provider: str,
    model: str,
    base_url: str | None,
    pricing: Mapping[str, Any],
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
                "provider": provider,
                "model": model,
                "base_url": base_url,
                "pricing": dict(pricing),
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

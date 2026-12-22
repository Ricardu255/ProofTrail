"""Command-line interface: run / release / compare."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .datasets import load_adapter, load_cases
from .engine import EvaluationEngine
from .llm import OpenAICompatibleClient
from .metrics import compare_documents
from .report import render_compare, write_run_artifacts
from .store import ResultStore


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="prooftrail", description="Agent evaluation harness")
    commands = parser.add_subparsers(dest="command", required=True)

    def add_runtime_args(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--adapter", type=Path, required=True, help="Python file exporting ADAPTER")
        sub.add_argument("--db", type=Path, default=Path(".prooftrail/evaluation.db"))
        sub.add_argument("--output", type=Path, default=Path(".prooftrail/runs"))
        sub.add_argument("--workers", type=int, default=1)
        sub.add_argument("--retries", type=int, default=0)
        sub.add_argument("--timeout", type=float, default=30.0)
        sub.add_argument("--source", choices=("online", "offline"), default="online")
        sub.add_argument("--use-llm", action="store_true", help="enable advisory LLM semantic evaluators")
        sub.add_argument("--semantic-samples", type=int, default=1)
        sub.add_argument("--pricing", type=Path, help="JSON file with input_per_1m/output_per_1m")

    run = commands.add_parser("run", help="run one suite")
    add_runtime_args(run)
    run.add_argument("--cases", type=Path, required=True)
    run.add_argument("--suite", default=None)
    run.add_argument("--run-id", default=None)
    run.add_argument("--resume", action="store_true")
    run.add_argument("--run-identity", default=None)

    release = commands.add_parser(
        "release", help="run regression, then smoke, then optional full; stop on hard failure"
    )
    add_runtime_args(release)
    release.add_argument("--regression", type=Path, required=True)
    release.add_argument("--smoke", type=Path, required=True)
    release.add_argument("--full", type=Path)
    release.add_argument("--release-id", default=None)

    compare = commands.add_parser("compare", help="compare two results.json documents")
    compare.add_argument("--baseline", type=Path, required=True)
    compare.add_argument("--candidate", type=Path, required=True)
    compare.add_argument("--output", type=Path, help="optional markdown output path")
    return parser


def _load_pricing(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _make_engine(args: argparse.Namespace, store: ResultStore) -> EvaluationEngine:
    adapter = load_adapter(args.adapter)
    reviewer = OpenAICompatibleClient.from_env() if args.use_llm else None
    return EvaluationEngine(
        adapter=adapter,
        store=store,
        reviewer=reviewer,
        workers=args.workers,
        retries=args.retries,
        timeout_seconds=args.timeout,
        run_identity=getattr(args, "run_identity", None),
        semantic_samples=args.semantic_samples,
        pricing=_load_pricing(args.pricing),
    )


def _print_run_brief(document: dict[str, Any], artifacts: dict[str, Path]) -> None:
    summary = document["summary"]
    print(
        f"[{document['run']['run_id']}] status={document['status']} "
        f"cases={document['case_count']} hard_failures={document['hard_failures']} "
        f"task_success={summary['task_success_rate']:.1%} "
        f"soft_warnings={document['soft_warnings']}"
    )
    print(f"  results: {artifacts['results']}")
    print(f"  report:  {artifacts['report']}")


def _cmd_run(args: argparse.Namespace) -> int:
    cases = load_cases(args.cases, args.suite)
    suite = args.suite or cases[0].suite
    store = ResultStore(args.db)
    try:
        engine = _make_engine(args, store)
        document = engine.run_suite(
            cases,
            suite=suite,
            source=args.source,
            run_id=args.run_id,
            resume=args.resume,
        )
    finally:
        store.close()
    artifacts = write_run_artifacts(document, args.output / document["run_id"])
    _print_run_brief(document, artifacts)
    return 0 if document["status"] == "passed" else 1


def _cmd_release(args: argparse.Namespace) -> int:
    suites: list[tuple[str, Sequence[Any]]] = [
        ("regression", load_cases(args.regression, "regression")),
        ("smoke", load_cases(args.smoke, "smoke")),
    ]
    if args.full:
        suites.append(("full", load_cases(args.full, "full")))
    store = ResultStore(args.db)
    try:
        engine = _make_engine(args, store)
        result = engine.run_release(suites, source=args.source, release_id=args.release_id)
    finally:
        store.close()
    release_dir = args.output / result["release_id"]
    release_dir.mkdir(parents=True, exist_ok=True)
    for stage in result["stages"]:
        artifacts = write_run_artifacts(stage, release_dir / stage["run_id"])
        _print_run_brief(stage, artifacts)
    (release_dir / "release.json").write_text(
        json.dumps(
            {
                "release_id": result["release_id"],
                "status": result["status"],
                "stages": [stage["run"] for stage in result["stages"]],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"release {result['release_id']} status={result['status']}")
    return 0 if result["status"] == "passed" else 1


def _cmd_compare(args: argparse.Namespace) -> int:
    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    candidate = json.loads(args.candidate.read_text(encoding="utf-8"))
    comparison = compare_documents(baseline, candidate)
    text = render_compare(comparison)
    print(text)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    return 1 if comparison["verdict"] == "regressed" else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "run":
        return _cmd_run(args)
    if args.command == "release":
        return _cmd_release(args)
    if args.command == "compare":
        return _cmd_compare(args)
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())

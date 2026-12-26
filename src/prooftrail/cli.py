"""Command-line interface: run / release / compare / gate / review / export."""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .adapters.simple import load_simple_agent
from .datasets import load_adapter, load_cases, validate_cases
from .engine import EvaluationEngine
from .interop import export_interop_jsonl
from .llm import OpenAICompatibleClient
from .metrics import compare_documents
from .models import EvalCase
from .policy import evaluate_policy, render_policy
from .report import render_compare, write_run_artifacts
from .review import render_review_stats, summarize_reviews
from .store import ResultStore
from .validation import format_issues, validate_comparison_documents
from .webui import create_app


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="prooftrail", description="Agent evaluation harness")
    commands = parser.add_subparsers(dest="command", required=True)

    def add_runtime_args(sub: argparse.ArgumentParser) -> None:
        source = sub.add_mutually_exclusive_group(required=True)
        source.add_argument("--adapter", type=Path, help="Python file exporting ADAPTER")
        source.add_argument(
            "--agent",
            help="path/to/file.py:function for a simplified function adapter",
        )
        sub.add_argument("--db", type=Path, default=Path(".prooftrail/evaluation.db"))
        sub.add_argument("--output", type=Path, default=Path(".prooftrail/runs"))
        sub.add_argument("--workers", type=int, default=1)
        sub.add_argument("--retries", type=int, default=0)
        sub.add_argument("--timeout", type=float, default=30.0)
        sub.add_argument("--source", choices=("online", "offline"), default="online")
        sub.add_argument("--use-llm", action="store_true", help="enable advisory LLM semantic evaluators")
        sub.add_argument("--semantic-samples", type=int, default=1)
        sub.add_argument("--pricing", type=Path, help="JSON file with input_per_1m/output_per_1m")

    run = commands.add_parser("run", help="run one suite (from --cases or inline --task)")
    add_runtime_args(run)
    run.add_argument("--cases", type=Path, help="case file (.jsonl or JSON)")
    run.add_argument(
        "--task",
        action="append",
        default=None,
        help="inline task input; repeatable, no case file needed",
    )
    run.add_argument(
        "--expect",
        action="append",
        default=None,
        help="expected keyword for the matching --task; repeatable",
    )
    run.add_argument("--open", action="store_true", help="open report.html after the run")
    run.add_argument("--suite", default=None)
    run.add_argument("--run-id", default=None)
    run.add_argument("--resume", action="store_true")
    run.add_argument("--run-identity", default=None)
    run.add_argument("--policy", type=Path, help="policy JSON evaluated after the run")

    release = commands.add_parser(
        "release", help="run regression, then smoke, then optional full; stop on hard failure"
    )
    add_runtime_args(release)
    release.add_argument("--regression", type=Path, required=True)
    release.add_argument("--smoke", type=Path, required=True)
    release.add_argument("--full", type=Path)
    release.add_argument("--release-id", default=None)
    release.add_argument("--stage-gates", type=Path, help="JSON policies by stage, with optional baseline paths")

    compare = commands.add_parser("compare", help="compare two results.json documents")
    compare.add_argument("--baseline", type=Path, required=True)
    compare.add_argument("--candidate", type=Path, required=True)
    compare.add_argument("--output", type=Path, help="optional markdown output path")
    compare.add_argument(
        "--require-same-dataset",
        action="store_true",
        help="return exit code 2 unless both runs share the same dataset digest",
    )

    gate = commands.add_parser("gate", help="evaluate a results.json against a policy")
    gate.add_argument("--results", type=Path, required=True)
    gate.add_argument("--policy", type=Path, required=True)
    gate.add_argument("--baseline", type=Path, help="required for policy.regression rules")
    gate.add_argument("--output", type=Path, help="write markdown, or JSON if path ends with .json")
    gate.add_argument(
        "--require-same-dataset",
        action="store_true",
        help="return exit code 2 unless both runs share the same dataset digest",
    )

    review = commands.add_parser("review", help="persist a human review decision")
    review.add_argument("--db", type=Path, default=Path(".prooftrail/evaluation.db"))
    review.add_argument("--run-id", required=True)
    review.add_argument("--case-id", required=True)
    review.add_argument(
        "--decision",
        required=True,
        choices=("confirmed_badcase", "confirmed_good", "needs_followup"),
    )
    review.add_argument("--conclusion", required=True)

    export = commands.add_parser(
        "export", help="export reviewed cases as regression or few-shot candidates"
    )
    export.add_argument("--db", type=Path, default=Path(".prooftrail/evaluation.db"))
    export.add_argument("--run-id", required=True)
    export.add_argument("--kind", required=True, choices=("regression", "few_shot"))
    export.add_argument("--output", type=Path, required=True)

    export_eval = commands.add_parser(
        "export-eval", help="export results.json as Ragas or DeepEval compatible JSONL"
    )
    export_eval.add_argument("--results", type=Path, required=True)
    export_eval.add_argument(
        "--format", dest="interop_format", required=True, choices=("ragas", "deepeval")
    )
    export_eval.add_argument("--output", type=Path, required=True)

    validate = commands.add_parser("validate", help="validate a case file before running")
    validate.add_argument("--cases", type=Path, required=True)
    validate.add_argument("--suite", default=None)

    review_stats = commands.add_parser(
        "review-stats", help="summarize human review agreement for a run"
    )
    review_stats.add_argument("--db", type=Path, default=Path(".prooftrail/evaluation.db"))
    review_stats.add_argument("--run-id", required=True)
    review_stats.add_argument("--output", type=Path, help="optional JSON output path")

    runs = commands.add_parser("runs", help="inspect stored runs")
    runs_sub = runs.add_subparsers(dest="runs_command", required=True)
    runs_list = runs_sub.add_parser("list", help="list runs stored in the database")
    runs_list.add_argument("--db", type=Path, default=Path(".prooftrail/evaluation.db"))
    runs_list.add_argument("--json", action="store_true", dest="as_json")

    report = commands.add_parser("report", help="re-render artifacts for a stored run")
    report.add_argument("--db", type=Path, default=Path(".prooftrail/evaluation.db"))
    report.add_argument("--run-id", required=True)
    report.add_argument("--output", type=Path, default=Path(".prooftrail/runs"))
    report.add_argument("--pricing", type=Path)

    serve = commands.add_parser("serve", help="start local web UI to run evaluations in browser")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8787)
    serve.add_argument("--output", type=Path, default=Path(".prooftrail/ui"))
    serve.add_argument("--db", type=Path, default=Path(".prooftrail/evaluation.db"))
    serve.add_argument("--no-open", action="store_true", help="do not open browser automatically")
    return parser


def _load_pricing(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _make_engine(args: argparse.Namespace, store: ResultStore) -> EvaluationEngine:
    if getattr(args, "agent", None):
        adapter = load_simple_agent(args.agent)
    else:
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


def _cases_from_inline(tasks: Sequence[str], expects: Sequence[str] | None) -> list[EvalCase]:
    if expects and len(expects) != len(tasks):
        raise ValueError("--expect must be given once per --task")
    cases: list[EvalCase] = []
    for index, task in enumerate(tasks, 1):
        expected = {"keyword": expects[index - 1]} if expects else {}
        cases.append(
            EvalCase.from_dict(
                {
                    "id": f"inline-{index:03d}",
                    "scenario": "adhoc",
                    "input": task,
                    "expected": expected,
                },
                suite="adhoc",
            )
        )
    return cases


def _cmd_run(args: argparse.Namespace) -> int:
    if args.resume and not args.run_id:
        print("error: --resume requires --run-id", file=sys.stderr)
        return 2
    if args.resume and not args.run_identity:
        print("error: --resume requires --run-identity", file=sys.stderr)
        return 2
    tasks = list(args.task or [])
    expects = list(args.expect or [])
    if args.expect and not tasks:
        print("error: --expect requires --task", file=sys.stderr)
        return 2
    if args.cases and tasks:
        print("error: use either --cases or --task, not both", file=sys.stderr)
        return 2
    if not args.cases and not tasks:
        print("error: provide --cases FILE or at least one --task TEXT", file=sys.stderr)
        return 2
    if expects and len(expects) != len(tasks):
        print("error: --expect must be given once per --task", file=sys.stderr)
        return 2
    if args.cases:
        cases = load_cases(args.cases, args.suite)
        suite = args.suite or cases[0].suite
    else:
        cases = _cases_from_inline(tasks, expects)
        suite = args.suite or "adhoc"
    store = ResultStore(args.db)
    try:
        try:
            engine = _make_engine(args, store)
        except (ValueError, FileNotFoundError, TypeError) as error:
            print(f"adapter error: {error}", file=sys.stderr)
            return 2
        document = engine.run_suite(
            cases,
            suite=suite,
            source=args.source,
            run_id=args.run_id,
            resume=args.resume,
        )
    finally:
        store.close()
    policy_result: dict[str, Any] | None = None
    if args.policy:
        policy = json.loads(args.policy.read_text(encoding="utf-8"))
        policy_result = evaluate_policy(document, policy)
        document["policy_gate"] = policy_result
    artifacts = write_run_artifacts(document, args.output / document["run_id"])
    _print_run_brief(document, artifacts)
    if args.open:
        webbrowser.open(Path(artifacts["html"]).resolve().as_uri())
    if policy_result is not None:
        print(f"  policy: {policy_result['status']} ({policy_result['passed']}/{policy_result['total']})")
    passed = document["status"] == "passed" and (
        policy_result is None or policy_result["status"] == "passed"
    )
    return 0 if passed else 1


def _read_stage_gates(path: Path) -> dict[str, Any]:
    def unique_values(items: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate gate key: {key}")
            result[key] = value
        return result

    gates = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_values)
    if not isinstance(gates, dict) or not gates:
        raise ValueError("expected a non-empty object of stage gates")
    for name, gate in gates.items():
        if isinstance(gate, dict) and "baseline" in gate:
            filename = gate["baseline"]
            if not isinstance(filename, str) or not filename.strip():
                raise ValueError(f"{name}: baseline must be a file path")
            gate["baseline"] = json.loads(
                (path.parent / filename).read_text(encoding="utf-8"), object_pairs_hook=unique_values
            )
    return gates


def _cmd_release(args: argparse.Namespace) -> int:
    suites: list[tuple[str, Sequence[Any]]] = [
        ("regression", load_cases(args.regression, "regression")),
        ("smoke", load_cases(args.smoke, "smoke")),
    ]
    if args.full:
        suites.append(("full", load_cases(args.full, "full")))
    store = ResultStore(args.db)
    try:
        try:
            engine = _make_engine(args, store)
        except (ValueError, FileNotFoundError, TypeError) as error:
            print(f"adapter error: {error}", file=sys.stderr)
            return 2
        try:
            gates = _read_stage_gates(args.stage_gates) if args.stage_gates else None
            result = engine.run_release(
                suites, source=args.source, release_id=args.release_id, stage_gates=gates
            )
        except (ValueError, OSError, TypeError) as error:
            print(f"release error: {error}", file=sys.stderr)
            return 2
    finally:
        store.close()
    release_dir = args.output / result["release_id"]
    release_dir.mkdir(parents=True, exist_ok=True)
    for stage in result["stages"]:
        artifacts = write_run_artifacts(stage, release_dir / stage["run_id"])
        _print_run_brief(stage, artifacts)
        if "policy_gate" in stage:
            print(render_policy(stage["policy_gate"]))
    (release_dir / "release.json").write_text(
        json.dumps(
            {
                "release_id": result["release_id"],
                "status": result["status"],
                **({"stop_reason": result["stop_reason"]} if gates else {}),
                "stages": [
                    {**stage["run"], "policy_gate": stage["policy_gate"]}
                    if "policy_gate" in stage else stage["run"]
                    for stage in result["stages"]
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"release {result['release_id']} status={result['status']}")
    return 0 if result["status"] == "passed" else 1


def _read_json_file(path: Path, label: str) -> tuple[Any, str | None]:
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        return None, f"{label} error: cannot read JSON ({error})"


def _cmd_compare(args: argparse.Namespace) -> int:
    baseline, error = _read_json_file(args.baseline, "baseline file")
    if error:
        print(error, file=sys.stderr)
        return 2
    candidate, error = _read_json_file(args.candidate, "candidate file")
    if error:
        print(error, file=sys.stderr)
        return 2
    if args.require_same_dataset:
        issues = validate_comparison_documents(baseline, candidate)
        if issues:
            for line in format_issues(issues):
                print(line, file=sys.stderr)
            return 2
    if not isinstance(baseline, dict) or not isinstance(candidate, dict):
        print("baseline/candidate error: result document must be a JSON object", file=sys.stderr)
        return 2
    try:
        comparison = compare_documents(baseline, candidate)
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        print(f"comparison error: {error}", file=sys.stderr)
        return 2
    if args.require_same_dataset and (comparison.get("dataset") or {}).get("match") is not True:
        print(
            "dataset mismatch: baseline and candidate do not share the same dataset_digest",
            file=sys.stderr,
        )
        return 2
    text = render_compare(comparison)
    print(text)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    return 1 if comparison["verdict"] in {"regressed", "mixed"} else 0


def _cmd_gate(args: argparse.Namespace) -> int:
    document, error = _read_json_file(args.results, "results file")
    if error:
        print(error, file=sys.stderr)
        return 2
    policy, error = _read_json_file(args.policy, "policy file")
    if error:
        print(error, file=sys.stderr)
        return 2
    baseline: Any = None
    if args.baseline:
        baseline, error = _read_json_file(args.baseline, "baseline file")
        if error:
            print(error, file=sys.stderr)
            return 2
    if args.require_same_dataset:
        if baseline is None:
            print("error: --require-same-dataset requires --baseline", file=sys.stderr)
            return 2
        issues = validate_comparison_documents(baseline, document)
        if issues:
            for line in format_issues(issues):
                print(line, file=sys.stderr)
            return 2
    try:
        result = evaluate_policy(document, policy, baseline)
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        print(f"policy error: {error}", file=sys.stderr)
        return 2
    text = render_policy(result)
    print(text)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        if args.output.suffix.lower() == ".json":
            args.output.write_text(
                json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        else:
            args.output.write_text(text, encoding="utf-8")
    return 0 if result["status"] == "passed" else 1


def _cmd_review(args: argparse.Namespace) -> int:
    store = ResultStore(args.db)
    try:
        saved = store.save_review(args.run_id, args.case_id, args.decision, args.conclusion)
    except ValueError as error:
        print(f"review error: {error}", file=sys.stderr)
        return 2
    finally:
        store.close()
    print(
        f"review saved: run={saved['run_id']} case={saved['case_id']} "
        f"decision={saved['decision']}"
    )
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    store = ResultStore(args.db)
    try:
        reviews = store.list_reviews(args.run_id)
        rows: list[dict[str, Any]] = []
        for review in reviews:
            result = store.get_case_result(args.run_id, review["case_id"])
            if result is None:
                continue
            case = result.get("case") or {}
            if args.kind == "regression" and review["decision"] == "confirmed_badcase":
                rows.append(
                    {
                        "id": case.get("case_id"),
                        "scenario": case.get("scenario", "default"),
                        "input": result.get("input"),
                        "expected": result.get("expected") or {},
                        "metadata": {
                            "source_run_id": args.run_id,
                            "trace_id": (result.get("trace") or {}).get("trace_id"),
                            "review_conclusion": review["conclusion"],
                            "reviewed_at": review["reviewed_at"],
                        },
                    }
                )
            elif args.kind == "few_shot" and review["decision"] == "confirmed_good":
                trace = result.get("trace") or {}
                rows.append(
                    {
                        "case_id": case.get("case_id"),
                        "scenario": case.get("scenario", "default"),
                        "input": result.get("input"),
                        "preferred_output": trace.get("final_output"),
                        "trace_id": trace.get("trace_id"),
                        "review_conclusion": review["conclusion"],
                        "reviewed_at": review["reviewed_at"],
                    }
                )
    finally:
        store.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8"
    )
    print(f"exported {len(rows)} {args.kind} candidate(s) -> {args.output}")
    return 0


def _cmd_export_eval(args: argparse.Namespace) -> int:
    document = json.loads(args.results.read_text(encoding="utf-8"))
    path = export_interop_jsonl(document, args.interop_format, args.output)
    count = len(document.get("results") or [])
    print(f"exported {count} {args.interop_format} sample(s) -> {path}")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    try:
        cases = load_cases(args.cases, args.suite)
    except (ValueError, FileNotFoundError) as error:
        print(f"validation error: {error}", file=sys.stderr)
        return 2
    errors = validate_cases(cases)
    if errors:
        for message in errors:
            print(f"invalid case: {message}", file=sys.stderr)
        return 1
    scenarios = ", ".join(sorted({case.scenario for case in cases}))
    print(f"OK: {len(cases)} case(s), suite={cases[0].suite}, scenarios=[{scenarios}]")
    return 0


def _cmd_review_stats(args: argparse.Namespace) -> int:
    store = ResultStore(args.db)
    try:
        if store.get_run(args.run_id) is None:
            print(f"unknown run: {args.run_id}", file=sys.stderr)
            return 2
        records = store.list_results(args.run_id)
        reviews = store.list_reviews(args.run_id)
    finally:
        store.close()
    stats = summarize_reviews(records, reviews)
    print(render_review_stats(args.run_id, stats))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return 0


def _cmd_runs_list(args: argparse.Namespace) -> int:
    store = ResultStore(args.db)
    try:
        runs = store.list_runs()
    finally:
        store.close()
    if args.as_json:
        print(json.dumps(runs, ensure_ascii=False, indent=2))
        return 0
    if not runs:
        print("no runs stored")
        return 0
    print(f"{'run_id':<30} {'status':<8} {'suite':<12} {'cases':>5} {'fail':>5}  started_at")
    for run in runs:
        print(
            f"{run['run_id']:<30} {run['status']:<8} {run['suite']:<12} "
            f"{run['case_count']:>5} {run['hard_failures']:>5}  {run['started_at']}"
        )
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    store = ResultStore(args.db)
    try:
        try:
            document = store.load_document(args.run_id, _load_pricing(args.pricing))
        except ValueError as error:
            print(f"report error: {error}", file=sys.stderr)
            return 2
    finally:
        store.close()
    artifacts = write_run_artifacts(document, args.output / args.run_id)
    _print_run_brief(document, artifacts)
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    try:
        import uvicorn
    except ImportError as error:
        print(f"serve error: {error}", file=sys.stderr)
        return 2
    app = create_app(output_dir=args.output, db_path=args.db)
    url = f"http://{args.host}:{args.port}/"
    print(f"ProofTrail UI: {url}")
    print("按 Ctrl+C 停止服务")
    if not args.no_open:
        webbrowser.open(url)
    try:
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    except KeyboardInterrupt:
        pass
    except OSError as error:
        print(f"serve error: {error}", file=sys.stderr)
        return 2
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "run":
        return _cmd_run(args)
    if args.command == "release":
        return _cmd_release(args)
    if args.command == "compare":
        return _cmd_compare(args)
    if args.command == "gate":
        return _cmd_gate(args)
    if args.command == "review":
        return _cmd_review(args)
    if args.command == "export":
        return _cmd_export(args)
    if args.command == "export-eval":
        return _cmd_export_eval(args)
    if args.command == "validate":
        return _cmd_validate(args)
    if args.command == "review-stats":
        return _cmd_review_stats(args)
    if args.command == "runs":
        if args.runs_command == "list":
            return _cmd_runs_list(args)
        return 2
    if args.command == "report":
        return _cmd_report(args)
    if args.command == "serve":
        return _cmd_serve(args)
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())

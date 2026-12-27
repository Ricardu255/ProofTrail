#!/usr/bin/env python3
"""Reproducible mechanism evidence for prooftrail. Requires no API key.

Usage:
    python scripts/verify_evidence.py --output evidence/verified-results.json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from prooftrail import (  # noqa: E402
    EvalCase,
    EvaluationEngine,
    NormalizedTrace,
    ProjectAdapter,
    ResultStore,
    Rule,
    evaluate_policy,
    load_adapter,
    load_cases,
)
from prooftrail._version import __version__  # noqa: E402
from prooftrail.metrics import compare_documents  # noqa: E402
from prooftrail.report import build_review_queue  # noqa: E402


def check_smoke_suite() -> tuple[bool, dict[str, Any]]:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        cases = load_cases(ROOT / "examples" / "cases" / "smoke.json")
        adapter = load_adapter(ROOT / "examples" / "adapters" / "replay_adapter.py")
        with ResultStore(tmp_path / "eval.db") as store:
            engine = EvaluationEngine(adapter, store, workers=2)
            doc = engine.run_suite(cases, suite="smoke", source="offline")
        summary = doc["summary"]
        passed = (
            doc["status"] == "passed"
            and doc["case_count"] == 9
            and doc["hard_failures"] == 0
            and summary["task_success_rate"] == 1.0
            and summary["tools"]["sequence_match"]["rate"] == 1.0
        )
        details = {
            "status": doc["status"],
            "cases": doc["case_count"],
            "hard_failures": doc["hard_failures"],
            "soft_warnings": doc["soft_warnings"],
            "task_success_rate": summary["task_success_rate"],
            "task_success_ci95": summary["task_success_ci95"],
            "pass_at_k": summary["pass_at_k"],
            "tools": summary["tools"],
            "dimensions": {
                name: {"total": stats["total"], "pass_rate": stats["pass_rate"]}
                for name, stats in summary["checks"]["by_dimension"].items()
            },
        }
        return passed, details


def check_concurrency_and_retry() -> tuple[bool, dict[str, Any]]:
    lock = threading.Lock()
    attempts: dict[str, int] = defaultdict(int)
    active = 0
    max_active = 0

    def call_agent(case: EvalCase, context: Any) -> dict[str, Any]:
        nonlocal active, max_active
        with lock:
            attempts[case.case_id] += 1
            active += 1
            max_active = max(max_active, active)
        try:
            time.sleep(0.002)
            index = int(case.case_id.split("-")[1])
            if index % 12 == 0 and context.attempt == 0:
                raise RuntimeError("transient failure")
            if case.case_id.startswith("perm"):
                raise RuntimeError("permanent failure")
            return {"trace_id": f"{case.case_id}-{context.attempt}", "output": "ok"}
        finally:
            with lock:
                active -= 1

    def read_trace(handle: dict[str, Any], case: EvalCase) -> NormalizedTrace:
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    adapter = ProjectAdapter(
        name="synthetic", call_agent=call_agent, read_trace=read_trace, idempotent_retries=True
    )
    cases = [EvalCase(case_id=f"ok-{i}") for i in range(118)] + [
        EvalCase(case_id="perm-1"),
        EvalCase(case_id="perm-2"),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        with ResultStore(Path(tmp) / "eval.db") as store:
            engine = EvaluationEngine(adapter, store, workers=8, retries=1)
            started = time.perf_counter()
            doc = engine.run_suite(cases, suite="concurrency")
            elapsed = time.perf_counter() - started
    transient_ids = [f"ok-{i}" for i in range(118) if i % 12 == 0 and i != 0]
    by_id = {record["case"]["case_id"]: record for record in doc["results"]}
    passed = (
        doc["case_count"] == 120
        and doc["hard_failures"] == 2
        and all(by_id[f"ok-{i}"]["hard_pass"] for i in range(118))
        and all(attempts[case_id] == 2 for case_id in transient_ids)
        and all(attempts[f"perm-{i}"] == 2 for i in (1, 2))
        and max_active <= 8
    )
    details = {
        "cases": doc["case_count"],
        "hard_failures": doc["hard_failures"],
        "transient_recovered": len(transient_ids),
        "permanent_failures_recorded": 2,
        "max_active": max_active,
        "workers": 8,
        "elapsed_seconds": round(elapsed, 3),
        "throughput_cases_per_second": round(doc["case_count"] / elapsed, 1) if elapsed else 0.0,
    }
    return passed, details


def check_release_gating() -> tuple[bool, dict[str, Any]]:
    def call_agent(case: EvalCase, context: Any) -> dict[str, Any]:
        return {"trace_id": f"{case.case_id}-{context.attempt}", "output": case.input}

    def read_trace(handle: dict[str, Any], case: EvalCase) -> NormalizedTrace:
        return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

    gate = Rule(name="keyword", actual="final_output", operator="contains", expected="keyword")
    adapter = ProjectAdapter(name="release", call_agent=call_agent, read_trace=read_trace, hard_gates=(gate,))
    regression = [EvalCase.from_dict({"id": "r1", "input": "ok", "expected": {"keyword": "ok"}})]
    smoke = [EvalCase.from_dict({"id": "s1", "input": "bad", "expected": {"keyword": "ok"}})]
    full = [EvalCase.from_dict({"id": "f1", "input": "ok", "expected": {"keyword": "ok"}})]
    with tempfile.TemporaryDirectory() as tmp:
        with ResultStore(Path(tmp) / "eval.db") as store:
            engine = EvaluationEngine(adapter, store)
            result = engine.run_release(
                [("regression", regression), ("smoke", smoke), ("full", full)],
                release_id="evidence-release",
            )
            full_ran = store.get_run("evidence-release-full") is not None
    passed = (
        result["status"] == "failed"
        and [stage["suite"] for stage in result["stages"]] == ["regression", "smoke"]
        and not full_ran
    )
    return passed, {
        "status": result["status"],
        "stages_executed": [stage["suite"] for stage in result["stages"]],
        "full_ran": full_ran,
    }


def check_resume_integrity() -> tuple[bool, dict[str, Any]]:
    calls: dict[str, int] = defaultdict(int)

    def call_agent(case: EvalCase, context: Any) -> dict[str, Any]:
        calls[case.case_id] += 1
        return {"output": "ok"}

    def read_trace(handle: dict[str, Any], case: EvalCase) -> NormalizedTrace:
        return NormalizedTrace(trace_id=case.case_id, final_output=handle["output"])

    adapter = ProjectAdapter(name="resume", call_agent=call_agent, read_trace=read_trace)
    a = EvalCase.from_dict({"id": "a", "input": "1", "expected": {"k": 1}})
    b = EvalCase.from_dict({"id": "b", "input": "2", "expected": {"k": 2}})
    tampered = EvalCase.from_dict({"id": "a", "input": "1", "expected": {"k": 999}})
    with tempfile.TemporaryDirectory() as tmp:
        with ResultStore(Path(tmp) / "eval.db") as store:
            engine = EvaluationEngine(adapter, store, run_identity="agent-v1")
            engine.run_suite([a], suite="resume", run_id="evidence-run")
            resumed = engine.run_suite([a, b], suite="resume", run_id="evidence-run", resume=True)
            tamper_rejected = False
            try:
                engine.run_suite([tampered, b], suite="resume", run_id="evidence-run", resume=True)
            except ValueError:
                tamper_rejected = True
            identity_rejected = False
            other = EvaluationEngine(adapter, store, run_identity="agent-v2")
            try:
                other.run_suite([a], suite="resume", run_id="evidence-run", resume=True)
            except ValueError:
                identity_rejected = True
    passed = (
        resumed["case_count"] == 2
        and calls["a"] == 1
        and calls["b"] == 1
        and tamper_rejected
        and identity_rejected
    )
    return passed, {
        "resumed_cases": resumed["case_count"],
        "completed_case_reused": calls["a"] == 1,
        "new_case_executed": calls["b"] == 1,
        "tampered_dataset_rejected": tamper_rejected,
        "changed_identity_rejected": identity_rejected,
    }


class _FailingReviewer:
    def request_json(self, prompt: str) -> dict[str, Any]:
        return {"verdict": "FAIL", "score": 0.0, "reason": "adversarial reviewer"}


def check_semantic_advisory_isolation() -> tuple[bool, dict[str, Any]]:
    def call_agent(case: EvalCase, context: Any) -> dict[str, Any]:
        return {"output": "a reasonable answer"}

    def read_trace(handle: dict[str, Any], case: EvalCase) -> NormalizedTrace:
        return NormalizedTrace(trace_id=case.case_id, final_output=handle["output"])

    adapter = ProjectAdapter(name="semantic", call_agent=call_agent, read_trace=read_trace)
    case = EvalCase.from_dict(
        {
            "id": "sem-1",
            "input": {"message": "question"},
            "metadata": {"semantic_evaluators": ["answer_relevance"]},
        }
    )
    with tempfile.TemporaryDirectory() as tmp:
        with ResultStore(Path(tmp) / "eval.db") as store:
            engine = EvaluationEngine(adapter, store, reviewer=_FailingReviewer())
            doc = engine.run_suite([case], suite="semantic")
    record = doc["results"][0]
    advisory = (record.get("llm_review") or {}).get("semantic_evaluators") or []
    passed = (
        record["hard_pass"] is True
        and record["llm_review"].get("authoritative") is False
        and bool(advisory)
        and advisory[0]["verdict"] == "FAIL"
        and doc["summary"]["checks"]["total"] == 2
    )
    return passed, {
        "hard_pass": record["hard_pass"],
        "authoritative": record["llm_review"].get("authoritative"),
        "advisory_verdict": advisory[0]["verdict"] if advisory else None,
        "deterministic_checks": doc["summary"]["checks"]["total"],
    }


def check_policy_gate() -> tuple[bool, dict[str, Any]]:
    cases = load_cases(ROOT / "examples" / "cases" / "smoke.json")
    adapter = load_adapter(ROOT / "examples" / "adapters" / "replay_adapter.py")
    policy = json.loads((ROOT / "examples" / "policy.json").read_text(encoding="utf-8"))
    pricing = json.loads((ROOT / "examples" / "pricing.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        with ResultStore(Path(tmp) / "eval.db") as store:
            document = EvaluationEngine(adapter, store, workers=2, pricing=pricing).run_suite(
                cases, suite="smoke", source="offline"
            )
    result = evaluate_policy(document, policy)
    strict = evaluate_policy(document, {"min_cases": 100})
    passed = result["status"] == "passed" and strict["status"] == "failed"
    return passed, {
        "policy": str(ROOT / "examples" / "policy.json"),
        "checks_passed": result["passed"],
        "checks_total": result["total"],
        "status": result["status"],
        "strict_policy_status": strict["status"],
        "strict_failed_checks": [c["name"] for c in strict["checks"] if not c["passed"]],
    }


def check_feedback_and_review_loop() -> tuple[bool, dict[str, Any]]:
    def call_agent(case: EvalCase, context: Any) -> dict[str, Any]:
        return {"trace_id": case.case_id, "output": "bad answer"}

    def read_trace(handle: dict[str, Any], case: EvalCase) -> NormalizedTrace:
        return NormalizedTrace(
            trace_id=handle["trace_id"],
            final_output=handle["output"],
            feedback={"explicit_negative": True},
        )

    gate = Rule(name="keyword", actual="final_output", operator="contains", value="expected")
    adapter = ProjectAdapter(name="review", call_agent=call_agent, read_trace=read_trace, hard_gates=(gate,))
    case = EvalCase.from_dict({"id": "c1", "input": "question", "expected": {"keyword": "expected"}})
    with tempfile.TemporaryDirectory() as tmp:
        with ResultStore(Path(tmp) / "eval.db") as store:
            engine = EvaluationEngine(adapter, store)
            document = engine.run_suite([case], suite="review", run_id="review-run")
            queue = build_review_queue(document)
            saved = store.save_review(
                "review-run", "c1", "confirmed_badcase", "adapter returned bad answer"
            )
            stored_review = store.get_review("review-run", "c1")
    record = document["results"][0]
    feedback_checks = [c for c in record["checks"] if c["layer"] == "feedback"]
    passed = (
        record["hard_pass"] is False
        and bool(feedback_checks)
        and feedback_checks[0]["level"] == "candidate"
        and len(queue) == 1
        and queue[0]["auto_result"] == "hard_failure"
        and saved["decision"] == "confirmed_badcase"
        and stored_review is not None
        and stored_review["conclusion"] == "adapter returned bad answer"
    )
    return passed, {
        "hard_pass": record["hard_pass"],
        "feedback_checks": [check["name"] for check in feedback_checks],
        "review_queue_rows": len(queue),
        "auto_result": queue[0]["auto_result"] if queue else None,
        "stored_review": stored_review,
    }


def check_example_release_pipeline() -> tuple[bool, dict[str, Any]]:
    adapter = load_adapter(ROOT / "examples" / "adapters" / "replay_adapter.py")
    stages = [
        ("regression", load_cases(ROOT / "examples" / "cases" / "regression.json", "regression")),
        ("smoke", load_cases(ROOT / "examples" / "cases" / "smoke.json", "smoke")),
        ("full", load_cases(ROOT / "examples" / "cases" / "full.json", "full")),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        with ResultStore(Path(tmp) / "eval.db") as store:
            engine = EvaluationEngine(adapter, store, workers=2)
            result = engine.run_release(stages, source="offline", release_id="evidence-example")
    suites = [stage["suite"] for stage in result["stages"]]
    counts = [stage["case_count"] for stage in result["stages"]]
    passed = (
        result["status"] == "passed"
        and suites == ["regression", "smoke", "full"]
        and counts == [4, 9, 15]
        and all(stage["hard_failures"] == 0 for stage in result["stages"])
    )
    return passed, {
        "status": result["status"],
        "stages": suites,
        "case_counts": counts,
        "task_success_rates": [stage["summary"]["task_success_rate"] for stage in result["stages"]],
    }


def check_version_compare() -> tuple[bool, dict[str, Any]]:
    def make_adapter(name: str, answer: str) -> ProjectAdapter:
        def call_agent(case: EvalCase, context: Any) -> dict[str, Any]:
            return {"trace_id": f"{name}-{case.case_id}-{context.attempt}", "output": answer}

        def read_trace(handle: dict[str, Any], case: EvalCase) -> NormalizedTrace:
            return NormalizedTrace(trace_id=handle["trace_id"], final_output=handle["output"])

        gate = Rule(name="kw", actual="final_output", operator="contains", value="expected")
        return ProjectAdapter(name=name, call_agent=call_agent, read_trace=read_trace, hard_gates=(gate,))

    cases = [EvalCase.from_dict({"id": f"case-{i}", "input": f"q{i}"}) for i in range(6)]
    with tempfile.TemporaryDirectory() as tmp:
        with ResultStore(Path(tmp) / "eval.db") as store:
            baseline = EvaluationEngine(make_adapter("v1", "wrong"), store).run_suite(
                cases, suite="compare", run_id="compare-v1"
            )
            candidate = EvaluationEngine(make_adapter("v2", "expected"), store).run_suite(
                cases, suite="compare", run_id="compare-v2"
            )
    comparison = compare_documents(baseline, candidate)
    stats = comparison["statistics"]
    passed = (
        comparison["verdict"] == "improved"
        and comparison["dataset"]["match"] is True
        and stats["paired_cases"] == 6
        and stats["delta"] == 1.0
        and stats["significant"] is True
        and len(comparison["case_diffs"]) == 6
        and all(diff["output_changed"] for diff in comparison["case_diffs"])
    )
    return passed, {
        "verdict": comparison["verdict"],
        "dataset_match": comparison["dataset"]["match"],
        "paired_cases": stats["paired_cases"],
        "delta": stats["delta"],
        "ci95": stats["ci95"],
        "p_value": stats["p_value"],
        "significant": stats["significant"],
        "case_diffs": len(comparison["case_diffs"]),
    }


def check_pytest() -> tuple[bool, dict[str, Any]]:
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT / "src"), env.get("PYTHONPATH")]))
    env["PYTHONUTF8"] = "1"
    with tempfile.TemporaryDirectory() as basetemp:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-ra", "--tb=short", "--basetemp", basetemp],
            cwd=ROOT,
            env=env,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
    if proc.returncode:
        print(proc.stdout, file=sys.stderr)
        print(proc.stderr, file=sys.stderr)
    tail = (proc.stdout.strip().splitlines() or [""])[-1]
    return proc.returncode == 0, {
        "returncode": proc.returncode,
        "summary": tail,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate reproducible mechanism evidence")
    parser.add_argument("--output", type=Path, default=ROOT / "evidence" / "verified-results.json")
    args = parser.parse_args()
    # All probes should use their own temporary stores, including the pytest child.
    os.environ.pop("PROOFTRAIL_DATABASE_URL", None)

    checks = [
        ("smoke_suite", check_smoke_suite),
        ("concurrency_and_retry", check_concurrency_and_retry),
        ("release_gating", check_release_gating),
        ("resume_integrity", check_resume_integrity),
        ("semantic_advisory_isolation", check_semantic_advisory_isolation),
        ("policy_gate", check_policy_gate),
        ("feedback_and_review_loop", check_feedback_and_review_loop),
        ("example_release_pipeline", check_example_release_pipeline),
        ("version_compare", check_version_compare),
        ("pytest", check_pytest),
    ]
    results = []
    all_passed = True
    for name, fn in checks:
        try:
            passed, details = fn()
        except Exception as error:  # evidence script reports failures instead of crashing
            passed, details = False, {"error": f"{type(error).__name__}: {error}"}
        all_passed = all_passed and passed
        results.append({"name": name, "passed": passed, "details": details})

    document = {
        "framework_version": __version__,
        "generated_at": datetime.now(UTC).isoformat(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "command": "python scripts/verify_evidence.py --output evidence/verified-results.json",
        "api_key_required": False,
        "all_passed": all_passed,
        "checks": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in results:
        print(f"[{'PASS' if row['passed'] else 'FAIL'}] {row['name']}")
    print(f"all_passed={all_passed} -> {args.output}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

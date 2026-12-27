"""Local throughput and recovery probe. No provider, network or live tool execution."""

import argparse
import json
import platform
import statistics
import sys
import tempfile
import time
import tracemalloc
from collections import Counter
from pathlib import Path
from threading import Lock

from sqlalchemy import event
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from prooftrail import (  # noqa: E402
    EvaluationEngine,
    NormalizedTrace,
    ProjectAdapter,
    ResultStore,
    TraceEvent,
    load_cases,
)
from prooftrail.bfcl import bfcl_check  # noqa: E402

DATA = ROOT / "benchmarks" / "bfcl"


def _local_store(path, factory=ResultStore):
    # Never let a developer's PROOFTRAIL_DATABASE_URL redirect a synthetic run.
    return factory(path, url=URL.create("sqlite", database=str(path.resolve())).render_as_string())


class InterruptedRun(Exception):
    pass


class InterruptAfterCommit(ResultStore):
    """Simulate a coordinator failure immediately after a real SQLite commit."""

    saved = 0

    def save_cases(self, run_id, records):
        super().save_cases(run_id, records)
        self.saved += len(records)
        if self.saved >= 40:
            raise InterruptedRun


def read_trace(handle, case):
    return NormalizedTrace(
        trace_id=case.case_id,
        final_output=handle["final_output"],
        events=tuple(
            TraceEvent(
                "Tool",
                call["name"],
                status=call["status"],
                fields={"tool_input": call["input"]},
                duration_known=False,
            )
            for call in handle["tool_calls"]
        ),
    )


def workload():
    cases = load_cases(DATA / "cases_100.jsonl", "bfcl")
    lines = (DATA / "results/baseline/cases.jsonl").read_text(encoding="utf8").splitlines()
    records = {row["case_id"]: row for row in map(json.loads, lines)}
    if len(records) != len(lines) or set(records) != {case.case_id for case in cases}:
        raise ValueError("replay requires a one-to-one match with the archived suite")
    return cases, records


def run(path, workers, *, interrupt=False, delay=0.01):
    cases, records = workload()
    calls = Counter()
    lock = Lock()

    def call(case, context):
        with lock:
            calls[case.case_id] += 1
        if delay:
            time.sleep(delay)
        return records[case.case_id]

    adapter = ProjectAdapter(
        name="archived-bfcl", call_agent=call, read_trace=read_trace, extra_checks=bfcl_check
    )

    def execute(store, resume=False):
        engine = EvaluationEngine(adapter, store, workers=workers, run_identity="archive-v1")
        return engine.run_suite(cases, "bfcl", source="offline", run_id="sample", resume=resume)

    committed = set()
    if interrupt:
        try:
            with _local_store(path, InterruptAfterCommit) as store:
                execute(store)
        except InterruptedRun:
            pass
        else:
            raise RuntimeError("interruption was not triggered")
        with _local_store(path) as store:
            committed = {r["case"]["case_id"] for r in store.list_results("sample")}
        if not 0 < len(committed) < len(cases):
            raise RuntimeError("expected a partially persisted run")

    before = calls.copy()
    with _local_store(path) as store:
        start = time.perf_counter()
        result = execute(store, resume=interrupt)
        elapsed = time.perf_counter() - start
    rows = result["results"]
    if [r["case"]["case_id"] for r in rows] != [c.case_id for c in cases]:
        raise RuntimeError("missing, duplicated or reordered results")
    for r in rows:
        if r["error"] or r["hard_pass"] != records[r["case"]["case_id"]]["hard_pass"]:
            raise RuntimeError("archived verdict mismatch or execution error")
    after = calls - before
    if after != Counter(records.keys() - committed):
        raise RuntimeError("replayed committed work or skipped outstanding work")
    return {
        "workers": workers,
        "elapsed_s": round(elapsed, 5),
        "persisted_before": len(committed),
        "calls_before": before.total(),
        "calls_measured": after.total(),
        "repeated_uncommitted": len(before.keys() & after.keys()),
        "repeated_committed": len(committed & after.keys()),
        "verified_results": len(rows),
    }


def profile_resume(path, rounds):
    """Measure completed-run resume costs separately from model and fixture loading."""
    cases, records = workload()
    calls = 0
    timings = []
    statements = Counter()

    def call(case, context):
        nonlocal calls
        calls += 1
        return records[case.case_id]

    def count_sql(conn, cursor, statement, parameters, context, many):
        statements[statement.split()[0]] += 1

    adapter = ProjectAdapter(
        name="resume-probe", call_agent=call, read_trace=read_trace, extra_checks=bfcl_check
    )
    with _local_store(path) as store:
        engine = EvaluationEngine(adapter, store, workers=4, run_identity="probe-v1")

        def execute(resume):
            doc = engine.run_suite(cases, "bfcl", source="offline", run_id="probe", resume=resume)
            return [(row["case"]["case_id"], row["hard_pass"]) for row in doc["results"]]

        expected = execute(False)
        if expected != [(case.case_id, records[case.case_id]["hard_pass"]) for case in cases]:
            raise RuntimeError("initial outcomes differ from the archived results")
        if calls != len(cases):
            raise RuntimeError("incomplete initial replay")
        calls = 0
        event.listen(store.engine, "before_cursor_execute", count_sql)
        tracemalloc.start()
        try:
            for _ in range(rounds):
                start = time.perf_counter()
                if execute(True) != expected or calls:
                    raise RuntimeError("resume changed outcomes or repeated an adapter call")
                timings.append(time.perf_counter() - start)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
    return {
        "cases": len(cases),
        "rounds": rounds,
        "repeated_calls": calls,
        "sql_per_round": {key: value / rounds for key, value in statements.items()},
        "median_ms": round(statistics.median(timings) * 1000, 2),
        "peak_python_bytes": peak,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay-ms", default=10, choices=(0, 10), type=int)
    parser.add_argument("--resume-rounds", type=int, help="profile completed-run resumes only")
    args = parser.parse_args()
    if args.resume_rounds is not None:
        if args.resume_rounds < 1:
            parser.error("--resume-rounds must be positive")
        with tempfile.TemporaryDirectory() as tmp:
            print(json.dumps(profile_resume(Path(tmp) / "profile.db", args.resume_rounds), indent=2))
        return
    delay_ms = args.delay_ms
    samples = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for iteration in range(5):
            order = [1, 4, 8]
            for w in order[iteration % 3 :] + order[: iteration % 3]:
                samples.append(run(root / f"{iteration}-{w}.db", w, delay=delay_ms / 1000))
        recovery = run(root / "resume.db", 4, interrupt=True, delay=delay_ms / 1000)
    median = {
        w: statistics.median(r["elapsed_s"] for r in samples if r["workers"] == w)
        for w in (1, 4, 8)
    }
    print(
        json.dumps(
            {
                "platform": platform.system(),
                "python": platform.python_version(),
                "simulated_wait_ms": delay_ms,
                "median_s": median,
                "median_cases_per_second": {
                    w: round(samples[0]["verified_results"] / s, 2) for w, s in median.items()
                },
                "samples": samples,
                "recovery": recovery,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

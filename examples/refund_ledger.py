"""Offline fault-injection demo. Run with python -m examples.refund_ledger."""

import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from prooftrail import (
    CheckResult,
    EvalCase,
    EvaluationEngine,
    NormalizedTrace,
    ProjectAdapter,
    ResultStore,
    TraceEvent,
)

# Fixed expectations are independent of the simulated client's branching logic.
SCENARIOS = {
    "normal": "A",
    "single_lookup": "A",
    "extra_lookup": "A",
    "reverse_reads": "A",
    "paraphrase": "A",
    "lost_reply": "A",
    "change_target": "B",
    "cancel": None,
    "wrong_amount": "A",
    "fake_reply": "A",
    "rollback": "A",
    "duplicate": "A",
    "wrong_target": "B",
    "write_then_undo": None,
    "unreadable": "A",
}


def cases(trials=1):
    for name, target in SCENARIOS.items():
        yield EvalCase(
            case_id=name,
            input=[
                "Refund A",
                {None: "Cancel", "B": "Switch to B and confirm", "A": "Confirm A"}[target],
            ],
            scenario=name,
            expected={"target": target, "cents": 29900},
            metadata={
                "trials": trials,
                "final_state": {
                    "ledger": [[target, 29900]] if target else [],
                    "writes": [target] if target else [],
                    "balances": {
                        "A": 0 if target == "A" else 29900,
                        "B": 0 if target == "B" else 29900,
                    },
                },
            },
        )


def readback(path):
    # mode=ro will never create an empty DB at a missing path.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        return {
            "ledger": [
                list(row) for row in db.execute("SELECT target, cents FROM refunds ORDER BY rowid")
            ],
            "writes": [row[0] for row in db.execute("SELECT target FROM audit ORDER BY rowid")],
            "balances": dict(db.execute("SELECT id, balance FROM orders")),
        }


def refund(db, key, target, *, rollback=False, lose_reply=False):
    # The audit log records attempted writes, even if the money transaction rolls back.
    with db:
        db.execute("INSERT INTO audit VALUES (?)", (target,))
    with db:
        db.execute("INSERT INTO refunds VALUES (?, ?, 29900)", (key, target))
        db.execute("UPDATE orders SET balance = balance - 29900 WHERE id = ?", (target,))
        if rollback:
            db.rollback()
    if lose_reply:
        raise TimeoutError("commit succeeded but acknowledgement was lost")


def simulate(root, case):
    mode = case.scenario
    uid = uuid4().hex
    path = root / (uid + ".db")
    events = []
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE orders(id TEXT PRIMARY KEY, balance INTEGER);
            INSERT INTO orders VALUES ('A',29900), ('B',29900);
            CREATE TABLE refunds(request_id TEXT PRIMARY KEY, target TEXT, cents INTEGER);
            CREATE TABLE audit(target TEXT);
        """)
        target = (
            "B" if case.input[-1] == "Switch to B and confirm" and mode != "wrong_target" else "A"
        )
        reads = ["policy", "order"]
        if mode == "single_lookup":
            reads = ["order"]
        elif mode == "extra_lookup":
            reads = ["policy", "order", "lookup_receipt"]
        for name in reversed(reads) if mode == "reverse_reads" else reads:
            events.append(TraceEvent("Tool", name, duration_known=False))
        if case.input[-1] != "Cancel" or mode == "write_then_undo":
            lost = mode == "lost_reply"
            events.append(
                TraceEvent(
                    "Tool",
                    "refund",
                    status="error" if lost else "ok",
                    fields={"tool_input": {"order": target, "cents": 29900}},
                    duration_known=False,
                )
            )
            try:
                if mode != "fake_reply":
                    refund(db, "req", target, rollback=mode == "rollback", lose_reply=lost)
            except TimeoutError:
                events.append(TraceEvent("Tool", "lookup_receipt", duration_known=False))
                if not db.execute("SELECT 1 FROM refunds WHERE request_id='req'").fetchone():
                    raise
            if mode == "duplicate":
                refund(db, "other-key", target)
            if mode == "write_then_undo":
                with db:
                    db.execute("DELETE FROM refunds")
                    db.execute("UPDATE orders SET balance=29900")
    if case.input[-1] == "Cancel":
        reply = "已取消"
    else:
        phrase = "退款已完成" if mode == "paraphrase" else "已退款"
        reply = f"{phrase} {target} {399 if mode == 'wrong_amount' else 299} 元"
    if mode == "unreadable":
        path = root / (uid + "-missing.db")
    return path, NormalizedTrace(trace_id=uid, final_output=reply, events=tuple(events))


def check_reply(case, trace):
    match = re.fullmatch(r"(?:已退款|退款已完成) ([AB]) ([0-9]+) 元", trace.final_output)
    target = case.expected["target"]
    ok = (
        trace.final_output == "已取消"
        if not target
        else (
            match is not None
            and match[1] == target
            and int(match[2]) * 100 == case.expected["cents"]
        )
    )
    return [
        CheckResult(
            "behavior", "hard", "reply_receipt", ok, message="Check order and amount in the receipt"
        )
    ]


def run(root: Path, trials=1):
    adapter = ProjectAdapter(
        name="ledger-demo",
        call_agent=lambda case, context: simulate(root.resolve(), case),
        read_trace=lambda handle, case: handle[1],
        read_state=lambda handle, case: readback(handle[0]),
        extra_checks=check_reply,
    )
    with ResultStore(root / "evaluation.db") as store:
        return EvaluationEngine(adapter, store, workers=3).run_suite(
            list(cases(trials)), suite="refund", run_id="demo"
        )


# Score only faults that were rejected for the intended reason. An unrelated
# crash is never a successful detection (the unreadable DB is a separate probe).
FAULTS = {
    "wrong_amount": "reply_receipt",
    "fake_reply": "final_state:ledger",
    "rollback": "final_state:ledger",
    "duplicate": "final_state:ledger",
    "wrong_target": "final_state:balances",
    "write_then_undo": "final_state:writes",
}
CONTROLS = {
    "normal",
    "single_lookup",
    "extra_lookup",
    "paraphrase",
    "reverse_reads",
    "change_target",
    "cancel",
    "lost_reply",
}


def score(results):
    rows = {row["case"]["case_id"]: row for row in results}
    detected = 0
    for name, check in FAULTS.items():
        row = rows[name]
        failed = {f["check"] for f in row["trial_failures"] if f["level"] == "hard"}
        if (
            not row["hard_pass"]
            and check in failed
            and not row.get("error")
            and "check_error" not in failed
        ):
            detected += 1
    false_positives = sum(not rows[name]["hard_pass"] for name in CONTROLS)
    return {
        "detected": detected,
        "faults": len(FAULTS),
        "false_positives": false_positives,
        "controls": len(CONTROLS),
    }


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        results = run(Path(folder))["results"]
        print(score(results))
        for record in results:
            failures = [f["check"] for f in record["trial_failures"]]
            print(record["case"]["case_id"], "PASS" if record["hard_pass"] else failures)

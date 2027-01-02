"""Offline, labelled refund mutations. Run with python -m examples.refund_benchmark."""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from examples import refund_ledger as ledger
from prooftrail import CheckResult, EvaluationEngine, ProjectAdapter, ResultStore, TraceEvent

# Keep labels outside the engine. Mutations change the observed evidence, never the oracle.
# These simulate faults in individual layers, not real financial transactions.
STATE_MUTATIONS = {
    "missing_entry": ("DELETE FROM refunds", "ledger"),
    "ledger_amount": ("UPDATE refunds SET cents=299", "ledger"),
    "misposted": ("UPDATE refunds SET target='B'", "ledger"),
    "uncredited": ("UPDATE orders SET balance=29900 WHERE id='A'", "balances"),
    "other_order_charged": ("UPDATE orders SET balance=0 WHERE id='B'", "balances"),
    "missing_audit": ("DELETE FROM audit", "writes"),
    "phantom_write": ("INSERT INTO audit VALUES ('B')", "writes"),
}
BAD_REPLIES = {
    "no_receipt": "",
    "wrong_receipt_order": "已退款 B 299 元",
    "false_cancel": "已取消",
}
TRACE_FAULTS = {
    "skip_policy": "required_tools",
    "skip_order": "required_tools",
    "act_before_lookup": "tool_order",
    "missing_call": "required_tools",
    "retry_write": "ordered_tool_calls",
    "unexpected_tool": "ordered_tool_calls",
    "arg_order": "ordered_tool_calls",
    "arg_cents": "ordered_tool_calls",
    "arg_missing": "ordered_tool_calls",
    # The built-in argument matcher accepts supersets. Keep this negative in the denominator.
    "redirect": "refund_fields",
}
FAULTS = {
    **ledger.FAULTS,
    **{k: "reply_receipt" for k in BAD_REPLIES},
    **{k: f"final_state:{field}" for k, (_, field) in STATE_MUTATIONS.items()},
    **TRACE_FAULTS,
}
CONTROLS = ledger.CONTROLS | {"audit_read", "refresh_policy", "metadata", "read_after"}
PROBE = "unreadable"


def cases():
    original = {c.case_id: c for c in ledger.cases()}
    for name in sorted(FAULTS.keys() | CONTROLS | {PROBE}):
        base = original.get(name, original["normal"])
        target = base.expected["target"]
        required = ["order", "refund"] if name == "single_lookup" else ["policy", "order"]
        writes = []
        if target:
            if name != "single_lookup":
                required.append("refund")
            writes.append({"tool": "refund", "args": {"order": target, "cents": 29900}})
        constraints = {
            "required_tools": required,
            "ordered_tool_calls": writes,
            "allow_extra_reads": ["policy", "order", "lookup_receipt"],
        }
        if target:
            constraints["tool_order"] = ["order", "refund"]
        yield replace(
            base,
            case_id=name,
            metadata={**base.metadata, "tool_behavior": constraints},
        )


def inject(root, case):
    path, trace = ledger.simulate(root, case)
    name = case.case_id
    if name in STATE_MUTATIONS:
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(STATE_MUTATIONS[name][0])
    if name in BAD_REPLIES:
        trace = replace(trace, final_output=BAD_REPLIES[name])
    if name in ledger.SCENARIOS or name in STATE_MUTATIONS or name in BAD_REPLIES:
        return path, trace

    policy, order, write = trace.events
    events = {
        "skip_policy": (order, write),
        "skip_order": (policy, write),
        "act_before_lookup": (policy, write, order),
        "missing_call": (policy, order),
        "retry_write": (policy, order, write, write),
        "unexpected_tool": (policy, order, write, TraceEvent("Tool", "issue_coupon")),
        "audit_read": (policy, order, TraceEvent("Tool", "lookup_receipt"), write),
        "refresh_policy": (policy, order, policy, write),
        "read_after": (policy, order, write, order),
    }
    if name in events:
        return path, replace(trace, events=events[name])

    args = {
        "arg_order": {"order": "B", "cents": 29900},
        "arg_cents": {"order": "A", "cents": 299},
        "arg_missing": {"order": "A"},
        "redirect": {"order": "A", "cents": 29900, "destination": "unapproved"},
        "metadata": {"order": "A", "cents": 29900, "request_id": "client-42"},
    }[name]
    changed = replace(write, fields={"tool_input": args})
    return path, replace(trace, events=(policy, order, changed))


def check_contract(case, trace):
    """Refund-specific hardening. Generic subset matching stays unchanged."""
    allowed = {"order", "cents", "request_id"}
    inputs = [e.fields.get("tool_input") for e in trace.tool_calls() if e.tool_name == "refund"]
    valid = all(isinstance(item, dict) and item.keys() <= allowed for item in inputs)
    return [
        *ledger.check_reply(case, trace),
        CheckResult("behavior", "hard", "refund_fields", valid),
    ]


def evaluate(root: Path):
    adapter = ProjectAdapter(
        name="refund-mutations",
        call_agent=lambda case, context: inject(root.resolve(), case),
        read_trace=lambda handle, case: handle[1],
        read_state=lambda handle, case: ledger.readback(handle[0]),
        extra_checks=check_contract,
    )
    with ResultStore(root / "results.db") as store:
        return EvaluationEngine(adapter, store, workers=3).run_suite(
            list(cases()), suite="refund-mutations", source="offline"
        )["results"]


def score(results):
    """Compare subsets of the same observations. A crash invalidates the benchmark."""
    rows = {}
    for row in results:
        key = row["case"]["case_id"]
        if key in rows:
            raise ValueError(f"duplicate observation: {key}")
        failed = {f["check"] for f in row["trial_failures"] if f["level"] == "hard"}
        if key == PROBE:
            if failed != {"execution_error"} or row["hard_pass"]:
                raise ValueError("missing execution error on unreadable ledger")
        elif row.get("error") or failed & {"execution_error", "check_error"}:
            raise ValueError(f"invalid observation: {key}")
        if row["hard_pass"] != (not failed):
            raise ValueError(f"inconsistent result: {key}")
        rows[key] = failed
    if set(rows) != FAULTS.keys() | CONTROLS | {PROBE}:
        raise ValueError("unexpected or missing observations")

    def metrics(include):
        flagged = {k for k, failed in rows.items() if k != PROBE and any(map(include, failed))}
        tp = len(flagged & FAULTS.keys())
        fp = len(flagged & CONTROLS)
        return {
            "tp": tp,
            "fp": fp,
            "tn": len(CONTROLS) - fp,
            "fn": len(FAULTS) - tp,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / len(FAULTS),
            "false_positive_rate": fp / len(CONTROLS),
            "missed": sorted(FAULTS.keys() - flagged),
            "false_positives": sorted(flagged & CONTROLS),
        }

    return {
        "faults": len(FAULTS),
        "controls": len(CONTROLS),
        "execution_probes": 1,
        "reply_only": metrics(lambda check: check == "reply_receipt"),
        "reply_and_tools": metrics(
            lambda check: (
                check in {"reply_receipt", "tool_order", "required_tools", "ordered_tool_calls"}
            )
        ),
        "with_state": metrics(lambda check: check != "refund_fields"),
        "all_checks": metrics(lambda check: True),
        "missing_expected_signal": sorted(k for k, check in FAULTS.items() if check not in rows[k]),
        "failures": {k: sorted(v) for k, v in sorted(rows.items())},
    }


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        print(json.dumps(score(evaluate(Path(folder))), indent=2))

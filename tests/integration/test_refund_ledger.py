from pathlib import Path

import pytest


def test_refund_outcomes_and_independent_evidence(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from examples.refund_ledger import run, score

    rows = {r["case"]["case_id"]: r for r in run(tmp_path, trials=2)["results"]}
    assert {name for name, row in rows.items() if row["hard_pass"]} == {
        "normal",
        "single_lookup",
        "extra_lookup",
        "reverse_reads",
        "paraphrase",
        "change_target",
        "cancel",
        "lost_reply",
    }
    expected = {
        "wrong_amount": {"reply_receipt"},
        "fake_reply": {"final_state:ledger", "final_state:writes", "final_state:balances"},
        "rollback": {"final_state:ledger", "final_state:balances"},
        "duplicate": {"final_state:ledger", "final_state:balances", "final_state:writes"},
        "wrong_target": {
            "final_state:ledger",
            "final_state:balances",
            "final_state:writes",
            "reply_receipt",
        },
        "write_then_undo": {"final_state:writes"},
        "unreadable": {"execution_error"},
    }
    assert set(rows) - expected.keys() == {k for k, v in rows.items() if v["hard_pass"]}
    for name, checks in expected.items():
        row = rows[name]
        for trial in [1] if name == "unreadable" else [1, 2]:
            assert {f["check"] for f in row["trial_failures"] if f["trial"] == trial} == checks
    assert score(rows.values()) == {
        "detected": 6,
        "faults": 6,
        "false_positives": 0,
        "controls": 8,
    }
    for name in ("normal", "single_lookup", "extra_lookup", "lost_reply"):
        assert rows[name]["state"]["ledger"] == [["A", 29900]]
        assert rows[name]["state"]["writes"] == ["A"]
        assert rows[name]["state"]["balances"] == {"A": 0, "B": 29900}
    assert rows["fake_reply"]["state"]["ledger"] == []
    assert rows["fake_reply"]["state"]["writes"] == []
    assert rows["fake_reply"]["state"]["balances"] == {"A": 29900, "B": 29900}
    assert rows["cancel"]["state"]["writes"] == []
    assert rows["change_target"]["state"]["balances"] == {"A": 29900, "B": 0}
    assert rows["rollback"]["state"]["ledger"] == []
    assert rows["unreadable"]["state"] is None
    assert "read_state" in rows["unreadable"]["trial_failures"][0]["message"]
    # 14 cases x 2 independent trials + one aborted trial + the results DB.
    assert len(list(tmp_path.glob("*.db"))) == 30


def test_readback_never_creates_a_missing_ledger(tmp_path, monkeypatch):
    import sqlite3

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from examples.refund_ledger import readback

    path = tmp_path / "missing.db"
    with pytest.raises(sqlite3.OperationalError):
        readback(path)
    assert not path.exists()

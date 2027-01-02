from copy import deepcopy
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def benchmark(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
        from examples.refund_benchmark import evaluate, score

    return evaluate(tmp_path_factory.mktemp("refund-benchmark")), score


def test_same_observations_reveal_layer_gaps(benchmark):
    rows, score = benchmark
    report = score(rows)
    assert report["faults"] == 26 and report["controls"] == 12
    assert report["missing_expected_signal"] == []
    for name, tp in (
        ("reply_only", 5),
        ("reply_and_tools", 15),
        ("with_state", 25),
        ("all_checks", 26),
    ):
        metrics = report[name]
        assert (metrics["tp"], metrics["fn"]) == (tp, 26 - tp)
        assert (metrics["tn"], metrics["fp"]) == (12, 0)
        assert metrics["recall"] == tp / 26
    assert report["failures"]["unreadable"] == ["execution_error"]
    assert report["failures"]["fake_reply"] == [
        "final_state:balances",
        "final_state:ledger",
        "final_state:writes",
    ]
    assert report["with_state"]["missed"] == ["redirect"]
    assert report["failures"]["redirect"] == ["refund_fields"]
    assert not report["failures"]["metadata"]


def test_score_does_not_hide_missing_data_or_crashes(benchmark):
    rows, score = benchmark
    with pytest.raises(ValueError, match="missing"):
        score(rows[:-1])
    with pytest.raises(ValueError, match="duplicate"):
        score([*rows, rows[0]])
    broken = deepcopy(rows)
    broken[0]["error"] = "read failed"
    with pytest.raises(ValueError, match="invalid observation"):
        score(broken)


def test_false_positives_and_wrong_reasons_are_visible(benchmark):
    rows, score = benchmark
    changed = deepcopy(rows)
    by_name = {r["case"]["case_id"]: r for r in changed}
    by_name["normal"].update(
        hard_pass=False, trial_failures=[{"level": "hard", "check": "reply_receipt"}]
    )
    by_name["redirect"]["trial_failures"][0]["check"] = "reply_receipt"
    report = score(changed)
    assert report["all_checks"]["false_positives"] == ["normal"]
    assert report["all_checks"]["precision"] == 26 / 27
    assert report["all_checks"]["false_positive_rate"] == 1 / 12
    assert report["missing_expected_signal"] == ["redirect"]


def test_recovery_reopens_db_and_skips_only_committed_work(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts.benchmark_replay import run

    result = run(tmp_path / "replay.db", 4, interrupt=True, delay=0)
    assert result["verified_results"] == 100
    assert result["repeated_committed"] == 0
    assert 40 <= result["persisted_before"] < 100
    assert result["calls_measured"] == 100 - result["persisted_before"]
    assert result["calls_before"] == result["persisted_before"] + result["repeated_uncommitted"]

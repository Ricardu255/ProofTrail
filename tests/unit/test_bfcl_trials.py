import json
from pathlib import Path

import pytest


@pytest.fixture
def rounds(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    paths = [tmp_path / "one", tmp_path / "two"]
    for i, path in enumerate(paths):
        for v in ["baseline", "strict"]:
            directory = path / v
            directory.mkdir(parents=True)
            meta = {
                "variant": v,
                "model": "stub",
                "provider": "local",
                "effort": "low",
                "system_prompt": v,
                "run": {"run_id": f"{v}-{i}", "dataset_digest": "abc", "case_count": 3},
            }
            (directory / "summary.json").write_text(json.dumps(meta), encoding="utf8")
            passed = (True, bool(i), False) if v == "baseline" else (bool(i), True, False)
            rows = [
                json.dumps(
                    {
                        "case_id": str(j),
                        "hard_pass": flag,
                        "error": None,
                        "tool_calls": [{"name": "get", "input": {"id": i if j == 0 else j}}],
                    }
                )
                for j, flag in enumerate(passed)
            ]
            (directory / "cases.jsonl").write_text(
                "\n".join(rows if i else rows[::-1]), encoding="utf8"
            )
    return paths


def test_same_means_can_hide_different_unstable_cases(rounds):
    from scripts.compare_bfcl_trials import compare

    report = compare(rounds)
    assert report["cases"] == 3
    assert report["mean_pass_delta"] == 0
    assert (
        report["baseline"]
        == report["strict"]
        == {
            "per_round_passed": [1, 2],
            "passed_calls": 3,
            "passed_any": 2,
            "passed_all": 1,
            "mixed": 1,
            "within_variant_call_changes": 1,
        }
    )
    assert report["all_pass_comparison"] == {
        "regressions": ["0"],
        "improvements": ["1"],
        "mcnemar_p": 1.0,
    }


@pytest.mark.parametrize(
    "defect",
    [
        "reused",
        "digest",
        "prompt",
        "error",
        "duplicate",
        "missing",
        "new_id",
        "check_error",
        "partial",
    ],
)
def test_refuse_invalid_comparisons(rounds, defect):
    from scripts.compare_bfcl_trials import compare

    folder = rounds[1] / "strict"
    path = folder / "summary.json"
    meta = json.loads(path.read_text(encoding="utf8"))
    rows = [json.loads(s) for s in (folder / "cases.jsonl").read_text(encoding="utf8").splitlines()]
    if defect == "reused":
        rounds[1] = rounds[0]
    elif defect == "digest":
        meta["run"]["dataset_digest"] = "xyz"
    elif defect == "prompt":
        meta["system_prompt"] = "changed"
    elif defect == "error":
        rows[0]["error"] = "provider failure"
    elif defect == "check_error":
        rows[0]["failed_checks"] = ["check_error"]
    elif defect == "partial":
        meta["run"]["planned_case_count"] = 4
    elif defect == "duplicate":
        rows[0] = rows[1]
    elif defect == "missing":
        rows.pop()
    elif defect == "new_id":
        rows[0]["case_id"] = "other"
    path.write_text(json.dumps(meta), encoding="utf8")
    (folder / "cases.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf8")
    with pytest.raises(ValueError):
        compare(rounds)

import json
from pathlib import Path

from prooftrail.cli import main

ROOT = Path(__file__).resolve().parents[2]


def _run_args(tmp_path, run_id="cli-run-1"):
    return [
        "run",
        "--adapter",
        str(ROOT / "examples" / "adapters" / "replay_adapter.py"),
        "--cases",
        str(ROOT / "examples" / "cases" / "smoke.json"),
        "--source",
        "offline",
        "--db",
        str(tmp_path / "eval.db"),
        "--output",
        str(tmp_path / "runs"),
        "--workers",
        "2",
        "--run-id",
        run_id,
    ]


def test_cli_run_writes_results_and_markdown(tmp_path, capsys):
    code = main(_run_args(tmp_path))
    assert code == 0
    out_dir = tmp_path / "runs" / "cli-run-1"
    results_path = out_dir / "results.json"
    report_path = out_dir / "report.md"
    assert results_path.exists()
    assert report_path.exists()
    document = json.loads(results_path.read_text(encoding="utf-8"))
    assert document["status"] == "passed"
    assert document["summary"]["task_success_rate"] == 1.0
    report = report_path.read_text(encoding="utf-8")
    assert "Headline metrics" in report
    assert "Task success rate" in report
    assert "pass@2" in report
    assert "Dimension breakdown" in report
    printed = capsys.readouterr().out
    assert "status=passed" in printed


def test_cli_run_returns_one_for_failing_suite(tmp_path):
    cases_path = tmp_path / "failing.jsonl"
    cases_path.write_text(
        json.dumps(
            {
                "id": "fail-001",
                "input": "x",
                "expected": {"keyword": "Q4"},
                "metadata": {"trace": [], "final_answer": "nothing useful"},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    code = main(
        [
            "run",
            "--adapter",
            str(ROOT / "examples" / "adapters" / "replay_adapter.py"),
            "--cases",
            str(cases_path),
            "--db",
            str(tmp_path / "eval.db"),
            "--output",
            str(tmp_path / "runs"),
            "--source",
            "offline",
        ]
    )
    assert code == 1


def test_cli_compare_identical_and_regressed(tmp_path):
    assert main(_run_args(tmp_path, "base")) == 0
    assert main(_run_args(tmp_path, "cand")) == 0
    base_path = tmp_path / "runs" / "base" / "results.json"
    cand_path = tmp_path / "runs" / "cand" / "results.json"

    assert main(["compare", "--baseline", str(base_path), "--candidate", str(cand_path)]) == 0

    candidate = json.loads(cand_path.read_text(encoding="utf-8"))
    candidate["results"][0]["hard_pass"] = False
    regressed = tmp_path / "regressed.json"
    regressed.write_text(json.dumps(candidate, ensure_ascii=False), encoding="utf-8")
    out_md = tmp_path / "compare.md"
    code = main(
        [
            "compare",
            "--baseline",
            str(base_path),
            "--candidate",
            str(regressed),
            "--output",
            str(out_md),
        ]
    )
    assert code == 1
    assert "Verdict: **regressed**" in out_md.read_text(encoding="utf-8")

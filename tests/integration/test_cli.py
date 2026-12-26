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
    html_path = out_dir / "report.html"
    assert results_path.exists()
    assert report_path.exists()
    assert html_path.exists()
    document = json.loads(results_path.read_text(encoding="utf-8"))
    assert document["status"] == "passed"
    assert document["summary"]["task_success_rate"] == 1.0
    assert (out_dir / "review_queue.jsonl").exists()
    report = report_path.read_text(encoding="utf-8")
    assert "Headline metrics" in report
    assert "Task success rate" in report
    assert "多次采样（2 次）" in report
    assert "至少一次通过" in report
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

    assert (
        main(
            [
                "compare",
                "--baseline",
                str(base_path),
                "--candidate",
                str(cand_path),
                "--require-same-dataset",
            ]
        )
        == 0
    )
    other_dataset = json.loads(cand_path.read_text(encoding="utf-8"))
    other_dataset["run"]["dataset_digest"] = "different-dataset-digest"
    other_path = tmp_path / "other-dataset.json"
    other_path.write_text(json.dumps(other_dataset, ensure_ascii=False), encoding="utf-8")
    assert main(["compare", "--baseline", str(base_path), "--candidate", str(other_path)]) == 0
    assert (
        main(
            [
                "compare",
                "--baseline",
                str(base_path),
                "--candidate",
                str(other_path),
                "--require-same-dataset",
            ]
        )
        == 2
    )


def test_cli_run_with_policy_and_review_queue(tmp_path):
    args = _run_args(tmp_path, "policy-run") + [
        "--policy",
        str(ROOT / "examples" / "policy.json"),
        "--pricing",
        str(ROOT / "examples" / "pricing.json"),
    ]
    assert main(args) == 0
    out_dir = tmp_path / "runs" / "policy-run"
    document = json.loads((out_dir / "results.json").read_text(encoding="utf-8"))
    assert document["policy_gate"]["status"] == "passed"
    report = (out_dir / "report.md").read_text(encoding="utf-8")
    assert "## Policy gate" in report
    assert "**passed** (10/10)" in report
    assert "| min_task_success_rate | PASS |" in report
    html = (out_dir / "report.html").read_text(encoding="utf-8")
    assert "策略门禁" in html
    assert "核心指标" in html
    assert "用例明细" in html
    assert "sales-001" in html
    assert "多次采样（2 次）" in html
    assert "pass^2" not in html
    queue_path = out_dir / "review_queue.jsonl"
    assert queue_path.exists()
    rows = [json.loads(line) for line in queue_path.read_text(encoding="utf-8").splitlines() if line]
    assert [row["case_id"] for row in rows] == ["sales-003"]
    assert rows[0]["auto_result"] == "review_candidate"
    assert rows[0]["human_decision"] == ""


def test_cli_gate_command(tmp_path):
    assert (
        main(
            _run_args(tmp_path, "gate-run")
            + ["--pricing", str(ROOT / "examples" / "pricing.json")]
        )
        == 0
    )
    results_path = tmp_path / "runs" / "gate-run" / "results.json"

    assert (
        main(
            [
                "gate",
                "--results",
                str(results_path),
                "--policy",
                str(ROOT / "examples" / "policy.json"),
            ]
        )
        == 0
    )

    strict = tmp_path / "strict-policy.json"
    strict.write_text(json.dumps({"min_cases": 100}), encoding="utf-8")
    out_json = tmp_path / "gate.json"
    code = main(
        [
            "gate",
            "--results",
            str(results_path),
            "--policy",
            str(strict),
            "--output",
            str(out_json),
        ]
    )
    assert code == 1
    assert json.loads(out_json.read_text(encoding="utf-8"))["status"] == "failed"

    assert (
        main(
            [
                "gate",
                "--results",
                str(results_path),
                "--policy",
                str(ROOT / "examples" / "policy-regression.json"),
                "--baseline",
                str(results_path),
            ]
        )
        == 0
    )

    empty_baseline = tmp_path / "empty-baseline.json"
    empty_baseline.write_text("{}", encoding="utf-8")
    assert main([
        "gate", "--results", str(results_path), "--policy",
        str(ROOT / "examples" / "policy-regression.json"), "--baseline", str(empty_baseline),
    ]) == 1

    regressed_path = tmp_path / "gate-regressed.json"
    regressed = json.loads(results_path.read_text(encoding="utf-8"))
    regressed["results"][0]["hard_pass"] = False
    regressed_path.write_text(json.dumps(regressed, ensure_ascii=False), encoding="utf-8")
    assert (
        main(
            [
                "gate",
                "--results",
                str(regressed_path),
                "--policy",
                str(ROOT / "examples" / "policy-regression.json"),
                "--baseline",
                str(results_path),
            ]
        )
        == 1
    )
    assert (
        main(
            [
                "gate",
                "--results",
                str(results_path),
                "--policy",
                str(ROOT / "examples" / "policy-regression.json"),
            ]
        )
        == 2
    )


def test_cli_release_example_suites(tmp_path):
    code = main(
        [
            "release",
            "--adapter",
            str(ROOT / "examples" / "adapters" / "replay_adapter.py"),
            "--regression",
            str(ROOT / "examples" / "cases" / "regression.json"),
            "--smoke",
            str(ROOT / "examples" / "cases" / "smoke.json"),
            "--full",
            str(ROOT / "examples" / "cases" / "full.json"),
            "--source",
            "offline",
            "--db",
            str(tmp_path / "eval.db"),
            "--output",
            str(tmp_path / "runs"),
            "--release-id",
            "example-release",
            "--workers",
            "2",
        ]
    )
    assert code == 0
    release = json.loads(
        (tmp_path / "runs" / "example-release" / "release.json").read_text(encoding="utf-8")
    )
    assert release["status"] == "passed"
    assert [stage["suite"] for stage in release["stages"]] == ["regression", "smoke", "full"]
    assert [stage["case_count"] for stage in release["stages"]] == [4, 9, 15]


def test_cli_validate_command(tmp_path, capsys):
    code = main(["validate", "--cases", str(ROOT / "examples" / "cases" / "smoke.json")])
    assert code == 0
    assert "OK: 9 case(s), suite=smoke" in capsys.readouterr().out

    invalid = tmp_path / "invalid.jsonl"
    invalid.write_text(
        json.dumps(
            {
                "id": "bad-1",
                "input": "x",
                "metadata": {"tool_behavior": {"required_tool": ["search"]}},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    code = main(["validate", "--cases", str(invalid)])
    assert code == 1
    assert "unknown tool_behavior" in capsys.readouterr().err

    assert main(["validate", "--cases", str(tmp_path / "missing.json")]) == 2


def test_cli_inline_tasks_with_agent_and_open(tmp_path, capsys, monkeypatch):
    opened = []
    monkeypatch.setattr("prooftrail.cli.webbrowser.open", lambda uri: opened.append(uri))
    agent = str(ROOT / "examples" / "agents" / "simple_agent.py") + ":respond"
    code = main(
        [
            "run",
            "--agent",
            agent,
            "--task",
            "介绍一下你自己",
            "--expect",
            "助手",
            "--task",
            "帮我订机票",
            "--expect",
            "无法",
            "--db",
            str(tmp_path / "eval.db"),
            "--output",
            str(tmp_path / "runs"),
            "--run-id",
            "inline-run",
            "--open",
        ]
    )
    assert code == 1
    out = capsys.readouterr().out
    assert "cases=2" in out
    assert "task_success=50.0%" in out
    assert len(opened) == 1
    assert opened[0].startswith("file://")
    assert opened[0].endswith("/report.html")

    document = json.loads(
        (tmp_path / "runs" / "inline-run" / "results.json").read_text(encoding="utf-8")
    )
    assert document["suite"] == "adhoc"
    assert [r["case"]["case_id"] for r in document["results"]] == ["inline-001", "inline-002"]
    assert document["results"][0]["expected"] == {"keyword": "助手"}

    base_args = [
        "--agent",
        agent,
        "--db",
        str(tmp_path / "eval.db"),
        "--output",
        str(tmp_path / "runs"),
    ]
    assert main(["run", *base_args]) == 2
    assert main(["run", *base_args, "--task", "a", "--expect", "x", "--expect", "y"]) == 2
    assert main(["run", *base_args, "--expect", "x"]) == 2
    assert (
        main(
            [
                "run",
                *base_args,
                "--cases",
                str(ROOT / "examples" / "cases" / "minimal.jsonl"),
                "--task",
                "a",
            ]
        )
        == 2
    )


def test_cli_run_with_simple_agent_option(tmp_path, capsys):
    db = tmp_path / "eval.db"
    code = main(
        [
            "run",
            "--agent",
            str(ROOT / "examples" / "agents" / "simple_agent.py") + ":respond",
            "--cases",
            str(ROOT / "examples" / "cases" / "minimal.jsonl"),
            "--db",
            str(db),
            "--output",
            str(tmp_path / "runs"),
            "--run-id",
            "simple-agent-run",
            "--source",
            "online",
        ]
    )
    assert code == 1  # second case fails the keyword gate
    out = capsys.readouterr().out
    assert "task_success=50.0%" in out
    document = json.loads(
        (tmp_path / "runs" / "simple-agent-run" / "results.json").read_text(encoding="utf-8")
    )
    assert document["case_count"] == 2
    assert document["summary"]["task_success_rate"] == 0.5

    bad = main(
        [
            "run",
            "--agent",
            "bad-format",
            "--cases",
            str(ROOT / "examples" / "cases" / "minimal.jsonl"),
            "--db",
            str(db),
            "--output",
            str(tmp_path / "runs"),
        ]
    )
    assert bad == 2
    assert "adapter error" in capsys.readouterr().err


def test_cli_resume_requires_explicit_run_id_and_identity(tmp_path, capsys):
    assert main(_run_args(tmp_path) + ["--resume"]) == 2
    assert "--resume requires --run-id" in capsys.readouterr().err
    assert main(_run_args(tmp_path) + ["--resume", "--run-id", "r1"]) == 2
    assert "--resume requires --run-identity" in capsys.readouterr().err


def test_cli_review_and_export(tmp_path):
    failing_path = tmp_path / "failing.jsonl"
    failing_path.write_text(
        json.dumps(
            {
                "id": "fail-001",
                "scenario": "normal",
                "input": "x",
                "expected": {"keyword": "Q4"},
                "metadata": {"trace": [], "final_answer": "nothing useful"},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    db = tmp_path / "eval.db"
    assert (
        main(
            [
                "run",
                "--adapter",
                str(ROOT / "examples" / "adapters" / "replay_adapter.py"),
                "--cases",
                str(failing_path),
                "--db",
                str(db),
                "--output",
                str(tmp_path / "runs"),
                "--source",
                "offline",
                "--run-id",
                "rev-run",
            ]
        )
        == 1
    )
    assert (
        main(
            [
                "review",
                "--db",
                str(db),
                "--run-id",
                "rev-run",
                "--case-id",
                "fail-001",
                "--decision",
                "confirmed_badcase",
                "--conclusion",
                "missing required keyword",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "review",
                "--db",
                str(db),
                "--run-id",
                "rev-run",
                "--case-id",
                "missing-case",
                "--decision",
                "confirmed_badcase",
                "--conclusion",
                "x",
            ]
        )
        == 2
    )
    regression_out = tmp_path / "regression.jsonl"
    assert (
        main(
            [
                "export",
                "--db",
                str(db),
                "--run-id",
                "rev-run",
                "--kind",
                "regression",
                "--output",
                str(regression_out),
            ]
        )
        == 0
    )
    rows = [
        json.loads(line)
        for line in regression_out.read_text(encoding="utf-8").splitlines()
        if line
    ]
    assert len(rows) == 1
    assert rows[0]["id"] == "fail-001"
    assert rows[0]["metadata"]["review_conclusion"] == "missing required keyword"

    assert main(_run_args(tmp_path, "good-run")) == 0
    assert (
        main(
            [
                "review",
                "--db",
                str(tmp_path / "eval.db"),
                "--run-id",
                "good-run",
                "--case-id",
                "chat-001",
                "--decision",
                "confirmed_good",
                "--conclusion",
                "answer is accurate",
            ]
        )
        == 0
    )
    few_shot_out = tmp_path / "few_shot.jsonl"
    assert (
        main(
            [
                "export",
                "--db",
                str(tmp_path / "eval.db"),
                "--run-id",
                "good-run",
                "--kind",
                "few_shot",
                "--output",
                str(few_shot_out),
            ]
        )
        == 0
    )
    few_shot_rows = [
        json.loads(line)
        for line in few_shot_out.read_text(encoding="utf-8").splitlines()
        if line
    ]
    assert len(few_shot_rows) == 1
    assert few_shot_rows[0]["case_id"] == "chat-001"
    assert "助手" in few_shot_rows[0]["preferred_output"]


def test_cli_runs_list_and_report(tmp_path, capsys):
    db = tmp_path / "eval.db"
    assert main(_run_args(tmp_path, "hist-run")) == 0
    capsys.readouterr()

    assert main(["runs", "list", "--db", str(db)]) == 0
    listed = capsys.readouterr().out
    assert "hist-run" in listed
    assert "passed" in listed

    assert main(["runs", "list", "--db", str(db), "--json"]) == 0
    runs = json.loads(capsys.readouterr().out)
    assert len(runs) == 1
    assert runs[0]["run_id"] == "hist-run"
    assert runs[0]["case_count"] == 9
    assert runs[0]["hard_failures"] == 0

    rerender_dir = tmp_path / "rerender"
    assert (
        main(
            [
                "report",
                "--db",
                str(db),
                "--run-id",
                "hist-run",
                "--output",
                str(rerender_dir),
            ]
        )
        == 0
    )
    capsys.readouterr()
    out_dir = rerender_dir / "hist-run"
    assert (out_dir / "results.json").exists()
    assert (out_dir / "report.md").exists()
    assert (out_dir / "report.html").exists()
    assert (out_dir / "review_queue.jsonl").exists()
    document = json.loads((out_dir / "results.json").read_text(encoding="utf-8"))
    assert document["status"] == "passed"
    assert document["summary"]["task_success_rate"] == 1.0
    assert document["run"]["framework_version"] == "0.1.0"
    assert (
        main(
            [
                "report",
                "--db",
                str(db),
                "--run-id",
                "missing",
                "--output",
                str(rerender_dir),
            ]
        )
        == 2
    )


def test_cli_review_stats(tmp_path, capsys):
    db = tmp_path / "eval.db"
    assert main(_run_args(tmp_path, "stats-run")) == 0
    assert (
        main(
            [
                "review",
                "--db",
                str(db),
                "--run-id",
                "stats-run",
                "--case-id",
                "chat-001",
                "--decision",
                "confirmed_good",
                "--conclusion",
                "accurate",
            ]
        )
        == 0
    )
    stats_path = tmp_path / "stats.json"
    code = main(
        [
            "review-stats",
            "--db",
            str(db),
            "--run-id",
            "stats-run",
            "--output",
            str(stats_path),
        ]
    )
    assert code == 0
    assert "Review Stats — stats-run" in capsys.readouterr().out
    stats = json.loads(stats_path.read_text(encoding="utf-8"))
    assert stats["reviewed_cases"] == 1
    assert stats["unreviewed_cases"] == 8
    assert stats["confusion"]["true_negative"] == 1
    assert stats["agreement_rate"] == 1.0
    assert (
        main(["review-stats", "--db", str(db), "--run-id", "missing"]) == 2
    )


def test_cli_export_eval_ragas_and_deepeval(tmp_path):
    assert main(_run_args(tmp_path, "export-eval-run")) == 0
    results = tmp_path / "runs" / "export-eval-run" / "results.json"
    ragas_out = tmp_path / "ragas.jsonl"
    assert main(
        [
            "export-eval",
            "--results",
            str(results),
            "--format",
            "ragas",
            "--output",
            str(ragas_out),
        ]
    ) == 0
    ragas_rows = [json.loads(line) for line in ragas_out.read_text(encoding="utf-8").splitlines()]
    assert len(ragas_rows) == 9
    assert "user_input" in ragas_rows[0] and "response" in ragas_rows[0]

    deepeval_out = tmp_path / "deepeval.jsonl"
    assert main(
        [
            "export-eval",
            "--results",
            str(results),
            "--format",
            "deepeval",
            "--output",
            str(deepeval_out),
        ]
    ) == 0
    deepeval_rows = [
        json.loads(line) for line in deepeval_out.read_text(encoding="utf-8").splitlines()
    ]
    assert len(deepeval_rows) == 9
    assert {"input", "actual_output", "expected_output", "retrieval_context"} <= set(
        deepeval_rows[0]
    )

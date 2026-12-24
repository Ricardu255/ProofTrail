#!/usr/bin/env python3
"""Run the offline support-agent case study end to end.

Four ProofTrail runs are executed in fresh subprocesses (so the flaky agent's
in-process call counters reset), then compared and gated. The small evidence
files are written to ``examples/case_study/results/``:

- ``comparison.md``           baseline v1 -> regressed v2
- ``gate.md``                 policy gate on v2 (expected to fail)
- ``stability-comparison.md`` 3-trial baseline vs flaky agent
- ``summary.json``            machine-readable numbers used in docs and tests

Full per-run artifacts (results.json, report.html, ...) live under
``.prooftrail/case-study/`` and are gitignored.

Usage:
    python scripts/run_case_study.py
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CASE_DIR = ROOT / "examples" / "case_study"
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from prooftrail.metrics import compare_documents  # noqa: E402
from prooftrail.policy import evaluate_policy  # noqa: E402


def _run_cli(
    args: list[str], *, allowed: set[int], env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        [sys.executable, "-m", "prooftrail", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode not in allowed:
        raise SystemExit(
            f"prooftrail {' '.join(args)} exited with {proc.returncode} "
            f"(allowed: {sorted(allowed)})\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        )
    return proc


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _trial_stats(document: dict[str, Any]) -> dict[str, Any]:
    summary = document["summary"]
    pass_rows = summary.get("pass_at_k") or []
    row_k3 = next((row for row in pass_rows if row.get("k") == 3), None)
    return {
        "status": document["status"],
        "task_success_rate": summary["task_success_rate"],
        "task_success_ci95": summary["task_success_ci95"],
        "hard_failures": document["hard_failures"],
        "pass_at_k_3": row_k3["pass_at_k"] if row_k3 else None,
        "pass_all_at_k_3": row_k3["pass_all_at_k"] if row_k3 else None,
        "trial_agreement_rate": (summary.get("reliability") or {}).get("trial_agreement_rate"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the offline support-agent case study")
    parser.add_argument(
        "--runs-dir",
        type=Path,
        default=ROOT / ".prooftrail" / "case-study",
        help="scratch directory for the SQLite database and full run artifacts",
    )
    parser.add_argument(
        "--results-dir",
        type=Path,
        default=CASE_DIR / "results",
        help="directory for committed evidence files (comparison/gate/summary)",
    )
    args = parser.parse_args()

    runs_dir = args.runs_dir.resolve()
    results_dir = args.results_dir.resolve()
    protected = {ROOT, Path.home().resolve(), Path.cwd().resolve(), Path(runs_dir.anchor)}
    if runs_dir in protected or runs_dir in ROOT.parents:
        raise SystemExit(f"refusing unsafe --runs-dir: {runs_dir}")
    runs_dir.mkdir(parents=True, exist_ok=True)
    for stale in (
        runs_dir / "runs",
        runs_dir / "evaluation.db",
        runs_dir / "evaluation.db-wal",
        runs_dir / "evaluation.db-shm",
    ):
        if stale.is_dir():
            shutil.rmtree(stale)
        elif stale.exists():
            stale.unlink()
    results_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    existing_pythonpath = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(ROOT / "src") + (
        os.pathsep + existing_pythonpath if existing_pythonpath else ""
    )

    db = runs_dir / "evaluation.db"
    out = runs_dir / "runs"
    adapters = CASE_DIR / "adapters"

    def run_suite(
        adapter: str, cases: str, suite: str, run_id: str, workers: int, allowed: set[int]
    ) -> None:
        _run_cli(
            [
                "run",
                "--adapter",
                str(adapters / adapter),
                "--cases",
                str(CASE_DIR / cases),
                "--source",
                "offline",
                "--suite",
                suite,
                "--workers",
                str(workers),
                "--run-id",
                run_id,
                "--db",
                str(db),
                "--output",
                str(out),
            ],
            allowed=allowed,
            env=env,
        )

    # 1) baseline vs regressed candidate on the 21-case main suite
    run_suite("support_v1.py", "cases.json", "support_cases", "case-study-v1", 2, {0})
    run_suite("support_v2.py", "cases.json", "support_cases", "case-study-v2", 2, {1})
    _run_cli(
        [
            "compare",
            "--baseline",
            str(out / "case-study-v1" / "results.json"),
            "--candidate",
            str(out / "case-study-v2" / "results.json"),
            "--require-same-dataset",
            "--output",
            str(results_dir / "comparison.md"),
        ],
        allowed={1},
        env=env,
    )
    _run_cli(
        [
            "gate",
            "--results",
            str(out / "case-study-v2" / "results.json"),
            "--policy",
            str(CASE_DIR / "policy.json"),
            "--baseline",
            str(out / "case-study-v1" / "results.json"),
            "--require-same-dataset",
            "--output",
            str(results_dir / "gate.md"),
        ],
        allowed={1},
        env=env,
    )

    # 2) 3-trial stability: deterministic baseline vs flaky agent
    run_suite("support_v1.py", "stability_cases.json", "stability_cases", "stability-baseline", 1, {0})
    run_suite("support_flaky.py", "stability_cases.json", "stability_cases", "stability-flaky", 1, {1})
    _run_cli(
        [
            "compare",
            "--baseline",
            str(out / "stability-baseline" / "results.json"),
            "--candidate",
            str(out / "stability-flaky" / "results.json"),
            "--require-same-dataset",
            "--output",
            str(results_dir / "stability-comparison.md"),
        ],
        allowed={1},
        env=env,
    )

    # 3) machine-readable summary for docs, tests and interview prep
    v1 = _load(out / "case-study-v1" / "results.json")
    v2 = _load(out / "case-study-v2" / "results.json")
    comparison = compare_documents(v1, v2)
    policy = json.loads((CASE_DIR / "policy.json").read_text(encoding="utf-8"))
    gate = evaluate_policy(v2, policy, v1)
    stab_baseline = _load(out / "stability-baseline" / "results.json")
    stab_flaky = _load(out / "stability-flaky" / "results.json")
    stab_comparison = compare_documents(stab_baseline, stab_flaky)

    statistics = comparison["statistics"]
    regressed_cases = [
        {
            "case_id": diff["case_id"],
            "new_failed_checks": diff["new_failed_checks"],
            "output_changed": diff["output_changed"],
            "tools_changed": diff["tools_changed"],
        }
        for diff in comparison["case_diffs"]
        if diff["direction"] == "regressed"
    ]
    stability = stab_comparison["reliability"]
    summary = {
        "generated_by": "scripts/run_case_study.py",
        "main_suite": {
            "cases": v1["case_count"],
            "scenarios": sorted(v1["summary"]["scenarios"]),
            "baseline_v1": _trial_stats(v1),
            "candidate_v2": _trial_stats(v2),
            "comparison": {
                "verdict": comparison["verdict"],
                "dataset_match": comparison["dataset"]["match"],
                "paired_cases": statistics["paired_cases"],
                "delta": statistics["delta"],
                "ci95": statistics["ci95"],
                "p_value": statistics["p_value"],
                "significant": statistics["significant"],
                "improvements": statistics["improvements"],
                "regressions": statistics["regressions"],
                "regressed_cases": regressed_cases,
            },
            "policy_gate_v2": {
                "status": gate["status"],
                "passed": gate["passed"],
                "total": gate["total"],
                "failed_checks": [check["name"] for check in gate["checks"] if not check["passed"]],
            },
        },
        "stability": {
            "cases": stab_baseline["case_count"],
            "trials_per_case": 3,
            "baseline": _trial_stats(stab_baseline),
            "flaky": _trial_stats(stab_flaky),
            "verdict": stab_comparison["verdict"],
            "new_flaky_cases": stability["new_flaky_cases"],
            "flaky_outcomes": stability["flaky_outcomes"]["candidate"],
            "trial_agreement_delta": stability["trial_agreement_delta"],
            "pass_at_k_comparison": stability["pass_at_k"],
        },
    }
    (results_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    main = summary["main_suite"]
    print(
        f"main suite: v1 task_success={main['baseline_v1']['task_success_rate']:.1%} "
        f"-> v2 {main['candidate_v2']['task_success_rate']:.1%}, verdict={main['comparison']['verdict']}, "
        f"delta={main['comparison']['delta']:+.2%}, p={main['comparison']['p_value']}"
    )
    print(
        f"policy gate on v2: {main['policy_gate_v2']['status']} "
        f"({main['policy_gate_v2']['passed']}/{main['policy_gate_v2']['total']})"
    )
    stab = summary["stability"]
    print(
        f"stability: pass@3={stab['flaky']['pass_at_k_3']} pass_all@3={stab['flaky']['pass_all_at_k_3']} "
        f"new_flaky_cases={len(stab['new_flaky_cases'])}"
    )
    print(f"evidence written to {results_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

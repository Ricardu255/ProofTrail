"""Pair complete BFCL runs by task, keeping repeated calls to one task together."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from prooftrail.metrics import mcnemar_exact_p, paired_bootstrap_ci  # noqa: E402

VARIANTS = ("baseline", "strict")


def read_runs(directories):
    """Read the two variant subfolders written by run_bfcl_benchmark.py for each round."""
    runs = {name: [] for name in VARIANTS}
    seen = set()
    prompts = {}
    identity = None
    ids = None
    for directory in directories:
        for variant in VARIANTS:
            folder = directory / variant
            meta = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
            run = meta["run"]
            if not run["run_id"] or run["run_id"] in seen or meta["variant"] != variant:
                raise ValueError(f"repeated run or incorrect variant in {folder}")
            seen.add(run["run_id"])
            spec = (
                run["dataset_digest"],
                meta["provider"],
                meta["model"],
                meta["effort"],
                meta.get("base_url") or "default",
            )
            if not all(spec) or (identity is not None and identity != spec):
                raise ValueError("dataset or model configuration changed")
            identity = spec
            if prompts.setdefault(variant, meta["system_prompt"]) != meta["system_prompt"]:
                raise ValueError(f"prompt changed across rounds for {variant}")
            rows = {}
            with (folder / "cases.jsonl").open(encoding="utf8") as f:
                for line in f:
                    row = json.loads(line)
                    key = row["case_id"]
                    if (
                        not isinstance(key, str)
                        or not key.strip()
                        or key in rows
                        or row["error"] is not None
                        or type(row["hard_pass"]) is not bool
                        or {"execution_error", "check_error"}.intersection(
                            row.get("failed_checks", [])
                        )
                    ):
                        raise ValueError(f"invalid, duplicate or errored result: {key}")
                    # Ignore elapsed time, token counts and key ordering in the JSON.
                    calls = row["tool_calls"]
                    if not isinstance(calls, list):
                        raise ValueError(f"invalid tool calls: {key}")
                    signature = json.dumps(
                        [(call["name"], call["input"]) for call in calls], sort_keys=True
                    )
                    rows[key] = (row["hard_pass"], signature)
            if (
                not rows
                or len(rows) != run["case_count"]
                or len(rows) != run.get("planned_case_count", len(rows))
                or (ids is not None and ids != rows.keys())
            ):
                raise ValueError("incomplete or unmatched case IDs")
            ids = set(rows)
            runs[variant].append(rows)
    if len(seen) < 4:
        raise ValueError("supply at least two distinct rounds")
    return runs


def compare(directories):
    runs = read_runs(directories)
    ids = sorted(runs["baseline"][0])
    k = len(runs["baseline"])
    counts = {
        v: [sum(rows[key][0] for rows in rounds) for key in ids] for v, rounds in runs.items()
    }
    result = {"cases": len(ids), "rounds": k}
    for name, values in counts.items():
        result[name] = {
            "per_round_passed": [sum(flag for flag, _ in row.values()) for row in runs[name]],
            "passed_calls": sum(values),
            "passed_any": sum(n > 0 for n in values),
            "passed_all": values.count(k),
            "mixed": sum(0 < n < k for n in values),
            "within_variant_call_changes": sum(
                len({rows[key][1] for rows in runs[name]}) > 1 for key in ids
            ),
        }
    a, b = counts["baseline"], counts["strict"]
    worse = [key for key, x, y in zip(ids, a, b, strict=True) if x == k and y < k]
    better = [key for key, x, y in zip(ids, a, b, strict=True) if x < k and y == k]
    result["all_pass_comparison"] = {
        "regressions": worse,
        "improvements": better,
        "mcnemar_p": mcnemar_exact_p(len(worse), len(better)),
    }
    # Resample questions, never individual model calls.
    result["mean_pass_delta"] = (sum(b) - sum(a)) / (len(ids) * k)
    result["paired_bootstrap_95"] = paired_bootstrap_ci([x / k for x in a], [y / k for y in b])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rounds", nargs="+", type=Path)
    print(json.dumps(compare(parser.parse_args().rounds), indent=2))

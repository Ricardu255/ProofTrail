"""Build ProofTrail cases from BFCL raw task/answer files.

Default raw files are downloaded from the BFCL (Gorilla) repository via GitHub API
(``Accept: application/vnd.github.raw``), first 100 ``simple_python`` tasks.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from prooftrail.bfcl import build_bfcl_cases  # noqa: E402
from prooftrail.models import to_jsonable  # noqa: E402

RAW_BASE = (
    "https://api.github.com/repos/ShishirPatil/gorilla/contents/"
    "berkeley-function-call-leaderboard/bfcl_eval/data"
)
DEFAULT_TASKS_URL = f"{RAW_BASE}/BFCL_v4_simple_python.json"
DEFAULT_ANSWERS_URL = f"{RAW_BASE}/possible_answer/BFCL_v4_simple_python.json"


def _fetch_jsonl(url: str, path: Path | None) -> list[dict]:
    if path is not None:
        text = path.read_text(encoding="utf-8")
    else:
        request = urllib.request.Request(url, headers={"Accept": "application/vnd.github.raw"})
        with urllib.request.urlopen(request, timeout=60) as response:
            text = response.read().decode("utf-8")
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"{path or url}:{number}: invalid JSON") from error
        if not isinstance(row, dict):
            raise ValueError(f"{path or url}:{number}: expected a JSON object")
        rows.append(row)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Build BFCL subset cases")
    parser.add_argument("--tasks-file", type=Path, default=None)
    parser.add_argument("--answers-file", type=Path, default=None)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "benchmarks" / "bfcl" / "cases_100.jsonl",
    )
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    try:
        tasks = _fetch_jsonl(DEFAULT_TASKS_URL, args.tasks_file)
        if not tasks:
            parser.error("empty BFCL task file")
        answers = {}
        for row in _fetch_jsonl(DEFAULT_ANSWERS_URL, args.answers_file):
            key = str(row.get("id") or "")
            if not key.strip() or key in answers:
                parser.error(f"missing or duplicate BFCL answer id: {key!r}")
            answers[key] = row.get("ground_truth")
        cases = build_bfcl_cases(tasks, answers, limit=args.limit)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        for case in cases:
            handle.write(json.dumps(to_jsonable(case), ensure_ascii=False) + "\n")
    print(f"wrote {len(cases)} cases -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

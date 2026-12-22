"""SQLite result store with WAL mode, run manifest validation and append-only resume."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any

from .locking import exclusive_file_lock
from .metrics import summarize_records


def _now() -> str:
    return datetime.now(UTC).isoformat()


class ResultStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path, timeout=5, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self._lock = Lock()
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA busy_timeout=5000")
        self._create_schema()

    def close(self) -> None:
        with self._lock:
            self.connection.close()

    def __enter__(self) -> ResultStore:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    @contextmanager
    def lock_run(self, run_id: str) -> Iterator[Path]:
        safe = run_id.strip()
        if not safe or Path(safe).name != safe or safe in {".", ".."}:
            raise ValueError("run_id must be a safe non-empty name")
        lock_path = self.path.parent / f".{self.path.name}.locks" / f"{safe}.lock"
        with exclusive_file_lock(lock_path, f"evaluation run {run_id}"):
            yield lock_path

    def _create_schema(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                adapter TEXT NOT NULL,
                suite TEXT NOT NULL,
                source TEXT NOT NULL,
                status TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                metadata_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS case_results (
                run_id TEXT NOT NULL,
                case_id TEXT NOT NULL,
                hard_pass INTEGER NOT NULL,
                soft_warning_count INTEGER NOT NULL,
                result_json TEXT NOT NULL,
                PRIMARY KEY (run_id, case_id)
            );
            CREATE TABLE IF NOT EXISTS run_cases (
                run_id TEXT NOT NULL,
                case_id TEXT NOT NULL,
                case_sha256 TEXT NOT NULL,
                PRIMARY KEY (run_id, case_id)
            );
            CREATE TABLE IF NOT EXISTS reviews (
                run_id TEXT NOT NULL,
                case_id TEXT NOT NULL,
                decision TEXT NOT NULL,
                conclusion TEXT NOT NULL,
                reviewed_at TEXT NOT NULL,
                PRIMARY KEY (run_id, case_id)
            );
            """
        )
        self.connection.commit()

    def start_run(
        self,
        run_id: str,
        adapter: str,
        suite: str,
        source: str,
        metadata: Mapping[str, Any],
        resume: bool = False,
        case_manifest: Mapping[str, str] | None = None,
    ) -> None:
        with self._lock:
            existing = self.connection.execute(
                "SELECT adapter, suite, source, metadata_json FROM runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            if existing:
                if not resume:
                    raise ValueError(f"run already exists; use resume to continue: {run_id}")
                previous_metadata = json.loads(existing["metadata_json"])
                stable_keys = {"case_count", "dataset_digest"}
                stable_previous = {
                    k: v for k, v in previous_metadata.items() if k not in stable_keys
                }
                stable_current = {
                    k: v for k, v in metadata.items() if k not in stable_keys
                }
                if (
                    existing["adapter"] != adapter
                    or existing["suite"] != suite
                    or existing["source"] != source
                    or stable_previous != stable_current
                ):
                    raise ValueError("resume run identity or execution configuration changed")
                if case_manifest is not None:
                    stored = {
                        row["case_id"]: row["case_sha256"]
                        for row in self.connection.execute(
                            "SELECT case_id, case_sha256 FROM run_cases WHERE run_id = ?",
                            (run_id,),
                        ).fetchall()
                    }
                    saved_count = self.connection.execute(
                        "SELECT COUNT(*) FROM case_results WHERE run_id = ?", (run_id,)
                    ).fetchone()[0]
                    if not stored and saved_count:
                        raise ValueError("cannot safely resume a legacy run without case identities")
                    missing = sorted(set(stored) - set(case_manifest))
                    changed = sorted(
                        case_id
                        for case_id, digest in stored.items()
                        if case_id in case_manifest and case_manifest[case_id] != digest
                    )
                    if missing or changed:
                        details = []
                        if missing:
                            details.append("missing case_id: " + ", ".join(missing))
                        if changed:
                            details.append("changed case_id: " + ", ".join(changed))
                        raise ValueError("resume dataset changed; " + "; ".join(details))
                    self.connection.executemany(
                        "INSERT OR IGNORE INTO run_cases (run_id, case_id, case_sha256) VALUES (?, ?, ?)",
                        ((run_id, case_id, digest) for case_id, digest in case_manifest.items()),
                    )
                self.connection.execute(
                    "UPDATE runs SET status = 'running', finished_at = NULL, metadata_json = ? WHERE run_id = ?",
                    (json.dumps(metadata, ensure_ascii=False), run_id),
                )
                self.connection.commit()
                return
            self.connection.execute(
                """
                INSERT INTO runs
                    (run_id, adapter, suite, source, status, started_at, metadata_json)
                VALUES (?, ?, ?, ?, 'running', ?, ?)
                """,
                (run_id, adapter, suite, source, _now(), json.dumps(metadata, ensure_ascii=False)),
            )
            if case_manifest is not None:
                self.connection.executemany(
                    "INSERT INTO run_cases (run_id, case_id, case_sha256) VALUES (?, ?, ?)",
                    ((run_id, case_id, digest) for case_id, digest in case_manifest.items()),
                )
            self.connection.commit()

    def finish_run(self, run_id: str, status: str) -> None:
        with self._lock:
            self.connection.execute(
                "UPDATE runs SET status = ?, finished_at = ? WHERE run_id = ?",
                (status, _now(), run_id),
            )
            self.connection.commit()

    def has_case(self, run_id: str, case_id: str) -> bool:
        with self._lock:
            row = self.connection.execute(
                "SELECT 1 FROM case_results WHERE run_id = ? AND case_id = ?",
                (run_id, case_id),
            ).fetchone()
            return row is not None

    def save_cases(self, run_id: str, records: Sequence[Mapping[str, Any]]) -> None:
        if not records:
            return
        with self._lock:
            self.connection.executemany(
                """
                INSERT OR REPLACE INTO case_results
                    (run_id, case_id, hard_pass, soft_warning_count, result_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        run_id,
                        record["case"]["case_id"],
                        int(bool(record.get("hard_pass"))),
                        int(record.get("soft_warning_count", 0)),
                        json.dumps(record, ensure_ascii=False),
                    )
                    for record in records
                ],
            )
            self.connection.commit()

    def list_results(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.connection.execute(
                "SELECT result_json FROM case_results WHERE run_id = ? ORDER BY rowid", (run_id,)
            ).fetchall()
        return [json.loads(row["result_json"]) for row in rows]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.connection.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return {
            "run_id": row["run_id"],
            "adapter": row["adapter"],
            "suite": row["suite"],
            "source": row["source"],
            "status": row["status"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "metadata": json.loads(row["metadata_json"]),
        }

    def list_runs(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.connection.execute(
                """
                SELECT r.*,
                       (SELECT COUNT(*) FROM case_results c WHERE c.run_id = r.run_id) AS case_count,
                       (SELECT COUNT(*) FROM case_results c
                        WHERE c.run_id = r.run_id AND c.hard_pass = 0) AS hard_failures
                FROM runs r
                ORDER BY r.started_at DESC, r.rowid DESC
                """
            ).fetchall()
        return [
            {
                "run_id": row["run_id"],
                "adapter": row["adapter"],
                "suite": row["suite"],
                "source": row["source"],
                "status": row["status"],
                "started_at": row["started_at"],
                "finished_at": row["finished_at"],
                "case_count": row["case_count"],
                "hard_failures": row["hard_failures"],
                "metadata": json.loads(row["metadata_json"]),
            }
            for row in rows
        ]

    def load_document(
        self, run_id: str, pricing: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        """Rebuild the same results document shape from stored records (no re-run)."""
        run = self.get_run(run_id)
        if run is None:
            raise ValueError(f"unknown run: {run_id}")
        records = self.list_results(run_id)
        metadata = run.get("metadata") or {}
        hard_failures = sum(1 for record in records if not record.get("hard_pass"))
        soft_warnings = sum(int(record.get("soft_warning_count", 0)) for record in records)
        run_info = {
            "run_id": run_id,
            "adapter": run["adapter"],
            "suite": run["suite"],
            "source": run["source"],
            "status": run["status"],
            "case_count": len(records),
            "hard_failures": hard_failures,
            "soft_warnings": soft_warnings,
            "workers": metadata.get("workers"),
            "retries": metadata.get("retries"),
            "timeout_seconds": metadata.get("timeout_seconds"),
            "run_identity": metadata.get("run_identity"),
            "framework_version": metadata.get("framework_version"),
            "dataset_digest": metadata.get("dataset_digest"),
            "started_at": run["started_at"],
            "finished_at": run["finished_at"],
        }
        document: dict[str, Any] = {
            "run": run_info,
            "summary": summarize_records(records, pricing),
            "results": records,
        }
        document.update(
            {
                "run_id": run_id,
                "suite": run["suite"],
                "source": run["source"],
                "status": run["status"],
                "case_count": len(records),
                "hard_failures": hard_failures,
                "soft_warnings": soft_warnings,
            }
        )
        return document

    # ------------------------------------------------------------------ human review
    REVIEW_DECISIONS = frozenset({"confirmed_badcase", "confirmed_good", "needs_followup"})

    def get_case_result(self, run_id: str, case_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.connection.execute(
                "SELECT result_json FROM case_results WHERE run_id = ? AND case_id = ?",
                (run_id, case_id),
            ).fetchone()
        return json.loads(row["result_json"]) if row else None

    def save_review(
        self, run_id: str, case_id: str, decision: str, conclusion: str
    ) -> dict[str, Any]:
        """Persist a human review decision; humans own the final conclusion."""
        if decision not in self.REVIEW_DECISIONS:
            raise ValueError(
                f"decision must be one of {sorted(self.REVIEW_DECISIONS)}, got {decision!r}"
            )
        if not isinstance(conclusion, str) or not conclusion.strip():
            raise ValueError("review conclusion must not be empty")
        with self._lock:
            run_exists = self.connection.execute(
                "SELECT 1 FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            case_exists = self.connection.execute(
                "SELECT 1 FROM case_results WHERE run_id = ? AND case_id = ?",
                (run_id, case_id),
            ).fetchone()
            if run_exists is None or case_exists is None:
                raise ValueError(f"unknown case {case_id!r} in run {run_id!r}")
            reviewed_at = _now()
            self.connection.execute(
                """
                INSERT OR REPLACE INTO reviews (run_id, case_id, decision, conclusion, reviewed_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (run_id, case_id, decision, conclusion.strip(), reviewed_at),
            )
            self.connection.commit()
        return {
            "run_id": run_id,
            "case_id": case_id,
            "decision": decision,
            "conclusion": conclusion.strip(),
            "reviewed_at": reviewed_at,
        }

    def get_review(self, run_id: str, case_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.connection.execute(
                "SELECT * FROM reviews WHERE run_id = ? AND case_id = ?", (run_id, case_id)
            ).fetchone()
        return dict(row) if row else None

    def list_reviews(self, run_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if run_id is None:
                rows = self.connection.execute(
                    "SELECT * FROM reviews ORDER BY run_id, case_id"
                ).fetchall()
            else:
                rows = self.connection.execute(
                    "SELECT * FROM reviews WHERE run_id = ? ORDER BY case_id", (run_id,)
                ).fetchall()
        return [dict(row) for row in rows]

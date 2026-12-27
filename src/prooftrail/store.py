"""SQLite/PostgreSQL result store backed by SQLAlchemy Core.

Default backend remains a local SQLite database in WAL mode; pass a SQLAlchemy URL
(``sqlite:///...`` or ``postgresql+psycopg://...``) to use another database.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any

from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    delete,
    event,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool

from .datasets import manifest_digest
from .locking import exclusive_file_lock
from .metrics import summarize_records


def _now() -> str:
    return datetime.now(UTC).isoformat()


metadata = MetaData()

runs = Table(
    "runs",
    metadata,
    Column("run_id", String, primary_key=True),
    Column("adapter", String, nullable=False),
    Column("suite", String, nullable=False),
    Column("source", String, nullable=False),
    Column("status", String, nullable=False),
    Column("started_at", String, nullable=False),
    Column("finished_at", String),
    Column("metadata_json", Text, nullable=False),
)

case_results = Table(
    "case_results",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String, nullable=False, index=True),
    Column("case_id", String, nullable=False),
    Column("hard_pass", Integer, nullable=False),
    Column("soft_warning_count", Integer, nullable=False),
    Column("result_json", Text, nullable=False),
    UniqueConstraint("run_id", "case_id", name="uq_case_results_run_case"),
)

run_cases = Table(
    "run_cases",
    metadata,
    Column("run_id", String, primary_key=True),
    Column("case_id", String, primary_key=True),
    Column("case_sha256", String, nullable=False),
)

reviews = Table(
    "reviews",
    metadata,
    Column("run_id", String, primary_key=True),
    Column("case_id", String, primary_key=True),
    Column("decision", String, nullable=False),
    Column("conclusion", Text, nullable=False),
    Column("reviewed_at", String, nullable=False),
)


class ResultStore:
    REVIEW_DECISIONS = frozenset({"confirmed_badcase", "confirmed_good", "needs_followup"})

    def __init__(self, path: str | Path | None = None, *, url: str | None = None):
        self._lock = Lock()
        env_url = os.environ.get("PROOFTRAIL_DATABASE_URL")
        if url is None and env_url:
            url = env_url
            self.path = Path(path) if path is not None else Path(".prooftrail/evaluation.db")
            self.path.parent.mkdir(parents=True, exist_ok=True)
        elif url is None:
            raw = str(path) if path is not None else ".prooftrail/evaluation.db"
            if "://" in raw:
                url = raw
                self.path = Path(path) if path is not None and "://" not in str(path) else Path(
                    ".prooftrail/evaluation.db"
                )
            else:
                self.path = Path(raw)
                if raw == ":memory:":
                    url = "sqlite:///:memory:"
                else:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    url = f"sqlite:///{self.path.resolve().as_posix()}"
        else:
            self.path = Path(path) if path is not None else Path(".prooftrail/evaluation.db")
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.url = url
        connect_args: dict[str, Any] = {}
        engine_kwargs: dict[str, Any] = {}
        if url.startswith("sqlite"):
            connect_args = {"check_same_thread": False, "timeout": 5}
            if url.endswith(":memory:"):
                engine_kwargs["poolclass"] = StaticPool
        else:
            engine_kwargs["pool_pre_ping"] = True
        self.engine: Engine = create_engine(url, connect_args=connect_args, **engine_kwargs)
        if self.engine.dialect.name == "sqlite":
            @event.listens_for(self.engine, "connect")
            def _sqlite_pragmas(dbapi_connection: Any, _record: Any) -> None:
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA busy_timeout=5000")
                cursor.close()
        metadata.create_all(self.engine)

    def close(self) -> None:
        self.engine.dispose()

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

    # ------------------------------------------------------------------ helpers
    def _upsert(
        self,
        conn: Any,
        table: Table,
        rows: Sequence[Mapping[str, Any]],
        key_columns: Sequence[str],
        update_columns: Sequence[str],
    ) -> None:
        if not rows:
            return
        dialect = self.engine.dialect.name
        if dialect == "sqlite":
            from sqlalchemy.dialects.sqlite import insert as sqlite_insert

            for row in rows:
                sqlite_statement = sqlite_insert(table).values(**dict(row))
                if update_columns:
                    sqlite_statement = sqlite_statement.on_conflict_do_update(
                        index_elements=list(key_columns),
                        set_={col: sqlite_statement.excluded[col] for col in update_columns},
                    )
                else:
                    sqlite_statement = sqlite_statement.on_conflict_do_nothing(
                        index_elements=list(key_columns)
                    )
                conn.execute(sqlite_statement)
            return
        if dialect == "postgresql":
            from sqlalchemy.dialects.postgresql import insert as pg_insert

            for row in rows:
                pg_statement = pg_insert(table).values(**dict(row))
                if update_columns:
                    pg_statement = pg_statement.on_conflict_do_update(
                        index_elements=list(key_columns),
                        set_={col: pg_statement.excluded[col] for col in update_columns},
                    )
                else:
                    pg_statement = pg_statement.on_conflict_do_nothing(
                        index_elements=list(key_columns)
                    )
                conn.execute(pg_statement)
            return
        for row in rows:
            condition = [table.c[col] == row[col] for col in key_columns]
            conn.execute(delete(table).where(*condition))
            conn.execute(insert(table).values(**dict(row)))

    # ------------------------------------------------------------------ runs
    def start_run(
        self,
        run_id: str,
        adapter: str,
        suite: str,
        source: str,
        metadata: Mapping[str, Any] | None = None,
        resume: bool = False,
        case_manifest: Mapping[str, str] | None = None,
    ) -> None:
        metadata_value: Mapping[str, Any] = metadata or {}
        with self._lock, self.engine.begin() as conn:
            existing = conn.execute(
                select(runs.c.adapter, runs.c.suite, runs.c.source, runs.c.metadata_json).where(
                    runs.c.run_id == run_id
                )
            ).mappings().first()
            if existing:
                if not resume:
                    raise ValueError(f"run already exists; use resume to continue: {run_id}")
                previous_metadata = json.loads(existing["metadata_json"])
                stable_keys = {"case_count", "dataset_digest"}
                stable_previous = {
                    k: v for k, v in previous_metadata.items() if k not in stable_keys
                }
                stable_current = {
                    k: v for k, v in metadata_value.items() if k not in stable_keys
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
                        for row in conn.execute(
                            select(run_cases.c.case_id, run_cases.c.case_sha256).where(
                                run_cases.c.run_id == run_id
                            )
                        ).mappings()
                    }
                    saved_count = conn.execute(
                        select(func.count()).select_from(case_results).where(
                            case_results.c.run_id == run_id
                        )
                    ).scalar_one()
                    if not stored and saved_count:
                        raise ValueError("cannot safely resume a legacy run without case identities")
                    digest = previous_metadata.get("dataset_digest")
                    if digest is not None and digest != manifest_digest(stored):
                        raise ValueError("stored case manifest does not match the original dataset digest")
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
                    self._upsert(
                        conn,
                        run_cases,
                        [
                            {"run_id": run_id, "case_id": case_id, "case_sha256": digest}
                            for case_id, digest in case_manifest.items()
                            if case_id not in stored
                        ],
                        ["run_id", "case_id"],
                        [],
                    )
                conn.execute(
                    update(runs)
                    .where(runs.c.run_id == run_id)
                    .values(
                        status="running",
                        finished_at=None,
                        metadata_json=json.dumps(metadata_value, ensure_ascii=False),
                    )
                )
                return
            conn.execute(
                insert(runs).values(
                    run_id=run_id,
                    adapter=adapter,
                    suite=suite,
                    source=source,
                    status="running",
                    started_at=_now(),
                    metadata_json=json.dumps(metadata_value, ensure_ascii=False),
                )
            )
            if case_manifest:
                conn.execute(
                    insert(run_cases),
                    [
                        {"run_id": run_id, "case_id": case_id, "case_sha256": digest}
                        for case_id, digest in case_manifest.items()
                    ],
                )

    def finish_run(self, run_id: str, status: str) -> None:
        with self._lock, self.engine.begin() as conn:
            conn.execute(
                update(runs)
                .where(runs.c.run_id == run_id)
                .values(status=status, finished_at=_now())
            )

    def saved_case_ids(self, run_id: str) -> set[str]:
        """Read only committed identifiers, scoped to the currently locked run."""
        with self.engine.connect() as conn:
            query = select(case_results.c.case_id).where(case_results.c.run_id == run_id)
            return set(conn.scalars(query))

    def has_case(self, run_id: str, case_id: str) -> bool:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(case_results.c.id).where(
                    case_results.c.run_id == run_id, case_results.c.case_id == case_id
                )
            ).first()
            return row is not None

    def save_cases(self, run_id: str, records: Sequence[Mapping[str, Any]]) -> None:
        if not records:
            return
        rows = [
            {
                "run_id": run_id,
                "case_id": record["case"]["case_id"],
                "hard_pass": int(bool(record.get("hard_pass"))),
                "soft_warning_count": int(record.get("soft_warning_count", 0)),
                "result_json": json.dumps(record, ensure_ascii=False),
            }
            for record in records
        ]
        with self._lock, self.engine.begin() as conn:
            self._upsert(
                conn,
                case_results,
                rows,
                ["run_id", "case_id"],
                ["hard_pass", "soft_warning_count", "result_json"],
            )

    def list_results(self, run_id: str) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(case_results.c.result_json)
                .where(case_results.c.run_id == run_id)
                .order_by(case_results.c.id)
            ).all()
        return [json.loads(row[0]) for row in rows]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(runs).where(runs.c.run_id == run_id)).mappings().first()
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
        with self.engine.connect() as conn:
            run_rows = conn.execute(
                select(runs).order_by(runs.c.started_at.desc(), runs.c.run_id.desc())
            ).mappings().all()
            results = []
            for row in run_rows:
                case_count = conn.execute(
                    select(func.count()).select_from(case_results).where(
                        case_results.c.run_id == row["run_id"]
                    )
                ).scalar_one()
                hard_failures = conn.execute(
                    select(func.count()).select_from(case_results).where(
                        case_results.c.run_id == row["run_id"],
                        case_results.c.hard_pass == 0,
                    )
                ).scalar_one()
                results.append(
                    {
                        "run_id": row["run_id"],
                        "adapter": row["adapter"],
                        "suite": row["suite"],
                        "source": row["source"],
                        "status": row["status"],
                        "started_at": row["started_at"],
                        "finished_at": row["finished_at"],
                        "case_count": int(case_count),
                        "hard_failures": int(hard_failures),
                        "metadata": json.loads(row["metadata_json"]),
                    }
                )
        return results

    def load_document(
        self, run_id: str, pricing: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        run = self.get_run(run_id)
        if run is None:
            raise ValueError(f"unknown run: {run_id}")
        records = self.list_results(run_id)
        metadata_value = run.get("metadata") or {}
        planned_case_count = metadata_value.get("case_count")
        if type(planned_case_count) is not int or planned_case_count < 0:
            with self.engine.connect() as conn:
                manifest_count = conn.execute(
                    select(func.count()).select_from(run_cases).where(
                        run_cases.c.run_id == run_id
                    )
                ).scalar_one()
            planned_case_count = int(manifest_count) if manifest_count else None
        hard_failures = sum(1 for record in records if not record.get("hard_pass"))
        soft_warnings = sum(int(record.get("soft_warning_count", 0)) for record in records)
        run_info = {
            "run_id": run_id,
            "adapter": run["adapter"],
            "suite": run["suite"],
            "source": run["source"],
            "status": run["status"],
            "case_count": len(records),
            "planned_case_count": planned_case_count,
            "hard_failures": hard_failures,
            "soft_warnings": soft_warnings,
            "workers": metadata_value.get("workers"),
            "retries": metadata_value.get("retries"),
            "timeout_seconds": metadata_value.get("timeout_seconds"),
            "run_identity": metadata_value.get("run_identity"),
            "framework_version": metadata_value.get("framework_version"),
            "dataset_digest": metadata_value.get("dataset_digest"),
            "started_at": run["started_at"],
            "finished_at": run["finished_at"],
        }
        effective_pricing = pricing if pricing is not None else metadata_value.get("pricing")
        document: dict[str, Any] = {
            "run": run_info,
            "summary": summarize_records(records, effective_pricing),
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
    def get_case_result(self, run_id: str, case_id: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(case_results.c.result_json).where(
                    case_results.c.run_id == run_id, case_results.c.case_id == case_id
                )
            ).first()
        return json.loads(row[0]) if row else None

    def save_review(
        self, run_id: str, case_id: str, decision: str, conclusion: str
    ) -> dict[str, Any]:
        if decision not in self.REVIEW_DECISIONS:
            raise ValueError(
                f"decision must be one of {sorted(self.REVIEW_DECISIONS)}, got {decision!r}"
            )
        if not isinstance(conclusion, str) or not conclusion.strip():
            raise ValueError("review conclusion must not be empty")
        reviewed_at = _now()
        clean_conclusion = conclusion.strip()
        with self._lock, self.engine.begin() as conn:
            run_exists = conn.execute(
                select(runs.c.run_id).where(runs.c.run_id == run_id)
            ).first()
            case_exists = conn.execute(
                select(case_results.c.id).where(
                    case_results.c.run_id == run_id, case_results.c.case_id == case_id
                )
            ).first()
            if run_exists is None or case_exists is None:
                raise ValueError(f"unknown case {case_id!r} in run {run_id!r}")
            self._upsert(
                conn,
                reviews,
                [
                    {
                        "run_id": run_id,
                        "case_id": case_id,
                        "decision": decision,
                        "conclusion": clean_conclusion,
                        "reviewed_at": reviewed_at,
                    }
                ],
                ["run_id", "case_id"],
                ["decision", "conclusion", "reviewed_at"],
            )
        return {
            "run_id": run_id,
            "case_id": case_id,
            "decision": decision,
            "conclusion": clean_conclusion,
            "reviewed_at": reviewed_at,
        }

    def get_review(self, run_id: str, case_id: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(reviews).where(
                    reviews.c.run_id == run_id, reviews.c.case_id == case_id
                )
            ).mappings().first()
        return dict(row) if row else None

    def list_reviews(self, run_id: str | None = None) -> list[dict[str, Any]]:
        statement = select(reviews)
        if run_id is None:
            statement = statement.order_by(reviews.c.run_id, reviews.c.case_id)
        else:
            statement = statement.where(reviews.c.run_id == run_id).order_by(reviews.c.case_id)
        with self.engine.connect() as conn:
            rows = conn.execute(statement).mappings().all()
        return [dict(row) for row in rows]

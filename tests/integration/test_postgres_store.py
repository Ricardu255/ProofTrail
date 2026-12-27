import os
from uuid import uuid4

import pytest
from sqlalchemy import delete
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from prooftrail import EvalCase, EvaluationEngine, NormalizedTrace, ProjectAdapter
from prooftrail.store import ResultStore, case_results, reviews, run_cases, runs

POSTGRES_URL = os.environ.get("PROOFTRAIL_TEST_DATABASE_URL")


@pytest.mark.skipif(not POSTGRES_URL, reason="PROOFTRAIL_TEST_DATABASE_URL not set")
def test_postgres_store_roundtrip():
    assert make_url(POSTGRES_URL).get_backend_name() == "postgresql"
    run_id = f"pg-integration-{uuid4().hex}"
    initial = {"case": {"case_id": "c1"}, "hard_pass": False, "soft_warning_count": 1}
    updated = {**initial, "hard_pass": True, "soft_warning_count": 0}

    with ResultStore(url=POSTGRES_URL) as store:
        store.start_run(run_id, "adapter", "suite", "online", {"case_count": 1})
        try:
            store.save_cases(run_id, [initial])
            store.save_review(run_id, "c1", "needs_followup", "check again")
            assert store.get_case_result(run_id, "c1") == initial
            assert store.get_review(run_id, "c1")["decision"] == "needs_followup"

            store.save_cases(run_id, [updated])
            review = store.save_review(run_id, "c1", "confirmed_good", "复核通过")
            store.finish_run(run_id, "passed")

            # Read committed changes through a separate connection pool.
            with ResultStore(url=POSTGRES_URL) as reader:
                assert reader.get_run(run_id)["status"] == "passed"
                assert reader.list_results(run_id) == [updated]
                assert reader.list_reviews(run_id) == [review]
        finally:
            with store.engine.begin() as conn:
                for table in (reviews, case_results, runs):
                    conn.execute(delete(table).where(table.c.run_id == run_id))


@pytest.mark.skipif(not POSTGRES_URL, reason="PROOFTRAIL_TEST_DATABASE_URL not set")
def test_postgres_batch_rollback_and_resume_on_new_connection(tmp_path):
    assert make_url(POSTGRES_URL).get_backend_name() == "postgresql"
    run_id = f"pg-recovery-{uuid4().hex}"
    calls = []
    adapter = ProjectAdapter(
        name="postgres",
        call_agent=lambda case, context: calls.append(case.case_id),
        read_trace=lambda handle, case: NormalizedTrace(case.case_id, "ok"),
    )
    cases = [EvalCase("committed"), EvalCase("pending")]
    with ResultStore(tmp_path / "locks.db", url=POSTGRES_URL) as store:
        try:
            engine = EvaluationEngine(adapter, store, run_identity="pg-v1")
            engine.run_suite(cases[:1], "suite", run_id=run_id)
            # The second row violates NOT NULL. The first insert must roll back too.
            with pytest.raises(IntegrityError):
                store.save_cases(
                    run_id,
                    [
                        {"case": {"case_id": "pending"}, "hard_pass": True},
                        {"case": {"case_id": None}, "hard_pass": True},
                    ],
                )
            with ResultStore(tmp_path / "locks.db", url=POSTGRES_URL) as reader:
                assert reader.saved_case_ids(run_id) == {"committed"}
                resumed = EvaluationEngine(adapter, reader, run_identity="pg-v1")
                doc = resumed.run_suite(cases, "suite", run_id=run_id, resume=True)
                assert doc["status"] == "passed"
                assert calls == ["committed", "pending"]
            assert store.saved_case_ids(run_id) == {"committed", "pending"}
        finally:
            with store.engine.begin() as conn:
                for table in (case_results, run_cases, runs):
                    conn.execute(delete(table).where(table.c.run_id == run_id))

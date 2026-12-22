import os

import pytest

from prooftrail.store import ResultStore

POSTGRES_URL = os.environ.get("PROOFTRAIL_TEST_DATABASE_URL")


@pytest.mark.skipif(not POSTGRES_URL, reason="PROOFTRAIL_TEST_DATABASE_URL not set")
def test_postgres_store_roundtrip():
    store = ResultStore(url=POSTGRES_URL)
    try:
        run_id = "pg-integration-test"
        try:
            store.start_run(run_id, "adapter", "suite", "online", {"case_count": 1})
        except ValueError:
            # Re-use an existing database by cleaning up any previous test run.
            from sqlalchemy import delete

            from prooftrail.store import case_results, reviews, run_cases, runs

            with store.engine.begin() as conn:
                for table in (case_results, run_cases, reviews):
                    conn.execute(delete(table).where(table.c.run_id == run_id))
                conn.execute(delete(runs).where(runs.c.run_id == run_id))
            store.start_run(run_id, "adapter", "suite", "online", {"case_count": 1})
        store.save_cases(
            run_id,
            [{"case": {"case_id": "c1"}, "hard_pass": True, "soft_warning_count": 0}],
        )
        store.finish_run(run_id, "passed")
        assert store.get_run(run_id)["status"] == "passed"
        assert len(store.list_results(run_id)) == 1
        store.save_review(run_id, "c1", "confirmed_good", "ok")
        assert store.get_review(run_id, "c1")["decision"] == "confirmed_good"
    finally:
        store.close()

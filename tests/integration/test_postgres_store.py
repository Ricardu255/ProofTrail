import os
from uuid import uuid4

import pytest
from sqlalchemy import delete
from sqlalchemy.engine import make_url

from prooftrail.store import ResultStore, case_results, reviews, runs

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

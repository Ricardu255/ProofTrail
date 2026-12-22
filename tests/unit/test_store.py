import pytest

from prooftrail.locking import exclusive_file_lock
from prooftrail.store import ResultStore


def _record(case_id, passed=True):
    return {
        "case": {"case_id": case_id, "scenario": "default", "suite": "s"},
        "hard_pass": passed,
        "soft_warning_count": 0,
    }


@pytest.fixture
def store(tmp_path):
    st = ResultStore(tmp_path / "eval.db")
    yield st
    st.close()


def test_run_lifecycle_and_result_order(store):
    store.start_run("r1", "adapter", "suite", "online", {"case_count": 2}, case_manifest={"a": "h1", "b": "h2"})
    store.save_cases("r1", [_record("b"), _record("a", passed=False)])
    store.finish_run("r1", "failed")
    records = store.list_results("r1")
    assert [r["case"]["case_id"] for r in records] == ["b", "a"]
    assert store.has_case("r1", "a")
    assert not store.has_case("r2", "a")
    run = store.get_run("r1")
    assert run["status"] == "failed" and run["finished_at"]
    assert run["metadata"]["case_count"] == 2


def test_duplicate_run_requires_resume(store):
    store.start_run("r1", "adapter", "suite", "online", {"case_count": 1})
    with pytest.raises(ValueError, match="already exists"):
        store.start_run("r1", "adapter", "suite", "online", {"case_count": 1})


def test_resume_rejects_changed_config_and_dataset(store):
    store.start_run("r1", "adapter", "suite", "online", {"case_count": 1, "workers": 1}, case_manifest={"a": "h1"})
    store.save_cases("r1", [_record("a")])
    with pytest.raises(ValueError, match="configuration changed"):
        store.start_run("r1", "adapter", "suite", "online", {"case_count": 1, "workers": 2}, resume=True, case_manifest={"a": "h1"})
    with pytest.raises(ValueError, match="changed case_id"):
        store.start_run("r1", "adapter", "suite", "online", {"case_count": 1, "workers": 1}, resume=True, case_manifest={"a": "different"})
    # Appending a new case while keeping historical cases unchanged is allowed.
    store.start_run("r1", "adapter", "suite", "online", {"case_count": 2, "workers": 1}, resume=True, case_manifest={"a": "h1", "b": "h2"})
    assert store.get_run("r1")["status"] == "running"
    # Dropping a previously recorded case is rejected.
    store.start_run("r2", "adapter", "suite", "online", {"case_count": 2}, case_manifest={"a": "h1", "b": "h2"})
    store.save_cases("r2", [_record("a"), _record("b")])
    with pytest.raises(ValueError, match="missing case_id"):
        store.start_run("r2", "adapter", "suite", "online", {"case_count": 1}, resume=True, case_manifest={"a": "h1"})


def test_resume_rejects_legacy_run_without_manifest(store):
    store.start_run("legacy", "adapter", "suite", "online", {"case_count": 1})
    store.save_cases("legacy", [_record("a")])
    with pytest.raises(ValueError, match="without case identities"):
        store.start_run("legacy", "adapter", "suite", "online", {"case_count": 1}, resume=True, case_manifest={"a": "h1"})


def test_wal_mode_enabled(store):
    mode = store.connection.execute("PRAGMA journal_mode").fetchone()[0]
    assert mode.lower() == "wal"


def test_lock_run_rejects_unsafe_run_id(store):
    for bad in ["", "../x", "a/b", ".."]:
        with pytest.raises(ValueError):
            with store.lock_run(bad):
                pass


def test_exclusive_file_lock_contention(tmp_path):
    path = tmp_path / "x.lock"
    with exclusive_file_lock(path, timeout=0.1):
        with pytest.raises(TimeoutError):
            with exclusive_file_lock(path, timeout=0.05):
                pass
    with exclusive_file_lock(path, timeout=0.1):
        pass

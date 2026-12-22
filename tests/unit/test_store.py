import pytest
from sqlalchemy import text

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


def test_review_workflow(store):
    store.start_run("r1", "adapter", "suite", "online", {"case_count": 2}, case_manifest={"c1": "h1", "c2": "h2"})
    store.save_cases("r1", [_record("c1", passed=False), _record("c2", passed=True)])
    assert store.get_case_result("r1", "c1")["hard_pass"] is False
    assert store.get_case_result("r1", "missing") is None

    saved = store.save_review("r1", "c1", "confirmed_badcase", "  wrong answer  ")
    assert saved["decision"] == "confirmed_badcase"
    assert saved["conclusion"] == "wrong answer"
    assert saved["reviewed_at"]
    assert store.get_review("r1", "c1")["conclusion"] == "wrong answer"
    assert store.get_review("r1", "c2") is None

    updated = store.save_review("r1", "c1", "needs_followup", "need more logs")
    assert updated["decision"] == "needs_followup"
    assert len(store.list_reviews("r1")) == 1
    assert len(store.list_reviews()) == 1

    with pytest.raises(ValueError, match="decision"):
        store.save_review("r1", "c1", "maybe", "x")
    with pytest.raises(ValueError, match="conclusion"):
        store.save_review("r1", "c1", "confirmed_good", "  ")
    with pytest.raises(ValueError, match="unknown case"):
        store.save_review("r1", "nope", "confirmed_good", "ok")
    with pytest.raises(ValueError, match="unknown case"):
        store.save_review("missing-run", "c1", "confirmed_good", "ok")


def test_wal_mode_enabled(store):
    with store.engine.connect() as connection:
        mode = connection.execute(text("PRAGMA journal_mode")).scalar_one()
    assert str(mode).lower() == "wal"


def test_list_runs_and_load_document(store):
    store.start_run(
        "r1",
        "adapter",
        "suite",
        "online",
        {"case_count": 2, "workers": 2, "framework_version": "0.1.0"},
        case_manifest={"a": "h1", "b": "h2"},
    )
    store.save_cases("r1", [_record("a", True), _record("b", False)])
    store.finish_run("r1", "failed")
    runs = store.list_runs()
    assert len(runs) == 1
    assert runs[0]["run_id"] == "r1"
    assert runs[0]["case_count"] == 2
    assert runs[0]["hard_failures"] == 1
    assert runs[0]["status"] == "failed"
    assert runs[0]["metadata"]["workers"] == 2

    with pytest.raises(ValueError, match="unknown run"):
        store.load_document("missing")
    document = store.load_document("r1")
    assert document["run"]["run_id"] == "r1"
    assert document["run"]["workers"] == 2
    assert document["run"]["hard_failures"] == 1
    assert document["status"] == "failed"
    assert document["summary"]["cases"] == 2
    assert document["summary"]["task_success_rate"] == 0.5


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


def test_sqlalchemy_url_and_env_database_url(tmp_path, monkeypatch):
    db_path = tmp_path / "url.db"
    url = f"sqlite:///{db_path.resolve().as_posix()}"
    monkeypatch.setenv("PROOFTRAIL_DATABASE_URL", url)
    store = ResultStore()
    try:
        assert store.url == url
        store.start_run("u1", "adapter", "suite", "online", {"case_count": 1})
        store.save_cases("u1", [_record("c1")])
        store.finish_run("u1", "passed")
        assert store.get_run("u1")["status"] == "passed"
    finally:
        store.close()
    explicit = ResultStore(url=url)
    try:
        assert explicit.get_run("u1")["status"] == "passed"
    finally:
        explicit.close()

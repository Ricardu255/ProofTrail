from pathlib import Path

from alembic import command
from alembic.config import Config

from prooftrail.store import ResultStore

ROOT = Path(__file__).resolve().parents[2]


def test_alembic_initial_migration_roundtrip(tmp_path):
    db_path = tmp_path / "migrated.db"
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.resolve().as_posix()}")
    command.upgrade(config, "head")

    store = ResultStore(db_path)
    try:
        store.start_run("r1", "adapter", "suite", "online", {"case_count": 1})
        store.save_cases("r1", [{"case": {"case_id": "c1"}, "hard_pass": True}])
        store.finish_run("r1", "passed")
        assert store.get_run("r1")["status"] == "passed"
        assert len(store.list_results("r1")) == 1
    finally:
        store.close()

    command.downgrade(config, "base")

import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

from alembic import command
from alembic.config import Config
import pytest
import sqlalchemy as sa

from app.core.config import get_settings

BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
SCRIPT_LOCATION = BACKEND_DIR / "alembic"


def _upgrade(database_path: Path):
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(SCRIPT_LOCATION))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{database_path.as_posix()}")
    command.upgrade(cfg, "head")


@pytest.fixture()
def isolated_database_url():
    previous = os.environ.get("DATABASE_URL")
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        get_settings.cache_clear()


def test_fresh_database_migrates_to_head(isolated_database_url):
    tmp = Path(tempfile.mkdtemp(prefix="jv-migration-fresh-"))
    try:
        db_path = tmp / "fresh.db"
        os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
        get_settings.cache_clear()
        _upgrade(db_path)

        engine = sa.create_engine(f"sqlite:///{db_path.as_posix()}")
        inspector = sa.inspect(engine)
        tables = set(inspector.get_table_names())
        assert {"claims", "users", "processing_jobs", "audit_events", "soap_deliveries"} <= tables
        claim_columns = {c["name"] for c in inspector.get_columns("claims")}
        assert {
            "eval_claim_id",
            "eval_request_hash",
            "bill_fingerprint",
            "is_network_hospital",
            "policy_rule_version",
            "network_updated_by",
            "network_updated_at",
            "network_update_reason",
        } <= claim_columns
        adj_columns = {c["name"] for c in inspector.get_columns("adjudication_runs")}
        assert "copay_breakdown_json" in adj_columns
        job_columns = {c["name"] for c in inspector.get_columns("processing_jobs")}
        assert {
            "max_retries",
            "replay_count",
            "stage_timings_json",
            "next_attempt_at",
            "dead_lettered_at",
        } <= job_columns
        audit_columns = {c["name"] for c in inspector.get_columns("audit_events")}
        assert {"prev_hash", "event_hash"} <= audit_columns
        with engine.connect() as conn:
            version = conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one()
        assert version == "0003_m7_daycare_network_rules"
        engine.dispose()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_legacy_database_migrates_without_losing_rows_and_backs_up(
    isolated_database_url,
):
    tracked_db = BACKEND_DIR / "starr_claims.db"
    if not tracked_db.exists():
        pytest.skip("Tracked legacy SQLite database not present")
    tmp = Path(tempfile.mkdtemp(prefix="jv-migration-legacy-"))
    backup_dir = Path(tempfile.gettempdir()) / "jeevanverse-db-backups"
    try:
        legacy_copy = tmp / "legacy_starr_claims.db"
        shutil.copy2(tracked_db, legacy_copy)
        with sqlite3.connect(legacy_copy) as conn:
            before = conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
        before_backups = set(backup_dir.glob(f"{legacy_copy.stem}.pre-alembic-*"))

        os.environ["DATABASE_URL"] = f"sqlite:///{legacy_copy.as_posix()}"
        get_settings.cache_clear()
        _upgrade(legacy_copy)

        with sqlite3.connect(legacy_copy) as conn:
            after = conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
            tables = {
                row[0]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            claim_cols = {row[1] for row in conn.execute("PRAGMA table_info(claims)")}
        assert after == before
        assert "users" in tables
        assert {"eval_claim_id", "eval_request_hash"} <= claim_cols

        after_backups = set(backup_dir.glob(f"{legacy_copy.stem}.pre-alembic-*"))
        new_backups = after_backups - before_backups
        assert new_backups, "Expected SQLite pre-migration backup to be created"
        for backup in new_backups:
            assert backup.stat().st_size == tracked_db.stat().st_size
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

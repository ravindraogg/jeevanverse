from __future__ import annotations

from datetime import datetime, timezone
from logging.config import fileConfig
from pathlib import Path
import shutil
import sys
import tempfile

from alembic import context
from sqlalchemy import engine_from_config, pool

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402
import app.models.claims  # noqa: E402,F401  (register all tables on metadata)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.database_url.replace("%", "%%"))
target_metadata = Base.metadata


def _backup_sqlite_before_upgrade() -> None:
    if not settings.db_backup_before_migrate:
        return
    if not settings.database_url.startswith("sqlite"):
        return
    raw_path = settings.database_url.split("sqlite:///", 1)[-1]
    if not raw_path or raw_path == ":memory:" or raw_path.startswith("file:"):
        return
    db_path = Path(raw_path)
    if not db_path.is_absolute():
        db_path = (BACKEND_DIR / db_path).resolve()
    if not db_path.exists() or db_path.stat().st_size == 0:
        return
    backup_dir = Path(tempfile.gettempdir()) / "jeevanverse-db-backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    destination = backup_dir / f"{db_path.stem}.pre-alembic-{stamp}{db_path.suffix}"
    shutil.copy2(db_path, destination)
    print(f"Database backup created before migration: {destination}")


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    _backup_sqlite_before_upgrade()
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=connection.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

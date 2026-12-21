"""Tests for Alembic migration execution and schema lifecycle."""

from pathlib import Path

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command


def test_alembic_upgrade_and_downgrade_lifecycle(tmp_path: Path) -> None:
    db_file = tmp_path / "alembic_test.db"
    async_url = f"sqlite+aiosqlite:///{db_file}"
    sync_url = f"sqlite:///{db_file}"

    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={async_url}"]})()

    command.upgrade(alembic_cfg, "head")

    sync_engine = create_engine(sync_url)
    try:
        tables = set(inspect(sync_engine).get_table_names())
        assert {
            "organizations",
            "users",
            "conversations",
            "messages",
            "documents",
            "document_chunks",
            "memory_records",
            "alembic_version",
        } <= tables
    finally:
        sync_engine.dispose()

    command.downgrade(alembic_cfg, "base")

    sync_engine = create_engine(sync_url)
    try:
        tables_after = set(inspect(sync_engine).get_table_names())
        assert "organizations" not in tables_after
        assert "documents" not in tables_after
        assert "document_chunks" not in tables_after
        assert "memory_records" not in tables_after
    finally:
        sync_engine.dispose()

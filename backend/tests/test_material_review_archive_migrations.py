from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import event, inspect
from sqlalchemy.ext.asyncio import create_async_engine

from app.evaluation import schema, tables
from app.evaluation.schema import upgrade_evaluation_schema

DAT03B_TABLES = {
    "evaluation_material_candidate_review_decisions",
    "evaluation_material_build_operations",
    "evaluation_material_batch_archives",
    "evaluation_material_component_archives",
}
PERFORMANCE_METRIC_REVISION_TABLE = "evaluation_performance_metric_revisions"


@pytest_asyncio.fixture
async def engine(tmp_path):
    value = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'material-review-archive.db'}")

    @event.listens_for(value.sync_engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    try:
        await upgrade_evaluation_schema(value)
        yield value
    finally:
        await value.dispose()


@pytest.mark.asyncio
async def test_dat03_review_archive_schema_is_additive_and_immutable(engine):
    async with engine.connect() as connection:
        names = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
        assert DAT03B_TABLES <= names
        assert PERFORMANCE_METRIC_REVISION_TABLE in names
        assert DAT03B_TABLES <= names
        trigger_names = await connection.run_sync(lambda conn: {row[0] for row in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='trigger'").all()})
        assert {f"tr_{table}_immutable_{action}" for table in DAT03B_TABLES for action in ("update", "delete")} <= trigger_names
        assert {f"tr_{PERFORMANCE_METRIC_REVISION_TABLE}_immutable_{action}" for action in ("update", "delete")} <= trigger_names
        assert await connection.run_sync(lambda conn: conn.exec_driver_sql("SELECT version_num FROM devpilot_alembic_version").scalar_one()) == "eval_0036"

        def parity(conn):
            context = MigrationContext.configure(
                conn,
                opts={
                    "version_table": "devpilot_alembic_version",
                    "include_object": lambda obj, name, kind, reflected, compared: not (kind == "table" and name == "devpilot_alembic_version"),
                },
            )
            from alembic.autogenerate import compare_metadata

            return compare_metadata(context, tables.metadata)

        assert await connection.run_sync(parity) == []


@pytest.mark.asyncio
async def test_dat03_review_archive_migration_downgrades_and_reupgrades_without_legacy_schema_changes(engine):
    config = Config()
    config.set_main_option("script_location", str(Path(schema.__file__).parent / "migrations"))
    config.attributes.update(engine_url=engine.url, postgres_schema="")
    await asyncio.to_thread(command.downgrade, config, "eval_0034")
    async with engine.connect() as connection:
        names = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
        assert DAT03B_TABLES.isdisjoint(names)
        assert PERFORMANCE_METRIC_REVISION_TABLE not in names
        assert await connection.run_sync(lambda conn: conn.exec_driver_sql("SELECT version_num FROM devpilot_alembic_version").scalar_one()) == "eval_0034"
    await asyncio.to_thread(command.upgrade, config, "head")
    async with engine.connect() as connection:
        names = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
        assert DAT03B_TABLES <= names
        assert PERFORMANCE_METRIC_REVISION_TABLE in names
        assert await connection.run_sync(lambda conn: conn.exec_driver_sql("SELECT version_num FROM devpilot_alembic_version").scalar_one()) == "eval_0036"

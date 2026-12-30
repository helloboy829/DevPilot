"""SQLite migration reversibility and metadata parity for PERF-02."""

import asyncio
import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.evaluation import schema, tables
from deerflow.config.database_config import DatabaseConfig


@pytest.mark.asyncio
async def test_performance_run_ledger_migration_is_reversible_and_matches_metadata(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'performance-run-ledger.db'}")
    try:
        await schema.upgrade_evaluation_schema(engine)
        async with engine.connect() as connection:
            names = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
            columns = await connection.run_sync(lambda conn: {item["name"] for item in inspect(conn).get_columns("evaluation_performance_runs")})
            unique_constraints = await connection.run_sync(lambda conn: inspect(conn).get_unique_constraints("evaluation_performance_runs"))
            triggers = await connection.run_sync(lambda conn: conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'trigger'").scalars().all())
            differences = await connection.run_sync(
                lambda conn: compare_metadata(
                    MigrationContext.configure(
                        conn,
                        opts={"include_object": lambda obj, name, kind, reflected, compared: not (kind == "table" and name == "devpilot_alembic_version")},
                    ),
                    tables.metadata,
                )
            )
        expected = {
            "evaluation_performance_runs",
            "evaluation_performance_dispatches",
            "evaluation_performance_response_artifacts",
            "evaluation_performance_run_audit",
            "evaluation_performance_metric_revisions",
            "evaluation_performance_matrix_selections",
            "evaluation_performance_evidence_access_grants",
        }
        assert expected <= names
        assert "matrix_slot_id" in columns
        assert any(item["name"] == "uq_evaluation_performance_run_matrix_slot" for item in unique_constraints)
        assert "tr_evaluation_performance_run_matrix_slot_immutable" in triggers
        assert "tr_evaluation_performance_matrix_selections_slot_immutable" in triggers
        assert "tr_evaluation_performance_matrix_selections_immutable_delete" in triggers
        assert differences == []

        def downgrade():
            config = Config()
            config.set_main_option("script_location", str(Path(schema.__file__).parent / "migrations"))
            config.attributes.update(engine_url=engine.url, postgres_schema="")
            command.downgrade(config, "eval_0024")

        await asyncio.to_thread(downgrade)
        async with engine.connect() as connection:
            names = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
        assert expected.isdisjoint(names)

        await schema.upgrade_evaluation_schema(engine)
        async with engine.connect() as connection:
            names = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
        assert expected <= names
    finally:
        await engine.dispose()


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URI"), reason="Dedicated PostgreSQL test server not configured")
@pytest.mark.asyncio
async def test_performance_run_ledger_postgresql_migration_is_reversible_and_matches_metadata():
    import psycopg
    from psycopg import sql

    source = make_url(os.environ["TEST_POSTGRES_URI"]).set(drivername="postgresql", database="postgres")
    admin_url = source.render_as_string(hide_password=False)
    database = "devpilot_perf_ledger_test_" + uuid4().hex

    def create():
        with psycopg.connect(admin_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))

    def drop():
        with psycopg.connect(admin_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(database)))

    await asyncio.to_thread(create)
    url = source.set(database=database).render_as_string(hide_password=False)
    engine = create_async_engine(DatabaseConfig(backend="postgres", postgres_url=url).app_sqlalchemy_url)
    try:
        await schema.upgrade_evaluation_schema(engine)
        async with engine.connect() as connection:
            differences = await connection.run_sync(
                lambda conn: compare_metadata(
                    MigrationContext.configure(
                        conn,
                        opts={"include_object": lambda obj, name, kind, reflected, compared: not (kind == "table" and name == "devpilot_alembic_version")},
                    ),
                    tables.metadata,
                )
            )
            assert differences == []
            assert (await connection.execute(text("SELECT version_num FROM devpilot_alembic_version"))).scalar_one() == "eval_0038"
            slot_trigger = (
                await connection.execute(text("SELECT tgname FROM pg_trigger WHERE tgrelid = 'evaluation_performance_runs'::regclass AND NOT tgisinternal AND tgname = 'tr_evaluation_performance_run_matrix_slot_immutable'"))
            ).scalar_one_or_none()
            assert slot_trigger == "tr_evaluation_performance_run_matrix_slot_immutable"
            slot_function = (await connection.execute(text("SELECT proname FROM pg_proc WHERE proname = 'reject_performance_matrix_slot_rebind'"))).scalar_one_or_none()
            assert slot_function == "reject_performance_matrix_slot_rebind"
            selection_triggers = (await connection.execute(text("SELECT tgname FROM pg_trigger WHERE tgrelid = 'evaluation_performance_matrix_selections'::regclass AND NOT tgisinternal"))).scalars().all()
            assert "tr_evaluation_performance_matrix_selections_slot_immutable" in selection_triggers
            assert "tr_evaluation_performance_matrix_selections_immutable_delete" in selection_triggers

        config = Config()
        config.set_main_option("script_location", str(Path(schema.__file__).parent / "migrations"))
        config.attributes.update(engine_url=engine.url, postgres_schema="")
        await asyncio.to_thread(command.downgrade, config, "eval_0026")
        async with engine.connect() as connection:
            names = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
            assert "evaluation_performance_evidence_access_grants" not in names
            assert (await connection.execute(text("SELECT version_num FROM devpilot_alembic_version"))).scalar_one() == "eval_0026"
            slot_trigger = (
                await connection.execute(text("SELECT tgname FROM pg_trigger WHERE tgrelid = 'evaluation_performance_runs'::regclass AND NOT tgisinternal AND tgname = 'tr_evaluation_performance_run_matrix_slot_immutable'"))
            ).scalar_one_or_none()
            slot_function = (await connection.execute(text("SELECT proname FROM pg_proc WHERE proname = 'reject_performance_matrix_slot_rebind'"))).scalar_one_or_none()
            assert slot_trigger is None
            assert slot_function is None
            selection_table = await connection.run_sync(lambda conn: inspect(conn).has_table("evaluation_performance_matrix_selections"))
            assert not selection_table

        await schema.upgrade_evaluation_schema(engine)
        async with engine.connect() as connection:
            assert (await connection.execute(text("SELECT version_num FROM devpilot_alembic_version"))).scalar_one() == "eval_0038"
    finally:
        await engine.dispose()
        await asyncio.to_thread(drop)

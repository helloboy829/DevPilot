from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import pytest_asyncio
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from app.evaluation import schema, tables

DAT02_TABLES = {
    "evaluation_input_revisions",
    "evaluation_reference_revisions",
    "evaluation_reference_decisions",
    "evaluation_reference_sets",
    "evaluation_reference_set_items",
}
LEGACY_TABLES = {"evaluation_datasets", "evaluation_samples", "evaluation_references", "evaluation_data_audit"}


@pytest_asyncio.fixture
async def engine(tmp_path):
    value = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'dat02-migration.db'}")
    try:
        yield value
    finally:
        await value.dispose()


def migration_config(url):
    config = Config()
    config.set_main_option("script_location", str(Path(schema.__file__).parent / "migrations"))
    config.attributes.update(engine_url=url, postgres_schema="")
    return config


async def table_names(engine) -> set[str]:
    async with engine.connect() as connection:
        return await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))


@pytest.mark.asyncio
async def test_dat02_migration_is_additive_and_reversible(engine):
    await schema.upgrade_evaluation_schema(engine)
    names_before = await table_names(engine)

    async with engine.connect() as connection:
        assert (await connection.execute(text("SELECT version_num FROM devpilot_alembic_version"))).scalar_one() == "eval_0034"
    assert DAT02_TABLES <= names_before
    assert LEGACY_TABLES <= names_before

    async with engine.begin() as connection:
        await connection.execute(text("INSERT INTO evaluation_projects (id, owner_id, name, created_at, result_revision) VALUES ('project-dat02', 'owner', 'project', 'now', 0)"))
        await connection.execute(
            text(
                "INSERT INTO evaluation_datasets "
                "(id, project_id, name, purpose, source, status, revision, sample_count, content_hash, created_at, frozen_at, frozen_by) "
                "VALUES ('dataset-dat02', 'project-dat02', 'legacy', 'baseline', '{}', 'draft', 1, 1, NULL, 'now', NULL, NULL)"
            )
        )

    async with engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO evaluation_input_revisions "
                "(id, project_id, dataset_id, revision, input_hash, sample_count, schema_version, created_by, created_at) "
                "VALUES ('input-r1', 'project-dat02', 'dataset-dat02', 1, "
                "'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 1, 'qa-input-snapshot.v2', 'owner', 'now')"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO evaluation_reference_sets "
                "(id, project_id, input_revision_id, revision, reference_set_hash, item_count, created_by, created_at) "
                "VALUES ('ref-set-r1', 'project-dat02', 'input-r1', 1, "
                "'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', 1, 'owner', 'now')"
            )
        )
        await connection.execute(
            text("INSERT INTO evaluation_reference_set_items (reference_set_id, project_id, sample_id, status, reference_revision_id, content_sha256) VALUES ('ref-set-r1', 'project-dat02', 'q1', 'not_provided', NULL, NULL)")
        )

    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(text("UPDATE evaluation_input_revisions SET input_hash = 'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc' WHERE id = 'input-r1'"))
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(text("DELETE FROM evaluation_reference_set_items WHERE reference_set_id = 'ref-set-r1'"))

    async with engine.connect() as connection:
        differences = await connection.run_sync(lambda conn: compare_metadata(MigrationContext.configure(conn, opts={"version_table": "devpilot_alembic_version"}), tables.metadata))
        assert differences == []
        immutable_triggers = await connection.execute(text("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'tr_evaluation_%_immutable_%'"))
        assert len(immutable_triggers.all()) == 10

    await asyncio.to_thread(command.downgrade, migration_config(engine.url), "eval_0033")
    names_after = await table_names(engine)
    assert DAT02_TABLES.isdisjoint(names_after)
    assert LEGACY_TABLES <= names_after
    async with engine.connect() as connection:
        assert (await connection.execute(text("SELECT id FROM evaluation_datasets WHERE id='dataset-dat02'"))).scalar_one() == "dataset-dat02"

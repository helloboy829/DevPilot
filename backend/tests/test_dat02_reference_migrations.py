from __future__ import annotations

import asyncio
import os
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import event, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from app.evaluation import schema, tables

DAT02_TABLES = {
    "evaluation_input_revisions",
    "evaluation_input_revision_samples",
    "evaluation_reference_revisions",
    "evaluation_reference_decisions",
    "evaluation_reference_sets",
    "evaluation_reference_set_items",
    "evaluation_reference_access_audit",
    "evaluation_dat02_operations",
    "evaluation_dat02_operation_claims",
    "evaluation_submission_snapshot_bindings",
}
LEGACY_TABLES = {"evaluation_datasets", "evaluation_samples", "evaluation_references", "evaluation_data_audit"}


@pytest_asyncio.fixture
async def engine(tmp_path):
    value = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'dat02-migration.db'}")

    @event.listens_for(value.sync_engine, "connect")
    def enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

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
async def test_dat02_v2_snapshot_schema_pins_input_and_reference_rows(engine):
    await schema.upgrade_evaluation_schema(engine)

    names = await table_names(engine)
    assert DAT02_TABLES <= names

    async with engine.connect() as connection:

        def inspect_contract(conn):
            inspector = inspect(conn)
            input_revisions = inspector.get_columns("evaluation_input_revisions")
            input_samples = inspector.get_columns("evaluation_input_revision_samples")
            reference_revisions = inspector.get_columns("evaluation_reference_revisions")
            reference_sets = inspector.get_columns("evaluation_reference_sets")
            access_audit = inspector.get_columns("evaluation_reference_access_audit")
            operations = inspector.get_columns("evaluation_dat02_operations")
            operation_claims = inspector.get_columns("evaluation_dat02_operation_claims")
            submission_bindings = inspector.get_columns("evaluation_submission_snapshot_bindings")
            return (
                {column["name"] for column in input_revisions},
                {column["name"] for column in input_samples},
                {column["name"] for column in reference_revisions},
                {column["name"] for column in reference_sets},
                {column["name"] for column in access_audit},
                {column["name"] for column in operations},
                {column["name"] for column in operation_claims},
                {column["name"] for column in submission_bindings},
                inspector.get_pk_constraint("evaluation_input_revision_samples"),
                inspector.get_unique_constraints("evaluation_input_revision_samples"),
                inspector.get_foreign_keys("evaluation_reference_set_items"),
            )

        input_revision_columns, input_columns, reference_columns, set_columns, audit_columns, operation_columns, operation_claim_columns, submission_binding_columns, sample_pk, sample_uniques, set_item_fks = await connection.run_sync(
            inspect_contract
        )

    assert {"operation_id", "source_dataset_hash", "input_hash", "revision", "sample_count"} <= input_revision_columns
    assert input_columns == {"input_revision_id", "project_id", "sample_id", "input", "source_ref", "slice_tag"}
    assert "status" not in reference_columns
    assert {"operation_id", "source_sha256", "content_sha256", "content_bytes", "artifact_id"} <= reference_columns
    assert "operation_id" in set_columns
    assert not ({"body", "plain_text", "expected", "content"} & audit_columns)
    assert {"operation_id", "operation_kind", "project_id", "resource_id", "resource_sha256", "request_sha256", "outcome", "receipt_sha256"} <= operation_columns
    assert not ({"body", "plain_text", "expected", "content"} & operation_columns)
    assert {"operation_id", "project_id", "operation_kind", "resource_id", "request_sha256", "actor_id", "created_at", "receipt_sha256"} <= operation_claim_columns
    assert not ({"body", "plain_text", "expected", "content"} & operation_claim_columns)
    assert submission_binding_columns == {
        "submission_id",
        "project_id",
        "input_revision_id",
        "input_hash",
        "reference_set_id",
        "reference_set_revision",
        "reference_set_hash",
    }
    assert set(sample_pk["constrained_columns"]) == {"input_revision_id", "sample_id"}
    assert any(set(item["column_names"]) == {"input_revision_id", "project_id", "sample_id"} for item in sample_uniques)
    assert any(set(fk["constrained_columns"]) >= {"input_revision_id", "project_id", "sample_id"} for fk in set_item_fks)


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URI"), reason="Dedicated PostgreSQL test server not configured")
@pytest.mark.asyncio
async def test_dat02_postgresql_migration_parity_and_reversible_upgrade():
    import psycopg
    from psycopg import sql as pg_sql

    from deerflow.config.database_config import DatabaseConfig

    source = make_url(os.environ["TEST_POSTGRES_URI"]).set(drivername="postgresql", database="postgres")
    admin_url = source.render_as_string(hide_password=False)
    database = "devpilot_dat02_test_" + uuid4().hex

    def create_database():
        with psycopg.connect(admin_url, autocommit=True) as connection:
            connection.execute(pg_sql.SQL("CREATE DATABASE {}").format(pg_sql.Identifier(database)))

    def drop_database():
        with psycopg.connect(admin_url, autocommit=True) as connection:
            connection.execute(pg_sql.SQL("DROP DATABASE {}").format(pg_sql.Identifier(database)))

    await asyncio.to_thread(create_database)
    url = source.set(database=database).render_as_string(hide_password=False)
    engine = create_async_engine(DatabaseConfig(backend="postgres", postgres_url=url).app_sqlalchemy_url)
    try:
        await schema.upgrade_evaluation_schema(engine)
        assert DAT02_TABLES <= await table_names(engine)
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
            for table_name in DAT02_TABLES:
                triggers = await connection.execute(
                    text("SELECT tgname FROM pg_trigger WHERE tgrelid = to_regclass(:table_name) AND NOT tgisinternal"),
                    {"table_name": table_name},
                )
                assert len(triggers.all()) == 2

        await asyncio.to_thread(command.downgrade, migration_config(engine.url), "eval_0033")
        assert DAT02_TABLES.isdisjoint(await table_names(engine))
        await schema.upgrade_evaluation_schema(engine)
        assert DAT02_TABLES <= await table_names(engine)
    finally:
        await engine.dispose()
        await asyncio.to_thread(drop_database)


@pytest.mark.asyncio
async def test_dat02_migration_is_additive_and_reversible(engine):
    await schema.upgrade_evaluation_schema(engine)
    names_before = await table_names(engine)

    async with engine.connect() as connection:
        assert (await connection.execute(text("SELECT version_num FROM devpilot_alembic_version"))).scalar_one() == "eval_0036"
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
                "(id, operation_id, project_id, dataset_id, revision, source_dataset_hash, input_hash, sample_count, schema_version, created_by, created_at) "
                "VALUES ('input-r1', '00000000-0000-4000-8000-000000000003', 'project-dat02', 'dataset-dat02', 1, "
                "'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', "
                "'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 1, 'qa-input-snapshot.v2', 'owner', 'now')"
            )
        )
        await connection.execute(
            text("INSERT INTO evaluation_input_revision_samples (input_revision_id, sample_id, project_id, input, source_ref, slice_tag) VALUES ('input-r1', 'q1', 'project-dat02', 'case input', 'source:fixture', 'default')")
        )
        await connection.execute(
            text(
                "INSERT INTO evaluation_reference_sets "
                "(id, operation_id, project_id, input_revision_id, revision, reference_set_hash, item_count, created_by, created_at) "
                "VALUES ('ref-set-r1', '00000000-0000-4000-8000-000000000004', 'project-dat02', 'input-r1', 1, "
                "'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', 1, 'owner', 'now')"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO evaluation_reference_set_items "
                "(reference_set_id, project_id, input_revision_id, sample_id, status, reference_revision_id, content_sha256) "
                "VALUES ('ref-set-r1', 'project-dat02', 'input-r1', 'q1', 'not_provided', NULL, NULL)"
            )
        )

    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(text("UPDATE evaluation_input_revisions SET input_hash = 'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc' WHERE id = 'input-r1'"))
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(text("DELETE FROM evaluation_reference_set_items WHERE reference_set_id = 'ref-set-r1'"))
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(text("UPDATE evaluation_input_revision_samples SET input = 'changed' WHERE input_revision_id = 'input-r1'"))

    async with engine.begin() as connection:
        await connection.execute(
            text("INSERT INTO evaluation_input_revision_samples (input_revision_id, sample_id, project_id, input, source_ref, slice_tag) VALUES ('input-r1', 'q2', 'project-dat02', 'second case', 'source:fixture', 'default')")
        )
        await connection.execute(
            text(
                "INSERT INTO evaluation_reference_revisions "
                "(id, operation_id, project_id, input_revision_id, sample_id, revision, content_sha256, content_bytes, artifact_id, source_sha256, created_by, created_at) "
                "VALUES ('ref-r1', '00000000-0000-4000-8000-000000000005', 'project-dat02', 'input-r1', 'q1', 1, "
                "'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc', 6, 'artifact-r1', "
                "'dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd', 'owner', 'now')"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO evaluation_reference_decisions "
                "(id, revision, project_id, reference_revision_id, content_sha256, decision, actor_id, reason, operation_id, receipt_sha256, created_at) "
                "VALUES ('decision-r1', 1, 'project-dat02', 'ref-r1', "
                "'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc', 'approved', 'reviewer', 'approved fixture', "
                "'00000000-0000-4000-8000-000000000001', 'eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee', 'now')"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO evaluation_reference_access_audit "
                "(id, project_id, reference_revision_id, content_sha256, actor_id, purpose, operation_id, outcome, created_at) "
                "VALUES ('access-r1', 'project-dat02', 'ref-r1', "
                "'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc', 'reviewer', 'reference_review', "
                "'00000000-0000-4000-8000-000000000002', 'allowed', 'now')"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO evaluation_dat02_operations "
                "(operation_id, project_id, operation_kind, resource_id, resource_sha256, request_sha256, actor_id, outcome, receipt_sha256, created_at) "
                "VALUES ('00000000-0000-4000-8000-000000000007', 'project-dat02', 'candidate_create', 'ref-r1', "
                "'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc', 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', 'owner', 'committed', "
                "'eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee', 'now')"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO evaluation_dat02_operation_claims "
                "(operation_id, project_id, operation_kind, resource_id, request_sha256, actor_id, created_at, receipt_sha256) "
                "VALUES ('00000000-0000-4000-8000-000000000008', 'project-dat02', 'candidate_create', 'ref-r2', "
                "'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', 'owner', 'now', "
                "'eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee')"
            )
        )

    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO evaluation_reference_set_items "
                    "(reference_set_id, project_id, input_revision_id, sample_id, status, reference_revision_id, content_sha256) "
                    "VALUES ('ref-set-r1', 'project-dat02', 'input-r1', 'q2', 'approved', 'ref-r1', "
                    "'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc')"
                )
            )
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(text("UPDATE evaluation_reference_revisions SET content_bytes = 7 WHERE id = 'ref-r1'"))
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(text("UPDATE evaluation_reference_sets SET item_count = 2 WHERE id = 'ref-set-r1'"))
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(text("UPDATE evaluation_reference_decisions SET decision = 'revoked' WHERE id = 'decision-r1'"))
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(text("UPDATE evaluation_reference_access_audit SET outcome = 'denied' WHERE id = 'access-r1'"))

    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(text("UPDATE evaluation_dat02_operations SET outcome = 'denied' WHERE operation_id = '00000000-0000-4000-8000-000000000007'"))
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(text("DELETE FROM evaluation_dat02_operation_claims WHERE operation_id = '00000000-0000-4000-8000-000000000008'"))

    async with engine.connect() as connection:
        differences = await connection.run_sync(lambda conn: compare_metadata(MigrationContext.configure(conn, opts={"version_table": "devpilot_alembic_version"}), tables.metadata))
        assert differences == []
        immutable_triggers = await connection.execute(text("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'tr_evaluation_%_immutable_%'"))
        assert len(immutable_triggers.all()) == 30

    await asyncio.to_thread(command.downgrade, migration_config(engine.url), "eval_0033")
    names_after = await table_names(engine)
    assert DAT02_TABLES.isdisjoint(names_after)
    assert LEGACY_TABLES <= names_after
    async with engine.connect() as connection:
        assert (await connection.execute(text("SELECT id FROM evaluation_datasets WHERE id='dataset-dat02'"))).scalar_one() == "dataset-dat02"

    await asyncio.to_thread(command.upgrade, migration_config(engine.url), "head")
    names_after_reupgrade = await table_names(engine)
    assert DAT02_TABLES <= names_after_reupgrade
    async with engine.connect() as connection:
        assert (await connection.execute(text("SELECT id FROM evaluation_datasets WHERE id='dataset-dat02'"))).scalar_one() == "dataset-dat02"

"""Additive, reversible schema contract for DAT-03A candidate persistence."""

import asyncio
import os
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from _migration_snapshot import snapshot_rows
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import event, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from app.evaluation import schema, tables

CANDIDATE_TABLES = {
    "material_candidate_revisions",
    "material_quality_reports",
    "material_candidate_content_receipts",
    "material_candidate_operations",
}
DAT02_TABLES = {
    "evaluation_input_revisions",
    "evaluation_reference_revisions",
    "evaluation_reference_decisions",
    "evaluation_reference_sets",
    "evaluation_reference_set_items",
}
LEGACY_TABLES = {
    "evaluation_datasets",
    "evaluation_samples",
    "evaluation_references",
    "evaluation_material_batches",
    "evaluation_material_components",
    "evaluation_material_artifacts",
    "evaluation_material_artifact_components",
    "evaluation_material_preview_receipts",
}


def migrate(url, target):
    config = Config()
    config.set_main_option("script_location", str(Path(schema.__file__).parent / "migrations"))
    config.attributes.update(engine_url=url, postgres_schema="")
    (command.downgrade if target in {"eval_0031", "eval_0032"} else command.upgrade)(config, target)


def describe(connection, names):
    inspector = inspect(connection)
    return {
        name: {
            "columns": [(column["name"], str(column["type"]), column["nullable"]) for column in inspector.get_columns(name)],
            "constraints": sorted(
                [
                    (item["name"], tuple(item.get("constrained_columns", ())), tuple(item.get("column_names", ())))
                    for item in [*inspector.get_check_constraints(name), *inspector.get_unique_constraints(name), *inspector.get_foreign_keys(name)]
                ],
                key=repr,
            ),
        }
        for name in names
    }


async def current_tables(engine):
    async with engine.connect() as connection:
        return await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))


@pytest.mark.asyncio
async def test_candidate_migration_is_additive_constrained_and_reversible(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'candidate-migration.db'}")
    try:
        await schema.upgrade_evaluation_schema(engine)
        await asyncio.to_thread(migrate, engine.url, "eval_0031")
        async with engine.begin() as connection:
            await connection.execute(text("INSERT INTO evaluation_material_batches (id, owner_id, name, status, component_count, created_at, updated_at) VALUES ('batch-a', 'owner-a', 'batch', 'open', 1, 'now', 'now')"))
            await connection.execute(text("INSERT INTO evaluation_material_components (batch_id, component_id, name, kind, purpose, status) VALUES ('batch-a', 'component-a', 'component', 'llm', 'evaluation', 'parsed')"))
            await connection.execute(
                text(
                    "INSERT INTO evaluation_material_artifacts "
                    "(id, batch_id, file_name, authorization_basis, purpose, sensitivity, retention_until, created_at) "
                    "VALUES ('artifact-a', 'batch-a', 'safe-name.txt', 'user_provided', 'evaluation', 'internal', '2099-01-01T00:00:00Z', 'now')"
                )
            )
            await connection.execute(text("INSERT INTO evaluation_material_artifact_components (batch_id, artifact_id, component_id) VALUES ('batch-a', 'artifact-a', 'component-a')"))
        names_before = await current_tables(engine)
        async with engine.connect() as connection:
            legacy_before = await connection.run_sync(lambda conn: describe(conn, LEGACY_TABLES))
            rows_before = await connection.run_sync(lambda conn: snapshot_rows(conn, [tables.metadata.tables[name] for name in LEGACY_TABLES]))

        await schema.upgrade_evaluation_schema(engine)
        names_at_head = await current_tables(engine)
        assert CANDIDATE_TABLES <= names_at_head
        assert names_at_head - names_before == CANDIDATE_TABLES | DAT02_TABLES
        async with engine.connect() as connection:
            trigger_names = await connection.execute(text("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'tr_material_candidate_register_%'"))
            assert {row[0] for row in trigger_names} == {
                "tr_material_candidate_register_create",
                "tr_material_candidate_register_open",
            }
        async with engine.connect() as connection:
            batch_owner_indexes = await connection.run_sync(lambda conn: inspect(conn).get_indexes("evaluation_material_batches"))
        assert any(index["name"] == "uq_evaluation_material_batch_id_owner" and index["unique"] for index in batch_owner_indexes)
        async with engine.connect() as connection:
            assert await connection.run_sync(lambda conn: describe(conn, LEGACY_TABLES)) == legacy_before
            assert await connection.run_sync(lambda conn: snapshot_rows(conn, [tables.metadata.tables[name] for name in LEGACY_TABLES])) == rows_before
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

            def verify_constraints(conn):
                inspector = inspect(conn)
                for table in CANDIDATE_TABLES:
                    assert inspector.get_check_constraints(table)
                    assert inspector.get_foreign_keys(table)
                candidate_unique = {constraint["name"] for constraint in inspector.get_unique_constraints("material_candidate_revisions")}
                assert "uq_material_candidate_revision_scope" in candidate_unique
                assert "uq_material_candidate_revisions_operation_id" in candidate_unique
                report_unique = {constraint["name"] for constraint in inspector.get_unique_constraints("material_quality_reports")}
                assert "uq_material_quality_candidate_rules" in report_unique
                receipt_pk = inspector.get_pk_constraint("material_candidate_content_receipts")
                assert receipt_pk["constrained_columns"] == ["operation_id"]

            await connection.run_sync(verify_constraints)
        await asyncio.to_thread(migrate, engine.url, "eval_0031")
        assert await current_tables(engine) == names_before
        async with engine.connect() as connection:
            remaining_triggers = await connection.execute(text("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'tr_material_candidate_register_%'"))
            assert remaining_triggers.all() == []
            batch_owner_indexes = await connection.run_sync(lambda conn: inspect(conn).get_indexes("evaluation_material_batches"))
        assert all(index["name"] != "uq_evaluation_material_batch_id_owner" for index in batch_owner_indexes)
        await schema.upgrade_evaluation_schema(engine)
        assert CANDIDATE_TABLES <= await current_tables(engine)
    finally:
        await engine.dispose()


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URI"), reason="Dedicated PostgreSQL test server not configured")
@pytest.mark.asyncio
async def test_candidate_migration_postgresql_parity_and_reversible_upgrade():
    import psycopg
    from psycopg import sql as pg_sql

    from deerflow.config.database_config import DatabaseConfig

    source = make_url(os.environ["TEST_POSTGRES_URI"]).set(drivername="postgresql", database="postgres")
    admin_url = source.render_as_string(hide_password=False)
    database = "devpilot_candidate_test_" + uuid4().hex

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
        await seed_candidate_report(engine)
        await assert_report_mutations_rejected(engine)
        async with engine.connect() as connection:
            trigger_names = await connection.execute(text("SELECT tgname FROM pg_trigger WHERE tgrelid='material_quality_reports'::regclass AND NOT tgisinternal"))
            assert {row[0] for row in trigger_names} == {
                "tr_material_quality_reports_no_update",
                "tr_material_quality_reports_no_delete",
            }
            names = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
            assert CANDIDATE_TABLES <= names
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
        await asyncio.to_thread(migrate, engine.url, "eval_0031")
        assert (await current_tables(engine)).isdisjoint(CANDIDATE_TABLES)
        async with engine.connect() as connection:
            assert (await connection.execute(text("SELECT to_regprocedure('reject_material_quality_report_mutation()')"))).scalar_one() is None
        await schema.upgrade_evaluation_schema(engine)
        assert CANDIDATE_TABLES <= await current_tables(engine)
        async with engine.connect() as connection:
            restored_triggers = await connection.execute(text("SELECT tgname FROM pg_trigger WHERE tgrelid='material_quality_reports'::regclass AND NOT tgisinternal"))
            assert len(restored_triggers.all()) == 2
    finally:
        await engine.dispose()
        await asyncio.to_thread(drop_database)


@pytest_asyncio.fixture
async def candidate_db(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'candidate-contract.db'}")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    await schema.upgrade_evaluation_schema(engine)
    async with engine.begin() as connection:
        await connection.execute(tables.material_batches.insert().values(id="batch-a", owner_id="owner-a", name="batch", status="open", component_count=1, created_at="now", updated_at="now"))
        await connection.execute(tables.material_components.insert().values(batch_id="batch-a", component_id="component-a", name="component", kind="llm", purpose="evaluation", status="parsed"))
        await connection.execute(
            tables.material_artifacts.insert().values(
                id="artifact-a", batch_id="batch-a", file_name="safe-name.txt", authorization_basis="user_provided", purpose="evaluation", sensitivity="internal", retention_until="2099-01-01T00:00:00Z", created_at="now"
            )
        )
    try:
        yield engine
    finally:
        await engine.dispose()


def candidate_values(owner_id="owner-a"):
    return {
        "id": "candidate-a",
        "batch_id": "batch-a",
        "component_id": "component-a",
        "candidate_kind": "input",
        "revision": 1,
        "operation_id": "00000000-0000-4000-8000-000000000001",
        "owner_id": owner_id,
        "artifact_id": "cand_0123456789abcdef0123456789abcdef",
        "content_sha256": "a" * 64,
        "size_bytes": 12,
        "key_version": "key-v1",
        "source_manifest_version": 1,
        "source_manifest_sha256": "c" * 64,
        "authorization_basis": "user_provided",
        "purpose": "evaluation",
        "sensitivity": "internal",
        "retention_until": "2099-01-01T00:00:00Z",
        "actor_id": owner_id,
        "created_at": "now",
        "linked_input_candidate_id": None,
        "linked_input_kind": None,
        "linked_input_revision": None,
        "linked_input_sha256": None,
    }


def report_values(candidate_content_sha256="a" * 64, candidate_kind="input", linked_input_sha256=None):
    return {
        "id": "report-a",
        "candidate_revision_id": "candidate-a",
        "candidate_revision": 1,
        "candidate_content_sha256": candidate_content_sha256,
        "candidate_kind": candidate_kind,
        "linked_input_sha256": linked_input_sha256,
        "rules_version": "rules-v1",
        "report_sha256": "b" * 64,
        "status": "pass",
        "issue_codes": [],
        "actor_id": "owner-a",
        "created_at": "now",
    }


async def seed_candidate_report(engine):
    async with engine.begin() as connection:
        await connection.execute(tables.material_batches.insert().values(id="batch-a", owner_id="owner-a", name="batch", status="open", component_count=1, created_at="now", updated_at="now"))
        await connection.execute(tables.material_components.insert().values(batch_id="batch-a", component_id="component-a", name="component", kind="llm", purpose="evaluation", status="parsed"))
        await connection.execute(
            tables.material_artifacts.insert().values(
                id="artifact-a", batch_id="batch-a", file_name="safe-name.txt", authorization_basis="user_provided", purpose="evaluation", sensitivity="internal", retention_until="2099-01-01T00:00:00Z", created_at="now"
            )
        )
        await connection.execute(tables.material_candidate_revisions.insert().values(**candidate_values()))
        await connection.execute(tables.material_quality_reports.insert().values(**report_values()))


async def assert_report_mutations_rejected(engine):
    async with engine.connect() as connection:
        for statement in (
            tables.material_quality_reports.update().where(tables.material_quality_reports.c.id == "report-a").values(status="warning"),
            tables.material_quality_reports.delete().where(tables.material_quality_reports.c.id == "report-a"),
        ):
            with pytest.raises(DBAPIError):
                async with connection.begin_nested():
                    await connection.execute(statement)
        status = await connection.scalar(select(tables.material_quality_reports.c.status).where(tables.material_quality_reports.c.id == "report-a"))
        assert status == "pass"
        await connection.rollback()


@pytest.mark.asyncio
async def test_quality_report_binds_encrypted_payload_hash_not_logical_candidate_hash(candidate_db):
    payload_hash = candidate_values()["content_sha256"]
    logical_candidate_hash = "d" * 64
    assert payload_hash != logical_candidate_hash
    async with candidate_db.begin() as connection:
        await connection.execute(tables.material_candidate_revisions.insert().values(**candidate_values()))
        valid_report = report_values(candidate_content_sha256=payload_hash)
        await connection.execute(tables.material_quality_reports.insert().values(**valid_report))
        mismatched_report = report_values(candidate_content_sha256=logical_candidate_hash)
        mismatched_report.update(id="report-b", rules_version="rules-v2")
        with pytest.raises(IntegrityError):
            async with connection.begin_nested():
                await connection.execute(tables.material_quality_reports.insert().values(**mismatched_report))


@pytest.mark.asyncio
async def test_candidate_artifact_id_is_encrypted_store_id_without_source_row(candidate_db):
    async with candidate_db.begin() as connection:
        await connection.execute(tables.material_candidate_revisions.insert().values(**candidate_values()))


@pytest.mark.asyncio
async def test_candidate_artifact_id_requires_lowercase_cand_hex(candidate_db):
    async with candidate_db.begin() as connection:
        with pytest.raises(IntegrityError):
            await connection.execute(tables.material_candidate_revisions.insert().values(**{**candidate_values(), "artifact_id": "artifact-a"}))


@pytest.mark.asyncio
async def test_candidate_owner_must_match_material_batch_owner(candidate_db):
    async with candidate_db.begin() as connection:
        with pytest.raises(IntegrityError):
            await connection.execute(tables.material_candidate_revisions.insert().values(**candidate_values(owner_id="owner-b")))


@pytest.mark.asyncio
async def test_candidate_metadata_has_no_plaintext_capable_manifest_column(candidate_db):
    async with candidate_db.connect() as connection:
        columns = await connection.run_sync(lambda conn: {column["name"] for column in inspect(conn).get_columns("material_candidate_revisions")})
    assert "source_manifest" not in columns
    assert {"source_manifest_version", "source_manifest_sha256"} <= columns


@pytest.mark.asyncio
async def test_quality_reports_reject_update_and_delete_and_downgrade_drops_guards(candidate_db):
    async with candidate_db.begin() as connection:
        await connection.execute(tables.material_candidate_revisions.insert().values(**candidate_values()))
        await connection.execute(tables.material_quality_reports.insert().values(**report_values()))
    await assert_report_mutations_rejected(candidate_db)

    async with candidate_db.connect() as connection:
        trigger_names = await connection.execute(text("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'tr_material_quality_reports_%'"))
        assert {row[0] for row in trigger_names} == {
            "tr_material_quality_reports_no_update",
            "tr_material_quality_reports_no_delete",
        }

    await asyncio.to_thread(migrate, candidate_db.url, "eval_0031")
    async with candidate_db.connect() as connection:
        remaining = await connection.execute(text("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'tr_material_quality_reports_%'"))
        assert remaining.all() == []
    await schema.upgrade_evaluation_schema(candidate_db)
    async with candidate_db.connect() as connection:
        restored = await connection.execute(text("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'tr_material_quality_reports_%'"))
        assert len(restored.all()) == 2


@pytest.mark.asyncio
async def test_operation_registry_backfills_and_atomically_rejects_cross_kind_reuse(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'candidate-operation-registry.db'}")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    try:
        await schema.upgrade_evaluation_schema(engine)
        await asyncio.to_thread(migrate, engine.url, "eval_0032")
        async with engine.begin() as connection:
            await connection.execute(tables.material_batches.insert().values(id="batch-a", owner_id="owner-a", name="batch", status="open", component_count=1, created_at="now", updated_at="now"))
            await connection.execute(tables.material_components.insert().values(batch_id="batch-a", component_id="component-a", name="component", kind="llm", purpose="evaluation", status="parsed"))
            await connection.execute(tables.material_candidate_revisions.insert().values(**candidate_values()))
            await connection.execute(
                tables.material_candidate_content_receipts.insert().values(
                    operation_id="00000000-0000-4000-8000-000000000002", candidate_revision_id="candidate-a", owner_id="owner-a", content_sha256="a" * 64, actor_id="owner-a", created_at="now"
                )
            )

        await schema.upgrade_evaluation_schema(engine)
        async with engine.connect() as connection:
            rows = await connection.execute(
                select(tables.material_candidate_operations.c.operation_id, tables.material_candidate_operations.c.operation_kind, tables.material_candidate_operations.c.owner_id).order_by(
                    tables.material_candidate_operations.c.operation_id
                )
            )
            assert rows.all() == [
                ("00000000-0000-4000-8000-000000000001", "candidate_create", "owner-a"),
                ("00000000-0000-4000-8000-000000000002", "content_open", "owner-a"),
            ]

        reuse = "00000000-0000-4000-8000-000000000003"
        candidate = {**candidate_values(), "id": "candidate-b", "revision": 2, "operation_id": reuse, "artifact_id": "cand_" + "b" * 32}
        async with engine.begin() as connection:
            await connection.execute(tables.material_candidate_revisions.insert().values(**candidate))
        async with engine.begin() as connection:
            with pytest.raises(IntegrityError):
                await connection.execute(tables.material_candidate_content_receipts.insert().values(operation_id=reuse, candidate_revision_id="candidate-a", owner_id="owner-a", content_sha256="a" * 64, actor_id="owner-a", created_at="now"))
        async with engine.connect() as connection:
            registered = await connection.execute(select(tables.material_candidate_operations.c.operation_kind).where(tables.material_candidate_operations.c.operation_id == reuse))
            assert registered.scalar_one() == "candidate_create"
            conflicting_receipt = await connection.execute(select(tables.material_candidate_content_receipts.c.operation_id).where(tables.material_candidate_content_receipts.c.operation_id == reuse))
            assert conflicting_receipt.first() is None
    finally:
        await engine.dispose()

"""Add append-only DAT-03B review and single-project archive records."""

import sqlalchemy as sa
from alembic import op

revision = "eval_0035"
down_revision = "eval_0034"
branch_labels = None
depends_on = None

IMMUTABLE_TABLES = (
    "evaluation_material_candidate_review_decisions",
    "evaluation_material_build_operations",
    "evaluation_material_batch_archives",
    "evaluation_material_component_archives",
)


def _create_immutability_guards() -> None:
    bind = op.get_bind()
    for table_name in IMMUTABLE_TABLES:
        for action in ("UPDATE", "DELETE"):
            suffix = action.lower()
            trigger = f"tr_{table_name}_immutable_{suffix}"
            if bind.dialect.name == "sqlite":
                op.execute(f"CREATE TRIGGER {trigger} BEFORE {action} ON {table_name} BEGIN SELECT RAISE(ABORT, '{table_name} is append-only'); END")
            elif bind.dialect.name == "postgresql":
                function = f"reject_{table_name}_{suffix}"
                op.execute(f"CREATE FUNCTION {function}() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION '{table_name} is append-only'; END; $$")
                op.execute(f"CREATE TRIGGER {trigger} BEFORE {action} ON {table_name} FOR EACH ROW EXECUTE FUNCTION {function}()")


def _drop_immutability_guards() -> None:
    bind = op.get_bind()
    for table_name in reversed(IMMUTABLE_TABLES):
        for action in ("DELETE", "UPDATE"):
            suffix = action.lower()
            trigger = f"tr_{table_name}_immutable_{suffix}"
            if bind.dialect.name == "sqlite":
                op.execute(f"DROP TRIGGER IF EXISTS {trigger}")
            elif bind.dialect.name == "postgresql":
                op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {table_name}")
                op.execute(f"DROP FUNCTION IF EXISTS reject_{table_name}_{suffix}()")


def upgrade():
    op.create_table(
        "evaluation_material_candidate_review_decisions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("operation_id", sa.String(36), nullable=False, unique=True),
        sa.Column("batch_id", sa.String(32), nullable=False),
        sa.Column("component_id", sa.String(80), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("decision", sa.String(24), nullable=False),
        sa.Column("candidate_revision_id", sa.String(32)),
        sa.Column("candidate_revision", sa.Integer),
        sa.Column("candidate_sha256", sa.String(64)),
        sa.Column("quality_report_sha256", sa.String(64)),
        sa.Column("project_id", sa.String(64)),
        sa.Column("project_component_id", sa.String(64)),
        sa.Column("reason", sa.String(1000), nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=False),
        sa.Column("request_sha256", sa.String(64), nullable=False),
        sa.Column("receipt_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(["batch_id", "owner_id"], ["evaluation_material_batches.id", "evaluation_material_batches.owner_id"], name="fk_material_review_batch_owner"),
        sa.ForeignKeyConstraint(["batch_id", "component_id"], ["evaluation_material_components.batch_id", "evaluation_material_components.component_id"], name="fk_material_review_component"),
        sa.ForeignKeyConstraint(["candidate_revision_id"], ["material_candidate_revisions.id"], name="fk_material_review_candidate"),
        sa.ForeignKeyConstraint(["project_id", "project_component_id"], ["evaluation_project_components.project_id", "evaluation_project_components.id"], name="fk_material_review_project_component"),
        sa.UniqueConstraint("batch_id", "component_id", "revision", name="uq_material_review_component_revision"),
        sa.CheckConstraint("revision > 0", name="ck_material_review_revision"),
        sa.CheckConstraint("decision IN ('approved','rejected','changes_requested','excluded')", name="ck_material_review_decision"),
        sa.CheckConstraint("length(operation_id) = 36", name="ck_material_review_operation"),
        sa.CheckConstraint("length(request_sha256) = 64 AND request_sha256 = lower(request_sha256)", name="ck_material_review_request_hash"),
        sa.CheckConstraint("length(receipt_sha256) = 64 AND receipt_sha256 = lower(receipt_sha256)", name="ck_material_review_receipt_hash"),
        sa.CheckConstraint(
            (
                "((decision = 'excluded') AND candidate_revision_id IS NULL AND candidate_revision IS NULL "
                "AND candidate_sha256 IS NULL AND quality_report_sha256 IS NULL "
                "AND project_id IS NULL AND project_component_id IS NULL) OR "
                "((decision <> 'excluded') AND candidate_revision_id IS NOT NULL AND candidate_revision > 0 "
                "AND length(candidate_sha256) = 64 AND candidate_sha256 = lower(candidate_sha256) "
                "AND length(quality_report_sha256) = 64 AND quality_report_sha256 = lower(quality_report_sha256) "
                "AND project_id IS NOT NULL AND project_component_id IS NOT NULL)"
            ),
            name="ck_material_review_binding",
        ),
    )
    op.create_index("ix_material_review_batch_component_revision", "evaluation_material_candidate_review_decisions", ["batch_id", "component_id", "revision"])

    op.create_table(
        "evaluation_material_build_operations",
        sa.Column("operation_id", sa.String(36), primary_key=True),
        sa.Column("operation_kind", sa.String(24), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("batch_id", sa.String(32), nullable=False),
        sa.Column("resource_id", sa.String(32), nullable=False),
        sa.Column("request_sha256", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("receipt_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(["batch_id", "owner_id"], ["evaluation_material_batches.id", "evaluation_material_batches.owner_id"], name="fk_material_build_operation_batch_owner"),
        sa.CheckConstraint("operation_kind IN ('review_decision','batch_archive')", name="ck_material_build_operation_kind"),
        sa.CheckConstraint("outcome = 'committed'", name="ck_material_build_operation_outcome"),
        sa.CheckConstraint("length(operation_id) = 36", name="ck_material_build_operation_id"),
        sa.CheckConstraint("length(request_sha256) = 64 AND request_sha256 = lower(request_sha256)", name="ck_material_build_operation_request_hash"),
        sa.CheckConstraint("length(receipt_sha256) = 64 AND receipt_sha256 = lower(receipt_sha256)", name="ck_material_build_operation_receipt_hash"),
    )
    op.create_index("ix_material_build_operation_batch", "evaluation_material_build_operations", ["batch_id", "created_at"])

    op.create_table(
        "evaluation_material_batch_archives",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("batch_id", sa.String(32), nullable=False, unique=True),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("operation_id", sa.String(36), nullable=False, unique=True),
        sa.Column("project_id", sa.String(64), sa.ForeignKey("evaluation_projects.id"), nullable=False),
        sa.Column("manifest_component_count", sa.Integer, nullable=False),
        sa.Column("included_component_count", sa.Integer, nullable=False),
        sa.Column("excluded_component_count", sa.Integer, nullable=False),
        sa.Column("unarchived_reference_candidate_count", sa.Integer, nullable=False),
        sa.Column("archive_sha256", sa.String(64), nullable=False),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(["batch_id", "owner_id"], ["evaluation_material_batches.id", "evaluation_material_batches.owner_id"], name="fk_material_batch_archive_owner"),
        sa.CheckConstraint("manifest_component_count BETWEEN 1 AND 10000", name="ck_material_batch_archive_manifest_count"),
        sa.CheckConstraint("included_component_count >= 1 AND excluded_component_count >= 0 AND included_component_count + excluded_component_count = manifest_component_count", name="ck_material_batch_archive_denominator"),
        sa.CheckConstraint("unarchived_reference_candidate_count >= 0", name="ck_material_batch_archive_reference_count"),
        sa.CheckConstraint("length(archive_sha256) = 64 AND archive_sha256 = lower(archive_sha256)", name="ck_material_batch_archive_hash"),
    )
    op.create_index("ix_material_batch_archive_project", "evaluation_material_batch_archives", ["project_id", "created_at"])

    op.create_table(
        "evaluation_material_component_archives",
        sa.Column("archive_id", sa.String(32), sa.ForeignKey("evaluation_material_batch_archives.id"), primary_key=True),
        sa.Column("batch_id", sa.String(32), nullable=False),
        sa.Column("component_id", sa.String(80), primary_key=True),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("project_component_id", sa.String(64)),
        sa.Column("dataset_id", sa.String(64), sa.ForeignKey("evaluation_datasets.id")),
        sa.Column("review_decision_id", sa.String(32), sa.ForeignKey("evaluation_material_candidate_review_decisions.id"), nullable=False),
        sa.Column("candidate_revision_id", sa.String(32)),
        sa.Column("candidate_sha256", sa.String(64)),
        sa.Column("dataset_revision", sa.Integer),
        sa.Column("dataset_hash", sa.String(64)),
        sa.Column("reason", sa.String(1000), nullable=False),
        sa.ForeignKeyConstraint(["batch_id", "component_id"], ["evaluation_material_components.batch_id", "evaluation_material_components.component_id"], name="fk_material_component_archive_manifest"),
        sa.ForeignKeyConstraint(["project_id", "project_component_id"], ["evaluation_project_components.project_id", "evaluation_project_components.id"], name="fk_material_component_archive_project_component"),
        sa.ForeignKeyConstraint(["candidate_revision_id", "candidate_sha256"], ["material_candidate_revisions.id", "material_candidate_revisions.content_sha256"], name="fk_material_component_archive_candidate"),
        sa.UniqueConstraint("dataset_id", name="uq_material_component_archive_dataset"),
        sa.CheckConstraint("outcome IN ('included','excluded')", name="ck_material_component_archive_outcome"),
        sa.CheckConstraint(
            (
                "(outcome = 'included' AND project_component_id IS NOT NULL AND dataset_id IS NOT NULL "
                "AND candidate_revision_id IS NOT NULL AND length(candidate_sha256) = 64 "
                "AND dataset_revision >= 1 AND length(dataset_hash) = 64) OR "
                "(outcome = 'excluded' AND project_component_id IS NULL AND dataset_id IS NULL "
                "AND candidate_revision_id IS NULL AND candidate_sha256 IS NULL "
                "AND dataset_revision IS NULL AND dataset_hash IS NULL)"
            ),
            name="ck_material_component_archive_binding",
        ),
        sa.CheckConstraint("length(project_id) BETWEEN 1 AND 64", name="ck_material_component_archive_project"),
    )
    _create_immutability_guards()


def downgrade():
    _drop_immutability_guards()
    op.drop_table("evaluation_material_component_archives")
    op.drop_index("ix_material_batch_archive_project", table_name="evaluation_material_batch_archives")
    op.drop_table("evaluation_material_batch_archives")
    op.drop_index("ix_material_build_operation_batch", table_name="evaluation_material_build_operations")
    op.drop_table("evaluation_material_build_operations")
    op.drop_index("ix_material_review_batch_component_revision", table_name="evaluation_material_candidate_review_decisions")
    op.drop_table("evaluation_material_candidate_review_decisions")

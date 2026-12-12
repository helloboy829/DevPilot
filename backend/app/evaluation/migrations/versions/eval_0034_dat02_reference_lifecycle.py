"""Add immutable DAT-02 input/reference snapshots and decision ledgers."""

import sqlalchemy as sa
from alembic import op

revision = "eval_0034"
down_revision = "eval_0033"
branch_labels = None
depends_on = None


def _create_immutability_guards(table_names: tuple[str, ...]) -> None:
    bind = op.get_bind()
    for table_name in table_names:
        for action in ("UPDATE", "DELETE"):
            suffix = action.lower()
            trigger = f"tr_{table_name}_immutable_{suffix}"
            if bind.dialect.name == "sqlite":
                op.execute(f"CREATE TRIGGER {trigger} BEFORE {action} ON {table_name} BEGIN SELECT RAISE(ABORT, '{table_name} is append-only'); END")
            elif bind.dialect.name == "postgresql":
                function = f"reject_{table_name}_{suffix}"
                op.execute(f"CREATE FUNCTION {function}() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION '{table_name} is append-only'; END; $$")
                op.execute(f"CREATE TRIGGER {trigger} BEFORE {action} ON {table_name} FOR EACH ROW EXECUTE FUNCTION {function}()")


def upgrade():
    op.create_table(
        "evaluation_input_revisions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("dataset_id", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("sample_count", sa.Integer, nullable=False),
        sa.Column("schema_version", sa.String(32), nullable=False),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(["project_id", "dataset_id"], ["evaluation_datasets.project_id", "evaluation_datasets.id"], name="fk_eval_input_revision_dataset"),
        sa.UniqueConstraint("dataset_id", "revision", name="uq_eval_input_revision_number"),
        sa.UniqueConstraint("id", "project_id", name="uq_eval_input_revision_project"),
        sa.UniqueConstraint("id", "input_hash", name="uq_eval_input_revision_hash"),
        sa.CheckConstraint("revision >= 1 AND sample_count BETWEEN 1 AND 500", name="ck_eval_input_revision_counts"),
        sa.CheckConstraint("length(input_hash) = 64 AND input_hash = lower(input_hash)", name="ck_eval_input_revision_hash"),
    )
    op.create_index("ix_eval_input_revision_dataset", "evaluation_input_revisions", ["project_id", "dataset_id", "revision"])

    op.create_table(
        "evaluation_reference_revisions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("input_revision_id", sa.String(64), nullable=False),
        sa.Column("sample_id", sa.String(80), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=True),
        sa.Column("content_bytes", sa.Integer, nullable=True),
        sa.Column("artifact_id", sa.String(64), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(["input_revision_id", "project_id"], ["evaluation_input_revisions.id", "evaluation_input_revisions.project_id"], name="fk_eval_reference_revision_input"),
        sa.UniqueConstraint("input_revision_id", "sample_id", "revision", name="uq_eval_reference_revision_number"),
        sa.UniqueConstraint("id", "project_id", "content_sha256", name="uq_eval_reference_revision_hash_binding"),
        sa.CheckConstraint("revision >= 1", name="ck_eval_reference_revision_number"),
        sa.CheckConstraint("status IN ('not_provided','candidate','approved','rejected')", name="ck_eval_reference_revision_status"),
        sa.CheckConstraint(
            (
                "(status = 'not_provided' AND content_sha256 IS NULL AND content_bytes IS NULL AND artifact_id IS NULL) OR "
                "(status <> 'not_provided' AND content_sha256 IS NOT NULL AND length(content_sha256) = 64 "
                "AND content_sha256 = lower(content_sha256) AND content_bytes BETWEEN 1 AND 1048576 "
                "AND artifact_id IS NOT NULL)"
            ),
            name="ck_eval_reference_revision_content",
        ),
    )
    op.create_index("ix_eval_reference_revision_input_sample", "evaluation_reference_revisions", ["input_revision_id", "sample_id", "revision"])

    op.create_table(
        "evaluation_reference_decisions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("reference_revision_id", sa.String(64), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=False),
        sa.Column("operation_id", sa.String(36), nullable=False),
        sa.Column("receipt_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(
            ["reference_revision_id", "project_id", "content_sha256"],
            ["evaluation_reference_revisions.id", "evaluation_reference_revisions.project_id", "evaluation_reference_revisions.content_sha256"],
            name="fk_eval_reference_decision_revision_hash",
        ),
        sa.UniqueConstraint("operation_id", name="uq_eval_reference_decision_operation"),
        sa.CheckConstraint("decision IN ('approved','rejected','revoked')", name="ck_eval_reference_decision_kind"),
        sa.CheckConstraint("length(content_sha256) = 64 AND content_sha256 = lower(content_sha256)", name="ck_eval_reference_decision_content_hash"),
        sa.CheckConstraint("length(receipt_sha256) = 64 AND receipt_sha256 = lower(receipt_sha256)", name="ck_eval_reference_decision_receipt_hash"),
    )
    op.create_index("ix_eval_reference_decision_revision_time", "evaluation_reference_decisions", ["reference_revision_id", "created_at"])

    op.create_table(
        "evaluation_reference_sets",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("input_revision_id", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("reference_set_hash", sa.String(64), nullable=False),
        sa.Column("item_count", sa.Integer, nullable=False),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(["input_revision_id", "project_id"], ["evaluation_input_revisions.id", "evaluation_input_revisions.project_id"], name="fk_eval_reference_set_input"),
        sa.UniqueConstraint("input_revision_id", "revision", name="uq_eval_reference_set_revision"),
        sa.UniqueConstraint("id", "project_id", name="uq_eval_reference_set_project"),
        sa.UniqueConstraint("id", "project_id", "reference_set_hash", name="uq_eval_reference_set_hash_binding"),
        sa.CheckConstraint("revision >= 1 AND item_count BETWEEN 1 AND 500", name="ck_eval_reference_set_counts"),
        sa.CheckConstraint("length(reference_set_hash) = 64 AND reference_set_hash = lower(reference_set_hash)", name="ck_eval_reference_set_hash"),
    )

    op.create_table(
        "evaluation_reference_set_items",
        sa.Column("reference_set_id", sa.String(64), primary_key=True),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("sample_id", sa.String(80), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reference_revision_id", sa.String(64), nullable=True),
        sa.Column("content_sha256", sa.String(64), nullable=True),
        sa.ForeignKeyConstraint(["reference_set_id", "project_id"], ["evaluation_reference_sets.id", "evaluation_reference_sets.project_id"], name="fk_eval_reference_set_item_set"),
        sa.ForeignKeyConstraint(
            ["reference_revision_id", "project_id", "content_sha256"],
            ["evaluation_reference_revisions.id", "evaluation_reference_revisions.project_id", "evaluation_reference_revisions.content_sha256"],
            name="fk_eval_reference_set_item_revision",
        ),
        sa.CheckConstraint("status IN ('not_provided','candidate','approved','rejected')", name="ck_eval_reference_set_item_status"),
        sa.CheckConstraint(
            "(status = 'not_provided' AND reference_revision_id IS NULL AND content_sha256 IS NULL) OR (status <> 'not_provided' AND reference_revision_id IS NOT NULL AND content_sha256 IS NOT NULL)",
            name="ck_eval_reference_set_item_binding",
        ),
    )

    immutable_tables = (
        "evaluation_input_revisions",
        "evaluation_reference_revisions",
        "evaluation_reference_decisions",
        "evaluation_reference_sets",
        "evaluation_reference_set_items",
    )
    _create_immutability_guards(immutable_tables)


def downgrade():
    bind = op.get_bind()
    immutable_tables = (
        "evaluation_input_revisions",
        "evaluation_reference_revisions",
        "evaluation_reference_decisions",
        "evaluation_reference_sets",
        "evaluation_reference_set_items",
    )
    for table_name in immutable_tables:
        for action in ("UPDATE", "DELETE"):
            suffix = action.lower()
            trigger = f"tr_{table_name}_immutable_{suffix}"
            if bind.dialect.name == "sqlite":
                op.execute(f"DROP TRIGGER IF EXISTS {trigger}")
            elif bind.dialect.name == "postgresql":
                op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {table_name}")
                op.execute(f"DROP FUNCTION IF EXISTS reject_{table_name}_{suffix}()")
    op.drop_table("evaluation_reference_set_items")
    op.drop_table("evaluation_reference_sets")
    op.drop_index("ix_eval_reference_decision_revision_time", table_name="evaluation_reference_decisions")
    op.drop_table("evaluation_reference_decisions")
    op.drop_index("ix_eval_reference_revision_input_sample", table_name="evaluation_reference_revisions")
    op.drop_table("evaluation_reference_revisions")
    op.drop_index("ix_eval_input_revision_dataset", table_name="evaluation_input_revisions")
    op.drop_table("evaluation_input_revisions")

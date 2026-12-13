"""Add immutable DAT-02 input/reference snapshots and decision ledgers."""

import sqlalchemy as sa
from alembic import op

revision = "eval_0034"
down_revision = "eval_0033"
branch_labels = None
depends_on = None

IMMUTABLE_TABLES = (
    "evaluation_input_revisions",
    "evaluation_input_revision_samples",
    "evaluation_reference_revisions",
    "evaluation_reference_decisions",
    "evaluation_reference_sets",
    "evaluation_reference_set_items",
    "evaluation_reference_access_audit",
    "evaluation_submission_snapshot_bindings",
    "evaluation_dat02_operations",
    "evaluation_dat02_operation_claims",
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


def upgrade():
    op.create_table(
        "evaluation_input_revisions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("operation_id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("dataset_id", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("source_dataset_hash", sa.String(64), nullable=False),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("sample_count", sa.Integer, nullable=False),
        sa.Column("schema_version", sa.String(32), nullable=False),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "dataset_id"],
            ["evaluation_datasets.project_id", "evaluation_datasets.id"],
            name="fk_eval_input_revision_dataset",
        ),
        sa.UniqueConstraint("operation_id", name="uq_eval_input_revision_operation"),
        sa.UniqueConstraint("dataset_id", "revision", name="uq_eval_input_revision_number"),
        sa.UniqueConstraint("id", "project_id", name="uq_eval_input_revision_project"),
        sa.UniqueConstraint("id", "project_id", "input_hash", name="uq_eval_input_revision_project_hash"),
        sa.CheckConstraint("revision >= 1 AND sample_count BETWEEN 1 AND 500", name="ck_eval_input_revision_counts"),
        sa.CheckConstraint("length(operation_id) = 36", name="ck_eval_input_revision_operation"),
        sa.CheckConstraint("schema_version = 'qa-input-snapshot.v2'", name="ck_eval_input_revision_schema"),
        sa.CheckConstraint("length(source_dataset_hash) = 64 AND source_dataset_hash = lower(source_dataset_hash)", name="ck_eval_input_revision_source_hash"),
        sa.CheckConstraint(
            "length(input_hash) = 64 AND input_hash = lower(input_hash)",
            name="ck_eval_input_revision_hash",
        ),
    )
    op.create_index(
        "ix_eval_input_revision_dataset",
        "evaluation_input_revisions",
        ["project_id", "dataset_id", "revision"],
    )

    op.create_table(
        "evaluation_input_revision_samples",
        sa.Column("input_revision_id", sa.String(64), primary_key=True),
        sa.Column("sample_id", sa.String(80), primary_key=True),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("input", sa.Text, nullable=False),
        sa.Column("source_ref", sa.String(500), nullable=False),
        sa.Column("slice_tag", sa.String(80), nullable=False),
        sa.ForeignKeyConstraint(
            ["input_revision_id", "project_id"],
            ["evaluation_input_revisions.id", "evaluation_input_revisions.project_id"],
            name="fk_eval_input_sample_revision",
        ),
        sa.UniqueConstraint("input_revision_id", "project_id", "sample_id", name="uq_eval_input_sample_project_case"),
        sa.CheckConstraint("length(sample_id) BETWEEN 1 AND 80", name="ck_eval_input_sample_id"),
        sa.CheckConstraint("length(input) BETWEEN 1 AND 10000", name="ck_eval_input_sample_input"),
        sa.CheckConstraint("length(source_ref) BETWEEN 1 AND 500", name="ck_eval_input_sample_source_ref"),
        sa.CheckConstraint("length(slice_tag) BETWEEN 1 AND 80", name="ck_eval_input_sample_slice_tag"),
    )

    op.create_table(
        "evaluation_reference_revisions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("operation_id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("input_revision_id", sa.String(64), nullable=False),
        sa.Column("sample_id", sa.String(80), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("content_bytes", sa.Integer, nullable=False),
        sa.Column("artifact_id", sa.String(64), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(
            ["input_revision_id", "project_id", "sample_id"],
            [
                "evaluation_input_revision_samples.input_revision_id",
                "evaluation_input_revision_samples.project_id",
                "evaluation_input_revision_samples.sample_id",
            ],
            name="fk_eval_reference_revision_input_sample",
        ),
        sa.UniqueConstraint("operation_id", name="uq_eval_reference_revision_operation"),
        sa.UniqueConstraint("input_revision_id", "sample_id", "revision", name="uq_eval_reference_revision_number"),
        sa.UniqueConstraint("id", "project_id", "content_sha256", name="uq_eval_reference_revision_hash_binding"),
        sa.UniqueConstraint(
            "id",
            "project_id",
            "input_revision_id",
            "sample_id",
            "content_sha256",
            name="uq_eval_reference_revision_exact_binding",
        ),
        sa.CheckConstraint("length(operation_id) = 36", name="ck_eval_reference_revision_operation"),
        sa.CheckConstraint("revision >= 1", name="ck_eval_reference_revision_number"),
        sa.CheckConstraint("content_bytes BETWEEN 1 AND 1048576", name="ck_eval_reference_revision_content_bytes"),
        sa.CheckConstraint(
            "length(content_sha256) = 64 AND content_sha256 = lower(content_sha256)",
            name="ck_eval_reference_revision_content_hash",
        ),
        sa.CheckConstraint(
            "length(source_sha256) = 64 AND source_sha256 = lower(source_sha256)",
            name="ck_eval_reference_revision_source_hash",
        ),
    )
    op.create_index(
        "ix_eval_reference_revision_input_sample",
        "evaluation_reference_revisions",
        ["input_revision_id", "sample_id", "revision"],
    )

    op.create_table(
        "evaluation_reference_decisions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("revision", sa.Integer, nullable=False),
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
            [
                "evaluation_reference_revisions.id",
                "evaluation_reference_revisions.project_id",
                "evaluation_reference_revisions.content_sha256",
            ],
            name="fk_eval_reference_decision_revision_hash",
        ),
        sa.UniqueConstraint("operation_id", name="uq_eval_reference_decision_operation"),
        sa.UniqueConstraint("reference_revision_id", "revision", name="uq_eval_reference_decision_revision"),
        sa.CheckConstraint("revision >= 1", name="ck_eval_reference_decision_revision"),
        sa.CheckConstraint("length(operation_id) = 36", name="ck_eval_reference_decision_operation"),
        sa.CheckConstraint("decision IN ('approved','rejected','revoked')", name="ck_eval_reference_decision_kind"),
        sa.CheckConstraint(
            "length(content_sha256) = 64 AND content_sha256 = lower(content_sha256)",
            name="ck_eval_reference_decision_content_hash",
        ),
        sa.CheckConstraint(
            "length(receipt_sha256) = 64 AND receipt_sha256 = lower(receipt_sha256)",
            name="ck_eval_reference_decision_receipt_hash",
        ),
    )
    op.create_index(
        "ix_eval_reference_decision_revision_time",
        "evaluation_reference_decisions",
        ["reference_revision_id", "created_at"],
    )

    op.create_table(
        "evaluation_reference_sets",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("operation_id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("input_revision_id", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("reference_set_hash", sa.String(64), nullable=False),
        sa.Column("item_count", sa.Integer, nullable=False),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(
            ["input_revision_id", "project_id"],
            ["evaluation_input_revisions.id", "evaluation_input_revisions.project_id"],
            name="fk_eval_reference_set_input",
        ),
        sa.UniqueConstraint("operation_id", name="uq_eval_reference_set_operation"),
        sa.UniqueConstraint("input_revision_id", "revision", name="uq_eval_reference_set_revision"),
        sa.UniqueConstraint("id", "project_id", "input_revision_id", name="uq_eval_reference_set_exact_input"),
        sa.UniqueConstraint("id", "project_id", "reference_set_hash", name="uq_eval_reference_set_hash_binding"),
        sa.CheckConstraint("length(operation_id) = 36", name="ck_eval_reference_set_operation"),
        sa.CheckConstraint("revision >= 1 AND item_count BETWEEN 1 AND 500", name="ck_eval_reference_set_counts"),
        sa.CheckConstraint(
            "length(reference_set_hash) = 64 AND reference_set_hash = lower(reference_set_hash)",
            name="ck_eval_reference_set_hash",
        ),
    )

    op.create_table(
        "evaluation_reference_set_items",
        sa.Column("reference_set_id", sa.String(64), primary_key=True),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("input_revision_id", sa.String(64), nullable=False),
        sa.Column("sample_id", sa.String(80), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reference_revision_id", sa.String(64), nullable=True),
        sa.Column("content_sha256", sa.String(64), nullable=True),
        sa.ForeignKeyConstraint(
            ["reference_set_id", "project_id", "input_revision_id"],
            [
                "evaluation_reference_sets.id",
                "evaluation_reference_sets.project_id",
                "evaluation_reference_sets.input_revision_id",
            ],
            name="fk_eval_reference_set_item_set_input",
        ),
        sa.ForeignKeyConstraint(
            ["input_revision_id", "project_id", "sample_id"],
            [
                "evaluation_input_revision_samples.input_revision_id",
                "evaluation_input_revision_samples.project_id",
                "evaluation_input_revision_samples.sample_id",
            ],
            name="fk_eval_reference_set_item_input_sample",
        ),
        sa.ForeignKeyConstraint(
            ["reference_revision_id", "project_id", "input_revision_id", "sample_id", "content_sha256"],
            [
                "evaluation_reference_revisions.id",
                "evaluation_reference_revisions.project_id",
                "evaluation_reference_revisions.input_revision_id",
                "evaluation_reference_revisions.sample_id",
                "evaluation_reference_revisions.content_sha256",
            ],
            name="fk_eval_reference_set_item_exact_revision",
        ),
        sa.CheckConstraint(
            "status IN ('not_provided','candidate','approved','rejected')",
            name="ck_eval_reference_set_item_status",
        ),
        sa.CheckConstraint(
            "(status = 'not_provided' AND reference_revision_id IS NULL AND content_sha256 IS NULL) OR (status <> 'not_provided' AND reference_revision_id IS NOT NULL AND content_sha256 IS NOT NULL)",
            name="ck_eval_reference_set_item_binding",
        ),
    )

    op.create_table(
        "evaluation_submission_snapshot_bindings",
        sa.Column("submission_id", sa.String(64), primary_key=True),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("input_revision_id", sa.String(64), nullable=False),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("reference_set_id", sa.String(64), nullable=True),
        sa.Column("reference_set_revision", sa.Integer, nullable=True),
        sa.Column("reference_set_hash", sa.String(64), nullable=True),
        sa.ForeignKeyConstraint(["submission_id"], ["evaluation_submissions.id"], name="fk_evaluation_submission_snapshot_parent"),
        sa.ForeignKeyConstraint(
            ["input_revision_id", "project_id", "input_hash"],
            ["evaluation_input_revisions.id", "evaluation_input_revisions.project_id", "evaluation_input_revisions.input_hash"],
            name="fk_evaluation_submission_input_snapshot",
        ),
        sa.ForeignKeyConstraint(
            ["reference_set_id", "project_id", "reference_set_hash"],
            ["evaluation_reference_sets.id", "evaluation_reference_sets.project_id", "evaluation_reference_sets.reference_set_hash"],
            name="fk_evaluation_submission_reference_set",
        ),
        sa.CheckConstraint(
            "input_revision_id IS NOT NULL AND length(input_hash) = 64 AND input_hash = lower(input_hash)",
            name="ck_evaluation_submission_input_binding",
        ),
        sa.CheckConstraint(
            "(reference_set_id IS NULL AND reference_set_revision IS NULL AND reference_set_hash IS NULL) OR "
            "(reference_set_id IS NOT NULL AND reference_set_revision >= 1 AND length(reference_set_hash) = 64 AND reference_set_hash = lower(reference_set_hash))",
            name="ck_evaluation_submission_reference_binding",
        ),
    )

    op.create_table(
        "evaluation_reference_access_audit",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("reference_revision_id", sa.String(64), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=False),
        sa.Column("purpose", sa.String(32), nullable=False),
        sa.Column("operation_id", sa.String(36), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(
            ["reference_revision_id", "project_id", "content_sha256"],
            [
                "evaluation_reference_revisions.id",
                "evaluation_reference_revisions.project_id",
                "evaluation_reference_revisions.content_sha256",
            ],
            name="fk_eval_reference_access_audit_revision",
        ),
        sa.UniqueConstraint("operation_id", name="uq_eval_reference_access_audit_operation"),
        sa.CheckConstraint("length(operation_id) = 36", name="ck_eval_reference_access_audit_operation"),
        sa.CheckConstraint("purpose IN ('reference_review','automatic_evaluation','manual_assessment')", name="ck_eval_reference_access_audit_purpose"),
        sa.CheckConstraint("outcome IN ('allowed','denied')", name="ck_eval_reference_access_audit_outcome"),
        sa.CheckConstraint(
            "length(content_sha256) = 64 AND content_sha256 = lower(content_sha256)",
            name="ck_eval_reference_access_audit_hash",
        ),
    )
    op.create_index(
        "ix_eval_reference_access_audit_revision_time",
        "evaluation_reference_access_audit",
        ["reference_revision_id", "created_at"],
    )

    op.create_table(
        "evaluation_dat02_operations",
        sa.Column("operation_id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("operation_kind", sa.String(32), nullable=False),
        sa.Column("resource_id", sa.String(64), nullable=False),
        sa.Column("resource_sha256", sa.String(64), nullable=True),
        sa.Column("request_sha256", sa.String(64), nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("receipt_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["evaluation_projects.id"], name="fk_eval_reference_operation_project"),
        sa.CheckConstraint("length(operation_id) = 36", name="ck_eval_reference_operation_id"),
        sa.CheckConstraint("length(request_sha256) = 64 AND request_sha256 = lower(request_sha256)", name="ck_eval_reference_operation_request_hash"),
        sa.CheckConstraint(
            "operation_kind IN ('input_snapshot_freeze','candidate_create','candidate_replace','decision','reference_set_create','body_reveal')",
            name="ck_eval_reference_operation_kind",
        ),
        sa.CheckConstraint(
            "(resource_sha256 IS NULL OR (length(resource_sha256) = 64 AND resource_sha256 = lower(resource_sha256)))",
            name="ck_eval_reference_operation_resource_hash",
        ),
        sa.CheckConstraint("outcome IN ('committed','allowed','denied')", name="ck_eval_reference_operation_outcome"),
        sa.CheckConstraint(
            "length(receipt_sha256) = 64 AND receipt_sha256 = lower(receipt_sha256)",
            name="ck_eval_reference_operation_receipt_hash",
        ),
    )
    op.create_index(
        "ix_eval_reference_operations_project_created",
        "evaluation_dat02_operations",
        ["project_id", "created_at"],
    )

    op.create_table(
        "evaluation_dat02_operation_claims",
        sa.Column("operation_id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("operation_kind", sa.String(32), nullable=False),
        sa.Column("resource_id", sa.String(64), nullable=False),
        sa.Column("request_sha256", sa.String(64), nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("receipt_sha256", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["evaluation_projects.id"], name="fk_eval_dat02_claim_project"),
        sa.CheckConstraint("length(operation_id) = 36", name="ck_eval_dat02_claim_operation_id"),
        sa.CheckConstraint("operation_kind IN ('input_snapshot_freeze','candidate_create','candidate_replace','decision','reference_set_create','body_reveal')", name="ck_eval_dat02_claim_kind"),
        sa.CheckConstraint("length(request_sha256) = 64 AND request_sha256 = lower(request_sha256)", name="ck_eval_dat02_claim_request_hash"),
        sa.CheckConstraint("length(receipt_sha256) = 64 AND receipt_sha256 = lower(receipt_sha256)", name="ck_eval_dat02_claim_receipt_hash"),
    )
    op.create_index(
        "ix_eval_dat02_claims_project_created",
        "evaluation_dat02_operation_claims",
        ["project_id", "created_at"],
    )

    _create_immutability_guards()


def downgrade():
    bind = op.get_bind()
    for table_name in IMMUTABLE_TABLES:
        for action in ("UPDATE", "DELETE"):
            suffix = action.lower()
            trigger = f"tr_{table_name}_immutable_{suffix}"
            if bind.dialect.name == "sqlite":
                op.execute(f"DROP TRIGGER IF EXISTS {trigger}")
            elif bind.dialect.name == "postgresql":
                op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {table_name}")
                op.execute(f"DROP FUNCTION IF EXISTS reject_{table_name}_{suffix}()")

    op.drop_index("ix_eval_dat02_claims_project_created", table_name="evaluation_dat02_operation_claims")
    op.drop_table("evaluation_dat02_operation_claims")
    op.drop_index("ix_eval_reference_operations_project_created", table_name="evaluation_dat02_operations")
    op.drop_table("evaluation_dat02_operations")
    op.drop_index("ix_eval_reference_access_audit_revision_time", table_name="evaluation_reference_access_audit")
    op.drop_table("evaluation_reference_access_audit")
    op.drop_table("evaluation_submission_snapshot_bindings")
    op.drop_table("evaluation_reference_set_items")
    op.drop_table("evaluation_reference_sets")
    op.drop_index("ix_eval_reference_decision_revision_time", table_name="evaluation_reference_decisions")
    op.drop_table("evaluation_reference_decisions")
    op.drop_index("ix_eval_reference_revision_input_sample", table_name="evaluation_reference_revisions")
    op.drop_table("evaluation_reference_revisions")
    op.drop_table("evaluation_input_revision_samples")
    op.drop_index("ix_eval_input_revision_dataset", table_name="evaluation_input_revisions")
    op.drop_table("evaluation_input_revisions")

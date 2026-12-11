"""Add isolated DAT-03A candidate revisions, reports, and content receipts."""

import sqlalchemy as sa
from alembic import op

revision = "eval_0032"
down_revision = "eval_0031"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "uq_evaluation_material_batch_id_owner",
        "evaluation_material_batches",
        ["id", "owner_id"],
        unique=True,
    )
    op.create_table(
        "material_candidate_revisions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("batch_id", sa.String(32), nullable=False),
        sa.Column("component_id", sa.String(80), nullable=False),
        sa.Column("candidate_kind", sa.String(16), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("operation_id", sa.String(36), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("artifact_id", sa.String(64), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger, nullable=False),
        sa.Column("key_version", sa.String(64), nullable=False),
        sa.Column("source_manifest_version", sa.Integer, nullable=False),
        sa.Column("source_manifest_sha256", sa.String(64), nullable=False),
        sa.Column("authorization_basis", sa.String(32), nullable=False),
        sa.Column("purpose", sa.String(500), nullable=False),
        sa.Column("sensitivity", sa.String(16), nullable=False),
        sa.Column("retention_until", sa.String(40), nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("linked_input_candidate_id", sa.String(32)),
        sa.Column("linked_input_kind", sa.String(16)),
        sa.Column("linked_input_revision", sa.Integer),
        sa.Column("linked_input_sha256", sa.String(64)),
        sa.UniqueConstraint("operation_id", name="uq_material_candidate_revisions_operation_id"),
        sa.UniqueConstraint("batch_id", "component_id", "candidate_kind", "revision", name="uq_material_candidate_revision_scope"),
        sa.UniqueConstraint("batch_id", "id", name="uq_material_candidate_batch_id"),
        sa.UniqueConstraint("id", "owner_id", name="uq_material_candidate_id_owner"),
        sa.UniqueConstraint("id", "revision", name="uq_material_candidate_id_revision"),
        sa.UniqueConstraint("id", "content_sha256", name="uq_material_candidate_id_content_sha256"),
        sa.UniqueConstraint("batch_id", "component_id", "candidate_kind", "id", "revision", "content_sha256", "linked_input_sha256", name="uq_material_candidate_report_binding"),
        sa.UniqueConstraint("batch_id", "component_id", "candidate_kind", "id", "revision", "content_sha256", name="uq_material_candidate_input_fk"),
        sa.UniqueConstraint("id", "revision", "content_sha256", "candidate_kind", "linked_input_sha256", name="uq_material_candidate_report_fk"),
        sa.ForeignKeyConstraint(
            ["batch_id", "owner_id"],
            ["evaluation_material_batches.id", "evaluation_material_batches.owner_id"],
            ondelete="CASCADE",
            name="fk_material_candidate_batch_owner",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id", "component_id"],
            ["evaluation_material_components.batch_id", "evaluation_material_components.component_id"],
            ondelete="CASCADE",
            name="fk_material_candidate_component_scope",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id", "component_id", "linked_input_kind", "linked_input_candidate_id", "linked_input_revision", "linked_input_sha256"],
            [
                "material_candidate_revisions.batch_id",
                "material_candidate_revisions.component_id",
                "material_candidate_revisions.candidate_kind",
                "material_candidate_revisions.id",
                "material_candidate_revisions.revision",
                "material_candidate_revisions.content_sha256",
            ],
            ondelete="RESTRICT",
            name="fk_material_candidate_linked_input_revision",
        ),
        sa.CheckConstraint("candidate_kind IN ('input','reference')", name="ck_material_candidate_kind"),
        sa.CheckConstraint("revision > 0", name="ck_material_candidate_revision_positive"),
        sa.CheckConstraint(
            "length(artifact_id) = 37 AND "
            "substr(artifact_id, 1, 5) = 'cand_' AND "
            "lower(artifact_id) = artifact_id AND "
            "length("
            "replace("
            "replace("
            "replace("
            "replace("
            "replace("
            "replace("
            "replace("
            "replace("
            "replace("
            "replace("
            "replace("
            "replace("
            "replace("
            "replace("
            "replace("
            "replace("
            "substr(artifact_id, 6, 32)"
            ", '0', '')"
            ", '1', '')"
            ", '2', '')"
            ", '3', '')"
            ", '4', '')"
            ", '5', '')"
            ", '6', '')"
            ", '7', '')"
            ", '8', '')"
            ", '9', '')"
            ", 'a', '')"
            ", 'b', '')"
            ", 'c', '')"
            ", 'd', '')"
            ", 'e', '')"
            ", 'f', '')"
            ") = 0",
            name="ck_material_candidate_artifact_id",
        ),
        sa.CheckConstraint("length(operation_id) = 36", name="ck_material_candidate_operation_id"),
        sa.CheckConstraint("length(owner_id) BETWEEN 1 AND 64", name="ck_material_candidate_owner"),
        sa.CheckConstraint("length(content_sha256) = 64 AND content_sha256 = lower(content_sha256)", name="ck_material_candidate_content_hash"),
        sa.CheckConstraint("size_bytes BETWEEN 0 AND 104857600", name="ck_material_candidate_size"),
        sa.CheckConstraint("length(key_version) BETWEEN 1 AND 64", name="ck_material_candidate_key_version"),
        sa.CheckConstraint("source_manifest_version > 0", name="ck_material_candidate_manifest_version"),
        sa.CheckConstraint("length(source_manifest_sha256) = 64 AND source_manifest_sha256 = lower(source_manifest_sha256)", name="ck_material_candidate_manifest_hash"),
        sa.CheckConstraint("authorization_basis IN ('user_provided','public_domain','license','contract','explicit_consent')", name="ck_material_candidate_authorization"),
        sa.CheckConstraint("sensitivity IN ('public','internal','confidential','restricted')", name="ck_material_candidate_sensitivity"),
        sa.CheckConstraint(
            "(candidate_kind = 'input' AND linked_input_candidate_id IS NULL AND linked_input_kind IS NULL AND linked_input_revision IS NULL AND linked_input_sha256 IS NULL) OR "
            "(candidate_kind = 'reference' AND linked_input_candidate_id IS NOT NULL AND linked_input_kind = 'input' AND linked_input_revision > 0 AND length(linked_input_sha256) = 64 AND linked_input_sha256 = lower(linked_input_sha256))",
            name="ck_material_candidate_input_link",
        ),
    )
    op.create_index(
        "ix_material_candidate_component_kind_revision",
        "material_candidate_revisions",
        ["batch_id", "component_id", "candidate_kind", "revision"],
    )
    op.create_table(
        "material_quality_reports",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("candidate_revision_id", sa.String(32), nullable=False),
        sa.Column("candidate_revision", sa.Integer, nullable=False),
        sa.Column("candidate_content_sha256", sa.String(64), nullable=False),
        sa.Column("candidate_kind", sa.String(16), nullable=False),
        sa.Column("linked_input_sha256", sa.String(64)),
        sa.Column("rules_version", sa.String(64), nullable=False),
        sa.Column("report_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("issue_codes", sa.JSON, nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("candidate_revision_id", "rules_version", name="uq_material_quality_candidate_rules"),
        sa.ForeignKeyConstraint(
            ["candidate_revision_id", "candidate_content_sha256"],
            ["material_candidate_revisions.id", "material_candidate_revisions.content_sha256"],
            ondelete="CASCADE",
            name="fk_material_quality_candidate_content",
        ),
        sa.ForeignKeyConstraint(
            ["candidate_revision_id", "candidate_revision", "candidate_content_sha256", "candidate_kind", "linked_input_sha256"],
            ["material_candidate_revisions.id", "material_candidate_revisions.revision", "material_candidate_revisions.content_sha256", "material_candidate_revisions.candidate_kind", "material_candidate_revisions.linked_input_sha256"],
            ondelete="CASCADE",
            name="fk_material_quality_candidate_revision",
        ),
        sa.CheckConstraint("candidate_revision > 0", name="ck_material_quality_candidate_revision"),
        sa.CheckConstraint("(candidate_kind = 'input' AND linked_input_sha256 IS NULL) OR (candidate_kind = 'reference' AND linked_input_sha256 IS NOT NULL)", name="ck_material_quality_input_binding"),
        sa.CheckConstraint("length(candidate_content_sha256) = 64 AND candidate_content_sha256 = lower(candidate_content_sha256)", name="ck_material_quality_candidate_content_hash"),
        sa.CheckConstraint("linked_input_sha256 IS NULL OR (length(linked_input_sha256) = 64 AND linked_input_sha256 = lower(linked_input_sha256))", name="ck_material_quality_input_hash"),
        sa.CheckConstraint("length(rules_version) BETWEEN 1 AND 64", name="ck_material_quality_rules_version"),
        sa.CheckConstraint("length(report_sha256) = 64 AND report_sha256 = lower(report_sha256)", name="ck_material_quality_report_hash"),
        sa.CheckConstraint("status IN ('pass','warning','blocked')", name="ck_material_quality_status"),
    )
    op.create_index("ix_material_quality_candidate_created", "material_quality_reports", ["candidate_revision_id", "created_at"])
    if op.get_bind().dialect.name == "sqlite":
        op.execute("CREATE TRIGGER tr_material_quality_reports_no_update BEFORE UPDATE ON material_quality_reports BEGIN SELECT RAISE(ABORT, 'material quality reports are immutable'); END")
        op.execute("CREATE TRIGGER tr_material_quality_reports_no_delete BEFORE DELETE ON material_quality_reports BEGIN SELECT RAISE(ABORT, 'material quality reports are immutable'); END")
    elif op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE FUNCTION reject_material_quality_report_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'material quality reports are immutable'; END; $$")
        op.execute("CREATE TRIGGER tr_material_quality_reports_no_update BEFORE UPDATE ON material_quality_reports FOR EACH ROW EXECUTE FUNCTION reject_material_quality_report_mutation()")
        op.execute("CREATE TRIGGER tr_material_quality_reports_no_delete BEFORE DELETE ON material_quality_reports FOR EACH ROW EXECUTE FUNCTION reject_material_quality_report_mutation()")
    op.create_table(
        "material_candidate_content_receipts",
        sa.Column("operation_id", sa.String(36), primary_key=True),
        sa.Column("candidate_revision_id", sa.String(32), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(
            ["candidate_revision_id", "owner_id"],
            ["material_candidate_revisions.id", "material_candidate_revisions.owner_id"],
            ondelete="CASCADE",
            name="fk_material_candidate_receipt_owner",
        ),
        sa.CheckConstraint("length(operation_id) = 36", name="ck_material_candidate_receipt_operation"),
        sa.CheckConstraint("length(owner_id) BETWEEN 1 AND 64", name="ck_material_candidate_receipt_owner"),
        sa.CheckConstraint("length(content_sha256) = 64 AND content_sha256 = lower(content_sha256)", name="ck_material_candidate_receipt_hash"),
    )
    op.create_index(
        "ix_material_candidate_receipt_candidate_created",
        "material_candidate_content_receipts",
        ["candidate_revision_id", "created_at"],
    )


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS tr_material_quality_reports_no_update")
        op.execute("DROP TRIGGER IF EXISTS tr_material_quality_reports_no_delete")
    elif op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS tr_material_quality_reports_no_update ON material_quality_reports")
        op.execute("DROP TRIGGER IF EXISTS tr_material_quality_reports_no_delete ON material_quality_reports")
        op.execute("DROP FUNCTION IF EXISTS reject_material_quality_report_mutation()")
    op.drop_index("ix_material_candidate_receipt_candidate_created", table_name="material_candidate_content_receipts")
    op.drop_table("material_candidate_content_receipts")
    op.drop_index("ix_material_quality_candidate_created", table_name="material_quality_reports")
    op.drop_table("material_quality_reports")
    op.drop_index("ix_material_candidate_component_kind_revision", table_name="material_candidate_revisions")
    op.drop_table("material_candidate_revisions")
    op.drop_index("uq_evaluation_material_batch_id_owner", table_name="evaluation_material_batches")

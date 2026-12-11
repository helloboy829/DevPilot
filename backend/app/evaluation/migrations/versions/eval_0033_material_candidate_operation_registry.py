"""Reserve candidate-create and content-open UUIDs in one durable namespace."""

import sqlalchemy as sa
from alembic import op

revision = "eval_0033"
down_revision = "eval_0032"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    collision = bind.execute(
        sa.text(
            "SELECT operation_id FROM (SELECT operation_id FROM material_candidate_revisions UNION ALL SELECT operation_id FROM material_candidate_content_receipts) AS candidate_operations GROUP BY operation_id HAVING COUNT(*) > 1 LIMIT 1"
        )
    ).first()
    if collision is not None:
        raise RuntimeError("Cannot backfill material candidate operation registry: cross-kind operation UUID collision")

    op.create_table(
        "material_candidate_operations",
        sa.Column("operation_id", sa.String(36), primary_key=True),
        sa.Column("operation_kind", sa.String(24), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("candidate_create_operation_id", sa.String(36)),
        sa.Column("content_open_operation_id", sa.String(36)),
        sa.UniqueConstraint("candidate_create_operation_id", name="uq_material_candidate_operation_create_ref"),
        sa.UniqueConstraint("content_open_operation_id", name="uq_material_candidate_operation_open_ref"),
        sa.ForeignKeyConstraint(
            ["candidate_create_operation_id"],
            ["material_candidate_revisions.operation_id"],
            ondelete="CASCADE",
            name="fk_material_candidate_operation_create",
        ),
        sa.ForeignKeyConstraint(
            ["content_open_operation_id"],
            ["material_candidate_content_receipts.operation_id"],
            ondelete="CASCADE",
            name="fk_material_candidate_operation_open",
        ),
        sa.CheckConstraint(
            "(operation_kind = 'candidate_create' AND candidate_create_operation_id = operation_id AND content_open_operation_id IS NULL) OR "
            "(operation_kind = 'content_open' AND content_open_operation_id = operation_id AND candidate_create_operation_id IS NULL)",
            name="ck_material_candidate_operation_kind_reference",
        ),
        sa.CheckConstraint("length(owner_id) BETWEEN 1 AND 64", name="ck_material_candidate_operation_owner"),
    )
    op.execute(
        sa.text(
            "INSERT INTO material_candidate_operations "
            "(operation_id, operation_kind, owner_id, candidate_create_operation_id, content_open_operation_id) "
            "SELECT operation_id, 'candidate_create', owner_id, operation_id, NULL FROM material_candidate_revisions "
            "UNION ALL "
            "SELECT operation_id, 'content_open', owner_id, NULL, operation_id FROM material_candidate_content_receipts"
        )
    )

    if bind.dialect.name == "sqlite":
        op.execute(
            "CREATE TRIGGER tr_material_candidate_register_create AFTER INSERT ON material_candidate_revisions "
            "BEGIN INSERT INTO material_candidate_operations "
            "(operation_id, operation_kind, owner_id, candidate_create_operation_id, content_open_operation_id) "
            "VALUES (NEW.operation_id, 'candidate_create', NEW.owner_id, NEW.operation_id, NULL); END"
        )
        op.execute(
            "CREATE TRIGGER tr_material_candidate_register_open AFTER INSERT ON material_candidate_content_receipts "
            "BEGIN INSERT INTO material_candidate_operations "
            "(operation_id, operation_kind, owner_id, candidate_create_operation_id, content_open_operation_id) "
            "VALUES (NEW.operation_id, 'content_open', NEW.owner_id, NULL, NEW.operation_id); END"
        )
    elif bind.dialect.name == "postgresql":
        op.execute(
            "CREATE FUNCTION register_material_candidate_operation() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN IF TG_TABLE_NAME = 'material_candidate_revisions' THEN "
            "INSERT INTO material_candidate_operations "
            "(operation_id, operation_kind, owner_id, candidate_create_operation_id, content_open_operation_id) "
            "VALUES (NEW.operation_id, 'candidate_create', NEW.owner_id, NEW.operation_id, NULL); "
            "ELSE INSERT INTO material_candidate_operations "
            "(operation_id, operation_kind, owner_id, candidate_create_operation_id, content_open_operation_id) "
            "VALUES (NEW.operation_id, 'content_open', NEW.owner_id, NULL, NEW.operation_id); "
            "END IF; RETURN NEW; END; $$"
        )
        op.execute("CREATE TRIGGER tr_material_candidate_register_create AFTER INSERT ON material_candidate_revisions FOR EACH ROW EXECUTE FUNCTION register_material_candidate_operation()")
        op.execute("CREATE TRIGGER tr_material_candidate_register_open AFTER INSERT ON material_candidate_content_receipts FOR EACH ROW EXECUTE FUNCTION register_material_candidate_operation()")


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS tr_material_candidate_register_create")
        op.execute("DROP TRIGGER IF EXISTS tr_material_candidate_register_open")
    elif bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS tr_material_candidate_register_create ON material_candidate_revisions")
        op.execute("DROP TRIGGER IF EXISTS tr_material_candidate_register_open ON material_candidate_content_receipts")
        op.execute("DROP FUNCTION IF EXISTS register_material_candidate_operation()")
    op.drop_table("material_candidate_operations")

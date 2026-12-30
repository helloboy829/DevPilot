"""Persist exact performance matrix slot bindings on runs."""

import sqlalchemy as sa
from alembic import op

revision = "eval_0037"
down_revision = "eval_0036"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    with op.batch_alter_table("evaluation_performance_runs") as batch:
        batch.add_column(sa.Column("matrix_slot_id", sa.String(64), nullable=True))
        batch.create_unique_constraint(
            "uq_evaluation_performance_run_matrix_slot",
            ["project_id", "scenario_id", "matrix_slot_id"],
        )
    if bind.dialect.name == "sqlite":
        op.execute(
            "CREATE TRIGGER tr_evaluation_performance_run_matrix_slot_immutable "
            "BEFORE UPDATE OF matrix_slot_id ON evaluation_performance_runs "
            "WHEN OLD.matrix_slot_id IS NOT NEW.matrix_slot_id "
            "BEGIN SELECT RAISE(ABORT, 'performance matrix slot binding is immutable'); END"
        )
    elif bind.dialect.name == "postgresql":
        op.execute(
            "CREATE FUNCTION reject_performance_matrix_slot_rebind() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ BEGIN "
            "IF OLD.matrix_slot_id IS DISTINCT FROM NEW.matrix_slot_id THEN "
            "RAISE EXCEPTION 'performance matrix slot binding is immutable'; "
            "END IF; RETURN NEW; END; $$"
        )
        op.execute("CREATE TRIGGER tr_evaluation_performance_run_matrix_slot_immutable BEFORE UPDATE OF matrix_slot_id ON evaluation_performance_runs FOR EACH ROW EXECUTE FUNCTION reject_performance_matrix_slot_rebind()")


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS tr_evaluation_performance_run_matrix_slot_immutable")
    elif bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS tr_evaluation_performance_run_matrix_slot_immutable ON evaluation_performance_runs")
        op.execute("DROP FUNCTION IF EXISTS reject_performance_matrix_slot_rebind()")
    with op.batch_alter_table("evaluation_performance_runs") as batch:
        batch.drop_constraint("uq_evaluation_performance_run_matrix_slot", type_="unique")
        batch.drop_column("matrix_slot_id")

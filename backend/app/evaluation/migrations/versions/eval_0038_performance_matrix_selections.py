"""Persist explicit immutable slot-to-metrics-revision selections."""

import sqlalchemy as sa
from alembic import op

revision = "eval_0038"
down_revision = "eval_0037"
branch_labels = None
depends_on = None

TABLE = "evaluation_performance_matrix_selections"


def _immutability_guards(action: str) -> None:
    bind = op.get_bind()
    suffix = action.lower()
    trigger = f"tr_{TABLE}_immutable_{suffix}"
    if bind.dialect.name == "sqlite":
        op.execute(f"CREATE TRIGGER {trigger} BEFORE {action} ON {TABLE} BEGIN SELECT RAISE(ABORT, '{TABLE} is append-only'); END")
    elif bind.dialect.name == "postgresql":
        function = f"reject_{TABLE}_{suffix}"
        op.execute(f"CREATE FUNCTION {function}() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION '{TABLE} is append-only'; END; $$")
        op.execute(f"CREATE TRIGGER {trigger} BEFORE {action} ON {TABLE} FOR EACH ROW EXECUTE FUNCTION {function}()")


def _selection_immutability_guards() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute(f"CREATE TRIGGER tr_{TABLE}_slot_immutable BEFORE UPDATE ON {TABLE} BEGIN SELECT RAISE(ABORT, '{TABLE} is append-only'); END")
    elif bind.dialect.name == "postgresql":
        op.execute(f"CREATE FUNCTION reject_{TABLE}_slot_rebind() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION '{TABLE} is append-only'; END; $$")
        op.execute(f"CREATE TRIGGER tr_{TABLE}_slot_immutable BEFORE UPDATE ON {TABLE} FOR EACH ROW EXECUTE FUNCTION reject_{TABLE}_slot_rebind()")


def upgrade():
    with op.batch_alter_table("evaluation_performance_runs") as batch:
        batch.create_unique_constraint(
            "uq_evaluation_performance_run_exact_slot",
            ["project_id", "scenario_id", "matrix_slot_id", "id"],
        )
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute(
            "CREATE TRIGGER tr_evaluation_performance_run_matrix_slot_immutable "
            "BEFORE UPDATE OF matrix_slot_id ON evaluation_performance_runs "
            "WHEN OLD.matrix_slot_id IS NOT NEW.matrix_slot_id "
            "BEGIN SELECT RAISE(ABORT, 'performance matrix slot binding is immutable'); END"
        )
    op.create_table(
        TABLE,
        sa.Column("project_id", sa.String(64), primary_key=True),
        sa.Column("scenario_id", sa.String(64), primary_key=True),
        sa.Column("matrix_slot_id", sa.String(64), primary_key=True),
        sa.Column("run_id", sa.String(64), nullable=False),
        sa.Column("metrics_revision_id", sa.String(64), nullable=False),
        sa.Column("selected_by", sa.String(64), nullable=False),
        sa.Column("selected_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "scenario_id", "matrix_slot_id", "run_id"],
            ["evaluation_performance_runs.project_id", "evaluation_performance_runs.scenario_id", "evaluation_performance_runs.matrix_slot_id", "evaluation_performance_runs.id"],
            name="fk_performance_matrix_selection_exact_slot_run",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "run_id", "metrics_revision_id"],
            ["evaluation_performance_metric_revisions.project_id", "evaluation_performance_metric_revisions.run_id", "evaluation_performance_metric_revisions.id"],
            name="fk_performance_matrix_selection_exact_revision",
        ),
        sa.UniqueConstraint("project_id", "run_id", name="uq_performance_matrix_selection_run"),
        sa.CheckConstraint("length(matrix_slot_id) = 64 AND matrix_slot_id = lower(matrix_slot_id)", name="ck_performance_matrix_selection_slot"),
        sa.CheckConstraint("length(selected_by) BETWEEN 1 AND 64", name="ck_performance_matrix_selection_actor"),
    )
    op.create_index("ix_performance_matrix_selection_run", TABLE, ["project_id", "run_id"])
    _selection_immutability_guards()
    _immutability_guards("DELETE")


def downgrade():
    bind = op.get_bind()
    for action in ("delete",):
        trigger = f"tr_{TABLE}_immutable_{action}"
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS {trigger}")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {TABLE}")
            op.execute(f"DROP FUNCTION IF EXISTS reject_{TABLE}_{action}()")
    if bind.dialect.name == "sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS tr_{TABLE}_slot_immutable")
    elif bind.dialect.name == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS tr_{TABLE}_slot_immutable ON {TABLE}")
        op.execute(f"DROP FUNCTION IF EXISTS reject_{TABLE}_slot_rebind()")
    op.drop_index("ix_performance_matrix_selection_run", table_name=TABLE)
    op.drop_table(TABLE)
    with op.batch_alter_table("evaluation_performance_runs") as batch:
        batch.drop_constraint("uq_evaluation_performance_run_exact_slot", type_="unique")

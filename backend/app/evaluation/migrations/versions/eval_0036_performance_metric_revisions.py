"""Persist immutable, explicitly created performance metric snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "eval_0036"
down_revision = "eval_0035"
branch_labels = None
depends_on = None

TABLE = "evaluation_performance_metric_revisions"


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


def upgrade():
    with op.batch_alter_table("evaluation_performance_run_audit") as batch:
        batch.drop_constraint("ck_evaluation_performance_run_audit_action", type_="check")
        batch.create_check_constraint(
            "ck_evaluation_performance_run_audit_action",
            "action IN ('run_created','run_admitted','dispatch_claimed','dispatch_acknowledged',"
            "'dispatch_started','measurement_window_closed','observation_recorded','run_interrupted',"
            "'run_finished','response_access_granted','response_access_read','synthetic_mode_selected',"
            "'run_cancel_requested','metrics_revision_created')",
        )
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("run_id", sa.String(64), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.Column("schema_version", sa.String(40), nullable=False),
        sa.Column("applicability", sa.String(24), nullable=False),
        sa.Column("scenario_hash", sa.String(64), nullable=False),
        sa.Column("profile_hash", sa.String(64), nullable=False),
        sa.Column("manifest_hash", sa.String(64), nullable=False),
        sa.Column("window_start_ns", sa.BigInteger),
        sa.Column("window_end_ns", sa.BigInteger),
        sa.Column("population_sha256", sa.String(64), nullable=False),
        sa.Column("status_counts", sa.JSON, nullable=False),
        sa.Column("metrics", sa.JSON),
        sa.Column("snapshot_sha256", sa.String(64), nullable=False),
        sa.Column("receipt_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(["project_id", "run_id"], ["evaluation_performance_runs.project_id", "evaluation_performance_runs.id"]),
        sa.UniqueConstraint("project_id", "run_id", "id", name="uq_evaluation_performance_metric_revision_binding"),
        sa.CheckConstraint("schema_version = 'performance-metrics.v1'", name="ck_evaluation_performance_metric_revision_schema"),
        sa.CheckConstraint("applicability IN ('available','not_measured','synthetic_only')", name="ck_evaluation_performance_metric_revision_applicability"),
        sa.CheckConstraint("length(owner_id) BETWEEN 1 AND 64", name="ck_evaluation_performance_metric_revision_owner"),
        sa.CheckConstraint("length(created_by) BETWEEN 1 AND 64", name="ck_evaluation_performance_metric_revision_created_by"),
        sa.CheckConstraint("length(scenario_hash) = 64 AND scenario_hash = lower(scenario_hash)", name="ck_evaluation_performance_metric_revision_scenario_hash"),
        sa.CheckConstraint("length(profile_hash) = 64 AND profile_hash = lower(profile_hash)", name="ck_evaluation_performance_metric_revision_profile_hash"),
        sa.CheckConstraint("length(manifest_hash) = 64 AND manifest_hash = lower(manifest_hash)", name="ck_evaluation_performance_metric_revision_manifest_hash"),
        sa.CheckConstraint("length(population_sha256) = 64 AND population_sha256 = lower(population_sha256)", name="ck_evaluation_performance_metric_revision_population_hash"),
        sa.CheckConstraint("length(snapshot_sha256) = 64 AND snapshot_sha256 = lower(snapshot_sha256)", name="ck_evaluation_performance_metric_revision_snapshot_hash"),
        sa.CheckConstraint("length(receipt_sha256) = 64 AND receipt_sha256 = lower(receipt_sha256)", name="ck_evaluation_performance_metric_revision_receipt_hash"),
        sa.CheckConstraint("(window_start_ns IS NULL AND window_end_ns IS NULL) OR (window_start_ns >= 0 AND window_end_ns >= window_start_ns)", name="ck_evaluation_performance_metric_revision_window"),
        sa.CheckConstraint("(applicability = 'available' AND metrics IS NOT NULL) OR (applicability != 'available' AND metrics IS NULL)", name="ck_evaluation_performance_metric_revision_metrics"),
    )
    op.create_index("ix_evaluation_performance_metric_revision_run", TABLE, ["project_id", "run_id", "created_at"])
    _immutability_guards("UPDATE")
    _immutability_guards("DELETE")


def downgrade():
    bind = op.get_bind()
    for action in ("update", "delete"):
        trigger = f"tr_{TABLE}_immutable_{action}"
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS {trigger}")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {TABLE}")
            op.execute(f"DROP FUNCTION IF EXISTS reject_{TABLE}_{action}()")
    op.drop_index("ix_evaluation_performance_metric_revision_run", table_name=TABLE)
    op.drop_table(TABLE)
    with op.batch_alter_table("evaluation_performance_run_audit") as batch:
        batch.drop_constraint("ck_evaluation_performance_run_audit_action", type_="check")
        batch.create_check_constraint(
            "ck_evaluation_performance_run_audit_action",
            "action IN ('run_created','run_admitted','dispatch_claimed','dispatch_acknowledged',"
            "'dispatch_started','measurement_window_closed','observation_recorded','run_interrupted',"
            "'run_finished','response_access_granted','response_access_read','synthetic_mode_selected',"
            "'run_cancel_requested')",
        )

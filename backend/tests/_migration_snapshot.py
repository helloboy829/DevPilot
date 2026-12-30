"""Snapshot rows using the schema that is actually present in the database."""

from sqlalchemy import MetaData, Table, inspect, select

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

DAT03B_TABLES = {
    "evaluation_material_candidate_review_decisions",
    "evaluation_material_build_operations",
    "evaluation_material_batch_archives",
    "evaluation_material_component_archives",
}

PERFORMANCE_METRIC_TABLES = {
    "evaluation_performance_metric_revisions",
    "evaluation_performance_matrix_selections",
}


def snapshot_rows(connection, tables):
    names = set(inspect(connection).get_table_names())
    snapshots = {}
    for source in tables:
        if source.name not in names:
            continue
        reflected = Table(source.name, MetaData(), autoload_with=connection)
        statement = select(reflected)
        if reflected.primary_key.columns:
            statement = statement.order_by(*reflected.primary_key.columns)
        snapshots[source.name] = [{key: value for key, value in row.items() if not (source.name == "evaluation_projects" and key == "result_revision")} for row in connection.execute(statement).mappings()]
    return snapshots

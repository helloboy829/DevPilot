import { fetch } from "@/core/api/fetcher";
import { getBackendBaseURL } from "@/core/config";
import { evaluationApi } from "@/core/evaluation/api";

const base = (projectId: string) =>
  `evaluation/projects/${encodeURIComponent(projectId)}`;

export type PerformanceProfile = {
  concurrency: number;
  measured_request_count: number;
  warmup_request_count: number;
  duration_limit_seconds: number | null;
  request_timeout_ms: number;
  max_in_flight: number;
  wall_time_limit_seconds: number;
  drain_limit_seconds: number;
  max_request_bytes: number;
  max_response_bytes: number;
  max_total_bytes: number;
};

export type PerformanceScenarioCreate = {
  plan_id: string;
  profile: PerformanceProfile;
  concurrency_steps?: number[];
  repeats?: number;
  confirmed: true;
};

export type PerformanceScenario = {
  id: string;
  project_id: string;
  component_id: string;
  plan_id: string;
  version: number;
  definition: {
    schema: "devpilot-performance-scenario.v1";
    scope: "frozen_definition_only";
    project_id: string;
    component_id: string;
    plan_id: string;
    plan_hash: string;
    dataset_id: string;
    dataset_revision: number;
    dataset_hash: string;
    case_order: string[];
    profile: PerformanceProfile;
    manifest: Array<{
      ordinal: number;
      phase: "warmup" | "measurement";
      case_id: string;
      iteration: number;
    }>;
    matrix?: {
      matrix_id: string;
      matrix_hash: string;
      repeats: number;
      steps: Array<{ concurrency: number; profile_hash: string }>;
      profiles: PerformanceProfile[];
      slots: Array<{
        slot_id: string;
        step: number;
        concurrency: number;
        repeat: number;
        profile_hash: string;
      }>;
      planned_request_count_total: number;
      max_total_bytes_total: number;
    };
  };
  definition_hash: string;
  created_by: string;
  created_at: string;
};

export type PerformanceRunCreate = {
  run_id: string;
  scenario_id: string;
  scenario_hash: string;
  matrix_slot_id?: string;
  confirmed: true;
};

export function listPerformanceScenarios(
  projectId: string,
  componentId: string,
) {
  return evaluationApi<{ scenarios: PerformanceScenario[] }>(
    `${base(projectId)}/components/${encodeURIComponent(componentId)}/performance-scenarios`,
    undefined,
    "GET",
    262144,
  );
}

export function createPerformanceScenario(
  projectId: string,
  componentId: string,
  payload: PerformanceScenarioCreate,
) {
  return evaluationApi<PerformanceScenario>(
    `${base(projectId)}/components/${encodeURIComponent(componentId)}/performance-scenarios`,
    payload,
    "POST",
    262144,
  );
}

export function createPerformanceRun(
  projectId: string,
  payload: PerformanceRunCreate,
) {
  return evaluationApi<PerformanceRun>(
    `${base(projectId)}/performance-runs`,
    payload,
    "POST",
    262144,
  );
}

export function admitPerformanceRun(projectId: string, runId: string) {
  return evaluationApi<PerformanceRun>(
    `${base(projectId)}/performance-runs/${encodeURIComponent(runId)}/admit`,
    { confirmed: true },
    "POST",
    262144,
  );
}

export function requestPerformanceRunCancel(projectId: string, runId: string) {
  return evaluationApi<PerformanceRun>(
    `${base(projectId)}/performance-runs/${encodeURIComponent(runId)}/cancel`,
    { confirmed: true },
    "POST",
    262144,
  );
}
export type PerformanceRun = {
  id: string;
  project_id: string;
  scenario_id: string;
  matrix_slot_id?: string | null;
  owner_id: string;
  scenario_hash: string;
  profile_hash: string;
  manifest_hash: string;
  population_count: number;
  status: string;
  window_start_ns: number | null;
  window_end_ns: number | null;
  created_at: string;
  finished_at: string | null;
  state_counts?: Record<string, number>;
  metrics?: PerformanceMetrics | null;
};

export type PerformanceMetrics = {
  quantile_method: string;
  cohort_count: number;
  state_counts: Record<string, number>;
  window_seconds: number;
  attempt_qps: number | null;
  success_qps: number | null;
  rate_applicability: string;
  output_token_count: number | null;
  output_token_throughput: number | null;
  token_applicability: string;
  successful_latency_ms: {
    n: number;
    max: number | null;
    p50: number | null;
    p90: number | null;
    p99: number | null;
    p99_applicability: string;
  };
  failed_latency_ms: {
    n: number;
    max: number | null;
    p50: number | null;
    p90: number | null;
    p99: number | null;
    p99_applicability: string;
  };
  censored_count: number;
  population_sha256: string;
};

export type PerformanceMetricsEnvelope = {
  schema_version: "performance-metrics.v1";
  applicability: "available" | "not_measured" | "synthetic_only";
  revision: string | null;
  metrics: PerformanceMetrics | null;
};

export type PerformanceMetricsRevision = {
  id: string;
  project_id: string;
  owner_id: string;
  created_by: string;
  run_id: string;
  schema_version: "performance-metrics.v1";
  applicability: "available" | "not_measured" | "synthetic_only";
  scenario_hash: string;
  profile_hash: string;
  manifest_hash: string;
  window_start_ns: number | null;
  window_end_ns: number | null;
  population_sha256: string;
  status_counts: Record<string, number>;
  metrics: PerformanceMetrics | null;
  snapshot_sha256: string;
  receipt_sha256: string;
  created_at: string;
};

export type PerformanceMatrixSlotProjection = {
  slot_id: string;
  step: number;
  concurrency: number;
  repeat: number;
  status:
    | "missing_run"
    | "revision_not_selected"
    | "selected_available"
    | "selected_synthetic_only"
    | "selected_not_measured";
  run: {
    id: string;
    status: string;
    profile_hash: string;
    manifest_hash: string;
    population_count: number;
  } | null;
  selection: {
    metrics_revision_id: string;
    selected_by: string;
    selected_at: string;
    applicability: "available" | "not_measured" | "synthetic_only";
    status_counts: Record<string, number>;
    metrics: PerformanceMetrics | null;
    population_sha256: string;
    snapshot_sha256: string;
  } | null;
};

export type PerformanceMatrixProjection = {
  scenario_id: string;
  scenario_hash: string;
  matrix_id: string;
  matrix_hash: string;
  slot_count: number;
  selected_count: number;
  slots: PerformanceMatrixSlotProjection[];
};

export type PerformanceMatrixSelectionCreate = {
  slot_id: string;
  run_id: string;
  metrics_revision_id: string;
  confirmed: true;
};

export type PerformanceMatrixSelection = {
  project_id: string;
  scenario_id: string;
  matrix_slot_id: string;
  run_id: string;
  metrics_revision_id: string;
  selected_by: string;
  selected_at: string;
};

export function getPerformanceMatrixProjection(
  projectId: string,
  scenarioId: string,
) {
  return evaluationApi<PerformanceMatrixProjection>(
    `${base(projectId)}/performance-scenarios/${encodeURIComponent(scenarioId)}/matrix-projection`,
    undefined,
    "GET",
    524288,
  );
}

export function selectPerformanceMatrixRevision(
  projectId: string,
  scenarioId: string,
  payload: PerformanceMatrixSelectionCreate,
) {
  return evaluationApi<PerformanceMatrixSelection>(
    `${base(projectId)}/performance-scenarios/${encodeURIComponent(scenarioId)}/matrix-selections`,
    payload,
    "POST",
    16384,
  );
}

export function listPerformanceMetricsRevisions(
  projectId: string,
  runId: string,
) {
  return evaluationApi<{ revisions: PerformanceMetricsRevision[] }>(
    `${base(projectId)}/performance-runs/${encodeURIComponent(runId)}/metrics/revisions`,
    undefined,
    "GET",
    524288,
  );
}

export function createPerformanceMetricsRevision(
  projectId: string,
  runId: string,
) {
  return evaluationApi<PerformanceMetricsRevision>(
    `${base(projectId)}/performance-runs/${encodeURIComponent(runId)}/metrics/revisions`,
    { confirmed: true },
    "POST",
    524288,
  );
}

export function getPerformanceMetrics(projectId: string, runId: string) {
  return evaluationApi<PerformanceMetricsEnvelope>(
    `${base(projectId)}/performance-runs/${encodeURIComponent(runId)}/metrics`,
    undefined,
    "GET",
    262144,
  );
}

export type PerformanceRunPage = {
  items: PerformanceRun[];
  total: number;
  next_cursor: string | null;
};

export type PerformanceDispatch = {
  id: string;
  project_id: string;
  run_id: string;
  ordinal: number;
  dispatch_id: string;
  phase: "warmup" | "measurement";
  sample_id: string;
  iteration_index: number;
  profile_step_id: string;
  state: string;
  send_started_ns: number | null;
  finished_ns: number | null;
  elapsed_ms: number | null;
  request_bytes: number | null;
  request_sha256: string | null;
  response_status: number | null;
  response_bytes: number | null;
  response_sha256: string | null;
  response_capture_status: string | null;
  response_hash_scope: string | null;
  captured_response_bytes: number | null;
  content_type: string | null;
  content_encoding: string | null;
  output_tokens: number | null;
  token_source: string | null;
};

export type PerformanceDispatchPage = {
  dispatches: PerformanceDispatch[];
  offset: number;
  limit: number;
  has_more: boolean;
  next_offset: number;
  filters: {
    phase: string | null;
    state: string | null;
    sample_id: string | null;
  };
};

export function listPerformanceRuns(
  projectId: string,
  options: { cursor?: string; limit?: number } = {},
) {
  const query = new URLSearchParams({ limit: String(options.limit ?? 50) });
  if (options.cursor) query.set("cursor", options.cursor);
  return evaluationApi<PerformanceRunPage>(
    `${base(projectId)}/performance-runs?${query}`,
    undefined,
    "GET",
    262144,
  );
}

export const getPerformanceRun = (projectId: string, runId: string) =>
  evaluationApi<PerformanceRun>(
    `${base(projectId)}/performance-runs/${encodeURIComponent(runId)}`,
    undefined,
    "GET",
    262144,
  );

export function listPerformanceDispatches(
  projectId: string,
  runId: string,
  options: {
    offset?: number;
    limit?: number;
    phase?: string;
    state?: string;
    sample_id?: string;
  } = {},
) {
  const query = new URLSearchParams({
    offset: String(options.offset ?? 0),
    limit: String(options.limit ?? 100),
  });
  if (options.phase) query.set("phase", options.phase);
  if (options.state) query.set("state", options.state);
  if (options.sample_id) query.set("sample_id", options.sample_id);
  return evaluationApi<PerformanceDispatchPage>(
    `${base(projectId)}/performance-runs/${encodeURIComponent(runId)}/dispatches?${query}`,
    undefined,
    "GET",
    524288,
  );
}

export function createPerformanceEvidenceAccess(
  projectId: string,
  runId: string,
  ordinal: number,
  evidenceHash: string,
) {
  return evaluationApi<{
    access_id: string;
    expires_at_ms: number;
  }>(
    `${base(projectId)}/performance-runs/${encodeURIComponent(runId)}/dispatches/${ordinal}/evidence-access`,
    { kind: "response", evidence_hash: evidenceHash, confirmed: true },
    "POST",
    16384,
  );
}

export async function readPerformanceEvidence(
  projectId: string,
  accessId: string,
  maximumBytes: number,
): Promise<Uint8Array> {
  const response = await fetch(
    `${getBackendBaseURL()}/api/${base(projectId)}/performance-evidence/${encodeURIComponent(accessId)}`,
    { method: "GET", cache: "no-store", redirect: "error" },
  );
  if (response.status !== 200) {
    void response.body?.cancel().catch(() => undefined);
    throw new Error("Performance response evidence is unavailable");
  }
  const mime = response.headers
    .get("content-type")
    ?.split(";")[0]
    ?.trim()
    .toLowerCase();
  const length = response.headers.get("content-length");
  if (
    mime !== "application/octet-stream" ||
    !response.body ||
    (length !== null &&
      (!/^\d+$/.test(length) || Number(length) > maximumBytes))
  ) {
    void response.body?.cancel().catch(() => undefined);
    throw new Error("Invalid performance response evidence");
  }
  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > maximumBytes) throw new Error("Evidence exceeds limit");
      chunks.push(value);
    }
  } catch {
    void reader.cancel().catch(() => undefined);
    throw new Error("Invalid performance response evidence");
  } finally {
    reader.releaseLock();
  }
  const bytes = new Uint8Array(size);
  let offset = 0;
  chunks.forEach((chunk) => {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  });
  return bytes;
}

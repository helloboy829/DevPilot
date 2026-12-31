import { afterEach, beforeEach, expect, it, rs } from "@rstest/core";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";

const mocks = rs.hoisted(() => ({
  projects: rs.fn(),
  components: rs.fn(),
  scenarios: rs.fn(),
  runs: rs.fn(),
  run: rs.fn(),
  metrics: rs.fn(),
  metricSnapshots: rs.fn(),
  matrixProjection: rs.fn(),
  selectMatrixRevision: rs.fn(),
  saveMetricSnapshot: rs.fn(),
  admit: rs.fn(),
  cancel: rs.fn(),
  dispatches: rs.fn(),
  grant: rs.fn(),
  evidence: rs.fn(),
}));

rs.mock("@/core/i18n/hooks", () => ({
  useI18n: () => ({
    locale: "en-US",
    t: {
      workspace: { githubTooltip: "GitHub" },
      breadcrumb: { workspace: "Workspace" },
      sidebar: { reports: "Reports" },
      common: { home: "Home" },
    },
  }),
}));
rs.mock("@/core/auth/AuthProvider", () => ({
  useAuth: () => ({ user: { id: "account-1" } }),
}));
rs.mock("@/components/ui/sidebar", () => ({ SidebarTrigger: () => null }));
rs.mock("@/core/evaluation/results-api", () => ({
  listResultProjects: mocks.projects,
}));
rs.mock("@/core/evaluation/api", () => ({
  evaluationApi: mocks.components,
}));
rs.mock("@/core/evaluation/performance-results-api", () => ({
  listPerformanceRuns: mocks.runs,
  getPerformanceRun: mocks.run,
  getPerformanceMetrics: mocks.metrics,
  listPerformanceMetricsRevisions: mocks.metricSnapshots,
  getPerformanceMatrixProjection: mocks.matrixProjection,
  selectPerformanceMatrixRevision: mocks.selectMatrixRevision,
  listPerformanceScenarios: mocks.scenarios,
  createPerformanceMetricsRevision: mocks.saveMetricSnapshot,
  admitPerformanceRun: mocks.admit,
  requestPerformanceRunCancel: mocks.cancel,
  listPerformanceDispatches: mocks.dispatches,
  createPerformanceEvidenceAccess: mocks.grant,
  readPerformanceEvidence: mocks.evidence,
}));

import PerformanceResultsWorkspace from "@/components/workspace/performance-results-workspace";

const performanceRun = {
  id: "run-1",
  project_id: "project-1",
  scenario_id: "scenario-1",
  owner_id: "account-1",
  scenario_hash: "a".repeat(64),
  profile_hash: "b".repeat(64),
  manifest_hash: "c".repeat(64),
  population_count: 4,
  status: "incomplete",
  window_start_ns: 100,
  window_end_ns: 1_000_000_100,
  created_at: "2026-11-23T10:00:00Z",
  finished_at: null,
  state_counts: { succeeded: 1, failed: 1, unknown: 1, not_dispatched: 1 },
  metrics: {
    quantile_method: "nearest_rank.v1",
    cohort_count: 1,
    state_counts: { succeeded: 1, failed: 1, unknown: 1, not_dispatched: 1 },
    window_seconds: 1,
    attempt_qps: 1,
    success_qps: 1,
    rate_applicability: "partial",
    output_token_count: 12,
    output_token_throughput: 12,
    token_applicability: "partial",
    successful_latency_ms: {
      n: 1,
      max: 125,
      p50: 125,
      p90: 125,
      p99: 125,
      p99_applicability: "insufficient_samples",
    },
    failed_latency_ms: {
      n: 1,
      max: 300,
      p50: 300,
      p90: 300,
      p99: 300,
      p99_applicability: "insufficient_samples",
    },
    censored_count: 1,
    population_sha256: "d".repeat(64),
  },
};

const dispatch = {
  id: "dispatch-1",
  project_id: "project-1",
  run_id: "run-1",
  ordinal: 0,
  dispatch_id: "ticket-1",
  phase: "measurement",
  sample_id: "sample-1",
  iteration_index: 0,
  profile_step_id: "step-1",
  state: "unknown",
  send_started_ns: null,
  finished_ns: null,
  elapsed_ms: null,
  request_bytes: 128,
  request_sha256: "e".repeat(64),
  response_status: null,
  response_bytes: null,
  response_sha256: null,
  response_capture_status: "not_received",
  response_hash_scope: null,
  captured_response_bytes: null,
  content_type: null,
  content_encoding: null,
  output_tokens: null,
  token_source: null,
};

beforeEach(() => {
  mocks.projects.mockResolvedValue({
    projects: [{ id: "project-1", name: "Project One" }],
  });
  mocks.components.mockResolvedValue({ components: [{ id: "component-1" }] });
  mocks.scenarios.mockResolvedValue({
    scenarios: [
      {
        id: "scenario-1",
        component_id: "component-1",
        definition: { matrix: {} },
      },
    ],
  });
  mocks.runs.mockResolvedValue({
    items: [performanceRun],
    total: 1,
    next_cursor: null,
  });
  mocks.run.mockResolvedValue(performanceRun);
  mocks.metrics.mockResolvedValue({
    schema_version: "performance-metrics.v1",
    applicability: "available",
    revision: "d".repeat(64),
    metrics: performanceRun.metrics,
  });
  mocks.metricSnapshots.mockResolvedValue({ revisions: [] });
  mocks.matrixProjection.mockResolvedValue({
    scenario_id: "scenario-1",
    scenario_hash: "a".repeat(64),
    matrix_id: "b".repeat(64),
    matrix_hash: "c".repeat(64),
    slot_count: 0,
    selected_count: 0,
    slots: [],
  });
  mocks.selectMatrixRevision.mockResolvedValue({});
  mocks.admit.mockResolvedValue({ ...performanceRun, status: "running" });
  mocks.cancel.mockResolvedValue({
    ...performanceRun,
    status: "cancel_requested",
  });
  mocks.saveMetricSnapshot.mockResolvedValue({
    id: "f".repeat(64),
    project_id: "project-1",
    owner_id: "account-1",
    created_by: "account-1",
    run_id: "run-1",
    schema_version: "performance-metrics.v1",
    applicability: "available",
    scenario_hash: "a".repeat(64),
    profile_hash: "b".repeat(64),
    manifest_hash: "c".repeat(64),
    window_start_ns: 100,
    window_end_ns: 1_000_000_100,
    population_sha256: "d".repeat(64),
    status_counts: { succeeded: 1, failed: 1, unknown: 1, not_dispatched: 1 },
    metrics: { ...performanceRun.metrics, attempt_qps: 17 },
    snapshot_sha256: "f".repeat(64),
    receipt_sha256: "1".repeat(64),
    created_at: "2026-11-23T10:00:00Z",
  });
  mocks.dispatches.mockResolvedValue({
    dispatches: [dispatch],
    offset: 0,
    limit: 100,
    has_more: true,
    filters: { phase: null, state: null, sample_id: null },
  });
  mocks.grant.mockResolvedValue({ access_id: "one-time", expires_at_ms: 1 });
  mocks.evidence.mockResolvedValue(new TextEncoder().encode("private"));
});

afterEach(() => {
  cleanup();
  rs.restoreAllMocks();
});

it("explicitly loads performance ledger and exposes unknown requests without opening evidence", async () => {
  render(<PerformanceResultsWorkspace />);
  expect(mocks.projects).not.toHaveBeenCalled();
  expect(mocks.runs).not.toHaveBeenCalled();
  expect(mocks.metrics).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "Load projects" }));
  await screen.findByRole("option", { name: "Project One" });
  fireEvent.change(screen.getByRole("combobox", { name: "Project" }), {
    target: { value: "project-1" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load performance runs" }),
  );
  await screen.findByRole("button", { name: /run-1/ });
  fireEvent.click(screen.getByRole("button", { name: /run-1/ }));
  await screen.findByText("Success QPS");
  expect(
    screen
      .getByRole("button", { name: "Save immutable metrics snapshot" })
      .hasAttribute("disabled"),
  ).toBe(true);
  expect(mocks.metrics).toHaveBeenCalledWith("project-1", "run-1");
  expect(screen.getByText(/Metrics applicability: available/)).toBeTruthy();
  expect(screen.getAllByText("1 req/s").length).toBe(2);
  for (const [label, value] of [
    ["Failed", "1"],
    ["Unknown", "1"],
    ["Rate applicability", "partial"],
    ["Token applicability", "partial"],
    ["Failed latency p50 / p90 / p99", "300 ms / 300 ms / 300 ms"],
    ["Failed latency samples / max", "1 / 300 ms"],
  ] as const) {
    expect(
      screen.getByText(label).parentElement?.querySelector("dd")?.textContent,
    ).toBe(value);
  }

  fireEvent.change(screen.getByRole("combobox", { name: "Phase filter" }), {
    target: { value: "measurement" },
  });
  fireEvent.change(screen.getByRole("combobox", { name: "State filter" }), {
    target: { value: "unknown" },
  });
  fireEvent.change(screen.getByRole("textbox", { name: "Sample filter" }), {
    target: { value: "sample-1" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Load dispatches" }));
  await screen.findByText("sample-1");
  expect(mocks.dispatches).toHaveBeenLastCalledWith("project-1", "run-1", {
    offset: 0,
    limit: 100,
    phase: "measurement",
    state: "unknown",
    sample_id: "sample-1",
  });
  expect(screen.getAllByText("measurement").length).toBe(2);
  expect(screen.getAllByText("unknown").length).toBe(2);
  mocks.dispatches.mockResolvedValueOnce({
    dispatches: [{ ...dispatch, id: "dispatch-2", ordinal: 1 }],
    offset: 1,
    limit: 100,
    has_more: false,
    next_offset: 2,
    filters: { phase: "measurement", state: "unknown", sample_id: "sample-1" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Load next page" }));
  await waitFor(() =>
    expect(mocks.dispatches).toHaveBeenLastCalledWith("project-1", "run-1", {
      offset: 1,
      limit: 100,
      phase: "measurement",
      state: "unknown",
      sample_id: "sample-1",
    }),
  );
  await waitFor(() =>
    expect(screen.queryByRole("button", { name: "Load next page" })).toBeNull(),
  );
  expect(mocks.grant).not.toHaveBeenCalled();
  expect(mocks.evidence).not.toHaveBeenCalled();

  const dispatchRow = screen
    .getAllByText("sample-1", { selector: "td" })[0]!
    .closest("tr");
  expect(dispatchRow).not.toBeNull();
  fireEvent.click(
    within(dispatchRow!).getByRole("button", { name: "Details" }),
  );
  await screen.findByText("Request SHA-256");
  expect(screen.getByText("e".repeat(64))).toBeTruthy();
  expect(mocks.grant).not.toHaveBeenCalled();
  expect(mocks.evidence).not.toHaveBeenCalled();
});

it("requires explicit confirmation before authorizing a frozen run", async () => {
  const createdRun = { ...performanceRun, status: "created" };
  mocks.runs.mockResolvedValue({
    items: [createdRun],
    total: 1,
    next_cursor: null,
  });
  mocks.run
    .mockResolvedValueOnce(createdRun)
    .mockResolvedValueOnce({ ...createdRun, status: "running" });
  render(<PerformanceResultsWorkspace />);
  fireEvent.click(screen.getByRole("button", { name: "Load projects" }));
  await screen.findByRole("option", { name: "Project One" });
  fireEvent.change(screen.getByRole("combobox", { name: "Project" }), {
    target: { value: "project-1" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load performance runs" }),
  );
  await screen.findByRole("button", { name: /run-1/ });
  fireEvent.click(screen.getByRole("button", { name: /run-1/ }));
  await screen.findByText("Success QPS");
  const authorize = screen.getByRole("button", { name: "Authorize run" });
  expect(authorize).toHaveProperty("disabled", true);
  fireEvent.click(screen.getByLabelText("I confirm this exact run"));
  expect(authorize).toHaveProperty("disabled", false);
  fireEvent.click(authorize);
  await waitFor(() =>
    expect(mocks.admit).toHaveBeenCalledWith("project-1", "run-1"),
  );
  expect(mocks.run).toHaveBeenCalledTimes(2);
});

it("reconciles an uncertain admission with GET instead of retrying the write", async () => {
  const createdRun = { ...performanceRun, status: "created" };
  const runningRun = { ...createdRun, status: "running" };
  mocks.runs.mockResolvedValue({
    items: [createdRun],
    total: 1,
    next_cursor: null,
  });
  mocks.run.mockResolvedValueOnce(createdRun).mockResolvedValueOnce(runningRun);
  mocks.admit.mockRejectedValueOnce(new Error("Admission response was lost"));
  render(<PerformanceResultsWorkspace />);
  fireEvent.click(screen.getByRole("button", { name: "Load projects" }));
  await screen.findByRole("option", { name: "Project One" });
  fireEvent.change(screen.getByRole("combobox", { name: "Project" }), {
    target: { value: "project-1" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load performance runs" }),
  );
  await screen.findByRole("button", { name: /run-1/ });
  fireEvent.click(screen.getByRole("button", { name: /run-1/ }));
  await screen.findByText("Success QPS");
  fireEvent.click(screen.getByLabelText("I confirm this exact run"));
  fireEvent.click(screen.getByRole("button", { name: "Authorize run" }));
  await screen.findByRole("alert");
  expect(mocks.admit).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("button", { name: "Authorize run" })).toHaveProperty(
    "disabled",
    true,
  );
  fireEvent.click(screen.getByRole("button", { name: "Reconcile run status" }));
  await waitFor(() => expect(screen.getByText(/run-1 · running/)).toBeTruthy());
  expect(mocks.admit).toHaveBeenCalledTimes(1);
  expect(mocks.run).toHaveBeenCalledTimes(2);
});

it("keeps admission fenced when the post-write refresh fails", async () => {
  const createdRun = { ...performanceRun, status: "created" };
  const runningRun = { ...createdRun, status: "running" };
  mocks.runs.mockResolvedValue({
    items: [createdRun],
    total: 1,
    next_cursor: null,
  });
  mocks.run
    .mockResolvedValueOnce(createdRun)
    .mockRejectedValueOnce(new Error("Refresh failed"))
    .mockResolvedValueOnce(runningRun);
  mocks.admit.mockResolvedValue(runningRun);
  render(<PerformanceResultsWorkspace />);
  fireEvent.click(screen.getByRole("button", { name: "Load projects" }));
  await screen.findByRole("option", { name: "Project One" });
  fireEvent.change(screen.getByRole("combobox", { name: "Project" }), {
    target: { value: "project-1" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load performance runs" }),
  );
  await screen.findByRole("button", { name: /run-1/ });
  fireEvent.click(screen.getByRole("button", { name: /run-1/ }));
  await screen.findByText("Success QPS");
  fireEvent.click(screen.getByLabelText("I confirm this exact run"));
  fireEvent.click(screen.getByRole("button", { name: "Authorize run" }));
  await screen.findByRole("alert");
  expect(mocks.admit).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "Reconcile run status" }));
  await waitFor(() => expect(screen.getByText(/run-1 · running/)).toBeTruthy());
  expect(mocks.admit).toHaveBeenCalledTimes(1);
  expect(mocks.run).toHaveBeenCalledTimes(3);
});

it("requires explicit confirmation before requesting cancellation", async () => {
  const runningRun = { ...performanceRun, status: "running" };
  const cancelledRun = { ...runningRun, status: "cancel_requested" };
  mocks.runs.mockResolvedValue({
    items: [runningRun],
    total: 1,
    next_cursor: null,
  });
  mocks.run
    .mockResolvedValueOnce(runningRun)
    .mockResolvedValueOnce(cancelledRun);
  mocks.cancel.mockResolvedValue(cancelledRun);
  render(<PerformanceResultsWorkspace />);
  fireEvent.click(screen.getByRole("button", { name: "Load projects" }));
  await screen.findByRole("option", { name: "Project One" });
  fireEvent.change(screen.getByRole("combobox", { name: "Project" }), {
    target: { value: "project-1" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load performance runs" }),
  );
  await screen.findByRole("button", { name: /run-1/ });
  fireEvent.click(screen.getByRole("button", { name: /run-1/ }));
  await screen.findByText("Success QPS");
  const cancel = screen.getByRole("button", { name: "Request cancellation" });
  expect(cancel).toHaveProperty("disabled", true);
  expect(mocks.cancel).not.toHaveBeenCalled();
  fireEvent.click(screen.getByLabelText("I confirm this exact run"));
  fireEvent.click(cancel);
  await waitFor(() =>
    expect(mocks.cancel).toHaveBeenCalledWith("project-1", "run-1"),
  );
  await waitFor(() =>
    expect(screen.getByText(/run-1 · cancel_requested/)).toBeTruthy(),
  );
  expect(mocks.run).toHaveBeenCalledTimes(2);
});

it("reconciles an uncertain cancellation with GET instead of retrying the write", async () => {
  const runningRun = { ...performanceRun, status: "running" };
  const cancelledRun = { ...runningRun, status: "cancel_requested" };
  mocks.dispatches.mockResolvedValue({
    dispatches: [
      {
        ...dispatch,
        state: "succeeded",
        response_sha256: "e".repeat(64),
        response_capture_status: "complete",
      },
    ],
    offset: 0,
    limit: 100,
    has_more: false,
    next_offset: 1,
    filters: { phase: null, state: null, sample_id: null },
  });
  mocks.runs.mockResolvedValue({
    items: [runningRun],
    total: 1,
    next_cursor: null,
  });
  mocks.run
    .mockResolvedValueOnce(runningRun)
    .mockResolvedValueOnce(cancelledRun);
  mocks.cancel.mockRejectedValueOnce(
    new Error("Cancellation response was lost"),
  );
  render(<PerformanceResultsWorkspace />);
  fireEvent.click(screen.getByRole("button", { name: "Load projects" }));
  await screen.findByRole("option", { name: "Project One" });
  fireEvent.change(screen.getByRole("combobox", { name: "Project" }), {
    target: { value: "project-1" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load performance runs" }),
  );
  await screen.findByRole("button", { name: /run-1/ });
  fireEvent.click(screen.getByRole("button", { name: /run-1/ }));
  await screen.findByText("Success QPS");
  fireEvent.click(screen.getByRole("button", { name: "Load dispatches" }));
  const details = await screen.findByRole("button", { name: "Details" });
  fireEvent.click(details);
  await screen.findByText("Authorize and view captured response");
  fireEvent.click(screen.getByLabelText("I confirm this exact run"));
  fireEvent.click(screen.getByRole("button", { name: "Request cancellation" }));
  await screen.findByRole("alert");
  expect(mocks.cancel).toHaveBeenCalledTimes(1);
  expect(
    screen.getByRole("button", { name: "Request cancellation" }),
  ).toHaveProperty("disabled", true);
  expect(
    screen.getByRole("button", {
      name: "Authorize and view captured response",
    }),
  ).toHaveProperty("disabled", true);
  fireEvent.click(
    screen.getByRole("button", {
      name: "Authorize and view captured response",
    }),
  );
  expect(mocks.grant).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Reconcile run status" }));
  await waitFor(() =>
    expect(screen.getByText(/run-1 · cancel_requested/)).toBeTruthy(),
  );
  expect(mocks.cancel).toHaveBeenCalledTimes(1);
  expect(mocks.run).toHaveBeenCalledTimes(2);
});

it("reads and saves immutable metric snapshots only after explicit actions", async () => {
  const completedRun = { ...performanceRun, status: "completed" };
  mocks.runs.mockResolvedValue({
    items: [completedRun],
    total: 1,
    next_cursor: null,
  });
  mocks.run.mockResolvedValue(completedRun);

  render(<PerformanceResultsWorkspace />);
  fireEvent.click(screen.getByRole("button", { name: "Load projects" }));
  await screen.findByRole("option", { name: "Project One" });
  fireEvent.change(screen.getByRole("combobox", { name: "Project" }), {
    target: { value: "project-1" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load performance runs" }),
  );
  await screen.findByRole("button", { name: /run-1/ });
  fireEvent.click(screen.getByRole("button", { name: /run-1/ }));
  await screen.findByText("Success QPS");
  expect(mocks.metricSnapshots).not.toHaveBeenCalled();
  expect(mocks.saveMetricSnapshot).not.toHaveBeenCalled();

  fireEvent.click(
    screen.getByRole("button", { name: "Load saved metric snapshots" }),
  );
  await screen.findByText("No saved metric snapshots.");
  expect(mocks.metricSnapshots).toHaveBeenCalledWith("project-1", "run-1");

  fireEvent.click(
    screen.getByRole("button", { name: "Save immutable metrics snapshot" }),
  );
  await screen.findByText("f".repeat(64));
  expect(mocks.saveMetricSnapshot).toHaveBeenCalledWith("project-1", "run-1");
  expect(screen.getByText("account-1")).toBeTruthy();
  fireEvent.click(screen.getByText(/Snapshot .*available/));
  expect(screen.getByText(/Snapshot .*available/)).toBeTruthy();
  expect(screen.getByText("17 req/s")).toBeTruthy();
  expect(screen.getByText("a".repeat(64))).toBeTruthy();
  expect(screen.getAllByText("d".repeat(64)).length).toBeGreaterThan(0);
  expect(screen.getByText("nearest_rank.v1")).toBeTruthy();
  expect(screen.getAllByText("insufficient_samples").length).toBeGreaterThan(0);

  const savedSnapshot = await mocks.saveMetricSnapshot.mock.results[0]?.value;
  if (!savedSnapshot) throw new Error("Snapshot save mock was not invoked");
  mocks.metricSnapshots.mockResolvedValue({
    revisions: [
      {
        ...savedSnapshot,
        id: "e".repeat(64),
        applicability: "synthetic_only",
        metrics: null,
        snapshot_sha256: "e".repeat(64),
      },
    ],
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load saved metric snapshots" }),
  );
  await screen.findByText(/Snapshot e+ · synthetic_only/);
  fireEvent.click(screen.getByText(/Snapshot e+ · synthetic_only/));
  expect(
    screen.getByText("Metrics were not measured for this snapshot."),
  ).toBeTruthy();
  expect(screen.queryByText("17 req/s")).toBeNull();
  expect(screen.queryByText("PASS", { exact: true })).toBeNull();
});

it("clears the response loading state when closing details during evidence access", async () => {
  let resolveEvidence: ((value: Uint8Array) => void) | undefined;
  mocks.dispatches.mockResolvedValue({
    dispatches: [
      {
        ...dispatch,
        state: "succeeded",
        response_sha256: "f".repeat(64),
        response_capture_status: "complete",
      },
    ],
    offset: 0,
    limit: 100,
  });
  mocks.evidence.mockImplementation(
    () =>
      new Promise((resolve) => {
        resolveEvidence = resolve;
      }),
  );

  render(<PerformanceResultsWorkspace />);
  fireEvent.click(screen.getByRole("button", { name: "Load projects" }));
  await screen.findByRole("option", { name: "Project One" });
  fireEvent.change(screen.getByRole("combobox", { name: "Project" }), {
    target: { value: "project-1" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load performance runs" }),
  );
  await screen.findByRole("button", { name: /run-1/ });
  fireEvent.click(screen.getByRole("button", { name: /run-1/ }));
  await screen.findByText("Success QPS");
  fireEvent.click(screen.getByRole("button", { name: "Load dispatches" }));
  await screen.findByText("sample-1");
  fireEvent.click(screen.getByRole("button", { name: "Details" }));
  fireEvent.click(
    await screen.findByRole("button", {
      name: "Authorize and view captured response",
    }),
  );
  await screen.findByRole("button", { name: "Reading response…" });
  expect(mocks.evidence).toHaveBeenCalledTimes(1);

  fireEvent.click(screen.getByRole("button", { name: "Close details" }));

  expect(
    screen.queryByRole("button", { name: "Reading response…" }),
  ).toBeNull();
  expect(screen.queryByLabelText("Loading")).toBeNull();
  resolveEvidence?.(new TextEncoder().encode("private"));
});

it("keeps every frozen matrix slot and selects only an explicitly confirmed revision", async () => {
  const slotId = "a".repeat(64);
  const revisionId = "b".repeat(64);
  const firstProjection = {
    scenario_id: "scenario-1",
    scenario_hash: "c".repeat(64),
    matrix_id: "d".repeat(64),
    matrix_hash: "e".repeat(64),
    slot_count: 2,
    selected_count: 0,
    slots: [
      {
        slot_id: slotId,
        step: 0,
        concurrency: 1,
        repeat: 0,
        status: "revision_not_selected",
        run: {
          id: "run-1",
          status: "completed",
          profile_hash: "f".repeat(64),
          manifest_hash: "1".repeat(64),
          population_count: 4,
        },
        selection: null,
      },
      {
        slot_id: "2".repeat(64),
        step: 1,
        concurrency: 2,
        repeat: 0,
        status: "missing_run",
        run: null,
        selection: null,
      },
    ],
  };
  const selectedProjection = {
    ...firstProjection,
    selected_count: 1,
    slots: [
      {
        ...firstProjection.slots[0]!,
        status: "selected_synthetic_only",
        selection: {
          metrics_revision_id: revisionId,
          selected_by: "reviewer",
          selected_at: "2026-12-30T00:00:00Z",
          applicability: "synthetic_only",
          status_counts: { succeeded: 4 },
          metrics: null,
          population_sha256: "3".repeat(64),
          snapshot_sha256: "4".repeat(64),
        },
      },
      firstProjection.slots[1]!,
    ],
  };
  mocks.matrixProjection
    .mockResolvedValueOnce(firstProjection)
    .mockResolvedValueOnce(selectedProjection);
  mocks.metricSnapshots.mockResolvedValueOnce({
    revisions: [{ id: revisionId, applicability: "synthetic_only" }],
  });

  render(<PerformanceResultsWorkspace />);
  fireEvent.click(screen.getByRole("button", { name: "Load projects" }));
  await screen.findByRole("option", { name: "Project One" });
  fireEvent.change(screen.getByRole("combobox", { name: "Project" }), {
    target: { value: "project-1" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load performance runs" }),
  );
  await screen.findByRole("button", { name: /run-1/ });
  expect(mocks.matrixProjection).not.toHaveBeenCalled();

  fireEvent.click(
    screen.getByRole("button", { name: "Load matrix scenarios" }),
  );
  await screen.findByRole("option", { name: /scenario-1/ });
  fireEvent.change(screen.getByRole("combobox", { name: "Matrix scenario" }), {
    target: { value: "scenario-1" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load matrix projection" }),
  );
  await screen.findByText("No run");
  expect(screen.getByText(/Frozen slots/).textContent).toContain("2");
  expect(mocks.matrixProjection).toHaveBeenCalledTimes(1);

  fireEvent.click(screen.getByRole("button", { name: "Load run revisions" }));
  const revisionSelect = await screen.findByRole("combobox", {
    name: "Revision for slot 1-1",
  });
  expect(revisionSelect).toHaveProperty("value", "");
  expect(mocks.selectMatrixRevision).not.toHaveBeenCalled();
  fireEvent.change(revisionSelect, { target: { value: revisionId } });
  const selectButton = screen.getByRole("button", { name: "Select revision" });
  expect(selectButton).toHaveProperty("disabled", true);
  fireEvent.click(
    screen.getByLabelText("I confirm this exact slot, run, and revision"),
  );
  fireEvent.click(selectButton);

  await screen.findByText(/selected_synthetic_only/);
  expect(screen.getByText("Not a target measurement")).toBeTruthy();
  expect(mocks.selectMatrixRevision).toHaveBeenCalledTimes(1);
  expect(mocks.selectMatrixRevision).toHaveBeenCalledWith(
    "project-1",
    "scenario-1",
    {
      slot_id: slotId,
      run_id: "run-1",
      metrics_revision_id: revisionId,
      confirmed: true,
    },
  );
  expect(mocks.matrixProjection).toHaveBeenCalledTimes(2);
});

it("shows the full missing-slot projection when a frozen matrix has no runs", async () => {
  mocks.runs.mockResolvedValue({ items: [], total: 0, next_cursor: null });
  mocks.scenarios.mockResolvedValue({
    scenarios: [
      {
        id: "empty-scenario",
        component_id: "component-1",
        definition: { matrix: {} },
      },
    ],
  });
  mocks.matrixProjection.mockResolvedValue({
    scenario_id: "empty-scenario",
    scenario_hash: "a".repeat(64),
    matrix_id: "b".repeat(64),
    matrix_hash: "c".repeat(64),
    slot_count: 2,
    selected_count: 0,
    slots: [
      {
        slot_id: "1".repeat(64),
        step: 0,
        concurrency: 1,
        repeat: 0,
        status: "missing_run",
        run: null,
        selection: null,
      },
      {
        slot_id: "2".repeat(64),
        step: 1,
        concurrency: 2,
        repeat: 0,
        status: "missing_run",
        run: null,
        selection: null,
      },
    ],
  });

  render(<PerformanceResultsWorkspace />);
  fireEvent.click(screen.getByRole("button", { name: "Load projects" }));
  await screen.findByRole("option", { name: "Project One" });
  fireEvent.change(screen.getByRole("combobox", { name: "Project" }), {
    target: { value: "project-1" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load performance runs" }),
  );
  await waitFor(() => expect(mocks.runs).toHaveBeenCalledTimes(1));
  expect(mocks.matrixProjection).not.toHaveBeenCalled();

  fireEvent.click(
    screen.getByRole("button", { name: "Load matrix scenarios" }),
  );
  await screen.findByRole("option", { name: /empty-scenario/ });
  expect(mocks.components).toHaveBeenCalledWith(
    "evaluation/projects/project-1/components",
  );
  expect(mocks.scenarios).toHaveBeenCalledWith("project-1", "component-1");
  fireEvent.change(screen.getByRole("combobox", { name: "Matrix scenario" }), {
    target: { value: "empty-scenario" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load matrix projection" }),
  );

  expect(await screen.findAllByText("missing_run")).toHaveLength(2);
  expect(screen.getByText(/Frozen slots/).textContent).toContain("2");
  expect(mocks.matrixProjection).toHaveBeenCalledWith(
    "project-1",
    "empty-scenario",
  );

  fireEvent.change(screen.getByRole("combobox", { name: "Project" }), {
    target: { value: "" },
  });
  await waitFor(() =>
    expect(
      screen.queryByRole("combobox", { name: "Matrix scenario" }),
    ).toBeNull(),
  );
});

it("blocks a second selection POST until the user explicitly reconciles an uncertain write", async () => {
  const slotId = "5".repeat(64);
  const revisionId = "6".repeat(64);
  mocks.matrixProjection.mockResolvedValue({
    scenario_id: "scenario-1",
    scenario_hash: "a".repeat(64),
    matrix_id: "b".repeat(64),
    matrix_hash: "c".repeat(64),
    slot_count: 1,
    selected_count: 0,
    slots: [
      {
        slot_id: slotId,
        step: 0,
        concurrency: 1,
        repeat: 0,
        status: "revision_not_selected",
        run: {
          id: "run-1",
          status: "completed",
          profile_hash: "d".repeat(64),
          manifest_hash: "e".repeat(64),
          population_count: 4,
        },
        selection: null,
      },
    ],
  });
  mocks.metricSnapshots.mockResolvedValue({
    revisions: [{ id: revisionId, applicability: "available" }],
  });
  mocks.selectMatrixRevision.mockRejectedValueOnce(
    new Error("network timeout"),
  );

  render(<PerformanceResultsWorkspace />);
  fireEvent.click(screen.getByRole("button", { name: "Load projects" }));
  await screen.findByRole("option", { name: "Project One" });
  fireEvent.change(screen.getByRole("combobox", { name: "Project" }), {
    target: { value: "project-1" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load performance runs" }),
  );
  await screen.findByRole("button", { name: /run-1/ });
  fireEvent.click(
    screen.getByRole("button", { name: "Load matrix scenarios" }),
  );
  await screen.findByRole("option", { name: /scenario-1/ });
  fireEvent.change(screen.getByRole("combobox", { name: "Matrix scenario" }), {
    target: { value: "scenario-1" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Load matrix projection" }),
  );
  await screen.findByText("revision_not_selected");
  fireEvent.click(screen.getByRole("button", { name: "Load run revisions" }));
  const revisionSelect = await screen.findByRole("combobox", {
    name: "Revision for slot 1-1",
  });
  fireEvent.change(revisionSelect, { target: { value: revisionId } });
  fireEvent.click(
    screen.getByLabelText("I confirm this exact slot, run, and revision"),
  );
  fireEvent.click(screen.getByRole("button", { name: "Select revision" }));
  await screen.findByRole("alert");
  expect(mocks.selectMatrixRevision).toHaveBeenCalledTimes(1);
  expect(
    screen.getByRole("button", { name: "Reconcile projection" }),
  ).toBeTruthy();
  expect(
    screen.getByRole("combobox", { name: "Matrix scenario" }),
  ).toHaveProperty("disabled", true);

  fireEvent.click(screen.getByRole("button", { name: "Reconcile projection" }));
  await waitFor(() => expect(mocks.matrixProjection).toHaveBeenCalledTimes(2));
  expect(mocks.selectMatrixRevision).toHaveBeenCalledTimes(1);
});

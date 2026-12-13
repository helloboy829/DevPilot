import { afterEach, beforeEach, expect, it, rs } from "@rstest/core";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";

import { EvaluationPlanPanel } from "@/components/workspace/evaluation-plan-panel";

const state = rs.hoisted(() => ({
  api: rs.fn(),
  snapshotPayload: null as Record<string, unknown> | null,
  snapshot: null as Record<string, unknown> | null,
  referencePayload: null as Record<string, unknown> | null,
  reference: null as Record<string, unknown> | null,
  referenceSet: null as Record<string, unknown> | null,
  accountId: "account-1",
}));
rs.mock("@/core/evaluation/api", () => ({ evaluationApi: state.api }));
rs.mock("@/core/auth/AuthProvider", () => ({
  useAuth: () => ({ user: { id: state.accountId } }),
}));
const request = {
  id: "r1",
  project_id: "p1",
  component_id: "c1",
  version_label: "Request v1",
  scope: "request_definition_only",
  protected_hash: "a".repeat(64),
};
const dataset = {
  id: "d1",
  project_id: "p1",
  name: "QA v1",
  status: "frozen",
  sample_count: 2,
  revision: 2,
  content_hash: "b".repeat(64),
  purpose: "baseline",
};
const draftDataset = {
  ...dataset,
  id: "d2",
  name: "QA draft v2",
  status: "draft",
};
const consent = /I confirm freezing this definition only/;
function saved(payload: Record<string, unknown>) {
  const definition = { ...payload };
  delete definition.confirmed;
  return {
    id: "plan1",
    project_id: "p1",
    component_id: "c1",
    request_version_id: "r1",
    dataset_id: "d1",
    version_label: payload.version_label,
    definition_hash: "c".repeat(64),
    definition: {
      ...definition,
      dataset_purpose: "baseline",
      sample_order: "sample_id_ascending_cycle.v1",
      evaluation_policy: "human_review_required.v1",
      preflight: { sample_count: 2, request_count: 2, total_body_bytes: 20 },
    },
  };
}
beforeEach(() => {
  state.api.mockReset();
  state.snapshotPayload = null;
  state.snapshot = null;
  state.referencePayload = null;
  state.reference = null;
  state.referenceSet = null;
  state.accountId = "account-1";
  window.localStorage.removeItem(
    "devpilot.dat02.reference.pending.v1:account-1",
  );
  window.localStorage.removeItem(
    "devpilot.dat02.input-snapshot.pending.v1:account-1",
  );
  state.api.mockImplementation(
    async (route: string, payload?: Record<string, unknown>) => {
      if (route.endsWith("/components"))
        return {
          components: [{ id: "c1", name_at_link: "Fixture", kind: "llm" }],
        };
      if (route.endsWith("/datasets"))
        return { datasets: [dataset, draftDataset] };
      if (route.endsWith("/datasets/d2/samples"))
        return {
          samples: [
            {
              sample_id: "q1",
              input: "Question one",
              source_ref: "record:1",
              slice_tag: "default",
            },
            {
              sample_id: "q2",
              input: "Question two",
              source_ref: "record:2",
              slice_tag: "default",
            },
          ],
        };
      if (route.endsWith("/datasets/d2/input-revisions")) {
        if (payload) {
          state.snapshotPayload = payload;
          state.snapshot = {
            id: "input-r1",
            operation_id: String(payload.operation_id),
            project_id: "p1",
            dataset_id: "d2",
            revision: Number(payload.revision),
            source_dataset_hash: "c".repeat(64),
            input_hash: String(payload.input_hash),
            sample_count: 2,
            schema_version: "qa-input-snapshot.v2",
            created_by: "account-1",
            created_at: "2026-12-13T00:00:00Z",
          };
          return {
            input_revision: state.snapshot,
            operation: {
              operation_id: payload.operation_id,
              project_id: "p1",
              operation_kind: "input_snapshot_freeze",
              resource_id: "input-r1",
              resource_sha256: payload.input_hash,
              request_sha256: "f".repeat(64),
              actor_id: "account-1",
              outcome: "committed",
              receipt_sha256: "e".repeat(64),
              created_at: "2026-12-13T00:00:00Z",
            },
          };
        }
        return { input_revisions: state.snapshot ? [state.snapshot] : [] };
      }
      if (
        route.endsWith("/input-revisions/input-r1/reference-sets") &&
        payload
      ) {
        state.referenceSet = {
          id: "refs-r1",
          project_id: "p1",
          input_revision_id: "input-r1",
          revision: 1,
          operation_id: payload.operation_id,
          reference_set_hash: "f".repeat(64),
          item_count: 2,
          items: [
            {
              sample_id: "q1",
              status: "approved",
              reference_revision_id: state.reference?.id ?? "ref-r1",
              content_sha256: state.reference?.content_sha256 ?? "d".repeat(64),
            },
            {
              sample_id: "q2",
              status: "approved",
              reference_revision_id: "ref-q2",
              content_sha256: "a".repeat(64),
            },
          ],
          created_by: "account-1",
          created_at: "2026-12-14T00:00:00Z",
        };
        return {
          reference_set: state.referenceSet,
          operation: {
            operation_id: payload.operation_id,
            operation_kind: "reference_set_create",
            outcome: "committed",
          },
        };
      }
      if (route.endsWith("/input-revisions/input-r1/reference-sets"))
        return {
          reference_sets: state.referenceSet ? [state.referenceSet] : [],
        };
      if (route.endsWith("/input-revisions/input-r1/samples"))
        return { sample_ids: ["q1", "q2"] };
      if (route.includes("/reference-revisions?input_revision_id=input-r1"))
        return {
          references: [
            ...(state.reference ? [state.reference] : []),
            {
              id: "ref-r2",
              project_id: "p1",
              input_revision_id: "input-r1",
              sample_id: "q2",
              revision: 1,
              status: "approved",
              content_sha256: "a".repeat(64),
              content_bytes: 12,
              source_sha256: "b".repeat(64),
              created_by: "account-1",
              created_at: "2026-12-14T00:00:00Z",
              decision_revision: 1,
            },
          ],
        };
      if (route.endsWith("/decisions") && payload && state.reference) {
        state.reference = {
          ...state.reference,
          status: payload.decision,
          decision_revision: Number(state.reference.decision_revision) + 1,
        };
        return {
          decision: {},
          reference: state.reference,
          operation: {
            operation_id: payload.operation_id,
            operation_kind: "decision",
            outcome: "committed",
          },
        };
      }
      if (route.endsWith("/reference-sets") && payload) {
        state.referenceSet = {
          id: "refs-r1",
          project_id: "p1",
          input_revision_id: String(payload.input_revision_id),
          revision: 1,
          operation_id: String(payload.operation_id),
          reference_set_hash: "f".repeat(64),
          item_count: 2,
          items: [
            {
              sample_id: "q1",
              status: "approved",
              reference_revision_id: state.reference?.id ?? "ref-r1",
              content_sha256: state.reference?.content_sha256 ?? "d".repeat(64),
            },
            {
              sample_id: "q2",
              status: "approved",
              reference_revision_id: "ref-q2",
              content_sha256: "a".repeat(64),
            },
          ],
          created_by: "account-1",
          created_at: "2026-12-14T00:00:00Z",
        };
        return {
          reference_set: state.referenceSet,
          operation: {
            operation_id: payload.operation_id,
            operation_kind: "reference_set_create",
            outcome: "committed",
          },
        };
      }
      if (route.endsWith("/ref-r1/revisions") && payload) {
        state.referencePayload = payload;
        state.reference = {
          ...state.reference!,
          id: "ref-r3",
          revision: 2,
          status: "candidate",
          content_sha256: "9".repeat(64),
          decision_revision: 0,
        };
        return {
          reference: state.reference,
          operation: {
            operation_id: payload.operation_id,
            operation_kind: "candidate_replace",
            outcome: "committed",
          },
        };
      }
      if (route.endsWith("/reference-revisions") && payload) {
        state.referencePayload = payload;
        state.reference = {
          id: "ref-r1",
          project_id: "p1",
          input_revision_id: "input-r1",
          sample_id: payload.sample_id,
          revision: 1,
          status: "candidate",
          content_sha256: "d".repeat(64),
          content_bytes: 45,
          source_sha256: "e".repeat(64),
          created_by: "account-1",
          created_at: "2026-12-14T00:00:00Z",
          decision_revision: 0,
        };
        return {
          reference: state.reference,
          operation: {
            operation_id: payload.operation_id,
            operation_kind: "candidate_create",
            outcome: "committed",
          },
        };
      }
      if (route.endsWith("/reveal"))
        return {
          reference_revision_id: route.split("/").at(-2),
          body: "PRIVATE_ANSWER_BODY",
        };
      if (route.endsWith("/request-versions"))
        return { request_versions: [request] };
      if (route.endsWith("/plans"))
        return payload ? saved(payload) : { plans: [] };
      throw new Error("Unexpected route");
    },
  );
});
afterEach(cleanup);
async function ready() {
  fireEvent.click(
    screen.getByRole("button", {
      name: "Load / refresh plan sources",
    }),
  );
  await screen.findByRole("option", { name: /Fixture/ });
  fireEvent.change(screen.getByRole("combobox", { name: "Plan component" }), {
    target: { value: "c1" },
  });
  await screen.findByRole("option", { name: "Request v1" });
  fireEvent.change(screen.getByRole("combobox", { name: "Request version" }), {
    target: { value: "r1" },
  });
  fireEvent.change(
    screen.getByRole("combobox", { name: "QA dataset version" }),
    { target: { value: "d1" } },
  );
  for (const [label, value] of [
    ["Plan version label", "Plan v1"],
    ["Input JSON pointer", "/q"],
    ["Output JSON pointer", "/a"],
  ])
    fireEvent.change(screen.getByLabelText(label!), { target: { value } });
  await waitFor(() =>
    expect(
      screen.getByRole<HTMLButtonElement>("button", {
        name: "Load / refresh plan sources",
      }).disabled,
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("checkbox", { name: consent }));
}
const writes = () =>
  state.api.mock.calls.filter(([, payload]) => payload !== undefined);
it("explicitly freezes a v2 input snapshot and binds the original hash to the plan", async () => {
  render(<EvaluationPlanPanel projectId="p1" zh={false} />);
  await ready();
  await screen.findByRole("option", { name: /QA draft v2/ });
  fireEvent.change(
    screen.getByRole("combobox", { name: "QA dataset version" }),
    { target: { value: "d2" } },
  );
  await waitFor(() =>
    expect(state.api).toHaveBeenCalledWith(
      expect.stringContaining("/datasets/d2/input-revisions"),
      undefined,
      "GET",
      65536,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Create snapshot" }));
  await screen.findByText(/Input snapshot pinned/);
  expect(state.snapshotPayload).toMatchObject({
    revision: 2,
    input_hash: expect.stringMatching(/^[0-9a-f]{64}$/),
    operation_id: expect.stringMatching(/^[0-9a-f-]{36}$/),
  });
  expect(JSON.stringify(state.snapshotPayload)).not.toContain("expected");

  fireEvent.click(screen.getByRole("checkbox", { name: consent }));
  fireEvent.click(
    screen.getByRole("button", { name: "Freeze plan definition" }),
  );
  await waitFor(() => expect(writes()).toHaveLength(2));
  expect(writes()[0]![1]).toMatchObject({
    revision: 2,
    operation_id: state.snapshotPayload!.operation_id,
    input_hash: state.snapshotPayload!.input_hash,
  });
  expect(writes()[1]![1]).toMatchObject({
    input_revision_id: "input-r1",
    input_hash: state.snapshotPayload!.input_hash,
  });
});

it("creates a reference candidate explicitly and reveals its body only after audited action", async () => {
  render(<EvaluationPlanPanel projectId="p1" zh={false} />);
  await ready();
  fireEvent.change(
    screen.getByRole("combobox", { name: "QA dataset version" }),
    {
      target: { value: "d2" },
    },
  );
  await waitFor(() =>
    expect(state.api).toHaveBeenCalledWith(
      expect.stringContaining("/datasets/d2/input-revisions"),
      undefined,
      "GET",
      65536,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Create snapshot" }));
  await screen.findByRole("heading", { name: "Reference lifecycle" });
  fireEvent.change(screen.getByLabelText("Candidate reference answer"), {
    target: { value: "PRIVATE_ANSWER_BODY" },
  });
  expect(
    state.api.mock.calls.some(([route]) => String(route).endsWith("/reveal")),
  ).toBe(false);
  fireEvent.click(
    screen.getByRole("button", { name: "Create candidate revision" }),
  );
  await screen.findByText(/q1 · r1 · candidate/);
  expect(state.referencePayload).toMatchObject({
    input_revision_id: "input-r1",
    sample_id: "q1",
    content: { plain_text: "PRIVATE_ANSWER_BODY" },
    source: { attested: true },
  });
  expect(screen.queryByText("PRIVATE_ANSWER_BODY")).toBeNull();
  expect(
    window.localStorage.getItem(
      "devpilot.dat02.reference.pending.v1:account-1",
    ),
  ).toBeNull();
  fireEvent.click(
    screen.getAllByRole("button", { name: "Audited reveal" })[0]!,
  );
  expect(await screen.findByText("PRIVATE_ANSWER_BODY")).toBeTruthy();
  expect(
    state.api.mock.calls.some(
      ([route, payload]) =>
        String(route).endsWith("/ref-r1/reveal") &&
        payload?.purpose === "reference_review",
    ),
  ).toBe(true);
  fireEvent.click(
    screen.getByRole("button", { name: "Close revealed answer" }),
  );
  expect(screen.queryByText("PRIVATE_ANSWER_BODY")).toBeNull();
  fireEvent.change(screen.getByLabelText("Candidate reference answer"), {
    target: { value: "UPDATED_PRIVATE_ANSWER" },
  });
  fireEvent.click(
    screen.getAllByRole("button", { name: "Create replacement candidate" })[0]!,
  );
  await screen.findByText(/q1 · r2 · candidate/);
  expect(
    state.api.mock.calls.some(
      ([route, payload]) =>
        String(route).endsWith("/ref-r1/revisions") &&
        payload?.expected_previous_revision === 1 &&
        (payload?.content as { plain_text?: string } | undefined)
          ?.plain_text === "UPDATED_PRIVATE_ANSWER",
    ),
  ).toBe(true);
  expect(screen.queryByText("UPDATED_PRIVATE_ANSWER")).toBeNull();
  fireEvent.change(screen.getByLabelText("Decision reason"), {
    target: { value: "Synthetic independent review" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Approve" }));
  await screen.findByText(/q1 · r2 · approved/);
  fireEvent.click(
    screen.getByRole("button", { name: "Freeze reference-set snapshot" }),
  );
  await screen.findByRole("option", { name: /f{12}/ });
  fireEvent.click(
    screen.getAllByRole("button", { name: "Audited reveal" })[0]!,
  );
  expect(await screen.findByText("PRIVATE_ANSWER_BODY")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Reference-set snapshot (optional)"), {
    target: { value: "refs-r1" },
  });
  fireEvent.click(
    screen.getByRole("checkbox", {
      name: "Require current approved references",
    }),
  );
  fireEvent.click(screen.getAllByRole("button", { name: "Revoke" })[0]!);
  expect(screen.queryByText("PRIVATE_ANSWER_BODY")).toBeNull();
  await screen.findByText(/q1 · r2 · revoked/);
  await waitFor(() =>
    expect(screen.queryByText("PRIVATE_ANSWER_BODY")).toBeNull(),
  );
  expect(screen.getByRole("alert").textContent).toMatch(
    /no longer has current approved references/,
  );
  fireEvent.click(screen.getByRole("checkbox", { name: consent }));
  expect(
    screen.getByRole<HTMLButtonElement>("button", {
      name: "Freeze plan definition",
    }).disabled,
  ).toBe(true);
});

it("clears candidate and revealed reference text when the authenticated account changes", async () => {
  const view = render(<EvaluationPlanPanel projectId="p1" zh={false} />);
  await ready();
  fireEvent.change(
    screen.getByRole("combobox", { name: "QA dataset version" }),
    {
      target: { value: "d2" },
    },
  );
  await waitFor(() =>
    expect(state.api).toHaveBeenCalledWith(
      expect.stringContaining("/datasets/d2/input-revisions"),
      undefined,
      "GET",
      65536,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Create snapshot" }));
  await screen.findByRole("heading", { name: "Reference lifecycle" });
  fireEvent.change(screen.getByLabelText("Candidate reference answer"), {
    target: { value: "ACCOUNT_PRIVATE_ANSWER" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Create candidate revision" }),
  );
  await screen.findByText(/q1 · r1 · candidate/);
  fireEvent.click(
    screen.getAllByRole("button", { name: "Audited reveal" })[0]!,
  );
  expect(await screen.findByText("PRIVATE_ANSWER_BODY")).toBeTruthy();
  state.accountId = "account-2";
  view.rerender(<EvaluationPlanPanel projectId="p1" zh={false} />);
  expect(screen.queryByText("PRIVATE_ANSWER_BODY")).toBeNull();
  expect(screen.queryByDisplayValue("ACCOUNT_PRIVATE_ANSWER")).toBeNull();
  expect(
    screen.queryByRole("region", { name: "Reference lifecycle" }),
  ).toBeNull();
});

it("clears an audited reveal when the selected dataset changes", async () => {
  render(<EvaluationPlanPanel projectId="p1" zh={false} />);
  await ready();
  fireEvent.change(
    screen.getByRole("combobox", { name: "QA dataset version" }),
    {
      target: { value: "d2" },
    },
  );
  await waitFor(() =>
    expect(state.api).toHaveBeenCalledWith(
      expect.stringContaining("/datasets/d2/input-revisions"),
      undefined,
      "GET",
      65536,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Create snapshot" }));
  await screen.findByRole("heading", { name: "Reference lifecycle" });
  fireEvent.change(screen.getByLabelText("Candidate reference answer"), {
    target: { value: "PRIVATE_ANSWER_BODY" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Create candidate revision" }),
  );
  await screen.findByText(/q1 · r1 · candidate/);
  fireEvent.click(
    screen.getAllByRole("button", { name: "Audited reveal" })[0]!,
  );
  expect(await screen.findByText("PRIVATE_ANSWER_BODY")).toBeTruthy();
  fireEvent.change(
    screen.getByRole("combobox", { name: "QA dataset version" }),
    {
      target: { value: "d1" },
    },
  );
  expect(screen.queryByText("PRIVATE_ANSWER_BODY")).toBeNull();
  expect(
    screen.queryByRole("region", { name: "Reference lifecycle" }),
  ).toBeNull();
});

it("reconciles a reference candidate by its original operation ID without replay", async () => {
  render(<EvaluationPlanPanel projectId="p1" zh={false} />);
  await ready();
  fireEvent.change(
    screen.getByRole("combobox", { name: "QA dataset version" }),
    {
      target: { value: "d2" },
    },
  );
  await waitFor(() =>
    expect(state.api).toHaveBeenCalledWith(
      expect.stringContaining("/datasets/d2/input-revisions"),
      undefined,
      "GET",
      65536,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Create snapshot" }));
  await screen.findByRole("heading", { name: "Reference lifecycle" });
  fireEvent.change(screen.getByLabelText("Candidate reference answer"), {
    target: { value: "PRIVATE_UNCERTAIN_REFERENCE" },
  });
  const original = state.api.getMockImplementation()!;
  state.api.mockImplementation(
    async (route: string, payload?: Record<string, unknown>) => {
      if (route.endsWith("/reference-revisions") && payload) {
        state.referencePayload = payload;
        state.reference = {
          id: "ref-unknown-r1",
          project_id: "p1",
          input_revision_id: "input-r1",
          sample_id: String(payload.sample_id),
          revision: 1,
          status: "candidate",
          content_sha256: "d".repeat(64),
          content_bytes: 32,
          source_sha256: "e".repeat(64),
          created_by: "account-1",
          created_at: "2026-12-14T00:00:00Z",
          decision_revision: 0,
        };
        throw new Error("Synthetic lost response");
      }
      if (
        route.endsWith(
          `/reference-operations/${String(state.referencePayload?.operation_id)}`,
        )
      ) {
        return {
          status: "committed",
          operation: {
            operation_id: state.referencePayload!.operation_id,
            operation_kind: "candidate_create",
            resource_id: "ref-unknown-r1",
            outcome: "committed",
          },
        };
      }
      return original(route, payload);
    },
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Create candidate revision" }),
  );
  await screen.findByRole("alert");
  const journal = JSON.parse(
    window.localStorage.getItem(
      "devpilot.dat02.reference.pending.v1:account-1",
    )!,
  );
  expect(journal.operation_id).toMatch(/^[0-9a-f-]{36}$/);
  expect(journal.operation_kind).toBe("candidate_create");
  expect(JSON.stringify(journal)).not.toContain("PRIVATE_UNCERTAIN_REFERENCE");
  fireEvent.click(screen.getByRole("button", { name: "Reconcile exact ID" }));
  await screen.findByText(/original operation is confirmed committed/);
  expect(
    window.localStorage.getItem(
      "devpilot.dat02.reference.pending.v1:account-1",
    ),
  ).toBeNull();
  expect(
    state.api.mock.calls.filter(
      ([route, body]) => String(route).endsWith("/reference-revisions") && body,
    ).length,
  ).toBe(1);
  expect(
    state.api.mock.calls.some(([route]) =>
      String(route).endsWith(
        `/reference-operations/${String(state.referencePayload?.operation_id)}`,
      ),
    ),
  ).toBe(true);
  expect(await screen.findByText(/q1 · r1 · candidate/)).toBeTruthy();
});

async function reconcileLostReveal(outcome: "allowed" | "denied") {
  render(<EvaluationPlanPanel projectId="p1" zh={false} />);
  await ready();
  fireEvent.change(
    screen.getByRole("combobox", { name: "QA dataset version" }),
    { target: { value: "d2" } },
  );
  await waitFor(() =>
    expect(state.api).toHaveBeenCalledWith(
      expect.stringContaining("/datasets/d2/input-revisions"),
      undefined,
      "GET",
      65536,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Create snapshot" }));
  await screen.findByRole("heading", { name: "Reference lifecycle" });
  const original = state.api.getMockImplementation()!;
  state.api.mockImplementation(
    async (route: string, payload?: Record<string, unknown>) => {
      if (route.endsWith("/reveal") && payload)
        throw new Error("Lost reveal response");
      if (route.includes("/reference-operations/")) {
        const operationId = route.split("/").at(-1)!;
        return {
          status: "committed",
          operation: {
            operation_id: operationId,
            operation_kind: "body_reveal",
            resource_id: "ref-r1",
            outcome,
          },
        };
      }
      return original(route, payload);
    },
  );
  fireEvent.click(
    screen.getAllByRole("button", { name: "Audited reveal" })[0]!,
  );
  await screen.findByRole("alert");
  const journal = JSON.parse(
    window.localStorage.getItem(
      "devpilot.dat02.reference.pending.v1:account-1",
    )!,
  );
  expect(journal.operation_id).toMatch(/^[0-9a-f-]{36}$/);
  expect(journal.operation_kind).toBe("body_reveal");
  expect(screen.queryByText("PRIVATE_ANSWER_BODY")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Reconcile exact ID" }));
  await screen.findByText(
    outcome === "allowed"
      ? /original body access was authorized and audited/
      : /original body access was denied and audited/,
  );
  expect(
    window.localStorage.getItem(
      "devpilot.dat02.reference.pending.v1:account-1",
    ),
  ).toBeNull();
  expect(
    state.api.mock.calls.filter(
      ([route, payload]) => String(route).endsWith("/reveal") && payload,
    ).length,
  ).toBe(1);
  expect(screen.queryByText("PRIVATE_ANSWER_BODY")).toBeNull();
}

it("reconciles an allowed reveal receipt without plaintext replay", async () => {
  await reconcileLostReveal("allowed");
});

it("reconciles a denied reveal receipt without disclosing body", async () => {
  await reconcileLostReveal("denied");
});

it("performs no implicit reads, key requests, model calls or writes", () => {
  render(<EvaluationPlanPanel projectId="p1" zh={false} />);
  expect(state.api).not.toHaveBeenCalled();
  expect(screen.getByText(/This does not start testing/)).toBeTruthy();
});
it("locks synchronous repeated submission before a response and revokes confirmation", async () => {
  render(<EvaluationPlanPanel projectId="p1" zh={false} />);
  await ready();
  let finish!: (value: unknown) => void;
  let payload: Record<string, unknown>;
  const original = state.api.getMockImplementation()!;
  state.api.mockImplementation(
    (route: string, body?: Record<string, unknown>) => {
      if (!body) return original(route, body);
      payload = body;
      return new Promise((resolve) => {
        finish = resolve;
      });
    },
  );
  const button = screen.getByRole("button", {
    name: "Freeze plan definition",
  });
  act(() => {
    fireEvent.click(button);
    fireEvent.click(button);
  });
  expect(writes()).toHaveLength(1);
  expect(
    screen.getByRole<HTMLInputElement>("checkbox", { name: consent }).checked,
  ).toBe(false);
  await act(async () => {
    finish(saved(payload!));
  });
  expect(screen.getByRole("status").textContent).toContain(
    "not execution approval",
  );
});
it("preserves form but requires an explicit successful reload after unknown writes", async () => {
  render(<EvaluationPlanPanel projectId="p1" zh={false} />);
  await ready();
  const original = state.api.getMockImplementation()!;
  state.api.mockImplementation(
    (route: string, body?: Record<string, unknown>) =>
      body
        ? Promise.reject(new Error("SYNTHETIC_SECRET"))
        : original(route, body),
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Freeze plan definition" }),
  );
  await screen.findByRole("alert");
  expect(screen.getByRole("alert").textContent).not.toContain(
    "SYNTHETIC_SECRET",
  );
  expect(
    screen.getByLabelText<HTMLInputElement>("Plan version label").value,
  ).toBe("Plan v1");
  fireEvent.click(screen.getByRole("checkbox", { name: consent }));
  expect(
    screen.getByRole<HTMLButtonElement>("button", {
      name: "Freeze plan definition",
    }).disabled,
  ).toBe(true);
  expect(writes()).toHaveLength(1);
  fireEvent.click(
    screen.getByRole("button", {
      name: "Refresh versions and plans",
    }),
  );
  await waitFor(() =>
    expect(screen.getByRole("option", { name: "Request v1" })).toBeTruthy(),
  );
  expect(screen.queryByRole("alert")).toBeNull();
  expect(
    screen.getByRole<HTMLSelectElement>("combobox", {
      name: "Request version",
    }).value,
  ).toBe("");
});
it("cannot write cross-component or stale dataset metadata even with checked confirmation", async () => {
  const original = state.api.getMockImplementation()!;
  state.api.mockImplementation(
    (route: string, body?: Record<string, unknown>) =>
      route.endsWith("/request-versions")
        ? Promise.resolve({
            request_versions: [{ ...request, component_id: "other" }],
          })
        : original(route, body),
  );
  render(<EvaluationPlanPanel projectId="p1" zh={false} />);
  await ready();
  expect(
    screen.getByRole<HTMLButtonElement>("button", {
      name: "Freeze plan definition",
    }).disabled,
  ).toBe(true);
  expect(writes()).toHaveLength(0);
});
it("each editable mapping or limit revokes consent", async () => {
  render(<EvaluationPlanPanel projectId="p1" zh={false} />);
  await ready();
  for (const [label, value] of [
    ["Input JSON pointer", "/ q "],
    ["Output JSON pointer", "/ a "],
    ["Concurrency", "2"],
    ["Request timeout (ms)", "20000"],
    ["Total time limit (ms)", "40000"],
    ["Total request-body budget (bytes)", "2048"],
  ]) {
    fireEvent.change(screen.getByLabelText(label!), { target: { value } });
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", { name: consent }).checked,
    ).toBe(false);
    fireEvent.click(screen.getByRole("checkbox", { name: consent }));
  }
  expect(writes()).toHaveLength(0);
});

it("requires renewed confirmation after editing pre-run criteria and sends their frozen version", async () => {
  render(<EvaluationPlanPanel projectId="p1" zh={false} />);
  await ready();
  fireEvent.click(
    screen.getByRole("checkbox", {
      name: "Freeze effectiveness criteria before execution",
    }),
  );
  expect(
    screen.getByRole<HTMLInputElement>("checkbox", { name: consent }).checked,
  ).toBe(false);
  fireEvent.change(screen.getByLabelText("Criteria version label"), {
    target: { value: "Criteria v1" },
  });
  fireEvent.change(screen.getByLabelText("Minimum human pass rate (%)"), {
    target: { value: "85.25" },
  });
  fireEvent.click(screen.getByRole("checkbox", { name: consent }));
  fireEvent.click(
    screen.getByRole("button", { name: "Freeze plan definition" }),
  );
  await waitFor(() => expect(writes()).toHaveLength(1));
  expect(writes()[0]![1]).toHaveProperty(
    "acceptance_criteria.min_pass_rate_bps",
    8525,
  );
  expect(await screen.findByText(/Criteria v1.*85.25%/)).toBeTruthy();
});

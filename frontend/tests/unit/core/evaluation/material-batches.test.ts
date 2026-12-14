import { afterEach, expect, it, rs } from "@rstest/core";

const state = rs.hoisted(() => {
  class EvaluationApiHttpError extends Error {
    constructor(readonly status: number) {
      super("Evaluation operation failed");
      this.name = "EvaluationApiHttpError";
    }
  }
  return { api: rs.fn(), EvaluationApiHttpError };
});
rs.mock("@/core/evaluation/api", () => ({
  evaluationApi: state.api,
  EvaluationApiHttpError: state.EvaluationApiHttpError,
}));

import {
  archiveMaterialBatch,
  createCandidateReviewDecision,
  createMaterialCandidate,
  getMaterialBatchArchive,
  getMaterialBuildOperation,
  getMaterialCandidateContent,
  getMaterialCandidateOperation,
  listCandidateReviewDecisions,
  listMaterialCandidates,
  MaterialCandidateWriteUnknown,
} from "@/core/evaluation/material-batches";

const inputCandidate = {
  candidate_kind: "input" as const,
  persist_content: true as const,
  authorization_basis: "user_provided" as const,
  purpose: "synthetic test fixture",
  sensitivity: "internal" as const,
  retention_until: "2027-01-01T00:00:00Z",
  expected_previous_revision: 0,
  source_bindings: [
    {
      artifact_id: "artifact/1",
      artifact_sha256: "a".repeat(64),
      parser_version: "material-parser.v1",
      source_locations: [{ page: 1 }],
    },
  ],
  input_rows: [
    { sample_id: "s1", input: "synthetic input", source_ref: "page 1" },
  ],
};

afterEach(() => {
  state.api.mockReset();
});

it("lists metadata only and preserves input/reference separation", async () => {
  const response = { input: [{ revision_id: "in1" }], reference: [] };
  state.api.mockResolvedValue(response);
  await expect(listMaterialCandidates("batch/1", "component 1")).resolves.toBe(
    response,
  );
  expect(state.api).toHaveBeenCalledWith(
    "evaluation/material-batches/batch%2F1/components/component%201/candidates",
    undefined,
    "GET",
    262144,
  );
});

it("uses the caller-persisted operation ID and explicit persist confirmation", async () => {
  const operationId = "00000000-0000-4000-8000-000000000001";
  state.api.mockResolvedValue({
    operation_id: operationId,
    revision_id: "rev1",
  });

  await createMaterialCandidate(
    "batch1",
    "component1",
    inputCandidate,
    operationId,
  );

  expect(state.api).toHaveBeenCalledWith(
    "evaluation/material-batches/batch1/components/component1/candidates",
    { ...inputCandidate, operation_id: operationId },
    "POST",
    12 * 1024 * 1024,
    { preserveHttpStatus: true },
  );
});

it("opens plaintext only through a distinct one-shot content DTO", async () => {
  const content = {
    operation_id: "open-id",
    schema: "material-candidate.v1",
    candidate_kind: "input",
    rows: [],
    source_locator_manifest: { version: 1, bindings: [] },
  };
  state.api.mockResolvedValue(content);
  await expect(
    getMaterialCandidateContent("revision 1", "open-id"),
  ).resolves.toBe(content);
  expect(state.api).toHaveBeenCalledWith(
    "evaluation/material-candidates/revision%201/content",
    { operation_id: "open-id", open_content: true },
    "POST",
    12 * 1024 * 1024,
  );
});

it("reconciles an uncertain write by reading the exact original operation ID", async () => {
  const receipt = {
    operation_id: "same-operation",
    operation_kind: "candidate_create",
  };
  state.api.mockResolvedValue(receipt);
  await expect(getMaterialCandidateOperation("same-operation")).resolves.toBe(
    receipt,
  );
  expect(state.api).toHaveBeenCalledTimes(1);
  expect(state.api).toHaveBeenCalledWith(
    "evaluation/material-candidates/operations/same-operation",
    undefined,
    "GET",
    16384,
    { preserveHttpStatus: true },
  );
});

it("classifies a deterministic 4xx candidate rejection without calling it unknown", async () => {
  const operationId = "00000000-0000-4000-8000-000000000005";
  const rejection = new state.EvaluationApiHttpError(409);
  state.api.mockRejectedValue(rejection);

  await expect(
    createMaterialCandidate(
      "batch1",
      "component1",
      inputCandidate,
      operationId,
    ),
  ).rejects.toMatchObject({
    name: "MaterialCandidateWriteRejected",
    operationId,
    status: 409,
  });
  expect(state.api).toHaveBeenCalledTimes(1);
});

it("keeps 5xx candidate outcomes on the GET-only unknown-write path", async () => {
  const operationId = "00000000-0000-4000-8000-000000000006";
  const failure = new state.EvaluationApiHttpError(503);
  state.api.mockRejectedValue(failure);

  await expect(
    createMaterialCandidate(
      "batch1",
      "component1",
      inputCandidate,
      operationId,
    ),
  ).rejects.toMatchObject({
    name: MaterialCandidateWriteUnknown.name,
    operationId,
  });
});

it("treats a mismatched create response ID as unknown and retains the original ID", async () => {
  const operationId = "00000000-0000-4000-8000-000000000003";
  state.api.mockResolvedValue({
    operation_id: "00000000-0000-4000-8000-000000000004",
    revision_id: "rev1",
  });

  await expect(
    createMaterialCandidate(
      "batch1",
      "component1",
      inputCandidate,
      operationId,
    ),
  ).rejects.toMatchObject({
    name: MaterialCandidateWriteUnknown.name,
    operationId,
  });
  expect(state.api).toHaveBeenCalledTimes(1);
});

it("surfaces only the caller-persisted operation ID after uncertain POST and never replays", async () => {
  const operationId = "00000000-0000-4000-8000-000000000002";
  state.api.mockRejectedValue(new Error("network failure"));

  await expect(
    createMaterialCandidate(
      "batch1",
      "component1",
      inputCandidate,
      operationId,
    ),
  ).rejects.toMatchObject({
    name: MaterialCandidateWriteUnknown.name,
    operationId,
  });
  expect(state.api).toHaveBeenCalledTimes(1);
});

it("lists review decisions as metadata and preserves the exact batch/component binding", async () => {
  const response = { decisions: [{ id: "decision-1", decision: "approved" }] };
  state.api.mockResolvedValue(response);
  await expect(
    listCandidateReviewDecisions("batch/1", "component 1"),
  ).resolves.toBe(response);
  expect(state.api).toHaveBeenCalledWith(
    "evaluation/material-batches/batch%2F1/components/component%201/review-decisions",
    undefined,
    "GET",
    262144,
  );
});

it("submits one explicit review decision with the caller operation ID", async () => {
  const operationId = "00000000-0000-4000-8000-000000000010";
  const payload = {
    expected_previous_revision: 0,
    decision: "approved" as const,
    candidate_revision_id: "candidate-1",
    candidate_revision: 1,
    candidate_hash: "a".repeat(64),
    quality_report_hash: "b".repeat(64),
    project_id: "project-1",
    project_component_id: "component-1",
    reason: "reviewed",
  };
  state.api.mockResolvedValue({ ...payload, operation_id: operationId });
  await createCandidateReviewDecision(
    "batch1",
    "component1",
    payload,
    operationId,
  );
  expect(state.api).toHaveBeenCalledWith(
    "evaluation/material-batches/batch1/components/component1/review-decisions",
    { ...payload, operation_id: operationId },
    "POST",
    16384,
  );
});

it("archives with a new operation ID and reconciles only the original receipt", async () => {
  const operationId = "00000000-0000-4000-8000-000000000011";
  const archive = {
    operation_id: operationId,
    manifest_component_count: 1,
    included_component_count: 1,
  };
  state.api.mockResolvedValue(archive);
  await expect(
    archiveMaterialBatch("batch/1", "project/1", "acceptance", operationId),
  ).resolves.toBe(archive);
  expect(state.api).toHaveBeenCalledWith(
    "evaluation/material-batches/batch%2F1/archive",
    {
      operation_id: operationId,
      project_id: "project/1",
      purpose: "acceptance",
      confirmed: true,
    },
    "POST",
    16384,
  );
  state.api.mockResolvedValue({
    operation_id: operationId,
    operation_kind: "batch_archive",
  });
  await getMaterialBuildOperation(operationId);
  expect(state.api).toHaveBeenCalledWith(
    "evaluation/material-batches/build-operations/" + operationId,
    undefined,
    "GET",
    16384,
    { preserveHttpStatus: true },
  );
  state.api.mockResolvedValue(archive);
  await getMaterialBatchArchive(operationId);
  expect(state.api).toHaveBeenCalledWith(
    "evaluation/material-batches/archive-operations/" + operationId,
    undefined,
    "GET",
    262144,
    { preserveHttpStatus: true },
  );
});

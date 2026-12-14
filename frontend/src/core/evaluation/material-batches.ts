import { EvaluationApiHttpError, evaluationApi } from "@/core/evaluation/api";

export type MaterialBatchSummary = {
  id: string;
  name: string;
  status: string;
  component_count: number;
  created_at: string;
  updated_at: string;
  archived_at: string | null;
};

export type MaterialBatchDetail = MaterialBatchSummary & {
  components: {
    component_id: string;
    name: string;
    kind: string;
    purpose: string;
    status: string;
    reason: string | null;
    artifact_ids: string[];
  }[];
  artifacts: {
    id: string;
    file_name: string;
    authorization_basis: string;
    purpose: string;
    sensitivity: string;
    retention_until: string;
    status: string;
    sha256: string | null;
    size_bytes: number | null;
    created_at: string;
    uploaded_at: string | null;
    parse_status: string;
    parser_version: string | null;
    parse_result_hash: string | null;
    parse_block_count: number | null;
    parse_reason: string | null;
    parsed_at: string | null;
  }[];
};

export type MaterialPreviewResult = {
  operation_id: string;
  parse_status: "parsed" | "blocked";
  parser_version: string;
  blocks: { text: string; source_location: string }[];
  reason: string | null;
  result_hash: string;
};

export type MaterialPreviewReceipt = {
  operation_id: string;
  parse_status: "parsed" | "blocked";
  parser_version: string;
  result_hash: string;
  block_count: number;
  reason: string | null;
  created_at: string;
};

export type MaterialCandidateKind = "input" | "reference";
export type MaterialCandidateRow = {
  sample_id: string;
  source_ref: string;
} & ({ input: string; slice_tag?: string } | { expected: string });

export type MaterialCandidateSourceBinding = {
  artifact_id: string;
  artifact_sha256: string;
  parser_version: string;
  source_locations: Record<string, string | number>[];
};

export type MaterialCandidateCreate = {
  candidate_kind: MaterialCandidateKind;
  persist_content: true;
  authorization_basis:
    | "user_provided"
    | "public_domain"
    | "license"
    | "contract"
    | "explicit_consent";
  purpose: string;
  sensitivity: "public" | "internal" | "confidential" | "restricted";
  retention_until: string;
  expected_previous_revision: number;
  source_bindings: MaterialCandidateSourceBinding[];
  input_revision_id?: string | null;
  input_revision_hash?: string | null;
  input_rows?: (MaterialCandidateRow & { input: string })[];
  reference_rows?: (MaterialCandidateRow & { expected: string })[];
};

export type MaterialCandidateQuality = {
  status: "pass" | "warning" | "blocked";
  rules_version: string;
  report_sha256: string;
  issues: { code: string; sample_id?: string | null }[];
};

/** Safe metadata projection. Plaintext rows are intentionally not part of this DTO. */
export type MaterialCandidateMetadata = {
  revision_id: string;
  batch_id: string;
  component_id: string;
  candidate_kind: MaterialCandidateKind;
  revision: number;
  operation_id: string;
  content_sha256: string;
  size_bytes?: number;
  source_manifest_version: number;
  source_manifest_sha256: string;
  authorization_basis: MaterialCandidateCreate["authorization_basis"];
  purpose: string;
  sensitivity: MaterialCandidateCreate["sensitivity"];
  retention_until: string;
  created_at: string;
  linked_input_revision_id: string | null;
  linked_input_hash: string | null;
  quality: MaterialCandidateQuality;
};

export type MaterialCandidateList = {
  input: MaterialCandidateMetadata[];
  reference: MaterialCandidateMetadata[];
};

/** One-shot plaintext response, separate from metadata/list and receipts. */
export type MaterialCandidateContent = {
  operation_id: string;
  schema: "material-candidate.v1";
  candidate_kind: MaterialCandidateKind;
  rows: MaterialCandidateRow[];
  source_locator_manifest: {
    version: number;
    bindings: MaterialCandidateSourceBinding[];
  };
};

export type MaterialCandidateOperationReceipt = {
  operation_id: string;
  operation_kind: "candidate_create" | "content_open";
  candidate_revision_id: string;
  content_sha256: string;
  created_at: string;
};

export class MaterialCandidateWriteRejected extends Error {
  constructor(
    readonly operationId: string,
    readonly status: number,
  ) {
    super("Candidate write was rejected");
    this.name = "MaterialCandidateWriteRejected";
  }
}

export class MaterialCandidateWriteUnknown extends Error {
  constructor(readonly operationId: string) {
    super("Candidate write outcome is unknown");
    this.name = "MaterialCandidateWriteUnknown";
  }
}

export function listMaterialBatches() {
  return evaluationApi<{ batches: MaterialBatchSummary[] }>(
    "evaluation/material-batches?limit=100&offset=0",
    undefined,
    "GET",
    262144,
  );
}

export function getMaterialBatch(batchId: string) {
  return evaluationApi<MaterialBatchDetail>(
    `evaluation/material-batches/${encodeURIComponent(batchId)}`,
    undefined,
    "GET",
    262144,
  );
}

export function previewMaterialAttachment(
  batchId: string,
  artifactId: string,
  operationId: string,
) {
  return evaluationApi<MaterialPreviewResult>(
    `evaluation/material-batches/${encodeURIComponent(batchId)}/attachments/${encodeURIComponent(artifactId)}/preview`,
    { operation_id: operationId, open_content: true },
    "POST",
    4 * 1024 * 1024,
  );
}

export function getMaterialPreviewReceipt(operationId: string) {
  return evaluationApi<MaterialPreviewReceipt>(
    `evaluation/material-batches/previews/${encodeURIComponent(operationId)}`,
    undefined,
    "GET",
    16384,
  );
}

export function listMaterialCandidates(batchId: string, componentId: string) {
  return evaluationApi<MaterialCandidateList>(
    `evaluation/material-batches/${encodeURIComponent(batchId)}/components/${encodeURIComponent(componentId)}/candidates`,
    undefined,
    "GET",
    262144,
  );
}

export async function createMaterialCandidate(
  batchId: string,
  componentId: string,
  candidate: MaterialCandidateCreate,
  operationId: string,
) {
  try {
    const result = await evaluationApi<MaterialCandidateMetadata>(
      `evaluation/material-batches/${encodeURIComponent(batchId)}/components/${encodeURIComponent(componentId)}/candidates`,
      { ...candidate, operation_id: operationId },
      "POST",
      12 * 1024 * 1024,
      { preserveHttpStatus: true },
    );
    if (result.operation_id !== operationId)
      throw new Error("Candidate create operation ID mismatch");
    return result;
  } catch (error) {
    if (
      error instanceof EvaluationApiHttpError &&
      error.status >= 400 &&
      error.status < 500 &&
      ![408, 425, 429].includes(error.status)
    )
      throw new MaterialCandidateWriteRejected(operationId, error.status);
    // Network failures, retryable HTTP outcomes, and invalid success responses
    // may have committed. Expose only the original ID; never retain or replay body.
    throw new MaterialCandidateWriteUnknown(operationId);
  }
}

export function getMaterialCandidateContent(
  revisionId: string,
  operationId: string,
) {
  return evaluationApi<MaterialCandidateContent>(
    `evaluation/material-candidates/${encodeURIComponent(revisionId)}/content`,
    { operation_id: operationId, open_content: true },
    "POST",
    12 * 1024 * 1024,
  );
}

export function getMaterialCandidateOperation(operationId: string) {
  return evaluationApi<MaterialCandidateOperationReceipt>(
    `evaluation/material-candidates/operations/${encodeURIComponent(operationId)}`,
    undefined,
    "GET",
    16384,
    { preserveHttpStatus: true },
  );
}

export type CandidateReviewDecision = {
  id: string;
  operation_id: string;
  batch_id: string;
  component_id: string;
  revision: number;
  decision: "approved" | "rejected" | "changes_requested" | "excluded";
  candidate_revision_id: string | null;
  candidate_revision: number | null;
  candidate_hash: string | null;
  quality_report_hash: string | null;
  project_id: string | null;
  project_component_id: string | null;
  reason: string;
  created_at: string;
};

export type MaterialBuildOperationReceipt = {
  operation_id: string;
  operation_kind: "review_decision" | "batch_archive";
  batch_id: string;
  resource_id: string;
  outcome: "committed";
  created_at: string;
};

export type MaterialBatchArchive = {
  id: string;
  operation_id: string;
  batch_id: string;
  project_id: string;
  manifest_component_count: number;
  included_component_count: number;
  excluded_component_count: number;
  unarchived_reference_candidate_count: number;
  archive_sha256: string;
  components: Array<{
    component_id: string;
    outcome: "included" | "excluded";
    project_id: string;
    project_component_id: string | null;
    dataset_id: string | null;
    review_decision_id: string;
    candidate_revision_id: string | null;
    candidate_hash: string | null;
    input_revision_id: string | null;
    input_hash: string | null;
    dataset_hash: string | null;
    reason: string;
  }>;
  created_at: string;
};

export function listCandidateReviewDecisions(
  batchId: string,
  componentId: string,
) {
  return evaluationApi<{ decisions: CandidateReviewDecision[] }>(
    `evaluation/material-batches/${encodeURIComponent(batchId)}/components/${encodeURIComponent(componentId)}/review-decisions`,
    undefined,
    "GET",
    262144,
  );
}

export function createCandidateReviewDecision(
  batchId: string,
  componentId: string,
  payload: Omit<
    CandidateReviewDecision,
    | "id"
    | "operation_id"
    | "batch_id"
    | "component_id"
    | "revision"
    | "created_at"
  > & { expected_previous_revision: number },
  operationId: string,
) {
  return evaluationApi<CandidateReviewDecision>(
    `evaluation/material-batches/${encodeURIComponent(batchId)}/components/${encodeURIComponent(componentId)}/review-decisions`,
    { ...payload, operation_id: operationId },
    "POST",
    16384,
  );
}

export function archiveMaterialBatch(
  batchId: string,
  projectId: string,
  purpose: "baseline" | "acceptance",
  operationId: string,
) {
  return evaluationApi<MaterialBatchArchive>(
    `evaluation/material-batches/${encodeURIComponent(batchId)}/archive`,
    {
      operation_id: operationId,
      project_id: projectId,
      purpose,
      confirmed: true,
    },
    "POST",
    16384,
  );
}

export function getMaterialBuildOperation(operationId: string) {
  return evaluationApi<MaterialBuildOperationReceipt>(
    `evaluation/material-batches/build-operations/${encodeURIComponent(operationId)}`,
    undefined,
    "GET",
    16384,
    { preserveHttpStatus: true },
  );
}

export function getMaterialBatchArchive(operationId: string) {
  return evaluationApi<MaterialBatchArchive>(
    `evaluation/material-batches/archive-operations/${encodeURIComponent(operationId)}`,
    undefined,
    "GET",
    262144,
    { preserveHttpStatus: true },
  );
}

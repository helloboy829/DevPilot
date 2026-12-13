import { evaluationApi } from "@/core/evaluation/api";

export type InputSnapshotSample = {
  sample_id: string;
  input: string;
  source_ref: string;
  slice_tag: string;
};
export type InputSnapshot = {
  id: string;
  operation_id: string;
  project_id: string;
  dataset_id: string;
  revision: number;
  source_dataset_hash: string;
  input_hash: string;
  sample_count: number;
  schema_version: "qa-input-snapshot.v2";
  created_by: string;
  created_at: string;
};
export type ReferenceStatusV2 =
  | "not_provided"
  | "candidate"
  | "approved"
  | "rejected"
  | "revoked";
export type ReferenceMetadata = {
  id: string;
  project_id: string;
  input_revision_id: string;
  sample_id: string;
  revision: number;
  status: Exclude<ReferenceStatusV2, "not_provided">;
  content_sha256: string;
  content_bytes: number;
  source_sha256: string;
  created_by: string;
  created_at: string;
  decision_revision: number;
};
export type ReferenceOperation = {
  operation_id: string;
  project_id: string;
  operation_kind: string;
  resource_id: string;
  resource_sha256: string | null;
  request_sha256: string;
  actor_id: string;
  outcome: "committed" | "allowed" | "denied" | "unresolved";
  receipt_sha256: string;
  created_at: string;
};
export type ReferenceSetItem = {
  sample_id: string;
  status: ReferenceStatusV2;
  reference_revision_id: string | null;
  content_sha256: string | null;
};
export type ReferenceSet = {
  id: string;
  project_id: string;
  input_revision_id: string;
  revision: number;
  operation_id: string;
  reference_set_hash: string;
  item_count: number;
  items: ReferenceSetItem[];
  created_by: string;
  created_at: string;
};
const base = (projectId: string) =>
  `evaluation/projects/${encodeURIComponent(projectId)}`;
const UUID =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const HASH = /^[0-9a-f]{64}$/;
function canonicalAsciiJson(value: unknown): string {
  if (value === null || typeof value === "boolean" || typeof value === "number")
    return JSON.stringify(value);
  if (typeof value === "string")
    return JSON.stringify(value).replace(
      /[\u007f-\uffff]/g,
      (ch) => `\\u${ch.charCodeAt(0).toString(16).padStart(4, "0")}`,
    );
  if (Array.isArray(value))
    return `[${value.map(canonicalAsciiJson).join(",")}]`;
  if (typeof value === "object") {
    const record = value as Record<string, unknown>;
    return `{${Object.keys(record)
      .sort()
      .map(
        (key) =>
          `${canonicalAsciiJson(key)}:${canonicalAsciiJson(record[key])}`,
      )
      .join(",")}}`;
  }
  throw new Error("Invalid snapshot value");
}
export async function inputSnapshotHash(
  samples: InputSnapshotSample[],
): Promise<string> {
  if (!Array.isArray(samples) || samples.length < 1 || samples.length > 500)
    throw new Error("Invalid snapshot samples");
  const ids = new Set<string>();
  const normalized = samples
    .map((sample) => {
      if (
        !sample ||
        typeof sample.sample_id !== "string" ||
        !/^[A-Za-z0-9_-]{1,80}$/.test(sample.sample_id) ||
        typeof sample.input !== "string" ||
        sample.input.length < 1 ||
        sample.input.length > 10000 ||
        typeof sample.source_ref !== "string" ||
        sample.source_ref.length < 1 ||
        sample.source_ref.length > 500 ||
        typeof sample.slice_tag !== "string" ||
        sample.slice_tag.length < 1 ||
        sample.slice_tag.length > 80 ||
        ids.has(sample.sample_id)
      )
        throw new Error("Invalid snapshot sample");
      ids.add(sample.sample_id);
      return {
        sample_id: sample.sample_id,
        input: sample.input,
        source_ref: sample.source_ref,
        slice_tag: sample.slice_tag,
      };
    })
    .sort((a, b) =>
      a.sample_id < b.sample_id ? -1 : a.sample_id > b.sample_id ? 1 : 0,
    );
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(
      canonicalAsciiJson({
        schema: "qa-input-snapshot.v2",
        samples: normalized,
      }),
    ),
  );
  return [...new Uint8Array(digest)]
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");
}
export async function listInputSnapshots(projectId: string, datasetId: string) {
  return evaluationApi<{ input_revisions: InputSnapshot[] }>(
    `${base(projectId)}/datasets/${encodeURIComponent(datasetId)}/input-revisions`,
    undefined,
    "GET",
    65536,
  );
}
export function freezeInputSnapshot(
  projectId: string,
  datasetId: string,
  revision: number,
  inputHash: string,
  operationId: string,
) {
  if (
    !UUID.test(operationId) ||
    !HASH.test(inputHash) ||
    !Number.isSafeInteger(revision) ||
    revision < 1
  )
    throw new Error("Invalid input snapshot operation");
  return evaluationApi<{
    input_revision: InputSnapshot;
    operation: ReferenceOperation;
  }>(
    `${base(projectId)}/datasets/${encodeURIComponent(datasetId)}/input-revisions`,
    { revision, input_hash: inputHash, operation_id: operationId },
    "POST",
    16384,
    { preserveHttpStatus: true },
  );
}
export async function getReferenceOperation(
  projectId: string,
  operationId: string,
) {
  if (!UUID.test(operationId)) throw new Error("Invalid operation ID");
  return evaluationApi<{
    status: "unknown" | "committed" | "unresolved";
    operation_id?: string;
    operation?: ReferenceOperation;
  }>(
    `${base(projectId)}/reference-operations/${operationId}`,
    undefined,
    "GET",
    16384,
  );
}
export async function listReferenceSets(
  projectId: string,
  inputRevisionId: string,
) {
  return evaluationApi<{ reference_sets: ReferenceSet[] }>(
    `${base(projectId)}/input-revisions/${encodeURIComponent(inputRevisionId)}/reference-sets`,
    undefined,
    "GET",
    131072,
  );
}
export async function listInputSnapshotSampleIds(
  projectId: string,
  inputRevisionId: string,
) {
  return evaluationApi<{ sample_ids: string[] }>(
    `${base(projectId)}/input-revisions/${encodeURIComponent(inputRevisionId)}/samples`,
    undefined,
    "GET",
    32768,
  );
}
export async function listReferenceMetadata(
  projectId: string,
  inputRevisionId: string,
) {
  return evaluationApi<{ references: ReferenceMetadata[] }>(
    `${base(projectId)}/reference-revisions?input_revision_id=${encodeURIComponent(inputRevisionId)}`,
    undefined,
    "GET",
    131072,
  );
}
export function createReferenceCandidate(
  projectId: string,
  payload: {
    input_revision_id: string;
    sample_id: string;
    operation_id: string;
    content: { plain_text: string };
    source: {
      label: string;
      reference: string;
      authorization_basis: string;
      attested: true;
    };
  },
) {
  if (!UUID.test(payload.operation_id)) throw new Error("Invalid operation ID");
  return evaluationApi<{
    reference: ReferenceMetadata;
    operation: ReferenceOperation;
  }>(`${base(projectId)}/reference-revisions`, payload, "POST", 32768, {
    preserveHttpStatus: true,
  });
}
export function replaceReferenceCandidate(
  projectId: string,
  revisionId: string,
  expectedPreviousRevision: number,
  operationId: string,
  content: { plain_text: string },
  source: {
    label: string;
    reference: string;
    authorization_basis: string;
    attested: true;
  },
) {
  if (
    !UUID.test(operationId) ||
    !Number.isSafeInteger(expectedPreviousRevision) ||
    expectedPreviousRevision < 1
  )
    throw new Error("Invalid reference replacement operation");
  return evaluationApi<{
    reference: ReferenceMetadata;
    operation: ReferenceOperation;
  }>(
    `${base(projectId)}/reference-revisions/${encodeURIComponent(revisionId)}/revisions`,
    {
      expected_previous_revision: expectedPreviousRevision,
      operation_id: operationId,
      content,
      source,
    },
    "POST",
    32768,
    { preserveHttpStatus: true },
  );
}
export function decideReference(
  projectId: string,
  revisionId: string,
  payload: {
    expected_revision: number;
    decision: "approved" | "rejected" | "revoked";
    reason: string;
    operation_id: string;
  },
) {
  if (!UUID.test(payload.operation_id)) throw new Error("Invalid operation ID");
  return evaluationApi<{
    decision: unknown;
    reference: ReferenceMetadata;
    operation: ReferenceOperation;
  }>(
    `${base(projectId)}/reference-revisions/${encodeURIComponent(revisionId)}/decisions`,
    payload,
    "POST",
    32768,
    { preserveHttpStatus: true },
  );
}
export function createReferenceSet(
  projectId: string,
  inputRevisionId: string,
  sampleIds: string[],
  operationId: string,
) {
  if (!UUID.test(operationId)) throw new Error("Invalid operation ID");
  return evaluationApi<{
    reference_set: ReferenceSet;
    operation: ReferenceOperation;
  }>(
    `${base(projectId)}/reference-sets`,
    {
      input_revision_id: inputRevisionId,
      required_sample_ids: sampleIds,
      operation_id: operationId,
    },
    "POST",
    65536,
    { preserveHttpStatus: true },
  );
}
export function revealReferenceBody(
  projectId: string,
  revisionId: string,
  purpose: "reference_review" | "automatic_evaluation" | "manual_assessment",
  operationId: string,
) {
  if (!UUID.test(operationId)) throw new Error("Invalid operation ID");
  return evaluationApi<{ reference_revision_id: string; body: string }>(
    `${base(projectId)}/reference-revisions/${encodeURIComponent(revisionId)}/reveal`,
    { purpose, operation_id: operationId },
    "POST",
    16384,
    { preserveHttpStatus: true },
  );
}

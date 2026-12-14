const STORAGE_PREFIX = "devpilot.material-candidate.pending.v1:";
const MAX_PENDING_OPERATIONS = 100;
const MAX_STORAGE_BYTES = 16 * 1024;
const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export type CandidateOperationKind =
  | "candidate_create"
  | "content_open"
  | "review_decision"
  | "batch_archive";

export type PendingCandidateOperation = {
  operationId: string;
  operationKind: CandidateOperationKind;
  needsReconciliation: boolean;
};

type StoredCandidateOperation = Pick<
  PendingCandidateOperation,
  "operationId" | "operationKind"
>;

export type CandidatePendingStorage = Pick<
  Storage,
  "getItem" | "setItem" | "removeItem"
>;

function browserStorage(): CandidatePendingStorage {
  if (typeof window === "undefined")
    throw new Error("Candidate operation storage is unavailable");
  return window.localStorage;
}

function storageKey(accountId: string) {
  if (!accountId.trim())
    throw new Error("Candidate operation account is required");
  return `${STORAGE_PREFIX}${encodeURIComponent(accountId)}`;
}

function parseStoredOperations(raw: string | null): StoredCandidateOperation[] {
  if (raw === null) return [];
  if (new TextEncoder().encode(raw).byteLength > MAX_STORAGE_BYTES)
    throw new Error("Candidate operation storage exceeds its limit");
  const parsed: unknown = JSON.parse(raw);
  if (!Array.isArray(parsed) || parsed.length > MAX_PENDING_OPERATIONS)
    throw new Error("Candidate operation storage is invalid");

  const operations = parsed.map((value): StoredCandidateOperation => {
    if (
      typeof value !== "object" ||
      value === null ||
      !("operationId" in value) ||
      typeof value.operationId !== "string" ||
      !UUID_PATTERN.test(value.operationId) ||
      !("operationKind" in value) ||
      (value.operationKind !== "candidate_create" &&
        value.operationKind !== "content_open" &&
        value.operationKind !== "review_decision" &&
        value.operationKind !== "batch_archive") ||
      Object.keys(value).some(
        (key) => key !== "operationId" && key !== "operationKind",
      )
    )
      throw new Error("Candidate operation storage is invalid");
    return {
      operationId: value.operationId,
      operationKind: value.operationKind,
    };
  });
  if (
    new Set(operations.map((operation) => operation.operationId)).size !==
    operations.length
  )
    throw new Error("Candidate operation storage contains duplicate IDs");
  return operations;
}

function readStoredOperations(
  accountId: string,
  storage: CandidatePendingStorage,
) {
  return parseStoredOperations(storage.getItem(storageKey(accountId)));
}

function writeStoredOperations(
  accountId: string,
  operations: StoredCandidateOperation[],
  storage: CandidatePendingStorage,
) {
  if (operations.length > MAX_PENDING_OPERATIONS)
    throw new Error("Too many unresolved candidate operations");
  const key = storageKey(accountId);
  if (operations.length === 0) {
    storage.removeItem(key);
    return;
  }
  const serialized = JSON.stringify(operations);
  if (new TextEncoder().encode(serialized).byteLength > MAX_STORAGE_BYTES)
    throw new Error("Candidate operation storage exceeds its limit");
  storage.setItem(key, serialized);
}

export function loadPendingCandidateOperations(
  accountId: string,
  storage: CandidatePendingStorage = browserStorage(),
): PendingCandidateOperation[] {
  return readStoredOperations(accountId, storage).map((operation) => ({
    ...operation,
    // Restored entries are always treated as unresolved. Reconciliation is explicit.
    needsReconciliation: true,
  }));
}

export function persistPendingCandidateOperation(
  accountId: string,
  operation: Pick<PendingCandidateOperation, "operationId" | "operationKind">,
  storage: CandidatePendingStorage = browserStorage(),
) {
  if (!UUID_PATTERN.test(operation.operationId))
    throw new Error("Candidate operation ID is invalid");
  const current = readStoredOperations(accountId, storage);
  const existing = current.find(
    (item) => item.operationId === operation.operationId,
  );
  if (existing)
    throw new Error(
      existing.operationKind === operation.operationKind
        ? "Candidate operation ID is already pending"
        : "Candidate operation ID kind collision",
    );
  writeStoredOperations(accountId, [...current, operation], storage);
}

export function removePendingCandidateOperation(
  accountId: string,
  operationId: string,
  operationKind: CandidateOperationKind,
  storage: CandidatePendingStorage = browserStorage(),
) {
  const current = readStoredOperations(accountId, storage);
  writeStoredOperations(
    accountId,
    current.filter(
      (item) =>
        item.operationId !== operationId ||
        item.operationKind !== operationKind,
    ),
    storage,
  );
}

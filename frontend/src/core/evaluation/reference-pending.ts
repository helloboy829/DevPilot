const PREFIX = "devpilot.dat02.reference.pending.v1:";
const UUID =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const KINDS = new Set([
  "candidate_create",
  "candidate_replace",
  "decision",
  "reference_set_create",
  "body_reveal",
]);
export type PendingReferenceOperation = {
  operation_id: string;
  operation_kind: string;
};
type StorageLike = Pick<Storage, "getItem" | "setItem" | "removeItem">;
function key(accountId: string) {
  if (!accountId.trim()) throw new Error("Account is required");
  return `${PREFIX}${encodeURIComponent(accountId)}`;
}
function browserStorage(): StorageLike {
  if (typeof window === "undefined")
    throw new Error("Pending-operation storage is unavailable");
  return window.localStorage;
}
export function readPendingReferenceOperation(
  accountId: string,
  storage: StorageLike = browserStorage(),
): PendingReferenceOperation | null {
  const raw = storage.getItem(key(accountId));
  if (raw === null) return null;
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    throw new Error("Pending operation journal is invalid");
  }
  if (!value || typeof value !== "object")
    throw new Error("Pending operation journal is invalid");
  const item = value as Record<string, unknown>;
  if (
    typeof item.operation_id !== "string" ||
    !UUID.test(item.operation_id) ||
    typeof item.operation_kind !== "string" ||
    !KINDS.has(item.operation_kind)
  )
    throw new Error("Pending operation journal is invalid");
  return {
    operation_id: item.operation_id,
    operation_kind: item.operation_kind,
  };
}
export function persistPendingReferenceOperation(
  accountId: string,
  operation: PendingReferenceOperation,
  storage: StorageLike = browserStorage(),
) {
  if (
    !UUID.test(operation.operation_id) ||
    !KINDS.has(operation.operation_kind)
  )
    throw new Error("Pending operation is invalid");
  if (readPendingReferenceOperation(accountId, storage))
    throw new Error("An operation is already unresolved");
  storage.setItem(key(accountId), JSON.stringify(operation));
}
export function clearPendingReferenceOperation(
  accountId: string,
  operation: PendingReferenceOperation,
  storage: StorageLike = browserStorage(),
) {
  if (
    readPendingReferenceOperation(accountId, storage)?.operation_id ===
      operation.operation_id &&
    readPendingReferenceOperation(accountId, storage)?.operation_kind ===
      operation.operation_kind
  )
    storage.removeItem(key(accountId));
}

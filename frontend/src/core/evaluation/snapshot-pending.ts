const PREFIX = "devpilot.dat02.input-snapshot.pending.v1:";
const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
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
export function readPendingInputSnapshotOperation(
  accountId: string,
  storage: StorageLike = browserStorage(),
): string | null {
  const value = storage.getItem(key(accountId));
  if (value === null) return null;
  if (!UUID_PATTERN.test(value))
    throw new Error("Pending operation journal is invalid");
  return value;
}
export function persistPendingInputSnapshotOperation(
  accountId: string,
  operationId: string,
  storage: StorageLike = browserStorage(),
) {
  if (!UUID_PATTERN.test(operationId))
    throw new Error("Operation ID is invalid");
  if (readPendingInputSnapshotOperation(accountId, storage) !== null)
    throw new Error("An operation is already unresolved");
  storage.setItem(key(accountId), operationId);
}
export function clearPendingInputSnapshotOperation(
  accountId: string,
  operationId: string,
  storage: StorageLike = browserStorage(),
) {
  if (!UUID_PATTERN.test(operationId))
    throw new Error("Operation ID is invalid");
  if (readPendingInputSnapshotOperation(accountId, storage) === operationId)
    storage.removeItem(key(accountId));
}

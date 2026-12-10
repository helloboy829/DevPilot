import { expect, it } from "@rstest/core";

import {
  loadPendingCandidateOperations,
  persistPendingCandidateOperation,
  removePendingCandidateOperation,
  type CandidatePendingStorage,
} from "@/core/evaluation/material-candidate-pending";

function memoryStorage(): CandidatePendingStorage {
  const values = new Map<string, string>();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => void values.set(key, value),
    removeItem: (key) => void values.delete(key),
  };
}

const operation = {
  operationId: "00000000-0000-4000-8000-000000000001",
  operationKind: "candidate_create" as const,
};

it("restores only account-scoped operation IDs and marks them for explicit reconciliation", () => {
  const storage = memoryStorage();
  persistPendingCandidateOperation("account-a", operation, storage);

  expect(loadPendingCandidateOperations("account-a", storage)).toEqual([
    { ...operation, needsReconciliation: true },
  ]);
  expect(loadPendingCandidateOperations("account-b", storage)).toEqual([]);
  const saved = storage.getItem(
    "devpilot.material-candidate.pending.v1:account-a",
  );
  expect(saved).toBe(JSON.stringify([operation]));
  expect(saved).not.toContain("candidate body");
});

it("removes only the exact operation after its matching receipt is confirmed", () => {
  const storage = memoryStorage();
  persistPendingCandidateOperation("account-a", operation, storage);
  persistPendingCandidateOperation(
    "account-a",
    {
      operationId: "00000000-0000-4000-8000-000000000002",
      operationKind: "content_open",
    },
    storage,
  );

  removePendingCandidateOperation("account-a", operation.operationId, storage);

  expect(loadPendingCandidateOperations("account-a", storage)).toEqual([
    {
      operationId: "00000000-0000-4000-8000-000000000002",
      operationKind: "content_open",
      needsReconciliation: true,
    },
  ]);
});

it("does not silently discard malformed or unavailable pending-operation storage", () => {
  const storage = memoryStorage();
  storage.setItem(
    "devpilot.material-candidate.pending.v1:account-a",
    "not-json",
  );
  expect(() => loadPendingCandidateOperations("account-a", storage)).toThrow();

  const unavailable: CandidatePendingStorage = {
    getItem: () => null,
    setItem: () => {
      throw new Error("quota exceeded");
    },
    removeItem: () => {
      throw new Error("storage unavailable");
    },
  };
  expect(() =>
    persistPendingCandidateOperation("account-a", operation, unavailable),
  ).toThrow();
});

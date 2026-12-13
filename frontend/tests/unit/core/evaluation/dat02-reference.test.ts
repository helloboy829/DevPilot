import { expect, it } from "@rstest/core";

import { buildPlanPayload, initialPlanForm } from "@/core/evaluation/plan-form";
import type { PlanSnapshotBinding } from "@/core/evaluation/plan-types";
import {
  clearPendingReferenceOperation,
  persistPendingReferenceOperation,
  readPendingReferenceOperation,
} from "@/core/evaluation/reference-pending";
import { referenceStatusOptions } from "@/core/evaluation/reference-status";
import { inputSnapshotHash } from "@/core/evaluation/references-api";
import {
  clearPendingInputSnapshotOperation,
  persistPendingInputSnapshotOperation,
  readPendingInputSnapshotOperation,
} from "@/core/evaluation/snapshot-pending";

const request = {
  id: "req1",
  project_id: "p1",
  component_id: "c1",
  version_label: "Request v1",
  scope: "request_definition_only" as const,
  protected_hash: "a".repeat(64),
  request_template: {
    schema: "request-template.v1" as const,
    method: "POST",
    origin: "https://example.test:443",
    headers: [],
    fingerprint: "b".repeat(64),
  },
  created_by: "fixture",
  created_at: "2026-12-13T00:00:00Z",
};
const dataset = {
  id: "d1",
  project_id: "p1",
  name: "draft",
  purpose: "acceptance" as const,
  status: "draft" as const,
  revision: 2,
  sample_count: 2,
  content_hash: "c".repeat(64),
  source: {
    label: "fixture",
    reference: "fixture:qa",
    authorization_basis: "synthetic",
    attested: true as const,
  },
};
const snapshot: PlanSnapshotBinding = {
  input_revision_id: "in1",
  input_hash: "d".repeat(64),
  reference_set_id: "refs1",
  reference_set_revision: 1,
  reference_set_hash: "e".repeat(64),
  reference_required: true,
};

it("accepts a draft dataset only with a complete pinned input/reference selection", () => {
  const payload = buildPlanPayload(
    {
      ...initialPlanForm(),
      versionLabel: "v2",
      inputPointer: "/q",
      outputPointer: "/a",
    },
    "p1",
    "c1",
    request,
    dataset,
    true,
    snapshot,
  );
  expect(payload.input_revision_id).toBe("in1");
  expect(payload.reference_set_hash).toBe("e".repeat(64));
  expect(payload.reference_required).toBe(true);
  expect(() =>
    buildPlanPayload(
      {
        ...initialPlanForm(),
        versionLabel: "v2",
        inputPointer: "/q",
        outputPointer: "/a",
      },
      "p1",
      "c1",
      request,
      dataset,
      true,
      { ...snapshot, reference_set_hash: "bad" } as PlanSnapshotBinding,
    ),
  ).toThrow("Invalid plan settings");
});

it("keeps v1 reference filters distinct from v2 lifecycle labels", () => {
  expect(referenceStatusOptions("qa-json-plan.v2")).toEqual([
    "provided",
    "absent",
  ]);
  expect(referenceStatusOptions("qa-json-plan.v3")).toEqual([
    "not_provided",
    "candidate",
    "approved",
    "rejected",
    "revoked",
  ]);
});

it("uses the v2 canonical ASCII-escaped input snapshot digest", async () => {
  await expect(
    inputSnapshotHash([
      {
        sample_id: "q1",
        input: "中🙂",
        source_ref: "record:1",
        slice_tag: "default",
      },
    ]),
  ).resolves.toBe(
    "56ff69f07fb70130641a4e3998e42a15e3a1edc1d1aa76cdd7d41606a4dfb45f",
  );
});

it("journals only an exact operation ID and refuses overwrite/replay", () => {
  const values = new Map<string, string>();
  const storage = {
    getItem: (id: string) => values.get(id) ?? null,
    setItem: (id: string, value: string) => values.set(id, value),
    removeItem: (id: string) => values.delete(id),
  };
  const first = "00000000-0000-4000-8000-000000000001";
  const second = "00000000-0000-4000-8000-000000000002";
  persistPendingInputSnapshotOperation("account/1", first, storage);
  expect(readPendingInputSnapshotOperation("account/1", storage)).toBe(first);
  expect(() =>
    persistPendingInputSnapshotOperation("account/1", second, storage),
  ).toThrow();
  clearPendingInputSnapshotOperation("account/1", second, storage);
  expect(readPendingInputSnapshotOperation("account/1", storage)).toBe(first);
  clearPendingInputSnapshotOperation("account/1", first, storage);
  expect(readPendingInputSnapshotOperation("account/1", storage)).toBe(null);
});

it("journals reference writes by exact ID and kind without permitting replacement", () => {
  const values = new Map<string, string>();
  const storage = {
    getItem: (id: string) => values.get(id) ?? null,
    setItem: (id: string, value: string) => values.set(id, value),
    removeItem: (id: string) => values.delete(id),
  };
  const first = {
    operation_id: "00000000-0000-4000-8000-000000000003",
    operation_kind: "candidate_create",
  };
  persistPendingReferenceOperation("account/1", first, storage);
  expect(readPendingReferenceOperation("account/1", storage)).toEqual(first);
  expect(() =>
    persistPendingReferenceOperation(
      "account/1",
      { ...first, operation_id: "00000000-0000-4000-8000-000000000004" },
      storage,
    ),
  ).toThrow();
  clearPendingReferenceOperation(
    "account/1",
    { ...first, operation_kind: "decision" },
    storage,
  );
  expect(readPendingReferenceOperation("account/1", storage)).toEqual(first);
  clearPendingReferenceOperation("account/1", first, storage);
  expect(readPendingReferenceOperation("account/1", storage)).toBe(null);
});

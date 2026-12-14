import { expect, test } from "@playwright/test";

import { mockLangGraphAPI } from "./utils/mock-api";

test("material batches show the frozen component denominator and safe file status", async ({
  page,
}) => {
  let previewRequests = 0;
  let receiptRequests = 0;
  let forceUnknownPreview = false;
  mockLangGraphAPI(page, { threads: [] });
  await page.route("**/api/evaluation/projects", (route) =>
    route.fulfill({ json: { projects: [] } }),
  );
  await page.route(
    "**/api/evaluation/material-batches/*/components/*/review-decisions",
    (route) => route.fulfill({ json: { decisions: [] } }),
  );
  await page.route("**/api/evaluation/material-batches*", (route) =>
    route.fulfill({
      json: {
        batches: [
          {
            id: "batch-1",
            name: "Synthetic intake",
            status: "open",
            component_count: 2,
            created_at: "2026-11-22T10:00:00Z",
            updated_at: "2026-11-22T10:00:00Z",
            archived_at: null,
          },
        ],
      },
    }),
  );
  await page.route("**/api/evaluation/material-batches/batch-1", (route) =>
    route.fulfill({
      json: {
        id: "batch-1",
        name: "Synthetic intake",
        status: "open",
        component_count: 2,
        created_at: "2026-11-22T10:00:00Z",
        updated_at: "2026-11-22T10:00:00Z",
        archived_at: null,
        components: [
          {
            component_id: "search",
            name: "Search assistant",
            kind: "agent",
            purpose: "Synthetic retrieval checks",
            status: "pending",
            reason: null,
            artifact_ids: ["material-1"],
          },
          {
            component_id: "vision",
            name: "Vision model",
            kind: "cv",
            purpose: "Synthetic image checks",
            status: "pending",
            reason: null,
            artifact_ids: [],
          },
        ],
        artifacts: [
          {
            id: "material-1",
            file_name: "fixture.txt",
            authorization_basis: "user_provided",
            purpose: "Synthetic fixture",
            sensitivity: "internal",
            retention_until: "2026-12-01T00:00:00Z",
            status: "uploaded",
            sha256: "a".repeat(64),
            size_bytes: 12,
            created_at: "2026-11-22T10:00:00Z",
            uploaded_at: "2026-11-22T10:01:00Z",
            parse_status: "pending",
            parser_version: null,
            parse_result_hash: null,
            parse_block_count: null,
            parse_reason: null,
            parsed_at: null,
          },
        ],
      },
    }),
  );
  await page.route(
    "**/api/evaluation/material-batches/batch-1/attachments/material-1/preview",
    async (route) => {
      previewRequests++;
      const payload = route.request().postDataJSON();
      expect(payload.open_content).toBe(true);
      expect(payload.operation_id).toMatch(
        /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i,
      );
      if (forceUnknownPreview) {
        await route.fulfill({ status: 503, json: { detail: "Unavailable" } });
        return;
      }
      await route.fulfill({
        headers: { "Cache-Control": "private, no-store" },
        json: {
          operation_id: payload.operation_id,
          parse_status: "parsed",
          parser_version: "material-parser.v1",
          blocks: [
            { text: "SYNTHETIC_PREVIEW_BODY", source_location: "line 1" },
          ],
          reason: null,
          result_hash: "b".repeat(64),
        },
      });
    },
  );
  await page.route(
    "**/api/evaluation/material-batches/previews/*",
    async (route) => {
      receiptRequests++;
      const operationId = new URL(route.request().url()).pathname
        .split("/")
        .at(-1);
      await route.fulfill({
        headers: { "Cache-Control": "private, no-store" },
        json: {
          operation_id: operationId,
          parse_status: "parsed",
          parser_version: "material-parser.v1",
          result_hash: "c".repeat(64),
          block_count: 1,
          reason: null,
          created_at: "2026-11-22T10:05:00Z",
        },
      });
    },
  );

  await page.goto("/workspace/material-batches");

  await page
    .getByRole("button", { name: "Open batch Synthetic intake" })
    .click();
  await expect(page.getByText("Frozen denominator")).toBeVisible();
  await expect(page.getByText("Frozen denominator: 2 / 2")).toBeVisible();
  await expect(
    page.getByRole("cell", { name: "Search assistant" }),
  ).toBeVisible();
  await expect(page.getByRole("cell", { name: "Vision model" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "fixture.txt" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "pending" })).toHaveCount(3);
  await page.getByRole("button", { name: "Preview parsed content" }).click();
  await expect(page.getByText(/preview.*content/i)).toBeVisible();
  await expect.poll(() => previewRequests).toBe(0);
  await page.getByRole("button", { name: "Open content once" }).click();
  await expect(page.getByText("SYNTHETIC_PREVIEW_BODY")).toBeVisible();
  expect(previewRequests).toBe(1);
  await expect(page.getByText("uploaded", { exact: true })).toBeVisible();
  await expect(page.getByText("a".repeat(64))).toHaveCount(0);
  await page.getByRole("button", { name: "Close and clear content" }).click();
  await expect(page.getByText("SYNTHETIC_PREVIEW_BODY")).toHaveCount(0);
  forceUnknownPreview = true;
  await page.getByRole("button", { name: "Preview parsed content" }).click();
  await page.getByRole("button", { name: "Open content once" }).click();
  await expect(
    page.getByText(/Receipt recorded: parsed, 1 blocks/),
  ).toBeVisible();
  expect(previewRequests).toBe(2);
  expect(receiptRequests).toBe(1);
  await expect(page.getByText("SYNTHETIC_PREVIEW_BODY")).toHaveCount(0);
});

test("material batches expose candidate metadata, explicit persistence, one-shot content and unknown-write reconciliation", async ({
  page,
}) => {
  let candidateCreates = 0;
  let candidateLists = 0;
  let contentOpens = 0;
  let receiptGets = 0;
  let candidateOperationId = "";
  let rejectNextCandidateStatus: number | null = null;
  let makeNextReceiptNotFound = false;
  mockLangGraphAPI(page, { threads: [] });
  await page.route("**/api/evaluation/projects", (route) =>
    route.fulfill({ json: { projects: [] } }),
  );
  await page.route(
    "**/api/evaluation/material-batches/*/components/*/review-decisions",
    (route) => route.fulfill({ json: { decisions: [] } }),
  );
  await page.route("**/api/evaluation/material-batches?*", (route) =>
    route.fulfill({
      json: {
        batches: [
          {
            id: "batch-1",
            name: "Synthetic intake",
            status: "open",
            component_count: 1,
            created_at: "2026-11-22T10:00:00Z",
            updated_at: "2026-11-22T10:00:00Z",
            archived_at: null,
          },
          {
            id: "batch-2",
            name: "Other synthetic batch",
            status: "open",
            component_count: 0,
            created_at: "2026-11-22T10:00:00Z",
            updated_at: "2026-11-22T10:00:00Z",
            archived_at: null,
          },
        ],
      },
    }),
  );
  await page.route("**/api/evaluation/material-batches/batch-1", (route) =>
    route.fulfill({
      json: {
        id: "batch-1",
        name: "Synthetic intake",
        status: "open",
        component_count: 1,
        created_at: "2026-11-22T10:00:00Z",
        updated_at: "2026-11-22T10:00:00Z",
        archived_at: null,
        components: [
          {
            component_id: "search",
            name: "Search assistant",
            kind: "agent",
            purpose: "Synthetic fixture",
            status: "parsed",
            reason: null,
            artifact_ids: ["source-1"],
          },
        ],
        artifacts: [],
      },
    }),
  );
  await page.route("**/api/evaluation/material-batches/batch-2", (route) =>
    route.fulfill({
      json: {
        id: "batch-2",
        name: "Other synthetic batch",
        status: "open",
        component_count: 0,
        created_at: "2026-11-22T10:00:00Z",
        updated_at: "2026-11-22T10:00:00Z",
        archived_at: null,
        components: [],
        artifacts: [],
      },
    }),
  );
  await page.route(
    "**/api/evaluation/material-batches/batch-1/components/search/candidates",
    async (route) => {
      if (route.request().method() === "GET") {
        candidateLists++;
        await route.fulfill({
          headers: { "Cache-Control": "private, no-store" },
          json: {
            input: [
              {
                revision_id: "candidate-1",
                batch_id: "batch-1",
                component_id: "search",
                candidate_kind: "input",
                revision: 1,
                operation_id: "create-op-1",
                content_sha256: "a".repeat(64),
                source_manifest_version: 1,
                source_manifest_sha256: "b".repeat(64),
                authorization_basis: "user_provided",
                purpose: "synthetic fixture",
                sensitivity: "internal",
                retention_until: "2027-01-01T00:00:00Z",
                created_at: "2026-11-22T10:00:00Z",
                linked_input_revision_id: null,
                linked_input_hash: null,
                quality: {
                  status: "pass",
                  rules_version: "dat03-candidate-quality-v1",
                  report_sha256: "c".repeat(64),
                  issues: [],
                },
              },
            ],
            reference: [],
          },
        });
        return;
      }
      candidateCreates++;
      const body = route.request().postDataJSON();
      candidateOperationId = body.operation_id;
      expect(body.persist_content).toBe(true);
      expect(body.operation_id).toMatch(/^[0-9a-f-]{36}$/i);
      if (rejectNextCandidateStatus !== null) {
        const status = rejectNextCandidateStatus;
        rejectNextCandidateStatus = null;
        await route.fulfill({
          status,
          json: { detail: "candidate rejected" },
        });
        return;
      }
      await route.fulfill({ status: 503, json: { detail: "unknown" } });
    },
  );
  await page.route(
    "**/api/evaluation/material-candidates/candidate-1/content",
    async (route) => {
      contentOpens++;
      const body = route.request().postDataJSON();
      expect(body.open_content).toBe(true);
      expect(body.operation_id).toMatch(/^[0-9a-f-]{36}$/i);
      await route.fulfill({
        headers: { "Cache-Control": "private, no-store" },
        json: {
          operation_id: body.operation_id,
          schema: "material-candidate.v1",
          candidate_kind: "input",
          rows: [
            {
              sample_id: "sample-1",
              input: "SYNTHETIC_CANDIDATE_PLAINTEXT",
              source_ref: "page 1",
            },
          ],
          source_locator_manifest: {
            version: 1,
            bindings: [
              {
                artifact_id: "source-1",
                artifact_sha256: "d".repeat(64),
                parser_version: "material-parser.v1",
                source_locations: [{ page: 1 }],
              },
            ],
          },
        },
      });
    },
  );
  await page.route(
    "**/api/evaluation/material-candidates/operations/*",
    async (route) => {
      receiptGets++;
      const operationId = new URL(route.request().url()).pathname
        .split("/")
        .at(-1);
      expect(route.request().method()).toBe("GET");
      expect(operationId).toBe(candidateOperationId);
      if (receiptGets === 1) {
        await route.fulfill({
          status: 503,
          json: { detail: "receipt temporarily unavailable" },
        });
        return;
      }
      if (makeNextReceiptNotFound) {
        makeNextReceiptNotFound = false;
        await route.fulfill({ status: 404, json: { detail: "not found" } });
        return;
      }
      await route.fulfill({
        headers: { "Cache-Control": "private, no-store" },
        json: {
          operation_id: operationId,
          operation_kind: "candidate_create",
          candidate_revision_id: "candidate-2",
          content_sha256: "e".repeat(64),
          created_at: "2026-11-22T10:00:00Z",
        },
      });
    },
  );

  await page.addInitScript(() => {
    const originalSetItem = Object.getOwnPropertyDescriptor(
      Storage.prototype,
      "setItem",
    )?.value as Storage["setItem"];
    Storage.prototype.setItem = function (this: Storage, key, value) {
      if (
        key.startsWith("devpilot.material-candidate.pending.v1:") &&
        sessionStorage.getItem("fail-candidate-pending-storage") === "1"
      )
        throw new DOMException("storage unavailable", "QuotaExceededError");
      Reflect.apply(originalSetItem, this, [key, value]);
    };
  });
  await page.goto("/workspace/material-batches");
  await page
    .getByRole("button", { name: "Open batch Synthetic intake" })
    .click();
  await page.getByRole("button", { name: "Load candidates" }).first().click();
  await expect(
    page.getByText("Rule check passed / pending review"),
  ).toBeVisible();
  await expect(
    page.getByText(
      "No reference candidate (optional); this does not mean evaluation PASS.",
    ),
  ).toBeVisible();
  await expect(page.getByText("SYNTHETIC_CANDIDATE_PLAINTEXT")).toHaveCount(0);
  await page.getByRole("button", { name: "Open content once" }).click();
  await expect(page.getByText("SYNTHETIC_CANDIDATE_PLAINTEXT")).toBeVisible();
  expect(contentOpens).toBe(1);
  await page.getByRole("button", { name: "Close and clear content" }).click();
  await expect(page.getByText("SYNTHETIC_CANDIDATE_PLAINTEXT")).toHaveCount(0);

  await page.getByRole("button", { name: "Create input candidate" }).click();
  await page
    .getByLabel("Rows JSON")
    .fill(
      '[{"sample_id":"secret","input":"SWITCH_CLEAR_SENTINEL","source_ref":"page 1"}]',
    );
  await page
    .getByRole("button", { name: "Open batch Other synthetic batch" })
    .click();
  await expect(
    page.getByRole("region", { name: "Candidate editor" }),
  ).toHaveCount(0);
  await expect(page.getByText("SWITCH_CLEAR_SENTINEL")).toHaveCount(0);
  await page
    .getByRole("button", { name: "Open batch Synthetic intake" })
    .click();
  await page.getByRole("button", { name: "Load candidates" }).first().click();
  await expect(
    page.getByText("Rule check passed / pending review"),
  ).toBeVisible();
  await page.getByRole("button", { name: "Create input candidate" }).click();
  await page
    .getByLabel("Rows JSON")
    .fill(
      '[{"sample_id":"sample-2","input":"synthetic","source_ref":"page 1"}]',
    );
  await page
    .getByLabel("Source bindings JSON (at least one parsed source)")
    .fill(
      '[{"artifact_id":"source-1","artifact_sha256":"dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd","parser_version":"material-parser.v1","source_locations":[{"page":1}]}]',
    );
  await page
    .getByRole("textbox", { name: "Purpose" })
    .fill("synthetic candidate test");
  await page
    .getByLabel("Retain until (ISO date/time)")
    .fill("2027-01-01T00:00:00Z");
  expect(candidateCreates).toBe(0);
  await page
    .getByLabel(
      "I explicitly confirm persisting this candidate content as a new revision.",
    )
    .check();
  await page
    .getByRole("button", { name: "Confirm and save candidate" })
    .click();
  const pendingReceipt = page.getByRole("alert", {
    name: "Candidate operation receipts need reconciliation",
  });
  await expect(pendingReceipt).toBeVisible();
  await expect(pendingReceipt.getByText(candidateOperationId)).toBeVisible();
  expect(candidateCreates).toBe(1);
  expect(receiptGets).toBe(1);
  const storedOperations = await page.evaluate(() =>
    Object.entries(localStorage)
      .filter(([key]) =>
        key.startsWith("devpilot.material-candidate.pending.v1:"),
      )
      .flatMap(([, value]) => JSON.parse(value)),
  );
  expect(storedOperations).toEqual([
    {
      operationId: candidateOperationId,
      operationKind: "candidate_create",
    },
  ]);
  expect(JSON.stringify(storedOperations)).not.toContain(
    "SWITCH_CLEAR_SENTINEL",
  );

  await page.reload();
  const restoredReceipt = page.getByRole("alert", {
    name: "Candidate operation receipts need reconciliation",
  });
  await expect(restoredReceipt).toBeVisible();
  await expect(restoredReceipt.getByText(candidateOperationId)).toBeVisible();
  await restoredReceipt
    .getByRole("button", { name: "Check original operation receipt" })
    .click();
  await expect(restoredReceipt).toHaveCount(0);
  expect(candidateCreates).toBe(1);
  expect(receiptGets).toBe(2);
  expect(candidateLists).toBe(2);
  const remainingOperations = await page.evaluate(() =>
    Object.entries(localStorage).filter(([key]) =>
      key.startsWith("devpilot.material-candidate.pending.v1:"),
    ),
  );
  expect(remainingOperations).toEqual([]);
  await expect(page.getByText("synthetic", { exact: true })).toHaveCount(0);

  await page
    .getByRole("button", { name: "Open batch Synthetic intake" })
    .click();
  await page.getByRole("button", { name: "Load candidates" }).click();
  await page.evaluate(() =>
    sessionStorage.setItem("fail-candidate-pending-storage", "1"),
  );
  const opensBeforeStorageFailure = contentOpens;
  await page.getByRole("button", { name: "Open content once" }).click();
  await expect(
    page.getByText(/Could not durably save the original operation ID/),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Open content once" }),
  ).toBeDisabled();
  expect(contentOpens).toBe(opensBeforeStorageFailure);
  expect(receiptGets).toBe(2);

  await page.evaluate(() =>
    sessionStorage.removeItem("fail-candidate-pending-storage"),
  );
  await page.reload();
  await page
    .getByRole("button", { name: "Open batch Synthetic intake" })
    .click();
  await page.getByRole("button", { name: "Load candidates" }).click();
  await page.getByRole("button", { name: "Create input candidate" }).click();
  const rejectedRows =
    '[{"sample_id":"rejected","input":"KEEP_FOR_CORRECTION","source_ref":"page 1"}]';
  await page.getByLabel("Rows JSON").fill(rejectedRows);
  await page
    .getByLabel("Source bindings JSON (at least one parsed source)")
    .fill(
      '[{"artifact_id":"source-1","artifact_sha256":"dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd","parser_version":"material-parser.v1","source_locations":[{"page":1}]}]',
    );
  await page
    .getByRole("textbox", { name: "Purpose" })
    .fill("rejected candidate fixture");
  await page
    .getByLabel("Retain until (ISO date/time)")
    .fill("2027-01-01T00:00:00Z");
  await page
    .getByLabel(
      "I explicitly confirm persisting this candidate content as a new revision.",
    )
    .check();
  rejectNextCandidateStatus = 422;
  await page
    .getByRole("button", { name: "Confirm and save candidate" })
    .click();
  await expect(page.getByText(/rejected \(HTTP 422\)/)).toBeVisible();
  await expect(page.getByLabel("Rows JSON")).toHaveValue(rejectedRows);
  expect(candidateCreates).toBe(2);
  expect(receiptGets).toBe(2);
  const rejectedJournal = await page.evaluate(() =>
    Object.entries(localStorage).filter(([key]) =>
      key.startsWith("devpilot.material-candidate.pending.v1:"),
    ),
  );
  expect(rejectedJournal).toEqual([]);

  rejectNextCandidateStatus = 409;
  makeNextReceiptNotFound = true;
  await page
    .getByRole("button", { name: "Confirm and save candidate" })
    .click();
  await expect(page.getByText(/rejected \(HTTP 409\)/)).toBeVisible();
  await expect(page.getByLabel("Rows JSON")).toHaveValue(rejectedRows);
  expect(candidateCreates).toBe(3);
  expect(receiptGets).toBe(3);

  rejectNextCandidateStatus = 409;
  await page
    .getByRole("button", { name: "Confirm and save candidate" })
    .click();
  await expect(
    page.getByText(/Receipt found for the original operation ID/),
  ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Candidate editor" }),
  ).toHaveCount(0);
  expect(candidateCreates).toBe(4);
  expect(receiptGets).toBe(4);
});

test("material batches reconcile a delayed unknown candidate create after switching batches", async ({
  page,
}) => {
  let candidatePosts = 0;
  const receiptOperationIds: string[] = [];
  let operationId = "";
  let signalPostEntered!: () => void;
  const postEntered = new Promise<void>((resolve) => {
    signalPostEntered = resolve;
  });
  let releasePost!: () => void;
  const postRelease = new Promise<void>((resolve) => {
    releasePost = resolve;
  });
  mockLangGraphAPI(page, { threads: [] });
  await page.route("**/api/evaluation/projects", (route) =>
    route.fulfill({ json: { projects: [] } }),
  );
  await page.route(
    "**/api/evaluation/material-batches/*/components/*/review-decisions",
    (route) => route.fulfill({ json: { decisions: [] } }),
  );
  await page.route("**/api/evaluation/material-batches?*", (route) =>
    route.fulfill({
      json: {
        batches: [
          {
            id: "race-batch-1",
            name: "Race source batch",
            status: "open",
            component_count: 1,
            created_at: "2026-11-22T10:00:00Z",
            updated_at: "2026-11-22T10:00:00Z",
            archived_at: null,
          },
          {
            id: "race-batch-2",
            name: "Race destination batch",
            status: "open",
            component_count: 0,
            created_at: "2026-11-22T10:00:00Z",
            updated_at: "2026-11-22T10:00:00Z",
            archived_at: null,
          },
        ],
      },
    }),
  );
  await page.route("**/api/evaluation/material-batches/race-batch-1", (route) =>
    route.fulfill({
      json: {
        id: "race-batch-1",
        name: "Race source batch",
        status: "open",
        component_count: 1,
        created_at: "2026-11-22T10:00:00Z",
        updated_at: "2026-11-22T10:00:00Z",
        archived_at: null,
        components: [
          {
            component_id: "race-component",
            name: "Race component",
            kind: "agent",
            purpose: "synthetic race",
            status: "parsed",
            reason: null,
            artifact_ids: [],
          },
        ],
        artifacts: [],
      },
    }),
  );
  await page.route("**/api/evaluation/material-batches/race-batch-2", (route) =>
    route.fulfill({
      json: {
        id: "race-batch-2",
        name: "Race destination batch",
        status: "open",
        component_count: 0,
        created_at: "2026-11-22T10:00:00Z",
        updated_at: "2026-11-22T10:00:00Z",
        archived_at: null,
        components: [],
        artifacts: [],
      },
    }),
  );
  await page.route(
    "**/api/evaluation/material-batches/race-batch-1/components/race-component/candidates",
    async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({ json: { input: [], reference: [] } });
        return;
      }
      candidatePosts++;
      const body = route.request().postDataJSON();
      operationId = body.operation_id;
      expect(body.persist_content).toBe(true);
      signalPostEntered();
      await postRelease;
      await route.fulfill({ status: 503, json: { detail: "unknown outcome" } });
    },
  );
  await page.route(
    "**/api/evaluation/material-candidates/operations/*",
    async (route) => {
      const exactId = new URL(route.request().url()).pathname.split("/").at(-1);
      receiptOperationIds.push(exactId ?? "");
      expect(route.request().method()).toBe("GET");
      if (receiptOperationIds.length === 1) {
        await route.fulfill({
          status: 503,
          json: { detail: "receipt unavailable" },
        });
        return;
      }
      await route.fulfill({
        headers: { "Cache-Control": "private, no-store" },
        json: {
          operation_id: exactId,
          operation_kind: "candidate_create",
          candidate_revision_id: "race-candidate-revision",
          content_sha256: "f".repeat(64),
          created_at: "2026-11-22T10:00:00Z",
        },
      });
    },
  );

  await page.goto("/workspace/material-batches");
  await page
    .getByRole("button", { name: "Open batch Race source batch" })
    .click();
  await page.getByRole("button", { name: "Load candidates" }).click();
  await page.getByRole("button", { name: "Create input candidate" }).click();
  await page
    .getByLabel("Rows JSON")
    .fill(
      '[{"sample_id":"race","input":"STALE_CANDIDATE_PLAINTEXT","source_ref":"synthetic"}]',
    );
  await page
    .getByLabel("Source bindings JSON (at least one parsed source)")
    .fill(
      '[{"artifact_id":"race-source","artifact_sha256":"ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff","parser_version":"material-parser.v1","source_locations":[{"page":1}]}]',
    );
  await page.getByRole("textbox", { name: "Purpose" }).fill("race fixture");
  await page
    .getByLabel("Retain until (ISO date/time)")
    .fill("2027-01-01T00:00:00Z");
  await page
    .getByLabel(
      "I explicitly confirm persisting this candidate content as a new revision.",
    )
    .check();
  await page
    .getByRole("button", { name: "Confirm and save candidate" })
    .click();
  await postEntered;
  expect(candidatePosts).toBe(1);
  expect(operationId).toMatch(/^[0-9a-f-]{36}$/i);

  await page
    .getByRole("button", { name: "Open batch Race destination batch" })
    .click();
  await expect(page.getByText("STALE_CANDIDATE_PLAINTEXT")).toHaveCount(0);
  await expect(
    page.getByText(/Receipt found for the original operation ID/),
  ).toHaveCount(0);
  releasePost();
  await expect.poll(() => receiptOperationIds.length).toBe(1);
  expect(candidatePosts).toBe(1);
  expect(receiptOperationIds).toEqual([operationId]);
  const unresolvedReceiptNotice = page.getByRole("alert", {
    name: "Candidate operation receipts need reconciliation",
  });
  await expect(unresolvedReceiptNotice).toBeVisible();
  await expect(page.getByText("STALE_CANDIDATE_PLAINTEXT")).toHaveCount(0);
  await expect(unresolvedReceiptNotice.getByText(operationId)).toBeVisible();
  await page
    .getByRole("button", { name: "Check original operation receipt" })
    .click();
  await expect.poll(() => receiptOperationIds.length).toBe(2);
  expect(candidatePosts).toBe(1);
  expect(receiptOperationIds).toEqual([operationId, operationId]);
  await expect(unresolvedReceiptNotice).toHaveCount(0);
  await expect(page.getByText("STALE_CANDIDATE_PLAINTEXT")).toHaveCount(0);
  await expect(
    page.getByText(/Receipt found for the original operation ID/),
  ).toHaveCount(0);
});

test("material batches complete explicit review, exclusion, and GET-only archive reconciliation", async ({
  page,
}) => {
  let archivePosts = 0;
  let archiveOperationId = "";
  const decisions: Record<string, unknown[]> = {
    "component-a": [],
    "component-b": [],
  };
  const inputCandidate = {
    revision_id: "candidate-a",
    batch_id: "batch-archive",
    component_id: "component-a",
    candidate_kind: "input",
    revision: 1,
    operation_id: "00000000-0000-4000-8000-000000000021",
    content_sha256: "a".repeat(64),
    size_bytes: 100,
    source_manifest_version: 1,
    source_manifest_sha256: "b".repeat(64),
    authorization_basis: "user_provided",
    purpose: "synthetic input",
    sensitivity: "internal",
    retention_until: "2027-01-01T00:00:00Z",
    created_at: "2026-12-01T00:00:00Z",
    linked_input_revision_id: null,
    linked_input_hash: null,
    quality: {
      status: "pass",
      rules_version: "dat03-candidate-quality-v1",
      report_sha256: "c".repeat(64),
      issues: [],
    },
  };

  mockLangGraphAPI(page, { threads: [] });
  await page.route("**/api/evaluation/material-batches?*", (route) =>
    route.fulfill({
      json: {
        batches: [
          {
            id: "batch-archive",
            name: "Review archive batch",
            status: "open",
            component_count: 2,
            created_at: "2026-12-01T00:00:00Z",
            updated_at: "2026-12-01T00:00:00Z",
            archived_at: null,
          },
        ],
      },
    }),
  );
  await page.route(
    "**/api/evaluation/material-batches/batch-archive",
    (route) =>
      route.fulfill({
        json: {
          id: "batch-archive",
          name: "Review archive batch",
          status: "open",
          component_count: 2,
          created_at: "2026-12-01T00:00:00Z",
          updated_at: "2026-12-01T00:00:00Z",
          archived_at: null,
          components: [
            {
              component_id: "component-a",
              name: "Input component",
              kind: "llm",
              purpose: "synthetic input",
              status: "parsed",
              reason: null,
              artifact_ids: [],
            },
            {
              component_id: "component-b",
              name: "Excluded component",
              kind: "llm",
              purpose: "excluded material",
              status: "parsed",
              reason: null,
              artifact_ids: [],
            },
          ],
          artifacts: [],
        },
      }),
  );
  await page.route("**/api/evaluation/projects", (route) =>
    route.fulfill({
      json: { projects: [{ id: "project-1", name: "Review project" }] },
    }),
  );
  await page.route("**/api/evaluation/projects/project-1/components", (route) =>
    route.fulfill({
      json: {
        components: [
          {
            id: "project-component-1",
            name_at_link: "LLM target",
            kind: "llm",
          },
        ],
      },
    }),
  );
  await page.route(
    "**/api/evaluation/material-batches/batch-archive/components/*/candidates",
    (route) => {
      const componentId =
        new URL(route.request().url()).pathname.split("/").at(-2) ?? "";
      return route.fulfill({
        json:
          componentId === "component-a"
            ? { input: [inputCandidate], reference: [] }
            : { input: [], reference: [] },
      });
    },
  );
  await page.route(
    "**/api/evaluation/material-batches/batch-archive/components/*/review-decisions",
    async (route) => {
      const componentId = new URL(route.request().url()).pathname
        .split("/")
        .at(-2)!;
      if (route.request().method() === "GET") {
        await route.fulfill({
          json: { decisions: decisions[componentId] ?? [] },
        });
        return;
      }
      const body = route.request().postDataJSON();
      const decision = {
        id: `decision-${componentId}`,
        operation_id: body.operation_id,
        batch_id: "batch-archive",
        component_id: componentId,
        revision: 1,
        decision: body.decision,
        candidate_revision_id: body.candidate_revision_id,
        candidate_revision: body.candidate_revision,
        candidate_hash: body.candidate_hash,
        quality_report_hash: body.quality_report_hash,
        project_id: body.project_id,
        project_component_id: body.project_component_id,
        reason: body.reason,
        created_at: "2026-12-01T00:01:00Z",
      };
      decisions[componentId] = [decision];
      await route.fulfill({ json: decision });
    },
  );
  await page.route(
    "**/api/evaluation/material-batches/batch-archive/archive",
    async (route) => {
      archivePosts++;
      const body = route.request().postDataJSON();
      archiveOperationId = body.operation_id;
      await route.fulfill({ status: 503, json: { detail: "unknown outcome" } });
    },
  );
  await page.route(
    "**/api/evaluation/material-batches/build-operations/*",
    (route) =>
      route.fulfill({
        json: {
          operation_id: archiveOperationId,
          operation_kind: "batch_archive",
          batch_id: "batch-archive",
          resource_id: "archive-1",
          outcome: "committed",
          created_at: "2026-12-01T00:02:00Z",
        },
      }),
  );
  await page.route(
    "**/api/evaluation/material-batches/archive-operations/*",
    (route) =>
      route.fulfill({
        json: {
          id: "archive-1",
          operation_id: archiveOperationId,
          batch_id: "batch-archive",
          project_id: "project-1",
          manifest_component_count: 2,
          included_component_count: 1,
          excluded_component_count: 1,
          unarchived_reference_candidate_count: 0,
          archive_sha256: "d".repeat(64),
          components: [
            {
              component_id: "component-a",
              outcome: "included",
              project_id: "project-1",
              project_component_id: "project-component-1",
              dataset_id: "dataset-a",
              review_decision_id: "decision-component-a",
              candidate_revision_id: "candidate-a",
              candidate_hash: "a".repeat(64),
              input_revision_id: null,
              input_hash: null,
              dataset_hash: "e".repeat(64),
              reason: "Approved for synthetic evaluation",
            },
            {
              component_id: "component-b",
              outcome: "excluded",
              project_id: "project-1",
              project_component_id: null,
              dataset_id: null,
              review_decision_id: "decision-component-b",
              candidate_revision_id: null,
              candidate_hash: null,
              input_revision_id: null,
              input_hash: null,
              dataset_hash: null,
              reason: "Excluded by reviewer",
            },
          ],
          created_at: "2026-12-01T00:02:00Z",
        },
      }),
  );

  page.on("dialog", (dialog) => dialog.accept());
  await page.goto("/workspace/material-batches");
  await page
    .getByRole("button", { name: "Open batch Review archive batch" })
    .click();
  await page.getByRole("button", { name: "Load candidates" }).first().click();
  await expect(
    page.getByText("Rule check passed / pending review"),
  ).toBeVisible();
  await expect(page.getByText("Reference answer")).toHaveCount(0);

  await page
    .getByLabel("Target project (explicit selection)")
    .selectOption("project-1");
  await expect(
    page.getByLabel("Project component mapping for approval"),
  ).toHaveValue("project-component-1");
  await page
    .getByLabel("Review or exclusion reason")
    .fill("Approved for synthetic evaluation");
  await page
    .getByRole("button", { name: "Explicitly approve latest input candidate" })
    .click();
  await expect(page.getByText("approved · r1")).toBeVisible();

  await page
    .getByRole("button", { name: "Open component review" })
    .nth(1)
    .click();
  await page
    .getByLabel("Review or exclusion reason")
    .fill("Excluded by reviewer");
  await page
    .getByRole("button", { name: "Explicitly exclude this manifest component" })
    .click();
  await expect(page.getByText("excluded · r1")).toBeVisible();

  await page
    .getByRole("button", { name: "Archive as new draft datasets" })
    .click();
  const archivePending = page.getByRole("alert", {
    name: "Candidate operation receipts need reconciliation",
  });
  await expect(archivePending).toBeVisible();
  expect(archivePosts).toBe(1);
  expect(archiveOperationId).toMatch(/^[0-9a-f-]{36}$/i);
  await expect(
    page.getByRole("button", { name: "Check original operation receipt" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Check original operation receipt" })
    .click();
  await expect(
    page.getByText("Manifest: 2 · included: 1 · explicitly excluded: 1"),
  ).toBeVisible();
  await expect(page.getByText(/Datasets remain draft\./)).toBeVisible();
  expect(archivePosts).toBe(1);
  await expect(page.getByText(/STALE_CANDIDATE_PLAINTEXT/)).toHaveCount(0);
});

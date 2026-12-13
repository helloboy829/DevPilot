"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/core/auth/AuthProvider";
import type { ProjectComponent } from "@/core/datasets/registry-types";
import type { DatasetVersion } from "@/core/datasets/types";
import { evaluationApi } from "@/core/evaluation/api";
import {
  buildPlanPayload,
  initialPlanForm,
  type PlanForm,
} from "@/core/evaluation/plan-form";
import type { FrozenPlan, PlanCreate } from "@/core/evaluation/plan-types";
import {
  clearPendingReferenceOperation,
  persistPendingReferenceOperation,
  readPendingReferenceOperation,
  type PendingReferenceOperation,
} from "@/core/evaluation/reference-pending";
import {
  createReferenceCandidate,
  createReferenceSet,
  decideReference,
  freezeInputSnapshot,
  getReferenceOperation,
  inputSnapshotHash,
  listInputSnapshotSampleIds,
  listInputSnapshots,
  listReferenceMetadata,
  listReferenceSets,
  replaceReferenceCandidate,
  revealReferenceBody,
  type InputSnapshot,
  type ReferenceMetadata,
  type ReferenceSet,
} from "@/core/evaluation/references-api";
import type { RequestVersionMetadata } from "@/core/evaluation/request-version-types";
import {
  clearPendingInputSnapshotOperation,
  persistPendingInputSnapshotOperation,
  readPendingInputSnapshotOperation,
} from "@/core/evaluation/snapshot-pending";

const selectStyle =
  "bg-background w-full min-w-0 rounded-md border px-3 py-2 text-sm";

/** Mounted with key=projectId. No gold, complete request, execution, or browser cache. */
export function EvaluationPlanPanel({
  projectId,
  zh,
}: {
  projectId: string;
  zh: boolean;
}) {
  const [components, setComponents] = useState<ProjectComponent[]>([]);
  const [datasets, setDatasets] = useState<DatasetVersion[]>([]);
  const [versions, setVersions] = useState<RequestVersionMetadata[]>([]);
  const [plans, setPlans] = useState<FrozenPlan[]>([]);
  const [componentId, setComponentId] = useState("");
  const [requestId, setRequestId] = useState("");
  const [datasetId, setDatasetId] = useState("");
  const [inputSnapshots, setInputSnapshots] = useState<InputSnapshot[]>([]);
  const [inputRevisionId, setInputRevisionId] = useState("");
  const [referenceSets, setReferenceSets] = useState<ReferenceSet[]>([]);
  const [referenceMetadata, setReferenceMetadata] = useState<
    ReferenceMetadata[]
  >([]);
  const [inputSampleIds, setInputSampleIds] = useState<string[]>([]);
  const [referenceSetId, setReferenceSetId] = useState("");
  const [referenceSampleId, setReferenceSampleId] = useState("");
  const [referenceText, setReferenceText] = useState("");
  const [referenceSourceLabel, setReferenceSourceLabel] =
    useState("Human supplied");
  const [referenceSourceRef, setReferenceSourceRef] = useState("user:provided");
  const [referenceAuthorization, setReferenceAuthorization] = useState(
    "Owned synthetic/reference source",
  );
  const [decisionReason, setDecisionReason] = useState("");
  const [revealedReference, setRevealedReference] = useState<{
    id: string;
    body: string;
  } | null>(null);
  const [pendingReferenceOperation, setPendingReferenceOperation] =
    useState<PendingReferenceOperation | null>(null);
  const [referenceRequired, setReferenceRequired] = useState(false);
  const [pendingSnapshotOperationId, setPendingSnapshotOperationId] = useState<
    string | null
  >(null);
  const [pendingSnapshotDatasetId, setPendingSnapshotDatasetId] = useState<
    string | null
  >(null);
  const { user } = useAuth();
  const [form, setForm] = useState(initialPlanForm);
  const [loaded, setLoaded] = useState(false);
  const [versionsLoaded, setVersionsLoaded] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [writeBlocked, setWriteBlocked] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const epoch = useRef(0);
  const lock = useRef(false);
  const accountId = useRef(user?.id);
  const base = `evaluation/projects/${encodeURIComponent(projectId)}`;
  const request = versions.find((row) => row.id === requestId);
  const selectedDataset = datasets.find((row) => row.id === datasetId);
  const inputRevision = inputSnapshots.find(
    (row) => row.id === inputRevisionId,
  );
  const referenceSet = referenceSets.find((row) => row.id === referenceSetId);
  const referenceSetCurrentlyApproved = Boolean(
    referenceSet?.items.length &&
    referenceSet.items.every((item) => {
      if (item.status !== "approved" || !item.reference_revision_id)
        return false;
      return (
        referenceMetadata.find((row) => row.id === item.reference_revision_id)
          ?.status === "approved"
      );
    }),
  );
  const dataset =
    selectedDataset && inputRevision
      ? {
          ...selectedDataset,
          revision: inputRevision.revision,
          content_hash: inputRevision.source_dataset_hash,
          sample_count: inputRevision.sample_count,
        }
      : selectedDataset?.status === "frozen"
        ? selectedDataset
        : undefined;
  const snapshotBinding = inputRevision
    ? {
        input_revision_id: inputRevision.id,
        input_hash: inputRevision.input_hash,
        ...(referenceSet
          ? {
              reference_set_id: referenceSet.id,
              reference_set_revision: referenceSet.revision,
              reference_set_hash: referenceSet.reference_set_hash,
            }
          : {}),
        reference_required: referenceRequired,
      }
    : undefined;
  let preview: PlanCreate | undefined;
  try {
    preview = buildPlanPayload(
      form,
      projectId,
      componentId,
      request,
      dataset,
      true,
      snapshotBinding,
    );
  } catch {
    /* Incomplete form: never submit. */
  }

  useEffect(() => {
    if (accountId.current === user?.id) return;
    accountId.current = user?.id;
    epoch.current++;
    lock.current = false;
    setBusy(false);
    setWriteBlocked(false);
    setError("");
    setNotice("");
    setLoaded(false);
    setVersionsLoaded(false);
    setComponents([]);
    setDatasets([]);
    setVersions([]);
    setPlans([]);
    setComponentId("");
    setRequestId("");
    setDatasetId("");
    setInputSnapshots([]);
    setInputRevisionId("");
    setInputSampleIds([]);
    setReferenceSets([]);
    setReferenceMetadata([]);
    setReferenceSetId("");
    setReferenceSampleId("");
    setReferenceRequired(false);
    setReferenceText("");
    setRevealedReference(null);
    setPendingReferenceOperation(null);
    setPendingSnapshotOperationId(null);
    setPendingSnapshotDatasetId(null);
    setConfirmed(false);
  }, [user?.id]);

  useEffect(() => {
    const lifecycle = epoch;
    if (user?.id) {
      try {
        const pendingReference = readPendingReferenceOperation(user.id);
        if (pendingReference) {
          setPendingReferenceOperation(pendingReference);
          setWriteBlocked(true);
          setNotice(
            zh
              ? "发现未对账的参考答案操作；不会自动重试。"
              : "An unresolved reference operation was restored; no automatic retry will occur.",
          );
        }
        const pendingId = readPendingInputSnapshotOperation(user.id);
        if (pendingId) {
          setPendingSnapshotOperationId(pendingId);
          setNotice(
            zh
              ? "发现未对账的输入快照操作；不会自动重试。请显式查询原操作 ID。"
              : "An unresolved input snapshot operation was restored; no automatic retry will occur. Reconcile the original operation ID explicitly.",
          );
        }
      } catch {
        setWriteBlocked(true);
        setError(
          zh
            ? "本地待处理操作记录不可用；已阻止新的快照写入。"
            : "The local pending-operation journal is unavailable; new snapshot writes are blocked.",
        );
      }
    }
    return () => {
      lifecycle.current++;
    };
  }, [user?.id, zh]);

  function revoke() {
    setConfirmed(false);
    setNotice("");
  }
  function edit(patch: Partial<PlanForm>) {
    setForm((current) => ({ ...current, ...patch }));
    revoke();
  }
  async function operate(
    action: (token: number) => Promise<void>,
    writing = false,
  ) {
    if (lock.current) return;
    lock.current = true;
    const token = epoch.current;
    setBusy(true);
    setError("");
    revoke();
    try {
      await action(token);
    } catch {
      if (token === epoch.current) {
        if (writing) setWriteBlocked(true);
        setError(
          zh
            ? "操作未确认成功，可能涉及权限、密钥、版本冲突、映射或预算。请刷新并核对已有版本后重新确认；不会自动重试写入。"
            : "Operation not confirmed: permissions, encryption key, version conflict, mapping or budget. Refresh and inspect existing versions before confirming again; writes are never retried automatically.",
        );
      }
    } finally {
      lock.current = false;
      if (token === epoch.current) setBusy(false);
    }
  }
  function resetSelection() {
    setRequestId("");
    setDatasetId("");
    setInputSnapshots([]);
    setInputRevisionId("");
    setReferenceSets([]);
    setReferenceMetadata([]);
    setInputSampleIds([]);
    setReferenceSetId("");
    setReferenceSampleId("");
    setRevealedReference(null);
    setReferenceRequired(false);
    setVersions([]);
    setPlans([]);
    setVersionsLoaded(false);
    revoke();
  }
  async function loadSources(token: number) {
    setLoaded(false);
    setComponentId("");
    setComponents([]);
    setDatasets([]);
    resetSelection();
    setForm(initialPlanForm());
    const [links, data] = await Promise.all([
      evaluationApi<{ components: ProjectComponent[] }>(base + "/components"),
      evaluationApi<{ datasets: DatasetVersion[] }>(base + "/datasets"),
    ]);
    if (token !== epoch.current) return;
    setComponents(links.components);
    setDatasets(data.datasets);
    setLoaded(true);
    setWriteBlocked(false);
  }
  async function loadVersions(id: string, token: number) {
    resetSelection();
    setDatasets([]);
    if (!id) return;
    const path = base + "/components/" + encodeURIComponent(id);
    const [requests, frozen, data] = await Promise.all([
      evaluationApi<{ request_versions: RequestVersionMetadata[] }>(
        path + "/request-versions",
      ),
      evaluationApi<{ plans: FrozenPlan[] }>(path + "/plans"),
      evaluationApi<{ datasets: DatasetVersion[] }>(base + "/datasets"),
    ]);
    if (token !== epoch.current) return;
    setVersions(requests.request_versions);
    setPlans(frozen.plans);
    setDatasets(data.datasets);
    setVersionsLoaded(true);
    setWriteBlocked(false);
  }
  async function loadSnapshotChoices(datasetKey: string, token: number) {
    setInputSnapshots([]);
    setInputRevisionId("");
    setReferenceSets([]);
    setReferenceMetadata([]);
    setInputSampleIds([]);
    setReferenceSetId("");
    setReferenceSampleId("");
    setRevealedReference(null);
    setReferenceRequired(false);
    if (!datasetKey) return;
    const result = await listInputSnapshots(projectId, datasetKey);
    if (token !== epoch.current) return;
    setInputSnapshots(result.input_revisions);
  }

  async function chooseInputRevision(id: string) {
    setInputRevisionId(id);
    setReferenceSets([]);
    setReferenceMetadata([]);
    setInputSampleIds([]);
    setReferenceSetId("");
    setReferenceSampleId("");
    setRevealedReference(null);
    setReferenceRequired(false);
    revoke();
    if (!id) return;
    void operate(async (token) => {
      const [sets, metadata, samples] = await Promise.all([
        listReferenceSets(projectId, id),
        listReferenceMetadata(projectId, id),
        listInputSnapshotSampleIds(projectId, id),
      ]);
      if (token !== epoch.current) return;
      setReferenceSets(sets.reference_sets);
      setReferenceMetadata(metadata.references);
      setInputSampleIds(samples.sample_ids);
      setReferenceSampleId(samples.sample_ids[0] ?? "");
    });
  }

  async function refreshReferenceData(token: number) {
    if (!inputRevisionId) return;
    const [sets, metadata] = await Promise.all([
      listReferenceSets(projectId, inputRevisionId),
      listReferenceMetadata(projectId, inputRevisionId),
    ]);
    if (token !== epoch.current) return;
    setReferenceSets(sets.reference_sets);
    setReferenceMetadata(metadata.references);
    setRevealedReference((current) =>
      current &&
      metadata.references.some(
        (reference) =>
          reference.id === current.id && reference.status === "revoked",
      )
        ? null
        : current,
    );
  }

  async function submitReferenceWrite(
    operationKind: PendingReferenceOperation["operation_kind"],
    write: (operationId: string) => Promise<{
      operation: {
        operation_id: string;
        operation_kind: string;
        outcome: string;
      };
    }>,
    token: number,
  ) {
    if (
      !user?.id ||
      pendingReferenceOperation ||
      pendingSnapshotOperationId ||
      writeBlocked
    )
      throw new Error("Another write is unresolved");
    const operation = {
      operation_id: crypto.randomUUID(),
      operation_kind: operationKind,
    };
    persistPendingReferenceOperation(user.id, operation);
    setPendingReferenceOperation(operation);
    const result = await write(operation.operation_id);
    if (
      result.operation.operation_id !== operation.operation_id ||
      result.operation.operation_kind !== operation.operation_kind ||
      result.operation.outcome !== "committed"
    )
      throw new Error("Reference operation receipt mismatch");
    clearPendingReferenceOperation(user.id, operation);
    if (token !== epoch.current) return;
    setPendingReferenceOperation(null);
    setWriteBlocked(false);
    await refreshReferenceData(token);
  }

  async function reconcileReferenceOperation() {
    if (!user?.id || !pendingReferenceOperation) return;
    void operate(async (token) => {
      const result = await getReferenceOperation(
        projectId,
        pendingReferenceOperation.operation_id,
      );
      if (token !== epoch.current) return;
      const allowedOutcomes =
        pendingReferenceOperation.operation_kind === "body_reveal"
          ? ["allowed", "denied"]
          : ["committed"];
      if (
        result.status !== "committed" ||
        result.operation?.operation_id !==
          pendingReferenceOperation.operation_id ||
        result.operation.operation_kind !==
          pendingReferenceOperation.operation_kind ||
        !allowedOutcomes.includes(result.operation.outcome)
      ) {
        setWriteBlocked(true);
        setNotice(
          zh
            ? "原参考答案操作仍未确认；不得重发或换新 ID。"
            : "The original reference operation is not confirmed; do not resend or replace its ID.",
        );
        return;
      }
      clearPendingReferenceOperation(user.id, pendingReferenceOperation);
      setPendingReferenceOperation(null);
      await refreshReferenceData(token);
      setWriteBlocked(false);
      if (pendingReferenceOperation.operation_kind === "body_reveal") {
        setNotice(
          result.operation.outcome === "allowed"
            ? zh
              ? "原正文访问已审计授权，但丢失的正文响应不会重放；如仍需查看，请重新发起一次新的审计请求。"
              : "The original body access was authorized and audited, but its lost body response is not replayed; if still needed, explicitly start a new audited reveal."
            : zh
              ? "原正文访问已审计拒绝，没有正文被披露。"
              : "The original body access was denied and audited; no body was disclosed.",
        );
      } else {
        setNotice(
          zh
            ? "原操作已确认提交，未重发写入。"
            : "The original operation is confirmed committed; nothing was resent.",
        );
      }
    });
  }

  function submitCandidate() {
    if (!inputRevision) return;
    void operate(async (token) => {
      await submitReferenceWrite(
        "candidate_create",
        (operationId) =>
          createReferenceCandidate(projectId, {
            input_revision_id: inputRevision.id,
            sample_id: referenceSampleId,
            operation_id: operationId,
            content: { plain_text: referenceText },
            source: {
              label: referenceSourceLabel,
              reference: referenceSourceRef,
              authorization_basis: referenceAuthorization,
              attested: true,
            },
          }),
        token,
      );
      setReferenceText("");
    }, true);
  }

  function replaceCandidate(reference: ReferenceMetadata) {
    if (!referenceText.trim()) return;
    void operate(async (token) => {
      await submitReferenceWrite(
        "candidate_replace",
        (operationId) =>
          replaceReferenceCandidate(
            projectId,
            reference.id,
            reference.revision,
            operationId,
            { plain_text: referenceText },
            {
              label: referenceSourceLabel,
              reference: referenceSourceRef,
              authorization_basis: referenceAuthorization,
              attested: true,
            },
          ),
        token,
      );
      setReferenceText("");
      setRevealedReference(null);
    }, true);
  }

  function submitDecision(
    reference: ReferenceMetadata,
    decision: "approved" | "rejected" | "revoked",
  ) {
    if (decision === "revoked") {
      setRevealedReference((current) =>
        current?.id === reference.id ? null : current,
      );
    }
    void operate(
      async (token) =>
        submitReferenceWrite(
          "decision",
          (operationId) =>
            decideReference(projectId, reference.id, {
              expected_revision: reference.decision_revision,
              decision,
              reason: decisionReason,
              operation_id: operationId,
            }),
          token,
        ),
      true,
    );
  }

  function submitReferenceSet() {
    if (!inputRevision) return;
    void operate(
      async (token) =>
        submitReferenceWrite(
          "reference_set_create",
          (operationId) =>
            createReferenceSet(
              projectId,
              inputRevision.id,
              inputSampleIds,
              operationId,
            ),
          token,
        ),
      true,
    );
  }

  function revealBody(reference: ReferenceMetadata) {
    if (
      !user?.id ||
      reference.status === "revoked" ||
      pendingReferenceOperation ||
      writeBlocked
    )
      return;
    void operate(async (token) => {
      const operation = {
        operation_id: crypto.randomUUID(),
        operation_kind: "body_reveal",
      };
      persistPendingReferenceOperation(user.id, operation);
      setPendingReferenceOperation(operation);
      const result = await revealReferenceBody(
        projectId,
        reference.id,
        "reference_review",
        operation.operation_id,
      );
      if (result.reference_revision_id !== reference.id)
        throw new Error("Reference reveal receipt mismatch");
      clearPendingReferenceOperation(user.id, operation);
      if (token !== epoch.current) return;
      setPendingReferenceOperation(null);
      setWriteBlocked(false);
      setRevealedReference({ id: reference.id, body: result.body });
    }, true);
  }

  async function createInputSnapshot() {
    if (!user?.id || !selectedDataset?.content_hash || writeBlocked) return;
    void operate(async (token) => {
      if (pendingSnapshotOperationId)
        throw new Error("Reconcile the existing snapshot operation first");
      const response = await evaluationApi<{
        samples: Array<{
          sample_id: string;
          input: string;
          source_ref: string;
          slice_tag: string;
        }>;
      }>(
        `${base}/datasets/${encodeURIComponent(selectedDataset.id)}/samples`,
        undefined,
        "GET",
        1_048_576,
      );
      const inputHash = await inputSnapshotHash(response.samples);
      const operationId = crypto.randomUUID();
      persistPendingInputSnapshotOperation(user.id, operationId);
      setPendingSnapshotOperationId(operationId);
      setPendingSnapshotDatasetId(selectedDataset.id);
      const created = await freezeInputSnapshot(
        projectId,
        selectedDataset.id,
        selectedDataset.revision,
        inputHash,
        operationId,
      );
      clearPendingInputSnapshotOperation(user.id, operationId);
      if (token !== epoch.current) return;
      setPendingSnapshotOperationId(null);
      setPendingSnapshotDatasetId(null);
      setWriteBlocked(false);
      const choices = await listInputSnapshots(projectId, selectedDataset.id);
      if (token !== epoch.current) return;
      setInputSnapshots(choices.input_revisions);
      setInputRevisionId(created.input_revision.id);
      const [sets, metadata, samples] = await Promise.all([
        listReferenceSets(projectId, created.input_revision.id),
        listReferenceMetadata(projectId, created.input_revision.id),
        listInputSnapshotSampleIds(projectId, created.input_revision.id),
      ]);
      if (token !== epoch.current) return;
      setReferenceSets(sets.reference_sets);
      setReferenceMetadata(metadata.references);
      setInputSampleIds(samples.sample_ids);
      setReferenceSampleId(samples.sample_ids[0] ?? "");
      setReferenceSetId("");
      revoke();
      setNotice(
        zh
          ? "输入快照已固定；后续草稿编辑不会改变该 revision。"
          : "Input snapshot pinned; later draft edits cannot change this revision.",
      );
    }, true);
  }

  async function reconcileInputSnapshot() {
    if (!user?.id || !pendingSnapshotOperationId) return;
    void operate(async (token) => {
      const result = await getReferenceOperation(
        projectId,
        pendingSnapshotOperationId,
      );
      if (token !== epoch.current) return;
      if (result.status === "unresolved") {
        setWriteBlocked(true);
        setNotice(
          zh
            ? "操作仍未解决；不得重试或换新 ID。"
            : "The operation remains unresolved; do not retry or replace its ID.",
        );
        return;
      }
      if (
        result.status === "committed" &&
        result.operation?.operation_kind === "input_snapshot_freeze"
      ) {
        const datasetKey = pendingSnapshotDatasetId ?? selectedDataset?.id;
        if (!datasetKey)
          throw new Error("Select the original dataset to reconcile");
        const choices = await listInputSnapshots(projectId, datasetKey);
        const found = choices.input_revisions.find(
          (item) =>
            item.id === result.operation?.resource_id &&
            item.operation_id === pendingSnapshotOperationId,
        );
        if (!found)
          throw new Error(
            "Snapshot receipt does not match the original operation",
          );
        setInputSnapshots(choices.input_revisions);
        setDatasetId(datasetKey);
        setInputRevisionId(found.id);
        clearPendingInputSnapshotOperation(user.id, pendingSnapshotOperationId);
        setPendingSnapshotOperationId(null);
        setPendingSnapshotDatasetId(null);
        setWriteBlocked(false);
        setNotice(
          zh
            ? "原操作确认已提交，未重发写入。"
            : "The original operation is confirmed committed; nothing was resent.",
        );
        return;
      }
      if (result.status === "unknown") {
        clearPendingInputSnapshotOperation(user.id, pendingSnapshotOperationId);
        setPendingSnapshotOperationId(null);
        setPendingSnapshotDatasetId(null);
        setWriteBlocked(false);
        setNotice(
          zh
            ? "原操作 ID 未找到。不会自动重试；检查来源后可显式开始新操作。"
            : "No receipt exists for the original ID. Nothing is retried; inspect the source before explicitly starting a new operation.",
        );
        return;
      }
      throw new Error("Operation kind mismatch");
    });
  }

  const t = (en: string, cn: string) => (zh ? cn : en);
  return (
    <section
      aria-label={t("Frozen QA plans", "冻结 QA 评测计划")}
      className="min-w-0 space-y-4 rounded-xl border p-5"
    >
      <div className="space-y-2">
        <h2 className="font-semibold">
          {t("Frozen QA plans", "冻结 QA 评测计划")}
        </h2>
        <p className="text-muted-foreground text-sm leading-6">
          {t(
            "Pin a request version, frozen QA version, JSON mappings and limits. This does not start testing or approve execution. No model is needed; encrypted request storage and preflight require the operator's separate key.",
            "固定请求版本、已冻结 QA 版本、JSON 字段映射与参数。这里只冻结定义，不启动测试、不批准执行。无需工作模型；加密请求保存和预检需要运维配置独立密钥。",
          )}
        </p>
        <p className="text-muted-foreground text-xs">
          {t(
            "JSON text only. No TTFT, SSE, CV or token-rate measurement. Body budget excludes responses, headers and provider billing.",
            "仅支持 JSON 文本。不生成 TTFT、不处理 SSE、CV 或 token 速率。正文预算不包含响应、请求头和服务商账单。",
          )}
        </p>
      </div>
      <Button
        variant="outline"
        disabled={busy}
        onClick={() => void operate(loadSources)}
      >
        {t("Load / refresh plan sources", "加载 / 刷新计划来源")}
      </Button>
      {error && (
        <p role="alert" className="text-destructive text-sm">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="rounded-md border p-3 text-sm">
          {notice}
        </p>
      )}
      {!loaded && (
        <p className="text-muted-foreground text-sm">
          {t(
            "Load project sources to begin. Saved definitions remain on the server; this form is page-memory only.",
            "请加载项目来源。已冻结定义保存在服务端，当前表单仅保留在本页内存中。",
          )}
        </p>
      )}
      <fieldset disabled={busy || !loaded} className="min-w-0 space-y-4">
        <legend className="mb-2 text-sm font-medium">
          {t("1. Select a project component", "1. 选择项目组件")}
        </legend>
        <label className="block space-y-1 text-sm">
          <span>{t("Plan component", "计划组件")}</span>
          <select
            className={selectStyle}
            value={componentId}
            onChange={(event) => {
              const id = event.target.value;
              setComponentId(id);
              setForm(initialPlanForm());
              void operate((token) => loadVersions(id, token));
            }}
          >
            <option value="">
              {t("Select a linked component", "选择已加入项目的组件")}
            </option>
            {components.map((row) => (
              <option key={row.id} value={row.id}>
                {row.name_at_link} · {row.kind}
              </option>
            ))}
          </select>
        </label>
        {loaded && components.length === 0 && (
          <p className="text-muted-foreground text-sm">
            {t(
              "Link a registered component using the project registry above, then refresh.",
              "请在上方项目清单中关联已登记组件，然后刷新。",
            )}
          </p>
        )}
        <Button
          variant="outline"
          disabled={!componentId}
          onClick={() =>
            void operate((token) => loadVersions(componentId, token))
          }
        >
          {t("Refresh versions and plans", "刷新版本与计划")}
        </Button>
      </fieldset>
      <fieldset
        disabled={busy || !versionsLoaded}
        className="min-w-0 space-y-4"
      >
        <legend className="mb-2 text-sm font-medium">
          {t("2. Pin sources and field mappings", "2. 固定来源与字段映射")}
        </legend>
        <div className="grid min-w-0 gap-4 md:grid-cols-2">
          <label className="block min-w-0 space-y-1 text-sm">
            <span>{t("Request version", "请求版本")}</span>
            <select
              className={selectStyle}
              value={requestId}
              onChange={(e) => {
                setRequestId(e.target.value);
                revoke();
              }}
            >
              <option value="">
                {t(
                  "Select encrypted request metadata",
                  "选择加密请求版本元数据",
                )}
              </option>
              {versions.map((row) => (
                <option key={row.id} value={row.id}>
                  {row.version_label}
                </option>
              ))}
            </select>
          </label>
          <label className="block min-w-0 space-y-1 text-sm">
            <span>{t("QA dataset version", "QA 数据版本")}</span>
            <select
              className={selectStyle}
              value={datasetId}
              onChange={(e) => {
                const nextId = e.target.value;
                setDatasetId(nextId);
                setInputRevisionId("");
                setReferenceSets([]);
                setReferenceMetadata([]);
                setInputSampleIds([]);
                setReferenceSetId("");
                setReferenceSampleId("");
                setReferenceText("");
                setRevealedReference(null);
                setReferenceRequired(false);
                revoke();
                void operate((token) => loadSnapshotChoices(nextId, token));
              }}
            >
              <option value="">
                {t(
                  "Select dataset (v1 frozen or v2 snapshot)",
                  "选择数据集（v1 已冻结或 v2 快照）",
                )}
              </option>
              {datasets
                .filter(
                  (row) => Boolean(row.content_hash) && row.sample_count > 0,
                )
                .map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.name} · {row.status} · r{row.revision} · {row.purpose}{" "}
                    · {row.sample_count}
                  </option>
                ))}
            </select>
          </label>
          {selectedDataset && (
            <div className="space-y-3 rounded-lg border p-3 md:col-span-2">
              <p className="text-sm font-medium">
                {t("Immutable input snapshot (v2)", "不可变输入快照（v2）")}
              </p>
              <p className="text-muted-foreground text-xs">
                {t(
                  "The input snapshot excludes reference answers. Creating it is explicit and permanently pins the input cases.",
                  "输入快照不含参考答案。创建需要明确操作，并永久固定输入样本。",
                )}
              </p>
              <div className="flex flex-wrap items-end gap-2">
                <label className="grid min-w-56 gap-1 text-xs">
                  {t("Pinned input revision", "固定输入版本")}
                  <select
                    className={selectStyle}
                    value={inputRevisionId}
                    onChange={(e) => void chooseInputRevision(e.target.value)}
                  >
                    <option value="">
                      {t("Use legacy v1 only when frozen", "仅已冻结时使用 v1")}
                    </option>
                    {inputSnapshots.map((item) => (
                      <option key={item.id} value={item.id}>
                        r{item.revision} · {item.input_hash.slice(0, 12)}… ·{" "}
                        {item.sample_count}
                      </option>
                    ))}
                  </select>
                </label>
                <Button
                  type="button"
                  variant="outline"
                  disabled={
                    busy ||
                    writeBlocked ||
                    Boolean(pendingSnapshotOperationId) ||
                    !selectedDataset.content_hash
                  }
                  onClick={() => void createInputSnapshot()}
                >
                  {t("Create snapshot", "创建快照")}
                </Button>
              </div>
              {pendingSnapshotOperationId && (
                <div
                  className="flex flex-wrap items-center gap-2"
                  role="status"
                >
                  <span className="text-xs break-all">
                    {t("Unresolved operation", "未对账操作")}:{" "}
                    {pendingSnapshotOperationId}
                  </span>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={busy}
                    onClick={() => void reconcileInputSnapshot()}
                  >
                    {t("Reconcile exact ID", "对账原 ID")}
                  </Button>
                </div>
              )}
              {inputRevision && (
                <div className="space-y-2 border-t pt-3">
                  <p className="text-xs break-all">
                    {t("Input hash", "输入 hash")}: {inputRevision.input_hash}
                  </p>
                  <label className="grid max-w-md gap-1 text-xs">
                    {t(
                      "Reference-set snapshot (optional)",
                      "参考答案集合快照（可选）",
                    )}
                    <select
                      className={selectStyle}
                      value={referenceSetId}
                      onChange={(e) => {
                        setReferenceSetId(e.target.value);
                        setReferenceRequired(false);
                        revoke();
                      }}
                    >
                      <option value="">
                        {t("No reference metrics", "不使用参考答案指标")}
                      </option>
                      {referenceSets.map((item) => (
                        <option key={item.id} value={item.id}>
                          r{item.revision} ·{" "}
                          {item.reference_set_hash.slice(0, 12)}… ·{" "}
                          {item.item_count}
                        </option>
                      ))}
                    </select>
                  </label>
                  {referenceSet && (
                    <>
                      <p className="text-xs">
                        {referenceSet.items
                          .map((item) => {
                            const currentStatus = item.reference_revision_id
                              ? (referenceMetadata.find(
                                  (row) =>
                                    row.id === item.reference_revision_id,
                                )?.status ?? "unavailable")
                              : "not_provided";
                            return `${item.sample_id}:${item.status} → ${currentStatus}`;
                          })
                          .join(" · ")}
                      </p>
                      {referenceRequired && !referenceSetCurrentlyApproved && (
                        <p role="alert" className="text-destructive text-xs">
                          {t(
                            "This frozen reference set no longer has current approved references for every case. Create a new approved revision/set before using reference-dependent criteria.",
                            "此冻结集合并非所有样本都仍有当前批准的参考答案。使用依赖参考答案的标准前，请创建并批准新版本及集合。",
                          )}
                        </p>
                      )}
                      <label className="flex items-start gap-2 text-xs">
                        <input
                          type="checkbox"
                          checked={referenceRequired}
                          onChange={(e) => {
                            setReferenceRequired(e.target.checked);
                            revoke();
                          }}
                        />
                        <span>
                          {t(
                            "Require current approved references",
                            "要求参考答案仍为已批准",
                          )}
                        </span>
                      </label>
                    </>
                  )}
                </div>
              )}
            </div>
          )}
          {inputRevision && (
            <section
              aria-label={t("Reference lifecycle", "参考答案生命周期")}
              className="space-y-3 rounded-lg border p-3"
            >
              <h3 className="text-sm font-medium">
                {t("Reference lifecycle", "参考答案生命周期")}
              </h3>
              <p className="text-muted-foreground text-xs">
                {t(
                  "Metadata is shown without answer text. Candidate creation and every decision are explicit audited writes.",
                  "仅显示元数据，不展示答案正文。候选答案创建和每次决策均为显式审计写入。",
                )}
              </p>
              {pendingReferenceOperation && (
                <div
                  className="flex flex-wrap items-center gap-2"
                  role="status"
                >
                  <span>
                    {t(
                      `Unresolved ${pendingReferenceOperation.operation_kind} · ${pendingReferenceOperation.operation_id}`,
                      `未确认操作 ${pendingReferenceOperation.operation_kind} · ${pendingReferenceOperation.operation_id}`,
                    )}
                  </span>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={busy}
                    onClick={() => void reconcileReferenceOperation()}
                  >
                    {t("Reconcile exact ID", "对账原 ID")}
                  </Button>
                </div>
              )}
              <label className="grid max-w-md gap-1 text-xs">
                {t("Input case", "输入样本")}
                <select
                  className={selectStyle}
                  value={referenceSampleId}
                  onChange={(event) => setReferenceSampleId(event.target.value)}
                >
                  {inputSampleIds.map((id) => (
                    <option key={id} value={id}>
                      {id}
                    </option>
                  ))}
                </select>
              </label>
              <label className="grid max-w-xl gap-1 text-xs">
                {t("Candidate reference answer", "参考答案候选正文")}
                <textarea
                  className="bg-background min-h-20 rounded-md border p-2"
                  maxLength={100000}
                  value={referenceText}
                  onChange={(event) => setReferenceText(event.target.value)}
                />
              </label>
              <div className="grid gap-2 md:grid-cols-3">
                <label className="grid gap-1 text-xs">
                  {t("Source label", "来源名称")}
                  <Input
                    value={referenceSourceLabel}
                    maxLength={100}
                    onChange={(event) =>
                      setReferenceSourceLabel(event.target.value)
                    }
                  />
                </label>
                <label className="grid gap-1 text-xs">
                  {t("Source reference", "来源引用")}
                  <Input
                    value={referenceSourceRef}
                    maxLength={500}
                    onChange={(event) =>
                      setReferenceSourceRef(event.target.value)
                    }
                  />
                </label>
                <label className="grid gap-1 text-xs">
                  {t("Authorization basis", "授权依据")}
                  <Input
                    value={referenceAuthorization}
                    maxLength={500}
                    onChange={(event) =>
                      setReferenceAuthorization(event.target.value)
                    }
                  />
                </label>
              </div>
              <Button
                type="button"
                variant="outline"
                disabled={
                  busy ||
                  writeBlocked ||
                  Boolean(pendingReferenceOperation) ||
                  !referenceSampleId ||
                  !referenceText.trim() ||
                  !referenceSourceLabel.trim() ||
                  !referenceSourceRef.trim() ||
                  !referenceAuthorization.trim()
                }
                onClick={submitCandidate}
              >
                {t("Create candidate revision", "创建候选版本")}
              </Button>
              {referenceMetadata.map((reference) => (
                <article
                  key={reference.id}
                  className="space-y-2 border-t pt-3"
                  data-reference-id={reference.id}
                >
                  <p className="text-xs break-all">
                    {reference.sample_id} · r{reference.revision} ·{" "}
                    {reference.status} · {reference.content_sha256}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {reference.status === "candidate" &&
                      (["approved", "rejected"] as const).map((decision) => (
                        <Button
                          key={decision}
                          type="button"
                          variant="outline"
                          disabled={
                            busy ||
                            writeBlocked ||
                            Boolean(pendingReferenceOperation) ||
                            !decisionReason.trim()
                          }
                          onClick={() => submitDecision(reference, decision)}
                        >
                          {decision === "approved"
                            ? t("Approve", "批准")
                            : t("Reject", "拒绝")}
                        </Button>
                      ))}
                    {reference.revision ===
                      Math.max(
                        ...referenceMetadata
                          .filter(
                            (row) => row.sample_id === reference.sample_id,
                          )
                          .map((row) => row.revision),
                      ) && (
                      <Button
                        type="button"
                        variant="outline"
                        disabled={
                          busy ||
                          writeBlocked ||
                          Boolean(pendingReferenceOperation) ||
                          !referenceText.trim() ||
                          !referenceSourceLabel.trim() ||
                          !referenceSourceRef.trim() ||
                          !referenceAuthorization.trim()
                        }
                        onClick={() => replaceCandidate(reference)}
                      >
                        {t("Create replacement candidate", "创建替代候选版本")}
                      </Button>
                    )}
                    {reference.status === "approved" && (
                      <Button
                        type="button"
                        variant="outline"
                        disabled={
                          busy ||
                          writeBlocked ||
                          Boolean(pendingReferenceOperation) ||
                          !decisionReason.trim()
                        }
                        onClick={() => submitDecision(reference, "revoked")}
                      >
                        {t("Revoke", "撤销")}
                      </Button>
                    )}
                    {reference.status !== "revoked" && (
                      <Button
                        type="button"
                        variant="outline"
                        disabled={busy}
                        onClick={() => revealBody(reference)}
                      >
                        {t("Audited reveal", "审计查看正文")}
                      </Button>
                    )}
                  </div>
                  {revealedReference?.id === reference.id && (
                    <div className="space-y-2 rounded border p-2">
                      <p className="text-sm break-words whitespace-pre-wrap">
                        {revealedReference.body}
                      </p>
                      <Button
                        type="button"
                        variant="outline"
                        onClick={() => setRevealedReference(null)}
                      >
                        {t("Close revealed answer", "关闭已查看答案")}
                      </Button>
                    </div>
                  )}
                </article>
              ))}
              {referenceMetadata.some(
                (reference) => reference.status === "candidate",
              ) && (
                <label className="grid max-w-xl gap-1 text-xs">
                  {t("Decision reason", "决策理由")}
                  <textarea
                    className="bg-background min-h-16 rounded-md border p-2"
                    maxLength={1000}
                    value={decisionReason}
                    onChange={(event) => setDecisionReason(event.target.value)}
                  />
                </label>
              )}
              <Button
                type="button"
                variant="outline"
                disabled={
                  busy ||
                  writeBlocked ||
                  Boolean(pendingReferenceOperation) ||
                  inputSampleIds.length < 1
                }
                onClick={submitReferenceSet}
              >
                {t("Freeze reference-set snapshot", "冻结参考答案集合快照")}
              </Button>
            </section>
          )}
          <label className="block space-y-1 text-sm">
            <span>{t("Plan version label", "计划版本名称")}</span>
            <Input
              maxLength={80}
              value={form.versionLabel}
              onChange={(e) => edit({ versionLabel: e.target.value })}
            />
          </label>
          <label className="block space-y-1 text-sm">
            <span>{t("Input JSON pointer", "输入 JSON 指针")}</span>
            <Input
              value={form.inputPointer}
              placeholder="/messages/0/content"
              onChange={(e) => edit({ inputPointer: e.target.value })}
            />
          </label>
          <label className="block space-y-1 text-sm">
            <span>{t("Output JSON pointer", "输出 JSON 指针")}</span>
            <Input
              disabled={form.rootOutput}
              value={form.outputPointer}
              placeholder="/choices/0/message/content"
              onChange={(e) => edit({ outputPointer: e.target.value })}
            />
          </label>
          <label className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-1"
              checked={form.rootOutput}
              onChange={(e) => edit({ rootOutput: e.target.checked })}
            />
            <span>
              {t(
                "Response root is a JSON string",
                "响应根节点本身是 JSON 字符串",
              )}
            </span>
          </label>
        </div>
        <p className="text-muted-foreground text-xs leading-5">
          {t(
            "RFC 6901-style pointers, not JSONPath. Input replaces an existing string leaf; paths are never trimmed or created. Every QA input is preflighted on freeze; expected answers are not sent. Output existence is not verified without a real response.",
            "使用 RFC 6901 风格指针，不是 JSONPath。输入必须指向已存在的字符串字段，路径不去除空格、不自动创建。冻结时逐条预检全部 Q，不发送预期答案；没有真实响应，不能证明输出路径存在。",
          )}
        </p>
        {versionsLoaded && versions.length === 0 && (
          <Link
            href="/workspace/component-tests"
            className="block text-sm underline"
          >
            {t(
              "No request versions. Import cURL in the debugger and explicitly save an encrypted version first.",
              "暂无请求版本：先到接口调试器导入 cURL，并明确保存加密版本。",
            )}
          </Link>
        )}
        <fieldset
          className="min-w-0 space-y-3 rounded-lg border p-4"
          disabled={form.mode !== "effectiveness"}
        >
          <legend className="px-1 text-sm font-medium">
            {t("Pre-run effectiveness criteria", "执行前冻结效果标准")}
          </legend>
          <label className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-1"
              checked={form.criteriaEnabled}
              onChange={(e) => edit({ criteriaEnabled: e.target.checked })}
            />
            <span>
              {t(
                "Freeze effectiveness criteria before execution",
                "在执行前冻结效果验收标准",
              )}
            </span>
          </label>
          <p className="text-muted-foreground text-xs">
            {t(
              "Optional for exploratory plans. Without frozen criteria, no threshold verdict is available. Criteria cannot be edited later: create a new plan version. All samples count; incomplete evidence blocks a verdict. Threshold satisfaction is not performance acceptance or formal project approval.",
              "探索性计划可不设置；未冻结标准的运行不判定达标。标准不可事后修改，需创建新计划版本。全部样本计入分母，证据不完整时不判达标。效果阈值达标不等于性能合格或正式项目批准。",
            )}
          </p>
          {form.criteriaEnabled && (
            <div className="grid min-w-0 gap-4 md:grid-cols-2">
              <label className="block min-w-0 space-y-1 text-sm">
                <span>{t("Criteria version label", "标准版本名称")}</span>
                <Input
                  maxLength={80}
                  value={form.criteriaLabel}
                  onChange={(e) => edit({ criteriaLabel: e.target.value })}
                />
              </label>
              <label className="block min-w-0 space-y-1 text-sm">
                <span>
                  {t("Minimum human pass rate (%)", "最低人工通过率（%）")}
                </span>
                <Input
                  inputMode="decimal"
                  aria-label={t(
                    "Minimum human pass rate (%)",
                    "最低人工通过率（%）",
                  )}
                  value={form.minPassPercent}
                  onChange={(e) => edit({ minPassPercent: e.target.value })}
                />
                <span className="text-muted-foreground text-xs">
                  {t(
                    "0–100, at most two decimal places; no automatic default",
                    "0–100，最多两位小数，不自动指定阈值",
                  )}
                </span>
              </label>
            </div>
          )}
        </fieldset>
        <h3 className="text-sm font-medium">
          {t("3. Bound the future workload", "3. 限定未来执行负载")}
        </h3>
        <div className="grid min-w-0 gap-4 md:grid-cols-2 xl:grid-cols-3">
          <label className="block space-y-1 text-sm">
            <span>{t("Evaluation mode", "评测模式")}</span>
            <select
              className={selectStyle}
              value={form.mode}
              onChange={(e) =>
                edit({
                  mode: e.target.value as PlanForm["mode"],
                  criteriaEnabled:
                    e.target.value === "effectiveness" && form.criteriaEnabled,
                })
              }
            >
              <option value="effectiveness">
                {t("Effectiveness — all samples once", "效果 — 全量样本一次")}
              </option>
              <option value="performance">
                {t(
                  "Performance — bounded cyclic coverage",
                  "性能 — 有界循环覆盖",
                )}
              </option>
            </select>
          </label>
          <label className="block space-y-1 text-sm">
            <span>{t("Concurrency", "并发数")}</span>
            <Input
              inputMode="numeric"
              aria-label={t("Concurrency", "并发数")}
              value={form.concurrency}
              onChange={(e) => edit({ concurrency: e.target.value })}
            />
            <span className="text-muted-foreground text-xs">
              {form.mode === "effectiveness" ? "1–8" : "1–64"}
            </span>
          </label>
          {form.mode === "performance" ? (
            <label className="block space-y-1 text-sm">
              <span>{t("Request count", "请求总数")}</span>
              <Input
                inputMode="numeric"
                aria-label={t("Request count", "请求总数")}
                value={form.requestCount}
                onChange={(e) => edit({ requestCount: e.target.value })}
              />
              <span className="text-muted-foreground text-xs">
                {t(
                  "At least every sample; up to 10000",
                  "至少覆盖全部样本，最多 10000",
                )}
              </span>
            </label>
          ) : (
            <p className="text-sm">
              {t("Request count: all samples once", "请求总数：全部样本一次")} ·{" "}
              {dataset?.sample_count ?? "—"}
            </p>
          )}
          {(
            [
              ["timeoutMs", "Request timeout (ms)", "单请求超时 (ms)"],
              ["wallTimeMs", "Total time limit (ms)", "总时限 (ms)"],
              [
                "maxTotalBodyBytes",
                "Total request-body budget (bytes)",
                "请求正文总预算 (bytes)",
              ],
            ] as const
          ).map(([key, en, cn]) => (
            <label key={key} className="block space-y-1 text-sm">
              <span>{t(en, cn)}</span>
              <Input
                inputMode="numeric"
                value={form[key]}
                onChange={(e) => edit({ [key]: e.target.value })}
              />
            </label>
          ))}
        </div>
        <p className="text-muted-foreground text-xs">
          {t(
            "Timeout: 100–300000 ms. Total: timeout–3600000 ms, not a completion guarantee. Request bodies: 1–67108864 bytes. Performance cycles samples in ascending sample ID; neither mode has an automatic PASS policy.",
            "超时 100–300000 ms；总时限不短于超时且最多 3600000 ms，不保证全部完成；正文 1–67108864 bytes。性能按样本 ID 升序循环，两种模式均不自动判为通过。",
          )}
        </p>
        {request && dataset && (
          <div className="min-w-0 space-y-2 rounded-lg border p-3 text-xs break-all">
            <p>
              {t(
                "Selected request ID / protected hash",
                "已选请求 ID / 受保护摘要",
              )}
              : {request.id} / {request.protected_hash}
            </p>
            <p>
              {t(
                "Selected dataset revision / hash",
                "已选数据 revision / hash",
              )}
              : {dataset.id} · r{dataset.revision} / {dataset.content_hash}
            </p>
            <p>
              {t("Source purpose / sample count", "数据用途 / 样本数")}:{" "}
              {dataset.purpose} / {dataset.sample_count}
            </p>
            <p>
              {t(
                "No plaintext request or gold answers are loaded here. Changing any setting revokes confirmation.",
                "此处不加载完整请求或金标。修改任意设置都会撤销确认。",
              )}
            </p>
          </div>
        )}
        {!preview && (
          <p className="text-muted-foreground text-sm">
            {t(
              "Select both versions and complete valid mappings, label and limits before freezing.",
              "请选择两个版本并填写有效映射、名称和参数后再冻结。",
            )}
          </p>
        )}
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-1"
            checked={confirmed}
            onChange={(e) => setConfirmed(e.target.checked)}
          />
          <span>
            {t(
              "I confirm freezing this definition only, not execution approval or an evaluation result. Preflight may decrypt the selected request internally and write an audit; no target call is made.",
              "我仅确认冻结此定义，不是执行批准或评测结论。预检可能在服务端内部解密选定请求并记录审计，不调用目标接口。",
            )}
          </span>
        </label>
        <Button
          disabled={
            busy ||
            !preview ||
            !confirmed ||
            writeBlocked ||
            (referenceRequired && !referenceSetCurrentlyApproved)
          }
          onClick={() => {
            if (!confirmed || writeBlocked || !preview) return;
            const payload = buildPlanPayload(
              form,
              projectId,
              componentId,
              request,
              dataset,
              confirmed,
              snapshotBinding,
            );
            void operate(async (token) => {
              const saved = await evaluationApi<FrozenPlan>(
                base +
                  "/components/" +
                  encodeURIComponent(componentId) +
                  "/plans",
                payload,
              );
              if (token !== epoch.current) return;
              setPlans((rows) => [
                ...rows.filter((row) => row.id !== saved.id),
                saved,
              ]);
              setForm((current) => ({ ...current, versionLabel: "" }));
              setNotice(
                t(
                  "Definition frozen — not execution approval, a target call, or a test result.",
                  "定义已冻结 — 不代表执行批准、接口已调用或评测通过。",
                ),
              );
            }, true);
          }}
        >
          {t("Freeze plan definition", "冻结计划定义")}
        </Button>
      </fieldset>
      {plans.length > 0 && (
        <section
          aria-label={t("Saved plan versions", "已保存计划版本")}
          className="min-w-0 space-y-3"
        >
          <h3 className="text-sm font-medium">
            {t(
              "Saved plan versions — definition only",
              "已保存计划版本 — 仅定义",
            )}
          </h3>
          {plans.map((row) => (
            <article
              key={row.id}
              className="min-w-0 space-y-2 rounded-lg border p-4 text-sm"
            >
              <h4 className="font-medium break-all">{row.version_label}</h4>
              <p>
                {row.definition.limits.mode} ·{" "}
                {row.definition.preflight.sample_count} {t("samples", "条样本")}{" "}
                · {row.definition.preflight.request_count}{" "}
                {t("requests", "次请求")} ·{" "}
                {row.definition.preflight.total_body_bytes} bytes
              </p>
              <p className="text-muted-foreground text-xs">
                {t(
                  "Preflight counts only; no requests were sent and no quality score exists.",
                  "仅预检统计，未发送请求、无效果得分。",
                )}
              </p>
              <p className="text-sm break-words">
                {row.definition.acceptance_criteria
                  ? `${row.definition.acceptance_criteria.version_label} · ${(row.definition.acceptance_criteria.min_pass_rate_bps / 100).toFixed(2)}% · ${t("Frozen effectiveness criteria; not approved", "已冻结效果标准；未批准")}`
                  : t(
                      "No pre-run frozen criteria; no threshold verdict",
                      "未在执行前冻结标准，不判定达标",
                    )}
              </p>
              <details className="min-w-0 text-xs break-all">
                <summary className="cursor-pointer py-2">
                  {t("Inspect frozen settings", "查看冻结设置")}
                </summary>
                <dl className="space-y-2 leading-5">
                  {(
                    [
                      [
                        t("Plan ID / hash", "计划 ID / hash"),
                        row.id + " / " + row.definition_hash,
                      ],
                      [
                        t(
                          "Request ID / protected hash",
                          "请求 ID / 受保护摘要",
                        ),
                        row.request_version_id +
                          " / " +
                          row.definition.request_protected_hash,
                      ],
                      [
                        t(
                          "QA revision / hash / purpose",
                          "QA revision / hash / 用途",
                        ),
                        row.dataset_id +
                          " · r" +
                          row.definition.dataset_revision +
                          " / " +
                          row.definition.dataset_hash +
                          " / " +
                          row.definition.dataset_purpose,
                      ],
                      [
                        t("Input / output pointer", "输入 / 输出指针"),
                        row.definition.binding.input_pointer +
                          " / " +
                          (row.definition.binding.output_pointer ||
                            t("JSON root string", "JSON 根字符串")),
                      ],
                      [
                        t(
                          "Concurrency / timeout / total time",
                          "并发 / 超时 / 总时限",
                        ),
                        row.definition.limits.concurrency +
                          " / " +
                          row.definition.limits.timeout_ms +
                          " ms / " +
                          row.definition.limits.wall_time_ms +
                          " ms",
                      ],
                      [
                        t("Request-body budget", "请求正文预算"),
                        row.definition.limits.max_total_body_bytes + " bytes",
                      ],
                      [
                        t("Sample order", "样本顺序"),
                        row.definition.sample_order,
                      ],
                      [
                        t("Review policy", "复核策略"),
                        row.definition.evaluation_policy,
                      ],
                      [
                        t("Created / actor", "创建时间 / 操作者"),
                        row.created_at + " / " + row.created_by,
                      ],
                    ] as const
                  ).map(([label, value]) => (
                    <div key={label}>
                      <dt className="text-muted-foreground">{label}</dt>
                      <dd className="whitespace-pre-wrap">{value}</dd>
                    </div>
                  ))}
                </dl>
              </details>
            </article>
          ))}
        </section>
      )}
    </section>
  );
}

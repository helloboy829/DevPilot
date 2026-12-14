"use client";

import { Eye, EyeOff } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  WorkspaceBody,
  WorkspaceContainer,
  WorkspaceHeader,
} from "@/components/workspace/workspace-container";
import { useAuth } from "@/core/auth/AuthProvider";
import { EvaluationApiHttpError, evaluationApi } from "@/core/evaluation/api";
import {
  archiveMaterialBatch,
  createCandidateReviewDecision,
  createMaterialCandidate,
  getMaterialBatch,
  getMaterialBatchArchive,
  getMaterialBuildOperation,
  getMaterialCandidateContent,
  getMaterialCandidateOperation,
  getMaterialPreviewReceipt,
  listMaterialBatches,
  listCandidateReviewDecisions,
  listMaterialCandidates,
  MaterialCandidateWriteRejected,
  MaterialCandidateWriteUnknown,
  previewMaterialAttachment,
} from "@/core/evaluation/material-batches";
import type {
  MaterialBatchDetail,
  MaterialBatchSummary,
  MaterialCandidateContent,
  MaterialCandidateCreate,
  MaterialCandidateList,
  MaterialCandidateMetadata,
  CandidateReviewDecision,
  MaterialBatchArchive,
  MaterialPreviewReceipt,
  MaterialPreviewResult,
} from "@/core/evaluation/material-batches";
import {
  loadPendingCandidateOperations,
  persistPendingCandidateOperation,
  removePendingCandidateOperation,
  type PendingCandidateOperation,
} from "@/core/evaluation/material-candidate-pending";
import { useI18n } from "@/core/i18n/hooks";

function formatDate(value: string, locale: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat(locale, {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

export default function MaterialBatchesPage() {
  const { user } = useAuth();
  const actor = user?.id ?? null;
  return (
    <MaterialBatchesAccountPage key={actor ?? "anonymous"} actor={actor} />
  );
}

function MaterialBatchesAccountPage({ actor }: { actor: string | null }) {
  const { locale } = useI18n();
  const zh = locale === "zh-CN";
  const [batches, setBatches] = useState<MaterialBatchSummary[]>([]);
  const [selected, setSelected] = useState<MaterialBatchDetail | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestEpoch = useRef(0);
  const previewEpoch = useRef(0);
  const candidateEpoch = useRef(0);
  const [candidateComponentId, setCandidateComponentId] = useState<
    string | null
  >(null);
  const [candidateList, setCandidateList] =
    useState<MaterialCandidateList | null>(null);
  const [candidateLoading, setCandidateLoading] = useState(false);
  const [candidateError, setCandidateError] = useState<string | null>(null);
  const [candidateNotice, setCandidateNotice] = useState<string | null>(null);
  const [candidateEditorOpen, setCandidateEditorOpen] = useState(false);
  const [candidateKind, setCandidateKind] = useState<"input" | "reference">(
    "input",
  );
  const [candidateRowsText, setCandidateRowsText] = useState("");
  const [candidateBindingsText, setCandidateBindingsText] = useState("");
  const [candidatePurpose, setCandidatePurpose] = useState("");
  const [candidateAuthorization, setCandidateAuthorization] =
    useState<MaterialCandidateCreate["authorization_basis"]>("user_provided");
  const [candidateSensitivity, setCandidateSensitivity] =
    useState<MaterialCandidateCreate["sensitivity"]>("internal");
  const [candidateRetention, setCandidateRetention] = useState("");
  const [candidatePersistConfirmed, setCandidatePersistConfirmed] =
    useState(false);
  const [candidateSaving, setCandidateSaving] = useState(false);
  const [candidateWriteUnknown, setCandidateWriteUnknown] = useState(false);
  const [candidatePlaintext, setCandidatePlaintext] =
    useState<MaterialCandidateContent | null>(null);
  const [candidateContentOpen, setCandidateContentOpen] = useState(false);
  const [candidateContentLoading, setCandidateContentLoading] = useState(false);
  const [pendingCandidateOperations, setPendingCandidateOperations] = useState<
    PendingCandidateOperation[]
  >([]);
  const pendingCandidateOperationsRef = useRef<PendingCandidateOperation[]>([]);
  const [candidatePendingStorageReady, setCandidatePendingStorageReady] =
    useState(false);
  const [candidatePendingStorageError, setCandidatePendingStorageError] =
    useState(false);
  const [candidateReceiptLoadingId, setCandidateReceiptLoadingId] = useState<
    string | null
  >(null);
  const [candidateReviewDecisions, setCandidateReviewDecisions] = useState<
    Record<string, CandidateReviewDecision[]>
  >({});
  const [reviewProjects, setReviewProjects] = useState<
    Array<{ id: string; name: string }>
  >([]);
  const [reviewProjectId, setReviewProjectId] = useState("");
  const [reviewProjectComponents, setReviewProjectComponents] = useState<
    Array<{ id: string; name_at_link: string; kind: string }>
  >([]);
  const [reviewTargetComponentId, setReviewTargetComponentId] = useState("");
  const [reviewReason, setReviewReason] = useState("");
  const [reviewBusy, setReviewBusy] = useState(false);
  const [archivePurpose, setArchivePurpose] = useState<
    "baseline" | "acceptance"
  >("acceptance");
  const [archiveBusy, setArchiveBusy] = useState(false);
  const [archiveResult, setArchiveResult] =
    useState<MaterialBatchArchive | null>(null);
  const [previewArtifact, setPreviewArtifact] = useState<
    MaterialBatchDetail["artifacts"][number] | null
  >(null);
  const [previewResult, setPreviewResult] =
    useState<MaterialPreviewResult | null>(null);
  const [previewReceipt, setPreviewReceipt] =
    useState<MaterialPreviewReceipt | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);

  const loadBatches = useCallback(async () => {
    setLoadingList(true);
    setError(null);
    try {
      const result = await listMaterialBatches();
      setBatches(result.batches);
    } catch {
      setError(
        zh
          ? "无法加载材料批次。请检查登录状态后重试。"
          : "Could not load material batches. Check your sign-in and retry.",
      );
    } finally {
      setLoadingList(false);
    }
  }, [zh]);

  useEffect(() => {
    try {
      if (!actor) throw new Error("Authenticated account is unavailable");
      const pending = loadPendingCandidateOperations(actor);
      pendingCandidateOperationsRef.current = pending;
      setPendingCandidateOperations(pending);
      setCandidatePendingStorageReady(true);
      setCandidatePendingStorageError(false);
    } catch {
      pendingCandidateOperationsRef.current = [];
      setPendingCandidateOperations([]);
      setCandidatePendingStorageReady(false);
      setCandidatePendingStorageError(true);
    }
  }, [actor]);

  useEffect(() => {
    void loadBatches();
    return () => {
      requestEpoch.current += 1;
      previewEpoch.current += 1;
      candidateEpoch.current += 1;
    };
  }, [loadBatches]);

  function candidateSourceBindingsTemplate() {
    const component = selected?.components.find(
      (item) => item.component_id === candidateComponentId,
    );
    const artifacts =
      selected?.artifacts.filter(
        (artifact) =>
          component?.artifact_ids.includes(artifact.id) &&
          artifact.status === "uploaded" &&
          artifact.parse_status === "parsed" &&
          artifact.sha256 &&
          artifact.parser_version,
      ) ?? [];
    return JSON.stringify(
      artifacts.map((artifact) => ({
        artifact_id: artifact.id,
        artifact_sha256: artifact.sha256,
        parser_version: artifact.parser_version,
        source_locations: [],
      })),
      null,
      2,
    );
  }

  function rememberCandidateOperation(
    operationId: string,
    operationKind: PendingCandidateOperation["operationKind"],
  ) {
    const current = pendingCandidateOperationsRef.current;
    const existing = current.find((item) => item.operationId === operationId);
    if (existing)
      throw new Error(
        existing.operationKind === operationKind
          ? "Candidate operation ID is already pending"
          : "Candidate operation ID kind collision",
      );
    if (!actor || !candidatePendingStorageReady)
      throw new Error("Candidate operation storage is unavailable");
    persistPendingCandidateOperation(actor, { operationId, operationKind });
    const next = [
      ...current,
      { operationId, operationKind, needsReconciliation: false },
    ];
    pendingCandidateOperationsRef.current = next;
    setPendingCandidateOperations(next);
  }

  function markCandidateOperationUnresolved(operationId: string) {
    const next = pendingCandidateOperationsRef.current.map((item) =>
      item.operationId === operationId
        ? { ...item, needsReconciliation: true }
        : item,
    );
    // The durable record intentionally stores only ID and kind; a restored item
    // is unresolved by definition, so this state change requires no storage write.
    pendingCandidateOperationsRef.current = next;
    setPendingCandidateOperations(next);
  }

  function confirmCandidateOperation(
    operationId: string,
    operationKind: PendingCandidateOperation["operationKind"],
  ): boolean {
    if (!actor) return false;
    try {
      removePendingCandidateOperation(actor, operationId, operationKind);
      const next = pendingCandidateOperationsRef.current.filter(
        (item) =>
          item.operationId !== operationId ||
          item.operationKind !== operationKind,
      );
      pendingCandidateOperationsRef.current = next;
      setPendingCandidateOperations(next);
      return true;
    } catch {
      // Never clear the in-memory ID if durable removal failed; reload must still reconcile it.
      setCandidatePendingStorageReady(false);
      setCandidatePendingStorageError(true);
      markCandidateOperationUnresolved(operationId);
      setCandidateError(
        zh
          ? "操作已核对，但本地待核对记录无法清除；仍保留原操作 ID。"
          : "Operation was reconciled, but its local pending record could not be cleared; the original operation ID is retained.",
      );
      return false;
    }
  }

  async function reconcilePendingCandidateOperation(operationId: string) {
    if (candidateReceiptLoadingId) return;
    setCandidateReceiptLoadingId(operationId);
    try {
      const pending = pendingCandidateOperationsRef.current.find(
        (item) => item.operationId === operationId,
      );
      if (!pending) throw new Error("Pending operation is unavailable");
      if (
        pending.operationKind === "candidate_create" ||
        pending.operationKind === "content_open"
      ) {
        const receipt = await getMaterialCandidateOperation(operationId);
        if (
          receipt.operation_id !== operationId ||
          receipt.operation_kind !== pending.operationKind
        )
          throw new Error("Candidate operation receipt mismatch");
      } else {
        const receipt = await getMaterialBuildOperation(operationId);
        if (
          receipt.operation_id !== operationId ||
          receipt.operation_kind !== pending.operationKind
        )
          throw new Error("Material build operation receipt mismatch");
        if (pending.operationKind === "batch_archive") {
          const archive = await getMaterialBatchArchive(operationId);
          if (archive.operation_id !== operationId)
            throw new Error("Archive receipt mismatch");
          setArchiveResult(archive);
        }
      }
      if (!confirmCandidateOperation(operationId, pending.operationKind))
        throw new Error("Candidate operation journal cleanup failed");
      if (
        pending.operationKind === "review_decision" &&
        selected &&
        candidateComponentId
      )
        await loadReviewDecisions(selected.id, candidateComponentId);
    } catch {
      markCandidateOperationUnresolved(operationId);
    } finally {
      setCandidateReceiptLoadingId(null);
    }
  }

  function clearCandidateWorkspace() {
    candidateEpoch.current += 1;
    setCandidateComponentId(null);
    setCandidateList(null);
    setCandidateReviewDecisions({});
    setReviewProjects([]);
    setReviewProjectId("");
    setReviewProjectComponents([]);
    setReviewTargetComponentId("");
    setReviewReason("");
    setArchiveResult(null);
    setCandidateError(null);
    setCandidateNotice(null);
    setCandidateEditorOpen(false);
    setCandidateRowsText("");
    setCandidateBindingsText("");
    setCandidatePurpose("");
    setCandidateRetention("");
    setCandidatePersistConfirmed(false);
    setCandidateWriteUnknown(false);
    setCandidateSaving(false);
    setCandidateLoading(false);
    setCandidatePlaintext(null);
    setCandidateContentOpen(false);
    setCandidateContentLoading(false);
  }

  function clearCandidateEditor() {
    candidateEpoch.current += 1;
    setCandidateEditorOpen(false);
    setCandidateRowsText("");
    setCandidateBindingsText("");
    setCandidatePurpose("");
    setCandidateRetention("");
    setCandidatePersistConfirmed(false);
    setCandidateWriteUnknown(false);
    setCandidateSaving(false);
  }

  function clearCandidateContent() {
    candidateEpoch.current += 1;
    setCandidatePlaintext(null);
    setCandidateContentOpen(false);
    setCandidateContentLoading(false);
  }

  function clearPreview() {
    previewEpoch.current += 1;
    setPreviewArtifact(null);
    setPreviewResult(null);
    setPreviewReceipt(null);
    setPreviewLoading(false);
    setPreviewError(null);
  }

  async function openBatch(batchId: string) {
    const epoch = ++requestEpoch.current;
    clearPreview();
    clearCandidateWorkspace();
    setSelected(null);
    setLoadingDetail(true);
    setError(null);
    try {
      const detail = await getMaterialBatch(batchId);
      if (epoch === requestEpoch.current) setSelected(detail);
    } catch {
      if (epoch === requestEpoch.current) {
        setError(
          zh
            ? "无法加载该批次详情。请检查权限后重试。"
            : "Could not load this batch. Check access and retry.",
        );
      }
    } finally {
      if (epoch === requestEpoch.current) setLoadingDetail(false);
    }
  }

  async function openParsedContent() {
    if (!selected || !previewArtifact || previewLoading) return;
    const batchId = selected.id;
    const artifactId = previewArtifact.id;
    const epoch = ++previewEpoch.current;
    const operationId = crypto.randomUUID();
    setPreviewLoading(true);
    setPreviewError(null);
    try {
      const result = await previewMaterialAttachment(
        batchId,
        artifactId,
        operationId,
      );
      if (epoch === previewEpoch.current) setPreviewResult(result);
    } catch {
      if (epoch !== previewEpoch.current) return;
      try {
        const receipt = await getMaterialPreviewReceipt(operationId);
        if (epoch === previewEpoch.current) setPreviewReceipt(receipt);
      } catch {
        if (epoch === previewEpoch.current) {
          setPreviewError(
            zh
              ? "操作结果尚未确认。为避免重复解析，请稍后手动查看回执。"
              : "The operation outcome is unconfirmed. To avoid repeating the parse, check its receipt manually later.",
          );
        }
      }
    } finally {
      if (epoch === previewEpoch.current) setPreviewLoading(false);
    }
  }

  async function loadCandidates(componentId: string): Promise<boolean> {
    if (!selected) return false;
    const epoch = ++candidateEpoch.current;
    setCandidateComponentId(componentId);
    setCandidateList(null);
    setCandidateError(null);
    setCandidateNotice(null);
    setCandidateLoading(true);
    let loaded = false;
    try {
      const [result, projectList] = await Promise.all([
        listMaterialCandidates(selected.id, componentId),
        evaluationApi<{ projects: Array<{ id: string; name: string }> }>(
          "evaluation/projects",
          undefined,
          "GET",
          262144,
        ),
      ]);
      if (epoch === candidateEpoch.current) {
        setCandidateList(result);
        setReviewProjects(projectList.projects);
        const decisionEntries = await Promise.all(
          selected.components.map(
            async (component) =>
              [
                component.component_id,
                await listCandidateReviewDecisions(
                  selected.id,
                  component.component_id,
                ),
              ] as const,
          ),
        );
        if (epoch !== candidateEpoch.current) return false;
        setCandidateReviewDecisions(
          Object.fromEntries(
            decisionEntries.map(([id, value]) => [id, value.decisions]),
          ),
        );
        loaded = true;
      }
    } catch {
      if (epoch === candidateEpoch.current)
        setCandidateError(
          zh ? "无法加载候选元数据。" : "Could not load candidate metadata.",
        );
    } finally {
      if (epoch === candidateEpoch.current) setCandidateLoading(false);
    }
    return loaded && epoch === candidateEpoch.current;
  }

  async function loadReviewDecisions(batchId: string, componentId: string) {
    const result = await listCandidateReviewDecisions(batchId, componentId);
    setCandidateReviewDecisions((current) => ({
      ...current,
      [componentId]: result.decisions,
    }));
    return result.decisions;
  }

  async function chooseReviewProject(projectId: string) {
    setReviewProjectId(projectId);
    setReviewProjectComponents([]);
    setReviewTargetComponentId("");
    if (!projectId) return;
    try {
      const result = await evaluationApi<{
        components: Array<{ id: string; name_at_link: string; kind: string }>;
      }>(
        `evaluation/projects/${encodeURIComponent(projectId)}/components`,
        undefined,
        "GET",
        262144,
      );
      setReviewProjectComponents(result.components);
      const materialComponent = selected?.components.find(
        (item) => item.component_id === candidateComponentId,
      );
      const compatible = result.components.find(
        (item) => item.kind === materialComponent?.kind,
      );
      setReviewTargetComponentId(compatible?.id ?? "");
    } catch {
      setCandidateError(
        zh
          ? "无法加载目标项目组件映射。"
          : "Could not load target project component mapping.",
      );
    }
  }

  async function submitReviewDecision(
    decision: "approved" | "rejected" | "changes_requested" | "excluded",
  ) {
    if (
      !selected ||
      !candidateComponentId ||
      reviewBusy ||
      !candidatePendingStorageReady ||
      !reviewReason.trim()
    )
      return;
    const component = selected.components.find(
      (item) => item.component_id === candidateComponentId,
    );
    const decisions = candidateReviewDecisions[candidateComponentId] ?? [];
    const latest = decisions.at(-1);
    const candidate = candidateList?.input.at(-1);
    if (
      decision !== "excluded" &&
      (!candidate ||
        (candidate.quality.status === "blocked" && decision === "approved") ||
        !reviewProjectId ||
        !reviewTargetComponentId)
    ) {
      setCandidateError(
        zh
          ? "审核必须绑定输入候选和现存项目组件；受阻候选不能批准。"
          : "Review must bind an input candidate and existing project component; blocked candidates cannot be approved.",
      );
      return;
    }
    if (
      decision === "excluded" &&
      !window.confirm(
        zh
          ? `明确排除组件 ${component?.name ?? candidateComponentId}？该组件仍保留在批次分母中。`
          : `Explicitly exclude ${component?.name ?? candidateComponentId}? It remains in the frozen batch denominator.`,
      )
    )
      return;
    const operationId = crypto.randomUUID();
    setReviewBusy(true);
    setCandidateError(null);
    try {
      rememberCandidateOperation(operationId, "review_decision");
      const result = await createCandidateReviewDecision(
        selected.id,
        candidateComponentId,
        {
          expected_previous_revision: latest?.revision ?? 0,
          decision,
          candidate_revision_id:
            decision === "excluded" ? null : candidate!.revision_id,
          candidate_revision:
            decision === "excluded" ? null : candidate!.revision,
          candidate_hash:
            decision === "excluded" ? null : candidate!.content_sha256,
          quality_report_hash:
            decision === "excluded" ? null : candidate!.quality.report_sha256,
          project_id: decision === "excluded" ? null : reviewProjectId || null,
          project_component_id:
            decision === "excluded" ? null : reviewTargetComponentId || null,
          reason: reviewReason.trim(),
        },
        operationId,
      );
      if (result.operation_id !== operationId || result.decision !== decision)
        throw new Error("Review decision response mismatch");
      if (!confirmCandidateOperation(operationId, "review_decision"))
        throw new Error(
          "Review decision saved; reconcile its original operation ID",
        );
      await loadReviewDecisions(selected.id, candidateComponentId);
      setReviewReason("");
      setCandidateNotice(
        zh
          ? "审核决定已追加；候选和既有决定未被覆盖。"
          : "Review decision appended; candidate and earlier decisions were not overwritten.",
      );
    } catch (error) {
      markCandidateOperationUnresolved(operationId);
      setCandidateError(
        error instanceof Error
          ? error.message
          : zh
            ? "审核结果未知。只查询原操作 ID，不要重发。"
            : "Review result unknown. Reconcile only the original operation ID; do not resend.",
      );
    } finally {
      setReviewBusy(false);
    }
  }

  async function archiveReviewedBatch() {
    if (
      !selected ||
      !reviewProjectId ||
      archiveBusy ||
      !candidatePendingStorageReady
    )
      return;
    const decisions = selected.components.map((component) =>
      candidateReviewDecisions[component.component_id]?.at(-1),
    );
    if (
      decisions.some(
        (decision) =>
          !decision || !["approved", "excluded"].includes(decision.decision),
      )
    ) {
      setCandidateError(
        zh
          ? "每个清单组件都必须有最新的明确批准或排除决定。"
          : "Every manifest component needs a current explicit approval or exclusion decision.",
      );
      return;
    }
    if (
      decisions.some(
        (decision) =>
          decision?.decision === "approved" &&
          decision.project_id !== reviewProjectId,
      )
    ) {
      setCandidateError(
        zh
          ? "所有批准的组件必须绑定同一个目标项目。"
          : "All approved components must be mapped to the same target project.",
      );
      return;
    }
    if (
      !window.confirm(
        zh
          ? "归档会创建新草稿数据集；不会冻结、创建计划或运行，参考候选不会复制。是否继续？"
          : "Archive creates new draft datasets only; it will not freeze, create plans, or run evaluation, and reference candidates are not copied. Continue?",
      )
    )
      return;
    const operationId = crypto.randomUUID();
    setArchiveBusy(true);
    setCandidateError(null);
    try {
      rememberCandidateOperation(operationId, "batch_archive");
      const result = await archiveMaterialBatch(
        selected.id,
        reviewProjectId,
        archivePurpose,
        operationId,
      );
      if (
        result.operation_id !== operationId ||
        result.manifest_component_count !== selected.component_count
      )
        throw new Error("Archive response mismatch");
      if (!confirmCandidateOperation(operationId, "batch_archive"))
        throw new Error("Archive completed; reconcile its original receipt");
      setArchiveResult(result);
      const refreshed = await getMaterialBatch(selected.id);
      setSelected(refreshed);
      setCandidateNotice(
        zh
          ? "已归档为草稿数据集。请在评测计划面板单独创建 DAT-02 输入快照。"
          : "Archived as draft datasets. Create the DAT-02 input snapshot separately from the evaluation-plan panel.",
      );
    } catch (error) {
      markCandidateOperationUnresolved(operationId);
      setCandidateError(
        error instanceof Error
          ? error.message
          : zh
            ? "归档结果未知。仅查询原操作 ID。"
            : "Archive result unknown. Reconcile only the original operation ID.",
      );
    } finally {
      setArchiveBusy(false);
    }
  }

  async function saveCandidate() {
    if (
      !selected ||
      !candidateComponentId ||
      !candidatePersistConfirmed ||
      candidateSaving ||
      candidateWriteUnknown
    )
      return;
    const epoch = ++candidateEpoch.current;
    setCandidateSaving(true);
    setCandidateError(null);
    setCandidateNotice(null);
    try {
      const rows = JSON.parse(candidateRowsText) as unknown[];
      const sourceBindings = JSON.parse(candidateBindingsText) as unknown[];
      if (
        !Array.isArray(rows) ||
        !rows.length ||
        !Array.isArray(sourceBindings) ||
        !sourceBindings.length
      )
        throw new Error("invalid-form");
      const previous = candidateList?.[candidateKind] ?? [];
      const latest = previous.at(-1);
      const payload: MaterialCandidateCreate = {
        candidate_kind: candidateKind,
        persist_content: true,
        authorization_basis: candidateAuthorization,
        purpose: candidatePurpose.trim(),
        sensitivity: candidateSensitivity,
        retention_until: candidateRetention,
        expected_previous_revision: latest?.revision ?? 0,
        source_bindings:
          sourceBindings as MaterialCandidateCreate["source_bindings"],
        ...(candidateKind === "input"
          ? {
              input_rows: rows as NonNullable<
                MaterialCandidateCreate["input_rows"]
              >,
            }
          : {
              input_revision_id: candidateList?.input.at(-1)?.revision_id,
              input_revision_hash: candidateList?.input.at(-1)?.content_sha256,
              reference_rows: rows as NonNullable<
                MaterialCandidateCreate["reference_rows"]
              >,
            }),
      };
      if (!actor || !candidatePendingStorageReady)
        throw new Error("candidate-operation-storage-unavailable");
      const operationId = crypto.randomUUID();
      try {
        rememberCandidateOperation(operationId, "candidate_create");
      } catch {
        setCandidatePendingStorageReady(false);
        setCandidatePendingStorageError(true);
        setCandidateError(
          zh
            ? "无法在本机安全保存原操作 ID；未发送候选写入。请检查浏览器存储并刷新后重试。"
            : "Could not durably save the original operation ID; the candidate write was not sent. Check browser storage before retrying.",
        );
        return;
      }
      const created = await createMaterialCandidate(
        selected.id,
        candidateComponentId,
        payload,
        operationId,
      );
      if (!confirmCandidateOperation(operationId, "candidate_create")) return;
      if (epoch !== candidateEpoch.current) return;
      const savedBatchId = selected.id;
      const savedComponentId = candidateComponentId;
      clearCandidateEditor();
      const candidatesReloaded = await loadCandidates(savedComponentId);
      if (
        !candidatesReloaded ||
        selected?.id !== savedBatchId ||
        candidateComponentId !== savedComponentId
      )
        return;
      setCandidateNotice(
        zh
          ? `候选已保存；规则检查${
              created.quality.status === "pass"
                ? "通过"
                : created.quality.status === "warning"
                  ? "有警告"
                  : "受阻"
            }；待人工审核。`
          : `Candidate saved; rule check ${created.quality.status}; pending review.`,
      );
    } catch (error) {
      if (error instanceof MaterialCandidateWriteRejected) {
        let existingReceipt: Awaited<
          ReturnType<typeof getMaterialCandidateOperation>
        > | null = null;
        if (error.status === 409) {
          try {
            const receipt = await getMaterialCandidateOperation(
              error.operationId,
            );
            if (
              receipt.operation_id !== error.operationId ||
              receipt.operation_kind !== "candidate_create"
            )
              throw new Error("Candidate operation receipt mismatch");
            existingReceipt = receipt;
          } catch (lookupError) {
            if (
              !(
                lookupError instanceof EvaluationApiHttpError &&
                lookupError.status === 404
              )
            ) {
              markCandidateOperationUnresolved(error.operationId);
              if (epoch === candidateEpoch.current) {
                setCandidateWriteUnknown(true);
                setCandidateError(
                  zh
                    ? "候选请求发生冲突；原操作回执暂不可核实，已保留 ID 和编辑内容。"
                    : "Candidate request conflicted; the original operation receipt could not be confirmed. Its ID and editor content are retained.",
                );
              }
              return;
            }
          }
        }
        if (existingReceipt) {
          if (
            !confirmCandidateOperation(error.operationId, "candidate_create")
          ) {
            if (epoch === candidateEpoch.current)
              setCandidateWriteUnknown(true);
            return;
          }
          if (epoch === candidateEpoch.current) {
            const componentId = candidateComponentId;
            clearCandidateEditor();
            if (await loadCandidates(componentId))
              setCandidateNotice(
                (zh
                  ? "已通过原操作 ID 找到回执："
                  : "Receipt found for the original operation ID: ") +
                  existingReceipt.operation_id,
              );
          }
        } else {
          const cleared = confirmCandidateOperation(
            error.operationId,
            "candidate_create",
          );
          if (epoch === candidateEpoch.current) {
            setCandidateError(
              cleared
                ? zh
                  ? `候选请求被拒绝（HTTP ${error.status}）；正文保留，可修正后重新提交。`
                  : `Candidate request was rejected (HTTP ${error.status}); the editor content is retained for correction.`
                : zh
                  ? `候选请求被拒绝（HTTP ${error.status}），但本地回执记录仍保留；请先核对原操作 ID。`
                  : `Candidate request was rejected (HTTP ${error.status}), but its local receipt record remains; reconcile the original operation ID first.`,
            );
            if (!cleared) setCandidateWriteUnknown(true);
          }
        }
      } else if (error instanceof MaterialCandidateWriteUnknown) {
        if (epoch === candidateEpoch.current) {
          setCandidateRowsText("");
          setCandidateBindingsText("");
        }
        try {
          const receipt = await getMaterialCandidateOperation(
            error.operationId,
          );
          if (
            receipt.operation_id !== error.operationId ||
            receipt.operation_kind !== "candidate_create"
          )
            throw new Error("Candidate operation receipt mismatch");
          if (!confirmCandidateOperation(error.operationId, "candidate_create"))
            throw new Error("Candidate operation journal cleanup failed");
          if (epoch === candidateEpoch.current) {
            const componentId = candidateComponentId;
            const notice =
              (zh
                ? "已通过原操作 ID 找到回执："
                : "Receipt found for the original operation ID: ") +
              receipt.operation_id;
            clearCandidateEditor();
            if (await loadCandidates(componentId)) setCandidateNotice(notice);
          }
        } catch {
          markCandidateOperationUnresolved(error.operationId);
          if (epoch === candidateEpoch.current) {
            setCandidateWriteUnknown(true);
            setCandidateError(
              zh
                ? "写入结果未知。已保留原操作 ID；请使用页面级回执检查。不会重放写入。"
                : "Write outcome unknown. The original operation ID is retained for page-level receipt lookup. No write was replayed.",
            );
          }
        }
      } else if (epoch === candidateEpoch.current) {
        setCandidateRowsText("");
        setCandidateBindingsText("");
        setCandidateError(
          error instanceof Error && error.message === "invalid-form"
            ? zh
              ? "请提供有效的行 JSON 和来源绑定 JSON。"
              : "Enter valid row JSON and source-binding JSON."
            : error instanceof Error &&
                error.message === "candidate-operation-storage-unavailable"
              ? zh
                ? "本地待核对记录不可用；未发送候选写入。"
                : "Local receipt storage is unavailable; the candidate write was not sent."
              : zh
                ? "候选未能确认保存；正文已清除。"
                : "Candidate could not be confirmed; plaintext was cleared.",
        );
      }
    } finally {
      if (epoch === candidateEpoch.current) setCandidateSaving(false);
    }
  }

  async function openCandidateContent(candidate: MaterialCandidateMetadata) {
    if (candidateContentLoading) return;
    const epoch = ++candidateEpoch.current;
    if (!actor || !candidatePendingStorageReady) {
      setCandidateError(
        zh
          ? "本地待核对记录不可用；未打开候选正文。"
          : "Local receipt storage is unavailable; candidate content was not opened.",
      );
      return;
    }
    const operationId = crypto.randomUUID();
    try {
      rememberCandidateOperation(operationId, "content_open");
    } catch {
      setCandidatePendingStorageReady(false);
      setCandidatePendingStorageError(true);
      setCandidateError(
        zh
          ? "无法在本机安全保存原操作 ID；未发送正文打开请求。请检查浏览器存储并刷新后重试。"
          : "Could not durably save the original operation ID; the content-open request was not sent.",
      );
      return;
    }
    setCandidateContentLoading(true);
    setCandidateContentOpen(true);
    setCandidatePlaintext(null);
    setCandidateError(null);
    try {
      const content = await getMaterialCandidateContent(
        candidate.revision_id,
        operationId,
      );
      if (content.operation_id !== operationId)
        throw new Error("Candidate content operation ID mismatch");
      if (!confirmCandidateOperation(operationId, "content_open"))
        throw new Error("Candidate operation journal cleanup failed");
      if (epoch === candidateEpoch.current) setCandidatePlaintext(content);
      else {
        content.rows.forEach((row) => {
          if ("input" in row) row.input = "";
          if ("expected" in row) row.expected = "";
          row.source_ref = "";
        });
        content.source_locator_manifest.bindings.length = 0;
      }
    } catch {
      try {
        const receipt = await getMaterialCandidateOperation(operationId);
        if (
          receipt.operation_id !== operationId ||
          receipt.operation_kind !== "content_open"
        )
          throw new Error("Candidate operation receipt mismatch");
        if (!confirmCandidateOperation(operationId, "content_open"))
          throw new Error("Candidate operation journal cleanup failed");
        if (epoch === candidateEpoch.current)
          setCandidateNotice(
            (zh
              ? "正文访问已消耗；仅找到元数据回执："
              : "Content access was consumed; metadata-only receipt found: ") +
              receipt.operation_id,
          );
      } catch {
        markCandidateOperationUnresolved(operationId);
        if (epoch === candidateEpoch.current)
          setCandidateError(
            zh
              ? "正文访问结果未知；原操作 ID 已保留在页面级回执检查中，正文不会重放。"
              : "Content-open outcome unknown; the original operation ID is retained for page-level receipt lookup. Plaintext will not be replayed.",
          );
      }
    } finally {
      if (epoch === candidateEpoch.current) setCandidateContentLoading(false);
    }
  }

  return (
    <WorkspaceContainer>
      <WorkspaceHeader>
        <h1 className="text-lg font-semibold">
          {zh ? "材料批次" : "Material batches"}
        </h1>
      </WorkspaceHeader>
      <WorkspaceBody className="overflow-y-auto">
        <main className="mx-auto w-full max-w-7xl space-y-5 p-4 md:p-8">
          <header className="flex flex-wrap items-end justify-between gap-3 border-b pb-4">
            <div>
              <h2 className="text-xl font-semibold">
                {zh ? "材料批次" : "Material batches"}
              </h2>
              <p className="text-muted-foreground mt-1 text-sm">
                {zh
                  ? "浏览清单组件、附件状态与授权元数据。"
                  : "Browse component manifests, attachment status and authorization metadata."}
              </p>
            </div>
            <button
              className="hover:bg-muted rounded border px-3 py-2 text-sm disabled:opacity-50"
              disabled={loadingList}
              onClick={() => void loadBatches()}
              type="button"
            >
              {loadingList
                ? zh
                  ? "加载中…"
                  : "Loading…"
                : zh
                  ? "刷新"
                  : "Refresh"}
            </button>
          </header>

          {candidatePendingStorageError && (
            <p role="alert" className="text-destructive text-sm">
              {zh
                ? "待核对操作 ID 的本地存储不可用。恢复前不会发送候选写入或打开正文请求。"
                : "Local storage for pending operation IDs is unavailable. Candidate writes and content-open requests stay disabled until it is restored."}
            </p>
          )}

          {error && (
            <p role="alert" className="text-destructive text-sm">
              {error}
            </p>
          )}

          {pendingCandidateOperations.some(
            (operation) => operation.needsReconciliation,
          ) && (
            <section
              role="alert"
              aria-label={
                zh
                  ? "候选写入回执待核对"
                  : "Candidate operation receipts need reconciliation"
              }
              className="space-y-2 rounded border border-amber-600 p-3 text-sm"
            >
              <p>
                {zh
                  ? "候选操作结果未知。不会自动重试或重放写入；请按原操作 ID 只读查询回执。"
                  : "A candidate operation outcome is unknown. No write is retried or replayed; check its receipt using the original operation ID."}
              </p>
              {pendingCandidateOperations
                .filter((operation) => operation.needsReconciliation)
                .map((operation) => (
                  <div
                    key={operation.operationId}
                    className="flex flex-wrap items-center gap-2"
                  >
                    <code className="break-all">{operation.operationId}</code>
                    <button
                      className="rounded border px-2 py-1 disabled:opacity-50"
                      disabled={candidateReceiptLoadingId !== null}
                      onClick={() =>
                        void reconcilePendingCandidateOperation(
                          operation.operationId,
                        )
                      }
                      type="button"
                    >
                      {candidateReceiptLoadingId === operation.operationId
                        ? zh
                          ? "查询中…"
                          : "Checking…"
                        : zh
                          ? "检查原操作回执"
                          : "Check original operation receipt"}
                    </button>
                  </div>
                ))}
            </section>
          )}

          <section aria-label={zh ? "材料批次列表" : "Material batch list"}>
            {loadingList && batches.length === 0 ? (
              <p role="status" className="text-muted-foreground py-8 text-sm">
                {zh ? "正在加载批次…" : "Loading batches…"}
              </p>
            ) : batches.length === 0 ? (
              <p className="text-muted-foreground border-y py-8 text-sm">
                {zh ? "暂无材料批次。" : "No material batches yet."}
              </p>
            ) : (
              <div className="overflow-x-auto border-y">
                <table className="w-full min-w-[640px] text-left text-sm">
                  <thead className="text-muted-foreground border-b text-xs">
                    <tr>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "批次" : "Batch"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "状态" : "Status"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "组件数" : "Components"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "更新时间" : "Updated"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        <span className="sr-only">
                          {zh ? "操作" : "Actions"}
                        </span>
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {batches.map((batch) => (
                      <tr key={batch.id}>
                        <td className="px-3 py-3 font-medium">{batch.name}</td>
                        <td className="px-3 py-3">{batch.status}</td>
                        <td className="px-3 py-3">{batch.component_count}</td>
                        <td className="px-3 py-3">
                          {formatDate(batch.updated_at, locale)}
                        </td>
                        <td className="px-3 py-3 text-right">
                          <button
                            aria-label={`${zh ? "打开批次" : "Open batch"} ${batch.name}`}
                            className="hover:bg-muted rounded border px-3 py-1.5 text-sm"
                            onClick={() => void openBatch(batch.id)}
                            type="button"
                          >
                            {zh ? "查看" : "View"}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {loadingDetail && (
            <p role="status" className="text-muted-foreground py-4 text-sm">
              {zh ? "正在加载批次详情…" : "Loading batch details…"}
            </p>
          )}
          {selected && (
            <section
              aria-labelledby="batch-detail-heading"
              className="space-y-5 border-t pt-5"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2
                    id="batch-detail-heading"
                    className="text-lg font-semibold"
                  >
                    {selected.name}
                  </h2>
                  <p className="text-muted-foreground mt-1 text-sm">
                    {selected.status} · {selected.component_count}{" "}
                    {zh ? "个组件" : "components"} · {zh ? "更新于" : "Updated"}{" "}
                    {formatDate(selected.updated_at, locale)}
                  </p>
                </div>
                <p className="text-muted-foreground text-sm">
                  {zh ? "清单分母固定" : "Frozen denominator"}:{" "}
                  {selected.components.length} / {selected.component_count}
                </p>
              </div>

              <div className="overflow-x-auto border-y">
                <table className="w-full min-w-[720px] text-left text-sm">
                  <caption className="px-3 py-2 text-left font-medium">
                    {zh ? "组件清单" : "Component manifest"}
                  </caption>
                  <thead className="text-muted-foreground border-y text-xs">
                    <tr>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "组件" : "Component"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "类型" : "Kind"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "用途" : "Purpose"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "状态" : "Status"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "附件数" : "Attachments"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "候选" : "Candidates"}
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {selected.components.map((component) => (
                      <tr key={component.component_id}>
                        <td className="px-3 py-3 font-medium">
                          {component.name}
                        </td>
                        <td className="px-3 py-3">{component.kind}</td>
                        <td className="px-3 py-3">{component.purpose}</td>
                        <td className="px-3 py-3">
                          {component.status}
                          {component.reason ? ` · ${component.reason}` : ""}
                        </td>
                        <td className="px-3 py-3">
                          {component.artifact_ids.length}
                        </td>
                        <td className="px-3 py-3">
                          <button
                            className="hover:bg-muted rounded border px-2.5 py-1.5 text-sm"
                            onClick={() =>
                              void loadCandidates(component.component_id)
                            }
                            type="button"
                          >
                            {zh ? "加载候选" : "Load candidates"}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {candidateComponentId && (
                <section
                  aria-labelledby="candidate-workspace-heading"
                  className="space-y-4 rounded border p-4"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h3
                        id="candidate-workspace-heading"
                        className="font-semibold"
                      >
                        {zh ? "候选与规则质量" : "Candidates and rule quality"}
                      </h3>
                      <p className="text-muted-foreground mt-1 text-sm">
                        {zh
                          ? "规则检查不是批准，也不代表评测 PASS。参考候选可以缺省。"
                          : "Rule checks are not approval and never imply evaluation PASS. A reference candidate may be absent."}
                      </p>
                    </div>
                    <button
                      className="hover:bg-muted rounded border px-3 py-1.5 text-sm"
                      onClick={() => {
                        clearCandidateEditor();
                        clearCandidateContent();
                        setCandidateComponentId(null);
                        setCandidateList(null);
                        setCandidateNotice(null);
                        setCandidateError(null);
                      }}
                      type="button"
                    >
                      {zh
                        ? "关闭候选面板并清除正文"
                        : "Close candidate panel and clear plaintext"}
                    </button>
                  </div>
                  {candidateLoading && (
                    <p role="status" className="text-muted-foreground text-sm">
                      {zh
                        ? "正在加载候选元数据…"
                        : "Loading candidate metadata…"}
                    </p>
                  )}
                  {candidateError && (
                    <p role="alert" className="text-destructive text-sm">
                      {candidateError}
                    </p>
                  )}
                  {candidateNotice && (
                    <p role="status" className="text-sm">
                      {candidateNotice}
                    </p>
                  )}
                  {candidateList &&
                    (["input", "reference"] as const).map((kind) => {
                      const items = candidateList[kind];
                      const title =
                        kind === "input"
                          ? zh
                            ? "输入修订"
                            : "Input revisions"
                          : zh
                            ? "参考答案修订"
                            : "Reference revisions";
                      return (
                        <section
                          key={kind}
                          aria-label={title}
                          className="space-y-2 border-t pt-3"
                        >
                          <h4 className="font-medium">{title}</h4>
                          {items.length === 0 ? (
                            <p className="text-muted-foreground text-sm">
                              {kind === "reference"
                                ? zh
                                  ? "暂无参考候选（可选）；这不表示评测 PASS。"
                                  : "No reference candidate (optional); this does not mean evaluation PASS."
                                : zh
                                  ? "暂无输入候选。"
                                  : "No input candidate yet."}
                            </p>
                          ) : (
                            items.map((item) => (
                              <article
                                key={item.revision_id}
                                className="flex flex-wrap items-start justify-between gap-3 rounded border p-3 text-sm"
                              >
                                <div className="space-y-1">
                                  <p className="font-medium">
                                    {kind === "input"
                                      ? zh
                                        ? "输入"
                                        : "Input"
                                      : zh
                                        ? "参考答案"
                                        : "Reference answer"}{" "}
                                    · r{item.revision}
                                  </p>
                                  <p className="text-muted-foreground">
                                    {zh ? "来源清单" : "Source manifest"}:{" "}
                                    <code>{item.source_manifest_sha256}</code>
                                  </p>
                                  <p>
                                    {item.quality.status === "pass"
                                      ? zh
                                        ? "规则检查通过 / 待审核"
                                        : "Rule check passed / pending review"
                                      : item.quality.status === "warning"
                                        ? zh
                                          ? "规则检查有警告 / 待审核"
                                          : "Rule check warning / pending review"
                                        : zh
                                          ? "规则检查受阻 / 待审核"
                                          : "Rule check blocked / pending review"}
                                  </p>
                                  {item.quality.issues.length > 0 && (
                                    <p className="text-muted-foreground">
                                      {zh ? "问题代码" : "Issue codes"}:{" "}
                                      {item.quality.issues
                                        .map((issue) => issue.code)
                                        .join(", ")}
                                    </p>
                                  )}
                                  {item.linked_input_revision_id && (
                                    <p>
                                      {zh
                                        ? "关联输入修订"
                                        : "Linked input revision"}
                                      : r
                                      {candidateList.input.find(
                                        (input) =>
                                          input.revision_id ===
                                          item.linked_input_revision_id,
                                      )?.revision ?? "—"}
                                    </p>
                                  )}
                                </div>
                                <button
                                  className="hover:bg-muted rounded border px-2.5 py-1.5"
                                  onClick={() =>
                                    void openCandidateContent(item)
                                  }
                                  type="button"
                                  disabled={
                                    candidateContentLoading ||
                                    !candidatePendingStorageReady
                                  }
                                >
                                  {zh ? "一次性打开正文" : "Open content once"}
                                </button>
                              </article>
                            ))
                          )}
                        </section>
                      );
                    })}
                  {candidateList && (
                    <div className="flex flex-wrap gap-2 border-t pt-3">
                      <button
                        className="bg-primary text-primary-foreground rounded px-3 py-2 text-sm"
                        onClick={() => {
                          setCandidateKind("input");
                          setCandidateRowsText(
                            '[{"sample_id":"sample-1","input":"","source_ref":""}]',
                          );
                          setCandidateBindingsText(
                            candidateSourceBindingsTemplate(),
                          );
                          setCandidatePurpose("");
                          setCandidateRetention("");
                          setCandidatePersistConfirmed(false);
                          setCandidateError(null);
                          setCandidateEditorOpen(true);
                        }}
                        type="button"
                      >
                        {zh ? "新建输入候选" : "Create input candidate"}
                      </button>
                      <button
                        className="rounded border px-3 py-2 text-sm"
                        disabled={candidateList.input.length === 0}
                        onClick={() => {
                          setCandidateKind("reference");
                          setCandidateRowsText(
                            '[{"sample_id":"sample-1","expected":"","source_ref":""}]',
                          );
                          setCandidateBindingsText(
                            candidateSourceBindingsTemplate(),
                          );
                          setCandidatePurpose("");
                          setCandidateRetention("");
                          setCandidatePersistConfirmed(false);
                          setCandidateError(null);
                          setCandidateEditorOpen(true);
                        }}
                        type="button"
                      >
                        {zh ? "新建参考候选" : "Create reference candidate"}
                      </button>
                    </div>
                  )}
                  <section
                    className="bg-muted/20 space-y-3 rounded border p-3"
                    aria-label={
                      zh ? "人工审核与归档" : "Human review and archive"
                    }
                  >
                    <h4 className="font-semibold">
                      {zh
                        ? "人工确认与项目归档"
                        : "Human review and project archive"}
                    </h4>
                    <p className="text-muted-foreground text-sm">
                      {zh
                        ? "规则通过不等于批准。输入候选批准后只归档为新草稿数据集；参考答案候选仍留在加密候选区，由 DAT-02 单独审核。"
                        : "Rule pass is not approval. Approved input candidates archive only as new draft datasets; reference candidates remain encrypted and are reviewed separately under DAT-02."}
                    </p>
                    <div className="grid gap-3 md:grid-cols-2">
                      <label className="space-y-1 text-sm">
                        <span>
                          {zh
                            ? "目标项目（显式选择）"
                            : "Target project (explicit selection)"}
                        </span>
                        <select
                          className="bg-background w-full rounded border p-2"
                          value={reviewProjectId}
                          onChange={(event) =>
                            void chooseReviewProject(event.target.value)
                          }
                        >
                          <option value="">
                            {zh ? "选择项目" : "Select project"}
                          </option>
                          {reviewProjects.map((project) => (
                            <option key={project.id} value={project.id}>
                              {project.name}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="space-y-1 text-sm">
                        <span>
                          {zh
                            ? "批准候选的项目组件映射"
                            : "Project component mapping for approval"}
                        </span>
                        <select
                          className="bg-background w-full rounded border p-2"
                          value={reviewTargetComponentId}
                          onChange={(event) =>
                            setReviewTargetComponentId(event.target.value)
                          }
                          disabled={!reviewProjectId}
                        >
                          <option value="">
                            {zh ? "显式映射组件" : "Select mapped component"}
                          </option>
                          {reviewProjectComponents.map((component) => (
                            <option key={component.id} value={component.id}>
                              {component.name_at_link} · {component.kind}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                    <label className="block space-y-1 text-sm">
                      <span>
                        {zh
                          ? "审核理由或排除理由"
                          : "Review or exclusion reason"}
                      </span>
                      <textarea
                        className="bg-background min-h-16 w-full rounded border p-2"
                        maxLength={1000}
                        value={reviewReason}
                        onChange={(event) =>
                          setReviewReason(event.target.value)
                        }
                      />
                    </label>
                    <div className="flex flex-wrap gap-2">
                      <button
                        className="rounded border px-3 py-2 text-sm"
                        type="button"
                        disabled={
                          reviewBusy ||
                          candidateSaving ||
                          !candidatePendingStorageReady ||
                          !candidateList?.input.length
                        }
                        onClick={() => void submitReviewDecision("approved")}
                      >
                        {zh
                          ? "明确批准最新输入候选"
                          : "Explicitly approve latest input candidate"}
                      </button>
                      <button
                        className="rounded border px-3 py-2 text-sm"
                        type="button"
                        disabled={
                          reviewBusy ||
                          !candidatePendingStorageReady ||
                          !candidateList?.input.length
                        }
                        onClick={() => void submitReviewDecision("rejected")}
                      >
                        {zh
                          ? "拒绝最新输入候选"
                          : "Reject latest input candidate"}
                      </button>
                      <button
                        className="rounded border px-3 py-2 text-sm"
                        type="button"
                        disabled={
                          reviewBusy ||
                          !candidatePendingStorageReady ||
                          !candidateList?.input.length
                        }
                        onClick={() =>
                          void submitReviewDecision("changes_requested")
                        }
                      >
                        {zh ? "要求修改" : "Request changes"}
                      </button>
                      <button
                        className="rounded border px-3 py-2 text-sm"
                        type="button"
                        disabled={reviewBusy || !candidatePendingStorageReady}
                        onClick={() => void submitReviewDecision("excluded")}
                      >
                        {zh
                          ? "明确排除该清单组件"
                          : "Explicitly exclude this manifest component"}
                      </button>
                    </div>
                    <div className="space-y-1 text-sm">
                      <p className="font-medium">
                        {zh
                          ? "完整清单分母 / 最新决定"
                          : "Full manifest denominator / latest decisions"}
                      </p>
                      {selected.components.map((component) => {
                        const latest =
                          candidateReviewDecisions[component.component_id]?.at(
                            -1,
                          );
                        return (
                          <p
                            key={component.component_id}
                            className="flex flex-wrap items-center gap-2"
                          >
                            <span>
                              {component.name} ({component.component_id})
                            </span>
                            <span>
                              {latest
                                ? `${latest.decision} · r${latest.revision}`
                                : zh
                                  ? "待审核"
                                  : "pending review"}
                            </span>
                            <button
                              className="rounded border px-2 py-1"
                              type="button"
                              onClick={() =>
                                void loadCandidates(component.component_id)
                              }
                            >
                              {zh ? "打开组件审核" : "Open component review"}
                            </button>
                          </p>
                        );
                      })}
                    </div>
                    <div className="flex flex-wrap items-end gap-2 border-t pt-3">
                      <label className="space-y-1 text-sm">
                        <span>
                          {zh ? "新数据集用途" : "New dataset purpose"}
                        </span>
                        <select
                          className="bg-background rounded border p-2"
                          value={archivePurpose}
                          onChange={(event) =>
                            setArchivePurpose(
                              event.target.value as "baseline" | "acceptance",
                            )
                          }
                        >
                          <option value="baseline">baseline</option>
                          <option value="acceptance">acceptance</option>
                        </select>
                      </label>
                      <button
                        className="bg-primary text-primary-foreground rounded px-3 py-2 text-sm"
                        type="button"
                        disabled={
                          archiveBusy ||
                          reviewBusy ||
                          !reviewProjectId ||
                          !candidatePendingStorageReady ||
                          selected.status !== "open"
                        }
                        onClick={() => void archiveReviewedBatch()}
                      >
                        {archiveBusy
                          ? zh
                            ? "正在归档…"
                            : "Archiving…"
                          : zh
                            ? "归档为新草稿数据集"
                            : "Archive as new draft datasets"}
                      </button>
                    </div>
                    {archiveResult?.batch_id === selected.id && (
                      <div className="rounded border p-3 text-sm" role="status">
                        <p>
                          {zh ? "归档回执" : "Archive receipt"}:{" "}
                          {archiveResult.archive_sha256}
                        </p>
                        <p>
                          {zh ? "清单" : "Manifest"}:{" "}
                          {archiveResult.manifest_component_count} ·{" "}
                          {zh ? "纳入" : "included"}:{" "}
                          {archiveResult.included_component_count} ·{" "}
                          {zh ? "明确排除" : "explicitly excluded"}:{" "}
                          {archiveResult.excluded_component_count}
                        </p>
                        <p>
                          {zh
                            ? "未归档的 reference 候选修订"
                            : "Unarchived reference candidate revisions"}
                          : {archiveResult.unarchived_reference_candidate_count}
                        </p>
                        {archiveResult.components
                          .filter((item) => item.dataset_id)
                          .map((item) => (
                            <p key={item.component_id}>
                              {item.component_id}: dataset {item.dataset_id} ·
                              SHA256 {item.dataset_hash}
                            </p>
                          ))}
                        <p>
                          {zh
                            ? "数据集目前为 draft。请在评测计划面板单独创建 v2 输入快照；归档未创建计划或运行，也未冻结数据。"
                            : "Datasets remain draft. Create a v2 input snapshot separately from the evaluation plan panel; archive did not create plans/runs or freeze datasets."}
                        </p>
                      </div>
                    )}
                  </section>
                  {candidateEditorOpen && (
                    <div
                      role="region"
                      className="space-y-3 rounded border p-3"
                      aria-label={zh ? "候选编辑器" : "Candidate editor"}
                    >
                      <h4 className="font-medium">
                        {zh
                          ? "生成/编辑并保存候选"
                          : "Create/edit and save candidate"}{" "}
                        · {candidateKind}
                      </h4>
                      <p className="text-muted-foreground text-sm">
                        {zh
                          ? "输入正文和来源绑定仅在本面板暂存。已解析附件的 SHA-256 与解析器版本会预填；请补充真实 source_locations locator。关闭面板或切批次会清除。"
                          : "Rows and source bindings are held only in this panel. SHA-256 and parser version are prefilled for parsed attachments; supply actual source_locations locators. Closing or switching batches clears them."}
                      </p>
                      <label className="block space-y-1 text-sm">
                        <span>{zh ? "行数据 JSON" : "Rows JSON"}</span>
                        <textarea
                          className="bg-background min-h-32 w-full rounded border p-2 font-mono text-xs"
                          value={candidateRowsText}
                          onChange={(event) =>
                            setCandidateRowsText(event.target.value)
                          }
                        />
                      </label>
                      <label className="block space-y-1 text-sm">
                        <span>
                          {zh
                            ? "来源绑定 JSON（至少一个已解析来源）"
                            : "Source bindings JSON (at least one parsed source)"}
                        </span>
                        <textarea
                          className="bg-background min-h-28 w-full rounded border p-2 font-mono text-xs"
                          placeholder={
                            '[{"artifact_id":"…","artifact_sha256":"…","parser_version":"…","source_locations":[{"page":1}]}]'
                          }
                          value={candidateBindingsText}
                          onChange={(event) =>
                            setCandidateBindingsText(event.target.value)
                          }
                        />
                      </label>
                      <div className="grid gap-3 md:grid-cols-2">
                        <label className="space-y-1 text-sm">
                          <span>{zh ? "用途" : "Purpose"}</span>
                          <input
                            className="bg-background w-full rounded border p-2"
                            value={candidatePurpose}
                            onChange={(event) =>
                              setCandidatePurpose(event.target.value)
                            }
                          />
                        </label>
                        <label className="space-y-1 text-sm">
                          <span>
                            {zh
                              ? "保留至（ISO 日期时间）"
                              : "Retain until (ISO date/time)"}
                          </span>
                          <input
                            className="bg-background w-full rounded border p-2"
                            placeholder="2027-01-01T00:00:00Z"
                            value={candidateRetention}
                            onChange={(event) =>
                              setCandidateRetention(event.target.value)
                            }
                          />
                        </label>
                        <label className="space-y-1 text-sm">
                          <span>{zh ? "授权依据" : "Authorization basis"}</span>
                          <select
                            className="bg-background w-full rounded border p-2"
                            value={candidateAuthorization}
                            onChange={(event) =>
                              setCandidateAuthorization(
                                event.target
                                  .value as MaterialCandidateCreate["authorization_basis"],
                              )
                            }
                          >
                            {[
                              "user_provided",
                              "public_domain",
                              "license",
                              "contract",
                              "explicit_consent",
                            ].map((value) => (
                              <option key={value}>{value}</option>
                            ))}
                          </select>
                        </label>
                        <label className="space-y-1 text-sm">
                          <span>{zh ? "敏感级别" : "Sensitivity"}</span>
                          <select
                            className="bg-background w-full rounded border p-2"
                            value={candidateSensitivity}
                            onChange={(event) =>
                              setCandidateSensitivity(
                                event.target
                                  .value as MaterialCandidateCreate["sensitivity"],
                              )
                            }
                          >
                            {[
                              "public",
                              "internal",
                              "confidential",
                              "restricted",
                            ].map((value) => (
                              <option key={value}>{value}</option>
                            ))}
                          </select>
                        </label>
                      </div>
                      {candidateKind === "reference" && (
                        <p className="text-muted-foreground text-sm">
                          {zh
                            ? "参考候选将绑定最新输入修订及内容哈希。"
                            : "The reference candidate will be bound to the latest input revision and content hash."}
                        </p>
                      )}
                      <label className="flex items-start gap-2 text-sm">
                        <input
                          type="checkbox"
                          checked={candidatePersistConfirmed}
                          onChange={(event) =>
                            setCandidatePersistConfirmed(event.target.checked)
                          }
                        />
                        <span>
                          {zh
                            ? "我确认将此候选正文持久化为新修订。"
                            : "I explicitly confirm persisting this candidate content as a new revision."}
                        </span>
                      </label>
                      <div className="flex gap-2">
                        <button
                          className="bg-primary text-primary-foreground rounded px-3 py-2 text-sm disabled:opacity-50"
                          disabled={
                            !candidatePersistConfirmed ||
                            !candidatePendingStorageReady ||
                            candidateSaving ||
                            candidateWriteUnknown ||
                            !candidatePurpose.trim() ||
                            !candidateRetention.trim()
                          }
                          onClick={() => void saveCandidate()}
                          type="button"
                        >
                          {candidateSaving
                            ? zh
                              ? "保存中…"
                              : "Saving…"
                            : zh
                              ? "确认并保存候选"
                              : "Confirm and save candidate"}
                        </button>
                        <button
                          className="rounded border px-3 py-2 text-sm"
                          onClick={clearCandidateEditor}
                          type="button"
                        >
                          {zh ? "取消并清除正文" : "Cancel and clear plaintext"}
                        </button>
                      </div>
                    </div>
                  )}
                </section>
              )}

              <div className="overflow-x-auto border-y">
                <table className="w-full min-w-[900px] text-left text-sm">
                  <caption className="px-3 py-2 text-left font-medium">
                    {zh ? "附件元数据" : "Attachment metadata"}
                  </caption>
                  <thead className="text-muted-foreground border-y text-xs">
                    <tr>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "文件名" : "File name"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "状态" : "Status"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "用途" : "Purpose"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "敏感级别" : "Sensitivity"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "授权依据" : "Authorization"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "保留至" : "Retained until"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "解析状态" : "Parse status"}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {zh ? "操作" : "Actions"}
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {selected.artifacts.length === 0 ? (
                      <tr>
                        <td
                          className="text-muted-foreground px-3 py-4"
                          colSpan={8}
                        >
                          {zh
                            ? "此批次未声明附件。"
                            : "No attachments declared for this batch."}
                        </td>
                      </tr>
                    ) : (
                      selected.artifacts.map((artifact) => (
                        <tr key={artifact.id}>
                          <td className="px-3 py-3 font-medium">
                            {artifact.file_name}
                          </td>
                          <td className="px-3 py-3">{artifact.status}</td>
                          <td className="px-3 py-3">{artifact.purpose}</td>
                          <td className="px-3 py-3">{artifact.sensitivity}</td>
                          <td className="px-3 py-3">
                            {artifact.authorization_basis}
                          </td>
                          <td className="px-3 py-3">
                            {formatDate(artifact.retention_until, locale)}
                          </td>
                          <td className="px-3 py-3">{artifact.parse_status}</td>
                          <td className="px-3 py-3">
                            <button
                              aria-label={
                                zh ? "预览解析内容" : "Preview parsed content"
                              }
                              className="hover:bg-muted inline-flex items-center gap-2 rounded border px-2.5 py-1.5 text-sm disabled:cursor-not-allowed disabled:opacity-50"
                              disabled={artifact.status !== "uploaded"}
                              onClick={() => {
                                setPreviewResult(null);
                                setPreviewReceipt(null);
                                setPreviewError(null);
                                setPreviewArtifact(artifact);
                              }}
                              type="button"
                            >
                              <Eye aria-hidden="true" className="size-4" />
                              {zh ? "预览正文" : "Preview"}
                            </button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </main>
      </WorkspaceBody>
      <Dialog
        open={candidateContentOpen}
        onOpenChange={(open) => {
          if (!open) clearCandidateContent();
        }}
      >
        <DialogContent className="max-h-[85vh] max-w-3xl overflow-y-auto">
          <DialogHeader>
            <DialogTitle>
              {zh
                ? "候选正文（一次性打开）"
                : "Candidate plaintext (one-shot open)"}
            </DialogTitle>
            <DialogDescription>
              {zh
                ? "正文不会从元数据回执恢复。关闭此窗口、切换批次或卸载页面都会清除正文。"
                : "Plaintext is never recovered from metadata receipts. Closing this dialog, switching batches, or unmounting clears it."}
            </DialogDescription>
          </DialogHeader>
          {candidateContentLoading && (
            <p role="status">
              {zh
                ? "正在一次性读取候选正文…"
                : "Opening candidate content once…"}
            </p>
          )}
          {candidatePlaintext && (
            <div className="space-y-4">
              <section
                aria-label={zh ? "输入修订正文" : "Input revision content"}
              >
                <h4 className="font-medium">
                  {zh ? "输入正文" : "Input content"}
                </h4>
                {candidatePlaintext.candidate_kind === "input" ? (
                  candidatePlaintext.rows.map((row) => (
                    <article className="border-t py-2" key={row.sample_id}>
                      <p className="text-muted-foreground text-xs">
                        {row.sample_id} · {row.source_ref}
                      </p>
                      <pre className="break-words whitespace-pre-wrap">
                        {"input" in row ? row.input : ""}
                      </pre>
                    </article>
                  ))
                ) : (
                  <p className="text-muted-foreground text-sm">
                    {zh
                      ? "此修订无输入正文。"
                      : "No input rows in this revision."}
                  </p>
                )}
              </section>
              <section
                aria-label={
                  zh ? "参考答案修订正文" : "Reference revision content"
                }
              >
                <h4 className="font-medium">
                  {zh ? "参考答案正文" : "Reference content"}
                </h4>
                {candidatePlaintext.candidate_kind === "reference" ? (
                  candidatePlaintext.rows.map((row) => (
                    <article className="border-t py-2" key={row.sample_id}>
                      <p className="text-muted-foreground text-xs">
                        {row.sample_id} · {row.source_ref}
                      </p>
                      <pre className="break-words whitespace-pre-wrap">
                        {"expected" in row ? row.expected : ""}
                      </pre>
                    </article>
                  ))
                ) : (
                  <p className="text-muted-foreground text-sm">
                    {zh
                      ? "此修订无参考正文。"
                      : "No reference rows in this revision."}
                  </p>
                )}
              </section>
              <section aria-label={zh ? "来源 locator" : "Source locators"}>
                <h4 className="font-medium">
                  {zh ? "来源与 locator" : "Sources and locators"}
                </h4>
                {candidatePlaintext.source_locator_manifest.bindings.map(
                  (binding) => (
                    <div
                      className="border-t py-2 text-xs"
                      key={binding.artifact_id}
                    >
                      <p>{binding.artifact_id}</p>
                      <pre className="whitespace-pre-wrap">
                        {JSON.stringify(binding.source_locations, null, 2)}
                      </pre>
                    </div>
                  ),
                )}
              </section>
            </div>
          )}
          <DialogFooter>
            <button
              className="rounded border px-3 py-2 text-sm"
              onClick={clearCandidateContent}
              type="button"
            >
              {zh ? "关闭并清除正文" : "Close and clear content"}
            </button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <Dialog
        open={previewArtifact !== null}
        onOpenChange={(open) => {
          if (!open) clearPreview();
        }}
      >
        <DialogContent className="max-h-[85vh] max-w-3xl overflow-y-auto">
          <DialogHeader>
            <DialogTitle>
              {previewResult
                ? zh
                  ? "解析内容预览"
                  : "Parsed content preview"
                : zh
                  ? "预览解析内容？"
                  : "Preview parsed content?"}
            </DialogTitle>
            <DialogDescription>
              {previewResult
                ? previewArtifact?.file_name
                : zh
                  ? "正文会临时显示在此页面，不写入数据库，也不会发送给模型。关闭此窗口或切换批次后，页面中的正文会清除。"
                  : "Content is shown temporarily in this page. It is not stored in the database or sent to a model. Closing this window or switching batches clears it from the page."}
            </DialogDescription>
          </DialogHeader>

          {previewLoading && (
            <p role="status" className="text-muted-foreground text-sm">
              {zh ? "正在解析附件…" : "Parsing attachment…"}
            </p>
          )}
          {previewError && (
            <p role="alert" className="text-destructive text-sm">
              {previewError}
            </p>
          )}
          {previewReceipt && (
            <section aria-label={zh ? "解析回执" : "Parse receipt"}>
              <p className="text-sm">
                {zh
                  ? "已记录回执：" +
                    previewReceipt.parse_status +
                    "，" +
                    previewReceipt.block_count +
                    " 个内容块。正文不会通过回执重新显示。"
                  : "Receipt recorded: " +
                    previewReceipt.parse_status +
                    ", " +
                    previewReceipt.block_count +
                    " blocks. Content is never replayed from a receipt."}
              </p>
              <p className="text-muted-foreground mt-1 font-mono text-xs break-all">
                {previewReceipt.operation_id}
              </p>
            </section>
          )}
          {previewResult && (
            <section className="space-y-3" aria-live="polite">
              <p className="text-muted-foreground text-xs">
                {previewResult.parse_status} · {previewResult.parser_version} ·{" "}
                {previewResult.blocks.length} {zh ? "个内容块" : "blocks"}
              </p>
              {previewResult.reason && (
                <p role="status" className="text-sm">
                  {previewResult.reason}
                </p>
              )}
              {previewResult.blocks.map((block, index) => (
                <article className="border-t pt-3" key={index}>
                  <p className="text-muted-foreground mb-1 text-xs">
                    {block.source_location}
                  </p>
                  <pre className="bg-muted max-h-64 overflow-auto rounded p-3 text-sm break-words whitespace-pre-wrap">
                    {block.text}
                  </pre>
                </article>
              ))}
            </section>
          )}

          <DialogFooter>
            {previewResult || previewReceipt || previewError ? (
              <button
                className="bg-primary text-primary-foreground inline-flex items-center gap-2 rounded px-3 py-2 text-sm"
                onClick={clearPreview}
                type="button"
              >
                <EyeOff aria-hidden="true" className="size-4" />
                {zh ? "关闭并清除正文" : "Close and clear content"}
              </button>
            ) : (
              <>
                <button
                  className="hover:bg-muted rounded border px-3 py-2 text-sm"
                  disabled={previewLoading}
                  onClick={clearPreview}
                  type="button"
                >
                  {zh ? "取消" : "Cancel"}
                </button>
                <button
                  className="bg-primary text-primary-foreground rounded px-3 py-2 text-sm disabled:opacity-50"
                  disabled={previewLoading}
                  onClick={() => void openParsedContent()}
                  type="button"
                >
                  {previewLoading
                    ? zh
                      ? "处理中…"
                      : "Working…"
                    : zh
                      ? "仅本次打开正文"
                      : "Open content once"}
                </button>
              </>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </WorkspaceContainer>
  );
}

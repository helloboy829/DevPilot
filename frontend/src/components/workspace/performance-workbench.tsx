"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  WorkspaceBody,
  WorkspaceContainer,
  WorkspaceHeader,
} from "@/components/workspace/workspace-container";
import { useAuth } from "@/core/auth/AuthProvider";
import type { ProjectComponent } from "@/core/datasets/registry-types";
import { evaluationApi } from "@/core/evaluation/api";
import {
  createPerformanceRun,
  createPerformanceScenario,
  getPerformanceRun,
  listPerformanceRuns,
  listPerformanceScenarios,
  type PerformanceRun,
  type PerformanceScenario,
  type PerformanceProfile,
} from "@/core/evaluation/performance-results-api";
import type { FrozenPlan } from "@/core/evaluation/plan-types";
import type { ProjectList } from "@/core/evaluation/result-types";
import { listResultProjects } from "@/core/evaluation/results-api";
import { useI18n } from "@/core/i18n/hooks";

const initialProfile: PerformanceProfile = {
  concurrency: 1,
  measured_request_count: 1,
  warmup_request_count: 0,
  duration_limit_seconds: null,
  request_timeout_ms: 10_000,
  max_in_flight: 1,
  wall_time_limit_seconds: 30,
  drain_limit_seconds: 10,
  max_request_bytes: 1_048_576,
  max_response_bytes: 1_048_576,
  max_total_bytes: 2_097_152,
};

const profileFields: Array<{
  key: keyof PerformanceProfile;
  min: number;
  max: number;
}> = [
  { key: "concurrency", min: 1, max: 64 },
  { key: "warmup_request_count", min: 0, max: 1_000 },
  { key: "request_timeout_ms", min: 100, max: 300_000 },
  { key: "max_in_flight", min: 1, max: 64 },
  { key: "wall_time_limit_seconds", min: 1, max: 7_200 },
  { key: "drain_limit_seconds", min: 1, max: 300 },
  { key: "max_request_bytes", min: 1, max: 10_000_000 },
  { key: "max_response_bytes", min: 1, max: 10_000_000 },
  { key: "max_total_bytes", min: 1, max: 1_000_000_000 },
];

const inputStyle = "bg-background w-full rounded-md border px-3 py-2 text-sm";
function parseConcurrencySteps(text: string): number[] | null {
  const parts = text.split(",");
  if (parts.length < 2 || parts.length > 16) return null;
  const steps = parts.map((part) => {
    const value = part.trim();
    return /^\d+$/.test(value) ? Number(value) : Number.NaN;
  });
  if (
    steps.some((step) => !Number.isInteger(step) || step < 1 || step > 64) ||
    steps.some((step, index) => index > 0 && steps[index - 1]! >= step)
  )
    return null;
  return steps;
}

export default function PerformanceWorkbench() {
  const { user } = useAuth();
  return <PerformanceWorkbenchContent key={user?.id ?? "anonymous"} />;
}

function PerformanceWorkbenchContent() {
  const { locale } = useI18n();
  const zh = locale === "zh-CN";
  const t = (en: string, zhText: string) => (zh ? zhText : en);
  const [projects, setProjects] = useState<ProjectList["projects"]>([]);
  const [components, setComponents] = useState<ProjectComponent[]>([]);
  const [plans, setPlans] = useState<FrozenPlan[]>([]);
  const [scenarios, setScenarios] = useState<PerformanceScenario[]>([]);
  const [runRows, setRunRows] = useState<PerformanceRun[]>([]);
  const [runCursor, setRunCursor] = useState<string | null>(null);
  const [runListLoaded, setRunListLoaded] = useState(false);
  const [projectId, setProjectId] = useState("");
  const [componentId, setComponentId] = useState("");
  const [planId, setPlanId] = useState("");
  const [scenario, setScenario] = useState<PerformanceScenario | null>(null);
  const [profile, setProfile] = useState(initialProfile);
  const [matrixStepsText, setMatrixStepsText] = useState("");
  const [matrixRepeatsText, setMatrixRepeatsText] = useState("");
  const [matrixSlotId, setMatrixSlotId] = useState("");
  const [freezeConfirmed, setFreezeConfirmed] = useState(false);
  const [runConfirmed, setRunConfirmed] = useState(false);
  const [scenarioWriteUncertain, setScenarioWriteUncertain] = useState(false);
  const scenarioWriteScope = useRef<{
    projectId: string;
    componentId: string;
  } | null>(null);
  const [createdRun, setCreatedRun] = useState<PerformanceRun | null>(null);
  const [pendingRun, setPendingRun] = useState<{
    projectId: string;
    id: string;
    scenarioId: string;
    scenarioHash: string;
    matrixSlotId: string | null;
  } | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [projectsLoaded, setProjectsLoaded] = useState(false);
  const [componentsLoaded, setComponentsLoaded] = useState(false);
  const [plansLoaded, setPlansLoaded] = useState(false);
  const epoch = useRef(0);
  const alive = useRef(true);
  const lock = useRef(false);

  const selectedPlan = plans.find(
    (plan) =>
      plan.id === planId && plan.definition.limits.mode === "performance",
  );
  const validProfile = Boolean(
    selectedPlan &&
    profile.concurrency >= 1 &&
    profile.concurrency <= 64 &&
    profile.measured_request_count ===
      selectedPlan.definition.limits.request_count &&
    Number.isInteger(profile.warmup_request_count) &&
    profile.warmup_request_count >= 0 &&
    profile.warmup_request_count <= 1_000 &&
    (profile.duration_limit_seconds === null ||
      (Number.isInteger(profile.duration_limit_seconds) &&
        profile.duration_limit_seconds >= 1 &&
        profile.duration_limit_seconds <= 3_600)) &&
    Number.isInteger(profile.request_timeout_ms) &&
    profile.request_timeout_ms >= 100 &&
    profile.request_timeout_ms <= 300_000 &&
    Number.isInteger(profile.max_in_flight) &&
    profile.max_in_flight >= profile.concurrency &&
    profile.max_in_flight <= 64 &&
    Number.isInteger(profile.wall_time_limit_seconds) &&
    profile.wall_time_limit_seconds >= 1 &&
    profile.wall_time_limit_seconds <= 7_200 &&
    Number.isInteger(profile.drain_limit_seconds) &&
    profile.drain_limit_seconds >= 1 &&
    profile.drain_limit_seconds <= 300 &&
    profile.drain_limit_seconds <= profile.wall_time_limit_seconds &&
    profile.request_timeout_ms <= profile.wall_time_limit_seconds * 1_000 &&
    Number.isInteger(profile.max_request_bytes) &&
    profile.max_request_bytes >= 1 &&
    profile.max_request_bytes <= 10_000_000 &&
    Number.isInteger(profile.max_response_bytes) &&
    profile.max_response_bytes >= 1 &&
    profile.max_response_bytes <= 10_000_000 &&
    Number.isInteger(profile.max_total_bytes) &&
    profile.max_total_bytes >=
      profile.max_request_bytes + profile.max_response_bytes &&
    profile.max_total_bytes <= 1_000_000_000,
  );
  const matrixRequested =
    matrixStepsText.trim() !== "" || matrixRepeatsText.trim() !== "";
  const matrixSteps = matrixStepsText.trim()
    ? parseConcurrencySteps(matrixStepsText)
    : [];
  const matrixRepeats = matrixRepeatsText.trim()
    ? Number(matrixRepeatsText)
    : Number.NaN;
  const validMatrix =
    !matrixRequested ||
    (matrixSteps !== null &&
      matrixSteps.length >= 2 &&
      matrixRepeatsText.trim() !== "" &&
      Number.isInteger(matrixRepeats) &&
      matrixRepeats >= 1 &&
      matrixRepeats <= 100 &&
      matrixSteps.every((step) => step <= profile.max_in_flight) &&
      matrixSteps.length *
        matrixRepeats *
        (profile.measured_request_count + profile.warmup_request_count) <=
        100_000 &&
      matrixSteps.length * matrixRepeats * profile.max_total_bytes <=
        1_000_000_000);
  const budgetSlotCount = matrixRequested
    ? (matrixSteps?.length ?? 0) *
      (Number.isInteger(matrixRepeats) ? matrixRepeats : 0)
    : 1;
  const plannedRequestCount =
    (profile.measured_request_count + profile.warmup_request_count) *
    budgetSlotCount;
  const maximumByteBudget = profile.max_total_bytes * budgetSlotCount;
  const peakConcurrency =
    matrixRequested && matrixSteps?.length
      ? matrixSteps[matrixSteps.length - 1]!
      : profile.concurrency;
  const formatCount = (value: number) =>
    new Intl.NumberFormat(locale).format(value);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      epoch.current += 1;
    };
  }, []);

  function clearConfirmations() {
    setFreezeConfirmed(false);
    setRunConfirmed(false);
    setNotice("");
  }

  function scopeChanged() {
    epoch.current += 1;
    lock.current = false;
    setBusy("");
    setError("");
    setNotice("");
    setComponents([]);
    setPlans([]);
    setScenarios([]);
    setRunRows([]);
    setRunCursor(null);
    setRunListLoaded(false);
    setComponentsLoaded(false);
    setPlansLoaded(false);
    setScenarioWriteUncertain(false);
    scenarioWriteScope.current = null;
    setMatrixStepsText("");
    setMatrixRepeatsText("");
    setMatrixSlotId("");
    setComponentId("");
    setPlanId("");
    setScenario(null);
    setProfile(initialProfile);
    setCreatedRun(null);
    clearConfirmations();
  }

  async function runAction(name: string, action: () => Promise<void>) {
    if (lock.current || (scenarioWriteUncertain && name !== "plans")) return;
    lock.current = true;
    const token = epoch.current;
    setBusy(name);
    setError("");
    setNotice("");
    try {
      await action();
    } catch {
      if (alive.current && token === epoch.current) {
        if (name === "freeze") setScenarioWriteUncertain(true);
        setError(
          t(
            "Operation could not be confirmed. Inspect existing records before any new write; no automatic retry was made.",
            "无法确认操作结果。请先检查已有记录；未自动重试写入。",
          ),
        );
      }
    } finally {
      lock.current = false;
      if (alive.current && token === epoch.current) setBusy("");
    }
  }

  function loadProjects() {
    if (scenarioWriteUncertain) return;
    void runAction("projects", async () => {
      const result = await listResultProjects();
      if (!alive.current) return;
      setProjects(result.projects);
      setProjectsLoaded(true);
      scopeChanged();
    });
  }

  function loadRunLedgers(cursor?: string) {
    if (!projectId) return;
    const projectForRead = projectId;
    const scopeEpoch = epoch.current;
    void runAction("runs", async () => {
      const result = await listPerformanceRuns(projectForRead, {
        limit: 50,
        ...(cursor ? { cursor } : {}),
      });
      if (
        !alive.current ||
        scopeEpoch !== epoch.current ||
        projectId !== projectForRead
      )
        return;
      setRunRows((current) => {
        const next = cursor ? [...current, ...result.items] : result.items;
        return Array.from(new Map(next.map((run) => [run.id, run])).values());
      });
      setRunCursor(result.next_cursor);
      setRunListLoaded(true);
    });
  }

  function loadComponents() {
    if (!projectId || scenarioWriteUncertain) return;
    void runAction("components", async () => {
      const result = await evaluationApi<{ components: ProjectComponent[] }>(
        `evaluation/projects/${encodeURIComponent(projectId)}/components`,
      );
      if (!alive.current) return;
      scopeChanged();
      setProjectId((current) => current);
      setComponents(result.components);
      setComponentsLoaded(true);
    });
  }

  function loadPlansAndScenarios() {
    if (!projectId || !componentId) return;
    const projectForRead = projectId;
    const componentForRead = componentId;
    void runAction("plans", async () => {
      const base = `evaluation/projects/${encodeURIComponent(projectForRead)}/components/${encodeURIComponent(componentForRead)}`;
      const [planResult, scenarioResult] = await Promise.all([
        evaluationApi<{ plans: FrozenPlan[] }>(`${base}/plans`),
        listPerformanceScenarios(projectForRead, componentForRead),
      ]);
      if (
        !alive.current ||
        projectId !== projectForRead ||
        componentId !== componentForRead
      )
        return;
      const unresolvedScope = scenarioWriteScope.current;
      if (
        scenarioWriteUncertain &&
        (unresolvedScope?.projectId !== projectForRead ||
          unresolvedScope?.componentId !== componentForRead)
      )
        return;
      setPlans(
        planResult.plans.filter(
          (plan) => plan.scope === "frozen_definition_only",
        ),
      );
      setScenarios(scenarioResult.scenarios);
      setPlanId("");
      setScenario(null);
      setProfile(initialProfile);
      setMatrixStepsText("");
      setMatrixRepeatsText("");
      setMatrixSlotId("");
      setPlansLoaded(true);
      setScenarioWriteUncertain(false);
      scenarioWriteScope.current = null;
      clearConfirmations();
    });
  }

  function changeProject(value: string) {
    if (scenarioWriteUncertain) return;
    scopeChanged();
    setProjectId(value);
    setProjectsLoaded(true);
  }

  function changeComponent(value: string) {
    if (scenarioWriteUncertain) return;
    epoch.current += 1;
    setComponentId(value);
    setPlans([]);
    setScenarios([]);
    setPlansLoaded(false);
    setScenarioWriteUncertain(false);
    scenarioWriteScope.current = null;
    setMatrixStepsText("");
    setMatrixRepeatsText("");
    setMatrixSlotId("");
    setPlanId("");
    setScenario(null);
    setProfile(initialProfile);
    setCreatedRun(null);
    clearConfirmations();
    setError("");
  }

  function changePlan(value: string) {
    if (scenarioWriteUncertain) return;
    const next = plans.find(
      (plan) =>
        plan.id === value && plan.definition.limits.mode === "performance",
    );
    setPlanId(next?.id ?? "");
    setProfile({
      ...initialProfile,
      measured_request_count: next?.definition.limits.request_count ?? 1,
    });
    setMatrixStepsText("");
    setMatrixRepeatsText("");
    setMatrixSlotId("");
    setScenario(null);
    setCreatedRun(null);
    clearConfirmations();
  }

  function editProfile(key: keyof PerformanceProfile, value: number | null) {
    setProfile((current) => ({ ...current, [key]: value }));
    setScenario(null);
    setMatrixSlotId("");
    setCreatedRun(null);
    clearConfirmations();
  }

  function editMatrix(steps: string, repeats: string) {
    setMatrixStepsText(steps);
    setMatrixRepeatsText(repeats);
    setMatrixSlotId("");
    setScenario(null);
    setCreatedRun(null);
    clearConfirmations();
  }

  function selectScenario(row: PerformanceScenario) {
    const frozenPlan = plans.find(
      (plan) =>
        plan.id === row.plan_id &&
        plan.definition.limits.mode === "performance",
    );
    if (!frozenPlan) return;
    setPlanId(frozenPlan.id);
    setProfile(row.definition.profile);
    setMatrixStepsText(
      row.definition.matrix?.steps.map((step) => step.concurrency).join(", ") ??
        "",
    );
    setMatrixRepeatsText(row.definition.matrix?.repeats.toString() ?? "");
    setMatrixSlotId("");
    setScenario(row);
    setCreatedRun(null);
    clearConfirmations();
  }

  function freezeScenario() {
    if (
      !projectId ||
      !componentId ||
      !selectedPlan ||
      !validProfile ||
      !validMatrix ||
      !freezeConfirmed ||
      busy
    )
      return;
    const projectForWrite = projectId;
    const componentForWrite = componentId;
    const planForWrite = selectedPlan;
    const stepsForWrite = matrixRequested && matrixSteps ? matrixSteps : [];
    const repeatsForWrite = matrixRequested ? matrixRepeats : null;
    scenarioWriteScope.current = {
      projectId: projectForWrite,
      componentId: componentForWrite,
    };
    void runAction("freeze", async () => {
      const result = await createPerformanceScenario(
        projectForWrite,
        componentForWrite,
        {
          plan_id: planForWrite.id,
          profile,
          ...(matrixRequested
            ? { concurrency_steps: stepsForWrite, repeats: repeatsForWrite! }
            : {}),
          confirmed: true,
        },
      );
      if (matrixRequested && !result.definition.matrix) {
        throw new Error(
          "Frozen matrix response is missing its matrix definition",
        );
      }
      if (!alive.current) return;
      setScenario(result);
      setScenarios((current) => [result, ...current]);
      scenarioWriteScope.current = null;
      setScenarioWriteUncertain(false);
      setFreezeConfirmed(false);
      setRunConfirmed(false);
      setNotice(
        t(
          "Scenario frozen immutably. This is only a definition; no Worker or target call was started.",
          "性能场景已不可变冻结。这只是定义；未启动 Worker 或调用目标。",
        ),
      );
    });
  }

  function createLedger() {
    if (!projectId || !scenario || !runConfirmed || busy || pendingRun) return;
    const matrix = scenario.definition.matrix;
    const slot = matrix?.slots.find((item) => item.slot_id === matrixSlotId);
    const slotRun = slot
      ? runRows.find(
          (run) =>
            run.scenario_id === scenario.id &&
            run.matrix_slot_id === slot.slot_id,
        )
      : undefined;
    if (matrix && (!slot || !runListLoaded || runCursor || slotRun)) return;

    const runId = Array.from(
      globalThis.crypto.getRandomValues(new Uint8Array(16)),
    )
      .map((byte) => byte.toString(16).padStart(2, "0"))
      .join("");
    const projectForWrite = projectId;
    const scenarioForWrite = scenario;
    const slotIdForWrite = slot?.slot_id ?? null;
    setPendingRun({
      projectId: projectForWrite,
      id: runId,
      scenarioId: scenarioForWrite.id,
      scenarioHash: scenarioForWrite.definition_hash,
      matrixSlotId: slotIdForWrite,
    });
    setRunConfirmed(false);
    void runAction("run", async () => {
      const result = await createPerformanceRun(projectForWrite, {
        run_id: runId,
        scenario_id: scenarioForWrite.id,
        scenario_hash: scenarioForWrite.definition_hash,
        ...(slotIdForWrite ? { matrix_slot_id: slotIdForWrite } : {}),
        confirmed: true,
      });
      if (
        result.id !== runId ||
        result.scenario_id !== scenarioForWrite.id ||
        result.scenario_hash !== scenarioForWrite.definition_hash ||
        (result.matrix_slot_id ?? null) !== slotIdForWrite
      )
        throw new Error("Run response does not match the exact requested slot");
      if (!alive.current) return;
      setPendingRun(null);
      setCreatedRun(result);
      setRunRows((current) => [
        result,
        ...current.filter((row) => row.id !== result.id),
      ]);
      setNotice(
        t(
          "Ledger only: this did not start a Worker, dispatch requests, measure a target, or produce target metrics.",
          "仅创建运行台账：未启动 Worker、派发请求、测量目标或产生目标指标。",
        ),
      );
    }).catch(() => {
      // Keep the exact pre-generated ID for explicit GET-only reconciliation.
    });
  }

  function reconcileRunId(exactProjectId: string, exactRunId: string) {
    if (busy) return;
    const scopeEpoch = epoch.current;
    const pending =
      pendingRun?.projectId === exactProjectId && pendingRun.id === exactRunId
        ? pendingRun
        : null;
    void runAction("reconcile", async () => {
      const result = await getPerformanceRun(exactProjectId, exactRunId);
      if (!alive.current || scopeEpoch !== epoch.current) return;
      if (
        result.id !== exactRunId ||
        (pending &&
          (result.scenario_id !== pending.scenarioId ||
            result.scenario_hash !== pending.scenarioHash ||
            (result.matrix_slot_id ?? null) !== pending.matrixSlotId))
      )
        throw new Error("Exact run lookup did not match the original request");
      setCreatedRun(result);
      setRunRows((current) => [
        result,
        ...current.filter((row) => row.id !== result.id),
      ]);
      setPendingRun((current) =>
        current?.projectId === exactProjectId && current.id === exactRunId
          ? null
          : current,
      );
      setRunConfirmed(false);
      setNotice(
        t(
          "The original run ID was reconciled and its slot binding verified. Ledger only; no Worker or target request was started.",
          "已按原运行ID完成对账并核验槽位绑定。仅为台账；未启动Worker或目标请求。",
        ),
      );
    });
  }

  function reconcileRun() {
    if (!pendingRun || busy) return;
    reconcileRunId(pendingRun.projectId, pendingRun.id);
  }
  const freezeEnabled = Boolean(
    selectedPlan &&
    validProfile &&
    validMatrix &&
    freezeConfirmed &&
    !busy &&
    !scenarioWriteUncertain,
  );
  const selectedMatrixSlot = scenario?.definition.matrix?.slots.find(
    (slot) => slot.slot_id === matrixSlotId,
  );
  const selectedSlotRun = selectedMatrixSlot
    ? runRows.find(
        (run) =>
          run.scenario_id === scenario?.id &&
          run.matrix_slot_id === selectedMatrixSlot.slot_id,
      )
    : undefined;
  const runEnabled = Boolean(
    scenario &&
    runConfirmed &&
    !busy &&
    !scenarioWriteUncertain &&
    !pendingRun &&
    (!scenario.definition.matrix ||
      (selectedMatrixSlot && runListLoaded && !runCursor && !selectedSlotRun)),
  );

  return (
    <WorkspaceContainer>
      <WorkspaceHeader>
        <h1 className="text-lg font-semibold">
          {t("Performance workbench", "????????")}
        </h1>
      </WorkspaceHeader>
      <WorkspaceBody className="overflow-y-auto">
        <div className="mx-auto w-full max-w-7xl space-y-6 p-4 md:p-8">
          <p className="text-muted-foreground text-sm leading-6">
            {t(
              "Freeze bounded performance scenarios and create run ledgers. This page does not execute load tests.",
              "???????????????????????????????????????????",
            )}
          </p>
          <div
            role="status"
            className="rounded-lg border border-amber-500/50 bg-amber-50/50 p-4 text-sm leading-6 dark:bg-amber-950/20"
          >
            {t(
              "Creating a scenario or run ledger does not start a Worker, dispatch requests, measure a target, or produce target metrics. No admission, polling, or evidence calls are made here.",
              "创建场景或运行台账不会启动 Worker、派发请求、测量目标或产生目标指标。本页不会调用准入、轮询或证据接口。",
            )}
          </div>
          {error && (
            <p role="alert" className="text-destructive text-sm">
              {error}
            </p>
          )}
          {notice && (
            <p role="status" className="text-sm">
              {notice}
            </p>
          )}
          {scenarioWriteUncertain && (
            <p role="alert" className="text-destructive text-sm">
              {t(
                "Scenario write outcome is uncertain. Do not submit again; explicitly reload plans and scenarios to inspect the frozen list.",
                "场景写入结果未知。不要再次提交；请显式重新加载计划与场景并检查冻结列表。",
              )}
            </p>
          )}
          {pendingRun && (
            <div className="space-y-2 rounded-md border p-3 text-sm">
              <p>
                {t(
                  "Run creation is uncertain. Do not submit again. Reconcile only this exact ID:",
                  "运行创建结果未知。不要再次提交。仅对账此精确 ID：",
                )}
              </p>
              <code>{pendingRun.id}</code>
              <Button
                type="button"
                variant="outline"
                disabled={Boolean(busy)}
                onClick={reconcileRun}
              >
                {t("Reconcile run ID", "按运行 ID 对账")}
              </Button>
            </div>
          )}
          {createdRun && (
            <section
              aria-label={t("Run reconciliation snapshot", "运行对账快照")}
              className="space-y-2 rounded-md border p-3 text-sm"
            >
              <p>
                {t("Run ID", "运行 ID")}: {createdRun.id}
              </p>
              <p>
                {t("Run status", "运行状态")}: {createdRun.status}
              </p>
              <p>
                {t("Run population", "运行总体数")}:{" "}
                {createdRun.population_count}
              </p>
              {createdRun.state_counts && (
                <ul aria-label={t("Run state counts", "运行状态\u8ba1\u6570")}>
                  {Object.entries(createdRun.state_counts).map(
                    ([state, count]) => (
                      <li key={state}>
                        {state}: {count}
                      </li>
                    ),
                  )}
                </ul>
              )}
            </section>
          )}

          <section
            className="space-y-4 rounded-xl border p-5"
            aria-labelledby="performance-scope-heading"
          >
            <h2 id="performance-scope-heading" className="font-semibold">
              {t("Owner-scoped inputs", "项目范围输入")}
            </h2>
            <Button
              type="button"
              variant="outline"
              disabled={Boolean(busy) || scenarioWriteUncertain}
              onClick={loadProjects}
            >
              {t("Load projects", "加载项目")}
            </Button>
            {projectsLoaded && (
              <label className="block space-y-1 text-sm">
                <span>{t("Project", "项目")}</span>
                <select
                  className={inputStyle}
                  aria-label={t("Project", "项目")}
                  value={projectId}
                  disabled={Boolean(busy) || scenarioWriteUncertain}
                  onChange={(event) => changeProject(event.target.value)}
                >
                  <option value="">{t("Select project", "选择项目")}</option>
                  {projects.map((project) => (
                    <option key={project.id} value={project.id}>
                      {project.name}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {projectId && (
              <Button
                type="button"
                variant="outline"
                disabled={Boolean(busy) || scenarioWriteUncertain}
                onClick={loadComponents}
              >
                {t("Load components", "加载组件")}
              </Button>
            )}
            {componentsLoaded && (
              <label className="block space-y-1 text-sm">
                <span>{t("Component", "组件")}</span>
                <select
                  className={inputStyle}
                  aria-label={t("Component", "组件")}
                  value={componentId}
                  disabled={Boolean(busy) || scenarioWriteUncertain}
                  onChange={(event) => changeComponent(event.target.value)}
                >
                  <option value="">{t("Select component", "选择组件")}</option>
                  {components.map((component) => (
                    <option key={component.id} value={component.id}>
                      {component.name_at_link}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {componentId && (
              <Button
                type="button"
                variant="outline"
                disabled={Boolean(busy)}
                onClick={loadPlansAndScenarios}
              >
                {t("Load plans and scenarios", "加载计划与场景")}
              </Button>
            )}
            {plansLoaded && (
              <label className="block space-y-1 text-sm">
                <span>{t("Frozen performance plan", "冻结的性能计划")}</span>
                <select
                  className={inputStyle}
                  aria-label={t("Frozen performance plan", "冻结的性能计划")}
                  value={planId}
                  disabled={Boolean(busy) || scenarioWriteUncertain}
                  onChange={(event) => changePlan(event.target.value)}
                >
                  <option value="">
                    {t("Select performance plan", "选择性能计划")}
                  </option>
                  {plans
                    .filter(
                      (plan) => plan.definition.limits.mode === "performance",
                    )
                    .map((plan) => (
                      <option key={plan.id} value={plan.id}>
                        {plan.version_label} · {plan.id}
                      </option>
                    ))}
                </select>
              </label>
            )}
            {projectId && (
              <section
                className="space-y-4 rounded-xl border p-5"
                aria-labelledby="performance-runs-heading"
              >
                <h2 id="performance-runs-heading" className="font-semibold">
                  {t("Existing run ledgers", "已有运行台账")}
                </h2>
                <p className="text-muted-foreground text-sm">
                  {t(
                    "Load is explicit. Reconciliation reads each exact run ID once and never creates or dispatches a run.",
                    "列表需显式加载。对账仅按精确运行ID读取、不会创建或派发运行。",
                  )}
                </p>
                <Button
                  type="button"
                  variant="outline"
                  disabled={Boolean(busy)}
                  onClick={() => loadRunLedgers()}
                >
                  {t("Load run ledgers", "加载运行台账")}
                </Button>
                {runListLoaded && runRows.length === 0 && (
                  <p className="text-sm">
                    {t("No run ledgers found.", "没有找到运行台账。")}
                  </p>
                )}
                {runRows.length > 0 && (
                  <ul className="space-y-2">
                    {runRows.map((run) => (
                      <li
                        key={run.id}
                        className="flex flex-wrap items-center justify-between gap-3 rounded-md border p-3 text-sm"
                      >
                        <div className="min-w-0 space-y-1">
                          <code className="break-all">{run.id}</code>
                          <p className="text-muted-foreground">
                            {run.status} · {run.scenario_id} ·{" "}
                            {run.population_count} {t("requests", "个请求")}
                          </p>
                        </div>
                        <Button
                          type="button"
                          variant="outline"
                          disabled={Boolean(busy)}
                          onClick={() => reconcileRunId(projectId, run.id)}
                        >
                          {t("Reconcile exact run ID", "按精确运行ID对账")}
                        </Button>
                      </li>
                    ))}
                  </ul>
                )}
                {runCursor && (
                  <Button
                    type="button"
                    variant="outline"
                    disabled={Boolean(busy)}
                    onClick={() => loadRunLedgers(runCursor)}
                  >
                    {t("Load more run ledgers", "加载更多运行台账")}
                  </Button>
                )}
              </section>
            )}

            {selectedPlan && (
              <p className="text-sm">
                {selectedPlan.definition.limits.request_count}{" "}
                {t("measured requests", "个测量请求（来自冻结计划）")}
              </p>
            )}
          </section>

          {selectedPlan && (
            <section
              className="space-y-4 rounded-xl border p-5"
              aria-labelledby="performance-profile-heading"
            >
              <h2 id="performance-profile-heading" className="font-semibold">
                {t("Bounded scenario profile", "有界场景配置")}
              </h2>
              <p className="text-muted-foreground text-sm">
                {t(
                  "Measured request count is fixed by the frozen plan and cannot be increased here.",
                  "测量请求数固定来自冻结计划，不能在此增加。",
                )}
              </p>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {profileFields.map(({ key, min, max }) => (
                  <label className="space-y-1 text-sm" key={key}>
                    <span>
                      {key
                        .replaceAll("_", " ")
                        .replace(/^./, (char) => char.toUpperCase())}
                    </span>
                    <input
                      className={inputStyle}
                      aria-label={
                        key === "max_in_flight"
                          ? "Max in flight"
                          : key
                              .replaceAll("_", " ")
                              .replace(/^./, (char) => char.toUpperCase())
                      }
                      type="number"
                      min={min}
                      max={max}
                      step={1}
                      value={profile[key]!}
                      onChange={(event) =>
                        editProfile(key, Number(event.target.value))
                      }
                    />
                  </label>
                ))}
                <label className="space-y-1 text-sm">
                  <span>
                    {t(
                      "Duration limit seconds (optional)",
                      "持续时间上限秒（可选）",
                    )}
                  </span>
                  <input
                    className={inputStyle}
                    aria-label="Duration limit seconds"
                    type="number"
                    min={1}
                    max={3600}
                    value={profile.duration_limit_seconds ?? ""}
                    onChange={(event) =>
                      editProfile(
                        "duration_limit_seconds",
                        event.target.value === ""
                          ? null
                          : Number(event.target.value),
                      )
                    }
                  />
                </label>
                <label className="space-y-1 text-sm">
                  <span>
                    {t(
                      "Measured requests (frozen plan)",
                      "测量请求数（冻结计划）",
                    )}
                  </span>
                  <input
                    className={inputStyle}
                    aria-label="Measured requests"
                    type="number"
                    value={profile.measured_request_count}
                    readOnly
                  />
                </label>
              </div>
              <fieldset
                className="grid gap-4 border-t pt-4 sm:grid-cols-2"
                disabled={Boolean(busy) || scenarioWriteUncertain}
              >
                <legend className="px-1 text-sm font-medium">
                  {t("Frozen matrix (optional)", "冻结矩阵（可选）")}
                </legend>
                <label className="space-y-1 text-sm">
                  <span>
                    {t(
                      "Concurrency steps (2-16, increasing)",
                      "并发阶梯（2-16 个，递增）",
                    )}
                  </span>
                  <input
                    className={inputStyle}
                    aria-label="Concurrency steps"
                    type="text"
                    inputMode="numeric"
                    placeholder="1, 2, 4"
                    value={matrixStepsText}
                    onChange={(event) =>
                      editMatrix(event.target.value, matrixRepeatsText)
                    }
                  />
                </label>
                <label className="space-y-1 text-sm">
                  <span>{t("Repeats (1-100)", "重复次数（1-100）")}</span>
                  <input
                    className={inputStyle}
                    aria-label="Matrix repeats"
                    type="number"
                    min={1}
                    max={100}
                    step={1}
                    value={matrixRepeatsText}
                    onChange={(event) =>
                      editMatrix(matrixStepsText, event.target.value)
                    }
                  />
                </label>
              </fieldset>
              {matrixRequested && !validMatrix && (
                <p role="alert" className="text-destructive text-sm">
                  {t(
                    "Matrix requires 2-16 strictly increasing steps within max in flight, 1-100 repeats, and aggregate budgets within limits.",
                    "矩阵需包含 2-16 个严格递增且不超过最大并发的阶梯、1-100 次重复，且总预算不得超限。",
                  )}
                </p>
              )}
              {!validProfile && (
                <p role="alert" className="text-destructive text-sm">
                  {t(
                    "Profile bounds are inconsistent. Check concurrency, deadlines, and byte budgets.",
                    "配置超出边界或不一致。请检查并发、截止时间和字节预算。",
                  )}
                </p>
              )}
              {validProfile && validMatrix && (
                <section
                  aria-label={t("Configured budget summary", "配置预算摘要")}
                  className="space-y-3 border-t pt-4"
                >
                  <h3 className="font-medium">
                    {t("Configured budget summary", "配置预算摘要")}
                  </h3>
                  <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
                    <div>
                      <dt className="text-muted-foreground">
                        {t("Total planned requests", "计划请求总数")}
                      </dt>
                      <dd>{formatCount(plannedRequestCount)}</dd>
                    </div>
                    {matrixRequested && (
                      <div>
                        <dt className="text-muted-foreground">
                          {t("Matrix slots", "矩阵槽位")}
                        </dt>
                        <dd>{formatCount(budgetSlotCount)}</dd>
                      </div>
                    )}
                    <div>
                      <dt className="text-muted-foreground">
                        {t("Maximum byte budget", "最大字节预算")}
                      </dt>
                      <dd>{formatCount(maximumByteBudget)} bytes</dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">
                        {t("Peak concurrency", "最高并发")}
                      </dt>
                      <dd>{formatCount(peakConcurrency)}</dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">
                        {t("Hard wall-time limit", "硬性墙钟上限")}
                      </dt>
                      <dd>
                        {formatCount(profile.wall_time_limit_seconds)} seconds
                      </dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">
                        {t("Drain limit", "排空上限")}
                      </dt>
                      <dd>
                        {formatCount(profile.drain_limit_seconds)} seconds
                      </dd>
                    </div>
                  </dl>
                  <p className="text-muted-foreground text-sm">
                    {t(
                      "Local draft only; this is not server preflight, destination authorization, a model-cost estimate, or target contact.",
                      "仅为本地配置预览；不代表服务端预检、目标授权、模型费用估算或目标请求。",
                    )}
                  </p>
                </section>
              )}
              <label className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={freezeConfirmed}
                  onChange={(event) => setFreezeConfirmed(event.target.checked)}
                />
                <span>
                  {t(
                    "I confirm freezing this immutable scenario definition.",
                    "我确认冻结此不可变场景定义。",
                  )}
                </span>
              </label>
              <Button
                type="button"
                disabled={!freezeEnabled}
                onClick={freezeScenario}
              >
                {t("Freeze scenario", "冻结场景")}
              </Button>
            </section>
          )}

          {plansLoaded && (
            <section
              className="space-y-3 rounded-xl border p-5"
              aria-labelledby="frozen-scenarios-heading"
            >
              <h2 id="frozen-scenarios-heading" className="font-semibold">
                {t("Frozen scenarios", "已冻结场景")}
              </h2>
              {scenarios.length === 0 ? (
                <p className="text-sm">
                  {t(
                    "No frozen scenarios found for this component.",
                    "此组件没有冻结场景。",
                  )}
                </p>
              ) : (
                <ul className="space-y-2">
                  {scenarios.map((row) => (
                    <li key={row.id}>
                      <button
                        type="button"
                        className="text-left underline underline-offset-4"
                        onClick={() => selectScenario(row)}
                      >
                        {row.id} · {row.definition_hash}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {scenario && (
            <section
              className="space-y-4 rounded-xl border p-5"
              aria-labelledby="performance-ledger-heading"
            >
              <h2 id="performance-ledger-heading" className="font-semibold">
                {t("Run ledger", "运行台账")}
              </h2>
              <p className="text-sm">
                {scenario.id} · SHA-256 {scenario.definition_hash}
              </p>
              {scenario.definition.matrix && (
                <div
                  className="space-y-3 border-y py-3"
                  aria-label="Frozen matrix slots"
                >
                  <h3 className="font-medium">
                    {t("Frozen matrix slots", "冻结矩阵槽位")}
                    {` · ${scenario.definition.matrix.slots.length}`}
                  </h3>
                  {(!runListLoaded || runCursor) && (
                    <p className="text-muted-foreground text-sm">
                      {t(
                        "Load every run-ledger page before creating a slot-bound ledger.",
                        "创建槽位台账前，请加载完全部运行台账分页。",
                      )}
                    </p>
                  )}
                  <ul className="divide-y border-y">
                    {scenario.definition.matrix.slots.map((slot) => {
                      const existingRun = runRows.find(
                        (run) =>
                          run.scenario_id === scenario.id &&
                          run.matrix_slot_id === slot.slot_id,
                      );
                      return (
                        <li
                          key={slot.slot_id}
                          className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm"
                        >
                          <div className="min-w-0 space-y-1">
                            <p>
                              {t("Step", "阶梯")} {slot.step + 1} ·{" "}
                              {t("Concurrency", "并发")} {slot.concurrency} ·{" "}
                              {t("Repeat", "重复")} {slot.repeat + 1}
                            </p>
                            <code className="block text-xs break-all">
                              {slot.slot_id}
                            </code>
                            <p className="text-muted-foreground text-xs">
                              {existingRun
                                ? `${t("Run", "运行")}: ${existingRun.id} · ${existingRun.status}`
                                : runListLoaded && !runCursor
                                  ? t("No run ledger", "无运行台账")
                                  : t(
                                      "Ledger status not fully loaded",
                                      "台账状态尚未完整加载",
                                    )}
                            </p>
                          </div>
                          <Button
                            type="button"
                            variant="outline"
                            disabled={
                              Boolean(busy) ||
                              scenarioWriteUncertain ||
                              Boolean(
                                existingRun && runListLoaded && !runCursor,
                              )
                            }
                            onClick={() => {
                              setMatrixSlotId(slot.slot_id);
                              setRunConfirmed(false);
                              setCreatedRun(null);
                            }}
                          >
                            {matrixSlotId === slot.slot_id
                              ? t("Selected exact slot", "已选精确槽位")
                              : t("Use exact slot", "使用精确槽位")}
                          </Button>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}{" "}
              {scenario.definition.matrix && (
                <p className="text-sm">
                  {matrixSlotId
                    ? `${t("Selected exact slot", "已选精确槽位")}: ${matrixSlotId}`
                    : t(
                        "Select one exact matrix slot.",
                        "请选择一个精确矩阵槽位。",
                      )}
                </p>
              )}
              <p className="text-muted-foreground text-sm">
                {t(
                  "Ledger only. It does not start a Worker or dispatch requests.",
                  "仅创建台账，不会启动 Worker 或派发请求。",
                )}
              </p>
              <label className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  aria-label={t(
                    "I confirm creating a run ledger",
                    "我确认创建运行台账",
                  )}
                  checked={runConfirmed}
                  onChange={(event) => setRunConfirmed(event.target.checked)}
                />
                <span>
                  {t(
                    "I confirm creating a run ledger for this exact frozen scenario.",
                    "我确认仅为此冻结场景创建运行台账。",
                  )}
                </span>
              </label>
              <Button
                type="button"
                disabled={!runEnabled}
                onClick={createLedger}
              >
                {t("Create run ledger", "创建运行台账")}
              </Button>
              {createdRun && (
                <Link
                  className="underline underline-offset-4"
                  href="/workspace/performance-results"
                >
                  {t(
                    "Browse run results and applicability",
                    "浏览运行结果与适用性",
                  )}
                </Link>
              )}
            </section>
          )}
        </div>
      </WorkspaceBody>
    </WorkspaceContainer>
  );
}

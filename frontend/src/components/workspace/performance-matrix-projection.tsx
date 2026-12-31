"use client";

import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  getPerformanceMatrixProjection,
  listPerformanceMetricsRevisions,
  selectPerformanceMatrixRevision,
  type PerformanceMatrixProjection,
  type PerformanceScenario,
  type PerformanceMetricsRevision,
} from "@/core/evaluation/performance-results-api";
import { useI18n } from "@/core/i18n/hooks";

type Props = {
  projectId: string;
  scenarios: PerformanceScenario[];
};

export function PerformanceMatrixProjection({ projectId, scenarios }: Props) {
  const { locale } = useI18n();
  const zh = locale === "zh-CN";
  const t = (en: string, zhText: string) => (zh ? zhText : en);
  const [scenarioId, setScenarioId] = useState("");
  const [projection, setProjection] =
    useState<PerformanceMatrixProjection | null>(null);
  const [revisions, setRevisions] = useState<
    Record<string, PerformanceMetricsRevision[]>
  >({});
  const [revisionChoices, setRevisionChoices] = useState<
    Record<string, { id: string; confirmed: boolean }>
  >({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reconciliationRequired, setReconciliationRequired] = useState(false);
  const requestEpoch = useRef(0);

  useEffect(
    () => () => {
      requestEpoch.current += 1;
    },
    [],
  );

  const loadProjection = async () => {
    if (!scenarioId || busy) return;
    const scenarioAtRequest = scenarioId;
    const epoch = ++requestEpoch.current;
    setBusy(true);
    setError("");
    try {
      const result = await getPerformanceMatrixProjection(
        projectId,
        scenarioAtRequest,
      );
      if (requestEpoch.current !== epoch) return;
      setProjection(result);
      setRevisions({});
      setRevisionChoices({});
      setReconciliationRequired(false);
    } catch (cause) {
      if (requestEpoch.current === epoch)
        setError(
          cause instanceof Error
            ? cause.message
            : t("Projection could not be loaded", "无法加载矩阵投影"),
        );
    } finally {
      if (requestEpoch.current === epoch) setBusy(false);
    }
  };

  const loadRevisions = async (slotId: string, runId: string) => {
    if (busy || reconciliationRequired) return;
    const epoch = ++requestEpoch.current;
    setBusy(true);
    setError("");
    try {
      const result = await listPerformanceMetricsRevisions(projectId, runId);
      if (requestEpoch.current === epoch)
        setRevisions((current) => ({ ...current, [slotId]: result.revisions }));
    } catch (cause) {
      if (requestEpoch.current === epoch)
        setError(
          cause instanceof Error
            ? cause.message
            : t("Revisions could not be loaded", "无法加载指标修订"),
        );
    } finally {
      if (requestEpoch.current === epoch) setBusy(false);
    }
  };

  const selectRevision = async (slotId: string, runId: string) => {
    const revisionId = revisionChoices[slotId]?.id;
    if (!revisionId || !revisionChoices[slotId]?.confirmed || busy) return;
    const epoch = ++requestEpoch.current;
    setBusy(true);
    setError("");
    try {
      await selectPerformanceMatrixRevision(projectId, scenarioId, {
        slot_id: slotId,
        run_id: runId,
        metrics_revision_id: revisionId,
        confirmed: true,
      });
      if (requestEpoch.current !== epoch) return;
      setRevisionChoices((current) => {
        const next = { ...current };
        delete next[slotId];
        return next;
      });
      setBusy(false);
      await loadProjection();
    } catch {
      if (requestEpoch.current === epoch) {
        setReconciliationRequired(true);
        setError(
          t(
            "Selection result is unknown. Load the projection to reconcile; do not submit again.",
            "选版写入结果未确认。请加载矩阵投影对账，不要再次提交。",
          ),
        );
      }
    } finally {
      if (requestEpoch.current === epoch) setBusy(false);
    }
  };

  const changeScenario = (value: string) => {
    requestEpoch.current += 1;
    setScenarioId(value);
    setProjection(null);
    setRevisions({});
    setRevisionChoices({});
    setReconciliationRequired(false);
    setError("");
    setBusy(false);
  };

  if (!projectId) return null;

  return (
    <section
      className="space-y-3 border-t pt-5"
      aria-labelledby="matrix-projection-heading"
    >
      <div className="flex flex-wrap items-end gap-3">
        <h2 id="matrix-projection-heading" className="mr-auto font-semibold">
          {t("Matrix projection", "矩阵投影")}
        </h2>
        <label className="grid min-w-64 gap-1 text-sm">
          <span>{t("Scenario", "场景")}</span>
          <select
            className="bg-background h-9 rounded border px-2"
            aria-label={t("Matrix scenario", "矩阵场景")}
            value={scenarioId}
            onChange={(event) => changeScenario(event.target.value)}
            disabled={busy || reconciliationRequired}
          >
            <option value="">
              {t("Select a loaded scenario", "选择已加载的场景")}
            </option>
            {scenarios.map((scenario) => (
              <option key={scenario.id} value={scenario.id}>
                {scenario.id} · {scenario.component_id}
              </option>
            ))}
          </select>
        </label>
        <Button
          variant="outline"
          onClick={() => void loadProjection()}
          disabled={!scenarioId || busy}
        >
          {reconciliationRequired
            ? t("Reconcile projection", "加载投影对账")
            : t("Load matrix projection", "加载矩阵投影")}
        </Button>
      </div>
      {scenarios.length === 0 && (
        <p className="text-muted-foreground text-sm">
          {t(
            "No frozen matrix scenarios are available for this project.",
            "此项目没有可用的冻结矩阵场景。",
          )}
        </p>
      )}
      {error && (
        <p role="alert" className="text-destructive text-sm">
          {error}
        </p>
      )}
      {reconciliationRequired && (
        <p role="status" className="text-sm">
          {t(
            "Selection actions are blocked until an explicit projection reload succeeds.",
            "显式重新加载投影成功前，选版操作已锁定。",
          )}
        </p>
      )}
      {projection && (
        <>
          <p className="text-muted-foreground text-sm">
            {t("Frozen slots", "冻结槽位")}: {projection.slot_count} ·{" "}
            {t("Selected", "已选择")}: {projection.selected_count}
          </p>
          <div className="overflow-x-auto border">
            <table className="w-full min-w-[56rem] text-left text-sm">
              <thead className="bg-muted/40 border-b text-xs">
                <tr>
                  <th className="px-3 py-2">{t("Step", "档位")}</th>
                  <th className="px-3 py-2">{t("Concurrency", "并发")}</th>
                  <th className="px-3 py-2">{t("Repeat", "重复")}</th>
                  <th className="px-3 py-2">{t("Run", "运行")}</th>
                  <th className="px-3 py-2">
                    {t("Revision status", "修订状态")}
                  </th>
                  <th className="px-3 py-2">
                    {t("Selected metrics", "所选指标")}
                  </th>
                  <th className="px-3 py-2">
                    {t("Explicit selection", "显式选择")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {projection.slots.map((slot) => {
                  const choice = revisionChoices[slot.slot_id];
                  const availableRevisions = revisions[slot.slot_id];
                  const terminal =
                    slot.run &&
                    ["completed", "interrupted", "failed"].includes(
                      slot.run.status,
                    );
                  return (
                    <tr key={slot.slot_id}>
                      <td className="px-3 py-3">{slot.step + 1}</td>
                      <td className="px-3 py-3">{slot.concurrency}</td>
                      <td className="px-3 py-3">{slot.repeat + 1}</td>
                      <td className="px-3 py-3">
                        {slot.run
                          ? `${slot.run.id} · ${slot.run.status}`
                          : t("No run", "无运行")}
                      </td>
                      <td className="px-3 py-3">
                        {slot.status}
                        {slot.selection && ` · ${slot.selection.applicability}`}
                        {slot.selection &&
                          slot.selection.applicability !== "available" && (
                            <div className="text-muted-foreground text-xs">
                              {t(
                                "Not a target measurement",
                                "不是目标测量结果",
                              )}
                            </div>
                          )}
                        {slot.selection && (
                          <div className="font-mono text-xs break-all">
                            {slot.selection.metrics_revision_id}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-3 text-xs">
                        {slot.selection?.metrics ? (
                          <dl className="grid gap-x-3 gap-y-1 sm:grid-cols-2">
                            <div>
                              <dt className="text-muted-foreground">
                                {t("Success QPS", "成功 QPS")}
                              </dt>
                              <dd>
                                {slot.selection.metrics.success_qps == null
                                  ? "—"
                                  : `${slot.selection.metrics.success_qps.toFixed(3)} req/s`}
                              </dd>
                            </div>
                            <div>
                              <dt className="text-muted-foreground">
                                {t(
                                  "Latency p50 / p90 / p99",
                                  "延迟 p50 / p90 / p99",
                                )}
                              </dt>
                              <dd>
                                {[
                                  slot.selection.metrics.successful_latency_ms
                                    .p50,
                                  slot.selection.metrics.successful_latency_ms
                                    .p90,
                                  slot.selection.metrics.successful_latency_ms
                                    .p99,
                                ]
                                  .map((value) =>
                                    value == null
                                      ? "—"
                                      : `${value.toFixed(2)} ms`,
                                  )
                                  .join(" / ")}
                              </dd>
                            </div>
                            <div>
                              <dt className="text-muted-foreground">
                                {t(
                                  "Output token throughput",
                                  "输出 Token 吞吐",
                                )}
                              </dt>
                              <dd>
                                {slot.selection.metrics
                                  .output_token_throughput == null
                                  ? "—"
                                  : `${slot.selection.metrics.output_token_throughput.toFixed(3)} tok/s`}
                              </dd>
                            </div>
                          </dl>
                        ) : (
                          <span className="text-muted-foreground">
                            {slot.selection
                              ? t(
                                  "No applicable target metrics",
                                  "无适用目标指标",
                                )
                              : "—"}
                          </span>
                        )}
                      </td>
                      <td className="space-y-2 px-3 py-3">
                        {slot.run &&
                          !terminal &&
                          slot.status === "revision_not_selected" && (
                            <span className="text-muted-foreground text-xs">
                              {t(
                                "Run must be terminal before selection",
                                "运行必须结束后才能选版",
                              )}
                            </span>
                          )}
                        {slot.run &&
                          terminal &&
                          slot.status === "revision_not_selected" &&
                          !availableRevisions && (
                            <Button
                              variant="outline"
                              size="sm"
                              disabled={busy || reconciliationRequired}
                              onClick={() =>
                                void loadRevisions(slot.slot_id, slot.run!.id)
                              }
                            >
                              {t("Load run revisions", "加载运行修订")}
                            </Button>
                          )}
                        {slot.run &&
                          terminal &&
                          availableRevisions &&
                          slot.status === "revision_not_selected" && (
                            <>
                              <label className="grid min-w-64 gap-1 text-xs">
                                <span>
                                  {t("Exact metrics revision", "精确指标修订")}
                                </span>
                                <select
                                  className="bg-background h-9 min-w-0 rounded border px-2 font-mono"
                                  aria-label={`${t("Revision for slot", "槽位修订")} ${slot.repeat + 1}-${slot.concurrency}`}
                                  value={choice?.id ?? ""}
                                  disabled={busy || reconciliationRequired}
                                  onChange={(event) =>
                                    setRevisionChoices((current) => ({
                                      ...current,
                                      [slot.slot_id]: {
                                        id: event.target.value,
                                        confirmed: false,
                                      },
                                    }))
                                  }
                                >
                                  <option value="">
                                    {t("Choose a revision", "选择修订")}
                                  </option>
                                  {availableRevisions.map((revision) => (
                                    <option
                                      key={revision.id}
                                      value={revision.id}
                                    >
                                      {revision.id} · {revision.applicability}
                                    </option>
                                  ))}
                                </select>
                              </label>
                              {choice?.id && (
                                <div className="space-y-2">
                                  <label className="flex items-start gap-2 text-xs">
                                    <input
                                      type="checkbox"
                                      checked={choice.confirmed}
                                      disabled={busy || reconciliationRequired}
                                      onChange={(event) =>
                                        setRevisionChoices((current) => ({
                                          ...current,
                                          [slot.slot_id]: {
                                            id: choice.id,
                                            confirmed: event.target.checked,
                                          },
                                        }))
                                      }
                                    />
                                    <span>
                                      {t(
                                        "I confirm this exact slot, run, and revision",
                                        "我确认此精确槽位、运行与修订",
                                      )}
                                    </span>
                                  </label>
                                  <Button
                                    size="sm"
                                    disabled={
                                      !choice.confirmed ||
                                      busy ||
                                      reconciliationRequired
                                    }
                                    onClick={() =>
                                      void selectRevision(
                                        slot.slot_id,
                                        slot.run!.id,
                                      )
                                    }
                                  >
                                    {t("Select revision", "选择修订")}
                                  </Button>
                                </div>
                              )}
                            </>
                          )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

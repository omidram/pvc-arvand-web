"use client";

import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { launchImportApi, type LaunchBundleFile } from "@/lib/endpoints";
import { readLaunchJob, rememberLaunchJob } from "@/lib/launch-job";
import { useI18n } from "@/lib/i18n/context";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const SLOTS = [
  "elements",
  "segregation",
  "pickup",
  "disassemble",
  "tafkik",
  "assembly",
  "membrane",
  "qc",
  "ready",
  "mechanical",
  "coating",
  "rateoff",
  "packed",
  "atcoater",
] as const;

type Slot = (typeof SLOTS)[number];

type Result = {
  ok: boolean;
  dry_run?: boolean;
  accepted?: number;
  rejected?: { row: number; message: string; value?: string }[];
  rejected_count?: number;
  error?: string | null;
  links?: { renamed_rows: number; created_masters: number; masters_filled: number; groups_aligned: number };
  tables?: { table: string; removed: number }[];
  removed?: number;
};

function errorText(err: unknown, fallback: string): string {
  if (err && typeof err === "object" && "response" in err) {
    const data = (err as { response?: { data?: { detail?: unknown; error?: unknown } } }).response?.data;
    if (typeof data?.detail === "string" && data.detail) return data.detail;
    if (typeof data?.error === "string" && data.error) return data.error;
  }
  if (err instanceof Error && err.message && err.message !== "failed") return err.message;
  return fallback;
}

function ProgressBar({ pct, label }: { pct: number; label: string }) {
  const width = Math.max(0, Math.min(100, pct));
  return (
    <div className="space-y-1">
      <div className="h-3 w-full overflow-hidden rounded border border-[var(--win-border-shadow)] bg-[var(--win-input)]">
        <div className="h-full bg-[var(--win-navy)] transition-[width] duration-200" style={{ width: `${width}%` }} />
      </div>
      <p className="text-xs text-[var(--win-muted)]">
        {width}% · {label}
      </p>
    </div>
  );
}

function fileMark(file: LaunchBundleFile): string {
  if (file.state === "done" && file.ok) return "✓";
  if (file.state === "running") return "…";
  if (file.state === "pending") return "○";
  return "✗";
}

async function watchBundle(
  jobId: string,
  onTick: (pct: number, label: string, files: LaunchBundleFile[]) => void,
): Promise<void> {
  for (;;) {
    const job = await launchImportApi.job(jobId);
    const ratio = job.total ? job.done / job.total : 0;
    onTick(Math.max(8, Math.round(ratio * 100)), job.label || "…", job.files || []);
    if (job.state === "error") throw new Error(job.error || "failed");
    if (job.state === "done") {
      onTick(100, job.label || "done", job.files || []);
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 400));
  }
}

async function watchJob(
  jobId: string,
  onTick: (pct: number, label: string) => void,
  floor: number,
): Promise<Result> {
  for (;;) {
    const job = await launchImportApi.job(jobId);
    const ratio = job.total ? job.done / job.total : 0;
    onTick(floor + Math.round(ratio * (100 - floor)), job.label || "…");
    if (job.state === "error") throw new Error(job.error || "failed");
    if (job.state === "done") {
      onTick(100, job.label || "done");
      if (!job.result) throw new Error(job.error || "failed");
      return job.result;
    }
    await new Promise((resolve) => setTimeout(resolve, 400));
  }
}

export function LaunchImportTab() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [clearing, setClearing] = useState(false);
  const [progress, setProgress] = useState<{ pct: number; label: string } | null>(null);
  const [cleared, setCleared] = useState("");
  const [clearError, setClearError] = useState("");

  async function clearFlows() {
    setClearing(true);
    setClearError("");
    setCleared("");
    setProgress({ pct: 2, label: t("settings.launch.clearing") });
    try {
      const started = await launchImportApi.clearFlows();
      rememberLaunchJob(started.job_id, t("settings.launch.clear"));
      const result = await watchJob(started.job_id, (pct, label) => setProgress({ pct, label }), 5);
      setCleared(t("settings.launch.cleared", { n: result.removed ?? 0 }));
      await queryClient.invalidateQueries({ queryKey: ["wf"] });
    } catch (err) {
      setClearError(errorText(err, t("settings.launch.failed")));
    } finally {
      setClearing(false);
      setProgress(null);
    }
  }

  return (
    <div className="space-y-3">
      <Card>
        <CardHeader>
          <CardTitle>{t("settings.launch.title")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>{t("settings.launch.intro")}</p>
          <p>{t("settings.launch.warn")}</p>
          <Button type="button" variant="danger" disabled={clearing} onClick={() => void clearFlows()}>
            {clearing ? t("settings.launch.clearing") : t("settings.launch.clear")}
          </Button>
          {progress && clearing ? <ProgressBar pct={progress.pct} label={progress.label} /> : null}
          {cleared ? <p>{cleared}</p> : null}
          {clearError ? <p>{clearError}</p> : null}
        </CardContent>
      </Card>
      <ZipCard />
      {SLOTS.map((slot) => (
        <SlotCard key={slot} slot={slot} />
      ))}
    </div>
  );
}

function ZipCard() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState<"" | "check" | "apply">("");
  const [progress, setProgress] = useState<{ pct: number; label: string } | null>(null);
  const [files, setFiles] = useState<LaunchBundleFile[]>([]);
  const [failed, setFailed] = useState("");

  useEffect(() => {
    const ref = readLaunchJob();
    if (!ref) return;
    let stop = false;
    void (async () => {
      try {
        const job = await launchImportApi.job(ref.id);
        if (stop || !job.files?.length) return;
        const paint = (pct: number, label: string, next: LaunchBundleFile[]) => {
          if (stop) return;
          setFiles(next);
          setProgress({ pct, label });
        };
        if (job.state === "running") {
          setBusy("apply");
          try {
            await watchBundle(ref.id, paint);
          } finally {
            if (!stop) setBusy("");
          }
          return;
        }
        paint(100, job.label || "", job.files);
      } catch {
        if (!stop) setBusy("");
      }
    })();
    return () => {
      stop = true;
    };
  }, []);

  async function run(dryRun: boolean) {
    if (!file) return;
    setBusy(dryRun ? "check" : "apply");
    setFailed("");
    setFiles([]);
    setProgress({ pct: 1, label: t("settings.launch.uploading") });
    try {
      const started = await launchImportApi.bundle(file, dryRun, (loaded, total) => {
        setProgress({ pct: Math.max(1, Math.round((loaded / total) * 8)), label: t("settings.launch.uploading") });
      });
      rememberLaunchJob(started.job_id, t("settings.launch.zipTitle"));
      await watchBundle(started.job_id, (pct, label, next) => {
        setProgress({ pct, label });
        setFiles(next);
      });
      if (!dryRun) await queryClient.invalidateQueries({ queryKey: ["wf"] });
    } catch (err) {
      setFailed(errorText(err, t("settings.launch.failed")));
    } finally {
      setBusy("");
    }
  }

  const finished = files.filter((item) => item.state === "done" || item.state === "error").length;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{t("settings.launch.zipTitle")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        <p>{t("settings.launch.zipIntro")}</p>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="file"
            accept=".zip,application/zip"
            onChange={(event) => {
              setFile(event.target.files?.[0] ?? null);
              setFiles([]);
              setFailed("");
              setProgress(null);
            }}
          />
          <Button type="button" variant="secondary" disabled={!file || busy !== ""} onClick={() => void run(true)}>
            {busy === "check" ? t("settings.launch.working") : t("settings.launch.check")}
          </Button>
          <Button type="button" disabled={!file || busy !== ""} onClick={() => void run(false)}>
            {busy === "apply" ? t("settings.launch.working") : t("settings.launch.apply")}
          </Button>
        </div>
        {!file && files.length === 0 && !progress ? <p className="text-muted-foreground">{t("settings.launch.zipIdle")}</p> : null}
        {progress ? <ProgressBar pct={progress.pct} label={progress.label} /> : null}
        {files.length > 0 ? (
          <div className="space-y-1">
            <p>{t("settings.launch.zipSummary", { done: finished, total: files.length })}</p>
            <ul className="space-y-1">
              {files.map((item) => (
                <li key={`${item.slot || "x"}-${item.name}`} className="flex gap-2">
                  <span className="w-4 shrink-0 text-center" aria-hidden>
                    {fileMark(item)}
                  </span>
                  <span>
                    {item.slot ? t(`settings.launch.slots.${item.slot}`) : item.name}
                    <span dir="ltr"> — {item.name}</span>
                    {item.state === "done" ? (
                      <span>
                        {" · "}
                        {t("settings.launch.accepted")}: {item.accepted ?? 0}
                        {" · "}
                        {t("settings.launch.refused")}: {item.rejected_count ?? 0}
                      </span>
                    ) : null}
                    {item.error ? <span> — {item.error}</span> : null}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {failed ? <p>{failed}</p> : null}
      </CardContent>
    </Card>
  );
}

function SlotCard({ slot }: { slot: Slot }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState<"" | "check" | "apply">("");
  const [progress, setProgress] = useState<{ pct: number; label: string } | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [failed, setFailed] = useState("");

  async function run(dryRun: boolean) {
    if (!file) return;
    setBusy(dryRun ? "check" : "apply");
    setFailed("");
    setResult(null);
    setProgress({ pct: 1, label: t("settings.launch.uploading") });
    try {
      const started = await launchImportApi.run(slot, file, dryRun, (loaded, total) => {
        setProgress({ pct: Math.max(1, Math.round((loaded / total) * 35)), label: t("settings.launch.uploading") });
      });
      rememberLaunchJob(started.job_id, t(`settings.launch.slots.${slot}`));
      const next = await watchJob(started.job_id, (pct, label) => setProgress({ pct, label }), 35);
      setResult(next);
      if (!dryRun) await queryClient.invalidateQueries({ queryKey: ["wf"] });
    } catch (err) {
      setFailed(errorText(err, t("settings.launch.failed")));
    } finally {
      setBusy("");
      setProgress(null);
    }
  }

  const shown = result?.rejected?.slice(0, 40) ?? [];
  const hidden = Math.max(0, (result?.rejected_count ?? 0) - shown.length);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{t(`settings.launch.slots.${slot}`)}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        <p className="text-muted-foreground" dir="ltr">
          {t(`settings.launch.files.${slot}`)}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="file"
            accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            onChange={(event) => {
              setFile(event.target.files?.[0] ?? null);
              setResult(null);
              setFailed("");
              setProgress(null);
            }}
          />
          <Button type="button" variant="secondary" disabled={!file || busy !== ""} onClick={() => void run(true)}>
            {busy === "check" ? t("settings.launch.working") : t("settings.launch.check")}
          </Button>
          <Button type="button" disabled={!file || busy !== ""} onClick={() => void run(false)}>
            {busy === "apply" ? t("settings.launch.working") : t("settings.launch.apply")}
          </Button>
        </div>
        {progress ? <ProgressBar pct={progress.pct} label={progress.label} /> : null}
        {!file && !result && !progress && <p className="text-muted-foreground">{t("settings.launch.idle")}</p>}
        {failed && <p>{failed}</p>}
        {result && (
          <div className="space-y-1">
            <p>
              {result.dry_run ? t("settings.launch.dry") : result.ok ? t("settings.launch.saved") : ""}{" "}
              {t("settings.launch.accepted")}: {result.accepted ?? 0}
              {" · "}
              {t("settings.launch.refused")}: {result.rejected_count ?? 0}
            </p>
            {result.links ? (
              <p>
                {t("settings.launch.links", {
                  renamed: result.links.renamed_rows,
                  masters: result.links.created_masters,
                  filled: result.links.masters_filled,
                  groups: result.links.groups_aligned,
                })}
              </p>
            ) : null}
            {result.error && <p>{result.error}</p>}
            {shown.length > 0 && (
              <ul className="max-h-48 space-y-1 overflow-auto">
                {shown.map((row, index) => (
                  <li key={`${row.row}-${index}`}>
                    {row.row}
                    {row.value ? ` · ${row.value}` : ""}
                    {" — "}
                    {row.message}
                  </li>
                ))}
              </ul>
            )}
            {hidden > 0 && <p>{t("settings.launch.more", { count: hidden })}</p>}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

"use client";

import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { launchImportApi } from "@/lib/endpoints";
import { forgetLaunchJob, readLaunchJob, type LaunchJobRef } from "@/lib/launch-job";
import { useI18n } from "@/lib/i18n/context";

/** Stays mounted for the whole session, so a launch import keeps running after the settings page is left. */
export function LaunchJobBanner() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [job, setJob] = useState<LaunchJobRef | null>(null);
  const [pct, setPct] = useState(0);
  const [label, setLabel] = useState("");
  const [note, setNote] = useState("");

  useEffect(() => {
    const load = () => setJob(readLaunchJob());
    load();
    window.addEventListener("pvc-launch-job", load);
    return () => window.removeEventListener("pvc-launch-job", load);
  }, []);

  useEffect(() => {
    if (!job) return;
    let stop = false;
    async function poll() {
      while (!stop && job) {
        try {
          const status = await launchImportApi.job(job.id);
          const ratio = status.total ? status.done / status.total : 0;
          setPct(Math.max(5, Math.min(100, Math.round(ratio * 100))));
          setLabel(status.label || job.title);
          if (status.state === "done" || status.state === "error") {
            setPct(100);
            setNote(status.state === "error" ? status.error || t("settings.launch.failed") : t("settings.launch.jobDone"));
            await queryClient.invalidateQueries({ queryKey: ["wf"] });
            window.setTimeout(() => {
              forgetLaunchJob();
              setNote("");
            }, 6000);
            return;
          }
        } catch {
          setNote(t("settings.launch.jobMissing"));
          forgetLaunchJob();
          return;
        }
        await new Promise((resolve) => setTimeout(resolve, 700));
      }
    }
    void poll();
    return () => {
      stop = true;
    };
  }, [job, queryClient, t]);

  if (!job && !note) return null;

  return (
    <div className="fixed inset-x-3 bottom-3 z-[80] border-2 border-[var(--win-navy)] bg-[var(--win-face)] p-2 shadow-lg">
      <p className="mb-1 text-xs font-bold">{job?.title || t("settings.launch.working")}</p>
      <div className="h-3 w-full overflow-hidden rounded border border-[var(--win-border-shadow)] bg-[var(--win-input)]">
        <div className="h-full bg-[var(--win-navy)] transition-[width] duration-200" style={{ width: `${pct}%` }} />
      </div>
      <p className="mt-1 text-[11px] text-[var(--win-muted)]">
        {pct}% · {label || t("settings.launch.background")}
        {note ? ` · ${note}` : ""}
      </p>
    </div>
  );
}

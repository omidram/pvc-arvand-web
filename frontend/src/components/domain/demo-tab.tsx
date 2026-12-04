"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { demoApi, type DemoGroup, type DemoStatus } from "@/lib/endpoints";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { LoadingState, ErrorState } from "@/components/ui/spinner";
import { useI18n } from "@/lib/i18n/context";
import { formatDateTime } from "@/lib/utils";
import { appAlert, appConfirm } from "@/lib/dialog";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function DemoGroupRow({ group, onSaved }: { group: DemoGroup; onSaved: (next: DemoStatus) => void }) {
  const { t } = useI18n();
  const [username, setUsername] = useState(group.username);
  const [password, setPassword] = useState(group.password);
  useEffect(() => {
    setUsername(group.username);
    setPassword(group.password);
  }, [group.username, group.password]);
  const save = useMutation({
    mutationFn: () => demoApi.saveGroup({ key: group.key, username: username.trim(), password }),
    onSuccess: (next) => {
      onSaved(next);
      void appAlert(t("demo.groupSaved"));
    },
  });
  return (
    <div className="grid gap-2 border-2 border-[var(--win-face-dark)] p-2 sm:grid-cols-[7.5rem_1fr_1fr_auto] sm:items-end">
      <div className="text-sm font-bold sm:pb-2">{t(`demo.group.${group.key}`)}</div>
      <label className="space-y-1">
        <Label>{t("demo.username")}</Label>
        <Input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" />
      </label>
      <label className="space-y-1">
        <Label>{t("demo.password")}</Label>
        <Input value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="off" />
      </label>
      <Button type="button" disabled={!username.trim() || !password || save.isPending} onClick={() => save.mutate()}>
        {t("demo.saveGroup")}
      </Button>
      {save.isError ? <p className="asm-note is-danger sm:col-span-4">{errText(save.error)}</p> : null}
    </div>
  );
}

function errText(err: unknown): string {
  const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
  return detail || (err as Error)?.message || "";
}

export function DemoTab() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const status = useQuery({ queryKey: ["demo-status"], queryFn: demoApi.status });
  const data = status.data;
  const [username, setUsername] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");

  useEffect(() => {
    if (!data?.copying) return;
    const timer = window.setInterval(() => {
      void queryClient.invalidateQueries({ queryKey: ["demo-status"] });
    }, 2000);
    return () => window.clearInterval(timer);
  }, [data?.copying, queryClient]);

  useEffect(() => {
    if (!data) return;
    setUsername((prev) => prev || data.username || "");
    setFullName((prev) => prev || data.full_name || "");
    setPassword((prev) => prev || data.password || "");
  }, [data]);

  const save = useMutation({
    mutationFn: () => demoApi.saveUser({ username: username.trim(), password, full_name: fullName.trim() }),
    onSuccess: (next: DemoStatus) => {
      queryClient.setQueryData(["demo-status"], next);
      setPassword(next.password || password);
      void appAlert(t("demo.saved"));
    },
  });

  const copy = useMutation({
    mutationFn: demoApi.copy,
    onSuccess: (next: DemoStatus) => {
      queryClient.setQueryData(["demo-status"], next);
      void appAlert(t("demo.copyStarted"));
    },
  });

  const remove = useMutation({
    mutationFn: demoApi.remove,
    onSuccess: (next: DemoStatus) => {
      queryClient.setQueryData(["demo-status"], next);
      void appAlert(t("demo.removed"));
    },
  });

  if (status.isLoading) return <LoadingState />;
  if (status.isError) return <ErrorState message={errText(status.error)} />;
  if (!data) return null;

  return (
    <div className="space-y-4">
      <p className="text-sm text-[var(--win-muted)]">{t("demo.intro")}</p>
      {!data.sqlite ? <p className="asm-note is-danger">{t("demo.notSqlite")}</p> : null}

      <Card>
        <CardHeader>
          <CardTitle>{t("demo.userTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-xs text-[var(--win-muted)]">{t("demo.userHelp")}</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1">
              <Label>{t("demo.username")}</Label>
              <Input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" />
            </label>
            <label className="space-y-1">
              <Label>{t("demo.fullName")}</Label>
              <Input value={fullName} onChange={(e) => setFullName(e.target.value)} />
            </label>
            <label className="space-y-1 sm:col-span-2">
              <Label>{t("demo.password")}</Label>
              <Input value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="off" />
            </label>
          </div>
          <Button type="button" disabled={!username.trim() || !password || save.isPending} onClick={() => save.mutate()}>
            {t("demo.saveUser")}
          </Button>
          {save.isError ? <p className="asm-note is-danger">{errText(save.error)}</p> : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t("demo.groupsTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-xs text-[var(--win-muted)]">{t("demo.groupsHelp")}</p>
          {(data.groups || []).map((group) => (
            <DemoGroupRow key={group.key} group={group} onSaved={(next) => queryClient.setQueryData(["demo-status"], next)} />
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t("demo.dbTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {data.copying ? <p className="asm-note">{t("demo.copying")}</p> : null}
          {data.error ? <p className="asm-note is-danger">{data.error}</p> : null}
          <p className="text-sm">
            {data.ready ? t("demo.ready", { size: formatBytes(data.bytes) }) : t("demo.missing")}
            {data.copied_at ? ` ${t("demo.copiedAt", { at: formatDateTime(data.copied_at) })}` : ""}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              disabled={!data.sqlite || !data.has_password || data.copying || copy.isPending}
              onClick={() => {
                if (!data.has_password) {
                  void appAlert(t("demo.needUser"));
                  return;
                }
                copy.mutate();
              }}
            >
              {data.ready ? t("demo.recopy") : t("demo.copy")}
            </Button>
            {data.ready ? (
              <Button
                type="button"
                variant="danger"
                disabled={data.copying || remove.isPending}
                onClick={() => {
                  void appConfirm(t("demo.remove")).then((ok) => {
                    if (ok) remove.mutate();
                  });
                }}
              >
                {t("demo.remove")}
              </Button>
            ) : null}
          </div>
          {copy.isError ? <p className="asm-note is-danger">{errText(copy.error)}</p> : null}
          {remove.isError ? <p className="asm-note is-danger">{errText(remove.error)}</p> : null}
        </CardContent>
      </Card>
    </div>
  );
}

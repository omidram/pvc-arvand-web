"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { workOrdersApi, type WoLaborLine, type WoPerson, type WoStage, type WoLaborTemplate } from "@/lib/endpoints";
import { ActualRows, emptyActual } from "./work-order-labor";

const STAGES: WoStage[] = ["generation", "install", "pickup", "store", "disassemble"];

type Fa = (fa: string, en: string) => string;

export function linesFromTemplate(stage: WoStage, lines: WoLaborLine[], stageDay: string): WoLaborLine[] {
  const day = stageDay || new Date().toISOString().slice(0, 10);
  const copied = lines
    .filter((line) => line.kind !== "job")
    .map((line) => ({
      ...line,
      id: undefined,
      stage,
      kind: "actual" as const,
      data: { ...(line.data || {}), date_from: day, date_to: day },
    }));
  return copied.length ? copied : [emptyActual(stage)];
}

export function WorkOrderTemplates({
  open,
  onClose,
  skills,
  people,
  fa,
  stageLabel,
}: {
  open: boolean;
  onClose: () => void;
  skills: string[];
  people: WoPerson[];
  fa: Fa;
  stageLabel: (stage: WoStage) => string;
}) {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["wo", "templates"], queryFn: () => workOrdersApi.templates(), enabled: open });
  const [stage, setStage] = useState<WoStage>("generation");
  const [title, setTitle] = useState("");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [lines, setLines] = useState<WoLaborLine[]>([emptyActual("generation")]);
  const [error, setError] = useState("");

  function startNew(next: WoStage) {
    setStage(next);
    setTitle("");
    setEditingId(null);
    setLines([emptyActual(next)]);
    setError("");
  }

  function edit(row: WoLaborTemplate) {
    setStage(row.stage);
    setTitle(row.title);
    setEditingId(row.id);
    setLines(row.lines.length ? row.lines.map((line) => ({ ...line, stage: row.stage, kind: "actual" })) : [emptyActual(row.stage)]);
    setError("");
  }

  const save = useMutation({
    mutationFn: () => {
      const payload = { stage, title: title.trim(), lines };
      if (!payload.title) throw new Error(fa("عنوان تمپلیت لازم است", "Template title is required"));
      return editingId ? workOrdersApi.updateTemplate(editingId, payload) : workOrdersApi.createTemplate(payload);
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["wo", "templates"] });
      startNew(stage);
    },
    onError: (err) => setError((err as Error).message),
  });

  const remove = useMutation({
    mutationFn: (id: number) => workOrdersApi.deleteTemplate(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["wo", "templates"] });
      startNew(stage);
    },
    onError: (err) => setError((err as Error).message),
  });

  const rows = (list.data || []).filter((row) => row.stage === stage);

  return (
    <Modal open={open} onClose={onClose} title={fa("تمپلیت نفرساعت", "Labour templates")} wide>
      <div className="wo-templates">
        <div className="wo-template-stages">
          {STAGES.map((key) => (
            <button key={key} type="button" className={key === stage ? "is-on" : ""} onClick={() => startNew(key)}>
              {stageLabel(key)}
            </button>
          ))}
        </div>
        <div className="wo-template-list">
          {rows.map((row) => (
            <button key={row.id} type="button" className={row.id === editingId ? "is-on" : ""} onClick={() => edit(row)}>
              {row.title}
            </button>
          ))}
          <Button type="button" variant="secondary" size="sm" onClick={() => startNew(stage)}>
            {fa("تمپلیت جدید", "New template")}
          </Button>
        </div>
        <label>
          <span>{fa("عنوان تمپلیت", "Template title")}</span>
          <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={fa("مثلاً شیفت A اسمبل", "e.g. Shift A assemble")} />
        </label>
        <ActualRows stage={stage} rows={lines} skills={skills} people={people} editable onChange={setLines} fa={fa} />
        {error ? <p className="wo-template-error">{error}</p> : null}
        <div className="wo-actions">
          <Button type="button" onClick={() => save.mutate()} disabled={save.isPending}>
            {fa("ذخیره تمپلیت", "Save template")}
          </Button>
          {editingId ? (
            <Button type="button" variant="ghost" onClick={() => remove.mutate(editingId)} disabled={remove.isPending}>
              {fa("حذف تمپلیت", "Delete template")}
            </Button>
          ) : null}
        </div>
      </div>
    </Modal>
  );
}

"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { elementDashboardApi, elementsApi, relationsApi, type ImportProgress } from "@/lib/endpoints";
import { ImportProgressBar } from "@/components/domain/import-progress";
import { useCrudResource } from "@/lib/use-resource";
import type { Element } from "@/lib/types";
import { AccessWorkspace } from "@/components/layout/access-workspace";
import { ElementRelations } from "@/components/domain/access-relations";
import { AssemblyLifecycleStrip, ElementLifecycleCard, type LifePick } from "@/components/domain/assembly-lifecycle";
import { STAGE_TONE } from "@/components/domain/element-dashboard-ui";
import type { FieldDef } from "@/components/ui/resource-form";
import type { Column } from "@/components/ui/data-table";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { ErrorState } from "@/components/ui/spinner";
import { appConfirm } from "@/lib/dialog";
import { formatDate, sameNr } from "@/lib/utils";
import { workflowApi, type AssemblyPoolRow } from "@/lib/workflow";
import { useI18n } from "@/lib/i18n/context";
import { useAuth } from "@/lib/auth/context";
import { assemblyDateOrderError, assemblyPositionError, normalizeCellPosition } from "@/lib/assembly-rules";
import { useFieldOptions, withCombos } from "@/lib/use-field-options";
import { ELEMENT_REQUIRED, requiredError, withRequired } from "@/lib/required-fields";
import { useElectrolyzerNames } from "@/components/ui/electrolyzer-combo";

function withAssemblyPayload(values: Record<string, unknown>) {
  const payload: Record<string, unknown> = { ...values, position: normalizeCellPosition(values.position) };
  const name = String(values.electrolyzer || "").replace(/\s+/g, "").toUpperCase();
  if (name === "L2" || name === "M2" || name === "2L" || name === "2M") {
    delete payload.membrane_nr;
    delete payload.membrane_type;
    delete payload.membrane_info;
    delete payload.membrane_remark;
  }
  return payload;
}

export function AssemblyDataForm() {
  const { t } = useI18n();
  const { canEdit, isAdmin } = useAuth();
  const editable = canEdit("elements");
  const searchParams = useSearchParams();
  const queryClient = useQueryClient();
  const [showImport, setShowImport] = useState<"assembly" | "disassembly" | null>(null);
  const [showRelations, setShowRelations] = useState(false);
  const [jump, setJump] = useState(0);
  const [stage, setStage] = useState<LifePick | null>(null);
  const stageQuery = useQuery({
    queryKey: ["element-dashboard", "shop", stage, "sheet"],
    queryFn: () => elementDashboardApi.shop({ state: stage!, limit: 20000 }),
    enabled: Boolean(stage),
  });

  function openRecord(elementNr: string, rowId: number | null) {
    const url = new URL(window.location.href);
    url.searchParams.set("element_nr", elementNr);
    if (rowId != null) url.searchParams.set("id", String(rowId));
    else url.searchParams.delete("id");
    window.history.replaceState(null, "", `${url.pathname}?${url.searchParams.toString()}`);
    setJump((n) => n + 1);
  }
  const { listQuery, createMutation, updateMutation, removeMutation } = useCrudResource<Element>(
    "elements",
    elementsApi,
    { limit: 20000 }
  );
  const sheetRecords = useMemo(() => {
    const all = listQuery.data;
    const rank = (value: string | null | undefined) => {
      const text = String(value ?? "").trim();
      return /^\d+$/.test(text) ? Number(text) : -1;
    };
    const byLatest = (rows: typeof all) =>
      rows ? [...rows].sort((a, b) => rank(b.element_nr) - rank(a.element_nr) || (b.id || 0) - (a.id || 0)) : rows;
    if (!stage) return byLatest(all);
    const items = stageQuery.data?.items;
    if (!items) return [];
    const ids = new Set(items.map((item) => item.row_id).filter((id): id is number => id != null));
    const keys = new Set(
      items.filter((item) => item.row_id == null).map((item) => String(item.element_nr || "").replace(/[\s\-_/.]/g, "").toUpperCase())
    );
    return byLatest(
      (all || []).filter((row) => {
        if (ids.has(row.id)) return true;
        if (!keys.size) return false;
        return keys.has(String(row.element_nr || "").replace(/[\s\-_/.]/g, "").toUpperCase());
      })
    );
  }, [listQuery.data, stage, stageQuery.data]);
  const stageTone = !stage ? "" : stage === "assembled" ? "ink" : STAGE_TONE[stage];
  const nextNrQuery = useQuery({
    queryKey: ["elements", "next-number"],
    queryFn: () => elementsApi.nextNumber(),
  });
  const pool = useQuery({ queryKey: ["workflow", "assembly-pool"], queryFn: () => workflowApi.assemblyPool() });
  const stockRows = useMemo<AssemblyPoolRow[]>(() => {
    const data = pool.data;
    if (!data) return [];
    return [...data.reusable, ...data.purchased, ...data.recoated, ...(data.unplaced || [])];
  }, [pool.data]);
  const stockOptions = (kind: "anode" | "cathode") => {
    const grouped = new Map<string, string[]>();
    for (const row of stockRows) {
      if (row.kind !== kind) continue;
      const bit = `${t(`assemblyStock.source.${row.source}`)}${row.quality ? ` · ${row.quality}` : ""}`;
      const list = grouped.get(row.serial) ?? [];
      if (!list.includes(bit)) list.push(bit);
      grouped.set(row.serial, list);
    }
    return [...grouped.entries()].map(([value, bits]) => ({ value, label: `${value} — ${bits.join(" / ")}` }));
  };
  const pickAnode = searchParams.get("pick_anode") || "";
  const pickCathode = searchParams.get("pick_cathode") || "";
  const membranes = useQuery({ queryKey: ["relations", "membrane-numbers"], queryFn: () => relationsApi.lookup("membrane-numbers") });
  const membraneTypes = useQuery({ queryKey: ["relations", "membrane-types"], queryFn: () => relationsApi.lookup("membrane-types") });
  const groups = useQuery({ queryKey: ["relations", "groups"], queryFn: () => relationsApi.lookup("groups") });
  const electrolyzerNames = useElectrolyzerNames();

  const generations = useQuery({ queryKey: ["relations", "generations"], queryFn: () => relationsApi.lookup("generations") });
  const decommissionReasons = useQuery({
    queryKey: ["relations", "decommission-reasons"],
    queryFn: () => relationsApi.lookup("decommission-reasons"),
  });

  useEffect(() => {
    const imp = searchParams.get("import");
    if (imp === "montage" || imp === "assembly") setShowImport("assembly");
    if (imp === "demontage" || imp === "disassembly") setShowImport("disassembly");
  }, [searchParams]);

  // Dropdown values: those defined in Settings → Field lists, plus everything already used.
  const { opts } = useFieldOptions("elements");
  const generationOptions = useMemo(() => opts("generation", generations.data), [opts, generations.data]);
  const reasonOptions = useMemo(
    () => opts("decommission_reason", decommissionReasons.data),
    [opts, decommissionReasons.data]
  );

  const baseFields: FieldDef[] = [
    { name: "element_nr", label: t("fields.elementNr"), required: true },
    {
      name: "electrolyzer",
      label: t("fields.electrolyzer"),
      type: "select",
      options: electrolyzerNames.map((value) => ({ label: value, value })),
    },
    { name: "position", label: t("fields.position"), placeholder: "001" },
    {
      name: "group_nr",
      label: t("fields.groupNr"),
      type: "select",
      options: (groups.data || []).map((value) => ({ label: value, value })),
    },
    {
      name: "generation",
      label: t("fields.generation"),
      type: "combo",
      options: generationOptions,
    },
    {
      name: "anode_nr",
      label: t("fields.anodeNr"),
      type: "search",
      options: stockOptions("anode"),
    },
    {
      name: "cathode_nr",
      label: t("fields.cathodeNr"),
      type: "search",
      options: stockOptions("cathode"),
    },
    {
      name: "membrane_nr",
      label: t("fields.membraneNr"),
      type: "select",
      options: (membranes.data || []).map((value) => ({ label: value, value })),
    },
    {
      name: "membrane_type",
      label: t("fields.membraneType"),
      type: "combo",
      options: opts("membrane_type", membraneTypes.data),
    },
    { name: "gap_mm", label: t("fields.gapMm") },
    { name: "assembly_date", label: t("fields.assemblyDate"), type: "date" },
    { name: "commissioning_date", label: t("fields.commissioningDate"), type: "date" },
    { name: "decommissioning_date", label: t("fields.decommissioningDate"), type: "date" },
    { name: "disassembly_date", label: t("fields.disassemblyDate"), type: "date" },
    { name: "dol_days", label: t("fields.dolDaysOverride"), type: "number" },
    {
      name: "decommission_reason",
      label: t("fields.decommissionReason"),
      type: "multi",
      placeholder: t("fields.decommissionReason"),
      options: reasonOptions,
    },
    { name: "ispb", label: t("fields.ispb") },
    { name: "anode_coating", label: t("fields.anodeCoating") },
    { name: "anode_electrode", label: t("fields.anodeElectrode") },
    { name: "anode_shell", label: t("fields.anodeShell") },
    { name: "cathode_coating", label: t("fields.cathodeCoating") },
    { name: "cathode_electrode", label: t("fields.cathodeElectrode") },
    { name: "cathode_shell", label: t("fields.cathodeShell") },
    { name: "membrane_info", label: t("fields.membraneInfo") },
    { name: "membrane_remark", label: t("fields.membraneRemark"), type: "textarea", span: 2 },
    { name: "anode_remark", label: t("fields.anodeRemark"), type: "textarea", span: 2 },
    { name: "cathode_remark", label: t("fields.cathodeRemark"), type: "textarea", span: 2 },
    { name: "remarks", label: t("fields.remarks"), type: "textarea", span: 2 },
  ];
  const fields = withRequired(
    withCombos(baseFields, opts, [
      "gap_mm",
      "ispb",
      "anode_coating",
      "anode_electrode",
      "anode_shell",
      "cathode_coating",
      "cathode_electrode",
      "cathode_shell",
      "membrane_info",
      "membrane_remark",
      "remarks",
    ]),
    ELEMENT_REQUIRED
  );

  const columns: Column<Element>[] = [
    { key: "element_nr", header: t("fields.elementNr") },
    { key: "electrolyzer", header: t("fields.electrolyzer") },
    { key: "position", header: t("fields.positionShort") },
    { key: "status", header: t("fields.status") },
    { key: "anode_nr", header: t("fields.anode") },
    { key: "cathode_nr", header: t("fields.cathode") },
    { key: "membrane_nr", header: t("fields.membrane") },
    {
      key: "assembly_date",
      header: t("elements.assembly"),
      render: (row) => formatDate(row.assembly_date),
      filterText: (row) => formatDate(row.assembly_date) || row.assembly_date || "",
    },
    {
      key: "computed_dol_days",
      header: t("fields.dolDays"),
      render: (row) => row.computed_dol_days ?? "—",
      filterText: (row) => (row.computed_dol_days == null ? "" : String(row.computed_dol_days)),
    },
  ];

  return (
    <>
      <p className="mb-2 text-xs text-[var(--win-muted)]">{t("elements.bluestarAssembly")}</p>
      <AssemblyLifecycleStrip picked={stage} onPick={setStage} />
      {nextNrQuery.data?.element_nr ? (
        <p className="asm-latest-nr">
          {Number(nextNrQuery.data.element_nr) > 1 ? (
            <strong>{t("elements.latestNr", { nr: String(Number(nextNrQuery.data.element_nr) - 1) })}</strong>
          ) : null}{" "}
          <span>{t("elements.nextNr", { nr: nextNrQuery.data.element_nr })}</span>
        </p>
      ) : null}
      <div className={stageTone ? `asm-filtered is-${stageTone}` : undefined}>
      <AccessWorkspace<Element>
        key={jump}
        caption={t("menus.assemblyData")}
        helpKey="elements"
        backHref="/elements"
        backLabel={t("elements.title")}
        records={sheetRecords}
        isLoading={listQuery.isLoading || Boolean(stage && stageQuery.isLoading)}
        error={listQuery.error as Error | null}
        fields={fields}
        columns={columns}
        idField="id"
        recordParam="element_nr"
        canEdit={editable}
        newDefaults={() => ({
          element_nr: nextNrQuery.data?.element_nr ?? "",
          ...(pickAnode ? { anode_nr: pickAnode } : {}),
          ...(pickCathode ? { cathode_nr: pickCathode } : {}),
        })}
        newDefaultsKey={`${nextNrQuery.data?.element_nr ?? ""}|${pickAnode}|${pickCathode}`}
        startNew={Boolean(pickAnode || pickCathode)}
        validate={(values, { isNew }) => {
          const required = isNew ? requiredError(values, fields, ELEMENT_REQUIRED, t) : null;
          const position = assemblyPositionError(values.position, t);
          const dates = assemblyDateOrderError(values, t);
          if (required || position || dates) return required ?? position ?? dates;
          if (!isNew || !pool.data) return null;
          const allowed = (kind: "anode" | "cathode", serial: unknown) =>
            !String(serial ?? "").trim() || stockRows.some((row) => row.kind === kind && sameNr(row.serial, String(serial)));
          if (!allowed("anode", values.anode_nr) || !allowed("cathode", values.cathode_nr)) return t("assemblyStock.notInPool");
          return null;
        }}
        onSave={async (id, values) => {
          await updateMutation.mutateAsync({ id, payload: withAssemblyPayload(values) });
          await queryClient.invalidateQueries({ queryKey: ["field-options"] });
        }}
        onCreate={async (values) => {
          await createMutation.mutateAsync(withAssemblyPayload(values) as never);
          await queryClient.invalidateQueries({ queryKey: ["elements", "next-number"] });
          await queryClient.invalidateQueries({ queryKey: ["workflow", "assembly-pool"] });
          await queryClient.invalidateQueries({ queryKey: ["field-options"] });
        }}
        onDelete={(id) => removeMutation.mutate(id)}
        confirmDelete={(el) => t("elements.confirmDelete", { nr: el.element_nr })}
        submitting={createMutation.isPending || updateMutation.isPending}
        exportPrefix="/elements"
        filenameBase="elements"
        onLookup={async (name, _value, values, ctx) => {
          if (ctx.isNew && (name === "anode_nr" || name === "cathode_nr")) return null;
          const focus = [
            "element_nr",
            "anode_nr",
            "cathode_nr",
            "membrane_nr",
            "membrane_type",
            "group_nr",
          ];
          if (!focus.includes(name)) return null;
          return elementsApi.match({
            focus: name,
            element_nr: String(values.element_nr ?? ""),
            anode_nr: String(values.anode_nr ?? ""),
            cathode_nr: String(values.cathode_nr ?? ""),
            membrane_nr: String(values.membrane_nr ?? ""),
            electrolyzer: String(values.electrolyzer ?? ""),
            position: String(values.position ?? ""),
            membrane_type: String(values.membrane_type ?? ""),
            group_nr: String(values.group_nr ?? ""),
          });
        }}
        related={(row) => (
          <>
            <ElementLifecycleCard row={row} editable={editable} onOpen={openRecord} />
            <ElementRelations row={row} />
          </>
        )}
        sheetRelated={(row) => <ElementLifecycleCard row={row} editable={editable} onOpen={openRecord} />}
        commands={
          <>
            <span className="text-xs text-[var(--win-muted)]">{t("assemblyStock.formHint")}</span>
            <Link href="/elements/assembly-stock" className="access-menu-btn !w-auto px-3">
              {t("assemblyStock.openTables")}
            </Link>
            {editable && isAdmin ? (
              <>
                <Button size="sm" variant="secondary" onClick={() => setShowImport("assembly")}>
                  <Upload size={14} /> {t("menus.importMontage")}
                </Button>
                <Button size="sm" variant="secondary" onClick={() => setShowImport("disassembly")}>
                  <Upload size={14} /> {t("menus.importDemontage")}
                </Button>
              </>
            ) : null}
            <Button size="sm" variant="secondary" onClick={() => setShowRelations(true)}>
              {t("elements.checkRelations")}
            </Button>
          </>
        }
      />
      </div>
      {editable && isAdmin && showImport ? (
        <ImportAssemblyModal mode={showImport} onClose={() => setShowImport(null)} />
      ) : null}
      {showRelations ? (
        <RelationsModal
          canFix={isAdmin}
          onClose={() => setShowRelations(false)}
          onOpen={(elementNr, rowId) => {
            openRecord(elementNr, rowId);
          }}
        />
      ) : null}
    </>
  );
}

function placeLabel(row: { element_nr: string | null; electrolyzer: string | null; position: string | null }) {
  const cell = row.electrolyzer ? `${row.electrolyzer}-${row.position ?? ""}` : "—";
  return `${row.element_nr || "—"} · ${cell}`;
}

type RelationRow = {
  id: number;
  element_nr: string | null;
  electrolyzer: string | null;
  position: string | null;
  group_nr?: string | null;
  anode_nr?: string | null;
  cathode_nr?: string | null;
  membrane_nr?: string | null;
  membrane_type?: string | null;
  assembly_date?: string | null;
  commissioning_date?: string | null;
  decommissioning_date?: string | null;
  disassembly_date?: string | null;
  remarks?: string | null;
};

function PlaceLink({
  row,
  onOpen,
}: {
  row: RelationRow;
  onOpen: (elementNr: string, rowId: number | null) => void;
}) {
  return (
    <button type="button" className="underline" onClick={() => row.element_nr && onOpen(row.element_nr, row.id)}>
      {placeLabel(row)}
    </button>
  );
}

function RecordCard({
  row,
  onOpen,
  checked,
  onCheck,
}: {
  row: RelationRow;
  onOpen: (elementNr: string, rowId: number | null) => void;
  checked?: boolean;
  onCheck?: (on: boolean) => void;
}) {
  const { t } = useI18n();
  const fact = (label: string, value: string | null | undefined, date = false) => (
    <>
      <dt>{label}</dt>
      <dd>{value ? (date ? formatDate(value) : value) : "—"}</dd>
    </>
  );
  return (
    <div className="rel-card">
      {onCheck ? <input type="checkbox" checked={!!checked} onChange={(event) => onCheck(event.target.checked)} /> : null}
      <div>
        <PlaceLink row={row} onOpen={onOpen} />
        <dl className="rel-facts">
          {fact(t("fields.groupNr"), row.group_nr)}
          {fact(t("fields.anodeNr"), row.anode_nr)}
          {fact(t("fields.cathodeNr"), row.cathode_nr)}
          {fact(t("fields.membraneNr"), row.membrane_nr)}
          {fact(t("fields.membraneType"), row.membrane_type)}
          {fact(t("fields.assemblyDate"), row.assembly_date, true)}
          {fact(t("fields.commissioningDate"), row.commissioning_date, true)}
          {fact(t("fields.decommissioningDate"), row.decommissioning_date, true)}
          {fact(t("fields.disassemblyDate"), row.disassembly_date, true)}
        </dl>
        {row.remarks ? <p className="rel-note">{row.remarks}</p> : null}
      </div>
    </div>
  );
}

function RelationsModal({
  canFix,
  onClose,
  onOpen,
}: {
  canFix: boolean;
  onClose: () => void;
  onOpen: (elementNr: string, rowId: number | null) => void;
}) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [fixed, setFixed] = useState<string | null>(null);
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const report = useQuery({
    queryKey: ["elements", "integrity-report"],
    queryFn: () => elementsApi.integrityReport(),
    gcTime: 0,
  });
  const chosen = (prefix: string) =>
    Object.entries(picked)
      .filter(([key, on]) => on && key.startsWith(prefix))
      .map(([key]) => Number(key.slice(prefix.length)));
  const deleteIds = chosen("del:");
  const closeIds = chosen("close:");
  const padIds = chosen("pad:");
  const selectedCount = deleteIds.length + closeIds.length + padIds.length;
  const repair = useMutation({
    mutationFn: (body: { duplicate_ids: number[]; close_ids: number[]; pad_ids: number[]; delete_ids: number[] }) => elementsApi.integrityRepair(body),
    onSuccess: (data) => {
      const skipped = (data.applied.skipped || []).join(" ");
      setFixed(
        t("elements.relationsFixed", {
          dup: data.applied.records_deleted ?? data.applied.duplicates_removed,
          closed: data.applied.installations_closed ?? 0,
          pad: data.applied.positions_padded,
        }) + (skipped ? ` ${skipped}` : "")
      );
      setPicked({});
      queryClient.invalidateQueries({ queryKey: ["elements"] });
    },
    // The proxy can give up before a long repair finishes on the server: show the real state.
    onError: () => {
      void report.refetch();
      queryClient.invalidateQueries({ queryKey: ["elements"] });
    },
  });
  const data = report.data;
  const rows: [string, number][] = data
    ? [
        [t("elements.relationsDuplicates"), data.duplicate_installations],
        [t("elements.relationsUnclosed"), data.unclosed_replaced_installations],
        [t("elements.relationsPadding"), data.unpadded_positions],
      ]
    : [];
  const bluestar = data?.open_twice?.filter((group) => group.kind === "bluestar") ?? [];
  const openElsewhere = data?.open_twice?.filter((group) => group.kind !== "bluestar") ?? [];
  const supersededIds = new Set((data?.superseded_rows ?? []).map((row) => row.id));
  const listed = bluestar.length + openElsewhere.length + (data?.duplicate_copies?.length ?? 0);
  const clean = !!data && rows.every(([, n]) => n === 0) && listed === 0;
  const because = (kind: string) => t(`elements.relationsBecause_${kind}`);
  const setKeys = (keys: string[], on: boolean) =>
    setPicked((prev) => {
      const next = { ...prev };
      for (const key of keys) next[key] = on;
      return next;
    });

  return (
    <Modal open wide onClose={onClose} title={t("elements.relationsTitle")}>
      <div className="space-y-3">
        <p className="text-xs text-[var(--win-muted)]">{t("elements.relationsIntro")}</p>
        {report.isLoading ? <p className="text-sm">…</p> : null}
        {report.isError ? <ErrorState message={(report.error as Error).message} /> : null}
        {data && !fixed ? (
          <table className="w-full text-sm">
            <tbody>
              {rows.map(([label, n]) => (
                <tr key={label} className="border-b border-[var(--win-face-dark)]">
                  <td className="py-1">{label}</td>
                  <td className={`py-1 text-end font-semibold ${n ? "text-[var(--win-danger)]" : ""}`}>{n}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
        {data && !fixed ? <p className="text-xs text-[var(--win-muted)]">{t("elements.relationsSelectHint")}</p> : null}
        {data && !fixed && bluestar.length ? (
          <div className="rel-block">
            <p className="font-semibold">{t("elements.relationsBluestar")}</p>
            <p className="text-xs text-[var(--win-muted)]">{t("elements.relationsBluestarHint")}</p>
            {bluestar.map((group) => (
              <div key={group.places.map((row) => row.id).join("-")} className="rel-group">
                {group.places.map((row) => (
                  <RecordCard
                    key={row.id}
                    row={row}
                    onOpen={onOpen}
                    checked={!!picked[`del:${row.id}`]}
                    onCheck={canFix ? (on) => setPicked((prev) => ({ ...prev, [`del:${row.id}`]: on })) : undefined}
                  />
                ))}
              </div>
            ))}
          </div>
        ) : null}
        {data && !fixed && openElsewhere.length ? (
          <div className="rel-block">
            <p className="font-semibold">{t("elements.relationsOpenTwice")}</p>
            <p className="text-xs text-[var(--win-muted)]">{t("elements.relationsOpenTwiceHint")}</p>
            {openElsewhere.map((group) => (
              <div key={group.places.map((row) => row.id).join("-")} className="rel-group">
                {group.places.map((row) => (
                  <RecordCard
                    key={row.id}
                    row={row}
                    onOpen={onOpen}
                    checked={!!picked[`del:${row.id}`]}
                    onCheck={canFix && !supersededIds.has(row.id) ? (on) => setPicked((prev) => ({ ...prev, [`del:${row.id}`]: on })) : undefined}
                  />
                ))}
              </div>
            ))}
          </div>
        ) : null}
        {data && !fixed && data.duplicate_copies?.length ? (
          <div className="rel-block">
            <p className="font-semibold">{t("elements.relationsCopies")}</p>
            <p className="text-xs text-[var(--win-muted)]">{t("elements.relationsCopiesHint")}</p>
            {data.duplicate_copies.map((group) => (
              <div key={group.map((row) => row.id).join("-")} className="rel-group">
                {group.map((row) => (
                  <RecordCard
                    key={row.id}
                    row={row}
                    onOpen={onOpen}
                    checked={!!picked[`del:${row.id}`]}
                    onCheck={canFix ? (on) => setPicked((prev) => ({ ...prev, [`del:${row.id}`]: on })) : undefined}
                  />
                ))}
              </div>
            ))}
          </div>
        ) : null}
        {data && !fixed && data.superseded_rows?.length ? (
          <div className="rel-block">
            <div className="flex items-center justify-between gap-2">
              <p className="font-semibold">{t("elements.relationsUnclosed")}</p>
              {canFix ? (
                <button
                  type="button"
                  className="text-xs underline"
                  onClick={() => setKeys(data.superseded_rows!.map((row) => `close:${row.id}`), !data.superseded_rows!.every((row) => picked[`close:${row.id}`]))}
                >
                  {t("elements.relationsToggleList")}
                </button>
              ) : null}
            </div>
            <p className="text-xs text-[var(--win-muted)]">{t("elements.relationsUnclosedHint")}</p>
            {data.superseded_rows.map((row) => (
              <div key={row.id} className="rel-group">
                <RecordCard
                  row={row}
                  onOpen={onOpen}
                  checked={!!picked[`close:${row.id}`]}
                  onCheck={canFix ? (on) => setPicked((prev) => ({ ...prev, [`close:${row.id}`]: on })) : undefined}
                />
                <div className="rel-because">
                  <span>{because(row.because)}</span>
                  <span>{formatDate(row.close_on)}</span>
                  <span>{t("elements.relationsReplacedBy")}</span>
                </div>
                <RecordCard row={row.replaced_by} onOpen={onOpen} />
              </div>
            ))}
          </div>
        ) : null}
        {data && !fixed && data.padding_rows?.length ? (
          <div className="rel-block">
            <p className="font-semibold">{t("elements.relationsPadding")}</p>
            {data.padding_rows.map((row) => (
              <div key={row.id} className="rel-group">
                <RecordCard
                  row={row}
                  onOpen={onOpen}
                  checked={!!picked[`pad:${row.id}`]}
                  onCheck={canFix ? (on) => setPicked((prev) => ({ ...prev, [`pad:${row.id}`]: on })) : undefined}
                />
                <p className="rel-because">{row.position} → {row.padded}</p>
              </div>
            ))}
          </div>
        ) : null}
        {clean && !fixed ? (
          <p className="text-sm font-semibold text-[#0d5c0d]">{t("elements.relationsClean")}</p>
        ) : null}
        {fixed ? (
          <div className="border-2 border-[#5fa85f] bg-[#d9f0d9] px-3 py-2 text-sm font-semibold text-[#0d5c0d]">{fixed}</div>
        ) : null}
        {repair.isError ? <ErrorState message={(repair.error as Error).message} /> : null}
        <div className="flex justify-end gap-2 border-t-2 border-[var(--win-face-dark)] pt-3">
          <Button variant="secondary" onClick={onClose}>
            {t("common.close")}
          </Button>
          {canFix ? (
            <Button
              disabled={!data || !!fixed || repair.isPending || selectedCount === 0}
              onClick={() => {
                const run = () => repair.mutate({ duplicate_ids: [], close_ids: closeIds, pad_ids: padIds, delete_ids: deleteIds });
                if (!deleteIds.length) {
                  run();
                  return;
                }
                void appConfirm(t("elements.relationsDeleteConfirm", { n: deleteIds.length })).then((ok) => {
                  if (ok) run();
                });
              }}
            >
              {t(closeIds.length && !deleteIds.length ? "elements.relationsFix" : "elements.relationsDelete")} ({selectedCount})
            </Button>
          ) : null}
        </div>
      </div>
    </Modal>
  );
}

function ImportAssemblyModal({
  mode,
  onClose,
}: {
  mode: "assembly" | "disassembly";
  onClose: () => void;
}) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<string | null>(null);
  const [progress, setProgress] = useState<ImportProgress | null>(null);
  const mutation = useMutation({
    mutationFn: () => {
      setProgress({ percent: 0, processed: 0, total: 0 });
      return elementsApi.importAssemblyExcel(
        file!,
        mode === "disassembly" ? "disassembly" : "upsert",
        setProgress
      );
    },
    onSuccess: (data) => {
      setResult(
        t("elements.importedRowsDetail", {
          n: data.imported_rows,
          created: data.created ?? 0,
          updated: data.updated ?? 0,
          skipped: data.skipped ?? 0,
        })
      );
      queryClient.invalidateQueries({ queryKey: ["elements"] });
    },
  });

  return (
    <Modal
      open
      onClose={onClose}
      title={mode === "disassembly" ? t("elements.importDisassemblyTitle") : t("elements.importAssemblyTitle")}
    >
      <div className="space-y-3">
        <p className="text-xs text-[var(--win-muted)]">
          {mode === "disassembly"
            ? t("elements.importDisassemblyHelp")
            : t("elements.importAssemblyHelp")}
        </p>
        <div>
          <Label>{t("elements.assemblyExcelFile")}</Label>
          <input
            type="file"
            accept=".xlsx,.xls"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
            className="text-sm"
          />
        </div>
        {progress && mutation.isPending ? <ImportProgressBar progress={progress} wide /> : null}
        {result && (
          <div className="border-2 border-[#5fa85f] bg-[#d9f0d9] px-3 py-2 text-sm font-semibold text-[#0d5c0d]">
            {result}
          </div>
        )}
        {mutation.isError && <ErrorState message={(mutation.error as Error).message} />}
        <div className="flex justify-end gap-2 border-t-2 border-[var(--win-face-dark)] pt-3">
          <Button variant="secondary" onClick={onClose}>
            {t("common.close")}
          </Button>
          <Button disabled={!file || mutation.isPending} onClick={() => mutation.mutate()}>
            {mutation.isPending ? t("common.importing") : t("common.import")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { AccessSubform } from "@/components/layout/access-form";
import { AccessWorkspace } from "@/components/layout/access-workspace";
import { DataTable, type Column } from "@/components/ui/data-table";
import type { FieldDef } from "@/components/ui/resource-form";
import { bluestarPiecesApi, relationsApi } from "@/lib/endpoints";
import { useCrudResource } from "@/lib/use-resource";
import type { BluestarPiece } from "@/lib/types";
import { useAuth } from "@/lib/auth/context";
import { useI18n } from "@/lib/i18n/context";
import { formatDate, formatNumber } from "@/lib/utils";
import { requiredError, withRequired } from "@/lib/required-fields";

const REQUIRED = ["piece_nr", "electrolyzer", "position"];

function statusText(t: (key: string) => string, status: string | null) {
  if (!status) return "—";
  const key = `bluestar.status.${status}`;
  const label = t(key);
  return label === key ? status : label;
}

function BluestarRelations({ row }: { row: BluestarPiece }) {
  const { t } = useI18n();
  const query = useQuery({
    queryKey: ["bluestar-pieces", row.id, "relations"],
    queryFn: () => bluestarPiecesApi.relations(row.id),
  });
  const voltages = (query.data?.voltages || []).map((item, index) => ({
    ...item,
    _key: `${item.date || ""}-${item.time || ""}-${index}`,
  }));
  return (
    <>
      {row.element_id ? (
        <p className="mb-2">
          <Link href={`/elements/assembly?id=${row.element_id}`} className="access-menu-btn !w-auto px-3">
            {t("bluestar.openAssembly")}
          </Link>
        </p>
      ) : null}
      <AccessSubform caption={t("bluestar.voltageTrend")}>
        <DataTable
          columns={[
            {
              key: "date",
              header: t("fields.date"),
              render: (item) => [formatDate(item.date), item.time].filter(Boolean).join(" "),
            },
            { key: "voltage", header: t("bluestar.ui"), render: (item) => formatNumber(item.voltage, 3) },
            { key: "standardized_voltage", header: t("bluestar.un"), render: (item) => formatNumber(item.standardized_voltage, 3) },
          ]}
          data={voltages}
          keyField="_key"
          isLoading={query.isLoading}
          emptyTitle={t("common.noRecordsFound")}
        />
      </AccessSubform>
    </>
  );
}

export default function BluestarElementsPage() {
  const { t } = useI18n();
  const { canEdit } = useAuth();
  const { listQuery, createMutation, updateMutation, removeMutation } = useCrudResource<BluestarPiece>(
    "bluestar-pieces",
    bluestarPiecesApi,
    { limit: 1000 },
  );
  const reasons = useQuery({
    queryKey: ["relations", "decommission-reasons"],
    queryFn: () => relationsApi.lookup("decommission-reasons"),
  });
  const fields: FieldDef[] = withRequired(
    [
      { name: "piece_nr", label: t("bluestar.pieceNr"), required: true },
      {
        name: "electrolyzer",
        label: t("fields.electrolyzer"),
        type: "select",
        required: true,
        options: [
          { label: "L2", value: "L2" },
          { label: "M2", value: "M2" },
        ],
      },
      { name: "position", label: t("fields.position"), required: true, placeholder: "001" },
      { name: "assembly_date", label: t("fields.assemblyDate"), type: "date" },
      { name: "commissioning_date", label: t("fields.commissioningDate"), type: "date" },
      { name: "decommissioning_date", label: t("fields.decommissioningDate"), type: "date" },
      { name: "disassembly_date", label: t("fields.disassemblyDate"), type: "date" },
      {
        name: "decommission_reason",
        label: t("fields.decommissionReason"),
        type: "combo",
        options: (reasons.data || []).map((value) => ({ label: value, value })),
      },
      { name: "piece_info", label: t("bluestar.pieceInfo"), type: "textarea", span: 2 },
      { name: "remarks", label: t("fields.remarks"), type: "textarea", span: 2 },
    ],
    REQUIRED,
  );
  const columns: Column<BluestarPiece>[] = [
    { key: "piece_nr", header: t("bluestar.pieceNr") },
    { key: "electrolyzer", header: t("fields.electrolyzer") },
    { key: "position", header: t("fields.position") },
    { key: "status", header: t("fields.status"), render: (row) => statusText(t, row.status) },
    { key: "assembly_date", header: t("fields.assemblyDate"), render: (row) => formatDate(row.assembly_date) },
    { key: "commissioning_date", header: t("fields.commissioningDate"), render: (row) => formatDate(row.commissioning_date) },
    { key: "decommissioning_date", header: t("fields.decommissioningDate"), render: (row) => formatDate(row.decommissioning_date) },
    { key: "disassembly_date", header: t("fields.disassemblyDate"), render: (row) => formatDate(row.disassembly_date) },
    { key: "computed_dol_days", header: t("fields.dolDays"), render: (row) => row.computed_dol_days ?? "—" },
    { key: "decommission_reason", header: t("fields.decommissionReason") },
    { key: "piece_info", header: t("bluestar.pieceInfo") },
    { key: "remarks", header: t("fields.remarks") },
  ];

  return (
    <AccessWorkspace<BluestarPiece>
      caption={t("bluestar.title")}
      backHref="/elements"
      backLabel={t("elements.title")}
      records={listQuery.data}
      isLoading={listQuery.isLoading}
      error={listQuery.error as Error | null}
      fields={fields}
      columns={columns}
      sheetMode="summary"
      idField="id"
      recordParam="element_id"
      canEdit={canEdit("elements")}
      validate={(values, { isNew }) => (isNew ? requiredError(values, fields, REQUIRED, t) : null)}
      onSave={(id, values) => updateMutation.mutateAsync({ id, payload: values as unknown as BluestarPiece })}
      onCreate={(values) => createMutation.mutateAsync(values as unknown as BluestarPiece)}
      onDelete={(id) => removeMutation.mutate(id)}
      confirmDelete={(row) => t("bluestar.confirmDelete", { nr: row.piece_nr })}
      submitting={createMutation.isPending || updateMutation.isPending}
      commands={<p className="text-xs text-[var(--win-muted)]">{t("bluestar.intro")}</p>}
      related={(row) => <BluestarRelations row={row} />}
    />
  );
}

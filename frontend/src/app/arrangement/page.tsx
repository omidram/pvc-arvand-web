"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { arrangementBoardApi, elementsApi } from "@/lib/endpoints";
import { CellArrangementEditor } from "@/components/domain/cell-arrangement-editor";
import { ArrangementOperatorPanel } from "@/components/domain/cell-request";
import { AccessFormWindow } from "@/components/layout/access-form";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { ElectrolyzerCombo } from "@/components/ui/electrolyzer-combo";
import { Badge } from "@/components/ui/badge";
import { ErrorState, Spinner } from "@/components/ui/spinner";
import { useI18n } from "@/lib/i18n/context";
import { useAuth } from "@/lib/auth/context";
import { appConfirm } from "@/lib/dialog";
import { formatDate } from "@/lib/utils";
import { isBluestarElectrolyzer } from "@/lib/plant-topology";
import { BluestarStack } from "@/components/domain/bluestar-stack";

function MembraneGapForm({ elementId, onSaved }: { elementId: number; onSaved: () => void }) {
  const { t } = useI18n();
  const { canEdit } = useAuth();
  const editable = canEdit("elements") || canEdit("settings");
  const query = useQuery({
    queryKey: ["elements", elementId, "membrane"],
    queryFn: () => elementsApi.get(elementId),
  });
  const [type, setType] = useState("");
  const [nr, setNr] = useState("");
  const [use, setUse] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!query.data) return;
    setType(query.data.membrane_type || "");
    setNr(query.data.membrane_nr || "");
    setUse(query.data.membrane_remark || "");
  }, [query.data]);

  async function save() {
    setPending(true);
    setError("");
    setSaved(false);
    try {
      await elementsApi.update(elementId, {
        membrane_type: type.trim() || null,
        membrane_nr: nr.trim() || null,
        membrane_remark: use.trim() || null,
      });
      setSaved(true);
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("common.import"));
    } finally {
      setPending(false);
    }
  }

  if (query.isLoading) return <Spinner />;
  return (
    <div className="mt-3 space-y-2 border-t border-[var(--win-border-shadow)] pt-2">
      <div className="font-bold text-[var(--win-navy)]">{t("arrangement.editMembrane")}</div>
      <label className="block">
        <span className="font-bold">{t("fields.membraneType")}</span>
        <Input value={type} onChange={(event) => setType(event.target.value)} disabled={!editable} />
      </label>
      <label className="block">
        <span className="font-bold">{t("fields.membraneNr")}</span>
        <Input value={nr} onChange={(event) => setNr(event.target.value)} disabled={!editable} />
      </label>
      <label className="block">
        <span className="font-bold">{t("arrangement.membraneUse")}</span>
        <Input value={use} onChange={(event) => setUse(event.target.value)} disabled={!editable} placeholder="New / Reused" />
      </label>
      {editable ? (
        <Button type="button" size="sm" disabled={pending} onClick={() => void save()}>
          {pending ? t("common.saving") : t("common.save")}
        </Button>
      ) : null}
      {saved ? <p className="font-semibold text-[#0d5c0d]">{t("common.saved")}</p> : null}
      {error ? <p className="font-semibold text-[var(--win-danger)]">{error}</p> : null}
    </div>
  );
}

export default function ArrangementBoardPage() {
  const { t } = useI18n();
  const { canView, canEdit } = useAuth();
  const queryClient = useQueryClient();
  const [electrolyzer, setElectrolyzer] = useState<string>("");
  const [selectedPos, setSelectedPos] = useState<number | null>(null);
  const [membranePos, setMembranePos] = useState<number | null>(null);
  const [order, setOrder] = useState<"position" | "element">("position");
  const [orderDir, setOrderDir] = useState<"asc" | "desc">("asc");

  const boardQuery = useQuery({
    queryKey: ["arrangement-board", electrolyzer || null],
    queryFn: () => arrangementBoardApi.get(electrolyzer || undefined),
    enabled: canView("settings") || canView("elements"),
  });

  const data = boardQuery.data;
  const cells = data?.cells || [];
  const ordered = useMemo(() => {
    const byPos = new Map<number, (typeof cells)[number]>();
    for (const cell of cells) {
      if (!byPos.has(cell.position)) byPos.set(cell.position, cell);
    }
    const list = [...byPos.values()];
    const factor = orderDir === "asc" ? 1 : -1;
    list.sort((a, b) => {
      if (order === "position") return (a.position - b.position) * factor;
      const cmp = (a.element_nr || "").localeCompare(b.element_nr || "", undefined, { numeric: true, sensitivity: "base" });
      if (cmp) return cmp * factor;
      return (a.position - b.position) * factor;
    });
    return list;
  }, [cells, order, orderDir]);
  function toggleOrder(next: "position" | "element") {
    if (order === next) setOrderDir((dir) => (dir === "asc" ? "desc" : "asc"));
    else {
      setOrder(next);
      setOrderDir("asc");
    }
  }
  const selected = useMemo(
    () => cells.find((c) => c.position === selectedPos) || null,
    [cells, selectedPos]
  );
  const currentEz = electrolyzer || data?.electrolyzer || "";
  const bluestar = isBluestarElectrolyzer(currentEz);
  const clearShop = useMutation({
    mutationFn: () => arrangementBoardApi.clearToShop(currentEz),
    onSuccess: async () => {
      setSelectedPos(null);
      await queryClient.invalidateQueries({ queryKey: ["arrangement-board"] });
      await queryClient.invalidateQueries({ queryKey: ["element-dashboard"] });
    },
  });
  const canClear = canEdit("elements") || canEdit("settings");

  if (!canView("settings") && !canView("elements")) {
    return (
      <AccessFormWindow caption={t("arrangement.title")}>
        <ErrorState message={t("common.accessDenied")} />
      </AccessFormWindow>
    );
  }

  return (
    <AccessFormWindow
      caption={t("arrangement.title")}
      helpKey="arrangement"
      commands={
        <>
        <Button type="button" variant="secondary" onClick={() => boardQuery.refetch()}>
          <RefreshCw size={14} /> {t("arrangement.updateDisplay")}
        </Button>
        {canClear && currentEz ? (
          <Button
            type="button"
            variant="danger"
            disabled={clearShop.isPending || !(data?.counts.occupied)}
            onClick={() => {
              void appConfirm(t("arrangement.clearToShopConfirm", { name: currentEz })).then((ok) => {
                if (ok) clearShop.mutate();
              });
            }}
          >
            {t("arrangement.clearToShop")}
          </Button>
        ) : null}
        </>
      }
    >
      <p className="mb-3 text-xs text-[var(--win-muted)]">{t("arrangement.description")}</p>

      <div className="mb-3 flex flex-wrap items-end gap-3">
        <div className="min-w-[200px]">
          <Label>{t("fields.electrolyzer")}</Label>
          <ElectrolyzerCombo
            value={currentEz}
            extraOptions={data?.electrolyzers}
            placeholder={t("arrangement.selectElectrolyzer")}
            onChange={(v) => {
              setElectrolyzer(v);
              setSelectedPos(null);
              setMembranePos(null);
            }}
          />
        </div>
        <Badge color="cyan">
          {t("arrangement.occupied")}: {data?.counts.occupied ?? "—"} / {data?.counts.positions ?? "—"}
        </Badge>
        <Badge color="slate">
          {t("arrangement.empty")}: {data?.counts.empty ?? "—"}
        </Badge>
        <Link href="/settings?tab=arrangements" className="text-xs font-semibold text-[var(--win-navy)] underline">
          {t("arrangement.editDefinitions")}
        </Link>
      </div>

      {boardQuery.isLoading ? (
        <div className="flex justify-center py-10">
          <Spinner />
        </div>
      ) : boardQuery.isError ? (
        <ErrorState message={(boardQuery.error as Error).message} />
      ) : !currentEz ? (
        <ErrorState message={t("arrangement.selectElectrolyzer")} />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_280px]">
          <div className="arrangement-board border-2 border-[var(--win-border-shadow)] [border-style:inset] bg-[var(--win-panel)] p-2" dir="ltr">
            {bluestar ? null : (
            <div className="mb-1 flex gap-1">
              <button type="button" className="access-nav-btn" onClick={() => toggleOrder("position")}>
                {t("fields.position")}
                {order === "position" ? (orderDir === "desc" ? " ↓" : " ↑") : ""}
              </button>
              <button type="button" className="access-nav-btn" onClick={() => toggleOrder("element")}>
                {t("fields.elementNr")}
                {order === "element" ? (orderDir === "desc" ? " ↓" : " ↑") : ""}
              </button>
            </div>
            )}
            {bluestar ? (
              <BluestarStack
                cells={cells.map((cell) => ({
                  position: cell.position,
                  elementNr: cell.element_nr,
                  anodeNr: cell.anode_nr,
                  cathodeNr: cell.cathode_nr,
                  membraneType: cell.membrane_type,
                  membraneNr: cell.membrane_nr,
                  occupied: cell.occupied,
                  selected: selectedPos === cell.position && membranePos !== cell.position,
                  membraneSelected: membranePos === cell.position,
                }))}
                onSelect={(position) => {
                  setSelectedPos(position);
                  setMembranePos(null);
                }}
                onSelectMembrane={(position) => {
                  setSelectedPos(position);
                  setMembranePos(position);
                }}
              />
            ) : (
            <div className="cl-grid">
              {ordered.map((cell) => (
                <button
                  key={cell.position}
                  type="button"
                  onClick={() => setSelectedPos(cell.position)}
                  className={`min-h-[54px] border px-1 py-0.5 text-center text-[10px] leading-tight ${
                    selectedPos === cell.position
                      ? "border-[var(--win-navy)] bg-[var(--win-navy)] text-white"
                      : cell.occupied
                        ? "border-[#6a9a6a] bg-[#dff0df] text-black"
                        : "border-[var(--win-border-shadow)] bg-[var(--win-face)] text-[var(--win-muted)]"
                  }`}
                  title={
                    cell.occupied
                      ? `Pos ${cell.position}: El ${cell.element_nr || "—"} / A ${cell.anode_nr || "—"} / C ${cell.cathode_nr || "—"}`
                      : `Pos ${cell.position}: empty`
                  }
                >
                  <div className="font-bold">{cell.position}</div>
                  <div className="truncate">{cell.occupied ? cell.element_nr || "•" : "—"}</div>
                </button>
              ))}
            </div>
            )}
          </div>

          <aside className="border-2 border-[var(--win-border-shadow)] [border-style:outset] bg-[var(--win-face)] p-3 text-xs">
            <div className="mb-2 font-bold text-[var(--win-navy)]">{t("arrangement.cellDetails")}</div>
            {!selected ? (
              <p className="text-[var(--win-muted)]">{t("arrangement.clickCell")}</p>
            ) : (
              <dl className="space-y-1.5">
                <div>
                  <dt className="font-bold">{t("fields.position")}</dt>
                  <dd>{selected.position}</dd>
                </div>
                <div>
                  <dt className="font-bold">{bluestar ? t("arrangement.piece") : t("fields.elementNr")}</dt>
                  <dd>{selected.element_nr || "—"}</dd>
                </div>
                <div>
                  <dt className="font-bold">{t("fields.anodeNr")}</dt>
                  <dd>{selected.anode_nr || "—"}</dd>
                </div>
                <div>
                  <dt className="font-bold">{t("fields.cathodeNr")}</dt>
                  <dd>{selected.cathode_nr || "—"}</dd>
                </div>
                <div>
                  <dt className="font-bold">{t("fields.membraneType")}</dt>
                  <dd>{selected.membrane_type || "—"}</dd>
                </div>
                <div>
                  <dt className="font-bold">{t("fields.membraneNr")}</dt>
                  <dd>{selected.membrane_nr || "—"}</dd>
                </div>
                <div>
                  <dt className="font-bold">{t("fields.assemblyDate")}</dt>
                  <dd>{formatDate(selected.assembly_date)}</dd>
                </div>
                <div>
                  <dt className="font-bold">{t("fields.commissioningDate")}</dt>
                  <dd>{formatDate(selected.commissioning_date)}</dd>
                </div>
                <div>
                  <dt className="font-bold">{t("fields.decommissioningDate")}</dt>
                  <dd>{formatDate(selected.decommissioning_date)}</dd>
                </div>
                {selected.element_id ? (
                  <Link
                    href={`/elements/assembly?element_nr=${encodeURIComponent(selected.element_nr || "")}`}
                    className="mt-2 inline-block font-semibold text-[var(--win-navy)] underline"
                  >
                    {t("menus.assemblyData")}
                  </Link>
                ) : null}
              </dl>
            )}

            {bluestar && membranePos != null && selected ? (
              selected.element_id ? (
                <MembraneGapForm
                  key={`${selected.element_id}-${membranePos}`}
                  elementId={selected.element_id}
                  onSaved={() => void boardQuery.refetch()}
                />
              ) : (
                <p className="mt-3 text-[var(--win-muted)]">{t("arrangement.membraneNeedsPiece")}</p>
              )
            ) : null}
            {selected ? (
              <p className="mt-3 text-[11px] text-[var(--win-muted)]">{t("arrangement.editBelow")}</p>
            ) : null}

            {(data?.blocks || []).length > 0 && (
              <div className="mt-4 border-t border-[var(--win-border-shadow)] pt-2">
                <div className="mb-1 font-bold">{t("arrangement.blocks")}</div>
                <ul className="space-y-1 text-[11px]">
                  {data!.blocks.map((b) => (
                    <li key={b.id}>
                      {t("arrangement.blockLabel", {
                        block: b.block || "—",
                        start: b.start_position || "—",
                        end: b.end_position || "—",
                      })}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </aside>
        </div>
      )}
      {selected && currentEz ? (
        <ArrangementOperatorPanel electrolyzer={currentEz} position={selected.position} elementNr={selected.element_nr} />
      ) : null}
      {selected && currentEz ? (
        <CellArrangementEditor
          key={`${currentEz}-${selected.position}`}
          electrolyzer={currentEz}
          position={selected.position}
          onChanged={() => boardQuery.refetch()}
        />
      ) : null}
    </AccessFormWindow>
  );
}

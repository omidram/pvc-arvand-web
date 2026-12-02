"use client";

import { RACKS } from "@/lib/plant-topology";
import { useI18n } from "@/lib/i18n/context";

export type BluestarCell = {
  position: number;
  elementNr?: string | null;
  anodeNr?: string | null;
  cathodeNr?: string | null;
  membraneType?: string | null;
  membraneNr?: string | null;
  voltage?: number | null;
  severity?: string | null;
  occupied?: boolean;
  selected?: boolean;
};

function short(value: string | null | undefined, max = 10): string {
  const text = (value || "").trim();
  if (!text) return "";
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

function membraneLabel(cell: BluestarCell): string {
  return short(cell.membraneType, 8) || short(cell.membraneNr, 8) || "M";
}

export function BluestarStack({
  cells,
  onSelect,
}: {
  cells: BluestarCell[];
  onSelect: (position: number) => void;
}) {
  const { t } = useI18n();
  const unique = new Map<number, BluestarCell>();
  for (const cell of cells) unique.set(cell.position, cell);
  const ordered = [...unique.values()].sort((a, b) => a.position - b.position);
  const racks = RACKS.map((rack) => ({
    ...rack,
    cells: ordered.filter((cell) => cell.position >= rack.start && cell.position <= rack.end),
  })).filter((rack) => rack.cells.length > 0);
  const shown = new Set(racks.flatMap((rack) => rack.cells.map((cell) => cell.position)));
  const rest = ordered.filter((cell) => !shown.has(cell.position));
  const groups = rest.length ? [...racks, { id: "x", start: 0, end: 0, cells: rest }] : racks;

  return (
    <div className="bs-stack" dir="ltr">
      <p className="bs-note">{t("arrangement.bluestarNote")}</p>
      <div className="bs-legend">
        <span><i className="is-a" /> {t("arrangement.anodeFace")}</span>
        <span><i className="is-c" /> {t("arrangement.cathodeFace")}</span>
        <span><i className="is-m" /> {t("arrangement.membraneBetween")}</span>
      </div>
      {groups.map((rack) => (
        <section key={rack.id} className="bs-rack">
          <header>
            {rack.id === "x"
              ? t("arrangement.bluestarTitle")
              : `${t(rack.id === "1" ? "monitoring.rack1" : "monitoring.rack2")} · ${rack.start}–${rack.end}`}
          </header>
          <div className="bs-chain">
            {rack.cells.map((cell, index) => {
              const last = index === rack.cells.length - 1;
              const piece = short(cell.elementNr, 12) || "—";
              const voltage = cell.voltage != null ? Number(cell.voltage).toFixed(2) : "";
              return (
                <div key={cell.position} className="bs-unit">
                  <button
                    type="button"
                    className={`bs-plate is-${cell.severity || (cell.occupied ? "occupied" : "empty")}${cell.selected ? " is-on" : ""}`}
                    onClick={() => onSelect(cell.position)}
                    title={`${cell.position} · ${cell.elementNr || "—"} · A ${cell.anodeNr || "—"} · C ${cell.cathodeNr || "—"}`}
                  >
                    <span className="bs-face is-a">{short(cell.anodeNr, 6) || "A"}</span>
                    <span className="bs-core">
                      <em>{cell.position}</em>
                      <b>{voltage || piece}</b>
                      {voltage && cell.elementNr ? <small>{piece}</small> : null}
                    </span>
                    <span className="bs-face is-c">{short(cell.cathodeNr, 6) || "C"}</span>
                  </button>
                  {last ? null : (
                    <button
                      type="button"
                      className={`bs-mem${cell.membraneNr || cell.membraneType ? " has-mem" : ""}`}
                      onClick={() => onSelect(cell.position)}
                      title={`${t("arrangement.membraneBetween")}: ${cell.membraneType || "—"} ${cell.membraneNr || ""}`}
                    >
                      <i />
                      <small>{membraneLabel(cell)}</small>
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      ))}
    </div>
  );
}

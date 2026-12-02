"use client";

import { RACKS } from "@/lib/plant-topology";
import { useI18n } from "@/lib/i18n/context";

export type BluestarGap = {
  leftPosition: number;
  rightPosition: number;
  membraneType?: string | null;
  membraneNr?: string | null;
};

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
  membraneSelected?: boolean;
};

function short(value: string | null | undefined, max = 10): string {
  const text = (value || "").trim();
  if (!text) return "";
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

export function BluestarStack({
  cells,
  mode = "arrangement",
  gaps = [],
  onSelect,
  onSelectMembrane,
}: {
  cells: BluestarCell[];
  gaps?: BluestarGap[];
  mode?: "arrangement" | "voltage";
  onSelect: (position: number) => void;
  onSelectMembrane?: (left: number, right: number) => void;
}) {
  const { t } = useI18n();
  const unique = new Map<number, BluestarCell>();
  for (const cell of cells) unique.set(cell.position, cell);
  const ordered = [...unique.values()].sort((a, b) => a.position - b.position);
  const active = ordered.filter(
    (cell) => cell.occupied || Boolean((cell.elementNr || "").trim()) || (mode === "voltage" && cell.voltage != null),
  );
  const firstPos = active[0]?.position;
  const lastPos = active[active.length - 1]?.position;
  const nextActive = new Map<number, number>();
  for (let index = 0; index < active.length - 1; index += 1) {
    nextActive.set(active[index].position, active[index + 1].position);
  }
  const racks = RACKS.map((rack) => ({
    ...rack,
    cells: active.filter((cell) => cell.position >= rack.start && cell.position <= rack.end),
  })).filter((rack) => rack.cells.length > 0);
  const shown = new Set(racks.flatMap((rack) => rack.cells.map((cell) => cell.position)));
  const rest = active.filter((cell) => !shown.has(cell.position));
  const groups = rest.length ? [...racks, { id: "x", start: 0, end: 0, cells: rest }] : racks;
  const voltage = mode === "voltage";

  return (
    <div className={`bs-stack${voltage ? " is-voltage" : " is-arrangement"}`} dir="ltr">
      <p className="bs-note">{t("arrangement.bluestarNote")}</p>
      <div className="bs-legend">
        <span><i className="is-a" /> A · {t("arrangement.anodeFace")}</span>
        <span><i className="is-c" /> C · {t("arrangement.cathodeFace")}</span>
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
            {rack.cells.map((cell) => {
              const right = nextActive.get(cell.position);
              const gap = right == null ? undefined : gaps.find((item) => item.leftPosition === cell.position && item.rightPosition === right);
              const membraneType = gap?.membraneType || null;
              const membraneNr = gap?.membraneNr || null;
              const piece = short(cell.elementNr, 14) || "—";
              const volts = cell.voltage != null ? Number(cell.voltage).toFixed(2) : "";
              const hasMembrane = Boolean((membraneType || "").trim() || (membraneNr || "").trim());
              const end =
                cell.position === firstPos && cell.position !== lastPos
                  ? "anode"
                  : cell.position === lastPos && cell.position !== firstPos
                    ? "cathode"
                    : "both";
              const membraneBody = (
                <>
                  <b>M</b>
                  <strong>{short(membraneType, 9) || t("arrangement.membraneEmpty")}</strong>
                  {membraneNr ? <small>{short(membraneNr, 10)}</small> : null}
                </>
              );
              return (
                <div key={cell.position} className={`bs-unit${right == null ? " is-last" : ""}`}>
                  <button
                    type="button"
                    className={`bs-plate is-${end} is-${cell.severity || (cell.occupied ? "occupied" : "empty")}${cell.selected ? " is-on" : ""}`}
                    onClick={() => onSelect(cell.position)}
                    title={`${cell.position} · ${cell.elementNr || "—"} · A ${cell.anodeNr || "—"} · C ${cell.cathodeNr || "—"}`}
                  >
                    {end === "cathode" ? null : (
                      <span className="bs-face is-a">
                        <b>A</b>
                        {cell.anodeNr ? <small>{short(cell.anodeNr, 7)}</small> : null}
                      </span>
                    )}
                    <span className="bs-core">
                      <em>{cell.position}</em>
                      <b>{voltage ? volts || "—" : piece}</b>
                      {voltage && cell.elementNr ? <small>{piece}</small> : null}
                    </span>
                    {end === "anode" ? null : (
                      <span className="bs-face is-c">
                        <b>C</b>
                        {cell.cathodeNr ? <small>{short(cell.cathodeNr, 7)}</small> : null}
                      </span>
                    )}
                  </button>
                  {right == null ? <span className="bs-mem is-spacer" aria-hidden /> : voltage ? (
                    <div className={`bs-mem${hasMembrane ? " has-mem" : ""}`} aria-hidden>
                      {membraneBody}
                    </div>
                  ) : (
                    <button
                      type="button"
                      className={`bs-mem${hasMembrane ? " has-mem" : ""}${cell.membraneSelected ? " is-on" : ""}`}
                      onClick={() => (onSelectMembrane && right != null ? onSelectMembrane(cell.position, right) : onSelect(cell.position))}
                      title={`${t("arrangement.membraneBetween")}: ${membraneType || "—"} ${membraneNr || ""}`}
                    >
                      {membraneBody}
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

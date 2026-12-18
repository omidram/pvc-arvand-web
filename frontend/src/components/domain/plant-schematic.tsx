"use client";

import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import type { MonitoringCellStatus, MonitoringElectrolyzerBlock } from "@/lib/types";
import { arrangementBoardApi, monitoringApi, type CellHealthRow } from "@/lib/endpoints";
import { RACKS, TRAIN_LETTERS, electrolyzerName, isBluestarElectrolyzer, racksFor, trainOf, type TrainId } from "@/lib/plant-topology";
import { BluestarStack } from "@/components/domain/bluestar-stack";
import { useI18n } from "@/lib/i18n/context";
import { formatNumber } from "@/lib/utils";
import { MonitoringExport } from "@/components/domain/export-buttons";
import { AlertTrendButton } from "@/components/domain/alert-trend-dialog";
import { ElectrolyzerPropertiesPanel } from "@/components/domain/electrolyzer-properties";
import { CellHealthMini } from "@/components/domain/cell-health-chip";
import { useShowCellHealth } from "@/lib/use-show-cell-health";
import { secMatch } from "@/lib/sec-formula";
import { useSecFactors } from "@/lib/formulas";

type Focus = "danger" | "warning" | "ok" | null;
type View =
  | { level: "plant" }
  | { level: "train"; train: TrainId }
  | { level: "electrolyzer"; train: TrainId; name: string };

function inService(block?: MonitoringElectrolyzerBlock): boolean {
  return Boolean(block && block.online !== false && block.cell_count > 0);
}

function healthOf(block?: MonitoringElectrolyzerBlock): "ok" | "warning" | "danger" | "offline" {
  if (!inService(block) || !block) return "offline";
  if (block.danger_count > 0) return "danger";
  if (block.warning_count > 0) return "warning";
  return "ok";
}

function fmtFixed(value: number | null | undefined, digits: number): string {
  if (value == null || Number.isNaN(value)) return "—";
  return value.toFixed(digits);
}

function powerValue(kw: number | null | undefined): { scale: "mw" | "kw" | "none"; value: string } {
  if (kw == null || Number.isNaN(kw) || kw <= 0) return { scale: "none", value: "—" };
  if (kw >= 1000) return { scale: "mw", value: (kw / 1000).toFixed(2) };
  return { scale: "kw", value: String(Math.round(kw)) };
}

function gaugeArc(cx: number, cy: number, r: number, value: number): string {
  const start = -Math.PI * 0.75;
  const sweep = Math.PI * 1.5 * Math.max(0, Math.min(1, value));
  if (sweep <= 0.001) return "";
  const end = start + sweep;
  const x1 = cx + r * Math.cos(start);
  const y1 = cy + r * Math.sin(start);
  const x2 = cx + r * Math.cos(end);
  const y2 = cy + r * Math.sin(end);
  return `M ${x1} ${y1} A ${r} ${r} 0 ${sweep > Math.PI ? 1 : 0} 1 ${x2} ${y2}`;
}

/** Three rings: consumption vs expected (100% = expected, tone), load against rated kA, cell voltage. */
function StatusGauge({
  ratio,
  load,
  cellVoltage,
  tone,
}: {
  ratio: number | null;
  load: number | null;
  cellVoltage: number | null;
  tone: "ok" | "warning" | "danger" | "muted";
}) {
  const toneColor = tone === "ok" ? "#10b981" : tone === "warning" ? "#f59e0b" : tone === "danger" ? "#ef4444" : "#94a3b8";
  const rings = [
    { r: 33, value: ratio == null ? 0 : ratio / 150, color: toneColor, id: "m" },
    { r: 26, value: load == null || load <= 0 ? 0 : load / 16, color: "#0891b2", id: "l" },
    { r: 19, value: cellVoltage == null || cellVoltage <= 0 ? 0 : cellVoltage / 4, color: "#2563eb", id: "s" },
  ];
  const ticks = Array.from({ length: 11 }, (_, i) => {
    const angle = -Math.PI * 0.75 + (Math.PI * 1.5 * i) / 10;
    return { x1: 39 + 38 * Math.cos(angle), y1: 39 + 38 * Math.sin(angle), x2: 39 + (i % 5 === 0 ? 35.5 : 36.8) * Math.cos(angle), y2: 39 + (i % 5 === 0 ? 35.5 : 36.8) * Math.sin(angle), major: i % 5 === 0 };
  });
  return (
    <svg className="psm-gauge" viewBox="0 0 78 78" aria-hidden>
      {ticks.map((tick, index) => (
        <line key={index} className={tick.major ? "psm-gauge-tick is-major" : "psm-gauge-tick"} x1={tick.x1} y1={tick.y1} x2={tick.x2} y2={tick.y2} />
      ))}
      {rings.map((ring) => (
        <g key={ring.id}>
          <path className="psm-gauge-track" d={gaugeArc(39, 39, ring.r, 1)} fill="none" stroke="#e2e8f0" strokeWidth="4.5" strokeLinecap="round" />
          <path className="psm-gauge-arc" d={gaugeArc(39, 39, ring.r, ring.value)} fill="none" stroke={ring.color} strokeWidth="4.5" strokeLinecap="round" />
        </g>
      ))}
      {(() => {
        const a = -Math.PI * 0.75 + Math.PI * 1.5 * (100 / 150);
        return <line className="psm-gauge-mark" x1={39 + 29.5 * Math.cos(a)} y1={39 + 29.5 * Math.sin(a)} x2={39 + 37 * Math.cos(a)} y2={39 + 37 * Math.sin(a)} />;
      })()}
      <text className="psm-gauge-pct" x="39" y="41" textAnchor="middle" fill={ratio == null ? "#64748b" : toneColor}>
        {ratio == null ? "—" : `${Math.round(ratio)}%`}
      </text>
      <text className="psm-gauge-cap" x="39" y="50" textAnchor="middle">
        SEC
      </text>
    </svg>
  );
}
function Metric({
  kind,
  label,
  value,
}: {
  kind: "v" | "i" | "p" | "e";
  label: string;
  value: string;
}) {
  return (
    <span className={`psm-metric psm-chip-${kind}${label.includes("/") ? " is-raw" : ""}`}>
      <small>{label}</small>
      <b>{value}</b>
    </span>
  );
}

function lastVoltages(block?: MonitoringElectrolyzerBlock) {
  const cells = block?.cells || [];
  const live = cells.filter((cell) => cell.live !== false);
  const source = live.length ? live : cells;
  const volts = source.map((cell) => cell.voltage).filter((value): value is number => value != null);
  return {
    liveCount: live.length,
    lastCount: cells.length,
    stale: live.length === 0 && cells.length > 0,
    avg: volts.length ? volts.reduce((sum, value) => sum + value, 0) / volts.length : null,
    max: volts.length ? Math.max(...volts) : null,
  };
}

function cellMap(block?: MonitoringElectrolyzerBlock): Map<number, MonitoringCellStatus> {
  const map = new Map<number, MonitoringCellStatus>();
  for (const cell of block?.cells || []) {
    const position = Number(cell.position);
    if (Number.isFinite(position)) map.set(position, cell);
  }
  return map;
}

function RackMeter({ name, cells, focus }: { name?: string; cells: Map<number, MonitoringCellStatus>; focus: Focus }) {
  return (
    <div className="psm-meters">
      {racksFor(name).map((rack) => (
        <div key={rack.id} className="psm-meter" title={`Rack ${rack.id}`}>
          {Array.from({ length: rack.end - rack.start + 1 }, (_, index) => {
            const cell = cells.get(rack.start + index);
            const dim = Boolean(focus && cell && cell.severity !== focus);
            const stale = Boolean(cell && cell.live === false);
            return (
              <i
                key={rack.start + index}
                className={`psm-tick is-${cell?.severity || "empty"}${dim ? " is-dim" : ""}${stale ? " is-stale" : ""}`}
              />
            );
          })}
        </div>
      ))}
    </div>
  );
}

function Faceplate({
  name,
  block,
  focus,
  onOpen,
}: {
  name: string;
  block?: MonitoringElectrolyzerBlock;
  focus: Focus;
  onOpen: () => void;
}) {
  const { t, locale } = useI18n();
  const fa = locale === "fa";
  const secFactors = useSecFactors();
  const unit = {
    v: fa ? "ولت" : "Volt",
    ka: fa ? "کیلوآمپر" : "Kiloampere",
    mw: "Mw/hr",
    kw: fa ? "کیلووات" : "Kilowatt",
  };
  const health = healthOf(block);
  const letter = name.slice(0, -1);
  const train = name.slice(-1);
  const last = lastVoltages(block);
  const voltage = block?.avg_voltage ?? last.avg;
  const sec = secMatch(voltage, block?.current_ka, secFactors);
  const power = powerValue(block?.power_kw);
  return (
    <div
      className={`psm-face is-${health}${isBluestarElectrolyzer(name) ? " is-bluestar" : ""}`}
      role="button"
      tabIndex={0}
      onClick={onOpen}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onOpen();
        }
      }}
    >
      <div className="psm-face-top">
        <span className="psm-face-name">
          {letter}
          <sub>{train}</sub>
        </span>
        {isBluestarElectrolyzer(name) ? <span className="psm-bluestar-mark">Bluestar</span> : null}
        <span className={`psm-lamp is-${health}`} />
      </div>
      <RackMeter name={name} cells={cellMap(block)} focus={focus} />
      <div className="psm-face-body">
        <span className="psm-gauge-wrap" tabIndex={0}>
          <StatusGauge
            ratio={sec ? (sec.actualSec / sec.designSec) * 100 : null}
            load={block?.current_ka ?? null}
            cellVoltage={voltage ?? null}
            tone={sec?.tone ?? "muted"}
          />
          <span className="psm-tip" role="tooltip">
            <strong>{fa ? "شدت مصرف برق DC" : "DC power consumption (SEC)"}</strong>
            {sec ? (
              <>
                <span className="psm-tip-row is-match">
                  <i style={{ background: sec.tone === "ok" ? "#10b981" : sec.tone === "warning" ? "#f59e0b" : "#ef4444" }} />
                  {fa ? "مصرف نسبت به مورد انتظار (۱۰۰٪ = مورد انتظار)" : "Consumption vs expected (100% = expected)"}
                  <b>{fmtFixed((sec.actualSec / sec.designSec) * 100, 1)}%</b>
                </span>
                <span className="psm-tip-row">
                  <i style={{ background: "#0891b2" }} />
                  {fa ? `بار (کیلوآمپر / ${secFactors.ratedKa})` : `Load (kA / ${secFactors.ratedKa})`}
                  <b>{fmtFixed(block?.current_ka, 1)} kA</b>
                </span>
                <span className="psm-tip-row">
                  <i style={{ background: "#2563eb" }} />
                  {fa ? "ولتاژ متوسط سلول" : "Average cell voltage"}
                  <b>{fmtFixed(voltage, 3)} V</b>
                </span>
                <span className="psm-tip-sep" />
                <span className="psm-tip-row">
                  {fa ? "ولتاژ الکترولایزر" : "Electrolyzer voltage"}
                  <b>{fmtFixed(sec.electrolyzerVoltage, 1)} V</b>
                </span>
                <span className="psm-tip-row">
                  {fa ? `واقعی = ولتاژ × ${secFactors.k}` : `Actual = voltage × ${secFactors.k}`}
                  <b>{fmtFixed(sec.actualSec, 0)}</b>
                </span>
                <span className="psm-tip-row">
                  {fa ? "ولتاژ مورد انتظار" : "Expected voltage"}
                  <b>{fmtFixed(sec.designElectrolyzerVoltage, 1)} V</b>
                </span>
                <span className="psm-tip-row">
                  {fa
                    ? `مورد انتظار = (${secFactors.v0} + ${secFactors.slope} × kA/${secFactors.ratedKa}) × ${secFactors.cells} × ${secFactors.k}`
                    : `Expected = (${secFactors.v0} + ${secFactors.slope} × kA/${secFactors.ratedKa}) × ${secFactors.cells} × ${secFactors.k}`}
                  <b>{fmtFixed(sec.designSec, 0)}</b>
                </span>
                <span className="psm-tip-foot">
                  {fa ? "کیلووات‌ساعت بر تن NaOH ۱۰۰٪" : "kWh / ton NaOH 100%"} · {sec.deltaPct >= 0 ? (fa ? "مصرف اضافه " : "over by ") : (fa ? "کمتر از انتظار " : "under by ")}
                  {fmtFixed(Math.abs(sec.deltaPct), 1)}%
                </span>
              </>
            ) : (
              <span className="psm-tip-foot">{fa ? "داده ولتاژ یا کیلوآمپر موجود نیست" : "No voltage or current reading"}</span>
            )}
          </span>
        </span>
        <div className="psm-face-readout">
          <Metric kind="v" label={unit.v} value={fmtFixed(voltage, 3)} />
          <Metric kind="i" label={unit.ka} value={fmtFixed(block?.current_ka, 1)} />
          <Metric kind="p" label={power.scale === "kw" ? unit.kw : unit.mw} value={power.value} />
        </div>
      </div>
      {sec ? (
        <div className={`psm-sec is-${sec.tone}`}>
          <span className="psm-sec-col">
            <small>{fa ? "واقعی" : "Actual"}</small>
            <b>{fmtFixed(sec.actualSec, 0)}</b>
          </span>
          <span className="psm-sec-col">
            <small>{fa ? "مورد انتظار" : "Expected"}</small>
            <b>{fmtFixed(sec.designSec, 0)}</b>
          </span>
          <span className="psm-sec-col psm-sec-delta">
            <small>{fa ? "اختلاف" : "Δ"}</small>
            <b>
              {sec.deltaPct >= 0 ? "+" : ""}
              {fmtFixed(sec.deltaPct, 1)}%
            </b>
          </span>
        </div>
      ) : null}      <div className="psm-face-alerts">
        {block?.cell_count ? (
          <>
            <span className="psm-chip is-danger">{block.danger_count}</span>
            <span className="psm-chip is-warning">{block.warning_count}</span>
          </>
        ) : last.stale ? (
          <span className="psm-chip psm-chip-muted">{t("monitoring.lastReading")}</span>
        ) : block?.current_ka || block?.power_kw ? (
          <span className="psm-chip psm-chip-muted">{t("monitoring.totalsOnly")}</span>
        ) : (
          <span className="psm-chip psm-chip-muted">{t("monitoring.offline")}</span>
        )}
        <AlertTrendButton electrolyzer={name} />
      </div>
    </div>
  );
}

export function PlantSchematic({
  blocks,
  focus,
  view,
  onView,
  onOpenCell,
  onOpenTotal,
}: {
  blocks: MonitoringElectrolyzerBlock[];
  focus: Focus;
  view: View;
  onView: (view: View) => void;
  onOpenCell: (cell: Pick<MonitoringCellStatus, "electrolyzer" | "position">) => void;
  onOpenTotal: (electrolyzer: string) => void;
}) {
  const { t, locale } = useI18n();
  const fa = locale === "fa";
  const unit = {
    ka: fa ? "کیلوآمپر" : "Kiloampere",
    mw: "Mw/hr",
    kw: fa ? "کیلووات" : "Kilowatt",
  };
  const byName = useMemo(() => {
    const map = new Map<string, MonitoringElectrolyzerBlock>();
    for (const block of blocks) map.set(block.electrolyzer.toUpperCase(), block);
    return map;
  }, [blocks]);

  const trainStats = (train: TrainId) => {
    const names = TRAIN_LETTERS.map((letter) => electrolyzerName(train, letter));
    const present = names.map((name) => byName.get(name)).filter(Boolean) as MonitoringElectrolyzerBlock[];
    return {
      names,
      danger: present.reduce((sum, block) => sum + (inService(block) ? block.danger_count : 0), 0),
      warning: present.reduce((sum, block) => sum + (inService(block) ? block.warning_count : 0), 0),
      cells: present.reduce((sum, block) => sum + (inService(block) ? block.cell_count : 0), 0),
      online: present.filter((block) => inService(block)).length,
      load: present.reduce((sum, block) => sum + (inService(block) ? block.current_ka || 0 : 0), 0),
      power: present.reduce((sum, block) => sum + (inService(block) ? block.power_kw || 0 : 0), 0),
      energy: present.reduce((sum, block) => sum + (inService(block) ? block.energy_kwh_24h || 0 : 0), 0),
    };
  };

  return (
    <section className="psm">
      <div className="psm-crumb">
        <button type="button" onClick={() => onView({ level: "plant" })}>
          {t("monitoring.plant")}
        </button>
        {view.level !== "plant" ? (
          <>
            <span>/</span>
            <button type="button" onClick={() => onView({ level: "train", train: view.train })}>
              {t(view.train === "1" ? "monitoring.train1" : "monitoring.train2")}
            </button>
          </>
        ) : null}
        {view.level === "electrolyzer" ? (
          <>
            <span>/</span>
            <strong>{view.name}</strong>
          </>
        ) : null}
        <span className="psm-export">
          {view.level === "plant" ? <MonitoringExport scope="plant" filenameBase="monitoring-plant" /> : null}
          {view.level === "train" ? (
            <MonitoringExport scope="train" train={view.train} filenameBase={`monitoring-train-${view.train}`} />
          ) : null}
          {view.level === "electrolyzer" ? (
            <MonitoringExport scope="electrolyzer" electrolyzer={view.name} filenameBase={`monitoring-${view.name}`} />
          ) : null}
        </span>
      </div>

      {view.level === "plant" ? (
        <div className="psm-trains">
          {(["1", "2"] as const).map((train) => {
            const stats = trainStats(train);
            const trainPower = powerValue(stats.power);
            return (
              <article key={train} className="psm-train">
                <header className="psm-train-head">
                  <div>
                    <div className="psm-kicker">{train === "1" ? "081" : "082"}</div>
                    <h3>{t(train === "1" ? "monitoring.train1" : "monitoring.train2")}</h3>
                  </div>
                  <button type="button" className="psm-enter" onClick={() => onView({ level: "train", train })}>
                    {t("monitoring.openTrain")}
                  </button>
                </header>
                <div className="psm-train-stats">
                  <span className="psm-chip psm-chip-muted psm-train-summary">
                    {t("monitoring.trainSummary", {
                      online: stats.online,
                      cells: stats.cells,
                      danger: stats.danger,
                      warning: stats.warning,
                    })}
                  </span>
                  <div className="psm-train-metrics">
                    <Metric kind="i" label={unit.ka} value={stats.load > 0 ? stats.load.toFixed(1) : "—"} />
                    <Metric kind="p" label={trainPower.scale === "kw" ? unit.kw : unit.mw} value={trainPower.value} />
                    <Metric kind="e" label="Mw/day" value={stats.energy > 0 ? (stats.energy / 1000).toFixed(1) : "—"} />
                  </div>
                </div>
                <div className="psm-train-export">
                  <MonitoringExport scope="train" train={train} filenameBase={`monitoring-train-${train}`} />
                </div>
                <div className="psm-elo-grid">
                  {stats.names.map((name) => (
                    <Faceplate
                      key={name}
                      name={name}
                      block={byName.get(name)}
                      focus={focus}
                      onOpen={() => onView({ level: "electrolyzer", train, name })}
                    />
                  ))}
                </div>
              </article>
            );
          })}
        </div>
      ) : null}

      {view.level === "train" ? (
        <article className="psm-train is-open">
          <header className="psm-train-head">
            <div>
              <div className="psm-kicker">{view.train === "1" ? "081" : "082"}</div>
              <h3>{t(view.train === "1" ? "monitoring.train1" : "monitoring.train2")}</h3>
            </div>
            <button type="button" className="psm-enter" onClick={() => onView({ level: "plant" })}>
              {t("monitoring.backPlant")}
            </button>
          </header>
          <div className="psm-train-export">
            <MonitoringExport scope="train" train={view.train} filenameBase={`monitoring-train-${view.train}`} />
          </div>
          <div className="psm-elo-grid is-large">
            {TRAIN_LETTERS.map((letter) => {
              const name = electrolyzerName(view.train, letter);
              return (
                <Faceplate
                  key={name}
                  name={name}
                  block={byName.get(name)}
                  focus={focus}
                  onOpen={() => onView({ level: "electrolyzer", train: view.train, name })}
                />
              );
            })}
          </div>
        </article>
      ) : null}

      {view.level === "electrolyzer" ? (
        <ElectrolyzerMimic
          name={view.name}
          block={byName.get(view.name)}
          focus={focus}
          onOpenCell={onOpenCell}
          onOpenTotal={() => onOpenTotal(view.name)}
          onBack={() => onView({ level: "train", train: view.train })}
        />
      ) : null}
    </section>
  );
}

function ElectrolyzerMimic({
  name,
  block,
  focus,
  onOpenCell,
  onOpenTotal,
  onBack,
}: {
  name: string;
  block?: MonitoringElectrolyzerBlock;
  focus: Focus;
  onOpenCell: (cell: Pick<MonitoringCellStatus, "electrolyzer" | "position">) => void;
  onOpenTotal: () => void;
  onBack: () => void;
}) {
  const { t } = useI18n();
  const showHealth = useShowCellHealth();
  const cells = cellMap(block);
  const train = trainOf(name);
  const last = lastVoltages(block);
  const gapQuery = useQuery({
    queryKey: ["arrangement-board", name, "gaps"],
    queryFn: () => arrangementBoardApi.get(name),
    enabled: isBluestarElectrolyzer(name),
    staleTime: 60_000,
  });
  const healthQuery = useQuery({
    queryKey: ["monitoring", "cell-health-board", name],
    queryFn: () => monitoringApi.cellHealthBoard({ electrolyzer: name }),
    enabled: showHealth,
    staleTime: 60_000,
  });
  const healthByPos = useMemo(() => {
    const map = new Map<number, CellHealthRow>();
    for (const row of healthQuery.data?.cells || []) {
      const position = Number(row.position);
      if (Number.isFinite(position)) map.set(position, row);
    }
    return map;
  }, [healthQuery.data]);
  const healthSummary = healthQuery.data?.summary;

  return (
    <article className="psm-elo">
      <header className="psm-elo-head">
        <div>
          <div className="psm-kicker">{train === "1" ? "081" : "082"}</div>
          <h3>
            {name.slice(0, -1)}
            <sub>{name.slice(-1)}</sub>
          </h3>
        </div>
        <div className="psm-elo-actions">
          <button type="button" className="psm-enter" onClick={onOpenTotal}>
            {t("monitoring.electrolyzerHistory")}
          </button>
          <button type="button" className="psm-enter" onClick={onBack}>
            {t("monitoring.backTrain")}
          </button>
        </div>
      </header>
      <div className="psm-flow">
        <span>{t("monitoring.flowRectifier")}</span>
        <i />
        <span>{name}</span>
        <i />
        <span>{isBluestarElectrolyzer(name) ? t("monitoring.bluestarFlow") : t("monitoring.flowCells")}</span>
      </div>
      {isBluestarElectrolyzer(name) ? (
        <BluestarStack
          mode="voltage"
          gaps={(gapQuery.data?.gaps || []).map((gap) => ({
            leftPosition: gap.left_position,
            rightPosition: gap.right_position,
            membraneType: gap.membrane_type,
            membraneNr: gap.membrane_nr,
          }))}
          cells={Array.from({ length: RACKS[1].end }, (_, index) => {
            const position = index + 1;
            const cell = cells.get(position);
            return {
              position,
              elementNr: cell?.element_nr,
              anodeNr: cell?.anode_nr,
              cathodeNr: cell?.cathode_nr,
              membraneType: cell?.membrane_type,
              membraneNr: cell?.membrane_nr,
              voltage: cell?.voltage,
              severity: cell?.severity,
              occupied: Boolean(cell?.element_nr || cell?.voltage != null),
            };
          })}
          onSelect={(position) => onOpenCell({ electrolyzer: name, position: String(position) })}
        />
      ) : (
      <div className="psm-racks">
        {RACKS.map((rack) => {
          let live = 0;
          let lastKnown = 0;
          for (let position = rack.start; position <= rack.end; position += 1) {
            const cell = cells.get(position);
            if (!cell) continue;
            if (cell.live === false) lastKnown += 1;
            else live += 1;
          }
          const rackLive = (block?.racks || []).find((item) => item.id === rack.id);
          return (
            <section key={rack.id} className="psm-rack">
              <header>
                <strong>{t(rack.id === "1" ? "monitoring.rack1" : "monitoring.rack2")}</strong>
                <span>
                  {rack.start}–{rack.end}
                  {" · "}
                  {live
                    ? t("monitoring.liveCount", { count: live })
                    : t("monitoring.lastReadingCount", { count: lastKnown })}
                  {rackLive?.power_kw != null ? ` · ${formatNumber(rackLive.power_kw / 1000, 2)} Mw/hr` : ""}
                  {rackLive?.energy_kwh_24h != null && rackLive.energy_kwh_24h > 0
                    ? ` · ${formatNumber(rackLive.energy_kwh_24h / 1000, 1)} Mw/day`
                    : ""}
                </span>
              </header>
              <div className="psm-cells">
                {Array.from({ length: rack.end - rack.start + 1 }, (_, index) => {
                  const position = rack.start + index;
                  const cell = cells.get(position);
                  const health = showHealth ? healthByPos.get(position) : undefined;
                  const stale = Boolean(cell && cell.live === false);
                  const dim = Boolean(focus && cell && cell.severity !== focus);
                  const healthTitle = health
                    ? `${t("monitoring.healthScore")} ${health.health_score ?? "—"} · ${t(`monitoring.healthStatus.${health.status}`)}${health.reasons[0] ? ` · ${health.reasons[0]}` : ""}`
                    : undefined;
                  return (
                    <button
                      key={position}
                      type="button"
                      className={`psm-cell is-${cell?.severity || "empty"}${dim ? " is-dim" : ""}${stale ? " is-stale" : ""}${health ? ` has-health is-h-${health.status}` : ""}`}
                      title={
                        cell
                          ? `${name}-${String(position).padStart(3, "0")}  ${cell.voltage != null ? `${Number(cell.voltage).toFixed(3)} V` : ""}${stale ? ` · ${t("monitoring.lastReading")}` : ""}${healthTitle ? ` · ${healthTitle}` : ""}`
                          : `${name}-${String(position).padStart(3, "0")} · ${t("monitoring.openHistory")}`
                      }
                      onClick={() => onOpenCell({ electrolyzer: name, position: String(position) })}
                    >
                      <em>{position}</em>
                      <b>{cell?.voltage != null ? Number(cell.voltage).toFixed(2) : ""}</b>
                      {health ? (
                        <CellHealthMini score={health.health_score} status={health.status} title={healthTitle} />
                      ) : null}
                    </button>
                  );
                })}
              </div>
            </section>
          );
        })}
      </div>
      )}
      <div className="psm-elo-stats psm-elo-stats-below">
        <span className="psm-elo-stat">
          <small>{last.stale ? t("monitoring.lastReading") : t("monitoring.liveCells")}</small>
          <b>{last.stale ? last.lastCount : (block?.cell_count ?? 0)}</b>
        </span>
        <span className="psm-elo-stat">
          <small>{t("monitoring.avgV")}</small>
          <b>{formatNumber(block?.avg_voltage ?? last.avg, 3)}</b>
        </span>
        <span className="psm-elo-stat">
          <small>{t("monitoring.maxV")}</small>
          <b>{formatNumber(block?.max_voltage ?? last.max, 3)}</b>
        </span>
        <span className="psm-elo-stat is-load">
          <small>{t("monitoring.loadKa")}</small>
          <b>{formatNumber(block?.current_ka, 2)}</b>
        </span>
        <span className="psm-elo-stat is-power is-raw">
          <small>{t("monitoring.powerKw")}</small>
          <b>{formatNumber(block?.power_kw != null ? block.power_kw / 1000 : null, 2)}</b>
        </span>
        <span className="psm-elo-stat is-energy is-raw">
          <small>{t("monitoring.energyKwh24h")}</small>
          <b>{formatNumber(block?.energy_kwh_24h != null ? block.energy_kwh_24h / 1000 : null, 1)}</b>
        </span>
        <span className="psm-count is-danger">{block?.danger_count ?? 0}</span>
        <span className="psm-count is-warning">{block?.warning_count ?? 0}</span>
        <AlertTrendButton electrolyzer={name} />
        <span className="psm-count is-ok">{block?.ok_count ?? 0}</span>
        {showHealth && healthSummary ? (
          <span className="psm-elo-health-legend" title={t("monitoring.healthTitle")}>
            <span className="ch-count-pill is-ok" title={t("monitoring.healthOk")}>
              {healthSummary.ok}
            </span>
            <span className="ch-count-pill is-watch" title={t("monitoring.healthWatch")}>
              {healthSummary.watch}
            </span>
            <span className="ch-count-pill is-investigate" title={t("monitoring.healthInvestigate")}>
              {healthSummary.investigate}
            </span>
            <span className="ch-count-pill is-critical" title={t("monitoring.healthCritical")}>
              {healthSummary.critical}
            </span>
          </span>
        ) : null}
      </div>
      <div className="psm-train-export">
        <MonitoringExport scope="electrolyzer" electrolyzer={name} filenameBase={`monitoring-${name}`} />
      </div>
      <ElectrolyzerPropertiesPanel name={name} />
    </article>
  );
}

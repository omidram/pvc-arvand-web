"use client";

import Link from "next/link";
import { useId, useState, type ComponentType, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowRight, Banknote, Gauge, UserRound, Zap } from "lucide-react";
import { settingsApi } from "@/lib/endpoints";
import type { DashboardVoltageStats } from "@/lib/types";
import { TRAIN_LETTERS, electrolyzerName, formatElectrolyzer, type TrainId } from "@/lib/plant-topology";
import { VoltageGauge } from "@/components/domain/voltage-gauge";
import { ProductionCard } from "@/components/domain/production-card";
import { CardHistoryButton } from "@/components/domain/card-history";
import { useI18n } from "@/lib/i18n/context";
import { formatDate, formatNumber } from "@/lib/utils";
import { useFormula } from "@/lib/formulas";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

/** 24 electrolyzers x 14.85 kA. */
const DESIGN_CAPACITY_KA = 356.4;

const TOOLTIP_STYLE = {
  background: "rgba(15, 23, 42, 0.92)",
  border: "none",
  borderRadius: 10,
  fontSize: 12,
  color: "#f8fafc",
  boxShadow: "0 8px 24px rgba(15,23,42,0.3)",
};

function hasLiveTotals(voltage?: DashboardVoltageStats | null): boolean {
  if (!voltage) return false;
  return (
    voltage.cell_count > 0 ||
    (voltage.plant_total_ka != null && voltage.plant_total_ka > 0) ||
    (voltage.plant_energy_kwh_24h != null && voltage.plant_energy_kwh_24h > 0) ||
    (voltage.online_count != null && voltage.online_count > 0) ||
    Boolean(voltage.shift_rotation) ||
    Boolean(voltage.trains && voltage.trains.some((row) => (row.ka ?? 0) > 0 || (row.in_service ?? 0) > 0))
  );
}

function trainLine(live: DashboardVoltageStats, train: TrainId) {
  const names = new Set(TRAIN_LETTERS.map((letter) => electrolyzerName(train, letter)));
  const present = live.electrolyzers.filter((row) => names.has(formatElectrolyzer(row.electrolyzer)));
  const serving = (row: (typeof present)[number]) => row.online === true;
  const online = present.filter(serving).length;
  const reported = live.trains?.find((row) => row.train === train);
  const fromReport = reported != null && ((reported.ka ?? 0) > 0 || (reported.in_service ?? 0) > 0 || reported.on != null);
  return {
    train,
    online: fromReport ? reported?.in_service ?? online : online,
    total: names.size,
    ka: fromReport ? reported?.ka ?? 0 : present.reduce((sum, row) => sum + (serving(row) ? row.current_ka || 0 : 0), 0),
    kwh: present.reduce((sum, row) => sum + (serving(row) ? row.energy_kwh_24h || 0 : 0), 0),
    danger: present.reduce((sum, row) => sum + (serving(row) ? row.danger_count || 0 : 0), 0),
    warning: present.reduce((sum, row) => sum + (serving(row) ? row.warning_count || 0 : 0), 0),
    names,
  };
}

function alertRows(live: DashboardVoltageStats, train: TrainId | "plant", severity: "danger" | "warning") {
  const names = train === "plant" ? null : new Set(TRAIN_LETTERS.map((letter) => electrolyzerName(train, letter)));
  return (live.alerts || []).filter(
    (row) => row.severity === severity && (names == null || names.has(formatElectrolyzer(row.electrolyzer))),
  );
}

function AlertList({ rows }: { rows: NonNullable<DashboardVoltageStats["alerts"]> }) {
  if (!rows.length) return null;
  return (
    <div className="dv-alert-list">
      {rows.map((row, index) => (
        <div key={`${row.electrolyzer}-${row.position}-${row.element_nr}-${index}`} className={`dv-alert-row is-${row.severity}`}>
          <b>
            {formatElectrolyzer(row.electrolyzer)}-{row.position || "—"}
          </b>
          <span>{row.element_nr || "—"}</span>
          <em>{formatNumber(row.voltage, 3)}</em>
        </div>
      ))}
    </div>
  );
}

type KpiTone = "blue" | "violet" | "amber" | "green";

function Kpi({
  icon: Icon,
  tone,
  label,
  value,
  unit,
  meta,
  spark,
  extra,
  history,
}: {
  icon: ComponentType<{ size?: number }>;
  tone: KpiTone;
  label: string;
  value: string;
  unit?: string;
  meta?: string;
  spark?: { name: string; v: number }[];
  extra?: ReactNode;
  history?: ReactNode;
}) {
  const uid = useId().replace(/:/g, "");
  return (
    <div className={`dv-kpi dv-${tone}`}>
      {history}
      <span className="dv-kpi-icon">
        <Icon size={18} />
      </span>
      <div className="dv-kpi-label">{label}</div>
      <div className="dv-kpi-value">
        {value}
        {unit ? <span className="dv-kpi-unit">{unit}</span> : null}
      </div>
      {extra}
      {meta ? <div className="dv-kpi-meta">{meta}</div> : extra ? null : <div className="dv-kpi-meta">&nbsp;</div>}
      {spark && spark.length > 1 ? (
        <div className="dv-spark" aria-hidden>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={spark} margin={{ top: 2, right: 0, left: 0, bottom: 0 }}>
              <defs>
                <linearGradient id={`s${uid}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="currentColor" stopOpacity={0.45} />
                  <stop offset="100%" stopColor="currentColor" stopOpacity={0} />
                </linearGradient>
              </defs>
              <Area type="monotone" dataKey="v" stroke="currentColor" strokeWidth={2} fill={`url(#s${uid})`} isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      ) : null}
    </div>
  );
}

/** Always-visible load / energy strip for Main Menu / Overview. */
export function VoltageReportPanel({
  voltage,
  compact = false,
  loading = false,
  error = null,
}: {
  voltage?: DashboardVoltageStats | null;
  compact?: boolean;
  loading?: boolean;
  error?: string | null;
}) {
  const { t, locale } = useI18n();
  const fa = locale === "fa";
  const U = { mw: "Mw/hr", mwDay: "Mw/day", v: fa ? "ولت" : "Volt", ka: fa ? "کیلوآمپر" : "Kiloampere" };
  const uid = useId().replace(/:/g, "");
  const [span, setSpan] = useState<"day" | "week" | "month">("day");
  const [openAlert, setOpenAlert] = useState<string | null>(null);
  const toggleAlert = (key: string) => setOpenAlert((current) => (current === key ? null : key));
  const designKa = useFormula("unit_capacity", "design_ka", DESIGN_CAPACITY_KA);
  const lossFactor = useFormula("electricity_cost", "loss_factor", 1.02);
  const auxiliaryMw = useFormula("electricity_cost", "auxiliary_mw", 4.16);
  const hoursDay = useFormula("report_periods", "hours_day", 24);
  const hoursWeek = useFormula("report_periods", "hours_week", 168);
  const hoursMonth = useFormula("report_periods", "hours_month", 720);
  const priceQuery = useQuery({ queryKey: ["settings"], queryFn: settingsApi.get, staleTime: 15_000 });
  const price = priceQuery.data?.electricity_price_per_kw;
  const spanPick = () => (
    <div className="dv-span" role="group">
      {(["day", "week", "month"] as const).map((key) => (
        <button key={key} type="button" className={span === key ? "is-on" : ""} onClick={() => setSpan(key)}>
          {t(key === "day" ? "dashboard.spanDay" : key === "week" ? "dashboard.spanWeek" : "dashboard.spanMonth")}
        </button>
      ))}
    </div>
  );

  if (loading && !voltage) {
    return (
      <section className={`dash-voltage-report ${compact ? "is-compact" : ""}`}>
        <h2 className="dash-voltage-title">{t("dashboard.voltageReport")}</h2>
        <p className="dash-voltage-sub">{t("dashboard.loading")}</p>
      </section>
    );
  }

  if (error && !voltage) {
    return (
      <section className={`dash-voltage-report ${compact ? "is-compact" : ""}`}>
        <h2 className="dash-voltage-title">{t("dashboard.voltageReport")}</h2>
        <p className="dash-voltage-sub" style={{ color: "#a10000" }}>
          {error}
        </p>
      </section>
    );
  }

  if (!hasLiveTotals(voltage)) {
    return (
      <section className={`dash-voltage-report ${compact ? "is-compact" : ""}`}>
        <div className="dash-voltage-head">
          <div>
            <h2 className="dash-voltage-title">{t("dashboard.voltageReport")}</h2>
            <p className="dash-voltage-sub">{t("dashboard.noVoltageGaugeData")}</p>
          </div>
          <Link href="/monitoring" className="dash-voltage-link">
            {t("dashboard.openMonitoring")}
            <ArrowRight size={14} />
          </Link>
        </div>
      </section>
    );
  }

  const live = voltage!;
  const barData = live.electrolyzers.map((e) => ({
    name: e.electrolyzer,
    ka: Number((e.current_ka ?? 0).toFixed(1)),
  }));
  const maxKa = Math.max(1, ...barData.map((d) => d.ka));
  const spark = barData.map((d) => ({ name: d.name, v: d.ka }));
  const healthTotal = Math.max(1, live.ok_count + live.warning_count + live.danger_count);
  const health = [
    { key: "ok", name: t("monitoring.legendOk"), value: live.ok_count, color: "#10b981" },
    { key: "warning", name: t("monitoring.legendWarning"), value: live.warning_count, color: "#f59e0b" },
    { key: "danger", name: t("monitoring.legendDanger"), value: live.danger_count, color: "#ef4444" },
  ];
  const okPct = Math.round((live.ok_count / healthTotal) * 100);
  // Where the highest cell is: electrolyzer, position, element number and the kA that electrolyzer carries.
  const maxCellSub =
    [
      live.max_electrolyzer ? formatElectrolyzer(live.max_electrolyzer) : null,
      live.max_position,
      live.max_element_nr ? t("dashboard.maxCellElement", { nr: live.max_element_nr }) : null,
      live.max_electrolyzer_ka != null ? `${formatNumber(live.max_electrolyzer_ka, 1)} ${U.ka}` : null,
    ]
      .filter(Boolean)
      .join(" · ") || undefined;
  // Design capacity of the cell room: 24 electrolyzers x 14.85 kA = 356.4 kA.
  // Company plan: a percent of the standard capacity (e.g. 90% of 356.4 kA), set in Settings.
  const planPct = priceQuery.data?.capacity_target_pct ?? null;
  const targetKa = planPct != null && planPct > 0 ? (designKa * planPct) / 100 : null;
  const planGap = targetKa != null && live.plant_total_ka != null ? live.plant_total_ka - targetKa : null;
  const hasPlan = targetKa != null;
  const capBase = targetKa ?? designKa;
  const capPct = live.plant_total_ka != null ? (live.plant_total_ka / capBase) * 100 : null;
  const designPct = live.plant_total_ka != null && designKa > 0 ? (live.plant_total_ka / designKa) * 100 : null;
  const capTone = !hasPlan ? "none" : capPct == null ? "none" : capPct >= 100 ? "good" : capPct >= 85 ? "warn" : "bad";
  const capFill = Math.min(100, Math.max(0, ((live.plant_total_ka ?? 0) / designKa) * 100));
  const capMark = Math.min(100, Math.max(0, ((targetKa ?? 0) / designKa) * 100));
  const trains = (["1", "2"] as const).map((train) => trainLine(live, train));
  // Daily kW is that day's stack voltage × one shift kA. Week and month are the mean of those daily samples.
  const spanKw = span === "day" ? live.plant_power_kw : span === "month" ? live.plant_power_kw_30d : live.plant_power_kw_7d;
  const avgMw = spanKw != null ? spanKw / 1000 : null;
  // ((MW × 1.02 + 4.16 MW auxiliary) × hours) × 1000 = kWh. Hours: day 24, week 168, month 720.
  const hours = span === "day" ? hoursDay : span === "week" ? hoursWeek : hoursMonth;
  const periodCost = price != null && price > 0 && avgMw != null ? (avgMw * lossFactor + auxiliaryMw) * hours * 1000 * price : null;

  return (
    <section className={`dash-voltage-report dv ${compact ? "is-compact" : ""}`}>
      <div className="dash-voltage-head dv-head">
        <div>
          <h2 className="dash-voltage-title">
            <span className="dv-live-dot" aria-hidden />
            {t("dashboard.voltageReport")}
          </h2>
          {live.report_date || live.shift_rotation ? (
            <p className="dash-voltage-sub">
              {live.report_date ? formatDate(live.report_date) : ""}
              {live.report_date && live.shift_rotation ? " · " : ""}
              {live.shift_rotation || ""}
            </p>
          ) : null}
          {live.shift_supervisor ? (
            <p className="dv-reporter">
              <UserRound size={13} aria-hidden />
              <span>{t("dashboard.reportedBy")}</span>
              <b>{live.shift_supervisor}</b>
            </p>
          ) : null}
        </div>
        <Link href="/monitoring" className="dash-voltage-link">
          {t("dashboard.openMonitoring")}
          <ArrowRight size={14} />
        </Link>
      </div>

      <div className="dv-board">
        <Kpi
          icon={Zap}
          tone="blue"
          label={t("dashboard.plantTotalLoad")}
          value={live.plant_total_ka != null ? formatNumber(live.plant_total_ka, 1) : "—"}
          unit={U.ka}
          spark={spark}
          history={<CardHistoryButton card="plant_ka" title={t("dashboard.plantTotalLoad")} />}
        />
        <div className={`dv-kpi dv-amber dv-cap is-${capTone}`}>
          <CardHistoryButton card="capacity" title={t("dashboard.unitCapacity")} />
          <span className="dv-kpi-icon">
            <Gauge size={18} />
          </span>
          <div className="dv-kpi-label">{t("dashboard.unitCapacity")}</div>
          <div className="dv-kpi-value">
            {capPct != null ? formatNumber(capPct, 1) : "—"}
            <span className="dv-kpi-unit">{t(hasPlan ? "dashboard.capOfPlan" : "dashboard.capOfStandard")}</span>
          </div>
          {hasPlan && planGap != null ? (
            <div className={`dv-cap-chip ${planGap < 0 ? "is-below" : "is-above"}`}>
              <span aria-hidden>{planGap < 0 ? "\u25BC" : "\u25B2"}</span>
              {t(planGap < 0 ? "dashboard.capGapBelow" : "dashboard.capGapAbove", { gap: formatNumber(Math.abs(planGap), 1) })}
            </div>
          ) : (
            <div className="dv-cap-chip is-none">{t("dashboard.capacityNoPlan")}</div>
          )}
          <div className="dv-cap-track" role="img" aria-label={t("dashboard.unitCapacity")}>
            <i className="dv-cap-fill" style={{ width: `${capFill}%` }} />
            {hasPlan ? (
              <span className="dv-cap-mark" style={{ left: `${capMark}%` }}>
                <em>{formatNumber(planPct ?? 0, 0)}%</em>
              </span>
            ) : null}
          </div>
          <div className="dv-cap-stats">
            <div>
              <b>{live.plant_total_ka != null ? formatNumber(live.plant_total_ka, 1) : "\u2014"}</b>
              <span>{t("dashboard.capNow")}</span>
            </div>
            <div>
              <b>{hasPlan ? formatNumber(targetKa ?? 0, 1) : "\u2014"}</b>
              <span>{t("dashboard.capPlanTarget")}</span>
            </div>
            <div className="is-full" title={designPct != null && live.plant_total_ka != null ? `${formatNumber(live.plant_total_ka, 1)} / ${formatNumber(designKa, 1)} ${U.ka}` : undefined}>
              <b>{designPct != null ? `${formatNumber(designPct, 1)}%` : "—"}</b>
              <span className="is-design">
                {t("dashboard.capFull")}
                <em>{formatNumber(designKa, 1)} {U.ka}</em>
              </span>
            </div>
          </div>
          <div className="dv-kpi-meta">{U.ka}</div>
        </div>
        <Kpi
          icon={Activity}
          tone="violet"
          label={t("dashboard.plantPowerAvg")}
          value={avgMw != null ? formatNumber(avgMw, 2) : "—"}
          unit={U.mw}
          extra={spanPick()}
          history={<CardHistoryButton card="power" title={t("dashboard.plantPowerAvg")} />}
        />
        <Kpi
          icon={Banknote}
          tone="green"
          label={t("dashboard.plantPowerCost")}
          value={periodCost != null ? formatNumber(periodCost, periodCost >= 1 ? 0 : 2) : "—"}
          unit={periodCost != null ? t("dashboard.toman") : undefined}
          extra={spanPick()}
          meta={price != null && price > 0 ? t("dashboard.plantPowerCostHint", { price: formatNumber(price, price >= 1 ? 0 : 2), hours }) : undefined}
          history={<CardHistoryButton card="cost" title={t("dashboard.plantPowerCost")} />}
        />
        <div className="dv-card dv-health">
          <CardHistoryButton card="health" title={t("dashboard.healthGauge")} />
          <div className="dv-card-title">{t("dashboard.fromLive", { count: live.cell_count, els: live.online_count ?? live.electrolyzers.length })}</div>
          <div className="dv-donut">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={health}
                  dataKey="value"
                  innerRadius="68%"
                  outerRadius="95%"
                  paddingAngle={2}
                  stroke="none"
                  startAngle={90}
                  endAngle={-270}
                  isAnimationActive={false}
                >
                  {health.map((h) => (
                    <Cell key={h.key} fill={h.color} />
                  ))}
                </Pie>
                <Tooltip contentStyle={TOOLTIP_STYLE} />
              </PieChart>
            </ResponsiveContainer>
            <div className="dv-donut-center">
              <b>{okPct}%</b>
              <span>{t("monitoring.legendOk")}</span>
            </div>
          </div>
          <div className="dv-legend">
            {health.map((h) => {
              const clickable = h.key === "danger" || h.key === "warning";
              if (!clickable) {
                return (
                  <span key={h.key} className="dv-legend-item">
                    <i style={{ background: h.color }} />
                    <b>{formatNumber(h.value, 0)}</b> {h.name}
                  </span>
                );
              }
              const key = `plant:${h.key}`;
              return (
                <button
                  key={h.key}
                  type="button"
                  className={`dv-legend-item is-button ${openAlert === key ? "is-on" : ""}`}
                  disabled={h.value === 0}
                  onClick={() => toggleAlert(key)}
                >
                  <i style={{ background: h.color }} />
                  <b>{formatNumber(h.value, 0)}</b> {h.name}
                </button>
              );
            })}
          </div>
          {openAlert === "plant:danger" || openAlert === "plant:warning" ? (
            <AlertList rows={alertRows(live, "plant", openAlert.endsWith("danger") ? "danger" : "warning")} />
          ) : null}
        </div>

        <div className="dv-card dv-trains">
          <CardHistoryButton card="trains" title={`${t("monitoring.train1")} / ${t("monitoring.train2")}`} />
          {trains.map((line) => {
            const pct = line.total ? (line.online / line.total) * 100 : 0;
            return (
              <div key={line.train} className="dv-train">
                <div className="dv-train-head">
                  <span>{t(line.train === "1" ? "monitoring.train1" : "monitoring.train2")}</span>
                  <b>
                    {line.online}/{line.total}
                  </b>
                </div>
                <div className="dv-bar">
                  <i style={{ width: `${pct}%` }} />
                </div>
                <div className="dv-train-stats">
                  <span>
                    <b>{formatNumber(line.ka, 1)}</b> {U.ka}
                  </span>
                  <span>
                    <b>{formatNumber(hoursDay > 0 ? line.kwh / 1000 / hoursDay : null, 2)}</b> {U.mw}
                  </span>
                  <span>
                    <b>{formatNumber(line.kwh / 1000, 1)}</b> {U.mwDay}
                  </span>
                  <button type="button" className={`is-danger ${openAlert === `${line.train}:danger` ? "is-on" : ""}`} disabled={!line.danger} onClick={() => toggleAlert(`${line.train}:danger`)}>
                    <b>{formatNumber(line.danger, 0)}</b> {t("monitoring.legendDanger")}
                  </button>
                  <button type="button" className={`is-warning ${openAlert === `${line.train}:warning` ? "is-on" : ""}`} disabled={!line.warning} onClick={() => toggleAlert(`${line.train}:warning`)}>
                    <b>{formatNumber(line.warning, 0)}</b> {t("monitoring.legendWarning")}
                  </button>
                </div>
                {openAlert === `${line.train}:danger` || openAlert === `${line.train}:warning` ? (
                  <AlertList rows={alertRows(live, line.train, openAlert.endsWith("danger") ? "danger" : "warning")} />
                ) : null}
              </div>
            );
          })}
        </div>

        <ProductionCard plantKa={live.plant_total_ka} trains={trains.map((line) => ({ train: line.train, ka: line.ka }))} />
        <div className="dv-gauge-pair">
          <VoltageGauge
            value={live.max_voltage}
            max={live.cell_gauge_max}
            label={t("dashboard.maxCellGauge")}
            sub={maxCellSub}
            unit={U.v}
            tone={live.max_voltage != null && live.danger_limit > 0 && live.max_voltage >= live.danger_limit ? "danger" : "warning"}
            digits={3}
            history={<CardHistoryButton card="max_voltage" title={t("dashboard.maxCellGauge")} />}
          />
        </div>
      </div>

      {!compact && barData.length > 0 ? (
        <div className="dash-el-totals dv-card">
          <h3 className="dash-el-totals-title">{t("dashboard.totalByElectrolyzer")}</h3>
          <div style={{ width: "100%", height: 230 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={barData} margin={{ top: 18, right: 12, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id={`b${uid}`} x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#38bdf8" />
                    <stop offset="100%" stopColor="#2563eb" />
                  </linearGradient>
                  <linearGradient id={`h${uid}`} x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#a78bfa" />
                    <stop offset="100%" stopColor="#6d28d9" />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 6" stroke="#cbd5e1" vertical={false} />
                <XAxis dataKey="name" stroke="#475569" fontSize={11} tickLine={false} axisLine={false} />
                <YAxis stroke="#475569" fontSize={11} tickLine={false} axisLine={false} />
                <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "rgba(37,99,235,0.08)" }} />
                <Bar dataKey="ka" radius={[10, 10, 0, 0]} name={t("dashboard.plantTotalLoad")} maxBarSize={44} isAnimationActive={false}>
                  {barData.map((d) => (
                    <Cell key={d.name} fill={d.ka >= maxKa * 0.97 ? `url(#h${uid})` : `url(#b${uid})`} />
                  ))}
                  <LabelList dataKey="ka" position="top" fontSize={10} fill="#334155" />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      ) : null}
    </section>
  );
}

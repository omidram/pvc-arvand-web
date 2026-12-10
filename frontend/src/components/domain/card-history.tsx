"use client";

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { History } from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Modal } from "@/components/ui/modal";
import { DateInput } from "@/components/ui/date-input";
import { useI18n } from "@/lib/i18n/context";
import { useCalendar } from "@/lib/calendar/context";
import { JALALI_MONTHS_EN, JALALI_MONTHS_FA, gregorianToJalali, parseIsoDateParts } from "@/lib/calendar/jalali";
import { statisticsApi, type CardHistoryPoint } from "@/lib/endpoints";
import { formatNumber } from "@/lib/utils";

export type DashboardCardId =
  | "plant_ka"
  | "trains"
  | "production"
  | "capacity"
  | "health"
  | "max_voltage"
  | "power"
  | "cost";

type Series = { key: string; color: string; name: string; digits: number; stack?: string };

const SPANS = [1, 7, 30] as const;

function localISO(day: Date): string {
  const month = String(day.getMonth() + 1).padStart(2, "0");
  const date = String(day.getDate()).padStart(2, "0");
  return `${day.getFullYear()}-${month}-${date}`;
}

function tickLabel(day: string, hour: number, shamsi: boolean, fa: boolean): string {
  const clock = String(hour).padStart(2, "0");
  const parts = parseIsoDateParts(day);
  if (!parts) return `${day} ${clock}`;
  if (shamsi) {
    const jalali = gregorianToJalali(parts.year, parts.month, parts.day);
    const month = (fa ? JALALI_MONTHS_FA : JALALI_MONTHS_EN)[jalali.month - 1];
    return `${jalali.day} ${month} ${clock}`;
  }
  const stamp = new Date(parts.year, parts.month - 1, parts.day);
  const text = stamp.toLocaleDateString("en-GB", { month: "short", day: "numeric" });
  return `${text} ${clock}`;
}

function axisTick(value: number, fa: boolean): string {
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) return `${formatNumber(value / 1_000_000_000, 1)} ${fa ? "میلیارد" : "B"}`;
  if (abs >= 1_000_000) return `${formatNumber(value / 1_000_000, 1)} ${fa ? "میلیون" : "M"}`;
  if (abs >= 10_000) return `${formatNumber(value / 1_000, 0)} ${fa ? "هزار" : "k"}`;
  return formatNumber(value, abs >= 100 ? 0 : 1);
}

/** Small corner control. Opens that card's day and hour history. */
export function CardHistoryButton({ card, title }: { card: DashboardCardId; title: string }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        className="dv-history-btn"
        aria-label={t("dashboard.cardHistory")}
        title={t("dashboard.cardHistory")}
        onClick={(event) => {
          event.preventDefault();
          event.stopPropagation();
          setOpen(true);
        }}
      >
        <History size={14} strokeWidth={2.4} />
      </button>
      <CardHistoryModal open={open} card={card} title={title} onClose={() => setOpen(false)} />
    </>
  );
}

function CardHistoryModal({
  open,
  card,
  title,
  onClose,
}: {
  open: boolean;
  card: DashboardCardId;
  title: string;
  onClose: () => void;
}) {
  const { t, locale } = useI18n();
  const { isShamsi } = useCalendar();
  const fa = locale === "fa";
  const [span, setSpan] = useState<(typeof SPANS)[number]>(7);
  const [day, setDay] = useState("");
  const [hour, setHour] = useState("");
  const range = useMemo(() => {
    if (day) return { from: day, to: day };
    const end = new Date();
    const start = new Date(end);
    start.setDate(end.getDate() - (span - 1));
    return { from: localISO(start), to: localISO(end) };
  }, [day, span]);
  const query = useQuery({
    queryKey: ["dashboard-card-history", card, range.from, range.to, hour],
    queryFn: () =>
      statisticsApi.cardHistory({
        card,
        date_from: range.from,
        date_to: range.to,
        hour: hour === "" ? undefined : Number(hour),
      }),
    enabled: open,
    staleTime: 30_000,
  });
  const series = useMemo(() => seriesFor(card, t, fa), [card, t, fa]);
  const points = query.data?.points ?? [];

  return (
    <Modal open={open} onClose={onClose} title={t("dashboard.cardHistoryTitle", { title })} wide>
      <div className="dv-history">
        <div className="dv-history-filters">
          <div className="dv-span" role="group" aria-label={t("dashboard.cardHistoryDay")}>
            {SPANS.map((n) => (
              <button key={n} type="button" className={!day && span === n ? "is-on" : ""} onClick={() => { setDay(""); setSpan(n); }}>
                {t("dashboard.cardHistoryDays", { n })}
              </button>
            ))}
          </div>
          <label className="dv-history-field">
            <span>{t("dashboard.cardHistoryDay")}</span>
            <DateInput type="date" value={day} className="dv-history-date" onChange={(event) => setDay(event.target.value.slice(0, 10))} />
          </label>
          <label className="dv-history-field">
            <span>{t("dashboard.cardHistoryHour")}</span>
            <select value={hour} onChange={(event) => setHour(event.target.value)}>
              <option value="">{t("dashboard.cardHistoryAllHours")}</option>
              {Array.from({ length: 24 }, (_, clock) => (
                <option key={clock} value={String(clock)}>
                  {String(clock).padStart(2, "0")}:00
                </option>
              ))}
            </select>
          </label>
        </div>
        {card === "cost" ? <p className="dv-history-note">{t("dashboard.cardHistoryCostNote")}</p> : null}
        {query.isLoading ? <div className="dv-history-empty">{t("dashboard.loading")}</div> : null}
        {query.isError ? <div className="dv-history-empty is-error">{t("dashboard.cardHistoryEmpty")}</div> : null}
        {!query.isLoading && !query.isError && points.length === 0 ? <div className="dv-history-empty">{t("dashboard.cardHistoryEmpty")}</div> : null}
        {points.length > 0 ? (
          <>
            <div className="dv-history-stats">
              {series.map((item) => (
                <Stat key={item.key} item={item} points={points} t={t} />
              ))}
            </div>
            <div className="dv-history-chart">
              <HistoryChart series={series} points={points} fa={fa} shamsi={isShamsi} />
            </div>
            <div className="dv-history-legend">
              {series.map((item) => (
                <span key={item.key}>
                  <i style={{ background: item.color }} />
                  {item.name}
                </span>
              ))}
            </div>
            <ChangeList series={series} points={points} fa={fa} shamsi={isShamsi} t={t} />
          </>
        ) : null}
      </div>
    </Modal>
  );
}

function seriesFor(card: DashboardCardId, t: (key: string, vars?: Record<string, string | number>) => string, fa: boolean): Series[] {
  if (card === "trains") {
    return [
      { key: "train1_ka", color: "#0891b2", name: t("monitoring.train1"), digits: 1 },
      { key: "train2_ka", color: "#7c3aed", name: t("monitoring.train2"), digits: 1 },
    ];
  }
  if (card === "production") {
    return [
      { key: "cl2", color: "#16a34a", name: fa ? "کلر (تن/ساعت)" : "Chlorine (t/h)", digits: 2 },
      { key: "naoh", color: "#0284c7", name: fa ? "کاستیک (تن/ساعت)" : "Caustic (t/h)", digits: 2 },
    ];
  }
  if (card === "health") {
    return [
      { key: "ok", color: "#10b981", name: t("monitoring.legendOk"), digits: 0, stack: "health" },
      { key: "warning", color: "#f59e0b", name: t("monitoring.legendWarning"), digits: 0, stack: "health" },
      { key: "danger", color: "#ef4444", name: t("monitoring.legendDanger"), digits: 0, stack: "health" },
    ];
  }
  const one: Record<Exclude<DashboardCardId, "trains" | "production" | "health">, Series> = {
    plant_ka: { key: "plant_ka", color: "#2563eb", name: t("dashboard.plantTotalLoad"), digits: 1 },
    capacity: { key: "cap_pct", color: "#d97706", name: t("dashboard.unitCapacity"), digits: 1 },
    max_voltage: { key: "max_voltage", color: "#dc2626", name: t("dashboard.maxCellGauge"), digits: 3 },
    power: { key: "mw", color: "#7c3aed", name: t("dashboard.plantPowerAvg"), digits: 2 },
    cost: { key: "cost", color: "#047857", name: t("dashboard.plantPowerCost"), digits: 0 },
  };
  return [one[card]];
}

function Stat({
  item,
  points,
  t,
}: {
  item: Series;
  points: CardHistoryPoint[];
  t: (key: string, vars?: Record<string, string | number>) => string;
}) {
  const nums = points.map((point) => point.values[item.key]).filter((value): value is number => value != null);
  if (!nums.length) return null;
  const latest = nums[nums.length - 1];
  const first = nums[0];
  const delta = latest - first;
  const sign = delta > 0 ? "+" : "";
  return (
    <div className="dv-history-stat" style={{ ["--dv-history" as string]: item.color }}>
      <span>{item.name}</span>
      <b>{formatNumber(latest, item.digits)}</b>
      <small>
        {t("dashboard.cardHistoryMin")} {formatNumber(Math.min(...nums), item.digits)}
        {" · "}
        {t("dashboard.cardHistoryMax")} {formatNumber(Math.max(...nums), item.digits)}
        {" · "}
        {t("dashboard.cardHistoryChange")} {sign}
        {formatNumber(delta, item.digits)}
      </small>
      <i aria-hidden style={{ width: `${Math.min(100, Math.max(8, (latest / (Math.max(...nums) || 1)) * 100))}%`, background: item.color }} />
    </div>
  );
}

function HistoryChart({ series, points, fa, shamsi }: { series: Series[]; points: CardHistoryPoint[]; fa: boolean; shamsi: boolean }) {
  const rows = points.map((point) => ({
    label: tickLabel(point.day, point.hour, shamsi, fa),
    ...series.reduce<Record<string, number | null>>((acc, item) => {
      acc[item.key] = point.values[item.key] ?? null;
      return acc;
    }, {}),
  }));
  const stacked = series.some((item) => item.stack);
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={rows} margin={{ top: 12, right: 8, left: 0, bottom: 0 }}>
        <defs>
          {series.map((item) => (
            <linearGradient key={item.key} id={`h${item.key}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={item.color} stopOpacity={stacked ? 0.85 : 0.38} />
              <stop offset="100%" stopColor={item.color} stopOpacity={stacked ? 0.45 : 0.02} />
            </linearGradient>
          ))}
        </defs>
        <CartesianGrid strokeDasharray="3 6" stroke="#cbd5e1" vertical={false} />
        <XAxis dataKey="label" stroke="#64748b" fontSize={11} tickLine={false} axisLine={false} minTickGap={28} />
        <YAxis
          stroke="#64748b"
          fontSize={11}
          tickLine={false}
          axisLine={false}
          width={series[0]?.key === "cost" ? 78 : 52}
          tickFormatter={(value) => axisTick(Number(value), fa)}
        />
        <Tooltip
          content={({ active, payload, label }) => {
            if (!active || !payload?.length) return null;
            return (
              <div className="dv-history-tip">
                <b>{label}</b>
                {payload.map((row) => {
                  const item = series.find((entry) => entry.key === row.dataKey);
                  if (!item || row.value == null) return null;
                  return (
                    <span key={item.key}>
                      <i style={{ background: item.color }} />
                      {item.name}
                      <strong>{formatNumber(Number(row.value), item.digits)}</strong>
                    </span>
                  );
                })}
              </div>
            );
          }}
        />
        {series.map((item) => (
          <Area
            key={item.key}
            type="monotone"
            dataKey={item.key}
            name={item.name}
            stroke={item.color}
            strokeWidth={2.4}
            fill={`url(#h${item.key})`}
            stackId={item.stack}
            connectNulls
            isAnimationActive={false}
          />
        ))}
      </AreaChart>
    </ResponsiveContainer>
  );
}

function ChangeList({
  series,
  points,
  fa,
  shamsi,
  t,
}: {
  series: Series[];
  points: CardHistoryPoint[];
  fa: boolean;
  shamsi: boolean;
  t: (key: string, vars?: Record<string, string | number>) => string;
}) {
  const rows: { label: string; text: string }[] = [];
  for (let index = 1; index < points.length; index += 1) {
    const prev = points[index - 1];
    const current = points[index];
    const bits = series.flatMap((item) => {
      const before = prev.values[item.key];
      const after = current.values[item.key];
      if (before == null || after == null || before === after) return [];
      return [`${item.name} ${formatNumber(before, item.digits)} → ${formatNumber(after, item.digits)}`];
    });
    if (!bits.length) continue;
    rows.push({ label: tickLabel(current.day, current.hour, shamsi, fa), text: bits.join(" · ") });
  }
  const shown = rows.slice(-8).reverse();
  if (!shown.length) return null;
  return (
    <div className="dv-history-changes">
      <p>{t("dashboard.cardHistoryChange")}</p>
      <ol>
        {shown.map((row) => (
          <li key={`${row.label}-${row.text}`}>
            <b>{row.label}</b>
            <span>{row.text}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

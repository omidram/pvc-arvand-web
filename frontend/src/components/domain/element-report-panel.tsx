"use client";

import { useMemo, useState, type ReactNode } from "react";
import { InServiceBreakdown } from "@/components/domain/in-service-breakdown";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { elementDashboardApi } from "@/lib/endpoints";
import type { BoardList, BoardPallet, BoardPiece, ElementBoard, ElementDashOverview, ElementStage, WorkshopSheet } from "@/lib/types";
import { membraneStockApi, workflowApi, type AssemblyPool, type AssemblyPoolRow } from "@/lib/workflow";
import { useAuth } from "@/lib/auth/context";
import { useI18n } from "@/lib/i18n/context";
import { formatDateTime, formatDisplayedDate, formatNumber } from "@/lib/utils";
import { getCalendar } from "@/lib/calendar/runtime";
import { gregorianToJalali, jalaliMonthLength, jalaliToGregorian, toIsoDate } from "@/lib/calendar/jalali";
import { todayIsoLocal } from "@/lib/date-range";
import { ElementReportGuideButton } from "./element-report-guide";
import { MembraneUsedModal } from "./membrane-stock-panel";
import { STAGE_TONE } from "./element-dashboard-ui";

const REPORT_BEFORE: ElementStage[] = ["decommissioned", "awaiting_disassembly"];
const REPORT_AFTER: ElementStage[] = ["awaiting_qc", "ready"];
const FLOW_KINDS = ["assembled", "commissioned", "decommissioned", "disassembled", "segregated"] as const;
type FlowGrain = "day" | "week" | "month" | "year";
type FlowHit = { date: string; kind: string; element_nr: string; reason: string | null };

function bucketLabel(key: string, grain: FlowGrain): string {
  if (grain === "year") return key;
  if (grain === "month") {
    const calendar = getCalendar();
    const today = todayIsoLocal();
    const [year, month] = key.split("-").map(Number);
    if (!year || !month) return key;
    if (calendar === "shamsi") {
      const now = new Date();
      const jalali = gregorianToJalali(now.getFullYear(), now.getMonth() + 1, now.getDate());
      const current = `${jalali.year}-${String(jalali.month).padStart(2, "0")}`;
      if (key === current) return formatDisplayedDate(today);
      const last = jalaliMonthLength(year, month);
      return formatDisplayedDate(toIsoDate(jalaliToGregorian(year, month, last)));
    }
    if (key === today.slice(0, 7)) return formatDisplayedDate(today);
    const last = new Date(year, month, 0).getDate();
    return formatDisplayedDate(`${key}-${String(last).padStart(2, "0")}`);
  }
  return formatDisplayedDate(key);
}

function reasonBits(reason: string | null | undefined): string[] {
  const bits = (reason || "")
    .split(",")
    .map((bit) => bit.trim())
    .filter(Boolean);
  return bits;
}

function href(tab: string, extra: Record<string, string> = {}): string {
  return `/element-dashboard?${new URLSearchParams({ tab, ...extra }).toString()}`;
}

function pieceHref(serial: string): string {
  return `/segregation?serial_nr=${encodeURIComponent(serial)}`;
}

function elementHref(nr: string): string {
  return `/elements/assembly?element_nr=${encodeURIComponent(nr)}`;
}

function membraneHref(nr: string): string {
  return `/membranes?membrane_nr=${encodeURIComponent(nr)}`;
}

function palletHref(pallet: BoardPallet): string {
  return pallet.batch_id ? `/storage?section=coating&wf=coating:${pallet.batch_id}` : "/storage?section=coating";
}

function coatingList(focus: "coating_problem" | "mechanical_problem" | "rate_off"): string {
  return `/storage?section=coating#wf-wait-${focus}`;
}

/** Element counterpart of the voltage report: where the elements are, how worn the parts are, what is at the coater. */
export function ElementReportPanel({ compact = false }: { compact?: boolean }) {
  const { t } = useI18n();
  const { canView } = useAuth();
  const allowed = canView("elements") || canView("anodes") || canView("cathodes") || canView("membranes") || canView("storage");
  const query = useQuery({
    queryKey: ["element-dashboard", "overview"],
    queryFn: () => elementDashboardApi.overview(false),
    enabled: allowed,
    staleTime: 45_000,
    refetchInterval: 60_000,
  });
  if (!allowed) return null;

  const cls = `dash-voltage-report er-report ${compact ? "is-compact" : ""}`;
  const head = (updated?: string) => (
    <div className="dash-voltage-head">
      <div className="er-report-lead">
        <h2 className="dash-voltage-title">{t("elDash.report.title")}</h2>
        <p className="dash-voltage-sub">{t("elDash.report.sub")}</p>
        {updated ? <p className="er-updated">{updated}</p> : null}
      </div>
      <div className="er-report-actions">
        <ElementReportGuideButton compact={compact} />
        <Link href="/element-dashboard" className="dash-voltage-link">
          {t("elDash.report.open")}
          <ArrowRight size={14} />
        </Link>
      </div>
    </div>
  );

  if (query.isLoading && !query.data) {
    return (
      <section className={cls}>
        {head()}
        <p className="dash-voltage-sub">{t("elDash.loading")}</p>
      </section>
    );
  }
  if (query.isError || !query.data) {
    return (
      <section className={cls}>
        {head()}
        <p className="dash-voltage-sub" style={{ color: "#a10000" }}>
          {(query.error as Error | null)?.message || "Error"}
        </p>
      </section>
    );
  }
  return <Report data={query.data} compact={compact} cls={cls} head={head} />;
}

function vendorName(t: (path: string, vars?: Record<string, string | number | null | undefined>) => string, name: string) {
  const key = `elDash.report.vendor.${name}`;
  const label = t(key);
  return label === key ? name : label;
}

function coatingGrade(quality: string | null): "good" | "medium" | "open" {
  const text = (quality || "").trim().toLowerCase();
  if (!text) return "open";
  if (text.includes("medium") || text.includes("متوسط")) return "medium";
  if (text.includes("good") || text.includes("خوب")) return "good";
  return "open";
}

function countSide(rows: AssemblyPoolRow[], kind: "anode" | "cathode", grade?: "good" | "medium" | "open") {
  return rows.filter((row) => row.kind === kind && (grade == null || coatingGrade(row.quality) === grade)).length;
}

/** Anode and cathode counts: reusable from TAFKIK, plus purchased / recoated stock tables. */
function AssemblyStockSummary({ board }: { board?: ElementBoard }) {
  const { t, locale } = useI18n();
  const [open, setOpen] = useState(false);
  const pool = useQuery({
    queryKey: ["workflow", "assembly-pool"],
    queryFn: () => workflowApi.assemblyPool(),
    staleTime: 30_000,
  });
  const data: AssemblyPool | undefined = pool.data;
  const rows: { key: string; label: string; anode: number; cathode: number }[] = [
    { key: "good", label: t("elDash.report.stockGood"), anode: board?.stock_good?.anode ?? countSide(data?.reusable || [], "anode", "good"), cathode: board?.stock_good?.cathode ?? countSide(data?.reusable || [], "cathode", "good") },
    { key: "medium", label: t("elDash.report.stockMedium"), anode: board?.stock_medium?.anode ?? countSide(data?.reusable || [], "anode", "medium"), cathode: board?.stock_medium?.cathode ?? countSide(data?.reusable || [], "cathode", "medium") },
    { key: "purchased", label: t("assemblyStock.purchased"), anode: countSide(data?.purchased || [], "anode"), cathode: countSide(data?.purchased || [], "cathode") },
    { key: "recoated", label: t("assemblyStock.recoated"), anode: countSide(data?.recoated || [], "anode"), cathode: countSide(data?.recoated || [], "cathode") },
    { key: "unplaced", label: t("assemblyStock.unplaced"), anode: countSide(data?.unplaced || [], "anode"), cathode: countSide(data?.unplaced || [], "cathode") },
  ].filter((row) => row.key === "purchased" || row.key === "recoated" || row.key === "unplaced" || row.anode + row.cathode > 0);
  if (!rows.length) return null;
  const anodeTotal = rows.reduce((sum, row) => sum + row.anode, 0);
  const cathodeTotal = rows.reduce((sum, row) => sum + row.cathode, 0);
  return (
    <section className="er-panel">
      <h3 className="er-shop-title">
        <Link href="/elements/assembly-stock">{t("elDash.report.stockTitle")}</Link>
        <CollapseBtn open={open} onToggle={() => setOpen((v) => !v)} locale={locale} />
      </h3>
      {open ? (
      <>
      <p className="dash-voltage-sub">{t("elDash.report.stockSub")}</p>
      <table className="ed-table er-shop-table">
        <thead>
          <tr>
            <th>{t("assemblyStock.quality")}</th>
            <th className="ed-num">{t("elDash.report.anode")}</th>
            <th className="ed-num">{t("elDash.report.cathode")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key}>
              <td>
                <Link href="/elements/assembly-stock">{row.label}</Link>
              </td>
              <td className="ed-num">
                <Link href="/elements/assembly-stock">{formatNumber(row.anode, 0)}</Link>
              </td>
              <td className="ed-num">
                <Link href="/elements/assembly-stock">{formatNumber(row.cathode, 0)}</Link>
              </td>
            </tr>
          ))}
          <tr className="is-total">
            <td>
              <Link href="/elements/assembly-stock">
                <strong>{t("elDash.report.stockTotal")}</strong>
              </Link>
            </td>
            <td className="ed-num">
              <Link href="/elements/assembly-stock">
                <strong>{formatNumber(anodeTotal, 0)}</strong>
              </Link>
            </td>
            <td className="ed-num">
              <Link href="/elements/assembly-stock">
                <strong>{formatNumber(cathodeTotal, 0)}</strong>
              </Link>
            </td>
          </tr>
        </tbody>
      </table>
      <SerialStrip
        title={t("elDash.report.assemblySerials")}
        rows={[...(data?.purchased ?? []), ...(data?.recoated ?? []), ...(data?.unplaced ?? [])]}
      />
      </>
      ) : null}
    </section>
  );
}

function sourceLabel(t: (path: string, vars?: Record<string, string | number | null | undefined>) => string, row: AssemblyPoolRow) {
  if (row.source === "purchased") return t("assemblyStock.purchased");
  if (row.source === "recoated") return t("assemblyStock.recoated");
  if (row.source === "unplaced") return t("assemblyStock.unplaced");
  const grade = coatingGrade(row.quality);
  if (grade === "good") return t("elDash.report.stockGood");
  if (grade === "medium") return t("elDash.report.stockMedium");
  return t("elDash.report.stockOpen");
}

function SerialStrip({ title, rows }: { title: string; rows: AssemblyPoolRow[] }) {
  const { t } = useI18n();
  const shown = rows.slice(0, 24);
  if (!shown.length) return null;
  return (
    <div className="er-serial-strip">
      <div className="er-board-kicker">{title}</div>
      <ul className="er-board-list">
        {shown.map((row) => (
          <li key={`${row.source}-${row.kind}-${row.serial}`}>
            <span className={`er-kind is-${row.kind}`}>{row.kind === "cathode" ? "C" : "A"}</span>
            <Link href={pieceHref(row.serial)}>{row.serial}</Link>
            <span className="er-board-meta">{sourceLabel(t, row)}</span>
          </li>
        ))}
        {rows.length > shown.length ? (
          <li className="er-board-more">
            <Link href="/elements/assembly-stock">{t("elDash.report.more", { n: rows.length - shown.length })}</Link>
          </li>
        ) : null}
      </ul>
    </div>
  );
}

/** Workshop inventory in the same groups as the cell-shop paper: assembled cells, spare electrodes, coating, membranes. */
function ShopSheet({ sheet, compact }: { sheet: WorkshopSheet; compact: boolean }) {
  const { t, locale } = useI18n();
  const [open, setOpen] = useState(false);
  const [usedPick, setUsedPick] = useState<{ type: string | undefined } | null>(null);
  const pairLimit = compact ? 4 : sheet.assembled_pairs.length;
  const typeLimit = compact ? 4 : sheet.membrane_types.length;
  const coated = (kind: "anode" | "cathode") => (compact ? sheet[kind].coated.slice(0, 4) : sheet[kind].coated);
  return (
    <section className="er-panel">
      <h3 className="er-shop-title">
        <Link href={href("shop")}>{t("elDash.report.shopTitle")}</Link>
        <CollapseBtn open={open} onToggle={() => setOpen((v) => !v)} locale={locale} />
      </h3>
      {open ? (
      <>
      <p className="dash-voltage-sub">{t("elDash.report.shopSub")}</p>
      <div className="er-shop-grid">
        <table className="ed-table er-shop-table">
          <thead>
            <tr>
              <th>{t("elDash.report.assembled")}</th>
              <th className="ed-num">{t("elDash.report.assembledTotal")}</th>
            </tr>
          </thead>
          <tbody>
            {sheet.assembled_pairs.slice(0, pairLimit).map((row) => (
              <tr key={`${row.anode}-${row.cathode}`}>
                <td>
                  <Link href={href("shop", { stage: "ready" })}>
                    {t("elDash.report.assembledPair", { anode: vendorName(t, row.anode), cathode: vendorName(t, row.cathode) })}
                  </Link>
                </td>
                <td className="ed-num">
                  <Link href={href("shop", { stage: "ready" })}>{formatNumber(row.count, 0)}</Link>
                </td>
              </tr>
            ))}
            {sheet.assembled_membranes.slice(0, typeLimit).map((row) => (
              <tr key={row.type}>
                <td>
                  <Link href="/membranes">{t("elDash.report.assembledMem", { type: row.type })}</Link>
                </td>
                <td className="ed-num">
                  <Link href="/membranes">{formatNumber(row.count, 0)}</Link>
                </td>
              </tr>
            ))}
            <tr className="is-total">
              <td>
                <Link href={href("shop", { stage: "ready" })}>
                  <strong>{t("elDash.report.assembledTotal")}</strong>
                </Link>
              </td>
              <td className="ed-num">
                <Link href={href("shop", { stage: "ready" })}>
                  <strong>{formatNumber(sheet.assembled_total, 0)}</strong>
                </Link>
              </td>
            </tr>
            <tr>
              <td>
                <Link href={href("shop", { stage: "awaiting_disassembly" })}>{t("elDash.report.dismantleTitle")}</Link>
              </td>
              <td className="ed-num">
                <Link href={href("shop", { stage: "awaiting_disassembly" })}>{formatNumber(sheet.awaiting_disassembly, 0)}</Link>
              </td>
            </tr>
            <tr>
              <td>
                <button type="button" className="asm-link" onClick={() => setUsedPick({ type: undefined })}>
                  <strong>{t("membraneStock.dashTitle")}</strong>
                </button>
              </td>
              <td className="ed-num">
                <button type="button" className="asm-link" onClick={() => setUsedPick({ type: undefined })}>
                  {formatNumber(sheet.membrane_used?.total ?? 0, 0)}
                </button>
              </td>
            </tr>
            {(sheet.membrane_used?.types ?? []).slice(0, typeLimit).map((row) => (
              <tr key={`used-${row.type}`}>
                <td>
                  <button type="button" className="asm-link" onClick={() => setUsedPick({ type: row.type })}>
                    {row.type}
                  </button>
                </td>
                <td className="ed-num">
                  <button type="button" className="asm-link" onClick={() => setUsedPick({ type: row.type })}>
                    {formatNumber(row.count, 0)}
                  </button>
                </td>
              </tr>
            ))}
            <tr>
              <td>
                <Link href="/elements/assembly-stock">{t("membraneStock.dashStore")}</Link>
              </td>
              <td className="ed-num">
                <Link href="/elements/assembly-stock">{formatNumber(sheet.membrane_store?.total ?? 0, 0)}</Link>
              </td>
            </tr>
          </tbody>
        </table>

        <table className="ed-table er-shop-table">
          <thead>
            <tr>
              <th>{t("elDash.report.spareTitle")}</th>
              <th className="ed-num">{t("elDash.report.anode")}</th>
              <th className="ed-num">{t("elDash.report.cathode")}</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>
                <Link href="/elements/assembly-stock">{t("elDash.report.usable")}</Link>
              </td>
              <td className="ed-num">
                <Link href="/elements/assembly-stock">{formatNumber(sheet.anode.usable, 0)}</Link>
              </td>
              <td className="ed-num">
                <Link href="/elements/assembly-stock">{formatNumber(sheet.cathode.usable, 0)}</Link>
              </td>
            </tr>
            {Array.from(new Set([...coated("anode").map((r) => r.vendor), ...coated("cathode").map((r) => r.vendor)])).map((vendor) => (
              <tr key={vendor}>
                <td>
                  <Link href="/cartable">{t("elDash.report.coatedBy", { vendor: vendorName(t, vendor) })}</Link>
                </td>
                <td className="ed-num">
                  <Link href="/cartable">{formatNumber(sheet.anode.coated.find((r) => r.vendor === vendor)?.count ?? 0, 0)}</Link>
                </td>
                <td className="ed-num">
                  <Link href="/cartable">{formatNumber(sheet.cathode.coated.find((r) => r.vendor === vendor)?.count ?? 0, 0)}</Link>
                </td>
              </tr>
            ))}
            <tr>
              <td>
                <Link href={href("parts", { kind: "anode" })}>{t("elDash.report.trainLm")}</Link>
              </td>
              <td className="ed-num">
                <Link href={href("parts", { kind: "anode" })}>{formatNumber(sheet.anode.train_lm, 0)}</Link>
              </td>
              <td className="ed-num">
                <Link href={href("parts", { kind: "cathode" })}>{formatNumber(sheet.cathode.train_lm, 0)}</Link>
              </td>
            </tr>
            <tr>
              <td>
                <Link href="/storage">{t("elDash.report.awaitingCheck")}</Link>
              </td>
              <td className="ed-num">
                <Link href="/storage">{formatNumber(sheet.anode.awaiting_check, 0)}</Link>
              </td>
              <td className="ed-num">
                <Link href="/storage">{formatNumber(sheet.cathode.awaiting_check, 0)}</Link>
              </td>
            </tr>
            <tr>
              <td>
                <Link href="/segregation">{t("elDash.report.rateOff")}</Link>
              </td>
              <td className="ed-num">
                <Link href="/segregation">{formatNumber(sheet.anode.rate_off, 0)}</Link>
              </td>
              <td className="ed-num">
                <Link href="/segregation">{formatNumber(sheet.cathode.rate_off, 0)}</Link>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      </>
      ) : null}
      <MembraneUsedModal open={usedPick != null} onClose={() => setUsedPick(null)} type={usedPick?.type} />
    </section>
  );
}

function reasonText(t: (path: string) => string, reason: string | null | undefined) {
  const key = `elDash.report.reason.${reason || "other"}`;
  const label = t(key);
  return label === key ? reason || "" : label;
}

function PieceList({ list, source, kind }: { list: BoardList; source?: string; kind?: "anode" | "cathode" }) {
  const { t } = useI18n();
  const [rest, setRest] = useState<BoardPiece[] | null>(null);
  const [loading, setLoading] = useState(false);
  const preview = list.items || [];
  const items = rest || preview;
  if (!preview.length && !rest) return <p className="er-board-empty">{t("elDash.report.none")}</p>;
  const more = rest ? 0 : Math.max(0, (list.total || 0) - preview.length);
  async function loadMore() {
    if (!source) return;
    setLoading(true);
    try {
      const data = await elementDashboardApi.boardList(source, kind);
      setRest(data.items);
    } finally {
      setLoading(false);
    }
  }
  return (
    <ul className="er-board-list">
      {items.map((item: BoardPiece, index) => (
        <li key={`${item.kind}-${item.serial}-${index}`}>
          <span className={`er-kind is-${item.kind === "cathode" ? "cathode" : "anode"}`}>{item.kind === "cathode" ? "C" : "A"}</span>
          {item.serial ? <Link href={pieceHref(item.serial)}>{item.serial}</Link> : <span>—</span>}
          {item.date ? <span className="er-board-meta">{formatDisplayedDate(item.date)}</span> : null}
          {item.element_nr ? (
            <Link className="er-board-meta" href={elementHref(item.element_nr)}>
              {item.element_nr}
            </Link>
          ) : null}
          {item.company ? <span className="er-board-meta">{item.company}</span> : null}
          {item.days != null ? <span className="er-board-meta">{t("elDash.report.daysOut", { n: item.days })}</span> : null}
          {item.reason ? <span className="er-board-meta">{reasonText(t, item.reason)}</span> : null}
        </li>
      ))}
      {more > 0 ? (
        <li className="er-board-more">
          <button type="button" className="er-board-more-btn" disabled={loading || !source} onClick={() => void loadMore()}>
            {loading ? t("common.loading") : t("elDash.report.showMore", { n: more })}
          </button>
        </li>
      ) : null}
    </ul>
  );
}

function CountPair({
  anode,
  cathode,
  hrefTo,
  anodeHref,
  cathodeHref,
  onAnode,
  onCathode,
}: {
  anode: number;
  cathode: number;
  hrefTo?: string;
  anodeHref?: string;
  cathodeHref?: string;
  onAnode?: () => void;
  onCathode?: () => void;
}) {
  const { t } = useI18n();
  const cell = (count: number, label: string, href?: string, onClick?: () => void) => {
    const body = (
      <>
        <strong>{formatNumber(count, 0)}</strong>
        <span>{label}</span>
      </>
    );
    if (onClick) {
      return (
        <button type="button" className="er-board-num" onClick={onClick}>
          {body}
        </button>
      );
    }
    if (href) {
      return (
        <Link href={href} className="er-board-num">
          {body}
        </Link>
      );
    }
    return <div className="er-board-num">{body}</div>;
  };
  return (
    <div className="er-board-nums">
      {cell(anode, t("elDash.report.anode"), anodeHref || hrefTo, onAnode)}
      {cell(cathode, t("elDash.report.cathode"), cathodeHref || hrefTo, onCathode)}
    </div>
  );
}

function GroupedCounts({
  groups,
}: {
  groups: { key: string; label: string; list?: BoardList; hrefTo?: string }[];
}) {
  return (
    <div className="er-board-groups">
      {groups.map((group) => (
        <div key={group.key}>
          <div className="er-board-kicker">{group.label}</div>
          <CountPair anode={group.list?.anode ?? 0} cathode={group.list?.cathode ?? 0} hrefTo={group.hrefTo} />
        </div>
      ))}
    </div>
  );
}

function BoardCard({ title, sub, hrefTo, tone, children }: { title: string; sub: string; hrefTo?: string; tone: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <article className={`er-board-card is-${tone}${open ? " is-open" : " is-min"}`}>
      <button type="button" className="er-board-toggle" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
        <h3 className="er-shop-title">{title}</h3>
        <span aria-hidden>{open ? "−" : "+"}</span>
      </button>
      <p className="er-board-sub">{sub}</p>
      {open ? (
        <>
          {hrefTo ? (
            <Link className="er-board-open" href={hrefTo}>
              {title}
            </Link>
          ) : null}
          {children}
        </>
      ) : null}
    </article>
  );
}

function sideOf(list: BoardList | undefined, kind: "anode" | "cathode"): BoardList {
  const items = (list?.items || []).filter((item) => (item.kind || "anode") === kind);
  const count = kind === "anode" ? list?.anode ?? items.length : list?.cathode ?? items.length;
  return {
    anode: kind === "anode" ? count : 0,
    cathode: kind === "cathode" ? count : 0,
    total: count,
    shown: items.length,
    items,
  };
}

function CodeList({ pallets, empty }: { pallets: BoardPallet[]; empty?: string }) {
  const { t } = useI18n();
  if (!pallets.length) return <p className="er-board-empty">{empty || t("elDash.report.palletEmpty")}</p>;
  return (
    <ul className="er-board-list">
      {pallets.map((pallet) => (
        <li key={`${pallet.code}-${pallet.pallet_no}`}>
          <Link href={palletHref(pallet)}>{pallet.code}</Link>
          <span className="er-board-meta">{t("elDash.report.palletNo", { no: pallet.pallet_no })}</span>
          <span className="er-board-meta">
            {formatNumber(pallet.anode_count, 0)} / {formatNumber(pallet.cathode_count, 0)}
          </span>
        </li>
      ))}
    </ul>
  );
}

function ManagementBoard({ board }: { board: ElementBoard }) {
  const { t } = useI18n();
  const [listKey, setListKey] = useState<string | null>(null);
  const pool = useQuery({
    queryKey: ["workflow", "assembly-pool"],
    queryFn: () => workflowApi.assemblyPool(),
    staleTime: 0,
  });
  const membraneStock = useQuery({
    queryKey: ["membrane-stock", "overview"],
    queryFn: membraneStockApi.overview,
    staleTime: 0,
  });
  const recoated = pool.data?.recoated ?? [];
  const purchased = pool.data?.purchased ?? [];
  const packedAnode = board.pallets.reduce((sum, pallet) => sum + pallet.anode_count, 0);
  const packedCathode = board.pallets.reduce((sum, pallet) => sum + pallet.cathode_count, 0);
  const shipments = board.shipments || [];
  const shippedAnode = shipments.reduce((sum, pallet) => sum + pallet.anode_count, 0);
  const shippedCathode = shipments.reduce((sum, pallet) => sum + pallet.cathode_count, 0);
  const stockHref = "/elements/assembly-stock";
  const coatingHref = "/storage?section=coating";
  const stockedTypes = (membraneStock.data?.types || []).filter((row) => row.in_stock > 0);
  const show = (key: string) => setListKey((current) => (current === key ? null : key));
  return (
    <div className="er-board">
      <BoardCard title={t("elDash.report.disassembledTitle")} sub={t("elDash.report.disassembledSub")} tone="apart">
        <CountPair
          anode={board.disassembled.anode}
          cathode={board.disassembled.cathode}
          onAnode={() => show("apart-anode")}
          onCathode={() => show("apart-cathode")}
        />
        {listKey === "apart-anode" ? <PieceList list={sideOf(board.disassembled, "anode")} source="disassembled" kind="anode" /> : null}
        {listKey === "apart-cathode" ? <PieceList list={sideOf(board.disassembled, "cathode")} source="disassembled" kind="cathode" /> : null}
      </BoardCard>
      <BoardCard title={t("elDash.report.stockCardTitle")} sub={t("elDash.report.stockCardSub")} hrefTo={stockHref} tone="stock">
        <GroupedCounts
          groups={[
            { key: "good", label: t("elDash.report.stockGood"), list: board.stock_good, hrefTo: stockHref },
            { key: "medium", label: t("elDash.report.stockMedium"), list: board.stock_medium, hrefTo: stockHref },
          ]}
        />
      </BoardCard>
      <BoardCard title={t("elDash.report.readySendTitle")} sub={t("elDash.report.readySendSub")} hrefTo={coatingHref} tone="send">
        <GroupedCounts
          groups={[
            { key: "coating", label: t("elDash.report.readySendCoating"), list: board.ready_send_coating, hrefTo: coatingList("coating_problem") },
            { key: "mechanical", label: t("elDash.report.readySendMechanical"), list: board.ready_send_mechanical, hrefTo: coatingList("mechanical_problem") },
          ]}
        />
      </BoardCard>
      <BoardCard title={t("elDash.report.rateOffTitle")} sub={t("elDash.report.rateOffSub")} hrefTo={coatingList("rate_off")} tone="off">
        <CountPair anode={board.rate_off.anode} cathode={board.rate_off.cathode} hrefTo={coatingList("rate_off")} />
      </BoardCard>
      <BoardCard title={t("elDash.report.packedTitle")} sub={t("elDash.report.packedSub")} hrefTo={coatingHref} tone="send">
        <CountPair anode={packedAnode} cathode={packedCathode} hrefTo={coatingHref} />
        <CodeList pallets={board.pallets} />
      </BoardCard>
      <BoardCard title={t("elDash.report.atCoaterTitle")} sub={t("elDash.report.atCoaterSub")} hrefTo={coatingHref} tone="coat">
        <CountPair anode={shippedAnode || board.at_coater.anode} cathode={shippedCathode || board.at_coater.cathode} hrefTo={coatingHref} />
        <CodeList pallets={shipments} empty={t("elDash.report.none")} />
      </BoardCard>
      <BoardCard title={t("elDash.report.recoatedTitle")} sub={t("elDash.report.recoatedSub")} hrefTo={stockHref} tone="stock">
        <CountPair anode={countSide(recoated, "anode")} cathode={countSide(recoated, "cathode")} hrefTo={stockHref} />
      </BoardCard>
      <BoardCard title={t("elDash.report.purchasedTitle")} sub={t("elDash.report.purchasedSub")} hrefTo={stockHref} tone="stock">
        <CountPair anode={countSide(purchased, "anode")} cathode={countSide(purchased, "cathode")} hrefTo={stockHref} />
      </BoardCard>
      <BoardCard title={t("elDash.report.membraneStockTitle")} sub={t("elDash.report.membraneCardSub")} hrefTo={stockHref} tone="mem">
        {stockedTypes.length === 0 ? (
          <p className="er-board-empty">{t("elDash.report.none")}</p>
        ) : (
          <ul className="er-board-list">
            {stockedTypes.map((row) => (
              <li key={row.type}>
                <span className="er-kind is-membrane">M</span>
                <Link href={stockHref}>{row.type}</Link>
                <span className="er-board-meta">{formatNumber(row.in_stock, 0)}</span>
                <span className="er-board-meta">{formatDisplayedDate(row.last_purchase) || "—"}</span>
              </li>
            ))}
          </ul>
        )}
      </BoardCard>
    </div>
  );
}

export function MonthFlow({ compact }: { compact: boolean }) {
  const { t } = useI18n();
  const [grain, setGrain] = useState<FlowGrain>("month");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [pick, setPick] = useState("");
  const calendar = getCalendar();
  const series = useQuery({
    queryKey: ["element-dashboard", "activity", grain, calendar],
    queryFn: () => elementDashboardApi.activity(grain, calendar),
    staleTime: 60_000,
  });
  const why = useQuery({
    queryKey: ["element-dashboard", "activity-why", grain, pick, calendar],
    queryFn: () => elementDashboardApi.activityWhy(grain, pick, calendar),
    enabled: Boolean(pick),
  });
  const buckets = series.data || [];
  const shown = useMemo(() => {
    // Never plot periods that have not started yet (bad or future-dated events).
    const today = todayIsoLocal();
    const now = new Date();
    const jalali = gregorianToJalali(now.getFullYear(), now.getMonth() + 1, now.getDate());
    const shamsiMonth = `${jalali.year}-${String(jalali.month).padStart(2, "0")}`;
    const started = (key: string) => {
      if (calendar === "shamsi" && grain === "month") return key <= shamsiMonth;
      if (calendar === "shamsi" && grain === "year") return key <= String(jalali.year);
      return key <= today.slice(0, key.length);
    };
    const rows = buckets.filter((row) => started(row.key) && (!from || row.key >= from) && (!to || row.key <= to));
    const limited = from || to ? rows : grain === "day" ? rows.slice(-31) : grain === "week" ? rows.slice(-16) : grain === "year" ? rows : rows.slice(-12);
    return limited.map((row) => ({ ...row, label: bucketLabel(row.key, grain) }));
  }, [buckets, from, to, grain, calendar]);
  const picked = shown.find((row) => row.key === pick) || null;
  const hits = (why.data || []) as FlowHit[];
  const reasons = useMemo(() => {
    const counts = new Map<string, string[]>();
    for (const event of hits) {
      if (event.kind !== "decommissioned") continue;
      const bits = reasonBits(event.reason);
      const labels = bits.length ? bits : ["—"];
      for (const label of labels) {
        const list = counts.get(label) || [];
        if (event.element_nr && !list.includes(event.element_nr)) list.push(event.element_nr);
        counts.set(label, list);
      }
    }
    return [...counts.entries()].sort((a, b) => b[1].length - a[1].length);
  }, [hits]);
  return (
    <section className="er-panel er-flow">
      <div className="er-flow-head">
        <div>
          <h3 className="er-shop-title">{t(`elDash.report.flowGrainTitle.${grain}`)}</h3>
          <p className="dash-voltage-sub">{t("elDash.report.flowHint")}</p>
        </div>
        <div className="er-flow-filter">
          {(["day", "week", "month", "year"] as const).map((key) => (
            <button
              key={key}
              type="button"
              className={`er-flow-chip ${grain === key ? "is-on" : ""}`}
              onClick={() => {
                setGrain(key);
                setFrom("");
                setTo("");
                setPick("");
              }}
            >
              {t(`elDash.report.grain.${key}`)}
            </button>
          ))}
          <label>
            {t("elDash.report.flowFrom")}
            <select value={from} onChange={(e) => setFrom(e.target.value)}>
              <option value="">—</option>
              {buckets.map((row) => (
                <option key={row.key} value={row.key}>
                  {bucketLabel(row.key, grain)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("elDash.report.flowTo")}
            <select value={to} onChange={(e) => setTo(e.target.value)}>
              <option value="">—</option>
              {buckets.map((row) => (
                <option key={`to-${row.key}`} value={row.key}>
                  {bucketLabel(row.key, grain)}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>
      {!picked ? <p className="er-flow-hint">{t("elDash.report.whyHint")}</p> : null}
      <div className={`er-flow-body${picked ? " has-detail" : ""}`}>
      <div className="er-flow-chart" style={{ height: compact ? 260 : 300 }}>
        {series.isPending ? (
          <p className="er-flow-hint">{t("common.loading")}</p>
        ) : series.isError && !series.data ? (
          <p className="er-flow-hint">
            {(series.error as Error).message}{" "}
            <button type="button" className="er-flow-chip" onClick={() => void series.refetch()}>
              {t("common.refresh")}
            </button>
          </p>
        ) : (
        <ResponsiveContainer width="100%" height="100%">
          <LineChart
            data={shown}
            margin={{ top: 8, right: 12, left: -8, bottom: 0 }}
            onClick={(state) => {
              const label = state?.activeLabel == null ? "" : String(state.activeLabel);
              const index = Number(state?.activeIndex ?? state?.activeTooltipIndex);
              const row = (label && shown.find((item) => item.label === label)) || (Number.isFinite(index) ? shown[index] : undefined);
              if (row?.key) setPick(row.key);
            }}
          >
            <CartesianGrid strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="label" tick={{ fontSize: 11 }} interval="preserveStartEnd" />
            <YAxis tick={{ fontSize: 11 }} allowDecimals={false} width={36} />
            <Tooltip />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            <Line type="monotone" dataKey="assembled" name={t("elDash.flow.assembled")} stroke="#7c3aed" strokeWidth={2.4} dot={{ r: 2 }} activeDot={{ r: 5 }} />
            <Line type="monotone" dataKey="commissioned" name={t("elDash.flow.commissioned")} stroke="#16a34a" strokeWidth={2.4} dot={{ r: 2 }} activeDot={{ r: 5 }} />
            <Line type="monotone" dataKey="decommissioned" name={t("elDash.flow.decommissioned")} stroke="#dc2626" strokeWidth={2.4} dot={{ r: 2 }} activeDot={{ r: 5 }} />
            <Line type="monotone" dataKey="disassembled" name={t("elDash.flow.disassembled")} stroke="#64748b" strokeWidth={2.4} dot={{ r: 2 }} activeDot={{ r: 5 }} />
            <Line type="monotone" dataKey="segregated" name={t("elDash.flow.segregated")} stroke="#0f766e" strokeWidth={2.4} dot={{ r: 2 }} activeDot={{ r: 5 }} />
          </LineChart>
        </ResponsiveContainer>
        )}
      </div>
      {picked ? (
      <div className="er-flow-why">
        <div className="er-flow-why-head">
          <span />
          <button type="button" onClick={() => setPick("")}>{t("elDash.report.hideDetail")}</button>
        </div>
        {why.isFetching ? <p>{t("common.loading")}</p> : null}
        {!why.isFetching ? (
          <>
            <p>
              {bucketLabel(picked.key, grain)}
            </p>
            {FLOW_KINDS.map((kind) => {
              const list = hits.filter((event) => event.kind === kind);
              if (!list.length) return null;
              return (
                <div key={kind} className="er-flow-why-block">
                  <strong>
                    {t(`elDash.flow.${kind}`)} · {list.length}
                  </strong>
                  {kind === "decommissioned" ? (
                    <ul>
                      {reasons.map(([reason, elements]) => (
                        <li key={reason}>
                          <span>
                            {reason === "—" ? t("elDash.report.reasonUnknown") : reason}
                            {` (${elements.length})`}
                          </span>
                          <em>{elements.join("، ")}</em>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p>{list.map((event) => event.element_nr).filter(Boolean).join("، ")}</p>
                  )}
                </div>
              );
            })}
          </>
        ) : null}
      </div>
      ) : null}
      </div>
    </section>
  );
}

function StageTile({ stage, count }: { stage: ElementStage; count: number }) {
  const { t } = useI18n();
  return (
    <Link
      role="listitem"
      href={stage === "in_service" || stage === "installed" ? href("installed") : href("shop", { stage })}
      className={`er-stage ed-tone-${STAGE_TONE[stage]}`}
    >
      <span className="er-stage-value">{formatNumber(count, 0)}</span>
      <span className="er-stage-label">{stage === "decommissioned" ? t("elDash.report.stageDecommissioned") : t(`elDash.stage.${stage}`)}</span>
    </Link>
  );
}

function Report({ data, compact, cls, head }: { data: ElementDashOverview; compact: boolean; cls: string; head: (updated?: string) => React.ReactNode }) {
  const { t } = useI18n();
  const { counts, parts } = data;
  const kinds = ["anode", "cathode", "membrane"] as const;
  const [checkSide, setCheckSide] = useState<"anode" | "cathode" | null>(null);
  const waiting = data.board?.awaiting_check;

  return (
    <section className={cls}>
      {head(t("elDash.updatedAt", { time: formatDateTime(data.generated_at) }))}

      <div className="er-pipeline" role="list">
        {REPORT_BEFORE.map((stage) => (
          <StageTile key={stage} stage={stage} count={counts[stage]} />
        ))}
        {waiting ? (
          <div role="listitem" className="er-stage er-stage-check ed-tone-blue">
            <div className="er-stage-pair">
              <button type="button" className={checkSide === "anode" ? "is-on" : ""} onClick={() => setCheckSide((side) => (side === "anode" ? null : "anode"))}>
                <b>{formatNumber(waiting.anode, 0)}</b>
                <span>{t("elDash.kind.anode")}</span>
              </button>
              <button type="button" className={checkSide === "cathode" ? "is-on" : ""} onClick={() => setCheckSide((side) => (side === "cathode" ? null : "cathode"))}>
                <b>{formatNumber(waiting.cathode, 0)}</b>
                <span>{t("elDash.kind.cathode")}</span>
              </button>
            </div>
            <span className="er-stage-label">{t("elDash.report.awaitingTitle")}</span>
          </div>
        ) : null}
        {REPORT_AFTER.map((stage) => (
          <StageTile key={stage} stage={stage} count={counts[stage]} />
        ))}
      </div>
      {waiting && checkSide ? <PieceList list={sideOf(waiting, checkSide)} source="awaiting_check" kind={checkSide} /> : null}

      {data.board ? <ManagementBoard board={data.board} /> : null}

      <MonthFlow compact={compact} />
      <InServiceBreakdown />

      {!compact && data.board ? (
        <div className="er-two">
          <AssemblyStockSummary board={data.board} />
          {data.workshop ? <ShopSheet sheet={data.workshop} compact={false} /> : null}
        </div>
      ) : null}

      {!compact ? (
        <div className="er-parts">
          {kinds.map((k) => {
            const s = parts[k].summary;
            return (
              <Link key={k} href={href("parts", { kind: k, where: "installed", life: "all" })} className="er-part">
                <span className="er-part-name">{t(`elDash.installedTitle.${k}`)}</span>
                <span className="er-part-value">{formatNumber(s.installed, 0)}</span>
                <span className="er-part-sub">
                  {t("elDash.report.partLine", { warn: s.installed_warning, expired: s.installed_expired, due: s.due_90 })}
                </span>
              </Link>
            );
          })}
        </div>
      ) : null}
    </section>
  );
}

function CollapseBtn({ open, onToggle, locale }: { open: boolean; onToggle: () => void; locale: string }) {
  const label = open ? (locale === "fa" ? "کوچک کردن" : "Minimize") : locale === "fa" ? "باز کردن" : "Expand";
  return (
    <button type="button" className="er-collapse-btn" onClick={onToggle} title={label} aria-label={label} aria-expanded={open}>
      {open ? "▾" : "▸"} <span>{label}</span>
    </button>
  );
}

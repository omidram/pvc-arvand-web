"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { settingsApi, statisticsApi } from "@/lib/endpoints";
import { ticketsApi } from "@/lib/tickets";
import { CARTABLE_VIEW_KEYS, WAREHOUSE_VIEW_KEYS } from "@/lib/workflow";
import { useAuth } from "@/lib/auth/context";
import { VoltageReportPanel } from "@/components/domain/voltage-report-panel";
import { ElementReportPanel } from "@/components/domain/element-report-panel";
import { useI18n } from "@/lib/i18n/context";
import { useCalendar } from "@/lib/calendar/context";
import { APP_VERSION } from "@/lib/app-version";
import { HelpButton } from "@/components/ui/help-button";

function MenuButton({
  href,
  onClick,
  label,
  allowed,
  defaultFocus,
  className,
}: {
  href?: string;
  onClick?: () => void;
  label: string;
  allowed: boolean;
  defaultFocus?: boolean;
  className?: string;
}) {
  if (!allowed) return null;
  const cls = `access-menu-btn ${defaultFocus ? "is-default-focus" : ""} ${className ?? ""}`;
  if (href) {
    return (
      <Link href={href} className={cls}>
        {label}
      </Link>
    );
  }
  return (
    <button type="button" onClick={onClick} className={cls}>
      {label}
    </button>
  );
}

type MenuItem = {
  href?: string;
  onClick?: () => void;
  label: string;
  allowed: boolean;
  defaultFocus?: boolean;
  className?: string;
};

function MenuColumns({ columns, end }: { columns: MenuItem[][]; end: MenuItem[] }) {
  const visible = columns.map((col) => col.filter((item) => item.allowed)).filter((col) => col.length > 0);
  const tail = end.filter((item) => item.allowed);
  return (
    <div className="access-main-grid" style={{ ["--menu-cols" as string]: visible.length }}>
      {visible.map((col, index) => (
        <div key={index} className="access-menu-col" style={{ gridColumn: index + 1 }}>
          {col.map((item) => (
            <MenuButton key={item.href || item.label} {...item} />
          ))}
        </div>
      ))}
      <div className="access-menu-col is-end">
        {tail.map((item) => (
          <MenuButton key={item.href || item.label} {...item} />
        ))}
      </div>
    </div>
  );
}

export function MainMenu() {
  const { canView, isAdmin, logout } = useAuth();
  const { t, dir } = useI18n();
  useCalendar();
  const settingsQuery = useQuery({ queryKey: ["settings"], queryFn: settingsApi.get });
  const canSeeVoltage = canView("voltage") || canView("dashboard") || canView("monitoring");
  // Always fetch when the user can see voltage-related UI (incl. Inspector role).
  const dashboardQuery = useQuery({
    queryKey: ["statistics", "dashboard", "main-menu-voltage"],
    queryFn: statisticsApi.dashboard,
    enabled: canSeeVoltage,
    staleTime: 30_000,
    refetchInterval: 45_000,
  });
  const settings = settingsQuery.data;
  const voltage = dashboardQuery.data?.voltage;
  const ticketUnread = useQuery({ queryKey: ["tickets", "unread"], queryFn: ticketsApi.unread, refetchInterval: 10_000 });
  const unreadTickets = ticketUnread.data?.notifications ?? 0;

  return (
    <div className="access-eap flex h-full min-h-0 flex-1 flex-col" dir={dir}>
      <div className="flex min-h-0 flex-1">
        <section className="flex min-w-0 flex-1 flex-col overflow-y-auto px-3 pb-4 pt-1">
          <div className="access-header-sunken mb-3 px-4 pb-3 pt-2">
            <div className="mb-2 flex items-center justify-between gap-4">
              <h1 className="flex min-w-0 flex-1 items-center gap-2 text-start text-[20px] font-bold leading-tight text-black">
                {t("mainMenu.programTitle")}
                <HelpButton helpKey="dashboard" />
              </h1>
              <div className="access-main-logos" aria-label="Brand logos">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src="/logo-acm.png" alt="ACM — Arvand Cell Management" className="access-main-logo access-main-logo-acm" />
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src="/logo-arvand.png" alt="Arvand Petrochemical Company" className="access-main-logo access-main-logo-arvand" />
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-[12px] text-black">
              <span>
                <span className="font-bold">{t("mainMenu.client")}:</span> {settings?.customer || "—"}
              </span>
              <span>
                <span className="font-bold">{t("mainMenu.typeOfPlant")}:</span> {settings?.plant_type || "—"}
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="font-bold">{t("mainMenu.version")}:</span>
                <span className="access-field-box">{APP_VERSION}</span>
              </span>
            </div>
          </div>

          <div className="mb-3">
            {canSeeVoltage ? (
              <VoltageReportPanel
                voltage={voltage}
                compact
                loading={dashboardQuery.isLoading}
                error={dashboardQuery.isError ? (dashboardQuery.error as Error).message : null}
              />
            ) : null}
            <ElementReportPanel compact />
          </div>

          <MenuColumns
            columns={[
              [
                { href: "/elements", label: t("mainMenu.elementAdministration"), allowed: canView("elements"), defaultFocus: true },
                { href: "/arrangement", label: t("mainMenu.cellArrangement"), allowed: canView("settings") || canView("elements") },
                { href: "/search", label: t("mainMenu.search"), allowed: canView("search") },
                { href: "/storage", label: t("nav.storage"), allowed: WAREHOUSE_VIEW_KEYS.some((k) => canView(k)) },
                { href: "/cartable", label: t("nav.cartable"), allowed: CARTABLE_VIEW_KEYS.some((k) => canView(k)) },
                {
                  href: "/work-orders",
                  label: t("nav.workOrders"),
                  allowed: canView("wf_planner") || canView("wf_c90") || canView("wf_cellshop") || canView("elements"),
                },
              ],
              [
                { href: "/voltage", label: t("mainMenu.standardizedVoltage"), allowed: canView("voltage") },
                { href: "/current-efficiency", label: t("mainMenu.currentEfficiency"), allowed: canView("voltage") },
                { href: "/power-consumption", label: t("mainMenu.powerConsumption"), allowed: canView("statistics") },
                { href: "/un-ce", label: t("mainMenu.unCe"), allowed: canView("reports") },
                { href: "/test-run-results", label: t("mainMenu.testRunResults"), allowed: canView("voltage") },
              ],
              [
                { href: "/analyses", label: t("mainMenu.analysis"), allowed: canView("analyses") },
                { href: "/monitoring", label: t("nav.monitoring"), allowed: canView("monitoring") || canView("voltage") },
                { href: "/plant-charts", label: t("mainMenu.plantCharts"), allowed: canView("monitoring") || canView("voltage") || canView("statistics") },
                {
                  href: "/element-dashboard",
                  label: t("mainMenu.elementDashboard"),
                  allowed: canView("elements") || canView("anodes") || canView("cathodes") || canView("membranes"),
                },
              ],
              [{ href: "/statistics", label: t("mainMenu.statistics"), allowed: canView("statistics") }],
              [
                { href: "/shutdowns", label: t("mainMenu.shutDown"), allowed: canView("shutdowns") },
                { href: "/activity", label: t("nav.activity"), allowed: canView("activity") },
                {
                  href: "/tickets",
                  label: unreadTickets > 0 ? `${t("nav.tickets")} (${unreadTickets})` : t("nav.tickets"),
                  allowed: true,
                  className: unreadTickets > 0 ? "has-unread-tickets" : "",
                },
                { href: "/process-history", label: t("nav.processLog"), allowed: CARTABLE_VIEW_KEYS.some((k) => canView(k)) },
              ],
            ]}
            end={[
              { href: "/remarks", label: t("mainMenu.remarks"), allowed: canView("remarks") },
              { href: "/about", label: t("mainMenu.aboutEap"), allowed: true },
              { href: "/settings", label: t("mainMenu.settings"), allowed: canView("settings") },
              { href: "/users", label: t("nav.users"), allowed: isAdmin },
              { href: "/logs", label: t("nav.logs"), allowed: isAdmin },
              { label: t("mainMenu.exit"), allowed: true, onClick: logout },
            ]}
          />
        </section>
      </div>
    </div>
  );
}

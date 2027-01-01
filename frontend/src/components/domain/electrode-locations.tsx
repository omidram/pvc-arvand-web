"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { searchApi } from "@/lib/endpoints";
import { useI18n } from "@/lib/i18n/context";
import { formatDate } from "@/lib/utils";

/** Where the typed anode/cathode code is now: element, cartable, stock, coater or waiting for segregation. */
export function ElectrodeLocations({ q }: { q: string }) {
  const { locale } = useI18n();
  const fa = (f: string | null | undefined, e: string | null | undefined) => (locale === "fa" ? f : e) || "";
  const term = q.trim();
  const usable = term.replace(/\s+/g, "").length >= 3 && /[0-9۰-۹]/.test(term);
  const result = useQuery({
    queryKey: ["electrode-locate", term],
    queryFn: () => searchApi.locate(term),
    enabled: usable,
    staleTime: 0,
  });
  if (!usable || !result.data?.items.length) return null;
  return (
    <div className="my-2 flex flex-col gap-2">
      {result.data.items.map((item) => (
        <div key={`${item.kind}-${item.serial}`} className="border border-[var(--win-navy)] p-2 text-sm">
          <div className="font-bold">
            {fa(item.kind_fa, item.kind_en)} <span dir="ltr">{item.serial}</span> — {fa(item.title_fa, item.title_en)}
          </div>
          {item.owner_fa ? (
            <div className="text-xs">
              {fa("نزد", "With")}: <strong>{fa(item.owner_fa, item.owner_en)}</strong>
            </div>
          ) : null}
          {item.warnings.map((warning) => (
            <div key={warning.en} className="mt-1 text-xs font-bold text-red-700">
              {fa(warning.fa, warning.en)}
            </div>
          ))}
          <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs">
            {item.lines.map((line) => (
              <span key={line.en}>
                {fa(line.fa, line.en)}:{" "}
                <strong>{line.date ? formatDate(line.date) : ""} {locale === "fa" ? line.value : line.value_en || line.value}</strong>
              </span>
            ))}
          </div>
          {item.history.length > 1 ? (
            <details className="mt-1 text-xs">
              <summary>{fa("سوابق المنت‌ها", "Element history")}</summary>
              {item.history.map((life, i) => (
                <div key={`${life.element}-${i}`}>
                  {life.element}: {life.assembly ? formatDate(life.assembly) : "—"} → {life.disassembly ? formatDate(life.disassembly) : "—"}
                </div>
              ))}
            </details>
          ) : null}
          {item.href ? (
            <Link href={item.href} className="mt-1 inline-block text-xs underline">
              {fa("باز کردن", "Open")}
            </Link>
          ) : null}
        </div>
      ))}
      {result.data.total > result.data.items.length ? (
        <div className="text-xs">
          {fa(
            `${result.data.total - result.data.items.length} کد دیگر هم با این عبارت هست؛ کد را کامل‌تر بنویسید.`,
            `${result.data.total - result.data.items.length} more codes match; type more of the code.`,
          )}
        </div>
      ) : null}
    </div>
  );
}

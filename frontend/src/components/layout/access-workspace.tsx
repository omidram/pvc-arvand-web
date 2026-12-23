"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AccessFields, MultiReason, accessPayload, valuesFromRecord, toAccessValue } from "@/components/ui/access-fields";
import type { FieldDef } from "@/components/ui/resource-form";
import type { Column } from "@/components/ui/data-table";
import { DatasheetPane } from "@/components/ui/datasheet-pane";
import { ErrorState, LoadingState } from "@/components/ui/spinner";
import { AccessFormWindow, AccessNav } from "@/components/layout/access-form";
import { useI18n } from "@/lib/i18n/context";
import { ExportButtons } from "@/components/domain/export-buttons";
import { DateInput } from "@/components/ui/date-input";
import { SearchSelect } from "@/components/ui/search-select";
import { formatDate, humanizeKey, sameNr } from "@/lib/utils";
import { appAlert, appConfirm } from "@/lib/dialog";
import { useDefaultView, type RecordView } from "@/lib/default-view";

const HIDDEN_SHEET_KEYS = new Set(["sign_insp_image", "sign_maint_image", "sign_proc_image", "signature"]);

function SheetEdit({
  field,
  value,
  onChange,
}: {
  field: FieldDef;
  value: unknown;
  onChange: (name: string, value: unknown) => void;
}) {
  const stop = (event: React.SyntheticEvent) => event.stopPropagation();
  if (field.type === "checkbox") {
    return (
      <input
        type="checkbox"
        checked={Boolean(value)}
        className="sheet-cell-input"
        onClick={stop}
        onDoubleClick={stop}
        onMouseDown={stop}
        onChange={(event) => onChange(field.name, event.target.checked)}
      />
    );
  }
  if (field.type === "search") {
    return (
      <span className="sheet-date" onClick={stop} onDoubleClick={stop} onMouseDown={stop}>
        <SearchSelect
          compact
          value={String(value ?? "")}
          options={field.options || []}
          onChange={(next) => onChange(field.name, next)}
        />
      </span>
    );
  }
  if (field.type === "select") {
    return (
      <select
        value={String(value ?? "")}
        className="sheet-cell-input"
        onClick={stop}
        onDoubleClick={stop}
        onMouseDown={stop}
        onChange={(event) => onChange(field.name, event.target.value)}
      >
        <option value="">—</option>
        {String(value ?? "") && !field.options?.some((opt) => opt.value === String(value)) ? (
          <option value={String(value)}>{String(value)}</option>
        ) : null}
        {field.options?.map((opt) => (
          <option key={opt.value} value={opt.value}>
            {opt.label}
          </option>
        ))}
      </select>
    );
  }
  if (field.type === "date" || field.type === "datetime-local") {
    const raw = String(value ?? "");
    return (
      <span className="sheet-date" onClick={stop} onDoubleClick={stop} onMouseDown={stop}>
        <DateInput
          type={field.type}
          value={raw}
          className="sheet-cell-input"
          onChange={(event) => onChange(field.name, event.target.value)}
        />
      </span>
    );
  }
  if (field.type === "multi") {
    return (
      <span className="sheet-date" onClick={stop} onDoubleClick={stop} onMouseDown={stop}>
        <MultiReason options={field.options || []} value={String(value ?? "")} onChange={(next) => onChange(field.name, next)} />
      </span>
    );
  }
  const inputType = field.type === "number" ? "number" : "text";
  return (
    <input
      type={inputType}
      list={field.type === "combo" ? `sheet-combo-${field.name}` : undefined}
      value={String(value ?? "")}
      className="sheet-cell-input"
      onClick={stop}
      onDoubleClick={stop}
      onMouseDown={stop}
      onChange={(event) => onChange(field.name, event.target.value)}
    />
  );
}

function fieldPlain(field: FieldDef, row: object, yes: string, no: string): string {
  const raw = (row as Record<string, unknown>)[field.name];
  if (raw == null || raw === "") return "";
  if (field.type === "select" || field.type === "search") return field.options?.find((option) => option.value === String(raw))?.label ?? String(raw);
  if (field.type === "checkbox") return raw ? yes : no;
  if (field.type === "date" || field.type === "datetime-local") return formatDate(String(raw));
  return String(raw);
}

export function AccessWorkspace<T extends object>({
  caption,
  helpKey,
  records,
  isLoading,
  error,
  fields,
  columns,
  idField,
  getId,
  recordParam,
  canEdit,
  onSave,
  onCreate,
  onDelete,
  related,
  sheetRelated,
  commands,
  exportPrefix,
  exportParams,
  exportSavesNew = false,
  filenameBase,
  onLookup,
  onSuggest,
  confirmDelete,
  submitting,
  formBody,
  framed = true,
  backHref,
  backLabel,
  titleBlue,
  newDefaults,
  newDefaultsKey,
  startNew = false,
  validate,
  /** Default: datasheet shows every form field. Use "summary" only for a short column list. */
  sheetMode = "fields",
  preferView,
  loadRecord,
}: {
  caption: string;
  helpKey?: string;
  records: T[] | undefined;
  isLoading?: boolean;
  error?: Error | null;
  fields: FieldDef[];
  columns: Column<T>[];
  idField: keyof T;
  getId?: (row: T) => string | number;
  recordParam?: string;
  canEdit: boolean;
  onSave: (id: string | number, values: Record<string, unknown>) => void | Promise<unknown>;
  onCreate: (values: Record<string, unknown>) => void | Promise<unknown>;
  onDelete: (id: string | number) => void;
  related?: (row: T) => React.ReactNode;
  /** Shown under the datasheet when a row is selected (single click). Double-click still opens form view. */
  sheetRelated?: (row: T) => React.ReactNode;
  commands?: React.ReactNode;
  exportPrefix?: string;
  exportParams?: Record<string, unknown>;
  /** A new inspection has no id until it is saved. Export saves it first, then downloads that form. */
  exportSavesNew?: boolean;
  filenameBase?: string;
  onLookup?: (
    name: string,
    value: unknown,
    values: Record<string, unknown>,
    ctx: { isNew: boolean }
  ) => Promise<T | null>;
  /** Patch form fields from a live lookup (e.g. serial → Assembly fill) without changing the current record. */
  onSuggest?: (
    name: string,
    value: unknown,
    values: Record<string, unknown>
  ) => Promise<Record<string, unknown> | null>;
  confirmDelete?: (row: T) => string;
  submitting?: boolean;
  /** Replaces the generic field list. Used by the printed inspection sheet. */
  formBody?: (ctx: {
    values: Record<string, unknown>;
    onChange: (name: string, value: unknown) => void;
    onPatch: (patch: Record<string, unknown>) => void;
    readOnly: boolean;
    recordId: string | number | null;
    isNew: boolean;
  }) => React.ReactNode;
  framed?: boolean;
  backHref?: string;
  backLabel?: string;
  titleBlue?: boolean;
  newDefaults?: () => Record<string, unknown>;
  newDefaultsKey?: string;
  /** Open on a new record (form view) filled from newDefaults. */
  startNew?: boolean;
  validate?: (values: Record<string, unknown>, ctx: { isNew: boolean }) => string | null;
  sheetMode?: "fields" | "summary";
  /** Open in this view unless the URL has ?view=. Inspection / QC forms use form. */
  preferView?: RecordView;
  /** Load the full record when the list omitted heavy fields such as signature images. */
  loadRecord?: (id: string | number) => Promise<T>;
}) {
  const { t } = useI18n();
  const router = useRouter();
  const readId = useCallback(
    (row: T) => (getId ? getId(row) : ((row as Record<string, unknown>)[idField as string] as string | number)),
    [getId, idField]
  );
  const [extra, setExtra] = useState<T | null>(null);
  const [full, setFull] = useState<T | null>(null);
  const lookupSeq = useRef(0);
  const skipUrlSync = useRef(false);
  const baseRows = records ?? [];
  const rows = useMemo(() => {
    const merged = full
      ? baseRows.map((row) => (String(readId(row)) === String(readId(full)) ? full : row))
      : baseRows;
    if (!extra) return merged;
    const extraId = String(readId(extra));
    return [extra, ...merged.filter((row) => String(readId(row)) !== extraId)];
  }, [extra, full, baseRows, readId]);
  const paramName = recordParam ?? String(idField);
  const defaultView = useDefaultView();
  // A link that points at one record (…?nr=12) opens that record's form.
  const [viewChoice, setView] = useState<RecordView | null>(startNew || preferView === "form" ? "form" : preferView ?? null);
  const view = viewChoice ?? preferView ?? defaultView;
  // A link such as /anodes?anode_nr=UA29686 must show that record. The choice is
  // applied after mount because the server render has no query string.
  const [linkSerial, setLinkSerial] = useState("");
  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    const serial = query.get(paramName) ?? "";
    const viewParam = query.get("view");
    if (serial) setLinkSerial(serial);
    if (viewParam === "form" || viewParam === "datasheet") {
      setView(viewParam);
      return;
    }
    if (serial) setView(preferView ?? "datasheet");
  }, [paramName, preferView]);
  const [index, setIndex] = useState(0);
  const [isNew, setIsNew] = useState(startNew);
  const [findValue, setFindValue] = useState("");
  const [saveError, setSaveError] = useState("");
  const [saveNotice, setSaveNotice] = useState("");
  const pinnedId = useRef("");
  const keepNotice = useRef(false);
  const [values, setValues] = useState<Record<string, unknown>>(() => valuesFromRecord(fields, null));
  const [sheetPeek, setSheetPeek] = useState(false);
  const sheetRelatedRef = useRef<HTMLDivElement>(null);

  const current = !isNew && rows[index] ? rows[index] : null;

  useEffect(() => {
    if (isNew || rows.length === 0) return;
    if (index > rows.length - 1) setIndex(rows.length - 1);
  }, [rows.length, index, isNew]);

  useEffect(() => {
    if (skipUrlSync.current) {
      skipUrlSync.current = false;
      return;
    }
    const query = new URLSearchParams(window.location.search);
    // A record number can be reused (Element No, serials), so an explicit row id wins.
    const idParam = paramName !== String(idField) ? query.get(String(idField)) : null;
    if (idParam && rows.length > 0) {
      const byId = rows.findIndex((row) => String(readId(row)) === String(idParam));
      if (byId >= 0) {
        setIsNew(false);
        setIndex(byId);
        return;
      }
    }
    const wanted = query.get(paramName);
    if (!wanted || rows.length === 0) return;
    const found = rows.findIndex((row) => {
      if (String(readId(row)) === String(wanted)) return true;
      const named = (row as Record<string, unknown>)[paramName];
      if (named != null && String(named) === String(wanted)) return true;
      return named != null && sameNr(String(named), wanted);
    });
    if (found >= 0) {
      setIsNew(false);
      setIndex(found);
    }
    // Intentionally not depending on readId identity.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, paramName]);

  useEffect(() => {
    const wanted = pinnedId.current;
    if (!wanted || rows.length === 0) return;
    const found = rows.findIndex((row) => {
      const id = String(readId(row));
      return id === wanted || sameNr(id, wanted);
    });
    if (found < 0) return;
    pinnedId.current = "";
    setIsNew(false);
    setIndex(found);
  }, [rows, readId]);

  const currentId = current ? String(readId(current)) : isNew ? "__new__" : "";
  const showSheetRelated = view === "datasheet" && Boolean(sheetRelated) && sheetPeek && Boolean(current) && !isNew;

  useEffect(() => {
    if (!loadRecord || isNew || !current) {
      setFull(null);
      return;
    }
    const id = readId(current);
    let cancelled = false;
    void loadRecord(id).then((row) => {
      if (!cancelled) setFull(row);
    });
    return () => {
      cancelled = true;
    };
    // Reload only when the open record changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentId, isNew, loadRecord]);

  useEffect(() => {
    if (!showSheetRelated) return;
    sheetRelatedRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [showSheetRelated, currentId]);

  useEffect(() => {
    const defaults = newDefaults?.() ?? {};
    if (formBody) {
      if (!current) {
        setValues({ ...defaults });
        setSaveError("");
        return;
      }
      const copy: Record<string, unknown> = {};
      for (const [key, value] of Object.entries(current as Record<string, unknown>)) {
        if (Array.isArray(value)) {
          copy[key] = value;
          continue;
        }
        if (value !== null && typeof value === "object") {
          const proto = Object.getPrototypeOf(value);
          if (proto === Object.prototype || proto === null) copy[key] = value;
          continue;
        }
        copy[key] = value;
      }
      setValues(copy);
      setSaveError("");
      return;
    }
    if (isNew) {
      setValues({ ...valuesFromRecord(fields, null), ...defaults });
    } else {
      setValues(valuesFromRecord(fields, current));
    }
    setSaveError("");
    if (keepNotice.current) keepNotice.current = false;
    else setSaveNotice("");
    // Reset draft when the record changes, and again when the full row (signatures) arrives.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentId, isNew, full]);

  useEffect(() => {
    if (!isNew) return;
    const defaults = newDefaults?.() ?? {};
    setValues((current) => {
      const next = { ...current };
      for (const [key, value] of Object.entries(defaults)) {
        if (value == null || value === "") continue;
        if (!String(next[key] ?? "").trim()) next[key] = value;
      }
      return next;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isNew, newDefaultsKey]);

  function go(nextIndex: number) {
    const clamped = Math.max(0, Math.min(nextIndex, Math.max(rows.length - 1, 0)));
    setIsNew(false);
    setIndex(clamped);
    if (rows[clamped]) {
      const row = rows[clamped] as Record<string, unknown>;
      const token = row[paramName] ?? readId(rows[clamped]);
      const url = new URL(window.location.href);
      // Keep other query keys (e.g. tab=). Record id is for navigation/selection only —
      // list pages must not treat it as a search filter.
      url.searchParams.set(paramName, String(token));
      if (paramName !== String(idField)) url.searchParams.set(String(idField), String(readId(rows[clamped])));
      router.replace(`${url.pathname}?${url.searchParams.toString()}`, { scroll: false });
    }
  }

  function handleFind(q: string) {
    setFindValue(q);
    if (!q) return;
    const needle = q.toLowerCase();
    const found = rows.findIndex((row) =>
      Object.values(row as Record<string, unknown>).some((v) => v != null && String(v).toLowerCase().includes(needle))
    );
    if (found >= 0) go(found);
  }

  async function handleCommit(name: string, value: unknown) {
    if (!String(value ?? "").trim()) return;
    const nextValues = { ...values, [name]: value };
    const seq = ++lookupSeq.current;

    if (onSuggest) {
      try {
        const patch = await onSuggest(name, value, nextValues);
        if (seq !== lookupSeq.current) return;
        if (patch) {
          setValues((prev) => {
            const merged: Record<string, unknown> = { ...prev, [name]: value };
            for (const [key, raw] of Object.entries(patch)) {
              if (key === name) continue;
              const field = fields.find((f) => f.name === key);
              merged[key] = field ? toAccessValue(field.type, raw) : raw ?? "";
            }
            return merged;
          });
          return;
        }
      } catch {
        // Fall through to onLookup when suggest fails.
      }
    }

    if (!onLookup) return;
    try {
      const found = await onLookup(name, value, nextValues, { isNew });
      if (seq !== lookupSeq.current || !found) return;
      skipUrlSync.current = true;
      setValues(valuesFromRecord(fields, found));
      setExtra(found);
      setIsNew(false);
      setIndex(0);
    } catch {
      // Keep the value the user typed when the lookup is unavailable.
    }
  }

  function savedIdentity(result: unknown, fallback: unknown): string {
    if (result && typeof result === "object") {
      const row = result as Record<string, unknown>;
      const fromRow = row[String(idField)];
      if (fromRow != null && fromRow !== "") return String(fromRow);
    }
    if (fallback != null && fallback !== "") return String(fallback);
    return "";
  }

  async function handleSave() {
    const payload = formBody ? values : accessPayload(fields, values);
    const message = validate?.(payload, { isNew: isNew || !current });
    if (message) {
      setSaveError(message);
      setSaveNotice("");
      return;
    }
    setSaveError("");
    setSaveNotice("");
    try {
      if (isNew || !current) {
        const created = await onCreate(payload);
        const createdId = savedIdentity(created, payload[String(idField)]);
        if (createdId) {
          pinnedId.current = createdId;
          keepNotice.current = true;
          setIsNew(false);
        }
      } else {
        const oldId = readId(current);
        const saved = await onSave(oldId, payload);
        if (!formBody && saved && typeof saved === "object") setValues(valuesFromRecord(fields, saved));
        const nextId = savedIdentity(saved, payload[String(idField)] ?? oldId);
        if (nextId) pinnedId.current = nextId;
        if (nextId && nextId !== String(oldId)) {
          keepNotice.current = true;
          const url = new URL(window.location.href);
          url.searchParams.set(paramName, nextId);
          if (paramName !== String(idField)) url.searchParams.set(String(idField), nextId);
          skipUrlSync.current = true;
          router.replace(`${url.pathname}?${url.searchParams.toString()}`, { scroll: false });
        }
      }
      setSaveNotice(t("common.saved"));
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : String(err));
    }
  }

  async function ensureExportId(): Promise<Record<string, unknown>> {
    if (!exportSavesNew || !canEdit) {
      if (pinnedId.current) return { id: pinnedId.current };
      if (current && !isNew) return { id: readId(current) };
      return {};
    }
    const creating = isNew || !current;
    const payload = formBody ? values : accessPayload(fields, values);
    const message = validate?.(payload, { isNew: creating });
    if (message) throw new Error(message);
    if (creating) {
      const created = await onCreate(payload);
      const createdId = savedIdentity(created, null);
      if (!createdId) throw new Error(t("common.export"));
      pinnedId.current = createdId;
      keepNotice.current = true;
      setIsNew(false);
      setSaveNotice(t("common.saved"));
      return { id: createdId };
    }
    const oldId = readId(current);
    const saved = await onSave(oldId, payload);
    const nextId = savedIdentity(saved, oldId);
    if (nextId) pinnedId.current = nextId;
    setSaveNotice(t("common.saved"));
    return { id: nextId || oldId };
  }

  function handleDelete() {
    if (!current) return;
    const msg = confirmDelete ? confirmDelete(current) : t("common.confirmDeleteGeneric");
    void appConfirm(msg).then((ok) => { if (ok) onDelete(readId(current)); });
  }

  const yes = t("common.yes");
  const no = t("common.no");
  const sheetColumns = useMemo(() => {
    if (sheetMode === "summary" && columns.length) return columns;
    const used = new Set<string>();
    const out: Column<T>[] = [];
    if (fields.length) {
      for (const field of fields) {
        used.add(field.name);
        const summary = columns.find((column) => column.key === field.name);
        out.push({
          key: field.name,
          header: field.label,
          className: field.type === "textarea" ? "max-w-[18rem] whitespace-normal" : undefined,
          render: (row) => {
            const editing =
              canEdit &&
              !isNew &&
              currentId !== "" &&
              String(readId(row)) === currentId &&
              !HIDDEN_SHEET_KEYS.has(field.name);
            if (editing) return <SheetEdit field={field} value={values[field.name]} onChange={(name, value) => setValues((v) => ({ ...v, [name]: value }))} />;
            return summary?.render ? summary.render(row) : fieldPlain(field, row, yes, no) || "—";
          },
          filterText: (row) => {
            const shown = fieldPlain(field, row, yes, no);
            const raw = (row as Record<string, unknown>)[field.name];
            const plain = raw == null ? "" : String(raw);
            return shown && plain && shown !== plain ? `${shown} ${plain}` : shown || plain;
          },
        });
      }
      for (const column of columns) {
        if (used.has(column.key)) continue;
        used.add(column.key);
        out.push(column);
      }
    } else {
      for (const column of columns) {
        used.add(column.key);
        out.push(column);
      }
      for (const row of rows.slice(0, 40)) {
        for (const [key, value] of Object.entries(row as Record<string, unknown>)) {
          if (used.has(key) || HIDDEN_SHEET_KEYS.has(key)) continue;
          if (value !== null && typeof value === "object") continue;
          if (typeof value === "string" && (value.startsWith("data:") || value.length > 400)) continue;
          used.add(key);
          out.push({ key, header: humanizeKey(key) });
        }
      }
    }
    return out;
  }, [fields, columns, rows, yes, no, sheetMode, canEdit, isNew, currentId, readId, values]);

  function locate(row: T) {
    return rows.findIndex((item) => String(readId(item)) === String(readId(row)));
  }

  if (isLoading) return <LoadingState />;
  if (error) return <ErrorState message={error.message} />;

  function selectSheetRow(row: T) {
    const found = locate(row);
    if (found < 0) return;
    go(found);
    setSheetPeek(true);
  }

  function openSheetRow(row: T) {
    const found = locate(row);
    if (found < 0) return;
    go(found);
    setSheetPeek(false);
    setView("form");
  }

  const alerts = (
    <>
      {saveError ? (
        <p className="mb-2 border-2 border-[#b54a4a] bg-[#fde8e8] px-2 py-1 text-[11px] font-semibold text-[#8a1f1f]">
          {saveError}
        </p>
      ) : null}
      {saveNotice ? (
        <p className="mb-2 border-2 border-[#2f7d32] bg-[#e7f6e7] px-2 py-1 text-[11px] font-semibold text-[#0d5c0d]">
          {saveNotice}
        </p>
      ) : null}
    </>
  );

  const body =
    view === "datasheet" ? (
      <div className={showSheetRelated ? "access-sheet-with-related" : undefined}>
        {alerts}
        {fields
          .filter((field) => field.type === "combo")
          .map((field) => (
            <datalist id={`sheet-combo-${field.name}`} key={field.name}>
              {field.options?.map((opt) => (
                <option key={opt.value} value={opt.value} />
              ))}
            </datalist>
          ))}
        <DatasheetPane
          columns={sheetColumns}
          rows={rows}
          keyField={idField}
          selectedKey={current ? readId(current) : null}
          revealQuery={linkSerial}
          revealField={paramName}
          canEdit={canEdit}
          emptyTitle={t("common.noRecordsFound")}
          onSelect={selectSheetRow}
          onOpen={openSheetRow}
          onDelete={
            canEdit
              ? (row) => {
                  const msg = confirmDelete ? confirmDelete(row) : t("common.confirmDeleteGeneric");
                  void appConfirm(msg).then((ok) => { if (ok) onDelete(readId(row)); });
                }
              : undefined
          }
        />
        {showSheetRelated && current && sheetRelated ? (
          <div ref={sheetRelatedRef} className="access-sheet-related">
            {sheetRelated(current)}
          </div>
        ) : null}
      </div>
      ) : (
        <>
          {alerts}
          {formBody ? (
            formBody({
              values,
              onChange: (name, value) => setValues((v) => ({ ...v, [name]: value })),
              onPatch: (patch) => setValues((v) => ({ ...v, ...patch })),
              readOnly: !canEdit,
              recordId: current ? readId(current) : null,
              isNew,
            })
          ) : (
            <AccessFields
              fields={fields}
              values={values}
              onChange={(name, value) => setValues((v) => ({ ...v, [name]: value }))}
              onCommit={onLookup || onSuggest ? handleCommit : undefined}
              readOnly={!canEdit}
            />
          )}
          {current && related ? related(current) : null}
        </>
      );

  const nav = (
        <AccessNav
          index={isNew ? rows.length : index}
          total={rows.length}
          isNew={isNew}
          canEdit={canEdit}
          onFirst={() => go(0)}
          onPrev={() => go(index - 1)}
          onNext={() => go(index + 1)}
          onLast={() => go(rows.length - 1)}
          onNew={() => {
            pinnedId.current = "";
            setExtra(null);
            setIsNew(true);
            setSheetPeek(false);
            setView("form");
            setSaveError("");
            setValues({
              ...(formBody ? {} : valuesFromRecord(fields, null)),
              ...(newDefaults?.() ?? {}),
            });
          }}
          onSave={handleSave}
          onDelete={handleDelete}
          onFind={handleFind}
          findValue={findValue}
          saving={submitting}
          view={view}
          onView={(next) => {
            setView(next);
            if (next === "datasheet" && current && !isNew) setSheetPeek(true);
            if (next === "form") setSheetPeek(false);
          }}
          hideFind={view === "datasheet"}
        />
  );

  if (!framed) {
    return (
      <div>
        <div className="access-form-nav access-form-nav-top mb-2">{nav}</div>
        {body}
      </div>
    );
  }

  return (
    <AccessFormWindow
      caption={caption}
      helpKey={helpKey}
      backHref={backHref}
      backLabel={backLabel}
      titleBlue={titleBlue}
      commands={
        <>
          {exportPrefix ? (
            <ExportButtons
              prefix={exportPrefix}
              params={{
                ...exportParams,
                ...(pinnedId.current
                  ? { id: pinnedId.current }
                  : current && !isNew
                    ? { id: readId(current) }
                    : {}),
              }}
              prepare={exportSavesNew ? ensureExportId : undefined}
              filenameBase={filenameBase}
              exportColumns={fields
                .filter((f) => !HIDDEN_SHEET_KEYS.has(f.name))
                .map((f) => ({ key: f.name, label: f.label }))}
            />
          ) : null}
          {commands}
        </>
      }
      nav={nav}
    >
      {body}
    </AccessFormWindow>
  );
}

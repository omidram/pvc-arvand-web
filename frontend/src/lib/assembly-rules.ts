/** Assembly Data cell position: Uhde BM racks 001–168. */

export const CELL_POSITION_MIN = 1;
export const CELL_POSITION_MAX = 168;

export function normalizeCellPosition(value: unknown): string | null {
  const text = String(value ?? "").trim();
  if (!text) return null;
  if (!/^\d{1,3}$/.test(text)) {
    throw new Error("range");
  }
  const number = Number(text);
  if (number < CELL_POSITION_MIN || number > CELL_POSITION_MAX) {
    throw new Error("range");
  }
  return String(number).padStart(3, "0");
}

function lifeDay(value: unknown): string | null {
  const text = String(value ?? "").trim().slice(0, 10);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return null;
  const year = Number(text.slice(0, 4));
  if (year < 1990 || year > 2045) return null;
  return text;
}

export function assemblyDateOrderError(
  values: Record<string, unknown>,
  t: (path: string) => string,
): string | null {
  const steps = ["assembly_date", "commissioning_date", "decommissioning_date", "disassembly_date"] as const;
  let previous: string | null = null;
  for (const field of steps) {
    const day = lifeDay(values[field]);
    if (!day) continue;
    if (previous && day < previous) return t("elements.dateOrder");
    previous = day;
  }
  return null;
}

export function assemblyPositionError(
  value: unknown,
  t: (path: string) => string,
): string | null {
  try {
    normalizeCellPosition(value);
    return null;
  } catch {
    return t("elements.positionRange");
  }
}

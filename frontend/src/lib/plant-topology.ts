/** Cell-room layout shared with the monitoring schematic. */

export const TRAIN_LETTERS = ["A", "B", "C", "D", "E", "F", "G", "H", "J", "K", "L", "M"] as const;

export const RACKS = [
  { id: "1" as const, start: 1, end: 84 },
  { id: "2" as const, start: 85, end: 168 },
];

/** L2 and M2: row 1 is 1–83, row 2 starts at 84. */
export const BLUESTAR_ROW_SPLIT = 83;

/** Spare Denora slots. Hidden on the arrangement map until a cell is installed there. */
export const DENORA_OPTIONAL_POSITIONS = new Set([83, 84, 166, 167, 168]);

/** 12 cells per row. Row 73–84 ends rack 1; row 85 starts rack 2, one grid row later. */
export function denoraGridPlace(position: number): { column: number; row: number } {
  const band = Math.floor((position - 1) / 12);
  return {
    column: ((position - 1) % 12) + 1,
    row: position <= 84 ? band + 1 : band + 2,
  };
}

export function racksFor(name?: string | null) {
  if (isBluestarElectrolyzer(name)) {
    return [
      { id: "1" as const, start: 1, end: BLUESTAR_ROW_SPLIT },
      { id: "2" as const, start: BLUESTAR_ROW_SPLIT + 1, end: RACKS[1].end },
    ];
  }
  return RACKS;
}

export type TrainId = "1" | "2";

const LETTER_SET = new Set<string>(TRAIN_LETTERS);

/** Placeholder / legacy tags that must never appear in electrolyzer combos. */
export const INVALID_ELECTROLYZER_NAMES = new Set(["0", "NO", "REJ", "-", "—", "*", "N/A", "NA", "NONE"]);

export function isValidElectrolyzerName(name: string | null | undefined): boolean {
  const raw = (name || "").trim().toUpperCase();
  return Boolean(raw) && !INVALID_ELECTROLYZER_NAMES.has(raw);
}

/** Canonical UI / plant form: letter then train digit — A1, B2, K2, … */
export function electrolyzerName(train: TrainId, letter: string): string {
  return `${letter.toUpperCase()}${train}`;
}

/** Side units. They are not cell-room electrolyzers and get their own shutdown entry. */
export const AUX_PLANT_PARTS = ["320", "370"] as const;

export function isAuxPlantPart(value: string | null | undefined): boolean {
  return (AUX_PLANT_PARTS as readonly string[]).includes((value || "").trim());
}

/** Full cell-room list (24): train 1 (A1–M1), then train 2 (A2–M2). No I. */
export function allElectrolyzers(): string[] {
  return (["1", "2"] as const).flatMap((train) => TRAIN_LETTERS.map((letter) => `${letter}${train}`));
}

/** Normalize 1A / A1 / a1 → A1. Leaves non-cell-room names unchanged. */
export function formatElectrolyzer(name: string | null | undefined): string {
  const raw = (name || "").trim().toUpperCase();
  if (!raw || !isValidElectrolyzerName(raw)) return "";
  const letterFirst = raw.match(/^([A-HJ-M])([12])$/);
  if (letterFirst) return `${letterFirst[1]}${letterFirst[2]}`;
  const digitFirst = raw.match(/^([12])([A-HJ-M])$/);
  if (digitFirst) return `${digitFirst[2]}${digitFirst[1]}`;
  return raw;
}

export function electrolyzerAliases(name: string | null | undefined): string[] {
  const display = formatElectrolyzer(name);
  if (!display) return [];
  const letter = display[0];
  const train = display.slice(1);
  if (LETTER_SET.has(letter) && (train === "1" || train === "2")) {
    return Array.from(new Set([display, `${train}${letter}`, (name || "").trim().toUpperCase()].filter(Boolean)));
  }
  return [display];
}

export function compareElectrolyzers(a: string, b: string): number {
  const left = formatElectrolyzer(a);
  const right = formatElectrolyzer(b);
  const rank = (name: string): [number, string, string] => {
    const match = name.match(/^([A-HJ-M])([12])$/);
    if (!match) return [2, name, name];
    return [Number(match[2]) - 1, match[1], name];
  };
  const la = rank(left);
  const lb = rank(right);
  if (la[0] !== lb[0]) return la[0] - lb[0];
  if (la[1] !== lb[1]) return la[1].localeCompare(lb[1]);
  return la[2].localeCompare(lb[2], undefined, { numeric: true });
}

/** Chinese Bluestar electrolyzers. A bipolar plate, not a Denora element stack. */
export function isBluestarElectrolyzer(name: string | null | undefined): boolean {
  const id = formatElectrolyzer(name);
  return id === "L2" || id === "M2";
}

export function trainOf(electrolyzer: string): TrainId | null {
  const name = formatElectrolyzer(electrolyzer);
  if (name.endsWith("1")) return "1";
  if (name.endsWith("2")) return "2";
  return null;
}

export function positionNumber(position: string): number | null {
  const value = Number(position);
  return Number.isFinite(value) ? value : null;
}

export function rackOf(position: string): (typeof RACKS)[number] | null {
  const value = positionNumber(position);
  if (value == null) return null;
  return RACKS.find((rack) => value >= rack.start && value <= rack.end) ?? null;
}

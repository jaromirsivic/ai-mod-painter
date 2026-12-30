/**
 * The polygons and TicTacs made of keypoints, and the saved sets of them.
 *
 * See `core/keypoint_polygons.py` and `core/keypoint_sets.py`. They are saved in the same form as
 * there; a TicTac has `spheres` instead of `points`. Colors are `#AARRGGBB`.
 */

const COLORS = ["FF3B30", "00B7FF", "FFD60A", "34D058", "FF6AD5", "FF9500", "9B6BFF", "00D5B0"];
const LINE_ALPHA = "FF";
const FILL_ALPHA = "4D"; // 30 %
const TIC_TAC_SPHERES = 2;
const COLOR = /^#[0-9A-Fa-f]{8}$/;

interface Colors {
  line: string;
  fill: string;
  /** The name given by the user, empty without one. */
  title: string;
}
export interface Polygon extends Colors {
  points: string[];
}
export interface TicTac extends Colors {
  spheres: string[];
}
export type Shape = Polygon | TicTac;

/** What is drawn of the keypoints: all but the unticked ones, and the shapes. */
export interface KeypointSet {
  unticked: string[];
  polygons: Shape[];
}

export const EMPTY_SET: KeypointSet = { unticked: [], polygons: [] };

export const isTicTac = (shape: Shape): shape is TicTac => "spheres" in shape;
export const namesOf = (shape: Shape) => (isTicTac(shape) ? shape.spheres : shape.points);
export const withNames = (shape: Shape, names: string[]): Shape =>
  isTicTac(shape) ? { ...shape, spheres: names } : { ...shape, points: names };
export const isFull = (shape: Shape) =>
  isTicTac(shape) && shape.spheres.length >= TIC_TAC_SPHERES;

/** One without points, in the first color no other line has. */
export function newShape(kind: "polygon" | "tictac", others: readonly Shape[]): Shape {
  const used = new Set(others.map((shape) => shape.line.slice(3).toUpperCase()));
  const color = COLORS.find((c) => !used.has(c)) ?? COLORS[others.length % COLORS.length];
  const colors = { line: `#${LINE_ALPHA}${color}`, fill: `#${FILL_ALPHA}${color}`, title: "" };
  return kind === "tictac" ? { spheres: [], ...colors } : { points: [], ...colors };
}

/** What a shape without a name is called: its kind and number. */
export function numbered(shapes: readonly Shape[], row: number): string {
  const ticTac = isTicTac(shapes[row]);
  const number = shapes.slice(0, row + 1).filter((shape) => isTicTac(shape) === ticTac).length;
  return `${ticTac ? "TicTac" : "Polygon"} ${number}`;
}

export function describe(shapes: readonly Shape[], row: number): string {
  const count = namesOf(shapes[row]).length;
  const what = isTicTac(shapes[row]) ? "sphere" : "point";
  const name = shapes[row].title || numbered(shapes, row);
  return `${name}  (${count} ${what}${count === 1 ? "" : "s"})`;
}

/** The color for CSS, which has the alpha at the end. */
export const cssColor = (color: string) => `#${color.slice(3)}${color.slice(1, 3)}`;
export const fromCssColor = (color: string) =>
  `#${(color.slice(7, 9) || "ff") + color.slice(1, 7)}`.toUpperCase();

// --- reading what was saved ---------------------------------------------------------------

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isNames = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every((name) => typeof name === "string");
const isColor = (value: unknown): value is string => typeof value === "string" && COLOR.test(value);

function readShape(entry: unknown): Shape | null {
  if (!isObject(entry)) return null;
  const { line, fill, title = "" } = entry;
  const names = "spheres" in entry ? entry.spheres : entry.points;
  if (!isNames(names) || !isColor(line) || !isColor(fill) || typeof title !== "string") return null;
  const unique = [...new Set(names)];
  if (!("spheres" in entry)) return { points: unique, line, fill, title };
  return unique.length <= TIC_TAC_SPHERES ? { spheres: unique, line, fill, title } : null;
}

/** Entries that cannot be used are left out. */
export function readShapes(entries: unknown): Shape[] {
  if (!Array.isArray(entries)) return [];
  return entries.map(readShape).filter((shape) => shape !== null);
}

/** `null` for one that cannot be read whole. */
export function readSet(entry: unknown): KeypointSet | null {
  if (!isObject(entry) || !isNames(entry.unticked) || !Array.isArray(entry.polygons)) return null;
  const polygons = readShapes(entry.polygons);
  if (polygons.length !== entry.polygons.length) return null;
  return { unticked: entry.unticked, polygons };
}

/** The saved sets by their names; one that cannot be read whole is left out. */
export function readSets(value: unknown): Record<string, KeypointSet> {
  if (!isObject(value)) return {};
  const sets: Record<string, KeypointSet> = {};
  for (const [name, entry] of Object.entries(value)) {
    const set = readSet(entry);
    if (set) sets[name] = set;
  }
  return sets;
}

/** The order of the unticked names means nothing. */
export function sameSet(a: KeypointSet, b: KeypointSet): boolean {
  const plain = ({ unticked, polygons }: KeypointSet) =>
    JSON.stringify([
      [...unticked].sort(),
      polygons.map((shape) => [isTicTac(shape), namesOf(shape), shape.line, shape.fill, shape.title]),
    ]);
  return plain(a) === plain(b);
}

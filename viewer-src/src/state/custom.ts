/** The keypoints the user adds to the aircraft models. See `core/custom_keypoints.py`. */

export const MAX_CUSTOM = 99;
const NAME = /^Custom (\d\d)$/;

export interface CustomKeypoint {
  name: string;
  /** Metres relative to the root of the aircraft with the wing not bent. */
  x: number;
  y: number;
  z: number;
  /** The radius of a sphere, 0 for a point. */
  r: number;
  /** It was put on the surface and moves with a bent wing; one in space stays where it is. */
  onPlane: boolean;
}

export interface CustomModel {
  /** Sorted by name. */
  points: CustomKeypoint[];
  /** The highest number the model ever had. */
  last: number;
}

export type CustomKeypoints = Record<string, CustomModel>;

const EMPTY: CustomModel = { points: [], last: 0 };
export const customOf = (all: CustomKeypoints, model: string) => all[model] ?? EMPTY;

const nameOf = (number: number) => `Custom ${String(number).padStart(2, "0")}`;

/** The numbers of those that came with the dataset; they cannot be given again. */
export const numbersIn = (names: readonly string[]) =>
  names.flatMap((name) => NAME.exec(name)?.[1] ?? []).map(Number);

/** The name of the next one, `null` when the model is full.
 *
 * The number of a removed one comes again only after the last, so that a polygon with a removed
 * point does not get another one unnoticed. */
export function nextNumber(model: CustomModel, taken: readonly number[]): number | null {
  const next = Math.max(model.last, ...taken, 0) + 1;
  if (next <= MAX_CUSTOM) return next;
  const used = new Set([...taken, ...numbersIn(model.points.map((point) => point.name))]);
  for (let n = 1; n <= MAX_CUSTOM; n++) if (!used.has(n)) return n;
  return null;
}

/** `taken` are the numbers that came with the dataset. */
export function addCustom(
  all: CustomKeypoints,
  model: string,
  point: Omit<CustomKeypoint, "name">,
  taken: readonly number[] = [],
): [CustomKeypoints, string] {
  const own = customOf(all, model);
  const number = nextNumber(own, taken);
  if (number === null) throw new Error(`${model} has ${MAX_CUSTOM} custom keypoints already`);
  const name = nameOf(number);
  const points = [...own.points, { ...point, name }].sort((a, b) => (a.name < b.name ? -1 : 1));
  return [{ ...all, [model]: { points, last: Math.max(own.last, number) } }, name];
}

export function changeCustom(
  all: CustomKeypoints,
  model: string,
  name: string,
  values: Partial<Pick<CustomKeypoint, "x" | "y" | "z" | "r">>,
): CustomKeypoints {
  const own = customOf(all, model);
  const points = own.points.map((p) => (p.name === name ? { ...p, ...values } : p));
  return { ...all, [model]: { ...own, points } };
}

export function removeCustom(all: CustomKeypoints, model: string, name: string): CustomKeypoints {
  const own = customOf(all, model);
  return { ...all, [model]: { ...own, points: own.points.filter((p) => p.name !== name) } };
}

/** What was saved; points that cannot be used are left out. */
export function readCustom(value: unknown): CustomKeypoints {
  if (typeof value !== "object" || value === null) return {};
  const all: CustomKeypoints = {};
  for (const [model, own] of Object.entries(value as Record<string, Partial<CustomModel>>)) {
    if (!Array.isArray(own?.points)) continue;
    const points = own.points.filter(
      (p) =>
        p &&
        NAME.test(p.name) &&
        [p.x, p.y, p.z, p.r].every(Number.isFinite) &&
        p.r >= 0 &&
        typeof p.onPlane === "boolean",
    );
    const numbers = numbersIn(points.map((point) => point.name));
    const last = Number.isInteger(own.last) ? own.last! : 0;
    all[model] = { points, last: Math.max(last, ...numbers, 0) };
  }
  return all;
}

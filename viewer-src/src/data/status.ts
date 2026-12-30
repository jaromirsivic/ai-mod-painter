/**
 * The texts of the status bar under the image. The same as `core/status.py` of the application;
 * `tests/golden.test.ts` compares them.
 */

import type { Rectangle } from "../geometry/view";

/** Of more rectangles than this the status bar only counts the rest. */
const BOXES_NAMED = 3;
/** The largest distance a depth image holds; it also stands for every larger one. */
const MAX_CM = 0xffffff;

/** Red, green, blue and alpha of a pixel, not premultiplied. */
export type Rgba = readonly number[];

export interface Box {
  rectangle: Rectangle;
  /** The type of its aircraft. */
  aircraft: string;
}

export function formatZoom(zoom: number): string {
  const percent = zoom * 100;
  const text = percent < 10 ? (Math.round(percent * 10) / 10).toFixed(1) : Math.round(percent);
  return `zoom ${text} %`;
}

export function formatPixel(x: number, y: number, rgba: Rgba): string {
  const hex = rgba.map((value) => value.toString(16).padStart(2, "0")).join("");
  return `${x},${y}  #${hex.toUpperCase()}`;
}

/** What a pixel of the depth image says in centimetres; `null` for infinity. */
export const distanceCm = ([r, g, b, alpha]: Rgba): number | null =>
  alpha === 0 ? null : r * 65536 + g * 256 + b;

export function formatPixelDistance(cm: number | null): string {
  if (cm === null) return "distance ∞ from camera";
  const metres = `${Math.floor(cm / 100)}.${String(cm % 100).padStart(2, "0")} m`;
  return `distance ${cm >= MAX_CM ? "≥ " : ""}${metres} from camera`;
}

/** The horizontal and the vertical field of view, in degrees with at most three decimals. */
export const formatFov = (fov: readonly number[]): string =>
  `FOV ${fov.map((angle) => `${Number(angle.toFixed(3))}°`).join(" x ")}`;

/** The sizes of the rectangles drawn: those in the image first, and of them the nearest one. */
export function formatBoxes(boxes: readonly Box[], [width, height]: readonly number[]): string {
  const isInside = ({ rectangle: [left, top, right, bottom] }: Box) =>
    right > 0 && left < width && bottom > 0 && top < height;
  const sorted = [...boxes].sort((a, b) => Number(isInside(b)) - Number(isInside(a)));
  const sizes = sorted.map(({ rectangle: [left, top, right, bottom], aircraft }) => ({
    aircraft,
    size: `${Math.round(right - left)} x ${Math.round(bottom - top)}`,
  }));
  if (!sizes.length) return "";
  if (sizes.length === 1) return `rectangle ${sizes[0].size} px`;
  const named = sizes.slice(0, BOXES_NAMED).map(({ aircraft, size }) => `${aircraft} ${size}`);
  const more = sizes.length > BOXES_NAMED ? `  +${sizes.length - BOXES_NAMED}` : "";
  return `rectangles: ${named.join(", ")} px${more}`;
}

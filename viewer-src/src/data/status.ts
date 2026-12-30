/**
 * The texts of the status bar under the image. The same as `core/status.py` of the application;
 * `tests/golden.test.ts` compares them.
 */

import type { Rectangle } from "../geometry/view";

/** Of more rectangles than this the status bar only counts the rest. */
const BOXES_NAMED = 3;
/** The largest distance a depth image holds; it also stands for every larger one. */
const MAX_CM = 0xffffff;

const SEPARATOR = " | ";
/** The place kept for the pixel, so that what follows stays where it is as the mouse moves. */
export const LONGEST_PIXEL = " | X: 0000, Y: 0000 | #DDDDDDDD | distance 00000.00 m from camera";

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

/** A text to stand after another one: every value but the zoom begins with the separator. */
export const following = (text: string): string => (text ? SEPARATOR + text : "");

/** The color is `null` when it is not known. */
export function formatPixel(x: number, y: number, rgba: Rgba | null): string {
  const hex = rgba?.map((value) => value.toString(16).padStart(2, "0")).join("");
  return `X: ${x}, Y: ${y}${following(hex ? `#${hex.toUpperCase()}` : "")}`;
}

/** What a pixel of the depth image says in centimetres; `null` for infinity. */
export const distanceCm = ([r, g, b, alpha]: Rgba): number | null =>
  alpha === 0 ? null : r * 65536 + g * 256 + b;

export function formatPixelDistance(cm: number | null): string {
  if (cm === null) return "distance ∞ from camera";
  const metres = `${Math.floor(cm / 100)}.${String(cm % 100).padStart(2, "0")} m`;
  return `distance ${cm >= MAX_CM ? "≥ " : ""}${metres} from camera`;
}

/** The diagonal field of view in whole degrees, of the horizontal and the vertical one. */
export function formatFov(fov: readonly [number, number]): string {
  const [width, height] = fov.map((angle) => Math.tan((angle * Math.PI) / 360));
  return `FOV ${Math.round((Math.atan(Math.hypot(width, height)) * 360) / Math.PI)}°`;
}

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

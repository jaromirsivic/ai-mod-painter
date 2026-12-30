/** The colors and sizes of what is drawn over an image. The same as in `ui/image_view.py`. */

import type { Dot } from "../geometry/overlay";

export const BACKGROUND = "rgb(48 48 48)";
export const HIDDEN = "rgb(255 161 31)";
export const VISIBLE = "rgb(41 219 69)";
export const UNKNOWN = "rgb(179 179 179)";
export const OUTSIDE = "rgb(242 33 33)";
export const CUSTOM = "rgb(0 70 255)";
export const RIM = "rgb(19 9 3 / 0.94)";
export const PARTIAL = "rgb(255 235 0)";
export const SELECTED = "rgb(255 255 255)";
export const SPHERE_FILL = "rgb(20 235 250 / 0.1)";
export const SPHERE_RIM = "rgb(20 219 245 / 0.9)";
/** Pixels on screen. */
export const SPHERE_RIM_WIDTH = 1.6;
export const BOX_WIDTH = 2;
export const POLYGON_WIDTH = 2;
export const DOT_INNER = 3.1;
export const DOT_OUTER = 4.7;
export const SELECTED_RADIUS = 7;
export const SELECTED_WIDTH = 1.6;
export const CUBE = "rgb(214 220 228)";
export const CUBE_UNDER = "rgb(77 171 247)";
export const CUBE_EDGE = "rgb(84 94 108)";
export const CUBE_TEXT = "rgb(30 36 44)";
/** The height of the letters, when the side of the cube goes from -1 to 1. */
export const CUBE_LETTERS = 0.36;
export const BLINK_MS = 500;

export function dotColor({ outside, hidden }: Pick<Dot, "outside" | "hidden">): string {
  if (outside) return OUTSIDE;
  if (hidden === null) return UNKNOWN;
  return hidden ? HIDDEN : VISIBLE;
}

export function drawDot(ctx: CanvasRenderingContext2D, x: number, y: number, color: string) {
  for (const [radius, fill] of [
    [DOT_OUTER, RIM],
    [DOT_INNER, color],
  ] as const) {
    ctx.fillStyle = fill;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, 2 * Math.PI);
    ctx.fill();
  }
}

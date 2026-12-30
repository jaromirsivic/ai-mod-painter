/** Which part of the image is seen: the zoom, and the image position in the middle of the view.
 *
 * See `ui/image_view.py`. */

import type { Point } from "./matrix";

export const MIN_ZOOM = 1 / 64;
export const MAX_ZOOM = 64;
/** One notch of the wheel. */
const ZOOM_STEP = 2 ** (1 / 4);
/** How far beside the image `fitRect` goes, in image sizes; the rest of the rectangle is cut. */
const FREE_SIZES = 2;
/** Pixels on screen around the image fitted whole. */
const FIT_GAP = 2;
/** What stays free on each side of the aircraft, as a part of the view. */
const FOCUS_MARGIN = 0.1;

export interface View {
  zoom: number;
  centre: Point;
}

export type Rectangle = readonly [left: number, top: number, right: number, bottom: number];

const clampZoom = (zoom: number) => Math.min(Math.max(zoom, MIN_ZOOM), MAX_ZOOM);

function show([left, top, right, bottom]: Rectangle, [w, h]: Point, [gapX, gapY]: Point): View {
  const zoom = Math.min(
    Math.max(w - 2 * gapX, 1) / Math.max(right - left, 1e-9),
    Math.max(h - 2 * gapY, 1) / Math.max(bottom - top, 1e-9),
  );
  return { zoom: clampZoom(zoom), centre: [(left + right) / 2, (top + bottom) / 2] };
}

/** The whole image. */
export function fit([width, height]: Point, size: Point): View {
  return show([0, 0, width, height], size, [FIT_GAP, FIT_GAP]);
}

/** A rectangle of the image in the middle, as large as it goes with a margin around it. */
export function fitRect(rectangle: Rectangle, [width, height]: Point, size: Point): View {
  const [x, y] = [FREE_SIZES * width, FREE_SIZES * height];
  const cut: Rectangle = [
    Math.max(rectangle[0], -x),
    Math.max(rectangle[1], -y),
    Math.min(rectangle[2], width + x),
    Math.min(rectangle[3], height + y),
  ];
  return show(cut, size, [FOCUS_MARGIN * size[0], FOCUS_MARGIN * size[1]]);
}

/** Zoom by notches of the wheel; what is under the `anchor` (pixels of the view) stays there. */
export function zoomed(view: View, steps: number, anchor: Point, size: Point): View {
  const zoom = clampZoom(view.zoom * ZOOM_STEP ** steps);
  const move = (k: 0 | 1) => {
    const offset = anchor[k] - size[k] / 2;
    return view.centre[k] + offset / view.zoom - offset / zoom;
  };
  return { zoom, centre: [move(0), move(1)] };
}

/** Move the image with the mouse, at most as far as `fitRect` can get and one more view. */
export function panned(view: View, by: Point, image: Point, size: Point): View {
  const move = (k: 0 | 1) => {
    const free = FREE_SIZES * image[k] + size[k] / view.zoom / 2;
    return Math.min(Math.max(view.centre[k] - by[k] / view.zoom, -free), image[k] + free);
  };
  return { zoom: view.zoom, centre: [move(0), move(1)] };
}

/** The pixel of the image at a place of the view, `null` beside the image. */
export function pixelAt(view: View, at: Point, [width, height]: Point, size: Point): Point | null {
  const x = Math.floor(view.centre[0] + (at[0] - size[0] / 2) / view.zoom);
  const y = Math.floor(view.centre[1] + (at[1] - size[1] / 2) / view.zoom);
  return x >= 0 && x < width && y >= 0 && y < height ? [x, y] : null;
}

export function toScreen(view: View, [x, y]: Point, size: Point): Point {
  return [
    (x - view.centre[0]) * view.zoom + size[0] / 2,
    (y - view.centre[1]) * view.zoom + size[1] / 2,
  ];
}

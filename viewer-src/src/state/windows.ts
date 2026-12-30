/** Where a window over the page may be dragged. */

/** From the middle of the page, in pixels. */
export type Offset = readonly [x: number, y: number];
type Box = Pick<DOMRect, "left" | "right" | "top" | "bottom">;

/** What stays in the page of the title, so that the window can be dragged back. */
const KEPT = 80;

const clamp = (value: number, low: number, high: number) => Math.max(Math.min(value, high), low);

/** The `wanted` place, or the nearest one with the title in the page. The boxes are those `now`. */
export function reachable(
  wanted: Offset,
  now: Offset,
  box: Box,
  title: Box,
  [width, height]: Offset,
): Offset {
  return [
    clamp(wanted[0], now[0] + KEPT - title.right, now[0] + width - KEPT - title.left),
    // The top wins in a page lower than the title.
    clamp(wanted[1], now[1] - box.top, now[1] + height - title.bottom),
  ];
}

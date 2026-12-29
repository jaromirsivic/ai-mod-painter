/** Draws the keypoints, spheres, polygons, tic tacs and rectangles over the image. */

import type { FolderData } from "../data/dataset";
import { clipLine, clipPolygon, isClosed, type Side } from "../geometry/clipping";
import type { Point } from "../geometry/matrix";
import type { Area, Overlay, SphereOutline } from "../geometry/overlay";
import { toScreen, type View } from "../geometry/view";
import { cssColor } from "../state/shapes";
import * as colors from "./colors";

/** Pixels beside the screen where shapes are cut. */
const BESIDE = 10;

export interface Marks {
  overlay: Overlay | null;
  boxes: FolderData["boxes"];
  /** The custom keypoints are blue now. */
  isBlue: boolean;
}

export function drawMarks(
  ctx: CanvasRenderingContext2D,
  { overlay, boxes, isBlue }: Marks,
  view: View,
  size: Point,
) {
  const map = (points: readonly Point[]) => points.map((point) => toScreen(view, point, size));
  // A point close to the camera plane lands far away: cut shapes and boxes off the screen.
  const edges: Side<Point>[] = [
    ([x]) => x + BESIDE,
    ([, y]) => y + BESIDE,
    ([x]) => size[0] + BESIDE - x,
    ([, y]) => size[1] + BESIDE - y,
  ];
  for (const shape of overlay?.shapes ?? []) {
    if (shape.kind === "sphere") drawSphere(ctx, shape, map(shape.outline), isBlue);
    else drawArea(ctx, shape, map(shape.corners), shape.lines.map(map), edges);
  }
  for (const box of boxes) drawBox(ctx, box, map, size);
  // Hidden dots first, so that they never cover a visible one.
  const dots = overlay?.dots ?? [];
  for (const isHidden of [true, false]) {
    for (const dot of dots) {
      if ((dot.hidden === true) !== isHidden) continue;
      const [x, y] = toScreen(view, [dot.x, dot.y], size);
      const color = isBlue && dot.custom ? colors.CUSTOM : colors.dotColor(dot);
      colors.drawDot(ctx, x, y, color);
    }
  }
}

function trace(ctx: CanvasRenderingContext2D, points: readonly Point[]) {
  points.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
}

function drawSphere(
  ctx: CanvasRenderingContext2D,
  { custom }: SphereOutline,
  outline: Point[],
  isBlue: boolean,
) {
  ctx.beginPath();
  trace(ctx, outline);
  ctx.closePath();
  ctx.fillStyle = colors.SPHERE_FILL;
  ctx.fill();
  ctx.strokeStyle = isBlue && custom ? colors.CUSTOM : colors.SPHERE_RIM;
  ctx.lineWidth = colors.SPHERE_RIM_WIDTH;
  ctx.lineJoin = "round";
  ctx.stroke();
}

function drawArea(
  ctx: CanvasRenderingContext2D,
  { line, fill }: Area,
  corners: Point[],
  lines: Point[][],
  edges: Side<Point>[],
) {
  for (const side of edges) {
    corners = clipPolygon(corners, side);
    lines = lines.flatMap((one) => clipLine(one, side));
  }
  ctx.beginPath();
  trace(ctx, corners);
  ctx.fillStyle = cssColor(fill);
  ctx.fill();
  // One path, so that a transparent line is not darker where its parts meet.
  ctx.beginPath();
  for (const one of lines) {
    trace(ctx, one);
    if (isClosed(one)) ctx.closePath();
  }
  ctx.strokeStyle = cssColor(line);
  ctx.lineWidth = colors.POLYGON_WIDTH;
  ctx.lineJoin = ctx.lineCap = "round";
  ctx.stroke();
}

function drawBox(
  ctx: CanvasRenderingContext2D,
  { rectangle: [left, top, right, bottom], complete }: FolderData["boxes"][number],
  map: (points: readonly Point[]) => Point[],
  [width, height]: Point,
) {
  const [[x0, y0], [x1, y1]] = map([
    [left, top],
    [right, bottom],
  ]);
  const limit = (value: number, most: number) => Math.min(Math.max(value, -BESIDE), most + BESIDE);
  const [x, y] = [limit(x0, width), limit(y0, height)];
  const [w, h] = [limit(x1, width) - x, limit(y1, height) - y];
  if (w <= 0 || h <= 0) return;
  ctx.lineJoin = "miter";
  for (const [color, wide] of [
    [colors.RIM, colors.BOX_WIDTH + 2],
    [complete ? colors.VISIBLE : colors.PARTIAL, colors.BOX_WIDTH],
  ] as const) {
    ctx.strokeStyle = color;
    ctx.lineWidth = wide;
    ctx.strokeRect(x, y, w, h);
  }
}

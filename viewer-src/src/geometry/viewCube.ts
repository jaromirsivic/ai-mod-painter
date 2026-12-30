/**
 * The cube beside a 3D model that turns with it: a click on it looks at the model from there.
 *
 * Every side has 3 x 3 cells, those at an edge or a corner look from between two or three sides.
 * See `core/view_cube.py`.
 */

import { add, dot, type Point, scaled, type Vec3 } from "./matrix";
import type { Orbit, View } from "./orbit";

/** Pixels of the square the cube turns in. */
export const SIZE = 112;
/** Pixels from the middle to a side, so that the corners stay in the square. */
const HALF = 31;
/** Where the middle cell of a side ends, when the side ends at 1. */
const MIDDLE = 0.6;
/** How long the model turns to where the click was. */
export const TURN_MS = 300;
/** How many pixels the letters of a text may point down before it is turned around. */
const UPSIDE_DOWN = 0.5;
/** A side seen from its edge is not drawn. */
const EDGE_ON = 1e-3;
const STEPS = [-1, -MIDDLE, MIDDLE, 1];

/** Where every side points, and what is on the right and up of it, seen from there. */
const SIDES: Record<string, [normal: Vec3, right: Vec3, up: Vec3]> = {
  FRONT: [[-1, 0, 0], [0, -1, 0], [0, 0, 1]],
  BACK: [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
  LEFT: [[0, -1, 0], [1, 0, 0], [0, 0, 1]],
  RIGHT: [[0, 1, 0], [-1, 0, 0], [0, 0, 1]],
  TOP: [[0, 0, 1], [0, 1, 0], [-1, 0, 0]],
  BOTTOM: [[0, 0, -1], [0, -1, 0], [-1, 0, 0]],
};

export interface Cell {
  /** From the model to the eye: the nose is at negative x, the left wing at negative y, z is up. */
  direction: Vec3;
  corners: Point[];
}

export interface Side {
  name: string;
  centre: Point;
  /** From the centre to where the text on the side goes, half as long as the side. */
  right: Point;
  /** Where its letters point. The text is turned around when it would be upside down. */
  up: Point;
  corners: Point[];
  cells: Cell[];
}

/** The one to three sides that show, in pixels of the square. */
export function seenSides(orbit: Orbit): Side[] {
  const [toRight, toTop, forward] = orbit.axes();
  const pixel = (place: Vec3): Point => [
    SIZE / 2 + dot(place, toRight) * HALF,
    SIZE / 2 - dot(place, toTop) * HALF,
  ];
  return Object.entries(SIDES)
    .filter(([, [normal]]) => -dot(forward, normal) >= EDGE_ON)
    .map(([name, [normal, right, up]]) => {
      const at = (x: number, y: number) => add(normal, add(scaled(right, x), scaled(up, y)));
      const corners = (left: number, end: number, low: number, high: number) =>
        [at(left, low), at(end, low), at(end, high), at(left, high)].map(pixel);
      const cells = [0, 1, 2].flatMap((column) =>
        [0, 1, 2].map((row) => ({
          direction: at(column - 1, row - 1),
          corners: corners(STEPS[column], STEPS[column + 1], STEPS[row], STEPS[row + 1]),
        })),
      );
      const centre = pixel(normal);
      const turned = pixel(add(normal, up))[1] - centre[1] > UPSIDE_DOWN ? -1 : 1;
      const away = (axis: Vec3): Point => {
        const [x, y] = pixel(add(normal, axis));
        return [turned * (x - centre[0]), turned * (y - centre[1])];
      };
      return {
        name,
        centre,
        right: away(right),
        up: away(up),
        corners: corners(-1, 1, -1, 1),
        cells,
      };
    });
}

/** How the `Orbit` looks from there. From the top and the bottom the nose points up. */
export function viewFrom([x, y, z]: Vec3): View {
  if (!x && !y) return z > 0 ? [0, 90] : [180, -90];
  const degrees = (angle: number) => (angle * 180) / Math.PI;
  return [(degrees(Math.atan2(y, x)) + 360) % 360, degrees(Math.atan2(z, Math.hypot(x, y)))];
}

/** Such as "top, front, left". */
export function describeView([x, y, z]: Vec3): string {
  const names = [
    z && (z > 0 ? "top" : "bottom"),
    x && (x > 0 ? "back" : "front"),
    y && (y > 0 ? "right" : "left"),
  ];
  return names.filter(Boolean).join(", ");
}

/** How far the model is after a share of `TURN_MS`: it starts and stops slowly. */
export function eased(share: number): number {
  const s = Math.min(Math.max(share, 0), 1);
  return s * s * (3 - 2 * s);
}

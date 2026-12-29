/** Cut polygons and lines at a straight border, and the hull around points. See `core/clipping.py`. */

import type { Point } from "./matrix";

type Vector = readonly number[];
/** How far a point is on the kept side, negative beyond the border; linear in the coordinates. */
export type Side<V extends Vector> = (point: V) => number;

function crossing<V extends Vector>(a: V, b: V, sideA: number, sideB: number): V {
  const t = sideA / (sideA - sideB);
  return a.map((p, i) => p + (b[i] - p) * t) as unknown as V;
}

export function clipPolygon<V extends Vector>(corners: readonly V[], side: Side<V>): V[] {
  const kept: V[] = [];
  corners.forEach((a, i) => {
    const b = corners[(i + 1) % corners.length];
    const [sideA, sideB] = [side(a), side(b)];
    if (sideA >= 0) kept.push(a);
    if (sideA >= 0 !== sideB >= 0) kept.push(crossing(a, b, sideA, sideB));
  });
  return kept;
}

const isSame = (a: Vector, b: Vector) => a.every((v, i) => v === b[i]);

/** The first and the last point are the same. */
export const isClosed = (line: readonly Vector[]) =>
  line.length > 2 && isSame(line[0], line[line.length - 1]);

/** The kept pieces of a line through several points. */
export function clipLine<V extends Vector>(line: readonly V[], side: Side<V>): V[][] {
  const pieces: V[][] = [];
  let joined = false; // the last piece ends at the point the next segment starts with
  for (let i = 0; i + 1 < line.length; i++) {
    const [a, b] = [line[i], line[i + 1]];
    const [sideA, sideB] = [side(a), side(b)];
    if (sideA < 0 && sideB < 0) {
      joined = false;
      continue;
    }
    const start = sideA >= 0 ? a : crossing(a, b, sideA, sideB);
    const end = sideB >= 0 ? b : crossing(a, b, sideA, sideB);
    if (joined) pieces[pieces.length - 1].push(end);
    else pieces.push([start, end]);
    joined = sideB >= 0;
  }
  if (isClosed(line) && pieces.length > 1 && joined && side(line[0]) >= 0) {
    // The cut line still goes through the point where it was closed.
    const last = pieces.pop()!;
    pieces[0] = [...last, ...pieces[0].slice(1)];
  }
  return pieces;
}

function halfHull(points: readonly Point[]): Point[] {
  const half: Point[] = [];
  for (const p of points) {
    while (half.length > 1) {
      const [[ax, ay], [bx, by]] = [half[half.length - 2], half[half.length - 1]];
      if ((bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax) > 0) break;
      half.pop();
    }
    half.push(p);
  }
  return half;
}

/** The corners of the smallest convex polygon around the points. */
export function convexHull(points: readonly Point[]): Point[] {
  const ordered = [...points]
    .sort((a, b) => a[0] - b[0] || a[1] - b[1])
    .filter((p, i, all) => i === 0 || !isSame(p, all[i - 1]));
  if (ordered.length < 3) return ordered;
  const there = halfHull(ordered);
  const back = halfHull([...ordered].reverse());
  return [...there.slice(0, -1), ...back.slice(0, -1)];
}

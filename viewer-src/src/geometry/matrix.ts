/** 4x4 matrices as rows, and vectors of three numbers. As in `core/keypoints.py`. */

export type Vec3 = readonly [number, number, number];
export type Clip = readonly [number, number, number, number];
export type Matrix = readonly (readonly number[])[];
export type Point = readonly [number, number];

export function multiply(a: Matrix, b: Matrix): Matrix {
  return a.map((row) => [0, 1, 2, 3].map((j) => row.reduce((sum, v, k) => sum + v * b[k][j], 0)));
}

export function transform(m: Matrix, p: readonly number[]): Clip {
  return m.map((row) => row[0] * p[0] + row[1] * p[1] + row[2] * p[2] + row[3]) as unknown as Clip;
}

export function invert(m: Matrix): Matrix {
  const a = m.map((row, i) => [...row, ...[0, 1, 2, 3].map((j) => (i === j ? 1 : 0))]);
  for (let col = 0; col < 4; col++) {
    let pivot = col;
    for (let r = col + 1; r < 4; r++) if (Math.abs(a[r][col]) > Math.abs(a[pivot][col])) pivot = r;
    if (Math.abs(a[pivot][col]) < 1e-12) throw new Error("the camera matrix cannot be inverted");
    [a[col], a[pivot]] = [a[pivot], a[col]];
    const scale = a[col][col];
    a[col] = a[col].map((v) => v / scale);
    for (let r = 0; r < 4; r++) {
      const factor = a[r][col];
      if (r !== col && factor !== 0) a[r] = a[r].map((v, k) => v - factor * a[col][k]);
    }
  }
  return a.map((row) => row.slice(4));
}

export const add = (a: Vec3, b: Vec3): Vec3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
export const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
export const scaled = (a: Vec3, s: number): Vec3 => [a[0] * s, a[1] * s, a[2] * s];
export const dot = (a: Vec3, b: Vec3): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const length = (a: Vec3): number => Math.sqrt(dot(a, a));
export const cross = (a: Vec3, b: Vec3): Vec3 => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];

/** The first three of the four numbers `transform` gives. */
export const place = (p: readonly number[]): Vec3 => [p[0], p[1], p[2]];

export function uniformScale(m: Matrix): number {
  return [0, 1, 2].reduce((sum, c) => sum + length([m[0][c], m[1][c], m[2][c]]), 0) / 3;
}

/** Halves go to the even number, as Python rounds. */
export function roundEven(value: number): number {
  const floor = Math.floor(value);
  const rest = value - floor;
  if (rest !== 0.5) return Math.round(value);
  return floor % 2 === 0 ? floor : floor + 1;
}

/** Two directions across `normal` and each other, of length 1. */
export function across(normal: Vec3): [Vec3, Vec3] {
  const one = cross(normal, Math.abs(normal[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0]);
  const u = scaled(one, 1 / length(one));
  return [u, cross(normal, u)];
}

/** Points of the circle where the lines from `eye` touch a sphere; `null` with the eye in it. */
export function silhouette(eye: Vec3, centre: Vec3, radius: number, count: number): Vec3[] | null {
  const toEye = sub(eye, centre);
  const distance = length(toEye);
  if (distance <= radius) return null;
  const normal = scaled(toEye, 1 / distance);
  const offset = (radius * radius) / distance;
  const ring = Math.sqrt(radius * radius - offset * offset);
  const [u, v] = across(normal);
  const base = add(centre, scaled(normal, offset));
  return Array.from({ length: count }, (_, i) => {
    const angle = (i * 2 * Math.PI) / count;
    return add(base, add(scaled(u, ring * Math.cos(angle)), scaled(v, ring * Math.sin(angle))));
  });
}

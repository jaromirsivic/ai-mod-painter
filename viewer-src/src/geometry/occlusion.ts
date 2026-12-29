/** Does a surface hide a point from the camera? See `core/occlusion.py`. */

import type { Vec3 } from "./matrix";

const LEAF_SIZE = 8;

type Triangles = readonly (readonly [number, number, number])[];

interface Node {
  /** The smallest x, y, z and the largest ones. */
  box: number[];
  triangles?: number[];
  halves?: [Node, Node];
}

export class Occluder {
  private readonly root: Node | null;

  constructor(
    private readonly vertices: readonly Vec3[],
    private readonly triangles: Triangles,
  ) {
    const boxes = triangles.map((corners) => {
      const places = corners.map((i) => vertices[i]);
      return [
        ...[0, 1, 2].map((k) => Math.min(places[0][k], places[1][k], places[2][k])),
        ...[0, 1, 2].map((k) => Math.max(places[0][k], places[1][k], places[2][k])),
      ];
    });
    this.root = triangles.length ? makeNode(triangles.map((_, i) => i), boxes) : null;
  }

  /** Is there a surface between `eye` and `point`, more than `tolerance` before the point? */
  hides(eye: Vec3, point: Vec3, tolerance: number): boolean {
    const step = [point[0] - eye[0], point[1] - eye[1], point[2] - eye[2]];
    const [dx, dy, dz] = step;
    const distance = Math.sqrt(dx * dx + dy * dy + dz * dz);
    if (this.root === null || distance <= tolerance) return false;
    const end = 1 - tolerance / distance; // 0 is the eye and 1 the point
    const stack = [this.root];
    while (stack.length) {
      const node = stack.pop()!;
      if (!crosses(node.box, eye, step, end)) continue;
      if (node.halves) stack.push(...node.halves);
      else if (node.triangles!.some((i) => this.hits(i, eye, step, end))) return true;
    }
    return false;
  }

  /** Moeller-Trumbore: where the line crosses the plane of a triangle, and is that inside it? */
  private hits(triangle: number, eye: Vec3, [dx, dy, dz]: number[], end: number): boolean {
    const [a, b, c] = this.triangles[triangle].map((i) => this.vertices[i]);
    const [ux, uy, uz] = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    const [vx, vy, vz] = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
    const [hx, hy, hz] = [dy * vz - dz * vy, dz * vx - dx * vz, dx * vy - dy * vx];
    const volume = ux * hx + uy * hy + uz * hz;
    if (Math.abs(volume) < 1e-12) return false; // parallel to the line, or without an area
    const [sx, sy, sz] = [eye[0] - a[0], eye[1] - a[1], eye[2] - a[2]];
    const u = (sx * hx + sy * hy + sz * hz) / volume;
    if (u < 0 || u > 1) return false;
    const [qx, qy, qz] = [sy * uz - sz * uy, sz * ux - sx * uz, sx * uy - sy * ux];
    const v = (dx * qx + dy * qy + dz * qz) / volume;
    if (v < 0 || u + v > 1) return false;
    const t = (vx * qx + vy * qy + vz * qz) / volume;
    return t > 0 && t < end;
  }
}

function makeNode(numbers: number[], boxes: readonly number[][]): Node {
  const box = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
  for (const i of numbers) {
    for (let k = 0; k < 3; k++) {
      box[k] = Math.min(box[k], boxes[i][k]);
      box[k + 3] = Math.max(box[k + 3], boxes[i][k + 3]);
    }
  }
  if (numbers.length <= LEAF_SIZE) return { box, triangles: numbers };
  const sizes = [0, 1, 2].map((k) => box[k + 3] - box[k]);
  const axis = sizes.indexOf(Math.max(...sizes));
  const middle = (i: number) => boxes[i][axis] + boxes[i][axis + 3];
  const sorted = [...numbers].sort((a, b) => middle(a) - middle(b));
  const half = sorted.length >> 1;
  return {
    box,
    halves: [makeNode(sorted.slice(0, half), boxes), makeNode(sorted.slice(half), boxes)],
  };
}

function crosses(box: number[], eye: Vec3, step: number[], end: number): boolean {
  let [near, far] = [0, end];
  for (let k = 0; k < 3; k++) {
    if (step[k] === 0) {
      if (eye[k] < box[k] || eye[k] > box[k + 3]) return false;
      continue;
    }
    const a = (box[k] - eye[k]) / step[k];
    const b = (box[k + 3] - eye[k]) / step[k];
    near = Math.max(near, Math.min(a, b));
    far = Math.min(far, Math.max(a, b));
  }
  return near <= far;
}

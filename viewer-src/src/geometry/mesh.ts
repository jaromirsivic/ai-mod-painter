/**
 * The simplified surface of an aircraft, at any bend of its wings or tilt of its rotor.
 *
 * See `Mesh` in `core/keypoints.py` and `core/surface.py`. The places of the triangles, in metres
 * in the coordinates of the aircraft, change with the bend; their order does not.
 */

import { add, cross, dot, length, roundEven, scaled, sub, type Vec3 } from "./matrix";
import { Occluder } from "./occlusion";

export const BEND_STEP = 0.25;

/** `mesh-simple.json`. */
export interface MeshData {
  triangles: [number, number, number][];
  vertices: Vec3[];
  /** `Rotor_tilt_deg` when the bend is the tilt of a helicopter's main rotor. */
  bend_control?: string;
  /** The vertices that move when the wings bend or the rotor tilts. */
  moving: number[];
  samples: { bend_deg: number; vertices: Vec3[] }[];
  /** The triangles of spinning blades: drawn, but they hide nothing. */
  see_through?: number[];
}

/** A place on the surface: a triangle, and how much of each of its corners. */
export interface Anchor {
  triangle: number;
  weights: Vec3;
}

const between = (a: Vec3, b: Vec3, t: number): Vec3 => add(a, scaled(sub(b, a), t));

export const roundBend = (bend: number) => roundEven(bend / BEND_STEP) * BEND_STEP;

export class Mesh {
  readonly triangles: MeshData["triangles"];
  readonly tiltsRotor: boolean;
  private readonly hiding: MeshData["triangles"];
  private readonly samples: MeshData["samples"];
  private readonly places: Map<number, number>;
  private occluders = new Map<number, Occluder>();
  private flat: Surface | null = null;

  constructor(private readonly data: MeshData) {
    this.triangles = data.triangles;
    this.tiltsRotor = data.bend_control === "Rotor_tilt_deg";
    const seeThrough = new Set(data.see_through);
    this.hiding = data.triangles.filter((_, i) => !seeThrough.has(i));
    this.samples = [...data.samples].sort((a, b) => a.bend_deg - b.bend_deg);
    this.places = new Map(data.moving.map((vertex, i) => [vertex, i]));
  }

  /** The least and the greatest bend; both 0 for a surface that does not bend. */
  bends(): [number, number] {
    const { samples } = this;
    if (!this.places.size || !samples.length) return [0, 0];
    return [samples[0].bend_deg, samples[samples.length - 1].bend_deg];
  }

  surface(bend = 0): Surface {
    if (bend !== 0) return new Surface(this.verticesAt(bend), this.triangles);
    return (this.flat ??= new Surface(this.data.vertices, this.triangles));
  }

  /** What hides the points at a bend, rounded as their places are. */
  occluder(bend: number): Occluder {
    const rounded = this.samples.length ? roundBend(bend) : 0;
    let occluder = this.occluders.get(rounded);
    if (!occluder) {
      if (this.occluders.size >= 8) this.occluders.clear();
      occluder = new Occluder(this.verticesAt(rounded), this.hiding);
      this.occluders.set(rounded, occluder);
    }
    return occluder;
  }

  /** How far a bend moves a place on the surface from where it is at bend 0. */
  shiftAt(anchor: Anchor, bend: number): Vec3 {
    let shift: Vec3 = [0, 0, 0];
    if (!this.samples.length) return shift;
    const [start, end, t] = this.around(bend);
    this.triangles[anchor.triangle].forEach((vertex, corner) => {
      const i = this.places.get(vertex);
      if (i === undefined) return;
      const moved = sub(between(start[i], end[i], t), this.data.vertices[vertex]);
      shift = add(shift, scaled(moved, anchor.weights[corner]));
    });
    return shift;
  }

  private verticesAt(bend: number): Vec3[] {
    if (!this.samples.length) return this.data.vertices;
    const [start, end, t] = this.around(bend);
    const vertices = [...this.data.vertices];
    this.data.moving.forEach((vertex, i) => (vertices[vertex] = between(start[i], end[i], t)));
    return vertices;
  }

  /** The samples around a bend and how far it is from the first one to the second. */
  private around(bend: number): [Vec3[], Vec3[], number] {
    const { samples } = this;
    const after = samples.findIndex((sample) => sample.bend_deg >= bend);
    if (after <= 0) {
      const closest = samples[after < 0 ? samples.length - 1 : 0].vertices;
      return [closest, closest, 0];
    }
    const [low, high] = [samples[after - 1], samples[after]];
    const t = (bend - low.bend_deg) / (high.bend_deg - low.bend_deg);
    return [low.vertices, high.vertices, t];
  }
}

export class Surface {
  /** The corners of the box around it. */
  readonly low: Vec3;
  readonly high: Vec3;

  constructor(
    private readonly vertices: readonly Vec3[],
    private readonly triangles: MeshData["triangles"],
  ) {
    const low = [Infinity, Infinity, Infinity];
    const high = [-Infinity, -Infinity, -Infinity];
    for (const triangle of triangles) {
      for (const vertex of triangle) {
        for (let k = 0; k < 3; k++) {
          low[k] = Math.min(low[k], vertices[vertex][k]);
          high[k] = Math.max(high[k], vertices[vertex][k]);
        }
      }
    }
    this.low = low as unknown as Vec3;
    this.high = high as unknown as Vec3;
  }

  corners(triangle: number): [Vec3, Vec3, Vec3] {
    const [a, b, c] = this.triangles[triangle];
    return [this.vertices[a], this.vertices[b], this.vertices[c]];
  }

  /** For every corner of every triangle its place and the normal of the triangle, for WebGL. */
  buffer(): Float32Array {
    const buffer = new Float32Array(this.triangles.length * 18);
    this.triangles.forEach((_, i) => {
      const [a, b, c] = this.corners(i);
      const normal = cross(sub(b, a), sub(c, a));
      const size = length(normal);
      const unit = size > 0 ? scaled(normal, 1 / size) : normal;
      [a, b, c].forEach((corner, k) => buffer.set([...corner, ...unit], i * 18 + k * 6));
    });
    return buffer;
  }

  at({ triangle, weights }: Anchor): Vec3 {
    const [a, b, c] = this.corners(triangle);
    return add(add(scaled(a, weights[0]), scaled(b, weights[1])), scaled(c, weights[2]));
  }

  /** The first place of the surface on a half-line, or `null` beside it. */
  hit(origin: Vec3, direction: Vec3): Anchor | null {
    let nearest = Infinity;
    let anchor: Anchor | null = null;
    for (let i = 0; i < this.triangles.length; i++) {
      const [a, b, c] = this.corners(i);
      const [one, two] = [sub(b, a), sub(c, a)];
      const h = cross(direction, two);
      const volume = dot(one, h);
      if (Math.abs(volume) <= 1e-12) continue; // parallel to the line, or without an area
      const away = sub(origin, a);
      const u = dot(away, h) / volume;
      if (u < 0 || u > 1) continue;
      const q = cross(away, one);
      const v = dot(direction, q) / volume;
      if (v < 0 || u + v > 1) continue;
      const far = dot(two, q) / volume;
      if (far > 0 && far < nearest) {
        nearest = far;
        anchor = { triangle: i, weights: [1 - u - v, u, v] };
      }
    }
    return anchor;
  }

  /** The place on the surface nearest to a point. */
  closest(point: Vec3): Anchor {
    let best = Infinity;
    let anchor: Anchor = { triangle: 0, weights: [1, 0, 0] };
    const offer = (distance: number, triangle: number, weights: Vec3) => {
      if (distance < best) {
        best = distance;
        anchor = { triangle, weights };
      }
    };
    for (let i = 0; i < this.triangles.length; i++) {
      const corners = this.corners(i);
      for (let k = 0; k < 3; k++) {
        const [start, end] = [corners[k], corners[(k + 1) % 3]];
        const along = sub(end, start);
        const size = dot(along, along);
        const t = size > 0 ? Math.min(Math.max(dot(sub(point, start), along) / size, 0), 1) : 0;
        const away = sub(add(start, scaled(along, t)), point);
        const weights = [0, 0, 0];
        weights[k] = 1 - t;
        weights[(k + 1) % 3] = t;
        offer(dot(away, away), i, weights as unknown as Vec3);
      }
      const [a, b, c] = corners;
      const normal = cross(sub(b, a), sub(c, a));
      const area = dot(normal, normal);
      if (area <= 1e-18) continue;
      const u = dot(cross(sub(c, b), sub(point, b)), normal) / area;
      const v = dot(cross(sub(a, c), sub(point, c)), normal) / area;
      const w = 1 - u - v;
      if (u >= 0 && v >= 0 && w >= 0) offer(dot(sub(point, a), normal) ** 2 / area, i, [u, v, w]);
    }
    return anchor;
  }
}

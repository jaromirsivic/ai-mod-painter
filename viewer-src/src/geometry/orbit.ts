/** The camera that circles a 3D model. See `core/orbit.py`. */

import { add, cross, dot, length, type Matrix, multiply, scaled, silhouette, sub } from "./matrix";
import type { Point, Vec3 } from "./matrix";

const FIELD_OF_VIEW = (35 * Math.PI) / 180;
const DEGREES_PER_PIXEL = 0.4;
const MAX_PITCH = 90;
/** What one step of the wheel leaves of the distance. */
const ZOOM_STEP = 0.85;
/** The distances allowed, in radii of the model. */
const [CLOSEST, FARTHEST] = [0.05, 8];
const OUTLINE_POINTS = 64;
const TAN = Math.tan(FIELD_OF_VIEW / 2);

/** The yaw and the pitch, in degrees. */
export type View = readonly [yaw: number, pitch: number];

const whole = (degrees: number) => ((degrees % 360) + 360) % 360;
const radians = (degrees: number) => (degrees * Math.PI) / 180;
const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high);

export class Orbit {
  target: Vec3;
  readonly radius: number;
  distance: number;
  yaw = 215;
  pitch = 20;

  /** Looks at the box between two corners, from the front, the left and a little above. */
  constructor(low: Vec3, high: Vec3) {
    this.target = scaled(add(low, high), 0.5);
    this.radius = Math.max(length(sub(high, low)) / 2, 1e-3);
    this.distance = (0.8 * this.radius) / Math.sin(FIELD_OF_VIEW / 2);
  }

  /** To the right, up and forward as seen on screen. */
  axes(): [Vec3, Vec3, Vec3] {
    const [yaw, pitch] = [radians(this.yaw), radians(this.pitch)];
    const flat = Math.cos(pitch);
    const forward: Vec3 = [-flat * Math.cos(yaw), -flat * Math.sin(yaw), -Math.sin(pitch)];
    const right: Vec3 = [-Math.sin(yaw), Math.cos(yaw), 0];
    return [right, cross(right, forward), forward];
  }

  get forward(): Vec3 {
    return this.axes()[2];
  }

  get eye(): Vec3 {
    return sub(this.target, scaled(this.forward, this.distance));
  }

  turn(dx: number, dy: number): void {
    this.yaw = whole(this.yaw - dx * DEGREES_PER_PIXEL);
    this.pitch = clamp(this.pitch + dy * DEGREES_PER_PIXEL, -MAX_PITCH, MAX_PITCH);
  }

  /** Looks from so far on the shorter way from one view to another; 1 is the end of it. */
  look(start: View, end: View, share: number): void {
    const around = whole(end[0] - start[0] + 180) - 180;
    this.yaw = whole(start[0] + around * share);
    this.pitch = start[1] + (end[1] - start[1]) * share;
  }

  zoom(steps: number): void {
    const distance = this.distance * ZOOM_STEP ** steps;
    this.distance = clamp(distance, CLOSEST * this.radius, FARTHEST * this.radius);
  }

  move(dx: number, dy: number, [, height]: Point): void {
    const [right, up] = this.axes();
    const metres = (2 * this.distance * TAN) / height;
    this.target = add(this.target, scaled(sub(scaled(up, dy), scaled(right, dx)), metres));
  }

  /** From the model to the -1..1 cube of WebGL, as rows. */
  matrix([width, height]: Point): Matrix {
    const [right, up, forward] = this.axes();
    const back = scaled(forward, -1);
    const { eye } = this;
    const view = [
      [...right, -dot(right, eye)],
      [...up, -dot(up, eye)],
      [...back, -dot(back, eye)],
      [0, 0, 0, 1],
    ];
    const [near, far] = [this.distance * 0.02, this.distance + 4 * this.radius];
    const projection = [
      [height / width / TAN, 0, 0, 0],
      [0, 1 / TAN, 0, 0],
      [0, 0, (far + near) / (near - far), (2 * far * near) / (near - far)],
      [0, 0, -1, 0],
    ];
    return multiply(projection, view);
  }

  /** The eye, and the direction from it through a pixel. */
  ray([x, y]: Point, [width, height]: Point): [Vec3, Vec3] {
    const [right, up, forward] = this.axes();
    const half = height / 2;
    const [aside, above] = [((x - width / 2) / half) * TAN, ((half - y) / half) * TAN];
    return [this.eye, add(forward, add(scaled(right, aside), scaled(up, above)))];
  }

  /** The pixel of a place, `null` when it is not before the camera. */
  onScreen(place: Vec3, [width, height]: Point): Point | null {
    const [right, up, forward] = this.axes();
    const away = sub(place, this.eye);
    const depth = dot(away, forward);
    if (depth <= this.distance * 1e-3) return null;
    const half = height / 2;
    return [
      width / 2 + (dot(away, right) / depth / TAN) * half,
      half - (dot(away, up) / depth / TAN) * half,
    ];
  }

  /** The silhouette of a sphere in pixels; `null` when it reaches behind the camera. */
  outline(centre: Vec3, radius: number, size: Point): Point[] | null {
    const points = silhouette(this.eye, centre, radius, OUTLINE_POINTS);
    const pixels = (points ?? []).map((point) => this.onScreen(point, size));
    return pixels.length && !pixels.includes(null) ? (pixels as Point[]) : null;
  }
}

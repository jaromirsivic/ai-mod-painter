/** From places in the world to pixels of the image. See `_Camera` in `core/keypoints.py`. */

import {
  type Clip,
  invert,
  length,
  type Matrix,
  multiply,
  place,
  type Point,
  scaled,
  silhouette,
  sub,
  transform,
  type Vec3,
} from "./matrix";

/** Of the outline of a sphere. */
const SPHERE_SEGMENTS = 96;

export class Camera {
  readonly eye: Vec3;
  private readonly viewProjection: Matrix;
  private readonly sx: number;
  private readonly sy: number;

  constructor(camera: Matrix, projection: Matrix, imageSize: Point) {
    this.viewProjection = multiply(projection, invert(camera));
    this.eye = [camera[0][3], camera[1][3], camera[2][3]];
    this.sx = imageSize[0] / 2;
    this.sy = imageSize[1] / 2;
  }

  /** Homogeneous coordinates; the negative of the last one is the distance before the camera. */
  clip(world: readonly number[]): Clip {
    return transform(this.viewProjection, world);
  }

  imagePoint([x, y, , w]: Clip): Point {
    return [(x / -w + 1) * this.sx, (1 - y / -w) * this.sy];
  }

  /** `null` for a place on the plane of the camera or behind it. */
  project(world: readonly number[]): Point | null {
    const clip = this.clip(world);
    return clip[3] > -1e-9 ? null : this.imagePoint(clip);
  }

  /** The same distance before the camera, but at another point of the image. */
  moved([, , z, w]: Clip, [x, y]: Point): Clip {
    return [(x / this.sx - 1) * -w, (1 - y / this.sy) * -w, z, w];
  }

  /** Metres to the mean of places in the coordinates of `matrix`, rounded to find equal ones. */
  distance(matrix: Matrix, places: readonly Vec3[]): number {
    const sum = places.reduce<Vec3>((a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]], [0, 0, 0]);
    const middle = scaled(sum, 1 / places.length);
    const away = length(sub(place(transform(matrix, middle)), this.eye));
    return Math.round(away * 1e6) / 1e6;
  }

  /** The silhouette of a sphere, moved by `shift`; `null` when some of it is behind the camera. */
  sphere(centre: Vec3, radius: number, shift: Point = [0, 0]): Point[] | null {
    const outline: Point[] = [];
    for (const world of silhouette(this.eye, centre, radius, SPHERE_SEGMENTS) ?? []) {
      const point = this.project(world);
      if (point === null) return null;
      outline.push([point[0] + shift[0], point[1] + shift[1]]);
    }
    return outline.length ? outline : null;
  }
}

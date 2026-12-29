/**
 * What is drawn over the image: dots, spheres, polygons and tic tacs, and the names of the points.
 *
 * It gives the same as `project`, `project_polygons` and `project_tic_tacs` in `core/keypoints.py`
 * and `_update_keypoints` in `ui/main_window.py`, with one difference: where a point of the
 * dataset lies in the image, and whether it is visible, comes from the export. Only the points
 * added in the viewer are projected here. The outlines come from the places of the points in the
 * aircraft and follow a point that was moved by hand before the export.
 */

import type { FolderData } from "../data/dataset";
import { isTicTac, type Shape } from "../state/shapes";
import type { CustomKeypoint } from "../state/custom";
import { Camera } from "./camera";
import { clipLine, clipPolygon, convexHull } from "./clipping";
import { add, type Clip, invert, place, type Point, transform, uniformScale } from "./matrix";
import type { Vec3 } from "./matrix";
import { type Mesh, roundBend } from "./mesh";

/** Points sit on the surface or a little under it, in metres. */
export const HIDDEN_TOLERANCE = 0.3;
/** The least distance before the camera that is drawn, in metres. */
const NEAR = 0.1;

export interface Dot {
  x: number;
  y: number;
  /** By its own aircraft; `null` when that is not known. */
  hidden: boolean | null;
  /** It lies beside the image. */
  outside: boolean;
  custom: boolean;
}

export interface Label {
  x: number;
  y: number;
  name: string;
  aircraft: string;
  /** By its own aircraft (of a sphere: its centre); `null` when that is not known. */
  hidden: boolean | null;
  /** It lies beside the image. */
  outside: boolean;
}

export interface SphereOutline {
  kind: "sphere";
  outline: Point[];
  distance: number;
  custom: boolean;
}

export interface Area {
  kind: "area";
  /** The corners to fill, empty when only a line is left. */
  corners: Point[];
  /** One that ends where it starts is closed. */
  lines: Point[][];
  distance: number;
  line: string;
  fill: string;
}

export interface Overlay {
  dots: Dot[];
  labels: Label[];
  /** From the farthest to the nearest. */
  shapes: (SphereOutline | Area)[];
}

/** A keypoint of one aircraft, from the dataset or added in the viewer. */
interface Keypoint {
  name: string;
  place: Vec3;
  r: number;
  custom: boolean;
  world: Vec3;
  /** Where it is in the image, `null` behind the camera. */
  at: Point | null;
  hidden: boolean | null;
}

/** A custom keypoint where it is at a bend; without a surface it stays where it is. */
export function bentPlace(point: CustomKeypoint, mesh: Mesh | undefined, bend: number): Vec3 {
  const at: Vec3 = [point.x, point.y, point.z];
  if (!point.onPlane || !mesh) return at;
  return add(at, mesh.shiftAt(mesh.surface().closest(at), roundBend(bend)));
}

export function makeOverlay(
  folder: FolderData,
  custom: (model: string) => readonly CustomKeypoint[],
  meshes: ReadonlyMap<string, Mesh>,
  unticked: ReadonlySet<string>,
  shapes: readonly Shape[],
): Overlay {
  const [width, height] = folder.image_size;
  const camera = new Camera(folder.camera, folder.projection, folder.image_size);
  const pinned = new Set(shapes.flatMap((shape) => (isTicTac(shape) ? [] : shape.points)));
  const dots: Dot[] = [];
  const labels: { number: number; label: Label }[] = [];
  const areas: Area[][] = shapes.map(() => []);
  const spheres: SphereOutline[] = [];

  for (const aircraft of folder.aircraft) {
    const { matrix, bend } = aircraft;
    const scale = uniformScale(matrix);
    const mesh = meshes.get(aircraft.model_id);
    const toWorld = (p: Vec3) => place(transform(matrix, p));
    const points: Keypoint[] = aircraft.keypoints.map((point) => ({
      name: point.name,
      place: point.place,
      r: point.r ?? 0,
      custom: point.custom ?? false,
      world: toWorld(point.place),
      at: point.x === undefined || point.y === undefined ? null : [point.x, point.y],
      hidden: point.visible === undefined ? null : !point.visible,
    }));
    const added = custom(aircraft.model_id);
    if (added.length) {
      const eye = place(transform(invert(matrix), camera.eye));
      for (const point of added) {
        const here = bentPlace(point, mesh, bend);
        const world = toWorld(here);
        const hidden = mesh?.occluder(bend).hides(eye, here, HIDDEN_TOLERANCE / scale) ?? null;
        points.push({
          name: point.name,
          place: here,
          r: point.r,
          custom: true,
          world,
          at: camera.project(world),
          hidden,
        });
      }
    }
    const byName = new Map(points.map((point) => [point.name, point]));

    /** How far a point was moved in the image by hand. */
    const shiftOf = ({ at, world }: Keypoint): Point => {
      const own = camera.project(world);
      return at && own ? [at[0] - own[0], at[1] - own[1]] : [0, 0];
    };
    const outlineOf = (sphere: Keypoint) =>
      camera.sphere(sphere.world, sphere.r * scale, shiftOf(sphere));

    const joined = new Set<string>();
    shapes.forEach((shape, i) => {
      const colors = { kind: "area", line: shape.line, fill: shape.fill } as const;
      if (isTicTac(shape)) {
        const pair = shape.spheres.flatMap((name) => byName.get(name) ?? []).filter((s) => s.r > 0);
        const outlines = pair.map(outlineOf);
        if (pair.length !== 2 || outlines.includes(null)) return;
        const corners = convexHull((outlines as Point[][]).flat());
        const distance = camera.distance(matrix, pair.map((s) => s.place));
        areas[i].push({ ...colors, corners, lines: [[...corners, corners[0]]], distance });
        pair.forEach((sphere) => joined.add(placeKey(sphere, shiftOf(sphere))));
        return;
      }
      const own = shape.points.flatMap((name) => byName.get(name) ?? []);
      const corners = own.map((point): Clip => {
        const clip = camera.clip(point.world);
        return clip[3] < 0 && point.at ? camera.moved(clip, point.at) : clip;
      });
      const before = (clip: Clip) => -clip[3] - NEAR;
      const outline = corners.length > 2 ? [...corners, corners[0]] : corners;
      const lines = clipLine(outline, before);
      if (!lines.length) return;
      const fill = corners.length > 2 ? clipPolygon(corners, before) : [];
      areas[i].push({
        ...colors,
        corners: fill.map((clip) => camera.imagePoint(clip)),
        lines: lines.map((line) => line.map((clip) => camera.imagePoint(clip))),
        distance: camera.distance(matrix, own.map((point) => point.place)),
      });
    });

    const drawn = new Set(joined);
    points.forEach((point, number) => {
      const isSphere = point.r > 0;
      const ticked = !unticked.has(point.name);
      const hasDot = pinned.has(point.name) || (ticked && !isSphere);
      if (point.at) {
        const [x, y] = point.at;
        const outside = !(x >= 0 && x <= width && y >= 0 && y <= height);
        const { name, hidden } = point;
        if (hasDot) dots.push({ x, y, hidden, outside, custom: point.custom });
        if (hasDot || ticked) {
          labels.push({ number, label: { x, y, name, aircraft: aircraft.type, hidden, outside } });
        }
      }
      // Several names may stand for one sphere.
      const key = placeKey(point, shiftOf(point));
      if (!isSphere || !ticked || drawn.has(key)) return;
      drawn.add(key);
      const outline = outlineOf(point);
      const distance = camera.distance(matrix, [point.place]);
      if (outline) spheres.push({ kind: "sphere", outline, distance, custom: point.custom });
    });
  }
  labels.sort((a, b) => a.number - b.number);
  return {
    dots,
    labels: labels.map(({ label }) => label),
    // At the same distance they keep this order.
    shapes: [...areas.flat(), ...spheres].sort((a, b) => b.distance - a.distance),
  };
}

/** The same for the names of one physical sphere; an added one is a sphere of its own. */
function placeKey({ custom, place: p, r }: Keypoint, shift: Point): string {
  // The export rounds to thousandths of a pixel, so a shift smaller than that is none.
  const moved = shift.map((v) => Math.round(v * 100));
  return [custom, ...p.map((v) => Math.round(v * 1e6)), r, ...moved].join();
}

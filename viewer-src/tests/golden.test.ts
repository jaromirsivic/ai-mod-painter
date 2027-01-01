/** The same results as the application; `tests/viewer_golden.py` in the repository makes them. */

import { describe, expect, it } from "vitest";
import type { AnimationFrame, FolderData } from "../src/data/dataset";
import { between, enlarged, rgbaOf, samplesOf } from "../src/data/depth";
import {
  type Box,
  distanceCm,
  formatBoxes,
  formatFov,
  formatPixel,
  formatPixelDistance,
  formatZoom,
  type Rgba,
} from "../src/data/status";
import type { Matrix, Point, Vec3 } from "../src/geometry/matrix";
import { add } from "../src/geometry/matrix";
import { Mesh, type MeshData } from "../src/geometry/mesh";
import { Orbit, type View } from "../src/geometry/orbit";
import { makeOverlay, type Overlay } from "../src/geometry/overlay";
import { eased, seenSides, type Side, viewFrom } from "../src/geometry/viewCube";
import { atFrame } from "../src/state/animation";
import type { CustomKeypoint } from "../src/state/custom";
import { readShapes } from "../src/state/shapes";
import json from "./golden.json";

interface Golden {
  mesh: MeshData;
  custom: CustomKeypoint[];
  unticked: string[];
  shapes: unknown[];
  overlays: { name: string; folder: FolderData; overlay: Overlay }[];
  /** Of the second of the folders in `overlays`; its first frame is the photo. */
  animation: { frames: AnimationFrame[]; overlays: Overlay[] };
  surface: {
    bends: Point;
    box: [Vec3, Vec3];
    lines: { origin: Vec3; direction: Vec3; bend: number; hit: Vec3 | null }[];
    places: { place: Vec3; bend: number; closest: Vec3; shift: Vec3 }[];
  };
  orbit: {
    action: "turn" | "zoom" | "move";
    values: number[];
    matrix: Matrix;
    eye: Vec3;
    direction: Vec3;
    pixel: Point | null;
    outline: Point[] | null;
  }[];
  cube: {
    seen: { view: View; sides: Side[] }[];
    views: [Vec3, View][];
    ways: [start: View, end: View, share: number, view: View][];
  };
  /** Centimetres row after row, -1 for infinity. */
  depth: { samples: number[][]; size: Point; whole: number[][] }[];
  status: {
    zoom: [number, string][];
    pixel: [number, number, Rgba, string][];
    distance: [number | null, string][];
    fov: [Point, string][];
    boxes: [Box[], string][];
  };
}
const golden = json as unknown as Golden;
const mesh = new Mesh(golden.mesh);

/** Numbers may differ by `tolerance`, everything else is the same. */
function expectClose(found: unknown, wanted: unknown, tolerance: number, where = "") {
  if (typeof wanted === "number") {
    expect(typeof found, where).toBe("number");
    expect(Math.abs((found as number) - wanted), where).toBeLessThanOrEqual(tolerance);
  } else if (typeof wanted === "object" && wanted !== null) {
    expect(Object.keys(found as object).sort(), where).toEqual(Object.keys(wanted).sort());
    for (const [key, value] of Object.entries(wanted)) {
      const inside = (found as Record<string, unknown>)[key];
      expectClose(inside, value, tolerance, `${where}.${key}`);
    }
  } else {
    expect(found, where).toBe(wanted);
  }
}

const overlayOf = (folder: FolderData) =>
  makeOverlay(
    folder,
    () => golden.custom,
    new Map([["plane", mesh]]),
    new Set(golden.unticked),
    readShapes(golden.shapes),
  );

describe("what is drawn over the image", () => {
  it.each(golden.overlays)("$name", ({ folder, overlay }) => {
    expectClose(overlayOf(folder), overlay, 0.01);
  });

  it("is the same in the other frames", () => {
    const { folder } = golden.overlays[1];
    const { frames, overlays } = golden.animation;
    expect(frames.map(({ time }) => time)).toEqual([0, 0.1, 0.2]);
    expect(atFrame(folder, frames[0])).toEqual(folder);
    frames.forEach((frame, i) => {
      expectClose(overlayOf(atFrame(folder, frame)), overlays[i], 0.01, `frame ${i}`);
    });
    // The wing of one bends, and the other is missing at the end.
    expect(frames[1].aircraft.map((one) => !!one?.places)).toEqual([true, false]);
    expect(frames[2].aircraft[1]).toBeNull();
    expect(atFrame(folder, frames[2]).aircraft).toHaveLength(1);
  });

  it("covers what it should", () => {
    const all = golden.overlays.map(({ overlay }) => overlay);
    const dots = all.flatMap((overlay) => overlay.dots);
    expect(new Set(dots.map((dot) => dot.hidden))).toEqual(new Set([true, false]));
    expect(dots.some((dot) => dot.outside)).toBe(true);
    expect(dots.some((dot) => dot.custom && dot.hidden)).toBe(true);
    const shapes = all.flatMap((overlay) => overlay.shapes);
    expect(shapes.some((shape) => shape.kind === "sphere" && shape.custom)).toBe(true);
    expect(shapes.some((shape) => shape.kind === "sphere" && !shape.custom)).toBe(true);
    expect(all.at(-1)).toEqual({ dots: [], labels: [], shapes: [] });
  });
});

describe("the surface of a model", () => {
  it("knows its bends and its box", () => {
    expect(mesh.bends()).toEqual(golden.surface.bends);
    const { low, high } = mesh.surface(1.6);
    expectClose([low, high], golden.surface.box, 1e-9);
  });

  it("is hit by lines at the same places", () => {
    const { lines } = golden.surface;
    expect(lines.filter((line) => line.hit).length).toBeGreaterThan(10);
    expect(lines.filter((line) => !line.hit).length).toBeGreaterThan(10);
    for (const { origin, direction, bend, hit } of lines) {
      const surface = mesh.surface(bend);
      const anchor = surface.hit(origin, direction);
      expectClose(anchor && surface.at(anchor), hit, 1e-6);
    }
  });

  it("has the same nearest places, which bend the same", () => {
    for (const { place, bend, closest, shift } of golden.surface.places) {
      const anchor = mesh.surface().closest(place);
      expectClose(mesh.surface().at(anchor), closest, 1e-6);
      expectClose(add(mesh.shiftAt(anchor, bend), [0, 0, 0]), shift, 1e-6);
    }
  });
});

it("the status bar says the same", () => {
  const { zoom, pixel, distance, fov, boxes } = golden.status;
  for (const [value, text] of zoom) expect(formatZoom(value)).toBe(text);
  for (const [x, y, rgba, text] of pixel) expect(formatPixel(x, y, rgba)).toBe(text);
  for (const [cm, text] of distance) expect(formatPixelDistance(cm)).toBe(text);
  for (const [value, text] of fov) expect(formatFov(value)).toBe(text);
  for (const [value, text] of boxes) expect(formatBoxes(value, [400, 200])).toBe(text);
  // As in tests/test_main_window.py of the application.
  expect(distanceCm([0x03, 0x52, 0x81, 0xff])).toBe(217729);
  expect(distanceCm([0xff, 0xff, 0xff, 0x00])).toBeNull();
});

it("a reduced depth image has the same distances between its samples", () => {
  for (const { samples, size, whole } of golden.depth) {
    const [width, height] = [samples[0].length, samples.length];
    const pixels = samples.flat().flatMap((cm) => rgbaOf(cm < 0 ? Infinity : cm));
    const image = samplesOf({ width, height, data: pixels } as unknown as ImageData);
    const drawn = enlarged(image, size);
    const again = samplesOf({ width: size[0], height: size[1], data: drawn } as ImageData);
    expect(Array.from(again.cm, (cm) => (cm === Infinity ? -1 : cm))).toEqual(whole.flat());
    for (const [x, y] of [[0, 0], [5, 7], [size[0] - 1, size[1] - 1]]) {
      expect(between(image, [x], [y], size)[0]).toBe(again.cm[y * size[0] + x]);
    }
  }
});

it("the camera around a model moves the same", () => {
  const size: Point = [640, 480];
  const orbit = new Orbit([0, -7, -1.5], [12, 7, 1.5]);
  for (const { action, values, ...wanted } of golden.orbit) {
    if (action === "turn") orbit.turn(values[0], values[1]);
    else if (action === "zoom") orbit.zoom(values[0]);
    else orbit.move(values[0], values[1], size);
    const [eye, direction] = orbit.ray([200, 77], size);
    const found = {
      matrix: orbit.matrix(size),
      eye,
      direction,
      pixel: orbit.onScreen([1, 2, 3], size),
      outline: orbit.outline([5, 1, 0.5], 1.25, size),
    };
    expectClose(found, wanted, 1e-6, action);
  }
});

it("the cube beside a model is the same", () => {
  const orbit = new Orbit([0, -7, -1.5], [12, 7, 1.5]);
  for (const { view, sides } of golden.cube.seen) {
    orbit.look(view, view, 1);
    expectClose(seenSides(orbit), sides, 1e-6, view.join());
  }
  expect(golden.cube.views).toHaveLength(26);
  for (const [cell, view] of golden.cube.views) expectClose(viewFrom(cell), view, 1e-9);
  for (const [start, end, share, view] of golden.cube.ways) {
    orbit.look(start, end, eased(share));
    expectClose([orbit.yaw, orbit.pitch], view, 1e-9);
  }
});

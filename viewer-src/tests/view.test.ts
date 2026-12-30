import { expect, it } from "vitest";
import { namesNear } from "../src/components/ImageView";
import type { Point } from "../src/geometry/matrix";
import {
  fit,
  fitRect,
  MAX_ZOOM,
  MIN_ZOOM,
  panned,
  pixelAt,
  toScreen,
  zoomed,
} from "../src/geometry/view";
import { formatTime } from "../src/state/animation";

it("tells the time from the photo", () => {
  const times = [-2, -0.1, 0, 1.9, 0.04, 0.30000000000000004];
  expect(times.map(formatTime)).toEqual([
    "−2.0 s",
    "−0.1 s",
    "0.0 s",
    "+1.9 s",
    "+0.04 s",
    "+0.3 s",
  ]);
});

const IMAGE: Point = [1672, 941];
const SIZE: Point = [1000, 600];

it("fits the whole image", () => {
  const view = fit(IMAGE, SIZE);
  expect(view.zoom).toBeCloseTo(996 / 1672);
  expect(view.centre).toEqual([836, 470.5]);
});

// The same numbers are in tests/test_viewer_golden.py of the application.
it.each([
  [[499, 525, 1249, 941], 800 / 750, [874, 733]],
  [[-9000, 100, 900, 300], 800 / 4244, [-1222, 200]],
] as const)("zooms to a rectangle like F6", (rectangle, zoom, centre) => {
  const view = fitRect(rectangle, IMAGE, SIZE);
  expect(view.zoom).toBeCloseTo(zoom, 6);
  expect(view.centre).toEqual(centre);
});

it("keeps what is under the mouse when it zooms", () => {
  const view = fit(IMAGE, SIZE);
  const at: Point = [123, 456];
  const position: Point = [
    view.centre[0] + (at[0] - 500) / view.zoom,
    view.centre[1] + (at[1] - 300) / view.zoom,
  ];
  const closer = zoomed(view, 4, at, SIZE);
  expect(closer.zoom).toBeCloseTo(2 * view.zoom);
  const now = toScreen(closer, position, SIZE);
  expect(now[0]).toBeCloseTo(at[0]);
  expect(now[1]).toBeCloseTo(at[1]);
});

it("knows the pixel under the mouse", () => {
  const view = { zoom: 4, centre: [10, 5] as Point };
  expect(pixelAt(view, [500, 300], IMAGE, SIZE)).toEqual([10, 5]);
  expect(pixelAt(view, [503.9, 296], IMAGE, SIZE)).toEqual([10, 4]);
  expect(pixelAt(view, [460, 280], IMAGE, SIZE)).toEqual([0, 0]);
  expect(pixelAt(view, [459, 300], IMAGE, SIZE)).toBeNull();
  expect(pixelAt({ zoom: 1, centre: IMAGE }, [500, 299], IMAGE, SIZE)).toBeNull();
});

it("has limits", () => {
  const view = fit(IMAGE, SIZE);
  expect(zoomed(view, 1000, [0, 0], SIZE).zoom).toBe(MAX_ZOOM);
  expect(zoomed(view, -1000, [0, 0], SIZE).zoom).toBe(MIN_ZOOM);
  const far = panned({ zoom: 1, centre: [0, 0] }, [1e9, -1e9], IMAGE, SIZE);
  expect(far.centre).toEqual([-(2 * 1672 + 500), 941 * 3 + 300]);
});

// The same names are in tests/test_image_view.py of the application.
it("names the points near the mouse with their state", () => {
  const label = { x: 800, y: 400, aircraft: "A380", hidden: false, outside: false };
  const labels = [
    { ...label, name: "P0" },
    { ...label, name: "P1", hidden: true },
    { ...label, name: "P2", hidden: null },
    { ...label, name: "P3", outside: true },
    { ...label, name: "P4", hidden: true, outside: true },
    { ...label, name: "P0" },
    { ...label, name: "P5", aircraft: "" },
    { ...label, name: "BESIDE", x: 900 },
  ];
  const view = { zoom: 1, centre: [800, 400] as Point };
  expect(namesNear(labels, view, [500, 300], SIZE)).toEqual([
    "P0 (A380) [visible]",
    "P1 (A380) [occluded]",
    "P2 (A380)",
    "P3 (A380) [off-screen]",
    "P4 (A380) [off-screen]",
    "P5 [visible]",
  ]);
});

it("moves the image with the mouse", () => {
  expect(panned({ zoom: 2, centre: [100, 100] }, [10, -20], IMAGE, SIZE).centre).toEqual([95, 110]);
});

import { beforeEach, describe, expect, it } from "vitest";
import {
  addCustom,
  changeCustom,
  type CustomKeypoints,
  customOf,
  MAX_CUSTOM,
  numbersIn,
  readCustom,
  removeCustom,
} from "../src/state/custom";
import { keepLook, readLook } from "../src/state/look";
import { draggedWidth } from "../src/state/panels";
import {
  cssColor,
  describe as describeShape,
  EMPTY_SET,
  fromCssColor,
  isFull,
  namesOf,
  newShape,
  readSets,
  readShapes,
  sameSet,
  type Shape,
  withNames,
} from "../src/state/shapes";
import { reachable } from "../src/state/windows";

const POINT = { x: 1, y: 2, z: 3, r: 0, onPlane: true };

describe("custom keypoints", () => {
  it("are numbered after those of the dataset", () => {
    const taken = numbersIn(["NOSE", "Custom 01", "Custom 07"]);
    const [one, first] = addCustom({}, "jet", POINT, taken);
    const [two, second] = addCustom(one, "jet", { ...POINT, r: 1 }, taken);
    expect([first, second]).toEqual(["Custom 08", "Custom 09"]);
    expect(customOf(two, "jet").points.map((p) => p.r)).toEqual([0, 1]);
    expect(customOf(two, "other").points).toEqual([]);
  });

  it("do not get the number of a removed one before the last", () => {
    let all: CustomKeypoints = {};
    for (let i = 0; i < 3; i++) [all] = addCustom(all, "jet", POINT);
    all = removeCustom(all, "jet", "Custom 03");
    let name = "";
    [all, name] = addCustom(all, "jet", POINT);
    expect(name).toBe("Custom 04");
    all = { jet: { ...all.jet, last: MAX_CUSTOM } };
    [all, name] = addCustom(all, "jet", POINT, [3]);
    expect(name).toBe("Custom 05");
  });

  it("are at most 99", () => {
    let all: CustomKeypoints = {};
    for (let i = 0; i < MAX_CUSTOM; i++) [all] = addCustom(all, "jet", POINT);
    expect(() => addCustom(all, "jet", POINT)).toThrow("99");
  });

  it("change, and survive being saved", () => {
    let [all] = addCustom({}, "jet", POINT);
    all = changeCustom(all, "jet", "Custom 01", { x: 9, r: 2 });
    expect(all.jet.points[0]).toEqual({ ...POINT, name: "Custom 01", x: 9, r: 2 });
    expect(readCustom(JSON.parse(JSON.stringify(all)))).toEqual(all);
  });

  it.each([null, 5, [], { jet: null }, { jet: { points: 1 } }, { jet: { points: [null] } }])(
    "broken: %j",
    (value) => {
      expect(Object.values(readCustom(value)).flatMap((model) => model.points)).toEqual([]);
    },
  );
});

describe("shapes", () => {
  it("get a color that is free", () => {
    const one = newShape("polygon", []);
    const two = newShape("tictac", [one]);
    expect(one).toEqual({ points: [], line: "#FFFF3B30", fill: "#4DFF3B30", title: "" });
    expect(two).toEqual({ spheres: [], line: "#FF00B7FF", fill: "#4D00B7FF", title: "" });
  });

  it("are described with their number", () => {
    const shapes: Shape[] = [newShape("polygon", []), newShape("tictac", [])];
    shapes.push(withNames(newShape("polygon", shapes), ["A"]));
    expect([0, 1, 2].map((row) => describeShape(shapes, row))).toEqual([
      "Polygon 1  (0 points)",
      "TicTac 1  (0 spheres)",
      "Polygon 2  (1 point)",
    ]);
  });

  it("a TicTac has two spheres", () => {
    expect(isFull(withNames(newShape("tictac", []), ["A", "B"]))).toBe(true);
    expect(isFull(withNames(newShape("polygon", []), ["A", "B"]))).toBe(false);
    const colors = { line: "#FFFF3B30", fill: "#4DFF3B30" };
    const read = readShapes([
      { spheres: ["A", "B", "C"], ...colors },
      { points: ["A", "B", "A"], ...colors },
      { points: ["A"], line: "red", fill: "#4DFF3B30" },
      7,
    ]);
    expect(read.map(namesOf)).toEqual([["A", "B"]]);
  });

  it("have colors as CSS wants them", () => {
    expect(cssColor("#4DFF3B30")).toBe("#FF3B304D");
    expect(fromCssColor("#ff3b304d")).toBe("#4DFF3B30");
    expect(fromCssColor("#ff3b30")).toBe("#FFFF3B30");
  });

  it("sets: broken ones are left out, the order of the unticked means nothing", () => {
    const shape = newShape("polygon", []);
    const good = { unticked: ["A", "B"], polygons: [shape] };
    const saved = { good, bad: { unticked: [], polygons: [1] }, worse: 1 };
    const sets = readSets(JSON.parse(JSON.stringify(saved)));
    expect(sets).toEqual({ good });
    expect(sameSet(sets.good, { ...good, unticked: ["B", "A"] })).toBe(true);
    expect(sameSet(sets.good, EMPTY_SET)).toBe(false);
  });
});

describe("the look of the page", () => {
  const items = new Map<string, string>();
  const storage = {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => items.set(key, value),
  } as unknown as Storage;
  const FIRST = { scheme: "dark", widths: { left: 390, right: 290 } };
  beforeEach(() => items.clear());

  it("keeps one thing and leaves the others", () => {
    expect(readLook(storage)).toEqual(FIRST);
    keepLook(storage, { widths: { left: 500, right: 250 } });
    keepLook(storage, { scheme: "light" });
    expect(readLook(storage)).toEqual({ scheme: "light", widths: { left: 500, right: 250 } });
  });

  it.each(["{", "7", '{"scheme":"red","widths":{"left":5,"right":"x"}}'])("broken: %s", (text) => {
    keepLook(storage, {});
    items.set([...items.keys()][0], text);
    expect(readLook(storage)).toEqual(FIRST);
  });

  it("may not be kept", () => {
    expect(readLook(null)).toEqual(FIRST);
    expect(() => keepLook(null, { scheme: "light" })).not.toThrow();
  });
});

it.each([
  ["left", 390, 1210, 390],
  ["left", 220, 1210, 220],
  ["left", 219, 1210, null],
  ["left", 900, 1210, 700],
  ["left", 900, 600, 400], // the image keeps its place
  ["left", 300, 300, 220],
  ["right", 239, 1100, null],
  ["right", 600.4, 1100, 520],
] as const)("the %s panel dragged to %i of %i px is %j wide", (side, wanted, room, width) =>
  expect(draggedWidth(side, wanted, room)).toBe(width),
);

it("the title of a dragged window stays in the page", () => {
  // 400 x 300 in the middle of 1000 x 800, moved by 50 px to the right.
  const box = { left: 350, right: 750, top: 250, bottom: 550 };
  const title = { left: 350, right: 750, top: 250, bottom: 300 };
  const drag = (x: number, y: number) => reachable([x, y], [50, 0], box, title, [1000, 800]);
  expect(drag(-120, 33)).toEqual([-120, 33]);
  expect(drag(-9999, -9999)).toEqual([-620, -250]);
  expect(drag(9999, 9999)).toEqual([620, 500]);
});

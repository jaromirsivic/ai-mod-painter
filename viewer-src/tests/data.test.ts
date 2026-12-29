import { beforeEach, describe, expect, it } from "vitest";
import type { FolderEntry } from "../src/data/dataset";
import { aircraftFacts, sceneFacts } from "../src/data/facts";
import { pageTotal, stepFrom, typedPage } from "../src/state/pages";
import { NOTHING, readSaved, type Saved, writeSaved } from "../src/state/saved";

const ENTRY: FolderEntry = {
  path: "./data/a",
  original_folder_name: "a",
  tags: [1],
  output_size_px: [1672, 941],
  airport: "EGLL",
  weather: { visibility_km: 72.666, sampled_local_time: "2020-11-25T09:41+00:00" },
  controls: {
    Sun_azimuth_deg: 149.55,
    Sun_elevation_deg: 12.412,
    Cloud_type: 3,
    Cloud_coverage_pct: 83.107,
    Cloud_base_m: 491,
  },
  aircraft: [],
};

describe("the card Info", () => {
  it("says what the scene states", () => {
    expect(sceneFacts(ENTRY)).toEqual([
      ["Airport", "EGLL"],
      ["Local time", "2020-11-25 09:41 (UTC+00:00)"],
      ["Visibility", "72.7 km"],
      ["Sun", "12.4° above the horizon, azimuth 149.6°"],
      ["Clouds", "83 %, type 3, base 491 m"],
    ]);
  });

  it("leaves out what is missing", () => {
    expect(sceneFacts({ ...ENTRY, airport: null, weather: null, controls: null })).toEqual([]);
    const some = { ...ENTRY, airport: null, weather: {}, controls: { Cloud_type: 0 } };
    expect(sceneFacts(some)).toEqual([["Clouds", "type 0"]]);
  });

  it("says what is known of an aircraft", () => {
    const aircraft = {
      id: "aircraft-1",
      model_id: "jet",
      type: "Jet",
      operation: "approach",
      livery: { id: "latam", name: "LATAM Airlines" },
      distance: 59.875,
    };
    expect(aircraftFacts(aircraft)).toEqual([
      ["Livery", "LATAM Airlines"],
      ["Operation", "approach"],
      ["Distance", "59.9 m"],
    ]);
    const less = { ...aircraft, operation: null, livery: null };
    expect(aircraftFacts(less)).toEqual([["Distance", "59.9 m"]]);
  });
});

describe("pages", () => {
  it("are of a hundred, and there is always one", () => {
    expect([0, 1, 100, 101, 8800].map(pageTotal)).toEqual([1, 1, 1, 2, 88]);
  });

  it.each([
    ["3", 2],
    [" 88 ", 87],
    ["89", null],
    ["0", null],
    ["-1", null],
    ["1.5", null],
    ["", null],
    ["x", null],
  ])("typed %j", (text, page) => expect(typedPage(text, 88)).toBe(page));

  it.each([
    [null, 0, 1, 0],
    [null, 1, -1, 199],
    [null, 2, -1, 249], // the last page is not full
    [5, 0, 1, 6],
    [99, 0, 1, 100],
    [100, 1, -1, 99],
    [0, 0, -1, null],
    [249, 2, 1, null],
    [5, 1, 1, 100], // another page is shown
  ] as const)("from %j on page %i by %i", (selected, page, by, next) =>
    expect(stepFrom(selected, page, by, 250)).toBe(next),
  );

  it("nothing to step to in an empty dataset", () => expect(stepFrom(null, 0, 1, 0)).toBe(null));
});

describe("what the browser keeps", () => {
  const items = new Map<string, string>();
  const storage = {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => void items.set(key, value),
    removeItem: (key: string) => void items.delete(key),
  } as Storage;
  const shape = { points: ["A", "B"], line: "#FFFF3B30", fill: "#4DFF3B30", title: "wing" };
  const SAVED: Saved = {
    custom: {
      jet: {
        points: [{ name: "Custom 01", x: 1, y: 2, z: 3, r: 0.5, onPlane: false }],
        last: 4,
      },
    },
    unticked: ["C"],
    polygons: [shape],
    sets: { Wings: { unticked: [], polygons: [shape] } },
  };
  beforeEach(() => items.clear());

  it("comes back", () => {
    expect(writeSaved(storage, SAVED)).toBe(true);
    expect(items.size).toBe(1);
    expect(readSaved(storage)).toEqual(SAVED);
  });

  it("is gone when it is forgotten", () => {
    writeSaved(storage, SAVED);
    writeSaved(storage, NOTHING);
    expect(items.size).toBe(0);
    expect(readSaved(storage)).toBe(NOTHING);
  });

  it.each(["", "{", "null", "7", '{"version":2,"unticked":["A"]}'])("broken: %j", (text) => {
    writeSaved(storage, SAVED);
    items.set([...items.keys()][0], text);
    expect(readSaved(storage)).toBe(NOTHING);
  });

  it("may not be allowed", () => {
    expect(readSaved(null)).toBe(NOTHING);
    expect(writeSaved(null, SAVED)).toBe(false);
    const full = {
      setItem: () => {
        throw new Error("full");
      },
    } as unknown as Storage;
    expect(writeSaved(full, SAVED)).toBe(false);
  });
});

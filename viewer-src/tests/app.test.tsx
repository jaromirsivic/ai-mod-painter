// @vitest-environment jsdom
/** The page as a whole, without images: they need a real browser. */

import { MantineProvider } from "@mantine/core";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../src/components/App";
import { AskProvider } from "../src/components/ask";
import { schemeManager } from "../src/state/look";
import * as dataset from "../src/data/dataset";
import type { FolderData, FolderDetails } from "../src/data/dataset";
import type { Matrix } from "../src/geometry/matrix";

vi.mock("../src/data/dataset", async (original) => ({
  ...(await original<typeof dataset>()),
  loadManifest: vi.fn(),
  loadIndex: vi.fn(),
  loadDetails: vi.fn(),
  loadModels: vi.fn(),
  loadMesh: vi.fn(),
  loadSets: vi.fn(),
  loadFolder: vi.fn(),
  loadAnimation: vi.fn(),
  loadImage: vi.fn(),
  loadPixels: vi.fn(),
  knowsJxl: vi.fn(),
}));
const mocked = vi.mocked(dataset);

const entry = (i: number) => ({ name: `f${i}`, path: `./data/f${i}` });
const detailsOf = (i: number): FolderDetails => ({
  original_folder_name: `f${i}`,
  tags: i === 0 ? [2, 5] : [],
  airport: `AP${i}`,
  camera: { fov_deg: [70 + 10 * i, 40.5] },
  weather: null,
  controls: null,
  aircraft: [],
});

const MATRIX = [0, 1, 2, 3].map((row) =>
  [0, 1, 2, 3].map((column) => Number(row === column)),
) as unknown as Matrix;
const DATA: FolderData = {
  image_size: [100, 50],
  camera: MATRIX,
  projection: MATRIX,
  focus: null,
  boxes: [],
  aircraft: [],
};
/** Forty frames like those of the renders; the photo is the 21st. */
const frames = Array.from({ length: 40 }, (_, i) => ({
  time: (i - 20) / 10,
  camera: MATRIX,
  projection: MATRIX,
  aircraft: [],
}));

let root: Root;
const all = (selector: string) => [...document.querySelectorAll<HTMLElement>(selector)];
const rows = () => all("[aria-label=Folders] [role=option]");
const chosen = () => rows().find((row) => row.ariaSelected === "true")?.title;
const button = (name: string) =>
  all("button").find((one) => one.ariaLabel === name || one.textContent?.startsWith(name))!;
const isOn = (name: string) => button(name).getAttribute("aria-pressed");
const press = (key: string, target: Element = document.body, more = {}) =>
  act(async () => {
    const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...more });
    target.dispatchEvent(event);
  });
const click = (element: Element) => act(async () => (element as HTMLElement).click());

/** The windows that welcome the user are gone, unless they are `welcomed`. */
async function open({ welcomed = false } = {}) {
  root = createRoot(document.body.appendChild(document.createElement("div")));
  await act(async () =>
    root.render(
      <MantineProvider env="test" colorSchemeManager={schemeManager} defaultColorScheme="dark">
        <AskProvider>
          <App />
        </AskProvider>
      </MantineProvider>,
    ),
  );
  while (!welcomed && document.querySelector("[aria-modal=true]")) await click(button("OK"));
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  window.matchMedia = () =>
    ({ matches: false, addEventListener() {}, removeEventListener() {} }) as never;
  Element.prototype.scrollIntoView = () => {};
  HTMLCanvasElement.prototype.getContext = () => null;
  mocked.loadManifest.mockResolvedValue({ projectName: "Jets", license: "Do what\nyou want" });
  mocked.loadIndex.mockResolvedValue(Array.from({ length: 1250 }, (_, i) => entry(i)));
  mocked.loadDetails.mockImplementation(async (part) =>
    Array.from({ length: part ? 250 : 1000 }, (_, i) => detailsOf(part * 1000 + i)),
  );
  mocked.loadModels.mockResolvedValue({ models: { jet: ["A", "B"] }, spheres: ["B"] });
  mocked.loadMesh.mockRejectedValue(new Error("Cannot read it"));
  mocked.loadSets.mockRejectedValue(new Error("Cannot read it"));
  mocked.loadFolder.mockRejectedValue(new Error("Cannot read it"));
  mocked.loadAnimation.mockResolvedValue({ frames });
  mocked.loadImage.mockResolvedValue(document.createElement("img"));
  mocked.loadPixels.mockRejectedValue(new Error("Cannot read it"));
  mocked.knowsJxl.mockResolvedValue(true);
});

afterEach(async () => {
  await act(async () => root.unmount());
  document.body.replaceChildren();
  localStorage.clear();
  vi.clearAllMocks();
});

it("lists a hundred folders with their tags and goes through them", async () => {
  await open();
  expect(rows()).toHaveLength(100);
  expect(rows()[0].textContent).toBe("f025");
  await click(rows()[99]);
  expect(chosen()).toBe("f99");
  await press("ArrowDown");
  expect(chosen()).toBe("f100");
  expect(rows()[0].title).toBe("f100");
  await press("ArrowUp");
  expect(chosen()).toBe("f99");
  await click(button("Next page"));
  expect(chosen()).toBe("f100"); // the first one of the page
  expect(rows()).toHaveLength(100);
});

it("shows the first folder at once", async () => {
  await open();
  expect(chosen()).toBe("f0");
  expect(mocked.loadFolder.mock.calls.map(([{ path }]) => path)).toEqual(["./data/f0"]);
});

it("an empty dataset says so", async () => {
  mocked.loadIndex.mockResolvedValue([]);
  await open();
  expect(mocked.loadDetails).not.toHaveBeenCalled();
  await press("ArrowDown");
  expect(document.querySelector("main")!.textContent).toBe("The dataset has no folders.");
});

it("welcomes with the license and then the keys, and only OK goes on", async () => {
  await open({ welcomed: true });
  const modal = () => document.querySelector("[aria-modal=true]");
  const title = () => modal()!.querySelector("h1")!.textContent;
  expect(title()).toBe("Jets");
  const license = modal()!.querySelector("textarea")!;
  expect([license.value, license.readOnly]).toEqual(["Do what\nyou want", true]);
  expect(chosen()).toBe("f0"); // it is read meanwhile
  await press("ArrowDown");
  await press("k");
  await press("Escape", modal()!);
  expect([title(), chosen(), isOn("Show Keypoints")]).toEqual(["Jets", "f0", "false"]);
  expect(document.activeElement).toBe(button("OK"));
  await click(button("OK"));
  expect(title()).toBe("Tips");
  expect(document.activeElement).toBe(button("OK"));
  const keys = [...modal()!.querySelectorAll("kbd")].map((key) => key.textContent);
  expect(keys).toEqual(["↑", "↓", "←", "→", "F", "K", "R", "M"]);
  await press("ArrowDown");
  await press("Enter", document.body, { repeat: true }); // held since the first window
  expect([title(), chosen()]).toEqual(["Tips", "f0"]);
  await press("Enter"); // also without the focus
  expect(modal()).toBeNull();
  await press("ArrowDown");
  expect(chosen()).toBe("f1");
});

it("without a manifest there are only the tips", async () => {
  mocked.loadManifest.mockRejectedValue(new Error("Cannot read it"));
  await open({ welcomed: true });
  expect(document.querySelector("[aria-modal=true] h1")!.textContent).toBe("Tips");
  await click(button("OK"));
  expect(document.querySelector("[aria-modal=true]")).toBeNull();
});

it("reads the details in parts, only for the pages shown, and works without them", async () => {
  let ready = (_: FolderDetails[]) => {};
  mocked.loadDetails.mockImplementationOnce(() => new Promise((resolve) => (ready = resolve)));
  await open();
  const status = () => document.querySelector("[aria-label=Status]")!.textContent;
  await click(all("[role=tab]")[1]);
  const info = () => all("[role=tabpanel]").at(-1)!.textContent;
  expect([rows()[0].textContent, info()]).toEqual(["f0", ""]);
  expect(status()).not.toContain("FOV");
  await act(async () => ready([detailsOf(0)]));
  expect([rows()[0].textContent, info()]).toEqual(["f025", "AirportAP0"]);
  expect(status()).toContain("FOV 77°");
  await click(button("Next page"));
  expect(mocked.loadDetails.mock.calls).toEqual([[0]]);

  const page = async (number: string) => {
    const field = document.querySelector<HTMLInputElement>("[aria-label=Page]")!;
    const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
    await act(async () => {
      set.call(field, number);
      field.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await press("Enter", field);
  };
  mocked.loadDetails.mockRejectedValueOnce(new Error("Cannot read it"));
  await page("13");
  expect([chosen(), info()]).toEqual(["f1200", "Cannot read what the index says."]);
  await page("1");
  expect([chosen(), info()]).toEqual(["f0", "AirportAP0"]);
  expect(mocked.loadDetails.mock.calls).toEqual([[0], [1]]);
});

it("a panel is dragged wider, narrower and away, and the browser keeps the widths", async () => {
  Element.prototype.setPointerCapture = () => {};
  await open();
  const edge = (side: string) =>
    document.querySelector(`[role=separator][aria-label="Width of the ${side} panel"]`);
  const widths = () => all("aside").map((panel) => panel.style.width);
  const send = (side: string, type: string, clientX: number) =>
    act(async () => {
      const event = new MouseEvent(type, { bubbles: true, cancelable: true, clientX, button: 0 });
      edge(side)!.dispatchEvent(event);
    });
  expect(window.innerWidth).toBe(1024);
  expect(widths()).toEqual(["390px", "290px"]);
  await send("left", "pointermove", 300); // not taken
  expect(widths()).toEqual(["390px", "290px"]);
  // Without a layout the edge is at 0 in jsdom, so the left one is taken there.
  await send("left", "pointerdown", 0);
  await send("left", "pointermove", 300);
  expect(widths()).toEqual(["300px", "290px"]);
  await send("left", "pointermove", 1000); // 200 px stay for the image
  expect(widths()).toEqual(["534px", "290px"]);
  await send("left", "pointermove", 219);
  expect(widths()).toEqual(["290px"]);
  await send("left", "pointermove", 240);
  expect(widths()).toEqual(["240px", "290px"]);
  await send("left", "pointermove", 100);
  await send("left", "pointerup", 100);
  expect([widths(), edge("left")]).toEqual([["290px"], null]);
  await click(button("Show the left panel"));
  expect(widths()).toEqual(["240px", "290px"]);
  await act(async () => root.unmount());
  await open();
  expect(widths()).toEqual(["240px", "290px"]);
});

it("the page is light or dark, and the browser keeps it", async () => {
  await open();
  const scheme = () => document.documentElement.getAttribute("data-mantine-color-scheme");
  const head = document.querySelector("aside")!.firstElementChild!;
  expect(head.textContent).toBe("LightDarkNameTag");
  expect(scheme()).toBe("dark");
  const light = document.querySelector<HTMLInputElement>("input[type=radio][value=light]")!;
  light.focus();
  await click(light);
  expect(scheme()).toBe("light");
  expect(document.activeElement).toBe(document.body);
  await act(async () => root.unmount());
  await open();
  expect(scheme()).toBe("light");
});

it("reads only the layers that are shown", async () => {
  await open();
  const files = () => mocked.loadImage.mock.calls.map(([, file]) => file).sort();
  expect(files()).toEqual(["render-photo.jxl", "render.z.jxl"]);
  await press("m");
  expect(files()).toEqual(["mask.jxl", "render-photo.jxl", "render.z.jxl"]);
  await press("m");
  await press("m");
  expect(files()).toHaveLength(3);
  expect(mocked.loadFolder).toHaveBeenCalledTimes(4); // it failed and is tried again
  expect(document.querySelector("[role=alert]")?.textContent).toBe("Cannot read it");
});

it("the status bar goes with the folder and reads its pixels, the depth also when hidden", async () => {
  await open();
  const status = () => document.querySelector("[aria-label=Status]")!.textContent;
  expect(status()).toContain("FOV 77°");
  await click(button("Hide render.z.jxl"));
  await click(rows()[1]);
  mocked.loadPixels.mockClear();
  expect(status()).toMatch(/^zoom [\d.]+ % \| FOV 85°$/);
  const files = () => mocked.loadPixels.mock.calls.map(([{ path }, file]) => `${path} ${file}`);
  await vi.waitFor(() => expect(files()).toHaveLength(2));
  expect(files()).toEqual(["./data/f1 render-photo.jxl", "./data/f1 render.z.jxl"]);
  await press("ArrowDown");
  expect(status()).toContain("FOV 94°");
});

it("keys switch the buttons, but not while typing or with Ctrl", async () => {
  await open();
  const names = { r: "Show Rectangle", k: "Show Keypoints", f: "Auto Focus" };
  for (const [key, name] of Object.entries(names)) {
    expect(isOn(name)).toBe("false");
    await press(key);
    expect(isOn(name)).toBe("true");
  }
  await press("r", document.querySelector("[aria-label=Page]")!);
  await press("r", document.body, { ctrlKey: true });
  await press("r", document.body, { repeat: true });
  expect(isOn("Show Rectangle")).toBe("true");
  await press("R");
  expect(isOn("Show Rectangle")).toBe("false");
});

it("panels hide, and the chosen card stays", async () => {
  await open();
  await click(rows()[1]);
  await click(all("[role=tab]")[1]);
  expect(document.body.textContent).toContain("AP1");
  await press("ArrowDown");
  expect(document.body.textContent).toContain("AP2");
  await click(button("Hide the left panel"));
  await click(button("Hide the right panel"));
  expect(rows()).toEqual([]);
  expect(all("[role=tab]")).toEqual([]);
  await click(button("Show the left panel"));
  await click(button("Show the right panel"));
  expect(chosen()).toBe("f2");
  expect(document.body.textContent).toContain("AP2");
});

it("the buttons are in two parts and tell their keys", async () => {
  await open();
  const panel = document.querySelector("[role=tabpanel]")!;
  const parts = [...panel.querySelectorAll("[role=separator], button[aria-pressed]")];
  expect(parts.slice(3).map((one) => one.textContent)).toEqual([
    "",
    "Show Rectangle",
    "Auto Focus",
    "",
    "Show Keypoints",
  ]);
  expect(panel.textContent).not.toMatch(/Forget|saved in this browser/);
  for (const [name, key] of [["Show Rectangle", "R"], ["Auto Focus", "F"], ["Show Keypoints", "K"]]) {
    const hover = (type: string) =>
      act(async () => button(name).dispatchEvent(new MouseEvent(type, { bubbles: true })));
    await hover("mouseenter");
    expect(all("[role=tooltip]").map((tip) => tip.textContent)).toEqual([
      `Keyboard shortcut: ${key}`,
    ]);
    await hover("mouseleave");
  }
});

it("the slider moves the keypoints through the frames of a folder", async () => {
  mocked.loadFolder.mockResolvedValue(DATA);
  await open();
  const slider = () => document.querySelector("[role=slider]")!;
  const isOff = () => slider().closest("[data-disabled]") !== null;
  const now = () => slider().getAttribute("aria-valuetext");
  await click(rows()[1]);
  expect(isOff()).toBe(true);
  expect(mocked.loadAnimation).not.toHaveBeenCalled();
  await press("k");
  expect(isOff()).toBe(false);
  expect(now()).toBe("0.0 s");
  await press("ArrowLeft", slider());
  expect(now()).toBe("−0.1 s");
  await press("ArrowUp", slider()); // it belongs to the slider
  await press("End", slider());
  expect([now(), chosen()]).toEqual(["+1.9 s", "f1"]);
  await press("Home", slider());
  expect(now()).toBe("−2.0 s");
  await press("k", slider()); // letters do not
  expect([isOff(), now()]).toEqual([true, "−2.0 s"]);
  await press("k");
  await press("ArrowDown");
  expect([chosen(), isOff(), now()]).toEqual(["f2", false, "0.0 s"]);
  expect(mocked.loadAnimation).toHaveBeenCalledTimes(2);
  expect(document.querySelector("[role=alert]")).toBeNull();
});

it("← and → show the keypoints, move them by a frame and stop at the ends", async () => {
  mocked.loadFolder.mockResolvedValue(DATA);
  await open();
  const now = () => document.querySelector("[role=slider]")!.getAttribute("aria-valuetext");
  expect(isOn("Show Keypoints")).toBe("false");
  await press("ArrowRight");
  expect([isOn("Show Keypoints"), now()]).toEqual(["true", "0.0 s"]);
  await press("ArrowRight");
  expect(now()).toBe("+0.1 s");
  for (let i = 0; i < 25; i++) await press("ArrowRight", document.body, { repeat: true });
  expect(now()).toBe("+1.9 s");
  for (let i = 0; i < 45; i++) await press("ArrowLeft", document.body, { repeat: true });
  expect(now()).toBe("−2.0 s");
  await press("ArrowRight", document.querySelector("[aria-label=Page]")!); // moves the cursor
  expect([now(), chosen()]).toEqual(["−2.0 s", "f0"]);
  await press("k");
  await press("ArrowLeft");
  expect([isOn("Show Keypoints"), now(), chosen()]).toEqual(["true", "0.0 s", "f0"]);
});

it.each([
  ["exported before", () => mocked.loadAnimation.mockRejectedValue(new Error("Cannot read"))],
  ["without times", () => mocked.loadAnimation.mockResolvedValue({ frames: [] })],
])("a folder %s has no animation", async (_, prepare) => {
  mocked.loadFolder.mockResolvedValue(DATA);
  prepare();
  await open();
  await press("k");
  await click(rows()[1]);
  expect(document.querySelector("[role=slider]")!.closest("[data-disabled]")).not.toBeNull();
  expect(document.querySelector("[role=alert]")).toBeNull();
});

it("what is chosen in the window … is kept", async () => {
  await open();
  await click(button("Select keypoints"));
  await click(all("[role=dialog] input[type=checkbox]")[0]);
  await click(button("Add A"));
  await click(button("Add B"));
  const saved = () => JSON.parse(localStorage.getItem("ai-mod-painter-viewer")!);
  expect(saved().chosen.unticked).toEqual(["A"]);
  expect(saved().chosen.polygons[0].points).toEqual(["A", "B"]);
  await click(button("Move the point up"));
  expect(saved().chosen.polygons[0].points).toEqual(["B", "A"]);
  await click(button("Remove"));
  expect(saved().chosen.polygons[0].points).toEqual(["A"]);
});

it("starts with the keypoints default of the dataset until the user changes them", async () => {
  const shape = { points: ["A", "B"], line: "#FFFF3B30", fill: "#4DFF3B30", title: "wing" };
  const sets = { default: { unticked: ["B"], polygons: [shape] }, basic: { unticked: ["A"], polygons: [] } };
  mocked.loadSets.mockResolvedValue(sets);
  const ticks = () => all("[role=dialog] input[type=checkbox]").map((one) => (one as HTMLInputElement).checked);
  const name = () => document.querySelector<HTMLInputElement>("input[aria-label='Saved keypoints']")!.value;
  const isOff = (label: string) => (button(label) as HTMLButtonElement).disabled;
  const saved = () => JSON.parse(localStorage.getItem("ai-mod-painter-viewer") ?? "null");
  /** The button of the window that asks. */
  const answer = (label: string) =>
    click([...document.querySelectorAll("[aria-modal=true] button")].find((b) => b.textContent === label)!);
  // Of the rows with the same words, the one in the window.
  const own = (label: string) => all("[aria-label=Keypoints] button").find((b) => b.textContent === label)!;

  await open();
  await click(button("Select keypoints"));
  expect([name(), ticks(), own("Delete").hasAttribute("disabled")]).toEqual(["default", [true, false], true]);
  expect(document.body.textContent).toContain("wing  (2 points)");
  expect(saved()).toBeNull();

  // Others under the same name, and back to those of the dataset.
  await click(all("[role=dialog] input[type=checkbox]")[1]);
  expect([name(), saved().chosen.unticked]).toEqual(["", []]);
  await click(own("Save as…"));
  const field = document.querySelector<HTMLInputElement>("[aria-modal=true] input")!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(field, "default");
    field.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await answer("Save");
  await answer("Replace");
  expect([name(), Object.keys(saved().sets)]).toEqual(["default", ["default"]]);
  await click(own("Delete"));
  expect(document.querySelector("[aria-modal=true]")!.textContent).toContain("Those of the dataset");
  await answer("Delete");
  expect([name(), ticks()]).toEqual(["default", [true, false]]);
  expect([saved().chosen, saved().sets]).toEqual([null, {}]);
  expect(isOff("Save as…")).toBe(false);

  // Unchanged, they are those of the next export.
  await act(async () => root.unmount());
  mocked.loadSets.mockResolvedValue({ default: sets.basic });
  await open();
  await click(button("Select keypoints"));
  expect([name(), ticks()]).toEqual(["default", [false, true]]);
});

it("a window is dragged by its title and opens in the middle again", async () => {
  Element.prototype.setPointerCapture = () => {};
  await open({ welcomed: true });
  const modal = () => document.querySelector<HTMLElement>("[aria-modal=true]")!;
  const send = (target: Element, type: string, clientX: number, clientY: number) =>
    act(async () => {
      const event = new MouseEvent(type, { bubbles: true, cancelable: true, clientX, clientY });
      target.dispatchEvent(event);
    });
  const drag = async (target: Element) => {
    await send(target, "pointerdown", 10, 10);
    await send(target, "pointermove", 60, 30);
    await send(target, "pointerup", 60, 30);
    await send(target, "pointermove", 200, 200);
  };
  const place = () => modal().style.translate;
  expect(place()).toBe("0px 0px");
  await drag(modal().querySelector("textarea")!);
  expect(place()).toBe("0px 0px");
  // Without a layout every box is at 0 in jsdom, so at least 80 px to the right stay.
  await drag(modal().querySelector("h1")!);
  expect(place()).toBe("80px 20px");
  await click(button("OK"));
  expect(place()).toBe("0px 0px");
  await click(button("OK"));

  await click(button("Custom keypoints"));
  await drag(modal().querySelector("header")!);
  expect(place()).toBe("80px 20px");
  await drag(modal().querySelector("header button")!);
  expect(place()).toBe("80px 20px");
  await click(button("Point to space"));
  const inner = all("[aria-modal=true]")[1];
  await drag(inner.querySelector("header")!);
  expect([inner.style.translate, place()]).toEqual(["80px 20px", "80px 20px"]); // not both twice
});

it("the slider of a helicopter tilts its rotor, that of others bends them", async () => {
  const mesh = {
    triangles: [[0, 1, 2]] as [number, number, number][],
    vertices: [[0, 0, 0], [8, 0, 0], [8, 4, 0]] as [number, number, number][],
    moving: [2],
    samples: [0, 6].map((bend_deg) => ({
      bend_deg,
      vertices: [[8, 4, bend_deg]] as [number, number, number][],
    })),
  };
  mocked.loadModels.mockResolvedValue({ models: { H225: ["A"], jet: ["A"] }, spheres: [] });
  mocked.loadMesh.mockImplementation(async (model) =>
    model === "H225" ? { ...mesh, bend_control: "Rotor_tilt_deg", see_through: [0] } : mesh,
  );
  await open();
  await click(button("Custom keypoints"));
  const slider = () => document.querySelector<HTMLElement>("[aria-modal=true] [role=slider]")!;
  const seen = () => [slider().ariaLabel, slider().ariaValueMin, slider().ariaValueMax];
  expect(seen()).toEqual(["Rotor tilt", "0", "6"]);
  expect(document.querySelector("[title^='Tilts the rotor']")).not.toBeNull();
  await press("ArrowRight", slider());
  expect(slider().ariaValueNow).toBe("0.25");
  expect(document.querySelector("[aria-modal=true]")?.textContent).toContain("Rotor tilt0.25°");

  await click(document.querySelector("[aria-modal=true] input[aria-haspopup=listbox]")!);
  await click(all("[role=option]").find((option) => option.textContent === "jet")!);
  expect([...seen(), slider().ariaValueNow]).toEqual(["Bend", "0", "6", "0"]);
  expect(document.querySelector("[title^='Bends the model']")).not.toBeNull();
});

it("says what is wrong", async () => {
  mocked.knowsJxl.mockResolvedValue(false);
  await open();
  expect(document.querySelector("[role=alert]")?.textContent).toContain("Firefox, Chrome or Brave");
  await act(async () => root.unmount());
  mocked.loadIndex.mockRejectedValue(new Error("Cannot read viewer/data/index.js"));
  await open();
  expect(document.body.textContent).toContain("Cannot read viewer/data/index.js. Export");
});

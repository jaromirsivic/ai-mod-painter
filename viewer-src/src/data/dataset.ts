/**
 * The exported dataset beside the page: the names of its files, what is in them, how to read them.
 *
 * Only this module knows the names. `src/ai_mod_painter/core/export_viewer.py` writes the scripts;
 * the images and the two indexes are described in the README of the repository.
 */

import type { Matrix, Vec3 } from "../geometry/matrix";
import type { MeshData } from "../geometry/mesh";
import type { Rectangle } from "../geometry/view";
import { type KeypointSet, readSets } from "../state/shapes";

export const PHOTO_FILE = "render-photo.jxl";
/**
 * The distance of every n-th pixel from the camera, see `distanceCm` in `status.ts`. Those between
 * them are computed, see `depth.ts`.
 */
export const DEPTH_FILE = "z.jxl";

/** From the top to the bottom. */
export const LAYERS = [
  { id: "mask", file: "mask.jxl", shown: false },
  { id: "photo", file: PHOTO_FILE, shown: true },
  { id: "depth", file: DEPTH_FILE, shown: true },
] as const;

export type LayerId = (typeof LAYERS)[number]["id"];

/** Folders in one part of the extended index, as `export_viewer.py` writes them. */
export const PART_SIZE = 1000;

/** The set of keypoints in use until the user chooses other ones. */
export const FIRST_SET = "default";

/** What the page shows first. */
export interface Manifest {
  projectName: string;
  /** The whole text. */
  license: string;
}

/** An aircraft in `index-extended.json`. */
export interface IndexAircraft {
  id: string;
  model_id: string;
  type: string;
  operation: string | null;
  livery: { id: string; name: string } | null;
  distance: number;
}

/** One of the folders in `index.json`. */
export interface FolderEntry {
  name: string;
  /** From the page. */
  path: string;
}

/** One of the `folders` in `index-extended.json`, with what the viewer uses of it. */
export interface FolderDetails {
  original_folder_name: string;
  tags: number[];
  airport: string | null;
  /** Degrees, horizontal and vertical; not there in the entry of an older export. */
  camera?: { fov_deg?: [number, number] };
  weather: Record<string, unknown> | null;
  controls: Record<string, unknown> | null;
  aircraft: IndexAircraft[];
}

/** The keypoints every model has, and which of the names are spheres. */
export interface ModelNames {
  models: Record<string, string[]>;
  spheres: string[];
}

export interface FolderKeypoint {
  name: string;
  /** Metres in the coordinates of the aircraft. */
  place: Vec3;
  /** Of a sphere. */
  r?: number;
  /** The user of the application added it before the export. */
  custom?: true;
  /** Pixels; not there for a point behind the camera, and neither is `visible`. */
  x?: number;
  y?: number;
  visible?: boolean;
}

export interface FolderAircraft {
  id: string;
  model_id: string;
  type: string;
  matrix: Matrix;
  bend: number;
  keypoints: FolderKeypoint[];
}

export interface FolderData {
  image_size: [number, number];
  camera: Matrix;
  projection: Matrix;
  focus: Rectangle | null;
  /** The nearest aircraft first; `aircraft` is its type. */
  boxes: { rectangle: Rectangle; complete: boolean; aircraft: string }[];
  aircraft: FolderAircraft[];
}

/** An aircraft of `FolderData` in another frame. */
export interface MovedAircraft {
  matrix: Matrix;
  bend: number;
  /** In the order of its `keypoints`; `null` behind the camera. */
  points: ([x: number, y: number, visible: boolean] | null)[];
  /** Of all of them, when the wing is not bent as in the photo. */
  places?: Vec3[];
}

export interface AnimationFrame {
  /** Seconds from the photo. */
  time: number;
  camera: Matrix;
  projection: Matrix;
  /** In the order of `FolderData.aircraft`; `null` for one that is not there. */
  aircraft: (MovedAircraft | null)[];
}

export interface AnimationData {
  /** By their time, the one of the photo too; none when the scenes do not tell the time. */
  frames: AnimationFrame[];
}

declare global {
  interface Window {
    aiModViewer?: Record<string, unknown>;
  }
}

const encoded = (path: string) => path.split("/").map(encodeURIComponent).join("/");

/** Runs one of the scripts and takes what it left; a page opened from a folder may not fetch. */
function load<T>(name: string): Promise<T> {
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    const failed = () => reject(new Error(`Cannot read viewer/data/${name}.js`));
    script.src = `viewer/data/${encoded(name)}.js`;
    script.onload = () => {
      script.remove();
      const data = window.aiModViewer?.[name];
      delete window.aiModViewer?.[name];
      if (data === undefined) failed();
      else resolve(data as T);
    };
    script.onerror = () => {
      script.remove();
      failed();
    };
    document.head.append(script);
  });
}

export const loadManifest = () => load<Manifest>("manifest");

/** All folders, by their names alone: that is quick also with many thousands of them. */
export async function loadIndex(): Promise<FolderEntry[]> {
  const { pathPrefix, folders } = await load<{ pathPrefix: string; folders: string[] }>("index");
  return folders.map((name) => ({ name, path: pathPrefix + name }));
}

/** The details of the folders from `part * PART_SIZE` on. */
export const loadDetails = (part: number) => load<FolderDetails[]>(`index-extended/${part}`);
export const loadModels = () => load<ModelNames>("models");
/** The keypoints saved in the application, by their names; an older export has none. */
export const loadSets = async (): Promise<Record<string, KeypointSet>> =>
  readSets(await load<unknown>("sets"));
export const loadMesh = (model: string) => load<MeshData>(`models/${model}`);
export const loadFolder = (entry: FolderEntry) =>
  load<FolderData>(`folders/${entry.name}`);

export const loadAnimation = (entry: FolderEntry) =>
  load<AnimationData>(`animations/${entry.name}`);

/** The image of a layer, ready to be drawn. */
export async function loadImage(entry: FolderEntry, file: string): Promise<HTMLImageElement> {
  const image = new Image();
  image.src = `${encoded(entry.path)}/${file}`;
  try {
    await image.decode();
  } catch {
    throw new Error(`Cannot show ${entry.path}/${file}`);
  }
  return image;
}

/**
 * An image whose pixels can be read. A page opened from a folder may show the files of `loadImage`,
 * but not read them, so the export puts them into scripts too. Without the color profile of the
 * screen, which Firefox would apply, every value is as it was exported: a distance needs that.
 */
export async function loadPixels(entry: FolderEntry, file: string): Promise<ImageBitmap> {
  const text = atob(await load<string>(`pixels/${entry.name}/${file}`));
  const bytes = Uint8Array.from(text, (char) => char.charCodeAt(0));
  return createImageBitmap(new Blob([bytes], { type: "image/jxl" }), {
    colorSpaceConversion: "none",
    premultiplyAlpha: "none",
  });
}

/** One black pixel. */
const TINY_JXL = "data:image/jxl;base64,/woAEBAJCAABABgASxiLFYIB";

/** Whether this browser shows JPEG XL at all. */
export async function knowsJxl(): Promise<boolean> {
  const image = new Image();
  image.src = TINY_JXL;
  return image.decode().then(
    () => true,
    () => false,
  );
}

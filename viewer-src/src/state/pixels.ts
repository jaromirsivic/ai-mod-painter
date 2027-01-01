/** The values of the pixels of the folder shown, for the status bar and to draw a reduced image. */

import { useEffect, useRef, useState } from "react";
import { DEPTH_FILE, type FolderEntry, loadPixels } from "../data/dataset";
import { between, enlarged, rgbaOf, type Samples, samplesOf } from "../data/depth";
import type { Rgba } from "../data/status";
import type { Point } from "../geometry/matrix";

/** By the names of the files, `null` for one that cannot be read. */
export type Pixels = Readonly<Record<string, ImageBitmap | null>>;

/** Milliseconds to wait before reading: an arrow key held goes through many folders. */
const DELAY_MS = 100;

/** Reads the `files` of one folder after another; those read before stay. */
export function usePixels(entry: FolderEntry, files: readonly string[]): Pixels {
  const [pixels, setPixels] = useState<Pixels>({});
  const next = files.find((file) => !(file in pixels));
  useEffect(() => {
    if (!next) return;
    let isWanted = true;
    const timer = setTimeout(async () => {
      const bitmap = await loadPixels(entry, next).catch(() => null);
      if (isWanted) setPixels((now) => ({ ...now, [next]: bitmap }));
      else bitmap?.close();
    }, DELAY_MS);
    return () => {
      isWanted = false;
      clearTimeout(timer);
    };
  }, [entry, next]);

  const last = useRef(pixels);
  last.current = pixels;
  useEffect(() => () => Object.values(last.current).forEach((bitmap) => bitmap?.close()), []);
  return pixels;
}

let onePixel: CanvasRenderingContext2D | null = null;

/** The pixel of images drawn over each other, the first one at the bottom. A color stands for an
 * image whose pixel is known. */
export function pixelOf(
  images: readonly (ImageBitmap | Rgba | null | undefined)[],
  x: number,
  y: number,
): Rgba | null {
  if (!onePixel) {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    onePixel = canvas.getContext("2d", { willReadFrequently: true });
  }
  if (!onePixel || !images.every((image) => image)) return null;
  onePixel.clearRect(0, 0, 1, 1);
  for (const image of images) {
    if ("close" in image!) {
      onePixel.drawImage(image, x, y, 1, 1, 0, 0, 1, 1);
    } else {
      const [r, g, b, alpha] = image!;
      onePixel.fillStyle = `rgba(${r}, ${g}, ${b}, ${alpha / 255})`;
      onePixel.fillRect(0, 0, 1, 1);
    }
  }
  return [...onePixel.getImageData(0, 0, 1, 1).data];
}

const known = new WeakMap<ImageBitmap, Samples>();

/** The distances in a depth image, read once; `null` when the browser does not tell them. */
function read(bitmap: ImageBitmap): Samples | null {
  const before = known.get(bitmap);
  if (before) return before;
  const canvas = document.createElement("canvas");
  [canvas.width, canvas.height] = [bitmap.width, bitmap.height];
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return null;
  ctx.drawImage(bitmap, 0, 0);
  const samples = samplesOf(ctx.getImageData(0, 0, bitmap.width, bitmap.height));
  known.set(bitmap, samples);
  return samples;
}

/** The pixel a reduced depth image would have in the whole `size`. */
export function depthPixel(bitmap: ImageBitmap, [x, y]: Point, size: Point): Rgba | null {
  const samples = read(bitmap);
  return samples && rgbaOf(between(samples, [x], [y], size)[0]);
}

/**
 * The reduced depth image of a folder in the whole size, when it `isWanted`; `null` until it is
 * ready. The browser would stretch its colors, and a mean of two colors is no distance.
 */
export function useWholeDepth(
  entry: FolderEntry,
  [width, height]: Point,
  isWanted: boolean,
): HTMLCanvasElement | null {
  const [drawn, setDrawn] = useState<{ entry: FolderEntry; canvas: HTMLCanvasElement }>();
  useEffect(() => {
    if (!isWanted) return;
    let isCurrent = true;
    void (async () => {
      const bitmap = await loadPixels(entry, DEPTH_FILE).catch(() => null);
      const samples = isCurrent && bitmap ? read(bitmap) : null;
      bitmap?.close();
      if (!samples) return;
      const canvas = document.createElement("canvas");
      [canvas.width, canvas.height] = [width, height];
      const pixels = new ImageData(enlarged(samples, [width, height]), width, height);
      canvas.getContext("2d")?.putImageData(pixels, 0, 0);
      setDrawn({ entry, canvas });
    })();
    return () => {
      isCurrent = false;
    };
  }, [entry, width, height, isWanted]);
  return isWanted && drawn?.entry === entry ? drawn.canvas : null;
}

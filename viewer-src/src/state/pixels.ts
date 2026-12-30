/** The values of the pixels of the folder shown, for the status bar. */

import { useEffect, useRef, useState } from "react";
import { type FolderEntry, loadPixels } from "../data/dataset";
import type { Rgba } from "../data/status";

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

/** The pixel of images drawn over each other, the first one at the bottom. */
export function pixelOf(
  images: readonly (ImageBitmap | null | undefined)[],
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
  for (const image of images) onePixel.drawImage(image!, x, y, 1, 1, 0, 0, 1, 1);
  return [...onePixel.getImageData(0, 0, 1, 1).data];
}

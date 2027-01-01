/**
 * The distances of a reduced depth image: it has every n-th pixel of every n-th row, from the first
 * one on. The same as `core/depth.py` of the application, which says why it is computed so;
 * `tests/golden.test.ts` compares them.
 */

import type { Point } from "../geometry/matrix";
import type { Rgba } from "./status";

/** The largest distance a depth image holds; it also stands for every larger one. */
export const MAX_CM = 0xffffff;
/** An image this many times smaller than it should be, or more, is a reduced one. */
const REDUCED = 1.5;
/** Where the samples around a pixel differ more than this many times there is an edge. */
const JUMP = 1.25;

/** What a depth image holds, row after row. */
export interface Samples {
  width: number;
  height: number;
  /** Centimetres, `Infinity` for the sky. */
  cm: ArrayLike<number>;
}

export const isReduced = ([width, height]: Point, whole: Point): boolean =>
  whole[0] >= REDUCED * width && whole[1] >= REDUCED * height;

/** The distances in the pixels of an image: red, green, blue and alpha one after another. */
export function samplesOf({ width, height, data }: ImageData): Samples {
  const cm = new Float64Array(width * height);
  for (let i = 0, p = 0; i < cm.length; i++, p += 4) {
    cm[i] = data[p + 3] ? data[p] * 65536 + data[p + 1] * 256 + data[p + 2] : Infinity;
  }
  return { width, height, cm };
}

/** How a depth image holds a distance. */
export const rgbaOf = (cm: number): Rgba =>
  cm === Infinity ? [0, 0, 0, 0] : [cm >> 16, (cm >> 8) & 255, cm & 255, 255];

/** How many pixels one sample is from the next one, however their count was rounded. */
function stepOf(whole: number, count: number): number {
  const up = Math.ceil(whole / count);
  const down = Math.floor(whole / count);
  if (Math.ceil(whole / up) === count) return up;
  return Math.floor(whole / down) === count ? down : whole / count;
}

/** Where pixels are among the samples of a row or a column. */
function placesOf(pixels: ArrayLike<number>, whole: number, count: number) {
  const step = stepOf(whole, count);
  return Array.from(pixels, (pixel) => {
    const at = Math.min(pixel / step, count - 1);
    const before = Math.floor(at);
    const t = at - before;
    return {
      before,
      nearest: Math.floor(at + 0.5),
      /** The four samples around it, those at the border repeated, and their weights. */
      around: [-1, 0, 1, 2].map((i) => Math.min(Math.max(before + i, 0), count - 1)),
      weights: [
        ((-0.5 * t + 1) * t - 0.5) * t,
        (1.5 * t - 2.5) * t * t + 1,
        ((-1.5 * t + 2) * t + 0.5) * t,
        (0.5 * t - 0.5) * t * t,
      ],
    };
  });
}

/**
 * The distances in whole centimetres at the columns `xs` and the rows `ys` of a picture of `size`,
 * row after row: bicubic, but never beyond the four samples around the pixel, and the nearest
 * sample at an edge and beside the sky.
 */
export function between(
  { width, height, cm }: Samples,
  xs: ArrayLike<number>,
  ys: ArrayLike<number>,
  size: Point,
): Float64Array {
  const columns = placesOf(xs, size[0], width);
  const rows = placesOf(ys, size[1], height);
  const result = new Float64Array(columns.length * rows.length);

  // A row of samples at every column: each is needed for several rows of the picture.
  const lines = new Map<number, Float64Array>();
  const lineOf = (row: number) => {
    let line = lines.get(row);
    if (!line) {
      const value = (column: number) => {
        const sample = cm[row * width + column];
        return sample < MAX_CM ? sample : 0;
      };
      line = Float64Array.from(
        columns,
        ({ around: [a, b, c, d], weights }) =>
          value(a) * weights[0] +
          value(b) * weights[1] +
          value(c) * weights[2] +
          value(d) * weights[3],
      );
      lines.set(row, line);
    }
    return line;
  };

  // The nearest and the farthest of the four samples around; `low` is -1 at an edge.
  const low = new Float64Array(columns.length);
  const high = new Float64Array(columns.length);
  let seen = -1;
  const look = ({ before, around }: (typeof rows)[number]) => {
    seen = before;
    columns.forEach((column, x) => {
      if (x && columns[x - 1].before === column.before) {
        low[x] = low[x - 1];
        high[x] = high[x - 1];
        return;
      }
      const at = (row: number, i: number) => cm[around[row] * width + column.around[i]];
      const corners = [at(1, 1), at(1, 2), at(2, 1), at(2, 2)];
      low[x] = Math.min(...corners);
      high[x] = Math.max(...corners);
      const isKnown = around.every((_, row) => column.around.every((_, i) => at(row, i) < MAX_CM));
      if (!isKnown || high[x] > JUMP * low[x]) low[x] = -1;
    });
  };

  rows.forEach((row, y) => {
    if (row.before !== seen) look(row);
    const [a, b, c, d] = row.around.map(lineOf);
    const [wa, wb, wc, wd] = row.weights;
    for (let x = 0, i = y * columns.length; x < columns.length; x++, i++) {
      if (low[x] < 0) {
        result[i] = cm[row.nearest * width + columns[x].nearest];
      } else {
        const value = a[x] * wa + b[x] * wb + c[x] * wc + d[x] * wd;
        result[i] = Math.floor(Math.min(Math.max(value, low[x]), high[x]) + 0.5);
      }
    }
  });
  return result;
}

/** The pixels of the image in the whole `size`, as if it had never been reduced. */
export function enlarged(samples: Samples, [width, height]: Point): Uint8ClampedArray<ArrayBuffer> {
  const all = (count: number) => Array.from({ length: count }, (_, i) => i);
  const pixels = new Uint8ClampedArray(width * height * 4);
  between(samples, all(width), all(height), [width, height]).forEach((cm, i) => {
    if (cm === Infinity) return;
    pixels[4 * i] = cm >> 16;
    pixels[4 * i + 1] = (cm >> 8) & 255;
    pixels[4 * i + 2] = cm & 255;
    pixels[4 * i + 3] = 255;
  });
  return pixels;
}

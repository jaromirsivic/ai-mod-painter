/** The bar under the image. It says the same as the status line of the application. */

import { DEPTH_FILE, type FolderData, type FolderEntry } from "../data/dataset";
import { isReduced } from "../data/depth";
import {
  distanceCm,
  following,
  formatBoxes,
  formatFov,
  formatPixel,
  formatPixelDistance,
  formatZoom,
  LONGEST_PIXEL,
} from "../data/status";
import type { Point } from "../geometry/matrix";
import { depthPixel, pixelOf, usePixels } from "../state/pixels";
import classes from "./viewer.module.css";

interface Props {
  /** Another one needs another `key`. */
  entry: FolderEntry;
  /** The images drawn, from the bottom to the top. */
  files: readonly string[];
  boxes: FolderData["boxes"];
  /** Of the image. */
  size: Point;
  /** Degrees, horizontal and vertical, when they are known. */
  fov: Point | undefined;
  zoom: number;
  /** The pixel of the image under the mouse. */
  at: Point | null;
}

export function StatusBar({ entry, files, boxes, size, fov, zoom, at }: Props) {
  // The distance shows even while the depth is hidden.
  const pixels = usePixels(entry, [...new Set([...files, DEPTH_FILE])]);
  const pixelText = () => {
    if (!at) return "";
    const image = pixels[DEPTH_FILE];
    const isSmall = !!image && isReduced([image.width, image.height], size);
    const atDepth = isSmall ? depthPixel(image, at, size) : image;
    const color = pixelOf(files.map((file) => (file === DEPTH_FILE ? atDepth : pixels[file])), ...at);
    const depth = pixelOf([atDepth], ...at);
    const distance = depth ? formatPixelDistance(distanceCm(depth)) : "";
    return following(formatPixel(...at, color)) + following(distance);
  };
  const sizes = formatBoxes(boxes, size);
  return (
    <footer className={classes.status} aria-label="Status">
      <span>{formatZoom(zoom)}</span>
      {fov && <span>{following(formatFov(fov))}</span>}
      <span className={classes.pixel} data-longest={LONGEST_PIXEL}>
        {pixelText()}
      </span>
      {sizes && (
        <span className={classes.sizes} title={sizes}>
          {following(sizes)}
        </span>
      )}
    </footer>
  );
}

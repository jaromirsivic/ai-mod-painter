/** The bar under the image. It says the same as the status line of the application. */

import { DEPTH_FILE, type FolderData, type FolderEntry } from "../data/dataset";
import {
  distanceCm,
  formatBoxes,
  formatFov,
  formatPixel,
  formatPixelDistance,
  formatZoom,
} from "../data/status";
import type { Point } from "../geometry/matrix";
import { pixelOf, usePixels } from "../state/pixels";
import classes from "./viewer.module.css";

/** The place kept for the pixel, so that what follows stays where it is as the mouse moves. */
const LONGEST_PIXEL = "0000,0000  #DDDDDDDD  distance 00000.00 m from camera";

interface Props {
  /** Another one needs another `key`. */
  entry: FolderEntry;
  /** The images drawn, from the bottom to the top. */
  files: readonly string[];
  boxes: FolderData["boxes"];
  zoom: number;
  /** The pixel of the image under the mouse. */
  at: Point | null;
}

export function StatusBar({ entry, files, boxes, zoom, at }: Props) {
  // The distance shows even while the depth is hidden.
  const pixels = usePixels(entry, [...new Set([...files, DEPTH_FILE])]);
  const pixelText = () => {
    if (!at) return "";
    const color = pixelOf(files.map((file) => pixels[file]), ...at);
    const depth = pixelOf([pixels[DEPTH_FILE]], ...at);
    const texts = [
      color ? formatPixel(...at, color) : at.join(),
      ...(depth ? [formatPixelDistance(distanceCm(depth))] : []),
    ];
    return texts.join("  ");
  };
  const fov = entry.camera?.fov_deg;
  const sizes = formatBoxes(boxes, entry.output_size_px);
  return (
    <footer className={classes.status} aria-label="Status">
      <span>{formatZoom(zoom)}</span>
      <span className={classes.pixel} data-longest={LONGEST_PIXEL}>
        {pixelText()}
      </span>
      {fov && <span>{formatFov(fov)}</span>}
      {sizes && (
        <span className={classes.sizes} title={sizes}>
          {sizes}
        </span>
      )}
    </footer>
  );
}

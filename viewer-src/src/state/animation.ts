/** The frames before and after the photo: where the keypoints are in them. */

import { useEffect, useState } from "react";
import {
  type AnimationFrame,
  type FolderData,
  type FolderEntry,
  loadAnimation,
} from "../data/dataset";

export interface Animation {
  /** None when there is nothing to move through; `problem` says why. */
  frames: AnimationFrame[];
  /** Which of them is the photo. */
  photo: number;
  problem: string;
}

const without = (problem: string): Animation => ({ frames: [], photo: 0, problem });
const NOT_EXPORTED = "This folder has no animation yet, export it again";
const NO_TIMES = "The scenes of this folder do not tell the time";

export async function readAnimation(entry: FolderEntry): Promise<Animation> {
  try {
    const { frames } = await loadAnimation(entry);
    const photo = frames.findIndex(({ time }) => time === 0);
    return photo < 0 ? without(NO_TIMES) : { frames, photo, problem: "" };
  } catch {
    return without(NOT_EXPORTED);
  }
}

/** That of a folder, read when it is `wanted` first; `null` until then. */
export function useAnimation(entry: FolderEntry | null, wanted: boolean): Animation | null {
  const [read, setRead] = useState<{ entry: FolderEntry; animation: Animation } | null>(null);
  const isRead = read !== null && read.entry === entry;
  useEffect(() => {
    if (!entry || !wanted || isRead) return;
    let isLate = false;
    void readAnimation(entry).then((animation) => {
      if (!isLate) setRead({ entry, animation });
    });
    return () => {
      isLate = true;
    };
  }, [entry, wanted, isRead]);
  return isRead ? read.animation : null;
}

/** The folder as it is in another frame. The rectangles and the focus stay those of the photo. */
export function atFrame(folder: FolderData, frame: AnimationFrame): FolderData {
  const aircraft = folder.aircraft.flatMap((still, i) => {
    const moved = frame.aircraft[i];
    if (!moved) return [];
    const keypoints = still.keypoints.map(({ x, y, visible, ...keypoint }, k) => {
      const point = moved.points[k];
      const place = moved.places?.[k] ?? keypoint.place;
      return {
        ...keypoint,
        place,
        ...(point && { x: point[0], y: point[1], visible: point[2] }),
      };
    });
    return [{ ...still, matrix: moved.matrix, bend: moved.bend, keypoints }];
  });
  return { ...folder, camera: frame.camera, projection: frame.projection, aircraft };
}

/** Such as `−2.0 s`, `0.0 s` or `+1.9 s`. */
export function formatTime(seconds: number): string {
  const sign = seconds < 0 ? "−" : seconds > 0 ? "+" : "";
  const size = Math.abs(seconds);
  const isWhole = Math.abs(size * 10 - Math.round(size * 10)) < 1e-6;
  return `${sign}${size.toFixed(isWhole ? 1 : 2)} s`;
}

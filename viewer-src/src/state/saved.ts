/** What the browser keeps for the user. Nothing of it is ever written to the dataset. */

import { useCallback, useEffect, useState } from "react";
import { type CustomKeypoints, readCustom } from "./custom";
import { type KeypointSet, readNames, readSets, readShapes, type Shape } from "./shapes";

const KEY = "ai-mod-painter-viewer";
/** A record of another version is not read. */
const VERSION = 1;

export interface Saved {
  custom: CustomKeypoints;
  unticked: string[];
  polygons: Shape[];
  sets: Record<string, KeypointSet>;
}

export const NOTHING: Saved = { custom: {}, unticked: [], polygons: [], sets: {} };

/** `null` when the browser does not let the page have it. */
export function browserStorage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

/** What was saved; nothing when it cannot be read. */
export function readSaved(storage: Storage | null): Saved {
  try {
    const record = JSON.parse(storage?.getItem(KEY) ?? "null");
    if (record?.version !== VERSION) return NOTHING;
    return {
      custom: readCustom(record.custom),
      unticked: readNames(record.unticked),
      polygons: readShapes(record.polygons),
      sets: readSets(record.sets),
    };
  } catch {
    return NOTHING;
  }
}

/** Whether the browser took it. */
export function writeSaved(storage: Storage | null, saved: Saved): boolean {
  try {
    if (saved === NOTHING) storage!.removeItem(KEY);
    else storage!.setItem(KEY, JSON.stringify({ version: VERSION, ...saved }));
    return true;
  } catch {
    return false;
  }
}

export interface SavedState {
  saved: Saved;
  change: (values: Partial<Saved>) => void;
  forget: () => void;
  /** Changes last only until the page is closed. */
  isLost: boolean;
}

export function useSaved(): SavedState {
  const [saved, setSaved] = useState(() => readSaved(browserStorage()));
  const [isLost, setLost] = useState(() => browserStorage() === null);
  const set = useCallback((next: Saved) => {
    setSaved(next);
    setLost(!writeSaved(browserStorage(), next));
  }, []);
  useEffect(() => {
    // Another tab with the viewer: without this the last one to write would undo the other.
    const onStorage = (event: StorageEvent) => {
      if (event.key === KEY || event.key === null) setSaved(readSaved(browserStorage()));
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);
  return {
    saved,
    change: useCallback((values) => set({ ...saved, ...values }), [saved, set]),
    forget: useCallback(() => set(NOTHING), [set]),
    isLost,
  };
}

/** What the browser keeps for the user. Nothing of it is ever written to the dataset. */

import { useCallback, useEffect, useRef, useState } from "react";
import { type CustomKeypoints, readCustom } from "./custom";
import { type KeypointSet, readSet, readSets } from "./shapes";

const KEY = "ai-mod-painter-viewer";
/** A record of another version is not read. */
const VERSION = 1;

export interface Saved {
  custom: CustomKeypoints;
  /** `null` while the user has not changed what the dataset starts with. */
  chosen: KeypointSet | null;
  /** Those of the dataset are not among them, unless the user saved others under their names. */
  sets: Record<string, KeypointSet>;
}

export const NOTHING: Saved = { custom: {}, chosen: null, sets: {} };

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
      chosen: readSet(record.chosen),
      sets: readSets(record.sets),
    };
  } catch {
    return NOTHING;
  }
}

/** Whether the browser took it. */
export function writeSaved(storage: Storage | null, saved: Saved): boolean {
  try {
    storage!.setItem(KEY, JSON.stringify({ version: VERSION, ...saved }));
    return true;
  } catch {
    return false;
  }
}

export interface SavedState {
  saved: Saved;
  change: (values: Partial<Saved>) => void;
}

export function useSaved(): SavedState {
  const [saved, setSaved] = useState(() => readSaved(browserStorage()));
  /** Two changes may come before the next render. */
  const latest = useRef(saved);
  const keep = useCallback((next: Saved) => {
    latest.current = next;
    setSaved(next);
  }, []);
  useEffect(() => {
    // Another tab with the viewer: without this the last one to write would undo the other.
    const onStorage = (event: StorageEvent) => {
      if (event.key === KEY || event.key === null) keep(readSaved(browserStorage()));
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, [keep]);
  return {
    saved,
    change: useCallback(
      (values) => {
        const next = { ...latest.current, ...values };
        keep(next);
        writeSaved(browserStorage(), next);
      },
      [keep],
    ),
  };
}

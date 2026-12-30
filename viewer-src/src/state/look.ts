/** How the page looks, kept in the browser: light or dark, and the widths of the panels. */

import type { MantineColorSchemeManager } from "@mantine/core";
import { type Side, WIDTHS } from "./panels";
import { browserStorage } from "./saved";

const KEY = "ai-mod-painter-viewer-look";

export interface Look {
  scheme: "light" | "dark";
  widths: Record<Side, number>;
}

/** What was kept; what is missing or cannot be used is as at the first time. */
export function readLook(storage: Storage | null): Look {
  let record: { scheme?: unknown; widths?: Partial<Record<Side, unknown>> } | null = null;
  try {
    record = JSON.parse(storage?.getItem(KEY) ?? "null");
  } catch {
    // As if nothing was kept.
  }
  const width = (side: Side) => {
    const { first, min, max } = WIDTHS[side];
    const kept = record?.widths?.[side];
    return typeof kept === "number" && kept >= min && kept <= max ? kept : first;
  };
  return {
    scheme: record?.scheme === "light" ? "light" : "dark",
    widths: { left: width("left"), right: width("right") },
  };
}

/** Keeps the values and leaves the others. Without a storage they last until the page is closed. */
export function keepLook(storage: Storage | null, values: Partial<Look>): void {
  try {
    storage?.setItem(KEY, JSON.stringify({ ...readLook(storage), ...values }));
  } catch {
    // The storage is full or not allowed.
  }
}

export const schemeManager: MantineColorSchemeManager = {
  get: () => readLook(browserStorage()).scheme,
  set: (scheme) => keepLook(browserStorage(), { scheme: scheme === "light" ? "light" : "dark" }),
  subscribe: () => {},
  unsubscribe: () => {},
  clear: () => {},
};

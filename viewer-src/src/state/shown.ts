/** The folder on screen: its images and data, read one folder after another. */

import { useEffect, useRef, useState } from "react";
import { type FolderData, type FolderEntry, loadFolder, loadImage } from "../data/dataset";

export interface ShownFolder {
  entry: FolderEntry;
  data: FolderData | null;
  /** By the names of the files. */
  images: Record<string, HTMLImageElement>;
  /** What could not be read. */
  problems: string[];
}

interface Wanted {
  entry: FolderEntry;
  files: readonly string[];
}

/** Reads what is wanted and not in `before`, which may be the same folder with other layers. */
async function read({ entry, files }: Wanted, before: ShownFolder | null): Promise<ShownFolder> {
  const same = before?.entry === entry ? before : null;
  const problems: string[] = [];
  const failed = (error: Error) => {
    problems.push(error.message);
    return null;
  };
  const images = { ...same?.images };
  const reading = files
    .filter((file) => !images[file])
    .map(async (file) => {
      const image = await loadImage(entry, file).catch(failed);
      if (image) images[file] = image;
    });
  const data = same?.data ?? loadFolder(entry).catch(failed);
  await Promise.all(reading);
  return { entry, data: await data, images, problems };
}

/**
 * The folder shown stays until the next one is ready. Those asked for meanwhile are skipped but the
 * last, so holding an arrow key goes on as fast as the browser can show them.
 */
export function useShownFolder(
  entry: FolderEntry | null,
  files: readonly string[],
): ShownFolder | null {
  const [shown, setShown] = useState<ShownFolder | null>(null);
  const wanted = useRef<Wanted | null>(null);
  const isReading = useRef(false);
  const last = useRef<ShownFolder | null>(null);
  const key = files.join();
  useEffect(() => {
    if (!entry) return;
    wanted.current = { entry, files: key ? key.split(",") : [] };
    if (isReading.current) return;
    isReading.current = true;
    void (async () => {
      while (wanted.current) {
        const next = wanted.current;
        wanted.current = null;
        last.current = await read(next, last.current);
        setShown(last.current);
      }
      isReading.current = false;
    })();
  }, [entry, key]);
  return shown;
}

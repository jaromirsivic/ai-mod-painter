/** What the extended index says of the folders: read in parts, only those of the pages shown. */

import { useEffect, useState } from "react";
import { type FolderDetails, loadDetails, PART_SIZE } from "../data/dataset";
import { PAGE_SIZE } from "./pages";

export interface Details {
  /** By the names of the folders, of all parts read so far. */
  of: ReadonlyMap<string, FolderDetails>;
  /** Those of the page shown cannot be read. */
  isMissing: boolean;
}

const partOf = (page: number) => Math.floor((page * PAGE_SIZE) / PART_SIZE);

/** `page` is `null` in a dataset without folders. */
export function useDetails(page: number | null): Details {
  const [details, setDetails] = useState<Details["of"]>(new Map());
  /** Whether a part could be read; one being read is not here. */
  const [parts, setParts] = useState<ReadonlyMap<number, boolean>>(new Map());
  const part = page === null ? null : partOf(page);
  const isDone = part === null || parts.has(part);
  useEffect(() => {
    if (part === null || isDone) return;
    let isLate = false;
    loadDetails(part).then(
      (read) => {
        if (isLate) return;
        const added = read.map((one) => [one.original_folder_name, one] as const);
        setDetails((now) => new Map([...now, ...added]));
        setParts((now) => new Map([...now, [part, true]]));
      },
      () => {
        if (!isLate) setParts((now) => new Map([...now, [part, false]]));
      },
    );
    return () => {
      isLate = true;
    };
  }, [part, isDone]);
  return { of: details, isMissing: part !== null && parts.get(part) === false };
}

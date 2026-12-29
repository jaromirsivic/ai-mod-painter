/** The pages of the list of folders, and the way from one folder to the next. */

export const PAGE_SIZE = 100;

export const pageTotal = (count: number) => Math.max(1, Math.ceil(count / PAGE_SIZE));
export const pageOf = (index: number) => Math.floor(index / PAGE_SIZE);

/** The page (from 0) the user typed, or `null` for something else than a page there is. */
export function typedPage(text: string, total: number): number | null {
  const number = /^\s*\d+\s*$/.test(text) ? Number(text) : 0;
  return number >= 1 && number <= total ? number - 1 : null;
}

/**
 * The folder before or after the selected one, across pages, stopping at both ends.
 *
 * With none selected on this page: the first of the page going down, the last one going up.
 */
export function stepFrom(
  selected: number | null,
  page: number,
  by: 1 | -1,
  count: number,
): number | null {
  if (count === 0) return null;
  if (selected === null || pageOf(selected) !== page) {
    return by > 0 ? page * PAGE_SIZE : Math.min((page + 1) * PAGE_SIZE, count) - 1;
  }
  const next = selected + by;
  return next >= 0 && next < count ? next : null;
}

/** How wide the panels beside the image may be, in pixels. */

export type Side = "left" | "right";

/** Dragged below `min` a panel hides. */
export const WIDTHS: Record<Side, { first: number; min: number; max: number }> = {
  left: { first: 390, min: 220, max: 700 },
  right: { first: 290, min: 240, max: 520 },
};
/** What is always left for the image. */
export const IMAGE_MIN = 200;

/** The width of a panel dragged to `wanted`, or `null` when it hides. `room` is without the other. */
export function draggedWidth(side: Side, wanted: number, room: number): number | null {
  const { min, max } = WIDTHS[side];
  if (wanted < min) return null;
  return Math.round(Math.max(min, Math.min(wanted, max, room - IMAGE_MIN)));
}

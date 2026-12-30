/** A window over the page that can be dragged by its title; it always opens in the middle. */

import { Modal, type ModalProps } from "@mantine/core";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { type Offset, reachable } from "../state/windows";
import classes from "./viewer.module.css";

const MIDDLE: Offset = [0, 0];
/** For the title of a window without the bar of Mantine. */
export const DRAG_HANDLE = classes.dragHandle;

export function MovableModal(props: Omit<ModalProps, "centered" | "classNames" | "styles">) {
  const [offset, setOffset] = useState(MIDDLE);
  const root = useRef<HTMLDivElement>(null);
  /** Where the window would be with the mouse in the corner of the page, while it is dragged. */
  const taken = useRef<Offset | null>(null);
  const { opened } = props;
  useLayoutEffect(() => setOffset(MIDDLE), [opened]);

  const ownDialog = () => root.current?.querySelector("[role=dialog]");
  const moveTo = (wanted: Offset) => {
    const dialog = ownDialog();
    const title = dialog?.querySelector(`.${DRAG_HANDLE}`);
    if (!dialog || !title) return;
    const boxes = [dialog.getBoundingClientRect(), title.getBoundingClientRect()] as const;
    setOffset(reachable(wanted, offset, ...boxes, [window.innerWidth, window.innerHeight]));
  };
  useEffect(() => {
    const onResize = () => moveTo(offset);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  });
  const end = () => {
    taken.current = null;
  };
  return (
    <Modal
      transitionProps={{ duration: 0 }}
      {...props}
      ref={root}
      centered
      classNames={{ header: DRAG_HANDLE }}
      styles={{ content: { translate: `${offset[0]}px ${offset[1]}px` } }}
      onPointerDown={(event) => {
        const target = event.target as Element;
        // The events of a window opened from this one come here too.
        if (event.button !== 0 || target.closest("[role=dialog]") !== ownDialog()) return;
        if (!target.closest(`.${DRAG_HANDLE}`) || target.closest("button")) return;
        event.preventDefault(); // it would select text and take the focus
        event.currentTarget.setPointerCapture(event.pointerId);
        taken.current = [offset[0] - event.clientX, offset[1] - event.clientY];
      }}
      onPointerMove={(event) => {
        const from = taken.current;
        if (from) moveTo([from[0] + event.clientX, from[1] + event.clientY]);
      }}
      onPointerUp={end}
      onPointerCancel={end}
    />
  );
}

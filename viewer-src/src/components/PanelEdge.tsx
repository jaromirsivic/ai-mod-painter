/** The inner edge of a panel: dragging it makes the panel wider or narrower, or hides it. */

import { useRef, useState } from "react";
import type { Side } from "../state/panels";
import classes from "./viewer.module.css";

interface Props {
  side: Side;
  isOpen: boolean;
  /** The width the panel would have with its edge under the mouse. */
  onDrag: (width: number) => void;
  onEnd: () => void;
}

export function PanelEdge({ side, isOpen, onDrag, onEnd }: Props) {
  const [isDragged, setDragged] = useState(false);
  /** From the edge to where it was taken. */
  const taken = useRef(0);
  // While it is dragged it stays, so that the hidden panel can come back.
  if (!isOpen && !isDragged) return null;
  const widthAt = (x: number) => (side === "left" ? x : window.innerWidth - x);
  const end = () => {
    if (!isDragged) return;
    setDragged(false);
    onEnd();
  };
  return (
    <div
      className={classes.edge}
      data-side={side}
      data-dragged={isDragged || undefined}
      role="separator"
      aria-orientation="vertical"
      aria-label={`Width of the ${side} panel`}
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        event.preventDefault(); // it would select text
        event.currentTarget.setPointerCapture(event.pointerId);
        const box = event.currentTarget.parentElement!.getBoundingClientRect();
        taken.current = widthAt(event.clientX) - widthAt(box.left);
        setDragged(true);
      }}
      onPointerMove={(event) => {
        if (isDragged) onDrag(widthAt(event.clientX) - taken.current);
      }}
      onPointerUp={end}
      onPointerCancel={end}
    />
  );
}

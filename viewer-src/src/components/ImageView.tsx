/** The image with everything drawn over it, and the status bar. The wheel zooms, dragging moves. */

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { DEPTH_FILE, type FolderData, type FolderEntry, PHOTO_FILE } from "../data/dataset";
import { isReduced } from "../data/depth";
import type { Point } from "../geometry/matrix";
import type { Label, Overlay } from "../geometry/overlay";
import {
  fit,
  fitRect,
  panned,
  pixelAt,
  type Rectangle,
  toScreen,
  type View,
  zoomed,
} from "../geometry/view";
import { useWholeDepth } from "../state/pixels";
import { BACKGROUND, BLINK_MS } from "./colors";
import { drawMarks } from "./drawOverlay";
import { StatusBar } from "./StatusBar";
import classes from "./viewer.module.css";

/** How far from the mouse the names of keypoints are looked for, in pixels on screen. */
const NAME_REACH = 8;
const NAME_ROWS = 20;
/** One notch of the wheel; browsers tell it in pixels, lines or pages. */
const NOTCH = [100, 3, 1];

interface Props {
  /** Another one shows the image whole again, or its `focus`. */
  entry: FolderEntry;
  /** Of its images, in pixels. */
  imageSize: Point;
  /** For the status bar. */
  fov: Point | undefined;
  /** From the bottom to the top, by the names of their files. */
  images: readonly (readonly [file: string, image: HTMLImageElement])[];
  focus: Rectangle | null;
  overlay: Overlay | null;
  boxes: FolderData["boxes"];
  /** The custom keypoints blink. */
  blinks: boolean;
}

interface Names {
  at: Point;
  names: string[];
}

/** The name, the type of the aircraft and, as the color of a dot tells it, the state. */
function labelText({ name, aircraft, hidden, outside }: Label): string {
  const text = aircraft ? `${name} (${aircraft})` : name;
  if (outside) return `${text} [off-screen]`;
  if (hidden === null) return text;
  return hidden ? `${text} [occluded]` : `${text} [visible]`;
}

export function namesNear(labels: readonly Label[], view: View, at: Point, size: Point): string[] {
  const near = labels.filter(({ x, y }) => {
    const [px, py] = toScreen(view, [x, y], size);
    return Math.hypot(px - at[0], py - at[1]) <= NAME_REACH;
  });
  // Two aircraft may be of one type.
  return [...new Set(near.map(labelText))];
}

export function ImageView(props: Props) {
  const { entry, imageSize, fov, images, focus, overlay, boxes, blinks } = props;
  const name = entry.path;
  const canvas = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState<Point | null>(null);
  const [view, setView] = useState<View>({ zoom: 1, centre: [0, 0] });
  /** The user has not moved the image since it was fitted, so it is fitted to a new size too. */
  const [isFitted, setFitted] = useState(true);
  const [mouse, setMouse] = useState<Point | null>(null);
  const [dragged, setDragged] = useState<Point | null>(null);
  const [isBlue, setBlue] = useState(false);

  useLayoutEffect(() => {
    const element = canvas.current!;
    const measure = () => setSize([element.clientWidth, element.clientHeight]);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const [width, height] = imageSize;
  const depth = images.find(([file]) => file === DEPTH_FILE)?.[1];
  const isSmall =
    !!depth?.naturalWidth && isReduced([depth.naturalWidth, depth.naturalHeight], imageSize);
  // The photo covers it.
  const isSeen = !images.some(([file]) => file === PHOTO_FILE);
  const wholeDepth = useWholeDepth(entry, imageSize, isSmall && isSeen);

  const focusKey = focus?.join() ?? "";
  useLayoutEffect(() => setFitted(true), [name, focusKey]);
  useLayoutEffect(() => {
    if (!isFitted || !size) return;
    const whole: Point = [width, height];
    setView(focus ? fitRect(focus, whole, size) : fit(whole, size));
    // `focusKey` stands for `focus`.
  }, [isFitted, name, focusKey, width, height, size]);

  const hasCustom =
    blinks &&
    !!overlay &&
    (overlay.dots.some((dot) => dot.custom) ||
      overlay.shapes.some((shape) => shape.kind === "sphere" && shape.custom));
  useEffect(() => {
    if (!hasCustom) return;
    const timer = setInterval(() => setBlue((blue) => !blue), BLINK_MS);
    return () => {
      clearInterval(timer);
      setBlue(false);
    };
  }, [hasCustom]);

  useLayoutEffect(() => {
    const element = canvas.current!;
    const ctx = element.getContext("2d");
    if (!size || !ctx) return;
    const ratio = window.devicePixelRatio || 1;
    const pixels: Point = [Math.round(size[0] * ratio), Math.round(size[1] * ratio)];
    if (element.width !== pixels[0]) element.width = pixels[0];
    if (element.height !== pixels[1]) element.height = pixels[1];
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.fillStyle = BACKGROUND;
    ctx.fillRect(0, 0, ...size);
    ctx.imageSmoothingQuality = "high";
    const corner = toScreen(view, [0, 0], size);
    for (const [file, image] of images) {
      const isWaiting = file === DEPTH_FILE && isSmall && !wholeDepth;
      ctx.imageSmoothingEnabled = view.zoom * ratio < 1 && !isWaiting;
      const shown = (file === DEPTH_FILE && wholeDepth) || image;
      ctx.drawImage(shown, ...corner, width * view.zoom, height * view.zoom);
    }
    drawMarks(ctx, { overlay, boxes, isBlue: isBlue && hasCustom }, view, size);
  }, [images, isSmall, wholeDepth, width, height, overlay, boxes, view, size, isBlue, hasCustom]);

  const zoom = useCallback(
    (steps: number, at: Point) => {
      if (!size) return;
      setFitted(false);
      setView((now) => zoomed(now, steps, at, size));
    },
    [size],
  );
  useEffect(() => {
    // React listens to the wheel passively, and the browser would zoom the page with Ctrl.
    const element = canvas.current!;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      if (event.deltaY) zoom(-event.deltaY / NOTCH[event.deltaMode], place(event));
    };
    element.addEventListener("wheel", onWheel, { passive: false });
    return () => element.removeEventListener("wheel", onWheel);
  }, [zoom]);

  const place = (event: { clientX: number; clientY: number }): Point => {
    const box = canvas.current!.getBoundingClientRect();
    return [event.clientX - box.left, event.clientY - box.top];
  };
  const names: Names | null =
    mouse && size && overlay && !dragged
      ? { at: mouse, names: namesNear(overlay.labels, view, mouse, size) }
      : null;

  return (
    <>
      <div className={classes.picture}>
        <canvas
          ref={canvas}
          className={classes.canvas}
          data-dragged={dragged !== null || undefined}
          onPointerDown={(event) => {
            if (event.button > 1) return;
            event.preventDefault(); // the middle button would scroll
            (document.activeElement as HTMLElement | null)?.blur();
            event.currentTarget.setPointerCapture(event.pointerId);
            setDragged(place(event));
          }}
          onPointerMove={(event) => {
            const at = place(event);
            setMouse(at);
            if (!dragged || !size) return;
            setDragged(at);
            setFitted(false);
            const by: Point = [at[0] - dragged[0], at[1] - dragged[1]];
            setView((now) => panned(now, by, imageSize, size));
          }}
          onPointerUp={() => setDragged(null)}
          onPointerCancel={() => setDragged(null)}
          onPointerLeave={() => setMouse(null)}
        />
        {names && names.names.length > 0 && <NamesTip {...names} size={size!} />}
      </div>
      <StatusBar
        key={name}
        entry={entry}
        files={images.map(([file]) => file)}
        boxes={boxes}
        size={imageSize}
        fov={fov}
        zoom={view.zoom}
        at={mouse && size && pixelAt(view, mouse, imageSize, size)}
      />
    </>
  );
}

/** The names near the mouse, below each other in columns. */
function NamesTip({ at: [x, y], names, size }: Names & { size: Point }) {
  const side = x > size[0] / 2 ? { right: size[0] - x + 12 } : { left: x + 12 };
  const above = y > size[1] / 2 ? { bottom: size[1] - y + 12 } : { top: y + 16 };
  return (
    <div className={classes.names} style={{ ...side, ...above }}>
      {Array.from({ length: Math.ceil(names.length / NAME_ROWS) }, (_, column) => (
        <div key={column}>
          {names.slice(column * NAME_ROWS, (column + 1) * NAME_ROWS).map((one) => (
            <div key={one}>{one}</div>
          ))}
        </div>
      ))}
    </div>
  );
}

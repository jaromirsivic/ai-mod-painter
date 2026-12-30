/**
 * The 3D model of an aircraft with the custom keypoints on it. See `ui/model_view.py`.
 *
 * Dragging with the left button turns it, with the middle one moves it, and the wheel zooms. The
 * cube in the corner looks at it from a side.
 */

import { Center, Text } from "@mantine/core";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Point, Vec3 } from "../geometry/matrix";
import type { Anchor, Surface } from "../geometry/mesh";
import { Orbit, type View } from "../geometry/orbit";
import { eased, TURN_MS, viewFrom } from "../geometry/viewCube";
import { ModelRenderer } from "../model3d/renderer";
import * as colors from "./colors";
import { ViewCube } from "./ViewCube";
import classes from "./viewer.module.css";

const PROMPT = "Please click on the plane";
const PROMPT_MS = 5000;
/** How far the mouse goes before a click becomes a drag, in pixels. */
const DRAG_START = 3;
const NOTCH = [100, 3, 1];

export interface ModelPoint {
  name: string;
  place: Vec3;
  r: number;
}

interface Props {
  surface: Surface;
  points: readonly ModelPoint[];
  chosen: string | null;
  /** A click that is no drag tells where on the surface it was. */
  isPlacing: boolean;
  onPlaced: (anchor: Anchor) => void;
  /** Whether the surface hides a place from the eye; `null` while that is not known. */
  hides: ((eye: Vec3, place: Vec3) => boolean) | null;
}

export function ModelView({ surface, points, chosen, isPlacing, onPlaced, hides }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const over = useRef<HTMLCanvasElement>(null);
  const renderer = useRef<ModelRenderer | null>(null);
  const [orbit] = useState(() => new Orbit(surface.low, surface.high));
  const [size, setSize] = useState<Point>([1, 1]);
  const [problem, setProblem] = useState("");
  /** Counts the changes of the orbit, which changes in place. */
  const [moves, setMoves] = useState(0);
  /** Where the cube turns the model from and to; the mouse stops it. */
  const [turn, setTurn] = useState<{ start: View; end: View } | null>(null);
  /** When the prompt was shown last, 0 for never. */
  const [prompted, setPrompted] = useState(0);
  const mouse = useRef<{ last: Point; pressed: Point | null } | null>(null);
  /** The points keep the color they had while the new one is not known. */
  const known = useRef(new Map<string, boolean>());

  useLayoutEffect(() => {
    const element = canvas.current!;
    try {
      renderer.current = new ModelRenderer(element);
    } catch (error) {
      setProblem((error as Error).message);
    }
    const measure = () =>
      setSize([Math.max(element.clientWidth, 1), Math.max(element.clientHeight, 1)]);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    const view = element.parentElement!; // also over the cube
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      orbit.zoom(-event.deltaY / NOTCH[event.deltaMode]);
      setMoves((count) => count + 1);
    };
    view.addEventListener("wheel", onWheel, { passive: false });
    return () => {
      observer.disconnect();
      view.removeEventListener("wheel", onWheel);
      renderer.current?.release();
      renderer.current = null;
    };
  }, [orbit]);

  useEffect(() => {
    if (!turn) return;
    let request = 0;
    let since: number | null = null;
    const onFrame = (now: number) => {
      since ??= now;
      const share = (now - since) / TURN_MS;
      orbit.look(turn.start, turn.end, eased(share));
      setMoves((count) => count + 1);
      if (share < 1) request = requestAnimationFrame(onFrame);
      else setTurn(null);
    };
    request = requestAnimationFrame(onFrame);
    return () => cancelAnimationFrame(request);
  }, [orbit, turn]);

  useEffect(() => setPrompted(isPlacing ? Date.now() : 0), [isPlacing]);
  useEffect(() => {
    if (!prompted) return;
    const timer = setTimeout(() => setPrompted(0), PROMPT_MS);
    return () => clearTimeout(timer);
  }, [prompted]);

  useLayoutEffect(() => {
    renderer.current?.draw(surface, orbit, size);
  }, [surface, orbit, size, moves]);

  useLayoutEffect(() => {
    const element = over.current!;
    const ctx = element.getContext("2d");
    if (!ctx) return;
    const ratio = window.devicePixelRatio || 1;
    element.width = Math.round(size[0] * ratio);
    element.height = Math.round(size[1] * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    for (const point of points) {
      const isChosen = point.name === chosen;
      if (point.r > 0) {
        const outline = orbit.outline(point.place, point.r, size);
        if (!outline) continue;
        ctx.beginPath();
        outline.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        ctx.closePath();
        ctx.fillStyle = colors.SPHERE_FILL;
        ctx.fill();
        ctx.strokeStyle = isChosen ? colors.SELECTED : colors.SPHERE_RIM;
        ctx.lineWidth = isChosen ? colors.SELECTED_WIDTH + 1 : colors.SPHERE_RIM_WIDTH;
        ctx.stroke();
        continue;
      }
      const at = orbit.onScreen(point.place, size);
      if (!at) continue;
      if (hides) known.current.set(point.name, hides(orbit.eye, point.place));
      const hidden = known.current.get(point.name) ?? null;
      colors.drawDot(ctx, ...at, colors.dotColor({ hidden, outside: false }));
      if (!isChosen) continue;
      for (const [color, width] of [
        [colors.RIM, colors.SELECTED_WIDTH + 2],
        [colors.SELECTED, colors.SELECTED_WIDTH],
      ] as const) {
        ctx.beginPath();
        ctx.arc(...at, colors.SELECTED_RADIUS, 0, 2 * Math.PI);
        ctx.strokeStyle = color;
        ctx.lineWidth = width;
        ctx.stroke();
      }
    }
  }, [points, chosen, hides, orbit, size, moves]);

  const place = (event: React.PointerEvent): Point => {
    const box = canvas.current!.getBoundingClientRect();
    return [event.clientX - box.left, event.clientY - box.top];
  };
  return (
    <div className={classes.model}>
      <canvas
        ref={canvas}
        className={classes.canvas}
        data-placing={isPlacing || undefined}
        onPointerDown={(event) => {
          if (event.button > 1) return;
          event.preventDefault();
          event.currentTarget.setPointerCapture(event.pointerId);
          setTurn(null);
          const at = place(event);
          mouse.current = { last: at, pressed: event.button === 0 ? at : null };
        }}
        onPointerMove={(event) => {
          const now = mouse.current;
          if (!now) return;
          const at = place(event);
          if (now.pressed) {
            const far = Math.abs(at[0] - now.pressed[0]) + Math.abs(at[1] - now.pressed[1]);
            if (far <= DRAG_START) return;
          }
          const by: Point = [at[0] - now.last[0], at[1] - now.last[1]];
          mouse.current = { last: at, pressed: null };
          if (event.buttons & 4) orbit.move(...by, size);
          else orbit.turn(...by);
          setMoves((count) => count + 1);
        }}
        onPointerUp={() => {
          const pressed = mouse.current?.pressed;
          mouse.current = null;
          if (!pressed || !isPlacing) return;
          const anchor = surface.hit(...orbit.ray(pressed, size));
          if (anchor) onPlaced(anchor);
          else setPrompted(Date.now());
        }}
        onPointerCancel={() => {
          mouse.current = null;
        }}
      />
      <canvas ref={over} className={classes.overlay} />
      {!problem && (
        <ViewCube
          orbit={orbit}
          onLook={(from) =>
            setTurn({ start: [orbit.yaw, orbit.pitch], end: viewFrom(from) })
          }
        />
      )}
      {isPlacing && prompted > 0 && <div className={classes.prompt}>{PROMPT}</div>}
      {problem && (
        <Center pos="absolute" inset={0} p="xl">
          <Text>{problem}</Text>
        </Center>
      )}
    </div>
  );
}

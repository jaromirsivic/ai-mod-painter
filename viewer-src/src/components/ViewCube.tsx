/** The cube in the corner of a 3D model. A click on it looks at the model from there. */

import { useState } from "react";
import type { Point, Vec3 } from "../geometry/matrix";
import type { Orbit } from "../geometry/orbit";
import { describeView, seenSides, SIZE } from "../geometry/viewCube";
import * as colors from "./colors";
import classes from "./viewer.module.css";

interface Props {
  orbit: Orbit;
  onLook: (direction: Vec3) => void;
}

const path = (corners: Point[]) => corners.map((corner) => corner.join()).join(" ");

export function ViewCube({ orbit, onLook }: Props) {
  /** Where a click would look from: an edge has cells on two sides, and a corner on three. */
  const [under, setUnder] = useState<string | null>(null);
  return (
    <svg className={classes.cube} width={SIZE} height={SIZE} role="group" aria-label="View cube">
      {seenSides(orbit).map(({ name, centre, right, up, corners, cells }) => (
        <g key={name}>
          <polygon points={path(corners)} fill={colors.CUBE} />
          {cells.map(({ direction, corners }) => {
            const from = describeView(direction);
            return (
              <polygon
                key={from}
                role="button"
                aria-label={`View from the ${from}`}
                className={classes.cubeCell}
                points={path(corners)}
                fill={from === under ? colors.CUBE_UNDER : "transparent"}
                onPointerMove={() => setUnder(from)}
                onPointerLeave={() => setUnder(null)}
                onClick={() => {
                  setUnder(null); // it turns away from under the mouse
                  onLook(direction);
                }}
              />
            );
          })}
          <polygon
            points={path(corners)}
            fill="none"
            stroke={colors.CUBE_EDGE}
            strokeWidth={1.5}
            strokeLinejoin="round"
            pointerEvents="none"
          />
          <text
            // Written on the side: its x goes to the right edge, and its y down.
            transform={`matrix(${[...right, -up[0], -up[1], ...centre].join(" ")})`}
            fontSize={colors.CUBE_LETTERS}
            fontWeight={700}
            textAnchor="middle"
            dominantBaseline="central"
            fill={colors.CUBE_TEXT}
            pointerEvents="none"
          >
            {name}
          </text>
        </g>
      ))}
    </svg>
  );
}

"""What the application computes for a made-up aircraft, for the tests of the viewer.

The viewer (``viewer-src``) has its own copy of some computations of ``core`` in TypeScript. This
module puts what goes in and what comes out of the originals into ``viewer-src/tests/golden.json``;
``npm test`` there expects the same from the copies, and ``test_viewer_golden.py`` here fails when
the originals give something else than the file. After such a change write it again, and change the
copies::

    uv run python -m tests.viewer_golden
"""

from __future__ import annotations

import json
import math
import random
import tempfile
from dataclasses import asdict
from pathlib import Path

import numpy as np

from ai_mod_painter.core.custom_keypoints import CustomKeypoints
from ai_mod_painter.core.depth import _between, every
from ai_mod_painter.core.export import _points_of
from ai_mod_painter.core.export_viewer import animation_data, folder_data
from ai_mod_painter.core.keypoint_polygons import (
    KeypointPolygon,
    TicTac,
    plain_polygons,
    polygon_names,
)
from ai_mod_painter.core.keypoints import (
    Box,
    KeypointLibrary,
    parse_mesh,
    project,
    project_polygons,
    project_tic_tacs,
    read_scene,
)
from ai_mod_painter.core.manual_keypoints import Manual, ManualPoint, read_manual, write_manual
from ai_mod_painter.core.orbit import Orbit
from ai_mod_painter.core.status import (
    format_boxes,
    format_fov,
    format_pixel,
    format_pixel_distance,
    format_zoom,
)
from ai_mod_painter.core.view_cube import eased, seen_sides, view_from

GOLDEN = Path(__file__).parents[1] / "viewer-src" / "tests" / "golden.json"
SIZE = (1672, 941)
BENDS = [-2.0 + i * 0.25 for i in range(25)]
UNTICKED = ["TAIL", "ENGINE_0", "SPHERE_TWICE"]
SHAPES = (
    KeypointPolygon(("WING_L", "NOSE", "WING_R"), "#FFFF3B30", "#4DFF3B30"),
    TicTac(("MOTORSPHERE_0", "MOTORSPHERE_BACK_0"), "#FF00B7FF", "#4D00B7FF", "engine"),
    KeypointPolygon(("TAIL", "nowhere", "WING_L", "Custom 01"), "#80FFD60A", "#4DFFD60A"),
    KeypointPolygon(("NOSE", "TAIL"), "#FF34D058", "#4D34D058"),
    KeypointPolygon(("NOSE",), "#FF34D058", "#4D34D058"),
    TicTac(("MOTORSPHERE_0", "NOSE"), "#FFFF6AD5", "#4DFF6AD5"),
)


def _lift(y: float, bend: float) -> float:
    return math.tan(math.radians(bend)) * max(abs(y) - 1.5, 0.0)


def make_mesh() -> dict:
    """A tube of 12 m along x and a wing of 14 m across it, which bends beside the tube.

    The left end of the wing is see-through, as the blades of a propeller are.
    """
    rings, sides = 9, 12
    vertices = [
        [12 * i / (rings - 1), 1.5 * math.cos(a) * r, 1.5 * math.sin(a) * r]
        for i, r in enumerate([0.1, 0.7, 1, 1, 1, 1, 0.8, 0.5, 0.15])
        for a in (math.tau * k / sides for k in range(sides))
    ]
    triangles = []
    for i in range(rings - 1):
        for k in range(sides):
            a, b = i * sides + k, i * sides + (k + 1) % sides
            triangles += [[a, b, a + sides], [b, b + sides, a + sides]]
    first, across = len(vertices), [-7 + i for i in range(15)]
    vertices += [[x, y, 0.2] for y in across for x in (4.0, 5.2, 6.5)]
    for i in range(len(across) - 1):
        for k in range(2):
            a = first + i * 3 + k
            triangles += [[a, a + 1, a + 3], [a + 1, a + 4, a + 3]]
    vertices = [[round(v, 6) for v in vertex] for vertex in vertices]
    moving = [i for i in range(first, len(vertices)) if abs(vertices[i][1]) > 1.5]
    samples = [
        {
            "bend_deg": bend,
            "vertices": [
                [x, y, round(z + _lift(y, bend), 6)] for x, y, z in (vertices[i] for i in moving)
            ],
        }
        for bend in BENDS[::4]
    ]
    return {
        "triangles": triangles,
        "vertices": vertices,
        "moving": moving,
        "samples": samples,
        "see_through": list(range(len(triangles) - 20, len(triangles))),
    }


def make_samples() -> list[dict]:
    points = [
        ("NOSE", 0, 0, 0, 0),
        ("TAIL", 12, 0, 0.1, 0),
        ("WING_L", 5, -7, 0.2, 0),
        ("WING_R", 5, 7, 0.2, 0),
        ("BELLY", 6, 0, -1.4, 0),
        ("MOTOR_0", 4, -3, -0.6, 0),
        ("MOTORSPHERE_0", 4, -3, -0.6, 0.7),
        ("MOTORSPHERE_BACK_0", 6.5, -3, -0.6, 0.5),
        ("SPHERE_TWICE", 6.5, 3, -0.6, 0.5),
        ("SPHERE_SAME", 6.5, 3, -0.6, 0.5),
    ]
    return [
        {
            "bend_deg": bend,
            "keypoints": [
                {"name": n, "x": x, "y": y, "z": round(z + _lift(y, bend), 6), "r": r}
                for n, x, y, z, r in points
            ],
        }
        for bend in BENDS
    ]


def _matrix(place, yaw=0.0, pitch=0.0, roll=0.0, scale=1.0) -> list[list[float]]:
    (cy, sy), (cp, sp), (cr, sr) = ((math.cos(a), math.sin(a)) for a in (yaw, pitch, roll))
    turn = (
        np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])
        @ np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]])
        @ np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    )
    matrix = np.eye(4)
    matrix[:3, :3], matrix[:3, 3] = turn * scale, place
    return matrix.tolist()


def make_scene(aircraft: list[tuple[list, float]], offset_ms: int = 2000) -> dict:
    """The camera is 30 m above the ground at x = 100 and looks along -x, a little down."""
    camera = np.array(_matrix((100, 5, 30)))
    camera[:3, :3] = np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]]) @ np.array(
        [[1, 0, 0], [0, math.cos(-0.1), -math.sin(-0.1)], [0, math.sin(-0.1), math.cos(-0.1)]]
    )
    return {
        "camera": {
            "position": camera.tolist(),
            "projection_matrix": [
                [1.3673554865089186, 0, 0, 0],
                [0, 2.429562564763987, 0, 0],
                [0, 0, -1.25e-06, 50.0],
                [0, 0, 1, 0],
            ],
        },
        "aircraft": [
            {
                "id": f"aircraft-{i}",
                "model_id": "plane",
                "type": f"Plane {i}",
                "position": matrix,
                "rig_controls": {"Bend_both_deg": bend},
            }
            for i, (matrix, bend) in enumerate(aircraft)
        ],
        "output_size_px": list(SIZE),
        "offset_ms": offset_ms,
    }


SCENES = {
    "one": [(_matrix((50, 0, 25), 0.6, 0.1, -0.2), 1.1)],
    "two, one of them partly outside": [
        (_matrix((60, 25, 28), 2.2, -0.05, 0.3), 3.375),
        (_matrix((20, -10, 20), -0.8, 0.0, 0.1, 1.5), -1.6),
    ],
    "partly behind the camera": [(_matrix((95, 3, 28), 0.1, 0.05, 0.0), 0.0)],
    "behind the camera": [(_matrix((150, 0, 30)), 0.0)],
}
OTHER_FRAMES = [
    [
        (_matrix((62, 20, 27), 2.0, -0.1, 0.2), -1.0),
        (_matrix((22, -9, 21), -0.7, 0.0, 0.2, 1.5), -1.6),
    ],
    [(_matrix((98, 4, 29), 0.3, 0.05, 0.0), 0.5)],
]
"""Of the second scene, 100 ms and 200 ms after it. The last one lacks an aircraft."""
MOVED = {
    "two, one of them partly outside": {
        ("aircraft-0", "MOTOR_0"): ManualPoint(700.5, 300.25, True),
        ("aircraft-1", "WING_L"): ManualPoint(500.0, 420.125, None),
        ("aircraft-1", "NOSE"): ManualPoint(510.0, 430.0, False),
    }
}


def make_custom() -> CustomKeypoints:
    custom = CustomKeypoints()
    custom.add("plane", 5.1, -6.2, 0.2, 0.0, on_plane=True)
    custom.add("plane", 3.0, 0.4, 2.5, 0.0, on_plane=False)
    custom.add("plane", 4.6, 5.0, 0.2, 0.8, on_plane=True)
    return custom


def _overlay(scene, library: KeypointLibrary, manual) -> dict:
    """As ``MainWindow._update_keypoints``."""
    pairs = [s.spheres for s in SHAPES if isinstance(s, TicTac)]
    tic_tacs, joined = project_tic_tacs(scene, library, SIZE, pairs, manual)
    pinned = polygon_names(SHAPES)
    seen = project(scene, library, SIZE, True, UNTICKED, pinned, manual, joined)
    names = [s.points for s in SHAPES if not isinstance(s, TicTac)]
    areas = iter(project_polygons(scene, library, SIZE, names, manual))
    tic_tac_areas = iter(tic_tacs)
    shapes = [
        {"kind": "area", **asdict(area), "line": shape.line, "fill": shape.fill}
        for shape in SHAPES
        for area in next(tic_tac_areas if isinstance(shape, TicTac) else areas)
    ]
    shapes += [
        {"kind": "sphere", "outline": s.outline, "distance": s.distance, "custom": s.is_custom}
        for s in seen.spheres
    ]
    return {
        "dots": [
            {"x": d.x, "y": d.y, "hidden": d.hidden, "outside": d.outside, "custom": d.is_custom}
            for d in seen.dots
        ],
        "labels": [asdict(label) for label in seen.labels],
        "shapes": sorted(shapes, key=lambda shape: -shape["distance"]),
    }


def _overlays(folder: Path) -> tuple[list[dict], dict]:
    """Of the scenes, and of the other frames of the second one."""
    model = folder / "models" / "plane"
    model.mkdir(parents=True)
    (model / "keypoints-simple.json").write_text(json.dumps(make_samples()), encoding="utf-8")
    (model / "mesh-simple.json").write_text(json.dumps(make_mesh()), encoding="utf-8")
    own, with_custom = KeypointLibrary(model.parent), KeypointLibrary(model.parent)
    with_custom.custom = make_custom()

    def seen(frame: Path, scene: dict, moved: dict) -> tuple:
        frame.mkdir()
        (frame / "scene.json").write_text(json.dumps(scene), encoding="utf-8")
        if moved:
            write_manual(frame, Manual(SIZE, moved))
        manual = read_manual(frame, SIZE).points_in(SIZE)
        overlay = _overlay(read_scene(frame), with_custom, manual)
        return read_scene(frame), manual, _points_of(frame, SIZE, own), overlay

    found, frames = [], []
    for number, (name, aircraft) in enumerate(SCENES.items()):
        moved = MOVED.get(name, {})
        scene, manual, points, overlay = seen(folder / f"{number}", make_scene(aircraft), moved)
        data = folder_data(scene, own, SIZE, manual, points)
        found.append({"name": name, "folder": data, "overlay": overlay})
        if number == 1:
            frames.append((scene, points, overlay))
    for number, aircraft in enumerate(OTHER_FRAMES, 1):
        moved = {("aircraft-0", "TAIL"): ManualPoint(640.0, 333.0, True)} if number == 1 else {}
        scene = make_scene(aircraft, 2000 + 100 * number)
        scene, _, points, overlay = seen(folder / f"other{number}", scene, moved)
        frames.append((scene, points, overlay))
    moving = animation_data(frames[0][0], [frame[:2] for frame in frames], own)
    return found, {**moving, "overlays": [overlay for *_, overlay in frames]}


def _surface() -> dict:
    """Clicks on the surface, the nearest places on it, how they bend, and what it hides."""
    mesh, dice = parse_mesh(make_mesh()), random.Random(1)

    def around(size: float) -> list[float]:
        return [6 + dice.uniform(-size, size), dice.uniform(-size, size), dice.uniform(-3, 3)]

    lines, places = [], []
    for _ in range(60):
        origin, towards, bend = around(20), around(5), dice.choice(BENDS)
        surface = mesh.surface_at(bend)
        direction = [b - a for a, b in zip(origin, towards, strict=True)]
        anchor = surface.hit(origin, direction)
        lines.append(
            {
                "origin": origin,
                "direction": direction,
                "bend": bend,
                "hit": anchor and surface.at(anchor),
            }
        )
        place = around(7)
        anchor = mesh.surface_at(0.0).closest(place)
        places.append(
            {
                "place": place,
                "bend": bend,
                "closest": mesh.surface_at(0.0).at(anchor),
                "shift": mesh.shift_at(anchor, bend),
            }
        )
    surface = mesh.surface_at(1.6)
    return {
        "bends": mesh.bends(),
        "box": [surface.low.tolist(), surface.high.tolist()],
        "lines": lines,
        "places": places,
    }


def _orbit() -> list[dict]:
    """The camera after each move of the mouse."""
    orbit, size, steps = Orbit((0, -7, -1.5), (12, 7, 1.5)), (640, 480), []
    for action, values in (
        ("turn", (0, 0)),
        ("turn", (120, -35)),
        ("zoom", (4,)),
        ("move", (50, -20)),
        ("turn", (700, 400)),
        ("zoom", (-3.5,)),
        ("zoom", (40,)),
        ("turn", (-10, -80)),
    ):
        getattr(orbit, action)(*values, *([size] if action == "move" else []))
        eye, direction = orbit.ray(200, 77, size)
        pixels = orbit.on_screen(np.array([[1.0, 2.0, 3.0]]), size)
        outline = orbit.outline((5.0, 1.0, 0.5), 1.25, size)
        steps.append(
            {
                "action": action,
                "values": values,
                "matrix": orbit.matrix(size).tolist(),
                "eye": eye.tolist(),
                "direction": direction.tolist(),
                "pixel": None if pixels is None else pixels[0].tolist(),
                "outline": None if outline is None else outline.tolist(),
            }
        )
    return steps


def _cube() -> dict:
    """The cube from some views, and the way between two of them."""
    orbit, seen = Orbit((0, -7, -1.5), (12, 7, 1.5)), []
    for view in ((215, 20), (180, 0), (0, 90), (180, -90), (37, -50), (270, 45)):
        orbit.look(view, view, 1)
        sides = [asdict(side) for side in seen_sides(orbit)]
        seen.append({"view": view, "sides": sides})
    cells = {(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)}
    ways = []
    for start, end in (((215, 20), (0, 90)), ((350, -10), (45, 35)), ((0, 0), (180, 0))):
        for share in (0, 0.25, 0.7, 1):
            orbit.look(start, end, eased(share))
            ways.append([start, end, share, [orbit.yaw, orbit.pitch]])
    return {
        "seen": seen,
        "views": [[cell, view_from(cell)] for cell in sorted(cells - {(0, 0, 0)})],
        "ways": ways,
    }


def _depth() -> list[dict]:
    """Reduced depth images with slopes, edges, the sky and the largest distance, and the whole ones
    made of them."""
    random = np.random.default_rng(38)
    cases = []
    for size, stride in (((45, 30), 4), ((41, 27), 2), ((50, 49), 7), ((9, 8), 5)):
        y, x = np.mgrid[: size[1], : size[0]]
        cm = 9000 + 31 * x + 17 * y + random.integers(0, 900, x.shape).astype(float)
        cm[:, size[0] // 2 :] *= 40
        cm[: size[1] // 4, : size[0] // 3] = np.inf
        cm[-size[1] // 5 :, -size[0] // 4 :] = 0xFFFFFF
        samples = every(cm, stride)
        whole = _between(samples, np.arange(size[0]), np.arange(size[1]), size)
        as_lists = [np.where(np.isinf(a), -1, a).astype(int).tolist() for a in (samples, whole)]
        cases.append({"samples": as_lists[0], "size": size, "whole": as_lists[1]})
    return cases


def _status() -> dict:
    """The texts of the status line, each after what it is made of."""
    zooms = [2 ** (i / 4) for i in range(-24, 25)] + [1 / 8, 1 / 16, 0.0999, 0.09996, 0.594]
    pixels = [(0, 0, (0, 0, 0, 0)), (836, 470, (110, 143, 180, 255)), (1671, 9, (1, 2, 3, 128))]
    distances = [0, 5, 99, 100, 217729, 16777214, 16777215, None]
    fovs = [(67.548, 41.252), (72.359, 44.744), (112.957, 80.703), (90.0, 60.0)]
    boxes = [
        Box(-50, 0, -10.5, 9.5, False, "Beside"),
        Box(-10, 0, 300.4, 95, False, "Boeing 747-400"),
        *(Box(0, 0, 20 + i, 10, True, f"Jet {i}") for i in range(3)),
    ]
    return {
        "zoom": [[zoom, format_zoom(zoom)] for zoom in zooms],
        "pixel": [[*pixel, format_pixel(*pixel)] for pixel in pixels],
        "distance": [[cm, format_pixel_distance(cm)] for cm in distances],
        "fov": [[fov, format_fov(fov)] for fov in fovs],
        "boxes": [
            [
                [
                    {"rectangle": [b.left, b.top, b.right, b.bottom], "aircraft": b.aircraft}
                    for b in boxes[:count]
                ],
                format_boxes(boxes[:count], (400, 200)),
            ]
            for count in range(len(boxes) + 1)
        ],
    }


def make() -> dict:
    with tempfile.TemporaryDirectory() as folder:
        overlays, animation = _overlays(Path(folder))
    custom = make_custom().points("plane")
    return {
        "mesh": make_mesh(),
        "custom": [
            {"name": p.name, "x": p.x, "y": p.y, "z": p.z, "r": p.r, "onPlane": p.on_plane}
            for p in custom
        ],
        "unticked": UNTICKED,
        "shapes": plain_polygons(SHAPES),
        "overlays": overlays,
        "animation": animation,
        "surface": _surface(),
        "orbit": _orbit(),
        "cube": _cube(),
        "depth": _depth(),
        "status": _status(),
    }


def main() -> None:
    text = json.dumps(make(), separators=(",", ":"))
    GOLDEN.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"{GOLDEN}: {len(text) / 1000:.0f} kB")


if __name__ == "__main__":
    main()

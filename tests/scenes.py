"""Scenes and a model for the tests of the animation filter."""

from __future__ import annotations

import json

NAME = "2026-12-06-07-58-45-EGLL-approach"
IDENTITY = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
PROJECTION = [[0.6624, 0, 0, 0], [0, 1.177, 0, 0], [0, 0, 0, 50.0], [0, 0, 1, 0]]


def flight_scene(*aircraft, main=0, time="2020-02-10T09:30+01:00", heights=None):
    """Jets of a (type, x, metres ahead) in an image of 400 x 200.

    ``heights`` above the terrain are those of the camera and of every jet.
    """
    data = {
        "camera": {"position": IDENTITY, "projection_matrix": PROJECTION},
        "aircraft": [
            {
                "id": f"aircraft-{i}",
                "model_id": "jet",
                "type": name,
                "position": [[1, 0, 0, x], [0, 1, 0, 0], [0, 0, 1, -z], [0, 0, 0, 1]],
            }
            for i, (name, x, z) in enumerate(aircraft)
        ],
        "output_size_px": [400, 200],
        "weather": {"sampled_local_time": time},
    }
    if main is not None:
        data["ue_lkpr"] = {"generation": {"target_slot": main}}
    if heights is not None:
        for entry, height in zip((data["camera"], *data["aircraft"]), heights, strict=True):
            entry["height_above_terrain_m"] = height
    return json.dumps(data)


def write_jet(folder):
    """A models folder with a jet 2 m wide and 1 m high."""
    points = [
        {"name": "A", "x": -1, "y": -0.5, "z": 0, "r": 0},
        {"name": "B", "x": 1, "y": 0.5, "z": 0, "r": 0},
    ]
    (folder / "jet").mkdir(parents=True)
    (folder / "jet" / "keypoints-simple.json").write_text(
        json.dumps([{"bend_deg": 0.0, "keypoints": points}]), encoding="utf-8"
    )
    return folder

"""What the Keypoints dialog has chosen, saved under names.

A set holds the names that are not ticked and the polygons and tic tacs with their colors. Like
the choice in use it keeps the unticked names, so a name that comes to the models later is ticked
in every set. All sets are saved as one JSON text, without the ticks of points the user added to a
model, as those points are not saved. Nothing here needs Qt.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass

from ai_mod_painter.core.custom_keypoints import without_custom
from ai_mod_painter.core.keypoint_polygons import (
    Shape,
    plain_polygons,
    read_polygons,
)


@dataclass(frozen=True)
class KeypointSet:
    """Without anything it is what the dialog starts with: all ticked and nothing made of them."""

    unticked: frozenset[str] = frozenset()
    polygons: tuple[Shape, ...] = ()
    """The polygons and tic tacs."""


def dump_sets(sets: Mapping[str, KeypointSet]) -> str:
    return json.dumps(
        {
            name: {
                "unticked": sorted(without_custom(s.unticked)),
                "polygons": plain_polygons(s.polygons),
            }
            for name, s in sets.items()
        }
    )


def load_sets(text: str) -> dict[str, KeypointSet]:
    """The saved sets; one that cannot be read whole is left out."""
    try:
        plain = json.loads(text)
    except ValueError:
        return {}
    if not isinstance(plain, dict):
        return {}
    return {name: s for name, entry in plain.items() if (s := _set(entry)) is not None}


def _set(entry: object) -> KeypointSet | None:
    if not isinstance(entry, dict):
        return None
    unticked, entries = entry.get("unticked"), entry.get("polygons")
    if not isinstance(unticked, list) or not all(isinstance(name, str) for name in unticked):
        return None
    polygons = read_polygons(entries)
    if not isinstance(entries, list) or len(polygons) != len(entries):
        return None
    return KeypointSet(frozenset(unticked), polygons)

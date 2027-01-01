"""The weather a prompt asks for, in ``custom_weather.json`` in the frame folder.

It says what the prompt adds to the render, not what the render has (that is ``weather`` in
``scene.json``) and not what is really seen in the photo::

    {
      "season": "winter",
      "precipitation": null,
      "snow_cover": "deep",
      "snow_depth_cm": {"min": 50, "max": null},
      "prompt": "convert_winter_deep_snow"
    }

``null`` is what the prompt does not say, so it is as in the render; inside ``snow_depth_cm`` it is
a side without a limit. A ``snow_cover`` of ``none`` is a prompt that says there is no snow. All
the keys are always there.

What a template asks for comes from its name, see ``weather_of`` in ``prompt_queue.py``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, NamedTuple

from ai_mod_painter.core.files import write_atomically

CUSTOM_WEATHER_NAME = "custom_weather.json"


class SnowDepth(NamedTuple):
    """In centimeters; ``None`` is no limit."""

    min: int | None
    max: int | None


@dataclass(frozen=True)
class CustomWeather:
    prompt: str
    """The name of the template without its extension."""
    season: str | None = None
    precipitation: Literal["light_rain"] | None = None
    snow_cover: Literal["none", "light", "deep"] | None = None
    snow_depth: SnowDepth | None = None


def write_custom_weather(folder: Path, weather: CustomWeather) -> Path:
    """Write the file into a frame folder, over an earlier one. Raises ``OSError``."""
    depth = weather.snow_depth
    data = {
        "season": weather.season,
        "precipitation": weather.precipitation,
        "snow_cover": weather.snow_cover,
        "snow_depth_cm": None if depth is None else depth._asdict(),
        "prompt": weather.prompt,
    }
    path = Path(folder) / CUSTOM_WEATHER_NAME
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    write_atomically(path, text.encode("utf-8"))
    return path

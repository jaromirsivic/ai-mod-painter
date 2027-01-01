from __future__ import annotations

import json

import pytest

from ai_mod_painter.core.custom_weather import (
    CUSTOM_WEATHER_NAME,
    CustomWeather,
    SnowDepth,
    write_custom_weather,
)


def test_the_file_has_every_key_also_without_a_value(tmp_path):
    path = write_custom_weather(tmp_path, CustomWeather("convert"))
    assert path == tmp_path / "custom_weather.json"
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "season": None,
        "precipitation": None,
        "snow_cover": None,
        "snow_depth_cm": None,
        "prompt": "convert",
    }


def test_the_last_weather_replaces_the_earlier_one(tmp_path):
    write_custom_weather(tmp_path, CustomWeather("rain", "summer", "light_rain"))
    snow = CustomWeather("sníh", "winter", None, "deep", SnowDepth(50, None))
    path = write_custom_weather(tmp_path, snow)
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "season": "winter",
        "precipitation": None,
        "snow_cover": "deep",
        "snow_depth_cm": {"min": 50, "max": None},
        "prompt": "sníh",
    }
    assert [p.name for p in tmp_path.iterdir()] == [CUSTOM_WEATHER_NAME]  # no temp file


def test_a_missing_folder_raises(tmp_path):
    with pytest.raises(OSError):
        write_custom_weather(tmp_path / "missing", CustomWeather("convert"))

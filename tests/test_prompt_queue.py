from __future__ import annotations

import hashlib
import json
import os
import random
import re
import shutil
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from ai_mod_painter.core.custom_weather import CUSTOM_WEATHER_NAME, CustomWeather, SnowDepth
from ai_mod_painter.core.layer_presets import PHOTO_LAYER
from ai_mod_painter.core.library import scan_animation
from ai_mod_painter.core.prompt_queue import (
    AIRPORT_PROMPT_FOLDERS,
    PROJECT_DIR,
    PROMPTS_DIR,
    QUEUE_DIR,
    SEASONS,
    PromptScene,
    SeenAircraft,
    add_prompt,
    airport_code,
    copy_to_frame,
    destination_for,
    enqueue,
    fill_template,
    first_source_frame,
    format_height,
    format_utc,
    list_prompts,
    pick_season_prompt,
    prompt_folder,
    prompt_season,
    queue_file_name,
    scene_text,
    season_of,
    season_prompts,
    waiting_prompts,
    weather_of,
    why_no_source,
    withdraw,
)
from ai_mod_painter.core.review import CONFIG_NAME, prompt_marks, queued_files

PLACEHOLDERS = ("{SOURCE_IMAGE}", "{DESTINATION_IMAGE}", "{UTC_TIME}", "{CAMERA_AND_AIRCRAFT}")
NOON = datetime(2020, 6, 1, 12, 0, tzinfo=UTC)


def test_project_dir_is_the_repository():
    assert (PROJECT_DIR / "pyproject.toml").is_file()


def test_list_prompts_sorted_naturally_md_only(tmp_path):
    for name in ("b10.md", "b2.md", "a.MD", "notes.txt"):
        (tmp_path / name).write_text("", encoding="utf-8")
    (tmp_path / "folder.md").mkdir()
    assert [p.name for p in list_prompts(tmp_path)] == ["a.MD", "b2.md", "b10.md"]
    assert list_prompts(tmp_path / "missing") == []


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("2026-12-06-07-58-45-EGLL-approach", "EGLL"),
        ("2026-12-11-14-14-36-2-LKPR-takeoff", "LKPR"),
        ("2026-12-11-14-14-36-LOWI-flyby", "LOWI"),
        ("2026-12-11-14-14-36-OMDB-approach", "OMDB"),
        ("2026-12-24-19-25-50-FACT-flyby", "FACT"),
        ("2026-12-25-02-48-30-GCRR-takeoff", "GCRR"),
        ("2026-12-25-03-36-56-LSZH-approach", "LSZH"),
        ("2026-12-11-14-14-36-PANC-approach", None),  # Anchorage: no prompts
        ("lkpr", None),
        ("anim", None),
    ],
)
def test_airport_code_from_the_animation_folder_name(name, code):
    assert airport_code(name) == code


def test_prompt_folder_is_the_city_of_the_airport(tmp_path):
    assert prompt_folder("x-EGLL-approach", tmp_path) == tmp_path / "london"
    assert prompt_folder("x-LKPR-approach", tmp_path) == tmp_path / "prague"
    assert prompt_folder("x-LOWI-approach", tmp_path) == tmp_path / "insbruck"
    assert prompt_folder("x-OMDB-approach", tmp_path) == tmp_path / "dubai"
    assert prompt_folder("x-FACT-approach", tmp_path) == tmp_path / "cape_town"
    assert prompt_folder("x-GCRR-approach", tmp_path) == tmp_path / "lanzarote"
    assert prompt_folder("x-LSZH-approach", tmp_path) == tmp_path / "zurich"
    assert prompt_folder("anim", tmp_path) is None


@pytest.mark.parametrize("airport", [None, *sorted(set(AIRPORT_PROMPT_FOLDERS) - {"FACT"})])
def test_meteorological_seasons(airport):
    assert [season_of(m, airport) for m in range(1, 13)] == [
        "winter", "winter", "spring", "spring", "spring", "summer",
        "summer", "summer", "autumn", "autumn", "autumn", "winter",
    ]  # fmt: skip


def test_seasons_are_the_other_way_round_in_cape_town():
    assert [season_of(m, "FACT") for m in range(1, 13)] == [
        "summer", "summer", "autumn", "autumn", "autumn", "winter",
        "winter", "winter", "spring", "spring", "spring", "summer",
    ]  # fmt: skip


def test_season_prompts_by_a_word_of_the_name_without_rain_outside_winter():
    names = (
        "convert",
        "convert_summer",
        "convert_summer_light_rain",
        "convert_winter_no_snow",
        "convert_winter_light_rain",
        "convert_wintergreen",
    )
    prompts = [Path(f"p/{n}.md") for n in names]
    assert prompt_season(Path("p/convert_Autumn.md")) == "autumn"
    assert prompt_season(Path("p/convert_wintergreen.md")) is None
    assert prompt_season(Path("p/convert_summer_light_rain.md")) == "summer"
    assert [p.stem for p in season_prompts(prompts, "summer")] == ["convert_summer"]
    assert [p.stem for p in season_prompts(prompts, "winter")] == [
        "convert_winter_no_snow",
        "convert_winter_light_rain",
    ]
    assert season_prompts(prompts, "spring") == []


@pytest.mark.parametrize("city", sorted(AIRPORT_PROMPT_FOLDERS.values()))
def test_every_city_has_a_prompt_for_each_season_with_every_placeholder(city):
    prompts = list_prompts(PROMPTS_DIR / city)
    for season in SEASONS:
        assert season_prompts(prompts, season), (city, season)
    for prompt in prompts:
        text = prompt.read_text(encoding="utf-8")
        for placeholder in PLACEHOLDERS:
            assert placeholder in text, (prompt.name, placeholder)


@pytest.mark.parametrize("city", sorted(AIRPORT_PROMPT_FOLDERS.values()))
def test_winter_prompts_have_snow_only_where_it_snows(city):
    winter = {p.stem for p in season_prompts(list_prompts(PROMPTS_DIR / city), "winter")}
    expected = {"convert_winter_no_snow", "convert_winter_light_rain"}
    if city not in ("cape_town", "dubai", "lanzarote"):
        expected |= {"convert_winter_light_snow", "convert_winter_deep_snow"}
    assert winter == expected


def test_format_utc():
    assert format_utc(datetime(2020, 2, 1, 14, 37, 59, tzinfo=UTC)) == "2020-02-01 14:37"
    plus_four = timezone(timedelta(hours=4))
    assert format_utc(datetime(2020, 2, 1, 2, 30, tzinfo=plus_four)) == "2020-01-31 22:30"
    assert format_utc(datetime(2020, 7, 1, 6, 5)) == "2020-07-01 06:05"  # naive: UTC


def test_destination_adds_photo_to_the_stem():
    assert destination_for(Path("D:/r/frame0/render.png")) == Path("D:/r/frame0/render-photo.png")


def test_queue_file_name_is_16_hex_of_sha256_of_both_paths(tmp_path):
    source = tmp_path / "anim" / "frame0" / "render.png"
    template = tmp_path / "prompts" / "convert_autumn.md"
    key = f"{os.path.abspath(source)},{os.path.abspath(template)}"
    expected = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16] + ".md"
    assert queue_file_name(source, template) == expected
    assert len(expected) == 19

    other_frame = tmp_path / "anim" / "frame1" / "render.png"
    other_prompt = tmp_path / "prompts" / "convert_winter.md"
    names = {
        queue_file_name(source, template),
        queue_file_name(other_frame, template),
        queue_file_name(source, other_prompt),
    }
    assert len(names) == 3


def test_enqueue_fills_every_placeholder_and_replaces_the_same_pair(tmp_path):
    template = tmp_path / "convert_summer.md"
    text = (
        "Vstup `{SOURCE_IMAGE}`, výstup `{DESTINATION_IMAGE}`.\r\n"
        "Čas scény je {UTC_TIME} UTC. Po uložení `{DESTINATION_IMAGE}` skonči.\n"
    )
    template.write_bytes(text.encode("utf-8"))
    source = tmp_path / "anim" / "frame0" / "render.png"
    queue = tmp_path / "queue"
    time = datetime(2020, 2, 1, 14, 37, tzinfo=UTC)

    first = enqueue(template, source, time, queue)
    second = enqueue(template, source, time, queue)

    assert first == second
    assert first.name == queue_file_name(source, template)
    destination = source.with_name("render-photo.png")
    assert first.read_bytes().decode("utf-8") == (
        f"Vstup `{source}`, výstup `{destination}`.\r\n"
        f"Čas scény je 2020-02-01 14:37 UTC. Po uložení `{destination}` skonči.\n"
    )
    assert [p.name for p in queue.iterdir()] == [first.name]  # no temp file, no duplicate


# --- what a prompt says of the scene -----------------------------------------------------------

JET = SeenAircraft("Jet", (10, 20, 30, 40), 734.4)
SIZE = (1672, 941)


@pytest.mark.parametrize(
    ("height", "text"),
    [
        (730.5, "730 m"),
        (1719.3, "1719 m"),
        (10.0, "10 m"),
        (9.96, "10 m"),
        (9.94, "9,9 m"),
        (2.74, "2,7 m"),
        (0.04, "0 m"),
        (-0.04, "0 m"),
        (-3.0, None),
        (None, None),
    ],
)
def test_heights(height, text):
    assert format_height(height) == text


def test_the_scene_as_text():
    other = SeenAircraft("Prop", (0, 0, 5, 5))  # its height is not known
    assert scene_text(PromptScene(731.2, SIZE, (JET, other))) == (
        "Kamera je 731 m nad terénem. V obraze o velikosti 1672 × 941 px jsou vidět tato letadla "
        "(souřadnice v pixelech od levého horního rohu):\n\n"
        "- Jet: vlevo 10, nahoře 20, vpravo 30, dole 40, výška 734 m nad terénem\n"
        "- Prop: vlevo 0, nahoře 0, vpravo 5, dole 5\n"
    )
    assert scene_text(PromptScene(-5.0, SIZE, (JET,))).startswith("V obraze o velikosti 1672 × 941")
    assert "je vidět toto letadlo (" in scene_text(PromptScene(None, SIZE, (JET,)))
    assert scene_text(PromptScene(731.2, SIZE)) == "Kamera je 731 m nad terénem."
    assert scene_text(PromptScene(None, SIZE)) == ""


def filled(text, scene):
    return fill_template(text, Path("in.png"), Path("out.png"), NOON, scene)


def test_the_list_is_parted_from_what_follows_with_the_newlines_of_the_template():
    text = "A\r\n\r\n{CAMERA_AND_AIRCRAFT}\r\nB\r\n"
    lines = filled(text, PromptScene(5.0, SIZE, (JET,))).split("\r\n")
    assert lines[:2] == ["A", ""] and lines[3] == "" and lines[4].startswith("- Jet: ")
    assert lines[5:] == ["", "B", ""]
    assert not any("\n" in line for line in lines)
    assert filled(text, PromptScene(5.0, SIZE)) == (
        "A\r\n\r\nKamera je 5,0 m nad terénem.\r\nB\r\n"
    )


def test_every_template_says_the_scene_or_leaves_its_paragraph_out():
    instructions = set()
    for template in PROMPTS_DIR.glob("*/*.md"):
        text = template.read_bytes().decode("utf-8").replace("\r\n", "\n")
        paragraphs = text.split("\n\n")
        (asking,) = (p for p in paragraphs if "{CAMERA_AND_AIRCRAFT}" in p)
        placeholder, instruction = asking.split("\n")
        assert placeholder == "{CAMERA_AND_AIRCRAFT}", template
        instructions.add(instruction)
        paragraphs.remove(asking)
        assert filled(text, PromptScene()) == filled("\n\n".join(paragraphs), PromptScene())
        said = filled(text, PromptScene(731.2, SIZE, (JET,)))
        assert "výška 734 m nad terénem\n\n" + instruction in said and "{" not in said
    assert len(instructions) == 1


def test_enqueue_missing_template_raises(tmp_path):
    with pytest.raises(OSError):
        enqueue(tmp_path / "missing.md", tmp_path / "render.png", NOON, tmp_path / "queue")


def test_photo_layer_is_the_destination_of_render_png():
    assert PHOTO_LAYER == destination_for(Path("render.png")).name == "render-photo.png"


def test_first_source_frame(make_tree):
    root = make_tree(
        {
            "a/frame0/scene.json": "{}",
            "a/frame1/other.png": None,
            "a/frame2/Render.PNG": None,
            "a/frame3/render.png": None,
            "b/frame0/render-photo.png": None,
        }
    )
    # frame0 has no image, so it is no frame: frame2 is the second one
    assert first_source_frame(scan_animation(root / "a")) == 1
    assert first_source_frame(scan_animation(root / "b")) is None


def test_queue_dir_is_to_process_in_the_repository():
    assert QUEUE_DIR == PROJECT_DIR / "prompt_queue" / "to_process"


def test_enqueue_creates_the_nested_queue_folder(tmp_path):
    template = tmp_path / "convert.md"
    template.write_text("{SOURCE_IMAGE}", encoding="utf-8")
    queue = tmp_path / "prompt_queue" / "to_process"
    queued = enqueue(template, tmp_path / "render.png", NOON, queue)
    assert queued.parent == queue
    assert [p.name for p in queue.iterdir()] == [queued.name]


def test_copy_to_frame_writes_the_same_bytes_as_prompt_md(tmp_path):
    frame = tmp_path / "frame0"
    frame.mkdir()
    first = tmp_path / "first.md"
    first.write_bytes("první {x}\r\n".encode())
    second = tmp_path / "second.md"
    second.write_bytes(b"second\n")

    copied = copy_to_frame(first, frame)
    assert copied == frame / "prompt.md"
    assert copied.read_bytes() == first.read_bytes()

    copy_to_frame(second, frame)  # the last one replaces it
    assert copied.read_bytes() == b"second\n"
    assert [p.name for p in frame.iterdir()] == ["prompt.md"]  # no temp file


def test_copy_to_frame_missing_folder_raises(tmp_path):
    queued = tmp_path / "q.md"
    queued.write_bytes(b"x")
    with pytest.raises(OSError):
        copy_to_frame(queued, tmp_path / "missing")


# --- the weather of a template ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "season", "precipitation", "cover", "depth"),
    [
        ("convert_spring", "spring", None, None, None),
        ("convert_summer", "summer", None, None, None),
        ("convert_autumn", "autumn", None, None, None),
        ("convert_spring_light_rain", "spring", "light_rain", None, None),
        ("convert_summer_light_rain", "summer", "light_rain", None, None),
        ("convert_autumn_light_rain", "autumn", "light_rain", None, None),
        ("convert_winter_no_snow", "winter", None, "none", None),
        ("convert_winter_light_rain", "winter", "light_rain", "none", None),
        ("convert_winter_light_snow", "winter", None, "light", (None, 10)),
        ("convert_winter_deep_snow", "winter", None, "deep", (50, None)),
        ("Convert-Winter-Deep-Snow", "winter", None, "deep", (50, None)),
        ("convert", None, None, None, None),
    ],
)
def test_weather_of_a_template(name, season, precipitation, cover, depth):
    expected = CustomWeather(name, season, precipitation, cover, depth and SnowDepth(*depth))
    assert weather_of(Path(f"{name}.md")) == expected


def test_the_weather_of_every_real_template_is_known_and_has_the_depth_of_its_text():
    templates = [
        p for city in AIRPORT_PROMPT_FOLDERS.values() for p in list_prompts(PROMPTS_DIR / city)
    ]
    assert templates
    for template in templates:
        weather = weather_of(template)
        where = f"{template.parent.name}/{template.name}"
        assert weather.season is not None, where
        assert (weather.precipitation is not None) == ("rain" in template.stem), where
        if "snow" in template.stem:
            assert weather.snow_cover is not None, where
        depths = [int(cm) for cm in re.findall(r"(\d+) cm", template.read_text(encoding="utf-8"))]
        assert depths == [cm for cm in weather.snow_depth or () if cm is not None], where


# --- add and withdraw -----------------------------------------------------------------------


@pytest.fixture
def templates(tmp_path):
    """Deep snow and a summer rain."""
    paths = [tmp_path / f"convert_{name}.md" for name in ("winter_deep_snow", "summer_light_rain")]
    for path in paths:
        path.write_text(f"{path.stem} {{SOURCE_IMAGE}}", encoding="utf-8")
    return paths


def image_in(frame):
    frame.mkdir(parents=True)
    return frame / "render.png"


def prompt_in(frame):
    """The name of the template in ``custom_weather.json``."""
    return json.loads((frame / CUSTOM_WEATHER_NAME).read_text(encoding="utf-8"))["prompt"]


def test_every_frame_has_its_own_prompt_and_weather(tmp_path, templates):
    animation, queue = tmp_path / "anim", tmp_path / "queue"
    frames = [animation / "frame0", animation / "frame1"]
    sources = [image_in(frame) for frame in frames]
    for template, source in zip(templates, sources, strict=True):
        added = add_prompt(template, source, NOON, queue)
        assert added.problem == ""
        copy = source.with_name("prompt.md")
        assert copy.read_bytes() == (queue / added.queue_file).read_bytes()
        assert prompt_in(source.parent) == template.stem
    assert {p.name for p in animation.iterdir()} == {CONFIG_NAME, "frame0", "frame1"}

    last = add_prompt(templates[1], sources[0], NOON, queue)  # the last one replaces both files
    assert (frames[0] / "prompt.md").read_bytes() == (queue / last.queue_file).read_bytes()
    assert prompt_in(frames[0]) == templates[1].stem


@pytest.mark.parametrize("name", ["prompt.md", CUSTOM_WEATHER_NAME])
def test_a_file_that_cannot_be_written_is_named_and_the_prompt_stays(tmp_path, templates, name):
    source, queue = image_in(tmp_path / "anim" / "frame0"), tmp_path / "queue"
    source.with_name(name).mkdir()  # a folder in the way
    added = add_prompt(templates[0], source, NOON, queue)
    assert added.problem.startswith(f"cannot write {name} in frame0: ")
    assert [p.name for p in queue.iterdir()] == [added.queue_file]
    assert queued_files(tmp_path / "anim") == [added.queue_file]


def test_withdraw_takes_every_prompt_of_the_animation_out_of_the_queue(tmp_path, templates):
    animation, queue = tmp_path / "anim", tmp_path / "queue"
    frames = [animation / f"frame{number}" for number in range(4)]
    sources = [image_in(frame) for frame in frames]
    names = [
        add_prompt(template, source, NOON, queue).queue_file
        for template, source in (
            (templates[0], sources[0]),
            (templates[1], sources[0]),
            (templates[0], sources[1]),
            (templates[0], sources[2]),
        )
    ]
    (queue / "other.md").write_text("of another animation", encoding="utf-8")
    for name in ("prompt.md", CUSTOM_WEATHER_NAME):
        (frames[3] / name).write_text("not in the log", encoding="utf-8")
    assert prompt_marks(animation)["frame0"] == templates[1].name
    (queue / names[0]).unlink()  # processed meanwhile
    shutil.rmtree(frames[2])

    withdraw(animation, queue)
    assert [p.name for p in queue.iterdir()] == ["other.md"]
    assert list(frames[0].iterdir()) == list(frames[1].iterdir()) == []
    assert {p.name for p in frames[3].iterdir()} == {"prompt.md", CUSTOM_WEATHER_NAME}
    assert prompt_marks(animation) == {} and queued_files(animation) == []
    log = (animation / CONFIG_NAME).read_bytes()
    assert log.count(b"removed_at") == 4

    withdraw(animation, queue)  # nothing is left to do
    assert (animation / CONFIG_NAME).read_bytes() == log


def test_withdraw_never_leaves_the_animation_folder(tmp_path):
    animation = tmp_path / "anim"
    animation.mkdir()
    records = [{"queue_file": "a.md", "frame": name} for name in ("..", ".", "", "../other")]
    (animation / CONFIG_NAME).write_text(json.dumps({"prompts": records}), encoding="utf-8")
    kept = [folder / "prompt.md" for folder in (tmp_path, animation, tmp_path / "other")]
    for path in kept:
        path.parent.mkdir(exist_ok=True)
        path.write_text("keep", encoding="utf-8")
    withdraw(animation, tmp_path / "queue")
    assert all(path.exists() for path in kept)


def test_withdraw_never_leaves_the_queue_folder(tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text("keep", encoding="utf-8")
    (tmp_path / CONFIG_NAME).write_text(
        '{"prompts": [{"queue_file": "../outside.md"}, {"queue_file": 1}, 2]}', encoding="utf-8"
    )
    withdraw(tmp_path, tmp_path / "queue")
    assert outside.exists()


def test_pick_season_prompt_says_the_season_also_without_a_template():
    winter = Path("convert_winter.md")
    rng = random.Random(1)
    assert pick_season_prompt("a-EGLL-x", datetime(2020, 1, 1), [winter], rng) == (winter, "winter")
    assert pick_season_prompt("a-FACT-x", datetime(2020, 1, 1), [winter], rng) == (None, "summer")


def test_the_prompts_that_wait_or_are_being_processed(tmp_path):
    queue = tmp_path / "prompt_queue" / "to_process"
    assert waiting_prompts(queue) == frozenset()
    for path in ("to_process/a.md", "in_progress/20261230-1/b.md", "processed/c.md"):
        (queue.parent / path).parent.mkdir(parents=True, exist_ok=True)
        (queue.parent / path).write_text("x", encoding="utf-8")
    (queue / "a.log").write_text("x", encoding="utf-8")
    assert waiting_prompts(queue) == {"a.md", "b.md"}


def test_why_there_is_no_source(make_tree):
    root = make_tree({"a/f0/x.png": {}, "b/f0/x.png": {}})
    assert why_no_source(scan_animation(root / "a").frames) == "no render.png"
    (root / "b" / "f0" / "render.jxl").write_bytes(b"x")
    frames = scan_animation(root / "b").frames
    assert why_no_source(frames) == "no render.png, the animation is compressed"
    assert first_source_frame(scan_animation(root / "b")) is None

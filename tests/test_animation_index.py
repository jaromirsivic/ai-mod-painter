from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from ai_mod_painter.core import animation_index
from ai_mod_painter.core.animation_filter import AnimationFacts
from ai_mod_painter.core.animation_index import load_facts, save_facts, update_facts
from ai_mod_painter.core.keypoints import KeypointLibrary
from ai_mod_painter.core.library import frames_with_images, scan_animation
from ai_mod_painter.core.prompt_queue import airport_and_flight
from ai_mod_painter.core.tags import toggle_tag
from tests.scenes import NAME, flight_scene, write_jet


@pytest.fixture
def library(tmp_path):
    return KeypointLibrary(write_jet(tmp_path / "models"))


def facts_of(root, library=None, facts=None):
    facts = {} if facts is None else facts
    assert update_facts(sorted(root.iterdir()), facts, library)
    return facts


@pytest.mark.parametrize(
    ("name", "found"),
    [
        (NAME, ("EGLL", "approach")),
        ("2026-12-23-15-38-31-KJFK-touch-and-go", ("KJFK", "touch-and-go")),
        ("LKPR", ("LKPR", None)),
        ("anim_LOWI flyby", ("LOWI", "flyby")),
        ("anim1", (None, None)),
        ("ABCDE-approach", (None, None)),
    ],
)
def test_the_name_gives_the_airport_and_the_flight(name, found):
    assert airport_and_flight(name) == found


def test_frames_with_images_are_those_of_the_scan(make_tree):
    root = make_tree(
        {
            "a/frame10/x.png": None,
            "a/frame2/x.JPG": None,
            "a/frame1/scene.json": "{}",
            "a/frame3/x.png/": None,
            "a/ai-mod-config.json": "{}",
        }
    )
    names = [frame.name for frame in scan_animation(root / "a").frames]
    assert frames_with_images(root / "a") == names == ["frame2", "frame10"]


def test_the_first_frame_with_an_image_gives_the_facts(make_tree, library):
    root = make_tree(
        {
            f"{NAME}/frame0/scene.json": flight_scene(("Other", 0, 50)),
            f"{NAME}/frame5/render.png": None,
            f"{NAME}/frame5/scene.json": flight_scene(("Far", 0, 40), ("Near", 0, 10), main=1),
        }
    )
    path = root / NAME
    toggle_tag(path / "frame5", 3)
    toggle_tag(path / "frame5", 8)
    (facts,) = facts_of(root, library).values()
    assert (facts.airport, facts.flight, facts.frames) == ("EGLL", "approach", ("frame5",))
    assert facts.aircraft == ("Far", "Near") and facts.main == "Near" and facts.tags == {3, 8}
    assert facts.time == datetime(2020, 2, 10, 9, 30, tzinfo=timezone(timedelta(hours=1)))
    # 2 m x 1 m at 10 m, an image of 400 x 200: see PROJECTION
    assert facts.measured and facts.size == (26, 12)


def test_the_size_is_what_the_image_shows_of_the_main_aircraft(make_tree, library):
    half = 10 / 0.6624  # the middle of the aircraft on the right edge
    root = make_tree(
        {
            "in/f/a.png": None,
            "in/f/scene.json": flight_scene(("T", half, 10)),
            "out/f/a.png": None,
            "out/f/scene.json": flight_scene(("T", 100, 10)),
            "two/f/a.png": None,
            "two/f/scene.json": flight_scene(("T", 0, 10), ("U", 0, 10), main=None),
        }
    )
    facts = {path.name: known for path, known in facts_of(root, library).items()}
    assert facts["in"].size == (13, 12)
    assert facts["out"].size is None and facts["out"].measured
    assert facts["two"].size is None and facts["two"].main is None  # it does not say which


@pytest.mark.parametrize("scene", [None, "no json", "[]", "{}", '{"aircraft": 5}'])
def test_an_animation_without_a_usable_scene_keeps_its_name(make_tree, library, scene):
    spec = {f"{NAME}/f/a.png": None}
    if scene is not None:
        spec[f"{NAME}/f/scene.json"] = scene
    root = make_tree(spec)
    toggle_tag(root / NAME / "f", 1)
    (facts,) = facts_of(root, library).values()
    assert facts == AnimationFacts(
        airport="EGLL", flight="approach", frames=("f",), tags=frozenset({1})
    )


def test_a_folder_without_images_and_a_missing_one(make_tree, tmp_path):
    root = make_tree({"a/f/scene.json": flight_scene(("T", 0, 10))})
    facts = {}
    assert update_facts([root / "a", root / "gone"], facts)
    assert set(facts.values()) == {AnimationFacts()}


def test_only_a_changed_scene_is_read_again_but_the_tags_every_time(
    make_tree, library, monkeypatch
):
    root = make_tree({f"a{i}/f/a.png": None for i in range(3)})
    for i in range(3):
        make_tree({f"a{i}/f/scene.json": flight_scene((f"T{i}", 0, 10))})
    facts = facts_of(root, library)
    read, real = [], animation_index._read
    monkeypatch.setattr(animation_index, "_read", lambda p: read.append(p.name) or real(p))
    scene = root / "a1/f/scene.json"
    scene.write_text(flight_scene(("New", 0, 20)), encoding="utf-8")
    os.utime(scene, ns=(1, 1))
    toggle_tag(root / "a2/f", 2)
    facts_of(root, library, facts)
    assert read == ["a1"]
    assert facts[root / "a1"].main == "New" and facts[root / "a1"].size == (13, 6)
    assert facts[root / "a2"].main == "T2" and facts[root / "a2"].tags == {2}


def test_a_cancelled_reading_keeps_what_it_has(make_tree, monkeypatch):
    monkeypatch.setattr(animation_index, "CHUNK", 2)
    root = make_tree({f"a{i}/f/a.png": None for i in range(5)})
    facts, reports = {}, []
    paths = sorted(root.iterdir())
    assert not update_facts(paths, facts, None, reports.append, lambda: len(reports) == 2)
    assert reports == [2, 4] and list(facts) == paths[:4]
    assert update_facts(paths, facts, None, reports.append) and len(facts) == 5


def test_the_facts_are_kept_in_a_file(make_tree, library, tmp_path):
    root = make_tree(
        {
            f"{NAME}/f/a.png": None,
            f"{NAME}/f/scene.json": flight_scene(("T", 0, 10)),
            "bare/f/a.png": None,
        }
    )
    toggle_tag(root / NAME / "f", 2)
    facts, cache = facts_of(root, library), tmp_path / "cache"
    assert load_facts(cache, root, "m") == {}
    save_facts(cache, root, "m", facts)
    (known,) = load_facts(cache, root, "m").items()
    assert known[0] == root / NAME
    assert known[1].size == (26, 12) and not known[1].tags  # tags are not kept
    assert facts_of(root, library, dict([known])) == facts
    (other,) = load_facts(cache, root, "other models").values()
    assert not other.measured and other.size is None and other.main == "T"
    assert load_facts(cache, tmp_path, "m") == {}  # another root

    (file,) = cache.iterdir()
    good = json.loads(file.read_text(encoding="utf-8"))
    for bad in ("", "[]", "{}", json.dumps(good | {"facts": {"a": [1]}})):
        file.write_text(bad, encoding="utf-8")
        assert load_facts(cache, root, "m") == {}


def test_the_state_of_the_models_follows_their_files(library):
    before = library.state()
    assert before == KeypointLibrary(library.models_dir).state()
    os.utime(library.models_dir / "jet" / "keypoints-simple.json", ns=(1, 1))
    assert library.state() != before
    assert KeypointLibrary(library.models_dir / "missing").state()

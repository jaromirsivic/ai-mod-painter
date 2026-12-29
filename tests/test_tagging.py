from __future__ import annotations

import json

import pytest

from ai_mod_painter import tagging
from ai_mod_painter.core.animation_filter import AnimationFilter, dump_filter, dump_saved
from ai_mod_painter.core.tags import read_tags, toggle_tag
from ai_mod_painter.tagging import Source, TaggingError, apply, list_filters, prepare
from tests.scenes import flight_scene, write_jet

SIZE = {"size": (400, 200)}
JETS = AnimationFilter(main=frozenset({"Jet"}))
ONE, TWO, TAGGED, OTHER, NO_PHOTO = "anim1", "anim2", "anim3", "anim4", "anim5"


@pytest.fixture
def root(make_tree):
    spec = {}
    for name in (ONE, TWO, TAGGED, OTHER, NO_PHOTO):
        for image in ("render.png", "Render-Photo.png", "render_aircraft.png"):
            spec[f"{name}/frame20/{image}"] = SIZE
        spec[f"{name}/frame20/scene.json"] = flight_scene(("Jet", 0, 10))
    del spec[f"{NO_PHOTO}/frame20/Render-Photo.png"]
    spec[f"{OTHER}/frame20/scene.json"] = flight_scene(("Glider", 0, 10))
    # The third one lies beside the image.
    spec[f"{TWO}/frame20/scene.json"] = flight_scene(
        ("Jet", 0, 10), ("Far", 4, 20), ("Off", 90, 10)
    )
    root = make_tree(spec)
    toggle_tag(root / TAGGED / "frame20", 2)
    toggle_tag(root / TWO / "frame20", 7)
    return root


@pytest.fixture
def source(root, tmp_path):
    return Source(root, write_jet(tmp_path / "models"), {"jets": JETS}, JETS)


@pytest.fixture
def out(tmp_path):
    return tmp_path / "run"


def frame(root, name):
    return root / name / "frame20"


def write_results(out, *entries, name="batch-01"):
    path = out / f"{name}.result.json"
    path.write_text(json.dumps(entries), encoding="utf-8")


def result(name, *grades, sure=True, unreal=False):
    return {
        "id": f"{name}/frame20",
        "grades": list(grades),
        "sure": sure,
        "unreal": unreal,
        "reason": "důvod",
    }


def test_the_filters_say_how_many_images_have_no_grade(source):
    (found,) = list_filters(source)
    assert found == {
        "name": "jets",
        "in_use": True,
        "animations": 4,
        "images": 4,
        "ungraded": 3,
    }


def test_the_app_settings_give_the_source(settings, root, tmp_path):
    with pytest.raises(TaggingError, match="no folder with animations"):
        Source.from_settings(settings)
    settings.setValue("root", str(root))
    settings.setValue("saved_filters", dump_saved({"jets": JETS}))
    settings.setValue("filter", dump_filter(JETS))
    source = Source.from_settings(settings)
    assert (source.root, source.saved, source.current) == (root, {"jets": JETS}, JETS)
    with pytest.raises(TaggingError, match="aircraft models"):
        source.library()
    settings.setValue("models_folder", str(write_jet(tmp_path / "models")))
    assert Source.from_settings(settings).models == tmp_path / "models"


def test_prepare_takes_the_images_without_a_grade(source, out):
    report = prepare(source, "jets", out)
    assert report["images"] == 2 and len(report["batches"]) == 1
    assert report["skipped"] == [{"id": f"{NO_PHOTO}/frame20", "skipped": "no render-photo.png"}]
    one, two = json.loads((out / "batch-01.json").read_text(encoding="utf-8"))
    assert [one["id"], two["id"]] == [f"{ONE}/frame20", f"{TWO}/frame20"]
    assert [a["type"] for a in one["aircraft"]] == ["Jet"]
    assert [a["type"] for a in two["aircraft"]] == ["Jet", "Far"]
    assert one["aircraft"][0]["inside"] == 100 and one["aircraft"][0]["seen"] == 26
    pictures = [a["picture"] for a in one["aircraft"] + two["aircraft"]]
    assert len(set(pictures)) == 3
    assert sorted(pictures) == sorted(str(path) for path in (out / "pictures").iterdir())


def test_prepare_shares_the_images_out(source, out, monkeypatch):
    monkeypatch.setattr(tagging, "BATCH_SIZE", 1)
    assert len(prepare(source, "jets", out)["batches"]) == 2


def test_prepare_needs_a_known_filter_and_an_empty_folder(source, out):
    with pytest.raises(TaggingError, match="jets"):
        prepare(source, "other", out)
    assert not out.exists()
    prepare(source, "jets", out)
    with pytest.raises(TaggingError, match="not empty"):
        prepare(source, "jets", out)


def test_apply_gives_the_worst_grade_and_keeps_other_tags(source, root, out):
    prepare(source, "jets", out)
    write_results(out, result(ONE, 1), result(TWO, 1, 3))
    report = apply(out)
    assert report["written"] == 2 and report["grades"] == {1: 1, 3: 1}
    assert not report["missing"] and not report["problems"]
    assert read_tags(frame(root, ONE)) == {1} and read_tags(frame(root, TWO)) == {3, 7}
    assert read_tags(frame(root, TAGGED)) == {2} and not read_tags(frame(root, NO_PHOTO))


def test_an_aircraft_that_cannot_be_seen_does_not_count(source, root, out):
    prepare(source, "jets", out)
    write_results(out, result(ONE, None), result(TWO, 2, None))
    report = apply(out)
    assert read_tags(frame(root, TWO)) == {2, 7} and not read_tags(frame(root, ONE))
    assert report["missing"] == [f"{ONE}/frame20"] and len(report["problems"]) == 1


def test_an_unsure_grade_also_gets_the_tag_4(source, root, out):
    prepare(source, "jets", out)
    write_results(out, result(ONE, 1), result(TWO, 1, 2, sure=False))
    report = apply(out)
    assert report["written"] == 2 and report["unsure"] == 1
    assert read_tags(frame(root, ONE)) == {1} and read_tags(frame(root, TWO)) == {2, 4, 7}


def test_an_unreal_photo_also_gets_the_tag_5(source, root, out):
    prepare(source, "jets", out)
    write_results(out, result(ONE, 1, unreal=True), result(TWO, 1, 3, sure=False, unreal=True))
    report = apply(out)
    assert report["unreal"] == 2 and report["unsure"] == 1
    assert read_tags(frame(root, ONE)) == {1, 5} and read_tags(frame(root, TWO)) == {3, 4, 5, 7}


def test_apply_again_changes_nothing_and_keeps_the_log(source, root, out):
    prepare(source, "jets", out)
    write_results(out, result(ONE, 1))
    report = apply(out)
    assert report["missing"] == [f"{TWO}/frame20"]
    write_results(out, result(ONE, 3), result(TWO, 2, 2))
    report = apply(out)
    assert report["written"] == 1 and report["already_graded"] == [f"{ONE}/frame20"]
    assert read_tags(frame(root, ONE)) == {1}
    log = json.loads((out / "applied.json").read_text(encoding="utf-8"))
    assert [(entry["id"], entry["grade"]) for entry in log] == [
        (f"{ONE}/frame20", 1),
        (f"{TWO}/frame20", 2),
    ]


def test_a_grade_the_user_gave_meanwhile_stays(source, root, out):
    prepare(source, "jets", out)
    toggle_tag(frame(root, ONE), 2)
    write_results(out, result(ONE, 1))
    assert apply(out)["written"] == 0 and read_tags(frame(root, ONE)) == {2}


@pytest.mark.parametrize(
    "bad",
    [
        result(ONE, 4),
        result(ONE, True),
        result(ONE, 1, sure=None),
        result(ONE, 1, sure="false"),
        result(ONE, 1, unreal=None),
        result(ONE, "1"),
        result(ONE),
        result(ONE, 1, 1),
        result(TAGGED, 1),
        {"id": f"{ONE}/frame20", "grades": 1},
        {"grades": [1]},
        "odd",
    ],
)
def test_a_bad_result_writes_nothing(source, root, out, bad):
    prepare(source, "jets", out)
    write_results(out, bad)
    report = apply(out)
    assert report["written"] == 0 and len(report["problems"]) == 1
    assert not read_tags(frame(root, ONE)) and read_tags(frame(root, TAGGED)) == {2}


def test_two_results_of_one_image_and_a_broken_file_are_said(source, root, out):
    prepare(source, "jets", out)
    write_results(out, result(ONE, 1))
    write_results(out, result(ONE, 2), name="batch-02")
    (out / "batch-03.result.json").write_text("[{", encoding="utf-8")
    report = apply(out)
    assert report["written"] == 0 and len(report["problems"]) == 2
    assert not read_tags(frame(root, ONE))


def test_a_check_compares_and_writes_nothing(source, root, out):
    prepare(source, "jets", out, check=True)
    batch = (out / "batch-01.json").read_text(encoding="utf-8")
    (entry,) = json.loads(batch)
    assert entry["id"] == f"{TAGGED}/frame20" and "grade" not in batch
    write_results(out, result(TAGGED, 1))
    report = apply(out)
    assert (report["compared"], report["same"]) == (1, 0)
    assert (report["differences"][0]["user"], report["differences"][0]["agent"]) == (2, 1)
    assert read_tags(frame(root, TAGGED)) == {2} and not (out / "applied.json").exists()


def test_a_check_leaves_the_examples_out(source, out, tmp_path, monkeypatch):
    examples = tmp_path / "examples"
    examples.mkdir()
    (examples / f"2_{TAGGED}.jpg").touch()
    monkeypatch.setattr(tagging, "EXAMPLES_DIR", examples)
    assert prepare(source, "jets", out, check=True)["images"] == 0


def test_an_error_is_printed_as_json(capsys, tmp_path):
    assert tagging.main(["apply", "--out", str(tmp_path)]) == 1
    assert "not a folder made by prepare" in json.loads(capsys.readouterr().out)["error"]

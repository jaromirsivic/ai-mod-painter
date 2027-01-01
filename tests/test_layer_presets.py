from __future__ import annotations

from pathlib import Path

from ai_mod_painter.core.layer_presets import (
    COMPRESSED,
    CYCLE,
    DEPTH_LAYER,
    PHOTO_LAYER,
    RENDER_LAYER,
    SMALL_DEPTH_LAYER,
    aircraft_files,
    cycle_layers,
    cycle_phase,
    default_preset,
    image_key,
    image_of,
    is_compressed,
    is_depth,
    keep_states,
    next_cycle_phase,
    only_layer,
    pictures_of,
    with_flags_of,
)
from ai_mod_painter.core.layer_state import LayerState
from ai_mod_painter.core.library import Frame, Layer, layer_key


def layers(*names: str) -> list[Layer]:
    """Layers in the library's default order (bottom first)."""
    return [Layer(key=layer_key(n), name=n, frame_count=1) for n in names]


def flags(states: list[LayerState]) -> list[tuple[str, bool, bool]]:
    return [(s.key, s.visible, s.red) for s in states]


def test_scene_at_the_bottom_render_above_aircraft_masked():
    states = default_preset(
        layers("aircraft_aircraft-09_sun.png", "render.png", "extra.png", "render_scene.png")
    )
    assert flags(states) == [
        ("render_scene.png", False, False),
        ("render.png", True, False),
        ("aircraft_aircraft-09_sun.png", False, True),
        ("extra.png", True, False),
    ]


def test_render_at_the_bottom_without_a_scene_and_names_keep_their_case():
    states = default_preset(layers("Render_AIRCRAFT.png", "Render.PNG"))
    assert flags(states) == [
        ("render.png", True, False),
        ("render_aircraft.png", False, True),
    ]
    assert [s.name for s in states] == ["Render.PNG", "Render_AIRCRAFT.png"]


def test_photo_right_above_render_and_visible():
    states = default_preset(
        layers(
            "aircraft_aircraft-01_sun.png",
            "render-photo.png",
            "render.png",
            "render_aircraft.png",
            "extra.png",
            "render_scene.png",
        )
    )
    assert flags(states) == [
        ("render_scene.png", False, False),
        ("render.png", True, False),
        ("render-photo.png", True, False),
        ("aircraft_aircraft-01_sun.png", False, True),
        ("render_aircraft.png", False, True),
        ("extra.png", True, False),
    ]


def test_photo_without_render_sits_above_the_scene_and_keeps_its_case():
    states = default_preset(layers("extra.png", "Render-Photo.PNG", "render_scene.png"))
    assert flags(states) == [
        ("render_scene.png", False, False),
        ("render-photo.png", True, False),
        ("extra.png", True, False),
    ]
    assert states[1].name == "Render-Photo.PNG"


def test_photo_alone_goes_to_the_bottom():
    states = default_preset(layers("extra.png", "render-photo.png"))
    assert [s.key for s in states] == ["render-photo.png", "extra.png"]


def test_a_new_photo_layer_lands_right_above_render_in_a_kept_setup():
    preset = default_preset(layers("render.png", "render-photo.png", "render_aircraft.png"))
    current = [LayerState("render.png", "render.png"), LayerState("render_aircraft.png", "x")]
    assert [s.key for s in keep_states(current, preset)] == [
        "render.png",
        "render-photo.png",
        "render_aircraft.png",
    ]


def test_z_png_layers_go_below_the_scene_hidden():
    states = default_preset(
        layers(
            "render.png",
            "depth.z.png",
            "extra.png",
            "Render_Aircraft.Z.PNG",
            "render_scene.png",
            "notz.png",
        )
    )
    assert flags(states) == [
        ("depth.z.png", False, False),
        ("render_aircraft.z.png", False, False),  # hidden, not a red mask
        ("render_scene.png", False, False),
        ("render.png", True, False),
        ("extra.png", True, False),
        ("notz.png", True, False),
    ]
    assert states[1].name == "Render_Aircraft.Z.PNG"


def test_the_small_depth_image_goes_to_the_bottom_hidden():
    states = default_preset(layers("render.jxl", "render.z.jxl", "Z.jxl", "jazz.jxl"))
    assert flags(states) == [
        ("render.z.jxl", False, False),
        ("z.jxl", False, False),
        ("render.jxl", True, False),
        ("jazz.jxl", True, False),
    ]
    assert is_depth("z.jxl") and is_depth("a.z.png") and not is_depth("jazz.jxl")


def test_the_distances_come_from_the_largest_depth_image_and_their_size_from_the_photo():
    def frame(*names):
        return Frame("f", Path("f"), {name: Path("f") / name for name in names})

    names = [DEPTH_LAYER, COMPRESSED[DEPTH_LAYER], SMALL_DEPTH_LAYER]
    while names:
        assert image_of(frame(*names), DEPTH_LAYER) == Path("f") / names.pop(0)
    assert image_of(frame("z.jxl"), PHOTO_LAYER) is None
    assert pictures_of(frame("render.jxl", "render-photo.png", "z.jxl")) == [
        Path("f/render-photo.png"),
        Path("f/render.jxl"),
    ]
    assert pictures_of(frame("a.png", "z.jxl")) == []


def test_z_png_layers_without_a_scene_go_to_the_bottom():
    states = default_preset(layers("top.png", "a.z.png"))
    assert flags(states) == [("a.z.png", False, False), ("top.png", True, False)]


def test_tree_without_the_names_keeps_the_generic_order():
    states = default_preset(layers("base.png", "top.png"))
    assert flags(states) == [("base.png", True, False), ("top.png", True, False)]


def test_keep_states_keeps_the_setup_drops_gone_layers_and_places_new_ones():
    current = [
        LayerState("b", "b", visible=False),
        LayerState("a", "a", red=True),
        LayerState("gone", "gone"),
    ]
    preset = [LayerState("a", "a"), LayerState("new", "new", visible=False), LayerState("b", "b")]
    assert flags(keep_states(current, preset)) == [
        ("b", False, False),
        ("a", True, True),
        ("new", False, False),  # above "a", the layer below it in the preset
    ]


def test_keep_states_puts_a_new_lowest_layer_at_the_bottom():
    preset = [LayerState("new", "new"), LayerState("a", "a")]
    assert [s.key for s in keep_states([LayerState("a", "a")], preset)] == ["new", "a"]


def frame_of(*names: str) -> Frame:
    return Frame("frame0", Path("frame0"), {layer_key(n): Path("frame0", n) for n in names})


def test_aircraft_files_are_the_images_of_single_aircraft_by_number():
    frame = frame_of(
        "render.png",
        "render.z.png",
        "render_aircraft.png",
        "render_aircraft.z.png",
        "aircraft_aircraft-15_sun.png",
        "aircraft_aircraft-15_sun.z.png",
        "Aircraft_AIRCRAFT-02_Sun.PNG",
        "aircraft_aircraft-9_sun.png",
        "aircraft_aircraft-7_sun.jpg",  # JPG has no alpha
        "aircraft-x.png",
    )
    files = aircraft_files(frame)
    assert [(f.id, f.image.name) for f in files] == [
        ("aircraft-02", "Aircraft_AIRCRAFT-02_Sun.PNG"),
        ("aircraft-9", "aircraft_aircraft-9_sun.png"),
        ("aircraft-15", "aircraft_aircraft-15_sun.png"),
    ]


def test_a_frame_without_single_aircraft_has_no_aircraft_files():
    assert aircraft_files(frame_of("a.png", "render_aircraft.png")) == []


def frame_with(*names: str) -> Frame:
    return Frame("frame0", Path("frame0"), {layer_key(n): Path("frame0") / n for n in names})


def test_cycle_shows_the_render_and_the_photo_without_and_then_with_keypoints():
    assert [(phase.layer, phase.keypoints) for phase in CYCLE] == [
        (RENDER_LAYER, False),
        (PHOTO_LAYER, False),
        (PHOTO_LAYER, True),
        (RENDER_LAYER, True),
    ]
    frame = frame_with("render.png", "render-photo.png", "render_scene.png")
    assert cycle_layers(frame) == [RENDER_LAYER, PHOTO_LAYER]
    assert [cycle_phase(frame, i) for i in range(4)] == [0, 1, 2, 3]
    assert [next_cycle_phase(frame, i) for i in range(4)] == [1, 2, 3, 0]


def test_cycle_leaves_out_the_phases_whose_image_is_missing():
    render, photo = frame_with("render.png"), frame_with("Render-Photo.PNG")
    assert cycle_layers(render) == [RENDER_LAYER] and cycle_layers(photo) == [PHOTO_LAYER]
    assert [cycle_phase(render, i) for i in range(4)] == [0, 0, 3, 3]
    assert (next_cycle_phase(render, 0), next_cycle_phase(render, 3)) == (3, 0)
    assert [cycle_phase(photo, i) for i in range(4)] == [1, 1, 2, 2]
    assert (next_cycle_phase(photo, 1), next_cycle_phase(photo, 2)) == (2, 1)
    other = frame_with("a.png")
    assert cycle_layers(other) == [] and cycle_phase(other, 2) is None
    assert next_cycle_phase(other, 2) == 2


def test_the_flags_change_without_the_order():
    states = [
        LayerState("a.png", "a.png", visible=False, red=True),
        LayerState("render.png", "render.png", visible=False, red=True),
    ]
    assert flags(only_layer(states, RENDER_LAYER)) == [
        ("a.png", False, True),
        ("render.png", True, False),
    ]
    preset = [LayerState("render.png", "render.png"), LayerState("a.png", "a.png", red=True)]
    assert flags(with_flags_of(states, preset)) == [
        ("a.png", True, True),
        ("render.png", True, False),
    ]


def test_the_four_images_of_a_compressed_frame():
    states = default_preset(layers("mask.jxl", "render-photo.jxl", "render.jxl", "render.z.jxl"))
    assert flags(states) == [
        ("render.z.jxl", False, False),
        ("render.jxl", True, False),
        ("render-photo.jxl", True, False),
        ("mask.jxl", False, False),
    ]


def test_a_compressed_image_counts_as_the_png_one():
    png = frame_with("Render.png", "render-photo.png", "render.z.png")
    jxl = frame_with("render.jxl", "render-photo.jxl", "render.z.jxl", "mask.jxl")
    for layer, compressed in COMPRESSED.items():
        assert image_key(png, layer) == layer and image_key(jxl, layer) == compressed
    assert image_of(png, RENDER_LAYER) == Path("frame0/Render.png")
    assert image_of(jxl, DEPTH_LAYER) == Path("frame0/render.z.jxl")
    assert image_of(frame_with("x.png"), RENDER_LAYER) is None
    assert is_compressed(jxl) and not is_compressed(png) and not is_compressed(frame_with("x.png"))
    both = frame_with("render.png", "render.jxl")  # of an interrupted compression
    assert image_key(both, RENDER_LAYER) == RENDER_LAYER and not is_compressed(both)


def test_cycle_goes_through_the_compressed_images():
    frame = frame_with("render.jxl", "render-photo.jxl", "render.z.jxl", "mask.jxl")
    assert cycle_layers(frame) == ["render.jxl", "render-photo.jxl"]
    assert [cycle_phase(frame, number) for number in range(len(CYCLE))] == [0, 1, 2, 3]
    assert next_cycle_phase(frame, 0) == 1

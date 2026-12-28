from __future__ import annotations

import pytest

from ai_mod_painter.core.custom_keypoints import MAX_CUSTOM, CustomKeypoints, without_custom


def add(custom, model="jet", r=0.0):
    return custom.add(model, 1.0, 2.0, 3.0, r, True).name


def test_every_model_counts_its_own_points():
    custom = CustomKeypoints()
    assert [add(custom), add(custom), add(custom, "prop", r=1.0)] == [
        "Custom 01",
        "Custom 02",
        "Custom 01",
    ]
    assert [p.name for p in custom.points("jet")] == ["Custom 01", "Custom 02"]
    assert custom.points("glider") == ()
    assert custom.names() == ["Custom 01", "Custom 02"] and custom.spheres() == {"Custom 01"}


def test_a_removed_number_comes_again_only_after_the_last_one():
    custom = CustomKeypoints()
    add(custom), add(custom)
    custom.remove("jet", "Custom 02")
    assert add(custom) == "Custom 03"
    for _ in range(4, MAX_CUSTOM + 1):
        add(custom)
    assert add(custom) == "Custom 02"


def test_a_model_takes_99_and_the_others_still_have_room():
    custom = CustomKeypoints()
    names = [add(custom) for _ in range(MAX_CUSTOM)]
    assert names[-1] == "Custom 99" and custom.is_full("jet")
    with pytest.raises(ValueError):
        add(custom)
    assert not custom.is_full("prop") and add(custom, "prop") == "Custom 01"


def test_values_change_but_a_point_does_not_become_a_sphere():
    custom = CustomKeypoints()
    add(custom), add(custom, r=1.0)
    custom.change("jet", "Custom 01", x=-4.5)
    custom.change("jet", "Custom 02", r=2.5)
    point, sphere = custom.points("jet")
    assert (point.x, point.y, point.r) == (-4.5, 2.0, 0.0) and sphere.r == 2.5
    for name, r in (("Custom 01", 1.0), ("Custom 02", 0.0)):
        with pytest.raises(ValueError):
            custom.change("jet", name, r=r)


def test_only_custom_names_are_left_out():
    assert without_custom({"Custom 07", "NOSE", "Custom 7", "My Custom 07"}) == {
        "NOSE",
        "Custom 7",
        "My Custom 07",
    }

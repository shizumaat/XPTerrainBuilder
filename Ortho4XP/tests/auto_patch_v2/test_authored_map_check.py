"""``tools/authored_map_check``: each check names the fault it was written for, in small."""
from __future__ import annotations

import numpy as np
import pytest
import shapely

from tools import authored_map_check as C


def _face(role, ref, x0, y0, x1, y1):
    return role, ref, tuple(shapely.box(x0, y0, x1, y1).exterior.coords)[:-1], ()


APRON = _face("apron", "pav1", 0.0, 0.0, 100.0, 50.0)
PAD = _face("object_pad", "object_floor:ag1.9", 0.0, 50.0, 100.0, 80.0)


def _changes(new, control):
    return C.contact_changes(*(C.contacts(C.plan_of(q, {"apron"}, his=True),
                                          C.plan_of(q, {"apron"})) for q in (new, control)))


def test_a_point_asked_for_two_levels_is_named():
    """KPHX 33.434791,-111.992609: a trench floor and the end of a bridge had one point."""
    def at(z):
        return lambda xy: np.full(len(xy), z)
    floor, deck = shapely.box(0.0, 0.0, 4.0, 4.0), shapely.box(4.1, 1.0, 9.0, 3.0)
    faces = [("floor", "his", floor, at(338.9)), ("deck", "his", deck, at(344.6))]
    got = C.asked_twice(faces, [], 0.5, 0.7, lambda *_k: 0.5)
    assert {r["xy"] for r in got if r["off"] == 0.0} == {(4.0, 1.0), (4.0, 3.0)}
    assert got[0]["apart"] == 5.7 and got[0]["faces"] == ["deck 344.60", "floor 338.90"]
    strip = shapely.box(3.5, 0.0, 4.0, 4.0)
    faces[0] = ("floor", "his", floor.difference(strip), at(338.9))
    assert C.asked_twice(faces, [strip], 0.5, 0.7, lambda *_k: 0.5) == []


def test_one_point_of_the_control_excuses_one():
    """KPHX 33.436157,-111.992609: a new point 0.6 m from an old one was passed over."""
    old, near = dict(xy=(0.0, 0.0)), dict(xy=(0.6, 0.0))
    assert C.new_rows([old, near], [old], 1.0) == [near]
    assert C.new_rows([old], [old], 1.0) == [] and C.new_rows([old], [], 1.0) == [old]


def test_airside_ground_gained_is_named_by_place():
    """KPHX 33.436173,-111.992761: 44.1 m2 more apron where a strip was taken away."""
    wider = _face("apron", "pav9", 0.0, 0.0, 102.0, 50.0)
    got = C.plan_changes(*(C.plan_of([q], {"apron"}) for q in (wider, APRON)))
    assert got["lost"] == [] and [round(m) for m, _p in got["gained"]] == [100]


def test_a_lost_contact_is_named_and_a_new_number_is_not():
    """KPHX 33.436271,-111.998309: a strip along the apron's edge took the pad off it."""
    same = ("object_pad", "object_floor:ag1.77", *PAD[2:])
    assert _changes([APRON, same], [APRON, PAD]) == {"lost": [], "new": []}
    short = _face("object_pad", "object_floor:ag1.9", 40.0, 50.0, 100.0, 80.0)
    strip = _face("object_pad", "object_floor:ag1.9", 0.0, 50.6, 40.0, 80.0)
    got = _changes([APRON, short, strip], [APRON, PAD])
    assert [m for m, _a, _p in got["lost"]] == pytest.approx([40.0], abs=0.6)


def test_a_cell_far_from_the_change_is_named():
    other = _face("junction", "pav2", 300.0, 0.0, 340.0, 40.0)
    halves = [_face("junction", f"pav2#{k}", x, 0.0, x + 20.0, 40.0)
              for k, x in enumerate((300.0, 320.0))]
    near = _face("apron", "pav1", 0.0, 0.0, 90.0, 50.0)
    got = C.far_cells([near, *halves], [APRON, other], [(50.0, 25.0)])
    assert {q[1] for q in got} == {"junction"} and len(got) == 3
    more = ("apron", "pav1", ((0.0, 0.0), (50.0, 0.0), *APRON[2]), ())
    assert C.far_cells([more], [APRON], [(900.0, 0.0)]) == []


def test_a_row_across_a_wall_is_named():
    xy = np.array([(0.0, 5.0), (0.0, -5.0), (0.0, 0.0), (20.0, -5.0), (20.0, 5.0)])
    wall = shapely.LineString([(-10.0, 0.0), (10.0, 0.0)])
    assert C.rows_across([(0, 1), (0, 2), (2, 1), (3, 4)], xy, [wall]) == [0]

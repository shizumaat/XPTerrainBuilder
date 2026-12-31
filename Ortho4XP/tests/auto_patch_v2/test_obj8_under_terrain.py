"""Models drawn before the terrain mesh (``ATTR_layer_group terrain -N``): made-up ones
that punch a hole in it say nothing of the ground, a building among them does."""
from __future__ import annotations

import numpy as np
import pytest
from auto_patch_v2.airport import authored_ground as AG
from auto_patch_v2.airport import authored_links as AL
from auto_patch_v2.airport.obj8 import parse_obj8
from auto_patch_v2.airport.underside_grid import _points
from auto_patch_v2.law import Law
from test_underside_grid import model

LAW = Law.for_airport("TEST")
#: a near-invisible sheet a little over the ground, 60 m square
PUNCH = (0, 0, 60, 60, 0.15)
#: a pit from the ground down to a floor 7 m under it, open at the top
PIT = (10, 10, 50, 50, -7.0, 0.0)
#: a hall, its walls to the ground; one with a cellar; its roof as a part of its own
HALL = (100, 0, 140, 20, 8.0, "walls")
CELLAR = (100, 0, 140, 20, 8.0, -4.0)
ROOF = (98, -2, 142, 22, 8.5)
#: a yard's walls 4 m down from the ground, on no sheet
YARD = (200, 0, 240, 20, -4.0, 0.0)


def read(tmp_path, *slabs, layer="terrain -5"):
    model(tmp_path / "m.obj", *slabs, layer=layer)
    return str(tmp_path / "m.obj")


def walls(path):
    """Per upright face the grading reads of the model: ``(least x, lowest, highest)``."""
    got = AG._solid(None, path)
    if got is None:
        return set()
    q = AG._upright(*got[:2])
    return {(float(min(x0, x1)), float(lo), float(hi)) for x0, _a, x1, _b, lo, hi in q}


@pytest.mark.parametrize("slabs", [(PUNCH,), (PUNCH, PIT), (PIT,), ((0, 0, 60, 60, -3.0),),
                                   ((0, 0, 60, 60, 5.0),), ((0, 0, 60, 60, 0.15, -0.2),)])
def test_a_punch_and_its_pit_say_nothing_of_the_ground(tmp_path, slabs):
    path = read(tmp_path, *slabs)
    assert parse_obj8(path).under_terrain.all()
    assert walls(path) == set()
    assert AL._read(LAW, path) is None and _points(None, path) is None


@pytest.mark.parametrize("slabs", [(HALL,), (CELLAR,), (HALL, ROOF), (HALL, YARD)])
def test_a_building_in_the_terrain_layer_is_read_as_in_any_other(tmp_path, slabs):
    path = read(tmp_path, *slabs)
    got, linked, points = walls(path), AL._read(LAW, path), _points(None, path)
    assert got
    path = read(tmp_path, *slabs, layer="objects 0")
    assert got == walls(path)
    assert linked is not None
    np.testing.assert_array_equal(linked[0], AL._read(LAW, path)[0])
    np.testing.assert_array_equal(points, _points(None, path))


def test_a_punch_and_its_pit_beside_a_building_stay_unread(tmp_path):
    path = read(tmp_path, PUNCH, PIT, HALL, YARD)
    assert walls(path) == {(100.0, 0.0, 8.0), (140.0, 0.0, 8.0),
                           (200.0, -4.0, 0.0), (240.0, -4.0, 0.0)}
    v = AG._solid(None, path)
    assert v[0][v[1]][:, :, 0].min() == 100.0

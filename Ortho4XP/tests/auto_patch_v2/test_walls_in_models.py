"""WALLS THAT ARE PART OF A LARGER MODEL (owner RULINGS 2026-12-30g; "false walls are a big
concern", 2026-12-30): found as straight stretches of its upright faces
(``authored_links._part_walls``), and holding ground only where that is sure
(``wall_sides._holds_as_part``)."""
from __future__ import annotations

from types import SimpleNamespace as N

import numpy as np
import pytest
import shapely

from auto_patch_v2.airport import authored_links as AL
from auto_patch_v2.airport.wall_sides import SideGround, sides_on_ground
from auto_patch_v2.geom.authored_ground import Placed
from auto_patch_v2.law import Law

LAW = Law.for_airport("KBZN")
SOUTH, NORTH = shapely.box(-50.0, -40.0, 150.0, 0.0), shapely.box(-50.0, 0.4, 150.0, 60.0)


def _box(x0, y0, x1, y1, foot, top):
    """The six faces of a box as triangles (east, up, north)."""
    c = np.array([(x, z, y) for z in (foot, top) for x, y in (
        (x0, y0), (x1, y0), (x1, y1), (x0, y1))], np.float32)
    quads = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return np.array([[c[q[i]] for i in t] for q in quads for t in ((0, 1, 2), (0, 2, 3))])


def _walls(*models, railed=()):
    """The part walls of ``models``, each a list of parts, a part a list of boxes: all at
    zero 100."""
    tri, cut, parts, size = [], [0], [], []
    for m in models:
        parts.append(np.arange(len(cut) - 1, len(cut) - 1 + len(m)))
        for p in m:
            tri.append(np.concatenate([_box(*b) for b in p]))
            cut.append(cut[-1] + len(tri[-1]))
        flat = np.concatenate(tri[-len(m):]).reshape(-1, 3)
        size.append(float(np.hypot(*np.ptp(flat[:, [0, 2]], axis=0))))
    g = {"tri": np.concatenate(tri), "cut": np.array(cut)}
    at = np.array([0.0, 0.0, 1.0, 0.0, 0.0, 1.0])
    pack = N(rows=[("d", (k,), (f"m{k}.obj",), 0.0, 0.0, (0.0, 0.0)) for k in range(len(models))],
             at=[at] * len(models), parts=parts, size=np.array(size),
             boxes={k: AL._boxes(g, (at, p)) for k, p in enumerate(parts)},
             each=lambda fn, tasks, *_: [fn(g, t) for t in tasks])
    placed = [Placed("d", (k,), f"m{k}.obj", 0.0, 0.0, (0.0, 0.0), 100.0, 0.0, size[k],
                     (0.0, 0.0), np.nan, True, 0.0, "fixed", k)
              for k in range(len(models))]
    return AL._part_walls(pack, placed, (), railed, LAW)


def _level(z):
    return lambda xy: np.full(len(np.atleast_2d(xy)), float(z))


def _held(walls, *ground, survey=(100.0, 106.0)):
    """The metres of ``walls`` that hold ground, over a survey 6 m higher from y = 0 on."""
    dem = N(z_many=lambda x, y: np.where(np.asarray(y) > 0.2, survey[1], survey[0]))
    got, rows = sides_on_ground(walls, ground, dem, 0.5, 1.0, gap=0.5)
    return sum(w.upper_face.length for w in got), got, {r[0] for r in rows}


#: a terminal of one welded part: a hall 5 m behind the wall that holds its forecourt
TERMINAL = [[(0.0, 0.0, 60.0, 0.4, -0.5, 7.0), (0.0, 0.0, 0.4, 25.4, 5.5, 7.0),
             (0.0, 5.4, 60.0, 25.4, 5.9, 18.0)]]
HIS = SideGround("author", NORTH, _level(106.0))


def test_a_wall_that_is_a_part_of_a_terminal_holds_the_ground_he_states_behind_it():
    """KPHX 33.436000,-112.007952, KDFW's raised parkway: he states the ground on one side."""
    walls = _walls(TERMINAL)
    assert walls and all(w.comp and len(w.over) == 2 for w in walls)
    long, got, _cases = _held(walls, HIS)
    assert long == pytest.approx(60.0, abs=3.0)
    for w in got:
        assert w.back_face is not None
        assert np.mean([z for _s, z in w.top_profile]) == pytest.approx(106.0)
        assert np.mean([z for _s, z in w.foot_profile]) == pytest.approx(100.0)
        assert w.upper.representative_point().y > 0.0 > w.lower.representative_point().y


def test_the_front_of_a_building_holds_nothing():
    """On level ground there is no step; and where our two floors of it differ, as in a
    parking garage (KATL 33.641820,-84.414913), what is behind the front is a room."""
    front = _walls([[(0.0, 0.0, 60.0, 20.0, 0.0, 12.0)]])
    assert _held(front, survey=(100.0, 100.0))[0] == 0.0
    ours = [SideGround("author", NORTH, _level(106.0), True),
            SideGround("author", SOUTH, _level(100.0), True)]
    assert _held(front, *ours)[0] == 0.0
    garage = _walls([[(0.0, 0.0, 60.0, 0.4, 0.0, 7.0)], [(0.0, 0.4, 60.0, 20.0, 11.5, 12.0)],
                     [(0.0, -20.0, 60.0, 0.0, 11.5, 12.0)]])
    assert garage
    long, _got, cases = _held(garage, *ours)
    assert long == 0.0 and cases == {"in a model: a building's"}


def test_two_faces_a_hand_apart_are_one_wall():
    """Owner 2026-12-30: a double wall is most likely a misread of the object."""
    one = [[(0.0, 0.0, 60.0, 0.1, -0.5, 7.0)]]
    two = [[(0.0, 0.4, 60.0, 0.5, -0.5, 7.0)]]
    assert _held(_walls(one, two), HIS)[0] == pytest.approx(_held(_walls(one), HIS)[0], abs=3.0)
    welded = [[*one[0], *two[0]]]
    assert _held(_walls(welded), HIS)[0] == pytest.approx(60.0, abs=3.0)


@pytest.mark.parametrize("ground", [
    (HIS, SideGround("author", SOUTH, _level(100.0))),      # his on both sides: his step rules
    (),                                                     # the survey alone: a bank
    (SideGround("author", SOUTH, _level(100.0)),),          # nobody states the upper level
    (SideGround("author", NORTH, _level(106.0), True),),    # our floor over the survey
])
def test_what_is_not_sure_is_no_wall(ground):
    walls = _walls(TERMINAL)
    assert walls and _held(walls, *ground)[0] == 0.0


def test_a_wall_over_the_ground_and_a_rail_track_hold_nothing():
    """A foot over a metre above the lower ground (a parapet, a deck's edge); a slab under
    rails (KPHX 33.435646,-112.024902)."""
    over = _walls([[(0.0, 0.0, 60.0, 0.4, 2.0, 7.0), (0.0, 0.0, 0.4, 25.0, 2.0, 7.0)]])
    assert over and _held(over, HIS)[0] == 0.0
    assert _walls(TERMINAL, railed=(0,)) == []

"""WALLS THAT ARE PART OF A LARGER MODEL (owner RULINGS 2026-12-30g; "false walls are a big
concern", 2026-12-30): found as straight stretches of its upright faces
(``authored_links._part_walls``), and holding ground only where that is sure
(``wall_sides._holds_as_part``)."""
from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace as N

import numpy as np
import pytest
import shapely
from authored_world import FIELD, FIX, ICAO, Dem, build, outlined
from auto_patch_v2.airport import authored_links as AL
from auto_patch_v2.airport.wall_class import WallComponent
from auto_patch_v2.airport.wall_sides import SideGround, may_hold, sides_on_ground
from auto_patch_v2.geom.authored_ground import Placed, Shape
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
    # (those left unread hold nothing)
    read = sides_on_ground(may_hold(walls, ground, dem, 0.5), ground, dem, 0.5, 1.0, gap=0.5)[0]
    assert [w.poly.wkb for w in read] == [w.poly.wkb for w in got]
    return sum(w.upper_face.length for w in got), got, {r[0] for r in rows}


#: a terminal of one welded part: a hall 5 m behind the wall that holds its forecourt
TERMINAL = [[(0.0, 0.0, 60.0, 0.4, -0.5, 7.0), (0.0, 0.0, 0.4, 25.4, 5.5, 7.0),
             (0.0, 5.4, 60.0, 25.4, 5.9, 18.0)]]
HIS = SideGround("author", NORTH, _level(106.0))
#: a road in front of it, at the survey
STREET = SideGround("road", shapely.box(-50.0, -9.0, 150.0, -2.0), line=shapely.LineString(
    [(-50.0, -5.5), (150.0, -5.5)]))


def test_a_wall_that_is_a_part_of_a_terminal_holds_the_ground_he_states_behind_it():
    """KPHX 33.436000,-112.007952, KDFW's raised parkway: he states the ground on one side."""
    walls = _walls(TERMINAL)
    assert walls and all(w.comp and len(w.over) == 2 for w in walls)
    long, got, _cases = _held(walls, HIS, STREET)
    assert long == pytest.approx(60.0, abs=3.0)
    for w in got:
        assert w.back_face is not None
        assert w.top_profile is None and w.foot_profile is None         # (where, no height)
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
    long, _got, cases = _held(garage, *ours, STREET)
    assert long == 0.0 and cases == {"in a model: a building's"}


def test_two_faces_a_hand_apart_are_one_wall():
    """Owner 2026-12-30: a double wall is most likely a misread of the object."""
    one = [[(0.0, 0.0, 60.0, 0.1, -0.5, 7.0)]]
    two = [[(0.0, 0.4, 60.0, 0.5, -0.5, 7.0)]]
    assert _held(_walls(one, two), HIS, STREET)[0] == pytest.approx(
        _held(_walls(one), HIS, STREET)[0], abs=3.0) == pytest.approx(60.0, abs=3.0)
    welded = [[*one[0], *two[0]]]
    assert _held(_walls(welded), HIS, STREET)[0] == pytest.approx(60.0, abs=3.0)


@pytest.mark.parametrize("ground", [
    (HIS, SideGround("author", SOUTH, _level(100.0))),      # his on both sides: his step rules
    (HIS, SideGround("author", SOUTH, _level(100.0), True)),    # and where one is our floor
    (),                                                     # the survey alone: a bank
    (HIS,), (STREET,),                                      # nothing gives the other side's
])
def test_what_is_not_sure_is_no_wall(ground):
    walls = _walls(TERMINAL)
    assert walls and _held(walls, *ground)[0] == 0.0


def test_a_wall_over_the_ground_and_a_rail_track_hold_nothing():
    """A foot over a metre above the lower ground (a parapet, a deck's edge); a slab under
    rails (KPHX 33.435646,-112.024902)."""
    over = _walls([[(0.0, 0.0, 60.0, 0.4, 2.0, 7.0), (0.0, 0.0, 0.4, 25.0, 2.0, 7.0)]])
    assert over and _held(over, HIS, STREET)[0] == 0.0
    assert _walls(TERMINAL, railed=(0,)) == []


@pytest.mark.parametrize("wall, behind, trench", [
    (8.4, 0.0, False),          # a pad to a wall, a road 4 m behind it: a bank before
    (8.4, 3.0, False),          # a terminal's wall, its pad running on 3 m behind it
    (4.9, 0.0, True),           # beside the road: the step was drawn there without the wall
])
def test_a_wall_parts_the_ground_and_gives_it_no_height(monkeypatch, tmp_path, wall, behind,
                                                        trench):
    """A small solve (owner and master 2026-12-30): the road keeps the height it had, 5 m up
    (carried on with the wall's own levels it came down to 4.1 beside it), the pad ends at the
    wall at its own, and between them no point lies in front of the wall but the pad's."""
    at = []

    def dem(to_xy):
        x, y = to_xy(20.00209624, 9.9966)
        at[:] = [x, y]

        class Smeared(Dem):         # 5 m up on the east, in a slope 6 m wide
            def z_many(self, xs, ys):
                xs, ys = np.asarray(xs, float), np.asarray(ys, float)
                return FIELD + 5.0 * np.prod([np.clip(q, 0.0, 1.0) for q in (
                    (xs - x + 11.0) / 6.0, (x + 60.0 - xs) / 20.0, (y + 140.0 - ys) / 50.0,
                    (ys - y + 60.0) / 50.0)], axis=0)
        return Smeared()

    def ground(to_xy, g):
        x, y = to_xy(20.00209624, 9.9966)
        n = max(q.n for q in g.shapes) + 1
        pad = shapely.box(x - 28.0, y, x - wall + behind, y + 80.0).exterior.coords[:-1]
        part = WallComponent((shapely.box(x - wall, y, x - wall + 0.4, y + 80.0),), 6.0,
                             "terminal.obj", 1, top_y=5.5, seat_z=FIELD, over=(-np.inf, -np.inf))
        return dataclasses.replace(
            g, shapes=(*g.shapes, Shape("pad", 3, n, tuple(pad), (FIELD,) * 4)),
            added=g.added | {n}, roads=g.roads | ({n} if trench else set()), parts=(part,))
    text = (FIX / "Earth nav data" / "apt.dat").read_text(encoding="utf-8")
    w = build(tmp_path, monkeypatch, doc=outlined(), dem=dem, ground=ground, apt=text.replace(
        "\n99", "\n130 b\n111 9.994 19.997\n111 9.994 20.007\n111 10.006 20.007\n"
        "113 10.006 19.997\n99"))
    g = w.pm.authored_ground
    assert len(g.parted) == 1 and not g.retaining
    to_xy = w.airport.frame.transformers()[0]
    doc = json.loads((w.out / f"{ICAO}.graded.json").read_text(encoding="utf-8"))
    xyz = {i: (*np.subtract(to_xy(lon, lat), at), z - FIELD) for i, lat, lon, z in doc["vertices"]}
    road = np.array([xyz[i] for f in doc["faces"] if f["role"] == "service_road"
                     for i in f["ring"] if -5.0 < xyz[i][0] < 5.0 and -5.0 < xyz[i][1] < 85.0])
    assert len(road) and road[:, 2] == pytest.approx(5.0, abs=0.05)
    q = np.array([p for p in xyz.values() if -12.0 < p[0] < -4.5 and 10.0 < p[1] < 70.0])
    pad, rest = q[q[:, 2] < 0.05], q[q[:, 2] >= 0.05]
    assert pad[:, 0].max() == pytest.approx(-wall, abs=0.3)
    assert np.all(rest[:, 0] > -wall) and np.all(rest[:, 2] > 2.5)

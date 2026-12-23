"""What of a pack's authored ground and models belongs together (owner RULINGS
2026-12-22b to 22f): made-up models on two made-up islands of his ground."""
from __future__ import annotations

import dataclasses as dc

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport import authored_links as AL
from auto_patch_v2.airport.authored_ground import row_seats, seat_rows
from auto_patch_v2.geom.authored_ground import DsfRows, Ground, Shape
from auto_patch_v2.law import Law
from test_underside_grid import model

LAW = Law.for_airport("TEST")
NAME = "Earth nav data/+10+020/+10+020.dsf"
#: walls to the ground, and floors every 3 m and more: a building
HALL = [(0, 0, 20, 20, 8.0, "walls"), (0, 0, 20, 20, 3.1), (0, 0, 20, 20, 5.0)]
#: a deck 60 m long that starts 8 m up, its soffit under it
SPAN = [(-1, 5, 61, 10, 8.0), (-1, 5, 61, 10, 7.0)]
FENCE = [(-1, 5, 61, 5.05, 1.5, "walls")]


class Dem:
    """Our survey lies at 97 m, 3 m under the west island; ``step`` higher
    west of 199."""

    def __init__(self, step=0.0):
        self.step = step

    def z_many(self, x, _y):
        return 97.0 + self.step * (np.asarray(x) < 199.0)


def pad(n, x, z):
    q = shapely.box(x, 0, x + 40, 40)
    return Shape("pad", 0, n, tuple(q.exterior.coords[:-1]), (z,) * 4, author_shape=n, cls="pad")


def world(tmp_path, rows, isles=((0, 0.0, 100.0), (1, 80.0, 104.0)), drawn=None, dem=None,
          **models):
    """``rows``: ``(model, east, north, height, fixed)`` -- over the ground
    where not ``fixed``; an island 40 m square per ``(n, east, height)``."""
    for name, slabs in models.items():
        model(tmp_path / f"{name}.obj", *slabs)
    names = list(models)
    text = "\n".join([f"OBJECT_DEF {n}.obj" for n in names] + [
        f"OBJECT_{'MSL' if fixed else 'AGL'} {names.index(n)} {e} {no} {h} 0"
        for n, e, no, h, fixed in rows])
    msl = [i for i, r in enumerate(rows) if r[4]]
    ground = Ground("", "f", "", tuple(pad(*i) for i in isles), {NAME: DsfRows(
        "s", len(rows), len(msl), {0: tuple((i, i) for i in msl)})}, outlines=())
    got, lines = AL.grouped(ground, drawn or ground, str(tmp_path), {NAME: text},
                            lambda lon, lat: (lon, lat), dem or Dem(), LAW,
                            workers=1)
    return got, lines, text


def groups(g):
    return [p.group for p in sorted(g.placed, key=lambda p: p.rows)]


def test_two_halls_on_two_islands_are_two_groups(tmp_path):
    got, lines, _t = world(tmp_path, [("hall", 10, 30, 100.0, True), ("hall", 90, 30, 104.0, True)],
                           hall=HALL)
    assert len({s.structure for s in got.ground()}) == 2 and got.ties == ()
    assert len(set(groups(got))) == 2 and "2 island(s) in 2 group(s)" in lines[0]
    d = got.objects[NAME]
    assert sorted(d.fixed.values()) == [((0, 0),), ((1, 1),)] and d.joined == {}


@pytest.mark.parametrize("slabs,one", [(SPAN, True), (FENCE, False)])
def test_a_span_between_two_halls_makes_one_group_and_a_fence_none(tmp_path, slabs, one):
    got, _l, _t = world(tmp_path, [("hall", 10, 30, 100.0, True), ("hall", 90, 30, 100.0, True),
                                   ("link", 30, 25, 100.0, True)], hall=HALL, link=slabs,
                        isles=((0, 0.0, 100.0), (1, 80.0, 100.0)))
    assert len({s.structure for s in got.ground()}) == (1 if one else 2)
    assert {(t.a, t.b) for t in got.ties if t.kind == "touch"} == ({(0, 2), (1, 2)} if one
                                                                  else set())


def test_a_panel_placed_over_the_ground_stays_on_ours(tmp_path):
    """A row of 3 m panels from the hall's wall out over our ground: small
    things on the ground join nothing, whatever their height."""
    got, _l, _t = world(tmp_path, [("hall", 10, 30, 100.0, True)] + [
        ("panel", 30 + 2 * k, 25, 0.0, False) for k in range(9)],
        hall=HALL, panel=[(0, 0, 2, 0.3, 3.0, "walls")])
    assert [p.name for p in got.placed] == ["hall.obj"] and got.ties == ()


def test_one_model_on_two_islands_makes_one_group(tmp_path):
    long = [(0, 0, 100, 5, 9.0, "walls")]
    got, _l, _t = world(tmp_path, [("long", 10, 30, 100.0, True)],
                        isles=((0, 0.0, 100.0), (1, 80.0, 100.0)), long=long)
    assert {s.structure for s in got.ground()} == {0} and groups(got) == [0]


@pytest.mark.parametrize("other,isles", [(None, 1), ("lamp", 1), ("hall", 2)])
def test_a_kerb_takes_the_ground_no_building_stands_on(tmp_path, other, isles):
    """KMRY, 36.5884,-121.8545: kerbs 1 km long in one model with a wall of the
    terminal; each patch of his under them moved on its own and the kerb stood
    off it.  His ground under a kerb goes with its model, a lamp there with it,
    but for another building's: that is said."""
    long = [(0, 0, 10, 5, 9.0, "walls"), (0, 8, 100, 8.3, 0.4, "walls")]
    rows = [("long", 10, 30, 100.0, True)] + ([(other, 95, 10, 100.0, True)] if other else [])
    got, lines, _t = world(tmp_path, rows, isles=((0, 0.0, 100.0), (1, 80.0, 100.0)),
                           long=long, hall=HALL, lamp=[(0, 0, 1, 1, 9.0, "walls")])
    assert len({s.structure for s in got.ground()}) == len(set(groups(got))) == isles
    assert any("authored_part_on_other_ground: 1 " in ln for ln in lines) == (isles == 2)


def test_a_loose_item_rides_what_carries_it(tmp_path):
    """A lamp on the hall's roof and one on his ground beside it: each moves
    with what it stands on, and joins nothing."""
    got, _l, _t = world(tmp_path, [
        ("hall", 90, 30, 104.0, True), ("lamp", 95, 25, 112.0, True),
        ("lamp", 5, 5, 100.0, True)], hall=HALL, lamp=[(0, 0, 1, 1, 1.0, "walls")])
    where = {round(s.polygon.bounds[0]): s.structure for s in got.ground()}
    assert groups(got) == [where[80], where[80], where[0]]
    assert [t.kind for t in got.ties] == ["ride"]


def test_a_model_over_the_ground_takes_his_height(tmp_path):
    """Its origin is on his ground: it stands at his height there, whatever our
    ground does; so the row is written at a fixed height, moved with its
    group."""
    got, _l, text = world(tmp_path, [("hall", 10, 30, 100.0, True), ("hall", 90, 30, 0.0, False),
                                     ("shed", 200, 200, 0.0, False)],
                          hall=HALL, shed=[(0, 0, 20, 20, 5.0, "walls")])
    k = next(s.structure for s in got.ground() if s.polygon.bounds[0] == 80.0)
    d = got.objects[NAME]
    assert d.joined == {k: ((1, 104.0),)}              # (the shed touches nothing of his)
    shifts = {q: 0.5 if q == k else 0.0 for q in got.moving()}
    entry = seat_rows(got, shifts)["dsfs"][NAME]
    assert entry["joined"] == [[1, 104.5]]
    seats = {s.index: s.elevation for s in row_seats(entry, NAME, text)}
    assert seats == {0: 100.0, 1: 104.5}


#: a section of a track, 30 m long: its faces fit another's at one height only
RIB = [(0, 0, 30, 6, h) for h in (0.0, 0.7, 2.9, 3.3, 5.8, 6.1)] + [(0, 0, 30, 6, 7.0, "walls")]
#: plain walls round one floor, 40 m long: they fit others at many heights
BLOCK = [(0, 0, 40, 40, 8.0, "walls"), (0, 0, 40, 40, 4.0), (0, 0, 40, 40, 8.0)]


def test_a_chain_of_three_behind_one_known_follows_it(tmp_path):
    """Four sections of a track end to end, the first fixed at 110 m: the
    survey under the others says 97, their rows 0 to 6 m over the ground, and
    the joints 110, for those that meet no known one too."""
    got, lines, _t = world(tmp_path, [
        ("track", 10, 200, 110.0, True), ("track", 40, 200, 6.0, False),
        ("track", 70, 200, 4.0, False), ("track", 100, 200, 0.0, False)], track=RIB)
    assert [p.how for p in got.placed] == ["fixed"] + 3 * ["drawn with"]
    assert [p.z for p in got.placed] == [pytest.approx(110.0, abs=0.01)] * 4
    assert len(set(groups(got))) == 1 and got.unknown == () and len(lines) == 1


def test_on_two_levels_each_model_stands_on_its_own(tmp_path):
    """A pier on the apron (106 m) and a garage on the road (100 m) meet: he
    states both levels near both, and our survey lies 3 m under each.  Their
    floors would fit at one height.  No model of his height meets them: the
    joint alone makes them a group."""
    got, _l, _t = world(tmp_path, [
        ("pier", 158, 200, 0.0, False), ("block", 200, 200, 0.0, False),
        ("hall", 138, 250, 106.0, True), ("hall", 240, 250, 100.0, True)],
        dem=Dem(step=6.0), isles=((0, 0.0, 106.0),), block=BLOCK, hall=HALL,
        pier=[*BLOCK, (38, 0, 42, 40, 1.0)])
    pier, garage = sorted((p for p in got.placed if not p.fixed), key=lambda p: p.lon)
    assert (pier.how, pier.z) == ("his level", 106.0)
    assert (garage.how, garage.z) == ("his level", 100.0)
    assert pier.group == garage.group                       # (they touch: one group)


def test_no_level_of_his_near_leaves_a_model_on_our_ground(tmp_path):
    """Two blocks side by side far from all he states: listed, and no error."""
    got, lines, _t = world(tmp_path, [
        ("hall", 10, 10, 100.0, True), ("block", 1000, 200, 0.0, False),
        ("block", 1040, 200, 0.0, False)], block=BLOCK, hall=HALL)
    assert [p.name for p in got.unknown] == ["block.obj"] * 2 and got.objects[NAME].joined == {}
    assert "2 model(s) near others stand on our ground alone" in lines[-1]


def test_cars_over_the_ground_join_nothing(tmp_path):
    """Two halls and a car that touches both: it rides, and binds neither."""
    car = [(0, 0, 5, 2, 1.5, "walls"), (0, 0, 5, 2, 0.1), (0, 0, 5, 2, 1.5)]
    got, lines, _t = world(tmp_path, [
        ("hall", 10, 200, 100.0, True), ("hall", 35, 200, 100.0, True),
        ("car", 30, 205, 0.0, False)], isles=(), hall=HALL, car=car)
    assert len(set(groups(got))) == 2 and got.unknown == () and got.ties == () and len(lines) == 1


def test_two_chains_that_disagree_are_noted(tmp_path):
    got, lines, _t = world(tmp_path, [
        ("track", 10, 200, 110.0, True), ("track", 40, 200, 6.0, False),
        ("track", 70, 200, 110.4, True)], track=RIB)
    assert any("authored_height_disputed" in q for q in lines)
    assert got.placed[1].z in (pytest.approx(110.0, abs=0.03), pytest.approx(110.4, abs=0.03))


def test_a_ramp_of_his_keeps_both_its_ends(tmp_path, monkeypatch):
    monkeypatch.setattr(Ground, "links", lambda self, _law: (
        {"kind": "ramp", "shape": 2, "low": 0, "high": 1},))
    ramp = dc.replace(pad(2, 40.0, 102.0), kind="floor", z=(100.0, 104.0, 104.0, 100.0))
    ground = Ground("", "f", "", (pad(0, 0.0, 100.0), pad(1, 80.0, 104.0), ramp), {}, outlines=())
    got, _l = AL.grouped(ground, ground, str(tmp_path), {}, lambda a, b: (a, b), Dem(), LAW,
                         workers=1)
    assert {s.structure for s in got.ground()} == {0}


def test_a_wall_that_holds_two_levels_joins_them(tmp_path):
    """The same thin wall, 4 m high with its top at the upper pad, is no
    fence: it goes with both levels."""
    wall = [(-1, 5, 61, 5.05, 4.0, "walls")]
    got, _l, _t = world(tmp_path, [("wall", 30, 25, 100.0, True)], wall=wall)
    assert {s.structure for s in got.ground()} == {0} and groups(got) == [0]

"""What of a pack's authored ground and models belongs together (owner RULINGS
2026-12-22b to 22f): made-up models on two made-up islands of his ground."""
from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport import authored_links as AL
from auto_patch_v2.airport.authored_ground import (
    bent_splits,
    bridged,
    deck_ends,
    landed,
    row_seats,
    seat_rows,
    standing,
)
from auto_patch_v2.constraints.authored_ground import _tracks, _within_grade
from auto_patch_v2.geom.authored_ground import DsfRows, Ground, Placed, Shape, ground_fit
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import ground_fit_figures
from test_underside_grid import model

LAW = Law.for_airport("TEST")
NAME = "Earth nav data/+10+020/+10+020.dsf"
#: walls to the ground, and floors every 3 m and more: a building
HALL = [(0, 0, 20, 20, 8.0, "walls"), (0, 0, 20, 20, 3.1), (0, 0, 20, 20, 5.0)]
#: a deck 60 m long that starts 8 m up, its soffit under it
SPAN = [(-1, 5, 61, 10, 8.0), (-1, 5, 61, 10, 7.0)]
#: a room as wide as it is long, on the ground
ROOM = [(-1, 0, 61, 20, 8.0, "walls"), (-1, 0, 61, 20, 4.0)]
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


def world(tmp_path, rows, isles=((0, 0.0, 100.0), (1, 80.0, 104.0)), dem=None,
          ends=lambda *_model: (), roads=lambda *_model: (),
          to_xy=lambda lon, lat: (lon, lat), spans=(), whole=(), rails=(),
          rises=lambda _outline: np.inf, over=(), road_spans=(),
          driven=lambda *_model: np.zeros((0, 3, 3)),
          **models):
    """``rows``: ``(model, east, north, height, fixed)`` -- over the ground
    where not ``fixed``; an island 40 m square per ``(n, east, height)``; ``rises``: per
    outline how far its model stands up there; ``over``: ``(row, metres)`` of the fixed rows
    he placed over his ground."""
    for name, slabs in models.items():
        model(tmp_path / f"{name}.obj", *slabs)
    names = list(models)
    text = "\n".join([f"OBJECT_DEF {n}.obj" for n in names] + [
        f"OBJECT_{'MSL' if fixed else 'AGL'} {names.index(n)} {e} {no} {h} 0"
        for n, e, no, h, fixed in rows])
    msl = [i for i, r in enumerate(rows) if r[4]]
    ground = Ground("", "f", "", (*whole, *(pad(*i) for i in isles)), {NAME: DsfRows(
        "s", len(rows), len(msl), {0: tuple((i, i) for i in msl)}, over=dict(over))}, outlines=())
    pack = AL._Pack(ground, str(tmp_path), {NAME: text}, to_xy, LAW, 1)
    fixed = np.flatnonzero(pack.fixed).tolist()
    outlines = [(q, (NAME, tuple(pack.rows[k][1]))) for k in fixed for q in shapely.get_parts(
        AL._plan({"tri": pack.tri, "cut": pack.cut}, (pack.at[k], pack.parts[k], slice(None))))]
    ground = dataclasses.replace(ground, outlines=tuple(q for q, _r in outlines),
                                 outline_rows=tuple(r for _q, r in outlines))
    with pack.at_work(1):
        stand = AL._standing(pack, ground, np.array([rises(q) for q, _r in outlines]), LAW)
        ground, _line = standing(ground, (), stand.aside)
        got, lines = AL._grouped(ground, pack, stand, dem or Dem(), LAW, ends=ends, roads=roads,
                                 driven=driven, spans=(*spans, *rails), rails=rails,
                                 road_spans=road_spans)
    return got, lines, text


def test_a_taxiway_bridge_of_no_height_meets_the_ground_at_its_ends(tmp_path):
    """KDFW's north taxiway bridge, 32.9096,-97.0404: 3.5 m over a ground he
    states no height for, taken off a level near it, stood 8.7 m over the two
    taxiways it carries.  Its deck meets the ground at its ends (our survey, 97
    m), a group of its own where it touches nothing then; a guess the survey
    leaves open there stays, and so does his height."""
    def at(height, fixed, top):
        def ends(_dsf, _rows, xy, size):
            line = np.array([(xy[0], 205.0), (xy[0], 210.0)])
            return [("left", line + (e, 0.0), np.full(2, top), ()) for e in (-1.0, 61.0)
                    ] if size > 40.0 else []
        got, _l, _t = world(tmp_path, [("deck", 100, 200, height, fixed),
                                       ("hall", 160, 200, 100.0, True)],
                            ends=ends, deck=SPAN + HALL, hall=HALL)
        p, = (p for p in got.placed if p.name.startswith("deck"))
        # (the model he stood it at is where our survey has it: no shift is due)
        assert fixed or p.how != "its ends" or p.z + p.foot - p.over == pytest.approx(97.0)
        return p.how, p.z
    assert at(0.0, False, 0.0) == ("its ends", 97.0)
    assert at(0.0, False, 8.0) == ("its ends", 89.0)
    assert at(0.0, False, -2.5) == ("his level", 100.0)
    assert at(100.0, True, 8.0) == ("fixed", 100.0)


def test_a_taxiway_bridge_on_his_ground_is_of_it_at_his_level(tmp_path):
    """KPHX's taxiway bridge at Terminal 4, 33.435740,-111.992612: its road lay on
    his pad to the centimetre, and it was lifted 2.8 m off it to our survey at its
    ends, a structure of its own.  It stands on his ground, in its group."""
    def ends(_dsf, _rows, xy, size):
        line = np.array([(xy[0], 5.0), (xy[0], 10.0)])
        return [("left", line + (e, 0.0), np.full(2, 8.0), ()) for e in (-1.0, 61.0)
                ] if size > 40.0 else []
    got, lines, _t = world(tmp_path, [("deck", -1, 0, 0.0, False), ("hall", 60, 0, 100.0, True)],
                           [(0, 0, 100.0)], ends=ends, deck=SPAN + HALL, hall=HALL)
    deck, = (p for p in got.placed if p.name.startswith("deck"))
    assert (deck.how, deck.z) == ("his level", 100.0)
    assert {deck.group} == {s.structure for s in got.ground()}
    assert not any("authored_bridge_on_its_own" in ln for ln in lines)


def test_a_road_bridge_stands_on_his_ground_at_its_end(tmp_path):
    """KPHX's road bridge beside a taxiway bridge, 33.436261,-111.991638: at the
    level of the walls it touches its deck stood 3 m over his pad at its end.  Of
    the levels he states it takes the one that sets it on that pad; where he drew
    none at its ends, the one it took before."""
    def height(end_x):
        def roads(_dsf, _rows, xy, size):
            line = np.array([(end_x, 5.0), (end_x, 10.0)])
            return [("left", line, np.full(2, 7.0), ())] if size > 40.0 else []
        got, _l, _t = world(tmp_path, [("deck", 45, 0, 0.0, False), ("hall", 105, 0, 100.0, True)],
                            [(0, 0.0, 100.0), (1, 150.0, 104.0), (2, 200.0, 97.0)], roads=roads,
                            deck=SPAN + HALL, hall=HALL)
        return next((p.z, p.how) for p in got.placed if p.name.startswith("deck"))
    assert (height(170.0), height(300.0)) == ((97.0, "his level"), (100.0, "his level"))


@pytest.mark.parametrize("zero, over, z, how", [
    (-6.6, ((0, -8.6),), 1.4, "its ends"),      # worked out from the cut it spans: raised
    (-6.6, (), -6.6, "fixed"),                  # stated by him: kept
    (6.0, ((0, 4.0),), 6.0, "fixed"),           # over his ground: only ever up
    (-0.6, ((0, -2.6),), -0.6, "fixed"),        # under by less than a storey
])
def test_a_taxiway_bridge_worked_out_under_his_ground_comes_up_to_it(tmp_path, zero, over, z, how):
    """KDFW's bridges over W Airfield Drive, 32.889483,-97.059902: 8.68 m under his ground
    at their own place, which is the road's in the cut, so their decks lay on the road and
    lifted all that moves with them 4 m.  A deck meets the taxiway he drew at its ends."""
    def ends(_dsf, _rows, xy, size):
        line = np.array([(0.0, 5.0), (0.0, 10.0)])
        return [("left", line + (e, 0.0), np.full(2, 8.6), ()) for e in (39.0, 81.0)
                ] if size > 40.0 else []
    got, _l, _t = world(tmp_path, [("deck", 39, 0, zero, True)],
                        [(0, 0.0, 10.0), (1, 80.0, 10.0)], ends=ends, over=over,
                        deck=[(0, 5, 42, 10, 8.6), (0, 5, 42, 10, 7.6)])
    deck, = (p for p in got.placed if p.name.startswith("deck"))
    assert (deck.how, deck.z) == (how, pytest.approx(z))


@pytest.mark.parametrize("over, ends_at, z", [
    (-9.0, (150.0,), 93.0),             # 5 m under his ground, 2 m under ours: on his
    (-7.0, (150.0,), 93.0),             # 3 m under his, on ours: on his
    (2.0, (150.0,), None),              # a viaduct's end in the air
    (-9.0, (150.0, 300.0), 93.0),       # two ends of his that disagree: on the lower
])
def test_a_road_bridge_that_meets_no_model_is_of_the_ground_it_ends_on(
        tmp_path, over, ends_at, z):
    """KDFW's parkway bridge, 32.914315,-97.041001: placed 3 m under the ground, touching no
    model, it stood on our survey alone, its deck 2 m under his ground at its end."""
    def roads(_dsf, _rows, _xy, size):
        return [("left", np.array([(x, 5.0), (x, 10.0)]), np.full(2, 7.0), ())
                for x in ends_at] if size > 40.0 else []
    got, _l, _t = world(tmp_path, [("deck", 90, 0, over, False),
                                   ("hall", 160, 0, 100.0, True)],
                        [(0, 150.0, 100.0), (1, 300.0, 103.0)], roads=roads,
                        deck=SPAN, hall=HALL)
    deck = [p for p in got.placed if p.name.startswith("deck")]
    if z is None:
        assert not deck
    else:
        hall, = (p for p in got.placed if p.name.startswith("hall"))
        assert [(p.z, p.how, p.group) for p in deck] == [(z, "its ends", hall.group)]
        assert got.objects[NAME].joined == {hall.group: ((0, z),)}


@pytest.mark.parametrize("below", [0.0, 2.0])
def test_a_road_bridge_placed_on_the_road_under_it_is_seated_by_its_two_ends(tmp_path, below):
    """KDFW's parkway bridges, 32.873452,-97.041172 and six more: each stood on the street
    under its middle, its deck up to 3 m off the roads on the two embankments it joins.  A
    hall 30 m off keeps its own height, and the embankment he drew that holds nothing
    but the bridge stays the survey's."""
    class Valley(Dem):
        def z_many(self, x, _y):
            x = np.asarray(x)
            return np.where((x < 99.5) | (x > 160.5), 97.0 + 8.0 + below, 97.0)

    def roads(_dsf, _rows, _xy, size):
        return [(low, np.array([(x, 205.0), (x, 210.0)]), np.full(2, 8.0), (
            (99.0, 205.0), (161.0, 205.0), (161.0, 210.0), (99.0, 210.0)))
            for low, x in (("left", 99.0), ("right", 161.0))] if 40.0 < size < 70.0 else []
    bank = Shape("pad", 0, 2, ((162, 200), (180, 200), (180, 215), (162, 215)), (106.0,) * 4,
                 author_shape=2, cls="pad")
    dem = Valley()
    got, _l, _t = world(
        tmp_path, [("deck", 100, 200, 0.0, False), ("hall", 210, 200, 100.0, True)],
        whole=(bank, pad(3, 195.0, 100.0)), isles=(), roads=roads, dem=dem, deck=SPAN, hall=HALL)
    deck, = (p for p in got.placed if p.name.startswith("deck"))
    hall, = (p for p in got.placed if p.name.startswith("hall"))
    assert (deck.z, deck.how) == (97.0, "its ends") and deck.group != hall.group
    assert all(s.pts[0][0] > 185.0 for s in got.ground())
    a, b, c, d = (-1.0, 5.0, 8.0), (61.0, 5.0, 8.0), (61.0, 10.0, 8.0), (-1.0, 10.0, 8.0)
    top = np.array([(a, b, c), (a, c, d)]) + (100.0, 200.0, 0.0)
    got = bridged(got, SimpleNamespace(
        driven=lambda _dsf, rows, **_all: top if rows == deck.rows else top[:0]),
        lambda *_model: (), LAW, landed(lambda *m: roads(*m), got, (), dem, LAW))
    fit = ground_fit(got, dem, **ground_fit_figures(LAW))
    under, = got.limits()
    assert min(under.z2) == max(under.z2) == pytest.approx(105.0 - 0.05, abs=0.03)
    assert under.polygon.bounds[0] > 99.5 and under.polygon.bounds[2] < 160.5
    assert len(got.bridge_ends) == 2 and got.bridges == {deck.group}
    assert deck.z + 8.0 + fit[deck.group][0] == pytest.approx(105.0 + below, abs=0.05)


def test_our_ground_stays_under_the_drivable_deck_of_a_viaduct_at_a_height_of_the_file():
    """KDFW 32.904373,-97.041383: a viaduct of 2.6 km at a height of the file, one with the
    terminals: the survey ran on through 23,000 m2 of its deck.  Each surface at its own
    heights; none on his own ground, where a taxi route runs over it, nor under what nobody
    drives on."""
    deck = np.array([((0, 0, 8), (60, 0, 8), (60, 8, 9)), ((0, 0, 8), (60, 8, 9), (0, 8, 9)),
                     ((0, 30, 2), (60, 30, 2), (60, 38, 2))], float)
    placed = Placed("a", (0,), "deck.obj", 0.0, 0.0, (0.0, 0.0), 100.0, 0.0, 60.0, (0.0, 0.0),
                    0.0, True, 0.0, "fixed", 0)

    def limits(hard, routes=(), his=()):
        g = Ground("", "", "", his, {}, outlines=(), placed=(placed,))
        models = SimpleNamespace(driven=lambda *_rows, **_all: deck[:hard], faces=lambda *_row: (
            np.zeros((0, 3)), np.zeros((0, 3), int)))
        return [(s.structure, round(s.polygon.area), min(s.z2), max(s.z2)) for s in bridged(
            g, models, deck_ends(models, routes, LAW), LAW).limits()]
    got = limits(3)
    assert [q[:2] for q in got] == [(0, 246), (0, 487)]       # (5 cm over the edges)
    assert got[0][2] == pytest.approx(102.0, abs=0.1) and got[1][2:] == pytest.approx(
        (108.0, 109.0), abs=0.1)
    assert [q[1] for q in limits(3, his=(pad(1, 0.0, 100.0),))] == [136, 165]
    assert limits(0) == limits(2, [shapely.LineString([(-9, 4), (69, 4)])]) == []


@pytest.mark.parametrize("name, made_hard, lift, reach", [
    ("the rest of a bridge that is hard in one part", 1, 0.0, 60.0),
    ("a floor a mapped bridge crosses: hard in no part", 0, 0.0, None),
    ("a roof over the end of the hard part", 1, 5.0, 30.0),
])
def test_our_ground_stays_under_the_rest_of_a_mapped_bridge(name, made_hard, lift, reach):
    """KDFW 32.896177,-97.039380: a model of many bridges, hard on most; of this one it only
    draws the last 24 m, and the survey ran on up to 2 m through them."""
    def slab(x, y, z, size=30.0):
        a, b, c, d = (x, y, z), (x + size, y, z), (x + size, y + 8, z), (x, y + 8, z)
        return [(a, b, c), (a, c, d)]
    # (its first half, the second with its soffit, a bridge beside it that is not mapped)
    every = np.array([*slab(0, 0, 8), *slab(30, 0, 8 + lift), *slab(30, 0, 7), *slab(0, 30, 8)],
                     float)
    placed = Placed("a", (0,), "decks.obj", 0.0, 0.0, (0.0, 0.0), 100.0, 0.0, 60.0, (0.0, 0.0),
                    0.0, True, 0.0, "fixed", 0)
    models = SimpleNamespace(faces=lambda *_row: (np.zeros((0, 3)), np.zeros((0, 3), int)),
                             driven=lambda *_rows, drawn=False: every[:len(every) if drawn
                                                                       else 2 * made_hard])
    way = SimpleNamespace(id=1, tags={"highway": "primary", "bridge": "yes"},
                          points=((1.0, 3.0), (59.0, 3.0)))

    def limits(*ways):
        return bridged(Ground("", "", "", (), {}, outlines=(), placed=(placed,)), models,
                       lambda *_model: (), LAW, osm_ways=ways).limits()
    got = limits(way)
    assert max((s.polygon.bounds[2] for s in got), default=None) == (
        reach and pytest.approx(reach, abs=0.7)), name
    assert all(s.polygon.bounds[3] < 9.0 and min(s.z2) == pytest.approx(108.0, abs=0.1)
               for s in got)
    # (no road mapped over it: what is hard alone)
    assert len(limits()) == made_hard and all(s.polygon.bounds[2] < 30.5 for s in limits())


@pytest.mark.parametrize("far, seated", [
    (99.0, False),      # 4 m in the air at the far end, 3.5 m at worst before: as it was
    (101.5, True),      # 1.5 m
    (102.5, True),      # both ends within a metre of the ground
])
def test_a_bridge_whose_ends_do_not_fit_keeps_the_height_it_had(tmp_path, far, seated):
    """KPHX 33.436372,-111.983319: seated on his ground at one end, the other stood 4.4 m in
    the air, 2.4 m before."""
    def roads(_dsf, _rows, _xy, size):
        return [(low, np.array([(x, 5.0), (x, 10.0)]), np.full(2, 7.0), ())
                for low, x in (("left", 89.0), ("right", 151.0))] if size > 40.0 else []
    dem = Dem()
    dem.z_many = lambda x, _y: np.where(np.asarray(x) < 89.5, far, 103.0)
    got, _l, _t = world(tmp_path, [("deck", 90, 0, -10.5, False), ("hall", 160, 0, 100.0, True)],
                        [(0, 150.0, 100.0)], roads=roads, dem=dem, deck=SPAN, hall=HALL)
    assert [p.z for p in got.placed if p.name.startswith("deck")] == ([93.0] if seated else [])


@pytest.mark.parametrize("far, z", [(105.0, 100.0), (97.0, 97.5)])
def test_a_bridge_at_a_level_of_his_goes_back_to_it_where_its_ends_do_not_fit(tmp_path, far, z):
    """KDFW 32.878862,-97.039866: brought down to his ground at one end, the other went from
    0.4 to 2.1 m under the road."""
    def roads(_dsf, _rows, _xy, size):
        return [(low, np.array([(x, 5.0), (x, 10.0)]), np.full(2, 7.0), ())
                for low, x in (("left", 42.0), ("right", 170.0))] if size > 40.0 else []
    dem = Dem()
    dem.z_many = lambda x, _y: np.where(np.abs(np.asarray(x) - 42.0) < 0.5, far, 97.0)
    got, _l, _t = world(tmp_path, [("deck", 45, 0, 0.0, False), ("hall", 105, 0, 100.0, True)],
                        [(0, 105.0, 100.0), (1, 150.0, 104.5)], roads=roads, dem=dem,
                        deck=SPAN + HALL, hall=HALL)
    assert next(p.z for p in got.placed if p.name.startswith("deck")) == z


def test_a_bridge_at_a_level_of_his_still_ends_on_the_ground_he_drew(monkeypatch):
    """KDFW 32.883458,-97.039820: of the levels voted for none was within a metre of its
    ends, so it stood 2 m over the ground he drew under them."""
    def at(ends, levels):
        monkeypatch.setattr(AL, "_met_ends", lambda *_a: ends)
        me = SimpleNamespace(pack=None, his=None, roads=None, storey=3.0, before={})
        return AL._Heights._on_his_road(me, [0], levels)
    votes = [(0.5, 104.0), (0.9, 102.0)]
    assert at(100.0, votes) == [(0.9, 100.0)]
    assert at(103.5, votes) == [(0.5, 104.0)]
    assert at(98.0, votes) == at(None, votes) == votes      # a storey off, or no end: as voted


@pytest.mark.parametrize("building, z", [(False, 97.5), (True, 100.0)])
def test_a_road_deck_drawn_with_a_building_sets_no_height_but_its_own(tmp_path, building, z):
    """KPHX's Terminal 4, 33.435745,-112.002209: nine models drawn with one another came
    1.8 m down to the road that ends on one of them."""
    def roads(_dsf, _rows, _xy, size):
        return [("left", np.array([(170.0, 5.0), (170.0, 10.0)]), np.full(2, 7.0), ())
                ] if size > 40.0 else []
    house = [*HALL, (0, 0, 20, 20, 6.5), (0, 0, 20, 20, 9.0)]
    rows = [("deck", 45, 0, 0.0, False), ("hall", 105, 0, 100.0, True)] + [
        ("wing", 46, 0, 0.0, False)] * building
    got, _l, _t = world(tmp_path, rows, [(0, 105.0, 100.0), (1, 150.0, 104.5)], roads=roads,
                        deck=SPAN + house, hall=HALL, wing=house)
    assert {p.z for p in got.placed if not p.fixed} == {z}


def groups(g):
    return [p.group for p in sorted(g.placed, key=lambda p: p.rows)]


def test_models_near_are_one_complex_and_models_far_are_not(tmp_path):
    """RULINGS 2026-12-24a: two halls 20 m apart move as one, two farther
    apart do not."""
    for gap, one in ((19.5, True), (20.5, False)):
        got, lines, _t = world(tmp_path, [("hall", 10, 10, 100.0, True),
                                          ("hall", 30 + gap, 10, 104.0, True)],
                               isles=((0, 0.0, 100.0), (1, 40.0, 104.0)), hall=HALL)
        assert (len(set(groups(got))) == 1) is one
        assert {s.structure for s in got.ground()} == set(groups(got))
        d = got.objects[NAME]
        assert sorted(d.fixed.values()) == ([((0, 1),)] if one else [((0, 0),), ((1, 1),)])
        assert f"{1 if one else 2} complex(es) with ground of his and 0 without" in lines[0]


def test_a_bridge_joins_what_it_lands_on_and_no_building_beside_it(tmp_path):
    """KPHX 33.43076,-112.03660 and 33.43184,-112.03655: a works 19.9 m off a freeway
    bridge and a brick building 2.8 m off the track rose 5 and 7 m with the
    terminals, and 33.434460,-111.983198: two garages 0.3 m off the train's station
    stood 3 m over their lots.  The hall at the deck's end is one with it, and so is a
    wall."""
    rows = [("deck", 0, 0, 100.0, True), ("hall", 61.0, 0, 100.0, True),
            ("hall", 20, 15.3, 100.0, True), ("wall", 0, -26, 100.0, True)]
    line = [shapely.LineString([(-20, -7.5), (80, -7.5)])]

    def told(spans):
        got, _l, _t = world(tmp_path, rows, isles=(), spans=spans, deck=SPAN, hall=HALL,
                            wall=[(-1, 0, 61, 3, 3.0, "walls")])
        return groups(got)
    deck, end, beside, wall = told(line)
    assert deck == end == wall != beside
    assert len(set(told(()))) == 1
    assert len(set(told([shapely.LineString([(50, -40), (50, 60)])]))) == 1     # a road under it


def test_a_plain_many_stand_on_is_no_ground_of_one_of_them(tmp_path):
    """KPHX 33.4327,-112.0340: he drew one plain of 50 ha 7 m up under the 24th
    Street station and a dozen works; whole, it rose with the station.  It is
    nobody's, and his 5 m round each building, theirs; the one the station has most of
    is its own."""
    rows = [("hall", 5, 38, 100.0, True), ("hall", 100, 38, 100.0, True),
            ("hall", 200, 38, 100.0, True), ("room", 300, 38, 100.0, True)]

    def plain(east):
        q = shapely.box(0, 0, east, 50)
        return Shape("pad", 0, 0, tuple(q.exterior.coords[:-1]), (100.0,) * 4, author_shape=0,
                     cls="pad")
    for east, whose in ((230.0, None), (90.0, 0)):
        got, _l, _t = world(tmp_path, rows, isles=(), whole=(plain(east),), hall=HALL, room=ROOM)
        assert len(set(groups(got))) == 4
        area = {s.structure: s.polygon.area for s in got.ground()}
        assert area.keys() == set(groups(got)[:3] if whose is None else groups(got)[:1])
        assert max(area.values()) < 900.0 or whose == 0 and list(area.values()) == [90.0 * 50.0]
    # (cut to what stands on it, each has its own; a strip of it beside a hall, on which
    # nothing stands, is nobody's: KPHX 33.430907,-112.035932, 2.4 m over a yard)
    cut = tuple(dataclasses.replace(plain(230.0), n=n, pts=tuple(
        shapely.box(x, 0, east, 50).exterior.coords[:-1])) for n, (x, east) in enumerate(
            ((0, 42), (95, 142), (142.5, 146), (195, 242))))
    got, _l, _t = world(tmp_path, rows, isles=(), whole=cut, hall=HALL, room=ROOM)
    assert {s.n: s.structure for s in got.ground()} == dict(zip(
        (0, 1, 3), groups(got)[:3], strict=True))


def test_the_ground_a_bridge_alone_holds_ends_beside_it(tmp_path):
    """KPHX 33.4313,-112.0372: the level ramps he drew at both ends of a public
    freeway's bridge stood at the terminals' height, a step in the road at each."""
    rows = [("deck", 0, 0, 100.0, True)]
    ramp = Shape("pad", 0, 0, ((40, -20), (200, -20), (200, 5), (40, 5)), (100.0,) * 4,
                 author_shape=0, cls="pad")
    on = Shape("pad", 0, 1, ((203, -20), (260, -20), (260, 5), (203, 5)), (100.0,) * 4,
               author_shape=1, cls="pad")

    def east(spans):
        got, _l, _t = world(tmp_path, rows, isles=(), whole=(ramp, on), spans=spans, deck=SPAN)
        return max(x for s in got.ground() if s.structure == 0 for x, _y in s.pts)
    assert east([shapely.LineString([(-20, -7.5), (80, -7.5)])]) < 70.0
    assert east(()) == 260.0


#: a line of parked cars, and a wall 1.5 m high
CARS = [(x, 0, x + 2, 5, 1.4, "walls") for x in range(0, 24, 3)]
WALL = [(0, 0, 18, 0.3, 1.5, "walls")]


def test_a_sheet_of_his_ground_joins_nothing(tmp_path):
    """KPHX's 24th Street station, 33.4352,-112.0324: car rows, lot walls and the
    buildings to the north hung on the train alone through one sheet of the
    author's 0.5 km2 large, and rose with it.  The sheet joins no two buildings
    (owner RULINGS 2026-12-24c); a piece of it that holds none goes with the nearest
    (2026-12-25a), and what else he placed there stands on it."""
    got, _l, _t = world(tmp_path, [
        ("hall", 0, 30, 100.0, True), ("hall", 80, 30, 100.0, True),
        ("cars", 44, 8, 100.0, True), ("cars", 44, 20, 100.0, True),
        ("wall", 50, 38, 100.0, True), ("wall", 18, 30.35, 100.0, True)],
        isles=((0, 0.0, 100.0), (1, 40.0, 100.0), (2, 80.0, 100.0)),
        hall=HALL, cars=CARS, wall=WALL)
    west, east, *cars, wall, touching = groups(got)
    assert west != east and touching == west
    (a, lot, b) = (s.structure for s in sorted(got.ground(), key=lambda s: s.pts[0]))
    assert (a, b) == (west, east) and {lot} == {*cars, wall} < {west, east}


def test_a_wall_off_the_ground_we_keep_is_alone():
    """KPHX 33.430900,-112.035956: of three walls that go with one they touch, the one
    whose foot stood on ground of his we do not keep stands by itself; one on ground we
    keep, and one that stood on none of his, go on with it."""
    kept, gone = pad(0, 0.0, 100.0), pad(1, 80.0, 103.0)
    whole = Ground("", "f", "", (kept, gone), {})
    pack = SimpleNamespace(foot_xy=np.array([[20.0, 20.0], [90.0, 20.0], [90.0, 20.0], [5.0, 5.0]]),
                           over=np.array([100.0, 103.0, 109.0, 100.0]), foot=np.zeros(4),
                           fixed=np.ones(4, bool))
    got = AL._off_what_is_not_kept(
        whole, dataclasses.replace(whole, shapes=(kept,)), pack,
        SimpleNamespace(lead={1: 0, 2: 0, 3: 0}), np.zeros(4, int), {0: 0})
    assert got.tolist() == [0, 1, 0, 0]


def test_only_fences_and_free_walls_are_thin(tmp_path):
    """KPHX 33.436725,-112.005223: a barrier of four blocks, a gap between each, and a
    free wall are lines; a train, a row of cars and a hall are none, a wall in the air
    is not on the ground."""
    names = {
        "barrier": [(x, 0, x + 4, 0.3, 0.8, "walls") for x in (0, 4.2, 8.4, 12.6)],
        "wall": [(0, 0, 30, 0.4, 1.8, "walls")], "train": [(0, 0, 60, 2.9, 3.6, "walls")],
        "cars": [(x, 0, x + 1.8, 4.5, 1.5, "walls") for x in range(0, 30, 3)], "hall": HALL}
    for name, slabs in names.items():
        model(tmp_path / f"{name}.obj", *slabs)
    text = "\n".join([f"OBJECT_DEF {n}.obj" for n in names] + [
        f"OBJECT {k} 0 {50 * k} 0" for k in range(5)] + ["OBJECT_AGL 1 0 300 6 0"])
    ground = Ground("", "f", "", (), {NAME: DsfRows("s", 6, 0, {})}, outlines=())
    pack = AL._Pack(ground, str(tmp_path), {NAME: text}, lambda lon, lat: (lon, lat), LAW, 1)
    with pack.at_work(1):
        assert AL._standing(pack, ground, np.zeros(0), LAW).thin == {(NAME, 0), (NAME, 1)}


def test_a_fence_down_a_hillside_is_a_fence(tmp_path):
    """LIRF 41.812690,12.269138: 2.8 km of fence in one model over ground that falls 11 m:
    as high as the hill, its lowest foot far under its zero, and our ground dug to it.
    A row of cars down the same hill is none, nor one in the air."""
    model(tmp_path / "fence.obj", *(
        (30 * k, 0, 30 * k + 29, 0.2, 2.0 - k, -k) for k in range(12)))
    model(tmp_path / "cars.obj", *(
        (30 * k, 0, 30 * k + 1.8, 4.5, 1.5 - k, -k) for k in range(12)))
    text = "\n".join(["OBJECT_DEF fence.obj", "OBJECT_DEF cars.obj", "OBJECT 0 0 0 0",
                      "OBJECT 1 0 90 0", "OBJECT_AGL 0 0 200 20 0"])
    ground = Ground("", "f", "", (), {NAME: DsfRows("s", 3, 0, {})}, outlines=())
    pack = AL._Pack(ground, str(tmp_path), {NAME: text}, lambda lon, lat: (lon, lat), LAW, 1)
    with pack.at_work(1):
        assert AL._standing(pack, ground, np.zeros(0), LAW).thin == {(NAME, 0)}


def test_his_ramp_goes_with_the_ground_it_is_near_and_cars_with_their_garage(tmp_path):
    """A ramp of his down from the ground a hall stands on is of that hall, and so
    are the approach across the gap of a bridge (KPHX 33.43777,-112.03251, 14 m) and
    what is parked in the hall; a piece no complex is near is open ground, and ours
    (KMRY 36.58474,-121.84763: a ramp 73 m from the next stood 1.7 m over the survey)."""
    got, lines, _t = world(tmp_path, [("hall", 10, 10, 100.0, True), ("cars", 12, 8, 105.0, True),
                                      ("hall", 300, 10, 100.0, True)],
                           isles=((0, 0.0, 100.0), (1, 40.0, 98.0), (2, 94.0, 98.0),
                                  (3, 180.0, 98.0)),
                           hall=HALL, cars=CARS)
    a, cars, far = groups(got)
    assert {s.n: s.structure for s in got.ground()} == {0: a, 1: a, 2: a} and a == cars != far
    assert "1 piece(s) of his ground (1600 m2) near none are ours" in lines[0]


@pytest.mark.parametrize("z,bridge,kept", [
    (97.5, True, False), (101.0, True, True), (97.5, False, True)])
def test_the_bank_a_mapped_road_bridge_lands_on_is_no_part_of_the_place_beside_it(
        tmp_path, z, bridge, kept):
    """KDFW 32.914740,-97.041409: nothing stands on a freeway's bank at the survey's height,
    and it went 3 m down with the car park across the road.  One that fits better with the
    place beside it is of that, as is one no bridge lands on (our survey: 97 m)."""
    got, lines, _t = world(tmp_path, [("hall", x, 10, 100.0, True) for x in (10, -30)],
                           isles=((0, 0.0, 100.0), (1, -40.0, 100.0), (2, 50.0, z)), hall=HALL,
                           road_spans=[shapely.LineString([(90, 20), (150, 20)])] if bridge else ())
    assert {s.n for s in got.ground()} == ({0, 1, 2} if kept else {0, 1})
    assert ("1 piece(s) of his ground (1600 m2) near none are ours" in lines[0]) == (not kept)


@pytest.mark.parametrize("slabs,one", [(SPAN, True), (FENCE, False)])
def test_a_long_model_over_the_ground_joins_two_and_a_fence_none(tmp_path, slabs, one):
    """KPHX's Sky Train joins the terminals and 24th Street, and nothing bends
    (owner 2026-12-24T14:56Z); a fence joins nothing (docs/SEATING-CONTRACT.md)."""
    got, _l, _t = world(tmp_path, [("hall", 10, 10, 100.0, True), ("hall", 100, 10, 100.0, True),
                                   ("link", 35, 20, 0.0, False)], hall=HALL, link=slabs,
                        isles=((0, 0.0, 100.0), (1, 100.0, 100.0)))
    assert len({s.structure for s in got.ground()}) == (1 if one else 2)
    link = [p for p in got.placed if p.name == "link.obj"]
    assert [p.group for p in link] == ([0] if one else [])


def test_a_fixed_model_far_from_all_else_is_alone(tmp_path):
    """Each lamp across the airport follows the ground at its own place; one on the
    ground a complex holds goes with it."""
    lamp = [(0, 0, 1, 1, 6.0, "walls")]
    got, lines, _t = world(tmp_path, [
        ("hall", 10, 10, 100.0, True), ("lamp", 35, 10, 97.0, True), ("lamp", 300, 10, 97.0, True),
        ("lamp", 330, 10, 97.0, True), ("lamp", 330, 10, 103.0, True)],
        isles=((0, 0.0, 100.0),), hall=HALL, lamp=lamp)
    hall, near, a, b, on_b = groups(got)
    assert hall == near and len({hall, a, b}) == 3 and b == on_b
    assert "3 fixed one(s) alone" in lines[0]


def test_every_row_of_a_complex_takes_one_height_change(tmp_path):
    got, _l, text = world(tmp_path, [
        ("hall", 10, 10, 100.0, True), ("hall", 35, 10, 103.0, True), ("hall", 15, 12, 0.0, False)],
        isles=((0, 0.0, 100.0),), hall=HALL)
    entry = seat_rows(got, {0: -6.8})["dsfs"][NAME]
    assert {q.index: q.elevation for q in row_seats(entry, NAME, text)} == {
        0: 93.2, 1: 96.2, 2: 93.2}


def test_a_model_that_meets_no_other_over_his_ground_is_of_it(tmp_path):
    """KPHX's garage ramp, 33.436280,-111.997980: its walls, placed 0.2 m off the
    ramp and meeting no other model, had no height and no group."""
    at = {e: [(p.how, p.z, p.group) for p in world(
        tmp_path, [("hall", e, 30, 0.0, False), ("hall", 900, 900, 100.0, True)],
        [(0, 0, 100.0)], hall=HALL)[0].placed if not p.fixed]
        for e in (-0.2, -19.0)}
    assert at == {-0.2: [("his level", 100.0, 0)], -19.0: []}


def test_kerbs_with_an_island_go_with_the_ground_most_of_them_lies_on(tmp_path):
    """KMRY 36.5859,-121.8483: the airport's kerbs are one model, a few islands of it
    higher than furniture; it held the car park and rose with it alone.  The car
    park, with no building and near none, goes with the kerbs' complex."""
    kerbs = [(0, 0, 150, 2, 0.2, "walls"), (62, 30, 70, 38, 1.0, "walls")]
    got = world(tmp_path, [("hall", 10, 30, 100.0, True), ("kerbs", 0, 5, 100.0, True)],
                [(0, 0, 100.0), (1, 45, 100.0), (2, 110, 100.0)], hall=HALL, kerbs=kerbs,
                rises=lambda q: 0.2 if q.length > 200.0 else 8.0)[0]
    assert set(groups(got)) == {0} == {s.structure for s in got.ground()}
    assert max(x for s in got.ground() for x, _y in s.pts) == 150.0


def test_a_sign_takes_only_the_ground_it_stands_on(tmp_path):
    """KMRY 36.589470,-121.846878: a sign placed over one of the author's verges took
    3 ha of them along two taxiways, each near the next, and sank 1.3 m with them."""
    got = world(tmp_path, [("hall", 10, 30, 0.0, False), ("hall", 900, 900, 100.0, True)],
                [(0, 0, 100.0), (1, 45, 100.0), (2, 90, 100.0)], hall=HALL)[0]
    assert [min(x for x, _y in s.pts) for s in got.ground()] == [0.0]


# ── a kerb follows the ground (owner RULINGS 2026-12-04d, 22e) ──────────

def test_a_narrow_corridor_is_of_the_pier_it_touches(tmp_path):
    """KPHX's corridors at Terminal 4, 33.43633,-111.99613: 78 m long and under 2 m
    wide, placed over the ground against the piers, they move with them."""
    hall = [("hall", 10, 30, 100.0, True)]
    for gap, on in ((0.0, [0, 0]), (3.0, [0])):
        got, _l, _t = world(tmp_path, [*hall, ("fence", 31 + gap, 26, 0.0, False)],
                            isles=((0, 0.0, 100.0),), hall=HALL, fence=[
                                (-1, 5, 20, 6.8, h, *w) for h, *w in (
                                    (3.0, "walls"), (0.1,), (2.9,))])
        assert groups(got) == on


def test_a_panel_placed_over_the_ground_stays_on_ours(tmp_path):
    """A row of 3 m panels from the hall's wall out over our ground: small
    things on the ground join nothing, whatever their height."""
    got, _l, _t = world(tmp_path, [("hall", 10, 30, 100.0, True)] + [
        ("panel", 30 + 2 * k, 25, 0.0, False) for k in range(9)],
        hall=HALL, panel=[(0, 0, 2, 0.3, 3.0, "walls")])
    assert [p.name for p in got.placed] == ["hall.obj"]


def test_a_model_over_the_ground_takes_his_height(tmp_path):
    """Its origin is on his ground: it stands at his height there, whatever our
    ground does; so the row is written at a fixed height, moved with its
    complex.  A shed that stands apart stays on ours."""
    got, _l, text = world(tmp_path, [("hall", 10, 30, 100.0, True), ("hall", 90, 30, 0.0, False),
                                     ("shed", 200, 200, 0.0, False)],
                          hall=HALL, shed=[(0, 0, 20, 20, 5.0, "walls")])
    assert got.objects[NAME].joined == {1: ((1, 104.0),)}
    entry = seat_rows(got, dict.fromkeys(got.moving(), 0.5))["dsfs"][NAME]
    assert entry["joined"] == [[1, 104.5]]
    seats = {s.index: s.elevation for s in row_seats(entry, NAME, text)}
    assert seats == {0: 100.5, 1: 104.5}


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
    assert len(set(groups(got))) == 1 and len(lines) == 1


@pytest.mark.parametrize("said, how, z", [
    (((1, -2.0),), "drawn with", 94.0),         # worked out by the file: read again
    ((), "fixed", 98.0)])                       # stated by him: kept
def test_a_wall_worked_out_through_a_deck_is_read_again_under_it(tmp_path, said, how, z):
    """KPHX's service road bridge, 33.435127,-111.991536: walls 6.7 m high, placed 2 m
    under the ground at a pad's edge, stood 4 m through the deck they carry.  They take
    the height of the next wall of their row, and the row is written there."""
    wall = [(0, 0, 21, 0.5, h) for h in (0.0, 2.9, 6.7)] + [(0, 0, 21, 0.5, 6.7, "walls")]

    def driven(_dsf, rows):
        q = np.array([(39, -5, 7), (62, -5, 7), (62, 6, 7), (39, 6, 7)], float) + (0, 200, 0)
        return q[[[0, 1, 2], [0, 2, 3]]] if rows == [2] else np.zeros((0, 3, 3))
    got, _l, text = world(tmp_path, [
        ("wall", 19, 200, 94.0, True), ("wall", 40, 200, 98.0, True),
        ("deck", 40, 205, 94.0, True)], over=said, driven=driven,
        wall=wall, deck=[(-1, 0, 22, 11, 7.0), (-1, 0, 22, 11, 6.2), (-1, 0, 22, 11, 7.0, "walls")])
    p, = (p for p in got.placed if p.rows == (1,))
    assert (p.how, p.z, p.fixed) == (how, pytest.approx(z, abs=0.02), True)
    entry = seat_rows(got, dict.fromkeys(got.moving(), 0.5))["dsfs"][NAME]
    seats = {q.index: q.elevation for q in row_seats(entry, NAME, text)}
    assert seats == {0: 94.5, 1: pytest.approx(z + 0.5, abs=0.02), 2: 94.5}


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
    assert [p.name for p in got.placed] == ["hall.obj"] and got.objects[NAME].joined == {}
    assert "2 model(s) near others stand on our ground alone" in lines[-1]


def test_cars_over_the_ground_join_nothing(tmp_path):
    """Two halls 5 m apart are one complex; a car between them stays on the ground."""
    car = [(0, 0, 5, 2, 1.5, "walls"), (0, 0, 5, 2, 0.1), (0, 0, 5, 2, 1.5)]
    got, lines, _t = world(tmp_path, [
        ("hall", 10, 200, 100.0, True), ("hall", 35, 200, 100.0, True),
        ("car", 30, 205, 0.0, False)], isles=(), hall=HALL, car=car)
    assert groups(got) == [0, 0] and len(lines) == 1


def test_large_models_the_file_says_nothing_near_are_one_only_where_they_touch(tmp_path):
    """KMRY's row of six containers north of runway 10R: two aprons of the row at
    their own heights, not one for the row (2026-12-24)."""
    for gap, on in ((0.0, [0, 1, 1]), (10.0, [0])):
        got, _l, _t = world(tmp_path, [("hall", 10, 10, 100.0, True)] + [
            ("block", x, 20, 0.0, False) for x in (120, 160 + gap)], block=BLOCK, hall=HALL,
            isles=((0, 0.0, 100.0),))
        assert groups(got) == on


def test_two_chains_that_disagree_are_noted(tmp_path):
    got, lines, _t = world(tmp_path, [
        ("track", 10, 200, 110.0, True), ("track", 40, 200, 6.0, False),
        ("track", 70, 200, 110.4, True)], track=RIB)
    assert any("authored_height_disputed" in q for q in lines)
    assert got.placed[1].z in (pytest.approx(110.0, abs=0.03), pytest.approx(110.4, abs=0.03))


@pytest.mark.parametrize("model", [FENCE, HALL, SPAN])
def test_a_fence_a_hall_and_a_span_are_no_wall(tmp_path, model):
    got, _l, _t = world(tmp_path, [("m", 5, 5, 100.0, True)], m=model)
    assert len(got.placed) == 1 and got.stood == ()


def test_a_plan_geos_refuses_on_the_grid_is_taken_in_full_precision(tmp_path, monkeypatch):
    """KPHX's load, 2026-12-24: ``unable to assign free hole to a shell``, no patch."""
    real = shapely.union_all

    def refuses(geoms, *a, grid_size=None, **k):
        if grid_size is not None:
            raise shapely.errors.GEOSException("TopologyException: unable to assign free hole")
        return real(geoms, *a, **k)
    monkeypatch.setattr(shapely, "union_all", refuses)
    square = np.array([[[0, 5, 0], [20, 5, 0], [20, 5, 20]], [[0, 5, 0], [20, 5, 20], [0, 5, 20]]],
                      float)
    placed = np.array([0, 0, 1, 0, 0, 1], float), [0], slice(None)
    assert AL._plan({"tri": square, "cut": [0, 2]}, placed).area == pytest.approx(400.0)


#: a mapped railway bridge along the track of :func:`lain`
RAIL = shapely.LineString([(-40.0, 16.0), (1400.0, 16.0)])


def track(long, wide=8, low=7.0):
    return [(0, 5, long, 5 + wide, low), (0, 5, long, 5 + wide, 8.0, "walls")]


@pytest.mark.parametrize("long, east, rails, more, one", [
    (600, 104.0, (RAIL,), (), False),
    (600, 102.0, (RAIL,), (), True),            # (less than a storey apart)
    (150, 104.0, (RAIL,), (), True),            # (a storey is more than a rail's grade)
    (600, 104.0, (), (), True),                 # (no railway is mapped along it)
    (600, 104.0, (RAIL,), [("hall", 200, 38, 100.0, True), ("hall", 400, 38, 100.0, True)],
     True)])                                    # (it joins four)
def test_a_long_rail_track_that_alone_joins_two_complexes_tilts_between_them(
        tmp_path, long, east, rails, more, one):
    """KPHX's Sky Train, 33.43518,-112.01294: 1 km of track put 24th Street at the
    terminals' height, 8 m over its ground (owner RULINGS 2026-12-25b)."""
    far = 20 + long
    got, _l, text = world(
        tmp_path, [("hall", 0, 25, 100.0, True), ("track", 20, 25, 100.0, True),
                   ("hall", far, 25, east, True), *more],
        [(0, -20.0, 100.0), (1, far, east)], rails=rails, hall=HALL, track=track(long))
    west, own, end = groups(got)[:3]
    assert (west == end) == one and own in (west, end)
    if one:
        assert got.tracks == ()
        return
    (b,), of = got.tracks, {west: 1.0, end: -2.0}
    assert {k for *_xy, k in b.ends} == {west, end} and b.structure == own
    moves, grade = b.between(of)
    assert grade == pytest.approx(3.0 / 600.0, rel=0.02)
    assert np.allclose(moves, 1.0 - 3.0 * np.clip((b.at_xy[:, 0] - 20.0) / 600.0, 0.0, 1.0),
                       atol=0.06)
    # as it is written: one file, its ends at their complexes' heights, no joint open
    rec, = _tracks(got, of, lambda x, y: (y, x), None)
    assert [abs(q[2]) < 0.02 for q in rec["joints"]] == [True, True]
    entry = seat_rows(got, of, {}, [rec])["dsfs"][NAME]
    seats, splits, files, stiff = bent_splits(entry, row_seats(entry, NAME, text), str(tmp_path))
    assert not stiff and len(splits) == len(files) == 1
    assert {m.index: m.elevation for m in seats} == {0: 101.0, 2: east - 2.0}
    y = np.array([[float(v) for v in ln.split()[1:4]] for ln in files[0].text.splitlines()
                  if ln.startswith("VT")])
    for x, up in ((y[:, 0].min(), 1.0), (y[:, 0].max(), -2.0)):
        top = y[y[:, 0] == x, 1].max() + splits[0].bodies[0].msl_z
        assert top == pytest.approx(108.0 + up, abs=0.03)


def test_a_track_tilts_from_a_station_of_its_own_and_not_to_what_it_passes(tmp_path):
    """KPHX's rental car center, 33.4314465,-112.0429451: its station is drawn in the
    track that reaches it, which passes under the freeway's bridge, 33.4314,-112.0366."""
    got, _l, _t = world(
        tmp_path, [("hall", 0, 25, 100.0, True), ("track", 20, 25, 100.0, True),
                   ("bridge", 300, 0, 100.0, True)],
        [(0, -20.0, 100.0), (1, 580.0, 106.0)], rails=(RAIL,), hall=HALL,
        track=[*track(600), (560, 0, 600, 15, 6.0), (560, 0, 600, 15, 6.0, "walls")],
        bridge=[(0, 0, 12, 60, 8.0), (0, 0, 12, 60, 9.0)])
    hall, own, bridge = groups(got)
    (b,), station = got.tracks, next(s.structure for s in got.ground() if s.z[0] == 106.0)
    assert own == station and len({hall, own, bridge}) == 3
    assert [k for *_xy, k in b.ends] == [hall, station, station] and len(b.joints) == 1


def test_what_a_rail_track_may_not_take_is_left_to_the_end_no_aircraft_reaches(tmp_path):
    """The added grade is at most ``rail_ramp_grade`` (owner RULINGS 2026-12-25b)."""
    got, _l, _t = world(
        tmp_path, [("hall", 0, 25, 100.0, True), ("track", 20, 25, 100.0, True),
                   ("hall", 620, 25, 104.0, True)],
        [(0, -20.0, 100.0), (1, 620, 104.0)], rails=(RAIL,), hall=HALL, track=track(600))
    west, _own, east = groups(got)
    far = got.tracks[0].ends
    long = abs(far[-1][0] - far[0][0])
    of, given = _within_grade(got, {west: 1.0, east: -11.0}, {east}, 0.0125)
    assert of == {west: 1.0, east: pytest.approx(1.0 - 0.0125 * long)}
    (k, m, *_xy), = given
    assert k == east and m == pytest.approx(12.0 - 0.0125 * long, abs=1e-3)
    of, given = _within_grade(got, {west: 1.0, east: -11.0}, set(), 0.0125)
    assert of == {west: 1.0, east: -11.0} and given == []


@pytest.mark.parametrize("walls, off", [("walls", 9.0), ("", None)])
def test_the_ground_under_a_station_at_the_end_of_a_track_is_at_its_walls(tmp_path, walls, off):
    """KPHX's rental car center, 33.430200,-112.044890: 7.5 ha of walls ended 9.23 m
    over the pad the author cut to them, and hung as far over our survey.  A platform
    with no walls down to one height keeps the gap he drew."""
    hall = (600, -10, 636, 26, 8.0, *([walls] if walls else []))
    got, _l, _t = world(
        tmp_path, [("hall", 0, 25, 100.0, True), ("track", 20, 25, 100.0, True)],
        [(0, -20.0, 100.0), (1, 618.0, 91.0)], rails=(RAIL,), hall=HALL,
        track=[*track(600), hall])
    west, own = groups(got)
    (b,), pad_, = got.tracks, next(s for s in got.ground() if s.polygon.bounds[0] > 500.0)
    assert own != west and pad_.structure == own
    if off is None:
        assert b.station == () and pad_.z[0] == 91.0
    else:
        assert b.station[2] == off and np.allclose(pad_.z, 100.0)
        rec, = _tracks(got, {west: 0.0, own: -3.0}, lambda x, y: (y, x), None)
        assert rec["station"][2] == off


@pytest.mark.parametrize("origin,limit,rows", [
    ((60.0, 5.0), 1, [[0, 105.0]]), ((5.0, 5.0), 1, []), ((60.0, 5.0), 2, []),
    ((60.0, 5.0), 9, [])])
def test_a_model_off_our_map_over_it_is_written_at_the_height_we_took(origin, limit, rows):
    """On our map the model stands on our ground, over none of it nothing of ours is under
    it, and a limit since dropped holds nothing down: each stays on the ground.  Of two heights
    one model was taken at the higher clears both; a row his structure moves keeps that."""
    from auto_patch_v2.constraints.authored_ground import _assumed
    from auto_patch_v2.model.planar import Edge, EdgeKind, Face, PlanarMap, Vertex
    ring = [(0.0, 0.0), (40.0, 0.0), (40.0, 10.0), (0.0, 10.0)]
    pm = PlanarMap(
        "T", {k: Vertex(k, p, (k, k), None, (0,)) for k, p in enumerate(ring)},
        {k: Edge(k, k, (k + 1) % 4, 0, None, EdgeKind.BOUNDARY) for k in range(4)},
        {0: Face(0, "service_road", "r", (0, 1, 2, 3), ())}, {})

    def deck(n, x):
        return Shape("deck", -1, n, ((x, 0.0), (x + 30.0, 0.0), (x + 30.0, 10.0), (x, 10.0)),
                     (110.0,) * 4, (110.0,) * 4, derived=True)
    g = Ground("", "f", "", (deck(1, 30.0), deck(2, 50.0)), {NAME: DsfRows(
        "s", 2, 0, {}, {1: ((1, 90.0),)})}, assumed=((NAME, (0, 1), *origin, 104.0, (limit,)),
                                                    (NAME, (0,), *origin, 105.0, (limit,))))
    got = _assumed(pm, g)
    assert [q[1:] for q in got if q[1] == 0] == rows
    entry = seat_rows(g, {1: 0.5}, assumed=got)["dsfs"][NAME]
    assert entry["joined"] == [*rows, [1, 90.5]] and "moves" not in entry


@pytest.mark.parametrize("wide", (0.3, 1.0, 2.0, 2.98, 3.0, 3.01, 4.0, 9.0))
def test_a_straight_wall_is_told_by_its_box_as_by_its_plan(wide):
    from auto_patch_v2.airport import outline_walls as W
    og = SimpleNamespace(wall_min_h_m=1.0, wall_max_w_m=3.0, wall_w_per_h=0.0, wall_min_len_m=5.0)
    for long in (4.0, 4.999, 5.01, 40.0):
        for turn in (0.0, 0.4):
            c, s = np.cos(turn), np.sin(turn)
            box = np.array([(0, 0), (long, 0), (long, wide), (0, wide)]) @ [[c, s], [-s, c]]
            tri = box[[[0, 1, 2], [0, 2, 3], [0, 1, 1], [2, 3, 3]]].reshape(-1, 6)
            assert W.is_wall(tri, 0.0, 6.0, og, np.inf, wide, np.ptp(box, axis=0).max()
                             ) == W.is_wall(tri, 0.0, 6.0, og, np.inf, wide)

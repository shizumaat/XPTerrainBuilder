"""What of a pack's authored ground and models belongs together (owner RULINGS
2026-12-22b to 22f): made-up models on two made-up islands of his ground."""
from __future__ import annotations

import dataclasses as dc
from types import SimpleNamespace

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport import authored_links as AL
from auto_patch_v2.airport.authored_ground import bent_splits, row_seats, seat_rows
from auto_patch_v2.airport.obj8 import parse_obj8
from auto_patch_v2.geom.authored_ground import Bend, DsfRows, Ground, Placed, Shape, ground_fit
from auto_patch_v2.geom.place_matrix import PlacedXY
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


EMPTY = Ground("", "f", "", (), {}, outlines=())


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
          ends=lambda *_model: (), roads=lambda *_model: (),
          to_xy=lambda lon, lat: (lon, lat), **models):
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
                            to_xy, dem or Dem(), LAW, ends=ends, roads=roads, workers=1)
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
    the levels he states it takes the one that sets it on that pad, and with none
    that does (KDFW's motorway bridge, 32.883458,-97.039820) that pad's own; where he
    drew none at its ends, the one it took before."""
    def height(end_x, top=7.0):
        def roads(_dsf, _rows, xy, size):
            line = np.array([(end_x, 5.0), (end_x, 10.0)])
            return [("left", line, np.full(2, top), ())] if size > 40.0 else []
        got, _l, _t = world(tmp_path, [("deck", 45, 0, 0.0, False), ("hall", 105, 0, 100.0, True)],
                            [(0, 0.0, 100.0), (1, 150.0, 104.0), (2, 200.0, 97.0)], roads=roads,
                            deck=SPAN + HALL, hall=HALL)
        return next((p.z, p.how) for p in got.placed if p.name.startswith("deck"))
    assert (height(170.0), height(300.0)) == ((97.0, "his level"), (100.0, "his level"))
    assert height(170.0, 12.0) == (92.0, "his level")


def test_a_taxiway_bridge_is_a_group_of_its_own_with_what_rides_on_it(tmp_path):
    """Owner 2026-12-18T06:28Z (O1), RULINGS 2026-12-19a: a bridge with both ends
    on land stands by them, though it touches a hall and stands on his ground;
    a mast on its deck goes with it, every row at one shift."""
    def ends(_dsf, _rows, xy, size):
        return [(low, np.array([(xy[0] + e, 0.0), (xy[0] + e, 5.0)]), np.full(2, 8.0))
                for low, e in (("right", -1.0), ("left", 61.0))] if size > 40.0 else []
    got, lines, text = world(
        tmp_path, [("deck", 20, 10, 92.0, True), ("hall", 0, 10, 96.0, True),
                   ("mast", 50, 4, 100.0, True), ("far", 85, 10, 104.0, True)],
        ends=ends, deck=[(-1, 5, 61, 10, 8.0, "walls")], hall=HALL, far=HALL,
        mast=[(0, 0, 3, 3, 12.0, "walls"), (0, 0, 3, 3, 0.05)])
    deck, hall, mast, far = groups(got)
    assert deck == mast and len({deck, hall, far}) == 3
    assert {s.structure for s in got.ground()} == {hall, far}
    names = [p.name for p in got.placed]
    assert [{names[t.a], names[t.b]} for t in got.ties] == [{"deck.obj", "mast.obj"}]
    assert any("authored_bridge_on_its_own: 1 " in ln for ln in lines)
    entry = seat_rows(got, dict.fromkeys(got.moving(), 0.0) | {deck: 7.0})["dsfs"][NAME]
    rows = {q.index: q.elevation for q in row_seats(entry, NAME, text)}
    assert rows == {0: 99.0, 1: 96.0, 2: 107.0, 3: 104.0}


def groups(g):
    return [p.group for p in sorted(g.placed, key=lambda p: p.rows)]


def test_two_halls_on_two_islands_are_two_groups(tmp_path):
    got, lines, _t = world(tmp_path, [("hall", 10, 30, 100.0, True), ("hall", 90, 30, 104.0, True)],
                           hall=HALL)
    assert len({s.structure for s in got.ground()}) == 2 and got.ties == ()
    assert len(set(groups(got))) == 2 and "2 island(s) in 2 group(s)" in lines[0]
    d = got.objects[NAME]
    assert sorted(d.fixed.values()) == [((0, 0),), ((1, 1),)] and d.joined == {}


@pytest.mark.parametrize("gap,sheet,wall,step,end,one", [
    (3.0, 7, False, 0.0, 199.0, True), (40.0, 7, False, 0.0, 199.0, False),
    (3.0, 8, False, 0.0, 199.0, False),
    (3.0, 7, True, 0.0, 199.0, False), (3.0, 7, False, -8.0, 198.0, False),
    (3.0, 7, False, -8.0, 166.0, False)])
def test_two_pieces_of_one_level_sheet_side_by_side_are_one_level(
        tmp_path, gap, sheet, wall, step, end, one):
    """KPHX 33.425725,-112.024572: a sheet he drew level, cut at a building, came
    out at two heights 0.5 m apart with nothing between them.  Not where the step
    fits, of another sheet, across a wall of his, nor of a sheet a storey off the
    survey (named; KPHX's car parks, 33.434144,-112.034845, stood 7 m up with
    the rail)."""
    def piece(n, x0, x1, of):
        q = shapely.box(x0, 0, x1, 40)
        return Shape("pad", n, n, tuple(q.exterior.coords[:-1]), (98.0,) * 4,
                     author_shape=of, cls="pad")
    x = end + gap                     # (``Dem`` steps at 199)
    ground = dc.replace(EMPTY, shapes=(piece(0, end - 40, end, 7), piece(1, x, x + 40, sheet)),
                        objects={NAME: DsfRows("s", 2, 2, {0: ((0, 0), (1, 1))})})
    drawn = dc.replace(EMPTY, shapes=(
        piece(0, end - 40, x + 40, 7) if sheet == 7 else piece(0, end - 40, end, 7),
        *([] if sheet == 7 else [piece(1, x, x + 40, sheet)]),
        *([Shape("wall", 0, 2, ((x - 1, -5.0), (x - 1, 45.0)), (98.0, 98.0))] if wall else [])))
    model(tmp_path / "hall.obj", *HALL)
    text = "OBJECT_DEF hall.obj\n" + "\n".join(
        f"OBJECT_MSL 0 {e} 10 98.0 0" for e in (end - 34, x + 10))
    got, lines = AL.grouped(ground, drawn, str(tmp_path), {NAME: text},
                            lambda lon, lat: (lon, lat), Dem(step), LAW, workers=1)
    assert (len({s.structure for s in got.ground()}) == 1) is one
    assert (len(set(groups(got))) == 1) is one
    assert any("authored_sheet_apart: 1 level sheet(s)" in ln for ln in lines) is (step != 0.0)


@pytest.mark.parametrize("slabs,one", [(ROOM, True), (FENCE, False)])
def test_a_room_between_two_halls_makes_one_group_and_a_fence_none(tmp_path, slabs, one):
    got, _l, _t = world(tmp_path, [("hall", 10, 30, 100.0, True), ("hall", 90, 30, 100.0, True),
                                   ("link", 30, 25, 100.0, True)], hall=HALL, link=slabs,
                        isles=((0, 0.0, 100.0), (1, 80.0, 100.0)))
    assert len({s.structure for s in got.ground()}) == (1 if one else 2)
    assert {(t.a, t.b) for t in got.ties if t.kind == "touch"} == ({(0, 2), (1, 2)} if one
                                                                  else set())


def spans(tmp_path, link=SPAN):
    """Two halls, each on its own island at 100 m, and ``link`` between them."""
    return world(tmp_path, [("hall", 10, 30, 100.0, True), ("hall", 90, 30, 100.0, True),
                            ("link", 30, 25, 100.0, True)], hall=HALL, link=link,
                 isles=((0, 0.0, 100.0), (1, 80.0, 100.0)))


def test_two_models_he_joined_are_one_where_x_plane_draws_them_apart(tmp_path):
    """KPHX's pier A1 and the end of its corridor, 33.437324,-112.001841: he drew
    them wall to wall; X-Plane's sphere draws the pier 0.4 % short, 0.11 m off."""
    got, _l, _t = world(tmp_path, [("pier", 100, 0, 100.0, True), ("cap", 100, 200, 100.0, True),
                                   ("far", 100, 221.5, 100.0, True)], (),
                        to_xy=lambda lon, lat: PlacedXY((lon, lat), (1.001, 0.996)),
                        pier=[(0, -200, 20, 0, 8.0, "walls")], cap=[(0, -20, 20, 0, 8.0, "walls")],
                        far=[(0, -20, 20, 0, 8.0, "walls")])
    pier, cap, far = groups(got)
    assert pier == cap != far and [t.kind for t in got.ties] == ["touch"]


def test_a_model_that_meets_no_other_over_his_ground_is_of_it(tmp_path):
    """KPHX's garage ramp, 33.436280,-111.997980: its walls, placed 0.2 m off the
    ramp and meeting no other model, had no height and no group."""
    at = {e: [(p.how, p.z, p.group) for p in world(
        tmp_path, [("hall", e, 30, 0.0, False)], [(0, 0, 100.0)], hall=HALL)[0].placed]
        for e in (-0.2, -19.0)}
    assert at == {-0.2: [("his level", 100.0, 0)], -19.0: []}


def test_what_stands_on_or_meets_a_pad_of_ours_goes_with_it():
    """KPHX's Terminal 4, whose pad rose 1.8 m under the control tower and past
    the foot of the garage ramp: both kept a shift of their own.  Not his ground a
    storey lower over the survey: he drew it all level."""
    def pad(n, of, x, *z):
        return Shape("pad", of, n, ((x, 0), (x + 40, 0), (x + 40, 40), (x, 40)), z)

    def tower(group, x, z):
        return Placed(NAME, (group,), "t", 0.0, 0.0, (x, 5.0), z, 0.0, 9.0, (x, 5.0), 0.0,
                      True, 0.0, "fixed", group)
    g = dc.replace(EMPTY, shapes=(
        pad(0, 0, 0, *[100.0] * 4),
        dc.replace(pad(1, 1, 40, 100.1, 106.0, 106.0, 100.1), cls="ramp"),
        pad(2, 2, -40, *[103.0] * 4)), added=frozenset({0}), placed=(
        tower(3, 10.0, 100.2), tower(4, 20.0, 104.0), tower(5, 90.0, 100.0)),
        objects={NAME: DsfRows("s", 6, 3, {k: ((k, k),) for k in (3, 4, 5)})})
    dem = SimpleNamespace(z_many=lambda x, _y: np.full(len(x), 100.0))
    low = SimpleNamespace(z_many=lambda x, _y: np.where(x < 40.0, 100.0, 90.0))
    assert [s.structure for s in AL.on_our_pads(g, low, LAW).shapes] == [0, 1, 2]
    got = AL.on_our_pads(g, dem, LAW)
    assert [s.structure for s in got.shapes] == [0, 0, 2]
    assert [p.group for p in got.placed] == [0, 4, 5]
    assert got.objects[NAME].fixed == {0: ((3, 3),), 4: ((4, 4),), 5: ((5, 5),)}
    bare = dc.replace(g, added=frozenset())
    assert AL.on_our_pads(bare, dem, LAW) is bare


@pytest.mark.parametrize("up,wall,cls,one", [
    (0.54, False, "level pad", True), (2.42, False, "level pad", False),
    (2.42, True, "level pad", False), (2.42, False, "sloped lot", True)])
def test_two_level_pads_with_a_bare_step_between_them_are_two(tmp_path, up, wall, cls, one):
    """KPHX 33.43095,-112.03603: slivers of a sheet 2.42 m over the industry lot
    they touch moved with it.  A wall model on the edge stands on the pad at the
    level of its foot; a hall that leans on the step stands on the lower."""
    def piece(n, x, z):
        return dc.replace(pad(n, x, z), cls=cls)
    ground = dc.replace(EMPTY, shapes=(piece(0, 0, 100.0), piece(1, 40, 100.0 + up)), objects={
        NAME: DsfRows("s", 2, 2, {0: ((0, 1),)})})
    model(tmp_path / "hall.obj", HALL[0], HALL[2])
    model(tmp_path / "wall.obj", (0, 0, 0.3, 9, 2.0, "walls"))
    text = "OBJECT_DEF hall.obj\nOBJECT_DEF wall.obj\n" + "\n".join((
        "OBJECT_MSL 0 20.2 10 100.0 0", f"OBJECT_MSL 1 {40.2 if wall else 30} 5 "
        f"{100.0 + up * wall} 0"))
    got, _lines = AL.grouped(ground, ground, str(tmp_path), {NAME: text},
                             lambda lon, lat: (lon, lat), Dem(), LAW, workers=1)
    low, high = (s.structure for s in sorted(got.ground(), key=lambda s: s.n))
    assert (low == high) is one
    assert groups(got) == [low, high if wall else low]


def test_a_long_span_joins_its_two_halls(tmp_path):
    """No body of the complex bends: the halls and the span are one group."""
    got, _l, _t = spans(tmp_path)
    assert groups(got) == [0, 0, 0] and {s.structure for s in got.ground()} == {0}


# ── a kerb follows the ground (owner RULINGS 2026-12-04d, 22e) ──────────

#: a kerb 0.4 m high and 200 m long, its foot 0.26 m in his ground
KERB = [(0, 0, 200, 0.3, 0.4, "walls")]


def lain(tmp_path, monkeypatch, ours=100.3, kerb=KERB, turn="", more=()):
    """A kerb that starts under a hall on his ground A and ends on his ground B,
    none of his kept between, our solved ground there at ``ours``; A moved
    +0.6, B not.  ``(ground, its log, the sidecar's rows, the kerb as drawn less
    as authored at points, bent_splits)``."""
    from auto_patch_v2.constraints import authored_ground as CG
    rows = [("kerb", 5, 30, 99.74, True)]
    rows += [("hall", 5, 38, 100.0, True), ("hall", 175, 38, 100.0, True), *more]
    isles = ((0, 0.0, 100.0), (1, 170.0, 100.0))
    model(tmp_path / "kerb.obj", *kerb)
    if turn:
        with (tmp_path / "kerb.obj").open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(turn)
    names = ["kerb", "hall", *(["sign"] if more else [])]
    model(tmp_path / "hall.obj", *HALL)
    text = "\n".join([f"OBJECT_DEF {n}.obj" for n in names] + [
        f"OBJECT_MSL {names.index(n)} {e} {no} {h} 0" for n, e, no, h, _f in rows])
    kept = Ground("", "f", "", tuple(pad(*i) for i in isles), {NAME: DsfRows(
        "s", len(rows), len(rows), {0: ((0, len(rows) - 1),)})}, outlines=(), low=((NAME, 0),))
    whole = dc.replace(kept, shapes=(Shape("pad", 0, 0, ((-10, 0), (240, 0), (240, 40), (-10, 40)),
                                           (100.0,) * 4),))
    got, lines = AL.grouped(kept, whole, str(tmp_path), {NAME: text}, lambda lon, lat: (lon, lat),
                            Dem(), LAW, workers=1)
    monkeypatch.setattr(CG, "_ours", lambda _pm, _z, xy, _dem: np.full(len(xy), ours))
    of = {s.structure: 0.6 if s.n == 0 else 0.0 for s in got.ground()}
    rec = CG._lying(None, got, of, None, LAW, lambda x, y: (y, x), None)
    entry = seat_rows(got, of, None, rec)["dsfs"][NAME]
    return got, "".join(lines), rec, entry, bent_splits(
        entry, row_seats(entry, NAME, text), str(tmp_path)), of


@pytest.mark.parametrize("ours", [100.3, 98.0])
def test_a_kerb_follows_the_ground_under_it(tmp_path, monkeypatch, ours):
    """KMRY's planted island, 36.5884,-121.8545: one kerb model 1 km long moved
    0.65 m with the terminal and stood 0.4 m over the ground.  Bent it stands
    as deep in his ground as he drew it, whatever that ground moved by, and in
    ours between; where ours steps it goes into the higher side by its cap, and
    never stands clear.  Nothing else of the pack moves otherwise for it."""
    got, line, rec, entry, (seats, splits, files, stiff), of = lain(tmp_path, monkeypatch, ours)
    assert "1 low model(s) 8 m wide or more follow the ground" in line
    assert not stiff and [s.index for s in seats] == [1, 2] and len(files) == 1
    assert {s.index: s.elevation for s in seats} == {1: 100.6, 2: 100.0}
    (tmp_path / "bent.obj").write_text(files[0].text, encoding="utf-8", newline="\n")
    now, was = (parse_obj8(str(tmp_path / f"{n}.obj")) for n in ("bent", "kerb"))
    assert len(now.vertices) == len(was.vertices) and len(now.solid) == len(was.solid)
    move = splits[0].bodies[0].msl_z + now.vertices[:, 1] - 99.74 - was.vertices[:, 1]
    west = was.vertices[:, 0] < 1.0
    assert np.allclose(move[west], 0.6, atol=0.05) and np.allclose(move[~west], 0.0, atol=0.05)
    (b,), (r,) = got.lying, rec
    moves = np.array(r["moves_mm"]) / 1000.0
    g = b._graph.tocoo()
    assert (np.abs(moves[g.row] - moves[g.col]) / g.data).max() < 1.02
    x = b.at_xy[:, 0]
    to = np.where(x < 40.0, 0.6, np.where(x > 170.0, 0.0, ours - 100.0))
    assert (moves <= to + 0.001).all()
    far = np.abs(x[:, None] - [40.0, 170.0]).min(axis=1) > 25.0
    assert np.allclose(moves[far], to[far], atol=0.05)
    # the ground, the groups and the shifts know nothing of it
    flat = dc.replace(got, lying=(), low=())
    assert (flat.shapes, flat.moving(), flat.placed) == (got.shapes, got.moving(), got.placed)
    law = ground_fit_figures(LAW)
    assert ground_fit(flat, Dem(), **law) == ground_fit(got, Dem(), **law)
    rigid = seat_rows(got, of)["dsfs"][NAME]

    def rows(e):
        return {r: m for a, z, m in e["runs"] for r in range(a, z + 1) if r > 0}
    assert rows(entry) == rows(rigid) == {1: 0.6, 2: 0.0}


def test_what_rides_on_a_kerb_goes_with_it(tmp_path, monkeypatch):
    """KMRY's sign 12 stands on the kerb and on nothing else; a second one
    stands on the first."""
    model(tmp_path / "sign.obj", (0, 0, 1, 0.3, 2.0, "walls"))
    got, _l, (r,), entry, (_s, splits, _f, stiff), _of = lain(
        tmp_path, monkeypatch, more=[
            ("sign", 105, 30, 100.14, True), ("sign", 105.5, 30, 102.14, True)])
    assert [got.placed[k].name for k in r["models"]] == [
        "kerb.obj", "sign.obj", "sign.obj"] and not stiff
    assert [s.bodies[0].msl_z for s in splits][1:] == pytest.approx([100.44, 102.44], abs=0.01)


@pytest.mark.parametrize("long, wide, more, one", [
    (600, 8, (), False), (150, 8, (), True), (600, 80, (), False),
    (600, 8, [("hall", 300, 24.5, 100.0, True)], True)])
def test_a_long_track_between_two_grounds_bends_and_joins_neither(
        tmp_path, long, wide, more, one):
    """KPHX's Sky Train, 33.43518,-112.01294: 1 km of track held up at both ends put
    the west station and the road bridges by it at the terminals' height.  Too
    short for a storey at a rail's grade, or with a building on ground of his on its
    way, it joins them as any model does; not for a building at its end (its next one,
    wide)."""
    far = 20 + long
    got, _l, _t = world(
        tmp_path, [("hall", 0, 25, 100.0, True), ("track", 20, 25, 100.0, True),
                   ("hall", far, 25, 104.0, True), *more],
        [(0, -20.0, 100.0), (1, far, 104.0), *((2, 290.0, 100.0) for _ in more)], hall=HALL,
        track=[(0, 5, long, 5 + wide, 7.0), (0, 5, long, 5 + wide, 8.0, "walls")])
    west, track, east = groups(got)[:3]
    assert (west == east) == one and track in (west, east)
    if one:
        assert got.lying == ()
        return
    (b,), of = got.lying, {west: 1.0, east: -2.0}
    assert {k for *_xy, k in b.ends} == {west, east} and b.structure == track
    moves, grade = b.between(of)
    x = b.at_xy[:, 0]
    assert grade == pytest.approx(3.0 / 600.0, rel=0.02)
    assert np.allclose(moves, 1.0 - 3.0 * np.clip((x - 20.0) / 600.0, 0.0, 1.0), atol=0.06)
    assert {t.kind for t in got.ties} == {"touch"} and len(got.ties) == 2


@pytest.mark.parametrize("east", [97.3, 98.4, 101.0])
def test_a_long_track_bends_between_the_grounds_it_stands_on(tmp_path, east):
    """KPHX's 24th Street station, 33.43143,-112.03764: 1.2 km of track on a rail bed
    and on the station's slab, less than a storey apart over the survey, held the one
    0.7 m over its ground and the other 0.8 m under it.  Each keeps its own level; what
    he left on the track alone rides on it; and the hall it runs into, less than a
    storey from the slab, holds it not."""
    class Two(Dem):
        def z_many(self, x, _y):
            return np.where(np.asarray(x) < 200.0, 97.0, east)
    got, _l, _t = world(
        tmp_path, [("hall", 0, 25, 100.0, True), ("track", 20, 25, 100.0, True),
                   ("hall", 620, 25, 102.0, True), ("hall", 480, 20, 108.0, True)],
        [(0, 0.0, 100.0), (1, 620, 102.0), (2, 300.0, 100.0)], dem=Two(), hall=HALL,
        track=[(0, 5, 600, 13, 0.0), (0, 5, 600, 13, 8.0, "walls")])
    bed, end, slab = (s.structure for s in got.ground())
    if east == 97.3:
        assert groups(got) == [bed] * 4 and bed == slab == end and got.lying == ()
        return
    (b,) = got.lying
    assert bed != slab and slab != end
    assert [k for *_xy, k in b.ends] == [bed, bed, slab, slab]
    assert [k for k, _axes in b.frames] == [1, 3]
    moves, grade = b.between({bed: -3.0, slab: -1.6})
    x = b.at_xy[:, 0]
    assert np.allclose(moves, np.interp(x, [40.0, 300.0], [-3.0, -1.6]), atol=0.02)
    assert grade == pytest.approx(1.4 / 260.0, rel=0.02)


def test_what_a_long_track_passes_holds_it_not(tmp_path):
    """KPHX's Sky Train under the freeway, 33.43143,-112.03764: the bridge it passes
    held it, and the station with it, 6 m over the ground, its rails in the
    bridge's deck.  It goes with the station at its end alone."""
    got, _l, _t = world(
        tmp_path, [("hall", 0, 25, 100.0, True), ("track", 20, 25, 100.0, True),
                   ("hall", 440, 24.5, 104.0, True)],
        [(0, -20.0, 100.0), (1, 430, 104.0)], hall=HALL,
        track=[(0, 5, 600, 13, 7.0), (0, 5, 600, 13, 8.0, "walls")])
    station, track, bridge = groups(got)
    assert station == track != bridge and got.lying == ()
    assert [{t.a, t.b} for t in got.ties] == [{0, 1}]


def test_a_wheel_stop_and_a_kerb_that_fits_keep_one_seat(tmp_path, monkeypatch):
    got, _l, rec, entry, bent, of = lain(tmp_path, monkeypatch, kerb=[(0, 0, 3, 0.3, 0.2, "walls")])
    assert got.lying == () and rec == [] and "bends" not in entry and bent[1] == ()
    got, _l, rec, entry, bent, of = lain(tmp_path, monkeypatch, 100.6, kerb=[
        (0, 0, 100, 0.3, 0.4, "walls")])
    assert len(got.lying) == 1 and rec == [] and entry == seat_rows(got, of)["dsfs"][NAME]


def test_a_standing_wall_follows_no_ground(tmp_path, monkeypatch):
    """KPHX's trench wall at 33.43475,-112.00366: one level each side of it."""
    got, _l, rec, _e, bent, _of = lain(
        tmp_path, monkeypatch, 98.0, kerb=[(0, 0, 200, 0.3, 4.0, "walls")])
    assert len(got.stood) == 1 and got.lying == () and rec == [] and bent[1] == ()


def test_a_low_model_with_moving_parts_is_not_bent_and_is_counted(tmp_path, monkeypatch):
    got, line, rec, _e, bent, _of = lain(
        tmp_path, monkeypatch, turn="ANIM_begin\nANIM_rotate 0 1 0 0 90 sim/x\n"
        "TRIS 0 3\nANIM_end\n")
    assert got.lying == () and rec == [] and bent[1] == ()
    assert "authored_link_stiff: 1 low model(s) with moving parts" in line


def test_the_move_of_a_body_is_read_along_it_where_no_ground_is_known():
    x = np.arange(41)
    b = Bend(0, (0.0, 0.0), 2.0, np.c_[x, 0 * x], np.full(41, 0.1))
    to = np.where(x == 0, 0.0, np.where(x == 40, 1.0, np.nan))
    assert np.allclose(b.follow(to), x / 40.0, atol=1e-6)
    assert np.isnan(b.follow(np.full(41, np.nan))).all()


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
    """A ramp holds its two pads together."""
    ramp = dc.replace(pad(2, 40.0, 102.0), kind="floor", z=(104.0, 104.0, 100.0, 100.0))
    monkeypatch.setattr(Ground, "links", lambda self, _law: (
        {"kind": "ramp", "shape": 2, "low": 0, "high": 1, "grade": 0.1, "cap": 0.2},))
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
    wall, = got.stood               # (its two sides are read with the map: author_pads._at_walls)
    x0, y0, x1, y1 = wall.pieces[0].bounds
    assert (x0, x1) == (pytest.approx(29.0), pytest.approx(91.0))
    assert y1 - y0 == pytest.approx(0.05, abs=1e-4) and wall.height_m == pytest.approx(4.0)


@pytest.mark.parametrize("model", [FENCE, HALL, SPAN])
def test_a_fence_a_hall_and_a_span_are_no_wall(tmp_path, model):
    got, _l, _t = world(tmp_path, [("m", 5, 5, 100.0, True)], m=model)
    assert len(got.placed) == 1 and got.stood == ()

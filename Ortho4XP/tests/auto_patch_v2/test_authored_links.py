"""What of a pack's authored ground and models belongs together (owner RULINGS
2026-12-22b to 22f): made-up models on two made-up islands of his ground."""
from __future__ import annotations

import dataclasses as dc

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport import authored_links as AL
from auto_patch_v2.airport import pack_models as PM
from auto_patch_v2.airport.authored_ground import bent_splits, modelled, row_seats, seat_rows
from auto_patch_v2.airport.obj8 import parse_obj8
from auto_patch_v2.geom.authored_ground import Bend, DsfRows, Ground, Shape
from auto_patch_v2.law import Law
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
          ends=lambda *_model: (), **models):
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
                            ends=ends, workers=1)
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
            return [("left", line + (e, 0.0), np.full(2, top)) for e in (-1.0, 61.0)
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


def test_a_bridge_he_fixed_in_the_ground_meets_it_at_its_ends(tmp_path):
    """KDFW's taxiway bridges at 32.8911,-97.0599 and 32.8895,-97.0599: fixed so
    low that the road under them ran through their girders, 6.7 and 5.9 m under
    their taxiways.  Such a deck stands where its ends meet the ground, his that
    we keep before our survey clear of the cut's banks, every row of it; one
    with any room under it keeps the height he gave it."""
    class Cut(Dem):
        """The road at 90 m, banks 3 m down at the ends of the deck."""

        def z_many(self, x, _y):
            return np.interp(np.asarray(x, float), [94, 99, 105, 155, 161, 166],
                             [97.0, 94.0, 90.0, 90.0, 94.0, 97.0])

    def ends(_dsf, _rows, xy, size):
        return [(low, np.array([(xy[0] + e, 10.0), (xy[0] + e, 15.0)]), np.full(2, 8.0))
                for low, e in (("right", -1.0), ("left", 61.0))] if size > 40.0 else []

    def at(height, *kept, drawn=()):
        isles = ((0, 0.0, 100.0), *kept)
        got, lines, text = world(
            tmp_path, [("deck", 100, 20, height, True), ("rail", 100, 20, height, True),
                       ("hall", 10, 10, 100.0, True)], isles=isles, dem=Cut(), ends=ends,
            drawn=dc.replace(EMPTY, shapes=tuple(pad(*i) for i in (*isles, *drawn))),
            deck=SPAN, rail=FENCE, hall=HALL)
        p, = (p for p in got.placed if p.name.startswith("deck"))
        assert p.rows == (0, 1)
        assert any("in_the_ground" in ln for ln in lines) == (p.how == "its ends")
        entry = seat_rows(got, dict.fromkeys(got.moving(), 0.5))["dsfs"][NAME]
        rows = {q.index: q.elevation for q in row_seats(entry, NAME, text)}
        assert rows[0] == rows[1] == pytest.approx(p.z + 0.5) and rows[2] == 100.5
        return p.how, p.z
    # (the taxiway comes down from 97 m, 6 m of bank away, at its 1.5 %)
    assert at(82.0) == ("its ends", 88.91)
    assert at(82.0, (2, 60.0, 99.0)) == ("its ends", 91.0)
    assert at(82.0, drawn=((2, 60.0, 99.0),)) == ("its ends", 88.91)
    assert at(84.0) == ("fixed", 84.0)


def groups(g):
    return [p.group for p in sorted(g.placed, key=lambda p: p.rows)]


def test_two_halls_on_two_islands_are_two_groups(tmp_path):
    got, lines, _t = world(tmp_path, [("hall", 10, 30, 100.0, True), ("hall", 90, 30, 104.0, True)],
                           hall=HALL)
    assert len({s.structure for s in got.ground()}) == 2 and got.ties == ()
    assert len(set(groups(got))) == 2 and "2 island(s) in 2 group(s)" in lines[0]
    d = got.objects[NAME]
    assert sorted(d.fixed.values()) == [((0, 0),), ((1, 1),)] and d.joined == {}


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
    from auto_patch_v2.constraints import authored_ground as CG
    flat = dc.replace(got, lying=(), low=())
    assert (flat.shapes, flat.moving(), flat.placed) == (got.shapes, got.moving(), got.placed)
    assert CG._terrain(flat, LAW, type("A", (), {"dem": Dem()})) == CG._terrain(
        got, LAW, type("A", (), {"dem": Dem()}))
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
    stood, = got.stood              # (and the ground ends at it: author_pads._up_to_walls)
    assert stood.structure == 0 and stood.thick == pytest.approx(0.05, abs=1e-4)
    assert sorted(x for x, _y in stood.ends) == [pytest.approx(29.0), pytest.approx(91.0)]


@pytest.mark.parametrize("model", [FENCE, HALL, SPAN])
def test_a_fence_a_hall_and_a_span_are_no_wall(tmp_path, model):
    got, _l, _t = world(tmp_path, [("m", 5, 5, 100.0, True)], m=model)
    assert len(got.placed) == 1 and got.stood == ()


# ── a pack that ships no file (owner RULINGS 2026-12-22h) ────────────────

def bare(tmp_path, rows, dem=None, **models):
    """:func:`world` with no ground of his: the record made from the models."""
    for name, slabs in models.items():
        model(tmp_path / f"{name}.obj", *slabs)
    names = list(models)
    text = "\n".join([f"OBJECT_DEF {n}{'' if '.' in n else '.obj'}" for n in names] + [
        f"OBJECT_{'MSL' if fixed else 'AGL'} {names.index(n)} {e} {no} {h} 0"
        for n, e, no, h, fixed in rows])
    dsf = tmp_path / NAME
    dsf.parent.mkdir(parents=True)
    dsf.write_text(text)
    ground = modelled(str(tmp_path), {NAME: text})
    assert ground.outlines == () and not ground.stated and not ground.shapes
    got, lines = AL.grouped(ground, ground, str(tmp_path), {NAME: text},
                            lambda lon, lat: (lon, lat), dem or Dem(), LAW, workers=1)
    return got, lines, text


def test_with_no_file_fixed_models_keep_their_heights_and_touching_ones_are_one(tmp_path):
    got, _l, _t = bare(tmp_path, [("hall", 10, 30, 100.0, True), ("hall", 30, 30, 101.0, True),
                                  ("hall", 90, 30, 104.0, True)], hall=HALL)
    a, b, c = groups(got)
    assert a == b != c
    assert [p.level for p in sorted(got.placed, key=lambda p: p.rows)] == [100.0, 101.0, 104.0]
    # (none is his to pin: what stands on one level is a building pad of ours)
    assert got.unstated() == {a: 1.0, c: 0.0}


def test_with_no_file_a_model_over_the_ground_takes_the_level_beside_it(tmp_path):
    # (the survey is 3 m under his level all over: the fixed hall says which)
    got, _l, _t = bare(tmp_path, [("hall", 10, 30, 99.0, True), ("hall", 30, 30, 0.0, False)],
                       hall=HALL)
    a, b = sorted(got.placed, key=lambda p: p.rows)
    assert a.group == b.group and b.z == pytest.approx(99.0, abs=0.01)


def test_with_no_file_and_no_height_a_touching_set_stands_on_our_ground(tmp_path):
    got, _l, _t = bare(tmp_path, [("hall", 10, 30, 0.0, False), ("hall", 30, 30, 0.0, False)],
                       dem=Dem(1.0), hall=HALL)
    assert len(set(groups(got))) == 1 and {p.how for p in got.placed} == {"our ground"}
    assert {p.z for p in got.placed} == {98.0}


@pytest.mark.parametrize("low,kind", [(0.0, "touch"), (3.0, "joint")])
def test_a_joint_is_two_that_touch_on_ground_a_storey_apart(tmp_path, low, kind):
    # (a floor on one side meets nothing but a wall on the other: nothing says
    # they were drawn at one height)
    got, lines, _t = bare(tmp_path, [("tall", 178, 30, 0.0, False), ("deck", 199, 30, 0.0, False)],
                          dem=Dem(low), tall=[(0, 0, 21, 20, 8.0, "walls")],
                          deck=[(0, 0, 20, 20, 1.5), (0, 0, 20, 20, 4.2)])
    # (two that part and touch nothing else stand on our ground, in no group)
    assert [t.kind for t in got.ties] == (["touch"] if kind == "touch" else [])
    assert len(got.placed) == (2 if kind == "touch" else 0)
    assert any(ln.startswith("authored_joint: 1 pair") for ln in lines) == (kind == "joint")


class Hill:
    """Our survey climbs 1 m in 10 to the east."""

    def z_many(self, x, _y):
        return 97.0 + 0.1 * np.asarray(x)


@pytest.mark.parametrize("dem,follows", [(Hill(), True), (Dem(), False)])
def test_with_no_file_a_long_kerb_follows_the_ground_and_a_ramp_over_it_does_not(
        tmp_path, dem, follows):
    # (a kerb drawn to a slope: ten slabs, each 0.5 m over the last)
    kerb = [(5 * k, 0, 5 * k + 5, 2, 0.5 * k + 0.2) for k in range(16)]
    got, lines, _t = bare(tmp_path, [("kerb", 10, 30, 98.0, True)], dem=dem, kerb=kerb)
    assert len(got.lying) == follows
    if follows:
        (b,) = got.lying
        on = np.isfinite(b.his)
        assert np.abs(b.his[on] - (98.0 + 0.1 * (b.at_xy[on, 0] - 10.0))).max() < 0.8


def test_rows_of_no_file_of_the_pack_are_counted(tmp_path):
    got, lines, text = bare(tmp_path, [("hall", 10, 30, 100.0, True)], hall=HALL)
    text = text.replace("OBJECT_DEF hall.obj", "OBJECT_DEF hall.obj\nOBJECT_DEF a.agp\n"
                        "OBJECT_DEF lib/b.obj") + "\nOBJECT 1 5 5 0\nOBJECT 2 5 5 0"
    _g, lines = AL.grouped(modelled(str(tmp_path), {NAME: text}), got, str(tmp_path),
                           {NAME: text}, lambda a, b: (a, b), Dem(), LAW, workers=1)
    assert any("1 .agp row(s), 1 .obj row(s)" in ln for ln in lines)


class Step:
    """Our survey: ``low`` west of 30, ``high`` east of it, over ``smear`` m."""

    def __init__(self, low, high, smear):
        self.low, self.high, self.smear = low, high, smear

    def z_many(self, x, _y):
        t = np.clip((np.asarray(x) - 30.0) / self.smear + 0.5, 0.0, 1.0)
        return self.low + t * (self.high - self.low)


#: a hall 20 m wide with a wall 0.4 m thick on along its east side, 30 m long
WALLED = [(0, 0, 20, 20, 8.0, "walls"), (0, 0, 20, 20, 4.0), (19.6, 0, 20, 30, 8.0, "walls")]


@pytest.mark.parametrize("why,name,low,high,smear,walls", [
    ("the ground steps at it", "hall", 97.0, 103.0, 6.0, 1),
    ("one level on both its sides", "hall", 97.0, 97.0, 6.0, 0),
    ("a slope a bank can take", "hall", 97.0, 99.0, 30.0, 0),
    ("it ends under half way up", "hall", 97.0, 120.0, 6.0, 0),
    ("a fence", "fence", 97.0, 103.0, 6.0, 0)])
def test_with_no_file_an_upright_face_between_two_levels_is_a_wall(
        tmp_path, why, name, low, high, smear, walls):
    """Owner 2026-12-23: a wall with a clear difference in height on its two
    sides is a retaining wall; the ground is flush at the two levels."""
    got, _l, _t = bare(tmp_path, [(name, 10.2, 0, 97.0, True)], dem=Step(low, high, smear),
                       **{name: WALLED})
    assert len(got.stood) == walls, why
    for w in got.stood:
        assert w.structure == groups(got)[0] and w.reach >= 0.5 * smear
        assert sorted(y for _x, y in w.ends) == [pytest.approx(-30.0, abs=0.01), pytest.approx(
            0.0, abs=0.01)] and all(x == pytest.approx(30.0, abs=0.3) for x, _y in w.ends)
        z = np.sort(np.array(w.sides), axis=1)
        assert np.ptp(z[:, 1] - z[:, 0]) < 0.01 and z[0, 1] - z[0, 0] == pytest.approx(6.0)


def test_the_faces_of_a_wall_are_one_run_and_a_door_does_not_end_it():
    def face(x, y0, y1):
        q = np.array([(x, y0, 0.0), (x, y1, 0.0), (x, y1, 5.0), (x, y0, 5.0)])
        return q[[0, 1, 2, 0, 2, 3]].reshape(2, 3, 3)
    t = np.concatenate([face(0.0, 0.0, 12.0), face(0.4, 0.0, 12.0), face(0.0, 12.9, 20.0),
                        face(0.0, 40.0, 45.0), face(9.0, 0.0, 4.0)])
    (xy, foot, top), = PM._upright_runs(t, 10.0, 1.0, 2.0)
    assert np.hypot(*(xy[-1] - xy[0])) == pytest.approx(20.0)
    assert (foot == 0.0).all() and (top == 5.0).all()


@pytest.mark.parametrize("own,bridges", [(None, [1, 2]), (True, []), (False, [2])])
def test_a_road_bridge_of_ours_stands_where_no_model_of_his_does(monkeypatch, own, bridges):
    """A pack that states its ground takes none of ours; one read off its models
    none where a model of his spans the road."""
    from auto_patch_v2.planar import road_bridge_gen as RB
    ours = tuple({"id": k, "span_xy": shapely.box(x, 0, x + 10, 5).exterior.coords[:-1]}
                 for k, x in ((1, 0), (2, 50)))
    monkeypatch.setattr(RB, "_road_bridges", lambda *_a: (ours, []))
    monkeypatch.setattr(RB, "_densified", lambda ways, _bs: ways)
    deck = Shape("deck", 0, 0, tuple(shapely.box(5, -5, 20, 20).exterior.coords[:-1]),
                 (9.0,) * 4, (9.0,) * 4, derived=True)
    ground = None if own is None else Ground("", "" if not own else "f", "", (deck,), {},
                                             outlines=(), stated=own)
    field, notes = dc.make_dataclass("A", ["authored_ground", "road_bridges", "osm_ways"])(
        ground, (), ()), []
    got = RB.attach_road_bridges(field, LAW, notes)
    assert [b["id"] for b in got.road_bridges] == bridges
    assert len(notes) == (own is False)


#: two walls down a trench, 60 m long, their tops at the ground
TRENCH = [(0, 0, 60, 0.4, -7.0, "walls"), (0, 12, 60, 12.4, -7.0, "walls")]
#: as deep, but a building: it goes up
CELLAR = [*TRENCH, (0, 0, 60, 12, 9.0, "walls"), (0, 0, 60, 12, 4.0)]


#: the same with its zero by the road at the bottom
BELOW = [(0, 0, 60, 0.4, 6.0, "walls"), (0, 12, 60, 12.4, 6.0, "walls")]


class Dip(Dem):
    """A road 6 m down where the model has its zero."""

    def z_many(self, x, y):
        near = np.hypot(np.asarray(x) - 10.0, np.asarray(y) - 24.0)
        return super().z_many(x, y) - 6.0 * (near < 7.0)


@pytest.mark.parametrize("what,cut", [(TRENCH, True), (CELLAR, False), (BELOW, True)])
def test_with_no_file_a_model_that_lies_in_the_ground_is_known_though_alone(
        tmp_path, what, cut):
    """Its cut is read off it, so it is no loose one that stands on our ground
    -- which would be the trench's floor."""
    got, _l, _t = bare(tmp_path, [("deep", 10, 24 if what is BELOW else 30, 0.0, False)],
                       Dip() if what is BELOW else None, deep=what)
    assert got.sunk == (((NAME, 0, "dsf:obj0"),) if cut else ())
    assert len(got.placed) == int(cut)


CLOCK = "ANIM_trans 0 0 0 0 0 -9 0 1 sim/time/total_running_time_sec"


def driven(path, drive=CLOCK):
    """The model at ``path`` with all of it driven."""
    head, tris = path.read_text(encoding="utf-8").split("TRIS", 1)
    path.write_text(f"{head}ANIM_begin\n{drive}\nTRIS{tris}\nANIM_end\n", encoding="utf-8",
                    newline="\n")


@pytest.mark.parametrize("make,over,tie", [(world, 0.0, "touch"), (bare, 7.0, "ride")])
def test_what_a_clock_drives_goes_with_its_track(tmp_path, monkeypatch, make, over, tie):
    """With a file the track gives it its height too (MEASURED KPHX: a train
    placed over the ground, 16 m up on its track, was left on our ground, 0.8 m
    over the rails); with none it only moves with what it touches."""
    plain = model

    def moved(path, *slabs):
        plain(path, *slabs)
        if path.stem == "train":
            driven(path)
    monkeypatch.setitem(globals(), "model", moved)
    got, _l, *_t = make(tmp_path, [("track", 91, 20, 104.0, True), ("train", 111, 20, over, False)],
                        track=HALL, train=HALL)
    assert [(p.name, p.z) for p in got.placed] == [("track.obj", 104.0), ("train.obj", 104.0)]
    assert len(set(groups(got))) == 1 and [t.kind for t in got.ties] == [tie]


@pytest.mark.parametrize("drive,halls", [
    (CLOCK, 2),
    ("ANIM_trans 0 0 0 0 0 0 0 1 no_ref", 1)])
def test_what_a_clock_drives_joins_no_two_halls(tmp_path, drive, halls):
    """Read at rest, a part that moves stands where nothing says it is drawn
    (MEASURED HECA: walkers made one group of three halls)."""
    rows = [("hall", 10.2, 0, 97.0, True), ("mover", 30.2, 0, 97.0, True),
            ("hall", 50.2, 0, 97.0, True)]
    bare(tmp_path, rows, hall=HALL, mover=HALL)
    driven(tmp_path / "mover.obj", drive)
    text = "\n".join(["OBJECT_DEF hall.obj", "OBJECT_DEF mover.obj"] + [
        f"OBJECT_MSL {int(m == 'mover')} {e} {no} {h} 0" for m, e, no, h, _f in rows])
    g = modelled(str(tmp_path), {NAME: text})
    got, _l = AL.grouped(g, g, str(tmp_path), {NAME: text}, lambda lon, lat: (lon, lat), Dem(),
                         LAW, workers=1)
    west, _mover, east = groups(got)
    assert len({west, east}) == halls
    assert sum(t.kind == "touch" for t in got.ties) == 2 * (halls == 1)

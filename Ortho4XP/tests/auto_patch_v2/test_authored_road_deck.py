"""A road's bridge drawn as a model ends flush with the road at both its ends, and what
runs under it keeps its grade (docs/SEATING-CONTRACT.md C4).  A deck 60 m long, 6 m over a
road, the survey at its ends 0.7 and 2.1 m off it: neither end was taken, as they were not
off it alike.  Made up; nothing of a pack."""
from __future__ import annotations

import dataclasses as dc
from types import SimpleNamespace as N

import authored_world as AW
import numpy as np
import pytest
import shapely
from auto_patch_v2.airport import authored_ground as AG
from auto_patch_v2.airport import underside_grid as UG
from auto_patch_v2.geom.authored_ground import Ground, Placed, Shape
from auto_patch_v2.law import Law
from auto_patch_v2.model.airport import OsmWay
from test_authored_ground import _native
from test_underside_grid import model

LAW = Law.for_airport(AW.ICAO)
#: the deck's middle in the made-up airport, south of its runway
LON, LAT = 20.0040, 9.99847
OFF = pytest.mark.parametrize("off", [(-0.7, -2.1), (-2.1, -0.7), (0.7, 2.1), (0.7, -2.1)])
#: the deck, and one block under it wide enough to stand on
DECK, FOOT = (-5, -30, 5, 30, 6.0, 5.0), (-5, -12, 5, 12, 0.0)


def _ways(x=0.0, y=0.0, beyond=28):
    """A road over the deck, mapped as a bridge to ``beyond`` its middle, and one under it."""
    road = {"highway": "service"}
    for k, (tags, pts) in enumerate((
            ({**road, "bridge": "yes", "layer": "1"}, ((0, -28), (0, beyond))),
            (road, ((0, beyond), (0, 130))), (road, ((0, -28), (0, -130))),
            (road, ((-120, 0), (120, 0))))):
        yield OsmWay(-10 - k, "airport_small_roads", tuple((x + u, y + v) for u, v in pts),
                     False, tags)


def _rise(off):
    """The survey over the lower road: ``off`` the deck's top at its south and north end."""
    return lambda _x, y: np.select([np.asarray(y) < -20.0, np.asarray(y) > 20.0],
                                   [6.0 + off[0], 6.0 + off[1]], 0.0)


@pytest.mark.parametrize("off", [(-0.7, -2.1), (0.7, 2.1)])
def test_the_road_meets_the_deck_and_the_road_under_it_stays(tmp_path, monkeypatch, off):
    """The whole build of a pack with a height file, to the solved heights."""
    root = AW.pack(tmp_path, AW.outlined())
    AW.models(root)
    model(root / "objects" / "m5.obj", DECK)
    zero, dsf, at = AW.FIELD + 1.0, AW.DSF.as_posix(), {}

    def survey(to_xy):
        x, y = at["xy"] = to_xy(LON, LAT)
        return AW.Dem((*AW.box(to_xy), (x - 300, y - 300, x + 300, y - 20, 7.0 + off[0]),
                       (x - 300, y + 20, x + 300, y + 200, 7.0 + off[1]),
                       (x - 300, y - 19.99, x + 300, y + 19.99, 1.0)))
    was = AW.load_with_report

    def loaded(*of, **how):
        """(the sample has none of his ground by the deck: its model is placed here)"""
        a, rep = was(*of, **how)
        to_xy = a.frame.transformers()[0]
        dem, xy = survey(to_xy), at["xy"]
        text = (AW.FIX / "+10+020.dsf.fixture.text").read_text(encoding="utf-8")
        texts = {dsf: "\n".join(f"OBJECT 5 {LON} {LAT} 0.0" if ln.startswith("OBJECT_AGL 5")
                                else ln for ln in text.splitlines())}
        g = dc.replace(a.authored_ground, placed=(*a.authored_ground.placed, Placed(
            dsf, (5,), "m5.obj", LAT, LON, xy, zero, 5.0, 62.0, xy, 0.0, False, 0.0,
            "his ground", 9)))
        g = UG.with_pads(g, UG.undersides_of(str(root), texts, g, to_xy, float(
            LAW.tables.structures.building_pad.author_object_pad_m), 3.0), dem, 3.0, 20.0)
        ways, models = tuple(_ways(*xy)), AG.Models(g, str(root), texts, to_xy)
        return dc.replace(a, authored_ground=AG.bridged(
            g, models, lambda *_model: (), LAW, AG.landed(
            AG.road_ends(models, ways, LAW), g, ways, dem, LAW))), rep
    monkeypatch.setattr(AW, "load_with_report", loaded)
    monkeypatch.setattr(AW, "_roads", lambda to_xy, _south: _ways(*to_xy(LON, LAT)))
    w = AW.build(tmp_path, monkeypatch, doc=AW.outlined(), dem=survey)
    assert len(w.airport.authored_ground.bridge_ends) == 2
    # (a bridge alone stands at the middle of what it meets, and its deck with it)
    top = zero + 6.0 + w.pm.authored_shift[9]
    z = {(vx.xy[0] - at["xy"][0], vx.xy[1] - at["xy"][1]): float(w.z[v])
         for v, vx in w.pm.vertices.items()}
    for y in (-30.0, 30.0):
        end = {x: h for (x, y_), h in z.items() if abs(x) < 5.2 and abs(y_ - y) < 0.3}
        assert len(end) > 2 and max(end) - min(end) > 9.5
        assert max(abs(h - top) for h in end.values()) <= 0.1
    under = {q: h for q, h in z.items() if abs(q[0]) < 5.2 and abs(q[1]) < 29.0}
    assert max(under.values()) < top
    road = [h for q, h in z.items() if abs(q[0]) < 60.0 and abs(q[1]) < 18.0]
    # (none there: the ground is the survey itself)
    assert max((abs(h - zero) for h in road), default=0.0) <= 0.1


@OFF
def test_a_deck_of_a_pack_with_no_file_that_stands_on_a_block_has_both_its_ends(tmp_path, off):
    """Such a model is placed (``authored_links._from_models``), so it comes here."""
    g, _warn, _said = _native(tmp_path, rise=_rise(off), ways=tuple(_ways()),
                              deck=([DECK, FOOT], (0.0, 0.0)))
    assert sorted((round(e.pts[0][1]), min(e.z), max(e.z), e.meets) for e in g.bridge_ends) == [
        (-30, 106.0, 106.0, "road"), (30, 106.0, 106.0, "road")]


def test_the_end_of_a_piece_of_a_longer_bridge_stays_in_the_air():
    """One piece of a ramp: 0.2 m over the survey at its foot, 2.1 m up where the bridge is
    mapped on over the next piece.  Nothing is laid there."""
    ring = ((-5.0, -30.0), (5.0, -30.0), (5.0, 30.0), (-5.0, 30.0))
    ends = [(low, np.array([(-5.0, y), (5.0, y)]), np.full(2, 6.0), ring)
            for low, y in (("left", -30.0), ("right", 30.0))]
    model_ = N(dsf="", rows=(0,), xy=(0.0, 0.0), size=62.0, z=100.0, group=0)
    dem = N(z_many=lambda x, y: 100.0 + _rise((-0.2, -2.1))(x, y))

    def got(beyond):
        return len(AG.landed(lambda *_model: ends, Ground("", "", "", (), {}), tuple(
            _ways(beyond=beyond)), dem, LAW)(model_))
    assert (got(28), got(60)) == (2, 0)
    assert shapely.Polygon(ring).exterior.is_ccw


def test_a_deck_of_long_sloping_faces_has_both_its_ends():
    """KDFW 32.873452,-97.041172: two faces 110 m long that climb 4 m.  Each was held against
    the height of the way at its middle, so neither counted and the bridge had no ends."""
    a, b, c, d = (-5, -55, 0), (5, -55, 0), (5, 55, 4), (-5, 55, 4)
    got = AG._deck_ends(np.array([(a, b, c), (a, c, d)], float),
                        shapely.LineString([(0, -80), (0, 80)]), LAW, 1)
    assert sorted((round(float(xy[:, 1].mean())), round(float(np.median(z))))
                  for _low, xy, z, _ring in got) == [(-55, 0), (55, 4)]


@pytest.mark.parametrize("off, ends", [
    ((-2.3, -3.1), 2),          # KDFW 32.916237,-97.041374: less than a storey in the middle
    ((-3.2, -4.6), 0),          # KPHX's employee garage, 33.437129,-112.013832
])
def test_the_middle_of_its_ends_says_whether_a_bridge_comes_down(off, ends):
    ring = ((-5.0, -30.0), (5.0, -30.0), (5.0, 30.0), (-5.0, 30.0))
    got = [(low, np.array([(-5.0, y), (5.0, y)]), np.full(2, 6.0), ring)
           for low, y in (("left", -30.0), ("right", 30.0))]
    dem = N(z_many=lambda _x, y: 106.0 + np.where(np.asarray(y) < 0.0, *off))
    assert len(AG._landed(got, 100.0, Ground("", "", "", (), {}), dem, LAW,
                          last=lambda *_end: True)) == ends


@pytest.mark.parametrize("over, bridge", [
    (1.5, True),                # its rail
    (7.3, False),               # the top floor of the garage the ramp is drawn with
])
def test_a_building_drawn_with_its_ramp_is_no_bridge(over, bridge):
    """KPHX's employee garage, 33.437129,-112.013832: 4 ha stood on the ends of its ramp."""
    got = [("left", np.array([(-5.0, y), (5.0, y)]), np.array([0.0, z]), ()) for y, z in (
        (-30.0, 0.0), (30.0, 6.0))]
    top = np.array([[(-40, 0, 6 + over), (-20, 0, 6 + over), (-20, 20, 6 + over)]], float)
    ends = AG.of_bridges(N(driven=lambda _dsf, _rows, drawn=False: top[:len(top) * drawn]),
                         lambda *_model: got, LAW)
    assert ends("", (0,), (0.0, 0.0), 60.0) == (got if bridge else [])


def _strip(*line, wide=10.0):
    """The faces of a deck ``wide`` along the points ``(east, north, up)``."""
    p = np.array(line, float)
    d = np.gradient(p[:, :2], axis=0)
    n = np.c_[-d[:, 1], d[:, 0], 0.0 * d[:, 0]] / np.hypot(*d.T)[:, None] * wide / 2
    a, b = p + n, p - n
    return [t for k in range(len(p) - 1)
            for t in ((a[k], b[k], b[k + 1]), (a[k], b[k + 1], a[k + 1]))]


#: 200 m of a turn that climbs 9 m to its middle and comes down again
TURN = _strip(*((150 * np.sin(q), 150 - 150 * np.cos(q), 9 * np.sin(q / 1.3 * np.pi))
                for q in np.linspace(0.0, 1.3, 14)))
FORK = [*_strip((0, 0, 0), (40, 0, 0), wide=24), *_strip((30, 7, 0), (100, 20, 0)),
        *_strip((30, -7, 0), (100, -20, 0))]


@pytest.mark.parametrize("deck, hard, bridge, road, ends", [
    # KPHX 33.436166,-111.983526: no way is mapped over the deck, a road runs under it
    (TURN, 99, None, ((90, -60), (90, 160)), [(0, 0), (145, 110)]),
    (TURN, 0, None, ((90, -60), (90, 160)), []),                # (a canopy)
    (TURN, 99, None, ((-60, -90), (160, -90)), []),             # (it bridges nothing)
    # 33.437226,-111.984596: the way is mapped over the half that is hard to drive on
    (_strip((0, 0, 0), (60, 0, 3), (120, 0, 7)), 2, ((8, 0), (55, 0)), None, [(0, 0), (120, 0)]),
    # 33.437664,-112.034295: two that come together
    (FORK, 99, ((8, 7), (90, 18)), None, [(0, 0), (100, -20), (100, 20)]),
    # (roads that go round a hole: a net of them)
    (_strip((0, 0, 0), (90, 0, 0), (90, 90, 0), (0, 90, 0), (0, 0, 0)), 99, ((8, 0), (80, 0)),
     None, None),
])
def test_a_bridge_alone_has_its_ends_in_its_own_deck(deck, hard, bridge, road, ends):
    t = np.array(deck, float)
    ways = [OsmWay(-k, "airport_small_roads", line, False, tags) for k, (line, tags) in enumerate((
        (bridge, {"highway": "primary", "bridge": "yes"}), (road, {"highway": "primary"})), 1)
        if line]
    of = AG.road_ends(N(driven=lambda _d, _r, drawn=False: t if drawn else t[:hard]), ways, LAW)
    got = sorted((xy.mean(0).tolist(), float(np.ptp(z))) for _low, xy, z, _ring in of(
        "", (0,), (0.0, 0.0), 300.0))
    if ends is not None:
        assert [q for q, _z in got] == [pytest.approx(e, abs=2.5) for e in ends]
        assert all(z < 0.3 for _q, z in got)
    else:
        assert not AG._own_ends(t, [shapely.LineString(bridge)], [], [], LAW)


@pytest.mark.parametrize("how, his, twice", [
    ("its ends", False, False),     # KPHX BridgeEast5: seated 4 m over where the survey put it
    ("fixed", False, False),        # (alone: it moves as its two ends ask)
    ("its ends", True, False),      # (one with a complex)
    ("his level", True, True),      # (no bridge seated by its ends: as it was)
])
def test_a_bridge_seated_by_its_ends_is_no_more_where_the_survey_put_it(
        tmp_path, how, his, twice):
    """A deck on no patch is read where the survey at its origin puts it, of no structure:
    with its seat there were two, and the pad beside it was held under the lower.  What
    lies on the road below has no height but the survey's, and keeps it."""
    model(tmp_path / "deck.obj", DECK)
    model(tmp_path / "crate.obj", (-5, -6, 5, 6, 0.5))
    text = "OBJECT_DEF deck.obj\nOBJECT_DEF crate.obj\nOBJECT 0 0 0 0\nOBJECT 1 0 0 0"
    dem = N(z_many=lambda x, y: 100.0 + _rise((4.0, 4.0))(x, y))
    far = Shape("pad", 9, 0, ((200, 0), (240, 0), (240, 40), (200, 40)), (104.0,) * 4)
    g = Ground("", "", "", (far,) * his, {}, outlines=(), placed=(Placed(
        "a", (0,), "deck.obj", 0.0, 0.0, (0.0, 0.0), 104.0, 5.0, 62.0, (0.0, 0.0), 4.0,
        how == "fixed", 0.0, how, 9),))

    def to_xy(lon, lat):
        return lon, lat
    g = UG.with_pads(g, UG.undersides_of(str(tmp_path), {"a": text}, g, to_xy, 5.0, 3.0),
                     dem, 3.0, 20.0)
    models, ways = AG.Models(g, str(tmp_path), {"a": text}, to_xy), tuple(_ways())
    got = AG.bridged(g, models, lambda *_model: (), LAW, AG.landed(
        AG.road_ends(models, ways, LAW), g, ways, dem, LAW), ways)
    assert [(s.structure, round(s.z2[0], 1)) for s in got.limits()] == [
        (-1, 100.5), *([(-1, 106.0)] if twice else [(9, 110.0)])]
    assert len({s.n for s in got.shapes}) == len(got.shapes)

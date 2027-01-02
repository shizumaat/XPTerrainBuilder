"""A pack's AUTHORED GROUND, schema 2 (owner 2026-12-20; spec
``msfs-terrain-schema2-20261220.md`` §6.1): the converter's made-up airport
built end to end on a flat DEM, as shipped and with one thing changed."""
from __future__ import annotations

import copy
import dataclasses
import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import shapely
from authored_world import DSF, FIELD, ICAO, Dem, box, build, document, old_path, pack, sha
from auto_patch.dsf_reader import _dsftool_path
from auto_patch_v2.airport import authored_ground as AG

#: the runway's edge, where its taxiway meets it: the crown's fall under the field
EDGE = FIELD - 0.01 * 22.5
#: structure 1's shift and its floor's level: its deck stands level with that edge
S1 = round(EDGE - 102.0, 3)
FLOOR = 95.0 + S1
AIR = {"primary_parallel", "taxiway", "junction", "cross_connector", "connector", "apron",
       "secondary_parallel"}


class _Patch:
    """A module-wide ``monkeypatch``."""

    def __init__(self):
        self.was = []

    def setattr(self, o, name, v):
        self.was.append((o, name, getattr(o, name)))
        setattr(o, name, v)

    def undo(self):
        for o, name, v in reversed(self.was):
            setattr(o, name, v)

#: an airport no road is mapped at
NO_WAYS = SimpleNamespace(osm_ways=(), dem=None)


@pytest.fixture(scope="module")
def patch():
    p = _Patch()
    yield p
    p.undo()


@pytest.fixture(scope="module")
def world(patch, tmp_path_factory):
    return build(tmp_path_factory.mktemp("as_shipped"), patch)


@pytest.fixture(scope="module")
def bare(patch, tmp_path_factory):
    """The same pack with no file."""
    return build(tmp_path_factory.mktemp("no_file"), patch, doc=None)


def _graded(w):
    """``({vertex: (lat, lon, z)}, the document)`` of the emitted surface."""
    d = json.loads((w.root.parents[1] / "out" / f"{ICAO}.graded.json").read_text(
        encoding="utf-8"))
    return {v[0]: v[1:] for v in d["vertices"]}, d


def _faces(w, ref):
    return [f for f in w.pm.faces.values() if (f.ref or "").split("#")[0] == ref]


def _zs(w, faces):
    return sorted({round(float(w.z[v]), 3) for f in faces for v in w.pm.ring_vertices(f.ring)})


def _air_rows(w):
    """The airside violations a place can be named for (a crown row of 0.00 m
    is the flat runway's)."""
    return {(r["family"], round(r["magnitude_m"], 2)) for rows in w.res.verify_rows.values()
            for r in rows if r["side"] == "airside" and r["magnitude_m"] >= 0.005
            and not r.get("out_of_scope")}


# ── as shipped ────────────────────────────────────────────────────────────

def test_one_shift_per_structure(world):
    """(1) the deck's contacts set structure 1, level with the runway's edge (no
    grade between them); (J) no threshold moves; structure 2 has none and takes
    the ground round its pads; the free pad has no shift."""
    got = world.pm.authored_shift
    assert set(got) == {1, 2}
    assert got[1] == pytest.approx(S1, abs=0.002)
    assert world.res.report["authored_ground"]["threshold_moves"] == []
    assert got[2] == pytest.approx(FIELD + 1.0 - 102.0, abs=0.002)


def test_the_taxiway_meets_the_deck_and_the_runway_keeps_its_heights(world, bare):
    for s in (c for c in world.airport.authored_ground.of("contact") if c.meets == "airside"):
        on = world.on(s.line, AIR)
        assert len(on) >= 2
        # a hard row: held within ``[design] hard_tol_m`` (0.02 m)
        assert all(z == pytest.approx(EDGE, abs=0.02) for z in on.values())

    def runway(w):
        return {v.key: float(w.z[k]) for k, v in w.pm.vertices.items()
                if any(w.pm.faces[f].role == "runway" for f in v.incident_faces)}
    a, b = runway(world), runway(bare)
    assert len(set(a) & set(b)) > 200
    assert max(abs(a[k] - b[k]) for k in set(a) & set(b)) <= 0.003


def test_the_floor_runs_on_under_the_deck(world):
    """(3) the cut stands at the moved height, continuous under the deck,
    which no pavement face of ours covers."""
    floors = _faces(world, "object_floor:ag1.0")
    assert _zs(world, floors) == [pytest.approx(FLOOR, abs=0.001)]
    deck, plan = world.at("deck", 1).polygon.buffer(-0.5, join_style="mitre"), []
    for f in world.pm.faces.values():
        p = shapely.Polygon([world.pm.vertices[v].xy for v in world.pm.ring_vertices(f.ring)])
        if f.role in AIR:
            assert p.intersection(deck).area < 1.0, f.ref
        elif f in floors:
            plan.append(p)
    over = shapely.union_all(plan).intersection(deck).area
    assert over == pytest.approx(world.at("floor", 1).polygon.intersection(deck).area, rel=0.02)
    for q in (s for s in world.airport.authored_ground.of("portal")):
        roof = q.at(q.pts, second=True) + world.pm.authored_shift[1]
        assert roof - FLOOR == pytest.approx(6.0, abs=0.001)
    assert world.res.report["authored_ground"]["authored_portal_no_deck"] == []


def test_the_pads_and_the_wall_between_them(world):
    """(4) either pad at its own height; after the weld the wall has both its
    lines, the thickness apart."""
    g, d = _graded(world)
    lo, hi = _faces(world, "object_floor:ag2.1"), _faces(world, "object_floor:ag2.2")
    assert _zs(world, lo) == [pytest.approx(101.584, abs=0.001)]
    assert _zs(world, hi)[-1] == pytest.approx(103.584, abs=0.001)
    to_xy = world.airport.frame.transformers()[0]
    rim = next(b for b in d["breaklines"] if (b["ref"] or "").startswith("object_floor_wall:ag2"))
    top = [to_xy(g[v][1], g[v][0]) for v in rim["vertices"] if g[v][2] == 103.58]
    foot = [to_xy(g[v][1], g[v][0]) for f in d["faces"] for v in f["ring"]
            if (f["ref"] or "").startswith("object_floor:ag2.1")]
    wall = world.at("wall", 2).line
    assert len(top) >= 2
    assert max(wall.distance(shapely.Point(p)) for p in top) < 0.05
    near = [p for p in foot if wall.distance(shapely.Point(p)) < 2.0
            and wall.interpolate(0.5, normalized=True).distance(shapely.Point(p)) < 45.0]
    assert near and min(wall.distance(shapely.Point(p)) for p in near) >= 0.45


def test_the_roads_meet_the_cut(world):
    """(5)"""
    for s in (c for c in world.airport.authored_ground.of("contact") if c.meets == "road"):
        on = world.on(s.line, {"service_road"})
        assert len(on) >= 2, s
        assert all(z == pytest.approx(FLOOR, abs=0.005) for z in on.values())


def test_no_law_is_broken_and_no_object_rule_acts(world, bare):
    """(7) no airside violation the pack without the file has not; nothing is
    read of its objects; the free pad is a building pad as any."""
    assert _air_rows(world) <= _air_rows(bare)
    assert world.res.report["rebake_plan"]["counts"] == {"authored_rows": 4}
    for r in world.res.constraints.rows():
        if any(str(k).startswith("object_floor:ag") for k in getattr(r.source, "keys", ())):
            assert r.source.generator == "object_floor"


def test_what_is_not_met_is_said(world):
    """(8)"""
    rec = world.res.report["authored_ground"]
    assert rec["unmet"] == [] and rec["road_contacts_no_road"] == []
    side = json.loads((world.root.parents[1] / "out" / f"{ICAO}_auto.patch.osm.axes.json")
                      .read_text(encoding="utf-8"))
    assert side["authored_ground"]["shifts"] == {"1": S1, "2": -0.416}


# ── one thing changed ─────────────────────────────────────────────────────

def _feature(kind, structure, coordinates, **props):
    shape = "Polygon" if isinstance(coordinates[0][0], (list, tuple)) else "LineString"
    return {"type": "Feature", "properties": {"kind": kind, "structure": structure, **props},
            "geometry": {"type": shape, "coordinates": coordinates}}


WEST, EAST, SOUTH, NORTH = 20.001959529, 20.002232952, 9.998960282, 10.001943821


def test_a_ramp_is_one_plane_and_the_road_meets_its_top(patch, tmp_path):
    """(B) 140 m at 5 % from the cut's floor up to the field."""
    doc, foot = document(), SOUTH - 140.0 / 110612.0
    doc["features"][5] = _feature("contact", 1, [[EAST, foot, 102.0], [WEST, foot, 102.0]],
                                  meets="road")
    ring = [[WEST, foot, 102.0], [EAST, foot, 102.0], [EAST, SOUTH, 95.0], [WEST, SOUTH, 95.0]]
    doc["features"].append(_feature("floor", 1, [ring + ring[:1]]))
    w = build(tmp_path, patch, doc=doc, south=foot)
    n = len(doc["features"]) - 1
    vs = {v for f in _faces(w, f"object_floor:ag1.{n}") for v in w.pm.ring_vertices(f.ring)}
    xy = np.array([w.pm.vertices[v].xy for v in vs])
    z = np.array([w.z[v] for v in vs])
    a = np.c_[xy, np.ones(len(xy))]
    assert np.abs(a @ np.linalg.lstsq(a, z, rcond=None)[0] - z).max() <= 0.02
    assert z.max() == pytest.approx(EDGE, abs=0.005)
    top = w.on(w.at("contact", 1, 0).line, {"service_road"})
    assert len(top) >= 2 and all(q == pytest.approx(EDGE, abs=0.005) for q in top.values())


def test_walls_along_the_cut(patch, tmp_path):
    """(C) the cut's two walls stand from its floor to the field."""
    doc = document()
    for lon, low in ((WEST, "right"), (EAST, "left")):
        doc["features"].append(_feature(
            "wall", 1, [[lon, SOUTH, 102.0], [lon, NORTH, 102.0]], foot=[95.0, 95.0], low=low,
            thickness_m=0.5, flush=False))
    w = build(tmp_path, patch, doc=doc)
    g, d = _graded(w)
    to_xy = w.airport.frame.transformers()[0]
    walls = [s.line for s in w.airport.authored_ground.of("wall") if s.structure == 1]
    ends = shapely.union_all([shapely.Point(p) for ln in walls for p in ln.coords]).buffer(3.0)
    deck = w.at("deck", 1).polygon.buffer(3.0)
    tops = []
    for b in d["breaklines"]:
        if (b["ref"] or "").startswith("object_floor_wall:ag1.0"):
            for v in b["vertices"]:
                p = shapely.Point(to_xy(g[v][1], g[v][0]))
                if not ends.covers(p) and not deck.covers(p) and g[v][2] > 98.0:
                    tops.append((min(ln.distance(p) for ln in walls), g[v][2]))
    assert len(tops) >= 4
    assert max(t[0] for t in tops) <= 0.1
    assert all(t[1] == pytest.approx(FIELD, abs=0.05) for t in tops), tops
    assert _zs(w, _faces(w, "object_floor:ag1.0")) == [pytest.approx(FLOOR, abs=0.001)]
    assert [n for n in w.res.report["authored_ground"]["notes"]
            if n.startswith("authored_edge_no_wall") and "under deck" not in n] == []


APRON = """110 1 0.25 0 stand
111 10.000750405 20.000173168
111 10.000750405 20.001121033
111 10.000994513 20.001121033
113 10.000994513 20.000173168
1300 10.00087 20.00065 0.0 tie_down jets one
"""


def test_a_pad_contact_decides_the_shift(patch, tmp_path):
    """(D) an apron meets pad 102's north edge: structure 2 moves to the survey
    there, not to the ground round its pads, a metre over it."""
    doc = document()
    doc["features"].append(_feature("contact", 2, [[20.00025, 10.000750405, 102.0],
                                                   [20.00105, 10.000750405, 102.0]],
                                    meets="airside"))
    apt = _apt(APRON)
    w = build(tmp_path, patch, doc=doc, apt=apt,
              dem=lambda to_xy: Dem(box(to_xy, north=10.00074)))
    assert w.pm.authored_shift[2] == pytest.approx(FIELD - 102.0, abs=0.03)
    s = w.pm.authored_shift[2]
    on = w.on(w.at("contact", 2).line, AIR)
    assert on and all(z == pytest.approx(102.0 + s, abs=0.02) for z in on.values())
    assert _zs(w, _faces(w, "object_floor:ag2.2"))[-1] == pytest.approx(104.0 + s, abs=0.001)


def test_a_correction_goes_round_a_ring_and_keeps_its_corners():
    """KMRY structure 8: one contact goes round its pad."""
    from auto_patch_v2.constraints.authored_ground import _along_it
    ring = shapely.LineString([(0, 0), (40, 0), (40, 10), (0, 10), (0, 0)])
    got = _along_it(ring, np.array([[20.0, 0.0], [20.0, 10.0]]), np.array([0.8, 0.0]))
    assert [q[:2] for q in got] == [(0, 0), (20, 0), (40, 0), (40, 10), (20, 10), (0, 10), (0, 0)]
    assert [q[2] for q in got] == pytest.approx([0.48, 0.8, 0.48, 0.32, 0.0, 0.32, 0.48])


def test_two_contacts_side_by_side_keep_their_own_corrections():
    """KPHX structure 47 (33.424287,-112.016094): a dock's plate and its pad meet
    the apron half a metre apart, the one 0.4 m too high and the other too low."""
    from auto_patch_v2.constraints.authored_ground import with_shift
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.model.planar import PlanarMap
    plate = Shape("contact", 47, 5, ((0.0, 0.0), (4.0, 0.0)), (10.0, 10.0), meets="airside")
    pad = Shape("contact", 47, 6, ((4.2, 0.4), (9.0, 0.4)), (9.0, 9.0), meets="airside")
    ground = Ground("", "", "", (plate, pad), {}, corrected=(
        (5, ((0.0, 0.0, -0.4), (4.0, 0.0, -0.4))), (6, ((4.2, 0.4, 0.2), (9.0, 0.4, 0.2)))))
    pm = PlanarMap("T", {}, {}, {}, {}, authored_ground=ground)
    got = with_shift(pm, {47: 0.0}).authored_ground
    assert [set(np.round(s.z, 3)) for s in got.shapes] == [{9.6}, {9.2}]


def test_a_corrected_contact_and_his_floor_there_are_one_height(patch, tmp_path, monkeypatch):
    """RULINGS 2026-12-23n: the apron meets the pad at the corrected height, and the
    pad's own edge there with it, turning where the correction turns; past the contact
    the pad keeps his level."""
    from auto_patch_v2.constraints import authored_ground as own
    was = own.shifts

    def wrong(pm, law, airport):
        got = was(pm, law, airport)
        line = next(s for s in pm.authored_ground.of("contact") if s.structure == 2)
        a, b = line.pts
        return dataclasses.replace(got, facts={**got.facts, "corrected": (
            (line.n, ((*a, 0.0), (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]), 0.5), (*b, 0.0))),)})
    monkeypatch.setattr(own, "shifts", wrong)
    doc = document()
    doc["features"].append(_feature("contact", 2, [[20.00045, 10.000750405, 102.0],
                                                   [20.00085, 10.000750405, 102.0]],
                                    meets="airside"))
    w = build(tmp_path, patch, doc=doc, apt=_apt(APRON),
              dem=lambda to_xy: Dem(box(to_xy, north=10.00074)))
    s, line = w.pm.authored_shift[2], w.at("contact", 2).line
    on = w.on(line, AIR)
    def up(v):                      # half a metre at its middle, none at its ends
        t = line.project(shapely.Point(w.pm.vertices[v].xy), normalized=True)
        return 0.5 - abs(t - 0.5)
    assert max(map(up, on)) > 0.05
    assert all(z == pytest.approx(102.0 + s + up(v), abs=0.02) for v, z in on.items())
    assert w.res.report["authored_ground"]["unmet"] == []
    pad = next(q for q in w.airport.authored_ground.of("pad")
               if q.structure == 2 and q.polygon.distance(line) < 0.6)
    zs = _zs(w, _faces(w, f"object_floor:ag2.{pad.n}"))
    assert zs[0] == pytest.approx(102.0 + s, abs=0.001) and zs[-1] == pytest.approx(
        max(on.values()), abs=0.02)


def test_an_airside_contact_on_road_pavement_is_a_road_contact(patch, tmp_path):
    """Master 2026-12-20: where the map has only road pavement, the floor's
    level is the road's fixed end and nothing is anchored; on no pavement at
    all the contact is listed and acts on nothing."""
    doc = document()
    n = next(i for i, f in enumerate(doc["features"])
             if f["properties"].get("meets") == "road")
    doc["features"][n]["properties"]["meets"] = "airside"
    doc["features"].append(_feature("contact", 2, [[20.0040, 9.9985, 102.0],
                                                   [20.0044, 9.9985, 102.0]], meets="airside"))
    w = build(tmp_path, patch, doc=doc)
    rec = w.res.report["authored_ground"]
    assert [r[0] for r in rec["airside_contacts_on_road"]] == [f"1.{n}"], rec
    assert [r[0] for r in rec["contacts_no_pavement"]] == [f"2.{len(doc['features']) - 1}"]
    assert rec["unmet"] == rec["road_unmet"] == [] and w.pm.authored_shift[1] == S1
    on = w.on(next(s.line for s in w.airport.authored_ground.of("contact") if s.n == n),
              {"service_road"})
    assert len(on) >= 2 and all(z == pytest.approx(FLOOR, abs=0.005) for z in on.values())


def _apt(more: str) -> str:
    from authored_world import FIX
    text = (FIX / "Earth nav data" / "apt.dat").read_text(encoding="utf-8")
    return text.replace("1201 10.001175334 19.998359464", more + "1201 10.001175334 19.998359464",
                        1)


def _shift(k, a, w, t, rows, z, ground, g=None, may=2):
    """The shift program's answer for contacts of structures ``k`` at heights ``a``,
    ``w`` metres long, that the survey asks to move ``t``; per route its contact, its
    other one (``-1``: the runway's point of that number) and its budget."""
    from auto_patch_v2.constraints.authored_ground import _lean, _Net
    from auto_patch_v2.geom.authored_ground import Ground
    n, (i, j, r, b) = len(k), zip(*rows, strict=True)
    return _lean(_Net(np.array(k), np.array(a, float), np.arange(n), np.zeros((n, 2)),
                      np.array(w, float), np.array(t, float), np.broadcast_to(may, n), np.array(i),
                      np.array(j), np.array(r), np.array(b, float)),
                 np.array(z, float), ground, g or Ground("", "", "", (), {}))


@pytest.mark.parametrize("ground, want", [(0.7, 0.7), (3.0, 3.0), (-9.0, -8.0)])
def test_the_ground_comes_before_the_deviation(ground, want):
    """(E) the least largest grade is structure 1's; within it structure 2's
    two routes leave it -8 to 10 m: the height nearest the ground's own fit,
    not the one its routes deviate least at (0 to 2 m)."""
    of, slack, share, off = _shift(
        [1, 2], [100.0, 100.0], [40.0, 40.0], [np.nan, np.nan],
        [(0, -1, 0, 1.5), (0, -1, 1, 1.5), (1, -1, 2, 15.0), (1, -1, 3, 15.0)],
        [100.0, 102.0, 100.0, 102.0], {1: 0.0, 2: ground})
    assert of[1] == pytest.approx(1.0, abs=1e-3) and of[2] == pytest.approx(want, abs=1e-3)
    assert slack < 1e-5 and share == pytest.approx(1.0 / 1.5, abs=1e-6)
    assert abs(off).max() < 1e-5


@pytest.mark.parametrize("long", [5.0, 400.0])
@pytest.mark.parametrize("two", [False, True])
def test_the_anchor_farther_from_the_survey_is_the_wrong_one(two, long):
    """Owner RULINGS 2026-12-23e, 2026-12-23n: of two anchors 0.4 m further apart
    than the pavement between them may climb, of one structure or of two, the one
    0.5 m over the survey comes down to the nearest legal height and the other
    stays on its ground, whichever is the longer (a third holds the shift)."""
    of, slack, _share, off = _shift(
        [1, 1 + two, 1 + two], [100.0, 101.0, 101.0], [40.0, long, 1000.0],
        [0.0, -0.5, 0.0], [(0, 1, -1, 0.6)], [], {1: 0.0, 2: 0.0})
    assert of == pytest.approx({1: 0.0, 2: 0.0} if two else {1: 0.0}, abs=1e-3)
    assert off[:2] == pytest.approx([0.0, -0.4], abs=1e-3)
    assert slack == pytest.approx(0.0 if two else 0.4, abs=1e-5)


def test_our_pads_choose_the_shift_and_move_no_runway():
    """KPHX's Terminal 4, 33.437402,-111.994314: its piers meet the apron along pads
    of ours alone, 2.7 m under the survey.  By their length they lift the complex
    his own short contact is of; the height no runway lets one have is its own
    miss, none of the law's (that would move a threshold)."""
    from auto_patch_v2.geom.authored_ground import Ground

    def got(may):
        return _shift([1, 1, 1], [100.0] * 3, [40.0, 300.0, 20.0], [0.0, 2.7, 2.7],
                      [(0, -1, 0, 9.0), (1, -1, 0, 9.0), (2, -1, 0, 0.5)], [100.0], {1: 0.0},
                      Ground("", "", "", (), {}, outlines=()), may)
    of, slack, _share, off = got([2, 3, 3])
    assert of[1] == pytest.approx(2.7, abs=1e-3) and slack == pytest.approx(0.0, abs=1e-5)
    assert off == pytest.approx([0.0, 0.0, -2.2], abs=1e-3)


@pytest.mark.parametrize("budget, want", [(5.0, 0.3), (0.5, 1.0)])
def test_a_bridge_keeps_his_difference_to_his_ground_where_that_is_legal(budget, want):
    """RULINGS 2026-12-23g: his file states how his bridge lies to his ground at
    its ends; the survey there (2 m up) is not asked, its own routes are.  KPHX:
    two bridges of Terminal 4 stood 0.8 and 1.1 m over its walls, all legal."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    his = Shape("floor", 1, 0, ((0.0, 0.0), (99.0, 0.0), (99.0, 99.0), (0.0, 99.0)), (95.0,) * 4)
    end = Shape("bridge end", 2, 1, ((99.5, 10.0), (99.5, 40.0)), (100.0, 100.0), low="left")
    of, slack, _share, _off = _shift(
        [1, 2], [100.0, 100.0], [40.0, 40.0], [0.3, np.nan], [(0, -1, 0, 5.0), (1, -1, 1, budget)],
        [100.0, 101.5], {1: 0.3, 2: 2.0},
        Ground("", "", "", (his,), {}, outlines=(), bridge_ends=(end,)))
    assert slack < 1e-5 and of == pytest.approx({1: 0.3, 2: want}, abs=0.06)


def test_what_a_taxiway_bridge_comes_down_on_is_no_road():
    """KDFW: the taxiway runs over his sloped lot, in two pieces, onto the
    bridge; the lot beside the way is a road's as before."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape

    def lot(n, x):
        return Shape("floor", 1, n, ((x, 0.0), (x + 9.0, 0.0), (x + 9.0, 50.0), (x, 50.0)),
                     (95.0,) * 4, cls="sloped lot")
    end = Shape("bridge end", 2, 9, ((0.0, 10.0), (0.0, 40.0)), (95.05, 95.05), low="left")
    lots = [lot(0, 0.0), lot(1, 9.0), lot(2, 60.0)]
    g = Ground("", "", "", tuple(lots), {}, bridge_ends=(end,))
    assert [g.on_road(s) for s in lots] == [False, False, True]
    side, on = lots[1].pts[1:3], lots[1].pts[2:]
    assert not g.on_road(lots[1], side) and g.on_road(lots[1], on)
    assert all(map(dataclasses.replace(g, bridge_ends=()).on_road, lots))


def _stub(lon: float, ring: int, node: int, end: float) -> str:
    """A 40 m wide taxiway north from the runway to latitude ``end``."""
    w = 20.0 / 109639.0
    return (f"110 1 0.25 0 stub{ring}\n111 10.0028 {lon - w:.9f}\n111 10.0028 {lon + w:.9f}\n"
            f"111 {end:.9f} {lon + w:.9f}\n113 {end:.9f} {lon - w:.9f}\n"
            f"1201 10.002712308 {lon:.9f} both {node} m{node}\n"
            f"1201 {end:.9f} {lon:.9f} both {node + 1} e{node}\n"
            f"1202 {node} {node + 1} twoway taxiway_E S{ring}\n")


def test_the_thresholds_move_by_the_least_that_serves_the_file(patch, tmp_path):
    """(I) two pads of one structure, 4 m apart in height, at the ends of two
    60 m taxiways: the law gives each 0.9 m, so the runway between them has to
    rise 2.2 m; its seam pin at longitude 20 stands, so the least move is all
    at the 27 end."""
    edge = 10.002712308 + 22.5 / 110612.0
    end, west, east = edge + 60.0 / 110612.0, 19.9970, 20.0105
    doc, w = document(), 20.0 / 109639.0
    for lon, z in ((west, 102.0), (east, 106.0)):
        ring = [[lon - w, end, z], [lon + w, end, z], [lon + w, end + 5e-4, z],
                [lon - w, end + 5e-4, z]]
        doc["features"].append(_feature("pad", 4, [ring + ring[:1]], z=z))
        doc["features"].append(_feature("contact", 4, ring[:2], meets="airside"))
    apt = _apt(_stub(west, 1, 10, end) + _stub(east, 2, 12, end))
    w = build(tmp_path, patch, doc=doc, apt=apt)
    rec = w.res.report["authored_ground"]
    least = (4.0 - 2 * 0.015 * 60.0) * (20.012759726 - 20.0) / (east - 20.0)
    assert [m[1] for m in rec["threshold_moves"]] == ["27"]
    assert rec["threshold_moves"][0][2] == pytest.approx(least, abs=0.005)
    assert rec["unmet"] == []
    assert not [r for r in _air_rows(w) if r[0].startswith("runway")]
    assert any("runway 27's threshold moved" in n for n in w.res.report["warnings"])
    at27 = max((v.xy[0], k) for k, v in w.pm.vertices.items()
               if any(w.pm.faces[f].role == "runway" for f in v.incident_faces)
               and abs(v.xy[1] - w.airport.runways[0].ends[1].xy[1]) < 0.5)[1]
    assert float(w.z[at27]) == pytest.approx(FIELD + least, abs=0.03)


@pytest.mark.skipif(_dsftool_path() is None, reason="no DSFTool on this machine")
def test_the_fixed_rows_move_and_nothing_else_changes(world, monkeypatch, tmp_path):
    """(6) each fixed row at its authored elevation plus its structure's shift
    in the written DSF (to half a step of the DSF's 1/32 m height
    grid), every other row as authored; a second write gives the
    same bytes; the backup is the author's file.  A DSF the file does not
    number stops the write."""
    import shutil
    from types import SimpleNamespace

    import O4_File_Names as FNAMES
    from auto_patch import object_stage as stage
    from auto_patch.dsf_reader import ensure_dsf_text_path
    from auto_patch_v2.airport.authored_ground import AuthoredGroundError
    from auto_patch_v2.airport.dsf_heights import FINEST_QUANTUM_M
    from auto_patch_v2.airport.dsf_rows import placement_rows
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.rebake import RebakePlan
    monkeypatch.setattr(FNAMES, "airport_mod_cache_root", lambda: str(tmp_path / "mod"))
    root = tmp_path / "Made up"
    shutil.copytree(world.root, root)
    plan = RebakePlan.from_json((world.out / "TEST.rebake.json").read_text(encoding="utf-8"))
    plan = dataclasses.replace(plan, pack_root=str(root))
    tile, law = SimpleNamespace(lat=10, lon=20, build_dir=str(tmp_path)), Law.for_airport("TEST")

    def rows(path):
        with open(ensure_dsf_text_path(str(path), str(tmp_path / "dump")), encoding="utf-8") as fh:
            return [t for _o, _i, t in placement_rows(fh.read().splitlines())]

    def write():
        half = stage._authored_half(plan, tile)
        assert half.plan.rows_only and len(half.plan.msl_seats) == 4
        return stage._write_half(half, law, tile, str(tmp_path), True, False)

    def with_(**kw):
        return dataclasses.replace(plan, authored_ground={**plan.authored_ground, **kw})
    was, author = rows(root / DSF), sha(root / DSF)
    assert write()["packs_written"] == 1
    first, now, s = sha(root / DSF), rows(root / DSF), world.pm.authored_shift
    shift = {1: s[2], 2: s[1], 3: s[2], 4: s[2]}
    for i, (a, b) in enumerate(zip(was, now, strict=True)):
        assert (a[0], a[1], a[5:]) == (b[0], b[1], b[5:])
        # the encoder's own position grid (a few centimetres)
        assert [float(v) for v in b[2:4]] == pytest.approx([float(v) for v in a[2:4]], abs=5e-7)
        if len(a) > 5:
            assert float(b[4]) == pytest.approx(
                float(a[4]) + shift.get(i, 0.0), abs=0.5 * FINEST_QUANTUM_M + 1e-4)
    assert sha(root / (str(DSF) + ".anchor_bak")) == author != first
    write()
    assert sha(root / DSF) == first
    other = dict(plan.authored_ground["dsfs"])
    name = DSF.as_posix()
    other[name] = {**other[name], "sha256": "0" * 64}
    with pytest.raises(AuthoredGroundError, match="re-export the pack"):
        stage._authored_half(with_(dsfs=other), tile)
    other[name] = {**plan.authored_ground["dsfs"][name], "rows": 5}
    with pytest.raises(AuthoredGroundError, match="6 object rows"):
        stage._authored_half(with_(dsfs=other), tile)
    # the airport built again since, for its other tile, on other shifts: this tile's
    # rows stand on its own patch's (MEASURED KPHX: a replay in another tree recorded
    # its own between the patch and this stage, and no object was fitted)
    (tmp_path / "mod" / root.name / "o4_authored_shift_TEST.json").write_text(
        '{"shifts": {"1": 0.5}}', encoding="utf-8", newline="\n")
    write()
    assert sha(root / DSF) == first


def test_the_elevation_mask_reads_the_files_shapes(world, monkeypatch):
    """Census row 22: the pack's pads, floors and deck are its footprints in
    the elevation inset's mask, and no object of it is read."""
    import O4_Airport_Elevation_Insets as INSETS
    from auto_patch import dsf_reader
    monkeypatch.setattr(INSETS, "_xplane_root_for_package_footprints", lambda: "X")
    monkeypatch.setattr(INSETS, "_airport_pack_dsf_paths",
                        lambda *a, **k: [str(world.root / DSF)])
    monkeypatch.setattr(dsf_reader, "read_dsf_object_buildings",
                        lambda *a, **k: pytest.fail("an object was read"))
    got = INSETS.package_object_footprints((19.9, 9.9, 20.1, 10.1), {})
    want = world.airport.authored_ground.of("pad", "floor", "deck")
    assert len(got) == len(want) == 5


def test_a_changed_dsf_stops_the_airport(patch, tmp_path):
    """(F)"""
    from auto_patch_v2.model.frame import Frame
    root = pack(tmp_path, document())
    to_xy = Frame(ICAO, (10.0, 20.0), 11).transformers()[0]
    AG.check_dsfs(AG.read(str(root), to_xy), str(root))
    raw = bytearray((root / DSF).read_bytes())
    raw[-30] ^= 1
    (root / DSF).write_bytes(bytes(raw))
    before = sha(root / DSF)
    with pytest.raises(AG.AuthoredGroundError, match=r"\+10\+020\.dsf is not the file .* "
                                                     r"re-export the pack"):
        AG.check_dsfs(AG.read(str(root), to_xy), str(root))
    assert sha(root / DSF) == before


def test_a_file_that_names_no_model_at_a_height_builds_on_our_ground(patch, tmp_path, capsys):
    """LPPT, KPDX, KSLC: ``model_outlines`` is there and empty -- every model rides
    on the ground it is given.  The airport builds, none of his ground is kept and
    the log says how much.  Without the key (the converter before it) all is."""
    doc = document()
    w = build(tmp_path / "no_key", patch, doc=doc)
    whole = len(w.airport.authored_ground.ground())
    assert whole and "authored_ground_all_ours" not in capsys.readouterr().out
    doc["model_outlines"] = []
    doc["features"] = [f for f in doc["features"] if f["properties"]["kind"] in ("pad", "floor")]
    w = build(tmp_path / "empty", patch, doc=doc)
    assert "WARNING authored_ground_all_ours: none of his" in capsys.readouterr().out
    assert w.airport.authored_ground.ground() == ()
    assert not [f for f in w.pm.faces.values() if (f.ref or "").startswith("object_floor")]
    assert np.isfinite(_graded(w)[0].popitem()[1]).all()
    # with no object of his, the open pavement is ours everywhere
    from auto_patch_v2.constraints.object_floor import _kept_airside
    from auto_patch_v2.law import Law
    air = {v for f in w.pm.faces.values() if f.role in AIR for v in w.pm.ring_vertices(f.ring)}
    assert air and _kept_airside(w.pm, Law.for_airport(ICAO), w.airport, {}, [], 0.0)[0] >= air


def test_an_older_file_builds_as_a_pack_without_one(patch, tmp_path, bare, capsys):
    """(G)"""
    doc = document()
    doc["schema"] = "xptb.authored_ground/1"
    w = build(tmp_path, patch, doc=doc)
    assert "export the pack again" in capsys.readouterr().out
    assert not w.airport.authored_ground.stated

    def body(x):
        g, d = _graded(x)
        return g, d["faces"], d["breaklines"]
    assert body(w) == body(bare)


def test_two_heights_at_one_place_are_refused(tmp_path):
    """(H)"""
    from auto_patch_v2.model.frame import Frame
    doc = document()
    other = copy.deepcopy(doc["features"][8])
    other["geometry"]["coordinates"][0][2] += 3.0
    doc["features"].append(other)
    root = pack(tmp_path, doc)
    with pytest.raises(AG.AuthoredGroundError) as e:
        AG.read(str(root), Frame(ICAO, (10.0, 20.0), 11).transformers()[0])
    assert "102.00 m at 10.000999,20.001914" in str(e.value)
    assert "105.00 m at 10.000999,20.001914" in str(e.value)
    # the pavement between them may climb 1.5 %: 0.055 m over 0.44 m is one height
    other["geometry"]["coordinates"] = [
        [x + 0.44 / 109639.0, y, z + 0.055]
        for x, y, z in doc["features"][8]["geometry"]["coordinates"]]
    AG.read(str(pack(tmp_path / "near", doc)), Frame(ICAO, (10.0, 20.0), 11).transformers()[0])


def test_a_taxi_route_over_a_floor_with_no_deck_takes_the_floor(patch, tmp_path):
    """RULINGS 2026-12-20b: inside the author's ground the author wins: route
    A over floor 1 with no deck is cut and every vertex of the floor stands at
    its height plus the shift; nothing is cut back and nothing is counted."""
    doc = document()
    doc["features"] = [f for f in doc["features"] if f["properties"]["kind"] not in
                       ("deck", "portal") and f["properties"].get("meets") != "airside"]
    w = build(tmp_path, patch, doc=doc)
    assert not [n for n in w.res.report["authored_ground"]["notes"] if "taxi_route" in n]
    floor, s = w.at("floor", 1), w.pm.authored_shift[1]
    faces = [f for f in w.pm.faces.values()
             if (f.ref or "").startswith("object_floor:ag1.")]
    assert sum(shapely.Polygon([w.pm.vertices[v].xy for v in w.pm.ring_vertices(f.ring)]).area
               for f in faces) == pytest.approx(floor.polygon.area, rel=0.05)
    zs = [float(w.z[v]) for f in faces for v in w.pm.ring_vertices(f.ring)]
    assert len(zs) > 8 and all(z == pytest.approx(95.0 + s, abs=0.02) for z in zs)
    def plan(roles):
        return shapely.union_all([shapely.Polygon([w.pm.vertices[v].xy for v in
                                                   w.pm.ring_vertices(f.ring)])
                                  for f in w.pm.faces.values() if f.role in roles])
    # (but the band it stops short of the runway by, ours and graded between,
    # and the map's snap at its edge, where our pavement meets it)
    beside = plan({"runway", "runway_crossing"}).buffer(1.1, join_style="mitre")
    inside = floor.polygon.buffer(-0.25, join_style="mitre")
    assert plan(AIR).intersection(inside).difference(beside).area < 1.0


def test_an_apron_over_a_pad_lower_than_the_survey_takes_the_pad(patch, tmp_path):
    """(D') the apron reaches 39 m into pad 1, which stands lower than the
    ground round it: inside the pad, the apron's place included, the surface
    is the pad's height plus the shift (RULINGS 2026-12-20b)."""
    doc = document()
    doc["features"].append(_feature("contact", 2, [[20.00025, 10.000750405, 102.0],
                                                   [20.00105, 10.000750405, 102.0]],
                                    meets="airside"))
    w = build(tmp_path, patch, doc=doc, apt=_apt(APRON.replace("10.000750405", "10.000400405")),
              dem=lambda to_xy: Dem(box(to_xy, north=10.00074)))
    pad, s = w.at("pad", 2), w.pm.authored_shift[2]
    assert 102.0 + s < 101.0                    # under the survey round it
    inside = [v for v, vx in w.pm.vertices.items()
              if pad.polygon.buffer(0.05).covers(shapely.Point(vx.xy))
              and shapely.Point(vx.xy).y > w.airport.frame.transformers()[0](20.0005, 10.0004)[1]]
    assert len(inside) > 4
    assert all(float(w.z[v]) == pytest.approx(float(pad.at([w.pm.vertices[v].xy])[0]) + s,
                                               abs=0.02) for v in inside)


def test_pavement_meets_the_author_s_ground_at_his_edge_with_no_rim(patch, tmp_path):
    """Owner RULINGS 2026-12-21d: an apron runs round two corners of a pad
    and past the joint of two pads, with no contact: it meets them at their
    edge, on their vertices at their height, and no band of wall or rim
    stands between (KMRY: raised blocks with 2-4 m sides)."""
    doc = document()
    for a, b in ((20.0003, 20.0006), (20.0006, 20.0009)):
        ring = [[a, 10.00083], [b, 10.00083], [b, 10.0009], [a, 10.0009]]
        doc["features"].append(_feature("pad", 1, [ring + ring[:1]], z=95.0))
    w = build(tmp_path, patch, doc=doc, apt=_apt(APRON))
    pads = sorted(w.airport.authored_ground.of("pad"), key=lambda q: q.n)[-2:]
    own = {v for f in w.pm.faces.values() if (f.ref or "").startswith("object_floor:ag1.")
           for c in (f.ring, *f.holes)
           for v in w.pm.ring_vertices(c)}
    apron = {v for f in w.pm.faces.values() if f.ref == "pav1" and f.role in AIR
             for c in (f.ring, *f.holes) for v in w.pm.ring_vertices(c)}
    met = own & apron
    assert len(met) >= 3
    s = w.pm.authored_shift[1]
    assert all(float(w.z[v]) == pytest.approx(95.0 + s, abs=0.02) for v in met)
    rim = shapely.union_all([p.polygon for p in pads]).buffer(2.5)
    assert not [f for f in w.pm.faces.values() if f.role == "retaining_wall"
                and (f.ref or "").startswith("object_floor_wall:ag1.")
                and rim.intersects(shapely.Point(w.pm.vertices[w.pm.ring_vertices(f.ring)[0]].xy))]


@pytest.mark.parametrize("low", ["left", "right"])
def test_the_low_side_of_a_closed_wall_is_a_strip(low):
    """A wall right round a pad: its low side is a band along it, not the
    whole pad (the pad would share its edge with the pavement above)."""
    from auto_patch_v2.geom.authored_ground import Shape
    ring = ((0.0, 0.0), (0.0, 50.0), (50.0, 50.0), (50.0, 0.0), (0.0, 0.0))    # clockwise
    strip = Shape("wall", 1, 0, ring, (1.0,) * 5, (0.0,) * 5, low).low_strip(1.0)
    inside = low == "right"
    assert strip.area == pytest.approx(50.0**2 - 48.0**2 if inside else 52.0**2 - 50.0**2)
    assert strip.intersects(shapely.box(10, 10, 40, 40)) is False
    assert strip.within(shapely.box(0, 0, 50, 50)) is inside


@pytest.mark.parametrize("closed", [True, False])
def test_two_pads_with_a_wall_between_keep_their_heights_at_its_ends(
        patch, tmp_path, monkeypatch, closed):
    """Two pads 2 m apart in height, a wall of the file along the edge they
    share: at the wall's ends each keeps its own height (one vertex was both
    pads', and one of them stood wrong; ``closed=False`` is that fault)."""
    from auto_patch_v2.planar import object_floor_cells
    if not closed:
        monkeypatch.setattr(object_floor_cells, "_points_under", lambda *_a: [])
    w = build(tmp_path, patch, doc=document())
    off = [abs(float(w.z[v]) - s.z[0] - w.pm.authored_shift[2])
           for s in w.pm.authored_ground.of("pad") if s.structure == 2
           for f in w.pm.faces.values()
           if f.ref.split("#")[0] == f"object_floor:ag2.{s.n}"
           for v in w.pm.ring_vertices(f.ring)]
    assert len(off) > 8
    assert (max(off) < 0.05) is closed


def test_a_runway_over_authored_ground_keeps_its_law_and_is_listed(patch, tmp_path):
    """RULINGS 2026-12-20b: the runway is the one pavement the author's
    ground does not pin; the overlap is listed with its area and worst
    height."""
    doc = document()
    ring = [[20.0050, 10.0025], [20.0055, 10.0025], [20.0055, 10.0029], [20.0050, 10.0029]]
    doc["features"].append(_feature("pad", 3, [ring + ring[:1]], z=97.0))
    w = build(tmp_path, patch, doc=doc)
    rows = w.res.report["authored_ground"]["on_runway"]
    assert len(rows) == 1 and rows[0][0].startswith("pad 3.") and rows[0][3] > 1000.0, rows
    assert rows[0][4] is not None
    assert any("lies under a runway" in n for n in w.res.report["warnings"])


TWIST = [(20.0040, 10.0036, 99.0), (20.00425, 10.0036, 101.5), (20.0045, 10.0036, 99.4),
         (20.0045, 10.0040, 100.8), (20.0040, 10.0040, 100.1)]


def test_a_twisted_floor_keeps_every_point_s_own_height(patch, tmp_path):
    """Converter ``terrain_contract.PLANAR = False`` (owner 2026-12-20: "every
    node can have it's own elevation"): a floor whose five points lie in no
    plane -- one of them on a straight edge -- is triangulated on its own
    points; every point stands at its own height plus the shift and nothing
    is fitted."""
    from auto_patch_v2.geom.authored_ground import Shape
    sq = Shape("floor", 1, 0, ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)),
               (0.0, 0.0, 5.0, 0.0))
    assert sq.at([(10.0, 10.0), (0.0, 0.0), (5.0, 5.0)]).tolist() == [5.0, 0.0, 2.5]
    assert sorted(sq.triangles()[:, :, 2].ravel().tolist()) == [0.0] * 4 + [5.0] * 2
    doc = document()
    doc["features"].append(_feature("floor", 3, [[[x, y, z] for x, y, z in TWIST + TWIST[:1]]]))
    w = build(tmp_path, patch, doc=doc)
    s, to_xy = w.pm.authored_shift[3], w.airport.frame.transformers()[0]
    for x, y, z in TWIST:
        at = shapely.Point(to_xy(x, y))
        v = min(w.pm.vertices, key=lambda v: at.distance(shapely.Point(w.pm.vertices[v].xy)))
        assert at.distance(shapely.Point(w.pm.vertices[v].xy)) < 0.4      # the map's grid
        want = float(w.at("floor", 3).at([w.pm.vertices[v].xy])[0])
        assert want == pytest.approx(z, abs=0.05) and float(w.z[v]) == pytest.approx(
            want + s, abs=0.02), (x, y)


def test_both_tiles_build_on_one_record(patch, tmp_path):
    """(9) the second build of the airport reads the first's shifts."""
    a = build(tmp_path / "a", patch, cache=tmp_path / "mod", verify=False)
    b = build(tmp_path / "b", patch, cache=tmp_path / "mod", verify=False)
    said = [next(ln for ln in w.lines if "[shifts " in ln) for w in (a, b)]
    assert "[shifts WROTE]" in said[0] and "[shifts READ]" in said[1]
    assert a.pm.authored_shift == b.pm.authored_shift


def test_the_ground_fit_reads_no_floor():
    """(E) a cut's floor lies 6 m under the terrain on purpose; the fit reads
    the pad round it, which meets the terrain 1 m under the file, never the
    floor or the wall between them."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground, Shape, ground_fit
    from auto_patch_v2.law import Law
    from auto_patch_v2.law.tables import ground_fit_figures

    def ring(q):
        return tuple(q.exterior.coords[:-1])
    pad, pit = shapely.box(0, 0, 100, 100), shapely.box(40, 40, 60, 60)
    pads = shapely.get_parts(shapely.constrained_delaunay_triangles(pad.difference(pit)))
    shapes = (*(Shape("pad", 1, k, ring(p), (10.0,) * 3) for k, p in enumerate(pads)),
              Shape("floor", 1, 90, ring(pit), (4.0,) * 4),
              Shape("wall", 1, 91, ring(pit), (10.0,) * 4, (4.0,) * 4))
    ground = N(dem=N(z_many=lambda x, y: np.full(np.shape(x), 11.0)))
    law = ground_fit_figures(Law.for_airport(ICAO))
    fit = ground_fit(Ground("", "", "", shapes, {}), ground.dem, **law)
    assert fit == {1: (pytest.approx(1.0), pytest.approx(0.0))}
    # KPHX 33.430726,-112.036644: a yard with a wall nearly all round and strips of
    # the plain over it beside: the yard meets the terrain, not the strips
    yard, strip = shapely.box(0, 0, 80, 80), shapely.box(80, 0, 90, 80)
    shapes = (Shape("pad", 1, 0, ring(yard), (10.0,) * 4),
              Shape("pad", 1, 1, ring(strip), (12.4,) * 4),
              Shape("wall", 1, 2, ((80, 0), (80, 80), (0, 80), (0, 0), (60, 0)), (10.0,) * 5))
    fit = ground_fit(Ground("", "", "", shapes, {}), ground.dem, **law)
    assert fit[1][0] == pytest.approx(1.0)


@pytest.mark.parametrize("slope,beside,seated", [
    (0.0, "", True), (0.08, "", True), (0.08, "a pit", False), (0.08, "a pit, beside", True)])
def test_a_group_a_storey_off_moves_only_on_a_second_witness(slope, beside, seated):
    """SPEC.md 2.2 by groups: three pads fit the survey 0.2 m up and set the
    rest; a fourth reads 5 m up all round (it is seated there), or 3 to 7 m along
    one bank and as much under it (seated too: KDFW's cargo buildings), or not
    under it (it moves as the rest, and is named), or that beside a small one
    that reads 5 m all round (seated: the quarter is off his)."""
    from types import SimpleNamespace as N

    from auto_patch_v2.constraints.authored_ground import _seated
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    pads = tuple(Shape("pad", k, k, tuple(shapely.box(100.0 * k, 0, 100.0 * k + 50, 50)
                                          .exterior.coords[:-1]), (10.0,) * 4) for k in range(4))
    pads += (Shape("pad", 4, 4, tuple(shapely.box(324, 60, 326, 62).exterior.coords[:-1]),
                   (10.0,) * 4),) * ("beside" in beside)
    pit = shapely.box(303, 3, 347, 47)
    dem = N(z_many=lambda x, y: 10.2 + ((np.asarray(x) >= 290.0) & ~(
        ("pit" in beside) & shapely.contains_xy(pit, x, y))) * (
            4.8 + slope * (np.asarray(x) - 325.0)))
    fit, kept = _seated(
        Ground("", "", "", pads, {}, outlines=()), Law.for_airport(ICAO), N(dem=dem))
    assert [fit[k] for k in range(3)] == [pytest.approx(0.2)] * 3
    assert fit[3] == pytest.approx(5.0 if seated else 0.2)
    assert [k[0] for k in kept] == ([] if seated else [3])


def test_a_model_alone_stands_on_the_ground_it_stood_on():
    """A fixed model in no group with ground of his: the fit reads where its
    foot stood on his ground; one that hung in the air says nothing and moves
    as the rest."""
    from types import SimpleNamespace as N

    from auto_patch_v2.constraints.authored_ground import _seated
    from auto_patch_v2.geom.authored_ground import Ground, Placed, Shape
    from auto_patch_v2.law import Law
    pad = Shape("pad", 0, 0, tuple(shapely.box(0, 0, 50, 50).exterior.coords[:-1]), (10.0,) * 4)

    def lamp(k, over):
        return Placed("d", (k,), "lamp.obj", 0.0, 0.0, (200.0, 0.0), 10.5 + over, -0.5, 2.0,
                      (200.0, 0.0), over, True, 0.0, "fixed", k)
    g = Ground("", "", "", (pad,), {}, outlines=(), placed=(lamp(1, 0.0), lamp(2, 8.0)))
    dem = N(z_many=lambda x, y: 10.2 + 0.6 * (np.asarray(x) > 100.0))
    fit, _kept = _seated(g, Law.for_airport(ICAO), N(dem=dem))
    assert fit[0] == pytest.approx(0.2) and fit[1] == pytest.approx(0.8)
    assert fit[2] == pytest.approx(0.2)


def test_models_no_ground_of_his_is_with_go_where_the_survey_says():
    """A model that stands off every complex, the survey 5 m off its height,
    follows our ground (owner RULINGS 2026-12-24c: KPHX's car rows at 24th Street
    hung 9 m over it, moved as the rest), he fixed it there or not."""
    from types import SimpleNamespace as N

    from auto_patch_v2.constraints.authored_ground import _seated
    from auto_patch_v2.geom.authored_ground import Ground, Placed, Shape
    from auto_patch_v2.law import Law
    pad = Shape("pad", 0, 0, tuple(shapely.box(0, 0, 50, 50).exterior.coords[:-1]), (10.0,) * 4)
    g = Ground("", "", "", (pad,), {}, outlines=(), placed=tuple(
        Placed("d", (k,), "fence.obj", 0.0, 0.0, (200.0, 0.0), 10.0, 0.0, 20.0, (200.0, 0.0),
               0.0, how == "fixed", 0.0, how, k)
        for k, how in ((1, "fixed"), (2, "his level"))))
    dem = N(z_many=lambda x, y: 10.2 + 4.8 * (np.asarray(x) > 100.0))
    fit, kept = _seated(g, Law.for_airport(ICAO), N(dem=dem))
    assert fit[1] == fit[2] == pytest.approx(5.0) and not kept


def test_a_vertex_beside_a_steep_strip_reads_the_strips_own_height():
    """A vertex the map's grid moved 4 cm off a narrow strip whose height runs
    steeply: the pin is the height at the strip's nearest point, not its
    triangle's plane carried on past the edge (measured 1.7 m under it)."""
    from auto_patch_v2.geom.authored_ground import Shape, on_triangles
    from auto_patch_v2.geom.lowest_face import floor_z_at
    s = Shape("floor", 1, 7, ((0.0, 0.0), (0.6, 0.02), (0.6, 0.3), (0.0, 4.0)),
              (3.0, 3.0, 1.0, 0.0))
    at = np.array([[0.64, 0.25], [-0.04, 0.0]])
    want = s.at([(0.6, 0.25), (0.0, 0.0)])
    assert on_triangles(s.triangles(), at) == pytest.approx(want, abs=0.01)
    assert abs(floor_z_at(s.triangles(), at[:, 0], at[:, 1], edge_m=1.0) - want).max() > 0.2


@pytest.mark.parametrize("why", ["nothing", "route", "stand", "airside contact", "no file"])
def test_pavement_no_aircraft_reaches_after_the_cut_is_groundside(why):
    """RULINGS 2026-12-02b (1) read once the author's ground is cut out: an
    apron and its neck with no runway, route or stand on them and no airside
    contact are groundside; any one of these keeps both."""
    from types import SimpleNamespace as N

    from auto_patch_v2.classify.roles import Cell
    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.law.tables import role_side
    from auto_patch_v2.planar.overlay import Region
    from auto_patch_v2.planar.reach_after_pads import _author_islands, zone_cells
    law = Law.for_airport(ICAO)

    def region(role, ref, b):
        return Region(role, ref, shapely.box(*b), None, None, role_side(law, role), "cell")
    regions = [region("runway", "rwy", (0, 0, 400, 45)), region("apron", "main", (0, 45, 400, 90)),
               region("apron", "page", (0, 120, 60, 180)),
               region("junction", "neck", (60, 130, 90, 150))]
    con = [Shape("contact", 1, 0, ((0.0, 180.0), (60.0, 180.0)), (1.0, 1.0),
                 meets="airside" if why == "airside contact" else "road")]
    field = N(authored_ground=None if why == "no file" else N(of=lambda *_k: con),
              taxi_nodes={1: N(xy=(70.0, 140.0)), 2: N(xy=(30.0, 140.0))},
              taxi_edges=(N(a=1, b=2),) if why == "route" else (),
              startups=(N(xy=(30.0, 150.0)),) if why == "stand" else (), pavements=())
    out, _n = _author_islands(regions, law, field, [])
    side = {r.ref.split("#")[0]: r.side for r in out}
    assert side["rwy"] == side["main"] == "airside"
    assert side["page"] == side["neck"] == ("groundside" if why == "nothing" else "airside")
    # the zones read the same: such pavement carries no taxi strip (KMRY)
    cells = tuple(Cell(i, r.role, r.ref, tuple(r.polygon.exterior.coords)[:-1], (), None, None,
                       r.side, "page", {}) for i, r in enumerate(regions))
    assert [c.side for c in zone_cells(cells, field, law)] == [side[c.ref] for c in cells]


@pytest.mark.parametrize("behind", ["nothing", "object_pad", "groundside_pavement"])
def test_a_scrap_the_cut_leaves_behind_other_ground_is_no_apron(behind):
    """KPHX 33.434795,-112.002121: 10 m2 of apron past the author's cut, 1.1 m from its
    page, kept the apron's height and stood up through the track he draws."""
    from types import SimpleNamespace as N

    from auto_patch_v2.law import Law
    from auto_patch_v2.law.tables import role_side
    from auto_patch_v2.planar.overlay import Region
    from auto_patch_v2.planar.reach_after_pads import _author_islands
    law = Law.for_airport(ICAO)

    def region(role, ref, b):
        return Region(role, ref, shapely.box(*b), None, None, role_side(law, role), "cell")
    regions = [region("runway", "rwy", (0, 0, 400, 45)), region("apron", "main", (0, 45, 400, 90)),
               region("apron", "scrap", (100, 91.5, 110, 94.5))]
    if behind != "nothing":                     # (a gap the map welds runs on)
        regions.append(region(behind, "his", (95, 90, 115, 91.5)))
    out, _n = _author_islands(regions, law, N(
        authored_ground=N(of=lambda *_k: []), taxi_nodes={}, taxi_edges=(), startups=(),
        pavements=()), [])
    side = {r.ref.split("#")[0]: r.side for r in out}
    assert side["main"] == "airside"
    assert side["scrap"] == ("airside" if behind == "nothing" else "groundside")


@pytest.mark.parametrize("gap, up, walled, model", [
    (0.0, 9.0, True, False), (0.3, 9.0, True, False), (0.3, 0.0, False, False),
    (1.5, 9.0, False, False), (0.0, 9.0, True, True)])
def test_a_step_across_a_gap_the_map_welds_has_its_band(gap, up, walled, model):
    """KMRY: a terrace stood 25 m over a pad 0.3 m from its edge, the map put
    both on one vertex, and the pad drew 18 m high there.  Where a wall of his
    stands on the higher's edge the band is under it (KPHX, 44th St)."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.planar.object_floor_cells import _steps

    def face(n, x0, x1, z):
        s = Shape("pad", 1, n, ((x0, 0.0), (x1, 0.0), (x1, 20.0), (x0, 20.0)), (z,) * 4)
        return (s, 0, s.polygon)
    low, high = _steps(N(of=lambda *_k: [], outlines=None, added=(), bridge_ends=(), retaining=[
        N(poly=shapely.box(20.0, 0.0, 22.0, 20.0))] * model), [
            face(1, 0.0, 20.0, 1.0), face(2, 20.0 + gap, 30.0, 1.0 + up)],
                       1.0, 0.7, 0.5, [], lambda *p: p)
    if model:
        assert high.bounds == pytest.approx((20.0, 0.0, 21.0, 20.0))
        low, high = high, low
    assert high.is_empty and low.is_empty is not walled
    if walled:
        assert low.area == pytest.approx(20.0, abs=1.5) and (model or low.bounds[0] > 18.5)


@pytest.mark.parametrize("why, kept", [
    ("two ramps and their landing", True), ("no wall along them", False),
    ("one ramp alone", False), ("no landing drawn", False),
    ("a mapped street across below", False), ("a mapped street across on a bridge", True),
    ("a floor under the landing", False)])
def test_our_ground_is_the_double_ramp_the_pack_draws_to_a_garage(why, kept):
    """KPHX Terminal 3 ("crest at the garage's ground level, ramps down both ways", the
    owner, 2026-12-23)."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground, Placed, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.airport import OsmWay

    def quad(x0, x1, z0, z1):
        a, b, c, d = (x0, 0.0, z0), (x1, 0.0, z1), (x1, 8.0, z1), (x0, 8.0, z0)
        return [(a, b, c), (a, c, d)]
    faces = quad(0.0, 42.0, 0.0, 5.0)
    faces += quad(42.0, 78.0, 5.0, 5.0) if "no landing" not in why else []
    faces += quad(78.0, 120.0, 5.0, 0.0) if "alone" not in why else []
    faces += quad(42.0, 78.0, 0.0, 0.0) if "floor under" in why else []
    faces = np.array(faces)
    walls = np.array([(0.0, y, 120.0, y, -1.0, 6.0) for y in (0.0, 8.0)] if "no wall" not in why
                     else np.zeros((0, 6)))
    models = N(read=lambda of: None, walls=lambda of, tall: walls, faces=lambda dsf, r, zero: (
        faces.reshape(-1, 3), np.arange(faces.size // 3).reshape(-1, 3)))
    pad = Shape("pad", 1, 7, ((-20.0, -20.0), (140.0, -20.0), (140.0, 30.0), (-20.0, 30.0)),
                (0.0,) * 4)
    limit = Shape("deck", 1, 8, ((0.0, 0.0), (42.0, 0.0), (42.0, 8.0), (0.0, 8.0)),
                  (2.0,) * 4, (2.0,) * 4, derived=True)
    g = Ground("", "", "", (pad, limit), {}, added=frozenset({7}), placed=(Placed(
        "a", (0,), "garage.obj", 0.0, 0.0, (0.0, 0.0), 0.0, 0.0, 120.0, (0.0, 0.0), 0.0,
        False, 0.0, "his ground", 1),))
    ways = [OsmWay(1, "road", ((60.0, -30.0), (60.0, 40.0)), False, {
        "highway": "service", **({"bridge": "yes", "layer": "1"} if "bridge" in why else {})})] \
        if "street" in why else []
    got, line = AG.on_ramps(g, models, ways, Law.for_airport(ICAO))
    assert bool(line) == kept and (got is g) == (not kept)
    if kept:
        new = got.ground()[0]
        assert new.cls == "ramp" and new.n not in got.added
        assert new.at([(0.5, 4.0), (21.0, 4.0), (60.0, 4.0), (99.0, 4.0)]) == pytest.approx(
            [-0.03, 2.41, 4.93, 2.41], abs=0.04)
        # (a band under the drawn ramp is left to the step down to the ground beside it)
        assert new.polygon.area == pytest.approx(120.0 * 8.0 - 2.0 * 117.0, rel=0.02)
        assert not new.polygon.intersects(shapely.LineString([(5.0, 0.5), (115.0, 0.5)]))
        assert not got.limits()                 # (the surface is our ground now, no limit)


@pytest.mark.parametrize("why, at_ramp", [
    ("a ramp in the cut he dug for it", True), ("a shade drawn over its road", True),
    ("a ramp that ends before the cut", True),
    ("no wall along it", False), ("a cut much wider than the ramp", False),
    ("a ramp that runs on past the cut", False), ("his floor over the ramp", False),
    ("a ramp of his ground, no cut", False)])
def test_a_cut_he_dug_for_a_drawn_ramp_has_the_ramp_for_its_floor(why, at_ramp):
    """KPHX, the garage ramps of Terminal 4: his cut ran 1.5 m under the ramp's foot."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground, Placed, Shape
    from auto_patch_v2.law import Law

    def quad(x1, up=0.0):
        end = 6.0 + up - 4.5 * (x1 / 48.0 if x1 < 48.0 else 1.0)
        a, b, c, d = ((0.0, 0.0, 6.0 + up), (x1, 0.0, end), (x1, 6.0, end),
                      (0.0, 6.0, 6.0 + up))
        return [(a, b, c), (a, c, d)]
    long = 80.0 if "runs on" in why else 47.0 if "ends before" in why else 48.0
    faces = np.array(quad(long) + (quad(long, 0.02) if "shade" in why else []))
    walls = np.array([(0.0, y, long, y, -1.0, 7.0) for y in (0.0, 6.0)] if "no wall" not in why
                     else np.zeros((0, 6)))
    models = N(read=lambda of: None, walls=lambda of, tall: walls, faces=lambda dsf, r, zero: (
        faces.reshape(-1, 3), np.arange(faces.size // 3).reshape(-1, 3)))
    wide, over = 30.0 if "wider" in why else 6.5, 2.0 if "over the ramp" in why else 0.0
    cut = Shape("floor", 1, 7, ((0.0, -0.5), (48.0, -0.5), (48.0, wide), (0.0, wide)),
                (6.0 + over, over, over, 6.0 + over), cls="ramp" if "no cut" in why else "cut")
    g = Ground("", "", "", (cut,), {}, placed=(Placed(
        "a", (0,), "garage.obj", 0.0, 0.0, (0.0, 0.0), 0.0, 0.0, 120.0, (0.0, 0.0), 0.0,
        False, 0.0, "his ground", 1),))
    got, line = AG.on_ramps(g, models, [], Law.for_airport(ICAO))
    assert bool(line) == at_ramp and (got.shapes == g.shapes) == (not at_ramp)
    new, = got.shapes
    assert new.cls == cut.cls and new.polygon.equals(cut.polygon)
    if at_ramp:
        assert new.at([(12.0, 3.0), (24.0, 3.0), (48.0, 3.0)]) == pytest.approx(
            [4.792, 3.667, 1.417], abs=0.01)
        assert new.pts == cut.pts             # (one plane: on his own points)


@pytest.mark.parametrize("why, bank", [
    ("a wedge beside his floor", True), ("a wedge, a wall at its foot", True),
    ("his own ground under it", False),
    ("an underside", False), ("a floor of the garage over it", False),
    ("a roof, no edge on the ground", False),
    ("a heap, its foot on the ground", False), ("no ground of his in the complex", False),
    ("level", False), ("read as a road, too steep for one", True), ("a road ramp", False),
    ("a slope that bends", True), ("a slope that bulges", True),
    ("the end of a deck over a part of it", True),
    ("its edge over the survey by 0.53", True), ("its edge over the survey by 0.6", False)])
def test_a_sloping_solid_whose_top_lies_on_the_ground_is_a_bank_of_his(why, bank):
    """KPHX, the Sky Train west of Terminal 3 (owner, 2026-12-25: "below grade with a sort
    of box around it and embankments on either side"): his floor 4 m down between walls,
    beside it a bank his model draws from 2 m down up to the lot."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground, Placed, Shape, ground_fit
    from auto_patch_v2.law import Law
    from auto_patch_v2.law.tables import ground_fit_figures

    def quad(y0, y1, z0, z1, up=True):
        a, b, c, d = (0.0, y0, z0), (60.0, y0, z0), (60.0, y1, z1), (0.0, y1, z1)
        return [(a, c, b), (a, d, c)] if up else [(a, b, c), (a, c, d)]
    faces = {"roof": quad(10.0, 18.0, 4.0, 6.0), "level": quad(10.0, 18.0, 0.0, 0.0),
             "ramp": quad(10.0, 32.0, -2.0, 0.0),
             "bends": quad(10.0, 14.0, -2.0, -1.75) + quad(14.0, 18.0, -1.75, 0.0),
             "bulges": quad(10.0, 14.0, -2.0, -0.25) + quad(14.0, 18.0, -0.25, 0.0),
             "heap": quad(10.0, 18.0, 0.0, 3.0) + quad(18.0, 26.0, 3.0, 0.0)}.get(
                 why.split(",")[0].split()[-1], quad(10.0, 18.0, -2.0, 0.0))
    if "over the survey" in why:                # (a centimetre of the complex decides none)
        up = float(why.split()[-1])
        faces = quad(10.0, 18.0, up - 2.0, up)
    if "underside" in why:
        faces += quad(10.0, 18.0, -2.3, -0.3, up=False)
    if "garage" in why:
        faces += quad(5.0, 30.0, 3.0, 3.0)
    if "deck" in why:
        faces += [[(0.2 * x, y, z) for x, y, z in t] for t in quad(5.0, 30.0, 3.0, 3.0)]
    faces = np.array(faces)
    foot = np.array([(0.0, 9.9, 60.0, 9.9, FIELD + 7.0 + low, FIELD + 7.0 - 1.9)
                     for low in ([-6.0] if "wall" in why else [])]).reshape(-1, 6)
    models = N(read=lambda of: None, walls=lambda of, tall: foot, faces=lambda dsf, r, zero: (
        faces.reshape(-1, 3) + [0.0, 0.0, zero], np.arange(faces.size // 3).reshape(-1, 3)))

    def box(n, y0, y1, z, cls):
        return Shape("floor", 1, n, ((0.0, y0), (60.0, y0), (60.0, y1), (0.0, y1)),
                     (z,) * 4, cls=cls)
    # (he drew it all 7 m over the survey: his yard's edge says where it will stand)
    g = Ground("", "", "", (box(1, -40.0, -10.0, FIELD + 7.0, "level pad"), box(
        2, -5.0, 18.0 if "under it" in why else 8.0, FIELD + 3.0, "cut")), {}, placed=(Placed(
            "a", (0,), "rail.obj", 0.0, 0.0, (0.0, 0.0), FIELD + 7.0, 0.0, 60.0, (0.0, 0.0),
            0.0, True, 0.0, "fixed", 2 if "in the complex" in why else 1),))
    if "a road" in why:                         # (what of it he draws as one is a limit)
        drawn = dataclasses.replace(box(3, 10.0, 32.0, FIELD + 5.0, "deck"), kind="deck",
                            z2=(FIELD + 5.0,) * 4, derived=True)
        g = dataclasses.replace(g, shapes=(*g.shapes, drawn))
        assert g.limits() == (drawn,)
    law, survey = Law.for_airport(ICAO), N(z_many=lambda x, y: np.full(len(x), FIELD))
    got, line = AG.on_banks(g, models, survey, law)
    assert bool(line) == bank and (got is g) == (not bank)
    if bank:
        assert got.shapes == g.shapes           # (nothing before the full map sees one)
        apron = shapely.box(0.0, 16.0, 60.0, 40.0)  # (outlined over the top of it: it ends there)
        over = dataclasses.replace(got, ours=apron).banked()
        assert over.ours.area == pytest.approx(apron.area - 60.0 * 2.0, rel=0.02)
        assert all(over.own(s).equals(s.polygon) for s in over.shapes if s.cls == "bank")
        got = got.banked()
        # (one floor each side of the bend, but where one lies under both)
        bent, bulges = "bends" in why, "bulges" in why
        floors, walls = got.shapes[:1 + bent], got.shapes[1 + bent:-len(g.shapes)]
        for s in floors:
            assert (s.kind, s.cls, s.structure, got.on_road(s)) == ("floor", "bank", 1, True)
        for y in (11.0, 13.0, 15.0, 17.9):
            s, = (s for s in floors if s.polygon.intersects(shapely.Point(30.0, y)))
            under = AG.on_triangles(faces, [(30.0, y)]) + FIELD + 7.0 - s.at([(30.0, y)])
            # (5 cm, and what the map's 0.5 m grid makes of a corner on the slope: 0.35 m)
            low, high = (0.05, 1.0) if bulges else (
                0.05 + 0.35 * g for g in ((0.06, 0.44) if bent else (0.25, 0.25)))
            assert low - 0.03 <= under <= high + 0.03
        assert sum(s.polygon.area for s in floors) == pytest.approx(60.0 * 8.0, rel=0.02)
        assert [w.kind for w in walls] == ["wall"] * ("wall" in why)
        for w in walls:                         # (its low side is the trench's)
            assert w.line.length == pytest.approx(60.0, abs=0.5)
            assert np.array(w.z) == pytest.approx(FIELD + 5.0 - 0.14, abs=0.02)
            assert np.array(w.z2) == pytest.approx(w.z, abs=0.02)
            assert w.low_strip(1.0).centroid.y == pytest.approx(9.45, abs=0.1)
        # (what the complex stands at is found without it)
        figures = ground_fit_figures(law)
        assert ground_fit(got, survey, **figures) == ground_fit(g, survey, **figures)


@pytest.mark.parametrize("why, walled", [
    ("a storey down", 0.0), ("a storey down, a low road", 1.0), ("half a storey down", 0.0),
    ("a storey up", 0.0), ("a storey up, a low road", 1.0), ("his own", 0.0),
    ("a storey down from a road alone, a low road", 1.0),
    ("a storey down from a road alone", 0.0),
    ("a road over the edge", 0.6), ("a road under the building", 1.0),
    ("he keeps no contact", 0.0), ("his own level over a street, no contact, a yard", 1.0),
    ("along a wall model", 0.45), ("a road over the edge, a wall the trench ends at", 1.0),
    ("his own ramp", 1.0), ("his own ramp between walls, half a storey down", 1.0),
    ("his own ramp, at the apron's level", 0.0), ("his own ramp, a road on it", 0.6),
    ("his own ramp, a road above", 1.0), ("his own level over a street", 1.0),
    ("his own level over a street, moving down with its contacts", 0.0)])
def test_a_pad_of_ours_a_storey_off_the_pavement_has_a_wall_there(why, walled):
    """KPHX Terminal 4: its road-level pad shared the vertices of an apron
    6 m over it, and the ground sloped up inside the building."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.airport import OsmWay
    from auto_patch_v2.planar.object_floor_cells import _steps, _storey_edges
    law, dem = Law.for_airport(ICAO), Dem()
    z = FIELD + {"half a storey down": -1.5,
                 "his own ramp between walls, half a storey down": -1.5, "along a wall model": -1.5,
                 "his own ramp, at the apron's level": -0.4,
                 "a storey up": 5.0, "a storey up, a low road": 5.0}.get(
                     why, 5.0 if "street" in why else -5.0)
    s = Shape("pad", 1, 3, ((0.0, 0.0), (40.0, 0.0), (40.0, 20.0), (0.0, 20.0)), (z,) * 4)
    tags = {"highway": "service", **({"covered": "yes"} if "under" in why else {}),
            **({"layer": "1"} if "above" in why else {})}
    line = ((20.0, 10.0), (60.0, 10.0)) if "low" not in why else (
        (43.0, 0.0), (43.0, 20.0)) if "up" in why else ((10.0, 5.0), (10.0, 15.0))
    way = OsmWay(-7, "airport_small_roads", line, False, tags)
    ap = N(dem=dem, osm_ways=(way,) if "road" in why else ())
    kept = Shape("contact", 1, 4, ((0.0, 0.0), (5.0, 0.0)), (
        FIELD if why.endswith("street") or "between" in why else z,) * 2, meets="airside")
    of = {"contact": [] if "no contact" in why else [kept]}
    g = N(added=frozenset() if why.startswith("his") else {3}, outlines=(),
          landings=(), banks=(), railed=(), uncut=(), tracks=(), bridge_ends=(), stood=(),
          roads={3} if "road" in why and "up" not in why and not why.endswith("alone") else (),
          retaining=(
              N(poly=shapely.box(39.75, 0.0, 40.25, 8.0)),) * ("model" in why),
          on_road=lambda _s, _e=None: "ramp" in why, of=lambda *k: of.get(k[0], []),
          between={s.key} if "between" in why else (),
          shut=shapely.box(40.9, -1.0, 41.9, 21.0) if "ends at" in why else None,
          shapes=(s, *of["contact"], *(Shape("pad", 1, 5, (
              (90.0, 90.0), (190.0, 90.0), (190.0, 190.0), (90.0, 190.0)), (FIELD,) * 4),) * (
                  "a yard" in why)), placed=(), bridges=(), led=(), moving=lambda: (1,))
    plans, notes = [(s, 0, s.polygon)], []
    if "between" in why:                        # (his ground goes on at every other edge)
        q = shapely.box(-9.0, -9.0, 40.0, 29.0).difference(s.polygon)
        plans += [(Shape("pad", 1, 9, tuple(q.exterior.coords[:-1]), (z,) * 8), 0, q)]
    void, *_rest = _steps(g, plans, 1.0, 0.7, 0.5, [], lambda *p: p, _storey_edges(
        ap, g, plans, (shapely.Polygon() if "alone" in why else shapely.box(
            40.0, -10.0, 90.0, 30.0), shapely.box(40.0, -10.0, 90.0, 30.0)), law, 1.0, notes,
        lambda *p: p))
    face = shapely.LineString([(40.0, 0.0), (40.0, 20.0)])
    assert void.intersection(face).length == pytest.approx(20.0 * walled, abs=0.3)
    # (round the corners too, as far as a bank to the lot beside would have no room)
    assert void.area == pytest.approx(walled * (20.0 + 15.4 * ("street" in why)), abs=0.5)
    assert bool(notes) == bool(walled)
    if why == "a road over the edge":           # (its whole width)
        assert void.distance(shapely.LineString(way.points)) == pytest.approx(4.0)


@pytest.mark.parametrize("why, south, pad, named", [
    ("a road 6 m under the apron behind it", -6.0, -6.0, True),
    ("a pier, the apron all round", 0.0, -6.0, False),
    ("less than a storey across it", -2.5, -6.0, False),
    ("its floor is the apron's", -6.0, 0.0, False),
    ("a concourse along a hillside", -6.0, -6.0, False),
    ("a storey over the road, two under the apron", -9.0, -6.0, True)])
def test_a_building_between_a_low_road_and_a_high_apron_is_a_wall(why, south, pad, named):
    """KLAX's Tom Bradley terminal (33.942477,-118.409113): no mapped road runs on its
    floor, and the apron came 5.1 m down to it.  Owner RULINGS 2026-12-29a/30a (9): the
    apron stays at its level up to the face, the floor at the road's."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.author_pads import at_steps
    from auto_patch_v2.planar.object_floor_cells import _storey_edges
    law, z, hill = Law.for_airport(ICAO), FIELD + pad, "hillside" in why
    # (two pages of one floor, the apron north of them, the front full of corners)
    floor = [_box_shape(k, x, -400.0 * hill, x + 40.0, 60.0, (z,) * 4)
             for k, x in ((3, 0.0), (4, 40.0))]
    met = Shape("contact", 1, 9, tuple((0.5 * x, 60.0) for x in range(161)), (z,) * 161,
                meets="pad")
    g = Ground("", "", "", (*floor, met), {}, outlines=(), added=frozenset({3, 4}), stated=False)
    ap = N(osm_ways=(), frame=N(transformers=lambda: (None, lambda x, y: (x, y))), dem=N(
        z_many=lambda _x, y: FIELD + (south * (60.0 - np.asarray(y)) / 460.0 if hill else
                                      np.where(np.asarray(y) > 55.0, 0.0, south))))
    with pytest.MonkeyPatch.context() as mp:
        from auto_patch_v2.planar import author_pads, object_floor_cells
        for m in (author_pads, object_floor_cells):         # (it stands where it is read)
            mp.setattr(m, "lies_over", lambda *_a: {1: 0.0})
        notes: list = []
        got = at_steps(g, ap, law, notes)
        assert got.roads == (frozenset({3, 4}) if named else frozenset())
        assert len(notes) == named and not g.roads
        walls = _storey_edges(ap, got, [(s, 0, s.polygon) for s in floor], (
            shapely.box(0.0, 60.0, 80.0, 200.0), shapely.Polygon()), law, 1.0, [], lambda *p: p)
    face = shapely.LineString([(0.0, 60.0), (80.0, 60.0)])
    assert shapely.union_all([q for w in walls for q in w]).intersection(
        face).length == pytest.approx(80.0 * named, abs=0.1)


@pytest.mark.parametrize("stands", [True, False])
def test_a_street_s_wall_goes_on_through_a_gap_his_wall_model_stands_along(stands):
    """KPHX 33.434682,-112.002761: the survey lies under the apron there, level with the
    street, and 7.5 m of the street stood up at the apron between two walls."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.object_floor_cells import _storey_edges
    street = _box_shape(3, 0.0, 0.0, 40.0, 40.0, kind="floor", cls="road strip")
    face = shapely.LineString([(40.0, 0.0), (40.0, 40.0)])
    meets = Shape("contact", 1, 4, tuple(face.coords), (10.0,) * 2, meets="road")
    held = [N(poly=shapely.box(39.7, a, 40.3, b)) for a, b in ((-1.0, 12.0), (28.0, 41.0))]
    g = Ground("", "", "", (street, meets), {}, outlines=(), retaining=tuple(held), stood=(
        N(pieces=(shapely.box(39.7, -1.0, 40.3, 41.0),)),) * stands)
    # (the apron, 1 m up at its ends in the survey and level with the street between)
    ap = N(osm_ways=(), dem=N(z_many=lambda x, y: 10.0 + np.where(
        (np.asarray(x) > 39.0) & (abs(np.asarray(y) - 20.0) > 14.0), 1.0, 0.0)))
    strip, = _storey_edges(ap, g, [(street, 0, street.polygon)], (
        shapely.box(40.0, 0.0, 90.0, 40.0), shapely.Polygon()), Law.for_airport(ICAO), 1.0, [],
        lambda *p: p)
    gap = shapely.LineString([(40.0, 13.5), (40.0, 26.5)])
    assert (shapely.union_all(strip).buffer(0.1).covers(gap)) is stands


@pytest.mark.parametrize("wide, at_pad", [(2.0, True), (12.0, False)])
def test_a_narrow_strip_behind_a_wall_is_on_the_level_it_borders(wide, at_pad):
    """KPHX 33.435977,-112.007004: 2 m of pavement between a terminal's road and the ramp
    4 m over it read the survey's slope across the wall, and lay in a trench behind it."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.object_floor_cells import _storey_edges
    road = _box_shape(3, 0.0, 0.0, 40.0, 60.0)
    ramp = _box_shape(8, 40.0 + wide, 0.0, 60.0, 60.0, (14.5,) * 4, kind="floor", cls="road strip")
    g = Ground("", "", "", (road, ramp), {}, outlines=(), added=frozenset({3}),
               roads=frozenset({3}))
    ap = N(osm_ways=(), dem=N(z_many=lambda x, y: np.interp(x, [38.0, 52.0], [10.0, 14.5])))
    lot = shapely.box(40.0, 0.0, 40.0 + wide, 60.0)
    pad, floor = _storey_edges(ap, g, [(s, 0, s.polygon) for s in (road, ramp)], (lot, lot),
                               Law.for_airport(ICAO), 1.0, [], lambda *p: p)
    edge = shapely.LineString([(40.0, 5.0), (40.0, 55.0)])
    assert bool(pad) is at_pad and (not at_pad or shapely.union_all(pad).buffer(0.1).covers(edge))
    behind = shapely.LineString([(40.0 + wide, 5.0), (40.0 + wide, 55.0)])
    assert not at_pad or not shapely.union_all(floor).intersects(behind)


@pytest.mark.parametrize("why, case, hi, lo", [
    ("airside on top", "airside on top", 16.0, 10.0),
    ("airside at the foot, a lot above", "airside at the foot", 16.0, 10.0),
    ("airside at the foot, his level above", "airside at the foot", 16.0, 10.0),
    ("airside at the foot, nothing above", "airside at the foot", 16.0, 10.0),
    ("a fence by the apron", "stands", 10.0, 10.0),
    ("a road on top", "no airside", 16.0, 10.0),
    ("a road at the foot", "no airside", 16.0, 10.0),
    ("level ground", "stands", 10.0, 10.0),
    ("a wall in level ground", "undecided", 16.0, 16.0),
    ("aircraft cross", "crossed", 16.0, 16.0),
    ("our pad runs on behind", "airside on top", 16.0, 10.0)])
def test_the_two_sides_of_a_wall_by_the_ground_that_lies_there(why, case, hi, lo):
    """Owner 2026-12-23: which case a wall is.  The survey smears the step over
    6 m either side; the wall stands at x = 40, its top at 16, its foot at 10."""
    from auto_patch_v2.airport.wall_class import WallComponent
    from auto_patch_v2.airport.wall_sides import SideGround, sides_on_ground
    west, east = shapely.box(0.0, -9.0, 39.0, 69.0), shapely.box(42.0, -9.0, 90.0, 69.0)

    def z_many(x, y):
        if case in ("undecided", "crossed"):
            return np.full(np.shape(x), 16.0)
        if case == "stands":
            return np.full(np.shape(x), 10.0)
        half = 1.0 if "nothing" in why else 3.0
        return 13.0 + half * np.clip((np.asarray(x) - 40.0) / 6.0, -1.0, 1.0)

    def flat(z):
        return lambda p: np.full(len(np.atleast_2d(p)), z)
    ground = {
        "airside on top": [SideGround("airside", east), SideGround("author", west, flat(10.0))],
        "airside at the foot, a lot above": [SideGround("airside", west)],
        "airside at the foot, his level above": [
            SideGround("airside", west), SideGround("author", east, flat(16.0))],
        "airside at the foot, nothing above": [SideGround("airside", west)],
        "a fence by the apron": [SideGround("airside", west)],
        "a road on top": [SideGround("road", east)],
        "a road at the foot": [SideGround("road", west)],
        "aircraft cross": [SideGround("airside", shapely.box(0.0, -9.0, 90.0, 69.0))],
        "our pad runs on behind": [
            SideGround("author", shapely.box(0.0, -9.0, 44.0, 69.0), flat(10.0), True),
            SideGround("airside", shapely.box(44.5, -9.0, 90.0, 69.0))]}.get(why, [])
    wall = WallComponent((shapely.box(39.75, 0.0, 40.25, 60.0),), 6.0, "w", 0, top_y=6.0,
                         seat_z=10.0)
    from types import SimpleNamespace as N
    walls, rows = sides_on_ground((wall,), ground, N(z_many=z_many), 0.5, 1.0, gap=0.5)
    (got, m, _xy, top, high, low), = rows
    assert (got, top) == (case, 16.0) and m == pytest.approx(60.0)
    assert high == pytest.approx(hi)
    assert low == pytest.approx(12.0 if "nothing" in why else lo)
    assert len(walls) == ("airside" in case)
    for w in walls:
        assert (w.upper_face.centroid.x > w.lower_face.centroid.x) == (w.height_m > 0)
        assert w.upper.centroid.x > 40.0 > w.lower.centroid.x
        # (0.5 m thick: the rest of the metre the step takes lies behind it)
        assert w.poly.bounds[::2] == pytest.approx((39.75, 40.75))
        # (and the ground is drawn to its own back)
        assert w.back_face.bounds[::2] == pytest.approx((40.25, 40.25))


@pytest.mark.parametrize("why, east", [("by its edge", 28.5), ("a level ground", 40.0),
                                       ("his own", 40.0), ("at its foot", 28.5),
                                       ("two of ours meet in the wall", 28.5)])
def test_a_pad_of_ours_ends_at_the_wall_that_holds_the_upper_level(why, east):
    """KPHX Terminal 4: the road-level pad ran on 9 m behind the side walls; it
    goes on under the wall, so the step is not in front of it.  So does a level drawn in
    two pads that meet inside the wall (33.436200,-112.000876): each alone was the ground
    of its own side, and the upper level began 1.5 m behind the wall."""
    from types import SimpleNamespace as N

    from auto_patch_v2.airport.wall_class import WallComponent
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.author_pads import _at_walls, _pads_ended
    end = 27.5 if "foot" in why else 40.0
    s = Shape("pad", 1, 3, ((0.0, 0.0), (end, 0.0), (end, 30.0), (0.0, 30.0)), (10.0,) * 4)
    shapes, two = (s,), "two" in why
    if two:
        shapes = tuple(dataclasses.replace(s, n=n, pts=((a, 0.0), (b, 0.0), (b, 30.0), (a, 30.0)))
                       for n, a, b in ((3, 0.0, 28.0), (4, 28.0, 40.0)))
    g = Ground("", "", "", shapes, {}, added=frozenset() if why == "his own" else frozenset({3, 4}),
               stood=(WallComponent((shapely.box(27.5, -1.0, 28.5, 31.0),), 6.0, "w", 0,
                                    top_y=6.0, seat_z=10.0),), outlines=())
    ap = N(dem=N(z_many=lambda x, y: np.full(np.shape(x), 10.0 if "level" in why else 16.0)),
           osm_ways=(), taxi_nodes={}, taxi_edges=(), authored_ground=g,
           frame=N(transformers=lambda: (None, lambda x, y: (x, y))))
    notes = []
    got = _pads_ended(dataclasses.replace(
        g, retaining=_at_walls(g, ap, (), Law.for_airport(ICAO), 0.5, notes)), notes, 0.5, 2.0)
    assert max(q.polygon.bounds[2] for q in got.ground()) == pytest.approx(east)
    assert len(got.ground()) == 1 + two
    assert bool(got.retaining) == (why in ("by its edge", "at its foot") or two)
    assert "authored_walls" in notes[-1]


@pytest.mark.parametrize("why, runs_on", [
    ("a wall of the terminal", True), ("no wall", False), ("a kerb", False), ("a pillar", False),
    ("a hall between", False), ("a road a hand's breadth up", False), ("a pad of ours", False)])
def test_his_low_ground_runs_on_to_the_wall_a_road_stands_behind(why, runs_on):
    """KPHX 33.437195,-112.010829: his ramp climbs beside a terminal's wall with a service
    road behind it; our bank climbed 12 m to the road in front of the wall.  As far as the
    ramp is under the road (y = 40 of 60) its level goes on to the wall, and the step is
    there."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.author_pads import _to_walls
    from auto_patch_v2.planar.object_floor_cells import _storey_edges
    law, notes = Law.for_airport(ICAO), []
    ramp = _box_shape(3, 0.0, 0.0, 20.0, 60.0, (8.0, 8.0, 14.0, 14.0), kind="floor")
    top = 9.0 if "kerb" in why else 18.0
    a, b, c, d = ((x, y, z) for z, x, y in (
        (5.0, 33.0, 0.0), (5.0, 33.0, 60.0), (top, 33.0, 60.0), (top, 33.0, 0.0)))
    faces = np.array([(a, b, c), (a, c, d)])[:0 if why == "no wall" else 2]
    faces[..., 1] /= 10.0 if "pillar" in why else 1.0
    road = shapely.box(34.0, -10.0, 44.0, 70.0)
    up = 0.4 if "breadth" in why else 4.0
    ap = N(osm_ways=(), frame=N(transformers=lambda: (None, lambda *p: p)), dem=N(
        z_many=lambda x, y: 8.0 + np.where(np.asarray(x) < 30.0, 0.1 * np.asarray(y), up)))
    g = Ground("", "", "", (ramp,), {}, outlines=(), walls=(faces, np.ones(len(faces), int)),
               added=frozenset({3} if "ours" in why else ()))
    held = shapely.union_all([road, *([shapely.box(24.0, -9.0, 28.0, 69.0)] * ("hall" in why))])
    got = _to_walls(g, ap, road, held, law, 0.5, notes)
    if not runs_on:
        assert got is g and not notes
        return
    his, run = got.ground()
    assert his is ramp and got.added == {run.n} and "authored_road_at_wall" in notes[0]
    assert run.polygon.bounds == pytest.approx((20.0, 0.0, 34.0, 40.0), abs=1.0)
    for x in (20.5, 32.5):                      # (level across)
        assert run.at([(x, 5.0), (x, 35.0)]) == pytest.approx([8.5, 11.5], abs=0.05)
    face = shapely.LineString([(33.0, 0.0), (33.0, 60.0)])
    assert got.shut.intersection(face.buffer(0.01)).length == pytest.approx(40.0, abs=1.0)
    plans = [(s, 0, s.polygon) for s in got.ground()]
    _his, strip = _storey_edges(ap, got, plans, (shapely.Polygon(), road), law, 1.0, [],
                                lambda *p: p)
    assert shapely.union_all(strip).buffer(0.1).intersection(
        face).length == pytest.approx(40.0, abs=2.0)


@pytest.mark.parametrize("why, walled", [
    ("the building's own wall", True), ("a pack that states heights", False),
    ("a kerb", False), ("another building's", False), ("a level floor", False),
    ("a loading dock", False)])
def test_the_ground_beside_a_ramp_of_a_model_is_held_by_the_model_s_wall(why, walled):
    """KMSO 46.919811,-114.084779: the pack states no height; the terminal's own walls stand
    along its ramp, and the apron ran down over them to it."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.author_pads import _own_walls
    from auto_patch_v2.planar.object_floor_cells import _storey_edges
    low = 10.0 if "level" in why else 8.5 if "dock" in why else 6.0
    ramp = _box_shape(3, 0.0, 0.0, 11.0, 53.0, (10.0, 10.0, low, low), kind="floor")
    top = low + 0.3 if "kerb" in why else 11.0
    a, b, c, d = ((11.4, y, z) for z, y in ((low, 0.0), (low, 53.0), (top, 53.0), (top, 0.0)))
    faces = np.array([(a, b, c), (a, c, d)])
    g = Ground("", "", "", (ramp,), {}, outlines=(), added=frozenset({3}),
               stated="states" in why, walls=(faces, np.full(2, 2 if "another" in why else 1)),
               placed=(N(group=1, z=10.0),))
    got = _own_walls(g, 0.5, 3.0)
    if not walled:
        assert got is g
        return
    face = shapely.LineString([(11.4, 0.0), (11.4, 53.0)])
    assert got.shut.intersection(face.buffer(0.01)).length == pytest.approx(53.0, abs=1.0)
    apron = shapely.box(11.0, -10.0, 60.0, 60.0)
    ap = N(osm_ways=(), dem=N(z_many=lambda x, y: np.full(np.shape(x), 10.0)))
    strip, = _storey_edges(ap, got, [(ramp, 0, ramp.polygon)], (apron, shapely.Polygon()),
                           Law.for_airport(ICAO), 1.0, [], lambda *p: p)
    # (as far as the apron is a step over it: all but its head)
    assert 40.0 < shapely.union_all(strip).buffer(0.5).intersection(face).length < 53.0


def _walled(shapes, added, walls, ways=()):
    """``author_pads`` on ``shapes`` at the foot (10 m) of ``walls`` (top 16 m)."""
    from types import SimpleNamespace as N

    from auto_patch_v2.airport.wall_class import WallComponent
    from auto_patch_v2.geom.authored_ground import Ground
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar import author_pads as A
    law, notes = Law.for_airport(ICAO), []
    g = Ground("", "", "", tuple(shapes), {}, added=frozenset(added), outlines=(),
               levels=frozenset(s.n for s in shapes if s.kind == "pad"), stood=tuple(
                   WallComponent((w,), 6.0, "w", 0, top_y=6.0, seat_z=10.0) for w in walls))
    ap = N(dem=N(z_many=lambda x, y: np.where(np.asarray(x) < 28.0, 10.0, 16.0)), osm_ways=ways,
           taxi_nodes={}, taxi_edges=(), frame=N(transformers=lambda: (None, lambda x, y: (x, y))))
    g = A._banks_flat(g, ap, law, 0.5, notes)
    ap.authored_ground = g
    return A._pads_ended(dataclasses.replace(
        g, retaining=A._at_walls(g, ap, (), law, 0.5, notes)), notes, 0.5, 2.0), notes


def _box_shape(n, x0, y0, x1, y1, z=(10.0,) * 4, **kw):
    from auto_patch_v2.geom.authored_ground import Shape
    return Shape(kw.pop("kind", "pad"), 1, n, ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), z, **kw)


@pytest.mark.parametrize("why", ["a part of the wall", "a thin model on its face", "his own"])
def test_the_low_side_goes_on_under_the_part_of_a_wall_it_fronts(why):
    """KPHX Terminal 4's side walls (33.434830,-111.996980): the step is in the
    wall and none is drawn in front of it, whatever share of the wall is fronted."""
    walls = [shapely.box(27.5, -1.0, 29.5, 31.0)]
    if "thin" in why:
        walls.append(shapely.box(27.4, -1.0, 27.6, 31.0))
    top = 10.0 if "part" in why else 30.0
    got, _notes = _walled([_box_shape(3, 0.0, 0.0, 27.5, top)],
                          () if why == "his own" else {3}, walls)
    low = shapely.union_all([s.polygon for s in got.ground()])
    assert shapely.box(0.0, 0.0, 29.5, top).difference(low).area < 0.5
    assert low.difference(shapely.box(0.0, -1.0, 29.6, top + 1.0)).area < 0.5
    assert all(z == 10.0 for s in got.ground() for z in s.z)


def test_what_a_wall_leaves_of_the_low_level_behind_it_is_the_upper_side_s():
    """KPHX 33.436240,-111.997500: a garage's slab runs on under the road behind its
    wall; the sliver left there drew that road 5.6 m down."""
    got, _notes = _walled([_box_shape(3, 0.0, 0.0, 27.5, 30.0),
                           _box_shape(4, 32.0, 0.0, 34.0, 8.0)], {3, 4},
                          [shapely.box(27.5, -1.0, 28.5, 31.0)])
    assert max(s.polygon.bounds[2] for s in got.ground()) == pytest.approx(28.5)


@pytest.mark.parametrize("why, top", [("planted", 10.0), ("a road along it", 13.0),
                                      ("no wall", 13.0)])
def test_a_bank_up_the_foot_of_a_wall_is_flat_unless_a_road_runs_along_it(why, top):
    """KPHX 33.436132,-111.993478: planted slopes he drew up the foot of the walls of
    the road trench; inside a complex the ground is flat to the wall's foot."""
    from types import SimpleNamespace as N
    way = N(id=1, tags={"highway": "service"}, points=((25.0, -5.0), (25.0, 35.0)))
    bank = _box_shape(5, 22.5, 0.0, 27.5, 30.0, (10.0, 13.0, 13.0, 10.0), kind="floor", cls="bank")
    got, notes = _walled(
        [_box_shape(3, 0.0, 0.0, 22.5, 30.0), bank], {3},
        [shapely.box(27.5, -1.0, 28.5, 31.0) if why != "no wall" else shapely.box(80, 0, 81, 30)],
        (way,) if "road" in why else ())
    (his,) = [s for s in got.ground() if s.n == 5]
    assert max(his.z) == top
    assert any(n.startswith("authored_bank_flat") for n in notes) == (top == 10.0)


@pytest.mark.parametrize("road, east", [
    ((8.0, 8.0), 20.0), ((12.0, 12.0), 40.0),
    ((16.0, 8.0), 40.0),        # a viaduct that comes down past the pad (33.436150,-111.986553)
    ((11.0, 7.0), 30.0)])       # ... and on it
def test_a_pad_of_ours_ends_at_the_lower_road_its_model_stands_over(road, east):
    """KPHX's pier D2 stands over a drawn road 2 m lower than its base: the
    ground of its pad stood on the road (docs/SEATING-CONTRACT.md, roads)."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.planar.author_pads import _pads_ended

    def plan(x0, x1):
        return (x0, 0.0), (x1, 0.0), (x1, 30.0), (x0, 30.0)
    pads = [Shape("pad", 1, n, plan(0.0, 40.0), (10.0,) * 4) for n in (3, 4)]
    z = (road[0], road[1], road[1], road[0])
    deck = Shape("deck", 1, 5, plan(20.0, 60.0), z, z2=z, derived=True)
    notes = []
    got = _pads_ended(Ground("", "", "", (*pads, deck), {}, added=frozenset({3})), notes,
                      0.5, 2.0)
    ends = {s.n: s.polygon.bounds[2] for s in got.of("pad")}
    assert ends == {3: pytest.approx(east), 4: 40.0}         # (4 is his own)
    assert bool(notes) == (east < 40.0)


@pytest.mark.parametrize("out, up, moves, walled, slopes", [
    (1.5, 5.0, 0.0, 1.0, 0.0), (30.0, 5.0, 0.0, 0.0, 0.0), (1.5, 1.5, 0.0, 0.0, 0.0),
    (1.5, 2.3, 1.2, 1.0, 0.0), (1.5, 2.3, 0.0, 0.0, 0.0), (1.5, 2.3, 0.0, 1.0, 0.05)])
def test_a_pad_of_ours_ends_in_a_wall_where_a_mapped_road_leaves_a_bank_no_room(
        out, up, moves, walled, slopes):
    """KPHX 33.433922,-111.982963: the bank of a garage's pad buried the street 2 m
    off it by up to 3.2 m; no pavement is drawn there.  The storey is the one there will
    be: its ground moves 1.4 m up to the apron.  Pieces that join at one height are one pad
    (33.434775,-111.982348: the corner piece was 2.5 m up, and its bank took the roads)."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.airport import OsmWay
    from auto_patch_v2.planar.object_floor_cells import _storey_edges
    s = Shape("pad", 1, 3, ((0.0, 0.0), (40.0, 0.0), (40.0, 20.0), (0.0, 20.0)), (FIELD + up,) * 4)
    # (the piece it joins, over ground that falls away under it)
    t = Shape("pad", 1, 5, ((-30.0, 0.0), (0.0, 0.0), (0.0, 20.0), (-30.0, 20.0)),
              (FIELD + up,) * 4)
    met = Shape("contact", 1, 4, ((0.0, 0.0), (5.0, 0.0)), (FIELD - moves,) * 2,
                meets="airside")
    of = {"contact": [met]}
    g = N(added={3, 5}, roads=(), outlines=(), landings=(), banks=(), railed=(), uncut=(),
          tracks=(), bridge_ends=(),
          between=(), shut=None, on_road=lambda *_s: False, retaining=(), stood=(),
          of=lambda *k: of.get(k[0], []), shapes=(s, t, met), placed=(), bridges=(),
          led=(), moving=lambda: (1,))
    dem = Dem()
    dem.z_many = lambda x, y: FIELD + slopes * np.minimum(np.asarray(x, float), 0.0)
    way = OsmWay(-7, "airport_small_roads", ((40.0 + out, -60.0), (40.0 + out, 80.0)), False,
                 {"highway": "service"})
    void, _t = _storey_edges(N(dem=dem, osm_ways=(way,)), g,
                             [(s, 0, s.polygon), (t, 0, t.polygon)],
                             (shapely.box(500, 0, 540, 20), shapely.Polygon()),
                             Law.for_airport(ICAO), 1.0, [], lambda *p: p)
    face = shapely.LineString(s.pts[1:3])
    assert shapely.union_all(void).buffer(0.01).intersection(face).length == pytest.approx(
        20.0 * walled, abs=0.5)


def test_walls_that_end_by_one_another_make_one_line():
    """KPHX: 0.5 m of a pad's edge between two walls kept a taxiway's vertex
    on the road level, and the taxiway came down 3 m."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.object_floor_cells import _storey_edges
    z = (FIELD - 5.0,) * 4
    s = Shape("floor", 1, 3, ((0.0, 0.0), (40.0, 0.0), (40.0, 20.0), (0.0, 20.0)), z)
    of = {"contact": [Shape("contact", 1, 4, ((0.0, 0.0), (5.0, 0.0)), z[:2], meets="airside")]}
    g = N(added={3}, roads=(), outlines=(), landings=(), banks=(), railed=(), uncut=(),
          tracks=(), bridge_ends=(), between=(),
          on_road=lambda *_s: False, shut=None, stood=(),
          retaining=tuple(
        N(poly=shapely.box(39.75, a, 40.25, b)) for a, b in ((0.0, 8.0), (9.7, 20.0))),
          of=lambda *k: of.get(k[0], []), shapes=(s, *of["contact"]), placed=(),
          bridges=(), led=(), moving=lambda: (1,))
    void, = _storey_edges(N(dem=Dem(), osm_ways=()), g, [(s, 0, s.polygon)],
                          (shapely.box(40.0, -10.0, 90.0, 30.0), shapely.Polygon()),
                          Law.for_airport(ICAO), 1.0, [],
                          lambda *p: p)
    assert shapely.LineString(s.pts[1:3]).difference(shapely.union_all(void).buffer(0.01)).is_empty


def test_a_corner_the_map_welds_to_a_higher_pad_has_its_band():
    """KPHX's fire station: two pads 4.7 m apart in height, their corners
    0.12 m apart in plan, were one vertex and the ground sloped inside the
    higher one."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.planar.object_floor_cells import _steps

    def face(n, x, y, z):
        s = Shape("pad", n, n, ((x, y), (x + 20.0, y), (x + 20.0, y + 20.0), (x, y + 20.0)),
                  (z,) * 4)
        return (s, 0, s.polygon)
    low, high = _steps(N(of=lambda *_k: [], outlines=(), added={1, 2}, bridge_ends=(),
                         retaining=()),
                       [face(1, 0.0, 0.0, 1.0), face(2, 20.12, 20.0, 6.0)],
                       1.0, 0.7, 0.5, [], lambda *p: p)
    assert high.is_empty and low.contains(shapely.Point(19.5, 19.5)) and low.area < 2.0


def test_a_floor_the_band_covers_whole_keeps_its_height():
    """KPHX: three strips 0.6 m wide, each a step under the next, are all
    band; their vertices are the author's, not whatever the ground beyond
    asks (drawn 5.8 m high).  So is the edge of his ground between two walls;
    where our apron comes to it, it is met there, and with nothing beyond
    the edge of a floor that is still there is the wall's top.  The edge of a road
    cut through his ground is the road's (KDFW: held 4 m up, a step along it)."""
    from types import SimpleNamespace as N

    from auto_patch_v2.constraints.object_floor import _walled_over
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    s = [Shape("floor", 1, k, ((x, 0.0), (x + w, 0.0), (x + w, 30.0), (x, 30.0)), (z,) * 4)
         for k, x, w, z in ((0, 0.0, 9.0, 5.0), (1, 9.0, 0.6, 4.0), (2, 9.6, 0.6, 3.0),
                            (3, 10.2, 9.0, 2.0))]
    at = {1: (9.3, 10.0), 2: (9.9, 10.0), 3: (9.6, 12.0), 4: (9.3, 0.1), 5: (9.3, 40.0),
          6: (9.9, 0.1), 7: (9.3, 29.9), 8: (9.9, 29.9), 9: (9.5, 12.0), 10: (9.3, 15.0)}
    pm = N(authored_ground=Ground("", "", "", tuple(s), {}), authored_shift={1: 0.5},
           vertices={v: N(xy=p, incident_faces=(0, {4: 1, 9: 2, 10: 3}.get(v, 0)), dem_z=0.0)
                     for v, p in at.items()},
           faces={0: N(role="retaining_wall", ref="w1#0"), 1: N(role="apron", ref="a"),
                  2: N(role="retaining_wall", ref="w2#0"), 3: N(role="service_road", ref="r")},
           edges={0: N(a=7, b=8, left_face=0, right_face=None),
                  1: N(a=6, b=2, left_face=0, right_face=0)})
    law = Law.for_airport(ICAO)
    whole = {f"object_floor:ag1.{k}" for k in range(4)}
    for left, open_edge in ((set(), {7: 4.5, 8: 3.5}), (whole, {})):
        got = {r.v: r.z for r in _walled_over(pm, law, set(at), set(), set(), left)}
        assert got == pytest.approx({1: 4.5, 2: 3.5, 3: 3.5, 6: 3.5, 9: 3.5, **open_edge})
    assert _walled_over(N(vertices=pm.vertices), law, set(at), set(), set(), whole) == []


@pytest.mark.parametrize("wide, foot", [(4.0, True), (30.0, False)])
def test_the_step_between_two_grounds_has_its_foot(wide, foot):
    """KPHX 33.434790,-111.994930: a gap of the map between a road's ground and the
    higher one had no level on its edge, which stood at the survey's height, a slab in front
    of the wall; a field has its wall's top there.  KPHX 33.436040,-112.003520: the wall
    of the low floor takes that floor's level, also where the high one is nearer."""
    from types import SimpleNamespace as N

    from auto_patch_v2.constraints.object_floor import _walled_over
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    s = [Shape("floor", 1, k, ((x, y), (x + 20.0, y), (x + 20.0, y + 30.0), (x, y + 30.0)),
               (z,) * 4) for k, x, y, z in ((0, 0.0, 0.0, 1.0), (1, 20.0 + wide, 0.0, 6.0),
                                            (2, 0.0, 60.0, 1.0), (3, 20.2, 60.0, 6.0))]
    # (the gap is 1-2-3-4, as wide as it is long; 5 and 6 are on the edge of the high floor)
    at = {1: (20.0, 0.0), 2: (20.0, wide), 3: (20.0 + wide, wide), 4: (20.0 + wide, 0.0),
          5: (20.2, 70.0), 6: (20.2, 75.0)}
    pm = N(authored_ground=Ground("", "", "", tuple(s), {}), authored_shift={},
           vertices={v: N(xy=p, incident_faces=({5: 1, 6: 2}.get(v, 0),), dem_z=4.0)
                     for v, p in at.items()},
           faces={0: N(role="retaining_wall", ref="w1#0"),
                  1: N(role="retaining_wall", ref="object_floor_wall:ag1.2#1"),
                  2: N(role="retaining_wall", ref="object_floor_wall:ag1.3")},
           edges={k: N(a=a, b=b, left_face=0, right_face=None)
                  for k, (a, b) in enumerate(((1, 2), (2, 3), (3, 4), (4, 1)))})
    whole = {f"object_floor:ag1.{k}" for k in range(4)}
    got = {r.v: r.z for r in _walled_over(pm, Law.for_airport(ICAO), set(at), set(), set(), whole)}
    assert (got[5], got[6]) == (1.0, 6.0)
    assert [got.get(v) for v in (1, 2, 3, 4)] == ([1.0, 1.0, 6.0, 6.0] if foot else [None] * 4)


@pytest.mark.parametrize("up, role", [(0.9, "building"), (4.0, "groundside_pavement")])
def test_a_building_pad_gives_way_between_two_levels_of_the_author_s_ground(up, role):
    """One pad is one plane: between two contacts 100 m apart it may tilt
    0.9 m; 4 m is a slope of the paving there, not of a pad.  The apron page
    under the building ends at it either way."""
    from types import SimpleNamespace as N

    from auto_patch_v2.classify.roles import Cell
    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.object_floor_cells import _pads_on_one_level
    from auto_patch_v2.planar.reach_after_pads import NO_PAD
    con = [Shape("contact", 1, 0, ((0.0, 0.0), (0.0, 40.0)), (up, up), meets="road"),
           Shape("contact", 1, 1, ((100.0, 0.0), (100.0, 40.0)), (0.0, 0.0), meets="airside")]
    ring = ((0.0, 0.0), (100.0, 0.0), (100.0, 40.0), (0.0, 40.0))
    pad = Cell(0, "building", "building3", ring, (), None, None, "groundside", "pad", {})
    beside = dataclasses.replace(pad, ref="building4", ring=tuple((x + 100.0, y) for x, y in ring))
    page = dataclasses.replace(pad, role="apron", ref="pav1", side="airside",
                               ring=((-50.0, -50.0), (90.0, -50.0), (90.0, 90.0), (-50.0, 90.0)))
    notes = []
    law = Law.for_airport(ICAO)
    got = _pads_on_one_level(N(of=lambda *_k: con, outlines=None), [page, pad, beside], law, notes,
                             lambda *p: p)
    assert {c.ref: c.role for c in got} == {"pav1": "apron", "building3": role,
                                            "building4": "building"}
    assert any(NO_PAD in c.evidence for c in got) == (role != "building")
    left = next(shapely.Polygon(c.ring, c.holes) for c in got if c.ref == "pav1")
    assert left.area == pytest.approx(140.0 ** 2 - (role != "building") * 90.0 * 40.0)
    assert len(notes) == (role != "building")


# ── between the author's shapes (goal card author-heights 2026-12-21) ─────

#: structure 1's deck in the file, south and north edge
DECK_S, DECK_N = 10.000994513, 10.001356154


def _two_floors(north: "float | None") -> dict:
    """The sample with nothing of the file under structure 1's deck: a floor
    at 95 m that ends 5 m south of it, and one at ``north`` on from its north
    edge (None: none)."""
    doc = document()
    keep = [f for f in doc["features"] if f["properties"]["kind"] != "portal"]

    def floor(south, end, z):
        ring = [[WEST, south, z], [EAST, south, z], [EAST, end, z], [WEST, end, z]]
        return _feature("floor", 1, [ring + ring[:1]])
    keep[0] = floor(SOUTH, DECK_S - 5.0 / 110612.0, 95.0)
    if north is None:
        del keep[6]                                         # the north road contact
    else:
        keep[6]["geometry"]["coordinates"] = [[x, y, north] for x, y, _z in
                                              keep[6]["geometry"]["coordinates"]]
        keep.append(floor(DECK_N, NORTH, north))
    doc["features"] = keep
    return doc


def _drawn(n, west, east, south, north, z, to_xy):
    """A road surface the pack draws, as the reader hands it on: final."""
    from auto_patch_v2.geom.authored_ground import Shape
    pts = tuple(tuple(map(float, to_xy(*p))) for p in (
        (west, south), (east, south), (east, north), (west, north)))
    return Shape("deck", 1, n, pts, (z,) * 4, (z,) * 4, derived=True)


def test_our_ground_stays_under_a_road_the_pack_draws(world, patch, tmp_path):
    """docs/SEATING-CONTRACT.md, roads (KDFW: his roads up to 4.6 m under our
    ground): the road he draws (moved by the airport's shift, once) is the
    ceiling of the map's road and of ours round it, all of it road, with no
    step along it.  A drawn road with room for ours under it changes nothing,
    and over a taxiway the taxiway keeps its height."""
    from auto_patch_v2.law import Law
    from auto_patch_v2.pipeline.publication import way_profiles
    from auto_patch_v2.verify.way_step import read_ways
    mid, w = 0.5 * (WEST + EAST), 0.00008
    low, high, taxi = 101, 102, 103

    def roads(to_xy):
        yield _drawn(low, mid - w, mid + w, 9.9983, 9.9986, FIELD - 2.0, to_xy)
        yield _drawn(high, mid - w, mid + w, 9.9987, 9.99885, FIELD + 8.0, to_xy)
        # over the taxiway between the runway and structure 1's deck
        yield _drawn(taxi, WEST - 0.0007, WEST - 0.0005, 10.0011, 10.0012, FIELD - 2.0, to_xy)
    got = build(tmp_path, patch, drawn=roads)
    under = _faces(got, f"object_floor:under_road.{low}")
    shift = got.pm.authored_shift[1]         # the structure whose number it bears
    assert under and all(z <= FIELD - 2.05 + shift + 0.01 for z in _zs(got, under))
    limits = {s.n: s.polygon for s in got.airport.authored_ground.limits()}
    assert set(limits) == {low, high, taxi}
    road = [shapely.Polygon([got.pm.vertices[v].xy for v in got.pm.ring_vertices(f.ring)])
            for f in got.pm.faces.values() if f.role in ("service_road", "groundside_pavement")]
    road = shapely.union_all(road)
    assert limits[low].difference(road).area < 10.0          # (the grid of the map)
    assert all(z <= FIELD - 2.05 + shift + 0.01
               for z in got.on(limits[low], ("service_road", "groundside_pavement"), 0.0).values())
    law = Law.for_airport(ICAO)
    steps, _rail = read_ways(way_profiles(got.pm, got.z, got.airport, law), law,
                             got.airport.frame.transformers()[1])
    assert not [r for r in steps if limits[low].distance(shapely.Point(r["x"], r["y"])) < 30.0]
    assert road.intersection(limits[high]).area > 100.0
    assert not _faces(got, f"object_floor:under_road.{high}")
    notes = got.res.report["authored_ground"]["notes"]
    assert any(n.startswith("authored_road_under_airside") for n in notes), notes
    assert got.airport.authored_ground.plan.equals(world.airport.authored_ground.plan)
    def taxiway(w):
        near = w.on(limits[taxi], AIR, 60.0)
        return {w.pm.vertices[v].xy: z for v, z in near.items()}
    assert taxiway(got) and taxiway(got) == pytest.approx(taxiway(world), abs=0.01)
    assert got.pm.authored_shift == pytest.approx(world.pm.authored_shift)


@pytest.mark.parametrize("layer, rise, want, ends", [
    (None, 5.0, 25.0, None), ("1", 5.0, 0.0, None), (None, 0.1, 0.0, None),
    (None, -5.0, 25.0, None), (None, 5.0, 25.0, 108.0), (None, -5.0, 25.0, 91.0)])
def test_his_higher_level_gives_way_along_a_road(layer, rise, want, ends):
    """docs/SEATING-CONTRACT.md, no step along a road (KPHX Terminal 4: 5.8 m
    between his two levels, 0.2 m apart on one road): the higher level is cut
    along the road as far as it needs to climb at its steepest grade, with a
    wall band on either side; a road mapped above the ground cuts nothing, and
    levels a road can join stay whole.  Where the mapped way ends on the way up, the cut
    runs on along the next (KDFW: 4 m in 8)."""
    from types import SimpleNamespace

    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar import object_floor_cells as ofc
    law = Law.for_airport("TEST")

    def floor(n, x0, x1, z):
        return Shape("floor", 0, n, ((x0, -40.0), (x1, -40.0), (x1, 40.0), (x0, 40.0)), (z,) * 4)
    plans = [(s, 0, s.polygon) for s in (floor(1, 0.0, 99.0, 95.0), floor(2, 100.0, 200.0,
                                                                         95.0 + rise))]
    stops = (-20.0, *((ends,) if ends else ()), 220.0)
    ways = tuple(SimpleNamespace(id=-1, points=((a, 0.0), (b, 0.0)), tags={
        "highway": "service", **({"layer": layer} if layer else {})})
        for a, b in zip(stops, stops[1:], strict=False))
    notes = []
    got, road, sides = ofc._roads_through(SimpleNamespace(osm_ways=ways), plans, law, 0.5,
                                          notes, lambda x, y: (y, x))
    high = 2 if rise > 0.0 else 1
    lost = {s.n: s.polygon.area for s, _k, _q in plans}
    for s, _k, q in got:
        lost[s.n] -= q.area
    assert len(notes) == (want > 0.0) and lost[3 - high] == pytest.approx(0.0)
    if not want:
        return
    y = road.bounds[3]
    assert lost[high] == pytest.approx((2.0 * y + 1.0) * (want - 1.0), rel=0.02)
    ((shape, side),) = sides
    assert shape.n == high and side.area == pytest.approx(want - 1.0, rel=0.02)
    assert road.intersection(shapely.union_all([q for s, _k, q in got if s.n == high])).area < 1e-6


@pytest.mark.parametrize("why, want", [
    ("beside the slab", True), ("into the slab", False), ("the level moves down", False)])
def test_a_street_beside_a_slab_takes_the_margin_of_its_pad(why, want):
    """KPHX's station, 33.435025,-112.031408: a street 1 m inside the margin
    round the slab stood 6.4 m up with it; the margin gives way, to the slab."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.author_pads import _street_margins
    slab = shapely.box(5.0, 5.0, 95.0, 35.0)
    s = Shape("pad", 1, 3, ((0.0, 0.0), (100.0, 0.0), (100.0, 40.0), (0.0, 40.0)), (106.0,) * 4)
    line = ((50.0, -20.0), (50.0, 20.0)) if "into" in why else ((-20.0, -1.0), (120.0, -1.0))
    met = Shape("contact", 1, 4, ((0.0, 40.0), (0.0, 45.0)), (
        106.0 if "down" in why else 100.0,) * 2, meets="airside")
    g = N(outlines=(slab,), landings=(), banks=(), railed=(), uncut=(),
          tracks=(), bridge_ends=(), added=frozenset(),
          on_road=lambda _s: False, ground=lambda: [s],
          of=lambda _k: [met], shapes=(s, met), placed=(), bridges=(), led=(), moving=lambda: (1,))
    ap = N(osm_ways=(N(id=-1, points=line, tags={"highway": "service"}),),
           dem=N(z_many=lambda x, _y: np.full(np.shape(x), 100.0)),
           frame=N(transformers=lambda: (None, lambda x, y: (y, x))))
    notes = []
    road = _street_margins(g, ap, Law.for_airport("TEST"), notes)
    assert (road.area > 100.0) is want and bool(notes) is want
    assert road.intersection(slab).area == 0.0


def test_a_bank_stops_at_the_foot_of_a_street():
    """KPHX 33.434351,-112.036367: a mapped road that no pavement is drawn for,
    9.5 m off a track 8.7 m up, ran 4 m up the track's bank."""
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.pit_bank import pit_bank_pieces
    pad = shapely.box(0.0, 0.0, 60.0, 20.0)
    edge = shapely.get_coordinates(pad.exterior.segmentize(1.0))[:-1]
    airport = SimpleNamespace(runways=(), dem=SimpleNamespace(
        z_many=lambda xs, ys: np.full(len(xs), 50.0)))

    def bank(height, street):
        floor = SimpleNamespace(
            id="object_floor:ag1.0", kind="authored", hidden=False, footprint=pad, zero_z=0.0,
            bank_m=0.0, rim_banks=True, rim_tops=tuple((float(a), float(b), 50.0 + height)
                                                       for a, b in edge))
        return shapely.union_all([q for _r, q in pit_bank_pieces(
            [floor], airport, [], [], 0.5, 0.1, 5.0, Law.for_airport("TEST"),
            streets=[street])])
    beside, across = shapely.box(-20.0, 28.0, 80.0, 32.0), shapely.box(28.0, 10.0, 32.0, 80.0)
    assert bank(8.0, beside).intersection(beside).area < 0.01
    assert bank(8.0, across).intersection(across).area > 20.0
    assert bank(1.0, beside).area > 100.0
    # (and further off the bank is as wide as the street leaves it, no gap)
    assert bank(8.0, shapely.box(-90.0, 44.0, 150.0, 48.0)).contains(shapely.box(5, 20, 55, 26))


def test_a_bank_starts_at_his_edge_whatever_the_map_rounds():
    """KPHX 33.4335,-112.0360: the pad's own cell, a rounding wider than the pad,
    and the keep-out round two pads 0.7 m apart each held the bank half its width
    off the track: 8 m of sheer ground with spikes in it."""
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.pit_bank import pit_bank_pieces
    pads = [shapely.box(0.0, 0.0, 60.0, 20.0), shapely.box(60.7, 0.0, 90.0, 20.0)]
    airport = SimpleNamespace(runways=(), dem=SimpleNamespace(
        z_many=lambda xs, ys: np.full(len(xs), 50.0)))
    floors = [SimpleNamespace(
        id=f"object_floor:ag1.{k}", kind="authored", hidden=False, footprint=pad, zero_z=0.0,
        bank_m=0.0, rim_banks=True, rim_tops=tuple(
            (float(a), float(b), 58.0) for a, b in shapely.get_coordinates(
                pad.exterior.segmentize(1.0))[:-1])) for k, pad in enumerate(pads)]
    want = shapely.box(5.0, 20.01, 85.0, 26.0)

    def bank(apart, airside=(), claims=()):
        return shapely.union_all([q for _r, q in pit_bank_pieces(
            floors, airport, [], apart, 0.5, 0.002, 5.0, Law.for_airport("TEST"),
            airside=airside, claims=claims)])
    cell = shapely.box(0.0, 0.0, 60.0, 20.0004)
    assert bank([]).contains(want)
    assert bank([cell], [cell]).contains(want)
    assert bank([], claims=[shapely.box(0.0, 0.0, 90.0, 20.0)]).contains(want)
    # (another's cell beside him, and a road that runs out of his ground, keep
    # their stand-off)
    road = shapely.box(20.0, 5.0, 26.0, 28.0)
    assert bank([road]).intersection(road.buffer(3.0)).area < 0.01
    assert bank([shapely.box(20.0, 20.0, 40.0, 24.0)]).intersection(want).area < 0.8 * want.area


def test_pavement_drawn_past_his_wall_is_his_ground(monkeypatch):
    """KPHX 33.434829,-111.992797: 305 m2 of an apron's drawing lay over his bank
    at the foot of a bridge, joined to the apron by a neck 1 m wide."""
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar import reach_after_pads
    from auto_patch_v2.planar.object_floor_cells import aircraft_pavement
    apron, strip = shapely.box(0, 0, 100, 40), shapely.box(20, 42, 50, 54)
    page = shapely.union_all([apron, strip, shapely.box(20, 39, 21, 43)])
    cell = SimpleNamespace(ring=tuple(page.exterior.coords), holes=(), role="apron")
    monkeypatch.setattr(reach_after_pads, "without_aircraft", lambda parts, *_a: [
        not p.contains(shapely.Point(80, 20)) for p in parts])
    law, bank = Law.for_airport("TEST"), shapely.box(0, 40, 100, 80)

    def ours(*on):
        return shapely.union_all(aircraft_pavement(None, [cell], law, shapely.Polygon(), *on)[0])
    assert ours().intersection(strip).area == pytest.approx(strip.area)
    assert ours(bank, 2.0).intersection(strip).area < 1.0
    assert ours(bank, 2.0).contains(shapely.box(1, 1, 99, 39))
    assert ours(shapely.box(0, 90, 9, 99), 2.0).equals(page)


def test_our_ground_under_a_drawn_road_stands_clear_of_an_apron(monkeypatch):
    """KPHX 33.43679,-112.01054: at a corner with no wall drawn our ground stood
    one wall band off the apron, the distance the map welds: one apron corner on
    it held the apron 7 m down."""
    from types import SimpleNamespace

    from auto_patch_v2.law import Law
    from auto_patch_v2.planar import object_floor_cells as ofc
    law = Law.for_airport("TEST")
    apron = shapely.Polygon([(0, 0), (60, 60), (60, 0)])
    road = _drawn(1, -8.0, 30.0, 4.0, 12.0, 90.0, lambda x, y: (x, y))
    monkeypatch.setattr(ofc, "aircraft_pavement", lambda *_a: ([apron], []))

    def under(**lies):
        monkeypatch.setattr(ofc, "lies_over", lambda *_a: {road.structure: lies.get("up", 0.0)})
        return ofc._under_roads(
            SimpleNamespace(dem=Dem(), runways=(), osm_ways=()),
            SimpleNamespace(limits=lambda: (road,), path="a/b", cut_off=None), shapely.Polygon(),
            ([], [], shapely.Polygon()), law, 1.0, [], lambda x, y: (y, x))[0]
    floors = under()
    # (its structure will stand 20 m higher, over the ground: KPHX 33.43634,-111.99140;
    # but beside the apron, whose bank would lie over it: 33.43483,-112.00752)
    beside = apron.buffer(float(law.tables.emit.design.bank_min_width_m) + 0.1)
    high = shapely.union_all([f.footprint for f in under(up=20.0)])
    assert 0.0 < high.area < 0.6 * floors[0].footprint.area and beside.contains(high)
    ids = law.tables.emit.identity
    assert len(floors) == 1 and floors[0].footprint.area > 50.0
    assert floors[0].footprint.distance(apron) >= (
        ids.weld_spacing_m + 0.9 * ids.min_distinct_spacing_m)
    # (one drawn farther down than any ground is a stray part: RJTT 35.61762,139.83407)
    road = _drawn(1, -8.0, 30.0, 4.0, 12.0, 26.0, lambda x, y: (x, y))
    assert not under()


@pytest.mark.parametrize("low, wide", [(-1.0, 0.0), (0.65, 1.0)])
def test_our_ground_under_his_road_ends_at_its_edge_below_a_higher_face(low, wide):
    """KPHX 33.435278,-111.991713: his apron stands 0.65 m over our ground under a taxiway's
    bridge; with no strip in it the ground climbed through the edge of the deck."""
    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.planar.object_floor_cells import _beside_roads
    ring = ((0.0, 0.0), (20.0, 0.0), (20.0, 30.0), (0.0, 30.0))
    his = Shape("pad", 1, 0, ring, (10.0,) * 4)
    under = shapely.box(-8.0, 5.0, 0.0, 25.0)
    faces = np.array([[(*q, 10.0 - low) for q in t.exterior.coords[:3]]
                      for t in shapely.constrained_delaunay_triangles(under).geoms])
    notes = []
    strip, = _beside_roads([(his, "pad", his.polygon)], [shapely.Polygon()], [SimpleNamespace(
        footprint=under, faces=faces, id="r")], 1.0, 0.3, notes, lambda x, y: (y, x))
    assert strip.symmetric_difference(shapely.box(0.0, 5.0 - wide, wide, 25.0 + wide)).area < 0.5
    assert len(notes) == bool(wide)


def test_a_bridge_has_a_face_only_where_it_meets_the_ground():
    """KPHX 33.432635,-111.978092: the ground passes under his bridge 7.5 m
    down, and a face of ours under all of it stood 1.6 m over the survey a metre
    outside the bridge's outline, on the survey inside it."""
    from auto_patch_v2.geom.authored_ground import STEP_M, Shape
    ring = ((0.0, 0.0), (100.0, 7.0), (98.0, 19.0), (-2.0, 12.0))      # (askew to the grid)

    class Ground:
        def z_many(self, xs, ys):
            return np.full(len(xs), 10.0)

    def meets(west, east):
        z = (west, east, east, west)
        s = Shape("deck", 1, 0, ring, z, z, derived=True)
        return s, s.into_ground(Ground())
    s, got = meets(6.0, 18.0)                       # it leaves the ground a third along
    assert got.geom_type == "Polygon" and got.difference(s.polygon).area < 1e-6
    edge = shapely.get_coordinates(got)
    z = s.at(edge, second=True)
    assert z.max() == pytest.approx(10.0 + STEP_M, abs=0.02)            # the line they meet at
    assert s.polygon.difference(got.buffer(1e-3)).area > 0.6 * s.polygon.area
    inside = s.polygon.difference(got.buffer(0.01))
    assert s.at(shapely.get_coordinates(inside.buffer(-0.05)), second=True).min() > 10.0
    assert len(edge) < 80 and got.length < got.convex_hull.length * 1.01       # no stairs
    assert meets(16.0, 18.0)[1].is_empty
    assert meets(6.0, 8.0)[1].equals_exact(s.polygon, 0.02) or meets(
        6.0, 8.0)[1].symmetric_difference(s.polygon).area < 0.1


def test_the_part_of_a_road_that_meets_the_ground_is_one_piece():
    """KPHX 33.435169,-111.991959: the union of its cells in another order cut a
    road in two, and a scrap of it beside a trench 5 m down had a face of its own."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Shape
    c, s = np.cos(np.radians(39.0)), np.sin(np.radians(39.0))
    ring = tuple((round(x * c - y * s, 3), round(x * s + y * c, 3))
                 for x, y in ((0.0, 0.0), (200.0, 0.0), (200.0, 8.0), (0.0, 8.0)))
    z = (6.0, 18.0, 18.0, 6.0)
    got = Shape("deck", 1, 0, ring, z, z, derived=True).into_ground(
        N(z_many=lambda x, _y: np.full(np.shape(x), 10.0)))
    assert got.geom_type == "Polygon" and got.area == pytest.approx(540.0, abs=0.1)


def test_a_ramp_out_of_a_cut_to_nothing_ends_at_the_ground():
    """KPHX 33.43140,-112.03660: his ramp out of the cut under the freeway climbs to
    a plain he drew 7.6 m over the ground, and the road went over the hump.  A ramp
    up to a level of his (Terminal 4's garage, KMRY's fire station road) stays."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground, Shape

    def piece(n, x0, x1, a, b, cls):
        return Shape("floor" if cls == "cut" else "pad", 1, n, (
            (x0, 0.0), (x1, 0.0), (x1, 10.0), (x0, 10.0)), (a, b, b, a), author_shape=n, cls=cls)
    cut, ramp = piece(0, 0, 40, 4.0, 4.0, "cut"), piece(1, 40, 140, 4.0, 14.0, "ramp")
    top = piece(2, 140, 180, 14.0, 14.0, "level pad")
    dem = N(z_many=lambda x, _y: np.full(np.shape(x), 7.0))
    assert Ground("", "", "", (cut, ramp), {}).out_of_cuts() == {1}
    assert Ground("", "", "", (cut, ramp, top), {}).out_of_cuts() == frozenset()
    assert Ground("", "", "", (cut, ramp, top), {}, added=frozenset({2})).out_of_cuts() == {1}
    assert Ground("", "", "", (ramp, top), {}).out_of_cuts() == frozenset()
    assert Ground("", "", "", (), {}).out_of_cuts() == frozenset()
    left = ramp.into_ground(dem, -0.5, False)
    assert left.bounds == pytest.approx((40.0, 0.0, 65.0, 10.0), abs=0.1)


def test_a_drawn_road_is_no_shape_of_the_author_s():
    """Census: a derived surface is no ground, deck, structure or plan of the
    file's; the lowest of two is the limit."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape, undersides
    ring = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))
    s = [Shape("pad", 1, 0, ring, (5.0,) * 4), *(
        Shape("deck", 2, k, ring, (z,) * 4, (z,) * 4, derived=d)
        for k, z, d in ((1, 9.0, False), (2, 8.0, True), (3, 7.0, True)))]
    g = Ground("", "", "", tuple(s), {})
    assert [q.n for q in g.of("deck")] == [1] and g.moving() == (1, 2)
    assert dataclasses.replace(g, shapes=(s[0], s[2])).moving() == (1,)
    assert [q.n for q in g.limits()] == [3, 2]
    assert undersides(g.limits(), [(5.0, 5.0), (50.0, 5.0)], 0.1).tolist() == [7.0, np.inf]
    assert g.plan.area == pytest.approx(100.0)


@pytest.mark.parametrize("crest", [53.0, 52.0])
def test_a_ramp_that_bends_beside_a_wall_has_points_along_its_strip(world, crest):
    """KPHX 33.436000,-112.006525: the strip under a wall left a ramp with one edge of 52 m
    there, which ran 0.21 m off it where it bends; a ramp of one plane needs no point."""
    import dataclasses as dc

    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.object_floor_cells import authored_ground_cells
    along = ((0.0, 50.0), (20.0, crest), (40.0, 54.0))
    ramp = Shape("floor", 7, 0, (*((x, 0.0) for x, _z in along),
                                 *((x, 8.0) for x, _z in along[::-1])),
                 (*(z for _x, z in along), *(z for _x, z in along[::-1])))
    wall = Shape("wall", 7, 1, ((0.0, 0.0), (40.0, 0.0)), (56.0,) * 2, (50.0, 54.0), low="left")
    ap = dc.replace(world.airport, osm_ways=(), authored_ground=Ground(
        "", "g", "", (ramp, wall), {}, outlines=()))
    cells = authored_ground_cells(ap, dc.make_dataclass("Cells", [
        "cells", ("cut_lines", tuple, ()), ("keepouts", tuple, ())])([]),
        Law.for_airport(ICAO), [])[0].cells
    (floor,) = (q for q in cells if q.role != "retaining_wall")
    x = np.sort([p[0] for p in floor.ring if abs(p[1] - 1.0) < 0.01])
    at = np.arange(41.0)
    off = np.interp(at, x, ramp.at(np.c_[x, x * 0.0 + 1.0])) - ramp.at(np.c_[at, at * 0.0 + 1.0])
    assert np.abs(off).max() < 0.01 and (len(x) == 2) is (crest == 52.0)


def test_a_wall_along_many_faces_has_no_notch_between_them(world):
    """KMRY 36.58697,-121.84962: his ramp is strips side by side, their ends at
    one wall.  No strip's floor reaches the wall's top line, not even by a line
    of no width along the next one (the map's grid made a face of it, and the
    road over the wall took his foot's height there, 3 m down)."""
    import dataclasses as dc

    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.object_floor_cells import authored_ground_cells
    c, s = np.cos(1.176), np.sin(1.176)

    def at(u, v):
        return (1500.0 + u * c - v * s, 900.0 + u * s + v * c)
    strips = [Shape("floor", 7, k, (at(0, 1.63 * k), at(40, 1.63 * k), at(40, 1.63 * (k + 1)),
                                    at(0, 1.63 * (k + 1))), (50.0,) * 4) for k in range(21)]
    # (the last one only touches the end of the wall's strip)
    wall = Shape("wall", 7, 21, (at(0, 0), at(0, 32.6)), (53.0,) * 2, (50.0,) * 2, low="right")
    ap = dc.replace(world.airport, authored_ground=Ground("", "g", "", (*strips, wall), {},
                                                          outlines=()), osm_ways=())

    @dc.dataclass
    class Cells:
        cells: list
        cut_lines: tuple = ()
        keepouts: tuple = ()
    got = authored_ground_cells(ap, Cells([]), Law.for_airport(ICAO), [])[0].cells
    floors = {q.ref: shapely.Polygon(q.ring) for q in got if q.role != "retaining_wall"}
    assert len(floors) == 21
    assert floors.pop("object_floor:ag7.20").distance(wall.line) < 0.01
    assert min(f.distance(wall.line) for f in floors.values()) > 0.9


def test_an_open_edge_with_no_wall_takes_a_bank(world):
    """Rule R5: where the file has no wall and only open ground lies beyond
    his edge, a bank goes from the edge at its own height to the survey at
    the bank slope; none at his walls, his contacts or an aircraft strip."""
    from auto_patch_v2.model.planar import is_pit_bank_ref
    ground, floor = world.airport.authored_ground, world.at("floor", 1).polygon

    def plan(faces):
        return shapely.union_all([shapely.Polygon(
            [world.pm.vertices[v].xy for v in world.pm.ring_vertices(f.ring)]) for f in faces])
    bank = [f for f in world.pm.faces.values() if is_pit_bank_ref(f.ref) and "ag1.0" in f.ref]
    assert bank and {f.role for f in bank} == {"graded_strip"}
    crest, toe = [], []
    for v in {v for f in bank for v in world.pm.ring_vertices(f.ring)}:
        vx = world.pm.vertices[v]
        d = floor.distance(shapely.Point(vx.xy))
        (crest if d < 0.3 else toe).append((world.z[v], vx.dem_z, d))
    assert len(crest) > 20 and all(z == pytest.approx(FLOOR, abs=0.001) for z, _g, _d in crest)
    # 5 m as drawn at 1:3 (its shift, 1.6 m, is found after the map is cut)
    far = [(z, g) for z, g, d in toe if d > 14.5]
    assert len(far) > 20 and all(z == pytest.approx(g, abs=0.02) for z, g in far)
    # (past the road's own width a contact has open ground beside it)
    for kind, share in (("wall", 0.01), ("contact", 0.1)):
        lines = shapely.union_all([s.line for s in ground.of(kind)])
        assert plan(bank).intersection(lines).length < share * lines.length, kind
    air = [f for f in world.pm.faces.values() if (f.ref or "").startswith("adjacent_ground")]
    assert plan(bank).distance(plan(air)) > 2.5


def test_no_bank_stands_in_a_runway_strip(world):
    """An edge of his inside a runway's strip takes no bank, zoned there or
    not (KDFW 17L/35R: 2.1 m of bank abeam the runway)."""
    from auto_patch_v2.airport.runway_strip import strip_band
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.pit_bank import pit_bank_pieces
    law = Law.for_airport("TEST")
    x, y = world.airport.runways[0].ends[0].xy
    strip = shapely.union_all([strip_band(r, law) for r in world.airport.runways])
    near = strip.boundary.interpolate(strip.boundary.project(shapely.Point(x, y)))
    hole = near.buffer(12.0, cap_style="square")            # half in, half out
    floor = next(f for f in world.pm.object_floors if f.rim_tops)
    edge = shapely.get_coordinates(hole.exterior.segmentize(1.0))[:-1]
    floor = dataclasses.replace(floor, footprint=hole, rim_tops=tuple(
        (float(a), float(b), 5.0) for a, b in edge))
    got = shapely.union_all([q for _r, q in pit_bank_pieces(
        [floor], world.airport, [], [], 0.5, 0.1, 5.0, law)])
    assert got.area > 100.0 and got.intersection(strip).area < 0.01


def test_past_the_top_of_a_drop_his_edge_takes_its_bank():
    """The strip ends at the top of a drop beyond a runway end (RULINGS
    2026-10-15g (C)), so an edge of his past it slopes to the survey (KMRY
    28L: two pads there stood 1.3-3 m over the ground on sheer sides)."""
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.end_area import end_area_lengths
    from auto_patch_v2.planar.pit_bank import pit_bank_pieces
    law = Law.for_airport("TEST")

    class Hill:
        """Level to 100 m past the end at x = 0, then falling 1 in 4."""
        def z(self, x, _y):
            return 50.0 - 0.25 * max(0.0, float(x) - 100.0)

        def z_many(self, xs, ys):
            return np.array([self.z(x, y) for x, y in zip(xs, ys, strict=True)])
    end = SimpleNamespace(approach="visual", displaced_m=None, xy=(0.0, 0.0))
    rw = SimpleNamespace(id="09/27", code_number=4, code_letter="D", ends=(
        SimpleNamespace(**{**vars(end), "xy": (-2000.0, 0.0)}), end))
    airport = SimpleNamespace(runways=(rw,), dem=Hill())
    top = end_area_lengths(airport, law)[rw.id][1]
    assert 90.0 < top < 120.0

    def banked(x):
        pad = shapely.box(x, -10.0, x + 20.0, 10.0)
        edge = shapely.get_coordinates(pad.exterior.segmentize(1.0))[:-1]
        floor = SimpleNamespace(
            id="object_floor:ag1.0", kind="authored", hidden=False, footprint=pad, zero_z=0.0,
            bank_m=10.0, rim_banks=True, rim_tops=tuple((float(a), float(b), 45.0)
                                                        for a, b in edge))
        return shapely.union_all([q for _r, q in pit_bank_pieces(
            [floor], airport, [], [], 0.5, 0.1, 5.0, law)])
    assert banked(40.0).area < 0.01
    past = banked(top + 15.0)
    assert past.area > 600.0 and past.bounds[0] > top - 0.01


def test_the_banks_of_two_of_his_edges_on_one_level_meet():
    """A slot between two of his pads, narrower than half a bank, is sloped
    from the one to the other where they stand on one level, and their banks
    are one surface; between two levels it stays as it was (KMRY 28L: a trench
    4 m wide from the runway-end pad to the approach lights)."""
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.pit_bank import pit_bank_pieces
    law = Law.for_airport("TEST")
    airport = SimpleNamespace(runways=(), dem=SimpleNamespace(
        z_many=lambda xs, ys: np.full(len(xs), 50.0)))
    slot = shapely.box(20.2, 2.0, 23.8, 18.0)
    for other, joined in ((51.3, True), (54.0, False)):
        floors = []
        for k, (x, z) in enumerate(((0.0, 51.5), (24.0, other))):
            pad = shapely.box(x, 0.0, x + 20.0, 20.0)
            edge = shapely.get_coordinates(pad.exterior.segmentize(1.0))[:-1]
            floors.append(SimpleNamespace(
                id=f"object_floor:ag1.{k}", kind="authored", hidden=False, footprint=pad,
                zero_z=0.0, bank_m=20.0, rim_banks=True,
                rim_tops=tuple((float(a), float(b), z) for a, b in edge)))
        got = pit_bank_pieces(floors, airport, [], [], 0.5, 0.1, 5.0, law)
        share = shapely.union_all([q for _r, q in got]).intersection(slot).area / slot.area
        assert (share > 0.99) if joined else (share < 0.01)
        assert len(got) == 1


def test_an_edge_he_blends_is_an_open_edge_though_it_lies_on_the_survey():
    """His structure's shift is found after the map is cut and may lift such
    an edge off the survey; one he does not blend is on the ground already."""
    from auto_patch_v2.airport.object_floor import ObjectFloor
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.object_floor_cells import _open_edges
    law = Law.for_airport("TEST")
    pad = shapely.box(0.0, 0.0, 20.0, 20.0)
    tri = [((0.0, 0.0, 50.2), (20.0, 0.0, 50.2), (20.0, 20.0, 50.2)),
           ((0.0, 0.0, 50.2), (20.0, 20.0, 50.2), (0.0, 20.0, 50.2))]
    dem = SimpleNamespace(z_many=lambda xs, ys: np.full(len(xs), 50.0))
    for blend in (0.0, 10.0):
        floor = ObjectFloor("object_floor:ag1.0", "pad", "f", (), 0.0, 50.2, pad, np.array(tri),
                            kind="authored", clearance_m=0.0, bank_m=blend)
        out = _open_edges([floor], pad, shapely.Polygon(), dem, law, [])[0]
        assert bool(out.rim_tops) == (blend > 0.0) == out.rim_banks


def test_a_sliver_of_our_ground_never_joins_the_author_s():
    """His shapes keep their plan: a sliver of a bank between two of his
    floors (KMRY: 1.5 m wide, one 20 m over the other) goes to neither."""
    from auto_patch_v2.planar.overlay import Region, dissolve_sliver_zones
    low, high = shapely.box(0, 0, 10, 10), shapely.box(11, 0, 21, 10)
    sliver, road = shapely.box(10, 0, 11, 10), shapely.box(0, 10, 21, 20)

    def region(role, ref, q, source="cell"):
        return Region(role, ref, q, None, None, "airside", source)
    faces = [(q, region("object_pad", f"object_floor:ag1.{i}", q))
             for i, q in enumerate((low, high))]
    thin = [(sliver, region("graded_strip", "pit_bank:object_floor:ag1.0:0#0", sliver, "zone"))]
    got, joined, dropped, _area, _rows = dissolve_sliver_zones(faces + thin, 25.0, 2.0)
    assert (joined, dropped) == (0, 1) and [q for q, _r in got] == [low, high]
    paved = [(road, region("service_road", "road", road))]
    got, joined, dropped, _area, _rows = dissolve_sliver_zones(faces + thin + paved, 25.0, 2.0)
    assert (joined, dropped) == (1, 0) and [q for q, _r in got][:2] == [low, high]


def test_the_author_s_ground_holds_at_his_hangar_and_the_rest_is_ours():
    """RULINGS 2026-12-21d: his ground lies 1 m under a whole apron and its
    surroundings; it holds under the hangar and 5 m round it, at his heights,
    and nowhere else.  The apron meets it there; no pad of ours is minted
    under the hangar, and a file without outlines is as it was."""
    from types import SimpleNamespace as N

    from auto_patch_v2.classify.roles import Cell
    from auto_patch_v2.geom.authored_ground import Ground, Placed, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.author_pads import at_objects
    from auto_patch_v2.planar.object_floor_cells import _pads_on_one_level
    law = Law.for_airport(ICAO)

    def cell(role, q):
        return Cell(0, role, role, tuple(q.exterior.coords[:-1]), (), 4, "E", "airside", "", {})
    hall = shapely.box(80, 80, 110, 110)
    whole = Shape("pad", 0, 0, tuple(shapely.box(-50, -50, 250, 250).exterior.coords[:-1]),
                  (99.0,) * 4)
    # a heightmap away from every object, and one under the hangar's corner
    away = Shape("floor", 0, 1, ((150.0, 150.0), (200.0, 150.0), (200.0, 200.0),
                                 (150.0, 200.0)), (97.0, 98.0, 99.0, 98.0))
    under = Shape("floor", 0, 2, ((60.0, 60.0), (90.0, 60.0), (90.0, 90.0), (60.0, 90.0)),
                  (96.0, 97.0, 98.0, 97.0))
    g, line = AG.standing(
        Ground("", "", "", (whole, away, under), {}, outlines=(hall,)))
    got = {s.n: s for s in g.ground()}
    assert sorted(got) == [0, 1, 2] and "1 standing object" in line
    assert got[0].polygon.area == 300.0 ** 2
    cells = [cell("runway", shapely.box(0, -200, 200, -150)),
             cell("apron", shapely.box(0, 0, 200, 200))]
    field = N(pavements=(), startups=(N(xy=(20.0, 20.0)),), taxi_edges=(), taxi_nodes={},
              osm_ways=(), dem=Dem(), frame=N(transformers=lambda: (None, lambda *p: p)),
              authored_ground=g)
    # (a pad of ours there says where the complex meets the apron, and holds nothing)
    ours = at_objects(N(**{**vars(field), "authored_ground": dataclasses.replace(
        g, shapes=(under,), added=frozenset({2}))}), cells, law, []).of("contact")
    assert ours and {s.meets for s in ours} == {"pad"}
    # (and under a model alone only on the pavement: KPHX, a lot raised under parked cars)
    bed, cars = (Placed("a", (k,), "bed.obj", 0.0, 0.0, at, 99.0, 0.0, 30.0, at, 0.0, True, 0.0,
                        "fixed", k + 5) for k, at in enumerate(((95.0, 95.0), (300.0, 95.0))))
    lone = [Shape("pad", k, 15 + k, tuple(shapely.box(x, 80, x + 30, 110).exterior.coords[:-1]),
                  (99.0,) * 4) for k, x in ((5, 80), (6, 285))]
    q = at_objects(N(**{**vars(field), "authored_ground": Ground(
        "", "", "", tuple(lone), {}, outlines=(hall,), placed=(bed, cars),
        added=frozenset({20, 21}))}), cells, law, [])
    assert [s.n for s in q.ground()] == [20]
    g = at_objects(field, cells, law, [])
    met = shapely.union_all([s.line for s in g.of("contact") if s.meets == "airside"])
    assert met.length == pytest.approx(4 * 30.0 + 2 * np.pi * 5.0, rel=0.02)
    assert any(set(s.z) == {99.0} for s in g.of("contact"))
    # (his ramp under the apron is the apron's, his cut goes down through it: KPHX
    # 33.436280,-111.998000, a garage's ramp had no floor under 6 m of apron)
    # (and so does his ramp between two walls that no aircraft crosses: KPHX
    # 33.434554,-112.006729, a stand on it says the pavement there is ours)
    for cls, between, stand, held in (("ramp", (), 20.0, 0.0), ("cut", (), 20.0, 240.0),
                                      ("ramp", (9,), 20.0, 240.0), ("ramp", (9,), 153.0, 0.0)):
        ramp = Shape("floor", 0, 3, tuple(shapely.box(20, 150, 60, 156).exterior.coords[:-1]),
                     (93.0, 98.0, 98.0, 93.0), cls=cls, author_shape=9)
        q = at_objects(N(**{**vars(field), "startups": (N(xy=(30.0, stand)),),
                            "authored_ground": dataclasses.replace(
            g, shapes=(*g.shapes, ramp), between=frozenset(between))}), cells, law, [])
        assert q.own(ramp).area == pytest.approx(held, abs=1.0), (cls, between, stand)
    plain = Ground("", "", "", (whole,), {})
    assert AG.standing(plain) == (plain, "")
    assert at_objects(N(**{**vars(field), "authored_ground": plain}), cells, law, []) is plain
    # a file that names no standing object keeps none of his ground: all ours
    none, _line = AG.standing(dataclasses.replace(g, outlines=()))
    assert at_objects(N(**{**vars(field), "authored_ground": none}), cells, law, []).ground() == ()
    notes = []
    pads = _pads_on_one_level(g, [cells[1], cell("building", hall)], law, notes, lambda *p: p)
    assert not any(c.role == "building" for c in pads) and len(notes) == 1


def _street():
    """A pad 40 m wide at 10 m, a ramp down from its east edge, a street on from
    the ramp's foot to a second pad, and on their own a pit with his 1 m edges,
    a slope of 45 % and a lot of 3 %; the survey is flat at 10 m."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground, Shape

    def sq(n, x0, x1, y0, y1, z0, z1, tool="ribbon", blend=5.0):
        return Shape("pad" if z0 == z1 else "floor", 0, n,
                     ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), (z0, z1, z1, z0),
                     tool="flatten" if z0 == z1 else tool, author_shape=n + 10, blend_m=blend)
    shapes = (sq(0, 0, 40, 0, 40, 10.0, 10.0), sq(1, 40, 70, 10, 20, 10.0, 6.4, blend=20.0),
              sq(2, 70, 170, 10, 20, 6.4, 4.4, blend=20.0),
              sq(3, 170, 210, 0, 40, 4.4, 4.4, blend=20.0),
              sq(4, 300, 360, 0, 20, 5.0, 5.0, blend=1.0),
              sq(5, 400, 420, 0, 40, 10.0, 19.0, blend=40.0),
              sq(6, 500, 560, 0, 50, 10.0, 11.8, blend=20.0))
    dem = N(z=lambda _x, _y: 10.0, z_many=lambda x, _y: np.full(len(np.atleast_1d(x)), 10.0))
    return Ground("", "", "", shapes, {}, outlines=(shapely.box(5, 5, 15, 15),)), dem


def test_each_shape_is_named_for_what_it_is():
    """RULINGS 2026-12-22b: "classified correctly, not everything a
    tunnel_trench unless it's actually a cut below grade"."""
    from auto_patch_v2.law import Law
    g, dem = _street()
    law = Law.for_airport(ICAO)
    named = AG.named(g, dem, (), law)
    assert [s.cls for s in named.ground()] == [
        "level pad", "ramp", "road strip", "level pad", "cut", "bank", "sloped lot"]
    # a mapped road along it makes a short strip a road
    short = shapely.LineString([(500.0, 25.0), (560.0, 25.0)])
    assert named.classes(dem, [short], law)[16][0] == "sloped lot"       # (50 m wide)
    from auto_patch_v2.classify.rules import load_rules
    by, rules = law.tables.structures.building_pad, load_rules()
    assert (by.author_road_max_width_m, by.author_road_min_share, by.author_road_min_aspect) == (
        rules.service.free_max_width_m, rules.lot.through_min_fraction,
        rules.groundside.road_ribbon_min_aspect)


def test_his_blend_is_a_bank_unless_a_wall_model_holds_the_drop(tmp_path):
    """RULINGS 2026-12-25a, KMRY 36.58676,-121.85042: an edge he blends over a
    bank's width is no wall, however steep; one he blends over 1 m is, and so is a
    blended one along which a wall of his models stands to half the drop."""
    from auto_patch_v2.geom.authored_ground import Placed
    from auto_patch_v2.law import Law
    from test_underside_grid import model
    g, dem = _street()
    law = Law.for_airport(ICAO)
    drawn = AG.named(g, dem, (), law)
    (w,) = AG.walled(drawn, None, dem, law).of("wall")
    assert w.line.length == pytest.approx(160.0) and set(w.z) == {10.0} and set(w.z2) == {5.0}
    pit = drawn.drawn()[14][0].polygon
    assert pit.buffer(0.01).covers(w.low_strip(1.0))
    soft = dataclasses.replace(drawn, shapes=tuple(
        dataclasses.replace(s, blend_m=5.0) for s in drawn.shapes if s.n == 4))
    assert not AG.walled(soft, None, dem, law).of("wall")
    for top, length in ((5.0, 60.0), (1.5, 0.0)):       # (of a drop of 5 m, along one side)
        model(tmp_path / "wall.obj", (0, -0.25, 60, 0.25, top, "walls"))
        models = AG.Models(soft, str(tmp_path),
                           {"a": "OBJECT_DEF wall.obj\nOBJECT_MSL 0 300 0 5 0"},
                           lambda lon, lat: (lon, lat))
        at = Placed("a", (0,), "wall.obj", 0.0, 300.0, (300.0, 0.0), 5.0, 0.0, 60.0,
                    (300.0, 0.0), 0.0, True, 0.0, "fixed", 0)
        got = AG.walled(dataclasses.replace(soft, placed=(at,)), models, dem, law).of("wall")
        assert sum(s.line.length for s in got) == pytest.approx(length, abs=4.0), top


@pytest.mark.parametrize("walls, kept", [((-5.5, 5.5), True), ((5.5,), False), ((-9.0, 9.0), False),
                                         ((), False)])
def test_his_ramp_between_the_walls_of_a_riding_model_is_kept(tmp_path, walls, kept):
    """KPHX 33.434554,-112.006729, RULINGS 2026-12-24b: the garage rides on the
    ground, so the file outlines nothing at its ramp; its walls along most of
    the ramp's edge keep it; a wall along one side, two some way off, or none, do not."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from test_underside_grid import model
    law = Law.for_airport(ICAO)
    ramp = Shape("floor", 0, 1, ((-40.0, -5.0), (40.0, -5.0), (40.0, 5.0), (-40.0, 5.0)),
                 (3.0, 8.0, 8.0, 3.0), cls="ramp", author_shape=1)
    ground = Ground("", "", "", (ramp,), {"a": N(msl_rows=0, sheets=())}, outlines=())
    # each wall a slab half a metre wide, 5 m tall
    model(tmp_path / "wall.obj", (-40, -0.25, 40, 0.25, 5.0, "walls"))
    dump = "\n".join(["OBJECT_DEF wall.obj", *(
        f"OBJECT 0 0 {n} 0" for n in walls)])
    models = AG.Models(ground, str(tmp_path), {"a": dump}, lambda lon, lat: (lon, lat))
    between = AG.between_walls(ground, models, law)
    assert between == (frozenset({1}) if kept else frozenset())


def test_the_models_on_another_ground_read_no_file_again(tmp_path):
    """A pack's model is parsed once whatever is found of the ground it stands on."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from test_underside_grid import model

    def at(z):
        return Ground("", "", "", (Shape("floor", 0, 1, (
            (-50.0, -50.0), (50.0, -50.0), (50.0, 50.0), (-50.0, 50.0)), (z,) * 4),), {})
    model(tmp_path / "hut.obj", (-5, -5, 5, 5, 3.0, "walls"))
    models = AG.Models(at(10.0), str(tmp_path), {"a": "OBJECT_DEF hut.obj\nOBJECT 0 0 0 0"},
                       lambda lon, lat: (lon, lat))
    low = models.points("a", 0)[:, 2].min()
    (tmp_path / "hut.obj").unlink()
    assert models.on(at(12.0)).points("a", 0)[:, 2].min() == low + 2.0
    assert models.points("a", 0)[:, 2].min() == low


def test_a_model_the_pack_draws_as_ground_is_no_standing_object():
    """RULINGS 2026-12-21d, KMRY's terraces off runway 28L's end: the faces
    the converter took from a terrace model are that model's, no ground of his
    (``authored_links.derived``), and the model they lie in is no standing object."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape

    def sq(n, x, y, w, z, model=True):
        return Shape("floor", 0, n, ((x, y), (x + w, y), (x + w, y + w), (x, y + w)),
                     (z,) * 4, model=model)
    terrace, hut = shapely.box(0, 0, 100, 100), shapely.box(300, 0, 310, 10)
    pieces = (sq(0, 10, 10, 20, 50.0), sq(1, 40, 10, 20, 51.0), sq(2, 290, -10, 30, 52.0))
    faces = [s.polygon for s in pieces]
    g, line = AG.standing(Ground("", "", "", (), {}, outlines=(terrace, hut)), faces)
    assert g.outlines == (hut,) and "1 model(s) the pack draws as ground" in line


def test_a_page_the_package_records_as_bare_soil_is_no_pavement():
    """Soil under half a page is no pavement but where a pavement record lies
    over it or an aircraft path runs; a file with no records leaves the pages."""
    from auto_patch_v2.geom.authored_ground import Ground
    from auto_patch_v2.model.airport import Pavement

    def record(kind, q):
        return {"class": kind, "outlines": [[list(p) for p in q.exterior.coords]]}
    doc = {"pavement": [record("soil", shapely.box(100, 0, 200, 100)),
                        record("pavement", shapely.box(150, 0, 200, 20))],
           "paths": [{"type": "taxi", "line": [[100, 100], [200, 100]]},
                     {"type": "vehicle", "line": [[100, 50], [200, 50]]}]}
    bare = AG._bare(doc, lambda x, y: (x, y))
    page = Pavement("pav1", None, tuple(shapely.box(0, 0, 200, 100).exterior.coords[:-1]), ())
    left = AG.paved(Ground("", "", "", (), {}, bare=bare), (page,))
    area = {p.id: shapely.Polygon(p.outer, p.holes).area for p in left}
    assert sum(area.values()) == pytest.approx(10000 + 50 * 20 + 100 * 15, rel=0.01)
    assert max(area, key=area.get) == "pav1"
    assert AG.paved(Ground("", "", "", (), {}), (page,)) == (page,)
    # a two-point sheet of the DSF covers no ground, and stops no build
    line = dataclasses.replace(page, outer=tuple(page.outer[:2]))
    assert AG.paved(Ground("", "", "", (), {}, bare=bare), (line,)) == (line,)


def _box_obj(path, w, d, lo, hi):
    """A solid box ``w`` east by ``d`` north of its origin, ``lo`` to ``hi`` up."""
    v = [(x, y, z) for y in (lo, hi) for x, z in ((0, 0), (w, 0), (w, -d), (0, -d))]
    _write_obj(path, v, [0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6, 0, 4, 5, 0, 5, 1])


def _write_obj(path, v, tri):
    path.write_text(
        "I\n800\nOBJ\n\nPOINT_COUNTS %d 0 0 %d\n" % (len(v), len(tri))
        + "".join("VT %g %g %g 0 1 0 0 0\n" % p for p in v)
        + "".join("IDX %d\n" % i for i in tri) + "TRIS 0 %d\n" % len(tri),
        encoding="utf-8", newline="\n")


@pytest.mark.parametrize(("foot", "taxi", "clear"), [
    (-9.0, 60.0, True), (-4.0, 60.0, False), (-9.0, 900.0, False)])
def test_a_deck_on_columns_down_to_the_survey_keeps_none_of_his_ground(
        tmp_path, foot, taxi, clear):
    """KPHX's train over 24th Street, 33.43520,-112.03460: his one flat sheet is 8 m
    over the survey there.  The deck's columns go down to the survey, so the ground
    under it is ours; the station's floor lies on his sheet and keeps it, as do a
    deck whose columns end over the survey and a pack with no taxi line on his
    ground to read the survey's level by."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    v, tri = [], []

    def box(x0, x1, z0, z1, y0, y1):
        k = len(v)
        v.extend((x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1))
        tri.extend(k + i for i in (0, 1, 3, 0, 3, 2, 4, 5, 7, 4, 7, 6, 0, 1, 5, 0, 5, 4,
                                   2, 3, 7, 2, 7, 6, 0, 2, 6, 0, 6, 4, 1, 3, 7, 1, 7, 5))
    box(0, 60, 0, 8, 5.0, 6.0)
    for x in (10, 30, 50):
        box(x, x + 1, 3, 4, foot, 5.0)
    box(60, 90, 0, 8, 0.0, 6.0)
    _write_obj(tmp_path / "train.obj", v, tri)
    sheet = Shape("pad", 0, 0, ((-20, -30), (120, -30), (120, 80), (-20, 80)), (108.0,) * 4)
    apron = Shape("pad", 0, 1, ((-20, 80), (120, 80), (120, 99), (-20, 99)), (100.0,) * 4)

    class Survey:
        def z_many(self, x, _y):
            return np.full(len(x), 100.0)
    plan = shapely.box(0, -8, 90, 0)
    g = Ground("", "", "", (sheet, apron), {"a.dsf": SimpleNamespace(sheets=())}, outlines=(plan,),
               outline_rows=(("a.dsf", (0,)),))
    dump = "OBJECT_DEF train.obj\nOBJECT_MSL 0 0 0 108 0\n"
    models = AG.Models(g, str(tmp_path), {"a.dsf": dump}, lambda x, y: (x, y))
    got, line = AG.stood_on(g, models, Survey(), [shapely.LineString(
        [(0, taxi + 30), (100, taxi + 30)])], Law.for_airport("TEST"))
    left = got.outlines[0]
    assert left.covers(shapely.box(61, -7.9, 89.9, -0.1)) and bool(line) == clear
    assert left.area == pytest.approx(30 * 8 if clear else 90 * 8, abs=9.0)


def test_pavement_furniture_is_no_standing_object(tmp_path):
    """A model that rises less than ``author_furniture_m`` over his ground in
    its outline (a kerb) holds none of it; a hut beside it does.  The height is
    over HIS ground under each face, not the model's own y: a kerb on a slope
    reads its kerb, a skirt below his ground no height."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    _box_obj(tmp_path / "kerb.obj", 10.0, 10.0, -3.0, 0.2)
    _box_obj(tmp_path / "hut.obj", 10.0, 10.0, 0.0, 4.0)
    dump = ("OBJECT_DEF kerb.obj\nOBJECT_DEF hut.obj\n"
            "OBJECT_MSL 0 0 0 100 0\nOBJECT_MSL 1 50 0 100 0\n")
    ground = Shape("pad", 0, 0, ((-20, -20), (80, -20), (80, 30), (-20, 30)), (100.0,) * 4)
    kerb, hut = shapely.box(0, 0, 10, 10), shapely.box(50, 0, 60, 10)
    g = Ground("", "", "", (ground,), {}, outlines=(kerb, hut),
               outline_rows=(("a.dsf", (0,)), ("a.dsf", (1,))))
    rises = AG.outline_rises(g, AG.Models(g, str(tmp_path), {"a.dsf": dump}, lambda x, y: (x, y)))
    assert rises == pytest.approx([0.2, 4.0])
    held, line = AG.standing(g, (), {0})
    assert held.outlines == (hut,) and held.outline_rows == (("a.dsf", (1,)),)
    assert "1 outline(s) of pavement furniture" in line
    assert AG.standing(g)[0].outlines == (kerb, hut)


def test_a_model_the_file_states_no_outline_for_holds_his_ground_by_its_own_plan(tmp_path):
    """KMRY's brick walls, 36.5869,-121.8506: 4 m of our hill lay over their
    feet.  A wall at a height of its own is a standing object: his low level
    stays on its low side, 5 m round it.  A model that has an outline, one on
    our ground and one off his ground get none, nor does any of a file that
    states no outlines."""
    from auto_patch_v2.geom.authored_ground import DsfRows, Ground, Shape
    _box_obj(tmp_path / "wall.obj", 6.4, 0.2, 0.0, 6.0)
    dump = "OBJECT_DEF wall.obj\n" + "".join(
        "%s 0 %d %d%s 0\n" % r for r in (
            ("OBJECT_MSL", 20, 29, " 100"), ("OBJECT_MSL", 20, 0, " 100"),
            ("OBJECT", 40, 10, ""), ("OBJECT_MSL", 200, 0, " 100")))
    low = Shape("pad", 0, 0, ((0, 0), (60, 0), (60, 30), (0, 30)), (100.0,) * 4, cls="level pad")
    has = shapely.box(20, 0, 26.4, 0.2)
    g = Ground("", "", "", (low,), {"a.dsf": DsfRows("", 4, 3, {})}, outlines=(has,),
               outline_rows=(("a.dsf", (1,)),))
    models = AG.Models(g, str(tmp_path), {"a.dsf": dump}, lambda x, y: (x, y))
    got = AG.outlined(g, models)
    assert got.outline_rows == (("a.dsf", (1,)), ("a.dsf", (0,)))
    assert got.outlines[1].buffer(0.1).covers(shapely.box(20, 29, 26.4, 29.2))
    assert got.outlines[1].area < 5.0                              # (its thickness, not its reach)
    rises = AG.outline_rises(got, models)
    assert rises == pytest.approx([6.0, 6.0])
    plain = dataclasses.replace(g, outlines=None, outline_rows=())
    assert AG.outlined(plain, models) is plain


@pytest.mark.parametrize("gap, up, joined", [(7.3, 0.0, True), (7.3, 1.5, False),
                                             (12.0, 0.0, False)])
def test_a_strip_he_left_open_between_two_halves_of_a_ramp_is_ramp(gap, up, joined):
    """KMRY's car park over the terminal's lower level, 36.58695,-121.8496: two
    ramps side by side, 7.3 m apart, at one height along their edges.  Not where
    the edges are two levels, nor wider than the object pads of both."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law

    def half(n, y0, y1, z):
        return Shape("floor", 0, n, ((0, y0), (80, y0), (80, y1), (0, y1)),
                     (z, z + 4.0, z + 4.0, z), tool="ribbon", author_shape=n, cls="ramp")
    g = Ground("", "", "", (half(0, 0, 15, 54.0), half(1, 15 + gap, 40, 54.0 + up)), {},
               outlines=())
    got = AG._across(g, Law.for_airport(ICAO))
    assert len(got.shapes) == 2 + joined
    if joined:
        new = got.shapes[2]
        assert new.cls == "ramp" and new.author_shape == 0
        assert new.polygon.symmetric_difference(shapely.box(0, 15, 80, 15 + gap)).area < 1.0
        assert new.at([(20.0, 18.0), (60.0, 18.0)]) == pytest.approx([55.0, 57.0], abs=0.05)


def test_the_taxiway_meets_the_ends_of_a_bridge_he_drew_as_a_model(tmp_path):
    """KPHX's taxiway bridges, 33.4346,-112.0049: models with no deck nor
    contact in the file, the pavement 0.6 to 5.4 m off them at their ends.  The
    pavement meets the whole of each end at the deck's height, also where it is
    drawn on under it; a deck no taxi route crosses has no end."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground, Placed, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.structures import is_carved
    from auto_patch_v2.planar.author_pads import at_objects
    from auto_patch_v2.planar.deck_generated import author_decks
    law = Law.for_airport(ICAO)
    _box_obj(tmp_path / "deck.obj", 40.0, 60.0, 4.0, 6.0)
    text = (tmp_path / "deck.obj").read_text(encoding="utf-8")
    (tmp_path / "deck.obj").write_text(text.replace("TRIS", "ATTR_hard concrete\nTRIS"),
                                       encoding="utf-8", newline="\n")
    dump = "OBJECT_DEF deck.obj\nOBJECT 0 0 0 0\n"
    under = Shape("pad", 3, 0, ((-5, 1), (45, 1), (45, 59), (-5, 59)), (100.0,) * 4)
    g = Ground("", "", "", (under,), {}, outlines=(), added=frozenset({0}), placed=(Placed(
        "a.dsf", (0,), "deck.obj", 0.0, 0.0, (0.0, 0.0), 100.0, 4.0, 72.0, (0.0, 0.0), 0.0,
        False, 0.0, "his level", 3),))
    models = AG.Models(g, str(tmp_path), {"a.dsf": dump}, lambda x, y: (x, y))
    way = [shapely.LineString([(20, -80), (20, 140)])]
    got = AG.bridged(g, models, AG.deck_ends(models, way, law), law)
    assert sorted((round(min(y for _x, y in e.pts), 6), e.structure, min(e.z), max(e.z),
                   round(e.line.length)) for e in got.bridge_ends) == [
        (0.0, 3, 106.0, 106.0, 40), (60.0, 3, 106.0, 106.0, 40)]
    # ... and the deck between them, with the lowest solid under it
    (deck,), top = got.decks, 106.0
    assert set(deck.ends) == {e.n for e in got.bridge_ends}
    assert round(shapely.Polygon(deck.ring).area) == 40 * 60
    assert top - deck.feet[:, 2].min() == 2.0
    # (one that falls off sideways is the same deck, whole: CYYZ 43.666851,-79.624777)
    rows = [s.split() for s in text.replace("TRIS", "ATTR_hard concrete\nTRIS").splitlines()]
    (tmp_path / "leans.obj").write_text("\n".join(" ".join(
        [*q[:2], str(float(q[2]) + 0.03 * float(q[1])), *q[3:]] if q[:1] == ["VT"] else q)
        for q in rows) + "\n", encoding="utf-8", newline="\n")
    leans = AG.Models(g, str(tmp_path), {"a.dsf": dump.replace("deck", "leans")},
                      lambda x, y: (x, y))
    ends = AG.deck_ends(leans, way, law)("a.dsf", (0,), (0.0, 0.0), 72.0)
    assert [(round(shapely.Polygon(e[3]).area), round(float(np.ptp(e[2])), 1)) for e in ends] == [
        (40 * 60, 1.2)] * 2
    beside = [shapely.LineString([(60, -80), (60, 140)])]
    assert AG.bridged(g, models, AG.deck_ends(models, beside, law), law).bridge_ends == ()
    # (a deck alone has its own two ends where a mapped bridge lies on it or a road runs
    # below it from side to side; nothing else makes a hard surface a bridge)
    over, on, below = (N(id=k, tags=tags, points=pts) for k, tags, pts in (
        (1, {"highway": "service", "bridge": "yes"}, ((20, 10), (20, 50))),
        (2, {"highway": "service"}, ((20, 50), (20, 140))),
        (3, {"highway": "service"}, ((-80, 30), (140, 30)))))
    was = (over, on, below)
    for ways, ends in ((was, 2), ((on, below), 2), ((on,), 0)):
        assert len(AG.road_ends(models, ways, law)("a.dsf", (0,), (0.0, 0.0), 72.0)) == ends
    # (nothing of it hard: a deck where the surface ends where the mapped bridge does, once
    # though the map holds the way twice; KPHX 33.434638,-112.006162)
    (tmp_path / "soft.obj").write_text(text, encoding="utf-8", newline="\n")
    soft = AG.Models(g, str(tmp_path), {"a.dsf": dump.replace("deck", "soft")},
                     lambda x, y: (x, y))
    for ys, ends in (((1, 59.5), 2), ((10, 50), 0), ((-30, 90), 0)):
        ways = [N(id=k, tags=over.tags, points=tuple((20, y) for y in ys)) for k in (1, 2)]
        got_ = AG.road_ends(soft, ways, law)("a.dsf", (0,), (0.0, 0.0), 72.0)
        assert (len(got_), {float(z.max()) for _l, _xy, z, _r in got_}) == (
            ends, {6.0} if ends else set())
    # (a bridge that comes back to where it began has no ends: KSEA was lost on it)
    ring = [N(id=1, tags=over.tags, points=((20, 10), (30, 50), (10, 50), (20, 10)))]
    assert AG.road_ends(soft, ring, law)("a.dsf", (0,), (0.0, 0.0), 72.0) == []
    # (mapped on to the middle of the road it ends on, and into the building behind: an end
    # there alone; never where another bridge goes on; KPHX 33.436079,-112.008003)
    on_ = N(id=3, tags={"highway": "service"}, points=((-90, 67), (20, 67), (90, 67)))
    for tags, ends in ((on_.tags, [60.0]), (over.tags, [])):
        ways = [N(id=1, tags=over.tags, points=((20, 8), (20, 67))),
                N(id=3, tags=tags, points=on_.points)]
        assert [float(xy[:, 1].mean()) for _l, xy, _z, _r in AG.road_ends(soft, ways, law)(
            "a.dsf", (0,), (0.0, 0.0), 72.0)] == ends
    # (a kerb at its corner is no part of the way over it)
    z = AG._driven_on(np.array([(0, 0), (2, 0), (4, 0), (6, 0)]), np.array(
        [6.4, 6.0, 6.02, 6.5]), np.array([(3.0, 0.0)]))
    assert z.tolist() == [6.0, 6.0, 6.02, 6.02]
    # (a deck little over his ground was taken for a kerb: it never follows it)

    def cell(k, y0, y1):
        ring = ((-10, y0), (50, y0), (50, y1), (-10, y1))
        return N(id=k, role="junction", ref=f"t{k}", ring=ring, holes=())
    field = N(authored_ground=got, pavements=(), osm_ways=(), taxi_nodes={}, taxi_edges=(),
              runways=(), dem=Dem(), startups=(N(xy=(0.0, -50.0)), N(xy=(0.0, 100.0))))
    at = at_objects(field, [cell(0, -80, 0.4), cell(1, 50, 140)], law, [])
    met = [s for s in at.of("contact") if s.meets == "airside"]
    for y in (0.0, 60.0):
        line = shapely.LineString([(0.5, y), (39.5, y)])
        on = [s for s in met if s.line.buffer(0.6).intersection(line).length > 1.0]
        assert shapely.union_all([s.line.buffer(0.6) for s in on]).covers(line)
        assert max(abs(z - 106.0) for s in on for (x, _y), z in zip(s.pts, s.z, strict=True)
                   if 0.5 < x < 39.5 and abs(_y - y) < 0.6) <= 0.05

    # the one carve takes it (owner 2026-12-23T13:54Z): nothing but a deck, its
    # floor is a road's clearance under it; on supports, their foot; and his
    # ground under it yields, with the overhang of a pad it stands in
    field.openings, field.aeroways = (), ()
    (only,), _notes = author_decks(field, law)
    assert is_carved(only) and not only.stated and only.floor_min_m == only.depth_m > 5.0
    assert sum(round(shapely.Polygon(q).area) for q in only.approach) == 5 * 58 * 2
    # (a lower level of ours that runs on 30 m past the deck keeps its ground there:
    # KPHX 33.43472,-112.00595)
    field.authored_ground = dataclasses.replace(got, shapes=tuple(
        dataclasses.replace(s, pts=((-30, 1), (45, 1), (45, 59), (-30, 59)))
        if s.n == 0 else s for s in got.shapes))
    (only,), _notes = author_decks(field, law)
    assert [round(shapely.Polygon(q).area) for q in only.approach] == [5 * 58]
    feet = np.array([(20.0, 30.0, 98.5), (1.0, 0.5, 99.0), (39.0, 30.0, 105.0)])
    field.authored_ground = dataclasses.replace(
        got, decks=(deck._replace(feet=feet),))
    (stands,), _notes = author_decks(field, law)
    assert stands.stated and stands.depth_m == 106.0 - 98.5
    assert set(stands.feet) == {(20.0, 30.0), (1.0, 0.5)}


def _box(x0, y0, x1, y1):
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def test_an_end_its_model_cannot_bring_to_the_ground_holds_no_taxiway(tmp_path):
    """KRDU 35.867962,-78.795524: one model of bridges 700 m apart, the ground 9 m higher
    at the last.  Its one height meets the others; held by the last one's ends, the
    taxiway there went 8.5 m down, and its ground was cut.  The deck there has no ends, no
    contact holds the pavement, nothing is cut; the others keep theirs, and where the
    ground is level all do."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground, Placed
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.author_pads import at_objects
    from auto_patch_v2.planar.deck_generated import author_decks
    law, at = Law.for_airport(ICAO), (0.0, 350.0, 700.0)
    v = [(x, h, -y - d) for y in at for h in (4.0, 6.0)
         for x, d in ((0, 0), (40, 0), (40, 60), (0, 60))]
    box_ = (0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6, 0, 4, 5, 0, 5, 1)
    _write_obj(tmp_path / "decks.obj", v, [8 * k + i for k in range(len(at)) for i in box_])
    text = (tmp_path / "decks.obj").read_text(encoding="utf-8")
    (tmp_path / "decks.obj").write_text(text.replace("TRIS", "ATTR_hard concrete\nTRIS"),
                                        encoding="utf-8", newline="\n")
    g = Ground("", "", "", (), {}, outlines=(), stated=False, placed=(Placed(
        "a.dsf", (0,), "decks.obj", 0.0, 0.0, (0.0, 0.0), 100.0, 4.0, 800.0, (0.0, 0.0), 0.0,
        False, 0.0, "our ground", 3),))
    models = AG.Models(g, str(tmp_path), {"a.dsf": "OBJECT_DEF decks.obj\nOBJECT 0 0 0 0\n"},
                       lambda x, y: (x, y))
    way = [shapely.LineString([(20, -80), (20, 900)])]
    drawn = AG.bridged(g, models, AG.deck_ends(models, way, law), law)
    assert (len(drawn.decks), len(drawn.bridge_ends)) == (3, 6)
    for higher, held in ((0.0, 3), (9.0, 2)):
        def z(x, y, h=higher):
            return 106.0 + h * (np.asarray(y) > 600.0)
        dem = N(z=z, z_many=z)
        got, said = AG.grounded(drawn, dem, law)
        assert (len(got.bridge_ends), len(got.aloft), bool(said)) == (
            2 * held, 6 - 2 * held, held < 3)
        cells = [N(id=k, role="junction", ref=f"t{k}", holes=(), ring=_box(-10, y0, 50, y1))
                 for k, (y0, y1) in enumerate(((-80, 0.4), (59.6, 350.4), (409.6, 700.4),
                                               (759.6, 900)))]
        field = N(authored_ground=got, pavements=(), osm_ways=(), taxi_nodes={}, taxi_edges=(),
                  runways=(), dem=dem, openings=(), aeroways=(), startups=tuple(
                      N(xy=(0.0, y)) for y in (-50.0, 200.0, 550.0, 800.0)))
        met = [s for s in at_objects(field, cells, law, []).of("contact")
               if s.meets == "airside"]
        ends = [(y, y + 60.0) for y in at]
        assert [any(min(abs(s.line.centroid.y - y) for y in e) < 1.0 for s in met)
                for e in ends] == [True, True, held == 3]
        assert len(author_decks(field, law)[0]) == held


def _under_a_bridge(world, *shapes, ours=()):
    """``world``'s airport with ``shapes`` for its ground, 50 m in level ground, and a
    taxiway's bridge its author drew over it, 40 m by 60 m, its deck at 56."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Deck, Ground, Shape
    from auto_patch_v2.model.airport import Startup
    ends = tuple(Shape("bridge end", 7, n, ((0.0, y), (40.0, y)), (56.0, 56.0), low=low)
                 for n, y, low in ((90, 0.0, "left"), (91, 60.0, "right")))
    return dataclasses.replace(
        world.airport, osm_ways=(), runways=(), taxi_nodes={}, taxi_edges=(), pavements=(),
        startups=tuple(Startup(f"s{y:.0f}", (20.0, y), 0.0, "tie_down") for y in (-30.0, 90.0)),
        buildings=(), dem=N(z=lambda x, y: 50.0, z_many=lambda x, y: np.full(np.shape(x), 50.0),
                            bounds=lambda: (-5e3, -5e3, 5e3, 5e3), provenance={}),
        authored_ground=Ground(
            "", "g", "", shapes, {}, outlines=(shapely.box(0, 0, 40, 60),),
            outline_rows=(("a.dsf", (0,)),), bridge_ends=ends,
            decks=(Deck((90, 91), _box(0, 0, 40, 60), np.zeros((0, 3))),),
            added=frozenset(ours)))


def test_no_ground_of_his_holds_a_bridges_stand_in_pavement(world):
    """The first solve has no bridge: pavement stands in for it.  The ground he drew
    under it goes past its sides (MEASURED KPHX: 12 points of the pavement held 5.9 m
    down), and no height of it is stated there; the two ends are."""
    from auto_patch_v2.classify import Classification
    from auto_patch_v2.classify.roles import Cell
    from auto_patch_v2.constraints import generate
    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.stage_one import from_full, stage_one
    from auto_patch_v2.planar.build import build as planar_build
    from auto_patch_v2.solve.design_roles import airside_stage_vertices
    from auto_patch_v2.solve.design_stage import FILL_MARK, stage_one_entry
    law = Law.for_airport(ICAO)
    ap = _under_a_bridge(world, Shape("pad", 7, 0, _box(-4, 5, 44, 15), (50.0,) * 4,
                                      cls="level pad"))
    cl = Classification((
        Cell(0, "primary_parallel", "A", _box(0, -60, 40, 120), (), 3, "D", "airside",
             "taxiway", {}),
        Cell(1, "groundside_pavement", "lot", _box(-60, -60, 0, 120), (), None, None,
             "groundside", "pavement", {}),
        Cell(2, "groundside_pavement", "lot2", _box(40, -60, 100, 120), (), None, None,
             "groundside", "pavement", {})), (), {}, ())
    full, _stats = planar_build(ap, cl, law)
    with from_full(full), stage_one():
        pm, _stats = planar_build(ap, cl, law)
        cs, _counts, _walls = generate(pm, law, ap)
    air = airside_stage_vertices(pm, law)
    assert any(FILL_MARK in f.ref and set(pm.ring_vertices(f.ring)) <= air
               for f in pm.faces.values())
    assert stage_one_entry(pm, cs, law, air) == (cs, [])


def test_the_pavement_beside_a_bridge_he_drew_leaves_with_it(world):
    """LGAV 37.931111,23.939154 (2026-12-31): the taxiway is painted 14 m wider than his
    deck, and the strips beside it stood across the road and the railway under the bridge
    (owner RULINGS 2026-11-19s (4) (c))."""
    from auto_patch_v2.classify import Classification
    from auto_patch_v2.classify.roles import Cell
    from auto_patch_v2.law import Law
    from auto_patch_v2.law.tables import airside_stage_roles
    from auto_patch_v2.model.airport import OsmWay, TaxiEdge, TaxiNode
    from auto_patch_v2.model.stage_one import from_full, stage_one
    from auto_patch_v2.model.structures import GENERATED_WITNESS
    from auto_patch_v2.planar.build import build as planar_build
    from auto_patch_v2.planar.deck_carve import beside_decks
    from auto_patch_v2.planar.deck_generated import author_decks
    law = Law.for_airport(ICAO)
    # (in a mapped tunnel, as LGAV's are)
    road = OsmWay(1, "roads", ((-300.0, 40.0), (340.0, 40.0)), False,
                  {"highway": "tertiary", "tunnel": "yes"})
    ap = dataclasses.replace(_under_a_bridge(world), osm_ways=(road,))

    def paved(*plans):
        return Classification((*(
            Cell(k, "primary_parallel", f"A{k}", q, (), 3, "D", "airside", "taxiway", {})
            for k, q in enumerate(plans)), Cell(
                9, "groundside_pavement", "lot", _box(-200, -60, -7, 120), (), None, None,
                "groundside", "pavement", {})), (), {}, ())

    def beside(ap, cl):
        (was,), _notes = author_decks(ap, law)
        (d,), notes = beside_decks(cl, (was,), ap, law)
        return [shapely.Polygon(q) for q in d.approach[len(was.approach):]], notes, was
    wide = paved(_box(-7, -60, 47, 120))
    left, notes, was = beside(ap, wide)
    assert [round(q.bounds[2] - q.bounds[0]) for q in left] == [7, 7]
    assert all(q.intersects(shapely.LineString(road.points)) for q in left)
    assert len(notes) == 1 and "2 part(s)" in notes[0] and notes[0].endswith("under it 1")
    # a fillet with no road under it stays, and so does the strip a taxi route runs on
    fillet = paved(_box(-7, -60, 40, 120), _box(40, 0, 47, 30))
    assert [q.bounds[0] < 0 for q in beside(ap, fillet)[0]] == [True]
    route = dataclasses.replace(ap, taxi_edges=(TaxiEdge(1, 2, "A", False, False, "D"),),
                                taxi_nodes={k: TaxiNode(k, (43.0, y), "both")
                                            for k, y in ((1, -50.0), (2, 110.0))})
    got, notes, _was = beside(route, wide)
    assert [q.bounds[0] < 0 for q in got] == [True]
    assert sum("WARNING" in n for n in notes) == 1
    # one of ours has them from where it is made (``deck_generated``)
    ours = (dataclasses.replace(was, witness=GENERATED_WITNESS),)
    assert beside_decks(wide, ours, ap, law) == (ours, [])
    # no pavement is left across the road on the full map; the first solve has all of it
    full, _stats = planar_build(ap, wide, law)
    with from_full(full), stage_one():
        first, _stats = planar_build(ap, wide, law)
    air, strips = airside_stage_roles(law), shapely.union_all(left)

    def across(pm, of):
        return sum(shapely.Polygon([pm.vertices[v].xy for v in pm.ring_vertices(f.ring)])
                   .intersection(strips).area for f in pm.faces.values() if of(f)) / strips.area
    assert across(full, lambda f: f.role in air) < 0.01
    # (the cut's floor, the ground under the ring and the road's own corridor)
    assert across(full, lambda f: f.ref.startswith((
        "deck_carve:author7.0.0:floor", "deck_ground:author7.0.0", "tunnel_"))) > 0.99
    assert across(first, lambda f: f.role in air) > 0.99


def test_the_cut_under_a_bridge_he_drew_follows_the_tunnel_mapped_there(world):
    """LFPG 49.005191,2.595768 (2026-12-31): every road under his bridges is mapped as a
    tunnel, the cut followed none, and three service roads ended in its bank.  A tunnel
    mapped under the deck alone (KPHX 33.43536,-112.0047) gives it no way to follow, and
    a road mapped in the open is asked first."""
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.airport import OsmWay
    from auto_patch_v2.planar.deck_carve import _deck_paths
    from auto_patch_v2.planar.deck_generated import author_decks
    law, bare = Law.for_airport(ICAO), _under_a_bridge(world)

    def road(n, pts, **tags):
        return OsmWay(n, "roads", pts, False, {"highway": "service", **tags})
    bore = road(1, ((-10.0, 50.0), (50.0, 50.0)), tunnel="yes")
    west, east = road(2, ((-300.0, 20.0), (-10.0, 50.0))), road(3, ((50.0, 50.0), (340.0, 80.0)))

    def cut(*ways):
        ap = dataclasses.replace(bare, osm_ways=ways)
        (deck,), _notes = author_decks(ap, law)
        path, = _deck_paths(deck, (deck,), ap, law).paths
        on = shapely.LineString(path.coords).buffer(path.half_m)
        return {w for w, _tags, _line in deck.covered}, path.way, [
            round(on.intersection(shapely.LineString(w.points)).length) for w in (west, east)]
    assert cut(bore, west, east)[:2] == ({"1"}, "1")
    assert min(cut(bore, west, east)[2]) > 50
    alone = cut()
    assert alone[:2] == (set(), "")
    assert cut(bore) == cut(bore, west) == alone
    assert cut(bore, west, east, road(4, ((-300.0, 10.0), (340.0, 10.0))))[0] == {"4"}


def test_a_runway_over_a_bridge_he_drew_is_one_runway(world):
    """LFPG 09R/27L at 49.021585,2.534274 (2026-12-31): the piece of it past the bridge was
    a runway of its own with no profile (its edges 0.37 m off), the ridge ran on down into
    the cut, and the app refused the airport."""
    from auto_patch_v2.classify import Classification
    from auto_patch_v2.classify.roles import Cell
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.airport import Runway, RunwayEnd
    from auto_patch_v2.planar.build import build as planar_build
    law = Law.for_airport(ICAO)
    ends = tuple(RunwayEnd(n, (20.0, y), (0.0, 0.0), 0.0, 0.0, 50.0, "") for n, y in (
        ("18", -400.0), ("36", 500.0)))
    ap = dataclasses.replace(_under_a_bridge(world), runways=(
        Runway("18/36", 30.0, 1, ends, 3, "D"),))
    strip = Cell(0, "runway", "18/36", _box(5, -400, 35, 500), (), 3, "D", "airside", "runway", {})
    pm, _stats = planar_build(ap, Classification((strip,), (), {}, ()), law)
    runway = [f for f in pm.faces.values() if f.role == "runway"]
    assert {f.ref for f in runway} == {"18/36"}
    at = [[pm.vertices[v].xy[1] for v in pm.ring_vertices(f.ring)] for f in runway]
    assert min(map(min, at)) < -390 and max(map(max, at)) > 490
    assert not any(min(ys) < 30 < max(ys) for ys in at)
    chains = [[pm.vertices[v].xy[1] for e in b.edges for v in (pm.edges[e].a, pm.edges[e].b)]
              for b in pm.breaklines.values() if b.kind == "runway_profile"]
    assert {0.0, 60.0} <= {y for ys in chains for y in (min(ys), max(ys))}
    assert not any(1 < y < 59 for ys in chains for y in ys)


def _cut_under_a_bridge(world, *shapes, bridges=None, ours=()):
    """His cells and floors on the full map of :func:`_under_a_bridge` in one lot:
    ``(the bridges, [(ref, role, plan)], {ref: his floor})``."""
    from auto_patch_v2.classify import Classification
    from auto_patch_v2.classify.roles import Cell
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.deck_generated import author_decks
    from auto_patch_v2.planar.object_floor_cells import authored_ground_cells
    law, ap = Law.for_airport(ICAO), _under_a_bridge(world, *shapes, ours=ours)
    bridges = author_decks(ap, law)[0] if bridges is None else bridges
    lot = Cell(0, "groundside_pavement", "lot", _box(-60, -60, 100, 120), (), None, None,
               "groundside", "pavement", {})
    got, floors, _walls = authored_ground_cells(ap, Classification((lot,), (), {}, ()), law, [],
                                                bridges)
    return bridges, [(c.ref, c.role, shapely.Polygon(c.ring, c.holes)) for c in got.cells], {
        f.id: f for f in floors}


def test_under_a_bridge_he_drew_his_floor_is_the_ground(world):
    """Owner RULINGS 2026-12-25a: "following the authors ground everywhere they shaped
    it".  His floor runs on under his deck at his height, off the walls at its two ends;
    a slab of his in the deck does not (KDFW 32.89389,-97.01576: his pad 4.9 m over the
    road), and stays past its end."""
    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.planar.deck_carve import ABUTMENT_M
    floor = Shape("pad", 7, 0, _box(-30, -5, 70, 20), (50.0,) * 4, cls="level pad")
    slab = Shape("pad", 7, 1, _box(10, 50, 30, 80), (55.8,) * 4, cls="level pad")
    (deck,), cells, floors = _cut_under_a_bridge(world, floor, slab)
    ring = shapely.Polygon(deck.ring)

    def under(n):
        return [(r, p) for r, _role, p in cells if r.startswith(f"object_floor:ag7.{n}")
                and p.representative_point().within(ring)]
    assert sum(p.area for _r, p in under(0)) == pytest.approx(40 * (20 - ABUTMENT_M), abs=1.0)
    for r, p in under(0):
        assert set(np.asarray(floors[r].faces)[..., 2].ravel()) == {50.0}
        for end in (deck.seats_a, deck.seats_b):
            assert p.distance(shapely.LineString(end)) >= ABUTMENT_M - 1e-6
    assert not under(1)
    out = [p for r, _role, p in cells if r.startswith("object_floor:ag7.1")]
    assert sum(p.area for p in out) == pytest.approx(18 * 18, abs=2.0)    # (less the walls)


def test_under_a_bridge_he_drew_no_pad_of_ours_stands(world):
    """LFPG 49.005191,2.595768: a pad 1 km long at the level of a barrier of the terminal,
    another structure, which reads a storey under his deck and stood 4.2 m over the road."""
    from auto_patch_v2.geom.authored_ground import Shape
    pad = Shape("pad", 8, 0, _box(-30, 20, 70, 40), (50.0,) * 4, cls="level pad")
    (deck,), cells, _floors = _cut_under_a_bridge(world, pad, ours=(0,))
    ring, mine = shapely.Polygon(deck.ring), [p for r, _role, p in cells if r.startswith(
        "object_floor:ag8.0")]
    assert sum(p.intersection(ring).area for p in mine) == pytest.approx(0.0, abs=1e-6)
    assert sum(p.area for p in mine) == pytest.approx(60 * 20, abs=1.0)      # and beside it all


def test_two_floors_of_his_that_meet_in_a_line_and_an_area(world):
    """MEASURED KDFW: under a deck the strip along an edge met the higher of the two in
    an area and a line, which the next overlay refused."""
    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.law import Law
    band = 0.5 * Law.for_airport(ICAO).tables.structures.tunnel.object.wall_face_max_thickness_m
    high = Shape("pad", 7, 0, ((15, 10), (30, 10), (30, 30), (20, 30), (20, 15), (20 - band, 15),
                               (20 - band, 30), (15, 30)), (52.0,) * 8, cls="level pad")
    low = Shape("pad", 7, 1, _box(20 - 0.4 * band, 17, 20, 28), (50.0,) * 4, cls="level pad")
    _decks, cells, _floors = _cut_under_a_bridge(world, high, low)
    assert any(r.startswith("object_floor:ag7.0") for r, _role, _p in cells)


def test_a_bridge_elsewhere_changes_nothing_of_his_ground(world):
    from auto_patch_v2.geom.authored_ground import Shape
    floor = Shape("pad", 7, 0, _box(45, -5, 70, 20), (50.0,) * 4, cls="level pad")
    _d, with_it, _f = _cut_under_a_bridge(world, floor)
    _d, without, _f = _cut_under_a_bridge(world, floor, bridges=())
    his = [[(r, role, p.wkt) for r, role, p in q if r.startswith("object_floor")]
           for q in (with_it, without)]
    assert his[0] == his[1] != []


def test_a_pad_that_only_touches_the_pavement_at_a_bridge_end_takes_none_of_it():
    """KDFW: a hair of a gap at the end and an edge our pad shares with the
    pavement are an area and a line, which the next overlay refused."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.author_pads import _abutments
    pad = Shape("pad", 0, 0, ((20, -10), (30, -10), (30, -7), (20, -7)), (0.0,) * 4)
    end = Shape("bridge end", 0, 9, ((0.0, 0.0), (40.0, 0.0)), (6.0, 6.0), low="left")
    g = Ground("", "", "", (pad,), {}, outlines=(), added=frozenset({0}), bridge_ends=(end,))
    paving = shapely.box(-10, -80, 50, -0.15).difference(pad.polygon)
    got = _abutments(g, NO_WAYS, paving, shapely.Polygon(), Law.for_airport(ICAO), [])
    assert [round(s.polygon.area) for s in got.shapes] == [80, 30]
    # (... and at a road bridge's end nothing of the road, which runs on under the deck)
    road = dataclasses.replace(g, bridge_ends=(dataclasses.replace(end, meets="road"),))
    got = _abutments(road, NO_WAYS, shapely.box(-10, -80, 50, 20), shapely.box(10, -80, 20, 20),
                     Law.for_airport(ICAO), [])
    assert [round(s.polygon.area) for s in got.shapes] == [80, 30]
    assert got.at_ends == []


def test_no_pad_stands_in_the_openings_of_a_bridge_drawn_askew():
    """CYYZ 43.669867,-79.626012: the taxiway is drawn wider than its bridge, and what of it
    stood behind an end's line, past the deck's side, was a pad across the road there."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Deck, Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.author_pads import _abutments
    ends = tuple(Shape("bridge end", 7, n, ((x, y), (x + 40.0, y)), (56.0, 56.0), low=low)
                 for n, x, y, low in ((90, 0.0, 0.0, "left"), (91, 10.0, 30.0, "right")))
    ring = ((0.0, 0.0), (40.0, 0.0), (50.0, 30.0), (10.0, 30.0))
    got = _abutments(
        Ground("", "g", "", (), {}, outlines=(), bridge_ends=ends,
               decks=(Deck((90, 91), ring, np.zeros((0, 3))),)),
        N(osm_ways=(), dem=None), shapely.box(-20, -60, 70, 90), None, Law.for_airport(ICAO), [])
    pads = shapely.union_all([s.polygon for s in got.ground()])
    openings = shapely.box(-20, 2, 70, 28).difference(shapely.Polygon(ring))
    assert pads.intersection(shapely.Polygon(ring)).area > 1000.0
    assert pads.intersection(openings).area < 0.1


@pytest.mark.parametrize("wide, open_", [(4.0, False), (10.0, True)])
def test_the_ground_at_the_ends_of_a_small_bridge_takes_its_deck(wide, open_):
    """KPHX 33.434638,-112.006162: at one end of a road's deck a scrap that touches the
    apron at a corner, at the other a forecourt that opens on it ``wide``.  Where no
    aircraft gets through, the deck has its landing there and, once the heights are set,
    the ground at the end is no apron; the height of the complex does not read it."""
    from types import SimpleNamespace as N

    from auto_patch_v2.constraints.authored_ground import with_shift
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.planar import Edge, EdgeKind, Face, PlanarMap, Vertex
    from auto_patch_v2.planar.author_pads import at_objects
    law, x = Law.for_airport(ICAO), 60.0 - wide / 2.0
    plans = {"main": shapely.box(0, 0, 200, 60), "gate": shapely.box(x, 60, x + wide, 64),
             "scrap": shapely.box(20, 111, 90, 125).union(shapely.box(88, 60.2, 90, 111)),
             "forecourt": shapely.box(30, 64, 80, 100)}
    cells = [N(role="apron", ref=k, ring=tuple(q.exterior.coords)[:-1], holes=(),
               evidence={}) for k, q in plans.items()]
    pad = Shape("pad", 2, 0, _box(30, 66, 45, 80), (0.0,) * 4, cls="level pad")
    ours = Shape("pad", 2, 1, _box(52, 86, 58, 92), (0.0,) * 4)
    ends = tuple(Shape("bridge end", 2, 8 + k, ((50.0, y), (60.0, y)), (3.0, 3.0),
                       meets="road", low=low) for k, (y, low) in enumerate(
                           ((100.0, "left"), (111.0, "right"))))

    def laid(bridge):
        return at_objects(N(
            authored_ground=Ground("", "", "", (pad, ours), {}, outlines=(pad.polygon,),
                                   added=frozenset({1}), bridge_ends=bridge),
            taxi_nodes={1: N(xy=(5.0, 30.0)), 2: N(xy=(195.0, 30.0))},
            taxi_edges=(N(a=1, b=2),), startups=(), osm_ways=(), pavements=(),
            dem=N(z_many=lambda q, _y: np.full(np.shape(q), 1.0), z=lambda *_q: 1.0),
            frame=N(transformers=lambda: (lambda *q: q, lambda *q: q))), cells, law, [])
    g = laid(ends)
    lands = [s for s in g.shapes if s.n in g.landings]
    # (5 m of it, so that who stands at the deck's end stands level with it)
    assert sorted(s.polygon.bounds[1::2] for s in lands) == [
        (95.0, 100.0), (111.0, 116.0)][open_:]
    assert {z for s in lands for z in s.z} == {3.0} and g.bridge_ends == ends
    assert all(g.own(s).equals(s.polygon) for s in lands)
    # (what the height of the complex is read off is what it was without such an end)
    assert [c.pts for c in g.of("contact")] == [
        c.pts for c in laid(ends[:1] if open_ else ()).of("contact")] != []
    verts, edges, faces = {}, {}, {}
    for f, q in enumerate(plans.values()):
        ring = [len(verts) + k for k in range(len(q.exterior.coords) - 1)]
        verts |= {i: Vertex(i, xy, xy, 1.0, (f,)) for i, xy in zip(
            ring, q.exterior.coords[:-1], strict=True)}
        edges |= {i: Edge(i, i, j, f, None, EdgeKind.BOUNDARY) for i, j in zip(
            ring, ring[1:] + ring[:1], strict=True)}
        faces[f] = Face(f, "apron", str(f), tuple(ring), (), code_letter="C")
    pm = with_shift(PlanarMap("T", verts, edges, faces, {}, authored_ground=g), {2: 1.0})
    way = "apron" if open_ else "groundside_pavement"
    assert [f.role for f in pm.faces.values()] == ["apron", way, "groundside_pavement", way]


@pytest.mark.parametrize("z, left", [(0.0, 690), (5.8, 1200)])
def test_the_foot_of_a_bridge_is_no_pad_at_its_end(z, left):
    """KPHX's road bridge, 33.436260,-111.991679: the pad under its foot stood 6 m
    down beside the road at its end.  Under the deck the pad stays; so does one at
    the deck's level, and one of another structure."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.planar.author_pads import _pads_ended

    def pad(n, k):
        return Shape("pad", k, n, ((0, -20), (30, -20), (30, 20), (0, 20)), (z,) * 4)
    end = Shape("bridge end", 1, 9, ((-5.0, 0.0), (35.0, 0.0)), (6.0, 6.0), low="left")
    got = _pads_ended(Ground("", "", "", (pad(0, 1), pad(1, 2)), {}, outlines=(),
                             added=frozenset({0, 1}), bridge_ends=(end,)), [], 0.5, 2.0)
    area = {}
    for s in got.ground():
        area.setdefault(s.structure, []).append(round(s.polygon.area))
    assert area[2] == [1200]
    assert sum(area[1]) == left


def test_the_ends_of_a_road_bridge_are_those_on_the_ground():
    """KDFW's elevated terminal roads end 5 to 8 m up at the next deck: no ground
    comes up to them.  One end on his ground, the other where the survey runs on
    alike (KPHX 33.434640,-111.991586): both hold it."""
    from auto_patch_v2.geom.authored_ground import Ground
    from auto_patch_v2.law import Law
    law, z = Law.for_airport(ICAO), np.full(2, 7.0)
    ring = ((0.0, 0.0), (60.0, 0.0), (60.0, 5.0), (0.0, 5.0))
    got = [(low, np.array([(x, 0.0), (x, 5.0)]), z, ring)
           for low, x in (("right", 0.0), ("left", 60.0))]

    class Drawn(Ground):
        def height(self, xy):
            return np.where(np.asarray(xy)[:, 0] < 30.0, self.his, np.nan)

    def on(his, far, got=got):
        g = Drawn("", "", "", (), {})
        object.__setattr__(g, "his", his)
        dem = type("D", (), {"z_many": lambda _s, x, _y: np.where(
            np.asarray(x) < 30.0, 9.0, far)})()
        return len(AG._landed(got, 100.0, g, dem, law))
    assert (on(107.1, 9.2), on(107.1, 3.0), on(101.0, 9.2)) == (2, 0, 0)
    # (none of his ground at either: both alike and less than a storey over the survey)
    nan, high = float("nan"), [(e[0], e[1], e[2] - 98.0, ring) for e in got]
    assert (on(nan, 9.2), on(nan, 9.2, high), on(nan, 5.0, high)) == (0, 2, 0)
    # (its road goes on to his ground: that end holds, whatever the other does)
    g, dem = Ground("", "", "", (), {}), type("D", (), {
        "z_many": lambda _s, x, _y: np.full(len(x), 101.0)})()
    assert len(AG._landed(got, 100.0, g, dem, law, lambda _low, xy, z: float(z[0]) == 107.0
                          and xy[0, 0] == 60.0)) == 1
    # (what lies a storey under the deck there is what it passes over, no ground it is off)
    assert (on(5.0, 9.2, high), on(8.0, 9.2, high)) == (2, 0)
    got[1] = ("left", np.array([(2.0, 0.0), (2.0, 5.0)]), z, ring)
    assert on(107.1, 9.2) == 0      # (one end drawn as two lines: KDFW's Bridge_50)



@pytest.mark.parametrize("why, his, far, survey, want", [
    ("his road at the deck's height", 6.1, 30.0, 2.0, True),
    ("his road is under the deck", 4.0, 30.0, 2.0, False),
    ("room to come down and up again", 6.1, 200.0, 2.0, False),
    ("the survey is at the deck", 6.1, 30.0, 6.0, False)])
def test_the_ground_runs_from_a_deck_to_his_own_road(why, his, far, survey, want):
    """KPHX 33.436079,-112.008003: a deck ends at a road 0.13 m under his ramp 27 m on;
    the road between stood 1.1 to 1.5 m under both, a strip of the yard below in the deck's
    mouth.  Level from the one to the other, up to the wall, off the apron."""
    from types import SimpleNamespace as N

    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.author_pads import _abutments
    law, service = Law.for_airport(ICAO), {"highway": "service"}
    road = Shape("floor", 1, 1, _box(-far - 40, 1, -far, 9), (his - 1.0, his, his, his - 1.0),
                 cls="road strip")
    yard = Shape("pad", 1, 2, _box(-60, -30, 0, -0.5), (0.0,) * 4)
    end = Shape("bridge end", 1, 9, ((0.0, 0.0), (10.0, 0.0)), (6.0, 6.0), low="right",
                meets="road")
    ways = (N(id=1, tags={**service, "bridge": "yes"}, points=((5, -40), (5, 6))),
            N(id=2, tags=service, points=((90, 6), (5, 6), (-250, 6))))
    airport = N(osm_ways=ways, dem=N(z_many=lambda x, _y: np.full(np.shape(x), survey)))
    apron = shapely.box(-300, 12, 100, 60)
    g = _abutments(Ground("", "", "", (road, yard), {}, outlines=(), added=frozenset({2}),
                          bridge_ends=(end,)), airport, apron, shapely.box(-300, 0.5, 100, 9),
                   law, [])
    laid = [s for s in g.ground() if s.n in g.landings]
    plan = shapely.union_all([s.polygon for s in laid])
    assert plan.intersects(shapely.Point(-far / 2, 6)) == want
    if want:
        (land,) = laid
        assert land.at([(5, 0), (5, 6), (-30, 6)]) == pytest.approx([6.0, 6.0, 6.1], abs=0.01)
        assert plan.distance(apron) >= 2.0 and plan.distance(yard.polygon) < 0.05
        assert plan.covers(shapely.box(0.1, 0.1, 9.9, 8.9)) and plan.distance(road.polygon) < 0.1


def test_two_pieces_of_one_drawn_shape_stand_on_their_own_structures():
    """A shape he laid twice is one number in the file and two structures: each
    piece moves with its own; near its edge, where a wall may stand, none is named."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    pad = lambda n, st, x: Shape("pad", st, n, ((x, 0.0), (x + 10.0, 0.0), (x + 10.0, 10.0),  # noqa: E731
                                                (x, 10.0)), (5.0,) * 4, author_shape=7)
    g = Ground("", "", "", (pad(1, 3, 0.0), pad(2, 4, 50.0)), {})
    assert g.standing([(5.0, 5.0), (55.0, 5.0), (30.0, 5.0)]) == [(5.0, 3), (5.0, 4), None]
    assert g.standing([(5.0, 5.0), (0.1, 5.0)], 0.35) == [(5.0, 3), None]


def test_the_second_tile_reads_the_shifts_the_first_one_used(tmp_path, monkeypatch):
    """One airport, one solve: the record written and the record read name the
    same airport.  MEASURED KPHX 2026-12-24: the corrections came back as lists
    inside a tuple, and the second tile solved the airport again."""
    from types import SimpleNamespace as N

    from auto_patch_v2.airport import file_readings
    from auto_patch_v2.airport.stage_cache import value_digest
    from auto_patch_v2.law import Law
    from auto_patch_v2.pipeline import prefix

    monkeypatch.setattr(file_readings, "folder_for", lambda *_a: str(tmp_path))
    field = N(icao="KFAKE", authored_ground=N(sha256="s", objects={}, converter="c"))
    got = N(of={1: np.float64(-0.783), 0: 1.5}, thresholds={"08": (340.25, None)},
            moves=(("08", 0, 0.02),), terrain={0: 0.1234},
            facts={"inputs": "i", "corrected": ((3493, ((-902.4399, -1389.148, -0.121),
                                                        (-901.5, -1392.0, -0.129))),)})
    law = Law.for_airport("TEST")
    *first, wrote = prefix._shift_record(got, law, field, str(tmp_path))
    *second, read = prefix._shift_record(got, law, field, str(tmp_path))
    assert (wrote, read) == ("WROTE", "READ")
    assert [value_digest(v) for v in first] == [value_digest(v) for v in second]
    assert first[0] == dict(got.of) and first[3] == got.facts["corrected"]


def _landed(*, far_level=100.0, tilt=1.0, pad_at_end=True):
    """The landings of a 60 m road bridge between two level pads of his at 100 m, a
    second pad 12 m past the north one and one 35 m past the south one, the survey
    2.2 m under and 1.6 m over; beside it a pad 8 m up with a road 20 m off, and a bridge
    that ends on no ground of his."""
    from types import SimpleNamespace as NS

    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar import author_pads
    mp = pytest.MonkeyPatch()
    mp.setattr(author_pads, "lies_over", lambda *_a: {})       # it stands where he drew it

    def pad(n, x0, y0, x1, y1, z=100.0):
        return Shape("pad", 1, n, ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), (z,) * 4)

    def way(k, y0, y1, x=0.0, **tags):
        return NS(id=k, kind="osm", points=((x, y0), (x, y1)),
                  tags={"highway": "unclassified", **tags})
    pads = (pad(0, -20, -10, 20, 0), pad(1, -20, 60, 20, 70), pad(2, -20, 82, 20, 92, far_level),
            pad(3, -15, -55, 15, -45), pad(4, 100, 0, 130, 40, 108.0))
    if not pad_at_end:
        pads = pads[2:]
    ways = (way(1, 0, 60, bridge="yes"), way(2, 60, 200), way(3, -200, 0),
            way(4, -50, 100, x=150.0), way(5, 0, 60, x=300.0, bridge="yes"),
            way(6, 60, 200, x=300.0))
    dem = NS(z_many=lambda x, y: 100.0 + tilt * np.where(np.asarray(y) > 30, -2.2, 1.6))
    airport = NS(osm_ways=ways, dem=dem, frame=NS(transformers=lambda: (
        None, lambda x, y: (y * 1e-5, x * 1e-5))))
    g = Ground("", "", "", pads, {}, outlines=())
    with mp.context():
        got = author_pads._landings(g, airport, shapely.box(-40, 74, -21, 78), shapely.Polygon(),
                                    Law.for_airport(ICAO), [])
    mp.undo()
    assert [s for s in got.shapes if s.n not in got.landings] == list(pads)    # his as they were
    return sorted((s.polygon.bounds, s.z[0]) for s in got.shapes if s.n in got.landings)


def test_the_ground_between_two_pads_at_a_bridge_s_end_is_on_their_level():
    """KPHX 33.434520,-111.987733: a hump of the survey 0.9 m over his pads in the 35 m
    between them.  As wide as the pads, off the aircraft pavement beside; no ground at
    the pad beside a road, nor at a bridge that ends on none of his."""
    north, south = _landed()
    assert south[1] == north[1] == 100.0
    assert south[0][1] == pytest.approx(-45.0) and south[0][3] == pytest.approx(-10.0)
    assert south[0][0] <= -15.0 and south[0][2] >= 15.0
    assert north[0] == pytest.approx((-20.0, 70.0, 20.0, 82.0), abs=0.2)


def test_a_way_with_room_to_leave_the_level_of_a_bridge_s_end_leaves_it():
    # the survey 0.4 and 0.55 m off: 35 m are room at 5 % for the one, 12 m for neither
    assert [b[1] for b, _z in _landed(tilt=0.25)] == pytest.approx([70.0])
    # another level next: his heights rule on either side, the road climbs between them
    assert len(_landed(far_level=97.0)) == 1
    assert _landed(pad_at_end=False) == []


def test_past_the_foot_of_a_bridge_s_ramp_the_road_not_laid_is_at_the_foot():
    """KPHX 33.434131,-111.987635: 15 m of road between his ramp and ours not laid."""
    from types import SimpleNamespace as NS

    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.author_pads import _landings
    top = Shape("pad", 1, 0, ((-20, 0), (20, 0), (20, 10), (-20, 10)), (100.0,) * 4)
    ramp = Shape("floor", 1, 1, ((-20, -40), (20, -40), (20, 0), (-20, 0)),
                 (96.0, 96.0, 100.0, 100.0))
    ways = tuple(NS(id=k, kind="osm", points=((0.0, a), (0.0, b)), tags=t) for k, a, b, t in (
        (1, 10, 60, {"highway": "service", "bridge": "yes"}), (2, 10, -55, {"highway": "service"})))
    airport = NS(osm_ways=ways, dem=NS(z_many=lambda x, y: np.full(np.shape(x), 99.0)),
                 frame=NS(transformers=lambda: (None, lambda x, y: (y, x))))
    g = Ground("", "", "", (top, ramp), {}, outlines=())
    law = Law.for_airport(ICAO)
    got = _landings(g, airport, shapely.Polygon(), shapely.box(-3, -90, 3, -55), law, [])
    (foot,) = [s for s in got.shapes if s.n in got.landings]
    assert set(foot.z) == {96.0} and foot.polygon.bounds[1::2] == pytest.approx((-55.0, -40.0))
    assert _landings(g, airport, shapely.Polygon(), shapely.Polygon(), law, []).landings == set()


def test_a_road_bridge_s_end_lands_level_and_keeps_off_the_aircraft_pavement():
    """KPHX 33.436260,-111.991679: the ground past the end 1 m over the deck, and 2.5 m2
    of our pad for its foot a pit 6 m deep beside the corner."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.author_pads import _abutments, _pads_ended
    end = Shape("bridge end", 1, 9, ((0.0, 0.0), (12.0, 0.0)), (6.0, 6.0), low="right",
                meets="road")
    foot = Shape("pad", 1, 0, ((5, -3), (13.4, -3), (13.4, 1), (5, 1)), (0.0,) * 4)
    g = Ground("", "", "", (foot,), {}, outlines=(), added=frozenset({0}), bridge_ends=(end,))
    g = _pads_ended(g, [], 0.5, 2.0)
    assert not any(s.polygon.dwithin(shapely.Point(13.0, 0.0), 0.5) for s in g.ground())
    got = _abutments(g, NO_WAYS, shapely.box(-5, 2.0, 6, 9), shapely.Polygon(),
                     Law.for_airport(ICAO), [])
    land = [s for s in got.shapes if s.n in got.landings]
    assert {z for s in land for z in s.z} == {6.0}
    whole = shapely.union_all([s.polygon for s in land])
    assert whole.bounds == pytest.approx((0.0, 0.0, 12.0, 3.0), abs=0.05)
    assert whole.distance(shapely.box(-5, 2.0, 6, 9)) > 0.5


@pytest.mark.parametrize("raised", [True, False])
def test_the_survey_at_a_raised_bridge_is_read_past_the_bank_of_its_cut(raised):
    """KDFW 32.889483,-97.059902: two taxiway bridges raised to the taxiways he drew
    took their whole complex 3.4 m down, to the bank the survey has at their ends."""
    from types import SimpleNamespace as NS

    from auto_patch_v2.geom.authored_ground import RAISED, Ground, Shape, ground_fit
    # a cut 40 m wide, its banks 10 m, taxiways at 9 on both sides; his deck at 10
    dem = NS(z_many=lambda x, y: 9.0 - 6.0 * np.clip((30.0 - np.abs(x)) / 10.0, 0.0, 1.0))
    ends = tuple(Shape("bridge end", 1, 8 + k, ((x, 0.0), (x, 30.0)), (10.0, 10.0), low=low,
                       cls=RAISED if raised else "")
                 for k, (x, low) in enumerate(((-20.0, "right"), (20.0, "left"))))
    met = tuple(Shape("contact", 1, 2 + k, ((x, 0.0), (x, 30.0)), (10.0, 10.0), meets="airside")
                for k, x in enumerate((-20.0, 25.0)))
    pad = Shape("pad", 1, 0, ((25.0, 0.0), (60.0, 0.0), (60.0, 30.0), (25.0, 30.0)), (10.0,) * 4)
    g = Ground("", "", "", (pad, *met), {}, outlines=(), bridge_ends=ends)
    (moves, _spread), = ground_fit(g, dem, step=2.0, pad_floor=1.0, cap=0.015,
                                      storey=3.0).values()
    assert moves == pytest.approx(-1.1 if raised else -5.5, abs=0.1)


@pytest.mark.parametrize("ground, moves", [("pit", -0.6), ("slope", -1.0), ("stated", -4.6)])
def test_a_building_in_a_pit_of_the_survey_stands_on_the_ground_round_it(ground, moves):
    """KMSO 46.919209,-114.084322: the survey was flown over the pit its terminal was dug
    in, and the terminal and the apron at it stood 0.5 m under the ground round them."""
    from types import SimpleNamespace as NS

    from auto_patch_v2.geom.authored_ground import Ground, Shape, ground_fit

    def z_many(x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        if ground == "slope":                                # (3 m down across the building)
            return 9.0 - 0.05 * x
        return np.where((abs(x) < 33.0) & (abs(y) < 23.0), 5.4, 9.4)
    pad = Shape("pad", 1, 0, ((-30, -20), (30, -20), (30, 20), (-30, 20)), (10.0,) * 4)
    g = Ground("", "", "", (pad,), {}, outlines=(), stated=ground == "stated")
    (got, _spread), = ground_fit(g, NS(z_many=z_many), step=2.0, pad_floor=1.0, cap=0.015,
                                 storey=3.0).values()
    assert got == pytest.approx(moves, abs=0.05)


@pytest.mark.parametrize("asked, was, moves", [
    ((0.0, 0.0), 0.0, 0.0),             # LSGG 46.244726,6.128591: a hill 150 m behind an end
    ((-10.0, -9.0, 0.0), 0.0, -9.0),    # KRDU 35.872853,-78.800559: a terminal went 9 m up
    ((0.0, 5.0), -4.0, 5.0),            # KPHX 33.435988,-111.986669: no deck in the ground
    ((6.0, 0.0), 0.0, 0.0),             # LPPT 38.768036,-9.128440: one end left its road
])
def test_the_ends_of_a_bridge_never_take_it_farther_from_the_ground(asked, was, moves):
    """Every end read 10 m wide, the ends 300 m apart: what the survey does past the road
    that lands there says nothing, two of three ends outvote the third, and a seat that
    brings the worst end no nearer is none."""
    from auto_patch_v2.geom.authored_ground import Shape, _ends_terrain
    at = 300.0 * np.arange(len(asked))
    dem = SimpleNamespace(z_many=lambda x, y: np.asarray(asked)[
        np.abs(np.subtract.outer(x, at)).argmin(1)] + np.clip(y - 150.0, 0.0, 50.0))
    ends = [Shape("bridge end", 1, k, ((x, 0.0), (x + 10.0, 0.0)), (0.0, 0.0), low="right")
            for k, x in enumerate(at)]
    assert _ends_terrain(ends, dem, 0.015, 3.0, (was, 0.0))[0] == moves


def test_a_landing_does_not_move_the_ground_it_is_laid_at():
    """KPHX's east bridge, all of it, stood 0.35 m lower: the landing hid the edges of his
    pads that said how far the survey lies off them."""
    from types import SimpleNamespace as NS

    from auto_patch_v2.geom.authored_ground import Ground, Shape, ground_fit

    def pad(n, x0, x1):
        return Shape("pad", 1, n, ((x0, 0.0), (x1, 0.0), (x1, 9.0), (x0, 9.0)), (10.0,) * 4)
    his = (pad(0, 0.0, 10.0), pad(1, 40.0, 50.0))
    dem = NS(z_many=lambda x, y: 10.0 + np.where((np.asarray(x) > 9) & (np.asarray(x) < 41), 3, 1))
    laid = pad(2, 10.0, 40.0)
    alone = Ground("", "", "", his, {}, outlines=())
    figures = {"step": 0.5, "pad_floor": 1.0, "cap": 0.03, "storey": 3.0}
    want = ground_fit(alone, dem, **figures)
    got = dataclasses.replace(alone, shapes=(*his, laid), added=frozenset({2}))
    assert ground_fit(got, dem, **figures) != want
    assert ground_fit(dataclasses.replace(got, landings=frozenset({2})), dem, **figures) == want
    # nor a cut under his track, 1 km off, that took part of a pad of ours: KPHX's station
    # and its yard went up 0.47 m, their south slope with them (33.435610,-112.025308)
    def far(n, x0, x1):
        return dataclasses.replace(pad(n, x0, x1), pts=tuple(
            (x, y + 100.0) for x, y in pad(n, x0, x1).pts))
    ours = dataclasses.replace(alone, shapes=(*his, far(3, 11.0, 200.0)), added=frozenset({3}))
    whole = ground_fit(ours, dem, **figures)
    cut = dataclasses.replace(far(4, 41.0, 200.0), kind="floor", cls="cut", z=(6.0,) * 4)
    railed = dataclasses.replace(ours, shapes=(*his, far(3, 11.0, 41.0), cut),
                                 railed=frozenset({3, 4}), uncut=(far(3, 11.0, 200.0),))
    assert ground_fit(railed, dem, **figures) == whole
    assert ground_fit(dataclasses.replace(railed, railed=frozenset(), uncut=()), dem,
                      **figures) != whole


def test_a_landing_shifts_no_other_number():
    """What the full map found of a contact goes to stage 1's by its number, and stage 1's,
    cut without roads, has other landings (KPHX: four corrections on another's contact)."""
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.planar.author_pads import _landings_last

    def pad(n):
        return Shape("floor", 1, n, ((0, 0), (1, 0), (1, 1)), (float(n),) * 3)
    g = Ground("", "", "", (pad(-2), pad(-1), pad(0), pad(7)), {}, outlines=(),
               added=frozenset({-2, -1, 7}), landings=frozenset({-2, -1}))
    g = _landings_last(g, 7)
    assert {s.z[0]: s.n for s in g.shapes} == {-1.0: 8, -2.0: 9, 0.0: 0, 7.0: 7}
    assert g.landings == {8, 9} and g.added == {7, 8, 9}


# ── a pack that ships no ground (``Ground.stated``) ──────────────────────

NATIVE = "Earth nav data/+10+020/+10+020.dsf"


def _native(tmp_path, listed=None, rise=lambda x, y: 0.0 * np.asarray(x, float), ways=(),
            ours=lambda at: [True] * len(at), own=None, routes=(), runways=(), **models):
    """``(ground, warnings, log)`` of a pack of ``models`` (``name -> (slabs or text,
    (x, y))``), 1e-5 of a degree a metre, no file but the ``listed`` one, among the
    mapped ``ways`` and taxi ``routes``; the survey is ``100 + rise``."""
    from auto_patch_v2.airport.authored_links import derived
    from auto_patch_v2.law import Law
    from test_underside_grid import model
    (tmp_path / NATIVE).parent.mkdir(parents=True)
    (tmp_path / NATIVE).write_bytes(b"dsf")
    for name, (slabs, _at) in models.items():
        if isinstance(slabs, str):
            (tmp_path / f"{name}.obj").write_text(slabs, encoding="utf-8", newline="\n")
        else:
            model(tmp_path / f"{name}.obj", *slabs)
    text = "\n".join([f"OBJECT_DEF {n}.obj" for n in (*models, "lib/tree")] + [
        f"OBJECT {k} {x * 1e-5:.8f} {y * 1e-5:.8f} 0.0"
        for k, (_s, (x, y)) in enumerate(models.values())] + [f"OBJECT {len(models)} 0.0 0.0 0.0"])
    if listed:
        (tmp_path / AG.LISTED_NAME).write_text(json.dumps(
            {"type": "FeatureCollection", "schema": AG.LISTED_SCHEMA, **listed}), encoding="utf-8",
            newline="\n")

    def to_xy(lon, lat):
        return lon * 1e5, lat * 1e5
    ground, warn = AG.modelled(str(tmp_path), {NATIVE: text}, to_xy, ours)
    dem = SimpleNamespace(z_many=lambda x, y: 100.0 + rise(np.asarray(x, float), y))
    dem.z = lambda x, y: float(dem.z_many([x], [y])[0])
    ground, said = derived("TEST", ground, str(tmp_path), {NATIVE: text}, to_xy, ways, routes, (),
                           Law.for_airport(ICAO), dem, own=own, runways=runways)
    return ground, warn, said


HALL = [(0, 0, 40, 20, 8.0, "walls"), (0, 0, 40, 20, 0.0)]


def _pad(structure, z, *ring):
    return {"type": "Feature", "properties": {"kind": "pad", "structure": structure, "z": z},
            "geometry": {"type": "Polygon", "coordinates": [
                [[x * 1e-5, y * 1e-5] for x, y in (*ring, ring[0])]]}}


def _slope(x0, y0, x1, y1):
    """A sheet 60 m long that faces up, from ``(x0, y0)`` to ``(x1, y1)``."""
    a, b, c, d = (x0, y0, 120.0), (x1, y1, 120.0), (x1, y1, 180.0), (x0, y0, 180.0)
    return [(a, b, c), (a, c, d)]


def _trench(tmp_path, *names, far=(), tunnel="yes"):
    """A pack at a mapped tunnel way: a trench ``shell`` 8 m deep and 200 m long with its
    rim at the ground, the hard ``deck`` over it, a ``liner`` in it, and a ``hall`` beside;
    the ``far`` ones stand 2 km off, and a way that is no ``tunnel`` proves no trench."""
    from auto_patch_v2.model.airport import OsmWay
    from test_hanging_objects1298 import _box, _write
    (tmp_path / "w").mkdir(parents=True)

    def trough(half, floor, y0, y1):         # a floor, a bank and a wall at either side
        at = [(half, floor), (half - 0.5 * floor, 0.5 * floor), (half - 0.5 * floor, 0.0)]
        line = [(-x, y) for x, y in at[::-1]] + at
        q = [[(a, b, y0), (c, d, y0), (c, d, y1), (a, b, y1)]
             for (a, b), (c, d) in zip(line, line[1:], strict=False)]
        return [t for a, b, c, d in q for t in ((a, b, c), (a, c, d))]
    comps = {"shell": ([trough(4.0, -8.0, 1.0, 199.0)], ()),
             "liner": ([trough(2.0, -5.0, 20.0, 180.0)], ()),
             "deck": ([_box(-10.0, 90.0, 20.0, 20.0, 0.3, -0.3)], (0,)),
             # (a slope 8 m down in a file with a bridge, and a ramp a road goes down by)
             "both": ([_box(-10.0, 30.0, 20.0, 6.0, 0.3, -0.3), _slope(4.0, -8.0, 11.0, 0.0),
                       _slope(-3.0, -8.0, 3.0, -7.0)], (0,))}
    at = {**dict.fromkeys(comps, (0.0, 0.0)), "hall": (60.0, 0.0)}
    models = {}
    for n in names:
        if n != "hall":
            _write(tmp_path / "w" / f"{n}.obj", *comps[n][:1], hard=comps[n][1])
            models[n] = (tmp_path / "w" / f"{n}.obj").read_text(encoding="utf-8"), at[n]
        else:
            models[n] = HALL, at[n]
    models |= {n: (models[n][0], (2000.0, at[n][1])) for n in far}
    way = OsmWay("w1", "roads", ((0.0, 60.0), (0.0, -260.0)), False,
                 {"highway": "primary", "tunnel": tunnel})
    return _native(tmp_path / "pack", ways=(way,), **models)


def test_a_shell_that_stands_in_for_a_trench_says_nothing_of_the_ground(tmp_path):
    """Owner RULINGS 2026-12-12m (LGAV ``Trench_06``, 2026-12-31): what is read off the other
    models is what it is in the pack without the shell, and its row is not drawn."""
    from auto_patch_v2.model.placement import HIDDEN
    (tmp_path / "with").mkdir()
    (tmp_path / "without").mkdir()
    got, _w, said = _trench(tmp_path / "with" / "a", "deck", "hall", "shell", "liner")
    bare = _trench(tmp_path / "without" / "a", "deck", "hall")[0]
    assert got.objects[NATIVE].shells == (2, 3), said
    assert got.objects[NATIVE].unread == {2, 3} and "only stand in for a trench" in said[0]
    assert [(s.kind, s.z, s.pts) for s in got.shapes] == [
        (s.kind, s.z, s.pts) for s in bare.shapes]
    assert [p.name for p in got.placed] == [p.name for p in bare.placed]
    assert "hall.obj" in {p.name for p in got.placed}
    # the writer leaves the shells out, as it does on the path that reads the pack's objects
    dsf = AG.seat_rows(got, dict.fromkeys(range(1, 9), 0.0))["dsfs"][NATIVE]
    text = "\n".join([*(f"OBJECT_DEF {n}.obj" for n in ("deck", "hall", "shell", "liner", "t"))]
                     + [f"OBJECT {k} 0.0 0.0 0.0" for k in range(5)])
    assert dsf["hidden"] == [2, 3]
    assert {m.index for m in AG.row_seats(dsf, NATIVE, text) if m.why == HIDDEN} == {2, 3}


def test_the_slopes_of_a_trench_in_one_file_with_a_bridge_are_left_out(tmp_path):
    """LGAV ``Trench_08``, 37.93733,23.94561: the banks of a hidden trench are drawn in one
    file with its bridges.  The banks say nothing of the ground and are not drawn; the bridge
    and the ramp a road goes down by are, and with no trench so are the banks."""
    from auto_patch_v2.airport import underside_grid as UG
    from auto_patch_v2.airport.obj8 import parse_obj8, solid_components
    from auto_patch_v2.model.placement import MslSeat
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    none = _trench(tmp_path / "a", "deck", "both")[0].objects[NATIVE]
    assert none.sheets == none.shells == ()
    got, _w, said = _trench(tmp_path / "b", "deck", "both", "shell")
    assert got.objects[NATIVE].sheets == ((1, "both.obj", (2,)),), said
    assert got.objects[NATIVE].shells == (2,) and "1 part(s) of both.obj" in said[0]
    root = str(tmp_path / "b" / "pack")
    whole = solid_components(parse_obj8(f"{root}/both.obj"))
    read = solid_components(UG.ground_model(got.file(root, "both.obj")))
    assert [(c.min_y, c.cx) for c in read] == [(c.min_y, c.cx) for c in whole[:2]]
    assert Path(got.file(root, "deck.obj")) == Path(root, "deck.obj")
    # the file drawn is what was read, bent with its plan or not
    entry = AG.seat_rows(got, dict.fromkeys(range(1, 9), 0.0))["dsfs"][NATIVE]
    seat = MslSeat(1, "both.obj", 0.0, 0.0, 0.0, 100.0, "authored ground")
    grid = {"corner": [-20.0, -200.0], "cell_m": 400.0, "cells": [[0, 0, 0]], "rows": [1],
            "own": 0.0, "axes": [0.0, 0.0, 1.0, 0.0, 0.0, -1.0], "parted": True}
    for more in ({}, {"bends": [grid]}):
        seats, (split,), (drawn,), stiff = AG.bent_splits({**entry, **more}, (seat,), root)
        assert not seats and not stiff and split.bodies[0].components == (0, 1)
        (tmp_path / "drawn.obj").write_text(drawn.text, encoding="utf-8", newline="\n")
        out = solid_components(parse_obj8(str(tmp_path / "drawn.obj")))
        assert sorted((c.min_y, c.cx) for c in out) == sorted((c.min_y, c.cx) for c in read)


def test_the_deck_of_a_bridge_is_no_pad(tmp_path):
    """LGAV 37.931322,23.939407 (2026-12-31): a taxiway's bridge was read as a floor, and a
    wall of ground stood across the railway under it; LFPG 49.025332,2.536173: a runway's
    had no cut, no taxi line over it.  With no taxi route over it the same
    slab is a floor, on a mapped road bridge too (LFLL's terminals lost 243,450 m2 of pads)."""
    from auto_patch_v2.model.airport import OsmWay
    from test_hanging_objects1298 import _box, _write
    # (piers down to what it passes over, 8 m under it)
    _write(tmp_path / "b.obj", [_box(-30.0, -6.0, 60.0, 12.0, 1.5, -1.5),
                                _box(-31.0, -6.0, 1.0, 12.0, 9.5, -9.5),
                                _box(30.0, -6.0, 1.0, 12.0, 9.5, -9.5)], hard=(0,))
    slab = (tmp_path / "b.obj").read_text(encoding="utf-8")
    ways = [OsmWay(n, "roads", xy, False, {"highway": "primary", **tags}) for n, xy, tags in (
        (1, ((-30.5, 0.0), (30.5, 0.0)), {"bridge": "yes", "layer": "1"}),
        (2, ((-90.0, 0.0), (-30.5, 0.0)), {}), (3, ((30.5, 0.0), (90.0, 0.0)), {}))]
    got = {}
    over = {"routes": [shapely.LineString([(-90, 0), (90, 0)])]}
    for name, mapped, how in (("taxi", (), over), ("runway", (), {"runways": over["routes"]}),
                              ("road", tuple(ways), {}), ("none", (), {})):
        (tmp_path / name).mkdir()
        g, _w, said = _native(tmp_path / name / "p", ways=mapped, **how,
                              slab=(slab, (0.0, 0.0)))
        assert [p.name for p in g.placed] == ["slab.obj"]
        got[name] = g, sum(s.polygon.intersection(shapely.box(-25, -5, 25, 5)).area
                           for s in g.ground()), said
    assert got["none"][1] == got["road"][1] > 400.0
    for g, pads, said in (got["taxi"], got["runway"]):
        assert pads == 0.0 and any("1 deck(s) of bridges are no floor" in q for q in said)
        assert len(g.bridge_ends) == 2 and {e.structure for e in g.bridge_ends} <= {*g.moving()}
        assert len(g.decks) == 1


def _asked(monkeypatch) -> list[list[str]]:
    """The placements each call of ``trench_shells`` is handed, by model."""
    from auto_patch_v2.airport import authored_links as L
    real, asked = L.trench_shells, []
    monkeypatch.setattr(L, "trench_shells", lambda air, objects, *a: (
        asked.append(sorted(o.path for o in objects)), real(air, objects, *a))[1])
    return asked


def test_a_pack_with_no_trench_at_a_tunnel_has_no_placement_read_for_one(tmp_path, monkeypatch):
    """HECA, KMCI (2026-12-31): no file that may be a shell, or none at a mapped tunnel."""
    asked = _asked(monkeypatch)
    for n, (names, kw) in enumerate([(("deck", "hall"), {}),
                                     (("deck", "hall", "shell"), {"tunnel": "no"}),
                                     (("deck", "hall", "shell"), {"far": ("deck", "shell")})]):
        (tmp_path / str(n)).mkdir()
        got = _trench(tmp_path / str(n) / "a", *names, **kw)[0]
        assert got.objects[NATIVE].shells == () and not asked, (names, kw)


def test_one_trench_reads_only_what_stands_at_it(tmp_path, monkeypatch):
    """A hall 2 km off says nothing of whether the shell is a trench's."""
    asked = _asked(monkeypatch)
    got = _trench(tmp_path / "a", "deck", "hall", "shell", far=("hall",))[0]
    assert got.objects[NATIVE].shells == (2,)
    assert asked == [["deck.obj", "shell.obj"]]


def test_a_model_nearer_another_airport_of_the_pack_is_left_to_that_one(tmp_path):
    """KSEA, one pack for five airports (2026-12-31): its patch graded Renton and Paine Field."""
    def near(lonlat):
        return [lon * 1e5 < 500.0 for lon, _lat in lonlat]
    two = {"hall": (HALL, (0.0, 0.0)), "far": (HALL, (1000.0, 0.0))}
    (tmp_path / "both").mkdir()
    (tmp_path / "ours").mkdir()
    both = _native(tmp_path / "both", **two)[0]
    g = _native(tmp_path / "ours", ours=near, **two)[0]
    assert {p.name for p in both.placed} == {"hall.obj", "far.obj"}
    assert {p.name for p in g.placed} == {"hall.obj"}
    assert g.objects[NATIVE].others == (1,) and g.objects[NATIVE].rows == 3
    assert max(x for s in g.shapes for x, _y in s.pts) < 500.0


def test_a_building_of_a_pack_with_no_file_stands_on_the_floors_it_is_drawn_with(tmp_path):
    """Owner 2026-12-25T15:10Z: the pack runs the path of one with a file.  Its zero is the
    survey at its origin, each floor over that; a tree of the library stays on the ground."""
    g, warn, said = _native(tmp_path, hall=(HALL, (0.0, 0.0)), split=(
        [*HALL, (40, 0, 80, 20, 8.0, -2.0), (40, 0, 80, 20, -2.0)], (200.0, 0.0)))
    assert not g.stated and warn == []
    assert set(g.added) == {s.n for s in g.shapes if s.kind in ("pad", "floor") and s.z}
    levels = {}
    for s in g.shapes:
        levels.setdefault(s.structure, set()).update(np.round(s.z, 1))
    assert sorted(map(sorted, levels.values())) == [[98.0, 100.0], [100.0]]
    assert sorted(p.name for p in g.placed) == ["hall.obj", "split.obj"]
    assert any("2 building(s)" in s for s in said)
    assert any("left on the ground as today" in s and "1 of models that are not" in s for s in said)


def test_what_stands_on_a_floor_a_model_draws_over_our_cut_keeps_the_floor_s_height(tmp_path):
    """Owner 2026-12-29: our ground lies well under the floor of a yard a storey down; a cart
    on it, which the simulator would drop on our ground, stays on the floor, and one on the
    apron stays on the ground."""
    cart = [(0, 0, 2, 1, 1.0)]
    g, _warn, said = _native(
        tmp_path, rise=lambda x, y: np.where(np.asarray(x) > 40.0, -4.0, 0.0),
        yard=([*HALL, (40, 0, 80, 20, 0.0, -4.0), (40, 0, 80, 20, -4.0)], (0.0, 0.0)),
        cart=(cart, (60.0, -10.0)), other=(cart, (-60.0, -10.0)))
    assert {float(min(s.z)) for s in g.shapes if s.kind == "pad"} == {100.0, 95.5}
    row, = [r for d in g.objects.values() for rows in d.joined.values() for r in rows
            if r[0] not in {q for p in g.placed for q in p.rows}]
    assert row[1] == 96.0
    assert any("cart.obj" in s and "96.00 m" in s for s in said)


def test_a_plant_beside_a_building_has_no_pad_and_leaves_the_building_its_own(tmp_path):
    """3S7 45.6982,-123.9296: 868 rows of bushes, 13 m of crossed quads each, had 880 pads
    of ours.  A plant says nothing of the ground, nor do the same quads by another name, and
    a building with bushes drawn into it is that building."""
    from test_pack_trees import _billboards
    at = [(x, z, 3.0) for x in range(0, 16, 2) for z in range(0, 16, 2)]
    alone, *_said = _native(tmp_path / "a", hall=(HALL, (0.0, 0.0)))
    g, *_said = _native(tmp_path / "b", hall=(HALL, (0.0, 0.0)), bushes=(
        _billboards(at, tex="sheet.dds"), (45.0, 0.0)))
    assert g.shapes == alone.shapes and g.pads == alone.pads and g.placed == alone.placed
    named, *_said = _native(tmp_path / "c", hall=(HALL, (0.0, 0.0)), racks=(
        _billboards(at, tex="sheet.dds"), (45.0, 0.0)))
    assert named.pads == alone.pads
    whole, *_said = _native(tmp_path / "d", bush_hall=([*HALL, *(
        (x, z, x + 1.0, z, h, "walls") for x, z, h in at)], (0.0, 0.0)))
    assert [p["m2"] for p in whole.pads] == [p["m2"] for p in alone.pads]


def test_a_wall_holds_ground_where_it_is_drawn_into_it_and_a_tower_stands_on_it(tmp_path):
    """KBDN 44.092835,-121.198060: a control tower 32 m high had its top at the ground, as
    a wall's that holds it; so had the girders of KTUS' solar roofs (32.122913,-110.938304),
    as slim as a wall and begun at their zero.  A wall that holds ground is drawn into it."""
    g, *_said = _native(
        tmp_path, rise=lambda x, y: np.where((np.asarray(x) > 150.0) & (
            np.asarray(y) < -0.2), -2.0, 0.0),
        tower=([(0, 0, 11, 11.5, 32.0, "walls")], (0.0, 0.0)),
        girder=([(0, 0, 14.7, 0.7, 6.1, "walls")], (100.0, 0.0)),
        wall=([(0, 0, 17, 0.45, 0.4, -1.8)], (200.0, 0.0)))
    assert [w.resource for w in g.stood] == ["wall.obj"]
    z = {p.name: p.z for p in g.placed}
    assert z.pop("wall.obj") == pytest.approx(99.6, abs=0.01)
    assert set(z.values()) <= {100.0}


@pytest.mark.parametrize("low", [0.0, -2.0])
def test_what_stands_high_over_the_ground_on_either_side_of_it_is_no_wall(tmp_path, low):
    """LESO 43.374594,-1.791871: the sails of boats, a keel under their zero, and the fronts
    of houses, a storey under it, were walls: their tops at the ground.  Each stands where
    it was put, on open water as on the edge of a quay."""
    g, *_said = _native(
        tmp_path, rise=lambda x, y: np.where(np.asarray(y) < -0.2, low, 0.0),
        sail=([(0, 0, 12.7, 0.3, 15.3, -0.35)], (0.0, 0.0)),
        front=([(0, 0, 17, 0.4, 15.3, -3.0)], (100.0, 0.0)))
    assert g.stood == () and g.shapes == ()
    assert not any(r for d in g.objects.values() for r in d.joined.values())


def test_a_model_of_no_straight_run_is_no_bent_wall():
    """KMSO_NSJ_Glass, KTUS_Terminal_Glass: sheets of glass alone, no run as thick as a
    wall, stopped the load of a pack that places them by themselves."""
    from auto_patch_v2.airport import authored_links as AL
    from auto_patch_v2.law import Law
    ring = [(0, 0), (30, 0), (30, 25), (0, 25), (0, 0)]
    t = np.array([[(a[0], 0.0, a[1]), (b[0], 0.0, b[1]), (b[0], 4.0, b[1])]
                  for a, b in zip(ring, ring[1:], strict=False)], np.float32)
    og = Law.for_airport(ICAO).tables.structures.outline_groups
    at = np.array([0.0, 0.0, 1.0, 0.0, 0.0, 1.0])
    assert AL._as_wall({"tri": t, "cut": np.array([0, len(t)])},
                       (at, np.array([0]), og, (5.0, 1.5))) is None


def test_a_file_that_lists_some_models_replaces_what_is_read_off_those_alone(tmp_path):
    """Schema /3, scope listed: heights over the structure's own zero, whatever pad lies
    under its origin; one the pack does not place is skipped and said."""
    listed = {"scope": "listed", "heights": "structure", "structures": [
        {"id": 7, "name": "Hall", "lat": 0.0, "lon": 0.0, "heading": 0.0,
         "objects": ["hall.obj"]},
        {"id": 8, "name": "Gone", "lat": 0.0, "lon": 0.001, "heading": 0.0,
         "objects": ["hall.obj"]}],
        "features": [_pad(7, 0.4, (10, -20), (40, -20), (40, 0), (10, 0)),
                     _pad(8, 5.0, (0, 0), (9, 0), (9, 9), (0, 9))]}
    g, (warn,), _said = _native(tmp_path, listed, hall=(HALL, (0.0, 0.0)),
                                other=(HALL, (200.0, 0.0)))
    assert "Gone" in warn and "skipped" in warn
    by = {p.name: p for p in g.placed}
    assert by["hall.obj"].z == by["other.obj"].z == 100.0
    s, = [s for s in g.shapes if s.structure == by["hall.obj"].group]
    assert set(s.z) == {100.4} and s.polygon.area == pytest.approx(600.0, rel=0.01)
    assert {z for s in g.shapes if s.structure == by["other.obj"].group for z in s.z} == {100.0}


def test_a_wall_s_top_stands_at_the_ground_it_holds(tmp_path):
    """Owner 2026-12-19: no minimum height; the survey smears the 2 m step."""
    g, _warn, _said = _native(
        tmp_path, rise=lambda x, y: np.clip((np.asarray(y) + 3.0) / 3.0, 0.0, 2.0),
        wall=([(0, 0, 60, 0.4, 0.5, -2.5)], (0.0, 0.0)))
    wall, = g.stood
    assert wall.seat_z + wall.top_y == pytest.approx(102.0, abs=0.05)
    assert g.shapes == () and not g.added
    p, = g.placed
    assert np.isinf(p.over)                       # (what a wall stands over is not its foot)


def test_a_run_of_walls_with_a_bent_one_in_it_divides_one_apron(tmp_path):
    """KBIL 45.803768,-108.542208: one wall of three models, the middle one round a corner,
    inside one apron page, the survey a metre higher in the corner: the bent one was no
    wall, and the run had a gap in it.  All three hold ground, and the page is open along
    all of it; on level ground it is crossed (no cut)."""
    from auto_patch_v2.airport.wall_sides import short_of_walls
    from auto_patch_v2.model.airport import Pavement

    def rise(x, y):
        inside = (np.asarray(x) < 40.0) & (np.asarray(y) > 0.0)
        return np.where(inside, 1.0, 0.0)
    straight = [(0.0, -0.2, 15.0, 0.2, 0.2, -2.0)]
    corner = [(0.0, -0.2, 10.0, 0.2, 0.2, -2.0), (9.6, -10.0, 10.0, 0.2, 0.2, -2.0)]
    up = [(-0.2, -15.0, 0.2, 0.0, 0.2, -2.0)]
    g, *_ = _native(tmp_path, rise=rise, a=(straight, (15.0, 0.0)), b=(corner, (30.0, 0.0)),
                    c=(up, (39.8, 10.0)), shell=(
        [(0.0, 0.0, 12.0, 0.4, 0.2, -2.0), (0.0, 0.0, 0.4, 12.0, 0.2, -2.0),
         (11.6, 0.0, 12.0, 12.0, 0.2, -2.0), (0.0, 11.6, 12.0, 12.0, 0.2, -2.0)], (300.0, 0.0)))
    assert sorted(len(w.pieces) for w in g.stood) == [1, 1, 2]      # (walls that close: none)
    page = Pavement("p", "concrete", ((-60.0, -60.0), (100.0, -60.0), (100.0, 90.0),
                                      (-60.0, 90.0)), ())
    dem = SimpleNamespace(z_many=lambda x, y: 100.0 + rise(x, y))
    got = short_of_walls(g.stood, (page,), dem, 0.5, 1.0)
    plan = shapely.union_all([shapely.Polygon(p.outer, p.holes) for p in got])
    run = shapely.LineString([(16.0, 0.0), (39.8, 0.0), (39.8, 24.0)])
    assert plan.intersection(run).length < 0.5
    level = SimpleNamespace(z_many=lambda x, y: np.full(np.shape(x), 100.0))
    assert short_of_walls(g.stood, (page,), level, 0.5, 1.0) == (page,)


@pytest.mark.parametrize("apart, roads", [(9.5, ("dsf:pol7",)), (20.0, ())])
def test_a_page_through_the_gap_between_two_walls_is_a_road(apart, roads):
    """KBIL 45.803721,-108.542116: a 7.6 m page drawn between two walls 9.5 m apart, laid
    over an apron, is a road whole, and the apron ends at it; between walls an aircraft
    fits through nothing changes, nor between the pieces of one wall."""
    from auto_patch_v2.airport.wall_class import WallComponent
    from auto_patch_v2.airport.wall_sides import ramps_between
    from auto_patch_v2.model.airport import Pavement
    lower, upper = shapely.box(0.0, -0.4, 40.0, 0.0), shapely.box(10.0, apart, 26.0, apart + 0.4)

    def page(i, box):
        return Pavement(i, "concrete", tuple(shapely.box(*box).exterior.coords)[:-1], ())
    pages = (page("dsf:pol7", (-7.0, 1.0, 28.0, 8.6)),
             page("dsf:pol52", (-90.0, -50.0, 90.0, 50.0)))
    walls = [WallComponent((p,), 2.0, n, 0, top_y=0.2, seat_z=10.0)
             for n, p in (("a", lower), ("b", upper))]
    out, got = ramps_between(walls, pages, 15.0, 5.0, 10.0)
    assert got == roads
    one = [WallComponent((lower, upper), 2.0, "a", 0, top_y=0.2, seat_z=10.0)]
    assert ramps_between(one, pages, 15.0, 5.0, 10.0) == (pages, ())
    if not roads:
        assert out == pages
        return
    plan = {p.id: shapely.Polygon(p.outer, p.holes) for p in out}
    want = shapely.box(-7.0, 1.0, 28.0, 8.6).union(shapely.box(10.0, 0.0, 26.0, apart))
    assert plan["dsf:pol7"].symmetric_difference(want).area < 0.1
    assert plan["dsf:pol52"].area == pytest.approx(180.0 * 100.0 - want.area, abs=0.1)


def test_pavement_drawn_over_a_wall_s_top_ends_at_the_wall():
    """KBIL 45.801594,-108.521909: a taxiway drawn 1 m over a wall it lies at the foot of
    leaves the ground behind no step; one that runs on past the wall is left whole where
    the ground is level there, and has the wall's own plan out of it where it is not."""
    from auto_patch_v2.airport.wall_class import WallComponent
    from auto_patch_v2.airport.wall_sides import short_of_walls
    from auto_patch_v2.model.airport import Pavement
    wall = WallComponent((shapely.box(39.75, 0.0, 40.25, 60.0),), 6.0, "w", 0, top_y=6.0,
                         seat_z=10.0)
    dem = SimpleNamespace(z_many=lambda x, y: 13.0 + 3.0 * np.clip(
        (np.asarray(x) - 40.0) / 6.0, -1.0, 1.0))

    def page(east):
        return Pavement("p", "asphalt", (
            (0.0, -9.0), (east, -9.0), (east, 69.0), (0.0, 69.0)), ())
    out, = short_of_walls((wall,), (page(41.5),), dem, 0.5, 1.0)
    cut = shapely.Polygon(out.outer)
    assert not cut.intersects(shapely.box(40.3, 1.0, 45.0, 59.0))
    assert cut.contains(shapely.box(1.0, -8.0, 39.0, 68.0))
    whole = page(90.0)
    level = SimpleNamespace(z_many=lambda x, y: np.full(np.shape(x), 16.0))
    assert short_of_walls((wall,), (whole,), level, 0.5, 1.0) == (whole,)
    parted, = short_of_walls((wall,), (whole,), dem, 0.5, 1.0)
    assert shapely.Polygon(parted.outer).area == shapely.Polygon(whole.outer).area
    assert [shapely.Polygon(h).bounds for h in parted.holes] == [(39.75, 0.0, 40.75, 60.0)]
    assert short_of_walls((), (whole,), dem, 0.5, 1.0) == (whole,)
    # (a row of two walls with a joint: the page before it does not run on into the joint)
    row = [dataclasses.replace(wall, pieces=(shapely.box(39.75, a, 40.25, b),))
           for a, b in ((0.0, 30.0), (30.08, 60.0))]
    out, = short_of_walls(row, (page(40.2),), dem, 0.5, 1.0)
    assert not shapely.Polygon(out.outer).intersects(shapely.box(39.8, 1.0, 45.0, 59.0))


def test_a_pack_with_nothing_to_stand_builds_and_the_switch_gives_the_old_path(
        patch, tmp_path, bare):
    """A pack whose models are all the library's has no pad and no wall: the airport builds
    on the survey as before.  ``[placement] ground_from_models`` off: no ``Ground``."""
    from auto_patch_v2.law import Law
    g = bare.airport.authored_ground
    assert not g.stated and g.shapes == g.stood == () and np.isfinite(
        _graded(bare)[0].popitem()[1]).all()
    law = old_path(Law.for_airport(ICAO))
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Law, "for_airport", classmethod(lambda cls, *a, **k: law))
        w = build(tmp_path, patch, doc=None)
    assert w.airport.authored_ground is None


def test_a_native_building_stands_at_its_survey_fit_whatever_the_routes_grant(monkeypatch):
    """KBIL 45.804134,-108.542393: no complex to place, so no shift program runs: one
    building was sunk 2.6 m to the plain route budget, the apron with it."""
    import auto_patch_v2.constraints.authored_ground as CG
    monkeypatch.setattr(CG, "_seated", lambda g, law, airport: ({4: 0.0874, 7: -0.11}, []))
    monkeypatch.setattr(CG, "_net", lambda *a: pytest.fail("the routes were read"))
    got = CG.shifts(SimpleNamespace(authored_ground=SimpleNamespace(
        stated=False, moving=lambda: (4, 7))), None, None)
    assert dict(got.of) == {4: 0.087, 7: -0.11} and got.terrain_only == (4, 7)
    assert got.moves == () and "2 structure(s) moved" in got.line()


def test_the_ground_behind_a_wall_stands_over_the_apron_as_solved():
    """KBIL 45.803677,-108.541235: nobody states a height of either, and an apron solved off
    the survey took the step with it.  The apron's edge runs at x = 39.5, the wall's foot
    face at 39.75 and its top face at 40.75, 6 m of ground held between them."""
    from auto_patch_v2.airport.wall_class import WallComponent
    from auto_patch_v2.airport.wall_sides import SideGround, sides_on_ground
    from auto_patch_v2.constraints.road_ramp import _over_the_foot
    from auto_patch_v2.model.constraints import Linear, Source
    wall = WallComponent((shapely.box(39.75, 0.0, 40.25, 60.0),), 6.0, "w", 0, top_y=6.0,
                         seat_z=10.0)
    dem = SimpleNamespace(z_many=lambda x, y: 13.0 + 3.0 * np.clip(
        (np.asarray(x) - 40.0) / 6.0, -1.0, 1.0))
    held, _rows = sides_on_ground((wall,), [SideGround(
        "airside", shapely.box(0.0, -9.0, 39.5, 69.0))], dem, 0.5, 1.0)
    at = {0: (0.0, -9.0), 1: (39.5, -9.0), 2: (39.5, 69.0), 3: (0.0, 69.0), 4: (40.75, 30.0),
          5: (41.5, -5.0), 6: (41.5, 65.0)}
    pm = SimpleNamespace(
        vertices={v: SimpleNamespace(xy=p) for v, p in at.items()}, ring_vertices=list,
        faces={0: SimpleNamespace(role="apron", ring=(0, 1, 2, 3), holes=())})
    src = Source("wall_terrace", "top", ())
    walls = shapely.STRtree([w.poly.buffer(-0.1) for w in held])
    row = _over_the_foot(pm, held, at, walls, {"apron"})
    got = row(4, 16.0, src, None)
    assert dict(got.terms).keys() == {4, 1, 2} and got.lo == got.hi == pytest.approx(6.0)
    # its own side's ground is kept where the row reads that, not where it went round the end
    beside = Linear(((4, 1.0), (5, -0.5), (6, -0.5)), 0.0, 0.0, src, follows=4)
    round_it = Linear(((4, 1.0), (1, -0.5), (2, -0.5)), 0.0, 0.0, src, follows=4)
    assert row(4, 16.0, src, beside) is beside
    assert row(4, 16.0, src, round_it).lo == pytest.approx(6.0)
    # (of a pack that states its ground: as it was)
    assert _over_the_foot(pm, held, at, None, {"apron"})(4, 16.0, src, round_it) is round_it


@pytest.mark.parametrize("low, high, zero, over", [
    # the bottom on the low ground, the top 0.8 m over the high ground
    ((10.0, 10.0), (11.4, 11.4), 10.0, []),
    # the ground falls along the row: on it at its lowest, under it at the other end
    ((10.6, 10.0), (11.4, 11.4), 10.0, []),
    # a step taller than the wall: its top at the high ground, the place named
    ((10.0, 10.0), (13.0, 13.0), 10.8, [0.8, 0.8])])
def test_a_wall_stands_on_the_low_ground_and_a_row_keeps_its_joints(
        monkeypatch, low, high, zero, over):
    """Owner 2026-12-31T17:45Z.  Two walls 2.2 m tall end to end at x = 30, the second one's
    model drawn 0.3 m lower where they meet: it stands 0.3 m higher, in one line with it."""
    import auto_patch_v2.constraints.authored_ground as CG
    from auto_patch_v2.airport.wall_class import WallComponent
    walls = [WallComponent((shapely.box(x, 0.0, x + 30.0, 0.4),), 2.2, n, 0, top_y=2.2 - d,
                           seat_z=5.0, crest=(((x, 0.2, 2.2 - d), (x + 30.0, 0.2, 2.2 - d)),))
             for x, n, d in ((0.0, "a", 0.0), (30.0, "b", 0.3))]
    held = tuple(SimpleNamespace(
        resource=w.resource, poly=w.pieces[0],
        lower_face=shapely.LineString([(x, 0.0), (x + 30.0, 0.0)]),
        upper_face=shapely.LineString([(x + 30.0, 0.4), (x, 0.4)]))
        for w, x in zip(walls, (0.0, 30.0), strict=True))
    monkeypatch.setattr(CG, "_ours", lambda _pm, _z, at, _dem: np.where(
        at[:, 1] < 0.2, np.where(at[:, 0] < 30.0, *low), np.where(at[:, 0] < 30.0, *high)))
    g = SimpleNamespace(stood=walls, retaining=held, placed=[
        SimpleNamespace(name=w.resource, z=5.0, agl=0.0, over=np.inf, group=k + 1,
                        xy=(30.0 * k + 15.0, 0.2)) for k, w in enumerate(walls)])
    got, listed = CG._walls_stood(None, g, None, None, [0.0, 0.0])
    assert got[1][0] + 5.0 == pytest.approx(zero, abs=1e-6)
    assert got[2][0] - got[1][0] == pytest.approx(0.3, abs=1e-6)
    assert [o for _i, o in listed] == pytest.approx(over, abs=0.01)
    # (the second holds nothing, beside ground 0.3 m lower: no bottom over that)
    g.retaining = held[:1]
    monkeypatch.setattr(CG, "_ours", lambda _pm, _z, at, _dem: np.where(
        at[:, 0] < 30.0, np.where(at[:, 1] < 0.2, 10.6, 11.4), np.where(
            at[:, 1] < 0.2, 10.3, 11.0)))
    got, listed = CG._walls_stood(None, g, None, None, [0.0, 0.0])
    assert got[1][0] + 5.0 == pytest.approx(10.3, abs=1e-6) and not listed
    # (one that holds nothing: where the simulator drops it)
    g.retaining = ()
    got, listed = CG._walls_stood(None, g, None, None, [9.0, np.nan])
    assert got == {1: [4.0]} and not listed


def test_a_native_building_meets_the_airside_as_solved():
    """KBIL 45.8034,-108.5323: the airside stood 1.2 m under a building's survey height
    (its grades outrank it): the building goes down to it with every level it states,
    another one on its own contacts stays, and so does a structure of a stated file."""
    from auto_patch_v2.constraints.agp_level import restand
    from auto_patch_v2.constraints.authored_ground import restood
    from auto_patch_v2.model.constraints import Band, ConstraintSet, Pin, Source
    from auto_patch_v2.model.structures import MODELS_CONTACT

    def said(k, ruling="p"):
        return Source("object_floor", ruling, (f"object_floor:ag{k}.1", f"structure {k}"))
    cs = ConstraintSet(
        pins=(Pin(9, 50.0, said(4)), Pin(8, 50.0, said(5))),
        bands=tuple(Band(v, 50.0, 50.0, said(k, MODELS_CONTACT))
                    for v, k in ((1, 4), (2, 4), (3, 4), (6, 5))))
    pm = SimpleNamespace(authored_ground=SimpleNamespace(stated=False, led=()))
    got, by = restand(pm, cs, {1: 48.8, 2: 48.7, 3: 49.9, 6: 50.03})
    assert by == {4: pytest.approx(-1.2)} and [p.z for p in got.pins] == [48.8, 50.0]
    assert [b.lo for b in got.bands] == [48.8, 48.8, 48.8, 50.0]
    pm.authored_ground.stated = True
    assert restand(pm, cs, {1: 48.8}) == (cs, {}) and restood(pm, {}) is pm


def test_a_patch_is_stamped_with_the_shifts_the_record_holds(monkeypatch):
    """KPHX 2026-12-31: buildings stood again after the shifts were recorded were in the
    patch's stamp, so every next build of an unchanged airport graded it again."""
    import inspect

    from auto_patch_v2.constraints import authored_ground as ag
    from auto_patch_v2.model.planar import PlanarMap
    from auto_patch_v2.pipeline import emit_stage
    monkeypatch.setattr(ag, "with_shift", lambda pm, of: pm)
    pm = ag.restood(PlanarMap("T", {}, {}, {}, {}, authored_shift={4: 1.5, 5: 0.25}), {4: -1.2})
    assert pm.authored_shift == {4: pytest.approx(0.3), 5: 0.25}
    assert pm.authored_recorded == {4: 1.5, 5: 0.25}
    assert ag.restood(pm, {5: 1.0}).authored_recorded == {4: 1.5, 5: 0.25}
    assert "pm.authored_recorded or pm.authored_shift" in inspect.getsource(emit_stage.emit)


def test_a_native_building_comes_down_to_the_ground_that_yielded_round_it():
    """KRDM 44.2595,-121.1466: a taxiway's strip ran 1.4 m under a building's side wall,
    its pad at its own level and a wall band between.  It comes down until 0.3 m hangs, and
    no lower than half its edge 0.3 m in the ground; one of two floors, one whose ground runs
    to its own edge, a bridge (KLAX) and one of a stated file stay.  Its level and the higher
    ground beside it follow, the low ground stays (``pipeline/lot_follow``)."""
    from auto_patch_v2.constraints.agp_level import hung
    from auto_patch_v2.geom.authored_ground import Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.constraints import ConstraintSet, Pin, Source
    from auto_patch_v2.pipeline.lot_follow import lot_follow_rewrite
    law = Law.for_airport(ICAO)
    ring = ((0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0))
    at = [*ring, (-9.0, -9.0), (49.0, -9.0), (49.0, -0.7), (-9.0, -0.7), (20.0, 60.0)]
    pad = Shape("pad", 7, 1, ring, (10.0,) * 4)

    def world(shapes=(pad,), stated=False, strip=(4, 5, 6, 7), bridges=()):
        faces = {0: SimpleNamespace(id=0, role="object_pad", ref="p", ring=(0, 1, 2, 3), holes=()),
                 1: SimpleNamespace(id=1, role="graded_strip", ref="s", ring=strip, holes=()),
                 2: SimpleNamespace(id=2, role="graded_strip", ref="n", ring=(3, 2, 8), holes=())}
        return SimpleNamespace(
            faces=faces, ring_vertices=list, authored_shift={7: 0.0}, road_terrace=None,
            lot_ground=None, islands=(),
            vertices={v: SimpleNamespace(xy=p, dem_z=10.0, incident_faces=tuple(
                k for k, f in faces.items() if v in f.ring)) for v, p in enumerate(at)},
            authored_ground=SimpleNamespace(
                stated=stated, led=(), ground=lambda: shapes, bridges=bridges, added=frozenset(s.n for s in shapes)))
    cs = ConstraintSet(pins=tuple(Pin(v, 10.0, Source("object_floor", "p", (
        "object_floor:ag7.1", "structure 7"))) for v in range(4)))
    z = [10.0] * 4 + [8.6] * 4 + [11.5]

    def low(h):
        return SimpleNamespace(z_many=lambda x, y: np.full(len(x), h))
    pm = world()
    assert hung(pm, cs, z, {}, law, low(8.6)) == {7: pytest.approx(-1.1)}
    assert hung(pm, cs, z, {}, law, low(10.0)) == {7: pytest.approx(-0.3)}
    assert hung(pm, cs, z, {7: -1.1}, law, low(8.6)) == {}
    assert hung(world(bridges={7}), cs, z, {}, law, low(8.6)) == {}
    assert hung(world(stated=True), cs, z, {}, law, low(8.6)) == {}
    assert hung(world(strip=(4, 5, 1, 0)), cs, z, {}, law, low(10.0)) == {}
    two = dataclasses.replace(pad, n=2, z=(8.7,) * 4)
    assert hung(world((pad, two)), cs, z, {}, law, low(8.6)) == {}
    got, fixed, rep = lot_follow_rewrite(pm, cs, z, law, {7: -1.1})
    assert sorted(fixed) == [4, 5, 6, 7] and rep["restood"] == {7: -1.1}
    assert [p.z for p in got.pins] == [pytest.approx(8.9)] * 4


@pytest.mark.parametrize("far", [(), (((900, 900), (910, 900), (910, 910), (900, 910)),)])
def test_the_knife_of_his_ground_is_the_ground_he_drew(world, far):
    """KPHX: ``buffer(0.0)`` of a valid union filled holes that touch its shell, which ones
    by the order of its rings: a shape far away took up to 474 m2 of roads and pavement."""
    import dataclasses as dc

    from auto_patch_v2.classify import Classification
    from auto_patch_v2.classify.roles import Cell
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.object_floor_cells import authored_ground_cells
    his = [*(_box(40, y, 50, y + 10) for y in (30, 40, 50)), ((21, 69), (22, 54), (50, 29)),
           ((41, 16), (70, 58), (62, 56)), ((10, 39), (58, 63), (28, 58)), *far]
    ap = dc.replace(world.airport, osm_ways=(), authored_ground=Ground("", "g", "", tuple(
        Shape("deck", 7, k, q, (50.0,) * len(q), (49.0,) * len(q)) for k, q in enumerate(his)),
        {}, outlines=()))
    lot = Cell(0, "groundside_pavement", "lot", _box(-50, -50, 1000, 1000), (), None, None,
               "groundside", "pavement", {})
    got = authored_ground_cells(ap, Classification((lot,), (), {}, ()),
                                Law.for_airport(ICAO), [])[0].cells
    left = sum(shapely.Polygon(c.ring, c.holes).area for c in got if c.ref.startswith("lot"))
    plan = shapely.union_all([shapely.Polygon(q) for q in his])
    assert left == pytest.approx(1050.0 ** 2 - plan.area, abs=0.5)


def test_a_run_out_ends_at_the_survey_once_the_complex_meets_the_apron(world, monkeypatch):
    """LFLL 45.692933,5.070922: the contacts with the pavement say how high a complex
    stands.  A run-out laid before they were found ended 2 m under the survey."""
    from auto_patch_v2.classify import Classification
    from auto_patch_v2.classify.roles import Cell
    from auto_patch_v2.geom.authored_ground import Ground, Shape
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.airport import OsmWay
    B = importlib.import_module("auto_patch_v2.planar.build")
    from auto_patch_v2.planar.object_floor_cells import lies_over
    law = Law.for_airport(ICAO)
    flat = 100.0 * np.ones(1)
    dem = SimpleNamespace(z_many=lambda x, _y: np.broadcast_to(flat, np.shape(x)).copy(),
                          z=lambda *_q: 100.0)
    # (2 m under the survey on three sides, on it where the apron meets it)
    his = (Shape("pad", 3, 0, _box(-20, -100, 20, 0), (90.0,) * 4),
           Shape("pad", 3, 1, _box(200, -400, 600, -100), (98.0, 100.0, 100.0, 98.0)))
    apron = Cell(1, "apron", "a", _box(600, -400, 900, -100), (), 4, "E", "airside", "", {})
    ap = dataclasses.replace(
        world.airport, dem=dem, pavements=(), runways=(), retaining_walls=(), taxi_nodes={},
        taxi_edges=(), startups=(SimpleNamespace(xy=(700.0, -200.0)),),
        osm_ways=(OsmWay(-1, "rail", ((0.0, -5.0), (0.0, 900.0)), False, {"railway": "rail"}),),
        authored_ground=Ground("", "", "", his, {}, outlines=(his[1].polygon,)))
    monkeypatch.setattr(B, "authored_ground_cells", lambda a, c, *_q: (c, [], ()))
    got = B._author_floors(ap, Classification((apron,), (), {}, ()), law, ())[0]
    g = got.authored_ground
    out, = (s for s in g.ground() if s.n in g.landings)
    bare = lies_over(got, dataclasses.replace(g, shapes=g.ground()), law)[3]
    lift = lies_over(got, g, law)[3]
    assert bare - lift > 1.0 and out.n > max(s.n for s in g.shapes if s is not out)
    assert max(out.z) + lift == pytest.approx(100.0, abs=0.05)


def test_the_houses_of_a_town_drawn_as_one_model_stand_each_on_its_own_ground(tmp_path):
    """LOWS 47.804961,13.004181: 5,743 houses in one model on one plane, begun on a hill,
    stood 8 m over the plain with their pads, and the streets climbed to each.  Each
    is a complex of its own (owner RULINGS 2026-12-24a: what lies clearly apart), and its
    walls in the model's file come down with its pad."""
    from auto_patch_v2.airport.obj8 import parse_obj8
    from auto_patch_v2.constraints.authored_ground import _tracks
    from auto_patch_v2.geom.authored_ground import ground_fit

    def rise(x, y):
        return np.where(np.abs(np.asarray(x, float)) < 60.0, 8.0, 0.0)
    at = [100.0 + 400.0 * k for k in range(6)]
    town = [q for x in at for q in ((x, 0, x + 12, 10, 6.0, "walls"), (x, 0, x + 12, 10, 0.0))]
    g, _warn, said = _native(tmp_path, rise=rise, town=(town, (0.0, 0.0)))
    p, = g.placed
    pads = [s for s in g.ground() if s.n in g.added]
    assert p.z == 108.0 and len(pads) == len({s.structure for s in pads}) == 6
    assert p.group == min(s.structure for s in pads) == 1
    assert any("town.obj is 6 complexes" in s for s in said)
    dem = SimpleNamespace(z_many=lambda x, y: 100.0 + rise(x, y))
    of = {k: m for k, (m, _s) in ground_fit(g, dem, step=1.0, pad_floor=1.0, cap=0.015,
                                                 storey=3.0).items()}
    assert of == {s.structure: pytest.approx(-8.0) for s in pads} and g.zeros() == dict.fromkeys(
        of, 108.0)
    # (the underside of a house goes with that house, whichever of them its level was read at)
    pads = sorted(pads, key=lambda s: s.polygon.bounds)
    for k in of:
        assert g.parts_of(k, [s.pts[0] for s in pads]).tolist() == [s.structure for s in pads]
    # a house moved on its own takes its walls along, the others stay
    of[pads[3].structure] = -5.0
    rec, = _tracks(g, of, lambda x, y: (y, x), None)
    entry = AG.seat_rows(g, of, {}, [rec])["dsfs"][NATIVE]
    text = "OBJECT_DEF town.obj\nOBJECT_DEF lib/tree\nOBJECT 0 0.0 0.0 0.0\nOBJECT 1 0.0 0.0 0.0"
    rows = AG.row_seats(entry, NATIVE, text)
    seats, (split,), files, stiff = AG.bent_splits(entry, rows, str(tmp_path))
    assert not stiff and seats == () and split.bodies[0].msl_z == 100.0
    # (LOWS: the lamps of 88 files at one place are a file of their own, without a triangle)
    (tmp_path / "lamps.obj").write_text("I\n800\nOBJ\n\nPOINT_COUNTS 0 0 0 0\n" + "".join(
        f"LIGHT_NAMED lamp {x + 5.0} 9.0 -5.0\n" for x in at), encoding="utf-8", newline="\n")
    lamps = tuple(dataclasses.replace(m, resource="lamps.obj") for m in rows)
    _s, _split, (lit,), stiff = AG.bent_splits(entry, lamps, str(tmp_path))
    assert not stiff and [float(ln.split()[3]) for ln in lit.text.splitlines() if ln.startswith(
        "LIGHT_NAMED")] == [12.0 if x == at[3] else 9.0 for x in at]
    # (HECA 30.115707,31.385191: a radar that turns, in one of a model's 199 files, held the
    # city to one height: it goes up and down with the house it stands on, about its own axis)
    turns = "".join(f"ANIM_begin\nANIM_trans {x + 5.0} 9 -5 {x + 5.0} 9 -5\nANIM_rotate 0 1 0 0 "
                    "90 a\nTRIS 0 3\nANIM_end\n" for x in (at[1], at[3]))
    (tmp_path / "radar.obj").write_text(
        "I\n800\nOBJ\n\nPOINT_COUNTS 3 0 0 3\n" + "".join(
            f"VT {x} {y} 0 0 0 1 0 0\n" for x, y in ((-2, 0), (2, 0), (0, 3)))
        + "IDX 0\nIDX 1\nIDX 2\n" + turns, encoding="utf-8", newline="\n")
    _s, _split, (radar,), stiff = AG.bent_splits(entry, tuple(dataclasses.replace(
        m, resource="radar.obj") for m in rows), str(tmp_path))
    (tmp_path / "bent.obj").write_text(radar.text, encoding="utf-8", newline="\n")
    drawn = [parse_obj8(str(tmp_path / f), at_rest=True) for f in ("radar.obj", "bent.obj")]
    was, now = (g.vertices[g.solid].reshape(-1, 3) for g in drawn)
    assert not stiff and np.allclose(now - was, [(0, 0, 0)] * 3 + [(0, 3, 0)] * 3, atol=0.002)
    (tmp_path / "cut.obj").write_text(files[0].text, encoding="utf-8", newline="\n")
    v = parse_obj8(str(tmp_path / "cut.obj")).vertices
    for x in at:
        mine = v[(v[:, 0] >= x - 1.0) & (v[:, 0] <= x + 13.0)]
        assert np.ptp(mine[:, 1]) == pytest.approx(6.0, abs=0.002)
        assert mine[:, 1].min() == pytest.approx(3.0 if x == at[3] else 0.0, abs=0.002)


@pytest.mark.parametrize("high", [8.0, 2.0])
def test_a_track_drawn_in_one_piece_with_its_stations_tilts_between_them(tmp_path, high):
    """HECA 30.12250,31.40275 (owner RULINGS 2026-12-04c: a long thin connector joins no
    buildings): the people mover held Terminal 1 to a hall 20 m up the slope.  Each stands
    on its own ground, the track runs from the one to the other without a step; less than a
    storey apart they stay one."""
    from auto_patch_v2.constraints.authored_ground import _tracks

    def rise(x, y):
        return np.clip((np.asarray(x, float) - 60.0) / 280.0, 0.0, 1.0) * high
    ends = [q for x in (0, 340) for q in ((x, 0, x + 60, 40, 9.0, "walls"),
                                          (x, 0, x + 60, 40, 0.0), (x, 0, x + 60, 40, 9.0))]
    pier = [(200, 17, 206, 23, 8.0, "walls"), (200, 17, 206, 23, 0.0)]
    g, *_said = _native(tmp_path, rise=rise, mover=(
        [*ends, *pier, (59, 17, 341, 23, 8.0)], (0.0, 0.0)))
    if high < 3.0:
        assert g.tracks == ()
        return
    bend, = g.tracks
    a, b = np.unique(bend.parts).tolist()
    if bend.part_at((30.0, -20.0))[0] != a:
        a, b = b, a
    moves, grade = bend.between({a: 0.0, b: 8.0})
    x = np.arange(1.0, 400.0)
    got = bend.at(np.c_[x, 0.0 * x - 20.0], moves)
    assert got[:58] == pytest.approx(0.0) and got[342:] == pytest.approx(8.0)
    assert np.abs(np.diff(got)).max() < 0.1 and grade == pytest.approx(8.0 / 280.0, rel=0.05)
    # (its piers are on no ground of ours, and what is under it is at neither's height)
    assert not [s for s in g.shapes if s.polygon.intersects(shapely.box(70, -40, 330, 0))]
    assert g.tilts(a, (200.0, -20.0)) and not g.tilts(a, (30.0, -20.0))
    rec, = _tracks(g, {a: 0.0, b: 8.0}, lambda x, y: (y, x), None)
    assert rec["grade"] == pytest.approx(grade, abs=1e-4)


def _solid(x, y, long, wide, high, foot=0.0):
    """A solid of a model (:func:`model`; ``y`` north): its walls, its roof and its floor."""
    return [(x, -y - wide, x + long, -y, foot + high, foot), (x, -y - wide, x + long, -y, foot)]


def test_only_buildings_get_pads_and_the_rest_sits_on_our_ground(tmp_path):
    """Owner 2026-12-31: "we should be grading airside pavement and building pads, most other
    objects just sit on the graded pavement or terrain so should not be getting their own
    pads."  MEASURED HECA: 2,777 pads of ours.  One model of a hall, a guard house, parked
    cars and a fence, on ground that rises 4 %: the two buildings stand level on a pad each,
    each car is on the ground at its place and the fence follows it."""
    from auto_patch_v2.constraints.authored_ground import _tracks
    cars = [(60.0 + 8.0 * k, 40.0 + 12.0 * m) for k in range(6) for m in range(4)]
    lot = [q for x, y in cars for q in _solid(x, y, 4.0, 2.0, 1.5, 0.1)]

    def rise(x, y):
        return 0.04 * np.asarray(x, float)

    def ours(xy):
        return 100.0 + rise(*np.asarray(xy).T)
    g, *_said = _native(tmp_path / "a", rise=rise, site=([
        *_solid(0, 0, 40, 20, 8.0), *_solid(200, 0, 5, 5, 3.0), *lot,
        *_solid(0, 100, 300, 0.2, 2.5)], (0.0, 0.0)))
    pads = [s for s in g.ground() if s.n in g.added]
    assert sorted(round(s.polygon.area) for s in pads) == [pytest.approx(25, abs=12),
                                                           pytest.approx(800, abs=65)]
    assert len({s.structure for s in pads}) == 2
    b, = g.tracks
    rec, = _tracks(g, dict.fromkeys(np.unique(b.parts).tolist(), 0.0), lambda x, y: (y, x), ours)
    moves = np.array(rec["moves_mm"]) / 1000.0
    for x, y in cars:
        at = b.at([(x + 0.5, y + 1.0), (x + 3.5, y + 1.0)], moves)
        assert at == pytest.approx([rise(x + 2.0, y) - 0.1] * 2, abs=0.05)
        assert g.tilts(b.structure, (x + 2.0, y + 1.0))
    x = np.arange(5.0, 300.0, 5.0)
    assert b.at(np.c_[x, 0.0 * x + 100.1], moves) == pytest.approx(rise(x, 0.0), abs=0.08)
    # (a sheet of nothing but cars: no pad, no level, each car on the ground)
    g, *_said = _native(tmp_path / "b", rise=rise, lot=(lot, (0.0, 0.0)))
    b, = g.tracks
    rec, = _tracks(g, dict.fromkeys(np.unique(b.parts).tolist(), 0.0), lambda x, y: (y, x), ours)
    assert not [s for s in g.shapes if s.z] and len(b.low) == len(cars)
    assert b.at([(x + 2.0, y + 1.0) for x, y in cars], np.array(rec["moves_mm"]) / 1000.0
                ) == pytest.approx([rise(x + 2.0, y) - 0.1 for x, y in cars], abs=0.05)


def test_a_house_outside_the_airport_sits_on_the_terrain_without_a_pad(tmp_path):
    """MEASURED LOWS 47.804961,13.004181 (2026-12-31): 3,458 houses of a city, one model, were
    given a pad each.  Of three alike, the one on the airport's own ground and the one on a
    slope keep theirs; the third is as it was drawn, on the terrain at its place."""
    from auto_patch_v2.constraints.authored_ground import _tracks

    def rise(x, y):
        x = np.asarray(x, float)
        return np.interp(x, [0, 300, 400, 1000], [0.0, 0.0, 5.0, 5.0]) + 0.1 * np.clip(
            x - 700.0, 0.0, 100.0)
    town = [q for x in (0, 500, 720) for q in _solid(x, 0, 20, 100, 8.0)]
    own = shapely.box(-50, -50, 100, 150)
    g, *_said = _native(tmp_path, rise=rise, own=own, town=(town, (0.0, 0.0)))
    assert {int(s.polygon.centroid.x) for s in g.shapes if s.n in g.added} == {10, 730}
    # (nor is the next house fitted to the floor of it: LOWS 47.802322,12.978357)
    assert {int(s.polygon.centroid.x) for s in g.uncut} == {10, 730}
    b, = g.tracks
    rec, = _tracks(g, dict.fromkeys(np.unique(b.parts).tolist(), 0.0), lambda x, y: (y, x),
                   lambda xy: 100.0 + rise(*np.asarray(xy).T))
    assert b.at([(502.0, 5.0), (518.0, 95.0)], np.array(rec["moves_mm"]) / 1000.0
                ) == pytest.approx([5.0, 5.0], abs=0.05)


def test_the_glass_of_a_tower_and_the_parts_of_a_bus_stay_together(tmp_path):
    """MEASURED KMSO 46.9142,-114.0922: the glass of a tower is a model of its own, each pane a
    thing; none is set down on the ground alone.  Nor is a bus' mirror, off its body."""
    def rise(x, y):
        return 0.04 * np.asarray(x, float)
    glass = [q for x in range(1, 40, 6) for q in _solid(x, 10, 4.0, 0.1, 3.0, 5.0)]
    bus = [*_solid(0, 0, 12, 2.5, 3.2, 0.2), (12.4, -1, 12.8, 0, 1.9), (12.4, -1, 12.8, 0, 1.5)]
    g, *_said = _native(tmp_path, rise=rise, hall=(_solid(0, 0, 40, 20, 8.0), (0.0, 0.0)),
                        glass=(glass, (0.0, 0.0)), bus=(bus, (100.0, 0.0)))
    assert {p.name for p in g.placed} == {"hall.obj"} and g.tracks == ()


def test_a_net_of_roads_is_not_set_down_by_a_slab_in_it(tmp_path):
    """KSEA 47.465034,-122.300195: the access roads of a terminal, 1,720 m of bridges in one
    model, went 15 m down with four slabs of 23 to 127 m2, our ground dug under them.  A net
    larger than any aircraft that no floor carries keeps its author's height."""
    from auto_patch_v2.constraints.authored_ground import _tracks
    deck = [(0, -8, 400, 0, 7.0), (0, -8, 400, 0, 6.0), (192, -200, 200, 0, 7.0),
            (192, -200, 200, 0, 6.0)]
    piers = [q for x in range(10, 400, 30) for q in _solid(x, 2, 1.0, 4.0, 6.0)]
    g, *_said = _native(tmp_path, rise=lambda x, y: np.where(np.asarray(y) > 300.0, 2.0, 0.0),
                        site=([*deck, *piers, *_solid(20, 1, 6, 6, 6.0), *_solid(320, 1, 6, 6, 6.0),
                               *_solid(0, 400, 60, 30, 9.0), *_solid(100, 400, 60, 30, 9.0)],
                              (0.0, 0.0)))
    b, = g.tracks
    pads = [s.polygon for s in g.ground() if s.n in g.added]
    assert len(pads) == 2 and min(q.bounds[1] for q in pads) > 390.0
    assert [z != z for z, _along in b.low] == [True]
    rec, = _tracks(g, dict.fromkeys(np.unique(b.parts).tolist(), 2.0), lambda x, y: (y, x),
                   lambda xy: np.full(len(xy), 80.0))
    got = b.at([(100.0, 4.0), (196.0, 100.0), (30.0, 415.0)], np.array(rec["moves_mm"]) / 1000.0)
    assert got.tolist() == [0.0, 0.0, 2.0]


def test_only_what_touches_is_one_complex(tmp_path):
    """Owner RULINGS 2026-12-24a: a large complex keeps its author's heights with one
    change.  Halls that touch, or that another model of the pack ties in, are one; one
    across a street of 15 m follows its own ground (2026-12-31a)."""
    def rise(x, y):
        return np.where(np.abs(np.asarray(x, float)) < 60.0, 8.0, 0.0)

    def halls(*xs):
        return [q for x in xs for q in ((x, 0, x + 40, 20, 8.0, "walls"), (x, 0, x + 40, 20, 0.0))]
    g, *_said = _native(tmp_path / "a", rise=rise, terminal=(
        halls(0, 40, 95, 175), (0.0, 0.0)), link=(halls(0), (135.0, 0.0)))
    assert len(g.pads) == len({s.structure for s in g.shapes}) == 3
    apart, *_said = _native(tmp_path / "b", rise=rise, terminal=(halls(0, 40, 95, 175), (0.0, 0.0)))
    assert len({s.structure for s in apart.shapes}) == 3
    # (HECA 30.124402,31.405597: a city 2.5 km across was one along its fences: one beside
    # two of them ties neither to the other, and alone it is no complex)
    fence = [(145, 10, 165, 10.3, 3.0, "walls"), (145, 10, 165, 10.3, 0.0)]
    for name, more, n in (("f", halls(0, 40, 95, 175), 3), ("g", [], 0)):
        g, *_said = _native(tmp_path / name, rise=rise, terminal=([*more, *fence], (0.0, 0.0)))
        assert len({s.structure for s in g.shapes if s.polygon.area > 100.0}) == n
    # (LOWS 47.794931,12.998469: walls whose roof is another file's have a pad, but no plan)
    from auto_patch_v2.airport.authored_links import _parted
    hall = [shapely.box(x, 0, x + 40, 20) for x in (0, 90)]
    pads = [SimpleNamespace(polygon=q) for q in (*hall, shapely.box(40, 0, 90, 1))]
    of = [whose[tree.nearest([s.polygon for s in pads])].tolist() for n in (2, 3)
          for whose, _held, tree in [_parted(np.array(hall), np.arange(2), pads[:n], 7, 1, n)]]
    assert sorted(of[0][:2]) == [1, 7] and of[1] == [1, 1, 1]
    # GEML 35.283867,-2.960566: which floor of a house on a hillside its ground is at, its
    # author's height says alone: it moves as the halls do, but where an apron meets it
    from auto_patch_v2.geom.authored_ground import Shape, ground_fit
    dem = SimpleNamespace(z_many=lambda x, y: 100.0 + rise(x, y))
    g, *_said = _native(tmp_path / "d", rise=rise, terminal=(
        [*halls(0, 40), (175, 0, 195, 20, 0.0, "walls"), (175, 0, 195, 20, 0.0),
         (195, 0, 215, 20, 0.0, -6.0), (195, 0, 215, 20, -6.0)], (0.0, 0.0)))
    hall, *_steps = sorted(g.shapes, key=lambda s: s.polygon.bounds)
    slope, = {s.structure for s in _steps}
    assert hall.structure != slope and {float(min(s.z)) for s in _steps} == {108.0, 101.5}
    for more, off in ((), 0.0), ((Shape("contact", slope, 99, ((215.0, 0.0), (215.0, -20.0)), (
            101.5, 101.5), meets="airside"),), -1.5):
        fit = ground_fit(dataclasses.replace(g, shapes=(*g.shapes, *more)), dem, step=1.0,
                         pad_floor=1.0, cap=0.015, storey=3.0)
        assert (fit[hall.structure][0], fit[slope][0]) == (0.0, off)


def test_a_basin_in_a_complex_does_not_say_how_high_it_stands(tmp_path):
    """LFLL 45.7037,5.0794: yards round two basins stand on their own ground, 12 m over the
    zero of their model.  With the basins' floors read, the complex had floors a storey apart
    and moved as the halls far off do: all of it, and our ground beside it, 10 m down."""
    from auto_patch_v2.geom.authored_ground import ground_fit, is_sunken
    from auto_patch_v2.law import Law
    from auto_patch_v2.law.tables import ground_fit_figures

    def rise(x, y):
        return np.where(np.asarray(x, float) > 30.0, 5.0, 0.0)
    halls = [q for x in (-200, -160) for q in (
        (x, 0, x + 40, 60, 8.0, "walls"), (x, 0, x + 40, 60, 0.0))]
    yard = [(75, 0, 135, 15, 0.0), (75, 45, 135, 60, 0.0), (75, 15, 90, 45, 0.0),
            (120, 15, 135, 45, 0.0)]
    dem = SimpleNamespace(z_many=lambda x, y: 100.0 + rise(x, y))
    for name, basin in ("a", []), ("b", [(90, 15, 120, 45, -10.0)]):
        g, *_said = _native(tmp_path / name, rise=rise, site=([*halls, *yard, *basin], (0.0, 0.0)))
        east = [s for s in g.shapes if s.kind == "pad" and s.polygon.bounds[0] > 0.0]
        one, = {s.structure for s in east}
        west, = {s.structure for s in g.shapes if s.polygon.bounds[2] < 0.0}
        assert (min(min(s.z) for s in east) < 95.0) == bool(basin)
        fit = ground_fit(g, dem, **ground_fit_figures(Law.for_airport(ICAO)))
        assert fit[one][0] - fit[west][0] == pytest.approx(5.0, abs=0.1)
    # (a floor the survey follows down is a level the complex stands on)
    assert [is_sunken(-10.0, z, 3.0) for z in (0.0, -4.0, -6.0)] == [True, True, False]
    assert not is_sunken(-2.0, 0.0, 3.0)


def test_two_models_of_one_building_keep_their_authors_storey(tmp_path):
    """KLAX 33.94384,-118.40997, LFPG 49.0050,2.5900 (owner RULINGS 2026-12-24a): a
    terminal's road floor, a storey and more under its hall in another model, went up to the
    apron on its own.  It moves as the hall does, before and after the airside is solved.  A
    fence that runs into two buildings joins neither, nor is one 2 m off part of either."""
    from auto_patch_v2.constraints.agp_level import restand
    from auto_patch_v2.geom.authored_ground import Shape, ground_fit, leads
    from auto_patch_v2.law import Law
    from auto_patch_v2.law.tables import ground_fit_figures
    from auto_patch_v2.model.constraints import Band, ConstraintSet, Source
    from auto_patch_v2.model.structures import MODELS_CONTACT
    fig = ground_fit_figures(Law.for_airport(ICAO))

    def rise(x, y):
        return np.where(np.asarray(x) > 79.0, -9.0, np.where(np.asarray(x) > 38.0, -5.0, 0.0))
    steps = [*HALL, (40, 0, 80, 20, 8.0, -4.0), (40, 0, 80, 20, -4.0)]
    g, *_said = _native(tmp_path / "a", rise=rise, hall=(HALL, (0.0, 0.0)),
                        road=(steps, (39.0, 0.0)))
    assert g.one == ((1, 2),) and g.led == () and {p.group: p.z for p in g.placed} == {
        1: 100.0, 2: 95.0}

    def met(*edges):
        """``g`` with aircraft pavement, 100 up, along each ``(structure, x, its height, m)``."""
        return dataclasses.replace(g, shapes=(*g.shapes, *(Shape(
            "contact", k, 90 + n, ((x, 0.0), (x, m)), (z, z), meets="pad")
            for n, (k, x, z, m) in enumerate(edges))))

    def fit(ground):
        return {k: m for k, (m, _s) in ground_fit(ground, dem, **fig).items()}
    dem = SimpleNamespace(z_many=lambda x, y: np.full(len(x), 100.0))
    hall, dock, cellar = (1, 0.0, 100.0, 20.0), (2, 79.0, 95.0, 10.0), (2, 119.0, 91.0, 6.0)
    both = met(hall, dock, cellar)
    assert fit(both) == {1: 0.0, 2: 5.0} and leads(both, dem, **fig) == ((2, 1),)
    one = dataclasses.replace(both, led=leads(both, dem, **fig))
    assert fit(one) == {1: 0.0, 2: 0.0}
    cs = ConstraintSet(bands=tuple(Band(v, z, z, Source("object_floor", MODELS_CONTACT, (
        f"object_floor:ag{k}.1",))) for v, k, z in ((1, 1, 100.0), (2, 2, 95.0))))
    for ground, by in ((both, {1: -0.5, 2: 5.0}), (one, {1: -0.5, 2: -0.5})):
        assert restand(SimpleNamespace(authored_ground=ground), cs, {1: 99.5, 2: 100.0})[1] == by
    # (RJTT: a taxiway's bridge, all its edge on the pavement at one level, stands there;
    # KATL 33.63816,-84.44449: a garage of one level has no two grounds to choose from)
    assert leads(met(hall, dock), dem, **fig) == ()
    flat = dataclasses.replace(both, shapes=tuple(
        s for s in both.shapes if s.structure == 1 or s.kind == "contact" or min(s.z) > 94.0))
    assert fit(flat)[2] == 5.0 and leads(flat, dem, **fig) == ()
    fence = [(0, 0, 100, 0.3, 3.0, "walls"), (0, 0, 100, 0.3, 0.0)]
    g, *_said = _native(tmp_path / "b", rise=rise, hall=(HALL, (0.0, 0.0)), far=(HALL, (
        80.0, 0.0)), fence=(fence, (10.0, 5.0)), beside=(HALL, (0.0, 23.0)))
    # (a fence has no pad of ours: owner 2026-12-31)
    assert len({s.structure for s in g.ground()}) == 3 and g.one == ()


@pytest.mark.parametrize("outside", [False, True])
def test_a_road_beside_the_houses_of_a_town_drawn_as_one_model_has_no_step(
        patch, monkeypatch, tmp_path, outside):
    """The same through the build: a street 1 m from six houses over 2 km, the model begun
    on a hill 8 m over them (LOWS: 1,004 steps, 87 % of them beside such a house); on the
    airport's own ground, and ``outside`` it, where they have no pad."""
    import importlib
    load = importlib.import_module("auto_patch_v2.airport.load")
    from auto_patch_v2.airport import dem
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.airport import OsmWay
    from auto_patch_v2.pipeline.publication import way_profiles
    from auto_patch_v2.verify.way_step import read_ways
    from test_underside_grid import model
    objects = pack(tmp_path, None) / "objects"
    objects.mkdir()
    model(objects / "m0.obj", *(q for x in range(100, 2101, 400) for q in (
        (x, 150, x + 12, 160, 6.0, "walls"), (x, 150, x + 12, 160, 0.0))))

    def hill(to_xy):
        x, y = to_xy(20.0, 10.0)
        return Dem(((x - 30.0, y - 30.0, x + 30.0, y + 30.0, 8.0),))

    def street(to_xy):
        x, y = to_xy(20.0, 10.0)
        yield OsmWay(-10, "airport_small_roads", (
            (x + 40.0, y - 164.0), (x + 2180.0, y - 164.0)), False, {"highway": "service"})
    patch.setattr(dem, "DemSampler", lambda fr, *_a, **_k: hill(fr.transformers()[0]))
    if not outside:                             # (``patch`` is the whole module's)
        monkeypatch.setattr(load, "_own_extent", lambda *_a: shapely.box(-1e4, -1e4, 1e4, 1e4))
    w = build(tmp_path, patch, doc=None, dem=hill, roads=street)
    g, law = w.airport.authored_ground, Law.for_airport(ICAO)
    pads = [s for s in g.ground() if s.n in g.added]
    assert len(pads) == len({s.structure for s in pads}) == 6 * (not outside)
    for s in pads:
        stands = s.z[0] + w.pm.authored_shift[s.structure]
        assert stands == pytest.approx(FIELD, abs=0.5)
        assert all(z == pytest.approx(stands, abs=0.1)
                   for z in w.on(s.polygon.buffer(-0.5), ("object_pad",), 0.0).values())
    profiles = way_profiles(w.pm, w.z, w.airport, law)
    assert profiles
    steps, _rail = read_ways(profiles, law, w.airport.frame.transformers()[1])
    assert not steps

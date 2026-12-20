"""A pack's AUTHORED GROUND, schema 2 (owner 2026-12-20; spec
``msfs-terrain-schema2-20261220.md`` §6.1): the converter's made-up airport
built end to end on a flat DEM, as shipped and with one thing changed."""
from __future__ import annotations

import copy
import json

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport import authored_ground as AG
from authored_world import DSF, FIELD, ICAO, Dem, box, build, document, pack, sha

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
        assert all(z == pytest.approx(EDGE, abs=0.005) for z in on.values())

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
    assert world.res.report["rebake_plan"]["counts"]["placements"] == 0
    for r in world.res.constraints.rows():
        if any(str(k).startswith("object_floor:ag") for k in getattr(r.source, "keys", ())):
            assert r.source.generator == "object_floor"


def test_what_is_not_met_is_said(world):
    """(8)"""
    rec = world.res.report["authored_ground"]
    assert rec["unmet"] == [] and rec["road_contacts_no_road"] == []
    assert any(n.startswith("authored_edge_no_wall") and "10.00117" in n for n in rec["notes"])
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
    """(D) an apron meets pad 102's north edge: structure 2 moves to it, not
    to the ground round its pads."""
    doc = document()
    doc["features"].append(_feature("contact", 2, [[20.00025, 10.000750405, 102.0],
                                                   [20.00105, 10.000750405, 102.0]],
                                    meets="airside"))
    apt = _apt(APRON)
    w = build(tmp_path, patch, doc=doc, apt=apt,
              dem=lambda to_xy: Dem(box(to_xy, north=10.00074)))
    assert w.pm.authored_shift[2] == pytest.approx(S1, abs=0.03)
    s = w.pm.authored_shift[2]
    on = w.on(w.at("contact", 2).line, AIR)
    assert len(on) >= 2 and all(z == pytest.approx(102.0 + s, abs=0.005) for z in on.values())
    assert _zs(w, _faces(w, "object_floor:ag2.2"))[-1] == pytest.approx(104.0 + s, abs=0.001)


def _apt(more: str) -> str:
    from authored_world import FIX
    text = (FIX / "Earth nav data" / "apt.dat").read_text(encoding="utf-8")
    return text.replace("1201 10.001175334 19.998359464", more + "1201 10.001175334 19.998359464",
                        1)


def test_a_tie_takes_the_ground():
    """(E) structure 2's two routes ask 0 and 2 m of it, at any height between
    the same: the point of the interval nearest the ground's own fit.
    Structure 1's one lawful place stays its own."""
    from auto_patch_v2.constraints.authored_ground import _lean, _Net
    net = _Net(np.array([1, 2]), np.array([100.0, 100.0]), np.array([40.0, 40.0]),
               np.array([0, 0, 1, 1]), np.full(4, -1), np.arange(4),
               np.array([100.0, 100.0, 1000.0, 1000.0]), np.array([1.5, 1.5, 15.0, 15.0]))
    z = np.array([100.0, 102.0, 100.0, 102.0])
    for ground, want in ((0.7, 0.7), (3.0, 2.0), (-9.0, 0.0)):
        of, slack, grade = _lean(net, z, {1: 0.0, 2: ground})
        assert of[1] == pytest.approx(1.0, abs=1e-3) and of[2] == pytest.approx(want, abs=1e-3)
        assert slack < 1e-5 and grade == pytest.approx(0.01, abs=1e-6)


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


def test_an_older_file_builds_as_a_pack_without_one(patch, tmp_path, bare, capsys):
    """(G)"""
    doc = document()
    doc["schema"] = "xptb.authored_ground/1"
    w = build(tmp_path, patch, doc=doc)
    assert "export the pack again" in capsys.readouterr().out
    assert w.airport.authored_ground is None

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


def test_a_taxi_route_over_a_floor_with_no_deck_is_a_lid(patch, tmp_path):
    """The pavement stays whole, the floor ends at its edge on either side, and
    the place is named."""
    doc = document()
    doc["features"] = [f for f in doc["features"] if f["properties"]["kind"] not in
                       ("deck", "portal") and f["properties"].get("meets") != "airside"]
    w = build(tmp_path, patch, doc=doc)
    notes = w.res.report["authored_ground"]["notes"]
    lid = [n for n in notes if n.startswith("authored_floor_under_taxi_route")]
    assert len(lid) == 1 and "(A)" in lid[0] and "10.0011" in lid[0]
    floor = w.at("floor", 1).polygon
    paved = shapely.union_all([shapely.Polygon([w.pm.vertices[v].xy for v in
                                                w.pm.ring_vertices(f.ring)])
                               for f in w.pm.faces.values() if f.role in AIR])
    assert paved.intersection(floor).area == pytest.approx(30.0 * 40.0, rel=0.03)
    z = [float(w.z[v]) for f in w.pm.faces.values() if f.role in AIR
         for v in w.pm.ring_vertices(f.ring)]
    assert min(z) > FIELD - 0.5
    assert any(n.startswith("authored ground: authored_floor_under_taxi_route")
               for n in w.res.report["warnings"])


def test_both_tiles_build_on_one_record(patch, tmp_path):
    """(9) the second build of the airport reads the first's shifts."""
    a = build(tmp_path / "a", patch, cache=tmp_path / "mod", verify=False)
    b = build(tmp_path / "b", patch, cache=tmp_path / "mod", verify=False)
    said = [next(ln for ln in w.lines if "[shifts " in ln) for w in (a, b)]
    assert "[shifts WROTE]" in said[0] and "[shifts READ]" in said[1]
    assert a.pm.authored_shift == b.pm.authored_shift

"""THE SKIRT (owner 2026-12-11, #2434; 2026-12-23i/23k; ``emit/fall_skirt``):
from a taxiway, apron or road edge off the ground the ground slopes at
``zones.adjacent_ground.fall_skirt_slope`` to a toe ON the DEM, down or up (a
runway zone's edge only down); steeper where there is no room, never over a
road; no solver row."""
from __future__ import annotations

import dataclasses as _dc
import math
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
import shapely
from auto_patch_v2.emit.fall_skirt import (
    SKIRT_PREFIX,
    SkirtReport,
    _in_the_way,
    with_fall_skirt,
    with_pad_kerbs,
)
from auto_patch_v2.emit.osm_adapter import render_patch_body
from auto_patch_v2.emit.surface import GradedSurface, SurfaceBreakline, SurfaceFace, SurfaceVertex
from auto_patch_v2.geom.authored_ground import Shape
from auto_patch_v2.law import Law

LAW = Law.for_airport("KBIL")
_REF = "adjacent_ground:runway:3:zone2#0"


def _ll(x: float, y: float) -> tuple[float, float]:
    """A metre is 1e-5 degrees of either axis."""
    return (45.5 + 1e-5 * y, 10.5 + 1e-5 * x)


def _xy(ll) -> tuple[float, float]:
    return ((ll[1] - 10.5) * 1e5, (ll[0] - 45.5) * 1e5)


def _frame():
    return NS(transformers=lambda: ((lambda lon, lat: _xy((lat, lon))), _ll))


def _airport(ground, ways=()):
    return NS(frame=_frame(), dem=NS(z=ground), runways=(), osm_ways=tuple(ways),
              retaining_walls=(), buildings=())


def _rects(*rects, breaklines=()) -> GradedSurface:
    """One face per ``(x0, x1, z, role, ref)``, ``y`` 0..100."""
    verts, faces = [], []
    for k, (x0, x1, z, role, ref) in enumerate(rects):
        verts += [SurfaceVertex(4 * k + i, _ll(x, y), z) for i, (x, y) in
                  enumerate(((x0, 0.0), (x1, 0.0), (x1, 100.0), (x0, 100.0)))]
        faces.append(SurfaceFace(k, role, ref, tuple(range(4 * k, 4 * k + 4)), (),
                                 "airside", 3, "B"))
    return GradedSurface("ZZZZ", "faa", (0.0, 0.0), "", 11, tuple(verts), tuple(faces),
                         tuple(breaklines), {})


def _square(z: float, role: str = "graded_strip", ref: str = _REF) -> GradedSurface:
    return _rects((0.0, 100.0, z, role, ref))


def _skirts(s: GradedSurface):
    return [f for f in s.faces if f.ref.startswith(SKIRT_PREFIX)]


def test_a_crest_over_flat_ground_falls_to_it_at_the_skirt_slope():
    rep = SkirtReport()
    out = with_fall_skirt(_square(5.0), _airport(lambda x, y: 0.0), LAW, rep)
    slope = float(LAW.tables.zones.adjacent_ground.fall_skirt_slope)
    assert len(_skirts(out)) == 4 and rep.faces == 4 and rep.toes == 4 * 20
    for v in out.vertices[4:]:
        assert v.z == 0.0                                   # the toe is ON the DEM
        out_m = max(max(-c, c - 100.0) for c in _xy(v.ll))       # across the nearest edge
        assert out_m == pytest.approx(5.0 / slope, abs=0.05)
    assert all(f.role == "graded_strip" for f in _skirts(out))
    assert [v.z for v in out.vertices[:4]] == [5.0] * 4     # the zone is not touched


def test_under_the_bar_nothing_is_drawn():
    s = _square(0.3)
    assert with_fall_skirt(s, _airport(lambda x, y: 0.0), LAW) is s


def test_a_runway_zone_edge_below_the_ground_keeps_straight_to_dem():
    s = _square(5.0)
    assert with_fall_skirt(s, _airport(lambda x, y: 9.0), LAW) is s


def test_an_escarpment_the_line_never_meets_keeps_straight_to_dem():
    def cliff(x, y):     # the ground falls away at 50 % outside the square
        d = max(-x, x - 100.0, -y, y - 100.0, 0.0)
        return 4.0 - 0.5 * d
    rep = SkirtReport()
    s = _square(5.0)
    assert with_fall_skirt(s, _airport(cliff), LAW, rep) is s
    assert rep.left_m == pytest.approx({"no toe on the ground": 400.0}) and rep.faces == 0


def _toes_of(out, crest):
    """``(x, y, z)`` of the toes of the skirt face on the ``crest`` edge."""
    at = {v.id: v for v in out.vertices}
    side = next(f for f in _skirts(out) if crest <= set(f.ring))
    return [(*_xy(at[v].ll), at[v].z) for v in side.ring if v not in crest]


@pytest.mark.parametrize("ways,y", [({"highway": "service"}, 114.0), ({"railway": "rail"}, 114.0)])
def test_a_road_or_rail_beside_the_crest_is_met_short_of_it_and_never_skirted_over(ways, y):
    road = NS(tags=ways, points=((-200.0, y), (300.0, y)))
    out = with_fall_skirt(_square(5.0), _airport(lambda x, y: 0.0, [road]), LAW,
                          rep := SkirtReport())
    # 20 m of run and no room for it: the ground is met on this side of the road
    toes = _toes_of(out, {2, 3})
    assert all(z == 0.0 for _x, _y, z in toes) and 101.0 < max(t[1] for t in toes) < y - 1.0
    assert rep.left_m == {}


@pytest.mark.parametrize("role,ref,falls", [
    ("graded_strip", "adjacent_ground:taxi:F:zone2#0", True), ("stub", "pav1", True),
    ("apron", "pav2", True), ("service_road", "route3", True),
    ("groundside_pavement", "pav4", True), ("parking_lot", "pav5", False),
    ("object_pad", "object_floor:1", False), ("building", "building6", False),
    ("graded_strip", "adjacent_ground:wall:7", False)])
def test_every_taxiway_apron_and_road_edge_is_a_crest_and_no_pad(role, ref, falls):
    s = _square(5.0, role, ref)
    out = with_fall_skirt(s, _airport(lambda x, y: 0.0), LAW)
    assert len(_skirts(out)) == (4 if falls else 0)
    assert out.vertices[:4] == s.vertices and out.faces[:1] == s.faces


def test_a_road_falls_away_beside_its_own_mapped_line_and_not_across_its_end():
    road = NS(tags={"highway": "service"}, points=((3.0, -50.0), (3.0, 150.0)))
    out = with_fall_skirt(_rects((0.0, 6.0, 3.0, "service_road", "route1")),
                          _airport(lambda x, y: 0.0, [road]), LAW)
    assert [set(f.ring) & {0, 1, 2, 3} for f in _skirts(out)] == [{1, 2}, {0, 3}]


def test_two_edges_facing_over_a_low_gap_never_cross():
    s = _rects((0.0, 50.0, 5.0, "apron", "a"), (80.0, 130.0, 3.0, "apron", "b"))
    out = with_fall_skirt(s, _airport(lambda x, y: 0.0), LAW, rep := SkirtReport())
    # 20 m and 12 m of run in a 30 m gap: the shorter one is drawn first, the other meets it
    assert max(t[2] for t in _toes_of(out, {4, 7})) == 0.0
    assert min(t[0] for t in _toes_of(out, {4, 7})) == pytest.approx(68.0, abs=0.05)
    assert max(t[0] for t in _toes_of(out, {1, 2})) <= 67.5
    assert rep.left_m == {}


def test_no_bank_steeper_than_the_steepest_fill_stands_for_a_wall():
    road = NS(tags={"highway": "service"}, points=((-200.0, 107.0), (300.0, 107.0)))
    out = with_fall_skirt(_square(5.0), _airport(lambda x, y: 0.0, [road]), LAW,
                          rep := SkirtReport())
    assert not [f for f in _skirts(out) if {2, 3} <= set(f.ring)]
    assert rep.left_m == pytest.approx({"road or rail": 100.0})


def test_two_edges_facing_over_a_narrow_gap_are_joined_level_to_level():
    s = _rects((0.0, 50.0, 5.0, "apron", "a"), (55.0, 105.0, 4.0, "apron", "b"))
    out = with_fall_skirt(s, _airport(lambda x, y: 0.0), LAW)
    mid = [t for f in _skirts(out) for t in _toes_of(out, set(f.ring) & set(range(8)))
           if 50.0 < t[0] < 55.0 and 0.0 < t[1] < 100.0]
    assert mid and all(z in (4.0, 5.0) for _x, _y, z in mid)


@pytest.mark.parametrize("level,why", [(5.2, None), (3.0, "a face beside it at another level")])
def test_a_slit_between_two_faces_takes_no_skirt(level, why):
    s = _rects((0.0, 50.0, 5.0, "apron", "a"), (50.6, 100.0, level, "object_pad", "p"))
    out = with_fall_skirt(s, _airport(lambda x, y: 0.0), LAW, rep := SkirtReport())
    assert not [f for f in _skirts(out) if {1, 2} <= set(f.ring)]
    assert rep.left_m == pytest.approx({why: 100.0} if why else {})


@pytest.mark.parametrize("role,ref", [("graded_strip", "adjacent_ground:taxi:F:zone2#0"),
                                      ("apron", "a"), ("service_road", "route3")])
def test_an_edge_below_the_ground_rises_to_it_at_the_skirt_slope(role, ref):
    s = _square(5.0, role, ref)
    out = with_fall_skirt(s, _airport(lambda x, y: 9.0), LAW, rep := SkirtReport())
    assert len(_skirts(out)) == 4 and rep.left_m == {} and rep.max_rise_m == 4.0
    toes = _toes_of(out, {1, 2})
    assert all(z == 9.0 for _x, _y, z in toes)
    assert max(x for x, _y, _z in toes) == pytest.approx(116.0, abs=0.05)
    assert out.vertices[:4] == s.vertices and out.faces[:1] == s.faces


def test_an_edge_crossing_the_ground_falls_and_rises():
    s = _square(5.0, "apron", "a")
    out = with_fall_skirt(s, _airport(lambda x, y: 2.0 + 0.06 * y), LAW, rep := SkirtReport())
    toes = _toes_of(out, {1, 2})
    assert rep.left_m == {}
    assert all(z == pytest.approx(2.0 + 0.06 * y, abs=0.02) for _x, y, z in toes)


def test_a_bank_the_ground_itself_makes_above_a_road_keeps_its_face():
    # the ground is at the road's level behind its edge and 6 m up 1 m short of it
    out = with_fall_skirt(_square(0.0, "service_road", "r"),
                          _airport(lambda x, y: 6.0 if x > 99.0 else 0.0), LAW,
                          rep := SkirtReport())
    assert not [f for f in _skirts(out) if {1, 2} <= set(f.ring)]
    assert rep.left_m["a real drop"] >= 99.99


def test_the_edge_of_a_cut_keeps_its_wall():
    rim = SurfaceBreakline(0, "structure_rim", "tunnel1", (1, 2))
    out = with_fall_skirt(_rects((0.0, 100.0, 5.0, "apron", "a"), breaklines=[rim]),
                          _airport(lambda x, y: 0.0), LAW)
    assert len(_skirts(out)) == 3 and not [f for f in _skirts(out) if {1, 2} <= set(f.ring)]


def test_a_drop_the_ground_itself_makes_keeps_its_drop():
    # the ground is at the edge's level behind it and 5 m down 1 m short of it
    out = with_fall_skirt(_square(5.0, "apron", "a"),
                          _airport(lambda x, y: 5.0 if x < 99.0 else 0.0), LAW,
                          rep := SkirtReport())
    assert rep.left_m["a real drop"] >= 99.99
    assert not [f for f in _skirts(out) if {1, 2} & set(f.ring)]


def test_the_inner_edge_of_a_ring_falls_into_the_low_ground_it_encloses():
    s = _square(2.0, "apron", "a")
    hole = tuple(SurfaceVertex(4 + i, _ll(x, y), 2.0) for i, (x, y) in
                 enumerate(((20.0, 20.0), (80.0, 20.0), (80.0, 80.0), (20.0, 80.0))))
    s = _dc.replace(s, vertices=s.vertices + hole,
                    faces=(_dc.replace(s.faces[0], holes=((4, 5, 6, 7),)),))
    out = with_fall_skirt(s, _airport(lambda x, y: 0.0), LAW)
    inner = [f for f in _skirts(out) if set(f.ring) & {4, 5, 6, 7}]
    assert len(inner) == 4
    at = {v.id: _xy(v.ll) for v in out.vertices}
    assert all(19.99 <= c <= 80.01 for f in inner for v in f.ring for c in at[v])


def test_the_toe_follows_the_ground_between_the_edge_s_ends():
    # a gully crosses the middle of a 100 m edge: 5 m down at its ends, 8 m in it
    def ground(x, y):
        return 0.0 if abs(y - 50.0) > 20.0 else -3.0
    s = _square(5.0, "apron", "a")
    out = with_fall_skirt(s, _airport(ground), LAW)
    side = next(f for f in _skirts(out) if {1, 2} <= set(f.ring))
    at = {v.id: v for v in out.vertices}
    toes = [at[v] for v in side.ring if v not in (1, 2)]
    assert all(t.z == ground(*_xy(t.ll)) for t in toes)
    assert max(_xy(t.ll)[0] for t in toes) == pytest.approx(132.0, abs=0.05)
    assert out.vertices[:4] == s.vertices


def test_a_skirt_never_enters_a_tile_line_s_seam_band():
    # the edge x = 100 stands 15 m from a meridian: its 20 m run would cross it
    frame = NS(transformers=lambda: (
        (lambda lon, lat: _xy((lat, lon - 0.49885))),
        (lambda x, y: (_ll(x, y)[0], _ll(x, y)[1] + 0.49885))))
    s = _square(5.0, "apron", "a")
    s = _dc.replace(s, vertices=tuple(_dc.replace(v, ll=(v.ll[0], v.ll[1] + 0.49885))
                                      for v in s.vertices))
    air = _airport(lambda x, y: 0.0)
    air.frame = frame
    out = with_fall_skirt(s, air, LAW, rep := SkirtReport())
    assert rep.left_m["tile line"] >= 99.99
    assert out is s or max(v.ll[1] for v in out.vertices) < 11.0


def test_a_skirt_keeps_clear_of_a_retaining_wall():
    """KBIL ``KBIL_Wall_A1..9``: the apron's skirt climbed through the wall."""
    from shapely.geometry import box
    wall = NS(poly=box(103.0, -10.0, 104.0, 110.0))
    ap = _airport(lambda x, y: 0.0)
    ap.retaining_walls = (wall,)
    rep = SkirtReport()
    for f in _skirts(with_fall_skirt(_square(3.0), ap, LAW, rep)):
        assert f is not None
    assert rep.left_m.get("wall", 0.0) >= 99.0


# ── a pad's kerb (with_pad_kerbs) ───────────────────────────────────────

@pytest.mark.parametrize("off, why", ((1e-7, "folded"), (0.1, None)))
def test_a_skirt_whose_toe_stands_on_its_own_edge_as_written_is_not_drawn(off, why):
    """LOWS 47.8037347,13.0368598: the toe the skirt beside it gave its end stood on the
    edge; simple in metres, a self-touch in the patch, and verify refused the airport."""
    from auto_patch_v2.emit.fall_skirt import _drawn
    from shapely.geometry import Polygon
    s = _square(10.0)
    xy_of = {v.id: _xy(v.ll) for v in s.vertices}
    toes = [(20.0, -5.0, 8.0), (30.0, -off, 10.0)]
    poly = Polygon([t[:2] for t in toes] + [xy_of[1], xy_of[0]])
    assert poly.is_valid
    left = {}
    got = _drawn([([(0, 1)], toes, poly)], s, {(0, 1): 0}, xy_of, _airport(lambda x, y: 0.0),
                 LAW, [(Polygon([(0, 900), (9, 900), (9, 909)]), 0.0, "far", None)], left)
    assert left == {(0, 1): why} and len(got) == (why is None)


def _pad_on_apron(west: float, added: bool = True,
                  pad=((0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0))):
    """An apron round a pad (a 20 m square) of level 5, its west rim at ``west``."""
    apron = [(-50.0, -50.0), (70.0, -50.0), (70.0, 70.0), (-50.0, 70.0)]
    of_pad = tuple(range(4, 4 + len(pad)))
    verts = tuple(SurfaceVertex(i, _ll(*p), z) for i, (p, z) in enumerate(
        [(p, 5.0) for p in apron] + [(p, west if p[0] == 0.0 else 5.0) for p in pad]))
    faces = (SurfaceFace(0, "apron", "a", (0, 1, 2, 3), (of_pad,), "airside"),
             SurfaceFace(1, "object_pad", "object_floor:ag2.9", of_pad, (), "airside"))
    shape = Shape("pad", 2, 9, tuple(pad), (4.0,) * len(pad))
    planar = NS(authored_ground=NS(shapes=(shape,), added=frozenset({9} if added else ())),
                authored_shift={2: 1.0})
    return GradedSurface("ZZZZ", "faa", (0.0, 0.0), "", 11, verts, faces, (), {}), planar


def test_a_pad_over_its_pavement_is_flat_to_a_kerb_inside_its_edge():
    s, planar = _pad_on_apron(4.3)
    said: list[str] = []
    out = with_pad_kerbs(s, planar, _airport(lambda x, y: 0.0), LAW, said.append)
    inset = float(LAW.tables.emit.identity.min_distinct_spacing_m)
    assert out.vertices[:8] == s.vertices and out.faces == s.faces      # nothing solved moves
    (kerb,) = out.breaklines
    assert kerb.vertices[0] == kerb.vertices[-1] and len(set(kerb.vertices)) == 4
    assert {(round(x, 3), round(y, 3)) for v in out.vertices[8:] for x, y in [_xy(v.ll)]} == {
        (a, b) for a in (inset, 20.0 - inset) for b in (inset, 20.0 - inset)}
    assert {v.z for v in out.vertices[8:]} == {5.0}         # his height and the shift
    assert "object_floor:ag2.9 0.70 m" in said[0]
    body, _ways, _nodes = render_patch_body(out, LAW)
    assert body.count("v='pad_kerb'") == 1 and body.count("v='object_floor:ag2.9'") == 2


def test_a_pad_all_of_it_narrower_than_two_insets_has_no_kerb():
    """KPDX: such a pad has no inside, and its empty line lost the airport's patch."""
    s, planar = _pad_on_apron(4.0, pad=((0.0, 0.0), (20.0, 0.0), (20.0, 0.9), (0.0, 0.9)))
    assert with_pad_kerbs(s, planar, _airport(lambda x, y: 0.0), LAW, lambda _ln: None) is s


def test_a_kerb_never_runs_back_over_itself_in_a_neck_two_insets_wide():
    """KBDN 44.0969,-121.2025: the tile dropped six such rings of one pad."""
    from shapely.geometry import Polygon
    w = 2.0 * float(LAW.tables.emit.identity.min_distinct_spacing_m) + 2e-6
    s, planar = _pad_on_apron(4.0, pad=(
        (0.0, 0.0), (8.0, 0.0), (8.0, 3.7), (12.0, 3.7), (12.0, 0.0), (20.0, 0.0),
        (20.0, 9.0), (12.0, 9.0), (12.0, 3.7 + w), (8.0, 3.7 + w), (8.0, 9.0), (0.0, 9.0)))
    out = with_pad_kerbs(s, planar, _airport(lambda x, y: 0.0), LAW, lambda _ln: None)
    at = {v.id: tuple(round(c, 5) for c in _xy(v.ll)) for v in out.vertices}
    rings = [Polygon([at[v] for v in k.vertices]) for k in out.breaklines]
    assert len(rings) == 2 and all(r.is_valid and r.area > 50.0 for r in rings)


@pytest.mark.parametrize("west, added", [(4.8, True), (6.0, True), (4.3, False)])
def test_no_kerb_within_the_bar_over_the_pad_or_in_a_pad_of_the_author(west, added):
    s, planar = _pad_on_apron(west, added)
    assert with_pad_kerbs(s, planar, _airport(lambda x, y: 0.0), LAW, print) is s


def test_a_replay_reads_the_kerbs_ground(tmp_path, monkeypatch):
    """``tools/patch_faces`` reads the emitted patch as the mesh draws it."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "tools"))
    from patch_faces import PatchFaces
    s, planar = _pad_on_apron(4.0)
    s = _dc.replace(s, faces=s.faces[::-1])             # (the pad's ring read first)
    body, _w, _n = render_patch_body(with_pad_kerbs(
        s, planar, _airport(lambda x, y: 0.0), LAW, lambda _ln: None), LAW)
    patch = tmp_path / "ZZZZ_auto.patch.osm"
    patch.write_text("<osm version='0.6'>\n" + body, encoding="utf-8", newline="\n")
    faces = PatchFaces(patch, _ll(10.0, 10.0), 200.0, dem=lambda _la, _lo: float("nan"))
    read = [faces.at(*_ll(x, 10.0))[0] for x in (0.25, 1.0, 10.0)]
    assert read == pytest.approx([4.5, 5.0, 5.0], abs=0.01)


def test_what_stands_in_a_skirt_s_way_is_what_a_distance_to_each_says():
    """Each keep-out is indexed once, not read whole for every skirt: the same
    first thing in the way, at the stand-off's own width too."""
    rng = np.random.default_rng(4)
    ring = [(300.0 * math.cos(t), 300.0 * math.sin(t)) for t in np.linspace(0.0, 6.28, 900)]
    holes = [list(shapely.box(x, y, x + 30.0, y + 30.0).exterior.coords)
             for x in range(-180, 180, 45) for y in range(-180, 180, 45)]
    keep = [(shapely.Polygon(ring, holes), 1.0, "another face", frozenset({0})),
            (shapely.box(-400.0, 290.0, 400.0, 420.0), 0.0, "runway zone", None),
            (shapely.LineString([(-400.0, -312.0), (400.0, -309.0)]), 4.0, "road or rail", None)]
    for x, y in rng.uniform(-330.0, 330.0, (60, 2)):
        keep.append((shapely.box(x, y, x + 9.0, y + 9.0), 1.0, "building", None))
    at = rng.uniform(-330.0, 330.0, (400, 2))
    probes = [shapely.box(x, y, x + w, y + 2.0) for (x, y), w in
              zip(at, rng.uniform(0.0, 5.0, 400), strict=True)]
    # (exactly a stand-off away, and no skirt at all)
    probes += [shapely.box(-179.0 + k * 45.0, -179.0, -170.0 + k * 45.0, -170.0) for k in range(8)]
    probes.append(shapely.Polygon())
    crests = [(k % 3, k % 3 + 1) for k in range(len(probes))]
    road = [k % 2 == 0 for k in range(len(probes))]
    xy_of = {k: (float(x), float(y)) for k, (x, y) in enumerate(rng.uniform(-9.0, 9.0, (4, 2)))}

    want: list[str | None] = [None] * len(probes)
    tree = shapely.STRtree([k[0] for k in keep])
    for i, j in zip(*tree.query(probes, predicate="dwithin", distance=[4.0] * len(probes)),
                    strict=True):
        geom, off, what, on = keep[j]
        if want[i] is not None or probes[i].distance(geom) >= off > 0.0:
            continue
        own = not on.isdisjoint(crests[i]) if on is not None else (
            what == "road or rail" and road[i]
            and shapely.LineString([xy_of[v] for v in crests[i]]).distance(geom) < off)
        if not (own or off == 0.0) or probes[i].intersects(geom):
            want[i] = what
    got = _in_the_way(probes, crests, road, xy_of, keep)
    assert got == want and len(set(got)) == 5

"""THE FALL-AWAY SKIRT (owner 2026-12-11, #2434; 2026-12-23i;
``emit/fall_skirt``): from a runway-zone, taxiway, apron or road edge
standing over the DEM the ground falls at ``zones.adjacent_ground.fall_skirt_slope`` to a toe ON the
DEM; only falling, only where the line meets the ground, never over a
road; no solver row."""
from __future__ import annotations

import dataclasses as _dc
import math
from types import SimpleNamespace as NS

import pytest
from auto_patch_v2.emit.fall_skirt import SKIRT_PREFIX, SkirtReport, with_fall_skirt
from auto_patch_v2.emit.surface import GradedSurface, SurfaceBreakline, SurfaceFace, SurfaceVertex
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
        faces.append(SurfaceFace(k, role, ref, tuple(range(4 * k, 4 * k + 4)), (), "airside", 3, "B"))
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


def test_only_falling_a_crest_below_the_ground_keeps_straight_to_dem():
    s = _square(0.0)
    assert with_fall_skirt(s, _airport(lambda x, y: 4.0), LAW) is s


def test_an_escarpment_the_line_never_meets_keeps_straight_to_dem():
    def cliff(x, y):     # the ground falls away at 50 % outside the square
        d = max(-x, x - 100.0, -y, y - 100.0, 0.0)
        return 4.0 - 0.5 * d
    rep = SkirtReport()
    s = _square(5.0)
    assert with_fall_skirt(s, _airport(cliff), LAW, rep) is s
    assert rep.left_m == pytest.approx({"no toe on the ground": 400.0}) and rep.faces == 0


def test_a_road_beside_the_crest_is_never_skirted_over():
    road = NS(tags={"highway": "service"}, points=((-200.0, 110.0), (300.0, 110.0)))
    rep = SkirtReport()
    out = with_fall_skirt(_square(5.0), _airport(lambda x, y: 0.0, [road]), LAW, rep)
    # the north side (y = 100 -> 120) runs over the road: refused
    # (and the two sides whose shared corner toe lies past it)
    assert rep.left_m == pytest.approx({"road or rail": 300.0}) and rep.drawn_m == pytest.approx(100.0)
    assert not [f for f in _skirts(out) if {2, 3} <= set(f.ring)]
    assert [f for f in _skirts(out) if {0, 1} <= set(f.ring)]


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


def test_a_railway_is_kept_clear_of():
    rail = NS(tags={"railway": "rail"}, points=((110.0, -50.0), (110.0, 150.0)))
    out = with_fall_skirt(_square(5.0), _airport(lambda x, y: 0.0, [rail]), LAW)
    assert not [f for f in _skirts(out) if {1, 2} <= set(f.ring)]
    assert [f for f in _skirts(out) if {0, 3} <= set(f.ring)]


def test_two_edges_facing_over_a_low_gap_never_cross():
    s = _rects((0.0, 50.0, 5.0, "apron", "a"), (80.0, 130.0, 3.0, "apron", "b"))
    out = with_fall_skirt(s, _airport(lambda x, y: 0.0), LAW, rep := SkirtReport())
    # 20 m and 12 m of run in a 30 m gap: the shorter one is drawn
    assert not [f for f in _skirts(out) if {1, 2} <= set(f.ring)]
    assert [f for f in _skirts(out) if {4, 7} <= set(f.ring)]
    assert rep.left_m == pytest.approx({"another skirt": 100.0})


def test_the_edge_of_a_cut_keeps_its_wall():
    rim = SurfaceBreakline(0, "structure_rim", "tunnel1", (1, 2))
    out = with_fall_skirt(_rects((0.0, 100.0, 5.0, "apron", "a"), breaklines=[rim]),
                          _airport(lambda x, y: 0.0), LAW)
    assert len(_skirts(out)) == 3 and not [f for f in _skirts(out) if {1, 2} <= set(f.ring)]


def test_a_drop_the_ground_itself_makes_keeps_its_drop():
    # the ground is at the edge's level behind it and 5 m down 1 m short of it
    out = with_fall_skirt(_square(5.0, "apron", "a"),
                          _airport(lambda x, y: 5.0 if x < 99.0 else 0.0), LAW, rep := SkirtReport())
    assert rep.left_m["a real drop"] >= 100.0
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
        (lambda lon, lat: _xy((lat, lon - 0.49885))), (lambda x, y: (_ll(x, y)[0], _ll(x, y)[1] + 0.49885))))
    s = _square(5.0, "apron", "a")
    s = _dc.replace(s, vertices=tuple(_dc.replace(v, ll=(v.ll[0], v.ll[1] + 0.49885)) for v in s.vertices))
    air = _airport(lambda x, y: 0.0)
    air.frame = frame
    out = with_fall_skirt(s, air, LAW, rep := SkirtReport())
    assert rep.left_m["tile line"] >= 100.0
    assert out is s or max(v.ll[1] for v in out.vertices) < 11.0

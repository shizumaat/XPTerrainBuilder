"""THE FALL-AWAY SKIRT beyond the runway zone (owner 2026-12-11, #2434;
``emit/fall_skirt``): from a runway-zone crest standing over the DEM the
ground falls at ``zones.adjacent_ground.fall_skirt_slope`` to a toe ON the
DEM; only falling, only where the line meets the ground, never over a
road; no solver row."""
from __future__ import annotations

import math
from types import SimpleNamespace as NS

import pytest
from auto_patch_v2.emit.fall_skirt import SKIRT_PREFIX, SkirtReport, with_fall_skirt
from auto_patch_v2.emit.surface import GradedSurface, SurfaceFace, SurfaceVertex
from auto_patch_v2.law import Law

LAW = Law.for_airport("KBIL")
_REF = "adjacent_ground:runway:3:zone2#0"


def _frame():
    # metres ARE the coordinates: to_xy(lon, lat) = (lon, lat)
    return NS(transformers=lambda: ((lambda lon, lat: (lon, lat)),
                                    (lambda x, y: (y, x))))


def _airport(ground, ways=()):
    return NS(frame=_frame(), dem=NS(z=ground), runways=(), osm_ways=tuple(ways),
              retaining_walls=(), buildings=())


def _square(z: float, size: float = 100.0) -> GradedSurface:
    pts = [(0.0, 0.0), (size, 0.0), (size, size), (0.0, size)]
    verts = tuple(SurfaceVertex(i, (y, x), z) for i, (x, y) in enumerate(pts))
    face = SurfaceFace(0, "graded_strip", _REF, (0, 1, 2, 3), (), "airside", 3, "B")
    return GradedSurface("ZZZZ", "faa", (0.0, 0.0), "", 11, verts, (face,), (), {})


def _skirts(s: GradedSurface):
    return [f for f in s.faces if f.ref.startswith(SKIRT_PREFIX)]


def test_a_crest_over_flat_ground_falls_to_it_at_the_skirt_slope():
    rep = SkirtReport()
    out = with_fall_skirt(_square(5.0), _airport(lambda x, y: 0.0), LAW, rep)
    slope = float(LAW.tables.zones.adjacent_ground.fall_skirt_slope)
    assert len(_skirts(out)) == 4 and rep.faces == 4 and rep.toes == 4
    for v in out.vertices[4:]:
        assert v.z == 0.0                                   # the toe is ON the DEM
        corner = min(out.vertices[:4], key=lambda c: math.dist(c.ll, v.ll))
        run = math.dist(corner.ll, v.ll) / math.sqrt(2.0)   # the miter, per edge
        assert run == pytest.approx(5.0 / slope, abs=0.05)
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
    assert rep.no_toe == 4 and rep.faces == 0


def test_a_road_beside_the_crest_is_never_skirted_over():
    road = NS(tags={"highway": "service"}, points=((-200.0, 110.0), (300.0, 110.0)))
    rep = SkirtReport()
    out = with_fall_skirt(_square(5.0), _airport(lambda x, y: 0.0, [road]), LAW, rep)
    # the north side (y = 100 -> 120) runs over the road: refused
    assert rep.refused >= 1
    assert not [f for f in _skirts(out) if {2, 3} <= set(f.ring)]
    assert [f for f in _skirts(out) if {0, 1} <= set(f.ring)]

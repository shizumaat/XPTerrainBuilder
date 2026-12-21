"""THE TERRAIN EDGE — lane ``v2edge``'s twins (owner RULINGS 2026-09-10b /
2026-09-10c; spec ``docs/specs/auto-patch-v2/design-surface-spec.md`` §19.4).

CYXY: the 14R/32L end corridor — a LAW surface with no DEM term — held
705.1 m for 176 m off the runway end, 29 m past the rim road and out over
the lip of a natural plateau, and the bank behind it fell 19 m in 5.6 m.
The owner ruled the EXTENT ends at the physical edge: a rim road running
along the crest (flush at the road's OUTER edge, the road keeping its own
profile) or, with no road, the crest itself.  Beyond it: no patch, no
bank, the DEM.

The four twins of §19.4 are the four grounds an adjacent-ground region can
sit on: level, a plateau, a plateau with a rim road, and a gentle slope.

THE COMPARISON (2026-12-21, goal card author-heights site 6): the ground is
read against the strip's OWN surface -- the pavement edge's level less the
zone law's steepest fall -- never against itself, and the cut goes back
along the ray to the last station within ``edge_min_drop_m`` of it.  The
road rule (which the CYXY site takes) is exact: the road REPLACES the crest
it runs along and the region ends at the road's own outer edge.
"""
from __future__ import annotations

import pytest
from shapely.geometry import LineString, Polygon

from auto_patch_v2.classify.roles import Cell
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import snap_margin_m
from auto_patch_v2.planar.terrain_edge import EdgeReport, road_lines
from auto_patch_v2.planar.zones import zone_regions

#: The pavement: a 40 m runway body whose zone 2 reaches ``x = +55`` (code 4:
#: 75 m from the CENTRELINE at ``x = −20``, RULINGS 2026-10-15c (1)).
PAV = ((-40.0, -500.0), (0.0, -500.0), (0.0, 500.0), (-40.0, 500.0))
#: Where the fixture's plateau lip stands.
LIP = 50.0


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


class _Dem:
    """Level at 700 m, falling by ``drop`` m over ``run`` m past the lip."""

    provenance = {"synthetic": "plateau"}

    def __init__(self, drop: float = 0.0, run: float = 15.0, lip: float = LIP):
        self.drop, self.run, self.lip = drop, run, lip

    def z(self, x: float, y: float) -> float:
        t = min(1.0, max(0.0, (x - self.lip) / self.run))
        return 700.0 - self.drop * t

    def z_many(self, xs, ys):
        import numpy as np
        t = np.clip((np.asarray(xs, float) - self.lip) / self.run, 0.0, 1.0)
        return 700.0 - self.drop * t

    def bounds(self):
        return (-9000.0, -9000.0, 9000.0, 9000.0)


def _cells():
    return (Cell(0, "runway", "09/27", PAV, (), 4, None, "airside", "runway", {}),)


def _regions(law, dem=None, roads=(), rep=None):
    return zone_regions(_cells(), law, (), dem, roads, rep)


def _outer(regions) -> float:
    """How far out (+x) the adjacent ground reaches."""
    return max(r.polygon.bounds[2] for r in regions)


def test_flat_dem_is_byte_identical(law):
    """A region over level ground has no edge: the polygons are the ones a
    build without this law derives, coordinate for coordinate."""
    base = _regions(law)
    rep = EdgeReport()
    over = _regions(law, _Dem(drop=0.0), (), rep)
    assert [r.ref for r in base] == [r.ref for r in over]
    for a, b in zip(base, over):
        assert a.polygon.wkt == b.polygon.wkt
        assert b.edge_kind == "none" and b.edge_lines == ()
    assert (rep.trimmed_crest, rep.trimmed_road, rep.emptied) == (0, 0, 0)


def test_gentle_slope_is_untouched(law):
    """20 % is shallower than the 1:3 bank: the bank can follow it, so it
    is not an edge and nothing is trimmed (§19.2 (1))."""
    base = _regions(law)
    rep = EdgeReport()
    over = _regions(law, _Dem(drop=3.0, run=15.0), (), rep)
    assert _outer(over) == pytest.approx(_outer(base), abs=1e-9)
    assert rep.trimmed_crest == 0 and rep.area_cut_m2 == 0.0
    assert all(r.edge_kind == "none" for r in over)


def test_plateau_ends_at_the_crest(law):
    """20 m over 15 m (133 %) past ``x = 50``: the region ends at the crest
    — within ``edge_min_drop_m`` of the strip's own surface, on the grid."""
    d = law.tables.emit.design
    base = _regions(law)
    assert _outer(base) == pytest.approx(55.0, abs=0.01)   # zone 2, code 4
    rep = EdgeReport()
    over = _regions(law, _Dem(drop=20.0), (), rep)
    out = _outer(over)
    assert out <= LIP + d.edge_grid_m
    assert out >= LIP - d.edge_grid_m
    assert rep.trimmed_crest >= 1 and rep.trimmed_road == 0
    assert rep.area_cut_m2 > 0.0 and rep.edge_length_m > 0.0
    cut = [r for r in over if r.edge_kind != "none"]
    assert cut and all(r.edge_kind == "crest" for r in cut)
    assert all(r.edge_lines for r in cut)


class _Slope:
    """Level at 700 m, then ``grade`` (a fraction) down from ``x = start``
    to ``stop``, level again beyond; only where ``|y| < half`` if given."""

    def __init__(self, grade, start=0.0, stop=1e9, half=1e9):
        self.grade, self.start, self.stop, self.half = grade, start, stop, half

    def z_many(self, xs, ys):
        import numpy as np
        run = np.clip(np.asarray(xs, float), self.start, self.stop) - self.start
        return 700.0 - self.grade * np.where(np.abs(np.asarray(ys, float)) < self.half, run, 0.0)

    def z(self, x, y):
        return float(self.z_many([x], [y])[0])

    def bounds(self):
        return (-9000.0, -9000.0, 9000.0, 9000.0)


def _clip(dem, law, fall=0.0, region=None):
    from shapely.geometry import box

    from auto_patch_v2.planar.terrain_edge import clip_to_terrain_edge
    pav = box(-40.0, -100.0, 0.0, 100.0)
    return clip_to_terrain_edge(region or box(0.0, -100.0, 60.0, 100.0), pav, dem, (), law,
                                pavement=pav, fall_m=lambda d: fall * d).kept


def test_the_ground_is_read_against_the_strips_own_surface(law):
    """37 % is steeper than the 1:3 bank, but a strip lawfully falling 5 %
    loses only 32 % on it: no edge.  A level strip on it has one."""
    dem = _Slope(0.37)
    assert _clip(dem, law, fall=0.05).area == pytest.approx(60.0 * 200.0)
    assert _clip(dem, law, fall=0.0).area < 0.5 * 60.0 * 200.0


def test_the_cut_walks_back_to_the_last_ground_near_the_strip(law):
    """A steady 50 % slope from the pavement edge: what is kept stands
    within ``edge_min_drop_m`` of its ground, so no cliff is left."""
    d = law.tables.emit.design
    out = _clip(_Slope(0.5), law).bounds[2]
    half_weld = 0.5 * law.tables.emit.identity.weld_spacing_m
    assert 0.0 < out and 0.5 * out <= d.edge_min_drop_m + half_weld


def test_the_low_ground_behind_a_drop_is_beyond_the_edge(law):
    """A 10 m drop at 20-30 m with LEVEL ground at its foot, open at both
    ends: the strip does not run round the drop and stand over the low
    ground, which the DEM's own slope there cannot tell."""
    from shapely.geometry import Point
    kept = _clip(_Slope(1.0, 20.0, 30.0, half=50.0), law)
    assert not kept.intersects(Point(40.0, 0.0).buffer(5.0))
    assert kept.covers(Point(40.0, 80.0)) and kept.covers(Point(10.0, 0.0))


def test_one_hillside_is_cut_from_a_long_strip(law):
    """A cut is judged by its own size: the same 30 m wide gully is cut from
    a strip 200 m long and from one 6 km long."""
    from shapely.geometry import Point, box
    from auto_patch_v2.planar.terrain_edge import clip_to_terrain_edge
    dem = _Slope(1.0, 45.0, half=15.0)
    for half in (100.0, 3000.0):
        pav = box(-40.0, -half, 0.0, half)
        kept = clip_to_terrain_edge(box(0.0, -half, 60.0, half), pav, dem, (), law,
                                    pavement=pav, fall_m=lambda d: 0.0 * d).kept
        assert not kept.intersects(Point(55.0, 0.0).buffer(2.0)), half


def test_a_shallow_shelf_is_no_edge(law):
    """Ground that lies under the strip but never falls from it faster than
    the bank (20 %) keeps the strip, however deep the fill gets."""
    assert _clip(_Slope(0.2), law).area == pytest.approx(60.0 * 200.0)


def test_rim_road_ends_the_region_at_its_outer_edge(law):
    """The same plateau with a road at ``x = 42`` running along
    the crest: the region ends AT THE ROAD, NOT at the crest — the road
    keeps its own profile beyond it (§19.2 (2)).

    (The round-2 INNER-edge amendment is WITHDRAWN with the road trim it
    belonged to — RULINGS 2026-09-13ar narrowed §34 (4) to the tunnel
    corridor, and a rim road governs here exactly as §19.2 (2) ruled.)"""
    half = (law.tables.emit.road_profile.lane_width_m
            + law.tables.zones.adjacent_ground.groundside_cutback_m)
    road = LineString([(42.0, -900.0), (42.0, 900.0)])   # past the RSA ends (2026-10-15c (2))
    rep = EdgeReport()
    # the lip 10 m inside the band's edge, so the band stands over the drop at
    # the runway's corners too (the end area's own lawful fall is deeper)
    over = _regions(law, _Dem(drop=20.0, lip=45.0), (road,), rep)
    assert rep.roads_governing >= 1 and rep.trimmed_road >= 1
    # the ABEAM band (the piece on the pavement side, spanning the runway)
    # ends at the road.  FINDING (lane rwyzone15c, 2026-10-15): with the RSA
    # length the end bands run round the road's governing stretch, and a
    # sliver beyond the road abeam stays connected through them — reported,
    # not ruled here
    abeam = [r for r in over if r.polygon.bounds[0] < 0.0
             and r.polygon.bounds[1] <= -400.0 and r.polygon.bounds[3] >= 400.0]
    assert _outer(abeam) == pytest.approx(42.0 + half, abs=law.tables.emit
                                          .road_profile.lane_width_m)
    cut = [r for r in over if r.edge_kind != "none"]
    assert cut and all(r.edge_kind == "road" for r in cut)


def test_a_short_road_does_not_govern(law):
    """A road stub shorter than ``edge_road_run_m`` is not a rim road: the
    crest is still the edge."""
    road = LineString([(42.0, -10.0), (42.0, 10.0)])         # 20 m < 30 m
    rep = EdgeReport()
    over = _regions(law, _Dem(drop=20.0), (road,), rep)
    assert rep.roads_governing == 0
    assert _outer(over) <= LIP + law.tables.emit.design.edge_grid_m


def test_road_lines_reads_only_highways(law):
    class _W:
        def __init__(self, tags, pts):
            self.tags, self.points = tags, pts
    ways = (_W({"highway": "track"}, ((0.0, 0.0), (10.0, 0.0))),
            _W({"building": "yes"}, ((0.0, 5.0), (10.0, 5.0))),
            _W({"highway": "track"}, ((0.0, 9.0),)))
    lines = road_lines(ways)
    assert len(lines) == 1 and lines[0].length == pytest.approx(10.0)


def test_edge_ways_reuse_existing_vertices(law):
    """§19.3 C12: the edge is published as an OPEN way over the boundary
    vertices it already runs through — no new node, no new geometry."""
    import dataclasses as _dc
    from auto_patch_v2.emit.terrain_edge import EDGE_KIND, with_terrain_edges
    from auto_patch_v2.emit.surface import GradedSurface, SurfaceVertex
    from auto_patch_v2.model.planar import PlanarMap, Vertex

    xs = [(50.0, y) for y in (-20.0, 0.0, 20.0)] + [(10.0, 0.0)]
    verts = {i: Vertex(i, p, (60.0 + i * 1e-7, -135.0), 700.0, ())
             for i, p in enumerate(xs)}
    pm = PlanarMap("ZZZZ", verts, {}, {}, {},
                   terrain_edges=(((50.0, -20.0), (50.0, 20.0)),))
    surf = GradedSurface("ZZZZ", law.ruleset_key, (60.0, -135.0), "EPSG:3857",
                         11, tuple(SurfaceVertex(i, verts[i].key, 700.0)
                                   for i in verts), (), (), {})
    out = with_terrain_edges(surf, pm, law)
    bl = [b for b in out.breaklines if b.kind == EDGE_KIND]
    assert len(bl) == 1
    assert bl[0].vertices == (0, 1, 2)       # ordered along the edge, no #3
    assert len(out.vertices) == len(surf.vertices)
    assert snap_margin_m(law) > 0.0
    assert _dc.is_dataclass(bl[0])

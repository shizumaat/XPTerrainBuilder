"""#100 v3 — THE ROAD-FACE MINT, WIDENED (owner RULINGS 2026-09-30b Q-100b,
spec-author 2026-09-30e (1)-(6); lane roadmint100).

Every mapped at-grade road inside the patch gets its ribbon face from the
one road-face mint (``classify/roles.mint_osm_ribbons``); inside a zone
band the band is cut by the ribbon with NO stand-off (the kerb is shared,
the band leads); the ribbons are noded AFTER the airside is frozen, so
the airside is byte-identical with and without them.
"""
from __future__ import annotations

import dataclasses as _dc

import pytest
from shapely.geometry import Polygon

from auto_patch_v2.classify import classify, load_rules
from auto_patch_v2.classify.ribbon_mint import bridge_gaps
from auto_patch_v2.classify.roles import is_osm_ribbon
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import rolled_on_roles
from auto_patch_v2.model.airport import Building, OsmWay
from auto_patch_v2.planar.build import build as planar_build

from test_classify import _rect, _synthetic


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("SYNT")


def _way(wid, pts, **tags):
    return OsmWay(wid, "airport_small_roads", tuple(pts), False, dict(tags))


#: a road along the runway's south side at y = -40: inside the runway's
#: zone band (30 m wide along y = 0, code 2: zone 2 to 40 m off the edge), clear of
#: every pavement page and of the 1206 truck route at x = 300
SOUTH = ((600.0, -40.0), (900.0, -40.0))


def _with(*ways, buildings=()):
    a = _synthetic(gate=True, island=False)
    return _dc.replace(a, osm_ways=tuple(ways),
                       buildings=tuple(a.buildings) + tuple(buildings))


def _ribbons(cl):
    return [c for c in cl.cells if is_osm_ribbon(c)]


def test_a_tertiary_way_with_no_1206_route_mints_a_ribbon(law):
    cl = classify(_with(_way(-3, SOUTH, highway="tertiary")), law)
    rib = _ribbons(cl)
    assert [c.ref for c in rib] == ["small_roads:-3"]       # 30e (6) feed ref
    assert rib[0].side == "groundside" and rib[0].role == "service_road"
    area = Polygon(rib[0].ring, rib[0].holes).area
    hw = float(law.tables.emit.road_profile.lane_width_m)
    assert area == pytest.approx(300.0 * 2 * hw, rel=0.02)
    assert cl.stats["osm_ribbons"] == 1


@pytest.mark.parametrize("hw", ["footway", "path", "cycleway", "steps",
                                "pedestrian", "track"])
def test_a_footway_or_track_mints_nothing(law, hw):
    assert _ribbons(classify(_with(_way(-4, SOUTH, highway=hw)), law)) == []


def test_a_way_on_a_1206_route_is_deduped(law):
    # the synthetic truck route runs x = 300 from y = -200 to 200
    on_route = _way(-5, ((302.0, -150.0), (302.0, -40.0)), highway="service")
    assert _ribbons(classify(_with(on_route), law)) == []


def test_the_gap_bridge_joins_219_m_and_not_300_m():
    gap = load_rules().osm_roads.road_gap_bridge_m
    assert gap == 250.0
    assert bridge_gaps([(0.0, 100.0), (319.0, 500.0)], gap) == [(0.0, 500.0)]
    assert bridge_gaps([(0.0, 100.0), (400.0, 500.0)], gap) == \
        [(0.0, 100.0), (400.0, 500.0)]


def test_no_ribbon_inside_a_pad(law):
    pad = Building("shed", _rect(700.0, -52.0, 780.0, -30.0), (), "osm", 6.0, 1)
    base = classify(_with(buildings=(pad,)), law)
    pads = [Polygon(c.ring, c.holes) for c in base.cells if c.role == "building"
            and c.ref.endswith("shed")]
    cl = classify(_with(_way(-3, SOUTH, highway="tertiary"), buildings=(pad,)), law)
    rib = _ribbons(cl)
    assert rib
    for p in pads:
        for c in rib:
            assert Polygon(c.ring, c.holes).intersection(p).area < 1e-6


def _mint(law, ways, pads=()):
    """``mint_osm_ribbons`` of ``ways`` (or the one) over a runway along y = 0 and
    ``pads`` (rects): the minted ``(ref, polygon, evidence)`` list."""
    import types
    from shapely.geometry import box
    from auto_patch_v2.classify.ribbon_mint import mint_osm_ribbons, mint_pad_roads
    from auto_patch_v2.classify.roles import Cell
    cells = [Cell(0, "runway", "09/27", tuple(box(0, -15, 1060, 15).exterior.coords)[:-1],
                  (), 2, "B", "airside", "runway", {})]
    cells += [Cell(i + 1, "building", f"pad{i}", tuple(box(*r).exterior.coords)[:-1], (),
                   None, None, "airside", "pad", {}) for i, r in enumerate(pads)]
    out, first = [], {}
    ways = ways if isinstance(ways, tuple) else (ways,)
    args = (types.SimpleNamespace(osm_ways=ways, dem=None),
            types.SimpleNamespace(pavement_union=box(0, -15, 1060, 15), truck_chains=()),
            cells, law, load_rules(),
            lambda role, ref, part, kind, cn, cl, ev: out.append((ref, part, ev)))
    mint_osm_ribbons(*args, first)
    mint_pad_roads(*args, first)
    return out


def test_a_road_reaching_a_pad_outside_the_patch_is_a_pad_road(law):
    """#609 round 4: the patch's own ribbon is minted as before (pass 1);
    the stretch that runs on from the patch to a pad standing outside it is
    a SECOND cell, flagged ``pad_road`` and meeting the pad's footprint —
    with no pad out there nothing is added."""
    way = _way(-3, ((600.0, -40.0), (900.0, -40.0), (900.0, -200.0)), highway="service")
    pad = (880.0, -260.0, 920.0, -180.0)
    plain, mine = _mint(law, way), _mint(law, way, [pad])
    assert plain and not any(ev.get("pad_road") for _r, _p, ev in plain)
    first = [(r, p) for r, p, ev in mine if not ev.get("pad_road")]
    assert [(r, p.wkt) for r, p in first] == [(r, p.wkt) for r, p, _e in plain]
    roads = [(r, p) for r, p, ev in mine if ev.get("pad_road")]
    assert [r for r, _p in roads] == ["small_roads:-3#1"]
    from shapely.geometry import box
    assert roads[0][1].distance(box(*pad)) < 1e-6          # no knife: it meets the rim
    assert roads[0][1].intersection(box(*pad)).area < 1e-6
    assert all(roads[0][1].intersection(p).area < 1e-6 for _r, p in first)


def test_two_roads_of_one_id_each_keep_their_own_stretches(law):
    """KPHX has 802 way ids on several roads (each tile's feed numbers its own; a way cut at
    a complex keeps one): the second's stretch to the pad was held for laid, because the
    first had one at the same distance along it."""
    pad = (80.0, -260.0, 120.0, -180.0)
    other = _way(-3, ((100.0, -40.0), (100.0, -200.0)), highway="service")
    run = _way(-3, ((600.0, -40.0), (900.0, -40.0)), highway="service")

    def pad_roads(*ways):
        return sum(p.area for _r, p, ev in _mint(law, ways, [pad]) if ev.get("pad_road"))
    alone = pad_roads(other)
    assert alone > 0.0
    assert pad_roads(other, run) == pytest.approx(alone)


def test_a_road_is_laid_from_one_piece_of_his_ground_to_the_next(law):
    """KPHX 33.436397,-111.987748: two pads at the end of a road bridge, past the reach of
    the boundary, and the road between them.  His file states no contact there."""
    import types
    from shapely.geometry import LineString, box
    from auto_patch_v2.classify.ribbon_mint import _his_reach, road_extent
    pads = [types.SimpleNamespace(polygon=box(*b), structure=k) for k, *b in (
        (7, 0.0, 5000.0, 20.0, 5020.0), (7, 0.0, 5034.0, 20.0, 5050.0),
        (8, 0.0, 5064.0, 20.0, 5080.0))]
    ground = types.SimpleNamespace(ground=lambda: pads)
    ev = types.SimpleNamespace(pavement_union=box(0, -15, 1060, 15), boundary=None)
    reach = road_extent([], law, ev, load_rules(), ground=ground)[0]
    gap = LineString([(10.0, 5020.0), (10.0, 5034.0)])
    assert reach.covers(gap)
    # no road beside his ground, nor from one structure to another at its own height
    assert not reach.intersects(LineString([(21.0, 5000.0), (21.0, 5050.0)]))
    assert not reach.intersects(LineString([(10.0, 5051.0), (10.0, 5063.0)]))
    assert not road_extent([], law, ev, load_rules())[0].intersects(gap)
    assert _his_reach(None, law).is_empty


def test_a_path_between_two_patch_mouths_is_not_bridged_for_a_pad(law):
    """The network bridge of pass 2 serves a PAD: a path of several ways
    between two in-patch mouths, no pad on it, mints nothing more."""
    from auto_patch_v2.classify.ribbon_mint import network_spans
    from shapely.geometry import LineString, box
    a = LineString([(0.0, 0.0), (100.0, 0.0)])
    b = LineString([(100.0, 0.0), (200.0, 0.0)])
    extent = box(-10, -10, 20, 10).union(box(180, -10, 210, 10))
    ways = [(None, a), (None, b)]
    assert network_spans(ways, extent, 250.0) == [[(0.0, 100.0)], [(0.0, 100.0)]]
    assert network_spans(ways, extent, 250.0, serve=box(500, 0, 510, 10)) == \
        [[(0.0, 20.0)], [(80.0, 100.0)]]
    assert network_spans(ways, extent, 250.0, serve=box(180, -10, 210, 10)) == \
        [[(0.0, 100.0)], [(0.0, 100.0)]]


def _airside_rings(pm, law):
    air = rolled_on_roles(law)
    return sorted((f.role, f.ref, tuple(pm.vertices[v].xy
                                        for v in pm.ring_vertices(f.ring)))
                  for f in pm.faces.values() if f.role in air)


def test_the_airside_is_unchanged_by_a_ribbon_and_the_kerb_is_shared(law):
    a0 = _with()
    a1 = _with(_way(-3, SOUTH, highway="tertiary"))
    pm0, _ = planar_build(a0, classify(a0, law), law)
    pm1, _ = planar_build(a1, classify(a1, law), law)
    assert _airside_rings(pm1, law) == _airside_rings(pm0, law)
    rib = [f for f in pm1.faces.values() if f.role == "service_road"
           and f.ref.startswith("small_roads:")]
    assert rib
    band = set()
    for f in pm1.faces.values():
        if f.role == "graded_strip":            # the ribbon stands in the band's HOLE
            for cyc in (f.ring, *f.holes):
                band.update(pm1.ring_vertices(cyc))
    ribv = {v for f in rib for v in pm1.ring_vertices(f.ring)}
    # THROUGH ZONE 2 (owner RULINGS 2026-10-20c, 39): the band is cut back
    # from the ribbon (no shared vertex), and the ribbon's vertices are the
    # model's band kerb all the same (30e (4), via ``road_yield``) — the
    # kerb inside the band (y = -36; the far kerb at y = -44 is past the
    # band's outer edge at y = -40 and is no band's)
    assert not ribv & band
    inside = {v for v in ribv if pm1.vertices[v].xy[1] > -40.0}
    assert len(inside) >= 4 and inside <= pm1.band_kerb_vertices()
    assert not (ribv - inside) & pm1.band_kerb_vertices()


# ── THE ROAD-EXIT LAW (owner RULINGS 2026-09-29y / 30z (1) / 10-02v (1);
# lane roadmint100b, issue #100): a ribbon leaving the patch runs on until
# the road cap's profile from the patch's level meets the terrain ─────────
from shapely.geometry import LineString as _LS

from auto_patch_v2.classify.ribbon_mint import exit_reach


class _ShelfDem:
    """Flat at 100 m inside |x| <= 950 (the patch), a +5 m shelf beyond."""
    provenance = {"base": "synthetic"}

    def __init__(self, step=5.0, edge=950.0):
        self.step, self.edge = step, edge

    def z(self, x: float, y: float) -> float:
        return 100.0 + (self.step if x > self.edge else 0.0)

    def bounds(self):
        return (-5000.0, -5000.0, 5000.0, 5000.0)


def test_exit_reach_runs_to_where_the_cap_profile_meets_a_shelf():
    line = _LS([(600.0, -40.0), (1400.0, -40.0)])
    airside = Polygon(_rect(0.0, -15.0, 900.0, 15.0))
    cap = 0.08
    a, b = exit_reach(line, 0.0, 350.0, _ShelfDem(5.0), airside, cap, 2.0, 8.0)
    assert a == 0.0                                  # the way starts in the patch
    # beyond x = 950 the DEM is 5 m up: the 8 % profile from the mouth's
    # level (100 m) needs 62.5 m past the shelf edge; the mouth was at
    # s = 350 (x = 950), so the reach is 62.5 m + one station
    assert b == pytest.approx(350.0 + 62.5 + 2.0, abs=2.0)
    # a flat terrain beyond the patch edge: the first station meets the
    # profile, plus the one station that puts the last vertex on the DEM
    _a, b_flat = exit_reach(line, 0.0, 350.0, _ShelfDem(0.0), airside, cap, 2.0, 8.0)
    assert b_flat == pytest.approx(354.0, abs=1e-6)
    # no DEM: the span is what it was
    assert exit_reach(line, 0.0, 350.0, None, airside, cap, 2.0, 8.0) == (0.0, 350.0)


def test_a_ribbon_leaving_the_patch_onto_a_shelf_reaches_the_terrain(law):
    """The minted ribbon's far end stands past the shelf's reach (so its
    last ring vertex is ON the terrain); a way far from the patch mints
    nothing (the brief's 'a road far from the patch is untouched')."""
    far = ((600.0, -40.0), (1400.0, -40.0))
    # the synthetic's zone-2 envelopes reach x = 1090 (the code-2
    # NON-instrument RSA, the strip's 60 m + the RESA's 30 m past the runway
    # end, RULINGS 2026-10-15c (2) / 15k (1)) and its airside x = 1060: the
    # shelf starts past both, inside the hold window
    shelf = _ShelfDem(5.0, edge=1095.0)
    a = _dc.replace(_with(_way(-3, far, highway="tertiary")), dem=shelf)
    cl = classify(a, law)
    rib = _ribbons(cl)
    assert [c.ref for c in rib] == ["small_roads:-3"]
    xmax = max(x for x, _y in rib[0].ring)
    cap = float(law.tables.common.road_max_grade)
    assert xmax >= 1095.0 + 5.0 / cap
    assert xmax <= 1095.0 + 5.0 / cap + 12.0
    off = _dc.replace(_with(_way(-9, ((600.0, -3000.0), (1400.0, -3000.0)),
                                highway="tertiary")), dem=shelf)
    assert _ribbons(classify(off, law)) == []


def test_zone_two_is_cut_back_from_a_ribbon_through_it(law):
    """Owner RULINGS 2026-10-20c (39): a road through zone 2 is cut out of
    it — the zone-2 band stands off the ribbon by the stand-off (less the
    identity snap) — while a 1206 route corridor keeps its cut-back."""
    from auto_patch_v2.law.tables import snap_margin_m
    from auto_patch_v2.planar.road_yield import road_carriageways
    from auto_patch_v2.planar.zones import zone_regions
    a1 = _with(_way(-3, SOUTH, highway="tertiary"))
    cl = classify(a1, law)
    rib = _ribbons(cl)[0]
    zones = zone_regions(tuple(cl.cells), law,
                         carriageways=road_carriageways(a1.osm_ways, law))
    ribbon = Polygon(rib.ring, rib.holes)
    cut = float(law.tables.zones.adjacent_ground.groundside_cutback_m)
    z2 = [z for z in zones if z.zone == 2 and z.polygon.distance(ribbon) < 5.0]
    assert z2 and all(z.polygon.distance(ribbon) >= cut - 1e-6 for z in z2)
    assert snap_margin_m(law) < cut
    routes = [c for c in cl.cells if c.role == "service_road" and not is_osm_ribbon(c)]
    assert routes
    corridor = Polygon(routes[0].ring, routes[0].holes)
    assert all(z.polygon.distance(corridor) >= cut - 1e-6 for z in zones)


def test_the_road_generator_names_the_stage_filter_reads_are_the_generators_own():
    """30aa rule 1 as landed (lane roadmint100b): ``solve/design`` may not
    import ``constraints``, so it spells the road generators' names; this
    twin holds them equal to the generators' own ``GEN`` — and holds the
    apron's edge-portion generator OUT (dropping its 124 rows from stage 1
    moved a pad-welded taxiway 2.23 m at CYXY)."""
    from auto_patch_v2.constraints import ceiling, pavement_cap, road_ramp, roads
    from auto_patch_v2.solve.design_stage import _ROAD_GENERATORS
    assert _ROAD_GENERATORS == {roads.GEN, road_ramp.GEN, pavement_cap.GEN,
                                ceiling.GEN}
    assert "apron_edge_portion" not in _ROAD_GENERATORS


# ── ROUND 4 (lane roadmint100e): THE AIRSIDE IS THE SAME WITH AND WITHOUT
# THE RIBBONS — the three doors the HECA replay found open (vs sw1014:
# 5,635 movers, apron 2.03 m) ─────────────────────────────────────────────
#: a road along the apron's NORTH edge (y = 500, x = 300..700): its ribbon
#: is welded to the apron rim and lies inside the apron's zone band
WEST = ((400.0, 503.0), (680.0, 503.0))


def _apron_vertices(pm):
    return {v for f in pm.faces.values() if f.role == "apron"
            for cyc in (f.ring, *f.holes) for v in pm.ring_vertices(cyc)}


def test_a_ribbon_welded_to_an_apron_rim_is_no_separator_and_no_shape(law):
    """``shape_airside``: a ribbon is NEVER a road separator (08r-2's
    separator is the 1206 corridor), its own vertices carry no shape, and
    the shapes / joints are those of the arrangement without it."""
    a0, a1 = _with(), _with(_way(-3, WEST, highway="tertiary"))
    pm0, _ = planar_build(a0, classify(a0, law), law)
    pm1, _ = planar_build(a1, classify(a1, law), law)
    rib = pm1.ribbon_vertices()
    shared = rib & _apron_vertices(pm1)
    assert len(shared) >= 2, "the ribbon is welded to the apron rim"
    assert not (shared & pm1.road_separator_vertices)
    sep = lambda pm: {pm.vertices[v].xy for v in pm.road_separator_vertices}  # noqa: E731
    assert sep(pm1) == sep(pm0)
    assert not any(v in pm1.shape_of_vertex for v in rib - shared)
    assert len(set(pm1.shape_of_vertex.values())) == len(set(pm0.shape_of_vertex.values()))
    assert len(pm1.shape_joints) == len(pm0.shape_joints)


def test_a_ribbon_mints_no_apron_edge_portion_row_and_keeps_the_rim_tie(law):
    """04t-2's all-pairs rows along a shared apron run are never a ribbon's
    (the weld is one-way), and the road-cap withdrawal never reaches a
    pavement-rim vertex."""
    from auto_patch_v2.constraints import generate
    from auto_patch_v2.constraints.apron import GEN_EDGE
    from auto_patch_v2.law.tables import airside_stage_roles
    a1 = _with(_way(-3, WEST, highway="tertiary"))
    pm1, _ = planar_build(a1, classify(a1, law), law)
    cs1, _c, _w = generate(pm1, law, a1)
    rib_faces = {f"face:{f.id}" for f in pm1.faces.values() if is_osm_ribbon(f)}
    assert rib_faces
    for r in (*cs1.diffs, *cs1.linears):
        if r.source.generator == GEN_EDGE:
            assert not (set(r.source.inputs) & rib_faces)
    rc = pm1.road_cap_vertices(airside_stage_roles(law))
    assert rc and not (rc & _apron_vertices(pm1))
    assert rc < pm1.ribbon_vertices()


# ── OWNER RULINGS 2026-10-02ag (2) (#100) "ROAD CAP GOVERNS" ─────────────
class _SlopeDem:
    """A hillside across the runway's south strip: +0.5 m per metre south
    of y = -20 (the road at y = -40 stands 10 m above the runway edge)."""
    provenance = {"base": "synthetic"}

    def z(self, x: float, y: float) -> float:
        return 100.0 + max(0.0, -20.0 - y) * 0.5

    def bounds(self):
        return (-5000.0, -5000.0, 5000.0, 5000.0)


def _tie_rows(cs):
    return [r for r in cs.linears if "strip tie" in str(r.source.ruling)]


def test_the_strip_tie_is_withdrawn_under_a_ribbon_crossing_the_strip_on_a_slope(law):
    """A ribbon across the runway's zone-2 strip on a hillside: no strip
    tie row touches a ribbon vertex (its own or the strip vertices it
    shares), the strip's other vertices keep theirs, and the published
    ``road_cap_governs`` set is exactly the ribbon's vertices."""
    from auto_patch_v2.constraints import generate
    a0 = _dc.replace(_with(), dem=_SlopeDem())
    a1 = _dc.replace(_with(_way(-3, SOUTH, highway="tertiary")), dem=_SlopeDem())
    pm0, _ = planar_build(a0, classify(a0, law), law)
    pm1, _ = planar_build(a1, classify(a1, law), law)
    cs0, _c, _w = generate(pm0, law, a0)
    cs1, _c, _w = generate(pm1, law, a1)
    from auto_patch_v2.law.tables import airside_stage_roles
    rib = pm1.road_cap_vertices(airside_stage_roles(law))
    assert len(rib) >= 4 and pm0.road_cap_vertices(airside_stage_roles(law)) == frozenset()
    ties1 = _tie_rows(cs1)
    assert ties1, "the strip keeps its tie elsewhere"
    assert not any(v in rib for r in ties1 for v, _c in r.terms)
    # the strip's OTHER vertices are tied exactly as without the ribbon
    # (by coordinate: the arrangement with the ribbon re-numbers vertices)
    def _tied_xy(pm, cs):
        return {pm.vertices[r.terms[0][0]].xy for r in _tie_rows(cs)}
    kept = _tied_xy(pm1, cs1)
    rib_xy = {pm1.vertices[v].xy for v in rib}
    assert kept == _tied_xy(pm0, cs0) - rib_xy
    # the generator and the verify/census read ONE set: the publication
    pub = {tuple(pm1.vertices[v].xy) for v in rib}
    assert pub == rib_xy


def _airside_and_pad_rings(pm, law):
    from auto_patch_v2.law.tables import is_rigid_role
    air = rolled_on_roles(law)
    return sorted((f.role, f.ref, tuple(pm.vertices[v].xy
                                        for v in pm.ring_vertices(f.ring)))
                  for f in pm.faces.values()
                  if f.role in air or is_rigid_role(law, f.role))


def test_a_ribbon_along_a_pad_edge_mints_no_pad_or_airside_node(law):
    """30z (1) / 30aa rule 10, round 6: the ribbon's pass leaves the
    WHOLE finished airside byte-identical — aircraft pavement AND the pads.
    A ribbon whose kerb runs across a pad's side edge (HECA building117,
    whose frontage-hold vertex moved 13 m) is clipped by the pad and welds
    at its nodes; the arrangement's own census reads 0 added / 0 removed."""
    pad = Building("shed", _rect(700.0, -60.0, 780.0, -41.0), (), "osm", 6.0, 1)
    a0 = _with(buildings=(pad,))
    a1 = _with(_way(-3, SOUTH, highway="tertiary"), buildings=(pad,))
    pm0, _ = planar_build(a0, classify(a0, law), law)
    pm1, _ = planar_build(a1, classify(a1, law), law)
    assert any(f.ref.startswith("small_roads:") for f in pm1.faces.values())
    assert _airside_and_pad_rings(pm1, law) == _airside_and_pad_rings(pm0, law)
    assert pm1.registries.pad_airside.get("ribbon_airside_added") == 0
    assert pm1.registries.pad_airside.get("ribbon_airside_removed") == 0
    assert pm1.registries.pad_airside.get("ribbon_rim_mints_left") == 0


def test_the_road_cap_governs_key_is_read_by_the_census_core(law):
    """``verify/strips.runway_edge_tie`` skips a point inside the published
    set and reads every other point as before — one core for the verify
    and ``check_grade``."""
    from auto_patch_v2.verify.strips import road_cap_geometry
    g = road_cap_geometry([[60.0, -135.0]], lambda la, lo: ((lo + 135.0) * 1e5, (la - 60.0) * 1e5), law)
    r = float(law.tables.emit.identity.min_distinct_spacing_m)
    from shapely.geometry import Point
    assert g.covers(Point(0.0, 0.0)) and g.covers(Point(0.5 * r, 0.0))
    assert not g.covers(Point(3.0 * r, 0.0))
    assert road_cap_geometry(None, None, law) is None


# ── ROUND 8 (lane roadmint100h; #100 master decision option (c)): STAGE 1
# IS ASSEMBLED ON THE RIBBON-FREE MAP (``pipeline/stage_one_map``) ────────
#: a road crossing the runway's END STRIP 4 m past the threshold: the strip
#: ring's own pairs on the runway rim carry stage-1 rows (end skirt / RESA)
#: that the ribbon displaces on the full map — HECA's round-6 class
RWY_END = ((1004.0, -60.0), (1004.0, 60.0))


def _stage1_population(pm, cs, law):
    """Stage 1's whole assembled population, keyed canonically (11-dp
    lat/lon): one-sided law rows, least-squares rows by owner, columns,
    triangles and sheet faces — what ``--stage1-dump`` diffs."""
    from collections import Counter

    from auto_patch_v2.solve.design import assemble, stage_split
    from auto_patch_v2.solve.design_report import DesignReport
    from auto_patch_v2.solve.design_roles import (airside_stage_roles, bend_roles,
                                                  ruling_head)
    from auto_patch_v2.solve.rows import _face_triangles
    drop_v, foreign = stage_split(pm, cs, law)
    rep = DesignReport()
    s_roles = airside_stage_roles(law)
    base = assemble(pm, cs, law, rep, drop=drop_v, fixed=foreign, stage_roles=s_roles)

    def key(v):
        lat, lon = pm.vertices[v].key
        return f"{lat:.11f},{lon:.11f}"
    one = Counter((row.source.generator, ruling_head(row),
                   tuple(sorted((key(v), round(c, 6)) for v, c in terms)), round(hi, 6))
                  for terms, hi, row in base.one)
    cols: dict = {}
    for v in range(len(pm.vertices)):
        if base.red.col[v] >= 0:
            cols.setdefault(int(base.red.col[v]), []).append(key(v))
    col_key = {c: min(vs) + f"#{len(vs)}" for c, vs in cols.items()}
    terms: dict = {}
    for r_, c_, v_ in zip(base.rows.r, base.rows.c, base.rows.v):
        terms.setdefault(int(r_), []).append((col_key[int(c_)], round(float(v_), 6)))
    ls = Counter((str(base.rows.owner[i][0]), tuple(sorted(terms.get(i, ()))),
                  round(float(base.rows.b[i]), 6)) for i in range(base.rows.n))
    roles = set(bend_roles(law)) & set(s_roles)
    faces, tris = set(), Counter()
    for f in pm.faces.values():
        vs = [v for ring in (f.ring, *f.holes) for v in pm.ring_vertices(ring)]
        if f.role not in roles or any(v in drop_v for v in vs):
            continue
        faces.add((f.role, tuple(sorted({key(v) for v in vs}))))
        for a, b, c in _face_triangles(pm, f.id):
            tris[tuple(sorted((key(a), key(b), key(c))))] += 1
    return {"one": one, "ls": ls, "cols": sorted(col_key.values()),
            "faces": faces, "tris": tris}


def _derive(airport, law):
    from auto_patch_v2.constraints import generate
    from auto_patch_v2.constraints.no_step import hold_pass

    def run(cl0):
        pm0, _ = planar_build(airport, cl0, law)
        cs0, _c, _w = generate(pm0, law, airport)
        return pm0, cs0, None, hold_pass(pm0, law)
    return run


def test_stage_one_is_assembled_on_the_ribbon_free_map(law):
    """A ribbon crossing the runway's end strip displaces the strip ring
    whose pairs on the runway rim carry stage-1 rows: on the FULL map the
    stage-1 population loses them (the fixture discriminates).  Stage 1
    assembled on the RIBBON-FREE map (``stage_one_problem``) is the
    no-ribbon airport's — one-sided rows, least-squares rows, columns,
    triangles and sheet faces identical — and the ribbon reaches no stage-1
    vertex."""
    from auto_patch_v2.constraints import generate
    from auto_patch_v2.pipeline.stage_one_map import ribbon_free, stage_one_problem
    a0, a1 = _with(), _with(_way(-3, RWY_END, highway="tertiary"))
    cl0, cl1 = classify(a0, law), classify(a1, law)
    assert ribbon_free(cl0) is None and _ribbons(cl1)
    pm0, _ = planar_build(a0, cl0, law)
    pm1, _ = planar_build(a1, cl1, law)
    cs0, _c, _w = generate(pm0, law, a0)
    cs1, _c, _w = generate(pm1, law, a1)
    ref = _stage1_population(pm0, cs0, law)
    full = _stage1_population(pm1, cs1, law)
    lost = ref["one"] - full["one"]
    assert sum(lost.values()) > 0 and {k[0] for k in lost} == {"strips"}, \
        "the fixture must discriminate: the full map's stage 1 loses strip rows"
    s1 = stage_one_problem(cl1, _derive(a1, law)).bind(pm1)
    got = _stage1_population(s1.pm, s1.cs, law)
    for k in ("one", "ls", "cols", "faces", "tris"):
        assert got[k] == ref[k], k
    assert s1.unmapped == 0          # every ribbon-free vertex is on the full map
    rib_v = {v for f in pm1.faces.values() if is_osm_ribbon(f)
             for ring in (f.ring, *f.holes) for v in pm1.ring_vertices(ring)}
    # no ribbon-own vertex (one not on the full map's airside) is a stage-1
    # column: the ribbon contributes stage-2 rows only
    from auto_patch_v2.solve.design import stage_split
    from auto_patch_v2.solve.design_roles import airside_stage_vertices
    drop1, _f = stage_split(s1.pm, s1.cs, law)
    cols1 = {s1.to_full(v) for v in s1.pm.vertices if v not in drop1}
    own = rib_v - set(airside_stage_vertices(pm1, law))
    assert own and not (own & cols1)


def test_the_staged_solve_leaves_every_airside_value_of_the_ribbon_free_airport(law):
    """``solve_design(stage1=...)``: stage 1 on the ribbon-free map, its
    levels carried onto the full map by coordinate — every airside value of
    the airport with the ribbon equals the airport without it, exactly."""
    from auto_patch_v2.constraints import generate
    from auto_patch_v2.constraints.no_step import hold_pass
    from auto_patch_v2.pipeline.stage_one_map import stage_one_problem
    from auto_patch_v2.solve import solve_design
    from auto_patch_v2.solve.design_roles import airside_stage_vertices
    a0, a1 = _with(), _with(_way(-3, RWY_END, highway="tertiary"))
    cl0, cl1 = classify(a0, law), classify(a1, law)
    pm0, _ = planar_build(a0, cl0, law)
    cs0, _c, _w = generate(pm0, law, a0)
    sol0, _r0 = solve_design(pm0, cs0, law, hold=hold_pass(pm0, law))
    pm1, _ = planar_build(a1, cl1, law)
    cs1, _c, _w = generate(pm1, law, a1)
    s1 = stage_one_problem(cl1, _derive(a1, law)).bind(pm1)
    sol1, rep1 = solve_design(pm1, cs1, law, hold=hold_pass(pm1, law), stage1=s1)
    assert rep1.stages["stage1_map"]["levels_unmapped"] == 0
    z0 = {pm0.vertices[v].xy: sol0.z[v] for v in airside_stage_vertices(pm0, law)}
    at1 = {pm1.vertices[v].xy: v for v in range(len(pm1.vertices))}
    assert z0 and all(sol1.z[at1[xy]] == z for xy, z in z0.items())


def test_the_lock_is_the_full_maps_airside_only(law):
    """HECA 30.1247,31.3956: pads only the full map carries closed a yard off
    to aircraft; it is groundside there, and stage 1's apron locked its edge
    (39 levels, 2.48 m).  A level is locked where the full map has airside."""
    from auto_patch_v2.constraints import generate
    from auto_patch_v2.constraints.no_step import hold_pass
    from auto_patch_v2.pipeline.stage_one_map import stage_one_problem
    from auto_patch_v2.solve import solve_design
    from auto_patch_v2.solve.design_roles import airside_stage_vertices
    a1 = _with(_way(-3, RWY_END, highway="tertiary"))
    cl1 = classify(a1, law)
    pm1, _ = planar_build(a1, cl1, law)
    s1 = stage_one_problem(cl1, _derive(a1, law)).bind(pm1)
    before = airside_stage_vertices(pm1, law)
    shut = max((f for f in pm1.faces.values() if f.role == "apron"), key=lambda f: f.id)
    pm1.faces[shut.id] = _dc.replace(shut, role="groundside_pavement", side="groundside")
    air = airside_stage_vertices(pm1, law)
    assert before - air                      # the fixture discriminates
    cs1, _c, _w = generate(pm1, law, a1)
    _sol, rep = solve_design(pm1, cs1, law, hold=hold_pass(pm1, law), stage1=s1)
    locked = {r.v for r in rep.levels["rows"] if r.source.generator == "lock"}
    assert locked and locked <= air

"""Twin of owner RULINGS 2026-12-09g (``classify/portal_deck`` and its reader
``planar/covered_ground``): the groundside pavement between the airside and
a portal in a cut is the tunnel's DECK -- lifted to the ground beside the
cover like the airside over the bore (#714), level with it, up to the
portal's BACK face; under the portal the ground is the cut's, and the back
face is the walled, claimed mouth.

Synthetic: a plane at 300 m with a 20 m-deep cut 80 m wide along the y axis
(a bare-earth DEM of a covered road), the bore mapped ``tunnel=yes`` from
y = -100 to +100, a runway at |y| <= 25, a groundside page y 25..60 and a
portal frame over y 45..70 (its back face at y = 45)."""
from __future__ import annotations

import types

import numpy as np
import pytest
from auto_patch_v2.airport.cut_portal import CutPortal
from auto_patch_v2.classify.portal_deck import cut_back_at_portals
from auto_patch_v2.classify.roles import Cell, Classification
from auto_patch_v2.law import Law
from auto_patch_v2.model.airport import OsmWay
from auto_patch_v2.planar.covered_ground import covered_ground
from shapely.geometry import Point, Polygon, box

LAW = Law.for_airport("ZZZZ")
_BORE = {"highway": "service", "tunnel": "yes", "layer": "-1"}


class _CutDem:
    def z_many(self, xs, ys):
        return np.where(np.abs(np.asarray(xs, dtype=float)) < 40.0, 280.0, 300.0)

    def z(self, x, y):
        return float(self.z_many([x], [y])[0])


def _cell(i, role, ref, b, side="groundside"):
    ring = tuple(box(*b).exterior.coords)[:-1]
    return Cell(i, role, ref, ring, (), None, None, side, role, {})


def _runway():
    return Cell(0, "runway", "10/28", tuple(box(-500, -25, 500, 25).exterior.coords)[:-1],
                (), 4, "E", "airside", "runway", {})


def _portal():
    return CutPortal("dsf:obj1", "objects/portal.obj", box(-60.0, 45.0, 60.0, 70.0), 20.0,
                     0.0, 20.5, (-1,), 280.0, 300.0)


def _airport(portals=()):
    bore = OsmWay(-1, "big_roads", ((0.0, -100.0), (0.0, 100.0)), False, _BORE)
    return types.SimpleNamespace(dem=_CutDem(), osm_ways=(bore,), cut_portals=tuple(portals))


def _classify(cells, portals):
    got, stats = cut_back_at_portals(cells, _airport(portals), LAW, 1.0, 0.3)
    return Classification(tuple(got), (), {}, ()), stats


def _lift(cls, portals, pts):
    xs = np.array([p[0] for p in pts], dtype=float)
    ys = np.array([p[1] for p in pts], dtype=float)
    return covered_ground(_airport(portals), cls, LAW, xs, ys, _CutDem().z_many(xs, ys),
                          portals=tuple(portals))


def test_the_deck_page_ends_at_the_portals_back_face():
    cls, stats = _classify([_runway(), _cell(1, "groundside_pavement", "dsf:objpav1",
                                             (-60, 25, 60, 60))], (_portal(),))
    page = next(c for c in cls.cells if c.ref == "dsf:objpav1")
    assert Polygon(page.ring).bounds == pytest.approx((-60.0, 25.0, 60.0, 45.0))
    assert stats["portal_deck_cells"] == 1
    assert stats["portal_deck_cut_m2"] == pytest.approx(120.0 * 15.0)


def test_the_deck_is_lifted_level_with_the_airside_and_drops_under_the_portal():
    p = _portal()
    cls, _s = _classify([_runway(), _cell(1, "groundside_pavement", "dsf:objpav1",
                                          (-60, 25, 60, 60))], (p,))
    z, rep = _lift(cls, (p,), [(0.0, 10.0), (0.0, 35.0), (10.0, 44.0), (0.0, 55.0)])
    assert z[:3] == pytest.approx([300.0, 300.0, 300.0])   # runway and deck, one level
    assert z[3] == pytest.approx(280.0)                    # under the portal: the cut
    (ring, depth, path), = rep.mouth_walls                 # ONE mouth: the back face
    assert path == "objects/portal.obj" and depth == pytest.approx(20.0)
    wall = Polygon(ring)                                   # the cut beyond, not the deck
    assert wall.contains(Point(0.0, 55.0)) and not wall.intersects(Point(0.0, 35.0))
    (ways, (x, y), portal), = rep.portal_mouths
    assert portal == "dsf:obj1" and y == pytest.approx(45.0, abs=1.0)


def test_without_a_portal_the_groundside_page_is_not_the_deck():
    cls, stats = _classify([_runway(), _cell(1, "groundside_pavement", "dsf:objpav1",
                                             (-60, 25, 60, 60))], ())
    assert stats["portal_deck_cells"] == 0
    z, rep = _lift(cls, (), [(0.0, 10.0), (0.0, 35.0)])
    assert z == pytest.approx([300.0, 280.0]) and rep.mouth_walls == []


def test_a_page_off_the_airside_or_a_mapped_road_is_no_deck():
    p = _portal()
    cells = [_runway(),
             _cell(1, "groundside_pavement", "dsf:objpav2", (-60, 30, 60, 60)),  # 5 m gap
             _cell(2, "service_road", "small_roads:-5", (-5, 25, 5, 90))]       # cut road
    cls, stats = _classify(cells, (p,))
    assert stats["portal_deck_cells"] == 0
    assert {c.ref: Polygon(c.ring).area for c in cls.cells} == pytest.approx(
        {"10/28": 1000.0 * 50.0, "dsf:objpav2": 120.0 * 30.0, "small_roads:-5": 10.0 * 65.0})
    z, _rep = _lift(cls, (p,), [(20.0, 35.0)])
    assert z == pytest.approx([280.0])


def test_a_chain_of_pages_reaches_the_portal():
    """The page touching the airside is the deck when a page it touches
    reaches the portal (KATL: a service-road page, then the lot)."""
    p = _portal()
    cells = [_runway(), _cell(1, "service_road", "dsf:objpav3", (-60, 25, 60, 32)),
             _cell(2, "groundside_pavement", "dsf:objpav4", (-60, 32, 60, 60))]
    cls, stats = _classify(cells, (p,))
    assert stats["portal_deck_cells"] == 1                  # only the one over the plan
    z, _rep = _lift(cls, (p,), [(0.0, 28.0), (0.0, 40.0)])
    assert z == pytest.approx([300.0, 300.0])


def test_airside_pavement_under_the_portal_is_cut_never_the_runway():
    """The pavement drawn under a portal's roof buried the cut's road (KATL
    ``objpav9``); an apron reaching under the plan ends at its back face,
    the runway family is never cut."""
    p = _portal()
    cells = [_runway(), _cell(1, "apron", "pav9", (-60, 25, 60, 60), "airside"),
             _cell(2, "runway", "09/27", (55, 46, 200, 80), "airside")]
    cls, stats = _classify(cells, (p,))
    got = {c.ref: Polygon(c.ring).bounds for c in cls.cells}
    assert got["pav9"] == pytest.approx((-60.0, 25.0, 60.0, 45.0))
    assert got["09/27"] == pytest.approx((55.0, 46.0, 200.0, 80.0))
    assert stats["portal_airside_cut_m2"] == pytest.approx(120.0 * 15.0)


def test_the_zones_keep_off_the_portals_plan():
    """RULINGS 2026-12-09g (2), #2415 follow-up (lane lportalroad): under the
    portal the ground is the cut's, so no runway zone strip lies under its
    plan -- KATL's zone-2 strip carried road -10688 4-8 m up the cut's slope
    under ``obj36539``'s roof.  The plan is a keep-out (``planar/build``),
    whatever its parts."""
    from auto_patch_v2.airport.cut_portal import plan_rings
    from auto_patch_v2.planar.zones import zone_regions
    from shapely.geometry import MultiPolygon
    from shapely.ops import unary_union
    cells = (_runway(),)
    plan = _portal().plan
    bare = unary_union([z.polygon for z in zone_regions(cells, LAW)])
    assert bare.intersection(plan).area > 0.5 * plan.area    # the band reaches it
    kept = unary_union([z.polygon for z in zone_regions(cells, LAW, plan_rings([_portal()]))])
    assert kept.intersection(plan).area == pytest.approx(0.0, abs=1e-6)
    assert kept.area > 0.5 * bare.area                        # the band stands elsewhere
    two = CutPortal("dsf:obj2", "objects/portal.obj",
                    MultiPolygon([box(-60, 45, -10, 70), box(10, 45, 60, 70)]), 20.0,
                    0.0, 20.5, (-1,), 280.0, 300.0)
    assert len(plan_rings([two])) == 2


# --- the wall foot (spec katl-portal-foot-review-20261209 R2/R3) -----------

_CUT = float(LAW.tables.zones.adjacent_ground.groundside_cutback_m)
_GRID = float(LAW.tables.emit.design.edge_grid_m)


def _cut_m():
    from auto_patch_v2.law.tables import snap_margin_m
    return _CUT + snap_margin_m(LAW)


def _feet(cells, portals, taken=()):
    from auto_patch_v2.planar.portal_foot import foot_cells, portal_foot_pieces
    polys = [Polygon(c.ring) for c in cells]
    return portal_foot_pieces(portals, foot_cells(cells, polys), list(taken), _cut_m(),
                              _GRID, 0.1, _GRID)


def _deck_page():
    return _cell(1, "groundside_pavement", "dsf:objpav1", (-60, 25, 60, 45))


def test_the_decks_edge_on_the_plan_has_a_foot():
    """R2: a deck page ending on the plan gives ONE piece inside the plan,
    the zones' stand-off off the page, ``edge_grid_m`` wide, a vertex every
    ``edge_grid_m``; a ribbon or a zone beside the plan's other sides, or no
    portal, gives none; a two-part plan a piece per part the deck meets."""
    from shapely.geometry import LineString, MultiPolygon
    page, p = _deck_page(), _portal()
    zone = box(-80, 70, 80, 90)
    (ref, g), = _feet([page, _cell(2, "service_road", "small_roads:-5", (-5, 70, 5, 90))],
                      (p,), taken=[zone])
    assert ref == "portal_foot:dsf:obj1#0"
    assert p.plan.buffer(1e-6).contains(g)
    assert g.distance(Polygon(page.ring)) == pytest.approx(_cut_m(), abs=0.01)
    assert g.bounds[3] - g.bounds[1] == pytest.approx(_GRID, abs=0.01)
    xy = list(g.exterior.coords)
    assert max(LineString(xy[k:k + 2]).length for k in range(len(xy) - 1)) <= _GRID + 1e-6
    assert _feet([_cell(2, "service_road", "small_roads:-5", (-5, 25, 5, 45))], (p,)) == []
    assert _feet([page], ()) == []
    two = CutPortal("dsf:obj2", "objects/portal.obj",
                    MultiPolygon([box(-60, 45, -10, 70), box(10, 45, 60, 70)]), 20.0,
                    0.0, 20.5, (-1,), 280.0, 300.0)
    assert len(_feet([page], (two,))) == 2


def test_an_airside_junction_on_the_plan_has_a_foot_never_the_runway():
    """R2: the airside junction ending on the plan (KATL -2189 / -2192) gets
    the same foot; the runway family never stands as a deck."""
    p = _portal()
    jn = _cell(1, "junction", "pav7", (-60, 25, 60, 45), "airside")
    assert len(_feet([jn], (p,))) == 1
    rw = Cell(1, "runway", "09/27", tuple(box(-60, 25, 60, 45).exterior.coords)[:-1],
              (), 4, "E", "airside", "runway", {})
    assert _feet([rw], (p,)) == []


def test_every_foot_vertex_is_pinned_on_the_dem_and_never_tied():
    """R2: every foot vertex carries a hard pin at its ``dem_z`` (the
    portal's row of ``fill_toe_pins``), ``covered_ground`` lifts none (the
    foot stands the stand-off off the deck), and the runway-edge tie skips
    a vertex carried by foot faces alone -- never a classless strip's."""
    from auto_patch_v2.constraints.fill_bank import PORTAL_RULING, fill_toe_pins
    from auto_patch_v2.model.planar import portal_foot_vertices
    page, p = _deck_page(), _portal()
    (ref, g), = _feet([page], (p,))
    ring = list(g.exterior.coords)[:-1]
    n = len(ring)
    dem = _CutDem()
    verts = {k: types.SimpleNamespace(xy=xy, dem_z=dem.z(*xy), incident_faces=(1,))
             for k, xy in enumerate(ring)}
    verts[n] = types.SimpleNamespace(xy=(0.0, 80.0), dem_z=280.0, incident_faces=(2,))
    faces = {1: types.SimpleNamespace(id=1, role="graded_strip", ref=ref, ring=tuple(range(n)),
                                      holes=()),
             2: types.SimpleNamespace(id=2, role="graded_strip", ref="adjacent_ground:x",
                                      ring=(n,), holes=())}
    edges = {k: types.SimpleNamespace(a=k, b=(k + 1) % n, left_face=1, right_face=None)
             for k in range(n)}
    pm = types.SimpleNamespace(vertices=verts, faces=faces, edges=edges, object_floors=(),
                               bridge_stacks=(), agp_groups=(),
                               ring_vertices=lambda r: list(r))
    ap = types.SimpleNamespace(deck_stacks=(), agp_groups=(), dem=dem)
    pins = {r.v: r for r in fill_toe_pins(pm, LAW, ap) if r.source.ruling == PORTAL_RULING}
    assert set(pins) == set(range(n))
    assert all(pins[k].z == pytest.approx(verts[k].dem_z) for k in range(n))
    assert portal_foot_vertices(pm) == frozenset(range(n))      # never vertex n
    cls, _s = _classify([_runway(), _cell(1, "groundside_pavement", "dsf:objpav1",
                                          (-60, 25, 60, 60))], (p,))
    z, _rep = _lift(cls, (p,), ring)
    assert z == pytest.approx(dem.z_many([q[0] for q in ring], [q[1] for q in ring]))


def _bore(deg):
    """A bore crossing the deck's edge (y = 45) at ``deg`` degrees."""
    import math

    from shapely.geometry import LineString
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    pts = ((-60 * c, 45 - 60 * s), (60 * c, 45 + 60 * s))
    return types.SimpleNamespace(line=LineString(pts),
                                 ways=(types.SimpleNamespace(id=-1, points=pts),))


def _site(pts):
    """Synthetic frame metres -> (lat, lon) at the equator."""
    from drawn_roads import _M_PER_DEG
    return [(y / _M_PER_DEG, x / _M_PER_DEG) for x, y in pts]


@pytest.fixture()
def _harness_path(monkeypatch):
    import sys
    from pathlib import Path
    here = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(here / "tools"))
    monkeypatch.syspath_prepend(str(here / "tools" / "harness"))
    yield
    sys.modules.pop("drawn_roads", None)


@pytest.mark.parametrize("deg", [15.0, 90.0])
def test_the_mouth_is_claimed_on_the_wall_line(deg, _harness_path):
    """R3: the published mouth of a bore crossing the deck's edge lies in
    the stand-off gap, within 0.5 m of its middle, and the gate exempts every
    sample pair of a cliff across that gap, at 15 and at 90 degrees."""
    import math

    import drawn_roads as DR
    from auto_patch_v2.planar.portal_foot import foot_cells, foot_mouths
    page, p = _deck_page(), _portal()
    b = _bore(deg)
    (ways, (x, y), oid), = foot_mouths((p,), foot_cells([page], [Polygon(page.ring)]), [b],
                                       _cut_m(), _GRID)
    assert ways == (-1,) and oid == "dsf:obj1"
    assert abs(y - (45.0 + 0.5 * _cut_m())) <= 0.5
    (la, lo), = _site([(x, y)])
    test = DR._straddles([(frozenset({-1}), la, lo)], 0.0)
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    t0 = (45.0 - 45.0) / s                         # station of the deck's edge on the axis
    pts = [(t * c, 45.0 + t * s) for t in [t0 - 3.0 + k for k in range(12)]]
    ll = _site(pts)
    for a, bb, pa, pb in zip(ll, ll[1:], pts, pts[1:], strict=False):
        if pa[1] < 45.0 + _cut_m() and pb[1] > 45.0:      # a pair over the gap
            assert test(-1, a, bb), (deg, pa, pb)


def _ramp_sample(knots):
    """``sample(lon, lat)``: the drawn mesh along the bore at x = 0, linear
    between ``knots`` ``[(y, z)]`` (the patch's vertices on it)."""
    from drawn_roads import _M_PER_DEG
    ys = [k[0] for k in knots]
    zs = [k[1] for k in knots]
    return lambda lo, la: float(np.interp(la * _M_PER_DEG, ys, zs))


def test_the_predictor_passes_with_the_foot_and_fails_without(monkeypatch, _harness_path):
    """The twin the first round lacked: the road gate's judge
    (``drawn_roads.road_layer``, what ``roadstep.site_row`` runs) over the
    patch's vertices along the bore.  With the foot the drop from the deck
    (300) to the cut's floor (280) is inside the stand-off gap and the R3
    claim covers it; without it the core mesh's first floor vertex stands
    9 m in and the ramp is judged a road step."""
    import drawn_roads as DR
    from auto_patch_v2.planar.portal_foot import foot_cells, foot_mouths
    page, p = _deck_page(), _portal()
    run = _site([(0.0, y) for y in range(20, 80)])
    monkeypatch.setattr(DR, "road_lines", lambda *_a, **_k: [(-1, "service", run, True)])
    site = [("cliff", 45.0 / DR._M_PER_DEG, 0.0, 40.0)]
    (_w, (x, y), _o), = foot_mouths((p,), foot_cells([page], [Polygon(page.ring)]),
                                    [_bore(90.0)], _cut_m(), _GRID)
    foot = _ramp_sample([(20.0, 300.0), (45.0, 300.0), (45.0 + _cut_m(), 280.0),
                         (80.0, 280.0)])
    got = DR.road_layer(site, foot, "-", mouths=[(frozenset({-1}), *_site([(x, y)])[0])])
    assert got["sites"][0]["verdict"] == "PASS"
    bare = _ramp_sample([(20.0, 300.0), (45.0, 300.0), (54.0, 280.0), (80.0, 280.0)])
    got = DR.road_layer(site, bare, "-", mouths=[(frozenset({-1}), *_site([(0.0, 45.0)])[0])])
    assert got["sites"][0]["verdict"] == "FAIL"
    assert got["sites"][0]["max_step_m"] > 0.5

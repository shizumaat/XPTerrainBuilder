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

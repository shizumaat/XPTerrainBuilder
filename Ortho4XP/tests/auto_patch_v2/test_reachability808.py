"""PAVEMENT AIRCRAFT CANNOT REACH IS GROUNDSIDE (owner RULINGS 2026-10-19ag,
issue #808, ``classify/reachability``).

The KCLT shape, in the abstract: a taxiway, an apron along it, and a long
building standing on the apron's far edge; pavement wraps the building's
ends and far side and joins the apron only through gaps narrower than the
serving taxiway.  That pavement is groundside; the apron stays apron.  A
small hangar with taxiable apron all round divides nothing.
"""
from __future__ import annotations

import numpy as np
import pytest
from auto_patch_v2.classify.reachability import Bounds, unreachable_aprons
from auto_patch_v2.classify.rules import load_rules
from auto_patch_v2.law import Law
from auto_patch_v2.law.tables import role_side
from shapely.geometry import LineString, Point, Polygon, box

TAXI = box(0.0, 0.0, 400.0, 25.0)                 # a letter-F taxiway
APRON = box(0.0, 25.0, 400.0, 125.0)


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


def _final(*faces):
    return [["primary_parallel", "twy", TAXI, "F", {}, "taxi"],
            ["apron", "apronA", APRON, None, {}, "apron"],
            *[["apron", ref, g, None, {}, "apron"] for ref, g in faces]]


def test_pavement_behind_a_building_through_narrow_gaps_is_groundside(law):
    # the building stands on the apron's far edge, x 100..300, y 125..155;
    # the lot wraps it from x 90..310 out to y 205, joined to the apron only
    # by the two 10 m gaps at its ends (x 90..100 and 300..310)
    lot = box(90.0, 125.0, 310.0, 205.0).difference(box(100.0, 125.0, 300.0, 155.0))
    final = _final(("lotB", lot))
    rep = unreachable_aprons(final, [], law, load_rules())
    roles = {f[1]: f[0] for f in final}
    assert roles["apronA"] == "apron"
    assert role_side(law, roles["lotB"]) == "groundside"
    assert rep["reach_demoted"] == 1


def test_a_hangar_with_apron_all_round_divides_nothing(law):
    # a 40 x 30 m hangar in a 200 x 120 m apron pocket: 30 m and more of
    # pavement on every side
    pocket = box(100.0, 125.0, 300.0, 245.0).difference(box(180.0, 170.0, 220.0, 200.0))
    final = _final(("pocket", pocket))
    rep = unreachable_aprons(final, [], law, load_rules())
    assert {f[1]: f[0] for f in final}["pocket"] == "apron"
    assert rep["reach_demoted"] == 0


def test_a_stand_beyond_the_gap_keeps_the_apron(law):
    lot = box(90.0, 125.0, 310.0, 205.0).difference(box(100.0, 125.0, 300.0, 155.0))
    final = _final(("lotB", lot))
    unreachable_aprons(final, [], law, load_rules(), [(200.0, 180.0)])
    assert {f[1]: f[0] for f in final}["lotB"] == "apron"


def test_a_street_drawn_on_the_apron_page_is_no_apron_however_many_pages(law):
    """RULINGS 2026-12-22b, KMRY 36.5870,-121.8494: the street beyond the
    aircraft's ground is drawn as pages of a few hundred m2 each; together
    they are one street, and a corner alone stays the apron it touches."""
    street = [(f"page{i}", box(40.0 * i, 125.0, 40.0 * (i + 1), 135.0)) for i in range(3)]
    corner = ("corner", box(300.0, 125.0, 320.0, 135.0))
    final = _final(*street, corner)
    unreachable_aprons(final, [], law, load_rules(), ground=box(0.0, 0.0, 400.0, 125.0))
    roles = {f[1]: f[0] for f in final}
    assert all(role_side(law, roles[k]) == "groundside" for k, _g in street)
    assert roles["corner"] == roles["apronA"] == "apron"
    # an apron in two parts either side of the street stays apron, unmarked
    final = _final()
    unreachable_aprons(final, [], law, load_rules(),
                       ground=box(0.0, 0.0, 180.0, 125.0).union(box(220.0, 0.0, 400.0, 125.0)))
    assert sorted((f[0] == "apron", "#beyond" in f[1]) for f in final[1:]) == [
        (False, True), (True, False), (True, False)]


class _Survey:
    """The ground of ``_out_to_its_bounds``: ``z(x, y)``."""

    def __init__(self, z):
        self.airport, self._z = type("A", (), {"dem": self})(), z

    def z_many(self, xs, ys):
        return self._z(xs, ys)


@pytest.mark.parametrize("extra,z,side", [
    ({}, None, "airside"),
    # a mapped car park beside it, or a parking aisle along it
    ({"car_parks": [box(400.0, 130.0, 420.0, 200.0)]}, None, "groundside"),
    ({"aisles": [LineString([(50.0, 150.0), (350.0, 150.0)])]}, None, "groundside"),
    # open earthworks: the ground is no pavement's
    ({}, lambda x, y: 3.0 * np.sin(y / 9.0), "groundside"),
    ({}, lambda x, y: 0.08 * y, "groundside"),
    ({}, lambda x, y: 0.01 * y, "airside")])
def test_an_old_hold_bay_is_apron_out_to_the_road_that_bounds_it(law, extra, z, side):
    """RULINGS 2026-12-23o (KPHX 33.4384,-112.0277): the pavement running on
    from the apron past the aircraft's ground is apron up to the road along
    its far side; the road and what lies past it are not."""
    page = box(0.0, 125.0, 400.0, 300.0)
    road = LineString([(-10.0, 230.0), (410.0, 230.0)])
    final = _final(("page", page))
    unreachable_aprons(final, [], law, load_rules(), ground=box(0.0, 0.0, 400.0, 125.0),
                       bounds=Bounds([road], **extra), surface=z and _Survey(z))

    def role(y):
        return next(f[0] for f in final if f[2].contains(Point(200.0, y)))
    assert role_side(law, role(180.0)) == side
    assert role_side(law, role(230.0)) == role_side(law, role(270.0)) == "groundside"
    # the road that bounds the apron is named the road, the lot past it is not
    assert (role(230.0) == "service_road") is (side == "airside")
    assert role(270.0) != "service_road"


def test_a_union_of_roads_and_buildings_that_geos_refuses_stops_no_airport(law):
    """LFMN, LGAV: one road and one outline of the map, far from the apron, and GEOS gave
    their union back with one outline in another; the lot beside them could not be read."""
    from shapely.ops import unary_union
    away = LineString([(-1152.084, 405.949), (-1145.452, 365.95), (-1129.723, 368.481),
                       (-1136.226, 408.624)])
    outline = Polygon(
        [(-1136.7281722905632, 258.5203212284548), (-1157.726832967604, 423.66518434622736),
         (-1114.4322028674517, 417.9705819703162)],
        [[(-1150.5003700962484, 368.0144874724651), (-1144.7487446402397, 362.45524998196373),
          (-1147.2400680350236, 364.863240301079)]])
    assert not unary_union([away.buffer(3.0), outline]).is_valid
    final = _final(("page", box(0.0, 125.0, 400.0, 300.0)),
                   ("lot", box(-1146.0, 405.0, -1095.0, 431.0)))
    unreachable_aprons(final, [], law, load_rules(), ground=box(0.0, 0.0, 400.0, 125.0),
                       bounds=Bounds([LineString([(-10.0, 230.0), (410.0, 230.0)]), away],
                                     buildings=[outline]))
    role = {y: next(f[0] for f in final if f[2].contains(Point(200.0, y))) for y in (180, 230, 270)}
    assert role[180] == "apron" and role[230] == "service_road" and role[270] not in (
        "apron", "service_road")


def test_the_edge_of_a_face_on_the_snap_grid_is_read_off_it():
    """LDSP: the edge had the grid of the face it was cut from, and the band along it came
    back crossing itself; the airport stopped on it."""
    import shapely
    from auto_patch_v2.classify.reachability import _road_along
    edge = shapely.set_precision(LineString([
        (215.99, -16.01), (219.98, -15.66), (256.77, 12.68), (237.27, -33.0), (235.36, -33.86),
        (264.96, -73.61)]), 0.01)
    assert not edge.buffer(12.0).is_valid
    face = Polygon([(-302.14, -335.65), (-198.97, -300.18), (265.06, -3.83)])
    got = _road_along(face, edge, [LineString([(205.0, -42.0), (265.06, -3.83)])], load_rules())
    assert got.is_valid and got.area > 40.0


def test_a_building_and_a_road_with_apron_all_round_stand_on_the_apron(law):
    final = _final(("page", box(0.0, 125.0, 400.0, 300.0)))
    unreachable_aprons(final, [], law, load_rules(), [(200.0, 280.0)],
                       ground=box(0.0, 0.0, 400.0, 125.0).union(box(0.0, 270.0, 400.0, 300.0)),
                       bounds=Bounds([LineString([(-10.0, 230.0), (410.0, 230.0)])],
                                     buildings=[box(150.0, 160.0, 250.0, 190.0)]))
    assert {f[0] for f in final if f[1].startswith("page")} == {"apron"}


def test_the_road_that_bounds_an_apron_is_the_road_past_the_taxiway_too(law):
    """KPHX's road round 33.4384, -112.0277 ran on along the taxiway's own
    page, taxi class for 704 m; one across the taxiway stays taxiway."""
    way = box(400.0, 125.0, 900.0, 235.0)
    final = [*_final(("page", box(0.0, 125.0, 400.0, 300.0))),
             ["primary_parallel", "way", way, "E", {}, "corridor"]]
    along = LineString([(-10.0, 230.0), (910.0, 230.0)])
    across = LineString([(650.0, 100.0), (650.0, 300.0)])
    unreachable_aprons(final, [], law, load_rules(), ground=box(0.0, 0.0, 400.0, 125.0),
                       bounds=Bounds([along, across]))

    def role(x, y):
        return next(f[0] for f in final if f[2].contains(Point(x, y)))
    assert role(200.0, 230.0) == role(700.0, 230.0) == "service_road"
    assert role(650.0, 180.0) == role(700.0, 215.0) == "primary_parallel"


def test_a_lot_the_bounding_road_cuts_off_from_the_airside_is_no_apron(law):
    """KPHX 33.43620, -112.01229: cars parked past the road, apron by its page."""
    row, road = box(400.0, 125.0, 700.0, 240.0), LineString([(-10.0, 230.0), (710.0, 230.0)])
    final = [*_final(("page", box(0.0, 125.0, 400.0, 300.0))),
             ["apron", "side", row, None, {}, "apron"]]
    unreachable_aprons(final, [], law, load_rules(),
                       ground=box(0.0, 0.0, 700.0, 125.0).union(row), bounds=Bounds([road]))

    def role(x, y):
        return next(f[0] for f in final if f[2].contains(Point(x, y)))
    assert role(600.0, 180.0) == "apron" and role(600.0, 230.0) == "service_road"
    assert role_side(law, role(600.0, 238.0)) == "groundside"


@pytest.mark.parametrize("round_it", [False, True])
def test_what_a_pages_routes_leave_is_taxiway_only_on_aircraft_ground(law, round_it):
    """KDFW 32.88578, -97.01952: a hangar and its car side, taxi family by the
    page's width alone; KPHX's fire station yard has the airside round it."""
    yard = box(0.0, 125.0, 400.0, 300.0)
    final = [*_final(("page", box(0.0, 100.0, 400.0, 125.0))),
             ["junction", "wide", yard, "E", {"q3_taxiway": 1.0, "near_route": 0.0}, "junction"]]
    if round_it:
        final.append(["junction", "side", box(400.0, 0.0, 440.0, 340.0).union(
            box(0.0, 300.0, 440.0, 340.0)), "E", {}, "junction"])
    unreachable_aprons(final, [], law, load_rules(), ground=box(0.0, 0.0, 440.0, 125.0),
                       bounds=Bounds([LineString([(-10.0, 135.0), (450.0, 135.0)])]))
    role = next(f[0] for f in final if f[2].contains(Point(200.0, 220.0)))
    assert role_side(law, role) == ("airside" if round_it else "groundside")


@pytest.mark.parametrize("up,line,kept", [(3.0, 0, False), (0.0, 0, True), (3.0, 1, True)])
def test_a_mapped_apron_only_the_map_knows_up_a_bank_is_none(law, up, line, kept):
    """KMRY 36.58524, -121.84582: a car park and a yard drawn as apron, 3 m over the
    aprons beside it, and the taxiway mapped on it; not one on their level, nor one a
    taxi line is painted on."""
    from types import SimpleNamespace as N

    from auto_patch_v2.classify.sources import off_the_banks
    from auto_patch_v2.model.airport import Airport, OsmWay

    def ring(x0, x1):
        return ((x0, 0.0), (x1, 0.0), (x1, 100.0), (x0, 100.0), (x0, 0.0))
    ap = Airport(
        "ZZZZ", "", None, 0.0, (), (), (N(line_type=line, points=((150.0, 0.0), (150.0, 100.0))),),
        {1: N(xy=(50.0, 0.0)), 2: N(xy=(50.0, 100.0))}, (N(a=1, b=2),), (), (), (),
        (OsmWay(3, "airports", ((60.0, 50.0), (200.0, 50.0)), False, {"aeroway": "taxiway"}),
         *(OsmWay(k, "airports", ring(*x), True, {"aeroway": "apron"})
           for k, x in enumerate(((0.0, 100.0), (110.0, 210.0))))), (), (), None,
        N(z_many=lambda x, _y: np.where(np.asarray(x) > 105.0, up, 0.0)), "",
        authored_ground=N(outlines=()))
    assert {w.id for w in off_the_banks(ap, law).osm_ways} == ({0, 1, 3} if kept else {0})

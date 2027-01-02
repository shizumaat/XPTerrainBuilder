"""#2415 (owner 2026-12-09T00:12Z, CYYZ ``pav100``): A LOT THAT ONLY SHARES AN
EDGE WITH THE TAXI FAMILY STAYS GROUNDSIDE UNLESS A TAXI ROUTE REACHES IT.
"I don't see any airside there, It stands next to pearson service rd, then
there's some open paved area, it's over 150 feet to the edge of the nearest
taxiway."  Twin of ``classify/airside_edge._taxi_route_reaches`` and the §27
taxi-hosted flip (#2134 owner Q2) it narrows."""
from __future__ import annotations

from auto_patch_v2.classify.airside_edge import ENCLOSED_KEY, TAXI_UNREACHED_KEY, airside_edge_flip
from auto_patch_v2.classify.rules import load_rules
from auto_patch_v2.law import Law
import pytest
from shapely.geometry import LineString, box

LAW = Law.for_airport("SYNT")
RULES = load_rules()
#: the taxiway's own centreline, along the shared edge, half its width inside
ALONG = LineString([(50, 0), (50, 100)])
#: a taxilane running from the taxiway into the lot
INTO = LineString([(50, 50), (150, 50)])


def _run(host, routes, lot_role="groundside_pavement"):
    final = [[host, "pav1", box(0, 0, 100, 100), "E", {}, host],
             [lot_role, "pav2", box(100, 0, 200, 100), None,
              {"kind": "lot", "source_class": "lot"}, "lot"]]
    n, _r = airside_edge_flip(final, [], LAW, RULES, taxi_routes=routes)
    return n, final[1]


def test_a_lot_along_a_taxiway_no_route_enters_stays_groundside():
    for routes in ((), [ALONG]):
        n, lot = _run("secondary_parallel", routes)
        assert n == 0 and lot[0] == "groundside_pavement"
        assert lot[4][TAXI_UNREACHED_KEY] >= 100.0


def test_a_lot_a_taxi_route_reaches_is_taxi_family():
    """airside is king: a route into the face keeps #2134's flip."""
    n, lot = _run("secondary_parallel", [ALONG, INTO])
    assert n == 1 and lot[0] == "junction" and TAXI_UNREACHED_KEY not in lot[4]
    # a route that ENDS on the face's edge reaches it too
    n, lot = _run("junction", [LineString([(50, 50), (100, 50)])])
    assert n == 1 and lot[0] == "junction"


def test_an_apron_edge_needs_no_taxi_route():
    """12c: an apron edge makes it airside whatever the taxi routes."""
    n, lot = _run("apron", ())
    assert n == 1 and lot[0] == "apron"


@pytest.mark.parametrize("why, airside, evid, ways", [
    ("a shoulder strip one whole side of which a taxiway runs along", True, {}, ()),
    ("... with a mapped road in it: a road beside a taxiway", False, {},
     [LineString([(112, 0), (112, 400)])]),
    ("... with parked cars on it", False, {"lot_evidence": "E3: 36 parked cars on it"}, ()),
])
@pytest.mark.parametrize("role", ["groundside_pavement", "service_road"])
def test_pavement_the_airside_encloses_is_airside(why, airside, evid, ways, role):
    """HECA ``dsf:objpav434`` (6,137 m2, 16 m wide): a taxiway's shoulder was a
    road, for no route enters it (RULINGS 2026-12-23n, o)."""
    final = [["secondary_parallel", "p", box(0, 0, 100, 400), "E", {}, "corridor"],
             [role, "q", box(100, 0, 125, 400), None, dict(evid), "lot"]]
    airside_edge_flip(final, [], LAW, RULES, taxi_routes=[ALONG], ways=ways)
    assert (final[1][0] == "junction") is airside, why
    assert bool(final[1][4].get(ENCLOSED_KEY)) is airside


def test_an_island_a_road_crosses_is_airside_where_taxiways_run_round_it():
    """KPHX ``pav203``: the infield of two taxiways, a service road across it."""
    island, across = box(0, 0, 60, 300), [LineString([(-50, 150), (110, 150)])]
    ring = box(-40, -40, 100, 340).difference(island)
    for round_it in (ring, ring.difference(box(-50, -50, 110, 160))):
        final = [["cross_connector", "p", round_it, "E", {}, "corridor"],
                 ["groundside_pavement", "q", island, None, {}, "lot"]]
        airside_edge_flip(final, [], LAW, RULES, ways=across)
        assert (final[1][0] == "junction") is (round_it is ring)


@pytest.mark.parametrize("depth, airside", [(300.0, False), (30.0, True)])
def test_a_yard_on_a_little_apron_edge_beside_a_taxiway_is_groundside(depth, airside):
    """KDFW ``pav1095``, a truck yard on 154 m of apron and a taxiway's edge;
    KPHX ``pav227``, the fire station's apron, has the airside round it."""
    final = [["secondary_parallel", "p", box(0, 0, 200, 100), "E", {}, "corridor"],
             ["apron", "a", box(200, 0, 240, 100), None, {}, "apron"],
             ["groundside_pavement", "yard", box(0, 100, 240, 100 + depth), None,
              {"kind": "lot", "source_class": "lot"}, "lot"]]
    road = [LineString([(120, 80), (120, 100 + depth)])]
    airside_edge_flip(final, [], LAW, RULES, ways=road)
    assert (final[2][0] == "junction") is airside


@pytest.mark.parametrize("cars, cover, role", [
    ("E3: 97 parked cars on it", 0.25, "parking_lot"),
    ("E3: 97 parked cars on it", 0.0, "apron"), ("", 0.25, "apron")])
def test_a_car_park_the_map_and_the_cars_both_state_is_no_apron(cars, cover, role):
    """CYYZ ``pol81``, behind the hangars: a quarter of the page is a mapped
    car park and 97 cars stand on it (RULINGS 2026-11-13s (1)); on one of the
    two alone aircraft access decides (2026-12-02b)."""
    final = [["primary_parallel", "p", box(0, -100, 200, 0), "E", {}, "corridor"],
             ["apron", "a", box(0, 0, 200, 100), None, {}, "apron"],
             ["parking_lot", "yard", box(0, 100, 200, 400), None,
              {"kind": "lot", "source_class": "lot", "lot_evidence": cars,
               "source_parking_cover": cover}, "lot"]]
    airside_edge_flip(final, [], LAW, RULES)
    assert final[2][0] == role

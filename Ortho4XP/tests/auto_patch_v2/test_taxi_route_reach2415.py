"""#2415 (owner 2026-12-09T00:12Z, CYYZ ``pav100``): A LOT THAT ONLY SHARES AN
EDGE WITH THE TAXI FAMILY STAYS GROUNDSIDE UNLESS A TAXI ROUTE REACHES IT.
"I don't see any airside there, It stands next to pearson service rd, then
there's some open paved area, it's over 150 feet to the edge of the nearest
taxiway."  Twin of ``classify/airside_edge._taxi_route_reaches`` and the §27
taxi-hosted flip (#2134 owner Q2) it narrows."""
from __future__ import annotations

from auto_patch_v2.classify.airside_edge import TAXI_UNREACHED_KEY, airside_edge_flip
from auto_patch_v2.classify.rules import load_rules
from auto_patch_v2.law import Law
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

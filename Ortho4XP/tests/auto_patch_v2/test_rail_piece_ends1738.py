"""Twins for #1738 / #1739 (owner RULINGS 2026-11-03b (6) Q345 a and the
owner's answers of 2026-11-03; spec ``docs/specs/rail-piece-ends-station-
spec.md`` R1-R6).  Synthetic ways and files; law values read from the
tables, never retyped; nothing here names an airport."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from auto_patch_v2.law import Law
from auto_patch_v2.model.airport import OsmWay
from auto_patch_v2.planar.bore_continuation import continues_underground, tunnel_ends
from auto_patch_v2.planar.end_witness import needs_witness
from auto_patch_v2.planar.structure_approach import _unwitnessed, approach, chains
from shapely.geometry import Polygon

_RAIL_T = {"railway": "rail", "tunnel": "yes", "layer": "-2"}
_SVC_T = {"highway": "service", "tunnel": "yes", "layer": "-1"}


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


def _switch():
    through = OsmWay(-1, "big_roads", ((0.0, 0.0), (0.0, 100.0), (0.0, 200.0)), False, _RAIL_T)
    branch = OsmWay(-2, "big_roads", ((10.0, -80.0), (0.0, 100.0)), False, _RAIL_T)
    return through, branch


def test_r1_a_switch_end_on_an_interior_node_goes_on_underground(law):
    """R1: a branch piece ending on the THROUGH piece's interior node (a
    switch) is no portal -- the tunnel goes on underground there."""
    tn = law.tables.structures.tunnel
    ways = list(_switch())
    bore = next(b for b in chains(ways) if -2 in [w.id for w in b.ways])
    end = (0.0, 100.0)
    inward = (0.1, -0.99)
    path = approach(end, inward, ways, 400.0, tn.admitted_values, tn.approach_turn_max_deg)
    why = continues_underground(bore, inward, path, tunnel_ends(ways, tn.admitted_values),
                                law, 400.0)
    assert why is not None and "-1" in why[0] and why[1].id == -1


def test_r1_the_witness_tool_reads_the_same_switch():
    """R1: ``portal_witness.mapped_mouths`` does not call a switch end a mouth."""
    from auto_patch_v2.airport.portal_witness import mapped_mouths
    got = {(xy, wid) for xy, wid, _k in mapped_mouths(SimpleNamespace(osm_ways=list(_switch())))}
    assert ((0.0, 100.0), -2) not in got
    assert ((10.0, -80.0), -2) in got and ((0.0, 0.0), -1) in got


class _Fence:
    def __init__(self, poly):
        self.p = poly

    def covers(self, g):
        return self.p.covers(g)


def _bore(tags):
    return chains([OsmWay(-1, "b", ((0.0, 0.0), (50.0, 0.0)), False, tags)])[0]


def test_r2_rail_deep_and_fenced_service_ends_need_a_witness(law):
    """R2 (b)/(a)/(c): which ends ask for a per-end portal witness."""
    fence = _Fence(Polygon([(-500, -500), (500, -500), (500, 500), (-500, 500)]))
    deep = str(law.tables.structures.tunnel.deep_layer_max)
    assert needs_witness(_bore({"railway": "rail", "tunnel": "yes"}), (0, 0), law, fence) == "rail"
    deep_bore = _bore({"highway": "primary", "tunnel": "yes", "layer": deep})
    assert needs_witness(deep_bore, (0, 0), law, fence, surfaces=False) == "deep"
    assert needs_witness(deep_bore, (0, 0), law, fence) is None   # a road comes out
    assert needs_witness(_bore(_SVC_T), (0.0, 0.0), law, fence) == "service"
    assert needs_witness(_bore(_SVC_T), (900.0, 0.0), law, fence) is None   # outside the fence
    assert needs_witness(_bore({"highway": "primary", "tunnel": "yes", "layer": "-1"}),
                         (0.0, 0.0), law, fence) is None


class _Witness:
    def __init__(self, answer):
        self.answer = answer

    def at(self, end, path, bore=None):
        return self.answer

    def over(self, bore):          # no generated deck over it (#2131)
        return None


def test_r2_an_unwitnessed_rail_end_is_not_opened_and_a_witnessed_one_is(law):
    bore = _bore(_RAIL_T)
    why = _unwitnessed(bore, (0.0, 0.0), [(0.0, 0.0), (-10.0, 0.0)], law, None, _Witness(None))
    assert why is not None and "no portal witness" in why
    assert _unwitnessed(bore, (0.0, 0.0), [], law, None, _Witness("a pack hard deck")) is None


def test_r5_bore_roads_take_rail_only_for_hard_decks(law):
    from auto_patch_v2.planar.structure_underpass import bore_roads
    ap = SimpleNamespace(osm_ways=[
        OsmWay(-1, "b", ((0.0, 0.0), (50.0, 0.0)), False, {"railway": "rail"}),
        OsmWay(-2, "b", ((0.0, 5.0), (50.0, 5.0)), False, {"highway": "service"})])
    assert [w.id for w in bore_roads(ap, law)] == [-2]
    assert sorted(w.id for w in bore_roads(ap, law, rail=True)) == [-2, -1]


def test_r3_station_corridors_take_every_railway_and_keep_to_the_parts(law):
    from auto_patch_v2.planar.covered_cut import _keep_to_parts, station_corridors
    ap = SimpleNamespace(osm_ways=[
        OsmWay(-1, "b", ((0.0, 0.0), (0.0, 300.0)), False, _RAIL_T),
        OsmWay(-2, "b", ((0.0, -200.0), (0.0, 0.0)), False, {"railway": "rail"})])
    allc = station_corridors(ap, law)
    openc = station_corridors(ap, law, open_only=True)
    assert allc.bounds[1] == pytest.approx(-200.0) and allc.bounds[3] == pytest.approx(300.0)
    assert openc.bounds[3] == pytest.approx(0.0)
    # the station's parts stand over y 0..40: the deep tunnel north of them is
    # not in the level; the open rail joined to them inside the pad is
    station = Polygon([(-10, 0), (10, 0), (10, 40), (-10, 40)])
    pad = Polygon([(-30, -100), (30, -100), (30, 250), (-30, 250)])
    kept = _keep_to_parts(allc.intersection(pad), [(None, station)], openc, 5.0)
    assert kept.bounds[3] <= 45.0 + 1e-6 and kept.bounds[1] == pytest.approx(-100.0)


def test_a_pack_portal_at_the_end_is_its_witness(law):
    """KBUF 1.0.464 (owner 2026-11-04: "the nearer four: two under the
    runway, and two in the parking lot are not getting a ramp or mouth
    object seating"): both service bores carried a pack portal at each end
    (``Road_Tunnel.obj``, ``KBUF_Terminal_Parking_Underpass.obj``), read by
    ``read_portals``, and were refused "no portal witness".  A portal
    pinning the end is witness 6; one beyond the tolerance is none."""
    from auto_patch_v2.airport.portal_objects import Portal
    from auto_patch_v2.planar.end_witness import EndWitness
    from auto_patch_v2.planar.structure_approach import field_region_for
    tol = law.tables.structures.tunnel.object.bore_end_tolerance_m
    pin = Portal("dsf:obj1", "objects/portal.obj", (0.0, 0.0), -9, 6.0, 200.0, (0.0, 0.0))
    ap = SimpleNamespace(osm_ways=[], runways=(), frame=None, partition=None)
    w = EndWitness(field_region_for(ap, law, [], portals=[pin]), law)
    assert "portal.obj" in (w.at((tol - 0.5, 0.0), []) or "")
    assert w.at((tol + 5.0, 0.0), []) is None

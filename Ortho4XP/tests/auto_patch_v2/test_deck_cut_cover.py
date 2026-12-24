"""Twin of ``tools/deck_cut_cover`` (``deck_probe --cut-cover``; owner
2026-11-17 "Be sure the cut goes all the way under anywhere we add a
bridge"): a generated deck whose floor and banks are cut passes; a vertex
left at deck level under the ring fails; an edge from the crest across the
floor fails though its vertices pass; a road bridge's lower road with its
clearance passes, one standing in it fails."""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import numpy as np
import pytest
from auto_patch_v2.law.tables import load_default

_SPEC = importlib.util.spec_from_file_location(
    "deck_cut_cover", Path(__file__).resolve().parents[2] / "tools" / "deck_cut_cover.py")
C = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(C)

LAW = load_default()
#: the bank under every banked deck (``model/deck_bank.deck_bank_slope``)
SLOPE = float(LAW.tables.zones.adjacent_ground.old_dem_fill_slope)
# a deck 40 m along x (end lines x = 0 and x = 40), 20 m wide, 6 m deep
DECK = types.SimpleNamespace(object_id="o4gen_t", witness="generated",
                             ring=((0, -10), (40, -10), (40, 10), (0, 10)),
                             seats_a=((0, -10), (0, 10)), seats_b=((40, -10), (40, 10)),
                             depth_a=6.0, depth_b=6.0)


def _pm(points, edges=()):
    vs = {i: types.SimpleNamespace(xy=p) for i, (p, _z) in enumerate(points)}
    es = {k: types.SimpleNamespace(id=k, a=a, b=b) for k, (a, b) in enumerate(edges)}
    anchors = (types.SimpleNamespace(object_id="o4gen_t", end="a", stations=(0,)),
               types.SimpleNamespace(object_id="o4gen_t", end="b", stations=(1,)))
    pm = types.SimpleNamespace(vertices=vs, edges=es, decks=(DECK,), deck_anchors=anchors)
    return pm, np.array([zz for _p, zz in points], float)


ENDS = [((0.0, 0.0), 10.0), ((40.0, 0.0), 10.0)]


def test_a_cut_floor_and_banks_pass():
    pm, z = _pm(ENDS + [((20.0, 0.0), 4.0), ((4.0, 5.0), 10.0 - SLOPE * 4.0)])
    (q,) = C.cut_cover(pm, z, None, LAW, 0.5)
    assert q["over"] == 0 and q["samples"] == 2


def test_ground_left_under_the_deck_fails():
    pm, z = _pm(ENDS + [((20.0, 0.0), 10.0)])
    (q,) = C.cut_cover(pm, z, None, LAW, 0.5)
    assert q["over"] == 1 and q["worst_m"] == 6.0


def test_an_edge_from_the_crest_across_the_floor_fails():
    """Vertices outside the ring at crest level and one on the floor: the
    edge between them stands over the bank inside the ring."""
    pts = ENDS + [((20.0, -30.0), 10.0), ((20.0, 30.0), 10.0)]
    pm, z = _pm(pts, edges=[(2, 3)])
    (q,) = C.cut_cover(pm, z, None, LAW, 0.5)
    assert q["over"] > 0 and q["worst_at"][2].startswith("e0")


def _bridge_airport(lower_z: float):
    road = types.SimpleNamespace(id="-9", tags={"highway": "service"},
                                 points=((20.0, -30.0), (20.0, 30.0)))
    b = {"id": "-1", "axis_xy": [[0, 0], [40, 0]], "levels": [10.0, 10.0],
         "span_xy": [[0, -4], [40, -4], [40, 4], [0, 4]], "over": ["-9"]}
    ap = types.SimpleNamespace(osm_ways=(road,), road_bridges=(b,), frame=None)
    pm = types.SimpleNamespace(vertices={0: types.SimpleNamespace(xy=(20.0, 0.0))},
                               edges={}, decks=(), deck_anchors=())
    return pm, np.array([lower_z]), ap


def test_a_road_bridge_with_its_clearance_passes_and_without_fails():
    pm, z, ap = _bridge_airport(5.5)
    (q,) = C.cut_cover(pm, z, ap, LAW, 0.5)
    assert q["over"] == 0 and q["lower"] == "-9"
    pm, z, ap = _bridge_airport(8.0)
    (q,) = C.cut_cover(pm, z, ap, LAW, 0.5)
    assert q["over"] == 1


@pytest.mark.parametrize("over, hang", [(0.0, 0.0), (1.3, 0.0), (0.0, 2.0)])
def test_the_ground_and_the_road_at_a_bridge_he_drew(over, hang):
    """KDFW, two taxiway bridges: the survey 1.3 m over his concrete between two spans,
    and a road 2 m under the foot of the walls beside it."""
    def box(a, b):
        return ((a, 0.0), (b, 0.0), (b, 20.0), (a, 20.0))
    spans = tuple(types.SimpleNamespace(object_id=f"author7.0.{i}", ring=box(a, a + 40.0),
                                        seats_a=(), seats_b=(), datum=(100.0, 7), foot_y=-6.0)
                  for i, a in enumerate((0.0, 70.0)))
    level = ((0.0, 100.0), (1.0, 100.0))
    tops = {d.object_id: dict(o=(d.ring[0][0], 0.0), u=(40.0, 0.0), w=(0.0, 20.0), a=level,
                              b=level, s0=level, s1=level) for d in spans}
    pm, z = _pm([((55.0, 10.0), 99.9 + over), ((20.0, 10.0), 94.0 - hang)])
    pm.decks = spans
    pm.vertices[0].incident_faces, pm.vertices[1].incident_faces = (), (0,)
    pm.faces = {0: types.SimpleNamespace(role="service_road")}
    pm.authored_ground = types.SimpleNamespace(
        decks=(types.SimpleNamespace(ring=box(0.0, 110.0)),), ground=lambda: [], added=())
    (q,) = C.his_bridges(pm, z, tops, LAW, 0.3)
    assert q["ok"] is not bool(over or hang) and q["spans"] == 2
    assert q["over_m"] == pytest.approx(max(0.0, over - 0.1)) and q["hang_m"] == hang

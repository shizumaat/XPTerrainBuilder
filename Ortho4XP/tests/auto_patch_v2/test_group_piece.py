"""Twins for the R2 record repairs (review ``beta12-r2-review-20261207``
§2 the wall door line, §4 pieces / in the air / carrier, §5 the record
card).  Synthetic only: no airport, no pack."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "harness"))

from auto_patch_v2.airport import group_perimeter as GP  # noqa: E402
from auto_patch_v2.airport import group_piece as GPC  # noqa: E402
from auto_patch_v2.airport import underside_levels as UL  # noqa: E402
from auto_patch_v2.model import group_record as M  # noqa: E402


def _box(e, n, w=1.0):
    return np.asarray([[e, n, e + w, n + w]], float)


def _probe(rows, parts, z0=None, low=0.0, dem=0.0, grounded=True, box=(0.0, 0.0),
           line=None, per_row=None):
    return GPC.Probe(frozenset(rows), parts, True, low, dem, z0, grounded, _box(*box),
                     line, per_row or {r: parts for r in rows})


def test_a_piece_on_its_main_bodys_ground_line_stands():
    # the terminal holds 20 parts of row A; a 1-part piece of A, its touch
    # 0.1 m off the terminal's door line, on an apron filled 4 m over the DEM
    pr = {1: _probe({"A"}, 20, z0=100.0, line=3.0, box=(0, 0)),
          2: _probe({"A"}, 1, low=3.1, dem=99.0, line=3.1, box=(5, 0))}
    got = GPC.pieces(pr, 3.0, 2.0)
    assert set(got) == {2} and got[2].piece == "standing" and got[2].host == 1


def test_a_piece_in_the_air_rides_the_group_within_reach():
    # a sign 8 m up the terminal's facade, 1 m from it; a far group too
    pr = {1: _probe({"A"}, 20, z0=100.0, line=0.0, box=(0, 0)),
          2: _probe({"A"}, 1, low=8.0, dem=100.0, box=(2, 0)),
          3: _probe({"B"}, 5, z0=100.0, line=0.0, box=(50, 0))}
    got = GPC.pieces(pr, 3.0, 2.0)
    assert got[2] == GPC.Verdict("air", 1, 1)
    assert 3 not in got and 1 not in got           # main bodies are no pieces


def test_a_piece_with_no_contact_is_in_the_air_and_beyond_reach_rides_nothing():
    pr = {1: _probe({"A"}, 20, z0=100.0, box=(0, 0)),
          2: _probe({"A"}, 1, grounded=False, box=(10, 0))}
    got = GPC.pieces(pr, 3.0, 2.0)
    assert got[2].piece == "air" and got[2].carrier is None


def test_a_main_body_shared_by_two_rows_is_no_piece():
    # group 2 is row B's main body and holds one part of row A: not a piece
    pr = {1: _probe({"A"}, 20, z0=100.0, box=(0, 0), per_row={"A": 20}),
          2: _probe({"A", "B"}, 6, z0=100.0, box=(3, 0), per_row={"A": 1, "B": 5}),
          3: _probe({"B"}, 1, z0=100.0, box=(9, 0), per_row={"B": 1})}
    got = GPC.pieces(pr, 3.0, 2.0)
    assert 2 not in got


def _water(h, wall):
    h = np.asarray(h, float)
    ii, jj = np.nonzero(np.isfinite(h))
    e, n = jj + 0.5, ii + 0.5
    z = np.full(len(ii), np.nan)
    c = UL._Water(e, n, h[ii, jj], h[ii, jj], np.ones(len(ii), bool), z.copy(), h[ii, jj],
                  z.copy(), np.ones(len(ii)), np.asarray(wall, bool)[ii, jj])
    return c, UL._Grid(c)


def test_the_door_line_reads_wall_bottoms_only():
    # an aircraft-like group: gear wall bottoms at 0.05 on 3 cells, a long
    # belly (underside, no wall) at 1.5 over the apron on 8 cells
    h = np.full((3, 11), np.nan)
    wall = np.zeros((3, 11), bool)
    h[0, :8] = 1.5
    h[0, 8:] = 0.05
    wall[0, 8:] = True
    c, g = _water(h, wall)
    near = lambda e, n: np.asarray(n) < 1.0          # noqa: E731
    to_ll = lambda e, n: (np.asarray(n) * 1e-5, np.asarray(e) * 1e-5)  # noqa: E731
    _st, door, _modal, _air, legacy, _meets = GP.read(c, g, near, UL.LEVEL_DZ, to_ll, 3.0,
                                                      1.0)
    assert legacy[0] is not None and abs(legacy[0].y - 1.5) < 0.05     # the belly led before
    assert door is not None and abs(door.y - 0.05) < 0.01 and door.stations == 3
    # fewer than MULTI_MIN wall cells: no door line
    wall[0, 9:] = False
    c, g = _water(h, wall)
    assert GP.read(c, g, near, UL.LEVEL_DZ, to_ll, 3.0, 1.0)[1] is None


def test_the_new_record_fields_round_trip():
    r = M.GroupRecord(7, "isolated", (7,), ("dsf:obj1",), (M.Member("dsf:obj1", (7,),
                      "rigid", "exact", 0.0),), (), (), (),
                      M.DoorLine(0.05, 3.0, 3, 0.0, (1.0, 2.0), others=((1.5, 8),)),
                      None, "own", 10.0, (), (), None,
                      at=(1.0, 2.0), door_cells=((1.0, 2.0),), contacts=((1.0, 2.0, 0.05),),
                      piece="air", carrier=3, ground_y=-0.5)
    text = json.dumps(r.to_dict(), sort_keys=True)
    back = M.GroupRecord.from_dict(json.loads(text))
    assert back == r and json.dumps(back.to_dict(), sort_keys=True) == text


def test_the_record_card_reads_door_contact_carried_and_unseated():
    import record_card as RC

    plan = {"icao": "ZZZZ", "groups": [
        {"gid": 1, "cls": "building", "at": [0.0, 0.0], "seat": {"z0": 97.0,
         "source": "airside"}, "door_line": {"y": 3.0, "at": [0.0, 0.0]},
         "door_cells": [[0.0, 0.0], [0.0, 1e-5]], "contacts": [], "levels": [
             {"kind": "root", "y": -1.0, "at": [0.0, 0.0]}]},
        {"gid": 2, "cls": "isolated", "at": [0.0, 1e-4], "seat": {"z0": 100.2,
         "source": "isolated"}, "contacts": [[0.0, 1e-4, 0.0]], "levels": []},
        {"gid": 3, "cls": "building", "at": [0.0, 2e-4], "seat": {"z0": 97.0,
         "source": "rides"}, "carrier": 1, "levels": []},
        {"gid": 4, "cls": "building", "at": [0.0, 3e-4], "seat": None, "levels": []},
        {"gid": 5, "cls": "soft", "at": [0.0, 4e-4], "seat": None, "levels": []}]}
    card = RC.record_card(plan, lambda la, lo: 100.0, lambda la, lo: "apron")
    assert card["unseated"] == ["g4"] and card["sources"]["excepted"] == 1
    assert card["rows"]["g1"]["door"]["v"] == 0.0 and card["failing"]["R_door"] == []
    assert card["failing"]["R_contact"] == ["g2"]          # +0.2 on pavement
    assert card["rows"]["g3"]["carried"] == {"by": "g1", "v": 0.0}
    assert card["held_off"] == []
    base = {"rows": {"g2": {"contact": {"v": 0.18}, "lat": 0.0, "lon": 1e-4}}}
    assert RC.worse(card, base) == []                       # within its bar of 0.18

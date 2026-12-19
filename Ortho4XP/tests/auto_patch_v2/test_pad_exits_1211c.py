"""RULINGS 2026-12-11c (spec ``groundside-perlevel-pads-spec-20261212.md``
D1-D4): the pads of record (``model/level_pads``), where a mapped road
leaves one and the base ribbon its ramp reaches (``airport/pad_exits``),
the seed level (``exit_seeds``) and the between-stage shift of a pad
exit's ramp (``constraints/agp_level._ramp_rewrite``)."""
from __future__ import annotations

import types

import pytest
from auto_patch_v2.law import Law
from auto_patch_v2.model.constraints import Band, Linear, Source

LAW = Law.for_airport("")
G = float(LAW.tables.emit.road_contact.ramp_grade)


class _Dem:
    def z(self, x, y):
        return 100.0


def _pm(verts, faces, held, landings):
    vs = {v: types.SimpleNamespace(xy=xy, dem_z=100.0, incident_faces=())
          for v, xy in verts.items()}
    fs = {f: types.SimpleNamespace(id=f, role=r, ref=ref, ring=tuple(ring), holes=())
          for f, (r, ref, ring) in faces.items()}
    return types.SimpleNamespace(vertices=vs, faces=fs, ring_vertices=lambda ring: list(ring),
                                 registries=types.SimpleNamespace(held=held, landings=landings))


def _way(wid, pts):
    return types.SimpleNamespace(id=wid, tags={"highway": "service"}, points=pts,
                                 kind="airport_small_roads")


def _map():
    """A block ``b`` (0..100 square, datum 108 on ground 100), a landing at
    y -0.5 beside it (100..120), an unheld block; way -1 enters the block
    from the west and is ribboned only from x <= -20 (the belt between is
    a last-stage stretch); way -2 passes 30 m south of the pad."""
    verts = {1: (0.0, 0.0), 2: (100.0, 0.0), 3: (100.0, 100.0), 4: (0.0, 100.0),
             5: (120.0, 0.0), 6: (120.0, 100.0),
             10: (-20.0, 46.0), 11: (-20.0, 54.0), 12: (-60.0, 54.0), 13: (-60.0, 46.0),
             20: (-10.0, -34.0), 21: (110.0, -34.0), 22: (110.0, -26.0), 23: (-10.0, -26.0)}
    faces = {1: ("building", "b", (1, 2, 3, 4)), 2: ("building", "b/landing0", (2, 5, 6, 3)),
             3: ("service_road", "small_roads:-1", (10, 11, 12, 13)),
             4: ("service_road", "small_roads:-2", (20, 21, 22, 23)),
             5: ("building", "b/landing0#collar", (5, 6, 3))}
    held = {"b": {"datum_pred": 108.0}, "u": {"datum_pred": None}}
    landings = {"b/landing0": {"block": "b", "y": -0.5, "kind": "deck"},
                "u/landing0": {"block": "u", "y": 0.0, "kind": "deck"}}
    pm = _pm(verts, faces, held, landings)
    airport = types.SimpleNamespace(dem=_Dem(), osm_ways=(
        _way(-1, [(-200.0, 50.0), (50.0, 50.0)]), _way(-2, [(-50.0, -30.0), (150.0, -30.0)])))
    return pm, airport


def test_level_pads_reads_every_stage1_pad_once_at_its_registered_level():
    from auto_patch_v2.model.level_pads import level_pads
    pm, _a = _map()
    pads = {p.ref: p for p in level_pads(pm)}
    assert set(pads) == {"b", "b/landing0"}            # no bank, no unheld block
    assert pads["b"].level == pytest.approx(108.0)
    assert pads["b/landing0"].level == pytest.approx(107.5)
    assert pads["b/landing0"].block == "b" and pads["b/landing0"].faces == (2,)


def test_an_exit_needs_the_entry_and_its_ramp_walks_the_belt():
    from auto_patch_v2.airport.pad_exits import exit_seeds, pad_exits
    pm, airport = _map()
    ex = pad_exits(pm, LAW, airport)
    assert [(e.pad.ref, e.way) for e in ex] == [("b", -1)]   # -2 passes by: no exit
    e = ex[0]
    assert e.xy == (0.0, 50.0) and e.ground == 100.0
    # the road's FIRST station on the base map: the descent carries it on
    assert e.vertices == {10: pytest.approx(20.0), 11: pytest.approx(20.0)}
    seeds = exit_seeds(ex, LAW)
    assert seeds[10] == (pytest.approx(108.0 - G * 20.0), "pad:b")


def test_a_pad_on_its_ground_walks_no_ramp():
    from auto_patch_v2.airport.pad_exits import pad_exits
    pm, airport = _map()
    pm.registries.held["b"]["datum_pred"] = 100.0
    lane = float(LAW.tables.emit.road_profile.lane_width_m)
    ex = pad_exits(pm, LAW, airport)
    # the run is the offset at the design grade plus one lane: the belt
    # (20 m) is longer, so the walk ends before the base ribbon
    assert lane < 20.0 and ex == ()


def test_the_between_stage_shift_moves_a_pad_ramp_target_and_its_ceiling():
    from auto_patch_v2.constraints.agp_level import _ramp_rewrite
    from auto_patch_v2.constraints.road_ramp import GEN, RULING, RULING_CEILING
    planar = types.SimpleNamespace(road_ramp_group={10: ("pad:b", 100.0)})
    lin = (Linear(((10, 1.0),), 106.0, 106.0, Source(GEN, RULING, ("vertex:10",))),)
    bands = (Band(10, None, 106.0 + 0.5, Source(GEN, RULING_CEILING, ("vertex:10",))),)
    rep = {"pad:b": {}}
    out_l, out_b = _ramp_rewrite(planar, LAW, lin, bands, {"pad:b": 0.6}, rep)
    assert out_l[0].lo == pytest.approx(106.6) and out_l[0].hi == pytest.approx(106.6)
    vis = float(LAW.tables.emit.cockpit.visual_m)
    assert out_b[0].hi == pytest.approx(106.6 + vis)
    out_l, _b = _ramp_rewrite(planar, LAW, lin, bands, {"pad:b": -9.0}, {"pad:b": {}})
    assert out_l[0].lo == pytest.approx(100.0)          # never under its floor

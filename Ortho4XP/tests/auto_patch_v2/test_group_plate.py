"""RULINGS 2026-12-11a (7): a seated group's plate is the #2090 AGP plate --
derived by ``constraints/group_plate``, read by the one AGP plate path
(``model/agp_plate.plate_groups``, ``constraints/agp_plate``), moved
between the stages by the one shift (``constraints/agp_level.
shift_rows``)."""
from __future__ import annotations

import types

import pytest
import shapely
from auto_patch_v2.law import Law
from auto_patch_v2.model.agp_group import SEAT_GROUP_PREFIX, AgpGroup, AgpPlate
from auto_patch_v2.model.constraints import Band, ConstraintSet, Source

LAW = Law.for_airport("")
HID = f"{SEAT_GROUP_PREFIX}7"
RING = ((0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0))
L = 101.5


def _holder(level=L, y=0.0):
    p = AgpPlate(HID, "g7", 0, RING, (), y, level, 10000.0, 1.0, True, "seat held; groups g7")
    return AgpGroup(HID, (), (), "g7", None, "seat held; groups g7", plates=(p,))


def _pm(verts, faces, holders=()):
    vs = {v: types.SimpleNamespace(xy=xy, dem_z=dz, incident_faces=tuple(fs))
          for v, (xy, dz, fs) in verts.items()}
    fs = {f: types.SimpleNamespace(id=f, role=r, ref=ref, ring=tuple(ring), holes=())
          for f, (r, ref, ring) in faces.items()}
    return types.SimpleNamespace(vertices=vs, faces=fs, edges={}, agp_groups=(),
                                 seat_plates=tuple(holders), bridge_stacks=(),
                                 road_ramp_group={}, ring_vertices=lambda ring: list(ring))


def test_closed_plan_joins_and_fills():
    from auto_patch_v2.geom.part_plan import closed_plan
    a = shapely.box(0, 0, 40, 40).difference(shapely.box(10, 10, 30, 30))
    b = shapely.box(60, 0, 100, 40)                     # 20 m apart
    g = closed_plan(shapely.union_all([a, b]), 30.0, 3.0)
    assert g.geom_type == "Polygon" and not list(g.interiors)
    assert g.contains(shapely.Point(50, 20)) and g.contains(shapely.Point(20, 20))
    assert closed_plan(shapely.Polygon(), 30.0, 3.0).is_empty


def test_components_by_overlap():
    from auto_patch_v2.constraints.group_plate import _components
    comps = _components([shapely.box(0, 0, 10, 10), shapely.box(50, 0, 60, 10),
                         shapely.box(8, 0, 20, 10)])
    assert sorted(map(sorted, comps)) == [[0, 2], [1]]
    # one level only: an overlap at another level stays apart (module doc)
    comps = _components([shapely.box(0, 0, 10, 10), shapely.box(8, 0, 20, 10),
                         shapely.box(18, 0, 30, 10)], [90.0, 90.2, 99.0], 0.25)
    assert sorted(map(sorted, comps)) == [[0, 1], [2]]


def test_no_clue_no_plate():
    from auto_patch_v2.constraints.group_plate import flatten_clue, seat_plates
    ap = types.SimpleNamespace(pack=types.SimpleNamespace(flatten_declared=False))
    assert not flatten_clue(ap) and seat_plates(_pm({}, {}), LAW, ap) == ()


def test_seat_prefix_is_a_group_tag():
    from auto_patch_v2.model.agp_group import group_of_input
    assert group_of_input(HID) == HID and group_of_input("agp:dsf:obj1") == "agp:dsf:obj1"
    assert group_of_input("group_seat:g7") is None


def test_plate_groups_reads_seat_plates_and_p2_holds_the_road():
    from auto_patch_v2.constraints.agp_plate import agp_plate_rows
    from auto_patch_v2.model.agp_plate import plate_groups
    flush = float(LAW.tables.structures.bridge.deck_flush_m)
    pm = _pm({1: ((50.0, 50.0), 95.0, (11,)), 2: ((40.0, 50.0), 95.0, (10,))},
             {10: ("boundary", "ground:1", (2,)), 11: ("service_road", "small_roads:-7", (1,))},
             (_holder(),))
    ap = types.SimpleNamespace(agp_groups=(), deck_stacks=(), osm_ways=())
    assert plate_groups(pm, ap) == pm.seat_plates
    rows = {r.v: r for r in agp_plate_rows(pm, LAW, ap)}
    assert (rows[1].lo, rows[1].hi) == pytest.approx((L - flush, L))
    assert HID in rows[1].source.inputs and HID in rows[2].source.inputs


def test_deltas_and_the_one_shift():
    from auto_patch_v2.constraints.agp_level import shift_rows
    from auto_patch_v2.constraints.group_plate import plate_deltas
    pm = _pm({}, {}, (_holder(y=0.5),))
    seat = types.SimpleNamespace(gid=7, z0=101.8)
    delta = plate_deltas(pm, [seat])
    assert delta == {HID: pytest.approx(101.8 + 0.5 - L)}
    assert plate_deltas(pm, [types.SimpleNamespace(gid=8, z0=1.0)]) == {}
    cs = ConstraintSet(bands=(Band(1, L - 0.25, L, Source("agp_plate", "x", (HID, "vertex:1"))),
                              Band(2, 0.0, 1.0, Source("other", "y", ("vertex:2",)))))
    rep: dict = {}
    out = shift_rows(pm, LAW, cs, delta, rep)
    d = delta[HID]
    assert (out.bands[0].lo, out.bands[0].hi) == pytest.approx((L - 0.25 + d, L + d))
    assert out.bands[1] == cs.bands[1] and rep[HID]["moved"] == 1

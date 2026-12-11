"""THE GROUP PLATE (``constraints/group_plate``; owner RULINGS 2026-12-11a):
on a pack that ships ``1302 flatten 1`` every seated group's whole area is
one flat pad laid before the groundside is graded; without the clue there is
none.  Synthetic and headless."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
from shapely.geometry import box

from auto_patch_v2.airport import ground_network as gn
from auto_patch_v2.constraints import group_plate as gpl
from auto_patch_v2.constraints import group_seat as gs
from auto_patch_v2.law import Law
from auto_patch_v2.model.constraints import ConstraintSet

LAW = Law.load()


def _part(pid: int, x0: float, y0: float, x1: float, y1: float):
    """A grounded pack part whose footprint is the box (lat = y, lon = x)."""
    ring = ((y0, x0), (y0, x1), (y1, x1), (y1, x0), (y0, x0))
    return SimpleNamespace(pid=pid, rings=(ring,), feet=((0.0, 0.0, 0.0),), scatter=False)


def _airport(flag: bool, parts, records):
    unit = SimpleNamespace(members=(SimpleNamespace(parts=tuple(parts)),))
    return SimpleNamespace(pack=SimpleNamespace(flatten_declared=flag),
                           partition=SimpleNamespace(units=(unit,)),
                           group_records=tuple(records),
                           frame=SimpleNamespace(entry=lambda: (lambda lon, lat: (lon, lat))))


def _rec(gid: int, pids):
    return SimpleNamespace(gid=gid, pids=tuple(pids), adapted_pids=(), levels=())


class _Map:
    """A planar stub: vertices with ``xy`` and ``incident_faces``, faces with
    ``role`` and ``ref`` (``faces_of`` names each vertex's faces)."""

    def __init__(self, xy, faces_of, faces):
        self.faces = {k: SimpleNamespace(
            role=r, ref=f"f{k}", holes=(),
            ring=tuple(v for v in sorted(faces_of) if k in faces_of[v])) for k, r in faces.items()}
        self.vertices = {v: SimpleNamespace(xy=tuple(p), incident_faces=tuple(faces_of[v]))
                         for v, p in xy.items()}
        self.registries = SimpleNamespace(landing_runouts={})

    def ring_vertices(self, cycle):
        return tuple(cycle)


def _two_part_group():
    # two building parts 20 m apart: the forecourt between them is the group's
    parts = [_part(1, 0, 0, 10, 10), _part(2, 30, 0, 40, 10)]
    xy = {1: (20, 5), 2: (20, 30), 3: (5, 5), 4: (21, 6), 5: (20, 4), 6: (35, 5)}
    faces_of = {1: [10], 2: [10], 3: [10], 4: [11], 5: [10, 12], 6: [10, 13]}
    pm = _Map(xy, faces_of, {10: "boundary", 11: "apron", 12: "service_road",
                             13: "building"})
    return parts, pm


def test_no_clue_no_plate():
    parts, pm = _two_part_group()
    seat = gs.GroupSeat(7, 100.0, "airside", (1, 2))
    ap = _airport(False, parts, [_rec(7, (1, 2))])
    assert gpl.plate_pins(pm, LAW, ap, [seat], set()) == ({}, {})
    assert gpl._plate_areas(pm, LAW, ap, [seat]) == []


def test_the_plate_closes_the_group_and_takes_ground_and_groundside_pavement_only():
    parts, pm = _two_part_group()
    seat = gs.GroupSeat(7, 100.0, "airside", (1, 2))
    ap = _airport(True, parts, [_rec(7, (1, 2))])
    [(s, y, area)] = gpl._plate_areas(pm, LAW, ap, [seat])
    assert s is seat and y == 0.0
    # closed across the 20 m gap, grown by the margin, never 25 m out
    assert area.contains(box(10, 1, 30, 9)) and not area.intersects(box(19, 25, 21, 31))
    got, rep = gpl.plate_pins(pm, LAW, ap, [seat], skip={3})
    # 1 ground, 5 ground + service road: on the plate; 2 off it; 3 skipped;
    # 4 an airside face's; 6 a pad's
    assert set(got) == {1, 5}
    assert got[1] == (seat, 0.0, "plate:g7")
    assert rep["vertices"] == 2 and rep["risers"] == 0 and rep["plates"][0]["gid"] == 7


def test_an_isolated_body_takes_no_plate():
    parts, pm = _two_part_group()
    ap = _airport(True, parts, [_rec(7, (1, 2))])
    assert gpl._plate_areas(pm, LAW, ap, [gs.GroupSeat(7, 100.0, "isolated", (1, 2))]) == []


def test_two_plates_asking_two_levels_of_a_vertex_leave_it_a_riser():
    parts = [_part(1, 0, 0, 10, 10), _part(2, 14, 0, 24, 10)]
    pm = _Map({1: (12, 5), 2: (5, 5)}, {1: [10], 2: [10]}, {10: "boundary"})
    a = gs.GroupSeat(7, 100.0, "airside", (1,))
    b = gs.GroupSeat(8, 103.0, "held", (2,))
    ap = _airport(True, parts, [_rec(7, (1,)), _rec(8, (2,))])
    got, rep = gpl.plate_pins(pm, LAW, ap, [a, b], skip=set())
    assert set(got) == {2} and rep["risers"] == 1


def test_pin_pads_pins_a_rigid_plate_and_ties_a_free_one(monkeypatch):
    parts, pm = _two_part_group()
    rigid = gs.GroupSeat(7, 100.0, "airside", (1, 2))
    ap = _airport(True, parts, [_rec(7, (1, 2))])
    _cs, rep = gs.pin_pads(pm, LAW, [rigid], ConstraintSet(), levels={}, airport=ap)
    assert rep["pinned"] == 3 and rep["plates"]["vertices"] == 3
    free = gs.GroupSeat(7, 100.0, "groundside", (1, 2))
    out, rep = gs.pin_pads(pm, LAW, [free], ConstraintSet(), levels={}, airport=ap)
    assert rep["pinned"] == 0 and rep["rigid"] == 3 and rep["datums"] == {7: (1, 0.0)}
    assert {(r.terms, r.hi) for r in out.linears} >= {(((5, 1.0), (1, -1.0)), 0.0)}


def test_plate_levels_read_a_pinned_and_a_tied_plate():
    ring = [[[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]]]
    rep = {"seats": [{"gid": 1, "z0": 50.0, "source": "held"},
                     {"gid": 2, "z0": 0.0, "source": "groundside", "datum": [3, 1.5]},
                     {"gid": 3, "z0": 0.0, "source": "ground"}],
           "plates": {"plates": [{"gid": 1, "y": 2.0, "rings": ring},
                                 {"gid": 2, "y": 0.5, "rings": ring},
                                 {"gid": 3, "y": 0.0, "rings": ring}]}}
    pm = SimpleNamespace(vertices={3: None})
    got = gpl.plate_levels(rep, pm, [0.0, 0.0, 0.0, 20.0])
    assert [z for _p, z in got] == [52.0, 19.0]
    assert gpl.plate_levels({"seats": []}, pm, []) == []


def test_late_followers_on_a_plate_are_constants():
    _parts, pm = _two_part_group()
    plates = [(box(0, 0, 40, 10), 101.0)]
    got, rep = gpl.plate_constants(pm, LAW, plates, free={1, 2, 4, 5})
    assert got == {1: 101.0, 5: 101.0} and rep["vertices"] == 2
    assert gpl.plate_constants(pm, LAW, [], free={1}) == ({}, {})


def test_a_route_node_on_a_plate_is_a_plate_pin():
    pts = np.array([[5.0, 5.0], [50.0, 5.0]])
    z = gn._plate_z(pts, [(box(0, 0, 10, 10), 91.0)])
    assert z[0] == 91.0 and np.isnan(z[1])
    assert gn.PLATE in gn.CLASSES and gn.PLATE not in gn.FREE
    assert gn._RANK[gn.PLATE] == gn._RANK[gn.RIGID]


@pytest.mark.parametrize("close_m", [0.0, 30.0])
def test_closing_fills_the_courtyard(close_m):
    ring = box(0, 0, 50, 50).difference(box(10, 10, 40, 40))
    got = gpl._closed(ring, close_m, 0.0)
    assert got.contains(box(20, 20, 30, 30))

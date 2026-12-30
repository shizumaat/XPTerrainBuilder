"""T5 / T6 (#2099 F2 P4, spec ``docs/specs/2099-F2.md`` §5): a retaining
wall the entrance re-read seats has ONE seat -- the wall class reads the
entrance's zero (``Airport.wall_reseats``, ``wall_class._seat_z``), its top
rows are a seat pair to the entrance's airside seat (``constraints/
road_ramp``), and only ``planar/wall_slope`` reads its RETAINED band; no
re-seat, nothing changes."""
from __future__ import annotations

import types

import pytest
from auto_patch_v2.airport import wall_class
from auto_patch_v2.airport.wall_reseat import _reseats as wall_reseats
from auto_patch_v2.airport.wall_reseat import attach_wall_reseats


def _pin(oid, reseat, floor=165.0, bottom=-7.0):
    return types.SimpleNamespace(object_id=oid, wall_reseat=reseat, floor_z=floor, bottom_y=bottom)


def test_only_a_pin_the_re_read_walls_reseats_its_wall():
    got = wall_reseats([_pin("a", True), _pin("b", False), _pin("a", True, floor=164.0)])
    assert got == {"a": pytest.approx(171.0)}
    ap = types.SimpleNamespace(wall_reseats={})
    import dataclasses as dc

    @dc.dataclass(frozen=True)
    class _Ap:
        wall_reseats: dict = dc.field(default_factory=dict)
    assert attach_wall_reseats(_Ap(), [_pin("a", True)]).wall_reseats == {"a": 172.0}
    # the wall class reads it as the member's seat; no entry, the DEM's
    member = types.SimpleNamespace(id="a", zero_y=0.0)
    seated = types.SimpleNamespace(wall_reseats={"a": 176.0}, dem=None)
    assert wall_class._seat_z(seated, None, member, None) == 176.0
    assert wall_class._seat_z(ap, None, member, None) is None      # no DEM: unread

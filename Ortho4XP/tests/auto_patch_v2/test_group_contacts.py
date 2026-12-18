"""``airport/group_contacts`` (spec airside-serves-groups-20261218 §3.1, S1;
owner RULINGS 2026-12-18e (2)): a group's airside contacts, the door line
listed where it stands at no pad level, and the seat's door level read from
the ONE wall-level choice (twin: ``group_seat._floor_door``)."""
from __future__ import annotations

from types import SimpleNamespace

from auto_patch_v2.airport import group_contacts as gc
from auto_patch_v2.constraints import group_seat as gs


def _rec(y, others=(), length=100.0):
    return SimpleNamespace(gid=7, door_line=SimpleNamespace(y=y, others=others,
                                                            length_m=length))


def test_a_door_line_at_a_pad_level_is_served_one_at_no_pad_level_is_listed():
    got = gc.contacts_of(_rec(0.1), [("p1", 0.0), ("p2", -3.81)])
    assert [c.kind for c in got] == ["door", "pad", "pad"]
    assert got[0].listed is None and got[0].length_m == 100.0
    # a concourse door line 15 m over every pad of its group (KATL F shape)
    up = gc.contacts_of(_rec(15.0), [("p1", 0.0), ("p2", -8.0)])
    assert up[0].listed == gc.NOT_A_PAD_LEVEL
    assert all(c.listed is None for c in up[1:])


def test_a_group_with_no_pad_is_served_at_its_door_line():
    got = gc.contacts_of(_rec(6.746), [])
    assert len(got) == 1 and got[0].listed is None and got[0].y == 6.746


def test_the_door_level_is_read_at_the_seat_level_given():
    got = gc.contacts_of(_rec(4.322), [("p", 0.0)], y_door=0.002)
    assert got[0].y == 0.002 and got[0].listed is None


def test_twin_the_seat_reads_the_floor_zero_wall_level_from_the_contact_table():
    """``group_seat._floor_door`` re-reads its seat on ``group_contacts.door_y``:
    the same wall level, the same zero (12-13d (1), KATL terminal E shape)."""
    rec = _rec(4.322, ((0.002, 2549), (16.523, 875), (7.0, 2)))
    door = (301.19, "airside", 249, [])
    a = door[0] + 4.322
    for f in (305.512, 301.19, 298.5):
        y = gc.door_y(rec.door_line, a, f, gs.MULTI_MIN)
        seat = gs._floor_door(door, rec, f)
        assert (seat is None) == (y is None)
        if y is not None:
            assert abs(seat[0] - (a - y)) < 1e-12
    assert gc.door_y(rec.door_line, a, None, gs.MULTI_MIN) == 4.322

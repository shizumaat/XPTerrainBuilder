"""ONE HEIGHT FRAME PER GROUP (arch review 2026-12-08 §4 I1/I2) and the
seed/piece attach order (I6): ``airport/group_frame``, ``airport/group_attach``."""
from __future__ import annotations

import types

import numpy as np
import shapely
from auto_patch_v2.airport import group_attach as ga
from auto_patch_v2.airport import group_frame as gf


def _unit(anchor_z, agl, pids):
    part = [types.SimpleNamespace(pid=q) for q in pids]
    return types.SimpleNamespace(anchor=(0.0, 0.0), anchor_z=anchor_z, agl_m=agl,
                                 members=[types.SimpleNamespace(parts=part)])


def test_p_is_the_anchor_ground_plus_the_authored_lift():
    units = [_unit(100.0, 0.0, [1, 2]), _unit(96.0, 1.5, [3])]
    assert gf._unit_p(None, units) == [100.0, 97.5]
    p_of, u_of = gf.pid_p(None, units)
    assert p_of == {1: 100.0, 2: 100.0, 3: 97.5}
    assert u_of == {1: 0, 2: 0, 3: 1}


def test_the_reference_is_the_family_holding_most_part_area():
    p_of = {1: 100.0, 2: 100.0, 3: 97.5}
    u_of = {1: 0, 2: 0, 3: 1}
    assert gf.reference([1, 2, 3], {1: 10.0, 2: 10.0, 3: 30.0}, p_of, u_of) == 97.5
    assert gf.reference([1, 3], {1: 30.0, 3: 30.0}, p_of, u_of) == 100.0  # tie: lowest unit
    assert gf.reference([9], {}, p_of, u_of) is None
    assert gf.references({1: 7, 3: 7, 2: 8}, {1: 1.0, 3: 5.0, 2: 1.0}, p_of, u_of) == {
        7: 97.5, 8: 100.0}


def _seed(rows, floor=0.0, frame=50.0, lows=()):
    return ga.Seed(shapely.box(0, 0, 10, 10), frozenset(rows), floor, frame, tuple(lows))


def _piece(e0, unit=0, p=50.0, low=0.0, rows=("r0",), grounded=False):
    return ga.Piece(np.array([[e0, 0.0, e0 + 2.0, 2.0]]), unit, p, low, frozenset(rows),
                    grounded)


def _att(seeds, pieces):
    return ga.attach(seeds, pieces, ring_m=1.0, reach_m=100.0, storey=3.0, bar_m=0.5)


def test_a_piece_over_its_seeds_outline_rides_it():
    got = _att({1: _seed(["r0"])}, {2: _piece(4.0), 3: _piece(9.5, rows=("r9",))})
    assert got[2].rule == "ring" and got[2].seed == 1
    assert got[3].rule == "ring" and got[3].seed == 1      # touching within ring_m


def test_a_piece_beside_a_seed_stands_on_its_own_ground():
    """12-08c (on ground is the default): within reach of a seed but not
    over it, a piece with ground of its own is free however high it was
    authored (MEASURED KMCI: 66 trimsheet and surface pieces floated
    0.5-7.8 m riding seeds they only stood near)."""
    got = _att({1: _seed(["r0"])}, {2: _piece(11.5), 3: _piece(40.0, low=5.0, grounded=True),
                                     4: _piece(40.0, low=5.0, rows=("r9",), grounded=True)})
    assert all(got[k].rule == "free" and got[k].seed is None for k in (2, 3, 4))
    assert got[3].off_m == 5.0 and got[2].gap_m == 1.5


def test_a_carried_piece_a_storey_off_its_seeds_floor_hangs():
    got = _att({1: _seed(["r0"])}, {2: _piece(4.0, low=19.0)})
    assert got[2].rule == "hang" and got[2].seed == 1 and got[2].off_m == 19.0


def test_an_aloft_piece_with_no_ground_of_its_own_hangs_from_the_nearest_seed():
    """KMCI g46515 (a facade light 13 m up, 4.3 m off the terminal) and the
    Nghia fascia strips 11.9 m up: nothing under them could hold them, so
    they keep their authored relation; below a storey they stand free."""
    seeds = {1: _seed(["r0"]), 5: _seed(["r9"])}
    seeds[5] = ga.Seed(shapely.box(60, 0, 70, 10), frozenset(["r9"]), 0.0, 50.0, ())
    got = _att(seeds, {2: _piece(30.0, low=13.0, rows=("r9",)), 3: _piece(30.0, low=2.0)})
    assert got[2].rule == "hang" and got[2].seed == 5      # its row's seed first
    assert got[3].rule == "free"


def test_a_piece_of_its_seeds_row_on_its_lower_level_rides_it():
    """Owner 20:08Z, review E9: footed posts of the terminal's own file
    standing at its lower road level take the row's one dz; a piece of
    another row at that height, or of the row off every lower level,
    stands free."""
    seeds = {1: _seed(["r0"], lows=(-8.21,))}
    got = _att(seeds, {2: _piece(30.0, low=-8.14), 3: _piece(30.0, low=-8.14, rows=("r9",)),
                       4: _piece(30.0, low=-5.0)})
    assert got[2].rule == "level" and got[2].seed == 1
    assert got[3].rule == "free" and got[4].rule == "free"


def test_a_piece_with_no_seed_in_reach_stands_free():
    got = _att({}, {2: _piece(40.0, low=17.0)})
    assert got[2].rule == "free" and got[2].gap_m == float("inf")


def test_a_seat_contact_is_the_bodys_own_floor_never_a_larger_underside():
    """I4 (MEASURED LDSP g9650, a pipe rack: posts at y 0, deck at 5): the
    root's ground-meeting cells, not the largest contact bin."""
    from auto_patch_v2.airport.group_record import _contact_level
    h = np.array([0.0, 0.0, 5.0, 5.0, 5.0, 5.0, np.nan])
    meets = np.array([True, True, True, True, True, True, False])
    cells, y = _contact_level(types.SimpleNamespace(h=h), meets, 0.3, 0.0)
    assert cells.tolist() == [0, 1] and y is None


def test_the_lowest_geometry_counts_a_scatter_piece_never_a_line():
    """I4 (MEASURED KMCI masts): the pole, a scatter piece, reaches the base."""
    from auto_patch_v2.airport.group_record import _base_y, _part_feet

    def part(pid, y, **kw):
        return types.SimpleNamespace(pid=pid, base_y=y, lat=1.0, lon=2.0,
                                     line=kw.get("line", False), scatter=kw.get("scatter", False))
    parts = [part(1, 17.332), part(2, -15.197, scatter=True), part(3, -20.0, line=True)]
    assert _base_y(parts, lambda q: 0.0) == -15.197
    assert [f[2] for f in _part_feet(parts, 0.5)] == [-15.197]


def test_a_self_placed_family_is_one_row_on_its_own_geometry_at_its_ground_line():
    """Review §3's pack facts (12-08c (1)): X-Plane already stands such a
    row on its feet -- an aircraft alone on its anchor; a row sharing its
    anchor, an MSL conversion, an origin off its geometry or a body
    authored off its ground line is not one."""
    def unit(anchor, base_y, *, rows=1, zero_y=0.0, agl=0.0, pid=1):
        parts = [types.SimpleNamespace(pid=pid, base_y=base_y, line=False)]
        mem = types.SimpleNamespace(parts=parts, zero_y=zero_y)
        return types.SimpleNamespace(anchor=anchor, agl_m=agl, members=[mem] * rows)
    box = {k: (0.0, 0.0, 60.0, 60.0) for k in range(1, 8)}

    def to_xy(lon, lat):
        return np.asarray(lon, float), np.asarray(lat, float)
    units = [unit((30.0, 30.0), -0.12, pid=1),                 # on its wheels
             unit((30.0, 30.0), -0.12, rows=2, pid=2),         # a shared anchor
             unit((30.0, 30.0), -0.12, zero_y=4.0, pid=3),     # an MSL conversion
             unit((70.0, 70.0), -0.12, pid=4),                 # origin off its body
             unit((30.0, 30.0), -3.0, pid=5),                  # authored below its line
             unit((30.0, 61.5), 2.4, agl=-2.5, pid=6)]         # AGL lift, 1.5 m off
    assert gf.self_placed(units, box, to_xy, reach_m=2.0, bar_m=0.5) == {0, 5}


def test_only_the_groups_of_a_self_placed_family_at_its_ground_line_stand_as_authored():
    """I7 (MEASURED KMCI g46383): a trim piece of a self-placed file
    authored 4.5 m up is no object on its own feet -- it keeps its seat."""
    from auto_patch_v2.airport.group_record import _self_placed
    parts = [types.SimpleNamespace(pid=1, base_y=-0.1, line=False),
             types.SimpleNamespace(pid=2, base_y=4.5, line=False)]
    mem = types.SimpleNamespace(parts=parts, zero_y=0.0)
    part = types.SimpleNamespace(units=[types.SimpleNamespace(
        anchor=(30.0, 30.0), agl_m=0.0, members=[mem])])
    box = {1: (0.0, 0.0, 60.0, 60.0), 2: (0.0, 0.0, 60.0, 60.0)}

    def to_xy(lon, lat):
        return np.asarray(lon, float), np.asarray(lat, float)
    law = types.SimpleNamespace(tables=types.SimpleNamespace(structures=types.SimpleNamespace(
        placement=types.SimpleNamespace(rigid_reach_m=2.0))))
    members_of = {10: [(mem, [1])], 20: [(mem, [2])], 30: [(mem, [1, 2])]}
    got = _self_placed(part, box, to_xy, {30: "seed"}, members_of, {1: 0, 2: 0}, law)
    assert got == {10}

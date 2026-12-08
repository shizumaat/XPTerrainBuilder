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


def _seed(rows, floor=0.0, frame=50.0):
    return ga.Seed(shapely.box(0, 0, 10, 10), frozenset(rows), floor, frame)


def _piece(e0, unit=0, p=50.0, low=0.0, rows=("r0",), grounded=False):
    return ga.Piece(np.array([[e0, 0.0, e0 + 2.0, 2.0]]), unit, p, low, frozenset(rows), grounded)


def test_a_piece_within_rigid_reach_rides_the_seed():
    got = ga.attach({1: _seed(["r0"])}, {2: _piece(11.0)}, ring_m=2.0, reach_m=100.0, storey=3.0)
    assert got[2].rule == "ring" and got[2].seed == 1


def test_a_piece_authored_a_storey_off_its_seeds_floor_hangs():
    """I6 (2): the family's own relation -- a sign 5 m up its building's
    family frame hangs; no ground is read."""
    got = ga.attach({1: _seed(["r0"])}, {2: _piece(40.0, low=5.0)},
                    ring_m=2.0, reach_m=100.0, storey=3.0)
    assert got[2].rule == "hang" and got[2].seed == 1 and got[2].off_m == 5.0


def test_a_piece_of_another_row_or_on_its_seeds_floor_stands_free():
    """MEASURED LDSP: stairs and poles of the tank farm's 44-row family (rows
    of their own, authored on that family's ground) are free -- a shared
    anchor assumed flat ground."""
    seeds = {1: _seed(["r0"])}
    pieces = {2: _piece(40.0, p=54.5, low=0.5, rows=("r9",)), 3: _piece(40.0, low=0.5)}
    got = ga.attach(seeds, pieces,
                    ring_m=2.0, reach_m=100.0, storey=3.0)
    assert got[2].rule == "free" and got[2].seed is None and got[2].off_m == 5.0
    assert got[3].rule == "free" and got[3].off_m == 0.5


def test_a_piece_authored_aloft_in_its_own_frame_hangs_on_its_nearest_seed():
    """MEASURED KMCI: canopy sheets 4.8-10.5 m up their own family frame, in
    rows of their own, sank 6-10 m when stood on the ground."""
    got = ga.attach({1: _seed(["r0"])}, {2: _piece(40.0, low=5.0, rows=("r9",))},
                    ring_m=2.0, reach_m=100.0, storey=3.0)
    assert got[2].rule == "hang" and got[2].seed == 1


def test_a_piece_with_ground_of_its_own_hangs_only_above_its_hosts_floor():
    """MEASURED KMCI: a footed street sign 5.9 m under its row's terminal
    floor stands free; footed posts of the terminal's own file 12 m over
    its lower floor ride it with one dz."""
    seeds = {1: _seed(["r0"])}
    pieces = {2: _piece(40.0, p=44.0, low=0.1, grounded=True),
              3: _piece(40.0, low=5.0, grounded=True)}
    got = ga.attach(seeds, pieces, ring_m=2.0, reach_m=100.0, storey=3.0)
    assert got[2].rule == "free" and got[2].seed is None and got[2].off_m == -5.9
    assert got[3].rule == "hang" and got[3].seed == 1


def test_a_piece_with_no_seed_in_reach_stands_free():
    got = ga.attach({}, {2: _piece(40.0, low=17.0)}, ring_m=2.0, reach_m=100.0, storey=3.0)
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

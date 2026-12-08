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
    assert gf.unit_p(None, units) == [100.0, 97.5]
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


def _seed(units, z0=50.0, frame=50.0):
    return ga.Seed(shapely.box(0, 0, 10, 10), frozenset(units), z0, frame)


def _piece(e0, unit=0, p=50.0, low=0.0, dem=50.0):
    return ga.Piece(np.array([[e0, 0.0, e0 + 2.0, 2.0]]), unit, p, low, dem)


def test_a_piece_within_rigid_reach_rides_the_seed():
    got = ga.attach({1: _seed([0])}, {2: _piece(11.0)}, ring_m=2.0, reach_m=100.0, storey=3.0)
    assert got[2].rule == "ring" and got[2].seed == 1


def test_a_piece_its_own_seed_would_hold_off_the_ground_hangs():
    # the seed stands 5 m higher than its own anchor reads: a hanging piece
    got = ga.attach({1: _seed([0], z0=55.0)}, {2: _piece(40.0)},
                    ring_m=2.0, reach_m=100.0, storey=3.0)
    assert got[2].rule == "hang" and got[2].seed == 1 and got[2].off_m == 5.0


def test_a_piece_of_another_family_or_on_the_ground_stands_free():
    seeds = {1: _seed([0], z0=55.0)}
    got = ga.attach(seeds, {2: _piece(40.0, unit=1), 3: _piece(40.0, low=0.5)},
                    ring_m=2.0, reach_m=100.0, storey=3.0)
    assert got[2].rule == "free" and got[2].seed is None
    assert got[3].rule == "hang"
    got = ga.attach({1: _seed([0])}, {3: _piece(40.0)}, ring_m=2.0, reach_m=100.0, storey=3.0)
    assert got[3].rule == "free"


def test_a_piece_a_storey_off_its_ground_with_no_seed_is_in_the_air():
    got = ga.attach({}, {2: _piece(40.0, low=17.0)}, ring_m=2.0, reach_m=100.0, storey=3.0)
    assert got[2].rule == "air" and got[2].off_m == 17.0 and got[2].gap_m == float("inf")

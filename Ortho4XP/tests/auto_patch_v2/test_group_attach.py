"""SEEDS AND PIECES (architecture review I6; riders review
``docs/specs/beta12-riders-review-20261208.md`` §3; RULINGS 2026-12-08c/l):
``airport/group_attach``.  Rule 3 is one comparison of authored heights
inside one anchor family -- no shape test, no DEM, no veto."""
from __future__ import annotations

import numpy as np
import shapely
from auto_patch_v2.airport import group_attach as ga


def _seed(rows=("r0",), floor=0.0, frame=50.0, lows=(), *, units=(0,), door=None,
          box=(0, 0, 10, 10)):
    g = (floor, *lows, *(() if door is None else (door,)))
    return ga.Seed(shapely.box(*box), frozenset(rows), floor, frame, tuple(lows),
                   frozenset(units), g)


def _piece(e0, unit=0, p=50.0, low=0.0, rows=("r0",)):
    return ga.Piece(np.array([[e0, 0.0, e0 + 2.0, 2.0]]), unit, p, low, frozenset(rows))


def _att(seeds, pieces):
    return ga.attach(seeds, pieces, ring_m=1.0, reach_m=100.0, storey=3.0, bar_m=0.5)


def test_hung_is_a_storey_over_the_highest_ground():
    assert not ga._hung(None, 3.0) and not ga._hung(2.999, 3.0) and ga._hung(3.0, 3.0)


def test_a_piece_over_its_seeds_outline_rides_it():
    got = _att({1: _seed()}, {2: _piece(4.0), 3: _piece(9.5, rows=("r9",))})
    assert got[2].rule == "ring" and got[2].seed == 1
    assert got[3].rule == "ring" and got[3].seed == 1      # touching within ring_m


def test_a_carried_piece_a_storey_off_its_seeds_floor_is_labelled_hang():
    got = _att({1: _seed()}, {2: _piece(4.0, low=19.0)})
    assert got[2].rule == "hang" and got[2].seed == 1 and got[2].off_m == 19.0
    assert got[2].aloft_m == 19.0


def test_a_piece_beside_a_seed_under_a_storey_stands_on_its_own_ground():
    """12-08c: on ground is the default -- within reach of its family's seed
    but under a storey over that seed's ground it is free."""
    got = _att({1: _seed()}, {2: _piece(11.5), 3: _piece(40.0, low=2.9)})
    assert all(got[k].rule == "free" and got[k].seed is None for k in (2, 3))
    assert got[3].off_m == 2.9 and got[3].aloft_m == 2.9 and got[2].gap_m == 1.5


def test_a_hung_piece_rides_the_nearest_seed_of_its_own_family():
    """KMCI g46515 (a facade light 13 m up beside the terminal): the nearest
    seed of ANOTHER family is never its host; with none of its own in reach
    it stands on the ground."""
    seeds = {1: _seed(units=(7,)), 5: _seed(box=(60, 0, 70, 10))}
    got = _att(seeds, {2: _piece(20.0, low=13.0), 3: _piece(20.0, unit=4, low=13.0)})
    assert got[2].rule == "hung" and got[2].seed == 5 and got[2].aloft_m == 13.0
    assert got[3].rule == "free" and got[3].aloft_m is None


def test_twins_at_one_height_get_one_verdict():
    """Review E2: the same file at the same ``y`` beside one seed -- near it
    or farther off -- hangs the same; nothing here reads the ground."""
    got = _att({1: _seed()}, {2: _piece(12.0, low=4.78), 3: _piece(70.0, low=4.78)})
    assert got[2].rule == got[3].rule == "hung" and got[2].seed == got[3].seed == 1
    assert got[2].aloft_m == got[3].aloft_m == 4.78


def test_a_trim_strip_a_storey_over_its_seeds_door_line_hangs():
    """Review E4 (KMCI g46383): a strip with a door read of its own, 10.3 m
    over the terminal's wall door line -- no read vetoes the comparison."""
    got = _att({1: _seed(floor=-5.82, door=-5.816)}, {2: _piece(30.0, low=4.482)})
    assert got[2].rule == "hung" and got[2].aloft_m == 10.298


def test_the_highest_ground_of_the_family_keeps_an_object_on_the_ground():
    """Review E5 (LDSP family 5): a seed with its floor at 0.0 and another
    with its door line at +3.0 -- an object at ``y`` 3.0 stands on the
    ground, one a storey over the door line hangs."""
    seeds = {1: _seed(), 5: _seed(floor=-0.93, door=3.0, box=(60, 0, 70, 10))}
    got = _att(seeds, {2: _piece(20.0, low=3.0), 3: _piece(20.0, low=6.5)})
    assert got[2].rule == "free" and got[2].aloft_m == 0.0
    assert got[3].rule == "hung" and got[3].seed == 1 and got[3].aloft_m == 3.5


def test_the_ground_levels_move_into_the_pieces_frame():
    """Heights compare at ``P + y`` (one family, X-Plane's own stack): a
    seed whose frame stands 4 m under the piece's family ``P``."""
    got = _att({1: _seed(frame=46.0, door=1.0)}, {2: _piece(30.0, low=0.5)})
    assert got[2].aloft_m == 3.5 and got[2].rule == "hung"


def test_a_piece_of_its_seeds_row_on_its_lower_level_rides_it():
    """Owner 20:08Z, review E9: footed posts of the terminal's own file
    standing at its lower road level take the row's one dz; a piece of
    another row at that height, or of the row off every lower level,
    stands free."""
    seeds = {1: _seed(lows=(-8.21,))}
    got = _att(seeds, {2: _piece(30.0, low=-8.14), 3: _piece(30.0, low=-8.14, rows=("r9",)),
                       4: _piece(30.0, low=-5.0)})
    assert got[2].rule == "level" and got[2].seed == 1
    assert got[3].rule == "free" and got[4].rule == "free"


def test_a_piece_with_no_seed_in_reach_stands_free():
    got = _att({}, {2: _piece(40.0, low=17.0)})
    assert got[2].rule == "free" and got[2].gap_m == float("inf") and got[2].aloft_m is None


def _near(e0, low, unit=3, zero=-0.0, near=True):
    return ga.Piece(np.array([[e0, 0.0, e0 + 2.0, 2.0]]), unit, 50.0, low,
                    frozenset(("rz",)), zero, near)


def test_rule_4_reads_the_authored_zero_only_near_the_anchor():
    """RULINGS 2026-12-08n (2)/(3), 12-08o: near its anchor a separate piece
    whose bottom stands more than the ground bar over its zero line is
    ALOFT; within it (or under it) its authored zero goes on the ground; far
    from its anchor its own lowest geometry stands (``free``)."""
    got = _att({}, {2: _near(200.0, 32.32), 3: _near(300.0, 0.4), 4: _near(400.0, -1.0),
                    5: _near(500.0, 32.32, near=False), 6: _near(600.0, 0.51)})
    assert got[2].rule == "aloft" and got[2].seed is None and got[2].aloft_m == 32.32
    assert got[3].rule == "zero" and got[4].rule == "zero" and got[4].aloft_m == -1.0
    assert got[5].rule == "free"
    assert got[6].rule == "aloft"


def test_an_aloft_piece_rides_a_seed_beside_it_of_any_family():
    """12-08n (2): no same-family restriction; beside = within a storey."""
    seeds = {1: _seed(units=(7,))}
    got = _att(seeds, {2: _near(12.0, 4.7), 3: _near(14.0, 4.7)})
    assert got[2].rule == "aloft" and got[2].seed == 1 and got[2].gap_m == 2.0
    assert got[3].rule == "aloft" and got[3].seed is None


def test_twins_at_one_height_get_one_verdict_whatever_their_ground():
    """Only authored heights are read: no DEM, no surface."""
    a = _att({}, {2: _near(200.0, 1.7, zero=0.0)})[2]
    b = _att({}, {2: _near(200.0, 1.7, zero=0.0)})[2]
    assert (a.rule, a.aloft_m) == (b.rule, b.aloft_m) == ("aloft", 1.7)

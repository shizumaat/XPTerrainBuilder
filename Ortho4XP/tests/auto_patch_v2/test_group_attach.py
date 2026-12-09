"""PIECES (owner RULINGS 2026-12-08l/p, 12-08n (3), 12-08o):
``airport/group_attach``.  A piece is a separate object: it rides nothing
and sits on its own ground -- its authored zero near its anchor, its own
underside far from it."""
from __future__ import annotations

import numpy as np
from auto_patch_v2.airport import group_attach as ga


def _near(e0, low, unit=3, zero=-0.0, near=True):
    return ga.Piece(np.array([[e0, 0.0, e0 + 2.0, 2.0]]), unit, 50.0, low,
                    frozenset(("rz",)), zero, near)


def test_a_separate_piece_near_its_anchor_puts_its_zero_on_the_ground():
    """12-08p (C): drawn high or low, near its anchor it is ``zero``, its
    height over its zero line read for the owner's list; far: ``free``."""
    got = ga.attach({2: _near(200.0, 32.32), 3: _near(300.0, 0.4),
                     4: _near(400.0, -1.0), 5: _near(500.0, 32.32, near=False),
                     6: _near(600.0, 0.51, zero=-0.2)})
    assert (got[2].rule, got[2].aloft_m) == ("zero", 32.32)
    assert (got[3].rule, got[4].rule, got[4].aloft_m) == ("zero", "free", -1.0)
    assert got[5] == ga.Attached("free")
    assert got[6].aloft_m == 0.71


def test_a_piece_with_no_geometry_or_no_zero_is_free():
    empty = ga.Piece(np.zeros((0, 4)), 0, 50.0, None, frozenset(), 0.0, True)
    unread = ga.Piece(np.array([[0.0, 0.0, 1.0, 1.0]]), 0, 50.0, 2.0, frozenset(), None, True)
    got = ga.attach({1: empty, 2: unread})
    assert got[1].rule == got[2].rule == "free"


def test_twins_at_one_height_get_one_verdict_whatever_their_ground():
    """Only authored heights are read: no DEM, no surface, no neighbour."""
    a = ga.attach({2: _near(200.0, 1.7, zero=0.0)})[2]
    b = ga.attach({7: _near(900.0, 1.7, zero=0.0)})[7]
    assert a == b == ga.Attached("zero", 1.7)


def test_a_piece_drawn_under_its_zero_stands_on_its_own_underside():
    """A pier drawn 15 m under its deck's zero: near or far, one verdict."""
    got = ga.attach({1: _near(0.0, -15.2), 2: _near(900.0, -15.2, near=False),
                     3: _near(50.0, -0.5)})
    assert got[1].rule == got[2].rule == "free" and got[1].aloft_m == -15.2
    assert got[3].rule == "zero"

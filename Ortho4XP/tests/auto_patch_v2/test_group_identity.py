"""ONE GROUP IDENTITY (``airport/group_identity``; owner RULINGS 2026-12-18b
(3)): one model's connected pieces never part -- the groups a block spans
merge; a piece with a visible gap, a joint (a cut span), a wall or a fence
standing on its ground joins nothing."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from auto_patch_v2.airport import group_identity as GI  # noqa: E402
from auto_patch_v2.airport.footprint_view import FREE, SOLID, THIN  # noqa: E402

_LAT, _LON, _M = 33.4, -112.0, 1.0 / 111_000.0


def _part(pid, x0, x1, line=False, stands=False):
    """A part whose plan spans ``x0..x1`` m east, 2 m north."""
    la0, la1 = _LAT, _LAT + 2 * _M
    lo0, lo1 = _LON + x0 * _M * 1.2, _LON + x1 * _M * 1.2
    ring = [(la0, lo0), (la0, lo1), (la1, lo1), (la1, lo0)]
    return NS(pid=pid, rings=(ring,), lat=la0, lon=lo0, box=(la0, lo0, la1, lo1), line=line,
              feet=((la0, lo0, 0.0),) if stands else (), base_y=0.0 if stands else 6.0,
              scatter=False)


def _view(parts, gids, kinds=None):
    return NS(pids=np.array([p.pid for p in parts]), gids=np.array(gids),
              kind=np.array(kinds or [SOLID] * len(parts)))


def _unit(*parts):
    return NS(members=(NS(parts=tuple(parts)),))


def test_one_models_touching_pieces_merge_their_groups():
    a, b, c = _part(1, 0, 10), _part(2, 10.2, 20), _part(3, 40, 50)
    mg = GI.merge(_view([a, b, c], [1, 2, 3]), [_unit(a, b), _unit(c)], set(), 0.5)
    assert mg.into == {2: 1} and mg.by == {1: ("unit:0",)}
    assert mg.blocks[1] == mg.blocks[2] == "unit:0.0"


def test_a_visible_gap_a_joint_a_wall_join_nothing():
    a, b = _part(1, 0, 10), _part(2, 30, 40)                 # 20 m apart: two pieces
    mg = GI.merge(_view([a, b], [1, 2]), [_unit(a, b)], set(), 0.5)
    assert not mg.into and {mg.blocks[1], mg.blocks[2]} == {"unit:0.0", "unit:0.1"}
    a, s, b = _part(1, 0, 10), _part(2, 10, 20), _part(3, 20, 30)
    # the span's own group is a joint (a cut link): the stations stay apart
    mg = GI.merge(_view([a, s, b], [1, 9, 3]), [_unit(a, s, b)], {9}, 0.5)
    assert not mg.into
    # a wall standing on its ground between two buildings of its file
    w = _part(2, 10, 20, line=True, stands=True)
    mg = GI.merge(_view([a, w, b], [1, 1, 3]), [_unit(a, w, b)], set(), 0.5)
    assert not mg.into
    # a fence (FREE) and a thin part link nothing either
    mg = GI.merge(_view([a, s, b], [1, FREE, 3]), [_unit(a, s, b)], set(), 0.5)
    assert not mg.into
    mg = GI.merge(_view([a, s, b], [1, 1, 3], [SOLID, THIN, SOLID]), [_unit(a, s, b)],
                  set(), 0.5)
    assert not mg.into
    # a line held up off its ground (a rail on its piers) is a piece of its model
    r = _part(2, 10, 20, line=True, stands=False)
    mg = GI.merge(_view([a, r, b], [1, 1, 3]), [_unit(a, r, b)], set(), 0.5)
    assert mg.into == {3: 1}


def test_a_skybridge_of_the_file_carries_its_buildings_together():
    """A non-guideway cut link of the family (a skybridge between two of its
    buildings) carries its pieces: the end groups merge, the link keeps its
    own group; a guideway span (a joint, no carrier) does not."""
    a, s, b = _part(1, 0, 10), _part(2, 10, 20), _part(3, 20, 30)
    mg = GI.merge(_view([a, s, b], [1, 9, 3], [SOLID, THIN, SOLID]), [_unit(a, s, b)],
                  {9}, 0.5, carriers={9})
    assert mg.into == {3: 1} and 9 not in mg.into
    assert mg.blocks[1] == mg.blocks[2] == mg.blocks[3] == "unit:0.0"
    mg = GI.merge(_view([a, s, b], [1, 9, 3]), [_unit(a, s, b)], {9}, 0.5, carriers=set())
    assert not mg.into



def test_a_merge_shares_the_seat_never_the_pads():
    """RULINGS 2026-12-18b (3) under 'airside is king': a merged group is one
    group to the seat (``plan_groups``) while each piece keeps its own
    cluster bodies (``plan_pieces``, ``parted_bodies(by_piece=True)``) --
    KATL Terminal D's south piece joined its pad to the main one's (35 -> 89
    pad nodes, a new apron step) when the clusters read the merged group."""
    from auto_patch_v2.airport import footprint_view as FV
    from auto_patch_v2.airport.placement_family import parted_bodies
    a, b = _part(1, 0, 10), _part(2, 10, 20)
    view = FV.FootprintView(np.array([1, 2]), np.array([1, 1]), np.array([SOLID, SOLID]),
                            np.zeros(2, bool), np.zeros(2, bool), pieces=np.array([1, 2]))
    plan = NS(units=(_unit(a, b),), footprint=view)
    assert FV.plan_groups(plan) == {1: 1, 2: 1}
    assert FV.plan_pieces(plan) == view.piece_of() == {1: 1, 2: 2}
    seat, _o, _g = parted_bodies(plan, frozenset(), 0.5)
    pads, _o, gid_of = parted_bodies(plan, frozenset(), 0.5, by_piece=True)
    assert sorted(seat.values()) == [(1, 2)] and sorted(pads.values()) == [(1,), (2,)]
    assert gid_of == {1: 1, 2: 2}
    unmerged = FV.FootprintView(np.array([1]), np.array([4]), np.array([SOLID]),
                                np.zeros(1, bool), np.zeros(1, bool))
    assert unmerged.piece_of() == unmerged.group_of() == {1: 4}


def test_a_structure_row_joins_no_groups():
    """Master ruling 2026-12-18 (a) on RULINGS 2026-12-04a (5)/(6), 12-18a: a
    bridge's rows (a frame whose every member is a deck by the object
    stage's verdict) and a pit's (a walled plate's rows) never join groups,
    as a wall does not -- KLAX's people-mover tracks (one flag-deck file
    across five groups) joined the terminals into one group."""
    a, s, b = _part(1, 0, 10), _part(2, 10, 20), _part(3, 20, 30)
    deck = NS(members=(NS(id="obj1", deck_kind="flag", parts=(a, s, b)),))
    mg = GI.merge(_view([a, s, b], [1, 1, 3]), [deck], set(), 0.5)
    assert not mg.into
    pit = NS(members=(NS(id="obj2", deck_kind="", parts=(a, s, b)),))
    assert GI.merge(_view([a, s, b], [1, 1, 3]), [pit], set(), 0.5).into == {3: 1}
    assert not GI.merge(_view([a, s, b], [1, 1, 3]), [pit], set(), 0.5,
                        pits={"obj2"}).into

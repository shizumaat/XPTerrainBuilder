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


def test_union_masks():
    m1 = (0, 0, 1, 2, np.packbits(np.array([1, 0], bool)).tobytes())
    m2 = (1, 1, 1, 1, np.packbits(np.array([1], bool)).tobytes())
    r0, c0, h, w, bits = GI.union_masks([m1, m2])
    got = np.unpackbits(np.frombuffer(bits, np.uint8), count=h * w).reshape(h, w)
    assert (r0, c0, h, w) == (0, 0, 2, 2) and got.tolist() == [[1, 0], [0, 1]]

"""Synthetic checks of the earthwork-pass prototype (lane learth1,
``tools/earthwork_proto``): two levels joined across open ground, across a
road corridor, and across a kerb -- the envelope, the conflict table and
the QP on hand-built grids (design 2.2-2.4).  Headless, no data."""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

from earthwork_proto import domain as D  # noqa: E402
from earthwork_proto import qp as Q  # noqa: E402
from earthwork_proto import sweeps as SW  # noqa: E402

G = 2.0


def _strip(nx: int, z_left: float, z_right: float, road: bool = False,
           right_rank: int = 3) -> D.Grid:
    """A 3-row strip: column 0 stations at ``z_left`` (rank 1), the last
    column stations at ``z_right`` (``right_rank``), the rest free; a road
    corridor along x when ``road``."""
    ny = 3
    idx = np.arange(ny * nx).reshape(ny, nx)
    ii, jj = np.nonzero(idx >= 0)
    n = len(ii)
    kind = np.full(n, D.FREE)
    z = np.full(n, np.nan)
    rank = np.zeros(n, int)
    left, right = jj == 0, jj == nx - 1
    kind[left | right] = D.STATION
    z[left], z[right] = z_left, z_right
    rank[left], rank[right] = 1, right_rank
    t = np.where(kind == D.FREE, 0.5 * (z_left + z_right), np.nan)
    sigma = np.where(kind == D.FREE, 3.0, np.nan)
    tan = np.tile([1.0, 0.0], (n, 1)) if road else np.zeros((n, 2))
    return D.Grid(G, 0.0, 0.0, nx, ny, idx, np.stack([jj * G, ii * G], -1).astype(float),
                  np.stack([ii, jj], -1), kind, z, rank, ["L" if c == 0 else "R" for c in jj],
                  np.full(n, road), tan, t, sigma, np.zeros(n, bool))


def _run(grid):
    ed = SW.build_edges(grid, 0.10, 0.02, 0.33)
    recs, hist, (U, L) = SW.resolve(grid, ed, lambda x, y: (y, x))
    h, stats = Q.solve(grid, ed, U, L, Q.bending_weight(0.15), 1.0 / 0.05 ** 2, 0.05,
                       log=lambda *_: None)
    return ed, recs, h, stats


def test_feasible_open_ground_is_a_bank_within_the_cap():
    grid = _strip(21, 0.0, 5.0)            # 40 m at 1:3 holds 13.2 m
    ed, recs, h, _ = _run(grid)
    assert recs == []
    gr = np.abs(h[ed.a] - h[ed.b]) / ed.length
    assert gr.max() <= 0.33 + 0.006


def test_open_ground_conflict_opens_one_generated_wall():
    grid = _strip(6, 0.0, 10.0)            # 10 m at 1:3 holds 3.3 m < 10 m
    ed, recs, h, _ = _run(grid)
    assert {r.kind for r in recs} == {"generated"}
    assert (ed.cls == SW.WALL).any()
    ok = ed.cls == SW.OPEN
    assert (np.abs(h[ed.a] - h[ed.b]) / ed.length)[ok].max() <= 0.33 + 0.006


def test_road_conflict_between_senior_welds_is_standing():
    grid = _strip(11, 0.0, 4.0, road=True)  # 20 m at 10 % holds 2 m < 4 m
    ed, recs, h, _ = _run(grid)
    assert {r.kind for r in recs} == {"standing"}
    assert not (ed.cls == SW.WALL).any()


def test_road_conflict_with_a_kerb_yields_the_kerb():
    grid = _strip(11, 0.0, 4.0, road=True, right_rank=D.RANK_KERB)
    ed, recs, h, _ = _run(grid)
    assert [r.kind for r in recs][:1] == ["yield_kerb"]
    assert (grid.kind[grid.ij[:, 1] == 10] == D.ABSENT).all()
    rr = ed.cls == SW.ROAD
    live = (grid.kind[ed.a] != D.ABSENT) & (grid.kind[ed.b] != D.ABSENT)
    assert (np.abs(h[ed.a] - h[ed.b]) / ed.length)[rr & live].max() <= 0.10 + 0.006


@pytest.mark.parametrize("sig", [0.15])
def test_bending_weight_prices_a_bump_like_lidar(sig):
    w = Q.bending_weight(sig)
    assert w * 20 * 0.1 ** 2 == pytest.approx((0.1 / sig) ** 2)

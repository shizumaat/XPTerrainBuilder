"""The solve (design 2.4): one convex QP per connected free piece.

    min  sum w_t (h - t)^2 + w_g sum_hinge max(0, |dh| - s_des len)^2
         + w_b ||Lap h||^2
    s.t. |dh_e| <= cap_e len_e   on every R and O edge (hard)

Stations are constants (Dirichlet).  W edges carry nothing (no cap, no
bending across them); S edges (a standing conflict) carry no hard cap and
their excess over the cap is priced at ``w_g`` (the road's least-squares
best grade).  The hinge is a slack per priced edge.  OSQP, warm-started at
``clamp(t, Lo, U)``."""
from __future__ import annotations

import time

import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components

from .domain import ABSENT, FREE, STATION, Grid
from .sweeps import OPEN, ROAD, SOFT, WALL, Edges

__all__ = ["solve", "bending_weight"]


def bending_weight(sigma_lidar: float, bump_m: float = 0.1) -> float:
    """Design 2.4: ``w_b`` such that a ``bump_m`` bump on one node of the
    4-neighbour Laplacian (own row 4 b, four rows b: 20 b^2) costs what
    ``bump_m`` off lidar costs (``(b / sigma)^2``)."""
    return (bump_m / sigma_lidar) ** 2 / (20.0 * bump_m ** 2)


def _pieces(grid: Grid, ed: Edges):
    free = np.nonzero(grid.kind == FREE)[0]
    vi = np.full(len(grid.kind), -1)
    vi[free] = np.arange(len(free))
    ff = (grid.kind[ed.a] == FREE) & (grid.kind[ed.b] == FREE) & (ed.cls != WALL)
    g = sp.coo_matrix((np.ones(ff.sum()), (vi[ed.a[ff]], vi[ed.b[ff]])),
                      shape=(len(free), len(free)))
    k, lab = connected_components(g, directed=False)
    return free, lab, k


def solve(grid: Grid, ed: Edges, U, L, w_b: float, w_g: float, s_des_road: float,
          eps: float = 5e-3, max_iter: int = 40000, log=print) -> tuple[np.ndarray, list]:
    """``(h per node (stations their level, absent nan), per-piece stats)``."""
    import osqp
    h = np.where(grid.kind == STATION, grid.z, np.nan)
    free, lab, k = _pieces(grid, ed)
    live = (grid.kind[ed.a] != ABSENT) & (grid.kind[ed.b] != ABSENT)
    live &= (grid.kind[ed.a] == FREE) | (grid.kind[ed.b] == FREE)
    piece_of = np.full(len(grid.kind), -1)
    piece_of[free] = lab
    # an edge belongs to the piece of its free end (a station is shared)
    epc = np.where(grid.kind[ed.a] == FREE, piece_of[ed.a], piece_of[ed.b])
    order = np.argsort(epc[live], kind="stable")
    e_live = np.nonzero(live)[0][order]
    e_piece = epc[e_live]
    bounds = np.searchsorted(e_piece, np.arange(k + 1))
    n_order = np.argsort(lab, kind="stable")
    n_bounds = np.searchsorted(lab[n_order], np.arange(k + 1))
    stats = []
    for p in range(k):
        nodes = free[n_order[n_bounds[p]:n_bounds[p + 1]]]
        edges = e_live[bounds[p]:bounds[p + 1]]
        t0 = time.time()
        x, st = _solve_piece(grid, ed, nodes, edges, U, L, w_b, w_g, s_des_road, eps,
                             max_iter, osqp)
        h[nodes] = x
        st.update(piece=p, nodes=int(len(nodes)), edges=int(len(edges)),
                  wall_s=round(time.time() - t0, 3))
        stats.append(st)
        if len(nodes) > 20000:
            log(f"  piece {p}: {len(nodes)} nodes, {len(edges)} edges, {st}")
    return h, stats


def _solve_piece(grid, ed, nodes, edges, U, L, w_b, w_g, s_des_road, eps, max_iter, osqp):
    n = len(nodes)
    vi = np.full(len(grid.kind), -1)
    vi[nodes] = np.arange(n)
    a, b = ed.a[edges], ed.b[edges]
    cls, cap, ln = ed.cls[edges], ed.cap[edges], ed.length[edges]
    za = np.where(vi[a] < 0, grid.z[a], 0.0)
    zb = np.where(vi[b] < 0, grid.z[b], 0.0)
    const = za - zb
    # --- bending: 4-neighbour Laplacian rows of the free nodes
    card = (np.abs(ed.u[edges]).min(1) < 0.1) & (cls != WALL)
    rows, cols, vals, crow, cval = [], [], [], [], []
    for s_, o_ in ((a, b), (b, a)):
        m = card & (vi[s_] >= 0)
        r = vi[s_[m]]
        rows += [r, r]
        cols += [r, np.where(vi[o_[m]] >= 0, vi[o_[m]], -1)]
        vals += [-np.ones(m.sum()), np.ones(m.sum())]
        crow.append(r)
        cval.append(np.where(vi[o_[m]] < 0, grid.z[o_[m]], 0.0))
    rows, cols, vals = np.concatenate(rows), np.concatenate(cols), np.concatenate(vals)
    keep = cols >= 0
    Lf = sp.csr_matrix((vals[keep], (rows[keep], cols[keep])), shape=(n, n))
    c = np.bincount(np.concatenate(crow), weights=np.concatenate(cval), minlength=n)
    # --- targets
    t = grid.t[nodes]
    wt = np.where(np.isfinite(t) & np.isfinite(grid.sigma[nodes]),
                  1.0 / np.square(np.nan_to_num(grid.sigma[nodes], nan=1.0)), 0.0)
    t0 = np.nan_to_num(t)
    # --- hinge edges: R (design grade) and S (their cap)
    hinge = (cls == ROAD) | (cls == SOFT)
    nh = int(hinge.sum())
    thr = np.where(cls == ROAD, np.minimum(cap, s_des_road), cap) * ln
    P = 2.0 * w_b * (Lf.T @ Lf) + sp.diags(2.0 * wt)
    P = sp.block_diag([P, sp.diags(np.full(nh, 2.0 * w_g))], format="csc")
    q = np.concatenate([2.0 * w_b * (Lf.T @ c) - 2.0 * wt * t0, np.zeros(nh)])
    # --- rows
    def dh_rows(sel):
        m = int(sel.sum())
        r = np.arange(m)
        ia, ib = vi[a[sel]], vi[b[sel]]
        rr = np.concatenate([r[ia >= 0], r[ib >= 0]])
        cc = np.concatenate([ia[ia >= 0], ib[ib >= 0]])
        vv = np.concatenate([np.ones((ia >= 0).sum()), -np.ones((ib >= 0).sum())])
        return sp.csr_matrix((vv, (rr, cc)), shape=(m, n + nh)), const[sel]
    hard = (cls == ROAD) | (cls == OPEN)
    A1, k1 = dh_rows(hard)
    lim = (cap * ln)[hard]
    l1, u1 = -lim - k1, lim - k1
    Ah, kh = dh_rows(hinge)
    sl = sp.csr_matrix((-np.ones(nh), (np.arange(nh), n + np.arange(nh))), shape=(nh, n + nh))
    A2, A3 = Ah + sl, -Ah + sl
    u2, u3 = thr[hinge] - kh, thr[hinge] + kh
    A4 = sp.csr_matrix((np.ones(nh), (np.arange(nh), n + np.arange(nh))), shape=(nh, n + nh))
    A = sp.vstack([A1, A2, A3, A4], format="csc")
    lo = np.concatenate([l1, np.full(nh, -np.inf), np.full(nh, -np.inf), np.zeros(nh)])
    up = np.concatenate([u1, u2, u3, np.full(nh, np.inf)])
    with np.errstate(invalid="ignore"):
        mid = 0.5 * (L[nodes] + U[nodes])
    x0 = np.clip(np.where(np.isfinite(t), t, mid),
                 L[nodes], U[nodes])
    x0 = np.where(np.isfinite(x0), x0, np.nanmean(grid.z[grid.kind == STATION]))
    prob = osqp.OSQP()
    prob.setup(P, q, A, lo, up, verbose=False, eps_abs=eps, eps_rel=1e-6,
               polishing=True, max_iter=max_iter, warm_starting=True)
    prob.warm_start(x=np.concatenate([x0, np.zeros(nh)]))
    res = prob.solve()
    x = res.x[:n] if res.x is not None and np.all(np.isfinite(res.x[:n])) else x0
    viol = 0.0
    if A1.shape[0]:
        d = A1 @ np.concatenate([x, np.zeros(nh)])
        viol = float(max(0.0, (d - u1).max(), (l1 - d).max()))
    return x, {"status": str(res.info.status), "iter": int(res.info.iter),
               "hinge": nh, "hard_rows": int(A1.shape[0]), "max_violation_m": round(viol, 4),
               "osqp_s": round(float(res.info.run_time), 3)}

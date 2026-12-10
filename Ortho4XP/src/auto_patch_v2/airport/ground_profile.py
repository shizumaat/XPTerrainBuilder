"""THE GROUNDSIDE NETWORK'S OWN SOLVE (spec
``docs/specs/groundside-network-spec-v2-20261210.md`` §2.2 N1; owner
RULINGS 2026-12-10c): one level per route node of the traced network, from
its pins, with no map, no rows and no QP -- the profile math only (the trace
that names the nodes and pins is ``airport/ground_network``).

1. CLAMP: the floor's graph Lipschitz MID-ENVELOPE at the road cap,
   ``(U + L) / 2`` with ``U(v) = max_u f(u) - c d(u, v)`` and ``L(v) = min_u
   f(u) + c d(u, v)`` over walked route distance (the core's own clamp,
   ``O4_Vector_Utils.cap_lipschitz_profile``, on a graph; RULINGS §37 (6)).
2. LADDER: edge by edge the design grade, then the road cap, then the steep
   cap, only between the pins that need it (:func:`_ladder`).
3. PROFILE ``z = clip(clamp, lower, upper)``: each of the three is Lipschitz
   at the edge's limit ``max(rung, road cap)``, so ``z`` is, and it equals
   every pin -- the hard set is feasible by construction.
4. CONFLICT: where no rung opens between two pins the JUNIOR pin (the
   caller's rank) leaves the profile and stands as one declared step.
5. ROUNDING: along each chain between pins and junctions the mean over a
   window shrinking to zero at the chain's ends; a chain on which an edge
   would pass its limit keeps the unrounded ``z``."""
from __future__ import annotations

import collections
import dataclasses as _dc
import typing as _t

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

__all__ = ["Profile", "solve_profile"]

#: rounds of one ladder rung's spread before the next rung
_LADDER_ITER = 40
#: a window that closes by less than this is open (m)
_OPEN_M = 0.01
#: rounds of the junior-pin cut before the conflicts stand as they are
_CONFLICT_ITER = 12
#: the window ``breaks`` reads the grade over (m)
_BREAK_M = 10.0


def _graph(n: int, edges, net: np.ndarray, pins: _t.Mapping[int, float], g):
    """The directed edges walked from a pin or a network node INTO a
    network node (a pin is a terminal), weighted by each edge's grade."""
    rows, cols, ws = [], [], []
    for (a, b, w), ge in zip(edges, g, strict=False):
        for u, v in ((a, b), (b, a)):
            if net[v] and (net[u] or u in pins):
                rows.append(u)
                cols.append(v)
                ws.append(ge * w + 1e-9)
    return rows, cols, ws


def _envelope(n: int, edges, net: np.ndarray, pins: _t.Mapping[int, float], g,
              preds: bool = False):
    """``(lower, upper)`` = ``(max_p z_p - b(p), min_p z_p + b(p))`` over the
    nodes ``net``, ``b`` the walked route distance from pin ``p`` weighted by
    each edge's grade ``g`` (``{node: level}`` pins; through ``net`` only).
    ``preds``: also, per node, the pin that binds ``lower`` and ``upper``."""
    rows, cols, ws = _graph(n, edges, net, pins, g)
    zs = np.array(list(pins.values()), float)
    keys = list(pins.keys())
    big = float(np.abs(zs).max()) + 1.0 if len(zs) else 1.0
    out, src = [], []
    for sign in (1.0, -1.0):
        m = coo_matrix((ws + [sign * z + big for z in zs], (rows + [n] * len(pins),
                                                            cols + keys)),
                       shape=(n + 1, n + 1)).tocsr()
        if preds:
            d, p = dijkstra(m, directed=True, indices=n, return_predecessors=True)
            src.append(_binding(p, n))
        else:
            d = dijkstra(m, directed=True, indices=n)
        out.append(sign * (d[:n] - big))
    if preds:
        return out[1], out[0], src[1], src[0]
    return out[1], out[0]


def _binding(pred: np.ndarray, n: int) -> np.ndarray:
    """Per node the pin its shortest path from the super node ``n`` left
    through (-1 where unreached)."""
    out = np.full(n, -2)
    for v in range(n):
        path, u = [], v
        while 0 <= u != n and out[u] == -2:
            path.append(u)
            u = int(pred[u])
        res = path[-1] if u == n else -1 if u < 0 else int(out[u])
        out[path] = res
    return out


def _ladder(n: int, edges, net: np.ndarray, pins: _t.Mapping[int, float], rungs):
    """THE LADDER, STRETCH BY STRETCH: every edge starts at the design
    grade; where the pins' window closes (``lower > upper``) the edges of
    those nodes rise to the next rung until it opens, so a road steepens
    only between the pins that need it.  ``(lower, upper, grade per edge,
    nodes no rung opens)``."""
    g = np.full(len(edges), rungs[0])
    touch = collections.defaultdict(list)
    for k, (a, b, _w) in enumerate(edges):
        touch[a].append(k)
        touch[b].append(k)
    sel = np.nonzero(net)[0]
    for rung in (*rungs[1:], None):
        for _it in range(_LADDER_ITER):
            lo, up = _envelope(n, edges, net, pins, g)
            bad = sel[lo[sel] > up[sel] + _OPEN_M]
            if not len(bad) or rung is None:
                break
            ks = [k for v in bad.tolist() for k in touch[v] if g[k] < rung]
            if not ks:
                break
            g[ks] = rung
        if not len(bad):
            break
    return lo, up, g, bad


def _clamp(n: int, edges, net: np.ndarray, floor: np.ndarray, cap: float) -> np.ndarray:
    """STEP 1: the floor's mid-envelope at ``cap`` over walked route
    distance through ``net`` (nan where no floored node is reached)."""
    fl = {int(v): float(floor[v]) for v in np.nonzero(net & np.isfinite(floor))[0]}
    if not fl:
        return np.full(n, np.nan)
    hi, lo = _envelope(n, edges, net, fl, np.full(len(edges), cap))
    with np.errstate(invalid="ignore"):
        out = 0.5 * (hi + lo)
    out[~np.isfinite(out)] = np.nan
    return out


@_dc.dataclass(frozen=True)
class Profile:
    """The network's solve: ``z`` per node (the profile on the network, the
    pin's level on a pin, nan elsewhere), ``limit`` per edge (``max(rung,
    road cap)``; 0 off the network), ``rung`` per edge, ``conflicts``
    (``{pin, cls, z, against, height}``: a junior pin cut out, its declared
    step), and the report."""

    z: np.ndarray
    rung: np.ndarray
    limit: np.ndarray
    conflicts: tuple
    report: dict


def _resolve(n: int, edges, net, pins: dict, rungs, rank: _t.Mapping[int, int]):
    """STEPS 2 and 4: the ladder, and while a window stays shut the junior
    of the two pins binding it cut out.  ``(lower, upper, rung, cut pins
    {pin: against})``."""
    pins = dict(pins)
    cut: dict[int, int] = {}
    for _it in range(_CONFLICT_ITER):
        lo, up, g, bad = _ladder(n, edges, net, pins, rungs)
        if not len(bad):
            return lo, up, g, cut
        _l, _u, p_lo, p_up = _envelope(n, edges, net, pins, g, preds=True)
        v = int(bad[np.argmax(lo[bad] - up[bad])])
        a, b = int(p_lo[v]), int(p_up[v])
        if a < 0 or b < 0 or a == b:
            return lo, up, g, cut
        junior = a if rank.get(a, 99) > rank.get(b, 99) else b
        cut[junior] = b if junior == a else a
        pins.pop(junior)
    return lo, up, g, cut


def _chains(n: int, edges, net: np.ndarray, pins: _t.Mapping[int, float]):
    """The chains of the network between pins, junctions and ends: lists of
    ``(node, edge index)`` (the first edge index -1)."""
    keep = [(k, a, b) for k, (a, b, _w) in enumerate(edges)
            if (net[a] or net[b]) and (net[a] or a in pins) and (net[b] or b in pins)]
    adj = collections.defaultdict(list)
    for k, a, b in keep:
        adj[a].append((b, k))
        adj[b].append((a, k))

    def end(v):
        return not net[v] or len(adj[v]) != 2
    out, seen = [], set()
    for s in sorted(adj):
        if not end(s):
            continue
        for v0, k0 in adj[s]:
            if k0 in seen:
                continue
            ch, v, k = [(s, -1)], v0, k0
            while True:
                seen.add(k)
                ch.append((v, k))
                if end(v):
                    break
                v, k = next((x, kk) for x, kk in adj[v] if kk != k)
                if k in seen:
                    break
            out.append(ch)
    return out


def _arc(ch, edges) -> np.ndarray:
    return np.concatenate([[0.0], np.cumsum([edges[k][2] for _v, k in ch[1:]])])


def _integral(s: np.ndarray, zz: np.ndarray, F: np.ndarray, x: float) -> float:
    """The integral of the piecewise-linear ``zz`` over ``s`` from 0 to
    ``x`` (``F`` its value at the nodes)."""
    j = int(np.clip(np.searchsorted(s, x, side="right") - 1, 0, len(s) - 2))
    t = (x - s[j]) / (s[j + 1] - s[j]) if s[j + 1] > s[j] else 0.0
    zx = zz[j] + t * (zz[j + 1] - zz[j])
    return float(F[j] + (x - s[j]) * 0.5 * (zz[j] + zx))


def _rounded(z: np.ndarray, chains, edges, limit: np.ndarray, half_m: float):
    """STEP 5: ``(z rounded, chains kept unrounded)``."""
    out = z.copy()
    kept = 0
    for ch in chains:
        if len(ch) < 3:
            continue
        nodes = [v for v, _k in ch]
        s = _arc(ch, edges)
        zz = z[nodes]
        if not np.isfinite(zz).all():
            kept += 1
            continue
        F = np.concatenate([[0.0], np.cumsum(np.diff(s) * 0.5 * (zz[1:] + zz[:-1]))])
        new = zz.copy()
        L = s[-1]
        for i in range(1, len(nodes) - 1):
            h = min(half_m, s[i], L - s[i])
            if h > 1e-6:
                new[i] = (_integral(s, zz, F, s[i] + h)
                          - _integral(s, zz, F, s[i] - h)) / (2.0 * h)
        ks = [k for _v, k in ch[1:]]
        gr = np.abs(np.diff(new)) / np.maximum(np.diff(s), 1e-9)
        if np.any(gr > limit[ks] + 1e-6):
            kept += 1
            continue
        out[nodes] = new
    return out, kept


def _breaks(z: np.ndarray, chains, edges, cap: float) -> int:
    """Grade changes over the road cap between consecutive windows of
    :data:`_BREAK_M` along the chains."""
    n = 0
    for ch in chains:
        nodes = [v for v, _k in ch]
        s = _arc(ch, edges)
        if s[-1] < 2 * _BREAK_M or not np.isfinite(z[nodes]).all():
            continue
        x = np.arange(0.0, s[-1] + 1e-9, _BREAK_M)
        g = np.diff(np.interp(x, s, z[nodes])) / _BREAK_M
        n += int(np.sum(np.abs(np.diff(g)) > cap))
    return n


def _edge_excess(z: np.ndarray, edges, limit: np.ndarray) -> np.ndarray:
    """Per edge the grade over its limit (0 where within; nan-free)."""
    out = np.zeros(len(edges))
    for k, (a, b, w) in enumerate(edges):
        if limit[k] > 0 and np.isfinite(z[a]) and np.isfinite(z[b]) and w > 0:
            out[k] = max(0.0, abs(z[a] - z[b]) / w - limit[k])
    return out


def solve_profile(n: int, edges, net: np.ndarray, pins: _t.Mapping[int, float],
                  floor: np.ndarray, rungs, cap: float, rank: _t.Mapping[int, int],
                  half_m: float) -> Profile:
    """N1 (module docstring) on the route graph: ``net`` the network's
    nodes, ``pins`` ``{node: level}``, ``floor`` per node (nan: no floor),
    ``rungs`` the ladder, ``cap`` the road cap, ``rank`` per pin (lower is
    senior), ``half_m`` the rounding's half-width."""
    lo, up, g, cut = _resolve(n, edges, net, dict(pins), rungs, rank)
    clamp = _clamp(n, edges, net, floor, cap)
    with np.errstate(invalid="ignore"):
        mid = 0.5 * (lo + up)
    z = np.where(np.isfinite(clamp), np.clip(clamp, lo, np.maximum(lo, up)), mid)
    z = np.where(net & np.isfinite(z), z, np.nan)
    live = {p: v for p, v in pins.items() if p not in cut}
    for p, v in live.items():
        z[p] = v
    for p in cut:
        z[p] = pins[p]
    limit = np.zeros(len(edges))
    for k, (a, b, _w) in enumerate(edges):
        if (net[a] or a in live) and (net[b] or b in live) and (net[a] or net[b]):
            limit[k] = max(g[k], cap)
    chains = _chains(n, edges, net, live)
    before = _breaks(z, chains, edges, cap)
    zr, kept = _rounded(z, chains, edges, limit, half_m)
    conflicts = []
    for p, other in sorted(cut.items()):
        nb = [b if a == p else a for a, b, _w in edges if p in (a, b)]
        nz = [zr[v] for v in nb if net[v] and np.isfinite(zr[v])]
        conflicts.append({"pin": p, "against": other, "z": round(float(pins[p]), 2),
                          "height": round(max((abs(pins[p] - x) for x in nz), default=0.0), 2)})
    by = collections.Counter(round(100 * float(x)) for x, m in zip(g, limit, strict=True) if m > 0)
    rep = {"nodes": int(net.sum()), "pins": len(live), "conflicts": len(cut),
           "unresolved": int(np.sum(net & ~np.isfinite(zr))),
           "edges_over_limit": int(np.sum(_edge_excess(zr, edges, limit) > 1e-6)),
           "breaks": {"before": before, "after": _breaks(zr, chains, edges, cap)},
           "chains": len(chains), "chains_unrounded": kept,
           "by_rung_edges": {f"{k}%": v for k, v in sorted(by.items())}}
    return Profile(zr, g, limit, tuple(conflicts), rep)

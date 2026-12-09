"""Edge classes and caps (design 2.2), the feasibility envelope (two
multi-source cap-length sweeps) and the conflict table (design 2.3).

An edge joins two present grid nodes along one of four directions (E, N,
NE, NW: 8-neighbour); an edge between two stations carries nothing.  Its
class: R when both ends lie in a road corridor (cap ``road_max_grade``
along the road's tangent, the piece role's transverse cap across it), O
otherwise (``bank_slope``), W once a conflict opened it (no cap), S (soft)
once a standing conflict relaxed it (no hard cap, its excess priced).

``U(x) = min_i (z_i + d(i, x))`` and ``Lo(x) = max_i (z_i - d(i, x))`` over
the stations ``i``, ``d`` the shortest cap-length path: a height field
inside the caps exists iff ``Lo <= U`` everywhere, and the sweeps' source
labels name the two stations of every conflict."""
from __future__ import annotations

import dataclasses as _dc

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from .domain import ABSENT, FREE, RANK_KERB, RANK_LANDING, STATION, Grid

__all__ = ["Edges", "Record", "build_edges", "sweep", "resolve", "walls_after",
           "ROAD", "OPEN", "WALL", "SOFT"]

ROAD, OPEN, WALL, SOFT = 0, 1, 2, 3
_DIRS = ((0, 1), (1, 0), (1, 1), (1, -1))
#: a conflict below this is solver noise
CONFLICT_TOL_M = 0.01


@_dc.dataclass
class Edges:
    """``a, b`` node indices, ``length``, ``cap`` (grade), ``cls``."""
    a: np.ndarray
    b: np.ndarray
    length: np.ndarray
    cap: np.ndarray
    cls: np.ndarray
    u: np.ndarray
    owner: np.ndarray


def build_edges(grid: Grid, road_cap: float, cross_cap: float, bank: float) -> Edges:
    a_l, b_l, u_l = [], [], []
    for di, dj in _DIRS:
        src = grid.idx[0:grid.ny - di, max(0, -dj):grid.nx - max(0, dj)]
        dst = grid.idx[di:grid.ny, max(0, dj):grid.nx - max(0, -dj)]
        m = (src >= 0) & (dst >= 0)
        a_l.append(src[m])
        b_l.append(dst[m])
        u = np.array([dj, di], float)
        u_l.append(np.repeat(u[None, :] / np.linalg.norm(u), m.sum(), axis=0))
    a, b, u = np.concatenate(a_l), np.concatenate(b_l), np.concatenate(u_l)
    live = (grid.kind[a] != ABSENT) & (grid.kind[b] != ABSENT)
    live &= ~((grid.kind[a] == STATION) & (grid.kind[b] == STATION))
    a, b, u = a[live], b[live], u[live]
    length = np.where(np.abs(u[:, 0] * u[:, 1]) > 0.1, grid.g * np.sqrt(2.0), grid.g)
    rr = grid.road[a] & grid.road[b]
    t = grid.tan[a]
    along = np.abs((u * t).sum(1))
    across = np.abs(u[:, 0] * t[:, 1] - u[:, 1] * t[:, 0])
    cap = np.where(rr, road_cap * along + cross_cap * across, bank)
    cls = np.where(rr, ROAD, OPEN)
    return Edges(a, b, length, cap, cls, u, np.full(len(a), -1))


def _cone(n: int, ea, eb, w, stations, zs, sign: int):
    """One sweep: ``(value, label)`` per node -- ``sign`` +1 the upper cone
    ``min_i (z_i + d)``, -1 the lower ``max_i (z_i - d)``."""
    if not len(stations):
        return np.full(n, np.inf * sign), np.full(n, -1), np.full(n, -9999)
    off = (zs - zs.min()) if sign > 0 else (zs.max() - zs)
    sup = n
    rows = np.concatenate([ea, eb, np.full(len(stations), sup)])
    cols = np.concatenate([eb, ea, stations])
    data = np.concatenate([w, w, off]) + 1e-9
    gph = coo_matrix((data, (rows, cols)), shape=(n + 1, n + 1)).tocsr()
    dist, pred = dijkstra(gph, directed=True, indices=sup, return_predecessors=True)
    dist, pred = dist[:n], pred[:n]
    lab = np.where(pred == sup, np.arange(n), pred)
    lab = np.where(pred < 0, -1, lab)
    for _ in range(64):
        nxt = np.where(lab >= 0, lab[np.maximum(lab, 0)], -1)
        if np.array_equal(nxt, lab):
            break
        lab = nxt
    val = (zs.min() + dist) if sign > 0 else (zs.max() - dist)
    return val, lab, np.where(pred == sup, -9999, pred)


def sweep(grid: Grid, ed: Edges, preds: list | None = None):
    """``(U, Lo, labU, labLo)`` over the present nodes; W and S edges carry
    no cap (left out of the graph).  ``preds`` receives the two
    shortest-path trees (predecessor arrays, -9999 at a root)."""
    n = len(grid.kind)
    hard = ((ed.cls == ROAD) | (ed.cls == OPEN)) & (grid.kind[ed.a] != ABSENT) \
        & (grid.kind[ed.b] != ABSENT)
    st = np.nonzero(grid.kind == STATION)[0]
    zs = grid.z[st]
    w = ed.cap[hard] * ed.length[hard]
    U, lu, pu = _cone(n, ed.a[hard], ed.b[hard], w, st, zs, +1)
    L, ll, pl = _cone(n, ed.a[hard], ed.b[hard], w, st, zs, -1)
    if preds is not None:
        preds[:] = [pu, pl]
    return U, L, lu, ll


@_dc.dataclass
class Record:
    """One resolution of the table: ``kind`` yield / standing / generated."""
    kind: str
    lat: float
    lon: float
    low: str
    high: str
    gap_m: float
    nodes: int
    wall_m: float = 0.0
    wall_h_sum: float = 0.0
    dropped: tuple = ()


def _components(grid: Grid, mask_nodes: np.ndarray):
    m = np.zeros((grid.ny, grid.nx), bool)
    m[grid.ij[mask_nodes, 0], grid.ij[mask_nodes, 1]] = True
    lab, k = ndimage.label(m, structure=np.ones((3, 3), int))
    node_lab = lab[grid.ij[:, 0], grid.ij[:, 1]]
    return node_lab, k


def _path(pred: np.ndarray, x: int) -> list:
    out = [x]
    for _ in range(100000):
        x = int(pred[x])
        if x < 0:
            break
        out.append(x)
    return out


def _zone(grid: Grid, nodes, cells: int) -> np.ndarray:
    m = np.zeros((grid.ny, grid.nx), bool)
    m[grid.ij[nodes, 0], grid.ij[nodes, 1]] = True
    m = ndimage.binary_dilation(m, structure=np.ones((3, 3), bool), iterations=cells)
    return m[grid.ij[:, 0], grid.ij[:, 1]]


def resolve(grid: Grid, ed: Edges, ll_of, max_pass: int = 20):
    """The conflict table (design 2.3), applied until the envelope holds:
    (2) YIELD -- a conflict touching a road corridor whose junior station
    is a kerb or a landing (rank >= 4): every such station of the conflict
    is withdrawn (an UNREACHED KERB); (3) GENERATED WALL -- a conflict with
    open ground: the O edges crossing the cap-geodesic bisector of its two
    stations inside it (off every road corridor) open (class W); else a
    STANDING CONFLICT: its R edges go soft (the road takes its least-squares
    best grade).  (1) AUTHORED WALL needs no row: a wall-capable ring is
    never a station (design 2.1).  ``ll_of(x, y) -> (lat, lon)``."""
    records: list[Record] = []
    history = []
    for npass in range(max_pass):
        preds: list = []
        U, L, lu, ll = sweep(grid, ed, preds)
        gap = L - U
        bad = np.nonzero((grid.kind == FREE) & (gap > CONFLICT_TOL_M))[0]
        history.append((npass, len(bad), float(gap[bad].max()) if len(bad) else 0.0))
        if not len(bad):
            return records, history, (U, L)
        comp, k = _components(grid, bad)
        for c in range(1, k + 1):
            nodes = np.nonzero(comp == c)[0]
            nodes = nodes[grid.kind[nodes] == FREE]
            if not len(nodes):
                continue
            worst = nodes[np.argmax(gap[nodes])]
            lo, hi = int(lu[worst]), int(ll[worst])
            if lo < 0 or hi < 0:
                continue
            lat, lon = ll_of(*grid.xy[worst])
            rec = dict(lat=round(float(lat), 7), lon=round(float(lon), 7),
                       low=f"{grid.src[lo]} r{grid.rank[lo]} {grid.z[lo]:.2f}",
                       high=f"{grid.src[hi]} r{grid.rank[hi]} {grid.z[hi]:.2f}",
                       gap_m=round(float(gap[worst]), 3), nodes=int(len(nodes)))
            # the binding path: the worst node's two tree paths to its stations
            path = np.array(_path(preds[0], int(worst)) + _path(preds[1], int(worst)))
            labs = np.unique(np.concatenate([lu[nodes], ll[nodes]]))
            labs = labs[labs >= 0]
            junior = labs[grid.rank[labs] >= RANK_LANDING]
            touches_road = bool(grid.road[nodes].any()) or bool(grid.road[labs].any())
            if len(junior) and touches_road:
                top = grid.rank[junior].max()
                drop = junior[grid.rank[junior] == top]
                grid.kind[drop] = ABSENT
                grid.z[drop] = np.nan
                records.append(Record("yield_kerb" if top == RANK_KERB else "yield_landing",
                                      **rec, dropped=tuple(int(d) for d in drop)))
                continue
            if _generated_wall(grid, ed, np.concatenate([nodes, path]), U, L, lu, ll,
                               len(records)):
                h = gap[nodes]
                records.append(Record("generated", **rec, wall_h_sum=round(float(h.max()), 3)))
                continue
            zone = _zone(grid, np.concatenate([nodes, path]), 1)
            sel = zone[ed.a] & zone[ed.b] & (ed.cls == ROAD)
            if not sel.any():
                sel = zone[ed.a] & zone[ed.b] & (ed.cls == OPEN)
            ed.cls[sel] = SOFT
            records.append(Record("standing", **rec))
    U, L, lu, ll = sweep(grid, ed)
    bad = np.nonzero((grid.kind == FREE) & ((L - U) > CONFLICT_TOL_M))[0]
    if len(bad):
        sel = (np.isin(ed.a, bad) | np.isin(ed.b, bad)) & ((ed.cls == ROAD) | (ed.cls == OPEN))
        ed.cls[sel] = SOFT
        history.append((max_pass, len(bad), float((L - U)[bad].max())))
        records.append(Record("unresolved_softened", 0.0, 0.0, "", "", float((L - U)[bad].max()),
                              int(len(bad))))
    return records, history, sweep(grid, ed)[:2]


def _generated_wall(grid: Grid, ed: Edges, nodes, U, L, lu, ll, owner: int) -> bool:
    """Open the O edges where the two stations' cap-geodesic distances
    cross, inside the conflict and its binding path dilated two cells, off
    every road corridor."""
    with np.errstate(invalid="ignore"):
        phi = (U - grid.z[np.maximum(lu, 0)]) - (grid.z[np.maximum(ll, 0)] - L)
    zone = _zone(grid, nodes, 2)
    sel = (ed.cls == OPEN) & zone[ed.a] & zone[ed.b] & ~grid.road[ed.a] & ~grid.road[ed.b]
    sel &= (phi[ed.a] * phi[ed.b] <= 0) & np.isfinite(phi[ed.a]) & np.isfinite(phi[ed.b])
    if not sel.any():
        return False
    ed.cls[sel] = WALL
    ed.owner[sel] = owner
    return True


def walls_after(grid: Grid, ed: Edges, h: np.ndarray, records: list) -> dict:
    """Each generated wall read on the solve: its length (cardinal W edges
    x pitch x pi/4, the mean crossings of a line), its largest jump and its
    height x length integral; filled into the records."""
    tot = {"walls": 0, "length_m": 0.0, "height_max_m": 0.0, "h_sum_m": 0.0,
           "h_x_len_m2": 0.0, "in_road_corridor_edges": 0}
    card = np.abs(ed.u).min(1) < 0.1
    jump = np.abs(h[ed.a] - h[ed.b])
    for k, r in enumerate(records):
        if r.kind != "generated":
            continue
        m = (ed.owner == k) & (ed.cls == WALL)
        mc = m & card
        r.wall_m = round(float(mc.sum() * grid.g * np.pi / 4.0), 1)
        hm = float(np.nanmax(jump[m])) if m.any() else 0.0
        hx = float(np.nansum(jump[mc]) * grid.g * np.pi / 4.0)
        r.wall_h_sum = round(hm, 3)
        tot["walls"] += 1
        tot["length_m"] += r.wall_m
        tot["height_max_m"] = max(tot["height_max_m"], hm)
        tot["h_sum_m"] += hm
        tot["h_x_len_m2"] += hx
    in_road = (ed.cls == WALL) & (grid.road[ed.a] | grid.road[ed.b])
    tot["in_road_corridor_edges"] = int(in_road.sum())
    return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in tot.items()}

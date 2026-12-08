"""CONNECTIVITY ON FULL GEOMETRY (owner RULINGS 2026-12-08n (1), with
12-08l, 12-07a (6); owner 2026-12-08T14:27Z "a GAP test with the 12-07a (6)
margin ... compare part bounding boxes padded by the margin, and only test
real geometry where padded boxes overlap. Thin/animated/line parts only
matter as bridges: their padded boxes suffice").

The footprint view (``footprint_view.view``) links the partition's PARTS:
components at least the thickness tall and not animated
(``pack_partition._build_member``).  The rest of each placement's file -- a
thin roof sheet, trim, a sign board's plate, an animated hangar body, a
below-grade piece -- is still the author's object, and a wall light or a
fascia joined to its building only through it is no separate object
(12-08n (1)).  Such a component is a BRIDGE: it links what it touches and
is no part (the seat surfaces stay the partition's parts).

THE TEST (one per pair, 12-07a (6)): the margin is ``[placement]
touch_gap_m``, or the wall value (``open_frame_seat.TOUCH_M``) when both
are SOLIDS (``free_line.FreeLaw``'s test: ``chain_min_height_m`` tall or
standing over ``elevated_base_m``; a line part never).  Two bridges touch
when their boxes, padded by the margin, overlap in plan and in height; a
bridge touches a part when their padded boxes overlap and the part's own
plan outline (``Part.rings``) lies within the margin of the bridge's box.
A bridge that is a GROUND SHEET (no solid, no taller than ``[placement]
isolated_sheet_max_aspect`` of its plan diagonal: paint, a kerb, an apron
decal) links nothing (12-02a (1)), as a free line links nothing (12-02a
(3)).  Heights are where X-Plane stands them (``P + y``,
``group_frame.pid_p``).

Groups two of whose parts a chain of bridges joins become one group (the
id: the lowest, as the view names them).  :func:`stamp` writes the joined
ids on the partition's view once (``FootprintView.bridged``), so the load
reading, the records, the rebake plan and the object stage name one set of
groups, and each joined group's lowest bridge (``bridge_low``: a group's
full-geometry bottom, 12-08n (1)).  A placement the partition does not
hold (stock library, several anchors) is read by :func:`supports`, never
here: it moves with nothing.

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t

import numpy as np

__all__ = ["stamp", "supports"]


@_dc.dataclass(frozen=True)
class _Box:
    """Component boxes in the frame: rows ``e0 n0 e1 n1 y0 y1`` (``y`` where
    X-Plane stands it), the part id (``-1``: a bridge), SOLID, and whether
    it links at all, and its placement."""

    b: np.ndarray
    pid: np.ndarray
    solid: np.ndarray
    node: np.ndarray
    #: each row's placement (its index in the plan's members walk)
    mem: np.ndarray = _dc.field(default_factory=lambda: np.zeros(0, np.int64))


def _law(law: _t.Any) -> tuple[float, float, float, float, float]:
    from .open_frame_seat import TOUCH_M
    st = law.tables.structures
    return (float(st.placement.touch_gap_m), float(TOUCH_M),
            float(st.placement.chain_min_height_m), float(st.rebake.elevated_base_m),
            float(st.placement.isolated_sheet_max_aspect))


def _comp_boxes(cache: _t.Any, path: str) -> "np.ndarray | None":
    """``(n, 6)`` authored ``x0 x1 y0 y1 z0 z1`` of the file's components,
    memoised on the cache (one O(vertices) pass per file)."""
    memo = cache.__dict__.setdefault("_full_link_boxes", {})
    if path not in memo:
        geom = cache.geometry(path)
        comps = cache.components(path) if geom is not None else []
        out = np.empty((len(comps), 6))
        for i, c in enumerate(comps):
            v = geom.vertices[np.unique(np.asarray(c.tris).reshape(-1))]
            out[i] = (v[:, 0].min(), v[:, 0].max(), v[:, 1].min(), v[:, 1].max(),
                      v[:, 2].min(), v[:, 2].max())
        memo[path] = out if len(comps) else None
    return memo[path]


def _placed(cb: np.ndarray, xy: _t.Any, heading: float, p0: float) -> np.ndarray:
    """Authored boxes ``cb`` placed at ``xy`` (heading, ``y = 0`` at ``p0``)
    as frame rows ``e0 n0 e1 n1 y0 y1`` (the rotated box's own box)."""
    from ..geom.place_matrix import place
    xs = cb[:, [0, 1, 1, 0]]
    zs = cb[:, [4, 4, 5, 5]]
    e, n = place(xy, heading, xs, zs)
    return np.column_stack((e.min(1), n.min(1), e.max(1), n.max(1),
                            p0 + cb[:, 2], p0 + cb[:, 3]))


def _flags(cb: np.ndarray, zy: float, lv: tuple) -> tuple[np.ndarray, np.ndarray]:
    """``(solid, node)`` of a file's components as BRIDGES (module doc),
    read on the authored boxes alone (any heading gives one answer)."""
    _gap, _wall, tall, raised, sheet = lv
    h = cb[:, 3] - cb[:, 2]
    sol = (h >= tall) | (cb[:, 2] - zy > raised)
    return sol, sol | (h > sheet * np.hypot(cb[:, 1] - cb[:, 0], cb[:, 5] - cb[:, 4]))


def _boxes(airport: _t.Any, law: _t.Any, cache: _t.Any) -> tuple[_Box, list]:
    """Every component of every plan member (module doc), parts and
    bridges, and the members ``(path, kept comps, zero_y, first row)`` (a
    member's rows are its file's components, in order)."""
    from ..geom.place_matrix import anchor_at
    from .group_frame import pid_p
    lv = _law(law)
    part = airport.partition
    fv = part.footprint
    kind = dict(zip(fv.pids.tolist(), fv.kind.tolist(), strict=True))
    gid = dict(zip(fv.pids.tolist(), fv.gids.tolist(), strict=True))
    p_of, _u = pid_p(airport)
    enter = airport.frame.entry()
    rows, pids, solid, node, mem, mems = [], [], [], [], [], []
    for u in part.units:
        for m in u.members:
            if not m.parts or m.origin is None or m.parts[0].pid not in gid:
                continue                   # no parts, or the view's GROUND class
            cb = _comp_boxes(cache, m.authored_path)
            if cb is None:
                continue
            zy = float(getattr(m, "zero_y", 0.0) or 0.0)
            p0 = float(p_of.get(int(m.parts[0].pid), 0.0)) - zy
            kept = {int(p.comp): p for p in m.parts}
            mems.append((m.authored_path, tuple(sorted(kept)), zy, len(pids)))
            rows.append(_placed(cb, anchor_at(enter, float(m.origin[0]), float(m.origin[1])),
                                m.heading_deg, p0))
            sol, nd = _flags(cb, zy, lv)
            for i, p in kept.items():
                if 0 <= i < len(cb):       # the view's own class (SOLID 0, THIN 1)
                    q = int(p.pid)
                    k = kind.get(q, 2)
                    sol[i] = k == 0 and not getattr(p, "line", False)
                    nd[i] = k in (0, 1) and gid.get(q, -1) >= 0
            q = np.full(len(cb), -1, np.int64)
            for i, p in kept.items():
                if 0 <= i < len(cb):
                    q[i] = int(p.pid)
            pids.extend(q.tolist())
            solid.append(sol)
            node.append(nd)
            mem.extend([len(mems) - 1] * len(cb))
    cat = (lambda a, t: np.concatenate(a).astype(t) if a else np.zeros(0, t))
    return _Box(np.vstack(rows) if rows else np.zeros((0, 6)), np.asarray(pids, np.int64),
               cat(solid, bool), cat(node, bool), np.asarray(mem, np.int64)), mems


def _near(b: np.ndarray, qi: np.ndarray, ti: np.ndarray, pad: float) -> tuple:
    """Rows ``(i, j)`` of ``qi`` x ``ti`` whose plan boxes (``b`` rows
    ``e0 n0 e1 n1``), each grown by ``pad``, meet."""
    import shapely
    if not len(qi) or not len(ti):
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    g = (lambda x: shapely.box(b[x, 0] - pad, b[x, 1] - pad, b[x, 2] + pad, b[x, 3] + pad))
    i, j = shapely.STRtree(g(ti)).query(g(qi))
    return qi[i], ti[j]


def _within(b: np.ndarray, i: np.ndarray, j: np.ndarray, lim: "np.ndarray | float",
            cols: tuple = (0, 1, 2, 3, 4, 5)) -> np.ndarray:
    """The pairs whose boxes lie within ``lim`` in plan and in height."""
    e0, n0, e1, n1, y0, y1 = cols
    de = np.maximum(b[i, e0] - b[j, e1], b[j, e0] - b[i, e1])
    dn = np.maximum(b[i, n0] - b[j, n1], b[j, n0] - b[i, n1])
    dy = np.maximum(b[i, y0] - b[j, y1], b[j, y0] - b[i, y1])
    return (de <= lim) & (dn <= lim) & (dy <= lim)


def _pairs(b: np.ndarray, solid: np.ndarray, qi: np.ndarray, ti: np.ndarray,
           lv: tuple, cols: tuple = (0, 1, 2, 3, 4, 5)) -> np.ndarray:
    """``(k, 2)`` pairs of ``qi`` x ``ti`` within the margin (module doc):
    the gap everywhere, the wall value between two solids -- two queries,
    so a dense cloud of small non-solids is searched at the small margin."""
    gap, wall = lv[0], lv[1]
    pb = b[:, [cols[0], cols[1], cols[2], cols[3]]]
    out = []
    for q, t, lim in ((qi, ti, gap), (qi[solid[qi]], ti[solid[ti]], wall)):
        i, j = _near(pb, q, t, lim / 2.0)
        k = (i != j) & _within(b, i, j, lim, cols)
        out.append(np.column_stack((i[k], j[k])))
    return np.vstack(out)


def _file_links(cache: _t.Any, path: str, kept: tuple, zy: float, lv: tuple) -> np.ndarray:
    """``(k, 2)`` component pairs of one file's BRIDGES that one chain of
    links joins (a spanning set; module doc's test on the authored boxes),
    memoised per file: a plant's ten thousand leaves are searched once."""
    from .footprint_view import _components
    memo = cache.__dict__.setdefault("_full_link_intra", {})
    key = (path, kept, round(zy, 4))
    if key not in memo:
        cb = _comp_boxes(cache, path)
        sol, nd = _flags(cb, zy, lv)
        nd[[k for k in kept if 0 <= k < len(cb)]] = False
        idx = np.nonzero(nd)[0]
        n = len(cb)
        root = np.arange(n)
        # plan x/z, height y (authored)
        cols = (0, 4, 1, 5, 2, 3)
        for s in range(0, len(idx), 2048):
            p = _pairs(cb, sol, idx[s:s + 2048], idx, lv, cols)
            p = p[root[p[:, 0]] != root[p[:, 1]]]
            if len(p):
                mv = np.nonzero(root != np.arange(n))[0]
                root = _components(n, np.vstack((p, np.column_stack((mv, root[mv])))))
        mv = np.nonzero(root != np.arange(n))[0]
        memo[key] = np.column_stack((mv, root[mv]))
    return memo[key]


def _ring_shapes(airport: _t.Any, pids: _t.Iterable[int]) -> dict[int, _t.Any]:
    """``pid -> plan outline`` (frame metres) of the parts ``pids``, their
    rings projected in one batch."""
    import shapely
    want = set(int(q) for q in pids)
    rings, owner = [], []
    for u in airport.partition.units:
        for m in u.members:
            for p in m.parts:
                if int(p.pid) in want:
                    for r in getattr(p, "rings", ()) or ():
                        if len(r) >= 3:
                            rings.append(np.asarray(r, float))
                            owner.append(int(p.pid))
    if not rings:
        return {}
    ll = np.concatenate(rings)
    if getattr(airport.frame, "crs", None):
        from .unit_perimeter import projector
        x, y = projector(airport.frame)[0](ll[:, 1], ll[:, 0])
    else:
        enter = airport.frame.entry()
        x, y = np.array([enter(lo, la) for la, lo in ll], float).T
    lens = np.fromiter((len(r) for r in rings), np.int64, count=len(rings))
    polys = shapely.polygons(shapely.linearrings(
        np.column_stack((x, y)), indices=np.repeat(np.arange(len(rings)), lens)))
    bad = ~shapely.is_valid(polys)
    if bad.any():
        polys[bad] = shapely.buffer(polys[bad], 0.0)
    by: dict[int, list] = {}
    for g, q in zip(polys, owner, strict=True):
        by.setdefault(q, []).append(g)
    return {q: gs[0] if len(gs) == 1 else shapely.union_all(gs) for q, gs in by.items()}


def _joined(airport: _t.Any, law: _t.Any, cache: _t.Any) -> tuple[dict[int, int], dict]:
    """``(old gid -> joined gid, stats)``: the view's groups a chain of
    bridges joins (module doc); unchanged groups are left out of the map.
    ``stats`` carries the counts, ``seconds``, and for the census the
    boxes (``box``, :class:`_Box`) and the links found (``pairs``, rows of
    box indices).  Three searches, none over a pair twice: each PART
    against every bridge; each placement's own bridges (:func:`_file_links`,
    once per file); and the bridges of two placements whose bridges' boxes
    meet."""
    import time

    import shapely

    from .footprint_view import _components
    t0 = time.perf_counter()
    lv = _law(law)
    gap, wall = lv[0], lv[1]
    fv = airport.partition.footprint
    gid = dict(zip(fv.pids.tolist(), fv.gids.tolist(), strict=True))
    bx, mems = _boxes(airport, law, cache)
    n = len(bx.pid)
    bridge = bx.pid < 0
    stats: dict = {"bridges": int((bridge & bx.node).sum()), "parts": int((~bridge).sum()),
                   "links": 0, "joined_groups": 0, "box": bx,
                   "pairs": np.zeros((0, 2), np.int64)}
    lb = np.nonzero(bridge & bx.node)[0]
    lp = np.nonzero(~bridge & bx.node)[0]
    if not len(lb):
        stats["seconds"] = round(time.perf_counter() - t0, 2)
        return {}, stats
    # (1) each part against every bridge: a part is read by its own
    # outline where the padded boxes meet
    pp = _pairs(bx.b, bx.solid, lp, lb, lv)
    if len(pp):
        i, j = pp[:, 0], pp[:, 1]
        lim = np.where(bx.solid[i] & bx.solid[j], wall, gap)
        shapes = _ring_shapes(airport, sorted(set(bx.pid[i].tolist())))
        has = np.fromiter((int(q) in shapes for q in bx.pid[i]), bool, count=len(i))
        ok = ~has
        t = np.nonzero(has)[0]
        if len(t):
            geo = np.empty(len(t), dtype=object)
            geo[:] = [shapes[int(q)] for q in bx.pid[i[t]]]
            o = bx.b[j[t]]
            ok[t] = shapely.distance(geo, shapely.box(o[:, 0], o[:, 1], o[:, 2], o[:, 3])) <= lim[t]
        pp = pp[ok]
    # (2) each placement's own bridges, once per file
    own = [_file_links(cache, path, kept, zy, lv) + at for path, kept, zy, at in mems]
    own = np.vstack(own) if own else np.zeros((0, 2), np.int64)
    # (3) the bridges of two placements whose bridges' boxes meet
    mb = bx.mem[lb]
    order = np.argsort(mb, kind="stable")
    lb_s, mb_s = lb[order], mb[order]
    cut = np.searchsorted(mb_s, np.arange(len(mems) + 1))
    has_b = np.nonzero(np.diff(cut) > 0)[0]
    env = np.array([[bx.b[lb_s[cut[m]:cut[m + 1]], 0].min(), bx.b[lb_s[cut[m]:cut[m + 1]], 1].min(),
                     bx.b[lb_s[cut[m]:cut[m + 1]], 2].max(), bx.b[lb_s[cut[m]:cut[m + 1]], 3].max()]
                    for m in has_b]).reshape(-1, 4)
    ma, mc = _near(env, np.arange(len(has_b)), np.arange(len(has_b)), wall / 2.0)
    k = ma < mc
    cross = []
    for a, c in zip(has_b[ma[k]].tolist(), has_b[mc[k]].tolist(), strict=True):
        ra, rc = lb_s[cut[a]:cut[a + 1]], lb_s[cut[c]:cut[c + 1]]
        ea, ec = env[np.searchsorted(has_b, a)], env[np.searchsorted(has_b, c)]
        sa = ra[(bx.b[ra, 2] >= ec[0] - wall) & (bx.b[ra, 0] <= ec[2] + wall)
                & (bx.b[ra, 3] >= ec[1] - wall) & (bx.b[ra, 1] <= ec[3] + wall)]
        sc = rc[(bx.b[rc, 2] >= ea[0] - wall) & (bx.b[rc, 0] <= ea[2] + wall)
                & (bx.b[rc, 3] >= ea[1] - wall) & (bx.b[rc, 1] <= ea[3] + wall)]
        if len(sa) and len(sc):
            cross.append(_pairs(bx.b, bx.solid, sa, sc, lv))
    cross = np.vstack(cross) if cross else np.zeros((0, 2), np.int64)
    pairs = np.vstack((pp, own, cross)).astype(np.int64)
    i, j = pairs[:, 0], pairs[:, 1]
    stats["links"] = int(len(pp) + len(cross))
    stats["pairs"] = pairs
    # nodes: one per group, then the bridges
    gids = sorted({gid[int(q)] for q in bx.pid[~bridge] if gid.get(int(q), -1) >= 0})
    at = {g: x for x, g in enumerate(gids)}
    node_of = np.full(n, -1, np.int64)
    for x in np.nonzero(~bridge)[0]:
        g = gid.get(int(bx.pid[x]), -1)
        node_of[x] = at[g] if g >= 0 else -1
    nb = np.nonzero(bridge)[0]
    node_of[nb] = len(gids) + np.arange(len(nb))
    a, c = node_of[i], node_of[j]
    k = (a >= 0) & (c >= 0)
    root = _components(len(gids) + len(nb), np.column_stack((a[k], c[k])))
    out: dict[int, int] = {}
    first: dict[int, int] = {}
    for x, g in enumerate(gids):
        first.setdefault(int(root[x]), g)
    for x, g in enumerate(gids):
        to = first[int(root[x])]
        if to != g:
            out[g] = to
    # each joined group's LOWEST BRIDGE (where X-Plane stands it): its full
    # geometry's bottom may be a bridge's (a sign's post, a hangar's body)
    low: dict[int, float] = {}
    for x, at_b in enumerate(nb.tolist()):
        g = first.get(int(root[len(gids) + x]))
        if g is not None:
            y = float(bx.b[at_b, 4])
            low[g] = min(low.get(g, y), y)
    stats["bridge_low"] = low
    stats["joined_groups"] = len(out)
    stats["seconds"] = round(time.perf_counter() - t0, 2)
    return out, stats


def stamp(airport: _t.Any, law: _t.Any, cache: _t.Any) -> tuple[_t.Any, dict]:
    """``(partition, stats)``: the partition with its view's groups joined
    on full geometry (:func:`_joined`), once (``FootprintView.bridged``)."""
    part = getattr(airport, "partition", None)
    fv = getattr(part, "footprint", None)
    if fv is None or getattr(fv, "bridged", False):
        return part, {}
    got, stats = _joined(airport, law, cache)
    low = stats.get("bridge_low", {})
    stats = {k: v for k, v in stats.items() if k not in ("box", "pairs", "bridge_low")}
    gids = fv.gids.copy()
    if got:
        gids = np.fromiter((got.get(int(g), int(g)) for g in gids.tolist()),
                           dtype=gids.dtype, count=len(gids))
    return _dc.replace(part, footprint=_dc.replace(
        fv, gids=gids, bridged=True,
        bridge_low=tuple(sorted((int(g), round(y, 3)) for g, y in low.items())))), stats


def supports(airport: _t.Any, cache: _t.Any, law: _t.Any,
             shapes: _t.Mapping[int, tuple]) -> dict[int, tuple]:
    """``gid -> ((lat, lon, ground, file), ...)``: for each group of ``shapes``
    (``gid -> (plan box e0 n0 e1 n1, y0, y1)``, ``y`` where X-Plane stands
    it) the placements outside the plan it touches (module doc's gap test
    on padded boxes) -- each one's anchor and the ground X-Plane stands it
    on there (the DEM at its anchor).  Such a placement moves with nothing;
    a piece it holds keeps its authored relation to it (12-08n (2))."""
    import shapely
    gap, wall, *_r = _law(law)
    planned = {str(m.id) for u in airport.partition.units for m in u.members}
    objs = [o for o in getattr(airport, "dsf_objects", ()) or ()
            if str(o.id) not in planned
            and str(getattr(o, "resolved_path", "") or "").endswith(".obj")]
    if not objs or not shapes:
        return {}
    pts = shapely.points([(float(o.xy[0]), float(o.xy[1])) for o in objs])
    tree = shapely.STRtree(pts)
    to_ll = airport.frame.transformers()[1]
    out: dict[int, tuple] = {}
    for g, (pb, y0, y1) in shapes.items():
        reach = 200.0
        hits = []
        for k in tree.query(shapely.box(pb[0] - reach, pb[1] - reach, pb[2] + reach,
                                        pb[3] + reach)):
            o = objs[int(k)]
            cb = _comp_boxes(cache, o.resolved_path)
            if cb is None:
                continue
            z = _dem(airport, o.xy)
            if z is None:
                continue
            msl = str(getattr(o, "kind", "")) == "OBJECT_MSL"
            p0 = float(getattr(o, "y_offset_m", 0.0) or 0.0) + (0.0 if msl else z)
            b = _placed(cb, o.xy, o.heading_deg, p0)
            tall = (cb[:, 3] - cb[:, 2]) >= _law(law)[2]
            lim = np.where(tall, wall, gap)
            de = np.maximum(b[:, 0] - pb[2], pb[0] - b[:, 2])
            dn = np.maximum(b[:, 1] - pb[3], pb[1] - b[:, 3])
            dy = np.maximum(b[:, 4] - y1, y0 - b[:, 5])
            if ((de <= lim) & (dn <= lim) & (dy <= lim)).any():
                la, lo = to_ll(float(o.xy[0]), float(o.xy[1]))
                hits.append((round(la, 7), round(lo, 7), round(z, 3),
                             str(o.resolved_path).rsplit("/", 1)[-1]))
        if hits:
            out[g] = tuple(hits)
    return out


def _dem(airport: _t.Any, xy: _t.Any) -> "float | None":
    try:
        z = airport.dem.z(float(xy[0]), float(xy[1]))
    except Exception:
        return None
    return None if z is None or not math.isfinite(float(z)) else float(z)

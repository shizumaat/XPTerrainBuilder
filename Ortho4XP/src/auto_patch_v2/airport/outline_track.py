"""A TRACK TIES NO GROUPS TOGETHER (owner 2026-12-19T03:17:41Z: "the rail we
were already treating as a rail and keeping together ... so we should know
not to let it tie objects together"; RULINGS 2026-12-14d "the deck/track
between stations is a link that never joins two groups; a platform rides its
station", 2026-12-18b (3)).

Drawn from above with everything else, a people mover's track welds its
stations and every bridge and road it passes over into one outline; the cut
after the fact (``outline_links``) finds only a link between two buildings,
so a bridge UNDER the track stayed in the terminal's group (KPHX's taxiway
bridge east of Terminal 4).  So a track is left out when the groups are drawn
(``outline_groups._drawn``) and placed afterwards.

WHICH BODIES (:func:`track_nodes`, geometry only, no name and no flag):

* a GIRDER: a body with a long plan (``deck_profile.long_plan``), nowhere
  wider than a link (``[outline_groups] link_half_width_m``), on a line of
  piers (``pier_line.on_piers``, whole or along a run: ``outline_links``'
  own reading) -- its supports the bodies at its anchor standing IN its
  plan (the buildings it abuts are no piers) and reaching more than a storey
  under it -- and no closed passage (``[outline_groups] passage_h_m``: a
  corridor's floor, wall or roof);
* what goes with it: the bodies whose plan lies in the girders'
  (``outline_groups.CROSSING_SHARE``) and that are of the same placement, or
  at the same anchor and top out within a storey of the girder's underside
  (one model is often exported as a file per texture): piers, crossheads,
  rails.  What merely stands under it is not.

WHERE IT GOES (:func:`settle`), per LINE (the track bodies of one anchor that
meet):

* a group REACHES the line where its bodies top out within a storey of the
  girder's underside, over a stretch longer than half the track's width (a
  lamp post is no station); heights are absolute (each anchor's ground, or
  the row's MSL).  A bridge the line passes over with clearance does not;
* a line that does not STAND over our ground (more than half its plan topping
  out over a storey, ``outline_links``) is a trench's or a track at grade:
  drawn with the rest (RULINGS 2026-12-14c: pits and tunnels stay with their
  group);
* a line with no FREE RUN longer than ``link_min_gap_m`` between the groups
  reaching it (a canopy, a trim strip, a short corridor) is no track: it
  joins every group it meets, as if drawn with the rest;
* any other line is a group of its own, and the groups that reach it where
  it stands over a storey over our ground are its STATIONS (never a bridge it
  runs down under, nor the walls of the trench it runs in).  With no station
  it keeps the line it was authored on -- and is an ordinary group, drawn, if
  it passes over and carries no building-sized group either
  (``link_core_min_m2``: a canopy, a shelter, a carport on posts).  A body of the line (never a
  girder) standing at a station rides that station's group, and
  ``split_links`` names the stations as the ends of the line's guideway
  verdict (``deck_profile`` tilts it between them).
  A group at the line's own anchor that reaches it is the line's when it
  stands under it or is smaller than a building (its piers), or when no body
  of it comes within a storey of the ground (a platform the line carries:
  RULINGS 2026-12-17a AMENDED (7), a piece of the line);
* a station two or more runs of track meet (two lines, or one that runs on
  past it both ways) that is itself a long body on a line of
  piers, however wide, is a LINE NODE (RULINGS 2026-12-17a AMENDED (7);
  ``outline_links`` rule I): a piece of the line, level at its authored zero.

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import numpy as np
from scipy.spatial import cKDTree

from .outline_decks import (
    Draw,
    _around,
    _body_cells,
    _key,
    _pieces,
    _rc,
    _table,
    by_node,
    samples_of,
)

__all__ = ["World", "track_nodes", "settle"]


@_dc.dataclass(frozen=True)
class World:
    """What every line is read against: the groups drawn and the bodies that
    draw them (node mask: no track, no wall), each placement's zero
    (absolute), ``ground(east, north)``, the link rules and the plan share
    that lies in another's plan."""

    draw: Draw
    body: np.ndarray
    zero: np.ndarray
    ground: _t.Callable[[np.ndarray, np.ndarray], np.ndarray]
    r: _t.Any
    share: float


def _anchors(nd: _t.Any) -> np.ndarray:
    """Per placement the index of its anchor (one point, one index)."""
    xy = np.round(np.asarray(nd.rows.xy, dtype=float).reshape(-1, 2), 2)
    return np.unique(xy, axis=0, return_inverse=True)[1].ravel()


def _edge(nd: _t.Any, tris: np.ndarray, grid: _t.Any, r0: int, c0: int,
          shape: tuple[int, int], top: bool = False) -> np.ndarray:
    """The lowest (``top``: highest) ``y`` over the anchor of the triangles
    ``tris`` on the box of link-grid cells at ``(r0, c0)``; ``inf``
    (``-inf``) where none."""
    out = np.full(shape, -np.inf if top else np.inf)
    k, i = samples_of(nd.tri[tris], grid)
    r, c = _rc(k)
    r, c = r - r0, c - c0
    ok = (r >= 0) & (r < shape[0]) & (c >= 0) & (c < shape[1])
    (np.maximum if top else np.minimum).at(out, (r[ok], c[ok]),
                                           nd.tri_y[tris[i[ok]], int(top)])
    return out


def _inside(tab: tuple, keys: np.ndarray) -> float:
    """The share of the cells ``keys`` on or beside the plan ``tab``."""
    return float((_around(tab, keys) > 0).any(axis=1).mean()) if len(keys) else 0.0


def _is_girder(nd: _t.Any, j: int, of: _t.Callable, mates: np.ndarray, grid: _t.Any,
               r: _t.Any, share: float, seen: dict[int, np.ndarray], wide: bool = False) -> bool:
    """Is the body ``j`` a track's girder (module doc; ``wide``: however
    wide, or roofed, a line node's)?  ``mates``: the other bodies at its anchor;
    ``seen``: the bodies' cells read so far (node -> keys, filled here)."""
    from scipy import ndimage as ndi

    from .deck_profile import long_plan
    from .outline_links import _guideway, _runs
    tris = of(j)
    if not long_plan(nd.tri[tris].reshape(-1, 2)):
        return False
    keys = np.unique(samples_of(nd.tri[tris], grid)[0])
    rr, cc = _rc(keys)
    r0, c0 = int(rr.min()) - 1, int(cc.min()) - 1
    shape = (int(rr.max()) - r0 + 2, int(cc.max()) - c0 + 2)
    low = _edge(nd, tris, grid, r0, c0, shape)
    m = np.isfinite(low)
    if not wide and float(ndi.distance_transform_edt(m).max()) > r.half_w + 1.0:
        return False
    b, reach = nd.box, 2.0 * grid.step
    mates = mates[(b[mates, :2] >= b[j, :2] - reach).all(1)
                  & (b[mates, 2:] <= b[j, 2:] + reach).all(1)]
    every = np.concatenate([tris, *(of(i) for i in mates.tolist())])
    mates = mates[nd.bottom[mates] < nd.tri_y[tris, 0].max() - r.storey_m]
    tab = _table(keys, np.ones(len(keys), np.int64))
    seen.update(_body_cells(nd, [i for i in mates.tolist() if i not in seen], grid, of))
    mates = mates[[i in seen for i in mates.tolist()]] if len(mates) else mates
    if not len(mates):
        return False
    at = np.repeat(np.arange(len(mates)), [len(seen[i]) for i in mates.tolist()])
    hit = (_around(tab, np.concatenate([seen[i] for i in mates.tolist()])) > 0).any(axis=1)
    piers = mates[np.bincount(at, hit) >= share * np.bincount(at)].tolist()
    if not piers:
        return False
    sup = m & (_edge(nd, np.concatenate([of(i) for i in piers]), grid, r0, c0, shape)
               < low - r.storey_m)
    lab, n = ndi.label(sup, np.ones((3, 3)))
    held = ndi.binary_fill_holes(sup) & m
    body, open_ = int(m.sum()), m & ~held
    col = (body, 1.0, float(held.sum()) / body, int(n), 0.0, _runs(m, m, held, lab, n, r))
    if not _guideway(col, r):
        return False
    if wide:                                             # a platform may be roofed
        return True
    tall = open_ & (_edge(nd, every, grid, r0, c0, shape, True) - low >= r.passage_m)
    return _guideway((*col, float(tall.sum()) / max(1, int(open_.sum()))), r)


def track_nodes(nd: _t.Any, grid: _t.Any, r: _t.Any, share: float
                ) -> tuple[np.ndarray, np.ndarray]:
    """``(track, girder)`` per node of ``nd`` (module doc); ``r``:
    ``outline_links.link_rules``; ``share``: the plan share that lies in
    the girders'."""
    n = len(nd.place)
    girder = np.zeros(n, bool)
    if not n or len(nd.tri_y) != len(nd.tri):
        return girder, girder.copy()
    b = nd.box
    ext = np.hypot(b[:, 2] - b[:, 0], b[:, 3] - b[:, 1])
    of, seen = by_node(nd), {}
    anchor = _anchors(nd)[nd.place]
    for j in np.flatnonzero(ext > r.min_gap * r.grid_m).tolist():
        mates = np.flatnonzero(anchor == anchor[j])
        girder[j] = _is_girder(nd, j, of, mates[mates != j], grid, r, share, seen)
    track = girder.copy()
    if not track.any():
        return track, girder
    top = np.full(n, -np.inf)
    np.maximum.at(top, nd.owner, nd.tri_y[:, 1])
    reach = 2.0 * grid.step
    for a in np.unique(anchor[girder]).tolist():
        gs = np.flatnonzero(girder & (anchor == a))
        cells = _body_cells(nd, gs.tolist(), grid, of)
        keys = np.unique(np.concatenate(list(cells.values())))
        under = _under(nd, gs.tolist(), of, np.zeros(len(nd.rows.xy)), keys, grid)
        tab = _table(keys, np.arange(1, len(keys) + 1))
        near = np.zeros(n, bool)
        for g in gs.tolist():
            near |= (b[:, :2] >= b[g, :2] - reach).all(1) & (b[:, 2:] <= b[g, 2:] + reach).all(1)
        mine = np.flatnonzero((near | np.isin(nd.place, nd.place[gs])) & (anchor == a) & ~girder)
        seen.update(_body_cells(nd, [i for i in mine.tolist() if i not in seen], grid, of))
        for i in (i for i in mine.tolist() if i in seen):
            at = _around(tab, seen[i])
            if (at > 0).any(axis=1).mean() < share:
                continue
            track[i] = (nd.place[i] in nd.place[gs]
                        or top[i] >= under[at[at > 0] - 1].min() - r.storey_m)
    return track, girder


def _tops(nd: _t.Any, body: np.ndarray, keys: np.ndarray, zero: np.ndarray, grid: _t.Any
          ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(cell, top, node)``, sorted by cell: where the bodies ``body`` (node
    mask) stand on or beside the cells ``keys``, and how high (absolute)."""
    from .outline_decks import _OFFS
    from .outline_support import _near
    rr, cc = _rc(np.unique(np.concatenate([keys + o for o in _OFFS])))
    ts = np.flatnonzero(body[nd.owner])
    ts = ts[_near(nd.tri[ts], grid, rr, cc)]
    k, i = samples_of(nd.tri[ts], grid)
    on = np.isin(k, _key(rr, cc))
    k, ts = k[on], ts[i[on]]
    o = np.argsort(k, kind="stable")
    own = nd.owner[ts[o]]
    return k[o], nd.tri_y[ts[o], 1] + zero[nd.place[own]], own


def _reaching(tops: tuple, lab: np.ndarray, keys: np.ndarray, under: np.ndarray, r: _t.Any
              ) -> tuple[np.ndarray, np.ndarray]:
    """``(line cells, groups)``: where the bodies of ``tops``
    (:func:`_tops`; ``lab`` node -> group) on or beside the line's cells
    ``keys`` top out within a storey of the girder's underside ``under``
    (absolute)."""
    from .outline_decks import _OFFS
    cell, top, own = tops
    many = int(lab.max()) + 1
    got = [np.zeros(0, np.int64)]                        # line cell and group, one key
    for o in _OFFS:
        a = np.searchsorted(cell, keys + o)
        n = np.searchsorted(cell, keys + o, side="right") - a
        c = np.repeat(np.arange(len(keys)), n)
        i = np.arange(len(c)) + np.repeat(a - np.cumsum(n) + n, n)
        ok = (lab[own[i]] > 0) & (top[i] >= under[c] - r.storey_m)
        got.append(np.unique(c[ok] * many + lab[own[i[ok]]]))
    return np.divmod(np.unique(np.concatenate(got)), many)


def _stretches(keys: np.ndarray, at: np.ndarray, who: np.ndarray, over: float
               ) -> list[tuple[int, np.ndarray]]:
    """``[(group, line cells)]``: each connected stretch of one group's
    contact longer than ``over`` cells."""
    from .deck_profile import plan_extent
    out = []
    for g in np.unique(who).tolist():
        mine = at[who == g]
        for piece in _pieces({int(i): keys[i:i + 1] for i in mine.tolist()}):
            if plan_extent(np.column_stack(_rc(keys[piece])).astype(float))[0] > over:
                out.append((int(g), np.asarray(sorted(piece), np.int64)))
    return out


def _free_run(keys: np.ndarray, held: np.ndarray, r: _t.Any) -> bool:
    """Has the line a run longer than ``link_min_gap_m`` farther than a
    link's width from every held cell (``held``: indices into ``keys``)?"""
    from scipy import ndimage as ndi

    from .deck_profile import plan_extent
    rr, cc = _rc(keys)
    img = np.zeros((int(rr.max() - rr.min()) + 3, int(cc.max() - cc.min()) + 3), bool)
    at = (rr - rr.min() + 1, cc - cc.min() + 1)
    img[at] = True
    if len(held):
        far = np.ones(img.shape, bool)
        far[at[0][held], at[1][held]] = False
        img &= ndi.distance_transform_edt(far) > 2.0 * r.half_w
    lab, _n = ndi.label(img, np.ones((3, 3)))
    return any(plan_extent(np.column_stack(np.nonzero(lab[sl] == k)).astype(float))[0] > r.min_gap
               for k, sl in enumerate(ndi.find_objects(lab), start=1) if sl is not None)


def _under(nd: _t.Any, js: _t.Iterable[int], of: _t.Callable, zero: np.ndarray,
           keys: np.ndarray, grid: _t.Any) -> np.ndarray:
    """Per cell of ``keys`` (sorted) the girders' lowest surface (absolute);
    a cell no girder covers takes its nearest covered cell's."""
    out = np.full(len(keys), np.inf)
    for j in js:
        t = of(j)
        k, i = samples_of(nd.tri[t], grid)
        np.minimum.at(out, np.searchsorted(keys, k), nd.tri_y[t[i], 0] + zero[nd.place[j]])
    miss = ~np.isfinite(out)
    if miss.any() and not miss.all():
        rc = np.column_stack(_rc(keys)).astype(float)
        out[miss] = out[~miss][cKDTree(rc[~miss]).query(rc[miss])[1]]
    return out


def _supports(draw: Draw, keys: np.ndarray, got: _t.Iterable[int], share: float, small: float,
              own: _t.Callable[[int], bool], hung: _t.Callable[[int], bool]) -> set[int]:
    """The groups of ``got`` that are the line's anchor's own (``own``) and
    stand under it (``share`` of their cells in its plan), cover fewer than
    ``small`` cells or stand on nothing else (``hung``)."""
    out = set()
    fin = np.asarray([draw.uf.find(f) for f in draw.fin])
    lab = fin[draw.lab]
    tab = _table(keys, np.ones(len(keys), np.int64))
    for g in got:
        m = lab == g
        if own(g) and (m.sum() < small or hung(g)
                       or _inside(tab, _key(draw.rows[m], draw.cols[m])) >= share):
            out.add(int(g))
    return out


def _stands(nd: _t.Any, js: _t.Sequence[int], of: _t.Callable, w: World) -> bool:
    """Do the girders ``js`` top out over a storey over our ground, over more
    than half their plan (module doc)?  Read on the pack's level grid."""
    t = np.concatenate([of(j) for j in js])
    k, i = samples_of(nd.tri[t], w.draw.grid)
    top = nd.tri_y[t[i], 1] + w.zero[nd.place[nd.owner[t[i]]]]
    r, c = _rc(k)
    u, inv = np.unique(_key(r // w.r.level_step, c // w.r.level_step), return_inverse=True)
    high = np.full(len(u), -np.inf)
    np.maximum.at(high, inv.ravel(), top)
    r, c = _rc(u)
    step = w.draw.grid.step * w.r.level_step
    with np.errstate(invalid="ignore"):
        return float((high - w.ground(*w.draw.grid.centre(r, c, step)) > w.r.storey_m).mean()) > 0.5


def settle(nd: _t.Any, track: np.ndarray, girder: np.ndarray, first: int, w: World
           ) -> tuple[dict[int, list[tuple[int, int, int, int]]], set[int]]:
    """The track groups of ``w.draw`` (raw labels ``>= first``) placed (module
    doc); returns ``(line label -> [(station label, link-grid row, col, ways
    the line runs on from it)], line nodes' labels)``, the stations in the
    order they stand along the line."""
    of, anchor, draw = by_node(nd), _anchors(nd), w.draw
    out: dict[int, list[tuple[int, int, int, int]]] = {}
    if not track.any():
        return out, set()
    every = _body_cells(nd, np.flatnonzero(track).tolist(), draw.grid, of)
    tops = _tops(nd, w.body, np.unique(np.concatenate(list(every.values()))), w.zero, draw.grid)
    back = np.zeros(len(nd.place), bool)                 # no track after all
    for lb in range(first, len(draw.fin)):
        js = np.flatnonzero(track & (draw.node == lb))
        if not len(js):
            continue
        cells = {j: every[j] for j in js.tolist() if j in every}
        to: dict[int, int] = {}
        rest: dict[int, np.ndarray] = {}
        for a in np.unique(anchor[nd.place[js]]).tolist():
            mine = {j: k for j, k in cells.items() if anchor[nd.place[j]] == a}
            for line in _pieces(mine):
                own = {j: mine[j] for j in line}
                if not _settle_line(nd, own, girder, track, w, of, tops, anchor == a, to, out):
                    rest.update(own)
        for j in rest:
            to[j], back[j] = draw.new(), True
        draw.relabel(nd, lb, cells, to)
    _rejoin(nd, back, w.body, draw)
    return out, _nodes(nd, track, of, anchor[nd.place], out, w)


def _rejoin(nd: _t.Any, back: np.ndarray, body: np.ndarray, draw: Draw) -> None:
    """The bodies ``back`` drawn with the rest after all: redrawn with the
    bodies ``body`` near them, what is one outline is one group."""
    from shapely import STRtree, box

    from .outline_decks import subset
    from .outline_groups import _raster
    at, others = np.flatnonzero(back), np.flatnonzero(body & (draw.node > 0))
    if not len(at):
        return
    hit = STRtree(box(*nd.box[others].T)).query(box(*(nd.box[at] + draw.grid.step
                                                      * np.array([-1, -1, 1, 1])).T))[1]
    mask = back.copy()
    mask[others[np.unique(hit)]] = True
    lab = _raster(subset(nd, mask), draw.grid, np.zeros((0, 2))).node
    group = draw.node[mask]
    for lb in np.unique(lab[back[mask]]).tolist():
        one = np.unique(group[(lab == lb) & (group > 0)]).tolist()
        for g in one[1:] if lb else ():
            draw.uf.union(one[0], g)


def _nodes(nd: _t.Any, track: np.ndarray, of: _t.Callable, anchor: np.ndarray,
           lines: _t.Mapping[int, list], w: World) -> set[int]:
    """The stations two or more runs of ``lines`` meet that are LINE NODES (module
    doc): long bodies on piers, with what stands in their plan, are
    ``w.share`` of the group's."""
    fin = w.draw.final()
    met: dict[int, dict[int, int]] = {}                  # station -> line -> its runs there
    for lb, ends in lines.items():
        for g, _r, _c, n in ends:
            runs = met.setdefault(int(fin[g]), {})
            runs[lb] = max(runs.get(lb, 0), n)
    out, seen = set(), {}
    lab = np.where(track, 0, fin[w.draw.node])
    for g in (g for g, runs in met.items() if sum(runs.values()) >= 2):
        js = np.flatnonzero(lab == g)
        long = []
        for j in js.tolist():                            # its piers may be the line's
            mates = np.flatnonzero(anchor == anchor[j])
            if _is_girder(nd, j, of, mates[mates != j], w.draw.grid, w.r, w.share, seen, wide=True):
                long.append(j)
        if not long:
            continue
        plan = np.unique(np.concatenate(list(_body_cells(nd, long, w.draw.grid, of).values())))
        m = fin[w.draw.lab] == g
        if _inside(_table(plan, np.ones(len(plan), np.int64)),
                   _key(w.draw.rows[m], w.draw.cols[m])) >= w.share:
            out.add(g)
    return out


def _settle_line(nd: _t.Any, cells: dict[int, np.ndarray], girder: np.ndarray,
                 track: np.ndarray, w: World, of: _t.Callable, tops: tuple, here: np.ndarray,
                 to: dict[int, int], out: dict[int, list[tuple[int, int, int, int]]]) -> bool:
    """One line (module doc): its bodies' labels into ``to``, its stations
    into ``out`` (no entry: an ordinary group); ``False``, both untouched,
    where it is drawn with the rest.  ``tops``: :func:`_tops` of the other
    bodies; ``here``: the placements at its anchor."""
    draw, r = w.draw, w.r
    keys = np.unique(np.concatenate(list(cells.values())))
    lab = draw.final()[draw.node]
    lab[track] = 0
    js = [j for j in cells if girder[j]]
    ends: list[tuple[int, np.ndarray]] = []
    props: set[int] = set()
    real = bool(js) and _stands(nd, js, of, w)
    if real:
        under = _under(nd, js, of, w.zero, keys, draw.grid)
        at, who = _reaching(tops, lab, keys, under, r)
        with np.errstate(invalid="ignore"):
            over = under - w.ground(*draw.grid.centre(*_rc(keys), draw.grid.step)) > r.storey_m
        props = _supports(draw, keys, np.unique(who).tolist(), w.share, r.core_min,
                          lambda g: bool(here[nd.place[lab == g]].all()),
                          lambda g: bool(nd.bottom[lab == g].min() > r.storey_m))
        on = ~np.isin(who, sorted(props))
        wide = _half_width(keys)
        met = _stretches(keys, at[on], who[on], wide)
        real = _free_run(keys, np.unique(np.concatenate([i for _g, i in met])) if met
                         else np.zeros(0, np.int64), r)
        on &= over[at]
        ends = _stretches(keys, at[on], who[on], wide)
    if not real:
        return False
    over_g = np.setdiff1d(lab[tops[2][np.isin(tops[0], keys)]], [0, *props])     # passed over
    size = np.bincount(draw.final()[draw.lab], minlength=len(draw.fin))
    label = draw.new()
    for g in sorted(props):
        draw.uf.union(label, g)
    rc = np.column_stack(_rc(keys)).astype(float)
    axis = np.linalg.svd(rc - rc.mean(axis=0), full_matrices=False)[2][0]
    ends.sort(key=lambda e: float((rc[e[1]] @ axis).mean()))
    for j, k in cells.items():
        to[j] = label
        if girder[j] or not ends:
            continue
        p = np.column_stack(_rc(k)).astype(float)
        d = [cKDTree(rc[i]).query(p)[0] for _g, i in ends]
        n = int(np.argmin([x.mean() for x in d]))
        if (d[n] <= r.half_w).mean() >= w.share:
            to[j] = ends[n][0]
    if ends or (size[[*over_g, *props]] >= r.core_min).any():
        run = rc @ axis
        out[label] = [(g, *(int(v) for v in rc[i[len(i) // 2]]),
                       sum(d > r.min_gap for d in (run[i].min() - run.min(),
                                                   run.max() - run[i].max())))
                      for g, i in ends]
    return True


def _half_width(keys: np.ndarray) -> float:
    """Half the width of the cells ``keys`` at their widest."""
    from scipy import ndimage as ndi
    rr, cc = _rc(keys)
    img = np.zeros((int(rr.max() - rr.min()) + 3, int(cc.max() - cc.min()) + 3), bool)
    img[rr - rr.min() + 1, cc - cc.min() + 1] = True
    return float(ndi.distance_transform_edt(img).max())

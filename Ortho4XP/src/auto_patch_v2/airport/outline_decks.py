"""AN ELEVATED DECK NEVER JOINS TWO GROUPS (owner RULINGS 2026-12-14c; the
outline groups, 13a (3)).

An elevated deck or track -- a people mover's guideway, a rail viaduct --
is a link the rail system already handles (``deck_profile``: flat inside
each building it enters, the track's grade between), so drawn from above it
must not weld the buildings it runs between into one group.  MEASURED at
OMDB: Concourse D's people-mover deck (one flat face of 16,077 m2, its
underside 8.3 m over the ground) was the ONLY link between Terminal 1 and
Concourse D, and with the metro deck it made one 6.3 km group whose pad the
airport gate dropped (the Concourse D apron rose 1.64 m).

WHICH DECK (:func:`deck_nodes`), read on the plan and the authored
heights -- no DEM, no mesh (the outline groups are drawn before the terrain
is): a deck's drawn plan is LONG (``deck_profile.long_plan``: the deck
warp's own length and elongation) and it is either

* the author's hard-deck OBJECT (a member ``placement_family.member_is_deck``
  calls a deck of verdict ``deck_kind == "flag"``, the ``ATTR_hard_deck``
  surface ``overpass_deck`` reads): every body of the placement; or
* a GUIDEWAY (owner 2026-12-17T14:05Z: "very long geometry ... generally
  elevated on piers"): the bodies of one model (a unit: its files at one
  anchor; a converted model is one file per texture) that stand OVER
  THEIR ZERO -- a bottom a storey (``storey_m``) up, or a file the pier
  reading calls a plate on piers (``Member.elevated_deck``,
  ``deck_signature.elevated_deck``) -- whose plan is long and stands MOST
  of its length (more than half its link-grid cells, the majority
  ``deck_profile`` reads a deck on piers by) over OPEN GROUND: no other
  model crossing the section halfway between their zero and their
  underside (``elevated_deck``'s section, read across models; each
  placement's plan trace hole-filled, so a wall ring fills to its
  building's plan and a pier's outline to the pier).  The guideway's
  stations stand in their buildings; the runs between them do not.

A deck inside a building's walls is the building's and joins.  MEASURED:
admitting every ``"signature"`` verdict cut KATL's Terminal F models
(380-446 bodies each, a drive deck inside) from their terminal (a new 15 m
seat disagreement, post bottoms -10.5 m at 33.64100,-84.41682); their
raised pieces stand over the terminal's own walls.  KPHX's SkyTrain
(converted, no ``ATTR_hard_deck`` in any of its files, most of them no
deck verdict at all) is read by the guideway test alone.

THE RULE (:func:`join`; owner 2026-12-14T23:22Z: "the station is part of
the main terminal group"): such decks are drawn on their own, and a deck
group JOINS every group its outline meets (a cell or one of its eight
neighbours on the link grid) -- as if drawn with the rest -- unless one of
its bodies is a SPAN: a long free run between two separate buildings (the
people mover between a terminal and a concourse).  On a deck group meeting
two or more groups, of which the BUILDINGS are those passing the link
law's building test (``[outline_groups] link_core_min_m2``,
``link_core_min_radius_m``, on the group's own cells):

* a deck body is a SPAN when, along its principal axis, it has a free
  interval of at least ``link_min_gap_m`` between its contact stretches at
  two DIFFERENT buildings, longer than its stretch at either; each span is
  a group of its own, with its SUPPORTS: the rest of the deck group's
  bodies (joined where they meet) that meet no group but a span, and the
  groups that are no building and meet a span but no other deck body;
* every other piece of the deck group joins the groups it meets (all of
  them, joining them); one meeting nothing stays a group of its own.

MEASURED: OMDB's people mover (one body, about 1 km, between Terminal 1
and Concourse D) is a span; LGAV's rail-station platforms (round 3 made
them a group of their own, round 4 rode them by a per-body test that tore
the forecourt from the terminal) span nothing and join the terminal and the
station.  Tunnels and pits stay where their outline puts them (RULINGS
2026-12-14c).  Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import numpy as np

__all__ = ["deck_nodes", "subset", "merged", "join"]


def deck_nodes(nd: _t.Any, units: _t.Sequence[_t.Any], grid: _t.Any = None,
               law: _t.Any = None) -> np.ndarray:
    """Per node of ``nd`` (``outline_nodes._Nodes``): is it a body of a
    long elevated deck -- a flag deck's, or a guideway's (module doc;
    ``grid``, ``law``: the outline grid and the law the guideway test
    reads, without them only the flag is read)?"""
    from .deck_profile import long_plan
    from .placement_family import member_is_deck
    out = np.zeros(len(nd.place), dtype=bool)
    flag, piers, unit_of = set(), set(), {}
    for i, u in enumerate(units):
        for m in u.members:
            unit_of[str(m.id)] = i
            if member_is_deck(m) and getattr(m, "deck_kind", "") == "flag":
                flag.add(str(m.id))
            elif getattr(m, "elevated_deck", False):
                piers.add(str(m.id))
    if not len(out) or not (flag or law is not None):
        return out
    rid = np.asarray(nd.rows.ids, dtype=object)[nd.rows.row[nd.place]].tolist()
    is_flag = np.fromiter((str(r) in flag for r in rid), dtype=bool, count=len(out))
    o = np.argsort(nd.owner, kind="stable")
    own = nd.owner[o]

    def tris(js: np.ndarray) -> np.ndarray:
        lo, hi = np.searchsorted(own, js), np.searchsorted(own, js + 1)
        return nd.tri[np.concatenate([o[a:b] for a, b in zip(lo.tolist(), hi.tolist(),
                                                              strict=True)])]

    def long_(js: np.ndarray) -> bool:
        t = tris(js)
        return bool(len(t)) and long_plan(np.column_stack((t[:, 0::2].ravel(),
                                                           t[:, 1::2].ravel())))
    for k in np.unique(nd.place[is_flag]).tolist():
        mine = np.flatnonzero(is_flag & (nd.place == k))
        out[mine] = long_(mine)
    if law is None or grid is None:
        return out
    from ..law.tables import storey_m
    carried = np.fromiter((str(r) in piers for r in rid), dtype=bool, count=len(out))
    storey = storey_m(law)
    top = np.fromiter((float(nd.shapes[k].max_y[c]) for k, c in
                       zip(nd.place.tolist(), nd.comp.tolist(), strict=True)),
                      dtype=float, count=len(out)) + nd.rows.lift[nd.place]
    # one model is one UNIT (its placements at one anchor: a converted
    # model is one file per texture); a row in none is its own
    key = np.fromiter((unit_of.get(str(r), len(units) + int(k)) for r, k in
                       zip(rid, nd.place.tolist(), strict=True)), dtype=np.int64, count=len(out))
    memo: dict = {}
    for mine in _guideways(nd, ((nd.bottom >= storey) | carried) & ~is_flag, key, long_):
        # THE SECTION HALFWAY UP (``elevated_deck``): between its zero and
        # its underside (a storey, for a model whose plate stands on its
        # own piers), what another model crosses it with stands under the
        # deck (its own piers are the guideway's)
        y = 0.5 * max(float(nd.bottom[mine].min()), storey)
        cross = (nd.bottom <= y) & (top >= y) & (key != key[mine[0]])
        # MOST of its plan over open ground ("more than half", as
        # ``deck_profile`` reads a deck on piers): its stations stand in
        # their buildings, the runs between them over the ground
        if _open_under(nd, mine, cross, tris, grid, memo) < 0.5:
            out[mine] = True
    return out


def _guideways(nd: _t.Any, up: np.ndarray, key: np.ndarray, long_: _t.Callable
               ) -> list[np.ndarray]:
    """Per model (``key``: its unit), its nodes ``up`` (over their zero)
    when their plan is long (``long_``); a plan box shorter than the deck's
    least length is not read."""
    from .deck_profile import DECK_MIN_LENGTH_M
    out = []
    cand = np.flatnonzero(up)
    for k in np.unique(key[cand]).tolist():
        mine = cand[key[cand] == k]
        b = nd.box[mine]
        if np.hypot(b[:, 2].max() - b[:, 0].min(), b[:, 3].max() - b[:, 1].min()) < DECK_MIN_LENGTH_M:
            continue
        # each body long on its own: a guideway is its beams, never a roof
        # or a hall a long model also holds
        bd = np.hypot(b[:, 2] - b[:, 0], b[:, 3] - b[:, 1])
        mine = np.asarray([j for j, d in zip(mine.tolist(), bd.tolist(), strict=True)
                           if d >= DECK_MIN_LENGTH_M and long_(np.array([j]))], dtype=np.int64)
        if len(mine) and long_(mine):
            out.append(mine)
    return out


def _open_under(nd: _t.Any, mine: np.ndarray, ground: np.ndarray, tris: _t.Callable,
                grid: _t.Any, memo: dict) -> float:
    """The share of the link-grid cells of the nodes ``mine`` under which
    the nodes ``ground`` (crossing its section) stand: each placement's
    plan trace HOLE-FILLED, as ``elevated_deck`` reads one file's (a wall
    is a line in plan; its ring fills to the building's plan, a pier's
    outline to the pier).  ``memo``: (placement, its nodes) -> filled
    cells."""
    keys = _cells_of(tris(mine), grid)
    if not len(keys):
        return 1.0
    b, bx = nd.box[mine], nd.box
    near = np.flatnonzero(ground & (bx[:, 0] <= b[:, 2].max()) & (bx[:, 2] >= b[:, 0].min())
                          & (bx[:, 1] <= b[:, 3].max()) & (bx[:, 3] >= b[:, 1].min()))
    under = np.zeros(len(keys), dtype=bool)
    for k in np.unique(nd.place[near]).tolist():
        js = np.flatnonzero(ground & (nd.place == k))
        at = (k, js.tobytes())
        if at not in memo:
            memo[at] = _filled(_cells_of(tris(js), grid))
        under |= np.isin(keys, memo[at])
    return float(under.mean())


def _filled(keys: np.ndarray) -> np.ndarray:
    """The cells ``keys`` with the holes they enclose."""
    from scipy import ndimage as ndi
    if not len(keys):
        return keys
    r, c = _rc(keys)
    img = np.zeros((int(r.max() - r.min()) + 3, int(c.max() - c.min()) + 3), bool)
    img[r - r.min() + 1, c - c.min() + 1] = True
    rr, cc = np.nonzero(ndi.binary_fill_holes(img))
    return _key(rr + r.min() - 1, cc + c.min() - 1)


def subset(nd: _t.Any, keep: np.ndarray) -> _t.Any:
    """``nd`` with only the nodes ``keep`` (their triangles re-owned)."""
    idx = np.flatnonzero(keep)
    new = np.full(len(keep), -1, dtype=np.int64)
    new[idx] = np.arange(len(idx))
    t = keep[nd.owner]
    return _dc.replace(nd, place=nd.place[idx], comp=nd.comp[idx], box=nd.box[idx],
                       pick=nd.pick[idx], bottom=nd.bottom[idx], tri=nd.tri[t],
                       owner=new[nd.owner[t]])


def merged(a: _t.Any, b: _t.Any, keep: np.ndarray, deck: np.ndarray) -> tuple:
    """``(raster, first deck label)``: raster ``a`` of the nodes ``keep``
    and raster ``b`` of the nodes ``deck`` as one, ``b``'s labels after
    ``a``'s; a query point takes ``a``'s group, else ``b``'s."""
    off = len(a.area) - 1
    node = np.zeros(len(keep), dtype=np.int64)
    node[keep] = a.node
    node[deck] = np.where(b.node > 0, b.node + off, 0)
    blab = np.where(b.lab > 0, b.lab + off, 0)
    query = np.where(a.query > 0, a.query, np.where(b.query > 0, b.query + off, 0))
    return _dc.replace(a, node=node, area=np.concatenate((a.area, b.area[1:])),
                       rows=np.concatenate((a.rows, b.rows)),
                       cols=np.concatenate((a.cols, b.cols)),
                       lab=np.concatenate((a.lab, blab)), query=query), off + 1


_M = 1 << 32
_OFFS = tuple(dr * _M + dc for dr in (-1, 0, 1) for dc in (-1, 0, 1))


def _key(r: np.ndarray, c: np.ndarray) -> np.ndarray:
    """One int64 per link-grid cell."""
    return (np.asarray(r, np.int64) + 2) * _M + (np.asarray(c, np.int64) + 2)


def _rc(k: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return k // _M - 2, k % _M - 2


def _table(keys: np.ndarray, labs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """A cell -> label lookup (the LAST label given a cell wins)."""
    u, i = np.unique(np.asarray(keys, np.int64)[::-1], return_index=True)
    return u, np.asarray(labs, np.int64)[::-1][i]


def _look(tab: tuple, keys: np.ndarray) -> np.ndarray:
    """The labels of ``tab`` at ``keys`` (0: none)."""
    u, v = tab
    if not len(u):
        return np.zeros(len(keys), np.int64)
    i = np.clip(np.searchsorted(u, keys), 0, len(u) - 1)
    return np.where(u[i] == keys, v[i], 0)


def _around(tab: tuple, keys: np.ndarray) -> np.ndarray:
    """``(n, 9)``: the labels of ``tab`` in each cell's 3 x 3."""
    return np.stack([_look(tab, keys + o) for o in _OFFS], axis=1).reshape(len(keys), 9)


def _cells_of(tri: np.ndarray, grid: _t.Any) -> np.ndarray:
    """The link-grid cells (keys) of points every ``grid.step`` / 2 over
    the frame triangles ``tri`` ``(t, 6)``, corners included."""
    if not len(tri):
        return np.zeros(0, np.int64)
    h = grid.step / 2.0
    a, b, c = tri[:, 0:2], tri[:, 2:4], tri[:, 4:6]
    edge = np.max([np.hypot(*(b - a).T), np.hypot(*(c - a).T), np.hypot(*(c - b).T)], axis=0)
    n = np.maximum(1, np.ceil(edge / h).astype(np.int64))
    pts = [a, b, c]
    for k in np.unique(n[n >= 2]).tolist():
        i, j = np.meshgrid(np.arange(k + 1), np.arange(k + 1), indexing="ij")
        ok = i + j <= k
        u, v = i[ok] / k, j[ok] / k
        at = n == k
        aa, ba, ca = a[at], (b - a)[at], (c - a)[at]
        pts.append((aa[:, None, :] + u[None, :, None] * ba[:, None, :]
                    + v[None, :, None] * ca[:, None, :]).reshape(-1, 2))
    p = np.concatenate(pts)
    r, cc = grid.cells(p[:, 0], p[:, 1], grid.step)
    return np.unique(_key(r, cc))


def _body_cells(nd: _t.Any, js: _t.Sequence[int], grid: _t.Any) -> dict[int, np.ndarray]:
    """Node -> its link-grid cells (keys), for the nodes ``js`` (none
    dropped)."""
    o = np.argsort(nd.owner, kind="stable")
    own = nd.owner[o]
    out = {}
    for j in js:
        a, b = np.searchsorted(own, (j, j + 1))
        k = _cells_of(nd.tri[o[a:b]], grid)
        if len(k):
            out[int(j)] = k
    return out


def _pieces(cells: dict[int, np.ndarray]) -> list[list[int]]:
    """The bodies ``cells`` (node -> keys) joined where they meet."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    js = list(cells)
    if not js:
        return []
    keys = np.concatenate([cells[j] for j in js])
    who = np.concatenate([np.full(len(cells[j]), i + 1) for i, j in enumerate(js)])
    near = _around(_table(keys, who), keys)
    a, b = np.repeat(who, 9), near.ravel()
    k = b > 0
    m = coo_matrix((np.ones(int(k.sum())), (a[k] - 1, b[k] - 1)), shape=(len(js), len(js)))
    o = np.argsort(keys, kind="stable")
    same = np.flatnonzero(keys[o][1:] == keys[o][:-1])
    m = m + coo_matrix((np.ones(len(same)), (who[o][same] - 1, who[o][same + 1] - 1)),
                       shape=(len(js), len(js)))
    _n, lab = connected_components(m, directed=False)
    out: dict[int, list[int]] = {}
    for i, g in enumerate(lab.tolist()):
        out.setdefault(g, []).append(js[i])
    return list(out.values())


def _fill(cov: tuple, keys: np.ndarray) -> np.ndarray:
    """The labels of ``cov`` at ``keys``, a cell it does not cover taking
    its nearest covered cell's (as ``split_links`` does)."""
    got = _look(cov, keys)
    miss = got == 0
    if miss.any() and len(cov[0]):
        from scipy.spatial import cKDTree
        tree = cKDTree(np.column_stack(_rc(cov[0])))
        got[miss] = cov[1][tree.query(np.column_stack(_rc(keys[miss])))[1]]
    return got


def _met(final: np.ndarray, ras: _t.Any, first: int) -> dict[int, set[int]]:
    """Per deck group (raw label ``>= first``) the final groups it meets
    (its cells or their eight neighbours)."""
    own = (ras.lab > 0) & (ras.lab < first)
    tab = _table(_key(ras.rows[own], ras.cols[own]), final[ras.lab[own]])
    deck = ras.lab >= first
    near = _around(tab, _key(ras.rows[deck], ras.cols[deck]))
    meets: dict[int, set[int]] = {}
    for lb in np.unique(ras.lab[deck]).tolist():
        got = np.unique(near[ras.lab[deck] == lb])
        meets[int(lb)] = {int(v) for v in got.tolist() if v}
    return meets


def _building(ras: _t.Any, final: np.ndarray, first: int, g: int, grid: _t.Any,
              rules: _t.Any, seen: dict) -> bool:
    """Final group ``g`` passes the link law's building test on its own
    (non-deck) cells: area and inner radius (module doc)."""
    if g in seen:
        return seen[g]
    from scipy import ndimage as ndi
    raw = np.flatnonzero(final[:first] == g)
    ok = float(ras.area[raw].sum()) >= rules.core_min * rules.grid_m ** 2
    if ok:
        m = np.isin(ras.lab, raw[raw > 0])
        r, c = ras.rows[m], ras.cols[m]
        img = np.zeros((int(r.max() - r.min()) + 3, int(c.max() - c.min()) + 3), bool)
        img[r - r.min() + 1, c - c.min() + 1] = True
        ok = (float(ndi.distance_transform_edt(img).max()) * grid.step
              >= rules.core_radius * rules.grid_m)
    seen[g] = bool(ok)
    return seen[g]


def _is_span(keys: np.ndarray, near: np.ndarray, buildings: _t.Iterable[int],
             grid: _t.Any, gap_m: float) -> bool:
    """A body's cells ``keys`` (their 3 x 3 final groups ``near``) make a
    SPAN (module doc): along its principal axis a free interval of at
    least ``gap_m`` between its stretches at two different buildings,
    longer than the stretch at either."""
    r, c = _rc(keys)
    xy = np.column_stack(grid.centre(r, c, grid.step))
    if len(xy) < 2:
        return False
    xy = xy - xy.mean(axis=0)
    along = xy @ np.linalg.svd(xy, full_matrices=False)[2][0]
    iv = sorted((float(along[h].min()), float(along[h].max()), g)
                for g, h in ((g, (near == g).any(axis=1)) for g in buildings) if h.any())
    if len(iv) < 2:
        return False
    end, at, last = iv[0][1], iv[0][1] - iv[0][0], iv[0][2]
    for a, b, g in iv[1:]:
        gap = a - end
        if g != last and gap >= gap_m and gap > at and gap > b - a:
            return True
        if b > end:
            end, at, last = b, b - a, g
    return False


class _Union:
    """Union-find over labels; a root is the smallest label of its set."""

    def __init__(self) -> None:
        self.up: dict[int, int] = {}

    def find(self, x: int) -> int:
        up = self.up
        root = x
        while up.get(root, root) != root:
            root = up[root]
        while up.get(x, x) != root:
            up[x], x = root, up[x]
        return root

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.up[max(ra, rb)] = min(ra, rb)


def _split_spans(cells: dict, near: dict, spans: list[int], buildings: set[int], lb: int,
                 fin: list, area: list, uf: _Union) -> dict[int, int]:
    """Node -> raw label for the deck group ``lb`` that has ``spans``
    (module doc): each span a new label; each other piece joining the
    groups it meets (a new label), else riding the span it meets most,
    else ``lb``; a non-building group a span meets and no piece does rides
    that span (``near``: the 3 x 3 final groups of each body's cells)."""
    to: dict[int, int] = {}
    for j in spans:
        to[j] = len(fin)
        fin.append(to[j])
        area.append(0.0)
    stab = _table(np.concatenate([cells[j] for j in spans]),
                  np.concatenate([np.full(len(cells[j]), to[j]) for j in spans]))
    by_piece: set[int] = set()
    for piece in _pieces({j: cells[j] for j in cells if j not in to}):
        got = {int(v) for j in piece for v in np.unique(near[j]).tolist() if v}
        if got:
            label = len(fin)
            fin.append(label)
            area.append(0.0)
            for g in sorted(got):
                uf.union(label, g)
            by_piece |= got
        else:
            pk = np.unique(np.concatenate([cells[j] for j in piece]))
            hit = _around(stab, pk)
            cnt = [(-int((hit == to[s]).any(axis=1).sum()), to[s]) for s in spans]
            n, best = min(cnt)
            label = best if n else lb
        for j in piece:
            to[j] = label
    for g in sorted({int(v) for s in spans for v in np.unique(near[s]).tolist() if v}):
        if g in by_piece or g in buildings:
            continue
        hits = [(-int((near[s] == g).any(axis=1).sum()), to[s]) for s in spans]
        uf.union(min(hits)[1], g)
    return to


def join(nd: _t.Any, deck: np.ndarray, ras: _t.Any, final: np.ndarray, first: int,
         grid: _t.Any, rules: _t.Any, q: "np.ndarray | None" = None
         ) -> tuple[_t.Any, np.ndarray]:
    """``(raster, final)``: each deck group (raw label ``>= first``) joined
    to the groups it meets, but its SPANS (module doc), each a group of its
    own with its supports.  A deck group with a span is relabelled: new raw
    labels are appended and ``node``, ``lab``, ``area`` and ``query``
    (``q``: the frame query points) rewritten.  ``rules``:
    ``outline_links.link_rules``."""
    if first >= len(final):
        return ras, final
    met = _met(final, ras, first)
    uf = _Union()
    fin, area = [int(f) for f in final], [float(a) for a in ras.area]
    node, lab, query = ras.node.copy(), ras.lab.copy(), ras.query.copy()
    own = (ras.lab > 0) & (ras.lab < first)
    otab = _table(_key(ras.rows[own], ras.cols[own]), final[ras.lab[own]])
    seen: dict[int, bool] = {}
    gap_m = float(rules.min_gap) * float(rules.grid_m)
    for lb, got in sorted(met.items()):
        builds = {g for g in got if _building(ras, final, first, g, grid, rules, seen)}
        spans: list[int] = []
        if len(builds) >= 2:
            js = np.flatnonzero(deck & (ras.node == lb)).tolist()
            cells = _body_cells(nd, js, grid)
            near = {j: _around(otab, k) for j, k in cells.items()}
            spans = [j for j in cells if _is_span(cells[j], near[j], builds, grid, gap_m)]
        if not spans:
            for g in sorted(got):
                uf.union(lb, g)
            continue
        to = _split_spans(cells, near, spans, builds, lb, fin, area, uf)
        cov = _table(np.concatenate([cells[j] for j in cells]),
                     np.concatenate([np.full(len(cells[j]), to[j]) for j in cells]))
        idx = np.flatnonzero(ras.lab == lb)
        lab[idx] = _fill(cov, _key(ras.rows[idx], ras.cols[idx]))
        for j in js:
            r, c = grid.cells(nd.pick[j:j + 1, 0], nd.pick[j:j + 1, 1], grid.step)
            node[j] = to[j] if j in to else _fill(cov, _key(r, c))[0]
        qi = np.flatnonzero(ras.query == lb) if q is not None else np.zeros(0, np.int64)
        if len(qi):
            r, c = grid.cells(q[qi, 0], q[qi, 1], grid.step)
            query[qi] = _fill(cov, _key(r, c))
        whole, area[lb] = area[lb], 0.0
        labs, cnt = np.unique(lab[idx], return_counts=True)
        for g, k in zip(labs.tolist(), cnt.tolist(), strict=True):
            area[g] = whole * k / max(1, len(idx))
    out = np.array([uf.find(f) for f in fin], dtype=np.int64)
    return _dc.replace(ras, node=node, area=np.asarray(area, dtype=float), lab=lab,
                       query=query), out

"""WHAT CARRIES A LINK (pads architecture review 2026-12-15 §4 stage 1 (1),
``frames/padarch/REVIEW.md``): the facts the link test reads to tell a
trench from a deck, on the ``[outline_groups] link_grid_m`` grid.

A link whose level hangs a storey under our ground reads SUNK
(``outline_links``); a viaduct's piers reach as far under its zero as a
trench's floor does, so the link test also asks what its BODY cells
(``outline_nodes.BODY``; fences, railings, hanging lines and sheets are no
body) stand for:

* RAISED: the body's authored bottom (``min_y``, its own frame, no lift)
  is over a storey -- a walkway on its own;
* CARRIED OVER ITS ZERO: its file reads as a deck on piers
  (``deck_signature.elevated_deck``, the reading the partition already
  holds) with its plate over a storey -- a viaduct's.  A trench shell's
  floor slab can read as a deck too; its plate is within a storey of its
  zero, so it is not carried.

:func:`lift` keeps, per link-grid cell a body over its zero covers, the
highest raised bottom and the highest carried plate of the bodies there
(``-inf``: none); :func:`reader` reads them, and the hanging lines' own
cells, back at grid cells.  The storey is applied by the reader's caller.

THE COLUMN OVER EACH CELL (guideway spec 2026-12-17 §2, the per-cell
reading): a per-body or per-file reading fails on a model split over many
files at one anchor (pieces from far under to far over the unit's zero),
so :func:`columns` keeps, per link-grid cell and per placement ANCHOR, the
lowest and the highest ``y`` (over the anchor's ground, lift included:
``outline_nodes._Nodes.tri_y``) of every body triangle sampled there;
:func:`column_reader` adds each anchor's ground on the DEM it is handed
and reads, per cell, the lowest and the highest surface in absolute
height -- an X-Plane single-file model and an msfs2xp per-texture split
read the same.

ON THE GROUND THE PACK WAS DRAWN ON (owner RULINGS 2026-12-04c "where the
pack expects level ground, but we have a slope"; ``airport/flat_pack``):
X-Plane draws an OBJ's ``y = 0`` at the terrain under its origin, so a
pack built for a level airport (the flat-pack verdict ``flat_assumed``)
stands its piers on its anchor's zero, however far our ground under the
pier lies from the anchor's.  For such a pack :func:`column_reader` also
gives, per cell, the lowest ``y`` over the anchor's own ground (its
authored zero); the link test reads a pier reaching EITHER ground.  A pack
that follows the terrain is read on our ground alone (its pieces under
the anchor's zero follow the real slope).  Nothing here names a pack, an
object or an airport."""
from __future__ import annotations

import typing as _t

import numpy as np

__all__ = ["lift", "reader", "columns", "column_reader"]

#: the triangles one :func:`columns` pass samples at once
_CHUNK = 200_000


def _node_heights(nd: _t.Any, cache: _t.Any, law: _t.Any) -> tuple[np.ndarray, np.ndarray]:
    """``(raised, carried)`` per node of ``nd`` (module doc): its authored
    bottom, and its file's plate height where the file is a deck on piers
    (``-inf`` otherwise)."""
    from .deck_signature import elevated_deck
    n = len(nd.place)
    raised = np.fromiter((float(nd.shapes[k].min_y[c]) for k, c in
                          zip(nd.place.tolist(), nd.comp.tolist(), strict=True)),
                         dtype=float, count=n)
    carried = np.full(n, -np.inf)
    path = np.asarray(nd.rows.path, dtype=object)[nd.place] if n else np.zeros(0, object)
    for p in sorted(set(path.tolist())):
        got = elevated_deck(cache, p, law)
        if got.deck:
            carried[path == p] = float(got.plane_y)
    return raised, carried


def lift(nd: _t.Any, cache: _t.Any, law: _t.Any, grid: _t.Any
         ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(cell keys, raised y, carried y)``: every link-grid cell (an
    ``outline_decks`` key, sorted) of a body whose bottom or carried plate
    stands over its zero, with the highest of each there (module doc)."""
    from .outline_decks import _cells_of
    raised, carried = _node_heights(nd, cache, law)
    up = np.flatnonzero((raised > 0.0) | (carried > 0.0))
    if not len(up):
        z = np.zeros(0)
        return z.astype(np.int64), z, z
    pairs, inv = np.unique(np.column_stack((raised[up], carried[up])), axis=0,
                           return_inverse=True)
    inv = inv.ravel()
    o = np.argsort(nd.owner, kind="stable")
    own = nd.owner[o]
    keys, ry, cy = [], [], []
    for j, (a, b) in enumerate(pairs.tolist()):
        js = up[inv == j]
        lo, hi = np.searchsorted(own, js), np.searchsorted(own, js + 1)
        t = np.concatenate([o[x:y] for x, y in zip(lo.tolist(), hi.tolist(), strict=True)])
        k = _cells_of(nd.tri[t], grid)
        keys.append(k)
        ry.append(np.full(len(k), a))
        cy.append(np.full(len(k), b))
    k, ry, cy = np.concatenate(keys), np.concatenate(ry), np.concatenate(cy)
    o = np.argsort(k, kind="stable")
    k, ry, cy = k[o], ry[o], cy[o]
    u, at = np.unique(k, return_index=True)
    return u, np.maximum.reduceat(ry, at), np.maximum.reduceat(cy, at)


def reader(support: tuple) -> "_t.Callable | None":
    """``f(rows, cols) -> (body, raised y, carried y)`` at global link-grid
    cells, from an ``Outline.support`` ``(keys, raised, carried, hanging
    keys)``; ``None`` for an outline drawn without it."""
    if not support:
        return None
    from .outline_decks import _key
    keys, ry, cy, hang = support[:4]

    def read(rows: np.ndarray, cols: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        k = _key(rows, cols)
        body = ~np.isin(k, hang)
        if not len(keys):
            none = np.full(len(k), -np.inf)
            return body, none, none.copy()
        i = np.clip(np.searchsorted(keys, k), 0, len(keys) - 1)
        hit = keys[i] == k
        return body, np.where(hit, ry[i], -np.inf), np.where(hit, cy[i], -np.inf)
    return read


def _fold(k: np.ndarray, a: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> tuple:
    """``(k, a, lo, hi)`` once per ``(k, a)``: the lowest ``lo``, the
    highest ``hi``."""
    if not len(k):
        return k, a, lo, hi
    o = np.lexsort((a, k))
    k, a, lo, hi = k[o], a[o], lo[o], hi[o]
    at = np.flatnonzero(np.r_[True, (k[1:] != k[:-1]) | (a[1:] != a[:-1])])
    return k[at], a[at], np.minimum.reduceat(lo, at), np.maximum.reduceat(hi, at)


def _near(tri: np.ndarray, grid: _t.Any, rows: np.ndarray, cols: np.ndarray) -> np.ndarray:
    """The triangles ``tri`` ``(t, 6)`` whose plan box holds one of the
    cells ``(rows, cols)`` (a summed table over the cells' box)."""
    r0, c0 = int(rows.min()), int(cols.min())
    sat = np.zeros((int(rows.max()) - r0 + 2, int(cols.max()) - c0 + 2), np.int32)
    sat[rows - r0 + 1, cols - c0 + 1] = 1
    sat = sat.cumsum(0).cumsum(1)
    r, c = grid.cells(tri[:, 0::2].ravel(), tri[:, 1::2].ravel(), grid.step)
    r, c = r.reshape(-1, 3) - r0, c.reshape(-1, 3) - c0
    hi_r, hi_c = sat.shape[0] - 2, sat.shape[1] - 2
    a0 = np.clip(r.min(1), 0, hi_r + 1)
    a1 = np.clip(r.max(1) + 1, 0, hi_r + 1)
    b0 = np.clip(c.min(1), 0, hi_c + 1)
    b1 = np.clip(c.max(1) + 1, 0, hi_c + 1)
    return np.flatnonzero(sat[a1, b1] - sat[a0, b1] - sat[a1, b0] + sat[a0, b0] > 0)


def columns(nd: _t.Any, grid: _t.Any, rows: np.ndarray, cols: np.ndarray) -> tuple:
    """``(cell keys, anchor index, lowest y, highest y, anchor rows, anchor
    cols)``: per link-grid cell of ``(rows, cols)`` (the cells the link
    test reads, ``outline_links.link_cells``) and placement anchor the body
    triangles' ``y`` range there over the anchor's ground (module doc),
    sorted by cell; ``()`` for nodes read without their heights or no
    cell."""
    from .outline_decks import _key, samples_of
    if not len(nd.tri) or len(nd.tri_y) != len(nd.tri) or not len(rows):
        return ()
    want = np.unique(_key(rows, cols))
    xy = np.asarray(nd.rows.xy, dtype=float).reshape(-1, 2)
    ar, ac = grid.cells(xy[:, 0], xy[:, 1], grid.step)
    # the anchors' own cells are returned as read, never decoded from their
    # keys: an anchor west or south of the grid (a cell under -2) wraps in
    # ``_key`` and read the ground 4e9 m away, NaN (SPJC, #2445)
    ua, first, a_of = np.unique(_key(ar, ac), return_index=True, return_inverse=True)
    a_node = a_of.ravel()[nd.place]
    near = _near(nd.tri, grid, np.asarray(rows, np.int64), np.asarray(cols, np.int64))
    out = [(np.zeros(0, np.int64),) * 2 + (np.zeros(0),) * 2]
    for s in range(0, len(near), _CHUNK):
        ts = near[s:s + _CHUNK]
        k, t = samples_of(nd.tri[ts], grid)
        t = ts[t]
        i = np.clip(np.searchsorted(want, k), 0, len(want) - 1)
        ok = want[i] == k
        k, t = k[ok], t[ok]
        out.append(_fold(k, a_node[nd.owner[t]], nd.tri_y[t, 0], nd.tri_y[t, 1]))
    k, a, lo, hi = _fold(*(np.concatenate(x) for x in zip(*out, strict=True)))
    rr, cc = np.asarray(ar, np.int64)[first], np.asarray(ac, np.int64)[first]
    return k, a.astype(np.int32), lo.astype(np.float32), hi.astype(np.float32), rr, cc


def column_reader(support: tuple, ground: _t.Callable[[np.ndarray, np.ndarray], np.ndarray],
                  level: bool = False) -> "_t.Callable | None":
    """``f(rows, cols) -> (has a body, lowest, highest, drawn)`` at global
    link-grid cells (``nan`` where no body stands): the lowest and highest
    surface in absolute height, each anchor's ground read by
    ``ground(rows, cols)``, and -- for a pack drawn for level ground
    (``level``, module doc) -- the lowest ``y`` over its anchor's own ground
    (``nan`` otherwise); ``None`` for an outline drawn without
    :func:`columns`."""
    if len(support) < 5 or not support[4]:
        return None
    from .outline_decks import _key
    k, a, lo, hi, ar, ac = support[4]
    g = np.asarray(ground(ar, ac), dtype=float)[a]
    lo, hi = lo + g, hi + g
    at = np.flatnonzero(np.r_[True, k[1:] != k[:-1]]) if len(k) else np.zeros(0, np.int64)
    keys = k[at]
    low = np.minimum.reduceat(lo, at) if len(k) else lo
    top = np.maximum.reduceat(hi, at) if len(k) else hi
    own = (np.minimum.reduceat(lo - g, at) if len(k) else lo) if level else np.full(len(at), np.nan)

    def read(rows: np.ndarray, cols: np.ndarray) -> tuple[np.ndarray, ...]:
        q = _key(rows, cols)
        if not len(keys):
            none = np.full(len(q), np.nan)
            return np.zeros(len(q), bool), none, none.copy(), none.copy()
        i = np.clip(np.searchsorted(keys, q), 0, len(keys) - 1)
        hit = keys[i] == q
        return (hit, np.where(hit, low[i], np.nan), np.where(hit, top[i], np.nan),
                np.where(hit, own[i], np.nan))
    return read

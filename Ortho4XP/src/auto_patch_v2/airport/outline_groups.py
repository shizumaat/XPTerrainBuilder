"""OBJECT GROUPS ARE DRAWN FROM ABOVE (owner RULINGS 2026-12-13a, first
pass ruled 2026-12-13T02:38Z; spec ``outline-groups-spec-20261213.md`` §2).

The owner, verbatim: "if I was looking at a satellite image, or top down
map, objects would be grouped by whatever I can draw a continuous line
around, everything inside that polygon stays a rigid group that moves as a
unit."  THE ONE PLACE GROUPS ARE MADE; the relation keeps the footprint
view's contract (``footprint_view.FootprintView``: part id -> group id), so
its readers read one thing.

:func:`labels` (at the pack partition, geometry only): every placed body
(``outline_nodes``: at rest, not draped, every component of every
placement and ``.agp`` piece -- parts and the components the partition
keeps no part of) is filled on one grid of ``[outline_groups]
outline_cell_m``; cells that touch, corners included, are one group.  The
grid is drawn in tiles (a memory bound only: the cells, and so the groups,
are the whole-airport raster's) and the tiles' labels are joined across
their seams.  Then, per part:

* a body part is in its body's group;
* a FENCE part links nothing and is in no group (:data:`FREE`, 13a (4));
* a RAILING part is in the group it stands in (13a, first pass); a
  HANGING part (a sunk platform) in its file's group, else the one it
  stands in, else in none (a fence's);
* a SHEET part rides the group of its file's bodies when they are all in
  one; else, as a sheet-only file's part, today's contents rule
  (``footprint_view._contents``, ``[placement] contents_min_fraction``);
* A LONG ELEVATED DECK (a people mover's or a railway's, RULINGS
  2026-12-14c; ``outline_decks``) is drawn on its own and joins the groups
  it meets, but a SPAN (a long free run between two buildings) is a group
  of its own;
* A STANDING WALL (``outline_walls``) and a TRACK on piers
  (``outline_track``) JOIN NO GROUPS (owner 2026-12-19T03:17:41Z): both are
  left out when the groups are drawn; a wall then rides the group it stands
  in, a track is a line of its own and its pieces at a station that
  station's;
* A LOOSE PIECE (spec §2.5 as RULINGS 2026-12-13d (2) answered it:
  "everything in the group stays together"): a group whose bodies are all
  one file's rides that file's largest group (same file, never cut) when
  it stands within ``stray_reach_m`` of it; farther it is a thing of its
  own (one file of approach lights, taxi signs or parked cars spans the
  airfield) and its own group -- unless the file's own deck (a RAILING
  line over its zero) reaches it: a bridge's piers under their deck are
  one structure (13a, 13f (2)); a loose file of its own stays its own group;
* a LIGHT-ONLY object whose anchor or lights lie in ONE group is that
  group's RIDER (``light_contents``, §2.4; the writer moves it, lane L2).

:func:`split_links` (at the pack stage, on the DEM): each group over
``link_group_min_m2`` is read by ``outline_links.split``; a group whose
buildings cannot share a height splits at the link, and each cut link is
one CUT connector verdict (``footprint_connector.ConnectorVerdict``, not
walled: a linear structure, no pad) of its own group -- today's
``long_connector`` class.

The group masks on the link grid (:class:`Outline`) travel on the view:
the link test reads them, and they are each group's OUTLINE for its one
flat pad (13b; :meth:`Outline.polygon`).  Nothing here names a pack, an
object or an airport."""
from __future__ import annotations

import dataclasses as _dc
import math
import time
import typing as _t

import numpy as np
from PIL import Image, ImageDraw

from . import outline_nodes as _on
from .footprint_view import FREE, LINE, SHEET, SOLID, THIN, FootprintView

__all__ = ["Outline", "derive", "labels", "split_links", "split_masks", "masks_of"]

#: cells per tile side (a memory knob only: the groups do not depend on it);
#: a whole multiple of every pooling factor
_TILE = 2048


@_dc.dataclass(frozen=True)
class Grid:
    """The outline grid: column 0's west edge ``x0`` and row 0's north edge
    ``y1`` in the frame, ``cell`` metres; ``pool`` cells per link-grid
    cell, ``level`` link-grid cells per level-grid cell."""

    x0: float
    y1: float
    cell: float
    pool: int
    level: int

    @property
    def step(self) -> float:
        """The link grid (m)."""
        return self.cell * self.pool

    def cells(self, e: np.ndarray, n: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
        """``(rows, cols)`` of frame points on a grid of ``step`` metres."""
        return (np.floor((self.y1 - np.asarray(n, float)) / step).astype(np.int64),
                np.floor((np.asarray(e, float) - self.x0) / step).astype(np.int64))

    def centre(self, r: np.ndarray, c: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
        """Frame ``(east, north)`` of grid cells' centres."""
        return (self.x0 + (np.asarray(c, float) + 0.5) * step,
                self.y1 - (np.asarray(r, float) + 0.5) * step)


def _grid(tri: np.ndarray, law: _t.Any) -> Grid:
    og = law.tables.structures.outline_groups
    cell = float(og.outline_cell_m)
    pool = max(1, int(round(float(og.link_grid_m) / cell)))
    level = max(1, int(round(float(og.link_level_grid_m) / float(og.link_grid_m))))
    unit = cell * pool * level
    if not len(tri):
        return Grid(0.0, 0.0, cell, pool, level)
    return Grid(math.floor(float(tri[:, 0::2].min()) / unit) * unit - unit,
                math.ceil(float(tri[:, 1::2].max()) / unit) * unit + unit, cell, pool, level)


@_dc.dataclass(frozen=True)
class Raster:
    """The drawn grid read back: per node its group (1..), per group its
    area (m², index 0 unused), the link-grid cells of every group (global
    rows, cols, groups) and each query point's group (0: in none)."""

    node: np.ndarray
    area: np.ndarray
    rows: np.ndarray
    cols: np.ndarray
    lab: np.ndarray
    query: np.ndarray


def _tiles_of(px: np.ndarray, py: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(triangle index, tile key)`` per (triangle, tile it may reach)."""
    t = _TILE
    j0 = np.floor((px.min(1) - 1.0) / t).astype(np.int64)
    j1 = np.floor((px.max(1) + 1.0) / t).astype(np.int64)
    i0 = np.floor((py.min(1) - 1.0) / t).astype(np.int64)
    i1 = np.floor((py.max(1) + 1.0) / t).astype(np.int64)
    one = (j0 == j1) & (i0 == i1)
    idx = [np.flatnonzero(one)]
    key = [np.column_stack((i0[one], j0[one]))]
    for k in np.flatnonzero(~one):
        ii, jj = np.meshgrid(np.arange(i0[k], i1[k] + 1), np.arange(j0[k], j1[k] + 1),
                             indexing="ij")
        idx.append(np.full(ii.size, k))
        key.append(np.column_stack((ii.ravel(), jj.ravel())))
    return np.concatenate(idx), np.concatenate(key)


def _seams(edges: dict) -> np.ndarray:
    """``(k, 2)`` global label pairs touching across tile seams (corners
    included)."""
    out = []
    for (ti, tj), (_top, bot, _left, right) in edges.items():
        nb = edges.get((ti, tj + 1))
        if nb is not None:
            for s in (-1, 0, 1):
                a = right[max(0, -s):len(right) - max(0, s)]
                b = nb[2][max(0, s):len(right) - max(0, -s)]
                k = (a > 0) & (b > 0)
                out.append(np.column_stack((a[k], b[k])))
        nb = edges.get((ti + 1, tj))
        if nb is not None:
            for s in (-1, 0, 1):
                a = bot[max(0, -s):len(bot) - max(0, s)]
                b = nb[0][max(0, s):len(bot) - max(0, -s)]
                k = (a > 0) & (b > 0)
                out.append(np.column_stack((a[k], b[k])))
        nb = edges.get((ti + 1, tj + 1))
        if nb is not None and bot[-1] > 0 and nb[0][0] > 0:
            out.append(np.array([[bot[-1], nb[0][0]]]))
        nb = edges.get((ti + 1, tj - 1))
        if nb is not None and bot[0] > 0 and nb[0][-1] > 0:
            out.append(np.array([[bot[0], nb[0][-1]]]))
    return np.concatenate(out) if out else np.zeros((0, 2), np.int64)


def _read(lab: np.ndarray, r: np.ndarray, c: np.ndarray) -> np.ndarray:
    """``lab`` at cells ``(r, c)`` of one tile, an empty cell read as the
    largest label of its 3 x 3 then 5 x 5 neighbourhood (a sliver triangle
    draws its outline only)."""
    from scipy import ndimage as ndi
    if not len(r):
        return np.zeros(0, np.int64)
    rr, cc = np.clip(r, 0, lab.shape[0] - 1), np.clip(c, 0, lab.shape[1] - 1)
    v = lab[rr, cc].astype(np.int64)
    for size in (3, 5):
        z = v == 0
        if not z.any():
            break
        v[z] = ndi.maximum_filter(lab, size=size)[rr[z], cc[z]]
    return v


def _raster(nd: "_on._Nodes", grid: Grid, qxy: np.ndarray) -> Raster:
    """Draw the bodies, label the cells, read back the nodes and the query
    points ``qxy`` (frame ``(k, 2)``) (module doc)."""
    from scipy import ndimage as ndi
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    t, p = _TILE, grid.pool
    px = np.round((nd.tri[:, 0::2] - grid.x0) / grid.cell, 1)
    py = np.round((grid.y1 - nd.tri[:, 1::2]) / grid.cell, 1)
    tri_i, key = _tiles_of(px, py) if len(px) else (np.zeros(0, np.int64),
                                                     np.zeros((0, 2), np.int64))
    nr, nc = grid.cells(nd.pick[:, 0], nd.pick[:, 1], grid.cell)
    qr, qc = grid.cells(qxy[:, 0], qxy[:, 1], grid.cell) if len(qxy) else (
        np.zeros(0, np.int64), np.zeros(0, np.int64))
    node_lab = np.zeros(len(nd.pick), np.int64)
    q_lab = np.zeros(len(qxy), np.int64)
    edges: dict = {}
    counts: list[np.ndarray] = [np.zeros(1, np.int64)]
    cells: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    base = 0
    order = np.lexsort((key[:, 1], key[:, 0])) if len(key) else np.zeros(0, np.int64)
    key, tri_i = key[order], tri_i[order]
    cut = np.flatnonzero(np.any(np.diff(key, axis=0) != 0, axis=1)) + 1 if len(key) else []
    flat = np.empty((len(px), 6))
    flat[:, 0::2], flat[:, 1::2] = px, py
    for run in np.split(np.arange(len(key)), cut) if len(key) else ():
        ti, tj = (int(v) for v in key[run[0]])
        img = Image.new("1", (t, t))
        draw = ImageDraw.Draw(img)
        loc = flat[tri_i[run]] - np.array([tj * t, ti * t] * 3, dtype=float)
        # a triangle inside one cell is that cell (what PIL draws for it);
        # the rest through PIL's own fill (``ImageDraw.polygon(fill=1,
        # outline=1)`` draws exactly this one call: its outline ink is its
        # fill ink)
        fx, fy = np.floor(loc[:, 0::2]), np.floor(loc[:, 1::2])
        one = (fx.min(axis=1) == fx.max(axis=1)) & (fy.min(axis=1) == fy.max(axis=1))
        cdraw, ink = draw.draw, draw._getink(1)[0]
        for q in loc[~one].tolist():
            cdraw.draw_polygon(q, ink, 1)
        bits = np.asarray(img).copy()
        r1, c1 = fy[one, 0].astype(np.int64), fx[one, 0].astype(np.int64)
        inside = (r1 >= 0) & (r1 < t) & (c1 >= 0) & (c1 < t)
        bits[r1[inside], c1[inside]] = True
        lab, k = ndi.label(bits, np.ones((3, 3)))
        if not k:
            continue
        lab = np.where(lab > 0, lab + base, 0)
        counts.append(np.bincount(lab.ravel(), minlength=base + k + 1)[base + 1:])
        edges[(ti, tj)] = (lab[0, :].copy(), lab[-1, :].copy(), lab[:, 0].copy(),
                           lab[:, -1].copy())
        pooled = lab.reshape(t // p, p, t // p, p).max(axis=(1, 3))
        r, c = np.nonzero(pooled)
        cells.append((r + ti * (t // p), c + tj * (t // p), pooled[r, c]))
        at = (nr // t == ti) & (nc // t == tj)
        node_lab[at] = _read(lab, nr[at] - ti * t, nc[at] - tj * t)
        at = (qr // t == ti) & (qc // t == tj)
        q_lab[at] = _read(lab, qr[at] - ti * t, qc[at] - tj * t)
        base += k
    pairs = _seams(edges)
    n = base + 1
    m = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(n, n))
    _k, comp = connected_components(m, directed=False)
    roots, dense = np.unique(comp[1:], return_inverse=True)
    to = np.concatenate(([0], dense + 1))           # global label -> group 1..
    area = np.bincount(to, weights=np.concatenate(counts).astype(float),
                       minlength=len(roots) + 1) * grid.cell ** 2
    area[0] = 0.0
    rows = np.concatenate([c[0] for c in cells]) if cells else np.zeros(0, np.int64)
    cols = np.concatenate([c[1] for c in cells]) if cells else np.zeros(0, np.int64)
    lab = to[np.concatenate([c[2] for c in cells])] if cells else np.zeros(0, np.int64)
    return Raster(to[node_lab], area, rows, cols, lab, to[q_lab])


def _level(nd: "_on._Nodes", grid: Grid, shape: tuple[int, int], max_m2: float) -> np.ndarray:
    """The pack's own level on the level grid (``outline_links`` module
    doc): per cell the lowest bottom of the bodies under ``max_m2`` (plan
    box) whose box reaches it; ``inf`` where none."""
    out = np.full(shape, np.inf)
    b = nd.box
    if not len(b):
        return out
    small = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1]) < max_m2
    step = grid.step * grid.level
    r0, c0 = grid.cells(b[small, 0], b[small, 3], step)
    r1, c1 = grid.cells(b[small, 2], b[small, 1], step)
    r0, c0 = np.clip(r0, 0, shape[0] - 1), np.clip(c0, 0, shape[1] - 1)
    r1, c1 = np.clip(r1, 0, shape[0] - 1), np.clip(c1, 0, shape[1] - 1)
    z = nd.bottom[small]
    nr, ncl = r1 - r0 + 1, c1 - c0 + 1
    cnt = nr * ncl
    who = np.repeat(np.arange(len(z)), cnt)
    k = np.arange(len(who)) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    rr = r0[who] + k // ncl[who]
    cc = c0[who] + k % ncl[who]
    np.minimum.at(out, (rr, cc), z[who])
    return out


@_dc.dataclass(frozen=True)
class _Derived:
    """One reading of the airport's outlines, before any part is placed in
    a group: the nodes, the grid, the raster, each group's FINAL group
    after the loose-piece rule (``final[raw]``), the pack's own level grid."""

    nodes: "_on._Nodes"
    grid: Grid
    raster: Raster
    final: np.ndarray
    level: np.ndarray
    queries: np.ndarray


def _strays(nd: "_on._Nodes", ras: _t.Any, grid: Grid, reach_m: float) -> np.ndarray:
    """``final[raw]`` (module doc, A LOOSE PIECE, RULINGS 2026-12-13d (2)):
    a group whose bodies are all one file's joins that file's largest
    group when it lies within ``reach_m`` of it in plan (``[outline_groups]
    stray_reach_m``, on the link grid): a loose piece of a building's own
    model stands by its building.  Farther, it is no piece of that
    building but a thing of its own -- an approach-light bar a kilometre
    down the approach, a taxi sign, a car of a car-park file -- and stays
    its own group on its own ground (13f (2)) -- unless its file's own
    deck carries it (:func:`_decks`): a bridge's pier under its deck has
    its deck above it (13f (2)) and is drawn from above inside it (13a)."""
    final = np.arange(len(ras.area))
    node_lab = ras.node
    if not len(node_lab):
        return final
    area = ras.area
    row = nd.rows.row[nd.place]
    ok = node_lab > 0
    pairs = np.unique(np.column_stack((node_lab[ok], row[ok])), axis=0)
    rows_per = np.bincount(pairs[:, 0], minlength=len(area))
    best: dict[int, int] = {}
    for lab, r in sorted(pairs.tolist(), key=lambda q: (-area[q[0]], q[0])):
        best.setdefault(r, lab)
    loose = [(lab, r) for lab, r in pairs.tolist() if rows_per[lab] == 1 and best[r] != lab]
    rides = [(lab, best[r]) for lab, r in loose]
    decks = _decks(nd, grid, {r: best[r] for _lab, r in loose})
    for lab, host in _within(ras, grid, rides, reach_m, decks):
        final[lab] = host
    return final


def _decks(nd: "_on._Nodes", grid: Grid, host_of: _t.Mapping[int, int]
           ) -> dict[int, list[np.ndarray]]:
    """``host -> [link-grid cells (rows, cols) of each RAILING line of the
    host's file]`` (``host_of``: file row -> its largest group): a line
    standing over its zero (``outline_nodes``: a bridge's deck, a rail on
    its piers) is carried by the file's bodies, and the pieces it spans
    are one structure (:func:`_strays`)."""
    from .outline_decks import _cells_of, _rc
    out: dict[int, list[np.ndarray]] = {}
    for k, r in enumerate(nd.rows.row.tolist()):
        fs = nd.shapes[k]
        if r not in host_of or fs is None:
            continue
        for comp in np.flatnonzero(fs.kind == _on.RAILING).tolist():
            pts = _railing_points(nd, k, comp)
            if len(pts):
                rr, cc = _rc(np.unique(_cells_of(pts.reshape(-1, 6), grid)))
                out.setdefault(host_of[r], []).append(np.column_stack((rr, cc)).astype(float))
    return out


def _within(ras: _t.Any, grid: Grid, rides: _t.Sequence[tuple[int, int]], reach_m: float,
            decks: "_t.Mapping[int, _t.Sequence[np.ndarray]] | None" = None
            ) -> list[tuple[int, int]]:
    """The ``(stray, host)`` pairs of ``rides`` whose link-grid cells come
    within ``reach_m`` of each other (cell centres, plus a cell's diagonal:
    two cells that touch read as no gap); a host reaches as far as each of
    its ``decks`` (link-grid cells) that comes within ``reach_m`` of it."""
    from scipy.spatial import cKDTree
    if not rides:
        return []
    order = np.argsort(ras.lab, kind="stable")
    lab = ras.lab[order]
    pts = np.column_stack((ras.rows[order], ras.cols[order])).astype(float)
    cut = np.searchsorted(lab, np.arange(len(ras.area) + 1))
    reach = reach_m / grid.step + math.sqrt(2.0)
    by_host: dict[int, list[int]] = {}
    for s, h in rides:
        by_host.setdefault(int(h), []).append(int(s))
    out: list[tuple[int, int]] = []
    for h, strays in sorted(by_host.items()):
        hp = pts[cut[h]:cut[h + 1]]
        if not len(hp):
            continue
        tree = cKDTree(hp)
        own = [d for d in (decks or {}).get(h, ()) if float(tree.query(d, k=1)[0].min()) <= reach]
        if own:
            tree = cKDTree(np.vstack([hp, *own]))
        for s in strays:
            sp = pts[cut[s]:cut[s + 1]]
            if len(sp) and float(tree.query(sp, k=1)[0].min()) <= reach:
                out.append((s, h))
    return out


def _drawn(nd: "_on._Nodes", grid: Grid, q: np.ndarray, units: _t.Sequence[_t.Any],
           law: _t.Any, airport: _t.Any, lines: _t.Collection[tuple[int, int]] = ()
           ) -> tuple[Raster, np.ndarray, _Apart]:
    """``(raster, final[raw], what was drawn apart)``: the bodies drawn and
    labelled, the stray rule applied, then what JOINS NO GROUPS placed among
    them: the walls (``outline_walls``; ``lines``: the standing line parts),
    the long elevated decks of ``units`` (``outline_decks``, RULINGS
    2026-12-14c) and the tracks (``outline_track``)."""
    from . import outline_decks as _od
    from . import outline_track as _ot
    from . import outline_walls as _ow
    from .outline_links import link_rules
    reach = float(law.tables.structures.outline_groups.stray_reach_m)
    rules = link_rules(law)
    wall, line = _ow.wall_nodes(nd, law, lines)
    deck = (_od.deck_nodes(nd, units) if units else np.zeros(len(nd.place), bool)) & ~wall
    track, girder = _ot.track_nodes(nd, grid, rules, CROSSING_SHARE)
    track &= ~wall & ~deck
    ground = zero = None
    if track.any():
        ground = _ground(airport.dem)
        zero = _zeros(nd, airport, ground)

    def add(mask: np.ndarray) -> int:
        return draw.add(_raster(_od.subset(nd, mask), grid, q), mask)
    while True:
        body = ~wall & ~deck & ~track
        draw = _od.Draw(len(nd.place), grid, q)
        add(body)
        first = add(deck) if deck.any() else 0
        for raw, host in enumerate(_strays(nd, draw, grid, reach).tolist()):
            draw.uf.union(raw, host)
        if first:
            _od.join(nd, deck, draw, first, rules)
        if wall.any():
            _ow.settle(nd, wall, line, draw, add(wall))
        if not track.any():
            ends, line_nodes = {}, set()
            break
        ends, line_nodes, back = _ot.settle(nd, track, girder, add(track), _ot.World(
            draw, body | deck, zero, ground, rules, CROSSING_SHARE))
        if not back.any():
            break
        track &= ~back                  # no track after all: drawn with the rest
    final = draw.final()
    lines_at = np.array([int(final[lb]) for lb in ends], np.int64)
    track &= np.isin(final[draw.node], lines_at)         # a candidate drawn with the rest is none
    return (Raster(draw.node, np.asarray(draw.area), draw.rows, draw.cols, draw.lab, draw.query),
            final, _Apart(wall, track, {int(final[lb]): tuple((int(final[g]), a, b)
                                                              for g, a, b, _n in v)
                                        for lb, v in ends.items()},
                          frozenset(int(g) for g in line_nodes)))


@_dc.dataclass(frozen=True)
class _Apart:
    """What :func:`_drawn` drew apart: the wall and the track nodes, and per
    track line its stations along it ``(group, link-grid row, col)``."""

    wall: np.ndarray
    track: np.ndarray
    lines: dict
    #: the groups that are a line's own nodes (``outline_track``)
    nodes: frozenset


def _ground(dem: _t.Any) -> _t.Callable[[np.ndarray, np.ndarray], np.ndarray]:
    """``(east, north) -> our ground`` on ``dem``."""
    many = getattr(dem, "z_many", None)
    if many is not None:
        return lambda e, n: np.asarray(many(e, n), dtype=float)
    return lambda e, n: np.array([dem.z(float(a), float(b)) for a, b in zip(e, n, strict=True)],
                                 dtype=float)


def _zeros(nd: "_on._Nodes", airport: _t.Any, ground: _t.Callable) -> np.ndarray:
    """Each placement's zero, absolute: its row's MSL elevation, else the
    ground at its anchor (``nd``'s heights are over that zero)."""
    xy = np.asarray(nd.rows.xy, dtype=float).reshape(-1, 2)
    z = np.nan_to_num(ground(xy[:, 0], xy[:, 1]))
    msl = {str(o.id): float(o.y_offset_m or 0.0) for o in airport.dsf_objects
           if o.kind == "OBJECT_MSL"}
    return np.array([msl.get(nd.rows.ids[i], z[k]) for k, i in enumerate(nd.rows.row.tolist())])


def derive(airport: _t.Any, cache: _t.Any, law: _t.Any, ground: _t.Collection[str] = (),
           queries: "np.ndarray | None" = None, memo: "dict | None" = None,
           units: _t.Sequence[_t.Any] = ()) -> _Derived:
    """Every body of ``airport`` drawn and grouped, the stray rule applied
    (module doc); ``queries`` frame points ``(k, 2)`` whose group is read
    on the way (:attr:`Raster.query`); ``units`` name the long elevated
    decks drawn on their own (:func:`_drawn`)."""
    og = law.tables.structures.outline_groups
    nd = _on.nodes(airport, cache, law, ground, memo)
    grid = _grid(nd.tri, law)
    q = np.zeros((0, 2)) if queries is None else np.asarray(queries, float).reshape(-1, 2)
    ras, final, _apart = _drawn(nd, grid, q, units, law, airport)
    n_r = (int(ras.rows.max()) + 1 if len(ras.rows) else 1) // grid.level + 1
    n_c = (int(ras.cols.max()) + 1 if len(ras.cols) else 1) // grid.level + 1
    level = _level(nd, grid, (n_r, n_c), float(og.link_level_piece_max_m2))
    return _Derived(nd, grid, ras, final, level, q)


@_dc.dataclass(frozen=True)
class Outline:
    """The groups' outlines on the link grid, carried on the view: per
    group id its mask (``(r0, c0, h, w, packed bits)`` on the global grid),
    its drawn area (m², on the outline grid), the pack's own level, each
    part's link-grid cell (the view's order) and each rider's; the links
    the split read."""

    grid: Grid
    masks: dict
    area: dict
    level: np.ndarray
    cells: np.ndarray
    rider_cells: np.ndarray = _dc.field(default_factory=lambda: np.zeros((0, 2), np.int64))
    links: tuple = ()
    split: bool = False
    #: the view's ``(gids, riders)`` and this record's ``(masks, area)``
    #: before the split, so a cached split view is split again from them
    #: on a new DEM (:func:`split_links`)
    unsplit: tuple = ()
    #: the frame's CRS (``model.frame.Frame.crs``): :meth:`rings_ll`
    crs: str = ""
    #: what carries each cell: ``outline_support.lift``'s ``(keys, raised,
    #: carried)``, the hanging lines' own cells (keys) and the bodies'
    #: columns (``outline_support.columns``); ``()``: not read
    support: tuple = ()
    #: per body part of a linked group its cells by plan area
    #: (:func:`_part_cells`; rule L (1)); ``()``: not read
    part_cells: tuple = ()
    #: the TRACK LINES (``outline_track``): ``(its group, ((station group,
    #: link-grid row, col), ...) along it)``; a line has no mask
    tracks: tuple = ()
    #: the groups that are LINE NODES of those lines (no mask either)
    line_nodes: tuple = ()

    def mask(self, gid: int) -> "tuple[int, int, np.ndarray] | None":
        """``(r0, c0, bool mask)`` of group ``gid`` on the link grid."""
        got = self.masks.get(int(gid))
        if got is None:
            return None
        r0, c0, h, w, bits = got
        return r0, c0, np.unpackbits(np.frombuffer(bits, np.uint8), count=h * w
                                     ).reshape(h, w).astype(bool)

    def polygon(self, gid: int) -> _t.Any:
        """Group ``gid``'s outline in the frame (shapely, holes kept), or
        ``None``: its link-grid cells, row runs unioned."""
        import shapely
        got = self.mask(gid)
        if got is None:
            return None
        r0, c0, m = got
        boxes = []
        s = self.grid.step
        for r, row in enumerate(m):
            d = np.diff(np.concatenate(([0], row.astype(np.int8), [0])))
            for a, b in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1), strict=True):
                e0 = self.grid.x0 + (c0 + a) * s
                n1 = self.grid.y1 - (r0 + r) * s
                boxes.append(shapely.box(e0, n1 - s, self.grid.x0 + (c0 + b) * s, n1))
        return shapely.union_all(boxes) if boxes else None

    def rings_ll(self, gid: int) -> tuple:
        """Group ``gid``'s outline as polygons of ``(lat, lon)`` rings (the
        first of each its exterior, the rest its holes), for the group's
        pad (13b, lane L3); ``()`` without a mask or a CRS."""
        import shapely
        from pyproj import Transformer
        poly = self.polygon(gid) if self.crs else None
        if poly is None or poly.is_empty:
            return ()
        inv = Transformer.from_crs(self.crs, "EPSG:4326", always_xy=True)
        poly = shapely.simplify(poly, 0.0)

        def ring(r: _t.Any) -> tuple:
            xy = np.asarray(r.coords, float)
            lo, la = inv.transform(xy[:, 0], xy[:, 1])
            return tuple(zip(np.round(la, 7).tolist(), np.round(lo, 7).tolist(), strict=True))
        polys = list(poly.geoms) if hasattr(poly, "geoms") else [poly]
        return tuple((ring(p.exterior),) + tuple(ring(h) for h in p.interiors)
                     for p in polys)


def masks_of(rows: np.ndarray, cols: np.ndarray, lab: np.ndarray) -> dict:
    """``group -> (r0, c0, h, w, bits)`` of link-grid cells ``(rows, cols)``
    labelled ``lab`` (0 left out)."""
    keep = lab > 0
    rows, cols, lab = rows[keep], cols[keep], lab[keep]
    order = np.argsort(lab, kind="stable")
    rows, cols, lab = rows[order], cols[order], lab[order]
    out: dict = {}
    cut = np.flatnonzero(np.diff(lab)) + 1
    for rr, cc, ll in zip(np.split(rows, cut), np.split(cols, cut), np.split(lab, cut),
                          strict=True):
        if not len(ll):
            continue
        r0, c0 = int(rr.min()), int(cc.min())
        h, w = int(rr.max()) - r0 + 1, int(cc.max()) - c0 + 1
        m = np.zeros((h, w), bool)
        m[rr - r0, cc - c0] = True
        out[int(ll[0])] = (r0, c0, h, w, np.packbits(m.ravel()).tobytes())
    return out


def _part_points(parts: _t.Sequence[_t.Any], frame: _t.Any) -> np.ndarray:
    """Each part's own point ``(lat, lon)`` in the frame, ``(n, 2)``."""
    from pyproj import Transformer
    lon = np.fromiter((float(p.lon) for p in parts), float, count=len(parts))
    lat = np.fromiter((float(p.lat) for p in parts), float, count=len(parts))
    fwd = Transformer.from_crs("EPSG:4326", frame.crs, always_xy=True)
    x, y = fwd.transform(lon, lat)
    return np.column_stack((x, y)).reshape(-1, 2)


def _placements(nd: "_on._Nodes") -> dict[str, int]:
    """DSF row id -> its first placement (an ``.obj`` row has one)."""
    out: dict[str, int] = {}
    for k, r in enumerate(nd.rows.row.tolist()):
        out.setdefault(nd.rows.ids[r], k)
    return out


def _railing_points(nd: "_on._Nodes", k: int, comp: int) -> np.ndarray:
    """A railing's placed plan vertices (frame ``(m, 2)``)."""
    from ..geom.place_matrix import place
    t = nd.shapes[k].tris[comp]
    if not len(t):
        return np.zeros((0, 2))
    e, n = place(nd.rows.xy[k], float(nd.rows.heading[k]), t[:, 0::2].ravel(),
                 t[:, 1::2].ravel())
    return np.column_stack((e, n))


def _hanging_cells(nd: "_on._Nodes", grid: Grid, hang: _t.Sequence[tuple],
                   rows: np.ndarray, cols: np.ndarray
                   ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(rows, cols, labels)``: the link-grid cells of each HANGING part
    ``(placement, component, label)`` that rides a group, outside every
    drawn group's cells (``rows``, ``cols``): its plan joins its group's
    outline mask -- and so its pad -- and links nothing (owner
    2026-12-15T13:15Z / RULINGS 2026-12-12m (2): the station's pad takes
    its platforms)."""
    from .outline_decks import _cells_of, _key, _rc
    taken = set(_key(rows, cols).tolist())
    keys, labs = [], []
    for k, comp, lb in hang:
        if k is None:
            continue
        pts = _railing_points(nd, k, comp)
        if not len(pts):
            continue
        got = np.array([c for c in _cells_of(pts.reshape(-1, 6), grid).tolist()
                        if c not in taken], np.int64)
        keys.append(got)
        labs.append(np.full(len(got), lb, np.int64))
    if not keys:
        return (np.zeros(0, np.int64),) * 3
    kk, ll = np.concatenate(keys), np.concatenate(labs)
    kk, i = np.unique(kk, return_index=True)
    r, c = _rc(kk)
    return r, c, ll[i]


def _line_table(ras: Raster, final: np.ndarray, lines: _t.Collection[int]) -> tuple:
    """The track lines' link-grid cells -> their group."""
    from .outline_decks import _key, _table
    lab = final[ras.lab]
    m = np.isin(lab, sorted(lines))
    return _table(_key(ras.rows[m], ras.cols[m]), lab[m])


def _touching(nd: "_on._Nodes", grid: Grid, k: int, comp: int, tab: tuple) -> int:
    """The group of ``tab`` (cell -> group) the plan of placement ``k``'s
    component ``comp`` touches most (its link-grid cells and their eight
    neighbours); 0 where it touches none."""
    from .outline_decks import _around, _cells_of
    pts = _railing_points(nd, k, comp)
    if not len(pts) or not len(tab[0]):
        return 0
    got = _around(tab, _cells_of(pts.reshape(-1, 6), grid))
    got = got[got > 0]
    return int(np.bincount(got).argmax()) if len(got) else 0


def _light_points(nd: "_on._Nodes", k: int) -> np.ndarray:
    """A light-only placement's anchor and light points (frame)."""
    from ..geom.place_matrix import place
    xy = nd.rows.xy[k]
    pts = [np.array([[float(xy[0]), float(xy[1])]])]
    lt = nd.shapes[k].lights
    if len(lt):
        e, n = place(xy, float(nd.rows.heading[k]), lt[:, 0], lt[:, 1])
        pts.append(np.column_stack((e, n)))
    return np.concatenate(pts)


def labels(airport: _t.Any, units: _t.Sequence[_t.Any], objects: _t.Sequence[_t.Any],
           cache: _t.Any, law: _t.Any) -> FootprintView:
    """THE OUTLINE GROUPS of the load partition's ``units`` (module doc),
    as the footprint view's relation; ``objects`` name the pack's terrain
    models (the GROUND class, left out)."""
    from . import footprint_view as _fv
    from .free_line import free_law
    t0 = time.perf_counter()
    og = law.tables.structures.outline_groups
    ground = {str(o.id) for o in objects if getattr(o, "terrain_model", None) is not None}
    parts, owners, n_ground = _fv._parts_of(units, ground)
    n = len(parts)
    pids = np.fromiter((p.pid for p in parts), dtype=np.int64, count=n)
    memo: dict = {}
    nd = _on.nodes(airport, cache, law, ground, memo)
    at = _placements(nd)
    flaw = free_law()
    lines = {(at[str(m.id)], int(p.comp)) for p, m in zip(parts, owners, strict=True)
             if getattr(p, "line", False) and flaw.stands(p) and str(m.id) in at}
    node_of = {(int(k), int(c)): i for i, (k, c) in enumerate(zip(nd.place.tolist(),
                                                                   nd.comp.tolist(), strict=True))}
    own = _part_points(parts, airport.frame)
    kind = np.full(n, -1, np.int8)
    qs: list[np.ndarray] = [own]
    qown: list[np.ndarray] = [np.arange(n)]
    for i, (p, m) in enumerate(zip(parts, owners, strict=True)):
        k = at.get(str(m.id))
        fs = nd.shapes[k] if k is not None else None
        if fs is None or not fs.same or not 0 <= int(p.comp) < len(fs.kind):
            continue
        kind[i] = fs.kind[int(p.comp)]
        if kind[i] in (_on.RAILING, _on.HANGING):
            pts = _railing_points(nd, k, int(p.comp))
            qs.append(pts)
            qown.append(np.full(len(pts), i))
    lights = [k for k, fs in enumerate(nd.shapes)
              if og.light_contents and fs is not None and not len(fs.kind) and len(fs.lights)]
    for k in lights:
        pts = _light_points(nd, k)
        qs.append(pts)
        qown.append(np.full(len(pts), n + len(qown)))     # placeholder owner, below
    grid = _grid(nd.tri, law)
    q = np.concatenate(qs) if qs else np.zeros((0, 2))
    ras, final, apart = _drawn(nd, grid, q, units, law, airport, lines)
    node_lab = final[ras.node]
    q_lab = final[ras.query]
    lab = np.zeros(n, np.int64)
    contents = np.zeros(n, dtype=bool)
    row_labs: dict[int, set[int]] = {}
    rows_of_node = nd.rows.row[nd.place]
    for r, lb in zip(rows_of_node.tolist(), node_lab.tolist(), strict=True):
        if lb:
            row_labs.setdefault(r, set()).add(lb)
    cells = np.zeros((n, 2), np.int64)
    cells[:, 0], cells[:, 1] = grid.cells(own[:, 0], own[:, 1], grid.step) if n else (0, 0)
    off = n
    rail: dict[int, list[int]] = {}
    for blk in qown[1:]:
        if len(blk) and blk[0] < n:
            got = q_lab[off:off + len(blk)]
            rail[int(blk[0])] = got[got > 0].tolist()
        off += len(blk)
    tracked = set(nd.place[apart.track].tolist())
    lines_at = _line_table(ras, final, apart.lines)
    lone = np.zeros(n, dtype=bool)
    loose = np.zeros(n, dtype=bool)             # a hanging line no group takes
    body_node = np.full(n, -1, np.int64)
    for i, (p, m) in enumerate(zip(parts, owners, strict=True)):
        k = at.get(str(m.id))
        kd = int(kind[i])
        if kd == _on.FENCE:
            continue
        if kd == _on.BODY:
            j = node_of.get((k, int(p.comp)))
            if j is not None:
                body_node[i] = j
                lab[i] = node_lab[j]
                r, c = grid.cells(nd.pick[j:j + 1, 0], nd.pick[j:j + 1, 1], grid.step)
                cells[i] = (int(r[0]), int(c[0]))
            continue
        mine = row_labs.get(nd.rows.row[k], set()) if k is not None else set()
        if kd == _on.HANGING and len(mine) == 1:
            lab[i] = next(iter(mine))           # its file's group first
            contents[i] = True
            continue
        if kd == _on.RAILING and k in tracked:
            lab[i] = _touching(nd, grid, k, int(p.comp), lines_at)
            if lab[i]:                          # a track's own rail is the line's
                contents[i] = True
                continue
        if kd in (_on.RAILING, _on.HANGING):
            got = rail.get(i, [])
            if got:
                lab[i] = int(np.bincount(got).argmax())
                contents[i] = True
            elif kd == _on.HANGING:
                loose[i] = True
            continue
        if kd == _on.SHEET:
            if len(mine) == 1:
                lab[i] = next(iter(mine))
                contents[i] = True
            else:
                lone[i] = True
            continue
        lab[i] = q_lab[i]                       # a file not read at rest: where it is
    fence = (kind == _on.FENCE) | loose
    # a sheet-only file's part: today's contents rule over the outline groups
    if lone.any():
        polys, _r = _fv._outlines(parts, grid.cell)
        first: dict[int, int] = {}
        for i, lb in enumerate(lab.tolist()):
            if lb:
                first.setdefault(lb, i)
        root = np.array([first[lb] if lb else i for i, lb in enumerate(lab.tolist())])
        host = (lab > 0) & ~fence
        pl = law.tables.structures.placement
        for i, h in _fv._contents(polys, root, lone, host, grid.cell,
                                  float(pl.contents_min_fraction)).items():
            lab[i] = lab[h]
            contents[i] = True
    solid = np.fromiter((flaw.solid(p) for p in parts), dtype=bool, count=n)
    undrawn, unlabelled = _accounting(airport, owners, at, kind, lab, solid)
    # group ids: the pid of each group's first part
    key = np.where(lab > 0, lab, -(np.arange(n) + 1))
    first_of: dict[int, int] = {}
    for i, kk in enumerate(key.tolist()):
        first_of.setdefault(kk, i)
    gids = np.array([pids[first_of[kk]] for kk in key.tolist()], dtype=np.int64)
    gids[fence] = FREE
    kd = np.full(n, THIN, dtype=np.int8)
    kd[(kind != _on.RAILING) & (kind != _on.HANGING) & (kind != _on.SHEET) & solid] = SOLID
    has = np.flatnonzero(body_node >= 0)
    kd[has[apart.wall[body_node[has]]]] = THIN               # a wall links nothing
    kd[kind == _on.SHEET] = SHEET
    kd[fence] = LINE
    gid_of_lab = {int(lb): int(gids[i]) for lb, i in first_of.items() if lb > 0}
    # riders: light-only placements inside ONE group
    riders, rcells = [], []
    off = sum(len(b) for b in qown[:1]) + sum(len(b) for b in qown[1:] if len(b) and b[0] < n)
    for k in lights:
        pts = _light_points(nd, k)
        got = {int(v) for v in q_lab[off:off + len(pts)].tolist() if v}
        off += len(pts)
        if len(got) == 1 and next(iter(got)) in gid_of_lab:
            riders.append((nd.rows.ids[nd.rows.row[k]], gid_of_lab[next(iter(got))]))
            r, c = grid.cells(pts[:1, 0], pts[:1, 1], grid.step)
            rcells.append((int(r[0]), int(c[0])))
    mlab = final[ras.lab]
    # a track keeps no outline, as a cut link keeps none (:func:`split_links`)
    keep = np.isin(mlab, [lb for lb in gid_of_lab
                          if lb not in apart.lines and lb not in apart.nodes])
    # a hanging part gives its plan to the group it rides -- its outline, so
    # its pad and collar -- and links nothing (master ruling 2026-12-18 (c))
    hr, hc, hl = _hanging_cells(nd, grid, [(at.get(str(m.id)), int(p.comp), int(lab[i]))
                                           for i, (p, m) in enumerate(zip(parts, owners,
                                                                          strict=True))
                                           if kind[i] == _on.HANGING and lab[i] > 0],
                                ras.rows[keep], ras.cols[keep])
    masks = {gid_of_lab[int(lb)]: v for lb, v in masks_of(
        np.concatenate((ras.rows[keep], hr)), np.concatenate((ras.cols[keep], hc)),
        np.concatenate((mlab[keep], hl))).items()}
    area: dict[int, float] = {}
    for raw, fin in enumerate(final.tolist()):
        if raw and fin in gid_of_lab:
            area[gid_of_lab[fin]] = area.get(gid_of_lab[fin], 0.0) + float(ras.area[raw])
    n_r = (int(ras.rows.max()) + 1 if len(ras.rows) else 1) // grid.level + 1
    n_c = (int(ras.cols.max()) + 1 if len(ras.cols) else 1) // grid.level + 1
    from .outline_decks import _key, subset
    from .outline_support import columns, lift
    under = subset(nd, ~apart.track)            # the groups' own bodies, no track over them
    level = _level(under, grid, (n_r, n_c), float(og.link_level_piece_max_m2))
    hang = np.setdiff1d(_key(hr, hc), _key(ras.rows[keep], ras.cols[keep]))
    lr, lc, linked = _link_cells(masks, law)
    pick = np.flatnonzero(np.isin(gids, sorted(linked)) & (body_node >= 0))
    out = Outline(grid, masks, area, level.astype(np.float32), cells,
                  np.asarray(rcells, np.int64).reshape(-1, 2),
                  crs=str(getattr(airport.frame, "crs", "") or ""),
                  support=(*lift(under, cache, law, grid), hang, columns(under, grid, lr, lc)),
                  part_cells=_part_cells(nd, grid, pick, body_node[pick]),
                  tracks=tuple((gid_of_lab[lb], tuple((gid_of_lab[g], a, b) for g, a, b in ends
                                                      if g in gid_of_lab))
                               for lb, ends in sorted(apart.lines.items()) if lb in gid_of_lab),
                  line_nodes=tuple(sorted(gid_of_lab[lb] for lb in apart.nodes
                                          if lb in gid_of_lab)))
    return FootprintView(pids, gids, kd, np.zeros(n, bool), contents, n_ground,
                         time.perf_counter() - t0, _star(pids, gids), bridged=True,
                         chains=(), outline=out, riders=tuple(riders),
                         undrawn_rows=undrawn, unlabelled_parts=unlabelled)


def _accounting(airport: _t.Any, owners: _t.Sequence[_t.Any], at: _t.Mapping[str, int],
                kind: np.ndarray, lab: np.ndarray, solid: np.ndarray
                ) -> tuple[tuple[str, ...], int]:
    """G0 ACCOUNTING (review group-integrity-architecture-review-20261218
    §4.1): the member rows holding a SOLID part that drew no node -- a row
    the node reader skipped though the partition read its geometry (#2445:
    every re-baked ``.obj.anchor_bak`` row), an ``.agp`` ``OBJECT_MSL`` row
    (left out by design) excepted -- and the solid parts of DRAWN rows no
    node and no outline took (``kind`` unread, label 0).  Either would be a
    group of one by the fallback below; the partition publishes both
    (``counts``) and the products gate fails on them."""
    from .pack import live_path_of
    rows = {str(o.id): o for o in getattr(airport, "dsf_objects", ()) or ()}
    undrawn: dict[str, None] = {}
    unlabelled = 0
    for i, m in enumerate(owners):
        if not solid[i]:
            continue
        mid = str(m.id)
        if mid not in at:
            o = rows.get(mid)
            res = str(getattr(o, "resolved_path", "") or "")
            if not (getattr(o, "kind", "") == "OBJECT_MSL"
                    and live_path_of(res).lower().endswith(".agp")):
                undrawn.setdefault(mid)
        elif kind[i] < 0 and lab[i] <= 0:
            unlabelled += 1
    return tuple(undrawn), unlabelled


def _link_cells(masks: _t.Mapping[int, tuple], law: _t.Any
                ) -> tuple[np.ndarray, np.ndarray, set[int]]:
    """``(rows, cols, groups)``: every group's link cells
    (``outline_links.link_cells``) on the global link grid, and the groups
    that have any."""
    from .outline_links import link_cells, link_rules
    r = link_rules(law)
    rr, cc = [np.zeros(0, np.int64)], [np.zeros(0, np.int64)]
    linked = set()
    for gid, (r0, c0, h, w, bits) in masks.items():
        m = np.unpackbits(np.frombuffer(bits, np.uint8), count=h * w).reshape(h, w)
        a, b = link_cells(m.astype(bool), r0, c0, r)
        if len(a):
            linked.add(int(gid))
        rr.append(a)
        cc.append(b)
    return np.concatenate(rr), np.concatenate(cc), linked


def _part_cells(nd: "_on._Nodes", grid: Grid, parts: np.ndarray, nodes: np.ndarray
                ) -> tuple:
    """``(parts, offsets, cell keys, weights)``: per part of ``parts`` (view
    indices, sorted; ``nodes`` their body nodes) the link-grid cells its
    triangles' centroids fall in, weighted by plan area -- what
    :func:`split_links` assigns a part by (rule L (1)); ``()`` for none."""
    from .outline_decks import _key
    if not len(parts):
        return ()
    o = np.argsort(nd.owner, kind="stable")
    own = nd.owner[o]
    lo, hi = np.searchsorted(own, nodes), np.searchsorted(own, nodes + 1)
    offs, keys, wts = [0], [], []
    for a, b in zip(lo.tolist(), hi.tolist(), strict=True):
        t = nd.tri[o[a:b]]
        cx, cy = (t[:, 0] + t[:, 2] + t[:, 4]) / 3.0, (t[:, 1] + t[:, 3] + t[:, 5]) / 3.0
        w = 0.5 * np.abs((t[:, 2] - t[:, 0]) * (t[:, 5] - t[:, 1])
                         - (t[:, 4] - t[:, 0]) * (t[:, 3] - t[:, 1])) + 1e-6
        r, c = grid.cells(cx, cy, grid.step)
        u, inv = np.unique(_key(r, c), return_inverse=True)
        keys.append(u)
        wts.append(np.bincount(inv.ravel(), weights=w, minlength=len(u)).astype(np.float32))
        offs.append(offs[-1] + len(u))
    return (np.asarray(parts, np.int64), np.asarray(offs, np.int64),
            np.concatenate(keys) if keys else np.zeros(0, np.int64),
            np.concatenate(wts) if wts else np.zeros(0, np.float32))


def _star(pids: np.ndarray, gids: np.ndarray) -> np.ndarray:
    """The view's links: each part joined to its group's first part (a
    spanning subset of every group: the partition's contact relation)."""
    k = (gids != FREE) & (gids != pids)
    return np.column_stack((gids[k], pids[k])).astype(np.int64).reshape(-1, 2)


def split_masks(outline: Outline, gids: _t.Iterable[int], airport: _t.Any, law: _t.Any
                ) -> dict[int, tuple]:
    """``gid -> (map, links, line nodes)`` of ``outline_links.split`` over each group
    of ``gids`` big enough to hold a link (module doc), on ``airport``'s
    DEM."""
    from . import outline_links as _ol
    from .outline_support import column_reader, reader
    r = _ol.link_rules(law)
    support = reader(getattr(outline, "support", ()))
    g = outline.grid
    at = _ground(airport.dem)

    def ground(rows: np.ndarray, cols: np.ndarray) -> np.ndarray:
        return at(*g.centre(rows, cols, g.step))
    level = np.asarray(outline.level, dtype=float)
    from .flat_pack import drawn_level
    column = column_reader(getattr(outline, "support", ()) or (), ground,
                           drawn_level(airport, law))
    out: dict[int, tuple] = {}
    for gid in gids:
        got = outline.mask(gid)
        if got is None:
            continue
        r0, c0, m = got
        if m.sum() <= r.group_min:
            continue
        lm, links, nodes = _ol.split(m, r0, c0, level, ground, r, support, column)
        if links or lm is not None:
            out[int(gid)] = (lm, links, nodes)
    return out


#: a part whose plan is under this share in one split piece CROSSES a cut
#: (rule L (1))
CROSSING_SHARE = 0.8


def _majority(pc: tuple, at: np.ndarray, sub: np.ndarray, lm: np.ndarray, near: tuple,
              r0: int, c0: int, guide: _t.AbstractSet[int]) -> tuple[np.ndarray, list[int]]:
    """``(labels, crossing)``: each GUIDEWAY part of ``at`` (view indices;
    ``sub`` its label by its one cell) -- a part with plan in a guideway
    cut piece (``guide``); any other part keeps its one cell -- labelled by
    the MAJORITY of its plan
    (``Outline.part_cells``) among the split pieces of ``lm``; a part under
    :data:`CROSSING_SHARE` in one piece that covers a GUIDEWAY cut piece
    (``guide``) goes to the line's span and is listed CROSSING (rule L
    (1)/(2), module doc)."""
    from .outline_decks import _rc
    sub = np.asarray(sub).copy()
    cross: list[int] = []
    if not pc:
        return sub, cross
    parts, offs, keys, wts = pc
    i = np.searchsorted(parts, at)
    ok = (i < len(parts)) & (parts[np.minimum(i, len(parts) - 1)] == at)
    for n in np.flatnonzero(ok).tolist():
        k = int(i[n])
        a, b = int(offs[k]), int(offs[k + 1])
        rr, cc = _rc(keys[a:b])
        rr = np.clip(rr - r0, 0, lm.shape[0] - 1)
        cc = np.clip(cc - c0, 0, lm.shape[1] - 1)
        labs = lm[near[0][rr, cc], near[1][rr, cc]]
        tot = np.bincount(labs, weights=wts[a:b].astype(float))
        on = [g for g in guide if g < len(tot) and tot[g] > 0]
        if not tot.sum() or not on:
            continue                     # not a guideway part: its one cell stands
        best = int(tot.argmax())
        if tot[best] < CROSSING_SHARE * tot.sum():
            sub[n] = max(on, key=lambda g: tot[g])
            cross.append(int(at[n]))
            continue
        sub[n] = best
    return sub, cross


def split_links(airport: _t.Any, view: FootprintView, law: _t.Any,
                units: "_t.Sequence[_t.Any] | None" = None
                ) -> tuple[FootprintView, tuple]:
    """``(view, connector verdicts)``: the outline groups split at their
    long thin links (module doc), and one CUT verdict per cut link that
    holds a part; then ONE MODEL'S CONNECTED PIECES NEVER PART (owner
    RULINGS 2026-12-18b (3), ``group_identity.merge``): the groups a block
    of ``units`` (the partition's, in its order; default
    ``airport.partition.units``) spans are one, the cut links and line
    nodes (the joints) apart.  A view already split, or one with no
    outline, comes back as it is with no verdict."""
    from scipy import ndimage as ndi

    from .footprint_connector import ConnectorVerdict
    out = getattr(view, "outline", None)
    if out is None:
        return view, ()
    if out.split:
        g0, r0_, m0, a0 = out.unsplit
        view = _dc.replace(view, gids=g0, riders=r0_)
        out = _dc.replace(out, masks=m0, area=a0, links=(), split=False, unsplit=())
    found = split_masks(out, sorted(out.masks), airport, law)
    gids = view.gids.copy()
    masks = dict(out.masks)
    area = dict(out.area)
    links: list = []
    cut_parts: list[tuple[int, list[int], tuple]] = []
    node_parts: list[int] = []
    crossing: set[int] = set()
    nxt = FREE - 1                      # -1 is FREE: a piece labelled it lost its group
    for gid, (lm, lk, nodes) in sorted(found.items()):
        links += [(gid, q) for q in lk]
        if lm is None:
            continue
        r0, c0, _m = out.mask(gid)
        near = ndi.distance_transform_edt(lm == 0, return_distances=False,
                                          return_indices=True)
        at = np.flatnonzero(view.gids == gid)
        rr = np.clip(out.cells[at, 0] - r0, 0, lm.shape[0] - 1)
        cc = np.clip(out.cells[at, 1] - c0, 0, lm.shape[1] - 1)
        sub = lm[near[0][rr, cc], near[1][rr, cc]]
        gw = {q.label for q in lk if q.label and getattr(q, "guideway", False)}
        sub, cross = _majority(out.part_cells, at, sub, lm, near, r0, c0, gw)
        crossing.update(int(view.pids[i]) for i in cross)
        tmp: dict[int, int] = {}
        for s in np.unique(sub).tolist():
            tmp[s] = nxt
            nxt -= 1
        gids[at] = [tmp[s] for s in sub.tolist()]
        del masks[gid]
        tot = float(lm.astype(bool).sum())
        # a cut link keeps no outline (owner 2026-12-15T13:40Z: each group
        # keeps its station; the road or rail follows the terrain between):
        # its CUT verdict stands, it takes no mask and so no pad
        # a LINE NODE (rule I) is a piece of the line: no outline, no pad,
        # as a cut span
        cut = {q.label for q in lk if q.label} | set(nodes)
        for s, tg in tmp.items():
            r, c = np.nonzero(lm == s)
            if s not in cut:
                # masks_of keeps labels > 0: the piece is read as 1, keyed tg
                masks[tg] = masks_of(r + r0, c + c0, np.ones(len(r), np.int64))[1]
            area[tg] = area.get(gid, 0.0) * len(r) / tot if tot else 0.0
        area.pop(gid, None)
        for q in lk:
            if q.label and q.label in tmp:
                # an end region left with no part (its parts went where most
                # of them is, rule L) names no group: never a stray pid
                cut_parts.append((tmp[q.label], [tmp.get(q.a), tmp.get(q.b)], q))
        node_parts += [tmp[s] for s in nodes if s in tmp]
    # rename the new groups by their first part (the view's convention)
    rename: dict[int, int] = {}
    for i, g in enumerate(gids.tolist()):
        if g < FREE and g not in rename:
            rename[g] = int(view.pids[i])
    gids = np.array([rename.get(g, g) for g in gids.tolist()], dtype=np.int64)
    masks = {rename.get(k, k): v for k, v in masks.items() if k >= 0 or k in rename}
    area = {rename.get(k, k): v for k, v in area.items() if k >= 0 or k in rename}
    tracks = getattr(out, "tracks", ())
    joints = {rename[tg] for tg, _e, _q in cut_parts if tg in rename} | {
        rename[tg] for tg in node_parts if tg in rename} | {g for g, _e in tracks} | set(
        getattr(out, "line_nodes", ()))
    carriers = {rename[tg] for tg, _e, q in cut_parts
                if tg in rename and not getattr(q, "guideway", False)}
    mg = _merge_blocks(airport, view, gids, joints, law, units, carriers)
    into = dict(mg.into)
    pieces = gids if into else None
    gids = np.array([into.get(g, g) for g in gids.tolist()], dtype=np.int64)
    rename = {k: into.get(v, v) for k, v in rename.items()}       # joints never merge
    verdicts = []
    for tg, ends, q in cut_parts:
        g = rename.get(tg)
        if g is None:
            continue
        pids = tuple(int(p) for p in view.pids[gids == g].tolist())
        verdicts.append(ConnectorVerdict(
            pids, "", round(q.gap_m, 3), *(f"g{rename[e]}" if e in rename else ""
                                            for e in ends),
            round(abs(q.dz), 3) if q.dz is not None else 0.0, 0.0, False, False, False,
            guideway=bool(getattr(q, "guideway", False)),
            crossing=tuple(p for p in pids if p in crossing)))
    verdicts += _track_verdicts(view, gids, out, tracks)
    for g in [rename.get(tg) for tg in node_parts] + list(getattr(out, "line_nodes", ())):
        if g is not None:
            verdicts.append(ConnectorVerdict(
                tuple(int(p) for p in view.pids[gids == g].tolist()), f"line_node:g{g}", 0.0,
                "", "", 0.0, 0.0, False, False, False, line_node=True))
    rid = list(view.riders)
    for j, (row, g) in enumerate(view.riders):
        if g in found and found[g][0] is not None and j < len(out.rider_cells):
            lm = found[g][0]
            r0, c0, _m = out.mask(g)
            r, c = out.rider_cells[j]
            v = int(lm[min(max(r - r0, 0), lm.shape[0] - 1), min(max(c - c0, 0), lm.shape[1] - 1)])
            hit = [rename.get(x) for x in np.unique(gids[view.gids == g]).tolist()]
            rid[j] = (row, next((h for h in hit if h is not None and v), g))
    rid = [(row, into.get(g, g)) for row, g in rid]
    new = _dc.replace(out, masks=masks, area=area, links=tuple(links), split=True,
                      unsplit=(view.gids, view.riders, out.masks, out.area))
    return _dc.replace(view, gids=gids, links=_star(view.pids, gids), outline=new,
                       riders=tuple(rid), blocks=dict(mg.blocks),
                       merged=tuple(sorted(mg.by.items())), pieces=pieces), tuple(verdicts)


def _track_verdicts(view: FootprintView, gids: np.ndarray, out: Outline,
                    tracks: _t.Sequence[tuple]) -> list:
    """The GUIDEWAY verdicts of the track lines (``outline_track``): one per
    pair of stations next to each other along a line, one for a line with a
    single station or none (``gids``: the groups now; a station is the group
    holding the part nearest the place the line meets it)."""
    from .footprint_connector import ConnectorVerdict
    found = []
    for line, ends in tracks:
        pids = tuple(int(p) for p in view.pids[gids == line].tolist())
        names: list[str] = []
        for g, a, b in ends:
            at = np.flatnonzero(view.gids == g)
            d = np.hypot(out.cells[at, 0] - a, out.cells[at, 1] - b)
            name = f"g{int(gids[at[int(d.argmin())]])}"
            if names[-1:] != [name]:
                names.append(name)
        names += [""] * (2 - len(names))
        found += [ConnectorVerdict(pids, "", 0.0, a, b, 0.0, 0.0, False, False, False,
                                   guideway=True)
                  for a, b in zip(names, names[1:], strict=False) if pids]
    return found


def _merge_blocks(airport: _t.Any, view: FootprintView, gids: np.ndarray, joints: set,
                  law: _t.Any, units: "_t.Sequence[_t.Any] | None", carriers: set) -> _t.Any:
    """``group_identity.merge`` over the split ``gids``.  The merge shares
    the seat and the group id only: each piece keeps its own mask and area
    (keyed by its piece id, ``FootprintView.pieces``), so its outline, its
    cluster and its pad are its own (airside is king: a group pulls no
    airside geometry)."""
    from ..law.tables import footprint_touch_m
    from .group_identity import merge
    if units is None:
        units = getattr(getattr(airport, "partition", None), "units", ()) or ()
    pits = frozenset(str(i) for wp in getattr(airport, "walled_plates", ()) or ()
                     for i in getattr(wp, "ids", ()) or ())
    return merge(_dc.replace(view, gids=gids), units, joints, footprint_touch_m(law), carriers,
                 pits)

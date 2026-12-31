"""A WALL JOINS NO GROUPS (owner 2026-12-19T03:17:41Z: "The wall should mark
the trench edge"; RULINGS 2026-12-18b (3): "a wall or fence does not count as
connecting two buildings into one group"; 15a: the ground a group's own
retaining wall encloses is the group's).

WHICH BODIES (:func:`wall_nodes`):

* a line file's part (``Part.line``) standing on its own ground
  (``free_line.FreeLaw.stands``), however thick or tall its component;
* every body of a WALL FILE (:func:`wall_file`): a file whose every
  component is a standing slab -- reaching its ground, at least
  ``[outline_groups] wall_min_h_m`` tall and ``wall_min_len_m`` long, no
  thicker than ``wall_max_w_m`` or ``wall_w_per_h`` of its height (the wall
  class's own measure, ``wall_class``: twice the plan area over the
  perimeter).  Read from the file, so a wall placed many times, which the
  partition keeps no part of, is read too (KPHX's trench walls).  A file
  with anything else in it is a building with walls: it is drawn.

WHERE THEY GO (:func:`settle`): the walls are drawn apart.  A PANEL -- a
wall file's body beside other bodies of its own model (one anchor; a
building exported one file per texture has files of nothing but facade) --
is a piece of that model, and one model's touching pieces never part (RULINGS
2026-12-18b (3)): a touching run of one model's panels joins the groups it
meets that hold that model's bodies, and no other.  Of the rest, a run that
meets ONE group is that group's (15a); of a run that meets several, each
wall rides the group it touches most and the rest are a group of their own;
a run that meets none is a group of its own.

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import math
import typing as _t

import numpy as np

from .outline_decks import _OFFS, Draw, _anchors, _around, _body_cells, _pieces, by_node

__all__ = ["is_wall", "may_be_wall", "wall_file", "wall_nodes", "settle"]

#: the triangles whose plans are joined at a time (memory only)
_JOINED = 100_000
#: safely more than a box is wider for the millimetre a plan is grown by (m)
_MARGIN_M = 0.01


def may_be_wall(tri: np.ndarray, lo: float, hi: float, og: _t.Any, base_m: float,
                thick: float = 0.0) -> bool:
    """What :func:`is_wall` asks before it joins a plan: high enough, begun low enough,
    long enough, and no thicker than such a wall is."""
    h = hi - lo
    if h < float(og.wall_min_h_m) or lo > base_m or not len(tri):
        return False
    if thick > _thickest(h, og):        # (a whole track's plan took minutes to join)
        return False
    e = tri[:, 0::2].max() - tri[:, 0::2].min()
    n = tri[:, 1::2].max() - tri[:, 1::2].min()
    return math.hypot(float(e), float(n)) >= float(og.wall_min_len_m)


def _thickest(h: float, og: _t.Any) -> float:
    return max(float(og.wall_max_w_m), float(og.wall_w_per_h) * h)


def is_wall(tri: np.ndarray, lo: float, hi: float, og: _t.Any, base_m: float,
            thick: float = 0.0, long: float = 0.0) -> bool:
    """Is the component of plan triangles ``tri`` ``(m, 6)``, from ``lo`` to
    ``hi`` over its zero, a standing slab (module doc)?  ``thick``: it is at
    least this thick (the box round it, for one that has to be straight).  ``long``: a part
    of it that hangs together is at least this long."""
    import shapely
    if not may_be_wall(tri, lo, hi, og, base_m, thick):
        return False
    most = _thickest(hi - lo, og)
    if 0.0 < thick <= most - _MARGIN_M and long >= float(og.wall_min_len_m):
        # (its area over half its outline is no more than its box is wide, and that half no
        # less than its longest part: no plan to join.  MEASURED KMRY: 30 s of joining)
        return True
    # (joined so many at a time: a model of millions, each a polygon, held 10 GB, RJTT)
    plan = shapely.union_all([shapely.union_all(shapely.buffer(shapely.convex_hull(
        shapely.linestrings(tri[k:k + _JOINED].reshape(-1, 3, 2))), 1e-3))
        for k in range(0, len(tri), _JOINED)])
    half = shapely.length(shapely.get_exterior_ring(plan)) / 2.0 \
        if plan.geom_type == "Polygon" else float(shapely.length(plan)) / 2.0
    wide = max(float(plan.area) / max(half, 1e-9), thick)
    return half >= float(og.wall_min_len_m) and wide <= most


def wall_file(shape: _t.Any, og: _t.Any, base_m: float) -> bool:
    """Is every component of the file (``outline_nodes._FileShape``) a
    standing wall (module doc)?  ``og``: ``[outline_groups]``; ``base_m``:
    a base over it stands on something (``[rebake] elevated_base_m``)."""
    from .outline_nodes import BODY
    return bool(len(shape.kind)) and bool((shape.kind == BODY).all()) and all(
        is_wall(t, float(a), float(b), og, base_m)
        for t, a, b in zip(shape.tris, shape.min_y, shape.max_y, strict=True))


def wall_nodes(nd: _t.Any, law: _t.Any, lines: _t.Collection[tuple[int, int]] = ()
               ) -> tuple[np.ndarray, np.ndarray]:
    """Per node of ``nd``: is it a wall (module doc), and is it one of the
    standing line parts ``lines`` (their ``(placement, component)``)?"""
    from .free_line import free_law
    og, base_m = law.tables.structures.outline_groups, free_law().elevated_base_m
    memo: dict[str, bool] = {}
    out, line = np.zeros(len(nd.place), bool), np.zeros(len(nd.place), bool)
    for j, (k, c) in enumerate(zip(nd.place.tolist(), nd.comp.tolist(), strict=True)):
        p = nd.rows.path[k]
        if p not in memo:
            memo[p] = wall_file(nd.shapes[k], og, base_m)
        line[j] = (k, c) in lines
        out[j] = memo[p] or line[j]
    return out, line


def _own_groups(nd: _t.Any, draw: Draw, ours: np.ndarray, of: _t.Callable
                ) -> _t.Callable[[_t.Iterable[np.ndarray]], set[int]]:
    """Cells -> the groups of one model's bodies (nodes ``ours``) at them or
    beside them, each body read for itself: the drawn raster keeps ONE group
    a link-grid cell, and a sign on a panel shares its cell with the building
    behind it."""
    cells = _body_cells(nd, ours.tolist(), draw.grid, of)
    group = draw.final()[draw.node[list(cells)]]
    keys = np.concatenate([np.zeros(0, np.int64), *cells.values()])
    groups = np.repeat(group, [len(k) for k in cells.values()])

    def at(run: _t.Iterable[np.ndarray]) -> set[int]:
        reach = np.concatenate([k + o for k in run for o in _OFFS])
        return set(groups[np.isin(keys, reach)].tolist())
    return at


def settle(nd: _t.Any, wall: np.ndarray, line: np.ndarray, draw: Draw, first: int) -> None:
    """The wall runs of ``draw`` (raw labels ``>= first``) placed (module
    doc); ``line``: the standing line parts among them, never a panel."""
    of, tab, model = by_node(nd), draw.table(first), _anchors(nd)[nd.place]
    fin, drawn = draw.final(), ~wall & (draw.node > 0)
    holds = set(zip(fin[draw.node[drawn]].tolist(), model[drawn].tolist(), strict=True))
    for lb in range(first, len(draw.fin)):
        js = np.flatnonzero(wall & (draw.node == lb)).tolist()
        cells = _body_cells(nd, js, draw.grid, of)
        near = {j: _around(tab, k) for j, k in cells.items()}
        to: dict[int, int] = {}                          # body -> its group
        for m in np.unique(model[js]).tolist():
            at = None
            for run in _pieces({j: k for j, k in cells.items() if model[j] == m and not line[j]}):
                at = at or _own_groups(nd, draw, np.flatnonzero(drawn & (model == m)), of)
                own = sorted({int(g) for j in run for g in np.unique(near[j]).tolist()
                              if (int(g), m) in holds} | at(cells[j] for j in run))
                for g in own:
                    draw.uf.union(own[0], g)
                to.update(dict.fromkeys(run, own[0]) if own else {})
        near = {j: v for j, v in near.items() if j not in to}
        met = {int(g) for v in near.values() for g in np.unique(v).tolist() if g}
        if not to and not met:
            continue
        for j, v in near.items():
            to[j] = (met.copy().pop() if len(met) == 1 else
                     int(np.bincount(v[v > 0]).argmax()) if v.any() else lb)
        draw.relabel(nd, lb, cells, to)

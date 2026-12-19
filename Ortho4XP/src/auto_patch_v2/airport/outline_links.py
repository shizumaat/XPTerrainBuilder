"""A LONG THIN LINK SPLITS ITS GROUP (owner RULINGS 2026-12-13a (3), first
pass ruled 02:38Z; spec ``outline-groups-spec-20261213.md`` §2.2): a
people mover joins two buildings only where they can share one height.

On one group's mask on the ``[outline_groups] link_grid_m`` grid:

* the parts narrower than twice ``link_half_width_m`` are its THIN regions;
  what is left, in pieces of at least ``link_core_min_m2`` with an inner
  radius of at least ``link_core_min_radius_m``, are its BUILDINGS;
* a thin region within ``link_touch_m`` of two buildings is a LINK; its
  GAP is the shortest distance between the two;
* a building's NEED is the median, over a ``link_ring_m`` ring inside its
  edge, of our ground less the pack's own level there (the lowest bottom
  of the pieces under ``link_level_piece_max_m2`` on a
  ``link_level_grid_m`` grid: ``outline_groups``);
* two buildings stay one group when the gap is at most ``link_min_gap_m``,
  a need is unreadable, or the needs differ by at most one storey
  (``law.tables.storey_m``); joining is transitive.  Otherwise the group
  SPLITS AT THE LINK: each building set is a group, the cut link a group of
  its own, every other thin region goes with its nearest building;
* a SUNK link -- its own need, read the same way over its cells, more than
  a storey over the lower need of the buildings it touches: the pack's
  level there hangs a storey under theirs -- is a trench, not a people
  mover.  (A need is our ground, MSL, less a level in the pack's own frame,
  so it carries the airport's elevation; only a difference of needs is a
  height, as in the storey rule above.  Read absolute, every link of an
  airport over a storey above sea level read sunk: KATL, lonepad6.)  The
  shell standing in for it is dropped before the
  terrain is shaped (owner RULINGS 2026-12-12m (1)), so it cuts nothing: the
  buildings it touches stay one group (a station with the terminal it is
  linked to, 12-12m (2); owner 2026-12-15T13:15Z "a single outline that
  includes the station and the terminal it's linked to") and its cells
  leave the outline.  An ELEVATED link is never sunk (pads architecture
  review 2026-12-15 §4 stage 1 (1)): more than half of its BODY cells
  (``outline_support``) belong to bodies RAISED (authored bottom over a
  storey) or CARRIED OVER THEIR ZERO (a deck on piers, its plate over a
  storey) -- a viaduct's piers hang under our ground as a trench does; it
  stands over our ground and cuts by the storey rule (13a (3), 14d).
* A LINK THAT STANDS IS NO TRENCH (guideway spec 2026-12-17 §3 B): more
  than half of its body cells (``outline_support.columns``: the lowest and
  highest surface over each cell, absolute) top out more than a storey over
  our ground there -- a wall or a deck standing over the ground -- and it
  is not sunk: the storey rule decides.
* A GUIDEWAY SPAN (spec §2, owner 2026-12-17T15:38Z "they can only be
  elevated by a line of piers, and their narrow width should be a strong
  clue"): a link (narrow, long) ON A LINE OF PIERS -- at least two separate
  supports along it (8-connected pieces of cells whose lowest surface comes
  within a storey of our ground, or of the ground a pack built for a level
  airport was drawn on: ``outline_support``) -- and OPEN UNDER: its supports (those
  cells and the cells they enclose) cover at most ``[bridge]
  deck_pier_footprint_max`` of its body cells.  A guideway span is never a
  trench and ALWAYS CUTS (RULINGS 2026-12-14d "never joins two groups"):
  however near in height its two stations, it joins them only within
  ``link_min_gap_m`` (a station keeps its stub: §3 C).  No flag, no name,
  no unit shape reads it.  A CLOSED PASSAGE is none: more than half of its
  open cells ``passage_h_m`` or more from their underside to their top (a
  floor, a storey of room and a roof; a track's deck and parapets are
  lower).  A corridor on piers joins its concourses (owner 2026-12-18T06:28Z
  "one group, corridors meet the concourses").
* A GUIDEWAY RUN (guideway misses spec 2026-12-17 rule H; RULINGS
  2026-12-17b (3) "touches down"): a support longer than
  ``link_min_gap_m`` is a GROUND STRETCH (track at grade, an embankment),
  not a pier; with the ground stretches and what they enclose taken out,
  each piece left is a RUN, read as a span is.  A link is a guideway span
  read whole OR along any run longer than the min gap.
* A LINE NODE (rule I; 12-17a AMENDED (7)): a CORE open under on a line
  of piers (``pier_line.on_piers``, the same reading on its cells), with a
  long plan (``deck_profile.long_plan``), met by two or more guideway
  links over the min gap and within the min gap of no core that is not
  one, is a piece of the line: :func:`split` returns its label, it keeps
  no outline and is seated level at its authored zero (``outline_groups``,
  ``line_node_seat``).  A TERMINUS met by ONE link is not a node (master
  2026-12-18, mechanism refinement of decision (a): a building met by one
  sky bridge passes every other test of the rule, and no target terminus
  was a node).

The prototype the owner reviewed (``frames/planoutline/links.py``) gave
two cut links of one group ONE label; here each is its own group (13a:
"the group splits at the link").  Nothing here names an airport."""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t

import numpy as np

from .pier_line import on_piers

__all__ = ["link_rules", "link_cells", "split"]


@_dc.dataclass(frozen=True)
class _LinkRules:
    """The link test's numbers in GRID CELLS (module doc)."""

    grid_m: float
    half_w: float
    min_gap: float
    group_min: float
    core_min: float
    core_radius: float
    touch: int
    ring: int
    level_step: int
    piece_max_m2: float
    storey_m: float
    #: a guideway's supports cover at most this share of its body cells
    #: (``[bridge] deck_pier_footprint_max``)
    pier_max: float = 0.2
    #: a deck this tall from underside to top is a closed passage (m)
    passage_m: float = 4.0


def link_rules(law: _t.Any) -> _LinkRules:
    """The bound law's :class:`_LinkRules`."""
    from ..law.tables import storey_m
    og = law.tables.structures.outline_groups
    g = float(og.link_grid_m)
    return _LinkRules(g, float(og.link_half_width_m) / g, float(og.link_min_gap_m) / g,
                     float(og.link_group_min_m2) / (g * g),
                     float(og.link_core_min_m2) / (g * g),
                     float(og.link_core_min_radius_m) / g,
                     int(round(float(og.link_touch_m) / g)),
                     int(round(float(og.link_ring_m) / g)),
                     max(1, int(round(float(og.link_level_grid_m) / g))),
                     float(og.link_level_piece_max_m2), float(storey_m(law)),
                     float(law.tables.structures.bridge.deck_pier_footprint_max),
                     float(og.passage_h_m))


@_dc.dataclass(frozen=True)
class _Link:
    """One link found: the two buildings (labels of :func:`split`'s map, or
    the building set they joined), each one's need, the gap (m), whether
    it split the group, and where it is (global grid row, column)."""

    a: int
    b: int
    need_a: "float | None"
    need_b: "float | None"
    gap_m: float
    split: bool
    at: tuple[float, float]
    #: the label of the cut link in :func:`split`'s map (0: not cut)
    label: int = 0
    #: the link's own need (module doc), its BODY area and the parts of it
    #: raised / carried over their zero (m², ``outline_support``) and
    #: whether it read SUNK (a trench: joined, its cells gone)
    need: "float | None" = None
    body_m2: tuple[float, float, float] = (0.0, 0.0, 0.0)
    sunk: bool = False
    #: its columns (:func:`_reads`): ``(body cells, share standing over a
    #: storey, share of supports, supports, median support m²)``, and
    #: whether it is a GUIDEWAY span (module doc)
    column: tuple = ()
    guideway: bool = False

    @property
    def dz(self) -> "float | None":
        return (None if self.need_a is None or self.need_b is None
                else float(self.need_a - self.need_b))


def _needs(ol: np.ndarray, ids: _t.Sequence[int], r: _LinkRules, oy: int, ox: int,
           level: np.ndarray, ground: _t.Callable) -> dict[int, "float | None"]:
    """Each building's need (module doc)."""
    from scipy import ndimage as ndi
    out: dict[int, float | None] = {}
    for i in ids:
        m = ol == i
        e = m & ~ndi.binary_erosion(m, iterations=r.ring)
        ys, xs = np.nonzero(e)
        gy, gx = ys + oy, xs + ox
        li = np.clip(gy // r.level_step, 0, level.shape[0] - 1)
        lj = np.clip(gx // r.level_step, 0, level.shape[1] - 1)
        z = level[li, lj]
        ok = np.isfinite(z)
        if not ok.any():
            out[i] = None
            continue
        g = np.asarray(ground(gy[ok], gx[ok]), dtype=float)
        d = g - z[ok]
        d = d[np.isfinite(d)]
        out[i] = float(np.median(d)) if len(d) else None
    return out


def _body(cells: np.ndarray, oy: int, ox: int, support: "_t.Callable | None",
          storey: float) -> tuple[int, int, int]:
    """``(BODY cells, raised, carried)`` of one link's ``cells`` (its box's
    mask): a cell raised over a storey is not counted carried."""
    if support is None:
        return 0, 0, 0
    ys, xs = np.nonzero(cells)
    body, raised, carried = support(ys + oy, xs + ox)
    up = body & (raised > storey)
    on = body & ~up & (carried > storey)
    return int(body.sum()), int(up.sum()), int(on.sum())


def _reads(rl: np.ndarray, regs: _t.Iterable[int], oy: int, ox: int, ground: _t.Callable,
           column: "_t.Callable | None", r: _LinkRules) -> dict[int, tuple]:
    """Per link of ``regs`` its columns ``(body cells, share standing over a
    storey, share of supports, supports, median support m², runs, share of
    its open cells a closed passage)`` (module doc;
    ``outline_support.column_reader``); none without ``column``."""
    from scipy import ndimage as ndi
    regs = list(regs)
    if column is None or not regs:
        return {}
    box = np.isin(rl, regs)
    ys, xs = np.nonzero(box)
    y0, y1 = max(int(ys.min()) - 2, 0), int(ys.max()) + 3
    x0, x1 = max(int(xs.min()) - 2, 0), int(xs.max()) + 3
    gy, gx = np.mgrid[y0:y1, x0:x1]
    has, low, top, own = column((gy + oy).ravel(), (gx + ox).ravel())
    shape = gy.shape
    has = has.reshape(shape)
    g = np.full(has.size, np.nan)
    at = has.ravel()
    g[at] = np.asarray(ground((gy + oy).ravel()[at], (gx + ox).ravel()[at]), dtype=float)
    g = g.reshape(shape)
    low, top, own = low.reshape(shape), top.reshape(shape), own.reshape(shape)
    with np.errstate(invalid="ignore"):              # nan: no drawn-ground reading
        reach = has & ((low - g <= r.storey_m) | (own <= r.storey_m))
    held = ndi.binary_fill_holes(reach)            # supports and what they enclose
    tall = has & ~held & (top - low >= r.passage_m)
    stand = has & (top - g > r.storey_m)
    sub = rl[y0:y1, x0:x1]
    cell = r.grid_m * r.grid_m
    out: dict[int, tuple] = {}
    for reg in regs:
        m = sub == reg
        body = int((m & has).sum())
        lab, n = ndi.label(m & reach, np.ones((3, 3)))
        sz = np.bincount(lab.ravel())[1:] if n else np.zeros(0)
        out[reg] = (body, float((m & stand).sum()) / body if body else 0.0,
                    float((m & has & held).sum()) / body if body else 1.0, int(n),
                    float(np.median(sz)) * cell if n else 0.0,
                    _runs(m, has, held, lab, n, r),
                    float((m & tall).sum()) / max(1, int((m & has & ~held).sum())))
    return out


def _runs(m: np.ndarray, has: np.ndarray, held: np.ndarray, lab: np.ndarray, n: int,
          r: _LinkRules) -> tuple:
    """GUIDEWAY RUNS (spec 2026-12-17 rule H): a region's supports longer
    than ``link_min_gap_m`` are GROUND STRETCHES (track at grade, an
    embankment, an abutment), not piers; with them and what they enclose
    taken out, each 8-connected piece left is a RUN ``(length m, piers,
    support share, body cells, guideway)``.  ``()`` when the region has no
    ground stretch: it is one run, read whole."""
    from scipy import ndimage as ndi

    from .deck_profile import plan_extent
    if not n:
        return ()
    ground = np.zeros(m.shape, bool)
    for k, sl in enumerate(ndi.find_objects(lab), start=1):
        if sl is None:
            continue
        ys, xs = np.nonzero(lab[sl] == k)
        if plan_extent(np.column_stack((ys, xs)))[0] > r.min_gap:
            ground[sl] |= lab[sl] == k
    if not ground.any():
        return ()
    rl2, k2 = ndi.label(m & ~ndi.binary_fill_holes(ground), np.ones((3, 3)))
    out = []
    for j, sl in enumerate(ndi.find_objects(rl2), start=1):
        if sl is None:
            continue
        run = rl2[sl] == j
        ys, xs = np.nonzero(run)
        length = plan_extent(np.column_stack((ys, xs)))[0]
        piers = len(np.setdiff1d(np.unique(lab[sl][run]), [0]))
        body = int((run & has[sl]).sum())
        share = float((run & has[sl] & held[sl]).sum()) / body if body else 1.0
        col = (body, 0.0, share, piers)
        out.append((round(length * r.grid_m, 1), piers, round(share, 3), body,
                    length > r.min_gap and on_piers(col, r.pier_max)))
    return tuple(out)


def _guideway(col: tuple, r: _LinkRules) -> bool:
    """A link's columns read a GUIDEWAY span: on a line of piers, open
    under, read whole or along one of its elevated RUNS (rule H, module
    doc; its narrowness and length are the link's), and no closed passage."""
    if len(col) > 6 and col[6] > 0.5:
        return False
    return bool(col) and (on_piers(col, r.pier_max)
                          or any(run[4] for run in (col[5] if len(col) > 5 else ())))


def _sunk(rl: np.ndarray, regs: _t.Mapping[int, "float | None"], r: _LinkRules, oy: int,
          ox: int, level: np.ndarray, ground: _t.Callable,
          support: "_t.Callable | None" = None,
          cols: "_t.Mapping[int, tuple] | None" = None) -> dict[int, tuple]:
    """Per link of ``regs`` (link -> the lower readable need of the buildings
    it touches) ``(own need, (BODY, raised, carried) cells, sunk)`` (module
    doc): sunk when its own need is over that need by a storey and it is
    not elevated (more than half its BODY cells raised or carried), does
    not stand (more than half its body cells topping out over a storey,
    ``cols``) and is no guideway."""
    need = _needs(rl, list(regs), r, oy, ox, level, ground)
    cols = cols or {}
    out: dict[int, tuple] = {}
    for reg, base in regs.items():
        b = _body(rl == reg, oy, ox, support, r.storey_m)
        deep = need[reg] is not None and base is not None and need[reg] - base > r.storey_m
        c = cols.get(reg, ())
        stands = bool(c) and c[1] > 0.5
        out[reg] = (need[reg], b, deep and not 2 * (b[1] + b[2]) > b[0] and not stands
                    and not _guideway(c, r))
    return out


def _node_candidates(ol: np.ndarray, ids: _t.Sequence[int],
                     touch: _t.Mapping[int, _t.AbstractSet[int]], r: _LinkRules) -> set[int]:
    """The cores that may be LINE NODES (rule I, module doc) by their plan
    alone: met by two or more links, a long plan
    (``deck_profile.long_plan``)."""
    from .deck_profile import long_plan
    met: dict[int, int] = {}
    for t in touch.values():
        if len(t) >= 2:
            for i in t:
                met[i] = met.get(i, 0) + 1
    out = set()
    for i in ids:
        if met.get(i, 0) >= 2:
            ys, xs = np.nonzero(ol == i)
            if long_plan(np.column_stack((ys, xs)) * r.grid_m):
                out.add(int(i))
    return out


def _line_nodes(ol: np.ndarray, ids: _t.Sequence[int], cand: _t.AbstractSet[int],
                thin: _t.Sequence[tuple], guide: _t.AbstractSet[int],
                cols: _t.Mapping[int, tuple], r: _LinkRules) -> set[int]:
    """The LINE NODES among ``cand`` (rule I, module doc): open under on a
    line of piers (``cols``, the column reading on the core), met by two
    or more GUIDEWAY links over the min gap, and within the min gap of no
    core that is not one."""
    from scipy import ndimage as ndi
    met: dict[int, set[int]] = {}
    for gap, reg, i, j in thin:
        if reg in guide and gap > r.min_gap:
            met.setdefault(i, set()).add(reg)
            met.setdefault(j, set()).add(reg)
    first = {i for i in cand if len(met.get(i, ())) >= 2
             and on_piers(cols.get(i, ()), r.pier_max)}
    out = set()
    for i in sorted(first):
        far = ndi.distance_transform_edt(ol != i)
        if all(j in first or float(far[ol == j].min()) > r.min_gap for j in ids if j != i):
            out.add(i)
    return out


def _regions(mask: np.ndarray, r: _LinkRules) -> "tuple | None":
    """``(pad, padded mask, building labels, building ids, building cells,
    thin region labels, thin region -> the buildings it touches)`` of one
    group's ``mask`` (module doc); ``None`` with fewer than two
    buildings."""
    from scipy import ndimage as ndi
    pad = int(math.ceil(max(r.half_w, r.ring, r.touch))) + 2
    mk = np.pad(mask, pad)
    d = ndi.distance_transform_edt(mk)
    core = d > r.half_w
    op = (ndi.distance_transform_edt(~core) <= r.half_w) & mk
    ol, k = ndi.label(op, np.ones((3, 3)))
    if k < 2:
        return None
    idx = np.arange(1, k + 1)
    sz = np.bincount(ol.ravel(), minlength=k + 1)[1:]
    deep = np.asarray(ndi.maximum(d, ol, idx), dtype=float)
    ids = [int(i) for i, s, q in zip(idx, sz, deep, strict=True)
           if s >= r.core_min and q >= r.core_radius]
    if len(ids) < 2:
        return None
    keep = np.isin(ol, ids)
    rest = mk & ~keep
    rl, _rk = ndi.label(rest, np.ones((3, 3)))
    grown = ndi.grey_dilation(np.where(keep, ol, 0), size=(2 * r.touch + 1,) * 2)
    q = (grown > 0) & (rl > 0)
    touch: dict[int, set[int]] = {}
    for a, b in set(zip(rl[q].tolist(), grown[q].tolist(), strict=True)):
        touch.setdefault(a, set()).add(b)
    return pad, mk, ol, ids, keep, rl, touch


def link_cells(mask: np.ndarray, oy: int, ox: int, r: _LinkRules
               ) -> tuple[np.ndarray, np.ndarray]:
    """``(rows, cols)``: the global link-grid cells of one group's links --
    its thin regions touching two buildings -- and ``r.touch`` + 2 cells
    around them: the cells :func:`split` reads columns at."""
    from scipy import ndimage as ndi
    got = _regions(mask, r) if mask.sum() > r.group_min else None
    if got is None:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    pad, _mk, ol, ids, _keep, rl, touch = got
    regs = [reg for reg, t in touch.items() if len(t) >= 2]
    if not regs:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    m = ndi.binary_dilation(np.isin(rl, regs), np.ones((3, 3)), iterations=r.touch + 2)
    m |= np.isin(ol, sorted(_node_candidates(ol, ids, touch, r)))
    ys, xs = np.nonzero(m)
    return ys + oy - pad, xs + ox - pad


def split(mask: np.ndarray, oy: int, ox: int, level: np.ndarray,
          ground: _t.Callable[[np.ndarray, np.ndarray], np.ndarray],
          r: _LinkRules, support: "_t.Callable | None" = None,
          column: "_t.Callable | None" = None
          ) -> "tuple[np.ndarray | None, list[_Link], tuple[int, ...]]":
    """``(map, links, line nodes)`` of one group's ``mask`` (its box on the global
    grid, top-left cell ``(oy, ox)``): ``map`` the box's cells labelled
    1.. by the new groups (0 outside the mask) or ``None`` when the group
    does not split; ``level`` the pack's own level on the global
    ``level_step`` grid; ``ground(rows, cols)`` our ground at global cells;
    ``support(rows, cols)`` the bodies' ``(body, raised, carried)`` there
    (``outline_support.reader``; ``None``: no link reads elevated);
    ``column(rows, cols)`` the bodies' columns there
    (``outline_support.column_reader``; ``None``: no link stands, none is a
    guideway) (module doc); ``line nodes`` the labels of ``map`` that are
    LINE NODES (rule I)."""
    from scipy import ndimage as ndi
    got = _regions(mask, r)
    if got is None:
        return None, [], ()
    pad, mk, ol, ids, keep, rl, touch = got
    oy, ox = oy - pad, ox - pad
    need = _needs(ol, ids, r, oy, ox, level, ground)
    low = {reg: min((need[i] for i in t if need[i] is not None), default=None)
           for reg, t in touch.items() if len(t) >= 2}
    cols = _reads(rl, low, oy, ox, ground, column, r)
    guide = {reg for reg, c in cols.items() if _guideway(c, r)}
    cand = _node_candidates(ol, ids, touch, r)
    read = _sunk(rl, low, r, oy, ox, level, ground, support, cols)
    sunk = {reg for reg, v in read.items() if v[2]}
    par = {i: i for i in ids}

    def f(i: int) -> int:
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    thin: list[tuple[float, int, int, int]] = []
    far: dict[int, np.ndarray] = {}
    for reg, t in sorted(touch.items()):
        t = sorted(t)
        if len(t) < 2:
            continue
        for i in t:
            if i not in far:
                far[i] = ndi.distance_transform_edt(ol != i)
        for x in range(len(t)):
            for y in range(x + 1, len(t)):
                gap = float(far[t[x]][ol == t[y]].min())
                thin.append((gap, reg, t[x], t[y]))
    for gap, reg, i, j in thin:
        dz = None if need[i] is None or need[j] is None else need[i] - need[j]
        if gap <= r.min_gap or (reg not in guide and (dz is None or abs(dz) <= r.storey_m
                                                      or reg in sunk)):
            par[f(i)] = f(j)
    nodes = _line_nodes(ol, ids, cand, thin, guide,
                        _reads(ol, sorted(cand), oy, ox, ground, column, r) if cand else {},
                        r)
    roots = sorted({f(i) for i in ids})
    # a line node is a group of line nodes only (rule I): one joined to a
    # building by the storey rule is that building's
    nodes = {i for i in nodes if all(j in nodes for j in ids if f(j) == f(i))}
    cut = sorted({reg for gap, reg, i, j in thin if gap > r.min_gap and f(i) != f(j)})
    cut_label = {reg: len(roots) + 1 + n for n, reg in enumerate(cut)}
    links = []
    for gap, reg, i, j in thin:
        if gap <= r.min_gap:
            continue
        ys, xs = np.nonzero(rl == reg)
        own, b, deep = read[reg]
        a = r.grid_m * r.grid_m
        links.append(_Link(1 + roots.index(f(i)), 1 + roots.index(f(j)), need[i], need[j],
                          gap * r.grid_m, f(i) != f(j),
                          (float(ys.mean() + oy), float(xs.mean() + ox)),
                          cut_label.get(reg, 0) if f(i) != f(j) else 0,
                          own, (b[0] * a, b[1] * a, b[2] * a), deep,
                          cols.get(reg, ()), reg in guide))
    if len(roots) < 2 and not sunk:
        return None, links, ()
    lm = np.zeros(mk.shape, np.int32)
    for i in ids:
        lm[ol == i] = 1 + roots.index(f(i))
    cutm = np.isin(rl, cut) if cut else np.zeros(mk.shape, bool)
    gone = np.isin(rl, sorted(sunk)) if sunk else np.zeros(mk.shape, bool)
    free = mk & ~keep & ~cutm & ~gone
    near_i = ndi.distance_transform_edt(lm == 0, return_distances=False, return_indices=True)
    near = lm[near_i[0], near_i[1]]
    lm[free] = near[free]
    for reg, lab in cut_label.items():
        lm[rl == reg] = lab
    lm[~mk | gone] = 0
    return (lm[pad:pad + mask.shape[0], pad:pad + mask.shape[1]], links,
            tuple(sorted({1 + roots.index(f(i)) for i in nodes})))

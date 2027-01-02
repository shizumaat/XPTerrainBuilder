"""ONE MAP OF UNDERSIDES WHERE THE AUTHOR SHAPED NO GROUND (owner RULINGS
2026-12-21c): the pack's models outside its authored ground, drawn from below
onto one grid.  No object is told from another, grouped, seated or moved.

A model there is placed at a height over the ground at its own origin, so all
heights of the map are over ONE level its connected area has yet to be given
(:func:`with_pads`).  Per cell the map keeps what our ground must stay under;
per area, the plan that stands on the level itself and the origins that have
to lie on it.

Nothing here names an airport, a pack or a resource.
"""
from __future__ import annotations

import contextlib
import contextvars
import dataclasses as _dc
import functools
import math
import os
import typing as _t
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import shapely
from scipy import ndimage, sparse
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from scipy.spatial.distance import cdist
from shapely import ops

from ..geom.authored_ground import (
    STEP_M,
    Ground,
    Shape,
    ground_fit,
    is_sunken,
    on_triangles,
)
from ..geom.fixed_overlay import canonical_union, fixed_difference
from ..geom.parts import areal_part, hole_free_parts, parts_met, polygon_parts_with_area
from ..geom.place_matrix import anchor_at, place
from ..geom.plane_groups import BEND_M, inside, plane_parts
from ..law.tables import ground_fit_figures, storey_m
from ..model.placement import KIND_MSL, KIND_ON_GROUND
from .dsf_rows import ON_TERRAIN, placement_rows
from .obj8 import ObjGeometry, parse_obj8, solid_components, stand_in
from .pack_trees import flat_trees
from .pool import map_files
from .road_ways import low_roads, off_ground
from .wall_sides import side_ground

__all__ = ["Area", "among", "drawn_low", "floor_pads", "floors_of", "ground_model", "on_columns",
           "on_roads", "one_level", "read_once", "under_tracks", "undersides_of",
           "ways_off", "with_lead", "with_pads"]

#: the grid (m), and what a face within this of the level stands on it (m)
CELL_M = 1.0
ON_LEVEL_M = 0.3
#: a model narrower than this follows the ground it stands on, whatever it is
SMALL_M = 8.0
#: an area smaller than this is given no level (m2)
LEAST_M2 = 100.0
#: heights of the map this near are one surface (m)
_SLICE_M = 0.25
#: a face steeper than this is a wall (the least upward part of its normal)
_LEVEL = 0.35
#: a floor is flat to this (the least upward part of its normal), and the next floor of
#: one terraced building is no further up than this (m): over it is a gallery or a canopy
_FLAT, _TERRACE_M = 0.98, 1.0
#: what is lower than this is no building, but a broad floor (m)
_ITEM_H_M = 2.5
#: no fence is higher (m)
_FENCE_M = 4.0
#: what is drawn at one height on less than this is a column's foot, and a level of less
#: is a landing or a kerb, no level (m2)
_FLOOR_M2, _LANDING_M2 = 9.0, 40.0
#: a triangle smaller than this in plan says no height beside it (m2)
_GRAIN_M2 = 0.01
#: no level is this high: from here on the number of a ramp
_RAMP = 1e6
#: the least points of a seam with the author's ground that say a level
_SEAM_POINTS = 12
#: two points this near are one (m)
_SAME_M = 0.1
#: a slice of the map smaller than this holds no ground down (m2)
_SPECK_M2 = 4.0
#: an underside this far over the survey (m) asks nothing of ground that is
#: never over the survey there
_FAR_M = 1.0
#: a point's kind: of a face seen from above, from below, of a wall
_UP, _DOWN, _FOOT = 0, 1, 2
#: the structure of a shape of ours no structure of the file moves
_NONE = -1
#: threads the plans of the map are drawn on (GEOS runs outside the lock)
_PLAN_THREADS = 8


class Area(_t.NamedTuple):
    """One connected area of the map, heights over its own level."""

    #: the plan that stands on the level (floors and wall feet, filled)
    stands: _t.Any
    #: the origins of its models, and which of them have a height of their own
    #: in the pack we write (a group's), so ask no ground at their origin
    origins: np.ndarray
    hung: np.ndarray
    #: ``(height, plan)``: what our ground stays under
    over: tuple[tuple[float, _t.Any], ...]
    #: the height of the author's ground its faces at the level come within
    #: the object pad of, and the structure of that ground; ``None``: none
    level: "float | None" = None
    structure: int = 0
    #: of that contact: the share that agrees, its points, his lowest, highest
    contact: tuple = ()
    #: how far under the level every model on it reaches there (m)
    sunk: float = 0.0
    #: the feet of the walls round it, ``(x, y, height)``, where one model stands
    #: on it (:func:`_wall_feet`)
    feet: "np.ndarray | tuple" = ()
    #: per origin its model in the pack, ``(DSF, the rows its files are drawn by, metres over
    #: the ground there)``; ``None``: at a height of the file's; no row: it drives a path
    #: laid on the terrain, and stays on it
    rows: tuple = ()


#: what :func:`read_once` holds: per question and file its answer (``None``: nothing is kept)
_KEPT: contextvars.ContextVar = contextvars.ContextVar("models read once", default=None)


@contextlib.contextmanager
def read_once() -> _t.Iterator[None]:
    """Within it :func:`ground_model` reads a file once in this process, whoever asks: a
    build with one worker read each model of KPHX up to four times.  (The workers of a
    pool keep nothing: their pool ends with its question.)"""
    was = _KEPT.set({})
    try:
        yield
    finally:
        _KEPT.reset(was)


def _once(fn: _t.Callable, path: str) -> _t.Any:
    if (kept := _KEPT.get()) is None:
        return fn(path)
    if (fn, path) not in kept:
        kept[fn, path] = fn(path)
    return kept[fn, path]


def _at_rest(path: str) -> "ObjGeometry | None":
    """The model at rest; ``None``: a plant."""
    if flat_trees(path) is not None:
        return None
    g = parse_obj8(path, at_rest=True)
    # (its corners alone, not the whole table they are three columns of)
    return _dc.replace(g, vertices=np.ascontiguousarray(g.vertices))


def ground_model(path: "str | tuple[str, tuple[int, ...]]", afar: bool = False
                 ) -> "ObjGeometry | None":
    """THE ONE DOOR by which a model of the pack may say anything of the ground: its
    geometry at rest; ``None`` for one that does not parse, a plant (``pack_trees.
    flat_trees``: it follows our ground, docs/SEATING-CONTRACT.md) and, but with
    ``afar``, a stand-in drawn from afar alone.  With the numbers of parts beside its path
    (``Ground.file``) it is the model without those.  MEASURED 3S7 45.6982,-123.9296: 868
    rows of bushes had 880 pads of the 883."""
    if not isinstance(path, str):
        if (g := ground_model(path[0], afar)) is None:
            return None
        parts = solid_components(g)
        on = np.ones(len(g.solid), bool)
        on[np.concatenate([parts[k].idx for k in path[1]])] = False
        return _dc.replace(g, solid=g.solid[on], **{
            k: v[on] if len(v) else v for k in ("hardness", "animated", "under_terrain")
            for v in [getattr(g, k)]})
    try:
        return None if not afar and _once(stand_in, path) else _once(_at_rest, path)
    except (OSError, ValueError, IndexError):
        return None


class _Survey(_t.NamedTuple):
    """The survey over a model, in its axes, as the ground of ``wall_sides``."""

    of: _t.Callable

    def z_many(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return self.of(np.c_[x, y])


def _is_ground(h: float, stands: float, survey: _t.Callable[[], float], storey: float) -> bool:
    """IS THE GROUND THERE?  Whether it is at the height ``h`` a model is drawn at: within a
    ``storey`` of the height the pack ``stands`` it at, or where the ``survey`` is, within a
    storey of ``h`` and nearer to it than to that height."""
    return abs(h - stands) <= storey or (
        abs((at := survey()) - h) < min(abs(at - stands), storey))


def _meets(wall: np.ndarray, plan: np.ndarray, way: float) -> np.ndarray:
    """Per cell whether the ray the ``way`` (radians) meets a ``wall`` before it leaves the
    ``plan``."""
    u, v = math.cos(way), math.sin(way)
    if turned := abs(u) < abs(v):
        wall, plan, u, v = wall.T, plan.T, v, u
    if back := u < 0.0:
        wall, plan = wall[::-1], plan[::-1]
    # (every ray crosses the rows by one pattern of steps aside)
    aside = np.diff(np.round(np.arange(len(plan)) * v / abs(u)).astype(int))
    got = np.zeros((len(plan), plan.shape[1] + 2), bool)
    for i in range(len(plan) - 2, -1, -1):
        o = 1 + aside[i]
        got[i, 1:-1] = got[i + 1, o:o + plan.shape[1]]
        got[i, 1:-1] = np.pad(wall[i + 1], 1)[o:o + plan.shape[1]] | got[i, 1:-1]
        got[i, 1:-1] &= plan[i] | wall[i]
    got = got[:, 1:-1]
    got = got[::-1] if back else got
    return got.T if turned else got


def _enclosed(wall: np.ndarray, plan: np.ndarray, turn: float) -> np.ndarray:
    """THE FLOOR OF A BUILDING DRAWN WITH WALLS ALONE (docs/SEATING-CONTRACT.md: one pad per
    level): the cells of ``plan`` its walls on the ground stand round, of eight ways along,
    across and between its main walls (``turn``) most, and one at least of either two
    opposite ones along and across.  So a hall is whole to its open door, a canopy before
    the wall is none of it, and what a road passes through is open.  MEASURED HECA: 1,834 of
    2,777 pads were strips along such walls, broken at each door."""
    # (nor do the posts and plants under a canopy stand round what is there: MEASURED KBIL
    # 45.804399,-108.537201, 8 m before the terminal's front)
    run, _n = ndimage.label(wall, np.ones((3, 3)))
    wall = np.array([False, *(2.0 * CELL_M * max(i.stop - i.start, j.stop - j.start) > SMALL_M
                              for i, j in ndimage.find_objects(run))])[run]
    # (no ray slips between two cells corner to corner)
    wall[1:, :-1] |= wall[:-1, :-1] & wall[1:, 1:]
    wall[1:, 1:] |= wall[:-1, 1:] & wall[1:, :-1]
    met = np.array([_meets(wall, plan, turn + k * math.pi / 4.0) for k in range(8)])
    return plan & (met.sum(0) > 4) & (met[0] | met[4]) & (met[2] | met[6])


def _main_ways(e: np.ndarray, of: np.ndarray, n: int) -> np.ndarray:
    """Per piece the way most of its walls' edges ``e``, each of the piece ``of``, run."""
    d = (e[:, 1] - e[:, 0])[:, [0, 2]] @ (1.0, 1j)
    d = d ** 4 / np.maximum(np.abs(d), 1e-9) ** 3
    return np.angle(np.bincount(of, d.real, n) + 1j * np.bincount(of, d.imag, n)) / 4.0


def floors_of(t: np.ndarray, survey: _t.Callable, storey: float, lot: float,
              wall: float = 0.0, stands: float = 0.0, bank: float = 0.0
              ) -> tuple[list[tuple[_t.Any, "float | np.ndarray"]], np.ndarray, list]:
    """``(floors, feet, drawn)`` of one model's solid triangles ``t`` over its own zero, in its
    own axes: the plans it stands on the ground with, each with its level, per cell
    along their outer edge ``(x, z, height)`` the foot of the wall there, and the plan of
    each floor before it is laid on to its walls (:func:`_enclosed`).

    A floor steeper than a ``lot`` may be is a RAMP from one level to another, with its
    own triangles ``(x, z, height)`` for a level, the lowest there alone (MEASURED KATL
    33.641512,-84.415051: a garage's decks one over the other, our ground 24 m up on the
    highest; KMSO 46.919811,-114.084779: 53 m at 7.5 % down to a yard, read as one floor
    with it at their middle: a pit 3 m deep under the ramp's head, the yard's floor 1 m
    under the ground).

    Per cell the lowest floor, else the foot of a wall with none by it.  Those at or
    under the zero (with none, the lowest) are on the ground, and from each what lies no
    more than :data:`_TERRACE_M` over it: a terraced building has a level per floor
    (MEASURED KBIL 45.8044,-108.5372: five, 2.6 m apart, on a hillside; its gallery on
    columns 2.4 m over the next one is none).  What is more than a ``storey`` from the
    height the pack ``stands`` it at is on the ground where the ``survey`` (over the zero,
    by the model's own x and z) is within a storey of it and nearer to it than to that
    height: floors, wall feet and the far end of a ramp; and so is what lies lower with over
    half of its plan open to the sky, which our ground would hide (KLAX 33.941249,-118.378706:
    a railway's trench, walls and beams alone); and what stands on the upper side of a step
    the survey blurs: past the blur the ground is there on one side, and under it already
    over the lower one (GEML 35.273535,-2.952199: a wall's top; under KATL's bridges the
    survey is no higher than at either side).  A garage's deck against a hillside, level with
    the ground above it, is read as ground too.  Else it is a cellar, a foundation or a deck
    (MEASURED SPJC -12.031057,-77.113781: a road's side walls drawn 9 m into level
    ground were pits; KBUR 34.195452,-118.353234: a canopy's roof was ground; KATL
    33.645029,-84.449953: a bridge the pack hangs 8.5 m up).  A model that has nothing on
    the ground but the feet of walls, each no wider than a ``wall``, has no floor: they are
    its foundation, drawn into the ground under its zero (RULINGS 2026-09-10af; MEASURED KATL
    33.638654,-84.417116: an apron's wall read as a floor, fitted to the survey 18 m up)."""
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    up = np.abs(n[:, 1]) / np.maximum(np.linalg.norm(n, axis=1), 1e-9)
    # (a slope no steeper than a ``bank`` is drawn from the zero down into a cut; over the
    # zero it is a roof.  MEASURED LFLL 45.721434,5.075121: slopes of 21 to 45 % down to a
    # railway were no floor, and filled level)
    lies = (up >= _FLAT) | (up >= math.cos(math.atan(bank))) & (
        t[:, :, 1].max(1) <= ON_LEVEL_M) & (t[:, :, 1].min(1) < -ON_LEVEL_M)
    flat = t[lies]
    p = _spread(flat, _UP, np.arange(len(flat)))
    p, of_face = p[:, :3], p[:, 4].astype(int)
    slopes = up[lies] < math.cos(math.atan(lot))
    e = t[up <= _LEVEL][:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2, 3)
    reps = np.clip(np.ceil(2.0 * np.hypot(*(e[:, 1] - e[:, 0])[:, [0, 2]].T)).astype(int), 1, 2000)
    of = np.repeat(np.arange(len(e)), reps + 1)
    at = (np.arange(len(of)) - np.repeat(np.cumsum(reps + 1) - reps - 1, reps + 1)) / reps[of]
    w = e[of, 0] + at[:, None] * (e[of, 1] - e[of, 0])
    both = np.concatenate([p, w])
    if not len(both):
        return [], np.zeros((0, 3)), []
    corner = both[:, [0, 2]].min(0) - 4.0 * CELL_M
    size = tuple(np.ceil((both[:, [0, 2]].max(0) - corner) / CELL_M).astype(int) + 4)

    def lowest(q: np.ndarray) -> np.ndarray:
        z = np.full(size, np.inf)
        k = np.floor((q[:, [0, 2]] - corner) / CELL_M).astype(int)
        # (a roof goes out past the floors and walls the grid is laid on: MEASURED KLAX, it failed)
        on = ((k >= 0) & (k < size)).all(1)
        np.minimum.at(z, tuple(k[on].T), q[on, 1])
        return z
    #: per cell the highest face that is no wall
    cover = -lowest(_spread(t[up > _LEVEL] * (1, -1, 1), _UP))
    # (a bank is open to the sky: what is steep under another face is the underside of a deck.
    # MEASURED LOWS 47.8022,13.0425)
    open_ = (up[lies] >= _FLAT)[of_face] | (p[:, 1] + _TERRACE_M >= cover[
        tuple(((p[:, [0, 2]] - corner) / CELL_M).astype(int).T)])
    p, of_face = p[open_], of_face[open_]
    leans = slopes[of_face]
    floor, foot = lowest(p), lowest(w)
    # ONLY A BUILDING HAS A FLOOR (owner 2026-12-31: most other objects just sit on the
    # graded pavement or terrain): of the things a model draws, none where it is narrow, for
    # one as low as a car, or no wider than a wall; a broad low one may be a hall's floor or a
    # ramp, drawn alone.  (As high as it is within two cells: a fence down a hill.)
    roofed = np.isfinite(cover)
    top = np.maximum(np.where(roofed, cover, -np.inf), -lowest(w * (1, -1, 1)))
    piece, n_ = ndimage.label(np.isfinite(top) | np.isfinite(floor), np.ones((3, 3)))
    all_ = np.arange(n_ + 1)
    tall = ndimage.maximum(ndimage.maximum_filter(top, 5) + ndimage.maximum_filter(
        -np.fmin(floor, foot), 5), piece, all_)
    # (walls higher than a fence hold what is between them: a trench, the shell of a hall
    # whose roof is another file's.  MEASURED KBIL 45.803604,-108.552907)
    full = ndimage.binary_fill_holes((tall > _FENCE_M)[piece] & (piece > 0)) | (piece > 0)
    # (as wide as it is there: MEASURED HECA, a fence round an airport with a booth in it)
    half = np.where(tall < _ITEM_H_M, SMALL_M, wall + 2.5 * CELL_M)[piece] / (2.0 * CELL_M)
    body = ndimage.distance_transform_edt(full) >= half
    item = ndimage.distance_transform_edt(~body) > 1.5 * half if body.any() else ~body
    floor[item] = foot[item] = np.inf

    def ground(i: np.ndarray, j: np.ndarray) -> float:
        """The survey over the cells ``i, j``."""
        return float(np.nanmedian(survey(corner + CELL_M * (np.c_[i, j] + 0.5))))

    def seen(i: np.ndarray, j: np.ndarray, h: np.ndarray) -> bool:
        """Whether over half of the cells ``i, j`` has nothing of the model over its floor ``h``."""
        return len(i) * CELL_M ** 2 >= _LANDING_M2 and 2 * (
            cover[i, j] <= h + _TERRACE_M).sum() > len(i)

    # (deep: under the ground, which is at its zero or where the pack stands it, whichever the
    # survey is nearer to.  MEASURED KMCI 39.299808,-94.718064, a model hung 8.5 m up: the
    # foundation of a ramp was dug out 4 m, as seen as its deck; LFPG 49.013597,2.544319, the
    # pack 13 m under the survey: a cellar's floor was ground)
    solid = np.nonzero(np.isfinite(floor) | np.isfinite(foot))
    base = min((stands, 0.0), key=lambda h: abs(ground(*solid) - h)) if stands else 0.0
    sky = np.zeros(size, bool)          # (the deep floors that are seen, each as one)
    if (deep := floor < base - storey).any():
        lab, _k = ndimage.label(deep)
        higher = lowest(p[p[:, 1] >= base - storey])
        for m, at_ in enumerate(ndimage.find_objects(lab), 1):
            i, j = (q + s.start for q, s in zip(np.nonzero(lab[at_] == m), at_, strict=True))
            # (the floor over a cellar: of what is not open to the sky, where it lies under
            # another.  MEASURED LFLL 45.720696,5.076972: a road 5.5 m down through a forecourt
            # and 45.720705,5.077781, its light well, were filled level with it)
            sky[i, j] = seen(i, j, floor[i, j])
            if not sky[i[0], j[0]] and is_sunken(
                    np.median(floor[i, j]) - base, ground(i, j) - base, storey):
                # (and its rim, a cell or two that the roof inside the walls leaves open.  MEASURED
                # KSEA 47.448439,-122.302288: a concourse's cellar was dug out 9 m by its rim)
                well = np.zeros(lab[at_].shape, bool)
                well[i - at_[0].start, j - at_[1].start] = cover[i, j] <= floor[i, j] + _TERRACE_M
                # (not the low end of a slope up out of it, which then is a ramp down to nothing.
                # MEASURED CYYZ 43.687095,-79.614257, KATL 33.640984,-84.424890: pits, 3 m)
                if floor[i, j].max() < base - storey - _TERRACE_M:
                    well = ndimage.binary_opening(well, np.ones((3, 3)))
                i, j = (q + s.start for q, s in zip(
                    np.nonzero((lab[at_] == m) & ~well), at_, strict=True))
                floor[i, j] = higher[i, j]
                foot[i, j] = np.where(foot[i, j] < base - storey, np.inf, foot[i, j])

    def there(h: float, at_: float) -> bool:
        """Whether the ground, the survey ``at_`` there, is at the height ``h`` of the model."""
        return _is_ground(h, stands, lambda: at_, storey)

    z = np.where(floor <= foot + _TERRACE_M, floor, foot)
    known = np.isfinite(z)
    cell = tuple(((p[:, [0, 2]] - corner) / CELL_M).astype(int).T)
    here = p[:, 1] <= z[cell] + _SAME_M
    leaning = np.zeros(size, bool)
    for of_it in (True, False):         # (a level floor in the cell is the ground there)
        leaning[tuple(q[here & (leans == of_it)] for q in cell)] = of_it
    banks = np.zeros(size, bool)
    banks[tuple(q[here & (up[lies] < _FLAT)[of_face]] for q in cell)] = True
    ramps, steep = ndimage.label(leaning)
    for m, at_ in enumerate(ndimage.find_objects(ramps), 1):
        on_it = ramps[at_] == m
        if on_it.sum() * CELL_M ** 2 < _LANDING_M2 or np.ptp(z[at_][on_it]) <= ON_LEVEL_M:
            ramps[at_][on_it] = 0
    num = np.arange(z.size).reshape(size)
    a = np.concatenate([num[:-1].ravel(), num[:, :-1].ravel()])
    b = np.concatenate([num[1:].ravel(), num[:, 1:].ravel()])
    h, r = z.ravel(), ramps.ravel()
    with np.errstate(invalid="ignore"):
        one = (np.abs(h[a] - h[b]) <= _SAME_M) | (r[a] > 0)
    one &= r[a] == r[b]
    _n, lab = connected_components(sparse.coo_matrix(
        (np.ones(int(one.sum())), (a[one], b[one])), shape=(z.size,) * 2), directed=False)
    lab = lab.reshape(size)
    count = np.bincount(lab[known], minlength=_n)
    big = np.flatnonzero(count * CELL_M ** 2 >= _FLOOR_M2)
    if not len(big):
        return [], np.zeros((0, 3)), []
    level, cells = np.full(_n, np.nan), {}
    named, high = lab[known], z[known]    # (once: per floor it took MMUN over ten minutes)
    order = np.argsort(named, kind="stable")
    for q in np.split(order, np.flatnonzero(np.diff(named[order])) + 1):
        if count[named[q[0]]] * CELL_M ** 2 >= _FLOOR_M2:
            level[named[q[0]]], cells[int(named[q[0]])] = np.median(high[q]), q
    lab = np.where(known & np.isin(lab, big), lab, -1)
    pairs = np.concatenate([np.c_[q[d:].ravel(), q[:-d].ravel()]
                            for q in (lab, lab.T) for d in (1, 2, 3)])
    pairs = np.unique(np.sort(pairs[(pairs >= 0).all(1) & (pairs[:, 0] != pairs[:, 1])]), axis=0)
    next_to = pairs
    pairs = pairs[np.abs(level[pairs[:, 0]] - level[pairs[:, 1]]) <= _TERRACE_M]
    at_known, on_ramp = np.nonzero(known), ramps[known]

    def reached(ok: _t.Callable) -> set[int]:
        """The floors at or under the zero that are ``ok``, and what steps up from them."""
        on: set[int] = set()
        more = {int(k) for k in big if level[k] <= ON_LEVEL_M} or {int(big[np.argmin(level[big])])}
        while more := {k for k in more - on if ok(k)}:
            on |= more
            more = {int(q) for a_, b_ in pairs for q, r in ((a_, b_), (b_, a_)) if int(r) in more}
        return on
    drawn = reached(lambda k: True)
    # (each scan of the grid is made once for all floors: LOWS has thousands on 4 km2)
    #: which floors are drawn, no feet of walls alone
    faced = 2 * np.bincount(lab[(lab >= 0) & (floor <= foot + _TERRACE_M)], minlength=_n) > count
    first = np.zeros(_n + 1, int)       # (the last: no floor)
    first[lab.ravel()[::-1]] = np.arange(lab.size)[::-1]
    mine = np.isin(lab, list(drawn))

    def closed(q: np.ndarray) -> np.ndarray:
        return ndimage.binary_fill_holes(ndimage.binary_closing(np.pad(q, 2), iterations=2)
                                         )[2:-2, 2:-2]
    whole = closed(mine)
    near = ndimage.distance_transform_edt(~mine, return_distances=False, return_indices=True)
    of_ = np.where(whole, lab[tuple(near)], -1)

    @functools.lru_cache(maxsize=None)
    def stood(k: int) -> bool:
        """Whether floor ``k`` is :func:`there`, a ramp where it is furthest from the zero;
        or low and :func:`seen`; or high, at the upper side of a step the survey blurs."""
        q, h = cells[k], level[k]
        if on_ramp[q[0]]:
            h = high[q][np.argmax(np.abs(high[q] - stands))]
            q = q[np.abs(high[q] - h) <= _TERRACE_M]
        ij = [i[q] for i in at_known]
        # (a bank leads down to a floor; with none as low beside it, it is the skirt of a yard,
        # drawn into the ground.  MEASURED KMCI 39.293682,-94.692479: a ditch 3 m deep round it)
        if 2 * banks[tuple(ij)].sum() > len(q) and not any(
                b != k and faced[b] and level[b] <= h + _TERRACE_M
                for b in next_to[(next_to == k).any(1)].ravel()):
            return False
        if there(h, at_ := ground(*ij)):
            return True
        if h < at_:
            i, j = np.nonzero(whole & (of_ == k))
            return h < stands and (2 * sky[tuple(ij)].sum() > len(q) or seen(
                i, j, np.where(lab[i, j] == k, z[i, j], level[k])))
        plan = np.zeros(size, bool)
        plan[tuple(ij)] = True
        sides = (side_ground(_Survey(survey), q, h - at_) for q in
                 polygon_parts_with_area(_cells(plan, corner).simplify(0.75 * CELL_M)))
        return any(at_ - low > ON_LEVEL_M and there(h, high) for low, high in sides)

    if not (on := reached(stood)):
        return [], np.zeros((0, 3)), []
    ramp = {k: ramps.flat[first[k]] for k in on if ramps.flat[first[k]]}
    whole &= np.isin(of_, list(on))     # (and what is filled beside one that is off the ground)
    mine &= whole
    of_[~whole] = -1
    rim = whole & ~ndimage.binary_erosion(np.pad(whole, 1), iterations=2)[1:-1, 1:-1]
    feet = rim & np.isfinite(foot)
    # (the ground is at the foot of the wall outside, not at the floor in it: MEASURED
    # KBIL 45.8039,-108.5427, a loading dock's floor 1 m up)
    lowered: set[int] = set()
    order = np.argsort(of_[feet], kind="stable")
    beside, down = of_[feet][order], foot[feet][order]
    at_foot = [i[order] for i in np.nonzero(feet)]
    for q in np.split(np.arange(len(order)), np.flatnonzero(np.diff(beside)) + 1):
        if len(q) and (k := int(beside[q[0]])) not in ramp and (
                h := np.median(down[q])) < level[k] and there(
                    h, ground(*(i[q] for i in at_foot))):
            level[k] = h
            lowered.add(k)
    # (one that climbs a storey, however gently, has no one level: off its middle's it is a
    # ramp too.  MEASURED LFLL 45.69644,5.07201: a railway at 0.8 %, 4.6 m over ours)
    # Where it climbs off the ground under a deck or a roof of the model it is the underside of
    # a bridge, and no ground is there.  MEASURED CYYZ 43.686323,-79.613164 and KMCI
    # 39.310552,-94.703344: a garage's footbridge and a road up to a bridge stood on mounds of
    # ours up to 6 m high.  One open to the sky has nothing else under it: LFLL
    # 45.736718,5.078120, a railway 5 m up)
    gentle, off = np.zeros(size, bool), np.zeros(size, bool)
    for k in on - ramp.keys() - lowered:
        if np.ptp(high[q := cells[k]]) > storey:
            q = q[np.abs(high[q] - level[k]) > ON_LEVEL_M]
            ij = tuple(i[q] for i in at_known)
            gentle[ij] = True
            off[ij] = (cover[ij] > high[q] + _TERRACE_M) & (high[q] > np.maximum(
                level[k], survey(corner + CELL_M * (np.transpose(ij) + 0.5)) + _TERRACE_M))

    def parts_of(q: np.ndarray) -> np.ndarray:
        """The parts of the cells ``q``, numbered, each as large as a landing."""
        parts, _ = ndimage.label(q)
        return np.where(np.bincount(parts.ravel())[parts] * CELL_M ** 2 < _LANDING_M2, 0, parts)
    off = parts_of(off) > 0
    parts = parts_of(gentle & ~off)
    ramps = np.where(parts > 0, parts + steep, ramps)
    off = whole & off[tuple(near)]
    whole &= ~off
    parts = np.where(whole, parts[tuple(near)], 0)
    # (one floor however many rooms it is drawn as: the largest first)
    levels: list[float] = []
    size_of = np.bincount(of_[whole], minlength=_n)
    for k in sorted(on - ramp.keys(), key=lambda k: -size_of[k]):
        same = [q for q in levels if abs(q - level[k]) <= ON_LEVEL_M]
        if not same:
            levels.append(float(level[k]))
        level[k] = same[0] if same else level[k]
    area = {q: sum(size_of[k] for k in on if level[k] == q) * CELL_M ** 2 for q in levels}
    levels = [q for q in levels if area[q] >= min(_LANDING_M2, max(area.values()))]
    flat_on = whole & np.isin(level[of_], levels) & ~np.isin(of_, list(ramp))
    for k in sorted(ramp):              # (each a floor of its own, under no level's name)
        level[k] = _RAMP + k
        levels.append(level[k])
    kept = whole & np.isin(level[of_], levels)

    def wide(q: np.ndarray) -> float:
        """How wide the plan ``q`` is: its middle is half that from its edge."""
        return 2.0 * CELL_M * float(ndimage.distance_transform_edt(np.pad(q, 1)).max())
    # (walls alone, none further apart than one is thick, a cell more each side as drawn)
    bare = not ramp and not (mine & (floor <= foot + _TERRACE_M)).any() and (
        wide(kept) <= wall + 2.0 * CELL_M)
    near = ndimage.distance_transform_edt(~kept, return_distances=False, return_indices=True)
    read = own = np.where(whole, level[of_[tuple(near)]], np.nan)
    if flat_on.any():
        # (the levels are read; now each is as wide as the walls that stand on it enclose)
        near = ndimage.distance_transform_edt(~flat_on, return_distances=False, return_indices=True)
        at_level = level[of_[tuple(near)]]
        inside = np.zeros(size, bool)
        turn = _main_ways(e, piece[tuple(((e.mean(1)[:, [0, 2]] - corner) / CELL_M
                                          ).astype(int).T)], n_ + 1)
        for m, at_ in enumerate(ndimage.find_objects(piece), 1):
            one_, level_ = piece[at_] == m, at_level[at_]
            # (each level by its own walls: MEASURED KMSO 46.919701,-114.084888, the apron
            # outside a yard 4.5 m down was its floor)
            for h in np.unique(level_[flat_on[at_] & one_]):
                inside[at_] |= (level_ == h) & _enclosed(
                    one_ & (foot[at_] <= h + _TERRACE_M), one_ & roofed[at_], turn[m])
        more = ndimage.binary_fill_holes(flat_on | inside) & ~(whole | off | banks) & (
            inside | ~roofed)
        # (on from a floor, never one of its own: MEASURED HECA 30.129184,31.400886, between
        # the two walls of a ramp's foot, the road at it 11 m up)
        on_from, _ = ndimage.label(flat_on | more)
        more &= np.isin(on_from, on_from[flat_on])
        # (a wall before a building, on from its corner, is no floor of it)
        built = np.bincount(piece[whole | more], minlength=n_ + 1) * 2 >= np.bincount(piece.ravel())
        only = (built[piece] & (piece > 0) & flat_on & ~(floor <= foot + _TERRACE_M)
                & ~ndimage.binary_dilation(inside))
        whole = (whole | more) & ~only
        own = np.where(more, at_level, np.where(only, np.nan, own))
        rim = whole & ~ndimage.binary_erosion(np.pad(whole, 1), iterations=2)[1:-1, 1:-1]
        feet = rim & np.isfinite(foot)
    # (... are a building where they stand round as much as a model has a level for, 8 m:
    # MEASURED KMSO 46.911529,-114.092302, a tower 36 m high, 3 m in the ground at one side;
    # not so the legs of a walkway: KCOS 38.797302,-104.699371)
    if bare and wide(whole) < SMALL_M:
        return [], np.zeros((0, 3)), []

    if parts.any():                     # (each part as wide as it is, at its own heights)
        ramp |= {_n + m: m + steep for m in np.unique(parts[parts > 0]).tolist()}
        own, read = (np.where((parts > 0) & np.isfinite(q), _RAMP + _n + parts, q)
                     for q in (own, read))
        levels = np.unique(own[np.isfinite(own)]).tolist()

    def laid(own: np.ndarray) -> np.ndarray:
        named = np.zeros(size, int)
        on = np.isfinite(own)
        named[on] = 1 + np.searchsorted(ranked := np.unique(levels), own[on])
        of_level = {q: w or np.s_[:0, :0] for q, w in zip(
            ranked.tolist(), ndimage.find_objects(named, len(ranked)), strict=True)}
        return shapely.coverage_simplify([_cells(own[of_level[q]] == q, corner, of_level[q])
                                          for q in levels], 0.75 * CELL_M)
    plans = laid(own)
    drawn = plans if read is own else laid(read)
    i, j = np.nonzero(feet & (foot <= own + _TERRACE_M) & (own < _RAMP))
    lean = flat[:, :, [0, 2, 1]]
    grain = shapely.area(shapely.polygons(lean[:, :, :2])) <= _GRAIN_M2
    low_there = np.abs(p[:, 1] - floor[cell]) <= _TERRACE_M

    def surface(m: int) -> np.ndarray:
        """The leaning faces that are the lowest over most of what they cover of ramp ``m``."""
        on_it = ramps[cell] == m
        all_, low = (np.bincount(of_face[q], minlength=len(flat))
                     for q in (on_it, on_it & low_there))
        return lean[(slopes | (m > steep)) & ~grain & (2 * low > all_)]
    out = [(shapely.make_valid(q), round(v, 3) if v < _RAMP else surface(ramp[int(v - _RAMP)]),
            shapely.make_valid(was)) for q, v, was in zip(plans, levels, drawn, strict=True)]
    return [f[:2] for f in out if np.size(f[1])], np.c_[
        corner + CELL_M * (np.c_[i, j] + 0.5), foot[i, j]], [f[2] for f in out if np.size(f[1])]


def drawn_low(floors: _t.Sequence[tuple[_t.Any, "float | np.ndarray"]], storey: float
              ) -> list[bool]:
    """Which of the ``floors`` of :func:`floors_of` are drawn over ground cut for them: a
    ramp down from the zero, the level it leads to, and what lies a ``storey`` or more
    under the zero.  Any other floor stands at the aprons round it, which our ground under
    it is level with (MEASURED KBIL 45.8040,-108.5380: terraces 0.6-2.5 m down, whose
    aprons went down with them)."""
    ramps = [(q, float(h[..., 2].min())) for q, h in floors
             if np.ndim(h) and h[..., 2].min() < -ON_LEVEL_M]
    return [any(q is r for r, _z in ramps) if np.ndim(h) else h < -storey or (
        h < -ON_LEVEL_M and any(abs(h - z) <= ON_LEVEL_M and q.distance(r) <= CELL_M
                                for r, z in ramps)) for q, h in floors]


def _at_head(plan, h: np.ndarray) -> list:
    """The ``plan`` of a ramp (its triangles ``h``) in two where it is :data:`_SAME_M`
    under the zero: the head, in which our ground leaves the apron's level, and the rest."""
    a, b = (h[:, q].reshape(-1, 3) for q in ([0, 1, 2], [1, 2, 0]))
    da, db = a[:, 2] + _SAME_M, b[:, 2] + _SAME_M
    k = da * db < 0.0
    if not k.any():
        return [plan]
    p = (a + (b - a) * (da / np.where(k, da - db, 1.0))[:, None])[k, :2]
    i, j = np.unravel_index(np.argmax(cdist(p, p)), (len(p),) * 2)
    if (wide := np.hypot(*(p[j] - p[i]))) < CELL_M:
        return [plan]
    along = (p[j] - p[i]) / wide
    up = np.array([-along[1], along[0]])
    top = h.reshape(-1, 3)[h[:, :, 2].ravel() > -_SAME_M, :2]
    up = up if np.median((top - p[i]) @ up) > 0.0 else -up
    line = np.array([p[i] - along * SMALL_M, p[j] + along * SMALL_M])
    # (no further than the slab's front edge: before it the ground is the apron's)
    front = line + up * ((top - p[i]) @ up).max()
    return [q for r in ops.split(plan, shapely.LineString(line)).geoms
            for q in ops.split(r, shapely.LineString(front)).geoms
            if (np.r_[q.representative_point().coords[0]] - front[0]) @ up < 0.0]


def _ramp_pad(plan, h: np.ndarray, under: float, each: float = SMALL_M) -> Shape:
    """Our ground at the ``plan``, ``under`` the ramp of the triangles ``h``, read along its
    outline ``each`` so many metres."""
    xy = shapely.get_coordinates(plan.exterior.segmentize(each))[:-1]
    z = on_triangles(h, xy)
    z = z - under * np.clip(-z / _SAME_M, 0.0, 1.0)
    return Shape("floor", _NONE, 0, tuple(map(tuple, xy.tolist())),
                 tuple(z.round(3).tolist()), meets="wall")


def _under_bends(plan, h: np.ndarray, under: float, crease: float) -> list[Shape]:
    """:func:`_ramp_pad`, and where that comes up through the ramp, its outline drawn over a
    valley of it, one a plane (``geom/plane_groups.plane_parts``; MEASURED LFLL
    45.702493,5.079625: a basin of 7 ha, 3.5 m over its bottom).  As few as do: the smallest
    first, each goes on with the one it has most edge with where the two in one stay under
    the ramp, and no further than twice what ours lies ``under`` it."""
    def through(s: Shape) -> float:
        ours, his = inside(s, h)
        return float((ours - his).max(initial=-np.inf))
    if through(whole := _ramp_pad(plan, h, under)) <= _SAME_M:
        return [whole]
    parts, rest = plane_parts(plan, h, crease, under, 0.0)
    on = dict(enumerate([*parts, *polygon_parts_with_area(rest)]))
    apart: set[tuple[int, int]] = set()

    def as_one(a: int, b: int):
        """The two in one piece (without a hole: it is cut in two again), if one does."""
        q = canonical_union([on[a], on[b]])
        if (a, b) in apart or q.geom_type != "Polygon" or q.interiors:
            return None
        s = _ramp_pad(q, h, under, BEND_M)
        ours, his = inside(s, h)
        if on[a].area > _SPECK_M2 and (
                through(s) > _SAME_M or (ours < his - 2.0 * under).any()):
            apart.update(((a, b), (b, a)))
            return None
        return q
    more = True
    while more:
        more = False
        for a in sorted(on, key=lambda k: on[k].area):
            edge = {b: on[a].boundary.intersection(on[b].buffer(STEP_M)).length for b in on
                    if b != a and on[b].dwithin(on[a], STEP_M)}
            b, q = next(((b, q) for b in sorted(edge, key=edge.get, reverse=True)
                         for q in [as_one(a, b)] if q is not None), (None, None))
            if q is not None:
                on[max(on) + 1] = q
                del on[a], on[b]
                more = True
                break
    # (every sliver stays: what none covers is a hole in the basin)
    out = [_ramp_pad(p, h, under, BEND_M) for q in on.values() for p in hole_free_parts(q, 0.0)]
    # (or it is no one surface that bends but faces over one another: MEASURED GEML)
    return out if max(map(through, out)) <= _SAME_M else [whole]


def floor_pads(floors: _t.Sequence[tuple[_t.Any, "float | np.ndarray"]], feet: np.ndarray,
               low: _t.Sequence[bool], under: float, crease: float) -> list[Shape]:
    """The ``floors`` of :func:`floors_of`, laid out, as pads (of no structure yet): each
    at its level, and at its corners no lower than the ``feet`` ``(east, north, height)``;
    a ramp at the height of its own triangles, up to the walls beside it.  Our ground lies
    ``under`` one of ``low`` (:func:`drawn_low`), so nothing of the model is under it
    (owner 2026-12-29, MEASURED KMSO 46.919846,-114.084908: slab and ground at one height,
    each through the other); at a ramp's head it is at the zero, and goes down beneath the
    slab's first metres.  A ramp that bends (``crease``) is as many as it takes
    (:func:`_under_bends`)."""
    out, beside = [], cKDTree(feet[:, :2]) if len(feet) else None
    for (plan, h), deep in zip(floors, low, strict=True):
        if np.ndim(h):
            for p in (p for q in (_at_head(plan, h) if deep else [plan])
                      for p in hole_free_parts(q, _SPECK_M2)):
                out += _under_bends(p, h, under, crease) if deep else [_ramp_pad(p, h, 0.0)]
            continue
        h = h - deep * under
        down = np.c_[feet[:, :2], np.clip(feet[:, 2] - h, -_TERRACE_M, 0.0)]
        for p in hole_free_parts(plan, _SPECK_M2):
            xy = shapely.get_coordinates(p.exterior)[:-1]
            z = (h,) * len(xy)
            out.append(Shape("pad", _NONE, 0, tuple(map(tuple, xy.tolist())), z,
                             _to_feet(down, xy, z, beside)))
    return out


def undersides_of(pack_root: str, texts: _t.Mapping[str, str], ground: Ground, to_xy,
                  reach: float, storey: float, thin: _t.Collection = (),
                  paved: _t.Iterable = ()) -> tuple[Area, ...]:
    """The areas of the pack's DSF dumps ``texts`` (by DSF) outside ``ground``.  Models
    are one area where they stand on one patch of ground; what only passes
    overhead joins nothing (MEASURED KPHX: the elevated track made one area of
    hangars and garages 1.5 km apart, 8 m under their ground).  A patch's level
    is the one a model of it moves at with a group (``airport/authored_links``;
    with two it is parted, :func:`_by_level`; a group on one level that has no
    height of his says none, but where it shares a patch with one that has and
    was found off that one's level: MEASURED KPHX's fire station, found 4.7 m
    over the road level, stood on the pad of the garages there), else his
    ground within ``reach``
    (the object pad) of its faces at the level.  A patch of fences and free walls
    alone (``thin``: their rows, ``airport/authored_links``) is no area: they follow
    our ground.  MEASURED KPHX 33.436725,-112.005223: 23 concrete barriers in a
    line had a pad 2.4 m under the ground beside it.  What lies at the level over a road
    of the pack's own is a deck and stands on nothing (:func:`_over_a_road`, ``storey``),
    but under the airport's pavements ``paved`` it is the lid of a tunnel, and ground: a road
    pulls no pavement down (MEASURED ESSA 59.642565,17.921679: an apron 1.3 m low).  The
    survey does not tell them apart, it has bridges in it (LFPO 48.729641,2.369857)."""
    own = ground.plan
    shapely.prepare(own)
    free = {k for k, apart in ground.unstated().items() if apart <= ON_LEVEL_M}
    alone = ground.alone()
    # (of a pack that ships no ground what stands on floors of its own, for what of it
    # hangs over ours: a wall has its two sides, and the rest lies on the ground)
    his = own if ground.stated else None
    pts, origins, of, held, line, row_of = _placed(ground, pack_root, texts, his, to_xy, {
        (p.dsf, r): (p.z, p.group) for p in ground.placed if (
            ground.stated or p.over < np.inf) and (
            not p.fixed or p.group in alone) for r in p.rows}, thin)
    if not len(pts):
        return ()
    hung = np.isfinite(held[:, 0])
    lo = pts[:, :2].min(0) - 2.0 * CELL_M
    size = tuple(np.ceil((pts[:, :2].max(0) + 2.0 * CELL_M - lo) / CELL_M).astype(int) + 1)
    i, j = ((pts[:, :2] - lo) / CELL_M).astype(int).T
    x, y = (lo[k] + CELL_M * (np.arange(size[k]) + 0.5) for k in (0, 1))
    ours = ~shapely.contains_xy(own, *np.meshgrid(x, y, indexing="ij"))
    on = _on_level(pts, of, i, j)
    level = np.zeros(size, bool)
    level[i[on], j[on]] = True
    decks = _over_a_road(pts, i, j, ours, storey)
    if decks.any():
        k, m = np.nonzero(decks)
        decks[k, m] = ~shapely.contains_xy(shapely.union_all(_plans_of(paved)), x[k], y[m])
    level &= ~decks
    on &= level[i, j]
    stands = ndimage.binary_fill_holes(ndimage.binary_closing(np.pad(level, 2), iterations=2)
                                       )[2:-2, 2:-2] & ~decks
    lab, n = ndimage.label(stands, np.ones((3, 3)))
    fl = on & (pts[:, 3] == _UP)
    lab, n = _one_plan(lab, n, of[fl], i[fl], j[fl])
    unsaid = np.isin(held[:, 1], list(free))
    said = np.where(unsaid[:, None], (np.nan, _NONE), held)
    lab, n = _by_level(lab, n, _levels(said)[of], on, pts[:, 2], i, j)
    off = _off_his(lab[i[on], j[on]], held[of[on]], unsaid[of[on]])
    held = np.where(np.isin(held[:, 1], off)[:, None], held, said)
    if off:
        lab, n = _by_level(lab, n, _levels(held)[of], on, pts[:, 2], i, j)
    # each model belongs to the patch most of it stands on, one that stands on
    # none (a deck, a track) to itself
    home = n + 1 + np.arange(len(origins))
    pair, count = np.unique(of[on].astype(np.int64) * (n + 1) + lab[i[on], j[on]],
                            return_counts=True)
    who, where = np.divmod(pair[np.argsort(count, kind="stable")], n + 1)
    home[who[where > 0]] = where[where > 0]         # (the most of its points come last)
    passes = _passing(home, of[on], i[on] * size[1] + j[on], lab, np.isfinite(held[:, 0]))
    home[passes] = n + 1 + passes
    seam = _seam(ground, pts, reach)
    patch = ndimage.find_objects(lab)
    # (a model's points lie together: its patch's are the runs of its models)
    first = np.searchsorted(of, np.arange(len(home) + 1))
    by = np.argsort(home, kind="stable")
    by = by[first[by + 1] > first[by]]
    out = []
    for models in np.split(by, np.flatnonzero(np.diff(home[by])) + 1):
        mine = np.concatenate([np.arange(first[m], first[m + 1]) for m in models])
        k = int(home[of[mine[0]]])
        a, b = i[mine], j[mine]
        box = (slice(a.min(), a.max() + 1), slice(b.min(), b.max() + 1))
        if k <= n:
            box = tuple(slice(min(p.start, q.start), max(p.stop, q.stop))
                        for p, q in zip(box, patch[k - 1], strict=True))
        here = (lab[box] == k) & ours[box]
        z = _held_down(pts[mine], a - box[0].start, b - box[1].start, here.shape,
                       level[box]) if len(mine) else np.full(here.shape, np.inf)
        z[~ours[box]] = np.inf
        if line[models].all() or (here | np.isfinite(z)).sum() * CELL_M ** 2 < LEAST_M2:
            continue
        corner = lo + CELL_M * np.array([p.start for p in box])
        step = np.floor(z / _SLICE_M)
        # (a model that stands on no patch is given no level, but keeps its own)
        at = _level(seam, mine) if k <= n else (None, 0, ())
        known = mine[on[mine] & np.isfinite(held[of[mine], 0])]
        if len(known) and (k <= n or models[0] in passes):
            # (the height most of it stands at, however many models draw it)
            rows, row = np.unique(held[of[known]], axis=0, return_inverse=True)
            h, whose = map(float, rows[np.bincount(row.ravel()).argmax()])
            at = round(h, 3), int(whose), at[2] or (1.0, len(known), h, h)
        there = mine[lab[i[mine], j[mine]] == k] if k <= n else mine[:0]
        foot = np.zeros(len(origins))
        np.minimum.at(foot, of[there], pts[there, 2])
        # (its plans: masks yet, :func:`_plan`)
        out.append(Area((here, corner), origins[home == k], hung[home == k], tuple(
            (float(z[m].min()), (m, corner)) for h in np.unique(step[np.isfinite(step)])
            for m in [step == h]), *at, sunk=-float(foot[home == k].max(initial=-np.inf))
            if len(there) else 0.0, feet=_wall_feet(
                pts[there], origins[of[there]], here, i[there] - box[0].start,
                j[there] - box[1].start, corner) if k <= n else (),
            rows=tuple(row_of[m] for m in np.flatnonzero(home == k))))
    with ThreadPoolExecutor(_PLAN_THREADS) as pool:
        plans = pool.map(lambda q: _plan(*q), [
            q for a in out for q in (a.stands, *(m for _z, m in a.over))])
        return tuple([a._replace(stands=next(plans), over=tuple(
            [(z, next(plans)) for z, _m in a.over])) for a in out])


def _wall_feet(p: np.ndarray, whose: np.ndarray, here: np.ndarray, i, j, corner):
    """``(x, y, z)`` per cell along the edge of the plan ``here``: how far down the
    walls stand there of the one model that has most of that edge, the points ``p``
    of models placed at ``whose`` (a model's files share its origin); none where no
    one has (owner RULINGS 2026-12-21b, no object buried: ground anywhere between
    that foot and the level leaves no wall over it.  MEASURED KMRY: one terminal
    150 m long on an apron that falls 2 m along it, its walls 0.5 m down)."""
    rim = here & ~ndimage.binary_erosion(np.pad(here, 1), iterations=2)[1:-1, 1:-1]
    on = rim[i, j]
    if not on.any():
        return ()
    at = np.unique(np.round(whose[on] / _SAME_M), axis=0, return_inverse=True)[1].ravel()
    cell = i[on] * here.shape[1] + j[on]
    count = np.bincount(np.unique(np.c_[cell, at], axis=0)[:, 1])
    if 2 * count.max() < len(np.unique(cell)):
        return ()
    wall = (at == count.argmax()) & (p[on, 3] == _FOOT)
    cells, back = np.unique(cell[wall], return_inverse=True)
    foot = np.zeros(len(cells))
    np.minimum.at(foot, back.ravel(), p[on, 2][wall])
    return np.c_[corner + CELL_M * (np.c_[np.divmod(cells, here.shape[1])] + 0.5), foot]


def _on_level(pts: np.ndarray, of, i, j) -> np.ndarray:
    """Which points stand on the level: those at it, and a wall's under it
    with more of its model over them (a skirt let into the ground).  A model
    that is itself under the level there lies on lower ground (MEASURED KPHX:
    the walls of a track 5.5 m down carried a pad of ours over its rails); and
    a face on its way down through the level stands on nothing there (the same
    track carried on its walls, where it comes down past its own zero: a pad of
    430 m2 up to its underside, 5.5 m over the road beside it)."""
    stands = pts[:, 4] >= -ON_LEVEL_M
    at = (np.abs(pts[:, 2]) <= ON_LEVEL_M) & stands
    under = np.flatnonzero((pts[:, 3] == _FOOT) & (pts[:, 2] < -ON_LEVEL_M))
    if not len(under):
        return at
    # (only a model with a wall under the level is asked what it has over it)
    sunk = np.zeros(int(of.max()) + 1, bool)
    sunk[of[under]] = True
    over = np.flatnonzero((pts[:, 2] >= -ON_LEVEL_M) & stands & sunk[of])
    rows, cols = int(i.max()) + 3, int(j.max()) + 3
    drawn, key = (((of[k].astype(np.int64) * rows + i[k] + 1) * cols + j[k] + 1)
                  for k in (over, under))
    drawn = np.append(np.unique(drawn), np.iinfo(np.int64).max)
    cells, back = np.unique(key, return_inverse=True)
    near = np.zeros(len(cells), bool)
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            q = cells + a * cols + b
            near |= drawn[np.searchsorted(drawn, q)] == q
    at[under] |= near[back.ravel()]
    return at


def _one_plan(lab: np.ndarray, n: int, of, i, j) -> tuple[np.ndarray, int]:
    """``(lab, n)`` with the patches a model's floor at the level lies on made
    one: it is drawn at one level (MEASURED KPHX: Terminal 4's floor north of
    the patch most of it stands on had no pad, our apron 7 m over it).  A wall
    joins nothing: a track's piers stand where they stand."""
    pair = np.unique(of.astype(np.int64) * (n + 1) + lab[i, j])
    who, where = np.divmod(pair[pair % (n + 1) > 0], n + 1)
    same = np.flatnonzero(who[1:] == who[:-1])
    _k, one = connected_components(sparse.coo_matrix(
        (np.ones(len(same)), (where[same], where[same + 1])), shape=(n + 1, n + 1)), directed=False)
    to = np.zeros(n + 1, int)
    to[1:] = np.unique(one[1:], return_inverse=True)[1].ravel() + 1
    return to[lab], int(to.max())


def _off_his(patch: np.ndarray, held: np.ndarray, unsaid: np.ndarray) -> list[float]:
    """The structures of no height of his (``unsaid``) found off his level
    where they stand: on the patch with a level of his that most of one lies
    on.  Per point on its level the ``patch`` it is in and its model's
    ``held`` (level, structure)."""
    his = ~unsaid & np.isfinite(held[:, 0]) & (patch > 0)
    beside = unsaid & np.isin(patch, np.unique(patch[his]))
    out = []
    for k in np.unique(held[beside, 1]):
        mine = beside & (held[:, 1] == k)
        there = his & (patch == np.bincount(patch[mine]).argmax())
        if abs(np.median(held[mine, 0]) - np.median(held[there, 0])) > ON_LEVEL_M:
            out.append(k)
    return out


def _levels(held: np.ndarray) -> np.ndarray:
    """Per model of ``held`` (level, structure) the number of its level: the
    models of one structure at one height share it; 0: no level of its own."""
    out = np.zeros(len(held), int)
    known = np.flatnonzero(np.isfinite(held[:, 0]))
    if len(known):
        known = known[np.lexsort(held[known].T)]
        z, whose = held[known].T
        out[known] = 1 + np.cumsum(np.r_[0, (np.diff(whose) != 0) | (np.diff(z) > ON_LEVEL_M)])
    return out


def _by_level(lab: np.ndarray, n: int, level, on, z, i, j) -> tuple[np.ndarray, int]:
    """``(lab, n)`` with a patch that models of two known levels stand on
    parted between them, each cell to the one of them drawn lowest over it,
    else to the nearest: a site on two levels has a pad on each (MEASURED KPHX:
    Terminal 4's piers stood 5.6 m over the one pad they shared with the
    garages on the road level under them).  Per point its model's
    ``level`` (0: none), whether it is ``on`` it, ``z`` over it, its cell ``i, j``."""
    many = int(level.max(initial=0)) + 1
    known = level > 0
    level, on, i, j = level[known], on[known], i[known], j[known]
    pair = lab[i, j].astype(np.int64) * many + level
    stand = np.unique(pair[on])
    patch, count = np.unique(stand // many, return_counts=True)
    parted = patch[(patch > 0) & (count > 1)]
    at = np.flatnonzero(np.isin(pair, stand) & np.isin(pair // many, parted))
    at = at[np.argsort(-np.abs(z[known][at]), kind="stable")]       # (the lowest comes last)
    whose = np.zeros(lab.shape, int)
    whose[i[at], j[at]] = level[at]
    boxes = ndimage.find_objects(lab)
    for k in parted:
        box = boxes[k - 1]
        here = lab[box] == k
        near = ndimage.distance_transform_edt(~(here & (whose[box] > 0)), return_distances=False,
                                              return_indices=True)
        own = whose[box][tuple(near)]
        for q in np.unique(own[here])[1:]:
            n += 1
            lab[box][here & (own == q)] = n
    return lab, n


def _over_a_road(pts: np.ndarray, i, j, ours: np.ndarray, storey: float) -> np.ndarray:
    """The cells over a floor that lies more than a ``storey`` under the level, is seen from
    above and is the ground there: over half of its plan is open to the sky, as
    :func:`floors_of` has it (a cellar's is not).  Nothing of ``ours`` fills it: where it
    runs on over ground the author shaped, his heights say what it is.  MEASURED LFPO
    48.729641,2.369857: a raised road level with the terminal's floor had its pad, and the
    road that passes 7 m under it was cut through that."""
    z, up = pts[:, 2], (pts[:, 3] == _UP) & (pts[:, 2] < -storey)
    if not up.any():
        return np.zeros(ours.shape, bool)
    low, top = np.full(ours.shape, -np.inf), np.full(ours.shape, -np.inf)
    for grid, k in ((low, up), (top, pts[:, 3] != _FOOT)):
        np.maximum.at(grid, (i[k], j[k]), z[k])
    known = np.isfinite(low)
    cell = np.where(known, np.cumsum(known).reshape(known.shape) - 1, -1)
    next_to = np.concatenate([np.c_[q[1:].ravel(), q[:-1].ravel()] for q in (cell, cell.T)])
    next_to = next_to[(next_to >= 0).all(1)]
    next_to = next_to[np.abs(np.diff(low[known][next_to], axis=1)[:, 0]) <= _TERRACE_M]
    n, floor = connected_components(sparse.coo_matrix(
        (np.ones(len(next_to)), tuple(next_to.T)), shape=(int(known.sum()),) * 2))
    seen, all_, his = (np.bincount(floor, w, minlength=n) for w in (
        (top <= low + _TERRACE_M)[known], None, ~ours[known]))
    out = np.zeros(ours.shape, bool)
    out[known] = ((2 * seen > all_) & (his == 0))[floor]
    return out


def _held_down(p: np.ndarray, i, j, size, level: np.ndarray) -> np.ndarray:
    """Per cell the height our ground stays under (inf: none) of the points
    ``p`` in the cells ``i, j``: the lowest face over the level, or the floor
    seen from above under it where nothing at the level lies over that."""
    z, kind = p[:, 2], p[:, 3].astype(int)
    low, sunk = np.full(size, np.inf), np.full(size, -np.inf)
    flat, up = kind != _FOOT, (kind == _UP) & (z < -ON_LEVEL_M)
    np.minimum.at(low, (i[flat], j[flat]), z[flat])
    np.maximum.at(sunk, (i[up], j[up]), z[up])
    return np.where(np.isfinite(sunk) & ~level, sunk, np.where(low > ON_LEVEL_M, low, np.inf))


def _seam(ground: Ground, pts: np.ndarray, reach: float) -> tuple:
    """``(height, structure)`` per point: of a face seen from above or a
    wall's foot, at the level and within ``reach`` of the author's ground, his
    height at the nearest point of it (nan: none), where it is under a standing
    object of his or ``reach`` round it: past that he blends his ground out to the
    land (MEASURED KPHX 33.425222,-112.012716: 3 ha of pads beside the open edge of
    his apron stood at it, 1.6 m under the survey).  A roof or a track over his
    ground says nothing (MEASURED x1 KMRY: roof points 11.5 m up put the
    terminal 11.7 m under his apron)."""
    his = ground.ground()
    edge = shapely.STRtree([s.polygon for s in his])
    up = np.flatnonzero((pts[:, 3] != _DOWN) & (np.abs(pts[:, 2]) <= ON_LEVEL_M))
    # (the plan asks for its points, prepared once, not each point for its plans along all
    # their corners: a quarter of an hour at LOWS)
    if ground.outlines is not None:
        up = up[np.unique(shapely.STRtree(shapely.points(pts[up, :2])).query(
            np.asarray(ground.outlines, object), predicate="dwithin", distance=2.0 * reach)[1])]
    at = shapely.points(pts[up, :2])
    on, q = shapely.STRtree(at).query(edge.geometries, predicate="dwithin", distance=reach)
    q, first, times = np.unique(q, return_index=True, return_counts=True)
    on = on[first]
    if len(more := np.flatnonzero(times > 1)):      # (the first the tree meets)
        k, near = edge.query(at[q[more]], predicate="dwithin", distance=reach)
        on[more] = near[np.unique(k, return_index=True)[1]]
    z = np.empty(len(q))
    order = np.argsort(on, kind="stable")
    for m in np.split(order, np.flatnonzero(np.diff(on[order])) + 1) if len(on) else ():
        s, xy = his[int(on[m[0]])], pts[up[q[m]], :2]
        if max(s.z) > min(s.z):         # (a level one is at its height wherever it is met)
            xy = shapely.get_coordinates(shapely.shortest_line(
                shapely.points(xy), s.polygon))[1::2]
        z[m] = s.at(xy)
    at = np.full(len(pts), np.nan)
    at[up[q]] = z
    whose = np.zeros(len(pts), int)
    whose[up[q]] = np.array([s.structure for s in his], int)[on]
    return at, whose


def _passing(home: np.ndarray, of: np.ndarray, at: np.ndarray, lab: np.ndarray,
             known: np.ndarray) -> np.ndarray:
    """The models of a ``known`` height that only pass the patch of ``lab`` they are at
    ``home`` on: most of what stands there has no height of its own, and most of what
    the model stands on is elsewhere (in cells: a track has ten times the points of a
    hangar).  ``of`` is the model of each point that stands and ``at`` its cell.  Such
    a model is no part of that patch and says nothing of its level (MEASURED KPHX
    33.436019,-112.015159: two piers of a track 1 km long put a hangar's pad on the
    terminals' level, 4.4 m over its apron; owner 2026-12-29)."""
    who, cell = np.divmod(np.unique(of.astype(np.int64) * lab.size + at), lab.size)
    where = lab.ravel()[cell]
    here = (where > 0) & (home[who] == where)
    say = np.zeros((2, int(lab.max()) + 1))
    np.add.at(say, (known[who[here]].astype(int), where[here]), 1.0)
    most = 2 * np.bincount(who[here], minlength=len(home)) >= np.bincount(
        who, minlength=len(home))
    return np.unique(who[here & (known & ~most)[who] & (say[1] < say[0])[where]])


def _level(seam: tuple, mine: np.ndarray) -> tuple["float | None", int, tuple]:
    """The height of his ground most of the seam points ``mine`` agree on,
    its structure and :attr:`Area.contact`; ``None`` where fewer than
    :data:`_SEAM_POINTS` do (MEASURED KPHX: Terminal 4's right level has 23 %
    of its contact, the rest his ramps)."""
    at = seam[0][mine]
    ok = np.isfinite(at)
    v = at[ok]
    if len(v) < _SEAM_POINTS:
        return None, 0, ()
    best = max(np.unique(np.round(v, 1)), key=lambda c: (np.abs(v - c) <= 0.15).sum())
    with_it = np.abs(v - best) <= 0.15
    if with_it.sum() < _SEAM_POINTS:
        return None, 0, ()
    whose = int(np.bincount(seam[1][mine][ok][with_it]).argmax())
    return (round(float(np.median(v[with_it])), 3), whose,
            (round(float(with_it.mean()), 3), len(v), round(float(v.min()), 3),
             round(float(v.max()), 3)))


def _really_ground(a: Area, level: float, dem, storey: float, apart: float) -> list[tuple]:
    """Those of the undersides ``a.over`` that bound our ground, each less the parts of it that
    do not: what is over where the pack stands the models, over the survey, or where the ground
    is (:func:`_is_ground`), and what goes on from such a part with no step over a terrace nor
    a gap over ``apart`` (``building_pad.complex_apart_m``), as a ramp under the survey does
    (MEASURED LSGG 46.235391,6.113765, the customs road going down under the exhibition hall).
    Part by part: one model draws bridges 1 km apart, and the ground at one of them says
    nothing of another's footings (MEASURED ESSA 59.642417,17.937221: a pier's foot 7.4 m
    under level ground took the model's own origin down with it, and every bridge of it)."""
    parts = [(h, k, p) for k, (h, q) in enumerate(a.over) for p in shapely.get_parts(q)]
    high, whose = (np.array([p[n] for p in parts], float) for n in (0, 1))
    plans = [p[2] for p in parts]
    stood = min({m[2] for m in a.rows if m is not None} or {0.0})
    real = (high > stood) | (np.abs(high - stood) <= storey)
    if real.all():
        return list(a.over)
    for k in np.nonzero(~real)[0]:
        xy = shapely.get_coordinates(plans[k])
        at = float(np.nanmedian(np.asarray(dem.z_many(xy[:, 0], xy[:, 1]), float))) - level
        real[k] = at <= high[k] or _is_ground(high[k], stood, lambda at=at: at, storey)
    one = _runs(plans, high, apart)
    real = np.isin(one, one[real])
    out = []
    for k, (h, q) in enumerate(a.over):
        there = real[whose == k]
        if there.any():
            out.append((h, q if there.all() else shapely.multipolygons(
                [plans[n] for n in np.flatnonzero((whose == k) & real)])))
    return out


def _runs(plans: _t.Sequence, high: np.ndarray, apart: float = 0.0) -> np.ndarray:
    """Per plan the number of its run: those no more than ``apart`` from each other with no
    step over a terrace between their heights ``high``, as the slices of a ramp are."""
    i, j = shapely.STRtree(plans).query(plans, "dwithin", distance=apart)
    near = np.abs(high[i] - high[j]) <= _TERRACE_M
    return connected_components(sparse.coo_matrix(
        (np.ones(near.sum()), (i[near], j[near])), shape=(len(plans), len(plans))))[1]


def drawn_ways(ground: Ground, parts: _t.Sequence, storey: float):
    """What :func:`with_pads` left out of its pads, for the footprints ``parts`` that others
    make over the same models (:attr:`Ground.assumed`: each area's level and what it draws):
    the ways of :data:`LEAST_M2` or more through them (MEASURED KMSP 44.876176,-93.241285 and
    44.881564,-93.213009: a building's footprint filled both ramps again)."""
    by, level = {s.n: s for s in ground.shapes}, {}
    for *_m, z, limits in ground.assumed:
        level[limits] = min(z, level.get(limits, z))
    ways = [_deep([(s.z[0] - z, s.polygon) for s in map(by.get, limits) if s and s.z], storey)
            for limits, z in level.items()]
    ways = shapely.union_all([w for w in ways if w.area])
    return shapely.union_all([q for p in parts if ways.area and p.intersects(ways)
                              for q in polygon_parts_with_area(p.intersection(ways), LEAST_M2)])


def _deep(low: _t.Iterable[tuple[float, _t.Any]], storey: float):
    """The plan of those of ``low`` (height, plan) that are a ``storey`` or more down, with
    the ramp to them (:func:`_runs`)."""
    low = [(h, q) for h, q in low if h < -ON_LEVEL_M]
    if not low or min(h for h, _q in low) > -storey:
        return shapely.Polygon()
    high, plans = np.array([h for h, _q in low]), [q for _h, q in low]
    one = _runs(plans, high)
    deep = np.isin(one, one[high <= -storey])
    return shapely.union_all([q for q, d in zip(plans, deep, strict=True) if d])


def with_pads(ground: Ground, areas: _t.Sequence[Area], dem, storey: float, apart: float
              ) -> Ground:
    """``ground`` with one flat pad under each patch models stand on, and what
    our ground stays under as derived decks (:meth:`Ground.limits`).  A patch
    with a level is at it and moves with his structure; one with none, of
    :data:`LEAST_M2` or more, is one of our own building pads, flat at the
    level its frontage gives it (``authored_ground.buildings``) -- MEASURED
    KMRY: hangars on an apron the law holds 3 m over the survey, their pads
    pinned at the survey, had no legal solve.  Nothing else gets a pad, a level
    or a structure: under a model that stands on no patch our ground only stays
    below it, at the survey under its origin (MEASURED x1: such pins put two
    levels 12.7 / 17.1 / 22.3 m apart on one place at KMRY / KPHX / KDFW).  An
    origin off its pad, of a model with no height of its own, is given a disc of
    it, never inside another pad.  Below where the pack stands a model, and where no ground
    of his gives the level, our ground stays under it only if the ground is there
    (:func:`_really_ground`, ``storey``, ``apart``): a sheet or a pier's foot drawn far under
    level ground is seen by nobody, and a road took it for its floor (MEASURED CYYC
    51.148307,-113.991924, 4 m under a light; RJTT 35.617619,139.834077, piers to 70 m). A pad
    that takes its level from what it fronts leaves out the ways its own models draw a storey
    or more down there (:func:`_deep`; MEASURED KMSP 44.876176,-93.241285: a road to a tunnel
    between walls, filled to their top, 7 m; KSLC 40.792044,-111.993602: 13 m). Each pad's
    record is
    :attr:`Ground.pads`; the models whose height we took so, over what they keep our ground
    under, are :attr:`Ground.assumed`."""
    n = max((s.n for s in ground.shapes), default=-1)
    # (what stands on floors of its own has its pads: :func:`floors_of`)
    # (and what a model draws of no building stands on ours)
    have = {s.structure for s in ground.shapes if s.n in ground.added} | {
        b.structure for b in ground.tracks if b.lone is not None}
    his, shaped = set(ground.moving()), [s for s in ground.ground() if s.z]
    level_of = shaped, shapely.STRtree([s.polygon for s in shaped])
    keep = sorted((k for k, a in enumerate(areas)
                   if len(a.origins) and a.structure not in have and (
                       a.level is not None or a.stands.area >= LEAST_M2)),
                  key=lambda k: -areas[k].stands.area)
    plans = shapely.STRtree([areas[k].stands for k in keep])
    laid = level_pads = shapely.Polygon()
    new: list[Shape] = []
    pads: list[dict] = []
    assumed: list[tuple] = []
    for k in [*keep, *sorted(set(range(len(areas))) - set(keep))]:
        a = areas[k]
        if not len(a.origins):
            continue
        survey = float(np.nanmedian(np.asarray(dem.z_many(*a.origins.T), float)))
        level = round(a.level if a.level is not None else survey, 3)
        if not np.isfinite(level):
            continue
        of = _held(ground, a) if a.level is not None else _NONE

        # (his ground says where the ground is)
        real = a.over if ground.stated and a.level is not None else \
            _really_ground(a, level, dem, storey, apart)
        # (what is too small for a pad is no road through one)
        ways = shapely.union_all([] if a.level is not None else polygon_parts_with_area(
            a.stands.intersection(_deep(real, storey)), LEAST_M2))

        def add(kind: str, q, h: "float | None", of: int = of, a: Area = a, ways=ways
                ) -> list[int]:
            nonlocal n
            out = []
            # (a court of a pad at a level may be another pad's ground, or a road's)
            for p in (hole_free_parts if kind == "pad" and (h is not None or ways.area)
                      else polygon_parts_with_area)(q, _SPECK_M2):
                pts = tuple(map(tuple, shapely.get_coordinates(p.exterior)[:-1].tolist()))
                if kind == "deck" and ground.tilts(of, p.representative_point().coords[0]):
                    continue
                n += 1
                out.append(n)
                z = () if h is None else _between(level_of, of, np.array(pts), p, h, a.sunk) \
                    if kind == "pad" else (h,) * len(pts)
                new.append(Shape(kind, int(ground.parts_of(of, pts[:1])[0]), n, pts, z,
                                 z if kind == "deck" else _to_feet(
                                     a.feet, np.array(pts), z), derived=kind == "deck"))
            return out
        if k in keep:
            plan, disc, inside = _discs(a, k, keep, plans, laid)
            plan = plan.difference(ways) if ways.area else plan
            laid = shapely.union(laid, disc)
            if a.level is not None:                 # (the larger pad's edge, where two meet)
                plan = shapely.difference(plan, level_pads)
                level_pads = shapely.union(level_pads, plan)
            parts = add("pad", plan, None if a.level is None else level)
            c = (a.stands if not a.stands.is_empty else plan).representative_point()
            pads.extend([{"n": parts,
                         "level": None if a.level is None else level, "survey": round(survey, 3),
                         "contact": a.contact, "xy": (c.x, c.y), "m2": round(plan.area),
                         "models": len(a.origins), "outside": int((~inside).sum()),
                         "in_other": int(inside.sum()),
                         "own_shift": a.level is not None and of not in his, "clash": 0.0}
                         ] if parts else [])
        limits: list[int] = []
        for h, q in real:
            # (far over the survey nothing of ours comes near it)
            xy = shapely.get_coordinates(q)
            if q.area >= _SPECK_M2 and level + h < np.nanmax(
                    np.asarray(dem.z_many(xy[:, 0], xy[:, 1]), float)) + _FAR_M:
                limits += add("deck", q, round(level + h, 3))
        if a.level is None and limits:
            assumed += [(m[0], tuple(m[1]), x, y, round(level + m[2], 3), tuple(limits))
                        for m, (x, y), hung in zip(a.rows, a.origins.tolist(), a.hung, strict=True)
                        if m is not None and m[1] and not hung]
    _clashes(new, pads)
    return _dc.replace(ground, shapes=(*ground.shapes, *new), pads=(*ground.pads, *pads),
                       assumed=(*ground.assumed, *assumed),
                       added=ground.added.union(s.n for s in new if s.kind == "pad" and s.z))


def _flat(q, k: int, n: int, z: float, **more) -> list[Shape]:
    """The pads at ``z`` of structure ``k`` that cover the plan ``q``, numbered past ``n``."""
    out = []
    for c in hole_free_parts(q, _SPECK_M2):
        pts = tuple(map(tuple, shapely.get_coordinates(c.exterior)[:-1].tolist()))
        out.append(Shape("pad", k, n + 1 + len(out), pts, (z,) * len(pts), **more))
    return out


def one_level(ground: Ground, aircraft, paved: _t.Iterable, taxi: _t.Sequence
              ) -> tuple[Ground, str]:
    """``(ground, its log line)``: MODELS THAT STAND ON SEVERAL PADS AT ONCE STAND ON ONE
    LEVEL (owner 2026-12-24: the ground is shaped to a large complex).  The pads of ours
    under one area of models (:func:`with_pads`, two or more of :data:`LEAST_M2`) are at the
    survey under them, one structure, off the pavement ``aircraft`` use; each alone took the
    level of the road at its door (MEASURED KPHX 33.425222,-112.012716: one rigid model over
    seven, solved 339.2 to 340.5, its far buildings 1.2 m up).  For the full map
    alone, as :meth:`Ground.banked`: the airside is solved without them.

    Never where most of them lies on that pavement or on paving a ``taxi`` route crosses:
    the apron says how high they stand (MEASURED KPHX 33.433004,-111.987639: it moved
    1.3 m with them)."""
    routes = shapely.STRtree(list(taxi))
    apron = canonical_union([aircraft, *(q for q in _plans_of(paved)
                                         if len(routes.query(q, "intersects")))])
    by = {s.n: s for s in ground.shapes}
    k = max([s.structure for s in ground.shapes] + [p.group for p in ground.placed], default=0)
    n = max(by, default=-1)
    pads, said, gone = [], [], set()
    new: list[Shape] = []
    for p in ground.pads:
        plans = [by[m].polygon for m in p["n"] if m in by] if p["level"] is None else []
        area = sum(q.area for q in plans)
        if sum(q.area >= LEAST_M2 for q in plans) > 1 and 2.0 * sum(
                q.intersection(apron).area for q in plans) <= area:
            k, z, first = k + 1, p["survey"], n + 1
            for q in plans:
                mine = _flat(fixed_difference(q, aircraft), k, n, z)
                new, n = new + mine, n + len(mine)
            gone.update(p["n"])
            p = {**p, "n": list(range(first, n + 1)), "level": z, "own_shift": True}
            said.append(f"{area:.0f} m2 in {len(plans)} pads at {z:.2f}, "
                        f"{p['xy'][0]:.0f},{p['xy'][1]:.0f}")
        pads.append(p)
    if not new:
        return ground, ""
    return _dc.replace(
        ground, shapes=(*(s for s in ground.shapes if s.n not in gone), *new), pads=tuple(pads),
        added=ground.added.union(s.n for s in new)), (
        "authored_one_level: models that stand on several pads of ours have them at one level: "
        + "; ".join(said))


def with_lead(ground: Ground, cells: _t.Iterable[tuple[str, _t.Any]], dem) -> tuple[Ground, str]:
    """``(ground, its log line)``: A MODEL THAT REACHES PAST OUR GROUND KEEPS ITS LEVEL
    THERE.  A pad of ours of :data:`LEAST_M2` or more most of which no cell of ours
    (``cells``, ``(role, plan)``) covers -- it lies past the airport's boundary -- is at
    the level of the one its models have theirs from: the largest building of its own area,
    else, where every origin of its
    models is on another pad (``in_other``), of the area with the same origins, which
    their one survey height names.  Each has a structure of its own, banked round its edge,
    and its record the ``lead`` point its level is read at once that pad is solved
    (``constraints/agp_level.restand``); until then it is at the survey under the lead.
    For the full map alone, as :func:`one_level` (MEASURED KPHX 33.432919,-111.986505: one
    rigid model from a hangar to a toll plaza 140 m past the boundary, 1 m in the air)."""
    cells = list(cells)
    plan, building = [q for _r, q in cells], np.array([r == "building" for r, _q in cells], bool)
    tree = shapely.STRtree(plan)
    by = {s.n: s for s in ground.shapes}

    def on(q, at):
        return shapely.union_all([plan[i].intersection(q) for i in at])
    parts = {i: [(by[m], tree.query(by[m].polygon, "intersects")) for m in p["n"] if m in by]
             for i, p in enumerate(ground.pads) if p["level"] is None}
    lead = {i: max((c for s, at in own if 2.0 * (c := on(
        s.polygon, at[building[at]])).area > s.polygon.area), key=lambda c: c.area, default=None)
        for i, own in parts.items()}
    k = max([s.structure for s in ground.shapes] + [p.group for p in ground.placed], default=0)
    n = max(by, default=-1)
    pads, new, gone, said = list(ground.pads), [], set(), []
    for i, own in parts.items():
        p = ground.pads[i]
        at = lead[i]
        if at is None and p["in_other"] == p["models"]:
            at = next((lead[j] for j, o in enumerate(ground.pads) if lead.get(j) is not None
                       and not o["in_other"] and o["survey"] == p["survey"]), None)
        if at is None:
            continue
        for s, near in own:
            q = s.polygon
            if q.area < LEAST_M2 or 2.0 * on(q, near).area > q.area:
                continue
            xy = shapely.get_coordinates(at)
            z = round(float(np.nanmedian(np.asarray(dem.z_many(*xy.T), float))), 3)
            k += 1
            mine = _flat(fixed_difference(q, on(q, near)), k, n, z, blend_m=CELL_M)
            new, n = new + mine, n + len(mine)
            gone.add(s.n)
            c, to = q.representative_point(), at.representative_point()
            pads[i] = {**pads[i], "n": [v for v in pads[i]["n"] if v != s.n]}
            pads.append({**p, "n": [t.n for t in mine], "level": z, "own_shift": True,
                         "xy": (c.x, c.y), "m2": round(q.area), "lead": (to.x, to.y)})
            said.append(f"{q.area:.0f} m2 at {c.x:.0f},{c.y:.0f} by {to.x:.0f},{to.y:.0f}")
    if not new:
        return ground, ""
    return _dc.replace(
        ground, shapes=(*(s for s in ground.shapes if s.n not in gone), *new), pads=tuple(pads),
        added=ground.added.union(s.n for s in new)), (
        "authored_lead: pads past our ground at the level of the pad their models stand on: "
        + "; ".join(said))


def _held(ground: Ground, a: Area) -> int:
    """The structure the ground of ``a`` moves with: under a track that tilts
    (:attr:`Ground.tracks`) the one that holds it nearest (MEASURED KPHX
    33.435702,-112.024280: the pad under the west end of 1 km of track, in the
    terminals' structure, stood 7 m over the trench it runs into)."""
    at = a.stands if not a.stands.is_empty else shapely.MultiPoint(a.origins)
    for b in ground.tracks:
        if b.structure == a.structure and b.parts is None and shapely.dwithin(
                at, shapely.multipoints(b.at_xy), CELL_M):
            c = at.representative_point()
            return min(b.ends, key=lambda e: c.distance(shapely.Point(e[:2])))[2]
    return a.structure


def _to_feet(feet, xy: np.ndarray, z: tuple[float, ...], beside=None) -> tuple[float, ...]:
    """The least height of a pad at its corners ``xy``, ``z`` its own: the foot of the
    wall beside each (:attr:`Area.feet`), its own where none is; ``()``: no ``feet``.
    ``beside``: the tree of the ``feet``, for more pads than one."""
    if not len(feet) or not z:
        return ()
    far, k = (beside or cKDTree(feet[:, :2])).query(xy)
    down = np.where(far <= 2.0 * CELL_M, feet[k, 2], 0.0)
    return tuple((np.asarray(z) + down).round(3).tolist())


def _discs(a: Area, k: int, keep: list, plans, laid) -> tuple:
    """``(plan, discs, in another)``: area ``a``'s standing plan with a disc
    round each origin off it that needs ground there, the discs, and per such
    origin whether it lies in another pad -- the other plans of ``keep`` (``plans``), or a disc
    ``laid`` before (the larger plan's first) -- where it is given none
    (MEASURED x1 KPHX: three rows at one origin, three discs, 5.2 m apart)."""
    off = a.origins[~a.hung & ~shapely.contains_xy(a.stands, *a.origins.T)]
    disc = np.asarray(shapely.buffer(shapely.points(off), 1.5 * CELL_M), object)
    _hit, near = plans.query(disc, predicate="intersects")
    other = np.asarray(plans.geometries)[near[np.asarray(keep)[near] != k]]
    them = shapely.union_all([*other, laid])
    inside = shapely.contains_xy(them, *off.T) if len(off) else np.zeros(0, bool)
    mine = shapely.difference(shapely.union_all(disc[~inside]), them)
    return shapely.union_all([a.stands, mine]), mine, inside


def _between(his: tuple, of: int, xy: np.ndarray, plan, level: float,
             sunk: float) -> tuple[float, ...]:
    """The heights of a pad of ours at the corners ``xy``: its ``level``; but where
    it lies between two grounds of his of its structure and one is lower, by less
    than the models on it reach down (``sunk``), it runs from the one to the other
    (MEASURED KPHX 33.431547,-112.036431: a track's pad stood 1.1 m over the top of
    his ramp to it, a step in the rail)."""
    ends = []
    for s in (his[0][int(i)] for i in his[1].query(plan, predicate="dwithin", distance=CELL_M)):
        if s.structure == of:
            touch = plan.exterior.intersection(s.polygon.buffer(CELL_M))
            top = float(s.at(shapely.get_coordinates(touch)).max(initial=-np.inf))
            if touch.length > 2.0 * CELL_M and level - top <= sunk:
                ends.append((s, top))
    if len(ends) < 2 or min(top for _s, top in ends) >= level - ON_LEVEL_M:
        return (level,) * len(xy)
    to = [shapely.shortest_line(shapely.points(xy), s.polygon) for s, _top in ends]
    near = 1.0 / np.maximum([shapely.length(q) for q in to], _SAME_M)
    z = np.array([s.at(shapely.get_coordinates(q)[1::2])
                  for (s, _top), q in zip(ends, to, strict=True)])
    return tuple(np.minimum((near * z).sum(0) / near.sum(0), level).round(3).tolist())


def _clashes(new: list[Shape], pads: list[dict]) -> None:
    """Per pad of :func:`with_pads` with a level, the most another such pad
    over one place (more than a square metre) stands off it (``clash``, m)."""
    at = [s for s in new if s.kind == "pad" and s.z]
    whose = {m: r for r, p in enumerate(pads) for m in p["n"]}
    plans = np.array([s.polygon for s in at], object)
    for i, j in zip(*shapely.STRtree(plans).query(plans, predicate="intersects"), strict=True):
        a, b = at[int(i)], at[int(j)]
        if whose[a.n] != whose[b.n] and a.polygon.intersection(b.polygon).area > 1.0:
            p = pads[whose[a.n]]
            p["clash"] = max(p["clash"], round(abs(a.z[0] - b.z[0]), 3))


def _placed(ground: Ground, pack_root: str, texts, own, to_xy, group: _t.Mapping,
            thin: _t.Collection
            ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, list]:
    """``(points, origins, of, held, line, rows)``: the points of the large models over
    ground of ours, east, north, over their origin's ground, their kind and how
    far down their faces run (:func:`_points`);
    the origins, and each point's among them; per origin the level its
    model moves at with a structure and which (``group``: his height of the
    model's zero and the structure, per row; nan: none), whether its row is
    one of ``thin``, and :attr:`Area.rows`.  A model at a
    height of the file's is read where nothing else moves with it (its complex holds
    it up otherwise), at the level it stands on (:func:`_floor_of`)."""
    rows = []
    # (the converter splits one model into files, each a row with its anchor and heading)
    model: dict[tuple, list[int]] = {}
    for dsf, text in texts.items():
        lines = text.splitlines()
        defs = [ln.split(None, 1)[1].strip() for ln in lines if ln.startswith("OBJECT_DEF ")]
        for _o, _i, t in placement_rows(lines):
            name = defs[int(t[1])]
            with_ = group.get((dsf, _o))
            if not name.lower().endswith(".obj") or with_ is None and (
                    own is None or t[0] == KIND_MSL):
                continue
            at = anchor_at(to_xy, float(t[3]), float(t[2]))
            hdg, over = (t[4], 0.0) if t[0] == KIND_ON_GROUND else (t[5], float(t[4]))
            files = model.setdefault((dsf, t[0], *at, float(hdg), over), [])
            files.append(_o)
            rows.append((name, at, float(hdg), None if t[0] == KIND_MSL else over,
                         with_ or (np.nan, _NONE), (dsf, _o) in thin,
                         None if t[0] == KIND_MSL else (dsf, files, over)))
    # (MEASURED KPDX 45.582796,-122.577712: a train whose path the converter laid on
    # X-Plane's terrain, 0.8 m over it at the height of the buildings beside its origin)
    for name, *_row, m in rows:
        if m is not None and ON_TERRAIN.search(name):
            m[1].clear()
    if own is not None:
        on_his = shapely.contains_xy(own, np.array([at for _n, at, *_row in rows], float
                                                   ).reshape(-1, 2))
        rows = [row for row, his in zip(rows, on_his, strict=True) if not his]
    files = sorted({name for name, *_row in rows})
    models = dict(zip(files, map_files(_points, [
        ground.file(pack_root, f) for f in files],
        what="authored ground: undersides"), strict=True))
    pts, origins, held, line, row_of = [], [], [], [], []
    drawn: dict = {}
    for name, at, _hdg, over, *_row in rows:
        if over is None and models[name] is not None:
            drawn.setdefault(at, {})[name] = models[name]
    floor = {at: _floor_of(np.concatenate(list(files.values()))) for at, files in drawn.items()}
    for name, at, hdg, over, (z, whose), row_thin, row in rows:
        m = models[name]
        if m is not None and over is None:
            if floor[at] is None:
                continue
            m, over = m[np.abs(m[:, 1] - floor[at]) <= ON_LEVEL_M], -floor[at]
        if m is None or not len(m):
            continue
        e, n = place(at, hdg, m[:, 0], m[:, 2])
        pts.append(np.c_[e, n, m[:, 1] + over, m[:, 3], m[:, 4] + over])
        origins.append(tuple(at))
        held.append((z - over, whose))
        line.append(row_thin)
        row_of.append(row)
    of = np.repeat(np.arange(len(pts)), [len(p) for p in pts])
    return (np.concatenate(pts) if pts else np.zeros((0, 5)),
            np.array(origins, float).reshape(-1, 2), of, np.array(held, float).reshape(-1, 2),
            np.array(line, bool), row_of)


def _floor_of(m: np.ndarray) -> "float | None":
    """The height a model at a height of the file's stands at, of its points ``m`` the
    lowest per cell: the lowest level half as wide as its widest or more (``None``:
    less than :data:`LEAST_M2` of it).  MEASURED
    KMRY 36.591421,-121.856698: the arrestor bed at a runway's end, its slab 0.97 m
    under the model's zero, on no ground of his: up to 1.2 m over the pavement."""
    cell = np.floor(m[:, [0, 2]] / CELL_M).astype(int)
    order = np.lexsort((m[:, 1], *cell.T))
    y = m[order[np.r_[True, (np.diff(cell[order], axis=0) != 0).any(1)]], 1]
    levels = np.unique(np.round(y / _SLICE_M)) * _SLICE_M
    count = np.array([(np.abs(y - q) <= ON_LEVEL_M).sum() for q in levels])
    on = np.abs(y - levels[np.argmax(2 * count >= count.max())]) <= ON_LEVEL_M
    return float(np.median(y[on])) if on.sum() * CELL_M ** 2 >= LEAST_M2 else None


def _points(_state, path: str) -> "np.ndarray | None":
    """``(n, 5)`` points over a model's solid triangles as it is drawn from
    near by, x, y, z, kind and how far down its face runs (:func:`_runs_down_to`),
    one per half cell and :data:`_SLICE_M` of height; ``None`` for a small one
    or none (:func:`ground_model`)."""
    if (g := ground_model(path)) is None:
        return None
    f = g.solid[~g.under_terrain] if len(g.under_terrain) else g.solid
    if not len(f):
        return None
    t = g.vertices[f].reshape(-1, 3, 3)
    wide = np.ptp(t.reshape(-1, 3), axis=0)
    if max(wide[0], wide[2]) < SMALL_M:
        return None
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    a = np.maximum(np.linalg.norm(n, axis=1), 1e-9)
    # X-Plane draws a face whose corners run clockwise seen from its front
    kind = np.where(np.abs(n[:, 1]) <= _LEVEL * a, _FOOT, np.where(n[:, 1] < 0.0, _UP, _DOWN))
    low = _runs_down_to(t, kind == _FOOT)
    # (of two faces with a point at one place the one that stands is kept: it comes first)
    p = np.concatenate([_spread(t[m], k, low[m]) for stands in (np.isinf(low), np.isfinite(low))
                        for k in (_UP, _DOWN, _FOOT) for m in [stands & (kind == k)]])
    if not len(p):
        return None
    key = np.c_[_place_of(p[:, :3]), p[:, 3]].astype(np.int64)
    key -= key.min(0)
    one = np.ravel_multi_index(tuple(key.T), tuple(key.max(0) + 1))
    # (the first point at each place, in the order of the places: a place and its
    # point in one number, which sorts faster than the places' ``argsort``)
    n = len(one)
    if int(one.max()) >= 2 ** 62 // n:
        return p[np.unique(one, return_index=True)[1]]
    at, of = np.divmod(np.sort(one * n + np.arange(n)), n)
    return p[of[np.r_[True, at[1:] != at[:-1]]]]


def _place_of(p: np.ndarray) -> np.ndarray:
    """The half cell and the slice of height of each of the points ``p``."""
    q = p[..., [0, 2, 1]]
    q[..., :2] = q[..., :2] * 2.0 / CELL_M
    q[..., 2] /= _SLICE_M
    return np.floor(q, out=q)


def _runs_down_to(t: np.ndarray, wall: np.ndarray) -> np.ndarray:
    """How far down each of the triangles ``t`` runs that stands on no level,
    with those it is joined to at a corner: a face that climbs, a ``wall`` none
    of whose edges along it is level (a building's stand on a level foot); inf:
    it stands."""
    e = t - np.roll(t, 1, axis=1)
    level = np.abs(e[:, :, 1]) <= 2.0 * ON_LEVEL_M
    along = np.hypot(e[:, :, 0], e[:, :, 2]) > _SAME_M
    low = np.full(len(t), np.inf)
    runs = np.flatnonzero(~np.where(wall, (level & along).any(1), level.all(1)))
    if len(runs):
        at = np.unique(np.round(t[runs].reshape(-1, 3) / _SAME_M).astype(np.int64), axis=0,
                       return_inverse=True)[1].reshape(-1, 3)
        _k, one = connected_components(sparse.coo_matrix(
            (np.ones(2 * len(at)), (at[:, [0, 0]].ravel(), at[:, [1, 2]].ravel())),
            shape=(at.max() + 1,) * 2), directed=False)
        least = np.full(_k, np.inf)
        np.minimum.at(least, one[at[:, 0]], t[runs, :, 1].min(1))
        low[runs] = least[one[at[:, 0]]]
    return low


def _spread(t: np.ndarray, kind: int, low: "np.ndarray | float" = np.inf) -> np.ndarray:
    """Points no further apart than half a cell over the triangles ``t``; of a
    wall (:data:`_FOOT`) its edges, near the level alone.  Each with its kind
    and the ``low`` of its triangle (:func:`_runs_down_to`).  Of a face, a point at
    the place of the one before it or a step back is left out: a thin face has
    thousands at one (MEASURED KPHX: a garage, 20 million for 2)."""
    low = np.broadcast_to(low, len(t))
    if kind == _FOOT and len(t):
        near = t[:, :, 1].min(1) <= ON_LEVEL_M
        t, low = t[near], low[near]
    e = t - np.roll(t, 1, axis=1)
    # (a wall's edges in height too: one that crosses the level has a point at it)
    side = np.linalg.norm(e if kind == _FOOT else e[:, :, [0, 2]], axis=2
                          ).max(1, initial=0.0) if len(t) else np.zeros(0)
    reps = np.clip(np.ceil(2.0 * side / CELL_M).astype(int), 1, 2000)
    out = [np.zeros((0, 5))]
    for r in np.unique(reps):
        u = np.arange(r + 1) / r
        a, b = np.meshgrid(u, u) if kind != _FOOT else (np.r_[u, 0 * u, u], np.r_[0 * u, u, 1 - u])
        uv = np.c_[a.ravel(), b.ravel()]
        uv = uv[uv.sum(1) <= 1.0 + 1e-9]
        k = np.flatnonzero(reps == r)
        for q in np.array_split(k, len(k) * len(uv) // 4_000_000 + 1):
            a, b, c = (t[q][:, None, i] for i in range(3))
            p = a + uv[None, :, :1] * (b - a) + uv[None, :, 1:] * (c - a)
            if kind == _FOOT:
                new = p[:, :, 1] <= ON_LEVEL_M
            else:
                at, new = _place_of(p), np.ones(p.shape[:2], bool)
                new[:, 1:] = (at[:, 1:] != at[:, :-1]).any(2)
                row = np.repeat(np.arange(1, r + 1), np.arange(r, 0, -1))
                new[:, r + 1:] &= (at[:, r + 1:] != at[:, np.arange(r + 1, len(uv)) - (r + 2 - row)]
                                   ).any(2)
            p, of = p[new], np.nonzero(new)[0]
            out.append(np.c_[p, np.full(len(p), float(kind)), low[q][of]])
    return np.concatenate(out)


def _plan(mask: np.ndarray, corner):
    """The cells of ``mask`` as one plan, its stairs taken off."""
    return shapely.make_valid(shapely.simplify(_cells(mask, corner), 0.75 * CELL_M))


def _cells(mask: np.ndarray, corner, window: tuple = np.s_[0:, 0:]):
    """The cells of ``mask``, the ``window`` of a grid begun at ``corner``, as one plan."""
    # (its own rows and columns alone: a level has few cells of the window of them all.
    # MEASURED HECA: 40 % of the time its undersides took was spent here)
    at = [slice(k[0], k[-1] + 1) if len(k) else slice(0, 0)
          for k in (np.flatnonzero(mask.any(axis=q)) for q in (1, 0))]
    m = np.pad(mask[tuple(at)], ((0, 0), (1, 1)))
    i, a = np.nonzero(m[:, 1:] & ~m[:, :-1])
    _i, b = np.nonzero(m[:, :-1] & ~m[:, 1:])
    row, col = (k.start + (w.start or 0) for k, w in zip(at, window, strict=True))
    i, a, b = i + row, a + col, b + col
    x, y = corner[0] + CELL_M * i, corner[1]
    return shapely.union_all(shapely.box(x, y + CELL_M * a, x + CELL_M, y + CELL_M * b))


def on_roads(ground: Ground, osm_ways, dem, law) -> Ground:
    """``ground`` with its pads of ours on a road level named (``Ground.roads``): one of
    the mapped low roads runs on them and the survey along most of their edge is a storey up
    (MEASURED KCOS 38.798511,-104.700851: at the front alone, a terminal at a hill), or
    they are within ``shell_rim_ground_m`` of such a pad of their structure: one floor
    (KPHX: his walls cut Terminal 4's road level into some thirty pads, a road on ten;
    the road under pier B1 is at the apron's level).  So is what stands a storey
    under the nearest end of the bridges it moves with: the way that one spans."""
    storey = storey_m(law)
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    ours = [s for s in ground.ground() if s.n in ground.added]
    tree = shapely.STRtree([ln for ln, _half in low_roads(osm_ways, law)])
    down = [s for s in ours if len(tree.query(s.polygon, predicate="intersects")) and np.median(
        dem.z_many(*(xy := shapely.get_coordinates(s.polygon.exterior.segmentize(
            2.0 * SMALL_M))).T) - s.at(xy)) >= storey]
    # (each mean once: thousands of pads against each other)
    low, ends = {}, {}
    for q in down:
        low.setdefault(q.structure, []).append(np.mean(q.z))
    for q in ground.bridge_ends:
        ends.setdefault(q.structure, []).append(q)
    return _dc.replace(ground, roads=frozenset(
        s.n for s, z in ((s, np.mean(s.z)) for s in ours)
        if any(abs(q - z) <= level for q in low.get(s.structure, ()))
        or s.structure in ends and np.mean(min(ends[s.structure], key=lambda q, s=s: (
            q.line.distance(s.polygon))).z) - z >= storey))


def _plans_of(paved: _t.Iterable) -> list:
    """The plans of the pavements ``paved``; a ring that is no polygon has none."""
    return [areal_part(shapely.make_valid(shapely.Polygon(
        p.outer, [h for h in p.holes if len(h) > 2]))) for p in paved if len(p.outer) > 2]


def under_tracks(ground: Ground, models, dem, law, paved: _t.Iterable = ()
                 ) -> tuple[Ground, str]:
    """``(ground, its log line)``: OUR GROUND STAYS UNDER A RAIL TRACK THAT CAME DOWN
    (owner RULINGS 2026-12-25b): one that tilts (:attr:`Ground.tracks`) or meets one that
    does.  Where the lowest floor of its model lies in the survey at the height it will
    stand at (``geom/authored_ground.ground_fit``), a cut of his at that floor, between
    the model's own walls (:attr:`Ground.between`: walled as far as it is in the ground, no
    mapped way in it): our wall is behind his, and a lot (``paved``) keeps its surface.
    Only what its complex takes a storey or more from where he drew it: nearer, the
    ground beside it was shaped to it as drawn.  MEASURED KPHX 33.435300,-112.028907
    to 33.435786,-112.025968: he drew the rail in a walled trench with no ground of his
    under it, on a plain 7 m over the survey; with its station down on the ground 284 m
    of rail lay up to 4.2 m in ours.

    A level pad of ours (:attr:`Ground.added`) is no ground of his: where the track, as it
    stands, comes down into one, the cut takes its place, and runs on to where the
    track's floor is over the pad (MEASURED KPHX 33.431400,-112.036650: the pad the track
    stands on where it is level, held flat over 10 m of it on its way down)."""
    tracks = [b for b in ground.tracks if b.parts is None]
    if not tracks:
        return ground, ""
    fit = {k: d for k, (d, spread) in ground_fit(
        ground, dem, **ground_fit_figures(law)).items() if np.isfinite(spread)}
    far = {k for k, d in fit.items() if abs(d) >= storey_m(law)}
    bends = {b.model: b for b in tracks if all(e[2] in fit for e in b.ends)}
    pads = {s.n: s for s in ground.ground() if s.n in ground.added and s.structure in fit
            and max(s.z) - min(s.z) <= ON_LEVEL_M}
    taken = canonical_union([*(s.polygon for s in ground.ground() if s.n not in pads),
                             *_plans_of(paved)])
    behind = 0.5 * float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    n, new, gave = max((s.n for s in ground.shapes), default=-1), [], set()
    for k in sorted({*bends, *(j for b in bends.values() for *_xy, j in b.joints)}):
        p, bend = ground.placed[k], bends.get(k)
        if bend is None and p.group not in far:
            continue
        lo, low = _lowest_floor(models.faces(p.dsf, r, p.z) for r in p.rows)
        i, j = np.nonzero(np.isfinite(low))
        xy, whose = lo + CELL_M * (np.c_[i, j] + 0.5), np.full(len(i), p.group)
        move = np.full(len(i), fit.get(p.group, 0.0))
        if bend is not None:
            move = bend.at(xy, bend.between(fit)[0])
            whose = np.array([e[2] for e in bend.ends])[np.argmin(
                [np.hypot(*(xy - e[:2]).T) for e in bend.ends], axis=0)]
        under = low[i, j] + move < dem.z_many(*xy.T)
        whole = [taken]
        for s in pads.values():
            on = shapely.contains_xy(s.polygon, *xy.T)
            under[on] = low[i, j][on] - ON_LEVEL_M + move[on] < min(s.z) + fit[s.structure]
            if under[on].any():
                gave.add(s.n)
            else:
                whole.append(s.polygon)
        taken = canonical_union(whole)
        for of in sorted(far.intersection(whose[under].tolist())):
            # (his floor as it will stand, less the shift the solve gives the cut)
            z, mask = np.full(low.shape, np.nan), np.zeros(low.shape, bool)
            on = under & (whose == of)
            mask[i[on], j[on]] = True
            z[mask] = (low[i, j] - ON_LEVEL_M + move - fit[of])[on]
            mask = ndimage.binary_closing(np.pad(mask, 2), iterations=2)[2:-2, 2:-2]
            z = z[tuple(ndimage.distance_transform_edt(
                np.isnan(z), return_distances=False, return_indices=True))]
            plan = shapely.difference(_plan(mask, lo).buffer(behind, join_style="mitre"), taken)
            for q in hole_free_parts(plan.buffer(-0.5 * CELL_M).buffer(
                    0.5 * CELL_M, join_style="mitre"), LEAST_M2):
                pts = shapely.get_coordinates(q.exterior.segmentize(SMALL_M))[:-1]
                a, b = np.clip(((pts - lo) / CELL_M).astype(int).T, 0,
                               np.array(low.shape)[:, None] - 1)
                n += 1
                new.append(Shape("floor", of, n, tuple(map(tuple, pts.tolist())), tuple(
                    z[a, b].round(3).tolist()), cls="cut"))
            taken = canonical_union([taken, *(s.polygon for s in new)])
    if not new:
        return ground, ""
    cut, rest = canonical_union([s.polygon for s in new]), {}
    for k in sorted(k for k in gave if pads[k].polygon.intersection(cut).area > _SPECK_M2):
        rest[k] = [q for q in _flat(pads[k].polygon.difference(cut), pads[k].structure, n,
                                    pads[k].z[0]) if q.polygon.area >= LEAST_M2]
        n = max([n, *(q.n for q in rest[k])])
    return _dc.replace(
        ground, shapes=(*(q for s in ground.shapes for q in rest.get(s.n, (s,))), *new),
        pads=tuple({**p, "n": [m for k in p["n"] for m in (
            [q.n for q in rest[k]] if k in rest else [k])]} for p in ground.pads),
        added=(ground.added - rest.keys()).union(q.n for r in rest.values() for q in r),
        railed=frozenset(s.n for s in (*new, *(q for r in rest.values() for q in r))),
        uncut=tuple(pads[k] for k in rest),
        between=ground.between.union(s.key for s in new)), (
        f"authored_track_cut: {sum(s.polygon.area for s in new):.0f} m2 of our ground lie under "
        f"the rail of {len({s.structure for s in new})} complex(es) that came down, between its "
        f"own walls, in {len(new)} piece(s)")


def on_columns(ground: Ground, models, osm_ways, law, paved: _t.Iterable = ()
               ) -> tuple[Ground, str]:
    """``(ground, its log line)``: A MODEL ON COLUMNS STANDS ON THE PAD BESIDE IT.  One
    with most of its plan between columns that end, most of them, at the level of a pad
    of ours beside them, and most of those on no pad there, has it run on under it
    (columns stand on a level and never make one, ``docs/SEATING-CONTRACT.md``).
    MEASURED KPHX 33.434814,-111.983932: a garage of 2 ha on 49 columns had a pad under
    its stairs alone, and hung 1.7 to 3.3 m over the lot.

    Never where a mapped road runs between the columns, on the airport's paving (the piers
    of its terminals: the apron runs on under them), or beside ground he shaped himself."""
    ours = [s for s in ground.ground() if s.n in ground.added and s.z
            and max(s.z) - min(s.z) <= ON_LEVEL_M]
    if not ours:
        return ground, ""
    models.read((p.dsf, p.rows) for p in ground.placed)
    wide = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    pads = shapely.STRtree([s.polygon for s in ours])
    level = np.array([np.mean(s.z) for s in ours])
    taken = roads = strip = None
    n, new = max(s.n for s in ground.shapes), []
    for p in ground.placed:
        walls = models.walls(((p.dsf, r, p.z) for r in p.rows), ON_LEVEL_M)
        if not len(walls):
            continue
        near = pads.query(shapely.box(*walls[:, :4].reshape(-1, 2).min(0),
                                      *walls[:, :4].reshape(-1, 2).max(0)),
                          predicate="dwithin", distance=CELL_M)
        by = np.unique(np.round(level[near], 1))
        if not len(by):
            continue
        # (what touches what once, for the highest level: the others have fewer of them)
        walls = walls[walls[:, 4] <= by[-1] + ON_LEVEL_M]
        touch = _touching(walls)
        for z in by:
            feet = _columns(walls, touch, walls[:, 4] <= z + ON_LEVEL_M, wide)
            there = np.abs(feet[:, 2] - z) <= ON_LEVEL_M
            if 2 * there.sum() <= len(feet):
                continue
            stand = shapely.points(feet[there, :2])
            room = shapely.multipoints(stand).convex_hull
            at = [int(k) for k in near if abs(level[k] - z) <= ON_LEVEL_M
                  and ours[k].polygon.dwithin(room, CELL_M)]
            if room.area < LEAST_M2 or not at or 2 * shapely.dwithin(shapely.union_all(
                    [ours[k].polygon for k in at]), stand, CELL_M).sum() >= len(stand):
                continue
            if taken is None:
                taken = canonical_union([*(s.polygon for s in ground.ground()), *_plans_of(paved)])
                roads = shapely.union_all([ln for ln, _w in low_roads(osm_ways, law)])
            if roads.intersection(room.buffer(-CELL_M)).length > CELL_M:
                continue
            lo, low = _lowest_floor(models.faces(p.dsf, r, p.z) for r in p.rows)
            plan = _plan(ndimage.binary_fill_holes(np.isfinite(low)), lo)
            if 2.0 * plan.intersection(room).area <= plan.area:
                continue
            best = ours[max(at, key=lambda k: ours[k].polygon.area)]
            strip = roads.buffer(0.25 * CELL_M) if strip is None else strip
            # (a wall's strip further, short of a road: a column at its edge stands on it, not
            # on the step)
            past = plan.buffer(0.5 * wide, join_style="mitre").difference(shapely.union_all([
                taken, strip.difference(plan)]))
            for q in hole_free_parts(past, LEAST_M2):
                pts = tuple(map(tuple, shapely.get_coordinates(q.exterior)[:-1].tolist()))
                n += 1
                new.append(Shape("pad", best.structure, n, pts,
                                 (round(float(np.mean(best.z)), 3),) * len(pts)))
                taken = canonical_union([taken, q])
    if not new:
        return ground, ""
    return _dc.replace(ground, shapes=(*ground.shapes, *new), added=ground.added.union(
        s.n for s in new)), (
        f"authored_columns: {sum(s.polygon.area for s in new):.0f} m2 of ground under models on "
        f"columns are at the level of the pad beside them, in {len(new)} pad(s)")


def _touching(walls: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(the line of each, (2, n) which lines touch)`` of the upright faces ``walls``
    (``Models.walls``) in plan: a face is two triangles or more, all on one line."""
    ends = walls[:, :4].reshape(-1, 2, 2)
    back = (ends[:, 0, 0] > ends[:, 1, 0]) | (ends[:, 0, 0] == ends[:, 1, 0]) & (
        ends[:, 0, 1] > ends[:, 1, 1])
    line, of = np.unique(np.where(back[:, None, None], ends[:, ::-1], ends).reshape(-1, 4),
                         axis=0, return_inverse=True)
    lines = shapely.linestrings(line.reshape(-1, 2, 2))
    return of.ravel(), shapely.STRtree(lines).query(lines, "dwithin", distance=_SAME_M)


def _columns(walls: np.ndarray, touch: tuple, on: np.ndarray, wide: float) -> np.ndarray:
    """``(east, north, foot)`` of each column among those ``on`` of the upright faces
    ``walls``: faces that ``touch`` (:func:`_touching`), together no wider than ``wide``."""
    if not on.any():
        return np.zeros((0, 3))
    (of, pairs), walls = touch, walls[on]
    here = np.zeros(int(of.max()) + 1, bool)
    here[of[on]] = True
    i, j = pairs[:, here[pairs].all(0)]
    one = connected_components(sparse.coo_matrix(
        (np.ones(len(i)), (i, j)), (len(here),) * 2), directed=False)[1][of[on]]
    # (numbered in the order of the faces)
    _one, first, lab = np.unique(one, return_index=True, return_inverse=True)
    lab = np.argsort(np.argsort(first))[lab.ravel()]
    ends, foot = walls[:, :4].reshape(-1, 2, 2), np.full(lab.max() + 1, np.inf)
    lo, hi = np.full((len(foot), 2), np.inf), np.full((len(foot), 2), -np.inf)
    np.minimum.at(lo, lab, ends.min(1))
    np.maximum.at(hi, lab, ends.max(1))
    np.minimum.at(foot, lab, walls[:, 4])
    slim = (hi - lo).max(1) <= wide
    return np.c_[0.5 * (lo + hi), foot][slim]


def _lowest_floor(faces: _t.Iterable) -> tuple[np.ndarray, np.ndarray]:
    """``(corner, heights)``: per cell the lowest face seen from above (inf: none) of
    ``faces`` (``Models.faces``)."""
    p = [np.zeros((0, 3))]
    for v, f in faces:
        t = v[f]
        up = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        # (a face drawn runs clockwise seen from its front, :func:`_points`)
        t = t[-up[:, 2] > _LEVEL * np.maximum(np.linalg.norm(up, axis=1), 1e-9)]
        p.append(_spread(t[:, :, [0, 2, 1]], _UP)[:, [0, 2, 1]])
    q = np.concatenate(p)
    if not len(q):
        return np.zeros(2), np.full((1, 1), np.inf)
    lo = np.floor(q[:, :2].min(0)) - 2.0 * CELL_M
    i, j = ((q[:, :2] - lo) / CELL_M).astype(int).T
    low = np.full((i.max() + 3, j.max() + 3), np.inf)
    np.minimum.at(low, (i, j), q[:, 2])
    return lo, low


def _floors(ground: Ground, dem, law) -> list[tuple[float, dict[int, Shape]]]:
    """What may be the floor of a trench: ``(level, the shapes on it by number)``, each
    the flat shapes of one structure on one level, his or ours, no farther apart than a
    line of sight (:func:`_far`), somewhere as wide as a road, with ground a storey
    or more over it in sight.  A cut of his is room for a
    model, no level: it stays as he drew it (MEASURED KMRY 36.582331,-121.832847: two
    under the terraces of a hillside, 25 m down)."""
    far = sight_m(law)
    flat = [s for s in ground.ground() if s.cls != "cut" and max(s.z) - min(s.z) <= ON_LEVEL_M]
    tree = shapely.STRtree([s.polygon for s in flat])
    a, b = tree.query(tree.geometries, predicate="dwithin", distance=far)
    z, of = (np.array(q) for q in zip(*((np.mean(s.z), s.structure) for s in flat),
                                      strict=True)) if flat else (np.zeros(0),) * 2
    one = (of[a] == of[b]) & (np.abs(z[a] - z[b]) <= ON_LEVEL_M)
    _n, group = connected_components(sparse.coo_matrix(
        (np.ones(one.sum()), (a[one], b[one])), (len(flat),) * 2), directed=False)

    tunnel = law.tables.structures.tunnel
    out, wide = [], float(tunnel.lane_width_m) * float(tunnel.default_lanes)
    for g in range(_n):
        on = [flat[k] for k in np.flatnonzero(group == g)]
        level = float(np.average([np.mean(s.z) for s in on], weights=[s.polygon.area for s in on]))
        plan = canonical_union([s.polygon for s in on])
        if plan.buffer(-0.5 * wide).is_empty:
            continue
        x0, y0, x1, y1 = plan.buffer(far).bounds
        near = np.stack([q.ravel() for q in np.meshgrid(
            np.arange(x0, x1, wide), np.arange(y0, y1, wide))])
        shapely.prepare(plan)
        near = near[:, shapely.dwithin(plan, shapely.points(*near), far)]
        if np.nanmax(dem.z_many(*near)) - level >= storey_m(law):
            out.append((level, {s.n: s for s in on}))
    return sorted(out, key=lambda q: -sum(s.polygon.area for s in q[1].values()))


def _under(plan, z: float, dem) -> np.ndarray:
    """How far the level ``z`` lies under the survey along the outer edge of ``plan``."""
    edge = np.concatenate([shapely.get_coordinates(q.exterior.segmentize(2.0 * SMALL_M))
                           for q in shapely.get_parts(plan.buffer(0.5 * CELL_M))])
    return dem.z_many(*edge.T) - z


def sight_m(law) -> float:
    """The longest line of sight between two pieces of one level: two roads of his wide."""
    return 2.0 * float(law.tables.structures.building_pad.author_road_max_width_m)


def ways_off(ground: Ground, osm_ways) -> tuple:
    """INSIDE A COMPLEX THE OBJECTS ALONE GIVE THE LEVELS (owner RULINGS 2026-12-24b): the
    ``osm_ways`` ended (``road_ways.off_ground``) at the levels a complex gives
    (``Ground.levels``), his ramps, roads and cuts that touch one, and his ramps
    between walls (``Ground.between``); a sloped floor of ours as well (MEASURED LFLL
    45.70053,5.07270: a farm track cut 200 m of a railway's floor away).  Away from those
    the street beside, and the one over his ground at the survey, keeps the ground
    (``planar/author_pads``).
    MEASURED KPHX: a kilometre of flat floor between the terminals' walls, seven
    mapped roads in it from 1.5 m under to 4.7 m over it; 33.434605,-112.006138, the
    street up to a bridge over his ramp opened his wall beside it, a step of 1 m."""
    here = ground.ground()
    floors = shapely.union_all([s.polygon for s in here if s.n in ground.levels])
    shapely.prepare(floors)
    return off_ground(osm_ways, shapely.union_all([floors, *(
        s.polygon for s in here if s.key in ground.between
        or (s.kind == "floor" or s.n not in ground.added) and ground.on_road(s)
        and floors.dwithin(s.polygon, 0.5 * CELL_M))]),
        shapely.union_all([ground.shut, *(s.line for s in ground.of("wall"))]))


def among(ground: Ground, models, dem, law) -> tuple[Ground, str]:
    """``(ground, its log line)``: the ground AMONG the objects of a complex in a trench
    (:func:`_floors`), between two pieces of its floor and between it and the walls
    that stand on it, is that floor, flat to the foot of each wall (owner RULINGS
    2026-12-24b; :func:`_in_sight`): road levels of the same structure and height.  A
    trench is a storey or more under the survey along most of the edge that gives it
    (MEASURED KPHX: the terminals', a kilometre long, 4.2 m).  Nearer the survey, and
    over it, the ground between his objects is graded to them as any other (KMRY:
    every level of its terminal, 1.3 m at most; KPHX: the piers on the apron's own
    level, and the station at 24th Street 8 m up: owner RULINGS 2026-12-24c)."""
    if not (floors := _floors(ground, dem, law)):
        return ground, ""
    n, shut, hidden = max(s.n for s in ground.shapes), [], set()
    models.read((p.dsf, p.rows) for p in ground.placed)
    walls = models.walls(((p.dsf, r, p.z) for p in ground.placed for r in p.rows), ON_LEVEL_M)
    # (its parts: a level is laid against those it meets, never the whole again.  MEASURED
    # LOWS: a town of 3,681 houses, each on its own ground, an hour)
    taken = shapely.get_parts(canonical_union([s.polygon for s in ground.ground()]))
    new: list[Shape] = []
    levels: list[tuple[float, dict[int, Shape]]] = []
    for z, level in floors:
        of = next(iter(level.values())).structure
        more, barred = _in_sight(ground, level, z, walls, law)
        if np.nanmedian(_under(canonical_union([more, *(
                s.polygon for s in level.values())]), z, dem)) < storey_m(law):
            continue
        levels.append((z, level))
        met = shapely.STRtree(taken).query(more)
        for p in hole_free_parts(shapely.difference(more, shapely.union_all(taken[met])),
                                 _SPECK_M2):
            pts = tuple(map(tuple, shapely.get_coordinates(p.exterior)[:-1].tolist()))
            new.append(Shape("pad", of, n + len(new) + 1, pts, (round(z, 3),) * len(pts)))
        taken = np.r_[np.delete(taken, met), shapely.get_parts(
            canonical_union([*taken[met], more]))]
        shut.append(barred)
        hidden |= _behind(ground, of, z, canonical_union([
            more, *(s.polygon for s in level.values())]), taken, barred, law)
    if not levels:
        return ground, ""
    mine = frozenset(s.n for s in new)
    return _dc.replace(ground, shapes=(*(s for s in ground.shapes if s.n not in hidden), *new),
                       added=ground.added | mine,
                       roads=ground.roads | mine, levels=mine.union(*(q for _z, q in levels)),
                       shut=shapely.union_all(shut)), (
        f"{sum(s.polygon.area for s in new):.0f} m2 among the objects of a complex are at "
        f"their level, in {len(new)} pad(s), at {len(levels)} level(s) a storey under the survey "
        f"({', '.join(f'{z:.2f}' for z, _q in levels)})")


def _behind(ground: Ground, of: int, z: float, trench, floor, barred, law) -> set[int]:
    """The drawn surfaces of the structure ``of`` (``Ground.limits``) no storey over the
    level ``z`` that limit no ground: those over the ``trench`` alone, which has its level
    under them (at the top of its wall they held the street behind it down to it), and those
    that run on from there past a wall it ends at (``barred``), nowhere else out of the
    ``floor`` his ground and ours make, and climb no storey there (each cut from its
    surface within ``ON_LEVEL_M``): they lead to no ground, so they lie in it (MEASURED KPHX
    33.434733,-112.007094: a slab under a garage's bridge deck, 5 m past the wall, drew the
    apron and a street down 3.6 m to it; the deck's own ramps, 33.434874,-112.006283, go
    on up from the trench to it)."""
    top, limits = z + storey_m(law), [s for s in ground.limits() if s.structure == of]
    trench = parts_met(trench)
    out = {s.n for s in limits if min(s.z2) > z - ON_LEVEL_M and max(s.z2) < top
           and s.polygon.difference(trench(s.polygon)).area <= _SPECK_M2}
    stay: set[int] = set()
    meets = parts_met(floor)
    drawn = [(s, q) for s in limits
             for q in polygon_parts_with_area(s.polygon.difference(meets(s.polygon)))
             if q.area > _SPECK_M2]
    if not drawn:
        return out
    plans = [q for _s, q in drawn]
    i, j = shapely.STRtree(plans).query(plans, predicate="dwithin", distance=ON_LEVEL_M)
    low, high = (np.array([f(s.z2) for s, _q in drawn]) for f in (min, max))
    on = np.maximum(low[i], low[j]) - np.minimum(high[i], high[j]) <= 2.0 * ON_LEVEL_M
    lab = connected_components(sparse.coo_matrix(
        (np.ones(on.sum()), (i[on], j[on])), (len(drawn),) * 2), directed=False)[1]
    # (not the last of the floor, along the wall's own far face; a part of it is opened
    # where a run comes to it, not all of the floor for every level)
    parts = shapely.get_parts(shapely.difference(floor, barred))
    tree, near = shapely.STRtree(parts), 0.5 * CELL_M
    opened = functools.cache(lambda k: parts[k].buffer(-CELL_M).buffer(CELL_M))
    order = np.argsort(lab, kind="stable")
    for run in np.split(order, np.flatnonzero(np.diff(lab[order])) + 1):
        behind = high[run].max() < top and (
            past := canonical_union([plans[n] for n in run])).dwithin(barred, near)
        if behind:
            past = shapely.difference(past, barred)
            behind = not any(past.dwithin(opened(k), near) for k in tree.query(
                past, predicate="dwithin", distance=2.0 * near).tolist())
        (out if behind else stay).update(drawn[n][0].n for n in run)
    return out - stay


def _in_sight(ground: Ground, level: _t.Mapping[int, Shape], z: float, walls: np.ndarray, law):
    """``(plan, the walls it ends at)``: what lies BETWEEN the floor at ``z``,
    the shapes ``level`` by number, and the walls that stand on it: on a straight
    line no longer than :func:`_far` from
    the floor to a wall or to more floor, over no wall and no ground of another
    level; and the holes of that.  A wall stands on it where the upright faces
    ``walls`` (``Models.walls``), or one stated in the file, come down to it and go up
    ``wall_min_h_m`` (:func:`_stands`), ``wall_min_len_m`` long: a column hides nothing.  A
    floor narrower than three cells is a wall's own foot and sees nothing: the
    ground behind a retaining wall is the upper level's (MEASURED KPHX
    33.434733,-112.007094: the apron at the end of a garage's bridge)."""
    far = sight_m(law)
    og = law.tables.structures.outline_groups
    least, plan = float(og.wall_min_len_m), canonical_union([s.polygon for s in level.values()])
    lo = np.array(plan.bounds[:2]) - far - 2.0 * CELL_M
    size = tuple(np.ceil((np.array(plan.bounds[2:]) + far + 2.0 * CELL_M - lo)
                         / CELL_M).astype(int))
    x, y = (lo[k] + CELL_M * (np.arange(size[k]) + 0.5) for k in (0, 1))
    others = np.array([s.polygon for s in ground.ground() if s.n not in level], object)
    here = shapely.intersects(others, shapely.box(*lo, *(lo + CELL_M * np.array(size))))
    floor, shut = (shapely.contains_xy(q, *np.meshgrid(x, y, indexing="ij")) for q in (
        plan, canonical_union(others[here])))
    q = np.concatenate([walls, *(np.c_[p[:-1], p[1:], np.minimum(lo_[:-1], lo_[1:]),
                                       np.maximum(hi[:-1], hi[1:])] for p, lo_, hi in (
        (np.array(s.pts, float), np.array(s.z2, float), np.array(s.z, float))
        for s in ground.of("wall")))])
    wall = _stands(q, z, float(og.wall_min_h_m), lo, size)
    lab, n = ndimage.label(wall, np.ones((3, 3)))
    side = np.array([False, *(max(s.stop - s.start for s in b) * CELL_M >= least
                              for b in ndimage.find_objects(lab))])
    wall = side[lab]
    thick = ndimage.binary_dilation(wall)       # (a line aslant slips through one cell)
    whole = floor | _sight(floor, thick, shut, far)
    holes, n = ndimage.label(ndimage.binary_fill_holes(whole | wall) & ~whole)
    # (not the hollow of a wall drawn as two faces, narrower than a floor that sees:
    # MEASURED KPHX 33.434740,-112.006600, two walls of a garage, 73 m of trench in
    # each; nor a court round other ground)
    beside = np.unique(holes[ndimage.binary_dilation(whole, iterations=2)
                             & ndimage.binary_opening(holes > 0, np.ones((3, 3)))])
    whole |= np.isin(holes, np.setdiff1d(beside, np.r_[0, np.unique(holes[shut])]))
    # (as far as the wall itself: its thickness holds the step)
    whole |= thick & ~shut & ndimage.binary_dilation(whole)
    return tuple(_plan(m & ndimage.binary_dilation(whole), lo) for m in (whole | wall, thick))


def _stands(q: np.ndarray, z: float, tall: float, corner, size) -> np.ndarray:
    """The cells where the upright faces ``q`` make a wall ``tall`` or more over the level
    ``z``: from a foot less than that over it (a gap no higher than the least wall is
    no opening: the foot of a retaining wall stands on its own verge) up without a gap,
    one wall being often drawn as a base and what stands on it."""
    ends = q[:, :4].reshape(-1, 2, 2)
    q = q[((ends.max(1) >= corner) & (ends.min(1) <= corner + CELL_M * np.array(size))).all(1)]
    lines = shapely.segmentize(shapely.linestrings(q[:, :4].reshape(-1, 2, 2)), 0.5 * CELL_M)
    xy, of = shapely.get_coordinates(lines, return_index=True)
    at = np.floor((xy - corner) / CELL_M).astype(int)
    inside = ((at >= 0) & (at < size)).all(axis=1)
    cell, (lo, hi) = np.ravel_multi_index(at[inside].T, size), q[of[inside], 4:].T
    top = np.full(size[0] * size[1], -np.inf)
    on = np.zeros(len(cell), bool)
    while (more := ~on & ((lo < z + tall) | (lo <= top[cell] + ON_LEVEL_M))).any():
        np.maximum.at(top, cell[more], hi[more])
        on |= more
    return top.reshape(size) >= z + tall


def _sight(floor: np.ndarray, thick: np.ndarray, shut: np.ndarray, far: float) -> np.ndarray:
    """The cells on a straight line of at most ``far`` metres (along the grid or its
    diagonals) from ``floor`` to one of ``thick``, the walls, or to more floor, across
    no wall and nothing of ``shut`` (:func:`_in_sight`).  A strip up to a wall no wider than
    the wall's own end shows (two faces of it and :data:`CELL_M` each side as ``thick``) lies
    before no wall: it is none (LGAV 37.934747,23.942090: two ditches from a platform's
    end to the walls of a bridge)."""
    open_ = floor & ~thick
    seen = ndimage.binary_propagation(ndimage.binary_opening(open_, np.ones((3, 3))), mask=open_)
    to_floor, to_wall = np.zeros((2, *floor.shape), bool)
    for turn in range(4):
        a, b, c, d, e = (np.rot90(m, turn) for m in (
            seen, thick | shut | floor & ~seen, open_, thick, shut))
        for aside in (0, 1):
            step = CELL_M * math.hypot(1.0, aside)
            from_ = _since(a, b, aside, step)
            for got, at, no in ((to_floor, c, d | e), (to_wall, d, c | e)):
                way = from_ + _since(at[::-1, ::-1], no[::-1, ::-1], aside, step)[::-1, ::-1]
                got |= np.rot90(way <= far, -turn)
    to_wall &= ndimage.binary_opening(to_floor | to_wall | floor | thick | shut, np.ones((5, 5)))
    return (to_floor | to_wall) & ~shut


def _since(source: np.ndarray, block: np.ndarray, aside: int, step: float) -> np.ndarray:
    """How far each cell lies from the last of ``source`` before it along the first
    axis, ``aside`` cells over per row, ``step`` long each; inf: none, or a ``block``
    between."""
    out = np.full(source.shape, np.inf)
    last = np.full(source.shape[1], np.inf)
    for i, (at, no) in enumerate(zip(source, block, strict=True)):
        if aside:
            last = np.r_[np.inf, last[:-1]]
        last = out[i] = np.where(at, 0.0, np.where(no, np.inf, last + step))
    return out

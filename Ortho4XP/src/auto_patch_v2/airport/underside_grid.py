"""ONE MAP OF UNDERSIDES WHERE THE AUTHOR SHAPED NO GROUND (owner RULINGS
2026-12-21c): the pack's models outside its authored ground, drawn from below
onto one grid.  No object is told from another, grouped, seated or moved.

A model there is placed at a height over the ground at its own origin, so all
heights of the map are over ONE level its connected area has yet to be given
(``planar/underside_pads``).  Per cell the map keeps what our ground must stay
under; per area, the plan that stands on the level itself and the origins that
have to lie on it.

Nothing here names an airport, a pack or a resource.
"""
from __future__ import annotations

import dataclasses as _dc
import os
import re
import typing as _t

import numpy as np
import shapely
from scipy import ndimage

from ..geom.authored_ground import Ground, Shape
from ..geom.parts import polygon_parts_with_area
from ..model.placement import KIND_MSL, KIND_ON_GROUND
from .dsf_rows import placement_rows
from .obj8 import parse_obj8

__all__ = ["Area", "undersides_of", "with_pads"]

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
#: his ground this near an area stands at its level (m)
_BESIDE_M = 2.0
#: a slice of the map smaller than this holds no ground down (m2)
_SPECK_M2 = 4.0
#: an underside this far over the survey (m) asks nothing of ground that is
#: never over the survey there
_FAR_M = 1.0
#: a point's kind: of a face seen from above, from below, of a wall
_UP, _DOWN, _FOOT = 0, 1, 2


class Area(_t.NamedTuple):
    """One connected area of the map, heights over its own level."""

    #: the plan that stands on the level (floors and wall feet, filled)
    stands: _t.Any
    #: the origins of its models
    origins: np.ndarray
    #: ``(height, plan)``: what our ground stays under
    over: tuple[tuple[float, _t.Any], ...]


def undersides_of(pack_root: str, texts: _t.Iterable[str], ground: Ground, to_xy
                  ) -> tuple[Area, ...]:
    """The areas of the pack's DSF dumps ``texts`` outside ``ground``."""
    own = ground.plan
    shapely.prepare(own)
    pts, origins, of = _placed(pack_root, texts, own, to_xy)
    if not len(pts):
        return ()
    lo = pts[:, :2].min(0) - 2.0 * CELL_M
    size = tuple(np.ceil((pts[:, :2].max(0) + 2.0 * CELL_M - lo) / CELL_M).astype(int) + 1)
    i, j = ((pts[:, :2] - lo) / CELL_M).astype(int).T
    z, kind = pts[:, 2], pts[:, 3].astype(int)
    low, sunk = np.full(size, np.inf), np.full(size, np.inf)
    level = np.zeros(size, bool)
    flat, up = kind != _FOOT, kind == _UP
    np.minimum.at(low, (i[flat], j[flat]), z[flat])
    np.minimum.at(sunk, (i[up], j[up]), z[up])
    on = np.where(flat, np.abs(z), z) <= ON_LEVEL_M
    level[i[on], j[on]] = True
    # a floor under the level counts where nothing at the level lies over it
    z = np.where((sunk < -ON_LEVEL_M) & ~level, sunk, np.where(low > ON_LEVEL_M, low, np.inf))
    stands = ndimage.binary_fill_holes(ndimage.binary_closing(np.pad(level, 2), iterations=2)
                                       )[2:-2, 2:-2]
    lab, n = ndimage.label(stands | np.isfinite(z), np.ones((3, 3)))
    x, y = (lo[i] + CELL_M * (np.arange(size[i]) + 0.5) for i in (0, 1))
    ours = ~shapely.contains_xy(own, *np.meshgrid(x, y, indexing="ij"))
    # (an origin may lie outside its model: it belongs to the area of its faces)
    pair, count = np.unique(of.astype(np.int64) * (n + 1) + lab[i, j], return_counts=True)
    who, where = np.divmod(pair[np.argsort(count, kind="stable")], n + 1)
    home = np.zeros(len(origins), int)
    home[who] = where                       # (the most of its points come last)
    out = []
    for k, box in enumerate(ndimage.find_objects(lab), 1):
        here = (lab[box] == k) & ours[box]
        if here.sum() * CELL_M ** 2 < LEAST_M2:
            continue
        corner = lo + CELL_M * np.array([s.start for s in box])
        zz = np.where(here, z[box], np.inf)
        step = np.floor(zz / _SLICE_M)
        out.append(Area(_plan(here & stands[box], corner), origins[home == k], tuple(
            (float(zz[m].min()), _plan(m, corner)) for h in np.unique(step[np.isfinite(step)])
            for m in [step == h])))
    return tuple(out)


def with_pads(ground: Ground, areas: _t.Sequence[Area], dem) -> Ground:
    """``ground`` with a pad at every area's level, its models' origins on it,
    and what our ground stays under there as derived decks (:meth:`Ground.
    limits`).  An area's level is the author's ground where that lies beside it,
    else the survey's along its edge (median).  Beside him it is his: at that
    height, moving with him.  Every other pad states none: it is one of our own
    building pads, flat at the level its frontage gives it (``authored_ground.
    buildings``) -- MEASURED KMRY: hangars on an apron the law holds 3 m over
    the survey, their pads pinned at the survey, had no legal solve."""
    his = ground.ground()
    tree = shapely.STRtree([s.polygon for s in his])
    n = max((s.n for s in ground.shapes), default=-1)
    free = max((s.structure for s in ground.shapes), default=0)
    new: list[Shape] = []
    for a in areas:
        if a.stands.is_empty and not len(a.origins):
            continue
        plan = shapely.union_all([a.stands, *shapely.buffer(
            shapely.points(a.origins), 1.5 * CELL_M)])
        xy = shapely.get_coordinates(shapely.segmentize(plan.boundary, 2.0 * CELL_M))
        at, on = tree.query(shapely.points(xy), predicate="dwithin", distance=_BESIDE_M)
        z = np.concatenate([his[int(k)].at(xy[at[on == k]]) for k in np.unique(on)]) \
            if len(at) else np.asarray(dem.z_many(xy[:, 0], xy[:, 1]), float)
        z = z[np.isfinite(z)]
        if not len(z):
            continue
        level = round(float(np.median(z)), 3)
        if len(at):
            of = his[int(np.bincount(on).argmax())].structure
        else:
            of = free = free + 1

        def add(kind: str, q, h: "float | None", of: int = of) -> None:
            nonlocal n
            for p in polygon_parts_with_area(q):
                if p.area < _SPECK_M2:
                    continue
                pts = tuple(map(tuple, shapely.get_coordinates(p.exterior)[:-1].tolist()))
                n += 1
                new.append(Shape(kind, of, n, pts, () if h is None else (h,) * len(pts),
                                 (h,) * len(pts) if kind == "deck" else (), derived=kind == "deck"))
        add("pad", plan, level if len(at) else None)
        for h, q in a.over:
            # (far over the survey nothing of ours comes near it)
            xy = shapely.get_coordinates(q)
            if q.area >= _SPECK_M2 and level + h < np.nanmax(
                    np.asarray(dem.z_many(xy[:, 0], xy[:, 1]), float)) + _FAR_M:
                add("deck", q, round(level + h, 3))
    return _dc.replace(ground, shapes=(*ground.shapes, *new),
                       added=frozenset(s.n for s in new if s.kind == "pad" and s.z))


def _placed(pack_root: str, texts, own, to_xy) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(points, origins, of)``: the points of the large models over ground
    of ours, east, north, over their origin's ground, and their kind; the
    origins, and each point's among them."""
    models: dict[str, "np.ndarray | None"] = {}
    pts, origins = [], []
    for text in texts:
        lines = text.splitlines()
        defs = [ln.split(None, 1)[1].strip() for ln in lines if ln.startswith("OBJECT_DEF ")]
        for _o, _i, t in placement_rows(lines):
            name = defs[int(t[1])]
            if t[0] == KIND_MSL or not name.lower().endswith(".obj"):
                continue
            e, n = to_xy(float(t[2]), float(t[3]))
            if shapely.contains_xy(own, e, n):
                continue
            if name not in models:
                models[name] = _points(os.path.join(pack_root, *name.split("/")))
            m = models[name]
            if m is None:
                continue
            hdg, over = (t[4], 0.0) if t[0] == KIND_ON_GROUND else (t[5], float(t[4]))
            h = np.radians(float(hdg))
            x, y, z = m[:, 0], m[:, 1], m[:, 2]
            pts.append(np.c_[e + x * np.cos(h) - z * np.sin(h), n - x * np.sin(h) - z * np.cos(h),
                             y + over, m[:, 3]])
            origins.append((e, n))
    of = np.repeat(np.arange(len(pts)), [len(p) for p in pts])
    return (np.concatenate(pts) if pts else np.zeros((0, 4)),
            np.array(origins, float).reshape(-1, 2), of)


def _points(path: str) -> "np.ndarray | None":
    """``(n, 4)`` points over a model's solid triangles as it is drawn from
    near by, x, y, z and kind, one per half cell and :data:`_SLICE_M` of
    height; ``None`` for a small one or none (a stand-in for afar)."""
    try:
        with open(path, "rb") as fh:
            lods = [float(v) for v in re.findall(rb"ATTR_LOD\s+([\d.]+)", fh.read())]
        if lods and min(lods) > 0.0:
            return None
        g = parse_obj8(path, at_rest=True)
    except (OSError, ValueError, IndexError):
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
    p = np.concatenate([_spread(t[kind == k], k) for k in (_UP, _DOWN, _FOOT)])
    if not len(p):
        return None
    key = np.floor(np.c_[p[:, [0, 2]] * 2.0 / CELL_M, p[:, 1] / _SLICE_M, p[:, 3]]).astype(np.int64)
    key -= key.min(0)
    one = np.ravel_multi_index(tuple(key.T), tuple(key.max(0) + 1))
    return p[np.unique(one, return_index=True)[1]]


def _spread(t: np.ndarray, kind: int) -> np.ndarray:
    """Points no further apart than half a cell over the triangles ``t``; of a
    wall (:data:`_FOOT`) its edges, near the level alone."""
    if kind == _FOOT:
        t = t[t[:, :, 1].min(1) <= ON_LEVEL_M] if len(t) else t
    e = t - np.roll(t, 1, axis=1)
    side = np.hypot(e[:, :, 0], e[:, :, 2]).max(1, initial=0.0) if len(t) else np.zeros(0)
    reps = np.clip(np.ceil(2.0 * side / CELL_M).astype(int), 1, 2000)
    out = [np.zeros((0, 4))]
    for r in np.unique(reps):
        u = np.arange(r + 1) / r
        a, b = np.meshgrid(u, u) if kind != _FOOT else (np.r_[u, 0 * u, u], np.r_[0 * u, u, 1 - u])
        uv = np.c_[a.ravel(), b.ravel()]
        uv = uv[uv.sum(1) <= 1.0 + 1e-9]
        k = t[reps == r]
        for q in np.array_split(k, len(k) * len(uv) // 4_000_000 + 1):
            a, b, c = (q[:, None, i] for i in range(3))
            p = (a + uv[None, :, :1] * (b - a) + uv[None, :, 1:] * (c - a)).reshape(-1, 3)
            p = p[p[:, 1] <= ON_LEVEL_M] if kind == _FOOT else p
            out.append(np.c_[p, np.full(len(p), float(kind))])
    return np.concatenate(out)


def _plan(mask: np.ndarray, corner):
    """The cells of ``mask`` as one plan, its stairs taken off."""
    m = np.pad(mask, ((0, 0), (1, 1))).astype(np.int8)
    d = np.diff(m, axis=1)
    i, a = np.nonzero(d == 1)
    _i, b = np.nonzero(d == -1)
    x, y = corner[0] + CELL_M * i, corner[1]
    q = shapely.union_all(shapely.box(x, y + CELL_M * a, x + CELL_M, y + CELL_M * b))
    return shapely.make_valid(shapely.simplify(q, 0.75 * CELL_M))

"""WHAT OF A PACK'S AUTHORED GROUND AND MODELS BELONGS TOGETHER (owner RULINGS
2026-12-24a, 24c): the models that stand near together are one COMPLEX.  It keeps
his heights and takes one height change (``constraints/authored_ground``); nothing
in it moves against anything else.  A long rail track that alone joins two of them
tilts between them (2026-12-25b, :func:`_tracks`); any other joins what it
connects.  A sheet of his ground joins nothing: what of it a complex stands on goes with it, the
rest is ours, and what stands there follows our ground (:func:`_standing`,
:func:`_numbered`).

HIS HEIGHT of a model the pack places over the ground (an ``OBJECT`` or
``OBJECT_AGL`` row) is (1) his own ground at its origin, else (2) that of the
models it was drawn with, else (3) over the level he states near it that lies
over our survey as his ground there does, or (4), for a taxiway bridge that
would leave its ends off the ground, where they meet it (:class:`_Heights`).  With none of
these (nothing of his within :data:`_REACH_M`) the model stays on our ground
and is bound to nothing; the log says how many.
MEASURED, by hiding the height of the models 15 m or larger that he fixes on
the ground, each alone: within 0.1 m and 0.5 m for 138 and 150 of 165 at KPHX,
42 and 43 of 44 at KMRY, 111 and 115 of 126 at KDFW; with half of each airport
hidden at once 130 and 145, 42 and 43, 109 and 113.

Geometry only: no name, no airport (RULINGS 05e).
"""
from __future__ import annotations

import contextlib
import dataclasses as _dc
import functools as _ft
import itertools
import os
import time
import typing as _t
from collections import Counter
from types import SimpleNamespace

import numpy as np
import shapely
from scipy.spatial import cKDTree

from ..geom.authored_ground import (
    NEAR_M, STEP_M, Bend, Ground, Placed, Shape, ground_fit, on_triangles, runs_of)
from ..geom.exact import dist
from ..geom.fixed_overlay import canonical_union
from ..geom.place_matrix import anchor_at, place
from ..geom.rotated_rect import rectangle_axes, rotated_rectangle
from ..geom.union_find import find_root
from ..law.tables import ground_fit_figures, storey_m
from ..model import clocks as _clocks
from ..model.placement import KIND_MSL, KIND_ON_GROUND
from . import authored_ground as _authored
from . import outline_nodes as _on
from . import underside_grid as _undersides
from .contact import _point_tri_dist2_rows
from .deck_signature import bridge_lines, bridge_plans
from .dem import on_survey
from .dsf_rows import placement_rows
from .file_readings import file_shas
from .frame_entry import quantum
from .line_object import columns_of, is_line_outline, is_line_shaped, line_law
from .obj8 import PlacedObject, ResourceCache, solid_components
from .obj8_split import has_motion
from .object_floor import _shell_candidate, trench_shells
from .outline_walls import is_wall, may_be_wall
from .pool import SharedArrays, WorkPool, attach
from .stage_cache import value_digest
from .tunnel_objects import _tunnel_ways
from .wall_class import WallComponent
from .wall_geometry import _band_polygon, _straight_runs, farthest_ends
from .wall_sides import sides_on_ground, upper_ground

__all__ = ["derived", "reads"]

#: two solid parts this near touch (m)
_TOUCH_M = 0.1
#: a model narrower and lower than this is a loose item (m)
_LOOSE_M, _LOOSE_H_M = 8.0, 2.5
#: a model whose height is unknown is matched to its neighbours from this size
#: on (m): below, a vehicle's floor fits any slab
_MATCH_M = 15.0
#: the cross-sections: how far apart they are tried (m), read at how many
#: places, how far round each, and the step of a height (m)
_WINDOW_M, _PLACES, _ROUND_M, _BIN_M = 20.0, 200, 1.5, 0.05
#: two models are drawn at ONE zero where more level faces than this meet at a
#: place (a floor and a roof are two, and fit anywhere), and half as many as at
#: their best fit
_FLOORS = 2.2
#: a level he states bears on a model this near its feet (m), one this near
#: twice as much; how far his ground may lie over our survey, or a roof he
#: stands a model on; how far round a foot the survey is read (m)
_REACH_M, _BESIDE_M, _OFF_M, _FOOT_ROUND_M = 300.0, 40.0, 5.0, 12.0
#: heights this near are one level of his (m)
_LEVEL_M = 0.3
#: what the survey says within this is weak: his ground is flatter (m)
_COARSE_M = 1.0
#: what the faces that meet its neighbours weigh, against one stated level, and
#: the places they must meet at to weigh half that
_JOINT, _FEW = 4.0, 10.0
#: a part stands on ground it comes this near over (m)
_STANDS_M = 1.0
#: a foot this near its own zero is on the ground it is placed on (m)
_FOOT_M = 0.3
#: what is no fence and larger is no aircraft (code F): roads and bridges in one (m)
_CRAFT_M = 80.0
#: what nobody sees of the ground under a house (m; owner RULINGS 2026-09-12y)
_GROUND_M = 0.5
#: the grid a track's plan is read on (m)
_CELL_M = 2.0
#: how much of a station's outline has walls down to one height
_ROUND_SHARE = 0.75
#: the triangle pairs of two models that are tried
_REST = 20_000
#: the boxes that are looked up at a time (:func:`_met`)
_RUN = 200


# ── geometry ─────────────────────────────────────────────────────────────

def _near_triangles(a: np.ndarray, b: np.ndarray, eps: float = _TOUCH_M
                   ) -> tuple[np.ndarray, np.ndarray]:
    """``(hit, at)``: do the triangles ``a[i]`` and ``b[i]`` (``(n, 3, 3)``)
    come within ``eps``, and a place where they do.  A corner on a face, an
    edge through one, two edges."""
    hit, at, todo = np.zeros(len(a), bool), np.zeros((len(a), 3)), np.arange(len(a))
    nxt = (1, 2, 0)

    def found(ok: np.ndarray, p: np.ndarray) -> np.ndarray:
        hit[todo[ok]], at[todo[ok]] = True, p[ok]
        return todo[~ok]
    for u, v in ((a, b), (b, a)):
        for i in range(3):
            x, y = u[todo], v[todo]
            todo = found(_point_tri_dist2_rows(x[:, i], y[:, 0], y[:, 1], y[:, 2])
                         <= eps * eps, x[:, i])
    for u, v in ((a, b), (b, a)):
        for i in range(3):
            todo = found(*_through(u[todo, i], u[todo, nxt[i]], v[todo]))
    for i in range(3):
        for j in range(3):
            d2, p = _edges(a[todo, i], a[todo, nxt[i]], b[todo, j], b[todo, nxt[j]])
            todo = found(d2 <= eps * eps, p)
    return hit, at


def _through(p: np.ndarray, q: np.ndarray, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Does the edge ``p q`` pass through the triangle ``t``, and where."""
    e1, e2, d, s = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0], q - p, p - t[:, 0]
    h = np.cross(d, e2)
    det = (e1 * h).sum(1)
    ok = np.abs(det) > 1e-12
    f = 1.0 / np.where(ok, det, 1.0)
    k = np.cross(s, e1)
    u, v, w = f * (s * h).sum(1), f * (d * k).sum(1), f * (e2 * k).sum(1)
    return ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (w >= 0) & (w <= 1), p + d * w[:, None]


def _edges(p, q, r, s) -> tuple[np.ndarray, np.ndarray]:
    """The squared distance of the edges ``p q`` and ``r s``, and the middle
    of their shortest line."""
    d1, d2, w = q - p, s - r, p - r
    a, e, b = ((x * y).sum(1) for x, y in ((d1, d1), (d2, d2), (d1, d2)))
    c, f = (d1 * w).sum(1), (d2 * w).sum(1)
    den = a * e - b * b
    a1, e1 = np.where(a < 1e-12, 1.0, a), np.where(e < 1e-12, 1.0, e)
    u = np.where(den > 1e-9 * a * e, np.clip((b * f - c * e) / np.where(den == 0, 1.0, den),
                                             0, 1), 0.0)
    v = np.where(e < 1e-12, 0.0, (b * u + f) / e1)
    u = np.where(v < 0, np.clip(-c / a1, 0, 1), np.where(v > 1, np.clip((b - c) / a1, 0, 1), u))
    u, v = np.where(a < 1e-12, 0.0, u), np.clip(v, 0, 1)
    x, y = p + d1 * u[:, None], r + d2 * v[:, None]
    return ((x - y) ** 2).sum(1), 0.5 * (x + y)


def _box_rows(t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Each triangle's lowest and highest corner values (``min(1)``, ``max(1)``
    of ``(n, 3, 3)``, which NumPy folds one row at a time)."""
    return (np.minimum(np.minimum(t[:, 0], t[:, 1]), t[:, 2]),
            np.maximum(np.maximum(t[:, 0], t[:, 1]), t[:, 2]))


def _met(tree: shapely.STRtree, boxes: _t.Callable, n: int, ok: _t.Callable,
         pick: "_t.Callable | None" = None) -> np.ndarray:
    """``tree.query`` of the ``n`` boxes ``boxes(run)`` gives, what is not ``ok(i, j)``
    left out run by run: a furnished building's parts all lie over one another (MEASURED
    KPDX: 0.18 million of one hall, 16 GB of pairs, all but a few of the hall with itself).
    ``pick(how many)``: those of them that are asked for, in that order; the others are
    counted and never held (KPDX: 20,000 of 172 million)."""
    @_ft.lru_cache(maxsize=1)
    def run(k: int) -> np.ndarray:
        i, j = tree.query(boxes(slice(k * _RUN, (k + 1) * _RUN)))
        keep = ok(i := i + k * _RUN, j)
        return np.stack([i[keep], j[keep]]).astype(np.int32)

    runs = range(-(-n // _RUN))
    if pick is None:
        return np.concatenate([np.zeros((2, 0), np.int32), *map(run, runs)], axis=1)
    end = np.cumsum([run(k).shape[1] for k in runs])
    p = np.array(pick(end[-1] if len(end) else 0))
    of, out = np.searchsorted(end, p, "right"), np.zeros((2, len(p)), np.int32)
    for k in np.unique(of).tolist():
        out[:, of == k] = run(k)[:, p[of == k] - (end[k - 1] if k else 0)]
    return out


def _pairs(a: np.ndarray, b: np.ndarray, room: float, most: "int | None" = None):
    """``(i, j)``: the triangles of ``a`` and ``b`` whose plan boxes come
    within :data:`_TOUCH_M` and whose heights within ``room``, shuffled (at
    ``most`` that many): what touches at all is found in the first look."""
    lo, hi = np.maximum(a.min((0, 1)), b.min((0, 1))), np.minimum(a.max((0, 1)), b.max((0, 1)))
    lo[2], hi[2] = lo[2] - room, hi[2] + room
    lo[:2], hi[:2] = lo[:2] - _TOUCH_M, hi[:2] + _TOUCH_M
    (al, ah), (bl, bh) = (_box_rows(t) for t in (a, b))
    ia, ib = (np.flatnonzero((low <= hi).all(1) & (high >= lo).all(1))
              for low, high in ((al, ah), (bl, bh)))
    if not len(ia) or not len(ib):
        return ia[:0], ib[:0]
    al, ah, bl, bh = al[ia], ah[ia], bl[ib], bh[ib]
    e = _TOUCH_M
    i, j = _met(
        shapely.STRtree(shapely.box(bl[:, 0] - e, bl[:, 1] - e, bh[:, 0] + e, bh[:, 1] + e)),
        lambda r: shapely.box(*al[r, :2].T, *ah[r, :2].T), len(al),
        lambda i, j: (al[i, 2] <= bh[j, 2] + room) & (bl[j, 2] <= ah[i, 2] + room),
        lambda n: np.random.default_rng(0).permutation(n)[:most])
    return ia[i], ib[j]


def _levels(t: np.ndarray, at: np.ndarray) -> list[np.ndarray]:
    """Per place ``at`` the heights of the near-level faces ``t`` round it,
    each once."""
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    size = np.linalg.norm(n, axis=1)
    flat = (np.abs(n[:, 2]) > 0.9 * np.maximum(size, 1e-9)) & (size > 0.02)
    t, n = t[flat], n[flat]
    if not len(t):
        return [np.zeros(0)] * len(at)
    i, j = shapely.STRtree(shapely.polygons(t[:, :, :2])).query(
        shapely.points(at), predicate="dwithin", distance=_ROUND_M)
    z = t[j, 0, 2] - ((at[i] - t[j, 0, :2]) * n[j, :2]).sum(1) / n[j, 2]
    u = np.unique(np.c_[i, np.round(z / 0.03)], axis=0)
    return np.split(0.03 * u[:, 1], np.searchsorted(u[:, 0], np.arange(1, len(at))))


def _joint_votes(a: np.ndarray, b: np.ndarray) -> "tuple | None":
    """HOW FAR ``a`` WOULD MOVE UP TO FIT ``b``: where they meet in plan, every
    difference of a level face of ``b`` and one of ``a`` round the same place;
    ``(differences, the most that could meet, places, contact size, where)``
    (``None``: they meet nowhere in plan)."""
    lo = np.maximum(a.min((0, 1)), b.min((0, 1)))[:2] - 2.0
    hi = np.minimum(a.max((0, 1)), b.max((0, 1)))[:2] + 2.0
    a, b = (t[(t.min(1)[:, :2] <= hi).all(1) & (t.max(1)[:, :2] >= lo).all(1)] for t in (a, b))
    if not len(a) or not len(b):
        return None
    i, j = _pairs(a, b, np.inf, _REST)
    flat = np.array([1.0, 1.0, 0.0])
    hit, at = _near_triangles(a[i] * flat, b[j] * flat)
    if not hit.any():
        return None
    at = np.unique(np.round(2.0 * at[hit, :2]), axis=0) / 2.0
    size = len(at)
    at = at[np.random.default_rng(0).permutation(size)[:_PLACES]]
    both = [(p, q) for p, q in zip(_levels(a, at), _levels(b, at), strict=True)
            if len(p) and len(q)]
    d = [(q[None] - p[:, None]).ravel() for p, q in both]
    return (np.concatenate(d) if d else np.zeros(0), sum(min(len(p), len(q)) for p, q in both),
            len(both), size, tuple(map(float, at.mean(0))))


def _bins(d: np.ndarray) -> np.ndarray:
    n = int(_WINDOW_M / _BIN_M)
    d = d[np.abs(d) <= _WINDOW_M]
    return np.convolve(np.bincount(np.round(d / _BIN_M).astype(int) + n, minlength=2 * n + 1),
                       np.ones(3), "same")


# ── the pack, read once ──────────────────────────────────────────────────

def _read(law, path: "str | tuple") -> "tuple | None":
    """A file's solid parts drawn over the terrain and seen from near by:
    ``(corners (n, 3, 3), triangles per part, class, line-shaped, moving)``."""
    if (g := _undersides.ground_model(path)) is None:
        return None
    parts, rules = solid_components(g), _on._rules(law)
    if not parts:
        return None
    tris = [c.tris[~g.under_terrain[c.idx]] if len(g.under_terrain) else c.tris for c in parts]
    kind = _on._classes(g, parts, rules)
    line = np.array([is_line_shaped(g, c, rules.line) for c in parts])
    n = np.array([len(t) for t in tris])
    on = n > 0
    moving = np.full(int(on.sum()), has_motion(g.path))
    return (g.vertices[np.concatenate(tris)].astype(np.float32), n[on], kind[on], line[on],
            moving) if on.any() else None


def _hollow(law, path: str) -> "tuple[bool, np.ndarray] | None":
    """May the file be a trench's shell, and the corners of its plan box; ``None``: it says
    nothing of the ground."""
    g = _undersides.ground_model(path)
    if g is None or not len(g.vertices):
        return None
    (x0, _y, z0), (x1, _y1, z1) = g.vertices.min(axis=0), g.vertices.max(axis=0)
    return _shell_candidate(g, law), np.array([(x0, z0), (x1, z0), (x1, z1), (x0, z1)])


def _off_shells(ground: Ground, root: str, texts: _t.Mapping[str, str], to_xy, osm_ways, dem,
                law) -> tuple[Ground, str]:
    """``(ground, log line)``: with the rows told that only stand in for a trench, and the
    parts of others (``object_floor.trench_shells``, owner RULINGS 2026-12-12m (1)).
    Asked only where a file that may be one stands at a mapped tunnel
    (``tunnel_objects.shell_corridor`` refuses every other), and then of what
    stands there and what is placed with it."""
    bores = [shapely.LineString(w.points)
             for w in _tunnel_ways(SimpleNamespace(osm_ways=osm_ways), law)]
    if not bores:
        return ground, ""
    rows = {}
    for dsf, text in sorted(texts.items()):
        lines = text.splitlines()
        defs = [s.split(None, 1)[1].strip() for s in lines if s.startswith("OBJECT_DEF ")]
        off = ground.objects[dsf].unread
        rows |= {(dsf, r): (defs[int(t[1])], t) for r, _l, t in placement_rows(lines)
                 if r not in off and defs[int(t[1])].lower().endswith(".obj")}
    paths = {f: os.path.join(root, *f.split("/")) for f in sorted({f for f, _t0 in rows.values()})}
    paths = {f: p for f, p in paths.items() if os.path.isfile(p)}
    with WorkPool(_law, (law,)) as pool:
        read = dict(zip(paths, pool.map(_hollow, list(paths.values()), law, chunk=8,
                                        what="authored ground: trench shells", unit="files"),
                        strict=True))
    read = {f: got for f, got in read.items() if got is not None}

    def stand(may_be: bool) -> tuple[list, np.ndarray]:
        """The rows of the files read (``may_be``: that may be a shell), placed, and their boxes."""
        at = [(k, f, t, tuple(map(float, anchor_at(to_xy, float(t[3]), float(t[2])))),
               float(t[4 if t[0] == KIND_ON_GROUND else 5]))
              for k, (f, t) in rows.items() if f in read and (read[f][0] or not may_be)]
        return at, shapely.polygons(np.array([np.c_[place(xy, turn, *read[f][1].T)] for
                                              _k, f, _t0, xy, turn in at]).reshape(-1, 4, 2))
    ob = law.tables.structures.tunnel.object
    _rows, may = stand(True)
    may = may[shapely.STRtree(bores).query(
        may, predicate="dwithin",
        distance=ob.bore_end_tolerance_m + ob.wall_face_max_thickness_m)[0]]
    if not len(may):
        return ground, ""
    at, boxes = stand(False)
    near = np.unique(shapely.STRtree(boxes).query(
        may, predicate="dwithin", distance=ob.author_ground_outer_m)[1])
    xy = np.array([a[3] for a in at])
    near = {i for got in cKDTree(xy).query_ball_point(xy[near], ob.cover_placement_tol_m)
            for i in got}
    objects = [PlacedObject(
        f"{dsf}:{r}", f, paths[f], xy, turn,
        0.0 if t[0] in (KIND_ON_GROUND, KIND_MSL) else float(t[4]), t[0],
        float(dem.z(*xy)), *[None] * 6)
        for (dsf, r), f, t, xy, turn in (at[i] for i in sorted(near))]
    shells, sheets = trench_shells(SimpleNamespace(
        dem=dem, osm_ways=osm_ways, dsf_objects=[SimpleNamespace(
            id=f"{dsf}:{r}", kind=KIND_MSL, y_offset_m=float(t[4]))
            for (dsf, r), (_f, t) in rows.items() if t[0] == KIND_MSL]), objects, ResourceCache(
                law.tables.structures.basin.min_solid_thickness_m, quantum(law)), law)
    of: dict[str, list[int]] = {}
    for dsf, r in rows:
        if f"{dsf}:{r}" in shells:
            of.setdefault(dsf, []).append(r)
    # (a file is read once for all its rows: one placed twice is left whole)
    once = Counter(f for f, _t0 in rows.values())
    less: dict[str, list[tuple]] = {}
    for (dsf, r), (f, _t0) in rows.items():
        if once[f] == 1 and (q := sheets.get(f"{dsf}:{r}")):
            less.setdefault(dsf, []).append((r, f, q))
    return _dc.replace(ground, objects={dsf: _dc.replace(
        d, shells=tuple(of.get(dsf, ())), sheets=tuple(less.get(dsf, ())))
        for dsf, d in ground.objects.items()}), "" if not of else (
        f"{len(shells)} model(s) only stand in for a trench, are not drawn and say nothing of "
        "the ground: " + ", ".join([*(rows[dsf, r][0] for dsf, rs in of.items() for r in rs), *(
            f"{len(q)} part(s) of {f}" for got in less.values() for _r, f, q in got)]))


class _Pack:
    """Every model of the pack once (``tri``: all their triangles; ``cut``:
    the first of each part) and every placement of them."""

    def __init__(self, ground: Ground, root: str, texts: _t.Mapping[str, str], to_xy, law,
                 workers: "int | None" = None) -> None:
        t0 = time.perf_counter()
        self.rows: list[tuple] = []             # (dsf, rows, file names, lat, lon, xy)
        self.at: list[np.ndarray] = []          # east, north, and the two plan axes
        self.other = 0                          # (placements of no .obj)
        level, kind, said = [], [], []
        by: dict[tuple, int] = {}
        for dsf in sorted(ground.objects):
            lines = texts.get(dsf, "").splitlines()
            defs = [s.split(None, 1)[1].strip() for s in lines if s.startswith("OBJECT_DEF ")]
            others = ground.objects[dsf].unread
            for r, _l, t in placement_rows(lines):
                name = defs[int(t[1])]
                if r in others:
                    continue
                if not name.lower().endswith(".obj"):
                    self.other += 1
                    continue
                n = by.setdefault((dsf, *t[0:1], *t[2:]), len(self.rows))
                if n == len(self.rows):
                    lat, lon = float(t[3]), float(t[2])
                    xy = anchor_at(to_xy, lat, lon)
                    flat = t[0] == KIND_ON_GROUND
                    self.rows.append((dsf, [], [], lat, lon, tuple(map(float, xy))))
                    e, nn = place(xy, float(t[4 if flat else 5]), np.array([0.0, 1.0, 0.0]),
                                  np.array([0.0, 0.0, 1.0]))
                    self.at.append(np.r_[e[0], nn[0], e[1:] - e[0], nn[1:] - nn[0]])
                    level.append(0.0 if flat else float(t[4]))
                    kind.append(t[0] == KIND_MSL)
                    said.append(ground.objects[dsf].over.get(r, np.nan))
                self.rows[n][1].append(r)
                self.rows[n][2].append(name)
        self.over, self.fixed = np.array(level, float), np.array(kind, bool)
        #: how far over his ground he placed a fixed one (nan: he states its height)
        self.said = np.array(said, float)
        self.xy = np.array([a[:2] for a in self.at], float).reshape(-1, 2)
        files = sorted({f for _d, _r, fs, *_ in self.rows for f in fs})
        with WorkPool(_law, (law,), workers=workers) as pool:
            got = pool.map(_read, [ground.file(root, f) for f in files], law,
                           chunk=8, what="authored ground: models", unit="files")
        self.of, tri, n, cls, line, moving, c = {}, [], [], [], [], [], 0
        for f, g in zip(files, got, strict=True):
            if g is not None:
                self.of[f] = np.arange(c, c + len(g[1]))
                c += len(g[1])
                for into, v in zip((tri, n, cls, line, moving), g, strict=True):
                    into.append(v)
        self.tri = np.concatenate(tri) if tri else np.zeros((0, 3, 3), np.float32)
        self.cut = np.r_[0, np.cumsum(np.concatenate(n) if n else [])].astype(int)
        self.cls = np.concatenate(cls) if cls else np.zeros(0, np.int8)
        self.line = np.concatenate(line) if line else np.zeros(0, bool)
        self.moving = np.concatenate(moving) if moving else np.zeros(0, bool)
        self.parts = [np.concatenate([self.of[f] for f in fs if f in self.of]
                                     + [np.zeros(0, int)]) for _d, _r, fs, *_ in self.rows]
        lo = np.minimum.reduceat(self.tri.min(1), self.cut[:-1]) if c else np.zeros((0, 3))
        hi = np.maximum.reduceat(self.tri.max(1), self.cut[:-1]) if c else np.zeros((0, 3))
        box = np.full((len(self.rows), 2, 3), np.nan)
        for k, p in enumerate(self.parts):
            if len(p):
                box[k] = lo[p].min(0), hi[p].max(0)
        self.foot = box[:, 0, 1]
        #: where a model's lowest corner is (east, north)
        self.foot_xy = self.xy.copy()
        flat = self.tri.reshape(-1, 3)
        least = np.array([3 * a + int(flat[3 * a:3 * b, 1].argmin()) for a, b in zip(
            self.cut[:-1], self.cut[1:], strict=True)], int)
        for k, p in enumerate(self.parts):
            if len(p):
                x, _y, w = flat[least[p[int(lo[p, 1].argmin())]]]
                a = self.at[k]
                self.foot_xy[k] = a[0] + a[2] * x + a[3] * w, a[1] + a[4] * x + a[5] * w
        self.high = (box[:, 1] - box[:, 0])[:, 1]
        self.size = np.hypot(*(box[:, 1] - box[:, 0])[:, [0, 2]].T)
        # (what the pack stands over the ground, up to a truck's or a lamp's
        # size, is loose at any height.  MEASURED KDFW: 1,836 fence panels,
        # posts and trucks, their rows beside a hall carried up to 4 m under;
        # and a model of many items is as large as the largest: a line of cars)
        self.stood = stood = ~self.fixed & (np.abs(self.over + self.foot) < _FOOT_M)
        item: dict[tuple, tuple] = {}
        for (_d, _r, fs, *_), p in zip(self.rows, self.parts, strict=True):
            if tuple(fs) not in item:
                item[tuple(fs)] = _largest(lo[p], hi[p]) if len(p) else (np.nan, np.nan)
        wide, tall = np.array([item[tuple(r[2])] for r in self.rows], float).reshape(-1, 2).T
        self.loose = (wide < _LOOSE_M) & (tall < _LOOSE_H_M) | stood & (wide < _MATCH_M)
        self.took = time.perf_counter() - t0

    def tris(self, k: int, parts: np.ndarray, z: float = 0.0) -> np.ndarray:
        return _placed({"tri": self.tri, "cut": self.cut}, self.at[k], parts, z)

    @contextlib.contextmanager
    def at_work(self, workers: "int | None" = None) -> _t.Iterator["_Pack"]:
        """The pack with its workers up (:meth:`each`), all of them on one copy of
        its triangles."""
        shared = SharedArrays({"tri": self.tri, "cut": self.cut})
        with shared, WorkPool(attach, (shared.spec,), workers=workers) as self._pool:
            of = [k for k, p in enumerate(self.parts) if len(p)]
            #: per model the box of each part over its zero (:func:`_boxes`)
            self.boxes = dict(zip(of, self.each(
                _boxes, [(self.at[k], self.parts[k]) for k in of],
                [(self.parts[k],) for k in of], "authored ground: boxes"), strict=True))
            yield self

    def each(self, fn: _t.Callable, tasks: _t.Sequence, parts: _t.Sequence, what: str,
             unit: str = "models") -> list:
        """``fn(the pack's arrays, task)`` of every task, the most triangles (of its
        ``parts``) first."""
        size = np.diff(self.cut)
        return self._pool.map(fn, tasks, {"tri": self.tri, "cut": self.cut}, what=what, unit=unit,
                              weights=[float(sum(size[p].sum() for p in ps)) for ps in parts],
                              chunk=max(1, len(tasks) // 2000))


def _largest(lo: np.ndarray, hi: np.ndarray) -> tuple[float, float]:
    """``(across, high)`` of the largest thing among a model's parts (their
    boxes): parts that touch are one thing."""
    e = 0.5 * _TOUCH_M
    i, j = shapely.STRtree(shapely.box(lo[:, 0] - e, lo[:, 2] - e, hi[:, 0] + e, hi[:, 2] + e)
                           ).query(shapely.box(lo[:, 0], lo[:, 2], hi[:, 0], hi[:, 2]))
    ok = (i < j) & (lo[i, 1] <= hi[j, 1] + e) & (lo[j, 1] <= hi[i, 1] + e)
    one = list(range(len(lo)))
    for a, b in zip(i[ok].tolist(), j[ok].tolist(), strict=True):
        one[find_root(one, a)] = find_root(one, b)
    of = np.unique([find_root(one, k) for k in range(len(lo))], return_inverse=True)[1].ravel()
    low, top = np.full((of.max() + 1, 3), np.inf), np.full((of.max() + 1, 3), -np.inf)
    np.minimum.at(low, of, lo)
    np.maximum.at(top, of, hi)
    d = top - low
    return float(np.hypot(d[:, 0], d[:, 2]).max()), float(d[:, 1].max())


def _law(law):
    return law


def _placed(g: _t.Mapping[str, np.ndarray], at: np.ndarray, parts: np.ndarray, z: float
            ) -> np.ndarray:
    """The triangles of ``parts`` placed: east, north, up."""
    cut = g["cut"]
    v = np.concatenate([g["tri"][cut[p]:cut[p + 1]] for p in parts]).astype(float)
    x, y, w = v[:, :, 0], v[:, :, 1], v[:, :, 2]
    return np.stack([at[0] + at[2] * x + at[3] * w, at[1] + at[4] * x + at[5] * w, y + z], -1)


def _boxes(g, task) -> np.ndarray:
    """The box of each part of a model over its zero: ``task`` where it stands and
    its parts."""
    at, p = task
    t = _placed(g, at, p, 0.0)
    first = np.r_[0, np.cumsum(g["cut"][p + 1] - g["cut"][p])[:-1]]
    return np.c_[np.minimum.reduceat(t.min(1), first), np.maximum.reduceat(t.max(1), first)]


def _votes_task(g, task):
    (a, pa, za), (b, pb, zb) = task
    return _joint_votes(_placed(g, a, pa, za), _placed(g, b, pb, zb))


# ── who touches whom ─────────────────────────────────────────────────────

class _Parts:
    """The parts of the models ``of`` at the heights ``z``: their boxes, and
    which of them JOIN (a standing part; no flat sheet, no fence, no part of a
    loose item)."""

    def __init__(self, pack: _Pack, of: np.ndarray, z: np.ndarray, his: _t.Callable,
                 law) -> None:
        rules, floor = _on._rules(law), float(law.tables.emit.terrace.pad_terrace_floor_m)
        self.owner = np.repeat(of, [len(pack.parts[k]) for k in of])
        self.part = np.concatenate([pack.parts[k] for k in of] + [np.zeros(0, int)])
        self.box = b = np.concatenate([np.zeros((0, 6))] + [pack.boxes[k] for k in of])
        b[:, [2, 5]] += z[self.owner][:, None]
        # the ground a part stands on: his at its middle and corners, else the
        # level its model stands on
        q = np.concatenate([0.5 * (b[:, :2] + b[:, 3:5]), b[:, :2], b[:, [3, 1]], b[:, [0, 4]],
                            b[:, 3:5]])
        u, back = np.unique(np.round(q), axis=0, return_inverse=True)
        g = his(u)[back.ravel()].reshape(5, -1)
        base = (z - np.where(pack.fixed, 0.0, pack.over))[self.owner]
        g = np.where(np.isfinite(g).any(0), g, base)
        low_g, high_g = (np.fmin.reduce(g), np.fmax.reduce(g)) if len(b) else (base, base)
        low, top, tall = b[:, 2] - high_g, b[:, 5] - high_g, b[:, 5] - b[:, 2]
        # (a wall holds two levels: from near the one it stands on to near the
        # other)
        holds = (high_g - low_g > floor) & (top < rules.fence_base_m) & (
            b[:, 2] - low_g < rules.fence_base_m)
        cls, wide = pack.cls[self.part], np.hypot(b[:, 3] - b[:, 0], b[:, 4] - b[:, 1])
        flat = (cls == _on.SHEET) | (top <= rules.top_m) & (tall <= rules.cap_m)
        fence = (cls == _on.FENCE) | (pack.line[self.part] & (low < rules.fence_base_m)
                                      & (wide > 10.0) & (tall < _FENCE_H_M))
        self.joins = ~flat & (~fence | holds) & ~pack.loose[self.owner]

    def near(self, mine: np.ndarray, room: float) -> dict[tuple[int, int], tuple]:
        """Per pair of models the parts ``mine`` of each whose boxes come
        within :data:`_TOUCH_M` in plan and ``room`` in height, where X-Plane
        draws them or as he did."""
        i = np.flatnonzero(mine)
        b, e = self.box[i], 0.5 * _TOUCH_M
        tree = shapely.STRtree(shapely.box(b[:, 0] - e, b[:, 1] - e, b[:, 3] + e, b[:, 4] + e))
        p, q = (i[k] for k in _met(
            tree, tree.geometries.__getitem__, len(i), lambda p, q: (
                self.owner[i[p]] < self.owner[i[q]]) & (b[p, 2] <= b[q, 5] + room) & (
                b[q, 2] <= b[p, 5] + room)))
        key = self.owner[p].astype(np.int64) * (1 << 32) + self.owner[q]
        order = np.argsort(key, kind="stable")
        cuts = np.flatnonzero(np.diff(key[order])) + 1
        return {(int(self.owner[p[k[0]]]), int(self.owner[q[k[0]]])): (
            np.unique(self.part[p[k]]), np.unique(self.part[q[k]]))
            for k in np.split(order, cuts) if len(k)}


#: a line-shaped part lower than this is a fence (m)
_FENCE_H_M = 6.0


def _votes(pack: _Pack, pairs: _t.Mapping, z: np.ndarray) -> dict:
    """:func:`_joint_votes` of every pair of models of ``pairs`` (their parts), at
    ``z``."""
    tasks = [tuple((pack.at[k], p, float(z[k])) for k, p in zip(key, ps, strict=True))
             for key, ps in pairs.items()]
    got = pack.each(_votes_task, tasks, list(pairs.values()), "authored ground: heights", "pairs")
    return {k: g for k, g in zip(pairs, got, strict=True) if g is not None}


# ── his height of a model over ground he shaped no height for ────────────

class _Heights:
    """HIS HEIGHT of every model that is placed over the ground, off his
    shapes (module doc): ``votes`` of :func:`_joint_votes` for each pair that
    joins, one of them unknown; ``z`` nan where unknown; ``here`` the heights
    the votes were read at.

    (2) DRAWN WITH: more than :data:`_FLOORS` level faces a place meet with
    both zeros at one height, or they are one file end to end, or the one
    stands wholly within the other, a quarter its size or more, and both rows
    say the same height over the ground.

    (3) HIS LEVEL: the heights he states are the feet of the models he fixes
    on the ground and his level shapes, each with what our survey says there.
    His ground lies over the survey by what fits those near a model best
    (every level one voice, what he left unshaped ten times his shapes); the
    level under the model is, of those that fit the survey at its feet, the
    one most of them state and that lets its faces meet its neighbours'.

    (4) ITS ENDS: but where that would set the ends of a bridge a taxiway runs
    over from side to side (``ends`` of :func:`_grouped`) further off the ground
    there than the survey leaves open (:data:`_COARSE_M`), the deck meets the
    ground at its ends: what he states near a bridge may be the floor of the
    cut it spans (MEASURED KDFW: 8.7 m too high over two taxiways).  Not where it
    comes down on his ground at his level: that ground and the bridge are one, and
    the ends are ours to meet (MEASURED KPHX: a bridge whose road is his pad's level
    to the centimetre was lifted 2.8 m off it, its deck off the terminal's).
    NOR DOES A DECK END UNDER HIS GROUND (:meth:`_raised`): his ground at a bridge's
    own place is that of the cut it spans, and a height the file worked out from it
    counts the cut twice (MEASURED KDFW 32.889483,-97.059902: two taxiway bridges 6.7
    and 8.4 m under the taxiways he drew at their ends).

    (5) HIS GROUND AT A ROAD'S END: of the heights he states, the best that sets the
    deck of a road's bridge (``roads``) on the ground he drew under its ends
    (:data:`_COARSE_M`), where he drew one (MEASURED KPHX 33.436261,-111.991638: a
    road bridge 3 m over the pad it ends on, for the walls beside it).

    (6) NO WALL STANDS THROUGH A DECK (:meth:`_through`).  One that would, at a height
    found here or worked out by the file (:attr:`DsfRows.over`), is read again under it,
    by (2) or (3): at the edge of a pad his ground is not yet at the pad's level, which
    is what such a height counts from.  MEASURED KPHX 33.435111,-111.991571 and
    33.436251,-111.987874: walls placed 2 and 2.8 m under the ground at the edge of a pad
    stood 4 m through the road bridges they carry."""

    def __init__(self, pack: _Pack, ground: Ground, dem, votes: _t.Mapping, z, here,
                 ends: _t.Callable, roads: _t.Callable,
                 lone: _t.Iterable[int], driven: _t.Callable,
                 walls: _t.Mapping[int, tuple], storey: float) -> None:
        self.driven, self.walls, self.storey = driven, walls, storey
        self.under: dict[int, float] = {}       # (per wall read again its highest zero)
        self.pack, self.votes, self.z, self.here = pack, votes, z.copy(), here
        self.over = np.where(pack.fixed, np.nan_to_num(pack.said), pack.over)
        self.ends, self.roads = ends, roads
        self.survey = lambda q: np.asarray(dem.z_many(*np.asarray(q, float).reshape(-1, 2).T),
                                           float)
        self.meet = {q: _bins(v[0]) / max(v[1], 1) for q, v in votes.items()}
        #: per bridge over a road that no model of known height meets its ends
        #: (:func:`_end_zeros`), which say what it is of and how high (:func:`_numbered`)
        self.ended: dict[int, list] = {}
        #: of those, what his ground and ours bury at the end he drew it: it comes up to his
        self.sunk: set[int] = set()
        #: per model of a bridge that its ends set where he states no height, the best he does
        self.before: dict[int, float] = {}
        self.beside: dict[int, list[int]] = {}
        for a, b in votes:
            self.beside.setdefault(a, []).append(b)
            self.beside.setdefault(b, []).append(a)
        self.off = np.linspace(-_OFF_M, _OFF_M, 101)
        self.said, self.his = self._stated(ground), ground.height
        # (one that meets none, most of it over his ground, is of that ground:
        # MEASURED KPHX 33.436280,-111.997980, a ramp's walls placed 0.2 m off it)
        for k in lone:
            t = pack.tris(k, pack.parts[k])
            flat = np.abs(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])[:, 2])
            if 2.0 * flat[np.isfinite(self.his(t.mean(1)[:, :2]))].sum() > flat.sum():
                self.beside.setdefault(k, [])
        self.lifted = self._raised()

    def _raised(self) -> dict[int, str]:
        """How the bridges came by their height that are seated by their ends (4): a
        taxiway's that ended under his ground at a height the file worked out, from a
        ``storey`` on, all its ends on it to within :data:`_COARSE_M` alike, is raised
        to it.  A road's that meets no model of known height starts at our ground at its
        own place, which may be the road's below it (:attr:`ended`)."""
        pack, out = self.pack, {}
        big = (pack.size >= _MATCH_M) & ~pack.loose & np.array([len(p) > 0 for p in pack.parts])
        for k in np.flatnonzero(big & np.where(pack.fixed, np.isfinite(pack.said),
                                               np.isnan(self.z))).tolist():
            fixed = bool(pack.fixed[k])
            if not fixed and k in self.beside:
                continue
            ends = _end_zeros(pack, k, self.his, self.survey, self.ends if fixed else self.roads)
            up = [h for _xy, h, own in ends if own]
            if not fixed and (up or len(ends) > 1):
                self.ended[k], out[k] = ends, "its ends"
                self.z[k] = round(float(self.survey(pack.xy[k])[0]) + pack.over[k], 3)
                ours = [h - np.nanmedian(self.his(xy) - self.survey(xy))
                        for xy, h, own in ends if own]
                if up and max(up) - min(up) <= _COARSE_M and (
                        min(*up, *ours) - self.z[k] > _COARSE_M):
                    self.sunk.add(k)
            elif fixed and up and max(up) - min(up) <= _COARSE_M and min(
                    up) - self.z[k] > self.storey:
                self.z[k], out[k] = round(float(np.median(up)), 3), "its ends"
        return out

    def _feet(self, k: int) -> np.ndarray:
        """Where a model stands (its corners near its own zero, 200 at most)."""
        v = self.pack.tris(k, self.pack.parts[k]).reshape(-1, 3)
        low = np.abs(v[:, 2]) < 0.5
        q = 2.0 * np.unique(np.round(0.5 * v[low if low.any() else slice(None), :2]), axis=0)
        return q[np.random.default_rng(0).permutation(len(q))[:200]]

    def _stated(self, ground: Ground) -> np.ndarray:
        """Row by row a height he states: east, north, height, our survey's
        least and most round there, how much it says of his ground."""
        pack, on = self.pack, ground.height(self.pack.xy)
        turn = np.arange(8) * np.pi / 4
        ring = _FOOT_ROUND_M * np.r_[[(0.0, 0.0)], np.c_[np.cos(turn), np.sin(turn)],
                                     0.5 * np.c_[np.cos(turn), np.sin(turn)]]
        rows = []
        for k in np.flatnonzero(pack.fixed & ~pack.loose & (np.abs(pack.foot) < _FOOT_M)):
            q = self._feet(k)
            s = self.survey((q[:, None] + ring).reshape(-1, 2))
            rows.append((*pack.foot_xy[k], pack.over[k] + pack.foot[k], s.min(), s.max(),
                         0.1 if np.isfinite(on[k]) else 1.0))
        for s in ground.ground():
            if max(s.z) - min(s.z) < _BIN_M:
                q = shapely.get_coordinates(shapely.segmentize(s.polygon.exterior, 20.0))
                h = self.survey(q)
                rows += [(*p, s.z[0], v, v, 0.1) for p, v in zip(q, h, strict=True)]
        r = np.array(rows, float).reshape(-1, 6)
        return r[(r[:, 2] >= r[:, 3] - _OFF_M) & (r[:, 2] <= r[:, 4] + _OFF_M)]

    # ── drawn with ──
    def _drawn(self) -> list[tuple[int, int]]:
        """The pairs drawn at one zero, the most faces first; then the pieces
        of one file end to end (a row of walls), then the rooms."""
        out, pack, mid = [], self.pack, int(_WINDOW_M / _BIN_M)
        for (a, b), h in self.meet.items():
            i, (_d, most, places, *_) = (int(round((self.here[b] - self.here[a]) / _BIN_M)) + mid,
                                         self.votes[(a, b)])
            n = h[max(i - 2, 0):i + 3].max(initial=0.0)
            if not places or 2.0 * n < h.max():
                continue
            many = n * most > _FLOORS * places
            if many or n >= 0.9 and pack.rows[a][2] == pack.rows[b][2]:
                out.append((many, n * most, a, b))
        rooms = [q for q in self.votes if not pack.fixed[list(q)].any()
                 and abs(self.over[q[0]] - self.over[q[1]]) < _BIN_M]
        return [q[2:] for q in sorted(out, reverse=True)] + [
            q for q in rooms if self._within(*sorted(q, key=lambda k: pack.size[k]))]

    def _within(self, k: int, b: int) -> bool:
        """Does the model ``k`` stand wholly within ``b``, a good part of it?"""
        pack = self.pack
        if not 0.25 * pack.size[b] < pack.size[k] < pack.size[b]:
            return False
        t = pack.tris(k, pack.parts[k])
        big = np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)
        q = shapely.points(t.mean(1)[np.argsort(-big)[:200], :2])
        hall = shapely.polygons(pack.tris(b, pack.parts[b])[:, :, :2])
        return len(np.unique(shapely.STRtree(q).query(hall, "intersects")[1])) >= 0.9 * len(q)

    def found(self) -> tuple[np.ndarray, dict[int, str], list]:
        """``(z, how, loops)``: ``how`` a model came by its height, ``loops`` the
        pairs drawn as one whose
        heights he states otherwise."""
        lost = sorted(k for k in self.beside if np.isnan(self.z[k]))
        one, own = list(range(len(self.z))), {k: float(self.z[k]) for k in self.beside}
        loops = []
        for a, b in (q for q in self._drawn() if np.isnan(self.z[list(q)]).any()):
            p, q = find_root(one, a), find_root(one, b)
            d = own[q] - own[p]
            if p == q or abs(d) > STEP_M:
                loops += [(a, b, round(d, 3))] if p != q else []
                continue
            one[find_root(one, a)] = find_root(one, b)
            own[find_root(one, a)] = own[q] if np.isnan(own[p]) else own[p]
        sets: dict[int, list[int]] = {}
        for k in lost:
            sets.setdefault(find_root(one, k), []).append(k)
        how = dict(self.lifted)
        for r, of in sets.items():
            if np.isfinite(own[r]):
                self.z[of] = own[r]
                how.update(dict.fromkeys(of, "drawn with"))
        rest = [(of, s) for r, of in sets.items() if np.isnan(own[r])
                for s in [self._scores(of)] if s is not None]
        rest = [(of, [q for q in self._on_his_road(of, s) if q[1] <= min(
            self.under.get(k, np.inf) for k in of)] or s) for of, s in rest]
        for of, s in rest:
            self.z[of] = max(s)[1]
        ends = {of[0]: self._at_ends(of) for of, _s in rest}
        # (a neighbour's height moves the choice: over the chain, till it rests)
        for _turn in range(4):
            was = self.z.copy()
            for of, s in sorted(rest, key=lambda q: -len(q[0])):
                # (among those the survey leaves open; a taxiway's bridge at the one
                # under it, whatever leans on it: MEASURED KPHX, 2.8 m)
                at = ends[of[0]]
                z = max(s)[1] if at is not None else max(
                    (v + _JOINT * self._meets(of, h), h) for v, h in s
                    if v > max(s)[0] - _COARSE_M)[1]
                off = at is not None and abs(z - at) > _COARSE_M and not self._down(of, z)
                self.z[of] = at if off else z
                how.update(dict.fromkeys(of, "its ends" if off else "his level"))
            if np.array_equal(was, self.z, equal_nan=True):
                break
        if not self.under:                      # (6), once
            self.under = {k: z for k in self.walls.keys() & self.beside.keys()
                          for z in [self._through(k)] if z is not None}
            if self.under:
                self.z[[*self.under, *(how.keys() - self.lifted.keys())]] = np.nan
                return self.found()
        return self.z, how, loops

    def _through(self, k: int) -> "float | None":
        """The highest zero at which the straight wall ``k`` is under the deck (the faces
        one drives on) of a model beside it that it stands :data:`_STANDS_M` or more
        through, over most of its length (``None``: it does not)."""
        pack, (q, low, top) = self.pack, self.walls[k]
        ends = 0.5 * (q[[0, 1]] + q[[3, 2]])
        at = ends[0] + np.linspace(0.1, 0.9, 9)[:, None] * (ends[1] - ends[0])
        for b in self.beside[k]:
            if np.isfinite(self.z[b]):
                t = self.driven(*pack.rows[b][:2])
                on = np.unique(shapely.STRtree(shapely.polygons(t[:, :, :2])).query(
                    shapely.points(at), "dwithin", distance=NEAR_M)[0])
                deck = on_triangles(t, at[on]) + self.z[b] if len(on) else np.zeros(0)
                deck = deck[deck > self.z[k] + low + _STANDS_M]
                if 2 * len(deck) > len(at) and np.median(deck) < self.z[k] + top - _STANDS_M:
                    return float(np.median(deck)) - top
        return None

    def _down(self, of: list[int], z: float) -> bool:
        """Whether the lowest parts of one of the models ``of``, their zero at
        ``z``, come down on his ground (:data:`_STANDS_M`)."""
        for k in of:
            t = self.pack.tris(k, self.pack.parts[k])
            t = t[t[:, :, 2].min(1) < self.pack.foot[k] + _STANDS_M]
            over = z + t[:, :, 2].min(1) - self.his(t.mean(1)[:, :2])
            if np.nanmin(over, initial=np.inf) < _STANDS_M:
                return True
        return False

    def _at_ends(self, of: list[int]) -> "float | None":
        """The zero of the models ``of`` at which the decks among them meet the
        ground at their ends (``None``: none is a bridge)."""
        up = [z for k in of for z in [_met_ends(self.pack, k, self.his, self.survey, self.ends)]
              if z is not None]
        return round(float(np.median(up)), 3) if up else None

    def _on_his_road(self, of: list[int], s: list) -> list:
        """The one of the heights ``s`` for ``of`` that rule (5) leaves, whatever
        leans on the bridge (all, where it says nothing, and where a model with no such end
        is drawn with it: a road's end sets no building.  MEASURED KPHX
        33.435745,-112.002209: one of nine models of a terminal, all 1.8 m down to it);
        where he states none that sets it there, its ends' own, if less than a storey off
        the best (MEASURED KDFW 32.883458,-97.039820: 2 m over the ground he drew under its
        end, which went down with it)."""
        at = [z for k in of for z in [_met_ends(self.pack, k, self.his, lambda q: np.full(
            len(q), np.nan), self.roads)] if z is not None]
        if len(at) < len(of):
            return s
        near = [q for q in s if at and abs(q[1] - np.median(at)) <= _COARSE_M]
        if at and not near and abs(max(s)[1] - np.median(at)) < self.storey:
            near = [(max(s)[0], round(float(np.median(at)), 3))]
            self.before.update(dict.fromkeys(of, max(s)[1]))
        return [max(near)] if near else s

    # ── his level ──
    def _scores(self, of: list[int]) -> "list[tuple[float, float]] | None":
        """``(score, height)`` of every height he states near the models
        ``of``, as their zero (``None``: he states none)."""
        near = [q for k in sorted(of, key=lambda k: -self.pack.size[k])[:12]
                for q in [self._near(k)] if q is not None]
        if not near:
            return None
        out = []
        for h in np.unique(np.round(np.concatenate([q[4] + q[0] for q in near]), 2)):
            v = 0.0
            for over, low, high, (level, says), _all in near:
                g = h - over
                miss = np.nan_to_num(max(low - g, g - high, 0.0))
                d = np.abs(level - g)
                v += (says * (1.0 - 0.5 * d) * (d <= _LEVEL_M + 0.01)).max() - (
                    0.3 * min(miss, _COARSE_M) + max(miss - _COARSE_M, 0.0))
            out.append((v / len(near), float(h)))
        return out

    def _near(self, k: int) -> "tuple | None":
        """What he states near the model ``k``: its height over the ground, the
        span our survey gives his ground at its feet, ``(his levels, what each
        says)``, and every height as he states it."""
        feet = self._feet(k)
        d = cKDTree(feet).query(self.said[:, :2], distance_upper_bound=_REACH_M)[0]
        if not np.isfinite(d).any():
            return None
        said, w = self.said[np.isfinite(d)], 1.0 / (1.0 + (d[np.isfinite(d)] / _BESIDE_M) ** 2)
        # heights near one another are one level, at what most of them say
        h, of = np.unique(np.round(said[:, 2], 2), return_inverse=True)
        much, at, levels = np.bincount(of.ravel(), w), np.full(len(h), -1), []
        for q in np.argsort(-much, kind="stable"):
            if at[q] < 0:
                at[(at < 0) & (np.abs(h - h[q]) <= _LEVEL_M)] = len(levels)
                levels.append(h[q])
        of = at[of.ravel()]
        # how far his ground lies over the survey here
        g, n = w * said[:, 5], len(levels)
        miss = np.clip(np.maximum((said[:, 2] - said[:, 4])[:, None] - self.off,
                                  self.off - (said[:, 2] - said[:, 3])[:, None]), 0.0, 2.0)
        cost = np.zeros((n, len(self.off)))
        np.add.at(cost, of, np.nan_to_num(miss) * g[:, None])
        cost = (cost / (np.bincount(of, g, n) + 1.0)[:, None]).sum(0) + 0.03 * np.abs(self.off)
        low, high = np.percentile(self.survey(feet), [10, 90]) + self.off[cost.argmin()]
        much = np.bincount(of, w, n)
        return self.over[k], low, high, (np.array(levels), much / (much + 1.0)), h

    def _meets(self, of: list[int], h: float) -> float:
        """The share of the level faces of ``of``, their zero at ``h``, that
        meet those of their neighbours."""
        got = places = 0.0
        for k in of:
            for b in self.beside[k]:
                if b in of or np.isnan(self.z[b]):
                    continue
                q = (k, b) if k < b else (b, k)
                x = (h - self.here[k]) - (self.z[b] - self.here[b])
                i = int(round((x if k < b else -x) / _BIN_M)) + int(_WINDOW_M / _BIN_M)
                n = self.votes[q][2]
                got += n * self.meet[q][max(i - 1, 0):max(i + 2, 0)].max(initial=0.0)
                places += n
        return got / (places + _FEW)


# ── a bridge at its ends ─────────────────────────────────────────────────

def _end_zeros(pack: _Pack, k: int, his: _t.Callable, survey: _t.Callable,
               ends: _t.Callable) -> list[tuple[np.ndarray, float, bool]]:
    """Per end of the bridge ``k`` its points, the zero at which the deck meets the
    ground there, and whether that is his: his along most of it, else our survey."""
    dsf, rows, _file, _lat, _lon, at = pack.rows[k]
    out = []
    for _low, xy, z, _ring in ends(dsf, rows, at, float(pack.size[k])):
        h = his(xy)
        own = bool(np.isfinite(h).mean() > 0.5)
        h = (h if own else survey(xy)) - z
        if np.isfinite(h).any():
            out.append((xy, float(np.nanmedian(h)), own))
    return out


def _met_ends(pack: _Pack, k: int, his: _t.Callable, survey: _t.Callable,
              ends: _t.Callable) -> "float | None":
    """The zero at which the deck of the bridge ``k`` meets the ground at its
    ends (``None``: it has none): his at one of them, else our survey there.  A
    start for the shift, which its two ends give it."""
    got = _end_zeros(pack, k, his, survey, ends)
    up = [z for _xy, z, own in got if own] or [z for _xy, z, _own in got]
    return round(float(np.median(up)), 3) if up else None


# ── the complexes ────────────────────────────────────────────────────────

def _complexes(plans: _t.Sequence, apart: float, spans: _t.Sequence = ()) -> np.ndarray:
    """Per plan the number of its complex: no plan of it is farther than
    ``apart`` (m) from the next.  A bridge (``deck_signature.bridge_plans``) joins what it lands on,
    never a building beside it (owner RULINGS 2026-12-24c; MEASURED KPHX 33.43076,-112.03660
    and 33.43184,-112.03655: 19.9 m off a freeway bridge and 2.8 m off the track, 5
    and 7 m up with the terminals; 33.434460,-111.983198: two garages 0.3 m off the
    train's station, on a block 3 m over their lots); a wall beside it is its own."""
    one, tree = list(range(len(plans))), shapely.STRtree(plans)
    decks = bridge_plans(plans, spans)
    wide = 2.0 * shapely.area(plans) >= _LOOSE_M * shapely.length(plans)
    for i, j in tree.query(plans, "dwithin", distance=apart).T.tolist():
        if (i in decks) != (j in decks) and wide[j if i in decks else i] and (
                plans[i].distance(plans[j]) > _TOUCH_M):
            continue
        one[find_root(one, i)] = find_root(one, j)
    return np.unique([find_root(one, i) for i in range(len(plans))], return_inverse=True)[1].ravel()


#: the triangles of one plan a worker takes at once
_AT_ONCE = 100_000


def _plan(g, task):
    """The plan of a model, or of a run of its triangles: ``task`` where it stands,
    its parts, and which run."""
    at, parts, run = task
    flat = shapely.polygons(_placed(g, at, parts, 0.0)[run, :, :2])
    return canonical_union(flat[shapely.area(flat) > 1e-4], 0.5 * _TOUCH_M)


def _plans(pack: _Pack, of: _t.Sequence[int]) -> list:
    """The plan of each of the models ``of``; the runs of a large one apart, then
    together (MEASURED KMRY: one model of 1.6 million triangles, 15 s)."""
    size, tasks, cut = np.diff(pack.cut), [], [0]
    for k in of:
        n = int(size[pack.parts[k]].sum())
        tasks += [(pack.at[k], pack.parts[k], slice(a, a + _AT_ONCE))
                  for a in range(0, max(n, 1), _AT_ONCE)]
        cut.append(len(tasks))
    got = pack.each(_plan, tasks, [(p,) for _at, p, _run in tasks], "authored ground: plans")
    return [got[a] if b == a + 1 else canonical_union(got[a:b], 0.5 * _TOUCH_M)
            for a, b in zip(cut, cut[1:])]


def _models_of(pack: _Pack, ground: Ground) -> list[int]:
    """Per outline of ``ground`` its model (-1: none of the pack's)."""
    row = {(d, r): k for k, (d, rows, *_rest) in enumerate(pack.rows) for r in rows}
    return [row.get((name, rows[0]), -1) for name, rows in ground.outline_rows]


class _Stand(_t.NamedTuple):
    """What stands by itself (:func:`_standing`): per such model its plan, per
    model that goes with one it touches that one, the file's outlines that
    hold none of his ground, per model that is furniture what it covers, and the rows
    of the fences and free walls the pack stands on the ground (alone they get no
    pad of ours: ``airport/underside_grid``)."""

    plans: dict[int, _t.Any]
    lead: dict[int, int]
    aside: frozenset[int]
    flat: dict[int, _t.Any]
    thin: frozenset[tuple[str, int]]


def _standing(pack: _Pack, whole: Ground, rises: np.ndarray, law) -> _Stand:
    """ONLY MODELS JOIN MODELS (owner RULINGS 2026-12-24c).  One that is no loose
    item (:attr:`_Pack.loose`), no fence, no free wall and no pavement furniture
    (``author_furniture_m``; ``rises``: per outline, ``airport/authored_ground.
    outline_rises``) stands by itself: a fixed one by its outlines ``whole``
    states, one placed over the ground from :data:`_MATCH_M` on.  A car, a fence
    or a wall goes with the one it touches, itself or by others of its kind (the
    walls that hold the hill off KMRY's front road are eleven, end to end); one
    that touches none follows our ground and holds none of his.  A model most of whose
    plan is furniture is furniture (MEASURED KMRY 36.5859,-121.8483: the airport's kerbs
    are one model, with a few wide islands: the car park rose with it, 0.47 m off the
    terminal's front they run along)."""
    thick = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    least = float(law.tables.structures.building_pad.author_furniture_m)

    def thin(q) -> bool:
        return 2.0 * q.area <= thick * q.length
    of, low = _models_of(pack, whole), set(np.flatnonzero(rises < least).tolist())
    mine: dict[int, list] = {}
    flat: dict[int, list] = {}
    for n, (k, q) in enumerate(zip(of, whole.outlines or (), strict=False)):
        if k >= 0:
            (flat if n in low else mine).setdefault(k, []).append(q)
    for k in flat.keys() & mine.keys():
        if shapely.area(flat[k]).sum() > shapely.area(mine[k]).sum():
            flat[k] += mine.pop(k)
        else:
            del flat[k]
    plans, small = {}, {}
    for k, rings in mine.items():
        big = [] if pack.loose[k] else [q for q in rings if not thin(q)]
        (plans if big else small)[k] = shapely.union_all(big or rings)
    by = ~pack.fixed & ~pack.loose & (pack.size >= _MATCH_M)
    over = np.flatnonzero(by | pack.stood & (pack.size >= _undersides.SMALL_M)).tolist()
    free, line = set(), line_law(law)
    for k, q in zip(over, _plans(pack, over), strict=True):
        if by[k]:
            (small if thin(q) else plans)[k] = q
        # (one drawn down a hillside is as high as the hill, its lowest foot at the bottom: as
        # high as its tallest column.  MEASURED LIRF 41.812690,12.269138: 2.8 km of fence)
        if not pack.fixed[k] and thin(q) and (
                np.abs(pack.over[k] + pack.boxes[k][:, 2]) < _FOOT_M).any() and (
                is_line_outline(q, pack.high[k], line)
                or is_line_outline(q, _tallest(pack.tris(k, pack.parts[k])), line)):
            free |= {(pack.rows[k][0], r) for r in pack.rows[k][1]}
    ids = [*plans, *small]
    lead = np.array([k if k in plans else -1 for k in ids], int)
    geoms = np.array([*plans.values(), *small.values()], object)
    lead = _led(lead, geoms)
    led = {k: int(m) for k, m in zip(ids, lead, strict=True) if k in small and m >= 0}
    return _Stand(plans, led, frozenset(low | {
        n for n, k in enumerate(of) if k >= 0 and k not in plans and k not in led}),
        {k: shapely.union_all(q) for k, q in flat.items()}, frozenset(free))


def _led(lead: np.ndarray, geoms: np.ndarray) -> np.ndarray:
    """``lead`` with each of ``geoms`` that has none (-1) with the one it touches, itself or
    by others that have none."""
    i, j = shapely.STRtree(geoms).query(geoms, "dwithin", distance=_TOUCH_M)
    while (new := (lead[i] < 0) & (lead[j] >= 0)).any():
        lead[i[new][::-1]] = lead[j[new][::-1]]
    return lead


def _tallest(t: np.ndarray) -> float:
    """The tallest column of the triangles ``t`` (``line_object.columns_of``)."""
    _idx, _of, _xy, low, top = columns_of(t.reshape(-1, 3)[:, [0, 2, 1]], np.arange(3 * len(t)))
    return float((top - low).max())


def _grouped(ground: Ground, pack: _Pack, stand: _Stand, dem, law, *,
             ends: _t.Callable = lambda *_model: (),
             roads: _t.Callable = lambda *_model: (), spans: _t.Sequence = (),
             rails: _t.Sequence = (), road_spans: _t.Sequence = (),
             driven: _t.Callable = lambda *_model: np.zeros((0, 3, 3)),
             stood_on: _t.Callable = lambda ground: (ground, "")
             ) -> tuple[Ground, tuple[str, ...]]:
    """``(ground, log lines)``: ``ground`` with every
    shape and row numbered by its COMPLEX (module doc), its models
    (:attr:`Ground.placed`), and the rows that were placed over the ground and
    move with a complex now (:attr:`DsfRows.joined`).  ``ends``: the
    ends of a model's decks that a taxiway crosses (``airport/
    authored_ground.deck_ends``); ``roads``: that a road does (``road_ends``), a
    witness of its height alone; ``spans``: the mapped road and rail bridges
    (:func:`_complexes`); ``rails``: the mapped railways (:func:`_tracks`);
    ``road_spans``: the mapped road bridges (:func:`_road_banks`);
    ``driven``: the faces of a model one drives on (``Models.driven``);
    ``stood_on``: the ground with its outlines cut to where a deck on columns stands
    on it, for what is nobody's."""
    t1 = time.perf_counter()
    his = ground.height
    at_his = his(pack.xy)
    known = pack.fixed | np.isfinite(at_his)
    z = np.where(pack.fixed, pack.over, at_his + pack.over)
    # (an unknown one is read as if his ground nearest to it lay under it)
    here = np.where(known, z, _nearest(ground, pack.xy, ~known) + pack.over)
    solid = np.array([len(p) > 0 for p in pack.parts], bool)
    ask = solid & np.isfinite(here) & (known | (pack.size >= _MATCH_M))
    parts = _Parts(pack, np.flatnonzero(ask), here, his, law)
    big = parts.joins & (pack.size[parts.owner] >= _MATCH_M)
    # (a wall whose height he does not state may be read again: ``_Heights`` (6))
    unsaid = np.flatnonzero(solid & (~pack.fixed | np.isfinite(pack.said)) & (
        pack.size >= _MATCH_M) & (pack.high > storey_m(law)))
    og = law.tables.structures.outline_groups
    free = {k: (w[0][0], *w[1:3]) for k, w in zip(unsaid.tolist(), pack.each(
        _as_wall, [(pack.at[k], pack.parts[k], og, ()) for k in unsaid],
        [(pack.parts[k],) for k in unsaid], "authored ground: free walls"), strict=True) if w}
    sure = known.copy()
    sure[[*free]] = False
    votes = _votes(pack, {k: v for k, v in parts.near(big, np.inf).items()
                          if not sure[list(k)].all()}, here)
    asked = np.unique([k for q in votes for k in q]).astype(int)
    heights = _Heights(pack, ground, dem, votes, np.where(known, z, np.nan), here, ends, roads,
                       np.unique(parts.owner[big & ~known[parts.owner]]), driven, free,
                       storey_m(law))
    z, how, loops = heights.found()
    # (from here on a fixed one that was read again stands where it was found)
    pack.over = np.where(pack.fixed & np.isfinite(z), z, pack.over)
    found = np.isfinite(z)
    if how:
        parts = _Parts(pack, np.flatnonzero(solid & found), np.where(found, z, 0.0), his, law)
    # (what is loose, a fence or a flat sheet does not stand)
    stands = np.zeros(len(pack.rows), bool)
    stands[parts.owner[parts.joins & found[parts.owner]]] = True
    pad = law.tables.structures.building_pad
    tips = shapely.points([q for ln in road_spans for q in (ln.coords[0], ln.coords[-1])]
                          or np.empty((0, 2)))

    def numbered(ground: Ground) -> tuple:
        """:func:`_numbered` with the tracks that tilt and the bridges their ends seat: each
        round leaves out the tracks that do not part two levels (:func:`_ends`), which join
        what they touch, the bridges their ends do not fit (:func:`_off_its_ends`) and the
        banks of roads that do not fit what is near (:func:`_road_banks`)."""
        open_: set[int] = set()
        track = {k: t[0][1] for k, t in _tracks(
            pack, {k: q for k, q in stand.plans.items() if pack.fixed[k] or stands[k]},
            law, rails).items()}
        while True:
            got = _numbered(ground, pack, stand, stands, pad, spans, track, {
                k: (float(z[k]), q) for k, q in heights.ended.items()}, open_)
            if banks := _road_banks(ground, pack, z, how, got, tips, his, dem, law):
                open_ |= banks
                continue
            ends = _ends(ground, pack, stand, track, got[0], got[1], dem, law)
            off = _off_its_ends(ground, pack, heights, z, how, *got[:2], got[4], dem, law)
            if len(ends) == len(track) and not off:
                return *got[:5], track, ends
            track = {k: met for k, met in track.items() if k in ends}
            for k in off:                       # (it keeps the height it had)
                if k in heights.ended:
                    heights.ended[k], stands[k] = [], False
                else:
                    z[k] = heights.before.pop(k)
    group, piece, alone, crossed, seated, track, ends = numbered(ground)
    ours = [s.polygon.area for s in ground.ground() if piece[s.n] < 0]
    # (what is nobody's holds round his standing objects alone, each part theirs, and so
    # does what a bridge alone holds: the road on either side of it is the public's)
    whole, nobodys, decks = ground, crossed.union(
        n for n, k in piece.items() if k < 0), ""
    if nobodys:
        ground, decks = stood_on(ground)
        ground = _authored.cut_to_objects(ground, nobodys, float(pad.author_object_pad_m),
                                          float(law.tables.structures.tunnel.object.wall_sample_m))
    if ground is not whole:
        group, piece, alone, _c, seated, track, ends = numbered(ground)
    z[[*seated]] = [*seated.values()]
    group = _off_what_is_not_kept(whole, ground, pack, stand, group, piece)
    ground, walls = _at_walls(ground, pack, stand, z, group, piece, ends, law)
    ground = _moving(ground, pack, group, piece, z, how,
                     ground.height if walls else his, dem)
    ground = _dc.replace(ground, tracks=_bends(ground, pack, stand, group, track, ends, walls))
    ground = _dc.replace(ground, stood=tuple(_stood_walls(
        pack, ground.placed, law.tables.structures.outline_groups).values()))
    return ground, (*((decks,) if decks else ()), *_said(ground, pack, alone, ours, loops, sorted(
        asked[np.isnan(z[asked])], key=lambda k: -pack.size[k]), law,
        (pack.took, time.perf_counter() - t1)))


def _off_what_is_not_kept(whole: Ground, ground: Ground, pack: _Pack, stand: _Stand,
                          group: np.ndarray, piece: _t.Mapping[int, int]) -> np.ndarray:
    """``group`` without the fences, walls and cars (``stand.lead``) whose foot stood on
    ground of his (``whole``) that is not kept there (``ground``, ``piece``): what one
    touches moves by the height of other ground.  A fixed one is a complex of its own,
    which stands on ours (``constraints/authored_ground``: ``alone``).  MEASURED KPHX
    33.430900,-112.035956: a wall on his plain at 343.2, touching those of the lot at
    340.8, hung 2.3 m over our ground."""
    led = np.array([k for k in stand.lead if group[k] >= 0], int)
    if not len(led):
        return group
    xy, foot = pack.foot_xy[led], (np.where(pack.fixed, pack.over, np.nan) + pack.foot)[led]
    kept = _dc.replace(ground, shapes=tuple(
        s for s in ground.shapes if piece.get(s.n, 0) >= 0))
    off = led[(np.abs(foot - whole.height(xy)) <= _FOOT_M) & np.isnan(kept.height(xy))]
    group = group.copy()
    group[off] = group.max() + 1 + np.arange(len(off))
    return group


def _tracks(pack: _Pack, plans: _t.Mapping[int, _t.Any], law, rails: _t.Sequence = (),
            dem=None) -> dict[int, list[tuple[_t.Any, dict[int, tuple[float, float]]]]]:
    """THE LONG RAIL TRACKS (owner RULINGS 2026-12-04c, 2026-12-25b): per model of ``plans``
    each of its tracks, what holds it and where.  LONG: a storey is no more than a rail's
    grade over it (``rail_ramp_grade``).  Two things tell one:

    - a mapped railway (``rails``) on the model, which touches one or two others: the whole
      model is one, held by what it touches and does not pass;
    - (over the survey ``dem``) no map, a NARROW run of the model that links wide pieces of
      it, two of them that far apart on ground a storey or more apart, no steeper than a
      rail goes (``rail_ramp_max_grade``): all of them hold it.  Narrow: that long it is
      ``connector_thin_ratio`` times its width.  MEASURED HECA 30.11937,31.40267: the people
      mover, unmapped, held Terminal 1, on ground at 72 m, to a hall on ground at 91; KLAX
      Bradley's roof edge, 7 m by 271, lies along one hall; LOWS 47.80108,13.03870: a lane
      of houses goes 50 m up the castle hill."""
    ids, plans = list(plans), np.array(list(plans.values()), object)
    least = storey_m(law) / float(law.tables.structures.tunnel.rail_ramp_grade)
    out = {}
    if dem is not None:
        half = 0.5 * least / float(law.tables.structures.placement.connector_thin_ratio)
        for k, plan in zip(ids, plans, strict=True):
            out[k] = [t for q in shapely.get_parts(plan) if q.length > 2.0 * least
                      for t in _runs(q, half, least, dem, law)]
    for i in sorted(bridge_plans(plans, rails)):
        k = ids[i]
        if pack.size[k] <= least or pack.moving[pack.parts[k]].any():
            continue
        met = [j for j in shapely.STRtree(plans).query(
            plans[i], "dwithin", distance=NEAR_M).tolist() if j != i]
        at = [(shapely.shortest_line(plans[i], plans[j]) if both.is_empty else both).centroid
              for j in met for both in [plans[i].intersection(plans[j])]]
        if 0 < len(met) <= 2:
            out[k] = [(plans[i], {ids[j]: (c.x, c.y) for j, c in zip(met, at, strict=True)
                                  if not _passes(plans[i], c)})]
    return out


def _runs(plan, half: float, least: float, dem, law) -> list[tuple[_t.Any, dict]]:
    """The runs of the piece ``plan`` nowhere wider than twice ``half`` that link wider
    ones, two of them ``least`` or more apart on two levels (:func:`_tracks`)."""
    wide = shapely.get_parts(plan.buffer(-half).buffer(half + _TOUCH_M, join_style="mitre"))
    wide = wide[shapely.area(wide) >= _undersides.LEAST_M2]
    lie = [np.nanmedian(dem.z_many(*shapely.get_coordinates(
        w.exterior.segmentize(_WINDOW_M)).T)) for w in wide]
    out, most = [], float(law.tables.structures.tunnel.rail_ramp_max_grade)
    for q in shapely.get_parts(plan.difference(shapely.union_all(wide))):
        met = np.flatnonzero(shapely.dwithin(wide, q, _TOUCH_M))
        far = [(d, a, b) for a, b in itertools.combinations(met, 2)
               for d in [wide[a].distance(wide[b])]
               if storey_m(law) <= abs(lie[a] - lie[b]) <= most * d]
        if far and max(far)[0] >= least:
            _d, a, b = max(far)
            out.append((q, {int(j): shapely.shortest_line(wide[j], q).coords[0]
                            for j in (a, *(j for j in met if j not in (a, b)), b)}))
    return out


def _passes(plan, at) -> bool:
    """Does the track ``plan`` go on both ways past what it touches at ``at``: is it in
    two without its own width there, each part longer than that is?"""
    whole = plan.buffer(_CELL_M)            # (the gaps between its pieces)
    wide = 2.0 * whole.area / whole.length
    rest = shapely.get_parts(whole.difference(at.buffer(wide)))
    return sum(np.hypot(*np.ptp(shapely.get_coordinates(q), axis=0)) > wide for q in rest) > 1


def _ends(ground: Ground, pack: _Pack, stand: _Stand,
          track: _t.Mapping[int, _t.Mapping[int, tuple[float, float]]], group: np.ndarray,
          piece: _t.Mapping[int, int], dem, law) -> dict[int, tuple[tuple[float, float, int], ...]]:
    """WHAT HOLDS EACH OF ``track`` (:func:`_tracks`), from one end to the other, ``(east,
    north, complex)``: the first and the last of it on the ground that is its own (a
    station is drawn in the track's model; not a cut, it runs through), and the complex
    of what it touches.  Where two tracks with ground of their own meet, the one whose
    ground is nearer holds the other.
    One that has ground and is held by nothing else is a complex as any (KPHX's 24th
    Street, in the middle of 1.2 km of track).  Left out: one held by one complex alone,
    or by two less than a storey apart over the survey (``dem``): it joins them."""
    pieces = [s for s in ground.ground() if piece[s.n] >= 0 and s.cls != "cut"]
    his = {k: shapely.union_all([s.polygon for s in pieces if piece[s.n] == group[k]]
                                ).intersection(stand.plans[k]) for k in track}

    def far(k: int, xy: tuple[float, float]) -> float:
        """How far the ground of the track ``k`` is from its joint at ``xy``."""
        return his[k].distance(shapely.Point(xy)) if k in his and his[k].area else np.inf

    def lies(g: int) -> float:
        """How far the survey lies over the edge of the ground of the complex ``g``."""
        off = [dem.z_many(*q.T) - s.at(q) for s in pieces if piece[s.n] == g
               for q in [shapely.get_coordinates(s.polygon.exterior.segmentize(_WINDOW_M))]]
        return float(np.nanmedian(np.concatenate(off))) if off else np.nan
    out = {}
    for k, met in track.items():
        ends = [(*xy, int(group[q])) for q, xy in met.items() if q not in track or (
            far(q, xy) < np.inf and far(q, xy) <= far(k, xy))]
        if np.isfinite(far(k, (0.0, 0.0))):
            if not ends:
                out[k] = ()
                continue
            q = shapely.get_coordinates(his[k])
            by = np.hypot(*(q - ends[0][:2]).T)
            ends += [(*map(float, q[m]), int(group[k])) for m in (by.argmin(), by.argmax())]
        lie = [lies(g) for g in sorted({g for *_xy, g in ends})]
        if len(lie) > 1 and np.ptp(lie) >= storey_m(law):
            out[k] = tuple(ends)
    return out


def _at_walls(ground: Ground, pack: _Pack, stand: _Stand, z: np.ndarray, group: np.ndarray,
              piece: _t.Mapping[int, int], ends: _t.Mapping[int, tuple], law
              ) -> tuple[Ground, dict[int, tuple[float, float, float]]]:
    """``(ground, per track where and how far)``: HIS GROUND UNDER THE STATION AT THE END
    OF A TRACK THAT TILTS (``ends``) at the foot of its outer walls, where he drew it more
    than :data:`_STANDS_M` under them (walls let into it are a skirt or a cellar); the
    two stay together from there on.  A station is all that stands in its complex, over
    most of the ground it is on.  Walls: a storey
    high, their feet at one height along :data:`_ROUND_SHARE` of the station's outline (a
    guideway's corner has none).  MEASURED KPHX's rental car center, 33.430200,-112.044890:
    he took the ground under 7.5 ha of building 9.23 m down, where none sees it, and stood
    its walls on the simulator's own round it, which his file does not hold; with that pad
    on our survey the building hung as far over it."""
    shapes, moved = list(ground.shapes), {}
    for k in (k for k, held in ends.items() if held and all(
            q in ends for q in stand.plans if group[q] == group[k])):
        t = pack.tris(k, pack.parts[k], float(z[k]))
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        t = t[(np.abs(n[:, 2]) < 0.1 * np.linalg.norm(n, axis=1))
              & (np.ptp(t[:, :, 2], axis=1) > storey_m(law))]
        edge = np.concatenate([t[:, [a, b]] for a, b in ((0, 1), (1, 2), (2, 0))])
        low = np.tile(t[:, :, 2].min(axis=1), 3)
        on = edge[:, :, 2].max(axis=1) < low + _LEVEL_M
        feet, low = shapely.linestrings(edge[on][:, :, :2]), low[on]
        for i, s in enumerate(shapes):
            if s.n not in piece or piece[s.n] != group[k] or s.cls == "cut":
                continue
            here = max(shapely.get_parts(stand.plans[k].buffer(_CELL_M).intersection(
                s.polygon)), key=shapely.area, default=None)
            near = shapely.dwithin(feet, here.exterior, 2.0 * _CELL_M) if (
                here and 2.0 * here.area > s.polygon.area) else np.zeros(0, bool)
            if not near.any():
                continue
            foot = np.average(low[near], weights=shapely.length(feet[near]) + 1e-6)
            level = feet[near & (np.abs(low - foot) < _LEVEL_M)]
            c = here.representative_point()
            by = float(foot - s.at(np.array([(c.x, c.y)]))[0])
            if by > _STANDS_M and here.exterior.intersection(shapely.union_all(
                    shapely.buffer(level, 2.0 * _CELL_M))
                    ).length >= _ROUND_SHARE * here.exterior.length:
                shapes[i] = _dc.replace(s, z=tuple(v + by for v in s.z))
                moved[k] = (c.x, c.y, round(by, 3))
    return _dc.replace(ground, shapes=tuple(shapes)), moved


def _cells(plan, cell: float) -> tuple[tuple[float, float], np.ndarray]:
    """``(corner, cells)`` of the grid of ``cell`` metres over ``plan`` and a cell round it."""
    plan = plan.buffer(cell)
    corner = np.floor(np.array(plan.bounds[:2]) / cell) * cell
    n = np.ceil((np.array(plan.bounds[2:]) - corner) / cell).astype(int)
    cells = np.argwhere(np.ones(n, bool))
    return tuple(map(float, corner)), cells[shapely.contains_xy(
        plan, *(corner + (cells + 0.5) * cell).T)]


def _bends(ground: Ground, pack: _Pack, stand: _Stand, group: np.ndarray,
           track: _t.Mapping[int, _t.Mapping], ends: _t.Mapping[int, tuple],
           walls: _t.Mapping[int, tuple[float, float, float]]) -> tuple[Bend, ...]:
    """The tracks of ``ends`` (:func:`_ends`) that tilt, each on the grid of its plan."""
    row = {(q.dsf, q.rows[0]): n for n, q in enumerate(ground.placed)}
    at = {k: row[pack.rows[k][0], pack.rows[k][1][0]] for k in np.flatnonzero(group >= 0).tolist()}
    out = []
    for k, held in ends.items():
        if not held:
            continue
        corner, cells = _cells(stand.plans[k], _CELL_M)
        other = [j for j in at if j != k]
        near = shapely.dwithin(stand.plans[k], shapely.points(pack.foot_xy[other]), _TOUCH_M)
        out.append(Bend(int(group[k]), corner, _CELL_M, cells, at[k],
                        tuple(map(float, pack.at[k])), held, tuple(
                            at[j] for j, on in zip(other, near, strict=True)
                            if on and j not in stand.plans and group[j] == group[k]),
                        tuple((*xy, at[q]) for q, xy in track[k].items()), walls.get(k, ())))
    return tuple(out)


def _numbered(ground: Ground, pack: _Pack, stand: _Stand, stands: np.ndarray, pad,
              spans: _t.Sequence = (), track: _t.Mapping[int, _t.Collection[int]] = {},
              ended: _t.Mapping[int, tuple[float, list]] = {}, open_: _t.Container[int] = ()
              ) -> tuple[np.ndarray, dict[int, int], int, set[int], dict[int, float], set[int]]:
    """``(per model its complex, -1: none; per piece of his ground its; how many
    fixed models stand alone; the pieces a bridge alone holds; per bridge that ends on
    his ground its height; the pieces that no model holds and that are of the nearest)``,
    the complex with the most of his ground first.
    THE MODELS OF ONE COMPLEX stand no farther apart than ``pad.
    complex_apart_m``, each from the next.  A long ``track`` (:func:`_tracks`) joins
    nothing: it is a complex with the ground it holds (a station's), else of the one it
    touches that has the most models.  Of a chain that reaches no
    model at a height of the file's only what touches is one.

    HIS GROUND JOINS NOTHING (owner RULINGS 2026-12-24c): a piece of it goes with
    the complex that holds it, else with the nearest (his ramp down from an apron,
    the approach of a bridge); what is near none is open ground, and ours (-1), and so are
    those of ``open_``.
    Any other model is of what it touches, or
    of the piece it stands on, as a bridge that touches none is of the one it ends on, at
    its height, the lower of two that differ (``ended``: per such bridge the height it
    starts at and its ends, :class:`_Heights`; one over his ground there is in the air),
    else a structure alone, which its two ends seat (MEASURED KDFW 32.873452,-97.041172:
    seven bridges stood on the street under their middle, up to 3 m off the roads they
    join; KPHX 33.437661,-112.030216: one 3.8 m over both the ramps he drew to it); past
    that a fixed one is alone, and one placed over the ground stays on it, as does a model
    nothing else is with."""
    ids = [k for k in stand.plans if (pack.fixed[k] or stands[k]) and k not in ended]
    plans = np.array([stand.plans[k] for k in ids], object)
    own = np.isin(ids, list(track)) if ids else np.zeros(0, bool)
    of = np.zeros(len(ids), int)
    if len(ids):
        of[~own] = _complexes(plans[~own], float(pad.complex_apart_m), spans)
        of[own] = 2 * len(ids) + np.arange(own.sum())
    said = pack.fixed[ids] if ids else np.zeros(0, bool)
    far = np.flatnonzero(~np.isin(of, of[said]) & ~own)
    if len(far):
        of[far] = len(ids) + _complexes(plans[far], _TOUCH_M)
    group = np.full(len(pack.rows), -1)
    group[ids] = of
    for k, m in stand.lead.items():
        group[k] = group[m] if pack.fixed[k] or stands[k] else -1
    pieces = ground.ground()
    count = int(max(group.max(initial=-1), of.max(initial=-1))) + 1
    land, laid, crossed, lent = _pieces_of(ground, pack, group, pieces, {
        k: q for k, q in zip(ids, plans, strict=True) if not pack.fixed[k]}, stand.flat,
        {ids[k] for k in bridge_plans(plans, spans)}, plans,
        float(pad.author_object_pad_m), float(pad.complex_apart_m),
        np.array([s.n in open_ for s in pieces], bool))
    for k, g in laid.items():
        group[k] = g
    for k, met in track.items():
        if group[k] not in land:
            group[k] = max((group[q] for q in met), key=lambda g: np.sum(group == g),
                           default=group[k])
            of[ids.index(k)] = group[k]
    tree = shapely.STRtree([s.polygon for s in pieces])
    seated: dict[int, float] = {}
    for k, (z, ends) in ended.items():
        on = [(h, g) for xy, h, own in ends if own and h > z - _COARSE_M
              for g in [_lands_on(tree, land, xy)] if g >= 0]
        if on:
            seated[k], group[k] = min(on)
        elif len(ends) > 1:
            group[k], count = count, count + 1
    # (what else he placed goes by its lowest corner)
    rest = np.flatnonzero((group < 0) & (pack.fixed | stands & ~pack.loose))
    foot = shapely.points(pack.foot_xy[rest])
    for geoms, num in ((plans, of), ([s.polygon for s in pieces], land)):
        i, j = shapely.STRtree(geoms).query(foot, "dwithin", distance=_TOUCH_M)
        open_ = group[rest[i]] < 0
        group[rest[i[open_]]] = num[j[open_]]
    size = np.bincount(np.r_[group[group >= 0], land[land >= 0]], minlength=count)
    single = (group >= 0) & ~pack.fixed
    single[[*ended]] = False
    single[single] = (size[group[single]] < 2)
    group[single] = -1
    # (what stands at one place far from all else is one)
    lone = np.flatnonzero(pack.fixed & (group < 0))
    if len(lone):
        group[lone] = len(size) + _complexes(shapely.points(pack.foot_xy[lone]), _TOUCH_M)
    area = np.bincount(1 + land, [s.polygon.area for s in pieces], minlength=2)[1:]
    models = np.bincount(group[group >= 0], minlength=1)
    order = sorted({*land.tolist(), *group.tolist()} - {-1}, key=lambda g: (
        -(area[g] if g < len(area) else 0.0), -(models[g] if g < len(models) else 0), g))
    new = {g: n for n, g in enumerate(order)} | {-1: -1}
    return (np.array([new[g] for g in group.tolist()], int),
            {s.n: new[g] for s, g in zip(pieces, land.tolist(), strict=True)}, len(lone),
            {s.n for s, c in zip(pieces, crossed.tolist(), strict=True) if c}, seated,
            {s.n for s, c in zip(pieces, lent.tolist(), strict=True) if c})


def _lands_on(tree: shapely.STRtree, land: np.ndarray, xy: np.ndarray) -> int:
    """The complex of the piece of his ground (``tree``, ``land``) that most of the end
    ``xy`` of a bridge meets (-1: none)."""
    at = land[np.unique(tree.query(shapely.points(xy), "dwithin", distance=NEAR_M)[1])]
    return int(np.bincount(at[at >= 0]).argmax()) if (at >= 0).any() else -1


def _off_its_ends(ground: Ground, pack: _Pack, heights: _Heights, z: np.ndarray, how,
                  group: np.ndarray, piece: _t.Mapping[int, int], seated: _t.Mapping[int, float],
                  dem, law) -> list[int]:
    """The road bridges that their ends may not seat (:attr:`_Heights.ended`,
    :attr:`_Heights.before`): with the ground as it will stand, his carried by its complex,
    the worst end is over :data:`_COARSE_M` off it, and further than before.  MEASURED KPHX
    33.436372,-111.983319: one end on his ground, which goes up 1.9 m, and the other 4.4 m
    in the air."""
    asked = [*(k for k, q in heights.ended.items() if q and k not in heights.sunk),
             *heights.before]
    of = {k: [(low, xy, h) for low, xy, h, _ring in heights.roads(
        *pack.rows[k][:2], pack.rows[k][5], float(pack.size[k]))] for k in asked}
    at, pieces = z.copy(), ground.ground()
    at[[*seated]] = [*seated.values()]
    got = _moving(ground, pack, group, piece, at, how, heights.his, dem)
    fit = ground_fit(_dc.replace(got, bridge_ends=tuple(
        Shape("bridge end", int(group[k]), -1, tuple(map(tuple, xy.tolist())),
              tuple((at[k] + h).tolist()), low=low, meets="road")
        for k, ends in of.items() if group[k] >= 0 for low, xy, h in ends)),
        dem, **ground_fit_figures(law))
    tree, land = shapely.STRtree([s.polygon for s in pieces]), np.array(
        [piece[s.n] for s in pieces], int)
    out = []
    for k, ends in of.items():
        up, zeros = fit.get(int(group[k]), (0.0, 0.0))[0], []
        for _low, xy, h in ends:
            on, his = _lands_on(tree, land, xy), heights.his(xy)
            zeros.append(float(np.nanmedian(his - h)) + fit.get(on, (0.0, 0.0))[0]
                         if on >= 0 and np.isfinite(his).mean() > 0.5
                         else float(np.median(heights.survey(xy) - h)))
        was = float(z[k]) if k in heights.ended else heights.before[k] + up
        now, old = (max((abs(q - zero) for zero in zeros), default=0.0)
                    for q in (at[k] + up, was))
        if now > max(_COARSE_M, old + STEP_M):
            out.append(k)
    return out


def _road_banks(ground: Ground, pack: _Pack, z: np.ndarray, how, got: tuple, tips: np.ndarray,
                his: _t.Callable, dem, law) -> set[int]:
    """Of the pieces no model holds (``got``: :func:`_numbered`) those a mapped road bridge
    lands on (``tips``: where such bridges end) that lie no nearer the survey with the
    height change of the complex near them than as he drew them: the bank of a public road
    that runs past the place, no part of it.  MEASURED KDFW 32.914740,-97.041409: a freeway's
    bank, 0.8 m off the survey, went 3 m down with a car park across the road."""
    pieces = [s for s in ground.ground() if s.n in got[5]]
    near = shapely.STRtree([s.polygon for s in pieces]).query(tips, "dwithin", distance=NEAR_M)[1]
    if not len(near):
        return set()
    fit = ground_fit(_moving(ground, pack, got[0], got[1], z, how, his, dem), dem,
                     **ground_fit_figures(law))
    step, out = float(law.tables.structures.tunnel.object.wall_sample_m), set()
    for s in (pieces[i] for i in np.unique(near)):
        xy = shapely.get_coordinates(shapely.segmentize(s.polygon.exterior, step))
        off = float(np.median(np.asarray(dem.z_many(*xy.T), float) - s.at(xy)))
        if abs(off - fit.get(got[1][s.n], (0.0, 0.0))[0]) >= abs(off):
            out.add(s.n)
    return out


def _pieces_of(ground: Ground, pack: _Pack, group: np.ndarray, pieces: _t.Sequence,
               over: _t.Mapping[int, _t.Any], flat: _t.Mapping[int, _t.Any],
               bridges: _t.Container[int], plans: np.ndarray, reach: float,
               apart: float, open_: np.ndarray
               ) -> tuple[np.ndarray, dict[int, int], np.ndarray, np.ndarray]:
    """``(per piece of his ground its complex, per model of furniture its, per piece whether
    ``bridges`` alone hold it, and whether none does and it is of the nearest)``
    (:func:`_numbered`; ``open_``: what is nobody's). A piece is of the complex of the
    models that hold more of it than all others do, by the file's outlines and by the plans
    of those ``over`` the ground (``plans``: of all that stand); one several hold and none
    so is nobody's (owner RULINGS 2026-12-24c; KPHX 33.4327,-112.0340: a plain of 50 ha 7 m
    up, the station and its track on less than half of what is built on it); one none holds
    that of the nearest piece within ``apart``, itself or by others, of a complex with an
    outline (MEASURED KMRY 36.589470,-121.846878: a sign placed over the ground took 3 ha of
    taxiway verges with it, and sank 1.3 m). Furniture (``flat``) goes with the complex
    whose ground most of it lies on, and takes the pieces with it that none holds and none
    is near (KMRY's car park, 36.5859,-121.8475: 1.4 ha with no building, the kerbs of the
    terminal's front run on over it). No piece is with one for the ground a bridge alone
    holds (MEASURED KPHX 33.4313,-112.0372: a freeway's ramps, held level to the terminals'
    height, a step at each); -1: nobody's, or near none."""
    land = np.full(len(pieces), -1)
    if not pieces:
        return land, {}, land >= 0, land >= 0
    his = np.array([s.polygon for s in pieces], object)
    stated = [(q, k) for q, k in zip(
        ground.outlines or (), _models_of(pack, ground), strict=False) if k >= 0 <= group[k]]
    held = stated + [(q, k) for k, q in over.items() if group[k] >= 0]
    geoms = np.array([q for q, _k in held], object)
    i, j = shapely.STRtree(geoms).query(his, "dwithin", distance=reach)
    met, k = np.unique(j, return_inverse=True)
    at = shapely.area(shapely.intersection(his[i], shapely.buffer(geoms[met], reach)[k]))
    of = np.array([int(group[k]) for _q, k in held], int)
    by = np.zeros((len(pieces), int(of.max(initial=-1)) + 1))
    np.add.at(by, (i, of[j]), at)
    most, every = by.max(axis=1, initial=0.0), by.sum(axis=1)
    crossed = (every > 0.0) & (np.bincount(i, at * np.array(
        [k not in bridges for _q, k in held], float)[j], minlength=len(pieces)) <= 0.0)
    land = np.where(2.0 * most > every, by.argmax(axis=1) if by.shape[1] else -1, -1)
    # (of a shape he drew that is nobody's, only what a model stands on: MEASURED KPHX
    # 33.430907,-112.035932, strips of that plain beside a building 2.4 m under it)
    _k, whole = np.unique([s.key for s in pieces], return_inverse=True)
    drawn = np.zeros((len(_k), by.shape[1]))
    np.add.at(drawn, whole, by)
    a, b = shapely.STRtree(plans).query(his, "intersects")
    on = np.bincount(a, shapely.area(shapely.intersection(his[a], plans[b])), len(his))
    bare = (2.0 * drawn.max(axis=1, initial=0.0) <= drawn.sum(axis=1))[whole] & (
        drawn.sum(axis=1) > 0.0)[whole] & (on < reach ** 2) | open_
    land[bare] = -1
    # (the nearest, the largest first)
    i, j = shapely.STRtree(his).query(his, "dwithin", distance=apart)
    by = np.lexsort((shapely.area(his[j]), -shapely.distance(his[i], his[j])))
    i, j = i[by], j[by]
    stood = np.array(sorted({int(group[k]) for _q, k in stated}), int)

    def nearest() -> None:
        while (new := (land[i] < 0) & (every[i] <= 0.0) & ~bare[i] & ~crossed[j]
                      & np.isin(land[j], stood)).any():
            land[i[new]] = land[j[new]]
    nearest()
    laid, on = {}, np.zeros((len(pieces), int(land.max(initial=-1)) + 1))
    for k, q in flat.items():
        at = shapely.area(shapely.intersection(his, q))
        if group[k] < 0 and at[land >= 0].any():
            laid[k] = int(np.bincount(land[land >= 0], at[land >= 0],
                                      minlength=on.shape[1]).argmax())
            on[:, laid[k]] += at
    free = (land < 0) & ~bare & (every <= 0.0) & (on.sum(axis=1) > 0.0)
    if free.any():
        land[free] = on[free].argmax(axis=1)
        nearest()
    return land, laid, crossed, (land >= 0) & (every <= 0.0)


def _moving(ground: Ground, pack: _Pack, group: np.ndarray, piece: _t.Mapping[int, int], z, how,
            his, dem) -> Ground:
    """``ground`` with the numbers of :func:`_numbered` on its shapes, its rows and
    its models."""
    # (a line or a deck of the file: with the ground it is drawn at)
    pieces = ground.ground()
    at, land = shapely.STRtree([s.polygon for s in pieces]), [piece[s.n] for s in pieces]
    of = [piece.get(s.n, land[int(at.nearest(
        shapely.LineString(s.pts) if len(s.pts) > 1 else shapely.Point(s.pts[0])))]
        if land else 0) for s in ground.shapes]
    shapes = tuple(_dc.replace(s, structure=k) for s, k in zip(
        ground.shapes, of, strict=True) if k >= 0)
    over = z + pack.foot - his(pack.foot_xy)
    if len(z):
        ours = z + pack.foot - np.asarray(dem.z_many(*pack.foot_xy.T), float)
        # (he shaped none under the foot: what he placed the model over the ground
        # at; one that meets our ground at its ends stands on ours)
        over = np.where(np.isfinite(over) | pack.fixed, over, np.where(
            [how.get(k) == "its ends" for k in range(len(z))], ours, pack.foot + pack.over))
    placed = []
    for k in np.flatnonzero(group >= 0).tolist():
        dsf, rows, names, lat, lon, xy = pack.rows[k]
        placed.append(Placed(dsf, tuple(rows), os.path.basename(names[0]), lat, lon, xy,
                             round(float(z[k]), 3),
                             float(np.nan_to_num(pack.foot[k])), float(np.nan_to_num(pack.size[k])),
                             tuple(map(float, pack.foot_xy[k])), float(over[k]),
                             bool(pack.fixed[k]), 0.0 if pack.fixed[k] else float(pack.over[k]),
                             how.get(k, "fixed" if pack.fixed[k] else "his ground"),
                             int(group[k])))
    return _dc.replace(ground, shapes=shapes, objects=_rows_of(ground, placed),
                       placed=tuple(placed))


def _said(ground: Ground, pack: _Pack, alone: int, ours: _t.Sequence[float], loops, unknown, law,
          took) -> tuple[str, ...]:
    """The log lines of :func:`_grouped`."""
    how: dict[str, int] = {}
    for p in ground.placed:
        how[p.how] = how.get(p.how, 0) + 1
    land = {s.structure for s in ground.ground()}
    models = {p.group for p in ground.placed} - land
    apart = float(law.tables.structures.building_pad.complex_apart_m)
    return (f"{len(land)} complex(es) with ground of his and {len(models)} without, "
            f"{apart:.0f} m or more apart, {len(ours)} piece(s) of his ground ({sum(ours):.0f} m2) "
            f"near none are ours; {len(ground.placed)} model(s) in one ("
            + ", ".join(f"{m} {k}" for k, m in sorted(how.items()))
            + f"), {alone} fixed one(s) alone; {len(pack.of)} model file(s) read ({took[0]:.1f} s "
            f"read, {took[1]:.1f} s heights and complexes)",
            *(f"authored_height_disputed: {pack.rows[a][2][0]} and {pack.rows[b][2][0]} at "
              f"{pack.rows[a][3]:.6f},{pack.rows[a][4]:.6f}: drawn with models that differ by "
              f"{d:+.2f} m, the larger contact taken" for a, b, d in loops),
            *((f"{len(unknown)} model(s) near others stand on our ground alone, as "
               f"nothing of his within {_REACH_M:.0f} m says how high: " + "; ".join(
                   f"{pack.rows[k][2][0]} {pack.size[k]:.0f} m at {pack.rows[k][3]:.6f},"
                   f"{pack.rows[k][4]:.6f}" for k in unknown[:40]),) if len(unknown) else ()))


def _nearest(ground: Ground, xy: np.ndarray, which: np.ndarray) -> np.ndarray:
    """The height of his ground at its point nearest to each of ``xy`` (nan:
    not ``which``, or he shaped none)."""
    out, own = np.full(len(xy), np.nan), ground.ground()
    k = np.flatnonzero(which)
    if len(k) and own:
        at, plans = shapely.points(xy[k]), np.array([s.polygon for s in own], object)
        near = shapely.STRtree(plans).nearest(at)
        edge = shapely.get_coordinates(shapely.shortest_line(at, plans[near]))[1::2]
        for s in np.unique(near):
            out[k[near == s]] = own[int(s)].at(edge[near == s])
    return out


# ── his walls ────────────────────────────────────────────────────────────

def _stood_walls(pack: _Pack, placed: _t.Sequence[Placed], og, bends: tuple = ()
                 ) -> dict[int, WallComponent]:
    """The models of ``placed``, by their place in it, that are one straight
    standing wall (``outline_walls.is_wall``, its thickness the whole model's); with
    ``bends`` one that turns a corner too, as its straight pieces."""
    at = {(d, tuple(r)): k for k, (d, r, *_rest) in enumerate(pack.rows)}
    of = [(i, at[(p.dsf, p.rows)]) for i, p in enumerate(placed)
          if p.size >= float(og.wall_min_len_m)]
    of = [(i, k) for i, k in of if len(pack.parts[k])]
    got = pack.each(_as_wall, [(pack.at[k], pack.parts[k], og, bends) for _i, k in of],
                    [(pack.parts[k],) for _i, k in of], "authored ground: walls")
    return {i: WallComponent(tuple(map(shapely.Polygon, q)), hi - lo, placed[i].name, 0, top_y=hi,
                             seat_z=placed[i].z, crest=crest)
            for (i, _k), w in zip(of, got, strict=True) if w is not None
            for q, lo, hi, crest in [w]}


def _crest(t: np.ndarray, quads: _t.Sequence[np.ndarray]) -> tuple:
    """``WallComponent.crest`` of the pieces ``quads`` of a wall's triangles ``t``."""
    v, out = t.reshape(-1, 3), []
    at = shapely.points(v[:, :2])
    for q in quads:
        q = q if dist(q[0], q[1]) >= dist(q[1], q[2]) else np.roll(q, 1, axis=0)
        ends = []
        for a, b in ((q[0], q[3]), (q[1], q[2])):
            near = shapely.dwithin(shapely.LineString((a, b)), at, NEAR_M)
            top = v[near, 2] if near.any() else v[:, 2]
            ends.append((*map(float, 0.5 * (a + b)), float(top.max())))
        out.append(tuple(ends))
    return tuple(out)


def _as_wall(g, task) -> "tuple[list[np.ndarray], float, float, tuple] | None":
    """``([its rectangle], foot, top, its crest)`` of a model that is one straight wall; with
    ``bends`` (``wall_geometry._straight_runs``' own figures) of one round a corner a
    rectangle per straight piece, end to end (MEASURED KBIL 45.803768,-108.542208: a wall of five
    models, three of them bent, stood at its two ends alone)."""
    at, parts, og, bends = task
    t = _placed(g, at, parts, 0.0)
    # (one line, not a point each: a model of millions of triangles held 8 GB, HECA, RJTT)
    box = rotated_rectangle(shapely.linestrings(t.reshape(-1, 3)[:, :2]))
    if box.geom_type != "Polygon":          # (a sheet: no thickness)
        box = box.buffer(NEAR_M, cap_style="flat")
    q = shapely.get_coordinates(box)[:4]
    if np.hypot(*(q[1] - q[0])) > np.hypot(*(q[2] - q[1])):
        q = np.roll(q, 1, axis=0)
    lo, hi = float(t[:, :, 2].min()), float(t[:, :, 2].max())
    plan = t[:, :, :2].reshape(-1, 6)
    b = _boxes(g, (at, parts))
    if is_wall(plan, lo, hi, og, np.inf, float(np.hypot(*(q[1] - q[0]))),
               float((b[:, 3:5] - b[:, :2]).max())):
        return [q], lo, hi, _crest(t, [q])
    if not bends or not may_be_wall(plan, lo, hi, og, np.inf):
        return None
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    up = t[np.abs(n[:, 2]) <= _undersides._LEVEL * np.linalg.norm(n, axis=1)]
    ends, rows = farthest_ends(up[:, :, 0], up[:, :, 1])
    segs = list(zip(map(shapely.LineString, ends), rows, strict=True))
    got = []
    for run in _straight_runs(segs, *bends):
        p, wide = _band_polygon([segs[k][0] for k in run])
        if wide > bends[1]:                                             # (rows, side by side)
            return None
        got += [p] * (wide > 0.0)                                              # (no end face)
    meet = np.array([[p.distance(q) <= _TOUCH_M for q in got] for p in got], int).reshape(
        len(got), len(got)).sum(axis=0) - 1
    # (one run from end to end: walls that close, or branch, are a building's)
    if not got or meet.sum() != 2 * len(got) - 2 or (meet > 2).any():
        return None
    # (last: the plan takes the longest.  MEASURED HECA: 4 of the 5 min its models took here
    # to join the plan of one of two million triangles, that is no wall for its pieces)
    if not is_wall(plan, lo, hi, og, np.inf):
        return None
    quads = [shapely.get_coordinates(p)[:4] for p in got]
    return quads, lo, hi, _crest(t, quads)


def _rows_of(ground: Ground, placed: _t.Iterable[Placed]) -> dict:
    """His rows per DSF by the group of the model each is of (:class:`DsfRows`)."""
    objects = {}
    for name, d in ground.objects.items():
        row = {r: p.group for p in placed if p.dsf == name for r in p.rows if p.how == "fixed"}
        own = {r for p in placed if p.dsf == name for r in p.rows} - row.keys()
        runs: dict[int, list] = {}
        for a, b in sorted(q for v in d.fixed.values() for q in v):
            for r in (r for r in range(a, b + 1) if r not in own):
                g = row.get(r, 0)
                if runs.get(g) and runs[g][-1][1] == r - 1:
                    runs[g][-1][1] = r
                else:
                    runs.setdefault(g, []).append([r, r])
        over: dict[int, list] = {}
        for p in placed:
            if p.dsf == name and p.how != "fixed":
                over.setdefault(p.group, []).extend((r, p.z) for r in p.rows)
        objects[name] = _dc.replace(d, fixed={g: tuple(map(tuple, v)) for g, v in runs.items()},
                                    joined={g: tuple(sorted(v)) for g, v in over.items()})
    return objects


# ── a pack that ships no ground ──────────────────────────────────────────

def _several(pack: _Pack, ids: _t.Sequence[int], thick: float, dem, law
             ) -> dict[int, tuple[np.ndarray, np.ndarray, list]]:
    """Of each model of ``ids`` that is SEVERAL COMPLEXES (:func:`_complexes`, no part of
    one touches the other, through any standing model of the pack, or is so near that no
    cell of the grid it is drawn by, :data:`_CELL_M`, tells them apart; what lies across a
    street follows its own ground, owner RULINGS 2026-12-31a): its plan in pieces, the
    complex of each, and the tracks between them (:func:`_tracks`). A fence or a free wall (no
    thicker than ``thick``) goes with the one it touches and joins no two (2026-12-24c; MEASURED
    HECA 30.124402,31.405597: along its fences too, a city 2.5 km across, on ground from 71 to
    103 m, was one, its houses up to 19 m up).  A sheet of loose items (:attr:`_Pack.loose`)
    is as many as they are, and ties none."""
    of = [k for k, p in enumerate(pack.parts) if len(p) and not pack.loose[k]
          and pack.high[k] >= _LOOSE_H_M and pack.size[k] >= _undersides.SMALL_M]
    loose = [k for k in ids if pack.loose[k]]
    plans = dict(zip(of, _plans(pack, of), strict=True))
    tracks = _tracks(pack, plans, law, dem=dem)
    plans = [q[shapely.area(q) > _TOUCH_M] if tracks[k] else q for k, p in plans.items() for q in [
        shapely.get_parts(shapely.difference(p, shapely.union_all([t for t, _held in tracks[k]])))]]
    own = np.repeat(of, [len(q) for q in plans]).astype(int)
    bits = np.concatenate([np.zeros(0, object), *plans])
    wide = 2.0 * shapely.area(bits) > thick * shapely.length(bits)
    one = np.full(len(bits), -1)
    one[wide] = _complexes(bits[wide], np.sqrt(2.0) * _CELL_M)
    one = _led(one, bits)
    alone = one < 0
    one[alone] = one.max(initial=-1) + 1 + _complexes(bits[alone], _TOUCH_M)
    sheets = {k: (q, _complexes(q, _TOUCH_M), []) for k, p in zip(
        loose, _plans(pack, loose), strict=True) for q in [shapely.get_parts(p)] if len(q) > 1}
    return {k: v for k, v in sheets.items() if v[1].max()} | {
        k: (bits[own == k], one[own == k], tracks[k]) for k in ids
        if len(np.unique(one[own == k])) > 1}


def _parted(bits: np.ndarray, one: np.ndarray, pads: _t.Sequence[Shape], first: int, home: int,
            floors: int) -> tuple[np.ndarray, np.ndarray, shapely.STRtree]:
    """``(structure, whether it has a pad, tree)`` of the plans ``bits`` and then of the
    ``pads``, of a model of several complexes (:func:`_several`): each
    with a pad (``pads``) is one, numbered from ``first`` on, that with the most of them (of
    the first ``floors``, before the decks of bridges) its ``home``; one that has none rides
    the nearest.  What touches a pad is one
    with it (MEASURED LOWS 47.794931,12.998469: the front of the terminal, walls whose roof
    is another file's, has no plan, and its ends went with three complexes, 1 m off)."""
    if not pads:
        return np.full(len(bits), home), np.zeros(len(bits), bool), shapely.STRtree(bits)
    n, polys = len(bits), np.array([s.polygon for s in pads], object)
    one, bits = np.r_[one, one[shapely.STRtree(bits).nearest(polys)]], np.r_[bits, polys]
    tie = list(range(one.max() + 1))
    for i, j in shapely.STRtree(bits).query(polys, "dwithin", distance=_TOUCH_M).T.tolist():
        tie[find_root(tie, int(one[n + i]))] = find_root(tie, int(one[j]))
    one = np.array([find_root(tie, c) for c in one.tolist()])
    of_pad = one[n:]
    held = np.isin(one, of_pad)
    whose, near = one[held], shapely.STRtree(bits[held])
    size = np.bincount(of_pad[:floors or None], [s.polygon.area for s in pads[:floors or None]])
    number = {c: first + i for i, c in enumerate(sorted({*whose.tolist()} - {size.argmax()}))}
    for c in np.unique(one[~held]).tolist():
        at = whose[near.nearest(shapely.union_all(bits[one == c]))]
        number[c] = number.get(int(at), home)
    return (np.array([number.get(c, home) for c in one.tolist()]), held, shapely.STRtree(bits))


def _in_nets(bits: np.ndarray, one: np.ndarray, pads: _t.Sequence[Shape]
             ) -> tuple[np.ndarray, np.ndarray]:
    """``(the complex of each of the pads, whether that is a net)``, of the ``pads`` of a model
    of several complexes (:func:`_several`): a net of roads and bridges is a complex larger
    than any aircraft of which its floors carry less than a quarter.  They do not say how
    high it stands (MEASURED KSEA 47.465034,-122.300195: 1,720 m of access roads went 15 m
    down with four slabs of 23 to 127 m2, our ground dug under them)."""
    plans, tree = np.array([s.polygon for s in pads], object), shapely.STRtree(bits)
    at = one[tree.nearest(plans)]
    i, j = tree.query(plans, predicate="intersects")
    most = np.argsort(shapely.area(shapely.intersection(plans[i], bits[j])), kind="stable")
    at[i[most]] = one[j[most]]          # (each with what it lies under the most of)
    floor = np.bincount(at, shapely.area(plans), one.max() + 1)
    net = 4.0 * floor < np.bincount(one, shapely.area(bits))
    for c in np.unique(at[net[at]]).tolist():
        net[c] = rectangle_axes(shapely.union_all(bits[one == c]))[1] > _CRAFT_M
    return at, net[at]


def _in_town(pads: _t.Sequence[Shape], at: np.ndarray, own, height: _t.Callable, over: float
             ) -> np.ndarray:
    """Which of the ``pads``, each of the complex ``at``, are of a house outside the airport's
    ``own`` ground that the terrain carries as it is: every floor of it where its model
    stands, the relief (``height`` at points) under them all no more than
    :data:`_GROUND_M`.  It sits there like any other house, without a pad (MEASURED LOWS
    47.804961,13.004181: 3,458 of a city, one model)."""
    plans = np.array([s.polygon for s in pads], object)
    xy, of = shapely.get_coordinates(shapely.segmentize(plans, _LOOSE_M), return_index=True)
    top, low = np.full(at.max() + 1, -np.inf), np.full(at.max() + 1, np.inf)
    z = height(xy)
    np.fmax.at(top, at[of], z)
    np.fmin.at(low, at[of], z)
    ours = shapely.intersects(plans, own) | np.array(
        [np.abs(np.array(s.z) + over).max() > _STANDS_M for s in pads])
    return ~(np.bincount(at, ours) > 0)[at] & (top - low <= _GROUND_M)[at]


class _Item(_t.NamedTuple):
    """One thing of a model that has no floor (:func:`_lone`): its plan, the height it meets
    the ground at (no number: as drawn), whether it follows the ground along, and whether it
    is low and stands on it."""

    plan: _t.Any
    at: float
    along: bool
    low: bool


def _lone(pack: _Pack, k: int, bits: np.ndarray, one: np.ndarray, zero: float, thick: float,
          town: _t.Container[int]) -> tuple[np.ndarray, list[_Item]]:
    """What of the model ``k`` stands on no floor, of its plans ``bits``, each of the complex
    ``one`` (-1: of a building): per plan its number, and each (:attr:`Bend.lone`; owner
    2026-12-31: it sits on the graded pavement or terrain).  Its lowest point is on the
    ground; what hangs over the model's own zero, or is drawn far into the ground, keeps
    that zero there.  A fence and a row of cars follow the ground along.  What is larger
    than any aircraft, :data:`_CRAFT_M`, and neither, nor of a house in ``town``
    (:func:`_in_town`), is a net of roads and bridges: as drawn."""
    out, items = np.full(len(bits), -1), []
    box, parts, a = pack.boxes[k], pack.parts[k], pack.at[k]
    v = pack.tri[pack.cut[parts]][:, 0]
    of = shapely.STRtree(bits).nearest(shapely.points(
        a[0] + v @ (a[2], 0.0, a[3]), a[1] + v @ (a[4], 0.0, a[5])))
    foot, top = np.full(len(bits), np.inf), np.full(len(bits), -np.inf)
    np.minimum.at(foot, of, box[:, 2])
    np.maximum.at(top, of, box[:, 5])
    mine = np.flatnonzero(one >= 0)
    # (a car's mirror is no thing by itself)
    for q in (mine[r] for r in runs_of(_complexes(bits[mine], _STANDS_M))) if len(mine) else ():
        plan, z = shapely.union_all(bits[q]), foot[q].min()
        _axis, long, short = rectangle_axes(plan)
        # (ten times as long as wide, round its corners too: no bus)
        fence = 40.0 * plan.area <= plan.length * min(plan.length, 20.0 * thick)
        low = top[q].max() - z < _LOOSE_H_M
        stands = abs(z + pack.over[k]) <= _STANDS_M
        net = long > _CRAFT_M and not fence and not low and one[q[0]] not in town
        out[q] = len(items)
        items.append(_Item(plan, float("nan") if net else round(float(
            zero + (z if stands else -pack.over[k])), 3), bool(long > _undersides.SMALL_M and (
                fence or low or long > 10.0 * short)), low and stands))
    return out, items


def _indoors(items: _t.Sequence[_Item], pads: shapely.STRtree) -> np.ndarray:
    """Which of ``items`` are in or on a building, most of the plan on its ``pads``, and no
    car: the glass of a tower and the rooms of a hall that are a model of their own (MEASURED
    KMSO 46.9142,-114.0922), no part of which the ground sets down alone."""
    plans = np.array([q.plan for q in items], object)
    on = np.zeros(len(items))
    i, j = pads.query(plans, predicate="intersects")
    np.add.at(on, i, shapely.area(shapely.intersection(plans[i], pads.geometries[j])))
    return (2.0 * on >= shapely.area(plans)) & ~np.array([q.low for q in items], bool)


def _joined(ground: Ground, law) -> tuple[tuple[int, int], ...]:
    """The pairs of structures whose floors on the ground touch (:attr:`Ground.one`, as in
    :func:`_parted`), a fence's never.  MEASURED KLAX: by all their models draw, footbridges
    and roofs too, 16 structures of eight terminals were one, 1,350 m long."""
    thick = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    by: dict[int, list] = {}
    for s in ground.shapes:
        if s.n in ground.added:
            by.setdefault(s.structure, []).append(s.polygon)
    of, plans = [], []
    for k, q in by.items():
        if 2.0 * shapely.area(q).sum() > thick * shapely.length(q).sum():
            of, plans = of + [k] * len(q), plans + q
    met = shapely.STRtree(plans).query(np.array(plans, object), "dwithin",
                                       distance=_TOUCH_M).T.tolist()
    return tuple(sorted({(of[i], of[j]) for i, j in met if of[i] < of[j]}))


def _of_deck(plan, driven: np.ndarray, t: np.ndarray, thick: float, storey: float
             ) -> np.ndarray:
    """Which of the faces ``t`` are of the deck of a bridge or stand on it: its ``plan``,
    the edges ``thick``, and what is ``driven`` on (``authored_ground.deck_faces``); all less
    than a ``storey`` under that.  What reaches further down stands on what the bridge
    passes over."""
    at = t.mean(axis=1)[:, :2]
    on = shapely.contains_xy(plan.buffer(thick, join_style="mitre"), at)
    on[on] = t[on, :, 2].min(axis=1) > on_triangles(driven, at[on]) - storey
    return on


def _from_models(ground: Ground, pack: _Pack, dem, law, extent, decks: _t.Callable
                 ) -> tuple[Ground, tuple[str, ...]]:
    """``(ground, log lines)`` of a pack that ships none (``Ground.stated``): the
    simulator drops each of its placements on our ground at its own origin, so each is a
    structure of its own, begun at the survey there, and a level of it counts over its own
    zero alone.  It stands with the floors it is drawn with (``underside_grid.floors_of``),
    pads of ours that move with it (:attr:`Ground.added`), each down to the wall's foot at
    its edge; with those a file lists for it (:attr:`Ground.listed`) in their place.  One
    that is a wall has its top at the ground it holds, the higher of its two sides, and no
    pad: drawn with its foot in the ground, under its zero (MEASURED KBDN
    44.092835,-121.198060: a tower 32 m high and 11 m wide, KTUS 32.122913,-110.938304: the
    girders of a solar roof, both begun at their zero, had their tops at the ground), and
    holding ground as he placed it (``wall_sides.sides_on_ground``, by the survey: MEASURED
    LESO 43.374594,-1.791871: 882 sails of boats, a keel under their zero, and 21 fronts of
    houses had theirs at the ground, 15 to 21 m down).  What
    is flat, small or stands on posts stays on the ground as it is.

    A model of several complexes (:func:`_several`) is a structure per complex, each on its
    own ground, and is drawn so (:attr:`Bend.parts`).  A floor that is the deck of a bridge
    (``decks``) is a part of its complex and no pad: what lies under one is
    what it passes over (MEASURED LGAV 37.931322,23.939407: 7,073 m2 of a taxiway's bridge,
    a wall of ground across the railway under it).  MEASURED LOWS 47.804961,13.004181:
    the houses of a town 10 km across, one model on one plane, stood up to 13 m over their
    ground with pads of ours under them, the streets between climbing to each."""
    pad, og = law.tables.structures.building_pad, law.tables.structures.outline_groups
    listed = {(dsf, r): n for n, (dsf, rows) in ground.listed.items() for r in rows}
    said_of: dict[int, list[Shape]] = {}
    for s in ground.shapes:
        said_of.setdefault(s.structure, []).append(s)
    zero = np.asarray(dem.z_many(*pack.xy.T), float) + pack.over if len(pack.xy) else np.zeros(0)
    ids = [k for k, p in enumerate(pack.parts) if len(p) and not pack.fixed[k]
           and pack.size[k] >= _undersides.SMALL_M and np.isfinite(zero[k])]

    def as_placed(k: int, z: float, over: float) -> Placed:
        dsf, rows, names, lat, lon, xy = pack.rows[k]
        return Placed(dsf, tuple(rows), os.path.basename(names[0]), lat, lon, xy,
                      round(z, 3), float(pack.foot[k]), float(pack.size[k]),
                      tuple(map(float, pack.foot_xy[k])), over, False, float(pack.over[k]),
                      "our ground", k + 1)
    deep = [k for k in ids if pack.over[k] + pack.foot[k] < -_FOOT_M]
    tunnel = law.tables.structures.tunnel.object
    thick = float(tunnel.wall_face_max_thickness_m)
    survey, walls = on_survey(SimpleNamespace(dem=dem)).dem, {}
    for i, w in _stood_walls(pack, [as_placed(k, float(zero[k]), 0.0) for k in deep], og, (
            float(law.tables.structures.cutout.wall_corridor.parallel_max_deg), thick)).items():
        # (one begun at its lower side reaches up to the ground it holds)
        up = upper_ground(survey, w.pieces[0], w.height_m) - w.top_y
        if sides_on_ground((_dc.replace(w, seat_z=float(np.fmax(w.seat_z, up))),), (), survey,
                           float(tunnel.shell_rim_ground_m), 0.5 * thick)[0]:
            walls[deep[i]] = w
    placed, stood, shapes, pads, outlines, rows_of, drawn, uncut = [], [], [], [], [], [], [], []
    bridges: list[Shape] = []
    count = {"by the file": 0, "by their models": 0}
    several, tracks, last = _several(pack, ids, thick, dem, law), [], len(pack.rows)
    for k in ids:
        said = said_of.get(next((n for r in pack.rows[k][1]
                                 for n in [listed.get((pack.rows[k][0], r))] if n is not None), -1))
        wall = walls.get(k)
        if said and all(s.kind == "wall" for s in said):
            wall = _wall_of(said, pack.rows[k][2][0])
        if wall is not None:
            up = upper_ground(dem, wall.pieces[0], wall.height_m)
            z = up - wall.top_y if np.isfinite(up) else float(zero[k])
            stood.append(_dc.replace(wall, seat_z=round(z, 3)))
            placed.append(as_placed(k, z, np.inf))
            continue
        a = pack.at[k]
        if said is None:
            floors, feet, seen = [], np.zeros((0, 3)), []
            spans = decks(pack.rows[k][0], pack.rows[k][1], a[:2], float(pack.size[k]))
            t = _placed({"tri": pack.tri, "cut": pack.cut}, np.array(
                [0.0, 0.0, 1.0, 0.0, 0.0, 1.0]), pack.parts[k], 0.0)[:, :, [0, 2, 1]]
            low = np.ptp(t[:, :, 1]) < _LOOSE_H_M

            def to(q: np.ndarray, a=a) -> np.ndarray:
                return np.c_[a[0] + q[:, 0] * a[2] + q[:, 1] * a[3],
                             a[1] + q[:, 0] * a[4] + q[:, 1] * a[5]]
            for span in spans:
                t = t[~_of_deck(*span, np.dstack([to(t[:, :, [0, 2]].reshape(-1, 2)).reshape(
                    -1, 3, 2), t[:, :, 1]]), thick, float(pad.low_level_min_step_m))]
            if not low and len(t):
                floors, feet, seen = _undersides.floors_of(t, lambda q, k=k, to=to: np.asarray(
                    dem.z_many(*to(q).T), float) - zero[k], float(pad.low_level_min_step_m), float(
                        law.tables.common.roles["parking_lot"].longitudinal), thick,
                    stands=-float(pack.over[k]), bank=float(
                        law.tables.structures.channel.bank_slope))
            if not floors or sum(q.area for q, _h in floors) < _undersides.LEAST_M2 or min(
                    np.min(h if np.ndim(h) == 0 else h[..., 2]) for _q, h in floors
                    ) > _undersides.ON_LEVEL_M:
                if k not in several and not spans:
                    continue
                floors, feet, seen = [], np.zeros((0, 3)), []
            floors = [(shapely.transform(q, to), h if not np.ndim(h) else np.dstack(
                [to(h[..., :2].reshape(-1, 2)).reshape(-1, 3, 2), h[..., 2]])) for q, h in floors]
            low = _undersides.drawn_low(floors, float(pad.low_level_min_step_m))
            mine, was = (_undersides.floor_pads(
                q, np.c_[to(feet), feet[:, 2]], low,
                float(law.tables.structures.basin.floor_clearance_m), float(tunnel.crease_deg))
                for q in (floors, [(shapely.transform(s, to), h) for s, (_q, h) in zip(
                    seen, floors, strict=True)]))
            drawn += [[k, q, h, k + 1]
                      for (q, h), deep in zip(floors, low, strict=True) if deep]
        else:
            mine, was, spans = said, [], []
        # (what is under a track is at neither end's height)
        rail = several[k][2] if said is None and k in several else []
        over = shapely.union_all([q for q, _ends in rail])
        mine = [s for s in mine if 2.0 * s.polygon.intersection(over).area <= s.polygon.area
                ] if rail else mine
        drawn = [q for q in drawn if q[0] != k or not rail or
                 2.0 * q[1].intersection(over).area <= q[1].area]
        first, of = len(shapes), np.full(len(mine), k + 1)
        level = [s for s in mine if s.kind in ("pad", "floor") and s.z]
        lone = items = None
        # (each a part of its complex as a pad is, and none: :func:`_of_deck`)
        spans = [Shape("deck", k + 1, 0, tuple(q.exterior.coords)[:-1], ()) for q, _t0 in spans]
        bridges += spans
        seeds, at_decks = [*level, *spans], [k + 1] * len(spans)
        if said is None and k in several:
            bits, one = several[k][:2]
            town: set[int] = set()
            if level:
                at, bare = _in_nets(bits, one, level)
                if extent is not None:
                    house = ~bare & _in_town(level, at, extent, lambda q: np.asarray(
                        dem.z_many(*q.T), float), float(pack.over[k]))
                    town, bare = set(at[house].tolist()), bare | house
                gone = {id(s) for s, off in zip(level, bare, strict=True) if off}
                # (with what was drawn of it, or the next house is fitted to it: MEASURED LOWS
                # 47.802322,12.978357, 10 m into the hill by a house 230 m away)
                off = shapely.union_all([s.polygon for s in level if id(s) in gone])
                was = [s for s in was if 2.0 * s.polygon.intersection(off).area <= s.polygon.area]
                mine, level = ([s for s in q if id(s) not in gone] for q in (mine, level))
                seeds = [*level, *spans]
            whose, held, tree = _parted(bits, one, seeds, last + 1, k + 1, len(level))

            def part(q, whose=whose, tree=tree) -> np.ndarray:
                return whose[tree.nearest(q)]
            of = part([s.polygon for s in mine]) if mine else of[:0]
            at_decks = part([s.polygon for s in spans]).tolist() if spans else []
            last = max(last, int(whose.max()))
            lone, items = _lone(pack, k, bits, np.where(held[:len(bits)], -1, one),
                                 float(zero[k]), thick, town)
            for q in drawn:
                if q[0] == k:
                    q[3] = int(part(q[1]))
            was = [_dc.replace(s, structure=int(part(s.polygon))) for s in was]
        # (what its pads were read off, for the fit to the survey: a floor laid on to its walls
        # says nothing new of where the ground is.  MEASURED KMSO 46.919701,-114.084888)
        uncut += [_dc.replace(s, structure=whose, z=tuple(
            round(float(zero[k] + h), 3) for h in s.z)) for s in was
            for whose in [max(s.structure, k + 1)] if whose in of]
        for s, whose in zip(mine, of.tolist(), strict=True):
            shapes.append(_dc.replace(s, structure=whose, n=len(shapes), z=tuple(
                round(float(zero[k] + h), 3) for h in s.z), z2=tuple(
                round(float(zero[k] + h), 3) for h in s.z2)))
        if not seeds and lone is None:
            continue
        if level:
            count["by the file" if said else "by their models"] += 1
        for whose in np.unique(of).tolist():
            if not level:
                break
            own = [s for s in shapes[first:] if s.structure == whose
                   and s.kind in ("pad", "floor") and s.z]
            plan = shapely.union_all([s.polygon for s in own])
            outlines.append(plan)
            rows_of.append((pack.rows[k][0], tuple(pack.rows[k][1])))
            c = plan.representative_point()
            # (it fronts no ground of his: its level is its own alone)
            at = round(float(zero[k]), 3)
            pads.append({"n": [s.n for s in own], "level": at, "survey": at,
                         "contact": (1.0, 0, at, at), "xy": (c.x, c.y), "m2": round(plan.area),
                         "models": 1, "outside": 0, "in_other": 0, "own_shift": False,
                         "clash": 0.0})
        if lone is not None and (len({*of.tolist()} | {*at_decks}) > 1 or items):
            # (no point of one complex is nearest a cell of another: :func:`_several`)
            corner, cells = _cells(shapely.union_all(
                [*several[k][0], *(q for q, _ends in rail), *(s.polygon for s in seeds)]), _CELL_M)
            at = shapely.points(np.array(corner) + (cells + 0.5) * _CELL_M)
            on = np.full(len(cells), -1)
            for n, (q, _held) in enumerate(rail):
                on[shapely.dwithin(q, at, _CELL_M) & (on < 0)] = n
            spans = tuple(tuple((*xy, int(part(shapely.Point(xy)))) for xy in held.values())
                          for _q, held in rail)
            lone = np.append(lone, np.full(len(seeds), -1))[tree.nearest(at)]
            tracks.append((Bend(
                k + 1, corner, _CELL_M, cells, len(placed) if seeds else -1, tuple(map(float, a)),
                parts=part(at), on=on, spans=spans, lone=np.where(on < 0, lone, -1)), k, items))
        if seeds:
            placed.append(as_placed(k, float(zero[k]), float(pack.foot[k] + pack.over[k])))
    laid = shapely.STRtree([s.polygon for s in shapes if s.kind in ("pad", "floor") and s.z])
    bends = []
    for b, k, items in tracks:
        inside = _indoors(items, laid) if items else np.zeros(0, bool)
        if b.model < 0:                 # (a model of items alone)
            size = shapely.area([q.plan for q in items])
            if 2.0 * size[inside].sum() >= size.sum() or len(items) == 1 and not items[0].along:
                continue            # (the simulator drops it whole)
            b, inside = _dc.replace(b, model=len(placed)), inside & False
            placed.append(as_placed(k, float(zero[k]), float(pack.foot[k] + pack.over[k])))
        b = _dc.replace(b, lone=np.where(np.append(inside, False)[b.lone], -1, b.lone),
                        low=tuple((q.at, q.along) for q in items))
        if (b.lone >= 0).any() or np.ptp(b.parts):
            bends.append(b)
    ground = _dc.replace(ground, placed=tuple(placed), stood=tuple(stood), pads=tuple(pads),
                         shapes=tuple(shapes), added=frozenset(
                             s.n for s in shapes if s.kind in ("pad", "floor") and s.z),
                         uncut=tuple(uncut), outlines=tuple(outlines),
                         outline_rows=tuple(rows_of), tracks=tuple(bends))
    ground = _dc.replace(ground, one=_joined(ground, law))
    levels = [len({min(s.z) for s in shapes if s.n in p["n"]}) for p in pads]
    objects, kept = _on_drawn_floors(_rows_of(ground, placed), pack, placed, zero, drawn)
    return _dc.replace(ground, objects=objects), (
        f"{len(pads)} building(s) stand on their own floors ({count['by their models']} read off "
        f"their models, {count['by the file']} listed by the file), {sum(n > 1 for n in levels)} "
        f"of them on more than one level, and {len(stood)} wall(s) at the ground they hold; "
        f"{len(pack.of)} model file(s) read ({pack.took:.1f} s)",
        f"{len(bridges)} deck(s) of bridges are no floor "
        f"({sum(s.polygon.area for s in bridges):.0f} m2)",
        f"{len(drawn)} floor(s) of {len({k for k, *_ in drawn})} building(s) are drawn over ground "
        f"cut for them ({sum(q.area for _k, q, *_h in drawn):.0f} m2), our ground "
        f"{law.tables.structures.basin.floor_clearance_m:g} m under each; what stands on one stays "
        "on it: " + ("; ".join(kept) or "nothing"), "; ".join(
            f"{placed[b.model].name} is {len(np.unique(b.parts[b.lone < 0]))} complexes that do "
            f"not touch, each on its own ground, and {len(b.low)} thing(s) with no floor, "
            f"{sum(z != z for z, _along in b.low)} of them as drawn"
            for b in bends), _unread(pack, placed))


def _on_drawn_floors(objects: dict, pack: _Pack, placed: _t.Sequence[Placed], zero: np.ndarray,
                     drawn: _t.Sequence[tuple]) -> tuple[dict, list[str]]:
    """``(his rows, what was found)``: ``objects`` with what the pack puts on the ground
    where a model draws the floor over it (``drawn``: the model, the plan, its height over
    the model's zero, its structure) at that floor, moving with it: our ground is lower
    there."""
    have, kept = {(p.dsf, r) for p in placed for r in p.rows}, []
    for k, plan, h, of in drawn:
        for i in np.flatnonzero(shapely.contains_xy(plan, *pack.xy.T) & ~pack.fixed):
            dsf, rows, names, lat, lon, _xy = pack.rows[i]
            if any((dsf, r) in have for r in rows):
                continue
            have.update((dsf, r) for r in rows)
            z = round(float(zero[k] + pack.over[i] + (
                on_triangles(h, pack.xy[i])[0] if np.ndim(h) else h)), 3)
            on = objects[dsf].joined
            objects[dsf] = _dc.replace(objects[dsf], joined={**on, of: tuple(sorted(
                (*on.get(of, ()), *((r, z) for r in rows))))})
            kept.append(f"{os.path.basename(names[0])} at {lat:.6f},{lon:.6f}, {z:.2f} m")
    return objects, kept


def _wall_of(said: _t.Sequence[Shape], name: str) -> WallComponent:
    """The wall a file lists as a line at its top with its foot, heights over its zero."""
    s = max(said, key=lambda s: s.line.length)
    plan = s.line.buffer(0.5 * max(s.thickness_m, _TOUCH_M), cap_style="flat", join_style="mitre")
    top = float(np.median(s.z))
    return WallComponent((plan,), top - float(np.median(s.z2)), os.path.basename(name), 0,
                         top_y=top)


def _unread(pack: _Pack, placed: _t.Sequence[Placed]) -> str:
    """What of the placements the new path gives no place: each stays on the ground."""
    have = {(p.dsf, r) for p in placed for r in p.rows}
    left = [(f, k) for k, (dsf, rows, fs, *_r) in enumerate(pack.rows)
            for r, f in zip(rows, fs, strict=True) if (dsf, r) not in have]
    lib = sum(f not in pack.of for f, _k in left)
    return (f"left on the ground as today: {pack.other} .agp or other placement(s), {lib} of "
            f"models that are not the pack's (library) or have no solid face, "
            f"{len(left) - lib} of the pack's own (small, flat, on posts or at a fixed height); "
            f"facades and forests are not read")


# ── the whole derivation ─────────────────────────────────────────────────

def _objects(texts: _t.Mapping[str, str]) -> list[str]:
    """Every file the DSF dumps ``texts`` place, once."""
    return sorted({ln.split(None, 1)[1].strip() for text in texts.values()
                   for ln in text.splitlines() if ln.startswith("OBJECT_DEF ")})


def reads(ground: Ground, root: str, texts: _t.Mapping[str, str], frame, osm_ways,
          ways: _t.Sequence, paved: _t.Sequence, own=None, runways: _t.Sequence = ()
          ) -> dict[str, str]:
    """What :func:`derived` is a function of beside the law and the survey (its
    record's witnesses): ``{name: digest}`` of the
    file's ground as read, the frame, the pristine DSF dumps, the CONTENT of every
    model they place (a file that is gone is one too), the mapped ways, the taxi
    lines, the pavement, the airport's ``own`` ground and the centrelines of its
    ``runways``."""
    files = _objects(texts)
    shas = file_shas([os.path.join(root, *f.split("/")) for f in files])
    return {"ground": value_digest(ground), "frame": repr(frame),
            "dsfs": value_digest(sorted(texts.items())),
            "models": value_digest(list(zip(files, shas, strict=True))),
            "ways": value_digest(tuple(osm_ways)), "taxi": value_digest(tuple(ways)),
            "paved": value_digest(tuple(paved)), "own": value_digest(own and own.wkb),
            "runways": value_digest(tuple(runways))}


@_undersides.read_once()
def derived(icao: str, ground: Ground, root: str, texts: _t.Mapping[str, str], to_xy,
            osm_ways, ways: _t.Sequence, paved: _t.Sequence, law, dem, own=None,
            runways: _t.Sequence = ()) -> tuple[Ground, tuple[str, ...]]:
    """``(ground, log lines)``: the pack's authored ``ground`` as read made the one
    the build takes: what each of his shapes is, as he drew it (owner RULINGS
    2026-12-22b), his ground wherever he shaped it (2026-12-25a), what of it
    moves together (:func:`_grouped`), and a pad of ours under the models he
    shaped no ground for, with what our ground stays under there (2026-12-21c).
    Then what our ground does under a road, a ramp, a deck on columns, a track, a wall
    and a bank of his.  A function of :func:`reads`, the law and the survey ``dem``
    alone, so a build keeps it (``airport/stage_cache``)."""
    pad = law.tables.structures.building_pad
    laps = _clocks.Laps(announce=f"{icao} authored ground")
    laps.section("what his shapes are")
    shells = ""
    if not ground.stated:
        ground, shells = _off_shells(ground, root, texts, to_xy, osm_ways, dem, law)
    models = _authored.Models(ground, root, texts, to_xy)
    ends, roads = _authored.deck_ends(models, (*ways, *runways), law), \
        _authored.road_ends(models, osm_ways, law)
    # (a face of a terrace MODEL is that model's, no ground of his: the simulator draws
    # the model over the ground whatever we lay under it.  MEASURED KMRY
    # 36.582611,-121.831465: a patchwork of trenches)
    faces = [s.polygon for s in ground.shapes if s.model]
    ground = _dc.replace(ground, shapes=tuple(s for s in ground.shapes if not s.model))
    ground = _authored.outlined(_authored.named(ground, dem, osm_ways, law), models)
    ground = _dc.replace(ground, between=_authored.between_walls(ground, models, law))
    said, thin = [shells], ()
    if not ground.stated:
        laps.section("what stands where")
        with _Pack(ground, root, texts, to_xy, law).at_work() as pack:
            ground, lines_ = _from_models(ground, pack, dem, law, own, _authored.deck_faces(
                models, ends))
        said += lines_
    elif ground.outlines is None:
        ground = _authored.walled(ground, None, dem, law)
        said.append(_authored.shapes_line(ground))
    else:
        laps.section("what stands by itself")
        with _Pack(ground, root, texts, to_xy, law).at_work() as pack:
            stand = _standing(pack, ground, _authored.outline_rises(ground, models), law)
            thin = stand.thin
            laps.section("what his shapes are")
            ground, held = _authored.standing(ground, faces, stand.aside)
            # models near together move as one, with the ground they hold (2026-12-24a, 24c)
            laps.section("what is one complex")
            # (what may be a bridge is asked for its deck: those files at once)
            models.read(pack.rows[k][:2] for k in stand.plans if not pack.fixed[k])
            ground, linked = _grouped(ground, pack, stand, dem, law,
                                     ends=ends, roads=_authored.of_bridges(models, roads, law),
                                     spans=[ln for _w, ln in bridge_lines(osm_ways)],
                                     rails=[ln for _w, ln in bridge_lines(
                                         osm_ways, lambda t: "railway" in t)],
                                     road_spans=_authored.road_bridges(osm_ways),
                                     driven=models.driven,
                                     stood_on=lambda g: _authored.stood_on(
                                         g, models, dem, ways, law))
            ground = _authored.walled(ground, models, dem, law)
        said += [held, _authored.shapes_line(ground), *linked]
    if ground.outlines is not None:
        laps.section("undersides")
        areas = _undersides.undersides_of(root, texts, ground, to_xy,
                                          float(pad.author_object_pad_m),
                                          float(pad.low_level_min_step_m), thin, paved)
        laps.section("pads and bridges")
        ground = _authored.bridged(_undersides.with_pads(
            ground, areas, dem, float(pad.low_level_min_step_m),
            float(pad.complex_apart_m)), models, ends, law,
                                   _authored.landed(roads, ground, osm_ways, dem, law), osm_ways)
        at = [p for p in ground.pads if p["level"] is not None]
        bad = [sum(p["own_shift"] for p in at),
               sum(p["clash"] > _undersides.ON_LEVEL_M for p in at),
               sum(not p["contact"][2] <= p["level"] <= p["contact"][3] for p in at)]
        said.append(
            f"{len(areas)} area(s) of models with no ground of the "
            f"file; {len(at)} pad(s) at his ground beside them, {len(ground.pads) - len(at)} "
            f"of ours at the level of what they front, {len(ground.limits())} underside(s) "
            f"our ground stays under; a {bad[0]} shift(s) of their own, b {bad[1]} pad(s) "
            f"over another off its level, c {bad[2]} level(s) off his ground at the contact")
    models = models.on(ground)
    laps.section("roads and floors")
    ground, line_ = _undersides.among(
        _undersides.on_roads(ground, osm_ways, dem, law), models, dem, law)
    said.append(line_)
    laps.section("ramps")
    ground, line_ = _authored.on_ramps(ground, models, osm_ways, law)
    said.append(line_)
    laps.section("columns")
    ground, line_ = _undersides.on_columns(ground, models, osm_ways, law, paved)
    said.append(line_)
    laps.section("tracks")
    ground, line_ = _undersides.under_tracks(ground, models, dem, law, paved)
    said.append(line_)
    laps.section("walls")
    ground, line_ = _authored.with_walls(ground, models, law)
    said.append(line_)
    laps.section("banks")
    ground, line_ = _authored.on_banks(ground, models, dem, law)
    said.append(line_)
    laps.close()
    print(f"[authored-ground] {icao}: derived in {sum(laps.laps.values()):.1f} s: {laps.line(12)}")
    return ground, tuple(filter(None, said))

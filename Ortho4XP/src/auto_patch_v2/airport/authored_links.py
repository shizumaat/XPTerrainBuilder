"""WHAT OF A PACK'S AUTHORED GROUND AND MODELS BELONGS TOGETHER (owner RULINGS
2026-12-22b to 22f: "no connection opened, stepped or bent"): the one place
that finds models touching in three dimensions.

A GROUP is the islands of his kept ground, united wherever one placed model
stands on two of them, solid parts of two models touch (:data:`_TOUCH_M`) at
his heights, or a ramp, road or retaining wall of his joins two of them.
Fences, flat sheets and loose small items join nothing; they ride with what
carries them.  An unclear join binds.  A group keeps his relative heights and
takes one shift (``constraints/authored_ground``).  A BRIDGE A TAXIWAY RUNS OVER
that he fixes at a height of its own, or that stands by its ends (4), is none of
it: its own two ends hold it, with what rides on it alone (owner 2026-12-18T06:28Z
(O1), RULINGS 2026-12-19a; :func:`_gather`); any other belongs to what it stands on.

HIS HEIGHT of a model the pack places over the ground (an ``OBJECT`` or
``OBJECT_AGL`` row) is (1) his own ground at its origin, else (2) that of the
models it was drawn with, else (3) over the level he states near it that lies
over our survey as his ground there does, or (4), for a taxiway bridge that
would leave its ends off the ground, where they meet it (:class:`_Heights`).  With none of
these (nothing of his within :data:`_REACH_M`) the model stays on our ground
and is bound to nothing; the log says how many (:attr:`Ground.unknown`).
MEASURED, by hiding the height of the models 15 m or larger that he fixes on
the ground, each alone: within 0.1 m and 0.5 m for 138 and 150 of 165 at KPHX,
42 and 43 of 44 at KMRY, 111 and 115 of 126 at KDFW; with half of each airport
hidden at once 130 and 145, 42 and 43, 109 and 113.

Geometry only: no name, no airport (RULINGS 05e).
"""
from __future__ import annotations

import dataclasses as _dc
import math
import os
import time
import typing as _t

import numpy as np
import shapely
from scipy import ndimage
from scipy.spatial import cKDTree

from ..geom.authored_ground import NEAR_M, STEP_M, Bend, Ground, Placed, Tie
from ..geom.place_matrix import PlacedXY, anchor_at, place, turn_of
from ..geom.rotated_rect import rotated_rectangle
from ..geom.union_find import find_root
from ..law.tables import storey_m
from ..model import clocks as _clocks
from ..model.placement import KIND_MSL, KIND_ON_GROUND
from . import authored_ground as _authored
from . import outline_nodes as _on
from . import underside_grid as _undersides
from .contact import _point_tri_dist2_rows
from .dsf_rows import placement_rows
from .file_readings import file_shas
from .line_object import is_line_shaped
from .obj8 import parse_obj8, solid_components, stand_in
from .obj8_split import has_motion
from .outline_walls import is_wall
from .pool import SharedArrays, WorkPool, attach
from .stage_cache import value_digest
from .underside_grid import _UP, CELL_M, SMALL_M, _spread
from .wall_class import WallComponent

__all__ = ["derived", "reads", "grouped", "on_our_pads"]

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
#: a loose item in the air stands on a part this near under or over its foot (m)
_FOOT_M = 0.3
#: triangle pairs tried at a time: a look, then the rest
_LOOK, _REST = 1_000, 20_000
#: the grid a low model's plan is read on (m)
_CELL_M = 2.0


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
    i, j = shapely.STRtree(shapely.box(bl[:, 0] - e, bl[:, 1] - e, bh[:, 0] + e, bh[:, 1] + e)
                           ).query(shapely.box(*al[:, :2].T, *ah[:, :2].T))
    ok = (al[i, 2] <= bh[j, 2] + room) & (bl[j, 2] <= ah[i, 2] + room)
    i, j = ia[i[ok]], ib[j[ok]]
    p = np.random.default_rng(0).permutation(len(i))[:most]
    return i[p], j[p]


def _touch(a: np.ndarray, b: np.ndarray) -> "tuple[float, tuple] | None":
    """``(size, a place)`` of the contact of two placed models: the pairs of
    triangles that meet, as the first look that finds one counts them."""
    i, j = _pairs(a, b, _TOUCH_M)
    k = 0
    while k < len(i):
        n = _LOOK if k == 0 else _REST
        hit, at = _near_triangles(a[i[k:k + n]], b[j[k:k + n]])
        if hit.any():
            p = at[hit]
            mid = p[np.argmin(((p - p.mean(0)) ** 2).sum(1))]
            return float(hit.mean() * len(i)), tuple(map(float, mid))
        k += n
    return None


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

def _read(law, path: str) -> "tuple | None":
    """A file's solid parts drawn over the terrain and seen from near by:
    ``(corners (n, 3, 3), triangles per part, class, line-shaped, moving)``."""
    try:
        if stand_in(path):
            return None
        g = parse_obj8(path, at_rest=True)
    except (OSError, ValueError, IndexError):
        return None
    parts, rules = solid_components(g), _on._rules(law)
    if not parts:
        return None
    tris = [c.tris[~g.under_terrain[c.idx]] if len(g.under_terrain) else c.tris for c in parts]
    kind = _on._classes(g, parts, rules)
    line = np.array([is_line_shaped(g, c, rules.line) for c in parts])
    n = np.array([len(t) for t in tris])
    on = n > 0
    moving = np.full(int(on.sum()), has_motion(path))
    return (g.vertices[np.concatenate(tris)].astype(np.float32), n[on], kind[on], line[on],
            moving) if on.any() else None


class _Pack:
    """Every model of the pack once (``tri``: all their triangles; ``cut``:
    the first of each part) and every placement of them."""

    def __init__(self, ground: Ground, root: str, texts: _t.Mapping[str, str], to_xy, law,
                 workers: "int | None") -> None:
        self.rows: list[tuple] = []             # (dsf, rows, file names, lat, lon, xy)
        self.at: list[np.ndarray] = []          # east, north, and the two plan axes
        # (the same in the metres he drew in: X-Plane lays a model out on its own
        # sphere, 0.4 % off them, and two he joined part at their far ends.
        # MEASURED KPHX: a pier 0.11 m off the end of its corridor)
        self.drawn_at: list[np.ndarray] = []
        level, kind = [], []
        by: dict[tuple, int] = {}
        for dsf in sorted(ground.objects):
            lines = texts.get(dsf, "").splitlines()
            defs = [s.split(None, 1)[1].strip() for s in lines if s.startswith("OBJECT_DEF ")]
            for r, _l, t in placement_rows(lines):
                name = defs[int(t[1])]
                if not name.lower().endswith(".obj"):
                    continue
                n = by.setdefault((dsf, *t[0:1], *t[2:]), len(self.rows))
                if n == len(self.rows):
                    lat, lon = float(t[3]), float(t[2])
                    xy = anchor_at(to_xy, lat, lon)
                    flat = t[0] == KIND_ON_GROUND
                    self.rows.append((dsf, [], [], lat, lon, tuple(map(float, xy))))
                    for into, by_it in ((self.at, xy),
                                        (self.drawn_at, PlacedXY(xy, turn=turn_of(xy)))):
                        e, nn = place(by_it, float(t[4 if flat else 5]), np.array([0.0, 1.0, 0.0]),
                                      np.array([0.0, 0.0, 1.0]))
                        into.append(np.r_[e[0], nn[0], e[1:] - e[0], nn[1:] - nn[0]])
                    level.append(0.0 if flat else float(t[4]))
                    kind.append(t[0] == KIND_MSL)
                self.rows[n][1].append(r)
                self.rows[n][2].append(name)
        self.over, self.fixed = np.array(level, float), np.array(kind, bool)
        self.xy = np.array([a[:2] for a in self.at], float).reshape(-1, 2)
        files = sorted({f for _d, _r, fs, *_ in self.rows for f in fs})
        with WorkPool(_law, (law,), workers=workers) as pool:
            got = pool.map(_read, [os.path.join(root, *f.split("/")) for f in files], law,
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
        self.size = np.hypot(*(box[:, 1] - box[:, 0])[:, [0, 2]].T)
        # (what the pack stands over the ground, up to a truck's or a lamp's
        # size, is loose at any height.  MEASURED KDFW: 1,836 fence panels,
        # posts and trucks, their rows beside a hall carried up to 4 m under;
        # and a model of many items is as large as the largest: a line of cars)
        stood = ~self.fixed & (np.abs(self.over + self.foot) < _FOOT_M)
        item: dict[tuple, tuple] = {}
        for (_d, _r, fs, *_), p in zip(self.rows, self.parts, strict=True):
            if tuple(fs) not in item:
                item[tuple(fs)] = _largest(lo[p], hi[p]) if len(p) else (np.nan, np.nan)
        wide, tall = np.array([item[tuple(r[2])] for r in self.rows], float).reshape(-1, 2).T
        self.loose = (wide < _LOOSE_M) & (tall < _LOOSE_H_M) | stood & (wide < _MATCH_M)

    def tris(self, k: int, parts: np.ndarray, z: float = 0.0, *, drawn: bool = False
             ) -> np.ndarray:
        return _placed({"tri": self.tri, "cut": self.cut},
                       (self.drawn_at if drawn else self.at)[k], parts, z)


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


def _open(spec, isles: _Isles) -> dict:
    """A worker's state: every model's triangles, and his kept ground."""
    return {**attach(spec), "own": isles.own, "under": isles.under}


def _placed(g: _t.Mapping[str, np.ndarray], at: np.ndarray, parts: np.ndarray, z: float
            ) -> np.ndarray:
    """The triangles of ``parts`` placed: east, north, up."""
    cut = g["cut"]
    v = np.concatenate([g["tri"][cut[p]:cut[p + 1]] for p in parts]).astype(float)
    x, y, w = v[:, :, 0], v[:, :, 1], v[:, :, 2]
    return np.stack([at[0] + at[2] * x + at[3] * w, at[1] + at[4] * x + at[5] * w, y + z], -1)


def _touch_task(g, task):
    (a, pa, za, da), (b, pb, zb, db) = task
    return _touch(_placed(g, a, pa, za), _placed(g, b, pb, zb)) or _touch(
        _placed(g, da, pa, za), _placed(g, db, pb, zb))


def _votes_task(g, task):
    (a, pa, za, _da), (b, pb, zb, _db) = task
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
        def boxes(**how) -> np.ndarray:
            box = [np.zeros((0, 6))]
            for k in of:
                t, p = pack.tris(k, pack.parts[k], z[k], **how), pack.parts[k]
                first = np.r_[0, np.cumsum(pack.cut[p + 1] - pack.cut[p])[:-1]]
                box.append(np.c_[np.minimum.reduceat(t.min(1), first),
                                 np.maximum.reduceat(t.max(1), first)])
            return np.concatenate(box)
        self.box = b = boxes()
        #: ... and in the metres he drew them in (:attr:`_Pack.drawn_at`)
        self.drawn_box = boxes(drawn=True)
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
        o = self.drawn_box[i]
        b = np.c_[np.minimum(b[:, :3], o[:, :3]), np.maximum(b[:, 3:], o[:, 3:])]
        tree = shapely.STRtree(shapely.box(b[:, 0] - e, b[:, 1] - e, b[:, 3] + e, b[:, 4] + e))
        p, q = tree.query(tree.geometries)
        ok = (self.owner[i[p]] < self.owner[i[q]]) & (b[p, 2] <= b[q, 5] + room) & (
            b[q, 2] <= b[p, 5] + room)
        p, q = i[p[ok]], i[q[ok]]
        key = self.owner[p].astype(np.int64) * (1 << 32) + self.owner[q]
        order = np.argsort(key, kind="stable")
        cuts = np.flatnonzero(np.diff(key[order])) + 1
        return {(int(self.owner[p[k[0]]]), int(self.owner[q[k[0]]])): (
            np.unique(self.part[p[k]]), np.unique(self.part[q[k]]))
            for k in np.split(order, cuts) if len(k)}


#: a line-shaped part lower than this is a fence (m)
_FENCE_H_M = 6.0


def _ask(pool: WorkPool, pack: _Pack, fn, pairs: _t.Mapping, z: np.ndarray, what: str) -> dict:
    """``fn`` of every pair of models of ``pairs`` (their parts), at ``z``: each
    placement where X-Plane draws it and as he did."""
    keys = list(pairs)
    tasks = [tuple((pack.at[k], p, float(z[k]), pack.drawn_at[k])
                   for k, p in zip(key, pairs[key], strict=True))
             for key in keys]
    size = np.diff(pack.cut)
    got = pool.map(fn, tasks, {"tri": pack.tri, "cut": pack.cut}, what=what, unit="pairs",
                   weights=[float(size[p].sum() + size[q].sum()) for p, q in pairs.values()],
                   chunk=max(1, len(tasks) // 2000))
    return {k: g for k, g in zip(keys, got, strict=True) if g is not None}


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
    over from side to side (``ends`` of :func:`grouped`) further off the ground
    there than the survey leaves open (:data:`_COARSE_M`), the deck meets the
    ground at its ends: what he states near a bridge may be the floor of the
    cut it spans (MEASURED KDFW: 8.7 m too high over two taxiways).  Not where it
    comes down on his ground at his level: that ground and the bridge are one, and
    the ends are ours to meet (MEASURED KPHX: a bridge whose road is his pad's level
    to the centimetre was lifted 2.8 m off it, its deck off the terminal's).

    (5) HIS GROUND AT A ROAD'S END: of the heights he states, the best that sets the
    deck of a road's bridge (``roads``) on the ground he drew under its ends
    (:data:`_COARSE_M`), where he drew one (MEASURED KPHX 33.436261,-111.991638: a
    road bridge 3 m over the pad it ends on, for the walls beside it)."""

    def __init__(self, pack: _Pack, drawn: Ground, dem, votes: _t.Mapping, z, here,
                 kept: _t.Callable, ends: _t.Callable, roads: _t.Callable,
                 lone: _t.Iterable[int]) -> None:
        self.pack, self.votes, self.z, self.here = pack, votes, z.copy(), here
        self.over = np.where(pack.fixed, 0.0, pack.over)
        self.kept, self.ends, self.roads = kept, ends, roads
        self.survey = lambda q: np.asarray(dem.z_many(*np.asarray(q, float).reshape(-1, 2).T),
                                           float)
        self.meet = {q: _bins(v[0]) / max(v[1], 1) for q, v in votes.items()}
        self.beside: dict[int, list[int]] = {}
        for a, b in votes:
            self.beside.setdefault(a, []).append(b)
            self.beside.setdefault(b, []).append(a)
        self.off = np.linspace(-_OFF_M, _OFF_M, 101)
        self.said, self.his = self._stated(drawn), drawn.height
        # (one that meets none, most of it over his ground, is of that ground:
        # MEASURED KPHX 33.436280,-111.997980, a ramp's walls placed 0.2 m off it)
        for k in lone:
            t = pack.tris(k, pack.parts[k])
            flat = np.abs(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])[:, 2])
            if 2.0 * flat[np.isfinite(self.his(t.mean(1)[:, :2]))].sum() > flat.sum():
                self.beside.setdefault(k, [])

    def _feet(self, k: int) -> np.ndarray:
        """Where a model stands (its corners near its own zero, 200 at most)."""
        v = self.pack.tris(k, self.pack.parts[k]).reshape(-1, 3)
        low = np.abs(v[:, 2]) < 0.5
        q = 2.0 * np.unique(np.round(0.5 * v[low if low.any() else slice(None), :2]), axis=0)
        return q[np.random.default_rng(0).permutation(len(q))[:200]]

    def _stated(self, drawn: Ground) -> np.ndarray:
        """Row by row a height he states: east, north, height, our survey's
        least and most round there, how much it says of his ground."""
        pack, on = self.pack, drawn.height(self.pack.xy)
        turn = np.arange(8) * np.pi / 4
        ring = _FOOT_ROUND_M * np.r_[[(0.0, 0.0)], np.c_[np.cos(turn), np.sin(turn)],
                                     0.5 * np.c_[np.cos(turn), np.sin(turn)]]
        rows = []
        for k in np.flatnonzero(pack.fixed & ~pack.loose & (np.abs(pack.foot) < _FOOT_M)):
            q = self._feet(k)
            s = self.survey((q[:, None] + ring).reshape(-1, 2))
            rows.append((*pack.foot_xy[k], pack.over[k] + pack.foot[k], s.min(), s.max(),
                         0.1 if np.isfinite(on[k]) else 1.0))
        for s in drawn.ground():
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

    def found(self) -> tuple[np.ndarray, dict[int, str], list, list]:
        """``(z, how, fits, loops)``: ``how`` a model came by its height,
        ``fits`` the pairs drawn as one that say so, ``loops`` those whose
        heights he states otherwise."""
        lost = sorted(k for k in self.beside if np.isnan(self.z[k]))
        one, own = list(range(len(self.z))), {k: float(self.z[k]) for k in self.beside}
        fits, loops = [], []
        for a, b in self._drawn():
            p, q = find_root(one, a), find_root(one, b)
            d = own[q] - own[p]
            if p == q or abs(d) > STEP_M:
                loops += [(a, b, round(d, 3))] if p != q else []
                continue
            one[find_root(one, a)] = find_root(one, b)
            own[find_root(one, a)] = own[q] if np.isnan(own[p]) else own[p]
            fits.append((a, b))
        sets: dict[int, list[int]] = {}
        for k in lost:
            sets.setdefault(find_root(one, k), []).append(k)
        how = {}
        for r, of in sets.items():
            if np.isfinite(own[r]):
                self.z[of] = own[r]
                how.update(dict.fromkeys(of, "drawn with"))
        rest = [(of, s) for r, of in sets.items() if np.isnan(own[r])
                for s in [self._scores(of)] if s is not None]
        rest = [(of, self._on_his_road(of, s)) for of, s in rest]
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
        return self.z, how, [q for q in fits if q[0] in how or q[1] in how], loops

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
        up = [z for k in of for z in [_met_ends(self.pack, k, self.kept, self.survey, self.ends)]
              if z is not None]
        return round(float(np.median(up)), 3) if up else None

    def _on_his_road(self, of: list[int], s: list) -> list:
        """The one of the heights ``s`` for ``of`` that rule (5) leaves, whatever
        leans on the bridge (all, where it says nothing)."""
        at = [z for k in of for z in [_met_ends(self.pack, k, self.his, lambda q: np.full(
            len(q), np.nan), self.roads)] if z is not None]
        near = [q for q in s if at and abs(q[1] - np.median(at)) <= _COARSE_M]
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


# ── his ground ───────────────────────────────────────────────────────────

class _Isles(_t.NamedTuple):
    """His kept ground (``own``) and the island each piece is on (``of``); per piece
    at the top of a bare step those at its foot (``under``)."""

    own: list
    of: np.ndarray
    under: _t.Mapping[int, set[int]] = {}

    def __len__(self) -> int:
        return int(self.of.max()) + 1 if len(self.of) else 0


def _islands(ground: Ground, law) -> _Isles:
    """The islands of his ground: pieces edge to edge, and what one ramp, road,
    lot, bank or retaining wall of his meets (:meth:`Ground.links`): one shift
    moves both its ends.  Two level pads edge to edge with A BARE STEP between them,
    over ``pad_terrace_floor_m`` all along, are two: a blend width of the file is no
    wall.  MEASURED KPHX 33.43095,-112.03603: four slivers of a sheet he drew over
    50 ha, 2.42 m over the industry lot they touch, stood 2.4 m over the ground on
    the lot's shift."""
    own = [s for s in ground.ground() if s.n not in ground.added]
    one = list(range(len(own)))
    plans = np.array([s.polygon for s in own], object)
    tree = shapely.STRtree(plans)
    at: dict[int, list[int]] = {}
    for i, s in enumerate(own):
        at.setdefault(s.key, []).append(i)
    floor = float(law.tables.emit.terrace.pad_terrace_floor_m)
    under: dict[int, set[int]] = {}
    for i, j in tree.query(plans, "dwithin", distance=NEAR_M).T.tolist():
        if i < j:
            if own[i].cls == own[j].cls == "level pad" and _step(own[i], own[j], NEAR_M) > floor:
                low, up = sorted((i, j), key=lambda k: float(np.mean(own[k].z)))
                under.setdefault(up, set()).add(low)
            else:
                one[find_root(one, i)] = find_root(one, j)
    reach = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m) + NEAR_M
    for link in ground.links(law):
        ends = [link["low"], link.get("shape"), link["high"]]
        for a, b in zip(ends[:-1], ends[1:], strict=True) if link["kind"] != "wall" else (
                (link["low"], link["high"]),):
            for i in at.get(a, ()):
                for j in at.get(b, ()):
                    if plans[i].distance(plans[j]) <= reach and not (
                            i in under.get(j, ()) or j in under.get(i, ())):
                        one[find_root(one, i)] = find_root(one, j)
    root = [find_root(one, i) for i in range(len(own))]
    return _Isles(own, np.unique(root, return_inverse=True)[1].ravel() if own
                  else np.zeros(0, int), under)


def _step(a, b, reach: float) -> float:
    """The least step between two shapes of his where they meet, within ``reach``
    (``inf``: nowhere)."""
    xy = shapely.get_coordinates(a.polygon.exterior.segmentize(_WINDOW_M / 20.0))
    xy = xy[shapely.dwithin(b.polygon, shapely.points(xy), reach)]
    return float(np.abs(a.at(xy) - b.at(xy)).min(initial=np.inf))


def _stands(pool: WorkPool, pack: _Pack, parts: _Parts, z: np.ndarray, isles: _Isles
            ) -> dict[int, dict[int, float]]:
    """Per model the islands a joining part of it stands on -- comes within
    :data:`_STANDS_M` over, or below -- and the plan area of it there.  Of two
    pads with a bare step between them (``isles.under``) a part that stands on
    the lower stands on the upper only where a level face of it lies at that
    level, past the edge: a wall at the foot leans on it."""
    own, isle = isles.own, isles.of
    out: dict[int, dict[int, float]] = {}
    if not own:
        return out
    tree = shapely.STRtree([s.polygon for s in own])
    i = np.flatnonzero(parts.joins)
    b = parts.box[i]
    p, s = tree.query(shapely.box(b[:, 0], b[:, 1], b[:, 3], b[:, 4]), predicate="intersects")
    top = np.array([max(q.z) for q in own])
    ok = b[p, 2] < top[s] + _STANDS_M
    p, s = i[p[ok]], s[ok]
    order = np.argsort(p, kind="stable")
    sets = [q for q in np.split(order, np.flatnonzero(np.diff(p[order])) + 1) if len(q)]
    who = [int(parts.owner[p[q[0]]]) for q in sets]
    size = np.diff(pack.cut)[parts.part]
    got = pool.map(_stand_task, [
        ((pack.at[k], parts.part[p[q[:1]]], float(z[k])), s[q]) for k, q in zip(
            who, sets, strict=True)], {"tri": pack.tri, "cut": pack.cut, "own": own,
                               "under": isles.under},
        weights=[float(size[p[q[0]]]) * len(q) for q in sets],
        chunk=max(1, len(sets) // 2000), what="authored ground: what stands on it", unit="parts")
    for k, on in zip(who, got, strict=True):
        for n, m2 in on:
            on_it = out.setdefault(k, {})
            on_it[int(isle[n])] = on_it.get(int(isle[n]), 0.0) + m2
    return out


def _stand_task(g, task) -> list[tuple[int, float]]:
    """``(shape, m2)`` of his ground one placed part stands on."""
    (at, part, z), shapes = task
    t = _placed(g, at, part, z)
    low, plan, out = t[:, :, 2].min(1), shapely.polygons(t[:, :, :2]), []
    flat = shapely.area(plan) > 1e-3
    for n in shapes:
        q = g["own"][int(n)]
        near = low < max(q.z) + _STANDS_M
        f = near & flat
        shapely.prepare(q.polygon)
        cut = shapely.intersection(plan[f], q.polygon)
        xy, on = shapely.get_coordinates(cut, return_index=True)
        over = [_plane_z(t[f][on], xy) - q.at(xy)] if len(xy) else []
        edge = t[near & ~flat].reshape(-1, 3)
        edge = edge[shapely.dwithin(q.polygon, shapely.points(edge[:, :2]), NEAR_M)]
        over += [edge[:, 2] - q.at(edge[:, :2])] if len(edge) else []
        if over and np.concatenate(over).min() < _STANDS_M:
            out.append((int(n), float(shapely.area(cut).sum()) + 0.01))
    on = {n for n, _m2 in out}
    return [(n, m2) for n, m2 in out if not on & g["under"].get(n, set())
            or _floor_on(t[flat], g["own"][n])]


def _floor_on(t: np.ndarray, pad) -> bool:
    """Does a face of ``t`` lie at the level of ``pad``, farther in than its edge?"""
    cut = shapely.intersection(shapely.polygons(t[:, :, :2]), pad.polygon.buffer(-NEAR_M))
    xy, on = shapely.get_coordinates(cut, return_index=True)
    return bool((np.abs(_plane_z(t[on], xy) - pad.at(xy)) < _LEVEL_M).any())


def _plane_z(t: np.ndarray, xy: np.ndarray) -> np.ndarray:
    """The heights of the planes of the triangles ``t`` at ``xy``, row by row."""
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    return t[:, 0, 2] - ((xy - t[:, 0, :2]) * n[:, :2]).sum(1) / n[:, 2]


# ── a bridge at its ends ─────────────────────────────────────────────────

def _met_ends(pack: _Pack, k: int, kept: _t.Callable, survey: _t.Callable,
              ends: _t.Callable) -> "float | None":
    """The zero at which the deck of the bridge ``k`` meets the ground at its
    ends (``None``: it has none): his that we keep along most of one of them
    (MEASURED KDFW: a pad of his we cut there lay 2.6 m over the taxiway), else
    our survey there.  A start for the shift, which its two ends give it."""
    dsf, rows, _file, _lat, _lon, at = pack.rows[k]
    got = ends(dsf, rows, at, float(pack.size[k]))
    said, ours = [], []
    for _low, xy, z, _ring in got:
        h = kept(xy)
        own = np.isfinite(h).mean() > 0.5
        h = (h if own else survey(xy)) - z
        if np.isfinite(h).any():
            (said if own else ours).append(float(np.nanmedian(h)))
    up = said or ours
    return round(float(np.median(up)), 3) if up else None


# ── the groups ───────────────────────────────────────────────────────────

def grouped(ground: Ground, drawn: Ground, root: str, texts: _t.Mapping[str, str], to_xy, dem,
            law, *, ends: _t.Callable = lambda *_model: (),
            roads: _t.Callable = lambda *_model: (),
            workers: "int | None" = None) -> tuple[Ground, tuple[str, ...]]:
    """``(ground, log lines)``: ``ground`` (cut to his objects) with every
    shape and row numbered by its GROUP (module doc), the models and the links
    that make them (:attr:`Ground.placed`, :attr:`Ground.ties`), the rows that
    were placed over the ground and move with a group now
    (:attr:`DsfRows.joined`) and those of unknown height.  ``drawn``: his
    ground before the cut, whose heights his models were placed on.  ``ends``:
    the ends of a model's decks that a taxiway crosses (``airport/
    authored_ground.deck_ends``); ``roads``: that a road does (``road_ends``), a
    witness of its height alone."""
    t0 = time.perf_counter()
    pack = _Pack(ground, root, texts, to_xy, law, workers)
    t1 = time.perf_counter()
    his, kept = drawn.height, ground.height
    n = len(pack.rows)

    def survey(q) -> np.ndarray:
        return np.asarray(dem.z_many(*np.asarray(q, float).reshape(-1, 2).T), float)
    at_his = his(pack.xy)
    known = pack.fixed | np.isfinite(at_his)
    z = np.where(pack.fixed, pack.over, at_his + pack.over)
    # (an unknown one is read as if his ground nearest to it lay under it)
    here = np.where(known, z, _nearest(drawn, pack.xy, ~known) + pack.over)
    solid = np.array([len(p) > 0 for p in pack.parts], bool)
    ask = solid & np.isfinite(here) & (known | (pack.size >= _MATCH_M))
    parts = _Parts(pack, np.flatnonzero(ask), here, his, law)
    big = parts.joins & (pack.size[parts.owner] >= _MATCH_M)
    isles = _islands(ground, law)
    shared = SharedArrays({"tri": pack.tri, "cut": pack.cut})
    with shared, WorkPool(_open, (shared.spec, isles), workers=workers) as pool:
        votes = _ask(pool, pack, _votes_task, {
            k: v for k, v in parts.near(big, np.inf).items() if not known[list(k)].all()},
            here, "authored ground: heights")
        asked = np.unique([k for q in votes for k in q]).astype(int)
        z, how, fits, loops = _Heights(pack, drawn, dem, votes, np.where(known, z, np.nan),
                                       here, kept, ends, roads, np.unique(
                                           parts.owner[big & ~known[parts.owner]])).found()
        found = np.isfinite(z)
        if how:
            parts = _Parts(pack, np.flatnonzero(solid & found), np.where(found, z, 0.0), his, law)
        # a loose one, a fence or a sheet alone: it joins nothing and rides
        stands = np.zeros(n, bool)
        stands[parts.owner[parts.joins]] = True
        spans = {int(k) for k in np.flatnonzero(found & solid & (pack.size >= _MATCH_M))
                 for d, r, _f, _lat, _lon, at in [pack.rows[k]]
                 # (one he placed over the ground, at his height: that carries it)
                 if (pack.fixed[k] or how.get(int(k)) == "its ends") and ends(
                     d, r, at, float(pack.size[k]))}
        stands[sorted(spans)] = True
        of, on = parts.owner, found[parts.owner]
        met = _ask(pool, pack, _touch_task, parts.near(on & parts.joins, _TOUCH_M), z,
                   "authored ground: contacts")
        rider = on & (parts.joins | pack.fixed[of] & ~stands[of] | stands[of])
        rides = _ask(pool, pack, _touch_task, {
            k: v for k, v in parts.near(rider, _TOUCH_M).items()
            if any(pack.fixed[q] and not stands[q] for q in k)}, z, "authored ground: riders")
        feet = _stands(pool, pack, parts, z, isles)
    ties = [Tie(a, b, "touch", v[1][:2], v[1][2], v[0]) for (a, b), v in met.items()]
    ties += [Tie(a, b, "fit", v[4], float(z[a]), float(v[3])) for a, b in fits
             for v in [votes[(a, b)]] if (a, b) not in met]
    over = z + pack.foot - his(pack.foot_xy)
    ours = z + pack.foot - np.asarray(dem.z_many(*pack.foot_xy.T), float) if n else over
    stood = np.where(np.isfinite(over), over, ours) < _STANDS_M
    # (he shaped none under the foot: what he placed the model over the ground
    # at; one that meets our ground at its ends stands on ours)
    over = np.where(np.isfinite(over) | pack.fixed, over, np.where(
        [how.get(k) == "its ends" for k in range(n)], ours, pack.foot + pack.over))
    group, ties, between = _gather(pack, parts, z, stood, stands, isles, feet, ties, rides, spans,
                                   survey, law)
    group, apart = _one_level(ground, drawn, isles, group, survey, law)
    ground, ties = _numbered(ground, pack, z, how, over, isles, group, ties, rides, stands)
    walls = _stood_walls(pack, ground.placed, law.tables.structures.outline_groups)
    lying, stiff = _lying(pack, ground, drawn, stands,
                          float(law.tables.structures.deck.shear_max_grade), walls, between,
                          isles)
    ground = _dc.replace(ground, lying=lying, stood=tuple(walls.values()), unknown=tuple(
        Placed(d, tuple(r), os.path.basename(f[0]), lat, lon, xy, round(float(here[k]), 3),
               float(pack.foot[k]), float(pack.size[k]), tuple(map(float, pack.foot_xy[k])),
               float("nan"), False, float(pack.over[k]), "unknown", -1)
        for k in sorted(asked[np.isnan(z[asked])], key=lambda k: -pack.size[k])
        for d, r, f, lat, lon, xy in [pack.rows[k]]))
    return ground, _said(ground, len(isles), feet, loops, pack, stiff, spans, apart,
                         (t1 - t0, time.perf_counter() - t1))


def _nearest(drawn: Ground, xy: np.ndarray, which: np.ndarray) -> np.ndarray:
    """The height of his ground at its point nearest to each of ``xy`` (nan:
    not ``which``, or he shaped none)."""
    out, own = np.full(len(xy), np.nan), drawn.ground()
    k = np.flatnonzero(which)
    if len(k) and own:
        at, plans = shapely.points(xy[k]), np.array([s.polygon for s in own], object)
        near = shapely.STRtree(plans).nearest(at)
        edge = shapely.get_coordinates(shapely.shortest_line(at, plans[near]))[1::2]
        for s in np.unique(near):
            out[k[near == s]] = own[int(s)].at(edge[near == s])
    return out


# ── the links that bend ──────────────────────────────────────────────────

def _stood_walls(pack: _Pack, placed: _t.Sequence[Placed], og) -> dict[int, WallComponent]:
    """The models of ``placed``, by their number there, that are one straight
    standing wall (``outline_walls.is_wall``, its thickness the whole model's)."""
    at = {(d, tuple(r)): k for k, (d, r, *_rest) in enumerate(pack.rows)}
    out = {}
    for n, p in enumerate(placed):
        k = at[(p.dsf, p.rows)]
        if not len(pack.parts[k]) or p.size < float(og.wall_min_len_m):
            continue
        t = pack.tris(k, pack.parts[k])
        box = rotated_rectangle(shapely.multipoints(t.reshape(-1, 3)[:, :2]))
        if box.geom_type != "Polygon":          # (a sheet: no thickness)
            box = box.buffer(NEAR_M, cap_style="flat")
        q = shapely.get_coordinates(box)[:4]
        if np.hypot(*(q[1] - q[0])) > np.hypot(*(q[2] - q[1])):
            q = np.roll(q, 1, axis=0)
        thick = float(np.hypot(*(q[1] - q[0])))
        if is_wall(t[:, :, :2].reshape(-1, 6), float(t[:, :, 2].min()), float(t[:, :, 2].max()),
                   og, np.inf, thick):
            lo, hi = float(t[:, :, 2].min()), float(t[:, :, 2].max())
            out[n] = WallComponent((shapely.Polygon(q),), hi - lo, p.name, 0, top_y=hi,
                                   seat_z=p.z)
    return out


def _points(t: np.ndarray) -> np.ndarray:
    """Points over the triangles ``t`` no further apart than half a cell."""
    return _CELL_M * _spread(t[:, :, [0, 2, 1]] / _CELL_M, _UP)[:, [0, 2, 1]]


def _closed(on: np.ndarray) -> np.ndarray:
    """The cells ``on``, gaps of a few cells between them filled."""
    return ndimage.binary_closing(np.pad(on, 2), np.ones((3, 3)), iterations=2)[2:-2, 2:-2]


def _grid(every: np.ndarray) -> tuple[np.ndarray, np.ndarray, _t.Callable]:
    """``(corner, plan, of)``: the grid over the points ``every``, no cell of it
    set, and the cells of points."""
    corner = np.floor(every.min(axis=0) / _CELL_M) * _CELL_M
    plan = np.zeros(np.floor((every.max(axis=0) - corner) / _CELL_M).astype(int) + 1, bool)

    def of(p: np.ndarray) -> tuple:
        return tuple(np.clip(np.floor((p[:, :2] - corner) / _CELL_M).astype(int), 0,
                             np.array(plan.shape) - 1).T)
    return corner, plan, of


def _lying(pack: _Pack, ground: Ground, drawn: Ground, stands: np.ndarray, cap: float,
           walls: _t.Container[int], between: _t.Mapping[int, _Track], isles: _Isles
           ) -> tuple[tuple[Bend, ...], list[str]]:
    """THE KERBS THAT FOLLOW THE GROUND (owner RULINGS 2026-12-04d, 22e:
    ``Ground.low``): each low model ``SMALL_M`` wide or more as a body of its
    own, with what rides on it and on nothing that stands, his ground as
    ``drawn`` under each cell of it, but a standing wall (``walls``), which
    holds two levels and follows neither (MEASURED KPHX: a trench wall went
    1.6 m up to the taxiway behind it, off the track it touches);
    and the files with moving parts among them, which are
    written as they are and keep the shift of their group.  A track between
    grounds of his (:func:`_between`) is such a body too, held where they hold it."""
    low, out, stiff = set(ground.low), [], []
    row = {(d, r): k for k, (d, rs, *_o) in enumerate(pack.rows) for r in rs}
    at_row = [row[q.dsf, q.rows[0]] for q in ground.placed]
    group = {k: q.group for k, q in zip(at_row, ground.placed, strict=True)}
    ties: dict[int, list[int]] = {}
    for t in ground.ties:
        ties.setdefault(t.a, []).append(t.b)
        ties.setdefault(t.b, []).append(t.a)

    def riders(n: int) -> list[int]:
        """What rides on ``n``, and on that, and on nothing that stands."""
        out: set[int] = set()
        for i in ties.get(n, ()):
            mine, todo = {n, i}, [i]
            while todo:
                more = set(ties[todo.pop()]) - mine
                mine |= more
                todo += more
            out |= mine if not any(stands[at_row[k]] for k in mine - {n}) else set()
        return sorted(out - {n})
    number = {s.n: s.structure for s in ground.shapes}
    group |= {len(pack.rows) + int(i): number[s.n]
              for s, i in zip(isles.own, isles.of, strict=True)}
    for n, q in enumerate(ground.placed):
        k = at_row[n]
        track = between.get(k)
        ends = tuple((x, y, group[i]) for _far, x, y, i in track.ends) if track else ()
        ends = ends if len({i for *_xy, i in ends}) > 1 else ()
        if not ends and (n in walls or q.size < SMALL_M or not low.issuperset(
                (q.dsf, r) for r in q.rows)):
            continue
        if pack.moving[pack.parts[k]].any():
            stiff.append(q.name)
        if not len(pack.parts[k]) or pack.moving[pack.parts[k]].any():
            continue
        on = dict.fromkeys((n, *riders(n), *(
            i for i, r in enumerate(at_row) if ends and r in track.borne)))
        p = _points(pack.tris(k, pack.parts[k]))[:, :2]
        corner, plan, of = _grid(p)
        # (per cell the point of the model nearest the middle of those in it)
        cell = np.ravel_multi_index(of(p), plan.shape)
        ids, at, m = np.unique(cell, return_inverse=True, return_counts=True)
        mid = np.column_stack([np.bincount(at, x) for x in p.T]) / m[:, None]
        first = np.lexsort((np.hypot(*(p - mid[at]).T), at))[np.r_[0, np.cumsum(m)[:-1]]]
        plan.ravel()[ids] = True
        plan = _closed(plan)
        cells = np.argwhere(plan)
        at_xy = corner + (cells + 0.5) * _CELL_M
        his = np.full(len(cells), np.nan)
        i = np.searchsorted(np.ravel_multi_index(tuple(cells.T), plan.shape), ids)
        at_xy[i] = p[first]
        if not ends:
            his[i] = drawn.height(p[first])
        out.append(Bend(q.group, tuple(corner), _CELL_M, cells,
                        np.full(len(cells), cap), tuple(
                            (i, tuple(map(float, pack.at[at_row[i]]))) for i in on),
                        at_xy, his, ends))
    return tuple(out), stiff


def _gather(pack: _Pack, parts: _Parts, z, stood, stands, isles: _Isles, feet, ties, rides,
            spans: _t.Collection[int], survey, law) -> tuple[np.ndarray, list[Tie], dict]:
    """``(groups, ties, tracks between two)``: the group of every model (``-1``:
    none, it stays on our ground), then of every island, and the ``ties`` that hold: the models that
    join, by their ties and the islands they stand on; then what rides -- on what it
    touches most, else on what that
    rides, else on his ground under it.  One that touches nothing and stands
    on ground (``stood``) is a group of its own; one in the air goes with the
    smallest part round its foot, else with his ground nearest to it.  A bridge
    of ``spans`` (both its ends on land, at no height of what lies under it) joins no ground and
    nothing that stands on any: only what it alone carries goes with it.  Nor does a
    track join pieces of his ground (:func:`_between`): it goes with the largest, and
    bends to the others."""
    n, own, isle = len(pack.rows), isles.own, isles.of
    beside = [t for t in ties if t.a in spans or t.b in spans]
    ties = [t for t in ties if not (t.a in spans or t.b in spans)]
    between, one = _between(pack, stood, stands, isles, feet, ties, spans, survey, law)
    ties = [t for t in ties if not (t.a in between or t.b in between)]
    root = [find_root(one, k) for k in range(len(one))]
    firm = {root[k] for k in (*np.flatnonzero(stood & stands).tolist(), *range(n, len(one)))}
    borne: dict[int, list[Tie]] = {}
    for t in beside:
        a, b = (t.a, t.b) if t.a in spans else (t.b, t.a)
        if b not in spans and root[b] not in firm:
            borne.setdefault(root[b], []).append(t)
    for on in borne.values():
        if len({k for t in on for k in (t.a, t.b) if k in spans}) == 1:
            ties += on
            for t in on:
                one[find_root(one, t.a)] = find_root(one, t.b)
    root = np.array([find_root(one, k) for k in range(len(one))], int)
    ties += dict.fromkeys(t for v in between.values() for t in v.ties)
    # a group is one that has ground of his, a fixed model of his, a bridge or
    # a joint
    has = np.zeros(len(root), bool)
    has[root[n:]] = True
    has[root[:n][pack.fixed & stands]] = True
    has[root[sorted(spans)]] = True
    has[root[[k for t in ties for k in (t.a, t.b)]]] = True
    out = np.where(has[root], root, -1)
    out[:n][~stands] = -1
    # (what stands on his ground goes with that, of two levels there the nearest;
    # what rides: the largest contact first, and what rides on a rider after)
    k = np.flatnonzero(pack.fixed & ~stands)
    left = set(k.tolist())
    if len(k) and len(own):
        at = np.c_[pack.foot_xy[k], (z + pack.foot)[k]]
        p, s = shapely.STRtree([q.polygon for q in own]).query(
            shapely.points(at[:, :2]), "dwithin", distance=NEAR_M)
        off = np.abs([at[i, 2] - own[j].at(at[i:i + 1, :2])[0] for i, j in zip(p, s, strict=True)])
        for q in np.argsort(-off, kind="stable"):
            if off[q] < _STANDS_M:
                out[k[p[q]]] = root[n + isle[s[q]]]
                left.discard(int(k[p[q]]))
    order = sorted(((v[0], a, b) for (a, b), v in rides.items()), reverse=True)
    while (hit := next(((a, b) if a in left else (b, a) for _s, a, b in order
                        if (a in left and out[b] >= 0) or (b in left and out[a] >= 0)), None)):
        out[hit[0]] = out[hit[1]]
        left.discard(hit[0])
    k = np.array(sorted(left), int)
    if len(k) and len(own):
        p, s = shapely.STRtree([q.polygon for q in own]).query(
            shapely.points(pack.xy[k]), "dwithin", distance=NEAR_M)
        for i, j in zip(p[::-1], s[::-1], strict=True):
            out[k[i]] = root[n + isle[j]]
    lost = pack.fixed & (out[:n] < 0)
    k = np.flatnonzero(lost & ~stood)
    has = np.flatnonzero(out[parts.owner] >= 0)
    b = parts.box[has]
    if len(k) and len(has):
        foot = np.c_[pack.foot_xy[k], (z + pack.foot)[k]]
        p, q = shapely.STRtree(shapely.box(*b[:, :2].T, *b[:, 3:5].T)).query(
            shapely.points(foot[:, :2]), predicate="intersects")
        on = (b[q, 2] <= foot[p, 2] + _FOOT_M) & (b[q, 5] >= foot[p, 2] - _FOOT_M)
        p, q = p[on], q[on]
        big = (b[q, 3] - b[q, 0]) * (b[q, 4] - b[q, 1])
        for i in np.argsort(-big, kind="stable"):               # (the smallest comes last)
            out[k[p[i]]] = out[parts.owner[has[q[i]]]]
    k = k[out[k] < 0]
    if len(k) and len(own):
        out[k] = root[n + isle[shapely.STRtree([q.polygon for q in own]).nearest(
            shapely.points(pack.foot_xy[k]))]]
    alone = np.flatnonzero(pack.fixed & (out[:n] < 0))
    out[alone] = alone
    return out, ties, between


class _Track(_t.NamedTuple):
    """A long model that may bend (:func:`_long`), then a track between grounds of his
    (:func:`_between`).  ``ends``: ``(how far along the way, east, north, node)`` of what
    holds it, a node a model or the models + an island; ``past`` where and what it
    passes; ``borne`` what it alone carries; ``ties`` those that hold it."""

    ends: list[tuple[float, float, float, int]]
    past: list[tuple[int, tuple[float, float]]]
    borne: tuple[int, ...]
    ties: tuple[Tie, ...]
    #: the node it goes with
    to: int = -1


def _long(pack: _Pack, stood, stands: np.ndarray, isles: _Isles, feet, ties: _t.Sequence[Tie],
          joined: _t.Callable, long: set[int]) -> dict[int, _Track]:
    """Of the models ``long`` each that touches two models besides what it alone
    carries, and every place where one may hold it: the first and the last of it on
    each ground it stands on (more than a cell of it; an island with a cut in it holds
    none, it runs through), and what it touches and does not pass."""
    n, one, out = len(pack.rows), joined(long), {}
    at: dict[int, list[tuple[int, Tie]]] = {}
    by: dict[int, set[int]] = {}
    for t in ties:
        for k, q in ((t.a, t.b), (t.b, t.a)):
            if k in long:
                at.setdefault(k, []).append((q, t))
                by.setdefault(find_root(one, q), set()).add(k)
    firm = {find_root(one, k) for k in (*np.flatnonzero(stood & stands).tolist(),
                                        *range(n, len(one)))}
    through = {int(i) for s, i in zip(isles.own, isles.of, strict=True) if s.cls == "cut"}
    for k, met in sorted(at.items()):
        borne = {q for q, _t in met if q not in long and find_root(one, q) not in firm
                 and len(by[find_root(one, q)]) == 1}
        two = [(q, t) for q, t in met if q not in borne]
        if len(two) != 2:
            continue
        past = [(q, t.xy) for q, t in two if _passes(pack, k, t)]
        a, b = (np.array(t.xy) for _q, t in two)
        p = _points(pack.tris(k, pack.parts[k]))[:, :2]
        ends = [(float((t.xy - a) @ (b - a)), *t.xy, q) for q, t in two if (q, t.xy) not in past]
        for i, m2 in feet.get(k, {}).items():
            plan = shapely.union_all([s.polygon for s, j in zip(isles.own, isles.of, strict=True)
                                      if i == j and m2 > _CELL_M ** 2 and i not in through])
            near = p[shapely.dwithin(plan, shapely.points(p), NEAR_M)]
            if len(near):
                far = (near - a) @ (b - a)
                ends += [(float(far[m]), *map(float, near[m]), n + i)
                         for m in (np.argmin(far), np.argmax(far))]
        out[k] = _Track(sorted(ends), past, tuple(sorted(borne)),
                        tuple(t for q, t in met if (q, t.xy) not in past))
    return out


def _between(pack: _Pack, stood, stands: np.ndarray, isles: _Isles, feet,
             ties: _t.Sequence[Tie], spans: _t.Collection[int], survey, law
             ) -> tuple[dict[int, _Track], list[int]]:
    """``(tracks, one)``: THE TRACKS BETWEEN GROUNDS OF HIS (docs/SEATING-CONTRACT.md:
    rail never joins two into one, and tilts between them), and what else is one by
    its ties and the islands it stands on (union-find, the models and then the
    islands).  A track is a model so long that a storey is no more than a rail's
    grade (``rail_ramp_grade``) that touches two models (:func:`_long`).  WHAT HOLDS
    IT is each ground it STANDS ON; what it touches at an end only where it stands on
    none, or a storey or more off the next it stands on; what it passes, never.
    Those less than ``shell_rim_ground_m`` apart over the survey (:func:`_off_survey`)
    are one.  An island nothing else stands on, whose edge lies a storey and more
    unevenly over the survey, has no level of its own: a trench floor between its
    walls goes with the next along the way.  Where all that holds it, and what it
    passes, are one, it is no track and joins them.  MEASURED KPHX: 1 km of track put
    the west station up 1.8 m with the terminals (33.43518, -112.01294); the next one
    held the station 0.8 m under its ground and the rail bed 0.7 m over it
    (33.43143, -112.03764); the one through the cut under the freeway, both 6 m over
    the ground at the freeway's level."""
    n, tb = len(pack.rows), law.tables.structures
    least = storey_m(law) / float(tb.tunnel.rail_ramp_grade)
    level = float(tb.tunnel.object.shell_rim_ground_m)

    def joined(but: _t.Container[int]) -> list[int]:
        """All but the models ``but`` by their ties and what they stand on."""
        one = list(range(n + len(isles)))
        for a, b in [(t.a, t.b) for t in ties if t.a not in but and t.b not in but] + [
                (k, n + i) for k, on in feet.items() if k not in but and k not in spans
                for i in on]:
            one[find_root(one, a)] = find_root(one, b)
        return one

    def lies(q: int) -> float:
        """How far the survey lies over the ground ``q`` is one with."""
        return math.nan if q in bare else off.get(find_root(one, q), (math.nan,))[0]

    def nearest(ends, e):
        return min(ends, key=lambda f: abs(f[0] - e[0]))[3]

    def node(q: int, xy) -> int:
        """What ``q`` is on at ``xy``: a track, what holds it nearest to that."""
        near = [e for e in held.get(q, ()) if e[3] >= n]
        return min(near, key=lambda e: math.dist(e[1:3], xy))[3] if near else q
    track = _long(pack, stood, stands, isles, feet, ties, joined, {
        k for k in np.flatnonzero(stands & (pack.size > least)).tolist()
        if k not in spans and not pack.moving[pack.parts[k]].any()})
    while True:
        one = joined(track)
        of = [find_root(one, n + int(i)) for i in isles.of]
        off = _off_survey(isles.own, of, survey)
        used = {find_root(one, k) for k in np.flatnonzero(stands).tolist() if k not in track}
        on: dict[int, set[int]] = {}
        for i, g in zip(isles.of.tolist(), of, strict=True):
            on.setdefault(g, set()).add(n + i)
        bare = {q for g, v in on.items() for q in v
                if len(v) == 1 and g not in used and off[g][1] >= storey_m(law)}
        held, same = {}, {}
        for k, v in track.items():
            stood_at = [e for e in v.ends if e[3] >= n]
            sure = [e for e in stood_at if e[3] not in bare]
            same[k] = [(e[3], nearest(sure, e)) for e in stood_at if e[3] in bare and sure]
            held[k] = [(*e[:3], dict(same[k]).get(e[3], e[3])) for e in stood_at]
        stood_on = held
        held = {k: sorted(stood_on[k] + [
            e for e in [(*e[:3], node(e[3], e[1:3])) for e in v.ends if e[3] < n]
            if not stood_on[k] or abs(lies(e[3]) - lies(nearest(stood_on[k], e))) >= storey_m(law)
            ]) for k, v in track.items()}
        lie = {k: {q: lies(q) for q in (*(e[3] for e in held[k]), *(
            node(q, xy) for q, xy in v.past)) if math.isfinite(lies(q))}
            for k, v in track.items()}
        keep = {k: v for k, v in track.items()
                if len(lie[k]) > 1 and np.ptp([*lie[k].values()]) >= level}
        if len(keep) == len(track):
            break
        track = keep
    for k in track:
        its = {e[3] for e in held[k]} & set(lie[k])
        for a, b in same[k] + [(a, b) for a in its for b in its
                               if abs(lie[k][a] - lie[k][b]) < level]:
            one[find_root(one, a)] = find_root(one, b)
    m2 = dict.fromkeys(range(len(one)), 0.0)
    for s, i in zip(isles.own, isles.of, strict=True):
        m2[find_root(one, n + int(i))] += s.polygon.area
    track = {k: v._replace(ends=held[k], to=max(
        (e[3] for e in held[k]), key=lambda q: m2[find_root(one, q)]))
        for k, v in track.items() if held[k]}
    for k, v in track.items():
        for q in (v.to, *v.borne):
            one[find_root(one, k)] = find_root(one, q)
    return track, one


def _passes(pack: _Pack, k: int, tie: Tie) -> bool:
    """Does the model ``k`` go on both ways past what it touches at ``tie``: is it in
    two without its own width there, each part longer than that is?"""
    p = _points(pack.tris(k, pack.parts[k]))[:, :2]
    corner, plan, of = _grid(p)
    plan[of(p)] = True
    plan = _closed(plan)
    cells = np.argwhere(plan)
    # (the middle of its widths along the way: a building may stand at its end)
    wide = _CELL_M * float(np.median(plan.sum(axis=int(np.argmin(plan.shape)))))
    rest = np.zeros_like(plan)
    rest[tuple(cells[np.hypot(*(corner + (cells + 0.5) * _CELL_M - tie.xy).T) > wide].T)] = True
    parts = ndimage.find_objects(ndimage.label(rest, np.ones((3, 3)))[0])
    return sum(_CELL_M * max(s.stop - s.start for s in q) > wide for q in parts) > 1


def _off_survey(shapes, of, survey) -> dict[int, tuple[float, float]]:
    """Per structure (``of``: each shape's) how far the survey lies over the edge of
    its ground, and how unevenly (nine tenths of it over one).  A ramp is read at the
    end of it that is nearer the survey: the other is at a level over it or in a cut
    (KPHX's Terminal 4, its garage ramp)."""
    d: dict[int, list] = {g: [np.zeros(0)] for g in np.unique(list(of)).tolist()}
    for s, g in zip(shapes, of, strict=True):
        if s.cls != "cut":
            q = shapely.get_coordinates(s.polygon.exterior.segmentize(_WINDOW_M))
            z = s.at(q)
            off = survey(q) - z
            if s.cls == "ramp":
                quarter = np.ptp(z) / 4.0
                off = min((off[z <= z.min() + quarter], off[z >= z.max() - quarter]),
                          key=lambda v: abs(float(np.median(v))))
            d[g].append(off)
    out = {}
    for g, v in d.items():
        all_ = np.concatenate(v)
        met = all_[np.isfinite(all_)]
        lo, mid, hi = np.percentile(met, (10, 50, 90)) if met.size else (math.nan,) * 3
        out[g] = float(mid), float(hi - lo)
    return out


def _one_level(ground: Ground, drawn: Ground, isles: _Isles, group: np.ndarray, survey, law
               ) -> tuple[np.ndarray, list]:
    """``(groups, kept apart)``: ``group`` (:func:`_gather`) with those made one
    whose pieces are ONE LEVEL of his: cut out of one sheet he drew level, that
    sheet alone between them, no wall of his across, and so near that two levels
    could not meet there within an apron's grade.  MEASURED KPHX 33.425725,-112.024572:
    0.5 m between two pads 1.6 m apart.  Of a sheet a storey or more off the survey
    every group keeps its own (``(m, place)``): the sheet is no level of what stands
    on it (owner RULINGS 2026-12-23g; KPHX's west, 50 ha 6 to 8 m over the ground)."""
    own = isles.own
    if not own:
        return group, []
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    thick = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    plans = np.array([s.polygon for s in own], object)
    walls = shapely.STRtree([*(s.line for s in drawn.of("wall")), *(
        o for o in drawn.outlines or () if 2.0 * o.area <= thick * o.length)])
    sheet = {k: shapely.union_all([s.polygon for s in v]).buffer(NEAR_M)
             for k, v in drawn.drawn().items()}
    of = group[len(group) - len(isles):][isles.of]
    off = _off_survey(own, of.tolist(), survey)
    ids = {g: n for n, g in enumerate(off)}
    one, names = list(range(len(ids))), list(ids)
    near = []
    for i, j in shapely.STRtree(plans).query(plans, "dwithin", distance=level / float(
            law.tables.common.roles["apron"].longitudinal)).T.tolist():
        a, b = own[i], own[j]
        if of[i] == of[j] or i > j or a.key != b.key or np.ptp([*a.z, *b.z]) > level:
            continue
        way = shapely.shortest_line(plans[i], plans[j])
        if not sheet[a.key].covers(way) or len(walls.query(way, predicate="intersects")):
            continue
        near.append((a.key, of[i], of[j], way.interpolate(0.5, normalized=True)))
    apart = {}
    for k in {k for k, *_pair in near}:
        lie = float(np.median([off[g][0] for g in {g for q, *two, _at in near if q == k
                                                for g in two}]))
        if not abs(lie) < storey_m(law):
            apart[k] = (abs(lie), next(at for q, _a, _b, at in near if q == k))
    for k, a, b, _at in near:
        if k not in apart:
            one[find_root(one, ids[a])] = find_root(one, ids[b])
    return np.array([names[find_root(one, ids[g])] if g in ids else g for g in group.tolist()],
                    int), sorted(apart.values(), key=lambda q: -q[0])


def _numbered(ground: Ground, pack: _Pack, z, how, over, isles: _Isles, group, ties, rides, stands
              ) -> tuple[Ground, list]:
    """``ground`` with the groups numbered, the one with the most of his
    ground first."""
    n, own, isle = len(pack.rows), isles.own, isles.of
    area: dict[int, float] = {int(g): 0.0 for g in group[n:]}
    for s, i in zip(own, isle, strict=True):
        area[int(group[n + i])] += s.polygon.area
    models = np.unique(group[:n][group[:n] >= 0], return_counts=True)
    count = dict(zip(models[0].tolist(), models[1].tolist(), strict=True))
    ids = {g: k for k, g in enumerate(sorted(
        set(area) | set(count), key=lambda g: (-area.get(g, 0.0), -count.get(g, 0), g)))}
    piece = {s.n: ids[int(group[n + i])] for s, i in zip(own, isle, strict=True)}
    tree, at = shapely.STRtree([s.polygon for s in own]), [piece[s.n] for s in own]
    # (a line or a deck of the file: with the ground it is drawn at)
    shapes = tuple(_dc.replace(s, structure=piece.get(s.n, at[int(tree.nearest(shapely.LineString(
        s.pts) if len(s.pts) > 1 else shapely.Point(s.pts[0])))] if own else 0))
        for s in ground.shapes)
    index, placed = {}, []
    for k in np.flatnonzero(group[:n] >= 0).tolist():
        dsf, rows, names, lat, lon, xy = pack.rows[k]
        index[k] = len(placed)
        placed.append(Placed(dsf, tuple(rows), os.path.basename(names[0]), lat, lon, xy,
                             round(float(z[k]), 3),
                             float(np.nan_to_num(pack.foot[k])), float(np.nan_to_num(pack.size[k])),
                             tuple(map(float, pack.foot_xy[k])), float(over[k]),
                             bool(pack.fixed[k]), 0.0 if pack.fixed[k] else float(pack.over[k]),
                             "fixed" if pack.fixed[k] else
                             how.get(k, "his ground"), ids[int(group[k])]))
    ties = [t for t in ties if t.a in index and t.b in index] + [
        Tie(a, b, "ride", v[1][:2], v[1][2], v[0]) for (a, b), v in rides.items()
        if a in index and b in index and group[a] == group[b]
        and not (stands[a] and stands[b])]
    ties = [t._replace(a=index[t.a], b=index[t.b]) for t in ties]
    return _dc.replace(ground, shapes=shapes, objects=_rows_of(ground, placed),
                       placed=tuple(placed), ties=tuple(ties)), ties


def on_our_pads(ground: Ground, dem, law) -> Ground:
    """``ground`` with what stands on a pad of ours (:attr:`Ground.added`, made
    after the groups) in the pad's structure: a model whose lowest corner is within
    :data:`_STANDS_M` of it, his ground that meets its edge at one height (read on
    a grid that closes two cells), the two no storey apart over the survey: where he
    drew all level that one height says nothing (:func:`_one_level`).
    MEASURED KPHX: a terminal's pad rose 1.8 m under a control tower and past
    the foot of a ramp that kept their own."""
    pads = [s for s in ground.ground() if s.n in ground.added and s.structure >= 0]
    if not pads:
        return ground
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    reach = NEAR_M + 2.0 * CELL_M
    tree = shapely.STRtree([s.polygon for s in pads])
    land, pairs = [s for s in ground.ground() if s.structure >= 0], []
    off = _off_survey(land, [s.structure for s in land],
                      lambda q: np.asarray(dem.z_many(*q.T), float))
    at = np.array([p.foot_xy for p in ground.placed], float).reshape(-1, 2)
    for i, j in tree.query(shapely.points(at), "intersects").T.tolist():
        p, s = ground.placed[i], pads[j]
        if p.group >= 0 and abs(p.z + p.foot - float(s.at(at[i])[0])) < _STANDS_M:
            pairs.append((p.group, s.structure))
    for s in land:
        for j in () if s.n in ground.added else tree.query(s.polygon, "dwithin", distance=reach):
            q = pads[j]
            if not abs(off[s.structure][0] - off[q.structure][0]) < storey_m(law):
                continue
            if _step(s, q, reach) < level:
                pairs.append((s.structure, q.structure))
    one = list(range(1 + max(max(q) for q in pairs))) if pairs else []
    for a, b in pairs:
        a, b = sorted((find_root(one, a), find_root(one, b)))
        one[b] = a                      # (the one with the most of his ground)
    to = {k: find_root(one, k) for k in range(len(one))}
    placed = tuple(p._replace(group=to.get(p.group, p.group)) for p in ground.placed)
    return _dc.replace(
        ground, placed=placed, objects=_rows_of(ground, placed),
        shapes=tuple(_dc.replace(s, structure=to.get(s.structure, s.structure))
                     for s in ground.shapes),
        lying=tuple(_dc.replace(b, structure=to.get(b.structure, b.structure), ends=tuple(
            (x, y, to.get(k, k)) for x, y, k in b.ends)) for b in ground.lying))


def _rows_of(ground: Ground, placed: _t.Iterable[Placed]) -> dict:
    """His rows per DSF by the group of the model each is of (:class:`DsfRows`)."""
    objects = {}
    for name, d in ground.objects.items():
        row = {r: p.group for p in placed if p.dsf == name for r in p.rows if p.fixed}
        runs: dict[int, list] = {}
        for a, b in sorted(q for v in d.fixed.values() for q in v):
            for r in range(a, b + 1):
                g = row.get(r, 0)
                if runs.get(g) and runs[g][-1][1] == r - 1:
                    runs[g][-1][1] = r
                else:
                    runs.setdefault(g, []).append([r, r])
        over: dict[int, list] = {}
        for p in placed:
            if p.dsf == name and not p.fixed:
                over.setdefault(p.group, []).extend((r, p.z) for r in p.rows)
        objects[name] = _dc.replace(d, fixed={g: tuple(map(tuple, v)) for g, v in runs.items()},
                                    joined={g: tuple(sorted(v)) for g, v in over.items()})
    return objects


def _said(ground: Ground, isles: int, feet, loops, pack: _Pack, stiff,
          spans, apart, took) -> tuple[str, ...]:
    """The log lines of :func:`grouped`."""
    kinds: dict[str, int] = {}
    for t in ground.ties:
        kinds[t.kind] = kinds.get(t.kind, 0) + 1
    how: dict[str, int] = {}
    for p in ground.placed:
        how[p.how] = how.get(p.how, 0) + 1
    land = {s.structure for s in ground.ground()}
    alone = {p.group for p in ground.placed} - land
    return (f"his ground is {isles} island(s) in {len(land)} group(s) that nothing of his joins, "
            f"{len(alone)} group(s) of models with no ground of his; {len(ground.placed)} model(s) "
            f"in a group (" + ", ".join(f"{m} {k}" for k, m in sorted(how.items()))
            + f"), {sum(len(v) > 1 for v in feet.values())} on two islands or more; "
            f"{kinds.get('touch', 0)} pair(s) touch, {kinds.get('fit', 0)} by their fit alone, "
            f"{kinds.get('ride', 0)} loose one(s) ride ({took[0]:.1f} s read, "
            f"{took[1]:.1f} s links)",
            *((f"{len(ground.lying)} low model(s) {SMALL_M:.0f} m wide or more follow the ground "
               "under them",) if ground.lying else ()),
            *((f"authored_bridge_on_its_own: {len(spans)} taxiway bridge(s) stand by their own "
               "ends: " + "; ".join(f"{pack.rows[k][2][0]} at {pack.rows[k][3]:.6f},"
                                    f"{pack.rows[k][4]:.6f}" for k in sorted(spans)),)
              if spans else ()),
            *((f"authored_sheet_apart: {len(apart)} level sheet(s) of his lie a storey or more "
               "off the survey, and each group on one keeps a level of its own: " + "; ".join(
                   f"{m:.1f} m near {q.name} {q.lat:.6f},{q.lon:.6f}" for m, at in apart[:20]
                   for q in [min(ground.placed, key=lambda q, at=at: at.distance(
                       shapely.Point(q.xy)))]),) if apart and ground.placed else ()),
            *((f"authored_link_stiff: {len(stiff)} low model(s) with moving parts cannot be bent "
               f"and stand as one: {stiff[:8]}",) if stiff else ()),
            *(f"authored_height_disputed: {pack.rows[a][2][0]} and {pack.rows[b][2][0]} at "
              f"{pack.rows[a][3]:.6f},{pack.rows[a][4]:.6f}: drawn with models that differ by "
              f"{d:+.2f} m, the larger contact taken" for a, b, d in loops),
            *((f"{len(ground.unknown)} model(s) near others stand on our ground alone, as "
               f"nothing of his within {_REACH_M:.0f} m says how high: " + "; ".join(
                   f"{p.name} {p.size:.0f} m at {p.lat:.6f},{p.lon:.6f}"
                   for p in ground.unknown[:40]),) if ground.unknown else ()))


# ── the whole derivation ─────────────────────────────────────────────────

def _objects(texts: _t.Mapping[str, str]) -> list[str]:
    """Every file the DSF dumps ``texts`` place, once."""
    return sorted({ln.split(None, 1)[1].strip() for text in texts.values()
                   for ln in text.splitlines() if ln.startswith("OBJECT_DEF ")})


def reads(ground: Ground, root: str, texts: _t.Mapping[str, str], frame, osm_ways,
          ways: _t.Sequence) -> dict[str, str]:
    """What :func:`derived` is a function of beside the law and the survey (its
    record's witnesses): ``{name: digest}`` of the file's ground as read, the
    frame, the pristine DSF dumps, the CONTENT of every model they place (a file
    that is gone is one too), the mapped ways and the taxi lines."""
    files = _objects(texts)
    shas = file_shas([os.path.join(root, *f.split("/")) for f in files])
    return {"ground": value_digest(ground), "frame": repr(frame),
            "dsfs": value_digest(sorted(texts.items())),
            "models": value_digest(list(zip(files, shas, strict=True))),
            "ways": value_digest(tuple(osm_ways)), "taxi": value_digest(tuple(ways))}


def derived(icao: str, ground: Ground, root: str, texts: _t.Mapping[str, str], to_xy, dem,
            osm_ways, ways: _t.Sequence, law) -> tuple[Ground, tuple[str, ...]]:
    """``(ground, log lines)``: the pack's authored ``ground`` as read made the one
    the build takes: what each of his shapes is, as he drew it (owner RULINGS
    2026-12-22b), his ground at his standing objects (2026-12-21d), what of it
    moves together (:func:`grouped`), and a pad of ours under the models he
    shaped no ground for, with what our ground stays under there (2026-12-21c).
    A function of :func:`reads`, the law and the survey ``dem`` alone, so a
    build keeps it (``airport/stage_cache``)."""
    pad, ob = law.tables.structures.building_pad, law.tables.structures.tunnel.object
    laps = _clocks.Laps(announce=f"{icao} authored ground")
    laps.section("what his shapes are")
    models = _authored.Models(ground, root, texts, to_xy)
    roads = _authored.road_ends(models, osm_ways, law)
    drawn, over = _authored.stood_on(_authored.outlined(
        _authored.named(ground, dem, osm_ways, law), models), models, dem, ways, law)
    ground, held = _authored.at_standing_objects(
        drawn, float(pad.author_object_pad_m), float(ob.wall_sample_m),
        float(pad.author_furniture_m), _authored.outline_rises(drawn, models), osm_ways,
        float(ob.wall_face_max_thickness_m))
    ground = _authored.walled(ground, drawn, dem, law)
    said = [over, held, _authored.shapes_line(ground, law)]
    if ground.outlines is not None:
        # what of it belongs together moves together (2026-12-22b to 22f)
        laps.section("what belongs together")
        ground, linked = grouped(ground, drawn, root, texts, to_xy, dem, law,
                                 ends=_authored.deck_ends(models, ways, law), roads=roads)
        said += linked
        laps.section("undersides")
        areas = _undersides.undersides_of(root, texts, ground, to_xy,
                                          float(pad.author_object_pad_m))
        laps.section("pads and bridges")
        ground = _authored.bridged(on_our_pads(
            _undersides.with_pads(ground, areas, dem), dem, law), models, ways, law,
            _authored.landed(roads, drawn, dem, law))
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
    laps.close()
    print(f"[authored-ground] {icao}: derived in {sum(laps.laps.values()):.1f} s: {laps.line()}")
    return ground, tuple(filter(None, said))

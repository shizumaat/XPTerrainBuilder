"""WHAT OF A PACK'S AUTHORED GROUND AND MODELS BELONGS TOGETHER (owner RULINGS
2026-12-22b to 22f: "no connection opened, stepped or bent"): the one place
that finds models touching in three dimensions.

A GROUP is the islands of his kept ground, united wherever one placed model
stands on two of them, solid parts of two models touch (:data:`_TOUCH_M`) at
his heights, or a ramp, road or retaining wall of his joins two of them.
Fences, flat sheets and loose small items join nothing; they ride with what
carries them.  An unclear join binds.  A group keeps his relative heights and
takes one shift (``constraints/authored_ground``).

A LONG LINK BENDS (22e: "elevated roads and enclosed walkways can bend, joined
at both ends"; :func:`_caps`, :func:`_bent`): a wall, or a model long and thin
on supports, joins no two groups into one.  The links that touch each other are
one body (``geom/authored_ground.Bend``), held where a group touches it and as
steep between as its kind allows; two groups with no way between them to bend
in stay one, as he built them, and the log counts them.

HIS HEIGHT of a model the pack places over the ground (an ``OBJECT`` or
``OBJECT_AGL`` row) is (1) his own ground at its origin, else (2) that of the
models it was drawn with, else (3) over the level he states near it that lies
over our survey as his ground there does (:class:`_Heights`).  With none of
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
import os
import time
import typing as _t

import numpy as np
import shapely
from scipy import ndimage
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

from ..geom.authored_ground import NEAR_M, STEP_M, Bend, Ground, Placed, StoodWall, Tie
from ..geom.place_matrix import anchor_at, place
from ..geom.rotated_rect import rectangle_axes
from ..law.tables import storey_m
from ..model.placement import KIND_MSL, KIND_ON_GROUND
from . import outline_nodes as _on
from .contact import _point_tri_dist2_rows, _UnionFind
from .dsf_rows import placement_rows
from .line_object import is_line_shaped
from .obj8 import parse_obj8, solid_components, stand_in
from .obj8_split import has_motion
from .outline_walls import is_wall
from .pool import SharedArrays, WorkPool, attach
from .underside_grid import _UP, SMALL_M, _spread

__all__ = ["grouped"]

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
#: the grid a link's plan is read on (m), the share of it a storey up from which
#: it stands on supports, and two groups that may move this little apart are one
_CELL_M, _ON_SUPPORTS, _APART_M = 2.0, 0.5, 0.2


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
                    e, nn = place(xy, float(t[4 if flat else 5]), np.array([0.0, 1.0, 0.0]),
                                  np.array([0.0, 0.0, 1.0]))
                    self.rows.append((dsf, [], [], lat, lon, tuple(map(float, xy))))
                    self.at.append(np.r_[e[0], nn[0], e[1:] - e[0], nn[1:] - nn[0]])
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

    def tris(self, k: int, parts: np.ndarray, z: float = 0.0) -> np.ndarray:
        return _placed({"tri": self.tri, "cut": self.cut}, self.at[k], parts, z)


def _largest(lo: np.ndarray, hi: np.ndarray) -> tuple[float, float]:
    """``(across, high)`` of the largest thing among a model's parts (their
    boxes): parts that touch are one thing."""
    e = 0.5 * _TOUCH_M
    i, j = shapely.STRtree(shapely.box(lo[:, 0] - e, lo[:, 2] - e, hi[:, 0] + e, hi[:, 2] + e)
                           ).query(shapely.box(lo[:, 0], lo[:, 2], hi[:, 0], hi[:, 2]))
    ok = (i < j) & (lo[i, 1] <= hi[j, 1] + e) & (lo[j, 1] <= hi[i, 1] + e)
    one = _UnionFind(len(lo))
    for a, b in zip(i[ok].tolist(), j[ok].tolist(), strict=True):
        one.union(a, b)
    of = np.unique([one.find(k) for k in range(len(lo))], return_inverse=True)[1].ravel()
    low, top = np.full((of.max() + 1, 3), np.inf), np.full((of.max() + 1, 3), -np.inf)
    np.minimum.at(low, of, lo)
    np.maximum.at(top, of, hi)
    d = top - low
    return float(np.hypot(d[:, 0], d[:, 2]).max()), float(d[:, 1].max())


def _law(law):
    return law


def _open(spec, own) -> dict:
    """A worker's state: every model's triangles, and his kept ground."""
    return {**attach(spec), "own": own}


def _placed(g: _t.Mapping[str, np.ndarray], at: np.ndarray, parts: np.ndarray, z: float
            ) -> np.ndarray:
    """The triangles of ``parts`` placed: east, north, up."""
    cut = g["cut"]
    v = np.concatenate([g["tri"][cut[p]:cut[p + 1]] for p in parts]).astype(float)
    x, y, w = v[:, :, 0], v[:, :, 1], v[:, :, 2]
    return np.stack([at[0] + at[2] * x + at[3] * w, at[1] + at[4] * x + at[5] * w, y + z], -1)


def _touch_task(g, task):
    (a, pa, za), (b, pb, zb) = task
    return _touch(_placed(g, a, pa, za), _placed(g, b, pb, zb))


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
        box = [np.zeros((0, 6))]
        for k in of:
            t, p = pack.tris(k, pack.parts[k], z[k]), pack.parts[k]
            first = np.r_[0, np.cumsum(pack.cut[p + 1] - pack.cut[p])[:-1]]
            box.append(np.c_[np.minimum.reduceat(t.min(1), first),
                             np.maximum.reduceat(t.max(1), first)])
        self.box = b = np.concatenate(box)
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
        within :data:`_TOUCH_M` in plan and ``room`` in height."""
        i = np.flatnonzero(mine)
        b, e = self.box[i], 0.5 * _TOUCH_M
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
    """``fn`` of every pair of models of ``pairs`` (their parts), at ``z``."""
    keys = list(pairs)
    tasks = [tuple((pack.at[k], p, float(z[k])) for k, p in zip(key, pairs[key], strict=True))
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
    one most of them state and that lets its faces meet its neighbours'."""

    def __init__(self, pack: _Pack, drawn: Ground, dem, votes: _t.Mapping, z, here) -> None:
        self.pack, self.votes, self.z, self.here = pack, votes, z.copy(), here
        self.over = np.where(pack.fixed, 0.0, pack.over)
        self.survey = lambda q: np.asarray(dem.z_many(*np.asarray(q, float).reshape(-1, 2).T),
                                           float)
        self.meet = {q: _bins(v[0]) / max(v[1], 1) for q, v in votes.items()}
        self.beside: dict[int, list[int]] = {}
        for a, b in votes:
            self.beside.setdefault(a, []).append(b)
            self.beside.setdefault(b, []).append(a)
        self.off = np.linspace(-_OFF_M, _OFF_M, 101)
        self.said = self._stated(drawn)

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
        one, own = _UnionFind(len(self.z)), {k: float(self.z[k]) for k in self.beside}
        fits, loops = [], []
        for a, b in self._drawn():
            p, q = one.find(a), one.find(b)
            d = own[q] - own[p]
            if p == q or abs(d) > STEP_M:
                loops += [(a, b, round(d, 3))] if p != q else []
                continue
            one.union(a, b)
            own[one.find(a)] = own[q] if np.isnan(own[p]) else own[p]
            fits.append((a, b))
        sets: dict[int, list[int]] = {}
        for k in lost:
            sets.setdefault(one.find(k), []).append(k)
        how = {}
        for r, of in sets.items():
            if np.isfinite(own[r]):
                self.z[of] = own[r]
                how.update(dict.fromkeys(of, "drawn with"))
        rest = [(of, s) for r, of in sets.items() if np.isnan(own[r])
                for s in [self._scores(of)] if s is not None]
        for of, s in rest:
            self.z[of] = max(s)[1]
            how.update(dict.fromkeys(of, "his level"))
        # (a neighbour's height moves the choice: over the chain, till it rests)
        for _turn in range(4):
            was = self.z.copy()
            for of, s in sorted(rest, key=lambda q: -len(q[0])):
                # (among those the survey leaves open)
                self.z[of] = max((v + _JOINT * self._meets(of, h), h) for v, h in s
                                 if v > max(s)[0] - _COARSE_M)[1]
            if np.array_equal(was, self.z, equal_nan=True):
                break
        return self.z, how, [q for q in fits if q[0] in how or q[1] in how], loops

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
    """His kept ground (``own``) and the island each piece is on (``of``).  A
    ramp or road strip less steep than it may be is an island of its own that
    bends: ``slack``, per piece what more it may rise (m per m); ``beside``,
    the pairs of pieces (one of a ramp first) that meet; ``ends``, per end of
    one that meets our ground alone ``(where, piece)``: it goes with that, an
    island too, after the rest."""

    own: list
    of: np.ndarray
    slack: dict[int, float]
    beside: tuple[tuple[int, int], ...]
    ends: tuple[tuple[np.ndarray, int], ...]

    @property
    def ground(self) -> int:
        """How many islands of ground there are."""
        return int(self.of.max()) + 1 if len(self.of) else 0

    def __len__(self) -> int:
        return self.ground + len(self.ends)

    def pairs(self) -> list[tuple[int, int]]:
        """The islands that meet at a ramp."""
        return sorted({(int(self.of[i]), int(self.of[j])) for i, j in self.beside} | {
            (int(self.of[i]), self.ground + e) for e, (_s, i) in enumerate(self.ends)})


def _islands(ground: Ground, law) -> _Isles:
    """The islands of his ground: pieces edge to edge, and what one ramp, road,
    lot, bank or retaining wall of his meets (:meth:`Ground.links`): one shift
    moves both its ends, but where a ramp can bend."""
    own = [s for s in ground.ground() if s.n not in ground.added]
    one = _UnionFind(len(own))
    plans = np.array([s.polygon for s in own], object)
    tree = shapely.STRtree(plans)
    at: dict[int, list[int]] = {}
    for i, s in enumerate(own):
        at.setdefault(s.key, []).append(i)
    links = ground.links(law)
    slack: dict[int, float] = {}
    beside = set()

    def meet(i: int, j: int) -> None:
        if (i in slack) == (j in slack):
            one.union(i, j)
        else:
            beside.add((i, j) if i in slack else (j, i))
    for i, j in tree.query(plans, "dwithin", distance=NEAR_M).T:
        meet(int(i), int(j))
    reach = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m) + NEAR_M
    for link in links:
        ends = [link["low"], link.get("shape"), link["high"]]
        for a, b in zip(ends[:-1], ends[1:], strict=True) if link["kind"] != "wall" else (
                (link["low"], link["high"]),):
            for i in at.get(a, ()):
                for j in at.get(b, ()):
                    if plans[i].distance(plans[j]) <= reach:
                        meet(i, j)
    root = [one.find(i) for i in range(len(own))]
    out = []
    for k in links:
        for i in at.get(k["shape"], ()) if k["kind"] != "wall" else ():
            p = _plan_points(own[i]) if i in slack and None in (k["low"], k["high"]) else ()
            for side, end in ((1.0, "low"), (-1.0, "high")) if len(p) else ():
                z = side * p[:, 2]
                q = p[z < z.min() + _CELL_M * k["grade"], :2]
                near = tree.query(shapely.multipoints(q), "dwithin", distance=NEAR_M)
                if k[end] is None and len(near) == 1:
                    out.append((q, i))
    return _Isles(own, np.unique(root, return_inverse=True)[1].ravel() if own
                  else np.zeros(0, int), slack, tuple(sorted(beside)), tuple(out))


def _stands(pool: WorkPool, pack: _Pack, parts: _Parts, z: np.ndarray, own: _t.Sequence,
            isle: np.ndarray) -> dict[int, dict[int, float]]:
    """Per model the islands a joining part of it stands on -- comes within
    :data:`_STANDS_M` over, or below -- and the plan area of it there."""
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
            who, sets, strict=True)], {"tri": pack.tri, "cut": pack.cut, "own": own},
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
    return out


def _plane_z(t: np.ndarray, xy: np.ndarray) -> np.ndarray:
    """The heights of the planes of the triangles ``t`` at ``xy``, row by row."""
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    return t[:, 0, 2] - ((xy - t[:, 0, :2]) * n[:, :2]).sum(1) / n[:, 2]


# ── the groups ───────────────────────────────────────────────────────────

def grouped(ground: Ground, drawn: Ground, root: str, texts: _t.Mapping[str, str], to_xy, dem,
            law, *, workers: "int | None" = None) -> tuple[Ground, tuple[str, ...]]:
    """``(ground, log lines)``: ``ground`` (cut to his objects) with every
    shape and row numbered by its GROUP (module doc), the models and the links
    that make them (:attr:`Ground.placed`, :attr:`Ground.ties`), the rows that
    were placed over the ground and move with a group now
    (:attr:`DsfRows.joined`) and those of unknown height.  ``drawn``: his
    ground before the cut, whose heights his models were placed on."""
    t0 = time.perf_counter()
    pack = _Pack(ground, root, texts, to_xy, law, workers)
    t1 = time.perf_counter()
    his = drawn.height
    n = len(pack.rows)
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
    own, isle = isles.own, isles.of
    shared = SharedArrays({"tri": pack.tri, "cut": pack.cut})
    with shared, WorkPool(_open, (shared.spec, own), workers=workers) as pool:
        votes = _ask(pool, pack, _votes_task, {
            k: v for k, v in parts.near(big, np.inf).items() if not known[list(k)].all()},
            here, "authored ground: heights")
        asked = np.unique([k for q in votes for k in q]).astype(int)
        z, how, fits, loops = _Heights(pack, drawn, dem, votes, np.where(known, z, np.nan),
                                       here).found()
        found = np.isfinite(z)
        if how:
            parts = _Parts(pack, np.flatnonzero(solid & found), np.where(found, z, 0.0), his, law)
        # a loose one, a fence or a sheet alone: it joins nothing and rides
        stands = np.zeros(n, bool)
        stands[parts.owner[parts.joins]] = True
        of, on = parts.owner, found[parts.owner]
        met = _ask(pool, pack, _touch_task, parts.near(on & parts.joins, _TOUCH_M), z,
                   "authored ground: contacts")
        rider = on & (parts.joins | pack.fixed[of] & ~stands[of] | stands[of])
        rides = _ask(pool, pack, _touch_task, {
            k: v for k, v in parts.near(rider, _TOUCH_M).items()
            if any(pack.fixed[q] and not stands[q] for q in k)}, z, "authored ground: riders")
        feet = _stands(pool, pack, parts, z, own, isle)
    ties = [Tie(a, b, "touch", v[1][:2], v[1][2], v[0]) for (a, b), v in met.items()]
    ties += [Tie(a, b, "fit", v[4], float(z[a]), float(v[3])) for a, b in fits
             for v in [votes[(a, b)]] if (a, b) not in met]
    over = z + pack.foot - his(pack.foot_xy)
    stood = np.where(np.isfinite(over), over, z + pack.foot - np.asarray(
        dem.z_many(*pack.foot_xy.T), float) if n else 0.0) < _STANDS_M
    # (he shaped none under the foot: what he placed the model over the ground at)
    over = np.where(np.isfinite(over) | pack.fixed, over, pack.foot + pack.over)
    bodies, close = _bent(pack, z, stood, isles, feet, ties, {},
                          float(law.tables.structures.deck.shear_max_grade))
    group = _gather(pack, parts, z, stood, stands, isles, feet, ties, rides, bodies, close)
    ground, ties = _numbered(ground, pack, z, how, over, isles, group, ties, rides, stands,
                             bodies)
    lying, stiff = _lying(pack, ground, drawn, stands,
                          float(law.tables.structures.deck.shear_max_grade))
    ground = _dc.replace(ground, lying=lying, stood=_stood_walls(
        pack, ground.placed, law.tables.structures.outline_groups), unknown=tuple(
        Placed(d, tuple(r), os.path.basename(f[0]), lat, lon, xy, round(float(here[k]), 3),
               float(pack.foot[k]), float(pack.size[k]), tuple(map(float, pack.foot_xy[k])),
               float("nan"), False, float(pack.over[k]), "unknown", -1)
        for k in sorted(asked[np.isnan(z[asked])], key=lambda k: -pack.size[k])
        for d, r, f, lat, lon, xy in [pack.rows[k]]))
    return ground, _said(ground, isles.ground, feet, loops, pack, close, stiff,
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

def _stood_walls(pack: _Pack, placed: _t.Sequence[Placed], og) -> tuple[StoodWall, ...]:
    """The models of ``placed`` that are one straight standing wall
    (``outline_walls.is_wall``, its thickness the whole model's)."""
    at = {(d, tuple(r)): k for k, (d, r, *_rest) in enumerate(pack.rows)}
    out = []
    for p in placed:
        k = at[(p.dsf, p.rows)]
        if not len(pack.parts[k]) or p.size < float(og.wall_min_len_m):
            continue
        t = pack.tris(k, pack.parts[k])
        box = shapely.minimum_rotated_rectangle(shapely.multipoints(t.reshape(-1, 3)[:, :2]))
        if box.geom_type != "Polygon":          # (a sheet: no thickness)
            box = box.buffer(NEAR_M, cap_style="flat")
        q = shapely.get_coordinates(box)[:4]
        if np.hypot(*(q[1] - q[0])) > np.hypot(*(q[2] - q[1])):
            q = np.roll(q, 1, axis=0)
        thick = float(np.hypot(*(q[1] - q[0])))
        if is_wall(t[:, :, :2].reshape(-1, 6), float(t[:, :, 2].min()), float(t[:, :, 2].max()),
                   og, np.inf, thick):
            out.append(StoodWall((tuple((0.5 * (q[0] + q[1])).tolist()),
                                  tuple((0.5 * (q[2] + q[3])).tolist())), thick, p.group))
    return tuple(out)


class _Body(_t.NamedTuple):
    """Links and ramps that touch each other and what they alone carry
    (``models``: islands after the models), as the :class:`Bend` they make, each
    cell ``held`` by a model or an island that is no part of it."""

    models: tuple[int, ...]
    bend: Bend


def _caps(pack: _Pack, ties: _t.Sequence, law) -> dict[int, float]:
    """The models that are LINKS and how steep each may be bent: a wall (no
    wider than one may be), and one on supports (half its plan a storey over
    its zero), ``connector_thin_ratio`` times as long as wide along its own
    way.  A file with moving parts is written as it is: it bends nowhere."""
    st = law.tables.structures
    thick = float(st.tunnel.object.wall_face_max_thickness_m) + NEAR_M
    ratio, storey = float(st.placement.connector_thin_ratio), storey_m(law)
    out = {}
    for k in sorted({k for t in ties for k in (t.a, t.b)}):
        if pack.moving[pack.parts[k]].any():
            continue
        t = pack.tris(k, pack.parts[k])
        hull = shapely.convex_hull(shapely.multipoints(t.reshape(-1, 3)[:, :2]))
        _axis, long, wide = rectangle_axes(hull) if hull.area > 0.0 else (None, hull.length, 0.0)
        if wide <= thick:
            out[k] = float(st.deck.shear_max_grade)
            continue
        if long < ratio * _CELL_M:
            continue
        p = _points(t)
        i = np.floor(p[:, :2] / _CELL_M).astype(int)
        i -= i.min(axis=0)
        low = np.full(i.max(axis=0) + 1, np.inf)
        np.minimum.at(low, tuple(i.T), p[:, 2])
        on = np.isfinite(low)
        if (low[on] > storey).mean() < _ON_SUPPORTS:
            continue
        g = Bend(-1, (0.0, 0.0), _CELL_M, np.argwhere(_closed(on)), np.zeros(0), np.ones(
            int(_closed(on).sum())))._graph
        far = dijkstra(g, directed=False, indices=0)
        far = dijkstra(g, directed=False, indices=int(np.where(np.isfinite(far), far, -1.0
                                                               ).argmax()))
        way = float(far[np.isfinite(far)].max())
        # (the cells its rim crosses hold half as much again: a cell's width)
        if way * way >= ratio * (g.shape[0] * _CELL_M - way) * _CELL_M:
            out[k] = float(st.tunnel.rail_ramp_max_grade)
    return out


def _points(t: np.ndarray) -> np.ndarray:
    """Points over the triangles ``t`` no further apart than half a cell."""
    return _CELL_M * _spread(t[:, :, [0, 2, 1]] / _CELL_M, _UP)[:, [0, 2, 1]]


def _weights(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    """What each corner of the triangle ``t`` counts at the point ``p``, row
    by row; nothing, where ``p`` lies off it."""
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    n = np.cross(b - a, c - a)
    of = np.maximum((n * n).sum(axis=1), 1e-12)
    v = (np.cross(p - a, c - a) * n).sum(axis=1) / of
    w = (np.cross(b - a, p - a) * n).sum(axis=1) / of
    got = np.column_stack([1.0 - v - w, v, w])
    return np.clip(got, 0.0, 1.0) * (got.min(axis=1, keepdims=True) > -0.1)


def _thinned(p: np.ndarray) -> np.ndarray:
    """One of the points ``p`` per half cell."""
    i = np.floor(p / (0.5 * _CELL_M)).astype(np.int64)
    i -= i.min(axis=0)
    a, b, c = i.max(axis=0) + 1
    return p[np.unique(i @ np.array([b * c, c, 1]), return_index=True)[1]]


def _in_box(p: np.ndarray, lo, hi, room: float = 0.0) -> np.ndarray:
    """The points ``p`` within ``room`` of a box (of its plan: two corners)."""
    q = p[:, :len(lo)]
    return p[((q > np.subtract(lo, room)) & (q < np.add(hi, room))).all(axis=1)]


def _closed(on: np.ndarray) -> np.ndarray:
    """The cells ``on``, gaps of a few cells between them filled."""
    return ndimage.binary_closing(np.pad(on, 2), np.ones((3, 3)), iterations=2)[2:-2, 2:-2]


def _bent(pack: _Pack, z, stood, isles: _Isles, feet, ties, caps: _t.Mapping[int, float],
          steep: float) -> tuple[list[_Body], list[tuple]]:
    """``(the bodies that bend, the pairs that cannot part)``: with the links
    ``caps`` and the ramps taken out, what is left joins as :func:`_gather`
    joins it; what of that stands on nothing else is carried by the link it
    touches or stands on (``steep``).  A body between fewer than two groups is
    no link: it joins as before.  Two groups that touch a body at one place,
    or with no way to bend between them, are one: ``(a, b, xy)``, and the rest
    is read again."""
    n = len(pack.rows)
    ramps = {n + int(isles.of[i]) for i in isles.slack}
    one = _UnionFind(n + len(isles))
    for t in ties:
        if t.a not in caps and t.b not in caps:
            one.union(t.a, t.b)
    for k, on in feet.items():
        for i in on if k not in caps else ():
            if n + i not in ramps:
                one.union(k, n + i)
    root = np.array([one.find(k) for k in range(len(one.p))], int)
    on_ramp = [(k, n + i) for k, on in feet.items() for i in on if n + i in ramps]
    firm = (set(root[n:]) - ramps) | set(root[:n][stood]) - set(caps) - {
        int(root[k]) for k, _i in on_ramp} | {
        int(root[k]) for k, on in feet.items() if any(n + i not in ramps for i in on)}
    mine = dict(caps) | dict.fromkeys(ramps, 0.0)
    for a, b in (*((t.a, t.b) for t in ties), *((t.b, t.a) for t in ties),
                 *((i, k) for k, i in on_ramp)):
        if (a in caps or a in ramps) and b not in mine and root[b] not in firm:
            mine.update(dict.fromkeys(np.flatnonzero(root[:n] == root[b]).tolist(), steep))
    same = _UnionFind(n + len(isles))
    for a, b in (*((t.a, t.b) for t in ties), *on_ramp):
        if a in mine and b in mine:
            same.union(a, b)
    sets: dict[int, list[int]] = {}
    for k in sorted(mine):
        sets.setdefault(same.find(k), []).append(k)
    found = [b for ks in sets.values() if (b := _body(
        pack, z, isles, feet, ties, ks, mine, one)) is not None]
    close: list[tuple] = []
    again = True
    while again:
        again, left = False, []
        for models, bend, held in found:
            whose = np.array([-1 if h < 0 else one.find(int(h)) for h in range(-1, len(one.p))])
            for a, b, xy in held:
                if one.find(a) != one.find(b):
                    one.union(a, b)
                    close.append((a, b, xy))
                    again = True
            if again:
                left.append((models, bend, held))
                continue
            now = _dc.replace(bend, held=whose[bend.held + 1])
            for a, b in [(a, b) for a, b, m in now.room() if m < _APART_M]:
                if one.find(a) != one.find(b):
                    one.union(a, b)
                    c = bend.cells[int(np.flatnonzero(now.held == a)[0])]
                    close.append((a, b, tuple(np.add(bend.corner, (c + 0.5) * _CELL_M))))
                    again = True
            if len(now.ends()) > 1:
                left.append((models, bend, held))
        found = left
    return [_Body(tuple(m), b) for m, b, _h in found], close


def _body(pack: _Pack, z, isles: _Isles, feet, ties, models: list[int],
          cap: _t.Mapping[int, float], one: _UnionFind) -> "tuple | None":
    """``(models, bend, pairs held at one cell)`` of one body: its plan, and the
    cells of it that something outside it touches (:func:`_touched`,
    :func:`_stood_on`, :func:`_met`).  ``None``: fewer than two hold it."""
    n, inside = len(pack.rows), set(models)
    met = [(t, *((t.a, t.b) if t.a in inside else (t.b, t.a))) for t in ties
           if (t.a in inside) != (t.b in inside)]
    on = [(k, i) for k, isle in feet.items() for i in isle if (k in inside) != (n + i in inside)]
    beside = [(a, b) for a, b in isles.pairs() if n + a in inside]
    outer = {o for _t, _k, o in met} | {n + b for _a, b in beside} | {
        n + i if k in inside else k for k, i in on}
    if len({one.find(k) for k in outer}) < 2:
        return None
    pts, grade = {}, {}
    for k in models:
        if k < n:
            pts[k], grade[k] = _thinned(_points(pack.tris(k, pack.parts[k], z[k]))), cap[k]
        else:
            pieces = [i for i in isles.slack if isles.of[i] == k - n]
            each = [_plan_points(isles.own[i]) for i in pieces]
            pts[k] = np.concatenate(each)
            grade[k] = np.repeat([isles.slack[i] for i in pieces], [len(p) for p in each])
    holds = [(o, _touched(pack, z, t, k, o, pts[k], cap[k])) for t, k, o in met]
    for k, i in on:
        p = pts[k] if k in inside else _thinned(_points(pack.tris(k, pack.parts[k], z[k])))
        holds.append((n + i if k in inside else k, _stood_on(p, isles, i)))
    holds += [(n + b, _met(isles, a, b, pts[n + a])) for a, b in beside]
    corner, plan, of = _grid(np.concatenate([p[:, :2] for p in pts.values()]))
    most = np.full(plan.shape, np.inf)
    for k, p in pts.items():
        plan[of(p)] = True
        np.minimum.at(most, of(p), grade[k])
    plan = _closed(plan)
    most = most[tuple(ndimage.distance_transform_edt(np.isinf(most), return_distances=False,
                                                     return_indices=True))]
    held, both = np.full(plan.shape, -1), []
    for who, p in holds:
        at = of(p)
        for h in np.unique(held[at]).tolist():
            if h >= 0 and one.find(h) != one.find(who):
                i = int(np.flatnonzero(held[at] == h)[0])
                both.append((h, who, tuple(map(float, p[i, :2]))))
        held[at] = who
    # (between the middles of two cells the move is read off both)
    far, near = ndimage.distance_transform_edt(held < 0, return_indices=True)
    held = np.where(far < 1.5, held[tuple(near)], -1)
    return models, Bend(-1, tuple(corner), _CELL_M, np.argwhere(plan), held[plan], most[plan]
                        ), both


def _grid(every: np.ndarray) -> tuple[np.ndarray, np.ndarray, _t.Callable]:
    """``(corner, plan, of)``: the grid over the points ``every``, no cell of it
    set, and the cells of points."""
    corner = np.floor(every.min(axis=0) / _CELL_M) * _CELL_M
    plan = np.zeros(np.floor((every.max(axis=0) - corner) / _CELL_M).astype(int) + 1, bool)

    def of(p: np.ndarray) -> tuple:
        return tuple(np.clip(np.floor((p[:, :2] - corner) / _CELL_M).astype(int), 0,
                             np.array(plan.shape) - 1).T)
    return corner, plan, of


def _lying(pack: _Pack, ground: Ground, drawn: Ground, stands: np.ndarray, cap: float
           ) -> tuple[tuple[Bend, ...], list[str]]:
    """THE KERBS THAT FOLLOW THE GROUND (owner RULINGS 2026-12-04d, 22e:
    ``Ground.low``): each low model ``SMALL_M`` wide or more as a body of its
    own, with what rides on it and on nothing that stands, his ground as
    ``drawn`` under each cell of it (one of a link that bends moves with that);
    and the files with moving parts among them, which are
    written as they are and keep the shift of their group."""
    low, bent, out, stiff = set(ground.low), {b.structure for b in ground.bends}, [], []
    row = {(d, r): k for k, (d, rs, *_o) in enumerate(pack.rows) for r in rs}
    at_row = [row[q.dsf, q.rows[0]] for q in ground.placed]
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
    for n, q in enumerate(ground.placed):
        if q.group in bent or q.size < SMALL_M or not low.issuperset((q.dsf, r) for r in q.rows):
            continue
        k = at_row[n]
        if pack.moving[pack.parts[k]].any():
            stiff.append(q.name)
        if not len(pack.parts[k]) or pack.moving[pack.parts[k]].any():
            continue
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
        at_xy[i], his[i] = p[first], drawn.height(p[first])
        out.append(Bend(q.group, tuple(corner), _CELL_M, cells, np.full(len(cells), -1),
                        np.full(len(cells), cap), tuple(
                            (i, tuple(map(float, pack.at[at_row[i]]))) for i in (n, *riders(n))),
                        at_xy, his))
    return tuple(out), stiff


def _touched(pack: _Pack, z, t: Tie, k: int, other: int, pts: np.ndarray, cap: float
             ) -> np.ndarray:
    """Where the model ``k`` (its points ``pts``) is held by the ``other`` it
    touches: there, and all of a triangle that touches where no corner of it is
    near (between its corners it cannot bend)."""
    mine, his = (pack.tris(q, pack.parts[q], z[q]) for q in (k, other))
    his = his[((his.min(1) < pts.max(0) + _CELL_M) & (his.max(1) > pts.min(0) - _CELL_M)
               ).all(axis=1)]
    p = np.array([[*t.xy, t.z]])
    if len(his):
        his = _in_box(_thinned(_points(his)), pts.min(0), pts.max(0), _CELL_M)
    if len(his):
        some = _in_box(pts, his.min(0), his.max(0), _CELL_M)
        d, _i = cKDTree(his).query(some, distance_upper_bound=0.5 * _CELL_M)
        p = _thinned(np.concatenate([p, some[np.isfinite(d)]]))
    i, j = shapely.STRtree(shapely.box(*mine.min(1)[:, :2].T, *mine.max(1)[:, :2].T)).query(
        shapely.points(p[:, :2]), predicate="dwithin", distance=_TOUCH_M)
    on = np.abs(np.clip(p[i, 2], mine[j, :, 2].min(1), mine[j, :, 2].max(1)) - p[i, 2]
                ) < 0.5 * _CELL_M
    i, j = i[on], j[on]
    # (a corner a cell from there is held as well; where it touches is known
    # to half a cell)
    far = cKDTree(p[:, :2]).query(mine[j][:, :, :2])[0]
    slack = (_weights(p[i], mine[j]) * np.where(far > _CELL_M, far, 0.0)).sum(axis=1)
    stiff = np.unique(j[cap * (slack - 0.5 * _CELL_M) > STEP_M])
    return np.concatenate([p[:, :2], *(_points(mine[stiff])[:, :2],) * bool(len(stiff))])


def _stood_on(p: np.ndarray, isles: _Isles, i: int) -> np.ndarray:
    """Where a model of the points ``p`` stands on the island ``i``."""
    out = [np.zeros((0, 2))]
    for s in (s for s, w in zip(isles.own, isles.of, strict=True) if w == i):
        q = _in_box(p, *np.reshape(s.polygon.bounds, (2, 2)))
        q = q[shapely.contains_xy(s.polygon, *q[:, :2].T)]
        out.append(q[q[:, 2] < s.at(q[:, :2]) + _STANDS_M, :2] if len(q) else q[:, :2])
    return np.concatenate(out)


def _plan_points(s) -> np.ndarray:
    """Points of his piece ``s`` no further apart than half a cell, its rim's
    too."""
    step = 0.5 * _CELL_M
    x0, y0, x1, y1 = s.polygon.bounds
    q = np.stack(np.meshgrid(np.arange(x0, x1, step), np.arange(y0, y1, step)), -1).reshape(-1, 2)
    q = np.concatenate([q[shapely.contains_xy(s.polygon, *q.T)], shapely.get_coordinates(
        shapely.segmentize(s.polygon.exterior, step))])
    return np.c_[q, s.at(q)]


def _met(isles: _Isles, a: int, b: int, p: np.ndarray) -> np.ndarray:
    """Where the ramp ``a`` (its points ``p``) is held by the island ``b`` it
    meets: along their common edge where both are at one height, all of it with
    only a wall between them."""
    if b >= isles.ground:
        return isles.ends[b - isles.ground][0]
    out, off = [], []
    for i, j in isles.beside:
        if (isles.of[i], isles.of[j]) == (a, b):
            s = isles.own[j]
            q = p[shapely.dwithin(s.polygon, shapely.points(p[:, :2]), 0.5 * _CELL_M + NEAR_M)]
            out.append(q[:, :2])
            off.append(np.abs(q[:, 2] - s.at(q[:, :2])) - isles.own[i].grade * (
                0.5 * _CELL_M + NEAR_M) if len(q) else q[:, 2])
    out, off = np.concatenate(out), np.concatenate(off)
    level = off < STEP_M
    return out[level] if level.any() else out


def _gather(pack: _Pack, parts: _Parts, z, stood, stands, isles: _Isles, feet, ties, rides,
            bodies: _t.Sequence[_Body] = (), close: _t.Sequence[tuple] = ()) -> np.ndarray:
    """The group of every model (``-1``: none, it stays on our ground), then
    of every island: the models that join, by their ties and the islands they
    stand on, a body that bends (``bodies``) one of its own, two it cannot part
    (``close``) one; then what rides -- on what it touches most, else on what that
    rides, else on his ground under it.  One that touches nothing and stands
    on ground (``stood``) is a group of its own; one in the air goes with the
    smallest part round its foot, else with his ground nearest to it."""
    n, own, isle = len(pack.rows), isles.own, isles.of
    one = _UnionFind(n + len(isles))
    bent = {k for b in bodies for k in b.models}
    for t in ties:
        if t.a not in bent and t.b not in bent:
            one.union(t.a, t.b)
    for k, on in feet.items():
        for i in on:
            if k not in bent and n + i not in bent:
                one.union(k, n + i)
    for a, b in (*((n + i, n + j) for i, j in isles.pairs() if n + i not in bent),
                 *(pair[:2] for pair in close), *((q.models[0], k) for q in bodies
                                                  for k in q.models)):
        one.union(a, b)
    root = np.array([one.find(k) for k in range(len(one.p))], int)
    # a group is one that has ground of his, a fixed model of his or a joint
    has = np.zeros(len(root), bool)
    has[root[n:]] = True
    has[root[:n][pack.fixed & stands]] = True
    has[root[[k for t in ties for k in (t.a, t.b)]]] = True
    out = np.where(has[root], root, -1)
    out[:n][~stands] = -1
    # (what rides: the largest contact first, and what rides on a rider after)
    left = {int(k) for k in np.flatnonzero(pack.fixed & ~stands)}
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
    return out


def _numbered(ground: Ground, pack: _Pack, z, how, over, isles: _Isles, group, ties, rides, stands,
              bodies: _t.Sequence[_Body] = ()) -> tuple[Ground, list]:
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
    bends = tuple(_dc.replace(b.bend, structure=ids[int(group[b.models[0]])], held=np.array(
        [-1 if h < 0 else ids[int(group[h])] for h in b.bend.held.tolist()]), frames=tuple(
            (index[k], tuple(map(float, pack.at[k]))) for k in np.flatnonzero(
                group[:n] == group[b.models[0]]).tolist())) for b in bodies)
    return _dc.replace(ground, shapes=shapes, objects=objects, placed=tuple(placed),
                       ties=tuple(ties), bends=bends), ties


def _said(ground: Ground, isles: int, feet, loops, pack: _Pack, close, stiff,
          took) -> tuple[str, ...]:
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
            *((f"{len(ground.bends)} link(s) bend: " + "; ".join(
                f"{sum(p.group == b.structure for p in ground.placed)} model(s) between "
                f"{len(b.ends())} groups, group {b.structure}" for b in ground.bends),)
              if ground.bends else ()),
            *((f"authored_link_rigid: {len(close)} pair(s) of groups have no way to bend between "
               "them and stay as he built them: " + "; ".join(
                   "{} and {}".format(*(pack.rows[k][2][0] if k < len(pack.rows)
                                        else "his ground" for k in (a, b)))
                   for a, b, _xy in close[:40]),) if close else ()),
            *((f"{len(ground.lying)} low model(s) {SMALL_M:.0f} m wide or more follow the ground "
               "under them",) if ground.lying else ()),
            *((f"authored_link_stiff: {len(stiff)} low model(s) with moving parts cannot be bent "
               f"and stand as one: {stiff[:8]}",) if stiff else ()),
            *(f"authored_height_disputed: {pack.rows[a][2][0]} and {pack.rows[b][2][0]} at "
              f"{pack.rows[a][3]:.6f},{pack.rows[a][4]:.6f}: drawn with models that differ by "
              f"{d:+.2f} m, the larger contact taken" for a, b, d in loops),
            *((f"{len(ground.unknown)} model(s) near others stand on our ground alone, as "
               f"nothing of his within {_REACH_M:.0f} m says how high: " + "; ".join(
                   f"{p.name} {p.size:.0f} m at {p.lat:.6f},{p.lon:.6f}"
                   for p in ground.unknown[:40]),) if ground.unknown else ()))

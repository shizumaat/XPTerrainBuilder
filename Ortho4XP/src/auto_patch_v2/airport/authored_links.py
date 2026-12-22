"""WHAT OF A PACK'S AUTHORED GROUND AND MODELS BELONGS TOGETHER (owner RULINGS
2026-12-22b to 22f: "no connection opened, stepped or bent"): the one place
that finds models touching in three dimensions.

A GROUP is the islands of his kept ground, united wherever one placed model
stands on two of them, solid parts of two models touch (:data:`TOUCH_M`) at
his heights, or a ramp, road or retaining wall of his joins two of them.
Fences, flat sheets and loose small items join nothing; they ride with what
carries them.  An unclear join binds.  A group keeps his relative heights and
takes one shift (``constraints/authored_ground``).

HIS HEIGHT of a model the pack places over the ground (an ``OBJECT`` or
``OBJECT_AGL`` row) is, in this order: (1) his own ground at its origin; (2)
the height at which its cross-section fits that of the model it touches, where
the fit is clear; (3) the ground level of a neighbour it touches, where nearly
the best share of their surfaces agrees with it.  Else it is unknown: the model
stays on our ground, is bound to nothing and is listed
(:attr:`Ground.unknown`).  MEASURED by hiding the height of fixed models 15 m
or larger: (2) within 5 cm for 33 of 33 at KPHX, 0.12 m for the one at KDFW;
(3) within 5 cm for 24 of 24 at KPHX, within 0.3 m for 23 of 24 at KDFW (the
worst 0.66 m); KMRY has neither.

Geometry only: no name, no airport (RULINGS 05e).
"""
from __future__ import annotations

import dataclasses as _dc
import os
import time
import typing as _t

import numpy as np
import shapely

from ..geom.authored_ground import NEAR_M, STEP_M, Ground
from ..geom.place_matrix import anchor_at, place
from ..model.placement import KIND_MSL, KIND_ON_GROUND
from . import outline_nodes as _on
from .contact import _point_tri_dist2_rows, _UnionFind
from .dsf_rows import placement_rows
from .line_object import is_line_shaped
from .obj8 import parse_obj8, solid_components, stand_in
from .pool import SharedArrays, WorkPool, attach

__all__ = ["Tie", "Placed", "grouped", "near_triangles", "joint_votes", "best_fit", "TOUCH_M"]

#: two solid parts this near touch (m)
TOUCH_M = 0.1
#: a model narrower and lower than this is a loose item (m)
_LOOSE_M, _LOOSE_H_M = 8.0, 2.5
#: a model whose height is unknown is matched to its neighbours from this size
#: on (m): below, a vehicle's floor fits any slab
_MATCH_M = 15.0
#: the cross-sections: how far apart they are tried (m), read at how many
#: places, how far round each, and the step of a height (m)
_WINDOW_M, _PLACES, _ROUND_M, _BIN_M = 9.0, 200, 1.5, 0.05
#: a CLEAR fit: this share of the levels meet, this many times the next best
#: fit's, this many of them at a place
_SHARE, _RATIO, _LEVELS = 0.9, 2.0, 4.0
#: a neighbour's level: this share of the best fit's meetings, and this many
_LIKE_BEST, _LIKE_LEAST = 0.9, 30
#: a part stands on ground it comes this near over (m)
_STANDS_M = 1.0
#: a loose item in the air stands on a part this near under or over its foot (m)
_FOOT_M = 0.3
#: triangle pairs tried at a time: a look, then the rest
_LOOK, _REST = 1_000, 20_000


class Placed(_t.NamedTuple):
    """One model as he placed it: the rows (of one DSF) with one anchor,
    heading and height are one, the converter having split its file."""

    dsf: str
    rows: tuple[int, ...]
    name: str
    lat: float
    lon: float
    xy: tuple[float, float]
    #: his height of its origin, the lowest point of its solid faces over it,
    #: and the plan diagonal (m)
    z: float
    foot: float
    size: float
    #: where that lowest point is, and how far over his ground there he stood
    #: it (nan: he shaped none)
    foot_xy: tuple[float, float]
    over: float
    fixed: bool
    #: the height over our ground the pack places it at (0: ``fixed``)
    agl: float
    #: how ``z`` was found: ``fixed``, ``his ground``, ``fit``, ``neighbour``
    how: str
    group: int


class Tie(_t.NamedTuple):
    """Two of :attr:`Ground.placed` that touch (``kind`` ``touch``, ``fit``:
    their fit gave the height, ``ride``: a loose one on what carries it),
    where, and how large the contact is."""

    a: int
    b: int
    kind: str
    xy: tuple[float, float]
    z: float
    size: float


# ── geometry ─────────────────────────────────────────────────────────────

def near_triangles(a: np.ndarray, b: np.ndarray, eps: float = TOUCH_M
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


def _pairs(a: np.ndarray, b: np.ndarray, room: float, most: "int | None" = None):
    """``(i, j)``: the triangles of ``a`` and ``b`` whose plan boxes come
    within :data:`TOUCH_M` and whose heights within ``room``, shuffled (at
    ``most`` that many): what touches at all is found in the first look."""
    lo, hi = np.maximum(a.min((0, 1)), b.min((0, 1))), np.minimum(a.max((0, 1)), b.max((0, 1)))
    lo[2], hi[2] = lo[2] - room, hi[2] + room
    lo[:2], hi[:2] = lo[:2] - TOUCH_M, hi[:2] + TOUCH_M
    ia, ib = (np.flatnonzero((t.min(1) <= hi).all(1) & (t.max(1) >= lo).all(1)) for t in (a, b))
    if not len(ia) or not len(ib):
        return ia[:0], ib[:0]
    al, ah, bl, bh = (f(t[k], 1) for t, k in ((a, ia), (b, ib)) for f in (np.min, np.max))
    e = TOUCH_M
    i, j = shapely.STRtree(shapely.box(bl[:, 0] - e, bl[:, 1] - e, bh[:, 0] + e, bh[:, 1] + e)
                           ).query(shapely.box(*al[:, :2].T, *ah[:, :2].T))
    ok = (al[i, 2] <= bh[j, 2] + room) & (bl[j, 2] <= ah[i, 2] + room)
    i, j = ia[i[ok]], ib[j[ok]]
    p = np.random.default_rng(0).permutation(len(i))[:most]
    return i[p], j[p]


def _touch(a: np.ndarray, b: np.ndarray) -> "tuple[float, tuple] | None":
    """``(size, a place)`` of the contact of two placed models: the pairs of
    triangles that meet, as the first look that finds one counts them."""
    i, j = _pairs(a, b, TOUCH_M)
    k = 0
    while k < len(i):
        n = _LOOK if k == 0 else _REST
        hit, at = near_triangles(a[i[k:k + n]], b[j[k:k + n]])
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


def joint_votes(a: np.ndarray, b: np.ndarray) -> "tuple | None":
    """HOW FAR ``a`` WOULD MOVE UP TO FIT ``b``: where they meet in plan, every
    difference of a level face of ``b`` and one of ``a`` round the same place;
    ``(differences, the most that could meet, places, contact size, where)``
    (``None``: they meet nowhere in plan)."""
    lo = np.maximum(a.min((0, 1)), b.min((0, 1)))[:2] - 2.0
    hi = np.minimum(a.max((0, 1)), b.max((0, 1)))[:2] + 2.0
    a, b = (t[(t.min(1)[:, :2] <= hi).all(1) & (t.max(1)[:, :2] >= lo).all(1)] for t in (a, b))
    if not len(a) or not len(b):
        return None
    i, j = _pairs(a, b, _WINDOW_M, _REST)
    flat = np.array([1.0, 1.0, 0.0])
    hit, at = near_triangles(a[i] * flat, b[j] * flat)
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


def best_fit(votes: tuple) -> "tuple[float, int] | None":
    """``(metres up, meetings)`` where the fit of :func:`joint_votes` is CLEAR
    (module doc), else ``None``."""
    d, most, places, *_ = votes
    h = _bins(d)
    if not most or not h.any():
        return None
    z = (np.arange(len(h)) - len(h) // 2) * _BIN_M
    k = int((h - 1e-6 * np.abs(z)).argmax())
    if h[k] < _SHARE * most or h[k] < _LEVELS * places or (
            h[k] < _RATIO * h[np.abs(z - z[k]) > 0.2].max(initial=1.0)):
        return None
    return float(np.median(d[np.abs(d - z[k]) <= 1.5 * _BIN_M])), int(h[k])


# ── the pack, read once ──────────────────────────────────────────────────

def _read(law, path: str) -> "tuple | None":
    """A file's solid parts drawn over the terrain and seen from near by:
    ``(corners (n, 3, 3), triangles per part, class, line-shaped)``."""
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
    return (g.vertices[np.concatenate(tris)].astype(np.float32), n[on], kind[on], line[on]
            ) if on.any() else None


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
        self.of, tri, n, cls, line, c = {}, [], [], [], [], 0
        for f, g in zip(files, got, strict=True):
            if g is not None:
                self.of[f] = np.arange(c, c + len(g[1]))
                c += len(g[1])
                for into, v in zip((tri, n, cls, line), g, strict=True):
                    into.append(v)
        self.tri = np.concatenate(tri) if tri else np.zeros((0, 3, 3), np.float32)
        self.cut = np.r_[0, np.cumsum(np.concatenate(n) if n else [])].astype(int)
        self.cls = np.concatenate(cls) if cls else np.zeros(0, np.int8)
        self.line = np.concatenate(line) if line else np.zeros(0, bool)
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
        self.loose = (self.size < _LOOSE_M) & (box[:, 1, 1] - box[:, 0, 1] < _LOOSE_H_M)

    def tris(self, k: int, parts: np.ndarray, z: float = 0.0) -> np.ndarray:
        return _placed({"tri": self.tri, "cut": self.cut}, self.at[k], parts, z)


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
    return joint_votes(_placed(g, a, pa, za), _placed(g, b, pb, zb))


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
        within :data:`TOUCH_M` in plan and ``room`` in height."""
        i = np.flatnonzero(mine)
        b, e = self.box[i], 0.5 * TOUCH_M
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


def _resolve(pack: _Pack, votes: _t.Mapping, z: np.ndarray, survey: np.ndarray
             ) -> tuple[np.ndarray, dict, list]:
    """``(z, how, loops)``: his height of every model of :func:`joint_votes`
    that a chain of clear joints reaches from one whose height is known, the
    largest contact first, else by its neighbour's level (module doc);
    ``z`` is nan where unknown, ``survey`` what the votes were read at."""
    z, how = z.copy(), {}
    fit = sorted(((f[1], a, b, f[0]) for (a, b), v in votes.items() if (f := best_fit(v))),
                 reverse=True)
    by: dict[int, list] = {}
    for (a, b), v in votes.items():
        by.setdefault(a, []).append((b, v[0], v[3]))
        by.setdefault(b, []).append((a, -v[0], v[3]))
    ground = np.where(pack.fixed, 0.0, pack.over)           # z less this: its ground's level
    waiting = {k for k in by if np.isnan(z[k])}

    def level(k: int) -> "tuple | None":
        near = [(n, d + z[n] - survey[n], size) for n, d, size in by[k] if n not in waiting]
        if not near:
            return None
        d = np.concatenate([d for _n, d, _s in near])
        most = _bins(d).max()
        best = max((int((np.abs(d - (z[n] - ground[n] + ground[k] - survey[k])) <= 1.5 * _BIN_M
                         ).sum()), size, -n) for n, _d, size in near)
        return (best, z[-best[2]] - ground[-best[2]] + ground[k], -best[2]) if (
            best[0] >= max(_LIKE_LEAST, _LIKE_BEST * most)) else None
    while waiting:
        got = next(((a, b, d) for _n, a, b, d in fit if (a in waiting) != (b in waiting)), None)
        if got is not None:
            a, b, d = got
            # (``d``: how far a moves up to meet b, both at the survey)
            if a in waiting:
                k, n, h = a, b, survey[a] + d + z[b] - survey[b]
            else:
                k, n, h = b, a, survey[b] - d + z[a] - survey[a]
            how[k] = ("fit", n)
        else:
            best = max(((*v, k) for k in waiting if (v := level(k))), default=None,
                       key=lambda v: (v[0], -v[3]))
            if best is None:
                break
            _size, h, n, k = best
            how[k] = ("neighbour", n)
        z[k] = h
        waiting.discard(k)
    loops = [(a, b, round(d - (z[a] - survey[a]) + (z[b] - survey[b]), 3)) for _n, a, b, d in fit
             if not np.isnan(z[a] + z[b])]
    return z, how, [q for q in loops if abs(q[2]) > STEP_M]


# ── his ground ───────────────────────────────────────────────────────────

def _islands(ground: Ground, law) -> tuple[list, np.ndarray]:
    """``(shapes, island)``: his kept ground, and the island each piece is on --
    pieces edge to edge, and what one ramp, road, lot, bank or retaining wall
    of his meets (:meth:`Ground.links`): one shift moves both its ends."""
    own = [s for s in ground.ground() if s.n not in ground.added]
    one = _UnionFind(len(own))
    plans = np.array([s.polygon for s in own], object)
    tree = shapely.STRtree(plans)
    for i, j in tree.query(plans, "dwithin", distance=NEAR_M).T:
        one.union(int(i), int(j))
    at: dict[int, list[int]] = {}
    for i, s in enumerate(own):
        at.setdefault(s.key, []).append(i)
    reach = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m) + NEAR_M
    for link in ground.links(law):
        ends = [link["low"], link.get("shape"), link["high"]]
        for a, b in zip(ends[:-1], ends[1:], strict=True) if link["kind"] != "wall" else (
                (link["low"], link["high"]),):
            for i in at.get(a, ()):
                for j in at.get(b, ()):
                    if plans[i].distance(plans[j]) <= reach:
                        one.union(i, j)
    root = [one.find(i) for i in range(len(own))]
    return own, np.unique(root, return_inverse=True)[1].ravel() if own else np.zeros(0, int)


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
    survey = np.asarray(dem.z_many(*pack.xy.T), float) if n else np.zeros(0)
    known = pack.fixed | np.isfinite(at_his)
    z = np.where(pack.fixed, pack.over, at_his + pack.over)
    here = np.where(known, z, survey + pack.over)          # what an unknown one is read at
    solid = np.array([len(p) > 0 for p in pack.parts], bool)
    ask = solid & np.isfinite(here) & (known | (pack.size >= _MATCH_M))
    parts = _Parts(pack, np.flatnonzero(ask), here, his, law)
    big = parts.joins & (pack.size[parts.owner] >= _MATCH_M)
    own, isle = _islands(ground, law)
    shared = SharedArrays({"tri": pack.tri, "cut": pack.cut})
    with shared, WorkPool(_open, (shared.spec, own), workers=workers) as pool:
        votes = _ask(pool, pack, _votes_task, {
            k: v for k, v in parts.near(big, np.inf).items() if not known[list(k)].all()},
            here, "authored ground: heights")
        z, how, loops = _resolve(pack, votes, np.where(known, z, np.nan), here)
        found = np.isfinite(z)
        if how:
            parts = _Parts(pack, np.flatnonzero(solid & found), np.where(found, z, 0.0), his, law)
        # a loose one, a fence or a sheet alone: it joins nothing and rides
        stands = np.zeros(n, bool)
        stands[parts.owner[parts.joins]] = True
        of, on = parts.owner, found[parts.owner]
        met = _ask(pool, pack, _touch_task, parts.near(on & parts.joins, TOUCH_M), z,
                   "authored ground: contacts")
        rider = on & (parts.joins | pack.fixed[of] & ~stands[of] | stands[of])
        rides = _ask(pool, pack, _touch_task, {
            k: v for k, v in parts.near(rider, TOUCH_M).items()
            if any(pack.fixed[q] and not stands[q] for q in k)}, z, "authored ground: riders")
        feet = _stands(pool, pack, parts, z, own, isle)
    ties = [Tie(a, b, "touch", v[1][:2], v[1][2], v[0]) for (a, b), v in met.items()]
    ties += [Tie(k, m, "fit", v[4], float(z[k]), float(v[3])) for k, (w, m) in how.items()
             for v in [votes[(min(k, m), max(k, m))]] if (min(k, m), max(k, m)) not in met]
    over = z + pack.foot - his(pack.foot_xy)
    stood = np.where(np.isfinite(over), over, z + pack.foot - np.asarray(
        dem.z_many(*pack.foot_xy.T), float) if n else 0.0) < _STANDS_M
    group = _gather(pack, parts, z, stood, stands, own, isle, feet, ties, rides)
    ground, ties = _numbered(ground, pack, z, how, over, own, isle, group, ties, rides, stands)
    unknown = _unknown(pack, votes, z, group, here)
    ground = _dc.replace(ground, unknown=tuple(unknown))
    return ground, _said(ground, len(own) and int(isle.max()) + 1, feet, loops, pack,
                         (t1 - t0, time.perf_counter() - t1))


def _gather(pack: _Pack, parts: _Parts, z, stood, stands, own, isle, feet, ties, rides
            ) -> np.ndarray:
    """The group of every model (``-1``: none, it stays on our ground), then
    of every island: the models that join, by their ties and the islands they
    stand on; then what rides -- on what it touches most, else on what that
    rides, else on his ground under it.  One that touches nothing and stands
    on ground (``stood``) is a group of its own; one in the air goes with the
    smallest part round its foot, else with his ground nearest to it."""
    n = len(pack.rows)
    one = _UnionFind(n + (int(isle.max()) + 1 if len(isle) else 0))
    for t in ties:
        one.union(t.a, t.b)
    for k, on in feet.items():
        for i in on:
            one.union(k, n + i)
    root = np.array([one.find(k) for k in range(len(one.p))], int)
    # a group is one that has ground of his or a fixed model of his
    has = np.zeros(len(root), bool)
    has[root[n:]] = True
    has[root[:n][pack.fixed & stands]] = True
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


def _numbered(ground: Ground, pack: _Pack, z, how, over, own, isle, group, ties, rides, stands
              ) -> tuple[Ground, list]:
    """``ground`` with the groups numbered, the one with the most of his
    ground first."""
    n = len(pack.rows)
    area: dict[int, float] = {}
    for s, i in zip(own, isle, strict=True):
        area[int(group[n + i])] = area.get(int(group[n + i]), 0.0) + s.polygon.area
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
                             how[k][0] if k in how else "his ground", ids[int(group[k])]))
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
    return _dc.replace(ground, shapes=shapes, objects=objects, placed=tuple(placed),
                       ties=tuple(ties)), ties


def _unknown(pack: _Pack, votes, z, group, here) -> list[Placed]:
    """The models of unknown height that meet a model of a group in plan,
    largest first."""
    at = {a for (a, b) in votes if np.isnan(z[a]) and group[b] >= 0} | {
        b for (a, b) in votes if np.isnan(z[b]) and group[a] >= 0}
    return [Placed(d, tuple(r), os.path.basename(f[0]), lat, lon, xy, round(float(here[k]), 3),
                   float(pack.foot[k]), float(pack.size[k]), tuple(map(float, pack.foot_xy[k])),
                   float("nan"), False, float(pack.over[k]), "unknown", -1)
            for k in sorted(at, key=lambda k: -pack.size[k])
            for d, r, f, lat, lon, xy in [pack.rows[k]]]


def _said(ground: Ground, isles: int, feet, loops, pack: _Pack, took) -> tuple[str, ...]:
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
            f"{kinds.get('ride', 0)} loose one(s) ride ({took[0]:.1f} s read, {took[1]:.1f} s links)",
            *(f"authored_height_disputed: {pack.rows[a][2][0]} and {pack.rows[b][2][0]} at "
              f"{pack.rows[a][3]:.6f},{pack.rows[a][4]:.6f}: two chains of joints differ by "
              f"{d:+.2f} m, the larger contact taken" for a, b, d in loops),
            *((f"authored_height_unknown: {len(ground.unknown)} model(s) that meet a group stand "
               f"on our ground, their height over his unknown: " + "; ".join(
                   f"{p.name} {p.size:.0f} m at {p.lat:.6f},{p.lon:.6f}"
                   for p in ground.unknown[:40]),) if ground.unknown else ()))

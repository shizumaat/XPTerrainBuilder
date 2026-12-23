"""A PACK'S MODELS, READ ONCE (owner RULINGS 2026-12-22h: one map of what
belongs together for every pack; spec ``one-model-reading-20261223.md``): every
file's solid parts as X-Plane draws them at rest, what each part is
(``outline_nodes``' classes), and every placement of them.

Geometry only: no name, no airport (RULINGS 05e).
"""
from __future__ import annotations

import os
import typing as _t

import numpy as np
import shapely

from ..geom.authored_ground import Ground, Placed, StoodWall
from ..geom.place_matrix import anchor_at, place
from ..geom.union_find import find_root
from ..law.tables import storey_m
from ..model.placement import KIND_MSL, KIND_ON_GROUND
from ..model.wall_reach import wall_smear_m
from . import outline_nodes as _on
from .dsf_rows import placement_rows
from .line_object import is_line_shaped
from .obj8 import parse_obj8, resolve_resource, solid_components, stand_in
from .obj8_split import has_motion
from .pack import authored_source
from .pool import WorkPool
from .wall_class import _not_a_wall

__all__ = ["Pack", "Parts", "placed", "file_of", "held_walls", "off_survey", "in_ground",
           "TOUCH_M", "MATCH_M", "FOOT_M"]

#: two solid parts this near touch (m)
TOUCH_M = 0.1
#: a model narrower and lower than this is a loose item (m)
_LOOSE_M, _LOOSE_H_M = 8.0, 2.5
#: a model whose height is unknown is matched to its neighbours from this size
#: on (m): below, a vehicle's floor fits any slab
MATCH_M = 15.0
#: a loose item in the air stands on a part this near under or over its foot (m)
FOOT_M = 0.3
#: a line-shaped part lower than this is a fence (m)
_FENCE_H_M = 6.0
#: a face stands upright whose normal rises no more than this; faces on one line
#: turn no more than this from one another (radians)
_UPRIGHT, _TURN = 0.1, np.pi / 90.0


def file_of(root: str, name: str) -> "str | None":
    """The pack's own file a DSF definition names, as its author made it
    (``pack.authored_source``); ``None``: no object of its own (an autogen
    point, a library object, a facade)."""
    path = resolve_resource(name, root, None) if name.lower().endswith(".obj") else None
    return authored_source(path, root)[0]


def _read(law, path: str) -> "tuple | None":
    """A file's solid parts drawn over the terrain and seen from near by:
    ``(corners (n, 3, 3), triangles per part, class, line-shaped, moving: its
    file has parts that move, driven: it is one of them)``."""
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
    driven = np.array([g.tri_animated(c.idx) for c in parts])
    return (g.vertices[np.concatenate(tris)].astype(np.float32), n[on], kind[on], line[on],
            moving, driven[on]) if on.any() else None


class Pack:
    """Every model of the pack once (``tri``: all their triangles; ``cut``:
    the first of each part) and every placement of them."""

    def __init__(self, ground: Ground, root: str, texts: _t.Mapping[str, str], to_xy, law,
                 workers: "int | None") -> None:
        self.rows: list[tuple] = []             # (dsf, rows, file names, lat, lon, xy)
        self.at: list[np.ndarray] = []          # east, north, and the two plan axes
        #: rows of no file of the pack's own, by the kind of file they name
        self.unread: dict[str, int] = {}
        level, kind = [], []
        path: dict[str, "str | None"] = {}
        by: dict[tuple, int] = {}
        for dsf in sorted(ground.objects):
            lines = texts.get(dsf, "").splitlines()
            defs = [s.split(None, 1)[1].strip() for s in lines if s.startswith("OBJECT_DEF ")]
            for r, _l, t in placement_rows(lines):
                name = defs[int(t[1])]
                if name not in path:
                    path[name] = file_of(root, name)
                if path[name] is None:
                    what = os.path.splitext(name)[1].lower()
                    self.unread[what] = self.unread.get(what, 0) + 1
                    # (a row at a fixed height moves all the same)
                    if what != ".obj" and t[0] != KIND_MSL:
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
        files = sorted({f for _d, _r, fs, *_ in self.rows for f in fs if path[f]})
        with WorkPool(_law, (law,), workers=workers) as pool:
            got = pool.map(_read, [path[f] for f in files], law,
                           chunk=8, what="authored ground: models", unit="files")
        self.of, tri, n, cls, line, moving, driven, c = {}, [], [], [], [], [], [], 0
        for f, g in zip(files, got, strict=True):
            if g is not None:
                self.of[f] = np.arange(c, c + len(g[1]))
                c += len(g[1])
                for into, v in zip((tri, n, cls, line, moving, driven), g, strict=True):
                    into.append(v)
        self.tri = np.concatenate(tri) if tri else np.zeros((0, 3, 3), np.float32)
        self.cut = np.r_[0, np.cumsum(np.concatenate(n) if n else [])].astype(int)
        self.cls = np.concatenate(cls) if cls else np.zeros(0, np.int8)
        self.line = np.concatenate(line) if line else np.zeros(0, bool)
        self.moving = np.concatenate(moving) if moving else np.zeros(0, bool)
        # (with a file they join as any part does: MEASURED KPHX, its trains get
        # their height from the track they touch and from nothing else)
        self.driven = np.concatenate(driven) & (not ground.stated) if driven else np.zeros(0, bool)
        self.parts = [np.concatenate([self.of[f] for f in fs if f in self.of]
                                     + [np.zeros(0, int)]) for _d, _r, fs, *_ in self.rows]
        lo = np.minimum.reduceat(self.tri.min(1), self.cut[:-1]) if c else np.zeros((0, 3))
        hi = np.maximum.reduceat(self.tri.max(1), self.cut[:-1]) if c else np.zeros((0, 3))
        box = np.full((len(self.rows), 2, 3), np.nan)
        for k, p in enumerate(self.parts):
            if len(p):
                box[k] = lo[p].min(0), hi[p].max(0)
        self.foot, self.top = box[:, 0, 1], box[:, 1, 1]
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
        stood = ~self.fixed & (np.abs(self.over + self.foot) < FOOT_M)
        item: dict[tuple, tuple] = {}
        for (_d, _r, fs, *_), p in zip(self.rows, self.parts, strict=True):
            if tuple(fs) not in item:
                item[tuple(fs)] = largest(lo[p], hi[p]) if len(p) else (np.nan, np.nan)
        wide, tall = np.array([item[tuple(r[2])] for r in self.rows], float).reshape(-1, 2).T
        self.loose = (wide < _LOOSE_M) & (tall < _LOOSE_H_M) | stood & (wide < MATCH_M)
        #: what rides on what it touches: at a fixed height, or all of it driven
        self.rides = self.fixed | np.array([len(p) > 0 and self.driven[p].all()
                                            for p in self.parts], bool)

    def tris(self, k: int, parts: np.ndarray, z: float = 0.0) -> np.ndarray:
        return placed({"tri": self.tri, "cut": self.cut}, self.at[k], parts, z)


def largest(lo: np.ndarray, hi: np.ndarray) -> tuple[float, float]:
    """``(across, high)`` of the largest thing among a model's parts (their
    boxes): parts that touch are one thing."""
    e = 0.5 * TOUCH_M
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


def placed(g: _t.Mapping[str, np.ndarray], at: np.ndarray, parts: np.ndarray, z: float
            ) -> np.ndarray:
    """The triangles of ``parts`` placed: east, north, up."""
    cut = g["cut"]
    v = np.concatenate([g["tri"][cut[p]:cut[p + 1]] for p in parts]).astype(float)
    x, y, w = v[:, :, 0], v[:, :, 1], v[:, :, 2]
    return np.stack([at[0] + at[2] * x + at[3] * w, at[1] + at[4] * x + at[5] * w, y + z], -1)


class Parts:
    """The parts of the models ``of`` at the heights ``z``: their boxes, and
    which of them JOIN (a standing part; no flat sheet, no fence, no part of a
    loose item, none that moves: MEASURED HECA, walkers a clock drives stand
    200 m off their hall at rest and made one group of three)."""

    def __init__(self, pack: Pack, of: np.ndarray, z: np.ndarray, his: _t.Callable,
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
        self.joins = ~flat & (~fence | holds) & ~pack.loose[self.owner] & ~pack.driven[self.part]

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


def in_ground(pack: Pack, z: np.ndarray, dem, law) -> np.ndarray:
    """The models that lie in the ground: down more than a storey under most of
    the ground round them and up less than one over it, a storey tall and not
    driven -- the walls of a road under a taxiway, of a ramp down to it.  Not
    from their own zero: it may be by the road below (MEASURED CYYZ: ten of
    12,619, all but one of them that; a terminal with a basement goes up).
    ``z``: their zeros (nan: on our ground)."""
    storey, out = storey_m(law), []
    for k, p in enumerate(pack.parts):
        if not len(p) or not pack.size[k] >= MATCH_M or pack.driven[p].any() or not (
                pack.top[k] - pack.foot[k] > storey):
            continue
        xy = pack.rows[k][5]
        t = pack.tris(k, p, z[k] if np.isfinite(z[k]) else float(
            dem.z_many(*np.array(xy, float)[:, None])[0]) + pack.over[k]).reshape(-1, 3)
        plan = shapely.MultiPoint(t[:, :2]).convex_hull.buffer(TOUCH_M).exterior
        ground = float(np.percentile(dem.z_many(*shapely.get_coordinates(
            plan.segmentize(MATCH_M / 3.0)).T), 75))
        if t[:, 2].min() < ground - storey and t[:, 2].max() < ground + storey:
            out.append(k)
    return np.array(out, int)


# ── the walls in a model ─────────────────────────────────────────────────

def _upright_runs(t: np.ndarray, least: float, wide: float, step: float
                 ) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """The straight upright faces of the triangles ``t``, ``least`` metres or
    longer: per one ``(places every step along it, lowest and highest corner
    there)``.  Faces within ``wide`` of one line are one (a wall's two sides), and
    a gap no wider than that does not end it."""
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    size = np.linalg.norm(n, axis=1)
    t = t[(np.abs(n[:, 2]) <= _UPRIGHT * size) & (size > 0.0)]
    if not len(t):
        return []
    e = np.roll(t[:, :, :2], -1, axis=1) - t[:, :, :2]
    far = np.hypot(e[..., 0], e[..., 1])
    i, at = far.argmax(axis=1), np.arange(len(t))
    a, b, long = t[at, i, :2], t[at, (i + 1) % 3, :2], far[at, i]
    lo, hi = t[:, :, 2].min(axis=1), t[:, :, 2].max(axis=1)
    mid = a.mean(axis=0)
    a, b = a - mid, b - mid
    turn = np.mod(np.arctan2(*(b - a).T[::-1]), np.pi)
    off = np.cos(turn) * a[:, 1] - np.sin(turn) * a[:, 0]
    key, whose = np.unique(np.c_[np.round(turn / _TURN), np.round(off / wide)], axis=0,
                           return_inverse=True)
    whose = whose.ravel()
    total = np.bincount(whose, long)
    left, out = np.ones(len(t), bool), []
    # (a line may lie on the border of two keys: half its faces are enough)
    for k in np.argsort(-total)[:int((total >= 0.5 * least).sum())]:
        mine = np.flatnonzero(left & (whose == k))
        if not len(mine):
            continue
        first = mine[long[mine].argmax()]
        u = (b[first] - a[first]) / long[first]
        w = np.array([-u[1], u[0]])
        near = np.flatnonzero(left & (np.abs((a - a[first]) @ w) <= wide)
                              & (np.abs((b - a[first]) @ w) <= wide))
        s = np.sort(np.c_[a[near] @ u, b[near] @ u], axis=1)
        near = near[np.argsort(s[:, 0])]
        s = s[np.argsort(s[:, 0])]
        left[near] = False
        ends = np.maximum.accumulate(s[:, 1])
        cut = np.flatnonzero(np.r_[True, s[1:, 0] > ends[:-1] + wide, True])
        for c, d in zip(cut[:-1], cut[1:], strict=True):
            x0, x1 = s[c, 0], ends[d - 1]
            if x1 - x0 < least:
                continue
            x = np.linspace(x0, x1, int(np.ceil((x1 - x0) / step)) + 1)
            over = (s[c:d, :1] <= x + 0.5 * step) & (s[c:d, 1:] >= x - 0.5 * step)
            mean = np.average(0.5 * (a + b)[near[c:d]] @ w, weights=long[near[c:d]])
            out.append((mid + x[:, None] * u + mean * w,
                        np.where(over, lo[near[c:d], None], np.inf).min(axis=0),
                        np.where(over, hi[near[c:d], None], -np.inf).max(axis=0)))
    return out


def off_survey(models: _t.Sequence[Placed], dem, storey: float) -> dict[int, float]:
    """Per group how far the survey lies over the ground its models were placed
    on, at its zero (his heights lie off it).  One over a ``storey`` further than the middle
    group stands on a bank or in the ground, no level of its ground, and is as far
    off as that one -- as it moves as the rest (``constraints/authored_ground``;
    MEASURED KMRY: terraces down a cliff read 17 m under it)."""
    at: dict[int, list[float]] = {}
    said = [p for p in models if np.isfinite(p.level)]
    xy = np.array([p.xy for p in said], float).reshape(-1, 2)
    for p, s in zip(said, np.asarray(dem.z_many(*xy.T), float), strict=True):
        at.setdefault(p.group, []).append(float(s) - p.level)
    lies = {k: float(np.nanmedian(v)) for k, v in at.items()}
    rest = float(np.median(list(lies.values()) or [0.0]))
    return {k: v if abs(v - rest) <= storey else rest for k, v in lies.items()}


def held_walls(pack: Pack, models: _t.Sequence[Placed], dem, law) -> tuple[StoodWall, ...]:
    """The walls of ``models`` that hold ground back (owner 2026-12-23: a wall
    with a clear difference in height on its two sides is a retaining wall, the
    ground flush at the two levels on either side of it): a straight upright
    face the ground is steeper across than a bank may be (``emit.design.
    bank_slope``), that goes down to the lower level and up over half the way to
    the higher.  Each level is the survey's as far out as that still holds -- a
    lidar survey smears the step (``model/wall_reach``) --, in the heights its
    group was placed at.  A fence is none (``wall_class``), nor the second of
    two faces along one line."""
    og, slope = law.tables.structures.outline_groups, float(law.tables.emit.design.bank_slope)
    least, wide = float(og.wall_min_len_m), float(og.wall_max_w_m)
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    rim = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    near, storey = wall_smear_m(0.0), storey_m(law)

    def survey(xy: np.ndarray) -> np.ndarray:
        return np.asarray(dem.z_many(*xy.reshape(-1, 2).T), float).reshape(xy.shape[:-1])
    at = {(d, tuple(r)): k for k, (d, r, *_rest) in enumerate(pack.rows)}
    lies = off_survey(models, dem, storey)
    got = []
    for p in models:
        k = at[(p.dsf, p.rows)]
        if not len(pack.parts[k]) or p.size < least or _not_a_wall(p.name):
            continue
        t = pack.tris(k, pack.parts[k], p.z)
        lo, hi = t.reshape(-1, 3)[:, :2].min(axis=0) - near, t.reshape(-1, 3)[:, :2].max(
            axis=0) + near
        q = np.stack(np.meshgrid(*(np.linspace(a, b, int((b - a) / near) + 2) for a, b in zip(
            lo, hi, strict=True))), axis=-1)
        if not np.ptp(survey(q)) > 2.0 * near * slope:          # (level ground, or none)
            continue
        off = lies.get(p.group, 0.0)
        for xy, foot, top in _upright_runs(t, least, wide, step):
            u = (xy[-1] - xy[0]) / np.hypot(*(xy[-1] - xy[0]))
            w, best = np.array([-u[1], u[0]]), np.full((len(xy), 3), np.nan)
            for r in np.arange(near, max(near, float(np.max(top - foot))) + 1.0):
                z = survey(np.stack([xy + r * w, xy - r * w], axis=1)) - off
                low, high = z.min(axis=1), z.max(axis=1)
                on = (high - low > 2.0 * r * slope) & (foot < low + rim) & (
                    top > 0.5 * (low + high))
                if not on.any():
                    break
                best[on] = np.c_[z[on], np.full(int(on.sum()), r)]
            side = np.where(np.isnan(best[:, 2]), 0, np.sign(best[:, 0] - best[:, 1]))
            for j in np.split(np.arange(len(xy)), np.flatnonzero(np.diff(side)) + 1):
                if side[j[0]] and np.hypot(*(xy[j[-1]] - xy[j[0]])) >= least:
                    got.append((float(np.hypot(*(xy[j[-1]] - xy[j[0]]))), StoodWall(
                        (tuple(xy[j[0]].tolist()), tuple(xy[j[-1]].tolist())), wide, p.group,
                        tuple(map(tuple, best[j, :2].round(3).tolist())),
                        float(np.median(best[j, 2])))))
    out, held = [], shapely.Polygon()
    for _long, s in sorted(got, key=lambda q: -q[0]):
        line = shapely.LineString(s.ends)
        if line.difference(held).length > 0.5 * line.length:
            out.append(s)
            held = shapely.union(held, line.buffer(s.reach, cap_style="flat"))
    return tuple(out)

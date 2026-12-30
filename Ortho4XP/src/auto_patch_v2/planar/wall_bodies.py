"""THE WALLS OF THE MODELS, AND THE MAP CUT ALONG THEM.

Owner 2026-12-29T17:51Z: "I simply created a polygon with the low side that is either
welded to or slightly inside the wall, then a gap with no shapes, and then the high side
polygon, again welded to the wall edge or just inside it.  Then the steep step is hidden
inside the wall."  Three steps, each done once:

* :func:`read` -- every upright solid face of the models (``Ground.walls``) as columns half
  a metre apart, the ground on either side of each, and of those that part two levels one
  BODY per wall: its front face, its back face, its two levels, its foot and its top.  Faces
  under :data:`ONE_WALL_M` apart are one wall (23:51Z).  A single sheet has its back
  :data:`SHEET_M` behind its front (22:59Z).  Where two levels of the author's meet and no
  model stands there, the step is such a sheet too (``drawn`` False: counted, listed).
* :func:`cut` -- the finished arrangement cut along those bodies, exact (22:59Z: no rounding
  on either side of a wall): the ground in front is carried to the front face, the ground
  behind to the back face, nothing stands between.  The two sides share no point of a wall;
  they meet past its end (:func:`_parted_ends`).
* :func:`faults` -- what must not be: read before the solve, and the build stops on it.

The heights on either side are ``constraints/wall_heights``."""
from __future__ import annotations

import collections
import dataclasses as _dc
import functools as _ft
import typing as _t

import numpy as np
import shapely
import shapely.ops
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from ..geom.authored_ground import fields_of, on_triangles
from ..geom.parts import areal_part
from ..law.tables import role_side, storey_m
from ..model.planar import ROAD_ROLES
from ..model.structures import WALL_BODY_REF, WALL_GROUND_REF

__all__ = ["AIRCRAFT", "CutReport", "Surface", "WallBodies", "WallCutError", "cut", "faults",
           "read", "stated_faces"]

#: the columns of a face stand on one lattice of this step, so stacked courses meet
STATION_M = 0.5
#: a column of faces lower than this parts no two levels, and two levels nearer than
#: ``RIM_M`` by every reading are one
TALL_M, RIM_M = 1.2, 0.5
#: how far over the low ground a wall's foot may stand, wall and ground of two models; and
#: how far from the high ground the top of one that holds all of the step
FOOT_M, TOP_M = 0.75, 0.6
#: two levels this near each other and a wall part at it (and at most its height further
#: off, where one is drawn on past it)
NEAR_M = 5.0
#: a level that ends no further than this from a wall ends at it
APART_AT_M = 1.5
#: how long a stretch of a wall may be behind which no step is seen, between two where one is
GAP_M = 30.0
#: with nothing drawn on one side: how much its survey differs, and how long the wall is
ALONE_RIM_M, ALONE_M = 1.5, 10.0
#: a wall is no shorter
SHORT_M = 3.0
#: faces over one another with no more open between are courses of one
COURSE_M = 0.3
#: faces with less open between them are one wall; a wall is at most ``THICK_M`` thick
ONE_WALL_M, THICK_M = 1.0, 2.6
#: under this thick a wall is one sheet, and its back is set this far behind its front
SHEET_FROM_M, SHEET_M = 0.05, 0.5
#: how far an apron comes to a wall, and a contact it has with a plan of his may move there
PAST_M = 3.0
#: what is narrower leads nowhere (m)
WAY_IN_M = 2.0
#: a plan less than this under the survey is no hollow (m)
HOLLOW_M = 2.0
#: what is drawn narrower than this beside a wall is not what stands there (m)
SLIVER_M = 0.2
#: two points this near are one, a point this near a line is on it, and no triangle of the
#: map is thinner
HAIR_M = 0.01
#: a point this near a line at a wall is made one of its own (:func:`_on_lines`); near its
#: end that is as far as the root of two times this from it (:func:`_welds`)
ON_LINE_M = 2.0 * HAIR_M
_NOTHING = shapely.Polygon()
#: two points of the map this near are doubles
SAME_M = 1e-3
#: two levels nearer than this are one, where a plan's own heights are read beside a wall
SAME_LEVEL_M = 1.0
#: the survey is smeared at a wall over about this much
SMEAR_M = 5.0
#: the low and the high ground part this far before they would meet at a wall, and meet
#: this far past its end
APART_M, MEET_M = 0.3, 1.0
#: parting the two sides at one end can bring them together beside it: so often at most
ROUNDS = 8
#: two points of the map at a wall nearer than this are one
WELD_M = 0.2
#: a straight edge at a wall has a point at least this often
STRAIGHT_M = 5.0
#: how far the bar over a wall's end face reaches to either side of it
_END_BAR_M = 0.1
#: a point this near a station is at the wall
_AT_WALL_M = 1.5

#: airside pavement that loses nothing at a wall (an apron alone ends at one), and of it
#: what is given nothing either
_KEEPS = ("runway", "runway_crossing", "primary_parallel", "secondary_parallel", "stub",
          "junction", "cross_connector")
_FIXED = _KEEPS[:5]
#: what no wall gives a height to, nor a contact with a plan of the author's
AIRCRAFT = (*_KEEPS, "apron")
#: a cell with no floor of its own that stands at the bottom of a cut
_CUT_ROLES = ("tunnel_trench", "tunnel_ramp")
_WALL_ROLE, _OPEN_ROLE = "retaining_wall", "graded_strip"


class WallCutError(RuntimeError):
    """The map cut along the walls has a fault no solve can mend: the build stops
    (``args[1]``: the faces, the walls, the faces cut, the report)."""

    def __str__(self) -> str:
        return str(self.args[0])


def _parts(g, least: float = 0.0) -> list:
    return [p for p in shapely.get_parts(g).tolist()
            if p.geom_type == "Polygon" and p.area > least]


def _union(geoms: _t.Iterable):
    return areal_part(shapely.union_all([g for g in geoms if not g.is_empty]))


def _rings(p) -> list:
    return [r for q in _parts(p) for r in (q.exterior, *q.interiors)]


class Surface(_t.NamedTuple):
    """A level of the ground by itself: the author's, a pad of ours beside a model, or ours
    under a road he draws."""

    ref: str                    #: of its faces on the map ("": none)
    structure: int
    polygon: _t.Any
    faces: np.ndarray           #: its triangles
    lift: float                 #: what is put on their heights (``lies_over``)
    pad: bool = False           #: a pad of ours at grade: the pavement comes to it ...
    meets: bool = False         #: ... as it does to one of his, at his height (12-21d)
    road: bool = False          #: a road runs on it
    ours: bool = False          #: we drew it, at grade (``pad``) or at the level of the roads

    def at(self, xy) -> np.ndarray:
        z = self.faces[..., 2]
        if z.min() == z.max():
            return np.full(len(xy), float(z.flat[0]) + self.lift)
        return on_triangles(self.faces, xy) + self.lift


# ── the bodies ─────────────────────────────────────────────────────────

class Footprint(_t.NamedTuple):
    """A piece of the ground walls stand on, and what of it only a line across it meets."""

    poly: _t.Any
    core: _t.Any


@_dc.dataclass(frozen=True)
class WallBodies:
    """Every wall as stations along it (rows; metres in the airport's frame, heights as the
    ground will stand by :func:`object_floor_cells.lies_over`)."""

    front: np.ndarray           #: (n, 2) on the face that looks at the low side
    back: np.ndarray            #: (n, 2) on the face that looks at the high side
    toward: np.ndarray          #: (n, 2) the way from the low side to the high one
    low: np.ndarray             #: the level in front
    high: np.ndarray            #: the level behind, as far as it was read
    foot: np.ndarray
    top: np.ndarray             #: of what is solid of it
    group: np.ndarray           #: the structure its model moves with
    drawn: np.ndarray           #: False: a step between two levels, no model stands there
    lies: np.ndarray            #: what ``lies_over`` put on the pack's own heights
    pairs: np.ndarray           #: (m, 2) stations next to one another
    wall: np.ndarray            #: the wall each station is of
    beyond: np.ndarray          #: the survey behind it where it is ground again (``smear``)
    before: np.ndarray          #: how far in front of it the high ground is drawn on
    past: np.ndarray            #: how far behind it the low ground is
    alone: np.ndarray           #: nothing is drawn on one of its sides
    weak: np.ndarray            #: its two levels cross there
    #: (k, 2, 2) between two of its ends, where the model's face goes on (:func:`_gaps`)
    gaps: np.ndarray = _dc.field(default_factory=lambda: np.zeros((0, 2, 2)))

    def __len__(self) -> int:
        return len(self.front)

    def __getstate__(self) -> dict:
        return fields_of(self)

    def take(self, k) -> "WallBodies":
        """The stations ``k``, without what joins them."""
        return _dc.replace(self, pairs=np.zeros((0, 2), int), **{
            f.name: getattr(self, f.name)[k] for f in _dc.fields(self)
            if f.name not in ("pairs", "gaps")})

    def bands(self, before, behind, back: bool = False) -> tuple[np.ndarray, np.ndarray]:
        """``(quads, the stations of each)`` between two offsets from the front (``back``:
        the back) face, positive toward the high side, per station or one for all."""
        face = self.back if back else self.front
        return self._quads(face + np.reshape(before, (-1, 1)) * self.toward,
                           face + np.reshape(behind, (-1, 1)) * self.toward)

    def _quads(self, a, b) -> tuple[np.ndarray, np.ndarray]:
        i, j = self.pairs.T
        ring = np.stack([a[i], a[j], b[j], b[i]], 1)
        q = shapely.polygons(ring)
        bad = ~shapely.is_valid(q)
        q[bad] = shapely.convex_hull(shapely.multipoints(ring[bad]))
        k = shapely.area(q) > 1e-6
        return q[k], self.pairs[k]

    @_ft.cached_property
    def plan(self):
        """The ground the walls stand on: between their faces, the bends filled to where
        the lines on either side meet, two stretches under 1 m apart joined."""
        q, on = self._quads(self.front, self.back)
        body = _union([*q[~self._turns(on)], *self._bends()])
        body = shapely.simplify(body, 0.008)
        half = 0.49 * ONE_WALL_M
        closed = body.buffer(half, join_style="mitre", mitre_limit=2.0).buffer(
            -half, join_style="mitre", mitre_limit=2.0).difference(body)
        return _union([p for p in (*_parts(body, 0.02), *_parts(closed, 0.03))])

    def _turns(self, pairs) -> np.ndarray:
        return np.einsum("ij,ij->i", self.toward[pairs[:, 0]], self.toward[pairs[:, 1]]) < 0.985

    def _bends(self) -> list:
        out = []
        for i, j in self.pairs[self._turns(self.pairs)]:
            n = self.toward[[i, j]]
            meet = []
            for face in (self.front, self.back):
                x = (face[i] + face[j]) / 2.0
                if abs(np.linalg.det(n)) > 0.15:
                    y = np.linalg.solve(n, [face[i] @ n[0], face[j] @ n[1]])
                    x = y if max(np.hypot(*(y - face[i])), np.hypot(*(y - face[j]))) < 1.6 else x
                meet.append(x)
            for k in (i, j):
                out += _parts(shapely.make_valid(shapely.Polygon(
                    [self.front[k], *meet, self.back[k]])), 1e-6)
        return out

    @_ft.cached_property
    def _tree(self) -> cKDTree:
        return cKDTree(np.r_[self.front, self.back])

    def footprints(self) -> tuple["Footprint", ...]:
        """The walls as pieces of ground nothing runs through."""
        return tuple(Footprint(p, p.buffer(-min(0.5, p.area / (2.0 * p.length))))
                     for p in _parts(self.plan))

    def nearest(self, xy) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """``(station, how far off, how far behind its front face)`` of points."""
        q = np.asarray(xy, float).reshape(-1, 2)
        d, k = self._tree.query(q)
        k = k % len(self)
        return k, d, np.einsum("ij,ij->i", q - self.front[k], self.toward[k])

    def behind(self, xy) -> tuple[np.ndarray, np.ndarray]:
        """``(station, is it at the wall's back)`` of points on the walls' faces."""
        k, _d, off = self.nearest(xy)
        return k, off > 0.5 * self.thick[k]

    def moved(self, planar) -> np.ndarray:
        """What the solve moved each station by, over what the walls were read at."""
        of = planar.authored_shift or {}
        return np.array([of.get(int(g), 0.0) for g in self.group]) - self.lies

    def half_way(self, planar, xy, past: float = np.inf) -> np.ndarray:
        """The level half way up the wall a point stands behind, or on ``past`` its front
        (aircraft pavement ends at no wall; nan: behind none that holds a step): what is
        lower is the ground at its foot, no neighbour of the point's (MEASURED
        KPHX 33.436010,-112.008039: a lot behind a wall drawn 0.7 m down to the yard before it,
        round the wall's end)."""
        k, d, off = self.nearest(xy)
        on = (d < _AT_WALL_M) & (off > np.minimum(0.5 * self.thick[k], past)) & (
            self.high[k] - self.low[k] > 1.0)
        return np.where(on, 0.5 * (self.low[k] + self.high[k]) + self.moved(planar)[k], np.nan)

    def blind_survey(self, xy, z) -> np.ndarray:
        """Where the survey ``z`` says nothing about what stands above a wall: at the wall,
        and behind it, as far as its step is smeared, where it reads the lower half."""
        k, d, off = self.nearest(xy)
        return (d < _AT_WALL_M) | ((off > 0.0) & (d < self.smear()[k])
                                   & (z < 0.5 * (self.low + self.high)[k]))

    def end_bars(self, planar) -> list[shapely.LineString]:
        """A bar across the middle of each end face of the walls in the map ``planar``, in
        line with the wall: from the front of one to its back round its end leads over it
        (MEASURED KBIL 45.802252,-108.539331: a lot tied to the street 2.7 m under it at both
        ends of a wall; the pavement behind a wall keeps its height there)."""
        xy, out = planar.vertices, []
        for f in planar.faces.values():
            for ring in (f.ring, *f.holes) if f.ref.startswith(WALL_BODY_REF) else ():
                p = np.array([xy[v].xy for v in planar.ring_vertices(ring)])
                k, behind = self.behind(p)
                for i in np.flatnonzero(behind != np.roll(behind, -1)):
                    mid = 0.5 * (p[i] + p[(i + 1) % len(p)])
                    along = _END_BAR_M * self.toward[k[i]][::-1] * (-1.0, 1.0)
                    out.append(shapely.LineString([mid - along, mid + along]))
        return out

    @_ft.cached_property
    def thick(self) -> np.ndarray:
        return np.einsum("ij,ij->i", self.back - self.front, self.toward)

    @_ft.cached_property
    def ends(self) -> np.ndarray:
        """The stations where a wall stops: none goes on within 1.5 m on one side, and it
        turns no corner into another wall there (nobody walks round it, the ground neither)."""
        n, out = len(self), np.zeros(len(self), bool)
        for k, near in enumerate(cKDTree(self.front).query_ball_point(self.front, 1.5)):
            along = (self.front[near] - self.front[k]) @ (-self.toward[k][1], self.toward[k][0])
            out[k] = not (along > 0.2).any() or not (along < -0.2).any()
        k = np.flatnonzero(out)
        for i, *near in zip(k, self._tree.query_ball_point(self.front[k], 1.5),
                            self._tree.query_ball_point(self.back[k], 1.5), strict=True):
            on = np.array([q for some in near for q in some]) % n
            out[i] = not (np.abs(self.toward[on] @ self.toward[i]) < 0.7).any()
        return out

    @_ft.cached_property
    def slopes(self) -> np.ndarray:
        """How far before a wall's end the high ground may start down, at most (4B): a third
        of the wall, so that what is between the two slopes of a short one stands whole."""
        return STATION_M * np.bincount(self.wall)[self.wall] / 3.0

    def smear(self) -> np.ndarray:
        """How far behind each station the survey is ground again: twice the wall's height."""
        return 2.0 * np.clip(self.top - self.low, 1.5, 8.0)

    def past_smear(self, sample: _t.Callable, here: np.ndarray | None = None) -> _t.Callable:
        """``sample`` (the survey) read past the step it smears at a wall: behind one no lower
        than twice its height back, in front no higher than as far off, between the wall's
        low ground and half a metre over its top (``here``: what the points read now)."""
        def past(xs, ys):
            q = np.c_[np.asarray(xs, float), np.asarray(ys, float)]
            z = np.array(sample(*q.T) if here is None else here, float)
            k, d, off = self.nearest(q)
            back = off > 0.5 * self.thick[k]
            off = np.where(back, off - self.thick[k], -off)
            reach = self.smear()[k]
            near = np.flatnonzero((off < reach) & (d <= np.maximum(off, 0.0) + 1.0))
            if len(near):
                k, back = k[near], back[near]
                go = (reach - off)[near] * np.where(back, 1.0, -1.0)
                there = np.clip(np.asarray(sample(*(q[near] + go[:, None] * self.toward[k]).T),
                                           float), self.low[k], self.top[k] + SHEET_M)
                z[near] = np.where(np.isfinite(there), np.where(
                    back, np.fmax(z[near], there), np.fmin(z[near], there)), z[near])
            return z
        return past

    def lengths(self) -> dict[int, float]:
        """The metres of each wall."""
        out = {}
        for w in np.unique(self.wall):
            at = self.front[self.wall == w]
            out[int(w)] = STATION_M * len(np.unique(np.round(at / STATION_M), axis=0))
        return out


# ── reading them ───────────────────────────────────────────────────────

class _Columns(_t.NamedTuple):
    """The upright faces of the models as columns: a place, the way the face's normal
    points (INTO the solid: the file's faces run clockwise seen from outside), foot, top."""

    at: np.ndarray
    normal: np.ndarray
    foot: np.ndarray
    top: np.ndarray
    group: np.ndarray


def _columns(tris: np.ndarray, group: np.ndarray) -> _Columns:
    """The columns of upright triangles on the lattice of :data:`STATION_M` (of x where a
    face runs along x, else of y), as high as they are there; courses that stand on one another
    are one column, a beam over an open space is another."""
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])[:, :2]
    size = np.hypot(*n.T)
    ok = size > 1e-9
    n = np.divide(n, size[:, None], out=np.zeros_like(n), where=ok[:, None])
    t = np.c_[-n[:, 1], n[:, 0]]
    s = np.einsum("kij,kj->ki", tris[:, :, :2], t)
    off = np.einsum("kij,kj->ki", tris[:, :, :2], n).mean(1)
    # (its edges, to read it at each station: MEASURED KPHX, one triangle of a sloping track
    # 205 m long was a wall from the ground up along all of it)
    a, b = s, np.roll(s, -1, 1)
    za, zb = tris[:, :, 2], np.roll(tris[:, :, 2], -1, 1)
    axis = np.where(np.abs(t[:, 0]) >= np.abs(t[:, 1]), 0, 1)
    out = []
    for ax in (0, 1):
        i = np.flatnonzero(ok & (axis == ax) & (np.ptp(s, axis=1) > 0.05))
        ends = off[i, None] * n[i, ax, None] + np.c_[s[i].min(1), s[i].max(1)] * t[i, ax, None]
        first = np.ceil(ends.min(1) / STATION_M - 1e-9).astype(int)
        count = np.maximum(np.floor(ends.max(1) / STATION_M + 1e-9).astype(int) - first + 1, 0)
        k = np.repeat(i, count)
        step = np.arange(len(k)) - np.repeat(np.cumsum(count) - count, count)
        x = (np.repeat(first, count) + step) * STATION_M
        along = (x - off[k] * n[k, ax]) / t[k, ax]
        with np.errstate(divide="ignore", invalid="ignore"):
            share = (along[:, None] - a[k]) / (b - a)[k]
        z = np.where((share > -1e-6) & (share < 1.0 + 1e-6), za[k] + share * (zb - za)[k], np.nan)
        on = np.isfinite(z).any(1)
        k, z = k[on], z[on]
        out.append((off[k, None] * n[k] + along[on, None] * t[k], n[k], np.nanmin(z, 1),
                    np.nanmax(z, 1), group[k]))
    at, n, foot, top, group = (np.concatenate(q) for q in zip(*out, strict=True))
    if not len(at):
        return _Columns(at, n, foot, top, group)
    way = np.round(np.arctan2(n[:, 1], n[:, 0]) / (np.pi / 8.0)).astype(int) % 16
    _u, of = np.unique(np.c_[np.round(at / 0.05).astype(np.int64), way], axis=0,
                       return_inverse=True)
    order = np.lexsort((foot, of.ravel()))
    of, foot, top = of.ravel()[order], foot[order], top[order]
    apart = 1.0 + np.ptp(np.r_[foot, top])              # (the peaks of one place alone)
    peak = np.maximum.accumulate(top + of * apart) - of * apart
    first = np.flatnonzero(np.r_[True, (of[1:] != of[:-1]) | (foot[1:] > peak[:-1] + COURSE_M)])
    one = order[first]
    return _Columns(at[one], n[one], foot[first], np.maximum.reduceat(top, first), group[one])


def _lifted(faces: tuple[np.ndarray, np.ndarray], lies: _t.Mapping[int, float]) -> _Columns:
    """The columns of the upright ``faces`` as high as each structure ``lies``."""
    c = _columns(np.asarray(faces[0], float), np.asarray(faces[1], int))
    if not len(c.at):
        return c
    of, at = np.unique(c.group, return_inverse=True)
    lift = np.array([lies.get(int(g), 0.0) for g in of])[at.ravel()]
    c = c._replace(foot=c.foot + lift, top=c.top + lift)
    return _Columns(*(q[c.top - c.foot >= TALL_M] for q in c))


class _Levels:
    """The author's plan and ours at grade before any wall."""

    def __init__(self, surfaces: _t.Sequence[Surface]):
        self.surfaces = surfaces
        self._tree = shapely.STRtree([s.polygon for s in surfaces])

    def at(self, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """``(height, plan)`` at points, nan and -1 where none lies."""
        q = xy.reshape(-1, 2)
        z, on = np.full(len(q), np.nan), np.full(len(q), -1)
        i, j = self._tree.query(shapely.points(q), predicate="within")
        on[i] = j
        for j in np.unique(on[on >= 0]):
            z[on == j] = self.surfaces[int(j)].at(q[on == j])
        return z.reshape(xy.shape[:-1]), on.reshape(xy.shape[:-1])


def _inside(way: np.ndarray, top: np.ndarray) -> np.ndarray:
    """Per gap between faces in a row, is it inside a solid: a front face (``way``) before it
    and the back face of the same height that closes it after it, whatever lower or higher
    face stands between them (KPHX 33.434670,-112.003379: a ramp's parapet in a wall)."""
    within = np.zeros(max(len(way) - 1, 0), bool)
    open_: list[int] = []
    for i, front in enumerate(way):
        if front:
            open_.append(i)
            continue
        same = [k for k in open_ if abs(top[k] - top[i]) < 0.1]
        if same:
            within[same[-1]:i] = True
            open_.remove(same[-1])
    return within


class _Drawn:
    """What is drawn on the ground round the walls, each thing at a level of its own: the
    author's plans and ours at grade (``surfaces``), and ``ours``, ``(polygon, role)``: aircraft
    pavement, roads and other pavement, at the survey read inside them."""

    def __init__(self, surfaces: _t.Sequence[Surface], ours: _t.Sequence[tuple], dem, law):
        self.dem, self.surfaces = dem, surfaces
        cells = [(p, 0 if role_side(law, role) == "airside" else 1 if role in ROAD_ROLES else 2)
                 for p, role in ours]
        self.stated = len(surfaces)
        self.kind = np.array([k for _p, k in cells], int)
        self.pad = np.array([s.pad for s in surfaces] + [False] * len(cells), bool)
        #: what has a height of its own, and is no ramp or no lot: a level pad of ours, and
        #: pavement of aircraft or a road, which comes to it
        self.flat = np.array([s.pad and np.ptp(s.faces[:, :, 2]) < RIM_M for s in surfaces] +
                             [False] * len(cells), bool)
        self.runs_on = np.array([False] * len(surfaces) + [
            k == 0 or k == 1 and role != "groundside_pavement"
            for k, (_p, role) in zip((k for _p, k in cells), ours, strict=True)], bool)
        self.drew = np.array([s.ours and not s.pad for s in surfaces] + [False] * len(cells), bool)
        self.polys = np.array([*(s.polygon for s in surfaces), *(p for p, _k in cells)], object)
        self.tree = shapely.STRtree(self.polys)

    def air(self, j: np.ndarray) -> np.ndarray:
        """Is it aircraft pavement (``j``: things, -1 for none)."""
        return np.r_[self.kind, -1][np.maximum(j - self.stated, -1)] == 0

    def both_air(self, b: WallBodies) -> np.ndarray:
        """The stations in the middle of aircraft pavement: with it on both sides (no strip of an
        apron a wall cut off, KBIL 45.804077,-108.535735: 1 m behind one) and through them (KBIL
        45.803846,-108.542063: two aprons 1.2 m apart in height, a gap along the wall)."""
        air = self.tree.geometries[self.stated:][self.kind == 0]
        out = np.ones(len(b), bool)
        for xy in (b.front - 0.4 * b.toward, b.back + 0.4 * b.toward, (b.front + b.back) / 2.0,
                   b.front - PAST_M * b.toward, b.back + PAST_M * b.toward):
            on = np.zeros(len(b), bool)
            on[shapely.STRtree(air).query(shapely.points(xy), predicate="within")[0]] = True
            out &= on
        return out

    def covered(self, b: WallBodies, taken) -> np.ndarray:
        """The stations with nothing drawn on one side because a deck of his is over it (in
        ``taken``): no open ground (KPHX 33.434884,-111.992254, a cut between two bridges)."""
        out = np.zeros(len(b), bool)
        for xy, way in ((b.front, -1.0), (b.back, 1.0)):
            q = (xy[:, None] + way * np.array([0.5, 1.5, 3.0])[:, None] * b.toward[:, None])
            bare = np.ones(q.shape[0] * 3, bool)
            bare[self.tree.query(shapely.points(q.reshape(-1, 2)), predicate="within")[0]] = False
            under = shapely.contains_xy(taken, q[..., 0], q[..., 1])
            out |= (under & bare.reshape(-1, 3)).sum(1) >= 2
        return out & b.alone

    def runs(self, at: np.ndarray, way: np.ndarray, reach: np.ndarray, back: np.ndarray
             ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """``(column, thing, from and to along way, its level at both ends: the lowest and the
        highest there)`` of what a line across each column meets, in order: one kind of ours
        that goes on in the next cell is one thing.  A level of ours is read as far as ``back``
        from its edge, past what the survey smears there, never past other than ours."""
        ray = shapely.linestrings(np.stack([at - reach[:, None] * way, at + reach[:, None] * way], 1))
        i, j = self.tree.query(ray, predicate="intersects")
        piece, of = shapely.get_parts(shapely.intersection(ray[i], self.polys[j]), return_index=True)
        long = shapely.length(piece) > SLIVER_M
        piece, i, j = piece[long], i[of[long]], j[of[long]]
        x = np.sort(np.stack([np.einsum("ij,ij->i", shapely.get_coordinates(
            shapely.get_point(piece, e)) - at[i], way[i]) for e in (0, -1)], 1), axis=1)
        order = np.lexsort((x[:, 0], i))
        i, j, x = i[order], j[order], x[order]
        ours, kind = j >= self.stated, np.r_[self.kind, -1][
            np.maximum(j - self.stated, -1)]
        on = (i[1:] == i[:-1]) & ours[1:] & ours[:-1] & (x[1:, 0] - x[:-1, 1] < 0.05)
        first = np.flatnonzero(np.r_[True, ~(on & (kind[1:] == kind[:-1]))][:len(i)])
        if not len(first):
            return i, j, x, np.zeros((0, 2, 2))
        chain = np.cumsum(np.r_[True, ~on])
        whole = np.stack([np.minimum.reduceat(x[:, 0], np.unique(chain, return_index=True)[1]),
                          np.maximum.reduceat(x[:, 1], np.unique(chain, return_index=True)[1])], 1)
        whole = whole[chain[first] - 1]
        x = np.c_[x[first, 0], np.maximum.reduceat(x[:, 1], first)]
        i, j, ours = i[first], j[first], ours[first]
        z = np.empty((len(i), 2, 2))
        for e, sign in ((0, 1.0), (1, -1.0)):
            deep = np.abs(whole[:, 1 - e] - x[:, e])
            cut = np.abs(whole[:, 1 - e]) > reach[i] - 0.1          # (it goes on past the line)
            deep = np.where(cut, back[i], np.minimum(back[i], 0.75 * deep))
            q = (x[:, e, None] + sign * deep[:, None] * np.array([0.25, 0.5, 0.75, 1.0]))
            q = at[i][:, None] + q[..., None] * way[i][:, None]
            got = np.asarray(self.dem.z_many(*q[ours].reshape(-1, 2).T), float).reshape(-1, 4)
            z[ours, e] = np.c_[got.min(1), got.max(1)] if len(got) else z[ours, e]
            inside = np.minimum(0.1, np.diff(x, axis=1)[:, 0] / 2.0)
            q = at[i] + (x[:, e] + sign * inside)[:, None] * way[i]
            for k in np.unique(j[~ours]):
                m = j == k
                z[m, e] = self.surfaces[int(k)].at(q[m])[:, None]
        return i, j, x, z


def _grounds(i: np.ndarray, x: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, ...]:
    """What goes on at one level along a line is one ground (:meth:`_Drawn.runs`): the ground
    of each run; from where to where each goes; how much higher what is next to it is there."""
    level = z.mean(2)
    new = np.r_[True, (i[1:] != i[:-1]) | (x[1:, 0] - x[:-1, 1] > ONE_WALL_M + 0.2)
                | (np.abs(level[1:, 0] - level[:-1, 1]) > RIM_M)]
    first, of = np.flatnonzero(new), np.cumsum(new) - 1
    last = np.r_[first[1:], len(i)] - 1
    a, b = last[:-1], first[1:]
    turn = np.where((i[a] == i[b]) & (x[b, 0] - x[a, 1] <= ONE_WALL_M + 0.2),
                    level[b, 0] - level[a, 1], 0.0)
    return of, np.stack([x[first, 0], np.maximum.reduceat(x[:, 1], first)], 1), np.stack(
        [np.r_[0.0, -turn], np.r_[turn, 0.0]], 1)


def _steps(c: _Columns, drawn: _Drawn, storey: float) -> dict[str, np.ndarray]:
    """THE STEPS KNOWN BESIDE THE COLUMNS: on the line across each, either way round, where low
    ground ends and higher begins within :data:`NEAR_M` of each other and of the face, the
    nearest one.  Where nothing is drawn on one of the two sides its ground is the survey past
    what a wall smears there (owner 2026-12-29, 1B), and differs by :data:`ALONE_RIM_M`; with
    nothing on either there is none.  ``weak``: it differs by less, or two drawn levels cross on
    their way along a wall, or the column's foot hangs over the low ground: a wall only beside
    more of it that is one (:func:`read`).  Kept are the steps the column could hide."""
    back = 2.0 * np.clip(c.top - c.foot, 1.5, 8.0)
    i, j, x, z = drawn.runs(c.at, c.normal, NEAR_M + back, back)
    if not len(i):
        return {}
    # (a strip over both its sides and no wider than a wall is the plan of one, not ground: KPHX
    # 33.434768,-111.998087, 1 m of a terrace's floor in Terminal 4's back wall)
    of, ground, turn = _grounds(i, x, z)
    plan = ((np.diff(ground, axis=1)[:, 0] < ONE_WALL_M + 0.1) & (turn < -RIM_M).all(1))[of]
    i, j, x, z = i[~plan], j[~plan], x[~plan], z[~plan]
    # (the gaps before, between and after the runs of each column)
    left = np.r_[np.arange(len(i)), np.flatnonzero(np.r_[True, i[1:] != i[:-1]])]
    before = np.arange(len(left)) >= len(i)
    col = i[left]
    right = np.where(before, left, left + 1)
    right = np.where(right < len(i), right, -1)
    right = np.where((right >= 0) & (i[right] == col), right, -1)
    left = np.where(before, -1, left)
    of, ground, turn = _grounds(i, x, z)
    rows = []
    for sign, lo, hi in ((1.0, left, right), (-1.0, right, left)):
        a, b = (1, 0) if sign > 0 else (0, 1)
        ends = np.where(lo < 0, -np.inf, sign * x[lo, a])
        begins = np.where(hi < 0, np.inf, sign * x[hi, b])
        ok = (begins >= -NEAR_M) & (ends <= back[col])
        no_high = (hi < 0) | (begins - np.maximum(ends, 0.0) > NEAR_M + THICK_M)
        no_low = (lo < 0) | (ends < -NEAR_M)
        ok &= ~(no_low & (no_high | (begins < 0.0)))
        since = np.where(turn[of[lo], 1 - a] < 0.0, -np.inf, sign * ground[of[lo], 1 - a])
        until = np.where(turn[of[hi], 1 - b] < -RIM_M, sign * ground[of[hi], 1 - b], np.inf)
        # (open ground past low ground that goes on behind the wall is not what it holds: KPHX
        # 33.435912,-111.992443, a cut between two bridges)
        ok &= (ends < APART_AT_M) | (since < 0.0) & ~no_high
        way = sign * c.normal[col]
        low = np.where(no_low, np.nan, z[lo, a, 0])
        high = np.where(no_high, np.nan, z[hi, b, 1])
        for side, m, s in ((low, no_low & ok, -1.0), (high, no_high & ok, 1.0)):
            side[m] = drawn.dem.z_many(*(c.at[col] + s * back[col, None] * way)[m].T)
        ends, begins = np.where(no_low, -np.inf, ends), np.where(no_high, np.inf, begins)
        lo, hi = np.where(no_low, -1, j[lo]), np.where(no_high, -1, j[hi])
        rise, one = high - low, no_low | no_high
        weak = rise < np.where(one, ALONE_RIM_M, RIM_M)
        ok &= (rise > np.where(one, RIM_M, 0.0)) & (~weak | one | (
            np.minimum(lo, hi) < drawn.stated)) & ~(
                drawn.air(lo) & drawn.air(hi) & (begins - ends < 0.1))
        far = np.maximum(np.maximum(-begins, ends), 0.0)
        rows.append(dict(col=col[ok], way=way[ok], low=low[ok], high=high[ok], ends=ends[ok],
                         begins=begins[ok], lo=lo[ok], hi=hi[ok], weak=weak[ok], since=since[ok],
                         until=until[ok],
                         sign=np.full(int(ok.sum()), sign), cost=(
                             1e3 * weak + NEAR_M * one + far)[ok]))
    w = {k: np.concatenate([r[k] for r in rows]) for k in rows[0]}
    order = np.lexsort((w["cost"], w["sign"], w["col"]))
    same = (w["col"][order][1:] == w["col"][order][:-1]) & (
        w["sign"][order][1:] == w["sign"][order][:-1])
    w = {k: v[order[np.r_[True, ~same][:len(order)]]] for k, v in w.items()}
    foot, top, rise = c.foot[w["col"]], c.top[w["col"]], w["high"] - w["low"]
    # (a wall in panels stands on steps: KMSO 46.919956,-114.084857, 0.9 m over our ground)
    w["weak"] = w["weak"] | (foot > w["low"] + FOOT_M)
    ok = (top >= w["low"] + RIM_M) & (
        foot <= w["high"] - np.minimum(RIM_M, rise))
    # (at the survey, or a pad of ours at grade beside what is: it comes to a building's front;
    # and pavement of aircraft or roads to a level one whatever stands there, KPHX
    # 33.436312,-111.993698, a 2 m screen between Terminal 4's floor and its apron; no ramp's)
    low_read, high_read = ((k < 0) | (k >= drawn.stated) for k in (w["lo"], w["hi"]))
    flat, comes = np.r_[drawn.flat, False], np.r_[drawn.runs_on, False]
    ok &= ~((flat[w["lo"]] & comes[w["hi"]] | flat[w["hi"]] & comes[w["lo"]]) & (rise < storey))
    w["drew"] = np.r_[drawn.drew, False][w["lo"]]
    w["comes"] = (low_read | np.r_[drawn.pad, False][w["lo"]] & high_read) & (rise < storey)
    return {k: v[ok] for k, v in w.items()}


def _reaches(at: np.ndarray, way: np.ndarray) -> np.ndarray:
    """How long the row of points is each of ``at`` stands in, across ``way``."""
    if not len(at):
        return np.zeros(0)
    i, j = cKDTree(at).query_pairs(2.0 * STATION_M, output_type="ndarray").reshape(-1, 2).T
    k = np.einsum("ij,ij->i", way[i], way[j]) > 0.9
    _n, of = connected_components(coo_matrix((np.ones(k.sum()), (i[k], j[k])), shape=(
        len(at),) * 2), directed=False)
    size = np.zeros(len(at))
    for axis in np.eye(2):
        lo, hi = np.full(len(at), np.inf), np.full(len(at), -np.inf)
        np.minimum.at(lo, of, at @ axis)
        np.maximum.at(hi, of, at @ axis)
        size = np.hypot(size, np.maximum(hi - lo, 0.0))
    return size[of]


def _hidden(c: _Columns, w: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """ONE WALL HIDES A STEP (``w``: :func:`_steps`): the first face at the end of the low
    ground or past it, else the last before that; faces under :data:`ONE_WALL_M` apart, or of
    one solid, are one wall, ``near`` to ``far`` of the column, as high as its highest.  Where
    that is lower than the ground it holds and a taller one stands behind it in the same step,
    both do, and a shelf lies between at the first one's top (3B)."""
    at, n = c.at[w["col"]], len(w["col"])
    near, far, top, holds = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n, bool)
    for q, js in enumerate(cKDTree(c.at).query_ball_point(at, THICK_M + 0.05)):
        js, way = np.asarray(js), w["way"][q]
        d, turn = c.at[js] - at[q], c.normal[js] @ way
        off = d @ way
        on = (np.abs(d @ (-way[1], way[0])) < 0.36) & (np.abs(turn) > 0.94) & (
            c.foot[js] <= w["high"][q] - RIM_M) & (c.top[js] >= w["low"][q] + RIM_M) | (
            js == w["col"][q])
        order = np.argsort(off[on], kind="stable")
        js, off, turn = js[on][order], off[on][order], turn[on][order]
        me = int(np.flatnonzero(js == w["col"][q])[0])
        apart = np.diff(off) >= ONE_WALL_M
        for gap in (np.flatnonzero(apart & ~_inside(turn > 0.0, c.top[js])), np.flatnonzero(apart)):
            a = gap[gap < me].max() + 1 if (gap < me).any() else 0
            b = gap[gap >= me].min() if (gap >= me).any() else len(off) - 1
            if off[b] - off[a] < THICK_M + 0.05:    # (else a block, KMRY 36.591480,-121.857350)
                break
        near[q], far[q], top[q] = off[a], off[b], c.top[js[a:b + 1]].max()
        # (low ground that ends well behind it lies before it too, and not behind a building's
        # back; and the high ground goes on behind it)
        holds[q] = (w["ends"][q] < off[b] + APART_AT_M or w["since"][q] < off[a] - SHEET_M / 2.0
                    and (turn[a:b + 1] > 0.0).any()) and (
            w["until"][q] > off[b] + ONE_WALL_M)
    # (a building's front stands over the ground, and what is before it comes to its level:
    # KMSO 46.925078,-114.091757, 124 m of a hangar's fronts, 1.1 m under the survey)
    ok = holds & ~(w["comes"] & (top > w["high"] + TOP_M))
    # (nor is what stands about in a yard its end: a pier, a hut)
    ok &= (w["ends"] <= far + APART_AT_M) | (_reaches(at, w["way"]) >= ALONE_M)
    w, at, near, far, top = {k: v[ok] for k, v in w.items()}, at[ok], near[ok], far[ok], top[ok]
    n, mine = len(at), cKDTree(at)
    high, keep = w["high"].copy(), np.zeros(n, bool)
    ends = np.where(np.isfinite(w["ends"]), w["ends"], -NEAR_M)
    reach = np.maximum(np.abs(ends), np.where(np.isfinite(w["begins"]), np.abs(w["begins"]), 0.0))
    for q, js in enumerate(mine.query_ball_point(at, reach + 2.0 * THICK_M + NEAR_M)):
        js, way = np.asarray(js), w["way"][q]
        d = at[js] - at[q]
        x = d @ way
        same = (np.abs(d @ (-way[1], way[0])) < 0.36) & (w["way"][js] @ way > 0.94) & (
            np.isfinite(w["ends"][js]) == np.isfinite(w["ends"][q])) & (
            np.abs(ends[js] + x - ends[q]) < 0.4) | (js == q)
        js, x = js[same], x[same]
        # (low ground of ours we drew round what stands there: it ends at the first wall.  KPHX
        # 33.436148,-111.999673: road level ran on 11 to 21 m behind Terminal 4's back wall)
        past = (x >= ends[q] - ONE_WALL_M) | w["drew"][q]
        first = np.flatnonzero(past)[x[past].argmin()] if past.any() else x.argmax()
        first, x0 = js[first], x[first]
        keep[q] = near[q] - 0.05 <= x0 <= far[q] + 0.05
        lower = top[first] < w["high"][q] - RIM_M
        if lower and not keep[q]:
            keep[q] = top[q] >= w["high"][q] - TOP_M and near[q] > x0 + ONE_WALL_M and not (
                (x > x0 + far[first] + 0.05) & (x < near[q] - 0.05)
                & (top[js] >= w["high"][q] - TOP_M)).any()
        elif lower and (top[js[x > far[q] + ONE_WALL_M]] >= w["high"][q] - TOP_M).any():
            high[q] = top[q]
    high = np.where(w["hi"] < 0, np.minimum(high, top), high)
    return dict(at=at, toward=w["way"], near=near, far=far, low=w["low"], high=high,
                foot=c.foot[w["col"]], top=top, group=c.group[w["col"]],
                before=np.maximum(near - w["begins"], 0.0), past=np.maximum(w["ends"] - far, 0.0),
                alone=(w["lo"] < 0) | (w["hi"] < 0), weak=w["weak"], keep=keep)


def _over_gaps(c: _Columns, w: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """``w`` and the stretches between two of its walls on one line where the model's face
    goes on from one to the other: behind it ground of ours ran on further than a step is
    looked for (KPHX 33.436163,-111.997766: road level went 24 m out through 9 m of Terminal
    4's back wall, as pits in the apron)."""
    mid = w["at"] + ((w["near"] + w["far"]) / 2.0)[:, None] * w["toward"]
    tree, faces, made = cKDTree(mid), cKDTree(c.at), [w]
    for k, js in enumerate(tree.query_ball_point(mid, GAP_M)):
        way, js = w["toward"][k], np.asarray(js)
        d = mid[js] - mid[k]
        on = (w["toward"][js] @ way > 0.98) & (np.abs(d @ way) < 0.5) & (
            np.abs(w["low"][js] - w["low"][k]) < SAME_LEVEL_M)
        along = np.array([-way[1], way[0]])
        t = (d @ along)[on]
        if not (t > 0.2).any() or t[t > 0.2].min() < 2.5 * STATION_M:
            continue
        m, far = js[on][np.where(t > 0.2, t, np.inf).argmin()], t[t > 0.2].min()
        share = np.arange(STATION_M, far - 0.25, STATION_M)[:, None] / far
        at = mid[k] + share * (mid[m] - mid[k])
        half = 0.5 * max(w["far"][k] - w["near"][k], SHEET_M) + 0.3
        stands = [any(abs((c.at[i] - q) @ along) < 0.36 and abs(c.normal[i] @ way) > 0.94
                      and abs((c.at[i] - q) @ way) < half
                      and c.foot[i] <= w["low"][k] + FOOT_M and c.top[i] >= w["low"][k] + TALL_M
                      for i in near) for q, near in zip(
                          at, faces.query_ball_point(at, half + 0.4), strict=True)]
        if np.mean(stands) > 0.9:
            got = {q: np.repeat(v[k:k + 1], len(at), axis=0) for q, v in w.items()}
            ends = {q: v[k] + share[:, 0] * (v[m] - v[k]) for q, v in w.items()
                    if q in ("low", "high", "top", "foot")}
            thick = got["far"] - got["near"]
            made.append({**got, **ends, "at": at, "near": -thick / 2.0, "far": thick / 2.0,
                         "past": np.full(len(at), GAP_M)})
    return {k: np.concatenate([m[k] for m in made]) for k in w}


def _faced(w: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """The points on the front and the back face: a sheet's back is set behind its front,
    as far as the wall is thick next to it where a face is missing for a stretch."""
    front = w["at"] + w["near"][:, None] * w["toward"]
    thick = w["far"] - w["near"]
    solid, wide = thick >= SHEET_FROM_M, thick.copy()
    for q, js in enumerate(cKDTree(front).query_ball_point(front, 1.6)):
        if solid[q]:
            continue
        js = [t for t in js if solid[t] and w["toward"][t] @ w["toward"][q] > 0.98]
        wide[q] = np.median(thick[js]) if len(js) >= 3 else SHEET_M
    return front, front + wide[:, None] * w["toward"]


def _edges(levels: _Levels) -> _t.Iterator[tuple]:
    """``(surface, points, the way out of it there, its height)`` along each ring of the
    surfaces, half a metre apart."""
    for s in levels.surfaces:
        for ring in _rings(shapely.geometry.polygon.orient(s.polygon)):
            c = np.asarray(shapely.segmentize(ring, STATION_M).coords)
            d = np.diff(c, axis=0)
            size = np.hypot(*d.T)
            m = size > 0.05
            if m.any():
                at, out = (c[:-1] + d / 2.0)[m], (np.c_[d[:, 1], -d[:, 0]] / size[:, None])[m]
                yield s, at, out, s.at(at - 0.02 * out)


def _bare_steps(levels: _Levels, crossings, covered, law) -> dict[str, np.ndarray]:
    """The places where two pieces of the author's own open-air ground meet at two levels, half
    a metre apart, a model or none, ``shell_rim_ground_m`` apart.  Two structures he drew level
    with each other have none between them: what parts them is what each is lifted by.  None at
    ``crossings`` -- a mapped road runs over the edge, a bridge comes down, or he has two
    levels meet -- and none that is ``covered`` by aircraft pavement (KPHX 33.436270,-111.998416,
    pits in an apron).  The gap is on the low side; a road down there keeps its width, and the
    gap is on the high side."""
    least = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    for g in (crossings, covered):
        shapely.prepare(g)
    # (a pad of ours is a floor of a model: KMSO 46.920212,-114.085131, its ramp and its hall)
    lifts, driven = (np.array([getattr(s, k) for s in levels.surfaces]) for k in ("lift", "road"))
    ours = np.array([s.ours and not s.pad for s in levels.surfaces])
    got: dict[str, list] = collections.defaultdict(list)
    for s, at, out, here in _edges(levels):
        if s.ours and not s.pad:
            continue
        z, on = levels.at(at[:, None] + np.array([0.05, 0.3])[:, None] * out[:, None])
        first = np.where(on[:, 0] >= 0, 0, 1)
        row = np.arange(len(at))
        z, on = z[row, first], on[row, first]
        rise = z - here
        drawn = rise - (lifts[on] - s.lift)
        k = (on >= 0) & ~ours[on] & (np.abs(rise) >= least) & (np.abs(drawn) >= least) & (
            ~shapely.contains_xy(crossings, at) & ~shapely.contains_xy(covered, at))
        up = (rise > 0.0)[k]
        got["near"].append(np.where(np.where(up, s.road, driven[on[k]]), 0.0, -SHEET_M))
        got["toward"].append(np.where(up[:, None], out[k], -out[k]))
        got["at"].append(at[k])
        got["low"].append(np.minimum(z, here)[k])
        got["high"].append(np.maximum(z, here)[k])
        got["group"].append(np.full(int(k.sum()), s.structure))
    if not got:
        return {}
    out = {k: np.concatenate(v) for k, v in got.items()}
    nothing = np.zeros(len(out["at"]))
    return dict(out, far=nothing, foot=out["low"], top=out["high"], before=nothing, past=nothing,
                alone=nothing > 0, weak=nothing > 0, keep=nothing == 0)


def _joined(b: WallBodies) -> WallBodies:
    """One station per place (a front and a back face give the same one; a model's before a
    bare step's), those next to one another joined into walls; what is no wall is dropped."""
    order = np.lexsort((-b.thick, b.weak, ~b.drawn))
    b = b.take(order)
    gone = np.zeros(len(b), bool)
    for i, j in sorted(cKDTree(b.front).query_pairs(0.2)):
        if not gone[i] and b.toward[i] @ b.toward[j] > 0.9:
            gone[j] = True
    bare = np.flatnonzero(~b.drawn)
    if b.drawn.any() and len(bare):
        # (a step a model stands at is that wall's, one past its end is not: KMSO
        # 46.920122,-114.085037, 2.7 m of a ramp's wall with none)
        held, at = b.take(np.flatnonzero(b.drawn)), (b.front[bare] + b.back[bare]) / 2.0
        d, k = held._tree.query(at)
        k %= len(held)
        off, way = at - held.front[k], held.toward[k]
        gone[bare[(d < THICK_M) & (np.abs(np.einsum("ij,ij->i", way, b.toward[bare])) > 0.7) & (
            np.abs(off[:, 0] * way[:, 1] - off[:, 1] * way[:, 0]) < STATION_M)]] = True
    b = b.take(np.flatnonzero(~gone))
    pairs = cKDTree(b.front).query_pairs(2.0, output_type="ndarray").reshape(-1, 2)
    i, j = pairs.T
    d = b.front[j] - b.front[i]
    dist, turn = np.hypot(*d.T), np.einsum("ij,ij->i", b.toward[i], b.toward[j])
    off = np.abs(np.einsum("ij,ij->i", d, b.toward[i]))
    level = (np.abs(b.low[i] - b.low[j]) < 1.0) & (np.abs(b.high[i] - b.high[j]) < 1.2)
    pairs = pairs[level & (b.drawn[i] == b.drawn[j]) & (
        (turn > 0.94) & (dist < 0.8) & (off < 0.45)
        | (turn > 0.98) & (dist < 2.0) & (off < 0.15)
        | (turn > -0.2) & (turn <= 0.94) & (dist < 1.0))]
    _n, wall = connected_components(coo_matrix(
        (np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(b),) * 2), directed=False)
    good = STATION_M * np.bincount(wall)[wall] >= SHORT_M if len(b) else np.zeros(0, bool)
    new = np.cumsum(good) - 1
    return _dc.replace(b.take(np.flatnonzero(good)), pairs=new[pairs[good[pairs].all(1)]],
                       wall=np.unique(wall[good], return_inverse=True)[1])


def _gaps(c: _Columns, b: WallBodies) -> np.ndarray:
    """From one wall's end to the next one's on its line, where a model's face that crosses
    the step stands all along: one wall, and the map may have no point there that is on both
    levels (KMSO 46.919961,-114.084870: 3 m of a ramp's floor 3.3 m up)."""
    mid, k = (b.front + b.back) / 2.0, np.flatnonzero(b.ends)
    faces, out = cKDTree(c.at), [np.zeros((0, 2, 2))]
    i, j = k[cKDTree(mid[k]).query_pairs(GAP_M, output_type="ndarray").reshape(-1, 2)].T
    d = mid[j] - mid[i]
    far, off = np.hypot(*d.T), np.abs(np.einsum("ij,ij->i", d, b.toward[i]))
    on = (np.einsum("ij,ij->i", b.toward[i], b.toward[j]) > 0.94) & (far > 2.0 * STATION_M) & (
        off < SHEET_M) & (np.abs(b.low[i] - b.low[j]) < SAME_LEVEL_M) & (
        np.abs(b.high[i] - b.high[j]) < SAME_LEVEL_M) & (
        cKDTree(mid).query((mid[i] + mid[j]) / 2.0)[0] > SHEET_M)
    for i, j, far in zip(i[on], j[on], far[on], strict=True):
        share = np.arange(STATION_M, far - 0.25, STATION_M)[:, None] / far
        low, high = max(b.low[i], b.low[j]), min(b.high[i], b.high[j])
        near = faces.query_ball_point(mid[i] + share * (mid[j] - mid[i]), 0.8)
        if np.mean([any(abs(c.normal[q] @ b.toward[i]) > 0.94 and c.foot[q] < high - RIM_M
                        and c.top[q] > low + RIM_M for q in on) for on in near]) > 0.9:
            out.append(np.stack([mid[i], mid[j]])[None])
    return np.concatenate(out)


#: how far behind a wall what its model draws there is read (``Ground.treads``), and how
#: far apart two walls of one hillside stand
_TREAD_M, _TIER_M = 1.2, 12.0


def _hillsides(b: WallBodies, treads: tuple[np.ndarray, np.ndarray], levels: _Levels, taken,
               lies: _t.Mapping[int, float]) -> np.ndarray:
    """The stations of hillsides a model terraces: of a structure's walls, joined where they
    come within :data:`_TIER_M`, over half end at the ground they hold where the model draws
    it itself (``Ground.treads``), a third of that and more over open ground (KMRY
    36.583645,-121.831428: 261 of 648 m, two mapped roads run over the terraces).  The steps are the
    model's: our ground under all of it is natural and has no wall, what is ``taken`` there
    -- paved, or drawn by the author -- keeps its level as anywhere without a wall (owner
    RULINGS 2026-12-22; KMRY 36.582611,-121.831465: levels and walls of ours under some of
    the terraces were "a patchwork of tunnel trench shapes")."""
    p, who = treads
    # (more than a kerb, and no parapet: KPHX 33.438369,-111.986303)
    holds = np.flatnonzero(b.drawn & (b.top - b.high < TOP_M) & (b.high - b.low > TALL_M))
    drawn = np.flatnonzero(b.drawn)
    if not len(p) or not len(holds):
        return np.zeros(len(b), bool)
    z = p[:, 2] + np.array([lies.get(int(g), 0.0) for g in who])
    behind = b.back[:, None] + np.array([0.1, 0.6, _TREAD_M])[:, None] * b.toward[:, None]
    bare = ((levels.at(behind)[1] < 0) & ~shapely.contains_xy(
        taken, behind[..., 0], behind[..., 1])).all(1)
    ends = np.zeros(len(b), bool)
    for k, near in zip(holds, cKDTree(p[:, :2]).query_ball_point(behind[holds, 2], 0.7),
                       strict=True):
        near = np.asarray(near, int)
        ends[k] = ((who[near] == b.group[k]) & (z[near] > b.low[k] + RIM_M)
                   & (z[near] < b.high[k] + SAME_LEVEL_M)).any()
    near = cKDTree(b.front[drawn]).query_pairs(_TIER_M, output_type="ndarray")
    near = near[b.group[drawn][near[:, 0]] == b.group[drawn][near[:, 1]]]
    _n, of = connected_components(coo_matrix(
        (np.ones(len(near)), tuple(near.T)), shape=(len(drawn),) * 2), directed=False)
    all_, end, open_ = (np.bincount(of, w[drawn]) for w in (b.drawn, ends, ends & bare))
    out = np.zeros(len(b), bool)
    out[drawn] = ((end > 0.5 * all_) & (3.0 * open_ > end))[of]
    if out.any():       # (a step no model stands at in the midst of it is as much its)
        out |= ~b.drawn & (cKDTree(b.front[out]).query(b.front)[0] < NEAR_M)
    return out


def stated_faces(walls: _t.Iterable) -> tuple[np.ndarray, np.ndarray]:
    """``(triangles, structures)`` of the walls the author's file states (``Shape``: a line,
    its top and its foot), as the faces of a model that looks at their low side."""
    tris, who = [np.zeros((0, 3, 3))], [np.zeros(0, int)]
    for s in walls:
        way = 1 if s.low == "right" else -1
        p, z, foot = (np.asarray(q, float)[::way] for q in (s.pts, s.z, s.z2 or s.z))
        a, b = np.c_[p, foot], np.c_[p, z]
        tris.append(np.concatenate([np.stack([a[:-1], b[1:], a[1:]], 1),
                                    np.stack([a[:-1], b[:-1], b[1:]], 1)]))
        who.append(np.full(len(tris[-1]), s.structure))
    return np.concatenate(tris), np.concatenate(who)


def read(faces: tuple[np.ndarray, np.ndarray], surfaces: _t.Sequence[Surface],
         ours: _t.Sequence[tuple], crossings, dem, lies: _t.Mapping[int, float], law,
         covered=_NOTHING, treads: "tuple[np.ndarray, np.ndarray] | None" = None,
         taken=_NOTHING) -> "WallBodies | None":
    """The walls among the upright ``faces`` (``Ground.walls``: triangles, the structure of
    each) that hide a step between two levels of what is drawn beside them, ``surfaces`` and
    ``ours`` (:class:`_Drawn`), and the steps of the author's own no model stands at (module
    doc; ``crossings``, ``covered``: :func:`_bare_steps`).  ``treads``: where a model draws the
    ground behind its wall, and what is ``taken`` there (:func:`_hillsides`)."""
    levels, c, beside = _Levels(surfaces), _lifted(faces, lies), _Drawn(surfaces, ours, dem, law)
    rows = []
    if len(c.at) and (w := _steps(c, beside, storey_m(law))):
        rows.append((_hidden(c, w), True))
    if surfaces:
        rows.append((_bare_steps(levels, crossings, covered, law), False))
    made = []
    for w, drawn in rows:
        if not w or not w["keep"].any():
            continue
        w = {k: v[w["keep"]] for k, v in w.items()}
        w = _over_gaps(c, w) if drawn else w
        front, back = _faced(w)
        n = len(front)
        made.append((WallBodies(
            front, back, w["toward"], w["low"], w["high"], w["foot"], w["top"], w["group"],
            np.full(n, drawn), np.array([lies.get(int(g), 0.0) for g in w["group"]]),
            np.zeros((0, 2), int), np.zeros(n, int), np.zeros(n), w["before"], w["past"],
            w["alone"], w["weak"])))
    if not made:
        return None
    b = _joined(WallBodies(*(np.concatenate([getattr(m, f.name) for m in made])
                             for f in _dc.fields(WallBodies))))
    # (with nothing drawn on one side a short face is no wall, its two end slopes would take
    # the ground between them down: KPHX 33.431605,-112.037542; and two levels that only cross
    # are parted by one no further than on their way there)
    if len(b):
        weak = b.weak | beside.covered(b, taken)
        long, less = (np.bincount(b.wall, w)[b.wall] for w in (np.ones(len(b)), weak))
        good = (~b.alone | (STATION_M * long >= ALONE_M)) & (~weak | (less < 0.5 * long)) & (
            ~beside.both_air(b))
        b = b if good.all() else _joined(b.take(np.flatnonzero(good)))
    if treads is not None and (own := _hillsides(b, treads, levels, taken, lies)).any():
        b = _joined(b.take(np.flatnonzero(~own)))
    return _dc.replace(b, gaps=_gaps(c, b) if len(c.at) else b.gaps, beyond=np.asarray(dem.z_many(
        *(b.back + b.smear()[:, None] * b.toward).T), float)) if len(b) else None


# ── the cut ────────────────────────────────────────────────────────────

@_dc.dataclass
class CutReport:
    """What the cut did, and what :func:`faults` judges."""

    points: int = 0             #: of the walls' edges that ground of ours stands on
    shared: list = _dc.field(default_factory=list)      #: of them on a low and a high face
    #: points of two plans at two levels in a gap of a wall (:func:`_gaps`)
    open: list = _dc.field(default_factory=list)
    pockets: list = _dc.field(default_factory=list)     #: :func:`_pockets` that are left
    folded: int = 0
    lost: dict = _dc.field(default_factory=dict)        #: m2 a pavement that keeps all lost
    off_face: list = _dc.field(default_factory=list)    #: points over 1 cm off a wall's face
    doubles: int = 0            #: pairs of points under ``SAME_M`` apart
    ends: int = 0               #: places where the two sides were parted at a wall
    given: float = 0.0          #: m2 carried to a wall
    cut_off: float = 0.0        #: m2 of low ground that became the level around it
    met: list = _dc.field(default_factory=list)     #: new contacts of aircraft pavement
    needles: list = _dc.field(default_factory=list)     #: triangles thinner than ``HAIR_M``


class _Sides:
    """Which side of a wall a face of the map stands on: by the level it has there, and
    where that is near the middle of the step, by where it lies."""

    def __init__(self, faces, surfaces: _t.Iterable[Surface], walls: WallBodies, dem):
        self.faces, self.walls, self.dem = faces, walls, dem
        self.surfaces = {s.ref: s for s in surfaces}

    def on(self, faces) -> "_Sides":
        """The same of other ``faces``."""
        return _Sides(faces, self.surfaces.values(), self.walls, self.dem)

    def under(self, i: int) -> float:
        """How far the plan of the face ``i`` lies under the survey."""
        at = np.array(self.faces[i][0].representative_point().coords)
        surface = self.surfaces[self.faces[i][1].ref.split("#")[0]]
        return float(self.dem.z_many(*at.T)[0] - surface.at(at)[0])

    def low(self, i: int, xy, k: int | None = None) -> bool:
        """Is the face ``i`` low ground at ``xy``, a point of it, of the wall nearest to it
        (``k``: of the wall this station is of; KPHX 33.436162,-111.996306, a terrace between two
        walls is the high ground of one and the low of the other)."""
        region, at = self.faces[i][1], np.array([xy], float)
        if k is None:
            near, _d, behind = self.walls.nearest(at)
            k = int(near[0])
        else:
            behind = np.einsum("ij,j->i", at - self.walls.front[k], self.walls.toward[k])
        surface = self.surfaces.get(region.ref.split("#")[0])
        if surface is None and region.role in _CUT_ROLES:
            return True
        z = self.dem.z_many(*at.T) if surface is None else surface.at(at)
        up = (float(np.asarray(z, float)[0]) - self.walls.low[k]) / max(
            self.walls.high[k] - self.walls.low[k], RIM_M)
        if abs(up - 0.5) < 0.25:
            return bool(behind[0] < 0.5 * self.walls.thick[k])
        return not up > 0.5


def _runs(walls: WallBodies, tree, polys, back: bool, reach) -> list[list[tuple]]:
    """Per station what a ray from its front (``back``: its back) face away from the wall
    meets within ``reach``: ``(from, to, the face)``, the nearest first."""
    face = walls.back if back else walls.front
    way = walls.toward if back else -walls.toward
    ray = shapely.linestrings(np.stack(
        [face, face + np.broadcast_to(reach, len(walls))[:, None] * way], 1))
    i, j = tree.query(ray, predicate="intersects")
    piece, of = shapely.get_parts(shapely.intersection(ray[i], polys[j]), return_index=True)
    line = shapely.length(piece) > 1e-6
    piece, i, j = piece[line], i[of[line]], j[of[line]]
    xy = shapely.get_coordinates(shapely.get_point(piece, 0)), shapely.get_coordinates(
        shapely.get_point(piece, -1))
    d = np.sort(np.stack([np.einsum("ij,ij->i", q - face[i], way[i]) for q in xy], 1), axis=1)
    out: list[list[tuple]] = [[] for _ in range(len(walls))]
    for k in np.lexsort((d[:, 0], i)).tolist():
        out[i[k]].append((float(d[k, 0]), float(d[k, 1]), int(j[k])))
    return out


def _owners(walls: WallBodies, sides: _Sides, runs, back: bool, body: int
            ) -> tuple[np.ndarray, np.ndarray]:
    """Per station the face that carries its level to the wall on this side, and how far
    off it begins (-1: none does, and how far the ground is free): across what nobody drew,
    and across ground of the other level as far as that was seen to run on past the wall."""
    own, depth = np.full(len(walls), -1), np.zeros(len(walls))
    face = walls.back if back else walls.front
    way = walls.toward if back else -walls.toward
    on = (walls.past if back else walls.before) + ONE_WALL_M
    for k, met in enumerate(runs):
        free = 0.0                          # (what lies between here and the wall is ours)
        for a, b, i in met:
            if i == body and a <= 0.3:
                continue
            role = _WALL_ROLE if i == body else sides.faces[i][1].role
            if b - a < SLIVER_M and role not in _KEEPS:
                free = b        # (KPHX 33.436290,-111.991851: a pad of the low side, 3 cm over)
                continue
            xy = face[k] + (a + min(4.0, 0.8 * (b - a))) * way[k]
            if role != _WALL_ROLE and sides.low(i, xy, k) != back:
                # (aircraft pavement comes to the wall beside it, never past another one)
                past = role in _FIXED or role in AIRCRAFT and a > PAST_M
                own[k], free = -1 if past else i, max(free, a)
                break
            if i == body or role in _KEEPS or b > on[k]:
                free = max(free, a)
                break
            free = b
        else:
            free = np.inf                   # (nothing more is drawn out there)
        depth[k] = free
    return own, depth


def _carried(walls: WallBodies, sides: _Sides, tree, polys, body: int
             ) -> tuple[dict[int, _t.Any], list]:
    """``({face: the ground it is carried over to a wall}, [open ground behind a wall])``."""
    give: dict[int, list] = collections.defaultdict(list)
    bare: list = []
    smear = walls.smear()
    fields = {}
    for back in (False, True):
        # (no level comes further to a wall than twice its height, over ground nobody drew:
        # KMRY 36.584206,-121.831980, a road's level went 17 m up a hillside in a slot 2.6 m wide)
        own, depth = _owners(walls, sides, _runs(walls, tree, polys, back, smear), back, body)
        depth = np.where(np.isfinite(depth), np.minimum(depth, smear), smear if back else 0.0)
        q, on = walls.bands(0.0 if back else -depth, depth if back else 0.0, back)
        fields[back] = (q, own[on].max(1) if len(on) else np.zeros(0, int))
    # (where the ground before one wall runs into the ground behind another, or round a
    # corner of the same, each keeps what is nearest to it)
    whole = {b: _union(q) for b, (q, _o) in fields.items()}
    both = areal_part(whole[False].intersection(whole[True]))
    lose = {False: [], True: []}
    if not both.is_empty:
        grid = [p for q in _parts(both) for p in _split(q)]
        behind = walls.nearest([p.representative_point().coords[0] for p in grid])
        for p, off, thick in zip(grid, behind[2], walls.thick[behind[0]], strict=True):
            lose[bool(off <= 0.5 * thick)].append(p)
    for back, (q, own) in fields.items():
        less = _union(lose[back])
        for i in np.unique(own):
            g = areal_part(_union(q[own == i]).difference(less))
            if i >= 0:
                give[int(i)].append(g)
            elif back:
                bare.append(g)
    return {i: _union(g) for i, g in give.items()}, bare


def _contacts(faces, polys, surfaces: _t.Mapping[str, Surface], near: float = 1e-3
              ) -> dict[tuple[int, int], _t.Any]:
    """``{(aircraft pavement, a face of a plan of the author's): where they touch}`` (come
    ``near``), the faces as ``polys`` has them."""
    air = [i for i, (_p, r) in enumerate(faces) if r.role in AIRCRAFT]
    his = [i for i, (_p, r) in enumerate(faces)
           if r.role not in AIRCRAFT and r.ref.split("#")[0] in surfaces]
    polys = np.array(polys, object)
    # (before they are cut on one set of points two edges on one line miss by the digits)
    wide = shapely.buffer(polys[his], near, join_style="mitre")
    i, j = shapely.STRtree(polys[air]).query(wide, predicate="intersects")
    at, on = np.array(air, int)[j], np.array(his, int)[i]
    return {(int(a), int(k)): g for a, k, g in zip(
        at, on, shapely.intersection(polys[at], wide[i]), strict=True)}


def _new_contacts(faces, polys, sides: _Sides, known: _t.Mapping[tuple, _t.Any],
                  near: float = 1e-3) -> dict[tuple[int, int], _t.Any]:
    """Of :func:`_contacts` what is over :data:`PAST_M` from where the same two touched
    before (``known``, by name)."""
    out = {}
    for (a, k), g in _contacts(faces, polys, sides.surfaces, near).items():
        was = known.get((faces[a][1].role, faces[a][1].ref, faces[k][1].ref.split("#")[0]))
        g = g if was is None else g.difference(was)
        if not g.is_empty:
            out[a, k] = g
    return out


def _known_contacts(faces, sides: _Sides) -> dict[tuple, _t.Any]:
    got: dict[tuple, list] = collections.defaultdict(list)
    for (a, k), g in _contacts(faces, [p for p, _r in faces], sides.surfaces).items():
        got[faces[a][1].role, faces[a][1].ref, faces[k][1].ref.split("#")[0]].append(g)
    return {k: shapely.union_all(v).buffer(PAST_M) for k, v in got.items()}


def _kept_apart(new: dict, faces: list[tuple], sides: _Sides, known: _t.Mapping[tuple, _t.Any]
                ) -> list:
    """Aircraft pavement and a plan of the author's touch nowhere after the walls were cut
    where they did not before (coordinator 2026-12-29).  MEASURED KMRY 36.591119,-121.857347:
    an apron carried past the end of a wall took the height of the yard below it, 4.1 m down,
    and 1105 points of aircraft pavement with it.  An apron gives way with what was carried
    over it, then the plan does.  Two :data:`HAIR_M` apart they touch too: what is thinner
    between them does not last (KBNA 36.12235,-86.66631: a taxiway's corner through the wall
    to 1 cm of its front).  Returned: what they give, which is the wall's."""
    was = dict(new)
    for _turn in range(3):                      # (what gives way can bare another edge)
        met = _new_contacts(faces, [new.get(i, p) for i, (p, _r) in enumerate(faces)], sides,
                            known, 2.0 * HAIR_M)
        for (a, k), g in met.items():
            gap = g.buffer(APART_M)
            if a in new:
                new[a] = areal_part(faces[a][0].intersection(new[a]).union(
                    new[a].difference(gap)))
            if k in new and new.get(a, faces[a][0]).dwithin(
                    new[k].intersection(gap), 3.0 * HAIR_M):
                new[k] = areal_part(new[k].difference(gap))
        if not met:
            break
    return [was[i].difference(p) for i, p in new.items() if p is not was[i]]


def _slopes_cut(grounds: list, walls: WallBodies) -> list:
    """The open ground behind the walls cut where the slope down to a wall's end begins,
    twice the drop before it or a third of the wall (4B): the map has its points there."""
    along = np.c_[-walls.toward[:, 1], walls.toward[:, 0]]
    drop = walls.high - walls.low
    near = cKDTree(walls.front)
    for k in np.flatnonzero(walls.ends & (drop > 0.3)):
        mine = [j for j in near.query_ball_point(walls.front[k], 3.0)
                if walls.wall[j] == walls.wall[k]]
        way = np.sign(((walls.front[mine] - walls.front[k]) @ along[k]).mean()) or 1.0
        at = walls.back[k] + way * min(2.0 * drop[k], walls.slopes[k]) * along[k]
        line = shapely.LineString([at - walls.toward[k], at + 20.0 * walls.toward[k]])
        grounds = [p for g in grounds for p in (
            _parts(shapely.ops.split(g, line), 0.05) if line.intersects(g) else [g])]
    return grounds


def _split(q, step: float = 1.0) -> list:
    """``q`` in squares of ``step``."""
    x0, y0, x1, y1 = q.bounds
    if max(x1 - x0, y1 - y0) <= step:
        return [q]
    x, y = np.arange(x0, x1, step), np.arange(y0, y1, step)
    cells = shapely.box(*(v.ravel() for v in np.meshgrid(x, y)), *(
        v.ravel() + step for v in np.meshgrid(x, y)))
    return [p for g in shapely.intersection(cells, q) for p in _parts(g, 1e-6)]


def _noded(polys: _t.Mapping[int, _t.Any], body, held: set, kept, last: bool = False
           ) -> list[tuple[int, _t.Any]]:
    """``(key, polygon)`` of the faces ``polys`` round the walls ``body`` (key -1) on one set
    of points: what stands on an edge is a corner of both sides, and no two points at a wall
    are nearer than :data:`WELD_M`: a wall's own corners stay, then what is on its edges, and
    the points ``held`` that the map beyond has too, and those on ``kept`` edges.
    The ``last`` time the edges lose the points they do not need (:func:`_straightened`:
    before that they would stand off ``body`` by what those bend them)."""
    def lines_of(geoms):
        return [np.asarray(r.coords) for g in geoms for r in _rings(g)]
    edge = shapely.union_all([p.boundary for p in _parts(body)])
    net = shapely.union_all(shapely.linestrings([
        s for c in lines_of([*polys.values(), body]) for s in np.stack([c[:-1], c[1:]], 1)]),
        grid_size=1e-5)
    segs = np.array([shapely.get_coordinates(s) for s in shapely.get_parts(net)])
    at, of = np.unique(segs.reshape(-1, 2), axis=0, return_inverse=True)
    to = _welds(at, edge, np.concatenate(lines_of([body])), held, kept)
    pair = np.sort(to[of.reshape(-1, 2)], axis=1)
    pair = np.unique(pair[pair[:, 0] != pair[:, 1]], axis=0)
    # (cut again with the points put together, so nothing can fold)
    net = shapely.union_all(_on_lines(at[pair], edge, held, kept), grid_size=1e-5)
    if last:
        net = shapely.union_all(_straightened(net, held, kept), grid_size=1e-5)
        net = shapely.union_all(_on_lines(np.array([
            s for c in shapely.get_parts(net) for q in (shapely.get_coordinates(c),)
            for s in np.stack([q[:-1], q[1:]], 1)]), edge, held, kept), grid_size=1e-5)
        net = _unpinched(net, body, held, kept)
    cells = shapely.get_parts(shapely.polygonize(shapely.get_parts(net)))
    keys = [-1, *polys]
    i, j = shapely.STRtree([body, *polys.values()]).query(
        shapely.point_on_surface(cells), predicate="intersects")
    who: dict[int, int] = {}
    for a, k in zip(i.tolist(), j.tolist(), strict=True):
        who[a] = min(who.get(a, k), k)              # (the wall's before any)
    mine = collections.defaultdict(list)
    for a, k in who.items():
        mine[keys[k]].append(cells[a])
    return [(k, p) for k, v in mine.items() for p in _parts(shapely.union_all(v))]


def _on_lines(segs: np.ndarray, edge, held: set, kept) -> list:
    """The lines ``segs`` with every point within :data:`ON_LINE_M` of a line made one of its own:
    beside it, it leaves a triangle that is no ground and that no height settles (KPHX
    33.434877,-111.994222: a point 0.01 mm off a wall's edge, and the ground solve ran 300 m
    down).  A point nothing holds moves onto a wall's ``edge`` and onto the ``kept`` ones."""
    at, of = np.unique(segs.reshape(-1, 2), axis=0, return_inverse=True)
    pair = of.reshape(-1, 2)
    fixed = shapely.union_all([edge, kept])
    shapely.prepare(fixed)
    stays = np.array([tuple(p) in held for p in at.tolist()]) | shapely.dwithin(
        fixed, shapely.points(at), 1e-4)
    for _turn in range(4):
        lines = shapely.linestrings(at[pair])
        n, k = shapely.STRtree(lines).query(shapely.points(at), predicate="dwithin",
                                            distance=ON_LINE_M)
        t = shapely.line_locate_point(lines[k], shapely.points(at[n]))
        inside = (n != pair[k, 0]) & (n != pair[k, 1]) & (t > 1e-5) & (
            t < shapely.length(lines[k]) - 1e-5)
        n, k, t = n[inside], k[inside], t[inside]
        if not len(n):
            break
        to = shapely.get_coordinates(shapely.line_interpolate_point(lines[k], t))
        on = shapely.dwithin(fixed, shapely.points((at[pair[k, 0]] + at[pair[k, 1]]) / 2.0), 1e-4)
        move = on & ~stays[n]
        at[n[move]] = np.round(to[move], 5)
        order = np.lexsort((t, k))
        cuts: dict[int, list[int]] = collections.defaultdict(list)
        for i in order.tolist():
            cuts[int(k[i])].append(int(n[i]))
        whole = np.ones(len(pair), bool)
        whole[list(cuts)] = False
        chains = [np.r_[pair[i, 0], c, pair[i, 1]] for i, c in cuts.items()]
        pair = np.concatenate([pair[whole], *(np.stack([c[:-1], c[1:]], 1) for c in chains)])
        pair = np.unique(np.sort(pair[pair[:, 0] != pair[:, 1]], axis=1), axis=0)
    return shapely.linestrings(at[pair])


def _unpinched(net, body, held: set, kept):
    """``net`` without the needles of the ground its last points leave.  Two points a wall's
    corner has 2 to 10 cm apart, seen edge on from across the face, are one (KPHX
    33.434742,-112.006595), and so are two that ground runs through between (CYYZ
    43.69088,-79.62384: 2 cm between the tips of two holes); any other's middle point goes:
    off the line it bends, or, a corner,
    to the far side of the line its neighbours see past it, or away from that line where
    that is nearer (LPPT -9.12994,38.78602: two corners of a front, each moved to the
    line past the other, went on 8 mm every turn).  A point ``held`` does not move, and one on a
    ``kept`` edge by no more than the needle is thin."""
    for _turn in range(3):
        cells = shapely.get_parts(shapely.polygonize(shapely.get_parts(net)))
        cells = cells[~shapely.intersects(body, shapely.point_on_surface(cells))]
        thin, tris = _thin(cells)
        if not len(thin):
            break
        segs = np.array([q for g in shapely.get_parts(net)
                         for w in (shapely.get_coordinates(g),)
                         for q in np.stack([w[:-1], w[1:]], 1)])
        at, of = np.unique(segs.reshape(-1, 2), axis=0, return_inverse=True)
        pair, ids = of.reshape(-1, 2), {tuple(p): n for n, p in enumerate(at.tolist())}
        beside: dict[int, set] = collections.defaultdict(set)
        for a, b in pair.tolist():
            beside[a].add(b)
            beside[b].add(a)
        stays = shapely.dwithin(kept, shapely.points(at), 1e-4)
        fast = np.array([tuple(p) in held for p in at.tolist()])
        to, done = np.arange(len(at)), set()
        for h, ring in zip(thin, tris, strict=True):
            size = np.linalg.norm(np.diff(ring, axis=0), axis=1)
            n = [ids[tuple(p)] for p in ring[:3].tolist()]
            if done & set(n):
                continue
            done |= set(n)
            k = int(size.argmin())
            a, b = sorted((n[k], n[(k + 1) % 3]),
                          key=lambda m: (fast[m], stays[m], len(beside[m])))
            if size[k] < WELD_M and not (fast[a] or stays[a]):
                to[a] = b
                continue
            k = int(size.argmax())
            p, q, mid = n[k], n[(k + 1) % 3], n[(k + 2) % 3]
            if fast[mid]:
                continue
            if beside[mid] == {p, q}:
                to[mid] = p if size[(k + 2) % 3] < size[(k + 1) % 3] else q
                continue
            way = (at[q] - at[p]) / size[k]
            foot = at[p] + ((at[mid] - at[p]) @ way) * way
            at[mid] = foot + (at[mid] - foot) / h * (
                1.05 * HAIR_M if h > HAIR_M / 2.0 else -3e-5)
        pair = to[pair]
        net = shapely.union_all(shapely.linestrings(at[pair[pair[:, 0] != pair[:, 1]]]),
                                grid_size=1e-5)
    return net


def _straightened(net, held: set, kept) -> list:
    """The lines of ``net`` between the places where more than two meet, without the points
    that bend them by nothing, one every :data:`STRAIGHT_M` left for the ground's own
    shape; the points ``held`` and the ``kept`` edges' own corners stay.  (Not the others on
    those edges, so none every few metres either: 0.2 m beside its corner one cost a taxiway
    the corner in the emission, KBIL 45.801681,-108.522210.)"""
    out, corners = [], cKDTree(shapely.get_coordinates(kept))
    for line in shapely.get_parts(shapely.line_merge(net)):
        c = shapely.get_coordinates(line)
        if len(c) > 2:
            stays = corners.query(c)[0] < 1e-4
            free = ~shapely.dwithin(kept, shapely.points(c), 1e-4)
            stays |= np.array([tuple(p) in held for p in c.tolist()])
            keep, a = [0], 0
            for b in range(1, len(c) - 1):
                run = c[a:b + 2]
                d = run[-1] - run[0]
                size = np.hypot(*d)
                off = np.abs((run - run[0]) @ (-d[1], d[0])).max() / max(size, 1e-9)
                if stays[b] or size > STRAIGHT_M and free[b] or off > HAIR_M:
                    keep.append(b)
                    a = b
            line = shapely.LineString(c[[*keep, len(c) - 1]])
        out.append(line)
    return out


def _welds(at: np.ndarray, edge, corners: np.ndarray, held: set, kept) -> np.ndarray:
    """Which of the points ``at`` each becomes (:func:`_noded`)."""
    shapely.prepare(edge)
    off = shapely.distance(edge, shapely.points(at))
    rank = np.where(cKDTree(corners).query(at)[0] < 1e-4, 0, np.where(off < 1e-4, 1, 2))
    shapely.prepare(kept)
    stays = np.array([tuple(p) in held for p in at.tolist()]) | (off > 2.3) | shapely.dwithin(
        kept, shapely.points(at), 1e-4)
    to = np.arange(len(at))
    taken = np.zeros(len(at), bool)
    # (a point the map beyond has, or on an edge that stays, and its double off the grid of
    # the cut are one: all that :func:`_on_lines` would bend an edge to beside its end, and an
    # edge's own corner stays: KTUL -95.88481,36.21423, 2 cm of one 41 m long)
    beyond = np.array([tuple(p) in held for p in at.tolist()])
    corner = cKDTree(shapely.get_coordinates(kept)).query(at)[0] < 1e-4
    first = list(zip(beyond.tolist(), stays.tolist(), corner.tolist(), strict=True))
    for i, j in sorted(cKDTree(at).query_pairs(np.sqrt(2.0) * ON_LINE_M)):
        if to[i] == i and to[j] == j:
            a, b = (i, j) if first[i] >= first[j] else (j, i)
            to[b], taken[b], stays[a] = a, True, True
    while (to != to[to]).any():
        to = to[to]
    near = cKDTree(at).query_ball_point(at, WELD_M)
    for i in np.lexsort((at[:, 1], at[:, 0], ~stays, rank)).tolist():
        if taken[i]:
            continue
        for j in near[i]:
            if j == i or taken[j] or stays[j] or to[j] != j or rank[j] < rank[i]:
                continue
            gap = np.hypot(*(at[i] - at[j]))
            on_it = rank[i] < 2 and shapely.distance(
                edge, shapely.Point((at[i] + at[j]) / 2.0)) < 2e-3
            if {0: rank[i] == 0 and gap < 0.02, 1: gap < 0.005 or on_it}.get(rank[j], True):
                to[j], taken[j] = i, True
        taken[i] = True
    return to


def _shared(faces, sides: _Sides, near: _t.Iterable[int], body) -> list[tuple]:
    """The points of the walls' own edges that stand on a low and on a high face:
    ``(point, the low faces, the high ones)``."""
    at: dict[tuple, list[int]] = collections.defaultdict(list)
    for i in near:
        for r in _rings(faces[i][0]):
            for p in set(r.coords):
                at[p].append(i)
    some = [p for p, on in at.items() if len(on) > 1]
    if not some:
        return []
    edge = body.boundary
    shapely.prepare(edge)
    out = []
    for p in np.array(some)[shapely.dwithin(edge, shapely.points(some), 1e-4)].tolist():
        low: list[int] = []
        high: list[int] = []
        for i in at[tuple(p)]:
            if faces[i][1].role != _WALL_ROLE:
                inside = faces[i][0].intersection(shapely.Point(p).buffer(APART_M))
                q = inside.representative_point().coords[0] if not inside.is_empty else p
                (low if sides.low(i, q) else high).append(i)
        # (two pieces of aircraft pavement are one: no wall gives it a height)
        if low and high and any(faces[i][1].role not in _KEEPS for i in low + high):
            out.append((tuple(p), low, high))
    return out


def _pockets(faces, sides: _Sides) -> dict[int, int]:
    """``{pocket: the floor it opens to (-1: walls all round it)}``: a mapped road or ground
    of ours under :data:`THICK_M` wide that walls closed in on a floor of the author's at
    another level.  A road ends at the wall: what is left of it before the wall is the floor
    there (KMRY 36.586735,-121.850245: the end of a road, 5 m down into a terminal's pit)."""
    met: dict[int, dict[int, float]] = {
        i: {} for i, (p, r) in enumerate(faces) if r.role != _WALL_ROLE and r.role not in AIRCRAFT
        and r.ref.split("#")[0] not in sides.surfaces and p.buffer(-0.5 * THICK_M).is_empty}
    if not met:
        return {}
    polys = [p for p, _r in faces]
    mine = [*met]
    for a, j in shapely.STRtree(polys).query([polys[i] for i in mine], "touches").T.tolist():
        if (size := polys[mine[a]].intersection(polys[j]).length) > SAME_M:
            met[mine[a]][j] = size
    out = {}
    for i, by in met.items():
        wall = sum(size for j, size in by.items() if faces[j][1].role == _WALL_ROLE)
        floor = {j: size for j, size in by.items() if (s := sides.surfaces.get(
            faces[j][1].ref.split("#")[0])) and faces[j][1].role not in AIRCRAFT}
        if not wall or wall + sum(floor.values()) < polys[i].length - SLIVER_M:
            continue
        if not floor:
            out[i] = -1
            continue
        j = max(floor, key=floor.get)
        at = np.array(polys[i].intersection(polys[j]).representative_point().coords)
        if abs(float(sides.dem.z_many(*at.T)[0] - sides.surfaces[
                faces[j][1].ref.split("#")[0]].at(at)[0])) > SAME_LEVEL_M:
            out[i] = j
    return out


def _cut_off(got: list[tuple], regions, beside: list[tuple], sides: _Sides, plain: int
             ) -> dict[int, int]:
    """``{piece: the key of what it becomes}``: low ground that walls, ramps or high ground cut
    off from the rest of its plan, that the author did not draw and that no street and no floor
    of a model leads to, is the level around it (KPHX 33.436031,-112.007249: the yard's floor
    ran on under a ramp and came out as a notch 4 m deep between ramp and wall).  It never
    becomes aircraft pavement (KPHX 33.436319,-111.994389: an apron came to the author's pad
    there, a contact that moved the whole complex 0.23 m): with nothing else beside it,
    ``plain`` ground (its key).  ``got``: ``(key, polygon)``; ``beside``: the faces of the
    map round them."""
    every = [*((p, regions[k]) for k, p in got), *beside]
    sides = sides.on(every)
    plan = [sides.surfaces.get(r.ref.split("#")[0]) for _p, r in every]
    edges: dict[tuple, list] = collections.defaultdict(list)
    for i, (p, _r) in enumerate(every):
        for ring in _rings(p):
            c = list(ring.coords)
            for a, b in zip(c[:-1], c[1:], strict=True):
                edges[(a, b) if a < b else (b, a)].append(i)
    wall = [r.role == _WALL_ROLE for _p, r in every]
    floor = [s is not None and not s.pad and not s.meets for s in plan]
    ramp = [f and np.ptp(s.faces[..., 2]) >= SAME_LEVEL_M for f, s in zip(floor, plan, strict=True)]
    slot = [s is not None and not f and p.buffer(-0.5 * THICK_M).is_empty
            for (p, _r), s, f in zip(every, plan, floor, strict=True)]
    met: dict[tuple, float] = collections.defaultdict(float)
    joined: dict[tuple, float] = collections.defaultdict(float)
    for (a, b), on in edges.items():
        if len(on) != 2:
            continue
        i, j = sorted(on)
        size = float(np.hypot(b[0] - a[0], b[1] - a[1]))
        met[i, j] += size
        # (a slot along a ramp is not driven into from it)
        if wall[i] or wall[j] or plan[i] is None and plan[j] is None \
                or slot[i] and ramp[j] or slot[j] and ramp[i]:
            continue
        at = np.array([[(a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0]])
        if plan[i] is not None and plan[j] is not None:
            same = abs(float(plan[i].at(at)[0] - plan[j].at(at)[0])) < SAME_LEVEL_M
        else:
            same = sides.low(i if plan[i] is None else j, at[0])
        if same:
            joined[i, j] += size
    # (nor is a way in narrower than a car: KPHX 33.435986,-112.006522, a hollow between a ramp
    # and its wall, 1.6 m wide where it left the yard.  What he drew is no hollow of ours:
    # KMRY 36.591100,-121.857337, his 1.6 m between two walls)
    ours = [s is not None and s.ours and not s.pad for s in plan]
    pairs = np.array([k for k, size in joined.items() if size > (
        WAY_IN_M if ours[k[0]] or ours[k[1]] else 0.4)], int).reshape(-1, 2)
    _n, part = connected_components(coo_matrix(
        (np.ones(len(pairs)), tuple(pairs.T)), shape=(len(every),) * 2), directed=False)
    area = np.bincount(part, [p.area for p, _r in every])
    # (road level is drawn by us round what stands there: all of a structure's is one plan)
    # (what he drew keeps his height, but for a sliver beside a wall.  MEASURED KMRY
    # 36.582273,-121.832921: his terraces between the walls of a tunnel's mouth, 3000 m2, came
    # 25 m up to the plateau behind them, and the road below with them)
    his = [s is not None and not s.ours and not t for s, t in zip(plan, slot, strict=True)]
    name = [s and (("ours", s.structure) if o else s.ref)
            for s, o in zip(plan, ours, strict=True)]
    most: dict[_t.Any, float] = collections.defaultdict(float)
    for i, s in enumerate(plan):
        if s is not None:
            most[name[i]] = max(most[name[i]], area[part[i]])
    out: dict[int, int] = {}
    for c in np.unique([part[i] for i, s in enumerate(plan) if s is not None and not s.road
                        and area[part[i]] < most[name[i]] - 1e-6]):
        mine = set(np.flatnonzero(part == c).tolist())
        if max(mine) >= len(got) or not all(ours[i] for i in mine) and any(
                floor[i] or his[i] or plan[i] is None and every[i][1].role in ROAD_ROLES
                for i in mine):
            continue
        round_: dict[int, float] = collections.defaultdict(float)
        alone = -1 if all(slot[i] for i in mine) else None
        # (nor does it bring a plan of his to the pavement: KPHX 33.436337,-111.997792)
        air = sum(size for (i, j), size in met.items() if (i in mine) != (j in mine)
                  and every[j if i in mine else i][1].role in AIRCRAFT)
        # (and what aircraft pavement leads to at its level is no hollow: KPHX
        # 33.436310,-111.995744, a model's floor in an apron, 1.3 m under the survey, became
        # the road beside it, and the apron rose 1 m)
        if air > WAY_IN_M and all(plan[i] is None or sides.under(i) < HOLLOW_M for i in mine):
            continue
        for (i, j), size in met.items():
            if (i in mine) != (j in mine):
                k = j if i in mine else i
                if every[k][1].role in AIRCRAFT:
                    alone = plain
                elif k < len(got) and got[k][0] >= 0 and not (air and plan[k] is not None):
                    round_[got[k][0]] += size
        to = max(round_, key=round_.get) if round_ else alone
        if to is not None:
            out.update(dict.fromkeys(mine, to))
    return out


def _parted_ends(faces, sides: _Sides, near: list[int], body) -> tuple[dict[int, _t.Any], list]:
    """``({face: what it gives up}, the wedges)``: where low and high ground would meet ON a
    wall, at its end, they part :data:`APART_M` before it and meet :data:`MEET_M` out along
    the line between them (owner 2026-12-30T01:13Z: "There can never be shared points on
    both sides of a wall").  The low ground stands back: what is paved keeps its height
    there (4B)."""
    lose: dict[int, list] = collections.defaultdict(list)
    wedges = []
    for p, low, high in _shared(faces, sides, near, body):
        here = shapely.Point(p)
        disc = here.buffer(MEET_M)
        met = shapely.intersection(shapely.union_all([faces[i][0].boundary for i in low]),
                                   shapely.union_all([faces[i][0].boundary for i in high]))

        def from_here(within, met=met, here=here):
            return [q for q in shapely.get_parts(shapely.line_merge(shapely.union_all([
                g for g in shapely.get_parts(met.intersection(within)) if g.length > 0.0])))
                if q.length > 1e-6 and q.dwithin(here, 1e-4)] if not met.is_empty else []
        line = from_here(disc)
        ends = [shapely.Point(q.coords[k]) for q in line for k in (0, -1)]
        tip = max(ends, key=here.distance, default=here)
        if tip.dwithin(body, APART_M) and line:     # (it runs along the wall, or to the next)
            # (all of its way there: a hair of a road down the back of a wall went by 1.3 m a
            # turn and outlasted them, KMRY 36.591339,-121.857266)
            line = from_here(disc.union(body.buffer(APART_M))) or line
            wedge = shapely.union_all(line).buffer(APART_M, cap_style="square", join_style="mitre")
        else:
            wedge = shapely.convex_hull(shapely.union_all(
                [here.buffer(APART_M, quad_segs=1), tip]))
        paved = all(faces[i][1].role in _KEEPS for i in low)
        for i in (high if paved else low):
            if faces[i][1].role not in _KEEPS:
                g = faces[i][0].intersection(wedge)
                lose[i].append(g)
                wedges.append(g)
    return {i: _union(g) for i, g in lose.items()}, wedges


def _left_of(plan, keeps):
    """What pavement that ``keeps`` all of it leaves of the walls' ``plan``.  Where that is
    thinner than :data:`WELD_M` and the wall is not, the two sides cannot stay apart on it:
    the ground before it stands back :data:`APART_M`, once and for the whole length (KMEM
    -89.97013,35.05224: 1 cm of a wall beside a taxiway, tapering; the sides met where
    it ended, parted there, and met again 0.3 m on, turn after turn)."""
    def thick(g):
        return g.buffer(-WELD_M / 2.0, join_style="mitre").buffer(
            WELD_M / 2.0 + HAIR_M, join_style="mitre")
    taken = plan.intersection(keeps)
    body = _union([p for p in _parts(plan.difference(keeps)) if p.area > 0.02])
    slim = [p for p in _parts(areal_part(body.intersection(thick(plan)).difference(thick(body))))
            if p.dwithin(taken, WELD_M)]
    if not slim:
        return body
    return areal_part(shapely.union_all([body, *(
        p.buffer(APART_M, join_style="mitre") for p in slim)]).difference(keeps))


def cut(faces: list[tuple], walls: WallBodies, surfaces: _t.Iterable[Surface], dem,
        region_of: _t.Callable) -> tuple[list[tuple], CutReport]:
    """The arrangement's ``faces`` (``(polygon, region)``) cut along ``walls`` (module doc),
    a cut and never a move.  ``region_of(role, ref, polygon)`` makes a face's region."""
    report = CutReport()
    polys = np.array([p for p, _r in faces], object)
    keeps = _union([p for p, r in faces if r.role in _KEEPS and p.dwithin(walls.plan, 1.0)])
    body = _left_of(walls.plan, keeps)
    if body.is_empty:
        return faces, report
    sides = _Sides(faces, surfaces, walls, dem)
    tree = shapely.STRtree([*polys, body])
    carried, bare = _carried(walls, sides, tree, np.array([*polys, body], object), len(faces))
    report.given = sum(g.area for g in carried.values())
    # every face loses the walls and what is carried over it, and has what it carries
    touched = shapely.union_all([body, *carried.values(), *bare])
    near = np.unique(shapely.STRtree(polys).query(touched, predicate="dwithin", distance=1e-3))
    # (and the road level we drew, which what came to a wall may have closed in: KPHX
    # 33.434768,-111.996905, 225 m2 of it in a ring of the author's, 6 m down)
    ours = [i for i in shapely.STRtree(polys).query(touched, predicate="dwithin", distance=NEAR_M)
            if (s := sides.surfaces.get(faces[i][1].ref.split("#")[0])) and s.ours and not s.pad]
    near = sorted({*near.tolist(), *carried, *ours})
    moved = _union(carried.values())
    given, taken, new = shapely.union_all([moved, body]), shapely.union_all([body, keeps]), {}
    for i in near:
        if faces[i][1].role in _FIXED:
            new[i] = faces[i][0]
            continue
        p = faces[i][0]
        if faces[i][1].role not in _KEEPS:
            p = p.difference(given)
        if i in carried:
            p = shapely.union_all([p, carried[i].difference(taken)])
        new[i] = areal_part(p)
    known = _known_contacts(faces, sides)
    if (gaps := _kept_apart(new, faces, sides, known)):
        body = areal_part(shapely.union_all([body, *gaps]).difference(keeps))
    others = shapely.union_all([body, moved, *polys[near]])
    grounds = _slopes_cut([q for b in bare for q in _parts(areal_part(b.difference(others)).buffer(
        -0.4, join_style="mitre").buffer(0.4, join_style="mitre"), 2.0)], walls)
    wall = region_of(_WALL_ROLE, WALL_BODY_REF, body)
    first = len(faces)
    regions = {**{i: faces[i][1] for i in near}, -1: wall}
    for n, g in enumerate(grounds, first):
        new[n] = areal_part(g.difference(others))
        regions[n] = region_of(_OPEN_ROLE, f"{WALL_GROUND_REF}{n - first}", new[n])
    plain = first + len(grounds)
    regions[plain] = region_of(_OPEN_ROLE, f"{WALL_GROUND_REF}{len(grounds)}", None)
    rest = [f for i, f in enumerate(faces) if i not in new]
    ring = np.unique(shapely.STRtree([p for p, _r in rest]).query(
        list(new.values()), predicate="dwithin", distance=1e-6)[1])
    held = {c for i in ring for r in _rings(rest[i][0]) for c in r.coords}
    kept = shapely.union_all([polys[i].boundary for i in near if faces[i][1].role in _KEEPS])
    last = False
    for _turn in range(ROUNDS):
        got = _noded(new, body, held, kept, last)
        off = {} if last else _cut_off(got, regions, [rest[i] for i in ring], sides, plain)
        # (of two plans that would take each other's pieces one does: they swapped for ever)
        trade = {(got[n][0], k) for n, k in off.items()}
        off = {n: k for n, k in off.items() if (k, got[n][0]) not in trade or k < got[n][0]}
        if not last:
            off |= {n: -1 if k < 0 else got[k][0] for n, k in _pockets(
                [(p, regions[k]) for k, p in got], sides).items() if n not in off}
        if off:
            report.cut_off += sum(got[n][1].area for n in off)
            got = [(off.get(n, k), p) for n, (k, p) in enumerate(got)]
        here = [(p, regions[k]) for k, p in got]
        lose, wedges = _parted_ends(here, sides.on(here),
                                    list(range(len(here))), walls.plan)
        # (the points it no longer needs go last, which can put one on both sides again)
        if not (wedges or off):
            if last:
                break
            last = True
            continue
        report.ends += len(wedges)
        # (the walls as they now stand in the map: beside their exact outline a sliver of
        # what gave way would stay)
        body = areal_part(shapely.union_all([*(p for k, p in got if k < 0), *wedges]))
        keyed = collections.defaultdict(list)
        for n, (k, p) in enumerate(got):
            if k >= 0:
                keyed[k].append(p.difference(lose[n]) if n in lose else p)
        new = {k: _union(v) for k, v in keyed.items()}
    else:
        here = [(p, regions[k]) for k, p in _noded(new, body, held, kept, last=True)]
    out = [*rest, *here]
    report.met = [(out[a][1].ref, out[k][1].ref, g.representative_point().coords[0])
                  for (a, k), g in _new_contacts(out, [p for p, _r in out], sides, known).items()]
    _judge(report, faces, out, here, near, walls, sides.on(here), body)
    return out, report


def _doubles(polys) -> int:
    """The pairs of points of ``polys`` that are one but for the digits."""
    at = np.unique(shapely.get_coordinates(list(polys)), axis=0)
    return len(cKDTree(at).query_pairs(SAME_M))


def _needles(polys: _t.Iterable) -> list[tuple]:
    """``(how thin, where)`` of the triangles of ``polys`` thinner than :data:`HAIR_M`."""
    return [(float(h), tuple(c.mean(0))) for h, c in zip(*_thin(polys), strict=True)]


def _thin(polys: _t.Iterable) -> tuple[np.ndarray, np.ndarray]:
    """How thin, and their closed rings: the triangles of ``polys`` under :data:`HAIR_M`."""
    tris = shapely.get_parts(shapely.constrained_delaunay_triangles(list(polys)))
    c = shapely.get_coordinates(tris).reshape(-1, 4, 2)
    longest = np.linalg.norm(np.diff(c, axis=1), axis=2).max(1)
    thin = 2.0 * shapely.area(tris) / longest
    return thin[thin < HAIR_M], c[thin < HAIR_M]


def _judge(report: CutReport, faces, out, here, near, walls: WallBodies, sides: _Sides,
           body) -> None:
    """The figures of ``report`` off the finished cut."""
    report.shared = [p for p, _l, _h in _shared(here, sides, range(len(here)), walls.plan)]
    grounds = [p for p, r in here if r.role != _WALL_ROLE]
    between = shapely.linestrings(walls.gaps)
    at = collections.defaultdict(list)
    for p, r in here:
        if (s := sides.surfaces.get(r.ref.split("#")[0])) and shapely.dwithin(
                between, p, SHEET_M).any():
            for ring in _rings(p):
                xy = np.asarray(ring.coords)
                for q, z in zip(map(tuple, xy.tolist()), s.at(xy).tolist(), strict=True):
                    at[q].append(z)
    k = walls.nearest(np.array([*at]).reshape(-1, 2))[0]
    middle = 0.5 * (walls.low[k] + walls.high[k])
    report.open = [q for (q, z), half in zip(at.items(), middle, strict=True) if
                   min(z) < half < max(z) and max(z) - min(z) > RIM_M
                   and shapely.dwithin(between, shapely.Point(q), SHEET_M).any()]
    report.pockets = [here[i][0].representative_point().coords[0] for i in _pockets(here, sides)]
    report.doubles = _doubles(p for p, _r in out) - _doubles(p for p, _r in faces)
    report.needles = _needles(grounds)
    report.folded = sum(not p.is_valid for p, _r in here) + int(
        sum(p.area for p, _r in here) - shapely.union_all([p for p, _r in here]).area > 0.05)
    for role in _KEEPS:
        was = _union([faces[i][0] for i in near if faces[i][1].role == role])
        gone = was.difference(shapely.union_all([p for p, r in here if r.role == role])).area
        if gone > 0.05:
            report.lost[role] = gone
    # (a wedge past a wall's end is no edge of a model)
    wedge = body.difference(walls.plan.buffer(1e-3))
    pts = np.unique(np.concatenate([np.asarray(r.coords) for p in grounds for r in _rings(p)]
                                   or [np.zeros((0, 2))]), axis=0)
    pts = pts[shapely.dwithin(body.boundary, shapely.points(pts), 1e-4)
              & ~shapely.dwithin(wedge, shapely.points(pts), 0.05)]
    report.points = len(pts)
    off = shapely.distance(walls.plan.boundary, shapely.points(pts))
    report.off_face = pts[off > 0.01].tolist()


def faults(report: CutReport) -> list[str]:
    """What the build must stop on, in words: a point on both sides of a wall, a folded
    face, pavement lost that keeps all of it."""
    out = []
    if report.shared:
        out.append(f"{len(report.shared)} point(s) on both sides of a wall, first at "
                   f"{report.shared[0]}")
    if report.open:
        out.append(f"{len(report.open)} point(s) at two levels in a gap of a wall, first at "
                   f"{report.open[0]}")
    if report.pockets:
        out.append(f"{len(report.pockets)} end(s) of a road left before a wall at the level "
                   f"behind it, first at {report.pockets[0]}")
    if report.doubles > 0:
        out.append(f"{report.doubles} point(s) of the map doubled at a wall")
    if report.folded:
        out.append(f"{report.folded} face(s) of the map folded at a wall")
    if report.needles:
        h, at = min(report.needles)
        out.append(f"{len(report.needles)} triangle(s) of the ground under "
                   f"{1000.0 * HAIR_M:.0f} mm wide at a wall, the thinnest {1000.0 * h:.2f} mm "
                   f"at {at}")
    out += [f"{pavement} and {plan} meet at {at}, apart before the walls were cut"
            for pavement, plan, at in report.met]
    out += [f"{gone:.1f} m2 of {role} lost at a wall" for role, gone in report.lost.items()]
    return out

"""THE WALLS OF THE MODELS, AND THE MAP CUT ALONG THEM.

Owner 2026-12-29T17:51Z: "I simply created a polygon with the low side that is either
welded to or slightly inside the wall, then a gap with no shapes, and then the high side
polygon, again welded to the wall edge or just inside it.  Then the steep step is hidden
inside the wall."  Three steps, each done once:

* :func:`read` -- first every level of the ground, whatever walls there are
  (:class:`_Levels`), then of the upright solid faces of the models (``Ground.walls``, as
  columns half a metre apart) each BODY that stands between two of them (owner 2026-12-30): its
  foot on the low ground, ground at least :data:`RIM_M` higher on its other side, its top
  reaching that.  One per wall: its front face, its back face, its two levels, its foot and its
  top.  Faces under :data:`ONE_WALL_M` apart are one wall (23:51Z).  A single sheet has its back
  :data:`SHEET_M` behind its front (22:59Z).  Where no model stands and
  the author states no step there is no wall.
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
from ..model.deck_carve import CARVE_REF
from ..model.stage_one import deriving
from ..model.structures import BARE_M, WALL_BODY_REF, WALL_GROUND_REF

__all__ = ["AIRCRAFT", "CutReport", "Surface", "WallBodies", "WallCutError", "broken", "buried_feet",
           "cut", "faults", "read", "stated_faces"]

#: the columns of a face stand on one lattice of this step, so stacked courses meet
STATION_M = 0.5
#: a wall is no lower at its highest place (at the head of a ramp it runs out to nothing,
#: KMSO 46.920146,-114.085069), nor a course of one (KPHX: a kerb with a fence on it), and two
#: levels nearer than ``RIM_M`` are one
TALL_M, COURSE_TALL_M, RIM_M = 1.2, 0.5, 0.5
#: how far over the low ground a wall's foot may stand, wall and ground of two models
FOOT_M = 1.0
#: how far from a wall the level beside it may end where none is drawn between (KPHX has a yard
#: drawn 5.8 m short of its wall), and how far behind it the high ground may begin
REACH_M, FAR_M = 8.0, 24.0
#: a level that ends no further than this from a wall ends at it
APART_AT_M = 1.5
#: a floor that falls this much is a ramp, and one this near its foot is led to by it
RAMP_M = 1.0
#: how far behind a face the ground a model draws itself is read (``Ground.treads``)
TREAD_M = 1.2
#: a level we inferred that is no wider is a wall's own foot (three cells of
#: ``airport/underside_grid``, which looks from no narrower floor)
FOOTING_M = 3.0
#: a wall is no shorter, nor is one with nothing drawn on one side
SHORT_M, ALONE_M = 3.0, 10.0
#: faces over one another with no more open between are courses of one
COURSE_M = 0.3
#: faces with less open between them are one wall; a wall is at most ``THICK_M`` thick
ONE_WALL_M, THICK_M = 1.0, 2.6
#: a block thicker than this between two levels is a wall by its front face alone
BLOCK_M = 10.0
#: under this thick a wall is one sheet, and its back is set this far behind its front
SHEET_FROM_M, SHEET_M = 0.05, 0.5
#: how far an apron comes to a wall, and a contact it has with a plan of his may move there
PAST_M = 3.0
#: what is drawn narrower than this beside a wall is not what stands there (m)
SLIVER_M = 0.2
#: two points this near are one, a point this near a line is on it, and no triangle of the
#: map is thinner
HAIR_M = 0.01
#: a point this near a line at a wall is made one of its own (:func:`_on_lines`); near its
#: end that is as far as the root of two times this from it (:func:`_welds`)
ON_LINE_M = 2.0 * HAIR_M
#: two points of the map this near are doubles
SAME_M = 1e-3
#: two levels nearer than this are one, where a plan's own heights are read beside a wall
SAME_LEVEL_M = 1.0
#: a station's step may be a slope of the survey (KPHX 33.437311,-112.010912: most of the wall must
#: be clear of that), or off the survey, under :data:`SAME_LEVEL_M` and the body goes on up past it
#: (a storey, a fence, a pier: KPHX 33.434807,-112.001104): somewhere the wall must have more
SLOPE, DOUBTED = 1, 2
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

#: airside pavement that aircraft roll through, and of it what loses nothing at a wall: the
#: runway family.  A junction and a connector end at one as an apron does (the gap is the wall's)
_KEEPS = ("runway", "runway_crossing", "primary_parallel", "secondary_parallel", "stub",
          "junction", "cross_connector")
_FIXED = _KEEPS[:5]
#: what no wall gives a height to, nor a contact with a plan of the author's
AIRCRAFT = (*_KEEPS, "apron")
#: a cell with no floor of its own that stands at the bottom of a cut
_CUT_ROLES = ("tunnel_trench", "tunnel_ramp")
_WALL_ROLE, _OPEN_ROLE = "retaining_wall", "graded_strip"


class Touch(_t.NamedTuple):
    """An edge of the map with low ground on one side and what stands over :data:`BARE_M` higher
    on the other: no wall between, nor a slope, which would have its own height there."""

    role: str                   #: of the high side
    ref: str
    low_ref: str
    long: float
    low: float
    high: float
    stated: bool                #: ``high`` is a level of the ground; else the survey's, past the
                                #: walls' smear, as deep as :data:`REACH_M` into the face
    at: tuple[float, float]


class WallCutError(RuntimeError):
    """The map cut along the walls has a fault no solve can mend: the build stops
    (``args[1]``: the faces, the walls, the faces cut, the report)."""

    def __str__(self) -> str:
        return str(self.args[0])


def _parts(g, least: float = 0.0) -> list:
    return [p for p in shapely.get_parts(g).tolist()
            if p.geom_type == "Polygon" and p.area > least]


def _whole(rings: np.ndarray) -> np.ndarray:
    """``rings`` (``(n, 4, 2)``) as polygons, one that crosses itself as its hull (KDFW: ten a hair
    wide, and GEOS refused the whole plan)."""
    q = shapely.polygons(rings)
    bad = ~shapely.is_valid(q)
    q[bad] = shapely.convex_hull(shapely.multipoints(rings[bad]))
    return q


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
    lies: np.ndarray            #: what ``lies_over`` put on the pack's own heights
    pairs: np.ndarray           #: (m, 2) stations next to one another
    wall: np.ndarray            #: the wall each station is of
    beyond: np.ndarray          #: the survey behind it where it is ground again (``smear``)
    before: np.ndarray          #: how far in front of it the high ground is drawn on
    past: np.ndarray            #: how far behind it the low ground is
    alone: np.ndarray           #: nothing is drawn on one of its sides
    not_ours: np.ndarray        #: it goes on up as a storey over the ground behind (``roof``): a
                                #: wall that is so over most of its length is none
    drawn: np.ndarray           #: its model draws the ground beside it itself, over ours
    faint: np.ndarray           #: the step is a :data:`SLOPE` of the survey there, or one to be
                                #: :data:`DOUBTED`: a wall only where it runs on from a clear one
    run: np.ndarray             #: (n, 2) how far its front face goes on past the station
                                #: (:class:`_Columns`)
    foot_on: np.ndarray         #: the shape of the author's plan ``low`` was read on (:func:`_shape_of`;
                                #: "": our own pavement or open ground)

    def __len__(self) -> int:
        return len(self.front)

    def __getstate__(self) -> dict:
        return fields_of(self)

    def take(self, k) -> "WallBodies":
        """The stations ``k``, without what joins them."""
        return _dc.replace(self, pairs=np.zeros((0, 2), int), **{
            f.name: getattr(self, f.name)[k] for f in _dc.fields(self)
            if f.name != "pairs"})

    def cut_ours(self) -> "WallBodies | None":
        """Those that part our ground: a terrace a model draws itself stands over it (owner
        RULINGS 2026-12-22: KMRY 36.582611,-121.831465)."""
        k = np.flatnonzero(~_most(self, self.drawn))
        return _joined(self.take(k)) if len(k) else None

    def bands(self, before, behind, back: bool = False) -> tuple[np.ndarray, np.ndarray]:
        """``(quads, the stations of each)`` between two offsets from the front (``back``:
        the back) face, positive toward the high side, per station or one for all."""
        face = self.back if back else self.front
        return self._quads(face + np.reshape(before, (-1, 1)) * self.toward,
                           face + np.reshape(behind, (-1, 1)) * self.toward)

    def _quads(self, a, b) -> tuple[np.ndarray, np.ndarray]:
        i, j = self.pairs.T
        q = _whole(np.stack([a[i], a[j], b[j], b[i]], 1))
        k = shapely.area(q) > 1e-6
        return q[k], self.pairs[k]

    @_ft.cached_property
    def plan(self):
        """The ground the walls stand on: between their faces, as long as their model, the
        bends filled to where the lines on either side meet, two stretches under 1 m apart joined."""
        q, on = self._quads(self.front, self.back)
        out = self._set_out(on)
        i, j = on[out].T                # (as deep as the shallower of the two)
        d = np.minimum(self.thick[i], self.thick[j])[:, None]
        body = _union([*q[~self._turns(on) & ~out], *self._bends(), *self._tips(), *_whole(
            np.stack([self.back[i] - d * self.toward[i], self.back[j] - d * self.toward[j],
                      self.back[j], self.back[i]], 1))])
        body = shapely.simplify(body, 0.008)
        half = 0.49 * ONE_WALL_M
        closed = body.buffer(half, join_style="mitre", mitre_limit=2.0).buffer(
            -half, join_style="mitre", mitre_limit=2.0).difference(body)
        return _union([p for p in (*_parts(body, 0.02), *_parts(closed, 0.03))])

    def _set_out(self, pairs) -> np.ndarray:
        """Which stations next to one another have fronts that are not one line (a pier's side)."""
        i, j = pairs.T
        return ~self._turns(pairs) & (np.abs(np.einsum(
            "ij,ij->i", self.front[j] - self.front[i], self.toward[i])) >= 0.45)

    def _tips(self) -> np.ndarray:
        """From the last station of a wall or of a pier to the end of its model (KPHX
        33.434670,-112.003454: 1.00 m)."""
        pairs = self.pairs[~self._set_out(self.pairs)]
        i, j = np.concatenate([pairs, pairs[:, ::-1]]).T
        left = np.c_[-self.toward[:, 1], self.toward[:, 0]]
        on = np.zeros((len(self), 2), bool)
        on[i, (np.einsum("ij,ij->i", self.front[j] - self.front[i], left[i]) > 0).astype(int)] = True
        k, side = np.nonzero(~on & (self.run > 1e-3))
        d = (self.run[k, side] * (2 * side - 1))[:, None] * left[k]
        return shapely.polygons(np.stack(
            [self.front[k], self.front[k] + d, self.back[k] + d, self.back[k]], 1))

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
    def metres(self) -> np.ndarray:
        """How much of its wall each station stands for: they are :data:`STATION_M` apart in x or
        in y, up to 1.41 times as far along a wall that runs across both."""
        return STATION_M / np.maximum(np.abs(self.toward).max(1), 0.5)

    def long(self) -> np.ndarray:
        """Per station the length of its wall."""
        return np.bincount(self.wall, self.metres)[self.wall] if len(self) else np.zeros(0)

    @_ft.cached_property
    def slopes(self) -> np.ndarray:
        """How far before a wall's end the high ground may start down, at most (4B): a third
        of the wall, so that what is between the two slopes of a short one stands whole."""
        return self.long() / 3.0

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
            k = np.flatnonzero(self.wall == w)
            one = np.unique(np.round(self.front[k] / STATION_M), axis=0, return_index=True)[1]
            out[int(w)] = float(self.metres[k[one]].sum())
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
    run: np.ndarray             #: (n, 2) how far the face goes on past it, to the normal's right
                                #: and left, where it ends before the next column (else 0)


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
                    np.nanmax(z, 1), group[k],
                    np.c_[along[on] - s[k].min(1), s[k].max(1) - along[on]]))
    at, n, foot, top, group, run = (np.concatenate(q) for q in zip(*out, strict=True))
    if not len(at):
        return _Columns(at, n, foot, top, group, run)
    way = np.round(np.arctan2(n[:, 1], n[:, 0]) / (np.pi / 8.0)).astype(int) % 16
    _u, of = np.unique(np.c_[np.round(at / 0.05).astype(np.int64), way], axis=0,
                       return_inverse=True)
    order = np.lexsort((foot, of.ravel()))
    of, foot, top = of.ravel()[order], foot[order], top[order]
    apart = 1.0 + np.ptp(np.r_[foot, top])              # (the peaks of one place alone)
    peak = np.maximum.accumulate(top + of * apart) - of * apart
    first = np.flatnonzero(np.r_[True, (of[1:] != of[:-1]) | (foot[1:] > peak[:-1] + COURSE_M)])
    one = order[first]
    # (of courses on one another the longest)
    run = np.maximum(np.maximum.reduceat(run[order], first), 0.0)
    ends = run < STATION_M / np.abs(n[one]).max(1)[:, None] - 1e-6
    return _Columns(at[one], n[one], foot[first], np.maximum.reduceat(top, first), group[one],
                    np.where(ends, run, 0.0))


def _lifted(faces: tuple[np.ndarray, np.ndarray], lies: _t.Mapping[int, float]) -> _Columns:
    """The columns of the upright ``faces`` as high as each structure ``lies``."""
    c = _columns(np.asarray(faces[0], float), np.asarray(faces[1], int))
    if not len(c.at):
        return c
    lift = _lies_at(c.group, lies)
    c = c._replace(foot=c.foot + lift, top=c.top + lift)
    return _Columns(*(q[c.top - c.foot >= COURSE_TALL_M] for q in c))


def _lies_at(group: np.ndarray, lies: _t.Mapping[int, float]) -> np.ndarray:
    of, at = np.unique(np.asarray(group, int), return_inverse=True)
    return np.array([lies.get(int(g), 0.0) for g in of] or [0.0])[at.ravel()]


class _Stretches(_t.NamedTuple):
    """What a line across a face meets, 0 at the face: the line, the thing, from and to (m), and
    the same of all the pavement of ours it is one piece with."""

    line: np.ndarray
    thing: np.ndarray
    span: np.ndarray
    whole: np.ndarray


class _Grounds(_t.NamedTuple):
    """The ground on either side of a face, per line across it (the low side is negative)."""

    ok: np.ndarray              #: two levels part there
    low: np.ndarray
    high: np.ndarray
    stands: np.ndarray          #: a wall's foot is no higher: near the low ground, not the high
    slope: np.ndarray           #: ``high``, brought to the face down the slope behind it
    since: np.ndarray           #: how far in front of the face the high ground is drawn
    begins: np.ndarray          #: where it begins behind it
    past: np.ndarray            #: how far behind the face low ground is drawn
    under: np.ndarray           #: the same of what is no inferred level (``Levels.inferred``)
    seen: np.ndarray            #: the highest the survey stands over it (``past``)
    alone: np.ndarray           #: nothing is drawn on one side
    roof: np.ndarray            #: a floor under a storey over the ground outside is a building's
                                #: own, and its front no wall, where that rises above this
    read: np.ndarray            #: the high ground is at the survey
    on: np.ndarray              #: the highest stated level as low that lies right behind the face
    rough: np.ndarray           #: one of the two is off the survey
    off: np.ndarray             #: how far in front of the face the low ground ends (0: at it)
    foot_on: np.ndarray         #: the level ``low`` was read on (-1: no stated one)


def _level_of(s: Surface):
    """Its ``polygon`` without what is steeper than ground lies (1 in 1): there the author's mesh
    draws a step, over the metres to its next point (KMRY 36.586937,-121.849169)."""
    n = np.cross(s.faces[:, 1] - s.faces[:, 0], s.faces[:, 2] - s.faces[:, 0])
    flat = np.abs(n[:, 2])
    steep = (np.hypot(n[:, 0], n[:, 1]) > flat) & (flat > 1e-6)
    return s.polygon if not steep.any() else shapely.difference(
        s.polygon, shapely.union_all(shapely.polygons(s.faces[steep, :, :2])))


class _Levels:
    """EVERY LEVEL OF THE GROUND, whatever walls there are (owner 2026-12-30): what the author
    draws and ours beside it (``surfaces``) at the heights stated, our pavement (``ours``,
    ``(polygon, role)``) and open ground at the survey, read past what a wall smears of it.

    * A pad under a building is no low ground, but one that slopes down like a ramp, and one a
      ramp leads down to (owner: KMSO's yard; not the hangars' foundations there).
    * Of two things on the low side the stated one is the ground, where it is the lower.
    * A level we inferred round a model's feet runs on under the wall as its foot (KPHX
      33.434554,-112.006729): the ground behind is looked for past it.
    * With nothing stated on either side the ground's own slope is no step.
    * Where a model draws the ground behind its wall itself (``treads``) and we have none
      there, or ours at another height than it, the survey states no level (owner RULINGS
      2026-12-22: KMRY 36.582611,-121.831465, a terraced hillside)."""

    def __init__(self, surfaces: _t.Sequence[Surface], ours: _t.Sequence[tuple], dem, law,
                 treads: "tuple[np.ndarray, np.ndarray] | None", lies: _t.Mapping[int, float]):
        self.surfaces, self.dem, self.stated = surfaces, dem, len(surfaces)
        self.storey = storey_m(law)
        more = np.zeros(len(ours), bool)
        self.pad = np.r_[np.array([s.pad for s in surfaces], bool), more]
        self.inferred = np.r_[np.array([s.ours for s in surfaces], bool), more]
        self.air = [p for p, role in ours if role_side(law, role) == "airside"]
        self.low = ~self.pad
        self.low[:self.stated] |= self._ramps()
        self.polys = np.array([*(_level_of(s) for s in surfaces), *(p for p, _r in ours)], object)
        self.tree = shapely.STRtree(self.polys)
        self.treads = None
        if treads is not None and len(treads[0]):
            at, z = treads[0][:, :2], treads[0][:, 2] + _lies_at(treads[1], lies)
            self.treads = cKDTree(at), z, shapely.STRtree(shapely.points(at))

    def _ramps(self) -> np.ndarray:
        """The pads that slope down like a ramp, and those at the foot of one."""
        z = np.array([(s.faces[..., 2].min() + s.lift, np.ptp(s.faces[..., 2]))
                      for s in self.surfaces]).reshape(-1, 2)
        ramp = self.pad[:self.stated] & (z[:, 1] >= RAMP_M)
        polys = np.array([s.polygon for s in self.surfaces], object)
        i, j = shapely.STRtree(polys).query(polys[ramp], predicate="dwithin", distance=RAMP_M)
        led = j[np.abs(z[j, 0] - z[np.flatnonzero(ramp)[i], 0]) < COURSE_M]
        out = ramp.copy()
        out[led] = True
        return out

    def survey(self, at: np.ndarray, way: np.ndarray, off) -> np.ndarray:
        return np.asarray(self.dem.z_many(*(at + np.reshape(off, (-1, 1)) * way).T), float)

    def across(self, at: np.ndarray, way: np.ndarray, reach: np.ndarray) -> _Stretches:
        """What the lines through ``at`` meet within ``reach`` of it on either side."""
        ray = shapely.linestrings(np.stack([at - reach[:, None] * way,
                                            at + reach[:, None] * way], 1))
        i, j = self.tree.query(ray, predicate="intersects")
        piece, of = shapely.get_parts(shapely.intersection(ray[i], self.polys[j]),
                                      return_index=True)
        long = shapely.length(piece) > SLIVER_M
        piece, i, j = piece[long], i[of[long]], j[of[long]]
        ends = [np.einsum("ij,ij->i", shapely.get_coordinates(shapely.get_point(piece, e))
                          - at[i], way[i]) for e in (0, -1)]
        return self._one(i, j, np.sort(np.stack(ends, 1), axis=1))

    def turned(self, s: _Stretches) -> _Stretches:
        """The same seen from the other side."""
        return self._one(s.line, s.thing, -s.span[:, ::-1])

    def _one(self, i, j, x) -> _Stretches:
        order = np.lexsort((x[:, 0], i))
        i, j, x = i[order], j[order], x[order]
        if not len(i):
            return _Stretches(i, j, x, x)
        new = np.r_[True, (i[1:] != i[:-1]) | (np.minimum(j[1:], j[:-1]) < self.stated)
                    | (x[1:, 0] - x[:-1, 1] >= SHEET_FROM_M)]
        first = np.flatnonzero(new)
        whole = np.c_[np.minimum.reduceat(x[:, 0], first), np.maximum.reduceat(x[:, 1], first)]
        return _Stretches(i, j, x, whole[np.cumsum(new) - 1])

    def _heights(self, s: _Stretches, on, at, way, back, side: int
                 ) -> tuple[np.ndarray, np.ndarray]:
        """``(level, how far off it was read)`` of the stretches ``on`` toward the face: a
        stated one right there, pavement by the survey read inside it away from the face."""
        z, off = np.full(len(on), np.nan), np.zeros(len(on))
        k = np.flatnonzero(on)
        at, way, x, w, j = at[s.line[k]], way[s.line[k]], s.span[k], s.whole[k], s.thing[k]
        near = np.clip(0.1 * side, x[:, 0], x[:, 1])
        near = near + np.clip(x.mean(1) - near, -0.1, 0.1)
        there = at + near[:, None] * way
        for q in np.unique(j[j < self.stated]):
            z[k[j == q]] = self.surfaces[int(q)].at(there[j == q])
        m = np.flatnonzero(j >= self.stated)
        if len(m):
            deep = np.minimum(back[s.line[k[m]]],
                              0.75 * np.abs(w[m, 0 if side < 0 else 1] - near[m]))
            read = np.stack([self.survey(there[m], way[m], side * f * deep)
                             for f in (0.25, 0.5, 0.75, 1.0)])
            z[k[m]] = read.min(0) if side < 0 else read.max(0)
            off[k[m]] = np.abs(near[m]) + deep
        return z, off

    def _to_face(self, at, way, off, z) -> np.ndarray:
        """``z``, read ``off`` a face, brought to it up or down the slope the ground has there,
        no further than the survey stands at the face."""
        rise = (self.survey(at, way, off) - self.survey(at, way, 1.75 * off)) / 0.75
        here = self.survey(at, way, np.zeros(len(at)))
        return np.where(off < 0.0, np.clip(z + rise, z, np.maximum(here, z)),
                        np.clip(z + rise, np.minimum(here, z), z))

    def beside(self, at, way, back, s: _Stretches, wide: bool = False) -> _Grounds:
        """The ground on either side of the faces at ``at``, low before and high behind (``way``),
        the survey smeared over ``back`` of each (``wide``), or no further than its own rise there
        smears: what it rises further off is a slope."""
        n, (i, j, x, _w) = len(at), s
        rise = self.survey(at, way, back) - self.survey(at, way, -back)
        if not wide:
            back = np.minimum(back, 2.0 * np.clip(rise, 1.5, 8.0))
            rise = self.survey(at, way, back) - self.survey(at, way, -back)
        here = (x[:, 0] < -SHEET_FROM_M) & (x[:, 1] > -REACH_M)
        z, off = self._heights(s, here & self.low[j], at, way, back, -1)
        away = np.maximum(-x[:, 1], 0.0)
        a = _first(i, n, away, np.isfinite(z))
        # (what starts less than a tread before the face and runs on behind it is the ground there)
        his = _first(i, n, away, np.isfinite(z) & (j < self.stated) & (
            (x[:, 0] <= -TREAD_M) | (x[:, 1] <= TREAD_M)))
        lower = (his >= 0) & (np.r_[z, np.inf][his] < np.r_[z, np.inf][a])
        a = np.where(lower, his, a)
        low, read = np.r_[z, np.nan][a], -np.r_[off, 0.0][a]
        bare = np.bincount(i[here], minlength=n) == 0       # open ground before it
        low[bare], read[bare] = self.survey(at[bare], way[bare], -back[bare]), -back[bare]

        there = (x[:, 1] > SHEET_FROM_M) & (x[:, 0] < FAR_M) & np.isfinite(low[i])
        z, off = self._heights(s, there, at, way, back, 1)
        starts = np.maximum(x[:, 0], 0.0)
        up = there & (z >= low[i] + RIM_M)
        b = _first(i, n, starts, up)
        high, over = np.r_[z, np.nan][b], np.r_[off, 0.0][b]
        begins = np.r_[starts, np.inf][b]
        since = np.maximum(-np.r_[x[:, 0], np.inf][b], 0.0)
        on = np.full(n, -np.inf)
        k = np.flatnonzero(there & ~up & (j < self.stated) & (starts < TREAD_M) & (
            x[:, 1] > TREAD_M))
        np.maximum.at(on, i[k], z[k])
        past, under = np.zeros(n), np.zeros(n)
        ends = np.minimum(x[:, 1], begins[i])
        for far, of in ((past, True), (under, ~self.inferred[j])):
            m = there & ~up & (starts < begins[i]) & of
            np.maximum.at(far, i[m], ends[m])
        k = np.flatnonzero(np.isfinite(low) & ~bare & (begins > past + REACH_M)
                           & (past < FAR_M - 0.1))          # open ground behind it
        over[k] = past[k] + back[k]
        high[k], begins[k], since[k] = self.survey(at[k], way[k], over[k]), past[k], 0.0
        alone = bare.copy()
        alone[k] = True

        both = np.isfinite(low + high)
        thing = np.r_[j, len(self.polys)]
        surveyed = thing[a] >= self.stated, (thing[b] >= self.stated) | (alone & ~bare)
        k = np.flatnonzero(both & surveyed[0] & surveyed[1])
        low[k] = self._to_face(at[k], way[k], read[k], low[k])
        high[k] = self._to_face(at[k], way[k], over[k], high[k])
        slope, k = high.copy(), np.flatnonzero(both & surveyed[1])
        slope[k] = self._to_face(at[k], way[k], over[k], high[k])

        ok = np.isfinite(low) & (begins < FAR_M) & (
            high - low >= np.where(alone, SAME_LEVEL_M, RIM_M)) & (
            wide | ~surveyed[0] | (rise >= (high - low) / 2.0)
            | ~surveyed[1] & (begins <= APART_AT_M) & (rise >= RIM_M))
        # (low ground off the survey: the survey has half of the step, or the high ground is stated
        # right behind and the survey rises at all.  KPHX 33.440986,-112.037722: a pier 6 m behind
        # the top of a bank)
        # (nor on a hump of the survey no wider than the track or the deck that made it)
        ok &= ~surveyed[1] | (self.survey(at, way, np.full(n, 2.0 * REACH_M)) >= (low + high) / 2.0)
        # (nor on a strip no wider than a track between two of the author's low grounds that the
        # survey does not rise to; a pad of ours before the second is high ground: KPHX
        # 33.436310,-111.997809, the end of a pit)
        his = _first(i, n, starts, up & ~self.low[j])
        m = there & ~up & (j < self.stated) & (starts > begins[i]) & (
            starts < np.minimum(begins[i] + REACH_M, np.r_[starts, np.inf][his][i]))
        ok &= ~surveyed[1] | (rise >= (high - low) / 2.0) | (np.bincount(i[m], minlength=n) == 0)
        # (his low ground and our survey are each a metre off: less than two apart is no step where
        # the survey has none, KPHX 33.434597,-111.997938)
        ok &= wide | surveyed[0] | ~surveyed[1] | (rise >= RIM_M) | (
            high - low >= 2.0 * SAME_LEVEL_M)
        seen, k = np.full(n, np.inf), np.flatnonzero(ok & (past > SMEAR_M))
        if len(k):
            seen[k] = np.max([self.survey(at[k], way[k], f * past[k])
                              for f in (0.3, 0.45, 0.6, 0.75, 0.9)], axis=0)
        roof = np.where(np.r_[~self.low, False][thing[b]] & (high - low < self.storey),
                        high + self.storey, np.inf)
        return _Grounds(ok, low, high, low + np.minimum(FOOT_M, 0.5 * (high - low)), slope,
                        since, begins, past, under, seen, alone, roof, surveyed[1], on,
                        surveyed[0] | surveyed[1], np.where(a >= 0, np.r_[away, 0.0][a], 0.0),
                        np.where(surveyed[0] | bare, -1, thing[a]))

    def drawn_by_a_model(self, xy, low, level, top, bare) -> np.ndarray:
        """Where behind walls that end at ``top`` a model draws the ground itself (its treads are
        a metre apart along a face) and we have none there (``bare``), or ours is at the surveyed
        ``level``, another height.  What it draws over the top is a storey or a roof (KPHX
        33.436139,-112.000379: the terminal's, 5 m over), what at the ``low`` ground a floor
        under the high (KPHX 33.436089,-112.003110)."""
        out = np.zeros(len(xy), bool)
        if self.treads is not None:
            tree, z, _by = self.treads
            for i, js in enumerate(tree.query_ball_point(xy, 0.6)):
                out[i] = any(low[i] + RIM_M < z[j] < top[i] + RIM_M and (
                    bare[i] or abs(z[j] - level[i]) >= SAME_LEVEL_M) for j in js)
        return out

    def terraced(self, at, way, foot, top, g: _Grounds) -> _Grounds:
        """The same where the model of the faces, from ``foot`` to ``top``, draws the ground beside
        them itself: before a row of a terrace that is the top of the row it stands on, behind it
        its own (KMRY 36.582274,-121.832910).  A face with that at its top in front of it has no
        low ground there, whatever lies under the terrace (KMRY 36.582130,-121.832776)."""
        if self.treads is None:
            return g._replace(ok=np.zeros(len(at), bool))
        tree, z, by = self.treads
        i, j = by.query(shapely.linestrings(np.stack(
            [at - REACH_M * way, at + 2.0 * TREAD_M * way], 1)), predicate="dwithin", distance=0.6)
        off = np.einsum("ij,ij->i", tree.data[j] - at[i], way[i])
        first = [np.r_[z, np.nan][np.r_[j, len(z)][_first(i, len(at), np.abs(off), on)]]
                 for on in ((off < 0.0) & (z[j] >= foot[i] - FOOT_M),
                            (off > 0.0) & (np.abs(z[j] - top[i]) < FOOT_M))]
        before, behind = first
        low = np.where(np.isfinite(before), before, g.low)
        held = np.isfinite(behind)
        k = np.flatnonzero(held)                # (a flat roof is no ground: none is that high there)
        off = [self.survey(at[k], way[k], f * REACH_M) for f in (0.5, 0.75, 1.0, 2.0)]
        # (nor a track's bed, KPHX 33.435321,-111.992996: over a step the survey rises)
        fore = np.min([self.survey(at[k], way[k], -f * REACH_M) for f in (0.5, 0.75, 1.0)], axis=0)
        rear = np.minimum(np.max(off[:3], axis=0), off[3])
        middle, half = (low + behind)[k] / 2.0, (behind - low)[k] / 2.0
        held[k] = (rear >= middle) & ((fore <= middle) | (rear - fore >= half))
        high = np.where(held, behind, g.high)
        none, over = np.zeros(len(at)), held | np.isfinite(before)    # (what is under it is buried)
        return g._replace(
            ok=over & (g.on < foot - COURSE_M) & ~(before > top - RIM_M)
            & (high - low >= RIM_M) & (held | (g.begins < FAR_M)),
            low=low, high=high, slope=np.where(held, high, g.slope),
            stands=low + np.minimum(FOOT_M, 0.5 * (high - low)),
            since=np.where(held, none, g.since), begins=np.where(held, none, g.begins),
            past=np.where(over, none, g.past), under=np.where(over, none, g.under),
            alone=g.alone & ~held, roof=np.where(held, np.inf, g.roof), read=none > 0,
            off=np.where(np.isfinite(before), none, g.off),
            foot_on=np.where(np.isfinite(before), -1, g.foot_on))

    def wrong_way(self, b: WallBodies) -> np.ndarray:
        """The stations that read a body from the back: it holds one step, the greater of the two
        where they differ, else the one the survey goes up (KPHX 33.434839,-111.998250: a street
        and a floor at its level behind the wall, the pad between them inside it)."""
        i, js = np.arange(len(b)), cKDTree(b.front).query_ball_point(b.back, STATION_M)
        i, j = np.repeat(i, [len(q) for q in js]), np.concatenate([np.zeros(0, int), *js]).astype(int)
        k = np.einsum("ij,ij->i", b.toward[i], b.toward[j]) < -0.9
        i, j = i[k], j[k]
        more = (b.high - b.low)[j] - (b.high - b.low)[i]
        falls = self.survey(b.front[i], b.toward[i], -REACH_M) - self.survey(
            b.front[j], b.toward[j], -REACH_M)
        out = np.zeros(len(b), bool)
        out[np.where(np.where(np.abs(more) >= RIM_M, more, falls) > 0.0, i, j)] = True
        return out

    def both_air(self, b: WallBodies) -> np.ndarray:
        """The stations in the middle of aircraft pavement: with it on both sides (no strip of an
        apron a wall cut off, KBIL 45.804077,-108.535735: 1 m behind one) and through them (KBIL
        45.803846,-108.542063: two aprons 1.2 m apart in height, a gap along the wall)."""
        out, air = np.ones(len(b), bool), shapely.STRtree(self.air)
        for xy in (b.front - 0.4 * b.toward, b.back + 0.4 * b.toward, (b.front + b.back) / 2.0,
                   b.front - PAST_M * b.toward, b.back + PAST_M * b.toward):
            on = np.zeros(len(b), bool)
            on[air.query(shapely.points(xy), predicate="within")[0]] = True
            out &= on
        return out


    def behind_another(self, b: WallBodies) -> tuple[np.ndarray, np.ndarray]:
        """ONE STEP IS HELD ONCE.  The stations whose low ground is a level we inferred, past
        another wall that has high ground there: the level is that wall's foot (KPHX
        33.436257,-111.998056: a pit 1.3 m wide and 45 m long between the terminal and a ramp).
        And the stations of those other walls: where the wall behind stands all the same, the
        ground between is its low ground (KPHX 33.434888,-112.002159: the parapet of a trough)."""
        tree, out = shapely.STRtree(self.polys[self.inferred & self.low]), np.zeros(len(b), bool)
        at = shapely.points(b.front - (b.before + APART_M)[:, None] * b.toward)
        out[tree.query(at, predicate="within")[0]] = True
        k = np.flatnonzero(b.past > APART_AT_M)      # (nearer, it ends at the wall)
        ends = b.back[k] + b.past[k, None] * b.toward[k]
        behind = shapely.linestrings(np.stack([b.back[k], ends], 1))
        i, j = shapely.STRtree(behind).query(at, predicate="dwithin", distance=APART_M)
        both = (b.wall[i] != b.wall[k[j]]) & (b.high[k[j]] - b.low[i] >= RIM_M) & out[i]
        mine, before = np.zeros((2, len(b)), bool)
        mine[i[both]], before[k[j[both]]] = True, True
        return mine, before


def _first(line: np.ndarray, n: int, key: np.ndarray, ok: np.ndarray) -> np.ndarray:
    """Per line the row of least ``key`` among those that are ``ok`` (-1: none)."""
    k = np.flatnonzero(ok)
    k = k[np.lexsort((key[k], line[k]))]
    of, first = np.unique(line[k], return_index=True)
    out = np.full(n, -1)
    out[of] = k[first]
    return out


def _body(c: _Columns, near: np.ndarray, col: int, way: np.ndarray, g: _Grounds, q: int
          ) -> tuple[float, float, float, bool] | None:
    """``(how thick, its top, the ground behind, is it a building's front)`` of the one solid that
    parts the two grounds at the face ``col``, of the columns ``near`` it: it stands on the low
    ground, its faces no further apart than :data:`ONE_WALL_M` of open, or a wall's thickness where
    they are as high as one another (KPHX 33.434710,-112.004731), its courses on one another, and it holds at least half of the step (KPHX 33.436200,-112.000876: its top is under a deck), or,
    at the toe of a bank, no more than its own part (KMRY 36.586715,-121.850045).
    Where another wall stands behind it and nobody drew the ground between, that is a shelf at its
    top (3B, 2026-12-29). None: another body stands between the low ground and the face (KPHX
    33.436554,-112.010377), or that ground is low ground, or low ground runs on behind it, or all
    the high ground is under the solid itself and the low ground goes on past that (a train's box,
    KPHX 33.434835,-112.006283)."""
    low, high, begins = g.low[q], g.high[q], g.begins[q]
    d = c.at[near] - c.at[col]
    x, turn = d @ way, c.normal[near] @ way
    line = (np.abs(d @ np.array([-way[1], way[0]])) < 0.3) & (np.abs(turn) > 0.9)
    near, x, turn = near[line], x[line], turn[line]
    stands = (c.foot[near] <= g.stands[q]) & (c.top[near] >= low + RIM_M)
    front, shut = stands & (turn > 0), stands & (turn < 0)
    fronts, backs = np.sort(x[front]), np.sort(x[shut])
    # (a face that ends under half of the step is no front where one behind it does not: the side of
    # the track slab at a wall's foot, KPHX 33.434835,-112.002772)
    tall = fronts[[c.top[near[front & (np.abs(x - f) < 0.3)]].max() >= low + 0.5 * (high - low)
                   for f in fronts]]
    if len(tall) and 0.02 < tall[tall > -0.02].min(initial=np.inf) <= begins + 0.3:
        return None

    def crown(a, b):
        return c.top[near[front & (x >= a - 0.02) & (x <= b + 0.02)]].max()

    def closed(at):
        """Where the wall whose front stands ``at`` is closed, whatever faces are within it."""
        top = crown(at, at)
        end = x[shut & (x >= at) & (np.abs(c.top[near] - top) < 0.1)].min(initial=np.inf)
        return end if end - at < THICK_M else at

    def one(a, b):
        between = backs[(backs >= a - 0.02) & (backs <= b + 0.02)]
        return b - max(closed(a), between.max(initial=a)) < (
            THICK_M if abs(crown(min(a, 0.0), a) - crown(b, b)) < 0.1 else ONE_WALL_M)

    before = tall[tall < -0.02]
    if len(before) and (one(before.max(), 0.0) or before.max() > -g.off[q]):
        return None                             # (the face before it is this wall's front)
    back, holds, shelf = 0.0, 0.5 * (low + high), False
    for f in fronts[(fronts > 0.02) & (fronts <= begins + 0.3)]:
        if not one(back, f):
            shelf = g.past[q] <= max(back, closed(back)) + SLIVER_M
            if not shelf and not holds <= g.seen[q] < np.inf:
                return None
            break                           # (else the survey stands high between the two)
        back = f
    back = max(back, closed(back))
    if len(ends := backs[backs >= back - 0.02]) and ends.min() <= min(
            begins + APART_AT_M, BLOCK_M):
        back = ends.min()
    own = near[stands & (x >= -0.02) & (x <= back + 0.02)]
    foot, top = c.foot[own].min(), c.top[own].max()
    over = near[(x >= -0.3) & (x <= back + 0.3)]
    for k in over[np.argsort(c.foot[over])]:
        if c.foot[k] <= top + COURSE_M:
            top = max(top, c.top[k])
    if (top < low + max(0.5 * (g.slope[q] - low) * (begins <= back + APART_AT_M), RIM_M)
            or g.under[q] > back + (THICK_M if foot <= low + COURSE_M else APART_AT_M)
            or g.past[q] > back + SMEAR_M and g.seen[q] < holds
            or g.past[q] >= back > THICK_M and (g.read[q] or begins > back + APART_AT_M)):
        return None
    housed = bool(top > g.roof[q])
    if top < high:                              # (never over the top where nothing is drawn: 1B)
        high = min(g.slope[q], top) if shelf or g.alone[q] else g.slope[q]
    return (back, top, high, housed) if high - low >= RIM_M else None


def _joined(b: WallBodies) -> WallBodies:
    """One station per place (a front and a back face give the same one), those next to one
    another joined into walls; what is no wall is dropped."""
    b = b.take(np.argsort(-b.thick, kind="stable"))
    gone = np.zeros(len(b), bool)
    for i, j in sorted(cKDTree(b.front).query_pairs(0.2)):
        if not gone[i] and b.toward[i] @ b.toward[j] > 0.9:
            gone[j] = True
    b = b.take(np.flatnonzero(~gone))
    pairs = cKDTree(b.front).query_pairs(2.0, output_type="ndarray").reshape(-1, 2)
    i, j = pairs.T
    d = b.front[j] - b.front[i]
    dist, turn = np.hypot(*d.T), np.einsum("ij,ij->i", b.toward[i], b.toward[j])
    off = np.abs(np.einsum("ij,ij->i", d, b.toward[i]))
    # (a pier before a wall is a part of it: one back, its front set out.  KPHX
    # 33.434670,-112.003454: 3.5 m of a wall were none, 1 m before the rest of it)
    back = b.back[j] - b.back[i]
    flush = np.minimum(off, np.abs(np.einsum("ij,ij->i", back, b.toward[i])))
    beside = np.where(off < 0.45, dist, np.hypot(*back.T))
    level = (np.abs(b.low[i] - b.low[j]) < 1.0) & (np.abs(b.high[i] - b.high[j]) < 1.2)
    pairs = pairs[level & (
        (turn > 0.94) & (beside < 0.8) & (flush < 0.45)
        | (turn > 0.98) & (dist < 2.0) & (off < 0.15)
        | (turn > -0.2) & (turn <= 0.94) & (dist < 1.0))]
    _n, wall = connected_components(coo_matrix(
        (np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(b),) * 2), directed=False)
    b = _dc.replace(b, wall=wall)
    good = b.long() >= SHORT_M
    new = np.cumsum(good) - 1
    return _dc.replace(b.take(np.flatnonzero(good)), pairs=new[pairs[good[pairs].all(1)]],
                       wall=np.unique(wall[good], return_inverse=True)[1])


def _most(b: WallBodies, on: np.ndarray) -> np.ndarray:
    """The stations of the walls that are ``on`` over most of their length."""
    return np.bincount(b.wall, on)[b.wall] > 0.5 * np.bincount(b.wall)[b.wall]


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


def buried_feet(faces: tuple[np.ndarray, np.ndarray], surfaces: _t.Sequence[Surface],
                lies: _t.Mapping[int, float]) -> dict[int, _t.Any]:
    """``{the surface: the part of it that is no ground}``: A BURIED FOOT STATES NO GROUND.  A
    level we inferred, no wider than a wall's foot, that comes to higher ground of the author's with no
    face between them is dug beside what he drew: his ground is the low side of the wall there
    (KPHX 33.436049,-112.007500: the garage's ramp ends 2.5 m short of the wall behind it, whose
    foot runs down to the street, and a trench 1.7 to 5 m deep lay between)."""
    his = [s for s in surfaces if not (s.ours or s.road)]
    c, tree = _lifted(faces, lies), shapely.STRtree([s.polygon for s in his])
    near, out = cKDTree(c.at) if len(c.at) else None, {}
    for n, s in enumerate(surfaces):
        if not s.ours or s.pad or s.polygon.buffer(-0.5 * FOOTING_M, join_style="mitre").area > 0.0:
            continue
        p = np.unique(shapely.get_coordinates(shapely.segmentize(
            shapely.boundary(s.polygon), STATION_M)), axis=0)
        i, j = tree.query(shapely.points(p), predicate="dwithin", distance=APART_AT_M)
        to = shapely.get_coordinates(shapely.get_point(shapely.shortest_line(
            shapely.points(p[i]), tree.geometries[j]), 1))
        z, up = s.at(p), np.full(len(i), -np.inf)
        for k in np.unique(j):
            up[j == k] = his[k].at(to[j == k]) - z[i[j == k]]
        bare = [m for m in np.flatnonzero(up > RIM_M) if near is None or not any(
            c.foot[q] <= z[i[m]] + FOOT_M and c.top[q] >= z[i[m]] + 0.5 * up[m]
            and shapely.LineString([p[i[m]], to[m]]).dwithin(shapely.Point(c.at[q]), SHEET_FROM_M)
            for q in near.query_ball_point(p[i[m]], APART_AT_M))]
        if bare:
            out[n] = shapely.union_all(shapely.points(p[i[bare]])).buffer(FOOTING_M)
    return out


def read(faces: tuple[np.ndarray, np.ndarray], surfaces: _t.Sequence[Surface],
         ours: _t.Sequence[tuple], dem, lies: _t.Mapping[int, float], law,
         treads: "tuple[np.ndarray, np.ndarray] | None" = None) -> "WallBodies | None":
    """The walls (module doc): every level of the ground first (:class:`_Levels`), then each
    body among the upright ``faces`` (``Ground.walls``: triangles, the structure of each) that
    stands between two of them."""
    c, levels = _lifted(faces, lies), _Levels(surfaces, ours, dem, law, treads, lies)
    if not len(c.at):
        return None
    # one line across all the faces of a place that look the same way or back
    turn = np.mod(np.arctan2(c.normal[:, 1], c.normal[:, 0]), np.pi) / (np.pi / 16.0)
    _u, one, of = np.unique(np.c_[np.round(c.at / 0.1), np.round(turn) % 16].astype(np.int64),
                            axis=0, return_index=True, return_inverse=True)
    of, tall = of.ravel(), np.zeros(len(one))
    np.maximum.at(tall, of, c.top - c.foot)
    foot, top = np.full(len(one), np.inf), np.full(len(one), -np.inf)
    np.minimum.at(foot, of, c.foot)
    np.maximum.at(top, of, c.top)
    at, normal, back = c.at[one], c.normal[one], 2.0 * np.clip(tall, 1.5, 8.0)
    met = levels.across(at, normal, FAR_M + back)
    tree, rows = cKDTree(c.at), []
    for way, seen in ((normal, met), (-normal, levels.turned(met))):
        clear = levels.beside(at, way, back, seen).ok
        g = levels.beside(at, way, back, seen, wide=True)
        t = levels.terraced(at, way, foot, top, g)
        for g, drawn in ((g, False), (t, True)):
            # (the face that looks at the low ground)
            k = np.flatnonzero(g.ok[of] & (c.foot <= g.stands[of]) & (
                c.top >= g.low[of] + RIM_M) & (np.einsum("ij,ij->i", c.normal, way[of]) > 0))
            reach = np.clip(g.begins[of[k]], 2.0 * THICK_M, FAR_M) + PAST_M
            for col, near in zip(k, tree.query_ball_point(c.at[k], reach), strict=True):
                q = of[col]
                if (got := _body(c, np.asarray(near), col, way[q], g, q)) and not (
                        drawn and got[0] >= TREAD_M):       # (that is the wall's own top)
                    thick, over, high, housed = got
                    rows.append((col, *way[q], g.low[q], high,
                                 thick if thick >= SHEET_FROM_M else SHEET_M, over, g.since[q],
                                 g.past[q], g.alone[q], housed,
                                 g.begins[q] if g.read[q] else -1.0, drawn,
                                 SLOPE if not (drawn or clear[q]) else DOUBTED if g.rough[q] and (
                                     high - g.low[q] < SAME_LEVEL_M and over > high + RIM_M)
                                 else 0, g.foot_on[q]))
    if not rows:
        return None
    r = np.array(rows, float)
    k, toward, (low, high, thick, top, since, past, alone, housed, begins, drawn, faint,
                foot_on) = (
        r[:, 0].astype(int), r[:, 1:3], r[:, 3:].T)
    # (a tread lies TREAD_M behind its face; on a body as thick it is the wall's own top, KPHX
    # 33.434772,-112.002148, and the ground is behind the back face)
    off = TREAD_M + np.where(thick < TREAD_M, 0.0, thick)
    ours = (begins < 0.0) | ~levels.drawn_by_a_model(
        c.at[k] + off[:, None] * toward, low, high, top, (alone > 0) | (begins > off))
    stands = np.unique(k[ours & (drawn == 0)])                # (with our ground, before the model's)
    one = np.flatnonzero(np.where(drawn > 0, ~np.isin(k, stands), ours))
    k, toward, low, high, thick, top, since, past, alone, housed, drawn, faint, foot_on = (
        q[one] for q in (k, toward, low, high, thick, top, since, past, alone, housed, drawn, faint,
                         foot_on))
    front, none = c.at[k], np.zeros(len(k))
    b = _joined(WallBodies(
        front, front + thick[:, None] * toward, toward, low, high, c.foot[k], top, c.group[k],
        _lies_at(c.group[k], lies), np.zeros((0, 2), int), none.astype(int), none, since,
        np.maximum(past - thick, 0.0), alone > 0, housed > 0, drawn > 0, faint, c.run[k],
        np.array([*(_shape_of(s.ref) for s in surfaces), ""])[foot_on.astype(int)]))
    # (with nothing drawn on one side a short face is no wall, its two end slopes would take
    # the ground between them down: KPHX 33.431605,-112.037542)
    # (a building's front is one over most of its length: a pier of the storey on the wall
    # beside a ramp left 3 m open in it, KPHX 33.434602,-111.998121)
    tall, step = np.zeros((2, len(b)))
    np.maximum.at(tall, b.wall, b.top - b.foot)
    np.maximum.at(step, b.wall, np.where(b.faint == DOUBTED, 0.0, b.high - b.low))
    gone = levels.both_air(b) | _most(b, b.not_ours) | _most(b, b.faint == SLOPE) | (
        step[b.wall] < RIM_M) | (tall[b.wall] < TALL_M) | b.alone & (b.long() < ALONE_M)
    b = _joined(b.take(np.flatnonzero(~gone)))
    b = _joined(b.take(np.flatnonzero(~_most(b, levels.behind_another(b)[0]))))
    b = _joined(b.take(np.flatnonzero(~_most(b, levels.behind_another(b)[1]))))
    b = _joined(b.take(np.flatnonzero(~levels.wrong_way(b))))
    return _dc.replace(b, beyond=np.asarray(dem.z_many(
        *(b.back + b.smear()[:, None] * b.toward).T), float)) if len(b) else None


# ── the cut ────────────────────────────────────────────────────────────

@_dc.dataclass
class CutReport:
    """What the cut did, and what :func:`faults` judges."""

    points: int = 0             #: of the walls' edges that ground of ours stands on
    steps: float = 0.0          #: m of the ground's own, no model there (:func:`_bare_steps`)
    open: list = _dc.field(default_factory=list)        #: of them in a gap of a wall
    shared: list = _dc.field(default_factory=list)      #: of them on a low and a high face
    folded: int = 0
    lost: dict = _dc.field(default_factory=dict)        #: m2 a pavement that keeps all lost
    under: dict = _dc.field(default_factory=dict)       #: m2 of what aircraft roll through a wall
                                                        #: stands on, by role (:data:`_KEEPS`)
    parted: list = _dc.field(default_factory=list)      #: ... places where one goes on behind it
    off_face: list = _dc.field(default_factory=list)    #: points over 1 cm off a wall's face
    doubles: int = 0            #: pairs of points under ``SAME_M`` apart
    ends: int = 0               #: places where the two sides were parted at a wall
    given: float = 0.0          #: m2 carried to a wall
    met: list = _dc.field(default_factory=list)     #: new contacts of aircraft pavement
    needles: list = _dc.field(default_factory=list)     #: triangles thinner than ``HAIR_M``
    touch: list = _dc.field(default_factory=list)       #: low ground against high (:class:`Touch`)

    def touching(self, aircraft: bool) -> tuple[float, list]:
        """``(metres, the worst first)`` of :attr:`touch` at pavement for ``aircraft``, or at
        any other but open ground, which takes a bank there."""
        on = sorted((t for t in self.touch if (t.role in AIRCRAFT) == aircraft
                     and t.role != _OPEN_ROLE), key=lambda t: t.low - t.high)
        return sum(t.long for t in on), on


class _Sides:
    """Which side of a wall a face of the map stands on: by the level it has there, and
    where that is near the middle of the step, by where it lies."""

    def __init__(self, faces, surfaces: _t.Iterable[Surface], walls: WallBodies, dem):
        self.faces, self.walls, self.dem = faces, walls, dem
        self.surfaces = {s.ref: s for s in surfaces}

    @_ft.cached_property
    def low_ground(self) -> set[str]:
        """The levels (``ref``) that are LOW GROUND: what a wall over :data:`BARE_M` high stands on,
        whatever parts it is in, and, where the level behind that wall is stated too, all its
        complex has at the level before it."""
        w, of = self.walls, list(self.surfaces.values())
        tree, k = shapely.STRtree([s.polygon for s in of]), np.flatnonzero(w.high - w.low > BARE_M)
        front, back = w.front[k] - APART_M * w.toward[k], w.back[k] + APART_M * w.toward[k]
        stated = np.zeros(len(k), bool)
        for i, j in zip(*tree.query(shapely.points(back), "dwithin", distance=APART_AT_M),
                        strict=True):
            stated[i] |= of[j].at(back[i:i + 1])[0] - w.low[k[i]] > BARE_M
        shapes, levels = set(), collections.defaultdict(set)
        for i, j in zip(*tree.query(shapely.points(front), "within"), strict=True):
            if abs(of[j].at(front[i:i + 1])[0] - w.low[k[i]]) < SAME_LEVEL_M:
                shapes.add(_shape_of(of[j].ref))
                if stated[i]:
                    levels[of[j].structure].add(round(float(w.low[k[i]]), 1))
        for s in of:
            z = s.faces[..., 2] + s.lift
            if any(z.min() - RIM_M <= v <= z.max() + RIM_M for v in levels[s.structure]):
                shapes.add(_shape_of(s.ref))
        return {s.ref for s in of if _shape_of(s.ref) in shapes}

    def on(self, faces) -> "_Sides":
        """The same of other ``faces``."""
        return _Sides(faces, self.surfaces.values(), self.walls, self.dem)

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
        # (the ground of a bridge's cut too: KPHX 33.434684,-112.005438, a strip of the street
        # 0.6 m wide between a wall and the taxiway it holds, 5 m up)
        if surface is None and (region.role in _CUT_ROLES or region.ref.startswith(
                CARVE_REF + ":") and region.ref.split(":")[2].split("#")[0] == "floor"):
            return True
        z = self.dem.z_many(*at.T) if surface is None else surface.at(at)
        up = (float(np.asarray(z, float)[0]) - self.walls.low[k]) / max(
            self.walls.high[k] - self.walls.low[k], RIM_M)
        if abs(up - 0.5) < 0.25:
            return bool(behind[0] < 0.5 * self.walls.thick[k])
        return not up > 0.5


def _shape_of(ref: str) -> str:
    """The author's shape a level is a part of."""
    return ".".join(ref.split(".")[:2])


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
    off it begins (-1: none does, and how far the ground is free).  In front that is the
    author's plan the wall's foot was read on (``foot_on``), whoever drew between, else what
    comes first; behind, across what nobody drew, and across the wall's feet and ground of the
    other level as far as it was seen to run on past the wall."""
    own, depth = np.full(len(walls), -1), np.zeros(len(walls))
    face = walls.back if back else walls.front
    way = walls.toward if back else -walls.toward
    feet = [{*walls.foot_on[walls.wall == w]} - {""} for w in range(walls.wall.max() + 1)]
    for k, met in enumerate(runs):
        # (nor what the wall leaves behind it of what lies before it: KPHX 33.435596,-112.026505,
        # a road's edge 8 cm wide met the author's ground there, and the road rose 3 m to it)
        met = [(a, b, i) for a, b, i in met if (a > 0.3 if i == body else b - a > SLIVER_M)]
        role = [_WALL_ROLE if i == body else sides.faces[i][1].role for _a, _b, i in met]
        mine = feet[walls.wall[k]] if back else {walls.foot_on[k]} - {""}
        foot = [i != body and _shape_of(sides.faces[i][1].ref.split("#")[0]) in mine
                for _a, _b, i in met]
        # (up to the next wall, or a runway or a taxiway of its family)
        stop = next((n for n, r in enumerate(role) if r == _WALL_ROLE or r in _FIXED), len(met))
        if not back:
            on = foot[:stop].index(True) if any(foot[:stop]) else 0 if stop else -1
        else:
            on = -1
            for n, (a, b, i) in enumerate(met[:stop]):
                if not foot[n] and not sides.low(
                        i, face[k] + (a + min(4.0, 0.8 * (b - a))) * way[k], k):
                    on = n
                    break
                if role[n] in _KEEPS or b > walls.past[k] + ONE_WALL_M:
                    stop = n
                    break
        if on < 0:                          # (nothing more is drawn out there, or what stops it)
            depth[k] = met[stop][0] if stop < len(met) else np.inf
            continue
        # (aircraft pavement comes to the wall beside it, never past another one)
        depth[k] = met[on][0]
        own[k] = -1 if role[on] in AIRCRAFT and met[on][0] > PAST_M else met[on][2]
    return own, depth


def _carried(walls: WallBodies, sides: _Sides, tree, polys, body: int
             ) -> tuple[dict[int, _t.Any], list]:
    """``({face: the ground it is carried over to a wall}, [open ground at a wall])``."""
    give: dict[int, list] = collections.defaultdict(list)
    bare: list = []
    smear = walls.smear()
    fields = {}
    for back in (False, True):
        # (no level comes further to a wall than twice its height, over ground nobody drew:
        # KMRY 36.584206,-121.831980, a road's level went 17 m up a hillside in a slot 2.6 m wide)
        own, depth = _owners(walls, sides, _runs(walls, tree, polys, back, smear), back, body)
        depth = np.minimum(depth, smear)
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
            else:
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
        net = shapely.union_all(_straightened(net, edge, held, kept), grid_size=1e-5)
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


def _straightened(net, edge, held: set, kept) -> list:
    """The lines of ``net`` between the places where more than two meet, without the points
    that bend them by nothing, one every :data:`STRAIGHT_M` left for the ground's own
    shape; the points ``held`` and the ``kept`` edges' own corners stay.  (Not the others on
    those edges, so none every few metres either: 0.2 m beside its corner one cost a taxiway
    the corner in the emission, KBIL 45.801681,-108.522210.)  A wall's own ``edge`` has one that
    often also where its outline has none: of a strip 0.4 m wide beside 62 m of it the map had
    triangles 30 m long on half a metre, 7 mm thin (KPHX 33.434671,-112.004608)."""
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
            c = c[[*keep, len(c) - 1]]
        mid = shapely.points((c[:-1] + c[1:]) / 2.0)
        n = np.where(shapely.dwithin(edge, mid, 1e-4) & ~shapely.dwithin(kept, mid, 1e-4),
                     np.ceil(np.hypot(*np.diff(c, axis=0).T) / STRAIGHT_M), 1).astype(int)
        out.append(shapely.LineString(np.concatenate([*(
            np.linspace(a, b, k, endpoint=False) for a, b, k in zip(c, c[1:], n, strict=False)),
            c[-1:]])))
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
        def tip_of(line, here=here):
            return max((shapely.Point(q.coords[k]) for q in line for k in (0, -1)),
                       key=here.distance, default=here)
        line = from_here(disc)
        tip = tip_of(line)
        # (nor do they meet between two ends that leave no room for a metre before each: KPHX
        # 33.434650,-112.006226, 0.5 m of a taxiway on the ramp under its bridge)
        if len(both := from_here(here.buffer(2.0 * MEET_M))) and tip_of(both).dwithin(body, APART_M):
            line, tip, disc = both, tip_of(both), here.buffer(2.0 * MEET_M)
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
    a cut and never a move.  ``region_of(role, ref, polygon)`` makes a face's region.
    Stage 1's map carries no ground to a wall: there a taxiway stands in for its bridge, and
    the author's road under it would meet it (KPHX 33.434721,-112.005047, 5.4 m apart)."""
    report = CutReport()
    polys = np.array([p for p, _r in faces], object)
    keeps = _union([p for p, r in faces if r.role in _FIXED and p.dwithin(walls.plan, 1.0)])
    body = _left_of(walls.plan, keeps)
    if body.is_empty:
        return faces, report
    sides = _Sides(faces, surfaces, walls, dem)
    tree = shapely.STRtree([*polys, body])
    carried, bare = _carried(walls, sides, tree, np.array([*polys, body], object), len(faces))
    carried = {} if deriving() else carried
    report.given = sum(g.area for g in carried.values())
    # every face loses the walls and what is carried over it, and has what it carries
    touched = shapely.union_all([body, *carried.values(), *bare])
    near = np.unique(shapely.STRtree(polys).query(touched, predicate="dwithin", distance=1e-3))
    near = sorted({*near.tolist(), *carried})
    moved = _union(carried.values())
    given, taken, new = shapely.union_all([moved, body]), shapely.union_all([body, keeps]), {}
    for i in near:
        if faces[i][1].role in _FIXED:
            new[i] = faces[i][0]
            continue
        p = faces[i][0].difference(given)
        if i in carried:
            p = shapely.union_all([p, carried[i].difference(taken)])
        new[i] = areal_part(p)
    others = shapely.union_all([body, moved, *polys[near]])
    grounds = _slopes_cut([q for b in bare for q in _parts(areal_part(b.difference(others)).buffer(
        -0.4, join_style="mitre").buffer(0.4, join_style="mitre"), 2.0)], walls)
    wall = region_of(_WALL_ROLE, WALL_BODY_REF, body)
    first = len(faces)
    regions = {**{i: faces[i][1] for i in near}, -1: wall}
    for n, g in enumerate(grounds, first):
        new[n] = areal_part(g.difference(others))
        regions[n] = region_of(_OPEN_ROLE, f"{WALL_GROUND_REF}{n - first}", new[n])
    rest = [f for i, f in enumerate(faces) if i not in new]
    ring = np.unique(shapely.STRtree([p for p, _r in rest]).query(
        list(new.values()), predicate="dwithin", distance=1e-6)[1])
    held = {c for i in ring for r in _rings(rest[i][0]) for c in r.coords}
    kept = shapely.union_all([polys[i].boundary for i in near if faces[i][1].role in _KEEPS])
    last = False
    for _turn in range(ROUNDS):
        got = _noded(new, body, held, kept, last)
        here = [(p, regions[k]) for k, p in got]
        lose, wedges = _parted_ends(here, sides.on(here),
                                    list(range(len(here))), walls.plan)
        # (the points it no longer needs go last, which can put one on both sides again)
        if not wedges:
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
                  for (a, k), g in _new_contacts(out, [p for p, _r in out], sides,
                                                 _known_contacts(faces, sides)).items()]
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


def _edges_of(faces, sides: _Sides) -> tuple[np.ndarray, np.ndarray]:
    """``(ends, the two faces)`` of the edges of the map with a stated level on a side."""
    at: dict[tuple, list[int]] = collections.defaultdict(list)
    for i, (p, _r) in enumerate(faces):
        for ring in _rings(p):
            c = list(map(tuple, np.asarray(ring.coords).tolist()))
            for e in zip(c, c[1:], strict=False):
                at[min(e), max(e)].append(i)
    stated = [r.ref.split("#")[0] in sides.surfaces for _p, r in faces]
    got = [(e, on[:2]) for e, on in at.items() if len(on) > 1 and any(stated[i] for i in on)]
    return (np.array([e for e, _on in got]).reshape(-1, 2, 2),
            np.array([on for _e, on in got], int).reshape(-1, 2))


def _touching(faces, sides: _Sides, walls: WallBodies, ends, two) -> list[Touch]:
    """Where low ground meets what is over :data:`BARE_M` higher (:class:`Touch`), of the edges of
    :func:`_edges_of`: the first thing to be true of a map, before any height is solved for."""
    name = [r.ref.split("#")[0] for _p, r in faces]
    is_low = np.array([n in sides.low_ground for n in name] or [False])
    some = is_low[two].any(1) & ~np.isin(two, [
        i for i, (_p, r) in enumerate(faces) if r.role == _WALL_ROLE]).any(1)
    ends, two = ends[some], two[some]
    if not len(ends):
        return []
    mid, d = ends.mean(1), ends[:, 1] - ends[:, 0]
    long = np.hypot(*d.T)
    out = np.c_[-d[:, 1], d[:, 0]] / long[:, None]
    polys, past = np.array([p for p, _r in faces], object), walls.past_smear(sides.dem.z_many)
    z, stated = np.zeros(two.shape), np.array([n in sides.surfaces for n in name])[two]
    for s in (0, 1):
        for i in np.unique(two[stated[:, s], s]):
            k = np.flatnonzero(two[:, s] == i)
            z[k, s] = sides.surfaces[name[i]].at(mid[k])
        k = np.flatnonzero(~stated[:, s])
        p = polys[two[k, s]]
        way = np.where(shapely.contains_xy(p, *(mid[k] + 0.02 * out[k]).T), 1.0, -1.0)
        # (its height at the edge; further in, inside the face alone, only to get past what a
        # wall beside it smears: elsewhere that adds the pavement's own slope)
        at, d, _off = walls.nearest(mid[k])
        smeared, read = d < walls.smear()[at], []
        for off in (0.02, 1.0, 2.0, 4.0, REACH_M):
            q = mid[k] + (off * way)[:, None] * out[k]
            read.append(np.where((off == 0.02) | smeared & shapely.contains_xy(p, *q.T),
                                 past(*q.T), -np.inf))
        z[k, s] = np.max(read, axis=0)
    row, lo = np.arange(len(two)), (z[:, 0] > z[:, 1]).astype(int)
    bad = is_low[two[row, lo]] & (z[row, 1 - lo] - z[row, lo] > BARE_M)
    return [Touch(faces[two[k, 1 - lo[k]]][1].role, faces[two[k, 1 - lo[k]]][1].ref,
                  faces[two[k, lo[k]]][1].ref, float(long[k]), float(z[k, lo[k]]),
                  float(z[k, 1 - lo[k]]), bool(stated[k, 1 - lo[k]]), tuple(mid[k].tolist()))
            for k in np.flatnonzero(bad)]


def _bare_steps(faces, sides: _Sides, walls: WallBodies, ends, two) -> tuple[float, list]:
    """``(metres, where in a gap of a wall)`` of the edges of the map with a level of the ground on
    either side, a step apart: no model stands there, so no wall is cut there and the ground steps
    as it is stated.  Between two ends of one wall its two sides may not meet (KMSO
    46.919961,-114.084870: 3 m of a ramp's floor 3.3 m up)."""
    z = np.full(two.shape, np.nan)
    for i in np.unique(two):
        if s := sides.surfaces.get(faces[i][1].ref.split("#")[0]):
            on = two == i
            z[on] = s.at(ends.mean(1)[np.nonzero(on)[0]])
    step = ends[np.ptp(z, axis=1) > RIM_M]
    mid, k = (walls.front + walls.back) / 2.0, np.flatnonzero(walls.ends)
    i, j = k[cKDTree(mid[k]).query_pairs(BLOCK_M, output_type="ndarray").reshape(-1, 2)].T
    d = mid[j] - mid[i]
    one = (np.einsum("ij,ij->i", walls.toward[i], walls.toward[j]) > 0.94) & (
        np.abs(np.einsum("ij,ij->i", d, walls.toward[i])) < SHEET_M) & (
        np.abs(walls.low[i] - walls.low[j]) < SAME_LEVEL_M) & (
        np.abs(walls.high[i] - walls.high[j]) < SAME_LEVEL_M) & (
        cKDTree(mid).query((mid[i] + mid[j]) / 2.0)[0] > SHEET_M)
    gaps = shapely.linestrings(np.stack([mid[i[one]], mid[j[one]]], 1))
    here = step.mean(1)
    gap = [tuple(q) for q in here.tolist()
           if shapely.dwithin(gaps, shapely.Point(q), SHEET_M).any()]
    return float(np.hypot(*(step[:, 1] - step[:, 0]).T).sum()), gap


def _judge(report: CutReport, faces, out, here, near, walls: WallBodies, sides: _Sides,
           body) -> None:
    """The figures of ``report`` off the finished cut."""
    report.shared = [p for p, _l, _h in _shared(here, sides, range(len(here)), walls.plan)]
    grounds = [p for p, r in here if r.role != _WALL_ROLE]
    edges = _edges_of(out, sides)
    report.steps, report.open = _bare_steps(out, sides, walls, *edges)
    report.touch = _touching(out, sides, walls, *edges)
    report.doubles = _doubles(p for p, _r in out) - _doubles(p for p, _r in faces)
    report.needles = _needles(grounds)
    report.folded = sum(not p.is_valid for p, _r in here) + int(
        sum(p.area for p, _r in here) - shapely.union_all([p for p, _r in here]).area > 0.05)
    for role in _KEEPS:
        was = _union([faces[i][0] for i in near if faces[i][1].role == role])
        if (on := was.intersection(walls.plan).area) > 0.05:
            report.under[role] = on
        if role not in _FIXED:
            continue
        gone = was.difference(shapely.union_all([p for p, r in here if r.role == role])).area
        if gone > 0.05:
            report.lost[role] = gone
    # ("a wall never stands across a place where aircraft cross")
    quads, _on = walls.bands(0.0, SLIVER_M, back=True)
    behind = shapely.STRtree(quads)
    for i in near:
        if faces[i][1].role in _KEEPS and faces[i][0].intersects(walls.plan):
            parts = [p for p in _parts(faces[i][0].difference(walls.plan), SLIVER_M)
                     if len(behind.query(p, predicate="intersects"))]
            if len(parts) > 1:
                report.parted.append((faces[i][1].ref, min(
                    parts, key=lambda p: p.area).representative_point().coords[0]))
    # (a wedge past a wall's end is no edge of a model)
    wedge = body.difference(walls.plan.buffer(1e-3))
    pts = np.unique(np.concatenate([np.asarray(r.coords) for p in grounds for r in _rings(p)]
                                   or [np.zeros((0, 2))]), axis=0)
    pts = pts[shapely.dwithin(body.boundary, shapely.points(pts), 1e-4)
              & ~shapely.dwithin(wedge, shapely.points(pts), 0.05)]
    report.points = len(pts)
    off = shapely.distance(walls.plan.boundary, shapely.points(pts))
    report.off_face = pts[off > 0.01].tolist()


def broken(report: CutReport) -> bool:
    """Is the map cut along the walls no map: a face folded, a point doubled, a hair of ground."""
    return bool(report.folded or report.doubles > 0 or report.needles)


def faults(report: CutReport, place: _t.Callable = tuple) -> list[str]:
    """What a strict build must stop on, in words: a point on both sides of a wall, a folded
    face, pavement lost that keeps all of it; ``place``: how a point is written."""
    out = []
    if report.shared:
        out.append(f"{len(report.shared)} point(s) on both sides of a wall, first at "
                   f"{place(report.shared[0])}")
    if report.open:
        out.append(f"{len(report.open)} edge(s) of the map at two levels in a gap of a wall, first "
                   f"at {place(report.open[0])}")
    if report.doubles > 0:
        out.append(f"{report.doubles} point(s) of the map doubled at a wall")
    if report.folded:
        out.append(f"{report.folded} face(s) of the map folded at a wall")
    if report.needles:
        h, at = min(report.needles)
        out.append(f"{len(report.needles)} triangle(s) of the ground under "
                   f"{1000.0 * HAIR_M:.0f} mm wide at a wall, the thinnest {1000.0 * h:.2f} mm "
                   f"at {place(at)}")
    long, touch = report.touching(aircraft=True)
    if touch:
        out.append(f"{long:.1f} m of aircraft pavement on low ground, no wall nor slope between, "
                   f"the worst {touch[0].high - touch[0].low:.1f} m at {place(touch[0].at)}: "
                   f"{touch[0].low_ref} under {touch[0].role} {touch[0].ref}")
    out += [f"{pavement} and {plan} meet at {place(at)}, apart before the walls were cut"
            for pavement, plan, at in report.met]
    out += [f"a wall stands across {ref}, on either side of {place(at)}" for ref, at in report.parted]
    out += [f"{gone:.1f} m2 of {role} lost at a wall" for role, gone in report.lost.items()]
    return out

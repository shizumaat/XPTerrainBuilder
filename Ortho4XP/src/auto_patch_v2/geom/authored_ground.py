"""THE SHAPES OF A PACK'S AUTHORED GROUND (``msfs_terrain.geojson``, schema
2): pads, floors, walls, portals, decks and contacts in frame metres, each
belonging to one STRUCTURE that moves up or down as a whole.  Pure geometry;
the reader is ``airport/authored_ground``, the format is stated by the
converter's ``terrain_contract.py``.

Every point carries its own height and a polygon need not lie in one plane
(converter ``terrain_contract.PLANAR = False``; owner 2026-12-20 "every node
can have it's own elevation ... Don't make assumptions"): :meth:`Shape.at`
reads the polygon's own triangulation of its own points, nothing is fitted;
a line's heights are interpolated along it.  All heights are AUTHORED ones: the
structure's shift is added by ``constraints/authored_ground.with_shift``.
"""
from __future__ import annotations

import dataclasses as _dc
import functools as _ft
import math
import os
import typing as _t
from collections import Counter

import numpy as np
import shapely
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Polygon

from .exact import hypot_array
from .fixed_overlay import canonical_union
from .line_walk import points_along
from .parts import parts_met, polygon_parts_with_area
from .rotated_rect import rectangle_axes

__all__ = ["Shape", "Deck", "DsfRows", "Ground", "Bend", "NEAR_M", "STEP_M", "SLOPE",
           "on_triangles", "ground_fit", "undersides", "joined_rows", "ROADWAY_END",
           "ROLE_OF", "PAD_ROLE"]

#: the format's own figures (``terrain_contract.NEAR_M`` / ``STEP_M`` /
#: ``SLOPE``): two points this near are one place; heights this close are one
#: height; and what airside pavement may climb between two contacts
NEAR_M = 0.6
#: two lines that run more along than across each other: the cosine of 45 deg
SQUARE = 0.7071
STEP_M = 0.05
SLOPE = 0.015
#: the role a shape's face carries, by what it is (:meth:`Ground.classes`); any
#: other is shaped ground: a level pad, a pad of ours under his models, and his
#: bank -- a ``graded_strip`` is flat ground beside a runway and judged as such
ROLE_OF = {"cut": "tunnel_trench", "road strip": "service_road",
           "ramp": "service_road", "sloped lot": "groundside_pavement"}
PAD_ROLE = "object_pad"
#: his surfaces no aircraft stands on (:meth:`Ground.on_road`)
_ROAD_CLASSES = frozenset({*ROLE_OF, "bank"})
#: the grid his pieces are joined on, and the step his outlines are read at (m)
_GRID_M = 0.01
_RIM_STEP_M = 2.0


def on_triangles(faces: np.ndarray, xy, tree: "shapely.STRtree | None" = None) -> np.ndarray:
    """The heights at points ``xy`` linear on each of the triangles ``faces``
    (``(n, 3, 3)``); a point off them reads the nearest point of its nearest
    triangle (``tree``: theirs, where the caller keeps it)."""
    q = np.asarray(xy, float).reshape(-1, 2)
    if tree is None:
        tree = shapely.STRtree(shapely.polygons(faces[:, :, :2]))
    pts = shapely.points(q)
    f = faces[tree.nearest(pts)]                            # (m, 3, 3)
    tri = f[:, :, :2]
    plans = shapely.polygons(tri)
    near = shapely.get_coordinates(shapely.shortest_line(plans, pts))[::2]
    q = np.where(shapely.contains_xy(plans, q[:, 0], q[:, 1])[:, None], q, near)
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    u, v, w = b - a, c - a, q - a
    det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    det = np.where(det == 0.0, np.inf, det)                 # a sliver: its first corner
    lam = np.c_[(w[:, 0] * v[:, 1] - w[:, 1] * v[:, 0]) / det,
                (u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]) / det]
    z = f[:, :, 2]
    return z[:, 0] + lam[:, 0] * (z[:, 1] - z[:, 0]) + lam[:, 1] * (z[:, 2] - z[:, 0])


def outward(line, low: str) -> np.ndarray:
    """The level unit vector from a bridge's end ``line`` away from the deck,
    which lies on its ``low`` side."""
    a, b = np.array(line[0], float), np.array(line[-1], float)
    east, north = (b - a) / np.hypot(*(b - a))
    return np.array([north, -east]) * (1.0 if low == "left" else -1.0)


def undersides(shapes: "_t.Sequence[Shape]", xy, reach: float) -> np.ndarray:
    """The lowest underside of the decks ``shapes`` within ``reach`` of each
    point (inf: none)."""
    xy = np.asarray(xy, float).reshape(-1, 2)
    z = np.full(len(xy), np.inf)
    if len(shapes) and len(xy):
        at, on = shapely.STRtree([s.polygon for s in shapes]).query(
            shapely.points(xy), predicate="dwithin", distance=reach)
        for k in np.unique(on):
            i = at[on == k]
            z[i] = np.minimum(z[i], shapes[int(k)].at(xy[i], second=True))
    return z


def _fields_of(obj) -> dict:
    """What a record is pickled and digested as: its fields, never what was
    derived from them and kept (a stage's key would name who had asked)."""
    return {f.name: getattr(obj, f.name) for f in _dc.fields(obj)}


#: the kind of an end in :attr:`Ground.bridge_ends` whose deck is one with a building
#: (``airport/authored_ground.roadways``): it holds the ground to it and moves nothing
ROADWAY_END = "roadway end"


@_dc.dataclass(frozen=True)
class Shape:
    """One feature: ``pts`` its ring (open) or line, ``z`` a height per
    point (``()``: a pad whose level is ours to pick), ``z2`` the second
    height per point (a wall's ``foot``, a portal's ``roof``, a deck's
    ``under``, a pad of ours' lowest: the feet of its one model's walls).
    ``meets``: what lies at a contact or a bridge's end; of a pad, ``wall``: it runs on to
    one for the road behind it (``planar/author_pads``)."""

    kind: str
    structure: int
    n: int
    pts: tuple[tuple[float, float], ...]
    z: tuple[float, ...] = ()
    z2: tuple[float, ...] = ()
    low: str = ""
    thickness_m: float = 0.0
    flush: bool = False
    meets: str = ""
    #: the converter's own reading of a drawn road or ramp (``source:
    #: "derived"``), not a shape of the author's: a limit for our ground
    #: alone (:meth:`Ground.limits`), never his ground, deck or wall
    derived: bool = False
    #: a floor the converter took from a model the pack draws as ground (a
    #: terrace; ``source: "model"``), not a shape the author made
    model: bool = False
    #: the tool he drew it with (``flatten`` one level, ``ribbon`` a line with
    #: a width and a height per point, ``heightmap`` a grid along a line), the
    #: number of the shape this is a piece of, and the width he blends its edge
    #: into the ground over (``None``: not stated)
    tool: str = ""
    author_shape: "int | None" = None
    blend_m: "float | None" = None
    #: what that shape is and its slope (:meth:`Ground.classes`); of a bridge's end
    #: :data:`RAISED`
    cls: str = ""
    grade: float = 0.0

    @property
    def key(self) -> int:
        """The shape he drew that this is a piece of (its own, negative, where
        the file does not say)."""
        return -1 - self.n if self.author_shape is None or self.model else self.author_shape

    def __getstate__(self) -> dict:
        return _fields_of(self)

    @_ft.cached_property
    def polygon(self):
        """The plan of a pad, floor or deck."""
        p = Polygon(self.pts)
        return p if p.is_valid else p.buffer(0.0)

    @property
    def line(self) -> LineString:
        return LineString(self.pts)

    def at(self, xy, second: bool = False) -> np.ndarray:
        """The authored heights (``second``: of :attr:`z2`) at points ``xy``."""
        q = np.asarray(xy, float).reshape(-1, 2)
        z = np.asarray(self.z2 if second else self.z, float)
        if self.kind in ("pad", "floor", "deck"):
            if float(z.max() - z.min()) == 0.0:
                return np.full(len(q), float(z[0]))
            return self._on_mesh(q, second)
        p = np.asarray(self.pts, float)
        s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
        return np.interp(shapely.line_locate_point(self.line, shapely.points(q)), s, z)

    @_ft.cached_property
    def _mesh(self):
        """The polygon's own triangles ``(n, 3, 2)`` and an STRtree of them."""
        tris = shapely.get_parts(shapely.constrained_delaunay_triangles(self.polygon))
        xy = shapely.get_coordinates(tris).reshape(len(tris), -1, 2)[:, :3]
        return xy, shapely.STRtree(tris)

    @_ft.cached_property
    def _zc(self) -> np.ndarray:
        return self._corner_z(self._mesh[0].reshape(-1, 2), False).reshape(-1, 3)

    @_ft.cached_property
    def _zc2(self) -> np.ndarray:
        return self._corner_z(self._mesh[0].reshape(-1, 2), True).reshape(-1, 3)

    def _corner_z(self, xy: np.ndarray, second: bool) -> np.ndarray:
        """The file's own height at points of the ring: a point of the file
        its own, any other (a self-crossing the repair added) read along the
        ring."""
        z = self.z2 if second else self.z
        own = {p: h for p, h in zip(self.pts, z, strict=True)}
        known = [own.get(pt) for pt in map(tuple, xy.tolist())]
        if None not in known:
            return np.asarray(known, float)
        ring = LineString([*self.pts, self.pts[0]])
        p = np.asarray(ring.coords)
        s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
        zz = np.asarray([*z, z[0]], float)
        out = np.interp(shapely.line_locate_point(ring, shapely.points(xy)), s, zz)
        return np.array([o if h is None else h for h, o in zip(known, out, strict=True)], float)

    def _on_mesh(self, q: np.ndarray, second: bool) -> np.ndarray:
        """Linear on each own triangle at ``q`` (:func:`on_triangles`)."""
        xy, tree = self._mesh
        return on_triangles(np.dstack([xy, self._zc2 if second else self._zc]), q, tree)

    def low_strip(self, width: float):
        """The plan ``width`` wide along a wall on its low side (a closed
        wall's: inside or outside its ring -- a one-sided offset of a closed
        line is the ring filled)."""
        if len(self.pts) > 3 and self.pts[0] == self.pts[-1]:
            room = Polygon(self.pts)
            both = self.line.buffer(width, join_style="mitre")
            return both.intersection(room) if (self.low == "left") == room.exterior.is_ccw \
                else both.difference(room)
        return self.line.buffer(width if self.low == "left" else -width, single_sided=True,
                                join_style="mitre")

    def into_ground(self, dem, room: float = STEP_M, second: bool = True):
        """The part of the plan whose underside (its top: not ``second``) is less than
        ``room`` over the ground ``dem``: linear on triangles between points :data:`_RIM_STEP_M`
        apart, so its edge is the line where the two meet, not the points'."""
        x0, y0, x1, y1 = self.polygon.bounds
        xs, ys = (np.arange(a - _RIM_STEP_M, b + 2.0 * _RIM_STEP_M, _RIM_STEP_M)
                  for a, b in ((x0, x1), (y0, y1)))
        p = np.stack(np.meshgrid(xs, ys, indexing="ij"), axis=-1)
        q = p.reshape(-1, 2)
        over = (self.at(q, second) - dem.z_many(q[:, 0], q[:, 1]) - room).reshape(p.shape[:2])
        p = np.dstack([p, over])
        a, b, c, d = p[:-1, :-1], p[1:, :-1], p[1:, 1:], p[:-1, 1:]
        t = np.concatenate([np.stack(k, axis=2).reshape(-1, 3, 3) for k in ((a, b, c), (a, c, d))])
        low = t[:, :, 2] < 0.0
        out = [shapely.polygons(t[low.all(axis=1)][:, :, :2])]
        for n in (1, 2):                    # the corners under it, and where it cuts the sides
            some = low.sum(axis=1) == n
            f, on = t[some], low[some]
            alone = np.argmax(on == (n == 1), axis=1)
            i = np.arange(len(f))
            e, g, h = (f[i, (alone + k) % 3] for k in range(3))
            cut = [e[:, :2] + (e[:, 2] / (e[:, 2] - w[:, 2]))[:, None] * (w - e)[:, :2]
                   for w in (g, h)]
            ring = [e[:, :2], *cut] if n == 1 else [cut[0], g[:, :2], h[:, :2], cut[1]]
            out.append(shapely.polygons(np.stack(ring, axis=1)))
        # (in the order of the cells, which is the same in every build, not in
        # ``canonical_union``'s: either order may slit the plan where two cells' sides
        # round apart, and the map is cut to these edges.  MEASURED KPHX: with the
        # other, 146 of 2,110 roads changed, and a scrap of 12 m2 beside a trench had
        # a face)
        return shapely.union_all(np.concatenate(out), grid_size=_GRID_M).intersection(self.polygon)

    def triangles(self, polygon=None, second: bool = False) -> np.ndarray:
        """``(n, 3, 3)`` corners of the triangles over ``polygon`` (its own:
        the file's own triangles at the file's own heights)."""
        tris = shapely.get_parts(shapely.constrained_delaunay_triangles(
            self.polygon if polygon is None else polygon))
        if not len(tris):
            return np.zeros((0, 3, 3))
        xy = shapely.get_coordinates(tris).reshape(len(tris), -1, 2)[:, :3]
        return np.dstack([xy, self.at(xy, second).reshape(len(tris), 3)])


def _slopes(pieces: _t.Sequence[Shape]) -> tuple[np.ndarray, np.ndarray]:
    """``(slope, area)`` of every triangle of ``pieces``: rise per metre east
    and north."""
    t = np.concatenate([s.triangles() for s in pieces])
    u, v = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    ok = np.abs(det) > 1e-6
    u, v, det = u[ok], v[ok], det[ok]
    return np.c_[u[:, 2] * v[:, 1] - v[:, 2] * u[:, 1],
                 v[:, 2] * u[:, 0] - u[:, 2] * v[:, 0]] / det[:, None], 0.5 * np.abs(det)


def _plane(pieces: _t.Sequence[Shape]) -> np.ndarray:
    """The slope of the plane that fits ``pieces`` best, rise per metre east
    and north."""
    t = np.concatenate([s.triangles() for s in pieces])
    p, w = t.mean(axis=1), np.sqrt(np.abs(np.cross(
        t[:, 1, :2] - t[:, 0, :2], t[:, 2, :2] - t[:, 0, :2])))
    if len(t) < 3:                          # (two middles name no plane)
        p, w = t.reshape(-1, 3), np.repeat(w, 3)
    a = np.c_[p[:, :2] - p[:, :2].mean(axis=0), np.ones(len(p))]
    return np.linalg.lstsq(a * w[:, None], p[:, 2] * w, rcond=None)[0][:2]


def _grade_of(pieces: _t.Sequence[Shape]) -> float:
    """The slope of a shape as drawn: none of a flatten; of a heightmap the
    plane that fits it; of a ribbon what nine tenths of it stay under, along it
    or across."""
    if all(min(s.z) == max(s.z) for s in pieces) and len({s.z[0] for s in pieces}) == 1:
        return 0.0
    if pieces[0].tool != "ribbon":
        return float(np.hypot(*_plane(pieces)))
    slope, area = _slopes(pieces)
    axis = np.array(rectangle_axes(canonical_union(
        [s.polygon for s in pieces], _GRID_M))[0])
    out = 0.0
    for d in (axis, np.array([-axis[1], axis[0]])):
        g = np.abs(slope @ d)
        i = np.argsort(g)
        out = max(out, float(g[i][np.searchsorted(np.cumsum(area[i]), 0.9 * area.sum())]))
    return out


class Rim(_t.NamedTuple):
    """An outline by its stretches (:meth:`Ground.rim`)."""

    ends: np.ndarray
    out: np.ndarray
    length: np.ndarray
    #: his height there, how far the ground outside stands over it, and the
    #: key of his shape that ground is (0: ours)
    his: np.ndarray
    rise: np.ndarray
    who: np.ndarray
    wall: np.ndarray


@_dc.dataclass(frozen=True)
class DsfRows:
    """One DSF of the pack: its sha256, how many placement rows and
    ``OBJECT_MSL`` rows its dump has, and per structure the runs
    ``(first, last)`` of rows that move with it; ``joined`` its rows over the
    ground that do, ``(row, his height of its origin)``; ``over`` the fixed rows he
    placed over his ground, and how far: the file worked their heights out; ``others`` the
    rows of another airport the pack serves (``airport/object_window``), which its build
    reads; ``shells`` those that only stand in for a trench (owner RULINGS 2026-12-12m):
    they say nothing of the ground and are left out of the written DSF; ``sheets`` the PARTS
    of a row's file that do, ``(row, file, their numbers)`` (``obj8.solid_components``): no
    reader of the ground takes them in, and the row draws a copy without them."""

    sha256: str
    rows: int
    msl_rows: int
    fixed: _t.Mapping[int, tuple[tuple[int, int], ...]]
    joined: _t.Mapping[int, tuple[tuple[int, float], ...]] = _dc.field(default_factory=dict)
    over: _t.Mapping[int, float] = _dc.field(default_factory=dict)
    others: tuple[int, ...] = ()
    shells: tuple[int, ...] = ()
    sheets: tuple[tuple[int, str, tuple[int, ...]], ...] = ()

    @property
    def unread(self) -> frozenset[int]:
        """The rows no reader of the ground takes in."""
        return frozenset((*self.others, *self.shells))


def joined_rows(walls: _t.Sequence) -> tuple:
    """Of ``walls`` (``airport/wall_sides.WallSides``) one wall per row of them that goes on
    from model to model, its ``poly`` and ``core`` the row's (between two models' own there is
    a slit)."""
    plan = shapely.union_all([w.poly for w in walls]).buffer(
        0.5 * NEAR_M, join_style="mitre").buffer(-0.5 * NEAR_M, join_style="mitre")
    return tuple(_dc.replace(next(w for w in walls if w.poly.intersects(p)), poly=p,
                             core=p.buffer(-min(0.5, p.area / (2.0 * p.length))))
                 for p in getattr(plan, "geoms", [plan]) if not p.is_empty)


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
    #: it (he shaped none: over the level he placed the model at; nan: ``fixed``)
    foot_xy: tuple[float, float]
    over: float
    fixed: bool
    #: the height over our ground the pack places it at (0: ``fixed``)
    agl: float
    #: how ``z`` was found: ``fixed``, ``his ground``, ``drawn with``,
    #: ``his level``, ``its ends``
    how: str
    group: int


class Deck(_t.NamedTuple):
    """A bridge he drew as a model (:attr:`Ground.decks`): its two ends
    (:attr:`Shape.n` in :attr:`Ground.bridge_ends`), its outline, and what
    stands under it, ``(east, north, height)`` of the lowest solid of its model
    in each sample square."""

    ends: tuple[int, int]
    ring: tuple[tuple[float, float], ...]
    feet: np.ndarray


@_dc.dataclass(frozen=True)
class Bend:
    """A LONG RAIL TRACK THAT TILTS BETWEEN WHAT HOLDS ITS ENDS (owner RULINGS
    2026-12-25b; found in ``airport/authored_links._tracks``): one body on a grid of
    its plan, all of it that lies at one place moving alike, its piers with its deck.  Or
    A MODEL OF SEVERAL COMPLEXES (:attr:`parts`), each at the shift of its own."""

    #: the complex it is counted with
    structure: int
    #: the grid's corner and cell (m), and its cells
    corner: tuple[float, float]
    cell_m: float
    cells: np.ndarray
    #: its number in :attr:`Ground.placed`, and its axes there: east and north of its
    #: origin, then by a metre of its x and of its z
    model: int = -1
    axes: tuple[float, ...] = ()
    #: what holds it, from its one end to the other, ``(east, north, structure)``
    ends: tuple[tuple[float, float, int], ...] = ()
    #: what stands on it alone, each by its number in :attr:`Ground.placed`
    riders: tuple[int, ...] = ()
    #: where it meets another model, ``(east, north, that one's number)``
    joints: tuple[tuple[float, float, int], ...] = ()
    #: where, and by how much, his ground under its station was taken to the foot of the
    #: station's walls: ``(east, north, metres)``
    station: tuple[float, ...] = ()
    #: per cell the structure of the complex there, of a model that is not one
    #: (``airport/authored_links._from_models``; it has no :attr:`ends`)
    parts: "np.ndarray | None" = None
    #: the tracks in such a model, each what holds it as :attr:`ends`, and per cell which
    #: of them it is on (-1: none)
    spans: tuple[tuple[tuple[float, float, int], ...], ...] = ()
    on: "np.ndarray | None" = None
    #: per cell which of what in such a model has no floor it is on (-1: none): a car, a
    #: fence, a parked aircraft, on our ground where it is and with no complex (owner
    #: 2026-12-31); and of each the height of its lowest point and whether it follows the
    #: ground along; no number: it stays as drawn
    lone: "np.ndarray | None" = None
    low: tuple[tuple[float, bool], ...] = ()

    def on_ground(self, moves: np.ndarray, ours: _t.Callable) -> np.ndarray:
        """``moves`` with that of each cell of :attr:`lone`, on ``ours``, the finished
        ground at points."""
        if self.lone is None or not self.low:
            return moves
        moves, mine = moves.copy(), self.lone >= 0
        z, along = (np.array(q)[self.lone[mine]] for q in zip(*self.low, strict=True))
        off = np.nan_to_num(ours(self.at_xy[mine]) - z)
        for q in runs_of(self.lone[mine]):
            if not along[q[0]]:
                off[q] = np.median(off[q])
        moves[mine] = off
        return moves

    @property
    def at_xy(self) -> np.ndarray:
        """The middle of each cell."""
        return np.array(self.corner) + (self.cells + 0.5) * self.cell_m

    def cell_of(self, xy: "np.ndarray | None" = None) -> np.ndarray:
        """The cell each of ``xy`` lies in, its own ones without, each as one number."""
        q = self.cells if xy is None else np.floor((xy - self.corner) / self.cell_m)
        return q[:, 0] + 1j * q[:, 1]

    def between(self, of: _t.Mapping[int, float]) -> tuple[np.ndarray, float]:
        """``(moves, grade)`` of its cells, its :attr:`ends` moved by ``of``: from the
        one to the next in proportion to how far along the way each is, past the last
        with that; and the steepest of it.  Of several complexes each its own, and so a
        track between them (:attr:`spans`)."""
        def along(ends, xy: np.ndarray) -> tuple[np.ndarray, float]:
            at = np.array([e[:2] for e in ends])
            way = (at[-1] - at[0]) / np.hypot(*(at[-1] - at[0]))
            t, move = (at - at[0]) @ way, np.array([of[k] for *_xy, k in ends])
            by = np.argsort(t, kind="stable")
            t, move = t[by], move[by]
            step = np.abs(np.diff(move))
            return (np.interp((xy - at[0]) @ way, t, move),
                    float((step[step > 0] / np.diff(t)[step > 0]).max(initial=0.0)))
        if self.parts is None:
            return along(self.ends, self.at_xy)
        moves, grade = np.array([of[k] for k in self.parts.tolist()], float), 0.0
        for n, ends in enumerate(self.spans):
            moves[self.on == n], steep = along(ends, self.at_xy[self.on == n])
            grade = max(grade, steep)
        return moves, grade

    def part_at(self, xy) -> np.ndarray:
        """Per point the structure of the complex nearest it (:attr:`parts`)."""
        q = (np.asarray(xy, float).reshape(-1, 2) - self.corner) / self.cell_m - 0.5
        return self.parts[self._tree.query(q)[1]]

    def at(self, xy, moves: np.ndarray) -> np.ndarray:
        """The move at points, linear between the middles of the cells; off
        the plan, and where two complexes (:attr:`parts`) are a step apart, the nearest
        cell's."""
        q = (np.asarray(xy, float).reshape(-1, 2) - self.corner) / self.cell_m - 0.5
        lo = np.floor(q)
        u, v = (q - lo).T
        four = (lo[:, None] + [[0, 0], [1, 0], [0, 1], [1, 1]]).reshape(-1, 2)
        node, back = np.unique(four, axis=0, return_inverse=True)
        m = moves[self._tree.query(node)[1]][back.ravel()].reshape(-1, 4)
        out = ((1 - u) * (1 - v) * m[:, 0] + u * (1 - v) * m[:, 1]
               + (1 - u) * v * m[:, 2] + u * v * m[:, 3])
        if self.parts is not None:
            out = np.where(np.ptp(m, axis=1) < STEP_RISE_M, out, moves[self._tree.query(q)[1]])
        return out

    @_ft.cached_property
    def _tree(self) -> cKDTree:
        return cKDTree(self.cells)

    def __getstate__(self) -> dict:
        return _fields_of(self)


def runs_of(of: np.ndarray) -> list[np.ndarray]:
    """The indices of each number in ``of``."""
    by = np.argsort(of, kind="stable")
    return np.split(by, np.flatnonzero(np.diff(of[by])) + 1) if len(of) else []


#: two levels nearer than this in height are no step for a wall to stand at (m)
STEP_RISE_M = 0.2


@_dc.dataclass(frozen=True)
class Ground:
    """A pack's authored ground (schema 2)."""

    path: str
    sha256: str
    converter: str
    shapes: tuple[Shape, ...]
    objects: _t.Mapping[str, DsfRows]
    #: whether the author states the ground (``msfs_terrain.geojson``); else it is read
    #: off his models, which the simulator drops on ours: every pad is ours and nothing
    #: of it holds the airside
    stated: bool = True
    #: whether that is the Ortho4XP patch the pack ships (``airport/pack_patch_witness``): a
    #: model it places over the ground stands on his, and what else it places is read
    patch: bool = False
    #: ... and the models whose shapes a file lists over their own zero (``airport/
    #: authored_ground.modelled``), per structure the DSF and the rows
    listed: _t.Mapping[int, tuple[str, tuple[int, ...]]] = _dc.field(default_factory=dict)
    #: what the planar stage could not give as the file states it
    notes: tuple[str, ...] = ()
    #: the outlines of the standing objects at a fixed height, where the file
    #: states them (``None``: a file that does not)
    outlines: "tuple[_t.Any, ...] | None" = None
    #: per outline, the DSF its model is placed in and its rows there
    outline_rows: tuple[tuple[str, tuple[int, ...]], ...] = ()
    #: the pads that are ours, under models he shaped no ground for
    #: (``airport/underside_grid``)
    added: frozenset = frozenset()
    #: those of them on a level a storey under the apron beside it, another floor of the
    #: building: a mapped road runs on it (``airport/underside_grid.on_roads``), it is a
    #: trench's floor (``among`` there), or the survey steps down across the building
    #: (``planar/author_pads.at_steps``)
    roads: frozenset = frozenset()
    #: what of his ground and of our pads is on a level the complex gives the ground
    #: among its objects (``airport/underside_grid.among``), by number
    levels: frozenset = frozenset()
    #: the walls such a level ends at, in plan: no road comes in through one
    shut: _t.Any = None
    #: his ramps, roads, banks and cuts between the walls of his models, by
    #: :attr:`Shape.key` (``airport/authored_ground._lies_between_walls``)
    between: frozenset = frozenset()
    #: the cuts of ours under his rail tracks and what they left of our pads, by number,
    #: and those pads whole (``underside_grid.under_tracks``): :func:`ground_fit` reads these;
    #: of a pack that states no heights, each of our pads as wide as its floor is drawn
    railed: frozenset = frozenset()
    uncut: tuple[Shape, ...] = ()
    #: per pad of ours there, how its level was found (``underside_grid.with_pads``)
    pads: tuple = ()
    #: the models that state no height and hold our ground down, with the height we took for
    #: each there: ``(DSF, its rows, x, y, height, the numbers of its limits)``
    assumed: tuple[tuple[str, tuple[int, ...], float, float, float, tuple[int, ...]], ...] = ()
    #: the ends of the bridges he drew as models that a taxiway runs over, or a
    #: road alone (:attr:`Shape.meets` ``road``): a line
    #: each at the deck's height, the deck on its ``low`` side
    #: (``airport/authored_ground.bridged``)
    bridge_ends: tuple[Shape, ...] = ()
    #: ... and the decks between them
    decks: tuple[Deck, ...] = ()
    #: ... and the ends that are none: no ground is at the deck's height there
    #: (``airport/authored_ground.grounded``)
    aloft: tuple[Shape, ...] = ()
    #: the ground of ours at the ends of a road's bridges, at the deck's or his level
    #: (``planar/author_pads``), by number
    landings: frozenset = frozenset()
    #: the pavement at the ends of a road's bridges that no aircraft reaches
    #: (``planar/reach_after_pads.cut_off_at_decks``): aircraft pavement until every
    #: height of his is set (``constraints/authored_ground.with_shift``), then none
    cut_off: _t.Any = None
    #: the banks his models draw and the walls at their foot (``airport/authored_ground.
    #: on_banks``): ground of his on the full map alone (:meth:`banked`)
    banks: tuple[Shape, ...] = ()
    #: where the package records bare soil or a decal and no pavement (``None``:
    #: a file that lists no records)
    bare: _t.Any = None
    #: the runway, ours inside his ground too (``planar/author_pads``)
    ours: _t.Any = None
    #: the models that move with a structure (``airport/authored_links``)
    placed: tuple[Placed, ...] = ()
    #: the pack's rows the trench reader is given (``model.airport.DsfObject``): the
    #: frames whose decks roof a mapped tunnel and what stands on them
    #: (``airport/basin_witness.rows_at_tunnels``)
    tunnel_rows: tuple[_t.Any, ...] = ()
    #: the contacts corrected, ``(its number, ((x, y, metres), ...))``: how far off
    #: his height each lies along its line (``constraints/authored_ground.shifts``)
    corrected: tuple[tuple[int, tuple[tuple[float, float, float], ...]], ...] = ()
    #: those of them that are walls (``airport/wall_class.WallComponent``), and the
    #: stretches of them that hold ground, their two sides as read on this map's
    #: cells (``airport/wall_sides.sides_on_ground``)
    stood: tuple[_t.Any, ...] = ()
    retaining: tuple[_t.Any, ...] = ()
    #: THE WALLS OF ALL HIS MODELS where a level of the ground ends, a wall that is part of
    #: a larger model too (``airport/authored_ground.with_walls``): ``(the upright solid
    #: triangles as placed (n, 3, 3), the structure each moves with (n,))``
    walls: "tuple[np.ndarray, np.ndarray] | None" = None
    #: the rail tracks that tilt between two complexes
    tracks: tuple[Bend, ...] = ()
    #: of a pack that ships no ground, the pairs of structures whose floors on the ground
    #: touch: one building (``airport/authored_links._joined``)
    one: tuple[tuple[int, int], ...] = ()
    #: ... and of them each that moves as another one does, and that one (:func:`leads`)
    led: tuple[tuple[int, int], ...] = ()

    def file(self, root: str, name: str) -> "str | tuple[str, tuple[int, ...]]":
        """What ``airport/underside_grid.ground_model`` takes for the file ``name`` of the
        pack at ``root``: its path, and with it the parts that say nothing of the ground
        (:attr:`DsfRows.sheets`)."""
        path = os.path.join(root, *name.split("/"))
        less = [q for d in self.objects.values() for _r, f, q in d.sheets if f == name]
        return (path, less[0]) if less else path

    def own(self, s: Shape):
        """The plan of the shape ``s`` that is the author's (:attr:`ours`, read
        in the box of ``s`` alone: MEASURED KDFW, 415 shapes against its whole
        airside took 62 s a read, 0.9 s so)."""
        if self.ours is None:
            return s.polygon
        shapely.prepare(self.ours)
        if not self.ours.intersects(s.polygon):
            return s.polygon
        box = shapely.box(*s.polygon.bounds).buffer(1.0, join_style="mitre").bounds
        return s.polygon.difference(shapely.make_valid(shapely.clip_by_rect(self.ours, *box)))

    def of(self, *kinds: str) -> tuple[Shape, ...]:
        """The author's shapes of ``kinds``."""
        return tuple(s for s in self.shapes
                     if s.kind in kinds and not s.derived)

    def drawn(self) -> dict[int, list[Shape]]:
        """The pieces of each shape as its author drew it (:attr:`Shape.key`)."""
        out: dict[int, list[Shape]] = {}
        for s in self.ground():
            if s.n not in self.added:
                out.setdefault(s.key, []).append(s)
        return out

    def classes(self, survey, roads: _t.Sequence, law) -> dict[int, tuple[str, float]]:
        """WHAT EACH SHAPE HE DREW IS, and its slope (owner RULINGS 2026-12-22b:
        "classified correctly, not everything a tunnel_trench unless it's
        actually a cut below grade").  The first that fits:
        ``bank``, steeper than a ramp may be; ``cut``, his own steep edges
        standing up on opposite sides over half its outline; ``level pad``;
        ``road strip``, no wider than a road, at a road's grade, a mapped one
        of ``roads`` along it or road-shaped; ``ramp``; ``sloped lot``.  Read
        against the ``survey`` before anything moves."""
        cap = {r: law.tables.common.roles[r].longitudinal
               for r in ("garage_ramp", "service_road", "parking_lot")}
        level = float(law.tables.emit.within_shape.pad_slope_max)
        by = law.tables.structures.building_pad
        lines = shapely.STRtree(list(roads))
        out = {}
        for k, pieces in self.drawn().items():
            grade = _grade_of(pieces)
            plan = canonical_union([s.polygon for s in pieces], _GRID_M)
            _axis, long, wide = rectangle_axes(plan)
            on = max((lines.geometries[i].intersection(plan).length
                      for i in lines.query(plan, predicate="intersects")), default=0.0)
            e = self.rim(pieces, survey, law)
            up = e.wall & (e.rise > 0.0)
            facing = up & (e.out @ np.unique(np.round(e.out[up], 2), axis=0).T < -0.5).any(axis=1)
            road = wide <= by.author_road_max_width_m and (
                on >= by.author_road_min_share * long or long >= by.author_road_min_aspect * wide)
            out[k] = ("bank" if grade > cap["garage_ramp"] else
                      "cut" if 2.0 * e.length[facing].sum() >= e.length.sum() else
                      "level pad" if grade <= level else
                      "road strip" if road and grade <= cap["service_road"] else
                      "ramp" if grade > cap["parking_lot"] else "sloped lot", grade)
        return out

    def rim(self, pieces: _t.Sequence[Shape], survey, law) -> "Rim":
        """The outline of ``pieces``, every two metres: how far what lies
        outside stands over his height -- his neighbour, else the ``survey`` --
        and whether that is A WALL HE BUILT: over ``pad_terrace_floor_m``, and
        drawn as one in the file or too steep to lie at the bank slope inside
        the width he blends it over (his 1 m is a kerb or a wall, his 5 to
        900 m a bank)."""
        plan = canonical_union([s.polygon for s in pieces], _GRID_M)
        xy, out = [], []
        for p in shapely.get_parts(plan):
            for ring in (p.exterior, *p.interiors):
                q = shapely.get_coordinates(shapely.segmentize(ring, _RIM_STEP_M))
                xy.append(np.stack([q[:-1], q[1:]], axis=1))
        ends = np.concatenate(xy)
        d = ends[:, 1] - ends[:, 0]
        length = np.hypot(*d.T)
        ends, d, length = (a[length > _GRID_M] for a in (ends, d, length))
        mid = ends.mean(axis=1)
        out = np.c_[d[:, 1], -d[:, 0]] / length[:, None]
        inward = shapely.contains_xy(plan, *(mid + 5.0 * _GRID_M * out).T)
        out[inward] *= -1.0
        mine = {s.n for s in pieces}
        his, _who = self._heights(mid - 0.3 * out, mine.__contains__)
        # (a corner narrower than that: the nearest of his own)
        for i in np.flatnonzero(np.isnan(his)):
            near = min(pieces, key=lambda s, i=i: s.polygon.distance(shapely.Point(mid[i])))
            his[i] = near.at(mid[i])[0]
        beyond, who = self._heights(mid + out, lambda n: n not in mine)
        who = np.array([self._own[0][k].key if k >= 0 else 0 for k in who], int)
        bare = np.isnan(beyond)
        if survey is not None:
            beyond[bare] = survey.z_many(*(mid + out)[bare].T)
        rise = np.nan_to_num(beyond - his)
        blend, floor = pieces[0].blend_m, float(law.tables.emit.terrace.pad_terrace_floor_m)
        steep = shapely.dwithin(shapely.union_all([s.line for s in self.of("wall")]),
                                shapely.points(mid), 0.1)
        if blend is not None:
            steep |= np.abs(rise) > float(law.tables.emit.design.bank_slope) * blend
        wall = steep & (np.abs(rise) > floor)
        return Rim(ends, out, length, his, rise, who, wall)

    def _heights(self, xy, use) -> tuple[np.ndarray, np.ndarray]:
        """``(height, which)`` of his ground at each point: the highest of the
        shapes of :attr:`_own` that ``use`` takes there (nan and -1: none)."""
        own, tree = self._own
        z, who = np.full(len(xy), np.nan), np.full(len(xy), -1)
        at, on = tree.query(shapely.points(xy), predicate="intersects")
        order = np.argsort(on, kind="stable")
        for q in np.split(order, np.flatnonzero(np.diff(on[order])) + 1) if len(on) else ():
            k = int(on[q[0]])
            if use(own[k].n):
                i = at[q]
                h = own[k].at(xy[i])
                i, h = i[~(h <= z[i])], h[~(h <= z[i])]
                z[i], who[i] = h, k
        return z, who

    def height(self, xy) -> np.ndarray:
        """His ground at each point (nan: none), the highest where two lie."""
        return self._heights(np.asarray(xy, float).reshape(-1, 2), lambda _n: True)[0]

    def standing(self, xy, inside: float = 0.0) -> "list[tuple[float, int] | None]":
        """His ground at each point with the structure it moves with (``inside``:
        only that far off its edge, where a wall may stand between two levels)."""
        pts = np.asarray(xy, float).reshape(-1, 2)
        z, who = self._heights(pts, lambda _n: True)
        own = self._own[0]
        return [None if h != h or (inside and own[k].polygon.boundary.distance(
                    shapely.Point(p)) < inside) else (float(h), own[k].structure)
                for p, h, k in zip(pts, z, who, strict=True)]

    @_ft.cached_property
    def _own(self) -> tuple:
        own = [s for s in self.ground() if s.n not in self.added]
        return own, shapely.STRtree([s.polygon for s in own])

    def banked(self) -> "Ground":
        """With :attr:`banks` among the shapes, the first of them: the ground there.  Laid
        when all else is (``planar/build``): none holds the airside or meets a road, so no
        mapped way takes a level from one.  The pavement ends at them (:attr:`ours`): no
        aircraft stands on the side of a cut (MEASURED KPHX 33.436296,-111.991742: an apron
        outlined 3 m onto the plate he draws there stood 0.6 m over it)."""
        n = max((s.n for s in self.shapes), default=-1)
        banks = tuple(_dc.replace(s, n=n + i) for i, s in enumerate(self.banks, 1))
        ours = None if self.ours is None else self.ours.difference(
            shapely.union_all([s.polygon for s in banks if s.kind == "floor"]))
        return _dc.replace(self, shapes=(*banks, *self.shapes), banks=banks, ours=ours)

    def limits(self) -> tuple[Shape, ...]:
        """The drawn road surfaces our ground stays under (:attr:`Shape.derived`),
        lowest first."""
        return tuple(sorted((s for s in self.shapes if s.kind == "deck" and s.derived),
                            key=lambda s: min(s.z2)))

    def ground(self) -> tuple[Shape, ...]:
        """The pads and floors whose height the file states."""
        return tuple(s for s in self.of("pad", "floor") if s.z)

    def airfield(self, runways: _t.Sequence) -> frozenset[int]:
        """Of a patch (:attr:`patch`) the pieces of the shapes that one of ``runways`` (their
        centrelines) lies on, by number: the one level, or the mesh, its author laid the
        airfield on.  The airside is ours, so none of it is his."""
        if not self.patch:
            return frozenset()
        on = {s.key for s in self.ground() if any(ln.intersects(s.polygon) for ln in runways)}
        return frozenset(s.n for s in self.ground() if s.key in on)

    def under(self, k: int, dem, step: float) -> float:
        """How far the survey lies over the ground of the structure ``k``, cuts and
        all: the median over its plan, ``step`` apart."""
        off = [np.zeros(0)]
        for s in (s for s in self.ground() if s.structure == k):
            x0, y0, x1, y1 = s.polygon.bounds
            q = np.stack(np.meshgrid(np.arange(x0, x1, step), np.arange(y0, y1, step)),
                         axis=-1).reshape(-1, 2)
            q = q[shapely.contains_xy(s.polygon, *q.T)]
            off.append(dem.z_many(*q.T) - s.at(q))
        return _middle(np.concatenate(off))[0]

    def out_of_cuts(self) -> frozenset[int]:
        """HIS RAMPS OUT OF A CUT THAT LEAD TO NOTHING HE DREW (:attr:`Shape.n`): all
        they touch of his is cuts (a pad of ours, :attr:`added`, is none of his).  A
        cut only carves, so such a ramp ends where it meets the ground beside it; one
        up to a level of his keeps that."""
        own = [s for s in self.ground() if s.n not in self.added]
        plans, of = np.array([s.polygon for s in own], object), {}
        for i, j in shapely.STRtree(plans).query(plans, "dwithin", distance=NEAR_M).T.tolist():
            if own[i].cls in ("ramp", "road strip", "sloped lot") and own[i].key != own[j].key:
                of.setdefault(own[i].key, set()).add(own[j].cls)
        return frozenset(s.n for s in own if of.get(s.key) == {"cut"})

    def moving(self) -> tuple[int, ...]:
        """The structures with a height: each has one shift, a complex that is the deck of a
        bridge alone too (it has no ground)."""
        return tuple(sorted({s.structure for s in self.shapes if s.z and not s.derived}
                            | {p.group for p in self.placed}
                            | {k for b in self.tracks if b.parts is not None
                               for k in np.unique(b.parts).tolist()}))

    def parts_of(self, k: int, xy) -> np.ndarray:
        """Per point the structure what a model of the structure ``k`` has there moves
        with: another only where the model is several complexes (:attr:`Bend.parts`), of
        which ``k`` may be any (MEASURED LOWS 47.79290,12.97350: the undersides of a town
        lay with the one complex its level was read at, 11 m under the houses there)."""
        for b in self.tracks:
            if b.parts is not None and (b.structure == k or k in b.parts):
                return b.part_at(xy)
        return np.full(len(np.asarray(xy, float).reshape(-1, 2)), k)

    def tilts(self, k: int, xy) -> bool:
        """Is what a model of the structure ``k`` has at the point ``xy`` a track between two
        of its complexes (:attr:`Bend.spans`) or stands by itself (:attr:`Bend.lone`): it
        moves with neither."""
        return any((b.structure == k or k in b.parts) and max(b.on[c], -1 if b.lone is None else
                                                              b.lone[c]) >= 0
                   for b in self.tracks if b.parts is not None
                   for c in [b._tree.query((np.asarray(xy, float) - b.corner) / b.cell_m - 0.5)[1]])

    def zeros(self) -> dict[int, float]:
        """Per structure with models the height of the zero of one of them."""
        return {p.group: p.z for p in self.placed} | {
            k: self.placed[b.model].z for b in self.tracks if b.parts is not None
            for k in np.unique(b.parts).tolist()}

    def on_road(self, s: Shape, edge=None) -> bool:
        """Whether ``s`` (its ``edge``) is a road's surface, a cut's or a bank's, no level an
        aircraft stands on: its edge holds no airside pavement (owner RULINGS
        2026-12-23d to 23f; no height is compared).  Not what a taxiway's bridge
        comes down on, whatever its slope, nor what goes on from it alike:
        aircraft roll over it, off an ``edge`` that faces as the bridge's end
        does (KDFW: the bridges end on sloped lots of his, whose sides stand
        5 m over an apron)."""
        return s.n in self.roads if s.n in self.added else (
            s.cls in _ROAD_CLASSES and not any(
                (s.structure, s.cls) == (q.structure, q.cls) and
                s.polygon.dwithin(q.polygon, NEAR_M) and (edge is None or abs(
                    outward(e.pts, "left") @ outward(edge, "left")) > SQUARE)
                for e, q, *_z in self.at_ends))

    @_ft.cached_property
    def bridges(self) -> frozenset[int]:
        """The structures that are a bridge alone (:attr:`bridge_ends`): none of
        his ground is theirs, only what we lay at their ends and past their cuts
        (MEASURED LGAV 37.937521,23.945429: a railway's run-out laid as his ground put
        the bridge 1.8 m higher than its ends say).  A roadway joined to a building is none."""
        return frozenset({e.structure for e in self.bridge_ends if e.kind != ROADWAY_END} - {
            s.structure for s in self.ground() if s.n not in self.added | self.landings})

    @_ft.cached_property
    def at_ends(self) -> list[tuple]:
        """``(bridge end, his ground along most of it just outside, the deck's
        height there, his)`` (contract C4), of those a taxiway runs over."""
        out = []
        for e in (q for q in self.bridge_ends if q.meets != "road"):
            xy = np.array(e.pts) + 2.0 * NEAR_M * outward(e.pts, e.low)
            for s in self.ground():
                on = shapely.contains_xy(s.polygon, *xy.T) if s.n not in self.added else np.zeros(1)
                if on.mean() > 0.5:
                    out.append((e, s, *(float(np.median(q.at(p[on])))
                                        for q, p in ((e, np.array(e.pts)), (s, xy)))))
        return out

    def alone(self) -> frozenset[int]:
        """The complexes of one model alone, at a height of the file's."""
        n = Counter(p.group for p in self.placed)
        return frozenset(p.group for p in self.placed if p.fixed and n[p.group] == 1)

    def unstated(self) -> dict[int, float]:
        """The structures with no height of his at all: no ground of the file,
        and only models whose height was found (:attr:`Placed.how`); per one how
        far apart the levels its models were placed over are (m)."""
        his = {s.structure for s in self.ground() if s.n not in self.added} | {
            p.group for p in self.placed if p.how in ("fixed", "his ground")}
        over: dict[int, list[float]] = {}
        for p in self.placed:
            if p.group not in his:
                over.setdefault(p.group, []).append(p.z - p.agl)
        return {k: max(v) - min(v) for k, v in over.items()}

    def __getstate__(self) -> dict:
        return _fields_of(self)

    @_ft.cached_property
    def plan(self):
        """The union of every pad, floor and deck: where the DEM is not the
        ground this airport stands on."""
        return shapely.union_all([s.polygon for s in self.of("pad", "floor", "deck")])

    def rings(self) -> list[tuple[tuple[float, float], ...]]:
        """The outer rings of :attr:`plan`."""
        return [tuple(p.exterior.coords) for p in shapely.get_parts(self.plan)]


#: the step the survey is read at outside the end of a bridge (m)
_END_STEP_M = 2.0
#: how far outside a building the ground is read where its edge lies in a hole (m): the
#: working grid's posting, which smears the hole's side that far
_ROUND_M = 10.0

#: :attr:`Shape.cls` of the end of a bridge the file had under his ground at a height it
#: worked out, raised to it (``airport/authored_links._Heights``)
RAISED = "raised"


def is_sunken(floor: float, survey: float, storey: float) -> bool:
    """Whether a model's ``floor`` lies under the terrain on purpose: over a ``storey`` under
    its zero, the ``survey`` there, over the same zero, not half as deep."""
    return floor < -storey and not survey < 0.5 * floor


def ground_fit(g: Ground, dem, *, step: float, pad_floor: float, cap: float, storey: float
               ) -> dict[int, tuple[float, float]]:
    """Per structure ``(median, spread p10 to p90)`` of DEM minus authored
    height where its ground meets the surroundings at its own level: the
    outline of its pads, ramps and roads where nothing of his lies beside it;
    with none, its road contacts; with none, its wall
    tops; with none, its floors.  Never a cut's floor nor a wall's low side
    else: a cut lies under the terrain on purpose (master 2026-12-20).  One of
    models alone: where they stand, his ground there or their lowest point.
    What meets the airside is read there alone: the touch points set the height.
    A bridge: where its ends meet the survey (:func:`_ends_terrain`).  Never a
    landing of ours: it takes his height, and would hide the edge it is laid at
    (MEASURED KPHX: the whole east bridge 0.35 m lower); nor a bank (:attr:`Ground.banks`)
    or a cut under his track (:attr:`Ground.railed`), which this fit found: a pad of ours is
    read as it was before one took part of it (MEASURED KPHX: a cut at 33.431704,-112.036386
    lifted a station, its yard and 1 km of track 0.47 m).
    A complex of a parted model (:attr:`Bend.parts`) of several floors, a ``storey`` apart,
    that no airside meets moves as the model's largest: which floor its ground is at, its
    author's height says alone (MEASURED GEML 35.283867,-2.960566: a building on a hillside
    went 6 m into the ground, its upper floor laid on it).  A sunken one (:func:`is_sunken`)
    follows its complex and is none of them (MEASURED LFLL 45.7037,5.0794: two basins in a
    complex put it 10 m into the ground).
    The spread is infinite where nothing could be read.  The figures are the law's
    (``law.tables.ground_fit_figures``).  Where a pack states no heights, a building in a
    pit of the survey (:func:`_dug`) is read outside it."""
    by: dict[int, list] = {}
    ours = {*g.landings, *(s.n for s in g.banks), *g.railed}
    if not getattr(g, "stated", True):          # (each pad as its model draws it)
        drawn = {s.structure for s in g.uncut}
        ours.update(s.n for s in g.shapes if s.n in g.added and s.structure in drawn)
    for s in (*(s for s in g.shapes if s.n not in ours), *g.uncut):
        if s.z and not s.derived:
            by.setdefault(s.structure, []).append(s)
    out = {}

    def read(lines) -> tuple[float, float]:
        off = [np.zeros(0)]
        for s, geom in lines:
            for ln in shapely.get_parts(geom):
                n = max(1, int(math.ceil(ln.length / step)))
                xy = shapely.get_coordinates(ln.interpolate((np.arange(n) + 0.5) / n,
                                                            normalized=True))
                off.append(survey_off(g, s, xy, dem, cap))
                if s.structure in dug:
                    off[-1] = _round_a_hole(off[-1], ln, xy, s, dem, dug[s.structure])
        return _middle(np.concatenate(off))
    dug = {} if getattr(g, "stated", True) else {
        k: own for k, shapes in by.items() for own in [shapely.union_all([
            s.polygon for s in shapes if s.kind in ("pad", "floor", "deck")])]
        if own.area and _dug(own, dem, step, pad_floor)}
    for k, shapes in by.items():
        rim = shapely.MultiPolygon(polygon_parts_with_area(shapely.union_all(
            [s.polygon for s in shapes if s.kind in ("pad", "floor", "deck")]))
            ).boundary.buffer(0.1)
        rim, walls = (parts_met(q) for q in (rim, shapely.union_all([
            s.line for s in shapes if s.kind == "wall"]).buffer(NEAR_M)))
        lines = [(s, ln.difference(walls(ln)), ln) for s in shapes if (
            s.kind == "pad" or s.cls and s.kind == "floor") and s.cls != "cut"
            for ln in [s.polygon.boundary.intersection(rim(s.polygon))]]
        # (behind walls most of the way, and most of its ground: what lies above it
        # beside says nothing of it.  MEASURED KPHX 33.430726,-112.036644: a building's
        # yard 2.4 m under four strips of the plain round it, 2.5 m into the ground)
        shut = [q for q in lines if 2.0 * q[1].length < q[2].length]
        free = [min(s.z) for s, ln, edge in lines if 0.0 < edge.length <= 2.0 * ln.length]
        if shut and free and max(max(s.z) for s, *_ln in shut) < min(free) and 2.0 * sum(
                s.polygon.area for s, *_ln in shut) > sum(s.polygon.area for s, *_ln in lines):
            lines = [(s, edge, edge) for s, _ln, edge in shut]
        lines = [(s, ln) for s, ln, _edge in lines]
        met = [(s, s.line) for s in shapes if s.kind == "contact" and s.meets in ("airside", "pad")]
        if met:
            out[k] = read(met)
            continue
        for pick in ("contact", "wall", "floor"):
            if any(ln.length >= 1.0 for _s, ln in lines):
                break
            lines = [(s, s.polygon.boundary if pick == "floor" else s.line)
                     for s in shapes if s.kind == pick]
        out[k] = read(lines)
    met = {s.structure for s in g.of("contact") if s.meets == "airside"}
    for b in (b for b in g.tracks if b.parts is not None):
        zero = g.placed[b.model].z
        for k in {*np.unique(b.parts).tolist()} & by.keys() - met:
            if np.ptp([min(s.z) for s in by[k] if s.kind == "pad" and not is_sunken(
                    min(s.z) - zero, _survey_round(s.polygon, dem, step) - zero, storey)]
                    or [0.0]) >= storey:
                out[k] = out[b.structure]
    feet: dict[int, list] = {}
    for p in g.placed:
        if p.group not in out and not p.over > pad_floor:
            feet.setdefault(p.group, []).append((*p.foot_xy, p.z + p.foot - np.nan_to_num(p.over)))
    for k, rows in feet.items():
        a = np.array(rows)
        out[k] = _middle(dem.z_many(*a[:, :2].T) - a[:, 2])
    for k in g.bridges:
        out[k] = _ends_terrain([e for e in g.bridge_ends if e.structure == k], dem, cap,
                               storey, out.get(k, (0.0, math.inf)))
    led = dict(g.led)
    return {k: out.get(led.get(k, k), (0.0, math.inf)) for k in g.moving()}


def leads(g: Ground, dem, **figures: float) -> tuple[tuple[int, int], ...]:
    """``(structure, the one it moves as)`` of each of the models that are ONE BUILDING
    (:attr:`Ground.one`; owner RULINGS 2026-12-24a: a complex keeps its author's heights):
    from the one aircraft pavement meets along the most of its edge, else the largest,
    outward, each of floors a ``storey`` apart that the survey (:func:`ground_fit`) would
    move a storey or more off the one it touches moves as that does: which floor its ground
    is at, its author's height says alone.  One with a single level is where its ground is
    (the zeros of two models are read off the survey at two places.  MEASURED KATL
    33.63816,-84.44449: a garage that stands right would go 4.4 m into the ground with a
    canopy begun on a bank), and so is one whose edge on aircraft pavement agrees with
    itself (contract C2, to ``pad_floor``; MEASURED RJTT 35.544514,139.789976: a taxiway's
    bridge, 4.1 m over it).  MEASURED KLAX 33.94384,-118.40997: a terminal's road floor
    went 6 m up to the apron, its glass hall 1.5 m."""
    if not g.one:
        return ()
    fit = ground_fit(_dc.replace(g, led=()), dem, **figures)
    near: dict[int, set[int]] = {}
    for a, b in g.one:
        near.setdefault(a, set()).add(b)
        near.setdefault(b, set()).add(a)
    size, levels = {k: [0.0, 0.0, -k] for k in near}, {k: [] for k in near}
    for s in g.shapes:
        if s.structure in near and s.kind == "contact" and s.meets in ("airside", "pad"):
            size[s.structure][0] += s.line.length
        elif s.structure in near and s.n in g.added:
            size[s.structure][1] += s.polygon.area
            levels[s.structure].append(min(s.z))
    out: dict[int, int] = {}
    left = sorted(near, key=size.get, reverse=True)
    while left:
        todo = left[:1]
        for a in todo:                      # (grows as the building does)
            left.remove(a)
            for b in [b for b in left if b in near[a] and b not in todo]:
                todo.append(b)
                off = abs(fit[b][0] - fit[out.get(a, a)][0])
                if min(off, np.ptp(levels[b])) >= figures["storey"] and not (
                        size[b][0] and fit[b][1] <= figures["pad_floor"]):
                    out[b] = out.get(a, a)
    return tuple(sorted(out.items()))


def _round_a_hole(off: np.ndarray, ln, xy: np.ndarray, s: Shape, dem, own) -> np.ndarray:
    """``off``, the survey over his height at ``xy`` along ``ln``, read :data:`_ROUND_M`
    outside his ground ``own`` instead (nan: his ground there too)."""
    by = shapely.line_locate_point(ln, shapely.points(xy))
    d = shapely.get_coordinates(ln.interpolate(by + 0.5)) - shapely.get_coordinates(
        ln.interpolate(np.maximum(by - 0.5, 0.0)))
    n = np.stack([d[:, 1], -d[:, 0]], axis=1) / np.maximum(hypot_array(*d.T), 1e-9)[:, None]
    out = np.full(len(off), np.nan)
    for side in (n, -n):
        at = xy + _ROUND_M * side
        out = np.where(shapely.intersects_xy(own, *at.T), out, dem.z_many(*at.T) - s.at(xy))
    return out


def _survey_round(area, dem, step: float, of: _t.Callable = np.nanmedian) -> float:
    """``of`` the survey every ``step`` along the edge of ``area``."""
    rim = area.boundary
    z = dem.z_many(*shapely.get_coordinates(points_along(
        rim, np.arange(0.0, rim.length, step))).T)
    return float(of(z)) if np.isfinite(z).any() else math.nan


def _dug(own, dem, step: float, deep: float) -> bool:
    """Whether the survey was flown over the pit a building stands in: at the edge of his
    ground ``own`` it lies ``deep`` or more under the lowest of it all round,
    :data:`_ROUND_M` outside (a slope never does).  MEASURED KMSO 46.919209,-114.084322:
    4,700 m2 dug 4.7 m deep in 2019 put the terminal, and the apron at it, 0.5 m under
    the ground round it.  The rim is walked once (MEASURED LOWS, a town drawn as one
    complex, 190,000 vertices: 460 s a call, 13 s so)."""
    return _survey_round(own, dem, step, np.nanmin) <= _survey_round(
        own.buffer(_ROUND_M), dem, step, np.nanmin) - deep


def seat_of(zeros: _t.Sequence[float], storey: float) -> float:
    """The height of a bridge whose ends ask for ``zeros``: their middle, and where that
    meets none of them, two a ``storey`` or more apart, the highest: a deck goes into no
    ground, which comes up to its low end (``planar/author_pads``).  MEASURED KPHX
    33.435988,-111.986669: 4.4 m; KRDU 35.872,-78.800, two of three ends of a terminal agree:
    the highest took it 9 m up."""
    mid = float(np.median(zeros))
    return float(max(zeros)) if min(abs(q - mid) for q in zeros) >= storey / 2.0 else mid


def survey_off(g: Ground, s: Shape, xy: np.ndarray, dem, cap: float) -> np.ndarray:
    """How far the survey is over the height of ``s`` at the points ``xy`` of it; by a
    bridge that was raised to his ground (:data:`RAISED`), over what it says outside the
    end, where it shows the taxiway and not the cut's bank (:func:`_outside`; MEASURED
    KDFW 32.889483,-97.059902: 3 to 5 m, and the taxiways 3 m down with it)."""
    z = dem.z_many(*xy.T)
    ends = [e for e in g.bridge_ends if e.structure == s.structure and e.cls == RAISED
            ] if s.kind == "contact" else []
    if ends:
        mid = np.array([np.mean(e.pts, axis=0) for e in ends])
        far = hypot_array(*(mid[:, None] - mid).T)
        np.fill_diagonal(far, np.inf)
        off = hypot_array(*(mid[:, None] - xy).transpose(2, 0, 1))
        for k, e in enumerate(ends):
            at = (off.argmin(axis=0) == k) & (off[k] <= far[k].min())
            if at.any():
                z[at] = np.nanmax(_outside(e, xy[at], dem, cap), axis=0)
    return z - s.at(xy)


def _outside(e: Shape, xy, dem, cap: float) -> np.ndarray:
    """Per step out from the bridge end ``e``, as far as it is wide, the height that
    pavement no steeper than a taxiway (``cap``) comes down to at each of ``xy``."""
    out = outward(e.pts, e.low)
    return np.array([dem.z_many(*(np.array(xy) + d * out).T) - cap * d
                     for d in np.arange(0.0, e.line.length + _END_STEP_M, _END_STEP_M)])


def end_asks(e: Shape, dem, cap: float) -> float:
    """How far the pavement that meets the bridge end ``e`` stands over the deck there: the
    highest that pavement no steeper than a taxiway (``cap``) comes down to, for the most of
    the end, from the survey as far outside as the end is wide: at its edge the survey dips
    into the cut it spans (MEASURED KDFW: 3 m), and farther out it is no ground of this road
    (MEASURED LSGG, eight bridges in one model: a hill 1 km behind an end took them 44 m up)."""
    return float(np.nanmax(np.nanmedian(_outside(e, e.pts, dem, cap), axis=1)) - np.mean(e.z))


def _ends_terrain(ends: _t.Sequence, dem, cap: float, storey: float,
                  was: tuple[float, float]) -> tuple[float, float]:
    """``(shift, spread)`` over the ``ends`` of one bridge of what each asks for
    (:func:`end_asks`).  ``was``, how far it moves without them, stays where they bring its
    worst end no nearer."""
    off = [q for e in ends for q in [end_asks(e, dem, cap)] if np.isfinite(q)]
    if not off:
        return was
    seat = min(was[0], seat_of(off, storey), key=lambda s: max(abs(q - s) for q in off))
    return seat, float(np.ptp(off))


def _middle(d: np.ndarray) -> tuple[float, float]:
    d = d[np.isfinite(d)]
    return (float(np.median(d)), float(np.ptp(np.percentile(d, [10, 90])))) if d.size else (
        0.0, math.inf)

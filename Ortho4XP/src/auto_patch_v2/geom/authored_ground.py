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
import typing as _t

import numpy as np
import shapely
from scipy import sparse
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Polygon

from .exact import hypot_array
from .parts import polygon_parts_with_area
from .rotated_rect import rectangle_axes
from .union_find import find_root

__all__ = ["Shape", "Deck", "Bend", "DsfRows", "Ground", "NEAR_M", "STEP_M", "SLOPE",
           "on_triangles", "ground_fit", "undersides",
           "ROLE_OF", "PAD_ROLE", "BURIED"]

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
#: the class of a model's face under his ground (:meth:`Ground.buried`): it
#: shapes nothing, and no pass reads it (:meth:`Ground.of`)
BURIED = "buried"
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


@_dc.dataclass(frozen=True)
class Shape:
    """One feature: ``pts`` its ring (open) or line, ``z`` a height per
    point (``()``: a pad whose level is ours to pick), ``z2`` the second
    height per point (a wall's ``foot``, a portal's ``roof``, a deck's
    ``under``, a pad of ours' lowest: the feet of its one model's walls)."""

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
    #: what that shape is and its slope (:meth:`Ground.classes`)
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
        ring = LineString([*self.pts, self.pts[0]])
        p = np.asarray(ring.coords)
        s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
        zz = np.asarray([*z, z[0]], float)
        out = np.interp(shapely.line_locate_point(ring, shapely.points(xy)), s, zz)
        for i, pt in enumerate(map(tuple, xy.tolist())):
            out[i] = own.get(pt, out[i])
        return out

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
    axis = np.array(rectangle_axes(shapely.union_all(
        [s.polygon for s in pieces], grid_size=_GRID_M))[0])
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
    ground that do, ``(row, his height of its origin)``."""

    sha256: str
    rows: int
    msl_rows: int
    fixed: _t.Mapping[int, tuple[tuple[int, int], ...]]
    joined: _t.Mapping[int, tuple[tuple[int, float], ...]] = _dc.field(default_factory=dict)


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


@_dc.dataclass(frozen=True)
class Bend:
    """A LOW MODEL THAT FOLLOWS THE GROUND, with what rides on it (owner RULINGS
    2026-12-04d, 22e; found in ``airport/authored_links``): one body on a grid
    of its plan, all of it that lies at one place moving alike.  ``structure``
    the one it goes with.  Or A TRACK BETWEEN STRUCTURES (``ends``)."""

    structure: int
    #: the grid's corner and cell (m), its cells, and how steep the move may be
    #: there
    corner: tuple[float, float]
    cell_m: float
    cells: np.ndarray
    cap: np.ndarray
    #: per model of it its number in :attr:`Ground.placed`, and its axes there:
    #: east and north of its origin, then by a metre of its x and of its z
    frames: tuple[tuple[int, tuple[float, ...]], ...] = ()
    #: per cell a place of the model in it and his ground there as drawn (nan: none)
    at_xy: "np.ndarray | None" = None
    his: "np.ndarray | None" = None
    #: what holds a track, from its one end to the other, ``(east, north, structure)``
    ends: tuple[tuple[float, float, int], ...] = ()

    def between(self, of: _t.Mapping[int, float]) -> tuple[np.ndarray, float]:
        """``(moves, grade)`` of a track's cells, its :attr:`ends` moved by ``of``:
        from the one to the next in proportion to how far along the way each is, past
        the last with that; and the steepest of it."""
        at = np.array([e[:2] for e in self.ends])
        way = (at[-1] - at[0]) / np.hypot(*(at[-1] - at[0]))
        t, move = (at - at[0]) @ way, np.array([of[k] for *_xy, k in self.ends])
        by = np.argsort(t, kind="stable")
        t, move = t[by], move[by]
        step = np.abs(np.diff(move))
        return (np.interp((self.at_xy - at[0]) @ way, t, move),
                float((step[step > 0] / np.diff(t)[step > 0]).max(initial=0.0)))

    @_ft.cached_property
    def _graph(self):
        """Neighbouring cells (a knight's move the farthest) by what the move
        may differ between them (m)."""
        at = np.full(self.cells.max(axis=0) + 5, -1)
        at[tuple((self.cells + 2).T)] = np.arange(len(self.cells))
        rows, cols, far = [], [], []
        for d in ((1, 0), (0, 1), (1, 1), (1, -1), (1, 2), (2, 1), (1, -2), (2, -1)):
            other = at[tuple((self.cells + 2 + d).T)]
            i = np.flatnonzero(other >= 0)
            rows.append(i)
            cols.append(other[i])
            far.append(self.cell_m * np.hypot(*d) * np.minimum(self.cap[i], self.cap[other[i]]))
        n = len(self.cells)
        return sparse.csr_matrix((np.concatenate(far), (np.concatenate(rows),
                                                        np.concatenate(cols))), shape=(n, n))

    def follow(self, to: np.ndarray) -> np.ndarray:
        """The move of every cell of a body that follows the ground, which
        moved by ``to`` under it (nan: not known, read off the cells round it
        along the body): the highest that is nowhere over that and nowhere
        steeper than its cap, so where the ground steps it goes into the higher
        side and stands clear on neither.  nan: a part no cell of which is known."""
        g = self._graph.maximum(self._graph.T).tocsr()
        part = connected_components(g, directed=False)[1]
        known = np.isfinite(to)
        got = np.where(known, to, np.nan)
        free = ~known & np.isin(part, part[known])
        if free.any():
            w = g.copy()
            w.data = 1.0 / w.data
            of = sparse.diags(np.asarray(w.sum(axis=1)).ravel()[free]) - w[free][:, free]
            got[free] = spsolve(of.tocsc(), w[free][:, known] @ to[known])
        on = np.flatnonzero(np.isfinite(got))
        if len(on):
            # (one more cell, as far under each as its move is over the least)
            n, least = len(got), got[on].min() - 1.0
            start = sparse.csr_matrix((got[on] - least, (np.zeros(len(on), int), on)), (1, n))
            far = dijkstra(sparse.bmat([[g, None], [start, sparse.csr_matrix((1, 1))]],
                                       format="csr"), directed=True, indices=n)[:n]
            got[on] = far[on] + least
        return got

    def at(self, xy, moves: np.ndarray) -> np.ndarray:
        """The move at points, linear between the middles of the cells; off
        the plan the nearest cell's."""
        q = (np.asarray(xy, float).reshape(-1, 2) - self.corner) / self.cell_m - 0.5
        lo = np.floor(q)
        u, v = (q - lo).T
        four = (lo[:, None] + [[0, 0], [1, 0], [0, 1], [1, 1]]).reshape(-1, 2)
        node, back = np.unique(four, axis=0, return_inverse=True)
        m = moves[self._tree.query(node)[1]][back.ravel()].reshape(-1, 4)
        return ((1 - u) * (1 - v) * m[:, 0] + u * (1 - v) * m[:, 1]
                + (1 - u) * v * m[:, 2] + u * v * m[:, 3])

    @_ft.cached_property
    def _tree(self) -> cKDTree:
        return cKDTree(self.cells)


@_dc.dataclass(frozen=True)
class Ground:
    """A pack's authored ground (schema 2)."""

    path: str
    sha256: str
    converter: str
    shapes: tuple[Shape, ...]
    objects: _t.Mapping[str, DsfRows]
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
    #: those of them on a level a mapped road runs on, a storey down
    #: (``planar/author_pads``)
    roads: frozenset = frozenset()
    #: per pad of ours there, how its level was found (``underside_grid.with_pads``)
    pads: tuple = ()
    #: the ends of the bridges he drew as models that a taxiway runs over, or a
    #: road alone (:attr:`Shape.meets` ``road``): a line
    #: each at the deck's height, the deck on its ``low`` side
    #: (``airport/authored_ground.bridged``)
    bridge_ends: tuple[Shape, ...] = ()
    #: ... and the decks between them
    decks: tuple[Deck, ...] = ()
    #: where the package records bare soil or a decal and no pavement (``None``:
    #: a file that lists no records)
    bare: _t.Any = None
    #: the runway, ours inside his ground too (``planar/author_pads``)
    ours: _t.Any = None
    #: the models that move with a structure, the places they touch at, and the
    #: models near others whose height nothing says (``airport/authored_links.Placed``,
    #: ``Tie``)
    placed: tuple[Placed, ...] = ()
    ties: tuple[Tie, ...] = ()
    unknown: tuple[Placed, ...] = ()
    #: the contacts corrected, ``(its number, ((x, y, metres), ...))``: how far off
    #: his height each lies along its line (``constraints/authored_ground.shifts``)
    corrected: tuple[tuple[int, tuple[tuple[float, float, float], ...]], ...] = ()
    #: those of them that are walls (``airport/wall_class.WallComponent``), and the
    #: stretches of them that hold ground, their two sides as read on this map's
    #: cells (``airport/wall_sides.sides_on_ground``)
    stood: tuple[_t.Any, ...] = ()
    retaining: tuple[_t.Any, ...] = ()
    #: the rows ``(DSF, row)`` of the low models that hold no ground of his
    #: (``airport/authored_ground.at_standing_objects``), and those of them too
    #: wide to follow ours by one height, each a body with what rides on it
    #: (:meth:`Bend.follow`)
    low: tuple[tuple[str, int], ...] = ()
    lying: tuple[Bend, ...] = ()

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
                     if s.kind in kinds and not s.derived and s.cls != BURIED)

    def buried(self, survey, law) -> frozenset[int]:
        """The model floors (:attr:`Shape.n`) UNDER HIS GROUND (owner KMRY read
        2026-12-23: a pit at a runway's end).  The simulator draws a terrace
        model over the ground he shaped -- his own pad or cut where one lies,
        else the ``survey`` -- so a face below that is never seen and shapes
        nothing.  Faces that touch are one surface: over
        ``shell_rim_ground_share`` of it more than ``shell_rim_ground_m`` under
        that ground, all of it is buried, and no remnant leaves a step."""
        ob = law.tables.structures.tunnel.object
        faces = [s for s in self.ground() if s.model]
        if not faces:
            return frozenset()
        plans = [s.polygon for s in faces]
        parent = list(range(len(faces)))
        for i, j in shapely.STRtree(plans).query(plans, "dwithin", distance=NEAR_M).T.tolist():
            parent[find_root(parent, i)] = find_root(parent, j)
        tris = [s.triangles() for s in faces]
        of = np.repeat([find_root(parent, i) for i in range(len(faces))], [len(t) for t in tris])
        t = np.concatenate(tris)
        mid, area = t.mean(axis=1), shapely.area(shapely.polygons(t[:, :, :2]))
        over, _who = self._heights(mid[:, :2], {s.n for s in self.ground() if not s.model}
                                   .__contains__)
        bare = np.isnan(over)
        over[bare] = survey.z_many(*mid[bare, :2].T)
        under = np.bincount(of, area * (mid[:, 2] < over - float(ob.shell_rim_ground_m)),
                            len(faces))
        down = under > float(ob.shell_rim_ground_share) * np.bincount(of, area, len(faces))
        return frozenset(s.n for i, s in enumerate(faces) if down[find_root(parent, i)])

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
        actually a cut below grade").  The first that fits: ``model floor``;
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
            if pieces[0].model:
                out[k] = ("model floor", grade)
                continue
            plan = shapely.union_all([s.polygon for s in pieces], grid_size=_GRID_M)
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
        plan = shapely.union_all([s.polygon for s in pieces], grid_size=_GRID_M)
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
        """His ground at each point with the structure it moves with (``inside``: at
        his edge, that near, none -- but the lowest of the shapes that meet there: the
        foot of the wall between them, or one level.  MEASURED KDFW 32.908590,
        -97.039526: a ditch 1.5 m deep over the line between two pieces of a ramp)."""
        pts = np.asarray(xy, float).reshape(-1, 2)
        z, who = self._heights(pts, lambda _n: True)
        own, tree = self._own
        out = [None if h != h else (float(h), own[k].structure)
               for h, k in zip(z, who, strict=True)]
        for i, p in enumerate(shapely.points(pts)) if inside else ():
            near = tree.query(p, "dwithin", distance=inside)
            if any(own[k].polygon.boundary.distance(p) < inside for k in near):
                out[i] = min(((float(own[k].at(pts[i:i + 1])[0]), own[k].structure)
                              for k in near), default=None) if len(near) > 1 else None
        return out

    @_ft.cached_property
    def _own(self) -> tuple:
        own = [s for s in self.ground() if s.n not in self.added]
        return own, shapely.STRtree([s.polygon for s in own])

    def links(self, law) -> tuple[dict, ...]:
        """HIS RAMPS AND RETAINING WALLS AS CONNECTIONS (owner RULINGS
        2026-12-22e), for whoever moves the pads: per ramp, road strip, sloped
        lot and bank the shapes it meets at its low and its high end (``low``,
        ``high``: their keys, ``None`` our ground), its ``length`` along the
        slope, ``grade`` and ``cap`` -- its role's, or its own where he built it
        steeper: never made steeper; and per ``wall`` between two of his
        levels, stated by his edge or by a wall model standing along it, the
        two and its length."""
        near = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
        floor = float(law.tables.emit.terrace.pad_terrace_floor_m)
        thick = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
        thin = shapely.STRtree([o for o in self.outlines or ()
                                if 2.0 * o.area <= thick * o.length])
        out, walls = [], {}
        for k, pieces in self.drawn().items():
            e = self.rim(pieces, None, law)
            his = e.who != 0
            built = e.wall & his
            if (tall := his & ~built & (np.abs(e.rise) > floor)).any():
                i = np.flatnonzero(tall)
                built[i[np.unique(thin.query(shapely.points(e.ends[i].mean(axis=1)), "dwithin",
                                             distance=thick)[0])]] = True
            for other in np.unique(e.who[built]).tolist():
                pair = (min(k, other), max(k, other))
                walls[pair] = max(walls.get(pair, 0.0), float(e.length[built & (
                    e.who == other)].sum()))
            if pieces[0].cls not in ("ramp", "road strip", "sloped lot", "bank"):
                continue
            cap = law.tables.common.roles.get(ROLE_OF.get(pieces[0].cls, PAD_ROLE))
            up = _plane(pieces)
            up = up / max(float(np.hypot(*up)), 1e-9)
            along = e.ends.reshape(-1, 2) @ up
            ends = []
            for side in (-1.0, 1.0):
                at = his & (np.abs(e.rise) <= near) & (side * (e.out @ up) > 0.5)
                keys = np.unique(e.who[at])
                ends.append(None if not len(keys) else int(max(
                    keys, key=lambda q, at=at: e.length[at & (e.who == q)].sum())))
            out.append({"kind": pieces[0].cls, "shape": k, "low": ends[0], "high": ends[1],
                        "length": float(np.ptp(along)), "grade": pieces[0].grade,
                        "cap": max(pieces[0].grade, 0.0 if cap is None else cap.longitudinal)})
        return (*out, *({"kind": "wall", "low": a, "high": b, "length": m}
                        for (a, b), m in sorted(walls.items())))

    def limits(self) -> tuple[Shape, ...]:
        """The drawn road surfaces our ground stays under (:attr:`Shape.derived`),
        lowest first."""
        return tuple(sorted((s for s in self.shapes if s.kind == "deck" and s.derived),
                            key=lambda s: min(s.z2)))

    def ground(self) -> tuple[Shape, ...]:
        """The pads and floors whose height the file states."""
        return tuple(s for s in self.of("pad", "floor") if s.z)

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
        """The structures with a height: each has one shift."""
        return tuple(sorted({s.structure for s in self.shapes if s.z and not s.derived}
                            | {p.group for p in self.placed}))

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
        his ground is theirs, only what we lay at their ends."""
        return frozenset({e.structure for e in self.bridge_ends} - {
            s.structure for s in self.ground() if s.n not in self.added})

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


def ground_fit(g: Ground, dem, *, step: float, pad_floor: float, cap: float
               ) -> dict[int, tuple[float, float]]:
    """Per structure ``(median, spread p10 to p90)`` of DEM minus authored
    height where its ground meets the surroundings at its own level: the
    outline of its pads, ramps and roads where nothing of his lies beside it;
    with none, its road contacts; with none, its wall
    tops; with none, its floors.  Never a cut's floor nor a wall's low side
    else: a cut lies under the terrain on purpose (master 2026-12-20).  One of
    models alone: where they stand, his ground there or their lowest point.
    What meets the airside is read there alone: the touch points set the height.
    A bridge: where its ends meet the survey (:func:`_ends_terrain`).
    The spread is infinite where nothing could be read.  The figures are the law's
    (``law.tables.ground_fit_figures``)."""
    by: dict[int, list] = {}
    for s in g.shapes:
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
                off.append(dem.z_many(*xy.T) - s.at(xy))
        return _middle(np.concatenate(off))
    for k, shapes in by.items():
        rim = shapely.MultiPolygon(polygon_parts_with_area(shapely.union_all(
            [s.polygon for s in shapes if s.kind in ("pad", "floor", "deck")]))
            ).boundary.buffer(0.1)
        walls = shapely.union_all([s.line for s in shapes if s.kind == "wall"]).buffer(NEAR_M)
        lines = [(s, s.polygon.boundary.intersection(rim).difference(walls))
                 for s in shapes if (s.kind == "pad" or s.cls and s.kind == "floor")
                 and s.cls != "cut"]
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
    feet: dict[int, list] = {}
    for p in g.placed:
        if p.group not in out and not p.over > pad_floor:
            feet.setdefault(p.group, []).append((*p.foot_xy, p.z + p.foot - np.nan_to_num(p.over)))
    for k, rows in feet.items():
        a = np.array(rows)
        out[k] = _middle(dem.z_many(*a[:, :2].T) - a[:, 2])
    for k in g.bridges:
        out[k] = _ends_terrain([e for e in g.bridge_ends if e.structure == k], dem, cap)
    return {k: out.get(k, (0.0, math.inf)) for k in g.moving()}


def _ends_terrain(ends: _t.Sequence, dem, cap: float) -> tuple[float, float]:
    """``(median, spread)`` over the ``ends`` of one bridge of how far the
    pavement that meets each stands over the deck there: the lowest that pavement
    no steeper than a taxiway can come down to from the survey anywhere outside
    the end, as far out as the bridge is long -- at its edge the survey dips into
    the cut it spans (MEASURED KDFW: 3 m)."""
    mid = np.array([np.mean(e.pts, axis=0) for e in ends])
    span = float(hypot_array(*(mid[:, None] - mid).T).max())
    far = np.arange(0.0, span + _END_STEP_M, _END_STEP_M)
    return _middle(np.array([np.nanmax([np.nanmedian(dem.z_many(*(
        np.array(e.pts) + d * outward(e.pts, e.low)).T)) - cap * d for d in far]) - np.mean(e.z)
        for e in ends]))


def _middle(d: np.ndarray) -> tuple[float, float]:
    d = d[np.isfinite(d)]
    return (float(np.median(d)), float(np.ptp(np.percentile(d, [10, 90])))) if d.size else (
        0.0, math.inf)

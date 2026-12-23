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
import typing as _t

import numpy as np
import shapely
from scipy import sparse
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Polygon

from .rotated_rect import rectangle_axes
from .union_find import find_root

__all__ = ["Shape", "StoodWall", "Bend", "DsfRows", "Ground", "NEAR_M", "STEP_M", "SLOPE",
           "on_triangles", "undersides", "grade_of", "ROLE_OF", "PAD_ROLE", "BURIED"]

#: the format's own figures (``terrain_contract.NEAR_M`` / ``STEP_M`` /
#: ``SLOPE``): two points this near are one place; heights this close are one
#: height; and what airside pavement may climb between two contacts
NEAR_M = 0.6
STEP_M = 0.05
SLOPE = 0.015
#: the role a shape's face carries, by what it is (:meth:`Ground.classes`); any
#: other is shaped ground: a level pad, a pad of ours under his models, and his
#: bank -- a ``graded_strip`` is flat ground beside a runway and judged as such
ROLE_OF = {"cut": "tunnel_trench", "road strip": "service_road",
           "ramp": "service_road", "sloped lot": "groundside_pavement"}
PAD_ROLE = "object_pad"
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


@_dc.dataclass(frozen=True)
class Shape:
    """One feature: ``pts`` its ring (open) or line, ``z`` a height per
    point (``()``: a pad whose level is ours to pick), ``z2`` the second
    height per point (a wall's ``foot``, a portal's ``roof``, a deck's
    ``under``)."""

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

    @property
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


def grade_of(pieces: _t.Sequence[Shape]) -> float:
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
    ground that do, ``(row, his height of its origin)``
    (``airport/authored_links``)."""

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
    #: how ``z`` was found: ``fixed``, ``his ground``, ``drawn with``, ``his
    #: level``, ``our ground`` (a pack that states no ground: the survey's)
    how: str
    group: int

    @property
    def level(self) -> float:
        """The height of the ground he stood it over (nan: he shaped none)."""
        return self.z + self.foot - self.over


class StoodWall(_t.NamedTuple):
    """A model that is one straight standing wall and nothing else
    (``airport/outline_walls``): the middle line of its plan, its thickness
    (m) and the structure it moves with.  Of a pack that states no ground any
    straight upright face with two levels of ground on its two sides
    (``airport/pack_models.held_walls``): ``sides`` those left and right of it, at
    even places from end to end, and how far out (m) each is reached."""

    ends: tuple[tuple[float, float], tuple[float, float]]
    thick: float
    structure: int
    sides: tuple[tuple[float, float], ...] = ()
    reach: float = 0.0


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
    """A LINK THAT BENDS between the structures at its ends (owner RULINGS
    2026-12-22d, 22e: "links tilt, bend and skew", "joined at both ends"; found
    in ``airport/authored_links``): models that touch each other, one body on
    a grid of its plan.  Where a structure touches it, it moves as that does;
    between two of them its move is linear along the way, so all of it that
    lies at one place moves alike.  ``structure`` its own number: no shift."""

    structure: int
    #: the grid's corner and cell (m), its cells, the structure each is held
    #: by (-1: none), and how steep the move may be there
    corner: tuple[float, float]
    cell_m: float
    cells: np.ndarray
    held: np.ndarray
    cap: np.ndarray
    #: per model of it its number in :attr:`Ground.placed`, and its axes there:
    #: east and north of its origin, then by a metre of its x and of its z
    frames: tuple[tuple[int, tuple[float, ...]], ...] = ()
    #: of a low model that lies on the ground (:attr:`Ground.lying`), per cell a
    #: place of the model in it and his ground there as drawn (nan: none)
    at_xy: "np.ndarray | None" = None
    his: "np.ndarray | None" = None

    def ends(self) -> list[int]:
        """The structures that hold it."""
        return sorted(set(self.held.tolist()) - {-1})

    def holder(self, xy) -> np.ndarray:
        """The structure whose move it has at each point whatever the others
        do: it holds it there, or the way to every other goes by it (-1: none)."""
        q = (np.asarray(xy, float).reshape(-1, 2) - self.corner) / self.cell_m - 0.5
        ends = self.ends()
        far, apart = self._far[:, self._tree.query(q)[1]], np.zeros((len(ends),) * 2)
        apart[~np.eye(len(ends), dtype=bool)] = -np.inf
        for a, b, m in self.room():
            i, j = ends.index(a), ends.index(b)
            apart[i, j] = apart[j, i] = m
        by = (far[None] + STEP_M >= far[:, None] + apart[:, :, None]).all(axis=1) & np.isfinite(far)
        return np.where(by.any(axis=0), np.array(ends)[by.argmax(axis=0)], -1)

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

    @_ft.cached_property
    def _far(self) -> np.ndarray:
        """Per structure of :meth:`ends` and cell, the least move between
        them the caps allow (m, inf: no way)."""
        return np.array([dijkstra(self._graph, directed=False, min_only=True,
                                  indices=np.flatnonzero(self.held == k)) for k in self.ends()]
                        ).reshape(-1, len(self.cells))

    def room(self) -> list[tuple[int, int, float]]:
        """``(a, b, m)``: how far two of its structures may move apart."""
        ends, far = self.ends(), self._far
        return [(a, b, float(far[i, self.held == b].min()))
                for i, a in enumerate(ends) for j, b in enumerate(ends) if i < j
                if np.isfinite(far[i, self.held == b].min())]

    def moves(self, of: _t.Mapping[int, float]) -> np.ndarray:
        """The move of every cell with its structures at the shifts ``of``:
        nowhere a larger share of its cap than the steepest way between two
        of them asks for, and along that one linear (the middle of the highest
        and the lowest such surface through them)."""
        s = np.array([of[k] for k in self.ends()], float)[:, None]
        share = max((abs(of[a] - of[b]) / m for a, b, m in self.room()), default=0.0)
        d = np.where(np.isfinite(self._far), max(share, 1e-12) * self._far, np.inf)
        got = 0.5 * ((s + d).min(axis=0) + (s - d).max(axis=0))
        lone = ~np.isfinite(self._far).any(axis=0)
        if lone.any():
            got[lone] = got[~lone][cKDTree(self.cells[~lone]).query(self.cells[lone])[1]]
        return got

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

    def steepest(self, moves: np.ndarray) -> float:
        """The largest share of its cap a move asks for."""
        g = self._graph.tocoo()
        return float((np.abs(moves[g.row] - moves[g.col]) / g.data).max(initial=0.0))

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
    #: per pad of ours there, how its level was found (``underside_grid.with_pads``)
    pads: tuple = ()
    #: the ends of the bridges he drew as models that a taxiway runs over: a line
    #: each at the deck's height, the deck on its ``low`` side
    #: (``airport/authored_ground.bridged``)
    bridge_ends: tuple[Shape, ...] = ()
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
    #: those of them that are walls (``planar/author_pads.up_to_walls``)
    stood: tuple[StoodWall, ...] = ()
    #: the links that bend between two or more structures
    bends: tuple[Bend, ...] = ()
    #: the rows ``(DSF, row)`` of the low models that hold no ground of his
    #: (``airport/authored_ground.at_standing_objects``), and those of them too
    #: wide to follow ours by one height, each a body with what rides on it
    #: (:meth:`Bend.follow`)
    low: tuple[tuple[str, int], ...] = ()
    lying: tuple[Bend, ...] = ()
    #: does the pack state its ground?  ``False``: it ships no file, and what is
    #: here was read off its models (``airport/authored_ground.modelled``)
    stated: bool = True

    def bent(self, of: _t.Mapping[int, float]) -> dict[int, _t.Callable]:
        """Per bent link its move at points, with the structures at the shifts
        ``of``."""
        return {b.structure: _ft.partial(b.at, moves=b.moves(of)) for b in self.bends}

    def at_ends(self) -> "Ground":
        """The same with every model of a link that bends that goes with one
        end of it counted to that structure: whose the ground under it is."""
        of = {b.structure: b for b in self.bends}

        def group(p: Placed) -> int:
            if p.group not in of:
                return p.group
            b = of[p.group]
            mid = b.corner + (b.cells + 0.5) * b.cell_m
            near = np.hypot(*(mid - p.xy).T) <= 0.5 * p.size
            own = set(b.holder([p.foot_xy, p.xy, *mid[near]]).tolist())
            return p.group if len(own) > 1 or -1 in own else own.pop()
        return _dc.replace(self, placed=tuple(p._replace(group=group(p)) for p in self.placed))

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
            grade = grade_of(pieces)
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
        """``(height, key)`` of his ground at each point: the highest of the
        shapes ``use`` takes there (nan and 0: none)."""
        own, tree = self._own
        z, who = np.full(len(xy), np.nan), np.zeros(len(xy), int)
        at, on = tree.query(shapely.points(xy), predicate="intersects")
        order = np.argsort(on, kind="stable")
        for q in np.split(order, np.flatnonzero(np.diff(on[order])) + 1) if len(on) else ():
            k = int(on[q[0]])
            if use(own[k].n):
                i = at[q]
                h = own[k].at(xy[i])
                i, h = i[~(h <= z[i])], h[~(h <= z[i])]
                z[i], who[i] = h, own[k].key
        return z, who

    def height(self, xy) -> np.ndarray:
        """His ground at each point (nan: none), the highest where two lie."""
        return self._heights(np.asarray(xy, float).reshape(-1, 2), lambda _n: True)[0]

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

    def limits(self, dem=None, room: float = np.inf) -> tuple[Shape, ...]:
        """The drawn road surfaces our ground stays under (:attr:`Shape.derived`);
        with ``dem``, those a road of ours on the survey could not pass under
        (less than ``room`` over it somewhere), lowest first."""
        out = [s for s in self.shapes if s.kind == "deck" and s.derived]
        if dem is not None:
            at = [np.asarray(s.pts, float) for s in out]
            out = [s for s, p in zip(out, at, strict=True)
                   if (np.asarray(s.z2) - dem.z_many(p[:, 0], p[:, 1])).min() < room]
        return tuple(sorted(out, key=lambda s: min(s.z2)))

    def ground(self) -> tuple[Shape, ...]:
        """The pads and floors whose height the file states."""
        return tuple(s for s in self.of("pad", "floor") if s.z)

    def moving(self) -> tuple[int, ...]:
        """The structures with a height: each has one shift."""
        return tuple(sorted({s.structure for s in self.shapes if s.z and not s.derived}
                            | {p.group for p in self.placed}
                            | {k for b in self.bends for k in b.ends()}))

    def unstated(self) -> dict[int, float]:
        """The structures with no height of his at all: no ground of the file,
        and only models whose height was found (:attr:`Placed.how`; of a pack
        that states no ground every one); per one how
        far apart the levels its models were placed over are (m)."""
        his = {s.structure for s in self.ground() if s.n not in self.added} | {
            p.group for p in self.placed if p.how in ("fixed", "his ground") and self.stated}
        over: dict[int, list[float]] = {}
        for p in self.placed:
            if p.group not in his and np.isfinite(p.level):
                over.setdefault(p.group, []).append(p.level)
        return {k: max(v) - min(v) for k, v in over.items()}

    @property
    def plan(self):
        """The union of every pad, floor and deck: where the DEM is not the
        ground this airport stands on."""
        return shapely.union_all([s.polygon for s in self.of("pad", "floor", "deck")])

    def rings(self) -> list[tuple[tuple[float, float], ...]]:
        """The outer rings of :attr:`plan`."""
        return [tuple(p.exterior.coords) for p in shapely.get_parts(self.plan)]

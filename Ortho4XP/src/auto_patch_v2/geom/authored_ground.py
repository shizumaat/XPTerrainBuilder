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
from shapely.geometry import LineString, Polygon

__all__ = ["Shape", "DsfRows", "Ground", "NEAR_M", "STEP_M", "SLOPE", "on_triangles",
           "undersides"]

#: the format's own figures (``terrain_contract.NEAR_M`` / ``STEP_M`` /
#: ``SLOPE``): two points this near are one place; heights this close are one
#: height; and what airside pavement may climb between two contacts
NEAR_M = 0.6
STEP_M = 0.05
SLOPE = 0.015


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


@_dc.dataclass(frozen=True)
class DsfRows:
    """One DSF of the pack: its sha256, how many placement rows and
    ``OBJECT_MSL`` rows its dump has, and per structure the runs
    ``(first, last)`` of rows that move with it."""

    sha256: str
    rows: int
    msl_rows: int
    fixed: _t.Mapping[int, tuple[tuple[int, int], ...]]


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
    #: where the package records bare soil or a decal and no pavement (``None``:
    #: a file that lists no records)
    bare: _t.Any = None
    #: the runway, ours inside his ground too (``planar/author_pads``)
    ours: _t.Any = None

    def own(self, s: Shape):
        """The plan of the shape ``s`` that is the author's (:attr:`ours`)."""
        return s.polygon if self.ours is None else s.polygon.difference(self.ours)

    def of(self, *kinds: str) -> tuple[Shape, ...]:
        """The author's shapes of ``kinds``."""
        return tuple(s for s in self.shapes if s.kind in kinds and not s.derived)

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
        return tuple(sorted({s.structure for s in self.shapes if s.z and not s.derived}))

    @property
    def plan(self):
        """The union of every pad, floor and deck: where the DEM is not the
        ground this airport stands on."""
        return shapely.union_all([s.polygon for s in self.of("pad", "floor", "deck")])

    def rings(self) -> list[tuple[tuple[float, float], ...]]:
        """The outer rings of :attr:`plan`."""
        return [tuple(p.exterior.coords) for p in shapely.get_parts(self.plan)]

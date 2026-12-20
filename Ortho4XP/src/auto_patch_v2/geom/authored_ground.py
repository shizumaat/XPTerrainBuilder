"""THE SHAPES OF A PACK'S AUTHORED GROUND (``msfs_terrain.geojson``, schema
2): pads, floors, walls, portals, decks and contacts in frame metres, each
belonging to one STRUCTURE that moves up or down as a whole.  Pure geometry;
the reader is ``airport/authored_ground``, the format is stated by the
converter's ``terrain_contract.py``.

A polygon's heights lie in one plane (:meth:`Shape.at` reads that plane); a
line's are interpolated along it.  All heights are AUTHORED ones: the
structure's shift is added by ``constraints/authored_ground.with_shift``.
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon

__all__ = ["Shape", "DsfRows", "Ground", "NEAR_M", "STEP_M", "SLOPE"]

#: the format's own figures (``terrain_contract.NEAR_M`` / ``STEP_M`` /
#: ``SLOPE``): two points this near are one place; heights this close are one
#: height; and what airside pavement may climb between two contacts
NEAR_M = 0.6
STEP_M = 0.05
SLOPE = 0.015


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
        p = np.asarray(self.pts, float)
        if self.kind in ("pad", "floor", "deck"):
            if float(z.max() - z.min()) == 0.0:
                return np.full(len(q), float(z[0]))
            c = p.mean(axis=0)
            g, *_ = np.linalg.lstsq(np.c_[p - c, np.ones(len(p))], z, rcond=None)
            return np.c_[q - c, np.ones(len(q))] @ g
        s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
        return np.interp(shapely.line_locate_point(self.line, shapely.points(q)), s, z)

    def low_strip(self, width: float):
        """The plan ``width`` wide along a wall on its low side."""
        return self.line.buffer(width if self.low == "left" else -width, single_sided=True,
                                join_style="mitre")

    def triangles(self, polygon=None, second: bool = False) -> np.ndarray:
        """``(n, 3, 3)`` corners of the plane over ``polygon`` (its own)."""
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

    def of(self, *kinds: str) -> tuple[Shape, ...]:
        return tuple(s for s in self.shapes if s.kind in kinds)

    def ground(self) -> tuple[Shape, ...]:
        """The pads and floors whose height the file states."""
        return tuple(s for s in self.of("pad", "floor") if s.z)

    def moving(self) -> tuple[int, ...]:
        """The structures with a height: each has one shift."""
        return tuple(sorted({s.structure for s in self.shapes if s.z}))

    @property
    def plan(self):
        """The union of every pad, floor and deck: where the DEM is not the
        ground this airport stands on."""
        return shapely.union_all([s.polygon for s in self.of("pad", "floor", "deck")])

    def rings(self) -> list[tuple[tuple[float, float], ...]]:
        """The outer rings of :attr:`plan`."""
        return [tuple(p.exterior.coords) for p in shapely.get_parts(self.plan)]

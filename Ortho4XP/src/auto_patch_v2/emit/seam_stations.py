"""EVERY MESH EDGE STATION INSIDE A CARRIED SPAN IS A PATCH VERTEX (owner
RULINGS 2026-12-11; spec ``docs/specs/seam-cut-carry-20261211.md`` (5)).

A structure cut or airside pavement carried through the tile-seam band
(``planar/seam_carry``) ends ON the graticule line in both tile pieces.  The
mesh builds each tile's edge from ``[emit.seam] edge_segments`` stations per degree at its own DEM
(``O4_Vector_Map.GLUE_SEGMENTS``); a station falling inside the carried span
would land a DEM node in the patch edge — the dam again, one vertex wide.
So every face edge lying on a graticule line gains a vertex at each station
strictly inside it, valued linearly on that edge, ONCE on the whole surface
before the tile split: both pieces then carry the same ids, the same
lat/lon text and the same ``alt_abs``, and the mesh's gluing network finds
an existing node at every station (the first producer keeps its z).
"""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t

from ..law import Law
from .surface import GradedSurface, SurfaceFace, SurfaceVertex

__all__ = ["with_edge_stations"]


def _graticule_axis(a: _t.Sequence[float], b: _t.Sequence[float]) -> int | None:
    """``1`` when both ``(lat, lon)`` points stand exactly on one meridian,
    ``0`` on one parallel, else ``None``."""
    for axis in (1, 0):
        if a[axis] == b[axis] and float(a[axis]) == float(round(a[axis])):
            return axis
    return None


def _between(sa: float, sb: float, n: int) -> list[float]:
    """The stations ``k / n`` strictly between ``sa`` and ``sb``, from
    ``sa`` towards ``sb``."""
    lo, hi = min(sa, sb), max(sa, sb)
    ks = [k for k in range(math.floor(lo * n), math.ceil(hi * n) + 1)
          if lo < k / n < hi]
    out = [k / n for k in ks]
    return out if sa <= sb else out[::-1]


def with_edge_stations(surface: GradedSurface, law: Law) -> GradedSurface:
    """``surface`` with a vertex at every edge station strictly inside each
    face edge on a graticule line (module doc).  A surface with no such
    edge is returned unchanged."""
    from .graded import z_decimals
    n = int(law.tables.emit.seam.edge_segments)
    zdp = z_decimals(law)
    vs = {v.id: v for v in surface.vertices}

    def rings(f: SurfaceFace):
        return (f.ring, *f.holes)

    edges: set[tuple[int, int]] = set()
    for f in surface.faces:
        for ring in rings(f):
            for a, b in zip(ring, (*ring[1:], ring[0]), strict=True):
                if _graticule_axis(vs[a].ll, vs[b].ll) is not None:
                    edges.add((min(a, b), max(a, b)))
    if not edges:
        return surface
    next_id = max(vs) + 1
    added: list[SurfaceVertex] = []
    inner: dict[tuple[int, int], tuple[int, ...]] = {}
    for a, b in sorted(edges):
        va, vb = vs[a], vs[b]
        along = 0 if _graticule_axis(va.ll, vb.ll) == 1 else 1
        sa, sb = float(va.ll[along]), float(vb.ll[along])
        ids = []
        for s in _between(sa, sb, n):
            z = round(va.z + (vb.z - va.z) * (s - sa) / (sb - sa), zdp)
            ll = (s, va.ll[1]) if along == 0 else (va.ll[0], s)
            added.append(SurfaceVertex(next_id, ll, z))
            ids.append(next_id)
            next_id += 1
        if ids:
            inner[(a, b)] = tuple(ids)
    if not inner:
        return surface

    def threaded(ring: tuple[int, ...]) -> tuple[int, ...]:
        out: list[int] = []
        for a, b in zip(ring, (*ring[1:], ring[0]), strict=True):
            out.append(a)
            if (a, b) in inner:
                out.extend(inner[(a, b)])
            elif (b, a) in inner:
                out.extend(reversed(inner[(b, a)]))
        return tuple(out)

    faces = tuple(_dc.replace(f, ring=threaded(f.ring),
                              holes=tuple(threaded(h) for h in f.holes))
                  for f in surface.faces)
    return _dc.replace(surface, vertices=surface.vertices + tuple(added),
                       faces=faces)

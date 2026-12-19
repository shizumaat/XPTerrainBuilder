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

THE TWO PIECES MAY STILL COME FROM TWO SOLVES: each tile with a threshold
builds the airport, and the second reads the first's solve only while its
inputs are the same (the stage records' keys).  :func:`line_gap` reads the two
installed patches on the line and says how far they stand apart.
"""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t
import xml.etree.ElementTree as ET

from ..law import Law
from .surface import GradedSurface, SurfaceFace, SurfaceVertex

__all__ = ["line_gap", "with_edge_stations"]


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


def _line_levels(patch: str, axis: int, line: float) -> dict[float, float]:
    """``{station along the line: alt_abs}`` of a patch's nodes ON a line."""
    out: dict[float, float] = {}
    for _ev, n in ET.iterparse(patch):
        if n.tag == "node":
            ll = (float(n.get("lat")), float(n.get("lon")))
            if ll[axis] == line:
                z = next((t.get("v") for t in n if t.get("k") == "alt_abs"), None)
                if z is not None:
                    out[ll[1 - axis]] = float(z)
            n.clear()
    return out


class _LineGap(_t.NamedTuple):
    """How two tiles' patches of one airport differ on their shared line."""

    gap_m: float        # the largest height difference, at (lat, lon)
    lat: float
    lon: float
    #: nodes where only one patch has an edge (the other mesh takes the ground)
    lacking: int


def line_gap(patch_a: str, tile_a: tuple[int, int], patch_b: str, tile_b: tuple[int, int],
             segments: int) -> _LineGap | None:
    """Where two neighbouring tiles' installed patches stand furthest apart
    on their shared line; ``None`` when neither has a node on it or the tiles
    share no edge.  A node one patch lacks is read off the other's straight
    edge there: an edge never spans more than one of the mesh edge's
    ``segments`` per degree (:func:`with_edge_stations`)."""
    import bisect
    moved = [k for k in (0, 1) if tile_a[k] != tile_b[k]]
    if len(moved) != 1 or abs(tile_a[moved[0]] - tile_b[moved[0]]) != 1:
        return None
    axis = moved[0]
    line = float(max(tile_a[axis], tile_b[axis]))
    a, b = (_line_levels(p, axis, line) for p in (patch_a, patch_b))
    worst, lacking = (-1.0, 0.0), []
    for p, q in ((a, b), (b, a)):
        ks = sorted(q)
        for s, z in p.items():
            i = bisect.bisect_left(ks, s)
            if s in q:
                g = abs(z - q[s])
            elif 0 < i < len(ks) and (ks[i] - ks[i - 1]) * segments <= 1.0 + 1e-6:
                f = (s - ks[i - 1]) / (ks[i] - ks[i - 1])
                g = abs(z - (q[ks[i - 1]] + f * (q[ks[i]] - q[ks[i - 1]])))
            else:
                lacking.append(s)
                continue
            worst = max(worst, (g, s))
    if worst[0] < 0.0 and not lacking:
        return None
    s = worst[1] if worst[0] > 0.0 or not lacking else min(lacking)
    at = (s, line) if axis == 1 else (line, s)
    return _LineGap(max(worst[0], 0.0), *at, len(lacking))

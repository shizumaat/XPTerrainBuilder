"""THE RAMP END THAT SINKS INTO THE GROUND (issue #516; owner RULINGS
2026-09-13bi / 13cm, the master's reading 2026-10-13 pending the owner).

The owner, on the ramp object that leads up to a terminal: it "should stay
locked to the building and sink into the ground so its ramp meets DEM";
"the top deck meeting the sloping terrain at the ramp ends".  A unit's pad
is the union of its members' footprints (``geom.cluster_outlines``), so a
sloped road deck that is a member of the unit puts its WHOLE footprint
into the flat pad.  Where the deck's low end, at the unit's level, stands
under the natural ground, the pad cuts the ground away to the unit's level
under it and the ramp lies in a pit (SPJC −12.0318118, −77.1134626: the
ramp end 3.9 m under the DEM; the road ran into a 4.1 m step, and since
#631 it ramps down into a trench instead).

THE RULE.  Inside a cluster's outline, the ground where a member's TOP
SURFACE is one CONTINUOUS SLOPED DECK that rises THROUGH the natural
ground — below it at one end, above it further on — and where that ground
stands above the unit's level, is not the pad's: it is returned here as a
SHADE and leaves the outline at the same site and in the same way as a
welded deck's shade (``geom.cluster_outlines`` rule 8).  The terrain there
keeps its own design surface (the DEM, a road), the object keeps its seat
on the unit, and the road meets the deck where the deck comes out of the
ground.  The object stage is not touched.

On a raster of ``[placement] sunken_ramp_grid_m`` cells over the outline:

* ``D`` — the unit's level, estimated as the DEM median over the outline
  (the pad's level is solved later; the estimate only moves the station
  where the trim ends by its error over the deck's grade);
* ``G`` — the DEM at the cell; ``T`` — the member's top surface (the
  highest authored ``y`` of its solid triangles over the cell centre);
* the candidate ground: ``G > D + band`` (``band`` = ``[cockpit]
  visual_m``) — a pad never cuts less than that, so nothing else moves;
* a COMPONENT: candidate cells chained 4-ways where ``T`` changes by at
  most ``sunken_ramp_step_grade`` x the cell — one ROAD deck surface (the
  road cap's 10 % and a cell's noise), never across a wall, a roof edge
  or a roof's pitch (KASE's fire station: its sloped surround climbs
  17-22 % and is a building in a cut, not a ramp);
* a component is a SUNKEN RAMP iff it holds a cell where the deck stands
  under the ground (``D + T < G - band``, the deck at or above its own
  zero, ``T >= -band`` — a pit floor is the basin law's), a cell where it
  stands over it (``D + T > G + band``), comes down to its own zero
  (``min T <= band``: the ramp end's lip — a roof's eave never does) and
  climbs at least ``sunken_ramp_climb_min_m`` — a flat roof or slab in a
  cut never does.

Only a member some part of which reaches under its own zero over the
candidate ground is read at all: the pack authors such a ramp to sink
into the ground (SPJC's ramp walls run 8.76 m under it), and the parse is
the cost (HECA: 86 of 429 members read, 3.6 s of a 1,046 s build).

The shade is the accepted cells' union, widened to the deck's own walls,
closed by half a cell and clipped to the member's own part rings.  It is
derived ONCE, at load beside the clusters (:func:`attach_sunken_ramps`),
and travels as ``Airport.sunken_ramps``: the pad mint
(``classify/evidence``) and its census (``constraints/cluster_pad``, which
may not import this layer) read that one value.
"""
from __future__ import annotations


import numpy as np
from shapely.geometry import Polygon

from ..geom.place_matrix import OBJECT_METRES, place, xplane_m_per_deg

__all__ = []


_MEMO: list = []


def _law(law):
    st = law.tables.structures.placement
    return (float(getattr(st, "sunken_ramp_grid_m", 0.0) or 0.0),
            float(getattr(st, "sunken_ramp_climb_min_m", 1.0)),
            float(getattr(st, "sunken_ramp_step_grade", 0.12)),
            float(law.tables.emit.cockpit.visual_m))


def _poly(ring, to_xy) -> "Polygon | None":
    if len(ring) < 3:
        return None
    q = Polygon([to_xy(lo, la) for la, lo in ring])
    if not q.is_valid:
        q = q.buffer(0.0)
    return None if q.is_empty else q


def _local_frame(to_xy, lat: float, lon: float):
    """``(x0, y0, J)``: the frame at ``(lat, lon)`` and its Jacobian per
    object metre east / north — a footprint a few hundred metres across is
    placed by it to well under a centimetre, without projecting every
    vertex through the scalar entry projection."""
    ml, mo = xplane_m_per_deg(lat)
    x0, y0 = to_xy(lon, lat)
    xe, ye = to_xy(lon + 100.0 / mo, lat)
    xn, yn = to_xy(lon, lat + 100.0 / ml)
    J = np.array([[(xe - x0) / 100.0, (xn - x0) / 100.0],
                  [(ye - y0) / 100.0, (yn - y0) / 100.0]])
    return x0, y0, J


def _member_tris(m, origin, to_xy, cache=None):
    """The member's solid triangles in the planar frame: ``(n, 3, 3)`` of
    ``(x, y, authored y)``, or None when its file cannot be read.  With the
    build's ``ResourceCache`` the file is parsed ONCE for the run — the
    pack read, this pass, ``ramp_feet`` and the object stage share it."""
    got = member_vertices(m, origin, to_xy, cache)
    return None if got is None else got[0][got[1].solid]


def member_vertices(m, origin, to_xy, cache=None):
    """``(P, geometry)``: every authored vertex of the member's file in the
    planar frame, ``P`` ``(n, 3)`` of ``(x, y, authored y)`` indexed as
    ``geometry.vertices`` (a component's ``tris`` index it), or None when
    the file cannot be read or holds no solid triangle."""
    from . import obj8 as _obj8
    from .placement_cut import pristine_path
    try:
        path = pristine_path(m)
        g = cache.geometry(path) if cache is not None else _obj8.parse_obj8(path)
    except (OSError, ValueError):
        return None
    if g is None or not len(g.solid):
        return None
    v = g.vertices
    e, n = place(OBJECT_METRES, float(m.heading_deg), v[:, 0], v[:, 2])
    x0, y0, J = _local_frame(to_xy, float(origin[0]), float(origin[1]))
    xy = np.column_stack([x0 + J[0, 0] * e + J[0, 1] * n,
                          y0 + J[1, 0] * e + J[1, 1] * n])
    return np.column_stack([xy, v[:, 1]]), g


def _top_surface(tris, xs, ys, mask) -> np.ndarray:
    """``T[i, j]`` = the highest triangle over cell centre ``(xs[j],
    ys[i])`` among the cells of ``mask``; NaN where none covers it."""
    T = np.full(mask.shape, np.nan)
    if tris is None:
        return T
    g = xs[1] - xs[0] if len(xs) > 1 else 1.0
    x0, y0 = xs[0], ys[0]
    lo = tris[:, :, :2].min(axis=1)
    hi = tris[:, :, :2].max(axis=1)
    j0 = np.clip(np.ceil((lo[:, 0] - x0) / g).astype(int), 0, len(xs))
    j1 = np.clip(np.floor((hi[:, 0] - x0) / g).astype(int) + 1, 0, len(xs))
    i0 = np.clip(np.ceil((lo[:, 1] - y0) / g).astype(int), 0, len(ys))
    i1 = np.clip(np.floor((hi[:, 1] - y0) / g).astype(int) + 1, 0, len(ys))
    for k in np.nonzero((j1 > j0) & (i1 > i0))[0]:
        sub = mask[i0[k]:i1[k], j0[k]:j1[k]]
        if not sub.any():
            continue
        (ax, ay, az), (bx, by, bz), (cx, cy, cz) = tris[k]
        det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(det) < 1e-9:
            continue                      # a wall seen from above
        X, Y = np.meshgrid(xs[j0[k]:j1[k]], ys[i0[k]:i1[k]])
        l1 = ((by - cy) * (X - cx) + (cx - bx) * (Y - cy)) / det
        l2 = ((cy - ay) * (X - cx) + (ax - cx) * (Y - cy)) / det
        l3 = 1.0 - l1 - l2
        inside = (l1 >= -1e-9) & (l2 >= -1e-9) & (l3 >= -1e-9) & sub
        if not inside.any():
            continue
        z = l1 * az + l2 * bz + l3 * cz
        blk = T[i0[k]:i1[k], j0[k]:j1[k]]
        upd = inside & ~(blk >= z)
        blk[upd] = z[upd]
    return T


def _components(ok, T, step):
    """4-way components of ``ok`` cells whose neighbours' ``T`` differ by
    at most ``step``."""
    lab = np.full(ok.shape, -1, dtype=int)
    comps: list[list[tuple[int, int]]] = []
    H, W = ok.shape
    for i, j in zip(*np.nonzero(ok)):
        if lab[i, j] >= 0:
            continue
        k = len(comps)
        lab[i, j] = k
        stack, cells = [(i, j)], []
        while stack:
            a, b = stack.pop()
            cells.append((a, b))
            for c, d in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
                if (0 <= c < H and 0 <= d < W and ok[c, d] and lab[c, d] < 0
                        and abs(T[c, d] - T[a, b]) <= step):
                    lab[c, d] = k
                    stack.append((c, d))
        comps.append(cells)
    return comps

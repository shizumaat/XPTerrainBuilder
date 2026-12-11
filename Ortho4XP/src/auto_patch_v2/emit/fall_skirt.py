"""THE FALL-AWAY SKIRT beyond the runway zone (owner 2026-12-11, #2434;
amends RULINGS 2026-10-15g (B) "straight to DEM").

Where the runway's graded zone — its band and the RSA end area — stands
above the ground at its OUTER edge, the ground falls away from it at the
embankment slope ``zones.adjacent_ground.fall_skirt_slope`` (1:4, the
gentle end of the owner's 1:3-1:4; gentler than the ``emit.design.
bank_slope`` cliff line, so the census never reads it as a step) down to
the DEM instead of stepping straight onto it.  ROFA standard S-4 (AC 150/5300-13B Table 3-8): beyond
the RSA the ground falls away from it.

ONE emit-time pass over the solved surface — no solver row (RULINGS
2026-10-15g (B) refuted the 15c (3) bank rows): the zone is solved by its
own law exactly as before, and the skirt is drawn after, from it.

* THE CREST is every OPEN edge (no other face shares it) of a runway-family
  zone face's outer ring (ref ``adjacent_ground:runway:…``) — except where
  it is a TERRAIN EDGE (RULINGS 2026-09-10b/10c, ``planar/terrain_edge``):
  there the zone ended at the natural crest, and the DEM's own slope is
  the bank.
* A crest vertex standing more than ``zones.adjacent_ground.
  fall_skirt_min_drop_m`` (the 0.5 m ground visibility bar, 09-12y) over
  the DEM gets a TOE: the first point outward (along the miter of its open
  edges' normals) where the line falling at the bank slope meets the DEM,
  within ``fall_skirt_max_run_m``.  The toe stands ON the DEM, so the patch
  meets the mesh there.  ONLY FALLING: a vertex at or below the ground, or
  one whose line never meets it (ground falling faster than the bank — an
  escarpment, 15g (C)), keeps 15g (B): straight to the DEM.
* Each open edge with a toe at either end becomes one skirt face (a quad,
  or a triangle where one end has none), ref :data:`SKIRT_PREFIX`, role
  ``graded_strip``.
* ONLY BEYOND THE ZONE THE LAW NAMES: a skirt face never enters any
  runway's NOMINAL zone (its zone-2 half-width beside the pavement and the
  full RSA length beyond each end, ``tables.runway_zone_edge_offset_m`` /
  ``runway_safety_area_length_m`` — the area the strip tie prices): where
  a zone was trimmed short of it, the ground there is the zone law's, not
  the skirt's.
* NEVER TOUCHING PAVEMENT, NEVER OVER A ROAD, WALL OR BUILDING: a skirt face
  that would overlap any other face of the surface (pavement, a road
  ribbon, a taxi zone) grown by ``groundside_cutback_m``, a mapped highway
  (its ribbon half-width, ``airport/road_ways.ribbon_half_width_m``, plus
  the stand-off), a retaining wall or a building footprint, the water, or an
  earlier skirt face, is not drawn: that stretch keeps 15g (B), and the
  road / wall keeps its own grade (RULINGS 2026-10-03c "the wall is the
  step", 19i).

No airport is named (RULINGS 2026-10-05e)."""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t

from ..law import Law
from .graded import z_decimals
from .surface import GradedSurface, SurfaceFace, SurfaceVertex

__all__ = ["SKIRT_PREFIX", "SkirtReport", "with_fall_skirt"]

#: the ref prefix of a skirt face (``graded_strip`` role)
SKIRT_PREFIX = "fall_skirt:"
#: the zone faces the skirt falls from: the runway family's
_RUNWAY_ZONE_PREFIX = "adjacent_ground:runway:"
#: the margin a skirt face is shrunk by before the keep-out test, so the
#: crest edge it shares with its own zone face never reads as an overlap
_TOUCH_M = 0.05
#: bisection steps refining a toe between two march stations
_BISECT = 20


@_dc.dataclass
class SkirtReport:
    """What the pass did: crest vertices over the bar, toes found, faces
    drawn and refused, the highest crest it fell from."""

    crest_over_bar: int = 0
    toes: int = 0
    no_toe: int = 0
    faces: int = 0
    refused: int = 0
    max_drop_m: float = 0.0

    def line(self, icao: str) -> str:
        return (f"[{icao}] fall skirt (#2434): {self.crest_over_bar} runway-zone crest "
                f"vertices over the bar, {self.toes} toes drawn ({self.no_toe} never meet the "
                f"ground: straight to DEM), {self.faces} faces drawn, {self.refused} refused "
                f"(pavement / road / wall / building / water / overlap), highest crest "
                f"{self.max_drop_m:.2f} m")


def _open_edges(surface: GradedSurface) -> dict[tuple[int, int], int]:
    """``{(a, b): face index}`` of every outer-ring edge of a runway-zone
    face that no other ring or hole shares, ``a -> b`` in ring order."""
    count: dict[tuple[int, int], int] = {}
    for f in surface.faces:
        for ring in (f.ring, *f.holes):
            n = len(ring)
            for i in range(n):
                k = (min(ring[i], ring[(i + 1) % n]), max(ring[i], ring[(i + 1) % n]))
                count[k] = count.get(k, 0) + 1
    out: dict[tuple[int, int], int] = {}
    for fi, f in enumerate(surface.faces):
        if not str(f.ref).startswith(_RUNWAY_ZONE_PREFIX):
            continue
        n = len(f.ring)
        for i in range(n):
            a, b = f.ring[i], f.ring[(i + 1) % n]
            if count[(min(a, b), max(a, b))] == 1:
                out[(a, b)] = fi
    return out


def _ccw(xy: _t.Sequence[tuple[float, float]]) -> bool:
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1)
               in zip(xy, (*xy[1:], xy[0]), strict=True)) > 0.0


def _outward(edges, xy_of, faces) -> dict[int, tuple[float, float]]:
    """Each crest vertex's outward direction: the miter of its open edges'
    outward normals, scaled so the run perpendicular to each edge is the
    unit (miter limit 2)."""
    ccw = {fi: _ccw([xy_of[v] for v in faces[fi].ring]) for fi in set(edges.values())}
    normals: dict[int, list[tuple[float, float]]] = {}
    for (a, b), fi in edges.items():
        (xa, ya), (xb, yb) = xy_of[a], xy_of[b]
        L = math.hypot(xb - xa, yb - ya)
        if L <= 0.0:
            continue
        nx, ny = (yb - ya) / L, -(xb - xa) / L          # right of a -> b
        if not ccw[fi]:
            nx, ny = -nx, -ny
        normals.setdefault(a, []).append((nx, ny))
        normals.setdefault(b, []).append((nx, ny))
    out = {}
    for v, ns in normals.items():
        sx, sy = sum(n[0] for n in ns), sum(n[1] for n in ns)
        m = math.hypot(sx, sy)
        if m <= 1e-9:
            continue
        ux, uy = sx / m, sy / m
        scale = 1.0 / max(min(ux * n[0] + uy * n[1] for n in ns), 0.5)
        out[v] = (ux * scale, uy * scale)
    return out


def _toe_run(z0: float, x: float, y: float, d: tuple[float, float], dem_z,
             slope: float, max_run: float, step: float) -> float | None:
    """The run ``t`` where ``z0 - slope * t`` first meets the DEM along
    ``(x, y) + d * t``; ``None`` when it does not within ``max_run``."""
    def above(t: float) -> bool:
        g = dem_z(x + d[0] * t, y + d[1] * t)
        return math.isfinite(g) and z0 - slope * t > g
    lo, t = 0.0, step
    while t <= max_run + step:
        t = min(t, max_run)
        if not above(t):
            for _ in range(_BISECT):
                mid = 0.5 * (lo + t)
                lo, t = (mid, t) if above(mid) else (lo, mid)
            return t
        if t >= max_run:
            return None
        lo, t = t, t + step
    return None


def _nominal_zones(surface: GradedSurface, xy_of, airport, law: Law) -> list:
    """Each runway's NOMINAL zone (module docstring) as the strip tie reads
    it (``verify/strips.runway_edge_tie``): every runway-family face grown
    by its class's zone-edge offset — a crossing piece under its first
    ref's runway — and each runway's full RSA beyond its ends; all shrunk
    by the identity spacing, so the crest the zone shares reads apart."""
    from shapely.geometry import LineString, Polygon
    from ..constraints.runway_profile import RUNWAY_FAMILY
    from ..law.reference_code import runway_status
    from ..law.tables import (runway_safety_area_length_m, runway_zone_edge_offset_m,
                              zone2_half_width_m)
    tol = float(law.tables.emit.identity.min_distinct_spacing_m)
    by_id = {str(rw.id): rw for rw in getattr(airport, "runways", ()) or ()}
    out = []
    for f in surface.faces:
        rw = by_id.get(str(f.ref).split("+")[0])
        if f.role not in RUNWAY_FAMILY or rw is None or len(f.ring) < 3:
            continue
        off = runway_zone_edge_offset_m(law, f.code_number, f.code_letter,
                                        0.5 * float(rw.width_m), runway_status(rw))
        if off is not None:
            out.append(Polygon([xy_of[v] for v in f.ring]).buffer(off - tol, join_style="mitre"))
    for rw in by_id.values():
        (ax, ay), (bx, by) = rw.ends[0].xy, rw.ends[1].xy
        L = math.hypot(bx - ax, by - ay)
        st = runway_status(rw)
        hw = zone2_half_width_m(law, "runway", rw.code_number, rw.code_letter, st)
        if L <= 0.0 or not hw:
            continue
        ux, uy = (bx - ax) / L, (by - ay) / L
        rsa = runway_safety_area_length_m(law, rw.code_number, rw.code_letter, st)
        out.append(LineString([(ax - ux * rsa, ay - uy * rsa), (bx + ux * rsa, by + uy * rsa)]
                              ).buffer(max(hw, 0.5 * float(rw.width_m)) - tol, cap_style="flat"))
    return out


def _keep_outs(surface: GradedSurface, xy_of, airport, law: Law) -> list:
    """The keep-out polygons (module docstring)."""
    from shapely.geometry import LineString, Polygon
    from ..airport.road_ways import ribbon_half_width_m
    cut = float(law.tables.zones.adjacent_ground.groundside_cutback_m)
    geoms = []
    for f in surface.faces:
        if len(f.ring) < 3:
            continue
        p = Polygon([xy_of[v] for v in f.ring],
                    [[xy_of[v] for v in h] for h in f.holes if len(h) >= 3])
        p = p if p.is_valid else p.buffer(0)
        geoms.append(p if str(f.ref).startswith(_RUNWAY_ZONE_PREFIX)
                     else p.buffer(cut, join_style="mitre"))
    for w in getattr(airport, "osm_ways", ()) or ():
        if (w.tags or {}).get("highway") and len(w.points) >= 2:
            half = ribbon_half_width_m(w.tags, law) + cut
            geoms.append(LineString(w.points).buffer(half, cap_style="flat"))
    for wall in getattr(airport, "retaining_walls", ()) or ():
        fp = getattr(wall, "footprint", None)
        if fp is not None and not fp.is_empty:
            geoms.append(fp.buffer(cut))
    for b in getattr(airport, "buildings", ()) or ():
        if len(b.outer) >= 3:
            geoms.append(Polygon(b.outer).buffer(cut))
    geoms.extend(_nominal_zones(surface, xy_of, airport, law))
    return [g for g in geoms if g is not None and not g.is_empty]


def _toes(surface, edges, xy_of, dem, law: Law, rep: SkirtReport) -> dict:
    """``{crest vertex: toe xy}`` (module docstring)."""
    ag = law.tables.zones.adjacent_ground
    bar, max_run = float(ag.fall_skirt_min_drop_m), float(ag.fall_skirt_max_run_m)
    slope = float(ag.fall_skirt_slope)
    step = float(law.tables.emit.design.edge_grid_m)
    z_of = {v.id: v.z for v in surface.vertices}
    out = {}
    for v, d in _outward(edges, xy_of, surface.faces).items():
        x, y = xy_of[v]
        g = dem.z(x, y)
        h = z_of[v] - g if math.isfinite(g) else 0.0
        if h <= bar:
            continue
        rep.crest_over_bar += 1
        rep.max_drop_m = max(rep.max_drop_m, h)
        t = _toe_run(z_of[v], x, y, d, dem.z, slope, max_run, step)
        if t is None:
            rep.no_toe += 1
            continue
        out[v] = (x + d[0] * t, y + d[1] * t)
    return out


def _off_terrain_edges(edges, xy_of, terrain_edges, tol: float) -> dict:
    """``edges`` less those lying on a terrain edge line (both ends within
    ``tol`` of one)."""
    if not terrain_edges:
        return edges
    import shapely
    from shapely.geometry import Point
    tree = shapely.STRtree(list(terrain_edges))

    def on(v: int) -> bool:
        p = Point(xy_of[v])
        return any(terrain_edges[i].distance(p) <= tol for i in tree.query(p.buffer(tol)))
    return {k: fi for k, fi in edges.items() if not (on(k[0]) and on(k[1]))}


def with_fall_skirt(surface: GradedSurface, airport, law: Law,
                    report: SkirtReport | None = None,
                    terrain_edges: _t.Sequence = ()) -> GradedSurface:
    """The surface with the fall-away skirt drawn beyond its runway zone
    (module docstring); the same object where nothing is drawn.
    ``terrain_edges``: the map's terrain-edge lines (``emit/terrain_edge.
    edge_lines``), whose crest keeps the DEM's own bank."""
    import shapely
    from shapely.geometry import Polygon
    from ..law.tables import snap_margin_m
    rep = report if report is not None else SkirtReport()
    dem = getattr(airport, "dem", None)
    edges = _open_edges(surface)
    if not edges or dem is None:
        return surface
    to_xy, to_ll = airport.frame.transformers()
    xy_of = {v.id: tuple(to_xy(v.ll[1], v.ll[0])) for v in surface.vertices}
    edges = _off_terrain_edges(edges, xy_of, tuple(terrain_edges), snap_margin_m(law))
    toe_xy = _toes(surface, edges, xy_of, dem, law, rep)
    if not toe_xy:
        return surface
    geoms = _keep_outs(surface, xy_of, airport, law)
    tree = shapely.STRtree(geoms)
    water = getattr(dem, "is_water", None)
    dp, zdp = int(surface.identity_dp), z_decimals(law)
    next_v = max(v.id for v in surface.vertices) + 1
    next_f = max(f.id for f in surface.faces) + 1
    toe_id: dict[int, int] = {}
    new_v: list[SurfaceVertex] = []
    new_f: list[SurfaceFace] = []
    drawn: list = []
    for (a, b), fi in sorted(edges.items()):
        ta, tb = toe_xy.get(a), toe_xy.get(b)
        if ta is None and tb is None:
            continue
        poly = Polygon([xy_of[a], *(t for t in (ta, tb) if t), xy_of[b]])
        probe = poly.buffer(-_TOUCH_M) if poly.is_valid else None
        if (probe is None or probe.is_empty
                or any(geoms[i].intersects(probe) for i in tree.query(probe))
                or any(p.intersects(probe) for p in drawn)
                or (water is not None and any(water(*t) for t in (ta, tb) if t))):
            rep.refused += 1
            continue
        drawn.append(poly)
        ring = [a]
        for v, t in ((a, ta), (b, tb)):
            if t is None:
                continue
            if v not in toe_id:
                lat, lon = to_ll(*t)
                toe_id[v] = next_v
                new_v.append(SurfaceVertex(next_v, (round(lat, dp), round(lon, dp)),
                                           round(float(dem.z(*t)), zdp)))
                next_v += 1
            ring.append(toe_id[v])
        ring.append(b)
        parent = surface.faces[fi]
        new_f.append(SurfaceFace(next_f, "graded_strip", f"{SKIRT_PREFIX}{len(new_f)}",
                                 tuple(ring), (), parent.side, parent.code_number,
                                 parent.code_letter))
        next_f += 1
    rep.toes, rep.faces = len(toe_id), len(new_f)
    if not new_f:
        return surface
    return _dc.replace(surface, vertices=surface.vertices + tuple(new_v),
                       faces=surface.faces + tuple(new_f))

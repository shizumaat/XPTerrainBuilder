"""THE TERRAIN EDGE — adjacent ground ends at a rim road or a crest
(owner RULINGS 2026-09-10b/10c; spec ``auto-patch-v2/design-surface-spec.md``
§19).

The adjacent-ground rings are LAW surfaces with no DEM term (09b (3)), so
an end corridor 240 m long holds its designed level right over the lip of
a natural plateau and the bank behind it becomes a wall (CYXY, 19 m in
5.6 m).  The owner's law: the ring's EXTENT ends at the physical edge.

The clip happens at the SINGLE derivation site (``planar/zones.py``
``zone_regions``, which calls this module) so every downstream reader —
the arrangement, the zone bands, the strips, the census, the bank — sees
one trimmed polygon and nothing else changes (spec §19.3).

Construction, per region part:
  1. the part is rasterised at ``edge_grid_m`` and each cell is read along
     the ray from its nearest PAVEMENT edge against the strip's OWN surface
     (the edge's level less the zone law's steepest fall at that distance).
     The ray's CREST is its last station with the ground within
     ``edge_min_drop_m`` of that surface; where the ground falls below the
     surface faster than ``bank_slope`` from there, and by more than that
     bank falls over ``edge_probe_m``, the ray is cut back TO the crest
     (:func:`_crest_geometry`);
  2. a ROAD whose line runs within ``edge_road_snap_m`` INSIDE that crest
     over at least ``edge_road_run_m`` governs: the barrier there is the
     road's OUTER EDGE (``road_profile.lane_width_m`` — the ribbon's own
     half-width — plus ``zones.adjacent_ground.groundside_cutback_m``,
     which every road already receives), so the region ends flush at it;
  3. what survives is the part connected to the pavement side without
     crossing a barrier, opened by the identity snap margin so the edge
     carries no sliver (04u).

A part with no crest cell and no governing road is returned UNCHANGED —
byte-identical to a build without this law.
"""
from __future__ import annotations

import dataclasses as _dc
import math

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree

from ..airport.road_ways import ribbon_half_width_m, road_ways
from ..law import Law
from ..law.tables import snap_margin_m
from ..airport.dem import dem_z_many

__all__ = ["EdgeClip", "EdgeReport", "road_lines", "road_edges", "road_ways", "road_half_width_m",
           "clip_to_terrain_edge"]

_MITRE = dict(join_style="mitre", mitre_limit=2.0)


@_dc.dataclass(frozen=True)
class EdgeClip:
    """One region's trim: what is left, the EDGE segments the trim made
    (the boundary the DEM takes over from), and which rule made them."""

    kept: object                      # Polygon | MultiPolygon (may be empty)
    lines: tuple[LineString, ...] = ()
    kind: str = "none"                # "none" | "crest" | "road"


@_dc.dataclass
class EdgeReport:
    """What the terrain edge did, for the build log."""

    regions: int = 0
    trimmed_crest: int = 0
    trimmed_road: int = 0
    emptied: int = 0
    area_cut_m2: float = 0.0
    edge_length_m: float = 0.0
    roads_governing: int = 0
    #: §37 (11) (1) THE SHORE TRIMS THE ZONES (owner RULINGS 2026-09-15f
    #: item 2): how much zone region the WATER cut away, and how much of
    #: the trimmed boundary is the coastline itself — the SEA WALL line.
    shore_cut_m2: float = 0.0
    shore_edge_m: float = 0.0
    shore_regions: int = 0
    #: Q245 (owner 2026-10-27): the survey's open trenches the TAXIWAY zones
    #: gave way to (``lidar_road.survey_road_trenches``), and the area cut.
    survey_trenches: int = 0
    trench_cut_m2: float = 0.0
    #: #2111 R2: the barriers a runway end area ended at
    #: (``planar/end_barriers``), and the band area behind them
    end_barriers: int = 0
    end_barrier_cut_m2: float = 0.0
    #: #2282: the PITS a crest enclosed inside a kept region, filled by it
    #: (``_fill_pits``), and their area
    pits_filled: int = 0
    pit_fill_m2: float = 0.0

    def line(self) -> str:
        shore = "" if self.shore_regions == 0 else (
            f"; THE SHORE (§37 (11) (1); every water edge, RULINGS 2026-10-20k) "
            f"cut {self.shore_cut_m2:,.0f} m² off "
            f"{self.shore_regions} region(s), {self.shore_edge_m:,.0f} m of water edge")
        return (f"terrain edge: {self.trimmed_crest} region(s) cut at a CREST, "
                f"{self.trimmed_road} at a ROAD ({self.roads_governing} road run(s)), "
                f"{self.emptied} emptied; {self.area_cut_m2:,.0f} m² beyond the "
                f"edge given back to the DEM, {self.edge_length_m:,.0f} m of edge"
                + shore + ("" if self.survey_trenches == 0 else
                           f"; {self.survey_trenches} surveyed trench(es) cut "
                           f"{self.trench_cut_m2:,.0f} m² out of the taxiway zones (Q245)")
                + ("" if self.end_barriers == 0 else
                   f"; {self.end_barriers} barrier(s) ended a runway end area "
                   f"(#2111 R2), {self.end_barrier_cut_m2:,.0f} m² behind them")
                + ("" if self.pits_filled == 0 else
                   f"; {self.pits_filled} enclosed pit(s) filled by their region "
                   f"(#2282), {self.pit_fill_m2:,.0f} m²"))


def road_lines(osm_ways=()) -> tuple[LineString, ...]:
    """The AT-GRADE OSM road centrelines in the frame: every way carrying
    a ``highway`` tag from the road feeds (``airport/osm.load_feed``'s
    ``airport_small_roads`` / ``big_roads``, already loaded into
    ``Airport.osm_ways``) that is neither a BORE nor a BRIDGE.

    ONE derivation for both consumers (§19 rule 2's rim road and §34 (4)'s
    band subtraction).  A ``tunnel`` or ``bridge`` way's centreline is not
    the surface: a bored road under the band neither ends the adjacent
    ground nor takes a ribbon out of it, and a viaduct over it is the
    deck's own law (the structure passes carry both, ``planar/structures``).
    """
    return tuple(ln for _w, ln in road_ways(osm_ways))


def road_half_width_m(law: Law, tags=None) -> float:
    """A mapped road's RIBBON half-width plus the ``groundside_cutback_m``
    every road already receives: the way's mapped width
    (``airport/road_ways.ribbon_half_width_m``, #949) when its ``tags``
    are given, else the core lane width.  ONE reading for §19 rule 2's
    outer-edge barrier."""
    half = (ribbon_half_width_m(tags, law) if tags is not None
            else float(law.tables.emit.road_profile.lane_width_m))
    return half + float(law.tables.zones.adjacent_ground.groundside_cutback_m)


def road_edges(osm_ways, law: Law) -> tuple[tuple[LineString, float], ...]:
    """:func:`road_lines` WITH each road's barrier half-width
    (:func:`road_half_width_m` at its own tags), for §19 rule 2: a wide
    road's outer edge stands where its mapped ribbon ends (#944)."""
    return tuple((ln, road_half_width_m(law, w.tags or {}))
                 for w, ln in road_ways(osm_ways))


def _segment_ends(geom) -> np.ndarray:
    """The two ends of every segment of ``geom``'s rings (a polygon's
    exterior, then its holes) or lines, part by part in walking order, as
    one ``(n, 2, 2)`` float array — ONE coordinate read per ring
    (``shapely.get_coordinates``), never one per vertex."""
    ends: list[np.ndarray] = []
    for g in getattr(geom, "geoms", [geom]):
        if g.is_empty:
            continue
        rings = [g.exterior, *g.interiors] if g.geom_type == "Polygon" else [g]
        for ring in rings:
            if ring.geom_type not in ("LinearRing", "LineString", "Point"):
                raise NotImplementedError(
                    f"terrain edge: no segments of a {ring.geom_type} seed part")
            cs = shapely.get_coordinates(ring)
            if len(cs) > 1:
                ends.append(np.stack([cs[:-1], cs[1:]], axis=1))
    return np.concatenate(ends) if ends else np.zeros((0, 2, 2))


def _feet(px: np.ndarray, py: np.ndarray, seed) -> np.ndarray:
    """The nearest point of ``seed``'s boundary to each point, ``(n, 2)``;
    the point itself where ``seed`` has no segment."""
    p = np.stack([px, py], axis=1)
    ab = _segment_ends(seed)
    if not len(ab):
        return p
    tree = STRtree(shapely.linestrings(ab))
    idx = np.asarray(tree.nearest(shapely.points(px, py)), dtype=int)
    a = ab[idx, 0, :]
    b = ab[idx, 1, :]
    d = b - a
    L2 = (d ** 2).sum(axis=1)
    t = np.where(L2 > 0.0, ((p - a) * d).sum(axis=1) / np.where(L2 > 0.0, L2, 1.0), 0.0)
    return a + np.clip(t, 0.0, 1.0)[:, None] * d


def _outward(px: np.ndarray, py: np.ndarray, seed) -> tuple[np.ndarray, np.ndarray]:
    """The unit vector from each point AWAY from the nearest point of the
    region's pavement side (zero where the point is on it)."""
    u = np.stack([px, py], axis=1) - _feet(px, py, seed)
    n = np.hypot(u[:, 0], u[:, 1])
    ok = n > 1.0e-9
    ux = np.where(ok, u[:, 0] / np.where(ok, n, 1.0), 0.0)
    uy = np.where(ok, u[:, 1] / np.where(ok, n, 1.0), 0.0)
    return ux, uy


def _crest_geometry(part: Polygon, pavement, dem, law, fall_m) -> object:
    """The ground of one region part BEYOND ITS CREST (rule 1; owner RULINGS
    2026-09-10b (A): the strip ends "where the DEM falls below the ring's
    surface faster than the bank slope"), as one geometry.

    ``fall_m(d)``: the zone law's steepest fall ``d`` metres out, the lowest
    surface the strip may take, so a strip the law can bring down to its
    ground is never cut.  The pavement edge's level is the DEM at the ray's
    foot: this stage runs before the solve, and the airside solve holds its
    edges near that ground (``model/end_area`` reads a runway end the same
    way).  The part's own boundary is read with the cells, so a drop between
    the last cell and the strip's outer edge is not missed."""
    d = law.tables.emit.design
    g, tol, bank = float(d.edge_grid_m), float(d.edge_min_drop_m), float(d.bank_slope)
    minx, miny, maxx, maxy = part.bounds
    gx = minx + (np.arange(max(1, int((maxx - minx) / g) + 1)) + 0.5) * g
    gy = miny + (np.arange(max(1, int((maxy - miny) / g) + 1)) + 0.5) * g
    X, Y = (a.ravel() for a in np.meshgrid(gx, gy))
    inside = shapely.intersects_xy(part, X, Y)
    ring = shapely.get_coordinates(shapely.segmentize(part.boundary, g))
    X, Y = np.concatenate([X[inside], ring[:, 0]]), np.concatenate([Y[inside], ring[:, 1]])
    foot = _feet(X, Y, pavement)
    ux, uy = _outward(X, Y, pavement)
    out = np.hypot(X - foot[:, 0], Y - foot[:, 1])
    level = dem_z_many(dem, foot[:, 0], foot[:, 1])
    # the last station near the strip, and the drop there; past it the crest
    crest_s, crest_drop = np.zeros(len(X)), np.zeros(len(X))
    beyond = np.zeros(len(X), dtype=bool)
    for k in range(1, int(math.ceil(float(out.max()) / g)) + 1):
        on = np.flatnonzero(out > (k - 1) * g)
        s = np.minimum(k * g, out[on])
        ground = dem_z_many(dem, foot[on, 0] + ux[on] * s, foot[on, 1] + uy[on] * s)
        drop = level[on] - fall_m(s) - ground
        # no reading is no drop: the strip stands where the DEM is silent
        drop = np.where(np.isfinite(drop), drop, 0.0)
        near = drop <= tol
        # the first station past the tolerance: the crest is where it was crossed
        t = np.where(near | (crest_drop[on] >= tol), 0.0,
                     (tol - crest_drop[on]) / np.where(near, 1.0, drop - crest_drop[on]))
        crest_s[on] = np.where(near, s, crest_s[on] + t * (s - crest_s[on]))
        crest_drop[on] = np.where(near, drop, tol)
        beyond[on] = ~near & (beyond[on] | (
            (drop > bank * float(d.edge_probe_m))
            & (drop - tol > bank * (s - crest_s[on]))))
    if not beyond.any():
        return Polygon()
    h = g / 2.0
    X, Y, foot, ux, uy, cs = (a[beyond] for a in (X, Y, foot, ux, uy, crest_s))
    rays = shapely.linestrings(np.stack([
        np.stack([foot[:, 0] + ux * cs, foot[:, 1] + uy * cs], axis=1),
        np.stack([X, Y], axis=1)], axis=1))
    return unary_union([*shapely.buffer(rays, h, cap_style="flat"),
                        *shapely.box(X - h, Y - h, X + h, Y + h)])


def _road_barriers(part: Polygon, seed, crest, roads, law) -> tuple[list, list, int]:
    """Rule 2: the OUTER-EDGE barrier of every road that RUNS ALONG the
    crest — its line within ``edge_road_snap_m`` of the crest found in
    rule 1 over at least ``edge_road_run_m``.

    Two geometries per qualifying run: the BARRIER (a ring one grid thick
    at the road's outer edge — ``road_profile.lane_width_m``, the ribbon's
    own half-width, plus the ``groundside_cutback_m`` every road already
    receives) and the RELIEF (the crest within ``edge_road_snap_m`` of the
    run on the pavement's side, which the road REPLACES: "without a road the
    crest of (1) is the edge", so with one the road is; what falls away past
    the road stays beyond the edge)."""
    d = law.tables.emit.design
    if crest.is_empty or not roads:
        return [], [], 0
    g = float(d.edge_grid_m)
    snap = float(d.edge_road_snap_m)
    run_min = float(d.edge_road_run_m)
    # a road is a centreline (the core lane width) or ``(centreline,
    # half-width)`` from :func:`road_edges` (its mapped width)
    default = road_half_width_m(law)
    out: list = []
    relief: list = []
    n_runs = 0
    # #2206: the part's buffer is built once per distance (not once per
    # road), and a road whose box misses the buffer's box is skipped --
    # its intersection is empty, as the loop read it
    bufs: dict[float, tuple] = {}
    for road in roads:
        road, half = road if isinstance(road, tuple) else (road, default)
        got = bufs.get(half + g)
        if got is None:
            buf = part.buffer(half + g, **_MITRE)
            got = bufs[half + g] = (buf, buf.bounds)
        rx0, ry0, rx1, ry1 = road.bounds
        bx0, by0, bx1, by1 = got[1]
        if rx0 > bx1 or rx1 < bx0 or ry0 > by1 or ry1 < by0:
            continue
        line = road.intersection(got[0])
        if line.is_empty:
            continue
        for piece in getattr(line, "geoms", [line]):
            if piece.geom_type != "LineString" or piece.length < run_min:
                continue
            n = max(2, int(piece.length / g) + 1)
            ss = np.linspace(0.0, piece.length, n)
            pts = [piece.interpolate(float(s)) for s in ss]
            near = [crest.distance(p) <= snap for p in pts]
            i = 0
            while i < len(near):
                if not near[i]:
                    i += 1
                    continue
                j = i
                while j + 1 < len(near) and near[j + 1]:
                    j += 1
                if ss[j] - ss[i] >= run_min:
                    sub = LineString([(p.x, p.y) for p in pts[i:j + 1]])
                    # ONE-SIDED: the barrier stands at the road's OUTER
                    # edge only — the side the pavement is not on — so the
                    # ground BETWEEN the pavement and the road is kept
                    mid = sub.interpolate(0.5, normalized=True)
                    ux, uy = _outward(np.array([mid.x]), np.array([mid.y]),
                                      seed)
                    probe = shapely.points(mid.x + float(ux[0]) * (half + g / 2.0),
                                           mid.y + float(uy[0]) * (half + g / 2.0))
                    far = None
                    for side in (half + g, -(half + g)):
                        slab = sub.buffer(side, single_sided=True)
                        if not slab.is_empty and slab.contains(probe):
                            far = slab
                            inner = sub.buffer(math.copysign(snap, -side), single_sided=True)
                            break
                    if far is None:
                        i = j + 1
                        continue
                    ring = far.difference(sub.buffer(half))
                    if not ring.is_empty:
                        out.append(ring)
                        relief.append(unary_union([inner, sub.buffer(half)]))
                        n_runs += 1
                i = j + 1
    return out, relief, n_runs


def _fill_pits(kept, part, roads, tol: float, rep: EdgeReport):
    """A crest the kept ground ENCLOSES is a PIT inside the region, never
    its edge (#2282): ``kept`` with what of ``part`` lies inside its own
    outer rings given back.  The terrain edge ends a region's EXTENT where
    the ground falls away from its pavement side (rule 3); a hollow the
    region surrounds separates nothing from it, and cutting it out left a
    raw-DEM valley inside the graded ground, the graded surface diving to
    its rim (EKVG 30's end area: a 525 m2 hole on the crest grid, its rim
    9.9 m under the fill beside it).  The region fills it at its own law;
    ``part``'s own holes (the cells it never claimed) and a governing
    road's barrier (rule 2) stay out, and a kept ground with no such pit is
    returned as it is."""
    polys = [p for p in getattr(kept, "geoms", [kept]) if p.geom_type == "Polygon"]
    if not any(p.interiors for p in polys):
        return kept
    shells = unary_union([Polygon(p.exterior) for p in polys])
    pits = shells.difference(kept).intersection(part)
    if roads:
        pits = pits.difference(unary_union(roads))
    pits = [q for q in shapely.get_parts(pits)
            if q.geom_type == "Polygon" and q.area > tol * q.length]
    if not pits:
        return kept
    rep.pits_filled += len(pits)
    rep.pit_fill_m2 += sum(q.area for q in pits)
    return unary_union([kept, *pits])


def clip_to_terrain_edge(geom, seed, dem, roads, law: Law,
                         report: EdgeReport | None = None,
                         not_crest=None, *, pavement, fall_m) -> EdgeClip:
    """One region geometry clipped by the terrain edge (module docstring).
    ``seed`` is the region's PAVEMENT SIDE (the pavement union for zone 1,
    its lip offset for zone 2): what the kept part must stay connected to,
    and the reference a road's outer side is read from.  ``pavement`` and
    ``fall_m`` are the strip's own surface (:func:`_crest_geometry`): the
    pavement it is graded from and the zone law's steepest fall by distance.

    ``not_crest`` (#1201): ground where no cell is a crest — a runway-end
    walled plate's footprint within ``edge_probe_m``: the probe there reads
    the plate's OWN step, which is a wall the plate carries (RULINGS
    2026-10-27t), never the safety area's physical edge.
    """
    rep = report if report is not None else EdgeReport()
    if dem is None or geom is None or geom.is_empty or seed is None or seed.is_empty:
        return EdgeClip(geom)
    tol = snap_margin_m(law)
    d = law.tables.emit.design
    g = float(d.edge_grid_m)
    kept_parts: list = []
    lines: list[LineString] = []
    kinds: set[str] = set()
    parts = [p for p in getattr(geom, "geoms", [geom]) if p.geom_type == "Polygon"]
    for part in parts:
        rep.regions += 1
        if part.is_empty or part.distance(seed) > max(tol, g):
            kept_parts.append(part)          # not this region's own ground
            continue
        crest = _crest_geometry(part, pavement, dem, law, fall_m)
        if not_crest is not None and not crest.is_empty:
            crest = crest.difference(not_crest)
        rings, relief, n_runs = _road_barriers(part, seed, crest, roads, law)
        if crest.is_empty and not rings:
            kept_parts.append(part)          # no edge: byte-identical
            continue
        rep.roads_governing += n_runs
        if relief:
            # the road REPLACES the crest it runs along (rule 2)
            crest = crest.difference(unary_union(relief))
        barrier = unary_union([crest, *rings]) if rings else crest
        if barrier.is_empty:
            kept_parts.append(part)
            continue
        remainder = part.difference(barrier)
        keep = [p for p in getattr(remainder, "geoms", [remainder])
                if p.geom_type == "Polygon" and not p.is_empty
                and p.distance(seed) <= max(tol, g)]
        kept = unary_union(keep) if keep else Polygon()
        if not kept.is_empty:
            # the identity snap's own opening: the edge carries no sliver
            kept = kept.buffer(-tol, **_MITRE).buffer(tol, **_MITRE)
            kept = kept.intersection(part)
            kept = kept if kept.geom_type in ("Polygon", "MultiPolygon") else Polygon()
            kept = _fill_pits(kept, part, rings, tol, rep)
        if kept.is_empty:
            rep.emptied += 1
            rep.area_cut_m2 += part.area
            continue
        # a cut is material by its OWN width, never against the whole
        # region's rim: a long strip loses one hillside (KMRY: 371 m2 of a
        # 21,044 m2 band, 8.6 m over its ground)
        lost = [q for q in shapely.get_parts(part.difference(kept))
                if q.geom_type == "Polygon" and q.area > tol * q.length]
        if not lost:                         # nothing material was trimmed
            kept_parts.append(part)
            continue
        cut = part.area - kept.area
        rep.area_cut_m2 += cut
        kind = "road" if n_runs else "crest"
        kinds.add(kind)
        rep.trimmed_road += int(kind == "road")
        rep.trimmed_crest += int(kind == "crest")
        # DENSIFYING THE TRIMMED BOUNDARY IS REFUTED (spec §34 (4) as
        # amended, RULINGS 2026-09-13ai; MEASURED by lane ``v2rampwalk``
        # round 2, one LEMD build, ledger 1498afa25daa).  The ruled remedy
        # was to space the trim's stations so no ring edge carries more
        # than ``visual_m`` of DEM change.  Built (``_densify_new_boundary``
        # below, kept for the record) it inserted 402 stations and turned
        # the ONE 8.50 m ``adjacent_ground_step`` row into 704
        # ``within_shape`` pairs on ``graded_strip|graded_strip`` at up to
        # 67.9 % — the base arm has ZERO.  CORRECTED by the arm that
        # DELETED it: 671 of those 704 stand WITHOUT the densifier, so the
        # cost is the TRIM's, not the densification's (+33); and the 8.49 m
        # row it was ruled to remove SURVIVED both arms unchanged, because
        # the edge carrying it lies on the region's ORIGINAL outer ring —
        # the trim only removed the material beside it — where the
        # densifier deliberately does not insert (those vertices are welded
        # to the neighbouring regions).  The reason is geometric: the
        # region's OWN outer ring runs ALONG the contour (it parallels the
        # pavement, which is why its 155 nodes over an 11.4 m DEM range
        # carry no row at all), while the ribbon trim's chord runs ACROSS
        # it — every station added to a cross-contour chord is another
        # priced pair on the same slope.  Densifying moves the reading, not
        # the surface.  A trim that follows the contour is the open
        # question; not this lane's to rule (the builder is DELETED, not
        # kept gated: the measurement above and git are its record).
        new = kept.boundary.difference(part.boundary.buffer(tol))
        for ln in getattr(new, "geoms", [new]):
            if ln.geom_type == "LineString" and ln.length > tol:
                lines.append(ln)
                rep.edge_length_m += ln.length
        kept_parts.append(kept)
    out = unary_union(kept_parts) if kept_parts else Polygon()
    kind = "road" if "road" in kinds else ("crest" if "crest" in kinds else "none")
    return EdgeClip(out, tuple(lines), kind)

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
  1. the part is rasterised at ``edge_grid_m``; a cell is CREST when the
     DEM's downhill slope read over ``edge_probe_m`` in the OUTWARD
     direction (away from the region's own pavement side) is steeper than
     ``bank_slope`` AND the drop over the probe exceeds ``edge_min_drop_m``;
  2. a ROAD whose line runs within ``edge_road_snap_m`` INSIDE that crest
     over at least ``edge_road_run_m`` governs: the barrier there is the
     road's OUTER EDGE (``road_profile.lane_width_m`` — the ribbon's own
     half-width — plus ``zones.adjacent_ground.groundside_cutback_m``,
     which every road already receives), so the region ends flush at it;
  3. what survives is the part connected to the pavement side without
     crossing a barrier, opened by the identity snap margin so the edge
     carries no sliver (04u).

THE BANK BESIDE A TAXIWAY (owner RULINGS 2026-12-23l): in a survey of 1 m
or better a gentler bank (about 1:4, falling or rising) that runs on along
the taxiway ends its graded strip where it starts, whatever the taxiway's
size letter says -- never short of the strip of the size the pavement's own
width shows (:func:`taxi_banks`, handed to the clip as ``bank``).

THE BANK DOWN (OR UP) TO A PUBLIC ROAD (owner RULINGS 2026-12-23b/23h, "a bank
where it fits, a wall where it doesn't"): a strip ran on level to the edge of a
mapped road, or near it, a drop of metres and no ground left to slope on.
Where the ground at the road is a drop off the ground at the pavement, the
strip ends the skirt's run (``fall_skirt_slope``) short of the road, never
inside its lip (:func:`road_banks`); the survey's own bank, or the skirt
(``emit/fall_skirt``), takes the rest.  With no room for the steepest fill, or
where a wall lines the road (``planar/road_wall_witness``), it stays as it is.

A part with no crest cell, no bank and no governing road is returned UNCHANGED —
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

from ..airport.lidar_breaks import profiles
from ..airport.road_ways import ribbon_half_width_m, road_ways
from ..classify.taxi_letter import section_cap_m, shown_letter
from ..law import Law
from ..law.tables import snap_margin_m, zone_edge_offset_m
from ..airport.dem import dem_z_many

__all__ = ["EdgeClip", "EdgeReport", "road_lines", "road_edges", "road_ways", "road_half_width_m",
           "TaxiBank", "taxi_banks", "road_banks", "clip_to_terrain_edge"]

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
    #: the pieces of a taxiway's strip past a road, lot or building, given back
    #: to the survey (``zones._on_the_pavements_side``), and their area
    past_road: int = 0
    past_road_m2: float = 0.0
    #: the banks that ended a taxiway's strip (:func:`taxi_banks`,
    #: :func:`road_banks`)
    banks: list["TaxiBank"] = _dc.field(default_factory=list)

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
                   f"(#2282), {self.pit_fill_m2:,.0f} m²")
                + ("" if self.past_road == 0 else
                   f"; {self.past_road} piece(s) of a taxiway's strip past a road, lot or "
                   f"building left to the survey (RULINGS 2026-12-23k), "
                   f"{self.past_road_m2:,.0f} m²")
                + ("" if not self.banks else
                   f"; {len(self.banks)} bank(s) ended "
                   f"{sum(b.length_m for b in self.banks):,.0f} m of taxiway strip "
                   f"(RULINGS 2026-12-23l), {sum(b.to_road for b in self.banks)} of them "
                   "to a road (23b)"))


@_dc.dataclass(frozen=True)
class TaxiBank:
    """One continuous bank that ends a taxiway's graded strip."""

    ground: object                    #: Polygon | MultiPolygon the strip gives up
    xy: tuple[float, float]           #: the middle of the bank's start line
    length_m: float                   #: along the pavement edge
    letter: str | None                #: the taxiway's size letter
    shown: str                        #: the size its pavement width shows
    start_m: float                    #: where the bank starts, past the edge (median)
    end_m: float                      #: where the strip ends now, past the edge (median)
    reach_m: float                    #: where the letter ended it
    rising: bool
    to_road: bool = False             #: it runs to a road (:func:`road_banks`)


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


def _outward(px: np.ndarray, py: np.ndarray, seed) -> tuple[np.ndarray, np.ndarray]:
    """The unit vector from each point AWAY from the nearest point of the
    region's pavement side (zero where the point is on it)."""
    ab = _segment_ends(seed)
    if not len(ab):
        return np.zeros(len(px)), np.zeros(len(px))
    tree = STRtree(shapely.linestrings(ab))
    idx = np.asarray(tree.nearest(shapely.points(px, py)), dtype=int)
    a = ab[idx, 0, :]
    b = ab[idx, 1, :]
    d = b - a
    L2 = (d ** 2).sum(axis=1)
    p = np.stack([px, py], axis=1)
    t = np.where(L2 > 0.0, ((p - a) * d).sum(axis=1) / np.where(L2 > 0.0, L2, 1.0), 0.0)
    q = a + np.clip(t, 0.0, 1.0)[:, None] * d
    u = p - q
    n = np.hypot(u[:, 0], u[:, 1])
    ok = n > 1.0e-9
    ux = np.where(ok, u[:, 0] / np.where(ok, n, 1.0), 0.0)
    uy = np.where(ok, u[:, 1] / np.where(ok, n, 1.0), 0.0)
    return ux, uy


def _crest_geometry(part: Polygon, seed, dem, law) -> tuple[object, int]:
    """The CREST cells of one region part (rule 1), as one geometry."""
    d = law.tables.emit.design
    g = float(d.edge_grid_m)
    probe = float(d.edge_probe_m)
    minx, miny, maxx, maxy = part.bounds
    nx = max(1, int((maxx - minx) / g) + 1)
    ny = max(1, int((maxy - miny) / g) + 1)
    gx = minx + (np.arange(nx) + 0.5) * g
    gy = miny + (np.arange(ny) + 0.5) * g
    X, Y = np.meshgrid(gx, gy)
    X, Y = X.ravel(), Y.ravel()
    inside = shapely.intersects_xy(part, X, Y)
    if not inside.any():
        return Polygon(), 0
    X, Y = X[inside], Y[inside]
    ux, uy = _outward(X, Y, seed)
    z0 = dem_z_many(dem, X, Y)
    z1 = dem_z_many(dem, X + ux * probe, Y + uy * probe)
    drop = z0 - z1
    crest = (np.isfinite(drop) & (drop > float(d.edge_min_drop_m))
             & (drop > float(d.bank_slope) * probe))
    if not crest.any():
        return Polygon(), 0
    h = g / 2.0
    boxes = shapely.box(X[crest] - h, Y[crest] - h, X[crest] + h, Y[crest] + h)
    return unary_union(list(boxes)), int(crest.sum())


def _road_barriers(part: Polygon, seed, crest, roads, law) -> tuple[list, list, int]:
    """Rule 2: the OUTER-EDGE barrier of every road that RUNS ALONG the
    crest — its line within ``edge_road_snap_m`` of the crest found in
    rule 1 over at least ``edge_road_run_m``.

    Two geometries per qualifying run: the BARRIER (a ring one grid thick
    at the road's outer edge — ``road_profile.lane_width_m``, the ribbon's
    own half-width, plus the ``groundside_cutback_m`` every road already
    receives) and the RELIEF (the crest within ``edge_road_snap_m`` of the
    run, which the road REPLACES: "without a road the crest of (1) is the
    edge", so with one the road is)."""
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
                            break
                    if far is None:
                        i = j + 1
                        continue
                    ring = far.difference(sub.buffer(half))
                    if not ring.is_empty:
                        out.append(ring)
                        relief.append(sub.buffer(snap))
                        n_runs += 1
                i = j + 1
    return out, relief, n_runs


def _stations(pavement, step: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(xy, outward normal, ring index)`` every ``step`` metres along the
    pavement's rings (outward: the pavement is not on that side)."""
    xy, nrm, who = [], [], []
    rings = [r for p in shapely.get_parts(pavement) if p.geom_type == "Polygon"
             for q in (shapely.geometry.polygon.orient(p),) for r in (q.exterior, *q.interiors)]
    for k, ring in enumerate(rings):
        n = int(ring.length // step)
        if n < 1:
            continue
        s = (np.arange(n) + 0.5) * ring.length / n
        a = shapely.get_coordinates(shapely.line_interpolate_point(ring, np.maximum(s - 1.0, 0.0)))
        b = shapely.get_coordinates(shapely.line_interpolate_point(
            ring, np.minimum(s + 1.0, ring.length)))
        t = b - a
        L = np.hypot(t[:, 0], t[:, 1])
        ok = L > 1.0e-6
        t = t[ok] / L[ok, None]
        xy.append(shapely.get_coordinates(shapely.line_interpolate_point(ring, s))[ok])
        nrm.append(np.stack([t[:, 1], -t[:, 0]], axis=1))    # oriented: pavement on the left
        who.append(np.full(int(ok.sum()), k))
    if not xy:
        return np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0, dtype=int)
    return np.concatenate(xy), np.concatenate(nrm), np.concatenate(who)


def _bare_run(xy: np.ndarray, nrm: np.ndarray, far: float, paved: STRtree) -> np.ndarray:
    """How far each outward ray runs before it meets pavement (``far``: it
    meets none)."""
    rays = shapely.linestrings(np.stack([xy + 0.05 * nrm, xy + far * nrm], axis=1))
    out = np.full(len(xy), float(far))
    i, j = paved.query(rays, predicate="intersects")
    if len(i):
        cut = shapely.intersection(rays[i], paved.geometries[j])
        np.minimum.at(out, i, shapely.distance(shapely.points(xy[i]), cut))
    return out


def _bank_runs(start: np.ndarray, sign: np.ndarray, xy: np.ndarray, who: np.ndarray,
               step: float, run_m: float) -> list[tuple[int, int]]:
    """The station runs ``[i, j)`` one bank follows for ``run_m``: neighbour
    stations on one ring, the same way up or down, the start line moving no
    more than a step between them."""
    on = start >= 0.0
    same = (on[1:] & on[:-1] & (who[1:] == who[:-1]) & (sign[1:] == sign[:-1])
            & (np.abs(np.diff(start)) <= step)
            & (np.hypot(*np.diff(xy, axis=0).T) <= 2.0 * step))
    return [(int(r[0]), int(r[-1]) + 1)
            for r in np.split(np.arange(len(start)), np.flatnonzero(~same) + 1)
            if len(r) and on[r[0]] and len(r) * step >= run_m]


def taxi_banks(pavement, letter: str | None, paved: STRtree, survey, law: Law) -> list[TaxiBank]:
    """The banks that end the strip of the taxiways ``pavement`` of size
    ``letter`` (module docstring).  ``paved``: every pavement polygon of the
    field; ``survey``: the airport's own survey at its posting
    (``dem_production.survey``)."""
    d = law.tables.emit.design
    step, probe = float(d.edge_grid_m), float(d.edge_probe_m)
    reach = zone_edge_offset_m(law, "junction", None, letter)
    lip = float(law.tables.zones.adjacent_ground.lip_width_m)
    if survey is None or reach is None or reach <= lip:
        return []
    xy, nrm, who = _stations(pavement, step)
    if not len(xy):
        return []
    bare = _bare_run(xy, nrm, reach + probe, paved)
    keep = bare > lip
    xy, nrm, who, bare = xy[keep], nrm[keep], who[keep], bare[keep]
    offs = np.arange(0.0, math.ceil(reach) + probe + 1.0)
    z = profiles(survey, xy, nrm, offs, 0.0)
    n, lead, far = int(math.ceil(reach)), int(step), int(probe)
    near, past = z[:, lead:lead + n] - z[:, :n], z[:, far:far + n] - z[:, :n]
    with np.errstate(invalid="ignore"):
        hit = ((np.abs(near) >= float(d.edge_bank_slope) * step)
               & (np.abs(past) >= float(d.edge_min_drop_m)) & (near * past > 0.0)
               & (offs[:n] + probe <= bare[:, None]))
    first = hit.argmax(axis=1)
    start = np.where(hit.any(axis=1), offs[first], -1.0)
    sign = np.sign(past[np.arange(len(first)), first])
    out: list[TaxiBank] = []
    edges = STRtree(shapely.linestrings(_segment_ends(pavement)))
    for i, j in _bank_runs(start, sign, xy, who, step, float(d.edge_bank_run_m)):
        p, q = xy[i:j], nrm[i:j]
        rim = LineString(p - 0.05 * q)
        shown = shown_letter(law, rim, unary_union(paved.geometries[paved.query(
            rim, "dwithin", distance=section_cap_m(law))]))
        floor = None if shown is None else zone_edge_offset_m(law, "junction", None, shown)
        if floor is None or floor >= reach:
            continue
        out += _ended(pavement, edges, xy, nrm, start, (i, j), floor, reach, law, letter=letter,
                      shown=shown, rising=bool(sign[i] > 0))
    return out


def road_banks(pavement, letter: str | None, paved: STRtree, cuts, dem, witness,
               law: Law) -> list[TaxiBank]:
    """The banks to the roads in or near the strip of the taxiways
    ``pavement`` of size ``letter`` (module docstring).  ``cuts``: the ground
    each road keeps (``planar/road_yield.road_cut_pieces``);
    ``witness``: gives the walls that line a road (``road_wall_witness``)."""
    ag, d = law.tables.zones.adjacent_ground, law.tables.emit.design
    step, lip = float(d.edge_grid_m), float(ag.lip_width_m)
    reach = zone_edge_offset_m(law, "junction", None, letter)
    if dem is None or not cuts or reach is None or reach <= lip:
        return []
    xy, nrm, who = _stations(pavement, step)
    if not len(xy):
        return []
    far = reach + float(ag.fall_skirt_max_run_m)
    run = _bare_run(xy, nrm, far, STRtree(cuts))
    keep = (run > lip) & (run < far) & (run <= _bare_run(xy, nrm, far, paved))
    at = xy + run[:, None] * nrm
    rise = dem_z_many(dem, *at.T) - dem_z_many(dem, *xy.T)
    keep &= ((np.abs(rise) >= float(d.edge_min_drop_m))
             & (np.abs(rise) <= float(ag.old_dem_fill_slope) * (run - lip)))
    start = np.where(keep, np.maximum(run - np.abs(rise) / float(ag.fall_skirt_slope), lip), -1.0)
    short = np.flatnonzero(keep & (start < reach))
    if len(short):
        lines = witness().lines
        # (the cut's edge stands off the road: on to the road's own axis side)
        for k in short:
            if lines(shapely.Point(at[k] + step * nrm[k]), shapely.Point(xy[k])):
                start[k] = -1.0
    out: list[TaxiBank] = []
    edges = STRtree(shapely.linestrings(_segment_ends(pavement)))
    for i, j in _bank_runs(start, np.sign(rise), xy, who, step, float(d.edge_bank_run_m)):
        out += _ended(pavement, edges, xy, nrm, start, (i, j), lip, reach, law, letter=letter,
                      shown=letter or "", rising=bool(rise[i] > 0.0), to_road=True)
    return out


def _ended(pavement, edges: STRtree, xy: np.ndarray, nrm: np.ndarray, start: np.ndarray,
           run: tuple[int, int], floor: float, reach: float, law: Law, **what) -> list[TaxiBank]:
    """The bank of the stations ``run``, starting ``start`` past the pavement
    edge and never inside ``floor``; none where it takes no ground."""
    d = law.tables.emit.design
    i, j = run
    p, q = xy[i:j], nrm[i:j]
    ground = _beyond(p, q, np.maximum(start[i:j], floor - 1.0), reach + 1.0, edges)
    if ground is None or ground.is_empty:
        return []
    body = pavement.intersection(shapely.box(*ground.bounds).buffer(reach, **_MITRE))
    ground = ground.simplify(float(d.edge_bank_pixel_m)).difference(
        body.buffer(floor, **_MITRE))
    if ground.is_empty or ground.area <= 0.0:
        return []
    m = (i + j) // 2
    return [TaxiBank(ground, tuple(xy[m] + start[m] * nrm[m]), (j - i) * float(d.edge_grid_m),
                     start_m=float(np.median(start[i:j])),
                     end_m=float(np.median(np.maximum(start[i:j], floor))),
                     reach_m=float(reach), **what)]


def _beyond(xy: np.ndarray, nrm: np.ndarray, s: np.ndarray, far: float, edges: STRtree):
    """The ground from ``s`` out to ``far`` past the stations' pavement edge,
    each ray only as long as that edge is the nearest one."""
    offs = np.arange(0.0, far + 1.0)
    pts = shapely.points(xy[:, None, :] + offs[None, :, None] * nrm[:, None, :])
    (src, _e), dist = edges.query_nearest(pts.ravel(), return_distance=True, all_matches=False)
    d = np.zeros(pts.size)
    d[src] = dist
    own = np.logical_and.accumulate(d.reshape(pts.shape) >= offs - 0.5, axis=1)
    e = np.maximum(offs[own.sum(axis=1) - 1], s)
    a, b = xy + s[:, None] * nrm, xy + e[:, None] * nrm
    quads = [shapely.MultiPoint([a[k], a[k + 1], b[k + 1], b[k]]).convex_hull
             for k in range(len(xy) - 1)]
    return unary_union([g for g in quads if g.geom_type == "Polygon"])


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
                         not_crest=None, bank=None) -> EdgeClip:
    """One region geometry clipped by the terrain edge (module docstring).
    ``seed`` is the region's PAVEMENT SIDE (the pavement union for zone 1,
    its lip offset for zone 2): what the kept part must stay connected to,
    and the reference the outward direction is measured from.

    ``not_crest`` (#1201): ground where no cell is a crest — a runway-end
    walled plate's footprint within ``edge_probe_m``: the probe there reads
    the plate's OWN step, which is a wall the plate carries (RULINGS
    2026-10-27t), never the safety area's physical edge.

    ``bank``: the ground behind the surveyed banks (:func:`taxi_banks`).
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
        crest, _cells = _crest_geometry(part, seed, dem, law)
        if not_crest is not None and not crest.is_empty:
            crest = crest.difference(not_crest)
        rings, relief, n_runs = _road_barriers(part, seed, crest, roads, law)
        behind = [bank] if bank is not None and bank.intersects(part) else []
        if crest.is_empty and not rings and not behind:
            kept_parts.append(part)          # no edge: byte-identical
            continue
        rep.roads_governing += n_runs
        if relief:
            # the road REPLACES the crest it runs along (rule 2)
            crest = crest.difference(unary_union(relief))
        barrier = unary_union([crest, *rings, *behind]) if rings or behind else crest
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
            kept = _fill_pits(kept, part, rings + behind, tol, rep)
        if kept.is_empty:
            rep.emptied += 1
            rep.area_cut_m2 += part.area
            continue
        cut = part.area - kept.area
        if cut <= tol * part.length:         # nothing material was trimmed
            kept_parts.append(part)
            continue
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

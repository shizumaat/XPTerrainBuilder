"""THE FALL-AWAY SKIRT: an edge standing over the real ground slopes down to
it (owner RULINGS 2026-12-11b, #2434, the runway zone; 2026-12-23i, every
taxiway, apron and road edge; both amend 2026-10-15g (B) "straight to DEM").

Where the patch's edge stands above the ground, the ground falls away from
it at the embankment slope ``zones.adjacent_ground.fall_skirt_slope`` (1:4,
the gentle end of the owner's 1:3-1:4; gentler than the ``emit.design.
bank_slope`` cliff line, so the census never reads it as a step) down to the
DEM instead of stepping straight onto it.

THE LAST PASS over the locked surface -- no solver row (15g (B) refuted the
15c (3) bank rows): it reads the solved surface and adds faces beyond it; it
moves no solved vertex and no pavement.

* THE CREST is every OPEN edge (no other face shares it) of a face of the
  runway or taxi zones, the taxiway family, the apron or a road
  (:func:`_is_crest_face`), outer ring and holes alike.  Not a crest: an edge
  on a cut's RIM (its wall stands there), and a TERRAIN EDGE (RULINGS
  2026-09-10b/10c, ``planar/terrain_edge``), where the zone ended at the
  natural crest and the DEM's own slope is the bank.  Pads, buildings and
  parking lots keep 15g (B): the owner's yes names none of them.
* The crest is read at its ends and every grid step (``emit.design.
  edge_grid_m``) between.  A station standing more than ``zones.
  adjacent_ground.fall_skirt_min_drop_m`` (the 0.5 m ground visibility bar,
  09-12y) over the DEM gets a TOE: the first point outward (at an end along
  the miter of the open edges' normals, between them turning evenly) where
  the line falling at the bank slope meets the DEM, within
  ``fall_skirt_max_run_m``.  The toes stand ON the DEM, so the patch meets
  the mesh all along.  ONLY FALLING: a station at or below the ground has
  none, and an edge with a station whose line never meets it (ground falling
  faster than the bank -- an escarpment, 15g (C)) keeps 15g (B): straight to
  the DEM.
* A REAL DROP KEEPS ITS DROP: where the ground a grid step behind the crest
  is at the crest's level (within the bar) and falls from there faster than
  the skirt would, read out to ``edge_probe_m``, the wall or bank is the
  ground's own, not the patch's -- an edge with such a station keeps it.
* Each open edge with a toe becomes one skirt face (its two ends, then its
  toes back; no vertex is put into the edge itself), ref
  :data:`SKIRT_PREFIX`, role ``graded_strip``, its parent's side.
* ONLY BEYOND THE ZONE THE LAW NAMES: a skirt face never enters any
  runway's NOMINAL zone (:func:`_nominal_zones`): where a zone was trimmed
  short of it, the ground there is the zone law's, not the skirt's.
* NEVER OVER PAVEMENT, ANOTHER FACE, A ROAD, A RAIL, A WALL, A BUILDING, A
  CUT OR WATER (:func:`_keep_outs`), each grown by ``groundside_cutback_m``:
  a skirt face that would is not drawn, that stretch keeps 15g (B), and the
  road / wall keeps its own grade (RULINGS 2026-10-03c "the wall is the
  step", 19i).  Nor into a tile line's seam band, which is the DEM's own in
  both tiles (``emit/osm_adapter.render_tile_pieces``).  Where two skirts
  would cross -- two edges facing over a low gap -- the smaller is drawn and
  the other is not.

No airport is named (RULINGS 2026-10-05e)."""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t

import numpy as np

from ..airport.dem import dem_z_many
from ..law import Law
from ..model.planar import ROAD_ROLES, RUNWAY_FAMILY
from ..model.road_yield import is_band_zone_ref
from .graded import RIM_KIND, z_decimals
from .osm_adapter import _in_seam_band
from .surface import GradedSurface, SurfaceFace, SurfaceVertex

__all__ = ["SKIRT_PREFIX", "SkirtReport", "with_fall_skirt"]

#: the ref prefix of a skirt face (``graded_strip`` role)
SKIRT_PREFIX = "fall_skirt:"
#: the margin a skirt face is shrunk by before the keep-out test, so the
#: crest edge it shares with its own face never reads as an overlap
_TOUCH_M = 0.05
#: bisection steps refining a toe between two march stations
_BISECT = 10


@_dc.dataclass
class SkirtReport:
    """What the pass did: the faces and toe vertices drawn, the metres of
    crest sloped, the metres left standing by reason, the highest crest."""

    faces: int = 0
    toes: int = 0
    drawn_m: float = 0.0
    left_m: dict[str, float] = _dc.field(default_factory=dict)
    max_drop_m: float = 0.0

    def leave(self, why: str, length: float) -> None:
        self.left_m[why] = self.left_m.get(why, 0.0) + length

    def line(self, icao: str) -> str:
        why = ", ".join(f"{k} {m:.0f}" for k, m in sorted(self.left_m.items())) or "none"
        return (f"[{icao}] fall skirt (#2434, 2026-12-23i): {self.faces} faces, {self.toes} toes "
                f"along {self.drawn_m:.0f} m of edge; metres left standing: {why}; highest crest "
                f"{self.max_drop_m:.2f} m")


def _is_crest_face(f: SurfaceFace, law: Law) -> bool:
    """A face whose open edge falls away (module docstring, THE CREST)."""
    return (is_band_zone_ref(f.ref) or f.role == "apron" or f.role in ROAD_ROLES
            or f.role in law.tables.precedence.taxi_family.members)


def _rings(f: SurfaceFace) -> _t.Iterator[tuple[tuple[int, int], ...]]:
    """The face's rings, outer first, each as its closed edges."""
    for ring in (f.ring, *f.holes):
        yield tuple(zip(ring, (*ring[1:], ring[0]), strict=True))


def _open_edges(surface: GradedSurface, xy_of, law: Law) -> dict[tuple[int, int], int]:
    """``{(a, b): face index}`` of every crest edge (module docstring), the
    open ground on the RIGHT of ``a -> b``."""
    count: dict[tuple[int, int], int] = {}
    for f in surface.faces:
        for ring in _rings(f):
            for a, b in ring:
                count[(min(a, b), max(a, b))] = count.get((min(a, b), max(a, b)), 0) + 1
    for line in surface.breaklines:
        if line.kind == RIM_KIND:
            for a, b in zip(line.vertices, line.vertices[1:]):
                count[(min(a, b), max(a, b))] = 0
    out: dict[tuple[int, int], int] = {}
    for fi, f in enumerate(surface.faces):
        if not _is_crest_face(f, law):
            continue
        for k, ring in enumerate(_rings(f)):
            turn = sum(xy_of[a][0] * xy_of[b][1] - xy_of[b][0] * xy_of[a][1] for a, b in ring)
            for a, b in ring:
                if a != b and count[(min(a, b), max(a, b))] == 1:
                    out[(a, b) if (turn > 0.0) == (k == 0) else (b, a)] = fi
    return out


def _outward(edges, xy_of) -> dict[int, tuple[float, float]]:
    """Each crest vertex's outward direction: the miter of its open edges'
    outward normals, scaled so the run perpendicular to each edge is the
    unit (miter limit 2).  A vertex where two chains touch has none."""
    normals: dict[int, list[tuple[float, float]]] = {}
    for a, b in edges:
        (xa, ya), (xb, yb) = xy_of[a], xy_of[b]
        L = math.hypot(xb - xa, yb - ya)
        if L <= 0.0:
            continue
        for v in (a, b):
            normals.setdefault(v, []).append(((yb - ya) / L, -(xb - xa) / L))
    out = {}
    for v, ns in normals.items():
        sx, sy = sum(n[0] for n in ns), sum(n[1] for n in ns)
        m = math.hypot(sx, sy)
        if m <= 1e-9 or len(ns) > 2:
            continue
        ux, uy = sx / m, sy / m
        scale = 1.0 / max(min(ux * n[0] + uy * n[1] for n in ns), 0.5)
        out[v] = (ux * scale, uy * scale)
    return out


def _toe_runs(z0, xy, d, dem, slope: float, max_run: float, step: float) -> np.ndarray:
    """Per crest vertex the run ``t`` where ``z0 - slope * t`` first meets
    the DEM along ``xy + d * t``; NaN when it does not within ``max_run``."""
    def above(t):
        p = xy + d * t[:, None]
        g = dem_z_many(dem, p[:, 0], p[:, 1])
        return np.isfinite(g) & (z0 - slope * t > g)
    lo, hi = np.zeros(len(z0)), np.full(len(z0), np.nan)
    for t in np.append(np.arange(step, max_run, step), max_run):
        met = np.isnan(hi) & ~above(np.full(len(z0), t))
        hi[met] = t
        lo[np.isnan(hi)] = t
    for _ in range(_BISECT):
        mid = 0.5 * (lo + hi)
        up = above(np.where(np.isnan(mid), 0.0, mid))
        lo, hi = np.where(up, mid, lo), np.where(up, hi, mid)
    return hi


def _nominal_zones(surface: GradedSurface, xy_of, airport, law: Law) -> list:
    """Each runway's NOMINAL zone (module docstring) as the strip tie reads
    it (``verify/strips.runway_edge_tie``): every runway-family face grown
    by its class's zone-edge offset — a crossing piece under its first
    ref's runway — and each runway's full RSA beyond its ends; all shrunk
    by the identity spacing, so the crest the zone shares reads apart."""
    from shapely.geometry import LineString, Polygon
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


def _keep_outs(surface: GradedSurface, xy_of, airport, law: Law) -> list[tuple]:
    """``(geometry, stand-off, what, the surface vertices it stands on)`` of
    everything a skirt face keeps clear of (module docstring)."""
    from shapely.geometry import LineString, Polygon
    from ..model.road_clearance import ribbon_half_width_m
    cut = float(law.tables.zones.adjacent_ground.groundside_cutback_m)
    out: list[tuple] = []
    for f in surface.faces:
        if len(f.ring) < 3:
            continue
        p = Polygon([xy_of[v] for v in f.ring],
                    [[xy_of[v] for v in h] for h in f.holes if len(h) >= 3])
        out.append((p if p.is_valid else p.buffer(0), cut, "another face",
                    frozenset(f.ring).union(*f.holes)))
    for line in surface.breaklines:
        if line.kind == RIM_KIND:
            out.append((LineString([xy_of[v] for v in line.vertices]), cut, "cut",
                        frozenset(line.vertices)))
    for w in getattr(airport, "osm_ways", ()) or ():
        tags = w.tags or {}
        if (tags.get("highway") or tags.get("railway")) and len(w.points) >= 2:
            out.append((LineString([p[:2] for p in w.points]),
                        ribbon_half_width_m(tags, law) + cut, "road or rail", None))
    for wall in getattr(airport, "retaining_walls", ()) or ():
        out.append((getattr(wall, "footprint", None), cut, "wall", None))
    for b in getattr(airport, "buildings", ()) or ():
        if len(b.outer) >= 3:
            out.append((Polygon(b.outer), cut, "building", None))
    out.extend((g, 0.0, "runway zone", None) for g in _nominal_zones(surface, xy_of, airport, law))
    return [k for k in out if k[0] is not None and not k[0].is_empty]


def _in_the_way(probes: list, ends: list[tuple[int, int]], faces: list[SurfaceFace], xy_of,
                keep: list[tuple]) -> list[str | None]:
    """What each skirt face (shrunk: ``probes``) may not enter, or ``None``.
    The stand-off is dropped where the crest itself is inside it: against a
    face or a rim it shares a vertex with, and against a road face's own
    mapped line -- there only the thing itself is kept clear of."""
    import shapely
    from shapely.geometry import LineString
    tree = shapely.STRtree([k[0] for k in keep])
    out: list[str | None] = [None] * len(probes)
    grown = np.array([max(k[1] for k in keep)] * len(probes))
    for i, j in zip(*tree.query(probes, predicate="dwithin", distance=grown), strict=True):
        geom, off, what, on = keep[j]
        if out[i] is not None or probes[i].distance(geom) >= off > 0.0:
            continue
        a, b = ends[i]
        own = (a in on or b in on) if on is not None else (
            what == "road or rail" and faces[i].role in ROAD_ROLES
            and LineString([xy_of[a], xy_of[b]]).distance(geom) < off)
        if (own or off == 0.0) and not probes[i].intersects(geom):
            continue
        out[i] = what
    return out


def _stations(edges, xy_of, z_of, step: float) -> tuple[list, np.ndarray, np.ndarray, np.ndarray]:
    """Per crest edge the slice of its stations, and every station's place,
    outward direction and height: the edge's two ends and each ``step``
    between them, all three straight from end to end (the direction's part
    across the edge stays the unit)."""
    out_of = _outward(edges, xy_of)
    cuts, rows = [], []
    at = 0
    for a, b in edges:
        (xa, ya), (xb, yb) = xy_of[a], xy_of[b]
        L = math.hypot(xb - xa, yb - ya)
        own = ((yb - ya) / L, -(xb - xa) / L) if L > 0.0 else (0.0, 0.0)
        n = max(1, math.ceil(L / step))
        w = np.linspace(0.0, 1.0, n + 1)[:, None]
        ends = [np.array([*xy_of[v], *out_of.get(v, own), z_of[v]]) for v in (a, b)]
        rows.append(ends[0] * (1.0 - w) + ends[1] * w)
        cuts.append(slice(at, at + n + 1))
        at += n + 1
    r = np.concatenate(rows)
    return cuts, r[:, :2], r[:, 2:4], r[:, 4]


def _toes(surface, edges, xy_of, dem, law: Law, rep: SkirtReport) -> dict:
    """``{crest edge: a toe xy or None per station}`` of every edge that
    falls away (module docstring)."""
    if not edges:
        return {}
    ag = law.tables.zones.adjacent_ground
    bar, slope = float(ag.fall_skirt_min_drop_m), float(ag.fall_skirt_slope)
    step, probe = float(law.tables.emit.design.edge_grid_m), float(law.tables.emit.design.edge_probe_m)
    cuts, xy, d, z0 = _stations(edges, xy_of, {v.id: v.z for v in surface.vertices}, step)
    behind = dem_z_many(dem, *(xy - d * step).T)
    h = np.nan_to_num(z0 - dem_z_many(dem, *xy.T))
    beyond = np.min([dem_z_many(dem, *(xy + d * t).T) + slope * (t + step)
                     for t in np.arange(step, probe + step, step)], axis=0)
    over = h > bar
    real = over & (z0 - behind <= bar) & (beyond < behind)
    runs = np.full(len(z0), np.nan)
    if over.any():
        rep.max_drop_m = float(h[over].max())
        runs[over] = _toe_runs(z0[over], xy[over], d[over], dem, slope,
                               float(ag.fall_skirt_max_run_m), step)
    toes = xy + d * runs[:, None]
    out = {}
    for (a, b), c in zip(edges, cuts, strict=True):
        why = ("a real drop" if real[c].any() else
               "no toe on the ground" if (over[c] & np.isnan(runs[c])).any() else None)
        if why is not None:
            rep.leave(why, math.dist(xy_of[a], xy_of[b]))
        elif over[c].any():
            out[(a, b)] = [None if math.isnan(x) else (float(x), float(y)) for x, y in toes[c]]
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


def _drawn(cand: list, surface: GradedSurface, xy_of, airport, law: Law,
           rep: SkirtReport) -> list:
    """The candidates ``(edge, face index, toes, polygon)`` that stand clear
    of every keep-out and of each other, in edge order."""
    import shapely
    probes = [c[3].buffer(-_TOUCH_M) for c in cand]
    why = _in_the_way(probes, [c[0] for c in cand], [surface.faces[c[1]] for c in cand], xy_of,
                      _keep_outs(surface, xy_of, airport, law))
    water, to_ll = getattr(airport.dem, "is_water", None), airport.frame.transformers()[1]
    seam = float(law.tables.emit.seam.half_width_m)
    for i, (_e, _fi, toes, poly) in enumerate(cand):
        c = to_ll(*poly.centroid.coords[0])
        lls = [to_ll(*t) for t in toes if t]
        if not poly.is_valid or probes[i].is_empty:
            why[i] = "folded"
        elif why[i] is None and water is not None and any(water(*t) for t in toes if t):
            why[i] = "water"
        elif why[i] is None and any(_in_seam_band(t, seam) or [math.floor(v) for v in t]
                                    != [math.floor(v) for v in c] for t in lls):
            why[i] = "tile line"
    cross: dict[int, set[int]] = {}
    for i, j in zip(*shapely.STRtree(probes).query(probes, predicate="intersects"), strict=True):
        if i != j:
            cross.setdefault(int(i), set()).add(int(j))
    kept: set[int] = set()
    for i in sorted((i for i, w in enumerate(why) if w is None),
                    key=lambda i: (cand[i][3].area, cand[i][0])):
        if kept & cross.get(i, set()):
            why[i] = "another skirt"
        else:
            kept.add(i)
    for c, w in zip(cand, why, strict=True):
        m = math.dist(xy_of[c[0][0]], xy_of[c[0][1]])
        if w is None:
            rep.drawn_m += m
        else:
            rep.leave(w, m)
    return [cand[i] for i in sorted(kept)]


def with_fall_skirt(surface: GradedSurface, airport, law: Law,
                    report: SkirtReport | None = None,
                    terrain_edges: _t.Sequence = ()) -> GradedSurface:
    """The surface with the fall-away skirt drawn beyond its edges (module
    docstring); the same object where nothing is drawn.
    ``terrain_edges``: the map's terrain-edge lines (``emit/terrain_edge.
    edge_lines``), whose crest keeps the DEM's own bank."""
    from shapely.geometry import Polygon
    from ..law.tables import snap_margin_m
    rep = report if report is not None else SkirtReport()
    dem = getattr(airport, "dem", None)
    if dem is None:
        return surface
    to_xy, to_ll = airport.frame.transformers()
    xy_of = {v.id: tuple(to_xy(v.ll[1], v.ll[0])) for v in surface.vertices}
    edges = _off_terrain_edges(_open_edges(surface, xy_of, law), xy_of, tuple(terrain_edges),
                               snap_margin_m(law))
    toes_of = _toes(surface, edges, xy_of, dem, law, rep)
    cand = [((a, b), edges[(a, b)], toes, Polygon([xy_of[a], *filter(None, toes), xy_of[b]]))
            for (a, b), toes in sorted(toes_of.items())]
    drawn = _drawn(cand, surface, xy_of, airport, law, rep) if cand else []
    if not drawn:
        return surface
    dp, zdp = int(surface.identity_dp), z_decimals(law)
    next_v = max(v.id for v in surface.vertices) + 1
    next_f = max(f.id for f in surface.faces) + 1
    toe_id: dict = {}
    new_v: list[SurfaceVertex] = []
    new_f: list[SurfaceFace] = []
    for (a, b), fi, toes, _poly in drawn:
        ring = [a]
        for k, t in enumerate(toes):
            if t is None:
                continue
            key = {0: a, len(toes) - 1: b}.get(k, (a, b, k))      # an end's toe is its two edges'
            if key not in toe_id:
                lat, lon = to_ll(*t)
                toe_id[key] = next_v + len(new_v)
                new_v.append(SurfaceVertex(toe_id[key], (round(lat, dp), round(lon, dp)),
                                           round(float(dem.z(*t)), zdp)))
            ring.append(toe_id[key])
        parent = surface.faces[fi]
        new_f.append(SurfaceFace(next_f + len(new_f), "graded_strip",
                                 f"{SKIRT_PREFIX}{len(new_f)}", (*ring, b), (), parent.side,
                                 parent.code_number, parent.code_letter))
    rep.toes, rep.faces = len(new_v), len(new_f)
    return _dc.replace(surface, vertices=surface.vertices + tuple(new_v),
                       faces=surface.faces + tuple(new_f))

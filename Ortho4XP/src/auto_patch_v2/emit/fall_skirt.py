"""THE SKIRT: beside an edge standing off the real ground, the ground slopes
to it (owner RULINGS 2026-12-11b, #2434, the runway zone falls away;
2026-12-23i, every taxiway, apron and road edge falls away; 2026-12-23k, and
rises where it stands below; all amend 2026-10-15g (B) "straight to DEM").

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
* ONE PASS WITH A SIGN.  The crest is read at its ends and every grid step
  (``emit.design.edge_grid_m``) between.  A station more than ``zones.
  adjacent_ground.fall_skirt_min_drop_m`` (the 0.5 m ground visibility bar,
  09-12y) over the DEM falls, one as far under it rises (a runway zone's
  never: falling only) at ``fall_skirt_slope`` (1:4) to its TOE: the first
  point outward (at a corner along the miter of the two edges' normals,
  between turning evenly) where the line meets the DEM, within
  ``fall_skirt_max_run_m``.  The toe line stands ON the DEM all along.
* NO STEP LEFT FOR WANT OF ROOM (owner 2026-12-23T15:26Z).  An edge that
  finds no toe so is tried again: at the bank slope (``emit.design.
  bank_slope``, 1:3); then meeting the face, the skirt or the mapped road
  ahead, level to level, ``groundside_cutback_m`` short of it, first within
  the bank slope, then up to the steepest fill the law knows
  (``old_dem_fill_slope``, 1:1.5; steeper is a wall in all but name and is
  left the step it is); last each edge on its own,
  clear of what stands beside its stations.
* A REAL DROP KEEPS ITS FACE, either way: where the ground a grid step
  behind the crest is at the crest's level (within the bar) and leaves it
  from there faster than the skirt would, read out to ``edge_probe_m``, the
  wall or bank is the ground's own, not the patch's.
* A SLIT to a face beside the crest (the cut-back plus the weld) at its
  level needs no skirt; at another level it is a step between two faces,
  which no ground can ease: reported, not drawn.
* Each open edge with a toe becomes one skirt face (its two ends, then its
  toes back; no vertex is put into the edge itself), ref
  :data:`SKIRT_PREFIX`, role ``graded_strip``, its parent's side; edges
  joined at a tight inner bend share one (:func:`_chains`).
* ONLY BEYOND THE ZONE THE LAW NAMES: a skirt face never enters any
  runway's NOMINAL zone (:func:`_nominal_zones`): where a zone was trimmed
  short of it, the ground there is the zone law's, whose grades no bank holds.
* NEVER OVER PAVEMENT, ANOTHER FACE, A ROAD, A RAIL, A WALL, A BUILDING, A
  CUT OR WATER (:func:`_keep_outs`), each grown by ``groundside_cutback_m``:
  a skirt face that would is not drawn, that stretch keeps 15g (B), and the
  road / wall keeps its own grade (RULINGS 2026-10-03c "the wall is the
  step", 19i).  Nor into a tile line's seam band, which is the DEM's own in
  both tiles (``emit/osm_adapter.render_tile_pieces``), nor over another
  skirt: the smaller is drawn first and the other meets it.

No airport is named (RULINGS 2026-10-05e)."""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t

import numpy as np

from ..geom.trend import dem_many
from ..law import Law
from ..law.tables import airside_paved_roles, cliff_grade, snap_margin_m
from ..model.planar import ROAD_ROLES, RUNWAY_FAMILY, RUNWAY_ZONE_PREFIX, stood
from ..model.road_yield import is_band_zone_ref
from ..model.structures import AUTHORED_MARK, CHANNEL_FLOOR_ROLE, OBJECT_FLOOR_REF
from .graded import KERB_KIND, RIM_KIND, z_decimals
from .osm_adapter import _in_seam_band
from .ring_fold import ring_is_simple, written_at
from .surface import GradedSurface, SurfaceBreakline, SurfaceFace, SurfaceVertex

__all__ = ["SKIRT_PREFIX", "SkirtReport", "with_fall_skirt", "with_pad_kerbs"]

#: the ref prefix of a skirt face (``graded_strip`` role)
SKIRT_PREFIX = "fall_skirt:"
#: the margin a skirt face is shrunk by before the keep-out test, so the
#: crest edge it shares with its own face never reads as an overlap
_TOUCH_M = 0.05
#: how near a stand-off's own width a distance is measured, not looked up
_HAIR_M = 1e-6
#: bisection steps refining a toe between two march stations
_BISECT = 10
#: a station whose toe lies inside the skirt of an edge turning towards it
_OVER = "over-run"
#: the reason of an edge at a wall or bank of the ground's own, which no later try undoes
_REAL = "a real drop"
#: the reason of an edge along a slit to a face standing at another level
_SLIT = "a face beside it at another level"


@_dc.dataclass
class SkirtReport:
    """What the pass did: the faces and toe vertices drawn, the metres of
    crest sloped, the metres left standing by reason, the most an edge
    stood over and under the ground."""

    faces: int = 0
    toes: int = 0
    drawn_m: float = 0.0
    left_m: dict[str, float] = _dc.field(default_factory=dict)
    max_drop_m: float = 0.0
    max_rise_m: float = 0.0

    def line(self, icao: str) -> str:
        why = ", ".join(f"{k} {m:.0f}" for k, m in sorted(self.left_m.items())) or "none"
        return (f"[{icao}] skirt (#2434, 2026-12-23i/k): {self.faces} faces, {self.toes} toes "
                f"along {self.drawn_m:.0f} m of edge; metres left standing: {why}; at most "
                f"{self.max_drop_m:.2f} m over and {self.max_rise_m:.2f} m under the ground")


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


def _toe_runs(z0, up, xy, d, dem, slope: float, max_run: float, step: float) -> np.ndarray:
    """Per station the run ``t`` where the line from ``z0`` falling at
    ``slope`` (rising, where ``up``) first meets the DEM along ``xy + d *
    t``; NaN when it does not within ``max_run``."""
    sign = np.where(up, -1.0, 1.0)

    def short(t):
        p = xy + d * t[:, None]
        g = dem_many(dem, p[:, 0], p[:, 1])
        return np.isfinite(g) & (sign * (z0 - g) > slope * t)
    lo, hi = np.zeros(len(z0)), np.full(len(z0), np.nan)
    for t in np.append(np.arange(step, max_run, step), max_run):
        met = np.isnan(hi) & ~short(np.full(len(z0), t))
        hi[met] = t
        lo[np.isnan(hi)] = t
    for _ in range(_BISECT):
        mid = 0.5 * (lo + hi)
        off = short(np.where(np.isnan(mid), 0.0, mid))
        lo, hi = np.where(off, mid, lo), np.where(off, hi, mid)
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
    everything a skirt face keeps clear of (module docstring).  A cut's floor
    states none: its wall is welded after this pass, so a skirt stays clear
    of it even from a crest that touches it."""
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
                    frozenset() if f.role == CHANNEL_FLOOR_ROLE
                    else frozenset(f.ring).union(*f.holes)))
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
        out.append((wall.poly, cut, "wall", None))
    for b in getattr(airport, "buildings", ()) or ():
        if len(b.outer) >= 3:
            out.append((Polygon(b.outer), cut, "building", None))
    out.extend((g, 0.0, "runway zone", None) for g in _nominal_zones(surface, xy_of, airport, law))
    return [k for k in out if k[0] is not None and not k[0].is_empty]


def _in_the_way(probes: list, crests: list[tuple[int, ...]], own_road: list[bool], xy_of,
                keep: list[tuple]) -> list[str | None]:
    """What each skirt face (shrunk: ``probes``) may not enter, or ``None``.
    The stand-off is dropped where the crest itself is inside it: against a
    face or a rim it shares a vertex with, and against a road face's own
    mapped line -- there only the thing itself is kept clear of.

    A keep-out is indexed once and asked for each probe by it: a zone all round the
    airport was read whole for every one (made-up, 117,000 vertices: 51 s of 65)."""
    import shapely
    from shapely.geometry import LineString
    out: list[str | None] = [None] * len(probes)
    geoms, offs = np.array([k[0] for k in keep]), np.array([k[1] for k in keep], float)
    shapely.prepare(geoms)
    some = np.flatnonzero(~shapely.is_empty(probes))
    most = offs.max() * np.array([-1.0, -1.0, 1.0, 1.0])
    at, by = shapely.STRtree(geoms).query(
        shapely.box(*(shapely.bounds(probes)[some] + most).T))
    at = some[at]
    pair = geoms[by], np.array(probes)[at]
    # (the index may round a distance otherwise than ``distance`` does: that one
    # tells where the two could differ)
    near = shapely.dwithin(*pair, offs[by] + _HAIR_M) | (offs[by] == 0.0)
    inside, met = shapely.dwithin(*pair, offs[by] - _HAIR_M), shapely.intersects(*pair)
    for i, j, sure, meets in zip(at[near], by[near], inside[near], met[near], strict=True):
        geom, off, what, on = keep[j]
        if out[i] is not None or not sure and probes[i].distance(geom) >= off > 0.0:
            continue
        own = not on.isdisjoint(crests[i]) if on is not None else (
            what == "road or rail" and own_road[i]
            and LineString([xy_of[v] for v in crests[i]]).distance(geom) < off)
        if (own or off == 0.0) and not meets:
            continue
        out[i] = what
    return out


def _facing(xy, d, reach: float, rings: tuple[np.ndarray, np.ndarray],
            own_road=False) -> tuple[np.ndarray, np.ndarray]:
    """Per station the run to the first edge ahead within ``reach`` (inf
    where there is none) and its height there.  ``rings``: every edge's two
    ends (``n x 2 x 2``) and their heights (``n x 2``; NaN for a mapped
    road's margin, which lies on the ground and which a station of a road's
    own face, ``own_road``, looks past)."""
    import shapely
    ab, z = rings
    tree = shapely.STRtree(shapely.linestrings(ab))
    i, j = tree.query(shapely.linestrings(np.stack([xy, xy + d * reach], axis=1)),
                      predicate="intersects")
    seen = ~(np.broadcast_to(own_road, len(xy))[i] & np.isnan(z[j, 0]))
    i, j = i[seen], j[seen]
    e, w = ab[j, 1] - ab[j, 0], ab[j, 0] - xy[i]
    det = d[i, 0] * e[:, 1] - d[i, 1] * e[:, 0]
    det = np.where(np.abs(det) < 1e-9, np.nan, det)
    t = (w[:, 0] * e[:, 1] - w[:, 1] * e[:, 0]) / det
    u = np.clip((w[:, 0] * d[i, 1] - w[:, 1] * d[i, 0]) / det, 0.0, 1.0)
    run, level = np.full(len(xy), np.inf), np.full(len(xy), np.nan)
    for k in np.argsort(-np.nan_to_num(t, nan=-1.0)):
        if t[k] > _TOUCH_M:
            run[i[k]], level[i[k]] = t[k], z[j[k], 0] + u[k] * (z[j[k], 1] - z[j[k], 0])
    return run, level


def _stations(edges, bends, xy_of, z_of,
              step: float) -> tuple[list, np.ndarray, np.ndarray, np.ndarray]:
    """Per crest edge the slice of its stations, and every station's place,
    outward direction and height: the edge's two ends and each ``step``
    between them, all three straight from end to end (the direction's part
    across the edge stays the unit).  Only the edges of ``bends`` share a
    direction where they meet; the others' ends look straight out."""
    out_of = _outward(bends, xy_of)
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


def _overrun(toes, at, z0, xy, up, slope: float, reach: float, bar: float) -> np.ndarray:
    """The toes another station's line is still short of the ground at, by
    more than ``bar``: inside the skirt of an edge that turns towards them
    (``at``: the ground at each toe; a missing toe is NaN)."""
    import shapely
    ok = np.flatnonzero(~np.isnan(toes[:, 0]))
    out = np.zeros(len(toes), bool)
    if not len(ok):
        return out
    src = np.flatnonzero(~np.isnan(z0))
    i, j = shapely.STRtree(shapely.points(xy[src])).query(
        shapely.points(toes[ok]), predicate="dwithin", distance=reach)
    i, j = ok[i], src[j]
    short = np.where(up[j], at[i] - z0[j], z0[j] - at[i]) - slope * np.hypot(*(toes[i] - xy[j]).T)
    out[i[(up[i] == up[j]) & (short > bar)]] = True
    return out


def _toes(edges, faces, xy_of, z_of, dem, law: Law, rings, slope: float, meet: float,
          tight: bool,          left: dict, rep: SkirtReport) -> dict:
    """``{crest edge: a toe (x, y, z), None or _OVER per station}`` of every
    edge that slopes to the ground at ``slope`` or, no steeper than ``meet``,
    to the face or road ahead of it (module docstring); ``tight``: no
    station reaches further than the ones beside it can, and no edge waits
    for the one it meets at a corner.  ``left`` takes the
    reason of each other edge, ``None`` where it needs no skirt."""
    ag, em = law.tables.zones.adjacent_ground, law.tables.emit
    bar, max_run = float(ag.fall_skirt_min_drop_m), float(ag.fall_skirt_max_run_m)
    cut = float(ag.groundside_cutback_m)
    step, probe = float(em.design.edge_grid_m), float(em.design.edge_probe_m)
    cuts, xy, d, z0 = _stations(
        edges, () if tight else [e for e in edges if left.get(e) != _SLIT], xy_of, z_of, step)
    h = np.nan_to_num(z0 - dem_many(dem, *xy.T))
    up = h < 0.0
    sign = np.where(up, -1.0, 1.0)
    falls_only = np.concatenate([np.full(c.stop - c.start, _is_runway_zone(faces[fi]))
                                 for c, fi in zip(cuts, edges.values(), strict=True)])
    off = (np.abs(h) > bar) & ~(up & falls_only)
    rep.max_drop_m = max(rep.max_drop_m, float((h * off).max()))
    rep.max_rise_m = max(rep.max_rise_m, float((-h * off).max()))
    behind = dem_many(dem, *(xy - d * step).T)
    beyond = np.max([sign * (behind - dem_many(dem, *(xy + d * t).T))
                     - ag.fall_skirt_slope * (t + step)
                     for t in np.arange(step, probe + step, step)], axis=0)
    real = off & (sign * (z0 - behind) <= bar) & (beyond > 0.0)
    ahead, level = _facing(xy, d, max_run, rings, np.concatenate(
        [np.full(c.stop - c.start, faces[fi].role in ROAD_ROLES)
         for c, fi in zip(cuts, edges.values(), strict=True)]))
    beside = ahead <= cut + float(em.identity.weld_spacing_m) + snap_margin_m(law)
    off &= ~(beside & (np.abs(z0 - level) <= bar))
    runs = np.full(len(z0), np.nan)
    if off.any():
        runs[off] = _toe_runs(z0[off], up[off], xy[off], d[off], dem, slope, max_run, step)
    room = own = ahead - cut
    if tight:
        room = own.copy()
        for c in cuts:
            k = np.concatenate([[np.inf], own[c], [np.inf]])
            room[c] = np.minimum(np.minimum(k[:-2], k[1:-1]), k[2:])
    runs[~(runs <= room)] = np.nan
    toes = xy + d * runs[:, None]
    at = dem_many(dem, *np.where(np.isnan(toes), xy, toes).T)
    over = _overrun(toes, at, np.where(off, z0, np.nan), xy, up, slope, max_run, bar)
    toes[~off] = np.nan
    joins = np.flatnonzero(off & (np.isnan(runs) | over) & (room >= cut) & np.isfinite(room))
    p, to = xy[joins] + d[joins] * room[joins, None], level[joins]
    to = np.where(np.isnan(to), dem_many(dem, *p.T) if len(joins) else to,
                  z0[joins] + (to - z0[joins]) * (room[joins] / own[joins]))
    fits = np.abs(z0[joins] - to) / room[joins] <= meet
    joins, p, to = joins[fits], p[fits], to[fits]
    toes[joins], at[joins], over[joins] = p, to, False
    lost = off & np.isnan(toes[:, 0])
    slit = lost & beside
    lost &= ~beside
    out = {}
    for e, c in zip(edges, cuts, strict=True):
        left[e] = (_REAL if real[c].any() else
                   ("another face" if np.isfinite(level[c]).any() else "road or rail")
                   if (lost & np.isfinite(room))[c].any() else
                   "no toe on the ground" if lost[c].any() else
                   _SLIT if slit[c].any() and (off & ~slit)[c].sum() == 0
                   else None)
        if left[e] is None and off[c].any():
            left[e] = "another skirt"
            out[e] = [_OVER if v else (float(x), float(y), float(z)) if w else None
                      for x, y, z, v, w in zip(*toes[c].T, at[c], over[c], (off & ~slit)[c],
                                               strict=True)]
    return out


def _is_runway_zone(f: SurfaceFace) -> bool:
    return str(f.ref).startswith(RUNWAY_ZONE_PREFIX)


def _chains(toes_of: dict) -> list[list[tuple[int, int]]]:
    """The edges of each skirt face: one edge, or the run of edges joined at
    the vertices whose own toe is over-run (a tight inner bend), less the
    edges at its two ends that have no toe left."""
    after = {a: (a, b) for a, b in toes_of if toes_of[(a, b)][0] is _OVER}
    before = {b for a, b in toes_of if toes_of[(a, b)][-1] is _OVER}
    out = []
    seen: set = set()
    for e in sorted(toes_of, key=lambda e: (e[0] in after and e[0] in before, e)):
        chain = []
        while e is not None and e not in seen:
            seen.add(e)
            chain.append(e)
            e = after.get(e[1]) if toes_of[e][-1] is _OVER else None
        bare = [not any(isinstance(t, tuple) for t in toes_of[c]) for c in chain]
        while bare and bare[0]:
            bare.pop(0), chain.pop(0)
        while bare and bare[-1]:
            bare.pop(), chain.pop()
        if chain:
            out.append(chain)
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


def _hugged(toes: list, dem, step: float, bar: float) -> list:
    """The toe line with a ground point every ``step`` wherever it would
    leave the ground by more than ``bar`` between two toes that stand on it."""
    out = toes[:1]
    for (xa, ya, za), (xb, yb, zb) in zip(toes, toes[1:]):
        n = math.ceil(math.hypot(xb - xa, yb - ya) / step)
        if n > 1 and max(abs(za - dem.z(xa, ya)), abs(zb - dem.z(xb, yb))) <= bar:
            w = np.arange(1, n) / n
            x, y = xa + w * (xb - xa), ya + w * (yb - ya)
            g = dem_many(dem, x, y)
            if (np.abs(za + w * (zb - za) - g) > bar).any():
                out += [(float(p), float(q), float(h)) for p, q, h in zip(x, y, g, strict=True)]
        out.append((xb, yb, zb))
    return out


def _drawn(cand: list, surface: GradedSurface, edges, xy_of, airport, law: Law, keep: list[tuple],
           left: dict) -> list:
    """The candidates ``(edges, toes, polygon)`` that stand clear of every
    keep-out, of each other and, with each toe, of every solved vertex (two
    heights at one place), in edge order; ``left`` takes the others'
    reasons."""
    import shapely
    probes = [c[2].buffer(-_TOUCH_M) for c in cand]
    owner = [surface.faces[edges[c[0][0]]] for c in cand]
    ll_of = {v.id: v.ll for v in surface.vertices}
    why = _in_the_way(probes, [(c[0][0][0], *(b for _a, b in c[0])) for c in cand],
                      [f.role in ROAD_ROLES for f in owner], xy_of, keep)
    dem, to_ll = airport.dem, airport.frame.transformers()[1]
    solved = shapely.STRtree(shapely.points(np.array(list(xy_of.values()))))
    near = float(law.tables.emit.identity.min_distinct_spacing_m)
    water, seam = getattr(dem, "is_water", None), float(law.tables.emit.seam.half_width_m)
    for i, (_chain, toes, poly) in enumerate(cand):
        c = to_ll(*poly.centroid.coords[0])
        lls = [to_ll(*t[:2]) for t in toes]
        # (as written: MEASURED LOWS 47.8037347,13.0368598, the toe a vertex has from the
        # skirt beside it stood on this one's own edge, a hair inside in metres alone)
        ring = written_at([(b, a) for a, b in (
            *lls, *(ll_of[b] for _a, b in _chain[::-1]), ll_of[_chain[0][0]])], surface)
        if not poly.is_valid or probes[i].is_empty or not ring_is_simple(ring):
            why[i] = "folded"
        elif why[i] is None and len(solved.query(shapely.points([t[:2] for t in toes]),
                                                 predicate="dwithin", distance=near)[0]):
            why[i] = "another face"
        elif why[i] is None and water is not None and any(water(*t[:2]) for t in toes):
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
                    key=lambda i: (cand[i][2].area, cand[i][0])):
        if kept & cross.get(i, set()):
            why[i] = "another skirt"
        else:
            kept.add(i)
    for c, w in zip(cand, why, strict=True):
        left.update(dict.fromkeys(c[0], w))
    return [cand[i] for i in sorted(kept)]


def _candidates(toes_of: dict, toe_at: dict, xy_of, dem, law: Law) -> list:
    """``(edges, toes, polygon)`` of every skirt face the toes give; an end
    whose vertex has a toe already (``toe_at``) keeps that one."""
    from shapely.geometry import Polygon
    step = float(law.tables.emit.design.edge_grid_m)
    bar = float(law.tables.zones.adjacent_ground.fall_skirt_min_drop_m)
    out = []
    for chain in _chains(toes_of):
        toes: list = []
        for a, b in chain:
            own = toes_of[(a, b)]
            ends = {0: a, len(own) - 1: b}
            for k, t in enumerate(own):
                t = toe_at.get(ends.get(k), t)
                if isinstance(t, tuple) and (not toes or toes[-1] != t):
                    toes.append(t)
        if not toes:
            continue
        toes = _hugged(toes, dem, step, bar)
        crest = [chain[0][0], *(b for _a, b in chain)]
        out.append((chain, toes, Polygon([t[:2] for t in toes] + [xy_of[v] for v in crest[::-1]])))
    return out


def _edges_to_meet(surface: GradedSurface, xy_of, z_of, keep: list[tuple],
                   law: Law) -> tuple[list, list]:
    """The ends and heights of every edge a skirt may meet (:func:`_facing`):
    each face's, and each mapped road's margin (heights NaN: on the ground)."""
    import shapely
    cut = float(law.tables.zones.adjacent_ground.groundside_cutback_m)
    segs = [e for f in surface.faces for ring in _rings(f) for e in ring if e[0] != e[1]]
    ends = [[xy_of[v] for v in e] for e in segs]
    levels = [[z_of[v] for v in e] for e in segs]
    for road, off, what, _on in keep:
        margin = shapely.get_coordinates(road.buffer(off - cut)) if what == "road or rail" else ()
        ends += [[tuple(p), tuple(q)] for p, q in zip(margin, margin[1:])]
        levels += [[math.nan, math.nan]] * max(len(margin) - 1, 0)
    return ends, levels


def with_fall_skirt(surface: GradedSurface, airport, law: Law,
                    report: SkirtReport | None = None,
                    terrain_edges: _t.Sequence = ()) -> GradedSurface:
    """The surface with the skirt drawn beyond its edges (module docstring);
    the same object where nothing is drawn.  ``terrain_edges``: the map's
    terrain-edge lines (``emit/terrain_edge.edge_lines``), whose crest keeps
    the DEM's own bank."""
    rep = report if report is not None else SkirtReport()
    dem = getattr(airport, "dem", None)
    if dem is None:
        return surface
    to_xy, to_ll = airport.frame.transformers()
    xy_of = {v.id: tuple(to_xy(v.ll[1], v.ll[0])) for v in surface.vertices}
    z_of = {v.id: v.z for v in surface.vertices}
    edges = _off_terrain_edges(_open_edges(surface, xy_of, law), xy_of, tuple(terrain_edges),
                               snap_margin_m(law))
    keep = _keep_outs(surface, xy_of, airport, law)
    dp, zdp = int(surface.identity_dp), z_decimals(law)
    next_v = max(z_of, default=0) + 1
    next_f = max((f.id for f in surface.faces), default=0) + 1
    ends, levels = _edges_to_meet(surface, xy_of, z_of, keep, law)
    toe_at: dict[int, tuple] = {}
    ids: dict[tuple, int] = {}
    new_v: list[SurfaceVertex] = []
    new_f: list[SurfaceFace] = []
    left: dict = {}
    fall, bank = float(law.tables.zones.adjacent_ground.fall_skirt_slope), cliff_grade(law)
    steep = float(law.tables.zones.adjacent_ground.old_dem_fill_slope)
    for slope, meet, tight, shared in (
            (fall, 0.0, False, toe_at), (bank, 0.0, False, toe_at), (bank, bank, False, toe_at),
            *[(bank, steep, False, toe_at)] * 2, (bank, steep, True, toe_at),
            (bank, steep, True, {})):
        todo = {e: fi for e, fi in sorted(edges.items()) if left.get(e, "") not in (None, _REAL)}
        if not todo:
            break
        cand = _candidates(_toes(todo, surface.faces, xy_of, z_of, dem, law,
                                 (np.array(ends), np.array(levels)), slope, meet, tight, left, rep),
                           shared, xy_of, dem, law)
        for chain, toes, poly in _drawn(cand, surface, edges, xy_of, airport, law, keep,
                                        left) if cand else ():
            for t in toes:
                if t not in ids:
                    ids[t] = next_v + len(new_v)
                    lat, lon = to_ll(*t[:2])
                    new_v.append(SurfaceVertex(ids[t], (round(lat, dp), round(lon, dp)),
                                               round(t[2], zdp)))
            crest = (chain[0][0], *(b for _a, b in chain))
            for v, t in ((crest[0], toes[0]), (crest[-1], toes[-1])):
                toe_at.setdefault(v, t)
            parent = surface.faces[edges[chain[0]]]
            new_f.append(SurfaceFace(next_f + len(new_f), "graded_strip",
                                     f"{SKIRT_PREFIX}{len(new_f)}",
                                     (*(ids[t] for t in toes), *crest[::-1]), (), parent.side,
                                     parent.code_number, parent.code_letter))
            rep.drawn_m += sum(math.dist(xy_of[a], xy_of[b]) for a, b in chain)
            keep.append((poly, 0.0, "another skirt", None))
            ring = [*toes, *((*xy_of[v], z_of[v]) for v in crest[::-1])]
            for p, q in zip(ring, (*ring[1:], ring[0]), strict=True):
                ends.append([p[:2], q[:2]])
                levels.append([p[2], q[2]])
    for e, why in left.items():
        if why is not None:
            rep.left_m[why] = rep.left_m.get(why, 0.0) + math.dist(xy_of[e[0]], xy_of[e[1]])
    rep.toes, rep.faces = len(new_v), len(new_f)
    if not new_f:
        return surface
    return _dc.replace(surface, vertices=surface.vertices + tuple(new_v),
                       faces=surface.faces + tuple(new_f))


def with_pad_kerbs(surface: GradedSurface, planar, airport, law: Law,
                   out: _t.Callable[[str], None]) -> GradedSurface:
    """The surface with a KERB in every pad of ours (``Ground.added``) whose
    rim on aircraft pavement lies more than ``building_pad.native_hang_m``
    under the pad's level: a closed line one identity spacing inside its edge,
    at its level, so the ground is flat under the model and meets the pavement
    in that last strip.  The pad's points are all on its rim, the pavement's
    where they share one, and the mesh drew the ground from rim to rim
    (MEASURED KPHX 33.434102,-112.005702: the fire station 0.4 to 0.7 m over
    it).  No solved vertex moves; the author's own pads are left as they are."""
    import shapely
    ground = getattr(planar, "authored_ground", None)
    if ground is None or not ground.added:
        return surface
    ours = {f"{OBJECT_FLOOR_REF}{AUTHORED_MARK}{s.structure}.{s.n}": s for s in ground.shapes
            if s.n in ground.added and s.z}
    bar = float(law.tables.structures.building_pad.native_hang_m)
    inset = float(law.tables.emit.identity.min_distinct_spacing_m)
    paved = set(airside_paved_roles(law))
    air = {v for f in surface.faces if f.role in paved for r in (f.ring, *f.holes) for v in r}
    at = {v.id: v for v in surface.vertices}
    to_xy, to_ll = airport.frame.transformers()
    dp, zdp = int(surface.identity_dp), z_decimals(law)
    next_v = max(at, default=0) + 1
    next_b = max((b.id for b in surface.breaklines), default=-1) + 1
    new_v: list[SurfaceVertex] = []
    new_b: list[SurfaceBreakline] = []
    said: list[str] = []
    for f in surface.faces:
        shape = ours.get(f.ref.split("#")[0])
        if shape is None:
            continue
        rings = [[tuple(to_xy(*at[v].ll[::-1])) for v in r] for r in (f.ring, *f.holes)]
        ids = [v for r in (f.ring, *f.holes) for v in r]
        level = shape.at([p for r in rings for p in r]) + stood(planar, 0.0, shape.structure)
        hang = max((z - at[v].z for v, z in zip(ids, level.tolist(), strict=True) if v in air),
                   default=0.0)
        if hang <= bar:
            continue
        # a neck two insets wide shrinks to a sliver, whose line would run back over itself
        plan = shapely.Polygon(rings[0], rings[1:]).buffer(
            -inset - _TOUCH_M, join_style="mitre").buffer(
                _TOUCH_M, join_style="mitre").simplify(_TOUCH_M)
        if plan.is_empty:           # (a pad all of it narrower than that has no inside: KPDX)
            continue
        for ring in (r for p in shapely.get_parts(plan)
                     for r in (p.exterior, *p.interiors)):
            xy = shapely.get_coordinates(ring)[:-1]
            run = [next_v + len(new_v) + k for k in range(len(xy))]
            for i, p, z in zip(run, xy.tolist(), shape.at(xy).tolist(), strict=True):
                lat, lon = to_ll(*p)
                new_v.append(SurfaceVertex(i, (round(lat, dp), round(lon, dp)), round(
                    stood(planar, z, shape.structure), zdp)))
            new_b.append(SurfaceBreakline(next_b + len(new_b), KERB_KIND, f.ref,
                                          (*run, run[0])))
        said.append(f"{f.ref} {hang:.2f} m")
    if not new_b:
        return surface
    out(f"[{surface.icao}] pad kerbs: {len(new_b)} line(s), {len(new_v)} points; the pads and "
        f"how far their pavement lies under them: {', '.join(said)}")
    return _dc.replace(surface, vertices=surface.vertices + tuple(new_v),
                       breaklines=surface.breaklines + tuple(new_b))

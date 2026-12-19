"""A PACK-DECK TUNNEL IS ONE TRENCH OVER ITS FULL LENGTH (#2396; owner
RULINGS 2026-12-08v, 2026-12-08u, 2026-12-08y).

A pack may roof a mapped road tunnel with HARD-DECK PLATES laid along it --
the airport's pavement drawn over the plates and over the gaps between them
-- and roof the gaps with a co-placed object (MEASURED YBBN
``YBBN_Tunnel_001a``: four ``ATTR_hard_deck`` plates 37 m wide over 239 m
of two mapped bores; ``YBBN_Tunnel_002a`` the louvred roof over the three
gaps, their kerbs and the ramps' fences).  No plate is a bridge (RULINGS
2026-10-27c: pavement rings each plate, none runs ACROSS it), so the road
was buried.  The owner's rule (12-08v): the tunnel is cut as ONE trench over
its full length, the plates and the gaps between them; the pack's deck
objects and its roof sit in it.

THE WITNESS (geometry, never a name).  A frame (``deck_bridge.co_placed``
placements) holding hard-deck plates of which TWO OR MORE a mapped bore
(``deck_signature.is_tunnel_way``) runs through, and either the longest of
them lies ALONG the bore (its long side within ``PARALLEL_COS`` of the
bore: a roof over the road, never a deck across it) or a co-placed member
spans every gap the bore crosses between them (the pack's roof).  A gap an
apt.dat runway or taxi route crosses refuses the trench, named: the pavement
there is the airport's, never a roof's cover (airside is king; 12-08y E5).

THE TRENCH. The rotated rectangle of the plates the bores run through: from
the outermost plate's end to the other's, its RIM (the void band's outer
ring) ``[tunnel] wall_gap_m`` inside the plates' long sides (owner
2026-12-08T22:44Z Q1, RULINGS 2026-12-08y (1): vertical faces inside the
roof's edges, so the slabs and the louvres rest on ground). THE DECKS. No
lift and no rim number: every placement of the frame keeps its authored zero
here, and each plate is a deck of the floor seated by its own END LINES --
its sides along the bores -- where the pavement and the roads drive onto it
(``planar/floor_decks``, ``constraints/edge_deck``,
``airport/deck_plates``). THE FLOOR. Flat, at
the lowest end-line ground of any plate (the median DEM along it) less the
slab's thickness (the plate top less its lowest hard-deck vertex at one
plan point) less ``[tunnel] clearance_m`` (RULINGS 2026-10-30g): the
interior states no road floor of its own; no ramp plane enters the plates'
extent.  THE RAMPS.  Where the interior runs on past an end of the plates
(its fences: YBBN's 61 m south and 52 m north, fanning west over the curved
ramp) and a mapped road leaves that run at grade, the trench goes on to the
interior's far end as a ramp climbing from its TOE, the outermost plate's
outer edge, at ``[tunnel] ramp_grade``; where that climb needs a longer run
than the interior gives, the ramp runs on along every mapped road leaving
the far line, in the road's own width and on its own line, straight or
curved (``planar/deck_trench_runout``; owner Q3: "the 5% should be fine").
The bores' mapped mouths inside it are the trench's (``planar/structures``'
precedence by footprint).  An end with no such run is an OPEN END
(``ObjectFloor.open_ends``): the mapped mouth there keeps its own ramp,
seated at this floor (``object_floor_cells.floor_mouths``).  The trench is
the portal witness of every bore end on it (``end_witness``).  THE RIM stands on
its own ground all round but across an open end (``ObjectFloor.rim_tops``):
past the plates the ground the ramps climb out to, beside the plates and the
gaps the ground the slabs and the louvres rest on; a plate's end-line rows
hold the pavement flush with it.

Every number is a law-table value; nothing here names a pack or an airport.
"""
from __future__ import annotations

import math
import os
import typing as _t

import numpy as np
from shapely.geometry import LineString, MultiPoint, Polygon
from shapely.ops import unary_union

from ..airport import obj8 as _obj8
from ..airport.below_grade_witness import zero_of
from ..airport.deck_signature import is_tunnel_way
from ..airport.object_floor import DECK_TRENCH
from ..airport.road_ways import ribbon_half_width_m
from ..airport.walled_trench import _faces as _ramped_faces
from ..geom.rotated_rect import rectangle_axes, rotated_rectangle
from .deck_trench_runout import runouts

__all__ = ["DECK_TRENCH", "pack_deck_trench_floors", "side_stations"]


#: a plate's long side "follows" the bore within 30 degrees (the dual test's
#: own cosine, ``planar/structures.PARALLEL_COS``)
PARALLEL_COS = math.cos(math.radians(30))
#: hard-deck vertices this close in plan are one column (a slab's side face)
_COLUMN_M = 0.1


def _bores(ways, law) -> list[tuple[int, LineString]]:
    adm = law.tables.structures.tunnel.admitted_values
    return [(w.id, LineString(w.points)) for w in ways or ()
            if len(w.points) >= 2 and is_tunnel_way(w.tags or {}, adm)]


def _plates(decks) -> list[Polygon]:
    u = unary_union([d.hard_deck for d in decks])
    return [p for p in getattr(u, "geoms", [u]) if p.geom_type == "Polygon" and p.area > 1.0]


def _along(plate: Polygon, line: LineString) -> bool:
    """The plate's long side follows ``line`` where it runs through it."""
    (ux, uy), long_m, short_m = rectangle_axes(plate)
    x = line.intersection(plate)
    segs = [g for g in getattr(x, "geoms", [x]) if g.geom_type == "LineString"]
    if long_m <= short_m or not segs:
        return False
    (x0, y0), (x1, y1) = segs[0].coords[0], segs[-1].coords[-1]
    n = math.hypot(x1 - x0, y1 - y0) or 1.0
    return abs((x1 - x0) * ux + (y1 - y0) * uy) / n >= PARALLEL_COS


def _gaps(plates: list[Polygon]) -> list[Polygon]:
    """The open plan between the plates inside their hull."""
    hull = unary_union(plates).convex_hull
    rest = hull.difference(unary_union(plates))
    return [g for g in getattr(rest, "geoms", [rest]) if g.geom_type == "Polygon"
            and g.area > 1.0]


def _gaps_spanned(line: LineString, plates: list[Polygon], mates) -> bool:
    """Every stretch of ``line`` between two of ``plates`` lies in a
    co-placed member's plan (``PlacedObject.plan_bbox``)."""
    hull = unary_union(plates).convex_hull
    gaps = line.intersection(hull).difference(unary_union(plates))
    parts = [g for g in getattr(gaps, "geoms", [gaps]) if g.geom_type == "LineString"
             and g.length > 1.0]
    plans = [m.plan_bbox for m in mates if getattr(m, "plan_bbox", None) is not None]
    return bool(parts) and bool(plans) and all(
        any(p.contains(g.interpolate(0.5, normalized=True)) for p in plans) for g in parts)


def _thickness(cache, decks) -> "float | None":
    """The slab's thickness: the most any hard-deck plan column of the frame's
    deck placements spans in y (a plate top over its own lowest vertex
    there); ``None`` where no deck geometry reads."""
    best = None
    for d in decks:
        g = cache.geometry(d.resolved) if d.resolved else None
        tri = g.hard_deck if g is not None else ()
        if not len(tri):
            continue
        v = g.vertices[np.unique(np.asarray(tri).reshape(-1))][:, :3]
        cols: dict[tuple[int, int], list[float]] = {}
        for x, y, z in v:
            cols.setdefault((int(round(x / _COLUMN_M)), int(round(z / _COLUMN_M))),
                            []).append(float(y))
        t = max(max(ys) - min(ys) for ys in cols.values())
        best = t if best is None else max(best, t)
    return best


def _axis(rect: Polygon, lines: _t.Sequence[LineString]):
    """``(origin, u, s_lo, s_hi)``: the plates' rectangle's own long side
    ``u``, pointing the bores' mean way, and the plates' extent along it
    about the rectangle's centre.  Never the bores' own direction: a bore
    a degree off the plates sets the rectangle's corners out across it
    (MEASURED YBBN: the cut 1.5 m outside the plates' sides, the road
    crossing a plate's end line stepping 3.46 m into it)."""
    sx = sy = 0.0
    for ln in lines:
        (x0, y0), (x1, y1) = ln.coords[0], ln.coords[-1]
        if (x1 - x0) * sx + (y1 - y0) * sy < 0.0:
            x0, y0, x1, y1 = x1, y1, x0, y0
        sx, sy = sx + x1 - x0, sy + y1 - y0
    (ux, uy), _long, _short = rectangle_axes(rect)
    u = (ux, uy) if ux * sx + uy * sy >= 0.0 else (-ux, -uy)
    o = rect.centroid
    ss = [(x - o.x) * u[0] + (y - o.y) * u[1] for x, y in rect.exterior.coords]
    return (o.x, o.y), u, min(ss), max(ss)


def _st(axis, x: float, y: float) -> tuple[float, float]:
    """``(s along, t across)`` of a frame point."""
    (ox, oy), u, _lo, _hi = axis
    return (x - ox) * u[0] + (y - oy) * u[1], -(x - ox) * u[1] + (y - oy) * u[0]


def _xy(axis, s: float, t: float) -> tuple[float, float]:
    (ox, oy), u, _lo, _hi = axis
    return ox + u[0] * s - u[1] * t, oy + u[1] * s + u[0] * t


def _box(axis, s0: float, s1: float, t0: float, t1: float) -> Polygon:
    return Polygon([_xy(axis, s0, t0), _xy(axis, s1, t0), _xy(axis, s1, t1),
                    _xy(axis, s0, t1)])


def _sides(plate: Polygon, axis) -> tuple[LineString, LineString]:
    """The plate's two sides ALONG the axis (its end lines: the pavement
    and the roads drive across it from one to the other)."""
    st = [_st(axis, x, y) for x, y in plate.exterior.coords]
    s0, s1 = min(q[0] for q in st), max(q[0] for q in st)
    t0, t1 = min(q[1] for q in st), max(q[1] for q in st)
    return (LineString([_xy(axis, s0, t0), _xy(axis, s1, t0)]),
            LineString([_xy(axis, s0, t1), _xy(axis, s1, t1)]))


def side_stations(piece: Polygon, u: tuple[float, float], step: float
                  ) -> tuple[tuple, tuple]:
    """A deck-trench plate's two END LINES (RULINGS 2026-12-08y E1): its
    sides ALONG the bores' direction ``u`` -- the pavement and the roads
    drive across the plate from one to the other -- each stationed every
    ``step`` ON the edge (``airside_deck_seat._perimeter``'s spacing: the
    middle of each of ``ceil(length / step)`` runs).  Read where no facing
    pair of pavement contacts stands (the pack's pavement rings the plate:
    nothing passes under it)."""
    axis = ((0.0, 0.0), u, 0.0, 0.0)
    out = []
    for ln in _sides(piece, axis):
        k = max(1, int(math.ceil(ln.length / step)))
        out.append(tuple((float(p.x), float(p.y)) for p in
                         (ln.interpolate((j + 0.5) / k, normalized=True) for j in range(k))))
    return out[0], out[1]


def _line_ground(line: LineString, dem_z, step: float) -> float:
    """The median DEM along ``line`` every ``step`` metres."""
    n = max(2, int(line.length / max(step, 0.1)))
    zs = [float(dem_z(p.x, p.y)) for p in (line.interpolate(k / n, normalized=True)
                                           for k in range(n + 1))]
    zs = [z for z in zs if math.isfinite(z)]
    return float(np.median(zs)) if zs else math.nan


def _placed_points(cache, mates) -> np.ndarray:
    """The plan points ``(n, 2)`` of the mates' solid vertices."""
    out = []
    for q in mates:
        g = cache.geometry(q.resolved) if q.resolved else None
        if g is None or not len(g.solid):
            continue
        v = g.vertices[np.unique(g.solid.reshape(-1))]
        a, b, d, e, xo, yo = _obj8.placement_affine(q.xy, q.heading_deg)
        out.append(np.c_[a * v[:, 0] + b * v[:, 2] + xo, d * v[:, 0] + e * v[:, 2] + yo])
    return np.concatenate(out) if out else np.zeros((0, 2))


def _lip(region, fp, u, dem_z, step: float) -> float:
    """The median ground along the ramp's far line across ``region``."""
    chord = LineString([(fp[0] - u[1] * 1e3, fp[1] + u[0] * 1e3),
                        (fp[0] + u[1] * 1e3, fp[1] - u[0] * 1e3)])
    lip = chord.intersection(region.buffer(step))
    n = max(2, int(lip.length / step)) if not lip.is_empty else 0
    zs = [float(dem_z(q.x, q.y)) for q in (lip.interpolate(k / n, normalized=True)
                                           for k in range(n + 1))] if n else []
    zs = [z for z in zs if math.isfinite(z)]
    return float(np.median(zs)) if zs else math.nan


def _end_runs(pts: np.ndarray, cut: Polygon, axis, roads, dem_z, step: float,
              floor_z: float, law, stop=None):
    """Per end of the plates, ``(side, region, far point, far s, top, run-outs)``
    where the interior runs on past it and an at-grade mapped road leaves
    that run (module doc), else ``(side, end line)`` -- an OPEN end.  The
    ramp climbs from the toe at ``ramp_grade``; a run shorter than the climb
    needs goes on along the roads (``deck_trench_runout``)."""
    (ox, oy), u, s_lo, s_hi = axis
    g = float(law.tables.structures.tunnel.ramp_grade)
    s = (pts[:, 0] - ox) * u[0] + (pts[:, 1] - oy) * u[1] if len(pts) else np.zeros(0)
    corners = list(cut.exterior.coords)[:4]
    lines = [ln for _w, ln, _hw in roads]
    out = []
    for side, end in ((-1.0, s_lo), (1.0, s_hi)):
        edge = [c for c in corners
                if abs((c[0] - ox) * u[0] + (c[1] - oy) * u[1] - end) < 0.5]
        past = pts[side * (s - end) > 0.0] if len(pts) else pts
        region = MultiPoint([*map(tuple, past), *edge]).convex_hull if len(past) else None
        far = float(np.max(side * (s[side * (s - end) > 0.0] - end))) if len(past) else 0.0
        if region is not None and region.geom_type == "Polygon" and far > step \
                and any(r.intersects(region) for r in lines):
            fp = (ox + u[0] * (end + side * far), oy + u[1] * (end + side * far))
            lip = _lip(region, fp, u, dem_z, step)
            if math.isfinite(lip):
                top, ro = lip, []
                if (lip - floor_z) / g > far + step:
                    # the climb from the toe at the design grade reaches the
                    # far line short of its ground: on along the roads
                    top = floor_z + g * far
                    ro = runouts(region, axis, side,
                                 lambda x, y, e=end, sd=side: floor_z + g * max(
                                     0.0, sd * ((x - ox) * u[0] + (y - oy) * u[1] - e)),
                                 roads, dem_z, law, stop)
                out.append((side, region, fp, far, top, ro))
                continue
        out.append((side, LineString(edge) if len(edge) == 2 else None))
    return out


def _rim_tops(foot: Polygon, dem_z, zero: float, step: float, band: float,
              open_ends: _t.Sequence[LineString] = ()) -> tuple:
    """``((x, y, dz), ...)`` along the cut's rim (the footprint ``band`` out,
    every ``step``): its own ground (``dz`` over ``zero``) all round -- the
    ground the ramps climb out to past the plates, and beside the plates
    and the gaps the ground the slabs and the louvres rest on (owner Q1,
    12-08y (1)).  MEASURED YBBN: with the rim held only past the plates the
    floor's pins carried the knifed pavement at the rim down with it, the
    plates and their end lines seated 6 m under their ground.  Never across
    an OPEN end: the mapped mouth's road runs out there at the floor."""
    ring = foot.buffer(band, join_style="mitre").exterior
    n = max(4, int(ring.length / max(step, 0.1)))
    out = []
    for k in range(n):
        q = ring.interpolate(k / n, normalized=True)
        if any(q.distance(ln) <= band + 0.5 for ln in open_ends):
            continue
        z = float(dem_z(q.x, q.y))
        if math.isfinite(z):
            out.append((float(q.x), float(q.y), round(z - zero, 3)))
    return tuple(out)


def _routes_over(gaps: list[Polygon], airport) -> list[int]:
    """The gaps (indices) an apt.dat runway or taxi route crosses."""
    if airport is None:
        return []
    from .deck_bridge import _routes_across
    return [k for k, gp in enumerate(gaps) if _routes_across(airport, gp)]


def _stop(classification, law):
    """``stop(Point)``: the classified AIRSIDE pavement (``role_side``), where
    a run-out never goes (airside is king), or ``None`` without a
    classification.  MEASURED YBBN: the roads the north and south ramps run
    out on stand in the pack's own asphalt polygons (``dsf:pol2817``,
    ``dsf:pol130``, ``dsf:pol2832``), which the airport lists as pavement
    but the classification reads groundside -- an apt.dat-or-pack pavement
    stop cut every run-out at its first metre."""
    cells = tuple(getattr(classification, "cells", None) or ())
    if not cells:
        return None
    from shapely.strtree import STRtree

    from ..law.tables import role_side
    air = [Polygon(c.ring, c.holes) for c in cells
           if len(c.ring) >= 3 and role_side(law, c.role) == "airside"]
    air = [q if q.is_valid else q.buffer(0.0) for q in air]
    if not air:
        return None
    tree = STRtree(air)
    return lambda pt: len(tree.query(pt, predicate="within")) > 0


def _ramp_z(runs: list) -> _t.Callable[[float, float], float]:
    """The highest run-out level at a frame point (``-inf`` off them)."""
    every = [r for got in runs if len(got) == 6 for r in got[5]]

    def at(x: float, y: float) -> float:
        return max((r.z_at(x, y) for r in every), default=-math.inf)
    return at


def pack_deck_trench_floors(objects: _t.Sequence, cache, law, dem_z, ways: _t.Sequence = (),
                            taken: _t.AbstractSet[str] = frozenset(),
                            msl: _t.Mapping[str, float] | None = None, airport=None,
                            classification=None) -> tuple[list, list[str]]:
    """``(ObjectFloor per pack-deck tunnel, notes)`` (module doc); ``dem_z(x,
    y)`` the ground; ``taken`` the placements an earlier floor reader
    claimed; ``msl`` the ``OBJECT_MSL`` rows' elevations (``zero_of``);
    ``airport`` its routes (a gap one crosses refuses the trench);
    ``classification`` the airside a run-out stops at."""
    msl = msl or {}
    from ..airport.object_floor import FLOOR_REF, ObjectFloor
    from .deck_bridge import co_placed
    bores = _bores(ways, law)
    if not bores or cache is None:
        return [], []
    adm = law.tables.structures.tunnel.admitted_values
    roads = [(w.id, LineString(w.points), ribbon_half_width_m(w.tags or {}, law))
             for w in ways or () if len(w.points) >= 2
             and (w.tags or {}).get("highway") and not is_tunnel_way(w.tags or {}, adm)]
    tn = law.tables.structures.tunnel
    tol = float(tn.object.cover_placement_tol_m)
    decks = sorted((o for o in objects or () if str(getattr(o, "deck_kind", "") or "")
                    in ("flag", "signature") and getattr(o, "hard_deck", None) is not None
                    and not o.hard_deck.is_empty and o.id not in taken), key=lambda o: str(o.id))
    deck_ids = {o.id for o in decks}
    stop = _stop(classification, law)
    out, notes, seen = [], [], set()
    for d in decks:
        if d.id in seen:
            continue
        frame = [q for q in objects if q is d or co_placed(d, q, tol)]
        seen.update(q.id for q in frame)
        if any(q.id in taken for q in frame):
            continue
        mine = [q for q in frame if q.id in deck_ids]
        plates = _plates(mine)
        ids, crossed = [], []
        for wid, line in bores:
            hit = [p for p in plates if line.intersection(p).length > 1.0]
            if len(hit) < 2:
                continue
            longest = max(hit, key=lambda p: line.intersection(p).length)
            if not (_along(longest, line)
                    or _gaps_spanned(line, hit, [q for q in frame if q.id not in deck_ids])):
                continue
            ids.append(wid)
            crossed += [p for p in hit if all(p is not c for c in crossed)]
        thick = _thickness(cache, mine) if ids else None
        rect = rotated_rectangle(unary_union(crossed)) if thick is not None else None
        if rect is None or rect.geom_type != "Polygon":
            continue
        name = f"{d.id} {os.path.basename(d.path)}"
        over = _routes_over(_gaps(crossed), airport)
        if over:
            notes.append(f"object floor {name}: a pack-deck tunnel REFUSED -- an apt.dat route "
                         f"crosses gap(s) {', '.join(str(k + 1) for k in over)} between its "
                         f"plates: the pavement there is the airport's, never a roof's cover "
                         f"(airside is king; RULINGS 2026-12-08y)")
            continue
        step = float(tn.object.wall_sample_m)
        axis = _axis(rect, [ln for wid, ln in bores if wid in ids])
        grounds = [_line_ground(ln, dem_z, step) for p in crossed for ln in _sides(p, axis)]
        grounds = [g for g in grounds if math.isfinite(g)]
        if not grounds:
            continue
        ground = min(grounds)
        z = ground - thick - float(tn.clearance_m)
        st = [_st(axis, x, y) for x, y in rect.exterior.coords]
        # the wall's RIM (the void band's outer ring, half a
        # ``wall_face_max_thickness_m`` out of the cut) stands ``wall_gap_m``
        # inside the plates' sides: the end lines stay on the ground
        # (MEASURED YBBN: a cut 0.6 m in put the band's rim 0.4 m OUTSIDE
        # the plates, their end-line stations in the void and the taxiway
        # there solved 5.8 m down into the trench)
        band = 0.5 * float(tn.object.wall_face_max_thickness_m)
        gap = float(tn.wall_gap_m) + band
        cut = _box(axis, axis[2], axis[3], min(q[1] for q in st) + gap,
                   max(q[1] for q in st) - gap)
        ends = _end_runs(_placed_points(cache, [q for q in frame if q.id not in deck_ids]),
                         cut, axis, roads, dem_z, step, z, law, stop)
        g = float(tn.ramp_grade)
        ramps, parts, open_ends, said = [], [cut], [], []
        for got in ends:
            if len(got) == 2:
                if got[1] is not None:
                    open_ends.append(got[1])
                said.append(f"{'south/start' if got[0] < 0 else 'north/end'} end open")
                continue
            side, region, fp, far, top, ro = got
            u = axis[1]
            ramps.append((fp, (-side * u[0], -side * u[1]), top, g))
            parts += [region, *(r.strip for r in ro)]
            said.append(f"a ramp from the plates' end at {g:.3f} for {far:.0f} m to "
                        f"{top:.2f}" + ("" if not ro else "; on along road(s) " + ", ".join(
                            f"{r.way} {r.length:.0f} m to {r.profile[-1][1]:.2f}"
                            + (f" ({r.residual:.2f} under its ground)" if r.residual > 0.05
                               else "") for r in ro)))
        foot = unary_union(parts)
        if foot.geom_type != "Polygon":
            foot = max(getattr(foot, "geoms", [foot]), key=lambda q: q.area)
        strips = _ramp_z(ends)
        faces = _ramped_faces(foot, lambda x, y, z=z, s=strips: max(z, s(x, y)), step, ramps)
        if not len(faces):
            continue
        (_u, long_m, short_m) = rectangle_axes(rect)
        zero = zero_of(d, msl)
        note = (f"object floor {name}: a pack-deck tunnel cut as ONE trench over its full "
                f"length (RULINGS 2026-12-08v/y): {len(crossed)} plates over bore(s) "
                f"{', '.join(str(i) for i in ids)}, {long_m:.1f} x {short_m:.1f} m under "
                f"the plates, the cut {gap:g} m inside their sides; floor {z:.2f} = the "
                f"lowest end-line ground {ground:.2f} - slab {thick:.2f} - clearance_m "
                f"{float(tn.clearance_m):g}; " + "; ".join(said) + "; frame "
                + ", ".join(os.path.basename(q.path) for q in frame))
        notes.append(note)
        seats = tuple((q.id, q.path, zero_of(q, msl)) for q in frame)
        tops = _rim_tops(foot, dem_z, zero, step, band, open_ends)
        # the floor IS the road (its clearance under the plates is in
        # ``floor_z``): the cut stands at it, 0 under
        out.append(ObjectFloor(f"{FLOOR_REF}{os.path.basename(d.path)}@deck_trench", d.id,
                               d.path, tuple(q.id for q in frame if q is not d),
                               zero, z, foot, faces, (note,), seats, kind=DECK_TRENCH,
                               clearance_m=0.0, rim_tops=tops, open_ends=tuple(open_ends)))
    return out, notes

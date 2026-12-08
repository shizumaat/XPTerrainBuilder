"""A PACK-DECK TUNNEL IS ONE TRENCH OVER ITS FULL LENGTH (#2396; owner
RULINGS 2026-12-08v, 2026-12-08u).

A pack may roof a mapped road tunnel with HARD-DECK PLATES laid along it --
the airport's pavement drawn over the plates and over the gaps between them
-- and model the tunnel's walls and ceiling in a co-placed interior object
(MEASURED YBBN ``YBBN_Tunnel_001a``: four ``ATTR_hard_deck`` plates 37 m
wide over 239 m of two mapped bores, ``YBBN_Tunnel_002a`` the walls and the
ceiling louvres in the three gaps).  No plate is a bridge (RULINGS
2026-10-27c: pavement rings each plate, none runs ACROSS it), so the road
was buried.  The owner's rule (12-08v): the tunnel is cut as ONE trench over
its full length, the plates and the gaps between them; the pack's deck
objects and its interior sit in it; the draped pavement over the gaps
follows the trench.

THE WITNESS (geometry, never a name).  A frame (``deck_bridge.co_placed``
placements) holding hard-deck plates of which TWO OR MORE a mapped bore
(``deck_signature.is_tunnel_way``) runs through, and either the longest of
them lies ALONG the bore (its long side within ``PARALLEL_COS`` of the
bore: a roof over the road, never a deck across it) or a co-placed member
spans every gap the bore crosses between them (the pack's interior).

THE TRENCH.  The rotated rectangle of the plates the bores run through: from
the outermost plate's end to the other's, between the plates' long sides
(the interior's wall lines -- YBBN's walls stand at the plates' sides).
THE SEAT.  The deck's top lands on the ground the trench runs through (the
median DEM along its ring, where the pavement drawn over the plates is
graded): the frame moves rigidly by that much and its rows are written
whole at those zeros (``ObjectFloor.seats``) -- MEASURED YBBN: the authored
deck top (its ``OBJECT_MSL`` row, ``below_grade_witness.zero_of``) stands
4.0 m over the ground there.  THE FLOOR.  The seated deck's
underside less ``[tunnel] clearance_m`` -- flat; the interior states no road
floor of its own (YBBN's gap faces are the ceiling louvres, 1.1-1.4 m under
the deck).  THE RAMPS. Where the interior runs on past an end of the plates (its
barriers: YBBN's out 61 m south and 52 m north, fanning west over the curved
ramp) and a mapped road leaves that run at grade, the trench goes on to the
interior's far end as a ramp: the plan the interior's solids cover past the
plates, its floor a plane climbing from the trench floor to the ground at
the far end at ``[tunnel] ramp_grade``, steeper where the run is shorter,
never over ``ramp_max_grade`` (``airport/walled_trench``'s ramp law and
triangulation). Where that climb needs a longer run than the interior gives
and every mapped road leaving its far line runs on along the axis, the ramp
goes on in those roads' own widths (``road_ways.ribbon_half_width_m``) to
the run the design grade needs (RULINGS 2026-12-08u (b): the roads the ramps
run in are the ramps' own). The bores' mapped mouths inside it are the
trench's (``planar/structures``' precedence by footprint). An end with no
such run is an OPEN END (``ObjectFloor.open_ends``): the mapped mouth there
keeps its own ramp, seated at this floor (``object_floor_cells.
floor_mouths``). The trench is the portal witness of every bore end on it
(``end_witness``).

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
from ..airport.road_ways import ribbon_half_width_m
from ..airport.walled_trench import _faces as _ramped_faces
from ..geom.rotated_rect import rectangle_axes, rotated_rectangle

__all__ = ["DECK_TRENCH", "pack_deck_trench_floors"]

#: :attr:`ObjectFloor.kind` of a pack-deck trench (``"floor"`` to every
#: consumer but the end witness, ``planar/end_witness``)
DECK_TRENCH = "deck_trench"

#: a plate's long side "follows" the bore within 30 degrees (the dual test's
#: own cosine, ``planar/structures.PARALLEL_COS``)
PARALLEL_COS = math.cos(math.radians(30))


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


def _plate_levels(cache, decks, msl) -> "tuple[float, float] | None":
    """``(top, underside)`` of the frame's deck plates at their read zeros
    (absolute; ``ObjGeometry.hard_deck``'s y span)."""
    tops, unders = [], []
    for d in decks:
        g = cache.geometry(d.resolved) if d.resolved else None
        tri = g.hard_deck if g is not None else ()
        if not len(tri):
            continue
        y = g.vertices[np.unique(np.asarray(tri).reshape(-1)), 1]
        zero = zero_of(d, msl)
        tops.append(zero + float(y.max()))
        unders.append(zero + float(y.min()))
    return (max(tops), min(unders)) if tops else None


def _ground(rect: Polygon, dem_z, step: float) -> float:
    """The median DEM along the trench's ring, every ``step`` metres."""
    ring = rect.exterior
    n = max(4, int(ring.length / max(step, 0.1)))
    zs = [float(dem_z(p.x, p.y)) for p in (ring.interpolate(k / n, normalized=True)
                                           for k in range(n))]
    zs = [z for z in zs if math.isfinite(z)]
    return float(np.median(zs)) if zs else math.nan


def _axis(rect: Polygon, lines: _t.Sequence[LineString]):
    """``(origin, u, s_lo, s_hi)``: the bores' mean direction ``u`` and the
    plates' extent along it about the rectangle's centre."""
    sx = sy = 0.0
    for ln in lines:
        (x0, y0), (x1, y1) = ln.coords[0], ln.coords[-1]
        if (x1 - x0) * sx + (y1 - y0) * sy < 0.0:
            x0, y0, x1, y1 = x1, y1, x0, y0
        sx, sy = sx + x1 - x0, sy + y1 - y0
    n = math.hypot(sx, sy) or 1.0
    u = (sx / n, sy / n)
    o = rect.centroid
    ss = [(x - o.x) * u[0] + (y - o.y) * u[1] for x, y in rect.exterior.coords]
    return (o.x, o.y), u, min(ss), max(ss)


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


def _run_on(region, axis, side: float, end: float, far: float, need: float, roads,
            step: float):
    """``(region, far)`` carried on past the interior's far line toward
    ``need`` along the mapped roads leaving it there, as far as the shortest
    of them runs -- when EVERY one of them runs on along the axis (its piece
    stays within its own width of a line along the axis); else ``None`` (the
    interior's run stands)."""
    (ox, oy), u, _lo, _hi = axis
    n = (-u[1], u[0])

    def at(s0, w):
        return (ox + u[0] * s0 + n[0] * w, oy + u[1] * s0 + n[1] * w)
    a, b = end + side * (far - step), end + side * need
    band = Polygon([at(a, -1e3), at(b, -1e3), at(b, 1e3), at(a, 1e3)])
    line = LineString([at(end + side * far, -1e3), at(end + side * far, 1e3)])
    near = line.intersection(region.buffer(step))
    pieces, reach = [], need
    for ln, hw in roads:
        if near.is_empty or ln.distance(near) > step:
            continue
        # the road's own run from the far line (a way that comes back into
        # the band further on is not this run)
        runs = [g for g in getattr(ln.intersection(band), "geoms", [ln.intersection(band)])
                if not g.is_empty and g.distance(near) <= step]
        if not runs:
            return None
        piece = unary_union(runs)
        xy = np.asarray([c for g in runs for c in g.coords])
        w = (xy[:, 0] - ox) * n[0] + (xy[:, 1] - oy) * n[1]
        if float(w.max() - w.min()) > 2.0 * hw:
            return None
        s = (xy[:, 0] - ox) * u[0] + (xy[:, 1] - oy) * u[1]
        reach = min(reach, float(np.max(side * (s - end))))
        pieces.append(piece.buffer(hw, cap_style="flat"))
    grown = unary_union([region, *pieces]) if pieces and reach > far + step else None
    if grown is None or grown.geom_type != "Polygon":
        return None
    return grown.intersection(Polygon([at(a, -1e3), at(end + side * reach, -1e3),
                                       at(end + side * reach, 1e3), at(a, 1e3)])
                              ).union(region), reach


def _end_runs(pts: np.ndarray, rect: Polygon, axis, roads, dem_z, step: float,
              floor_z: float, grade: float):
    """Per end of the plates, ``(side, region, far point, far s, top)`` where
    the interior runs on past it and an at-grade mapped road leaves that run
    (module doc), else ``(side, end line)`` -- an OPEN end.  A run shorter
    than the climb at ``grade`` from ``floor_z`` needs goes on along the
    roads (:func:`_run_on`)."""
    (ox, oy), u, s_lo, s_hi = axis
    s = (pts[:, 0] - ox) * u[0] + (pts[:, 1] - oy) * u[1] if len(pts) else np.zeros(0)
    corners = list(rect.exterior.coords)[:4]
    out = []
    for side, end in ((-1.0, s_lo), (1.0, s_hi)):
        edge = [c for c in corners
                if abs((c[0] - ox) * u[0] + (c[1] - oy) * u[1] - end) < 0.5]
        past = pts[side * (s - end) > 0.0] if len(pts) else pts
        region = MultiPoint([*map(tuple, past), *edge]).convex_hull if len(past) else None
        far = float(np.max(side * (s[side * (s - end) > 0.0] - end))) if len(past) else 0.0
        if region is not None and region.geom_type == "Polygon" and far > step \
                and any(r.intersects(region) for r, _hw in roads):
            fp = (ox + u[0] * (end + side * far), oy + u[1] * (end + side * far))
            top = _lip(region, fp, u, dem_z, step)
            need = (top - floor_z) / grade if math.isfinite(top) else 0.0
            on = _run_on(region, axis, side, end, far, need, roads, step) \
                if need > far + step else None
            if on is not None:
                region, far = on
                fp = (ox + u[0] * (end + side * far), oy + u[1] * (end + side * far))
                top = _lip(region, fp, u, dem_z, step)
            if math.isfinite(top):
                out.append((side, region, fp, far, top))
                continue
        out.append((side, LineString(edge) if len(edge) == 2 else None))
    return out


def _rim_tops(foot: Polygon, axis, deck_top: float, dem_z, zero: float, step: float,
              band: float) -> tuple:
    """``((x, y, dz), ...)`` along the cut's rim (the footprint ``band`` out,
    every ``step``): beside the plates the seated deck top -- the pavement
    crossing the trench is held flush with it at both sides (#1921's rim law,
    ``constraints/object_floor``) -- and past them the ground the ramps
    climb out to; ``dz`` over ``zero``."""
    (ox, oy), u, s_lo, s_hi = axis
    ring = foot.buffer(band, join_style="mitre").exterior
    n = max(4, int(ring.length / max(step, 0.1)))
    out = []
    for k in range(n):
        q = ring.interpolate(k / n, normalized=True)
        s = (q.x - ox) * u[0] + (q.y - oy) * u[1]
        z = deck_top if s_lo <= s <= s_hi else float(dem_z(q.x, q.y))
        if math.isfinite(z):
            out.append((float(q.x), float(q.y), round(z - zero, 3)))
    return tuple(out)


def pack_deck_trench_floors(objects: _t.Sequence, cache, law, dem_z, ways: _t.Sequence = (),
                            taken: _t.AbstractSet[str] = frozenset(),
                            msl: _t.Mapping[str, float] | None = None
                            ) -> tuple[list, list[str]]:
    """``(ObjectFloor per pack-deck tunnel, notes)`` (module doc); ``dem_z(x,
    y)`` the ground; ``taken`` the placements an earlier floor reader
    claimed; ``msl`` the ``OBJECT_MSL`` rows' elevations (``zero_of``)."""
    msl = msl or {}
    from ..airport.object_floor import FLOOR_REF, ObjectFloor
    from .deck_bridge import co_placed
    bores = _bores(ways, law)
    if not bores or cache is None:
        return [], []
    adm = law.tables.structures.tunnel.admitted_values
    roads = [(LineString(w.points), ribbon_half_width_m(w.tags or {}, law))
             for w in ways or () if len(w.points) >= 2
             and (w.tags or {}).get("highway") and not is_tunnel_way(w.tags or {}, adm)]
    tn = law.tables.structures.tunnel
    tol = float(tn.object.cover_placement_tol_m)
    decks = sorted((o for o in objects or () if str(getattr(o, "deck_kind", "") or "")
                    in ("flag", "signature") and getattr(o, "hard_deck", None) is not None
                    and not o.hard_deck.is_empty and o.id not in taken), key=lambda o: str(o.id))
    deck_ids = {o.id for o in decks}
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
        levels = _plate_levels(cache, mine, msl) if ids else None
        rect = rotated_rectangle(unary_union(crossed)) if levels else None
        if rect is None or rect.geom_type != "Polygon":
            continue
        step = float(tn.object.wall_sample_m)
        ground = _ground(rect, dem_z, step)
        if not math.isfinite(ground):
            continue
        top, under = levels
        lift = ground - top
        z = under + lift - float(tn.clearance_m)
        axis = _axis(rect, [ln for wid, ln in bores if wid in ids])
        ends = _end_runs(_placed_points(cache, [q for q in frame if q.id not in deck_ids]),
                         rect, axis, roads, dem_z, step, z, float(tn.ramp_grade))
        ramps, parts, open_ends, said = [], [rect], [], []
        for got in ends:
            if len(got) == 2:
                if got[1] is not None:
                    open_ends.append(got[1])
                said.append(f"{'south/start' if got[0] < 0 else 'north/end'} end open")
                continue
            side, region, fp, far, lip = got
            grade = min(max(float(tn.ramp_grade), (lip - z) / far), float(tn.ramp_max_grade))
            u = axis[1]
            ramps.append((fp, (-side * u[0], -side * u[1]), lip, grade))
            parts.append(region)
            said.append(f"a ramp {far:.0f} m on past the plates to the ground {lip:.2f} "
                        f"at {grade:.3f}")
        foot = unary_union(parts)
        if foot.geom_type != "Polygon":
            continue
        faces = _ramped_faces(foot, lambda _x, _y, z=z: z, step, ramps)
        if not len(faces):
            continue
        name = f"{d.id} {os.path.basename(d.path)}"
        (_u, long_m, short_m) = rectangle_axes(rect)
        note = (f"object floor {name}: a pack-deck tunnel cut as ONE trench over its full "
                f"length (RULINGS 2026-12-08v): {len(crossed)} plates over bore(s) "
                f"{', '.join(str(i) for i in ids)}, {long_m:.1f} x {short_m:.1f} m under "
                f"the plates; deck top {top:.2f} seated on the ground {ground:.2f} "
                f"({lift:+.2f}), floor {z:.2f} = its underside {under + lift:.2f} - "
                f"clearance_m {float(tn.clearance_m):g}; " + "; ".join(said) + "; frame "
                + ", ".join(os.path.basename(q.path) for q in frame))
        notes.append(note)
        seats = tuple((q.id, q.path, zero_of(q, msl) + lift) for q in frame)
        zero = zero_of(d, msl) + lift
        tops = _rim_tops(foot, axis, top + lift, dem_z, zero, step,
                         0.5 * float(tn.object.wall_face_max_thickness_m))
        out.append(ObjectFloor(f"{FLOOR_REF}{os.path.basename(d.path)}@deck_trench", d.id,
                               d.path, tuple(q.id for q in frame if q is not d),
                               zero, z, foot, faces, (note,), seats, kind=DECK_TRENCH,
                               clearance_m=0.0, rim_tops=tops, open_ends=tuple(open_ends)))
    return out, notes

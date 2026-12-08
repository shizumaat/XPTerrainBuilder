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
deck top stands 1.9 m over the ground there.  THE FLOOR.  The seated deck's
underside less ``[tunnel] clearance_m`` -- flat; the interior states no road
floor of its own (YBBN's gap faces are the ceiling louvres, 1.1-1.4 m under
the deck).  THE ENDS stay the mapped
mouths': the bores' own ramps climb from them, their mouths seated at this
floor (``object_floor_cells.floor_mouths``) -- ``ObjectFloor.open_ends``.

Every number is a law-table value; nothing here names a pack or an airport.
"""
from __future__ import annotations

import math
import os
import typing as _t

import numpy as np
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from ..airport.deck_signature import is_tunnel_way
from ..geom.rotated_rect import rectangle_axes, rotated_rectangle

__all__ = ["pack_deck_trench_floors"]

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


def _plate_levels(cache, decks) -> "tuple[float, float] | None":
    """``(top, underside)`` of the frame's deck plates at their read zeros
    (absolute; ``ObjGeometry.hard_deck``'s y span)."""
    tops, unders = [], []
    for d in decks:
        g = cache.geometry(d.resolved) if d.resolved else None
        tri = g.hard_deck if g is not None else ()
        if not len(tri):
            continue
        y = g.vertices[np.unique(np.asarray(tri).reshape(-1)), 1]
        zero = float(d.anchor_z) + float(d.agl_m)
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


def _faces(rect: Polygon, z: float) -> np.ndarray:
    """The flat floor over the rectangle, two triangles ``(2, 3, 3)``."""
    p = list(rect.exterior.coords)[:4]
    return np.array([[(*p[0], z), (*p[1], z), (*p[2], z)],
                     [(*p[0], z), (*p[2], z), (*p[3], z)]], dtype=float)


def pack_deck_trench_floors(objects: _t.Sequence, cache, law, dem_z, ways: _t.Sequence = (),
                            taken: _t.AbstractSet[str] = frozenset()
                            ) -> tuple[list, list[str]]:
    """``(ObjectFloor per pack-deck tunnel, notes)`` (module doc); ``dem_z(x,
    y)`` the ground; ``taken`` the placements an earlier floor reader
    claimed."""
    from ..airport.object_floor import FLOOR_REF, ObjectFloor
    from .deck_bridge import co_placed
    bores = _bores(ways, law)
    if not bores or cache is None:
        return [], []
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
        levels = _plate_levels(cache, mine) if ids else None
        rect = rotated_rectangle(unary_union(crossed)) if levels else None
        if rect is None or rect.geom_type != "Polygon":
            continue
        ground = _ground(rect, dem_z, float(tn.object.wall_sample_m))
        if not math.isfinite(ground):
            continue
        top, under = levels
        lift = ground - top
        z = under + lift - float(tn.clearance_m)
        name = f"{d.id} {os.path.basename(d.path)}"
        (_u, long_m, short_m) = rectangle_axes(rect)
        note = (f"object floor {name}: a pack-deck tunnel cut as ONE trench over its full "
                f"length (RULINGS 2026-12-08v): {len(crossed)} plates over bore(s) "
                f"{', '.join(str(i) for i in ids)}, trench {long_m:.1f} x {short_m:.1f} m; "
                f"deck top {top:.2f} seated on the ground {ground:.2f} ({lift:+.2f}), floor "
                f"{z:.2f} = its underside {under + lift:.2f} - clearance_m "
                f"{float(tn.clearance_m):g}; frame "
                + ", ".join(os.path.basename(q.path) for q in frame))
        notes.append(note)
        seats = tuple((q.id, q.path, float(q.anchor_z) + float(q.agl_m) + lift) for q in frame)
        out.append(ObjectFloor(f"{FLOOR_REF}{os.path.basename(d.path)}@deck_trench", d.id,
                               d.path, tuple(q.id for q in frame if q is not d),
                               float(d.anchor_z) + float(d.agl_m) + lift, z, rect,
                               _faces(rect, z), (note,), seats, kind="floor",
                               clearance_m=0.0, open_ends=True))
    return out, notes

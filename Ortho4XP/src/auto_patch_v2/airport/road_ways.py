"""THE AT-GRADE ROAD SOURCE — one derivation of the mapped road centrelines
(``planar/terrain_edge.road_lines`` for §19's rim road and §34 (4)'s band
subtraction; ``classify/roles.mint_osm_ribbons`` for the widened road-face
mint, RULINGS 2026-09-30e (1)).  It lives at the ``airport`` layer so
``classify`` may read it (``classify`` never imports ``planar``)."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import shapely
from shapely.geometry import LineString
from shapely.ops import substring

from ..geom.parts import line_parts
from ..geom.ramp_grade import WAY_STEP_M
from ..geom.valid_area import valid_area
from ..model.road_clearance import mapped_width_m, ribbon_half_width_m  # noqa: F401 (re-export)
from .deck_signature import is_bridge_way, is_tunnel_way
from .osm import way_id

if _t.TYPE_CHECKING:
    from ..law import Law

__all__ = ["low_roads", "mapped_level", "off_ground", "road_corridors", "road_ways",
           "mapped_width_m", "ribbon_half_width_m"]

#: two points of a way this near are one (m)
_LEAST_M = 0.1


def road_ways(osm_ways=(), rails: _t.Collection[str] = ()
              ) -> tuple[tuple[object, LineString], ...]:
    """``road_lines`` WITH the way each centreline came from — the one
    at-grade road source, for the consumer that needs the way's class and
    feed (the road-face mint, RULINGS 2026-09-30e (1): a ribbon's ref
    carries its feed, and its class passes ``osm_roads.ribbon_highways``).
    With ``rails`` (``railway`` values, ``osm_roads.railways``) the at-grade
    RAILWAYS of those kinds instead, never a road: rail is its own kind, with
    its own grade (docs/SEATING-CONTRACT.md, Roads and rails)."""
    out: list[tuple[object, LineString]] = []
    for w in osm_ways or ():
        tags = getattr(w, "tags", None) or {}
        if not (tags.get("railway") in rails if rails else tags.get("highway")):
            continue
        if is_tunnel_way(tags) or is_bridge_way(tags):
            continue
        pts = [(float(p[0]), float(p[1])) for p in getattr(w, "points", ())]
        if len(pts) >= 2:
            out.append((w, LineString(pts)))
    return tuple(out)


def mapped_level(tags: _t.Mapping[str, str], law: Law) -> int:
    """The way's mapped level: its ``layer``, else +1 for a bridge, -1 for
    a bore, 0."""
    try:
        return int(str(tags.get("layer", "")).strip())
    except ValueError:
        pass
    if is_bridge_way(tags):
        return 1
    tn = law.tables.structures.tunnel
    return -1 if is_tunnel_way(tags, tn.admitted_values) else 0


def low_roads(osm_ways, law: Law) -> list:
    """``(line, half its width)`` of the mapped roads on the ground, under a
    building too: none on an upper layer, and no corridor inside one."""
    return [(ln, ribbon_half_width_m(w.tags, law)) for w, ln in road_ways(osm_ways)
            if w.tags.get("highway") != "corridor" and mapped_level(w.tags, law) <= 0]


def off_ground(osm_ways, plan, shut=None) -> tuple:
    """``osm_ways`` with the mapped roads and railways ended at ``plan``, the
    ground whose level a building complex gives (owner RULINGS 2026-12-24b: a
    mapped road or rail there gives no height, no cut and no profile): each way
    is what of it lies outside and one station (``WAY_STEP_M``) more, which meets
    the level there, so no later reader sees one inside; through a wall (``shut``)
    it does not come in, and takes nothing from the ground below (MEASURED KPHX
    33.434733,-112.007094: the street up to a garage's bridge deck, over the wall of
    the road under it).  A bridge and a bore stay whole: neither lies on that ground.
    Each piece is a road of its own, under its own number (the first keeps the way's)."""
    shapely.prepare(plan)
    out = []
    for w in osm_ways:
        tags = w.tags or {}
        ln = LineString(w.points) if len(w.points) > 1 else None
        if ln is None or not (tags.get("highway") or tags.get("railway")) \
                or is_bridge_way(tags) or is_tunnel_way(tags) or not ln.intersects(plan):
            out.append(w)
            continue
        ends = shapely.get_point(ln, [0, -1])
        inside = []
        for q in line_parts(ln.intersection(plan)):
            # (one station of it stays with the way at either end where that goes on)
            a, b = (0.0 if shapely.dwithin(p, ends, _LEAST_M).any() or (
                shut is not None and shapely.dwithin(p, shut, WAY_STEP_M)) else min(
                WAY_STEP_M, 0.5 * q.length - _LEAST_M) for p in shapely.get_point(q, [0, -1]))
            inside.append(substring(q, max(0.0, a), q.length - max(0.0, b)))
        left = [q for q in line_parts(ln.difference(shapely.union_all(inside).buffer(_LEAST_M)))
                if q.length > WAY_STEP_M]
        out += [_dc.replace(w, points=tuple(q.coords), closed=False,
                            id=way_id(f"{w.id}#{k}", w.kind) if k else w.id)
                for k, q in enumerate(left)]
    return tuple(out)


def road_corridors(P, airport, law) -> list[tuple[_t.Any, float]]:
    """``[(corridor, width)]``: every mapped road's carriageway meeting
    ``P`` -- the way buffered by half its mapped width
    (``airport/road_ways.mapped_width_m`` at the ``[tunnel]`` lane law); a
    bridge's corridor counts (the ground under a bridge is the ground the
    road beneath runs on), a bore never (it runs under the pad)."""
    tn = law.tables.structures.tunnel
    admitted = tuple(tn.admitted_values)
    out = []
    for w in getattr(airport, "osm_ways", ()) or ():
        tags = getattr(w, "tags", None) or {}
        if not tags.get("highway") or len(w.points) < 2 or is_tunnel_way(tags, admitted):
            continue
        width = mapped_width_m(tags, tn.lane_width_m, tn.default_lanes)
        c = LineString(w.points).buffer(0.5 * width, cap_style="flat")
        if c.intersects(P):
            out.append((valid_area(c), float(width)))
    return out

"""THE DECK'S EDGE ON A PORTAL'S PLAN HAS A FOOT (spec
``katl-portal-foot-review-20261209.md`` R2/R3; RULINGS 2026-12-09g (2)).

Under a portal in a cut the zones keep off the plan (R1, ``planar/build``),
so the plan is a hole with no vertex of ours in it and the core mesh's first
floor vertex can stand metres in from the deck's edge -- a drawn cliff the
gate reads as a road step.  Where a standing cell (the deck) ends on the
plan, the band of the plan beyond the zones' own stand-off from that cell is
graded ground of its own (``portal_foot:<portal object id>#k``), every vertex
pinned at its ``dem_z`` (``constraints/fill_bank.fill_toe_pins``): the wall
between the deck and the cut's floor is the stand-off gap, stated by the
patch on both sides.

R3: the mouth a bore of the portal leaves the deck by is claimed on the
wall line -- where the bore's axis crosses the middle of that gap
(:func:`foot_mouths`, read by ``planar/covered_ground``).

Deck cells: every standing cell but a mapped road's ribbon and the runway
family (never under a portal).  No law key of its own: ``cut`` is the zones'
stand-off (``groundside_cutback_m + snap_margin_m``), the width and vertex
spacing ``[emit.design] edge_grid_m``.  No airport is named."""
from __future__ import annotations

import typing as _t

import shapely
from shapely.geometry import Point

from ..geom.fixed_overlay import canonical_union, fixed_difference, is_hairline
from ..model.planar import PORTAL_FOOT_PREFIX, is_osm_ribbon_ref

__all__ = ["foot_cells", "portal_foot_pieces", "foot_mouths"]

#: the runway family, never a deck (``planar/zones.RUNWAY_FAMILY``)
_RUNWAY_FAMILY = ("runway", "runway_crossing")
#: a piece smaller than this is dropped (m2)
_MIN_AREA_M2 = 4.0
_MITRE = {"join_style": "mitre", "mitre_limit": 2.0}


def foot_cells(cells: _t.Sequence, polys: _t.Sequence) -> list:
    """The polygons of ``cells`` (``polys`` index-aligned) a foot may stand
    beside: every standing cell but a mapped road's ribbon and the runway
    family."""
    return [g for c, g in zip(cells, polys, strict=True)
            if not is_osm_ribbon_ref(getattr(c, "ref", ""))
            and getattr(c, "role", "") not in _RUNWAY_FAMILY]


def _deck_near(cells: _t.Sequence, plan, reach_m: float):
    near = [g for g in cells if not g.is_empty and g.distance(plan) <= reach_m]
    return canonical_union(near) if near else None


def portal_foot_pieces(portals: _t.Sequence, cells: _t.Sequence, taken: _t.Sequence,
                       cut_m: float, width_m: float, hairline_m: float, vertex_m: float
                       ) -> list[tuple[str, _t.Any]]:
    """``(ref, polygon)``: per portal, the band of its plan ``width_m`` wide
    beyond the stand-off ``cut_m`` from the deck ``cells`` near it
    (:func:`foot_cells`), less ``taken`` (every other region, ribbon and
    keep-out) grown by ``cut_m``; a vertex every ``vertex_m``, parts under
    4 m2 or hairline dropped."""
    out = []
    for cp in portals or ():
        plan = cp.plan
        if plan is None or plan.is_empty:
            continue
        deck = _deck_near(cells, plan, cut_m + width_m)
        if deck is None:
            continue
        band = deck.buffer(cut_m + width_m, **_MITRE).intersection(plan)
        band = fixed_difference(band, deck.buffer(cut_m, **_MITRE))
        tk = [g.buffer(cut_m, **_MITRE) for g in taken
              if not g.is_empty and g.distance(plan) <= cut_m]
        if tk:
            band = fixed_difference(band, canonical_union(tk))
        k = 0
        for part in shapely.get_parts(band):
            if part.geom_type != "Polygon" or part.area < _MIN_AREA_M2 \
                    or is_hairline(part, hairline_m):
                continue
            for q in shapely.get_parts(shapely.segmentize(part, vertex_m)):
                if q.geom_type == "Polygon" and q.area >= _MIN_AREA_M2:
                    out.append((f"{PORTAL_FOOT_PREFIX}{cp.object_id}#{k}", q))
                    k += 1
    return out


def foot_mouths(portals: _t.Sequence, cells: _t.Sequence, bores: _t.Sequence,
                cut_m: float, width_m: float
                ) -> list[tuple[tuple[int, ...], tuple[float, float], str]]:
    """R3: ``(bore way ids, mouth point, portal object id)`` per crossing of
    a bore's mapped ways (``bores``: objects with ``.ways``, each way's
    ``.points`` its axis -- never a run's clipped chain) with the
    middle of the stand-off gap between the deck ``cells`` and a portal's
    foot -- the deck's edge grown by ``cut_m / 2``, inside the plan."""
    out = []
    for cp in portals or ():
        plan = cp.plan
        if plan is None or plan.is_empty:
            continue
        deck = _deck_near(cells, plan, cut_m + width_m)
        if deck is None:
            continue
        mid = deck.buffer(0.5 * cut_m, **_MITRE).boundary.intersection(plan)
        for b in bores:
            ids = tuple(int(w.id) for w in b.ways)
            for line in _axes(b):
                for p in shapely.get_parts(line.intersection(mid)):
                    if p.geom_type == "Point" and _leaves_onto_plan(line, p, deck, plan, cut_m):
                        out.append((ids, (round(p.x, 2), round(p.y, 2)), str(cp.object_id)))
    return list(dict.fromkeys(out))


def _axes(bore) -> list:
    from shapely.geometry import LineString
    return [LineString(w.points) for w in bore.ways if len(getattr(w, "points", ())) >= 2]


def _leaves_onto_plan(line, p: Point, deck, plan, cut_m: float) -> bool:
    """The bore leaves the deck at ``p`` onto the plan: a point of its axis
    ``cut_m`` further along (either way) stands off the deck by more than
    the gap, inside the plan (where the foot is)."""
    s = line.project(p)
    for d in (cut_m, -cut_m):
        q = line.interpolate(s + d)
        if plan.contains(q) and deck.distance(q) > 0.75 * cut_m:
            return True
    return False

"""THE PAVEMENT BETWEEN AN AIRSIDE AND A PORTAL IN A CUT IS THE TUNNEL'S DECK
(owner RULINGS 2026-12-09g, #2415 follow-up; KATL objpav12 at portal
``katl417_road_bridge4``).

Owner 2026-12-09T13:21Z: pavement lying between a runway (its graded
ground) and a tunnel-mouth object is the paved deck of the tunnel under
it -- "graded flat between the runway and the back side of the tunnel
mouth object, then it drops into the cut so the roads can run under it".
Both readings the owner was offered hold at once: the covered-ground lift
(#714) carries such groundside pavement as it carries the airside, and the
deck meets the airside's graded ground with no step.

A DECK PAGE is a groundside pavement page (a road-family cell that is not
a mapped road's ribbon: the mapped roads are the cut's own roads, which
run UNDER the portal) chained to the airside pavement by touch (within
``tol_m``), through pages lying within ``reach_m`` of a portal in a cut's
plan (``Airport.cut_portals``, ``airport/cut_portal``), in a chain that
reaches that plan.  Two readers, one derivation (:func:`deck_pages`):

* :func:`cut_back_at_portals` (classify, beside the wall cut-back): a deck
  page loses the portal's plan -- the deck ends at the portal's BACK face
  and the ground under the portal is the cut's, where the roads run.  So
  does an airside pavement cell reaching under the portal (its frame's
  roof is the cover there; the pavement drawn at the deck's level under it
  buried the cut's roads, KATL ``objpav9``'s corner 8.8 m over
  ``-10688``), never the runway family (a portal is never over a runway:
  ``airport/cut_portal`` test 5).
* ``planar/covered_ground``: the deck pages over a cut join the covered
  footprint, so they take the ground beside the cover and their edge at
  the portal's back face is the walled mouth.

Nothing here names a pack, an airport or a resource."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from shapely.geometry import Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree

from .evidence import polygon_parts

__all__ = ["deck_pages", "cut_back_at_portals"]

#: a page overlapping a portal's plan by less than this is not cut (m2)
_MIN_OVERLAP_M2 = 1.0
#: the runway family, never cut (``planar/zones.RUNWAY_FAMILY``)
_RUNWAY_FAMILY = ("runway", "runway_crossing")


def _is_ribbon(cell) -> bool:
    from ..model.planar import is_osm_ribbon_ref
    return getattr(cell, "role", "") == "service_road" and \
        is_osm_ribbon_ref(getattr(cell, "ref", ""))


def deck_pages(cells: _t.Sequence, polys: _t.Sequence, airside, plans: _t.Sequence,
               roles: _t.Collection[str], reach_m: float, tol_m: float) -> set[int]:
    """The indices of ``cells`` (``polys`` index-aligned) that are DECK
    PAGES: a cell of ``roles``, not a mapped road's ribbon, within
    ``reach_m`` of a portal plan in ``plans``, in a chain of such cells
    (touching within ``tol_m``) that touches ``airside`` (a polygon) and
    reaches a plan."""
    if not plans or airside is None or airside.is_empty:
        return set()
    near = unary_union([p.buffer(reach_m) for p in plans])
    plan_u = unary_union(list(plans))
    cand = [i for i, c in enumerate(cells)
            if c.role in roles and not _is_ribbon(c) and polys[i].intersects(near)]
    if not cand:
        return set()
    tree = STRtree([polys[i] for i in cand])
    seen: set[int] = set()
    out: set[int] = set()
    for k0, i0 in enumerate(cand):
        if i0 in seen:
            continue
        comp, todo = [], [k0]
        seen.add(i0)
        while todo:
            k = todo.pop()
            comp.append(cand[k])
            for j in tree.query(polys[cand[k]].buffer(tol_m), predicate="intersects"):
                if cand[int(j)] not in seen:
                    seen.add(cand[int(j)])
                    todo.append(int(j))
        g = unary_union([polys[i] for i in comp])
        if g.distance(airside) <= tol_m and g.distance(plan_u) <= tol_m:
            out.update(comp)
    return out


def cut_back_at_portals(cells: _t.Sequence, airport, law, min_area_m2: float,
                        tol_m: float) -> tuple[list, dict[str, float]]:
    """``cells`` with every DECK PAGE (:func:`deck_pages`) and every airside
    pavement cell but the runway family's cut back at the portals' plans;
    parts under ``min_area_m2`` dropped, the ids
    re-numbered (they are positional).  Returns the cells and
    ``{portal_deck_cells, portal_deck_cut_m2, portal_airside_cut_m2}``."""
    from ..law.tables import airside_paved_roles, road_family_roles
    stats = {"portal_deck_cells": 0, "portal_deck_cut_m2": 0.0, "portal_airside_cut_m2": 0.0}
    plans = [p.plan for p in getattr(airport, "cut_portals", ()) or ()]
    if not plans:
        return list(cells), stats
    polys = []
    for c in cells:
        g = Polygon(c.ring, c.holes)
        polys.append(g if g.is_valid else g.buffer(0.0))
    air_roles = set(airside_paved_roles(law))
    airside = unary_union([g for g, c in zip(polys, cells, strict=True) if c.role in air_roles])
    reach = float(law.tables.structures.tunnel.covered_rim_search_m)
    decks = deck_pages(cells, polys, airside, plans, frozenset(road_family_roles(law)),
                       reach, tol_m)
    decks |= {i for i, c in enumerate(cells)
              if c.role in air_roles and c.role not in _RUNWAY_FAMILY}
    plan_u = unary_union(plans)
    out = []
    for i, c in enumerate(cells):
        if i not in decks or polys[i].intersection(plan_u).area < _MIN_OVERLAP_M2:
            out.append(c)
            continue
        kept = polys[i].difference(plan_u)
        stats["portal_deck_cells"] += 1
        stats["portal_deck_cut_m2"] += polys[i].area - kept.area
        if c.role in air_roles:
            stats["portal_airside_cut_m2"] += polys[i].area - kept.area
        k = 0
        for part in polygon_parts(kept):
            if part.area < min_area_m2:
                continue
            out.append(_dc.replace(
                c, ref=c.ref if k == 0 else f"{c.ref}#p{k}",
                ring=tuple(part.exterior.coords)[:-1],
                holes=tuple(tuple(h.coords)[:-1] for h in part.interiors)))
            k += 1
    for k in ("portal_deck_cut_m2", "portal_airside_cut_m2"):
        stats[k] = round(stats[k], 1)
    return [_dc.replace(c, id=i) for i, c in enumerate(out)], stats

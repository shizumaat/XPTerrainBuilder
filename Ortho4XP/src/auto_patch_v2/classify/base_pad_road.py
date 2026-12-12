"""THE PAD ROADS OF A PAD STAGE 1 FIXES STAND IN THE BASE MAP (owner RULINGS
2026-12-12a, 2026-12-11c (1): "they must start at the pad!"; spec
``groundside-one-solve-architecture-20261212.md`` M2).

A pad road (``classify/ribbon_mint.mint_pad_roads``) waits for the last stage
so that no pad moves for it (13a (1), 13d).  A pad that FRONTS AIRSIDE is
planned a flat held block and solved with the airside: it is a constant before
any road is, and cannot move for one.  Its roads are solved with the mapped
road network they belong to, welded to the rim, in one solve -- in a stage of
their own they met a network already solved without the pad, and the
difference was a step.

A pad road belongs to the base when it touches such pads alone, or touches
none and is connected to one that does -- or to no pad road of a groundside
pad either: a piece that only joins two mapped roads waits for no pad, and in
a stage of its own the network round it was solved without it (HECA
``small_roads:-19779#1``).  A road on a groundside pad too, a
frontage road (``classify/frontage_road``) and a run-out keep the last stage.
"""
from __future__ import annotations

import dataclasses as _dc

from shapely.geometry import Polygon
from shapely.strtree import STRtree

from ..geom.pad_front import airside_front
from ..law import Law
from ..law.tables import design as design_law
from ..law.tables import frontage_roles
from .pad_touch import EVIDENCE_KEY
from .roles import BASE_PAD_ROAD_KEY, is_pad_road_cell

__all__ = ["keep_base_pad_roads", "unheld_base_pads"]

#: two pad roads this near each other are one network (the identity cell)
_JOIN_M = 0.5


def _polygon(c) -> Polygon:
    return Polygon(c.ring, c.holes)


def _airside_pads(cells, law: Law, airport) -> set[str]:
    """The refs of the pads the platform planner holds (module doc): wide
    enough for a block, on no sloped base, fronting airside pavement."""
    from ..geom.pad_base_slope import sloped_pads
    floor = float(law.tables.structures.placement.cluster_pad_min_m2)
    if floor <= 0.0:
        return set()
    near, roles = float(design_law(law).pad_frontage_m), frontage_roles(law)
    airside = [_polygon(c) for c in cells if c.role in roles]
    pads = [(c.ref, _polygon(c)) for c in cells if c.role == "building"]
    pads = [(r, p) for r, p in pads if p.area >= floor]
    sloped = frozenset(sloped_pads(pads, airport, law)) if pads else frozenset()
    return {r for r, p in pads if r not in sloped and airside_front(p, airside, near)}


def keep_base_pad_roads(cells: list, law: Law, airport) -> int:
    """Marks (:data:`~.roles.BASE_PAD_ROAD_KEY`, in place) every pad road of
    the base map (module doc); the count."""
    roads = [i for i, c in enumerate(cells) if is_pad_road_cell(c)
             and not (c.evidence.get("frontage_road") or c.evidence.get("ramp_runout"))]
    if not roads:
        return 0
    held = _airside_pads(cells, law, airport)
    touch = {i: set(cells[i].evidence.get(EVIDENCE_KEY) or ()) for i in roads}
    polys = [_polygon(cells[i]) for i in roads]
    tree = STRtree(polys)
    open_ = {k for k, i in enumerate(roads) if not touch[i]}

    def _network(front: set[int]) -> set[int]:
        """``front`` and every piece on no pad connected to it through such."""
        out, todo = set(front), list(front)
        while todo:
            near = tree.query(polys[todo.pop()], predicate="dwithin", distance=_JOIN_M)
            fresh = (set(near.tolist()) & open_) - out
            out |= fresh
            todo += fresh
        return out

    kept = _network({k for k, i in enumerate(roads) if touch[i] and touch[i] <= held})
    late = _network({k for k, i in enumerate(roads) if not touch[i] <= held})
    kept |= open_ - late
    for k in kept:
        c = cells[roads[k]]
        cells[roads[k]] = _dc.replace(
            c, evidence={**c.evidence, BASE_PAD_ROAD_KEY: 1.0})
    return len(kept)


def unheld_base_pads(cells, level_refs) -> list[str]:
    """The pads a base-map pad road touches that ``level_refs`` (the pads of
    record stage 1 fixes, ``model/level_pads``) does not name -- a pad the
    planner refused, so its road leads it: none is lawful."""
    refs = {r for c in cells if c.evidence.get(BASE_PAD_ROAD_KEY)
            for r in (c.evidence.get(EVIDENCE_KEY) or ())}
    return sorted(refs - set(level_refs))

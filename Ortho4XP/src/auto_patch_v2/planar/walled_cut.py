"""THE WALLED APRON'S OWN FACES (owner RULINGS 2026-12-09n, choice B):
each wall-enclosed apron (``airport/walled_apron``) whose pre-solve door
level stands more than ``floor_split_m`` over its DEM is cut out of the
airside regions it covers, so the rise between the stages
(``constraints/walled_apron_rise``) has vertices on the pocket's own
boundary -- the walls it grades to and the open mouth it grades down from.

The cut is ``planar/pad_cut.plateau_cut``'s (the 23a precedent: airside
faces cut by pad geometry): each region densified at its role's chord cap
before it is cut, the piece and the rest quantised to the region's own
ring coordinates, slivers dissolved.  The pieces keep the region's role
(a role reader sees the same airside) under the ref ``<ref>#walled``
(:data:`WALLED_SUFFIX`: ``model.planar.pad_base_ref`` reads it back); the
runway family is never cut.  STAGE 1 NEVER SEES THE CUT: it is skipped while stage 1's map is
derived (``model.stage_one.deriving``; the door pads' precedent), so the
airside problem is the uncut airport's (measured, LDSP: cut on stage 1's
map moved the runway 0.14 m at 1.5 km); the cut's new vertices carry no
stage-1 level and the rise fixes the pocket's.  The pre-solve gate
(``airport/walled_apron.rises``) keeps
the cut where the rise fires.
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from ..law import Law
from ..law.tables import airside_stage_roles

__all__ = ["WALLED_SUFFIX", "walled_cut"]

#: the ref suffix of a pocket piece (the region's own ref before it): the
#: emit keeps one ring per ref, so the pocket's boundary stations stay
#: stations of the emitted surface
WALLED_SUFFIX = "#walled"

def walled_cut(base_regions: list, law: Law, airport: _t.Any, grid: float = 0.0
               ) -> tuple[list, dict]:
    """``(regions, counts)``: ``base_regions`` with every gated pocket cut
    out of the airside regions it covers (module doc)."""
    from ..airport.walled_apron import rises, walled_aprons
    counts: dict[str, _t.Any] = {"walled_pockets": 0, "walled_pieces": 0,
                                 "walled_m2": 0.0}
    from ..model.stage_one import deriving
    if deriving() or airport is None or getattr(airport, "dem", None) is None:
        return base_regions, counts
    recs = {r.gid: r for r in getattr(airport, "group_records", ()) or ()}
    zones = [wa.pocket for wa in walled_aprons(airport, law)
             if rises(wa, recs.get(wa.gid), airport.dem, law)]
    if not zones:
        return base_regions, counts
    runway = frozenset(law.tables.precedence.runway_family.members)
    roles = airside_stage_roles(law) - runway
    out = list(base_regions)
    for zone in zones:
        out, n, m2 = _cut(out, zone, roles, law, grid)
        counts["walled_pockets"] += 1 if n else 0
        counts["walled_pieces"] += n
        counts["walled_m2"] = round(counts["walled_m2"] + m2, 1)
    return out, counts


def _cut(regions: list, zone: _t.Any, roles: frozenset, law: Law, grid: float
         ) -> tuple[list, int, float]:
    """One pocket cut out of every region of ``roles`` it covers, each cut
    region's rest and pieces in its own slot (the arrangement is
    order-sensitive: ``plateau_cut``)."""
    from shapely.geometry import Polygon

    from ..law.tables import chord_cap_m
    from .chords import densify
    from .pad_sliver import (
        _dissolve_rest_slivers,
        _identity_sliver_m2,
        _polys,
        _quantise_to_ring,
    )
    ident = float(law.tables.emit.identity.min_distinct_spacing_m)
    weld = float(law.tables.emit.identity.weld_spacing_m)
    floor, sliver = ident * ident, _identity_sliver_m2(law)
    tol = max(weld, grid + ident)
    out: list = []
    n, m2 = 0, 0.0
    for r in regions:
        if r.role not in roles or not r.polygon.intersects(zone):
            out.append(r)
            continue
        cap = chord_cap_m(law, r.role)
        poly = Polygon(densify(list(r.polygon.exterior.coords)[:-1], cap, closed=True),
                       [densify(list(h.coords)[:-1], cap, closed=True)
                        for h in r.polygon.interiors])
        piece = poly.intersection(zone)
        piece = (None if piece.is_empty or piece.area <= floor else
                 _quantise_to_ring(piece, poly, tol, floor, outward=True))
        if piece is None:
            out.append(r)
            continue
        own = frozenset((float(x), float(y)) for g in _polys(piece)
                        for ring in (g.exterior, *g.interiors) for x, y in ring.coords)
        rest = _quantise_to_ring(poly.difference(piece), poly, tol, floor, keep=own)
        pieces = [g for g in _polys(piece) if g.area > floor]
        rests = [g for g in _polys(rest)] if rest is not None else []
        rests = [g for g in rests if g.area > floor]
        rests, pieces, _rsl = _dissolve_rest_slivers(rests, pieces, sliver)
        if not pieces:
            out.append(r)
            continue
        out.extend(_dc.replace(r, polygon=g) for g in rests)
        out.extend(_dc.replace(r, ref=f"{r.ref}{WALLED_SUFFIX}", polygon=g) for g in pieces)
        n += len(pieces)
        m2 += sum(g.area for g in pieces)
    return out, n, m2

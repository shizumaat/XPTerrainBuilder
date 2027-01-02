"""THE FIXED-PRECISION OVERLAY: a union / difference whose result is a
function of the geometry near each point, not of every input or its order.

A floating-point ``unary_union`` of many polygons is input-chaotic: its
cascade order follows the input set, and GEOS's robustness fallback (the
snapping noder, its tolerance sized from the WHOLE input) re-nodes every
edge when any member trips it — so adding one cell can move a vertex a
kilometre away in its last bits, or mint a sub-millimetre hairline part
along a runway edge (issue #486, HECA; #637, KCLT).  Here every operand
is put on a fixed grid (snap-rounding, which is local and needs no
fallback) and a union's members are read in a canonical order.

``geom`` imports nothing of v2.
"""
from __future__ import annotations

import numpy as np
import shapely
from shapely.geometry import Polygon

from .parts import areal_part

__all__ = ["OVERLAY_GRID_M", "canonical_union", "fixed_difference",
           "fixed_intersection", "is_hairline"]

#: The grid the overlays are rounded to.  1e-6 m is the value the frame's
#: union ladder was measured at (``airport/frame_entry.union``): on 1 mm
#: aligned inputs (the §46 (4) input quantum) it moves only NEW
#: intersection nodes, by <= 0.7 um — far under the 0.5 m identity lattice.
OVERLAY_GRID_M = 1e-6


def _canonical(geoms) -> np.ndarray:
    """``geoms`` without empties, in an order fixed by their own shape."""
    live = np.array(list(geoms), object)
    live = live[~(shapely.is_missing(live) | shapely.is_empty(live))]
    return live[np.argsort(shapely.to_wkb(shapely.normalize(live)), kind="stable")]


def _valid(g):
    return g if g.is_valid else shapely.make_valid(g)


def _on_grid(g, grid: float):
    """``g``, overlaid in full precision, with its coordinates on ``grid``."""
    return shapely.make_valid(shapely.transform(g, lambda c: (c / grid).round() * grid))


def canonical_union(geoms, grid: float = OVERLAY_GRID_M):
    """The union of ``geoms`` on ``grid``, independent of their order (an
    empty Polygon for none)."""
    live = _canonical(geoms)
    if not len(live):
        return Polygon()
    try:
        return shapely.union_all(live, grid_size=grid)
    except shapely.errors.GEOSException:
        # edges all but on one another cross once rounded (MEASURED KMRY:
        # "side location conflict"): the union in full precision, then its
        # coordinates on the grid
        return _on_grid(shapely.union_all([_valid(g) for g in live]), grid)


def fixed_difference(a, b, grid: float = OVERLAY_GRID_M):
    """``a`` minus ``b`` on ``grid`` (``b`` ``None`` or empty: ``a``).  An
    AREA less anything is an area: a sliver the snap-rounding collapses
    comes back as a line, which is dropped here (``parts.areal_part``;
    #1136) so the result can be the next overlay's operand."""
    if b is None or b.is_empty or a.is_empty:
        return a
    try:
        out = shapely.difference(a, b, grid_size=grid)
    except shapely.errors.GEOSException:
        # (as the union's.  MEASURED KPDX: "unable to assign free hole to a shell")
        out = _on_grid(shapely.difference(_valid(a), _valid(b)), grid)
    return areal_part(out) if shapely.get_dimensions(a) == 2 else out


def fixed_intersection(a, b, grid: float = OVERLAY_GRID_M):
    """What ``a`` and ``b`` share, on ``grid``."""
    try:
        return shapely.intersection(a, b, grid_size=grid)
    except shapely.errors.GEOSException:
        # (as the union's.  MEASURED KPDX 1.0.648: "side location conflict")
        return _on_grid(shapely.intersection(_valid(a), _valid(b)), grid)


def is_hairline(poly, width_m: float) -> bool:
    """True when ``poly`` is nowhere ``width_m`` wide: an inward offset of
    half that width leaves nothing.  ``width_m`` <= 0 reads nothing as a
    hairline."""
    if width_m <= 0.0:
        return False
    return bool(poly.buffer(-0.5 * width_m, join_style="mitre").is_empty)

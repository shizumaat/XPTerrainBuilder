"""THE PLAN OF PACK PARTS: one part's footprint, and a plan CLOSED into one
flat area (owner RULINGS 2026-12-11a (2): a group's whole area, its parts'
footprints and its pads, closed across its courtyards and bays).

Pure shape: a part is duck-typed (its ``rings`` of ``(lat, lon)``) and the
caller hands the frame's ``to_xy``.  ``geom`` imports nothing of v2, so the
pack stage (``airport/unit_storey``) and the constraints
(``constraints/group_plate``) read the one implementation.  Nothing here
names an airport."""
from __future__ import annotations

import shapely
from shapely.geometry import Polygon
from shapely.ops import unary_union

__all__ = ["part_footprint", "closed_plan"]


def part_footprint(p, to_xy) -> "Polygon | None":
    """The plan footprint of one pack part (the union of its rings), or
    ``None`` where it carries no ring of three vertices."""
    gs = []
    for rg in getattr(p, "rings", ()) or ():
        if len(rg) < 3:
            continue
        g = Polygon([to_xy(lon, lat) for lat, lon in rg])
        g = g if g.is_valid else g.buffer(0.0)
        if not g.is_empty:
            gs.append(g)
    return unary_union(gs) if gs else None


def closed_plan(g, close_m: float, margin_m: float):
    """``g`` closed across ``close_m`` (a dilation and an erosion), its
    holes filled, grown by ``margin_m``; an empty polygon for an empty
    ``g``."""
    if g is None or g.is_empty:
        return Polygon()
    c = g.buffer(close_m).buffer(-close_m) if close_m > 0.0 else g
    parts = [Polygon(p.exterior) for p in getattr(c, "geoms", [c])
             if isinstance(p, Polygon) and not p.is_empty]
    out = shapely.union_all(parts) if parts else Polygon()
    return out.buffer(margin_m) if margin_m > 0.0 and not out.is_empty else out

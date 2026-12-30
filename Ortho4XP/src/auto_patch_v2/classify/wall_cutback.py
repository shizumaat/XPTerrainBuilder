"""NO ROAD STANDS UNDER A WALL (issue #1633 round 3; owner RULINGS
2026-10-28t Q269 (a): "the wall is the step", each side keeps its own level;
#2054 round 2 R3: no road under a runway-end body).

ONE SITE for every road family alike -- the 1206 corridors, the OSM ribbons,
the DSF road pages: after every road-family cell is standing
(``classify/roles``), and for the roads the last stage mints
(``pipeline/late_stage``)."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from shapely.geometry import Polygon

from .evidence import polygon_parts

__all__ = ["cut_roads_at_walls"]


def cut_roads_at_walls(cells: _t.Sequence, roles: _t.Collection[str], body,
                       min_area_m2: float, grow_m: float = 0.0
                       ) -> tuple[list, dict[str, float]]:
    """``cells`` with every cell of ``roles`` cut out of ``body`` (the plan of
    the runway-end walled plates, ``airport/walled_plate.body_plan``, and of
    the walls; ``None``: none) grown by ``grow_m``, the identity snap's
    margin: the remainder ends at the body's edge on its own profile; parts
    under ``min_area_m2`` dropped, the ids re-numbered (they are positional).
    Returns the cells and ``{plate_cut_cells, plate_cut_m2}``."""
    if body is None:
        return list(cells), {}
    stats = {"plate_cut_cells": 0, "plate_cut_m2": 0.0}
    body = body.buffer(grow_m, join_style="mitre") if grow_m > 0.0 else body
    out = []
    for c in cells:
        if c.role not in roles:
            out.append(c)
            continue
        poly = Polygon(c.ring, c.holes)
        poly = poly if poly.is_valid else poly.buffer(0.0)
        if not poly.intersects(body):
            out.append(c)
            continue
        kept = poly.difference(body)
        lost = poly.area - kept.area
        if lost <= 1e-6:
            out.append(c)
            continue
        stats["plate_cut_cells"] += 1
        stats["plate_cut_m2"] += lost
        k = 0
        for part in polygon_parts(kept):
            if part.area < min_area_m2:
                continue
            out.append(_dc.replace(
                c, ref=c.ref if k == 0 else f"{c.ref}#w{k}",
                ring=tuple(part.exterior.coords)[:-1],
                holes=tuple(tuple(h.coords)[:-1] for h in part.interiors)))
            k += 1
    stats["plate_cut_m2"] = round(stats["plate_cut_m2"], 1)
    return [_dc.replace(c, id=i) for i, c in enumerate(out)], stats

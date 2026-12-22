"""WHERE OUR PAVEMENT MEETS THE AUTHOR'S GROUND (owner RULINGS 2026-12-21b,
2026-12-21d; goal card author-ground-only-20261221 rules 2 and 3).

A pack's file states the ground its author shaped; the reader keeps it only
under his standing objects and ``[building_pad] author_object_pad_m`` round
them (``airport/authored_ground.at_standing_objects``): everywhere else the
ground and the open pavement are ours, graded from the runways' own
thresholds.  Where our aircraft pavement or a road comes to his edge, a
contact at his height joins them: the airport's one shift is chosen on these
contacts, and what no shift can reach moves the thresholds
(``constraints/authored_ground``).  The runway is ours inside his ground too.
Nothing here names an airport, a pack or a resource.
"""
from __future__ import annotations

import dataclasses as _dc

import shapely
from shapely.ops import unary_union

from ..geom.authored_ground import Shape
from ..geom.parts import line_parts
from ..law import Law
from ..model.planar import ROAD_ROLES
from .object_floor_cells import aircraft_pavement
from .reach_after_pads import aircraft_ground

__all__ = ["at_objects"]

#: two lines this near are one line (the file's own rounding)
_SAME_M = 0.1


def at_objects(airport, cells, law: Law, notes: list[str]):
    """``airport``'s authored ground with the runway of ``cells`` left to us
    (:attr:`Ground.ours`) and its contacts with our aircraft pavement and
    roads; a file that states no object outlines as it is."""
    g = airport.authored_ground
    if g.outlines is None:
        return g
    polys = [(c.role, shapely.make_valid(shapely.Polygon(c.ring, c.holes))) for c in cells]
    runway = unary_union([p for r, p in polys if r in ("runway", "runway_crossing")])
    roads = unary_union([p for r, p in polys if r in ROAD_ROLES])
    g = _dc.replace(g, ours=runway)
    own = unary_union([g.own(s) for s in g.ground()])
    paved = unary_union(aircraft_pavement(airport, cells, law, unary_union(
        [s.polygon for s in g.ground() if s.n not in g.added]))[0])
    if (reach := aircraft_ground(airport, law)) is not None:
        paved = paved.intersection(reach)
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    at = {"airside": paved.difference(unary_union([own, runway])),
          "road": roads.difference(unary_union([own, paved]))}
    n = max((s.n for s in g.shapes), default=-1)
    met: list[Shape] = []
    for meets, ground in at.items():
        edge = own.boundary.intersection(ground.buffer(_SAME_M))
        shapely.prepare(edge)
        for s in g.ground():
            if not edge.intersects(s.polygon):
                continue
            for ln in line_parts(shapely.line_merge(unary_union(line_parts(
                    g.own(s).boundary.intersection(edge.buffer(_SAME_M)))))):
                if ln.length > 2.0 * _SAME_M:
                    xy = shapely.get_coordinates(ln.segmentize(step))
                    n += 1
                    met.append(Shape("contact", s.structure, n, tuple(map(tuple, xy.tolist())),
                                     tuple(s.at(xy).tolist()), meets=meets))
    far = {k: sum(s.line.length for s in met if s.meets == k) for k in at}
    notes.append(f"author_ground_at_objects: {own.area:.0f} m2 of his ground; "
                 f"{far['airside']:.0f} m of contact with aircraft pavement, "
                 f"{far['road']:.0f} m with roads")
    return _dc.replace(g, shapes=(*g.shapes, *met))


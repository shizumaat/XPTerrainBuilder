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

from ..airport.road_ways import ribbon_half_width_m, road_ways
from ..geom.authored_ground import Shape
from ..geom.parts import line_parts, polygon_parts_with_area
from ..law import Law
from ..model.planar import ROAD_ROLES
from .object_floor_cells import aircraft_pavement

__all__ = ["at_objects"]

#: two lines this near are one line (the file's own rounding)
_SAME_M = 0.1


def at_objects(airport, cells, law: Law, notes: list[str]):
    """``airport``'s authored ground with the runway of ``cells`` left to us
    (:attr:`Ground.ours`) and the aircraft pavement off his objects, and its
    contacts with our aircraft pavement and roads; a file that states no object
    outlines as it is."""
    g = airport.authored_ground
    if g.outlines is None:
        return g
    polys = [(c.role, shapely.make_valid(shapely.Polygon(c.ring, c.holes))) for c in cells]
    runway = unary_union([p for r, p in polys if r in ("runway", "runway_crossing")])
    roads = unary_union([p for r, p in polys if r in ROAD_ROLES])
    # his ramps and roads run on over the apron: there the pavement is ours,
    # but at his standing objects (owner RULINGS 2026-12-21d)
    plan = unary_union([s.polygon for s in g.ground() if s.n not in g.added])
    near = unary_union(g.outlines).buffer(
        float(law.tables.structures.building_pad.author_object_pad_m), quad_segs=4)
    paved = unary_union(aircraft_pavement(airport, cells, law, plan.intersection(near))[0])
    g = _dc.replace(g, ours=unary_union([runway, paved.difference(unary_union(
        [near, *(s.polygon for s in g.ground() if s.n in g.added)]))]))
    # (areas only: with none of his ground kept the union has no boundary at all)
    own = shapely.MultiPolygon(polygon_parts_with_area(
        unary_union([g.own(s) for s in g.ground()])))
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    # (off his standing objects the pavement is ours to its edge: his ramp
    # there takes its height, never the other way)
    at = {"airside": paved.difference(unary_union([own, runway])).intersection(near),
          "road": roads.difference(unary_union([own, paved]))}
    # a wall stands only where his ground does, and never across a road of ours
    # (one beside it is no crossing; a mapped way that mints none opens nothing:
    # MEASURED KSLC, 8.7 m of a pit's wall); what runs along it meets nothing of his
    line = unary_union([s.line for s in g.of("wall")])
    across = [ln.buffer(h, cap_style="flat").intersection(p.buffer(2.0 * h))
              for w, ln in road_ways(airport.osm_ways)
              for h in [ribbon_half_width_m(w.tags, law)]
              for p in [ln.intersection(line)] if not p.is_empty]
    no_wall = unary_union([unary_union(across).intersection(roads), g.ours]).buffer(_SAME_M)
    n = max((s.n for s in g.shapes), default=-1)
    walls = [_dc.replace(s, n=(n := n + 1), pts=tuple(map(tuple, xy.tolist())),
                         z=tuple(s.at(xy).tolist()), z2=tuple(s.at(xy, second=True).tolist()))
             for s in g.of("wall") for ln in line_parts(s.line.difference(no_wall))
             if ln.length > 2.0 * _SAME_M for xy in [shapely.get_coordinates(ln)]]
    g = _dc.replace(g, shapes=(*(s for s in g.shapes if s.kind != "wall"), *walls))
    along = unary_union([s.line for s in walls]).buffer(2.0 * _SAME_M)
    at = {k: q.difference(along) for k, q in at.items()}
    met: list[Shape] = []
    for meets, ground in at.items():
        edge = own.boundary.intersection(ground.buffer(_SAME_M))
        shapely.prepare(edge)
        beside = edge.buffer(_SAME_M)
        for s in g.ground():
            if not edge.intersects(s.polygon):
                continue
            for ln in line_parts(shapely.line_merge(unary_union(line_parts(
                    shapely.MultiPolygon(polygon_parts_with_area(g.own(s))).boundary
                    .intersection(beside))))):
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


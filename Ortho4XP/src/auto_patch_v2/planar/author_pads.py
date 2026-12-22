"""THE AUTHOR'S GROUND AT HIS OBJECTS, THE OPEN PAVEMENT OURS (owner RULINGS
2026-12-21b; goal card author-ground-only-20261221 rules 2 and 3).

A pack's file states the ground its author shaped, his aircraft pavement
included.  On open aircraft pavement his heights are not used: it is graded
from the runways' own thresholds to his ground under a standing object and
``[building_pad] author_object_pad_m`` round it.  As far beside that pavement
the ground is ours too: with no object there nothing asks the pavement to meet
him, and the bank runs between the two.  Everywhere else, pavement no aircraft
reaches included, his ground is exact.  Where the two meet, and where a road
runs in, a contact at his height joins them: the airport's one shift is chosen
on these contacts, and what no shift can reach moves the thresholds
(``constraints/authored_ground``).
Nothing here names an airport, a pack or a resource.
"""
from __future__ import annotations

import dataclasses as _dc

import shapely
from shapely.ops import unary_union

from ..geom.authored_ground import Ground, Shape
from ..geom.parts import line_parts
from ..law import Law
from ..law.tables import role_cap
from ..model.planar import ROAD_ROLES
from .object_floor_cells import aircraft_pavement, taxi_routes
from .reach_after_pads import aircraft_ground

__all__ = ["at_objects"]

#: two lines this near are one line (the file's own rounding)
_SAME_M = 0.1


def at_objects(airport, cells, law: Law, notes: list[str]) -> Ground:
    """``airport``'s authored ground with the open pavement of ``cells`` left
    to us (:attr:`Ground.ours`) and its contacts with our pavement and roads;
    a file that states no object outlines as it is."""
    g = airport.authored_ground
    if g.outlines is None:
        return g
    polys = [(c.role, shapely.make_valid(shapely.Polygon(c.ring, c.holes))) for c in cells]
    paved = _open_pavement(airport, g, cells, law)
    runway = unary_union([p for r, p in polys if r in ("runway", "runway_crossing")])
    roads = unary_union([p for r, p in polys if r in ROAD_ROLES])
    reach = float(law.tables.structures.building_pad.author_object_pad_m)
    # a pad of ours holds as an object of his does, but for one that stands on
    # the pavement itself: that model stands on the pavement we grade
    ours = [p for s in g.ground() if s.n in g.added
            and 2.0 * (p := s.polygon).intersection(paved).area < p.area]
    held = unary_union([unary_union(list(g.outlines)).buffer(reach), *ours])
    g = _dc.replace(g, ours=unary_union([
        paved.buffer(reach, join_style="mitre").difference(held), runway]))
    own = unary_union([g.own(s) for s in g.ground()])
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
    notes.append(f"author_ground_at_objects: {own.area:.0f} m2 of his ground kept, "
                 f"{unary_union([s.polygon for s in g.ground()]).area - own.area:.0f} m2 of open "
                 f"pavement ours; {far['airside']:.0f} m of contact with aircraft pavement, "
                 f"{far['road']:.0f} m with roads")
    return _dc.replace(g, shapes=(*g.shapes, *met))


def _open_pavement(airport, g: Ground, cells, law: Law):
    """The aircraft pavement of ``cells``: the parts outside his ground that
    aircraft reach, and his own shapes on it that a taxi route crosses or a
    stand is on, or that such parts lie round.  A page of ``cells`` runs on into
    the car park behind a terminal; his ground parts the two (MEASURED KMRY:
    a page falling 6.6 m in 79 m behind the terminal was graded as apron)."""
    his = [(s, s.polygon) for s in g.ground() if s.n not in g.added]
    out = unary_union(aircraft_pavement(airport, cells, law, unary_union(
        [p for _s, p in his]))[0])
    cap = role_cap(law, "apron").longitudinal
    marks = unary_union([taxi_routes(airport), *(
        shapely.Point(s.xy) for s in getattr(airport, "startups", ()) or ())])
    near = out.buffer(_SAME_M)
    shapely.prepare(near)
    mine = []
    for s, p in his:
        rise, wide = max(s.z) - min(s.z), shapely.minimum_bounding_radius(p)
        if p.intersects(marks) or rise <= 2.0 * cap * wide and (
                2.0 * p.boundary.intersection(near).length > p.length):
            mine.append(p)
    whole = unary_union(aircraft_pavement(airport, cells, law, shapely.Polygon())[0])
    paved = unary_union([out, unary_union(mine).intersection(whole)])
    ground = aircraft_ground(airport, law)
    return paved if ground is None else paved.intersection(ground)

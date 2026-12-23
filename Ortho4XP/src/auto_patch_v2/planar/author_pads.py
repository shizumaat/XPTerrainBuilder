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

import numpy as np
import shapely
from shapely.ops import unary_union

from ..airport.road_ways import ribbon_half_width_m, road_ways
from ..geom.authored_ground import STEP_M, Shape
from ..geom.parts import hole_free_parts, line_parts, polygon_parts_with_area
from ..law import Law
from ..model.planar import ROAD_ROLES
from .object_floor_cells import aircraft_pavement

__all__ = ["at_objects", "up_to_walls"]

#: two lines this near are one line (the file's own rounding)
_SAME_M = 0.1


def up_to_walls(g, dem, level: float, notes: list[str]):
    """``g`` with its pads of ours (``Ground.added``) ended at the walls that
    stand on them (owner 2026-12-23: a wall model with a clear difference in
    height on its two sides is a retaining wall, the ground flush at the two
    levels on either side of it).  Beside each wall (``Ground.stood``), on the
    side where the pad ends nearer, no deeper than the wall is long: where the
    ground past the pad's edge -- his, another pad, else the survey -- stands
    more than ``level`` over the pad, what of the pad lies behind the wall is
    that ground's.  MEASURED KPHX: Terminal 4's road-level pad ran on 9 m
    behind its side walls, a trench along the apron."""
    shapes = g.ground()
    tree = shapely.STRtree([s.polygon for s in shapes])
    behind: dict[int, list] = {}
    for w in g.stood:
        a, b = np.array(w.ends)
        long = float(np.hypot(*(b - a)))
        u = (b - a) / long
        mid = 0.5 * (a + b)
        for i in tree.query(shapely.Point(mid), predicate="intersects"):
            s = shapes[int(i)]
            if s.n not in g.added:
                continue
            # (his edge steps: read all along the wall, not past its middle alone)
            at = [a + f * (b - a) for f in np.linspace(0.05, 0.95, 7)]
            ends = {}
            for side, n in ((0, np.array([-u[1], u[0]])), (1, np.array([u[1], -u[0]]))):
                off = [shapely.LineString([q, q + long * n]).difference(s.polygon) for q in at]
                ends[side] = (np.array([np.inf if r.is_empty else shapely.Point(q).distance(r)
                                        for q, r in zip(at, off, strict=True)]), n)
            far, n = min(ends.values(), key=lambda q: np.median(q[0]))
            if not 0.5 * w.thick < np.median(far) < np.inf:
                continue
            deep = float(far[np.isfinite(far)].max())
            past = np.array([q + (d + STEP_M) * n for q, d in zip(at, far, strict=True)
                             if np.isfinite(d)])
            his = g.height(past)
            over = float(np.median(np.where(np.isfinite(his), his, dem.z_many(*past.T))
                                   - s.at(past)))
            if over > level:
                face = [e + 0.5 * w.thick * n for e in (a - _SAME_M * u, b + _SAME_M * u)]
                behind.setdefault(s.n, []).append(shapely.Polygon(
                    [*face, *(e + deep * n for e in face[::-1])]))
                notes.append(f"authored_pad_behind_wall: {long:.1f} m of wall on pad {s.n} of "
                             f"structure {s.structure} at ({mid[0]:.1f}, {mid[1]:.1f}), "
                             f"{deep - 0.5 * w.thick:.1f} m behind it at the ground "
                             f"{over:+.2f} m over the pad")
    if not behind:
        return g
    top = max(s.n for s in g.shapes)
    out, added = [], set(g.added)
    for s in g.shapes:
        if s.n not in behind or s.kind not in ("pad", "floor"):
            out.append(s)
            continue
        added.discard(s.n)
        for k, q in enumerate(hole_free_parts(s.polygon.difference(
                unary_union(behind[s.n])), 1.0)):
            top += bool(k)
            xy = shapely.get_coordinates(q.exterior)[:-1]
            out.append(_dc.replace(s, n=top if k else s.n, pts=tuple(map(tuple, xy.tolist())),
                                   z=tuple(s.at(xy).tolist())))
            added.add(out[-1].n)
    return _dc.replace(g, shapes=tuple(out), added=frozenset(added))


def at_objects(airport, cells, law: Law, notes: list[str]):
    """``airport``'s authored ground with the runway of ``cells`` left to us
    (:attr:`Ground.ours`) and the aircraft pavement off his objects, and its
    contacts with our aircraft pavement and roads; a file that states no object
    outlines as it is."""
    g = airport.authored_ground
    if g.outlines is None:
        return g
    if g.stood:
        g = up_to_walls(g, airport.dem, float(
            law.tables.structures.tunnel.object.shell_rim_ground_m), notes)
    polys = [(c.role, shapely.make_valid(shapely.Polygon(c.ring, c.holes))) for c in cells]
    runway = unary_union([p for r, p in polys if r in ("runway", "runway_crossing")])
    # (nor is a cut of ours his: a pack that states no ground leaves the map's to us)
    cut = [p for c, (_r, p) in zip(cells, polys, strict=True) if c.kind == "structure"]
    roads = unary_union([p for r, p in polys if r in ROAD_ROLES])
    # his ramps and roads run on over the apron: there the pavement is ours,
    # but at his standing objects (owner RULINGS 2026-12-21d)
    plan = unary_union([s.polygon for s in g.ground() if s.n not in g.added])
    near = unary_union(g.outlines).buffer(
        float(law.tables.structures.building_pad.author_object_pad_m), quad_segs=4)
    paved = unary_union(aircraft_pavement(airport, cells, law, plan.intersection(near))[0])
    g = _dc.replace(g, ours=unary_union([runway, *cut, paved.difference(unary_union(
        [near, *(s.polygon for s in g.ground() if s.n in g.added)]))]))
    # (areas only: with none of his ground kept the union has no boundary at all)
    own = shapely.MultiPolygon(polygon_parts_with_area(
        unary_union([g.own(s) for s in g.ground()])))
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    # (off his standing objects the pavement is ours to its edge: his ramp
    # there takes its height, never the other way)
    at = {"airside": paved.difference(unary_union([own, runway])).intersection(near),
          "road": roads.difference(unary_union([own, paved]))}
    # a wall stands only where his ground does, and never across a road (one
    # beside it is no crossing); what runs along it meets nothing of his
    line = unary_union([s.line for s in g.of("wall")])
    across = [ln.buffer(h, cap_style="flat").intersection(p.buffer(2.0 * h))
              for w, ln in road_ways(airport.osm_ways)
              for h in [ribbon_half_width_m(w.tags, law)]
              for p in [ln.intersection(line)] if not p.is_empty]
    no_wall = unary_union([*across, g.ours]).buffer(_SAME_M)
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


"""WHERE OUR PAVEMENT MEETS THE AUTHOR'S GROUND (owner RULINGS 2026-12-21b,
2026-12-21d; goal card author-ground-only-20261221 rules 2 and 3).

A pack's file states the ground its author shaped; the reader keeps it only
under his standing objects and ``[building_pad] author_object_pad_m`` round
them (``airport/authored_ground.at_standing_objects``): everywhere else the
ground and the open pavement are ours, graded from the runways' own
thresholds.  Where our aircraft pavement or a road comes to his edge, a
contact at his height joins them: a road's where his surface there is one
(``Ground.on_road``), else an ANCHOR of the airside solve; the edge of a pad of ours
under his models is none (its level is our reading, not his: MEASURED KDFW, two
such pads 0.76 m apart held the apron between them).  The shifts are chosen
on the anchors, and what no shift can reach moves the thresholds
(``constraints/authored_ground``).  The runway is ours inside his ground too.
Nothing here names an airport, a pack or a resource.
"""
from __future__ import annotations

import dataclasses as _dc
import itertools

import numpy as np
import shapely
import shapely.affinity
from shapely.ops import unary_union

from ..airport.road_ways import low_roads, ribbon_half_width_m, road_ways
from ..airport.wall_sides import SideGround, sides_on_ground
from ..classify.rules import load_rules
from ..classify.sources import taxi_routes
from ..geom.authored_ground import SQUARE, Shape, outward
from ..geom.parts import areal_part, hole_free_parts, line_parts, polygon_parts_with_area
from ..geom.valid_area import valid_area
from ..law import Law
from ..law.tables import storey_m
from ..model.planar import ROAD_ROLES
from ..model.wall_reach import wall_reach_m
from .object_floor_cells import aircraft_pavement, lies_over

__all__ = ["at_objects"]

#: two lines this near are one line (the file's own rounding)
_SAME_M = 0.1
#: our pavement drawn on under the end of a bridge reaches no further than this (m)
_LAP_M = 15.0


def _at_walls(g, airport, cells, law: Law, level: float, notes: list[str]):
    """The stretches of ``g``'s walls that hold ground (``Ground.retaining``).
    Each is counted by its case, and the ones nothing beside them decides are
    listed by place."""
    own = unary_union([s.polygon for s in g.ground()])
    lane = float(law.tables.emit.road_profile.lane_width_m)
    rails = road_ways(airport.osm_ways, load_rules().osm_roads.railways)
    at = shapely.STRtree([p for w in g.stood for p in w.pieces])
    roads = [(ln, ln.buffer(half, cap_style="flat").difference(own)) for ln, half in (
        *low_roads(airport.osm_ways, law), *((ln, 0.5 * lane) for _w, ln in rails))
        if len(at.query(ln, predicate="dwithin", distance=max(
            wall_reach_m(w.height_m) for w in g.stood)))]
    ground = [SideGround("author", s.polygon, s.at, s.n in g.added) for s in g.ground()] + [
        SideGround("airside", p) for p in aircraft_pavement(airport, cells, law, own)[0]] + [
        SideGround("road", p, line=ln) for ln, p in roads if p.area > 0.0]
    walls, rows = sides_on_ground(g.stood, ground, airport.dem, level, 0.5 * float(
        law.tables.structures.tunnel.object.wall_face_max_thickness_m))
    to_ll = airport.frame.transformers()[1]
    total: dict[str, float] = {}
    for case, m, xy, top, hi, lo in rows:
        total[case] = total.get(case, 0.0) + m
        if case in ("undecided", "crossed"):
            notes.append(f"authored_wall_{case}: {m:.1f} m at " + "{:.6f},{:.6f}".format(
                *to_ll(*xy)) + f", its top at {top:.2f}, the ground beside it at {hi:.2f} and "
                f"{lo:.2f}: no step there")
    notes.append("authored_walls: " + ", ".join(
        f"{case} {m:.0f} m" for case, m in sorted(total.items())))
    return walls


def _pads_ended(g, notes: list[str], level: float, thick: float):
    """``g`` with its pads of ours ended at the walls that hold ground: a pad
    stays on the side of a wall whose level is the nearer to its own, the lower
    one going on under the wall to its upper face (the step is in the wall,
    never in front of it).  And at a road the pack draws lower than the pad
    (``Ground.limits``): the model stands over the road, not on the ground there
    (MEASURED KPHX 33.434818,-112.001239: 1.9-2.4 m of ground on the road under
    a pier).  The end of a bridge of its structure more than ``level`` over it holds
    ground too, ``thick`` wide, behind it and between it and the next: what stands
    there is a foot of the bridge, no floor (MEASURED KPHX 33.436260,-111.991679: a
    pad 1.5 m wide, 6 m down beside the road)."""
    limits, walls, buried = g.limits(), g.retaining, 0.0
    ends = {k: [e for e in g.bridge_ends if e.structure == k] for k in {
        e.structure for e in g.bridge_ends}}
    over = shapely.STRtree([q.polygon for q in limits])
    n, out, added = max(s.n for s in g.shapes), [], set(g.added)
    roads = set(g.roads)
    for s in g.shapes:
        if s.n not in g.added or not s.z:
            out.append(s)
            continue
        z, here = np.mean(s.z), s.polygon.buffer(_SAME_M)
        off = [limits[i].polygon for i in over.query(s.polygon, predicate="intersects").tolist()
               if min(limits[i].z2) < z]
        buried += unary_union(off).intersection(s.polygon).area
        under = [s.polygon]
        for w in walls:
            if abs(z - np.mean([t[1] for t in w.top_profile])) < abs(
                    z - np.mean([t[1] for t in w.foot_profile])):
                off.append(shapely.union(w.poly, w.lower))
                continue
            off.append(w.upper)
            if 2.0 * w.lower_face.intersection(here).length > w.lower_face.length:
                under.append(w.poly)
        over_it = [e for e in ends.get(s.structure, ()) if min(e.z) - z > level]
        off += [_below(e, *q) for e in over_it for q in ((thick,), (-_LAP_M, thick))]
        off.append(_between(over_it, thick))
        cut = unary_union(under).difference(unary_union(off))
        if cut.symmetric_difference(s.polygon).area < 1e-6:
            out.append(s)
            continue
        added.discard(s.n)
        for k, q in enumerate(hole_free_parts(cut, 1.0)):
            n += bool(k)
            xy = shapely.get_coordinates(q.exterior)[:-1]
            out.append(_dc.replace(s, n=n if k else s.n, pts=tuple(map(tuple, xy.tolist())),
                                   z=tuple(s.at(xy).tolist()), z2=tuple(
                                       s.at(xy, second=True).tolist()) if s.z2 else ()))
            added.add(out[-1].n)
            if s.n in g.roads:
                roads.add(out[-1].n)
    if buried:
        notes.append(f"authored_pad_over_road: {buried:.0f} m2 of our pads left to the lower "
                     f"road the pack draws under the model")
    return _dc.replace(g, shapes=tuple(out), added=frozenset(added), roads=frozenset(roads))


def _street_margins(g, airport, law: Law, notes: list[str]):
    """The margin round the models on a level of his that a mapped road takes: it
    runs beside them, into none, a storey under that level.  To their outline
    the ground there is the road's (MEASURED KPHX 33.435025,-112.031408: a street
    1 m inside the margin of a station's slab, 6.4 m up with it)."""
    lies = lies_over(airport, g, law)
    his = [s for s in g.ground() if s.structure in lies and s.n not in g.added
           and not g.on_road(s)]
    tree, slabs = shapely.STRtree([s.polygon for s in his]), shapely.STRtree(list(g.outlines))
    out = []
    for ln, half in low_roads(airport.osm_ways, law):
        ribbon = ln.buffer(half, cap_style="flat")
        # (the models the strip meets, not each pad's whole: KDFW stood here for minutes)
        met = slabs.geometries[slabs.query(ribbon, predicate="intersects")]
        inside = met[shapely.intersects(met, ln)]
        for s in (his[int(i)] for i in tree.query(ribbon, predicate="intersects")):
            for q in () if shapely.intersects(inside, s.polygon).any() \
                    else polygon_parts_with_area(
                        ribbon.intersection(s.polygon).difference(unary_union(met))):
                xy = shapely.get_coordinates(q)
                up = float(np.median(
                    s.at(xy) + lies[s.structure] - airport.dem.z_many(*xy.T)))
                if up > storey_m(law):
                    out.append(q)
                    c = q.representative_point()
                    at = airport.frame.transformers()[1](c.x, c.y)
                    notes.append(f"authored_road_beside: {q.area:.0f} m2 of road beside the models "
                                 f"on {s.kind} {s.n} of structure {s.structure} at {at[0]:.6f},"
                                 f"{at[1]:.6f}, {up:.2f} m under it")
    return unary_union(out)


def at_objects(airport, cells, law: Law, notes: list[str]):
    """``airport``'s authored ground with the runway of ``cells`` left to us
    (:attr:`Ground.ours`) and the aircraft pavement off his objects, and its
    contacts with our aircraft pavement and roads; a file that states no object
    outlines as it is."""
    g = airport.authored_ground
    if g.outlines is None:
        return g
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    if g.stood:
        g = _dc.replace(g, retaining=_at_walls(g, airport, cells, law, level, notes))
    thick = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    g = _pads_ended(g, notes, level, thick)
    polys = [(c.role, shapely.make_valid(shapely.Polygon(c.ring, c.holes))) for c in cells]
    was = g.added
    roads = unary_union([p for r, p in polys if r in ROAD_ROLES])
    g = _abutments(g, unary_union([p for r, p in polys if r not in ROAD_ROLES]), roads, law, notes)
    runway = unary_union([p for r, p in polys if r in ("runway", "runway_crossing")])
    # his ramps and roads run on over the apron: there the pavement is ours,
    # but at his standing objects (owner RULINGS 2026-12-21d) and in a cut of his,
    # which goes down through it (MEASURED KPHX 33.436280,-111.998000: the apron
    # drawn over a garage's ramp took its floor, 6 m of apron over it)
    plan = unary_union([s.polygon for s in g.ground() if s.n not in g.added])
    near = unary_union([*g.outlines, *(s.line for s in g.bridge_ends)]).buffer(
        float(law.tables.structures.building_pad.author_object_pad_m), quad_segs=4)
    # (a strip of the apron's drawing past his walls is his ground: MEASURED KPHX
    # 33.434829,-111.992797, a bank 1.9 m under the pavement laid over it)
    paved = unary_union(aircraft_pavement(
        airport, cells, law, plan.intersection(near), plan, thick)[0])
    # (a pad of ours under a model alone is the pavement's round it, never open
    # ground's: there the model follows its ground.  MEASURED KPHX 33.433672,-112.033161:
    # cars parked on a lot, the lot up to 1.4 m up under them; KMRY 36.591420,-121.856698:
    # the arrestor bed, pavement along 78 % of its edge; owner RULINGS 2026-12-24c)
    alone, beside = g.alone(), paved.buffer(_SAME_M)
    g = _dc.replace(g, shapes=tuple(
        s for s in g.shapes if s.n not in g.added or s.structure not in alone or 2.0
        * s.polygon.boundary.intersection(beside).length > s.polygon.length))
    # (so does a ramp of his between his models' walls that no aircraft crosses:
    # MEASURED KPHX 33.434554,-112.006729, a road of his down between two walls under
    # an apron's outline; owner RULINGS 2026-12-24b)
    marks = shapely.STRtree([*taxi_routes(airport).geoms, *(
        shapely.Point(q.xy) for q in airport.startups)])
    through = [s.polygon for s in g.ground() if s.cls == "cut" or s.n in g.added or (
        s.key in g.between and s.cls in ("ramp", "road strip")
        and not len(marks.query(s.polygon, predicate="intersects")))]
    g = _dc.replace(g, ours=unary_union([runway, paved.difference(unary_union([near, *through]))]))
    # (areas only: with none of his ground kept the union has no boundary at all)
    own = shapely.MultiPolygon(polygon_parts_with_area(
        unary_union([g.own(s) for s in g.ground()])))
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    # (off his standing objects the pavement is ours to its edge: his ramp
    # there takes its height, never the other way)
    # (nor is what lies under the end of a bridge: the taxiway is on the deck)
    under = [_below(e, _LAP_M, thick) for e in g.bridge_ends]
    # (a pad of ours under his models has its edge where our reading ends it, past
    # his objects: there it meets the pavement)
    # (an area only: MEASURED KPDX, GEOS refused the next overlay on what this left)
    open_ = valid_area(paved.difference(unary_union([own, runway, *under])))
    at = {"airside": open_.intersection(near), "pad": open_,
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
            if meets != "road" and (meets == "pad") != (s.n in was) or \
                    not edge.intersects(s.polygon):
                continue
            for ln in line_parts(shapely.line_merge(unary_union(line_parts(
                    shapely.MultiPolygon(polygon_parts_with_area(g.own(s))).boundary
                    .intersection(beside))))):
                if ln.length > 2.0 * _SAME_M:
                    xy = shapely.get_coordinates(ln.segmentize(step))
                    n += 1
                    met.append(Shape("contact", s.structure, n, tuple(map(tuple, xy.tolist())),
                                     tuple(s.at(xy).tolist()),
                                     meets="road" if g.on_road(s, xy) else meets))
    far = {k: sum(s.line.length for s in met if s.meets == k) for k in at}
    notes.append(f"author_ground_at_objects: {own.area:.0f} m2 of his ground; "
                 f"{far['airside']:.0f} m of contact with aircraft pavement, "
                 f"{far['road']:.0f} m with roads")
    g = _dc.replace(g, shapes=(*g.shapes, *met))
    if (street := _street_margins(g, airport, law, notes)).is_empty:
        return g
    on = street.buffer(_SAME_M)
    return _dc.replace(g, ours=unary_union([g.ours, street]), shapes=tuple(
        s for s in g.shapes if s.kind != "contact" or s.meets != "road" or
        2.0 * s.line.intersection(on).length < s.line.length))


def _between(ends, off: float):
    """The gaps between bridges that end side by side, facing alike: along the
    line from one end to the next, and ``off`` past the corners, behind the line of
    either end alone (beside a deck the ground is at its feet)."""
    out = []
    for a, b in itertools.combinations(ends, 2):
        way = shapely.shortest_line(a.line, b.line)
        if way.length < 2.0 * _LAP_M and outward(a.pts, a.low) @ outward(b.pts, b.low) > SQUARE:
            behind = unary_union([_below(e, -_LAP_M, way.length + off) for e in (a, b)])
            out += [way.buffer(off, cap_style="square").intersection(behind),
                    way.buffer(_LAP_M, cap_style="flat").intersection(behind)]
    return unary_union(out)


def _below(end: Shape, width: float, beside: float = 0.0):
    """The plan ``width`` wide under the deck along the ``end`` of his bridge
    (negative: outside it), and ``beside`` past its corners."""
    far = 1.0 + 2.0 * beside / end.line.length
    return shapely.affinity.scale(end.line, far, far).buffer(
        width if end.low == "left" else -width, single_sided=True, join_style="mitre")


def _abutments(g, aircraft, roads, law: Law, notes: list[str]):
    """``g`` with the ground his bridges end on (:attr:`Ground.bridge_ends`;
    contract C4): along each end a face at the deck's height that falls away
    under the deck, so our pavement meets the deck there as it meets any ground
    of his: the ``aircraft`` pavement, or the ``roads`` where a road alone runs over.
    It takes what of it runs on under the deck over no pad of ours (the face at the
    end keeps that one's level behind it), and outside it a gap to the pavement no
    wider than the object pad.  His own ground there stays (its height against the
    deck's is noted)."""
    deep = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    fall = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    reach = float(law.tables.structures.building_pad.author_object_pad_m)
    kinds = {"road": areal_part(roads), "": areal_part(aircraft)}
    his = unary_union([s.polygon for s in g.ground() if s.n not in g.added])
    ours = unary_union([s.polygon for s in g.ground() if s.n in g.added])
    n, new = max([s.n for s in (*g.shapes, *g.bridge_ends)], default=-1), []
    for e in g.bridge_ends:
        face, out, paving = _below(e, deep), _below(e, -reach), kinds[e.meets]
        over = paving.intersection(_below(e, _LAP_M)).difference(ours)
        inside = unary_union([face, *(
            q for q in polygon_parts_with_area(over) if q.dwithin(face, _SAME_M))])
        gap = unary_union([face, paving.intersection(e.line.buffer(2.0 * reach))])
        gap = gap.buffer(0.5 * reach, join_style="mitre").buffer(-0.5 * reach, join_style="mitre")
        gap = areal_part(gap.intersection(out)).difference(paving)
        for plan, drop in ((inside, fall), (gap, 0.0)):
            plan = areal_part(plan)
            plain = plan.buffer(-_SAME_M, join_style="mitre").buffer(_SAME_M, join_style="mitre")
            for q in polygon_parts_with_area(areal_part(plain.intersection(plan)).difference(his)):
                if not q.dwithin(e.line, _SAME_M):
                    continue
                xy = shapely.get_coordinates(q.exterior)[:-1]
                far = shapely.distance(shapely.points(xy), e.line)
                n += 1
                new.append(Shape("floor", e.structure, n, tuple(map(tuple, xy.tolist())), tuple(
                    (e.at(xy) - drop * np.minimum(far / deep, 1.0)).round(3).tolist())))
        on = shapely.get_coordinates(e.line)
        for s in g.ground():
            at = on[shapely.dwithin(s.polygon, shapely.points(on), _SAME_M)]
            if s.n not in g.added and len(at):
                notes.append(f"author_bridge_end: his ground {s.kind} {s.n} stands "
                             f"{np.median(s.at(at) - e.at(at)):+.2f} m from the deck there")
    if new:
        notes.append(f"author_bridge_end: {len(g.bridge_ends)} end(s) of his bridges, "
                     f"{sum(s.polygon.area for s in new):.0f} m2 of ground under them")
    return _dc.replace(g, shapes=(*new, *g.shapes), added=g.added | {s.n for s in new})

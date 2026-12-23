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
import itertools

import numpy as np
import shapely
import shapely.affinity
from shapely.ops import unary_union

from ..airport.road_ways import ribbon_half_width_m, road_ways
from ..geom.authored_ground import STEP_M, Shape
from ..geom.parts import areal_part, hole_free_parts, line_parts, polygon_parts_with_area
from ..geom.rotated_rect import rotated_rectangle
from ..law import Law
from ..law.tables import storey_m
from ..model.planar import ROAD_ROLES
from .object_floor_cells import aircraft_pavement, low_roads

__all__ = ["at_objects"]

#: two lines this near are one line (the file's own rounding)
_SAME_M = 0.1
#: our pavement drawn on under the end of a bridge reaches no further than this (m)
_LAP_M = 15.0


def _up_to_walls(g, dem, level: float, notes: list[str]):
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


def _beside_walls(g, polys: list, law: Law, notes: list[str]):
    """``g`` with the ground on either side of the walls that hold ground back
    in a pack that states none (``StoodWall.sides``): the wall as a line of his,
    its top and its foot, and beside it our ground flush at each level, out to
    where the survey has it.  Our cells (``polys``) and the ground there already
    keep their own height: the wall then stands at their edge."""
    walls = [w for w in g.stood if w.sides]
    if not walls:
        return g
    least = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    taken = [*polys, *(s.polygon for s in g.ground())]
    tree = shapely.STRtree(taken)
    n, new, added, bare = max((s.n for s in g.shapes), default=-1), [], [], 0
    for w in walls:
        z = np.array(w.sides)
        line = shapely.LineString(shapely.line_interpolate_point(
            shapely.LineString(w.ends), np.linspace(0.0, 1.0, len(z)), normalized=True))
        both = line.buffer(w.reach, cap_style="flat")
        room = both.difference(unary_union([
            *(taken[i] for i in tree.query(both, predicate="intersects")),
            *(s.polygon for s in added if s.polygon.intersects(both))]))
        his = len(added)
        for side, width in ((0, w.reach), (1, -w.reach)):
            strip = line.buffer(width, single_sided=True, join_style="mitre").intersection(room)
            for q in polygon_parts_with_area(areal_part(strip), least * least):
                if not q.dwithin(line, _SAME_M):
                    continue
                xy = shapely.get_coordinates(q.exterior.segmentize(least))[:-1]
                n += 1
                added.append(Shape("floor", w.structure, n, tuple(map(tuple, xy.tolist())), tuple(
                    np.interp(shapely.line_locate_point(line, shapely.points(xy), normalized=True),
                              np.linspace(0.0, 1.0, len(z)), z[:, side]).round(3).tolist())))
        if len(added) == his:
            bare += 1
            continue
        n += 1
        new.append(Shape("wall", w.structure, n, tuple(line.coords), tuple(z.max(axis=1).tolist()),
                         tuple(z.min(axis=1).tolist()),
                         low="left" if z[0, 0] < z[0, 1] else "right"))
    notes.append(f"author_wall_ground: {sum(s.line.length for s in new):.0f} m of wall in his "
                 f"models with ground of ours at its two levels, "
                 f"{sum(s.polygon.area for s in added):.0f} m2; {bare} wall(s) with none free")
    return _dc.replace(g, shapes=(*g.shapes, *added, *new), added=g.added | {s.n for s in added})


def at_cuts(airport, floors, notes: list[str]):
    """``airport``'s authored ground, read off his models, with every group whose
    model has its cut among ``floors`` held at the height the cut was laid at
    (``Ground.held``).  A group with two such cuts goes with the larger."""
    g = airport.authored_ground
    at = {(p.dsf, r): p for p in g.placed for r in p.rows}
    who = {i: at.get((d, r)) for d, r, i in g.sunk}
    held: dict[int, float] = {}
    for f in sorted(floors, key=lambda f: -f.footprint.area):
        for i, _path, zero in f.seats:
            p = who.get(i)
            if p is None:
                continue
            by = round(float(zero) - p.z, 3)
            if abs(held.setdefault(p.group, by) - by) > STEP_M:
                notes.append(f"author_cut_apart: {p.name} at {p.lat:.6f},{p.lon:.6f} stands "
                             f"{held[p.group] - by:+.2f} m off its cut, with the larger one "
                             f"of its group")
    if held:
        notes.append(f"author_cuts: {len(held)} group(s) of his models held at their own cut: "
                     + ", ".join(f"{k} {v:+.2f} m" for k, v in sorted(held.items())))
    return _dc.replace(g, held=held)


def _on_roads(g, roads, dem, storey: float) -> frozenset:
    """The pads of ours on a road level: one of ``roads`` runs on them and the
    survey at their edge is a ``storey`` up, or they are at the level of such a
    pad of their structure: one floor (KPHX: his walls cut Terminal 4's road
    level into some thirty pads, a road on ten; the road under pier B1 is at
    the apron's level)."""
    ours = [s for s in g.ground() if s.n in g.added]
    tree = shapely.STRtree(roads)
    down = [s for s in ours if len(tree.query(s.polygon, predicate="intersects")) and (
        dem.z_many(*(xy := shapely.get_coordinates(s.polygon.exterior.segmentize(_LAP_M))).T)
        - s.at(xy)).max() >= storey]
    return frozenset(s.n for s in ours for q in down if q.structure == s.structure and abs(
        np.mean(q.z) - np.mean(s.z)) <= STEP_M)


def at_objects(airport, cells, law: Law, notes: list[str]):
    """``airport``'s authored ground with the runway of ``cells`` left to us
    (:attr:`Ground.ours`) and the aircraft pavement off his objects, and its
    contacts with our aircraft pavement and roads; a file that states no object
    outlines as it is."""
    g = airport.authored_ground
    if g.outlines is None:
        return g
    if g.stood:
        g = _up_to_walls(g, airport.dem, float(
            law.tables.structures.tunnel.object.shell_rim_ground_m), notes)
    g = _dc.replace(g, roads=_on_roads(
        g, [ln for ln, _half in low_roads(airport, law)], airport.dem, storey_m(law)))
    polys = [(c.role, shapely.make_valid(shapely.Polygon(c.ring, c.holes))) for c in cells]
    g = _beside_walls(g, [p for _r, p in polys], law, notes)
    was = g.added
    g = _abutments(g, unary_union([p for r, p in polys if r not in ROAD_ROLES]), law, notes)
    runway = unary_union([p for r, p in polys if r in ("runway", "runway_crossing")])
    # (nor is a cut of ours his: a pack that states no ground leaves the map's to us)
    cut = [p for c, (_r, p) in zip(cells, polys, strict=True) if c.kind == "structure"]
    roads = unary_union([p for r, p in polys if r in ROAD_ROLES])
    # his ramps and roads run on over the apron: there the pavement is ours,
    # but at his standing objects (owner RULINGS 2026-12-21d)
    plan = unary_union([s.polygon for s in g.ground() if s.n not in g.added])
    near = unary_union([*g.outlines, *(s.line for s in g.bridge_ends)]).buffer(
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
    # (nor is what lies under the end of a bridge: the taxiway is on the deck;
    # nor does a pad of ours down there hold what meets the face at the end, or
    # runs from one end to the next)
    thick = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    under = [_below(e, _LAP_M, thick) for e in g.bridge_ends]
    free = unary_union([_between(g.bridge_ends, thick), *(
        s.polygon.buffer(_SAME_M) for s in g.shapes if s.n in g.added - was)])
    at = {"airside": paved.difference(unary_union([own, runway, *under])).intersection(near),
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
                    .intersection(beside)
                    .difference(free if s.n in was else shapely.Point()))))):
                if ln.length > 2.0 * _SAME_M:
                    xy = shapely.get_coordinates(ln.segmentize(step))
                    n += 1
                    met.append(Shape("contact", s.structure, n, tuple(map(tuple, xy.tolist())),
                                     tuple(s.at(xy).tolist()), meets=meets))
    # where a cut of ours takes the ground under the end of a bridge of his no
    # face of it is left to meet: the pavement meets the deck itself (MEASURED
    # CYYZ: 1.4 m over it)
    over = unary_union(cut).buffer(_SAME_M)
    for e in g.bridge_ends if cut else ():
        has = unary_union([s.line.buffer(2.0 * _SAME_M) for s in met if s.meets == "airside"])
        for ln in line_parts(e.line.intersection(over).intersection(
                at["airside"].buffer(_SAME_M)).difference(has)):
            if ln.length > 2.0 * _SAME_M:
                xy = shapely.get_coordinates(ln.segmentize(step))
                n += 1
                met.append(Shape("contact", e.structure, n, tuple(map(tuple, xy.tolist())),
                                 tuple(e.at(xy).tolist()), meets="airside"))
    far = {k: sum(s.line.length for s in met if s.meets == k) for k in at}
    notes.append(f"author_ground_at_objects: {own.area:.0f} m2 of his ground; "
                 f"{far['airside']:.0f} m of contact with aircraft pavement, "
                 f"{far['road']:.0f} m with roads")
    return _dc.replace(g, shapes=(*g.shapes, *met))


def _between(ends, off: float):
    """The gaps between bridges of one structure that end side by side: along the
    line from one end to the next, and ``off`` past the corners."""
    out = []
    for a, b in itertools.combinations(ends, 2):
        way = shapely.shortest_line(a.line, b.line)
        whole = shapely.LineString([p for e in (a, b) for p in shapely.get_coordinates(e.line)])
        if a.structure == b.structure and way.length < 2.0 * _LAP_M and (
                rotated_rectangle(whole).buffer(-0.5 * off).is_empty):
            out += [way.buffer(off, cap_style="square"), way.buffer(_LAP_M, cap_style="flat")]
    return unary_union(out)


def _below(end: Shape, width: float, beside: float = 0.0):
    """The plan ``width`` wide under the deck along the ``end`` of his bridge
    (negative: outside it), and ``beside`` past its corners."""
    far = 1.0 + 2.0 * beside / end.line.length
    return shapely.affinity.scale(end.line, far, far).buffer(
        width if end.low == "left" else -width, single_sided=True, join_style="mitre")


def _abutments(g, paving, law: Law, notes: list[str]):
    """``g`` with the ground his bridges end on (:attr:`Ground.bridge_ends`;
    contract C4): along each end a face at the deck's height that falls away
    under the deck, so our pavement meets the deck there as it meets any ground
    of his.  It takes what of ``paving`` runs on under the deck over no pad of ours
    (the face at the end keeps that one's level behind it), and outside it
    a gap to the pavement no wider than the object pad and what a pad of ours
    under his models takes of the pavement past the end.  His own ground there
    stays (its height against the deck's is noted)."""
    deep = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    fall = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    reach = float(law.tables.structures.building_pad.author_object_pad_m)
    paving = areal_part(paving)
    his = unary_union([s.polygon for s in g.ground() if s.n not in g.added])
    ours = unary_union([s.polygon for s in g.ground() if s.n in g.added])
    n, new = max([s.n for s in (*g.shapes, *g.bridge_ends)], default=-1), []
    for e in g.bridge_ends:
        face, out = _below(e, deep), _below(e, -reach)
        # (half way to its other end: MEASURED CYYZ, a deck 15 m long)
        far = min([e.line.distance(o.line) for o in g.bridge_ends
                   if o.structure == e.structure and o.n != e.n
                   and shapely.intersects(_below(e, 2.0 * _LAP_M), o.line)] or [2.0 * _LAP_M])
        over = paving.intersection(_below(e, min(_LAP_M, max(0.5 * far, deep)))).difference(ours)
        inside = unary_union([face, *(
            q for q in polygon_parts_with_area(over) if q.dwithin(face, _SAME_M))])
        gap = unary_union([face, paving.intersection(e.line.buffer(2.0 * reach))])
        gap = gap.buffer(0.5 * reach, join_style="mitre").buffer(-0.5 * reach, join_style="mitre")
        gap = unary_union([areal_part(gap.intersection(out)).difference(paving),
                           areal_part(ours.intersection(paving)).intersection(_below(e, -_LAP_M))])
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

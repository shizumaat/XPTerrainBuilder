"""THE OBJECT FLOOR AS CELLS (#1903, owner 2026-11-06T00:07Z; reader
``airport/object_floor``): each trench object's floor footprint enters the
map as ONE cut face (role ``tunnel_trench``, ref ``object_floor:<id>``), its
ring densified every ``tunnel.object.wall_sample_m`` so the ring carries the
floor's own profile, and a VOID band (role ``retaining_wall``, ref
``object_floor_wall:<id>``, never a surface) half a
``wall_face_max_thickness_m`` wide around it: the floor's ring and the rim
are two rings, and the mesh makes the wall between them where the pack's
own walls stand.

A CONCAVE CUT SHELL's footprint (``ObjectFloor.kind == "shell"``, #1883
round 3 A5) is cut into one face per PLANE of the shell
(``geom/plane_groups``: its faces meeting without a crease of more than
``crease_deg`` or a step of more than ``hollow_m``, and neighbours lying
within ``floor_plane_fit_m`` of one plane): a planar ring is reproduced
exactly by the mesh's harmonic interior, so the faces carry the shell's
floor, banks and lips, never a membrane spanned over them.  A face that is
one plane carries its corners only (owner 2026-12-16T19:52Z "simpler
creation"; RULINGS 2026-10-08e (B)): a vertex on a straight edge of a
plane adds nothing the mesh does not already make; only a face that is
NOT one plane is densified every ``wall_sample_m``.  A floor
that owns no ground (A4: a shallower one inside a deeper; a hidden shell,
2026-11-06d (1)) enters no cell.

The footprint is SENIOR to every other structure cell over it — the
object's floor owns the ground inside its footprint, so a mapped bore's
ramp or another reader's trench is trimmed back to the footprint's rim
(the single derivation site of "who owns the ground here").  It cuts the
pavement like every structure (the knife), never the runway family.
"""
from __future__ import annotations

import collections
import dataclasses as _dc
import typing as _t

import numpy as np
import shapely
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from shapely.ops import substring, unary_union

from ..airport.dem import by_walls
from ..airport.object_floor import (
    FLOOR_REF,
    FLOOR_WALL_REF,
    SHELL,
    ObjectFloor,
    floor_portals,
    owns_ground,
    read_object_floors,
)
from ..airport.road_ways import low_roads
from ..airport.runway_strip import strip_band
from ..classify.roles import Cell
from ..classify.rules import load_rules
from ..geom.authored_ground import NEAR_M, PAD_ROLE, ROLE_OF, STEP_M, ground_fit, on_triangles
from ..geom.fixed_overlay import fixed_difference
from ..geom.parts import areal_part, densified_parts, line_parts, polygon_parts_with_area
from ..geom.plane_groups import plane_fit_m, plane_groups
from ..geom.valid_area import valid_area
from ..geom.vector import unit_vector
from ..law.tables import ground_fit_figures, is_rigid_role, road_terrain_cap, role_side, storey_m
from ..model.deck_withheld import FILL_REACH_M, withheld
from ..model.stage_one import deriving
from ..model.structures import AUTHORED, UNDER_ROAD
from .cell_knife import knife_cells
from .deck_carve import end_walls
from .floor_decks import floor_decks
from .structure_approach import approach
from .wall_bodies import (
    RIM_M,
    Surface,
    WallBodies,
    buried_feet,
    read,
    stated_faces,
)

__all__ = ["add_object_floor_cells", "aircraft_pavement", "authored_ground_cells",
           "decks_frame_off", "floor_mouths", "lies_over", "not_floors",
           "object_floor_stage", "pit_group"]

_RUNWAY_FAMILY = ("runway", "runway_crossing")
#: a ring vertex this near (m) the line through its neighbours stands ON
#: it: the floor's triangulation samples its ring on its straight edges
#: exactly, and a coordinate carries ~1e-12 m of rounding
_ON_LINE_M = 1e-6
#: two lines of the authored file this near are one line: wider than the
#: file's own rounding, far under its least wall
_SAME_M = 0.1
#: a tile of :func:`_near` has no more corners than this
_TILE_CORNERS = 1000


#: what is left of a cell of ours beside his ground, no smaller, is drawn there (m2)
_LEAST_M2 = 0.05


def _parts(geom) -> list:
    """The Polygons of ``geom`` over a quarter square metre."""
    return polygon_parts_with_area(geom, 0.25)


def add_object_floor_cells(floors: _t.Sequence[ObjectFloor], law, new_cells: list, footprints: list,
                           hull_knives: list, keepouts: list, cells, polys,
                           notes: list[str]) -> int:
    """Append every object floor's cut face and void band to ``new_cells``
    (``(role, ref, polygon, owner id)``), its outer outline to the knives
    and keep-outs, and trim every structure cell already there to it.  A face
    of the ground a pack ships is in the map (:func:`authored_ground_cells`):
    it trims alone.  Returns how many floors entered the map."""
    if not floors:
        return 0
    ob = law.tables.structures.tunnel.object
    band_m = 0.5 * float(ob.wall_face_max_thickness_m)
    runway = unary_union([p for p, c in zip(polys, cells, strict=False)
                          if c.role in _RUNWAY_FAMILY])
    n = 0
    for fl in floors:
        if not owns_ground(fl):
            notes.append(f"{fl.id}: hidden, it leaves the terrain solve — no cell (2026-11-06d)"
                         if fl.hidden else
                         f"{fl.id}: a deeper surface owns the ground over it — no cell (A4)")
            continue
        foot = fl.footprint
        if not runway.is_empty:
            foot = foot.difference(runway.buffer(band_m, join_style="mitre"))
        parts = _parts(foot)
        if not parts:
            notes.append(f"{fl.id}: the floor stands wholly on the runway family — not cut")
            continue
        foot = unary_union(parts)
        his = fl.kind in (AUTHORED, UNDER_ROAD)
        outer = foot if his else foot.buffer(band_m, join_style="mitre")
        # the floor owns the ground inside its outline: trim what is there
        kept = []
        for role, ref, part, tid in new_cells:
            if part.intersects(outer):
                for q in _parts(part.difference(outer)):
                    kept.append((role, ref, q, tid))
            else:
                kept.append((role, ref, part, tid))
        new_cells[:] = kept
        if his:
            continue
        faces = _planes(fl, foot, law) if fl.kind == SHELL else _floor_faces(fl, foot, parts, law)
        for k, q in enumerate(faces):
            new_cells.append(("tunnel_trench", fl.id + (f"#{k}" if k else ""), q, fl.id))
        wall_ref = FLOOR_WALL_REF + fl.id[len(FLOOR_REF):]
        for k, q in enumerate(_parts(outer.difference(foot))):
            new_cells.append(("retaining_wall", wall_ref + (f"#{k}" if k else ""), q, fl.id))
        for q in _parts(outer):
            footprints.append(q)
            hull_knives.append(q)
            keepouts.append(q)
        notes.append(f"{fl.id}: the floor's footprint {foot.area:.0f} m2 is the cut "
                     f"(floor {fl.floor_z:.2f}, {len(faces)} face(s)), its rim {band_m:.1f} m "
                     f"outside it")
        n += 1
    return n


# ── a pack's authored ground (schema 2) ─────────────────────────────────

def authored_ground_cells(airport, classification, law, notes: list[str], bridges=()
                          ) -> tuple[_t.Any, list[ObjectFloor], "Walls | None"]:
    """``(classification, floors, walls)`` of the pack's authored
    ground (``airport/authored_ground``; spec msfs-terrain-schema2 §3): one
    face per pad and floor of the file, at its corners, under the role of what
    it is (``geom/authored_ground.ROLE_OF``: a cut alone is ``tunnel_trench``,
    owner RULINGS 2026-12-22b), and the airport's cells cut at them and under
    his ``bridges`` (``planar/deck_generated.author_decks``).  The ground there is his
    on the full map where he drew it a storey under the deck, off the walls at its two
    ends (owner RULINGS 2026-12-25a), and the carve's (``planar/deck_carve``)
    everywhere else (MEASURED KDFW 32.89389,-97.01576: his pad 4.9 m over the road).

    An edge is SHARED with whatever lies beyond it: his next face, our pavement, road or
    ground meets it there at his height, with no wall or rim between (owner RULINGS
    2026-12-21d; an open edge takes a bank, :func:`_open_edges`).  Where the two are not one
    level a WALL stands between them: read here, off the models and the levels alone
    (``planar/wall_bodies.read``), and cut into the finished arrangement, for both maps.
    STAGE 1'S MAP (docs/SEATING-CONTRACT.md: solve the airside, lock it, then
    carve) holds the shapes at the airside's level alone: his cuts, road levels
    and ramps, the ground under his decks and roads, every wall and bank are
    the full map's.  The pavement drawn over them is cut out of both maps.
    WHO YIELDS inside the author's ground (master 2026-12-20b): the runway
    alone keeps its own law, so the face stops a band short of it (counted);
    every other cell, pavement aircraft use included, is cut and takes the
    authored height."""
    from .water_deck import MARK, lines_off
    g = airport.authored_ground
    to_ll = airport.frame.transformers()[1]
    cells = _pads_on_one_level(g, classification.cells, law, notes, to_ll)
    polys = [shapely.make_valid(shapely.Polygon(c.ring, c.holes)) for c in cells]
    band = 0.5 * float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    decks = unary_union([shapely.Polygon(q) for d in bridges for q in (d.ring, *d.approach)])
    # (stage 1's map has none of these bridges: under the pavement that stands in for
    # one no ground of his holds it.  MEASURED KPHX: twelve points 5.9 m down)
    under = [] if deriving() else [
        (unary_union([shapely.Polygon(q) for q in (d.ring, *d.approach)]), end_walls(d),
         d.datum[0] - storey_m(law)) for d in bridges]
    runway = unary_union([p for p, c in zip(polys, cells, strict=True)
                          if c.role in _RUNWAY_FAMILY])
    off_runway = runway.buffer(band, join_style="mitre")
    plans: list[tuple] = []               # (shape, its part number, polygon)
    of: dict[int, list] = {}
    shapes = g.ground()
    # (against its own neighbours: against all before it, KPHX's 1,356 shapes
    # took 40 s)
    near = shapely.STRtree([s.polygon for s in shapes])
    # (MEASURED KPHX 33.43140,-112.03660: a ramp out of the cut under the freeway up
    # to a plain he drew 7.6 m over the ground, and the road through it over the hump)
    climbs, lies = g.out_of_cuts(), lies_over(airport, g, law)
    for i, s in enumerate(shapes):
        p = g.own(s)
        if s.n in climbs:
            p = p.intersection(s.into_ground(airport.dem, -lies.get(s.structure, 0.0), False))
        before = {int(j) for j in near.query(s.polygon) if j < i}
        if p.intersects(runway):
            notes.append(f"authored_floor_under_runway: {p.intersection(runway).area:.0f} m2 of "
                         f"{_named(s)} at {_ll(to_ll, p.intersection(runway))}, not cut there")
            p = p.difference(off_runway)
        others = unary_union([runway, *(q for j in sorted(before) for q in of.get(j, ()))])
        parts = _parts(p.difference(unary_union([others, decks])))
        for plan, walls, low in under:
            here = areal_part(p.intersection(plan))
            if not here.is_empty and s.at(shapely.get_coordinates(here)).max() < low:
                parts += _parts(here.difference(unary_union([others, walls])))
        if not parts:
            notes.append(f"authored_ground_lost: {_named(s)} at {_ll(to_ll, s.polygon)} "
                         f"({s.polygon.area:.1f} m2)")
        plans += [(s, k, q) for k, q in enumerate(parts)]
        of[i] = parts
    faces = _wall_faces(g, lies, law)
    plans, through = _roads_through(airport, plans, lies, law, band, notes, to_ll)
    buried = buried_feet(faces, _surfaces(g, plans, through, (), lies), lies)
    notes += [f"authored_foot_buried: {plans[i][2].intersection(q).area:.0f} m2 of "
              f"{_named(plans[i][0])} at {_ll(to_ll, plans[i][2])}, a wall's foot beside higher "
              "ground of his" for i, q in buried.items()]
    plans = _numbered((s, p) for i, (s, _k, q) in enumerate(plans)
                      for p in (_parts(q.difference(buried[i])) if i in buried else (q,)))
    own = unary_union([q for _s, _k, q in plans])
    # (nothing of ours is under his bridges, and the pavement on a deck he states is its)
    stated = [s.polygon for s in g.of("deck")]
    his = unary_union([own, *stated, *([] if deriving() else [decks])])
    below = _under_roads(airport, g, unary_union([own, decks]), (cells, polys, runway), law, band,
                         notes, to_ll)
    surfaces = _surfaces(g, plans, through, below[0], lies)
    walls = _walls(airport, faces, surfaces, [(p, c.role) for p, c in zip(polys, cells, strict=True)
                                              if not is_rigid_role(law, c.role)],
                   his, lies, law, notes)
    if walls is not None:
        plans = _to_the_walls(plans, walls.bodies, g, lies)
        own = unary_union([q for _s, _k, q in plans])
        walls = Walls(walls.bodies, _surfaces(g, plans, through, below[0], lies))
    shared = unary_union([s.line.buffer(_SAME_M, cap_style="flat") for s in g.of("contact")])
    ways = [(p if deriving() else p.difference(decks), c)
            for p, c in zip(polys, cells, strict=True)
            if role_side(law, c.role) == "airside" and c.role not in _RUNWAY_FAMILY]

    def over(q):
        """The aircraft pavement over most of ``q`` (``None``: there is none)."""
        m, c = max(((p.intersection(q).area, c) for p, c in ways if p.intersects(q)),
                   key=lambda t: t[0], default=(0.0, None))
        total = sum(p.intersection(q).area for p, _c in ways if p.intersects(q))
        return c if m > 0.0 and 2.0 * total >= q.area else None

    letters: dict[str, str | None] = {}
    new: list[tuple] = []
    floors: list[ObjectFloor] = []
    for s, k, q in plans:
        fid = f"{FLOOR_REF}ag{s.structure}.{s.n}" + (f".{k}" if k else "")
        # a face of the file's own heights keeps every point of it (a point on
        # a straight edge carries its own height: converter PLANAR = False)
        role = ROLE_OF.get(s.cls, PAD_ROLE)
        for f in _parts(q):
            # (what a taxiway's bridge comes down on is the taxiway it cuts)
            way = None if s.cls not in ROLE_OF or g.on_road(s) else over(f)
            new += [(role if way is None else way.role, fid, c)
                    for c in (_corners(f) if len(set(s.z)) == 1 else [f])]
            letters.update({} if way is None else {fid: way.code_letter})
        floors.append(ObjectFloor(fid, f"structure {s.structure}", g.path.rsplit("/", 1)[-1], (),
                                  0.0, float(min(s.z)), q, s.triangles(), kind=AUTHORED,
                                  clearance_m=0.0, bank_m=float(s.blend_m or 0.0)))
    knife = valid_area(unary_union([own, decks, *stated]))
    if deriving():
        # (his street under a bridge that stage 1 fills in with pavement is stage 2's, as a
        # road's surface is: beside the fill no wall stands.  MEASURED KPHX
        # 33.434757,-111.992609: 15.7 m of pavement 6.6 m over the street under Terminal 4)
        filled = [(shapely.Polygon(d.ring), d.datum[0] - storey_m(law)) for d in withheld()]
        flush = {f.id for f, (s, _k, _q) in zip(floors, plans, strict=False)
                 if not g.on_road(s) and not any(
                     max(s.z) < low and s.polygon.dwithin(ring, FILL_REACH_M)
                     for ring, low in filled)}
        floors = [f for f in floors if f.id in flush]
        new = [c for c in new if c[1] in flush]
    else:
        roads, limited, road_cells = below
        new += road_cells
        floors += roads
        knife = valid_area(unary_union([knife, limited]))
        floors = _open_edges(floors, knife, unary_union(
            [*polys, shared, *([] if walls is None else [walls.bodies.plan])]), airport.dem, law,
            notes)
    count: dict[str, int] = {}
    fresh = []
    for role, ref, q in new:
        k = count[ref] = count.get(ref, -1) + 1
        fresh.append(Cell(0, role, ref + (f"#{k}" if k else ""), tuple(q.exterior.coords)[:-1],
                          tuple(tuple(h.coords)[:-1] for h in q.interiors), None,
                          letters.get(ref), role_side(law, role), "structure", {}))
    out, n_cut = knife_cells(cells, polys, knife, law, _RUNWAY_FAMILY, cut_pads=True,
                             mark=MARK, new_cells=fresh)
    notes.append(f"{len(plans)} face(s) of {len(g.ground())} pad(s) and floor(s), "
                 f"{len(bridges)} bridge(s): {own.area:.0f} m2 of ground, {n_cut} cell(s) cut")
    cl = _dc.replace(classification, cells=tuple(out),
                     cut_lines=tuple(lines_off(classification.cut_lines, knife)),
                     keepouts=(*classification.keepouts, *(
                         tuple(p.exterior.coords)[:-1] for p in _parts(knife))))
    return cl, floors, walls


class Walls(_t.NamedTuple):
    """The walls between the levels of the ground, and those levels (``wall_bodies.cut``)."""

    bodies: WallBodies
    surfaces: tuple[Surface, ...]


def _surfaces(g, plans, through, roads, lies) -> tuple[Surface, ...]:
    """The levels of the ground by themselves: the faces ``plans``, the corridors of a road
    ``through`` one, and our ground under the ``roads`` he draws (its height is a ceiling
    already where it will stand)."""
    of = {s.n: s.structure for s in g.shapes}
    out = [Surface(f"{FLOOR_REF}ag{s.structure}.{s.n}" + (f".{k}" if k else ""), s.structure, q,
                   s.triangles(), lies.get(s.structure, 0.0),
                   s.n in g.added and s.n not in g.roads,
                   s.kind == "pad" and s.n not in g.roads, ours=s.n in g.added)
           for s, k, q in plans]
    for fl in roads:
        k = of.get(int(fl.id.rsplit(".", 1)[1]), 0)
        out.append(Surface(fl.id, k, fl.footprint, fl.faces, lies.get(k, 0.0) - fl.clearance_m,
                           road=True))
    return (*out, *through)


def _steps(ground: list, near, lies) -> list:
    """The edges two plans of his meet at with a step between them, as walls he states: the step
    stands at his edge (KMRY 36.582181,-121.832338: his level ground beside his pit, 29 m)."""
    out = []
    for i, j in zip(*near.query(near.geometries, predicate="dwithin", distance=_SAME_M),
                    strict=True):
        a, b = ground[i], ground[j]
        up = lies.get(b.structure, 0.0) - lies.get(a.structure, 0.0)
        for line in line_parts(shapely.line_merge(shapely.boundary(a.polygon).intersection(
                b.polygon.buffer(_SAME_M, join_style="mitre")))) if i != j else ():
            xy = shapely.get_coordinates(line.segmentize(1.0))
            top, foot = np.asarray(a.at(xy), float), np.asarray(b.at(xy), float) + up
            # (above ``b`` alone: from its side the step is a wall of ``b``'s)
            over = np.flatnonzero(top - foot > RIM_M)
            for run in np.split(over, np.flatnonzero(np.diff(over) > 1) + 1):
                if len(run) > 1:
                    q = xy[run]
                    mid, d = (q[0] + q[1]) / 2.0, q[1] - q[0]
                    left = mid + 2.0 * _SAME_M * np.array([-d[1], d[0]]) / np.hypot(*d)
                    out.append(_dc.replace(
                        a, kind="wall", pts=tuple(map(tuple, q.tolist())),
                        z=tuple(top[run].tolist()), z2=tuple(foot[run].tolist()),
                        low="right" if a.polygon.contains(shapely.Point(left)) else "left"))
    return out


def _wall_faces(g, lies, law) -> tuple[np.ndarray, np.ndarray]:
    """The upright faces of the models and those the author states, the structure of each: his
    walls, the steps between two of his plans, and the ground his bridges end on where lower
    ground of his runs in under the deck
    (contract: a bridge is cut down from each end; KPHX 33.434641,-112.006165: no model stands
    at the edge of the ground under the deck, and the ramp below was filled to it)."""
    deep = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    ground, cut = [s for s in g.ground() if s.n not in g.added], []
    near = shapely.STRtree([s.polygon for s in ground])
    for e in g.bridge_ends:
        # (in under the deck at one end of the line, along, and out again at the other)
        line = shapely.LineString(np.concatenate([e.pts[:1], shapely.get_coordinates(
            e.line.offset_curve(deep if e.low == "left" else -deep)), e.pts[-1:]]))
        xy = shapely.get_coordinates(line.segmentize(1.0))
        top = np.asarray(e.at(xy), float)
        foot = top.copy()
        for i, k in zip(*near.query(shapely.points(xy), predicate="dwithin", distance=_SAME_M),
                        strict=True):
            foot[i] = min(foot[i], ground[k].at(xy[i:i + 1])[0])
        if (top - foot).max() > RIM_M:
            cut.append(_dc.replace(e, pts=tuple(map(tuple, xy.tolist())), z=tuple(top.tolist()),
                                   z2=tuple(foot.tolist())))
    stated, models = stated_faces(
        [*g.of("wall"), *_steps(ground, near, lies), *cut]), g.walls
    return stated if models is None else tuple(
        np.concatenate(q) for q in zip(models, stated, strict=True))


def _walls(airport, faces, surfaces, cells, his, lies, law, notes: list[str]) -> "Walls | None":
    """The walls that part the ``surfaces`` from each other and from our ``cells``
    (``(polygon, role)``)."""
    ours = [(q, role) for p, role in cells for q in (
        polygon_parts_with_area(p.difference(his), _LEAST_M2) if p.intersects(his) else (p,))]
    bodies = read(faces, surfaces, ours, by_walls(airport).dem, lies, law,
                  airport.authored_ground.treads)
    if bodies is None or (bodies := bodies.cut_ours()) is None:
        return None
    long = bodies.lengths()
    notes.append(f"walls: {len(long)} of the models, {sum(long.values()):.0f} m")
    return Walls(bodies, surfaces)


def _to_the_walls(plans: list[tuple], walls: WallBodies, g, lies) -> list[tuple]:
    """LOW GROUND ENDS AT THE WALL IT MEETS (owner 2026-12-30T19:51Z), whoever drew it: ``plans``
    without what a wall shuts off, ground in one piece that comes to a wall's back, to the front
    of none, and is lower everywhere than the middle of what that wall holds (KPHX
    33.435701,-112.024634: his floor 1.3 m on past a wall; not a bank he drew in twenty shapes,
    from the wall's foot to the ground it holds, KMRY 36.586704,-121.850084).  A level we
    inferred also ends where it was seen to behind one (KPHX 33.436195,-111.999002: 700 m2 of the
    street's level under a terrace)."""
    quads, on = walls.bands(0.0, walls.thick + walls.past)
    # (with its whole plan: a thread of the level through a wall where two of its stations are no
    # pair joined what lies behind to what lies before, KPHX 33.434750,-112.002460)
    behind, middle = unary_union([*quads, walls.plan]), 0.5 * (walls.low + walls.high)
    front = shapely.linestrings(walls.front[walls.pairs])
    parts = [(n, p) for n, (s, _k, q) in enumerate(plans) for p in (
        _parts(q.difference(behind if s.n in g.added and s.n in g.roads else walls.plan))
        if q.intersects(behind) else (q,))]
    if not parts:
        return plans
    pieces = [p for _n, p in parts]

    def height(m: int, at) -> np.ndarray:
        s = plans[parts[m][0]][0]
        return s.at(shapely.get_coordinates(at)) + lies.get(s.structure, 0.0)
    z = [height(m, p) for m, p in enumerate(pieces)]
    # (in one piece: no step where two of them meet)
    i, j = shapely.STRtree(pieces).query(pieces, predicate="dwithin", distance=_SAME_M)
    ends = shapely.points(shapely.get_coordinates(shapely.shortest_line(
        np.array(pieces)[i], np.array(pieces)[j])).reshape(-1, 2, 2))
    flush = [abs(height(a, p)[0] - height(b, q)[0]) < RIM_M
             for a, b, (p, q) in zip(i, j, ends, strict=True)]
    i, j = i[flush], j[flush]
    count, one = connected_components(coo_matrix((np.ones(len(i)), (i, j)), shape=(len(z),) * 2),
                                      directed=False)
    top, half = np.full((2, count), -np.inf)
    np.maximum.at(top, one, [q.max() for q in z])

    def low_at(lines, of) -> tuple:
        """``(part, station, its line)``: where a part comes to these walls below their middle."""
        i, k = shapely.STRtree(lines).query(pieces, predicate="dwithin", distance=_SAME_M)
        i, m = np.repeat(i, 2), np.repeat(k, 2)
        k = of[k].ravel()
        low = np.array([q.min() for q in z])[i] < middle[k]
        return i[low], k[low], m[low]
    i, k, _m = low_at(quads, on)
    np.maximum.at(half, one[i], middle[k])
    shut = top < half
    # (at a wall's front where it stands on the level the wall's foot does, or on a higher one)
    for a, k, m in zip(*low_at(front, walls.pairs), strict=True):
        if shut[one[a]] and height(a, shapely.shortest_line(pieces[a], front[m]))[0] > (
                walls.low[k] - RIM_M):
            shut[one[a]] = False
    left: list[list] = [[] for _ in plans]
    for (n, p), gone in zip(parts, shut[one], strict=True):
        left[n].append(None if gone else p)
    # (a plan of his that loses nothing stays whole: the cut takes what is under a wall)
    return _numbered((s, p) for (s, _k, q), kept in zip(plans, left, strict=True) for p in (
        [p for p in kept if p is not None] if None in kept or s.n in g.added and s.n in g.roads
        else [q]))


def _numbered(parts: _t.Iterable[tuple]) -> list[tuple]:
    """``(shape, polygon)`` as plans: ``(shape, the part's number, polygon)``."""
    count: collections.Counter = collections.Counter()
    out = []
    for s, q in parts:
        out.append((s, count[s.n], q))
        count[s.n] += 1
    return out


def _under_roads(airport, g, taken, standing, law, band: float, notes: list[str], to_ll
                 ) -> tuple[list[ObjectFloor], _t.Any, list[tuple]]:
    """``(floors, the ground they take, cells)`` UNDER THE ROADS THE PACK DRAWS
    where no cell of ours lies (docs/SEATING-CONTRACT.md: carve the roads, then
    the open terrain): the default road, one face per surface, the lowest first
    where two lie over each other, joined to the mapped roads, the paving and his
    own ground beside it.  His surface is a CEILING, there and on every road of
    ours under it (``constraints/object_floor``), never a height.  Where the
    ground passes under his surface it is left alone (owner: the ground under a
    bridge is the real ground, cut where the deck needs it, never raised): only
    the part of a surface that meets the ground (``Shape.into_ground``) has a face,
    its edge the line where the two meet: the surface where it will stand, not where
    he drew it (:func:`lies_over`, sure to ``shell_rim_ground_m``), but beside aircraft
    pavement, which may lie over the survey, all that meets it as drawn.  MEASURED KPHX
    33.432635,-111.978092: a face under the whole of a bridge 7.5 m up, on the survey
    inside the bridge's outline and 1.6 m over it a metre outside; 33.43634,-111.99140,
    a ramp drawn 2 m lower than it stands: a face 4 m under it, a pit beside its wall;
    33.43497,-112.00620: scraps of 6 m2 in a bank under a track; 33.43483,-112.00752:
    with none under a ramp beside a taxiway, the taxiway's bank lay 1.3 m over it.
    Aircraft pavement, a runway and its strip are never cut nor lowered (counted);
    beside them and beside a building pad, each locked at its own height, a band is
    left open: the wall."""
    cells, polys, runway = standing
    if not (drawn_roads := g.limits()):
        return [], shapely.Polygon(), []
    taken = areal_part(taken)               # (an overlay may leave a line in it)
    airside = unary_union([runway, *aircraft_pavement(airport, cells, law, taken)[0], *(
        b for r in airport.runways if (b := strip_band(r, law)) is not None)])
    beside = airside.buffer(float(law.tables.emit.design.bank_min_width_m))
    lies = lies_over(airport, g, law)
    near = float(law.tables.structures.tunnel.object.shell_rim_ground_m)

    def meets(s):
        """The part of ``s`` that meets the ground."""
        q = s.into_ground(airport.dem)
        return q if s.structure not in lies else q.intersection(beside).union(
            s.into_ground(airport.dem, near - lies[s.structure]))
    limits = [(s, q) for s in drawn_roads if (q := areal_part(meets(s))).area > 0.0]
    drawn = fixed_difference(unary_union([q for _s, q in limits]), taken)
    if (lost := drawn.intersection(airside)).area > 0.0:
        notes.append(f"authored_road_under_airside: {lost.area:.0f} m2 of the roads the pack "
                     f"draws at {_ll(to_ll, lost)}: aircraft pavement and strips keep their law")
    # (a sliver narrower than the map's own spacing would weld his edges, one
    # level to another, in a point)
    thin = 0.5 * float(law.tables.emit.identity.min_distinct_spacing_m)
    pads = unary_union([p for p, c in zip(polys, cells, strict=True)
                        if is_rigid_role(law, c.role)])
    # (... one step of the map more than the band: at a corner of ours with no
    # wall drawn the two would weld)
    step = float(law.tables.emit.identity.min_distinct_spacing_m)
    drawn = fixed_difference(drawn, unary_union([*polys, unary_union([airside, pads]).buffer(
        band + step, join_style="mitre")]))
    ground = unary_union(_parts(drawn.buffer(-thin, join_style="mitre")
                                .buffer(thin, join_style="mitre", mitre_limit=2.0)))
    road = load_rules().groundside.unclassified_role
    floors, new = [], []
    pieces, plans = _parts(ground), [q for _s, q in limits]
    on, over = shapely.STRtree(pieces), shapely.STRtree(plans)
    for i, (s, plan) in enumerate(limits):
        fid = f"{FLOOR_REF}{UNDER_ROAD}.{s.n}"
        lower = [plans[j] for j in over.query(plan, predicate="intersects") if j < i]
        parts = _parts(unary_union([c for j in on.query(plan, predicate="intersects")
                                    for c in _parts(pieces[j].intersection(plan))])
                       .difference(unary_union(lower)))
        if not parts:
            continue
        q = unary_union(parts)
        new += [(road, fid, c) for c in parts]
        floors.append(ObjectFloor(fid, f"road of structure {s.structure}",
                                  g.path.rsplit("/", 1)[-1], (), 0.0, float(min(s.z2)), q,
                                  s.triangles(second=True), kind=UNDER_ROAD,
                                  clearance_m=STEP_M))
    if not floors:
        return [], shapely.Polygon(), []
    notes.append(f"authored_road_limit: {ground.area:.0f} m2 of road of ours under {len(floors)} "
                 f"road surface(s) the pack draws where the map has none")
    return floors, ground, new


def _open_edges(floors, knife, held, dem, law, notes: list[str]) -> list[ObjectFloor]:
    """THE AUTHOR'S OPEN EDGE TAKES A BANK (goal card author-heights
    2026-12-21, rule R5): ``floors`` with the edges of the file's ground, and
    of ours under a road it draws, where the file has no wall and only open
    ground lies beyond (outside all the cells and walls, ``held``), stated as
    the crest of a ``planar/pit_bank``: from there the ground goes to the
    survey as far out as he blends it, never steeper than the bank slope.  An
    edge within ``[tunnel.object] shell_rim_ground_m`` of the survey is on it
    already, unless he blends it.  A structure's shift is found after the map
    is cut: it may lift such an edge off the survey (KMRY: 1.3 m), and a bank is
    as wide as the rise as drawn asks; its crest and its toe are pinned after
    the shift."""
    from ..airport.dem import dem_z_many
    ob = law.tables.structures.tunnel.object
    step, level = float(ob.wall_sample_m), float(ob.shell_rim_ground_m)
    edge = knife.boundary.difference(held.buffer(_SAME_M))
    out, length = [], 0.0
    for f in floors:
        tops = []
        here = shapely.clip_by_rect(edge, *f.footprint.buffer(2.0 * _SAME_M).bounds)
        for ln in line_parts(f.footprint.boundary.intersection(here.buffer(_SAME_M)))\
                if f.kind in (AUTHORED, UNDER_ROAD) else ():
            xy = shapely.get_coordinates(ln.segmentize(step))
            z = on_triangles(f.faces, xy) - f.clearance_m
            off = z - dem_z_many(dem, xy[:, 0], xy[:, 1])
            on = ((abs(off) > level) | (f.bank_m > 0.0)) if f.kind == AUTHORED else -off > level
            tops += np.c_[xy, z - f.zero_z][on].round(3).tolist()
            length += ln.length * on.mean()
        out.append(_dc.replace(f, rim_tops=tuple(map(tuple, tops)), rim_banks=True)
                   if tops else f)
    if length:
        notes.append(f"authored_edge_banked: {length:.0f} m of open edge with no wall slope to "
                     "the survey")
    return out


def _pads_on_one_level(g, cells, law, notes: list[str], to_ll) -> list[Cell]:
    """OUR BUILDING PAD GIVES WAY TO THE AUTHOR'S GROUND (master 2026-12-20): a
    pad is one plane, so one that meets the file at heights further apart than
    a pad may tilt is none -- what the file leaves of it is groundside paving
    that slopes, or breaks, from the one to the other.  The building still
    parts the pavement it stands in: aircraft pavement ends at it.  MEASURED
    KDFW: a terminal pad between 174.9 and 180.8 m stood 3.74 m off a contact.
    Nor is a pad with most of it under a standing object the file fixes: that
    object keeps its height whatever our pad does, on the author's ground
    round it (RULINGS 2026-12-21b)."""
    from .reach_after_pads import NO_PAD
    from .water_deck import MARK
    tilt = float(law.tables.emit.within_shape.pad_slope_max)
    contacts = [s for s in g.of("contact") if s.z]
    tree = shapely.STRtree([s.line for s in contacts])
    fixed = unary_union([*(g.outlines or ()), *(s.polygon for s in g.ground() if s.n in g.added)]) \
        if g.outlines else shapely.Polygon()
    out, none = [], []
    for c in cells:
        at = np.zeros((0, 4))
        if is_rigid_role(law, c.role) and not fixed.is_empty:
            p = shapely.make_valid(shapely.Polygon(c.ring, c.holes))
            if 2.0 * p.intersection(fixed).area > p.area:
                notes.append(f"authored_ground_no_pad: {c.ref} at {_ll(to_ll, p)} is under a "
                             f"standing object at the author's height")
                none.append(_dc.replace(c, role="groundside_pavement",
                                        side=role_side(law, "groundside_pavement"),
                                        evidence={**c.evidence, NO_PAD: 1.0}))
                continue
        if is_rigid_role(law, c.role):
            p = shapely.make_valid(shapely.Polygon(c.ring, c.holes)).buffer(NEAR_M)
            for i in sorted(tree.query(p, predicate="intersects")):
                s = contacts[int(i)]
                for q in line_parts(s.line.intersection(p)):
                    xy = shapely.get_coordinates(q.segmentize(10.0 * NEAR_M))
                    at = np.r_[at, np.c_[xy, s.at(xy), np.full(len(xy), float(s.structure))]]
        dz = abs(at[:, None, 2] - at[None, :, 2])
        far = np.hypot(at[:, None, 0] - at[None, :, 0], at[:, None, 1] - at[None, :, 1])
        off = np.where(at[:, None, 3] == at[None, :, 3], dz - tilt * far, 0.0)
        if len(at) and off.max() > STEP_M:
            i, j = np.unravel_index(int(off.argmax()), off.shape)
            notes.append(f"authored_ground_no_pad: {c.ref} meets the file at {at[i, 2]:.2f} and "
                         f"{at[j, 2]:.2f} m, {far[i, j]:.0f} m apart, at "
                         f"{_ll(to_ll, shapely.Point(at[i, :2]))}: no flat pad there")
            none.append(_dc.replace(c, role="groundside_pavement",
                                    side=role_side(law, "groundside_pavement"),
                                    evidence={**c.evidence, NO_PAD: 1.0}))
        else:
            out.append(c)
    if not none:
        return out
    polys = [shapely.make_valid(shapely.Polygon(c.ring, c.holes)) for c in (*out, *none)]
    return knife_cells(out, polys[:len(out)], unary_union(polys[len(out):]), law, _RUNWAY_FAMILY,
                       cut_pads=False, mark=MARK, new_cells=none,
                       cuts=lambda c: role_side(law, c.role) == "airside")[0]


def _named(s) -> str:
    return f"{s.kind} {s.n} of structure {s.structure}"


def _ll(to_ll, geom) -> str:
    q = geom.representative_point()
    lat, lon = to_ll(q.x, q.y)
    return f"{lat:.6f},{lon:.6f}"


def aircraft_pavement(airport, cells, law, own, on=None, neck_m: float = 0.0
                      ) -> tuple[list, list]:
    """The airside pavement outside the author's ground (``own``), its
    connected parts: those with aircraft on them, and those without, which the
    arrangement makes groundside (``reach_after_pads.without_aircraft``); what
    lies on the ground ``on`` and hangs on by a neck no wider than ``neck_m`` is a
    part of its own."""
    from .reach_after_pads import without_aircraft
    polys = [(shapely.make_valid(shapely.Polygon(c.ring, c.holes)), c.role) for c in cells
             if role_side(law, c.role) == "airside" and not is_rigid_role(law, c.role)]
    parts = _parts(unary_union([p for p, _r in polys]).difference(own))
    apart = parts                            # (as they are told apart)
    if on is not None:
        half = 0.5 * neck_m
        loose = [q for p in parts for q in shapely.get_parts(p.buffer(-half, join_style="mitre"))
                 if q.area > neck_m ** 2 and q.intersection(on).area > 0.5 * q.area]
        off = unary_union(loose).buffer(half, join_style="mitre")
        rest = [q for p in parts for q in _parts(p.difference(off))]
        parts = [*rest, *(q.buffer(half, join_style="mitre") for q in loose)]
        # (a sliver no wider than the neck is of what it lies on)
        apart = [*(q if (p := q.difference(off.buffer(half))).is_empty else p for q in rest),
                 *loose]
    alone = without_aircraft(apart, [p for p, r in polys if r in _RUNWAY_FAMILY], airport, law)
    return ([p for p, a in zip(parts, alone, strict=True) if not a],
            [p for p, a in zip(parts, alone, strict=True) if a])


def _lines(geom) -> list:
    """The runs of ``geom``, joined end to end."""
    return line_parts(shapely.line_merge(shapely.MultiLineString(line_parts(geom))))


def lies_over(airport, g, law) -> dict[int, float]:
    """What the shift of each structure will be near: how far the survey lies over
    his heights where his ground meets it (``geom/authored_ground.ground_fit``)."""
    fit = ground_fit(g, airport.dem, **ground_fit_figures(law))
    return {k: d for k, (d, spread) in fit.items() if np.isfinite(spread)}


def _roads_through(airport, plans, lies, law, band: float, notes: list[str], to_ll
                   ) -> tuple[list[tuple], list[Surface]]:
    """``(plans, the corridors)``: NO STEP ALONG A
    ROAD (docs/SEATING-CONTRACT.md).  Where a mapped road on the ground
    (:func:`low_roads`) runs from one of his levels to another and is too short
    between them for the steepest grade a road takes (``road_terrain_cap``), the
    HIGHER gives way along the road (spec lcarve E 5) from its edge as far as
    the road needs to climb, no further than it lies there, and where the way ends
    on it along the road that runs on from there (MEASURED KDFW 32.89863,-97.03897:
    4 m up in 8, two ways that end where they join): under his
    upper floor the ground is the lower road's.  The corridor is the road's
    width, a level of its own that climbs from the one to the other.  (No way lies on a level a trench gives, ``airport/underside_grid.ways_off``:
    this is the road between two of his levels elsewhere, MEASURED KMRY 36.591802,
    -121.855685: two floors 0.48 m apart along the perimeter road.)"""
    cap = road_terrain_cap(law)
    tree = shapely.STRtree([q for _s, _k, q in plans])
    cut: dict[int, list] = {}
    through: list[Surface] = []
    for ln, half in low_roads(airport.osm_ways, law):
        spans = []              # [from, to, the face]: his levels along the way
        for i in tree.query(ln, predicate="intersects"):
            for part in _lines(ln.intersection(plans[i][2])):
                ends = sorted(float(ln.project(shapely.Point(p)))
                              for p in (part.coords[0], part.coords[-1]))
                if ends[1] - ends[0] > _SAME_M:
                    spans.append([*ends, int(i)])
        spans.sort()

        def z(i, at, ln=ln):
            return float(plans[i][0].at(ln.interpolate(at).coords)[0])
        k = 0
        while k + 1 < len(spans):
            (a0, a1, i), (b0, b1, j) = spans[k:k + 2]
            rise = z(j, b0) - z(i, a1)
            short = abs(rise) / cap - (b0 - a1)
            if i == j or short * cap <= STEP_M:
                k += 1
                continue
            up = k + (rise > 0.0)
            s0, s1, face = spans[up]
            run = (s0, min(s0 + short, s1)) if rise > 0.0 else (max(s1 - short, s0), s1)
            # (open through the wall between the two levels)
            way = substring(ln, *((run[0] - 2.0 * band, run[1]) if rise > 0.0
                                              else (run[0], run[1] + 2.0 * band)))
            corridor = [way.buffer(half, cap_style="flat")]
            end, rest = (s1, short - (s1 - s0)) if rise > 0.0 else (s0, short - (s1 - s0))
            if rest > _SAME_M and min(end, ln.length - end) <= _SAME_M:
                (x0, y0), (x1, y1) = (ln.interpolate(p).coords[0] for p in (
                    end, end + (-1.0 if rise > 0.0 else 1.0) * min(1.0, ln.length)))
                on = substring(shapely.LineString(approach((x0, y0), unit_vector(
                    (x0, y0), (x1, y1)), airport.osm_ways, rest)), 0.0, rest)
                corridor += [shapely.Point(x0, y0).buffer(half), on.buffer(half, cap_style="flat")]
            corridor = unary_union(corridor)
            cut.setdefault(face, []).append(corridor)
            s = plans[i if rise > 0.0 else j][0]
            foot, up_there = (ln.interpolate(q).coords[0] for q in (
                (b0, run[1]) if rise > 0.0 else (a1, run[0])))
            through.append(Surface("", s.structure, areal_part(corridor.intersection(
                plans[face][2])), _climb(foot, up_there, min(z(i, a1), z(j, b0)), abs(rise)),
                lies.get(s.structure, 0.0), road=True))
            notes.append(f"authored_road_through: {run[1] - run[0]:.1f} m of road through "
                         f"{_named(plans[face][0])} at {_ll(to_ll, way)}, {abs(rise):.2f} m "
                         f"over {_named(plans[i if rise > 0.0 else j][0])}")
            if run[1] - run[0] >= s1 - s0 - _SAME_M:
                del spans[up]
                k = max(k - 1, 0)
            else:
                spans[up] = [run[1], s1, face] if rise > 0.0 else [s0, run[0], face]
                k += rise > 0.0
    out = []
    count: dict[int, int] = {}
    for i, (s, _k, q) in enumerate(plans):
        for part in _parts(fixed_difference(q, unary_union(cut[i]))) if i in cut else [q]:
            out.append((s, count.setdefault(s.n, 0), part))
            count[s.n] += 1
    return out, through


def _climb(foot, top, z: float, rise: float) -> np.ndarray:
    """The two triangles of a plane from ``z`` at ``foot`` to ``z + rise`` at ``top``, wide
    enough for any road."""
    a, b = np.asarray(foot, float), np.asarray(top, float)
    d = b - a if np.hypot(*(b - a)) > _SAME_M else np.array([1.0, 0.0])
    side = 100.0 * np.array([-d[1], d[0]]) / np.hypot(*d)
    p, q, r, t = np.r_[a - side, z], np.r_[b - side, z + rise], np.r_[b + side, z + rise], \
        np.r_[a + side, z]
    return np.array([[p, q, r], [p, r, t]])


def _floor_faces(fl: ObjectFloor, foot, parts, law) -> list:
    """A floor's cut faces: one face per part of a floor of ONE plane, its
    corners only; a floor of several (a road and the ramp up to its open
    end, a pit floor and its ramps) is cut one face per PLANE, as a
    shell's (A5): one face's interior spans its creases with chords, and on
    a concave crease the chord stands OVER the floor (#1949 OMDB
    ``tunner_5_1``: the drawn mesh 0.09 m over its ramp) — the cut lies
    under the floor everywhere only when every face is one of its planes.
    A face that is not one plane within ``floor_plane_fit_m`` is densified
    every ``wall_sample_m`` so its ring carries the floor's own profile."""
    ob = law.tables.structures.tunnel.object
    groups = _groups(fl, law)
    if len(groups) > 1:
        cells = _plane_cells(fl, foot, groups)
    else:
        fit = plane_fit_m(fl.faces[groups[0]]) if groups else None
        cells = [(q, fit) for q in parts]
    tol, step = float(ob.floor_plane_fit_m), float(ob.wall_sample_m)
    return [d for q, fit in cells
            for d in (_corners(q) if fit is not None and fit <= tol
                      else densified_parts(q, step))]


def _groups(fl: ObjectFloor, law) -> list:
    """The floor's planes (``geom/plane_groups``, module doc)."""
    ob = law.tables.structures.tunnel.object
    return plane_groups(fl.faces, float(ob.crease_deg), float(ob.hollow_m),
                        float(ob.floor_plane_fit_m))


def _corners(q) -> list:
    """``q`` without the vertices standing ON a straight edge of it (the
    floor's own triangulation leaves its ring samples there): its
    corners."""
    return _parts(shapely.simplify(q, _ON_LINE_M)) or [q]


def _planes(fl: ObjectFloor, foot, law) -> list:
    """A5: the shell's footprint as one polygon per plane of the shell
    (module doc), largest first, each disjoint from those before it, a
    face that is one plane with its corners only."""
    tol = float(law.tables.structures.tunnel.object.floor_plane_fit_m)
    return [d for q, fit in _plane_cells(fl, foot, _groups(fl, law))
            for d in (_corners(q) if fit is not None and fit <= tol else [q])]


def _plane_cells(fl: ObjectFloor, foot, groups) -> list:
    """``(polygon, fit)`` per plane in ``groups`` (largest first, each
    disjoint from those before it; ``fit`` its faces' distance off their
    plane, ``geom/plane_groups.plane_fit_m``), then the footprint no face
    covers (``fit`` ``None``)."""
    taken = None
    out = []
    for g in groups:
        tris = shapely.polygons(fl.faces[g][:, :, :2])
        poly = shapely.union_all(tris[shapely.area(tris) > 1e-6]).intersection(foot)
        if taken is not None:
            poly = poly.difference(taken)
        parts = _parts(poly)
        if not parts:
            continue
        fit = plane_fit_m(fl.faces[g])
        out.extend((q, fit) for q in parts)
        taken = unary_union(parts) if taken is None else taken.union(unary_union(parts))
    rest = _parts(foot.difference(taken)) if taken is not None else _parts(foot)
    return out + [(q, None) for q in rest]


def _bores(airport, law) -> list:
    """The mapped bores' axes (``deck_signature.is_tunnel_way`` under
    ``[tunnel] admitted_values``) as frame ``LineString``s."""
    from shapely.geometry import LineString

    from ..airport.deck_signature import is_tunnel_way
    adm = law.tables.structures.tunnel.admitted_values
    return [LineString(w.points) for w in getattr(airport, "osm_ways", ()) or ()
            if len(w.points) >= 2 and is_tunnel_way(w.tags, adm)]


def object_floor_stage(airport, objects, cache, law, corridors, tstats,
                       classification=None) -> tuple[list, list]:
    """``(floors, corridors)``: every trench object's floor read ONCE
    (``airport/object_floor``), the axis corridors they supersede dropped (a
    split shell's floor read as a corridor), their placements claimed out of
    the basin intake like a shell's, the refusals noted, and every pack
    portal on a floor pinned at that floor's own height (``tstats`` is
    updated in place).  A hidden shell standing in for a trench states no
    cut (owner RULINGS 2026-12-12m (1)).  ``planar.build.build`` and the
    ``--stage structures`` replay share it."""
    msl = {o.id: o.y_offset_m for o in airport.dsf_objects if o.kind == "OBJECT_MSL"}
    cover_of = dict(getattr(tstats, "shell_covers", ()) or ())
    shells = {o: (cover_of[c.id], _between_walls(c, law)) for c in corridors
              if c.id.startswith("object-cut:") and c.id in cover_of for o in c.objects}
    from ..airport.dem import dem_z_many
    from .pack_reads import held_read
    # a pack read: the same floors in every planar pass of a build (#1951)
    shell_key = tuple(sorted((o, cid, None if region is None else region.wkb)
                             for o, (cid, region) in shells.items()))
    floors, notes = held_read(airport, objects, cache, law, ("object_floors", shell_key),
                              lambda: read_object_floors(
                                  objects, cache, law, msl, shells=shells,
                                  ground=lambda xs, ys: dem_z_many(airport.dem, xs, ys),
                                  bores=_bores(airport, law)))
    floors, notes = list(floors), list(notes)
    floors, deck_notes = floor_decks(floors, objects, cache, classification, airport, law)
    notes.extend(f"object floor {n}" for n in deck_notes)
    # #1949: a roofed portal whose row stands off the road its roof states
    from ..airport.portal_floor import read_portal_floors
    more, p_notes = read_portal_floors(
        getattr(tstats, "portals", ()) or (), objects, cache, law,
        ground=lambda xs, ys: dem_z_many(airport.dem, xs, ys),
        taken={pid for f in floors for pid, _r, _z in f.seats})
    floors = list(floors) + more
    notes.extend(p_notes)
    # #1971: each deck stack's floor and run-outs, one more object floor
    # (``airport/deck_stack``; its members are claimed below like a floor's)
    from ..airport.deck_stack import stack_floors
    more, s_notes = stack_floors(getattr(airport, "deck_stacks", ()) or (),
                                 taken={pid for f in floors for pid, _r, _z in f.seats})
    floors = floors + more
    notes.extend(s_notes)
    # #2099 F2 (RULINGS 2026-11-15j / 19p / 16a): a trench object whose mapped
    # mouth the entrance reader misread, walled on both sides of an open
    # floor, is cut to its walls (``airport/walled_trench``)
    from ..airport.walled_trench import walled_trench_floors
    misread = {p.object_id for p in getattr(tstats, "portals", ()) or ()
               if getattr(p, "opening_misread", False)}
    more, w_notes = walled_trench_floors(getattr(tstats, "trench_objects", ()) or (), objects,
                                         cache, law, misread, airport.dem.z,
                                         taken={pid for f in floors for pid, _r, _z in f.seats},
                                         ways=getattr(airport, "osm_ways", ()) or ())
    floors = floors + more
    notes.extend(w_notes)
    # #2396 (RULINGS 2026-12-08v): a pack-deck tunnel is one trench over its
    # full length (``planar/pack_deck_trench``)
    from .pack_deck_trench import pack_deck_trench_floors
    more, t_notes = pack_deck_trench_floors(objects, cache, law, airport.dem.z,
                                            getattr(airport, "osm_ways", ()) or (),
                                            taken={pid for f in floors for pid, _r, _z in f.seats},
                                            msl=msl, airport=airport,
                                            classification=classification)
    notes.extend(t_notes)
    # ... each of its plates a deck of the floor, seated by its end lines
    # (``planar/floor_decks``, RULINGS 2026-12-08y)
    more, deck_notes = floor_decks(more, objects, cache, classification, airport, law, msl=msl)
    notes.extend(f"object floor {n}" for n in deck_notes)
    floors = floors + more
    floor_ids = {i for f in floors for i in (f.object_id, *f.covers)}
    # #1918: an object cut stated by a placement the terrain reading hides
    # owns no ground either (``ground_shell.hidden_by_pack``)
    from ..airport.ground_shell import hidden_by_pack
    floor_ids |= {o.id for o in objects or () if hidden_by_pack(o)}
    if floor_ids:
        corridors = [c for c in corridors if not (set(c.objects) & floor_ids)]
        tstats.shell_claimed = tuple(sorted(set(tstats.shell_claimed) | floor_ids))
    tstats.refused.extend(n for n in notes if not n.startswith("object floor"))
    tstats.portals = floor_portals(tstats.portals, floors)
    return floors, list(corridors)


def floor_mouths(tunnels: _t.Sequence, floors: _t.Sequence, law) -> tuple[list, list[str]]:
    """``(tunnels, notes)``: every mapped bore whose MOUTH stands within
    ``bore_end_tolerance_m`` of a trench object's floor seats its mouth at
    that floor's own height at the nearest footprint point ("mouths seat at
    that floor", owner 2026-11-06) — over the bore law, the survey's road
    and the mouth-at-pavement slide alike (EGLL 11 west mouth: the lidar
    road under the portal pinned 16.16 where 11b's floor stands 17.16, and
    the drawn 11 / 11a stood 1.02 m over the cut).  Every other tunnel as
    it was."""
    from shapely.geometry import Point
    from shapely.ops import nearest_points

    from ..airport.object_floor import floor_z_at
    floors = [f for f in floors if owns_ground(f)]
    if not floors:
        return list(tunnels), []
    tol = float(law.tables.structures.tunnel.object.bore_end_tolerance_m)
    out, notes = [], []
    for tn in tunnels:
        if getattr(tn, "source", "") != "osm" or not tn.axis:
            out.append(tn)
            continue
        m = Point(tn.axis[0])
        best = min(((f.footprint.distance(m), f) for f in floors), key=lambda t: t[0])
        if best[0] > tol:
            out.append(tn)
            continue
        f = best[1]
        q = nearest_points(f.footprint, m)[0]
        z = float(floor_z_at(f.faces, [q.x], [q.y], edge_m=0.5)[0])
        if z != z:
            out.append(tn)
            continue
        note = (f"{tn.id}: the mouth {best[0]:.1f} m from {f.id} seats at that floor "
                f"{z:.2f} (was {tn.mouth_z:.2f}; #1903 'mouths seat at that floor')")
        # an absolute floor, pinned senior at the mouth (``portal_floor``):
        # never the bore's depth under the end cap's crest
        out.append(_dc.replace(tn, mouth_z=z, portal_floor=True,
                               depth_m=max(0.0, float(tn.mouth_dem_z) - z),
                               notes=(*tn.notes, note)))
        notes.append(note)
    return out, notes


def not_floors(records: _t.Sequence, floors: _t.Sequence) -> list:
    """``records`` (sunken roads, door wells — any reading with
    ``objects``) less those reading a trench object's floor or cover: the
    object's own floor is the cut there, read ONCE (KBNA
    ``Metropolitan-part2``: the sunken-road reading cut its plate's lowest
    y, 173.30, outside the floor's footprint, 0.38 m under the floor)."""
    ids = {pid for f in floors for pid, _r, _z in f.seats}
    return [r for r in records if not (set(getattr(r, "objects", ()) or ()) & ids)]


def decks_frame_off(floors: _t.Sequence, decks: _t.Sequence, law) -> tuple[list, list[str]]:
    """``(floors, notes)``: a bare floor (no cover, no deck of its own: a
    portal's road, ``airport/portal_floor``) read BESIDE an airside hard-deck
    bridge of its frame (``planar/deck_bridge``; it meets the deck within
    ``bore_end_tolerance_m``, the reach the portal's frame grows by) seats its
    own placement alone, on the road it cuts.  The frame's other placements,
    the bridge's walls, rims and deck panels, are the deck's ``members`` and
    move with it: one bridge, one zero, flush with its taxiway (KPHX
    TaxiwayBridgeC, whose walls stood 0.8 m off its deck; a floor UNDER the
    deck is refused where it is read, KBNA taxiway L).  Being in the frame
    alone is not enough: a shared datum hangs a whole airport off one origin
    (#2266)."""
    reach = float(law.tables.structures.tunnel.object.bore_end_tolerance_m)
    out, notes = [], []
    for f in floors:
        ids = {str(pid) for pid, _r, _z in f.seats}
        led = {} if f.covers or f.decks else {
            d.object_id: ids & set(d.members) - {str(f.object_id)} for d in decks
            if d.family in ("taxi", "runway")
            and shapely.Polygon(d.ring).distance(f.footprint) <= reach}
        rows = set().union(*led.values())
        if rows:
            f = _dc.replace(f, seats=tuple(s for s in f.seats if str(s[0]) not in rows))
            notes.append(f"{f.id}: {len(rows)} placement(s) of its frame are the hard-deck "
                         f"bridge {min(k for k, v in led.items() if v)}'s and move with its "
                         f"deck; the floor keeps its own")
        out.append(f)
    return out, notes


def pit_group(floors: _t.Sequence, objects: _t.Sequence) -> frozenset[str]:
    """The placements of every PIT an object floor owns (owner 2026-11-27T18:03Z,
    RULINGS 2026-11-27f): the floor object, its covers (the retaining walls),
    and every placement of its authored frame (``seats``) whose below-grade
    plan meets the floor's footprint -- what stands in the pit.  The floor
    reads the group at its authored seat, so none of it is a channel's wall or
    floor witness (§45 (13) (d), the built basins' rule): a flat channel datum
    read off the group's deepest solid and widened by its walls would stand
    the ground metres under the walls' outer feet.  A floor owning no ground
    (a hidden shell, ``owns_ground``) leaves its cut to the map's own laws and
    names no group."""
    by_id = {str(getattr(o, "id", "")): o for o in objects or ()}
    out: set[str] = set()
    for f in floors:
        if not owns_ground(f):
            continue
        out.update((f.object_id, *f.covers))
        for pid, _r, _z in f.seats:
            bg = getattr(by_id.get(pid), "below_grade", None)
            if bg is not None and not bg.is_empty and bg.intersects(f.footprint):
                out.add(pid)
    return frozenset(out)


def _between_walls(c, law):
    """A shell corridor's region between its walls' inner faces (its
    stations), widened by a wall's thickness — the trench a shell's own
    model floors; its outline can reach far past it (LGAV ``Trench_06``)."""
    from shapely.geometry import Polygon

    from ..airport.object_cut import valid_polygon
    left, right = c.stations_inner()
    if len(left) < 2:
        return None
    poly = valid_polygon(Polygon(list(left) + list(reversed(right))))
    t = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    return None if poly is None else poly.buffer(t, join_style="mitre")

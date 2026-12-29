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

import dataclasses as _dc
import typing as _t

import numpy as np
import shapely
from shapely.ops import substring, unary_union

from ..airport.object_floor import (
    FLOOR_REF,
    FLOOR_WALL_REF,
    SHELL,
    ObjectFloor,
    floor_portals,
    owns_ground,
    read_object_floors,
)
from ..airport.road_ways import low_roads, mapped_level, road_ways
from ..airport.runway_strip import strip_band
from ..classify.pad_cut_corridor import is_covered
from ..classify.roles import Cell
from ..classify.rules import load_rules
from ..geom import cut_faces as _cut_faces
from ..geom import cut_lines as _cut_lines
from ..geom.authored_ground import NEAR_M, PAD_ROLE, ROLE_OF, STEP_M, ground_fit, on_triangles
from ..geom.dsf_cell import cell_diagonal_m
from ..geom.fixed_overlay import OVERLAY_GRID_M, fixed_difference
from ..geom.parts import areal_part, densified_parts, line_parts, polygon_parts_with_area
from ..geom.plane_groups import plane_fit_m, plane_groups
from ..geom.valid_area import valid_area
from ..geom.vector import unit_vector
from ..law.tables import ground_fit_figures, is_rigid_role, road_terrain_cap, role_side, storey_m
from ..model.planar import ROAD_ROLES
from ..model.road_clearance import ribbon_half_width_m
from ..model.stage_one import deriving
from ..model.structures import AUTHORED, UNDER_ROAD
from .bank_cut import bank_width
from .cell_knife import knife_cells
from .deck_carve import end_walls
from .floor_decks import floor_decks
from .structure_approach import approach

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
                          ) -> tuple[_t.Any, list[ObjectFloor], tuple]:
    """``(classification, floors, walled cuts)`` of the pack's authored
    ground (``airport/authored_ground``; spec msfs-terrain-schema2 §3): one
    face per pad and floor of the file, at its corners, under the role of what
    it is (``geom/authored_ground.ROLE_OF``: a cut alone is ``tunnel_trench``,
    owner RULINGS 2026-12-22b), and the airport's cells cut at them and under
    his ``bridges`` (``planar/deck_generated.author_decks``).  The ground there is his
    on the full map where he drew it a storey under the deck, off the walls at its two
    ends (owner RULINGS 2026-12-25a), and the carve's (``planar/deck_carve``)
    everywhere else (MEASURED KDFW 32.89389,-97.01576: his pad 4.9 m over the road).

    An edge is SHARED where a contact runs, where the next authored face
    stands level with it, and where our pavement, road or ground lies beyond:
    ours meets his there at his height, with no wall or rim between (owner
    RULINGS 2026-12-21d; an open edge takes a bank, :func:`_open_edges`).  It
    is a STEP -- a void band as an object floor's -- along a wall of the file
    (inside the face at its foot, on our ground where that is) and along an
    authored face standing more than ``shell_rim_ground_m`` higher (inside the
    lower face); a road over the edge has none.  So is the edge of a pad of ours
    a storey off the survey under pavement (:func:`_storey_edges`).
    STAGE 1'S MAP (docs/SEATING-CONTRACT.md: solve the airside, lock it, then
    carve) holds the shapes at the airside's level alone: his cuts, road levels
    and ramps, the ground under his decks and roads, every wall and bank are
    the full map's.  The pavement drawn over them is cut out of both maps.
    WHO YIELDS inside the author's ground (master 2026-12-20b): the runway
    alone keeps its own law, so the face stops a band short of it (counted);
    every other cell, pavement aircraft use included, is cut and takes the
    authored height."""
    from .walled_cuts import authored_cuts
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
    plans, through, beside_road = _roads_through(airport, plans, law, band, notes, to_ll)
    own = unary_union([q for _s, _k, q in plans])
    his = own if deriving() else unary_union([own, decks])    # (nothing of ours under them)
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    paved = unary_union([p for p, c in zip(polys, cells, strict=True)
                         if not is_rigid_role(law, c.role)
                         and (c.role == "groundside_pavement"
                              or role_side(law, c.role) == "airside")]).difference(his)
    street = unary_union([p for p, c in zip(polys, cells, strict=True) if c.role in ROAD_ROLES
                          or c.role == "groundside_pavement"]).difference(his)
    # (two points this near may be one point of the map's grid)
    walls = None if deriving() or not g.walls or not len(g.walls[0]) else _AtWalls(
        g, law, float(airport.frame.origin[0]), unary_union([
            p for p, c in zip(polys, cells, strict=True) if c.role not in ROAD_ROLES
            and role_side(law, c.role) == "airside"]).difference(his), plans,
        lambda s, xy: airport.dem.z_many(*xy.T) - lies.get(s.structure, 0.0))
    inside = _steps(g, plans, band, float(
        law.tables.emit.identity.min_distinct_spacing_m) * 2.0 ** 0.5, level, notes, to_ll,
        _storey_edges(airport, g, plans, (paved, street), law, band, notes, to_ll, walls), walls)
    own = unary_union([q for _s, _k, q in plans])
    inside = [areal_part(v.difference(through)) for v in inside]
    # a wall holds its own line where the author's ground is at its foot; where
    # ours is, his edge has no contact (MEASURED KDFW: an apron tip took the
    # top of a bridge approach, 6.7 m over the stands 11 m away); a sliver is
    # the wall's own line beside the edge of the ground it holds
    low = [s.low_strip(band).intersection(own).buffer(-_SAME_M, join_style="mitre")
           .buffer(_SAME_M, join_style="mitre") for s in g.of("wall")]
    shared = unary_union([s.line.buffer(_SAME_M, cap_style="flat") for s in g.of("contact")]
                         + [s.line.buffer(_SAME_M).intersection(
                                q.buffer(2.0 * _SAME_M, join_style="mitre"))
                            for s, q in zip(g.of("wall"), low, strict=True)
                            if q.area > 0.5 * band * band])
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
    ob = law.tables.structures.tunnel.object
    for (s, k, q), void in zip(plans, inside, strict=True):
        fid = f"{FLOOR_REF}ag{s.structure}.{s.n}" + (f".{k}" if k else "")
        wall = FLOOR_WALL_REF + fid[len(FLOOR_REF):]
        # (on a grid: a plain difference keeps a line of no width along a strip
        # another face's strip ends at, and the wall took his foot's height at
        # its top there -- MEASURED KMRY 36.58697,-121.84962: a 3 m notch)
        # (along a strip a face that bends has a point every ``wall_sample_m``: MEASURED KPHX
        # 33.436000,-112.006525: one edge of 52 m lay 0.21 m off the ramp between its ends)
        bends = plane_fit_m(s.triangles()) > float(ob.floor_plane_fit_m)
        floor = _parts(fixed_difference(q, shapely.segmentize(void, float(ob.wall_sample_m))
                                        if bends else void))
        # a face of the file's own heights keeps every point of it (a point on
        # a straight edge carries its own height: converter PLANAR = False)
        role = ROLE_OF.get(s.cls, PAD_ROLE)
        for f in floor:
            # (what a taxiway's bridge comes down on is the taxiway it cuts)
            way = None if s.cls not in ROLE_OF or g.on_road(s) else over(f)
            new += [(role if way is None else way.role, fid, c)
                    for c in (_corners(f) if len(set(s.z)) == 1 else [f])]
            letters.update({} if way is None else {fid: way.code_letter})
        new += [("retaining_wall", wall, c) for c in _parts(void)]
        floors.append(ObjectFloor(fid, f"structure {s.structure}", g.path.rsplit("/", 1)[-1], (),
                                  0.0, float(min(s.z)), q, s.triangles(), kind=AUTHORED,
                                  clearance_m=0.0, bank_m=float(s.blend_m or 0.0)))
    new += [("retaining_wall", FLOOR_WALL_REF + f"ag{s.structure}.{s.n}", q)
            for s, side in beside_road for q in _parts(side)]
    # a wall with our ground at its foot: the band is ours, outside his face
    at = shapely.STRtree([q for _s, _k, q in plans])
    sides = unary_union([q for _s, q in beside_road])
    taken = unary_union([own, off_runway, decks, through, sides,
                         *(walls.behind if walls is not None else ())])
    foot = [areal_part(fixed_difference(s.low_strip(band), taken)) for s in g.of("wall")]
    beside = [at.query_nearest(s.line.interpolate(0.5, normalized=True), max_distance=band)
              for s in g.of("wall")]
    new += [("retaining_wall", FLOOR_WALL_REF + floors[int(i[0])].id[len(FLOOR_REF):], q)
            for p, i in zip(foot, beside, strict=True) if len(i) for q in _parts(p)]
    # (the pavement on a deck the file states is the deck's: his floor runs under it)
    knife = valid_area(unary_union([own, decks, sides, *(s.polygon for s in g.of("deck")), *foot]))
    if deriving():
        flush = {f.id for f, (s, _k, _q) in zip(floors, plans, strict=False) if not g.on_road(s)}
        floors = [f for f in floors if f.id in flush]
        new = [c for c in new if c[1] in flush]
    else:
        roads, limited, road_cells = _under_roads(
            airport, g, unary_union([own, decks]),
            (cells, polys, runway), law, band, notes, to_ll)
        new += road_cells
        floors += roads
        knife = valid_area(unary_union([knife, limited]))
        floors = _open_edges(floors, knife, unary_union(
            [*polys, shared, *(shapely.Polygon(q.exterior) for r, _i, q in new
                               if r == "retaining_wall")]), airport.dem, law, notes)
    count: dict[str, int] = {}
    fresh = []
    for role, ref, q in new:
        k = count[ref] = count.get(ref, -1) + 1
        fresh.append(Cell(0, role, ref + (f"#{k}" if k else ""), tuple(q.exterior.coords)[:-1],
                          tuple(tuple(h.coords)[:-1] for h in q.interiors), None,
                          letters.get(ref), role_side(law, role), "structure", {}))
    out, n_cut = knife_cells(cells, polys, knife, law, _RUNWAY_FAMILY, cut_pads=True,
                             mark=MARK, new_cells=fresh)
    if walls is not None and walls.behind:
        out = _up_to_walls(out, walls.behind, law, notes)
    notes.append(f"{len(plans)} face(s) of {len(g.ground())} pad(s) and floor(s), "
                 f"{len(bridges)} bridge(s): {own.area:.0f} m2 of ground, {n_cut} cell(s) cut")
    cl = _dc.replace(classification, cells=tuple(out),
                     cut_lines=tuple(lines_off(classification.cut_lines, knife)),
                     keepouts=(*classification.keepouts, *(
                         tuple(p.exterior.coords)[:-1] for p in _parts(knife))))
    if deriving():
        return cl, floors, ()
    walled, wall_notes = authored_cuts(airport, law, g, plans, floors)
    notes += wall_notes
    return cl, floors, walled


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


def _higher_runs(ln, rise, level: float, step: float):
    """``(run, height)`` per stretch of the line ``ln`` along which one side
    stands more than ``level`` over the other: ``rise`` at points of it, read
    every ``step``; the height is the run's largest, signed as ``rise``."""
    xy = shapely.get_coordinates(ln.segmentize(step))
    dz = rise(xy)
    dz = np.where(abs(dz[1:]) > abs(dz[:-1]), dz[1:], dz[:-1])
    over = np.sign(dz) * (abs(dz) > level)
    for r in np.split(np.arange(len(over)), np.flatnonzero(np.diff(over)) + 1):
        if ln.length > 2.0 * _SAME_M and over[r[0]]:
            yield shapely.LineString(xy[r[0]:r[-1] + 2]), over[r[0]] * abs(dz[r]).max()


def lies_over(airport, g, law) -> dict[int, float]:
    """What the shift of each structure will be near: how far the survey lies over
    his heights where his ground meets it (``geom/authored_ground.ground_fit``)."""
    fit = ground_fit(g, airport.dem, **ground_fit_figures(law))
    return {k: d for k, (d, spread) in fit.items() if np.isfinite(spread)}


def _roads_through(airport, plans, law, band: float, notes: list[str], to_ll
                   ) -> tuple[list[tuple], _t.Any, list[tuple]]:
    """``(plans, the corridors, [(shape, its side walls)])``: NO STEP ALONG A
    ROAD (docs/SEATING-CONTRACT.md).  Where a mapped road on the ground
    (:func:`low_roads`) runs from one of his levels to another and is too short
    between them for the steepest grade a road takes (``road_terrain_cap``), the
    HIGHER gives way along the road (spec lcarve E 5) from its edge as far as
    the road needs to climb, no further than it lies there, and where the way ends
    on it along the road that runs on from there (MEASURED KDFW 32.89863,-97.03897:
    4 m up in 8, two ways that end where they join): under his
    upper floor the ground is the lower road's.  The corridor is the road's
    width; a wall band parts it from what stays of the higher level on either
    side.  (No way lies on a level a trench gives, ``airport/underside_grid.ways_off``:
    this is the road between two of his levels elsewhere, MEASURED KMRY 36.591802,
    -121.855685: two floors 0.48 m apart along the perimeter road.)"""
    cap = road_terrain_cap(law)
    tree = shapely.STRtree([q for _s, _k, q in plans])
    cut: dict[int, list] = {}
    through = []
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
            through.append(way.buffer(half, cap_style="flat"))
            cut.setdefault(face, []).append(way.buffer(half + band, cap_style="flat"))
            end, rest = (s1, short - (s1 - s0)) if rise > 0.0 else (s0, short - (s1 - s0))
            if rest > _SAME_M and min(end, ln.length - end) <= _SAME_M:
                (x0, y0), (x1, y1) = (ln.interpolate(p).coords[0] for p in (
                    end, end + (-1.0 if rise > 0.0 else 1.0) * min(1.0, ln.length)))
                on = substring(shapely.LineString(approach((x0, y0), unit_vector(
                    (x0, y0), (x1, y1)), airport.osm_ways, rest)), 0.0, rest)
                bend = shapely.Point(x0, y0)
                wide = [unary_union([bend.buffer(r), on.buffer(r, cap_style="flat")])
                        for r in (half, half + band)]
                through.append(wide[0].intersection(plans[face][2]))
                cut[face].append(wide[1])
            notes.append(f"authored_road_through: {run[1] - run[0]:.1f} m of road through "
                         f"{_named(plans[face][0])} at {_ll(to_ll, way)}, {abs(rise):.2f} m "
                         f"over {_named(plans[i if rise > 0.0 else j][0])}")
            if run[1] - run[0] >= s1 - s0 - _SAME_M:
                del spans[up]
                k = max(k - 1, 0)
            else:
                spans[up] = [run[1], s1, face] if rise > 0.0 else [s0, run[0], face]
                k += rise > 0.0
    if not through:
        return plans, shapely.Polygon(), []
    roads = unary_union(through)
    out, sides = [], []
    count: dict[int, int] = {}
    for i, (s, _k, q) in enumerate(plans):
        left = [q]
        if i in cut:
            wide = unary_union(cut[i])
            sides.append((s, areal_part(fixed_difference(wide.intersection(q), roads))))
            left = _parts(fixed_difference(q, wide))
        for part in left:
            out.append((s, count.setdefault(s.n, 0), part))
            count[s.n] += 1
    return out, roads, sides


class _AtWalls:
    """BOTH LEVELS END AT THE WALL (owner 2026-12-29: "the low side polygon welded to or
    slightly inside the wall, then a gap with no shapes, then the high side polygon"):
    where a lower level meets a higher one and his models show a face to the lower
    (``geom/cut_lines.strip_faces`` over ``Ground.walls``), the lower ends on that face and
    the higher begins the least two lines of the map can lie apart behind it, whichever
    side of the wall the two were drawn to meet on.  Aircraft pavement keeps the ground it
    has (``still``)."""

    def __init__(self, g, law, lat: float, still, plans, survey=None):
        ident, ob = law.tables.emit.identity, law.tables.structures.tunnel.object
        self.s, self.step = cell_diagonal_m(lat), float(ident.min_distinct_spacing_m)
        self.thick = float(ob.wall_face_max_thickness_m)
        self.near = 0.5 * self.thick + self.step / 2.0 ** 0.5
        self.reach = self.thick + self.step / 2.0 ** 0.5
        self.level = float(ob.shell_rim_ground_m)
        self.foot = float(law.tables.structures.outline_groups.wall_min_h_m)
        self.tris = _cut_faces._CutTriangles(g.walls[0], float(
            law.tables.structures.walled_plate.wall_normal_y_max))
        self.still, self.plans = still, plans
        #: the survey round points as a structure's own heights read it
        self.survey = survey
        self.tree = shapely.STRtree([q for _s, _k, q in plans])
        #: ``(low face, high face or None, along their edge, the low side of it, the step,
        #: what lies behind it, before it)``
        self.moves: list[tuple] = []
        #: behind the walls our own cells stand over
        self.behind: list = []

    def _strip(self, line):
        """The step behind ``line``: wide enough that its two sides stay two on the map's grid."""
        d = np.diff(np.asarray(line.coords), axis=0)
        slant = (np.hypot(*d.T) / abs(d).max(1)).max()
        return self._side(line, -self.step * slant)

    @staticmethod
    def _side(line, off: float):
        return shapely.make_valid(line.buffer(off, single_sided=True, join_style="mitre",
                                              mitre_limit=2.0))

    @staticmethod
    def _both(a, b):
        return areal_part(shapely.intersection(a, b, grid_size=OVERLAY_GRID_M))

    def over(self, s, xy) -> np.ndarray:
        """What stands over the lower side of the wall ``s`` he states: its top, or the ground
        behind it (MEASURED KPHX 33.435813,-112.024499: the top at the floor, the ground 6 m up)."""
        xy = np.asarray(xy, float)
        turn = np.arange(8) * np.pi / 4.0
        ring = self.reach * np.column_stack([np.cos(turn), np.sin(turn)])
        return s.at(xy) if self.survey is None else np.maximum(s.at(xy), np.max(
            [self.survey(s, xy + q) for q in ring], axis=0))

    def _low(self, k: int, at, z: float) -> bool:
        """Is face ``k`` at the point ``at`` on the lower level ``z`` too?"""
        return float(self.plans[k][0].at(at.coords)[0]) <= z + self.level

    def _solid(self, run, line, low, up) -> bool:
        """Is what stands between ``line`` and the edge ``run`` behind it one solid, thick
        enough to hold the whole step where it is?"""
        seen = []
        for d in np.arange(0.5, run.length, 1.0):
            at = run.interpolate(d)
            if line.distance(at) > self.reach + self.step:
                continue
            a, b = (np.array(run.interpolate(d + e).coords[0]) for e in (-0.1, 0.1))
            n = np.array([a[1] - b[1], b[0] - a[0]]) / np.hypot(*(b - a))   # (to the low side)
            xy = np.array(at.coords)
            seen.append(line.distance(at) >= 2.0 * self.step and _cut_faces.shown_face(
                self.tris, xy[0], n, float(low(xy)[0]), float(up(xy)[0]), self.step) is not None)
        return 2 * sum(seen) > len(seen)

    def meet(self, i: int, j: "int | None", run, up) -> list:
        """Face ``i`` of the plans under face ``j`` (``None``: our cells), at ``up`` along
        their edge ``run``: the step at the walls there; what of ``run`` has no wall."""
        ring = list(run.coords)             # (less where one edge turns round the other's corner)
        while len(ring) > 2 and np.hypot(*np.subtract(ring[0], ring[1])) <= 2.0 * _SAME_M:
            del ring[0]
        while len(ring) > 2 and np.hypot(*np.subtract(ring[-1], ring[-2])) <= 2.0 * _SAME_M:
            del ring[-1]
        run, (s, _k, p) = shapely.LineString(ring), self.plans[i]
        if self._side(run, _SAME_M).intersection(p).area < self._side(
                run, -_SAME_M).intersection(p).area:
            run = run.reverse()             # (the walls' own reading: the low side on the left)
        # (between two pieces of the lower level no wall is looked for, and none stands there
        # but where the further one leaves the map no room for its own)
        mid = run.interpolate(0.5, normalized=True)
        z = float(s.at(mid.coords)[0])
        inner = unary_union([self.plans[int(k)][2].buffer(_SAME_M) for k in self.tree.query(
            run, predicate="dwithin", distance=_SAME_M) if k not in (i, j) and self._low(
                int(k), mid, z)])
        rest = [q for q in _lines(run.intersection(inner)) if fixed_difference(self._side(
            q, -self.step * 2.0 ** 0.5), inner).area > _SAME_M * q.length]
        for part in _lines(run.difference(inner)):
            rest += self._met(i, j, part, s.at, up) if part.length > self.thick / 2.0 else [part]
        return [q for q in rest if q.length > 2.0 * _SAME_M]

    def _met(self, i: int, j: "int | None", run, low, up) -> list:
        ring = list(run.coords)
        top = up(np.array(ring))
        faces, _ways = _cut_lines.strip_faces(
            ring, [*zip(top[:-1], top[1:], strict=True), None],
            lambda q: float(low(np.asarray(q)[None])[0]), self.tris, self.s, self.step,
            self.thick, 2.0 * _SAME_M, self.reach, self.foot)
        lines: list = []
        for f in sorted(faces, key=lambda f: run.project(shapely.Point(f.low[0]))):
            # (two walls that end no further apart than one is thick are a corner)
            if lines and np.hypot(*np.subtract(lines[-1][-1], f.low[0])) <= self.thick \
                    and shapely.LineString(lines[-1] + f.low).is_simple:
                lines[-1] += f.low
            else:
                lines.append(f.low)
        here = run.buffer(self.reach + self.s, cap_style="flat", join_style="mitre")
        left = self._side(run, self.reach + self.s)
        rest = run
        for line in map(shapely.LineString, lines):
            before = self._both(self._side(line, self.reach), here)
            front = areal_part(unary_union([q for q in polygon_parts_with_area(
                                                fixed_difference(before, left))
                                            if q.dwithin(run, _SAME_M)]))
            if self._both(front, self.still).area > _SAME_M or front.area > \
                    self.near * line.length or self._solid(run, line, low, up):
                continue        # (aircraft pavement stands before the wall, or it is far behind)
            strip = areal_part(self._strip(line))
            back = fixed_difference(self._both(self._side(line, -self.reach), here), strip)
            self.moves.append((i, j, here, left, strip, back, front))
            rest = rest.difference(self._side(line, self.reach + self.step).union(
                self._side(line, -self.reach - self.step)))
        return _lines(rest)

    def drawn(self) -> list:
        """The steps per face, the plans changed to end at them."""
        plans = self.plans
        add: dict[int, list] = {}
        less: dict[int, list] = {}
        steps: list[list] = [[] for _ in plans]
        for i, j, here, left, strip, back, front in self.moves:
            hit = [int(k) for k in self.tree.query(shapely.box(*unary_union(
                [strip, back, front]).bounds)) if k != i and k != j]
            z = float(plans[i][0].at(left.representative_point().coords)[0])
            under = self._both(back, left)
            mates = [k for k in hit for q in [self._both(plans[k][2], unary_union([under, strip]))]
                     if q.area > 0.0 and self._low(k, q.representative_point(), z)]
            others = unary_union([self.still, *(plans[k][2] for k in hit if k not in mates)])
            strip, back, front, under = (fixed_difference(q, others)
                                         for q in (strip, back, front, under))
            front = fixed_difference(front, unary_union([plans[k][2] for k in mates]))
            # (a wall that goes on past where the two meet parts nothing there)
            strip = self._both(strip, unary_union([here, *(
                plans[k][2] for k in (i, j) if k is not None)]))
            if j is None:
                self.behind.append(back)
            else:
                add.setdefault(j, []).append(unary_union([under, fixed_difference(
                    back, unary_union([plans[k][2] for k in (i, *mates)]))]))
                less.setdefault(j, []).extend((strip, front))
            add.setdefault(i, []).extend((strip, front))
            less.setdefault(i, []).append(under)
            for k in mates:
                less.setdefault(k, []).extend((under, strip))
            steps[i].append(strip)
        taken: list = []
        for i in sorted({*add, *less}):
            s, k, q = plans[i]
            gone = unary_union([*less.get(i, ()), *(t for t in taken if t.intersects(q) or any(
                t.intersects(u) for u in add.get(i, ())))])
            got = fixed_difference(unary_union([q, *add.get(i, ())]), gone)
            plans[i] = (s, k, got)
            taken.append(fixed_difference(got, q))
        return steps


def _up_to_walls(cells, behind, law, notes: list[str]) -> list:
    """``cells`` with the ground ``behind`` a wall that none of them covers given to the road
    or the lot along most of its edge.  (Beside aircraft pavement, whose outline stays, it is
    the open ground's.)"""
    cells = list(cells)
    polys = [shapely.make_valid(shapely.Polygon(c.ring, c.holes)) for c in cells]
    tree = shapely.STRtree(polys)
    free = unary_union(behind)
    free = fixed_difference(free, unary_union([
        polys[int(i)] for i in tree.query(free, predicate="intersects")]))
    ours = [c.role in (*ROAD_ROLES, "groundside_pavement")
            and not c.ref.startswith(FLOOR_REF + "ag") for c in cells]
    given = left = 0.0
    gap = float(law.tables.emit.identity.min_distinct_spacing_m)
    for q in _parts(free):
        near = q.buffer(gap, join_style="mitre")
        by = [int(i) for i in tree.query(near, predicate="intersects")]
        along = {i: polys[i].boundary.intersection(near).length for i in by if ours[i]}
        i = max(along, key=lambda i: (along[i], -i), default=None)
        if i is not None:
            # (to its edge, across what the map would close)
            to = fixed_difference(near.intersection(polys[i].buffer(gap, join_style="mitre")),
                                  unary_union([polys[k] for k in by if k != i]))
            got = max(_parts(unary_union([polys[i], to, q])), key=lambda g: g.area)
            given += got.area - polys[i].area
            polys[i] = got
            cells[i] = _dc.replace(cells[i], ring=tuple(got.exterior.coords)[:-1],
                                   holes=tuple(tuple(h.coords)[:-1] for h in got.interiors))
        else:
            left += q.area
    if given or left:
        notes.append(f"authored_wall_top: {given:.0f} m2 behind the walls to the road or lot on "
                     f"them, {left:.0f} m2 open ground")
    return cells


def _near(ground):
    """``ground`` read in the box of a shape: cut once into tiles, so that a face reads
    what lies near it (MEASURED KMRY: 445 faces, each against the whole airport's
    pavement, 23 s; so, 2 s).  Not ``clip_by_rect``: GEOS stops on a spike of one."""
    tiles, todo = [], [ground]
    while todo:
        q = todo.pop()
        x0, y0, x1, y1 = q.bounds if not q.is_empty else (0.0,) * 4
        if shapely.get_num_coordinates(q) <= _TILE_CORNERS:
            tiles.append(q)
            continue
        x, y = ((x0 + x1) / 2.0, y1) if x1 - x0 > y1 - y0 else (x1, (y0 + y1) / 2.0)
        todo += [areal_part(q.intersection(shapely.box(*b))) for b in (
            (x0, y0, x, y), (x if x < x1 else x0, y if y < y1 else y0, x1, y1))]
    tree = shapely.STRtree(tiles)

    def near(q):
        box = shapely.box(*q.bounds)
        return areal_part(unary_union(tree.geometries[tree.query(
            box, predicate="intersects")]).intersection(box))
    return near


def _storey_edges(airport, g, plans, beside, law, band: float, notes: list[str], to_ll,
                  walls: "_AtWalls | None" = None) -> list:
    """Per face of ``plans`` the strips inside it (``band`` wide) along the edges
    where pavement (``beside``: any but a road; a road or a lot) meets it at
    another level, so the two sides share no vertex and the wall is between them:
    the edge of a road, a cut or a bank of his (``Ground.on_road``) or of a pad of
    ours (``Ground.added``) a storey off the pavement, another floor of the
    building (the solve's own test, ``constraints/object_floor._kept_airside``;
    nearer, one surface: the pavement's), or behind a wall model of his
    (``Ground.retaining``) or a wall a trench ends at (``Ground.shut``: no road comes
    in there) ``shell_rim_ground_m`` off any ground, and as far under it along a ramp of
    his between walls (``Ground.between``), and all along where a level goes on to a wall
    for the road behind it (:attr:`Shape.meets` ``wall``); and of a level of
    his that a road or a lot runs beside a storey down (:func:`lies_over`;
    MEASURED KPHX 33.43500,-112.03300: a station's slab 6.4 m over the street
    pulled five roads up to it), and of a pad of ours that has one a storey UP beside
    it (MEASURED KPHX 33.436189,-112.002083: a road 5 m down on the corner of a pad
    that runs on under the wall), or a mapped road that no pavement is drawn for a storey
    down with no room for a bank (33.433922,-111.982963: 2 m off a garage's pad).  With no
    wall model a storey is a wall only where a road runs on its low side (owner
    2026-12-23; ``Ground.roads``, :func:`low_roads`): a pier's pad has the apron
    come down to it (MEASURED KPHX: 428 m of wall round pier B2).  The heights
    are solved after the map is cut: the pavement's is read off the survey, at
    the edge and the narrowest bank (``bank_min_width_m``) past it.  A
    structure that keeps no contact finds its own level round it (its shift):
    what of it stands a storey off that has a wall.
    Where a mapped road crosses the edge it stays open, the road's width and
    the band's (his road's: a road at grade only, one mapped over it passes
    above); a road under a building (``is_covered``) climbs no storey there.
    MEASURED KPHX: Terminal 4's ground floors stood up to 5.2 m in the ground,
    27 apron vertices of their pad at the apron's 345 m over its 339.08; an
    apron between his ramp and a pad 1.8 m over it had no legal height."""
    out: list[list] = [[] for _ in plans]
    paved, street = beside
    held = areal_part(unary_union([paved, *(q for _s, _k, q in plans)]))
    if g.outlines is None or paved.is_empty and street.is_empty:
        return out
    paved, street, held = _near(paved), _near(street), _near(held)
    kept = lies_over(airport, g, law)
    met = {c.structure for c in g.of("contact") if c.meets == "airside"}
    ways = [(w, ln) for w, ln in road_ways(airport.osm_ways) if not is_covered(w.tags)]
    tree = shapely.STRtree([ln for _w, ln in ways])
    streets = low_roads(airport.osm_ways, law)
    joined: dict = {}
    for s, _k, p in plans:
        if s.n in g.added:
            joined.setdefault((s.structure, frozenset(s.z)), []).append(p.buffer(_SAME_M))
    joined = {k: shapely.get_parts(unary_union(v)) for k, v in joined.items()}
    down = shapely.STRtree([ln.buffer(half, cap_style="flat") for ln, half in streets])
    ends_at = unary_union([] if g.shut is None else [g.shut.buffer(band)])
    stood = unary_union([ends_at, *(w.poly.buffer(_SAME_M) for w in g.retaining)])
    rim_m = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    past_m = float(law.tables.emit.design.bank_min_width_m)
    turn = np.arange(8) * np.pi / 4.0
    ring = past_m * np.column_stack([np.cos(turn), np.sin(turn)])

    def facing(s, p, ground, lies):
        """The edge of the face ``p`` that ``ground`` meets, and what that lies over
        ``s`` at points of it, his heights ``lies`` lower than they will be."""
        beyond = ground(p.buffer(band + past_m))
        edge = p.boundary.intersection(beyond.buffer(_SAME_M))

        def rise(xy):
            # (the survey slopes across a wall: read it past the slope too)
            at = np.concatenate([xy[None], xy + ring[:, None]])
            dz = airport.dem.z_many(*at.reshape(-1, 2).T).reshape(at.shape[:2]) - s.at(xy) - lies
            dz[1:][~shapely.contains_xy(beyond, *at[1:].reshape(-1, 2).T).reshape(
                len(ring), -1)] = 0.0
            return np.take_along_axis(dz, abs(dz).argmax(0)[None], 0)[0]
        # (pavement nearer than the wall is wide leaves no room for a slope;
        # not the side that runs off from where they touch)
        return unary_union([edge, *(ln for ln in _lines(p.boundary.intersection(
            beyond.buffer(band)).difference(edge)) if ln.length > 1.5 * band)]), rise

    def foot(s, p, lies, cells):
        """The open ground beside a level ``s`` where the bank to the roads and lots
        ``cells`` and the mapped roads by it has no room (``pit_bank``: it stands
        half its width off them), and those cells.  A road's side may lie on a pad of ours
        (it is a guess's edge), its middle not.  (Pads of ours that join at one height are
        one level: MEASURED 33.434775,-111.982348, a corner piece 2.5 m up had a bank.)"""
        whole = next((q for q in joined.get((s.structure, frozenset(s.z)), ())
                      if q.intersects(p)), p) if s.n in g.added else p
        xy = shapely.get_coordinates(whole.exterior.segmentize(past_m))
        up = float(np.nanmax(s.at(xy) + lies - airport.dem.z_many(*xy.T)))
        if up < storey_m(law):
            return cells
        near = 0.5 * bank_width(up, law)
        here = p.buffer(near + band)
        roads = [q for i in down.query(here) for q in shapely.get_parts(
            down.geometries[i].intersection(here))
            if not (streets[i][0].intersection(q) if s.n in g.added else q).intersects(p)]
        bank = areal_part(fixed_difference(unary_union(
            [*roads, cells(here).intersection(here)]).buffer(near), held(here.buffer(near))))
        return lambda q: areal_part(unary_union([cells(q), bank.intersection(
            shapely.box(*q.bounds))]))
    faces = shapely.STRtree([q for _s, _k, q in plans])
    left = []       # (what of a face's edge with the pavement has no wall yet)

    def wall(i, run, dz, rise):
        rest = [run] if walls is None or dz < 0.0 else walls.meet(
            i, None, run, lambda xy: plans[i][0].at(xy) + rise(xy))
        out[i] += [q.buffer(band, cap_style="square", join_style="mitre") for q in rest]
        notes.append(f"authored_storey_wall: {run.length:.1f} m of {_named(plans[i][0])} at "
                     f"{_ll(to_ll, run)}, the pavement {dz:+.2f} m off it")
    for i, (s, _k, p) in enumerate(plans):
        low = s.n not in g.added and g.on_road(s)
        if s.structure not in kept and not low:
            continue
        # (his own ground where it will stand, not where he drew it: MEASURED KPHX
        # 33.436271,-111.998247, a wall across the top of a ramp that meets its road;
        # a storey off where he meets the airside is another floor, no way he will move)
        lies = kept.get(s.structure, 0.0)
        if s.structure in met and (s.n in g.added or abs(lies) >= storey_m(law)):
            lies = 0.0
        edge, rise = facing(s, p, paved, lies)
        street_edge, over = (shapely.LineString(), rise) if low else facing(s, p, *(
            (street, lies) if s.n in g.added else
            (foot(s, p, kept[s.structure], street), kept[s.structure])))
        sheer, fall = shapely.LineString(), rise
        if s.n in g.added:              # (a lot's is the pavement's, above)
            street_edge = fixed_difference(street_edge, edge.buffer(_SAME_M))
            # (it moves with his ground: MEASURED, 1.4 m)
            sheer, fall = facing(s, p, foot(s, p, kept[s.structure], lambda _q: shapely.Polygon()),
                                 kept[s.structure])
            sheer = fixed_difference(sheer, unary_union([edge, street_edge]).buffer(_SAME_M))
        # (behind a wall model: any ground, and no storey asked)
        # (to the next piece of his ground or ours the step is :func:`_steps`')
        on = unary_union([plans[j][2].buffer(_SAME_M) for j in faces.query(
            p, predicate="dwithin", distance=_SAME_M) if j != i])
        behind = fixed_difference(p.boundary.intersection(stood), on)
        ends = unary_union([edge, behind, street_edge, sheer])
        gaps = [(mapped_level(ways[j][0].tags, law) > 0, ways[j][1].intersection(ends).buffer(
            ribbon_half_width_m(ways[j][0].tags, law) + band))
            for j in tree.query(ends, predicate="intersects")]
        open_ = fixed_difference(unary_union(
            [q for over_it, q in gaps if not (low and over_it)]), ends_at)
        # (of a lot a taxiway comes down on, the sides alone)
        runs = [(q, dz, rise) for at, off in (
                    (behind, 0.0 if s.meets == "wall" else rim_m),
                    (fixed_difference(edge, behind), storey_m(law)))
                for ln in _lines(fixed_difference(at, open_))
                for q, dz in _higher_runs(ln, rise, off, 2.0 * band)
                if s.n not in g.added and g.on_road(s, shapely.get_coordinates(q)) or
                s.n in g.added and (off <= rim_m or (s.n in g.roads if dz > 0 else len(down.query(
                    q.buffer(past_m).difference(p), predicate="intersects"))))]
        runs += [(q, dz, over) for ln in _lines(street_edge.difference(open_))
                 for q, dz in _higher_runs(ln, over, storey_m(law), 2.0 * band)
                 if (dz > 0 and s.n in g.roads if s.n in g.added else dz < 0)]
        # (as far as the road leaves no room, the level a storey up somewhere: the shift is a
        # guess yet, and a side does not end where the drop is a hand's breadth less)
        runs += [(q, dz, fall) for ln in _lines(sheer.difference(open_))
                 for q, dz in _higher_runs(ln, fall, rim_m, 2.0 * band) if dz < 0]
        if low and s.key in g.between:      # (its sides, as far as they are in the ground)
            runs += [(q, dz, rise) for ln in _lines(
                         fixed_difference(p.boundary, unary_union([on, open_])))
                     for q, dz in _higher_runs(ln, rise, rim_m, 2.0 * band) if dz > 0]
        for run, dz, off in runs:
            wall(i, run, dz, off)
        # (his own floor meets the pavement where he drew it, in its reach)
        his = [c.line.buffer(_SAME_M) for c in g.of("contact")
               if s.n not in g.added and c.structure == s.structure and c.line.intersects(edge)]
        left.append((i, s, rise, edge.difference(unary_union([open_, *his, *out[i]]))))
    # a wall goes on from its end to the next one, and along a ramp of his to
    # where the levels meet (a pad of ours that is no storey off: the pavement
    # comes to it)
    # (MEASURED KPHX: a vertex between two walls held a taxiway 3 m down on
    # the road level; an apron at a wall's end was to be at a ramp's 342.2 m
    # and, 1 m on, at a pad's 343.4)
    line = unary_union([b for v in out for b in v])
    for i, s, rise, rest in left:
        for ln in _lines(rest.difference(line)):
            for q, dz in _higher_runs(ln, rise, rim_m, 2.0 * band):
                if shapely.dwithin(shapely.boundary(q), line, _SAME_M) and (
                        s.n not in g.added or q.length <= 2.0 * band):
                    wall(i, q, dz, rise)
    return out


def _steps(g, plans, band: float, weld: float, level: float, notes: list[str], to_ll,
           beside: "_t.Sequence[list] | None" = None, at_walls: "_AtWalls | None" = None) -> list:
    """Per face of ``plans`` the strip inside it (``band`` wide) along its
    higher neighbours: the walls of the file whose low side it is and the
    authored faces standing more than ``level`` over it -- of two structures,
    each with its own shift, at all, but along the end of a bridge, whose shift
    makes it flush --, across a gap the map welds (``weld``) too
    (MEASURED KMRY: pad 1.482 took the 73.34 m of a terrace 0.3 m off its edge
    at one corner, and stood 18 m over its own 48.08 m), but under a wall model
    of his that holds the higher (``Ground.retaining``) inside that one; and the strips
    ``beside`` the pavement (:func:`_storey_edges`)."""
    walls = [(s, s.low_strip(band), s.line.buffer(_SAME_M)) for s in g.of("wall")]
    tree = shapely.STRtree([q for _s, _k, q in plans])
    models = unary_union([w.poly for w in g.retaining])
    out = [list(b) for b in beside] if beside else [[] for _ in plans]
    walled = unary_union([*(b for _s, _strip, b in walls),
                          *(e.line.buffer(_SAME_M) for e in g.bridge_ends)])
    for s, strip, line in walls:
        for i in map(int, tree.query(strip, predicate="intersects")):
            a, p = plans[i][0], plans[i][2]
            runs = _lines(p.boundary.intersection(line)) if at_walls is not None else []
            runs = [q for q in runs if q.length > 2.0 * _SAME_M and 2.0 * strip.intersection(
                p).intersection(q.buffer(band, cap_style="flat")).area > band * q.length]
            if not runs:
                out[i].append(strip)
                continue
            behind = {int(j): plans[int(j)][2].intersection(line).area for j in tree.query(
                line, predicate="intersects") if int(j) != i and plans[int(j)][2].intersection(
                    strip).area < _SAME_M}
            j = max(behind, key=lambda j: (behind[j], -j), default=None)
            rest = [q for run in runs for q in at_walls.meet(
                i, j, run, lambda xy, s=s: at_walls.over(s, xy))]
            out[i] += [strip.intersection(q.buffer(band, cap_style="square")) for q in rest]
        for i in map(int, tree.query(line, predicate="intersects") if at_walls is not None else ()):
            a, p = plans[i][0], plans[i][2]
            if p.intersection(strip).area >= _SAME_M:
                continue
            # (his wall down from a floor that lies in the ground: that ground is over it)
            for ln in _lines(p.boundary.intersection(line)):
                for run, dz in _higher_runs(ln, lambda xy, a=a: at_walls.over(a, xy) - a.at(xy),
                                            level, 2.0 * band):
                    if dz > 0.0:
                        at_walls.meet(i, None, run, lambda xy, a=a: at_walls.over(a, xy))
    for i, (a, _k, p) in enumerate(plans):
        for j in tree.query(p, predicate="dwithin", distance=weld):
            j = int(j)
            if j == i:
                continue
            b, _k2, q = plans[j]
            on = q.buffer(_SAME_M)
            edges = _lines(p.boundary.intersection(on).difference(walled)) if j > i else []
            # a gap the map closes is a step too, in the lower of the two; not
            # the side that runs off from where they touch
            edges += [ln for ln in _lines(p.boundary.intersection(
                          q.buffer(weld)).difference(on).difference(walled))
                      if (ln.length > 1.5 * weld or not ln.dwithin(on, _SAME_M))
                      and (b.at(ln.interpolate(0.5, normalized=True).coords)
                           > a.at(ln.interpolate(0.5, normalized=True).coords)).all()]
            shared = level if a.structure == b.structure or g.outlines is not None else -1.0
            for ln in edges:
                for run, dz in _higher_runs(ln, lambda xy, a=a, b=b: a.at(xy) - b.at(xy), shared,
                                            2.0 * band):
                    low, high = (j, i) if dz > 0 else (i, j)
                    rest = [run] if at_walls is None else at_walls.meet(
                        low, high, run, plans[high][0].at)
                    for part in rest:
                        strip = part.buffer(band, cap_style="flat", join_style="mitre")
                        under = areal_part(strip.intersection(plans[high][2]))
                        out[high if 2.0 * under.intersection(models).area > under.area > 0.0
                            else low].append(strip)
                    notes.append(f"authored_edge_no_wall: {run.length:.1f} m between {_named(a)} "
                                 f"and {_named(b)} at {_ll(to_ll, run)}, {abs(dz):.2f} m apart")
    steps = [[] for _ in plans] if at_walls is None else at_walls.drawn()
    void = [areal_part(unary_union([*v, *w]).intersection(q))
            for v, w, (_s, _k, q) in zip(out, steps, plans, strict=True)]
    reach = np.array([weld if s.n in g.added else _SAME_M for s, _k, _q in plans])
    for i, at in _points_under(plans, void, level if g.outlines is not None else STEP_M,
                               reach, unary_union([q for w in steps for q in w])):
        void[i] = areal_part(unary_union([void[i], *(
            p.buffer(band, cap_style="square") for p in at)]).intersection(plans[i][2]))
    if at_walls is None:
        return void
    # (one face, one piece: a level cut at a wall may come apart)
    last = {s.n: k for s, k, _q in sorted(plans, key=lambda f: f[1])}
    pieces = []
    for (s, k, q), v in zip(plans, void, strict=True):
        for m, part in enumerate(_parts(q)):
            if m:
                k = last[s.n] = last[s.n] + 1
            pieces.append(((s, k, part), areal_part(v.intersection(part))))
    plans[:] = [f for f, _v in pieces]
    return [v for _f, v in pieces]


def _points_under(plans, void, level: float, reach, steps) -> list[tuple[int, list]]:
    """``(face, points)``: the corners of the file where a face, the strips
    taken off both, is still within its ``reach`` of one standing more than ``level``
    over it: of his own, where they touch; of ours, where the map welds them.
    One vertex cannot be both heights: the lower face stood up to 4.4 m high
    there, and KPHX's fire station hung 5 m over the road level at a corner
    0.12 m from it.  Not at the ``steps`` at a wall: they are as wide as that asks."""
    if not plans:       # (none of his ground is kept)
        return []
    pts = shapely.points(np.unique(np.concatenate(
        [shapely.get_coordinates(q) for _s, _k, q in plans]), axis=0))
    pts = pts[~shapely.dwithin(pts, steps, reach.max())] if not steps.is_empty else pts
    tree = shapely.STRtree([q.difference(v) for (_s, _k, q), v in zip(plans, void, strict=True)])
    ip, jf = tree.query(pts, predicate="dwithin", distance=reach.max())
    on = shapely.distance(pts[ip], tree.geometries[jf]) <= reach[jf]
    ip, jf = ip[on], jf[on]
    many = np.bincount(ip, minlength=len(pts))[ip] > 1
    ip, jf = ip[many], jf[many]
    z = np.empty(len(ip))
    for j in np.unique(jf):
        z[jf == j] = plans[j][0].at(shapely.get_coordinates(pts[ip[jf == j]]))
    top = np.full(len(pts), -np.inf)
    np.maximum.at(top, ip, z)
    low = z < top[ip] - level
    out = []
    for j in np.unique(jf[low]):
        out.append((int(j), list(pts[ip[low & (jf == j)]])))
    return out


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

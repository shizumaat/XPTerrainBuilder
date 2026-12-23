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
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree
from shapely.ops import unary_union

from ..airport.object_floor import (
    FLOOR_REF,
    FLOOR_WALL_REF,
    SHELL,
    ObjectFloor,
    floor_portals,
    owns_ground,
    read_object_floors,
)
from ..airport.road_ways import road_ways
from ..airport.runway_strip import strip_band
from ..classify.pad_cut_corridor import is_covered
from ..classify.roles import Cell
from ..classify.sources import taxi_routes
from ..geom.authored_ground import NEAR_M, PAD_ROLE, ROLE_OF, STEP_M, on_triangles
from ..geom.fixed_overlay import OVERLAY_GRID_M, fixed_difference
from ..geom.parts import areal_part, densified_parts, line_parts, polygon_parts_with_area
from ..geom.plane_groups import plane_fit_m, plane_groups
from ..law.tables import is_rigid_role, role_cap, role_side, storey_m
from ..model.road_clearance import design_clearance_m, ribbon_half_width_m
from ..model.structures import AUTHORED, AUTHORED_MARK, UNDER_DECK, UNDER_ROAD
from .cell_knife import knife_cells
from .floor_decks import floor_decks
from .grade_separation import mapped_level

__all__ = ["add_object_floor_cells", "aircraft_pavement", "authored_ground_cells",
           "decks_frame_off", "floor_mouths", "joined_contacts", "not_floors",
           "object_floor_stage", "pit_group"]

_RUNWAY_FAMILY = ("runway", "runway_crossing")
#: a ring vertex this near (m) the line through its neighbours stands ON
#: it: the floor's triangulation samples its ring on its straight edges
#: exactly, and a coordinate carries ~1e-12 m of rounding
_ON_LINE_M = 1e-6
#: two lines of the authored file this near are one line: wider than the
#: file's own rounding, far under its least wall
_SAME_M = 0.1
#: the ground under a drawn road stands with no structure of the file: its
#: limit is a final height, which no structure's shift moves again
_NO_STRUCTURE = -1
#: his ground this far (m) off the survey, once moved, or out of reach of the
#: pavement, is another level
_LEVEL_M = 2.0
#: the grid aircraft pavement's own ways round are measured on (m): its
#: sixteen directions read a way 3 % long at most
_ROOM_M = 3.0


def _parts(geom) -> list:
    """The Polygons of ``geom`` over a quarter square metre."""
    return polygon_parts_with_area(geom, 0.25)


def add_object_floor_cells(floors: _t.Sequence[ObjectFloor], law, new_cells: list, footprints: list,
                           hull_knives: list, keepouts: list, cells, polys,
                           notes: list[str]) -> int:
    """Append every object floor's cut face and void band to ``new_cells``
    (``(role, ref, polygon, owner id)``), its outer outline to the knives
    and keep-outs, and trim every structure cell already there to it.
    Returns how many floors entered the map."""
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
        outer = foot.buffer(band_m, join_style="mitre")
        # the floor owns the ground inside its outline: trim what is there
        kept = []
        for role, ref, part, tid in new_cells:
            if part.intersects(outer):
                for q in _parts(part.difference(outer)):
                    kept.append((role, ref, q, tid))
            else:
                kept.append((role, ref, part, tid))
        new_cells[:] = kept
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

def authored_ground_cells(airport, classification, law, notes: list[str]
                          ) -> tuple[_t.Any, list[ObjectFloor], tuple]:
    """``(classification, floors, walled cuts)`` of the pack's authored
    ground (``airport/authored_ground``; spec msfs-terrain-schema2 §3): one
    face per pad and floor of the file, at its corners, under the role of what
    it is (``geom/authored_ground.ROLE_OF``: a cut alone is ``tunnel_trench``,
    owner RULINGS 2026-12-22b), and the airport's cells cut at them and at the
    decks.

    An edge is SHARED where a contact runs, where the next authored face
    stands level with it, and where our pavement, road or ground lies beyond:
    ours meets his there at his height, with no wall or rim between (owner
    RULINGS 2026-12-21d; an open edge takes a bank, :func:`_open_edges`).  It
    is a STEP -- a void band as an object floor's -- along a wall of the file
    (inside the face at its foot, on our ground where that is) and along an
    authored face standing more than ``shell_rim_ground_m`` higher (inside the
    lower face); a road over the edge has none.  So is the edge of a pad of ours
    a storey off the survey under pavement (:func:`_storey_edges`).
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
    decks = unary_union([s.polygon for s in g.of("deck")])
    runway = unary_union([p for p, c in zip(polys, cells, strict=True)
                          if c.role in _RUNWAY_FAMILY])
    off_runway = runway.buffer(band, join_style="mitre")
    plans: list[tuple] = []               # (shape, its part number, polygon)
    of: dict[int, list] = {}
    shapes = g.ground()
    # (against its own neighbours: against all before it, KPHX's 1,356 shapes
    # took 40 s)
    near = shapely.STRtree([s.polygon for s in shapes])
    for i, s in enumerate(shapes):
        p = g.own(s)
        before = {int(j) for j in near.query(s.polygon) if j < i}
        if p.intersects(runway):
            notes.append(f"authored_floor_under_runway: {p.intersection(runway).area:.0f} m2 of "
                         f"{_named(s)} at {_ll(to_ll, p.intersection(runway))}, not cut there")
            p = p.difference(off_runway)
        parts = _parts(p.difference(unary_union([runway, *(
            q for j in sorted(before) for q in of.get(j, ()))])))
        if not parts:
            notes.append(f"authored_ground_lost: {_named(s)} at {_ll(to_ll, s.polygon)} "
                         f"({s.polygon.area:.1f} m2)")
        plans += [(s, k, q) for k, q in enumerate(parts)]
        of[i] = parts
    own = unary_union([q for _s, _k, q in plans])
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    paved = unary_union([p for p, c in zip(polys, cells, strict=True)
                         if not is_rigid_role(law, c.role)
                         and (c.role == "groundside_pavement"
                              or role_side(law, c.role) == "airside")]).difference(own)
    # (two points this near may be one point of the map's grid)
    inside = _steps(g, plans, band, float(
        law.tables.emit.identity.min_distinct_spacing_m) * 2.0 ** 0.5, level, notes, to_ll,
        _storey_edges(airport, g, plans, paved, law, band, notes, to_ll))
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
    new: list[tuple] = []
    floors: list[ObjectFloor] = []
    for (s, k, q), void in zip(plans, inside, strict=True):
        fid = f"{FLOOR_REF}ag{s.structure}.{s.n}" + (f".{k}" if k else "")
        wall = FLOOR_WALL_REF + fid[len(FLOOR_REF):]
        # (on a grid: a plain difference keeps a line of no width along a strip
        # another face's strip ends at, and the wall took his foot's height at
        # its top there -- MEASURED KMRY 36.58697,-121.84962: a 3 m notch)
        floor = _parts(fixed_difference(q, void))
        # a face of the file's own heights keeps every point of it (a point on
        # a straight edge carries its own height: converter PLANAR = False)
        new += [(ROLE_OF.get(s.cls, PAD_ROLE), fid, c) for f in floor
                for c in (_corners(f) if len(set(s.z)) == 1 else [f])]
        new += [("retaining_wall", wall, c) for c in _parts(void)]
        floors.append(ObjectFloor(fid, f"structure {s.structure}", g.path.rsplit("/", 1)[-1], (),
                                  0.0, float(min(s.z)), q, s.triangles(), kind=AUTHORED,
                                  clearance_m=0.0, bank_m=float(s.blend_m or 0.0)))
    # a wall with our ground at its foot: the band is ours, outside his face
    at = shapely.STRtree([q for _s, _k, q in plans])
    taken = unary_union([own, off_runway, decks])
    foot = [areal_part(fixed_difference(s.low_strip(band), taken)) for s in g.of("wall")]
    beside = [at.query_nearest(s.line.interpolate(0.5, normalized=True), max_distance=band)
              for s in g.of("wall")]
    new += [("retaining_wall", FLOOR_WALL_REF + floors[int(i[0])].id[len(FLOOR_REF):], q)
            for p, i in zip(foot, beside, strict=True) if len(i) for q in _parts(p)]
    for s in g.of("deck"):
        # the ground under a deck no floor of the file meets: a ceiling, a
        # band off the deck's edge, so nothing stands through the deck
        free = s.polygon.difference(own).difference(runway)
        under = free.buffer(-band, join_style="mitre")
        fid = f"{FLOOR_REF}ag{s.structure}.{s.n}"
        new += [(PAD_ROLE, fid, q) for q in _parts(under)]
        new += [("retaining_wall", FLOOR_WALL_REF + fid[len(FLOOR_REF):], q)
                for q in _parts(free.difference(under))]
        if _parts(under):
            notes.append(f"authored_edge_no_wall: {free.area:.0f} m2 under {_named(s)} at "
                         f"{_ll(to_ll, free)} with no floor of the file: held under the deck")
            floors.append(ObjectFloor(fid, f"structure {s.structure}", g.path.rsplit("/", 1)[-1],
                                      (), 0.0, float(min(s.z2)), under,
                                      s.triangles(second=True), kind=UNDER_DECK,
                                      clearance_m=STEP_M))
    roads, limited, road_cells = _under_roads(
        airport, g, unary_union([own, decks]),
        (cells, polys, runway), law, band, notes, to_ll)
    new += road_cells
    floors += roads
    knife = unary_union([own, decks, limited, *foot]).buffer(0.0)
    floors = _open_edges(floors, knife, unary_union(
        [*polys, shared, *(shapely.Polygon(q.exterior) for r, _i, q in new
                           if r == "retaining_wall")]), airport.dem, law, notes)
    count: dict[str, int] = {}
    fresh = []
    for role, ref, q in new:
        k = count[ref] = count.get(ref, -1) + 1
        fresh.append(Cell(0, role, ref + (f"#{k}" if k else ""), tuple(q.exterior.coords)[:-1],
                          tuple(tuple(h.coords)[:-1] for h in q.interiors), None, None,
                          role_side(law, role), "structure", {}))
    out, n_cut = knife_cells(cells, polys, knife, law, _RUNWAY_FAMILY, cut_pads=True,
                             mark=MARK, new_cells=fresh)
    notes.append(f"{len(plans)} face(s) of {len(g.ground())} pad(s) and floor(s), "
                 f"{len(g.of('deck'))} deck(s): {own.area:.0f} m2 of ground, {n_cut} cell(s) cut")
    cl = _dc.replace(classification, cells=tuple(out),
                     cut_lines=tuple(lines_off(classification.cut_lines, knife)),
                     keepouts=(*classification.keepouts, *(
                         tuple(p.exterior.coords)[:-1] for p in _parts(knife))))
    walled, wall_notes = authored_cuts(airport, law, g, plans, floors)
    notes += wall_notes
    return cl, floors, walled


def _under_roads(airport, g, taken, standing, law, band: float, notes: list[str], to_ll
                 ) -> tuple[list[ObjectFloor], _t.Any, list[tuple]]:
    """``(floors, the ground they take, cells)`` UNDER THE ROADS THE PACK DRAWS
    (goal card author-heights 2026-12-21, sites 11-13): our ground there is
    the survey, no higher than the drawn surface; one face per surface, the
    lowest first where two lie over each other, off what is ``taken`` (the
    file's own ground and decks).  A surface with room for a road under it
    (``road_clearance.design_clearance_m``) is a bridge over our ground and
    leaves it alone.  Aircraft pavement, a runway and its strip are never cut
    nor lowered (counted); beside them, the file's own ground and a building
    pad, each on its own height, stands a wall band."""
    cells, polys, runway = standing
    limits = g.limits(airport.dem, design_clearance_m({}, law))
    if not limits:
        return [], shapely.Polygon(), []
    taken = areal_part(taken)               # (an overlay may leave a line in it)
    drawn = fixed_difference(unary_union([s.polygon for s in limits]), taken)
    airside = unary_union([runway, *aircraft_pavement(airport, cells, law, taken)[0], *(
        b for r in airport.runways if (b := strip_band(r, law)) is not None)])
    if (lost := drawn.intersection(airside)).area > 0.0:
        notes.append(f"authored_road_under_airside: {lost.area:.0f} m2 of the roads the pack "
                     f"draws at {_ll(to_ll, lost)}: aircraft pavement and strips keep their law")
    # (a sliver narrower than the map's own spacing would weld his edges, one
    # level to another, in a point)
    thin = 0.5 * float(law.tables.emit.identity.min_distinct_spacing_m)
    drawn = unary_union(_parts(fixed_difference(drawn, airside).buffer(-thin, join_style="mitre")
                               .buffer(thin, join_style="mitre", mitre_limit=2.0)))
    pads = unary_union([p for p, c in zip(polys, cells, strict=True)
                        if is_rigid_role(law, c.role)]).difference(drawn)
    # (... and off aircraft pavement one step of the map more: at a corner of
    # ours with no wall drawn the two would weld, and one apron vertex on our
    # ground holds the apron round it down)
    step = float(law.tables.emit.identity.min_distinct_spacing_m)
    ground = unary_union(_parts(fixed_difference(drawn, unary_union([
        airside.buffer(band + step, join_style="mitre"),
        unary_union([pads, taken]).buffer(band, join_style="mitre")]))))
    # (a slot with no room for ground between its walls stays as it is)
    drawn = unary_union(_parts(shapely.intersection(
        drawn, ground.buffer(band, join_style="mitre"), grid_size=OVERLAY_GRID_M)))
    floors, new = [], []
    pieces, plans = _parts(ground), [s.polygon for s in limits]
    on, over = shapely.STRtree(pieces), shapely.STRtree(plans)
    for i, s in enumerate(limits):
        fid = f"{FLOOR_REF}{AUTHORED_MARK}{_NO_STRUCTURE}.{s.n}"
        lower = [plans[j] for j in over.query(s.polygon, predicate="intersects") if j < i]
        parts = _parts(unary_union([c for j in on.query(s.polygon, predicate="intersects")
                                    for c in _parts(pieces[j].intersection(s.polygon))])
                       .difference(unary_union(lower)))
        if not parts:
            continue
        q = unary_union(parts)
        new += [(PAD_ROLE, fid, c) for c in parts]
        floors.append(ObjectFloor(fid, f"road of structure {s.structure}",
                                  g.path.rsplit("/", 1)[-1], (), 0.0, float(min(s.z2)), q,
                                  s.triangles(second=True), kind=UNDER_ROAD,
                                  clearance_m=STEP_M))
    if not floors:
        return [], shapely.Polygon(), []
    wall = FLOOR_WALL_REF + floors[0].id[len(FLOOR_REF):]
    new += [("retaining_wall", wall, c) for c in _parts(fixed_difference(drawn, ground))]
    notes.append(f"authored_road_limit: {drawn.area:.0f} m2 of our ground under {len(floors)} "
                 f"road surface(s) the pack draws, held at the survey or under them")
    cover = unary_union(plans)              # (``ribbon_mint.drawn_roads``)
    ways = [(w.id, ln.intersection(cover).length) for w, ln in road_ways(airport.osm_ways)
            if ln.intersects(cover)]
    if ways := sorted((r for r in ways if r[1] >= 1.0), key=lambda r: -r[1]):
        notes.append("authored_road_drawn_twice: the map's own road(s) dropped under them: "
                     + ", ".join(f"{i} {m:.0f} m" for i, m in ways))
    return floors, drawn, new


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


def joined_contacts(airport, classification, law, notes: list[str]):
    """The authored ground with every contact cut back to where aircraft
    pavement can meet it (master 2026-12-20, option B; owner: groundside may
    not pull on airside, "airside is king").

    Aircraft pavement keeps its own cap, so two heights further apart than the
    way between them may climb cannot both be its edge.  It keeps first the
    contacts a taxi route crosses, then the other airside ones, then the road
    ones, each class the best fitting first; a stretch of contact out of reach
    of those it keeps is taken out of the contact line: no shift is chosen
    for it, and the pavement ends at a wall of its own height there (kind
    ``step``, :func:`_storey_edges`; sharing the edge's vertices it had no legal
    height, MEASURED KDFW: 215 rows at three edges under 2 m off), but for one
    the ground itself slopes to (:func:`_ground_slopes`).  Each is a note.
    So does the end of a bridge a taxiway runs onto (``Ground.bridge_ends``), which
    then stays a contact: the pavement goes down to the level the bridge spans
    beside it (MEASURED KDFW: an apron 45 m on and 6 m down walled two taxiways
    off the bridge that carries them).
    MEASURED KMRY: a road's end 8 m under the stands took an apron down 2.4 m;
    1,647 rows not met came to 80."""
    g = airport.authored_ground
    contacts = [s for s in g.of("contact") if s.z]
    pave = unary_union(aircraft_pavement(airport, classification.cells, law, unary_union(
        [g.own(s) for s in g.ground()]))[0])
    if len(contacts) < 2 or pave.is_empty:
        return g
    cap = role_cap(law, "apron").longitudinal
    band = 0.5 * float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    xys = [shapely.get_coordinates(shapely.line_interpolate_point(
        s.line, np.linspace(0.0, 1.0, max(2, int(np.ceil(s.line.length / band)) + 1)),
        normalized=True)) for s in contacts]
    room, ways = _room(pave, [s.line for s in g.of("wall")], cap,
                       max(map(len, xys)) if g.outlines is None else 0)
    n = len(room)
    if not n:
        return g
    near, routes = cKDTree(room), taxi_routes(airport)
    shapely.prepare(pave)
    # one shift moves a structure whole: only its own contacts are compared --
    # but for a file of his ground alone, where everything he fixed is one and
    # a pad of ours starts at the survey: there two pads on one apron further
    # apart than it may climb would both hold it
    one = g.outlines is not None
    held = {s.structure: (np.full(n, np.inf), np.full(n, -np.inf)) for s in contacts}
    if one:
        held = dict.fromkeys(held, (np.full(n, np.inf), np.full(n, -np.inf)))
    todo = {}
    for s, xy in zip(contacts, xys, strict=True):
        far, at = near.query(xy, distance_upper_bound=2.0 * _ROOM_M)
        on = np.isfinite(far) & shapely.dwithin(pave, shapely.points(xy), band)
        if on.any():
            rank = 2 if s.meets != "airside" else int(not s.line.intersects(routes))
            todo[s.n] = (rank, s, xy, s.at(xy), on, cap * np.where(on, far, 0.0),
                         np.where(on, at, 0))
    if one and todo:
        # straight across nothing is read between the contacts' own places
        # (MEASURED KDFW: the whole grid's distances to each contact, 23 s)
        here = np.unique(np.concatenate([t[6] for t in todo.values()]))
        room = room[here]
        held = dict.fromkeys(held, (np.full(len(here), np.inf), np.full(len(here), -np.inf)))
        todo = {i: (*t[:6], np.searchsorted(here, t[6])) for i, t in todo.items()}
    cut: dict[int, list] = {}
    steps: list = []
    to_ll = airport.frame.transformers()[1]
    # a file of his ground alone has no word on which of his edges the
    # pavement meets: one a storey off the level the file's stand at over the
    # survey is another floor of a building, walled off from the apron (MEASURED
    # KMRY: the road under the terminal, 5 m under the apron); a structure with
    # none at that level stands on one of its own (MEASURED KPHX: four 4 m over
    # it met nothing; its own level for Terminal 4, on three floors, let the
    # roads under two bridges in).  Of the others the one goes first that
    # the most metres of edge can be met together with (:func:`_support`)
    fit, best, over, met = dict.fromkeys(todo, 0.0), {}, {}, []
    decks = unary_union([e.line for e in g.bridge_ends]).buffer(band)
    if g.outlines is not None and todo:
        over = {i: t[3] - airport.dem.z_many(t[2][:, 0], t[2][:, 1]) for i, t in todo.items()}
        air = {i: v for i, v in over.items() if todo[i][0] < 2}
        mid = float(np.median(np.concatenate([*air.values()] or [np.zeros(1)])))
        level = {}
        for k in {todo[i][1].structure for i in air}:
            own = np.concatenate([v for i, v in air.items() if todo[i][1].structure == k])
            level[k] = mid if (abs(own - mid) <= _LEVEL_M).any() else _main_level(own)
        for i, v in air.items():
            r0, s, xy, z, on, d, at = todo[i]
            near = abs(v - level[s.structure]) <= _LEVEL_M
            if (on & ~near).any():
                cut[i] = _runs(s, xy, near)
                steps += _runs(s, xy, _wider(~near))
                todo[i] = (r0, s, xy, z, on & near, d, at)
        todo = {i: t for i, t in todo.items() if t[4].any()}
        fit, best = _support(todo, cap)

    def miss(t):
        _r, s, _xy, z, on, d, at = t
        top, low = held[s.structure]
        return np.where(on, np.maximum(z - top[at] - d, low[at] - d - z), -np.inf)
    while todo:
        off_by = {i: miss(t) for i, t in todo.items()}
        i = min(todo, key=lambda i: (todo[i][0], round(max(float(off_by[i].max()), 0.0), 2)
                                     if g.outlines is None else 0.0, fit[i],
                                     -todo[i][1].line.length, i))
        rank, s, xy, z, on, d, at = todo.pop(i)
        off = off_by[i]
        if rank == 2 or i in best:      # ... and its own ends, from where it fits best
            k = best[i] if i in best and not off[best[i]] > STEP_M else int(
                np.where(on, off, np.inf).argmin())
            off = np.where(on, np.maximum(off, abs(z - z[k]) - cap * np.hypot(
                *(xy - xy[k]).T)), -np.inf)
        bad = off > STEP_M
        if bad.any() and i in over and (shapely.contains_xy(decks, *xy[on].T).mean() > 0.5
                                        and _ground_slopes(None, np.c_[xy, z, over[i]][bad],
                                                           met, cap)):
            continue                    # (kept as it is, and it holds no other)
        if bad.any():
            bad |= on & _wider(bad)
            if (on & ~bad).sum() <= 2:
                bad = on
            bad = bad | (i in cut and ~on)
            cut[i] = _runs(s, xy, ~bad)
            if rank < 2 and (off.max() > _LEVEL_M or not _ground_slopes(
                    s.structure, np.c_[xy, z, over.get(i, z)][bad & on], met, cap)):
                steps += _runs(s, xy, _wider(bad))
            w = int(off.argmax())
            notes.append(f"authored_contact_walled: {bad.sum() * s.line.length / len(xy):.0f} m "
                         f"of {_named(s)} ({s.meets}) at {_ll(to_ll, shapely.Point(xy[w]))}, "
                         f"{off[w]:.2f} m out of reach of the aircraft pavement along it")
        ok = on & ~bad
        if i in over and rank < 2:
            met.append(np.c_[xy, z, over[i], np.full(len(xy), float(s.structure))][ok])
        if ok.any() and todo:
            rest = np.concatenate([t[3] for t in todo.values()])
            top, low = held[s.structure]
            for sign, best, keep in ((1.0, top, np.minimum), (-1.0, low, np.maximum)):
                h = sign * z[ok]          # past the last height left it asks nothing
                far = _from(ways, at[ok], h - h.min() + d[ok],
                            max(float((sign * rest).max() - h.min()), 0.0)) \
                    if g.outlines is None else _straight(room, xy[ok], h - h.min(), cap)
                keep(best, sign * (far + h.min()), out=best)
    return _dc.replace(g, shapes=(*(q for s in g.shapes for q in cut.get(s.n, [s])), *(
        _dc.replace(s, kind="step") for s in steps))) if cut else g


def aircraft_pavement(airport, cells, law, own) -> tuple[list, list]:
    """The airside pavement outside the author's ground (``own``), its
    connected parts: those with aircraft on them, and those without, which the
    arrangement makes groundside (``reach_after_pads.without_aircraft``)."""
    from .reach_after_pads import without_aircraft
    polys = [(shapely.make_valid(shapely.Polygon(c.ring, c.holes)), c.role) for c in cells
             if role_side(law, c.role) == "airside" and not is_rigid_role(law, c.role)]
    parts = _parts(unary_union([p for p, _r in polys]).difference(own))
    alone = without_aircraft(parts, [p for p, r in polys if r in _RUNWAY_FAMILY], airport, law)
    return ([p for p, a in zip(parts, alone, strict=True) if not a],
            [p for p, a in zip(parts, alone, strict=True) if a])


def _ground_slopes(structure: "int | None", at, met, cap: float) -> bool:
    """Whether the ground itself falls by what most of an edge's points ``at``
    (``x, y, height, height over the survey``) are out of reach of the edges
    kept (``met``, the same and their structure): of structures other than
    ``structure`` alone, and
    within the grade ``cap`` once both are measured from the survey.  No wall
    stands on such a slope (MEASURED KMRY: hangars along a hillside of 3 %)."""
    from scipy.spatial.distance import cdist
    if not met or not len(at):
        return False
    q = np.concatenate(met)
    way = cap * cdist(at[:, :2], q[:, :2])
    off = abs(at[:, 2:3] - q[:, 2]) - way
    k, i = off.argmax(axis=1), np.arange(len(at))
    slope = (abs(at[:, 3:4] - q[:, 3]) - way)[i, k] <= STEP_M
    return bool(np.mean(slope & (structure is None or q[k, 4] != structure)) > 0.5)


def _main_level(off) -> float:
    """The height over the survey that the most of the heights ``off`` lie within
    :data:`_LEVEL_M` of, the nearest to the survey of equals (a median may fall
    between two floors)."""
    v = np.sort(off)
    n = np.searchsorted(v, v + _LEVEL_M, "right") - np.searchsorted(v, v - _LEVEL_M, "left")
    v = v[n == n.max()]
    return float(v[abs(v).argmin()])


def _wider(m) -> np.ndarray:
    """The points of ``m`` along a line and those next to them."""
    return m | np.r_[m[1:], False] | np.r_[False, m[:-1]]


def _runs(s, xy, keep) -> list:
    """The stretches of a contact ``keep`` holds, as contacts of their own."""
    ends = np.flatnonzero(np.diff(np.r_[False, keep, False]))
    return [_dc.replace(s, pts=tuple(map(tuple, xy[a:b].tolist())),
                        z=tuple(s.at(xy[a:b]).tolist()))
            for a, b in ends.reshape(-1, 2) if b - a > 1]


def _room(pave, walls, cap: float, starts: int) -> tuple:
    """``(points, ways)``: a grid over the pavement and the climb each step of
    it allows; a step across the pavement's edge or a wall is none.  With no
    ``starts`` nothing goes the way round, and ``ways`` is ``None``."""
    x0, y0, x1, y1 = pave.bounds
    gx, gy = np.meshgrid(np.arange(x0, x1, _ROOM_M), np.arange(y0, y1, _ROOM_M), indexing="ij")
    shapely.prepare(pave)
    inside = shapely.contains_xy(pave, gx, gy)
    at = np.where(inside, np.cumsum(inside).reshape(inside.shape) - 1, -1)
    xy = np.c_[gx[inside], gy[inside]]
    if not starts:
        return xy, None
    a, b = [], []
    for i, j in ((1, 0), (0, 1), (1, 1), (1, -1), (2, 1), (1, 2), (2, -1), (1, -2)):
        p = at[:at.shape[0] - i, max(0, -j):at.shape[1] - max(0, j)]
        q = at[i:, max(0, j):at.shape[1] - max(0, -j)]
        on = (p >= 0) & (q >= 0)
        a.append(p[on])
        b.append(q[on])
    a, b = np.concatenate(a), np.concatenate(b)
    edges = []
    for ln in (*shapely.get_parts(pave.boundary), *walls):
        c = shapely.get_coordinates(ln)
        edges.append(shapely.linestrings(np.stack([c[:-1], c[1:]], axis=1)))
    over = shapely.STRtree(np.concatenate(edges)).query(
        shapely.linestrings(np.stack([xy[a], xy[b]], axis=1)), predicate="intersects")[0]
    free = np.ones(len(a), bool)
    free[over] = False
    a, b = a[free], b[free]
    climb = cap * np.hypot(*(xy[a] - xy[b]).T)
    n = len(xy)
    w = coo_matrix((np.r_[climb, climb], (np.r_[a, b], np.r_[b, a])), shape=(n, n)).tocsr()
    # the last row is where a contact starts (:func:`_from`), a slot per point
    return xy, csr_matrix((np.r_[w.data, np.ones(starts)],
                           np.r_[w.indices, np.full(starts, n, w.indices.dtype)],
                           np.r_[w.indptr, len(w.data) + starts]), shape=(n + 1, n + 1))


def _from(ways, at, start, limit: float):
    """The least ``start`` and climb together from the points ``at`` to every
    point of ``ways`` (inf past ``limit``)."""
    n = ways.shape[0] - 1
    slots = slice(ways.indptr[n], ways.indptr[n + 1])
    ways.data[slots], ways.indices[slots] = 1.0, n
    slots = slice(ways.indptr[n], ways.indptr[n] + len(at))
    ways.data[slots], ways.indices[slots] = start + 1.0, at
    return dijkstra(ways, indices=n, limit=limit + 1.0)[:n] - 1.0


def _support(todo, cap: float) -> tuple[dict, dict]:
    """``(order, point)`` per contact of ``todo``: minus the metres of edge that
    lie within the grade ``cap`` of its best point, straight across, and that
    point's number."""
    at = [(i, k) for i, t in todo.items() if t[0] < 2 for k in np.flatnonzero(t[4])]
    if not at:
        return dict.fromkeys(todo, 0.0), {}
    xy = np.array([todo[i][2][k] for i, k in at])
    z = np.array([todo[i][3][k] for i, k in at])
    long = np.array([todo[i][1].line.length / len(todo[i][2]) for i, _k in at])
    held = np.concatenate([((abs(z[a:a + 500, None] - z) - cap * np.hypot(
        xy[a:a + 500, None, 0] - xy[:, 0], xy[a:a + 500, None, 1] - xy[:, 1])) <= STEP_M) @ long
        for a in range(0, len(at), 500)])
    order, best = dict.fromkeys(todo, 0.0), {}
    for (i, k), m in zip(at, held.tolist(), strict=True):
        if -m < order[i]:
            order[i], best[i] = -round(m, 1), int(k)
    return order, best


def _straight(room, xy, start, cap: float) -> np.ndarray:
    """The least ``start`` and climb together from the points ``xy`` straight
    to every point of ``room``: the apron's own rule reads its slope straight
    across the page, not along the way round (MEASURED KMRY: 12.3 m between two
    pads 690 m apart passed along a longer way and had no legal apron)."""
    from scipy.spatial.distance import cdist
    keep = np.linspace(0, len(xy) - 1, min(len(xy), 64)).astype(int)
    return (start[keep] + cap * cdist(room, xy[keep])).min(axis=1)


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


def low_roads(airport, law) -> list:
    """``(line, half its width)`` of the mapped roads on the ground, under a
    building too: none on an upper layer, and no corridor inside one."""
    return [(ln, ribbon_half_width_m(w.tags, law)) for w, ln in road_ways(airport.osm_ways)
            if w.tags.get("highway") != "corridor" and mapped_level(w.tags, law) <= 0]


def _storey_edges(airport, g, plans, paved, law, band: float, notes: list[str], to_ll) -> list:
    """Per face of ``plans`` the strips inside it (``band`` wide) along the edges
    where pavement (``paved``, no road) meets it at another level, so the two
    sides share no vertex and the wall is between them: a stretch of contact out
    of the pavement's reach (kind ``step``, :func:`joined_contacts`), and the
    edge of a pad of ours (``Ground.added``) a storey off the pavement, another
    floor of the building (the solve's own test,
    ``constraints/object_floor._under_decks``), or behind a wall model of his
    (``author_pads._up_to_walls``) ``shell_rim_ground_m`` off any ground.  With no
    wall model a storey is a wall only where a road runs on its low side (owner
    2026-12-23; ``Ground.roads``, :func:`low_roads`): a pier's pad has the apron
    come down to it (MEASURED KPHX: 428 m of wall round pier B2).  The heights
    are solved after the map is cut: the pavement's is read off the survey, at
    the edge and the narrowest bank (``bank_min_width_m``) past it.  A
    structure that keeps no contact finds its own level round it (its shift),
    and has no wall.
    Where a mapped road crosses the edge it stays open, the road's width and
    the band's (a ``step``: a road at grade only, one mapped over it passes
    above); a road under a building (``is_covered``) climbs no storey there.
    MEASURED KPHX: Terminal 4's ground floors stood up to 5.2 m in the ground,
    27 apron vertices of their pad at the apron's 345 m over its 339.08; an
    apron between his ramp and a pad 1.8 m over it had no legal height."""
    out: list[list] = [[] for _ in plans]
    if g.outlines is None or paved.is_empty:
        return out
    kept = {s.structure for s in g.of("contact") if s.meets == "airside"}
    ways = [(w, ln) for w, ln in road_ways(airport.osm_ways) if not is_covered(w.tags)]
    tree = shapely.STRtree([ln for _w, ln in ways])
    down = shapely.STRtree([ln.buffer(half, cap_style="flat")
                            for ln, half in low_roads(airport, law)])
    steps = g.of("step")
    near = shapely.STRtree([s.line for s in steps])
    stood = unary_union([shapely.LineString(w.ends).buffer(
        0.5 * w.thick + _SAME_M, cap_style="flat") for w in g.stood])
    rim_m = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    past_m = float(law.tables.emit.design.bank_min_width_m)
    turn = np.arange(8) * np.pi / 4.0
    ring = past_m * np.column_stack([np.cos(turn), np.sin(turn)])
    left = []       # (what of a face's edge with the pavement has no wall yet)

    def wall(i, run, dz):
        out[i].append(run.buffer(band, cap_style="square", join_style="mitre"))
        notes.append(f"authored_storey_wall: {run.length:.1f} m of {_named(plans[i][0])} at "
                     f"{_ll(to_ll, run)}, the pavement {dz:+.2f} m off it")
    for i, (s, _k, p) in enumerate(plans):
        if s.structure not in kept:
            continue
        beyond = areal_part(paved.intersection(shapely.box(*p.buffer(band + past_m).bounds)))
        edge = p.boundary.intersection(beyond.buffer(_SAME_M))
        # (pavement nearer than the wall is wide leaves no room for a slope;
        # not the side that runs off from where they touch)
        edge = unary_union([edge, *(ln for ln in _lines(p.boundary.intersection(
            beyond.buffer(band)).difference(edge)) if ln.length > 1.5 * band)])
        # (behind a wall model: any ground, and no storey asked)
        behind = p.boundary.intersection(stood)
        ends = unary_union([edge, behind])
        gaps = [(mapped_level(ways[j][0].tags, law) > 0, ways[j][1].intersection(ends).buffer(
            ribbon_half_width_m(ways[j][0].tags, law) + band))
            for j in tree.query(ends, predicate="intersects")]
        open_ = unary_union([q for _over, q in gaps])
        at_grade = unary_union([q for over, q in gaps if not over])

        def rise(xy, s=s, beyond=beyond):
            # (the survey slopes across a wall: read it past the slope too)
            at = np.concatenate([xy[None], xy + ring[:, None]])
            dz = airport.dem.z_many(*at.reshape(-1, 2).T).reshape(at.shape[:2]) - s.at(xy)
            dz[1:][~shapely.contains_xy(beyond, *at[1:].reshape(-1, 2).T).reshape(
                len(ring), -1)] = 0.0
            return np.take_along_axis(dz, abs(dz).argmax(0)[None], 0)[0]
        runs = [(q, dz) for at, off in (
                    (behind, rim_m), (edge.difference(behind), storey_m(law))) if s.n in g.added
                for ln in _lines(at.difference(open_))
                for q, dz in _higher_runs(ln, rise, off, 2.0 * band)
                if off == rim_m or (s.n in g.roads if dz > 0 else len(down.query(
                    q.buffer(past_m).difference(p), predicate="intersects")))]
        for j in sorted(near.query(edge, predicate="intersects")):
            if steps[j].structure != s.structure:
                continue
            # (out of the pavement's reach: a road mapped over it passes above)
            for ln in _lines(edge.intersection(steps[j].line.buffer(_SAME_M)).difference(at_grade)):
                if ln.length > 2.0 * _SAME_M:
                    dz = rise(shapely.get_coordinates(ln.segmentize(2.0 * band)))
                    runs.append((ln, float(dz[abs(dz).argmax()])))
        for run, dz in runs:
            wall(i, run, dz)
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
                    wall(i, q, dz)
    return out


def _steps(g, plans, band: float, weld: float, level: float, notes: list[str], to_ll,
           beside: "_t.Sequence[list] | None" = None) -> list:
    """Per face of ``plans`` the strip inside it (``band`` wide) along its
    higher neighbours: the walls of the file whose low side it is and the
    authored faces standing more than ``level`` over it -- of two structures,
    each with its own shift, at all --, across a gap the map welds (``weld``) too
    (MEASURED KMRY: pad 1.482 took the 73.34 m of a terrace 0.3 m off its edge
    at one corner, and stood 18 m over its own 48.08 m); and the strips
    ``beside`` the pavement (:func:`_storey_edges`)."""
    walls = [(s, s.low_strip(band), s.line.buffer(_SAME_M)) for s in g.of("wall")]
    tree = shapely.STRtree([q for _s, _k, q in plans])
    out = [list(b) for b in beside] if beside else [[] for _ in plans]
    walled = unary_union([b for _s, _strip, b in walls])
    for _s, strip, _b in walls:
        for i in tree.query(strip, predicate="intersects"):
            out[int(i)].append(strip)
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
                    out[j if dz > 0 else i].append(
                        run.buffer(band, cap_style="flat", join_style="mitre"))
                    notes.append(f"authored_edge_no_wall: {run.length:.1f} m between {_named(a)} "
                                 f"and {_named(b)} at {_ll(to_ll, run)}, {abs(dz):.2f} m apart")
    void = [areal_part(unary_union(v).intersection(q))
            for v, (_s, _k, q) in zip(out, plans, strict=True)]
    reach = np.array([weld if s.n in g.added else _SAME_M for s, _k, _q in plans])
    for i, at in _points_under(plans, tree, void, level if g.outlines is not None else STEP_M,
                               reach):
        void[i] = areal_part(unary_union([void[i], *(
            p.buffer(band, cap_style="square") for p in at)]).intersection(plans[i][2]))
    return void


def _points_under(plans, tree, void, level: float, reach) -> list[tuple[int, list]]:
    """``(face, points)``: the corners of the file where a face, its strip
    taken off, is still within its ``reach`` of one standing more than ``level``
    over it: of his own, where they touch; of ours, where the map welds them.
    One vertex cannot be both heights: the lower face stood up to 4.4 m high
    there, and KPHX's fire station hung 5 m over the road level at a corner
    0.12 m from it."""
    if not plans:       # (none of his ground is kept)
        return []
    pts = shapely.points(np.unique(np.concatenate(
        [shapely.get_coordinates(q) for _s, _k, q in plans]), axis=0))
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
        near = pts[ip[low & (jf == j)]]
        left = near[shapely.dwithin(near, plans[j][2].difference(void[j]), reach[j])]
        if len(left):
            out.append((int(j), list(left)))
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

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
import math
import typing as _t

import numpy as np
import shapely
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import Delaunay, cKDTree
from shapely.ops import unary_union

from ..airport.deck_signature import is_bridge_way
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
from ..classify.roles import Cell
from ..geom.authored_ground import NEAR_M, STEP_M, on_triangles, undersides
from ..geom.fixed_overlay import OVERLAY_GRID_M, fixed_difference
from ..geom.parts import areal_part, densified_parts, line_parts, polygon_parts_with_area
from ..geom.plane_groups import plane_fit_m, plane_groups
from ..law.tables import is_rigid_role, role_cap, role_side
from ..model.planar import ROAD_ROLES
from ..model.road_clearance import design_clearance_m, ribbon_half_width_m
from ..model.structures import AUTHORED, AUTHORED_MARK, CARRIED, UNDER_DECK, UNDER_ROAD
from .cell_knife import knife_cells
from .floor_decks import floor_decks

__all__ = ["add_object_floor_cells", "aircraft_pavement", "authored_ground_cells",
           "decks_frame_off", "floor_mouths", "joined_contacts", "not_floors",
           "object_floor_stage", "pit_group", "taxi_routes"]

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
#: the least grade a drop is a step at, not a slope (``verify.steps.STEP_MIN_GRADE``)
_STEP_GRADE = 0.5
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
    cut face per pad and floor of the file, at its corners, and the airport's
    cells cut at them and at the decks.

    An edge is SHARED where a contact runs, where the next authored face
    stands level with it and where open ground lies beyond.  It is a STEP --
    a void band as an object floor's -- along a wall of the file and along an
    authored face standing higher (inside the lower face), and where pavement
    or a road lies across with no contact (outside, in the pavement).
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
    # (two points this near may be one point of the map's grid)
    inside = _steps(g, plans, band, float(
        law.tables.emit.identity.min_distinct_spacing_m) * 2.0 ** 0.5, notes, to_ll)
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
    other = unary_union([p for p, c in zip(polys, cells, strict=True)
                         if c.role not in _RUNWAY_FAMILY])
    new: list[tuple] = []
    floors: list[ObjectFloor] = []
    kept = unary_union([own, taxi_routes(airport).buffer(band),
                        *(p for p, c in zip(polys, cells, strict=True)
                          if c.role in _RUNWAY_FAMILY or is_rigid_role(law, c.role))])
    land = unary_union([*aircraft_pavement(airport, cells, law, own)[1], *(
        p for p, c in zip(polys, cells, strict=True)
        if role_side(law, c.role) == "groundside")]).difference(kept)
    ways = _passages(airport, g, plans, (cells, polys, runway), law, band, notes, to_ll)
    carried = unary_union([w.plan for w in ways])
    other, land = other.difference(carried), land.difference(carried)
    outside = [b.difference(carried) for b in _outer_bands(
        [q for _s, _k, q in plans], own, shared, g, other, band,
        _breaks(g, land, float(law.tables.common.road_max_grade), band))]
    for (s, k, q), void, ring in zip(plans, inside, outside, strict=True):
        fid = f"{FLOOR_REF}ag{s.structure}.{s.n}" + (f".{k}" if k else "")
        wall = FLOOR_WALL_REF + fid[len(FLOOR_REF):]
        floor = _parts(q.difference(void))
        # a face of the file's own heights keeps every point of it (a point on
        # a straight edge carries its own height: converter PLANAR = False)
        new += [("tunnel_trench", fid, c) for f in floor
                for c in (_corners(f) if len(set(s.z)) == 1 else [f])]
        new += [("retaining_wall", wall, c) for v in (void, ring) for c in _parts(v)]
        floors.append(ObjectFloor(fid, f"structure {s.structure}", g.path.rsplit("/", 1)[-1], (),
                                  0.0, float(min(s.z)), q, s.triangles(), kind=AUTHORED,
                                  clearance_m=0.0))
    for w in ways:
        new += [("tunnel_trench", w.floor.id, q) for q in _parts(w.floor.footprint)]
        new += [("retaining_wall", FLOOR_WALL_REF + w.floor.id[len(FLOOR_REF):], q)
                for q in _parts(w.plan.difference(w.floor.footprint))]
        floors.append(w.floor)
    for s in g.of("deck"):
        # the ground under a deck no floor of the file meets: a ceiling, a
        # band off the deck's edge, so nothing stands through the deck
        free = s.polygon.difference(own).difference(runway).difference(carried)
        under = free.buffer(-band, join_style="mitre")
        fid = f"{FLOOR_REF}ag{s.structure}.{s.n}"
        new += [("tunnel_trench", fid, q) for q in _parts(under)]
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
        airport, g, unary_union([own, decks, carried, *outside]),
        (cells, polys, runway), law, band, notes, to_ll)
    new += road_cells
    floors += roads
    knife = unary_union([own, decks, carried, limited, *outside]).buffer(0.0)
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


class _Way(_t.NamedTuple):
    """One passage under the file's decks: ``plan`` all it takes, ``floor``
    the ground of it (the rest is the wall at its closed edges)."""

    plan: _t.Any
    floor: ObjectFloor


def _passages(airport, g, plans, standing, law, band: float, notes: list[str], to_ll
              ) -> list[_Way]:
    """THE WAY UNDER A DECK GOES FROM LEVEL TO LEVEL (goal card author-heights
    2026-12-21; RULINGS 2026-12-18c): the ground under the file's decks where
    it lays none, wherever a floor of it meets that ground, is carried
    straight between the edges of his floors round it (:func:`_carry`), under
    the deck's underside; a floor that stands no lower than the underside is
    the deck's own level, no end of the way.  It takes in our ground between a deck and a floor's
    edge, or a mapped road's end, that faces it within the road contact's own
    reach (``[road_contact] contact_reach_m``) -- never aircraft pavement, a
    runway or a building pad, nor past a wall of the file.  His floors and the
    roads that run in are met; along the rest of its edge stands a wall.
    MEASURED KPHX: a taxiway bridge's road held 4.4 m over the floors either
    side of it, with a strip of our paving 8 m over them beside it."""
    cells, polys, runway = standing
    decks = g.of("deck")
    if not decks:
        return []
    own = unary_union([q for _s, _k, q in plans])
    cap, reach = float(law.tables.common.road_max_grade), float(
        law.tables.emit.road_contact.contact_reach_m)
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    over = unary_union([s.polygon for s in decks])
    walls = unary_union([s.line.buffer(_SAME_M) for s in g.of("wall")])
    aircraft, alone = aircraft_pavement(airport, cells, law, own)
    closed = unary_union([own, runway.buffer(band, join_style="mitre"), *(
        p for p, c in zip(polys, cells, strict=True) if is_rigid_role(law, c.role)),
        *aircraft]).difference(over.difference(own))
    roads = unary_union(_parts(unary_union([*alone, *(
        p for p, c in zip(polys, cells, strict=True) if c.role in ROAD_ROLES)]).difference(
            unary_union([over, own]))))
    lines = [(ln, ribbon_half_width_m(w.tags, law)) for w in airport.osm_ways
             if w.tags.get("highway") and not is_bridge_way(w.tags) and len(w.points) > 1
             and _level(w.tags) <= 0 and (ln := shapely.LineString(w.points)).dwithin(over, band)]
    out: list[_Way] = []
    count: dict[int, int] = {}
    for part in _parts(over.difference(closed)):
        # (what stands near it: the whole airport was read again per edge)
        here = shapely.box(*part.buffer(3.0 * reach).bounds)
        shut_near, roads_near = closed.intersection(here), roads.intersection(here)
        across = unary_union([shut_near.buffer(-_SAME_M), walls.intersection(here)])
        near = [(s, q, _low_edges(q.boundary.difference(walls), s, decks, reach, step))
                for s, _k, q in plans if q.dwithin(part, reach)]
        mouths = [q.buffer(hw) for ln, hw in lines for q in line_parts(
            ln.intersection(part.buffer(reach)).difference(part)) if q.dwithin(part, band)]
        mouths = [m for m in mouths if m.intersects(roads_near)]
        ends = [roads_near.boundary.intersection(m).difference(walls) for m in mouths]
        plan = unary_union([part, *(_between(e, part, across, reach, step)
                                    for e in [e for _s, _q, e in near] + ends)])
        # a gap no wider than a wall between the way and his floors is the way
        beside = unary_union([*(q for _s, q, e in near if not e.is_empty), plan])
        beside = beside.buffer(band, join_style="mitre").buffer(-band, join_style="mitre")
        # ... and so is our paving with nothing but the two round it
        round_it = beside.buffer(_SAME_M)
        plan = unary_union([p for p in _parts(unary_union([
            plan, beside.intersection(plan.buffer(reach)), *(
                q for q in _parts(roads_near.difference(beside)) if q.dwithin(plan, _SAME_M)
                and q.boundary.difference(round_it).length < band)]).difference(shut_near))
            if p.dwithin(part, _SAME_M)])
        met = [(s, ln) for s, _q, e in near for ln in line_parts(
            e.intersection(plan.buffer(_SAME_M))) if ln.length > 2.0 * _SAME_M]
        if not met:
            continue
        roadside = unary_union([roads_near.intersection(m).buffer(_SAME_M) for m in mouths])
        open_at = unary_union([roadside, *(ln.buffer(_SAME_M) for _s, ln in met)])
        shut = plan.boundary.difference(open_at)
        foot = unary_union(_parts(plan.difference(
            shut.buffer(band, join_style="mitre", cap_style="flat"))))
        foot = shapely.segmentize(foot, step)
        known = np.concatenate([np.c_[xy, s.at(xy)] for s, ln in met
                                for xy in [shapely.get_coordinates(ln.segmentize(step))]])
        # a road's mouth is a side of the way too, at what the way reaches it
        # with: from there it is straight to the next
        xy = shapely.get_coordinates(plan.boundary.intersection(roadside).segmentize(step))
        if len(xy):
            known = np.r_[known, np.c_[xy, _carry(known, xy, airport.dem, cap)]]
        # (a corner that touches itself to the last bit has no triangles)
        tris = shapely.get_parts(shapely.constrained_delaunay_triangles(
            shapely.set_precision(foot, 0.01)))
        if not len(tris):
            continue
        xy = shapely.get_coordinates(tris).reshape(len(tris), -1, 2)[:, :3].reshape(-1, 2)
        z = _carry(known, xy, airport.dem, cap)
        roof = undersides(decks, xy, _SAME_M)
        z = np.minimum(z, roof - STEP_M)
        s = max(decks, key=lambda d: d.polygon.intersection(part).area)
        k = count[s.n] = count.get(s.n, 0) + 1
        fid = f"{FLOOR_REF}ag{s.structure}.{s.n}.{k}"
        out.append(_Way(plan, ObjectFloor(
            fid, f"structure {s.structure}", g.path.rsplit("/", 1)[-1], (), 0.0,
            float(z.min()), foot, np.c_[xy, z].reshape(-1, 3, 3), kind=CARRIED,
            clearance_m=0.0)))
        notes.append(f"authored_way_under_deck: {foot.area:.0f} m2 under {_named(s)} at "
                     f"{_ll(to_ll, foot)} ({plan.difference(part).area:.0f} m2 of ours beside "
                     f"it) carried {z.min():.2f} to {z.max():.2f} m between "
                     f"{len({s.n for s, _ln in met})} floor(s) of the file and {len(mouths)} "
                     f"road mouth(s)")
        room = roof - z
        if room.min() < (least := design_clearance_m({}, law)):
            notes.append(f"authored_way_low: {fid[len(FLOOR_REF):]} stands {room.min():.2f} m "
                         f"under the deck, a road asks {least:.1f} m")
    return out


def _level(tags) -> int:
    """A way's ``layer``."""
    try:
        return int(float(tags.get("layer") or 0))
    except ValueError:
        return 0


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
        new += [("tunnel_trench", fid, c) for c in parts]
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
    survey at the bank slope.  An edge within ``[tunnel.object]
    shell_rim_ground_m`` of the survey is on it already.  A structure's shift is
    found after the map is cut: a bank is as wide as the rise as drawn asks,
    its crest and its toe are pinned after the shift."""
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
            on = (abs(off) if f.kind == AUTHORED else -off) > level
            tops += np.c_[xy, z - f.zero_z][on].round(3).tolist()
            length += ln.length * on.mean()
        out.append(_dc.replace(f, rim_tops=tuple(map(tuple, tops)), rim_banks=True)
                   if tops else f)
    if length:
        notes.append(f"authored_edge_banked: {length:.0f} m of open edge with no wall slope to "
                     "the survey")
    return out


def _low_edges(edge, s, decks, reach: float, step: float):
    """The stretches of ``edge`` of the floor ``s`` that stand under the
    undersides of the ``decks`` within ``reach``."""
    out = []
    for ln in line_parts(edge):
        xy = shapely.get_coordinates(ln.segmentize(step))
        ok = s.at(xy) < undersides(decks, xy, reach) - STEP_M
        out += [shapely.LineString(xy[i:i + 2]) for i in np.flatnonzero(ok[1:] & ok[:-1])]
    return shapely.line_merge(shapely.multilinestrings(out)) if out else shapely.MultiLineString()


def _between(edge, part, closed, reach: float, step: float):
    """The ground between ``edge`` and the nearest edge of ``part``, over the
    stretches of it that face ``part`` within ``reach`` with nothing
    ``closed`` between."""
    shapely.prepare(closed)
    out = []
    for ln in line_parts(edge):
        at = shapely.points(shapely.get_coordinates(ln.segmentize(step)))
        to = shapely.shortest_line(at, part)
        ok = (shapely.length(to) <= reach) & ~shapely.intersects(closed, to)
        c = shapely.get_coordinates(to).reshape(-1, 2, 2)
        out += [shapely.make_valid(shapely.Polygon([c[i, 0], c[i + 1, 0], c[i + 1, 1], c[i, 1]]))
                for i in np.flatnonzero(ok[1:] & ok[:-1])]
    return unary_union([q for g in out for q in polygon_parts_with_area(g)])


def _carry(known, xy, dem, cap: float) -> np.ndarray:
    """The height at ``xy`` of the way between the edge points ``known``
    (``(n, 3)``): straight from one edge to the next, and past the last of
    them on from its level at the road cap until it is on the survey."""
    from ..airport.dem import dem_z_many
    at = shapely.points(xy)
    known = known[np.unique(np.round(known[:, :2], 3), axis=0, return_index=True)[1]]
    hull = shapely.convex_hull(shapely.multipoints(known[:, :2]))
    t = np.empty((0, 3, 3))
    if hull.area > _SAME_M * hull.length:
        t = known[Delaunay(known[:, :2]).simplices]
        # points all but on one line make a triangle that skips those between
        side = np.hypot(*np.moveaxis(t[:, :, :2] - np.roll(t[:, :, :2], 1, axis=1), 2, 0))
        t = t[2.0 * shapely.area(shapely.polygons(t[:, :, :2])) > _SAME_M * side.max(axis=1)]
    if len(t):
        z = on_triangles(t, xy)
    else:                                                   # one straight edge
        far = max(known[:, :2], key=lambda p: math.dist(p, known[0, :2]))
        axis = shapely.LineString([far, max(known[:, :2], key=lambda p: math.dist(p, far))])
        s = shapely.line_locate_point(axis, shapely.points(known[:, :2]))
        o = np.argsort(s)
        z = np.interp(shapely.line_locate_point(axis, at), s[o], known[o, 2])
    ground = dem_z_many(dem, xy[:, 0], xy[:, 1])
    run = cap * shapely.distance(hull, at)
    return np.where(np.isfinite(ground), np.clip(ground, z - run, z + run), z)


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


def _outer_bands(faces, own, shared, g, other, band: float, breaks) -> list:
    """Per face the void band OUTSIDE it, in the pavement or road that lies
    across its edge with no contact.  Read off the edge of all the faces
    together (``own``), so the band turns every corner and closes where two
    faces meet: pavement that reached an authored face in a single point took
    the face's height there (measured: a taxiway 5.5 m under its bridge).  A
    file wall holds its own line (``shared``); the band runs on past its ends,
    over a crack between two of our own cells narrower than itself, and into
    the pavement between two contacts no road joins
    (``breaks``, :func:`_breaks`)."""
    edge = own.boundary.difference(shared)
    if edge.geom_type == "MultiLineString":
        edge = shapely.line_merge(edge)
    contacts = unary_union([s.line for s in g.of("contact")])
    ends = [shapely.Point(c) for s in g.of("wall") for c in (s.pts[0], s.pts[-1])]
    ends = [p for p in ends if edge.distance(p) <= 2.0 * _SAME_M
            or own.boundary.distance(p) <= 2.0 * _SAME_M
            and (contacts.is_empty or contacts.distance(p) > band)]
    strip = unary_union([edge.buffer(band, cap_style="flat", join_style="mitre"),
                         *(p.buffer(band, cap_style="square") for p in ends)])
    ring = strip.intersection(other).buffer(0.5 * band, join_style="mitre") \
        .buffer(-0.5 * band, join_style="mitre").intersection(strip).difference(own)
    # a break and the band it runs on from are one wall: a gap between them
    # narrower than it is no pavement (the two met in a point, and the apron's
    # heights either side of the wall in it, 3 m apart)
    ring = unary_union([ring, breaks])
    ring = unary_union([ring, ring.buffer(0.5 * band, join_style="mitre")
                        .buffer(-0.5 * band, join_style="mitre")
                        .intersection(breaks.buffer(band)).intersection(other).difference(own)])
    parts = _parts(ring)
    tree = shapely.STRtree(faces)
    out: list[list] = [[] for _ in faces]
    for p in parts:
        near = sorted(int(i) for i in tree.query(p, predicate="dwithin", distance=_SAME_M)) \
            or [int(tree.nearest(p))]
        for i in near[1:]:
            mine = p.intersection(faces[i].buffer(band, join_style="mitre"))
            out[i].append(mine)
            p = p.difference(mine)
        out[near[0]].append(p)
    return [unary_union(v) for v in out]


def taxi_routes(airport):
    """The apt.dat aircraft routes (row 1202)."""
    n = airport.taxi_nodes
    return shapely.MultiLineString([[n[e.a].xy, n[e.b].xy] for e in airport.taxi_edges
                                     if e.a in n and e.b in n and e.a != e.b])


def _breaks(g, land, cap: float, band: float):
    """THE WALL GOES ON INTO OUR GROUNDSIDE (master 2026-12-20): two contacts
    of one structure further apart in height than the ``land`` between them may
    climb (``cap``) are no one surface's -- the author's wall between them ends
    at the edge of his ground.  The band stands midway between the two, starts
    at the author's ground and ends where the way round it is long enough; the
    lane between two contacts that face each other slopes from one to the other
    unless that is a step (MEASURED KMRY: 203 m of wall down a hangar lane,
    1.3 m over 13 m).
    ``land``: our groundside without the runways, the building pads, the taxi
    routes and the author's ground.  Aircraft pavement is never broken: there
    the contact it cannot reach is not joined (:func:`joined_contacts`)."""
    contacts = [s for s in g.of("contact") if s.z]
    if len(contacts) < 2 or land.is_empty:
        return shapely.Polygon()
    xy = [shapely.get_coordinates(shapely.line_interpolate_point(
        s.line, np.linspace(0.0, 1.0, max(2, int(np.ceil(s.line.length / band)) + 1)),
        normalized=True)) for s in contacts]
    pts, first = np.unique(np.round(np.concatenate(xy), 3), axis=0, return_index=True)
    who = np.repeat(np.arange(len(xy)), [len(q) for q in xy])[first]
    z = np.concatenate([s.at(q) for s, q in zip(contacts, xy, strict=True)])[first]
    of = np.array([s.structure for s in contacts])[who]
    p, q, lines = _midway(pts)
    rise, d = abs(z[p] - z[q]), np.hypot(*(pts[p] - pts[q]).T)
    ok = (who[p] != who[q]) & (of[p] == of[q]) & (rise > STEP_M) & (rise > cap * d)
    p, q, lines, rise, d = p[ok], q[ok], lines[ok], rise[ok], d[ok]
    # facing: each is the other contact's nearest place to it
    face = np.array([s.line for s in contacts], dtype=object)
    lane = (d <= band + np.minimum(shapely.distance(shapely.points(pts[p]), face[who[q]]),
                                   shapely.distance(shapely.points(pts[q]), face[who[p]])))
    shapely.prepare(land)
    k = np.flatnonzero((~lane | (rise >= _STEP_GRADE * d)) & shapely.intersects(land, lines))
    ln = shapely.intersection(lines[k], shapely.buffer(      # half the way round
        shapely.points(pts[p[k]]), 0.5 * rise[k] / cap, quad_segs=16))
    k, ln = k[(on := shapely.intersects(land, ln))], ln[on]
    # only a line that leaves the land is cut to it (all of them, each against
    # the whole of it, took 137 s at a large airport)
    cut = ~shapely.covers(land, ln)
    ln[cut] = shapely.intersection(ln[cut], land)
    k, ln = k[(on := shapely.length(ln) > 0.0)], ln[on]
    # both contacts are met over open land, not across the author's ground
    room = land.buffer(_SAME_M)
    shapely.prepare(room)
    at = shapely.get_coordinates(shapely.point_on_surface(ln))
    seen = [shapely.covers(room, shapely.linestrings(np.stack([at, pts[e[k]]], axis=1)))
            for e in (p, q)]
    out = unary_union(ln[seen[0] & seen[1]]).buffer(
        0.5 * band, cap_style="square", join_style="mitre").intersection(land)
    own = unary_union([g.own(s) for s in g.ground()])
    return unary_union([w for w in _parts(out) if w.dwithin(own, 2.0 * band)])


def joined_contacts(airport, classification, law, notes: list[str]):
    """The authored ground with every contact cut back to where aircraft
    pavement can meet it (master 2026-12-20, option B; owner: groundside may
    not pull on airside, "airside is king").

    Aircraft pavement keeps its own cap, so two heights further apart than the
    way between them may climb cannot both be its edge.  It keeps first the
    contacts a taxi route crosses, then the other airside ones, then the road
    ones, each class the best fitting first; a stretch of contact out of reach
    of those it keeps is taken out of the contact line, and the author's edge
    there is the wall it is at any other edge with no contact
    (:func:`_outer_bands`).  Each is a note.  MEASURED KMRY: a road's end 8 m
    under the stands took an apron down 2.4 m; 1,647 rows not met came to 80."""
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
    room, ways = _room(pave, [s.line for s in g.of("wall")], cap, max(map(len, xys)))
    n = len(room)
    if not n:
        return g
    near, routes = cKDTree(room), taxi_routes(airport)
    shapely.prepare(pave)
    # one shift moves a structure whole: only its own contacts are compared
    held = {s.structure: (np.full(n, np.inf), np.full(n, -np.inf)) for s in contacts}
    todo = {}
    for s, xy in zip(contacts, xys, strict=True):
        far, at = near.query(xy, distance_upper_bound=2.0 * _ROOM_M)
        on = np.isfinite(far) & shapely.dwithin(pave, shapely.points(xy), band)
        if on.any():
            rank = 2 if s.meets != "airside" else int(not s.line.intersects(routes))
            todo[s.n] = (rank, s, xy, s.at(xy), on, cap * np.where(on, far, 0.0),
                         np.where(on, at, 0))
    cut: dict[int, list] = {}
    to_ll = airport.frame.transformers()[1]

    def miss(t):
        _r, s, _xy, z, on, d, at = t
        top, low = held[s.structure]
        return np.where(on, np.maximum(z - top[at] - d, low[at] - d - z), -np.inf)
    while todo:
        off_by = {i: miss(t) for i, t in todo.items()}
        i = min(todo, key=lambda i: (todo[i][0], max(off_by[i].max(), 0.0),
                                     -todo[i][1].line.length, i))
        rank, s, xy, z, on, d, at = todo.pop(i)
        off = off_by[i]
        if rank == 2:          # ... and its own ends, from where it fits best
            k = int(np.where(on, off, np.inf).argmin())
            off = np.where(on, np.maximum(off, abs(z - z[k]) - cap * np.hypot(
                *(xy - xy[k]).T)), -np.inf)
        bad = off > STEP_M
        if bad.any():
            bad |= on & (np.r_[bad[1:], False] | np.r_[False, bad[:-1]])
            if (on & ~bad).sum() <= 2:
                bad = on
            cut[i] = _runs(s, xy, ~bad)
            w = int(off.argmax())
            notes.append(f"authored_contact_walled: {bad.sum() * s.line.length / len(xy):.0f} m "
                         f"of {_named(s)} ({s.meets}) at {_ll(to_ll, shapely.Point(xy[w]))}, "
                         f"{off[w]:.2f} m out of reach of the aircraft pavement along it")
        ok = on & ~bad
        if ok.any() and todo:
            rest = np.concatenate([t[3] for t in todo.values()])
            top, low = held[s.structure]
            for sign, best, keep in ((1.0, top, np.minimum), (-1.0, low, np.maximum)):
                h = sign * z[ok]          # past the last height left it asks nothing
                far = _from(ways, at[ok], h - h.min() + d[ok],
                            max(float((sign * rest).max() - h.min()), 0.0))
                keep(best, sign * (far + h.min()), out=best)
    return _dc.replace(g, shapes=tuple(q for s in g.shapes for q in cut.get(s.n, [s]))) \
        if cut else g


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


def _runs(s, xy, keep) -> list:
    """The stretches of a contact ``keep`` holds, as contacts of their own."""
    ends = np.flatnonzero(np.diff(np.r_[False, keep, False]))
    return [_dc.replace(s, pts=tuple(map(tuple, xy[a:b].tolist())),
                        z=tuple(s.at(xy[a:b]).tolist()))
            for a, b in ends.reshape(-1, 2) if b - a > 1]


def _room(pave, walls, cap: float, starts: int) -> tuple:
    """``(points, ways)``: a grid over the pavement and the climb each step of
    it allows; a step across the pavement's edge or a wall is none."""
    x0, y0, x1, y1 = pave.bounds
    gx, gy = np.meshgrid(np.arange(x0, x1, _ROOM_M), np.arange(y0, y1, _ROOM_M), indexing="ij")
    shapely.prepare(pave)
    inside = shapely.contains_xy(pave, gx, gy)
    at = np.where(inside, np.cumsum(inside).reshape(inside.shape) - 1, -1)
    xy = np.c_[gx[inside], gy[inside]]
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


def _midway(pts):
    """``(p, q, lines)``: the places nearest two of ``pts`` at once, a line
    for each pair of neighbours (their Voronoi diagram, closed by four far
    points)."""
    from scipy.spatial import Voronoi
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    far = 10.0 * float((hi - lo).max() + 1.0) * np.array([[1, 1], [1, -1], [-1, 1], [-1, -1]])
    vor = Voronoi(np.r_[pts, 0.5 * (lo + hi) + far])
    pq, ends = vor.ridge_points, np.array(vor.ridge_vertices)
    ok = (pq < len(pts)).all(axis=1) & (ends >= 0).all(axis=1)
    return pq[ok, 0], pq[ok, 1], shapely.linestrings(vor.vertices[ends[ok]])


def _lines(geom) -> list:
    """The runs of ``geom``, joined end to end."""
    return line_parts(shapely.line_merge(shapely.MultiLineString(line_parts(geom))))


def _steps(g, plans, band: float, weld: float, notes: list[str], to_ll) -> list:
    """Per face of ``plans`` the strip inside it (``band`` wide) along its
    higher neighbours: the walls of the file whose low side it is and the
    authored faces standing over it, across a gap the map welds (``weld``) too
    (MEASURED KMRY: pad 1.482 took the 73.34 m of a terrace 0.3 m off its edge
    at one corner, and stood 18 m over its own 48.08 m)."""
    walls = [(s, s.low_strip(band), s.line.buffer(_SAME_M)) for s in g.of("wall")]
    tree = shapely.STRtree([q for _s, _k, q in plans])
    out = [[] for _ in plans]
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
            for ln in edges:
                at = [(ln.interpolate(t, normalized=True).coords[0]) for t in (0.0, 0.5, 1.0)]
                rise = a.at(at) - b.at(at)
                k = int(abs(rise).argmax())
                if ln.length <= 2.0 * _SAME_M or (
                        a.structure == b.structure and abs(rise[k]) <= STEP_M):
                    continue
                low = j if rise[k] > 0 else i
                out[low].append(ln.buffer(band, cap_style="flat", join_style="mitre"))
                notes.append(f"authored_edge_no_wall: {ln.length:.1f} m between {_named(a)} and "
                             f"{_named(b)} at {_ll(to_ll, ln)}, {abs(rise[k]):.2f} m apart")
    void = [unary_union(v).intersection(q) for v, (_s, _k, q) in zip(out, plans, strict=True)]
    for i, at in _points_under(plans, tree, void):
        void[i] = unary_union([void[i], *(p.buffer(band, cap_style="square") for p in at)]) \
            .intersection(plans[i][2])
    return void


def _points_under(plans, tree, void) -> list[tuple[int, list]]:
    """``(face, points)``: the corners of the file where a face, its strip
    taken off, still touches one standing over it.  One vertex cannot be both
    heights: the lower face stood up to 4.4 m high there."""
    pts = shapely.points(np.unique(np.concatenate(
        [shapely.get_coordinates(q) for _s, _k, q in plans]), axis=0))
    ip, jf = tree.query(pts, predicate="dwithin", distance=_SAME_M)
    many = np.bincount(ip, minlength=len(pts))[ip] > 1
    ip, jf = ip[many], jf[many]
    z = np.empty(len(ip))
    for j in np.unique(jf):
        z[jf == j] = plans[j][0].at(shapely.get_coordinates(pts[ip[jf == j]]))
    top = np.full(len(pts), -np.inf)
    np.maximum.at(top, ip, z)
    low = z < top[ip] - STEP_M
    out = []
    for j in np.unique(jf[low]):
        near = pts[ip[low & (jf == j)]]
        left = near[shapely.dwithin(near, plans[j][2].difference(void[j]), _SAME_M)]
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

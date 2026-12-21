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
from ..classify.roles import Cell
from ..geom.authored_ground import STEP_M
from ..geom.parts import densified_parts, line_parts, polygon_parts_with_area
from ..geom.plane_groups import plane_fit_m, plane_groups
from ..law.tables import is_rigid_role, role_cap, role_side
from ..model.structures import AUTHORED, UNDER_DECK
from .cell_knife import knife_cells
from .floor_decks import floor_decks

__all__ = ["add_object_floor_cells", "authored_ground_cells", "decks_frame_off", "floor_mouths",
           "not_floors",
           "object_floor_stage",
           "pit_group"]

_RUNWAY_FAMILY = ("runway", "runway_crossing")
#: a ring vertex this near (m) the line through its neighbours stands ON
#: it: the floor's triangulation samples its ring on its straight edges
#: exactly, and a coordinate carries ~1e-12 m of rounding
_ON_LINE_M = 1e-6
#: two lines of the authored file this near are one line: wider than the
#: file's own rounding, far under its least wall
_SAME_M = 0.1
#: the least grade a drop is a step at, not a slope (``verify.steps.STEP_MIN_GRADE``)
_STEP_GRADE = 0.5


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
    cells = classification.cells
    polys = [shapely.make_valid(shapely.Polygon(c.ring, c.holes)) for c in cells]
    band = 0.5 * float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    to_ll = airport.frame.transformers()[1]
    decks = unary_union([s.polygon for s in g.of("deck")])
    runway = unary_union([p for p, c in zip(polys, cells, strict=True)
                          if c.role in _RUNWAY_FAMILY])
    off_runway = runway.buffer(band, join_style="mitre")
    plans: list[tuple] = []               # (shape, its part number, polygon)
    gone = runway
    for s in g.ground():
        p = s.polygon
        if p.intersects(runway):
            notes.append(f"authored_floor_under_runway: {p.intersection(runway).area:.0f} m2 of "
                         f"{_named(s)} at {_ll(to_ll, p.intersection(runway))}, not cut there")
            p = p.difference(off_runway)
        parts = _parts(p.difference(gone))
        if not parts:
            notes.append(f"authored_ground_lost: {_named(s)} at {_ll(to_ll, s.polygon)} "
                         f"({s.polygon.area:.1f} m2)")
        plans += [(s, k, q) for k, q in enumerate(parts)]
        gone = unary_union([gone, *parts])
    own = unary_union([q for _s, _k, q in plans])
    inside = _steps(g, plans, band, notes, to_ll)
    shared = unary_union([s.line.buffer(_SAME_M, cap_style="flat") for s in g.of("contact")]
                         + [s.line.buffer(_SAME_M) for s in g.of("wall")
                            if any(s.low_strip(band).intersection(q).area > 0.5 * band * band
                                   for _s, _k, q in plans)])
    other = unary_union([p for p, c in zip(polys, cells, strict=True)
                         if c.role not in _RUNWAY_FAMILY])
    new: list[tuple] = []
    floors: list[ObjectFloor] = []
    kept = unary_union([own, _routes(airport).buffer(band),
                        *(p for p, c in zip(polys, cells, strict=True)
                          if c.role in _RUNWAY_FAMILY or is_rigid_role(law, c.role))])
    # each pavement by the ceiling no pavement crosses and its own class's cap
    common = law.tables.common
    by_cap: dict[tuple[float, float], list] = {}
    for p, c in zip(polys, cells, strict=True):
        top = {"airside": common.pavement_max_grade,
               "groundside": common.road_max_grade}.get(role_side(law, c.role))
        if top is not None:
            cap = role_cap(law, c.role, c.code_number, c.code_letter)
            by_cap.setdefault((float(top), float(top if cap is None else cap.longitudinal)),
                              []).append(p)
    pave = [(unary_union(ps).difference(kept), *caps) for caps, ps in sorted(by_cap.items())]
    outside = _outer_bands([q for _s, _k, q in plans], own, shared, g, other, band,
                           _breaks(g, pave, band))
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
    for s in g.of("deck"):
        # the ground under a deck where the file lays none: a ceiling, a band
        # off the deck's edge, so nothing stands through the deck
        free = s.polygon.difference(own).difference(runway)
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
    knife = unary_union([own, decks, *outside]).buffer(0.0)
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


def _routes(airport):
    """The apt.dat aircraft routes (row 1202)."""
    n = airport.taxi_nodes
    return shapely.MultiLineString([[n[e.a].xy, n[e.b].xy] for e in airport.taxi_edges
                                     if e.a in n and e.b in n and e.a != e.b])


def _breaks(g, pave, band: float):
    """THE WALL GOES ON INTO OUR PAVEMENT (master 2026-12-20): two contacts of
    one structure further apart in height than the pavement between them may
    climb are no one surface's -- the author's wall between them ends at the
    edge of his ground.  The band stands midway between the two and ends where
    the way round it is long enough for the pavement.  ``pave``: ``(where, the
    ceiling, its own cap)`` of our pavement, without the runways, the building
    pads, the taxi routes and the author's ground: the ceiling (5 %, a road's
    10 %) says whether a wall stands there -- by the apron's 1.5 % one stood
    in the open apron 109 m from either contact -- and the cap how long it is.
    It starts at the author's ground; and the lane between two contacts that
    face each other slopes from one to the other unless that is a step
    (MEASURED KMRY: 203 m of wall down a hangar lane, 1.3 m over 13 m).
    No wall crosses what ``pave`` leaves out; two airside contacts are never
    parted (their rows are reported)."""
    contacts = [s for s in g.of("contact") if s.z]
    if len(contacts) < 2:
        return shapely.Polygon()
    xy = [shapely.get_coordinates(shapely.line_interpolate_point(
        s.line, np.linspace(0.0, 1.0, max(2, int(np.ceil(s.line.length / band)) + 1)),
        normalized=True)) for s in contacts]
    pts, first = np.unique(np.round(np.concatenate(xy), 3), axis=0, return_index=True)
    who = np.repeat(np.arange(len(xy)), [len(q) for q in xy])[first]
    z = np.concatenate([s.at(q) for s, q in zip(contacts, xy, strict=True)])[first]
    road = np.array([s.meets != "airside" for s in contacts])[who]
    of = np.array([s.structure for s in contacts])[who]
    p, q, lines = _midway(pts)
    rise = abs(z[p] - z[q])
    ok = (who[p] != who[q]) & (road[p] | road[q]) & (of[p] == of[q]) & (rise > STEP_M)
    p, q, lines, rise = p[ok], q[ok], lines[ok], rise[ok]
    # facing: each is the other contact's nearest place to it
    d = np.hypot(*(pts[p] - pts[q]).T)
    face = np.array([s.line for s in contacts], dtype=object)
    lane = (d <= band + np.minimum(shapely.distance(shapely.points(pts[p]), face[who[q]]),
                                   shapely.distance(shapely.points(pts[q]), face[who[p]])))
    ok = ~lane | (rise >= _STEP_GRADE * d)
    p, q, lines, rise, d = p[ok], q[ok], lines[ok], rise[ok], d[ok]
    room = unary_union([w for w, *_g in pave]).buffer(_SAME_M)
    shapely.prepare(room)
    out = []
    for where, ceiling, cap in pave:
        shapely.prepare(where)
        r = 0.5 * rise / cap                                # half the way round
        k = np.flatnonzero((ceiling * d < rise)
                           & shapely.intersects(where, lines))
        ln = shapely.intersection(lines[k], shapely.buffer(
            shapely.points(pts[p[k]]), r[k], quad_segs=16))
        k, ln = k[(on := shapely.intersects(where, ln))], ln[on]
        # only a line that leaves the pavement is cut to it (all of them, each
        # against the whole of it, took 137 s at a large airport)
        cut = ~shapely.covers(where, ln)
        ln[cut] = shapely.intersection(ln[cut], where)
        k, ln = k[(on := shapely.length(ln) > 0.0)], ln[on]
        # both contacts are met over open pavement, not across the author's ground
        at = shapely.get_coordinates(shapely.point_on_surface(ln))
        seen = [shapely.covers(room, shapely.linestrings(np.stack([at, pts[e[k]]], axis=1)))
                for e in (p, q)]
        out.append(unary_union(ln[seen[0] & seen[1]]).buffer(
            0.5 * band, cap_style="square", join_style="mitre").intersection(where))
    own = unary_union([s.polygon for s in g.ground()])
    return unary_union([w for w in _parts(unary_union(out)) if w.dwithin(own, 2.0 * band)])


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


def _steps(g, plans, band: float, notes: list[str], to_ll) -> list:
    """Per face of ``plans`` the strip inside it (``band`` wide) along its
    higher neighbours: the walls of the file whose low side it is and the
    authored faces standing over it."""
    walls = [(s, s.low_strip(band), s.line.buffer(_SAME_M)) for s in g.of("wall")]
    tree = shapely.STRtree([q for _s, _k, q in plans])
    out = [[] for _ in plans]
    walled = unary_union([b for _s, _strip, b in walls])
    for _s, strip, _b in walls:
        for i in tree.query(strip, predicate="intersects"):
            out[int(i)].append(strip)
    for i, (a, _k, p) in enumerate(plans):
        for j in tree.query(p, predicate="dwithin", distance=STEP_M):
            j = int(j)
            if j <= i:
                continue
            b, _k2, q = plans[j]
            edge = p.boundary.intersection(q.buffer(_SAME_M)).difference(walled)
            for ln in line_parts(shapely.line_merge(edge) if edge.geom_type != "LineString"
                                 else edge):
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

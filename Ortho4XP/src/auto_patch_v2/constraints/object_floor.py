"""THE OBJECT FLOOR'S PINS (#1903, owner 2026-11-06T00:07Z: "a simple
continuous trench tracing the whole object"): every vertex of a trench
object's footprint face (``planar/object_floor_cells``, ref
``object_floor:<id>``) is pinned UNDER the object's own floor over it — the
lowest of its placed floor faces there (``airport/object_floor.floor_z_at``),
plates and ramps alike, end to end to the lips — by ``[tunnel.object]
floor_clearance_m`` (owner RULINGS 2026-11-06d (4): "the cut is deep enough
that it's completely below the floor so the floor is visible"; 2026-11-10o
(1)).  No station, no axis, no descent law: the object states the surface
and the pins are the law.

THE RIM AT THE FRAME'S TOP (2026-11-06d (5), #1921 / #1936): every vertex
of the cut's rim — the void band's outer ring — that no road, runway or
other structure carries is pinned at the frame's top there
(``ObjectFloor.rim_tops``, ``airport/floor_rim``): the taxiway crossing a
tunnel roof is held flush with the roof's edge and the ground meets the
walls' top edge; the solve grades what lies beyond to them.

NEVER A LEVEL THE PAD CANNOT HOLD: a held pad and its plateau apron stand at
the datum their airside frontage sets (``constraints/platform.
frontage_hold_rows``), so ONE pinned rim vertex seats the whole pad.  A pin
outside the levels the pad's frontage contacts can be graded to
(``planar/pad_blocks.Block.level_band``) is left out there and the trench
meets the pad at the pad's own level.  MEASURED KPHX Terminal 4: 41 rim pins
of an open road helix at 340.48, against contacts that hold 343.0-345.5,
held the pad, and through its frontage the apron round it, 5 m under the
ground.  A tunnel roof near its pad's level keeps its pins (EGLL, #1921:
all 73 on held pads).

AIRSIDE PAVEMENT MEETS THE AUTHOR'S GROUND ONLY (#2461): the taxiway or the
apron beside a trench is flush with a roof or a wall that tops out at the
frame's own zero, to ``[tunnel.object] shell_rim_ground_m``.  A top further
under it is an opening -- an open ramp's lip, where the floor's own edge is
the highest solid in reach, or a wall falling with the ramp -- and states no
level for that pavement: it keeps its grade and the wall is the step.
MEASURED KDFW: such pins held one apron at 168.78 and at 178.78 m, 33 m
apart, and the airside solve had no solution.  A walled pit's lowered rim
(``rim_banks``, #1949 R2) is stated on purpose and stays.
"""
from __future__ import annotations

import dataclasses as _dc
import functools
import math
import typing as _t

import numpy as np

from ..geom.authored_ground import NEAR_M, STEP_M, on_triangles, undersides
from ..geom.exact import hypot_array
from ..geom.lowest_face import floor_z_at
from ..geom.route_over_pad import RouteWitness
from ..law import Law
from ..law.tables import (
    airside_paved_roles,
    apron_roles,
    is_rigid_role,
    road_family_roles,
    storey_m,
)
from ..model.airport import Airport
from ..model.constraints import Band, Pin, Row, Source
from ..model.planar import PlanarMap, plateau_block_of, stood
from ..model.platform import datum_vertices, stage_air_vertices
from ..model.structures import (
    AUTHORED,
    AUTHORED_CONTACT,
    AUTHORED_LEVEL,
    AUTHORED_MARK,
    MODELS_CONTACT,
    UNDER_ROAD,
)
from ..model.structures import OBJECT_FLOOR_REF as FLOOR_REF
from ..model.structures import OBJECT_FLOOR_WALL_REF as FLOOR_WALL_REF
from .unrouted_pavement import JUNCTION_ROLE, _face_poly
from .water_deck import anchors

__all__ = ["GEN", "object_floor_pins"]

GEN = "object_floor"
#: a ring vertex the map placed this far outside its floor's faces still
#: reads the nearest face's plane (the ring's densified chords, snapping)
_EDGE_M = 1.0
#: the roles whose own law carries a rim vertex they share (the runway is
#: king, a road keeps its profile, another structure its own datum)
_KEEP_ROLES = ("runway", "runway_crossing", "tunnel_ramp", "tunnel_trench")
#: the roles an authored pin never takes: the runway keeps its own law
_RUNWAY_ROLES = ("runway", "runway_crossing")
#: the ceiling's ruling HEAD (``[design] hard_rulings``, pad tier)
CEILING_RULING = "authored_ground.road under a drawn road (RULINGS 2026-12-23h)"
#: the head of a pad of OURS under models of his at no stated height
#: (``Ground.added``; ``[design] level_ranks``)
PAD_RULING = "authored_ground.pad of ours (RULINGS 2026-12-21b)"
#: ``author_pad_apron_pins``: apron vertices a pad of ours holds up
STATS: dict[str, dict[str, int]] = {}


def object_floor_pins(planar: PlanarMap, law: Law, airport: Airport) -> list[Row]:
    """One senior ``Pin`` per vertex of every object floor's cut face, and
    one per rim vertex at the frame's top (module doc); a floor (``Band``) per
    apron vertex on a pad of ours (:func:`_kept_airside`)."""
    floors = {f.id: f for f in (getattr(planar, "object_floors", ()) or ())}
    STATS["object_floor_pins"] = {"author_pad_apron_pins": 0}
    if not floors:
        return []
    law_clearance = float(law.tables.structures.tunnel.object.floor_clearance_m)
    by_floor: dict[str, set[int]] = {}
    rim_of: dict[str, set[int]] = {}
    wall_of = {FLOOR_WALL_REF + fid[len(FLOOR_REF):]: fid for fid in floors}
    for f in planar.faces.values():
        fid = f.ref.split("#")[0]
        if fid in floors:
            vs = by_floor.setdefault(fid, set())
        elif f.role == "retaining_wall" and fid in wall_of:
            vs = rim_of.setdefault(wall_of[fid], set())
        else:
            continue
        vs.update(planar.ring_vertices(f.ring))
        for h in getattr(f, "holes", ()) or ():
            vs.update(planar.ring_vertices(h))
    rows: list[Row] = []
    done: set[int] = set()
    # (his own shapes in the file's order, which is his layers', the highest
    # first: where two share an edge a little apart in height, the first is the
    # ground there, as it is in plan)
    order = [fid for fid in floors if fid in by_floor and floors[fid].kind != UNDER_ROAD]
    under, held = _kept_airside(planar, law, airport, floors, order, law_clearance)
    over = _over_a_road(planar, law)
    rows += held
    STATS["object_floor_pins"]["author_pad_apron_pins"] = len(held)
    met: dict[str, dict[int, float]] = {}
    for a in anchors(planar, law, {}) if order else ():
        if a.object_id.startswith(AUTHORED_MARK):
            met.setdefault(a.object_id[len(AUTHORED_MARK):], {}).update(
                zip(a.stations, a.station_tops, strict=True))
    for fid in order:
        fl, vs = floors[fid], by_floor[fid]
        clearance = fl.cut_clearance(law_clearance)       # a deck stack's: 0 (#1971 v2 §3.1)
        ids = sorted(vs)
        xy = np.array([planar.vertices[v].xy for v in ids], float)
        src = Source(GEN, "owner 2026-11-06T00:07Z (#1903): the trench object's own floor "
                     "is the cut over its whole footprint; RULINGS 2026-11-06d (4): the cut "
                     f"{clearance:g} m beneath it", (fid, fl.object_id))
        if fl.kind == AUTHORED:
            # each vertex off the floor's own triangles, one off its edge at
            # the nearest point of them: the plane of the nearest triangle
            # carried on past its edge stood 1.7 m wrong at a vertex the map
            # snapped 4 cm off a strip 0.6 m wide
            zs = on_triangles(fl.faces, xy)
            # (... and one on his contact with aircraft pavement at the contact's
            # own height, the one number both are pinned at)
            his = met.get(fid[len(FLOOR_REF + AUTHORED_MARK):].split(".")[0], {})
            zs = np.array([his.get(v, z) for v, z in zip(ids, zs.tolist(), strict=True)])
            if _shape_n(fid) in over:
                survey = np.array([planar.vertices[v].dem_z for v in ids], float)
                zs = np.fmin(zs, np.fmin(survey, undersides(
                    planar.authored_ground.limits(), xy, NEAR_M) - STEP_M))
            src = _dc.replace(src, ruling=PAD_RULING if _shape_n(fid) in
                              planar.authored_ground.added else AUTHORED_LEVEL)
            rows += _authored_pins(planar, ids, zs - clearance, done, src, under)
            continue
        zs = floor_z_at(fl.faces, xy[:, 0], xy[:, 1], edge_m=_EDGE_M)
        for v, z in zip(ids, zs.tolist(), strict=True):
            if z == z:                      # nan: no face within reach
                rows.append(Pin(v, float(z) - clearance, src))
    walls = {v for wid, vs in rim_of.items() if floors[wid].kind == AUTHORED for v in vs}
    rows += _walled_over(planar, law, walls - done, done, under, set(by_floor))
    keep = set(_KEEP_ROLES) | set(road_family_roles(law))
    pinned = {r.v for r in rows}
    own = {fid: w for w, fid in wall_of.items()}
    bands = _held_bands(planar, law) if rim_of else {}
    for fid, vs in sorted(rim_of.items()):
        if floors[fid].kind in (AUTHORED, UNDER_ROAD):
            continue        # its open edges are its own vertices, pinned above
        got = _rim_pins(planar, floors[fid], own[fid], sorted(vs - pinned), keep, law, bands)
        pinned.update(r.v for r in got)
        rows.extend(got)
    return rows + _road_ceilings(planar, law, pinned)


def _road_ceilings(planar: PlanarMap, law: Law, pinned: set[int]) -> list[Row]:
    """NOTHING OF OURS STANDS THROUGH A ROAD THE PACK DRAWS: one hard ceiling
    ``Band`` per vertex under the lowest of them, one step of the file under it
    (docs/SEATING-CONTRACT.md: a limit is a ceiling, the road under it is graded
    through).  What is decided already keeps its height: the airside, a pad of
    ours, a pinned vertex.  Read in ONE pass, the deck tree built once (lane
    lrules: 192 s of a 776 s KPHX replay)."""
    g = getattr(planar, "authored_ground", None)
    limits = g.limits() if g is not None else ()
    if not limits:
        return []
    keep = set(stage_air_vertices(planar, law)) | pinned | {
        v for f in planar.faces.values() if is_rigid_role(law, f.role)
        for ring in (f.ring, *f.holes) for v in planar.ring_vertices(ring)}
    # (... and what only a wall stands on, which no row holds up)
    ids = [v for v, x in planar.vertices.items() if v not in keep and any(
        planar.faces[f].role != "retaining_wall" for f in x.incident_faces)]
    low = undersides(limits, [planar.vertices[v].xy for v in ids], float(
        law.tables.emit.identity.min_distinct_spacing_m))
    src = Source(GEN, CEILING_RULING, ())
    return [Band(v, None, z - STEP_M, src) for v, z in zip(ids, low.tolist(), strict=True)
            if z < np.inf]


def _kept_airside(planar: PlanarMap, law: Law, airport: Airport, floors: dict,
                 order: list[str], law_clearance: float) -> tuple[set[int], list[Row]]:
    """The vertices airside pavement keeps at a pack's authored ground, and the
    floors a pad of ours sets the apron's.  Kept: those inside a deck the file
    states, where the pavement is the deck's top; and those off his standing
    objects, where a ramp of his that runs along the apron meets the apron's
    own surface (owner RULINGS 2026-12-21d: beyond them the pavement is
    ours), or where all of his that meets it is a road's, a cut's or a bank's
    (``Ground.on_road``: his road comes to the apron, never the other way).  A pad
    of ours under models of his at no stated height (``Ground.added``) holds the apron
    on it at its level (owner
    2026-12-23T00:43Z; our ground never covers an object, RULINGS 2026-12-21b)
    by a hard row in the pads' tier, which every airside grade outranks, or down to
    the foot of its one model's walls (``Shape.z2``), at most the pads' own
    ``[design] level_give_m`` (a door further over the apron shows); along an
    airside contact beside an outlined object
    the apron stays pinned (MEASURED KPHX: a floor alone left it up to 2.4 m
    over his contacts on such a pad, and 1.3 m over the feet of Terminal 4's
    piers), and nowhere else on it (MEASURED KDFW: one corner between two walls
    held an apron 0.2 m off its grade); a road level (``Ground.roads``) holds it
    up only, another floor being beside it.  It takes no taxiway (a junction no
    route runs on is an apron: MEASURED KPHX 33.434200,-112.006816, the fire
    station's yard 1.1 m under its walls), and no apron where its level is a
    storey off the survey: that is another floor of the building, unless the pad
    is the lower and no road runs on it
    (``Ground.roads``: no wall parts them there), a floor under the apron alone.
    The first of ``order`` with a face at the vertex decides, as it does for
    the pin.  MEASURED KPHX: Terminal 3's concourse stood up to 2.2 m over the
    apron, no apron vertex of its pad at the pad's level."""
    g = getattr(planar, "authored_ground", None)
    if g is None:
        return set(), []
    import shapely
    paved = set(airside_paved_roles(law))
    air = {v for v, vx in planar.vertices.items()
           if any(planar.faces[f].role in paved for f in vx.incident_faces)}
    if not air:
        return set(), []
    vs = list(air)
    tree = shapely.STRtree(shapely.points([planar.vertices[v].xy for v in vs]))
    kept = {vs[int(k)] for s in g.of("deck") for k in tree.query(
        s.polygon, predicate="intersects")}
    if g.outlines is None:
        return kept, []
    reach = float(law.tables.structures.building_pad.author_object_pad_m)
    near = tree.query(np.array(g.outlines, object), "dwithin", distance=reach + NEAR_M)[1]
    off = set(vs) - {vs[int(k)] for k in near}
    met = {vs[int(k)] for k in tree.query(
        np.array([s.line for s in g.of("contact") if s.meets == "airside"], object), "dwithin",
        distance=_snap_m(law))[1]}
    apron, storey, d = apron_roles(law), storey_m(law), law.tables.emit.design
    give = float(d.level_give_m[d.level_tiers.index("pad")])
    shapes = {s.n: s for s in g.ground()}
    of = {fid: s for fid in order if floors[fid].kind == AUTHORED
          for s in [shapes[_shape_n(fid)]]}
    ours = {fid for fid, s in of.items() if s.n in g.added}
    down = {fid for fid, s in of.items() if fid not in ours and g.on_road(s)}
    rank = {fid: k for k, fid in enumerate(order)}
    routes = RouteWitness(airport)

    @functools.cache
    def flat(f: int) -> bool:
        # (an airport with no routes says nothing of where aircraft go; of a pack that
        # ships no ground the junction meets a building's front as it does without his
        # ground, owner RULINGS 2026-09-10l (10).  MEASURED KRDM 44.258902,-121.146209:
        # a hangar's yard, a route across its far end, 1.2 m under survey and hangar)
        if planar.faces[f].role in apron or planar.faces[f].role != JUNCTION_ROLE:
            return planar.faces[f].role in apron
        return not g.stated or bool(routes) and routes.read(_face_poly(planar, f))[0] == ""
    held: list[Row] = []
    on_ours: set[int] = set()
    for v in sorted(air - kept):
        vx = planar.vertices[v]
        fids = {r for f in vx.incident_faces
                if (r := planar.faces[f].ref.split("#")[0]) in rank}
        fid = min(fids, key=rank.get, default="")
        if fids and fids <= down:
            on_ours.add(v)
        if fid not in ours:
            continue
        fl = floors[fid]
        z = float(on_triangles(fl.faces, [vx.xy])[0]) - fl.cut_clearance(law_clearance)
        up = 0.0 if vx.dem_z is None else float(vx.dem_z) - z
        road = g.on_road(of[fid])
        takes = vx.dem_z is not None and (abs(up) < storey or up > 0 and not road) and all(
            flat(f) for f in vx.incident_faces if planar.faces[f].role in paved)
        if takes and v in met and v not in off and abs(up) < storey:
            continue                    # a contact of his, beside his object: pinned, below
        on_ours.add(v)
        if takes:
            s = of[fid]
            down_to = min(give, float(s.at([vx.xy])[0] - s.at([vx.xy], second=True)[0])
                          ) if s.z2 else 0.0
            held.append(Band(v, z - down_to, None if road else z,
                             Source(GEN, AUTHORED_CONTACT if g.stated else MODELS_CONTACT,
                                    (fid, fl.object_id))))
    return kept | off | on_ours, held


def _shape_n(fid: str) -> int:
    """The number of the shape of the pack's ground a floor's id names (one in
    parts has its part's number last)."""
    return int(fid[len(FLOOR_REF + AUTHORED_MARK):].split(".")[1])


def _snap_m(law: Law) -> float:
    """How far the map may place a vertex from where the file has it."""
    return float(law.tables.emit.identity.min_distinct_spacing_m) * math.sqrt(0.5)


def _over_a_road(planar: PlanarMap, law: Law) -> set[int]:
    """HIS LEVEL GROUND THAT ITS COMPLEX LIFTS OVER A BRIDGE (:attr:`Shape.n`): a road
    he drew on a bridge that moves with no complex runs into it, lower than it is
    moved to.  It lies on our ground as the bridge does (MEASURED KPHX
    33.436612,-111.983548: 1.4 m up with the terminals, 3.5 m over the end of the
    deck and ragged down onto it; owner 2026-12-24, only what is clearly apart from a
    complex follows its ground)."""
    g, of = (getattr(planar, a, None) for a in ("authored_ground", "authored_shift"))
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    alone = [s for s in g.limits() if s.structure not in g.moving()] if g is not None else []
    return {s.n for s in (g.of("pad") if alone else ()) if s.z and s.n not in g.added
            and (of or {}).get(s.structure, 0.0) > level and any(
                min(d.z2) < min(s.z) + of[s.structure] - level
                and d.polygon.intersection(s.polygon).area > NEAR_M * NEAR_M for d in alone)}


def _authored_pins(planar: PlanarMap, ids: list[int], zs, done: set[int],
                   src: Source, under: set[int]) -> list[Row]:
    """The pins of one face of a pack's authored ground at its moved heights
    ``zs``: every vertex of it, the pavement and roads it shares one with
    included -- inside the author's ground the author wins (owner 2026-12-20,
    RULINGS 2026-12-20b) -- but a runway's, which keeps its own law, and the
    airside pavement of :func:`_kept_airside` (``under``: what lies off his
    objects); one per vertex two faces share."""
    rows: list[Row] = []
    for v, z in zip(ids, zs.tolist(), strict=True):
        vx = planar.vertices[v]
        if v in done or v in under or z != z or any(
                planar.faces[f].role in _RUNWAY_ROLES for f in vx.incident_faces):
            continue
        done.add(v)
        rows.append(Pin(v, float(z), src))
    return rows


def _round_gaps(planar: PlanarMap, open_edges: list, wide: float) -> set[int]:
    """The vertices of the ``open_edges`` round a gap in the map with no place further
    than ``wide`` from the ground about it: no field, but the foot of the step between
    two grounds of ours."""
    import shapely
    ends = shapely.linestrings([[planar.vertices[v].xy for v in (e.a, e.b)] for e in open_edges])
    around = shapely.polygonize(ends)
    gaps = [q for q in shapely.get_parts(around) if q.buffer(-wide).is_empty]
    if not gaps:
        return set()
    # (a step off the edge's middle to the side no face is on)
    xy = shapely.get_coordinates(ends).reshape(-1, 2, 2)
    along = xy[:, 1] - xy[:, 0]
    side = np.array([1.0 if e.left_face is None else -1.0 for e in open_edges])
    off = np.c_[-along[:, 1], along[:, 0]] * (side * 1e-3 / hypot_array(*along.T))[:, None]
    at = shapely.STRtree(gaps).query(shapely.points(xy.mean(1) + off), predicate="within")[0]
    return {v for k in at.tolist() for v in (open_edges[k].a, open_edges[k].b)}


def _walled_over(planar: PlanarMap, law: Law, walls: set[int], done: set[int], under: set[int],
                 left: set[str]) -> list[Row]:
    """The pins of the vertices only the ``walls`` carry inside a pack's
    authored ground: a face no wider than the band along its higher neighbour
    has no floor left of it, and every vertex inside the author's ground is at
    the author's height (RULINGS 2026-12-20b) -- the lower where two faces meet,
    however near each lies to a vertex the walls of two floors share (MEASURED KPHX
    33.43496,-111.98760: a rim that went up and down 3.5 m from point to point).
    So is his own edge where a wall alone stands on either side of it; with no
    face of the map beyond, the edge of a floor still there (``left``, the floors
    with a face) is the wall's top at the field; round a gap the map leaves between two
    grounds it is its foot (:func:`_round_gaps`: MEASURED KPHX 33.434790,-111.994930, the
    edge of a road at the survey's 342.7 beside its floor at 338.9, a slab of ground 4 m
    wide in front of the wall).  The level is that of a floor whose wall it is, before one
    that is nearer (MEASURED KPHX 33.436040,-112.003520: a column 5.3 m up).
    MEASURED KPHX: three strips 0.6 m wide drawn 2.9-5.8 m over the file's."""
    g = getattr(planar, "authored_ground", None)
    if g is None or not walls:
        return []
    import shapely
    snap = _snap_m(law)
    ids = np.array(sorted(walls))
    at = shapely.points([planar.vertices[int(v)].xy for v in ids])
    # (his plan as kept: on the open pavement left to us none of his heights
    # hold -- MEASURED KMRY: an apron corner pinned 5 m down on a ramp strip)
    faces = [(s, g.own(s)) for s in g.ground() if s.z]
    whole = shapely.union_all([p for _s, p in faces])
    shapely.prepare(whole)
    ok = shapely.contains(whole, at) & (shapely.distance(whole.boundary, at) > snap)
    open_edges = [e for e in planar.edges.values() if e.left_face is None or e.right_face is None]
    open_side = {v for e in open_edges for v in (e.a, e.b)} - _round_gaps(
        planar, open_edges, float(law.tables.structures.building_pad.author_object_pad_m))
    edge = ~ok & shapely.dwithin(whole, at, snap) & np.array([all(
        planar.faces[f].role == "retaining_wall" for f in planar.vertices[int(v)].incident_faces)
        for v in ids])
    top = np.array([int(v) in open_side for v in ids]) & edge
    # (a vertex a way's face carries is the way's, never the wall's top: MEASURED KDFW,
    # roads climbing between two pads of his 4-6 m apart, their edges held at the upper)
    ways = set(road_family_roles(law))
    way = np.array([any(planar.faces[f].role in ways for f in planar.vertices[int(v)]
                        .incident_faces) for v in ids])
    ok, edge = ok & ~way, edge & ~way
    ids, at, top = ids[ok | edge], at[ok | edge], top[ok | edge]
    of = {int(v): {f.ref.split("#")[0] for i in planar.vertices[int(v)].incident_faces
                   for f in [planar.faces[i]] if f.role == "retaining_wall"} for v in ids}
    head = FLOOR_WALL_REF + AUTHORED_MARK
    own = {v: {_shape_n(FLOOR_REF + r[len(FLOOR_WALL_REF):]) for r in refs if r.startswith(head)}
           for v, refs in of.items()}
    best: dict[int, tuple[float, float, bool]] = {}
    tree = shapely.STRtree(at)
    for s, plan in faces:
        near = tree.query(plan, predicate="dwithin", distance=snap)
        if f"{FLOOR_REF}{AUTHORED_MARK}{s.structure}.{s.n}" in left:
            near = near[~top[near]]
        if len(near):
            zs = s.at(shapely.get_coordinates(at[near])) + stood(planar, 0.0, s.structure)
            far = np.round(shapely.distance(plan, at[near]), 1)
            for v, d, z in zip(ids[near].tolist(), far.tolist(), zs.tolist(), strict=True):
                q = (0.0 if len(of[v]) > 1 or s.n in own[v] else d, z,
                     s.n in g.added)
                best[v] = min(q, best.get(v, q))
    src = Source(GEN, AUTHORED_LEVEL, ("wall",))
    rows: list[Row] = []
    for ours in (False, True):
        at_v = [v for v, q in best.items() if q[2] == ours]
        rows += _authored_pins(planar, at_v, np.array([best[v][1] for v in at_v]), done,
                               _dc.replace(src, ruling=PAD_RULING) if ours else src, under)
    return rows


def _rim_pins(planar: PlanarMap, fl, wall_ref: str, rim: list[int], keep: set[str],
              law: Law, bands: _t.Mapping[str, tuple[float, float]]) -> list[Row]:
    """The rim vertices ``rim`` of floor ``fl`` pinned at its frame's top
    (module doc): the nearest ``rim_tops`` sample within one
    ``wall_sample_m``; a vertex a ``keep`` role shares, or another
    structure's void band (``retaining_wall`` of any ref but ``wall_ref``,
    the floor's own), is left to it, as is one on a held pad or its plateau
    whose ``bands`` the top lies outside of, and one no surface shares is
    left alone.  Airside pavement takes only a top at the frame's zero."""
    tops = getattr(fl, "rim_tops", ()) or ()
    if not tops or not rim:
        return []
    from scipy.spatial import cKDTree
    T = np.asarray(tops, float)
    tree = cKDTree(T[:, :2])
    ob = law.tables.structures.tunnel.object
    reach, level = float(ob.wall_sample_m), float(ob.shell_rim_ground_m)
    paved = () if getattr(fl, "rim_banks", False) else airside_paved_roles(law)
    src = Source(GEN, "RULINGS 2026-11-06d (5) (#1921 / #1936): the pavement and the ground "
                 "meet a trench object's frame at its top edge", (fl.id, fl.object_id))
    rows: list[Row] = []
    for v in rim:
        faces = [planar.faces[f] for f in planar.vertices[v].incident_faces]
        if any(f.role in keep or (f.role == "retaining_wall"
                                  and f.ref.split("#")[0] != wall_ref) for f in faces):
            continue
        if all(f.ref.split("#")[0] == wall_ref for f in faces):
            # the band's own vertex alone (the patch ends there): no surface
            # meets the object at it, and the mesh draws the ground beyond
            # (MEASURED legll1E1: 35 such rim nodes pinned at the top drew
            # 1-4.3 m under it, the drawn gate's patch->drawn rows)
            continue
        d, k = tree.query(planar.vertices[v].xy)
        if T[k, 2] < -level and any(f.role in paved for f in faces):
            continue
        z = float(fl.zero_z + T[k, 2])
        pads = {plateau_block_of(f.ref) or f.ref for f in faces} & bands.keys()
        if d <= reach and all(bands[p][0] <= z <= bands[p][1] for p in pads):
            rows.append(Pin(v, z, src))
    return rows


def _held_bands(planar: PlanarMap, law: Law) -> dict[str, tuple[float, float]]:
    """``{held pad ref: its level_band}`` of the pads their airside frontage
    holds (module doc); a pad with no predicted datum has none."""
    held = planar.registries.held
    return {ref: band for ref in datum_vertices(planar, law)
            if (band := held[ref].get("level_band")) is not None}

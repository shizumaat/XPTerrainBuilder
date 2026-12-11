"""THE GROUNDSIDE ROAD NETWORK, TRACED FROM ITS WITNESSED KERBS AND SOLVED
FIRST (spec ``docs/specs/groundside-network-spec-v2-20261210.md`` §2.1 N0,
§2.2; v1 ``groundside-free-spec-20261210.md`` §2A G0-G1, §11.1; owner
RULINGS 2026-12-10c) -- the HECA prototype.

PURE GEOMETRY ON KNOWN CONSTANTS, ONE derivation site: the BASE map (the
build's solve without its gap pieces, ``pipeline/late_stage``), its solved
levels, the gap pieces' polygons and the mapped roads -> the NETWORK and its
PROFILE, one level per route node, which the last stages take as CONSTANTS
(``pipeline/ground_network_stage``).  Nothing here is a row.

N0 THE TRACE.  The route graph is the mapped vehicle roads of the ribbon
classes (tunnels out; bridges IN as DECK nodes) sampled at :data:`STEP_M`.
Each node has a HOST (the smallest base face covering it, else the gap
piece it stands in) and ONE CLASS, the first row of :data:`CLASSES` that
matches (spec §2.1's table, one site: :func:`node_classes`).  A KERB is a
WITNESS, never a distance alone (:func:`kerb_witness`).  A SEED is a kerb
off its floor by more than a storey.  The network is walked from the seeds
through the FREE classes: a pin ends the walk (a BANK pin is passed
through: the road beyond a collar belongs to the kerb behind it); a base
ribbon is walked no further than ``max seed stand-off / design grade`` and
the first ribbon node past it is an EXIT pin at its base level; a gap piece
the walk enters is ENTERED, every road node in it network.

THE INVARIANT: a pin's level is the surface it stands on READ ON THAT
SURFACE (the caller's ``surface`` reader: the barycentric read of
``constraints/face_index``), the landing's for a kerb, the DEM at the
boundary -- so a step on a network road stands only at a listed conflict.

N1 THE PROFILE: ``airport/ground_profile.solve_profile`` (clamp, ladder,
conflicts, rounding).  No seed: nothing is traced and the last stages are
the control's by construction."""

from __future__ import annotations

import collections
import dataclasses as _dc
import heapq
import math
import typing as _t

import numpy as np
import shapely
from scipy.spatial import cKDTree

from ..law import Law
from ..law.tables import pavement_fallback_cap, road_terrain_cap, storey_m
from ..model.planar import face_cycles, face_vertex_set, is_osm_ribbon_ref
from .deck_signature import is_bridge_way, is_tunnel_way
from .ground_profile import Profile, solve_profile

__all__ = ["GroundNetwork", "trace", "kerb_witness", "is_airside", "face_polygon",
           "landing_keys", "STEP_M", "REACH_M", "CLASSES", "FREE", "CORRIDOR", "RIBBON",
           "BANK", "PLATE"]

#: route sample spacing (m)
STEP_M = 5.0
#: a kerb's witness reach (a typical ribbon half-width; spec §11.1 (1))
REACH_M = 3.5
#: the route graph reads the ways this far about the pieces' box
_BOX_M = 300.0

#: THE NODE CLASSES (spec v2 §2.1), in the order the first matching row
#: wins.  A DECK node is read before its host (a bridge is aloft over the
#: face it crosses) unless that host is rigid or a structure.
RIGID, AIRSIDE, STRUCTURE, KERB, BOUNDARY = "rigid", "airside", "structure", "kerb", "boundary"
CORRIDOR, RIBBON, BANK, DECK, CARRIED = "corridor", "ribbon", "bank", "deck", "carried"
#: a ribbon node past the walk's reach: a pin at its base level
EXIT = "exit"
#: a node on a group PLATE (``constraints/group_plate``, RULINGS
#: 2026-12-11a): a pin at the plate's solved level, rigid as a pad
PLATE = "plate"
CLASSES = (RIGID, DECK, AIRSIDE, STRUCTURE, KERB, PLATE, BOUNDARY, CORRIDOR, RIBBON, BANK,
           CARRIED)
#: the classes the walk passes through and the profile owns (a BANK too
#: once its generated ground yields, spec v2 §2.5)
FREE = frozenset((CORRIDOR, RIBBON, DECK))
#: the pin rank of spec v2 §2.2 (4): the JUNIOR (higher) pin of a conflict
#: is cut out
_RANK = {AIRSIDE: 0, STRUCTURE: 1, RIGID: 2, PLATE: 2, KERB: 3, EXIT: 4, BOUNDARY: 5,
         CARRIED: 6,
         BANK: 6}
#: generated ground of a held block (spec v2 §2.1 BANK)
_BANK_MARKS = ("#collar", "#sheet", "#strip")


def is_airside(f) -> bool:
    """A stage-1 face: airside side, not a pad (every pad carries the
    airside side in the precedence table) nor a wall piece."""
    return f.side == "airside" and f.role not in ("building", "retaining_wall")


def _base_ref(ref: str) -> str:
    r = ref.split(":", 1)[1] if ref.startswith("runout:") else ref
    return r.split("/")[0].split("#")[0]


def face_polygon(pm, f):
    """The face's polygon, its rings read through ``face_cycles`` (a ring is
    a cycle of EDGE ids)."""
    V = pm.vertices

    def pts(r):
        return [V[v].xy for v in r if v in V]
    ring, *holes = face_cycles(pm, f)
    sh = pts(ring)
    if len(sh) < 3:
        return None
    p = shapely.make_valid(shapely.Polygon(sh, [h for h in (pts(h) for h in holes)
                                                if len(h) >= 3]))
    return None if p.is_empty or p.area < 1e-3 else p


def _rigid_faces(pm) -> dict[int, str]:
    """``{face id: "held_block" | "held_landing"}``: the held registry's
    blocks and landings (spec §11 set C; collars, run-outs, strips and
    sheets are not rigid levels a road is held to)."""
    held = set((getattr(pm.registries, "held", None) or {}).keys())
    out: dict[int, str] = {}
    if not held:
        return out
    for fid, f in pm.faces.items():
        r = str(f.ref)
        if f.role != "building" or r.endswith(("#collar", "#sheet", "#strip")) \
                or r.startswith("runout:") or _base_ref(r) not in held:
            continue
        out[fid] = "held_landing" if "/landing" in r else "held_block"
    return out


def _rungs(law: Law) -> tuple[float, float, float]:
    """THE GRADE LADDER (spec §2.3, owner Q2): the design grade, the road
    cap, the steep-ground cap."""
    return (float(law.tables.emit.road_contact.ramp_grade), pavement_fallback_cap(law),
            road_terrain_cap(law))


def landing_keys(pm, rig) -> dict[int, int]:
    """``{landing face: representative face}``: one kerb per landing ref."""
    by_ref = collections.defaultdict(list)
    for f, k in rig.items():
        if k == "held_landing":
            by_ref[str(pm.faces[f].ref)].append(f)
    out = {}
    for fs in by_ref.values():
        rep = max(fs, key=lambda f: len(pm.faces[f].ring))
        out.update({f: rep for f in fs})
    return out


def _near(polys_of: dict, pts: np.ndarray, reach_m: float) -> np.ndarray:
    """Per point the key of ``polys_of`` within ``reach_m``, else -1."""
    out = np.full(len(pts), -1)
    if not polys_of or not len(pts):
        return out
    keys = np.array(list(polys_of.keys()))
    (qi, si), _d = shapely.STRtree(list(polys_of.values())).query_nearest(
        shapely.points(pts), max_distance=reach_m, return_distance=True, all_matches=False)
    out[qi] = keys[si]
    return out


def kerb_witness(pm, nxy, ends, ways, rig, poly_of, reach_m: float,
                 witnesses=("landing", "end")) -> tuple[np.ndarray, np.ndarray]:
    """THE KERB IS A WITNESS, NOT A DISTANCE (spec §11.1 (1)): ``(face,
    witness)`` per node, ``-1`` / ``""`` where none -- ``landing``: within
    ``reach_m`` of a held LANDING's edge (the landing's representative
    face), ``on_landing`` deeper inside it (a rigid contact, not a kerb);
    ``end``: the end run of a mapped road that ENDS within ``reach_m`` of a
    rigid pad.  (A door line names no node: refuted in R1.)"""
    n = len(nxy)
    face, wit = np.full(n, -1), np.full(n, "", dtype=object)
    land = landing_keys(pm, rig)
    if "landing" in witnesses:
        lp = {f: poly_of[f] for f in land if f in poly_of}
        inner = _near({f: p.buffer(-reach_m) for f, p in lp.items()
                       if not p.buffer(-reach_m).is_empty}, nxy, 1e-6)
        hit = _near({f: p.boundary for f, p in lp.items()}, nxy, reach_m)
        for m, w in ((inner >= 0, "on_landing"), ((hit >= 0) & (inner < 0), "landing")):
            src = np.where(inner >= 0, inner, hit)
            face[m] = [land[int(f)] for f in src[m]]
            wit[m] = w
    pads = {f: poly_of[f] for f in rig if f in poly_of and f not in land}
    if "end" in witnesses and pads:
        ei = np.array([e for e, _w in ends])
        hit = _near(pads, nxy[ei], reach_m)
        for (e, wid), f in zip(ends, hit, strict=False):
            if f < 0 or face[e] >= 0:
                continue
            run = ways[wid] if ways[wid][0] == e else ways[wid][::-1]
            p = poly_of[int(f)]
            for v in run:
                if face[v] >= 0 or p.distance(shapely.Point(nxy[v])) > reach_m:
                    break
                face[v], wit[v] = f, "end"
    return face, wit


@_dc.dataclass(frozen=True)
class _Routes:
    """The route graph: node positions, undirected edges ``(a, b, m)``,
    DECK nodes, each way's ``(end node, way)`` pairs and node runs, and per
    node the way that first placed it."""

    xy: np.ndarray
    edges: list
    deck: np.ndarray
    ends: list
    ways: dict
    way_of: np.ndarray


def _routes(osm_ways, highways: frozenset, box=None) -> _Routes:
    """The route graph of the ``highways`` ways meeting ``box`` (x0, y0,
    x1, y1; ``None``: every way)."""
    key_of: dict = {}
    nxy: list = []
    way_of: list = []
    edges, deck, ends, ways = [], set(), [], {}

    def node(p, wid):
        k = (round(p[0], 2), round(p[1], 2))
        if k not in key_of:
            key_of[k] = len(nxy)
            nxy.append(p)
            way_of.append(wid)
        return key_of[k]
    for w in osm_ways or ():
        tags = getattr(w, "tags", None) or {}
        if tags.get("highway") not in highways or len(w.points) < 2 or is_tunnel_way(tags):
            continue
        q = np.asarray(w.points, float)
        if box is not None and (q[:, 0].max() < box[0] or q[:, 0].min() > box[2]
                                or q[:, 1].max() < box[1] or q[:, 1].min() > box[3]):
            continue
        prev = node(tuple(q[0]), w.id)
        run = [prev]
        for a, b in zip(q[:-1], q[1:], strict=False):
            n = max(1, int(math.ceil(np.linalg.norm(b - a) / STEP_M)))
            for t in range(1, n + 1):
                c = node(tuple(a + (b - a) * t / n), w.id)
                if c != prev:
                    edges.append((prev, c, float(np.linalg.norm(np.asarray(nxy[c])
                                                                - np.asarray(nxy[prev])))))
                    run.append(c)
                prev = c
        if is_bridge_way(tags):
            deck.update(run)
        ends += [(run[0], w.id), (run[-1], w.id)]
        ways[w.id] = run
    dk = np.zeros(len(nxy), bool)
    dk[list(deck)] = True
    return _Routes(np.asarray(nxy, float).reshape(-1, 2), edges, dk, ends, ways,
                   np.asarray(way_of))


def _floor(pm, pts: np.ndarray, bounds) -> np.ndarray:
    """The DEM at ``pts``: the base map's vertex DEM, linearly interpolated
    over the vertices about ``bounds``."""
    from scipy.interpolate import LinearNDInterpolator
    V = pm.vertices
    x0, y0, x1, y1 = bounds
    pad = 400.0
    ids = [i for i, v in V.items() if v.dem_z is not None
           and x0 - pad <= v.xy[0] <= x1 + pad and y0 - pad <= v.xy[1] <= y1 + pad]
    if len(ids) < 3:
        return np.full(len(pts), np.nan)
    xy = np.array([V[i].xy for i in ids], float)
    dz = np.array([float(V[i].dem_z) for i in ids], float)
    out = LinearNDInterpolator(xy, dz)(pts)
    miss = ~np.isfinite(out)
    if miss.any():
        _d, k = cKDTree(xy).query(pts[miss])
        out[miss] = dz[k]
    return out


def _hosts(pm, pts: np.ndarray) -> tuple[np.ndarray, dict]:
    """Per point the smallest base face covering it (-1 where none), and
    ``{face id: polygon}``."""
    poly_of = {}
    for fid, f in pm.faces.items():
        p = face_polygon(pm, f)
        if p is not None:
            poly_of[fid] = p
    fids = np.array(list(poly_of.keys()))
    polys = list(poly_of.values())
    host, harea = np.full(len(pts), -1), np.full(len(pts), np.inf)
    pi, ti = shapely.STRtree(polys).query(shapely.points(pts), predicate="intersects")
    for a, t in zip(pi, ti, strict=False):
        if polys[t].area < harea[a]:
            host[a], harea[a] = fids[t], polys[t].area
    return host, poly_of


def _bank_faces(pm) -> frozenset[int]:
    """The GENERATED GROUND of the held blocks: their collars, sheets,
    strips and run-outs (spec v2 §2.1 BANK)."""
    held = set((getattr(pm.registries, "held", None) or {}).keys())
    return frozenset(fid for fid, f in pm.faces.items()
                     if (str(f.ref).startswith("runout:") or str(f.ref).endswith(_BANK_MARKS))
                     and _base_ref(str(f.ref)) in held)


def node_classes(pm, host: np.ndarray, in_piece: np.ndarray, deck: np.ndarray,
                 kerb: np.ndarray, wit: np.ndarray, rig, structure_roles,
                 on_plate: "np.ndarray | None" = None) -> np.ndarray:
    """THE CLASS OF EVERY ROUTE NODE (spec v2 §2.1): the first row of
    :data:`CLASSES` that matches its host, one table, one site.
    ``on_plate``: per node, does it stand on a group plate (RULINGS
    2026-12-11a)."""
    n = len(host)
    plate = np.zeros(n, bool) if on_plate is None else np.asarray(on_plate, bool)
    banks = _bank_faces(pm)
    out = np.full(n, CARRIED, dtype=object)
    for i in range(n):
        h = int(host[i])
        f = pm.faces[h] if h >= 0 else None
        structure = f is not None and f.role in structure_roles
        if h in rig:
            c = RIGID
        elif deck[i]:
            c = STRUCTURE if structure else DECK
        elif f is not None and is_airside(f):
            c = AIRSIDE
        elif structure:
            c = STRUCTURE
        elif kerb[i] >= 0 and wit[i] != "on_landing":
            c = KERB
        elif plate[i]:
            c = PLATE
        elif h < 0:
            c = CORRIDOR if in_piece[i] >= 0 else BOUNDARY
        elif f.role == "service_road" and is_osm_ribbon_ref(f.ref):
            c = RIBBON
        elif h in banks:
            c = BANK
        else:
            c = CARRIED
        out[i] = c
    return out


@_dc.dataclass(frozen=True)
class _Walk:
    """The walk's result: the network's nodes, the pins it met (``{node:
    class}``), each node's walked distance and the entered pieces."""

    net: np.ndarray
    pins: dict
    dist: np.ndarray
    entered: frozenset


def _walk(R: _Routes, cls: np.ndarray, seeds: np.ndarray, piece: np.ndarray,
          reach_m: float, free: frozenset) -> _Walk:
    """THE WALK (spec v2 §2.1): from the seeds through ``free`` nodes; a
    pin ends it (a BANK pin is passed through); a RIBBON node walks no
    further than ``reach_m`` (past it: an EXIT pin); the first node of a
    gap piece ENTERS it (every road node in it starts a walk there)."""
    n = len(cls)
    adj = collections.defaultdict(list)
    for a, b, w in R.edges:
        adj[a].append((b, w))
        adj[b].append((a, w))
    by_piece = collections.defaultdict(list)
    for v in np.nonzero(piece >= 0)[0]:
        by_piece[int(piece[v])].append(int(v))
    dist = np.full(n, np.inf)
    pins: dict[int, str] = {int(s): KERB for s in seeds}
    heap = [(0.0, int(s)) for s in seeds]
    dist[seeds] = 0.0
    entered: set[int] = set()
    pass_through = free | {BANK}
    while heap:
        d, u = heapq.heappop(heap)
        if d > dist[u] or (u in pins and pins[u] != KERB and cls[u] != BANK):
            continue
        if cls[u] == RIBBON and d > reach_m:
            continue
        if cls[u] == CORRIDOR and int(piece[u]) not in entered:
            entered.add(int(piece[u]))
            for x in by_piece[int(piece[u])]:
                if d < dist[x]:
                    dist[x] = d
                    heapq.heappush(heap, (d, x))
        for v, w in adj[u]:
            c = cls[v]
            if c not in pass_through:
                if not (c == KERB and v in pins):
                    pins.setdefault(v, c)
                continue
            if c == BANK and BANK not in free:
                pins.setdefault(v, BANK)
            if d + w < dist[v]:
                dist[v] = d + w
                heapq.heappush(heap, (d + w, v))
    net = np.isin(cls, list(free)) & np.isfinite(dist)
    ribbon_far = (cls == RIBBON) & (dist > reach_m)
    for v in np.nonzero(net & ribbon_far)[0]:
        pins[int(v)] = EXIT
    net &= ~ribbon_far
    return _Walk(net, pins, dist, frozenset(entered))


@_dc.dataclass(frozen=True)
class GroundNetwork:
    """The traced network and its profile (module docstring).  ``xy``
    every route node, ``cls`` its class, ``net`` the network's nodes, ``z``
    the profile (the pin's level on a pin, nan off both), ``pins`` ``{node:
    pin class}``, ``ways`` ``{way: node run}``, ``limit`` each edge's grade
    limit, ``conflicts`` the declared steps."""

    xy: np.ndarray
    cls: np.ndarray
    net: np.ndarray
    z: np.ndarray
    pins: dict
    ways: dict
    edges: tuple
    limit: np.ndarray
    conflicts: tuple
    report: dict

    def level_at(self, way: int, pts) -> np.ndarray:
        """THE PROFILE AT THE PROJECTION OF EACH POINT ON THAT WAY'S OWN
        POLYLINE (spec v2 §2.2), linear between its nodes; nan where the
        way is not traced there (a segment with an end off the profile)."""
        pts = np.asarray(pts, float).reshape(-1, 2)
        run = self.ways.get(int(way)) or ()
        out = np.full(len(pts), np.nan)
        if len(run) < 2 or not len(pts):
            return out
        P, Z = self.xy[list(run)], self.z[list(run)]
        A, AB = P[:-1], P[1:] - P[:-1]
        L2 = np.maximum((AB ** 2).sum(1), 1e-12)
        t = np.clip((((pts[:, None, :] - A[None]) * AB[None]).sum(2)) / L2, 0.0, 1.0)
        d = np.linalg.norm(pts[:, None, :] - (A[None] + t[..., None] * AB[None]), axis=2)
        k = d.argmin(1)
        tk = t[np.arange(len(pts)), k]
        return Z[k] * (1.0 - tk) + Z[k + 1] * tk

    def corridor_lines(self) -> dict[int, list]:
        """``{way id: [segments]}``: each way's consecutive node pairs both
        of which are CORRIDOR nodes of the network (the road the last stage
        mints in a piece)."""
        own = self.net & (self.cls == CORRIDOR)
        out: dict[int, list] = {}
        for wid, run in self.ways.items():
            segs = [(tuple(self.xy[a]), tuple(self.xy[b]))
                    for a, b in zip(run[:-1], run[1:], strict=True) if own[a] and own[b]]
            if segs:
                out[int(wid)] = segs
        return out


def _pieces_of(pts: np.ndarray, host: np.ndarray, pieces, standoff_m: float) -> np.ndarray:
    """Per node the gap piece (index) it stands in or within ``standoff_m``
    of, where no base face covers it; -1 elsewhere."""
    out = np.full(len(pts), -1)
    if not pieces:
        return out
    near = [p.buffer(max(standoff_m, 0.0) + 1e-6) for p in pieces]
    free = np.nonzero(host < 0)[0]
    if len(free):
        pi, ti = shapely.STRtree(near).query(shapely.points(pts[free]), predicate="intersects")
        out[free[pi]] = ti
    return out


def trace(pm_base, z_base, pieces: _t.Sequence, osm_ways, highways: _t.Iterable[str],
          law: Law, *, surface: _t.Callable[[np.ndarray], np.ndarray],
          rigid_level: _t.Callable[[np.ndarray], np.ndarray],
          structure_roles: frozenset = frozenset(), dem=None, reach_m: float = REACH_M,
          standoff_m: float = 0.0, bank_free: bool = False,
          plates: _t.Sequence = ()) -> GroundNetwork | None:
    """N0 + N1 (module docstring) on the base map ``pm_base`` / ``z_base``,
    the gap ``pieces`` (polygons) and the mapped ``osm_ways`` of the ribbon
    ``highways``.  ``surface(pts)``: the base's solved surface at each point
    (nan off every face); ``rigid_level(pts)``: the nearest rigid face's
    surface within the kerb reach; ``structure_roles``: the STRUCTURE
    class's roles; ``dem``: the airport's DEM (``z(x, y)``; ``None``: the
    vertices' DEM interpolated); ``bank_free``: a BANK node is free (spec
    v2 §2.5, step S3); ``plates``: ``[(polygon, solved level)]`` of the group
    plates (``constraints/group_plate.plate_levels``): a node on one is a
    PLATE pin at its level.  ``None``: no rigid block, no piece, or no seed."""
    rig = _rigid_faces(pm_base)
    pieces = [p for p in pieces if p is not None and not p.is_empty]
    if not rig or not pieces:
        return None
    pu = shapely.union_all(pieces)
    x0, y0, x1, y1 = pu.bounds
    R = _routes(osm_ways, frozenset(highways),
                (x0 - _BOX_M, y0 - _BOX_M, x1 + _BOX_M, y1 + _BOX_M))
    n = len(R.xy)
    if n == 0:
        return None
    host, poly_of = _hosts(pm_base, R.xy)
    piece = _pieces_of(R.xy, host, pieces, standoff_m)
    kerb, wit = kerb_witness(pm_base, R.xy, R.ends, R.ways, rig, poly_of, reach_m)
    plate_z = _plate_z(R.xy, plates)
    cls = node_classes(pm_base, host, piece, R.deck, kerb, wit, rig, structure_roles,
                       np.isfinite(plate_z))
    dem_z = _dem(dem, pm_base, R.xy, pu.bounds)
    surf = np.asarray(surface(R.xy), float)
    kz = np.full(n, np.nan)
    is_kerb = cls == KERB
    if is_kerb.any():
        kz[is_kerb] = np.asarray(rigid_level(R.xy[is_kerb]), float)
        _kerb_fallback(pm_base, z_base, rig, kerb, kz, R.xy, is_kerb & ~np.isfinite(kz))
    on_ribbon = np.array([h >= 0 and is_osm_ribbon_ref(pm_base.faces[int(h)].ref)
                          and pm_base.faces[int(h)].role == "service_road" for h in host])
    ground = np.where(on_ribbon & np.isfinite(surf), surf, dem_z)
    storey = storey_m(law)
    stand = np.abs(kz - ground)
    seed = is_kerb & np.isfinite(stand) & (stand > storey)
    rep: dict = {"route_nodes": n, "kerb_nodes": int(is_kerb.sum()),
                 "seed_nodes": int(seed.sum()), "rigid_faces": len(rig), "storey_m": storey}
    if not seed.any():
        return None
    rungs = _rungs(law)
    reach = float(np.max(stand[seed])) / rungs[0]
    free = FREE | ({BANK} if bank_free else frozenset())
    W = _walk(R, cls, np.nonzero(seed)[0], piece, reach, free)
    level = {RIGID: surf, AIRSIDE: surf, STRUCTURE: surf, CARRIED: surf, BANK: surf,
             EXIT: surf, KERB: kz, BOUNDARY: dem_z, PLATE: plate_z}
    pins = {v: float(level[c][v]) for v, c in W.pins.items() if np.isfinite(level[c][v])}
    floor = np.full(n, np.nan)
    floor[cls == CORRIDOR] = dem_z[cls == CORRIDOR]
    rib = cls == RIBBON
    floor[rib] = surf[rib]
    half = float(law.tables.emit.road_profile.station_m)
    prof = solve_profile(n, R.edges, W.net, pins, floor, rungs, pavement_fallback_cap(law),
                         {v: _RANK.get(W.pins[v], 9) for v in pins}, half)
    conflicts = tuple({**c, "cls": W.pins[c["pin"]], "xy": tuple(map(float, R.xy[c["pin"]]))}
                      for c in prof.conflicts)
    rep.update(_report(R, cls, W, seed, host, pm_base, prof, pins, dem_z, reach))
    return GroundNetwork(R.xy, cls, W.net, prof.z, {v: W.pins[v] for v in pins},
                         {int(k): tuple(v) for k, v in R.ways.items()}, tuple(R.edges),
                         prof.limit, conflicts, rep)


def _plate_z(pts: np.ndarray, plates: _t.Sequence) -> np.ndarray:
    """Per point the level of the group plate it stands on (nan off every
    plate; the first plate where two overlap)."""
    out = np.full(len(pts), np.nan)
    if not plates or not len(pts):
        return out
    polys = [p for p, _z in plates]
    pi, ti = shapely.STRtree(polys).query(shapely.points(pts), predicate="intersects")
    for a, t in sorted(zip(pi, ti, strict=True), key=lambda at: (at[0], -at[1])):
        out[a] = float(plates[t][1])
    return out


def _kerb_fallback(pm, z, rig, kerb, kz, xy, miss) -> None:
    """A kerb the surface read misses (its landing outside the reader's
    view) takes its witness landing's level at the landing's nearest ring
    vertex (a held landing is flat: spec v1 §11.1)."""
    members = collections.defaultdict(list)
    for f, rep_f in landing_keys(pm, rig).items():
        members[rep_f].append(f)
    for i in np.nonzero(miss)[0]:
        faces = members.get(int(kerb[i]), [int(kerb[i])])
        ring = [v for f in faces for v in face_vertex_set(pm, pm.faces[f]) if v < len(z)]
        if ring:
            d = [math.dist(pm.vertices[v].xy, xy[i]) for v in ring]
            kz[i] = float(z[ring[int(np.argmin(d))]])


def _dem(dem, pm, pts: np.ndarray, bounds) -> np.ndarray:
    """The DEM at ``pts`` (the airport's, else the vertices' interpolated)."""
    if dem is None:
        return _floor(pm, pts, bounds)
    out = np.array([float(dem.z(float(x), float(y))) for x, y in pts])
    miss = ~np.isfinite(out)
    if miss.any():
        out[miss] = _floor(pm, pts[miss], bounds)
    return out


def _report(R, cls, W, seed, host, pm, prof: Profile, pins, dem_z, reach) -> dict:
    """The trace's published numbers (spec v2 §2.1 Report)."""
    net = W.net
    seed_host = collections.Counter(
        "none" if host[v] < 0 else
        ("collar" if str(pm.faces[int(host[v])].ref).endswith("#collar") else
         str(pm.faces[int(host[v])].role)) for v in np.nonzero(seed)[0])
    lift = np.abs(prof.z - dem_z)
    return {"reach_m": round(reach, 1),
            "network_m": {c: round(float(((cls == c) & net).sum() * STEP_M))
                          for c in sorted(FREE | {BANK})},
            "walked_m": {c: round(float(((cls == c) & np.isfinite(W.dist)).sum() * STEP_M))
                         for c in CLASSES},
            "seeds_by_host": dict(seed_host), "entered_pieces": len(W.entered),
            "pins_by_class": dict(collections.Counter(W.pins[v] for v in pins)),
            "pins_unread": len(W.pins) - len(pins),
            "lift_max_m": round(float(np.nanmax(lift[net])), 2) if net.any() else 0.0,
            "profile": prof.report}

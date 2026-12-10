"""THE GROUNDSIDE ROAD NETWORK, TRACED FROM ITS WITNESSED KERBS (spec
``docs/specs/groundside-free-spec-20261210.md`` §2A G0-G1, §11.1; owner
RULINGS 2026-12-10c) -- the HECA prototype (lane lgfr2).

PURE GEOMETRY ON KNOWN CONSTANTS, ONE derivation site: the BASE map (the
build's solve without its gap pieces, ``pipeline/late_stage``), its solved
levels, the gap pieces' polygons and the mapped roads -> the NETWORK: every
route node of a mapped road the last stage owns (inside a gap piece or on a
ribbon welded to one) that a witnessed KERB reaches, with its design target.

G0 THE TRACE.  The route graph is the mapped vehicle roads of the ribbon
classes (tunnels out; bridges IN as DECK nodes: walked, aloft, never the
floor) sampled at :data:`STEP_M`.  A KERB is a WITNESS, never a distance
alone (spec §11.1 (1), :func:`kerb_witness`): a node within :data:`REACH_M`
of a held block's LANDING edge (one kerb per landing ref), or the end run of
a mapped road that ENDS at a rigid pad.  The RIGID set is the held registry
(``registries.held``: each block and its landings; never its collars,
run-outs, strips or sheets -- spec §11 set C).  A node is FREE where the
last stage owns its level: inside a gap piece (or its stand-off) or on a
mapped-road ribbon welded to one.  Every other node is a PIN at the level
the base gave its face (a rigid face, a standing road, lot or pad, airside)
or, off every face and piece, at the DEM: the patch edge and its holes are
BOUNDARY.  A SEED is a kerb off its floor by more than one storey
(``law.tables.storey_m``); THE ZONE (spec §2.0, §2.1 Z1) is every free node
within ``|dz| / design grade`` of a seeded block: every mapped road there is
the network's, whatever run it lies on, so a knife of the piece never
crosses one.  No seed, no zone: an airport whose kerbs sit on their ground
traces nothing and the last stage is the control's by construction.  A
zone road leaving the zone is pinned at its own floor there (the zone exit,
spec §2.2 (4)).

G1 THE TARGET (§37 (6) read on the traced zone, spec §2.3): from every pin
along walked route distance ``s``,
``target = clip(floor, max_p(z_p - b_p), min_p(z_p + b_p))``, ``b_p`` the
distance weighted by each edge's grade -- the floor (the DEM in a piece, the
base level on a ribbon) wherever the pins allow it, a ramp where they do
not.  The grade is the LADDER (design grade, road cap, steep-ground cap:
5 -> 10 -> 20 %) EDGE BY EDGE (:func:`_ladder`): only the stretch between
the pins that need it steepens, and the target stays continuous; a node no
rung opens is a listed RIGID CONFLICT and takes the middle of its window.  The last solve carries the target at
the law weight with the road's own bending and caps
(``constraints/ground_network_rows``).

Not here (spec §2A, deferred by the prototype): the pins are every standing
face beside a run, not only rigid ones (the base's lots and free pads are
constants of the last stage; G2 pulls none of them), and G3's wall order."""
from __future__ import annotations

import collections
import dataclasses as _dc
import math
import typing as _t

import numpy as np
import shapely
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

from ..law import Law
from ..law.tables import pavement_fallback_cap, road_terrain_cap, storey_m
from ..model.planar import face_cycles, face_vertex_set, is_osm_ribbon_ref
from .deck_signature import is_bridge_way, is_tunnel_way

__all__ = ["GroundNetwork", "trace", "rigid_faces", "kerb_witness", "is_airside",
           "face_polygon", "ladder", "landing_keys", "STEP_M", "REACH_M"]

#: route sample spacing (m)
STEP_M = 5.0
#: a kerb's witness reach (a typical ribbon half-width; spec §11.1 (1))
REACH_M = 3.5
#: a mapped-road ribbon this near a piece is welded to it (``late_stage``)
_WELD_M = 0.3
#: the route graph reads the ways this far about the pieces' box
_BOX_M = 300.0
#: rounds of one ladder rung's spread before the next rung
_LADDER_ITER = 40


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


def rigid_faces(pm) -> dict[int, str]:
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


def ladder(law: Law) -> tuple[float, float, float]:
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


@_dc.dataclass(frozen=True)
class GroundNetwork:
    """The traced network (module docstring).  ``xy`` every route node,
    ``target`` its G1 target (nan off the network), ``corridor`` the network
    nodes whose road the last stage MINTS (in a piece, not a deck),
    ``way_of`` the way that placed each node, ``grade`` the ladder rung of
    each node's run (0 off the network), ``conflict`` the nodes no rung
    met, ``edges`` the route edges."""

    xy: np.ndarray
    target: np.ndarray
    corridor: np.ndarray
    way_of: np.ndarray
    grade: np.ndarray
    conflict: np.ndarray
    edges: tuple
    report: dict

    def nearest(self, pts, reach_m: float) -> tuple[np.ndarray, np.ndarray]:
        """Per point ``(node, target)`` of the nearest ROUTE node within
        ``reach_m``; ``-1`` / nan where none, or where that node is off the
        network (a vertex nearer another road keeps its own)."""
        pts = np.asarray(pts, float).reshape(-1, 2)
        d, k = cKDTree(self.xy).query(pts, distance_upper_bound=reach_m)
        ok = np.isfinite(d)
        node = np.where(ok, k, -1)
        t = np.full(len(pts), np.nan)
        t[ok] = self.target[k[ok]]
        node[ok & ~np.isfinite(t)] = -1
        return node, t

    def corridor_lines(self) -> dict[int, list]:
        """``{way id: [segments]}``: the route edges both of whose nodes
        the last stage mints, by the way that placed the far node."""
        out: dict[int, list] = collections.defaultdict(list)
        for a, b, _w in self.edges:
            if self.corridor[a] and self.corridor[b]:
                out[int(self.way_of[b])].append((tuple(self.xy[a]), tuple(self.xy[b])))
        return dict(out)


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


def _face_level(pm, z_base, faces: _t.Iterable[int], pts: np.ndarray) -> np.ndarray:
    """The level of ``faces`` at ``pts``: their nearest ring vertex."""
    ring = [v for f in faces for v in face_vertex_set(pm, pm.faces[int(f)])
            if v < len(z_base)]
    if not ring or not len(pts):
        return np.full(len(pts), np.nan)
    rxy = np.array([pm.vertices[v].xy for v in ring], float)
    _d, k = cKDTree(rxy).query(pts)
    return np.asarray([float(z_base[ring[i]]) for i in k])


def _levels(pm, z_base, faces: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """Per point the base level of its face ``faces[i]`` (nan where -1)."""
    out = np.full(len(pts), np.nan)
    for fid in np.unique(faces[faces >= 0]):
        m = faces == fid
        out[m] = _face_level(pm, z_base, [int(fid)], pts[m])
    return out


def _envelope(n: int, edges, net: np.ndarray, pins: dict, g: np.ndarray
              ) -> tuple[np.ndarray, np.ndarray]:
    """``(lower, upper)`` = ``(max_p z_p - b(p), min_p z_p + b(p))`` over the
    nodes ``net``, ``b`` the walked route distance from pin ``p`` weighted by
    each edge's grade ``g`` (``{node: level}`` pins; through ``net`` only:
    a pin is a terminal)."""
    rows, cols, ws = [], [], []
    for (a, b, w), ge in zip(edges, g, strict=False):
        for u, v in ((a, b), (b, a)):
            if net[v] and (net[u] or u in pins):
                rows.append(u)
                cols.append(v)
                ws.append(ge * w + 1e-9)
    zs = np.array(list(pins.values()), float)
    big = float(np.abs(zs).max()) + 1.0 if len(zs) else 1.0
    out = []
    for sign in (1.0, -1.0):
        m = coo_matrix((ws + [sign * z + big for z in zs],
                        (rows + [n] * len(pins), cols + list(pins.keys()))),
                       shape=(n + 1, n + 1)).tocsr()
        out.append(sign * (dijkstra(m, directed=True, indices=n)[:n] - big))
    return out[1], out[0]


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


def _zone(pm, poly_of, kerb, seed, dz, pts, free, design: float):
    """THE ZONE (spec §2.0, §2.1 Z1): every free node within ``|dz| /
    design grade`` of a SEEDED rigid block (the union of its rigid faces;
    ``dz`` its seeds' largest stand off their floor) -- ``(mask, sources)``."""
    by: dict[str, float] = {}
    for i in np.nonzero(seed)[0]:
        b = _base_ref(str(pm.faces[int(kerb[i])].ref))
        by[b] = max(by.get(b, 0.0), float(dz[i]))
    zone = np.zeros(len(pts), bool)
    srcs = []
    held = rigid_faces(pm)
    for b, h in sorted(by.items()):
        body = shapely.union_all([poly_of[f] for f in held
                                  if f in poly_of and _base_ref(str(pm.faces[f].ref)) == b])
        r = h / design
        near = shapely.dwithin(body, shapely.points(pts), r)
        zone |= free & near
        srcs.append({"block": b, "dz_m": round(h, 2), "reach_m": round(r, 1)})
    return zone, srcs


def _ladder(n: int, edges, zone: np.ndarray, pins: dict, rungs):
    """THE LADDER, STRETCH BY STRETCH (spec §2.3): every edge starts at the
    design grade; where the pins' window closes (``lower > upper``) the
    edges of those nodes rise to the next rung until it opens, so a road
    steepens only between the pins that need it and its target stays
    continuous.  ``(lower, upper, grade per edge, conflict nodes)``."""
    g = np.full(len(edges), rungs[0])
    touch = collections.defaultdict(list)
    for k, (a, b, _w) in enumerate(edges):
        touch[a].append(k)
        touch[b].append(k)
    sel = np.nonzero(zone)[0]
    for rung in (*rungs[1:], None):
        for _it in range(_LADDER_ITER):
            lo, up = _envelope(n, edges, zone, pins, g)
            bad = sel[lo[sel] > up[sel] + 0.01]
            if not len(bad) or rung is None:
                break
            ks = [k for v in bad.tolist() for k in touch[v] if g[k] < rung]
            if not ks:
                break
            g[ks] = rung
        if not len(bad):
            break
    return lo, up, g, bad


def trace(pm_base, z_base, pieces: _t.Sequence, osm_ways, highways: _t.Iterable[str],
          law: Law, *, reach_m: float = REACH_M,
          standoff_m: float = 0.0) -> GroundNetwork | None:
    """G0 + G1 (module docstring) on the base map ``pm_base`` / ``z_base``,
    the gap ``pieces`` (polygons) and the mapped ``osm_ways`` of the ribbon
    ``highways``; ``standoff_m`` the pieces' stand-off (a road node in it is
    the piece's).  ``None``: no rigid block, no piece, or no kerb off its
    floor by more than a storey -- nothing is traced."""
    rig = rigid_faces(pm_base)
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
    near = pu.buffer(max(standoff_m, 0.0) + 1e-6)
    shapely.prepare(near)
    in_piece = (host < 0) & shapely.contains_xy(near, R.xy[:, 0], R.xy[:, 1])
    weld = near.buffer(_WELD_M)
    welded = [fid for fid, f in pm_base.faces.items() if fid in poly_of
              and f.role == "service_road" and is_osm_ribbon_ref(f.ref)
              and poly_of[fid].intersects(weld)]
    on_ribbon = np.isin(host, welded) & ~R.deck
    free = in_piece | on_ribbon | R.deck
    kerb, wit = kerb_witness(pm_base, R.xy, R.ends, R.ways, rig, poly_of, reach_m)
    members = collections.defaultdict(list)
    for f, rep_f in landing_keys(pm_base, rig).items():
        members[rep_f].append(f)
    floor = _floor(pm_base, R.xy, pu.bounds)
    level = _levels(pm_base, z_base, np.where(free, -1, host), R.xy)
    edge = (~free) & (host < 0)
    level[edge] = floor[edge]                                   # BOUNDARY
    floor[on_ribbon] = _levels(pm_base, z_base, np.where(on_ribbon, host, -1),
                               R.xy)[on_ribbon]
    floor[R.deck] = np.nan
    is_kerb = (kerb >= 0) & (wit != "on_landing") & free & ~R.deck
    kz = np.full(n, np.nan)
    for fid in np.unique(kerb[is_kerb]):
        m = is_kerb & (kerb == fid)
        kz[m] = _face_level(pm_base, z_base, members.get(int(fid), [int(fid)]), R.xy[m])
    storey = storey_m(law)
    seed = is_kerb & np.isfinite(kz) & np.isfinite(floor) & (np.abs(kz - floor) > storey)
    rep: dict = {"route_nodes": n, "free_nodes": int(free.sum()),
                 "kerb_nodes": int(is_kerb.sum()), "seed_nodes": int(seed.sum()),
                 "rigid_faces": len(rig), "storey_m": storey}
    if not seed.any():
        return None
    rungs = ladder(law)
    zone, srcs = _zone(pm_base, poly_of, kerb, seed, np.abs(kz - floor), R.xy, free, rungs[0])
    pins = {int(i): float(kz[i]) for i in np.nonzero(zone & is_kerb & np.isfinite(kz))[0]}
    for a, b, _w in R.edges:
        for u, v in ((a, b), (b, a)):
            if zone[v] and not zone[u]:
                # the zone's exit: a standing face's level, the DEM at the
                # patch edge, the route's own floor where it leaves the zone
                z = level[u] if not free[u] else floor[u]
                if np.isfinite(z):
                    pins.setdefault(int(u), float(z))
    lo, up, g_edge, bad = _ladder(n, R.edges, zone, pins, rungs)
    target = np.full(n, np.nan)
    sel = np.nonzero(zone)[0]
    mid = 0.5 * (lo[sel] + up[sel])
    fl = floor[sel]
    t = np.where(np.isfinite(fl), np.clip(fl, lo[sel], np.maximum(lo[sel], up[sel])), mid)
    t = np.where(np.isin(sel, bad), mid, t)
    target[sel] = np.where(np.isfinite(t), t, np.nan)
    grade = np.zeros(n)
    for (a, b, _w), g in zip(R.edges, g_edge, strict=False):
        if zone[a] and zone[b]:
            grade[a], grade[b] = max(grade[a], g), max(grade[b], g)
    conflict = np.zeros(n, bool)
    conflict[bad] = True
    corridor = zone & in_piece & np.isfinite(target)
    dev = np.abs(target - floor)
    rep.update({"zone_nodes": int(zone.sum()), "sources": srcs, "pins": len(pins),
                "corridor_m": round(float(corridor.sum() * STEP_M)),
                "ribbon_m": round(float((zone & on_ribbon).sum() * STEP_M)),
                "lifted_m": round(float((zone & (dev > 0.5)).sum() * STEP_M)),
                "lift_max_m": round(float(np.nanmax(dev[zone])), 2)
                if np.isfinite(dev[zone]).any() else 0.0,
                "conflict_nodes": int(conflict.sum()),
                "by_grade_m": {f"{round(100 * g)}%": round(float((grade[zone] == g).sum()
                                                                * STEP_M)) for g in rungs}})
    return GroundNetwork(R.xy, target, corridor, R.way_of, grade, conflict,
                         tuple(R.edges), rep)

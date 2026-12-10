"""ground_zone_read.py -- R0/R1 of spec groundside-free-20261210: a DRY read of a
``v2_solve_replay --gap-free --solved-out`` pickle (the build's base, after
the group seat and base stage 2).  Nothing is solved or written but ``--json``.

    venv/bin/python tools/ground_zone_read.py BASE.pkl [--site NAME=LAT,LON,R ...]
        [--json OUT] [--thr 3.0 --thr 4.95] [--rigid KINDS] [--witness W]

It reads, per airport (spec section 2A G0 and section 4 R0 GO):

1. SEAT SOURCES: ``group_seat.by_source`` and the RIGID pad set (spec 1.1):
   pads of ``airside`` / ``held`` seats, every face of a HELD block
   (``registries.held``: the block, its landings, strips and sheets; not its
   collars / run-outs) and, as the fallback, a ``building`` face sharing a
   ring vertex with an airside face.
2. THE ROUTE GRAPH: the mapped vehicle roads (``drawn_roads.road_lines``,
   tunnels left out; road BRIDGES IN as DECK nodes: walked, aloft, never
   the floor -- R1) sampled at :data:`STEP_M`, clipped to the patch outline
   (the faces' union with its holes filled).  Face polygons are read through
   ``model.planar.face_cycles`` (a ring is a cycle of EDGE ids; R0 read it
   as vertex ids and its geometry was void).  A KERB is a WITNESS
   (:func:`kerb_witness`: a landing's edge, a road that ends at a rigid pad),
   never a distance alone; a node on an airside face is an AIRSIDE contact,
   on a structure face a STRUCTURE contact, on a rigid face no witness names
   (or deep inside a landing) a RIGID contact; a node with a neighbour
   outside the outline is BOUNDARY.  Levels are the face's nearest ring
   vertex (the base solve's ``z``; a landing's: any face of its ref); the
   floor is the vertices' DEM, linearly interpolated.
3. PER KERB REACH (a run of one road's kerb nodes at one rigid face): the
   route walked outward through free nodes, and at each cap (5 / 10 / 20 %)
   whether the ramp from the kerb meets the floor (``|z_k - dem(x)| <= c d``)
   or a rigid contact it can join (``|z_k - z_j| <= c d``) -- JOINABLE -- with
   the run it took; ``edge_first``: the walk met the patch edge before the
   floor at 20 % (owner Q2: the patch would have to grow there).
4. RIGID-RIGID CONFLICTS: pairs of rigid contacts (different faces) joined by
   a free route on which ``|z_a - z_b| > c d``; same-block (``intra``) pairs
   apart from the ``cross`` ones.
5. G0 NETWORK: the route nodes whose 5 % envelope from the KERBS (the only
   seeds; kerbs off the floor by more than ``--thr``) leaves the floor by more
   than 0.5 m; its length by host (ribbon / lot / pad / none = a gap); the
   lots it crosses and the along-route tilt their route target implies
   (owner Q3, against :data:`LOT_TILT`) and the one-storey terrace walls a
   lot over it needs.

Spec ``Ortho4XP/docs/specs/groundside-free-spec-20261210.md``.  Read-only."""
from __future__ import annotations

import argparse
import collections
import heapq
import json
import math
import pickle
import sys
from pathlib import Path

import numpy as np
import shapely
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import cKDTree

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE.parent / "src"), str(_HERE), str(_HERE / "harness")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

__all__ = ["main", "rigid_faces"]

STEP_M = 5.0
#: a road node off airside this near a rigid pad is its kerb (a typical
#: ribbon half-width, spec 2.2 (3); ``--reach``)
REACH_M = 3.5
CAPS = (0.05, 0.10, 0.20)
DEV_M = 0.5
#: a plausible parking-lot tilt (owner Q3 reading, master 2026-12-10)
LOT_TILT = 0.05
#: one terrace wall at most one storey (spec 4 row 2's step bar)
STOREY_M = 3.0
#: node kinds: FREE road, KERB (a witnessed rigid contact, spec 11 / R1),
#: AIRSIDE, STRUCTURE, DECK (a mapped road bridge: walked, aloft, never the
#: floor), RIGID (a road on a rigid face that no witness names: a contact,
#: not a kerb)
FREE, KERB, AIRSIDE, STRUCTURE, DECK, RIGID = range(6)
CONTACT = (KERB, AIRSIDE, STRUCTURE, RIGID)
WITNESSES = ("landing", "end")
_STRUCT = frozenset({"tunnel_ramp", "tunnel_trench", "deck", "bridge", "portal"})
_LOT = frozenset({"groundside_pavement", "parking_lot"})
_RIBBON = frozenset({"service_road"})


def is_airside(f) -> bool:
    """A stage-1 face: airside side, not a pad (every pad carries the
    airside side in the precedence table) nor a wall piece."""
    return f.side == "airside" and f.role not in ("building", "retaining_wall")


def _base(ref: str) -> str:
    r = ref.split(":", 1)[1] if ref.startswith("runout:") else ref
    return r.split("/")[0].split("#")[0]


def _poly(pm, f):
    """The face's polygon: its rings are cycles of EDGE ids, read through
    ``face_cycles`` (R0 read them as vertex ids: its geometry was void)."""
    from auto_patch_v2.model.planar import face_cycles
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


ALL_KINDS = ("seat_pad", "held_block", "held_landing", "held_sheet", "airside_touch")
#: R0's set C (seat pads, held blocks and landings): the headline set
SET_C = ("seat_pad", "held_block", "held_landing")


def rigid_faces(pm, gs, kinds=ALL_KINDS) -> dict:
    """``{face id: kind}`` of the RIGID pad set (spec 1.1), only ``kinds``."""
    held = set((getattr(pm.registries, "held", None) or {}).keys())
    out = {}
    for s in gs.get("seats", ()):
        if s["source"] in ("airside", "held"):
            for f in s["faces"]:
                out[int(f[0])] = "seat_pad"
    from auto_patch_v2.model.planar import face_vertex_set
    air_v = {v for f in pm.faces.values() if is_airside(f) for v in face_vertex_set(pm, f)}
    for fid, f in pm.faces.items():
        if f.role != "building":
            continue
        r = str(f.ref)
        if r.endswith("#collar") or r.startswith("runout:"):
            continue
        if _base(r) in held:
            kind = ("held_landing" if "/landing" in r else
                    "held_sheet" if r.endswith(("#sheet", "#strip")) else "held_block")
            out.setdefault(fid, kind)
        elif fid not in out and air_v.intersection(face_vertex_set(pm, f)):
            out[fid] = "airside_touch"
    return {f: k for f, k in out.items() if k in kinds}


def connectors(recs, seats) -> list:
    """Every ``long_connector`` record's ends (their group seats) and the
    grade the two seats ask of it (owner 2026-12-10T14:36Z: a skybridge
    <= 5 %, a rail line <= 4 %; master defaults)."""
    z0 = {s["gid"]: (s["z0"], s["source"]) for s in seats}
    out = []
    for r in recs or ():
        if getattr(r, "cls", None) != "long_connector" or r.ends is None:
            continue
        a, b = r.ends.a, r.ends.b
        za, zb = z0.get(a.gid), z0.get(b.gid)
        row = {"gid": r.gid, "length_m": round(float(r.ends.length_m), 1),
               "ends": [[a.gid, za and za[1]], [b.gid, zb and zb[1]]], "at": list(r.at)}
        if za and zb:
            dz = (za[0] + a.y) - (zb[0] + b.y)
            row["dz_m"] = round(dz, 2)
            row["grade"] = round(abs(dz) / max(r.ends.length_m, 1.0), 4)
        out.append(row)
    return out


class Read:
    """The pickle, its lat/lon <-> plan affine and its DEM."""

    def __init__(self, pkl: str):
        with open(pkl, "rb") as fh:
            d = pickle.load(fh)
        self.icao = d["icao"]
        self.records = getattr(d.get("airport"), "group_records", None) or ()
        self.pm, self.z, self.gs = d["pm"], np.asarray(d["z"], float), d.get("group_seat") or {}
        V = self.pm.vertices
        ids = np.array(list(V.keys()))
        xy = np.array([V[i].xy for i in ids], float)
        ll = np.array([V[i].key for i in ids], float)
        A = np.c_[ll, np.ones(len(ll))]
        self.cx = np.linalg.lstsq(A, xy[:, 0], rcond=None)[0]
        self.cy = np.linalg.lstsq(A, xy[:, 1], rcond=None)[0]
        B = np.c_[xy, np.ones(len(xy))]
        self.clat = np.linalg.lstsq(B, ll[:, 0], rcond=None)[0]
        self.clon = np.linalg.lstsq(B, ll[:, 1], rcond=None)[0]
        self.ll0 = ll.mean(0)
        self.radius = float(np.linalg.norm(xy - xy.mean(0), axis=1).max())
        dem = np.array([V[i].dem_z for i in ids], float)
        ok = np.isfinite(dem)
        self.dem = LinearNDInterpolator(xy[ok], dem[ok])
        self.vz = {int(i): float(self.z[i]) for i in ids if i < len(self.z)}

    def toxy(self, lat, lon):
        p = np.c_[lat, lon, np.ones(len(lat))]
        return np.c_[p @ self.cx, p @ self.cy]

    def toll(self, xy):
        p = np.c_[xy, np.ones(len(xy))]
        return np.c_[p @ self.clat, p @ self.clon]


def _face_level(R: Read, faces, pts: np.ndarray) -> np.ndarray:
    from auto_patch_v2.model.planar import face_vertex_set
    ring = [v for f in faces for v in face_vertex_set(R.pm, f) if v in R.pm.vertices
            and v in R.vz]
    if not ring:
        return np.full(len(pts), np.nan)
    rxy = np.array([R.pm.vertices[v].xy for v in ring])
    rz = np.array([R.vz[v] for v in ring])
    _, k = cKDTree(rxy).query(pts)
    return rz[k]


def _route_nodes(R: Read, osm_root: str):
    """The route graph's nodes and edges; ``deck``: the node lies on a mapped
    road bridge (R1: the bridges are IN the graph, aloft); ``ends``:
    ``(node, way id)`` of every way's two end nodes; ``ways``: each way's
    node run."""
    from drawn_roads import road_lines
    bridges: list = []
    lines = road_lines(osm_root, R.ll0[0], R.ll0[1], R.radius, bridge_ways=bridges)
    key_of, nxy, edges, deck, ends, ways = {}, [], [], set(), [], {}

    def node(p):
        k = (round(p[0], 2), round(p[1], 2))
        if k not in key_of:
            key_of[k] = len(nxy)
            nxy.append(p)
        return key_of[k]
    for wid, _hw, pts, tunnel, is_deck in ([(*ln, False) for ln in lines]
                                          + [(*b, False, True) for b in bridges]):
        if tunnel or len(pts) < 2:
            continue
        q = R.toxy(np.array([p[0] for p in pts]), np.array([p[1] for p in pts]))
        prev = node(tuple(q[0]))
        run = [prev]
        for a, b in zip(q[:-1], q[1:], strict=False):
            n = max(1, int(math.ceil(np.linalg.norm(b - a) / STEP_M)))
            for t in range(1, n + 1):
                c = node(tuple(a + (b - a) * t / n))
                if c != prev:
                    edges.append((prev, c, float(np.linalg.norm(np.array(nxy[c]) - nxy[prev]))))
                    run.append(c)
                prev = c
        if is_deck:
            deck.update(run)
        ends += [(run[0], wid), (run[-1], wid)]
        ways[wid] = run
    dk = np.zeros(len(nxy), bool)
    dk[list(deck)] = True
    return np.array(nxy, float), edges, len(lines) + len(bridges), dk, ends, ways


def _landing_keys(pm, rig) -> dict:
    """``{landing face: representative face}``: one kerb per LANDING (ref),
    its largest face (spec 11 finding 1, R1 (4))."""
    by_ref = collections.defaultdict(list)
    for f, k in rig.items():
        if k == "held_landing":
            by_ref[str(pm.faces[f].ref)].append(f)
    out = {}
    for fs in by_ref.values():
        rep = max(fs, key=lambda f: len(pm.faces[f].ring))     # most edges
        out.update({f: rep for f in fs})
    return out


def _near(polys_of: dict, pts: np.ndarray, reach_m: float) -> np.ndarray:
    """Per point the face (key of ``polys_of``) within ``reach_m``, else -1."""
    out = np.full(len(pts), -1)
    if not polys_of or not len(pts):
        return out
    keys = np.array(list(polys_of.keys()))
    (qi, si), _d = shapely.STRtree(list(polys_of.values())).query_nearest(
        shapely.points(pts), max_distance=reach_m, return_distance=True, all_matches=False)
    out[qi] = keys[si]
    return out


def kerb_witness(pm, nxy, ends, ways, rig, poly_of, reach_m: float,
                 witnesses=WITNESSES) -> tuple[np.ndarray, np.ndarray]:
    """THE KERB IS A WITNESS, NOT A DISTANCE (spec 11 finding 1; R1 (1)):
    ``(face, witness)`` per node, ``-1`` / ``""`` where none:

    * ``landing``: the node lies within ``reach_m`` of a held block's LANDING
      EDGE (the kerb is the landing's, one per landing ref); a node deeper
      inside the landing is ``on_landing``: a rigid contact, not a kerb;
    * ``end``: a mapped road ENDS at a rigid pad (its end node within
      ``reach_m`` of it), with the run of that way still within reach.

    R1 also read ``GroupRecord.door_line`` as a witness: it names 0 route
    nodes at HECA (a door line is the AIRSIDE wall bottom; no groundside
    road lies within reach of it off an airside face) -- refuted, deleted."""
    n = len(nxy)
    face, wit = np.full(n, -1), np.full(n, "", dtype=object)
    land = _landing_keys(pm, rig)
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


def build(R: Read, osm_root: str, kinds=SET_C, reach_m: float = REACH_M,
          witnesses=WITNESSES) -> dict:
    pm = R.pm
    polys, fids = [], []
    for fid, f in pm.faces.items():
        p = _poly(pm, f)
        if p is not None:
            polys.append(p)
            fids.append(fid)
    poly_of = dict(zip(fids, polys, strict=False))
    fids = np.array(fids)
    allu = shapely.union_all(polys).buffer(10.0).buffer(-10.0)
    outline = shapely.union_all([shapely.Polygon(g.exterior) for g in shapely.get_parts(allu)
                                 if g.geom_type == "Polygon"])
    shapely.prepare(outline)
    rig = rigid_faces(pm, R.gs, kinds)
    nxy, edges, n_lines, deck, ends, ways = _route_nodes(R, osm_root)
    n = len(nxy)
    inside = shapely.contains_xy(outline, nxy[:, 0], nxy[:, 1])
    host, harea = np.full(n, -1), np.full(n, np.inf)
    pi, ti = shapely.STRtree(polys).query(shapely.points(nxy), predicate="intersects")
    for a, t in zip(pi, ti, strict=False):
        if polys[t].area < harea[a]:
            host[a], harea[a] = fids[t], polys[t].area
    kerb, wit = kerb_witness(pm, nxy, ends, ways, rig, poly_of, reach_m, witnesses)
    land = _landing_keys(pm, rig)
    kind, sfid = np.zeros(n, int), np.full(n, -1)
    for i in np.nonzero(inside)[0]:
        f = pm.faces.get(int(host[i])) if host[i] >= 0 else None
        if wit[i] == "on_landing":
            kind[i], sfid[i] = RIGID, kerb[i]
        elif kerb[i] >= 0 and (wit[i] == "landing" or f is None or not is_airside(f)):
            kind[i], sfid[i] = KERB, kerb[i]
        elif deck[i]:
            kind[i] = DECK
        elif f is not None and is_airside(f):
            kind[i], sfid[i] = AIRSIDE, host[i]
        elif host[i] in rig:
            kind[i], sfid[i] = RIGID, land.get(int(host[i]), host[i])
        elif f is not None and f.role in _STRUCT:
            kind[i], sfid[i] = STRUCTURE, host[i]
    wit[kind != KERB] = ""
    lvl = np.full(n, np.nan)
    members = collections.defaultdict(list)
    for f, rep in land.items():
        members[rep].append(f)
    for fid in np.unique(sfid[sfid >= 0]):
        m = sfid == fid
        lvl[m] = _face_level(R, [pm.faces[int(f)] for f in members.get(int(fid), [fid])],
                             nxy[m])
    adj = collections.defaultdict(list)
    boundary = np.zeros(n, bool)
    for a, b, w in edges:
        if inside[a] and inside[b]:
            adj[a].append((b, w))
            adj[b].append((a, w))
        elif inside[a] != inside[b]:
            boundary[a if inside[a] else b] = True
    hostcls = np.array([_host_class(pm, int(h), rig) for h in host])
    return dict(nxy=nxy, inside=inside, kind=kind, sfid=sfid, lvl=lvl, dem=R.dem(nxy),
                adj=adj, boundary=boundary, host=hostcls, hostfid=host, rig=rig,
                n_lines=n_lines, witness=wit)


def _host_class(pm, h: int, rig) -> str:
    if h < 0:
        return "none"
    f = pm.faces[h]
    if is_airside(f):
        return "airside"
    if f.role in _RIBBON:
        return "ribbon"
    if f.role in _LOT:
        return "lot"
    if f.role == "building":
        return "rigid_pad" if h in rig else "free_pad"
    return str(f.role)


def reaches(G) -> list:
    """Runs of kerb nodes of one kerb (connected along the route)."""
    kind, sfid, adj = G["kind"], G["sfid"], G["adj"]
    seen, out = set(), []
    for i in np.nonzero(kind == KERB)[0]:
        if int(i) in seen:
            continue
        comp, stack = [], [int(i)]
        seen.add(int(i))
        while stack:
            u = stack.pop()
            comp.append(u)
            for v, _w in adj.get(u, ()):
                if v not in seen and kind[v] == KERB and sfid[v] == sfid[i]:
                    seen.add(v)
                    stack.append(v)
        out.append(comp)
    return out


def _terminal(G, u: int, own: int) -> bool:
    """A contact of another face ends the walk there."""
    return G["kind"][u] in CONTACT and G["sfid"][u] != own


def walk(G, src: list, limit: float):
    """Dijkstra from ``src`` through free and deck nodes (and nodes of its
    own kerb): ``(node, d)`` in order; another contact is a terminal."""
    sfid, adj, inside = G["sfid"], G["adj"], G["inside"]
    own = sfid[src[0]]
    dist = {s: 0.0 for s in src}
    h = [(0.0, s) for s in src]
    heapq.heapify(h)
    while h:
        d, u = heapq.heappop(h)
        if d > dist.get(u, np.inf) or d > limit:
            continue
        yield u, d
        if _terminal(G, u, own):
            continue
        for v, w in adj.get(u, ()):
            if inside[v] and d + w < dist.get(v, np.inf):
                dist[v] = d + w
                heapq.heappush(h, (d + w, v))


def kerb_table(G, reach: list, zr: float) -> dict:
    kind, sfid, lvl, dem, bnd = G["kind"], G["sfid"], G["lvl"], G["dem"], G["boundary"]
    own = sfid[reach[0]]
    dz0 = float(np.nanmedian(zr - dem[reach]))
    res = {c: {"floor": None, "rigid": None, "conflicts": set()} for c in CAPS}
    free_route, edge_first, on_deck = False, False, False
    for u, d in walk(G, reach, abs(dz0) / min(CAPS) + 200.0):
        if _terminal(G, u, own):
            if d <= 0.0:
                continue
            for c in CAPS:
                if abs(zr - lvl[u]) <= c * d + 0.01:
                    if res[c]["rigid"] is None:
                        res[c]["rigid"] = round(d, 1)
                else:
                    res[c]["conflicts"].add(int(sfid[u]))
            continue
        if kind[u] == DECK:                     # aloft: walked, never the floor
            free_route = on_deck = True
            continue
        if kind[u] != FREE:
            continue
        free_route = True
        if np.isfinite(dem[u]):
            for c in CAPS:
                if res[c]["floor"] is None and abs(zr - dem[u]) <= c * d + 0.01:
                    res[c]["floor"] = round(d, 1)
        if bnd[u] and res[0.20]["floor"] is None and res[0.20]["rigid"] is None:
            edge_first = True
    out = {"dz": round(dz0, 2), "nodes": len(reach), "free_route": free_route,
           "edge_first": edge_first, "deck": on_deck}
    for c in CAPS:
        r = res[c]
        out[str(int(round(c * 100)))] = {
            "floor_m": r["floor"], "rigid_m": r["rigid"],
            "joinable": r["floor"] is not None or r["rigid"] is not None,
            "conflicts": sorted(r["conflicts"])}
    return out


def _lot_terraces(G, net, tgt) -> dict:
    """Owner Q3: per lot the 5 % envelope crosses, the along-route ``tilt``
    its target implies, and where over :data:`LOT_TILT` the ``walls`` (one
    storey, :data:`STOREY_M`, each) a terraced lot needs for the excess."""
    out = {}
    for f in np.unique(G["hostfid"][net & (G["host"] == "lot")]):
        m = np.nonzero(G["hostfid"] == f)[0]
        t = tgt[m]
        a, b = int(np.nanargmax(t)), int(np.nanargmin(t))
        span = float(np.linalg.norm(G["nxy"][m[a]] - G["nxy"][m[b]]))
        rise = float(t[a] - t[b])
        excess = max(0.0, rise - LOT_TILT * span)
        out[int(f)] = {"tilt": round(rise / span, 4) if span > 1 else 0.0,
                       "rise_m": round(rise, 2), "span_m": round(span, 1),
                       "walls": int(math.ceil(excess / STOREY_M)) if span > 1 else 0}
    return out


def network(G, thr: float, cap: float = 0.05) -> dict:
    """G0: route nodes whose envelope from the KERBS (R1 (2): kerbs are the
    only seeds) leaves the floor by more than :data:`DEV_M`; the lots it
    crosses, their implied tilt and terracing (owner Q3)."""
    kind, sfid, lvl, dem = G["kind"], G["sfid"], G["lvl"], G["dem"]
    st = np.nonzero((kind == KERB) & np.isfinite(lvl))[0]
    src = st[np.abs(lvl[st] - dem[st]) > thr]
    groups = collections.defaultdict(list)
    for s in src:
        groups[int(sfid[s])].append(int(s))
    n = len(kind)
    upper, lower = np.full(n, np.inf), np.full(n, -np.inf)
    for nodes in groups.values():
        z0 = float(np.nanmedian(lvl[nodes]))
        lim = float(np.nanmax(np.abs(lvl[nodes] - dem[nodes]))) / cap + 100.0
        for u, d in walk(G, nodes, lim):
            if kind[u] == FREE:
                upper[u] = min(upper[u], z0 + cap * d)
                lower[u] = max(lower[u], z0 - cap * d)
    free = kind == FREE
    tgt = np.clip(dem, lower, upper)
    dev = np.abs(tgt - dem)
    net = free & np.isfinite(dev) & (dev > DEV_M)
    by_host = collections.Counter()
    for i in np.nonzero(net)[0]:
        by_host[G["host"][i]] += STEP_M
    lots = _lot_terraces(G, net, tgt)
    over = [v for v in lots.values() if v["tilt"] > LOT_TILT]
    return {"thr": thr, "source_nodes": int(len(src)), "source_faces": len(groups),
            "network_m": round(float(net.sum() * STEP_M)),
            "network_by_host_m": dict(by_host), "clash_nodes_5pct": int((free & (
                lower > upper + 0.01)).sum()),
            "lots": len(lots), "lots_over_tilt": len(over),
            "lot_tilt_max": max((v["tilt"] for v in lots.values()), default=0.0),
            "terrace_walls": sum(v["walls"] for v in over),
            "terrace_walls_max": max((v["walls"] for v in over), default=0),
            "lots_detail": {k: v for k, v in lots.items() if v["tilt"] > LOT_TILT}}


def _in_site(G, nodes, site, R: Read) -> bool:
    c = R.toxy(np.array([site[0]]), np.array([site[1]]))[0]
    return bool((np.linalg.norm(G["nxy"][nodes] - c, axis=1) <= site[2]).any())


def _summ(rows, site) -> dict:
    rs = [r for r in rows if site is None or site in r["sites"]]
    s = {"reaches": len(rs), "by_witness": dict(collections.Counter(r["witness"] for r in rs))}
    fr = [r for r in rs if r["free_route"]]
    for sub, sel in (("all", rs), ("off3", [r for r in rs if abs(r["dz"]) > 3.0]),
                     ("off495", [r for r in rs if abs(r["dz"]) > 4.95]),
                     ("free_route", fr),
                     ("free_route_off3", [r for r in fr if abs(r["dz"]) > 3.0])):
        n = len(sel)
        d = {"n": n}
        for c in ("5", "10", "20"):
            j = sum(r[c]["joinable"] for r in sel)
            d[f"join{c}"] = j
            d[f"join{c}_pct"] = round(100.0 * j / n, 1) if n else None
            d[f"floor{c}"] = sum(r[c]["floor_m"] is not None for r in sel)
        d["no_free_route"] = sum(not r["free_route"] for r in sel)
        d["via_deck"] = sum(r["deck"] for r in sel)
        d["edge_first_unjoined20"] = sum(r["edge_first"] and not r["20"]["joinable"]
                                         for r in sel)
        s[sub] = d
    return s


def _pair_kind(pm, rig, a: int, b: int) -> str:
    """``intra`` (two levels of one pad / held block: its landings and its
    block faces), ``pad-pad``, ``pad-airside`` or ``airside-airside``
    (structures as airside)."""
    fa, fb = pm.faces[a], pm.faces[b]
    if a in rig and b in rig:
        return "intra" if _base(str(fa.ref)) == _base(str(fb.ref)) else "pad-pad"
    if a in rig or b in rig:
        return "pad-airside"
    return "airside-airside"


def _tally(pairs: dict, ps: list) -> dict:
    k = collections.Counter(pairs[p] for p in ps)
    return {"pairs": len(ps), "cross": len(ps) - k.get("intra", 0),
            "intra": k.get("intra", 0), "by_kind": dict(k)}


def _conflicts(rows, sites, pm, rig) -> dict:
    """Rigid-rigid pairs per cap; ``cross`` leaves out the SAME-BLOCK
    (``intra``) pairs, listed apart (R1 (4)); ``free_route`` only the
    reaches that have a free route."""
    out = {}
    for c in ("10", "20"):
        for scope, sel in (("all", rows), ("free_route", [r for r in rows if r["free_route"]])):
            pairs, by_site = {}, collections.defaultdict(set)
            for r in sel:
                for j in r[c]["conflicts"]:
                    p = tuple(sorted((r["face"], j)))
                    pairs[p] = _pair_kind(pm, rig, *p)
                    for s in r["sites"]:
                        by_site[s].add(p)
            out[f"{c}_{scope}"] = {**_tally(pairs, list(pairs)),
                                   **{k: _tally(pairs, list(by_site.get(k, ()))) for k in sites},
                                   "intra_list": sorted(
                                       [pm.faces[a].ref, pm.faces[b].ref] for (a, b), v
                                       in pairs.items() if v == "intra")}
    return out


def run(pkl: str, sites: dict, thrs: list, osm_root: str, kinds=SET_C,
        reach_m: float = REACH_M, witnesses=WITNESSES) -> dict:
    R = Read(pkl)
    G = build(R, osm_root, kinds, reach_m, witnesses)
    pm, rig = R.pm, G["rig"]
    out = {"icao": R.icao, "by_source": R.gs.get("by_source"),
           "classes": R.gs.get("classes"),
           "rigid_faces": dict(collections.Counter(rig.values())),
           "held_blocks": sorted((getattr(pm.registries, "held", None) or {}).keys()),
           "road_lines": G["n_lines"], "route_m": int(G["inside"].sum() * STEP_M),
           "contacts": {k: int((G["kind"] == i).sum()) for i, k in
                        enumerate(("free", "kerb", "airside", "structure", "deck", "rigid"))},
           "kerb_nodes_by_witness": dict(collections.Counter(
               str(w) for w in G["witness"][G["kind"] == KERB]))}
    rows = []
    for rc in reaches(G):
        f = pm.faces[int(G["sfid"][rc[0]])]
        zr = float(np.nanmedian(G["lvl"][rc]))
        t = kerb_table(G, rc, zr)
        la, lo = R.toll(G["nxy"][rc].mean(0)[None, :])[0]
        t.update(face=int(f.id), ref=str(f.ref), kind=rig.get(int(f.id)), z=round(zr, 2),
                 witness=collections.Counter(G["witness"][rc]).most_common(1)[0][0],
                 lat=round(float(la), 7), lon=round(float(lo), 7),
                 sites=[k for k, s in sites.items() if _in_site(G, rc, s, R)])
        rows.append(t)
    out["connectors"] = connectors(R.records, R.gs.get("seats", ()))
    out["reaches"] = rows
    out["summary"] = {"all": _summ(rows, None), **{k: _summ(rows, k) for k in sites}}
    for thr in thrs:
        out[f"network_{thr}"] = network(G, thr)
    out["conflicts"] = _conflicts(rows, sites, pm, rig)
    return out


def _site(s: str):
    name, rest = s.split("=", 1)
    lat, lon, r = (float(x) for x in rest.split(","))
    return name, (lat, lon, r)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pkl")
    ap.add_argument("--site", action="append", default=[])
    ap.add_argument("--thr", action="append", type=float, default=[])
    ap.add_argument("--json")
    ap.add_argument("--rigid", default=",".join(SET_C),
                    help="the rigid pad kinds (comma list of %s)" % ", ".join(ALL_KINDS))
    ap.add_argument("--witness", default=",".join(WITNESSES),
                    help="the kerb witnesses (comma list of %s)" % ", ".join(WITNESSES))
    ap.add_argument("--reach", type=float, default=REACH_M)
    a = ap.parse_args(argv)
    import O4_File_Names as FNAMES
    sites = dict(_site(s) for s in a.site)
    rep = run(a.pkl, sites, a.thr or [3.0, 4.95], FNAMES.OSM_dir,
              tuple(k for k in a.rigid.split(",") if k), a.reach,
              tuple(k for k in a.witness.split(",") if k))
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1, default=str))
    print(json.dumps({k: v for k, v in rep.items() if k != "reaches"}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

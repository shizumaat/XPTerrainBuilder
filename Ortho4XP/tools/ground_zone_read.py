"""ground_zone_read.py -- R0 of spec groundside-free-20261210: a DRY read of a
``v2_solve_replay --gap-free --solved-out`` pickle (the build's base, after
the group seat and base stage 2).  Nothing is solved or written but ``--json``.

    venv/bin/python tools/ground_zone_read.py BASE.pkl [--site NAME=LAT,LON,R ...]
        [--json OUT] [--thr 3.0 --thr 4.95]

It reads, per airport (spec section 2A G0 and section 4 R0 GO):

1. SEAT SOURCES: ``group_seat.by_source`` and the RIGID pad set (spec 1.1):
   pads of ``airside`` / ``held`` seats, every face of a HELD block
   (``registries.held``: the block, its landings, strips and sheets; not its
   collars / run-outs) and, as the fallback, a ``building`` face sharing a
   ring vertex with an airside face.
2. THE ROUTE GRAPH: the mapped vehicle roads (``drawn_roads.road_lines``,
   bridges and tunnels left out) sampled at :data:`STEP_M`, clipped to the
   patch outline (the faces' union with its holes filled).  A node within
   :data:`REACH_M` of a rigid pad is a KERB contact at the pad's level; a node
   on an airside face an AIRSIDE contact; on a structure face a STRUCTURE
   contact; a node with a neighbour outside the outline is BOUNDARY.  Levels
   are the face's nearest ring vertex (the base solve's ``z``); the floor is
   the vertices' DEM, linearly interpolated.
3. PER KERB REACH (a run of one road's kerb nodes at one rigid face): the
   route walked outward through free nodes, and at each cap (5 / 10 / 20 %)
   whether the ramp from the kerb meets the floor (``|z_k - dem(x)| <= c d``)
   or a rigid contact it can join (``|z_k - z_j| <= c d``) -- JOINABLE -- with
   the run it took; ``edge_first``: the walk met the patch edge before the
   floor at 20 % (owner Q2: the patch would have to grow there).
4. RIGID-RIGID CONFLICTS: pairs of rigid contacts (different faces) joined by
   a free route on which ``|z_a - z_b| > c d``.
5. G0 NETWORK: the route nodes whose 5 % envelope from the SOURCES (rigid
   contacts off the floor by more than ``--thr``) leaves the floor by more
   than 0.5 m; its length by host (ribbon / lot / pad / none = a gap); the
   lots it crosses and the along-route tilt their route target implies
   (owner Q3, against :data:`LOT_TILT`).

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


def _poly(V, ring, holes=()):
    def pts(r):
        return [V[v].xy for v in r if v in V]
    sh = pts(ring)
    if len(sh) < 3:
        return None
    p = shapely.make_valid(shapely.Polygon(sh, [h for h in (pts(h) for h in holes or ())
                                                if len(h) >= 3]))
    return None if p.is_empty or p.area < 1e-3 else p


ALL_KINDS = ("seat_pad", "held_block", "held_landing", "held_sheet", "airside_touch")


def rigid_faces(pm, gs, kinds=ALL_KINDS) -> dict:
    """``{face id: kind}`` of the RIGID pad set (spec 1.1), only ``kinds``."""
    held = set((getattr(pm.registries, "held", None) or {}).keys())
    out = {}
    for s in gs.get("seats", ()):
        if s["source"] in ("airside", "held"):
            for f in s["faces"]:
                out[int(f[0])] = "seat_pad"
    air_v = {v for f in pm.faces.values() if is_airside(f) for v in f.ring}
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
        elif fid not in out and air_v.intersection(f.ring):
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


def _face_level(R: Read, f, pts: np.ndarray) -> np.ndarray:
    ring = [v for v in f.ring if v in R.pm.vertices and v in R.vz]
    if not ring:
        return np.full(len(pts), np.nan)
    rxy = np.array([R.pm.vertices[v].xy for v in ring])
    rz = np.array([R.vz[v] for v in ring])
    _, k = cKDTree(rxy).query(pts)
    return rz[k]


def _route_nodes(R: Read, osm_root: str):
    from drawn_roads import road_lines
    lines = road_lines(osm_root, R.ll0[0], R.ll0[1], R.radius)
    key_of, nxy, edges = {}, [], []

    def node(p):
        k = (round(p[0], 2), round(p[1], 2))
        if k not in key_of:
            key_of[k] = len(nxy)
            nxy.append(p)
        return key_of[k]
    for _wid, _hw, pts, tunnel in lines:
        if tunnel or len(pts) < 2:
            continue
        q = R.toxy(np.array([p[0] for p in pts]), np.array([p[1] for p in pts]))
        prev = node(tuple(q[0]))
        for a, b in zip(q[:-1], q[1:], strict=False):
            n = max(1, int(math.ceil(np.linalg.norm(b - a) / STEP_M)))
            for t in range(1, n + 1):
                c = node(tuple(a + (b - a) * t / n))
                if c != prev:
                    edges.append((prev, c, float(np.linalg.norm(np.array(nxy[c]) - nxy[prev]))))
                prev = c
    return np.array(nxy, float), edges, len(lines)


def build(R: Read, osm_root: str, kinds=ALL_KINDS, reach_m: float = REACH_M) -> dict:
    pm = R.pm
    V = pm.vertices
    polys, fids = [], []
    for fid, f in pm.faces.items():
        p = _poly(V, f.ring, f.holes)
        if p is not None:
            polys.append(p)
            fids.append(fid)
    fids = np.array(fids)
    allu = shapely.union_all(polys).buffer(10.0).buffer(-10.0)
    outline = shapely.union_all([shapely.Polygon(g.exterior) for g in shapely.get_parts(allu)
                                 if g.geom_type == "Polygon"])
    shapely.prepare(outline)
    rig = rigid_faces(pm, R.gs, kinds)
    nxy, edges, n_lines = _route_nodes(R, osm_root)
    n = len(nxy)
    inside = shapely.contains_xy(outline, nxy[:, 0], nxy[:, 1])
    host, harea = np.full(n, -1), np.full(n, np.inf)
    pi, ti = shapely.STRtree(polys).query(shapely.points(nxy), predicate="intersects")
    for a, t in zip(pi, ti, strict=False):
        if polys[t].area < harea[a]:
            host[a], harea[a] = fids[t], polys[t].area
    fset = set(fids.tolist())
    rfid = np.array([f for f in sorted(rig) if f in fset])
    kerb = np.full(n, -1)
    if len(rfid) and reach_m > 0:
        pos = {f: i for i, f in enumerate(fids.tolist())}
        (qi, si), _d = shapely.STRtree([polys[pos[f]] for f in rfid]).query_nearest(
            shapely.points(nxy), max_distance=reach_m, return_distance=True, all_matches=False)
        kerb[qi] = rfid[si]
    kind, sfid = np.zeros(n, int), np.full(n, -1)      # kind 0 free 1 kerb 2 airside 3 structure
    for i in np.nonzero(inside)[0]:
        f = pm.faces.get(int(host[i])) if host[i] >= 0 else None
        if f is not None and is_airside(f):
            kind[i], sfid[i] = 2, host[i]
        elif host[i] in rig:
            kind[i], sfid[i] = 1, host[i]
        elif kerb[i] >= 0:
            kind[i], sfid[i] = 1, kerb[i]
        elif f is not None and f.role in _STRUCT:
            kind[i], sfid[i] = 3, host[i]
    lvl = np.full(n, np.nan)
    for fid in np.unique(sfid[sfid >= 0]):
        m = sfid == fid
        lvl[m] = _face_level(R, pm.faces[int(fid)], nxy[m])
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
                n_lines=n_lines)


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
    """Runs of kerb nodes of one face (connected along the route)."""
    kind, sfid, adj = G["kind"], G["sfid"], G["adj"]
    seen, out = set(), []
    for i in np.nonzero(kind == 1)[0]:
        if int(i) in seen:
            continue
        comp, stack = [], [int(i)]
        seen.add(int(i))
        while stack:
            u = stack.pop()
            comp.append(u)
            for v, _w in adj.get(u, ()):
                if v not in seen and kind[v] == 1 and sfid[v] == sfid[i]:
                    seen.add(v)
                    stack.append(v)
        out.append(comp)
    return out


def walk(G, src: list, limit: float):
    """Dijkstra from ``src`` through free nodes (and nodes of its own face):
    ``(node, d)`` in order; another station is a terminal."""
    kind, sfid, adj, inside = G["kind"], G["sfid"], G["adj"], G["inside"]
    own = sfid[src[0]]
    dist = {s: 0.0 for s in src}
    h = [(0.0, s) for s in src]
    heapq.heapify(h)
    while h:
        d, u = heapq.heappop(h)
        if d > dist.get(u, np.inf) or d > limit:
            continue
        yield u, d
        if kind[u] != 0 and sfid[u] != own:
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
    free_route, edge_first = False, False
    for u, d in walk(G, reach, abs(dz0) / min(CAPS) + 200.0):
        if kind[u] != 0 and sfid[u] != own:
            if d <= 0.0:
                continue
            for c in CAPS:
                if abs(zr - lvl[u]) <= c * d + 0.01:
                    if res[c]["rigid"] is None:
                        res[c]["rigid"] = round(d, 1)
                else:
                    res[c]["conflicts"].add(int(sfid[u]))
            continue
        if kind[u] != 0:
            continue
        free_route = True
        if np.isfinite(dem[u]):
            for c in CAPS:
                if res[c]["floor"] is None and abs(zr - dem[u]) <= c * d + 0.01:
                    res[c]["floor"] = round(d, 1)
        if bnd[u] and res[0.20]["floor"] is None and res[0.20]["rigid"] is None:
            edge_first = True
    out = {"dz": round(dz0, 2), "nodes": len(reach), "free_route": free_route,
           "edge_first": edge_first}
    for c in CAPS:
        r = res[c]
        out[str(int(round(c * 100)))] = {
            "floor_m": r["floor"], "rigid_m": r["rigid"],
            "joinable": r["floor"] is not None or r["rigid"] is not None,
            "conflicts": sorted(r["conflicts"])}
    return out


def network(G, thr: float, cap: float = 0.05, kerb_only: bool = False) -> dict:
    """G0: route nodes whose envelope from the SOURCES leaves the floor by
    more than :data:`DEV_M`; the lots it crosses and their implied tilt."""
    kind, sfid, lvl, dem = G["kind"], G["sfid"], G["lvl"], G["dem"]
    st = np.nonzero(((kind == 1) if kerb_only else (kind != 0)) & np.isfinite(lvl))[0]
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
            if kind[u] == 0:
                upper[u] = min(upper[u], z0 + cap * d)
                lower[u] = max(lower[u], z0 - cap * d)
    free = kind == 0
    tgt = np.clip(dem, lower, upper)
    dev = np.abs(tgt - dem)
    net = free & np.isfinite(dev) & (dev > DEV_M)
    by_host = collections.Counter()
    for i in np.nonzero(net)[0]:
        by_host[G["host"][i]] += STEP_M
    lots = {}
    for f in np.unique(G["hostfid"][net & (G["host"] == "lot")]):
        m = np.nonzero(G["hostfid"] == f)[0]
        t = tgt[m]
        a, b = int(np.nanargmax(t)), int(np.nanargmin(t))
        span = float(np.linalg.norm(G["nxy"][m[a]] - G["nxy"][m[b]]))
        lots[int(f)] = round(float(t[a] - t[b]) / span, 4) if span > 1 else 0.0
    return {"thr": thr, "source_nodes": int(len(src)), "source_faces": len(groups),
            "network_m": round(float(net.sum() * STEP_M)),
            "network_by_host_m": dict(by_host), "clash_nodes_5pct": int((free & (
                lower > upper + 0.01)).sum()),
            "lots": len(lots), "lots_over_tilt": sum(v > LOT_TILT for v in lots.values()),
            "lot_tilt_max": max(lots.values(), default=0.0)}


def _in_site(G, nodes, site, R: Read) -> bool:
    c = R.toxy(np.array([site[0]]), np.array([site[1]]))[0]
    return bool((np.linalg.norm(G["nxy"][nodes] - c, axis=1) <= site[2]).any())


def _summ(rows, site) -> dict:
    rs = [r for r in rows if site is None or site in r["sites"]]
    s = {"reaches": len(rs)}
    for sub, sel in (("all", rs), ("off3", [r for r in rs if abs(r["dz"]) > 3.0]),
                     ("off495", [r for r in rs if abs(r["dz"]) > 4.95])):
        n = len(sel)
        d = {"n": n}
        for c in ("5", "10", "20"):
            j = sum(r[c]["joinable"] for r in sel)
            d[f"join{c}"] = j
            d[f"join{c}_pct"] = round(100.0 * j / n, 1) if n else None
        d["no_free_route"] = sum(not r["free_route"] for r in sel)
        d["edge_first_unjoined20"] = sum(r["edge_first"] and not r["20"]["joinable"]
                                         for r in sel)
        s[sub] = d
    return s


def _pair_kind(pm, rig, a: int, b: int) -> str:
    """``intra`` (two levels of one pad / held block), ``pad-pad``,
    ``pad-airside`` or ``airside-airside`` (structures as airside)."""
    fa, fb = pm.faces[a], pm.faces[b]
    if a in rig and b in rig:
        return "intra" if _base(str(fa.ref)) == _base(str(fb.ref)) else "pad-pad"
    if a in rig or b in rig:
        return "pad-airside"
    return "airside-airside"


def _conflicts(rows, sites, pm, rig) -> dict:
    out = {}
    for c in ("10", "20"):
        pairs, by_site = {}, collections.defaultdict(set)
        for r in rows:
            for j in r[c]["conflicts"]:
                p = tuple(sorted((r["face"], j)))
                pairs[p] = _pair_kind(pm, rig, *p)
                for s in r["sites"]:
                    by_site[s].add(p)
        out[c] = {"pairs": len(pairs), "by_kind": dict(collections.Counter(pairs.values())),
                  **{k: {"pairs": len(by_site.get(k, ())), "by_kind": dict(collections.Counter(
                      pairs[p] for p in by_site.get(k, ())))} for k in sites}}
    return out


def run(pkl: str, sites: dict, thrs: list, osm_root: str, kinds=ALL_KINDS,
        reach_m: float = REACH_M) -> dict:
    R = Read(pkl)
    G = build(R, osm_root, kinds, reach_m)
    pm, rig = R.pm, G["rig"]
    out = {"icao": R.icao, "by_source": R.gs.get("by_source"),
           "classes": R.gs.get("classes"),
           "rigid_faces": dict(collections.Counter(rig.values())),
           "held_blocks": sorted((getattr(pm.registries, "held", None) or {}).keys()),
           "road_lines": G["n_lines"], "route_m": int(G["inside"].sum() * STEP_M),
           "contacts": {k: int((G["kind"] == i).sum()) for i, k in
                        enumerate(("free", "kerb", "airside", "structure"))}}
    rows = []
    for rc in reaches(G):
        f = pm.faces[int(G["sfid"][rc[0]])]
        zr = float(np.nanmedian(G["lvl"][rc]))
        t = kerb_table(G, rc, zr)
        la, lo = R.toll(G["nxy"][rc].mean(0)[None, :])[0]
        t.update(face=int(f.id), ref=str(f.ref), kind=rig.get(int(f.id)), z=round(zr, 2),
                 lat=round(float(la), 7), lon=round(float(lo), 7),
                 sites=[k for k, s in sites.items() if _in_site(G, rc, s, R)])
        rows.append(t)
    out["connectors"] = connectors(R.records, R.gs.get("seats", ()))
    out["reaches"] = rows
    out["summary"] = {"all": _summ(rows, None), **{k: _summ(rows, k) for k in sites}}
    for thr in thrs:
        out[f"network_{thr}"] = network(G, thr)
        out[f"network_kerb_{thr}"] = network(G, thr, kerb_only=True)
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
    ap.add_argument("--rigid", default=",".join(ALL_KINDS),
                    help="the rigid pad kinds (comma list of %s)" % ", ".join(ALL_KINDS))
    ap.add_argument("--reach", type=float, default=REACH_M)
    a = ap.parse_args(argv)
    import O4_File_Names as FNAMES
    sites = dict(_site(s) for s in a.site)
    rep = run(a.pkl, sites, a.thr or [3.0, 4.95], FNAMES.OSM_dir,
              tuple(k for k in a.rigid.split(",") if k), a.reach)
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1, default=str))
    print(json.dumps({k: v for k, v in rep.items() if k != "reaches"}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

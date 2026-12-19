"""THE GROUP BLOCKS PROBE (spec ``docs/specs/group-relative-heights-architecture-20261217.md``
§2, §4, step S1; promoted by lane lgroupheights from the spec scout's ``reg.py`` / ``seam3d.py``
/ ``floors.py`` / ``dem3.py``, read here on the ENGINE's placed solid geometry, never the pack's
CSV).  Measures, changes nothing.

    venv/bin/python tools/group_blocks_probe.py SRC GID [--pairs] [--block NAME=RE[,RE..] ...]
        [--raster NAME=TIF[:TIF..] ...] [--dump OUT.pkl] [--json OUT.json]

``SRC`` is a capture (``v2_solve_replay --capture``; its replay prelude is run ``--from
classify``, minutes) or a ``--dump`` of one (seconds).  ``GID`` a seat group
(``group_routing.seat_groups``).  It prints:

* the group's NODES: one per AGL anchor family (the partition's unit), one per
  ``OBJECT_MSL`` row (its MSL elevation from ``airport.dsf_objects``), with part area,
  authored lift, ``zero_y`` and ``P``;
* ``--pairs``: every plan-near node pair's two readings -- EDGE (horizontal faces
  coplanar where they meet edge to edge, not stacked: modes of ``origin_B - origin_A``,
  the top mode's dominance over the next) and REG (solid vertices coincident in plan
  within 3 cm: modes of ``origin_A - origin_B``, the top mode's share of the matched
  vertices);
* ``--block``: forced blocks (models whose name matches): the block's ground line
  (y 0, the AGL rows' declared ground) and its ground G on the production DEM and on
  every ``--raster`` (median under the ground-line faces), its share of ground-line
  faces within 1 m of the airside pavement, its levels a storey or more up and its MAIN
  upper floor (most face area); then, against the FIRST block, the step candidates
  ``{0, main upper floor}``, the ground's choice and margin per raster, and the FILES'
  choice (an airside block's ground line on a landside block's main upper floor)."""
from __future__ import annotations

import os as _os
import sys as _sys

_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                                  "src"))
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))

# The console is UTF-8 before anything prints (#171, #125): ONE derivation
# site, ``src/O4_Console_Encoding.py``.  Twin: ``tests/test_console_encoding.py``.
import O4_Console_Encoding as _o4console  # noqa: E402, I001

_o4console.configure_console_streams()

import argparse  # noqa: E402
import collections  # noqa: E402
import itertools  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import pickle  # noqa: E402
import re  # noqa: E402

import numpy as np  # noqa: E402

S = 0.5          # face sample spacing (m)
BIN = 0.25       # height bin (``underside_levels.LEVEL_DZ``)
STOREY = 3.0     # ``[building_pad] low_level_min_step_m``
EPS = 0.03       # vertex coincidence in plan (m)


def face_samples(t: np.ndarray, ny_min: float = 0.97) -> tuple[np.ndarray, np.ndarray]:
    """``(points (k, 3), area per point)`` of the horizontal faces of triangles ``t``
    ``(n, 3, 3)`` east/north/y, sampled every :data:`S` m (one point per 0.5 m cell
    and 5 cm of height)."""
    d1, d2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    n = np.cross(d1, d2)
    ar = np.linalg.norm(n, axis=1) / 2
    ok = ar > 1e-4
    t, n, ar = t[ok], n[ok], ar[ok]
    hz = np.abs(n[:, 2]) / (2 * ar) > ny_min
    out = []
    for tr in t[hz]:
        e = max(np.linalg.norm(tr[1] - tr[0]), np.linalg.norm(tr[2] - tr[0]),
                np.linalg.norm(tr[2] - tr[1]))
        k = min(60, max(1, int(math.ceil(e / S))))
        u, v = np.meshgrid(np.arange(k + 1), np.arange(k + 1))
        m = (u + v) <= k
        out.append(tr[0] + np.outer(u[m] / k, tr[1] - tr[0]) + np.outer(v[m] / k, tr[2] - tr[0]))
    if not out:
        return np.zeros((0, 3)), np.zeros(0)
    p = np.vstack(out)
    key = np.round(np.column_stack((p[:, 0] / S, p[:, 1] / S, p[:, 2] / 0.05))).astype(np.int64)
    _, ix = np.unique(key, axis=0, return_index=True)
    return p[ix], np.full(len(ix), float(ar[hz].sum()) / max(len(ix), 1))


def edge_reading(a: np.ndarray, b: np.ndarray) -> tuple[int, collections.Counter]:
    """EDGE: ``(samples of a near b, Counter of origin_b - origin_a)`` over a's face
    samples with a b sample within 0.75 m in plan and none within 0.3 m (they meet edge to
    edge; stacked floors are left out)."""
    from scipy.spatial import cKDTree
    ta, tb = cKDTree(a[:, :2]), cKDTree(b[:, :2])
    near, over = ta.query_ball_tree(tb, 0.75), ta.query_ball_tree(tb, 0.3)
    edge: collections.Counter = collections.Counter()
    n = 0
    for i, bs in enumerate(near):
        if not bs:
            continue
        n += 1
        if not over[i]:
            for d in {round((a[i, 2] - b[j, 2]) / BIN) * BIN for j in bs}:
                edge[d] += 1
    return n, edge


def reg_reading(a: np.ndarray, b: np.ndarray) -> tuple[int, collections.Counter]:
    """REG: ``(vertices of a matched, Counter of origin_a - origin_b)`` over vertex pairs
    coincident in plan within :data:`EPS` (0.05 m bins)."""
    from scipy.spatial import cKDTree
    pr = cKDTree(a[:, :2]).query_ball_tree(cKDTree(b[:, :2]), EPS)
    best: collections.Counter = collections.Counter()
    n = 0
    for i, bs in enumerate(pr):
        if bs:
            n += 1
            for d in {round((b[j, 2] - a[i, 2]) * 20) / 20 for j in bs}:
                best[d] += 1
    return n, best


def dominance(c: collections.Counter) -> float:
    """The top mode's count over the runner-up's (``inf`` with one mode, 0 with none)."""
    top = c.most_common(2)
    if not top:
        return 0.0
    return float("inf") if len(top) < 2 else top[0][1] / max(top[1][1], 1)


def levels(points: np.ndarray, w: np.ndarray, min_m2: float) -> list[tuple[float, float]]:
    """``(y, face area)`` per :data:`BIN` of height holding at least ``min_m2``."""
    h: collections.Counter = collections.Counter()
    for y, a in zip(np.round(points[:, 2] / BIN) * BIN, w, strict=True):
        h[float(y)] += float(a)
    return sorted((y, a) for y, a in h.items() if a >= min_m2)


def choose(want: float, cands: list[float], margin_m: float) -> tuple[float, float, bool]:
    """``(candidate nearest want, its margin over the runner-up, margin >= margin_m)``."""
    d = sorted((abs(want - c), c) for c in cands)
    m = d[1][0] - d[0][0] if len(d) > 1 else float("inf")
    return d[0][1], m, m >= margin_m


def _name(member) -> str:
    s = str(getattr(member, "authored_path", "") or getattr(member, "resource", "")).split("/")[-1]
    return re.sub(r"_[0-9a-f]{32}.*$", "", s)[:40]


class _Group:
    """One seat group's nodes and their placed solid geometry."""

    def __init__(self, airport, law, gid: int) -> None:
        from auto_patch_v2.airport import frame_entry as _fe
        from auto_patch_v2.airport import group_frame as _gf
        from auto_patch_v2.airport.group_routing import seat_groups
        from auto_patch_v2.airport.obj8 import ResourceCache
        groups = seat_groups(airport, law)[0]
        self.airport, self.law = airport, law
        self.cache = ResourceCache(law.tables.structures.basin.min_solid_thickness_m,
                                   _fe.quantum(law))
        self.to_xy = airport.frame.entry()
        p_of, _u = _gf.pid_p(airport)
        msl = {str(o.id): float(o.y_offset_m) for o in getattr(airport, "dsf_objects", ()) or ()
               if o.kind == "OBJECT_MSL"}
        self.nodes: dict = collections.defaultdict(list)
        self.info: dict = {}
        for ui, u in enumerate(airport.partition.units):
            for m in u.members:
                for p in m.parts:
                    if groups.get(int(p.pid)) != gid:
                        continue
                    k = ("msl", str(m.id)) if str(m.id) in msl else ("unit", ui)
                    self.nodes[k].append((u, m, p))
                    i = self.info.setdefault(k, {"name": _name(m), "area": 0.0,
                                                 "agl": float(u.agl_m or 0.0),
                                                 "zero_y": float(m.zero_y or 0.0),
                                                 "P": round(p_of[int(p.pid)], 3),
                                                 "msl": msl.get(str(m.id))})
                    i["area"] += float(p.area_m2)

    def _members(self, k):
        seen = {}
        for _u, m, _p in self.nodes[k]:
            if m.origin is not None:
                seen.setdefault(m.id, m)
        return seen.values()

    def triangles(self, k) -> list[np.ndarray]:
        """The node's members' whole solid triangles, placed (east, north, file y)."""
        from auto_patch_v2.geom.place_matrix import anchor_at, place
        out = []
        for m in self._members(k):
            g = self.cache.geometry(m.authored_path)
            if g is None or not len(g.solid):
                continue
            v = g.vertices[np.asarray(g.solid, int)]
            at = anchor_at(self.to_xy, float(m.origin[0]), float(m.origin[1]))
            t = np.empty_like(v, dtype=float)
            t[:, :, 0], t[:, :, 1] = place(at, float(m.heading_deg), v[:, :, 0], v[:, :, 2])
            t[:, :, 2] = v[:, :, 1]
            out.append(t)
        return out

    def faces(self, keys) -> tuple[np.ndarray, np.ndarray]:
        got = [face_samples(t) for k in keys for t in self.triangles(k)]
        if not got:
            return np.zeros((0, 3)), np.zeros(0)
        return np.vstack([g[0] for g in got]), np.concatenate([g[1] for g in got])

    def vertices(self, k) -> np.ndarray:
        ts = self.triangles(k)
        if not ts:
            return np.zeros((0, 3))
        v = np.vstack([t.reshape(-1, 3) for t in ts])
        return np.unique(np.round(v / 0.01).astype(np.int64), axis=0) * 0.01


def _near_boxes(pts: dict) -> list[tuple]:
    box = {k: (p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max())
           for k, p in pts.items() if len(p)}
    return [(a, b) for a, b in itertools.combinations(sorted(box, key=str), 2)
            if not (box[a][2] < box[b][0] - 1 or box[b][2] < box[a][0] - 1
                    or box[a][3] < box[b][1] - 1 or box[b][3] < box[a][1] - 1)]


def pairs(gr: _Group) -> list[dict]:
    """EDGE and REG readings of every plan-near node pair (module doc)."""
    faces = {k: gr.faces([k])[0] for k in gr.nodes}
    verts = {k: gr.vertices(k) for k in gr.nodes}
    out = []
    for a, b in _near_boxes(faces):
        n, edge = edge_reading(faces[a], faces[b])
        nr, reg = (reg_reading(verts[a], verts[b]) if len(verts[a]) and len(verts[b])
                   else (0, collections.Counter()))
        if n < 20 and nr < 12:
            continue
        out.append({"a": gr.info[a]["name"], "b": gr.info[b]["name"], "edge_n": n,
                    "edge": edge.most_common(4), "edge_dom": round(dominance(edge), 2),
                    "reg_n": nr, "reg": reg.most_common(4),
                    "reg_share": round(max(reg.values()) / nr, 3) if nr else 0.0})
    return out


def _rasters(specs: list[str], inv) -> dict:
    from osgeo import gdal
    gdal.UseExceptions()
    out = {}
    for spec in specs:
        name, _s, paths = spec.partition("=")
        rs = []
        for pth in paths.split(":"):
            ds = gdal.Open(pth)
            a = ds.GetRasterBand(1).ReadAsArray().astype(float)
            a[a <= -1000] = np.nan
            rs.append((ds.GetGeoTransform(), a))

        def z(e, n, rs=rs):
            ll = [inv(float(x), float(y)) for x, y in zip(e, n, strict=True)]
            lat = np.array([q[0] for q in ll])
            lon = np.array([q[1] for q in ll])
            res = np.full(len(lon), np.nan)
            for gt, a in rs:
                c = (lon - gt[0]) / gt[1] - 0.5
                r = (lat - gt[3]) / gt[5] - 0.5
                c0, r0 = np.floor(c).astype(int), np.floor(r).astype(int)
                fc, fr = c - c0, r - r0
                ok = (r0 >= 0) & (r0 < a.shape[0] - 1) & (c0 >= 0) & (c0 < a.shape[1] - 1) \
                    & np.isnan(res)
                r1, c1, f1, g1 = r0[ok], c0[ok], fr[ok], fc[ok]
                res[ok] = (a[r1, c1] * (1 - f1) * (1 - g1) + a[r1, c1 + 1] * (1 - f1) * g1
                           + a[r1 + 1, c1] * f1 * (1 - g1) + a[r1 + 1, c1 + 1] * f1 * g1)
            return res
        out[name] = z
    return out


def _block(gr: _Group, res: str, dems: dict, near, min_m2: float) -> dict:
    pats = [re.compile(r) for r in res.split(",")]
    keys = [k for k in gr.nodes if any(p.search(gr.info[k]["name"]) for p in pats)]
    pts, w = gr.faces(keys)
    sel = np.nonzero(np.abs(pts[:, 2]) <= 0.6)[0] if len(pts) else np.zeros(0, int)
    sel = sel[:: max(1, len(sel) // 600)]
    up = [(y, a) for y, a in (levels(pts, w, min_m2) if len(pts) else []) if y >= STOREY]
    with np.errstate(all="ignore"):
        g = {k: (round(float(np.nanmedian(f(pts[sel, 0], pts[sel, 1]))), 2) if len(sel) else None)
             for k, f in dems.items()}
    return {"nodes": [gr.info[k]["name"] for k in keys], "G": g,
            "airside": round(float(np.mean(near(pts[sel, 0], pts[sel, 1]))), 3) if len(sel)
            else 0.0,
            "main_upper": max(up, key=lambda t: t[1])[0] if up else None, "levels_up": up[:40]}


def blocks(gr: _Group, specs: list[str], rasters: list[str], margin_m: float = 1.0) -> dict:
    """The forced blocks' ground, airside share and levels, and each block's step against
    the first one (module doc)."""
    from auto_patch_v2.airport.group_perimeter import airside_near
    ap = gr.airport
    dem = getattr(ap, "dem", None)

    def prod(e, n):
        out = []
        for x, y in zip(e, n, strict=True):
            try:
                z = dem.z(float(x), float(y)) if dem is not None else None
            except Exception:
                z = None
            out.append(np.nan if z is None else z)
        return np.array(out, float)
    dems = {"prod": prod, **_rasters(rasters, ap.frame.transformers()[1])}
    near = airside_near(ap, 1.0)
    min_m2 = float(gr.law.tables.structures.building_pad.level_min_m2)
    out = {s.partition("=")[0]: _block(gr, s.partition("=")[2], dems, near, min_m2)
           for s in specs}
    names = list(out)
    if not names:
        return out
    a = out[names[0]]
    cands = [0.0] + ([a["main_upper"]] if a["main_upper"] is not None else [])
    for b in names[1:]:
        bb = out[b]
        bb["step"] = {}
        for k in dems:
            if a["G"][k] is None or bb["G"][k] is None:
                continue
            want = bb["G"][k] - a["G"][k]
            c, m, clear = choose(want, cands, margin_m)
            bb["step"][k] = {"want": round(want, 2), "choice": c, "margin": round(m, 2),
                             "ground_decides": clear}
        files = (a["main_upper"] if bb["airside"] > 0.5 >= a["airside"]
                 and a["main_upper"] is not None else 0.0)
        bb["step"]["files"] = {"choice": files}
    return out


def _load(src: str, dump: "str | None"):
    with open(src, "rb") as fh:
        cap = pickle.load(fh)
    if "pm" not in cap:                      # a --dump
        return cap["airport"], cap["law"]
    from pathlib import Path

    import v2_solve_replay as _r
    got = _r._replay_prelude(Path(src), "classify", None)
    if dump:
        with open(dump, "wb") as fh:
            pickle.dump({"airport": got["airport"], "law": got["law"]}, fh, protocol=5)
    return got["airport"], got["law"]


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("src")
    ap.add_argument("gid", type=int)
    ap.add_argument("--pairs", action="store_true")
    ap.add_argument("--block", action="append", default=[], metavar="NAME=RE[,RE..]")
    ap.add_argument("--raster", action="append", default=[], metavar="NAME=TIF[:TIF..]")
    ap.add_argument("--margin", type=float, default=1.0)
    ap.add_argument("--dump")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    airport, law = _load(a.src, a.dump)
    gr = _Group(airport, law, a.gid)
    rep: dict = {"gid": a.gid, "nodes": {str(k): v for k, v in gr.info.items()}}
    print(f"g{a.gid}: {len(gr.nodes)} node(s), {sum(len(v) for v in gr.nodes.values())} part(s)")
    for k, i in sorted(gr.info.items(), key=lambda kv: -kv[1]["area"]):
        print(f"  {str(k):28s} {i['name'][:30]:30s} {i['area']:9.0f} m2 agl {i['agl']:+.2f} "
              f"zero_y {i['zero_y']:.2f} P {i['P']:.2f}"
              + (f" msl {i['msl']:.2f}" if i["msl"] is not None else ""))
    if a.pairs:
        rep["pairs"] = pairs(gr)
        for p in sorted(rep["pairs"], key=lambda p: (p["a"], p["b"])):
            print(f"  {p['a'][:24]:24s}| {p['b'][:24]:24s} EDGE n {p['edge_n']:6d} dom "
                  f"{p['edge_dom']:5.2f} {' '.join(f'{d:+.2f}:{c}' for d, c in p['edge'])}"
                  f" | REG n {p['reg_n']:5d} share {p['reg_share']:.2f} "
                  f"{' '.join(f'{d:+.2f}:{c}' for d, c in p['reg'][:3])}")
    if a.block:
        rep["blocks"] = blocks(gr, a.block, a.raster, a.margin)
        for name, b in rep["blocks"].items():
            print(f"  block {name}: airside {b['airside']:.3f} G {b['G']} main upper "
                  f"{b['main_upper']} {b.get('step', '')}")
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(rep, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Emit (design 2.5): the solved grid as patch faces, replacing ONLY the
domain's ways.

Per domain face: the grid cells wholly inside it (``MARGIN_M`` in from its
ring, all four corners free) merged bottom-up into quadtree LEAVES while
both diagonal splits of a leaf read every grid node inside it within the
vertical tolerance (0.05 m where a road corridor runs, 0.25 m elsewhere);
each leaf is one closed way (its corners plus every neighbour leaf's corner
on its sides, so no T-junction).  The rest of the face -- the BAND between
its own ring and the leaves -- is one face per piece (its ring and holes
as closed ways of one ref, even-odd, as the emitter ships holes), carrying
the face's own ring nodes exactly: a node a standing way also carries keeps
its id and level (a weld), a node only the domain carries takes the solved
field.  Nothing outside the domain's ways is touched."""
from __future__ import annotations

import dataclasses as _dc
import json
import re

import numpy as np
import shapely

from .domain import FREE, Domain, Grid, Patch

__all__ = ["MARGIN_M", "Emitted", "emit_faces", "write_patch", "write_sidecar", "field_at"]

MARGIN_M = 0.5
TOL_ROAD_M, TOL_OPEN_M = 0.05, 0.25
MAX_LEVEL = 5


@_dc.dataclass
class Emitted:
    """New nodes ``{id: (lat, lon, z)}``, new ways ``[(ref, tags, [ids])]``,
    re-levelled domain-only nodes ``{id: z}``, counts."""
    nodes: dict
    ways: list
    relevel: dict
    stats: dict


def field_at(grid: Grid, h: np.ndarray, xy: np.ndarray) -> np.ndarray:
    """The solved field read bilinearly on the grid's defined nodes (free or
    station), else the nearest defined node."""
    from scipy.spatial import cKDTree
    f = (xy[:, 0] - grid.x0) / grid.g
    r = (xy[:, 1] - grid.y0) / grid.g
    c0 = np.clip(np.floor(f).astype(int), 0, grid.nx - 2)
    r0 = np.clip(np.floor(r).astype(int), 0, grid.ny - 2)
    fc, fr = f - c0, r - r0
    num = np.zeros(len(xy))
    den = np.zeros(len(xy))
    for dr, dc, w in ((0, 0, (1 - fc) * (1 - fr)), (0, 1, fc * (1 - fr)),
                      (1, 0, (1 - fc) * fr), (1, 1, fc * fr)):
        k = grid.idx[r0 + dr, c0 + dc]
        v = np.where(k >= 0, h[np.maximum(k, 0)], np.nan)
        ok = np.isfinite(v)
        num += np.where(ok, w * np.nan_to_num(v), 0.0)
        den += np.where(ok, w, 0.0)
    out = np.where(den > 1e-6, num / np.maximum(den, 1e-12), np.nan)
    miss = ~np.isfinite(out)
    if miss.any():
        ok = np.isfinite(h)
        tree = cKDTree(grid.xy[ok])
        _, j = tree.query(xy[miss])
        out[miss] = h[ok][j]
    return out


class _Ids:
    def __init__(self, start: int) -> None:
        self.next = start

    def take(self) -> int:
        self.next -= 1
        return self.next


def _ref(base: str, k: int) -> str:
    return (base[:-len("#collar")] + f"~e{k}#collar") if base.endswith("#collar") \
        else f"{base}~e{k}"


def _occupancy(grid: Grid, face_poly, rows, cols):
    """Cells (lower-left node index) wholly inside the face less the margin
    with four free corners; diagonal-only touches removed."""
    shr = face_poly.buffer(-MARGIN_M)
    if shr.is_empty:
        return np.zeros((len(rows) - 1, len(cols) - 1), bool)
    shapely.prepare(shr)
    sub = grid.idx[np.ix_(rows, cols)]
    fr = np.where(sub >= 0, grid.kind[np.maximum(sub, 0)] == FREE, False)
    X = grid.x0 + grid.g * cols[None, :]
    Y = grid.y0 + grid.g * rows[:, None]
    inn = shapely.contains_xy(shr, np.broadcast_to(X, fr.shape), np.broadcast_to(Y, fr.shape))
    ok = fr & inn
    occ = ok[:-1, :-1] & ok[1:, :-1] & ok[:-1, 1:] & ok[1:, 1:]
    rr, cc = np.nonzero(occ)
    if len(rr):
        boxes = shapely.box(grid.x0 + grid.g * cols[cc], grid.y0 + grid.g * rows[rr],
                            grid.x0 + grid.g * cols[cc + 1], grid.y0 + grid.g * rows[rr + 1])
        inside = shapely.contains(shr, boxes)
        occ[rr[~inside], cc[~inside]] = False
    for _ in range(50):
        a = occ[:-1, :-1] & occ[1:, 1:] & ~occ[1:, :-1] & ~occ[:-1, 1:]
        b = occ[1:, :-1] & occ[:-1, 1:] & ~occ[:-1, :-1] & ~occ[1:, 1:]
        if not (a.any() or b.any()):
            break
        ra, ca = np.nonzero(a)
        occ[ra, ca] = False
        rb, cb = np.nonzero(b)
        occ[rb + 1, cb] = False
    return occ


def _leaves(H: np.ndarray, Rm: np.ndarray, occ: np.ndarray):
    """Bottom-up quadtree merge: ``[(r, c, s)]`` in window cell units."""
    level = np.where(occ, 0, -1)
    nr, nc = occ.shape
    for k in range(1, MAX_LEVEL + 1):
        s, hs = 1 << k, 1 << (k - 1)
        merged = False
        for r in range(0, nr - s + 1, s):
            for c in range(0, nc - s + 1, s):
                blk = level[r:r + s, c:c + s]
                if blk[0, 0] != k - 1 or not (blk == k - 1).all():
                    continue
                # four children exactly (each a level k-1 leaf at its corner)
                if not all(level[r + i, c + j] == k - 1 for i in (0, hs) for j in (0, hs)):
                    continue
                if _fits(H[r:r + s + 1, c:c + s + 1],
                         TOL_ROAD_M if Rm[r:r + s + 1, c:c + s + 1].any() else TOL_OPEN_M):
                    level[r:r + s, c:c + s] = k
                    merged = True
        if not merged:
            break
    out = []
    for r in range(nr):
        for c in range(nc):
            k = level[r, c]
            if k < 0:
                continue
            s = 1 << k
            if r % s == 0 and c % s == 0 and (level[r:r + s, c:c + s] == k).all():
                out.append((r, c, s))
    return out


def _fits(B: np.ndarray, tol: float) -> bool:
    n = B.shape[0] - 1
    v, u = np.meshgrid(np.linspace(0, 1, n + 1), np.linspace(0, 1, n + 1), indexing="ij")
    z00, z10, z01, z11 = B[0, 0], B[0, n], B[n, 0], B[n, n]
    t1 = np.where(u >= v, z00 + u * (z10 - z00) + v * (z11 - z10),
                  z00 + v * (z01 - z00) + u * (z11 - z01))
    t2 = np.where(u + v <= 1, z00 + u * (z10 - z00) + v * (z01 - z00),
                  z11 + (1 - u) * (z01 - z11) + (1 - v) * (z10 - z11))
    return bool(np.abs(B - t1).max() <= tol and np.abs(B - t2).max() <= tol)


def emit_faces(patch: Patch, dom: Domain, grid: Grid, h: np.ndarray) -> Emitted:
    min_node = min(int(n) for n in patch.nodes)
    ids = _Ids(min_node)
    new_nodes: dict = {}
    lattice: dict = {}
    ways: list = []
    stats = {"leaves": 0, "bands": 0, "band_rings": 0, "new_ring_vertices": 0, "faces": 0}
    own = sorted(dom.own)
    own_xy = patch.ring_xy(own) if own else np.zeros((0, 2))
    relevel = dict(zip(own, field_at(grid, h, own_xy).tolist(), strict=False)) if own else {}

    def lattice_node(r: int, c: int) -> str:
        key = (r, c)
        if key not in lattice:
            n = grid.idx[r, c]
            nid = str(ids.take())
            lat, lon = patch.ll(grid.x0 + grid.g * c, grid.y0 + grid.g * r)
            new_nodes[nid] = (float(lat), float(lon), float(h[n]))
            lattice[key] = nid
        return lattice[key]

    for face in dom.faces.values():
        stats["faces"] += 1
        ring_ids = {}
        for ring in face.rings:
            for (x, y), n in zip(patch.ring_xy(ring).tolist(), ring, strict=False):
                ring_ids[(round(x, 6), round(y, 6))] = n
        minx, miny, maxx, maxy = face.poly.bounds
        c0 = max(0, int(np.floor((minx - grid.x0) / grid.g)))
        c1 = min(grid.nx - 1, int(np.ceil((maxx - grid.x0) / grid.g)))
        r0 = max(0, int(np.floor((miny - grid.y0) / grid.g)))
        r1 = min(grid.ny - 1, int(np.ceil((maxy - grid.y0) / grid.g)))
        rows, cols = np.arange(r0, r1 + 1), np.arange(c0, c1 + 1)
        leaves, corners = [], set()
        if len(rows) > 1 and len(cols) > 1:
            occ = _occupancy(grid, face.poly, rows, cols)
            if occ.any():
                sub = grid.idx[np.ix_(rows, cols)]
                H = np.where(sub >= 0, h[np.maximum(sub, 0)], np.nan)
                Rm = np.where(sub >= 0, grid.road[np.maximum(sub, 0)], False)
                leaves = [(r + r0, c + c0, s) for r, c, s in _leaves(H, Rm, occ)]
                for r, c, s in leaves:
                    corners.update({(r, c), (r, c + s), (r + s, c), (r + s, c + s)})
        k = 0
        for r, c, s in leaves:
            pts = [(r, c + j) for j in range(s)] + [(r + i, c + s) for i in range(s)] \
                + [(r + s, c + s - j) for j in range(s)] + [(r + s - i, c) for i in range(s)]
            ring = [lattice_node(*p) for p in pts if p in corners]
            ways.append((_ref(face.ref, k), face.tags, ring + ring[:1]))
            k += 1
        stats["leaves"] += len(leaves)
        band = face.poly
        if leaves:
            lv = np.asarray(leaves, float)
            x0, y0 = grid.x0 + grid.g * lv[:, 1], grid.y0 + grid.g * lv[:, 0]
            U = shapely.union_all(shapely.box(x0, y0, x0 + grid.g * lv[:, 2],
                                              y0 + grid.g * lv[:, 2]))
            band = face.poly.difference(U)
        for part in shapely.get_parts(band):
            if part.geom_type != "Polygon" or part.area < 1e-6:
                continue
            ref = _ref(face.ref, k)
            k += 1
            stats["bands"] += 1
            for lr in [part.exterior, *part.interiors]:
                ring = _band_ring(np.asarray(lr.coords)[:-1], grid, ring_ids, corners,
                                  lattice_node, ids, new_nodes, patch, h, stats)
                if len(ring) >= 3:
                    ways.append((ref, face.tags, ring + ring[:1]))
                    stats["band_rings"] += 1
    return Emitted(new_nodes, ways, relevel, stats)


def _band_ring(coords, grid, ring_ids, corners, lattice_node, ids, new_nodes, patch, h, stats):
    def lat_of(x, y):
        c, r = (x - grid.x0) / grid.g, (y - grid.y0) / grid.g
        rc, rr = round(c), round(r)
        if abs(c - rc) < 1e-6 and abs(r - rr) < 1e-6:
            return int(rr), int(rc)
        return None
    out = []
    n = len(coords)
    for i in range(n):
        (x, y), (x2, y2) = coords[i], coords[(i + 1) % n]
        out.append(_vertex(x, y, ring_ids, lat_of, lattice_node, ids, new_nodes, patch, grid, h,
                           stats))
        a, b = lat_of(x, y), lat_of(x2, y2)
        if a is None or b is None or (a[0] != b[0] and a[1] != b[1]):
            continue
        steps = max(abs(b[0] - a[0]), abs(b[1] - a[1]))
        dr, dc = np.sign(b[0] - a[0]), np.sign(b[1] - a[1])
        for j in range(1, steps):
            p = (int(a[0] + dr * j), int(a[1] + dc * j))
            if p in corners:
                out.append(lattice_node(*p))
    return out


def _vertex(x, y, ring_ids, lat_of, lattice_node, ids, new_nodes, patch, grid, h, stats):
    nid = ring_ids.get((round(x, 6), round(y, 6)))
    if nid is not None:
        return nid
    p = lat_of(x, y)
    if p is not None and grid.idx[p] >= 0 and np.isfinite(h[grid.idx[p]]):
        return lattice_node(*p)
    stats["new_ring_vertices"] += 1
    nid = str(ids.take())
    lat, lon = patch.ll(x, y)
    new_nodes[nid] = (float(lat), float(lon),
                      float(field_at(grid, h, np.array([[x, y]], float))[0]))
    return nid


_NODE_RE = re.compile(r"  <node id='(-?\d+)'[^>]*?(?:/>\n|>\n(?:    <tag[^\n]*\n)*  </node>\n)")
_WAY_RE = re.compile(r"  <way id='(-?\d+)'.*?</way>\n", re.S)
_ALT_RE = re.compile(r"(<tag k='alt_abs' v=')([^']*)(')")


def write_patch(patch: Patch, dom: Domain, em: Emitted, out_path: str) -> dict:
    """The control patch with the domain's ways (and the gap breaklines in
    it) replaced by ``em``; orphaned nodes dropped; nothing else touched."""
    txt = open(patch.path, encoding="utf-8").read()
    drop_w = {str(w) for f in dom.faces.values() for w in f.wids} | {str(w) for w in
                                                                     dom.drop_feature_wids}
    used = {n for _ref, _t, ring in em.ways for n in ring}
    kept_ways = []

    def way_sub(m):
        if m.group(1) in drop_w:
            return ""
        kept_ways.append(m.group(0))
        return m.group(0)
    txt = _WAY_RE.sub(way_sub, txt)
    still = set(re.findall(r"<nd ref='(-?\d+)'", "".join(kept_ways))) | used
    changed = {"relevelled": 0, "dropped_nodes": 0}

    def node_sub(m):
        nid = m.group(1)
        if nid not in still:
            changed["dropped_nodes"] += 1
            return ""
        if nid in em.relevel and nid in used and nid in dom.own:
            changed["relevelled"] += 1
            return _ALT_RE.sub(lambda a: f"{a.group(1)}{em.relevel[nid]:.3f}{a.group(3)}",
                               m.group(0))
        return m.group(0)
    txt = _NODE_RE.sub(node_sub, txt)
    nodes_xml = "".join(
        f"  <node id='{nid}' action='modify' visible='true' lat='{la:.11f}' lon='{lo:.11f}'>\n"
        f"    <tag k='alt_abs' v='{z:.3f}' />\n  </node>\n"
        for nid, (la, lo, z) in em.nodes.items())
    wmin = min(int(w) for w in re.findall(r"<way id='(-?\d+)'", txt))
    ways_xml = []
    for k, (ref, tags, ring) in enumerate(em.ways):
        t = dict(tags)
        t["ref"] = ref
        body = "".join(f"    <nd ref='{n}' />\n" for n in ring)
        body += "".join(f"    <tag k='{a}' v='{_esc(v)}' />\n" for a, v in t.items())
        ways_xml.append(f"  <way id='{wmin - 1 - k}' action='modify' visible='true'>\n{body}"
                        "  </way>\n")
    i = txt.index("  <way ")
    txt = txt[:i] + nodes_xml + txt[i:]
    j = txt.rindex("</osm>")
    txt = txt[:j] + "".join(ways_xml) + txt[j:]
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(txt)
    changed.update(new_nodes=len(em.nodes), new_ways=len(em.ways))
    return changed


def _esc(v) -> str:
    return str(v).replace("&", "&amp;").replace("'", "&apos;").replace("<", "&lt;")


def write_sidecar(src: str, out: str, dom: Domain, patch: Patch, walls: list) -> dict:
    """The control's ``.axes.json`` with the domain's gap terrace joints
    (knives) replaced by the pass's generated walls (``earthwork_walls``)."""
    with open(src, encoding="utf-8") as fh:
        side = json.load(fh)
    probe = dom.region.buffer(1.0)
    shapely.prepare(probe)
    kept, gone = [], []
    for tj in side.get("terrace_joints", []) or []:
        pts = np.asarray(tj.get("points") or [], float)
        inside = False
        if len(pts):
            x, y = patch.xy(pts[:, 0], pts[:, 1])
            inside = shapely.contains_xy(probe, x, y).mean() > 0.5
        (gone if (tj.get("gap") or inside) else kept).append(tj)
    side["terrace_joints"] = kept
    side["earthwork_walls"] = walls
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(side, fh)
    return {"joints_kept": len(kept), "joints_replaced": len(gone),
            "replaced_step_sum_m": round(sum(float(t.get("step_m") or 0) for t in gone), 3),
            "replaced_step_x_len_m2": round(sum(float(t.get("step_m") or 0)
                                                * float(t.get("length_m") or 0) for t in gone), 1)}

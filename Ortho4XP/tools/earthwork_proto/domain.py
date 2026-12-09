"""The prototype's INPUT side: the control patch parsed, the E0 domain
(design 1), the grid over it (design 2), every rim node's contact type
(design 2.1), the road corridors (design 2.2) and the soft targets
(design 2.4).

The standing surface is the control patch itself: a grid node outside the
domain reads the standing face it lies on (that face's own triangulation,
the reading ``tools/patch_faces`` gives the instruments); a node no face
covers and no face stands within :data:`STANDOFF_M` of reads the production
DEM (``patch_faces.fallback_dem``) as a patch-edge weld."""
from __future__ import annotations

import dataclasses as _dc
import math
import sys
from pathlib import Path

import numpy as np
import shapely

_TOOLS = Path(__file__).resolve().parents[1]
for _p in (str(_TOOLS.parent / "src"), str(_TOOLS), str(_TOOLS / "harness")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

__all__ = ["Patch", "Face", "Domain", "Roads", "Grid", "load_patch", "build_domain",
           "load_roads", "road_corridor", "build_grid", "patch_outline", "is_domain_ref", "contact",
           "FREE", "STATION", "ABSENT", "RANK_KERB", "RANK_LANDING", "SIGMA",
           "STANDOFF_M", "M_PER_DEG"]

M_PER_DEG = 111320.0
#: a node in no face but this near one is in a stand-off gap (the
#: instruments' own stand-off, ``roadstep.py``)
STANDOFF_M = 3.0
#: the breakline features that live inside a gap face and go with it
DOMAIN_FEATURES = ("gap_interior_ring", "gap_drainage_spine")
#: contact ranks (design 2.1): who yields last
RANK_AIRSIDE, RANK_STRUCTURE, RANK_STANDING, RANK_LANDING, RANK_KERB = 1, 2, 3, 4, 5
#: pre-registered target sigmas, metres (design 2.4)
SIGMA = {"lidar": 0.15, "fine": 1.0, "coarse": 3.0}
SIGMA_PAD_PULL = 0.5
_AIRSIDE_ROLES = frozenset({
    "runway", "taxiway", "apron", "junction", "graded_strip", "stub", "primary_parallel",
    "secondary_parallel", "cross_connector", "shoulder", "blast_pad", "holding_bay",
    "stopway", "taxilane", "runway_shoulder", "taxiway_shoulder", "rapid_exit"})
_STRUCTURE_ROLES = frozenset({"tunnel_ramp", "tunnel_trench", "deck", "bridge",
                              "structure_rim", "portal"})


def is_domain_ref(ref) -> bool:
    """E0 (design 1): the late cells and the bank regions -- gap parts
    (ramp parts included), collars (run-out collars included), run-out
    banks, car lots, fill banks.  Landings, graded levels (sheets, strips)
    and everything else stand."""
    r = str(ref or "")
    return (r.startswith("gap:") or r.endswith("#collar") or r.startswith("runout:")
            or r.startswith("carlot:") or r.startswith("fill_bank"))


def contact(role: str, ref: str) -> tuple[str, int]:
    """``(kind, rank)`` of a standing face beside the domain (design 2.1):
    kind ``weld`` or ``wall`` (wall-capable: a pad ring)."""
    r = str(ref or "")
    if role in _AIRSIDE_ROLES:
        return "weld", RANK_AIRSIDE
    if role in _STRUCTURE_ROLES:
        return "weld", RANK_STRUCTURE
    if "/landing" in r and not r.endswith(("#sheet", "#strip")):
        return "weld", RANK_LANDING
    if role == "building" and not r.endswith(("#sheet", "#strip")):
        return "wall", RANK_KERB
    return "weld", RANK_STANDING


@_dc.dataclass
class Patch:
    """The control patch: nodes ``{id: (lat, lon)}``, ``alt {id: z}``, the
    face ways, the feature ways by ``o4_feature``, and the local frame."""
    path: str
    nodes: dict
    alt: dict
    ways: list
    feats: dict
    lat0: float
    lon0: float
    kx: float

    def xy(self, lat, lon):
        lat, lon = np.asarray(lat, float), np.asarray(lon, float)
        return (lon - self.lon0) * self.kx, (lat - self.lat0) * M_PER_DEG

    def ll(self, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        return self.lat0 + y / M_PER_DEG, self.lon0 + x / self.kx

    def ring_xy(self, nids) -> np.ndarray:
        ll = np.array([self.nodes[n] for n in nids], float)
        x, y = self.xy(ll[:, 0], ll[:, 1])
        return np.stack([x, y], axis=-1)


def load_patch(path: str) -> Patch:
    """The patch through the harness parser (``check_grade._parse_osm``)."""
    from check_grade import _parse_osm
    feats: dict = {}
    nodes, ways = _parse_osm(Path(path), feature_out=feats)
    alt: dict = {}
    for w in list(ways) + [w for ws in feats.values() for w in ws]:
        for n, e in zip(w.nids, w.elevs, strict=False):
            if e is not None:
                alt[n] = float(e)
    lats = np.array([v[0] for v in nodes.values()])
    lons = np.array([v[1] for v in nodes.values()])
    lat0, lon0 = float(lats.mean()), float(lons.mean())
    return Patch(path, nodes, alt, list(ways), feats, lat0, lon0,
                 M_PER_DEG * math.cos(math.radians(lat0)))


@_dc.dataclass
class Face:
    """One face: every closed way of one ref, even-odd."""
    ref: str
    role: str
    wids: list
    rings: list
    tags: dict
    poly: object


def _faces_by_ref(patch: Patch, ways) -> dict:
    groups: dict = {}
    for w in ways:
        ids = [n for n in w.nids if n in patch.nodes]
        if len(ids) < 4 or ids[0] != ids[-1]:
            continue
        groups.setdefault(w.ref or f"#{w.wid}", []).append((w, ids))
    out = {}
    for ref, rings in groups.items():
        poly = None
        for _w, ids in rings:
            p = shapely.make_valid(shapely.Polygon(patch.ring_xy(ids)))
            poly = p if poly is None else shapely.symmetric_difference(poly, p)
        poly = shapely.make_valid(poly)
        if poly.is_empty or poly.area < 1e-3:
            continue
        w0 = rings[0][0]
        out[ref] = Face(ref, w0.role or w0.tags.get("o4_feature", ""),
                        [w.wid for w, _ in rings], [ids for _, ids in rings], dict(w0.tags), poly)
    return out


@_dc.dataclass
class Domain:
    """The E0 domain: its faces, the standing faces, the region (its own
    internal stand-offs closed), the ring nodes it shares with standing
    ways (welds, never moved) and those it alone carries."""
    faces: dict
    standing: dict
    region: object
    shared: frozenset
    own: frozenset
    drop_feature_wids: frozenset


def build_domain(patch: Patch, close_m: float = STANDOFF_M) -> Domain:
    dom_ways = [w for w in patch.ways if is_domain_ref(w.ref)]
    std_ways = [w for w in patch.ways if not is_domain_ref(w.ref)]
    faces = _faces_by_ref(patch, dom_ways)
    standing = _faces_by_ref(patch, std_ways + patch.feats.get("structure_rim", []))
    union = shapely.union_all([f.poly for f in faces.values()])
    std_near = [f.poly for f in standing.values() if f.poly.distance(union) < close_m]
    std_union = shapely.union_all(std_near) if std_near else shapely.Polygon()
    closed = union.buffer(0.5 * close_m, join_style="mitre").buffer(-0.5 * close_m,
                                                                    join_style="mitre")
    region = shapely.make_valid(shapely.union(shapely.make_valid(closed).difference(std_union),
                                              union))
    dn = {n for f in faces.values() for ring in f.rings for n in ring}
    sn = {n for w in std_ways for n in w.nids}
    probe = region.buffer(0.5)
    shapely.prepare(probe)
    drop = set()
    for feat in DOMAIN_FEATURES:
        for w in patch.feats.get(feat, []):
            ids = [n for n in w.nids if n in patch.nodes]
            if ids and shapely.contains_xy(probe, *patch.ring_xy(ids).T).mean() > 0.5:
                drop.add(w.wid)
    for ws in patch.feats.values():
        for w in ws:
            if w.wid not in drop:
                sn.update(w.nids)
    return Domain(faces, standing, region, frozenset(dn & sn), frozenset(dn - sn),
                  frozenset(drop))


# ---------------------------------------------------------------- roads


@_dc.dataclass
class Roads:
    """The mapped road lines as segments with their ribbon half-widths."""
    segs: np.ndarray
    half: np.ndarray
    way: np.ndarray
    lines: list


def load_roads(patch: Patch, law, osm_root: str, radius_m: float) -> Roads:
    """The mapped vehicle roads the instrument reads (``drawn_roads.road_lines``:
    the road feeds, bridges and tunnels left out), with the ribbon's own
    half-width (``airport/road_ways.ribbon_half_width_m``)."""
    from auto_patch_v2.airport.deck_signature import is_bridge_way
    from auto_patch_v2.airport.osm import ROAD_FEEDS, load_feed
    from auto_patch_v2.airport.road_ways import ribbon_half_width_m
    from auto_patch_v2.classify.rules import load_rules
    kinds = set(load_rules().osm_roads.ribbon_highways)
    rad = (radius_m + 200.0) / M_PER_DEG / max(0.2, math.cos(math.radians(patch.lat0)))
    segs, half, way, lines, seen = [], [], [], [], set()
    for feed in ROAD_FEEDS:
        for w in load_feed(osm_root, feed, patch.lat0, patch.lon0, rad).ways:
            tags = dict(w.tags or {})
            if w.id in seen or is_bridge_way(tags) or tags.get("highway") not in kinds:
                continue
            if tags.get("tunnel", "no") not in ("no", ""):
                continue
            seen.add(w.id)
            pts = np.array([tuple(p) for p in w.points], float)
            if len(pts) < 2:
                continue
            x, y = patch.xy(pts[:, 0], pts[:, 1])
            xy = np.stack([x, y], axis=-1)
            lines.append((w.id, tags.get("highway"), xy))
            hw = ribbon_half_width_m(tags, law)
            for a, b in zip(xy[:-1], xy[1:], strict=False):
                segs.append((a, b))
                half.append(hw)
                way.append(w.id)
    return Roads(np.asarray(segs, float).reshape(-1, 2, 2), np.asarray(half, float),
                 np.asarray(way), lines)


def road_corridor(roads: Roads, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(in_corridor (n,), tangent (n, 2))``: the point lies within its
    nearest mapped road's half-width; that segment's unit tangent."""
    n = len(xy)
    inside, tan = np.zeros(n, bool), np.zeros((n, 2))
    if not len(roads.segs):
        return inside, tan
    tree = shapely.STRtree(shapely.linestrings(roads.segs))
    (pi, si), dist = tree.query_nearest(shapely.points(xy), max_distance=float(roads.half.max()),
                                        return_distance=True, all_matches=False)
    ok = dist <= roads.half[si]
    pi, si = pi[ok], si[ok]
    inside[pi] = True
    d = roads.segs[si, 1] - roads.segs[si, 0]
    tan[pi] = d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
    return inside, tan


# ---------------------------------------------------------------- grid


FREE, STATION, ABSENT = 0, 1, -1


@_dc.dataclass
class Grid:
    """The grid: ``idx`` (ny, nx) node index or -1; per node its plan
    point, (row, col), kind, station level and rank, the standing face it
    read, the road corridor and tangent, the soft target and its sigma,
    and whether it is a wall-capable pad ring (never a station)."""
    g: float
    x0: float
    y0: float
    nx: int
    ny: int
    idx: np.ndarray
    xy: np.ndarray
    ij: np.ndarray
    kind: np.ndarray
    z: np.ndarray
    rank: np.ndarray
    src: list
    road: np.ndarray
    tan: np.ndarray
    t: np.ndarray
    sigma: np.ndarray
    wallcap: np.ndarray


def _face_triangles(patch: Patch, faces: list):
    tris, tz, owner = [], [], []
    for k, f in enumerate(faces):
        zs = {}
        for ring in f.rings:
            for (x, y), n in zip(patch.ring_xy(ring).tolist(), ring, strict=False):
                if n in patch.alt:
                    zs[(round(x, 3), round(y, 3))] = patch.alt[n]
        if not zs:
            continue
        keys, vals = np.array(list(zs.keys())), np.array(list(zs.values()))
        for part in shapely.get_parts(f.poly):
            if part.geom_type != "Polygon":
                continue
            for t in shapely.get_parts(shapely.constrained_delaunay_triangles(part)):
                c = np.asarray(t.exterior.coords[:3], float)
                zz = [zs.get((round(x, 3), round(y, 3)),
                             float(vals[np.argmin(((keys - (x, y)) ** 2).sum(1))]))
                      for x, y in c.tolist()]
                tris.append(c)
                tz.append(zz)
                owner.append(k)
    return np.asarray(tris).reshape(-1, 3, 2), np.asarray(tz).reshape(-1, 3), np.asarray(owner)


def standing_surface(patch: Patch, faces: list, xy: np.ndarray):
    """``(z, face index)`` of each point on ``faces`` (-1: on none): each
    face triangulated on its own ring nodes (constrained Delaunay, the
    instruments' reading) and read linearly."""
    z = np.full(len(xy), np.nan)
    fi = np.full(len(xy), -1)
    tris, tz, owner = _face_triangles(patch, faces)
    if not len(tris):
        return z, fi
    pi, ti = shapely.STRtree(shapely.polygons(tris)).query(shapely.points(xy),
                                                           predicate="intersects")
    a, b, c = tris[ti, 0], tris[ti, 1], tris[ti, 2]
    m00, m01 = b[:, 0] - a[:, 0], c[:, 0] - a[:, 0]
    m10, m11 = b[:, 1] - a[:, 1], c[:, 1] - a[:, 1]
    det = m00 * m11 - m01 * m10
    ok = np.abs(det) > 1e-12
    sd = np.where(ok, det, 1.0)
    px, py = xy[pi, 0] - a[:, 0], xy[pi, 1] - a[:, 1]
    u = (m11 * px - m01 * py) / sd
    v = (-m10 * px + m00 * py) / sd
    zz = tz[ti, 0] + u * (tz[ti, 1] - tz[ti, 0]) + v * (tz[ti, 2] - tz[ti, 0])
    z[pi[ok]] = zz[ok]
    fi[pi[ok]] = owner[ti[ok]]
    return z, fi


def _across_gap(patch: Patch, faces: list, xy: np.ndarray):
    """``(z, face index)`` of each point read on its nearest face, at the
    face's edge point nearest it (nudged 5 cm inside)."""
    polys = [f.poly for f in faces]
    pts = shapely.points(xy)
    (pi, fi) = shapely.STRtree(polys).query_nearest(pts, all_matches=False)
    near = np.zeros(len(xy), int)
    near[pi] = fi
    lines = shapely.shortest_line(np.asarray(polys, dtype=object)[near], pts)
    a = shapely.get_coordinates(shapely.get_point(lines, 0))
    d = a - xy
    q = a + 0.05 * d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
    return standing_surface(patch, faces, q)


def _dem_many(dem, patch: Patch, xy: np.ndarray) -> np.ndarray:
    lat, lon = patch.ll(xy[:, 0], xy[:, 1])
    return np.array([dem(float(a), float(b)) for a, b in zip(lat, lon, strict=False)])


def patch_outline(dom: Domain):
    """The patch's outer outline (every face, 5 m gaps closed): a DEM point
    inside it is a patch HOLE, outside it the patch edge."""
    allf = shapely.union_all([f.poly for f in [*dom.standing.values(), *dom.faces.values()]])
    big = max(shapely.get_parts(allf.buffer(5.0).buffer(-5.0)), key=lambda q: q.area)
    return shapely.Polygon(big.exterior)


def build_grid(patch: Patch, dom: Domain, roads: Roads, g: float, dem, dem_class: str,
               storey_m: float, holes_free: bool = False) -> Grid:
    """The grid (design 2): nodes inside the domain FREE; the ring one cell
    outside it a STATION (design 2.1) read on the standing surface, else
    ABSENT (a wall-capable pad ring off every road, a stand-off gap; with
    ``holes_free`` a patch hole's rim, the diagnostic arm)."""
    from scipy import ndimage
    minx, miny, maxx, maxy = dom.region.bounds
    x0, y0 = math.floor(minx / g) * g - 2 * g, math.floor(miny / g) * g - 2 * g
    nx, ny = int(math.ceil((maxx - x0) / g)) + 3, int(math.ceil((maxy - y0) / g)) + 3
    X, Y = np.meshgrid(x0 + g * np.arange(nx), y0 + g * np.arange(ny))
    shapely.prepare(dom.region)
    inside = shapely.contains_xy(dom.region, X, Y)
    ring = ndimage.binary_dilation(inside, structure=np.ones((3, 3), bool)) & ~inside
    ii, jj = np.nonzero(inside | ring)
    idx = np.full((ny, nx), -1, int)
    idx[ii, jj] = np.arange(len(ii))
    xy = np.stack([X[ii, jj], Y[ii, jj]], axis=-1)
    n_all = len(ii)
    kind = np.where(inside[ii, jj], FREE, STATION)
    z, rank = np.full(n_all, np.nan), np.zeros(n_all, int)
    src, wallcap = [""] * n_all, np.zeros(n_all, bool)
    road, tan = road_corridor(roads, xy)
    ext = np.nonzero(kind == STATION)[0]
    std_near = [f for f in dom.standing.values()
                if f.poly.distance(dom.region) < 2 * g + STANDOFF_M]
    sz, sf = standing_surface(patch, std_near, xy[ext])
    nof = ext[sf < 0]
    if len(nof):
        far = np.ones(len(nof), bool)
        if std_near:
            hit, _ = shapely.STRtree([f.poly for f in std_near]).query(
                shapely.points(xy[nof]), predicate="dwithin", distance=STANDOFF_M)
            far[np.unique(hit)] = False
        dz = _dem_many(dem, patch, xy[nof])
        weld = far & (dz == dz)
        if holes_free:
            out = patch_outline(dom).buffer(-2.0 * g)
            weld &= ~shapely.contains_xy(out, xy[nof, 0], xy[nof, 1])
        z[nof[weld]], rank[nof[weld]] = dz[weld], RANK_AIRSIDE
        for n in nof[weld]:
            src[n] = "DEM"
        kind[nof[~weld]] = ABSENT
        # a node in a stand-off gap reads its nearest standing face AT that
        # face's edge (the instruments' ``across_gap`` reading), and takes
        # that face's contact
        gap = np.nonzero(~far)[0]
        if len(gap):
            gz, gf = _across_gap(patch, std_near, xy[nof[gap]])
            ok = gf >= 0
            pos = np.searchsorted(ext, nof[gap[ok]])
            sz[pos], sf[pos] = gz[ok], gf[ok]
            kind[nof[gap[ok]]] = STATION
    for k, n in enumerate(ext):
        if sf[k] < 0:
            continue
        f = std_near[sf[k]]
        what, rk = contact(f.role, f.ref)
        src[n] = f.ref
        if what == "wall" and not road[n]:
            kind[n], wallcap[n], z[n] = ABSENT, True, sz[k]
            continue
        z[n], rank[n] = sz[k], rk
    t, sigma = np.full(n_all, np.nan), np.full(n_all, np.nan)
    fr = np.nonzero(kind == FREE)[0]
    dz = _dem_many(dem, patch, xy[fr])
    ok = dz == dz
    t[fr[ok]], sigma[fr[ok]] = dz[ok], SIGMA[dem_class]
    _pad_pull(ii, jj, wallcap, z, fr, t, sigma, (ny, nx), storey_m)
    z[wallcap] = np.nan
    return Grid(g, x0, y0, nx, ny, idx, xy, np.stack([ii, jj], axis=-1), kind, z, rank,
                src, road, tan, t, sigma, wallcap)


def _pad_pull(ii, jj, wallcap, z, fr, t, sigma, shape, storey_m: float) -> None:
    """Design 2.4: the first two cells off a wall-capable ring whose level
    stands within one storey of the DEM are pulled to it (sigma 0.5 m)."""
    from scipy import ndimage
    wc = np.zeros(shape, bool)
    wi = np.nonzero(wallcap)[0]
    wc[ii[wi], jj[wi]] = True
    zpad = np.full(shape, np.nan)
    zpad[ii[wi], jj[wi]] = z[wi]
    dist, (ri, ci) = ndimage.distance_transform_edt(~wc, return_indices=True)
    r, c = ii[fr], jj[fr]
    near = dist[r, c] <= 2.0 * math.sqrt(2.0) + 1e-6
    zp = zpad[ri[r, c], ci[r, c]]
    pull = near & (zp == zp) & (t[fr] == t[fr]) & (np.abs(zp - t[fr]) <= storey_m)
    t[fr[pull]], sigma[fr[pull]] = zp[pull], SIGMA_PAD_PULL

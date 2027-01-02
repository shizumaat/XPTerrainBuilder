"""THE PACK'S OWN ORTHO4XP PATCH IS A WITNESS FOR DECK AND TRENCH LEVELS
(owner RULINGS 2026-11-18f (1): "if there's a custom mesh available,
checking how the author cut it is very helpful"; amends 2026-08-26's "a
pack-shipped mesh patch ... is ground truth for VALIDATING the derived ring,
never a required input"; #2157 KRDU, part C).

A pack may ship the Ortho4XP patch its author built the tile with
(``<pack>/Ortho4XP/Patches/<10 deg>/<tile>/*.patch.osm`` or
``<pack>/Patches/...``).  Its closed ways carry the author's levels:

* ``altitude=Z`` -- a flat PAD at ``Z`` (a trench floor, an airfield
  plateau);
* ``altitude_high=H altitude_low=L`` on a closed five-node way -- a RAMP
  from the short side ``nodes[1:3]`` at ``L`` to the short side
  ``nodes[3], nodes[0]`` at ``H``, linear between them (the reading
  ``O4_Vector_Map`` builds the mesh from).

The patch is READ, never applied: a witness answers what level the author
built at a point (:func:`level_at`), and the readers that consult it compare
or borrow RELATIVE levels -- an author's world may stand metres off this
build's DEM (KRDU: the pack's flat 119 airfield against a 113-124 m lidar
ground).  Nothing here names a pack, a resource or an airport.

Where the pack ships no height file the same patch is its author's GROUND, as
``msfs_terrain.geojson`` would state it (:func:`ground_shapes`; issue #2465).
"""
from __future__ import annotations

import glob
import hashlib
import math
import os
import typing as _t
import xml.etree.ElementTree as _ET

import numpy as np
import shapely

from ..geom.authored_ground import Shape, on_triangles
from ..geom.parts import hole_free_parts, line_parts, polygon_parts_with_area
from .file_hash import sha256_file

__all__ = ["Pad", "patch_files", "read_pads", "level_at", "pack_pads", "files_in", "digest",
           "ground_shapes"]

LL = tuple[float, float]


class Pad(_t.NamedTuple):
    """One closed patch way: its ring ``(lat, lon)`` and its level -- flat
    (``low == high``, ``ramp`` empty) or a ramp from the ``low`` short side
    to the ``high`` one (``ramp = (low side midpoint, high side midpoint)``)."""

    way_id: str
    ring: tuple[LL, ...]
    low: float
    high: float
    ramp: tuple[LL, ...] = ()


def _tile_dir(lat: int, lon: int) -> str:
    def f(v: int, w: int) -> str:
        return f"{v:+0{w}d}"
    return os.path.join(f(int(math.floor(lat / 10.0)) * 10, 3)
                        + f(int(math.floor(lon / 10.0)) * 10, 4),
                        f(lat, 3) + f(lon, 4))


def patch_files(pack_root: str | None, lat: int, lon: int) -> list[str]:
    """The pack's shipped patch files for tile ``(lat, lon)``, sorted."""
    if not pack_root or not os.path.isdir(pack_root):
        return []
    sub = _tile_dir(lat, lon)
    out: list[str] = []
    for base in ("Ortho4XP/Patches", "Patches"):
        out += glob.glob(os.path.join(pack_root, base, sub, "*.patch.osm"))
    return sorted(set(out))


def _float(v: str | None) -> float | None:
    try:
        return None if v is None else float(v)
    except ValueError:
        return None


#: the tags that state a height of the author's, and those that count from his terrain
_FLAT = frozenset({"altitude", "cst_alt_abs"})
_LEVELS = _FLAT | {"node_altitudes", "altitude_high"}
_RELATIVE = frozenset({"cst_alt_rel", "var_alt_rel"})


class _Way(_t.NamedTuple):
    """A closed way: its id, its nodes (the last the first), their ``(lat, lon)``, its tags."""

    way_id: str
    refs: tuple[str, ...]
    ring: tuple[LL, ...]
    tags: dict[str, str]


def _ways(path: str) -> tuple[list[_Way], dict[str, dict[str, str]]]:
    """``(the closed ways of patch ``path``, the tags of its nodes that have any)``."""
    def tags(e) -> dict[str, str]:
        return {t.get("k"): t.get("v") for t in e.iter("tag")}
    root = _ET.parse(path).getroot()
    nodes = {n.get("id"): (float(n.get("lat")), float(n.get("lon")))
             for n in root.iter("node")}
    out = []
    for w in root.iter("way"):
        refs = tuple(nd.get("ref") for nd in w.iter("nd"))
        if len(refs) >= 4 and refs[0] == refs[-1] and all(r in nodes for r in refs):
            out.append(_Way(str(w.get("id")), refs, tuple(nodes[r] for r in refs[:-1]), tags(w)))
    return out, {n.get("id"): t for n in root.iter("node") if (t := tags(n))}


def read_pads(path: str) -> list[Pad]:
    """Every closed way of patch ``path`` that states a level."""
    out: list[Pad] = []
    for w in _ways(path)[0]:
        ring, alt = w.ring, _float(w.tags.get("altitude"))
        if alt is not None:
            out.append(Pad(w.way_id, ring, alt, alt))
            continue
        hi, lo = _float(w.tags.get("altitude_high")), _float(w.tags.get("altitude_low"))
        if hi is None or lo is None or len(ring) != 4:
            continue
        low_mid = tuple((a + b) / 2.0 for a, b in zip(ring[1], ring[2], strict=True))
        high_mid = tuple((a + b) / 2.0 for a, b in zip(ring[3], ring[0], strict=True))
        out.append(Pad(w.way_id, ring, lo, hi, (low_mid, high_mid)))
    return out


def _inside(ring: _t.Sequence[LL], lat: float, lon: float) -> bool:
    hit = False
    n = len(ring)
    for i in range(n):
        (y1, x1), (y2, x2) = ring[i], ring[(i + 1) % n]
        if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def level_at(pads: _t.Sequence[Pad], lat: float, lon: float) -> float | None:
    """The author's level at ``(lat, lon)``: the pad or ramp holding the
    point (the LAST such way in file order, as the mesh builder lays later
    ways over earlier ones), or ``None`` where the patch says nothing."""
    got = None
    for p in pads:
        if not _inside(p.ring, lat, lon):
            continue
        if not p.ramp:
            got = p.low
            continue
        (la0, lo0), (la1, lo1) = p.ramp
        k = math.cos(math.radians(lat))
        vy, vx = la1 - la0, (lo1 - lo0) * k
        L2 = vx * vx + vy * vy
        s = 0.0 if L2 <= 0.0 else ((lat - la0) * vy + (lon - lo0) * k * vx) / L2
        got = p.low + min(1.0, max(0.0, s)) * (p.high - p.low)
    return got


def pack_pads(pack_root: str | None, lat: int, lon: int) -> list[Pad]:
    """Every level-stating way the pack ships for tile ``(lat, lon)``."""
    out: list[Pad] = []
    for f in patch_files(pack_root, lat, lon):
        try:
            out += read_pads(f)
        except (OSError, _ET.ParseError, ValueError, TypeError):
            continue
    return out


def deck_note(pads: _t.Sequence[Pad], plane: _t.Sequence[LL],
              ring: _t.Sequence[LL]) -> str | None:
    """THE WITNESS LINE of one two-level deck (``rebake_plan``): the
    author's level over its deck plane ``plane`` (the median of the patch
    under its vertices and centre) and the lowest pad level standing inside
    its whole ``ring`` (the trench floor the author cut), and their
    difference -- the depth the author built.  ``None`` where the patch
    says nothing under the deck."""
    if not pads or not plane:
        return None
    n = len(plane)
    pts = list(plane) + [(sum(p[0] for p in plane) / n, sum(p[1] for p in plane) / n)]
    deck = sorted(z for z in (level_at(pads, la, lo) for la, lo in pts) if z is not None)
    floors = [p.low for p in pads if not p.ramp
              and all(_inside(ring, la, lo) for la, lo in p.ring)]
    if not deck:
        return None
    d = deck[len(deck) // 2]
    if not floors:
        return f"pack patch witness: the author's level over the deck plane {d:.2f}"
    f = min(floors)
    return (f"pack patch witness: the author's level over the deck plane {d:.2f}, "
            f"its trench floor {f:.2f} ({d - f:.2f} m under; RULINGS 2026-11-18f)")


# ── the patch as the author's ground ─────────────────────────────────────

#: the grid the patch's rings are noded on (m)
_GRID_M = 0.01
#: a strip between two levels of his no wider than this is the wall he could not draw
#: upright (an Ortho4XP patch has one height per place): half of it, for the closing (m)
_HALF_STRIP_M = 1.0
#: two triangles whose heights agree this well over each other are one face (m), and the
#: step along an edge its two sides are compared at (m)
_PLANE_M, _STEP_M = 0.05, 2.0
#: a piece smaller than this is none (m2)
_LEAST_M2 = 0.1
#: folders of a pack that hold no patch, and how deep one is looked for
_ART = frozenset({"objects", "textures", "earth nav data", "plugins", "facades", "forests"})
_DEPTH = 5


class _Ring(_t.NamedTuple):
    """One closed way in frame metres with a height per point: ``tool`` as a shape of the
    format names it (``Shape.tool``)."""

    xy: np.ndarray
    z: np.ndarray
    tool: str


def files_in(pack_root: str | None) -> list[str]:
    """Every Ortho4XP patch the pack ships, wherever its author put it (sorted)."""
    out: list[str] = []
    top = os.path.normpath(pack_root) if pack_root else ""
    for at, dirs, names in os.walk(top) if top else ():
        deep = at[len(top):].count(os.sep)
        dirs[:] = [] if deep >= _DEPTH else sorted(d for d in dirs if d.lower() not in _ART)
        out += [os.path.join(at, n) for n in names
                if n.endswith(".patch.osm") and not n.endswith("_auto.patch.osm")]
    return sorted(out)


def digest(pack_root: str | None) -> str:
    """The sha256 of every patch the pack ships (16 hex; ``""``: none)."""
    files = files_in(pack_root)
    return hashlib.sha256("".join(map(sha256_file, files)).encode()).hexdigest()[:16] \
        if files else ""


def _profile(tags: _t.Mapping[str, str]) -> _t.Callable:
    """How a ramp falls from its high end (0) to its low one (1), as
    ``O4_Vector_Map.include_patches`` reads ``profile``."""
    name = tags.get("profile", "plane")
    if "tanh" in name:
        a = _float(tags.get("steepness")) or 2.0
        return lambda x: (np.tanh((x - 0.5) * a) / np.tanh(0.5 * a) + 1.0) / 2.0
    return (lambda x: 3.0 * x ** 2 - 2.0 * x ** 3) if name == "spline" else (lambda x: x)


def _heights(way: "_Way", at: _t.Mapping[str, _t.Mapping[str, str]]) -> "np.ndarray | None":
    """The height of each point of ``way`` that is no ramp; ``None`` where the author
    left one to the terrain he built on (``alt_rel`` and its like: ours is another)."""
    tags, n = way.tags, len(way.refs)
    flat = _float(tags.get("cst_alt_abs", tags.get("altitude")))
    z = np.full(n, np.nan if flat is None else flat)
    each = tags.get("node_altitudes", "").split(",")
    if flat is None and len(each) == n:
        z = np.array([q if (q := _float(e)) is not None else np.nan for e in each])
    for i, r in enumerate(way.refs):
        own = _float(at.get(r, {}).get("alt_abs"))
        z[i] = z[i] if own is None else own
    return z if np.isfinite(z).all() else None


def _ring(way: "_Way", at, to_xy) -> "_Ring | None":
    """``way`` as the mesh builder would lay it (``None``: it states no height)."""
    ll = way.ring
    xy = np.array([to_xy(lo, la) for la, lo in (*ll, ll[0])], float)
    hi, lo_ = (_float(way.tags.get(k)) for k in ("altitude_high", "altitude_low"))
    if hi is not None and lo_ is not None:
        if len(xy) != 5:
            return None
        cell = max(1.0, _float(way.tags.get("cell_size")) or 10.0)
        long = np.hypot(*(0.5 * (xy[3] + xy[0] - xy[1] - xy[2])))
        s = np.linspace(0.0, 1.0, max(1, int(long / cell)) + 2)
        z = hi - _profile(way.tags)(s) * (hi - lo_)
        side = [a + s[:, None] * (b - a) for a, b in ((xy[0], xy[1]), (xy[2], xy[3]))]
        return _Ring(np.r_[side[0], side[1], xy[:1]], np.r_[z, z[::-1], z[:1]], "ribbon")
    z = _heights(way, at)
    return None if z is None else _Ring(
        xy, z, "flatten" if np.ptp(z) == 0.0 and _FLAT & way.tags.keys() else "heightmap")


class _Piece(_t.NamedTuple):
    """One face of his ground: its plan, its triangles ``(n, 3, 3)``, the ring it is of,
    that one's tool."""

    plan: _t.Any
    tris: np.ndarray
    key: int
    tool: str


def _tris(plan, height: _t.Callable) -> np.ndarray:
    t = shapely.get_parts(shapely.constrained_delaunay_triangles(plan))
    xy = shapely.get_coordinates(t).reshape(len(t), -1, 2)[:, :3]
    return np.dstack([xy, height(xy.reshape(-1, 2)).reshape(-1, 3)])


def _faces(rings: _t.Sequence[_Ring]) -> list[_Piece]:
    """HIS GROUND AS HIS MESH HAD IT: the faces the rings cut each other into, each with
    the heights of its own corners, one that two rings share the first one's
    (``O4_Vector_Map`` keeps the height a place was given first); inside a face the mesh
    builder draws straight between them.  A ring of a face is the smallest that holds it."""
    lines = [shapely.set_precision(shapely.LineString(r.xy), _GRID_M) for r in rings]
    plans = np.array([shapely.Polygon(r.xy) for r in rings], object)
    tree, own = shapely.STRtree(lines), {}
    for r in rings:
        for p, z in zip(np.round(r.xy / _GRID_M).astype(int).tolist(), r.z.tolist(), strict=True):
            own.setdefault(tuple(p), z)
    arc = [np.r_[0.0, np.cumsum(np.hypot(*np.diff(r.xy, axis=0).T))] for r in rings]

    def height(xy: np.ndarray) -> np.ndarray:
        out = np.full(len(xy), np.nan)
        for i, p in enumerate(np.round(xy / _GRID_M).astype(int).tolist()):
            if (z := own.get(tuple(p))) is None:    # (where two rings cross, or a cut of ours)
                q = shapely.Point(xy[i])
                on = tree.query(q, predicate="dwithin", distance=2.0 * _GRID_M)
                k = int(min(on)) if len(on) else int(tree.nearest(q))
                z = float(np.interp(lines[k].project(q), arc[k], rings[k].z))
            out[i] = z
        return out
    order = np.argsort(shapely.area(plans), kind="stable")
    by, out = shapely.STRtree(plans[order]), []
    for f in shapely.get_parts(shapely.polygonize([shapely.union_all(lines, grid_size=_GRID_M)])):
        held = by.query(f.representative_point(), predicate="intersects")
        if f.area >= _LEAST_M2 and len(held):
            k = int(order[held.min()])
            out.append(_Piece(f, _tris(f, height), k, rings[k].tool))
    return out


def _joined(pieces: list[_Piece]) -> list[_Piece]:
    """``pieces`` with the faces of a mesh of his that lie in one plane as one: a triangle
    is no shape he drew."""
    k = [i for i, p in enumerate(pieces) if p.tool == "heightmap"]
    if len(k) < 2:
        return pieces
    plans = np.array([pieces[i].plan for i in k], object)
    beside: dict[int, list[int]] = {}
    for a, b in shapely.STRtree(plans).query(plans, predicate="touches").T.tolist():
        beside.setdefault(a, []).append(b)
    # (all of a face in the plane of its first, the largest: pair by pair a rolling field
    # would be one, and a shape says its heights along its edge alone)
    of, left = [], np.argsort(-shapely.area(plans), kind="stable").tolist()
    free = {*left}
    for a in left:
        if a not in free:
            continue
        free.discard(a)
        q = pieces[k[a]].tris.reshape(-1, 3)
        c = q.mean(axis=0)
        g = np.linalg.lstsq(q[:, :2] - c[:2], q[:, 2] - c[2], rcond=None)[0]
        mine = [a]
        for m in mine:                      # (grows as the face does)
            for b in beside.get(m, ()):
                q = pieces[k[b]].tris.reshape(-1, 3)
                if b in free and np.abs(c[2] + (q[:, :2] - c[:2]) @ g - q[:, 2]).max(
                        ) <= _PLANE_M and plans[m].intersection(plans[b]).length > _GRID_M:
                    free.discard(b)
                    mine.append(b)
        of.append([k[m] for m in mine])
    gone = {*k}
    return [p for i, p in enumerate(pieces) if i not in gone] + [
        _Piece(shapely.union_all([pieces[i].plan for i in m]), np.concatenate(
            [pieces[i].tris for i in m]), pieces[m[0]].key, "heightmap") for m in of]


def _upright(pieces: list[_Piece], step: float) -> list[_Piece]:
    """``pieces`` with the strips that stand for his walls, and the gaps he left between
    two rings for want of one, at the level of the upper side: the step is where the lower
    one ends."""
    plans = shapely.union_all([p.plan for p in pieces], grid_size=_GRID_M)
    shut = plans.buffer(_HALF_STRIP_M, join_style="mitre").buffer(
        -_HALF_STRIP_M, join_style="mitre").difference(plans)
    thin = [p for p in pieces if np.ptp(p.tris[:, :, 2]) >= step
            and p.plan.area <= _HALF_STRIP_M * p.plan.length]
    firm = [p for p in pieces if not any(p is q for q in thin)]
    if not firm:
        return pieces
    tree = shapely.STRtree([p.plan for p in firm])
    out = list(firm)
    for q in [p.plan for p in thin] + polygon_parts_with_area(shut, _LEAST_M2):
        near = [firm[i] for i in tree.query(q, predicate="dwithin", distance=2.0 * _GRID_M)]
        if near:
            up = max(near, key=lambda p: float(on_triangles(p.tris, shapely.get_coordinates(
                shapely.shortest_line(p.plan, q))[:1])[0]))
            out.append(_Piece(q, _tris(q, lambda xy, t=up.tris: on_triangles(t, xy)), up.key,
                              up.tool))
    return out


def _walls(pieces: _t.Sequence[_Piece], step: float, n: int) -> list[Shape]:
    """A wall in the format's own form wherever two of ``pieces`` meet ``step`` or more
    apart: at the upper one's height, its foot at the lower one's."""
    out, plans = [], np.array([p.plan for p in pieces], object)
    for a, b in shapely.STRtree(plans).query(plans, "dwithin", distance=_GRID_M).T.tolist():
        if a == b:
            continue
        low, up = pieces[a], pieces[b]
        met = shapely.line_merge(low.plan.boundary.intersection(up.plan.buffer(2.0 * _GRID_M)))
        for ln in line_parts(met):
            xy = shapely.get_coordinates(ln.segmentize(_STEP_M))
            mid = 0.5 * (xy[:-1] + xy[1:])
            on = on_triangles(up.tris, mid) - on_triangles(low.tris, mid) >= step
            d = np.diff(xy, axis=0)
            for run in np.split(np.arange(len(on)), np.flatnonzero(np.diff(on)) + 1):
                p = xy[run[0]:run[-1] + 2]
                if not on[run[0]] or np.hypot(*d[run].T).sum() <= 2.0 * _HALF_STRIP_M:
                    continue
                left = mid[run[0]] + 0.1 * np.array([-d[run[0], 1], d[run[0], 0]]) / np.hypot(
                    *d[run[0]])
                out.append(Shape(
                    "wall", 0, n + len(out), tuple(map(tuple, p.tolist())),
                    tuple(on_triangles(up.tris, p).tolist()),
                    tuple(on_triangles(low.tris, p).tolist()),
                    low="left" if low.plan.contains(shapely.Point(left)) else "right"))
    return out


def ground_shapes(files: _t.Sequence[str], to_xy: _t.Callable, ours: _t.Callable, step: float
                  ) -> tuple[tuple[Shape, ...], list[str]]:
    """``(shapes, log lines)``: what the patches ``files`` shape of this airport's ground
    (``ours`` of points ``(lon, lat)``), as the shapes ``msfs_terrain.geojson`` states
    (``airport/authored_ground``): pads, floors and, where two meet ``step`` or more apart,
    walls.  His pavement is among them: what of it is his is decided where that file's is
    (``planar/author_pads``).  The heights are his own terrain's; a structure's one height
    change takes them to ours."""
    rings, rel, far, bad = [], 0, 0, 0
    for path in files:
        ways, at = _ways(path)
        for w in ways:
            if not (_LEVELS & w.tags.keys() or any("alt_abs" in at.get(r, ()) for r in w.refs)):
                rel += bool(_RELATIVE & w.tags.keys())
                continue
            if not any(ours([(lo, la) for la, lo in w.ring])):
                far += 1
                continue
            r = _ring(w, at, to_xy)
            if r is None and not {"altitude_high", "altitude"} & w.tags.keys():
                rel += 1
            elif r is None or not shapely.Polygon(r.xy).is_valid:
                bad += 1
            else:
                rings.append(r)
    if not rings:
        return (), []
    pieces = _upright(_joined(_faces(rings)), step)
    shapes: list[Shape] = []
    for p in pieces:
        for q in hole_free_parts(p.plan, _LEAST_M2):
            xy = shapely.get_coordinates(q.exterior)[:-1]
            z = np.round(on_triangles(p.tris, xy), 3)
            shapes.append(Shape("pad" if np.ptp(z) == 0.0 else "floor", 0, len(shapes),
                                tuple(map(tuple, xy.tolist())), tuple(z.tolist()),
                                tool=p.tool, author_shape=p.key))
    walls = _walls(pieces, step, len(shapes))
    return (*shapes, *walls), [
        f"the pack's own Ortho4XP patch ({', '.join(os.path.basename(f) for f in files)}) is "
        f"read as its author's ground: {len(rings)} ring(s), {len(shapes)} shape(s), "
        f"{sum(s.polygon.area for s in shapes):.0f} m2, {sum(w.line.length for w in walls):.0f} m "
        f"of walls; left out: {far} ring(s) of another airport, {rel} at heights over his own "
        f"terrain, {bad} the mesh builder would not take"]

"""THE EXCLUSION WITNESS: is a pack's placement drawn at all (#2063)?

X-Plane draws a pack's objects unless a pack drawn ABOVE it excludes them:
a DSF header ``sim/exclude_obj west/south/east/north`` removes the objects
of every LOWER-priority pack whose placement lies in that box.  At KRNT the
Renton pack (``scenery_packs.ini`` row 857) excludes three boxes over the
Seattle pack's (row 868) aircraft and fuselage there, and the Seattle pack
in turn excludes Orbx's KSEA buildings: rows nobody sees.  Adopting and
rewriting them changes nothing the pilot sees and measures a model the
sim never draws (round 1's +7.93 m "FLOAT" was one of them).

THE RULE.  :func:`boxes_above` reads the ``sim/exclude_obj`` boxes of every
ENABLED pack above a given one in X-Plane's priority order
(``O4_Scenery_Packs.load_order``) that has a DSF for the tile -- the
PRISTINE DSF (``backup_state.pristine_dsf_path``), header only
(``O4_DSF_Header.dsf_property_pairs``; the box parse is
``O4_Overlay_Pack.exclusion_boxes``).  A header that cannot be read reads
as no exclusion: a row in doubt is treated as drawn.  A pack BELOW never
excludes this one's rows.

THE BOXES THIS PACK WRITES (owner 2026-12-25: "We need to add road
exclusions just where they would overlap with pack objects").  A road that
passes UNDER a deck or beside a wall runs into nothing (:class:`_Room`).
:func:`road_boxes` answers the ``sim/exclude_net`` boxes an airport pack's
DSF gains: where a road X-Plane draws from a LOWER pack
(:func:`_lower_roads`) runs into the plan of one of the pack's solids
(:func:`_solids`).  ``dsf_write`` asks on every write and records nothing:
the answer follows the packs enabled now.

WHAT A BOX DOES TO A ROAD.  Laminar documents that an exclusion is "a
containment test with any point in the geometric primitive" (DSF Usage in
X-Plane) and that an entity with a vertex in the zone "is deleted entirely",
one passing through with no vertex in it "is left alone" (developer blog,
2007-08).  Neither says whether a road's primitive is the whole segment,
junction to junction, or one edge of it.  So the boxes serve both: they
cover the axis over the overlap, and every segment to hide has at least one
of its own points in a box (:func:`_reach_vertices`).  A pack's own roads
are never touched: the exclusion acts on lower-priority DSFs only.
"""
from __future__ import annotations

import functools
import hashlib
import math
import os
import tempfile
import typing as _t

import numpy as np
import shapely

__all__ = ["Exclusion", "boxed", "boxes_above", "excluder_of", "road_boxes"]

#: a RAISED road, whose height no DSF states, meets a solid whose plan comes
#: this near its axis (m)
ROAD_HALF_M = 5.0
#: a solid lower over the ground than this is no obstacle: a kerb, a floor (m)
ROOM_FROM_M = 0.5
#: a ground road's room is read in stretches this long (m)
ROOM_STEP_M = 5.0
#: a placement counts from this much solid plan area (m2): a building, a
#: bridge, a wall -- no lamp, person or single car
SOLID_MIN_M2 = 12.0
#: a box reaches this far past the axis it covers (m)
BOX_PAD_M = 1.0
#: an axis is boxed in pieces while its box is wider than this on both
#: sides, and boxes are joined up to :data:`BOX_JOIN_M` a side (m)
BOX_CELL_M, BOX_JOIN_M = 12.0, 300.0
#: the free road a joined box may cover beyond what its parts did (m)
BOX_FREE_M = 1.0
#: the most boxes one DSF gains: its header must stay readable in one head
#: read (``O4_DSF_Header.HEAD_BYTES``)
BOXES_MAX = 600
#: raise when the answer's rule changes: the kept answers are then stale
_RULE = 2
_M_LAT = 111320.0
#: roads are read this far round the pack's placements (degrees)
_NEAR_DEG = 0.02

#: one exclusion box: ``(excluding pack name, (west, south, east, north))``
Exclusion = _t.Tuple[str, _t.Tuple[float, float, float, float]]


def boxes_above(pack_root: str, lat: int, lon: int) -> list[Exclusion]:
    """The ``sim/exclude_obj`` boxes of every enabled pack X-Plane draws
    above ``pack_root`` with a DSF for tile ``(lat, lon)``, highest
    priority first.  ``[]`` when the pack is not under a scenery folder,
    is not one X-Plane loads, or nothing above it excludes objects."""
    import O4_DSF_Header as _DSFH
    import O4_Overlay_Pack as _OP
    import O4_Scenery_Packs as _SP

    from .backup_state import pristine_dsf_path
    from .dsf import dsf_path_in_pack
    scenery = os.path.dirname(os.path.normpath(pack_root))
    if not os.path.isdir(scenery):
        return []
    me = os.path.basename(os.path.normpath(pack_root))
    order = _SP.load_order(scenery)
    if me not in order:
        # a pack X-Plane does not load (disabled, or a lane's pack COPY
        # beside no scenery_packs.ini row): no pack is "above" it (#2075)
        return []
    out: list[Exclusion] = []
    for name in order:
        if name == me:
            break
        dsf = dsf_path_in_pack(os.path.join(scenery, name), lat, lon)
        if not os.path.isfile(dsf):
            continue
        pairs = _DSFH.dsf_property_pairs(pristine_dsf_path(dsf))
        out.extend((name, b) for b in _OP.exclusion_boxes(pairs, "sim/exclude_obj"))
    return out


def excluder_of(boxes: _t.Sequence[Exclusion], lon: float, lat: float) -> str | None:
    """The name of the first pack in ``boxes`` whose box holds
    ``(lon, lat)`` (edges included), or ``None``: the row is drawn."""
    for name, (west, south, east, north) in boxes:
        if west <= lon <= east and south <= lat <= north:
            return name
    return None


# ── the roads of lower packs under this pack's objects ──────────────────

def _file_version(path: str) -> str:
    """The file and its version: its path, size and date."""
    st = os.stat(path)
    return f"{path}|{st.st_size}|{st.st_mtime_ns}"


def _triangles(path: str) -> np.ndarray:
    """The solid triangles of an OBJ8 at rest, ``(n, 3, 3)`` of its own
    frame (x east, y up, z south)."""
    from .obj8 import parse_obj8
    try:
        g = parse_obj8(path, at_rest=True)
    except (OSError, ValueError):
        return np.zeros((0, 3, 3))
    return g.vertices[g.solid]


def _twice_plan_area(t: np.ndarray) -> np.ndarray:
    """Twice the plan area of each triangle (m2)."""
    u, v = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    return np.abs(u[:, 0] * v[:, 2] - u[:, 2] * v[:, 0])


def _plan_bounds(_state: _t.Any, path: str) -> list[float]:
    """``[x0, z0, x1, z1]`` of a file whose solid plan may reach
    :data:`SOLID_MIN_M2` (its triangles' areas summed, overlaps counted
    twice), ``[]`` for a smaller one."""
    t = _triangles(path)
    if _twice_plan_area(t).sum() < 2.0 * SOLID_MIN_M2:
        return []
    pts = t.reshape(-1, 3)[:, [0, 2]]
    return [round(float(c), 2) for c in (*pts.min(0), *pts.max(0))]


class _Solid(_t.NamedTuple):
    """One solid placement in the frame's metres."""

    plan: _t.Any
    #: its triangles ``(n, 3, 3)``: east, north, height; ``None`` for one
    #: that fills its plan from the ground up (a facade)
    faces: "np.ndarray | None" = None
    #: the ground under its anchor, ``None`` where none is read
    ground: "float | None" = None
    #: its heights are over the ground, not over the sea: a row that stands
    #: on a ground nobody read (an anchor on the neighbour tile)
    over_ground: bool = False


def _solids(rows: _t.Sequence, frame: tuple, roads: shapely.STRtree,
            pack_root: str, index: _t.Any, memo: _t.Any, ground: _Ground) -> list[_Solid]:
    """The pack's solid placements (module doc) with a road
    within :data:`ROAD_HALF_M`, in the frame's metres.  Every file's bounds
    are kept in ``memo``; only a file standing at a road is read whole."""
    from . import obj8 as _obj8
    from .pool import map_files
    where: dict[str, list] = {}
    for p in rows:
        if p.def_path.lower().endswith(".obj"):
            where.setdefault(p.def_path, []).append(p)
    files = {d: _obj8.resolve_resource(d, pack_root, index) for d in where}
    files = {d: f for d, f in files.items() if f}
    keys = {f: "plan|" + _file_version(f) for f in files.values()}
    new = [f for f, k in keys.items() if memo.get(k) is None]
    for f, got in zip(new, map_files(_plan_bounds, new, what="object plans"), strict=True):
        memo.put(keys[f], got)
    out = []
    for d, f in files.items():
        b = memo.get(keys[f])
        if not b:
            continue
        corners = np.array([[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]])
        at = [p for p in where[d] if len(roads.query(
            shapely.polygons(_placed(corners, p, frame)), predicate="dwithin",
            distance=ROAD_HALF_M))]
        if not at:
            continue
        t = _triangles(f)
        flat = t[_twice_plan_area(t) > 2e-3][:, :, [0, 2]]
        plan = shapely.union_all(shapely.buffer(shapely.polygons(flat), 0.05, quad_segs=1))
        if plan.area < SOLID_MIN_M2:
            continue
        for p, under in zip(at, ground.at([(p.lon, p.lat) for p in at]), strict=True):
            msl = p.kind == "OBJECT_MSL"
            base = (p.elevation or 0.0) + (0.0 if msl or under is None else under)
            faces = np.dstack([_placed(t[:, :, [0, 2]].reshape(-1, 2), p, frame
                                       ).reshape(-1, 3, 2), t[:, :, 1] + base])
            out.append(_Solid(shapely.transform(plan, lambda xz, p=p: _placed(xz, p, frame)),
                              faces, under, under is None and not msl))
    return out


def _placed(xz: np.ndarray, p: _t.Any, frame: tuple) -> np.ndarray:
    """Authored plan points ``(x east, z south)`` of placement ``p`` in the
    frame's metres."""
    from ..geom.place_matrix import authored_ll
    lon0, lat0, kx = frame
    lat, lon = authored_ll(p.lat, p.lon, p.heading_deg, xz[:, 0], xz[:, 1])
    return np.column_stack([(lon - lon0) * kx, (lat - lat0) * _M_LAT])


def _facades(polygons: _t.Sequence, frame: tuple, pack_root: str, index: _t.Any) -> list[_Solid]:
    """The plans of the pack's roofed facades: buildings and garages."""
    from . import facade as _fac
    from . import obj8 as _obj8
    lon0, lat0, kx = frame
    roofed: dict[str, bool] = {}
    out = []
    for p in polygons:
        if p.def_path not in roofed:
            f = _obj8.resolve_resource(p.def_path, pack_root, index)
            try:
                kind = _fac.facade_class(_fac.parse_facade(f, index)) if f else ""
            except (OSError, ValueError):
                kind = ""
            roofed[p.def_path] = kind in (_fac.ROOFED, _fac.PARKING_STRUCTURE)
        if roofed[p.def_path]:
            ring = (np.array(p.windings[0]) - (lon0, lat0)) * (kx, _M_LAT)
            plan = shapely.make_valid(shapely.polygons(ring))
            if plan.area >= SOLID_MIN_M2:
                out.append(_Solid(plan))
    return out


def _drawn_below(install: str, pack_root: str, dsf_path: str, tile: tuple[int, int]
                 ) -> "tuple[list, list]":
    """``(the exclude_net boxes over the lower packs, their DSFs)``: the
    boxes of every enabled pack above this one and its own author's, and,
    in load order, each lower DSF with its own boxes ``(name, dsf, boxes)``
    -- down to the first that hides the roads of the whole tile or is the
    base mesh: X-Plane draws no road of a DSF below either."""
    import O4_DSF_Header as _DSFH
    import O4_Overlay_Pack as _OP

    from .backup_state import pristine_dsf_path
    from .dsf_segments import network_dsfs
    me = os.path.basename(os.path.normpath(pack_root))
    dsfs = network_dsfs(os.path.join(install, "Custom Scenery"),
                        f"{tile[0]:+03d}{tile[1]:+04d}", (os.path.normpath(pack_root),))
    if me not in [name for name, _dsf in dsfs]:
        return [], []                    # a pack X-Plane does not load
    hidden, below, mine = [], [], False
    for name, dsf in dsfs:
        own = name == me and not mine
        pairs = _DSFH.dsf_property_pairs(pristine_dsf_path(dsf_path) if own else dsf)
        boxes = _OP.exclusion_boxes(pairs, "sim/exclude_net")
        if own:
            mine = True
        elif mine:
            below.append((name, dsf, boxes))
            if dict(pairs or ()).get("sim/overlay") != "1":
                break
        if not mine or own:
            hidden += boxes
        if _OP._network_excluded(pairs, *tile):
            break
    return hidden, below


def boxed(xy: np.ndarray, boxes: _t.Sequence) -> np.ndarray:
    """Which points ``xy`` lie in one of ``boxes`` (edges included)."""
    hit = np.zeros(len(xy), dtype=bool)
    for w, s, e, n in boxes:
        hit |= (xy[:, 0] >= w) & (xy[:, 0] <= e) & (xy[:, 1] >= s) & (xy[:, 1] <= n)
    return hit


class _Roads(_t.NamedTuple):
    """Road segments in the frame's metres: segment ``i``'s points are
    ``xy[start[i]:start[i + 1]]``."""

    start: np.ndarray
    xy: np.ndarray
    level: np.ndarray
    #: the pack each segment is of (a junction joins roads of one DSF only)
    pack: np.ndarray

    def lines(self) -> np.ndarray:
        n = np.diff(self.start)
        return shapely.linestrings(self.xy, indices=np.repeat(np.arange(len(n)), n))

    def of_points(self) -> np.ndarray:
        """The segment of each point."""
        return np.repeat(np.arange(len(self.level)), np.diff(self.start))


def _lower_roads(hidden: list, below: list, box: tuple, frame: tuple) -> _Roads:
    """The segments X-Plane draws from the lower DSFs within ``box``
    (lon / lat): not those with a point in a higher pack's box."""
    from .dsf_segments import read_network
    lon0, lat0, kx = frame
    sizes, points, levels, packs = [np.zeros(0, dtype=np.int64)], [np.zeros((0, 2))], [], []
    over = list(hidden)
    for k, (_name, dsf, boxes) in enumerate(below):
        net = read_network(dsf)
        want = net.within(box)
        size = net.start[want + 1] - net.start[want]
        idx = np.repeat(net.start[want] - np.cumsum(size) + size, size) + np.arange(size.sum())
        seg = np.repeat(np.arange(len(want)), size)
        gone = np.zeros(len(want), dtype=bool)
        gone[seg[boxed(net.xy[idx], over)]] = True
        idx, size, want = idx[~gone[seg]], size[~gone], want[~gone]
        sizes.append(size)
        points.append((net.xy[idx] - (lon0, lat0)) * (kx, _M_LAT))
        levels.append(net.level[want])
        packs.append(np.full(len(want), k))
        over += boxes
    start = np.concatenate([[0], np.cumsum(np.concatenate(sizes))])
    return _Roads(start, np.concatenate(points), np.concatenate([np.zeros((0, 2)), *levels]),
                  np.concatenate([np.zeros(0, dtype=np.int64), *packs]))


def _raised_runs(roads: _Roads, hit: np.ndarray) -> np.ndarray:
    """The segments of every raised run with a segment in ``hit``: from a
    raised junction on over every segment that meets there, until each way
    is on the ground -- so no ramp ends in the air."""
    ends = np.column_stack([roads.start[:-1], roads.start[1:] - 1])
    at: dict = {}
    node = np.empty(ends.shape, dtype=object)
    for i in range(len(ends)):
        for k in (0, 1):
            if roads.level[i, k] >= 1:
                key = (int(roads.pack[i]), *np.round(roads.xy[ends[i, k]], 2).tolist())
                node[i, k] = key
                at.setdefault(key, []).append(i)
    run = np.zeros(len(ends), dtype=bool)
    todo = [i for i in np.flatnonzero(hit).tolist() if roads.level[i].max() >= 1]
    while todo:
        i = todo.pop()
        if run[i]:
            continue
        run[i] = True
        for key in node[i]:
            if key is not None:
                todo += [j for j in at[key] if not run[j]]
    return run


def _axis_boxes(line: _t.Any, free: shapely.STRtree) -> list[tuple]:
    """Boxes over an axis, each long and narrow or small, none on a point
    of a free road (the tree ``free``): beside a junction with one the axis
    is left out."""
    x0, y0, x1, y1 = line.bounds
    box = (x0 - BOX_PAD_M, y0 - BOX_PAD_M, x1 + BOX_PAD_M, y1 + BOX_PAD_M)
    taken = len(free.query(shapely.box(*box), predicate="intersects")) > 0
    if not taken and min(x1 - x0, y1 - y0) <= BOX_CELL_M:
        return [box]
    if line.length < 2.0 * BOX_PAD_M:
        return [] if taken else [box]
    from shapely.ops import substring
    half = line.length / 2.0
    return (_axis_boxes(substring(line, 0.0, half), free)
            + _axis_boxes(substring(line, half, 2.0 * half), free))


def _joined(boxes: list[tuple], free: _t.Any, points: shapely.STRtree) -> list[tuple]:
    """``boxes`` with neighbours joined while the joined box holds no point
    of a free road (``points``) and covers no more of one than its parts
    did (:data:`BOX_FREE_M`)."""
    @functools.cache
    def covered(b: tuple) -> float:
        zone = shapely.box(*b)
        near = free.geometries[free.query(zone, predicate="intersects")]
        return float(shapely.length(shapely.intersection(near, zone)).sum())

    def join(a: tuple, b: tuple) -> "tuple | None":
        big = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
        if max(big[2] - big[0], big[3] - big[1]) > BOX_JOIN_M or len(
                points.query(shapely.box(*big), predicate="intersects")):
            return None
        return big if covered(big) <= covered(a) + covered(b) + BOX_FREE_M else None
    out: list[tuple] = []
    rows = np.array(sorted(set(boxes))).reshape(-1, 4)
    while len(rows):
        cur, rows = tuple(rows[0].tolist()), rows[1:]
        while len(rows):
            gap = np.max([rows[:, 0] - cur[2], cur[0] - rows[:, 2],
                          rows[:, 1] - cur[3], cur[1] - rows[:, 3]], axis=0)
            near = [k for k in np.argsort(gap, kind="stable")[:12].tolist()
                    if gap[k] <= BOX_JOIN_M / 4]
            got = next(((k, big) for k in near
                        if (big := join(cur, tuple(rows[k].tolist()))) is not None), None)
            if got is None:
                break
            rows, cur = np.delete(rows, got[0], axis=0), got[1]
        out.append(cur)
    return out


def _reach_vertices(roads: _Roads, want: np.ndarray, boxes: list[tuple],
                    points: shapely.STRtree) -> list[tuple]:
    """A small box on one point of every segment in ``want`` with none in
    ``boxes``: the one that takes the fewest free roads with it (a
    junction's box takes every road that meets there)."""
    seg = roads.of_points()
    reached = np.zeros(len(want), dtype=bool)
    reached[seg[boxed(roads.xy, boxes)]] = True
    out = []
    for i in np.flatnonzero(want & ~reached).tolist():
        tries = [(x - BOX_PAD_M, y - BOX_PAD_M, x + BOX_PAD_M, y + BOX_PAD_M)
                 for x, y in roads.xy[roads.start[i]:roads.start[i + 1]].tolist()]
        out.append(min(tries, key=lambda b: len(points.query(shapely.box(*b),
                                                             predicate="intersects"))))
    return out


class _Ground(_t.NamedTuple):
    """The drawn ground a write stands on: ``many(lats, lons)`` answers
    ``(height, water)`` or ``None`` per point; no ``many``, no ground read."""

    many: "_t.Callable | None"

    def at(self, lonlat: _t.Sequence) -> list:
        if self.many is None or not len(lonlat):
            return [None] * len(lonlat)
        return [None if z is None else float(z[0])
                for z in self.many([q[1] for q in lonlat], [q[0] for q in lonlat])]


class _Room(_t.NamedTuple):
    """What a ground road takes up: ``half`` metres of carriageway either
    side of its axis (one lane of the law: a road's ``.net`` width counts
    its pavements and ballast) and ``high`` metres over the ground (the
    headroom at which the law reads a pack's face over a road as open)."""

    half: float
    high: float
    ground: _Ground
    frame: tuple

    def met(self, line: _t.Any, solid: _Solid) -> list:
        """The stretches of ``line`` under ``solid``'s plan in which a part
        of it comes down into the room: a deck passed under is none, a pier
        or a wall in the carriageway is one, and a road through a building
        is in it from wall to wall."""
        under = shapely.intersection(line, shapely.buffer(solid.plan, self.half))
        parts = [q for q in shapely.get_parts(under) if q.length > 0.0]
        return [q for q in parts if solid.faces is None or self._blocked(q, solid)]

    def halls(self, solid: _Solid) -> _t.Any:
        """What ``solid``'s own walls shut in, a building with no floor of
        its own: the outlines of the parts of it that stand from the room
        up past it."""
        f = solid.faces
        under = 0.0 if solid.over_ground else solid.ground
        if f is None or under is None:
            return None
        top = under + self.high
        f = f[(f[:, :, 2].min(axis=1) < top) & (f[:, :, 2].max(axis=1) > top)]
        walls = shapely.union_all(shapely.buffer(
            shapely.linestrings(f[:, :, :2]), BOX_PAD_M, quad_segs=1))
        return shapely.union_all([shapely.Polygon(q.exterior) for q in shapely.get_parts(walls)
                                  if not q.is_empty])

    def _blocked(self, part: _t.Any, solid: _Solid) -> bool:
        box = shapely.box(*part.bounds).buffer(self.half, join_style="mitre").bounds
        f = solid.faces
        lo, hi = f.min(axis=1), f.max(axis=1)
        f = f[(lo[:, 0] <= box[2]) & (hi[:, 0] >= box[0])
              & (lo[:, 1] <= box[3]) & (hi[:, 1] >= box[1])]
        if not len(f):
            return False
        n = max(1, math.ceil(part.length / ROOM_STEP_M))
        cuts = np.linspace(0.0, part.length, n + 1)
        mid = shapely.get_coordinates(shapely.line_interpolate_point(
            part, (cuts[1:] + cuts[:-1]) / 2.0))
        lon0, lat0, kx = self.frame
        z = [0.0] * n if solid.over_ground else [
            solid.ground if g is None else g
            for g in self.ground.at((mid / (kx, _M_LAT) + (lon0, lat0)).tolist())]
        if None in z:                     # nobody knows what it clears
            return True
        from shapely.ops import substring
        # a wall has no plan area: its triangle is read as its outline
        shapes = np.where(_twice_plan_area(f[:, :, [0, 2, 1]]) > 2e-3,
                          shapely.polygons(f[:, :, :2]), shapely.linestrings(f[:, :, :2]))
        tree = shapely.STRtree(shapes)
        for a, b, g in zip(cuts[:-1], cuts[1:], z, strict=True):
            zone = substring(part, a, b).buffer(self.half, cap_style="flat")
            near = tree.query(zone, predicate="intersects")
            low, high = f[near, :, 2].min(axis=1), f[near, :, 2].max(axis=1)
            for k in near[(low < g + self.high) & (high > g + ROOM_FROM_M)].tolist():
                at = _heights_in(f[k], shapes[k], zone)
                if at[0] < g + self.high and at[1] > g + ROOM_FROM_M:
                    return True
        return False


def _heights_in(face: np.ndarray, shape: _t.Any, zone: _t.Any) -> tuple[float, float]:
    """The lowest and highest point of a triangle within ``zone``; a wall's
    own where it has no plan area."""
    if shape.geom_type == "Polygon":
        xy = shapely.get_coordinates(shapely.intersection(shape, zone))
        if len(xy):
            plane = np.linalg.solve(np.column_stack([face[:, :2] - face[0, :2], np.ones(3)]),
                                    face[:, 2])
            z = (xy - face[0, :2]) @ plane[:2] + plane[2]
            return float(z.min()), float(z.max())
    return float(face[:, 2].min()), float(face[:, 2].max())


def _hiding(roads: _Roads, solids: list[_Solid], room: _Room) -> list[tuple]:
    """The boxes (frame metres) that hide ``roads`` where they run into
    ``solids``: a ground road where one stands in its room, a raised road
    that meets one's plan for its whole raised run."""
    lines = roads.lines()
    raised = roads.level.max(axis=1, initial=0) >= 1
    tree = shapely.STRtree([q.plan for q in solids])
    i, j = tree.query(lines, predicate="dwithin", distance=ROAD_HALF_M)
    hit = np.zeros(len(lines), dtype=bool)
    hit[i[raised[i]]] = True
    want = _raised_runs(roads, hit)
    over = {k: [lines[k]] for k in np.flatnonzero(want).tolist()}
    for k, m in zip(i.tolist(), j.tolist(), strict=True):
        if not raised[k]:
            met = room.met(lines[k], solids[m])
            if met:
                over.setdefault(k, []).extend(met)
                want[k] = True
    halls = np.array([h for h in map(room.halls, solids) if h is not None and not h.is_empty],
                     dtype=object)
    for m, k in zip(*shapely.STRtree(lines).query(halls, predicate="intersects").tolist(),
                    strict=True):
        if not raised[k]:             # under a roof and between its walls
            roofed = shapely.union_all([solids[q].plan for q in j[i == k]])
            inside = shapely.intersection(lines[k], shapely.intersection(halls[m], roofed))
            met = [q for q in shapely.get_parts(inside) if q.length > 0.0]
            if met:
                over.setdefault(k, []).extend(met)
                want[k] = True
    free = shapely.STRtree(shapely.points(roads.xy[~want[roads.of_points()]]))
    boxes: list[tuple] = []
    for k in sorted(over):
        axis = shapely.union_all(over[k])
        for part in shapely.get_parts(shapely.line_merge(axis)
                                      if axis.geom_type == "MultiLineString" else axis):
            boxes += _axis_boxes(part, free)
    boxes = _joined(boxes, shapely.STRtree(lines[~want]), free)
    return boxes + _reach_vertices(roads, want, boxes, free)


def _tiles_beside(pack_root: str, tile: tuple[int, int]) -> list[str]:
    """The pack's DSFs of the tiles around ``tile``: an object may reach over
    the edge of its tile, and only the DSF of a road's own tile is asked to
    hide it."""
    from .dsf import dsf_path_in_pack
    lat, lon = tile
    near = [dsf_path_in_pack(pack_root, lat + i, lon + j)
            for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j]
    return [d for d in near if os.path.isfile(d)]


def _placed_rows(text: str, dsfs: _t.Sequence[str], tool: str) -> tuple[list, list]:
    """``(object placements, facade polygons)`` of a dump's ``text`` and of
    the DSFs."""
    from .dsf import read_dump
    from .dsf_dump import dump
    rows, polygons = [], []
    with tempfile.TemporaryDirectory(prefix="o4_road_boxes_") as work:
        path = os.path.join(work, "dump.text")
        with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as fh:
            fh.write(text)
        for d in (None, *dsfs):
            if d is not None:
                dump(d, path, tool)
            got = read_dump(path, accept_polygon=lambda q: q.lower().endswith(".fac"))
            rows += got.placements
            polygons += got.polygons
    return rows, polygons


def road_boxes(pack_root: str, dsf_path: str, tile: tuple[int, int], tool: str,
               memo_dir: str, text: str, ground: "_t.Callable | None" = None
               ) -> list[tuple[float, float, float, float]]:
    """The ``sim/exclude_net`` boxes ``(w, s, e, n)`` this airport pack's DSF
    gains (module doc), clipped to its ``tile``; ``text`` is the dump about
    to be written.  ``ground(w, s, e, n)`` opens the mesh its rows were
    seated on over a box (:class:`_Ground`) and names it, ``.mesh_path``.  A
    pack copy is read as the pack of its name in the user's install.  Kept
    in ``memo_dir`` per state of all it reads; a write with no ground (a
    forest or drape rewrite) takes the last answer read on one for the same
    author's DSF and lower packs.  Raises what an unreadable DSF raises."""
    import O4_Disk_Memo

    from .backup_state import pristine_dsf_path
    from .deck_skin import install_root
    from .file_hash import sha256_file
    install = install_root(dsf_path)
    if install is None:
        return []
    hidden, below = _drawn_below(install, pack_root, dsf_path, tile)
    if not below:
        return []
    beside = _tiles_beside(pack_root, tile)
    memo = O4_Disk_Memo.at(os.path.join(memo_dir, "o4_road_exclusions.json"), 60000)

    def key(kind: str, *of: _t.Any) -> str:
        return kind + hashlib.sha256(repr((
            _RULE, os.path.basename(dsf_path), sha256_file(pristine_dsf_path(dsf_path)), hidden,
            [(n, _file_version(d), b) for n, d, b in below], *of)).encode()).hexdigest()
    last = key("last|")
    kept = memo.get(last) if ground is None else None
    if kept is None:
        full = key("boxes|", _rows_digest(text), [sha256_file(d) for d in beside],
                   _file_version(ground.mesh_path) if ground is not None else "")
        kept = memo.get(full)
    if kept is None:
        with O4_Disk_Memo.deferred():
            kept = _read_boxes(_placed_rows(text, beside, tool), hidden, below, tile,
                               pack_root, install, memo, ground)
            memo.put(full, kept)
    if ground is not None:
        memo.put(last, kept)
    return [tuple(b) for b in kept]


def _rows_digest(text: str) -> str:
    """The object, facade and definition rows of a dump: its header names
    the file it was dumped from."""
    return hashlib.sha256("\n".join(
        raw for raw in text.splitlines()
        if raw.startswith(("OBJECT", "POLYGON", "BEGIN_POLYGON"))).encode(
            "utf-8", "surrogateescape")).hexdigest()


def _read_boxes(placed: tuple[list, list], hidden: list, below: list, tile: tuple[int, int],
                pack_root: str, install: str, memo: _t.Any, ground: "_t.Callable | None"
                ) -> list[tuple]:
    """:func:`road_boxes` read anew."""
    import O4_File_Names as FNAMES

    from ..law.tables import load_default
    from .obj8 import library_index_path, read_library_index
    rows, polygons = placed
    at = np.array([(p.lon, p.lat) for p in rows] + [xy for p in polygons for xy in p.windings[0]])
    if not len(at):
        return []
    lon0, lat0 = ((at.min(0) + at.max(0)) / 2.0).tolist()
    frame = (lon0, lat0, _M_LAT * math.cos(math.radians(lat0)))
    roads = _lower_roads(hidden, below, (*(at.min(0) - _NEAR_DEG), *(at.max(0) + _NEAR_DEG)),
                         frame)
    if not len(roads.level):
        return []
    level = _Ground(ground and ground(*(at.min(0) - _NEAR_DEG), *(at.max(0) + _NEAR_DEG)))
    index = read_library_index(library_index_path(FNAMES.airport_mod_cache_root(), install))
    solids = (_solids(rows, frame, shapely.STRtree(roads.lines()), pack_root, index, memo, level)
              + _facades(polygons, frame, pack_root, index))
    if not solids:
        return []
    law = load_default().tables.structures
    room = _Room(float(law.tunnel.lane_width_m),
                 float(law.cutout.wall_corridor.min_headroom_m), level, frame)
    lat, lon = tile
    out = set()
    for x0, y0, x1, y1 in _hiding(roads, solids, room):
        b = (max(lon, x0 / frame[2] + lon0), max(lat, y0 / _M_LAT + lat0),
             min(lon + 1, x1 / frame[2] + lon0), min(lat + 1, y1 / _M_LAT + lat0))
        if b[0] < b[2] and b[1] < b[3]:
            out.add(tuple(round(float(v), 7) for v in b))
    if len(out) > BOXES_MAX:
        raise ValueError(f"{len(out)} boxes, more than the {BOXES_MAX} a DSF may gain")
    return sorted(out)

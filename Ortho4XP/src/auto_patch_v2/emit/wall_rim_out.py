"""A WELDED RIM YIELDS OUTWARD OFF ITS OWN FLOOR (#2356; OTHH dock basins,
RULINGS 2026-12-01b: "where the wall is thinner than the DSF can hold, the
inside wins").

Where a cut's wall is thinner than the DSF tells LOW from HIGH (a 0.1 m dock
wall), the weld puts a floor vertex onto LOW and the rim onto HIGH, and the
floor vertex ends ON a segment of the rim, not one of its vertices.  The mesher
then splits the rim's constrained segment there and the floor vertex is drawn
at the rim's height (OTHH basin 7: patch -0.74 m, drawn 3.96 m).  The floor
stays on its line -- moved, it stood in front of the face (a ``wall_face_step``
row each, lwall6) -- and the RIM yields: a vertex is inserted on the segment
abreast of the floor vertex, a DSF cell diagonal outward (away from the floor),
at the segment's own height.  Nothing moves but the rim, and it moves out.

THE STEP IS INSIDE THE WALL (owner RULINGS 2026-12-24b: the ground runs flat to the foot
of each wall; #2356).  Where a pack ships its ground, the map leaves a strip between a
level and the higher one beside it, and the mesh fills it: the step is drawn wherever the
strip lies, up to a metre in FRONT of the wall (MEASURED KPHX: 2,663 m2 of steep ground in
front of walls).  :class:`StepAtWall` draws the strip at the face his model shows to the
low side (``geom/cut_lines.strip_faces`` over ``Ground.walls``: a wall that is part of a
terminal too): the lower level grows to LOW, a DSF cell behind the face, and the strip,
with its rim, runs on to HIGH where the higher level lies in front of it.  Only plan
moves: a new corner takes the height of the edge it is on.  No aircraft pavement and no
graded strip gives way (the bank of a cut at a deck does); every refusal is counted with
its reason.  A level the authored file itself ends in a wall goes onto that wall's lines
first (``emit/wall_weld``), which alone reads its outer top edge.
"""
from __future__ import annotations

import collections
import dataclasses as _dc
import math
import typing as _t
from itertools import pairwise

import numpy as np
import shapely
from scipy.spatial import Delaunay
from shapely.geometry import LineString, MultiLineString, Point, Polygon

from ..geom.authored_ground import STEP_RISE_M
from ..geom.cut_faces import _CutTriangles
from ..geom.cut_lines import strip_faces
from ..geom.dsf_cell import cell_diagonal_m
from ..geom.parts import as_one, line_parts, polygon_parts_with_area
from ..geom.valid_area import valid_area
from ..geom.wall_lines import CutFace
from ..law.tables import pavement_roles, road_terrain_cap, role_side
from ..model.deck_carve import CARVE_REF
from ..model.frame import Frame
from ..model.structures import OBJECT_FLOOR_REF, OBJECT_FLOOR_WALL_REF, WalledCut
from ..model.wall_reach import is_wall_slope_ref
from .graded import RIM_KIND
from .ring_fold import ring_is_simple, written_at
from .surface import SurfaceVertex

__all__ = ["RimOffFloor", "StepAtWall", "without_crossings", "without_lone_points"]

_Key = tuple[str, int]

#: the grid the strips are cut on (m): finer than any line of the map
_GRID_M = 1e-3
#: a contact of two faces shorter than this is a corner
_TOUCH_M = 0.05
#: how often the lines are read again after they were joined
_ROUNDS = 6


class RimOffFloor:
    """The method of ``emit/wall_weld._Weld`` that takes a welded rim's
    segments off the floor vertices standing on them."""

    def _rim_off_floor(self) -> None:
        for floor_ref, _wall_ref, fids, bids, _lines in self.welded:
            floors = [k for k in self.seqs if k[0] != "break" and k[1] in set(fids)]
            rims = [("break", b) for b in bids if ("break", b) in self.seqs]
            on_rim = {i for k in rims for i in self.seqs[k]}
            low = sorted({i for k in floors for i in self.seqs[k]} - on_rim)
            if not floors or not rims or not low:
                continue
            plans = {k: Polygon([self.xy(i) for i in self.seqs[k]]).buffer(0.0)
                     for k in floors if len(self.seqs[k]) > 2}
            for key in rims:
                for a, b in self.closed_edges(key):
                    self._off_segment(floor_ref, a, b, low, plans)

    def _off_segment(self, name: str, a: int, b: int, low: _t.Sequence[int],
                     plans: _t.Mapping[_Key, Polygon]) -> None:
        """The rim segment ``a``-``b`` bent a cell outward abreast of every
        floor vertex of ``low`` standing on it (within a cell, off its ends)."""
        line = LineString([self.xy(a), self.xy(b)])
        size = line.length
        if size <= 2.0 * self.s:
            return
        (ax, ay), (bx, by) = line.coords
        n = (-(by - ay) / size, (bx - ax) / size)
        at = []
        for i in low:
            p = Point(self.xy(i))
            if line.distance(p) >= self.s:
                continue
            u = float(line.project(p))
            if not self.s < u < size - self.s:
                continue                # (beside a rim vertex: no segment of it)
            own = [g for k, g in plans.items() if i in self.seqs[k]]
            # (from the floor vertex: it stands up to a cell off the segment, and
            # a cell back from the segment is then the floor vertex itself)
            to = next((q for q in (Point(p.x + d * n[0], p.y + d * n[1])
                                   for d in (self.s, -self.s))
                       if all(g.distance(q) > 0.5 * self.s for g in own)), None)
            if to is not None:
                at.append((u, (to.x, to.y)))
        if at:
            before = self.rep.inserted
            self._put(name, "rim", a, b, [p for _u, p in sorted(at)])
            self.rep.off_floor += self.rep.inserted - before


def without_lone_points(surface, law) -> tuple[_t.Any, list[tuple[float, tuple]]]:
    """``(surface, [(how far, lat/lon)])``: every point that stands alone, a step or more above
    (or under) all the drawn ground runs on to from it and steeper from each than a road ever
    is, at the nearest height beside it.  Whatever left it there (a rim no face holds, a
    bank's toe on a survey no other point of it meets), it is drawn as a spike or a pit
    (MEASURED KPHX: 24 to 5.45 m, through the deck of a bridge and beside its road).  No
    aircraft pavement moves."""
    vs = surface.vertices
    if len(vs) < 4:
        return surface, []
    still = {r for r in pavement_roles(law) if role_side(law, r) == "airside"}
    held = {i for f in surface.faces if f.role in still for r in (f.ring, *f.holes) for i in r}
    at = {v.id: k for k, v in enumerate(vs)}
    to_xy = Frame(surface.icao, surface.origin, surface.identity_dp, surface.crs).transformers()[0]
    xy = np.array([to_xy(v.ll[1], v.ll[0]) for v in vs])
    z = np.array([v.z for v in vs])
    s = Delaunay(xy).simplices
    drawn = [(at[a], at[b]) for f in surface.faces for r in (f.ring, *f.holes)
             for a, b in _closed(r)] + [(at[a], at[b]) for b_ in surface.breaklines
                                        for a, b in zip(b_.vertices, b_.vertices[1:], strict=False)]
    e = np.concatenate([s[:, [0, 1]], s[:, [1, 2]], s[:, [2, 0]], np.array(drawn)])
    e = np.concatenate([e, e[:, ::-1]])
    up = z[e[:, 0]] - z[e[:, 1]]
    away = np.maximum(np.hypot(*(xy[e[:, 0]] - xy[e[:, 1]]).T), _GRID_M)
    steep = road_terrain_cap(law) * away
    new, moved = list(vs), []
    for sign in (1.0, -1.0):
        least = np.full(len(vs), np.inf)
        np.minimum.at(least, e[:, 0], np.where(sign * up > steep, sign * up, 0.0))
        for k in np.flatnonzero((least > STEP_RISE_M) & np.isfinite(least)):
            if vs[k].id not in held:
                new[k] = _dc.replace(vs[k], z=float(z[k] - sign * least[k]))
                moved.append((float(sign * least[k]), vs[k].ll))
    return (_dc.replace(surface, vertices=tuple(new)) if moved else surface), moved


def _meetings(ends, xy, z) -> list[tuple[float, int, int, tuple]]:
    """``(how far apart in height, line, line, where)`` of every two of the lines ``ends``
    (pairs of indices into ``xy`` and ``z``) that cross or touch a step apart."""
    pts = xy[ends]
    lines = shapely.linestrings(pts)
    i, j = shapely.STRtree(lines).query(lines, "dwithin", distance=_GRID_M)
    i, j = i[i < j], j[i < j]
    box = shapely.bounds(shapely.intersection(lines[i], lines[j]))
    spots = [0.5 * (box[:, :2] + box[:, 2:]),   # (nan where they do not meet)
             pts[i, 0], pts[i, 1], pts[j, 0], pts[j, 1]]
    worst, at = np.zeros(len(i)), np.zeros((len(i), 2))

    def on(k, p) -> tuple[np.ndarray, np.ndarray]:
        a, way = pts[k, 0], pts[k, 1] - pts[k, 0]
        t = np.clip(((p - a) * way).sum(1) / np.maximum((way * way).sum(1), _GRID_M ** 2), 0, 1)
        return (np.hypot(*(a + t[:, None] * way - p).T) <= _GRID_M,
                z[ends[k, 0]] + t * (z[ends[k, 1]] - z[ends[k, 0]]))
    for p in spots:
        (near, za), (close, zb) = on(i, p), on(j, p)
        more = near & close & (np.abs(za - zb) > worst)
        worst[more], at[more] = np.abs(za - zb)[more], p[more]
    hit = np.flatnonzero(worst > STEP_RISE_M)
    return [(float(worst[k]), int(i[k]), int(j[k]), tuple(at[k].tolist()))
            for k in hit[np.argsort(-worst[hit], kind="stable")]]


def without_crossings(surface, law) -> tuple[_t.Any, collections.Counter]:
    """``(surface, what was done)``: no two lines of it cross or touch in plan a step apart
    in height.  The mesh has one point where lines meet, at the height of one of them, and
    draws the other to it: a cone in front of a wall (MEASURED KPHX 33.436037,-112.010616:
    4.7 m).  A rim is only where a step may stand, so it is not drawn there: beside the edge
    of a level, or beside a lower rim.  Two levels have one point there, on the edge of
    aircraft pavement before other ground and of that before a slope to the ground round it."""
    still = {r for r in pavement_roles(law) if role_side(law, r) == "airside"}
    to_xy, to_ll = Frame(surface.icao, surface.origin, surface.identity_dp,
                         surface.crs).transformers()
    xy = {v.id: to_xy(v.ll[1], v.ll[0]) for v in surface.vertices}
    z = {v.id: v.z for v in surface.vertices}
    rings = {(f.id, k): list(r) for f in surface.faces for k, r in enumerate((f.ring, *f.holes))}
    rank = {f.id: 2 if f.role in still else int(f.role != "graded_strip") for f in surface.faces}
    runs = {b.id: [list(b.vertices)] for b in surface.breaklines
            if b.kind == RIM_KIND and len(b.vertices) > 1}
    did: collections.Counter = collections.Counter()

    def height(e, p) -> float:
        a, b = xy[e[0]], xy[e[1]]
        t = math.dist(a, p) / max(math.dist(a, b), _GRID_M)
        return z[e[0]] + min(t, 1.0) * (z[e[1]] - z[e[0]])
    for _again in range(_ROUNDS):
        level: dict[tuple, int] = {}
        of: dict[int, int] = {}
        for (f, _k), ids in rings.items():
            for a, b in _closed(ids):
                e = (min(a, b), max(a, b))
                level[e] = max(level.get(e, 0), rank[f])
                of[a] = max(of.get(a, 0), rank[f])
        edges = sorted({*level, *((min(e), max(e)) for some in runs.values() for run in some
                                  for e in pairwise(run) if e[0] != e[1])})
        ids = sorted({i for e in edges for i in e})
        at = {i: k for k, i in enumerate(ids)}
        gone, put = set(), collections.defaultdict(set)
        hits = _meetings(np.array([[at[a], at[b]] for a, b in edges]),
                         np.array([xy[i] for i in ids]), np.array([z[i] for i in ids]))
        for _far, i, j, p in hits:
            pair = sorted((edges[i], edges[j]), key=lambda e: (level.get(e, -1), -height(e, p)))
            if gone.intersection(pair):
                continue
            low, over = pair                    # (which gives way to which)
            if low not in level:
                gone.add(low)
                did["rim edges not drawn"] += 1
                continue
            v, w = (next((q for q in e if math.dist(xy[q], p) <= 2.0 * _GRID_M), None)
                    for e in pair)
            if v is None and w is None:
                v = max(z) + 1
                xy[v], z[v] = p, height(over, p)
                put[low].add(v)
            elif v is None:
                put[low].add(w)
            elif of[v] <= level[over]:
                z[v] = height(over, p)
            if w is None:
                put[over].add(v)
            did["points shared by two levels"] += 1
        if not (gone or put or hits):
            break
        for key, seq in rings.items():
            rings[key] = [i for a, b in _closed(seq) for i in (a, *sorted(
                put.get((min(a, b), max(a, b)), set()).difference(seq),
                key=lambda q, a=a: math.dist(xy[q], xy[a])))]
        for b, some in runs.items():
            runs[b] = [run for one in some for run in _cut(one, gone)]
    else:
        did["LINES STILL CROSS"] += len(hits)
    ll = {v.id: v.ll for v in surface.vertices}
    ll |= {i: to_ll(*p) for i, p in xy.items() if i not in ll}
    for some in runs.values():
        for k, run in enumerate(some):          # (the mesh drops a closed line that is no ring)
            if run[0] == run[-1] and not ring_is_simple(written_at(
                    [ll[i] for i in run[:-1]], surface)):
                some[k:k + 1] = [run[:len(run) // 2 + 1], run[len(run) // 2:]]
                did["rims opened"] += 1
    if not did:
        return surface, did
    lines, free = [], max((b.id for b in surface.breaklines), default=0) + 1
    for b in surface.breaklines:
        for k, run in enumerate(runs.get(b.id, [b.vertices])):
            lines.append(_dc.replace(b, id=free if k else b.id, vertices=tuple(run)))
            free += k > 0
    live = {i for r in rings.values() for i in r} | {i for b in lines for i in b.vertices}
    was = {v.id: v for v in surface.vertices}
    return _dc.replace(
        surface, breaklines=tuple(lines), vertices=tuple(
            SurfaceVertex(i, ll[i], z[i]) if i not in was else was[i]
            if was[i].z == z[i] else _dc.replace(was[i], z=z[i]) for i in sorted(live)),
        faces=tuple(_dc.replace(f, ring=tuple(rings[f.id, 0]), holes=tuple(
            tuple(rings[f.id, k + 1]) for k in range(len(f.holes)))) for f in surface.faces)), did


def _cut(run: _t.Sequence[int], gone: _t.Collection[tuple[int, int]]) -> list[list[int]]:
    """The line ``run`` without its edges ``gone``."""
    out = [[run[0]]]
    for a, b in pairwise(run):
        if (min(a, b), max(a, b)) in gone:
            out.append([b])
        else:
            out[-1].append(b)
    if len(out) > 1 and run[0] == run[-1]:
        out[0] = out.pop() + out[0][1:]
    return [r for r in out if len(r) > 1]


def _gridded(g) -> _t.Any:
    """``g`` on the grid, its next operations at full precision (GEOS buffers a shape that
    is told its grid ON that grid: a narrow strip less half a cell came out empty).  A face
    whose ring is folded is read as the area it covers, which GEOS can grid (CYYZ, 2027-01-02)."""
    if not g.is_valid:
        g = valid_area(g)
    return shapely.set_precision(shapely.set_precision(g, _GRID_M), 0.0)


def _area(*of) -> _t.Any:
    """The plan ``of`` cover together, on the grid; its polygons alone."""
    parts = [p for g in of for p in polygon_parts_with_area(g)]
    parts = polygon_parts_with_area(shapely.set_precision(
        shapely.union_all(parts, grid_size=_GRID_M), 0.0))
    return parts[0] if len(parts) == 1 else shapely.MultiPolygon(parts)


def _less(a, b) -> _t.Any:
    return _area(shapely.difference(_area(a), _area(b), grid_size=_GRID_M))


def _both(a, b) -> _t.Any:
    return _area(shapely.intersection(_area(a), _area(b), grid_size=_GRID_M))


def _closed(ids: _t.Sequence[int]) -> list[tuple[int, int]]:
    return list(zip(ids, [*ids[1:], *ids[:1]], strict=True))


def _despiked(ids: _t.Sequence[int]) -> list[int]:
    """The ring ``ids`` without a way out and back again."""
    out, k = list(ids), 0
    while k < len(out) and len(out) > 3:
        after = (k + 1) % len(out)
        if out[k - 1] == out[k]:
            out.pop(k)
        elif out[k - 1] == out[after]:
            for i in sorted((k, after), reverse=True):
                out.pop(i)
            k = max(0, k - 2)
        else:
            k += 1
    return out


@_dc.dataclass
class _Strip:
    """The ground left open between the level ``ref`` and what stands higher beside it."""

    plan: _t.Any
    ref: str
    #: the rims that bound it (none: a gap the map left between two levels)
    rims: list[int]
    was: _t.Any = None
    #: how high the level ``ref`` is along it
    level: float = math.inf
    #: the walls it is drawn at
    faces: list[CutFace] = _dc.field(default_factory=list)


def _along(part, plan) -> float:
    """How far ``part`` runs along ``plan``: a slanted edge cut on the grid is a cell off it."""
    return part.boundary.intersection(plan.buffer(2.0 * _GRID_M)).length


class StepAtWall:
    """One surface's strips drawn at the walls (module doc); ``holding``: the walls that hold
    ground between two levels, whose own lines the ground is drawn to."""

    def __init__(self, surface, walls: tuple[np.ndarray, np.ndarray], shift: _t.Mapping, law,
                 holding: _t.Sequence = ()):
        self.surface = surface
        self.to_xy, self.to_ll = Frame(surface.icao, surface.origin, surface.identity_dp,
                                       surface.crs).transformers()
        self.xy = {v.id: self.to_xy(v.ll[1], v.ll[0]) for v in surface.vertices}
        self.z = {v.id: v.z for v in surface.vertices}
        self.rings = {f.id: [list(f.ring), *map(list, f.holes)] for f in surface.faces}
        self.ref = {f.id: f.ref.split("#")[0] for f in surface.faces}
        rims = [b for b in surface.breaklines if b.kind == RIM_KIND and len(b.vertices) > 1]
        self.rims = {b.id: list(b.vertices) for b in rims}
        self.rim_ref = {b.id: b.ref.split("#")[0].split("@")[0].replace(
            OBJECT_FLOOR_WALL_REF, OBJECT_FLOOR_REF, 1) for b in rims}
        still = {*(r for r in pavement_roles(law) if role_side(law, r) == "airside"),
                 "graded_strip"}
        #: the banks of the cuts at the decks: no strip of a runway or a taxiway
        self.carved = {f.id for f in surface.faces if self.ref[f.id].startswith(
            CARVE_REF + ":") and self.ref[f.id].endswith(":bank")}
        #: a wall's own band, up to it on either side: no strip of a runway either
        self.bands = {f.id for f in surface.faces if is_wall_slope_ref(f.ref)}
        self.still = {f.id for f in surface.faces if f.role in still} - self.carved
        self.holding = holding
        self.s = cell_diagonal_m(float(surface.origin[0]))
        self.step = float(law.tables.emit.identity.min_distinct_spacing_m)
        self.thick = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
        #: less than this left over of a face or a strip is a crumb of it
        self.crumb = float(law.tables.structures.cutout.ring_floor_m) ** 2
        tris, who = walls
        up = np.zeros((len(tris), 1, 3))
        up[:, 0, 2] = [float(shift.get(int(k), 0.0)) for k in who]
        self.tris = _CutTriangles(tris + up, float(
            law.tables.structures.walled_plate.wall_normal_y_max))
        self.said: collections.Counter = collections.Counter()
        self.first = self.next_id = max(self.xy) + 1
        self.at: dict[tuple[int, int], int] = {}
        for i, p in self.xy.items():
            self.at.setdefault(self._cell(p), i)
        #: what each changed strip was drawn at, and per vertex gone the one beside it
        self.cuts: list[WalledCut] = []
        self.gone: dict[int, int] = {}

    @staticmethod
    def _cell(p) -> tuple[int, int]:
        return round(p[0] / _GRID_M), round(p[1] / _GRID_M)

    def _line(self, ids: _t.Sequence[int]) -> LineString:
        return LineString([self.xy[i] for i in ids])

    def _height(self, runs: _t.Iterable[_t.Sequence[int]], p) -> float:
        """The height at ``p`` of the nearest of the vertex runs."""
        p = Point(p)
        run, line = min(((r, self._line(r)) for r in runs), key=lambda q: q[1].distance(p))
        along = np.r_[0.0, np.cumsum(np.hypot(*np.diff(np.array(line.coords), axis=0).T))]
        return float(np.interp(line.project(p), along, [self.z[i] for i in run]))

    # -- the strips -----------------------------------------------------------------------
    def _strips(self) -> list[_Strip]:
        """The ground no face covers beside a rim, on the grid."""
        rims = shapely.STRtree([self._line(v) for v in self.rims.values()])
        self.plans = plans = {f: Polygon([self.xy[i] for i in r[0]], [
            [self.xy[i] for i in h] for h in r[1:]]) for f, r in self.rings.items()}
        self.ids = [f for f, g in plans.items()
                    if len(rims.query(g, "dwithin", distance=self.thick + self.step))]
        self.plan = {f: _gridded(plans[f]) for f in self.ids}
        self.was = dict(self.plan)
        self.tree = shapely.STRtree([self.plan[f] for f in self.ids])
        edges = {(min(e), max(e)) for r in [
            *(_closed(q) for f in self.ids for q in self.rings[f]),
            *(zip(v, v[1:], strict=False) for v in self.rims.values())] for e in r if e[0] != e[1]}
        if not edges:                       # an airport with no rim and nothing beside one
            return []
        lines = shapely.linestrings([[self.xy[a], self.xy[b]] for a, b in sorted(edges)])
        cells = [_gridded(c) for c in shapely.get_parts(shapely.polygonize(
            shapely.get_parts(shapely.union_all(lines, grid_size=_GRID_M))))]
        covered = set(self.tree.query(shapely.point_on_surface(cells), "intersects")[0].tolist())
        names = list(self.rims)
        out = []
        for i, cell in enumerate(cells):
            if i in covered or cell.is_empty:
                continue
            by = self._beside(cell)
            own = [names[int(j)] for j in rims.query(cell, "dwithin", distance=_GRID_M)]
            own = [b for b in own if _gridded(self._line(self.rims[b])).intersection(
                cell.boundary).length > _TOUCH_M]
            refs = {self.rim_ref[b] for b in own} & {self.ref[f] for f in by}
            if not own and len(by) > 1 and self._slim(cell):
                z = {f: self._level([f], cell) for f in by
                     if self.ref[f].startswith(OBJECT_FLOOR_REF)}
                refs = {self.ref[min(z, key=z.get)]} if z else set()
            out += [_Strip(cell, ref, [b for b in own if self.rim_ref[b] == ref], cell)
                    for ref in sorted(refs)]
        return out

    def _beside(self, cell) -> list[int]:
        """The faces with an edge on ``cell``."""
        return [f for f in self._about(cell)
                if self.plan[f].intersection(cell).length > _TOUCH_M]

    def _about(self, g) -> list[int]:
        """The faces that can have ground on ``g`` (the tree holds them as they were read, and
        each has grown by a wall's thickness at most)."""
        return [self.ids[int(i)] for i in self.tree.query(g, "dwithin", distance=self.thick)]

    def _level(self, faces: _t.Iterable[int], cell) -> float:
        """The mean height of the corners ``faces`` have on ``cell``."""
        ids = np.array([i for f in faces for q in self.rings[f] for i in q])
        if not len(ids):
            return math.inf
        on = ids[shapely.dwithin(shapely.points([self.xy[i] for i in ids]), cell, 0.02)]
        return float(np.mean([self.z[i] for i in on])) if len(on) else math.inf

    def _walls(self, strip: _Strip, floors: _t.Sequence[int]
               ) -> tuple[list[CutFace], list[LineString], _t.Any]:
        """``(the faces the models show along strip, the ways to them, what lies up the step
        from the strip's edge there)`` (``geom/cut_lines.strip_faces``)."""
        ends = np.array([e for f in floors for q in self.rings[f] for e in _closed(q)])
        lines = shapely.linestrings([[self.xy[a], self.xy[b]] for a, b in ends.tolist()])
        near = shapely.dwithin(lines, strip.plan, self.thick)
        ends, lines = ends[near], shapely.STRtree(lines[near])
        own = shapely.union_all(lines.geometries).buffer(2.0 * _GRID_M)
        # (a rim between this ground and more open ground is low where a higher level begins
        # behind it: MEASURED KPHX 33.436066,-112.010615, the step a metre in front of the wall)
        high = [(self._line(e), max(self.z[e[0]], self.z[e[1]])) for f in self._about(strip.plan)
                if f not in floors for q in self.rings[f] for e in _closed(q)]
        higher = shapely.STRtree(np.array([g for g, _z in high], object))

        def upper_z(edge, z: tuple[float, float]) -> tuple[float, float]:
            top = max((high[int(i)][1] for i in higher.query(
                edge, "dwithin", distance=self.thick)), default=-math.inf)
            return max(z[0], top), max(z[1], top)

        def lower(p) -> float:
            return self._height([ends[int(lines.nearest(Point(p)))].tolist()], p)
        plans = [shapely.orient_polygons(p) for p in polygon_parts_with_area(strip.plan)]
        out, ways, above = [], [], []
        for r in (r for plan in plans for r in (plan.exterior, *plan.interiors)):
            ring = list(r.coords)[:-1]
            z = [self.z.get(self.at.get(self._cell(p)), math.nan) for p in ring]
            upper = [None if own.contains(e) else upper_z(e, (z[k], z[(k + 1) % len(ring)]))
                     for k, e in enumerate(map(LineString, _closed(ring)))]
            faces, to = strip_faces(ring, upper, lower, self.tris, self.s, self.step, self.thick,
                                    STEP_RISE_M)
            out += faces
            ways += [LineString(w) for w in to if w[0] != w[1]]
            line, at = LineString([*ring, *ring, ring[0]]), np.sort(
                [r.project(Point(p)) for p, _foot in to])
            runs = [t for t in np.split(at, np.flatnonzero(np.diff(at) > 2.0 * self.thick) + 1)
                    if len(t)]
            if len(runs) > 1 and runs[0][0] + r.length - runs[-1][-1] <= 2.0 * self.thick:
                runs[-1] = np.r_[runs[-1], runs.pop(0) + r.length]
            above += [shapely.ops.substring(line, max(0.0, t[0] - 0.5 * self.step),
                                            t[-1] + 0.5 * self.step) for t in runs]
        # (on the grid: a run that starts within a rounding of a corner it comes back to is
        # refused by the one-sided buffer, MEASURED RJTT)
        return out, ways, _area(*(shapely.make_valid(q.buffer(
            -self.thick, single_sided=True, join_style="mitre"))
            for q in shapely.set_precision(above, _GRID_M, mode="pointwise")))

    def _over(self, other: _Strip, strip: _Strip) -> bool:
        """Is ``other`` a strip beside a level a step above the one ``strip`` is at?"""
        return other.level > strip.level + STEP_RISE_M and self._slim(other.was)

    def _slim(self, cell) -> bool:
        """Is ``cell`` no wider than a wall can be?"""
        return 2.0 * cell.area < self.thick * cell.length / 2.0

    # -- the step ------------------------------------------------------------------------
    def _draw(self, k: int) -> None:
        """Strip ``k`` at its walls: the higher faces give way behind them, then its own
        level grows to them."""
        strip = self.strips[k]
        by = self._beside(strip.plan)
        floors = [f for f in by if self.ref[f] == strip.ref]
        if not floors:
            self.said["the level has no edge on it"] += 1
            return
        faces, ways, above = self._walls(strip, floors)
        if not faces:
            self.said["no wall stands there"] += 1
            return
        upper = [f for f in by if f not in floors and f not in self.still
                 and self._level([f], strip.plan) > strip.level + STEP_RISE_M]
        # (two walls that end no further apart than one is thick are a corner)
        def corner(a, b) -> bool:
            return math.dist(a[-1], b[0]) <= self.thick and LineString(a + b).is_simple
        lows: list = []
        for f in faces:
            if lows and corner(lows[-1], tuple(f.low)):
                lows[-1] += tuple(f.low)
            else:
                lows.append(tuple(f.low))
        if len(lows) > 1 and corner(lows[-1], lows[0]):
            lows[0] = lows.pop() + lows[0]
        lows = [LineString(q) for q in lows]
        behind = [q for f in lows for q in line_parts(f.offset_curve(
            -2.0 * self.s, join_style="mitre"))]
        # (a wall behind ground that stays: the step stays in front of that ground too)
        stays = _area(*(self.plan[f] for f in by if f in self.still))
        shut = [w.buffer(0.5 * self.step + self.s, cap_style="square") for w in ways
                if w.intersects(stays)]
        back = self._rim_back(strip, upper, _area(stays.buffer(2.0 * self.s, join_style="mitre"),
                                                  *shut), _both(self._front(behind), above))
        band = [q.buffer(-2.0 * self.s, single_sided=True, join_style="mitre") for q in lows]
        on = self._floor_on(strip, floors, _less(
            self._front(lows), _area(*map(shapely.make_valid, band))))
        if not (back or on):
            return
        strip.faces = faces
        for other in self.strips:           # (the same ground beside another level)
            if other.was is strip.was:
                other.plan = strip.plan

    def _heights(self, pts) -> np.ndarray:
        """The heights at the corners ``pts`` of a ring: a corner two edges make where they
        meet is no vertex, and lies between those beside it."""
        z = np.array([self.z.get(self.at.get(self._cell(p)), math.nan) for p in pts])
        on = np.flatnonzero(np.isfinite(z))
        return np.interp(np.arange(len(z)), on, z[on]) if len(on) else np.zeros(len(z))

    def _filled(self, strip: _Strip) -> None:
        """A gap all but a corner of which is at the height of the level round its top is that
        level's: what stands at the edge keeps its ground."""
        if strip.plan is not strip.was:
            return
        at = shapely.get_coordinates(strip.plan.exterior)[:-1]
        z = self._heights(at)
        up = z > z.max() - STEP_RISE_M
        long = np.hypot(*(np.roll(at, -1, axis=0) - at).T)
        if up.sum() > 2 and long[up & np.roll(up, -1)].sum() > 0.5 * long.sum():
            for cell in polygon_parts_with_area(_both(shapely.make_valid(
                    Polygon(at[up])), strip.plan)):
                self._over_to(strip, cell, float(z.max()) - 2.0 * STEP_RISE_M)

    def _joined(self) -> None:
        """Strips no wall is drawn at that lie beside each other, from one height down to one
        or with no step in them, are one strip: a rim at the top between two of them is no
        edge of anything (MEASURED KPHX 33.434650,-111.982480: a second row of teeth)."""
        bare = [s for s in self.strips if not s.faces and not s.plan.is_empty]
        first = list({id(s.was): s for s in bare}.values())
        ends = [(z.min(), z.max()) for s in first
                for z in [self._heights(shapely.get_coordinates(s.plan.boundary))]]
        tree = shapely.STRtree(np.array([s.plan for s in first], object))
        to = list(range(len(first)))

        def root(i: int) -> int:
            while to[i] != i:
                i = to[i]
            return i
        for i, j in zip(*tree.query(tree.geometries, "intersects"), strict=True):
            (lo, hi), (low, top) = ends[i], ends[j]
            if i < j and abs(hi - top) <= STEP_RISE_M and (
                    abs(lo - low) <= STEP_RISE_M or top - max(lo, low) <= STEP_RISE_M) and (
                    first[i].plan.intersection(first[j].plan).length > _TOUCH_M):
                to[root(j)] = root(i)
        groups: dict[int, list] = collections.defaultdict(list)
        for i, s in enumerate(first):
            groups[root(i)].append(s)
        for some in groups.values():
            of = [s.was for s in some]
            plan = _area(*(s.plan for s in some)) if len(of) > 1 else None
            if plan is None or plan.geom_type != "Polygon":
                continue
            for s in bare:
                if any(s.was is q for q in of):
                    s.plan = plan if s.was is of[0] else Polygon()
            self.said["strips joined"] += len(of) - 1

    def _straight(self, strip: _Strip) -> None:
        """The top of a step no wall is drawn at runs straight, to half of what a wall is
        thick: a pad's edge is read a metre at a time, and each of its corners was a tooth
        in the bank (MEASURED KPHX 33.434586,-111.982435: 90 m of them, 2.7 m high)."""
        for ring in [q for p in polygon_parts_with_area(strip.plan)
                     for q in (p.exterior, *p.interiors)]:
            at = list(ring.coords)[:-1]
            z = self._heights(at)
            if not np.ptp(z) > STEP_RISE_M:
                continue
            up = z > 0.5 * (z.min() + z.max())
            k = int(np.argmin(up))              # (from a point of the foot on)
            at, up = at[k:] + at[:k], np.r_[up[k:], up[:k], False]
            ends = np.flatnonzero(np.diff(up.astype(int)))
            for a, b in zip(ends[::2] + 1, ends[1::2] + 1, strict=True):
                top = LineString(at[a:b]) if b - a > 2 else None
                line = top and top.simplify(0.5 * self.thick)
                if top is None or line.equals(top):
                    continue
                for cell in shapely.get_parts(shapely.polygonize(shapely.get_parts(
                        shapely.union_all([top, line], grid_size=_GRID_M)))):
                    self._over_to(strip, _gridded(cell), float(z.min()))

    def _over_to(self, strip: _Strip, cell, foot: float) -> None:
        """The ``cell`` at the edge of ``strip`` to what lies on the other side of it: the
        face with most of it on its edge, or that gives it up to the strip."""
        by = [f for f in self._about(cell) if self.plan[f].intersects(cell)]
        if any(f in self.still and _both(self.plan[f], cell).area > _GRID_M for f in by):
            return
        if _both(strip.plan, cell).area > 0.5 * cell.area:
            up = [f for f in by if f not in self.still
                  and self._level([f], cell) > foot + STEP_RISE_M]
            f = max(up, key=lambda f: _along(cell, self.plan[f]), default=None)
            if f is None:
                return
            new, plan = {f: _area(self.plan[f], cell)}, _less(strip.plan, cell)
        else:
            new = {f: _less(self.plan[f], cell) for f in by
                   if _both(self.plan[f], cell).area > _GRID_M}
            plan = _area(strip.plan, cell)
        if plan.geom_type == "Polygon" and not self._refused("a straight edge", new):
            self.plan.update(new)
            for other in self.strips:
                if other.was is strip.was:
                    other.plan = plan
            self.said["straight"] += 1

    def _front(self, lines: _t.Iterable) -> _t.Any:
        """What lies within a wall's greatest thickness on the low side of ``lines``."""
        return _area(*(shapely.make_valid(q.buffer(
            self.thick, single_sided=True, join_style="mitre")) for q in lines))

    def _opened(self, g):
        """``g`` less what no DSF cell could tell from a line."""
        return _both(g.buffer(-self.s / 2.0, join_style="mitre").buffer(
            self.s / 2.0 + _GRID_M, join_style="mitre", mitre_limit=3.0), g)

    def _refused(self, what: str, new: _t.Mapping[int, _t.Any]) -> bool:
        """Do the changed faces ``new`` stay one piece each, and most of them?"""
        for f, g in new.items():
            exact = what == "the ground in a wall"      # (all that lies in it goes)
            why = ("comes apart" if g.geom_type != "Polygon" or not g.is_valid else
                   "closes on itself" if what != "the lower level" and not exact
                   and len(g.interiors) != len(self.plan[f].interiors) else
                   "is taken up" if g.is_empty or f not in self.carved and not exact
                   and g.area < 0.3 * self.plan[f].area else "")
            if why:
                self.said[f"{what} {why}"] += 1
                return True
        return False

    def _rim_back(self, strip: _Strip, upper: _t.Sequence[int], keep, room) -> bool:
        """The strip runs on under the higher faces ``upper`` as far as ``room``, clear of
        ``keep``."""
        others = [self.plan[f] for f in self._about(room) if f not in upper]
        near = [self.strips[int(i)] for i in self.over.query(room, "dwithin", distance=self.thick)]
        give = [q for q in near if q.was is not strip.was and self._over(q, strip)]
        taken = [q.plan for q in near if not any(q is g for g in give)]
        done = False
        for part in polygon_parts_with_area(self._opened(_less(room, _area(
                keep, strip.plan, *others, *taken)))):
            if _along(part, strip.plan) < 0.2:
                continue
            # (with no crack of a cell between it and the strip)
            part = _both(part.buffer(2.0 * _GRID_M, join_style="mitre"), _area(
                strip.plan, part, *(self.plan[f] for f in upper)))
            # (what it would leave of a face or a strip as crumbs goes too)
            for g in (*(self.plan[f] for f in upper), *(q.plan for q in give)):
                left = sorted(polygon_parts_with_area(_less(g, part)),
                              key=lambda g: g.area)[:-1]
                if left and sum(g.area for g in left) < self.crumb:
                    part = _area(part, *left)
            new = {f: g for f in upper for g in [_less(self.plan[f], part)]
                   if not g.equals(self.plan[f])}
            plan, rest = _area(strip.plan, part), [_less(q.plan, part) for q in give]
            if not self._refused("the higher level", new):
                self.plan.update(new)
                strip.plan, done = plan, True
                for q, g in zip(give, rest, strict=True):
                    q.plan = g
                self.said["rim back"] += 1
        return done

    def _floor_on(self, strip: _Strip, floors: _t.Sequence[int], room) -> bool:
        """The lower level's faces ``floors`` grow over the strip as far as ``room``, two
        cells short of the strip's far side."""
        edge = shapely.union_all([self.plan[f].boundary for f in floors]).buffer(2.0 * _GRID_M)
        far = strip.plan.boundary.difference(edge).buffer(2.0 * self.s, join_style="mitre")
        done = False
        for f in floors:
            along = line_parts(shapely.line_merge(MultiLineString(line_parts(
                self.plan[f].boundary.intersection(strip.plan.boundary, grid_size=_GRID_M)))))
            if not along:
                continue
            grown = _both(_area(*(q.buffer(self.thick, cap_style="flat", join_style="mitre")
                                  for q in along)), strip.plan)
            for part in polygon_parts_with_area(self._opened(_less(_both(grown, room), far))):
                if _along(part, self.plan[f]) < 0.2:
                    continue
                part = self._with_crumbs(self.plan[f], part)
                new = _area(self.plan[f], part)
                if not self._refused("the lower level", {f: new}):
                    self.plan[f] = new
                    strip.plan, done = _less(strip.plan, part), True
                    self.said["floor on"] += 1
        return done

    def _with_crumbs(self, floor, part):
        """``part`` with the crumbs of the strip ``floor`` would close round with it."""
        new = _area(floor, part)
        if new.geom_type != "Polygon" or len(new.interiors) <= len(floor.interiors):
            return part
        was = shapely.MultiPoint([Polygon(q).representative_point() for q in floor.interiors])
        holes = [Polygon(q) for q in new.interiors]
        return _area(part, *(h for h in holes if h.area < self.crumb and not h.intersects(was)))

    # -- the walls that hold ground --------------------------------------------------------
    def _at_holding(self) -> None:
        """The ground on the lines of the walls that hold it (owner 2026-12-30: exact on
        either side of the wall, no point shared across it): nothing lies in the room of the
        step, the lower ground goes on to the front, the higher to the back.  What is drawn
        at a face of the models stays as it is, and so do aircraft pavement and the part of a
        floor or a pad in the wall."""
        lines = [(w.lower_face, w.back_face) for w in self.holding]
        plans = [shapely.make_valid(Polygon([*a.coords, *b.coords])) for a, b in lines]
        room = _area(as_one(plans))
        near = shapely.STRtree(list(self.plans.values())).query(
            room, "dwithin", distance=self.thick)
        for f in sorted({list(self.plans)[int(i)] for i in near}.difference(self.ids)):
            self.ids.append(f)
            self.plan[f] = self.was[f] = _gridded(self.plans[f])
        self.tree = shapely.STRtree([self.plan[f] for f in self.ids])
        # (of a strip drawn at a wall of the models, what lies along the faces it was drawn at)
        beside = [_both(s.plan, _area(*(LineString(q).buffer(self.thick) for f in s.faces
                                        for q in (f.face, f.high))))
                  for s in self.strips if s.faces]
        kept = _area(*(g.buffer(self.thick, join_style="mitre") for g in beside))
        for slot in polygon_parts_with_area(room):      # (a row of walls that go on)
            row = [q for q, g in zip(lines, plans, strict=True) if g.intersects(slot)]
            sides = [_less(as_one([self._front([q.reverse()]) for q in side]), room)
                     for side in zip(*row, strict=True)]
            by = [f for f in self._about(slot) if f not in self.still or f in self.bands]
            at = {f: [self.plan[f].intersection(g).area for g in sides] for f in by}
            on = {f: int(np.argmax(a)) for f, a in at.items()}
            slot = _less(slot, kept)
            for f in by:
                # (what the wall cuts off as crumbs lies on its other side)
                if self.plan[f].intersection(slot).area <= _GRID_M ** 2:
                    continue
                if self.ref[f].startswith(OBJECT_FLOOR_REF):
                    # (the author's level ends where he drew it, one of ours at the wall's
                    # upper face, ``planar/author_pads._pads_ended``: MEASURED KPHX
                    # 33.436370,-111.987630, 76 m2 of his ground over a wall 2.2 m thick)
                    self.said["a floor goes on in the wall"] += 1
                    continue
                new = sorted(polygon_parts_with_area(_less(self.plan[f], slot)),
                             key=lambda g: g.area)
                self._take("the ground in a wall", f, shapely.MultiPolygon(new) if not new or any(
                    g.area > self.crumb and not self._slim(g) for g in new[:-1]) else new[-1])
            for k, side in enumerate(sides):
                free = _less(side, _area(kept, *(self.plan[f] for f in self._about(side))))
                for cap in ("flat", "square"):      # (then what is left between two of them)
                    # (an author's level ends where he drew it, on this side of a wall too)
                    for f in (f for f in by if on[f] == k
                              and not self.ref[f].startswith(OBJECT_FLOOR_REF)):
                        free = self._on_to(f, free, cap, at[f][k] <= self.crumb)
        for s in self.strips:                       # (a rim goes with the ground it bounds)
            if s.rims and s.plan.dwithin(room, self.step):
                self.replanned.add(id(s))
                near = _less(_both(s.plan.buffer(self.step, join_style="mitre"), room), kept)
                s.plan = _less(_area(s.plan, near), _area(*(
                    self.plan[f] for f in self._about(s.plan))))

    def _on_to(self, f: int, free, cap: str, few: bool):
        """``free`` less what of it the face ``f`` goes on over: straight out of its edge; one
        with a ``few`` crumbs on this side of the wall not along pavement a step off (MEASURED
        KBIL 45.803790,-108.542110: the ramp before a wall went on behind it and drew the
        apron there 0.9 m down)."""
        edge = line_parts(shapely.line_merge(MultiLineString(line_parts(
            self.plan[f].boundary.intersection(free.buffer(2.0 * _GRID_M))))))
        if not edge:
            return free
        for part in polygon_parts_with_area(_both(_area(*(q.buffer(
                self.thick, cap_style=cap, join_style="mitre") for q in edge)), free)):
            part = self._with_crumbs(self.plan[f], part)
            p = part.representative_point().coords[0]
            z, *paved = (self._height([[*q, q[0]] for q in self.rings[g]], p) for g in (
                f, *(g for g in self._beside(part) if few and g in self.still - self.bands)))
            if any(abs(z - q) > STEP_RISE_M for q in paved):
                continue
            if part.boundary.intersection(self.plan[f]).length > _TOUCH_M and self._take(
                    "the ground at a wall", f, _area(self.plan[f], part)):
                free = _less(free, part)
        return free

    def _take(self, what: str, f: int, new) -> bool:
        """The face ``f`` is ``new``, unless that is refused."""
        if self._refused(what, {f: new}):
            self.missed.append((what, f, tuple(self.plan[f].representative_point().coords[0])))
            return False
        self.plan[f] = new
        self.held.add(f)
        self.said[what] += 1
        return True

    # -- the surface ---------------------------------------------------------------------
    def drawn(self):
        """The surface with every strip at its walls; the same object where none is."""
        self.strips, self.missed, self.held = self._strips(), [], set()
        self.replanned: set[int] = set()
        if not self.strips and not self.holding:
            return self.surface
        self.over = shapely.STRtree([s.plan for s in self.strips])
        for s in self.strips:
            s.level = self._level([f for f in self._beside(s.plan) if self.ref[f] == s.ref], s.plan)
        for k in range(len(self.strips)):
            self._draw(k)
        for s in [s for s in self.strips if not s.faces]:
            self._filled(s)
        self._joined()
        for s in [s for s in self.strips if not s.faces]:
            self._straight(s)
        if self.holding:
            self._at_holding()
        drawn = [s for s in self.strips if s.faces]
        moved = [s for s in self.strips if s.faces or s.plan is not s.was]
        self.cuts = [WalledCut(f"{s.ref}@{k}", s.ref,
                               OBJECT_FLOOR_WALL_REF + s.ref[len(OBJECT_FLOOR_REF):],
                               tuple(s.was.exterior.coords)[:-1], tuple(s.faces))
                     for k, s in enumerate(drawn)]
        return self._result(moved) if moved or any(
            g is not self.was[f] for f, g in self.plan.items()) else self.surface

    def _carried(self, plan, was, rings: _t.Sequence[_t.Sequence[int]]) -> list[list[tuple]]:
        """The rings of ``plan`` through the foot of each vertex of ``rings`` (those of the
        plan ``was``) left behind where it grew or gave way:
        a level that is no plane keeps its shape as far as it goes on (MEASURED KPHX
        33.436303,-111.998064: a ramp drawn straight from end to end stood 0.08 m high)."""
        corners = shapely.MultiPoint(shapely.get_coordinates(plan.boundary))
        ids = [i for q in rings for i in q]
        at = shapely.points([self.xy[i] for i in ids])
        far = shapely.distance(at, plan.boundary)
        ways = [shapely.shortest_line(p, plan.boundary) for p in at[
            (far > 2.0 * _GRID_M) & (far < 2.0 * self.thick)]]
        foot = shapely.set_precision([shapely.get_point(w, 1) for w in ways if plan.intersects(
            mid := w.interpolate(0.5, normalized=True)) != was.intersects(mid)], _GRID_M)
        foot = [p for p in foot if not p.dwithin(corners, self.step)]
        out = []
        for q in (plan.exterior, *plan.interiors):
            pts = list(q.coords)[:-1]
            along = {q.project(Point(p)): p for p in pts}
            for p in foot:
                t = q.project(p)
                if p.dwithin(q, 1.5 * _GRID_M) and min(abs(t - k) for k in along) > self.step:
                    along[t] = (p.x, p.y)
            out.append([along[t] for t in sorted(along)])
        return out

    def _ids(self, ring, runs: _t.Sequence[_t.Sequence[int]], was=None) -> list[int]:
        """The vertices at the corners ``ring``, a new one at the height of ``runs`` there,
        or on the face of the plan ``was`` they bound where that has ground."""
        out = []
        for p in ring:
            i = self.at.get(self._cell(p))
            if i is None:
                i, self.next_id = self.next_id, self.next_id + 1
                self.at[self._cell(p)], self.xy[i] = i, p
                self.z[i] = self._height(runs, p) if was is None or not was.contains(
                    Point(p)) or was.boundary.dwithin(Point(p), 2.0 * _GRID_M) else (
                    self._on_face(runs, p))
            out.append(i)
        return out

    def _on_face(self, rings: _t.Sequence[_t.Sequence[int]], p) -> float:
        """The height at ``p`` of the face with the closed ``rings``, as it is drawn."""
        z = {self.xy[i]: self.z[i] for q in rings for i in q}
        tris = shapely.get_parts(shapely.constrained_delaunay_triangles(
            Polygon(self._line(rings[0]), [self._line(q) for q in rings[1:]])))
        a, b, c = list(tris[int(np.argmin(shapely.distance(tris, Point(p))))].exterior.coords)[:3]
        u, v = np.linalg.solve([[b[0] - a[0], c[0] - a[0]], [b[1] - a[1], c[1] - a[1]]],
                               [p[0] - a[0], p[1] - a[1]])
        return float(z[a] + u * (z[b] - z[a]) + v * (z[c] - z[a]))

    def _cornered(self, ids: _t.Sequence[int]) -> list[int]:
        """The ring ``ids`` without the new vertices it runs straight on through, in height
        too."""
        out = list(ids)
        for i in [i for i in ids if i >= self.first]:
            k = out.index(i)
            ends, p = (out[k - 1], out[(k + 1) % len(out)]), Point(self.xy[i])
            if len(out) > 3 and self._line(ends).dwithin(p, 1.5 * _GRID_M) and abs(
                    self._height([ends], p) - self.z[i]) < _GRID_M:
                out.pop(k)
        return out

    def _level_with_still(self, fresh: _t.Iterable[int], new: _t.Collection[int],
                          own: _t.Collection[int]) -> None:
        """A new vertex on an edge there was is at that edge's height: of ground that stays,
        then of a face as it was, then of the changed ones ``new``; one of ``own``, at a wall
        that holds ground, at none a step from its own (that is the wall's other side)."""
        edges = [e for f in sorted(self.ids, key=lambda f: (f not in self.still, f in new))
                 for q in self.rings[f] for e in _closed(q)]
        tree = shapely.STRtree([self._line(e) for e in edges])
        for i in fresh:
            on = tree.query(Point(self.xy[i]), "dwithin", distance=2.0 * _GRID_M)
            for k in sorted(on.tolist()):
                z = self._height([edges[k]], self.xy[i])
                if i not in own or abs(z - self.z[i]) <= STEP_RISE_M:
                    self.z[i] = z
                    break

    def _level_on_changed(self, ends: _t.Collection[int], new: _t.Mapping[int, list]) -> None:
        """A corner of a strip, ``ends``, on an edge the changed faces ``new`` have now is at
        that edge's height, not at the rim's (MEASURED KPHX 33.436166,-111.994450: 5.7 m)."""
        ends = sorted(set(ends).difference(i for v in new.values() for q in v for i in q))
        edges = [e for f in sorted(new) for q in new[f] for e in _closed(q)]
        tree = shapely.STRtree([self._line(e) for e in edges])
        for i in ends:
            on = tree.query(Point(self.xy[i]), "dwithin", distance=1.5 * _GRID_M)
            if len(on):
                self.z[i] = self._height([edges[k] for k in on.tolist()], self.xy[i])

    def _through(self, ids: _t.Sequence[int], fresh: list[int], tree) -> list[int]:
        """The ring ``ids`` through every new vertex on its edges."""
        out = []
        for a, b in _closed(ids):
            out.append(a)
            line = self._line((a, b))
            on = {fresh[int(i)]: 0.0 for i in tree.query(line, "dwithin", distance=1.5 * _GRID_M)}
            on = {i: line.project(Point(self.xy[i])) for i in on if i not in ids}
            out += [i for i, t in sorted(on.items(), key=lambda q: q[1])
                    if _GRID_M < t < line.length - _GRID_M]
        return _despiked(out)

    def _result(self, drawn: _t.Sequence[_Strip]):
        old = {f: self.rings[f] for f in self.ids}
        new = {f: [self._ids(q, [[*r, r[0]] for r in old[f]], self.was[f])
                   for q in self._carried(g, self.was[f], old[f])]
               for f, g in self.plan.items() if not g.equals(self.was[f])}
        bounds = {k: [self._ids(list(q.coords)[:-1], [self.rims[b] for b in s.rims])
                      for p in polygon_parts_with_area(s.plan) for q in (p.exterior, *p.interiors)]
                  for k, s in enumerate(drawn) if s.rims}
        new = {f: [self._cornered(q) for q in v] for f, v in new.items()}
        bounds = {k: [self._cornered(q) for q in v] for k, v in bounds.items()}
        fresh = sorted({i for v in (*new.values(), *bounds.values()) for q in v for i in q
                        if i >= self.first})
        self._level_with_still(fresh, new, {i for f in self.held & new.keys() for q in new[f]
                                            for i in q})
        self._level_on_changed({i for k, v in bounds.items() if id(drawn[k]) in self.replanned
                                for q in v for i in q if i >= self.first}, new)
        tree = shapely.STRtree([Point(self.xy[i]) for i in fresh])
        for f in self.ids:
            rings = new.get(f, old[f])
            if f in new or len(tree.query(self.plan[f].boundary, "dwithin",
                                          distance=1.5 * _GRID_M)):
                self.rings[f] = [self._through(q, fresh, tree) for q in rings]
        rims = self._rims(drawn, {k: [self._through(q, fresh, tree) for q in v]
                                  for k, v in bounds.items()})
        live = {i for r in self.rings.values() for q in r for i in q} | {
            i for b in rims for i in b.vertices}
        self._note_gone(old, live)
        verts = [v for v in self.surface.vertices if v.id in live] + [
            SurfaceVertex(i, self.to_ll(*self.xy[i]), self.z[i]) for i in fresh if i in live]
        return _dc.replace(self.surface, vertices=tuple(verts), breaklines=tuple(rims), faces=tuple(
            _dc.replace(f, ring=tuple(self.rings[f.id][0]),
                        holes=tuple(map(tuple, self.rings[f.id][1:]))) for f in self.surface.faces))

    def _rims(self, drawn: _t.Sequence[_Strip], bounds: _t.Mapping[int, list]) -> list:
        """Every breakline, the rims of the strips ``drawn`` along what bounds them now
        (``bounds``) and is no edge of the lower level."""
        level: dict[str, set] = collections.defaultdict(set)
        for f in self.ids:
            level[self.ref[f]] |= {frozenset(e) for q in self.rings[f] for e in _closed(q)}
        edges = {b: {frozenset(e) for e in zip(v, v[1:], strict=False)}
                 for b, v in self.rims.items()}
        changed = set()
        for k, rings in bounds.items():
            strip = drawn[k]
            was = strip.was.boundary.buffer(2.0 * _GRID_M)
            rim = shapely.union_all([self._line(tuple(e)) for b in strip.rims
                                     for e in edges[b]]).buffer(2.0 * _GRID_M)
            for b in strip.rims:
                edges[b] = {e for e in edges[b] if not was.contains(self._line(tuple(e)))}
            # (along what bounded the strip and was no rim there is none now)
            edges[strip.rims[0]] |= {
                e for e in {frozenset(e) for q in rings for e in _closed(q)} - level[strip.ref]
                if rim.contains(line := self._line(tuple(e))) or not was.contains(line)}
            changed |= set(strip.rims)
        # (a rim of another level the ground or the step now runs over is none)
        over = _area(*(_less(g, self.was[f]) for f, g in self.plan.items()
                       if g is not self.was[f]), *(_less(s.plan, s.was) for s in drawn)
                     ).buffer(-2.0 * _GRID_M)
        shapely.prepare(over)
        for b in edges:
            under = {e for e in edges[b] if over.intersects(self._line(tuple(e)))}
            if under:
                edges[b] -= under
                changed.add(b)
        out, free = [], max((b.id for b in self.surface.breaklines), default=0) + 1
        for b in self.surface.breaklines:
            if b.id not in changed:
                out.append(b)
                continue
            name = {self.xy[i]: i for e in edges[b.id] for i in e}
            runs = line_parts(shapely.line_merge(MultiLineString(
                [self._line(tuple(e)) for e in edges[b.id] if len(e) == 2])))
            for k, run in enumerate(runs):
                out.append(_dc.replace(b, id=free if k else b.id,
                                       vertices=tuple(name[q] for q in run.coords)))
                free += k > 0
        return out

    def _note_gone(self, old: _t.Mapping[int, list], live: _t.Collection[int]) -> None:
        """:attr:`gone`, and the rings that would not be read back whole."""
        for f, rings in old.items():
            lost = {i for q in rings for i in q} - live - self.gone.keys()
            now = [i for q in self.rings[f] for i in q]
            for i in lost:
                self.gone[i] = min(now, key=lambda j, i=i: math.dist(self.xy[i], self.xy[j]))
            if self.rings[f] is not rings and not all(ring_is_simple(written_at(
                    [self.to_ll(*self.xy[i]) for i in q], self.surface)) for q in self.rings[f]):
                self.said["RING FOLDED"] += 1

    def line(self, icao: str) -> str:
        return (f"[{icao}] step at the wall (#2356): {len(self.cuts)} of {len(self.strips)} "
                f"strip(s) drawn at {sum(len(c.faces) for c in self.cuts)} wall(s) of the models; "
                + ", ".join(f"{k} {n}" for k, n in sorted(self.said.items())))

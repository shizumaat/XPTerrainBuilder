"""THE LAST STAGES' NEW FACES, ADDED TO THE SOLVED MAP (owner 2026-12-24 "no
step done twice"; ``late_stage.run_last_stages``).

A road that runs on past the patch's edge, a ramp foot's run-out and a car lot
stand on ground no face holds, so they are ADDED to the map the base solve
read (:func:`append_cells`): no standing vertex, edge end or face id changes,
and a level of the base is that vertex's level here by its id.

HOW A PIECE MEETS WHAT STANDS.  Its corner within the weld spacing of a
standing vertex IS that vertex, and a side that passes one as close runs
through it; a corner within the stand-off of a standing edge lands on the
edge; the ring then follows the standing edges between them, and
a sliver of bare ground left between the two is the piece's.  A corner in the
middle of a standing edge SPLITS it: the old edge id is its first half, a new
one its second, in the rings of both faces and in every breakline on it
(:attr:`Added.splits`).

WHAT IS UNKNOWN THERE (:func:`unknowns`): the vertices only the new faces
carry, and a standing vertex on a new road's edge that nothing but a bank
carries -- the bank stops at the road's edge and follows it (RULINGS
2026-11-04, 2026-12-12a "roads lead").  Every other vertex stands; a split
vertex takes its edge's level between the two ends.

:func:`window` is the map of some faces alone, ids kept: what the constraint
generators read for the new faces."""
from __future__ import annotations

import collections.abc as _abc
import copy as _copy
import dataclasses as _dc
import time
import typing as _t

import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
from shapely.strtree import STRtree

from ..constraints.ramp_runout import stand_off_m
from ..geom.collapsed_spike import without_collapsed_spikes
from ..geom.parts import polygon_parts_with_area
from ..law import Law
from ..law.tables import snap_margin_m
from ..model.planar import (
    Edge,
    EdgeKind,
    face_vertex_set,
    is_collar_ref,
    is_pit_bank_ref,
    validate,
)
from ..planar.build import cell_marks, region_face, vertex_records
from ..planar.overlay import Region, cell_region, ring_reader
from ..planar.ribbons import _grid_parts

__all__ = ["Added", "append_cells", "late_problem", "unknowns", "window"]

#: metres: a point ON a line, a coordinate the overlay computed
_ON_M = 1e-6
#: passes a piece's ring may take to settle on the standing nodes
_SETTLE_PASSES = 4


@_dc.dataclass(frozen=True)
class Added:
    """What :func:`append_cells` added: the new faces and vertices, and each
    vertex set into a STANDING edge ``{vertex: (a, b, t)}`` (``t`` along the
    edge ``a -> b`` as it stood)."""

    faces: frozenset[int]
    vertices: frozenset[int]
    splits: dict[int, tuple[int, int, float]]
    report: dict[str, _t.Any]


class _Table:
    """The map's tables while pieces are added: copies, the edges by their
    vertex pair, and a tree over the edges and the faces that stood first."""

    def __init__(self, pm) -> None:
        self.xy = {i: v.xy for i, v in pm.vertices.items()}
        self.at = {tuple(p): i for i, p in self.xy.items()}
        self.edges = dict(pm.edges)
        self.rings = {i: [list(f.ring), *(list(h) for h in f.holes)]
                      for i, f in pm.faces.items()}
        self.pair = {e.length_key: i for i, e in self.edges.items()}
        self.eids = list(self.edges)
        self.tree = STRtree(shapely.linestrings(
            [[self.xy[self.edges[i].a], self.xy[self.edges[i].b]] for i in self.eids]))
        self.polys = [Polygon([self.xy[v] for v in pm.ring_vertices(f.ring)],
                              [[self.xy[v] for v in pm.ring_vertices(h)] for h in f.holes])
                      for f in pm.faces.values()]
        self.ftree = STRtree(self.polys)
        self.fids = list(pm.faces)
        self.new_edges: list[int] = []            # added since, or a split's second half
        self.fresh: _t.Any = None                 # their lines (``None``: to be read again)
        self.new_polys: list[Polygon] = []
        self.root: dict[int, int] = {}            # a second half -> the edge it was cut from
        self.nv = max(self.xy, default=-1) + 1
        self.ne = max(self.edges, default=-1) + 1
        self.nf = max(self.rings, default=-1) + 1

    def mark(self) -> dict[str, _t.Any]:
        """The tables as they stand, for :meth:`back`."""
        return {k: _copy.copy(getattr(self, k)) for k in (
            "xy", "at", "edges", "rings", "pair", "new_edges", "root", "nv", "ne")}

    def back(self, mark: dict[str, _t.Any]) -> None:
        """The tables as :meth:`mark` read them: a piece that finds no room
        leaves no vertex of its own (the solve reads the ids without a gap)
        and no edge split."""
        self.__dict__.update(mark, fresh=None)

    def line(self, i: int) -> LineString:
        e = self.edges[i]
        return LineString([self.xy[e.a], self.xy[e.b]])

    def edges_near(self, g, reach: float) -> list[int]:
        got = {self.eids[int(i)] for i in self.tree.query(g, predicate="dwithin",
                                                          distance=reach)}
        if self.fresh is None:
            self.fresh = shapely.linestrings([[self.xy[self.edges[i].a], self.xy[self.edges[i].b]]
                                              for i in self.new_edges]) if self.new_edges else []
        if self.new_edges:
            got.update(self.new_edges[int(k)] for k in
                       shapely.dwithin(self.fresh, g, reach).nonzero()[0])
        return sorted(i for i in got if self.line(i).distance(g) <= reach)

    def standing(self, g, reach: float):
        """The union of the faces within ``reach`` of ``g`` (never of the
        whole airport's)."""
        near = [self.polys[int(i)] for i in self.ftree.query(g, predicate="dwithin",
                                                             distance=reach)]
        near += [q for q in self.new_polys if q.distance(g) <= reach]
        return unary_union([q if q.is_valid else q.buffer(0) for q in near])

    def regions(self, pm, g, reach: float) -> list[Region]:
        """The standing faces within ``reach`` of ``g``."""
        got = []
        for i in sorted(self.ftree.query(g, predicate="dwithin", distance=reach).tolist()):
            f = pm.faces[self.fids[i]]
            got.append(Region(f.role, f.ref, self.polys[i], f.code_number, f.code_letter,
                              f.side, "cell"))
        return got

    def vertex(self, p) -> int:
        """The vertex at ``p``: the one there, one set into the edge there
        (the edge split), else a new one."""
        p = (float(p[0]), float(p[1]))
        v = self.at.get(p)
        if v is not None:
            return v
        on = self.edges_near(Point(p), _ON_M)
        for i in on:
            for q in (self.edges[i].a, self.edges[i].b):
                if Point(self.xy[q]).distance(Point(p)) <= _ON_M:
                    return q
        v, self.nv = self.nv, self.nv + 1
        self.at[p], self.xy[v] = v, p
        if on:
            self._split(on[0], v)
        return v

    def _split(self, eid: int, v: int) -> None:
        """``v`` set into edge ``eid``, in the rings of both its faces."""
        e, new = self.edges[eid], self.ne
        self.ne += 1
        # the halves run a -> v and b -> v (I2: the smaller id first)
        self.edges[eid] = _dc.replace(e, b=v)
        self.edges[new] = Edge(new, e.b, v, e.right_face, e.left_face, e.kind)
        del self.pair[e.length_key]
        self.pair[self.edges[eid].length_key] = eid
        self.pair[self.edges[new].length_key] = new
        self.root[new] = self.root.get(eid, eid)
        self.new_edges.append(new)
        self.fresh = None
        for f, order in ((e.left_face, (eid, new)), (e.right_face, (new, eid))):
            if f is not None:
                self.rings[f] = [[q for i in cyc for q in (order if i == eid else (i,))]
                                 for cyc in self.rings[f]]

    def free(self, vs: _t.Sequence[int]) -> bool:
        """May a face stand on the left of the ring ``vs``?"""
        for a, b in zip(vs, [*vs[1:], vs[0]], strict=True):
            i = self.pair.get((a, b) if a < b else (b, a))
            if i is not None:
                e = self.edges[i]
                if (e.left_face if a == e.a else e.right_face) is not None:
                    return False
        return len(set(vs)) == len(vs) >= 3

    def walk(self, vs: _t.Sequence[int], fid: int) -> list[int]:
        """The ring ``vs`` as edges, face ``fid`` on its left."""
        out = []
        for a, b in zip(vs, [*vs[1:], vs[0]], strict=True):
            key = (a, b) if a < b else (b, a)
            i = self.pair.get(key)
            if i is None:
                i, self.ne = self.ne, self.ne + 1
                self.edges[i] = Edge(i, *key, None, None, EdgeKind.BOUNDARY)
                self.pair[key] = i
                self.new_edges.append(i)
                self.fresh = None
            side = "left_face" if a == key[0] else "right_face"
            self.edges[i] = _dc.replace(self.edges[i], **{side: fid})
            out.append(i)
        return out


def _settled(t: _Table, poly: Polygon, weld: float, off: float) -> list[Polygon]:
    """``poly`` on what stands beside it (module doc): the parts of it whose
    every corner is a standing vertex, a point on a standing edge or bare
    ground, and the bare slivers between; a fold of no width along a standing
    edge (two edges of ``poly`` landed on one) is none of it."""
    stands = t.standing(poly, 2.0 * off)
    parts = [poly]
    for _pass in range(_SETTLE_PASSES):
        body = unary_union(parts)
        near = t.edges_near(body, off)
        nodes = {v: Point(t.xy[v]) for i in near for v in (t.edges[i].a, t.edges[i].b)}
        lines = {i: t.line(i) for i in near}
        cuts: dict[int, set] = {i: set() for i in near}
        put: list[Point] = []

        def land(p, nodes=nodes, lines=lines, cuts=cuts, put=put):
            q = Point(p)
            v = min(nodes, key=lambda i: nodes[i].distance(q), default=None)
            if v is not None and nodes[v].distance(q) <= weld:
                return t.xy[v]
            i = min(lines, key=lambda i: lines[i].distance(q), default=None)
            if i is not None and _ON_M < lines[i].distance(q) <= off:
                q = lines[i].interpolate(lines[i].project(q))
                if any(Point(t.xy[e]).distance(q) <= weld for e in (t.edges[i].a, t.edges[i].b)):
                    return min((t.xy[e] for e in (t.edges[i].a, t.edges[i].b)),
                               key=lambda c: Point(c).distance(q))
            for r in put:
                if r.distance(q) < 0.5 * weld:
                    q = r
                    break
            else:
                put.append(q)
            if i is not None and lines[i].distance(q) <= _ON_M:
                cuts[i].add((q.x, q.y))
            return (q.x, q.y)

        def ring(coords, nodes=nodes, land=land):
            """The ring landed, and through each standing vertex it passes
            closer than two vertices may stand."""
            cs, out = [land(c) for c in coords], []
            for a, b in zip(cs, [*cs[1:], cs[0]], strict=True):
                out.append(a)
                if a != b:
                    seg = LineString([a, b])
                    out.extend(t.xy[v] for _at, v in sorted(
                        (seg.project(p), v) for v, p in nodes.items() if p.distance(seg) <= weld
                        and min(p.distance(Point(a)), p.distance(Point(b))) > weld))
            return out
        was = {shapely.normalize(g).wkb for g in parts}
        landed = [g for q in parts for g in polygon_parts_with_area(shapely.make_valid(Polygon(
            ring(q.exterior.coords[:-1]),
            [h for h in (ring(r.coords[:-1]) for r in q.interiors)
             if len(set(h)) >= 3])))]
        if not landed:
            return []
        body = unary_union(landed)
        noded = unary_union([*(LineString(sorted(
            [*lines[i].coords, *cuts[i]], key=lambda c, i=i: lines[i].project(Point(c))))
            for i in near), body.boundary])
        reach, got = body.buffer(off), []
        for cell in shapely.get_parts(shapely.polygonize([noded])):
            r = cell.representative_point()
            if stands.contains(r):
                continue
            if body.contains(r) or (reach.covers(cell) and cell.buffer(-0.5 * off).is_empty):
                got.append(cell)
        parts = [q for q in map(without_collapsed_spikes, polygon_parts_with_area(unary_union(got)))
                 if not q.is_empty]
        if {shapely.normalize(g).wkb for g in parts} == was:
            break
    return parts


def _ring_nodes(t: _Table, coords) -> list[int]:
    """The ring ``coords`` (open) as vertex ids, each standing vertex its
    segments pass set in (an overlay may drop a collinear node)."""
    vs = [t.vertex(c) for c in coords]
    out: list[int] = []
    for a, b in zip(vs, [*vs[1:], vs[0]], strict=True):
        if a == b:
            continue
        out.append(a)
        seg = LineString([t.xy[a], t.xy[b]])
        mid = {v for i in t.edges_near(seg, _ON_M) for v in (t.edges[i].a, t.edges[i].b)
               if v not in (a, b) and seg.distance(Point(t.xy[v])) <= _ON_M}
        out.extend(sorted(mid, key=lambda v, seg=seg: seg.project(Point(t.xy[v]))))
    return out


def append_cells(pm, cells: _t.Sequence[_t.Any], law: Law, airport,
                 meets: bool = True) -> tuple[_t.Any, Added]:
    """``pm`` with a face for every one of ``cells`` (module docstring), each
    less the standing faces it touches and the tile seam's bands.  Cells that
    do not ``meets`` what stands (a car lot, cut free of it) land on nothing."""
    ident = law.tables.emit.identity
    grid = float(ident.min_distinct_spacing_m)
    small = (grid * float(law.tables.emit.terrace.sliver_area_factor)) ** 2
    weld, off = float(ident.weld_spacing_m), stand_off_m(law)
    t = _Table(pm)
    bands = unary_union([Polygon(r) for r in pm.seam_band_rings])
    faces = dict(pm.faces)
    rep = {"cells": len(cells), "faces": 0, "small": 0, "refused": [], "area_m2": 0.0}
    rings_of = ring_reader(airport, law, cells, t.regions(
        pm, unary_union([Polygon(c.ring, c.holes) for c in cells]), snap_margin_m(law)))
    for c in cells:
        region = cell_region(c)
        outer, *holes = (r.coords for r in rings_of([region]))
        body = shapely.make_valid(Polygon(outer, holes)).difference(bands).difference(
            t.standing(region.polygon, 0.0))
        for q in _grid_parts(body, grid):
            for part in _settled(t, q, weld, off) if meets else [q]:
                part = orient(part, sign=1.0)
                if part.area < small:
                    rep["small"] += 1
                    continue
                stood = t.mark()
                rings = [_ring_nodes(t, r.coords[:-1]) for r in (part.exterior, *part.interiors)]
                if not all(t.free(r) for r in rings):
                    t.back(stood)
                    p = part.representative_point()
                    rep["refused"].append((str(c.ref), p.x, p.y, round(part.area, 2)))
                    continue
                fid, t.nf = t.nf, t.nf + 1
                walked = [t.walk(r, fid) for r in rings]
                t.rings[fid] = walked
                faces[fid] = region_face(fid, region, tuple(walked[0]),
                                         tuple(tuple(h) for h in walked[1:]))
                t.new_polys.append(part)
                rep["faces"] += 1
                rep["area_m2"] += part.area
    rep["area_m2"] = round(rep["area_m2"], 1)
    return _rebuilt(pm, t, faces, cells, law, airport, rep)


def _rebuilt(pm, t: _Table, faces: dict, cells, law: Law, airport, rep: dict
             ) -> tuple[_t.Any, Added]:
    """The map read back off the tables ``t``."""
    new_f = frozenset(faces) - frozenset(pm.faces)
    for i, f in list(faces.items()):
        if t.rings[i] != [list(f.ring), *(list(h) for h in f.holes)]:
            faces[i] = _dc.replace(f, ring=tuple(t.rings[i][0]),
                                   holes=tuple(tuple(h) for h in t.rings[i][1:]))
    touched: dict[int, set[int]] = {}
    for f in faces:
        if faces[f] is not pm.faces.get(f):
            for v in (v for cyc in t.rings[f] for i in cyc for v in (t.edges[i].a, t.edges[i].b)):
                touched.setdefault(v, set()).add(f)
    vertices = dict(pm.vertices)
    for v, fs in touched.items():
        if v in vertices and not fs <= set(vertices[v].incident_faces):
            vertices[v] = _dc.replace(vertices[v], incident_faces=tuple(
                sorted(fs.union(vertices[v].incident_faces))))
    fresh = sorted(set(t.xy) - set(pm.vertices))
    seam = pm.seam_vertices
    if fresh:
        got, seam_new = vertex_records(airport, law, {v: t.xy[v] for v in fresh}, touched, faces,
                                       pm.seam_band_rings, pm.walls)
        vertices.update(got)
        seam = seam | seam_new
    # each base edge's own pieces, in order from its first end
    pieces: dict[int, list[int]] = {}
    for new, root in t.root.items():
        pieces.setdefault(root, [root]).append(new)
    splits: dict[int, tuple[int, int, float]] = {}
    for root in [r for r in pieces if r in pm.edges]:
        e = pm.edges[root]
        line = LineString([t.xy[e.a], t.xy[e.b]])
        pieces[root].sort(key=lambda i, line=line: line.project(t.line(i).centroid))
        for v in {v for i in pieces[root] for v in (t.edges[i].a, t.edges[i].b)} - {e.a, e.b}:
            splits[v] = (e.a, e.b, float(line.project(Point(t.xy[v]), normalized=True)))
    lines = dict(pm.breaklines)
    for i, b in pm.breaklines.items():
        if any(e in pieces for e in b.edges):
            at = b.vertices(pm)
            lines[i] = _dc.replace(b, edges=tuple(
                q for k, e in enumerate(b.edges) for q in (
                    pieces.get(e, [e]) if at[k] == pm.edges[e].a else pieces.get(e, [e])[::-1])))
    rep["splits"] = len(splits)
    rep["vertices"] = len(fresh)
    marks = cell_marks(cells)
    out = _dc.replace(pm, vertices=vertices, edges=t.edges, faces=faces, breaklines=lines,
                      seam_vertices=seam,
                      # the road the core mesh draws, where no new face stands now
                      road_cut_ground=_uncovered(pm.road_cut_ground, t.new_polys,
                                                 snap_margin_m(law)),
                      pad_roads=pm.pad_roads | marks["pad_roads"],
                      ramp_runouts={**pm.ramp_runouts, **marks["ramp_runouts"]})
    return out, Added(new_f, frozenset(fresh), splits, rep)


def _uncovered(points: tuple, polys: list[Polygon], margin: float) -> tuple:
    """``points`` further than ``margin`` from every one of ``polys``."""
    if not points or not polys:
        return points
    held = STRtree(polys).query(shapely.points([p[:2] for p in points]),
                                predicate="dwithin", distance=margin)[0]
    held = set(held.tolist())
    return tuple(p for i, p in enumerate(points) if i not in held)


def _is_bank(f) -> bool:
    """A bank: a pit's, a pad's collar.  (A floor's WALL strip is none: the wall
    is the step, and its foot stands on the ground.)"""
    return is_pit_bank_ref(f.ref) or is_collar_ref(f.ref)


def unknowns(pm, added: Added, leads: bool = True) -> tuple[frozenset[int], frozenset[int]]:
    """``(the vertices the late solve moves, the standing ones among them)``:
    what only the new faces carry, and, where they ``leads`` a bank, what else
    only a bank carries on their edge (module docstring)."""
    free: set[int] = set()
    for f in added.faces:
        for v in face_vertex_set(pm, pm.faces[f]):
            rest = [pm.faces[q] for q in pm.vertices[v].incident_faces if q not in added.faces]
            if not rest or leads and v not in pm.seam_vertices and all(map(_is_bank, rest)):
                free.add(v)
    return frozenset(free), frozenset(free - added.vertices)


def window(pm, faces: _t.AbstractSet[int]):
    """``pm`` with the faces of ``faces`` and those that touch them alone, on
    registries of its own; every id is kept."""
    keep = {q for f in faces for v in face_vertex_set(pm, pm.faces[f])
            for q in pm.vertices[v].incident_faces}

    def side(f):
        return f if f in keep else None
    edges = {i: _dc.replace(e, left_face=side(e.left_face), right_face=side(e.right_face))
             for i, e in pm.edges.items() if e.left_face in keep or e.right_face in keep}
    on = {v for e in edges.values() for v in (e.a, e.b)}
    vertices = {i: v if v.incident_faces and i in on and keep.issuperset(v.incident_faces)
                else _dc.replace(v, incident_faces=tuple(f for f in v.incident_faces if f in keep))
                for i, v in pm.vertices.items()}
    lines = {i: b for i, b in pm.breaklines.items() if all(e in edges for e in b.edges)}
    return _dc.replace(pm, faces={i: f for i, f in pm.faces.items() if i in keep}, edges=edges,
                       vertices=vertices, breaklines=lines,
                       registries=_copy.deepcopy(pm.registries))


def _road_channels(pm, added: Added, law: Law, airport, profiles):
    """``pm`` with the road channels (``airport/road_ramp``, the coverage
    joins of ``emit/road_join``) of the new faces; a standing vertex or face
    keeps its own.  Read on the faces the new roads' ways run through and
    what is within a road's contact reach of them (:func:`window`), against
    ``profiles``, the main run's roads."""
    from ..airport.road_profile import axis_roles
    from ..airport.road_ramp import with_road_ramp
    from ..classify.rules import load_rules
    from ..emit.road_join import road_coverage_joins
    roads = set(axis_roles(law))
    fids = list(pm.faces)
    polys = [_plan(pm, f) for f in fids]
    tree = STRtree(polys)
    through = {f: profiles.face_answers(_plan(pm, f), law)[0] for f in added.faces}
    ways = {id(w): w for got in through.values() for w, _r in got}
    if not ways:
        return pm
    on = {int(i) for i in tree.query([w.line for w in ways.values()], predicate="intersects")[1]}
    near = tree.query([polys[i] for i in sorted(on) if pm.faces[fids[i]].role in roads],
                      predicate="dwithin",
                      distance=float(law.tables.emit.road_contact.contact_reach_m))[1]
    view = window(pm, added.faces | {fids[i] for i in on.union(near.tolist())})
    profiles = _dc.replace(profiles, per_face={
        **profiles.per_face, **{f: a for f, a in through.items() if pm.faces[f].role in roads}})
    got = with_road_ramp(view, law, airport, {}, profiles, service=load_rules().service)
    new = added.faces | added.vertices
    fields = {f.name: _with_new(getattr(pm, f.name), getattr(got, f.name), new)
              for f in _dc.fields(pm) if f.name not in ("faces", "edges", "vertices", "preferred_z")
              and getattr(got, f.name) is not getattr(pm, f.name)}
    # a road that runs on leaves the patch at its new end alone
    frame = got.road_route_frame
    routes = {i for i, w in enumerate(profiles.all_ways) if id(w) in ways} \
        | {frame[v][0] for v in added.vertices if v in frame}
    joins, _rep = road_coverage_joins(
        got, law, profiles, {v: f for v, f in frame.items() if f[0] in routes})
    stood = {v: z for v, z in pm.road_coverage_join.items()
             if v in pm.road_route_frame and pm.road_route_frame[v][0] not in routes}
    fields["road_coverage_join"] = {**stood, **joins}
    fields["road_route_merged"] = pm.road_route_merged | (got.road_route_merged & routes)
    return _dc.replace(pm, **fields)


def _plan(pm, fid: int) -> Polygon:
    f = pm.faces[fid]
    p = Polygon([pm.vertices[v].xy for v in pm.ring_vertices(f.ring)],
                [[pm.vertices[v].xy for v in pm.ring_vertices(h)] for h in f.holes])
    return p if p.is_valid else p.buffer(0)


def _with_new(was, got, new: _t.AbstractSet[int]):
    """``was`` with ``got``'s entries for the ids of ``new`` (a table of
    tables: each of them)."""
    if isinstance(got, _abc.Mapping):
        if got and all(isinstance(k, str) and isinstance(v, _abc.Mapping) for k, v in got.items()):
            return {k: _with_new(was.get(k, {}), v, new) if k in got else was[k]
                    for k, v in {**was, **got}.items()}
        return {**was, **{k: v for k, v in got.items() if k in new}}
    return was | (got & new) if isinstance(got, frozenset) else was


class LateProblem(_t.NamedTuple):
    """One last stage's problem: the map with its faces (``pm``), what was
    added, the unknowns (``free``; ``led``: the standing ones among them), the
    constants, the generated rows and the map's shape stage."""

    pm: _t.Any
    added: Added
    free: frozenset[int]
    led: frozenset[int]
    fixed: dict[int, float]
    cs: _t.Any
    shape: _t.Any
    wall_s: float


def late_problem(base: _t.Mapping[str, _t.Any], cut, airport, law: Law,
                 out: _t.Callable[[str], None], leads: bool = True) -> LateProblem:
    """``cut``'s new cells on the solved map ``base`` (``late_stage``): the map,
    its roads' channels and shapes, and every generator's rows on the
    :func:`window` of the new faces.  ``leads``: the cells meet what stands and
    lead its banks (a road); a car lot stands free of both."""
    from .shapes import shape_constraints, shape_stage
    t0 = time.perf_counter()
    pm, added = append_cells(base["pm"], cut.added, law, airport, meets=leads)
    for ref, x, y, area in added.report["refused"]:
        out("LAST STAGE: WARNING a piece of %s, %.1f m2 at %.6f,%.6f, fits no bare ground: "
            "left out" % (ref, area, *airport.frame.transformers()[1](x, y)))
    pm = _road_channels(pm, added, law, airport, base["road_profiles"])
    validate(pm)
    shape = shape_stage(pm, law, airport, cut.cl, out=out)
    pm = shape.pm
    cs, _counts, _walls = shape_constraints(window(pm, added.faces), law, airport, shape)
    free, led = unknowns(pm, added, leads)
    z = base["z"]
    fixed = {v: float(z[v]) for v in base["pm"].vertices if v not in led}
    fixed.update({v: (1.0 - t) * float(z[a]) + t * float(z[b])
                  for v, (a, b, t) in added.splits.items() if v not in free})
    return LateProblem(pm, added, free, led, fixed, cs, shape, time.perf_counter() - t0)

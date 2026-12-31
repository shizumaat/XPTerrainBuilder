"""A STRUCTURE'S WALL SEPARATES LEVELS (owner RULINGS 2026-12-18c: "roads do
not tie together across a retaining wall, which can carry a step up to the
full height of the wall"; with 2026-10-15a (2) "the wall is the step" and
2026-11-30h (5) "the pack's wall is the edge").

``constraints/road_ramp.wall_release`` withdraws the rows across a DECLARED
pack wall (``road_terrace['wall']``).  A tunnel's or a hard-deck bore's own
walls (the ``retaining_wall`` faces ``planar/structures`` cuts along its
``wall_path``: the trench and portal wall reads) were read by nobody there:
a road, pavement or ribbon row whose segment runs THROUGH such a wall face
priced the cut's depth as a grade, and the floor was held up by the ground
above the wall (MEASURED KPHX TaxiwayBridgeA, lkphxlvl capture: groundside
pavement ``pav202``'s within-shape pairs ran from 340.5 m over the bore's
north wall to its floor, holding the floor at 339.75 m against the 5.1 m
clearance's 337.55 m).

A row is ACROSS the wall when one end is on the structure's floor (its
ramp faces' vertices) and the other is not, neither end on airside
pavement (airside is king), and the segment between them
runs inside one of its wall faces -- through the band, or along its end
from crest to floor.  Such a row keeps its kind and its source but is
bounded at the WALL'S OWN HEIGHT (the bore's depth, ``Tunnel.depth_m``, else the bore law's
``tunnel.mouth_depth_m``): the step across the wall may be up to the wall,
never more.  A row through the MOUTH (the open end of the wall's U) crosses
no wall face and is untouched: the road through the mouth is the ramp
between the two walls, graded from one level to the other on its own law.
Geometry only; nothing here names a pack or an airport.

A PACK'S AUTHORED GROUND (schema 2) has walls of its own, the
``retaining_wall`` bands ``planar/object_floor_cells`` cuts along its edges and
on into our pavement: :func:`authored_wall_release`."""
from __future__ import annotations

import collections as _cl
import dataclasses as _dc
import typing as _t

import numpy as np
import shapely

from ..geom import exact
from ..geom.authored_ground import joined_rows
from ..law import Law
from ..model.constraints import ConstraintSet, Diff, Linear, Pin, Row, row_vertices
from ..model.planar import PlanarMap
from ..model.stage_one import full_map
from ..model.structures import AUTHORED_MARK, OBJECT_FLOOR_WALL_REF, authored_floor_of

__all__ = ["structure_wall_step", "authored_wall_release", "GENERATORS"]

#: the road, pavement and ribbon generators whose pair rows the wall
#: separates (grade, cross-section, follower); airside rows (airside is
#: king), a structure's own rows, the wall terrace's and the edge deck's are
#: never touched
GENERATORS = frozenset({"roads", "pavement_ceiling", "pavement_road_cap", "gap_follow"})


def _walls(planar: PlanarMap, law: Law) -> list[tuple[_t.Any, frozenset[int], float]]:
    """``(wall face polygon, the structure's floor vertices, height m)``
    per tunnel wall face (module doc)."""
    from shapely.geometry import Polygon

    from .structures import ramp_faces_of, wall_faces_of
    tunnels = tuple(getattr(planar, "structures", ()) or ())
    if not tunnels:
        return []
    bore = float(law.tables.structures.tunnel.mouth_depth_m)
    by_id = {tn.id: tn for tn in tunnels}
    floors = {tid: frozenset(v for f in faces for v in planar.ring_vertices(f.ring))
              for tid, faces in ramp_faces_of(planar, tunnels).items()}
    out = []
    for tid, faces in wall_faces_of(planar, tunnels).items():
        floor = floors.get(tid) or frozenset()
        if not floor:
            continue
        h = float(getattr(by_id[tid], "depth_m", 0.0) or 0.0) or bore
        for f in faces:
            ring = [planar.vertices[v].xy for v in planar.ring_vertices(f.ring)]
            if len(ring) >= 3:
                g = Polygon(ring)
                out.append((g if g.is_valid else g.buffer(0.0), floor, h))
    return out


def structure_wall_step(planar: PlanarMap, law: Law, cs: ConstraintSet
                        ) -> tuple[ConstraintSet, dict[str, int]]:
    """Every :data:`GENERATORS` pair row from a structure's floor to a
    vertex off it whose segment runs inside one of its wall faces, bounded
    at the wall's height (module doc)."""
    walls = _walls(planar, law)
    rep = {"walls": len(walls), "bounded": 0}
    if not walls:
        return cs, rep
    from shapely.geometry import LineString
    from shapely.strtree import STRtree
    tree = STRtree([g for g, _f, _h in walls])
    # airside is king: a row with an end on airside pavement (a runway,
    # taxi or apron family face) is never touched
    roles = law.tables.precedence.roles
    paved = {r for r, v in roles.items() if v.side == "airside" and v.family != "none"}
    airside = {v for f in planar.faces.values() if f.role in paved
               for v in planar.ring_vertices(f.ring)}
    #: a segment "runs inside" a wall face past the identity grid's half
    reach = 0.5 * float(law.tables.emit.identity.min_distinct_spacing_m)
    vx = planar.vertices

    def height(vs) -> float | None:
        best = None
        for i, a in enumerate(vs):
            for b in vs[i + 1:]:
                if a not in vx or b not in vx or vx[a].xy == vx[b].xy \
                        or a in airside or b in airside:
                    continue
                seg = LineString([vx[a].xy, vx[b].xy])
                for k in tree.query(seg, predicate="intersects"):
                    g, floor, h = walls[int(k)]
                    if (a in floor) != (b in floor) and seg.intersection(g).length > reach:
                        best = h if best is None else max(best, h)
        return best
    diffs = []
    for r in cs.diffs:
        h = height((r.a, r.b)) if r.source.generator in GENERATORS else None
        if h is not None and r.d > 0.0 and r.cap * r.d < h:
            r = _dc.replace(r, cap=h / r.d)
            rep["bounded"] += 1
        diffs.append(r)
    linears = []
    for r in cs.linears:
        h = height([v for v, _c in r.terms]) \
            if r.source.generator in GENERATORS and len(r.terms) >= 2 else None
        if h is not None:
            lo = None if r.lo is None else min(float(r.lo), -h)
            hi = None if r.hi is None else max(float(r.hi), h)
            if (lo, hi) != (r.lo, r.hi):
                r = _dc.replace(r, lo=lo, hi=hi)
                rep["bounded"] += 1
        linears.append(r)
    if not rep["bounded"]:
        return cs, rep
    return _dc.replace(cs, diffs=tuple(diffs), linears=tuple(linears)), rep


#: a building pad stands whole across anything: its own rows and its
#: frontage's are never a pavement's grade
_PAD_GENERATORS = frozenset({"pads", "platform_collar"})


def author_wall_bands(planar: PlanarMap) -> list[tuple[str, _t.Any]]:
    """``(ref, plan)`` of every wall band of the pack's authored ground,
    without what a deck covers: the wall is under it.  Stage 1's map of a pack that ships
    no ground is cut at no wall: there the full map's walls (``Ground.retaining``), a row
    one wall, less what a vertex on the identity grid may stand in it by (owner RULINGS
    2026-12-31c: the two sides of a wall share no point; MEASURED KBIL
    45.803986,-108.542058: its low apron held to 2 cm of its high one over 1 m)."""
    head = OBJECT_FLOOR_WALL_REF + AUTHORED_MARK
    faces = [f for f in planar.faces.values() if f.role == "retaining_wall"
             and f.ref.startswith(head) and len(f.ring) > 0]
    if not faces:
        full = full_map()
        ground = None if full is None else full.authored_ground
        # (:class:`AuthorWalls` takes its 0.1 m off again)
        return [] if ground is None or ground.stated else [
            (w.resource, w.core.buffer(0.1, join_style="mitre"))
            for w in joined_rows(ground.retaining)]
    xy = {v: vx.xy for v, vx in planar.vertices.items()}
    decks = shapely.union_all([s.polygon for s in planar.authored_ground.of("deck")])
    plans = shapely.difference(shapely.make_valid(np.array([
        shapely.Polygon([xy[v] for v in planar.ring_vertices(f.ring)],
                        [[xy[v] for v in planar.ring_vertices(h)] for h in f.holes])
        for f in faces], dtype=object)), decks)
    return [(f.ref, p) for f, p in zip(faces, plans, strict=True) if not p.is_empty]


class AuthorWalls:
    """THE AUTHOR'S WALL IS THE STEP (RULINGS 2026-12-18c; master 2026-12-20:
    contacts on opposite sides of a wall "must not be tied by one road's or
    one pavement's grade"), one reading for the solve's rows
    (:func:`authored_wall_release`) and for the readers of its surface (the
    verify census, ``tools/check_grade``): ``plans`` the bands'."""

    #: the readers' families that measure a pair straight across the ground
    FAMILIES = ("within_shape", "road_cross_section", "taxi_box", "airside_no_step",
                "vertex_to_edge_step", "mid_edge_step")

    def __init__(self, plans: _t.Iterable[_t.Any]) -> None:
        # a pair along the band's edge is not across it
        inner = [q for q in (p.buffer(-0.1) for p in plans) if not q.is_empty]
        self._tree = shapely.STRtree(inner) if inner else None

    @classmethod
    def published(cls, records: _t.Iterable[_t.Mapping[str, _t.Any]], to_m) -> AuthorWalls:
        """From the sidecar's ``retaining_walls``, in the frame ``to_m`` gives."""
        def rings(ll):
            return [shapely.Polygon([to_m(float(a), float(b)) for a, b in r]).buffer(0.0)
                    for r in ll or () if len(r) >= 4]
        return cls([shapely.union_all(rings(r["outline_ll"])).difference(
                        shapely.union_all(rings(r.get("holes_ll"))))
                    for r in records if str(r.get("resource", "")).startswith(
                        OBJECT_FLOOR_WALL_REF + AUTHORED_MARK)])

    def across(self, ends, spans) -> _t.Any:
        """Which pairs ``ends`` (``(n, 2, 2)``) are measured straight across a
        band.  One whose span is a route round it is not."""
        seg = np.asarray(ends, float).reshape(-1, 2, 2)
        out = np.zeros(len(seg), bool)
        if self._tree is not None and len(seg):
            out[self._tree.query(shapely.linestrings(seg), predicate="intersects")[0]] = True
            d = seg[:, 0] - seg[:, 1]
            out &= np.asarray(spans, float) <= 1.01 * exact.hypot_array(d[:, 0], d[:, 1]) + 0.5
        return out


def _of_his(inputs: _t.Sequence[str]) -> bool:
    """Is every face a row's ``inputs`` name the author's?"""
    refs = [i for i in inputs if not i.startswith(("face:", "vertex:"))]
    return bool(refs) and all(authored_floor_of(i) is not None for i in refs)


def authored_wall_release(rows: list[Row], planar: PlanarMap, counts: dict[str, int],
                          his: _t.AbstractSet[int] = frozenset()) -> list[Row]:
    """At an airport whose pack ships its ground, every row whose vertices are
    ALL pinned to the author's heights (``his``) is withdrawn, and every row
    of a face of his: his ramp is his, however steep (owner RULINGS
    2026-12-22b).  And every pair row measured straight across an author's
    wall (:class:`AuthorWalls`) is, airside pavement's too.  MEASURED: an
    apron that runs round the end of a wall held its two sides within 6 cm of
    each other over the wall, 3.7 m high (KPHX).  So is a pair between his
    height and ours on one wall's own outline: the wall is the step."""
    if getattr(planar, "authored_ground", None) is None:
        return rows
    n = len(rows)
    rows = [r for r in rows if isinstance(r, Pin) or not (
        his.issuperset(row_vertices(r)) or _of_his(r.source.inputs))]
    counts["authored_pair_withdrawn"] = n - len(rows)
    bands = author_wall_bands(planar)
    if not bands:
        return rows
    xy = {v: vx.xy for v, vx in planar.vertices.items()}
    at, ends, spans, mixed = [], [], [], []
    on: dict[int, set[int]] = _cl.defaultdict(set)
    for fid, f in planar.faces.items() if his else ():
        if f.role == "retaining_wall" and authored_floor_of(f.ref or "") is not None:
            for v in planar.ring_vertices(f.ring):
                on[v].add(fid)
    for i, r in enumerate(rows):
        if r.source.generator in _PAD_GENERATORS:
            continue
        if isinstance(r, Diff):
            pairs = [(r.a, r.b)] if r.d > 0.0 else []
        elif isinstance(r, Linear):
            vs = [v for v, _c in r.terms]
            pairs = [(vs[0], v) for v in vs[1:]]
        else:
            continue
        for a, b in pairs:
            if (a in his) != (b in his):
                mixed.append((i, (a, b)))
            at.append(i)
            ends.append((xy[a], xy[b]))
            spans.append(r.d if isinstance(r, Diff) else 0.0)
    if not at:
        return rows
    over = AuthorWalls([p for _ref, p in bands]).across(ends, spans)
    gone = {at[k] for k in np.flatnonzero(over).tolist()}
    for i, (a, b) in mixed:
        if on[a] & on[b]:
            gone.add(i)
    counts["authored_wall_released"] = len(gone)
    return [r for i, r in enumerate(rows) if i not in gone]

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
Geometry only; nothing here names a pack or an airport."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from ..law import Law
from ..model.constraints import ConstraintSet
from ..model.planar import PlanarMap

__all__ = ["structure_wall_step", "GENERATORS"]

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

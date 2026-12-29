"""A PAD BESIDE A DECLARED TERRACE KEEPS THE LEVEL OF THE APRON IT FRONTS
(owner RULINGS 2026-09-28b, issue #11 [HECA-6]).

Owner, of HECA's cargo complex: the low apron at its corner and the pad are
separated by a WALL/TERRACE "because of the hill", and the pad "stays with
the HIGHER apron" it faces along its whole east edge.  ``planar/pad_terrace``
makes the split and names the front; this module holds the pad's mean at that
front apron's edge, one-way (the pad follows, the apron never moves).

NO OTHER PAD TAKES THE LEVEL OF AN APRON IT DOES NOT TOUCH.  A building that
touches no airside sits on its own ground (SEATING-CONTRACT; owner RULINGS
2026-12-08o "comply to pavement and grade laws if it touches any, otherwise be
placed on terrain").  The wider rule of 2026-09-27a (9), every pad within 50 m
of an apron across bare ground, raised two offices at KBIL 2.9 m and 2.2 m
over their parking lot because an apron 32 m away stands on higher ground.

NEVER ACROSS A RETAINING WALL: the wall is the step between two levels, so a
pad behind one stands on its own ground (MEASURED KATL: ``building44`` took
``pav4``'s level 10.6 m over its own ground across ``katl126_wall``'s fill,
``building40`` 10.7 m across its cover).

The rows carry §20's own ruling heads (``pads.LEVEL_RULING`` /
``LEVEL_JUNIOR_RULING``): the pad's plate weight, or the law's where the pad
also touches a pavement, whose level is then senior."""
from __future__ import annotations

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, unary_union

from ..law import Law
from ..law.tables import design as design_law
from ..model.airport import Airport
from ..model.constraints import Row, Source
from ..model.planar import PlanarMap
from ..model.wall_reach import is_wall_slope_ref
from .precedence import view

__all__ = ["pad_fronting_level", "STATS"]

#: The generator's statistics (published beside its row count).
STATS: dict[str, dict[str, int]] = {}
#: A segment may graze the pad's own ring or a wall by this much (the arrangement's
#: 0.5 m identity lattice) and still face out.  A geometric epsilon.
_GRAZE_M = 0.5


def _facing(planar: PlanarMap, pad: Polygon, rim, apron: Polygon, reach: float,
            walls) -> list[int]:
    """The pad's ``rim`` vertices whose segment to the ``apron``'s nearest
    point is within ``reach`` and runs neither back through the pad nor
    across ``walls``."""
    shut = unary_union([pad, walls])
    out = []
    for v in rim:
        p = Point(*planar.vertices[v].xy)
        q = nearest_points(apron, p)[0]
        if p.distance(q) <= reach and \
                LineString([p, q]).intersection(shut).length <= _GRAZE_M:
            out.append(v)
    return out


def pad_fronting_level(planar: PlanarMap, law: Law, airport: Airport) -> list[Row]:
    """One level row pair per plane group with a terraced pad (module
    docstring).  A generator."""
    from .cluster_pad import plane_groups
    from .pads import (GEN_LEVEL, LEVEL_JUNIOR_RULING, LEVEL_RULING, _LEADER_NEAR_M,
                       _pad_polys, _two_sided, frontage_leaders, is_lower_level,
                       pad_frontage_leaders, pad_shared)
    from .unrouted_pavement import _face_poly
    front_of = {t.pad_ref: t.front_ref for t in planar.registries.terraces
                if t.kind == "apron"}
    STATS["pad_fronting_level"] = {"senior": 0, "junior": 0}
    if not front_of:
        return []
    vw = view(planar, law)
    reach = float(design_law(law).pad_fronting_reach_m)
    pads = {fid: (str(ref), set(rim), poly) for fid, ref, rim, poly in _pad_polys(planar, law)}
    aprons = [(str(f.ref), {v for r in (vw.rings[f.id], *vw.holes[f.id]) for v in r},
               Polygon([vw.xy[v] for v in vw.rings[f.id]]))
              for f in planar.faces.values() if str(f.ref) in front_of.values()]
    # a retaining wall's plan (its cover too), and its slope and fill faces
    walls = unary_union([g for g in (getattr(airport, "wall_shade", None), *(
        _face_poly(planar, i) for i, f in planar.faces.items() if is_wall_slope_ref(f.ref)))
        if g is not None])
    touch, shared = pad_frontage_leaders(planar, law), pad_shared(planar, law)
    rows: list[Row] = []
    for gid, ref, group, fids in plane_groups(planar, law, airport):
        own = tuple(sorted(set(group) - {v for q in fids for v in shared.get(q, ())}))
        if is_lower_level(ref) or not own:
            continue
        per = []
        for q in fids:
            pad_ref, rim, poly = pads.get(q, ("", (), None))
            for a_ref, edge, apron in aprons:
                if front_of.get(pad_ref) != a_ref:
                    continue
                dist = {v: poly.distance(Point(*planar.vertices[v].xy)) for v in edge}
                cut = min(dist.values()) + _LEADER_NEAR_M
                per += frontage_leaders(
                    planar, _facing(planar, poly, rim, apron, reach, walls), edge,
                    near={v for v, d in dist.items() if d <= cut})
        if not per:
            continue
        terms: dict[int, float] = {v: 1.0 / len(group) for v in group}
        for _contact, leaders in per:
            for v, w in leaders:
                terms[v] = terms.get(v, 0.0) - w / len(per)
        junior = any(touch.get(q) for q in fids)
        STATS["pad_fronting_level"]["junior" if junior else "senior"] += 1
        rows.extend(_two_sided(tuple(terms.items()), Source(
            GEN_LEVEL, (LEVEL_JUNIOR_RULING if junior else LEVEL_RULING)
            + " (the apron the pad fronts beside a terrace; owner 2026-09-28b)",
            (f"face:{gid}", ref, "pavement:apron:facing")), own))
    return rows

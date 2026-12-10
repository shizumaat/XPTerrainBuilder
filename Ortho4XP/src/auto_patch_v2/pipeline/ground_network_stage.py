"""THE GROUNDSIDE NETWORK IN THE LAST STAGE (spec
``docs/specs/groundside-free-spec-20261210.md`` §2.1 Z1, §2A G1; owner
RULINGS 2026-12-10c) -- the HECA prototype (lane lgfr2).

Three steps, each the only one of its kind, all behind ONE condition: a
traced network exists (``airport/ground_network.trace``: a witnessed kerb
off its floor by more than a storey).  Without it every function here
returns its input and the last stage is the control's.

1. THE CORRIDOR (:func:`corridor_split`, the cut): in a gap piece, every
   mapped road of the zone becomes its own RIBBON cell (role and ref of the
   ribbon mint, ``classify/ribbon_mint``; ``#gz<k>`` numbers it), cut out of
   the piece with one KNIFE of ground beside it (``gap_terrace.knife_m``);
   the rest of the piece is terraced as before.  A knife of the terrace
   therefore never crosses a road of the zone (spec §2.1: "the road is its
   own corridor").
2. THE TARGET (:func:`network_rows`, the solve): every unknown vertex of a
   zone road -- its corridor, a ribbon welded to a piece -- takes the
   network's G1 target as the §37 (6) design target and hard ceiling
   (``constraints/road_ramp``'s own rows, re-derived on the traced pins:
   spec §2.2-2.3), in place of the base's ramp rows (every pad and lot a
   contact), its airside-contact rows and the gap-follow bounds of the
   piece it runs through.  The road's bending, caps and cross-section rows
   stand.
3. THE REPORT: published under ``report["ground_network"]``."""
from __future__ import annotations

import collections
import dataclasses as _dc
import typing as _t

import numpy as np
import shapely
from shapely.geometry import Polygon

from ..airport.ground_network import STEP_M, GroundNetwork, trace
from ..airport.road_ways import ribbon_half_width_m
from ..classify.evidence import polygon_parts
from ..classify.gap_terrace import knife_m
from ..constraints.road_ramp import GEN as _RAMP_GEN
from ..constraints.road_ramp import RULING as _RAMP_RULING
from ..constraints.road_ramp import RULING_CEILING as _RAMP_CEILING
from ..law import Law
from ..law.tables import gap_standoff_m
from ..model.constraints import Band, Linear, Source
from ..model.planar import (
    OSM_RIBBON_FEEDS,
    face_vertex_set,
    gap_follower_faces,
    is_gap_ref,
    is_osm_ribbon_ref,
)
from .stage_one_map import row_vertices

__all__ = ["CorridorPlan", "plan_corridors", "corridor_split", "rest_jobs",
           "network_rows", "CORRIDOR_TAG"]

#: the ref tag of a corridor ribbon (``<feed>:<way>#gz<k>``)
CORRIDOR_TAG = "#gz"


@_dc.dataclass(frozen=True)
class CorridorPlan:
    """The traced network and each zone road's corridor body:
    ``bodies`` ``[(way, ref stem, highway, body)]`` in way order."""

    network: GroundNetwork
    bodies: tuple
    knife_m: float
    min_m2: float
    half_width_m: float


def plan_corridors(cl, airport, law: Law, rules, pm_base, z_base) -> CorridorPlan | None:
    """Trace the network on the base (``airport/ground_network.trace``) and
    lay each zone road's corridor: the network's corridor edges of the way
    buffered by its ribbon half-width.  ``None``: nothing traced."""
    from ..classify.gap_mint import _poly
    pieces = [_poly(c.ring, c.holes) for c in cl.cells if is_gap_ref(c.ref)]
    if not pieces or not rules.osm_roads.enabled:
        return None
    ways = getattr(airport, "osm_ways", ()) or ()
    net = trace(pm_base, z_base, pieces, ways, rules.osm_roads.ribbon_highways, law,
                standoff_m=gap_standoff_m(law))
    if net is None:
        return None
    by_id = {w.id: w for w in ways}
    bodies, hw_max = [], 0.0
    for wid, segs in sorted(net.corridor_lines().items()):
        w = by_id.get(wid)
        if w is None or getattr(w, "kind", "") not in OSM_RIBBON_FEEDS:
            continue
        axis = shapely.line_merge(shapely.MultiLineString(segs))
        hw = ribbon_half_width_m(w.tags, law)
        hw_max = max(hw_max, hw)
        body = axis.buffer(hw, cap_style="flat")
        bodies.append((wid, f"{OSM_RIBBON_FEEDS[w.kind]}:{wid}",
                       str((w.tags or {}).get("highway")), body))
    return CorridorPlan(net, tuple(bodies), knife_m(law), float(rules.cells.min_area_m2),
                        hw_max)


def corridor_split(cell, piece: Polygon, plan: CorridorPlan | None
                   ) -> tuple[list, list[Polygon] | None]:
    """STEP 1 for one gap piece: ``(corridor cells, the rest)`` -- the zone
    roads' ribbon cells inside ``piece`` (ids to be set by the caller) and
    the piece less them and a knife beside them, in parts; ``([], None)``
    where no zone road runs in the piece (the piece is cut as before)."""
    if plan is None:
        return [], None
    taken = Polygon()
    out = []
    serial: dict[str, int] = collections.Counter()
    for wid, stem, hw_tag, body in plan.bodies:
        if not body.intersects(piece):
            continue
        got = body.intersection(piece).difference(taken)
        for part in polygon_parts(got):
            if part.area < plan.min_m2:
                continue
            k = serial[stem]
            serial[stem] += 1
            out.append(_dc.replace(
                cell, role="service_road", kind="service_road",
                ref=f"{stem}{CORRIDOR_TAG}{k}",
                ring=tuple(part.exterior.coords)[:-1],
                holes=tuple(tuple(h.coords)[:-1] for h in part.interiors),
                evidence={"osm_ribbon": 1.0, "highway": hw_tag, "ground_network": 1.0,
                          "piece": str(cell.ref), "way": float(wid)}))
            taken = taken.union(part)
    if not out:
        return [], None
    rest = [p for p in polygon_parts(piece.difference(taken.buffer(plan.knife_m)))
            if p.area >= plan.min_m2]
    return out, rest


def rest_jobs(piece: Polygon, stations: _t.Sequence, rest: list[Polygon] | None,
              law: Law) -> list[tuple[Polygon, list, _t.Callable[[str], str]]]:
    """The terrace jobs of one piece: ``[(polygon, its stations, rename)]``
    -- the piece whole (``rest`` None: as ever, names unchanged), or each
    part of the rest beside its corridors with the stations within the
    follow reach of it, its parts renamed as STEP parts of the piece
    (``gap:<k>/s<j>…``, numbered across the parts: a knife and a corridor
    stand between any two of them)."""
    if rest is None:
        return [(piece, list(stations), lambda sfx: sfx)]
    from ..constraints.gap_follow import reach_m
    rr = max(reach_m(law), reach_m(law, pad=True)) + knife_m(law)
    index: dict = {}

    def job(j: int):
        def rename(sfx: str) -> str:
            seg, _sep, tail = sfx.lstrip("/").partition("/")
            stepped = seg[:1] == "s" and seg[1:].isdigit()
            key = (j, seg if stepped else None)
            if key not in index:
                index[key] = len(index)
            rest_of = ("/" + tail if tail else "") if stepped else sfx
            return f"/s{index[key]}{rest_of}"
        return rename
    out = []
    for j, poly in enumerate(rest):
        st = [s for s in stations if poly.distance(shapely.Point(s.xy)) <= rr]
        out.append((poly, st, job(j)))
    return out


def _targets(pm, net: GroundNetwork, fixed: _t.Mapping[int, float], reach_m: float
             ) -> dict[int, tuple[float, bool, str]]:
    """``{vertex: (target, conflict, ref)}``: every unknown vertex of a
    corridor ribbon and of a ribbon welded to a gap piece whose nearest
    route node is a zone node."""
    _gap, ribbons = gap_follower_faces(pm)
    faces = [f for f in pm.faces.values() if is_osm_ribbon_ref(f.ref)
             and (CORRIDOR_TAG in str(f.ref))] + list(ribbons)
    vs, refs = [], {}
    for f in faces:
        for v in face_vertex_set(pm, f):
            if v not in fixed and v not in refs:
                refs[v] = str(f.ref)
                vs.append(v)
    if not vs:
        return {}
    node, t = net.nearest([pm.vertices[v].xy for v in vs], reach_m)
    return {v: (float(t[i]), bool(net.conflict[node[i]]), refs[v])
            for i, v in enumerate(vs) if node[i] >= 0 and np.isfinite(t[i])}


def network_rows(pm, law: Law, plan: CorridorPlan | None, fixed: _t.Mapping[int, float],
                 rows: _t.Sequence, follow: _t.Sequence) -> tuple[list, list, dict]:
    """STEP 2 (module docstring): ``(rows, follow rows, report)`` -- the
    stage's rows without the base's ramp rows on a zone road's vertices,
    with the network's target and ceiling on them; the gap-follow rows
    without those vertices' bounds."""
    if plan is None:
        return list(rows), list(follow), {}
    net = plan.network
    got = _targets(pm, net, fixed, plan.half_width_m + STEP_M)
    if not got:
        return list(rows), list(follow), {"vertices": 0}
    own = frozenset(got)

    def keeps(r, gen):
        return r.source.generator != gen or own.isdisjoint(row_vertices(r))
    from ..constraints.gap_follow import GEN as _FOLLOW_GEN
    kept = [r for r in rows if keeps(r, _RAMP_GEN)]
    kept_f = [r for r in follow if keeps(r, _FOLLOW_GEN)]
    vis = float(law.tables.emit.cockpit.visual_m)
    new = []
    for v in sorted(got):
        t, bad, ref = got[v]
        new.append(Linear(((v, 1.0),), t, t, Source(_RAMP_GEN, _RAMP_RULING,
                                                     (f"vertex:{v}", ref, "ground_network"))))
        if not bad:
            new.append(Band(v, None, t + vis, Source(_RAMP_GEN, _RAMP_CEILING,
                                                     (f"vertex:{v}", ref, "ground_network"))))
    rep = {"vertices": len(got), "rows_dropped": len(rows) - len(kept),
           "follow_dropped": len(follow) - len(kept_f), "rows_added": len(new),
           "conflict_vertices": sum(1 for _t_, b, _r in got.values() if b),
           "trace": net.report}
    return [*kept, *new], kept_f, rep

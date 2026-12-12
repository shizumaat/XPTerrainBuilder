"""THE MAPPED ROAD RUNS FROM A FREE PAD'S SOLVED LEVEL (spec
``groundside-one-solve-closing-spec-20261212.md`` §2 K4; owner RULINGS
2026-12-11c: "1. Yes, they must start at the pad! 2. ... spread the lift out
as far as needed to solve the road network within grade, no steps";
2026-10-13a (1): the road yields to the pad).

A pad of record is a constant before stage 2 and its roads are seeded there
(``airport/pad_exits``).  A FREE pad's level is an answer of stage 2: the
mapped road beside it was solved to its own ground and stands off the pad by
whatever the pad moved.  Here, on the BASE map and before any last-stage cut
reads it, each such road takes the run it needs: from the pad's exits
(``pad_exits``, the pads of the solved levels) along the base ribbon graph at
the design grade, steepened inside the road cap only to meet a FIXED level --
airside, a pad, a lot, a deck (``airport/road_descent``, the road ramp's own
walk).  The road's join to the core outside the patch yields to the run and is
published as a released join, as a pad road's is (``constraints/pad_ramp``).  Only the ribbon
vertices the run lifts or cuts are unknowns; every other level of the base is
a constant, so no pad, lot or airside vertex moves.  Every later stage (the
gap pieces' stations and cuts, the pad roads, the car lots) then reads the
finished road.

A pad more than one storey from its group's own estimate is not chased and is
listed (RULINGS 2026-12-07a (2)): its group is seated wrong, and a road sent
after it would be wrong with it.  Nothing here names an airport."""
from __future__ import annotations

import statistics
import typing as _t

from ..airport.pad_exits import pad_exits
from ..airport.road_descent import STAND_M, climb, descend
from ..airport.road_ramp import _graph, _owned, _road_roles
from ..constraints.ceiling import RULING as _CEILING_RULING
from ..constraints.pad_ramp import PAD_RAMP_RULING
from ..constraints.pavement_cap import RULING as _FALLBACK_RULING
from ..constraints.road_ramp import GEN, JOIN_RULING, RULING, RULING_CEILING
from ..law import Law
from ..law.tables import design, is_rigid_role, role_cap, storey_m
from ..model.constraints import ConstraintSet, Linear, Source
from ..model.level_pads import LevelPad, level_pads
from ..model.planar import face_vertex_set, is_bank_ref
from .stage_one_map import late_constraints, row_vertices

__all__ = ["free_pads", "free_pad_targets", "with_free_pad_runs"]

#: the road rows a run replaces: its own ramp to the DEM, the ceiling over
#: it and the core join (``constraints/pad_ramp.pad_ramp_rewrite``'s three)
_REPLACED = frozenset({RULING, RULING_CEILING, JOIN_RULING})


def free_pads(pm, z, law: Law, airport, seats: _t.Iterable[_t.Mapping] = ()
              ) -> tuple[list[LevelPad], list[dict]]:
    """``(the free pads at their solved level, the pads off their own
    estimate)``: every rigid pad that is no pad of record (``level_pads``),
    its estimate its group's ``z0_est`` plus the pad's ``y`` (``seats``: the
    base's group-seat records) or, in no group, its ground."""
    held = {f for p in level_pads(pm) for f in p.faces}
    est = {}
    recs = {r.gid: r for r in getattr(airport, "group_records", ()) or ()}
    for s in seats or ():
        z0 = getattr(recs.get(s["gid"]), "z0_est", None)
        for _fid, ref, y in s.get("faces") or ():
            if z0 is not None:
                est[str(ref)] = float(z0) + float(y)
    by_ref: dict[str, list] = {}
    for f in pm.faces.values():
        if f.id not in held and is_rigid_role(law, f.role) and not is_bank_ref(f.ref):
            by_ref.setdefault(str(f.ref), []).append(f)
    storey, pads, off = storey_m(law), [], []
    for ref, fs in sorted(by_ref.items()):
        vs = sorted({v for f in fs for v in face_vertex_set(pm, f)})
        level = statistics.median(float(z[v]) for v in vs)
        dem = [float(pm.vertices[v].dem_z) for v in vs if pm.vertices[v].dem_z is not None]
        own = est.get(ref, statistics.median(dem) if dem else level)
        pad = LevelPad(ref, ref, None, 0.0, tuple(sorted(f.id for f in fs)), level)
        if abs(level - own) > storey:
            off.append({"pad": pad, "estimate": own})
        else:
            pads.append(pad)
    return pads, off


def free_pad_targets(pm, z, law: Law, airport, pads: _t.Sequence[LevelPad]
                     ) -> tuple[dict[int, float], list]:
    """``({ribbon vertex: its level on the run}, the exits)`` (module doc)."""
    g = float(law.tables.emit.road_contact.ramp_grade)
    exits = pad_exits(pm, law, airport, pads, least_m=storey_m(law) / g) if pads else ()
    roads = _road_roles(law)
    caps = [c.longitudinal for c in (role_cap(law, r) for r in roads) if c]
    if not exits or not caps:
        return {}, []
    nodes, stands = set(), set()
    for f in pm.faces.values():
        (nodes if f.role in roads else stands).update(face_vertex_set(pm, f))
    free = (set(_owned(pm, roads, law)) & nodes) - stands
    floor = {v: float(z[v]) for v in free}
    up, down = {}, {}
    for e in exits:                           # toward the road as it stands
        for v, s0 in e.vertices.items():
            if v not in free:
                continue
            if e.pad.level - g * s0 > floor[v] + STAND_M:
                up[v] = max(up.get(v, e.pad.level - g * s0), e.pad.level - g * s0)
            elif e.pad.level + g * s0 < floor[v] - STAND_M:
                down[v] = min(down.get(v, e.pad.level + g * s0), e.pad.level + g * s0)
    adj = _graph(pm, nodes)
    lane = float(law.tables.emit.road_profile.lane_width_m)

    def walk(fn, mouths):
        return fn(adj, mouths, lambda v: mouths.get(v, float(z[v])), floor, g, min(caps),
                  lane, end_of=lambda _v: None).label if mouths else {}
    out = {v: q for v, q in walk(climb, down).items() if v in free and q < floor[v] - STAND_M}
    # a road between a high and a low pad comes down from the high one first
    out.update({v: q for v, q in walk(descend, up).items()
                if v in free and q > floor[v] + STAND_M})
    return out, list(exits)


def with_free_pad_runs(base: _t.Mapping[str, _t.Any], airport, law: Law, *,
                       options=None, out: _t.Callable[[str], None] = print, **solve_kw
                       ) -> _t.Mapping[str, _t.Any]:
    """``base`` (``{"pm", "z", "cs", "group_seat", ...}``) with the mapped
    roads at its free pads on their runs; ``base`` itself where no road needs
    one.  ``hard_conflict`` carries this solve's records after the base's."""
    from ..solve.design import solve_late_stage
    pm, z, cs = base["pm"], base["z"], base.get("cs")
    if cs is None:
        return base
    pads, off = free_pads(pm, z, law, airport, (base.get("group_seat") or {}).get("seats"))
    target, exits = free_pad_targets(pm, z, law, airport, pads)
    to_ll = airport.frame.transformers()[1]
    named = {e.pad.ref for e in pad_exits(pm, law, airport, [o["pad"] for o in off])}
    for o in off:
        if o["pad"].ref in named:
            out(f"LAST STAGE free pad {o['pad'].ref} at {o['pad'].level:.2f} is over a storey "
                f"from its own estimate {o['estimate']:.2f}: its roads do not chase it (K4)")
    if not target:
        return base
    fixed = {v: float(q) for v, q in enumerate(z) if v not in target}
    rows = []
    for r in cs.rows():
        if r.source.generator == GEN and r.source.ruling in _REPLACED \
                and not target.keys().isdisjoint(row_vertices(r)):
            continue
        rows.append(r)
    rows += [Linear(((v, 1.0),), q, q, Source(GEN, PAD_RAMP_RULING, (f"vertex:{v}",)), follows=v)
             for v, q in sorted(target.items())]
    heads = frozenset(getattr(design(law), "yielding_pin_rulings", ()) or ())
    late, _dropped = late_constraints(
        ConstraintSet.from_rows(rows), fixed, heads,
        widen_heads=frozenset(r.split("(")[0].strip()
                              for r in (_CEILING_RULING, _FALLBACK_RULING)))
    sol, rep = solve_late_stage(pm, late, law, fixed, options, **solve_kw)
    if not sol.z:
        return base
    z1 = tuple(float(sol.z[v]) if v in target else float(q) for v, q in enumerate(z))
    miss = max(abs(z1[v] - q) for v, q in target.items())
    out(f"LAST STAGE free pads' roads (K4): {len(exits)} exits of "
        f"{len({e.pad.ref for e in exits})} pads, {len(target)} road vertices on a run "
        f"(worst move {max(abs(z1[v] - float(z[v])) for v in target):.2f} m, worst off its "
        f"run {miss:.2f} m), {len(rep.hard_conflict)} relaxed")
    for e in exits:
        ds = [z1[v] - float(z[v]) for v in e.vertices if v in target]
        if ds:
            lat, lon = to_ll(*e.xy)
            out(f"    {e.pad.ref} {e.pad.level:.2f} way {e.way} at {lat:.6f},{lon:.6f}: "
                f"road moved {max(ds, key=abs):+.2f} m at the pad")
    joins = getattr(pm, "road_coverage_join", None) or {}
    yields = [{"v": int(v), "xy": tuple(float(c) for c in pm.vertices[v].xy),
               "pinned_m": round(float(joins[v]), 4), "z_m": round(z1[v], 4),
               "excess_m": round(z1[v] - float(joins[v]), 4), "stage": "2p"}
              for v in sorted(joins.keys() & target.keys())]
    known = [r for r in base.get("pin_yield") or () if int(r["v"]) not in target]
    return {**base, "z": z1, "pin_yield": [*known, *yields], "hard_conflict": [
        *(dict(r) for r in base.get("hard_conflict") or ()),
        *(dict(r) for r in rep.hard_conflict)]}

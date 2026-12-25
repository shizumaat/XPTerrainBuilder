"""THE LAST STAGES, ORCHESTRATED (spec §55 (4); issue #669, #2114): the
run-outs (a graded road past the patch's edge, a ramp's foot), then the car
lots, each ADDED to the solved map and solved against every level it holds.

ORDER.  The map WITHOUT car lots and group pads is built and solved (the BASE:
every mapped road, the pad roads included, and the pack pavement pieces are one
network there, RULINGS 2026-12-12a, c, ``pipeline/connected_pavement``; a
run-out is minted off the base's solved levels).  Then, here, per stage:
(i) its cells cut off the base (:func:`late_cut`); (ii) the cells the base does
not hold added to the solved map, the rows made for them alone
(``pipeline/late_append``), and ``solve.design.solve_late_stage``.  Nothing is
derived a second time (owner 2026-12-24 "no step done twice"), and nothing
standing moves: every base level is a constant here but the bank a new road
meets, which stops at the road's edge and follows it (:func:`late_solve`).

THE CAR LOTS come last of all (#2114 round 2, ``pipeline/car_lot_stage``):
a run-out is standing ground to a car lot.

ONE function, :func:`run_last_stages`, for the build and for the replay tool
(``tools/v2_solve_replay.py --late-from``)."""
from __future__ import annotations

import dataclasses as _dc
import time
import typing as _t

from ..constraints.ceiling import RULING as _CEILING_RULING
from ..constraints.pavement_cap import RULING as _FALLBACK_RULING
from ..law import Law
from ..model.constraints import ConstraintSet, Pin
from ..model.planar import is_car_lot_ref
from ..model.structures import BRIDGE_GEN
from .late_append import late_problem
from .stage_one_map import late_constraints, over_standing

__all__ = ["run_last_stages", "late_cut", "late_solve", "LateCut", "with_cells"]

def follower_join_yields(pm, cs: ConstraintSet, fixed: _t.Mapping[int, float],
                         yield_heads: _t.AbstractSet[str]) -> list[dict]:
    """A FOLLOWER'S JOIN PIN THE LAST STAGE RELEASES IS A YIELD (owner
    RULINGS 2026-09-27a (10); #1093): ``late_constraints`` drops every
    yielding pin on a follower (spec §53 (17)), so each §37 (9) join among
    them is recorded as a released join (``pin_yield`` shape) — the core
    ribbon then takes the level the follower solves to, as for every
    released join.  Unrecorded, the sidecar kept the ribbon's own altitude
    and the census read a step the mesh never carries (MEASURED, KCLT
    ``small_roads:-8201``: 5.18 m once a run-out bank took the join's
    vertex off the pad's rim)."""
    joins = getattr(pm, "road_coverage_join", None) or {}
    return [{"v": int(p.v), "xy": tuple(float(c) for c in pm.vertices[p.v].xy),
             "pinned_m": round(float(p.z), 4), "z_m": round(float(p.z), 4),
             "excess_m": 0.0, "stage": "late"}
            for p in cs.pins if p.v in joins and p.v not in fixed
            and str(p.source.ruling).split("(")[0].strip() in yield_heads]


@_dc.dataclass
class LateCut:
    """What the cut (step (i)) hands the solve: the cut classification, the
    cells of it to ADD to the solved map, its published report and the cut's
    wall seconds."""

    cl: _t.Any
    added: tuple
    report: dict
    wall_s: float


def late_cut(cl, airport, law: Law, base_solution: _t.Mapping[str, _t.Any], *,
             rules=None, out: _t.Callable[[str], None] = print,
             lots_only: bool = False) -> LateCut:
    """STEP (i) of the module docstring: ``cl`` with the graded roads run on
    past the patch's edge and the ramp-foot run-outs (or, ``lots_only``, the car lots cut against the solved map,
    ``pipeline/car_lot_stage``)."""
    if rules is None:
        from ..classify.rules import load_rules
        rules = load_rules()
    pm_base, z_base = base_solution["pm"], base_solution["z"]
    t0 = time.perf_counter()
    if lots_only:
        from .car_lot_stage import car_lot_cut
        cl_cut, cut = car_lot_cut(cl, pm_base, law, rules)
    else:
        # every graded road runs on from the patch's edge to its ground
        # (owner 2026-12-12d), then the ramp foot runs out at road grade to
        # raw DEM (14c (5), #669)
        from ..classify.pad_road_exit import extend_graded_roads
        from ..classify.ramp_runout import mint_ramp_runouts
        cl_run, roads = extend_graded_roads(cl, airport, law, rules, pm_base, z_base)
        out(f"LAST STAGE graded roads run on (12-12d): "
            f"{ {k: v for k, v in roads.items() if k != 'list'} }")
        to_ll = airport.frame.transformers()[1] if roads["list"] else None
        for x, y, level, ground in roads["list"]:
            out("    a graded road leaves the patch at %.6f,%.6f: " % to_ll(x, y)
                + f"{level:.2f} over ground at {ground:.2f}")
        cl_cut, runouts = mint_ramp_runouts(cl_run, airport, law, rules, pm_base, z_base)
        out(f"LAST STAGE ramp-foot run-outs (14c (5)): "
            f"{ {k: v for k, v in runouts.items() if k != 'list'} }")
        for line in runouts["list"]:
            out(f"    run-out: {line}")
        # #1633 round 3: the roads minted here are cut back at a retaining
        # wall like every other road (``classify/wall_cutback``, the one
        # helper ``classify/roles`` runs)
        from ..airport.walled_plate import body_plan
        from ..classify.wall_cutback import cut_roads_at_walls
        from ..law.tables import road_family_roles, snap_margin_m
        cells, wcut = cut_roads_at_walls(
            _new_cells(cl, cl_cut), frozenset(road_family_roles(law)),
            tuple(getattr(airport, "retaining_walls", ()) or ()),
            rules.cells.min_area_m2, snap_margin_m(law), body_plan(airport))
        if wcut["wall_cut_cells"] or wcut.get("plate_cut_cells"):
            out(f"LAST STAGE roads cut back at retaining walls: {wcut}")
        cl_cut = with_cells(cl, cells)
        cut = {}
    t_cut = time.perf_counter() - t0
    out(f"LAST STAGE cut {t_cut:.1f} s")
    added = tuple(c for c in cl_cut.cells if is_car_lot_ref(c.ref)) if lots_only else \
        _new_cells(cl, cl_cut)
    return LateCut(cl_cut, added, cut, t_cut)


def _new_cells(cl, cl_cut) -> tuple:
    """The cells of ``cl_cut`` that ``cl`` does not hold (``cl``'s own come
    through as they are; their ids are positional)."""
    was = {(c.ref, c.ring) for c in cl.cells}
    return tuple(c for c in cl_cut.cells if (c.ref, c.ring) not in was)


def late_solve(cut: LateCut, airport, law: Law, base_solution: _t.Mapping[str, _t.Any], *,
               options=None, out: _t.Callable[[str], None] = print,
               lots_only: bool = False, **solve_kw) -> tuple[_t.Any, _t.Any, dict]:
    """STEP (ii): ``cut``'s new cells added to the base's solved map and solved
    against its levels -- ``(the map, solution, report)``.  ``lots_only``: the
    car lots' stage (``pipeline/car_lot_stage``).

    ``base_solution``: the base's ``pm``, ``z``, ``cs``, ``road_profiles`` (the
    main run's roads), ``pin_yield``, ``hard_conflict`` and ``levels``.  The
    report carries the stage's own row set (``cs``) and the standing rows with
    it (``cs_full``), its constants (``fixed``), the solve's report
    (``design``), the map's shape stage (``shape``) and ``hard_conflict``:
    the base's records and the late solve's (v2-stage-cache spec §3b)."""
    if lots_only:
        from .car_lot_stage import car_lot_solve
        return car_lot_solve(cut, airport, law, base_solution, options=options, out=out,
                             **solve_kw)
    from ..airport.ramp_feet import FOOT_SPAN_M, ramp_feet
    from ..classify.ramp_runout import MAX_RUN_M
    from ..constraints.foot_road import foot_road_rows
    from ..constraints.ramp_runout import runout_rows
    from ..constraints.road_ramp import wall_release
    from ..law.tables import design as _design_law
    from .neck_release import late_neck_release
    prob = late_problem(base_solution, cut, airport, law, out)
    pm, cs, fixed, free = prob.pm, prob.cs, prob.fixed, prob.free
    to_ll = airport.frame.transformers()[1]
    # the levels a bridge's cut stated at the base's solve
    # (``constraints/deck_floor_follow``): a bank that follows inside a cut
    # would take its bore's old floor
    cs = _dc.replace(cs, pins=(*cs.pins, *(
        p for p in base_solution.get("levels") or ()
        if isinstance(p, Pin) and p.source.generator == BRIDGE_GEN and p.v in free)))
    # #1918 R4-2: a standing road kerb's station abeam a run-out's
    # standing vertex across a step over the bar is RELEASED where its own
    # law lets it (``pipeline/neck_release``)
    rep_necks, necks = late_neck_release(
        base_solution["pm"], pm, fixed, cs, law,
        {v: (a, b) for v, (a, b, _t_) in prob.added.splits.items() if v in fixed},
        frozenset(base_solution["pm"].vertices) - prob.led, to_ll=to_ll)
    runs: dict[str, _t.Any] = {}
    cs, runs["rows"] = runout_rows(pm, law, cs, fixed, dem=getattr(airport, "dem", None))
    # a mapped road continuing from a ramp foot carries its run-out (14i;
    # #669 / #1093) — from the foot's level, a constant of this stage
    cs, foot_roads = foot_road_rows(pm, law, cs, fixed, airport,
                                    ramp_feet(airport, law, airport.frame.entry()),
                                    back_m=FOOT_SPAN_M, max_run_m=MAX_RUN_M)
    out(f"LAST STAGE foot roads (14i): { {k: v for k, v in foot_roads.items() if k != 'list'} }")
    for line in foot_roads.pop("list"):
        out(f"    foot road: {line}")
    runs["foot_road_rows"] = foot_roads
    # owner RULINGS 2026-10-15a (2) / 10-20d (round 3 D4): THE WALL IS THE
    # STEP in this stage too — a road-edge drop's lower side is a gap piece
    # (``airport/riser_wall``), and the pair rows across a declared
    # wall's line leave here as they leave between §20b's stages
    cs, wall_rep = wall_release(pm, law, cs, fixed)
    cs_full = over_standing(base_solution["cs"], cs, prob.led,
                            free.union(prob.added.splits))
    # THE FLOOR, ONE NUMBER AT ONE SITE (spec §55 (5), (15) rule B): the
    # widening reads it here and the sidecar publishes THIS value
    # (``report["stage"]``), so the census follows the stage, never a copy
    floor_m = float(law.tables.emit.terrace.pad_terrace_floor_m)
    yheads = frozenset(getattr(_design_law(law), "yielding_pin_rulings", ()) or ())
    joins = follower_join_yields(pm, cs, fixed, yheads)
    cs, dropped = late_constraints(
        cs, fixed, yheads,
        widen_heads=frozenset(r.split("(")[0].strip()
                              for r in (_CEILING_RULING, _FALLBACK_RULING)),
        widen_floor_m=floor_m, no_widen=frozenset(n.s for n in necks))
    refs = sorted({str(pm.faces[f].ref) for f in prob.added.faces})
    out(f"LAST STAGE (§53 (9)): added {prob.added.report}; unknowns {len(free)}, "
        f"{len(prob.led)} of them a bank's; rows with no unknown dropped {dropped}; "
        f"wall release {wall_rep}; necks {rep_necks}")
    sol, design, conflicts, t_solve = solve_added(prob, cs, airport, law, base_solution,
                                                  options, out, **solve_kw)
    if necks and sol.z:
        from .neck_release import necks_over
        bar = float(law.tables.emit.road_contact.neck_step_m)
        over = necks_over(necks, sol.z, bar)
        out(f"LAST STAGE necks (#1918 R4): {len(rep_necks['released'])} "
            f"station(s) released on {rep_necks['released_edges']} edge(s), "
            f"{len(rep_necks['walls'])} wall(s); {len(over)} released neck(s) "
            f"still over {bar} m after the solve")
        for s_, v_, d_ in over:
            out("    neck over the bar: station %.7f,%.7f vs %.7f,%.7f step %.3f m"
                % (*to_ll(*pm.vertices[s_].xy), *to_ll(*pm.vertices[v_].xy), d_))
    for r in joins:                      # published with the level they took
        if sol.z:
            r["z_m"] = round(float(sol.z[r["v"]]), 4)
            r["excess_m"] = round(r["z_m"] - r["pinned_m"], 4)
    led = [] if not sol.z else [
        [*(round(float(c), 7) for c in to_ll(*pm.vertices[v].xy)),
         round(float(base_solution["z"][v]), 3), round(float(sol.z[v]), 3)]
        for v in sorted(prob.led, key=lambda v: -abs(sol.z[v] - base_solution["z"][v]))]
    if led:
        out(f"LAST STAGE banks led by a new road: {len(led)}; moved most: " + ", ".join(
            f"{r[3] - r[2]:+.2f} m at {r[0]:.6f},{r[1]:.6f}" for r in led[:8]))
    return pm, sol, {
        "cut": cut.report, "cl": cut.cl,
        "followers": {"vertices": len(free), "runouts": len(prob.added.faces),
                      "follower_ribbon_refs": refs},
        "join": {**prob.added.report, "necks": rep_necks, "banks_led": led},
        "runouts": runs, "wall_release": wall_rep,
        "stage": {"floor_m": floor_m, "followers": refs},
        "dropped": dropped, "cs": cs, "cs_full": cs_full, "fixed": fixed, "shape": prob.shape,
        "added": prob.added.faces,
        "pin_yield": [*(base_solution.get("pin_yield") or ()), *joins],
        "design": design, "hard_conflict": conflicts,
        "wall_s": {"cut": round(cut.wall_s, 2), "map": round(prob.wall_s, 2),
                   "solve": round(t_solve, 2)}}


def solve_added(prob, cs: ConstraintSet, airport, law: Law, base_solution, options,
                out: _t.Callable[[str], None], **solve_kw) -> tuple[_t.Any, _t.Any, list, float]:
    """``solve.design.solve_late_stage`` on a late problem and its bar: ``(solution,
    design report, the base's conflict records and its own, seconds)``.
    NOTHING STANDING MOVES: every vertex of the base but a bank a new road
    leads comes out at the base's very level, or this raises."""
    from ..solve.design import solve_late_stage
    from ..solve.design_stage import held_as, level_lines, levels_off
    t0 = time.perf_counter()
    sol, design = solve_late_stage(prob.pm, cs, law, prob.fixed, options, **solve_kw)
    seconds = time.perf_counter() - t0
    if sol.z:
        z = base_solution["z"]
        moved = [v for v in base_solution["pm"].vertices
                 if v not in prob.led and float(sol.z[v]) != float(z[v])]
        if moved:
            raise RuntimeError(f"the last stage moved {len(moved)} standing vertices: "
                               f"{moved[:10]}")
        out(f"LAST STAGE: {len(base_solution['pm'].vertices) - len(prob.led)} standing "
            f"vertices at the base's own level, none moved")
    feas = getattr(design, "hard_feasibility", None)
    if feas is not None:
        out(f"LAST STAGE relaxed by head (§55 (5)): {feas.by_head_line()}")
    for line in level_lines(levels_off(held_as(prob.fixed), sol.z, law), len(prob.fixed),
                            prob.pm, airport.frame.transformers()[1]):
        out("LAST STAGE: " + line)
    # THE BASE'S RELAXATIONS STAY PUBLISHED (§55 (4) iv)
    return sol, design, [*(dict(r) for r in (base_solution.get("hard_conflict") or ())),
                         *(dict(r) for r in design.hard_conflict)], seconds


def with_cells(cl_cut, extra: _t.Sequence[_t.Any]):
    """The next stage's classification: the stage before's cut ``cl_cut``
    with ``extra`` (the car lots) appended under fresh
    ids."""
    nid = max((c.id for c in cl_cut.cells), default=-1) + 1
    return _dc.replace(cl_cut, cells=tuple(cl_cut.cells) + tuple(
        _dc.replace(c, id=nid + k) for k, c in enumerate(extra)))


def run_last_stages(cl, airport, law: Law, base_solution: _t.Mapping[str, _t.Any], *,
                    out: _t.Callable[[str], None] = print, rules=None, options=None,
                    records: _t.Any = None, **solve_kw) -> "tuple[_t.Any, _t.Any, dict] | None":
    """THE LAST STAGES (#2206; owner 2026-11-21: "we shouldn't be rerunning
    that long complex calculation more than once per airport"): THE RUN-OUTS
    (issue #669, owner 2026-12-12d; only where the base's levels leave a
    ramp's foot, or a road at the patch's edge, off the ground), then THE CAR
    LOTS (#2114 round 2, ``pipeline/car_lot_stage``), cut against the solved
    map with the run-outs on it: each added to the map the stage before
    solved and solved against its levels (:func:`late_solve`).

    ``(the map, solution, report)``, or ``None``: nothing runs out and the
    airport has no car lot.  ``records`` (``pipeline/late_records.
    LateRecords``): the cuts and the solves through their stage-cache
    records."""
    from .car_lot_stage import lot_cells
    lots = lot_cells(cl)
    cl_x = _dc.replace(cl, cells=tuple(c for c in cl.cells if not is_car_lot_ref(c.ref)))
    base, got = dict(base_solution), None
    for stage, mode in (("runouts", {}), ("car_lots", {"lots_only": True})):
        if mode and not lots:
            break
        cl_in = with_cells(cl_x, lots) if mode else cl_x

        def cut_run(o, cl_in=cl_in, base=base, mode=mode):
            return late_cut(cl_in, airport, law, base, rules=rules, out=o, **mode)
        cut = cut_run(out) if records is None else records.cut(cl_in, stage, cut_run, out)
        if not cut.added:
            continue
        out(f"LAST STAGE {stage}: {len(cut.added)} cell(s) added to the solved map")

        def run(o, cut=cut, base=base, mode=mode):
            return late_solve(cut, airport, law, base, options=options, out=o, **mode, **solve_kw)
        pm, sol, rep = run(out) if records is None else records.solve(cut, base, stage, run, out)
        got = pm, sol, rep if got is None else _then_lots(got[2], rep)
        base = {**base, "pm": pm, "z": sol.z, "pin_yield": rep["pin_yield"],
                "hard_conflict": rep["hard_conflict"], "cs": rep["cs_full"]}
        cl_x = cut.cl
    return got


def _then_lots(prev: dict, lot: dict) -> dict:
    """The car lots' report over the stage before it (its records stand;
    the final map's sets and the solve's records are the lots')."""
    rep = {**prev, **{k: lot[k] for k in ("cl", "cs", "cs_full", "fixed", "shape",
                                          "pin_yield", "design", "hard_conflict",
                                          "car_lots")}}
    rep["wall_s"] = {k: round(prev["wall_s"][k] + lot["wall_s"][k], 2) for k in lot["wall_s"]}
    rep["added"] = prev["added"] | lot["added"]
    rep["design"].stages["runout_stage"] = dict(prev["design"].stages)
    return rep

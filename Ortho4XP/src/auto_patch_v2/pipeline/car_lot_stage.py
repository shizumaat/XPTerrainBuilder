"""THE CAR LOTS' OWN STAGE (#2114 round 2 P1; owner RULINGS 2026-11-16p) —
the last of the last stages (``pipeline/late_stage.run_last_stages``).

A car lot (``classify/car_lot``) is in neither the base map nor the base
solve (``pipeline/stage_one_map.gap_free``).  It is cut and solved AFTER every
other stage, the run-outs included, with every level they gave a CONSTANT,
added to their map as a run-out is (``pipeline/late_append``).  What is the car
lots' own:

- THE CUT (P4/P5, ``classify/car_lot.cut_car_lots``): each lot cut against
  every face of the solved map grown by the §52 stand-off, the adjacent-
  ground bands included — a lot never takes a band's ground;
- ALONE (``late_constraints`` ``alone``): no row couples a lot to a
  constant but the stage's own follow row (P3,
  ``constraints/car_lot_follow``): §28's frontage, the apron-edge ramp and
  the road-end contact read a car lot nowhere;

Nothing standing moves BY CONSTRUCTION: every vertex of the earlier map is
a constant here.  MEASURED (round 1, the lot in the one map and the one
solve, KBNA): 229 standing nodes moved > 0.1 m — a pad 0.33 m, a zone band
0.40 m, road ends 4.6 m — and 48 standing nodes were new."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from ..classify.car_lot import car_anchors, cut_car_lots
from ..constraints.car_lot_follow import car_lot_follow_rows
from ..law import Law
from ..model.constraints import ConstraintSet
from ..model.planar import is_car_lot_ref
from .late_append import late_problem
from .stage_one_map import late_constraints, over_standing

__all__ = ["car_lot_cut", "car_lot_solve", "lot_cells"]


def lot_cells(cl) -> list:
    """The car-lot cells of ``cl``."""
    return [c for c in cl.cells if is_car_lot_ref(c.ref)]


def car_lot_cut(cl, pm_base, law: Law, rules) -> tuple[_t.Any, dict]:
    """``cl`` with every car lot cut against the solved map ``pm_base``
    (P4/P5) — the late cut's report shape, ``car_lots`` the lots' own."""
    lots = lot_cells(cl)
    rest = _dc.replace(cl, cells=tuple(c for c in cl.cells if not is_car_lot_ref(c.ref)))
    from .late_stage import with_cells
    parts, rep = cut_car_lots(lots, pm_base, law, rules)
    return with_cells(rest, parts), {"car_lots": rep}


def car_lot_solve(cut, airport, law: Law, base_solution: _t.Mapping[str, _t.Any], *,
                  options=None, out: _t.Callable[[str], None] = print, **solve_kw
                  ) -> tuple[_t.Any, _t.Any, dict]:
    """The car lots solved alone against the constants (module docstring):
    ``(the map, solution, report)`` in ``late_stage.late_solve``'s shape,
    the stage's own records under ``car_lots``."""
    from ..law.tables import design as _design_law
    from .connected_pavement import BEHIND_STEP
    from .late_stage import solve_added
    prob = late_problem(base_solution, cut, airport, law, out, leads=False)
    pm, fixed = prob.pm, prob.fixed
    yheads = frozenset(getattr(_design_law(law), "yielding_pin_rulings", ()) or ())
    own, dropped = late_constraints(prob.cs, fixed, yheads, alone=True)
    anchors = {c.ref: car_anchors(c) for c in cut.added}
    rows, follow = car_lot_follow_rows(pm, law, fixed, anchors,
                                       getattr(airport, "dem", None), BEHIND_STEP)
    cs_stage = ConstraintSet.from_rows([*own.rows(), *rows])
    out(f"LAST STAGE car lots (#2114 round 2): cut {cut.report['car_lots']}; "
        f"added {prob.added.report}; unknowns {len(prob.free)}; rows dropped {dropped}")
    out(f"LAST STAGE car lots follow (P3): {follow['rows']} rows, "
        f"{follow['welded_lots']} lot(s) welded, {follow['terraced_lots']} with a declared "
        f"terrace ({len(follow['terraces'])} lot|ring pairs), "
        f"{len(follow['conflicts'])} vertices between two disagreeing neighbours")
    sol, design, conflicts, t_solve = solve_added(prob, cs_stage, airport, law, base_solution,
                                                  options, out, **solve_kw)
    return pm, sol, {
        "cut": cut.report, "cl": cut.cl,
        "followers": {"vertices": len(prob.free), "car_lot_faces": len(prob.added.faces)},
        "join": prob.added.report, "runouts": {}, "wall_release": {},
        "stage": {"floor_m": float(law.tables.emit.terrace.pad_terrace_floor_m),
                  "followers": []},
        "dropped": dropped, "car_lots": {"cut": cut.report["car_lots"], "follow": follow},
        "cs": cs_stage,
        "cs_full": over_standing(base_solution["cs"], cs_stage, frozenset(), prob.free),
        "fixed": fixed, "shape": prob.shape, "added": prob.added.faces,
        "pin_yield": list(base_solution.get("pin_yield") or ()), "design": design,
        "hard_conflict": conflicts,
        "wall_s": {"cut": round(cut.wall_s, 2), "map": round(prob.wall_s, 2),
                   "solve": round(t_solve, 2)}}

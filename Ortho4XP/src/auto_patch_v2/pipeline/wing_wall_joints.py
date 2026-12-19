"""A RAMP WING'S WALLS ARE ITS STEP, DECLARED (#2099 G4 W; owner RULINGS
2026-10-03c "the wall is the step", 2026-10-15b the declared wall step,
2026-11-13t a thin retaining wall hides its own step, 2026-11-16d).

A ramp wing's cut (``planar/wing_cut._ramp_cut``) holds the floor between
its walls at their feet and the strips behind them at their tops; the
change of level stands inside each wall's own plan (``WingCut.walls``,
``wing_wall:<ramp>`` ground).  One ``terrace_joints`` record (``kind``
``wall_terrace``) per wall plan, along the plan's OUTLINE (every segment
across the wall crosses it), declares the step: the solved step across it
where the solve put less there than the wall, never more than the wall's
own height (its top over its foot) -- plus the emit's rounding, as
``publication.wall_terrace_joints`` declares a pack retaining wall.  The
strip families forgive a pair across the line up to it and price any
excess.  Nothing here names an airport.

THE WALLS' PLANS WITH THEIR OWN FOOT AND TOP (RULINGS 2026-12-18c; reader:
``verify/steps.WallPlans``): ``outline_ll`` (exterior rings), ``holes_ll``
where the plan has any, ``top`` and ``foot`` -- ``[[lat, lon, z], ...]``
along the wall's face, absolute, ``z`` null where the wall retains nothing.
Two sources: a pack retaining wall (:func:`retaining_levels`, beside the
outline ``publication.retaining_walls`` writes) and every wing cut's wall
lines (:func:`wing_walls`, sidecar ``wing_walls``), whose feet and tops stand
over the mouth's floor as the cut's own rows seat them
(``constraints/wing_cut.floor_zeros``).  Nothing here reaches the solve.
"""
from __future__ import annotations

import math
import typing as _t

from ..constraints.wing_cut import floor_zeros
from ..law import Law
from ..model.planar import PlanarMap

__all__ = ["wing_wall_joints", "retaining_levels", "wing_walls", "LABEL"]

#: the joint's shape label (``wing_wall:<ramp>``, the plan's own ref)
LABEL = "wing_wall"

#: the patch writes elevations to the centimetre (``publication._EMIT_Z_ROUND_M``)
_EMIT_Z_ROUND_M = 0.01


def wing_wall_joints(planar: PlanarMap, law: Law,
                     z: _t.Sequence[float] | None = None) -> list[dict[str, _t.Any]]:
    """The module doc's records, one per ramp wall plan."""
    cuts = [c for c in getattr(planar, "wing_cuts", ()) or () if getattr(c, "walls", ())]
    if not cuts:
        return []
    from shapely.geometry import Point, Polygon

    from .ribbon_steps import _to_ll
    to_ll = _to_ll(planar)
    out: list[dict[str, _t.Any]] = []
    for cut in cuts:
        for ring in cut.walls:
            plan = Polygon(ring).buffer(0.0)
            near = [ln for ln in cut.lines
                    if any(plan.distance(Point(p)) <= 0.5 for p in (*ln.face, *ln.back))]
            height = max((t - f for ln in near for f, t in zip(ln.foot, ln.top, strict=True)),
                         default=0.0)
            step = _solved_step(planar, plan, z) if z is not None else None
            declared = round((height if step is None else min(height, step)) + _EMIT_Z_ROUND_M, 4)
            pts = [list(to_ll(x, y)) for x, y in (*ring, ring[0])]
            out.append({"points": pts, "step_m": declared, "declared_step_m": declared,
                        "faced": False, "kind": "wall_terrace", "faces": [],
                        "shapes": [cut.wall_ref], "gap": False, "roles": ["graded_strip"],
                        "pairs": 0, "length_m": round(plan.length / 2.0, 2),
                        "height_m": round(height, 3),
                        "emitted_step_m": None if step is None else round(step, 3)})
    return out


def _solved_step(planar: PlanarMap, plan, z) -> "float | None":
    """The largest solved step across ``plan``: the vertices within half a
    metre of its outline, the highest less the lowest; ``None`` with fewer
    than two."""
    from shapely.geometry import Point
    x0, y0, x1, y1 = plan.buffer(0.5).bounds
    zs = [float(z[v]) for v, vx in planar.vertices.items()
          if x0 <= vx.xy[0] <= x1 and y0 <= vx.xy[1] <= y1
          and plan.exterior.distance(Point(vx.xy)) <= 0.5 and not math.isnan(float(z[v]))]
    return max(zs) - min(zs) if len(zs) >= 2 else None


def _level(to_ll, xy, z: "float | None") -> list:
    lat, lon = to_ll(float(xy[0]), float(xy[1]))[:2]
    return [round(float(lat), 8), round(float(lon), 8), None if z is None else round(float(z), 3)]


def retaining_levels(wall, to_ll) -> dict[str, list]:
    """The ``top`` / ``foot`` keys of one ``WallSides``: its profiles along
    its faces; a wall whose foot is unread stands its own height under its
    top.  Empty where the top is unread: it states no level."""
    if wall.upper_face is None or not wall.top_profile:
        return {}

    def along(face, profile) -> list:
        return [_level(to_ll, face.interpolate(s).coords[0], z) for s, z in profile]
    if wall.lower_face is not None and wall.foot_profile:
        foot = along(wall.lower_face, wall.foot_profile)
    else:
        foot = along(wall.upper_face, [(s, None if z is None else z - float(wall.height_m))
                                       for s, z in wall.top_profile])
    return {"top": along(wall.upper_face, wall.top_profile), "foot": foot}


def wing_walls(planar: PlanarMap, law: Law, z: "_t.Sequence[float] | None"
               ) -> list[dict[str, _t.Any]]:
    """Sidecar ``wing_walls``: one record per wall line of every wing cut."""
    cuts = tuple(getattr(planar, "wing_cuts", ()) or ())
    if not cuts or z is None:
        return []
    from .ribbon_steps import _to_ll
    to_ll = _to_ll(planar)
    out: list[dict[str, _t.Any]] = []
    for cut, zero in zip(cuts, floor_zeros(planar, law, cuts, z), strict=True):
        if zero is None:
            continue
        for ln in cut.lines:
            if len(ln.face) < 2:
                continue
            ring = [*ln.face, *reversed(ln.back), ln.face[0]]
            out.append({
                "wing": ln.wing, "mouth": cut.mouth,
                "outline_ll": [[_level(to_ll, p, None)[:2] for p in ring]],
                "top": [_level(to_ll, p, zero + t) for p, t in zip(ln.back, ln.top, strict=True)],
                "foot": [_level(to_ll, p, zero + f)
                         for p, f in zip(ln.face, ln.foot, strict=True)]})
    return out

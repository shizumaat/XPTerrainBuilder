"""THE CUT'S END RAMPS — beyond each end of a covered cut's lower level the
ground grades to the open cut at the RAIL grade, never steps (#1333; owner
RULINGS 2026-10-28r (3), with 2026-10-28k Q233 a).

Owner, 2026-10-28T05:47:49Z (259): "A, and then grade terrain to meet either
end of the object rails smoothly".  The level of ``planar/covered_cut``
stands where the objects put it (28r (3)); the open cut beyond it is the
lidar's.  MEASURED LFLL (capture replay at b8c456c9): ``building8/p1`` at
230.38 m against the base mesh's 228.9 m just north of the station and
229.5 m south of it -- a 0.9-1.4 m step at both ends.

THE END: where a mapped cutting way crosses the level's ring for good (it
never comes back into the level) and runs on outside every pad for at least
:data:`CLEAR_M`.  The crossings within
:data:`END_M` of each other are ONE end (the tracks of one cut), its LIP
their centre, its direction their mean outward tangent.  Off the lip a
strip as wide as those tracks' corridors (``classify/pad_cut_corridor.
cutting_corridors``, half a carriageway either side) runs along the
direction as far as the shared ramp law needs to meet the raw ground
(``geom/ramp_profile.runout_profile``: designed at ``[tunnel]
rail_ramp_grade`` off the level, never steeper than ``rail_ramp_max_grade``)
from the block's predicted datum + the level's ``y`` + one plane band
(``PLANE_BAND_M``, 23c: the datum's miss; the block's contact reach is the
datum pin's, not a rigid level's lip -- MEASURED LFLL: ``building8``'s
10.97 m reach ran both strips to the 400 m cap).

The record is a LANDING RUN-OUT (``Registries.landing_runouts``, #711): the
strip becomes a base region in ``planar/landing.landing_cut`` and its rows
are ``constraints/ramp_runout.landing_runout_rows`` -- never above the
level, never below the design ramp off it, onto its ground by its end --
read against the block's SOLVED datum.  One mechanism, one row family: a
viaduct's landing runs out at road grade, a cut's level at rail grade.

The strip keeps two risers off every pad but its level and off the airside
(the census pairs pavement within one riser, ``PAVCAP_WELD_M``).  An end whose
ground ahead stands within ``[cockpit] visual_m`` of the
level, or ABOVE it (the level would climb to it, which a run-out never
does), or whose strip a pad or the airside takes asks nothing; each is
counted.
"""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t
from types import SimpleNamespace

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import substring, unary_union

from ..geom.carve_profile import floor_profile
from ..geom.parts import nonempty_polygon_parts as _parts
from ..geom.ramp_grade import GRADE_SLACK, grade_envelope, least_grade
from ..geom.valid_area import valid_area
from ..law.tables import storey_m

__all__ = ["cut_runouts", "rail_runouts", "road_routes", "exits", "exit_ends"]

#: a crossing is an END only where its way runs on outside every pad this far
CLEAR_M = 20.0
#: crossings this close are one end (the tracks of one cut)
END_M = 60.0
#: the run's bound (``planar/landing_runout.MAX_RUN_M``)
MAX_RUN_M = 400.0


def exits(L, pads, ways, reach: "float | None" = None) -> list:
    """``[(point, (dx, dy))]``: where a cutting way's line leaves the level
    ``L`` for good -- it never comes back into the level (a notch the level
    keeps off a ramp or a pad is no end; within ``reach`` metres of the
    crossing where one is given: a long route walked through junctions can
    run beside a corridor and come back to it a kilometre on) -- and runs on
    outside ``pads`` for :data:`CLEAR_M`."""
    return [(p, d) for p, d, back, _s, _sg in _crossings(L, pads, ways, reach) if back is None]


def _crossings(L, pads, ways, reach: "float | None" = None) -> _t.Iterator:
    """``(point, (dx, dy), back, s, sgn)`` for every crossing of a way's
    line out of the level ``L`` that runs on outside ``pads`` for
    :data:`CLEAR_M`; ``back`` is ``None`` where it leaves for good, else the
    distance along the line to where it comes back into the level (a
    NOTCH, read within ``reach`` of the crossing where one is given); ``s``
    the crossing's station on the line, ``sgn`` the way out along it (+1
    forward)."""
    ring = L.boundary
    for line in ways:
        hit = line.intersection(ring)
        pts = [hit] if hit.geom_type == "Point" else [
            g for g in getattr(hit, "geoms", ()) if g.geom_type == "Point"]
        for p in pts:
            s = line.project(p)
            for sgn in (1.0, -1.0):
                q = line.interpolate(s + sgn * CLEAR_M)
                if q.distance(p) < 0.5 * CLEAR_M:
                    continue                       # the way ends before it clears
                seg = LineString([line.interpolate(s + sgn * 1.0), q])
                if seg.intersects(pads):
                    continue
                far = line.length if reach is None else min(line.length, s + 1.0 + reach)
                near = 0.0 if reach is None else max(0.0, s - 1.0 - reach)
                rest = (substring(line, s + 1.0, far) if sgn > 0
                        else LineString(list(substring(line, near, s - 1.0).coords)[::-1]))
                back = None
                if rest.length > 0.0 and rest.intersects(L):
                    back = 1.0 + min(rest.project(c) for c in _parts_points(rest.intersection(L)))
                d = math.hypot(q.x - p.x, q.y - p.y)
                yield p, ((q.x - p.x) / d, (q.y - p.y) / d), back, s, sgn


def _parts_points(g) -> list:
    """Every vertex of every part of ``g`` (a line's overlap with a level;
    the nearest along the line is where it comes back in)."""
    return [Point(c) for q in (getattr(g, "geoms", None) or [g]) if not q.is_empty
            for c in (q.exterior.coords if q.geom_type == "Polygon" else q.coords)]


def exit_ends(found) -> list:
    """The exits (:func:`exits`) grouped into ENDS (:data:`END_M`):
    ``[(lip, dir, points)]``."""
    groups: list[list] = []
    for p, d in found:
        for g in groups:
            if any(p.distance(q) <= END_M and d[0] * e[0] + d[1] * e[1] > 0.0
                   for q, e in g):
                g.append((p, d))
                break
        else:
            groups.append([(p, d)])
    out = []
    for g in groups:
        x = sum(p.x for p, _d in g) / len(g)
        y = sum(p.y for p, _d in g) / len(g)
        dx = sum(d[0] for _p, d in g)
        dy = sum(d[1] for _p, d in g)
        n = math.hypot(dx, dy) or 1.0
        out.append(((x, y), (dx / n, dy / n), [p for p, _d in g]))
    return out


def cut_runouts(levels: _t.Mapping[str, tuple], held: _t.Mapping[str, dict], airport,
                law, taken, grid: float, counts: dict, rail: bool = False,
                roads: bool = False, named: _t.Sequence = ()) -> dict[str, dict[str, _t.Any]]:
    """``{run-out ref: record}`` for the ENDS of every covered-cut level
    (module docstring).  ``levels``: ``{level ref: (polygon, block ref,
    y)}``; ``taken``: every pad and the airside, which no strip takes.
    ``rail``: a station level stands among them (RULINGS 2026-11-03b (6),
    #1739), so the open RAILWAY ways leaving it are ends too
    (``covered_cut.station_corridors``).  ``roads``: the levels are LOWER
    REGIONS (``planar/level_regions``, two-level round 4 step 8): the
    at-grade mapped ROADS leaving them are the ends, each run along its
    carriageway at the road ramp law (``[tunnel] ramp_grade``, never above
    ``ramp_max_grade``), and an end whose ground ahead stands ABOVE the
    level CLIMBS to it (the record's ``sign`` -1; ``constraints/
    ramp_runout.landing_runout_rows`` mirrors its rows) -- the run is never
    clipped at the aerodrome boundary; ``named`` names what takes an end
    (:func:`_road_runouts`)."""
    from ..airport.airside_group_seat import PLANE_BAND_M
    from ..classify.pad_cut_corridor import cutting_corridors
    from ..geom.ramp_profile import runout_profile
    frame, dem = getattr(airport, "frame", None), getattr(airport, "dem", None)
    if frame is None or dem is None or not levels:
        return {}
    tn = law.tables.structures.tunnel
    if roads:
        return _road_runouts(levels, held, airport, law, taken, grid, counts, named)
    corr = cutting_corridors(airport, law, widen=0.5)
    if rail:
        from .covered_cut import station_corridors
        st = station_corridors(airport, law, open_only=True)
        corr = st if corr is None else (corr if st is None else unary_union([corr, st]))
    if corr is None:
        return {}
    from ..airport.road_ways import mapped_width_m
    from ..classify.pad_cut_corridor import _is_cutting
    admitted = tuple(tn.admitted_values)
    ways, width = [], 0.0
    for w in getattr(airport, "osm_ways", ()) or ():
        tags = getattr(w, "tags", None) or {}
        if len(w.points) >= 2 and (_is_cutting(tags, admitted) or (
                rail and "railway" in tags and tags.get("tunnel", "no") in ("", "no"))):
            ways.append(LineString(w.points))
            width = max(width, mapped_width_m(tags, tn.lane_width_m, tn.default_lanes))
    g, cap = float(tn.rail_ramp_grade), float(tn.rail_ramp_max_grade)
    band = float(law.tables.emit.cockpit.visual_m)
    step = float(law.tables.emit.chords.station_spacing_m)
    riser = max(float(law.tables.emit.identity.min_distinct_spacing_m), 2.0 * float(grid))
    stat = {"ends": 0, "no_datum": 0, "at_grade": 0, "climbs": 0, "taken": 0}
    out: dict[str, dict[str, _t.Any]] = {}
    for ref, (L, bref, y) in sorted(levels.items()):
        hb = held.get(bref) or {}
        datum = hb.get("datum_pred")
        for (lx, ly), (dx, dy), pts in exit_ends(exits(L, taken, ways)):
            stat["ends"] += 1
            if datum is None:
                stat["no_datum"] += 1
                continue
            z0 = float(datum) + float(y) + float(PLANE_BAND_M)

            def ground(s: float, _x=lx, _y=ly, _dx=dx, _dy=dy) -> float:
                return float(dem.z(_x + _dx * s, _y + _dy * s))
            if ground(0.0) >= z0 - band:
                stat["climbs" if ground(0.0) > z0 + band else "at_grade"] += 1
                continue
            prof = runout_profile(z0, ground, g, cap, MAX_RUN_M)
            rec = _end(L, (lx, ly), (dx, dy), pts, prof, ground, width, corr, taken, step,
                       riser, grid, frame)
            if rec is None:
                stat["taken"] += 1
                continue
            rref = _next_ref(out, ref)
            out[rref] = {**rec, "landing": ref, "block": bref, "y": float(y),
                         "z0_pred": round(z0 - float(PLANE_BAND_M), 3),
                         "reach_m": float(PLANE_BAND_M), "g": g, "cap": cap, "kind": "cut_end"}
            taken = unary_union([taken, *rec["polys"]])
    counts["cut_runouts"] = len(out)
    counts["cut_runout_ends"] = stat
    if out:
        counts["cut_runout_list"] = "; ".join(
            f"{r} lip {v['at'][0]},{v['at'][1]} dem {v['dem0']:.2f} run {v['run_m']:.0f} m "
            f"x {v['width_m']:.0f} m" for r, v in sorted(out.items()))
    return out


def rail_runouts(g, airport, held, decks, law, lies_over: _t.Callable, notes: list[str]):
    """``g`` with the cuts of the mapped RAILWAYS that lie on its ground (owner RULINGS
    2026-10-28r (3), 2026-12-12m and 2026-12-18; docs/SEATING-CONTRACT.md, Roads and rails).
    One railway, walked through its junctions, has ONE line (:func:`_rail_line`) through its
    fixed points (:func:`_lies_on`): his ground where it lies on that, the floor under each of
    his ``decks`` (``planar/deck_carve``'s), and the survey at ``held`` (the cells of pavement)
    and where a mapped road crosses at grade.  MEASURED LGAV 37.93426,23.94226: a floor at each
    end of 578 m, and each ran up to the survey.  From every floor the ground is laid along the
    line, as wide as its tracks, to the next fixed point or the survey, first of all shapes: what
    stands over the line there gives it up (the wall beside it is ``object_floor_cells._steps``',
    the banks of the open sides :func:`_open_edges`'), lower ground of his stays.  What no
    railway's grade brings together is named.  A pack that states its ground keeps it.
    ``lies_over``: how far each structure is lifted (``planar/object_floor_cells``)."""
    from ..airport.road_ways import mapped_level, ribbon_half_width_m, road_ways
    from ..classify.rules import load_rules
    from ..geom.authored_ground import NEAR_M, STEP_M, Shape
    from ..geom.parts import hole_free_parts
    from ..geom.ramp_grade import WAY_STEP_M
    from .deck_carve import _JOIN_M, _carve_law
    from .viaduct_road import _graph, _route
    rails = [] if g.stated else road_ways(airport.osm_ways, load_rules().osm_roads.railways)
    his = [s for s in g.ground() if s.z]
    if not rails or not his:
        return g
    ob, tn = law.tables.structures.tunnel.object, law.tables.structures.tunnel
    design, cap = float(tn.rail_ramp_grade), float(tn.rail_ramp_max_grade)
    rim, thick = float(ob.shell_rim_ground_m), float(ob.wall_face_max_thickness_m)
    lies, to_ll = lies_over(airport, g, law), airport.frame.transformers()[1]
    held = unary_union([held, *(
        ln.buffer(ribbon_half_width_m(w.tags, law), cap_style="flat")
        for w, ln in road_ways(airport.osm_ways)
        if w.tags.get("highway") != "corridor" and mapped_level(w.tags, law) == 0)])
    shut = held.buffer(thick)
    shapely.prepare(held)
    own, walked = unary_union([s.polygon for s in his]), Polygon()
    # (a way may stop short of the next: MEASURED LFLL 45.696441,5.072067, 0.4 m at every beam)
    ends = shapely.points([w.points[e] for w, _ln in rails for e in (0, -1)])
    nb = _graph([*(w for w, _ln in rails), *(
        SimpleNamespace(points=(ends[i].coords[0], ends[j].coords[0])) for i, j in
        shapely.STRtree(ends).query(ends, predicate="dwithin", distance=_JOIN_M).T
        if i // 2 < j // 2)])
    n, new = 1 + max(s.n for s in (*g.shapes, *g.banks, *g.bridge_ends)), []

    def at(q) -> str:
        lat, lon = to_ll(q.x, q.y)
        return f"{lat:.6f},{lon:.6f}"
    for w, ln in sorted(rails, key=lambda r: (-r[1].length, str(r[0].id))):
        half = ribbon_half_width_m(w.tags, law)
        if not ln.dwithin(own, half) or walked.covers(ln):
            continue
        axis = _route(w, nb, law)
        fresh = [axis.project(q) for q in _parts_points(axis.difference(walked))]
        walked = walked.union(axis.buffer(STEP_M))
        axis = substring(axis, max(0.0, min(fresh) - MAX_RUN_M), max(fresh) + MAX_RUN_M)
        s = np.append(np.arange(0.0, axis.length - 0.5 * WAY_STEP_M, WAY_STEP_M), axis.length)
        way = shapely.line_interpolate_point(axis, s)
        survey = airport.dem.z_many(*shapely.get_coordinates(way).T)
        on = [*new, *his]
        laid, tree = len(new), shapely.STRtree([t.polygon for t in on])
        fixed, of = _lies_on(on, lies, s, way, half, cap, storey_m(law))
        floor, over = of >= 0, shapely.contains(held, way)
        part = np.cumsum(np.diff(over, prepend=over[0]))
        for a, b, z in _under_decks(airport, decks, axis, law):
            under = (s >= a) & (s <= b)
            fixed[~floor & under] = z
            over &= ~np.isin(part, part[under & over])      # (the deck's own pavement)
        over &= np.isnan(fixed)
        fixed[over] = survey[over]
        line, short = _rail_line(s, survey, fixed, floor, design, cap, _carve_law(law, "rail")[1])
        for k, by in ((k, by) for k, by in short if survey[k] - line[k] >= rim):
            notes.append(f"rail_line_short: {at(way[k])}: at {100.0 * cap:g} % the track out of "
                         f"{on[of[k]].kind} {on[of[k]].n} ends {by:.1f} m off what it runs to")
        dug = (floor | np.isnan(fixed)) & (line < survey - STEP_M)
        for run in np.split(np.arange(len(s)), np.flatnonzero(np.diff(dug)) + 1):
            k = run[floor[run]]
            if not (len(k) and dug[run[0]] and (survey - line)[k].max() >= rim):
                continue
            # (at a step between two floors of his the line steps too)
            for q in np.split(run, 1 + np.flatnonzero(
                    np.abs(np.diff(line[run])) > 2.0 * cap * np.diff(s[run]))):
                a, b = (s[i] + 0.5 * e * WAY_STEP_M * (i != end) for i, e, end in (
                    (q[0], -1, run[0]), (q[-1], 1, run[-1])))
                plan = substring(axis, max(a, 0.0), b).buffer(
                    half, cap_style="flat", join_style="mitre").difference(shut)
                lift = lies.get(on[of[k[0]]].structure, 0.0)

                def height(xy, q=q, axis=axis, s=s, line=line) -> np.ndarray:
                    return np.interp(shapely.line_locate_point(axis, shapely.points(xy)),
                                     s[q], line[q])
                for i in sorted(tree.query(plan, predicate="intersects")):
                    t = on[i]
                    over = plan.intersection(t.polygon)
                    if not over.area:
                        continue
                    xy = shapely.get_coordinates(over)
                    up = float(np.median(t.at(xy) + lies.get(t.structure, 0.0) - height(xy)))
                    # (what is laid, and what his track lies on, gives up nothing)
                    if up <= STEP_M or i < laid or i in of:
                        plan = plan.difference(t.polygon)
                    elif up > rim and over.area > thick:
                        notes.append(f"rail_through_pad: {at(over.representative_point())}: "
                                     f"{t.kind} {t.n} of structure {t.structure} gives up "
                                     f"{over.area:.0f} m2 {up:.2f} m over the track")
                for part in hole_free_parts(plan, WAY_STEP_M):
                    xy = shapely.get_coordinates(part.exterior.segmentize(
                        float(ob.wall_sample_m)))[:-1]
                    new.append(Shape("floor", on[of[k[0]]].structure, n + len(new),
                                     tuple(map(tuple, xy.tolist())),
                                     tuple((height(xy) - lift).round(3).tolist()), cls="cut"))
            for q in np.split(run, np.flatnonzero(np.diff(floor[run])) + 1):
                if not floor[q[0]] and len(q) > CLEAR_M:
                    f = k[np.abs(k - q[0]).argmin()]
                    i, j = (q[0], q[-1]) if abs(f - q[0]) <= abs(f - q[-1]) else (q[-1], q[0])
                    notes.append(
                        f"rail_runout: {at(way[i])}: along the track out of {on[of[f]].kind} "
                        f"{on[of[f]].n} of structure {on[of[f]].structure}, {len(q)} m at up to "
                        f"{100.0 * np.abs(np.diff(line[q]) / np.diff(s[q])).max():.2f} % from "
                        f"{line[i]:.2f} to {line[j]:.2f} at {at(way[j])}")
    return _dc.replace(g, shapes=(*new, *g.shapes),
                       landings=g.landings | {s.n for s in new}) if new else g


def _lies_on(shapes, lies, s, way, half: float, cap: float, storey: float
             ) -> tuple[np.ndarray, np.ndarray]:
    """``(height, which of shapes)`` at each of the stations ``way`` of a railway of the ground
    it lies on (nan, -1: none): under it, or within ``half`` its width beside it, and for at
    least half of the :data:`END_M` before or after (MEASURED LGAV 37.934312,23.942321: a
    road's bridge, 14 m of it), but none a ``storey`` over other ground it lies on that no
    railway comes up from at ``cap`` (37.936089,23.944157: a hall's pad over the second track).
    Of two it is the one it stays on the longest (37.936699,23.944559: a pit of 22 m in a
    platform's floor)."""
    fixed, of = np.full(len(s), np.nan), np.full(len(s), -1)
    plans = np.array([t.polygon for t in shapes], object)
    i, j = shapely.STRtree(plans).query(way, predicate="dwithin", distance=half)
    if not len(i):
        return fixed, of
    off = shapely.distance(way[i], plans[j])
    order = np.lexsort((j, off, i))         # (by station, the nearest first, the one on top)
    i, j, off = i[order], j[order], off[order]
    i, j = (q[(off > 0.0) | np.r_[True, np.diff(i) > 0]] for q in (i, j))
    z = np.zeros(len(i))
    for k in np.unique(j):
        z[j == k] = shapes[k].at(shapely.get_coordinates(way[i[j == k]])) + lies.get(
            shapes[k].structure, 0.0)
    first = np.flatnonzero(np.r_[True, np.diff(i) > 0])
    along = s[i][first] - s[i][:, None]
    level = np.logical_or.reduceat(np.abs(z - z[:, None]) < storey, first, axis=1)
    keep = 2.0 * np.maximum(*((level & (along * e >= 0.0) & (along * e < END_M)).sum(1)
                              for e in (1.0, -1.0))) >= END_M
    low = np.full(len(s), np.inf)
    np.minimum.at(low, i[keep], z[keep])
    over = z >= np.array(list(grade_envelope(s, low, cap, lower=True).values()))[i] + storey
    keep &= ~np.isin(j, j[keep & over])     # (all of it: a level floor is no way up)
    last = np.argsort(np.bincount(j)[j][keep][::-1], kind="stable")
    i, j, z = (q[keep][::-1][last] for q in (i, j, z))
    fixed[i], of[i] = z, j                  # (the last of a station is the one that stays)
    return fixed, of


def _under_decks(airport, decks, axis, law) -> _t.Iterator[tuple[float, float, float]]:
    """``(from, to, floor)`` along ``axis`` under each of his ``decks``: the floor the deck's
    own cut has there (``planar/deck_carve``)."""
    from ..geom.carve_profile import PathFrame
    from ..model.deck_bank import bank_past_m
    from .deck_carve import _deck_paths, _estimate_floor, _stretches
    for d in decks:
        for a, b, _d in _stretches(PathFrame(axis.coords), axis, [d], bank_past_m(law)):
            for cut in _deck_paths(d, decks, airport, law).paths:
                yield a, b, min(_estimate_floor(d, cut.terrain, a_, b_, cut.clearance_m, law)
                                for a_, b_, k in cut.stretches if k == d.object_id)


def _rail_line(s, survey, fixed, floor, design: float, cap: float, rate: float
               ) -> tuple[np.ndarray, list[tuple[int, float]]]:
    """``(line, [(station, what it misses by)])``: the one height of a railway at each of the
    stations ``s``: ``fixed`` where that is stated (else nan), and never over the ``survey``
    elsewhere (``geom/carve_profile.floor_profile``).  It leaves a ``floor`` of his at the
    ``design`` grade, steeper only where the next one, or the survey within
    :data:`MAX_RUN_M` and before the way ends, asks it, and never over ``cap``: what is left
    then is named with the lower of the two."""
    line, short = np.where(np.isnan(fixed), survey, fixed), []
    k = np.flatnonzero(~np.isnan(fixed))
    for a, b in zip([None, *k], [*k, None], strict=True) if len(k) else ():
        if a is None or b is None:          # (to the survey)
            e = b if a is None else a
            if not floor[e]:
                continue
            q = (np.arange(e)[::-1] if a is None else np.arange(e + 1, len(s)))
            q = q[np.abs(s[q] - s[e]) <= MAX_RUN_M]
            run, rise = np.abs(s[q] - s[e]), survey[q] - fixed[e]
            if not len(q) or rise[0] <= 0.0:
                continue
            need = least_grade(zip(run, np.maximum(rise, 0.0), strict=True))
            to = -1 if need > cap else int(np.argmin(np.maximum(rise, 0.0) / run))
            if need > design:
                q = q[:to + 1] if to >= 0 else q
            goal = (q[-1], fixed[e] + min(need, cap) * run[len(q) - 1]) if need > design else None
            left = float(survey[q[-1]] - goal[1]) if goal and need > cap else 0.0
        elif b - a < 2 or not (floor[a] or floor[b]):
            continue
        else:
            e, far = (a, b) if fixed[a] <= fixed[b] else (b, a)
            q, rise = np.arange(a + 1, b), fixed[far] - fixed[e]
            need = rise / (s[b] - s[a])
            goal = (far, fixed[e] + min(need, cap) * (s[b] - s[a]))
            left = float(fixed[far] - goal[1])
        if left > 0.0:
            short.append((int(e), left))
        m = np.unique([e, *q, *(goal[:1] if goal else ())])
        ends = sorted((s[i], s[i], z) for i, z in ((e, fixed[e]), *([goal] if goal else [])))
        got = floor_profile(s[m], survey[m], ends, min(max(need, design), cap) * GRADE_SLACK, rate)
        line[q] = np.minimum(got, survey[m])[np.searchsorted(m, q)]
    return line, short


def _road_runouts(levels, held, airport, law, taken, grid: float, counts: dict,
                  named: _t.Sequence = ()) -> dict[str, dict[str, _t.Any]]:
    """:func:`cut_runouts` for a lower region's ROADS (``roads``): the same
    lips, along the at-grade carriageways (``road_yield.road_carriageways``)
    at the road ramp law, descending or CLIMBING to the ground ahead.  An
    end is ONE route's crossing of the level's rim (never grouped across
    :data:`END_M`), its strip that route's own carriageway (its half-width
    either side, clipped to that carriageway alone): grouped, or clipped to
    every carriageway, a strip spanned up to 111 m of parallel roads and
    tilted every cross street it swallowed along its axis (MEASURED KATL
    replay: road_cross_section 53 -> 208 / 225).  ``named``: ``[(ref,
    polygon)]`` of ``taken``, to name the pad or airside that takes an end
    (``level_runout_ends["taken_by"]``)."""
    from ..airport.airside_group_seat import PLANE_BAND_M
    from ..geom.ramp_profile import runout_profile
    frame, dem = getattr(airport, "frame", None), getattr(airport, "dem", None)
    if frame is None or dem is None or not levels:
        return {}
    tn = law.tables.structures.tunnel
    # a road is mapped in many short ways: the run is read along its ROUTE,
    # never per way (``viaduct_road._route``, R6) -- MEASURED LFPG T2: the
    # corridor's west roads, 37-177 m ways, each "ended before it cleared"
    ways = road_routes(airport, law, [L for L, _b, _y in levels.values()], grid)
    if not ways:
        return {}
    from ..law.tables import road_terrain_cap
    g, cap = float(tn.ramp_grade), float(tn.ramp_max_grade)
    tcap = float(road_terrain_cap(law))
    step = float(law.tables.emit.chords.station_spacing_m)
    riser = max(float(law.tables.emit.identity.min_distinct_spacing_m), 2.0 * float(grid))
    stat = {"ends": 0, "no_datum": 0, "climbs": 0, "falls": 0, "taken": 0, "to_junction": 0}
    taken_by: list[str] = []
    out: dict[str, dict[str, _t.Any]] = {}
    pads = taken
    for ref, (L, bref, y) in sorted(levels.items()):
        # a crossing clears off the PADS and the airside alone: a run-out
        # minted for another road is no pad (2120-F6: -10619's strip over
        # the junction it shares with -4173 refused -4173's exit); the strip
        # itself is still clipped off every earlier one (``taken``, :func:`_end`)
        for p, (dx, dy), h, corr, z0, fix in _road_exits(
                L, (held.get(bref) or {}).get("datum_pred"), y, ways, pads, grid, riser):
            stat["ends"] += 1
            if z0 is None:
                stat["no_datum"] += 1
                continue
            lx, ly = p.x, p.y

            def ground(s: float, _x=lx, _y=ly, _dx=dx, _dy=dy) -> float:
                return float(dem.z(_x + _dx * s, _y + _dy * s))
            sign = 1.0 if ground(0.0) < z0 else -1.0
            stat["falls" if sign > 0 else "climbs"] += 1
            # the run is laid out off the level the solve may hold FURTHEST
            # from the ground (the datum's miss, one plane band, 23c): the
            # predicted datum is no solved one (MEASURED KIAH: 28.77
            # predicted, 28.08 solved -- the lip read "at grade")
            # the grade the junction needs is read off the level itself; the
            # plane band only lengthens the run (the rows ride the solved level)
            ge, ce, fix_m = _to_fixed(z0, (lx, ly), (dx, dy), fix, dem, g, cap, tcap)
            stat["to_junction"] += ge > g
            prof = runout_profile(z0 + sign * float(PLANE_BAND_M), ground, ge, ce, MAX_RUN_M)
            rec = _end(L, (lx, ly), (dx, dy), [p], prof, ground, h, corr, taken,
                       step, riser, grid, frame)
            if rec is None:
                stat["taken"] += 1
                taken_by.append(_taker(ref, L, (lx, ly), (dx, dy), prof, h, corr, named,
                                       2.0 * riser, frame))
                continue
            rref = _next_ref(out, ref)
            out[rref] = {**rec, "landing": ref, "block": bref, "y": float(y),
                         "sign": sign, "from_level": True,
                         "z0_pred": round(z0, 3), "reach_m": float(PLANE_BAND_M),
                         "g": ge, "cap": ce, "fix_m": fix_m, "kind": "level_end"}
            taken = unary_union([taken, *rec["polys"]])
    # the callers' counts add up (``level_regions.seed_levels`` per seed)
    counts["level_runouts"] = counts.get("level_runouts", 0) + len(out)
    prev = counts.get("level_runout_ends") or {}
    ends = {k: prev.get(k, 0) + v for k, v in stat.items()}
    ends["taken_by"] = [*prev.get("taken_by", []), *taken_by]
    counts["level_runout_ends"] = ends
    lines = [f"{r} lip {v['at'][0]},{v['at'][1]} {'climbs' if v['sign'] < 0 else 'falls'} "
             f"dem {v['dem0']:.2f} from {v['z0_pred']:.2f} run {v['run_m']:.0f} m "
             f"x {v['width_m']:.0f} m at {100.0 * v['g']:.1f} %"
             + (f" to a junction {v['fix_m']:.0f} m" if v['fix_m'] is not None else "")
             for r, v in sorted(out.items())]
    if lines:
        counts["level_runout_list"] = "; ".join(
            [counts["level_runout_list"], *lines] if counts.get("level_runout_list") else lines)
    return out


def _road_exits(L, datum, y: float, ways, taken, grid: float, riser: float) -> _t.Iterator:
    """``(lip, (dx, dy), half-width, corridor, z0, junction)`` for every
    ROAD EXIT of the level ``L`` (:func:`_road_runouts`' reader): each route
    of ``ways`` (``[(route, half-width, junction stations)]``,
    :func:`road_routes`) within a grid of the level, where it leaves through
    the level's rim (:func:`_crossings`, off ``taken``) for good, or out to a JUNCTION
    before it comes back in (2120-F6, owner 2026-11-17T18:47Z: the road
    "may climb at 15 % to its junction" -- a notch whose road meets
    another first is an exit to that fixed point; one with no junction
    before it comes back is no end); one lip per crossing (two routes
    within ``riser``: one end); ``z0`` the level's predicted height there
    (``datum + y``), ``None`` without a ``datum``; ``junction`` the next
    junction's point along the road out, or ``None``."""
    lips: list = []                        # two routes over one crossing: one end
    z0 = None if datum is None else float(datum) + float(y)
    for wy, h, js in [w for w in ways if w[0].distance(L) <= max(grid, 0.5)]:
        corr = wy.buffer(h, cap_style="flat")
        for p, d, back, s, sgn in _crossings(L, taken, [wy]):
            # a junction within half the carriageway of the lip stands on the
            # level's edge (its other road meets the level there): no fixed
            # point ahead (MEASURED LOWW, RJTT: junctions 1.0-1.4 m off the lip
            # steepened 5 % run-outs to 20 %)
            ahead = sorted(sgn * (sj - s) for sj in js if sgn * (sj - s) > h)
            fix = ahead[0] if ahead else None
            if back is not None and (fix is None or fix >= back):
                continue                   # a notch: the road comes back first
            if any(p.distance(q) <= riser for q in lips):
                continue
            lips.append(p)
            yield p, d, h, corr, z0, (None if fix is None else wy.interpolate(s + sgn * fix))


def _to_fixed(z0: float, lip, d, fix, dem, g: float, cap: float, tcap: float
              ) -> tuple[float, float, "float | None"]:
    """``(design grade, cap, distance)`` of a road run-out off a level at
    ``z0`` toward the road's next FIXED POINT ``fix`` (a junction, or
    ``None``): where the design grade ``g`` cannot close the level's offset
    to that point's ground in the distance to it, the run steepens to the
    grade that does -- never steeper than needed, never past the road on
    steep ground's cap ``tcap`` (owner RULINGS 2026-11-17e,
    ``tables.road_terrain_cap``); the cap rises with it."""
    if fix is None:
        return g, cap, None
    D = (fix.x - lip[0]) * d[0] + (fix.y - lip[1]) * d[1]
    if D <= 0.0:
        return g, cap, None
    need = abs(float(dem.z(fix.x, fix.y)) - z0) / D
    if need <= g:
        return g, cap, round(D, 1)
    ge = min(need, tcap)
    return ge, max(cap, ge), round(D, 1)


def _taker(ref: str, L, lip, d, prof, side: float, corr, named, reach: float,
           frame) -> str:
    """``"<lat>,<lon> <refs>"``: what takes the level ``ref``'s end at
    ``lip`` -- every other ``named`` ``(ref, polygon)`` within ``reach`` of
    its strip."""
    (lx, ly), (dx, dy) = lip, d
    run, nx, ny = prof[-1][0], -dy, dx
    R = Polygon([(lx + nx * side, ly + ny * side), (lx - nx * side, ly - ny * side),
                 (lx + dx * run - nx * side, ly + dy * run - ny * side),
                 (lx + dx * run + nx * side, ly + dy * run + ny * side)])
    S = valid_area(valid_area(R.intersection(corr)).difference(L))
    refs = sorted({str(r) for r, q in named
                   if str(r) != ref and q is not None and q.distance(S) <= reach})
    lat, lon = frame.transformers()[1](lx, ly)
    return f"{lat:.6f},{lon:.6f} {'+'.join(refs) or '?'}"


def _next_ref(out: dict, ref: str) -> str:
    """The next free run-out ref of the level ``ref``."""
    from .landing_runout import runout_ref
    k = sum(1 for r in out if r.startswith(runout_ref(ref)))
    return runout_ref(ref) if not k else f"{runout_ref(ref)}#{k}"


def _end(L, lip, d, pts, prof, ground, side: float, corr, taken, step: float,
         riser: float, grid: float, frame) -> "dict | None":
    """One END's run-out strip and its geometry fields, or ``None`` where
    the pads or the airside take it: off the ``lip`` along ``d`` as far as
    the profile ``prof`` runs, ``side`` beyond the outermost crossing
    ``pts`` either way, inside the corridors ``corr``, two risers off every
    pad but the level ``L`` (the strip never shares a vertex with, nor pairs
    against, a pad at another level)."""
    (lx, ly), (dx, dy) = lip, d
    run = prof[-1][0]
    nx, ny = -dy, dx
    ts = [(p.x - lx) * nx + (p.y - ly) * ny for p in pts]
    lo, hi = min(ts) - side, max(ts) + side
    ss = [min(run, k * step) for k in range(int(math.ceil(run / step)) + 1)]
    R = Polygon([(lx + dx * s + nx * lo, ly + dy * s + ny * lo) for s in ss]
                + [(lx + dx * s + nx * hi, ly + dy * s + ny * hi) for s in reversed(ss)])
    S = valid_area(valid_area(R.intersection(corr)).difference(L).difference(
        valid_area(taken.difference(L)).buffer(2.0 * riser, join_style=2)))
    got = [q for q in _parts(S) if q.area >= max(grid * grid, 1.0)
           and q.distance(L) <= max(grid, 0.5)]
    if not got:
        return None
    lat, lon = frame.transformers()[1](lx, ly)
    g0 = ground(0.0)
    return {"lip": (float(lx), float(ly)), "dir": (float(dx), float(dy)),
            "width_m": float(hi - lo), "dem0": round(g0, 4),
            "ground": [(float(s_), round(ground(s_) - g0, 4)) for s_, _z in prof[::2] + prof[-1:]],
            "run_m": round(run, 1), "polys": got,
            "axis": LineString([(lx, ly), (lx + dx * run, ly + dy * run)]),
            "at": (round(lat, 7), round(lon, 7))}


def road_routes(airport, law, levels, grid: float, with_ways: bool = False) -> list:
    """``[(route, half-width, junctions)]``: the ROUTES
    (``viaduct_road._route``: through the junctions, the least turn) of
    every at-grade mapped road way of a ribbon class
    (``road_yield.road_carriageways``) crossing a level's edge, with that
    crossing way's carriageway half-width (``airport/road_ways.
    ribbon_half_width_m``) and the stations along the route of its
    JUNCTIONS (a mapped node three or more road ways' segments meet at);
    ``with_ways``: ``[(route, half-width, the crossing ways whose route it
    is)]``."""
    from ..airport.road_ways import ribbon_half_width_m
    from ..classify.rules import load_rules
    from .structure_approach import is_bridge, is_tunnel
    from .viaduct_road import _graph, _key, _layer, _route
    orr = load_rules().osm_roads
    if not orr.enabled:
        return []
    ribbon = set(orr.ribbon_highways)
    tn = law.tables.structures.tunnel
    roads = [w for w in getattr(airport, "osm_ways", ()) or ()
             if len(w.points) >= 2 and (w.tags or {}).get("highway") and not is_bridge(w)
             and not is_tunnel(w, tn.admitted_values) and _layer(w.tags or {}) <= 0]
    edge = unary_union([L.boundary for L in levels]).buffer(max(grid, 0.5))
    nb = _graph(roads)
    out, seen = [], {}
    for w in roads:
        line = LineString(w.points)
        if (w.tags or {}).get("highway") not in ribbon or not line.intersects(edge):
            continue
        r = _route(w, nb, law)
        # one route is one PATH: two routes between the same two ends by
        # different ways are two (MEASURED KATL: -4174's 2061 m route was
        # dropped as -8145's 2996 m one, 457 m apart, and kept its 1.44 m step)
        ends = tuple(round(c, 1) for xy in (r.coords[0], r.coords[-1]) for c in xy)
        key = (ends, round(r.length))
        k = seen.get(key, seen.get((ends[2:] + ends[:2], key[1])))
        if k is not None:
            out[k][3].append(w)
            continue
        seen[key] = len(out)
        js = [r.project(Point(c)) for c in r.coords if len(nb.get(_key(c), ())) >= 3]
        out.append((r, ribbon_half_width_m(w.tags or {}, law), js, [w]))
    return [(r, h, tuple(ws) if with_ways else js) for r, h, js, ws in out]

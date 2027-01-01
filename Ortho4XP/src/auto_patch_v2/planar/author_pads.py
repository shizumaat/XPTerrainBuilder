"""WHERE OUR PAVEMENT MEETS THE AUTHOR'S GROUND (owner RULINGS 2026-12-21b,
2026-12-21d; goal card author-ground-only-20261221 rules 2 and 3).

A pack's file states the ground its author shaped, and it holds wherever a complex
of his has it (owner RULINGS 2026-12-25a; ``airport/authored_links``): everywhere
else the ground is ours.  THE AIRSIDE IS OURS on his ground too, but at his standing
objects and ``[building_pad] author_object_pad_m`` round them: aircraft pavement is
graded from the runways' own thresholds.  Where our aircraft pavement or a road comes to his edge, a
contact at his height joins them: a road's where his surface there is one
(``Ground.on_road``), else an ANCHOR of the airside solve; the edge of a pad of ours
under his models is none (its level is our reading, not his: MEASURED KDFW, two
such pads 0.76 m apart held the apron between them).  The shifts are chosen
on the anchors, and what no shift can reach moves the thresholds
(``constraints/authored_ground``).  The runway is ours inside his ground too.
Nothing here names an airport, a pack or a resource.
"""
from __future__ import annotations

import dataclasses as _dc
import itertools
import typing as _t
from types import SimpleNamespace

import numpy as np
import shapely
import shapely.affinity
from shapely.ops import substring, unary_union

from ..airport.authored_ground import road_onward
from ..airport.deck_signature import is_bridge_way
from ..airport.dem import on_survey
from ..airport.road_ways import low_roads, ribbon_half_width_m, road_ways
from ..airport.underside_grid import ON_LEVEL_M, sight_m
from ..airport.wall_sides import SideGround, sides_on_ground
from ..classify.rules import load_rules
from ..classify.sources import taxi_routes
from ..geom.authored_ground import NEAR_M, SQUARE, Shape, outward
from ..geom.carve_profile import merged
from ..geom.exact import hypot_array
from ..geom.parts import areal_part, hole_free_parts, line_parts, polygon_parts_with_area
from ..geom.rotated_rect import rectangle_axes
from ..geom.union_find import find_root
from ..geom.valid_area import valid_area
from ..law import Law
from ..law.tables import (family, groundside_ramp_max, is_rigid_role, role_cap, role_side,
                          storey_m)
from ..model.planar import ROAD_ROLES
from ..model.wall_reach import wall_reach_m
from .object_floor_cells import _lines, aircraft_pavement, lies_over
from .reach_after_pads import cut_off_at_decks

__all__ = ["at_objects", "at_steps"]

#: two lines this near are one line (the file's own rounding)
_SAME_M = 0.1
#: our pavement drawn on under the end of a bridge reaches no further than this (m)
_LAP_M = 15.0
#: the edge of a pad read on the grid of undersides is this near the wall it stands at (m)
_WALL_M = 1.5


def _on_one_level(plans: list, z: _t.Sequence[float], level: float) -> list[list[int]]:
    """The groups of ``plans``, by number, that lie one against the other within ``level``
    in height: one ground, in however many pieces our reading drew it."""
    parent, geoms = list(range(len(plans))), np.array(plans, object)
    for i, j in shapely.STRtree(geoms).query(geoms, "dwithin", distance=NEAR_M).T.tolist():
        if abs(z[i] - z[j]) <= level:
            parent[find_root(parent, i)] = find_root(parent, j)
    out: dict[int, list[int]] = {}
    for i in range(len(plans)):
        out.setdefault(find_root(parent, i), []).append(i)
    return list(out.values())


def _sides(g, level: float) -> list[SideGround]:
    """The ground of ``g`` as walls read it: his piece by piece, ours a level at a time
    (:func:`_on_one_level`).  Where two of our pads meet inside a wall, each alone is the
    ground of the side it is drawn on, and the wall seems to stand on level ground
    (MEASURED KPHX 33.436200,-112.000876: road level on both sides of nine walls,
    drawn 1.5 to 9 m on behind them, a pit along the apron)."""
    his, ours = ([s for s in g.ground() if (s.n in g.added) == own] for own in (False, True))
    plans, z = [s.polygon for s in ours], [float(np.mean(s.z)) for s in ours]

    def at(k: list[int]):
        tree = shapely.STRtree([plans[i] for i in k])
        return lambda xy: np.array([ours[k[i]].at(p[None])[0] for p, i in zip(
            np.atleast_2d(xy), tree.nearest(shapely.points(np.atleast_2d(xy))), strict=True)])
    return [SideGround("author", s.polygon, s.at) for s in his] + [
        SideGround("author", unary_union([plans[i] for i in k]), at(k), True)
        for k in _on_one_level(plans, z, level)]


def _at_walls(g, airport, cells, law: Law, level: float, notes: list[str]):
    """The stretches of ``g``'s walls that hold ground (``Ground.retaining``).
    Each is counted by its case, and the ones nothing beside them decides are
    listed by place."""
    own = unary_union([s.polygon for s in g.ground()])
    lane = float(law.tables.emit.road_profile.lane_width_m)
    rails = road_ways(airport.osm_ways, load_rules().osm_roads.railways)
    at = shapely.STRtree([p for w in g.stood for p in w.pieces])
    roads = [(ln, ln.buffer(half, cap_style="flat").difference(own)) for ln, half in (
        *low_roads(airport.osm_ways, law), *((ln, 0.5 * lane) for _w, ln in rails))
        if len(at.query(ln, predicate="dwithin", distance=max(
            wall_reach_m(w.height_m) for w in g.stood)))]
    ground = _sides(g, level) + [
        SideGround("airside", p) for p in aircraft_pavement(airport, cells, law, own)[0]] + [
        SideGround("road", p, line=ln) for ln, p in roads if p.area > 0.0]
    dem = (airport if g.stated else on_survey(airport)).dem
    walls, rows = sides_on_ground(g.stood, ground, dem, level, 0.5 * float(
        law.tables.structures.tunnel.object.wall_face_max_thickness_m),
        gap=float(law.tables.emit.identity.min_distinct_spacing_m))
    to_ll = airport.frame.transformers()[1]
    total: dict[str, float] = {}
    for case, m, xy, top, hi, lo in rows:
        total[case] = total.get(case, 0.0) + m
        if case in ("undecided", "crossed"):
            notes.append(f"authored_wall_{case}: {m:.1f} m at " + "{:.6f},{:.6f}".format(
                *to_ll(*xy)) + f", its top at {top:.2f}, the ground beside it at {hi:.2f} and "
                f"{lo:.2f}: no step there")
    notes.append("authored_walls: " + ", ".join(
        f"{case} {m:.0f} m" for case, m in sorted(total.items())))
    return walls


def _banks_flat(g, airport, law: Law, level: float, notes: list[str]):
    """``g`` with his banks up the foot of a wall of the complex flat: inside a
    complex the ground is at the lower level to the foot of each wall, and slopes only
    where a road of his does (owner RULINGS 2026-12-24b).  Such a bank starts on a
    level of the complex (``Ground.levels``), a wall that stands on that level runs along
    most of it, and no mapped road on the ground goes along it: only then is it a ramp."""
    low = [s for s in g.ground() if s.n in g.levels]
    walls = unary_union([p for w in g.stood for p in w.pieces])
    at, out = shapely.STRtree([s.polygon for s in low]), []
    ways = [ln for ln, _half in low_roads(airport.osm_ways, law)]
    roads = shapely.STRtree(ways)
    for s in g.shapes:
        on = [low[i] for i in at.query(s.polygon, predicate="dwithin", distance=NEAR_M)] \
            if s.cls == "bank" and s.z and s.n not in g.added else []
        z = [float(np.mean(q.z)) for q in on if abs(np.mean(q.z) - min(s.z)) <= level]
        if not z:
            out.append(s)
            continue
        axis, long, wide = rectangle_axes(s.polygon)
        beside = s.polygon.buffer(NEAR_M).intersection(walls)
        along = np.ptp(shapely.get_coordinates(beside) @ np.array(axis)) if beside.area else 0.0
        run = max((ways[i].intersection(s.polygon).length for i in roads.query(
            s.polygon, predicate="intersects")), default=0.0)
        if max(s.z) - z[0] <= level or 2.0 * along <= long or run > wide:
            out.append(s)
            continue
        out.append(_dc.replace(s, kind="pad", z=(z[0],) * len(s.pts), cls="level pad", grade=0.0))
        c = airport.frame.transformers()[1](*s.polygon.representative_point().coords[0])
        notes.append(f"authored_bank_flat: bank {s.n} at {c[0]:.6f},{c[1]:.6f}, "
                     f"{s.polygon.area:.0f} m2, up to {max(s.z) - z[0]:.2f} m up "
                     "the foot of a wall, is flat")
    return _dc.replace(g, shapes=tuple(out))


def _under(w, line):
    """The part of the wall ``w`` behind ``line``, a stretch of its lower face."""
    wide = 2.0 * w.poly.area / w.lower_face.length
    return line.buffer(wide, cap_style="flat").intersection(w.poly)


def _low_at(w, z: float) -> bool:
    """Whether the level ``z`` is nearer to that at the wall's foot than at its top."""
    return abs(z - np.mean([t[1] for t in w.top_profile])) >= abs(
        z - np.mean([t[1] for t in w.foot_profile]))


def _pads_ended(g, notes: list[str], level: float, thick: float):
    """``g`` with its pads of ours ended at the walls that hold ground: a pad
    stays on the side of a wall whose level is the nearer to its own, the lower
    one going on under the part of the wall it fronts to its upper face (the step is
    in the wall, never in front of it), one of ours under it where the ground in front
    is his.  What is left of a level of the complex (``Ground.levels``) behind the
    wall it ends at is the upper side's (:func:`_behind_walls`).  And at a road the
    pack draws lower than the pad (``Ground.limits``): the model stands over the road,
    not on the ground there
    (MEASURED KPHX 33.434818,-112.001239: 1.9-2.4 m of ground on the road under
    a pier).  The end of a bridge of its structure more than ``level`` over it holds
    ground too, ``thick`` wide, behind it and between it and the next: what stands
    there is a foot of the bridge, no floor (MEASURED KPHX 33.436260,-111.991679: a
    pad 1.5 m wide, 6 m down beside the road)."""
    limits, walls, buried = g.limits(), g.retaining, 0.0
    ends = {k: [e for e in g.bridge_ends if e.structure == k] for k in {
        e.structure for e in g.bridge_ends}}
    over = shapely.STRtree([q.polygon for q in limits])
    n, out, added = max((s.n for s in g.shapes), default=-1), [], set(g.added)
    roads, levels = set(g.roads), set(g.levels)
    for s in g.shapes:
        if s.n not in g.added or not s.z:
            out.append(s)
            continue
        z, here = np.mean(s.z), s.polygon.buffer(_SAME_M)
        off = [_lower_part(limits[i], z) for i in over.query(
            s.polygon, predicate="intersects").tolist() if min(limits[i].z2) < z]
        buried += unary_union(off).intersection(s.polygon).area
        low = [w for w in walls if _low_at(w, z)]
        off += [shapely.union(w.poly, w.lower) for w in walls if not _low_at(w, z)]
        # (a thin model on the face of a thicker wall: the wall behind it is no upper side)
        under = unary_union([_under(w, w.lower_face.intersection(here)) for w in low])
        off += [w.upper.difference(under) for w in low]
        over_it = [e for e in ends.get(s.structure, ()) if min(e.z) - z > level]
        off += [_below(e, *q) for e in over_it for q in ((thick,), (-_LAP_M, thick))]
        off.append(_between(over_it, thick))
        cut = under.union(s.polygon).difference(unary_union(off))
        if foot := [e.line for e in over_it if e.meets == "road"
                    and e.line.dwithin(s.polygon, thick)]:
            # (nor is a corner of it no wider than a wall, left beside the deck: MEASURED
            # KPHX 33.436262,-111.991570, 2.5 m2 of it a pit 6 m deep at the end)
            cut = unary_union([q for q in polygon_parts_with_area(cut) if
                               not q.buffer(-0.5 * thick).is_empty or
                               not any(q.dwithin(ln, thick) for ln in foot)])
        if cut.symmetric_difference(s.polygon).area < 1e-6:
            out.append(s)
            continue
        added.discard(s.n)
        for k, q in enumerate(hole_free_parts(cut, 1.0)):
            n += bool(k)
            xy = shapely.get_coordinates(q.exterior)[:-1]
            out.append(_dc.replace(s, n=n if k else s.n, pts=tuple(map(tuple, xy.tolist())),
                                   z=tuple(s.at(xy).tolist()), z2=tuple(
                                       s.at(xy, second=True).tolist()) if s.z2 else ()))
            added.add(out[-1].n)
            for same in (roads, levels):
                same.update({out[-1].n} if s.n in same else ())
    out = _behind_walls(out, levels & added, walls, level)
    for s, q, z in _under_his(out, added, walls, 0.5 * thick):
        n += 1
        out.append(Shape("pad", s.structure, n, q, z))
        added.add(n)
        roads.update({n} if g.on_road(s) else ())
    if buried:
        notes.append(f"authored_pad_over_road: {buried:.0f} m2 of our pads left to the lower "
                     f"road the pack draws under the model")
    return _dc.replace(g, shapes=tuple(out), added=frozenset(added), roads=frozenset(roads),
                       levels=frozenset(levels))


def _lower_part(deck: Shape, z: float):
    """The plan of ``deck`` where it is lower than ``z``: a viaduct comes down to the
    ground somewhere (MEASURED KPHX 33.436150,-111.986553: 745 m2 of the pad under a deck 1 m
    over it)."""
    return deck.polygon if max(deck.z2) < z else areal_part(deck.into_ground(
        SimpleNamespace(z_many=lambda x, _y: np.full(len(x), z)), 0.0))


def _under_his(shapes: list, added: _t.Collection[int], walls, step: float) -> list[tuple]:
    """``(his shape, a plan, its heights)`` of the parts of the walls that his own low
    ground fronts and nothing of ours (``added``) lies under, where the ``step`` up to
    the upper side has room there: at his height along the wall's foot."""
    taken, out = unary_union([s.polygon for s in shapes if s.n in added]), []
    for s in shapes:
        if not s.z or s.kind not in ("pad", "floor") or s.derived or s.n in added:
            continue
        here = s.polygon.buffer(_SAME_M)
        for w in walls:
            front = w.lower_face.intersection(here)
            if not front.length or not _low_at(w, float(np.mean(
                    s.at(shapely.get_coordinates(front))))):
                continue
            free = _under(w, front).difference(unary_union([taken, s.polygon]))
            for q in hole_free_parts(free, _SAME_M):
                if q.buffer(-0.5 * step).is_empty:
                    continue
                xy = shapely.get_coordinates(q.exterior)[:-1]
                foot = shapely.line_interpolate_point(
                    w.lower_face, shapely.line_locate_point(w.lower_face, shapely.points(xy)))
                out.append((s, tuple(map(tuple, xy.tolist())),
                            tuple(s.at(shapely.get_coordinates(foot)).tolist())))
                taken = taken.union(q)
    return out


def _behind_walls(shapes: list, low: _t.Collection[int], walls, level: float) -> list:
    """``shapes`` without the pieces of a level of the complex that are left behind the
    walls it ends at: pads of ours on it (``low``), one against the other, that come to the
    upper side of such a wall and to no lower side (MEASURED KPHX 33.436240,-111.997500: a
    garage's slab runs on 10 m under the road behind its wall, and what of it was
    left there drew the road between it and the apron 5.6 m down)."""
    k = [i for i, s in enumerate(shapes) if s.n in low]
    if not k or not walls:
        return shapes
    plans, z = [shapes[i].polygon for i in k], [float(np.mean(shapes[i].z)) for i in k]
    behind, before = set(), set()
    for side, of in ("upper", behind), ("lower", before):
        bands = [getattr(w, side) for w in walls]
        for i, j in shapely.STRtree(bands).query(plans, "dwithin", distance=NEAR_M).T.tolist():
            if _low_at(walls[j], z[i]):
                of.add(i)
    lost = {k[i] for q in _on_one_level(plans, z, level)
            if not behind.isdisjoint(q) and before.isdisjoint(q) for i in q}
    return [s for i, s in enumerate(shapes) if i not in lost]


def _road_walls(g, roads, lies, thick: float) -> tuple[np.ndarray, ...]:
    """The upright faces of his models (``Ground.walls``) along the edge of ``roads``, no
    further off it than a wall is ``thick``, a row a metre: ``(the place, half a metre
    along, the way from the road to it, its foot, its top)``, at the heights they will
    stand at (``lies``, :func:`lies_over`)."""
    tris, of = g.walls
    side = np.roll(tris[..., :2], -1, axis=1).astype(float) - tris[..., :2]
    k = np.arange(len(tris)), np.linalg.norm(side, axis=2).argmax(axis=1)
    a, d = tris[..., :2][k].astype(float), side[k]
    edge = roads.boundary
    shapely.prepare(edge)
    on = np.flatnonzero((np.hypot(*d.T) > thick) & shapely.dwithin(
        shapely.linestrings(np.stack([a, a + d], axis=1)), edge, thick))
    n = np.ceil(np.hypot(*d[on].T)).astype(int)
    r = np.repeat(np.arange(len(on)), n)
    along = (np.arange(len(r)) - np.repeat(np.cumsum(n) - n, n) + 0.5) / n[r]
    half = 0.5 * d[on][r] / n[r, None]
    at = a[on][r] + along[:, None] * d[on][r]
    road = shapely.get_coordinates(shapely.shortest_line(roads, shapely.points(at)))[::2]
    away = np.column_stack([-half[:, 1], half[:, 0]]) / np.hypot(*half.T)[:, None]
    away *= np.where(((at - road) * away).sum(axis=1) < 0.0, -1.0, 1.0)[:, None]
    z = tris[on][..., 2] + np.array([lies.get(int(q), 0.0) for q in of[on]])[:, None]
    near = np.hypot(*(at - road).T) < thick + _SAME_M
    return tuple(q[near] for q in (at, half, away, z.min(axis=1)[r], z.max(axis=1)[r]))


def _own_walls(g, level: float, storey: float):
    """``g`` of a pack that states no heights with the walls of a model's own that its
    ground a ``storey`` under its zero stands behind (``Ground.shut``): the simulator
    drops the model with its zero on our ground, so what of it lies under that is in the
    ground, and an upright face of it from there up to ``level`` over it or more holds
    the ground beside.  (Less deep is a loading dock: its yard comes down to it.)
    MEASURED KMSO 46.919811,-114.084779: a ramp and a yard between walls of the terminal's
    own model, the apron drawn down over the wall to them, 60 m of it."""
    zero = g.zeros()
    low = [s for s in g.ground() if s.n in g.added
           and min(s.z) < zero.get(s.structure, -np.inf) - storey]
    if g.stated or g.walls is None or not low:
        return g
    tris, of = g.walls
    side = np.roll(tris[..., :2], -1, axis=1).astype(float) - tris[..., :2]
    k = np.arange(len(tris)), np.linalg.norm(side, axis=2).argmax(axis=1)
    lines = shapely.linestrings(np.stack([tris[..., :2][k], tris[..., :2][k] + side[k]], axis=1))
    tree, shut = shapely.STRtree(lines), []
    for s in low:
        i = tree.query(s.polygon.boundary, "dwithin", distance=_WALL_M)
        i = i[of[i] == s.structure]
        z = s.at(shapely.get_coordinates(shapely.line_interpolate_point(
            lines[i], 0.5, normalized=True))) if len(i) else np.zeros(0)
        shut += lines[i[(tris[i, :, 2].min(1) <= z + level)
                        & (tris[i, :, 2].max(1) >= z + level)]].tolist()
    return _dc.replace(g, shut=unary_union([*([] if g.shut is None else [g.shut]), *shut])
                       ) if shut else g


def _to_walls(g, airport, roads, held, law: Law, level: float, notes: list[str]):
    """``g`` with his low ground run on, level across, to the wall that a road stands
    behind: the step from the one to the other is in the wall, and no bank of ours climbs
    to the road in front of it.  The wall is one of a larger model too
    (:func:`_road_walls`), ``[outline_groups] wall_min_len_m`` long or more, and covers
    the middle of the step.  The road is more than ``level`` over his ground somewhere along
    it, and there as far as it is over it at all (his shift is a guess yet).  Between his
    ground and the wall, no further apart than two pieces of one level
    (``underside_grid.sight_m``), lies nothing but open ground, wide enough for a bank
    (nearer, there is none).  From there on the wall is one a level of
    the complex ends at (``Ground.shut``).
    MEASURED KPHX 33.437308,-112.010893: his ramp, 12 m of bank, the terminal's wall, and
    the service road 1.5 m over them."""
    lies = lies_over(airport, g, law)
    low = [s for s in g.ground() if s.z]
    if g.walls is None or not low or roads.is_empty:
        return g
    ob, design = law.tables.structures.tunnel.object, law.tables.emit.design
    thick, slope = float(ob.wall_face_max_thickness_m), float(design.bank_min_width_m)
    least = float(law.tables.structures.outline_groups.wall_min_len_m)
    at, half, away, foot, top = _road_walls(g, roads, lies, thick)
    # (straight across from the wall: the first level there)
    plans = np.array([s.polygon for s in low])
    across = shapely.linestrings(np.stack([at, at + away * sight_m(law)], axis=1))
    i, j = shapely.STRtree(plans).query(across, predicate="intersects")
    far = shapely.distance(shapely.points(at[i]), shapely.intersection(across[i], plans[j]))
    by = np.lexsort((far, i))
    by = by[np.unique(i[by], return_index=True)[1]]
    i, j, far = i[by], j[by], far[by]
    end = at[i] + away[i] * far[:, None]
    # (the survey slopes across a wall: read it past the slope too)
    road = np.maximum(*(airport.dem.z_many(*(at[i] - away[i] * (thick + k)).T)
                        for k in (0.0, slope)))
    z = np.array([low[k].at(end[[n]])[0] + lies.get(low[k].structure, np.nan)
                  for n, k in enumerate(j)])
    mid = 0.5 * (road + z)
    ok = (far > slope) & (road > z) & (foot[i] <= mid) & (top[i] >= mid) \
        & np.array([low[k].n not in g.added for k in j], bool)
    ok[ok] = ~shapely.intersects(held, shapely.linestrings(
        np.stack([end - away[i] * _SAME_M, at[i]], axis=1)[ok]))
    plan, shut, new = unary_union([held, *plans]), [], []
    to_ll, last = airport.frame.transformers()[1], max(s.n for s in g.shapes)
    for k in np.unique(j[ok]):
        s, here = low[k], ok & (j == k)
        c, d, u, up = at[i][here], half[i][here], away[i][here], (road - z)[here]
        near, past = -u * (0.5 * thick), u * (far[here] + _SAME_M)[:, None]
        gap = unary_union(shapely.polygons(np.stack([
            c - d + near, c + d + near, c + d + past, c - d + past], axis=1)))
        line = unary_union(shapely.linestrings(np.stack([c - d, c + d], axis=1)))
        for p in hole_free_parts(gap.buffer(_SAME_M, join_style="mitre").difference(plan), 1.0):
            rise, wall = up[shapely.dwithin(p, shapely.points(c), _SAME_M)], line.intersection(p)
            if p.buffer(-0.5 * thick).is_empty or not p.dwithin(s.polygon, _SAME_M) \
                    or rise.max(initial=0.0) <= level or wall.length < least:
                continue
            xy = shapely.get_coordinates(p.exterior.segmentize(_LAP_M))[:-1]
            his = shapely.get_coordinates(shapely.shortest_line(s.polygon, shapely.points(xy)))[::2]
            new.append((s, Shape("pad", s.structure, last + 1 + len(new), tuple(
                map(tuple, xy.tolist())), tuple(s.at(his).tolist()),
                meets="wall")))
            # (and its edge along the road, which the wall's far face may stand off)
            shut += [wall, p.boundary.intersection(roads.buffer(0.5 * thick))]
            plan = plan.union(p)
            la, lo = to_ll(*wall.representative_point().coords[0])
            notes.append(f"authored_road_at_wall: {wall.length:.0f} m of road beside a wall "
                         f"at {la:.6f},{lo:.6f}, up to {rise.max():.2f} m over {s.kind} "
                         f"{s.n} of structure {s.structure}, which runs on to it over "
                         f"{p.area:.0f} m2")
    if not new:
        return g
    return _dc.replace(
        g, shapes=(*g.shapes, *(q for _s, q in new)),
        added=g.added | {q.n for _s, q in new}, roads=g.roads | {
            q.n for s, q in new if g.on_road(s)},
        shut=unary_union([*([] if g.shut is None else [g.shut]), *shut]))


def _street_margins(g, airport, law: Law, notes: list[str]):
    """The margin round the models on a level of his that a mapped road takes: it
    runs beside them, into none, a storey under that level.  To their outline
    the ground there is the road's (MEASURED KPHX 33.435025,-112.031408: a street
    1 m inside the margin of a station's slab, 6.4 m up with it)."""
    lies = lies_over(airport, g, law)
    his = [s for s in g.ground() if s.structure in lies and s.n not in g.added
           and not g.on_road(s)]
    tree, slabs = shapely.STRtree([s.polygon for s in his]), shapely.STRtree(list(g.outlines))
    out = []
    for ln, half in low_roads(airport.osm_ways, law):
        ribbon = ln.buffer(half, cap_style="flat")
        # (the models the strip meets, not each pad's whole: KDFW stood here for minutes)
        met = slabs.geometries[slabs.query(ribbon, predicate="intersects")]
        inside = met[shapely.intersects(met, ln)]
        for s in (his[int(i)] for i in tree.query(ribbon, predicate="intersects")):
            for q in () if shapely.intersects(inside, s.polygon).any() \
                    else polygon_parts_with_area(
                        ribbon.intersection(s.polygon).difference(unary_union(met))):
                xy = shapely.get_coordinates(q)
                up = float(np.median(
                    s.at(xy) + lies[s.structure] - airport.dem.z_many(*xy.T)))
                if up > storey_m(law):
                    out.append(q)
                    c = q.representative_point()
                    at = airport.frame.transformers()[1](c.x, c.y)
                    notes.append(f"authored_road_beside: {q.area:.0f} m2 of road beside the models "
                                 f"on {s.kind} {s.n} of structure {s.structure} at {at[0]:.6f},"
                                 f"{at[1]:.6f}, {up:.2f} m under it")
    return unary_union(out)


def at_steps(g, airport, law: Law, notes: list[str]):
    """``g``, its contacts and what moves as what settled, with the levels of our pads at
    the foot of a step of the ground named (``Ground.roads``): along their edge with
    aircraft pavement the survey is a storey over them and over where it lies along the
    rest of their edge, a storey more than an apron at its legal slope comes down.  A building
    between a low road and a high apron is a wall (owner RULINGS 2026-12-29a/30a (9)),
    whether or not a mapped road runs on its floor (MEASURED KLAX 33.942477,-118.409113:
    the apron came 5.1 m down to a terminal's road side over 180 m).  With no step across
    it a pier's pad is a floor under the apron alone, which comes down to it (KPHX pier
    B2; HECA 30.111262,31.404224, a concourse 400 m along a hillside; RJTT
    35.529694,139.809055, a few metres of a pad's edge over the water).  The survey alone
    decides, never ground we solved."""
    storey, step = storey_m(law), float(law.tables.structures.tunnel.object.wall_sample_m)
    slope = role_cap(law, "apron").longitudinal
    roads, lies, of, met = set(g.roads), None, {}, {}
    for s in g.ground():
        if s.n in g.added:
            of.setdefault(s.structure, []).append(s)
    for c in g.of("contact"):
        if c.meets in ("airside", "pad"):
            met.setdefault(c.structure, []).append(c.line)
    for k in of.keys() & met.keys():
        air = shapely.STRtree(met[k])
        for on in _on_one_level([s.polygon for s in of[k]],
                                [float(np.mean(s.z)) for s in of[k]], storey):
            level = [of[k][i] for i in on]
            if roads.issuperset(s.n for s in level):
                continue
            plan = unary_union([s.polygon.buffer(NEAR_M) for s in level])
            edge, rows = plan.boundary, []      # (x, y, survey, its height over them) along it
            shapely.prepare(edge)
            for s in level:
                xy = shapely.get_coordinates([p.interpolate(at) for p in _lines(s.polygon.boundary)
                                              for at in np.arange(0.5 * step, p.length, step)])
                xy = xy[shapely.dwithin(edge, shapely.points(xy), 2.0 * NEAR_M)]
                z = airport.dem.z_many(*xy.T)
                rows.append(np.c_[xy, z, z - s.at(xy)])
            rows = np.concatenate(rows)
            at_air = np.zeros(len(rows), bool)
            at_air[air.query(shapely.points(rows[:, :2]), "dwithin", distance=_SAME_M)[0]] = True
            front, rest = rows[at_air], rows[~at_air]
            if not (len(front) and len(rest)):
                continue
            high, low = float(np.median(front[:, 3])), float(np.median(rest[:, 3]))
            if high - low < storey:
                continue
            off = hypot_array(*(front[:, None, :2] - rest[None, :, :2]).transpose(2, 0, 1))
            drop = float(np.median((front[:, None, 2] - rest[None, :, 2] - slope * off).max(1)))
            if drop < storey:
                continue
            lies = lies_over(airport, g, law) if lies is None else lies    # (slow)
            up = high - lies.get(k, 0.0)
            if up >= storey:
                roads.update(s.n for s in level)
                c = airport.frame.transformers()[1](*plan.representative_point().coords[0])
                notes.append(f"authored_pad_at_step: {plan.area:.0f} m2 of our pads of structure "
                             f"{k} at {c[0]:.6f},{c[1]:.6f}, {up:.2f} m under the apron beside "
                             f"them, {drop:.2f} m more across them than its slope takes")
    return _dc.replace(g, roads=frozenset(roads))


def at_objects(airport, cells, law: Law, notes: list[str]):
    """``airport``'s authored ground with the runway of ``cells`` left to us
    (:attr:`Ground.ours`) and the aircraft pavement off his objects, and its
    contacts with our aircraft pavement and roads; a file that states no object
    outlines as it is."""
    g = airport.authored_ground
    if g.outlines is None:
        return g
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    if g.stood:
        g = _banks_flat(g, airport, law, level, notes)
        g = _dc.replace(g, retaining=_at_walls(g, airport, cells, law, level, notes))
    thick = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    polys = [(c.role, shapely.make_valid(shapely.Polygon(c.ring, c.holes))) for c in cells]
    # (the ends of a road's bridge no aircraft reaches: laid last, once all else is as it
    # is without them, so no height is read off them)
    drawn = unary_union([s.polygon for s in g.ground()])
    off, small = cut_off_at_decks(unary_union([
        p for r, p in polys if role_side(law, r) == "airside" and not is_rigid_role(law, r)
    ]).difference(drawn), [p for r, p in polys if r in ("runway", "runway_crossing")],
        airport, g.bridge_ends, law)
    ends, g = g.bridge_ends, _dc.replace(g, bridge_ends=tuple(
        e for e in g.bridge_ends if e not in small))
    g = _pads_ended(g, notes, level, thick)
    was = g.added
    roads = unary_union([p for r, p in polys if r in ROAD_ROLES])
    aircraft = unary_union([p for r, p in polys if r not in ROAD_ROLES])
    g = _landings(_abutments(g, airport, aircraft, roads, law, notes),
                  airport, aircraft, roads, law, notes)
    drive, g = family(law, "road_cross_section").roles, _own_walls(g, level, storey_m(law))
    g = _to_walls(g, airport, unary_union([p for r, p in polys if r in drive]),
                  unary_union([p for _r, p in polys]), law, level, notes)
    runway = unary_union([p for r, p in polys if r in ("runway", "runway_crossing")])
    # his ramps and roads run on over the apron: there the pavement is ours,
    # but at his standing objects (owner RULINGS 2026-12-21d) and in a cut of his,
    # which goes down through it (MEASURED KPHX 33.436280,-111.998000: the apron
    # drawn over a garage's ramp took its floor, 6 m of apron over it)
    plan = unary_union([s.polygon for s in g.ground() if s.n not in g.added])
    near = unary_union([*g.outlines, *(s.line for s in g.bridge_ends)]).buffer(
        float(law.tables.structures.building_pad.author_object_pad_m), quad_segs=4)
    # (a strip of the apron's drawing past his walls is his ground: MEASURED KPHX
    # 33.434829,-111.992797, a bank 1.9 m under the pavement laid over it)
    paved = unary_union(aircraft_pavement(
        airport, cells, law, plan.intersection(near), plan, thick)[0])
    # (a pad of ours under a model alone is the pavement's round it, never open
    # ground's: there the model follows its ground.  MEASURED KPHX 33.433672,-112.033161:
    # cars parked on a lot, the lot up to 1.4 m up under them; KMRY 36.591420,-121.856698:
    # the arrestor bed, pavement along 78 % of its edge; owner RULINGS 2026-12-24c)
    alone, beside = g.alone(), paved.buffer(_SAME_M)
    g = _dc.replace(g, shapes=tuple(
        s for s in g.shapes if s.n not in g.added or s.structure not in alone or 2.0
        * s.polygon.boundary.intersection(beside).length > s.polygon.length))
    # (so does a ramp of his between his models' walls that no aircraft crosses:
    # MEASURED KPHX 33.434554,-112.006729, a road of his down between two walls under
    # an apron's outline; owner RULINGS 2026-12-24b)
    marks = shapely.STRtree([*taxi_routes(airport).geoms, *(
        shapely.Point(q.xy) for q in airport.startups)])
    through = [s.polygon for s in g.ground() if s.cls == "cut" or s.n in g.added or (
        s.key in g.between and s.cls in ("ramp", "road strip")
        and not len(marks.query(s.polygon, predicate="intersects")))]
    g = _dc.replace(g, ours=unary_union([runway, paved.difference(unary_union([near, *through]))]))
    # (areas only: with none of his ground kept the union has no boundary at all)
    own = shapely.MultiPolygon(polygon_parts_with_area(
        unary_union([g.own(s) for s in g.ground()])))
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    # (off his standing objects the pavement is ours to its edge: his ramp
    # there takes its height, never the other way)
    # (nor is what lies under the end of a bridge: the taxiway is on the deck)
    under = [_below(e, _LAP_M, thick) for e in g.bridge_ends]
    # (a pad of ours under his models has its edge where our reading ends it, past
    # his objects: there it meets the pavement)
    # (an area only: MEASURED KPDX, GEOS refused the next overlay on what this left)
    open_ = valid_area(paved.difference(unary_union([own, runway, *under])))
    at = {"airside": open_.intersection(near), "pad": open_,
          "road": roads.difference(unary_union([own, paved]))}
    # a wall stands only where his ground does, and never across a road (one
    # beside it is no crossing); what runs along it meets nothing of his
    line = unary_union([s.line for s in g.of("wall")])
    across = [ln.buffer(h, cap_style="flat").intersection(p.buffer(2.0 * h))
              for w, ln in road_ways(airport.osm_ways)
              for h in [ribbon_half_width_m(w.tags, law)]
              for p in [ln.intersection(line)] if not p.is_empty]
    no_wall = unary_union([*across, g.ours]).buffer(_SAME_M)
    n = max((s.n for s in g.shapes), default=-1)
    walls = [_dc.replace(s, n=(n := n + 1), pts=tuple(map(tuple, xy.tolist())),
                         z=tuple(s.at(xy).tolist()), z2=tuple(s.at(xy, second=True).tolist()))
             for s in g.of("wall") for ln in line_parts(s.line.difference(no_wall))
             if ln.length > 2.0 * _SAME_M for xy in [shapely.get_coordinates(ln)]]
    g = _dc.replace(g, shapes=(*(s for s in g.shapes if s.kind != "wall"), *walls))
    along = unary_union([s.line for s in walls]).buffer(2.0 * _SAME_M)
    at = {k: q.difference(along) for k, q in at.items()}
    met: list[Shape] = []
    for meets, ground in at.items():
        edge = own.boundary.intersection(ground.buffer(_SAME_M))
        shapely.prepare(edge)
        beside = edge.buffer(_SAME_M)
        for s in g.ground():
            if meets != "road" and (meets == "pad") != (s.n in was) or \
                    not edge.intersects(s.polygon):
                continue
            for ln in line_parts(shapely.line_merge(unary_union(line_parts(
                    shapely.MultiPolygon(polygon_parts_with_area(g.own(s))).boundary
                    .intersection(beside))))):
                if ln.length > 2.0 * _SAME_M:
                    xy = shapely.get_coordinates(ln.segmentize(step))
                    n += 1
                    met.append(Shape("contact", s.structure, n, tuple(map(tuple, xy.tolist())),
                                     tuple(s.at(xy).tolist()),
                                     meets="road" if g.on_road(s, xy) else meets))
    far = {k: sum(s.line.length for s in met if s.meets == k) for k in at}
    notes.append(f"author_ground_at_objects: {own.area:.0f} m2 of his ground; "
                 f"{far['airside']:.0f} m of contact with aircraft pavement, "
                 f"{far['road']:.0f} m with roads")
    g = _dc.replace(g, shapes=(*g.shapes, *met))
    if small:
        # (on none of the ground laid by now; what of the page is left there is a line of
        # no width along the deck's end)
        was, g = g.added, _abutments(
            _dc.replace(g, bridge_ends=small, added=frozenset(), cut_off=off), airport,
            aircraft.difference(unary_union([off, drawn]).buffer(_SAME_M)), roads, law, notes)
        g = _dc.replace(g, bridge_ends=ends, added=was | g.added, ours=g.ours.difference(
            unary_union([s.polygon for s in g.ground() if s.n in g.added])))
        n = max(s.n for s in (*g.shapes, *ends))
    g = _landings_last(g, n)
    if (street := _street_margins(g, airport, law, notes)).is_empty:
        return g
    on = street.buffer(_SAME_M)
    return _dc.replace(g, ours=unary_union([g.ours, street]), shapes=tuple(
        s for s in g.shapes if s.kind != "contact" or s.meets != "road" or
        2.0 * s.line.intersection(on).length < s.line.length))


def _landings_last(g, n: int):
    """``g`` with its landings, below zero so far, numbered from ``n`` on: stage 1's map,
    cut without roads, has other landings, and what the full map found of a contact goes
    by its number (MEASURED KPHX: four corrections on another's contact, the aprons round
    them 0.1 to 0.24 m off)."""
    to = {k: n + i for i, k in enumerate(sorted(g.landings, reverse=True), 1)}
    return _dc.replace(
        g, shapes=tuple(_dc.replace(s, n=to[s.n]) if s.n in to else s for s in g.shapes),
        landings=frozenset(to.values()), added=frozenset(to.get(k, k) for k in g.added))


def _between(ends, off: float):
    """The gaps between bridges that end side by side, facing alike: along the
    line from one end to the next, and ``off`` past the corners, behind the line of
    either end alone (beside a deck the ground is at its feet)."""
    out = []
    for a, b in itertools.combinations(ends, 2):
        way = shapely.shortest_line(a.line, b.line)
        if way.length < 2.0 * _LAP_M and outward(a.pts, a.low) @ outward(b.pts, b.low) > SQUARE:
            behind = unary_union([_below(e, -_LAP_M, way.length + off) for e in (a, b)])
            out += [way.buffer(off, cap_style="square").intersection(behind),
                    way.buffer(_LAP_M, cap_style="flat").intersection(behind)]
    return unary_union(out)


def _below(end: Shape, width: float, beside: float = 0.0):
    """The plan ``width`` wide under the deck along the ``end`` of his bridge
    (negative: outside it), and ``beside`` past its corners."""
    far = 1.0 + 2.0 * beside / end.line.length
    return shapely.affinity.scale(end.line, far, far).buffer(
        width if end.low == "left" else -width, single_sided=True, join_style="mitre")


def _onward(e: Shape, to, aircraft, ground, law: Law) -> tuple:
    """``(plan, its height)`` of the ground from the end ``e`` of his deck along the road it
    ends on ``to`` his own (``airport/authored_ground.Onward``): the deck's whole width out
    to the road, and on as wide as his road is where it comes to it, off the ``aircraft``
    pavement by a wall's width for the bank between, and up to the other ``ground`` where
    no more than that is left; the deck's height as far as the bridge is mapped, then
    evenly to his."""
    line, end = to.line, np.array(to.line.coords[-1])
    ahead = np.subtract(line.coords[-1], line.coords[-2])
    ahead /= np.hypot(*ahead)
    left, thick = np.array([-ahead[1], ahead[0]]), float(
        law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    across = shapely.LineString([end + ahead + k * _LAP_M * left for k in (-1.0, 1.0)])
    side = [float(q) for q in (shapely.get_coordinates(
        across.intersection(to.of.polygon)) - end) @ left] or [0.0]
    road = substring(line, to.tip, line.length)
    beside = unary_union([road.buffer(w, single_sided=True, join_style="mitre")
                          for w in (max(side), min(side)) if abs(w) > _SAME_M])
    out = e.line.distance(shapely.Point(road.coords[0])) + max(map(abs, side))
    plan = unary_union([_below(e, -out), beside])
    near = ground.intersection(plan.buffer(2.0 * thick)).difference(plan)
    both = unary_union([plan, near]).buffer(0.5 * thick, join_style="mitre").buffer(
        -0.5 * thick, join_style="mitre")
    plan = unary_union([plan, both.difference(near)]).difference(unary_union([
        aircraft.buffer(thick), _below(e, _LAP_M, thick)]))
    top = float(np.median(e.z))

    def height(xy: np.ndarray) -> np.ndarray:
        on = (shapely.line_locate_point(line, shapely.points(xy)) - to.tip) / road.length
        return top + (to.z - top) * np.clip(on, 0.0, 1.0)
    return plan, height


def _abutments(g, airport, aircraft, roads, law: Law, notes: list[str]):
    """``g`` with the ground his bridges end on (:attr:`Ground.bridge_ends`;
    contract C4): along each end a face at the deck's height that falls away
    under the deck, so our pavement meets the deck there as it meets any ground
    of his: the ``aircraft`` pavement, or the ``roads`` where a road alone runs over.
    It takes what of the aircraft's runs on under the deck over no pad of ours (the face at
    the end keeps that one's level behind it; never beside the deck: MEASURED CYYZ
    43.669867,-79.626012, a taxiway drawn 1 to 3 m wider than its bridge, and a strip of it
    5.7 m up across both roads at each opening), of a road nothing, as that is the way the
    bridge passes over (MEASURED KDFW 32.883217,-97.015894: the street under it stood
    5.4 m up), and outside it a gap to the pavement no wider than the object pad.  His own
    ground there stays (its height against the deck's is noted).  Where the road goes on to
    his ground at the deck's height, the ground between is laid with it (:func:`_onward`)."""
    onward = road_onward(g, airport.osm_ways, airport.dem, law)
    deep = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    fall = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    reach = float(law.tables.structures.building_pad.author_object_pad_m)
    # (where no aircraft is near, as far as the ground at a bridge's end is made ours)
    landing = reach if g.cut_off is not None else float(
        law.tables.structures.deck_gen.end_landing_m)
    kinds = {"road": areal_part(roads), "": areal_part(aircraft)}
    his = unary_union([s.polygon for s in g.ground() if s.n not in g.added])
    ours = unary_union([s.polygon for s in g.ground() if s.n in g.added])
    n, new, flat = max([s.n for s in (*g.shapes, *g.bridge_ends)], default=-1), [], set()
    for e in g.bridge_ends:
        face, out, paving = _below(e, deep), _below(e, -reach), kinds[e.meets]
        under, decks = _below(e, _LAP_M), [d.ring for d in g.decks if e.n in d.ends]
        if decks:
            under = under.intersection(unary_union(shapely.polygons(
                [shapely.linearrings(q) for q in decks])))
        over = areal_part(None if e.meets == "road" else paving).intersection(
            under).difference(ours)
        inside = unary_union([face, *(
            q for q in polygon_parts_with_area(over) if q.dwithin(face, _SAME_M))])
        gap = unary_union([face, paving.intersection(e.line.buffer(2.0 * reach))])
        gap = gap.buffer(0.5 * reach, join_style="mitre").buffer(-0.5 * reach, join_style="mitre")
        gap = areal_part(gap.intersection(out)).difference(paving)
        if e.meets == "road":
            # (its landing: the road comes to the deck's height, the aircraft pavement,
            # which it keeps off, never: airside is solved first)
            gap = areal_part(unary_union([gap, _below(e, -landing).difference(paving)]).difference(
                kinds[""].buffer(NEAR_M)))
        to = onward(e.low, e.pts, e.z) if e.meets == "road" else None
        height = e.at
        if to is not None:
            gap, height = _onward(e, to, aircraft, unary_union([his, ours]), law)
        for plan, drop, level in ((inside, fall, e.at), (gap, 0.0, height)):
            plan = areal_part(plan)
            plain = plan.buffer(-_SAME_M, join_style="mitre").buffer(_SAME_M, join_style="mitre")
            for q in polygon_parts_with_area(areal_part(plain.intersection(plan)).difference(his)):
                if not q.dwithin(e.line, _SAME_M):
                    continue
                xy = shapely.get_coordinates(q.exterior)[:-1]
                far = shapely.distance(shapely.points(xy), e.line)
                lands = e.meets == "road" and not drop
                n += not lands
                new.append(Shape("floor", e.structure,
                                 -1 - len(g.landings) - len(flat) if lands else n,
                                 tuple(map(tuple, xy.tolist())), tuple((
                                     level(xy) - drop * np.minimum(far / deep, 1.0)
                                 ).round(3).tolist())))
                if lands:
                    flat.add(new[-1].n)
        on = shapely.get_coordinates(e.line)
        for s in g.ground():
            at = on[shapely.dwithin(s.polygon, shapely.points(on), _SAME_M)]
            if s.n not in g.added and len(at):
                notes.append(f"author_bridge_end: his ground {s.kind} {s.n} stands "
                             f"{np.median(s.at(at) - e.at(at)):+.2f} m from the deck there")
    if new:
        notes.append(f"author_bridge_end: {len(g.bridge_ends)} end(s) of his bridges, "
                     f"{sum(s.polygon.area for s in new):.0f} m2 of ground under them")
    return _dc.replace(g, shapes=(*new, *g.shapes), added=g.added | {s.n for s in new},
                       landings=g.landings | flat)


def _landings(g, airport, aircraft, roads, law: Law, notes: list[str]):
    """``g`` with the ground past the ends of the mapped bridges that land on level
    ground of his (docs/SEATING-CONTRACT.md C4; owner RULINGS 2026-12-23a, "no step in
    a road"): between it and his next ground at that level the way a deck carries has no
    room to leave the level and come back (:func:`~..geom.carve_profile.merged` at
    ``groundside_ramp_max``), so the ground between them is at that level, as wide as
    they are (MEASURED KPHX 33.434520,-111.987733: a hump 0.9 m over his pads on the
    survey between them); and past the foot of a ramp of theirs the way runs on at the
    foot's height to where a road of ours is laid (33.434131,-111.987635: 15 m of it
    were not).  Never his own ground, nor the ``aircraft`` pavement."""
    his = [s for s in g.ground() if s.z and s.n not in g.added]
    level = [s for s in his if max(s.z) - min(s.z) <= ON_LEVEL_M]
    ends = shapely.points([w.points[k] for w in airport.osm_ways for k in (0, -1)
                           if len(w.points) > 1 and (w.tags or {}).get("highway")
                           and is_bridge_way(w.tags)] or np.empty((0, 2)))
    if not level or not len(ends):
        return g
    on = shapely.STRtree([s.polygon for s in level])
    held = {level[int(i)].n: level[int(i)] for i in on.query(
        ends, predicate="dwithin", distance=NEAR_M)[1]}
    ways = [(ln, ribbon_half_width_m(w.tags, law)) for w, ln in road_ways(airport.osm_ways)]
    cap, clear = groundside_ramp_max(law), aircraft.buffer(NEAR_M)
    new: list[Shape] = []

    def add(plan, of: Shape, z: float) -> None:
        plan = areal_part(plan).difference(unary_union([clear, *(s.polygon for s in new)]))
        for q in hole_free_parts(areal_part(plan), 1.0):
            xy = shapely.get_coordinates(q.exterior)[:-1]
            new.append(Shape("floor", of.structure, -1 - len(g.landings) - len(new),
                             tuple(map(tuple, xy.tolist())), (round(z, 3),) * len(xy)))
            at = airport.frame.transformers()[1](*q.representative_point().coords[0])
            notes.append(f"author_landing: {q.area:.0f} m2 at {at[0]:.6f},{at[1]:.6f} on the "
                         f"level of {of.kind} {of.n} of structure {of.structure}")
    own, lies = unary_union([s.polygon for s in his]), lies_over(airport, g, law)
    # (the stretches off his ground that meet are one: a mapped way ends at every junction)
    lines = unary_union([ln.difference(own) for ln, _half in ways])
    todo = [(net, [level[int(i)] for i in on.query(net, predicate="intersects")],
             shapely.get_coordinates(net.exterior))
            for net in polygon_parts_with_area(lines.buffer(_SAME_M))]
    lines = line_parts(shapely.line_merge(lines))
    while True:
        first = next((t for t in todo if any(s.n in held for s in t[1])), None)
        if first is None:
            break
        todo.remove(first)
        net, met, xy = first
        of = next(s for s in met if s.n in held)
        z, gap = float(np.mean(of.z)), float(np.ptp(xy, axis=0).max())
        off = airport.dem.z_many(*xy.T) - z - lies.get(of.structure, 0.0)
        out = shapely.points([p for q in lines if q.intersects(net)
                              for p in (q.coords[0], q.coords[-1])])
        out = out[(shapely.dwithin(out[:, None], out[None], _SAME_M).sum(axis=1) == 1)]
        met = [s for s in met if abs(float(np.mean(s.z)) - z) <= ON_LEVEL_M]
        both = unary_union([s.polygon for s in met])
        if not shapely.dwithin(out, both, _SAME_M).all() or \
                not merged(gap, 0.0, 0.0, float(np.abs(off).max()), cap):
            continue
        far = 0.5 * gap + _SAME_M
        wide = both.buffer(far).buffer(-far).difference(own)
        add(unary_union([q for q in polygon_parts_with_area(wide) if q.intersects(net)]), of, z)
        held |= {s.n: s for s in met}
    base = unary_union([s.polygon for s in held.values()])
    laid, most = unary_union([own, roads]), float(load_rules().osm_roads.road_gap_bridge_m)
    for s in his:
        if s.n in held or not s.polygon.dwithin(base, NEAR_M):
            continue
        for ln, half in ways:
            for q in line_parts(ln.difference(laid)) if ln.intersects(s.polygon) else ():
                a, b = shapely.points([q.coords[0], q.coords[-1]])
                if not a.dwithin(s.polygon, _SAME_M):
                    a, b = b, a
                if a.dwithin(s.polygon, _SAME_M) and b.dwithin(roads, NEAR_M) \
                        and q.length < most:
                    add(q.buffer(half, cap_style="flat").difference(laid), s,
                        float(s.at([a.coords[0]])[0]))
    return _dc.replace(g, shapes=(*new, *g.shapes), added=g.added | {s.n for s in new},
                       landings=g.landings | {s.n for s in new})

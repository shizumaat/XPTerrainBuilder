"""THE PLATE OF A SEATED GROUP ON A FLATTEN PACK -- ITS DERIVATION, NOTHING
ELSE (owner RULINGS 2026-12-11a (2)/(6)/(7); HECA, the original TaiModels
pack).

THE CLUE.  The pack's apt.dat AS SHIPPED carries ``1302 flatten 1``
(``SceneryPack.flatten_declared``, read through ``apt_flatten.read_path``:
we strip the row from every pack we write, 11-06, and still read the
author's).  It says every object stands on one level with no tunnels.
Without it nothing here runs: :func:`seat_plates` returns no plate.

THE PLATE of a seated group (``constraints/group_seat.seat_groups``; an
``isolated`` body on the airside takes none) is its whole area: the plan of
its grounded parts and its pads, closed across ``[plate] close_m``, its
holes filled, grown by ``[plate] margin_m`` (``geom/part_plan``) -- less
every face that is not one of ``[plate] roles`` or a pad (airside is never
part of a plate) and the ground another level grades (a held block's
collar, a bank, a deck's ground).  Its level is the group's ground floor ``z0 + y``, ``y``
the ``y_k`` with the most pad area (its root's ``y``, else 0).

ONE LEVEL.  Under the clue each group stands on one level.  Plates that
overlap AT ONE LEVEL -- their seats inside the plate's own ground band,
``visual_m / 2`` (P1, ``constraints/agp_plate``) -- are ONE plate (their
union) at the level of its SENIOR group -- the first by seat (``airside``,
``held``, ``groundside``, ``ground``), then the larger area -- so the ground
and the roads between two groups stay at it (14:56Z, "would be on one pad
so the road stayed at the lower level"; same-level groups share one pad).
Plates at different levels stay apart: the junior yields the ground they
share to the senior, and the road ramp grades the roads between.

THE RECORD is the #2090 plate (``model/agp_group.AgpPlate``, one per polygon
part) in an ``AgpGroup`` holder whose id is ``seat:g<senior gid>``
(``SEAT_GROUP_PREFIX``); the map carries the holders
(``PlanarMap.seat_plates``).  Everything after is the one AGP plate path:
P1 / P2 / P3 rows (``constraints/agp_plate``), the road seeds and their ramp
from the plate's edge to the road's floor (``model/agp_plate.
plate_road_levels`` -> ``airport/deck_ends.deck_end_seeds`` -> ``airport/
road_ramp``), and the shift between the stages (``constraints/agp_level.
shift_rows``).

PREDICTED, THEN MOVED.  The plates are laid before the solve, where the
road ramp is derived, so their seat is read on :func:`_predicted_levels` --
stage 1's vertices at the airside targets the pipeline published -- by the
one seat (``seat_groups``).  Between the stages the group's seat on stage
1's levels moves every row its plate minted by :func:`plate_deltas`.

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import typing as _t

import numpy as np
import shapely
from shapely.geometry import Polygon

from ..geom.part_plan import closed_plan, part_footprint
from ..geom.union_find import find_root
from ..law import Law
from ..model.agp_group import SEAT_GROUP_PREFIX, AgpGroup, AgpPlate

__all__ = ["flatten_clue", "seat_plates", "plate_deltas"]

#: the seats that take a plate, senior first (module doc, ONE LEVEL)
_PLATED = ("airside", "held", "groundside", "ground")


def flatten_clue(airport: _t.Any) -> bool:
    """Does the airport's pack ship ``1302 flatten 1`` (module doc)?"""
    return bool(getattr(getattr(airport, "pack", None), "flatten_declared", False))


def _predicted_levels(planar: _t.Any, law: Law) -> dict[int, float]:
    """``{vertex: level}`` over the vertices stage 1 levels (its roles'
    faces and the held datum columns): the highest airside target the
    pipeline published there (``apron_trend_z`` / ``taxi_trend_z`` /
    ``preferred_z``), else the DEM."""
    from ..law.tables import airside_stage_roles
    from ..model.planar import face_vertex_set
    from ..model.platform import datum_vertices
    air = airside_stage_roles(law)
    vs: set[int] = set()
    for f in planar.faces.values():
        if f.role in air:
            vs |= face_vertex_set(planar, f)
    vs |= {int(v) for v in datum_vertices(planar, law).values()}
    chans = [getattr(planar, k, None) or {} for k in ("apron_trend_z", "taxi_trend_z",
                                                     "preferred_z")]
    out: dict[int, float] = {}
    for v in vs:
        zs = [float(c[v]) for c in chans if c.get(v) is not None]
        dz = planar.vertices[v].dem_z
        if zs:
            out[v] = max(zs)
        elif dz is not None:
            out[v] = float(dz)
    return out


def _poly(planar: _t.Any, fid: int) -> Polygon:
    f = planar.faces[fid]
    xy = lambda c: [planar.vertices[v].xy for v in planar.ring_vertices(c)]  # noqa: E731
    g = Polygon(xy(f.ring), [xy(h) for h in f.holes])
    return g if g.is_valid else g.buffer(0.0)


def _ground_y(seat: _t.Any, rec: _t.Any, planar: _t.Any) -> float:
    """The group's ground-floor level over its zero: the ``y_k`` with the
    most pad area, else its root level's ``y``, else 0."""
    area: dict[float, float] = {}
    for fid, _ref, yk in getattr(seat, "faces", ()) or ():
        if fid in planar.faces:
            k = round(float(yk), 3)
            area[k] = area.get(k, 0.0) + float(_poly(planar, fid).area)
    if area:
        return max(area.items(), key=lambda kv: (kv[1], -kv[0]))[0]
    root = next((lv for lv in getattr(rec, "levels", ()) or () if lv.kind == "root"), None)
    return float(root.y) if root is not None else 0.0


def _footprint(seat: _t.Any, rec: _t.Any, by_pid: _t.Mapping[int, _t.Any],
               planar: _t.Any, to_xy: _t.Callable) -> _t.Any:
    """The group's own plan: its grounded parts' footprints and its pads."""
    adapted = set(getattr(rec, "adapted_pids", ()) or ())
    pids = getattr(rec, "pids", None) or getattr(seat, "pids", ()) or ()
    gs = [g for q in pids if q not in adapted and q in by_pid
          and getattr(by_pid[q], "feet", ()) and not getattr(by_pid[q], "scatter", False)
          and (g := part_footprint(by_pid[q], to_xy)) is not None]
    gs += [_poly(planar, fid) for fid, _r, _y in getattr(seat, "faces", ()) or ()
           if fid in planar.faces]
    gs = [g for g in gs if not g.is_empty]
    return shapely.union_all(gs) if gs else Polygon()


def _generated(ref: object) -> bool:
    """Ground another level grades: a held block's collar, strip or sheet,
    a fill bank, a deck stack's or an AGP plate's ground, a portal foot, a
    pit bank or a landing's run-out."""
    from ..model import planar as P
    r = str(ref)
    return r.endswith((P.COLLAR_SUFFIX, P.STRIP_SUFFIX, P.SHEET_SUFFIX)) or r.startswith((
        P.FILL_BANK_PREFIX, P.STACK_GROUND_PREFIX, P.AGP_GROUND_PREFIX, P.PORTAL_FOOT_PREFIX,
        P.PIT_BANK_PREFIX, "runout:"))


def _off_plate(planar: _t.Any, law: Law, areas: _t.Sequence[_t.Any]) -> _t.Any:
    """The union of every face meeting ``areas`` that no plate may carry:
    not one of ``[plate] roles`` and no pad, or ground another level grades
    (:func:`_generated`) (module doc)."""
    from ..law.tables import flat_pack, is_rigid_role
    roles = frozenset(flat_pack(law).plate.roles)
    fids = [f for f, x in planar.faces.items()
            if (x.role not in roles and not is_rigid_role(law, x.role)) or _generated(x.ref)]
    if not fids or not areas:
        return Polygon()
    polys = [_poly(planar, f) for f in fids]
    tree = shapely.STRtree(polys)
    hit = {int(k) for a in areas for k in tree.query(a, predicate="intersects")}
    return shapely.union_all([polys[k] for k in sorted(hit)]) if hit else Polygon()


def _components(areas: _t.Sequence[_t.Any], levels: _t.Sequence[float] | None = None,
                tol: float = float("inf")) -> list[list[int]]:
    """The indices of ``areas`` grouped by overlap at one level -- their
    ``levels`` within ``tol`` (module doc, ONE LEVEL), each in input order."""
    parent = list(range(len(areas)))
    tree = shapely.STRtree(list(areas))
    for i, a in enumerate(areas):
        for j in tree.query(a, predicate="intersects"):
            if levels is not None and abs(levels[i] - levels[int(j)]) > tol:
                continue
            ri, rj = find_root(parent, i), find_root(parent, int(j))
            if ri != rj:
                parent[max(ri, rj)] = min(ri, rj)
    comps: dict[int, list[int]] = {}
    for i in range(len(areas)):
        comps.setdefault(find_root(parent, i), []).append(i)
    return list(comps.values())


def _dem_off(dem: tuple, poly: _t.Any, level: float) -> float:
    """The median ``|level - DEM|`` over the map's vertices on ``poly``
    (``dem``: their ``(xy, DEM)`` arrays)."""
    xy, dz = dem
    on = shapely.contains_xy(poly, xy[:, 0], xy[:, 1]) if len(dz) else np.zeros(0, bool)
    return round(float(np.median(np.abs(level - dz[on]))), 3) if on.any() else 0.0


def seat_plates(planar: _t.Any, law: Law, airport: _t.Any) -> tuple[AgpGroup, ...]:
    """Every plate holder (module doc), senior first; ``()`` without the
    clue.  ``airport``'s group records read through this map
    (``airport/group_record.with_planar``)."""
    if not flatten_clue(airport):
        return ()
    from ..law.tables import flat_pack
    from .group_seat import seat_groups
    cfg = flat_pack(law).plate
    recs = {int(r.gid): r for r in getattr(airport, "group_records", None) or ()}
    part = getattr(airport, "partition", None)
    by_pid = ({p.pid: p for u in part.units for m in u.members for p in m.parts}
              if part is not None else {})
    to_xy = airport.frame.entry()
    seated = []
    for s in seat_groups(planar, law, airport, _predicted_levels(planar, law)):
        if s.source not in _PLATED:
            continue
        rec = recs.get(int(s.gid))
        area = closed_plan(_footprint(s, rec, by_pid, planar, to_xy),
                           float(cfg.close_m), float(cfg.margin_m))
        if not area.is_empty:
            seated.append((s, _ground_y(s, rec, planar), area))
    if not seated:
        return ()
    off = _off_plate(planar, law, [a for _s, _y, a in seated])
    vz = [(vx.xy, vx.dem_z) for vx in planar.vertices.values() if vx.dem_z is not None]
    dem = (np.asarray([p for p, _z in vz], float).reshape(-1, 2),
           np.asarray([z for _p, z in vz], float))
    out = []
    rank = lambda t: (_PLATED.index(t[0].source), -t[2].area, t[0].gid)  # noqa: E731
    comps = _components([a for _s, _y, a in seated],
                        [float(s.z0) + float(y) for s, y, _a in seated],
                        0.5 * float(law.tables.emit.cockpit.visual_m))
    taken = off
    for comp in sorted(comps, key=lambda c: min(rank(seated[i]) for i in c)):
        s, y, _a = min((seated[i] for i in comp), key=rank)
        poly = shapely.union_all([seated[i][2] for i in comp]).difference(taken)
        taken = shapely.union(taken, poly)
        hid, level = f"{SEAT_GROUP_PREFIX}{s.gid}", float(s.z0) + float(y)
        why = f"seat {s.source}; groups " + " ".join(f"g{seated[i][0].gid}" for i in comp)
        plates = tuple(
            AgpPlate(hid, f"g{s.gid}", k, tuple(p.exterior.coords), tuple(
                tuple(h.coords) for h in p.interiors), round(float(y), 3), round(level, 3),
                round(float(p.area), 1), _dem_off(dem, p, level), True, why)
            for k, p in enumerate(q for q in getattr(poly, "geoms", [poly])
                                  if isinstance(q, Polygon) and not q.is_empty))
        if plates:
            out.append((_PLATED.index(s.source), -sum(p.area_m2 for p in plates),
                        AgpGroup(hid, (), (), f"g{s.gid}", None, why, plates=plates)))
    return tuple(h for *_k, h in sorted(out, key=lambda t: (t[0], t[1], t[2].id)))


def plate_deltas(planar: _t.Any, seats: _t.Sequence[_t.Any]) -> dict[str, float]:
    """``{holder id: (z0 + y) - level}`` (module doc, PREDICTED, THEN
    MOVED): each plate's senior group's seat on stage 1's levels against
    the level it was laid at; a holder whose group took no seat is left
    out (its plate stays where it was laid)."""
    by = {int(s.gid): s for s in seats}
    out: dict[str, float] = {}
    for h in getattr(planar, "seat_plates", ()) or ():
        s = by.get(int(str(h.id)[len(SEAT_GROUP_PREFIX):]))
        if s is None or not h.plates or s.z0 != s.z0:
            continue
        p = h.plates[0]
        out[str(h.id)] = round(float(s.z0) + float(p.y) - float(p.level), 4)
    return out

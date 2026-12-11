"""THE GROUP PLATE: ON A FLATTEN PACK EVERY OBJECT GROUP STANDS ON ONE LARGE
FLAT PAD, LAID BEFORE THE GROUNDSIDE IS GRADED (owner RULINGS 2026-12-11a;
HECA, the original TaiModels pack).

THE CLUE.  The pack's apt.dat AS SHIPPED carries ``1302 flatten 1``
(``SceneryPack.flatten_declared``, read through ``apt_flatten.read_path``:
we strip the row from every pack we write, 11-06, and still read the
author's).  It says the author saw every object on flat ground: one level,
no tunnels.  Without it nothing here runs -- :func:`plate_pins` returns
nothing and no plate exists.

THE PLATE of a seated group (``constraints/group_seat``'s ``GroupSeat``; an
``isolated`` body on the airside takes none) is the group's own footprint --
the plan of its grounded parts (``airport/unit_storey.part_footprint``) and
its pinned pads -- closed across ``[plate] close_m``, its holes filled, and
grown by ``[plate] margin_m``.  Its LEVEL is the group's ground floor: the
``y_k`` with the most pinned pad area (its root's ``y``, else 0, without
one).

THE PINS.  Every vertex inside a plate whose faces are ALL of the plate
roles (``[plate] roles``: open ground and groundside pavement -- never an
airside face, a pad, a strip, a clearance or a structure) and that no
earlier pin holds (a stage-1 constant, an airside vertex, a pad's own pin,
a graded level's) joins the group's pad set at the plate level, so
``group_seat.pin_pads`` treats it as one of the group's pads: PINNED at
``z0 + y`` for a group the airside or a held datum seats, TIED to the
group's datum (one rigid body whose level stage 2 solves) for a FREE group.
A vertex two plates ask different levels of is a RISER: no plate takes it
(counted).

THE LAST STAGES read the plates too (:func:`plate_levels`): a gap piece's
follower inside a plate is a constant at the plate's SOLVED level, and the
groundside network pins a route node there (``airport/ground_network``).

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import typing as _t

import numpy as np
import shapely
from shapely.geometry import Polygon

from ..law import Law

__all__ = ["REPORT_KEY", "flatten_clue", "plate_areas", "plate_pins", "plate_levels",
           "plate_constants"]

#: the key of the plates in the group-seat report
REPORT_KEY = "plates"
#: the seats that take a plate (an ``isolated`` body on the airside does not)
_PLATED = frozenset({"airside", "held", "groundside", "ground"})
#: two plate levels further apart than this make a riser vertex (m;
#: ``group_seat.SAME_M``)
_SAME_M = 0.01
#: the generated ground of a held block (its collars, sheets and strips
#: grade to its landings, 10-03e): never on a plate
_BANK_MARKS = ("#collar", "#sheet", "#strip")


def flatten_clue(airport: _t.Any) -> bool:
    """Does the airport's pack ship ``1302 flatten 1`` (module doc)?"""
    return bool(getattr(getattr(airport, "pack", None), "flatten_declared", False))


def _ground_y(seat: _t.Any, rec: _t.Any, planar: _t.Any) -> float:
    """The group's ground-floor level over its zero: the ``y_k`` with the
    most pinned pad area, else its root level's ``y``, else 0."""
    from ..planar.index import face_polygon
    area: dict[float, float] = {}
    for fid, _ref, yk in getattr(seat, "faces", ()) or ():
        if fid in planar.faces:
            k = round(float(yk), 3)
            area[k] = area.get(k, 0.0) + float(face_polygon(planar, fid).area)
    if area:
        return max(area.items(), key=lambda kv: (kv[1], -kv[0]))[0]
    root = next((lv for lv in getattr(rec, "levels", ()) or () if lv.kind == "root"), None)
    return float(root.y) if root is not None else 0.0


def _footprint(seat: _t.Any, rec: _t.Any, by_pid: _t.Mapping[int, _t.Any],
               planar: _t.Any, to_xy: _t.Callable) -> _t.Any:
    """The group's own plan: its grounded parts' footprints and its pads."""
    from ..airport.unit_storey import part_footprint
    from ..planar.index import face_polygon
    adapted = set(getattr(rec, "adapted_pids", ()) or ())
    pids = getattr(rec, "pids", None) or getattr(seat, "pids", ()) or ()
    gs = [g for q in pids if q not in adapted and q in by_pid
          and getattr(by_pid[q], "feet", ()) and not getattr(by_pid[q], "scatter", False)
          and (g := part_footprint(by_pid[q], to_xy)) is not None]
    gs += [face_polygon(planar, fid) for fid, _r, _y in getattr(seat, "faces", ()) or ()
           if fid in planar.faces]
    gs = [g if g.is_valid else g.buffer(0.0) for g in gs]
    gs = [g for g in gs if not g.is_empty]
    return shapely.union_all(gs) if gs else Polygon()


def _closed(g: _t.Any, close_m: float, margin_m: float) -> _t.Any:
    """``g`` closed across ``close_m``, its holes filled, grown by
    ``margin_m``."""
    if g.is_empty:
        return Polygon()
    c = g.buffer(close_m).buffer(-close_m) if close_m > 0.0 else g
    parts = [Polygon(p.exterior) for p in getattr(c, "geoms", [c])
             if isinstance(p, Polygon) and not p.is_empty]
    out = shapely.union_all(parts) if parts else Polygon()
    return out.buffer(margin_m) if margin_m > 0.0 and not out.is_empty else out


def plate_areas(planar: _t.Any, law: Law, airport: _t.Any,
                seats: _t.Sequence[_t.Any]) -> list[tuple[_t.Any, float, _t.Any]]:
    """``[(seat, y, area)]``: each plated seat's plate (module doc), in
    frame metres; empty without the clue."""
    if not flatten_clue(airport):
        return []
    from ..law.tables import flat_pack
    cfg = flat_pack(law).plate
    recs = {int(r.gid): r for r in getattr(airport, "group_records", None) or ()}
    part = getattr(airport, "partition", None)
    by_pid = ({p.pid: p for u in part.units for m in u.members for p in m.parts}
              if part is not None else {})
    to_xy = airport.frame.entry()
    out = []
    for s in seats:
        if s.source not in _PLATED:
            continue
        rec = recs.get(int(s.gid))
        area = _closed(_footprint(s, rec, by_pid, planar, to_xy),
                       float(cfg.close_m), float(cfg.margin_m))
        if not area.is_empty:
            out.append((s, _ground_y(s, rec, planar), area))
    return out


def _eligible(planar: _t.Any, roles: frozenset[str]) -> _t.Callable[[int], bool]:
    """``v -> bool``: every face ``v`` carries is a plate role (and none is
    a held block's generated ground or a ramp run-out)."""
    def bad(f: _t.Any) -> bool:
        r = str(f.ref)
        return f.role not in roles or r.endswith(_BANK_MARKS) or r.startswith("runout:")

    def ok(v: int) -> bool:
        fs = planar.vertices[v].incident_faces
        return bool(fs) and not any(bad(planar.faces[q]) for q in fs)
    return ok


def plate_pins(planar: _t.Any, law: Law, airport: _t.Any, seats: _t.Sequence[_t.Any],
               skip: _t.Container[int]) -> tuple[dict[int, tuple[_t.Any, float, str]], dict]:
    """``({vertex: (seat, y, ref)}, report)``: every plate vertex (module
    doc) not in ``skip``, as ``group_seat.pin_pads`` takes a pad's; the
    report carries each plate (``gid``, ``y``, its rings in frame metres,
    its vertex count) and the riser count.  ``({}, {})`` without the clue."""
    plates = plate_areas(planar, law, airport, seats)
    if not plates:
        return {}, {}
    from ..law.tables import flat_pack
    ok = _eligible(planar, frozenset(flat_pack(law).plate.roles))
    ids = np.array([v for v in planar.vertices if v not in skip], dtype=int)
    tree = shapely.STRtree(shapely.points(
        np.array([planar.vertices[v].xy for v in ids], float).reshape(-1, 2)))
    want: dict[int, list[tuple[_t.Any, float]]] = {}
    for s, y, area in plates:
        for k in tree.query(area, predicate="intersects"):
            v = int(ids[k])
            if ok(v):
                want.setdefault(v, []).append((s, y))
    risers = {v for v, ts in want.items()
              if max(s.z0 + y for s, y in ts) - min(s.z0 + y for s, y in ts) > _SAME_M}
    out = {v: (ts[0][0], round(float(ts[0][1]), 3), f"plate:g{ts[0][0].gid}")
           for v, ts in sorted(want.items()) if v not in risers}
    n_of: dict[int, int] = {}
    for s, _y, _r in out.values():
        n_of[int(s.gid)] = n_of.get(int(s.gid), 0) + 1
    rep = {"plates": [{"gid": int(s.gid), "y": round(float(y), 3), "rings": _rings(area),
                       "vertices": n_of.get(int(s.gid), 0)} for s, y, area in plates],
           "vertices": len(out), "risers": len(risers),
           "m2": round(float(sum(a.area for _s, _y, a in plates)), 1)}
    return out, rep


def _rings(area: _t.Any) -> list[list[list[list[float]]]]:
    """``[[exterior, *holes]]`` per polygon part, rounded to 0.01 m (a
    report field the last stages read back)."""
    return [[[[round(float(x), 2), round(float(y), 2)] for x, y in r.coords]
             for r in (p.exterior, *p.interiors)]
            for p in getattr(area, "geoms", [area]) if not p.is_empty]


def plate_levels(seat_rep: "_t.Mapping[str, _t.Any] | None", pm: _t.Any,
                 z: _t.Sequence[float]) -> list[tuple[Polygon, float]]:
    """``[(plate polygon, its SOLVED level)]`` from the group-seat report
    (``seat_rep``: its ``seats`` and :data:`REPORT_KEY`) on the solved map
    ``pm`` / ``z``: a pinned group's ``z0 + y``; a free group's datum
    vertex's solved level less its ``y_k``, plus ``y``.  Empty without
    plates."""
    plates = ((seat_rep or {}).get(REPORT_KEY) or {}).get("plates") or ()
    seats = {int(s["gid"]): s for s in (seat_rep or {}).get("seats") or ()}
    out = []
    for p in plates:
        s = seats.get(int(p["gid"]))
        if s is None:
            continue
        d = s.get("datum")
        if d is not None and int(d[0]) < len(z) and int(d[0]) in pm.vertices:
            z0 = float(z[int(d[0])]) - float(d[1])
        elif d is None and s.get("source") in ("airside", "held"):
            z0 = float(s["z0"])
        else:
            continue                    # a free seat nothing tied: no solved level
        poly = shapely.union_all([Polygon(r[0], r[1:]) for r in p["rings"]])
        out.append((poly, z0 + float(p["y"])))
    return out


def plate_constants(pm: _t.Any, law: Law, plates: _t.Sequence[tuple[Polygon, float]],
                    free: _t.Collection[int]) -> tuple[dict[int, float], dict]:
    """THE LAST STAGES' PLATES (module doc): ``({vertex: plate level},
    report)`` over the followers ``free`` that stand inside a plate on the
    plate roles only (a gap piece's ground, a corridor) -- constants of the
    stage, no longer followers.  A follower two plates ask different levels
    of is left to follow (``risers``)."""
    if not plates or not free:
        return {}, {}
    from ..law.tables import flat_pack
    ok = _eligible(pm, frozenset(flat_pack(law).plate.roles))
    ids = np.array(sorted(v for v in free if v in pm.vertices), dtype=int)
    if not len(ids):
        return {}, {}
    tree = shapely.STRtree(shapely.points(
        np.array([pm.vertices[v].xy for v in ids], float).reshape(-1, 2)))
    want: dict[int, list[float]] = {}
    for poly, z in plates:
        for k in tree.query(poly, predicate="intersects"):
            v = int(ids[k])
            if ok(v):
                want.setdefault(v, []).append(float(z))
    out = {v: zs[0] for v, zs in want.items() if max(zs) - min(zs) <= _SAME_M}
    return out, {"plates": len(plates), "vertices": len(out),
                 "risers": len(want) - len(out)}

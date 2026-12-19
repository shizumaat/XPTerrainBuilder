"""THE SCORECARD LINES READ OFF THE GROUP RECORDS (spec
``beta12-seating-core-20261207`` §6, R1 data; review
``seating-architecture-review-20261205`` §1 rows O1, O5, O7, O9).

The rebake plan's ``groups`` (``model/group_record.GroupRecord.to_dict``,
built at the pack stage) carry each group's levels with their witness
verdicts, its connector ends and samples of its post bottoms and floor
undersides.  Each line below joins a record to the WRITTEN zero of its
bodies (``drawn_observer.zero_of`` over the placement plan's bodies whose
components hold the record's parts) and reads the surface there:

* ``O1_connector_end`` -- a long connector's written zero at each end (its
  body nearest the end) less the written zero of the group the end lands
  on; bar 0.05 m (the review's connector-end bar).
The group's zero is its record SEAT where the plan publishes one (review
``beta12-r2-review-20261207`` §5), else its bodies' median written zero.

* ``O5_post_bottoms`` -- every post-bottom sample (a contact-map cell that
  is no floor) written, less the surface: the worst, signed; bar 0.5 m.
* ``O7_ground_through_floor`` -- every floor-underside sample at the root
  written, less the surface (negative: the ground comes through); the
  most negative; class ``pit`` out; bar 0.5 m.
* ``O9_roof_levels`` -- an upper level the record does NOT accept (a roof)
  with the ground raised under it: the surface at the level's place less
  the group's root written; bar 0.5 m.  Accepted and unwitnessed upper
  levels are counted beside (``_o9``).

Nothing here names a pack, an object or an airport.
"""
from __future__ import annotations

import collections
import math
import statistics

__all__ = ["RECORD_LINES", "record_lines"]

#: the lines and their (bar, tolerance against the control), metres
RECORD_LINES = {"O1_connector_end": (0.05, 0.05), "O5_post_bottoms": (0.5, 0.5),
                "O7_ground_through_floor": (0.5, 0.5), "O9_roof_levels": (0.5, 0.5)}

#: metres per degree of latitude (``drawn_observer.MLAT``)
_MLAT = 111132.0


def _pid_bodies(placement: dict, rebake: dict, zero_of, members_of) -> dict:
    """``pid -> [(written zero, lat, lon)]`` of every body holding it."""
    mem = members_of(rebake)
    out = collections.defaultdict(list)
    for rec in placement.get("splits", ()):
        idx = int(rec["placement"].get("index", -1))
        byc = mem.get(idx, (None, {}, False))[1]
        for b in rec.get("bodies", ()):
            z = zero_of(b)
            if z is None:
                continue
            at = (z, float(b["anchor"]["lat"]), float(b["anchor"]["lon"]))
            for c in b.get("components") or ():
                for q in byc.get(int(c), ()):
                    out[q].append(at)
    return out


def _zero(rec: dict, bodies: dict) -> "float | None":
    """The bodies' median written zero (O1: written against written)."""
    zs = [z for q in rec.get("pids", ()) for z, _la, _lo in bodies.get(int(q), ())]
    return statistics.median(zs) if zs else None


def _seat(rec: dict, written: "float | None") -> "float | None":
    """The record's published seat (review ``beta12-r2-review`` §5: O5, O7,
    O9 read the record seat), else the written zero (no seat published)."""
    seat = (rec.get("seat") or {}).get("z0")
    return written if seat is None else float(seat)


def _place(rec: dict, bodies: dict) -> tuple:
    """The record's root place, else its bodies' anchor centre, else the
    record's own ``at`` (a record with no level and no written body:
    CYYZ/KATL/PHLI replays raised on the empty mean, lane lb12r2d)."""
    lead = (rec.get("levels") or [{}])[0].get("at")
    if lead:
        return float(lead[0]), float(lead[1])
    got = [(la, lo) for q in rec.get("pids", ()) for _z, la, lo in bodies.get(int(q), ())]
    if not got:
        at = rec.get("at") or (math.nan, math.nan)
        return float(at[0]), float(at[1])
    return (round(statistics.fmean(a for a, _b in got), 6),
            round(statistics.fmean(b for _a, b in got), 6))


def _nearest(rec: dict, bodies: dict, at) -> "float | None":
    kx = _MLAT * math.cos(math.radians(at[0]))
    got = [(math.hypot((lo - at[1]) * kx, (la - at[0]) * _MLAT), z)
           for q in rec.get("pids", ()) for z, la, lo in bodies.get(int(q), ())]
    return min(got)[1] if got else None


def _worst(vals: list, sign: int = 0) -> "float | None":
    if not vals:
        return None
    if sign < 0:
        return min(vals)
    return max(vals, key=abs)


def _gaps(samples, zero: float, surface) -> list:
    out = []
    for la, lo, y in samples or ():
        g = surface(float(la), float(lo))
        if g is not None and not math.isnan(g):
            out.append(zero + float(y) - g)
    return out


def _o9(rec: dict, zero: float, surface) -> tuple:
    root = next((x for x in rec.get("levels", ()) if x["kind"] == "root"), None)
    ups = [x for x in rec.get("levels", ()) if x["kind"] == "upper"]
    if root is None or not ups:
        return None, (0, 0)
    rise = []
    for x in ups:
        if x.get("accepted"):
            continue
        g = surface(float(x["at"][0]), float(x["at"][1]))
        if g is not None and not math.isnan(g):
            rise.append(g - (zero + float(root["y"])))
    acc = sum(1 for x in ups if x.get("accepted"))
    return (max(rise) if rise else None), (acc, len(ups) - acc)


def record_lines(placement: dict, rebake: dict, surface, *, zero_of, members_of) -> dict:
    """``{line: {"bar", "values": {gkey: {...}}, "failing": [...]}}`` over the
    plan's ``groups``; empty lines where the plan carries none."""
    lines = {k: {"bar": b, "values": {}, "failing": []} for k, (b, _t) in RECORD_LINES.items()}
    recs = rebake.get("groups") or ()
    if not recs:
        return lines
    bodies = _pid_bodies(placement, rebake, zero_of, members_of)
    by_gid = {int(r["gid"]): r for r in recs}
    zeros = {g: _zero(r, bodies) for g, r in by_gid.items()}
    for gid, rec in sorted(by_gid.items()):
        z = _seat(rec, zeros[gid])
        if z is None:
            continue
        vals = {"O5_post_bottoms": _worst(_gaps(rec.get("posts"), z, surface)),
                "O7_ground_through_floor": (None if rec.get("cls") == "pit" else
                                            _worst(_gaps(rec.get("floors"), z, surface), -1))}
        o9, counts = _o9(rec, z, surface)
        vals["O9_roof_levels"] = o9
        en = rec.get("ends")
        if en:
            gap = []
            for e in (en["a"], en["b"]):
                zo, zc = zeros.get(int(e["gid"])), _nearest(rec, bodies, e["at"])
                if zo is not None and zc is not None:
                    gap.append(zc - zo)
            vals["O1_connector_end"] = _worst(gap)
        lead = _place(rec, bodies)
        for k, v in vals.items():
            if v is None:
                continue
            bar, tol = RECORD_LINES[k]
            row = {"v": round(v, 3), "bar": bar, "tol": tol, "lat": lead[0], "lon": lead[1],
                   "landmark": f"{rec.get('cls')} {','.join(rec.get('rows', ())[:2])}",
                   "bodies": len(rec.get("pids", ()))}
            if k == "O9_roof_levels":
                row["_o9"] = {"accepted": counts[0], "unwitnessed": counts[1]}
            lines[k]["values"][f"g{gid}"] = row
            bad = v < -bar if k == "O7_ground_through_floor" else abs(v) > bar
            if bad:
                lines[k]["failing"].append(f"g{gid}")
    return lines

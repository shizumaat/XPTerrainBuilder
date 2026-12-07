"""THE DOOR TABLE (review ``docs/specs/beta12-r2-review-20261207.md`` §6
step A S0; library of ``tools/underside_census.py --doors``).  Reads only;
seats nothing.

Per capture, the GROUP RECORDS (``airport/group_record.build``, the pack
stage's own builder) with, per record that has a door either way, is a
piece or was asked the isolated witness:

* the OLD door (R2's: over every airside ground-meeting cell) and the WALL
  door (§2: wall bottoms only; ``others`` its second contacts), each
  ``y`` / cells, and ``dz0`` = old ``y`` - wall ``y`` (the zero's change
  at the same solved apron);
* the class (old -> new: ``isolated`` admitted by §3's surface-free
  witnesses, or the refusal), the piece verdict (``air`` / ``standing``,
  its host and carrier, §4 rule 0) and the record's place.

Then the groups with NO water cell (M4) and why: no cluster holds their
parts, or each cluster holding them voted for another group.
"""
from __future__ import annotations

import collections
import pickle
import typing as _t

__all__ = ["doors_of", "doors_lines"]


def _door(d: _t.Any) -> "dict | None":
    if d is None:
        return None
    return {"y": d.y, "cells": d.stations, "spread": d.spread_m,
            "others": [list(o) for o in getattr(d, "others", ())]}


def _dry(airport: _t.Any, seat: _t.Any, gid: int) -> str:
    """Why group ``gid`` holds no water map (M4)."""
    from auto_patch_v2.airport import underside_levels as _ul
    pids = {p for p, g in seat.groups.items() if g == gid}
    of = {str(c.id): frozenset(getattr(c, "pids", ()) or ())
          for c in getattr(airport, "clusters", None) or ()}
    hits = [k for k, m in (getattr(airport, "water", None) or {}).items()
            if pids & frozenset().union(*(of.get(u, frozenset())
                                          for u in str(m.unit).split("+")))]
    if not hits:
        return "no cluster holds its parts"
    won = _ul.map_groups(airport, seat.groups, seat.skip, seat.adapted,
                         maps={k: airport.water[k] for k in hits})
    votes = collections.Counter(won.values())
    if set(votes) == {gid}:
        import numpy as np
        own = [airport.water[k] for k, g in won.items() if g == gid]
        fin = [(int(np.isfinite(w.under).sum()), int(np.isfinite(w.edge).sum()),
                tuple(np.shape(w.under))) for w in own]
        parts = [p for u in airport.partition.units for m in u.members for p in m.parts
                 if p.pid in pids]
        return (f"its own water map(s) read no touch cell (finite under/edge, grid: {fin}; "
                f"parts {len(parts)}, heights "
                f"{sorted({round(float(p.height_m), 2) for p in parts})[:4]}, "
                f"plan {sorted({round(abs(p.box[2] - p.box[0]) * 111132, 2) for p in parts})[:3]} m)")
    return ("its clusters voted " + ", ".join(f"g{g} x{n}" for g, n in votes.most_common(3))
            if votes else f"{len(hits)} cluster(s), none voted (adapted/skipped)")


def doors_of(path: str) -> dict:
    """The door table of one capture (module doc)."""
    from auto_patch_v2.airport import group_record as _grec
    from auto_patch_v2.airport.group_routing import seat_plan
    from auto_patch_v2.law import Law
    with open(path, "rb") as fh:
        cap = pickle.load(fh)
    icao, airport = cap["icao"], cap["airport"]
    del cap
    law = Law.for_airport(icao)
    recs, st = _grec.build(airport, law)
    rows = []
    for r in recs:
        old = r.legacy[1] if len(r.legacy) > 1 else None
        iso = st["isolated"].get(r.gid, "")
        if old is None and r.door_line is None and not r.piece and iso is None:
            continue
        if old is None and r.door_line is None and not r.piece and r.legacy[0] != "building":
            continue
        new = r.door_line
        rows.append({"gid": r.gid, "at": r.at, "cls": f"{r.legacy[0]}->{r.cls}",
                     "iso": iso, "old": _door(old), "wall": _door(new),
                     "dz0": (None if old is None or new is None else round(old.y - new.y, 3)),
                     "piece": r.piece, "carrier": r.carrier,
                     "host": (st["piece"].get(r.gid) or (None, None, None))[2],
                     "rows": list(r.rows[:2]), "parts": len(r.pids)})
    seat = seat_plan(None, airport, law)
    dry = [{"gid": r.gid, "at": r.at, "why": _dry(airport, seat, r.gid)}
           for r in recs if not r.levels and not r.excepted]
    return {"icao": icao, "classes": st["classes"], "rows": rows, "dry": dry,
            "seconds": st["seconds"],
            "isolated": collections.Counter(v or "admitted" for v in st["isolated"].values()),
            "pieces": collections.Counter(f"{v[0]}{'/carried' if v[1] is not None else ''}"
                                          for v in st["piece"].values())}


def _d(x: "dict | None") -> str:
    if x is None:
        return "-"
    o = "".join(f" +{y:+.2f}x{n}" for y, n in x["others"][:3])
    return f"{x['y']:+.3f}x{x['cells']}{o}"


def doors_lines(res: dict) -> list[str]:
    """The printed door table of :func:`doors_of`."""
    out = [f"== DOORS {res['icao']}: classes {res['classes']}; isolated witness "
           f"{dict(res['isolated'])}; pieces (verdict, carried) {dict(res['pieces'])}; "
           f"{res['seconds']:.1f} s",
           "  gid      class               old door        wall door       dz0    "
           "piece/carrier  place  rows"]
    for x in res["rows"]:
        at = "-" if x["at"] is None else f"{x['at'][0]:.6f},{x['at'][1]:.6f}"
        pc = (f"{x['piece']}/g{x['carrier']}" if x["carrier"] is not None else x["piece"]
              or "-")
        dz = "-" if x["dz0"] is None else f"{x['dz0']:+.2f}"
        iso = "" if x["iso"] in ("", None) else f" ({x['iso']})"
        out.append(f"  g{x['gid']:<7d} {x['cls'] + iso:19s} {_d(x['old']):15s} "
                   f"{_d(x['wall']):15s} {dz:6s} {pc:14s} {at}  {','.join(x['rows'])}")
    out.append(f"  no water cell (M4): {len(res['dry'])}")
    out += [f"    g{x['gid']} @{x['at']}: {x['why']}" for x in res["dry"]]
    return out

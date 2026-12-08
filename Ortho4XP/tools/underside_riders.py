"""THE RIDERS CENSUS (riders review ``docs/specs/beta12-riders-review-
20261208.md`` §7 step 0; library of ``tools/underside_census.py
--riders``).  Reads only; seats nothing.

Per capture, with the clusters and maps re-derived as ``v2_solve_replay
--from classify`` does (``underside_frame._rederive``), the GROUP RECORDS
(``airport/group_record.build``) and their attach verdicts
(``airport/group_attach``):

* PIECES: every ``building`` record with no floor of its own -- its anchor
  family, its lowest geometry ``low`` (its frame), its rule (``ring`` /
  ``hang`` step 1, ``level`` step 2, ``hung`` step 3, ``free``) and host,
  ``aloft`` (``low`` over ``max(G)``, the highest ground its own family's
  seeds in reach show), the plan gap to the nearest part of any other
  group, whether it has feet (a footed SOLID part; feet on line parts --
  posts, strips -- apart) or a floor read, and -- with ``--was PLAN``
  (a rebake plan of the same capture) -- the rule that plan's records
  carry (``piece`` / ``carrier``);
* ISOLATION (objective C): every ``building`` record that is a seed, is
  self-placed or stands mostly on routed airside pavement -- seed, self-
  placed, on the airside, its door stations, its families' row counts and
  its class (``isolated`` or kept).
"""
from __future__ import annotations

import collections
import json
import pickle
import typing as _t

__all__ = ["riders_of", "riders_lines"]

#: the plan gap the census reads out to (m)
GAP_MAX_M = 30.0
#: a part counts for the gap when taller than this (m; review E3's stand-in)
TALL_M = 0.3


def _gaps(part: _t.Any, recs: _t.Sequence[_t.Any], to_xy: _t.Callable,
          gids: _t.Iterable[int]) -> dict[int, float]:
    """``gid -> plan gap`` (m) from each of ``gids`` to the nearest solid
    part taller than :data:`TALL_M` of any other group, by part boxes
    (``GAP_MAX_M`` and beyond: ``inf``)."""
    import shapely
    from auto_patch_v2.airport.group_record import _box_xy
    box = _box_xy(part, to_xy)
    solid = {int(p.pid) for u in part.units for m in u.members for p in m.parts
             if not getattr(p, "line", False) and float(getattr(p, "height_m", 0.0)) > TALL_M}
    owner = {q: r.gid for r in recs for q in r.pids}
    pids = [q for q in box if q in solid and q in owner]
    geo = [shapely.box(*box[q]) for q in pids]
    tree = shapely.STRtree(geo)
    out = {}
    for r in recs:
        if r.gid not in gids:
            continue
        mine = [shapely.box(*box[q]) for q in r.pids if q in box]
        if not mine:
            continue
        shape = shapely.union_all(mine)
        best = float("inf")
        for k in tree.query(shape, predicate="dwithin", distance=GAP_MAX_M):
            if owner[pids[int(k)]] != r.gid:
                best = min(best, float(geo[int(k)].distance(shape)))
        out[r.gid] = round(best, 2)
    return out


def _was(path: str) -> dict[int, tuple]:
    """``gid -> (piece, carrier)`` off a rebake plan's records."""
    with open(path, encoding="utf-8") as fh:
        plan = json.load(fh)
    return {int(r["gid"]): (r.get("piece") or "", r.get("carrier"), r.get("cls"))
            for r in plan.get("groups") or ()}


def riders_of(path: str, was: str = "") -> dict:
    """The riders census of one capture (module doc)."""
    from auto_patch_v2.airport import group_record as _grec
    from auto_patch_v2.airport.group_frame import pid_p
    from auto_patch_v2.airport.unit_perimeter import projector
    from auto_patch_v2.law import Law
    from underside_frame import _rederive
    with open(path, "rb") as fh:
        cap = pickle.load(fh)
    icao, airport = cap["icao"], cap["airport"]
    del cap
    law = Law.for_airport(icao)
    airport = _rederive(airport, law)
    recs, st = _grec.build(airport, law)
    part = airport.partition
    by = {r.gid: r for r in recs}
    _p, u_of = pid_p(airport)
    rows_of = [len(u.members) for u in part.units]
    feet = {int(p.pid): bool(getattr(p, "line", False)) for u in part.units
            for m in u.members for p in m.parts if getattr(p, "feet", ())}
    res_of = {m.id: m.resource.rsplit("/", 1)[-1] for u in part.units for m in u.members}
    att = st["attach"]
    old = _was(was) if was else {}
    pieces = [g for g, v in att.items() if not isinstance(v, str)]
    gaps = _gaps(part, recs, projector(airport.frame)[0], set(pieces))
    rows = []
    for g in sorted(pieces):
        v, r = att[g], by[g]
        fam = collections.Counter(u_of[q] for q in r.pids if q in u_of).most_common(1)
        o = old.get(g)
        rows.append({"gid": g, "rule": v.rule, "seed": v.seed, "aloft": v.aloft_m,
                     "off": v.off_m, "low": r.base_y, "family": fam[0][0] if fam else None,
                     "gap_seed": round(v.gap_m, 2), "gap_other": gaps.get(g),
                     "feet": any(feet.get(q) is False for q in r.pids),
                     "line_feet": any(feet.get(q) is True for q in r.pids),
                     "floor": r.root_how not in ("none", ""), "at": r.at,
                     "objs": sorted({res_of.get(q, q) for q in r.rows})[:3],
                     "was": None if o is None else
                     ("hang" if o[0] == "hang" else "air" if o[0] == "air" else
                      "isolated" if o[2] == "isolated" else "ground"),
                     "was_seed": None if o is None else o[1]})
    iso = []
    for g, (seed, placed, air, door) in sorted(st.get("isolation", {}).items()):
        r = by[g]
        fams = sorted({u_of[q] for q in r.pids if q in u_of})
        o = old.get(g)
        iso.append({"gid": g, "seed": seed, "placed": placed, "air": air, "door": door,
                    "cls": r.cls, "was": None if o is None else o[2], "at": r.at,
                    "parts": len(r.pids), "rows": len(r.rows),
                    "family_rows": [rows_of[u] for u in fams][:4],
                    "shared": any(rows_of[u] > 1 for u in fams),
                    "objs": sorted({res_of.get(q, q) for q in r.rows})[:3]})
    return {"icao": icao, "pieces": rows, "isolation": iso,
            "rules": dict(collections.Counter(x["rule"] for x in rows)),
            "classes": st["classes"], "seconds": st["seconds"]}


def _row(x: dict) -> str:
    return (f"    g{x['gid']} {x['rule']:5s} -> {('g' + str(x['seed'])) if x['seed'] else '-':8s} "
            f"low {x['low']} aloft {x['aloft']} off {x['off']} gap seed {x['gap_seed']} "
            f"other {x['gap_other']} fam {x['family']} feet {x['feet']} floor {x['floor']} "
            f"was {x['was']}{'' if x['was_seed'] is None else ' g' + str(x['was_seed'])} "
            f"@{x['at']} {x['objs']}")


def riders_lines(res: dict, top: int = 400) -> list[str]:
    """The census's printed tables (module doc)."""
    ps = res["pieces"]
    rides = [x for x in ps if x["rule"] != "free"]
    out = [f"== {res['icao']}: {len(ps)} pieces; rules {res['rules']}; classes "
           f"{res['classes']}; record build {res['seconds']} s"]
    trans = collections.Counter((x["was"], "hang" if x["rule"] in ("hang", "hung") else
                                 "air" if x["rule"] != "free" else "free") for x in ps)
    out.append("  was -> now: " + ", ".join(f"{a}->{b} {n}" for (a, b), n in
                                             sorted(trans.items(), key=str)))
    bad = [x for x in ps if x["rule"] == "hung" and (x["feet"] or x["floor"])]
    out.append(f"  hung by step 3 with feet (a footed solid part) or a floor read: {len(bad)}")
    out += [_row(x) for x in bad]
    lf = [x for x in ps if x["rule"] == "hung" and x["line_feet"] and not x["feet"]]
    out.append(f"  hung by step 3 with feet on line parts only (posts, strips; listed): {len(lf)}")
    out += [_row(x) for x in lf]
    moved = [x for x in ps if x["was"] is not None and (
        ("hang" if x["rule"] in ("hang", "hung") else "air" if x["rule"] != "free"
         else "free") != ({"hang": "hang", "air": "air"}.get(x["was"], "free"))
        or (x["rule"] != "free" and x["seed"] != x["was_seed"]))]
    out.append(f"  verdict or host changed against --was: {len(moved)}")
    out += [_row(x) for x in moved[:top]]
    out.append(f"  riding pieces ({len(rides)}):")
    out += [_row(x) for x in sorted(rides, key=lambda x: (x["rule"], x["gid"]))[:top]]
    near = sorted((x for x in ps if x["rule"] == "free" and x["aloft"] is not None
                   and x["aloft"] >= 1.0), key=lambda x: -x["aloft"])
    out.append(f"  free pieces a metre or more over max(G): {len(near)}")
    out += [_row(x) for x in near[:40]]
    iso = res["isolation"]
    out.append(f"  ISOLATION: {len(iso)} building record(s) seed / self-placed / on the "
               f"airside; isolated {sum(x['cls'] == 'isolated' for x in iso)}; seeds on "
               f"shared anchors isolated "
               f"{sum(x['cls'] == 'isolated' and x['seed'] and x['shared'] for x in iso)}")
    for x in iso:
        if not (x["air"] or x["placed"]):
            continue
        out.append(f"    g{x['gid']} {x['cls']:9s} (was {x['was']}) seed {x['seed']} placed "
                   f"{x['placed']} air {x['air']} door {x['door']} parts {x['parts']} rows "
                   f"{x['rows']} family rows {x['family_rows']} @{x['at']} {x['objs']}")
    return out

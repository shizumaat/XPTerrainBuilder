"""THE OBSERVER SCORECARD, V0 (RULINGS 2026-12-05g; review
``docs/specs/seating-architecture-review-20261205.md`` §1, §7.1 row V0,
§7.4; audit R7.3 (1)).

One card per airport, read from what the build already publishes -- the
object stage's placement plan (``o4_v2_placement_<ICAO>.json``), the
patch half's rebake plan (``o4_v2_rebake_<ICAO>.json``) and a surface:
the patch's design surface (``<ICAO>.graded.json``, a replay -- the lane
gate) or the drawn mesh (a tile build -- the integration gate).  No new
mechanism: each line is an existing reading, per object GROUP.

A GROUP is the rebake plan's view group (``footprint_groups``, by the
majority of a body's components) where the plan publishes one, else the
footprint unit holding the placement's row (``units``), else the one
authored placement (``row:<index>``).  A body's written zero is
``surface_z - y_zero`` (+ ``lift_m``; ``msl_z`` for an MSL row); its
CONTACT CELLS are its written-geometry samples (``geom_pts``, the lowest
surface per 10 m cell, the §16b census's reading) no higher than
``structures.rebake.elevated_base_m`` over the authored ground (y = 0) or
over the body's own lowest sample when that stands higher (a cut piece);
a body with no feet of its own (carried, §14) has none.

Lines (failing groups, each with a landmark and coordinates):

* ``O1_rigidity`` -- spread of the written zero over a group's rigid
  bodies (``seat_feet_census.declared_class``: the long connector is out,
  RULINGS 2026-12-04c; a basin is a pit; a RAIL PIECE -- a body the object
  stage warped onto its guideway line or stood at its authored zero as a
  line node -- is a long connector, master ruling 2026-12-18 (d)); bar
  :data:`RIGID_M`.  A DECK piece whose lowest written sample stands more
  than ``elevated_base_m`` over its zero (the deck alone, its piers in
  another body) has no contact cells (ruling (d): a deck is never read as
  feet).
* ``O2_airside_flush`` -- at each airside perimeter station of the rebake
  plan (``airport/unit_perimeter``): the edge's lowest surface at the
  row's written zero against the surface there; bar 0.05 m.
* ``O3_contact_on_pad`` -- contact cells standing on a pad face (a
  rigid role of the graded surface): the airport's share within
  0.05 m of the pad; a group fails with any cell over.
* ``O6_foot_residual`` -- every contact cell against the surface: 0.05 m
  on pavement roles, 0.5 m elsewhere (+ floats, - buried).
* ``unenforced`` -- groups none of whose rows carries a pre-mesh zero
  (a perimeter row not "seated elsewhere"); not applicable to a group
  whose record class takes no group zero (``model/group_record.EXCEPTED``,
  RULINGS 2026-12-07g: by law it carries none).
* ``seat_disagreement`` -- the pre-mesh zero of a row against its
  written zero; bar 0.05 m.
* ``O1_connector_end``, ``O5_post_bottoms``, ``O7_ground_through_floor``,
  ``O9_roof_levels`` -- off the plan's group records
  (``observer_records``; spec beta12-seating-core §6, R1 data).

:data:`NOT_MEASURED` names the lines no existing instrument reads yet.

:func:`moved` is the no-worse comparison (R7.3 (1)): a failing group
worse than the control's same group (joined by key, else by place within
:data:`JOIN_M`) by more than the line's visibility bar, or failing by
more than that where the control has no such group.  A ``g<gid>`` group
whose control line is keyed by another scheme (``unit:N`` / ``row:N``,
cards from before the group records) with nothing at its place is
:func:`rekeyed`, counted apart from MOVED (riders review §6 B3).
"""
from __future__ import annotations

import collections
import json
import math
import os
import re
import statistics

__all__ = ["RIGID_M", "JOIN_M", "NOT_MEASURED", "LINES", "zero_of", "groups",
           "card", "moved", "rekeyed", "counts_line", "card_lines", "replay_card",
           "products_card"]

#: O1's bar inside a rigid group (review §1 O1)
RIGID_M = 0.01
#: the visibility bars (RULINGS 2026-09-12y; ``drawn_site``'s)
PAVE_M, GROUND_M = 0.05, 0.5
#: a group the control lacks is joined by place within this
JOIN_M = 30.0
#: metres per degree of latitude (the v2 readers' frame)
MLAT = 111132.0
#: declared classes out of every line but their own (12-04c; a pit)
_OUT = ("long_connector", "pit")

LINES = ("O1_rigidity", "O2_airside_flush", "O3_contact_on_pad",
         "O6_foot_residual", "unenforced", "seat_disagreement",
         # spec beta12-seating-core §6 (R1 data): off the plan's group records
         "O1_connector_end", "O5_post_bottoms", "O7_ground_through_floor", "O9_roof_levels")

NOT_MEASURED = {
    "O4_steps_off_wall": "census.py terrace families are not per group",
    "O8_apron_near_pads": "law-true rows near pads: census.py / check_grade, "
                          "not per group",
}


# -- the groups --------------------------------------------------------------

def zero_of(body: dict) -> "float | None":
    """The body's written zero in world height (its AUTHORED y = 0), or
    ``None`` off-sheet.  The file's vertices are written less the authored
    offset ``(0, y_zero, 0)`` (``placement_file.authored_offset``), so an
    ``OBJECT_MSL`` row at ``msl_z`` stands its authored zero at ``msl_z -
    y_zero`` -- a cut piece seated by its own zero plane (``y_zero`` over
    the model's) is not read that much higher than it is."""
    if body.get("msl_z") is not None:
        return float(body["msl_z"]) - float(body.get("y_zero", 0.0) or 0.0)
    if body.get("surface_z") is None:
        return None
    return (float(body["surface_z"]) - float(body.get("y_zero", 0.0))
            + float(body.get("lift_m", 0.0)))


def _row_index(member_id) -> "int | None":
    m = re.search(r"(\d+)$", str(member_id))
    return int(m.group(1)) if m else None


def _members(rebake: dict) -> dict:
    """``{placement index: (unit id, {component: [pid]}, warped)}``."""
    out = {}
    for u in rebake.get("units", ()):
        for m in u.get("members", ()):
            k = _row_index(m.get("id"))
            if k is None:
                continue
            byc = collections.defaultdict(list)
            for p in m.get("parts", ()):
                byc[int(p[1])].append(int(p[0]))
            out[k] = (str(u["id"]), byc, bool(m.get("deck_profile")))
    return out


def _group_key(body: dict, idx: int, mem: dict, gid: dict) -> str:
    hit = mem.get(idx)
    if hit is None:
        return f"row:{idx}"
    uid, byc, _w = hit
    if gid:
        votes = collections.Counter(gid.get(q, -1) for c in body.get("components") or ()
                                    for q in byc.get(int(c), ()))
        if votes and votes.most_common(1)[0][0] >= 0:
            return f"g{votes.most_common(1)[0][0]}"
    # no group holds most of it (panes no plan part names): the group the writer
    # names (``group_write``: "G4 <why> g<gid> at <z>") -- a unit is many groups
    tag = str(body.get("anchor_reason") or "").split()
    if len(tag) > 2 and tag[0] == "G4" and re.fullmatch(r"g\d+", tag[2]):
        return tag[2]
    return uid


def _part_group(rebake: dict) -> dict:
    """``{pid: group id}``: the RECORD holding each part (review
    ``beta12-r2-review`` §5, a parted group is found by its record), else
    the footprint group of a plan predating the records."""
    recs = rebake.get("groups") or ()
    if recs:
        return {int(q): int(r["gid"]) for r in recs for q in r.get("pids", ())}
    return {int(p): int(g) for p, g in rebake.get("footprint_groups") or ()}


def groups(placement: dict, rebake: dict) -> dict:
    """``{key: [(placement index, resource, body, declared class)]}``."""
    from seat_feet_census import declared_class
    mem = _members(rebake)
    gid = _part_group(rebake)
    out = collections.defaultdict(list)
    for rec in placement.get("splits", ()):
        idx = int(rec["placement"].get("index", -1))
        res = str(rec["placement"].get("resource", "?"))
        warped = bool(mem.get(idx, (0, 0, False))[2])
        for b in rec.get("bodies", ()):
            # a RAIL PIECE (master ruling 2026-12-18 (d)): a body the object
            # stage warped onto its line (``warp``) or stood at its authored
            # zero as a line node is a deliberate rail move, a long
            # connector here -- its deck is never read as feet
            cls = (declared_class(b, warped or bool(b.get("warp")))
                   or ("pit" if b.get("class") == "basin" else ""))
            out[_group_key(b, idx, mem, gid)].append((idx, res, b, cls))
    return out


def _place(members: list) -> dict:
    """The group's landmark: the resource most of its BUILDING bodies come
    from (any body's when it has none) and its anchors' centre."""
    las = [float(b["anchor"]["lat"]) for _i, _r, b, _c in members]
    los = [float(b["anchor"]["lon"]) for _i, _r, b, _c in members]
    named = [(r, b) for _i, r, b, _c in members if b.get("class") == "building"]
    name = collections.Counter(os.path.basename(r)
                               for r, _b in named or [(r, b) for _i, r, b, _c in members])
    return {"lat": round(statistics.fmean(las), 6), "lon": round(statistics.fmean(los), 6),
            "landmark": name.most_common(1)[0][0], "bodies": len(members)}


# -- the lines ---------------------------------------------------------------

def _rigidity(members: list) -> "float | None":
    zs = [zero_of(b) for _i, _r, b, c in members if c not in _OUT]
    zs = [z for z in zs if z is not None]
    return max(zs) - min(zs) if len(zs) > 1 else None


def _contacts(members: list, elevated_m: float):
    """``(lat, lon, written bottom)`` of every contact cell of the group."""
    for _i, _r, b, c in members:
        z0 = zero_of(b)
        if z0 is None or c in _OUT or not b.get("feet"):
            continue
        pts = b.get("geom_pts") or ()
        low = min((float(q[2]) for q in pts), default=0.0)
        if b.get("class") == "deck" and low > elevated_m:
            continue        # a deck-only piece (its piers are another body's): no feet
        top = max(0.0, low) + elevated_m
        for la, lo, y in pts:
            if float(y) <= top:
                yield float(la), float(lo), z0 + float(y)


def _cells(members, elevated_m, surface, role, pads, pavement):
    """``(on-pad gaps, [(|gap| over its bar, gap, bar)])`` of the contacts."""
    on_pad, feet = [], []
    for la, lo, zb in _contacts(members, elevated_m):
        g = surface(la, lo)
        if g is None or math.isnan(g):
            continue
        r = role(la, lo)
        gap = zb - g
        if r in pads:
            on_pad.append(gap)
        bar = PAVE_M if r in pavement else GROUND_M
        feet.append((abs(gap) - bar, gap, bar))
    return on_pad, feet


def _row_zeros(members: list) -> dict:
    by = collections.defaultdict(list)
    for i, _r, b, _c in members:
        z = zero_of(b)
        if z is not None:
            by[i].append(z)
    return {i: statistics.median(v) for i, v in by.items()}


def _perimeter_rows(rebake: dict) -> dict:
    """``{key: [perimeter rows]}`` that carry a pre-mesh zero, keyed by the
    perimeter's OWN group (``unit:N#G`` -> ``gG``, review §5) and else by
    its placement index (a plan whose groups are not keyed ``gN``)."""
    from auto_patch_v2.airport.unit_perimeter import ELSEWHERE
    keyed = bool(rebake.get("groups") or rebake.get("footprint_groups"))
    out = collections.defaultdict(list)
    for p in rebake.get("perimeters", ()):
        if p.get("why") == ELSEWHERE:
            continue
        own = str(p.get("unit", "")).partition("#")[2]
        k = f"g{own}" if keyed and own.isdigit() else _row_index(p.get("row"))
        if k is not None:
            out[k].append(p)
    return out


def _airside_gaps(rows: list, zero: float, surface) -> list:
    """Each airside station's lowest surface (``lo``, MSL at the row's
    pre-mesh ``z0``) moved to the written ``zero``, less the surface."""
    out = []
    for p in rows:
        st = p.get("stations") or {}
        for la, lo, lo_y, air in zip(st.get("lat", ()), st.get("lon", ()),
                                     st.get("lo", ()), st.get("airside", ())):
            g = surface(float(la), float(lo)) if air else None
            if g is not None and not math.isnan(g):
                out.append(zero + float(lo_y) - float(p["z0"]) - g)
    return out


def _seat_lines(members: list, perim: dict, surface, key: str = "") -> dict:
    zeros = _row_zeros(members)
    whole = statistics.median(zeros.values()) if zeros else None
    rows = [(zeros.get(_row_index(p.get("row")), whole), p) for p in perim.get(key, ())]
    rows += [(zeros[i], p) for i in zeros for p in perim.get(i, ())]
    rows = [(z, p) for z, p in rows if z is not None]
    dis = [abs(float(p["z0"]) - z) for z, p in rows]
    air = [g for z, p in rows for g in _airside_gaps((p,), z, surface)]
    return {"unenforced": 0.0 if rows else 1.0,
            "seat_disagreement": max(dis) if dis else None,
            "O2_airside_flush": max(air, key=abs) if air else None,
            "why": sorted({str(p.get("why")) for _z, p in rows})}


def group_lines(members, perim, surface, role, pads, pavement, elevated_m,
                key: str = "") -> dict:
    """Every line's value for one group (``None``: not applicable)."""
    on_pad, feet = _cells(members, elevated_m, surface, role, pads, pavement)
    worst = max(feet) if feet else None
    out = {"O1_rigidity": _rigidity(members),
           "O3_contact_on_pad": max(on_pad, key=abs) if on_pad else None,
           "O6_foot_residual": None if worst is None else worst[1],
           "_o6_bar": None if worst is None else worst[2],
           "_pad_cells": len(on_pad),
           "_pad_on": sum(abs(g) <= PAVE_M for g in on_pad)}
    out.update(_seat_lines(members, perim, surface, key))
    return out


#: line -> (bar, tolerance against the control); O6's bar is its worst cell's
_BARS = {"O1_rigidity": (RIGID_M, PAVE_M), "O2_airside_flush": (PAVE_M, PAVE_M),
         "O3_contact_on_pad": (PAVE_M, PAVE_M), "O6_foot_residual": (None, None),
         "unenforced": (0.5, 0.0), "seat_disagreement": (PAVE_M, PAVE_M)}


def _bar(line: str, vals: dict) -> tuple:
    bar, tol = _BARS[line]
    if bar is None:
        bar = tol = vals["_o6_bar"]
    return bar, tol


def _law_sets(law) -> tuple:
    from auto_patch_v2.law import tables as T
    pads = {r for r in law.tables.precedence.roles if T.is_rigid_role(law, r)}
    return pads, set(T.pavement_roles(law)) - pads


def _excepted(rebake: dict) -> frozenset[str]:
    """The group keys whose record class takes no group zero."""
    from auto_patch_v2.model.group_record import EXCEPTED
    return frozenset(f"g{int(r['gid'])}" for r in rebake.get("groups") or ()
                     if r.get("cls") in EXCEPTED)


def card(placement: dict, rebake: dict, surface, role, *, label: str = "",
         law=None) -> dict:
    """The scorecard.  ``surface(lat, lon)`` -> height or ``None``;
    ``role(lat, lon)`` -> the graded face role or ``None``."""
    from auto_patch_v2.law import Law
    law = law or Law.load()
    pads, pavement = _law_sets(law)
    elevated_m = float(law.tables.structures.rebake.elevated_base_m)
    perim = _perimeter_rows(rebake)
    from observer_records import record_lines
    lines = {k: {"bar": _BARS[k][0], "values": {}, "failing": []} for k in _BARS}
    lines.update(record_lines(placement, rebake, surface, zero_of=zero_of,
                              members_of=_members))
    cells = [0, 0]
    excepted = _excepted(rebake)
    for key, members in sorted(groups(placement, rebake).items()):
        vals = group_lines(members, perim, surface, role, pads, pavement, elevated_m,
                           key)
        if key in excepted:
            vals["unenforced"] = None
        cells[0] += vals["_pad_cells"]
        cells[1] += vals["_pad_on"]
        place = _place(members)
        for k in _BARS:
            if vals[k] is None:
                continue
            bar, tol = _bar(k, vals)
            lines[k]["values"][key] = {"v": round(vals[k], 3), "bar": bar, "tol": tol,
                                       **place}
            if abs(vals[k]) > bar:
                lines[k]["failing"].append(key)
        if key in lines["unenforced"]["values"]:
            lines["unenforced"]["values"][key]["why"] = vals["why"]
    return {"icao": placement.get("icao") or rebake.get("icao"), "label": label,
            "groups": len(lines["unenforced"]["values"]),
            "pad_cells": cells[0], "pad_cells_on": cells[1],
            "lines": lines, "not_measured": dict(NOT_MEASURED)}


# -- the control ---------------------------------------------------------------

def _metres(a: dict, b: dict) -> float:
    kx = MLAT * math.cos(math.radians(a["lat"]))
    return math.hypot((a["lon"] - b["lon"]) * kx, (a["lat"] - b["lat"]) * MLAT)


def _control_of(key: str, row: dict, base: dict) -> "dict | None":
    if key in base:
        return base[key]
    near = [b for b in base.values() if _metres(row, b) <= JOIN_M]
    return min(near, key=lambda b: _metres(row, b)) if near else None


def moved(rep: "dict | None", base: "dict | None") -> list[str]:
    """R7.3 (1): every failing group worse than the control by more than
    its line's tolerance (a group the control lacks: worse than its bar
    by more than that), :func:`rekeyed` rows apart.  Nothing to compare ->
    ``[]``; a line the control card does not carry is not compared."""
    return [t for kind, t in _against(rep, base) if kind == "moved"]


def rekeyed(rep: "dict | None", base: "dict | None") -> list[str]:
    """The rows :func:`moved` leaves out: a ``g<gid>`` group new to a
    control line holding no ``g`` key (the key changed from ``unit:N``),
    nothing of the control's at its place."""
    return [t for kind, t in _against(rep, base) if kind == "rekeyed"]


def _against(rep: "dict | None", base: "dict | None") -> list[tuple[str, str]]:
    if not rep or not base:
        return []
    out = []
    for k in LINES:
        if k not in base.get("lines", {}):
            continue        # a line the control does not read: data only
        now = rep.get("lines", {}).get(k, {})
        was = base.get("lines", {}).get(k, {}).get("values", {})
        old_keys = bool(was) and not any(re.fullmatch(r"g\d+", w) for w in was)
        for key in now.get("failing", ()):
            row = now["values"][key]
            b = _control_of(key, row, was)
            ref = abs(b["v"]) if b is not None else row["bar"]
            if abs(row["v"]) > ref + row["tol"] + 1e-9:
                kind = ("rekeyed" if b is None and old_keys and re.fullmatch(r"g\d+", key)
                        else "moved")
                out.append((kind, f"scorecard {k} {key} {row['landmark']} "
                                  f"@{row['lat']},{row['lon']}: "
                                  f"{'new' if b is None else b['v']} -> {row['v']}"))
    return out


# -- printing and reading the products -----------------------------------------

def counts_line(rep: dict) -> str:
    """``O1 a/b, O2 c/d, ...``: failing / measured groups per line."""
    return ", ".join(f"{k.split('_')[0]} {len(rep['lines'][k]['failing'])}/"
                     f"{len(rep['lines'][k]['values'])}" for k in LINES
                     if k in rep["lines"])


def card_lines(rep: dict, top: int = 5) -> list[str]:
    """The printed card: one line per O-line with its worst groups."""
    out = [f"SCORECARD {rep.get('icao')} ({rep.get('label', '')}): {rep['groups']} "
           f"groups; contact cells on pads {rep['pad_cells_on']}/{rep['pad_cells']} "
           f"within {PAVE_M} m"]
    for k in (k for k in LINES if k in rep["lines"]):
        ln = rep["lines"][k]
        bad = sorted(ln["failing"], key=lambda g: -abs(ln["values"][g]["v"]))
        out.append(f"  {k:20s} failing {len(bad):4d} of {len(ln['values']):4d} groups")
        for g in bad[:top]:
            v = ln["values"][g]
            out.append(f"      {v['v']:+8.2f}  {g}  {v['landmark']}  @{v['lat']},{v['lon']}")
    out += [f"  {k:24s} NOT MEASURED: {why}" for k, why in rep["not_measured"].items()]
    return out


def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _roles(graded_path: str):
    from auto_patch_v2.airport import placement_boxes as PB
    from auto_patch_v2.law import Law
    from auto_patch_v2.law import tables as T
    law = Law.load()
    gr = PB.graded_roles_from_doc(_load(graded_path),
                                  rank=lambda r: T.authority_rank(law, r))
    return gr.role


def replay_card(icao: str, d: str) -> dict:
    """The lane gate: a replay's ``--emit DIR --rebake-plan`` products plus
    ``v2_rebake_replay.py plan ... --sampler graded --plan-out
    DIR/o4_v2_placement_<ICAO>.json``, read on the design surface."""
    from obj8_split_report import surface_from_graded
    graded = os.path.join(d, f"{icao}.graded.json")
    f, _pads, _rims = surface_from_graded(graded)
    return card(_load(os.path.join(d, f"o4_v2_placement_{icao}.json")),
                _load(os.path.join(d, f"o4_v2_rebake_{icao}.json")),
                f, _roles(graded), label=f"replay {d}")


def products_card(icao: str, patch: str, sampler) -> "dict | None":
    """The integration gate: the plans beside a tile build's ``patch``,
    read on the drawn mesh; ``None`` when the build published none."""
    d = os.path.dirname(patch)
    paths = [os.path.join(d, f"o4_v2_placement_{icao}.json"),
             os.path.join(d, f"o4_v2_rebake_{icao}.json"),
             os.path.join(d, f"{icao}.graded.json")]
    if not all(os.path.isfile(p) for p in paths):
        return None
    return card(_load(paths[0]), _load(paths[1]), sampler.elevation_at_or_none,
                _roles(paths[2]), label="drawn mesh")


# -- the 12-07b definition counter (spec beta12 §5.4, §6 row object_defs) ------

def object_defs_of(d: str, icao: str) -> "dict | None":
    """The placement plan's ``object_defs`` (``airport/object_defs.count``)
    beside the products in ``d``; ``None`` for a plan predating it."""
    path = os.path.join(d, f"o4_v2_placement_{icao}.json")
    if not os.path.isfile(path):
        return None
    return _load(path).get("object_defs")


def object_defs_lines(od: "dict | None", top: int = 5) -> list[str]:
    """The card's ``object_defs`` line, the unmapped breakdown and the
    largest cuts (resource, reason, bodies, first placement)."""
    if not od:
        return ["  object_defs              NOT MEASURED: the placement plan "
                "predates the 12-07b counter"]
    from auto_patch_v2.airport.object_defs import summary_line
    out = [f"  {summary_line(od)}"]
    if od.get("unmapped_by"):
        out.append("      unmapped: " + ", ".join(f"{k} {v}" for k, v in
                                                  od["unmapped_by"].items()))
    for c in (od.get("cuts") or ())[:top]:
        out.append(f"      {c['bodies']:5d}  {c['reason']}{'/' + c['why'] if c.get('why') else ''}"
                   f"  {c['resource']}  @{c['lat']},{c['lon']}")
    return out

"""THE GROUP-INTEGRITY PRODUCTS GATE (review
``docs/specs/group-integrity-architecture-review-20261218.md`` §4.4, §6).

Reads ONLY what a build leaves beside its patches -- the rebake plan
(``o4_v2_rebake_<ICAO>.json``), each tile's placement plan
(``o4_v2_placement_<ICAO>.json``) and verify log -- and prints the card of
§4.4 with ABSOLUTE bars.  No control: "no worse than the control" could
never state the invariant (review §1.2).  Exit 1 on a hard line.

A SEATED group is a record of class ``building`` / ``isolated`` with a
seat (``group_write._SEATED``).  A group ROW is one (record, member row)
pair; its DISPLACEMENT is ``z0 + offset_m - P_u`` where ``P_u = anchor_z +
agl_m`` is where the pack itself lands the row's anchor family (unit).
A BLOCK is the member's ``block`` where the plan publishes one, else its
anchor family (the unit): the review's "family" reading on older plans.

Lines (hard unless marked):

* ``G0`` accounting -- ``undrawn_rows`` + ``unlabelled_parts`` from the
  plan's counters; on a plan without them, the PROXY: member rows whose
  authored file resolved to a backup (``.obj.anchor_bak``), which such a
  plan never drew (mechanism A), with the worst family's groups / parts.
* ``G1`` atomic block -- blocks written at more than one displacement
  (spread over :data:`RIGID_M`); breakdown over 0.1 / 0.5 / storey m.
* ``G2`` rigid write -- written zero (``msl_seats`` why ``group``; G4 split
  bodies by ``drawn_observer.zero_of``) against ``z0 + offset_m``; bar
  :data:`RIGID_M`.
* ``G3`` one writer -- rows of a seated group whose bodies were all seated
  by the per-body chain (no ``G4`` body); rows and bodies.
* ``G4`` joints -- cuts with no joint (plan ``joints``); NOT MEASURED on a
  plan without them (the ``object_defs`` cut counts are printed).
* ``G5`` storey bound (RULINGS 2026-12-18b (6), master's application (i))
  -- the group's seat is a second witness: the UNDECIDED rows (``authored``
  / ``none``) of groups whose seat moved them over one storey
  (``[building_pad] low_level_min_step_m``; displacement less ``excess_m``),
  plus the steps no witness placed (neither ``root`` nor ``/ground`` /
  ``/agree``) standing over a storey off the pack's relation
  (``excess_m``); an older plan's row (no provenance) is bounded whole.
* ``G6`` undecided (LISTED) -- members on ``authored`` provenance; on an
  older plan, the verify log's ``none`` steps.
* ``G7`` contact closure -- plan ``contact_closure`` pairs over the storey
  bar; NOT MEASURED without it.
* ``G8`` one group, one relation across tiles (owner 2026-12-18T07:01Z) --
  a group written on two or more tiles whose G4 rows disagree with the plan
  by more than :data:`RIGID_M` on any tile, or with any of its rows left to
  the per-body chain on a tile (that tile seats them by its own mesh).

    venv/bin/python tools/harness/group_integrity.py ICAO DIR [DIR ...] [--json OUT]

DIR is a tile's ``Patches/<10x10>/<tile>`` folder (every tile of the
airport for a cross-tile pack).  Twin ``tests/test_group_integrity_gate.py``.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys

__all__ = ["RIGID_M", "SEATED", "LINES", "HARD", "Products", "load", "card",
           "card_lines"]

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.join(_HERE, "..", "..", "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from drawn_observer import RIGID_M, zero_of  # noqa: E402  (review §4.4 G2's bar)

#: ``group_write._SEATED``: the record classes G4 writes at one zero
SEATED = frozenset({"building", "isolated"})
LINES = ("G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8")
_PICKED = ("/ground", "/agree")
HARD = frozenset(LINES) - {"G6"}
_BREAKS = (0.1, 0.5)
_STEP_RE = re.compile(r"\[groups\] g(\d+) root pid (\d+): steps (.*)$")
_NODE_RE = re.compile(r"(\w+) (\d+) (\S+) ([+-][\d.]+)")
_G4_RE = re.compile(r"G4 \S+ g(\d+) at ")


def _storey_m() -> float:
    """``[building_pad] low_level_min_step_m`` (one storey, RULINGS 12-07a (2))."""
    from auto_patch_v2.law import Law
    return float(Law.load().tables.structures.building_pad.low_level_min_step_m)


def _tile_name(lat: int, lon: int) -> str:
    return f"{int(lat):+03d}{int(lon):+04d}"


class Products:
    """One airport's build products: the rebake plan, and per tile its
    placement plan and verify-log step lines."""

    def __init__(self, icao: str, rebake: dict, placements: dict, logs: dict):
        self.icao = icao
        self.rebake = rebake
        self.placements = placements    # {tile: placement plan}
        self.logs = logs                # {tile: [line]}
        o = rebake.get("origin_tile") or (None, None)
        self.origin = _tile_name(*o) if o[0] is not None else None

    def row_id(self, tile: str, index: int) -> str:
        """The plan's member id of a tile's placement row (rows of a tile
        other than the plan's origin carry ``@<tile>``)."""
        return f"dsf:obj{index}" + ("" if tile == self.origin else f"@{tile}")


def _json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load(icao: str, dirs: list) -> Products:
    rebake, placements, logs = None, {}, {}
    for d in dirs:
        tile = os.path.basename(os.path.normpath(d))
        rp = os.path.join(d, f"o4_v2_rebake_{icao}.json")
        if rebake is None and os.path.isfile(rp):
            rebake = _json(rp)
        pp = os.path.join(d, f"o4_v2_placement_{icao}.json")
        if os.path.isfile(pp):
            q = _json(pp)
            # the plan's own DSF names its tile (a replay folder does not)
            dsf = os.path.splitext(os.path.basename(str(q.get("dsf_path") or "")))[0]
            tile = dsf if re.fullmatch(r"[+-]\d{2}[+-]\d{3}", dsf) else tile
            placements[tile] = q
        lp = os.path.join(d, "auto_patch_verify_debug.log")
        if os.path.isfile(lp):
            with open(lp, encoding="utf-8", errors="replace") as fh:
                logs[tile] = [ln for ln in fh if f"[{icao}] [groups] g" in ln]
    if rebake is None:
        raise SystemExit(f"group_integrity: no o4_v2_rebake_{icao}.json in {dirs}")
    return Products(icao, rebake, placements, logs)


# -- the plan's relations ----------------------------------------------------

def _seated(rebake: dict) -> list:
    return [g for g in rebake.get("groups", ())
            if g.get("cls") in SEATED and (g.get("seat") or {}).get("z0") is not None]


def _group_rows(pr: Products) -> list:
    """``[(gid, row, block, displacement, want, member)]`` for every group
    row whose family the plan names; ``want = z0 + offset_m``."""
    um = {m["id"]: u for u in pr.rebake.get("units", ()) for m in u.get("members", ())}
    out = []
    for g in _seated(pr.rebake):
        z0 = float(g["seat"]["z0"])
        for m in g.get("members", ()):
            u = um.get(m["row"])
            if u is None:
                continue
            land = float(u["anchor_z"]) + float(u.get("agl_m") or 0.0)
            want = z0 + float(m.get("offset_m") or 0.0)
            out.append((int(g["gid"]), m["row"], str(m.get("block") or u["id"]),
                        want - land, want, m))
    return out


# -- the lines ---------------------------------------------------------------

def _g0(pr: Products) -> dict:
    c = pr.rebake.get("counts") or {}
    pg = {int(p): int(g) for p, g in pr.rebake.get("footprint_groups") or ()}
    worst = (0, 0, "")
    for u in pr.rebake.get("units", ()):
        ps = [int(p[0]) for m in u.get("members", ()) for p in m.get("parts", ())]
        if len(ps) > worst[1]:
            worst = (len({pg.get(p, -1 - p) for p in ps}), len(ps), u["id"])
    info = {"largest_family": {"unit": worst[2], "parts": worst[1], "groups": worst[0]}}
    if "undrawn_rows" in c or "unlabelled_parts" in c:
        n = int(c.get("undrawn_rows", 0)) + int(c.get("unlabelled_parts", 0))
        return {"n": n, "measured": True, "undrawn_rows": c.get("undrawn_rows", 0),
                "unlabelled_parts": c.get("unlabelled_parts", 0), **info}
    bak = sorted(m["id"] for u in pr.rebake.get("units", ()) for m in u.get("members", ())
                 if str(m.get("authored_path", "")).lower().endswith(".anchor_bak"))
    return {"n": len(bak), "measured": "proxy", "backup_rows": len(bak),
            "rows": bak[:10], **info}


def _g1(rows: list, storey: float) -> dict:
    by = collections.defaultdict(list)
    for gid, row, block, dz, _w, _m in rows:
        by[block].append((dz, gid, row))
    spread = {b: max(v)[0] - min(v)[0] for b, v in by.items() if len(v) > 1}
    bad = sorted(((s, b) for b, s in spread.items() if s > RIGID_M), reverse=True)
    over = {f"over_{t}": sum(1 for s, _b in bad if s > t) for t in (*_BREAKS, storey)}
    worst = [{"block": b, "spread_m": round(s, 3), "groups": len({g for _d, g, _r in by[b]}),
              "lo_hi": [min(by[b])[2], max(by[b])[2]]} for s, b in bad[:10]]
    return {"n": len(bad), "measured": True, "blocks": len(by), **over, "worst": worst}


def _g2_g3(pr: Products, rows: list) -> tuple:
    want = collections.defaultdict(dict)        # row -> {gid: want}
    for gid, row, _b, _dz, w, m in rows:
        # a free-standing structure row is the bridge code's (RULINGS
        # 2026-12-18a B4, relation ``structure``): no G4 row of its group
        if m.get("relation") != "structure":
            want[row][gid] = w
    res, rows3, bodies3, why3 = [], [], 0, collections.Counter()
    tiles: dict = collections.defaultdict(lambda: collections.defaultdict(lambda: [0.0, 0]))
    for tile, q in sorted(pr.placements.items()):
        for s in q.get("msl_seats", ()):
            rid = pr.row_id(tile, int(s["index"]))
            if s.get("why") == "group" and want.get(rid):
                d = max(abs(float(s["elevation"]) - x) for x in want[rid].values())
                res.append((d, rid))
                for g in want[rid]:
                    t = tiles[g][tile]
                    t[0] = max(t[0], d)
        for sp in q.get("splits", ()):
            rid = pr.row_id(tile, int(sp["placement"]["index"]))
            if rid not in want:
                continue
            g4 = 0
            for b in sp.get("bodies", ()):
                m = _G4_RE.match(str(b.get("anchor_reason", "")))
                if not m:
                    continue
                g4 += 1
                z, w = zero_of(b), want[rid].get(int(m.group(1)))
                if z is not None and w is not None:
                    res.append((abs(z - w), f"{rid}:{b.get('body_id')}"))
                    t = tiles[int(m.group(1))][tile]
                    t[0] = max(t[0], abs(z - w))
            if not g4:
                for g in want[rid]:
                    tiles[g][tile][1] += 1
                rows3.append(rid)
                bodies3 += len(sp.get("bodies", ()))
                for b in sp.get("bodies", ()):
                    why3[re.split(r"[:(0-9]", str(b.get("anchor_reason", "")), maxsplit=1)[0]
                         .strip()] += 1
    bad = sorted((r for r in res if r[0] > RIGID_M), reverse=True)
    g2 = {"n": len(bad), "measured": True, "written": len(res),
          "worst": [{"row": k, "dz_m": round(v, 3)} for v, k in bad[:10]]}
    g3 = {"n": len(rows3), "measured": True, "bodies": bodies3,
          "by_seat": dict(why3.most_common(8)), "rows": rows3[:10]}
    span = {g: t for g, t in tiles.items() if len(t) > 1}
    bad8 = [{"gid": g, "tiles": {k: {"max_dz_m": round(v[0], 3), "chain_rows": v[1]}
                                 for k, v in sorted(t.items())}}
            for g, t in sorted(span.items())
            if any(v[1] for v in t.values()) or any(v[0] > RIGID_M for v in t.values())]
    g8 = {"n": len(bad8), "measured": len(pr.placements) > 1, "spanning": len(span),
          "worst": bad8[:10]}
    return g2, g3, g8


def _g4(pr: Products) -> dict:
    if "joints" not in pr.rebake:
        cuts = collections.Counter()
        for q in pr.placements.values():
            for k, v in ((q.get("object_defs") or {}).get("cut") or {}).items():
                cuts[k] += int(v)
        return {"n": None, "measured": False, "why": "plan predates joints",
                "object_def_cuts": dict(cuts)}
    unjoint = [c for q in pr.placements.values()
               for c in (q.get("object_defs") or {}).get("cuts", ()) if not c.get("joint")]
    steps = [j for j in pr.rebake["joints"]
             if j.get("continuous") and abs(float(j.get("end_step_m") or 0.0)) > 0.05]
    return {"n": len(unjoint) + len(steps), "measured": True,
            "cuts_without_joint": len(unjoint), "continuous_steps": len(steps)}


def _bounded(dz: float, m: dict, storey: float) -> "str | None":
    """Why group row ``m`` (displacement ``dz``) fails the storey bound
    (module doc, G5; RULINGS 2026-12-18b (6) as the master applies it,
    (i)), else ``None``.  The group's SEAT is a witness: a decided row that
    moves with its group's seat holds; an UNDECIDED row (``authored`` /
    ``none``) fails only where its group's seat moved it over a storey
    (``dz`` less its ``excess_m``); a step neither the ground picked nor
    the files' rule witnessed fails where it stands over a storey off the
    pack's own relation (``excess_m``).  An older plan's row (no
    provenance) is bounded whole."""
    p, ex = m.get("provenance"), m.get("excess_m")
    if p is None:
        return "unwitnessed" if abs(dz) > storey else None
    p = str(p)
    if p == "none" or p.startswith("authored"):
        seat = dz - float(ex or 0.0)
        return "undecided" if abs(seat) > storey else None
    if p == "root" or p.endswith(_PICKED):
        return None
    return "unwitnessed" if ex is not None and abs(float(ex)) > storey else None


def _g5(rows: list, storey: float) -> dict:
    why = [(_bounded(dz, m, storey), abs(dz), row, gid) for gid, row, _b, dz, _w, m in rows]
    bad = sorted(((d, r, g, w) for w, d, r, g in why if w), reverse=True)
    held = sum(1 for _g, _r, _b, _dz, _w, m in rows
               if m.get("excess_m") is not None and abs(float(m["excess_m"])) > storey
               and not str(m.get("provenance", "")).startswith("authored"))
    return {"n": len(bad), "measured": True, "rows": len(rows),
            "over_0.5": sum(1 for r in rows if abs(r[3]) > 0.5),
            "over_2_storeys": sum(1 for d, *_x in bad if d > 2 * storey),
            "by_why": dict(collections.Counter(w for *_x, w in bad)),
            "held_file_steps": held,
            "worst": [{"row": r, "gid": g, "dz_m": round(d, 2), "why": w}
                      for d, r, g, w in bad[:10]]}


def _g6(pr: Products) -> dict:
    mems = [(m, g["gid"]) for g in _seated(pr.rebake) for m in g.get("members", ())]
    if any("provenance" in m for m, _g in mems):
        prov = [f"g{g} {m['row']} {m['provenance']}" for m, g in mems
                if m.get("provenance") == "none" or str(m.get("provenance")).startswith("authored")]
        return {"n": len(prov), "measured": True, "listed": prov[:20]}
    last = {}
    for lines in pr.logs.values():
        for ln in lines:
            m = _STEP_RE.search(ln.rstrip())
            if m:
                last[int(m.group(1))] = m.group(3)
    nodes = [f"g{gid} {k} {n}" for gid, steps in sorted(last.items())
             for k, n, rule, _s in _NODE_RE.findall(steps) if rule == "none"]
    return {"n": len(nodes), "measured": "log" if last else False, "listed": nodes[:20]}


def _g7(pr: Products, storey: float) -> dict:
    cc = pr.rebake.get("contact_closure")
    if cc is None:
        return {"n": None, "measured": False, "why": "plan predates contact closure"}
    bad = [p for p in cc if abs(float(p.get("gap_m") or 0.0)) > storey]
    return {"n": len(bad), "measured": True, "pairs": len(cc), "worst": bad[:10]}


def card(pr: Products, storey: "float | None" = None) -> dict:
    storey = _storey_m() if storey is None else float(storey)
    rows = _group_rows(pr)
    g2, g3, g8 = _g2_g3(pr, rows)
    lines = {"G0": _g0(pr), "G1": _g1(rows, storey), "G2": g2, "G3": g3,
             "G4": _g4(pr), "G5": _g5(rows, storey), "G6": _g6(pr), "G7": _g7(pr, storey),
             "G8": g8}
    fail = [k for k in LINES if k in HARD and lines[k]["measured"] and lines[k]["n"]]
    return {"icao": pr.icao, "storey_m": storey, "rigid_m": RIGID_M,
            "plan_version": pr.rebake.get("version"), "tiles": sorted(pr.placements),
            "lines": lines, "fail": fail, "verdict": "FAIL" if fail else "PASS"}


def card_lines(c: dict) -> list:
    out = [f"group integrity {c['icao']}  (plan v{c['plan_version']}, tiles "
           f"{', '.join(c['tiles']) or '-'}; rigid {c['rigid_m']} m, storey {c['storey_m']} m)"]
    for k in LINES:
        ln = c["lines"][k]
        tag = ("NOT MEASURED" if ln["measured"] is False else
               "LISTED" if k not in HARD else ("FAIL" if ln["n"] else "ok"))
        how = {"proxy": "(proxy) ", "log": "(log) "}.get(ln["measured"], "")
        extra = {a: b for a, b in ln.items()
                 if a not in ("n", "measured", "worst", "rows", "listed")}
        out.append(f"  {k}  {tag:12s} n={ln['n']}  {how}{json.dumps(extra, sort_keys=True)}")
        out.extend(f"        {w}" for w in (ln.get("worst") or ln.get("listed") or ())[:5])
    out.append(f"  verdict {c['verdict']}" + (f"  ({', '.join(c['fail'])})" if c["fail"] else ""))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="group-integrity products gate (review §6)")
    ap.add_argument("icao")
    ap.add_argument("dirs", nargs="+", help="each tile's Patches/<10x10>/<tile> folder")
    ap.add_argument("--json", help="write the card here")
    a = ap.parse_args(argv)
    c = card(load(a.icao.upper(), a.dirs))
    print("\n".join(card_lines(c)))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(c, fh, indent=1, sort_keys=True)
    return 1 if c["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())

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
  by more than :data:`RIGID_M` on any tile (master 2026-12-18: a group
  across a tile boundary seats identically on both tiles; never loosened),
  or with any of its rows left to the per-body chain on a tile (that tile
  seats them by its own mesh).
* ``G9`` the build's own check (RULINGS 2026-12-18b (4)) -- the groups a
  tile's G4 write failed and the build left as authored
  (``airport/group_integrity``; a strict build raises instead).
* ``G10`` no connection of the author's opened (owner RULINGS 2026-12-22b to
  22f) -- a pack that ships its ground: every link the build found between two
  placed models (the patch sidecar's ``authored_ground.links``) whose two sides
  no longer stand as he set them, by more than :data:`LINK_M`; every model
  whose own rows stand at two offsets; every ramp of his steeper than its
  ``cap``.  A ``joint`` (two that touch on ground a storey apart, in a pack that
  states no height) is meant to part and is counted, never open.  A model's
  seat is the row's as written (the tile's placement plan),
  else as the rebake plan states it; one the plan leaves over the ground stands
  on OUR SOLVED ground at its origin.  Runs on a replay's ``--emit`` folder.
* ``G11`` feet (LISTED) -- the same models' lowest points over our ground as
  the patch draws it (the solved map where it draws none: a retaining wall's
  foot lies in the strip the emit closes, #2356), less what they stood over his: over
  :data:`FOOT_M`, floating and sunk.  Where he shaped none the model is counted ``not_read``.
  A low model that follows the ground (the sidecar's ``lying``, counted ``along``) is
  read in every 2 m of it, and listed where it is farthest off.

    venv/bin/python tools/harness/group_integrity.py ICAO DIR [DIR ...] [--json OUT]

DIR is a tile's ``Patches/<10x10>/<tile>`` folder (every tile of the
airport for a cross-tile pack), or a replay's ``--emit`` folder.
Twin ``tests/test_group_integrity_gate.py``.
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
for _p in (_HERE, os.path.join(_HERE, ".."), os.path.join(_HERE, "..", "..", "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from auto_patch_v2.airport import group_integrity as _gi  # noqa: E402  (the build's own check)
from auto_patch_v2.airport.group_integrity import RIGID_M  # noqa: E402

#: ``group_write._SEATED``: the record classes G4 writes at one zero
from auto_patch_v2.airport.group_write import _SEATED as SEATED  # noqa: E402
from drawn_observer import zero_of  # noqa: E402

LINES = ("G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9",
         "G10", "G11")
HARD = frozenset(LINES) - {"G6", "G11"}
#: how far a link of his may open, and a foot stand off our ground (m)
LINK_M, FOOT_M = 0.05, 0.3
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

    def __init__(self, icao: str, rebake: dict, placements: dict, logs: dict,
                 authored: "dict | None" = None):
        self.icao = icao
        self.rebake = rebake
        self.placements = placements    # {tile: placement plan}
        self.logs = logs                # {tile: [line]}
        self.authored = authored        # the patch sidecar's ``authored_ground``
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
    rebake, placements, logs, authored = None, {}, {}, None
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
        ap = os.path.join(d, f"{icao}_auto.patch.osm.axes.json")
        if authored is None and os.path.isfile(ap):
            authored = _json(ap).get("authored_ground")
            if authored and os.path.isfile(ap[:-len(".axes.json")]):
                authored = _drawn_feet(authored, ap[:-len(".axes.json")])
        lp = os.path.join(d, "auto_patch_verify_debug.log")
        if os.path.isfile(lp):
            with open(lp, encoding="utf-8", errors="replace") as fh:
                logs[tile] = [ln for ln in fh if f"[{icao}] [groups] g" in ln]
    if rebake is None:
        raise SystemExit(f"group_integrity: no o4_v2_rebake_{icao}.json in {dirs}")
    return Products(icao, rebake, placements, logs, authored)


def _drawn_feet(authored: dict, patch: str) -> dict:
    """``authored`` with each model's ``ours`` read on the faces of ``patch``
    (a foot on none of them, or a sidecar without the feet's places: as the
    sidecar has it)."""
    fields = authored.get("model_fields", ())
    if "foot_ll" not in fields or not authored["models"]:
        return authored
    import numpy as np
    import shapely
    from auto_patch_v2.geom.authored_ground import on_triangles
    from road_course_profile import patch_surface
    at, ours = fields.index("foot_ll"), fields.index("ours")
    ll = [tuple(m[at][::-1]) for m in authored["models"]]
    crs = f"+proj=aeqd +lon_0={ll[0][0]} +lat_0={ll[0][1]}"
    tris, tree = patch_surface(patch, crs, ll)
    if not tris:
        return authored
    from pyproj import Transformer
    xy = np.array(Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(
        *np.array(ll).T)).T
    on = np.unique(tree.query(shapely.points(xy), predicate="intersects")[0])
    z = on_triangles(np.array([np.c_[c, h] for _t0, c, h in tris], float), xy[on])
    models = [list(m) for m in authored["models"]]
    for i, h in zip(on.tolist(), z.tolist(), strict=True):
        models[i][ours] = round(h, 3)
    return {**authored, "models": models}


# -- the plan's relations ----------------------------------------------------

def _seated(rebake: dict) -> list:
    return _gi._seated(rebake.get("groups", ()))


def _group_rows(pr: Products) -> list:
    """The plan's group rows (``group_integrity.group_rows``)."""
    return _gi.group_rows(pr.rebake.get("groups", ()), pr.rebake.get("units", ()))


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


def _g2_g3(pr: Products, rows: list) -> tuple:
    want = collections.defaultdict(dict)        # row -> {gid: want}
    for gid, row, _b, _dz, w, _m in rows:
        want[row][gid] = w
    from auto_patch_v2.airport.structure_rows import owned_rows
    owned = owned_rows(pr.rebake.get("groups", ()), pr.rebake.get("authored_seats"))
    res, rows3, bodies3, why3 = [], [], 0, collections.Counter()
    tiles: dict = collections.defaultdict(lambda: collections.defaultdict(lambda: [0.0, 0]))
    for tile, q in sorted(pr.placements.items()):
        for s in q.get("msl_seats", ()):
            rid = pr.row_id(tile, int(s["index"]))
            if s.get("why") == "group" and want.get(rid):
                off = {g: abs(float(s["elevation"]) - x) for g, x in want[rid].items()}
                res.append((max(off.values()), rid))
                for g, d in off.items():
                    # G8 reads each group's OWN offset: a row G4 wrote ONE
                    # row where its groups agree within I3's bar is that
                    # row's G2, never the spanning group's disagreement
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
            if not g4 and _gi.torn(rows, [(rid, "chain")], owned):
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


def _g9(pr: Products) -> dict:
    """G9: the groups the build's OWN check held as authored (each tile's
    placement plan ``group_integrity``, ``airport/group_integrity.hold``)."""
    cards = {t: q.get("group_integrity") for t, q in pr.placements.items()}
    if not any(cards.values()):
        return {"n": None, "measured": False, "why": "plan predates the build's check"}
    held = sorted({g for c in cards.values() if c for g in c.get("failed", ())})
    return {"n": len(held), "measured": True,
            "worst": [{"tile": t, "verdict": c["verdict"], "failed": c["failed"][:10]}
                      for t, c in sorted(cards.items()) if c and c.get("failed")]}


def _authored_seats(pr: Products) -> list:
    """Per model of the sidecar the heights its rows' origins stand at."""
    at: dict = {}
    for dsf, d in pr.rebake["authored_ground"]["dsfs"].items():
        at[dsf] = ([(a, b, s) for a, b, s in d["runs"]], {int(r): h for r, h in d["joined"]})
        q = pr.placements.get(os.path.splitext(os.path.basename(dsf))[0])
        if q is not None:           # (as the tile's DSF was written)
            at[dsf][1].update({int(m["index"]): float(m["elevation"]) for m in q["msl_seats"]})
    out = []
    for m in _models(pr):
        runs, by = at.get(m["dsf"], ((), {}))
        base = m["z"] if m["agl"] is None else (m["ours_at_zero"] or 0.0) + m["agl"]
        out.append([by[r] if r in by else base + next(
            (s for a, b, s in runs if a <= r <= b), 0.0) for r in m["rows"]])
    return out


def _models(pr: Products) -> list:
    a = pr.authored
    return [dict(zip(a["model_fields"], m, strict=True)) for m in a["models"]]


def _g10_g11(pr: Products) -> tuple:
    """G10 the author's connections, G11 his models' feet (module doc)."""
    if not pr.rebake.get("authored_ground"):
        no = {"n": None, "measured": False, "why": "the pack ships no ground of its own"}
        return no, no
    if "models" not in (pr.authored or {}):
        raise SystemExit("group_integrity: the patch sidecar records no link of the author's")
    models, seats = _models(pr), _authored_seats(pr)
    moved = [s[0] - m["z"] for m, s in zip(models, seats, strict=True)]
    open_, joints = [], 0
    for t in pr.authored["links"]:
        k = dict(zip(pr.authored["link_fields"], t, strict=True))
        if k["kind"] == "joint":
            joints += 1
            continue
        gap = moved[k["a"]] - moved[k["b"]] + k.get("bend_a", 0.0) - k.get("bend_b", 0.0)
        if abs(gap) > LINK_M:
            open_.append({"gap_m": round(gap, 3), "a": models[k["a"]]["name"],
                          "b": models[k["b"]]["name"], "kind": k["kind"],
                          "at": f"{k['lat']:.6f},{k['lon']:.6f}"})
    split = [{"gap_m": round(max(s) - min(s), 3), "model": m["name"],
              "at": f"{m['lat']},{m['lon']}"}
             for m, s in zip(models, seats, strict=True) if max(s) - min(s) > LINK_M]
    steep = [r for r in pr.authored["ramps"] if "cap" in r and r["length"] > 0.0
             and abs(r["grade"] + r["moved"] / r["length"]) > r["cap"] + LINK_M / r["length"]]
    bad = sorted(open_ + split, key=lambda w: -abs(w["gap_m"]))
    # (a kerb that follows the ground: where along it is farthest off)
    along = {q["models"][0]: max(q["cells"], key=lambda c: abs(c[2]))
             for q in pr.authored.get("lying", ())}
    foot = [(round(along[k][2], 2), m["name"], "{},{}".format(*along[k])) if k in along else
            (round(s[0] + m["foot"] - m["ours"] - m["over_his"], 2), m["name"],
             f"{m['lat']},{m['lon']}") for k, (m, s) in enumerate(zip(models, seats, strict=True))
            if k in along or None not in (m["ours"], m["over_his"])]
    off = sorted((f for f in foot if abs(f[0]) > FOOT_M), key=lambda f: -abs(f[0]))
    return ({"n": len(open_) + len(split) + len(steep), "measured": True,
             "links": len(pr.authored["links"]), "joints": joints,
             "open": len(open_), "split_models": len(split),
             "ramps": sum("cap" in r for r in pr.authored["ramps"]), "steep": len(steep),
             "height_unknown": len(pr.authored["height_unknown"]), "worst": bad + steep},
            {"n": len(off), "measured": True, "feet": len(foot),
             "not_read": len(models) - len(foot),
             "floating": sum(f[0] > 0 for f in off), "sunk": sum(f[0] < 0 for f in off),
             "along": len(along), "listed": off})


def card(pr: Products, storey: "float | None" = None) -> dict:
    storey = _storey_m() if storey is None else float(storey)
    rows = _group_rows(pr)
    g2, g3, g8 = _g2_g3(pr, rows)
    g10, g11 = _g10_g11(pr)
    lines = {"G0": _g0(pr), "G1": _gi.g1(rows, storey), "G2": g2, "G3": g3,
             "G4": _g4(pr), "G5": _gi.g5(rows, storey), "G6": _g6(pr), "G7": _g7(pr, storey),
             "G8": g8, "G9": _g9(pr), "G10": g10, "G11": g11}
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
    # the console is UTF-8 before anything prints (#171, #125): a library
    # with a CLI pins in its entry.  Twin: tests/test_console_encoding.py
    import O4_Console_Encoding as _o4console
    _o4console.configure_console_streams()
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

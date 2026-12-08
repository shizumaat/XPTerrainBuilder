#!/usr/bin/env python3
"""THE RECORD CARD: an R2 seat judged off the rebake plan's group records
and the graded surface alone (review ``beta12-r2-review-20261207`` §5;
RULINGS 2026-12-07h).

Until G4 writes rows at the published zero the object stage seats rigid
groups through its own chain, so a record-seated group is judged on its
RECORD -- ``groups`` of ``o4_v2_rebake_<ICAO>.json`` -- read on
``<ICAO>.graded.json``; no placement plan is needed.

* ``R_door`` -- ``z0 + door.y - S`` at the record's door cells: the share
  within 0.05 m, p95 and worst; fails over 0.5 m (12-07a (7) reach).
* ``R_contact`` -- the MEDIAN ``z0 + y - S`` over the record's own contact
  samples (``contacts``; RULINGS 2026-12-08b (3), their spread reported): bar 0.05 m on pavement roles, 0.5 m elsewhere; ``+``
  floats, ``-`` buried.  Judged where the seat reads them (every source
  but ``airside``, ``held`` and ``groundside``).  No piece rides a
  carrier (RULINGS 2026-12-08p: a separate piece stands on its own ground).
* ``ground`` -- the 12-08p bar, "nothing floating or buried": every
  contact sample and post bottom (``contacts``, ``posts``) ``z0 + y - S``
  against its own face's bar (pavement 0.05 m, else 0.5 m); a record is
  FLOATING with one over ``+bar``, BURIED with one under ``-bar`` (both
  can hold: a rigid base on ground it does not fit, the G3 pad's work).
* ``unseated`` -- a non-excepted record with no seat (bar 0).
* ``held_off`` -- a level over a pad standing a storey or more off
  ``z0 + y_k``: ``D - (z0 + y_k)``, table "pad not yet at the building's
  level (G3)"; reported, not judged (§5, §7).
* classes and seats by source.

``--against`` takes a control: a record card (``R_contact``) or a
placement scorecard (``card.json``, its ``O6_foot_residual``; bodies'
contact cells against the surface are frame-free).  Joined by record id,
then by place within 30 m; ``unit:N`` keys only by place.  A judged
``R_contact`` worse than the control by more than its bar is WORSE.
Against a record card the MOVERS are read too (riders review §6 B1): each
record's ``z0`` against the control card's ``z0``, joined the same way --
never against the record's own pre-solve ``z0_est``.

    venv/bin/python tools/harness/record_card.py ICAO DIR [--against CTL]
        [--site NAME=LAT,LON[,R]] [--json OUT]

Nothing here names a pack, an object or an airport.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src"))

__all__ = ["record_card", "worse", "movers", "card_text"]

#: the visibility bars (``drawn_observer``'s)
PAVE_M, GROUND_M = 0.05, 0.5
#: a door gap over this fails (12-07a (7) reach)
DOOR_FAIL_M = 0.5
#: a level a storey off its pad is ``held_off`` (§4 storey)
STOREY_M = 3.0
#: join radius to the control (``drawn_observer.JOIN_M``)
JOIN_M = 30.0
_MLAT = 111132.0
#: seats whose zero is not read off the contact samples (a door, a pad)
_NOT_CONTACT = ("airside", "held", "groundside")


def _gaps(cells, z, surface):
    out = []
    for c in cells or ():
        g = surface(float(c[0]), float(c[1]))
        if g is not None and not math.isnan(g):
            out.append((z - g, float(c[0]), float(c[1])))
    return out


def _door(rec, z0, surface):
    dl = rec.get("door_line")
    if not dl or not rec.get("door_cells"):
        return None
    gs = [g for g, _a, _b in _gaps(rec["door_cells"], z0 + float(dl["y"]), surface)]
    if not gs:
        return None
    ab = sorted(abs(g) for g in gs)
    return {"within": round(sum(a <= PAVE_M for a in ab) / len(ab), 3),
            "p95": round(ab[min(len(ab) - 1, int(0.95 * len(ab)))], 3),
            "v": round(max(gs, key=abs), 3), "cells": len(gs), "y": dl["y"]}


def _contact(rec, z0, surface, role, pavement):
    """The MEDIAN ``z0 + y - S`` over the contact samples (RULINGS
    2026-12-08b (3): the seat is gated, the spread under a rigid base is the
    G3 ground condition, reported), its bar by the samples' majority face
    (pavement 0.05 m, else 0.5 m)."""
    gaps, paved = [], 0
    for c in rec.get("contacts") or ():
        g = surface(float(c[0]), float(c[1]))
        if g is None or math.isnan(g):
            continue
        gaps.append(z0 + float(c[2]) - g)
        paved += role(float(c[0]), float(c[1])) in pavement
    if not gaps:
        return None
    bar = PAVE_M if 2 * paved > len(gaps) else GROUND_M
    return {"v": round(statistics.median(gaps), 3), "bar": bar,
            "spread": round(max(gaps) - min(gaps), 3)}


def _ground(rec, z0, surface, role, pavement):
    """The 12-08p ground condition (module doc ``ground``): the worst float
    and bury over the contact samples and post bottoms, each against its
    own face's bar, and how many samples are past it."""
    worst_up = worst_down = 0.0
    n = n_up = n_down = 0
    for c in [*(rec.get("contacts") or ()), *(rec.get("posts") or ())]:
        g = surface(float(c[0]), float(c[1]))
        if g is None or math.isnan(g):
            continue
        gap = z0 + float(c[2]) - g
        bar = PAVE_M if role(float(c[0]), float(c[1])) in pavement else GROUND_M
        n += 1
        n_up += gap > bar
        n_down += gap < -bar
        worst_up, worst_down = max(worst_up, gap - bar), min(worst_down, gap + bar)
    if not n:
        return None
    return {"n": n, "floating": n_up, "buried": n_down, "up": round(worst_up, 3),
            "down": round(worst_down, 3)}


def _held_off(rec, z0, surface, role, pads):
    out = []
    for lv in rec.get("levels") or ():
        at = lv.get("at")
        if not at or role(float(at[0]), float(at[1])) not in pads:
            continue
        d = surface(float(at[0]), float(at[1]))
        if d is None or math.isnan(d):
            continue
        off = d - (z0 + float(lv["y"]))
        if abs(off) >= STOREY_M:
            out.append({"kind": lv["kind"], "y": lv["y"], "off": round(off, 3),
                        "lat": at[0], "lon": at[1]})
    return out


def _pts(rec) -> list:
    """The places a site may name the record by: its place, its door
    line's and every fourth door cell and contact sample."""
    dl = rec.get("door_line") or {}
    got = [rec.get("at"), dl.get("at")] + list(rec.get("door_cells") or ())[::4]
    got += [c[:2] for c in list(rec.get("contacts") or ())[::4]]
    return [[float(p[0]), float(p[1])] for p in got if p]


def _sets(law):
    from auto_patch_v2.law import tables as T
    pads = {r for r in law.tables.precedence.roles if T.is_rigid_role(law, r)}
    return pads, set(T.pavement_roles(law)) | pads


def record_card(rebake: dict, surface, role, *, law=None) -> dict:
    """The card over the plan's ``groups``.  ``surface(lat, lon)`` -> the
    graded height or ``None``; ``role(lat, lon)`` -> the face role."""
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.group_record import EXCEPTED
    pads, pavement = _sets(law or Law.load())
    recs = {int(r["gid"]): r for r in rebake.get("groups") or ()}
    seat = {g: (r.get("seat") or {}) for g, r in recs.items()}
    rows, held, unseated = {}, [], []
    classes = collections.Counter(r["cls"] for r in recs.values())
    sources = collections.Counter()
    for gid, rec in sorted(recs.items()):
        if rec["cls"] in EXCEPTED and rec["cls"] != "isolated":   # isolated: own seat
            sources["excepted"] += 1
            continue
        z0, src = seat[gid].get("z0"), seat[gid].get("source")
        at = rec.get("at") or [None, None]
        if z0 is None:
            unseated.append(f"g{gid}")
            sources["unseated"] += 1
            continue
        sources[src] += 1
        row = {"cls": rec["cls"], "source": src, "z0": z0, "lat": at[0], "lon": at[1],
               "door": _door(rec, z0, surface),
               "contact": _contact(rec, z0, surface, role, pavement),
               "ground": _ground(rec, z0, surface, role, pavement),
               "judged": src not in _NOT_CONTACT,
               "pts": _pts(rec)}
        rows[f"g{gid}"] = row
        held += [{"group": f"g{gid}", **h} for h in _held_off(rec, z0, surface, role, pads)]
    fail = {"R_door": sorted(k for k, r in rows.items()
                             if r["door"] and abs(r["door"]["v"]) > DOOR_FAIL_M),
            "R_contact": sorted(k for k, r in rows.items() if r["judged"] and r["contact"]
                                and abs(r["contact"]["v"]) > r["contact"]["bar"])}
    gr = [r["ground"] for r in rows.values() if r["ground"]]
    ground = {"judged": len(gr), "floating": sum(1 for g in gr if g["floating"]),
              "buried": sum(1 for g in gr if g["buried"]),
              "either": sum(1 for g in gr if g["floating"] or g["buried"])}
    return {"icao": rebake.get("icao"), "records": len(recs), "classes": dict(classes),
            "ground": ground,
            "sources": dict(sources), "unseated": unseated, "rows": rows,
            "failing": fail, "held_off": held}


# -- the control ----------------------------------------------------------------

def _metres(a, b) -> float:
    kx = _MLAT * math.cos(math.radians(a[0]))
    return math.hypot((a[1] - b[1]) * kx, (a[0] - b[0]) * _MLAT)


def _control_rows(base: dict) -> dict:
    """``{key: (v, (lat, lon))}`` off a record card or a placement card."""
    if "rows" in base:
        return {k: (r["contact"]["v"], (r["lat"], r["lon"]))
                for k, r in base["rows"].items() if r.get("contact") and r["lat"] is not None}
    o6 = (base.get("scorecard") or base)["lines"]["O6_foot_residual"]["values"]
    return {k: (r["v"], (r["lat"], r["lon"])) for k, r in o6.items()}


def _joined(card: dict, was: dict):
    """``(key, row, control value or None)`` of every card row with a
    place: the control's row of its key, else the nearest within
    :data:`JOIN_M`."""
    for k, r in sorted(card["rows"].items()):
        if r["lat"] is None:
            continue
        hit = was.get(k)
        if hit is None:
            near = [(_metres((r["lat"], r["lon"]), p), v) for kk, (v, p) in was.items()]
            near = [n for n in near if n[0] <= JOIN_M]
            hit = (min(near)[1], None) if near else None
        yield k, r, None if hit is None else hit[0]


def movers(card: dict, base: dict) -> list:
    """B1: every record's ``z0`` against the control record card's
    (``[(key, cls, source, was, now, d, lat, lon)]``, largest first);
    ``[]`` against a placement card (no record ``z0``)."""
    if "rows" not in base:
        return []
    was = {k: (r["z0"], (r["lat"], r["lon"])) for k, r in base["rows"].items()
           if r.get("z0") is not None and r["lat"] is not None}
    out = [(k, r["cls"], r["source"], b, r["z0"], round(r["z0"] - b, 3), r["lat"], r["lon"])
           for k, r, b in _joined(card, was) if b is not None]
    return sorted(out, key=lambda m: -abs(m[5]))


def worse(card: dict, base: dict) -> list:
    """Every judged ``R_contact`` worse than its control by more than its
    bar; a record the control lacks is compared to its bar."""
    out = []
    for k, r, b in _joined(card, _control_rows(base)):
        c = r["contact"]
        if not (r["judged"] and c):
            continue
        ref = abs(b) if b is not None else c["bar"]
        if abs(c["v"]) > ref + c["bar"] + 1e-9:
            out.append(f"R_contact {k} {r['cls']}/{r['source']} @{r['lat']},{r['lon']}: "
                       f"{'new' if b is None else b} -> {c['v']}")
    return out


# -- printing ------------------------------------------------------------------

def _row_text(k, r) -> str:
    d, c = r["door"], r["contact"]
    return (f"{k:8s} {r['cls']:14s} {str(r['source']):10s} z0 {r['z0']:9.3f}"
            + (f"  door y{d['y']:+.2f} {d['v']:+.3f} ({d['within']:.0%} in, p95 {d['p95']})"
               if d else "")
            + (f"  contact {c['v']:+.3f}/{c['bar']}" if c else "")
            + f"  @{r['lat']},{r['lon']}")


def _near(card, lat, lon, rad):
    got = [(min(_metres((lat, lon), p) for p in r["pts"]), k)
           for k, r in card["rows"].items() if r["pts"]]
    return [k for m, k in sorted(got) if m <= rad][:6]


def card_text(card: dict, sites=(), top: int = 8) -> list:
    out = [f"RECORD CARD {card['icao']}: {card['records']} records; classes "
           + ", ".join(f"{k} {v}" for k, v in sorted(card["classes"].items()))
           + "; seats " + ", ".join(f"{k} {v}" for k, v in sorted(card["sources"].items(),
                                                              key=lambda kv: str(kv[0])))]
    out.append(f"  unseated {len(card['unseated'])}: {' '.join(card['unseated'][:top])}")
    for line, fails in card["failing"].items():
        out.append(f"  {line:10s} failing {len(fails)}")
        for k in sorted(fails, key=lambda k: -abs(_val(card["rows"][k], line)))[:top]:
            out.append("      " + _row_text(k, card["rows"][k]))
    gd = card.get("ground") or {}
    out.append(f"  ground (12-08p, nothing floating or buried; past the bar by): of "
               f"{gd.get('judged', 0)} floating {gd.get('floating', 0)}, buried "
               f"{gd.get('buried', 0)}, either {gd.get('either', 0)}")
    for k, r in sorted(((k, r) for k, r in card["rows"].items() if r.get("ground")),
                       key=lambda kr: -max(kr[1]["ground"]["up"],
                                           -kr[1]["ground"]["down"]))[:top]:
        g = r["ground"]
        if g["floating"] or g["buried"]:
            out.append(f"      {k:8s} {r['cls']:10s} {str(r['source']):10s} float +{g['up']:.2f} "
                       f"({g['floating']}/{g['n']}) bury {g['down']:.2f} ({g['buried']}/{g['n']})"
                       f"  @{r['lat']},{r['lon']}")
    out.append(f"  pad not yet at the building's level (G3): {len(card['held_off'])} level(s)")
    for h in sorted(card["held_off"], key=lambda h: -abs(h["off"]))[:top]:
        out.append(f"      {h['group']:8s} {h['kind']:6s} y {h['y']:+.2f} pad-(z0+y) "
                   f"{h['off']:+.2f} @{h['lat']},{h['lon']}")
    for name, lat, lon, rad in sites:
        out.append(f"  site {name} @{lat},{lon} (r {rad:g} m):")
        out += ["      " + _row_text(k, card["rows"][k]) for k in _near(card, lat, lon, rad)]
    return out


def _val(r, line):
    x = {"R_door": r["door"], "R_contact": r["contact"]}[line]
    return (x or {}).get("v") or 99.0


def _site(text):
    name, _, ll = text.partition("=")
    p = [float(x) for x in ll.split(",")]
    return name, p[0], p[1], p[2] if len(p) > 2 else JOIN_M


def _control(path):
    if os.path.isdir(path):
        for f in ("record_card.json", "card.json"):
            if os.path.isfile(os.path.join(path, f)):
                path = os.path.join(path, f)
                break
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main(argv=None) -> int:
    # the console is UTF-8 before anything prints (#171): ONE derivation site
    import O4_Console_Encoding as _o4console
    _o4console.configure_console_streams()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("icao")
    ap.add_argument("dir", help="a replay's --emit DIR --rebake-plan products")
    ap.add_argument("--against", default=None, help="control DIR or card json")
    ap.add_argument("--site", action="append", default=[], metavar="NAME=LAT,LON[,R]")
    ap.add_argument("--json", default=None, help="write the card here")
    a = ap.parse_args(argv)
    from drawn_observer import _load, _roles
    from obj8_split_report import surface_from_graded
    graded = os.path.join(a.dir, f"{a.icao}.graded.json")
    sampler = surface_from_graded(graded)[0]

    def surface(lat, lon):
        # a sample ON a graded face reads that face's own triangulation (the
        # mesh it is emitted as, group_publish's reading); the vertex TIN
        # only off every face -- the TIN reads a flat pad of few vertices
        # across its edge to the next face's vertex (PHLI g17760: 0.6 m)
        z = float(sampler.face_z([lat], [lon])[0])
        return z if math.isfinite(z) else sampler(lat, lon)
    card = record_card(_load(os.path.join(a.dir, f"o4_v2_rebake_{a.icao}.json")),
                       surface, _roles(graded))
    card["icao"] = card["icao"] or a.icao
    if a.against:
        ctl = _control(a.against)
        card["worse"] = worse(card, ctl)
        card["movers"] = movers(card, ctl)
    print("\n".join(card_text(card, [_site(s) for s in a.site])))
    if a.against:
        print(f"  WORSE than control: {len(card['worse'])}")
        print("\n".join("      " + w for w in card["worse"][:20]))
        mv = card["movers"]
        print(f"  MOVERS against the control's z0 ({len(mv)} joined): over {PAVE_M} m "
              f"{sum(abs(m[5]) > PAVE_M for m in mv)}, over {GROUND_M} m "
              f"{sum(abs(m[5]) > GROUND_M for m in mv)}")
        for m in mv[:20]:
            if abs(m[5]) <= PAVE_M:
                break
            print(f"      {m[0]:8s} {m[1]:10s} {str(m[2]):10s} {m[3]} -> {m[4]} ({m[5]:+.3f}) "
                  f"@{m[6]},{m[7]}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(card, fh, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

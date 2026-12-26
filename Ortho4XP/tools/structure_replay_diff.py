#!/usr/bin/env python3
"""BASE-VS-BRANCH DIFF OF DRY STRUCTURE REPLAYS (``--stage structures``).

The bar a structure lane is held to is "the existing records are
BYTE-IDENTICAL": a lane that adds a new structure class must show that
every ``Tunnel`` and ``Basin`` record the engine already built is
unchanged, ``replaced_ways`` and all, and that the only refusals that
appeared are its own pass's.  This compares the ``structures.json`` two
arms wrote for the same airports and says so per airport.

    venv/bin/python tools/structure_replay_diff.py \\
        --base /tmp/lane/base --branch /tmp/lane/br \\
        --icao OTHH LEMD HECA KCLT CYXY SPJC \\
        [--keys tunnels basins] [--own-marks '§45' 'channel:'] [--json]

``--base`` / ``--branch`` are the directories holding one
``<ICAO>/structures.json`` each (the ``--out`` of ``python -m
auto_patch_v2.planar ICAO --stage structures``), or, with
``--prefix``, one directory holding ``base_<ICAO>/`` and ``br_<ICAO>/``.

``--own-marks`` names the substrings that identify the LANE'S OWN
refusal lines; any refusal the branch added that carries none of them is
a foreign refusal and fails the run, as does any refusal that
disappeared.  Exit status is 0 only when every airport is identical in
every compared key.

Promoted 2026-09-15 from lane ``v2channel``'s scratchpad copy, which ran
in rounds 3, 4, 5 and 6 (tool discipline, RULINGS ``7e90032``: the
second use is the signal).

THE SAME GROUND (2026-12-25): where both directories hold a capture
``<ICAO>.pkl`` (``v2_solve_replay.py --capture``) the two are compared whole:
the author's ground as loaded, the classification, and every part of the planar
map.  A change that only makes the load faster has to leave all of it alone.
A digest of the loaded ground alone is no such proof: KPHX's stayed the same to
the bit while a union the PLANAR stage asks of it (``Shape.into_ground``) moved
121 vertices of the map and stood a road scrap up beside a trench.
"""
from __future__ import annotations

# The console is UTF-8 before anything prints (#171, #125): ONE derivation
# site, ``src/O4_Console_Encoding.py``.  Self-contained and ahead of every
# other import because a tool's own ``--help`` carries the house spelling
# (``Δ``, ``ε``, ``≥``, ``→``) and a Windows console RAISES on those
# rather than mangling them.  Twin: ``tests/test_console_encoding.py``.
import os as _o4os, sys as _o4sys                                    # noqa: E402
_o4sys.path.insert(0, _o4os.path.join(_o4os.path.dirname(_o4os.path.dirname(
    _o4os.path.abspath(__file__))), "src"))
import O4_Console_Encoding as _o4console                             # noqa: E402
_o4console.configure_console_streams()

import argparse
import dataclasses  # noqa: E402
import json
import pathlib
import pickle  # noqa: E402
import sys

DEFAULT_KEYS = ("tunnels", "basins")
REFUSAL_KEYS = ("corridor_refused", "basin_refused", "sunken_refused",
                "door_refused", "plate_refused", "tunnel_refused")


def load(d: pathlib.Path) -> dict | None:
    f = d / "structures.json"
    return json.loads(f.read_text()) if f.is_file() else None


def load_capture(f: pathlib.Path) -> dict[str, tuple[str, int]] | None:
    """``{part: (its digest, how many)}`` of a capture's ground, classification and
    map (``None``: no capture there)."""
    if not f.is_file():
        return None
    import auto_patch_v2.airport.load  # noqa: F401 (the classes the pickle names)
    with f.open("rb") as fh:
        cap = pickle.load(fh)
    ground = cap["airport"].authored_ground
    # (where the file lies says nothing about the ground)
    ground = ground and dataclasses.replace(ground, path="")
    pm = cap["pm"]
    return map_parts({"loaded ground": ground, "mapped ways": cap["airport"].osm_ways,
                      "cells": cap["cl"].cells, **{
                          f.name: getattr(pm, f.name) for f in dataclasses.fields(pm)
                          if f.name not in ("authored_ground", "registries")}})


def map_parts(parts: dict) -> dict[str, tuple[str, int]]:
    from auto_patch_v2.airport.stage_cache import value_digest
    return {k: (value_digest(v), len(v) if hasattr(v, "__len__") else int(v is not None))
            for k, v in parts.items()}


def compare_captures(base: dict, branch: dict) -> dict:
    """:func:`compare` of two :func:`load_capture`."""
    none = ("", 0)
    keys = {k: {"base": base.get(k, none)[1], "branch": branch.get(k, none)[1],
                "identical": base.get(k) == branch.get(k)} for k in {**base, **branch}
            if base.get(k, none)[1] or branch.get(k, none)[1]}
    return {"identical": all(r["identical"] for r in keys.values()), "keys": keys, "refusals": {}}


def canon(rec: dict, key: str) -> str:
    return json.dumps(rec.get(key) or [], sort_keys=True, separators=(",", ":"))


def compare(base: dict, branch: dict, keys, own_marks) -> dict:
    """One airport's verdict as a plain dict (the JSON the CLI prints)."""
    out: dict = {"identical": True, "keys": {}, "refusals": {}}
    for key in keys:
        same = canon(base, key) == canon(branch, key)
        out["keys"][key] = {"base": len(base.get(key) or []),
                            "branch": len(branch.get(key) or []),
                            "identical": same}
        out["identical"] &= same
    for key in REFUSAL_KEYS:
        b, a = set(base.get(key) or []), set(branch.get(key) or [])
        added, gone = sorted(a - b), sorted(b - a)
        if not added and not gone:
            continue
        foreign = [r for r in added if not any(m in r for m in own_marks)]
        out["refusals"][key] = {"added": len(added), "gone": len(gone),
                                "foreign": foreign[:5], "lost": gone[:5]}
        if foreign or gone:
            out["identical"] = False
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="structure_replay_diff.py")
    ap.add_argument("--base", required=True)
    ap.add_argument("--branch", required=True)
    ap.add_argument("--icao", nargs="+", required=True)
    ap.add_argument("--keys", nargs="+", default=list(DEFAULT_KEYS))
    ap.add_argument("--own-marks", nargs="*", default=[],
                    help="substrings identifying the lane's OWN refusal lines; "
                         "any other added refusal fails the run")
    ap.add_argument("--prefix", action="store_true",
                    help="--base/--branch name ONE directory holding "
                         "base_<ICAO>/ and br_<ICAO>/")
    args = ap.parse_args(argv)
    ok = True
    rows = {}
    for icao in args.icao:
        bd = (pathlib.Path(args.base) / f"base_{icao}") if args.prefix else \
            pathlib.Path(args.base) / icao
        ad = (pathlib.Path(args.branch) / f"br_{icao}") if args.prefix else \
            pathlib.Path(args.branch) / icao
        b, a = load(bd), load(ad)
        maps = b is None and a is None
        if maps:
            b, a = (load_capture(d.with_name(d.name + ".pkl")) for d in (bd, ad))
        if b is None or a is None:
            print(f"{icao:5}  MISSING  base={b is not None} branch={a is not None}")
            rows[icao] = {"identical": False, "missing": True}
            ok = False
            continue
        v = compare_captures(b, a) if maps else compare(b, a, args.keys, args.own_marks)
        rows[icao] = v
        ok &= v["identical"]
        cells = [f"{icao:5}"]
        for key, r in v["keys"].items():
            cells.append(f"{key} {r['base']}->{r['branch']} "
                         f"{'IDENTICAL' if r['identical'] else '*** DIFFERS ***'}")
        for key, r in v["refusals"].items():
            cells.append(f"{key}: +{r['added']} -{r['gone']} "
                         f"(foreign {len(r['foreign'])})")
            for line in r["foreign"] + r["lost"]:
                cells.append(f"      ! {line[:150]}")
        print("  ".join(cells))
    print("\nVERDICT:", "ALL IDENTICAL" if ok else "DIFFERENCES ABOVE")
    return 0 if ok else 1


if __name__ == "__main__":                      # pragma: no cover
    sys.exit(main())

"""Census of "Optimise pack"'s library swaps (D2) over installed packs (#2421).

Reads every pack of a mod cache (its cached tile-DSF dumps, the engine's
own pick: ``pack_drape_census.pack_tiles``) and runs the ENGINE's own
match, ``pack_optimise.swap.plan_swaps``, against the install's libraries
(``agp_reader``), with the placements per definition the recipe counts.
It decides nothing itself.

Per pack tile it prints the definitions swapped and the placements they
carry.  ``--src DIR`` imports the engine from another tree (a ``git
archive`` of the base ref), so one tool reads before and after:

    venv/bin/python tools/pack_swap_census.py --cache MOD_CACHE \\
        --scenery "~/X-Plane 12/Custom Scenery" --xplane "~/X-Plane 12" \\
        --json after.json
    venv/bin/python tools/pack_swap_census.py ... --src /tmp/base/src \\
        --json before.json
    venv/bin/python tools/pack_swap_census.py --diff before.json after.json

A recorded recipe re-applies its own table, so a pack already optimised
does not move until the user asks again; this reads what a NEW ask makes.
Read-only: never runs DSFTool, never writes a pack.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

_TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(_TOOLS), "src"))
sys.path.insert(0, _TOOLS)
import O4_Console_Encoding as _o4console  # noqa: E402  (#171: UTF-8 console first)
import pack_drape_census as _pdc  # noqa: E402

_o4console.configure_console_streams()


def _engine(src: str):
    sys.path.insert(0, src)
    from auto_patch import agp_reader as agp
    from auto_patch_v2.airport import dsf, dsf_write
    from auto_patch_v2.airport.dsf_rows import placement_rows
    from auto_patch_v2.airport.pack_art import declared_definitions
    from auto_patch_v2.airport.pack_optimise import swap
    return agp, dsf, dsf_write, placement_rows, declared_definitions, swap


def tile_swaps(pack, lines, exports_of, placement_rows, declared_definitions, swap):
    """``{definition: placements}`` the engine swaps in one dump."""
    defs = declared_definitions(lines)["object"]
    uses: dict[int, int] = {}
    for _o, _i, toks in placement_rows(lines):
        uses[int(toks[1])] = uses.get(int(toks[1]), 0) + 1
    swaps = swap.plan_swaps(pack, defs, uses, exports_of)
    return {p: sum(n for d, n in uses.items() if defs[d] == p) for p in swaps}


def census(cache: str, scenery: str, xplane: str, src: str) -> dict:
    agp, dsf, dsf_write, rows_of, defs_of, swap = _engine(src)
    lib = agp.export_files(xplane)
    rows: dict = {}
    for name, pack, lat, lon, dump in _pdc.pack_tiles(cache, scenery, dsf, dsf_write):
        key = f"{name}|{lat:+03d}{lon:+04d}"
        exports_of = (lambda v, a=lat, o=lon:
                      agp.weighted_files_at(lib.get(v.lower(), ()), a, o))
        try:
            with open(dump, encoding="utf-8", errors="surrogateescape") as fh:
                lines = fh.read().splitlines(keepends=True)
            got = tile_swaps(pack, lines, exports_of, rows_of, defs_of, swap)
        except Exception as exc:                           # one bad pack
            rows[key] = {"error": str(exc)}
            continue
        rows[key] = {"swapped": len(got), "placements": sum(got.values()),
                     "paths": dict(sorted(got.items()))}
    return rows


def diff(before: dict, after: dict) -> None:
    keys = sorted(set(before) | set(after))
    tb = ta = pb = pa = 0
    print(f"{'pack|tile':70s} {'defs b→a':>10s} {'placed b→a':>14s}")
    for k in keys:
        b, a = before.get(k, {}), after.get(k, {})
        sb, sa = b.get("swapped", 0), a.get("swapped", 0)
        nb, na = b.get("placements", 0), a.get("placements", 0)
        tb, ta, pb, pa = tb + sb, ta + sa, pb + nb, pa + na
        bp, ap = b.get("paths", {}), a.get("paths", {})
        if bp == ap:
            continue
        print(f"{k[:70]:70s} {sb:4d}→{sa:<5d} {nb:6d}→{na:<7d}")
        for sign, paths, side in (("+", set(ap) - set(bp), ap),
                                  ("-", set(bp) - set(ap), bp)):
            for p in sorted(paths):
                print(f"    {sign} {p} ×{side[p]}")
    print(f"TOTAL ({len(keys)} pack tiles): swapped definitions {tb}→{ta}, "
          f"placements {pb}→{pa}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cache", help="mod cache root (one folder per pack)")
    ap.add_argument("--scenery", help="the Custom Scenery folder")
    ap.add_argument("--xplane", help="the X-Plane install whose libraries the swap reads")
    ap.add_argument("--src", default=os.path.join(os.path.dirname(_TOOLS), "src"))
    ap.add_argument("--json", help="write the rows here")
    ap.add_argument("--diff", nargs=2, metavar=("BEFORE", "AFTER"))
    args = ap.parse_args(argv)
    if args.diff:
        with open(args.diff[0]) as f0, open(args.diff[1]) as f1:
            diff(json.load(f0), json.load(f1))
        return 0
    if not (args.cache and args.scenery and args.xplane):
        ap.error("--cache, --scenery and --xplane are required")
    rows = census(args.cache, os.path.expanduser(args.scenery),
                  os.path.expanduser(args.xplane), args.src)
    if args.json:
        with open(args.json, "w") as fh:
            json.dump(rows, fh, indent=1, sort_keys=True)
    ok = [r for r in rows.values() if "error" not in r]
    print(f"{len(rows)} pack tiles, {len(ok)} read: swapped definitions "
          f"{sum(r['swapped'] for r in ok)}, placements "
          f"{sum(r['placements'] for r in ok)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

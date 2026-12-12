"""roadstep.py — the drawn gate's ROAD layer read on a PATCH's own surface
(a PREDICTION of what ``drawn_gate.py --site`` will draw), for a replay's
``--emit`` patch before any tile is built.

    venv/bin/python tools/harness/roadstep.py PATCH.osm NAME=LAT,LON[,R] [...] [--json OUT]
        [--graded ICAO.graded.json]

Each site prints the gate's verdict line and every road run over the bar
(``drawn_roads.road_layer``'s ``over_bar``, worst first), so one defect
never hides another (LEMD old terminal, 2026-11-27: a 3.33 m mouth face
hid three pad-rim steps of 0.6-1.4 m in the same circle).  The surface
is ``tools/patch_faces.PatchFaces`` (the patch's faces, 3 m stand-off;
where no face covers, ``patch_faces.fallback_dem``: the airport's
production tile DEM, or ``--dem GEOTIFF``); the mouths, floors and walls
the gate never judges come from the patch's ``.axes.json`` sidecar.  A
road sample the fallback cannot read turns a PASS into NOT MEASURED
(``unmeasured`` counts them): a road in a patch hole is judged or the row
says it was not (lane lpredhole, KATL: predicted 0.22, drawn 2.17).
Promoted on its second use from a one-miss review's scratch tool
(lane llemd3).

``--graded`` (``graded_faces.GradedFaces``) says WHAT each step stands on --
every run over the bar carries ``faces`` ({class: refs} within 3 m) -- and
adds two reads: the mapped-road metres per class over the sites, and each
site's steps of groundside pavement that is NO road, by the classes that
meet (owner 2026-12-12: "we want to solve all the groundside pavement")."""
from __future__ import annotations

import argparse
import json
import os
import sys

_TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(os.path.dirname(_TOOLS), "src"), _TOOLS,
           os.path.join(_TOOLS, "harness")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# The console is UTF-8 before anything prints (#171, #125): ONE derivation
# site, ``src/O4_Console_Encoding.py``.  Twin: ``tests/test_console_encoding.py``.
import O4_Console_Encoding as _o4console  # noqa: E402, I001

_o4console.configure_console_streams()

import drawn_roads as DR  # noqa: E402
from drawn_gate import parse_site  # noqa: E402
from patch_faces import PatchFaces  # noqa: E402

#: the faces read around a site reach this far past its radius
_MARGIN_M = 60.0


def _sidecar(patch: str) -> dict:
    for cand in (patch + ".axes.json", patch.replace(".patch.osm", ".axes.json")):
        try:
            with open(cand, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            continue
    return {}


def site_row(patch: str, site, osm_root: str, side: dict, decks=(), dem=None) -> dict:
    """The road layer's row for one ``(name, lat, lon, r)`` site on the
    patch surface; ``decks`` the deck plates' rings never read
    (``drawn_deck_trench.road_decks``); ``dem`` the uncovered points'
    ``(lat, lon) -> z`` (default ``patch_faces.fallback_dem``)."""
    _name, lat, lon, r = site
    pf = PatchFaces(patch, (lat, lon), r + _MARGIN_M, dem=dem, standoff=3.0)

    seq: list = []          # (lat, lon, read the DEM) per sample, in order

    def sample(x, y):
        n = len(pf.uncovered)
        z = pf.elevation_at_or_none(y, x)
        seq.append((round(y, 6), round(x, 6), len(pf.uncovered) > n))
        return float("nan") if z is None else float(z)
    rep = DR.road_layer([site], sample, osm_root, mouths=DR.claimed_mouths(side),
                        floors=DR.floor_rings(side), walls=DR.wall_rings(side), decks=decks)
    row = rep["sites"][0]
    _mark_face_edges([row] + row.get("over_bar", []), seq)
    if pf.uncovered:
        row["uncovered"] = len(pf.uncovered)
    if pf.unmeasured:
        row["unmeasured"] = len(pf.unmeasured)
        if row["verdict"] == "PASS":
            row["verdict"] = "NOT MEASURED"
    return row


def _mark_face_edges(steps, seq) -> None:
    """``face_edge`` on a step whose pair runs from a face onto the DEM: the
    patch reads a cliff at the face's edge where the mesh draws a ramp down
    to its first DEM vertex, so the step is an UPPER BOUND on the drawn one
    (lane lpredhole: KATL 16.79 predicted, 2.17 drawn; HECA T3J 4.57, 0.42)."""
    at = {}
    for i in range(len(seq) - 1):
        at.setdefault(seq[i][:2], []).append(seq[i][2] != seq[i + 1][2])
    for st in steps:
        if any(at.get((st.get("lat"), st.get("lon")), ())):
            st["face_edge"] = True


def _name_faces(rows, sites, graded: str, side: dict, osm_root: str) -> None:
    """``--graded`` (module doc): ``faces`` on every step, ``off_road`` on
    every row, and the mapped-road metres by class printed."""
    from graded_faces import GradedFaces
    gf = GradedFaces(graded, side)
    print(f"mapped road by class (m): {gf.road_metres(sites, osm_root)}")
    for row, site in zip(rows, sites, strict=True):
        for st in row.get("over_bar", ()):
            st["faces"] = gf.at(st["lat"], st["lon"])
        row["off_road"] = gf.off_road_steps(site)
        print(f"{row['site']}: {len(row['off_road'])} step(s) > 1 m of pavement off the roads")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("patch")
    ap.add_argument("sites", nargs="+", metavar="NAME=LAT,LON[,R]")
    ap.add_argument("--osm-root", default=None, help="default: the engine's OSM_data")
    ap.add_argument("--json", default=None)
    ap.add_argument("--graded", default=None, help="the replay's ICAO.graded.json: name the "
                    "faces at each step, and read the pavement off the roads too")
    ap.add_argument("--dem", default=None, help="GeoTIFF for points no face covers "
                    "(default: the patch ICAO's production tile DEM, else its inset)")
    a = ap.parse_args(argv)
    if a.osm_root is None:
        import O4_File_Names as FNAMES
        a.osm_root = FNAMES.OSM_dir
    side = _sidecar(a.patch)
    from drawn_deck_trench import road_decks
    decks = road_decks((), a.patch)
    dem = None
    if a.dem:
        from patch_faces import _Dem
        dem = _Dem(a.dem)
    sites = [parse_site(t) for t in a.sites]
    rows = [site_row(a.patch, s, a.osm_root, side, decks, dem) for s in sites]
    if a.graded:
        _name_faces(rows, sites, a.graded, side, a.osm_root)
    for r in rows:
        print(f"{r['verdict']} {r['site']}: {r['roads']} road run(s), max step "
              f"{r.get('max_step_m', '-')} m"
              + (f" @{r['lat']},{r['lon']} way {r['way']} ({r['highway']}) patch {r['drawn']}"
                 if r.get("lat") is not None else "")
              + (" (face edge: an upper bound)" if r.get("face_edge") else "")
              + (f"; {r['unmeasured']} of {r['uncovered']} uncovered sample(s) UNREAD"
                 if r.get("unmeasured") else ""))
        for g in r.get("over_bar", [])[1:]:
            print(f"   also over the bar: way {g['way']} ({g['highway']}) {g['max_step_m']} m "
                  f"@{g['lat']},{g['lon']} patch {g['drawn']}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(rows, fh, indent=1)
    if any(r["verdict"] == "FAIL" for r in rows):
        return 1
    return 2 if any(r.get("unmeasured") for r in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())

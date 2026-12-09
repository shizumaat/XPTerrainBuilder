"""earthwork_proto/run.py -- the prototype pass on one control patch.

    venv/bin/python -m tools.earthwork_proto.run CTL.patch.osm --out DIR \\
        [--pitch 2] [--dem-class coarse] [--site NAME=LAT,LON,R ...] [--sigma-scale 1]

Writes ``DIR/<ICAO>_auto.patch.osm`` (+ ``.axes.json``) and ``DIR/report.json``:
the phase clocks (stations, sweeps + table, QP, TIN), the table's records
(unreached kerbs, standing conflicts, generated walls), rows M2-M5 on the
control and the arm."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "earthwork_proto"  # noqa: A001

from . import domain as D  # noqa: E402
from . import measure as M  # noqa: E402
from . import qp as Q  # noqa: E402
from . import sweeps as SW  # noqa: E402
from . import tin as T  # noqa: E402

__all__ = ["main"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("patch")
    ap.add_argument("--out", required=True)
    ap.add_argument("--pitch", type=float, default=2.0)
    ap.add_argument("--dem-class", default="coarse", choices=sorted(D.SIGMA))
    ap.add_argument("--sigma-scale", type=float, default=1.0,
                    help="sensitivity: every target sigma times this (reported, never selected)")
    ap.add_argument("--site", action="append", default=[])
    ap.add_argument("--no-measure", action="store_true")
    ap.add_argument("--holes", default="weld", choices=("weld", "free"),
                    help="a patch HOLE's rim (DEM inside the patch outline): a rank-1 weld "
                         "(design-literal, default) or free (diagnostic arm)")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    import O4_File_Names as FNAMES
    from auto_patch_v2.law import Law
    from drawn_gate import parse_site
    from patch_faces import fallback_dem
    clock = {}
    t0 = time.time()
    patch = D.load_patch(a.patch)
    icao = os.path.basename(a.patch).split("_")[0]
    law = Law.for_airport(icao)
    dom = D.build_domain(patch)
    radius = max(abs(v) for v in dom.region.bounds) + 500.0
    roads = D.load_roads(patch, law, FNAMES.OSM_dir, radius)
    dem = fallback_dem(a.patch)
    storey = float(law.tables.structures.building_pad.low_level_min_step_m)
    sig = {k: v * a.sigma_scale for k, v in D.SIGMA.items()}
    D.SIGMA.update(sig)
    clock["load_domain_s"] = round(time.time() - t0, 2)
    t1 = time.time()
    grid = D.build_grid(patch, dom, roads, a.pitch, dem, a.dem_class, storey,
                        holes_free=a.holes == "free")
    clock["stations_s"] = round(time.time() - t1, 2)
    road_cap = float(law.tables.common.road_max_grade)
    cross = _cross_cap(law)
    bank = float(law.tables.emit.design.bank_slope)
    s_des = float(law.tables.emit.road_contact.ramp_grade)
    sizing = {"free": int((grid.kind == D.FREE).sum()),
              "stations": int((grid.kind == D.STATION).sum()),
              "absent": int((grid.kind == D.ABSENT).sum()), "kerb_stations": int(
                  ((grid.kind == D.STATION) & (grid.rank == D.RANK_KERB)).sum()),
              "road_nodes": int(grid.road.sum()), "domain_m2": round(dom.region.area, 1),
              "domain_faces": len(dom.faces), "shared_rim_nodes": len(dom.shared),
              "own_rim_nodes": len(dom.own)}
    print("sizing", sizing, flush=True)
    t2 = time.time()
    ed = SW.build_edges(grid, road_cap, cross, bank)
    records, history, (U, L) = SW.resolve(grid, ed, lambda x, y: tuple(map(float, patch.ll(x, y))))
    clock["sweeps_table_s"] = round(time.time() - t2, 2)
    print("table", history, flush=True)
    t3 = time.time()
    w_b = Q.bending_weight(D.SIGMA["lidar"] / a.sigma_scale)
    w_g = 1.0 / 0.05 ** 2
    h, stats = Q.solve(grid, ed, U, L, w_b, w_g, s_des)
    clock["qp_s"] = round(time.time() - t3, 2)
    walls_tot = SW.walls_after(grid, ed, h, records)
    t4 = time.time()
    em = T.emit_faces(patch, dom, grid, h)
    arm = os.path.join(a.out, os.path.basename(a.patch).split(".patch.osm")[0].split("_auto")[0]
                       + "_auto.patch.osm")
    wrote = T.write_patch(patch, dom, em, arm)
    walls = [_rec(r) for r in records if r.kind == "generated"]
    side = T.write_sidecar(a.patch + ".axes.json", arm + ".axes.json", dom, patch, walls)
    clock["tin_emit_s"] = round(time.time() - t4, 2)
    clock["pass_total_s"] = round(time.time() - t0, 2)
    clock["pass_compute_s"] = round(clock["stations_s"] + clock["sweeps_table_s"] + clock["qp_s"]
                                    + clock["tin_emit_s"], 2)
    print("clock", clock, flush=True)
    rep = {"patch": a.patch, "arm": arm, "pitch": a.pitch, "holes": a.holes,
           "dem_class": a.dem_class,
           "sigma_scale": a.sigma_scale, "w_b": w_b, "w_g": w_g, "caps": {
               "road": road_cap, "cross": cross, "bank": bank, "design": s_des},
           "sizing": sizing, "clock": clock, "table_history": history,
           "records": [_rec(r) for r in records], "qp": _qp_summary(stats),
           "walls": walls_tot, "emit": em.stats, "write": wrote, "sidecar": side}
    if not a.no_measure:
        t5 = time.time()
        sites = [parse_site(s) for s in a.site]
        rep["M3"] = M.standing_nodes(patch, dom, arm)
        rep["M5_open"] = M.open_slopes(grid, ed, h, bank)
        att = M.Attribution(grid, ed, records, dom.region, patch)
        rep["M5_roads_arm"] = M.road_grades(arm, patch, dom.region, roads, road_cap,
                                            attribute=att)
        rep["M5_roads_ctl"] = M.road_grades(a.patch, patch, dom.region, roads, road_cap)
        if sites:
            rep["M2_ctl"] = M.road_steps(a.patch, sites, dom.region, patch, FNAMES.OSM_dir)
            rep["M2_arm"] = M.road_steps(arm, sites, dom.region, patch, FNAMES.OSM_dir, att)
        rep["measure_s"] = round(time.time() - t5, 1)
    with open(os.path.join(a.out, "report.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1, default=str)
    _print(rep)
    return 0


def _rec(r) -> dict:
    d = dict(r.__dict__)
    d["dropped"] = len(d.get("dropped") or ())
    return d


def _cross_cap(law) -> float:
    from auto_patch_v2.law.tables import role_cap
    return float(role_cap(law, "groundside_pavement").transverse)


def _qp_summary(stats: list) -> dict:
    big = sorted(stats, key=lambda s: -s["nodes"])[:5]
    return {"pieces": len(stats), "nodes": sum(s["nodes"] for s in stats),
            "max_violation_m": max((s["max_violation_m"] for s in stats), default=0.0),
            "not_solved": sum(s["status"] not in ("solved", "OSQP_SOLVED") for s in stats),
            "statuses": sorted({s["status"] for s in stats}), "largest": big}


def _print(rep: dict) -> None:
    kinds = {}
    for r in rep["records"]:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    print("records", kinds)
    print("walls", rep["walls"])
    for k in ("M3", "M5_open", "M5_roads_ctl", "M5_roads_arm"):
        if k in rep:
            print(k, rep[k])
    for side in ("M2_ctl", "M2_arm"):
        for r in rep.get(side, []):
            print(side, {k: v for k, v in r.items() if k != "over_bar"})


if __name__ == "__main__":
    raise SystemExit(main())

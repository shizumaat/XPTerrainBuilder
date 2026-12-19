#!/usr/bin/env python3
"""X-Plane airport critic: measured checks + rendered views for a Claude
Code session to grade an airport build.  numpy (+ Pillow for photos and
labels).  No network, no API key.

  critic.py prepare --pack PACK [--pack PACK2] [--icao KATL] --out DIR
                    [--mesh TILE_DIR_OR_DSF ...] [--ortho DIR] [--xplane ROOT]
                    [--cifp FILE_OR_DIR] [--site NAME=LAT,LON[,R] ...]
                    [--grid-m 600] [--no-runway-ends] [--max-sites 8]
                    [--views plan_photo,plan_overlay,ne,bare_sw]
  critic.py ingest --out DIR            # after writing DIR/answers.json
  critic.py smoke --out DIR             # synthetic self-test, no inputs

prepare writes DIR/review.md (what to look at), DIR/answers.template.json,
DIR/report.md (measured-only grade), DIR/index.html and DIR/img/*.png.
"""

from __future__ import annotations

import argparse
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import check_markings  # noqa: E402
import check_objects  # noqa: E402
import check_pavement  # noqa: E402
import check_terrain  # noqa: E402
import findings as F  # noqa: E402
import geo  # noqa: E402
import numpy as np  # noqa: E402
import report as R  # noqa: E402
import scene as S  # noqa: E402
import views  # noqa: E402

SKILL = os.path.dirname(HERE)
RUBRIC = os.path.join(SKILL, "references", "rubric.md")
REGS = os.path.join(SKILL, "references", "regulations.md")
DEFAULT_VIEWS = "plan_photo,plan_overlay,ne,bare_sw"
WEIGHT_SITE_R = 200.0


def measure(sc) -> tuple[list, dict]:
    out = []
    for mod in (check_terrain, check_objects, check_pavement, check_markings):
        t = time.time()
        try:
            out += mod.run(sc)
        except Exception as ex:  # a check that fails must not sink the review
            sc.notes.append(f"{mod.__name__} failed: {type(ex).__name__}: {ex}")
        sc.notes.append(f"{mod.__name__}: {time.time() - t:.1f} s")
    kept, dropped = F.cap(out)
    order = {s: i for i, s in enumerate(reversed(F.SEVERITIES))}
    kept.sort(key=lambda f: (order[f["severity"]], f["category"], f["check"]))
    for k, f in enumerate(kept, 1):
        f["id"] = f"M{k:03d}"
    return kept, dropped


def pick_sites(sc, args, fnd) -> list[dict]:
    sites = []
    for s in args.site or []:
        name, _, rest = s.partition("=")
        v = [float(x) for x in rest.split(",")]
        e, n = sc.frame.en(v[0], v[1])
        sites.append(
            {
                "name": name,
                "e": float(e),
                "n": float(n),
                "radius": v[2] if len(v) > 2 else 200.0,
                "why": "requested",
            }
        )
    # findings: the worst of each check first (round robin), at most half the sites
    by: dict = {}
    for f in sorted(fnd, key=lambda f: -F.WEIGHT[f["severity"]]):
        by.setdefault(f["check"], []).append(f)
    queue = []
    while any(by.values()):
        for chk in sorted(by, key=lambda c: -F.WEIGHT[by[c][0]["severity"]] if by[c] else 0):
            if by[chk]:
                queue.append(by[chk].pop(0))
    budget = max(1, args.max_sites // 2) + len(sites)
    for f in queue:
        if len(sites) >= budget:
            break
        sites.append(
            {
                "name": f"f_{f['id']}",
                "e": f["e"],
                "n": f["n"],
                "radius": WEIGHT_SITE_R,
                "why": f"measured {f['id']} {f['check']}",
            }
        )
    if not args.no_runway_ends:
        for g in sc.runways:
            for i, end in enumerate(g["rwy"].ends):
                ax = g["axis"] if i == 0 else -g["axis"]
                c = g["thr"][i] + ax * 250.0
                sites.append(
                    {
                        "name": f"rwy{end.name}",
                        "e": float(c[0]),
                        "n": float(c[1]),
                        "radius": 350.0,
                        "why": f"runway {end.name} threshold area (markings, holds, PAPI)",
                    }
                )
    if args.grid_m:
        e0, n0, e1, n1 = sc.extent
        G = args.grid_m
        for e in np.arange(e0 + G / 2, e1, G):
            for n in np.arange(n0 + G / 2, n1, G):
                box = geo.rect((e, n), np.array([0, 1.0]), G / 2, G / 2)
                if sc.on_pavement(box).any() or sc.on_pavement(np.array([[e, n]]))[0]:
                    sites.append(
                        {
                            "name": f"g{int(e)}_{int(n)}",
                            "e": float(e),
                            "n": float(n),
                            "radius": G / 2,
                            "why": "grid",
                        }
                    )
    kept = []
    for s in sites:
        if any(
            math.hypot(s["e"] - k["e"], s["n"] - k["n"]) < 0.6 * min(s["radius"], k["radius"])
            for k in kept
        ):
            continue
        kept.append(s)
        if len(kept) >= args.max_sites:
            break
    for k, s in enumerate(kept, 1):
        s["key"] = f"s{k}"
        la, lo = sc.frame.ll(s["e"], s["n"])
        s["lat"], s["lon"] = float(la), float(lo)
    return kept


LABELS = {
    "plan_photo": "plan, orthophoto only (the real-world witness), north up",
    "plan_overlay": "plan, apt.dat + DSF overlay drawn over the dimmed photo (legend in "
    "the rubric)",
    "top": "3-D top view of the drawn terrain + untextured objects",
    "bare": "ground only (objects hidden)",
}


def render_site(sc, s, args, img_dir, fnd) -> list:
    out = []
    c = np.array([s["e"], s["n"]])
    r = s["radius"]
    here = [f for f in fnd if abs(f["e"] - c[0]) <= r and abs(f["n"] - c[1]) <= r]
    s["finding_ids"] = [f["id"] for f in here]
    for v in args.views.split(","):
        name = f"{s['key']}_{v}"
        fn = name + ".png"
        if v in ("plan_photo", "plan_overlay"):
            if v == "plan_photo" and not sc.photo.available:
                continue
            cv = views.plan(sc, name, c, r, args.plan_px, v == "plan_overlay", here)
            meta = views.save_plan(
                cv, os.path.join(img_dir, fn), {"name": name, "file": fn, "label": LABELS[v]}
            )
        else:
            if sc.zgrid is None:
                continue
            res = views.render_3d(sc, c, r, v)
            if res is None:
                continue
            label = (LABELS["bare"] + ", " if v.startswith("bare_") else "") + (
                LABELS["top"]
                if v.endswith("top")
                else f"3-D oblique from {v.split('_')[-1].upper()}"
                f"{' (low, 12 deg)' if 'lo_' in v else ' (35 deg)'}, drawn terrain + "
                "untextured objects"
            )
            meta = views.save_3d(
                *res, os.path.join(img_dir, fn), {"name": name, "file": fn, "label": label}
            )
        out.append(meta)
    return out


def prepare(args):
    out = os.path.abspath(args.out)
    img = os.path.join(out, "img")
    os.makedirs(img, exist_ok=True)
    t0 = time.time()
    scenes = S.load(args.pack, args.icao, args.mesh or [], args.ortho, args.xplane, args.cifp, out)
    if len(scenes) > 1:
        print(
            f"{len(scenes)} airports in the pack: {[s.ap.icao for s in scenes]}; "
            f"reviewing {scenes[0].ap.icao} (pass --icao to choose)"
        )
    sc = scenes[0]
    print(
        f"scene loaded in {time.time() - t0:.1f} s: {len(sc.objects)} objects, "
        f"{len(sc.tris)} terrain "
        f"triangles, photo={'yes' if sc.photo.available else 'no'}"
    )
    fnd, dropped = measure(sc)
    sites = pick_sites(sc, args, fnd)
    for s in sites:
        s["name"] = s["key"] + ("" if s["name"].startswith("g") else "_" + s["name"])
        s["views"] = render_site(sc, s, args, img, fnd)
    ov = views.plan(
        sc,
        "overview",
        np.array([(sc.extent[0] + sc.extent[2]) / 2, (sc.extent[1] + sc.extent[3]) / 2]),
        max(sc.extent[2] - sc.extent[0], sc.extent[3] - sc.extent[1]) / 2,
        1600,
        True,
        fnd,
        detail=False,
    )
    ov.save(os.path.join(img, "overview.png"))
    unresolved = sum(not o.resolved for o in sc.objects)
    data = {
        "airport": {
            "icao": sc.ap.icao,
            "name": sc.ap.name,
            "authority": "FAA (US advisory circulars)" if sc.ap.is_faa else "ICAO Annex 14",
            "frame": [sc.frame.lat0, sc.frame.lon0],
        },
        "scene": {
            "terrain": f"{len(sc.tris)} triangles" if len(sc.tris) else "none",
            "photo": "available" if sc.photo.available else sc.photo.note,
            "objects": f"{len(sc.objects)} ({unresolved} unresolved definitions)",
            "notes": sc.notes,
        },
        "findings": fnd,
        "dropped": dropped,
        "sites": sites,
        "overview": "overview.png",
        "inputs": {
            k: getattr(args, k) for k in ("pack", "icao", "mesh", "ortho", "xplane", "cifp")
        },
    }
    views.dump(os.path.join(out, "critic.json"), data)
    R.review_md(out, data, RUBRIC, REGS)
    rep = {
        "airport": data["airport"],
        "scores": F.score(fnd, dropped),
        "findings": fnd,
        "summary": "",
        "sites": {},
    }
    path = R.write_report(out, rep, data)
    n_img = sum(len(s["views"]) for s in sites) + 1
    print(
        f"{len(fnd)} measured findings ({sum(dropped.values())} more beyond the cap), "
        f"{len(sites)} sites, "
        f"{n_img} images in {time.time() - t0:.0f} s"
    )
    print(f"review packet: {os.path.join(out, 'review.md')}\nmeasured report: {path}")


def ingest(args):
    out = os.path.abspath(args.out)
    data = R.load(os.path.join(out, "critic.json"))
    ans = R.load(args.answers or os.path.join(out, "answers.json"))
    errs = R.check_answers(ans, data)
    if errs:
        print("answers.json does not match the template:\n  " + "\n  ".join(errs))
        sys.exit(2)
    fr = geo.Frame(*data["airport"]["frame"])
    rep = R.ingest(out, data, ans, fr)
    path = R.write_report(out, rep, data)
    print(f"graded report: {path}\ncontact sheet: {os.path.join(out, 'index.html')}")
    for cat, s in rep["scores"].items():
        print(
            f"  {cat:10s} {s['score']:3d}  critical {s['critical']}  major {s['major']} "
            f" minor {s['minor']}"
        )


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument(
        "--pack", action="append", required=True, help="airport scenery pack folder (repeatable)"
    )
    p.add_argument("--icao")
    p.add_argument("--mesh", action="append", help="base-mesh tile folder or .dsf (repeatable)")
    p.add_argument("--ortho", help="orthophoto folder (chunk jpgs or world-file images)")
    p.add_argument("--xplane", help="X-Plane root, to resolve library objects")
    p.add_argument(
        "--cifp",
        help="CIFP file or folder (X-Plane 'Custom Data/CIFP' or 'Resources/default data/CIFP')",
    )
    p.add_argument("--site", action="append", help="NAME=LAT,LON[,RADIUS_M]")
    p.add_argument(
        "--grid-m", type=float, default=0.0, help="also tile the airport with sites of this size"
    )
    p.add_argument("--no-runway-ends", action="store_true")
    p.add_argument("--max-sites", type=int, default=10)
    p.add_argument(
        "--views",
        default=DEFAULT_VIEWS,
        help="comma list: plan_photo, plan_overlay, top, ne/sw/..., lo_ne, bare_ne",
    )
    p.add_argument("--plan-px", type=int, default=1000)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=prepare)
    q = sub.add_parser("ingest")
    q.add_argument("--out", required=True)
    q.add_argument("--answers")
    q.set_defaults(fn=ingest)
    m = sub.add_parser("smoke")
    m.add_argument("--out", required=True)
    m.set_defaults(fn=lambda a: __import__("smoke").run(a.out))
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()

"""THE PLAUSIBILITY CRITIC (lane lcritic, owner 2026-12-09): renders of what
X-Plane DRAWS at an airport, judged by a Claude vision model.

The drawn gate measures named bars at named sites; the owner's goal is
wider -- a PLAUSIBLE, NAVIGABLE airport -- and many of the defects he finds
in the sim (people on a roof, a building +51 m in the air, a road into a
portal wall, a pocket with a cliff across a service road) are obvious to an
eye and absent from every bar.  This tool gives the eye a look:

1. SCENE -- per site, the built tile's base-mesh DSF (physical triangles)
   draped with the build's orthophoto, and the pack's WRITTEN rows placed
   the way X-Plane places them (``critic_scene``: ``drawn_site``'s reader).
2. VIEWS -- a top view and oblique views (``critic_render``: numpy z-buffer,
   sun shadows; every pixel keeps its world point); ``bare_`` views hide
   the objects, so a step in the ground under a roof or a portal deck
   (the KATL -10688 class) is in sight.
3. VERDICT -- one request per site to a Claude vision model with a strict
   JSON rubric (``critic_model``): floating / buried objects, steps across
   roads or paths, roads into walls, blocked portals, unsupported people or
   vehicles, implausible apron slopes; each finding's image box is mapped
   back to lat/lon through the view's world points.

Output: ``OUT/critic.json`` and ``OUT/index.html`` (a contact sheet), the
PNGs in ``OUT/img``.  Without ``ANTHROPIC_API_KEY`` (or ``--dry-run``) the
views are rendered and the request sizes estimated, and nothing is sent.

    tools/harness/critic.py --tile-dir TILE_DIR --pack PACK [--pack ...]
        [--site NAME=LAT,LON[,R]] [--sites-json GATE.json] [--grid-m 300]
        --out DIR [--views top,ne,sw,lo_se,bare_ne] [--max-images 40] [--dry-run]

Sites: every ``--site``; every judged / FAIL site of a ``drawn_gate.py
--json`` (``--sites-json``); a grid over the pack's rows (``--grid-m``).
Cost guard: sites are taken in that order until ``--max-images`` is spent.
"""
from __future__ import annotations

import argparse
import html
import io
import json
import math
import os
import shutil
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "src"))

import critic_model as CM  # noqa: E402
import critic_render as CR  # noqa: E402
import drawn_site as DS  # noqa: E402

COMPASS = {"n": 0.0, "ne": 45.0, "e": 90.0, "se": 135.0, "s": 180.0, "sw": 225.0,
           "w": 270.0, "nw": 315.0}
HIGH_EL_DEG, LOW_EL_DEG = 35.0, 12.0
#: sites closer than this to an earlier one are the same site
SAME_SITE_M = 25.0


def gate_sites(path: str, radius: float) -> list[DS.Site]:
    """The judged sites of a ``drawn_gate.py --json``, then the worst point
    of every FAIL road site and every FAIL object site."""
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    out = [DS.Site(str(n), float(la), float(lo), float(r or radius))
           for n, la, lo, r in (d.get("judged") or {}).get("judged_sites") or []]
    for layer in ("roads", "objects"):
        for s in (d.get(layer) or {}).get("sites") or []:
            if s.get("verdict") == "FAIL" and s.get("lat") is not None:
                out.append(DS.Site(f"{layer}:{s['site']}", s["lat"], s["lon"], radius))
    return out


def grid_sites(anchors: np.ndarray, step_m: float) -> list[DS.Site]:
    """A ``step_m`` grid over the pack rows' extent (5..95 percentile)."""
    if not len(anchors):
        return []
    (s, w), (n, e) = np.percentile(anchors, 5, axis=0), np.percentile(anchors, 95, axis=0)
    fr = DS.Frame((s + n) / 2, (w + e) / 2)
    ex, ny = fr.enter(np.array([s, n]), np.array([w, e]))
    out = []
    for i, nn in enumerate(np.arange(ny[0], ny[1] + step_m / 2, step_m)):
        for j, ee in enumerate(np.arange(ex[0], ex[1] + step_m / 2, step_m)):
            la, lo = fr.leave(ee, nn)
            out.append(DS.Site(f"grid{i}_{j}", float(la), float(lo), step_m / 2))
    return out


def unique(sites: list[DS.Site], lo: float, hi: float) -> list[DS.Site]:
    """Sites with radii clamped to ``[lo, hi]``, a repeat of an earlier
    one (within ``SAME_SITE_M``) dropped."""
    out: list[DS.Site] = []
    for s in sites:
        fr = DS.Frame(s.lat, s.lon)
        if all(math.hypot(*fr.enter(o.lat, o.lon)) > SAME_SITE_M for o in out):
            out.append(DS.Site(s.name, s.lat, s.lon, min(hi, max(lo, s.radius_m))))
    return out


def camera(view: str, r: float, size: int) -> CR.Camera:
    """``top``, a compass point (35 degrees up), ``lo_`` + one (12 degrees
    up); a ``bare_`` prefix is the same camera (the objects are hidden)."""
    v = view.removeprefix("bare_")
    if v == "top":
        return CR.top_camera(r, size)
    low = v.startswith("lo_")
    return CR.orbit_camera(r, COMPASS[v.removeprefix("lo_")],
                           LOW_EL_DEG if low else HIGH_EL_DEG, size, int(size * 0.625), 0.0)


def known_view(view: str) -> bool:
    v = view.removeprefix("bare_")
    return v == "top" or v.removeprefix("lo_") in COMPASS


def png(rgb: np.ndarray) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def critique(sc, views: list[CR.View], answer: dict) -> list[dict]:
    """The answer's findings, each with the lat/lon its box points at."""
    fr = DS.Frame(sc.site.lat, sc.site.lon)
    by = {v.name: v for v in views}
    out = []
    for f in answer.get("findings") or []:
        rec = dict(f)
        v, box = by.get(f.get("view")), f.get("box") or []
        p = CR.view_point(v, [b / 1000.0 for b in box]) if v and len(box) == 4 else None
        if p is not None:
            la, lo = fr.leave(p[0], p[1])
            rec.update(lat=round(float(la), 6), lon=round(float(lo), 6),
                       z_m=round(float(p[2]) + sc.z0, 2))
        out.append(rec)
    return out


def run_site(prod, s: DS.Site, args, client, img_dir: str) -> dict:
    sc = prod.scene(s)
    layers = {}
    rendered, files = [], []
    for name in args.views:
        bare = name.startswith("bare_")
        if bare not in layers:
            keep = sc.ground if bare else np.ones(len(sc.tris), dtype=bool)
            layers[bare] = (sc.tris[keep], sc.colour[keep], sc.ground[keep],
                            CR.ShadowMap(sc.tris[keep], s.radius_m))
        tris, colour, ground, shadow = layers[bare]
        v = CR.render(name, camera(name, s.radius_m, args.size), tris, colour, ground,
                      sc.photo, shadow)
        data = png(v.rgb)
        fn = f"{s.name.replace(':', '_').replace('/', '_')}_{name}.png"
        with open(os.path.join(img_dir, fn), "wb") as fh:
            fh.write(data)
        rendered.append(v)
        files.append((name, fn, data, v.rgb.shape[1], v.rgb.shape[0]))
    line = (f"Site {s.name} at {s.lat:.6f},{s.lon:.6f}: square +-{s.radius_m:.0f} m, "
            f"ground {sc.z0:.1f} m MSL, {sc.objects} objects drawn ({sc.small} small), "
            f"photo {sc.photo_src}.")
    kwargs = CM.request(args.model, args.effort, line, [(n, d) for n, _f, d, _w, _h in files])
    est = sum(CM.image_tokens(w, h) for *_x, w, h in files) + (len(CM.RUBRIC) + len(line)) // 4
    rec = {"name": s.name, "lat": s.lat, "lon": s.lon, "radius_m": s.radius_m,
           "ground_m": round(sc.z0, 2), "objects": sc.objects, "small_objects": sc.small,
           "triangles": int(len(sc.tris)), "photo": sc.photo_src,
           "images": {n: f"img/{fn}" for n, fn, *_r in files}, "est_input_tokens": est}
    if client is None:
        rec["answer"] = None
        return rec
    answer, usage = CM.ask(client, kwargs)
    rec.update(answer=answer, usage=usage, cost_usd=CM.cost_usd(args.model, usage),
               findings=critique(sc, rendered, answer))
    return rec


def sheet(report: dict) -> str:
    """The contact sheet: per site its views, finding boxes overlaid, and
    the findings with lat/lon."""
    rows = []
    for s in report["sites"]:
        finds = s.get("findings") or []
        imgs = []
        for name, rel in s["images"].items():
            boxes = "".join(
                f'<div class="box {html.escape(f["severity"])}" style="left:{b[0] / 10}%;'
                f'top:{b[1] / 10}%;width:{(b[2] - b[0]) / 10}%;height:{(b[3] - b[1]) / 10}%">'
                f'{k + 1}</div>'
                for k, f in enumerate(finds) if f.get("view") == name
                for b in [f.get("box") or [0, 0, 0, 0]] if len(b) == 4)
            imgs.append(f'<figure><div class="im"><img src="{html.escape(rel)}">{boxes}</div>'
                        f'<figcaption>{html.escape(name)}</figcaption></figure>')
        items = "".join(
            f'<li><b>{k + 1}. {html.escape(f["category"])}</b> {html.escape(f["severity"])} '
            f'({f.get("confidence", 0):.2f}) @{f.get("lat", "?")},{f.get("lon", "?")}: '
            f'{html.escape(f.get("description", ""))}</li>' for k, f in enumerate(finds))
        ans = s.get("answer") or {}
        head = html.escape(ans.get("summary") or ans.get("error") or report["model_status"])
        rows.append(f'<section><h2>{html.escape(s["name"])} <small>{s["lat"]:.6f},{s["lon"]:.6f} '
                    f'r {s["radius_m"]:.0f} m</small></h2><p>{head}</p>'
                    f'<div class="row">{"".join(imgs)}</div><ol>{items}</ol></section>')
    style = ("body{font:13px -apple-system,sans-serif;margin:16px}.row{display:flex;gap:8px;"
             "flex-wrap:wrap}figure{margin:0}.im{position:relative}"
             ".im img{width:380px;display:block}"
             ".box{position:absolute;border:2px solid #fc0;color:#fc0;font-weight:bold}"
             ".box.major{border-color:#f80;color:#f80}.box.critical{border-color:#f22;color:#f22}")
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>critic "
            f"{html.escape(report['label'])}</title><style>{style}</style></head><body>"
            f"<h1>Plausibility critic: {html.escape(report['label'])}</h1>"
            f"<p>{html.escape(report['model_status'])}; {report['images']} images; "
            f"tokens {json.dumps(report['tokens'])}</p>{''.join(rows)}</body></html>")


def main(argv=None) -> int:
    # the console is UTF-8 before anything prints (#171, #125)
    import O4_Console_Encoding as _o4console
    _o4console.configure_console_streams()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tile-dir", required=True, help="the built tile (its Earth nav data DSF)")
    ap.add_argument("--pack", action="append", default=[], help="the written airport pack (copy)")
    ap.add_argument("--site", action="append", default=[], help="NAME=LAT,LON[,R]")
    ap.add_argument("--sites-json", action="append", default=[], help="a drawn_gate.py --json")
    ap.add_argument("--grid-m", type=float, default=0.0, help="grid step over the pack's rows")
    ap.add_argument("--radius", type=float, default=80.0, help="default site radius, m")
    ap.add_argument("--min-radius", type=float, default=40.0)
    ap.add_argument("--max-radius", type=float, default=150.0)
    ap.add_argument("--views", default="top,ne,sw,lo_se,bare_ne")
    ap.add_argument("--size", type=int, default=1024, help="image width, px")
    ap.add_argument("--max-images", type=int, default=40, help="cost guard: images per run")
    ap.add_argument("--model", default=CM.MODEL)
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--dry-run", action="store_true", help="render only, send nothing")
    ap.add_argument("--imagery", default=None, help="orthophoto cache (default: the data repo's)")
    ap.add_argument("--max-zl", type=int, default=18)
    ap.add_argument("--custom-scenery", default=None)
    ap.add_argument("--mod-cache", default=None)
    ap.add_argument("--label", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    args.views = [v.strip() for v in args.views.split(",") if v.strip()]
    bad = [v for v in args.views if not known_view(v)]
    if bad:
        ap.error(f"--views: unknown {bad}")
    import O4_Config_Utils  # noqa: F401
    import O4_File_Names as FNAMES
    from auto_patch_v2.planar.__main__ import _cfg_value
    args.custom_scenery = args.custom_scenery or _cfg_value("custom_scenery_dir") \
        or os.path.expanduser("~/X-Plane 12/Custom Scenery")
    args.mod_cache = args.mod_cache or FNAMES.airport_mod_cache_root()
    args.imagery = args.imagery or FNAMES.Imagery_dir
    from critic_scene import Products
    sites = [DS.parse_site(t, args.radius) for t in args.site]
    for p in args.sites_json:
        sites += gate_sites(p, args.radius)
    work = tempfile.mkdtemp(prefix="critic_")
    try:
        prod = Products(args.tile_dir, args.pack, sites, args.custom_scenery, args.mod_cache,
                        work, args.imagery, args.max_zl)
        if args.grid_m:
            sites += grid_sites(prod.anchors(), args.grid_m)
        sites = unique(sites, args.min_radius, args.max_radius)
        if not sites:
            ap.error("no site: give --site, --sites-json or --grid-m")
        take = max(0, args.max_images // max(1, len(args.views)))
        client, why = (None, "--dry-run: rendered only") if args.dry_run else CM.client_or_reason()
        os.makedirs(os.path.join(args.out, "img"), exist_ok=True)
        report = {"label": args.label or os.path.basename(args.tile_dir.rstrip("/")),
                  "tile_dir": args.tile_dir, "packs": args.pack, "model": args.model,
                  "effort": args.effort, "views": args.views,
                  "model_status": why or f"{args.model} effort {args.effort}",
                  "skipped_sites": [s.name for s in sites[take:]], "sites": []}
        for s in sites[:take]:
            print(f"critic: {s.name} {s.lat:.6f},{s.lon:.6f} r {s.radius_m:.0f} m", flush=True)
            report["sites"].append(run_site(prod, s, args, client, os.path.join(args.out, "img")))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    report["images"] = sum(len(s["images"]) for s in report["sites"])
    keys = ("input_tokens", "output_tokens", "cache_read_input_tokens")
    report["tokens"] = {k: sum((s.get("usage") or {}).get(k, 0) for s in report["sites"])
                        for k in keys}
    report["tokens"]["est_input_tokens"] = sum(s["est_input_tokens"] for s in report["sites"])
    costs = [s.get("cost_usd") for s in report["sites"] if s.get("cost_usd") is not None]
    report["cost_usd"] = round(sum(costs), 4) if costs else None
    with open(os.path.join(args.out, "critic.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    with open(os.path.join(args.out, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(sheet(report))
    n = sum(len(s.get("findings") or []) for s in report["sites"])
    print(f"critic: {len(report['sites'])} site(s), {report['images']} images, {n} finding(s); "
          f"{report['model_status']}; tokens {report['tokens']}; cost {report['cost_usd']}; "
          f"skipped {len(report['skipped_sites'])}; {os.path.join(args.out, 'index.html')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

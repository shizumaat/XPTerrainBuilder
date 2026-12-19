"""THE NAVIGABILITY SCORECARD (owner 2026-12-09T21:25Z): is the drawn
airport one where vehicles and people move safely -- a plausible,
navigable airport, never a cm replica?  An ADDED REPORT: it changes no
PASS / FAIL bar of the drawn gate; the master reads it to judge "better or
worse overall" between a build and its control.

Families (each defect a row with lat, lon, its value and its EXCESS over
its bar; the bars are the owner's numbers, each read from its law site,
:func:`law_bars`):

- ``roads``: every mapped vehicle road (the road layer's feeds) inside the
  sweep circle, sampled on the surface every :data:`STEP_M`: a ``step``
  between two samples over the ground bar (0.5 m; one over a storey is a
  ``wall`` -- the road runs into a wall or terrain, continuity broken), a
  ``grade`` over :data:`GRADE_WINDOW_M` steeper than the road-on-steep-
  ground cap (``law.tables.road_terrain_cap``; its excess is the metres
  over that cap across the window), a ``cross_slope`` (the drop across
  :data:`ROAD_HALF_M` each side) past the service road's transverse cap by
  more than the ground bar.  A sample under a mapped bridge, in a retaining
  wall or deck ring, or a pair on a claimed mouth's face is never read
  (``drawn_roads.masked_sampler`` and the road layer's own face test).
- ``pedestrian``: footways, paths, pedestrian ways: a step over the kerb
  height (``DeckGenLaw.kerb_h_m``) -- a person trips where no kerb is drawn.
- ``objects``: off a drawn-gate reading: the objects layer's FAIL sites and
  the observer card's foot residual (floating / buried), post bottoms,
  ground through floor and connector-end lines (``drawn_observer``).
- ``airside``: the card's airside-flush and contact-on-pad lines (the
  census's lawful-grade families stay the gate's; this card never re-judges
  them).
- ``mesh_vs_patch``: the gate's patch->drawn sites (the sim draws other
  than the lawful patch).
- ``site_roads``: the gate's own ``--site`` road layer runs over the bar.

Score: each defect weighs ``min(excess / bar, WEIGHT_CAP)`` (visibility
units: a 32 m connector end never drowns a hundred kerbs); a family's score
is the sum, the card's the sum of its families.  Lower is better.
:func:`diff` compares only the families BOTH cards measured (one side's
alone are named, never scored) and lists the rows new or worse by more than
their bar, joined by kind and place (:data:`JOIN_M`).

NOT MEASURED (named on every card): headroom under covered roofs and
portals; vehicles / people standing on a surface.

``drawn_gate.py ... --navscore [R]`` adds ``rep["navscore"]`` swept on the
drawn mesh; ``drawn_navscore.py READING.json`` scores any gate reading
(``--json``), with a sweep on a tile DSF (``--dsf``) or a patch's own surface
(``--patch-surface``: a PREDICTION, its face edges upper bounds), and diffs
against a control's card (``--against``).  Nothing here names an airport.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

if __name__ == "__main__":
    _here = os.path.dirname(os.path.abspath(__file__))
    for _p in (_here, os.path.dirname(_here),
               os.path.join(os.path.dirname(os.path.dirname(_here)), "src")):
        if _p not in sys.path:
            sys.path.insert(0, _p)

__all__ = ["STEP_M", "GRADE_WINDOW_M", "ROAD_HALF_M", "WEIGHT_CAP", "JOIN_M",
           "law_bars", "patch_circle", "sweep", "gate_card", "measured_kinds",
           "reading_rows", "score", "diff", "print_card",
           "print_diff", "main"]

#: road samples every this many metres (the road layer's step)
STEP_M = 1.0
#: a grade is read over this run length
GRADE_WINDOW_M = 10.0
#: the cross-slope is read this far each side of a road's line
ROAD_HALF_M = 3.0
#: ... and of a footway's
FOOT_HALF_M = 1.0
#: one defect weighs at most this many visibility units
WEIGHT_CAP = 10.0
#: rows of two cards within this distance are one place
JOIN_M = 10.0
#: worst rows kept per family on the printed card
TOP_N = 10
#: footway kinds (OSM ``highway``); ``steps`` are authored steps, never read
FOOT_KINDS = ("footway", "pedestrian", "path", "cycleway", "corridor", "platform")
_M_PER_DEG = 111320.0
NOT_MEASURED = {
    "clearance": "headroom under covered roofs / portals over a road: not read",
    "vehicles_people": "vehicles / people on a surface: the placement plan does not name them",
}
_CARD_OBJECT_LINES = ("O6_foot_residual", "O5_post_bottoms", "O7_ground_through_floor",
                      "O1_connector_end")
_CARD_AIRSIDE_LINES = ("O2_airside_flush", "O3_contact_on_pad")


def law_bars(icao: str | None = None) -> dict:
    """The owner's numbers this card judges by, each from its one site."""
    from auto_patch_v2.law import Law
    from auto_patch_v2.law.deck_gen_schema import DeckGenLaw
    from auto_patch_v2.law.tables import road_terrain_cap, role_cap, storey_m
    from drawn_site import GROUND_BAR_M, PAVEMENT_BAR_M
    law = Law.for_airport(icao or "")
    return {"ground_m": GROUND_BAR_M, "pavement_m": PAVEMENT_BAR_M,
            "kerb_m": float(DeckGenLaw.kerb_h_m), "storey_m": float(storey_m(law)),
            "grade": float(road_terrain_cap(law)),
            "transverse": float(role_cap(law, "service_road").transverse)}


def _row(fam, kind, lat, lon, value, bar, **extra) -> dict:
    return dict({"family": fam, "kind": kind, "lat": round(float(lat), 6),
                 "lon": round(float(lon), 6), "value": round(float(value), 2),
                 "bar": bar, "excess": round(abs(float(value)) - bar, 2)}, **extra)


# -- the sweep: every mapped way on the surface ----------------------------

class _Hits:
    """Defect rows of one run; hits of one kind within ``gap`` samples of
    the last fold into their worst (one defect, one row)."""

    def __init__(self, fam, way, hw, run):
        self.fam, self.way, self.hw, self.run, self.last, self.rows = fam, way, hw, run, {}, []

    def add(self, kind, i, value, bar, gap):
        row = _row(self.fam, kind, self.run[i][0], self.run[i][1], value, bar,
                   way=self.way, highway=self.hw)
        prev = self.last.get(kind)
        if prev is not None and i - prev[0] <= gap:
            if row["excess"] > prev[1]["excess"]:
                self.rows[self.rows.index(prev[1])] = row
                prev = (prev[0], row)
            self.last[kind] = (i, prev[1])
            return
        self.rows.append(row)
        self.last[kind] = (i, row)


def _steps(h, zs, bar, storey):
    for i in range(1, len(zs)):
        a, b = zs[i - 1], zs[i]
        if math.isfinite(a) and math.isfinite(b) and abs(b - a) > bar:
            h.add("wall" if abs(b - a) > storey else "step", i - 1, abs(b - a), bar, 0)


def _grades(h, zs, bar, cap, ground):
    w = int(round(GRADE_WINDOW_M / STEP_M))
    for i in range(0, len(zs) - w, max(1, w // 2)):
        seg = zs[i:i + w + 1]
        if not all(math.isfinite(z) for z in seg) or any(
                abs(seg[k + 1] - seg[k]) > bar for k in range(w)):
            continue                      # a step there is the step's row
        over = abs(seg[-1] - seg[0]) - cap * w * STEP_M
        if over > 0:
            h.add("grade", i, ground + over, ground, w)


def _cross(h, run, drawn, half, bar, transverse):
    kx = _M_PER_DEG * math.cos(math.radians(run[0][0]))
    every = max(1, int(round(GRADE_WINDOW_M / STEP_M)) // 2)
    for i in range(1, len(run) - 1, every):
        (la0, lo0), (la1, lo1) = run[i - 1], run[i + 1]
        dx, dy = (lo1 - lo0) * kx, (la1 - la0) * _M_PER_DEG
        L = math.hypot(dx, dy)
        if L <= 0:
            continue
        nx, ny = -dy / L * half, dx / L * half
        la, lo = run[i]
        zl = drawn(lo + nx / kx, la + ny / _M_PER_DEG)
        zr = drawn(lo - nx / kx, la - ny / _M_PER_DEG)
        if not (math.isfinite(zl) and math.isfinite(zr)):
            continue
        drop = abs(zl - zr) - transverse * 2 * half
        if drop > bar:
            h.add("cross_slope", i, drop, bar, 2 * every)


def sweep(sample, osm_root, centre, radius_m, side=None, decks=(), bars=None) -> dict:
    """``{"roads": {...}, "pedestrian": {...}}``: every mapped road and
    footway within ``radius_m`` of ``centre`` (lat, lon) read on
    ``sample(lon, lat)`` (module doc); each family carries its rows, the
    metres read and the samples left unread."""
    import drawn_roads as DR
    bars = bars or law_bars()
    lat, lon = centre
    mouths, floors = DR.claimed_mouths(side), DR.floor_rings(side)
    straddles = DR._straddles(mouths, lat, floors) if mouths or floors else None
    out = {}
    for fam, kinds, bar, half in (("roads", None, bars["ground_m"], ROAD_HALF_M),
                                  ("pedestrian", FOOT_KINDS, bars["kerb_m"], FOOT_HALF_M)):
        bridges: list = []
        ways = DR.road_lines(osm_root, lat, lon, radius_m, bridges, kinds=kinds)
        drawn, _wall = DR.masked_sampler(sample, lat, lon, bridges, DR.wall_rings(side), decks)
        rows, metres, unread = [], 0.0, 0
        for wid, hw, pts, *tun in ways:
            ends = (tuple(pts[0]), tuple(pts[-1])) if pts else ()
            for run in DR._clip_runs(pts, lat, lon, radius_m, STEP_M):
                if len(run) < 2:
                    continue
                zs = [drawn(lo, la) for la, lo in run]
                if straddles is not None:     # a claimed mouth's face is no step
                    for i in range(1, len(run)):
                        if straddles(wid, run[i - 1], run[i], ends, bool(tun and tun[0])):
                            zs[i] = float("nan")
                metres += STEP_M * (len(run) - 1)
                unread += sum(1 for z in zs if not math.isfinite(z))
                h = _Hits(fam, wid, hw, run)
                _steps(h, zs, bar, bars["storey_m"])
                _grades(h, zs, bar, bars["grade"], bars["ground_m"])
                _cross(h, run, drawn, half, bar, bars["transverse"])
                rows += h.rows
        out[fam] = {"rows": rows, "metres": round(metres), "unread": unread, "ways": len(ways)}
    return out


# -- a drawn-gate reading's own layers -------------------------------------

def _card_rows(card, out):
    lines = card.get("lines") or {}
    for fam, names in (("objects", _CARD_OBJECT_LINES), ("airside", _CARD_AIRSIDE_LINES)):
        rows = out.setdefault(fam, [])
        for name in names:
            line = lines.get(name) or {}
            vals = line.get("values") or {}
            for key in line.get("failing") or ():
                v = vals.get(key) or {}
                if "lat" in v:
                    rows.append(_row(fam, name, v["lat"], v["lon"], v.get("v", 0.0),
                                     v.get("bar") or line.get("bar") or 0.5,
                                     group=key, landmark=v.get("landmark")))


def measured_kinds(rep: dict) -> dict:
    """``{family: [kinds]}``: the card lines a reading MEASURED (a line with
    no values -- an older card's R1 data -- is not compared, never read as
    zero defects)."""
    lines = (rep.get("scorecard") or {}).get("lines") or {}
    return {fam: [n for n in names if (lines.get(n) or {}).get("values")]
            + (["objects_site"] if fam == "objects" else [])
            for fam, names in (("objects", _CARD_OBJECT_LINES),
                               ("airside", _CARD_AIRSIDE_LINES))} if lines else {}


def reading_rows(rep: dict) -> dict:
    """``{family: [rows]}`` off a drawn-gate reading (``--json``); a family
    the reading did not measure is absent."""
    out: dict = {}
    p2d = rep.get("patch_to_drawn") or {}
    if "nodes" in p2d:
        out["mesh_vs_patch"] = [
            _row("mesh_vs_patch", "+".join(s.get("roles") or ()) or "node", s["lat"], s["lon"],
                 s.get("delta", 0.0), s.get("bar", 0.5), node=s.get("node"))
            for s in p2d.get("sites") or ()]
    objs = rep.get("objects") or {}
    if objs.get("sites") is not None and rep.get("scorecard"):
        out["objects"] = [
            _row("objects", "objects_site", s["lat"], s["lon"],
                 abs(s.get("delta") or 0.0) + 0.5, 0.5, site=s.get("site"))
            for s in objs["sites"] if s.get("verdict") == "FAIL" and "lat" in s]
        _card_rows(rep["scorecard"], out)
    roads = rep.get("roads") or {}
    if roads.get("sites"):
        bar = roads.get("bar_m", 0.5)
        out["site_roads"] = [
            _row("site_roads", "step", o["lat"], o["lon"], o["max_step_m"], bar,
                 site=s["site"], way=o.get("way"), highway=o.get("highway"))
            for s in roads["sites"] for o in s.get("over_bar") or ()]
    return out


# -- the card ---------------------------------------------------------------

def _weight(row) -> float:
    return min(max(row["excess"], 0.0) / max(row["bar"], 1e-6), WEIGHT_CAP)


def _tally(rows) -> dict:
    rows = sorted(rows, key=lambda r: (-_weight(r), -r["excess"]))
    kinds: dict = {}
    for r in rows:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    return {"count": len(rows),
            "sum_excess_m": round(sum(max(r["excess"], 0.0) for r in rows), 2),
            "score": round(sum(_weight(r) for r in rows), 1), "by_kind": kinds,
            "worst": rows[:TOP_N], "rows": rows}


def score(rep: dict | None = None, swept: dict | None = None, label: str = "",
          surface: str = "drawn mesh") -> dict:
    """The card of a gate reading ``rep`` and an optional :func:`sweep`."""
    fams = dict(reading_rows(rep or {}))
    extra = {}
    missing = {}
    for fam, got in (swept or {}).items():
        if not got["ways"]:
            missing[fam] = "no mapped way of this family in the road feeds the build read"
            continue
        fams[fam] = got["rows"]
        extra[fam] = {k: got[k] for k in ("metres", "unread", "ways")}
    card = {"label": label, "icao": (rep or {}).get("icao"), "surface": surface,
            "families": {}, "not_measured": dict(NOT_MEASURED, **missing)}
    kinds = measured_kinds(rep or {})
    for fam, rows in fams.items():
        card["families"][fam] = dict(_tally(rows), **extra.get(fam, {}))
        if fam in kinds:
            card["families"][fam]["measured_kinds"] = kinds[fam]
    card["score"] = round(sum(f["score"] for f in card["families"].values()), 1)
    return card


def _joined(row, base_rows):
    kx = _M_PER_DEG * math.cos(math.radians(row["lat"]))
    best = None
    for b in base_rows:
        if b["kind"] != row["kind"]:
            continue
        d = math.hypot((b["lon"] - row["lon"]) * kx, (b["lat"] - row["lat"]) * _M_PER_DEG)
        if d <= JOIN_M and (best is None or b["excess"] > best["excess"]):
            best = b
    return best


def diff(card: dict, base: dict) -> dict:
    """``card`` against its control ``base``: per family both measured the
    count / excess / score pairs and the rows new or worse by more than
    their bar; the verdict on the shared families' score."""
    fams, only = {}, sorted(set(card["families"]) ^ set(base["families"]))
    for fam in sorted(set(card["families"]) & set(base["families"])):
        a, b = card["families"][fam], base["families"][fam]
        ka, kb = a.get("measured_kinds"), b.get("measured_kinds")
        if ka is not None or kb is not None:      # only the lines both measured
            both = set(ka if ka is not None else kb) & set(kb if kb is not None else ka)
            a = dict(a, **_tally([r for r in a["rows"] if r["kind"] in both]))
            b = dict(b, **_tally([r for r in b["rows"] if r["kind"] in both]))
            skipped = sorted(set(ka or ()) ^ set(kb or ()))
            if skipped:
                only.append(f"{fam}:" + "+".join(skipped))
        worse = []
        for r in a["rows"]:
            j = _joined(r, b["rows"])
            if j is None or r["excess"] > j["excess"] + r["bar"]:
                worse.append(dict(r, control=None if j is None else j["value"]))
        fams[fam] = {"count": [b["count"], a["count"]],
                     "sum_excess_m": [b["sum_excess_m"], a["sum_excess_m"]],
                     "score": [b["score"], a["score"]],
                     "delta": round(a["score"] - b["score"], 1),
                     "new_or_worse": _tally(worse)["rows"][:TOP_N]}
    s_b = round(sum(f["score"][0] for f in fams.values()), 1)
    s_a = round(sum(f["score"][1] for f in fams.values()), 1)
    return {"score": [s_b, s_a], "delta": round(s_a - s_b, 1),
            "verdict": "BETTER" if s_a < s_b else "WORSE" if s_a > s_b else "SAME",
            "families": fams, "not_compared": only}


def print_card(card: dict, top: int = 5) -> None:
    print(f"NAVIGABILITY {card.get('icao') or ''} {card.get('label') or ''} "
          f"[{card['surface']}]: score {card['score']} (lower is better)")
    for fam, f in card["families"].items():
        km = f" over {f['metres'] / 1000:.1f} km" if "metres" in f else ""
        print(f"  {fam:14s} {f['count']:5d} defects{km}, excess {f['sum_excess_m']} m, "
              f"score {f['score']}  {f['by_kind']}")
        for r in f["worst"][:top]:
            print(f"      {r['kind']:24s} {r['value']:+8.2f} m (bar {r['bar']}) "
                  f"at {r['lat']}, {r['lon']}")
    for k, why in card["not_measured"].items():
        print(f"  NOT MEASURED {k}: {why}")


def print_diff(d: dict, top: int = 5) -> None:
    print(f"NAVIGABILITY vs control: {d['score'][0]} -> {d['score'][1]} "
          f"({d['delta']:+}) {d['verdict']}")
    for fam, f in d["families"].items():
        print(f"  {fam:14s} defects {f['count'][0]} -> {f['count'][1]}, excess "
              f"{f['sum_excess_m'][0]} -> {f['sum_excess_m'][1]} m, score "
              f"{f['score'][0]} -> {f['score'][1]} ({f['delta']:+})")
        for r in f["new_or_worse"][:top]:
            print(f"      new/worse {r['kind']:22s} {r['value']:+8.2f} m (control "
                  f"{r['control']}) at {r['lat']}, {r['lon']}")
    if d["not_compared"]:
        print(f"  not compared (one side only): {', '.join(d['not_compared'])}")


def gate_card(rep: dict, sample, patch: str, icao: str) -> dict:
    """``drawn_gate.py --navscore``: the card of a gate reading ``rep`` with
    the sweep on its drawn mesh (``sample(lon, lat)``) over the patch's
    circle (:func:`patch_circle`), the sidecar's masks read."""
    import O4_File_Names as FNAMES
    try:
        side = json.load(open(patch + ".axes.json", encoding="utf-8"))
    except (OSError, ValueError):
        side = {}
    centre, radius = patch_circle(patch)
    card = score(rep, sweep(sample, FNAMES.OSM_dir, centre, radius, side,
                            bars=law_bars(icao)), "drawn gate", "drawn mesh")
    card["icao"] = icao
    return card


# -- entry ------------------------------------------------------------------

def patch_circle(patch):
    """``((lat, lon), radius m)``: the circle about the patch's extent."""
    import drawn_check as DC
    b = DC.patch_bbox(patch, 0.0)
    lat = (b[1] + b[3]) / 2
    kx = _M_PER_DEG * math.cos(math.radians(lat))
    radius = 0.5 * math.hypot((b[2] - b[0]) * kx, (b[3] - b[1]) * _M_PER_DEG)
    return (float(lat), float((b[0] + b[2]) / 2)), float(radius)


def _centre(args):
    """The sweep circle: ``--centre`` / ``--radius``, else the patch's."""
    circle = patch_circle(args.patch) if args.patch else (None, None)
    if args.centre:
        circle = (tuple(float(v) for v in args.centre.split(",")), circle[1])
    if circle[0] is None:
        raise SystemExit("a sweep needs --centre LAT,LON or --patch")
    return circle[0], args.radius or circle[1] or 2500.0


def _surface(args):
    """``(sample(lon, lat), label)`` of the sweep's surface."""
    centre = args.centre_ll
    if args.dsf:
        import drawn_check as DC
        d = args.radius / _M_PER_DEG
        k = d / max(0.2, math.cos(math.radians(centre[0])))
        mesh = DC.drawn_mesh([DC.stream_dsf(args.dsf)],
                             (centre[1] - k, centre[0] - d, centre[1] + k, centre[0] + d))
        return (lambda x, y: DC.mesh_z(mesh, x, y)), "drawn mesh"
    from patch_faces import PatchFaces
    pf = PatchFaces(args.patch, centre, args.radius + 60.0, standoff=3.0)

    def sample(x, y):
        z = pf.elevation_at_or_none(y, x)
        return float("nan") if z is None else float(z)
    return sample, "patch surface (PREDICTION)"


def main(argv=None) -> int:
    # the console is UTF-8 before anything prints (#171, #125)
    import O4_Console_Encoding as _o4console
    _o4console.configure_console_streams()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("reading", nargs="?", help="a drawn_gate --json reading")
    ap.add_argument("--icao", default=None, help="the law's airport (default: the reading's)")
    ap.add_argument("--dsf", default=None, help="sweep roads / footways on this tile DSF")
    ap.add_argument("--patch-surface", action="store_true",
                    help="sweep on --patch's own surface (a prediction)")
    ap.add_argument("--patch", default=None, help="the patch (sidecar masks; its surface)")
    ap.add_argument("--centre", default=None, metavar="LAT,LON", help="sweep circle centre")
    ap.add_argument("--radius", type=float, default=None,
                    help="sweep circle radius (m; default the patch's extent, else 2500)")
    ap.add_argument("--label", default="")
    ap.add_argument("--json", default=None, help="write the card here")
    ap.add_argument("--against", default=None, metavar="CARD.json", help="a control's card")
    ap.add_argument("--top", type=int, default=5)
    args = ap.parse_args(argv)
    if args.patch_surface and not args.patch:
        ap.error("--patch-surface needs --patch")
    rep = json.load(open(args.reading, encoding="utf-8")) if args.reading else {}
    icao = args.icao or rep.get("icao")
    swept, surface = None, "gate reading only"
    if args.dsf or args.patch_surface:
        import O4_File_Names as FNAMES
        args.centre_ll, args.radius = _centre(args)
        side = {}
        if args.patch:
            try:
                side = json.load(open(args.patch + ".axes.json", encoding="utf-8"))
            except (OSError, ValueError):
                side = {}
        sample, surface = _surface(args)
        swept = sweep(sample, FNAMES.OSM_dir, args.centre_ll, args.radius, side,
                      bars=law_bars(icao))
    card = score(rep, swept, args.label, surface)
    card["icao"] = icao
    print_card(card, args.top)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(card, fh, indent=1)
    if args.against:
        print_diff(diff(card, json.load(open(args.against, encoding="utf-8"))), args.top)
    return 0


if __name__ == "__main__":
    sys.exit(main())

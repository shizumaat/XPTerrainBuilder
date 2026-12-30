"""NO STEP ALONG A ROAD OR A RAIL (docs/SEATING-CONTRACT.md, check C9, bar 0;
owner 2026-12-11, 12-12, 12-23) -- family ``way_step``.

``pipeline/publication.way_profiles`` walks the solved surface along every mapped at-grade road
and railway of the airport (``airport/road_ways``: no bridge, no tunnel; none
under a building's roof, none on a model's deck: ``geom/ramp_grade.on_a_deck``)
at one metre and :func:`read_ways` records each place where two neighbouring
points stand further apart than the way's own top grade carries over their distance
(a road ``law.tables.road_terrain_cap``, a railway
``[tunnel] rail_ramp_max_grade``) plus the contract's contact bar.  A wall or a
pad's edge across the way is no excuse.  The records are published
(``way_step``); :func:`way_step` is v2 verify's reader of them, the census has
the same rows (``check_grade_lib/families/way_step``).

It reads each railway as one track too: the length on the patch over the
grade rail is aimed at, and over its ceiling (sidecar ``rail_grade``)."""
from __future__ import annotations

import numpy as np

from ..geom.ramp_grade import WAY_STEP_M as STEP_M
from ..geom.ramp_grade import on_a_deck
from .frame import Patch, Row, row

__all__ = ["FAMILY_WAY_STEP", "CONTACT_M", "STEP_M", "read_ways", "way_lines", "way_step"]

FAMILY_WAY_STEP = "way_step"
#: the contract's contact bar on pavement (C3, C4, C8), added to what the
#: grade carries over one sample
CONTACT_M = 0.05
#: metres of track one grade is read over (a rail vehicle's own length)
_TRACK_M = 20.0


def read_ways(profiles, law, to_ll) -> tuple[list[dict], dict]:
    """Of the ways' ``(kind, way, xy, z, may be on a deck)``
    (``pipeline/publication.way_profiles``):
    ``([{kind, way, class, rise_m, over_m, z, x, y, lat, lon}, ...], {metres,
    over_aim_m, over_cap_m, worst, lat, lon})``: the steps, worst first, one
    record per place (consecutive samples over the bar the same way are one), a
    place two ways share once; and the railways on the patch, their grade read
    over ``_TRACK_M`` of track."""
    from ..law.tables import storey_m, way_caps
    tn, caps = law.tables.structures.tunnel, way_caps(law)
    out: dict[tuple, dict] = {}
    rail = {"metres": 0, "over_aim_m": 0, "over_cap_m": 0, "worst": 0.0}
    for kind, w, xy, h, may in profiles:
        h = np.where(on_a_deck(xy, h, caps["road"], storey_m(law), may), np.nan, h)
        if kind == "rail":
            _track(rail, xy, h, float(tn.rail_ramp_grade), caps["rail"], to_ll)
        d = np.diff(h)
        excess = np.abs(d) - caps[kind] * np.hypot(*np.diff(xy, axis=0).T) - CONTACT_M
        up = np.where(excess > 0.0, np.sign(d), 0.0)        # (nan: off the patch)
        for run in np.split(np.arange(len(d)), np.flatnonzero(np.diff(up)) + 1):
            if not len(run) or not up[run[0]]:
                continue
            k = run[int(excess[run].argmax())]
            x, y = xy[k:k + 2].mean(0)
            lat, lon = to_ll(x, y)
            rec = {"kind": kind, "way": str(w.id),
                   "class": str(w.tags.get("highway" if kind == "road" else "railway")),
                   "rise_m": round(float(h[run[-1] + 1] - h[run[0]]), 3),
                   "over_m": round(float(excess[k]), 3), "z": round(float(h[k]), 2),
                   "x": round(float(x), 2), "y": round(float(y), 2),
                   "lat": round(float(lat), 7), "lon": round(float(lon), 7)}
            out.setdefault((kind, round(rec["lat"], 5), round(rec["lon"], 5)), rec)
    return sorted(out.values(), key=lambda r: -r["over_m"]), rail


def _track(rail: dict, xy, h, aim: float, cap: float, to_ll) -> None:
    """Add one railway's profile ``h`` to :func:`read_ways`' rail record."""
    n = int(_TRACK_M / STEP_M)
    rail["metres"] += int(np.isfinite(h).sum())
    g = np.abs(h[n:] - h[:-n]) / _TRACK_M
    rail["over_aim_m"] += int((g > aim).sum())
    rail["over_cap_m"] += int((g > cap).sum())
    if len(g) and np.nanmax(g, initial=0.0) > rail["worst"]:
        k = int(np.nanargmax(g))
        lat, lon = to_ll(*xy[k + n // 2])
        rail.update(worst=round(float(g[k]), 4), lat=round(float(lat), 6),
                    lon=round(float(lon), 6))


def way_lines(icao: str, pub) -> list[str]:
    """The log's lines of :func:`read_ways`' published records."""
    out = []
    for kind in ("road", "rail"):
        at = [r for r in pub["way_step"] if r["kind"] == kind]
        out.append(f"[{icao}] C9 {kind} steps: {len(at)} place(s)" + "".join(
            f"; {r['over_m'] + CONTACT_M:.2f} m at {r['lat']:.6f},{r['lon']:.6f}"
            for r in at[:10]))
    return [*out, f"[{icao}] rail as one track: {pub['rail_grade']}"]


def way_step(p: Patch) -> list[Row]:
    """One row per published record (module doc)."""
    return [row(FAMILY_WAY_STEP, (r["kind"],), "groundside", float(r["over_m"]), None, None, None,
                p.to_m(r["lat"], r["lon"]), p.to_m(r["lat"], r["lon"]), f"osm:{r['way']}",
                r["class"], lat=float(r["lat"]), lon=float(r["lon"]))
            for r in p.publication.get(FAMILY_WAY_STEP) or ()]

"""THE PAD CENSUS (spec ``beta12-seating-core-20261207`` §4.2 G3a; library
of ``tools/underside_census.py --pads``).  Reads only; mints nothing.

Per capture: TODAY's building pads (the planar map's ``building`` faces,
``constraints/pads._pad_polys``, one per base ref) against the pads the G3
mint would make (§4.1): one per accepted level (and the root) of every
seated, non-excepted group (``airport/group_record.build``, the pack
stage's own builder), on that level's own footprint rings.

The §4.1 mitigation is applied as written: a footprint piece within
``[design] pad_frontage_m`` of the airside union
(``constraints/cluster_pad.airside_union``) is never minted on its
footprint -- for a group with a pad today it keeps today's outline
(``kept``), for a group with none it is listed (``fronting``).  A group
whose root area is under ``level_min_m2`` gets no pad (``small_root``),
nor does a group whose authored base is one plane (``sloped_base``: §4.1,
11-19o; listed ``sloped``, today's pad and its plane path stay).
G3b mints in the patch only: a piece less than half inside the planar
map's faces (:func:`patch_of`) is counted ``outside``, not minted.

* ``new`` (G3b): the minted pieces of groups with no pad today.
* ``reminted`` (G3c): the minted pieces of groups with a pad today; today's
  non-fronting pads they cover are what they replace.
* vertex growth: the ring vertices of the minted pieces (minus, for G3c,
  those of the replaced pads) over the planar map's vertex count.
* overlaps: the raw footprint pieces on the airside union (the STOP
  witness: a minted piece on it is a STOP), minted pieces of two groups on
  one another, new pieces on today's pads."""
from __future__ import annotations

import pickle
import typing as _t

#: a group "has a pad today" when today's pads cover this much of it (m2)
TODAY_MIN_M2 = 1.0
#: an overlap smaller than this is a shared edge, not an overlap (m2)
OVERLAP_MIN_M2 = 0.01
#: a minted piece under this is reported (spec §4.2: pieces under 50 m2)
SMALL_M2 = 50.0
#: vertex growth over this at any capture is a STOP (spec §4.2)
GROWTH_STOP = 0.10
#: listed sites per kind
SITES = 12


def level_polygon(rings: _t.Sequence, to_xy: _t.Callable):
    """The plan polygon of a level's ``rings`` (lat/lon; exteriors and
    holes as separate rings, ``group_record._rings``), even-odd."""
    import numpy as np
    from shapely.geometry import Polygon
    out = Polygon()
    for r in rings:
        if len(r) < 4:
            continue
        a = np.asarray(r, float)
        x, y = to_xy(a[:, 1], a[:, 0])
        p = Polygon(list(zip(x.tolist(), y.tolist(), strict=True)))
        if not p.is_valid:
            p = p.buffer(0.0)
        out = out.symmetric_difference(p)
    return out


def pieces_of(geom) -> list:
    """The polygons of ``geom`` with area."""
    return [p for p in getattr(geom, "geoms", [geom])
            if p.geom_type == "Polygon" and not p.is_empty and p.area > 0.0]


def ring_vertices(poly) -> int:
    """Vertices of a polygon's rings (closing point not counted)."""
    return len(poly.exterior.coords) - 1 + sum(len(h.coords) - 1 for h in poly.interiors)


def today_pads(pm, law) -> dict[str, tuple[_t.Any, int]]:
    """``{base ref: (plan polygon, ring vertices)}`` of today's building
    pads (lower slices folded into their root by ``pad_base_ref``)."""
    from auto_patch_v2.constraints.pads import _pad_polys
    from auto_patch_v2.model.planar import pad_base_ref
    from shapely.ops import unary_union
    polys: dict[str, list] = {}
    verts: dict[str, set] = {}
    for _fid, ref, group, poly in _pad_polys(pm, law):
        b = str(pad_base_ref(ref))
        polys.setdefault(b, []).append(poly)
        verts.setdefault(b, set()).update(group)
    return {b: (unary_union(ps), len(verts[b])) for b, ps in polys.items()}


def patch_of(pm, law):
    """The union of every face of the planar map (the patch's plan)."""
    from auto_patch_v2.constraints.pads import view
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    vw = view(pm, law)
    ps = []
    for fid in pm.faces:
        ring = vw.rings.get(fid) if hasattr(vw.rings, "get") else vw.rings[fid]
        if ring is None or len(ring) < 3:
            continue
        g = Polygon([vw.xy[v] for v in ring])
        ps.append(g if g.is_valid else g.buffer(0.0))
    return unary_union(ps) if ps else None


def mint(recs, to_xy, air, frontage: float, level_min: float) -> dict:
    """The G3 pieces per group (module doc), before today's pads are read:
    ``{"groups": {gid: {"pieces": [(kind, y, polygon, dist to airside)],
    "foot": union}}, "small_root": [gid, ...], "sloped": [gid, ...],
    "frontage": m}``."""
    from shapely.ops import unary_union
    out, small, sloped = {}, [], []
    for r in recs:
        if r.excepted or not r.levels:
            continue
        if r.levels[0].area_m2 < level_min:
            small.append(r.gid)
            continue
        if getattr(r, "sloped_base", False):
            sloped.append(r.gid)
            continue
        got = []
        for lv in r.levels:
            if lv.kind != "root" and not lv.accepted:
                continue
            for p in pieces_of(level_polygon(lv.rings, to_xy)):
                d = float(p.distance(air)) if air is not None else float("inf")
                got.append((lv.kind, lv.y, p, d))
        if got:
            out[r.gid] = {"pieces": got, "foot": unary_union([g[2] for g in got])}
    return {"groups": out, "small_root": small, "sloped": sloped, "frontage": frontage}


def _site(poly, to_ll) -> tuple[float, float]:
    c = poly.representative_point()
    lo, la = to_ll([c.x], [c.y])
    return (round(float(la[0]), 6), round(float(lo[0]), 6))


def _counters() -> dict:
    res: dict[str, _t.Any] = {k: 0 for k in (
        "groups_seated", "groups_today", "groups_gain", "new", "reminted", "kept",
        "fronting", "outside", "small", "new_v", "reminted_v", "air_raw", "air_minted",
        "on_today_other")}
    res.update({k: 0.0 for k in ("new_m2", "reminted_m2", "air_raw_m2", "on_today_other_m2")})
    res["sites"] = {}
    return res


def _group(res: dict, gid: int, g: dict, today: dict, hits: list, air, front: float,
           to_ll, minted: list, replaced: set, patch) -> None:
    """One group's pieces into ``res`` (module doc)."""
    sites = res["sites"]
    cover = {b: g["foot"].intersection(today[b][0]).area for b in hits}
    has = sum(cover.values()) >= TODAY_MIN_M2
    res["groups_seated"] += 1
    res["groups_today"] += has
    gained = False
    gv, gm2 = 0, 0.0
    for kind, y, p, d in g["pieces"]:
        here = _site(p, to_ll)
        if d <= 0.0:
            ov = p.intersection(air).area if air is not None else 0.0
            res["air_raw"] += 1
            res["air_raw_m2"] += ov
            sites.setdefault("air_raw", []).append((gid, kind, y, round(p.area, 1),
                                                    round(ov, 1), *here))
        if d < front:
            res["kept" if has else "fronting"] += 1
            if not has:
                sites.setdefault("fronting", []).append((gid, kind, y, round(p.area, 1),
                                                         round(d, 2), *here))
            continue
        if patch is not None and p.intersection(patch).area < 0.5 * p.area:
            res["outside"] += 1
            continue
        key = "reminted" if has else "new"
        res[key] += 1
        res[key + "_m2"] += p.area
        res[key + "_v"] += ring_vertices(p)
        gv += ring_vertices(p)
        gm2 += p.area
        res["air_minted"] += d <= 0.0
        if p.area < SMALL_M2:
            res["small"] += 1
            sites.setdefault("small", []).append((gid, kind, y, round(p.area, 1), *here))
        minted.append((gid, p))
        gained = gained or not has
        if not has:
            for b in hits:
                a = p.intersection(today[b][0]).area
                if a > OVERLAP_MIN_M2:
                    res["on_today_other"] += 1
                    res["on_today_other_m2"] += a
                    sites.setdefault("on_today", []).append((gid, kind, y, b, round(a, 1),
                                                             *here))
    if has:
        replaced.update(b for b, a in cover.items() if a >= TODAY_MIN_M2
                        and (air is None or today[b][0].distance(air) >= front))
    res["groups_gain"] += gained
    if gv:
        sites.setdefault("growth", []).append(
            (gid, "remint" if has else "new", gv, round(gm2, 1),
             *_site(g["foot"], to_ll)))


def _between(minted: list, to_ll) -> tuple[int, float, list]:
    """Minted pieces of two groups overlapping: ``(pairs, m2, sites)``."""
    from shapely.strtree import STRtree
    if not minted:
        return 0, 0.0, []
    mt = STRtree([p for _g, p in minted])
    pairs, m2, sites = 0, 0.0, []
    for i, (gid, p) in enumerate(minted):
        for j in mt.query(p):
            if j <= i or minted[j][0] == gid:
                continue
            a = p.intersection(minted[j][1]).area
            if a > OVERLAP_MIN_M2:
                pairs += 1
                m2 += a
                sites.append((gid, minted[j][0], round(a, 1), *_site(p, to_ll)))
    return pairs, m2, sites


def judge(m: dict, today: dict, air, n_vertices: int, to_ll, patch=None) -> dict:
    """The census of one mint against today's pads (module doc)."""
    from shapely.strtree import STRtree
    refs = list(today)
    tree = STRtree([today[b][0] for b in refs]) if refs else None
    res = _counters()
    minted: list[tuple[int, _t.Any]] = []
    replaced: set[str] = set()
    for gid, g in m["groups"].items():
        hits = [] if tree is None else [refs[i] for i in tree.query(g["foot"])]
        _group(res, gid, g, today, hits, air, m["frontage"], to_ll, minted, replaced,
               patch)
    pairs, pair_m2, between = _between(minted, to_ll)
    if between:
        res["sites"]["between"] = between
    nv = max(n_vertices, 1)
    res.update(between=pairs, between_m2=pair_m2, n_vertices=n_vertices,
               today=len(today), today_m2=sum(v[0].area for v in today.values()),
               today_v=sum(v[1] for v in today.values()), replaced=len(replaced),
               replaced_v=sum(today[b][1] for b in replaced),
               small_root=len(m["small_root"]), sloped=list(m.get("sloped", ())))
    res["growth_b"] = res["new_v"] / nv
    res["growth_bc"] = (res["new_v"] + res["reminted_v"] - res["replaced_v"]) / nv
    res["stop"] = [s for s, bad in (
        ("new pad on the airside union", res["air_minted"] > 0),
        (f"G3b vertex growth over {GROWTH_STOP:.0%}", res["growth_b"] > GROWTH_STOP),
        (f"G3 vertex growth over {GROWTH_STOP:.0%}", res["growth_bc"] > GROWTH_STOP)) if bad]
    for k, rows in res["sites"].items():
        col = 2 if k in ("between", "growth") else 3
        rows.sort(key=lambda s, c=col: -float(s[c]) if isinstance(s[c], (int, float)) else 0.0)
    return res


def pads_of(path: str) -> dict:
    """``--pads`` over one capture pickle (module doc)."""
    import time

    from auto_patch_v2.airport import group_record as _grec
    from auto_patch_v2.airport.unit_perimeter import projector
    from auto_patch_v2.constraints.cluster_pad import airside_union
    from auto_patch_v2.law import Law
    t = time.perf_counter()
    with open(path, "rb") as fh:
        cap = pickle.load(fh)
    icao, airport, pm = cap["icao"], cap["airport"], cap["pm"]
    del cap
    law = Law.for_airport(icao)
    recs, _st = _grec.build(airport, law)
    to_xy, to_ll = projector(airport.frame)
    air = airside_union(pm, law)
    m = mint(recs, to_xy, air, float(law.tables.emit.design.pad_frontage_m),
             float(law.tables.structures.building_pad.level_min_m2))
    res = judge(m, today_pads(pm, law), air, len(pm.vertices), to_ll,
                patch_of(pm, law))
    res.update(icao=icao, capture=path, seconds=round(time.perf_counter() - t, 1),
               frontage_m=m["frontage"])
    return res


HEAD = ("ICAO", "today", "today_m2", "seated", "w/pad", "gain", "new", "new_m2", "remint",
        "remint_m2", "kept", "front", "out", "airRaw", "airMint", "between", "onToday", "<50m2",
        "dV_b", "dV_bc", "STOP")


def pads_table(results: list[dict]) -> list[str]:
    """One line per capture (:data:`HEAD`)."""
    rows = [HEAD]
    for r in results:
        rows.append((r["icao"], r["today"], f"{r['today_m2']:,.0f}", r["groups_seated"],
                     r["groups_today"], r["groups_gain"], r["new"], f"{r['new_m2']:,.0f}",
                     r["reminted"], f"{r['reminted_m2']:,.0f}", r["kept"], r["fronting"],
                     r["outside"], r["air_raw"], r["air_minted"], r["between"], r["on_today_other"],
                     r["small"], f"{r['growth_b']:.2%}", f"{r['growth_bc']:.2%}",
                     "; ".join(r["stop"]) or "pass"))
    w = [max(len(str(x[i])) for x in rows) for i in range(len(HEAD))]
    return ["  ".join(str(v).rjust(w[i]) for i, v in enumerate(x)) for x in rows]


def pads_lines(r: dict) -> list[str]:
    """The per-capture report: counts, vertex terms and the listed sites."""
    out = [f"== {r['icao']} {r['capture']} ({r['seconds']} s; pad_frontage_m "
           f"{r['frontage_m']:g})",
           f"  today {r['today']} pad(s) {r['today_m2']:,.0f} m2 {r['today_v']} vertices; "
           f"seated groups {r['groups_seated']} ({r['groups_today']} with a pad today, "
           f"{r['groups_gain']} gain one; {r['small_root']} refused, root under level_min_m2; "
           f"sloped level, not handled (11-19o): {r.get('sloped') or 'none'})",
           f"  G3b new {r['new']} piece(s) {r['new_m2']:,.0f} m2 +{r['new_v']} v; G3c "
           f"reminted {r['reminted']} {r['reminted_m2']:,.0f} m2 +{r['reminted_v']} v "
           f"replacing {r['replaced']} pad(s) -{r['replaced_v']} v; kept (fronting, today's "
           f"outline) {r['kept']}; fronting with no pad today (listed) {r['fronting']}; "
           f"outside the patch {r['outside']}",
           f"  planar vertices {r['n_vertices']}: growth G3b {r['growth_b']:.2%}, G3b+c "
           f"{r['growth_bc']:.2%}",
           f"  raw footprint pieces on the airside union {r['air_raw']} "
           f"({r['air_raw_m2']:,.1f} m2), minted on it {r['air_minted']}; minted pieces of two "
           f"groups overlapping {r['between']} ({r['between_m2']:,.1f} m2); new pieces on "
           f"today's pads {r['on_today_other']} ({r['on_today_other_m2']:,.1f} m2); minted "
           f"under {SMALL_M2:g} m2 {r['small']}",
           f"  STOP: {'; '.join(r['stop']) or 'none'}"]
    for k, rows in r["sites"].items():
        out.append(f"  {k} ({len(rows)}): (gid, ..., lat, lon)")
        out += [f"    {s}" for s in rows[:SITES]]
    return out

"""Rows M2 (split in / out of the domain), M3 (standing nodes), M5 (road
grade, open-ground slope) on a control patch and its arm."""
from __future__ import annotations

import numpy as np
import shapely

from .domain import ABSENT, Domain, Grid, Patch, is_domain_ref, load_patch
from .sweeps import OPEN, WALL, Edges

__all__ = ["standing_nodes", "road_steps", "open_slopes", "road_grades", "Attribution"]


class Attribution:
    """What a road defect on the arm stands at (row 2's listing): an
    UNREACHED KERB / LANDING (within ``near_m`` of a withdrawn station), a
    STANDING CONFLICT (of a soft edge), a GENERATED WALL (of a W edge), the
    domain RIM (a standing face's edge: the step stands at the weld), else
    UNLISTED (a step the table does not account for)."""

    def __init__(self, grid: Grid, ed: Edges, records: list, region, patch: Patch,
                 near_m: float = 6.0) -> None:
        from scipy.spatial import cKDTree

        from .sweeps import SOFT as _SOFT
        self.patch, self.near = patch, near_m
        self.trees = {}
        for kind in ("yield_kerb", "yield_landing"):
            ix = [d for r in records if r.kind == kind for d in r.dropped]
            if ix:
                self.trees[kind] = cKDTree(grid.xy[ix])
        for name, cl in (("standing", _SOFT), ("generated", WALL)):
            m = ed.cls == cl
            if m.any():
                self.trees[name] = cKDTree(0.5 * (grid.xy[ed.a[m]] + grid.xy[ed.b[m]]))
        self.rim = region.boundary
        shapely.prepare(self.rim)

    def __call__(self, lat: float, lon: float) -> str:
        x, y = (float(v) for v in self.patch.xy(lat, lon))
        for kind, tree in self.trees.items():
            if tree.query([x, y])[0] <= self.near:
                return kind
        if shapely.distance(self.rim, shapely.Point(x, y)) <= self.near:
            return "rim"
        return "unlisted"


def standing_nodes(ctl: Patch, dom: Domain, arm_path: str) -> dict:
    """M3: every node a standing way of the control carries, read back in
    the arm (lat, lon, level): the count missing or differing."""
    arm = load_patch(arm_path)
    std = set()
    for w in ctl.ways:
        if not is_domain_ref(w.ref):
            std.update(w.nids)
    for ws in ctl.feats.values():
        for w in ws:
            if w.wid not in dom.drop_feature_wids:
                std.update(w.nids)
    missing = sum(n not in arm.nodes for n in std)
    moved = sum(n in arm.nodes and arm.nodes[n] != ctl.nodes[n] for n in std)
    relevel = sum(n in arm.alt and n in ctl.alt and abs(arm.alt[n] - ctl.alt[n]) > 1e-6
                  for n in std)
    return {"standing_nodes": len(std), "missing": missing, "moved_plan": moved,
            "moved_level": relevel}


def road_steps(patch_path: str, sites: list, region, patch: Patch, osm_root: str,
               attribute=None) -> list:
    """M2: ``roadstep.site_row`` per site, every run over the bar split by
    whether its sample lies in the domain (3 m stand-off included)."""
    from drawn_deck_trench import road_decks
    from roadstep import _sidecar, site_row
    side = _sidecar(patch_path)
    decks = road_decks((), patch_path)
    probe = region.buffer(3.0)
    shapely.prepare(probe)
    out = []
    for s in sites:
        row = site_row(patch_path, s, osm_root, side, decks)
        ob = row.get("over_bar", []) or []
        tot = {"in": [0, 0.0], "out": [0, 0.0]}
        for g in ob:
            x, y = patch.xy(g["lat"], g["lon"])
            k = "in" if shapely.contains_xy(probe, float(x), float(y)) else "out"
            g["in_domain"] = k == "in"
            if attribute is not None and k == "in":
                g["at"] = attribute(g["lat"], g["lon"])
            tot[k][0] += 1
            tot[k][1] += float(g["max_step_m"])
        at: dict = {}
        for g in ob:
            if g.get("at"):
                at[g["at"]] = at.get(g["at"], 0) + 1
        out.append({"site": s[0], "verdict": row["verdict"], "count": len(ob), "in_at": at,
                    "sum_m": round(sum(float(g["max_step_m"]) for g in ob), 2),
                    "in_count": tot["in"][0], "in_sum_m": round(tot["in"][1], 2),
                    "out_count": tot["out"][0], "out_sum_m": round(tot["out"][1], 2),
                    "max_step_m": row.get("max_step_m"), "over_bar": ob,
                    "unmeasured": row.get("unmeasured", 0)})
    return out


def open_slopes(grid: Grid, ed: Edges, h: np.ndarray, bank: float, tol: float = 0.005) -> dict:
    """M5 (open ground): the O edges of the solved grid steeper than 1:3."""
    ok = (ed.cls == OPEN) & (grid.kind[ed.a] != ABSENT) & (grid.kind[ed.b] != ABSENT)
    gr = np.abs(h[ed.a] - h[ed.b]) / ed.length
    over = ok & (gr > bank + tol)
    return {"o_edges": int(ok.sum()), "over_1_3": int(over.sum()),
            "max_grade": round(float(np.nanmax(np.where(ok, gr, 0.0))), 4),
            "w_edges": int((ed.cls == WALL).sum())}


def road_grades(arm_path: str, patch: Patch, region, roads, cap: float,
                window_m: float = 10.0, step: float = 1.0, attribute=None) -> dict:
    """M5 (roads): every mapped road line inside the domain sampled every
    ``step`` m on the ARM PATCH's surface (``patch_faces.PatchAtlas``); the
    grade over ``window_m`` and over one step, against the road cap."""
    from patch_faces import PatchAtlas
    atlas = PatchAtlas(arm_path)
    shapely.prepare(region)
    over_w = over_1 = n = 0
    worst = (0.0, None)
    at: dict = {}
    for _wid, _hw, xy in roads.lines:
        line = shapely.LineString(xy)
        for part in shapely.get_parts(line.intersection(region)):
            if part.geom_type != "LineString" or part.length < window_m:
                continue
            d = np.arange(0.0, part.length + 1e-9, step)
            pts = shapely.line_interpolate_point(part, d)
            cx, cy = shapely.get_x(pts), shapely.get_y(pts)
            la, lo = patch.ll(cx, cy)
            z = np.array([atlas.elevation_at_or_none(float(a), float(b)) or np.nan
                          for a, b in zip(la, lo, strict=False)])
            n += len(z)
            g1 = np.abs(np.diff(z)) / step
            over_1 += int(np.nansum(g1 > cap + 1e-3))
            k = int(round(window_m / step))
            if len(z) > k:
                gw = np.abs(z[k:] - z[:-k]) / window_m
                over_w += int(np.nansum(gw > cap + 1e-3))
                if attribute is not None:
                    for i in np.nonzero(gw > cap + 1e-3)[0]:
                        j = i + int(np.nanargmax(np.abs(np.diff(z[i:i + k + 1]))))
                        a = attribute(float(la[j]), float(lo[j]))
                        at[a] = at.get(a, 0) + 1
                i = int(np.nanargmax(gw)) if np.isfinite(gw).any() else 0
                if np.isfinite(gw[i]) and gw[i] > worst[0]:
                    worst = (float(gw[i]), (round(float(la[i]), 7), round(float(lo[i]), 7)))
    return {"samples": n, "over_cap_window": over_w, "over_cap_1m": over_1, "over_at": at,
            "worst_window_grade": round(worst[0], 4), "worst_at": worst[1]}

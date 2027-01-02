"""The drawn gate's WALL-FACE layer (#2356; spec ``wall-cut-20261201.md``
sections 1, 3, 7; owner RULINGS 2026-12-01b): seen from inside a cut, does
the drawn ground stand in front of the face a pack object draws?

Every ``structure_rim`` ring of the patch near a ``--site`` is walked every
``STATION_M``; a vertical plane square to the rim cuts the drawn mesh and
the written pack's solids (OBJ8 at rest), and the object's wall there -- a
near-vertical face within ``REACH_M`` of the rim whose foot reaches the
lower half of the drop -- is read:

* ``hidden_cm``  the height of the wall's inside face behind ground at the
  face itself (bar: the pavement visibility bar, 5 cm);
* ``reach_m``    how far ground over the cut's visible floor stands in
  front of the face (bar: 2 s, ``s`` the tile DSF's vertex cell diagonal);
* ``outside_cm`` the ground 0.1 m outside the wall's outside face less its
  level 1 m further out (bar 5 cm, where the wall is at least 3 s thick).

And from above (owner 2026-12-29, KPHX 33.436200,-112.000876): does the upper ground
reach the back of the wall?  Every metre of a step of the drawn ground
``MIN_STEP_M`` or more, rim or none, is cut square to it, and where a wall
that reaches from the low ground to the upper level stands ``GAP_M`` or more
in front of the crest there is a gap behind that wall (:func:`gap_rows`), said by what
the upper ground is there: a level of the pack's (``plan``), a face of ours (``cell``) or
none (``open``).
On its own over an area, on a tile or on a replay's patch::

    venv/bin/python tools/harness/drawn_walls.py TILE.dsf|PATCH.osm --pack PACK \\
        --site NAME=LAT,LON,R [--site ...] [--json OUT]

A step needs ground to stand on: the wall's own thickness, ``LEAST_M`` of a thinner one.
The gap is what is left without that; one under ``SPARE_M`` is no fault and reported
beside the others (``tight``).  With those it is the reading of before 2026-12-29.
Before any solve (:func:`map_rows`): is the strip the map leaves between two levels of a
pack's ground at the wall?  Of a capture or a ``--solved-out`` file, 1 min::

    venv/bin/python tools/harness/drawn_walls.py --map CAP.pkl [--json OUT]

A rim with no pack face is the class's own bank, not this law: no row.  A
site with no row adds no layer to the report.  ``read_walls`` / ``measure``
read one section (o, d) and reproduce the spec's tables on given lines.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import sys
import tempfile
import xml.etree.ElementTree as ET

if __name__ == "__main__":      # (the harness adds these itself)
    _HERE = os.path.dirname(os.path.abspath(__file__))
    sys.path[:0] = [os.path.join(_HERE, *q) for q in (("..", "..", "src"), ("..",), ())]
    import auto_patch_v2  # noqa: F401

import drawn_site as ds
import numpy as np
import shapely
from drawn_site import PAVEMENT_BAR_M

__all__ = ["cell_diagonal_m", "section", "profile", "read_walls", "measure",
           "patch_rims", "site_rows", "step_at",
           "step_runs", "gap_rows", "strip_rows", "map_rows",
           "wall_layer", "layer_for_gate", "moved", "layer_lines"]

#: a cut every this far along a rim (spec section 7, L1)
STATION_M = 3.0
#: a wall's inside face stands this close to the rim, in plan
REACH_M = 2.5
#: no cut this close to a rim corner that turns more than ``CORNER_DEG``
CORNER_M, CORNER_DEG = 1.0, 30.0
#: the section's half length, and the terrain step along it
HALF_M, STEP_M = 9.0, 0.01
#: a cut shallower than this, a wall lower than this, is none
MIN_DROP_M, MIN_WALL_M = 0.3, 0.15
#: ground this far over the visible floor is ground in front of the face
OVER_M = 0.03
#: a step of the drawn ground this high and this steep (rise over run) holds an
#: upper level; the ground there reaches a wall within ``GAP_M`` of its back; a
#: wall further off than ``AHEAD_M``, or thicker than ``THICK_M``, is not its wall
MIN_STEP_M, STEEP, GAP_M, AHEAD_M, THICK_M = 1.5, 1.3, 0.4, 12.0, 3.5
#: the least width a step can be drawn in (``emit.identity.min_distinct_spacing_m``): the
#: ground behind a thinner wall starts that far from its front; a gap over that is one
#: from ``SPARE_M``; and how exactly a line of the map has to meet a face
LEAST_M, SPARE_M, MEET_M = 0.5, 0.25, 0.1
#: how far off its edge the survey is read for the level of a face of ours, and what one
#: side of a strip has to lie under the other to be the low one
SURVEY_M, LOWER_M = 3.0, 0.5
#: faces this close along a section are one wall; it holds a step it stands over this
#: share of; one far taller than the step holds it only this near its edge
STACK_M, HELD, TALL_AHEAD_M = 0.5, 0.7, 3.0
#: ground this steep (rise over run) is a wall, not a bank
CLIFF = 3.0
#: a gap shorter than this along the wall is a corner's
GAP_RUN_M = 2.0


def cell_diagonal_m(lat):
    """``s``: the vertex cell diagonal of a level 6 DSF pool (section 3)."""
    return 111320.0 / (2 ** 6 * 65535) * math.hypot(1.0, math.cos(math.radians(lat)))


# -- one section ------------------------------------------------------------

def section(tris, o, d):
    """Segments ``(k, 2, 2)`` of ``(s, z)`` where the vertical plane through
    ``o`` along the unit ``d`` cuts the triangles ``(m, 3, 3)`` (e, n, z)."""
    o, d = np.asarray(o, float), np.asarray(d, float)
    rel = tris[:, :, :2] - o
    side, s, z = rel @ np.array([-d[1], d[0]]), rel @ d, tris[:, :, 2]
    segs = []
    for i in np.flatnonzero((side.min(1) <= 0) & (side.max(1) > 0)):
        pts = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            sa, sb = side[i, a], side[i, b]
            if (sa <= 0 < sb) or (sb <= 0 < sa):
                t = sa / (sa - sb)
                pts.append((s[i, a] + t * (s[i, b] - s[i, a]),
                            z[i, a] + t * (z[i, b] - z[i, a])))
        if len(pts) == 2:
            segs.append(sorted(pts))
    segs = np.asarray(segs, float).reshape(-1, 2, 2)
    if len(segs):
        _u, ix = np.unique(np.round(segs.reshape(-1, 4), 3), axis=0, return_index=True)
        segs = segs[np.sort(ix)]
    return segs


def profile(tris, o, d, s0, s1):
    """The drawn ground along the section every ``STEP_M``: ``(s, z)``."""
    ss = np.round(np.arange(s0, s1 + 1e-9, STEP_M), 4)
    zz = np.full(ss.shape, np.nan)
    for lo, hi in section(tris, o, d):
        if hi[0] - lo[0] < 1e-9:
            continue
        m = (ss >= lo[0] - 1e-9) & (ss <= hi[0] + 1e-9)
        zz[m] = lo[1] + (ss[m] - lo[0]) / (hi[0] - lo[0]) * (hi[1] - lo[1])
    return ss, zz


def _faces(segs, min_h=MIN_WALL_M, lean=0.35):
    """Near-vertical faces of a section: ``(s, z low, z high)``."""
    steep = [(s, z) for s, z in ((sg[:, 0], np.sort(sg[:, 1])) for sg in segs)
             if z[1] - z[0] >= 0.05 and abs(s[1] - s[0]) <= lean * (z[1] - z[0])]
    out = []
    for s, z in sorted(steep, key=lambda q: q[0].mean()):
        if out and abs(out[-1][0] - s.mean()) < 0.04:
            out[-1] = (out[-1][0], min(out[-1][1], z[0]), max(out[-1][2], z[1]))
        else:
            out.append((float(s.mean()), float(z[0]), float(z[1])))
    return [f for f in out if f[2] - f[1] >= min_h]


def _walk_cap(segs, start, top, sign):
    """The outer end of the level cap that leaves the face's top."""
    s_out, grew = start, True
    while grew:
        grew = False
        for sg in segs:
            if np.abs(sg[:, 1] - top).max() < 0.08:
                a, b = sorted(sg[:, 0], key=lambda x: -sign * x)
                if abs(a - s_out) < 0.03 and sign * (s_out - b) > 0.005:
                    s_out, grew = float(b), True
    return s_out


def _without_furniture(group, segs, sign):
    """``group`` less the faces standing ON a wall's cap (a railing): their
    foot is in the wall's upper half, inside the cap's width."""
    inner = max((f for f in group), key=lambda f: (-round(f[1], 1), sign * f[0]))
    cap = _walk_cap(segs, inner[0], inner[2], sign)
    if abs(cap - inner[0]) < 0.05:
        return group
    return [f for f in group if f is inner or f[1] < (inner[1] + inner[2]) / 2
            or sign * (f[0] - cap) < 0.02 or sign * (f[0] - inner[0]) > 0.04]


def read_walls(ss, zz, segs, min_h=1.0, join=2.6, min_drop=0.8, sign=0):
    """The walls of a section: groups of faces with the cut on ONE side (the
    side ``sign``, when given)."""
    groups = []
    for f in _faces(segs):
        if groups and f[0] - groups[-1][-1][0] <= join:
            groups[-1].append(f)
        else:
            groups.append([f])
    out = []
    for g in groups:
        lo, hi = g[0][0], g[-1][0]
        a, b = (ss > lo - 3.0) & (ss < lo - 1.5), (ss > hi + 1.5) & (ss < hi + 3.0)
        a, b = a & ~np.isnan(zz), b & ~np.isnan(zz)
        if not a.any() or not b.any():
            continue
        fall = float(np.median(zz[a]) - np.median(zz[b]))
        sg = 1 if fall > 0 else -1
        if abs(fall) < min_drop or (sign and sg != sign):
            continue
        g = _without_furniture(g, segs, sg)
        tall = [f for f in g if f[2] - f[1] >= min_h]
        if not tall:
            continue
        inner = max(tall, key=lambda f: sg * f[0])
        near = [f for f in g if abs(f[0] - inner[0]) <= 0.5]   # a plinth, a batter
        outer = min(g, key=lambda f: sg * f[0])
        out.append({"sign": sg, "s_top": inner[0], "s_in": max((f[0] for f in near),
                                                               key=lambda s: sg * s),
                    "foot": min(f[1] for f in near), "top": max(f[2] for f in g),
                    "s_outer": outer[0] if abs(outer[0] - inner[0]) > 0.04 else None})
    return out


def _leaning(segs, w, vis):
    """``z -> s`` of a LEANING inside face between its visible foot and its
    top, or None for an upright one (``s_in`` is the face)."""
    sg, up = w["sign"], segs[:, :, 1].argsort(axis=1)
    lo, hi = (np.take_along_axis(segs, up[:, k:k + 1, None], 1)[:, 0] for k in (0, 1))
    run, rise = np.abs(hi[:, 0] - lo[:, 0]), hi[:, 1] - lo[:, 1]
    near = (run <= 0.35 * rise) & (rise >= 0.05) & (hi[:, 1] > vis) & (
        np.abs((lo[:, 0] + hi[:, 0]) / 2 - w["s_top"]) <= 0.5)
    if not near.any() or run[near].max() <= 0.05:
        return None
    lo, hi = lo[near], hi[near]

    def at(z):
        f = (z - lo[:, 1]) / (hi[:, 1] - lo[:, 1])
        s = (lo[:, 0] + f * (hi[:, 0] - lo[:, 0]))[(f >= -1e-9) & (f <= 1 + 1e-9)]
        return float(sg * (sg * s).max()) if len(s) else w["s_in"]
    return at


def measure(ss, zz, segs, w):
    """The readings of one wall of :func:`read_walls` (module doc), or None
    where the drawn mesh does not cover it."""
    sg = w["sign"]
    s_out = (w["s_outer"] if w["s_outer"] is not None
             else _walk_cap(segs, w["s_top"], w["top"], sg))
    rel, ok = sg * (ss - w["s_in"]), ~np.isnan(zz)
    order = np.argsort(rel[ok])
    r, z = rel[ok][order], zz[ok][order]
    r_out = sg * (s_out - w["s_in"])
    band = (r > 0) & (r < 4.0)
    far = (r < r_out - 1.0) & (r > r_out - 2.5)
    if not band.any() or not far.any():
        return None

    def ground(x):
        return float(np.interp(x, r, z))
    floor, level = float(z[band].min()), float(np.median(z[far]))
    vis = max(w["foot"], floor)
    inside = r > 0
    over = z[inside] > vis + OVER_M
    k = len(over) if over.all() else int(np.argmin(over))
    low = np.flatnonzero((r > r_out - 4.0) & (r < 4.0)
                         & (z <= floor + max(0.03, 0.02 * (level - floor))))
    at_face = ground(0.005)
    hidden = max(0.0, min(at_face, w["top"]) - vis)
    reach, thick = float(r[inside][k - 1]) if k else 0.0, abs(s_out - w["s_top"])
    face = _leaning(segs, w, vis)
    if face is not None:
        # each level of the face is in front of the ground, or hidden, at its
        # OWN place; the thickness is the least, at any level
        zs = np.linspace(vis, max(min(w["top"], level), vis + 0.01), 201)
        f = np.array([sg * (face(q) - w["s_in"]) for q in zs])
        # (the ground is sampled every STEP_M: nothing nearer the face is read)
        hidden = float(np.mean([ground(a + STEP_M) > q + 1e-3
                                for a, q in zip(f, zs, strict=True)]) * (zs[-1] - zs[0]))
        seen = (z > vis + OVER_M) & (r < 4.0) & (r > f.min())
        ahead = r[seen] - np.interp(z[seen], zs, f)
        reach, thick = float(max(ahead.max(initial=0.0), 0.0)), float(max(0.0, (f - r_out).min()))
    return {"inside": sg, "s_in": w["s_in"], "s_out": s_out, "foot": vis,
            "true_foot": w["foot"], "top": w["top"], "height_m": w["top"] - vis,
            "thick_m": thick, "floor_m": floor, "outside_m": level,
            "ground_at_face_m": at_face,
            "hidden_cm": 100.0 * hidden, "reach_m": reach,
            "slope_bottom_m": float(r[low[0]]) if len(low) else float("nan"),
            "outside_cm": 100.0 * (ground(r_out - 0.1) - ground(r_out - 1.1))}


# -- a site: cuts square to the patch's rims --------------------------------

def patch_rims(patch_path):
    """The patch's ``structure_rim`` ways as ``[(lat, lon), ...]``."""
    nodes, refs = {}, []
    for _ev, el in ET.iterparse(patch_path):
        if el.tag == "node":
            nodes[el.get("id")] = (float(el.get("lat")), float(el.get("lon")))
        elif el.tag == "way":
            if any(t.get("k") == "o4_feature" and t.get("v") == "structure_rim"
                   for t in el.findall("tag")):
                refs.append([n.get("ref") for n in el.findall("nd")])
            el.clear()
    return [[nodes[i] for i in ids if i in nodes] for ids in refs]


def _stations(ring):
    """``(point, unit normal into the cut)`` every ``STATION_M`` of a closed
    ring ``(n, 2)``, off its corners."""
    step = np.diff(ring, axis=0)
    ring = ring[np.r_[True, np.hypot(step[:, 0], step[:, 1]) > 1e-6]]
    if len(ring) < 4:
        return
    poly = shapely.Polygon(ring)
    seg = np.diff(ring, axis=0)
    length = np.hypot(seg[:, 0], seg[:, 1])
    unit = seg / length[:, None]
    arc = np.r_[0.0, np.cumsum(length)]
    turn = [abs((math.atan2(*(unit[i][::-1])) - math.atan2(*(unit[i - 1][::-1])) + math.pi)
                % (2 * math.pi) - math.pi) for i in range(len(unit))]
    corners = arc[:-1][np.array(turn) > math.radians(CORNER_DEG)]
    for at in np.arange(STATION_M / 2, arc[-1], STATION_M):
        gap = np.abs(corners - at)
        if len(gap) and min(gap.min(), (arc[-1] - gap).min()) < CORNER_M:
            continue
        i = int(np.searchsorted(arc, at, side="right")) - 1
        p = ring[i] + unit[i] * (at - arc[i])
        n = np.array([-unit[i][1], unit[i][0]])
        if not poly.contains(shapely.Point(p + 0.05 * n)):
            n = -n
        yield p, n


def _near(tris, p, r, owner=None):
    lo, hi = tris[:, :, :2].min(1), tris[:, :, :2].max(1)
    k = ((lo <= p + r) & (hi >= p - r)).all(1)
    return tris[k] if owner is None else (tris[k], owner[k])


def site_rows(rims, frame, radius_m, ground, solids):
    """Every walled station of ``rims`` (lat/lon rings) within ``radius_m``
    of the frame's origin: a measured row each."""
    cell = cell_diagonal_m(frame.lat0)
    out = []
    for k, rim in enumerate(rims):
        ring = np.column_stack(frame.enter([q[0] for q in rim], [q[1] for q in rim]))
        for p, n in _stations(ring):
            if math.hypot(*p) > radius_m:
                continue
            row = _station_row(p, n, ground, solids)
            if row is None:
                continue
            lat, lon = frame.leave(*(p + n * row["s_in"]))
            out.append(_judged(dict(row, rim=k, lat=float(lat), lon=float(lon)), cell))
    return out


def _station_row(p, n, ground, solids):
    near = _near(solids, p, REACH_M + 2.6)
    segs = section(near, p, n) if len(near) else ()
    if not len(segs):
        return None
    ss, zz = profile(_near(ground, p, HALF_M + 1.0), p, n, -HALF_M, HALF_M)
    best = None
    for w in read_walls(ss, zz, segs, MIN_WALL_M, min_drop=MIN_DROP_M, sign=1):
        if abs(w["s_in"]) > REACH_M or (best and abs(w["s_in"]) >= abs(best["s_in"])):
            continue
        m = measure(ss, zz, segs, w)
        if m and m["foot"] <= (m["floor_m"] + m["outside_m"]) / 2:
            best = m
    return best


def _judged(row, cell):
    """``row`` with its fails against the law's three drawn bars."""
    fails = []
    if row["hidden_cm"] > 100 * PAVEMENT_BAR_M:
        fails.append(f"{row['hidden_cm']:.0f} cm of the face hidden")
    if row["reach_m"] > 2 * cell:
        fails.append(f"ground reaches {row['reach_m']:.2f} m into the cut")
    if row["thick_m"] >= 3 * cell and abs(row["outside_cm"]) > 100 * PAVEMENT_BAR_M:
        fails.append(f"outside ground {row['outside_cm']:+.0f} cm at the wall")
    row = {k: round(v, 7 if k in ("lat", "lon") else 3) if isinstance(v, float) else v
           for k, v in row.items()}
    return dict(row, fails=fails, verdict="FAIL" if fails else "PASS")


# -- behind the wall ---------------------------------------------------------

def _crests(ground, radius_m):
    """``(point, unit downhill)`` every metre along the top of each steep step."""
    n = np.cross(ground[:, 1] - ground[:, 0], ground[:, 2] - ground[:, 0])
    n *= np.where(n[:, 2] < 0.0, -1.0, 1.0)[:, None]
    flat = np.hypot(n[:, 0], n[:, 1])
    seen = set()
    for i in np.flatnonzero((np.ptp(ground[:, :, 2], axis=1) >= MIN_STEP_M)
                            & (flat > STEEP * n[:, 2]) & (flat > 1e-9)):
        t, d = ground[i], n[i, :2] / flat[i]
        top = t[t[:, 2] > t[:, 2].max() - 0.5, :2]
        run = np.linalg.norm(top[1] - top[0]) if len(top) == 2 else 0.0
        k = max(int(run), 1)
        for f in (np.arange(k) + 0.5) / k:
            p = top[0] + (top[1] - top[0]) * f if run else top[0]
            key = (*np.floor(p + 1e-6).astype(int).tolist(), round(math.atan2(d[1], d[0]) / 0.8))
            if key not in seen and math.hypot(*p) <= radius_m:
                seen.add(key)
                yield p, d


def _wall_places(faces, low, up, edge):
    """Where along a section one object's upright ``faces`` hold the step from ``low`` to
    ``up``: faces within ``STACK_M`` of each other are one wall, and it holds the step
    when together they stand over most of it (a wall drawn in courses, an abutment
    under its deck).  Where one of them does so alone, the rest (a kerb at its foot, a
    coping: MEASURED KPHX 33.436180,-111.990965) are no faces of it.  A face far taller
    than the step is a building's, not the step's wall, unless it stands at the step."""
    out, k = [], 0
    while k < len(faces):
        j = k + 1
        while j < len(faces) and faces[j][0] - faces[k][0] <= STACK_M:
            j += 1
        z = np.linspace(low + 0.3, up - 0.4, 12)
        on = np.array([(z >= f[1]) & (z <= f[2]) for f in faces[k:j]])
        alone = [f for f, q in zip(faces[k:j], on, strict=True) if q.mean() >= HELD]
        wall = alone or faces[k:j]
        top = max(f[2] for f in wall)
        if on.any(axis=0).mean() >= HELD and (
                top < up + 2.5 or wall[0][0] < edge + TALL_AHEAD_M):
            out.append((wall[0][0], wall[-1][0]))
        k = j
    return out


def step_at(p, d, ground, solids, owner):
    """``(kind, size, drop)`` at the crest ``p`` of a step that falls along ``d``:
    ``held`` by a wall; ``gap``, the ground's edge is ``size`` further behind the front of
    the wall than the wall is thick (``LEAST_M`` of a thinner one) and nothing covers the
    strip between; ``tight``, that is under ``SPARE_M``; ``bare``, no wall within
    ``AHEAD_M`` holds the upper level and the ground itself stands as steep as a wall.
    None where there is no step."""
    ss, zz = profile(_near(ground, p, AHEAD_M + 1.0), p, d, -3.0, AHEAD_M)
    back = zz[(ss > -3.0) & (ss < -1.0)]
    if not np.isfinite(back).any():
        return None
    up = float(np.nanmedian(back))
    at = np.flatnonzero((ss >= -1.0) & ~(zz > up - 0.4))
    if not len(at) or ss[at[0]] > 2.0:
        return None
    edge = float(ss[at[0]])
    past = zz[(ss > edge) & (ss < edge + 2.0)]
    low = float(np.nanmin(past)) if np.isfinite(past).any() else up
    if up - low < MIN_STEP_M:
        return None
    foot = ss[(ss > edge - 1.0) & (zz < low + 0.4)]
    cliff = len(foot) and foot[0] - edge < (up - low) / CLIFF
    near, whose = _near(solids, p, AHEAD_M, owner)
    ahead, flat = [], []
    for k in np.unique(whose):
        segs = section(near[whose == k], p, d)
        if not len(segs):
            continue
        flat.append(segs[np.ptp(segs[:, :, 1], axis=1) < 0.5 * np.ptp(segs[:, :, 0], axis=1)])
        walls = _wall_places([f for f in _faces(segs) if -THICK_M < f[0] < AHEAD_M],
                             low, up, edge)
        behind = [q[1] for q in walls if q[0] <= edge + 0.05]
        before = [q for q in walls if q[0] > edge + 0.05]
        if behind and (not before or min(before)[0] - max(behind) <= THICK_M):
            return "held", 0.0, up - low
        ahead += [(q[0], max(e[1] for e in before if e[1] <= q[0] + THICK_M))
                  for q in before[:1]]
    flat = np.concatenate(flat) if flat else np.zeros((0, 2, 2))
    at, front = min(ahead) if ahead else (edge + 1.0, 0.0)
    size = at - edge
    if size <= GAP_M or _covered(flat, edge + np.array([0.3, 0.5, 0.7]) * size, up):
        return "held", 0.0, up - low
    if not ahead and not cliff:
        return None
    if not ahead:
        return "bare", size, up - low
    size = max(0.0, front - edge - max(front - at, LEAST_M))
    return "gap" if size > SPARE_M else "tight", size, up - low


def _covered(flat, at, up):
    """Most of the places ``at`` of a section lie under a model's surface near ``up``."""
    lo, hi = flat[:, :, 0].min(1), flat[:, :, 0].max(1)
    z = flat[:, :, 1].mean(1)
    level = (z > up - 1.2) & (z < up + 1.5)
    return np.mean([(level & (lo <= s) & (hi >= s)).any() for s in at]) > 0.5


def step_runs(steps, frame):
    """The runs of ``steps`` (rows ``e, n, size, drop``) ``GAP_RUN_M`` long or more: each
    with its length, its place (where it is about its median), places all ``along`` it and
    its size, longest first."""
    bad, out = np.asarray(steps, float).reshape(-1, 4), []
    near = shapely.union_all(shapely.points(bad[:, :2]).tolist()).buffer(1.5)
    for part in shapely.get_parts(near):
        q = bad[shapely.intersects(part, shapely.points(bad[:, :2]))]
        if len(q) < GAP_RUN_M:
            continue
        mid = q[np.argsort(q[:, 2])[len(q) // 2]]
        lat, lon = frame.leave(*mid[:2])
        out.append({"lat": round(float(lat), 7), "lon": round(float(lon), 7), "m": len(q),
                    "gap_m": round(float(mid[2]), 2), "gap_max_m": round(float(q[:, 2].max()), 2),
                    "drop_m": round(float(np.median(q[:, 3])), 2),
                    "along": np.round(np.column_stack(frame.leave(q[::4, 0], q[::4, 1])),
                                      6).tolist()})
    return sorted(out, key=lambda w: -w["m"])


def _tree(tris):
    """The boxes in plan of the triangles ``(m, 3, 3)``, to look them up by."""
    return shapely.STRtree(shapely.box(*tris[:, :, :2].min(1).T, *tris[:, :, :2].max(1).T))


def gap_rows(ground, solids, owner, frame, radius_m, high=None):
    """The steps within ``radius_m``: ``held_m``, the metres a wall holds; ``bare_m``, those
    with no wall; ``gaps`` behind walls and ``tight``, those the step needs
    (:func:`step_runs`); ``by_high``, the metres of ``gaps`` by what the upper ground is
    (``high(e, n)``).  ``owner`` numbers the object of each of ``solids``."""
    near, about = _tree(ground), _tree(solids)
    at = []
    for p, d in _crests(ground, radius_m):
        box = shapely.box(*(p - AHEAD_M - 1.0), *(p + AHEAD_M + 1.0))
        i = about.query(box)
        g = step_at(p, d, ground[near.query(box)], solids[i], owner[i])
        if g:
            at.append((*p, *g, *(p - LEAST_M * d)))
    of = collections.Counter(q[2] for q in at)
    return {"held_m": len(at) - of["bare"], "bare_m": of["bare"], "tight_m": of["tight"],
            **{name: step_runs([(*q[:2], *q[3:5]) for q in at if q[2] == kind], frame)
               for name, kind in (("gaps", "gap"), ("tight", "tight"))},
            "by_high": dict(collections.Counter(
                high(*q[5:]) for q in at if q[2] == "gap")) if high else {}}


# -- the map, before any solve ----------------------------------------------

def strip_rows(strip, own, beside, near):
    """``(e, n, kind, size, high)`` per metre of the low edge of the ``strip`` left open for
    a step: ``at`` a wall's faces within ``MEET_M``; ``behind``, the upper level ends
    ``size`` behind the wall (:data:`LEAST_M` of a thin one is the step's own); ``front``,
    the lower one ``size`` in front of it; ``none``, no wall there; and ``high``, what lies
    beyond.  ``beside(p, out)`` is ``(level, what, ref)`` of the face at a point, a face of
    ours read off the survey further ``out``.  The low side is the plan ``own`` the strip is
    named after, but where the other lies ``LOWER_M`` under it that one is: a wall with no
    plan below it is its upper one's.  ``near(p, r)`` the solids about a point and whose
    they are."""
    out = []
    for ln in shapely.get_parts(shapely.boundary(strip)):
        for t in np.arange(0.5, ln.length, 1.0):
            p, q = (shapely.get_coordinates(ln.interpolate(t + k))[0] for k in (-0.05, 0.05))
            n = np.array([p[1] - q[1], q[0] - p[0]]) / max(math.dist(p, q), 1e-9)
            p = 0.5 * (p + q)
            if not strip.contains(shapely.Point(p + 0.05 * n)):
                n = -n
            here = beside(p - 0.05 * n, -n)
            if here is None:
                continue
            across = [g for g in shapely.get_parts(strip.intersection(shapely.LineString(
                [p, p + THICK_M * n]))) if g.dwithin(shapely.Point(p), 0.03)]
            wide, z = max((g.length for g in across), default=0.0), here[0]
            over = beside(p + (wide + 0.05) * n, n)
            if (over is not None and over[0] < z - LOWER_M) if here[2] == own else (
                    over is None or over[0] - LOWER_M <= z):
                continue
            up = over[0] if over and over[1] == "plan" and over[0] > z + LOWER_M else (
                z + MIN_STEP_M)
            solids, whose = near(p, THICK_M + 1.0)
            off = min((_off_wall(_wall_places(
                [f for f in _faces(section(solids[whose == k], p, n)) if abs(f[0]) <= THICK_M],
                z, up, wide), wide) for k in np.unique(whose)), default=(math.inf,))
            kind = "none" if off[0] == math.inf else "at" if off[0] <= MEET_M else (
                "behind" if off[1] >= off[2] else "front")
            out.append((*p, kind, 0.0 if kind == "none" else off[0], over[1] if over else "open"))
    return out


def _off_wall(walls, wide):
    """``(the larger, how far past the back, how far in front)`` of the ends of a strip
    ``wide`` across the best of one object's ``walls``, or of two of them as one body."""
    both = [(wide - b[1] - max(0.0, LEAST_M - b[1] + a[0]), a[0])
            for i, a in enumerate(walls) for b in walls[i:] if b[1] - a[0] <= THICK_M]
    return min(((max(q), *q) for q in both), default=(math.inf,))


def map_rows(planar, dem):
    """:func:`strip_rows` of every strip of the map ``planar`` beside a level of the pack's
    ground, at the author's heights and those of the survey ``dem``; the walls are
    ``Ground.walls``."""
    from auto_patch_v2.model.structures import OBJECT_FLOOR_WALL_REF, authored_floor_of
    ground, strips, plans, refs = planar.authored_ground, [], [], []
    shapes = {s.n: s for s in ground.shapes}
    for f in planar.faces.values():
        ref = f.ref.split("#")[0]
        ring, *holes = ([planar.vertices[v].xy for v in planar.ring_vertices(q)]
                        for q in (f.ring, *f.holes))
        plan = shapely.make_valid(shapely.Polygon(ring, holes))
        if ref.startswith(OBJECT_FLOOR_WALL_REF) and authored_floor_of(ref):
            strips.append((plan, authored_floor_of(ref)))
        else:
            plans.append(plan)
            refs.append(ref)
    tris, whose = np.asarray(ground.walls[0], float), np.asarray(ground.walls[1])
    tree = _tree(tris)
    faces = shapely.STRtree(plans)

    def near(p, r):
        i = tree.query(shapely.box(*(p - r), *(p + r)))
        return tris[i], whose[i]

    def beside(p, out):
        at = faces.query(shapely.Point(p), predicate="intersects")
        if not len(at):
            return None
        ref = refs[int(at[0])]
        if authored_floor_of(ref):
            return float(shapes[int(ref.split(".")[1])].at(p[None])[0]), "plan", ref
        return float(dem.z_many(*(p + SURVEY_M * out)[:, None])[0]), "cell", ref
    return [q for plan, own in strips for part in shapely.get_parts(plan)
            if part.geom_type == "Polygon" for q in strip_rows(part, own, beside, near)]


def map_layer(path):
    """The metres of strip of the map kept in ``path`` by what they stand at, and the runs
    that miss their wall, longest first."""
    import pickle
    with open(path, "rb") as fh:
        kept = pickle.load(fh)
    to_ll = kept["airport"].frame.transformers()[1]
    frame = argparse.Namespace(leave=np.vectorize(to_ll, otypes=[float, float]))
    rows = map_rows(kept["pm"], kept["airport"].dem)
    return {"strip_m": len(rows), **{k: {"m": sum(q[2] == k for q in rows), "by_high": dict(
        collections.Counter(q[4] for q in rows if q[2] == k)), "runs": step_runs(
        [(*q[:2], q[3], 0.0) for q in rows if q[2] == k], frame)}
        for k in ("at", "behind", "front", "none")}}


def map_lines(layer, top):
    """The printed lines of :func:`map_layer`."""
    out = [f"strips between two levels: {layer['strip_m']} m; at a wall's faces "
           f"{layer['at']['m']}, the upper level behind the wall {layer['behind']['m']}, the "
           f"lower one in front of it {layer['front']['m']}, no wall {layer['none']['m']}"]
    for k in ("behind", "front", "none"):
        out.append(f"  {k}, the high side: {_by_high(layer[k]['by_high'])}")
        out += [f"  {k} @{w['lat']:.6f},{w['lon']:.6f} {w['m']} m, {w['gap_m']:.2f} m off "
                f"(max {w['gap_max_m']:.2f})" for w in layer[k]["runs"][:top]]
    return out


def _by_high(metres):
    """Metres by what the upper ground is (:func:`gap_rows`), in words."""
    return ", ".join(f"{word} {metres.get(k, 0)}" for k, word in (
        ("plan", "a level of the pack's"), ("cell", "a face of ours"), ("open", "open ground")))


# -- the gate's layer --------------------------------------------------------

def _solids(picked, frame, sampler_z, radius_m):
    """``(triangles, owner)``: the solid triangles of the picked rows, placed, within
    ``radius_m``, and the number of the row each is of."""
    out, owner = [np.zeros((0, 3, 3))], [0]
    for q in picked:
        p = q["p"]
        z = sampler_z(getattr(p, "ground_lon", p.lon), getattr(p, "ground_lat", p.lat))
        if math.isnan(z) and p.kind != "OBJECT_MSL":
            continue
        e, n = frame.enter(p.lat, p.lon)
        v = ds.placed_vertices(q["g"], float(e), float(n), p.heading_deg, ds.row_base(p, z))
        out.append(_near(v[q["g"].solid], np.zeros(2), radius_m))
        owner.append(len(out[-1]))
    return np.concatenate(out), np.repeat(np.arange(len(owner)), owner)


def wall_layer(sites, rims, ground_ll, rows, res, sampler_z, faces=None):
    """The layer over ``sites`` (``(name, lat, lon, r)``), or None where no
    rim near a site carries a pack face and no wall there has a gap behind it.
    ``ground_ll`` the drawn triangles
    ``(m, 3, 3)`` (lon, lat, z); ``rows`` / ``res`` the written pack's rows
    and resources (``drawn_site.pack_rows`` / ``Resources``); ``faces(lat, lon, r)`` the
    faces of the patch there (``patch_faces.PatchFaces``)."""
    out = []
    for name, lat, lon, r in sites:
        frame, site = ds.Frame(lat, lon), ds.Site(name, lat, lon, r)
        e, n = frame.enter(ground_ll[:, :, 1], ground_ll[:, :, 0])
        ground = _near(np.stack([e, n, ground_ll[:, :, 2]], axis=2), np.zeros(2), r + 30.0)
        here = [rim for rim in rims if len(rim) > 3
                and any(math.hypot(*frame.enter(*q)) <= r + 30.0 for q in rim)]
        picked = ds.select(rows, [site], [], {site: frame}, res, 3000.0)
        solids, owner = _solids(picked, frame, sampler_z, r + AHEAD_M)
        got = site_rows(here, frame, r, ground, solids)
        steps = gap_rows(ground, solids, owner, frame, r, faces and _high(
            faces(lat, lon, r + 30.0), frame))
        gaps = steps["gaps"]
        if not got and not gaps and not steps["tight_m"]:
            continue
        hid = np.array([w["hidden_cm"] for w in got] or [0.0])
        out.append({"site": name, "lat": lat, "lon": lon, "cuts": len(got),
                    "failed": sum(w["verdict"] == "FAIL" for w in got),
                    "hidden_median_cm": round(float(np.median(hid)), 1),
                    "hidden_max_cm": round(float(hid.max()), 1),
                    "reach_max_m": max((w["reach_m"] for w in got), default=0.0), "rows": got,
                    **steps,
                    "verdict": "FAIL" if gaps or any(w["fails"] for w in got) else "PASS"})
    if not out:
        return None
    return {"sites": out, "failed": sum(s["failed"] for s in out),
            "verdict": "FAIL" if any(s["verdict"] == "FAIL" for s in out) else "PASS"}


def _high(faces, frame):
    """What the ground of a patch is at a point (:func:`gap_rows`)."""
    from auto_patch_v2.model.structures import authored_floor_of

    def of(e, n):
        at = faces.at(*map(float, frame.leave(e, n)))
        return "open" if at is None else "plan" if authored_floor_of(at[2] or "") else "cell"
    return of


def layer_for_gate(args, rep, sites, sampler, tile):
    """The layer for ``drawn_gate.gate``: the written pack's rows over the
    gate's own drawn mesh; None when no rim of the patch is near a site."""
    import O4_File_Names as FNAMES
    rims = patch_rims(rep["patch"])
    reach = [(lat, lon, r + 30.0) for _n, lat, lon, r in sites]
    if not any(math.hypot(*ds.Frame(lat, lon).enter(*q)) <= r
               for rim in rims for q in rim for lat, lon, r in reach):
        return None
    root, why = rep["objects"].get("pack_root"), rep["objects"].get("why", "")
    if not root or "no --pack-copy" in why:
        return {"verdict": "NOT MEASURED", "sites": [], "failed": 0,
                "why": why or "no written pack read"}
    res = ds.Resources(os.path.dirname(args.custom_scenery.rstrip("/")),
                       FNAMES.airport_mod_cache_root(), {})
    with tempfile.TemporaryDirectory() as work:
        rows = ds.pack_rows(root, {tile}, work, ds.dsftool())
    return wall_layer(sites, rims, sampler._vertices[sampler._triangles], rows, res,
                      lambda x, y: _z(sampler, x, y),
                      lambda lat, lon, r: _patch_faces(rep["patch"], lat, lon, r))


def _z(sampler, lon, lat):
    z = sampler.elevation_at_or_none(lat, lon)
    return float("nan") if z is None else z


def moved(layer, base, tol_m):
    """Sites worse than the control's layer ``base`` (one without the layer
    is no control): more failing cuts, or a face hidden or ground reaching
    ``tol_m`` further."""
    out = []
    was = {s["site"]: s for s in (base or {}).get("sites", ())}
    for s in layer["sites"] if layer else ():
        b = was.get(s["site"])
        if s["verdict"] == "FAIL" and b and (
                s["failed"] > b["failed"]
                or s["hidden_max_cm"] > b["hidden_max_cm"] + 100 * tol_m
                or s["reach_max_m"] > b["reach_max_m"] + tol_m
                or _gap_m(s) > _gap_m(b)):
            out.append(f"walls {s['site']}: {b['failed']} -> {s['failed']} cuts FAIL, hidden "
                       f"{b['hidden_max_cm']} -> {s['hidden_max_cm']} cm, reach "
                       f"{b['reach_max_m']} -> {s['reach_max_m']} m, gaps behind walls "
                       f"{_gap_m(b)} -> {_gap_m(s)} m")
    return out


def _gap_m(site):
    """The metres of wall of a site of the layer that have a gap behind them."""
    return sum(w["m"] for w in site.get("gaps", ()))


def layer_lines(layer, top):
    """The layer's printed lines."""
    out = [f"  walls {layer['verdict']}: " + (layer.get("why") or
           f"{layer['failed']} wall cut(s) over the bars (hidden "
           f"{100 * PAVEMENT_BAR_M:.0f} cm, reach 2 s, outside "
           f"{100 * PAVEMENT_BAR_M:.0f} cm)")]
    for s in layer["sites"]:
        out.append(f"     {s['verdict']} {s['site']}: {s['failed']} of {s['cuts']} cuts; "
                   f"hidden median {s['hidden_median_cm']:.0f} max {s['hidden_max_cm']:.0f} "
                   f"cm; reach max {s['reach_max_m']:.2f} m; gaps behind walls "
                   f"{_gap_m(s)} of {s['held_m']} m ({s['tight_m']} m more with the room "
                   f"the wall and the step need), no wall {s['bare_m']} m; the upper ground "
                   f"at the gaps: {_by_high(s['by_high'])}")
        out += [f"       @{w['lat']:.6f},{w['lon']:.6f} {w['m']} m of wall: the upper ground "
                f"ends {w['gap_m']:.2f} m further behind it than it is thick "
                f"(max {w['gap_max_m']:.2f}), "
                f"{w['drop_m']:.1f} m down" for w in s["gaps"][:top]]
        for w in sorted((w for w in s["rows"] if w["fails"]),
                        key=lambda w: -w["hidden_cm"])[:top]:
            out.append(f"       @{w['lat']:.6f},{w['lon']:.6f} wall {w['thick_m']:.2f} m "
                       f"thick {w['height_m']:.2f} m tall: {'; '.join(w['fails'])}")
    return out


def _patch_faces(patch, lat, lon, r):
    """The faces of ``patch`` about a site."""
    from patch_faces import PatchFaces
    return PatchFaces(patch, (lat, lon), r, dem=lambda _lat, _lon: float("nan"))


def _patch_ground(f, lat, lon):
    """The faces ``f`` about a site as ground triangles ``(m, 3, 3)`` (lon, lat, z), and the
    ground the patch leaves open between them, where its steps are: the mesh spans it from
    the edges round it."""
    xy, z = f.tris.reshape(-1, 2), f.tz.reshape(-1)
    drawn = shapely.union_all([q[2] for q in f.faces])
    open_ = shapely.get_parts(shapely.constrained_delaunay_triangles(
        shapely.box(*drawn.bounds).difference(drawn)))
    at = shapely.get_coordinates(shapely.get_exterior_ring(open_)).reshape(-1, 4, 2)[:, :3]
    tz = z[shapely.STRtree(shapely.points(xy)).nearest(shapely.points(at.reshape(-1, 2)))]
    at = np.concatenate([f.tris, at])
    return np.stack([lon + at[:, :, 0] / f.kx, lat + at[:, :, 1] / ds.K_LAT,
                     np.concatenate([f.tz, tz.reshape(-1, 3)])], axis=2)


def main(argv=None):
    # the console is UTF-8 before anything prints (#171, #125)
    import O4_Console_Encoding as _o4console
    _o4console.configure_console_streams()
    import O4_File_Names as FNAMES
    ap = argparse.ArgumentParser(description="the wall-face layer alone (module doc)")
    ap.add_argument("ground", nargs="?", help="a tile's DSF or an emitted patch")
    ap.add_argument("--map", metavar="CAP.pkl", help="the strips of a capture's map instead")
    ap.add_argument("--pack", help="the pack as written (its --pack-copy)")
    ap.add_argument("--site", action="append", metavar="NAME=LAT,LON,R")
    ap.add_argument("--xplane-root", default="", help="for library objects")
    ap.add_argument("--json", metavar="OUT")
    ap.add_argument("--top", type=int, default=40)
    a = ap.parse_args(argv)
    if a.map:
        layer = map_layer(a.map)
        print("\n".join(map_lines(layer, a.top)))
        return _kept(a.json, layer) or int(layer["behind"]["m"] + layer["front"]["m"] > 0)
    if not (a.ground and a.pack and a.site):
        ap.error("a tile or a patch needs --pack and --site")
    res, layers = ds.Resources(a.xplane_root, FNAMES.airport_mod_cache_root(), {}), []
    tool, patch = ds.dsftool(), a.ground.endswith(".osm")
    for s in (ds.parse_site(q, 200.0) for q in a.site):
        pad = (s.radius_m + 40.0) / ds.K_LAT
        box = (s.lon - 1.3 * pad, s.lat - pad, s.lon + 1.3 * pad, s.lat + pad)
        faces = patch and _patch_faces(a.ground, s.lat, s.lon, s.radius_m + 40.0)
        ground = _patch_ground(faces, s.lat, s.lon) if patch else \
            ds.tile_triangles(a.ground, box, tool, None)
        ground = ground[(ground[:, :, 2] > -1000.0).all(1)]
        mesh = ds.DrawnMesh.of_triangles({"": ground}, box)
        with tempfile.TemporaryDirectory() as work:
            rows = ds.pack_rows(a.pack, {ds.tile_of(s.lat, s.lon)}, work, tool)
        layers.append(wall_layer(
            [(s.name, s.lat, s.lon, s.radius_m)], patch_rims(a.ground) if patch else [], ground,
            rows, res, lambda x, y, m=mesh: float(m.z(np.array([y]), np.array([x]))[0]),
            (lambda *_, f=faces: f) if patch else None))
    got = [q for q in layers if q]
    layer = {"sites": [s for q in got for s in q["sites"]], "failed": sum(q["failed"] for q in got),
             "verdict": "FAIL" if any(q["verdict"] == "FAIL" for q in got) else "PASS"}
    print("\n".join(layer_lines(layer, a.top)))
    return _kept(a.json, layer) or int(layer["verdict"] == "FAIL")


def _kept(path, layer):
    """``layer`` written to ``path``, where one is asked for."""
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(layer, fh, indent=1)


if __name__ == "__main__":
    raise SystemExit(main())

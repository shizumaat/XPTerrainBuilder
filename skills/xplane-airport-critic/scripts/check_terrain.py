"""Terrain checks on the DRAWN base mesh: runway grades and steps,
pavement slopes, cliffs next to pavement."""

from __future__ import annotations

import numpy as np
import regs
import scene as S
from findings import finding

STEP_M = 0.5  # a sudden rise a pilot notices (owner bar: ground 0.5 m)
PAVED_SLOPE_MINOR = 0.03
PAVED_SLOPE_MAJOR = 0.06
CLIFF_SLOPE = 0.7  # 35 degrees
CLIFF_BUFFER_M = 30.0
CELL_M = 100.0  # findings of one kind are merged per cell


def run(sc: S.Scene) -> list:
    if sc.zgrid is None:
        return []
    out = []
    out += _runways(sc)
    out += _paved_triangles(sc)
    return out


def _runways(sc):
    out = []
    for g in sc.runways:
        r = g["rwy"]
        L = g["length"]
        if L < 100:
            continue
        s = np.arange(0.0, L + 0.1, 10.0)
        P = g["a"][None] + s[:, None] * g["axis"][None]
        z = sc.ground_z(P[:, 0], P[:, 1])
        if np.isnan(z).mean() > 0.2:
            continue
        lim = regs.runway_grade_limit(sc.ap, r)
        win = 3  # grade over 30 m
        grade = np.abs(z[win:] - z[:-win]) / (10.0 * win)
        k = int(np.nanargmax(grade)) if np.isfinite(grade).any() else None
        if k is not None and grade[k] > lim["long"]:
            sev = "major" if grade[k] > 2 * lim["long"] else "minor"
            e, n = P[k + win // 2]
            out.append(
                finding(
                    sc,
                    "terrain",
                    "runway_longitudinal_grade",
                    sev,
                    e,
                    n,
                    f"Runway {r.name}: longitudinal grade {grade[k] * 100:.1f}% over 30 m "
                    f"(limit {lim['long'] * 100:.2f}%)",
                    lim["ref_long"],
                    grade[k] * 100,
                    lim["long"] * 100,
                )
            )
        dz = np.abs(np.diff(z))
        steps = np.flatnonzero(dz > STEP_M)
        for k in steps[:5]:
            e, n = P[k]
            out.append(
                finding(
                    sc,
                    "terrain",
                    "runway_step",
                    "critical" if dz[k] > 2 else "major",
                    e,
                    n,
                    f"Runway {r.name}: terrain jumps {dz[k]:.2f} m within 10 m along "
                    "the centreline",
                    lim["ref_long"],
                    dz[k],
                    STEP_M,
                )
            )
        perp = np.array([-g["axis"][1], g["axis"][0]])
        off = 0.4 * r.width_m
        zl = sc.ground_z(*(P - perp * off).T)
        zr = sc.ground_z(*(P + perp * off).T)
        cross = np.abs(zl - zr) / (2 * off)
        if np.isfinite(cross).any():
            k = int(np.nanargmax(cross))
            if cross[k] > lim["trans"]:
                sev = "major" if cross[k] > 2 * lim["trans"] else "minor"
                e, n = P[k]
                out.append(
                    finding(
                        sc,
                        "terrain",
                        "runway_transverse_grade",
                        sev,
                        e,
                        n,
                        f"Runway {r.name}: cross-slope {cross[k] * 100:.1f}% "
                        f"(limit {lim['trans'] * 100:.1f}%)",
                        lim["ref_trans"],
                        cross[k] * 100,
                        lim["trans"] * 100,
                    )
                )
    return out


def _paved_triangles(sc):
    T = sc.tris
    nrm = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    horiz = np.hypot(nrm[:, 0], nrm[:, 1])
    slope = horiz / np.maximum(np.abs(nrm[:, 2]), 1e-9)
    c = T.mean(1)
    e0, n0, e1, n1 = sc.extent
    H, W = sc.zgrid.shape
    j = np.clip(((c[:, 0] - e0) / S.HEIGHT_MPP).astype(int), 0, W - 1)
    i = np.clip(((n1 - c[:, 1]) / S.HEIGHT_MPP).astype(int), 0, H - 1)
    inside = (c[:, 0] >= e0) & (c[:, 0] <= e1) & (c[:, 1] >= n0) & (c[:, 1] <= n1)
    paved = sc.paved_mask()
    near = _dilate(paved, int(CLIFF_BUFFER_M / S.HEIGHT_MPP))
    area = 0.5 * np.linalg.norm(nrm, axis=1)
    on = inside & paved[i, j] & (area > 0.5)
    out = []
    for lim, sev in ((PAVED_SLOPE_MAJOR, "major"), (PAVED_SLOPE_MINOR, "minor")):
        sel = on & (slope > lim) & (slope <= (PAVED_SLOPE_MAJOR if sev == "minor" else 1e9))
        out += _clustered(
            sc,
            c[sel],
            slope[sel],
            area[sel],
            "paved_slope",
            sev,
            "Pavement surface slopes {v:.1f}% over {a:.0f} m2 (aprons/taxiways should be "
            "under ~1.5-2%)",
            regs.PAVED_SLOPE_REF,
            100.0,
            lim * 100,
        )
    sel = inside & near[i, j] & ~paved[i, j] & (slope > CLIFF_SLOPE) & (area > 1.0)
    out += _clustered(
        sc,
        c[sel],
        slope[sel],
        area[sel],
        "cliff_near_pavement",
        "major",
        "Terrain cliff ({v:.0f}% slope, {a:.0f} m2) within 30 m of pavement",
        "Plausibility (graded shoulders/strips: AC 150/5300-13B §3.10, Annex 14 §3.4)",
        100.0,
        CLIFF_SLOPE * 100,
    )
    return out


def _clustered(sc, C, v, a, check, sev, msg, reg, scale, limit):
    out = []
    if not len(C):
        return out
    key = np.floor(C[:, :2] / CELL_M).astype(np.int64)
    uniq, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    for k in range(len(uniq)):
        m = inv == k
        tot = float(a[m].sum())
        if tot < 20.0:
            continue
        w = int(np.argmax(v[m]))
        p = C[m][w]
        out.append(
            finding(
                sc,
                "terrain",
                check,
                sev,
                p[0],
                p[1],
                msg.format(v=float(v[m][w]) * scale, a=tot),
                reg,
                float(v[m][w]) * scale,
                limit,
                confidence=min(1.0, 0.5 + tot / 400.0),
            )
        )
    return out


def _dilate(m: np.ndarray, r: int) -> np.ndarray:
    """Square dilation by ``r`` cells (separable running max via cumsum)."""
    if r <= 0:
        return m.copy()
    out = m.astype(np.int32)
    for ax in (0, 1):
        c = np.cumsum(np.pad(out, [(r + 1, r) if a == ax else (0, 0) for a in (0, 1)]), axis=ax)
        hi = np.take(c, np.arange(2 * r + 1, c.shape[ax]), axis=ax)
        lo = np.take(c, np.arange(0, c.shape[ax] - 2 * r - 1), axis=ax)
        out = ((hi - lo) > 0).astype(np.int32)
    return out.astype(bool)

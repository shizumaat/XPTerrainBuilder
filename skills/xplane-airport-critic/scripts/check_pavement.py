"""Pavement accuracy: runway ends vs CIFP, designators vs headings, and
runway / pavement edges against the orthophoto (the real-world witness)."""

from __future__ import annotations

import re

import geo
import numpy as np
from findings import finding

CIFP_MINOR_M, CIFP_MAJOR_M = 5.0, 15.0
PHOTO_MIN_SHIFT_M = 3.0
EDGE_WINDOW_M = 14.0


def run(sc) -> list:
    out = []
    out += runway_identity(sc)
    out += runway_vs_cifp(sc)
    if sc.photo.available:
        out += runway_vs_photo(sc)
        out += pavement_vs_photo(sc)
    return out


def _num(name: str):
    m = re.match(r"(\d{1,2})", name)
    return int(m.group(1)) if m else None


def runway_identity(sc) -> list:
    out = []
    for g in sc.runways:
        r = g["rwy"]
        n0, n1 = _num(r.ends[0].name), _num(r.ends[1].name)
        if n0 is not None and n1 is not None and (n0 + 18 - 1) % 36 + 1 != n1:
            out.append(
                finding(
                    sc,
                    "pavement",
                    "runway_designators_not_reciprocal",
                    "major",
                    *g["mid"],
                    f"Runway {r.name}: designators are not reciprocal (differ by "
                    f"{abs(n1 - n0) * 10} deg)",
                    "FAA AC 150/5340-1M §2.3; Annex 14 §5.2.2",
                )
            )
        for i, end in enumerate(r.ends):
            num = _num(end.name)
            if num is None:
                continue
            hd = r.heading(i)
            diff = geo.ang_diff(num * 10.0, hd)
            if diff > 25.0:
                p = g["a"] if i == 0 else g["b"]
                out.append(
                    finding(
                        sc,
                        "pavement",
                        "designator_vs_heading",
                        "major",
                        p[0],
                        p[1],
                        f"Runway end {end.name} points {hd:.0f} deg true: {diff:.0f} deg from "
                        f"its designator (magnetic variation rarely exceeds 20 deg)",
                        "FAA AC 150/5340-1M §2.3 (designator = magnetic azimuth / 10)",
                        diff,
                        25.0,
                    )
                )
    return out


def runway_vs_cifp(sc) -> list:
    out = []
    if not sc.cifp:
        return out
    for g in sc.runways:
        r = g["rwy"]
        for i, end in enumerate(r.ends):
            key = "RW" + end.name
            if key not in sc.cifp:
                continue
            want = sc.frame.en(*sc.cifp[key])
            have = g["thr"][i]
            d = float(np.linalg.norm(want - have))
            along = float((want - have) @ g["axis"]) * (1 if i == 0 else -1)
            if d > CIFP_MINOR_M:
                sev = "major" if d > CIFP_MAJOR_M else "minor"
                out.append(
                    finding(
                        sc,
                        "pavement",
                        "threshold_vs_cifp",
                        sev,
                        have[0],
                        have[1],
                        f"Runway {end.name} landing threshold is {d:.1f} m from the CIFP threshold "
                        f"({along:+.1f} m along the runway, displaced {end.displaced_m:.0f} m in "
                        "apt.dat)",
                        "ARINC 424 runway record (X-Plane CIFP) vs apt.dat row 100",
                        d,
                        CIFP_MINOR_M,
                    )
                )
    appr = sc.cifp.get("_approaches", {})
    for g in sc.runways:
        for i, end in enumerate(g["rwy"].ends):
            kinds = appr.get("RW" + end.name, set())
            p = g["a"] if i == 0 else g["b"]
            if "I" in kinds and end.markings not in (3, 5, 7):
                out.append(
                    finding(
                        sc,
                        "markings",
                        "markings_vs_approach",
                        "major",
                        p[0],
                        p[1],
                        f"Runway {end.name} has an ILS approach but apt.dat marks it "
                        f"{_mk(end.markings)} (precision markings expected)",
                        "FAA AC 150/5340-1M Table 2-1; ICAO Annex 14 §5.2",
                    )
                )
            elif kinds and end.markings in (0, 1):
                out.append(
                    finding(
                        sc,
                        "markings",
                        "markings_vs_approach",
                        "major",
                        p[0],
                        p[1],
                        f"Runway {end.name} has instrument approaches ({''.join(sorted(kinds))}) "
                        f"but apt.dat marks it {_mk(end.markings)}",
                        "FAA AC 150/5340-1M Table 2-1",
                    )
                )
    return out


def _mk(code: int) -> str:
    return {
        0: "no markings",
        1: "visual",
        2: "non-precision",
        3: "precision",
        4: "UK non-precision",
        5: "UK precision",
        6: "EASA non-precision",
        7: "EASA precision",
    }.get(code, str(code))


def _lum(rgb: np.ndarray) -> np.ndarray:
    return rgb @ np.array([0.299, 0.587, 0.114], np.float32)


def _edge_offsets(sc, P: np.ndarray, normal: np.ndarray, window: float, step: float = 0.5):
    """Signed offset (along ``normal``) of the strongest luminance edge near
    each station ``P (k, 2)``, its strength and the profile noise."""
    s = np.arange(-window, window + step / 2, step)
    Q = P[:, None, :] + s[None, :, None] * normal[None, None, :]
    lum = _lum(sc.photo_en(Q[..., 0].ravel(), Q[..., 1].ravel())).reshape(len(P), len(s))
    if np.isnan(lum).any():
        ok = ~np.isnan(lum).any(1)
    else:
        ok = np.ones(len(P), bool)
    lum = np.nan_to_num(lum)
    k = np.array([1, 2, 3, 2, 1], np.float32) / 9
    sm = np.apply_along_axis(lambda v: np.convolve(v, k, "same"), 1, lum)
    grad = np.abs(np.gradient(sm, axis=1))
    grad[:, :3] = grad[:, -3:] = 0
    j = np.argmax(grad, 1)
    strength = grad[np.arange(len(P)), j]
    noise = np.median(grad, 1) + 1e-3
    return s[j], strength / noise, ok


def runway_vs_photo(sc) -> list:
    out = []
    for g in sc.runways:
        r = g["rwy"]
        L, hw = g["length"], r.width_m / 2
        if L < 300:
            continue
        st = np.arange(0.15, 0.86, 0.05) * L
        C = g["a"][None] + st[:, None] * g["axis"][None]
        perp = np.array([-g["axis"][1], g["axis"][0]])
        offs = []
        for side in (-1, 1):
            o, q, ok = _edge_offsets(sc, C + side * hw * perp, side * perp, EDGE_WINDOW_M)
            offs.append(np.where(ok & (q > 4.0), o, np.nan))
        lo, hi = offs
        both = ~np.isnan(lo) & ~np.isnan(hi)
        if both.sum() < 5:
            continue
        centre = (hi[both] - lo[both]) / 2  # +: photo runway lies toward +perp
        width = 2 * hw + hi[both] + lo[both]
        c_med, w_med = float(np.median(centre)), float(np.median(width))
        mad = float(np.median(np.abs(centre - c_med)))
        mpp = sc.photo.mpp(*sc.frame.ll(*g["mid"]))
        lim = max(PHOTO_MIN_SHIFT_M, 3 * mpp)
        if abs(c_med) > lim and mad < abs(c_med) / 2:
            sev = "major" if abs(c_med) > max(2 * lim, 0.25 * r.width_m) else "minor"
            toward = geo.heading_of(perp * np.sign(c_med))
            out.append(
                finding(
                    sc,
                    "pavement",
                    "runway_offset_from_photo",
                    sev,
                    *g["mid"],
                    f"Runway {r.name}: the photographed runway lies {abs(c_med):.1f} m toward "
                    f"{toward:.0f} deg of the apt.dat centreline (median of {both.sum()} "
                    f"cross-sections, spread {mad:.1f} m)",
                    "Real-world witness: orthophoto edges",
                    abs(c_med),
                    lim,
                    confidence=min(1.0, both.sum() / 10),
                )
            )
        if (
            abs(w_med - r.width_m) > max(5.0, 0.12 * r.width_m)
            and np.median(np.abs(width - w_med)) < 3.0
        ):
            out.append(
                finding(
                    sc,
                    "pavement",
                    "runway_width_vs_photo",
                    "minor",
                    *g["mid"],
                    f"Runway {r.name}: apt.dat width {r.width_m:.0f} m, photographed paved width "
                    f"~{w_med:.0f} m (shoulders can explain part of it)",
                    "Real-world witness: orthophoto edges",
                    w_med,
                    r.width_m,
                    confidence=0.6,
                )
            )
    return out


def pavement_vs_photo(sc) -> list:
    """Each apt.dat pavement / .pol ring: the least-squares shift that moves
    its edges onto the photo's edges."""
    out = []
    sets = [("apt.dat pavement", rings) for rings in sc.pavement] + [
        (f"drape {n.rsplit('/', 1)[-1]}", rings) for n, rings in sc.drapes
    ]
    for label, rings in sets:
        ring = rings[0]
        if len(ring) < 3 or abs(geo.poly_area(ring)) < 2000:
            continue
        ccw = geo.poly_area(ring) > 0
        A, B = ring, np.roll(ring, -1, 0)
        d = B - A
        L = np.linalg.norm(d, axis=1)
        keep = L > 15.0
        if keep.sum() < 3:
            continue
        P, N, W = [], [], []
        for a, dv, ln in zip(A[keep], d[keep], L[keep], strict=False):
            u = dv / ln
            nrm = np.array([u[1], -u[0]]) if ccw else np.array([-u[1], u[0]])  # outward
            for t in (0.25, 0.5, 0.75):
                P.append(a + dv * t)
                N.append(nrm)
                W.append(ln)
        P, N = np.array(P), np.array(N)
        outside_paved = sc.on_pavement(P + N * 6.0)
        o = np.full(len(P), np.nan)
        for k in np.flatnonzero(~outside_paved):
            off, q, ok = _edge_offsets(sc, P[k : k + 1], N[k], 10.0)
            if ok[0] and q[0] > 5.0:
                o[k] = off[0]
        good = ~np.isnan(o)
        if good.sum() < 6:
            continue
        M = N[good]
        # least squares over the well-constrained directions only: a long thin
        # polygon pins its shift across, never along (pseudo-inverse cut-off)
        shift = np.linalg.pinv(M, rcond=0.35) @ o[good]
        resid = o[good] - M @ shift
        mag = float(np.linalg.norm(shift))
        spread = float(np.median(np.abs(resid)))
        mpp = sc.photo.mpp(*sc.frame.ll(*ring.mean(0)))
        lim = max(PHOTO_MIN_SHIFT_M + 1.0, 3 * mpp)
        c = ring.mean(0)
        if lim < mag <= 9.0 and spread < mag / 2:
            out.append(
                finding(
                    sc,
                    "pavement",
                    "pavement_offset_from_photo",
                    "major" if mag > 2 * lim else "minor",
                    c[0],
                    c[1],
                    f"{label}: edges sit {mag:.1f} m off the photographed edges, "
                    f"consistently toward {geo.heading_of(shift):.0f} deg ({good.sum()} "
                    "edge samples, "
                    f"spread {spread:.1f} m)",
                    "Real-world witness: orthophoto edges",
                    mag,
                    lim,
                    confidence=min(1.0, good.sum() / 20),
                )
            )
    return out

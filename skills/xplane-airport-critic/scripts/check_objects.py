"""Object placement checks: float / bury, runway and safety-area
incursions, stand clearances, jetway alignment, duplicates, overlaps,
vegetation on pavement."""

from __future__ import annotations

import math

import aptdat
import geo
import numpy as np
import regs
from findings import finding

FLOAT_M = 0.5
FLOAT_SMALL_M = 0.4
BURY_M = 2.0
STRUCT = ("structure", "facade", "jetway", "civil")


def run(sc) -> list:
    out = []
    out += float_bury(sc)
    out += safety_areas(sc)
    out += stands(sc)
    out += duplicates_overlaps(sc)
    out += vegetation(sc)
    return out


def _samples(ring: np.ndarray, perimeter_only: bool = False) -> np.ndarray:
    """Nine plan points of a footprint: corners, edge midpoints and centre
    of a 4-corner box; nine points along the outline for a facade (a fence
    line has no inside) or any other ring."""
    if len(ring) == 4 and not perimeter_only:
        mids = (ring + np.roll(ring, -1, 0)) / 2
        return np.vstack([ring, mids, ring.mean(0, keepdims=True)])
    seg = np.linalg.norm(np.diff(ring, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    t = np.linspace(0, s[-1], 9)
    return np.stack([np.interp(t, s, ring[:, 0]), np.interp(t, s, ring[:, 1])], 1)


def _base(o) -> np.ndarray:
    """Plan + height of an object's base vertices (within 0.3 m of its
    lowest point), at most 64, local metres (absolute)."""
    V = o.tris.reshape(-1, 3)
    B = V[V[:, 2] <= o.ymin + 0.3]
    if len(B) > 64:
        B = B[np.linspace(0, len(B) - 1, 64).astype(int)]
    return B + np.array([o.e, o.n, 0.0])


def float_bury(sc) -> list:
    """Each object's BASE vertices against the drawn ground: a base corner
    hanging over the ground floats, one under it is buried."""
    if sc.zgrid is None:
        return []
    out = []
    for o in sc.objects:
        if not o.resolved or o.tris is None or not len(o.tris) or o.kind in ("frangible", "agp"):
            continue
        if o.kind == "ground" and o.ymax - o.ymin < 0.01:
            continue
        if o.ymin > 0.3 and not math.isfinite(o.msl):
            continue  # authored above its anchor on purpose
        dat = o.datum or (o.e, o.n)
        zg = float(sc.ground_z(dat[0], dat[1]))
        if not math.isfinite(zg):
            continue
        z_anchor = o.msl if math.isfinite(o.msl) else zg
        B = _base(o)
        g = sc.ground_z(B[:, 0], B[:, 1])
        ok = np.isfinite(g)
        if not ok.any():
            continue
        gap = z_anchor + B[ok, 2] - g[ok]  # + = base above ground
        small = o.kind == "small"
        lim = FLOAT_SMALL_M if small else FLOAT_M
        k = int(np.argmax(gap))
        # a vehicle is unsupported when it is off the ground as a whole (median), a
        # building when any base corner hangs (a visible gap under it)
        if (np.median(gap) if small else gap[k]) > lim:
            sev = "major" if gap[k] > 1.5 or small else "minor"
            p = B[ok][k]
            out.append(
                finding(
                    sc,
                    "objects",
                    "unsupported_vehicle_or_person" if small else "floating_object",
                    sev,
                    p[0],
                    p[1],
                    f"{_short(o.name)}: a base corner hangs {gap[k]:.1f} m above the drawn ground",
                    "Plausibility: object seated on the drawn ground",
                    gap[k],
                    lim,
                    object=o.name,
                )
            )
        k = int(np.argmin(gap))
        if (
            -gap[k] > BURY_M and not small and o.kind != "civil"
        ):  # bridge ends sink into embankments
            p = B[ok][k]
            sev = "major" if -gap[k] > 2 * BURY_M else "minor"
            out.append(
                finding(
                    sc,
                    "objects",
                    "buried_object",
                    sev,
                    p[0],
                    p[1],
                    f"{_short(o.name)}: a base corner is {-gap[k]:.1f} m under the drawn ground",
                    "Plausibility: object seated on the drawn ground",
                    -gap[k],
                    BURY_M,
                    object=o.name,
                )
            )
    return out


def safety_areas(sc) -> list:
    out = []
    obs = [o for o in sc.objects if o.kind in STRUCT + ("small",)]
    pts = np.array([_samples(o.ring, o.kind == "facade") for o in obs]).reshape(-1, 9, 2)
    cent = pts[:, 8, :]
    stands = [(s, sc.frame.en(s.lat, s.lon)) for s in sc.ap.stands]
    for g in sc.runways:
        r = g["rwy"]
        sa = regs.safety_areas(sc.ap, r)
        mid, ax, L = g["mid"], g["axis"], g["length"]
        inner = geo.rect(mid, ax, L / 2 + sa["inner_len"], sa["inner_hw"])
        outer = geo.rect(mid, ax, L / 2 + sa["outer_len"], sa["outer_hw"])
        flat = pts.reshape(-1, 2)
        hit = {
            k: geo.point_in_poly(flat, ring).reshape(-1, 9).any(1)
            if len(flat)
            else np.zeros(0, bool)
            for k, ring in (("paved", g["rect"]), ("inner", inner), ("outer", outer))
        }
        for i in np.flatnonzero(hit["outer"]):
            o, c = obs[i], cent[i]
            if hit["paved"][i]:
                sev, where = "critical", "on the runway"
            elif hit["inner"][i]:
                sev, where = (
                    ("major" if o.kind != "small" else "minor"),
                    f"inside the {sa['inner']}",
                )
            elif o.kind != "small":
                sev, where = "minor", f"inside the {sa['outer']}"
            else:
                continue
            out.append(
                finding(
                    sc,
                    "objects",
                    "object_in_runway_safety_area",
                    sev,
                    c[0],
                    c[1],
                    f"{_short(o.name)} ({o.kind}) {where} of runway {r.name}",
                    sa["ref"],
                    object=o.name,
                    runway=r.name,
                )
            )
        for s, p in stands:
            if geo.point_in_poly(p, outer)[0]:
                out.append(
                    finding(
                        sc,
                        "objects",
                        "stand_in_runway_safety_area",
                        "major",
                        p[0],
                        p[1],
                        f"Parking position '{s.name}' lies inside the {sa['outer']} of runway "
                        f"{r.name} (no parked aircraft allowed)",
                        sa["ref"],
                    )
                )
    return out


def stands(sc) -> list:
    out = []
    S = sc.ap.stands
    if not S:
        return out
    P = np.array([sc.frame.en(s.lat, s.lon) for s in S]).reshape(-1, 2)
    span = np.array([aptdat.wingspan_m(s.width_class, s.equipment) for s in S])
    paved = sc.on_pavement(P)
    structs = [o for o in sc.objects if o.kind == "structure" and o.resolved]
    jets = [o for o in sc.objects if o.kind == "jetway"]
    jet_pts = [o.ring.mean(0) for o in jets] + [sc.frame.en(j.lat, j.lon) for j in sc.ap.jetways]
    jet_pts = np.array(jet_pts).reshape(-1, 2)
    for k, s in enumerate(S):
        p = P[k]
        hw = span[k] / 2
        if not paved[k] and (
            s.kind in ("gate", "hangar") or "jets" in s.equipment or "heavy" in s.equipment
        ):
            out.append(
                finding(
                    sc,
                    "objects",
                    "stand_off_pavement",
                    "major",
                    p[0],
                    p[1],
                    f"{s.kind} '{s.name}' ({s.width_class or 'class ?'}) is not on any paved "
                    "surface (apt.dat pavement, .pol drape or runway)",
                    "Plausibility; parking positions sit on aprons",
                )
            )
        hit = _obstruction(p, s.heading, span[k], structs)
        if hit is not None:
            o, q, along, lat = hit
            sev = "major" if abs(lat) < 0.5 * hw else "minor"
            out.append(
                finding(
                    sc,
                    "objects",
                    "stand_obstructed",
                    sev,
                    q[0],
                    q[1],
                    f"{_short(o.name)} is inside the parked-aircraft envelope of '{s.name}' "
                    f"({span[k]:.0f} m span; {along:+.0f} m along, {lat:+.0f} m across the stand "
                    "heading)",
                    regs.STAND_REF,
                    abs(lat),
                    hw,
                    object=o.name,
                )
            )
        if len(jet_pts) and s.kind == "gate":
            dj = np.linalg.norm(jet_pts - p, axis=1)
            j = int(np.argmin(dj))
            if dj[j] < 45.0:
                to = jet_pts[j] - p
                ang = geo.ang_diff(geo.heading_of(to), s.heading)
                if ang > 115.0:
                    out.append(
                        finding(
                            sc,
                            "objects",
                            "stand_faces_away_from_jetway",
                            "major",
                            p[0],
                            p[1],
                            f"Gate '{s.name}' heading {s.heading:.0f} deg points away from its "
                            f"jetway {dj[j]:.0f} m away (bearing {geo.heading_of(to):.0f} deg)",
                            "Plausibility: nose-in gate faces its boarding bridge",
                            ang,
                            115.0,
                        )
                    )
    mars = {_mars_base(s.name) for s in S if _mars_base(s.name) != s.name}
    for i in range(len(S)):
        d = np.linalg.norm(P[i + 1 :] - P[i], axis=1)
        need = (span[i] + span[i + 1 :]) / 2
        for jj in np.flatnonzero(d < need * 0.5):
            j = i + 1 + int(jj)
            if _mars_base(S[i].name) in mars or _mars_base(S[j].name) in mars:
                continue  # alternate (MARS) positions overlap by design
            out.append(
                finding(
                    sc,
                    "objects",
                    "stands_overlap",
                    "minor",
                    P[i][0],
                    P[i][1],
                    f"Stands '{S[i].name}' and '{S[j].name}' are {d[jj]:.0f} m apart: two "
                    f"aircraft of their classes cannot park at once",
                    regs.STAND_REF,
                    float(d[jj]),
                    float(need[jj]),
                )
            )
    for o in jets:
        c = o.ring.mean(0)
        if len(P) and np.min(np.linalg.norm(P - c, axis=1)) > 70.0:
            out.append(
                finding(
                    sc,
                    "objects",
                    "jetway_without_stand",
                    "minor",
                    c[0],
                    c[1],
                    f"{_short(o.name)} has no parking position within 70 m",
                    "Plausibility (apt.dat 1300 row per served gate)",
                    object=o.name,
                )
            )
    return out


def _mars_base(name: str) -> str:
    """'Gate D31A' -> 'Gate D31' (alternate-position suffix stripped)."""
    n = name.strip()
    return n[:-1].rstrip() if len(n) > 2 and n[-1].isalpha() and n[-2].isdigit() else n


def _obstruction(p, heading, span, structs):
    """First structure with geometry over 1.5 m tall inside the parked
    aircraft's envelope.  The 1300 point is taken as the nose-wheel stop:
    the fuselage runs back ~one span from it, the wings sit 15-75 % of a
    span behind it [assumption, see rubric]."""
    fwd = geo.bearing_vec(heading)
    side = np.array([fwd[1], -fwd[0]])
    hw = span / 2
    for o in structs:
        if o.tris is None or np.linalg.norm(o.ring.mean(0) - p) > span + 120:
            continue
        V = o.tris.reshape(-1, 3)
        V = V[V[:, 2] > o.ymin + 1.5]
        if not len(V):
            continue
        rel = V[:, :2] + np.array([o.e, o.n]) - p
        along, lat = rel @ fwd, rel @ side
        wing = (along > -0.75 * span) & (along < -0.15 * span) & (np.abs(lat) < hw)
        body = (along > -span) & (along < 0.0) & (np.abs(lat) < 2.5)
        m = wing | body
        if m.any():
            k = int(np.flatnonzero(m)[0])
            return o, p + rel[k], float(along[k]), float(lat[k])
    return None


def duplicates_overlaps(sc) -> list:
    out = []
    seen: dict = {}
    for o in sc.objects:
        if not o.resolved or o.kind == "frangible":
            continue
        key = (o.name, round(o.e * 2), round(o.n * 2), round(o.heading / 3))
        if key in seen:
            out.append(
                finding(
                    sc,
                    "objects",
                    "duplicate_object",
                    "major",
                    o.e,
                    o.n,
                    f"{_short(o.name)} placed twice at the same spot (z-fighting)",
                    "Plausibility",
                    object=o.name,
                )
            )
        seen[key] = o
    obs = [o for o in sc.objects if o.resolved and o.kind == "structure"]
    if len(obs) < 2:
        return out
    lo = np.array([o.ring.min(0) for o in obs])
    hi = np.array([o.ring.max(0) for o in obs])
    area = np.array([abs(geo.poly_area(o.ring)) for o in obs])
    order = np.argsort(lo[:, 0])
    lo, hi, area = lo[order], hi[order], area[order]
    obs = [obs[i] for i in order]
    for i in range(len(obs)):
        j1 = int(np.searchsorted(lo[:, 0], hi[i, 0], side="right"))
        if j1 <= i + 1:
            continue
        cand = np.arange(i + 1, j1)
        cand = cand[
            (lo[cand, 1] < hi[i, 1])
            & (hi[cand, 1] > lo[i, 1])
            & (np.minimum(area[cand], area[i]) > 20)
        ]
        for j in cand:
            a, b = obs[i], obs[j]
            if (a.datum is not None and a.datum == b.datum) or (
                abs(a.e - b.e) < 0.5 and abs(a.n - b.n) < 0.5
            ):
                continue  # pieces of one AGP group / one multi-part model
            ar = min(area[i], area[j])
            ov = geo.overlap_area(a.ring, b.ring, grid=max(0.5, float(np.sqrt(ar)) / 30))
            if ov > 0.3 * ar:
                c = (a.ring.mean(0) + b.ring.mean(0)) / 2
                out.append(
                    finding(
                        sc,
                        "objects",
                        "intersecting_objects",
                        "minor",
                        c[0],
                        c[1],
                        f"{_short(a.name)} and {_short(b.name)} footprints overlap "
                        f"{ov:.0f} m2 ({100 * ov / ar:.0f}% of the smaller)",
                        "Plausibility",
                        ov,
                        0.3 * ar,
                        object=a.name,
                        other=b.name,
                    )
                )
    return out


def vegetation(sc) -> list:
    out = []
    for name, rings in sc.forests:
        ring = rings[0]
        lo, hi = ring.min(0), ring.max(0)
        step = max(3.0, float(np.sqrt(np.prod(np.maximum(hi - lo, 1.0)) / 4000.0)))
        xs, ys = np.arange(lo[0], hi[0], step), np.arange(lo[1], hi[1], step)
        if not len(xs) or not len(ys):
            continue
        G = np.stack(np.meshgrid(xs, ys), -1).reshape(-1, 2)
        G = G[geo.in_rings(G, rings)]
        if not len(G):
            continue
        on = sc.on_pavement(G)
        area = on.sum() * step * step
        if area > 30:
            rw = any(geo.point_in_poly(G[on], g["rect"]).any() for g in sc.runways)
            p = G[on][len(G[on]) // 2]
            out.append(
                finding(
                    sc,
                    "objects",
                    "vegetation_on_pavement",
                    "critical" if rw else "major",
                    p[0],
                    p[1],
                    f"Forest {_short(name)} covers {area:.0f} m2 of pavement",
                    "Plausibility; FAA AC 150/5300-13B §3.10 / Annex 14 §3.4 (strips "
                    "free of trees)",
                    area,
                    30,
                    object=name,
                )
            )
    return out


def _short(name: str) -> str:
    return name.rsplit("/", 1)[-1]

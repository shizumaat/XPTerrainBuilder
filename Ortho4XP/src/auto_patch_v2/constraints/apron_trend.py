"""THE APRON BODY'S TARGET SURFACE — the ground's 2-D long-wave trend at
every vertex of a body larger than the fit window (owner RULINGS
2026-09-10ar; spec §8.7).

§8.6 (2) gave every APRON BODY three affine rows: its mean and its two
first moments against the same moments of the production DEM under it, so
the body's least-squares PLANE follows the ground's — level AND tilt.
10ar measured what that still leaves open.  LEMD's T4S apron is a single
439 x 1,242 m body; its plane was satisfied while the body's pit CORNER
sat 1.2 m under its own DEM, and the sheet fell 0.79 m over the last
23.8 m into the basin rim.  A plane has no LOCAL REACH: it is the chain's
"right mean, no tilt" defect (10t) one order up — the right tilt, no
curvature.

THE RULE (10ar).  An apron body targets the ground's 2-D LONG-WAVE TREND
at EVERY vertex: a moving quadratic SURFACE fit of the production DEM,
tricube-weighted over radius ``[design] runway_profile_window_m``
(``constraints/surface_trend.py``, the 2-D sibling of ``trend.py``),
priced at the weak ``[design] apron_trend``.  For a body whose plan
DIAMETER exceeds the window this REPLACES its three affine rows; a body
at or under the window keeps them, because inside one window the trend
IS its plane to the fit's own precision and three rows are cheaper than N.

THE GROUND ENTERS PAVEMENT ONLY THROUGH LONG-WAVE TRENDS (08t (1)): the
window is longer than any DEM artefact the owner has read as "unrealistic
undulation", and the fit's degree is bounded by what its in-window samples
resolve — the same statement §21.2 (5) makes for the runway and §8.6 for
the taxi chain.

WHAT TAKES NO ROW HERE.  A vertex the apron shares with the RUNWAY family
(the runway owns its value, its contact is hard and flush) and a vertex
already carrying a ``taxi_trend`` row: two authorities on one vertex is
the ``emit consensus mints violations`` class.  A ``pad_level`` vertex is
dropped at the ROW SITE (``solve/design.py``), where the pad register is
known, exactly as it is dropped from the plane rows (10l).

THE BODIES ARE THE DATUM'S BODIES.  Connected faces of ``apron_roles``
sharing a vertex — the same construction ``solve/rows._role_bodies_faced``
makes, from the same law reader (``law.tables.apron_roles``, moved down a
layer so both packages read one derivation site).  The solve's own
partition additionally drops fixed columns, DEM-less vertices and foreign
shape members, so a solve body is a SUBSET of exactly one body here:
``design.py`` therefore drops the plane rows of any body a published
target touches, and ONE gate decides both.
"""
from __future__ import annotations

import dataclasses as _dc
import math as _math
import time as _time
import typing as _t

import numpy as np
import shapely

from ..airport.dem import on_survey
from ..geom import exact
from ..geom.authored_ground import NEAR_M
from ..geom.diameter import plan_diameter as _diameter_m
from ..geom.trend import dem_many
from ..law import Law
from ..law.tables import airside_stage_roles, apron_roles, role_cap
from ..model.airport import Airport
from ..model.islands import courtyard_faces
from ..model.planar import PlanarMap
from ..model.stage_one import full_map
from .runway_chord import dem_degraded
from .surface_trend import cell_samples, surface_trend_of

__all__ = ["ApronTrendReport", "apron_trend_targets", "with_apron_trend",
           "apron_trend_block"]


class ApronTrendReport(_t.TypedDict, total=False):
    """What the apron trend fit covered."""

    bodies: int                # apron bodies given a 2-D trend target
    bodies_plane: int          # bodies at or under the window (affine rows kept)
    vertices: int              # vertices carrying a trend target
    skipped_runway: int        # apron vertices the runway family owns
    skipped_taxi: int          # vertices already carrying a taxi trend row
    window_m: float
    max_diameter_m: float
    samples: int               # DEM cells the fits were made over
    fit_wall_s: float          # the fit's own wall clock
    max_above_dem_m: float     # the largest target − DEM (the fill it asks)
    max_below_dem_m: float     # the largest DEM − target (the cut)
    fallback: str              # why nothing was fitted, where nothing was
    by_body: list              # [{"ll", "vertices", "diameter_m", ...}]


def _apron_bodies(pm: PlanarMap, law: Law,
                  roles: _t.AbstractSet[str] | None = None) -> list[list[int]]:
    """The connected BODIES of the apron-role faces (faces sharing a
    vertex), each as its vertices carrying a DEM sample — the same
    construction the per-body datum uses (module docstring).  ``roles``
    narrows the faces (default: every ``apron_roles`` role)."""
    roles = apron_roles(law) if roles is None else roles
    parent: dict[int, int] = {}

    def find(v: int) -> int:
        parent.setdefault(v, v)
        while parent[v] != v:
            parent[v] = parent[parent[v]]
            v = parent[v]
        return v

    # THE COURTYARD (``model.islands``, lane islands #77): an apron island
    # in a pad hole takes the pad rim's level, never a trend
    court = courtyard_faces(pm, law)
    members: list[list[int]] = []
    for f in pm.faces.values():
        if f.role not in roles or f.id in court:
            continue
        vs = [v for ring in (f.ring, *f.holes) for v in pm.ring_vertices(ring)]
        if not vs:
            continue
        r0 = find(vs[0])
        for v in vs[1:]:
            parent[find(v)] = r0
        members.append(vs)
    acc: dict[int, set[int]] = {}
    for vs in members:
        for v in vs:
            acc.setdefault(find(v), set()).add(v)
    out = []
    for group in acc.values():
        keep = sorted(v for v in group if pm.vertices[v].dem_z is not None)
        if keep:
            out.append(keep)
    return out


def _dry(pm: PlanarMap, airport: Airport):
    """The DEM reader of the cells: no value under a deck over water (#2156:
    the sea under the pier beside an apron is not its ground), nor inside a
    shape of the pack's authored ground."""
    ground = getattr(pm, "authored_ground", None)
    decks = [shapely.Polygon(d.ring) for d in getattr(pm, "water_decks", ()) or ()]
    if not decks and ground is None:
        return lambda a, b: dem_many(airport.dem, a, b)
    plan = shapely.union_all(decks + ([] if ground is None else [ground.plan]))
    shapely.prepare(plan)

    def z(a, b) -> np.ndarray:
        return np.where(shapely.contains_xy(plan, a, b), np.nan, dem_many(airport.dem, a, b))
    return z


def _bend_grade(law: Law) -> float:
    """The grade a trend comes back on after a height it is bent to: half the apron's own."""
    return 0.5 * min(float(c.longitudinal) for r in sorted(apron_roles(law))
                     if (c := role_cap(law, r)) is not None and c.longitudinal)


def _down_to_walls(pm: PlanarMap, law: Law, airport: Airport):
    """``fit(xy, vals)``: an apron's trend taken down to the low ground at the foot of
    every retaining wall it ends at (``WallSides.paved_foot``; owner RULINGS 2026-12-31c:
    the wall sets the step, and the low ground comes down to its foot, aircraft pavement
    included), back on the trend where half its own grade has made it up; never up, never
    through a wall, off the wall never under the survey (an apron as low as its ground
    stays), a target inside the law's caps like the trend it is; ``None`` without such a
    wall.  Stage 1's map is cut at no wall and reads the full map's.  MEASURED KBIL
    45.803680,-108.541540: 0.9 m of apron over the survey at the wall, 0.5 m of a 1.4 m
    step left."""
    full = full_map()
    held = (getattr(airport, "retaining_walls", ()) or () if full is None
            or pm.authored_ground is None else full.authored_ground.retaining)
    walls = [w for w in held if w.paved_foot]
    if not walls:
        return None
    grade = _bend_grade(law)
    # (the models of a row that goes on are one wall)
    shut = shapely.union_all([w.poly for w in held]).buffer(
        0.5 * NEAR_M, join_style="mitre").buffer(-0.5 * NEAR_M - 0.01, join_style="mitre")
    shapely.prepare(shut)
    survey = on_survey(airport).dem

    def fit(xy: np.ndarray, vals: np.ndarray) -> np.ndarray:
        pts, down, at = shapely.points(xy), np.zeros(len(xy)), []
        most = np.fmax(vals - dem_many(survey, xy[:, 0], xy[:, 1]), 0.0)
        for w in walls:
            s, z = np.array([q for q in w.paved_foot if q[1] is not None], float).T
            k = np.flatnonzero(shapely.dwithin(w.lower, pts, NEAR_M) & (
                shapely.distance(w.lower_face, pts) < shapely.distance(w.upper_face, pts)))
            off = vals[k] - np.interp(shapely.line_locate_point(w.lower_face, pts[k]), s, z)
            at += [(int(i), float(o)) for i, o in zip(k, off, strict=True) if o > 0.0]
            most[k] = np.fmax(most[k], off)      # (the survey smears the step at the wall)
        for i, o in at:
            near = np.flatnonzero(shapely.dwithin(pts, pts[i], o / grade))
            seen = near[~shapely.intersects(shut, shapely.linestrings(np.stack(
                [np.broadcast_to(xy[i], (len(near), 2)), xy[near]], axis=1)))]
            down[seen] = np.maximum(down[seen], o - grade * np.hypot(*(xy[seen] - xy[i]).T))
        return vals - np.fmin(down, most)
    return fit


def _back_to_trend(pm: PlanarMap, law: Law):
    """``fit(vs, xy, vals)``: a body's trend bent to the airside contacts of
    the pack's authored ground standing on it -- each contact's whole height
    off the trend at the contact, back on the trend where half the apron's
    own grade has made it up (the taxi chain's rule at a landfall,
    ``taxi_trend._landfall_pins``); ``None`` without one."""
    if getattr(pm, "authored_shift", None) is None:
        return None
    top = {v: float(t) for a in pm.deck_anchors if a.absolute
           for v, t in zip(a.stations, a.station_tops, strict=True)}
    grade = _bend_grade(law)

    def fit(vs, xy, vals):
        at = [(k, top[v]) for k, v in enumerate(vs) if v in top]
        if not at:
            return vals
        from scipy.spatial import cKDTree
        i = [k for k, _t0 in at]
        off = np.array([t for _k, t in at]) - vals[i]
        d, j = cKDTree(xy[i]).query(xy)
        return vals + np.sign(off[j]) * np.maximum(0.0, np.abs(off[j]) - grade * d)
    return fit


def apron_trend_targets(pm: PlanarMap, law: Law, airport: Airport,
                        report: ApronTrendReport | None = None
                        ) -> dict[int, float]:
    """Vertex id -> the ground's 2-D trend under it, for every apron body
    whose plan diameter exceeds the fit window (module docstring)."""
    window = float(law.tables.emit.design.runway_profile_window_m)
    degraded = dem_degraded(airport)
    bodies = _apron_bodies(pm, law)
    if report is not None:
        report.update(window_m=window, bodies=0, bodies_plane=0, vertices=0,
                      skipped_runway=0, skipped_taxi=0, max_diameter_m=0.0,
                      samples=0, fit_wall_s=0.0, max_above_dem_m=0.0,
                      max_below_dem_m=0.0, by_body=[])
    if degraded:
        if report is not None:
            report["fallback"] = degraded
            report["bodies_plane"] = len(bodies)
        return {}
    rwy = frozenset(law.tables.precedence.runway_family.members)
    taxi_held = set(pm.taxi_trend_z)
    t0 = _time.perf_counter()
    out: dict[int, float] = {}
    n_big = n_small = n_rwy = n_taxi = n_samples = 0
    worst_d = above = below = 0.0
    by_body: list[dict[str, _t.Any]] = []
    # AIRSIDE IS FITTED OVER AIRSIDE ALONE (issue #67; §20b (1), 14ah
    # "airside is king").  ``apron_roles`` is the BENDING class, and it
    # holds the pad (``building``), ``groundside_pavement`` and
    # ``parking_lot`` beside ``apron``: one body over all of them made the
    # CELLS the trend is fitted on — and so every apron vertex's target
    # within a window of them — a function of where a pad's outline runs.
    # MEASURED at HECA (capture on main be2dfd43): a 142 m square trimmed
    # off one pad outline RETARGETED 680 stage-1 apron rows by up to 0.36 m
    # 250-750 m away, and with it moved airside 1 km off.  So the trend is
    # taken in TWO passes: first the bodies of the airside-stage apron
    # faces alone, which give every AIRSIDE vertex its target; then the
    # whole bending bodies, which give a target to the CONFORMING vertices
    # (pad, lot, groundside pavement) only — they may read the airside's
    # cells, the airside never reads theirs.
    air_roles = frozenset(apron_roles(law)) & airside_stage_roles(law)
    air_v: set[int] = set()
    for f in pm.faces.values():
        if f.role in air_roles:
            for ring in (f.ring, *f.holes):
                air_v.update(pm.ring_vertices(ring))
    over = getattr(pm, "water_decks", ()) or getattr(pm, "authored_ground", None) is not None
    back, to_walls = _back_to_trend(pm, law), _down_to_walls(pm, law, airport)
    passes = [(vs, None) for vs in _apron_bodies(pm, law, air_roles)]
    passes += [(vs, air_v) for vs in bodies]
    for vs, skip in passes:
        if skip is not None and all(v in skip for v in vs):
            continue                # a body of airside alone: pass one's
        xy = np.asarray([pm.vertices[v].xy for v in vs], dtype=float)
        diam = _diameter_m(xy)
        worst_d = max(worst_d, diam)
        small, down = diam <= window, None if skip is not None else to_walls
        if small and down is None:
            # inside one window the trend IS the plane: the three affine
            # rows stand, unchanged (spec §8.7 (2)), but in a body a wall takes down
            n_small += 1
            continue
        z = np.asarray([float(pm.vertices[v].dem_z) for v in vs], dtype=float)
        # THE CELL'S VALUE IS THE DEM AVERAGED OVER IT, never one sample:
        # an apron's vertices sit on a lattice its own edges make, and one
        # sample per cell ALIASES ground noise into the trend (measured,
        # ``surface_trend``'s docstring).  Where the frame cannot be
        # re-read the body's own vertex samples stand — never an invented
        # value (plan §2).
        try:
            cells = [c for c in cell_samples(xy, window, _dry(pm, airport))
                     if not over or _math.isfinite(c[2])]
        except Exception:
            cells = list(zip(xy[:, 0], xy[:, 1], z))
        tr = surface_trend_of(cells or zip(xy[:, 0], xy[:, 1], z), window)
        if tr is None:
            n_small += 1
            continue
        n_samples += tr.samples
        vals = tr.at(xy[:, 0], xy[:, 1])
        if down is not None:
            if small:                   # (the plane its three rows would give it)
                a = np.c_[xy - xy.mean(axis=0), np.ones(len(xy))]
                vals = a @ np.linalg.lstsq(a, z, rcond=None)[0]
            low = down(xy, vals)
            if small and (low == vals).all():
                n_small += 1
                continue
            vals = low
        if back is not None:
            vals = back(vs, xy, vals)
        n = 0
        for v, t, dem in zip(vs, vals, z):
            if not _math.isfinite(float(t)):
                continue
            # THE RUNWAY OWNS ITS OWN VERTICES, and a vertex already held by
            # the taxi chain's trend takes no second authority
            if any(r in rwy for r in pm.roles_at(v)):
                n_rwy += 1
                continue
            if v in taxi_held:
                n_taxi += 1
                continue
            if skip is not None and v in skip:
                continue            # an airside vertex: the first pass's
            out[v] = float(t)
            n += 1
            above = max(above, float(t) - float(dem))
            below = max(below, float(dem) - float(t))
        if n:
            n_big += 1
            by_body.append({"ll": [pm.vertices[vs[0]].key[0],
                                   pm.vertices[vs[0]].key[1]],
                            "vertices": n, "diameter_m": round(diam, 1),
                            "samples": tr.samples})
        else:
            n_small += 1
    if report is not None:
        report.update(bodies=n_big, bodies_plane=n_small, vertices=len(out),
                      skipped_runway=n_rwy, skipped_taxi=n_taxi,
                      max_diameter_m=round(worst_d, 1), samples=n_samples,
                      fit_wall_s=round(_time.perf_counter() - t0, 3),
                      max_above_dem_m=round(above, 3),
                      max_below_dem_m=round(below, 3),
                      by_body=sorted(by_body,
                                     key=lambda r: -r["diameter_m"])[:12])
    return out


def with_apron_trend(pm: PlanarMap, law: Law, airport: Airport,
                     report: ApronTrendReport | None = None) -> PlanarMap:
    """``pm`` with the apron bodies' target surfaces published in
    ``apron_trend_z`` (its own channel — see the module docstring)."""
    targets = apron_trend_targets(pm, law, airport, report)
    if not targets:
        return pm
    return _dc.replace(pm, apron_trend_z=dict(targets))


def apron_trend_block(pm: PlanarMap, law: Law,
                      z: _t.Sequence[float]) -> dict[str, _t.Any]:
    """THE REPORT the round owes (spec §8.7): per apron body carrying a 2-D
    trend, the BUILT surface against the published target (RMS and max) and
    the body's own mean z − DEM.  Read after the solve and the projection,
    from the SAME channel the rows were priced from, so the number is the
    residual of the row that exists."""
    at = pm.apron_trend_z
    if not at:
        return {}
    rows: list[dict[str, _t.Any]] = []
    worst = 0.0
    for vs in _apron_bodies(pm, law):
        d2 = []
        dem2 = []
        for v in vs:
            t = at.get(v)
            if t is None:
                continue
            d2.append(float(z[v]) - float(t))
            dem = pm.vertices[v].dem_z
            if dem is not None:
                dem2.append(float(z[v]) - float(dem))
        if not d2:
            continue
        rms = _math.sqrt(sum(x * x for x in d2) / len(d2))
        mx = max(abs(x) for x in d2)
        worst = max(worst, mx)
        xy = np.asarray([pm.vertices[v].xy for v in vs], dtype=float)
        rows.append({"ll": [pm.vertices[vs[0]].key[0], pm.vertices[vs[0]].key[1]],
                     "diameter_m": round(_diameter_m(xy), 1),
                     "vertices": len(d2),
                     "rms_m": round(rms, 3), "max_m": round(mx, 3),
                     "mean_off_dem_m": round(sum(dem2) / len(dem2), 3)
                     if dem2 else None})
    rows.sort(key=lambda r: -r["max_m"])
    n = max(1, sum(r["vertices"] for r in rows))
    return {"bodies": len(rows), "vertices": len(at),
            "worst_residual_m": round(worst, 3),
            "rms_m": round(_math.sqrt(sum(exact.sq(r["rms_m"]) * r["vertices"]
                                          for r in rows) / n), 3),
            "by_body": rows[:12]}

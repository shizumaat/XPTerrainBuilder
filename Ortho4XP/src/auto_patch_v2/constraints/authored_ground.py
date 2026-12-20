"""ONE SHIFT PER STRUCTURE of a pack's authored ground (owner 2026-12-20:
"moving the whole authored complex and mesh patch to minimize the required
grade between it and runways"; ``airport/authored_ground``, spec
msfs-terrain-schema2 §2).

A structure's shift ``s`` leaves the least height for the pavement to make
up between it and what the runways and the law give: at every airside
contact vertex the authored height ``a`` and the lawful reference ``R`` (the
taxi trend, else the apron trend, else the ground's own, each held to the
runways and blind inside the file's shapes), and ``s`` the median of ``R -
a`` weighted by the contact's length.  Where the median is an interval the
point of it nearest the terrain's own fit; with no airside contact the
terrain fit itself.

:func:`with_shift` is the ONE site that puts a shift on the map: every
authored height of it -- floor faces, wall tops, contacts -- carries its
structure's shift from there on, and nothing is tilted or split.
"""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t

import numpy as np
import shapely

from ..geom.authored_ground import NEAR_M, STEP_M
from ..law import Law
from ..law.tables import road_family_roles, rolled_on_roles
from ..model.airport import Airport
from ..model.planar import PlanarMap
from ..model.structures import AUTHORED_MARK, OBJECT_FLOOR_REF
from .surface_trend import cell_samples, surface_trend_of

__all__ = ["Shifts", "shifts", "with_shift", "record", "lines"]


@_dc.dataclass(frozen=True)
class Shifts:
    """The shifts (m, to 0.001), the terrain fit of every structure, the
    reference at every airside contact vertex (``vertex -> (structure, a, R,
    length)``) and the structures no reference reached."""

    of: _t.Mapping[int, float]
    terrain: _t.Mapping[int, float]
    contacts: _t.Mapping[int, tuple[int, float, float, float]]
    terrain_only: tuple[int, ...]

    def line(self) -> str:
        v = sorted(self.of.values())
        if not v:
            return "no structure with a height"
        return (f"{len(v)} structure(s) moved: {v[0]:+.3f} .. {v[-1]:+.3f} m, median "
                f"{float(np.median(v)):+.3f}; {len(self.terrain_only)} by the terrain alone "
                f"(authored_shift_terrain_only); {len(self.contacts)} airside contact vertices")


def shifts(pm: PlanarMap, law: Law, airport: Airport) -> Shifts:
    """The shifts of ``pm.authored_ground`` (module doc), ``pm`` the planar
    map before any shift and before the target channels."""
    g = pm.authored_ground
    ks = g.moving()
    terrain = _terrain(g, law, airport)
    rows = _contacts(pm, law, airport)
    of, alone = {}, []
    for k in ks:
        mine = [(r - a, w) for s, a, r, w in rows.values() if s == k]
        if not mine:
            alone.append(k)
            of[k] = terrain[k]
            continue
        of[k] = _median(mine, terrain[k])
    return Shifts({k: round(float(s), 3) for k, s in of.items()}, terrain, rows, tuple(alone))


def _median(rows: _t.Sequence[tuple[float, float]], near: float) -> float:
    """The weighted median of ``rows`` (value, weight); of an interval the
    point nearest ``near``."""
    rows = sorted(rows)
    half = 0.5 * sum(w for _d, w in rows)
    run = 0.0
    for i, (d, w) in enumerate(rows):
        run += w
        if abs(run - half) <= 1e-6 * half and i + 1 < len(rows):
            return min(max(near, d), rows[i + 1][0])
        if run > half:
            return d
    return rows[-1][0]


def _contacts(pm: PlanarMap, law: Law, airport: Airport
              ) -> dict[int, tuple[int, float, float, float]]:
    """``vertex -> (structure, a, R, length)`` at the airside contacts."""
    from .apron_trend import with_apron_trend
    from .runway_chord import with_runway_chord
    from .taxi_trend import with_taxi_trend
    from .water_deck import anchors
    ans = anchors(_dc.replace(pm, authored_shift=dict.fromkeys(pm.authored_ground.moving(), 0.0)),
                  law, {})
    got: dict[int, list] = {}
    for a in ans:
        if a.object_id[:2] != "ag":
            continue
        line = shapely.LineString(a.line)
        at = sorted((float(line.project(shapely.Point(pm.vertices[v].xy))), v, z)
                    for v, z in zip(a.stations, a.station_tops, strict=True))
        cut = [0.0, *((p[0] + q[0]) / 2.0 for p, q in zip(at, at[1:], strict=False)), line.length]
        for (_s, v, z), lo, hi in zip(at, cut, cut[1:], strict=False):
            got.setdefault(v, [int(a.object_id[2:]), float(z), math.nan, 0.0])[3] += hi - lo
    if not got:
        return {}
    ref = with_apron_trend(with_taxi_trend(with_runway_chord(pm, law, airport), law, airport),
                           law, airport)
    left = []
    for v, row in got.items():
        r = ref.taxi_trend_z.get(v, ref.apron_trend_z.get(v))
        row[2] = math.nan if r is None else float(r)
        if r is None:
            left.append(v)
    if left:
        window = float(law.tables.emit.design.runway_profile_window_m)
        xy = np.array([pm.vertices[v].xy for v in left], float)
        dry = _outside(pm.authored_ground.plan, airport)
        # (a cell the shapes reach into keeps what of it is ground)
        trend = surface_trend_of([c for c in cell_samples(_round(xy, window), window, dry)
                                  if math.isfinite(c[2])], window)
        for v, z in zip(left, trend.at(xy[:, 0], xy[:, 1]) if trend is not None
                        else [math.nan] * len(left), strict=True):
            got[v][2] = float(z)
    return {v: tuple(row) for v, row in got.items() if math.isfinite(row[2])}


def _round(xy: np.ndarray, window: float) -> np.ndarray:
    """``xy`` and the places half a window round it: the ground the trend at
    ``xy`` is fitted over."""
    step = np.linspace(-0.5 * window, 0.5 * window, 11)
    ox, oy = (a.ravel() for a in np.meshgrid(step, step))
    return np.unique((xy[:, None, :] + np.c_[ox, oy][None]).reshape(-1, 2), axis=0)


def _dem(airport: Airport, xs, ys) -> np.ndarray:
    many = getattr(airport.dem, "z_many", None)
    if callable(many):
        return np.asarray(many(np.asarray(xs, float), np.asarray(ys, float)), float)
    return np.array([airport.dem.z(float(x), float(y)) for x, y in zip(xs, ys, strict=True)])


def _outside(plan, airport: Airport):
    shapely.prepare(plan)
    return lambda x, y: np.where(shapely.contains_xy(plan, x, y), np.nan, _dem(airport, x, y))


def _terrain(g, law: Law, airport: Airport) -> dict[int, float]:
    """Per structure the median of DEM minus authored height where it stands
    AT the ground: round its pads; with none, along its wall tops and airside
    contacts; with none, along its road contacts; a cut's floor only where
    it has nothing else (its outline lies a wall's height under the DEM)."""
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    by: dict[int, list] = {}
    for s in g.shapes:
        if s.z:
            by.setdefault(s.structure, []).append(s)
    out = {}
    for k, shapes in by.items():
        pads = [s for s in shapes if s.kind == "pad"]
        lines = []
        if pads:
            rim = shapely.union_all([s.polygon for s in shapes
                                     if s.kind in ("pad", "floor")]).boundary.buffer(0.1)
            lines = [(s, s.polygon.boundary.intersection(rim)) for s in pads]
        for pick in (lambda s: s.kind == "wall" or s.kind == "contact" and s.meets == "airside",
                     lambda s: s.kind == "contact", lambda s: s.kind == "floor",
                     lambda s: True):
            if any(not ln.is_empty for _s, ln in lines):
                break
            lines = [(s, s.polygon.boundary if s.kind in ("pad", "floor", "deck") else s.line)
                     for s in shapes if pick(s)]
        off = []
        for s, geom in lines:
            for ln in shapely.get_parts(geom):
                n = max(1, int(math.ceil(ln.length / step)))
                xy = shapely.get_coordinates(ln.interpolate((np.arange(n) + 0.5) / n,
                                                            normalized=True))
                off.append(_dem(airport, xy[:, 0], xy[:, 1]) - s.at(xy))
        d = np.concatenate(off) if off else np.zeros(0)
        d = d[np.isfinite(d)]
        out[k] = float(np.median(d)) if d.size else 0.0
    return out


def with_shift(pm: PlanarMap, of: _t.Mapping[int, float]) -> PlanarMap:
    """``pm`` with every authored height moved by its structure's shift
    (module doc)."""
    def mine(ref: str) -> "float | None":
        head = OBJECT_FLOOR_REF + AUTHORED_MARK
        return of.get(int(ref[len(head):].split(".")[0])) if ref.startswith(head) else None

    def floor(f):
        s = mine(f.id)
        return f if s is None else _dc.replace(
            f, faces=f.faces + np.array([0.0, 0.0, s]), floor_z=f.floor_z + s)

    def cut(c):
        s = mine(c.id)
        return c if s is None else _dc.replace(c, faces=tuple(_dc.replace(
            f, crest=tuple((x, y, z + s) for x, y, z in f.crest)) for f in c.faces))
    return _dc.replace(pm, authored_shift=dict(of),
                       object_floors=tuple(floor(f) for f in pm.object_floors),
                       walled_cuts=tuple(cut(c) for c in pm.walled_cuts))


def record(pm: PlanarMap, z: _t.Sequence[float], law: Law, to_ll) -> "dict | None":
    """What the sidecar and the report carry (``None`` without the file): the
    shifts, every airside contact vertex the solved surface ``z`` leaves more
    than the format's step off its moved height (``unmet``: where, how far),
    the runway vertices a contact lies on so, the road contacts no road
    reaches, the portals under no deck, and the planar stage's notes."""
    g, of = pm.authored_ground, pm.authored_shift
    if g is None or of is None:
        return None
    paved = rolled_on_roles(law) | set(law.tables.precedence.runway_family.members)
    roads = set(road_family_roles(law))
    by = {v: {pm.faces[f].role for f in vx.incident_faces} for v, vx in pm.vertices.items()}
    vs = [v for v, r in by.items() if r & (paved | roads)]
    tree = shapely.STRtree(shapely.points([pm.vertices[v].xy for v in vs]))
    decks = shapely.union_all([d.polygon for d in g.of("deck")]).buffer(NEAR_M)
    out: dict = {"file": g.sha256, "converter": g.converter,
                 "shifts": {str(k): s for k, s in sorted(of.items())},
                 "unmet": [], "road_contacts_no_road": [], "authored_portal_no_deck": [],
                 "notes": list(g.notes)}

    def ll(x, y):
        lat, lon = to_ll(x, y)
        return [round(float(lat), 6), round(float(lon), 6)]
    for c in g.of("contact"):
        on = [vs[int(k)] for k in tree.query(c.line, predicate="dwithin", distance=NEAR_M)]
        mid = c.line.interpolate(0.5, normalized=True)
        if c.meets != "airside":
            if not any(by[v] & roads for v in on):
                out["road_contacts_no_road"].append([f"{c.structure}.{c.n}", *ll(mid.x, mid.y)])
            continue
        on = [v for v in on if by[v] & paved]
        if not on:
            out["unmet"].append([f"{c.structure}.{c.n}", *ll(mid.x, mid.y), None])
        for v, top in zip(on, c.at([pm.vertices[v].xy for v in on]) + of[c.structure]
                          if on else (), strict=True):
            off = float(z[v]) - float(top)
            if abs(off) > STEP_M:
                out["unmet"].append([f"{c.structure}.{c.n}", *ll(*pm.vertices[v].xy),
                                     round(off, 3)])
    for q in g.of("portal"):
        if not decks.covers(q.line):
            mid = q.line.interpolate(0.5, normalized=True)
            out["authored_portal_no_deck"].append([f"{q.structure}.{q.n}", *ll(mid.x, mid.y)])
    out["unmet"].sort(key=lambda r: -abs(r[3] or math.inf))
    return out


def lines(rec: dict) -> list[str]:
    """One line for the user per thing of :func:`record` that is not as the
    file states it: the contacts not met (each structure's worst) and the
    floors that end at pavement with no deck."""
    worst: dict[str, list] = {}
    for r in rec["unmet"]:
        worst.setdefault(r[0].split(".")[0], []).append(r)
    out = [f"authored ground: structure {k}: {len(rows)} place(s) where the pavement does not "
           f"meet it, worst {'not reached' if rows[0][3] is None else f'{rows[0][3]:+.2f} m'} at "
           f"{rows[0][1]:.6f},{rows[0][2]:.6f}" for k, rows in worst.items()]
    return out + [f"authored ground: {n}" for n in rec["notes"]
                  if n.startswith("authored_floor_under")]

"""THE FORECOURT OF A RAISED PLATFORM RISES TO ITS KERB (owner RULINGS
2026-12-09o; ``docs/specs/heca-road-step-review-20261209.md`` §10).

A pack designed for a flat site stands its terminal platform metres over the
landside DEM (HECA T3: the block at 101.5 m over ground at 88-92 m).  The
owner: raise the landside ground in front of it to kerb level.  THE WITNESS
is the map: a mapped road reaching the platform's rim says the ground there
meets the platform at its kerb.

THE RULE, inside a gap piece (``classify/gap_terrace``, the last stage).  A
PAD station (a rigid pad's ring, ``Station.cls == "pad"``) that a mapped
road's line comes within its ribbon half-width of is a REACH.  The reach is
a RAISED platform's when the ground of another level group comes within the
forecourt DEPTH of it lower by more than one storey (``[building_pad]
low_level_min_step_m``; that group's level: its station nearest the
reach).  The FORECOURT is the piece within the
depth of the platform ring's stations that stand within the depth of a
raised reach (two bank widths, ``2 x [building_pad] platform_collar_max_m``:
the width bound under which a sliver the landing cut severs is the bank's
ground, R-pocket of the spec).  It belongs to the platform's level group --
the knife to the lower ground stands at its far edge, where a road crossing
it ramps (``classify/gap_road_ramp``) -- and the part holding it is held at
the kerb's level flat across (``constraints/gap_follow``'s kerb rows: the
lot law's transverse window from the nearest kerb ring, published as the
part's target).

PURE GEOMETRY, ONE derivation site: ``(candidates, stations, roads) ->
(candidates with the forecourts given to their platforms' groups, {group:
(forecourt, kerb ring names)})``."""
from __future__ import annotations

import typing as _t

import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.strtree import STRtree

from .evidence import polygon_parts

__all__ = ["forecourts", "forecourt_depth_m"]

PAD = "pad"


def forecourt_depth_m(law) -> float:
    """THE FORECOURT'S DEPTH (module docstring): two bank widths."""
    return 2.0 * float(law.tables.structures.building_pad.platform_collar_max_m)


def _reaches(stations, roads) -> list[int]:
    """The PAD stations a mapped road's line comes within its ribbon
    half-width of."""
    pad = [i for i, s in enumerate(stations) if s.cls == PAD]
    if not pad or not roads:
        return []
    lines = [ln for ln, _hw in roads]
    hws = np.array([hw for _ln, hw in roads], dtype=float)
    pts = shapely.points([stations[i].xy for i in pad])
    pi, li = STRtree(lines).query(pts, predicate="dwithin", distance=float(hws.max()))
    return sorted({pad[int(p)] for p, k in zip(pi.tolist(), li.tolist(), strict=True)
                   if shapely.distance(pts[int(p)], lines[int(k)]) <= hws[int(k)]})


def _raised(i: int, stations, grp: np.ndarray, cands, depth: float,
            storey: float) -> bool:
    """Is reach ``i`` a RAISED platform's: does the ground of another level
    group come within the forecourt ``depth`` of it, lower by more than one
    ``storey`` (that group's level there: its station nearest ``i``)?"""
    s = stations[i]
    P = shapely.Point(s.xy)
    gi = int(grp[i])
    for g in sorted({g for g, q in cands if g != gi and q.distance(P) <= depth}):
        idx = np.flatnonzero(grp == g)
        if not len(idx):
            continue
        d = [np.hypot(stations[k].xy[0] - s.xy[0], stations[k].xy[1] - s.xy[1]) for k in idx]
        if s.z - stations[int(idx[int(np.argmin(d))])].z > storey:
            return True
    return False


def forecourts(cands: list[tuple[int, Polygon]], stations: _t.Sequence[_t.Any],
               grp: np.ndarray, roads: _t.Sequence[tuple[_t.Any, float]],
               depth: float, storey: float, grid: float
               ) -> tuple[list[tuple[int, Polygon]], dict[int, tuple[_t.Any, tuple[str, ...]]]]:
    """The candidates with every raised platform's forecourt given to the
    platform's level group, and ``{group: (forecourt, kerb ring names)}``
    (module docstring).  Unchanged when no raised platform is reached."""
    if depth <= 0.0 or len({g for g, _q in cands}) < 2:
        return cands, {}
    reach = [i for i in _reaches(stations, roads)
             if _raised(i, stations, grp, cands, depth, storey)]
    if not reach:
        return cands, {}
    piece = shapely.union_all([q for _g, q in cands])
    xy = np.array([s.xy for s in stations], dtype=float)
    zones: dict[int, list] = {}
    rings: dict[int, set[str]] = {}
    for i in reach:
        s = stations[i]
        same = [k for k, t in enumerate(stations) if t.ring == s.ring
                and np.hypot(*(xy[k] - xy[i])) <= depth]
        zones.setdefault(int(grp[i]), []).append(
            shapely.union_all([shapely.Point(xy[k]).buffer(depth) for k in same]))
        rings.setdefault(int(grp[i]), set()).add(s.ring)
    # the highest platform first: a forecourt two platforms share is the
    # upper one's (its kerb is the level the lower ground cannot reach)
    level = {g: max(stations[i].z for i in reach if int(grp[i]) == g) for g in zones}
    taken = Polygon()
    got: dict[int, tuple[_t.Any, tuple[str, ...]]] = {}
    for g in sorted(zones, key=lambda g: (-level[g], g)):
        Z = shapely.set_precision(
            shapely.union_all(zones[g]).intersection(piece).difference(taken), grid)
        if Z.is_empty:
            continue
        taken = shapely.union_all([taken, Z])
        got[g] = (Z, tuple(sorted(rings[g])))
    if not got:
        return cands, {}
    out: list[tuple[int, Polygon]] = []
    for g, q in cands:
        out.extend((g, p) for p in polygon_parts(shapely.set_precision(q.difference(taken), grid)))
    for g, (Z, _r) in got.items():
        out.extend((g, p) for p in polygon_parts(Z))
    # adjacent pieces of one group are one candidate
    merged: list[tuple[int, Polygon]] = []
    for g in sorted({g for g, _q in out}):
        geom = shapely.set_precision(shapely.union_all([q for gg, q in out if gg == g]), grid)
        merged.extend((g, p) for p in polygon_parts(geom))
    return merged, got

"""THE GROUNDSIDE NETWORK IN THE LAST STAGES (spec
``docs/specs/groundside-network-spec-v2-20261210.md`` §2.3-2.4; owner
RULINGS 2026-12-10c) -- the HECA prototype.

The network is traced and SOLVED FIRST, on the base, once
(``airport/ground_network.trace``: a witnessed kerb off its floor by more
than a storey); its profile is then a CONSTANT of every last stage.
Nothing about it enters a solve as a row.  Without a seed every function
here returns its input and the last stages are the control's.

1. THE CORRIDOR (:func:`corridor_split`, the cut): in a gap piece the walk
   entered, every network road becomes its own RIBBON cell (role and ref of
   the ribbon mint, ``#gz<k>`` numbers it), cut out of the piece with NO
   knife beside it; the rest of the piece is terraced with the corridor's
   rim as ROAD stations at the profile (:func:`corridor_stations`).
2. THE CONSTANTS (:func:`network_levels`): every vertex of a network face
   (a corridor, a base ribbon the network released) takes the profile at
   its projection on ITS OWN WAY; the last stages fix it there and drop it
   from their followers.  A vertex a rigid, airside or structure face also
   carries keeps its level (``pin_mismatch`` lists a disagreement).
3. THE BASE VIEW (:func:`base_with_network`): the base's levels with the
   released ribbons at the profile -- what every cut and stage reads.
4. THE REPORT: published under ``report["ground_network"]``."""
from __future__ import annotations

import collections
import contextlib
import dataclasses as _dc
import typing as _t

import numpy as np
import shapely
from shapely.geometry import Polygon

from ..airport.ground_network import GroundNetwork, is_airside, trace
from ..airport.road_ways import ribbon_half_width_m
from ..classify.evidence import polygon_parts
from ..law import Law
from ..law.tables import gap_standoff_m
from ..model.planar import (
    OSM_RIBBON_FEEDS,
    face_vertex_set,
    is_gap_ref,
    is_osm_ribbon_ref,
)

__all__ = ["CorridorPlan", "plan_corridors", "corridor_split", "rest_jobs",
           "corridor_stations", "network_levels", "base_with_network", "no_network_arm",
           "CORRIDOR_TAG"]

#: the ref tag of a corridor ribbon (``<feed>:<way>#gz<k>``)
CORRIDOR_TAG = "#gz"
#: a profile this far off a rigid / airside / structure vertex's own level
#: is listed (``pin_mismatch``; spec v2 §2.3, the visibility bar on pavement)
_MISMATCH_M = 0.05
#: the MEASUREMENT ARM's stack (:func:`no_network_arm`)
_ARM: list = []


@contextlib.contextmanager
def no_network_arm() -> _t.Iterator[None]:
    """Inside, nothing is traced: the matched control of spec v2 §4
    (``tools/v2_solve_replay.py --no-ground-network``).  Never a build."""
    _ARM.append(True)
    try:
        yield
    finally:
        _ARM.pop()


@_dc.dataclass(frozen=True)
class CorridorPlan:
    """The traced network and each corridor body: ``bodies`` ``[(way, ref
    stem, highway, body)]`` in way order."""

    network: GroundNetwork
    bodies: tuple
    min_m2: float
    half_width_m: float
    #: the group plates ``[(polygon, level)]`` (RULINGS 2026-12-11a)
    plates: tuple = ()


def _reader(pm, z, law: Law):
    """``make(only, near_m) -> read(pts)``: the base's solved surface at each
    point, read on the face it stands in (``constraints/face_index``, the
    barycentric read), over the faces ``only`` (``None``: all), else the
    nearest within ``near_m``; nan off them."""
    from ..constraints.face_index import FaceIndex

    def make(only, near_m: float):
        fi = FaceIndex(pm, law, skip=None if only is None else (lambda f: f.id not in only))

        def read(pts) -> np.ndarray:
            out = np.full(len(pts), np.nan)
            for i, (x, y) in enumerate(np.asarray(pts, float).reshape(-1, 2)):
                p = (float(x), float(y))
                t = fi.terms_at(p) or (fi.near_terms(p, near_m) if near_m > 0 else None)
                if t:
                    out[i] = sum(w * float(z[v]) for v, w in t)
            return out
        return read
    return make


def _structure_roles() -> frozenset[str]:
    """The STRUCTURE class's roles: the set ``late_stage.BEHIND_STEP``
    names (a structure's floor and ramp roles, its wall void)."""
    from .late_stage import BEHIND_STEP
    return frozenset(BEHIND_STEP.floors) | {BEHIND_STEP.void}


def plan_corridors(cl, airport, law: Law, rules, pm_base, z_base, *,
                   bank_free: bool = False, plates: _t.Sequence = ()) -> CorridorPlan | None:
    """Trace and solve the network on the base and lay each network road's
    corridor in the entered pieces: the corridor edges of the way buffered
    by its ribbon half-width; ``plates`` (RULINGS 2026-12-11a, ``constraints/
    group_plate.plate_levels``) pin the nodes on them and are never written.
    ``None``: nothing traced (or the arm)."""
    from ..classify.gap_mint import _poly
    pieces = [_poly(c.ring, c.holes) for c in cl.cells if is_gap_ref(c.ref)]
    if _ARM or not pieces or not rules.osm_roads.enabled:
        return None
    ways = getattr(airport, "osm_ways", ()) or ()
    make = _reader(pm_base, z_base, law)
    from ..airport.ground_network import REACH_M
    net = trace(pm_base, z_base, pieces, ways, rules.osm_roads.ribbon_highways, law,
                surface=make(None, 0.0), rigid_level=_rigid_reader(pm_base, make),
                structure_roles=_structure_roles(), dem=getattr(airport, "dem", None),
                reach_m=REACH_M, standoff_m=gap_standoff_m(law), bank_free=bank_free,
                plates=plates)
    if net is None:
        return None
    by_id = {w.id: w for w in ways}
    bodies, hw_max = [], 0.0
    for wid, segs in sorted(net.corridor_lines().items()):
        w = by_id.get(wid)
        if w is None or getattr(w, "kind", "") not in OSM_RIBBON_FEEDS:
            continue
        axis = shapely.line_merge(shapely.MultiLineString(segs))
        hw = ribbon_half_width_m(w.tags, law)
        hw_max = max(hw_max, hw)
        bodies.append((wid, f"{OSM_RIBBON_FEEDS[w.kind]}:{wid}",
                       str((w.tags or {}).get("highway")), axis.buffer(hw, cap_style="flat")))
    return CorridorPlan(net, tuple(bodies), float(rules.cells.min_area_m2), hw_max,
                        tuple(plates))


def _rigid_reader(pm, make):
    """The kerb's level: the nearest held block or landing's surface."""
    from ..airport.ground_network import REACH_M, _rigid_faces
    return make(frozenset(_rigid_faces(pm)), REACH_M + 1.0)


def corridor_split(cell, piece: Polygon, plan: CorridorPlan | None
                   ) -> tuple[list, list[Polygon] | None]:
    """STEP 1 for one gap piece: ``(corridor cells, the rest)`` -- the
    network roads' ribbon cells inside ``piece`` (ids to be set by the
    caller) and the piece less them, in parts (NO knife beside a corridor:
    spec v2 §2.4); ``([], None)`` where no network road runs in the piece."""
    if plan is None:
        return [], None
    taken = Polygon()
    out = []
    serial: dict[str, int] = collections.Counter()
    for wid, stem, hw_tag, body in plan.bodies:
        if not body.intersects(piece):
            continue
        got = body.intersection(piece).difference(taken)
        for part in polygon_parts(got):
            if part.area < plan.min_m2:
                continue
            k = serial[stem]
            serial[stem] += 1
            out.append(_dc.replace(
                cell, role="service_road", kind="service_road",
                ref=f"{stem}{CORRIDOR_TAG}{k}",
                ring=tuple(part.exterior.coords)[:-1],
                holes=tuple(tuple(h.coords)[:-1] for h in part.interiors),
                evidence={"osm_ribbon": 1.0, "highway": hw_tag, "ground_network": 1.0,
                          "piece": str(cell.ref), "way": float(wid)}))
            taken = taken.union(part)
    if not out:
        return [], None
    rest = [p for p in polygon_parts(piece.difference(taken)) if p.area >= plan.min_m2]
    return out, rest


def corridor_stations(corr: _t.Sequence, plan: CorridorPlan, law: Law, cap: float,
                      station_type) -> list:
    """The corridors' rims as ROAD stations at the profile (spec v2 §2.4):
    each rim laid at the chord density, ``station_type(xy, z, cls, cap,
    knife, ring)`` (``classify/gap_terrace.Station``)."""
    from ..classify.gap_terrace import ROAD
    from ..planar.chords import stations as chord_stations
    spacing = float(law.tables.emit.chords.station_spacing_m)
    out = []
    for c in corr:
        ring = list(c.ring) + [c.ring[0]]
        pts = np.asarray(chord_stations(ring, spacing), float).reshape(-1, 2)
        z = plan.network.level_at(int(c.evidence["way"]), pts)
        name = f"service_road:{str(c.ref).split('#')[0]}"
        out += [station_type((float(x), float(y)), float(zz), ROAD, cap, 0.0, name)
                for (x, y), zz in zip(pts, z, strict=True) if np.isfinite(zz)]
    return out


def rest_jobs(piece: Polygon, stations: _t.Sequence, rest: list[Polygon] | None,
              law: Law) -> list[tuple[Polygon, list, _t.Callable[[str], str]]]:
    """The terrace jobs of one piece: ``[(polygon, its stations, rename)]``
    -- the piece whole (``rest`` None: as ever, names unchanged), or each
    part of the rest beside its corridors with the stations within the
    follow reach of it, its parts renamed as STEP parts of the piece
    (``gap:<k>/s<j>…``, numbered across the parts: a corridor stands
    between any two of them)."""
    if rest is None:
        return [(piece, stations, lambda sfx: sfx)]
    from ..constraints.gap_follow import reach_m
    rr = max(reach_m(law), reach_m(law, pad=True))
    index: dict = {}

    def job(j: int):
        def rename(sfx: str) -> str:
            seg, _sep, tail = sfx.lstrip("/").partition("/")
            stepped = seg[:1] == "s" and seg[1:].isdigit()
            key = (j, seg if stepped else None)
            if key not in index:
                index[key] = len(index)
            rest_of = ("/" + tail if tail else "") if stepped else sfx
            return f"/s{index[key]}{rest_of}"
        return rename
    out = []
    for j, poly in enumerate(rest):
        st = [s for s in stations if poly.distance(shapely.Point(s.xy)) <= rr]
        out.append((poly, st, job(j)))
    return out


def _way_of(ref) -> int | None:
    """The mapped way a ribbon ref names (``<feed>:<way>[#…][/…]``)."""
    try:
        return int(str(ref).split(":", 1)[1].split("#")[0].split("/")[0])
    except (IndexError, ValueError):
        return None


def _network_faces(pm, net: GroundNetwork) -> list[tuple[_t.Any, int]]:
    """``[(face, way)]``: the corridors and every base ribbon whose way the
    network traced (spec v2 §2.3)."""
    traced = {w for w, run in net.ways.items() if net.net[list(run)].any()}
    out = []
    for f in pm.faces.values():
        if f.role != "service_road" or not is_osm_ribbon_ref(f.ref):
            continue
        w = _way_of(f.ref)
        if w is not None and (CORRIDOR_TAG in str(f.ref) or w in traced):
            out.append((f, w))
    return out


def _protected(pm, plates: _t.Sequence = ()) -> set[int]:
    """The vertices a rigid, airside or structure face carries, every pad's
    (a group's pad keeps its seat's level: lgfr4p1 F1, a profile written on
    a pad's shared vertex moved it up to 8.23 m) and every vertex on a group
    plate (RULINGS 2026-12-11a)."""
    from ..airport.ground_network import _rigid_faces
    rig = _rigid_faces(pm)
    roles = _structure_roles()
    out: set[int] = set()
    for f in pm.faces.values():
        if f.id in rig or is_airside(f) or f.role in roles or f.role == "building":
            out |= face_vertex_set(pm, f)
    if plates:
        polys = [p for p, _z in plates]
        ids = np.array(list(pm.vertices), dtype=int)
        pi, _ti = shapely.STRtree(polys).query(
            shapely.points(np.array([pm.vertices[v].xy for v in ids], float)),
            predicate="intersects")
        out |= {int(ids[k]) for k in pi}
    return out


def network_levels(pm, plan: CorridorPlan | None,
                   own: _t.Mapping[int, float] | None = None) -> tuple[dict[int, float], dict]:
    """STEP 2 (module docstring): ``({vertex: profile}, report)`` on the map
    ``pm`` -- every vertex of a network face at ``level_at`` of the face's
    own way; ``own`` the vertices' current constants (the base's), read to
    list ``pin_mismatch`` and ``moved_constants``."""
    if plan is None:
        return {}, {}
    net = plan.network
    acc: dict[int, list[float]] = collections.defaultdict(list)
    faces = _network_faces(pm, net)
    for f, w in faces:
        vs = sorted(face_vertex_set(pm, f))
        z = net.level_at(w, [pm.vertices[v].xy for v in vs])
        for v, zz in zip(vs, z, strict=True):
            if np.isfinite(zz):
                acc[v].append(float(zz))
    keep = _protected(pm, plan.plates)
    own = own or {}
    mismatch = [abs(np.mean(acc[v]) - own[v]) for v in acc if v in keep and v in own]
    out = {v: float(np.mean(zs)) for v, zs in acc.items() if v not in keep}
    split = max((max(zs) - min(zs) for zs in acc.values()), default=0.0)
    netf = {f.id for f, _w in faces}
    moved: dict[str, list[float]] = collections.defaultdict(list)
    for f in pm.faces.values():
        if f.id in netf:
            continue
        for v in face_vertex_set(pm, f) & out.keys():
            if v in own:
                moved[str(f.role)].append(abs(out[v] - own[v]))
    rep = {"faces": len(faces), "vertices": len(out),
           "corridor_faces": sum(1 for f, _w in faces if CORRIDOR_TAG in str(f.ref)),
           "pin_mismatch": {"n": sum(1 for d in mismatch if d > _MISMATCH_M),
                            "max_m": round(max(mismatch, default=0.0), 3)},
           "junction_split_max_m": round(split, 3),
           "moved_constants": {r: {"n": sum(1 for d in ds if d > 0.01),
                                   "max_m": round(max(ds), 2)}
                               for r, ds in sorted(moved.items()) if max(ds) > 0.01}}
    return out, rep


def base_with_network(base_solution: _t.Mapping[str, _t.Any], plan: CorridorPlan | None
                      ) -> tuple[dict, dict]:
    """STEP 3: ``(the base with the released ribbons at the profile, its
    report)`` -- the base itself where nothing is traced."""
    if plan is None:
        return dict(base_solution), {}
    pm, z = base_solution["pm"], base_solution["z"]
    lv, rep = network_levels(pm, plan, {v: float(z[v]) for v in pm.vertices if v < len(z)})
    if not lv:
        return dict(base_solution), rep
    zz = np.array(z, float)
    zz[list(lv)] = list(lv.values())
    return {**base_solution, "z": zz if isinstance(z, np.ndarray) else tuple(zz.tolist())}, rep

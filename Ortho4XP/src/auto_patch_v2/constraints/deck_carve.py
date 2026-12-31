"""THE DECK'S CUT, LEVELLED IN STAGE 2 (owner RULINGS 2026-11-19s (2)-(4);
owner 2026-11-19T23:07Z / 23:09Z: the cut is the deck's, "the cut needs to
grade smoothly away from the bridge back to the natural terrain").

Between the stages (``constraints/deck_floor_follow``) each generated
deck's TOP is known -- the no-bridge pavement over its ring, a Coons patch
-- and so is its cut, as a surface ``z(x, y)``:

* THE FLOOR along its one cut (``model/deck_carve.CarvePath``): under
  each deck's stretch, station by station, ``min(lidar road, underside -
  clearance)`` (:func:`_stretch_floor`) -- the underside the top less
  ``[deck_gen] thickness_m`` across what the cut carries there, the clearance
  the road's (``model/road_clearance.design_clearance_m``); straight through the gap
  to the next deck over the same road; past the outermost deck the ramp
  back along the path at the grade cap (road law, rail 1.25 %) with
  vertical curves until it first meets the surveyed ground
  (``geom/carve_profile.floor_profile``, ``dug``);
* ACROSS it the floor over the deck's full span less each abutment's
  embankment (never narrower than its roads), then the bank at
  the deck bank's slope (1V:1.5H, ``model/deck_bank``) to the ground
  (``Vertex.dem_z``): ``min(ground, floor + bank * beyond)``, the deepest
  of every path's;
* THE ABUTMENTS: never under the cone the airside pavement (a stage-2
  constant: the deck's end lines and every pavement edge beside the cut)
  throws down at the same slope -- the embankment from each end line to
  the floor, and no pavement edge undercut;
* THE ENDS LAND (owner RULINGS 2026-11-19s (8) (d): "The terrain on either
  end of each cut should be graded up to match the taxiway height"): past
  each end line, across the deck's whole width (its shoulders over the
  ground as well as its pavement), the ground stands at the end's level
  for ``[deck_gen] end_landing_m``, then falls at the bank's slope -- an
  embankment over the survey where the ground lies lower, so no deck end
  floats (KPHX 1.0.566: the ground 0.3 m past a shoulder 1 m under it);
  so does the ground past each end of a generated ROAD deck spanning the
  cut (``geom/road_span``), at the taxiway deck's end level there.

UNDER THE RING the rule is absolute (owner 2026-11-20T00:30Z): a vertex
on the floor stands at its deck's floor, any other on the embankment from
the nearer end line down to it.  Every groundside vertex in the cut takes
that level as a stage-2 CONSTANT
(``stage2_fixed``): on the cut's own cells, under the ring and its opened
approaches, and wherever the surface stands under the ground.  An airside
vertex is never touched (19s (1)).  Pure: no geometry library past numpy
and scipy's KD tree.  Nothing here names an airport.
"""
from __future__ import annotations

import math
import typing as _t

import numpy as np

from ..geom.carve_profile import (
    PathFrame,
    carried_road,
    dug,
    floor_profile,
    lateral,
    ramp_lengths,
    smoothed,
)
from ..model.deck_bank import deck_bank_slope
from ..model.deck_carve import BANK_REACH_M, CARVE_REF, floor_band

__all__ = ["carve_levels", "in_slab"]

#: a ground vertex the cut stands this far under is the cut's (m)
_UNDER_M = 0.01
#: the top is read over a stretch this often (m)
_STEP_M = 2.0
#: the airside cone is read off this many nearest pavement vertices
_KERB_K = 24
#: the ramp is designed at this share of its cap: the mesh between the
#: floor's edge vertices (noded every ``planar/deck_carve.NODE_M``) reads a
#: few tenths of a per cent steeper over a short run than the profile
_CAP_SHARE = 0.95
#: a road's own vertex this far past a path's floor band still takes the
#: floor (a junction's ribbon flaring off the road in the cut, m)
_ROAD_FLARE_M = 5.0
#: a floor-edge vertex stands this far off its line at most (the planar
#: build snaps a vertex to its identity lattice, ``law.tables.snap_margin_m``)
_SNAP_M = 0.5
#: the ground the cut minted, and the roles of the ground it owns: open
#: ground and the bore the structure pass cut under the deck
_MINTED = (CARVE_REF + ":", "deck_skirt:")
_CUT_GROUND = frozenset({"graded_strip", "retaining_wall", "tunnel_ramp", "tunnel_trench"})


def _path_stations(p) -> tuple[np.ndarray, np.ndarray]:
    s = np.array([t[0] for t in p.terrain], dtype=np.float64)
    r = smoothed([t[1] for t in p.terrain])
    return s, r


def _stretch_floor(p, frame: PathFrame, s, r, a: float, b: float, top, inside, slab: float,
                   probe: float) -> "tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None":
    """``(stations, floor, surveyed road, underside)`` the path asks of the
    stretch ``[a, b]``: at every station the deeper of the road the survey has
    (``geom/carve_profile.carried_road``) and the deck's underside less the road's
    clearance -- the lowest underside across everything the cut must carry there
    (``CarvePath.need``), under the ring (``inside``).  Station by station (RULINGS
    2026-11-19s (2): "the lidar depth or the minimum needed for clearance, whichever
    is greater"): one level at the lowest of either stood 2 m under a road that
    comes down a 3 % slope through its bridge."""
    lo, hi = p.need or (-float(p.half_m), float(p.half_m))
    at = np.array([a, *s[(s > a) & (s < b)], b])
    under = np.full(len(at), math.nan)
    for k, q in enumerate(at):
        (x, y), (ux, uy) = frame.at(q)
        pts = [(x - uy * n, y + ux * n)
               for n in np.linspace(lo, hi, max(2, int((hi - lo) / _STEP_M) + 1))]
        under[k] = min((top.z(*xy) for xy in pts if inside(*xy)), default=math.nan)
    on = ~np.isnan(under)
    if not on.any():
        return None
    under = np.interp(at, at[on], under[on]) - slab
    road = carried_road(s, r, a, b, probe, at)
    return at, np.minimum(under - p.clearance_m, road), road, under


def _deck_floors(decks, tops, law, below) -> tuple[dict, dict, dict]:
    """``({deck id: its lowest floor}, {(path id, s0): the floor's stations}, {(path id,
    s0): stretch report})``."""
    from shapely.geometry import Point
    from shapely.prepared import prep

    from ..geom.walled_trench import deck_polygon
    slab = float(law.tables.structures.deck_gen.thickness_m)
    probe = float(law.tables.structures.deck_gen.level_probe_m)
    rings = {d.object_id: prep(deck_polygon(d)) for d in decks}
    floors: dict[str, float] = {}
    rules, srep = {}, {}
    for d in decks:
        for p in getattr(getattr(d, "carve", None), "paths", ()) or ():
            if len(p.terrain) < 2:
                continue
            frame = PathFrame(p.coords)
            s, r = _path_stations(p)
            for a, b, oid in p.stretches:
                if tops.get(oid) is None or oid not in rings:
                    continue
                got = _stretch_floor(p, frame, s, r, a, b, tops[oid],
                                     lambda x, y, ring=rings[oid]: ring.contains(Point(x, y)),
                                     slab, probe)
                if got is None:
                    continue
                at, rule, road, under = got
                floor, clear = float(rule.min()), float((under - rule).min())
                if oid in below.drawn:
                    floor = float(below([frame.at(q)[0] for q in np.linspace(a, b, 9)]).min())
                elif oid in below.feet:
                    floor = below.feet[oid]
                else:
                    rules[(id(p), a)] = list(zip(at.tolist(), at.tolist(), rule.tolist(),
                                                 strict=True))
                if (id(p), a) not in rules:
                    clear = float(under.min()) - floor
                floors[oid] = min(floors.get(oid, math.inf), floor)
                srep[(id(p), a)] = {"deck": oid, "s": [round(a, 1), round(b, 1)],
                                    "lidar_floor": round(float(road.min()), 3),
                                    "underside": round(float(under.min()), 3),
                                    "need": p.clearance_m, "clearance": round(clear, 3)}
    return _one_cut(decks, floors), rules, srep


def _one_cut(decks, floors: dict[str, float]) -> dict[str, float]:
    """Decks on supports one cut joins (owner 2026-11-20T00:33Z: two parallel bridges
    "closer than would allow a full ramp up to grade, then back down again
    ... get cut like a single bridge, full depth between them, only two
    ramps on the outside"; ``geom/carve_profile.merged``) take the deepest
    floor of the cut, so its floor is one level from deck to deck.  (Under
    decks of ours the floor runs from the one's to the other's:
    ``floor_profile``.)"""
    from ..geom.carve_profile import merged
    from ..geom.union_find import find_root
    ids = sorted(floors)
    at = {oid: k for k, oid in enumerate(ids)}
    parent = list(range(len(ids)))
    own = {d.object_id for d in decks if d.stated}
    for d in decks:
        for p in getattr(getattr(d, "carve", None), "paths", ()) or ():
            st = sorted((a, b, oid) for a, b, oid in p.stretches if oid in at)
            if len(st) < 2 or len(p.terrain) < 2:
                continue
            s, r = _path_stations(p)
            for (_a0, a1, oa), (b0, _b1, ob) in zip(st, st[1:], strict=False):
                if not (oa in own and ob in own) or abs(floors[oa] - floors[ob]) \
                        <= p.cap * _CAP_SHARE * (b0 - a1):
                    continue            # each at its supports, straight from one to the other
                m = (s > a1) & (s < b0)
                peak = float(np.max(r[m])) if m.any() else -math.inf
                if b0 <= a1 or merged(b0 - a1, floors[oa], floors[ob], peak,
                                      p.cap * _CAP_SHARE):
                    parent[find_root(parent, at[ob])] = find_root(parent, at[oa])
    low: dict[int, float] = {}
    for oid in ids:
        r_ = find_root(parent, at[oid])
        low[r_] = min(low.get(r_, math.inf), floors[oid])
    return {oid: low[find_root(parent, at[oid])] for oid in ids}


def _middle(top) -> float:
    """A deck's top: the mean of its two ends, each at its middle."""
    return 0.5 * (top.z_st(0.0, 0.5) + top.z_st(1.0, 0.5))


def _hyp(u) -> float:
    from ..geom.exact import hypot
    return hypot(float(u[0]), float(u[1]))


def _floor_band(p, top, floor, law) -> tuple[float, float]:
    """``model/deck_carve.floor_band`` with the depth from the end lines'
    top (the Coons patch at each end's middle) to the floor."""
    if top is None or floor is None:
        return floor_band(p, None, law)
    return floor_band(p, _middle(top) - floor, law)


def _profiles(decks, tops, law, below) -> tuple[list, dict, dict]:
    """Per path of every deck's cut: ``(path, frame, s, floor z)``, and the
    per-deck report, and the decks' floors.  Under a bridge he draws the ground of
    the road runs at its height, station by station (``below``: :class:`_Below`)."""
    floors, rules, srep = _deck_floors(decks, tops, law, below)
    out, rep = [], {}
    for d in decks:
        dc = getattr(d, "carve", None)
        if dc is None:
            continue
        drep = rep.setdefault(d.object_id, {"evidence": list(dc.evidence),
                                            "direction": dc.direction,
                                            "floor": (round(floors[d.object_id], 3)
                                                      if d.object_id in floors else None),
                                            "paths": []})
        for p in dc.paths:
            if len(p.terrain) < 2 or not any(oid in floors for _a, _b, oid in p.stretches):
                continue
            frame = PathFrame(p.coords)
            s, r = _path_stations(p)
            st, eased = [], []
            for a, b, oid in p.stretches:
                if (id(p), a) in rules:
                    st += rules[(id(p), a)]
                    eased.append((a, b))
                elif oid in below.drawn:
                    at = [a, *s[(s > a) & (s < b)].tolist(), b]
                    st += zip(at, at, below([frame.at(q)[0] for q in at]).tolist(), strict=True)
                elif oid in floors:
                    st.append((a, b, floors[oid]))
            z = floor_profile(s, r, st, p.cap * _CAP_SHARE, p.rate, eased=eased)
            band = _floor_band(p, tops.get(d.object_id), floors.get(d.object_id), law)
            ra, rb = ramp_lengths(s, z, r, st)
            g = np.abs(np.diff(z)) / np.maximum(np.diff(s), 1e-9)
            stretches = []
            for a, _b, oid in p.stretches:
                q = srep.get((id(p), a))
                if q is not None and oid in floors:
                    stretches.append({**q, "floor": round(floors[oid], 3)})
            drep["paths"].append({"way": p.way, "kind": p.kind, "cap": p.cap,
                                  "floor_band_m": [round(band[0], 2), round(band[1], 2)],
                                  "need_m": p.clearance_m,
                                  "stretches": stretches,
                                  "ramp_m": [None if math.isinf(ra) else round(ra, 1),
                                             None if math.isinf(rb) else round(rb, 1)],
                                  "max_grade": round(float(g.max()) if len(g) else 0.0, 4)})
            # (and as far as its own cells run, which the planar floor ended)
            on = s[dug(s, z, r, st)]
            out.append((p, frame, s, z, band,
                        (min((on[0], *p.run[:1])), max((on[-1], *p.run[1:])))))
    return out, rep, floors


def _kerb(pm, air, values) -> "tuple[_t.Any, np.ndarray] | None":
    """``(KD tree, z)`` of the airside vertices with a stage-2 level."""
    from scipy.spatial import cKDTree
    pts, zs = [], []
    for v in air:
        z = values.get(v)
        if z is not None:
            pts.append(pm.vertices[v].xy)
            zs.append(float(z))
    if not pts:
        return None
    return cKDTree(np.asarray(pts, dtype=np.float64)), np.asarray(zs, dtype=np.float64)


def _tunnel_regions(pm, gen: _t.AbstractSet[str]):
    """``(generated, pack)``: the corridors of the tunnels the structure
    pass cut under a GENERATED deck (the deck's cut takes them over: one
    cut, the deck's) and under a pack deck (its floor stays the object's),
    each a prepared region or ``None``."""
    from shapely.geometry import LineString, Polygon
    from shapely.ops import unary_union
    from shapely.prepared import prep
    parts: dict[bool, list] = {True: [], False: []}
    for tn in getattr(pm, "structures", ()) or ():
        oid = str(getattr(tn, "deck_bridge", "") or "")
        if not oid or len(getattr(tn, "axis", ()) or ()) < 2:
            continue
        reg = LineString(tn.axis).buffer(float(tn.half_width_m) + _SNAP_M, cap_style="flat")
        if len(tn.wall_path) >= 3:
            reg = reg.union(Polygon(tn.wall_path).buffer(0.0).buffer(_SNAP_M))
        parts[oid in gen].append(reg)
    return tuple(prep(unary_union(parts[k])) if parts[k] else None for k in (True, False))


def _behind_walls(pm, decks, banks) -> dict[int, tuple]:
    """Of ``banks`` -- per vertex on a cut's bank ``(vertex, path, frame, its
    station, the edge of the floor)`` -- those a WALL stands before: the
    author's or a model's (``constraints/wall_zone.retaining_lines``) between the
    floor and the vertex.  Under a deck with structure below, the ground stands
    at each side's own level up to its walls (owner 2026-12-23T20:53Z: "if the
    bridge has a wall or structure below it, we have to see and grade to that");
    a deck alone keeps its bank.  Per vertex the point whose ground is its own, behind
    the wall, and the height the ground there may have: at his wall that wall's top."""
    from shapely import STRtree
    from shapely.geometry import LineString, Point

    from ..geom.exact import dist as _dist
    from ..model.planar import stood
    from .wall_zone import retaining_lines
    stated = {d.object_id for d in decks if d.stated}
    his = getattr(pm, "authored_ground", None)
    drawn = list(his.of("wall")) if his is not None else []
    walls = [w.line for w in drawn] + [
        w.poly for w in retaining_lines((getattr(pm, "road_terrace", None) or {}).get("wall", {}))]
    if not stated or not walls:
        return {}
    tree, out = STRtree(walls), {}
    for v, p, frame, s, edge in banks:
        if any(oid in stated for _a, _b, oid in p.stretches):
            (x, y), (ux, uy) = frame.at(s)
            a, b = (x - uy * edge, y + ux * edge), pm.vertices[v].xy
            on = 1.0 + _SNAP_M / max(_dist(a, b), _SNAP_M)      # one on the wall too
            seg = LineString([a, (a[0] + on * (b[0] - a[0]), a[1] + on * (b[1] - a[1]))])
            met = tree.query(seg, predicate="intersects").tolist()
            on_it = [k for k in met if walls[k].distance(Point(b)) < _SNAP_M]
            tops = [stood(pm, float(np.interp(w.line.project(Point(b)), [
                w.line.project(Point(q)) for q in w.pts], w.z)), w.structure)
                for w in (drawn[k] for k in on_it if k < len(drawn)) if w.z]
            if met:
                out[v] = (seg.coords[1] if on_it else b), min(tops, default=math.inf)
    return out


def _over_lower_ground(pm, law) -> _t.Callable:
    """``crosses(a, b, z)``: does the way from ``a`` to ``b`` cross ground of the pack or a
    pad of ours that lies under ``z``?  An embankment from the pavement at ``b`` runs down
    to that ground, never on over it to ``a`` (MEASURED KPHX 33.434720,-112.004270: a mound
    3 m high in front of a wall, thrown over the wall by the taxiway behind it)."""
    import shapely

    from ..model.planar import stood
    g = getattr(pm, "authored_ground", None)
    ground = [s for s in (g.ground() if g is not None else ()) if s.z]
    level = np.array([max(s.z) + stood(pm, 0.0, s.structure) for s in ground])
    tree = shapely.STRtree([s.polygon for s in ground])
    step = float(law.tables.structures.tunnel.object.shell_rim_ground_m)

    def crosses(a, b, z: float) -> bool:
        way = shapely.LineString([a, b])
        return any(level[k] < z - step and ground[k].polygon.intersection(way).length > _SNAP_M
                   for k in tree.query(way, predicate="intersects").tolist())
    return crosses


def _road_ends(decks, tops, roads, law) -> list[tuple]:
    """``(end, outward, half width, level)`` of every generated road deck
    that spans a deck's cut (``geom/road_span``): its ends land at the
    taxiway deck's end level there (module doc); riders are the deck's."""
    from shapely.geometry import LineString

    from ..geom.road_span import DeckSpan, span_to_cut
    riding = {str(r) for d in decks for r in getattr(d, "riders", ()) or ()}
    spans = [DeckSpan(d.object_id, tuple(d.ring), [tuple(p.coords) for p in d.carve.paths],
                      (tops[d.object_id].o, tops[d.object_id].u, tops[d.object_id].w))
             for d in decks if getattr(d, "carve", None) is not None
             and tops.get(d.object_id) is not None]
    margin = float(law.tables.structures.deck_gen.edge_margin_m)
    out = []
    for b in roads:
        axis = LineString(b.get("axis_xy") or ())
        if str(b.get("id")) in riding or axis.length <= 1.0:
            continue
        got = span_to_cut(axis, spans)
        if got is None:
            continue
        ext, oid = got
        top = tops[oid]
        c = list(ext.coords)
        for p, q in ((c[0], c[1]), (c[-1], c[-2])):
            n = _hyp((p[0] - q[0], p[1] - q[1])) or 1.0
            sp, tp = top.st(*p)
            level = top.z_st(0.0 if sp < 0.5 else 1.0, min(1.0, max(0.0, tp)))
            out.append((p, ((p[0] - q[0]) / n, (p[1] - q[1]) / n),
                        float(b.get("half_m") or 0.0) + margin, level))
    return out


def _road_landing(ends, xy, bank: float, landing: float) -> float:
    """The level the road decks' end landings ask of ``xy``: past an end,
    the end's level for ``landing`` and within the deck's half width, then
    falling at ``bank`` per metre past either; ``-inf`` off every end."""
    best = -math.inf
    for p, d, half, level in ends:
        dx, dy = xy[0] - p[0], xy[1] - p[1]
        past = dx * d[0] + dy * d[1]
        if past < 0.0:
            continue
        side = abs(dx * d[1] - dy * d[0])
        best = max(best, level - bank * (max(0.0, past - landing) + max(0.0, side - half)))
    return best


def _landing(rings, xy, bank: float, landing: float) -> float:
    """The highest level the END LANDINGS (module doc) ask of ``xy``: per
    deck, past an end line, the end's level less ``bank`` per metre past
    ``landing`` and per metre beside the deck's width (its corners fall
    away as a cone).  Within the deck's width the landing is the deck's
    (KORD ``o4gen_bba4397d``: its neighbour's bank stood 4.8 m under its
    end); its corner cone never stands in a cut -- between the end lines of
    a deck within a deck's width of it (KRDU, a landing in the neighbour's
    trench)."""
    st = [top.st(*xy) for _r, top, _fl in rings]
    in_cut = any(0.0 <= sp <= 1.0 and -1.0 <= tp <= 2.0 for sp, tp in st)
    best = -math.inf
    for (_r, top, _fl), (sp, tp) in zip(rings, st, strict=True):
        if 0.0 <= sp <= 1.0 or (in_cut and not 0.0 <= tp <= 1.0):
            continue
        past = (-sp if sp < 0.0 else sp - 1.0) * _hyp(top.u)
        side = max(-tp, tp - 1.0, 0.0) * _hyp(top.w)
        z = top.z_st(0.0 if sp < 0.0 else 1.0, min(1.0, max(0.0, tp)))
        best = max(best, z - bank * (max(0.0, past - landing) + side))
    return best


def _flat_landing(rings, xy, landing: float, side: float = _SNAP_M) -> "float | None":
    """THE END LANDS FLUSH (lane lcross20, RULINGS 2026-11-19s (8) (d)): the
    end's level where ``xy`` stands past a deck's end line within its width
    and within ``landing`` of it -- the ground the deck end rests on, a
    stage-2 CONSTANT at that level whether the survey there is lower or
    higher (MEASURED KRDU 1.0.567 ``o4gen_2011dcf6``: a groundside vertex
    1 m past end A, under neither the cut nor the landing's raise, was left
    free and the abutment's bank rows pulled it 5.9 m down, a 1.9 m step at
    the deck end); ``None`` elsewhere (between the end lines of any deck it
    is the ring's or the cut's)."""
    best = None
    for _r, top, _fl in rings:
        sp, tp = top.st(*xy)
        if 0.0 <= sp <= 1.0 and 0.0 <= tp <= 1.0:
            return None
        # the corner's vertices stand within ``side`` of the deck's side (the
        # ring's edge margin: the corner cone starts past it, KPHX
        # ``o4gen_566de1cd``: a cone vertex 1 m beside the corner, 0.5 m down)
        snap = side / max(_hyp(top.w), 1e-9)
        if not -snap <= tp <= 1.0 + snap:
            continue
        # beside the deck within ``side`` of its end line the corner lands
        # too (KRDU taxiway d's deck: its side's bank vertex 0.8 m inside the
        # end, 1 m beside, held the corner 0.12 m under the deck end)
        back = side / max(_hyp(top.u), 1e-9)
        if 0.0 <= sp <= 1.0 and not (min(sp, 1.0 - sp) <= back
                                     and not 0.0 <= tp <= 1.0):
            continue
        past = max(0.0, -sp if sp < 0.5 else sp - 1.0) * _hyp(top.u)
        if past <= landing + _SNAP_M:
            z = top.z_st(0.0 if sp < 0.5 else 1.0, min(1.0, max(0.0, tp)))
            best = z if best is None else max(best, z)
    return best


def _road_flat(ends, xy, landing: float, side: float = _SNAP_M) -> "float | None":
    """:func:`_flat_landing` past a generated ROAD deck's end (its width),
    its end line's own vertices (within the snap inside it) among them --
    nothing else holds a road deck's abutment crest (KPHX ``o4road_3c7e114a``:
    the vertex 0.1 m inside its end stood on the trench bank, 4.8 m down)."""
    best = None
    for p, d, half, level in ends:
        dx, dy = xy[0] - p[0], xy[1] - p[1]
        past = dx * d[0] + dy * d[1]
        if -_SNAP_M <= past <= landing + _SNAP_M and abs(dx * d[1] - dy * d[0]) <= half + side:
            best = level if best is None else max(best, level)
    return best


def _his_ground(pm) -> list:
    """The shapes of the pack's own ground (never our pads)."""
    g = getattr(pm, "authored_ground", None)
    return [s for s in (g.ground() if g is not None else ()) if s.z and s.n not in g.added]


def in_slab(pm, decks, tops, law) -> _t.Callable:
    """``mask(xy, z)``: the heights ``z`` within a storey under the top of a bridge of
    his that ``xy`` lies under or beside (as far as its banks go, and a shape of his
    that high goes which a road under it runs through).  Ground of his there is what the
    bridge itself stands on or its slab, never the ground of the road below (MEASURED KDFW
    32.87853,-97.01565: a floor 0.3 m under the top over half the opening two
    roads run through; one stood 6 m up on it at every other metre)."""
    import shapely

    from ..geom.walled_trench import deck_polygon
    from ..law.tables import storey_m
    from ..model.deck_bank import bank_past_m
    from ..model.planar import stood
    at, his = [], _his_ground(pm)
    for d in decks:
        if not d.stated or tops.get(d.object_id) is None:
            continue
        q, top = deck_polygon(d), _middle(tops[d.object_id]) - storey_m(law)
        ways = shapely.intersection(shapely.union_all([
            shapely.LineString(p.coords) for p in getattr(d.carve, "paths", ()) or ()]), q)
        at.append((shapely.union_all([q.buffer(bank_past_m(law))] + [
            s.polygon for s in his if s.polygon.intersects(ways)
            and min(s.z) + stood(pm, 0.0, s.structure) > top]), top))

    def mask(xy, z) -> np.ndarray:
        xy, z = np.asarray(xy, dtype=np.float64).reshape(-1, 2), np.asarray(z, dtype=np.float64)
        out = np.zeros(len(xy), dtype=bool)
        for q, top in at:
            out |= (z > top) & shapely.intersects_xy(q, *xy.T)
        return out
    return mask


class _Below:
    """THE GROUND UNDER A BRIDGE ON SUPPORTS: what he draws there, and off it down
    from its edges at a road's grade; where he draws none, the level its walls and
    piers end at (``DeckBridge.foot_level``; where he does, the deepest: footings,
    in his ground).
    ``below(xy)``: over the whole underside, and between two bridges too close for
    a road to come down and climb again (:func:`~..geom.carve_profile.merged`);
    beside it down at a road's grade; -inf: none.  ``drawn``: the bridges he
    draws ground under.
    MEASURED KPHX: piers ending at 339.38 over ground surveyed 1.2-1.8 m under them,
    where the main roads and the train pass between their rows.  KDFW: footings 2-6 m
    under his ground, the roads down on them at every gap between two of his floors."""

    def __init__(self, pm, decks, tops, law) -> None:
        import shapely

        from ..geom.carve_profile import merged
        from ..geom.walled_trench import deck_polygon
        self.pm, self.cap = pm, float(law.tables.structures.tunnel.ramp_max_grade)
        self.slab, self.his = in_slab(pm, decks, tops, law), _his_ground(pm)
        self.tree = shapely.STRtree([s.polygon for s in self.his])
        under = {d.object_id: deck_polygon(d) for d in decks
                 if d.stated and tops.get(d.object_id) is not None}
        his = {k: self._drawn(q) for k, q in under.items()}
        self.drawn = frozenset(k for k, got in his.items() if got)
        paths = {id(p): (p, *_path_stations(p)) for d in decks for p in getattr(
            getattr(d, "carve", None), "paths", ()) or () if len(p.terrain) >= 2}.values()
        road: dict[str, float] = {}     # the lowest road the survey has under each
        for p, s, r in paths:
            for a, b, k in p.stretches:
                if k in under and k not in self.drawn:
                    road[k] = min(road.get(k, math.inf), float(np.median(
                        np.interp(np.linspace(a, b, 9), s, r))))
        self.feet = feet = {d.object_id: d.foot_level(
            _middle(tops[d.object_id]), road.get(d.object_id, -math.inf))
            for d in decks if d.object_id in under}
        self.at = [(q, feet[k], his[k]) for k, q in under.items()]
        for p, s, r in paths:
            st = sorted(q for q in p.stretches if q[2] in under)
            for (_a, a1, oa), (b0, _b, ob) in zip(st, st[1:], strict=False):
                low = r[(s > a1) & (s < b0)].min(initial=math.inf)
                if merged(b0 - a1, -feet[oa], -feet[ob], -low, self.cap):
                    q = shapely.union(under[oa], under[ob]).convex_hull
                    self.at.append((q, min(feet[oa], feet[ob]), self._drawn(q)))

    def _drawn(self, q) -> list[tuple]:
        """``(what of it lies in q, the shape)`` per shape of his there."""
        import shapely

        from ..geom.parts import areal_part
        out = []
        for i in self.tree.query(q, predicate="intersects").tolist():
            part = areal_part(self.his[i].polygon.intersection(q))
            xy = shapely.get_coordinates(part)
            if len(xy) and not self.slab(xy, self._z(self.his[i], xy)).any():
                out.append((part, self.his[i]))
        return out

    def _z(self, s, xy) -> np.ndarray:
        from ..model.planar import stood
        return s.at(xy) + stood(self.pm, 0.0, s.structure)

    def under(self, xy) -> np.ndarray:
        """The same for what lies under a bridge alone, nan beside it."""
        import shapely
        xy = np.asarray(xy, dtype=np.float64).reshape(-1, 2)
        on = np.zeros(len(xy), dtype=bool)
        for q, _feet, _his in self.at:
            on |= shapely.intersects_xy(q, *xy.T)
        out = np.full(len(xy), math.nan)
        out[on] = self(xy[on])
        return out

    def __call__(self, xy) -> np.ndarray:
        import shapely
        pts = shapely.points(np.asarray(xy, dtype=np.float64).reshape(-1, 2))
        out = np.full(len(pts), -math.inf)
        for q, feet, his in self.at:
            line = shapely.shortest_line(q, pts)
            on, z = shapely.get_point(line, 0), np.full(len(pts), feet)
            own = np.full(len(pts), -math.inf)
            for part, s in his:
                d = shapely.distance(part, on)
                h = self._z(s, shapely.get_coordinates(shapely.get_point(
                    shapely.shortest_line(part, on), 0)))
                z = np.maximum(z, h - self.cap * d)
                own = np.where(d > 0.0, own, np.maximum(own, h))
            out = np.maximum(out, np.where(own > -math.inf, own, z)
                             - self.cap * shapely.length(line))
        return out


def _covered(pm, ground, ways: np.ndarray, z: np.ndarray, law) -> np.ndarray:
    """Which of ``ways`` (two ends each) run under a deck of his: one more than a storey
    over the ground ``z`` at their higher end."""
    import shapely

    from ..law.tables import storey_m
    from ..model.planar import stood
    decks = ground.limits()
    i, j = shapely.STRtree([s.polygon for s in decks]).query(
        shapely.linestrings(ways), predicate="intersects")
    over = np.array([stood(pm, min(decks[k].z), decks[k].structure) for k in j]) - z[i]
    return np.isin(np.arange(len(ways)), i[over > storey_m(law)])


def _stated(pm, below: _Below, pts) -> np.ndarray:
    """The level of the pack's ground, else of the pad of ours, that lies at each of
    ``pts`` (nan: none, or the slab of a bridge)."""
    import dataclasses

    from ..model.planar import stood
    plan = dataclasses.replace(pm.authored_ground, added=frozenset())
    z = np.array([math.nan if h is None else stood(pm, *h) for h in plan.standing(pts)])
    return np.where(below.slab(pts, z), math.nan, z)


def _road_ground(pm, xy: np.ndarray, u: np.ndarray, t: np.ndarray, survey: np.ndarray,
                 reach: float, below: _Below, law) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """THE GROUND OF THE ROAD at each of ``xy`` (owner 2026-12-23: a road has no
    step): the pack's, else the pad of ours that lies there, else under a bridge on
    supports what lies ``below`` it.  Where none does but both do within ``reach``
    along the road (``u``), its level carried through from the two, never over the
    cut's own ``t``; where one does, down from there at a ramp's grade; over either
    the ``survey``, as far as a road at that grade reaches it (MEASURED KDFW
    32.88657,-97.03951: 4.1 m under his floor's edge, 1 m past it);
    else the ``survey``.  But where the road runs from the one to the other under a deck of
    his (:func:`_covered`) it is straight: the survey under a bridge has its abutments'
    fill (MEASURED KPHX 33.436070,-111.991640: a road 2.7 m over the foot of the
    abutment beside it, 1.5 m under the bridge).  MEASURED KPHX, two taxiway bridges: the
    ground 339.35 on either side and 337.5 surveyed, a step of 1.8 m across every road at
    their edges.
    None is the slab of a bridge (:func:`in_slab`).  With it the level carried
    through alone (nan: none), and whether it is or comes from
    the ground under a bridge."""
    ground = getattr(pm, "authored_ground", None)
    carried, run = np.full(len(xy), math.nan), ~np.isnan(below.under(xy))
    if ground is None or not len(xy):
        return survey, carried, run

    def level(pts) -> np.ndarray:
        z = _stated(pm, below, pts)
        return np.where(np.isnan(z), below.under(pts), z)

    z = level(xy)
    off = np.flatnonzero(np.isnan(z))
    if len(off):
        k = np.arange(1.0, max(1.0, reach) + 1.0)
        ends = []
        for side in (-1.0, 1.0):
            along = level((xy[off, None] + side * k[None, :, None] * u[off, None]).reshape(
                -1, 2)).reshape(len(off), -1)
            met = ~np.isnan(along)
            first = np.argmax(met, axis=1)
            ends.append((np.where(met.any(axis=1), k[first], math.nan),
                         along[np.arange(len(off)), first]))
        (da, za), (db, zb) = ends
        with np.errstate(invalid="ignore"):
            low = np.where(da + db <= reach, (za * db + zb * da) / (da + db), np.fmax(
                za - below.cap * da, zb - below.cap * db))
            high = np.fmin(survey[off], np.fmin(za + below.cap * da, zb + below.cap * db))
        far = np.flatnonzero(da + db <= reach)
        way = np.stack([xy[off] - da[:, None] * u[off], xy[off] + db[:, None] * u[off]], axis=1)
        hid = far[_covered(pm, ground, way[far], np.maximum(za, zb)[far], law)]
        high[hid] = low[hid]
        for side, (d, _z) in zip((-1.0, 1.0), ends, strict=True):
            run[off] |= (da + db <= reach) & ~np.isnan(below.under(
                xy[off] + (side * d)[:, None] * u[off]))
        carried[off] = np.minimum(np.maximum(low, high), t[off])
        z[off] = np.where(np.isnan(low), survey[off], np.fmax(np.minimum(low, t[off]), high))
    return z, carried, run


def _between_spans(pm, decks, tops, law, xy) -> np.ndarray:
    """The level no ground stands over between two spans of one bridge its author
    drew (inf: none there): just under its deck, which runs on over that ground
    (``planar/deck_span_cut``), and beside it up at a bank's slope.  MEASURED KDFW,
    two taxiways between their bridges: the survey 1.3 m over his concrete."""
    from shapely import distance, points
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    from ..geom.walled_trench import deck_polygon
    from ..model.deck_bank import deck_bank_slope
    out, at = np.full(len(xy), math.inf), points(xy)
    for k, whole in enumerate(getattr(getattr(pm, "authored_ground", None), "decks", ())):
        spans = [d for d in decks if d.datum and d.object_id in tops
                 and int(d.object_id.split(".")[1]) == k]
        if len(spans) < 2:
            continue
        rings = [deck_polygon(d) for d in spans]
        far = distance(Polygon(whole.ring).difference(unary_union(rings).buffer(_SNAP_M)), at)
        tp = [tops[d.object_id] for d in spans]
        near = np.argsort([distance(q, at) for q in rings], axis=0, kind="stable")[0]
        ends = np.array([[t.z_st(min(1.0, max(0.0, st[0])), min(1.0, max(0.0, st[1])))
                          for st in (t.st(*q) for q in xy)] for t in tp])
        out = np.minimum(out, ends[near, np.arange(len(xy))] + deck_bank_slope(law) * far
                         - float(law.tables.structures.walled_plate.under_clearance_m))
    return out


def carve_levels(pm, decks, tops: _t.Mapping[str, _t.Any], air: _t.AbstractSet[int],
                 values: _t.Mapping[int, float], fixed: _t.Mapping[int, float], law,
                 roads: _t.Sequence[_t.Mapping] = (),
                 stands: _t.AbstractSet[int] = frozenset(), dem=None
                 ) -> tuple[dict[int, float], dict]:
    """``({vertex: level}, report)``: the cut's stage-2 constants (module
    doc).  ``tops``: each generated deck's top (``geom/coons_patch``);
    ``air``: the airside vertices; ``values``: their stage-2 levels (and
    the join's); ``fixed``: the vertices already fixed (never re-levelled);
    ``stands``: the vertices a higher level stands at (``law.tables.
    standing_levels``), where the cut ends (MEASURED KPHX: the author's ramp from the
    road up to the apron, 2.5 m down on the floor of the taxiway bridge beside
    it); ``dem``: the survey (none: each vertex's own ground), which the cut reads
    where no ground of the pack's or ours lies (:func:`_road_ground`), never under
    the ground of a bridge on supports (:class:`_Below`).  Beside the ground
    a pack ships a ramp that has met the ground of its way is over, and the way
    joins his ground by its grade
    (MEASURED KPHX taxiway R: its floor, run on 60 m, raised the roads there
    2.8 m over the ground they join).  Nor does a bank run on behind a wall
    (:func:`_behind_walls`)."""
    from shapely.geometry import LineString, Point
    from shapely.ops import substring, unary_union
    from shapely.prepared import prep

    from ..geom.walled_trench import deck_polygon
    from ..model.deck_bank import bank_past_m
    below = _Below(pm, decks, tops, law)
    profs, rep, floors = _profiles(decks, tops, law, below)
    if not profs:
        return {}, rep
    bank = deck_bank_slope(law)
    from shapely.geometry import Polygon
    own = prep(unary_union([unary_union([deck_polygon(d)] + [
        Polygon(q).buffer(0.0) for q in d.approach if len(q) >= 3]).buffer(
            bank_past_m(law), join_style="mitre")
        for d in decks if getattr(d, "carve", None) is not None]))
    # a vertex farther off every path than its floor and the deepest bank
    # can reach is never the cut's
    reach = max(max(-b[0], b[1]) for _p, _f, _s, _z, b, _c in profs) + BANK_REACH_M
    vids = [v for v in pm.vertices if v not in air and v not in fixed and v not in stands]
    shipped = getattr(pm, "authored_ground", None) is not None
    # a ROAD's own vertex near a path's floor takes the floor, never the
    # bank (lane lcross21, KJFK ``o4gen_e74205d8``: the ribbon of ``-41758``
    # flaring off ``-6514`` 1.5 m past the floor band stood 1.2 m over it,
    # 12 % over 10 m along the ramp)
    from ..airport.bridge_span import APPROACH, place
    from ..law.tables import family
    road_roles = set(family(law, "road_cross_section").roles)
    road_v = np.array([any(getattr(pm.faces[f], "role", "") in road_roles
                           for f in pm.vertices[v].incident_faces)
                       for v in vids], dtype=bool)
    # -- but the road onto a mapped bridge over the cut, which keeps its own level up to
    # the bridge's end (owner 2026-11-13T22:48Z: the bridge is not graded, the cut stays):
    # the bank beside it comes up to it
    held = np.zeros(len(vids), dtype=bool)
    for _w, ln, wide in {q for p_, *_r in profs for q in p_.over}:
        ln = LineString(ln)
        ln = substring(ln, _SNAP_M, max(_SNAP_M, ln.length - _SNAP_M))
        for i in np.flatnonzero(road_v & ~held):
            held[i] = place(ln, wide, Point(pm.vertices[vids[i]].xy), 0.0) == APPROACH
    flare = _ROAD_FLARE_M
    xs = np.array([pm.vertices[v].xy[0] for v in vids], dtype=np.float64)
    ys = np.array([pm.vertices[v].xy[1] for v in vids], dtype=np.float64)
    # THE FLOOR FIRST: a vertex on a road's floor takes that road's floor
    # (the lowest of the floors it stands on), never another road's bank
    # -- each road keeps its own ramp; off every floor, the deepest bank
    on_floor = np.full(len(vids), np.inf)
    strict = np.zeros(len(vids), dtype=bool)
    t = np.full(len(vids), np.inf)
    in_cut, drawn = np.zeros((2, len(vids)), dtype=bool)
    along = np.zeros((len(vids), 2))
    floor_at = np.full(len(vids), np.inf)       # the floor of the path each is nearest under
    bank_of: dict[int, tuple] = {}
    for p_, frame, s, z, (lo, hi), (s0, s1) in profs:
        # every point of the path, both ends (a path may run either way:
        # KPHX 1.0.565 ``-4247`` ran west, and the bounds of its segment
        # starts / ends dropped its two ends -- the ramp's vertices there
        # were never levelled, 10.7 %)
        ends = np.vstack([frame.a, frame.a + frame.d])
        x0, y0 = np.min(ends, axis=0) - reach
        x1, y1 = np.max(ends, axis=0) + reach
        m = (xs >= x0) & (xs <= x1) & (ys >= y0) & (ys <= y1)
        if not m.any():
            continue
        # (past its end the path is over: MEASURED KPHX, the floor 131 m wide laid as
        # far round the end of the way, 2-4 m into the ground beside the roads there)
        sv, nv, past = frame.beyond(xs[m], ys[m])
        fz = np.interp(sv, s, z)
        # (past its run the cut is the road's own width: beside it there the ground comes
        # up at the bank's slope, from the run's end and from the road)
        over = np.maximum(np.maximum(s0 - sv, sv - s1), 0.0)
        a, b = floor_band(p_, None, law)
        aside = np.minimum(over, np.maximum(np.maximum(a - nv, nv - b) - _SNAP_M, 0.0))
        lo_, hi_ = lo - _SNAP_M, hi + _SNAP_M
        band = (nv >= lo_) & (nv <= hi_) & (past <= _SNAP_M) & (road_v[m] | (aside <= _SNAP_M))
        strict[m] |= band
        on = band | (road_v[m] & ~held[m] & (nv >= lo_ - flare) & (nv <= hi_ + flare)
                     & (past <= flare))
        on_floor[m] = np.where(on, np.minimum(on_floor[m], fz), on_floor[m])
        side = lateral(fz, nv, lo_, hi_, bank) + bank * (past + np.where(on, 0.0, aside))
        # (past a bridge he draws the ground under, his ground runs on or the survey
        # lies: MEASURED KDFW, a rail's floor as wide as its bridge, 95 m on
        # across three roads, 5 m into them)
        his = any(oid in below.drawn for _a, _b, oid in p_.stretches)
        in_cut[m] = np.where(side < t[m], not his and (
            over <= np.where(road_v[m], 0.0, BANK_REACH_M)), in_cut[m])
        drawn[m] = np.where(side < t[m], his, drawn[m])
        floor_at[m] = np.where(side < t[m], fz, floor_at[m])
        at = np.nonzero(m)[0]
        near = np.nonzero(side < t[m])[0]
        along[at[near]] = [frame.at(q)[1] for q in sv[near]] if len(near) else 0.0
        for k in np.nonzero((side < t[m]) & ~on)[0]:
            i = int(at[k])
            bank_of[i] = (vids[i], p_, frame, float(sv[k]), lo if nv[k] < lo_ else hi)
        t[m] = np.minimum(t[m], side)
    floor_v = np.isfinite(on_floor)
    t = np.where(floor_v, on_floor, t)
    walled = _behind_walls(pm, decks, [b for i, b in bank_of.items() if not floor_v[i]])
    gen_tn, pack_tn = _tunnel_regions(pm, {d.object_id for d in decks
                                           if getattr(d, "carve", None) is not None})
    kept = {vids[i]: pm.vertices[vids[i]].dem_z for i in np.flatnonzero(held & ~strict)}
    kerb = _kerb(pm, {*air, *kept}, {**kept, **values, **fixed})
    crosses = _over_lower_ground(pm, law)
    rings = [(prep(deck_polygon(d)), tops[d.object_id],
              floors[d.object_id] if d.stated else None) for d in decks
             if d.object_id in floors and tops.get(d.object_id) is not None]
    out: dict[int, float] = {}
    n_fill = n_land = 0
    landing = float(law.tables.structures.deck_gen.end_landing_m)
    margin = float(law.tables.structures.deck_gen.edge_margin_m)
    road_ends = _road_ends(decks, tops, roads, law) if roads else []
    cuts = np.nonzero(np.isfinite(t))[0]
    # the survey's ground (a corridor's vertex carries its own floor: KRDU
    # 1.0.565 ``-239``, 15 m of the ramp held flat on it, then 14.6 %; MEASURED
    # KPHX, 1.3 m over the road the survey has there, a step across it)
    at_ = [pm.vertices[vids[i]] for i in cuts]
    survey = [dem.z(*vx.xy) if dem is not None else vx.dem_z for vx in at_]
    xy = np.column_stack([xs[cuts], ys[cuts]])
    under = np.full(len(vids), -math.inf)
    under[cuts] = below(xy)
    t[cuts] = np.maximum(t[cuts], under[cuts])
    lying = np.maximum(under[cuts], np.array(
        [math.inf if q is None else float(q) for q in survey], dtype=np.float64))
    lies, through, run = _road_ground(
        pm, xy, along[cuts], np.where(drawn[cuts], math.inf, t[cuts]), lying,
        max(b - a for p_, *_r in profs for a, b, _oid in p_.stretches)
        + 2.0 * bank_past_m(law), below, law)    # a bridge and the banks beside it
    # (behind a wall the ground is that side's own, never the road's before it.  MEASURED
    # KDFW 32.909262,-97.040104: 5 m down in the 8 m behind his wall, on to the road's level)
    own_side = [(k, *walled[vids[i]]) for k, i in enumerate(cuts) if vids[i] in walled]
    if shipped and own_side:
        k, pts, most = map(list, zip(*own_side, strict=True))
        z = _stated(pm, below, np.array(pts))
        lies[k] = np.where(np.isnan(z), np.minimum(lying[k], most), z)
    t[cuts] = np.where(drawn[cuts], np.fmax(t[cuts], through), t[cuts])
    lid = _between_spans(pm, decks, tops, law, xy)
    down = ~np.isnan(through) & (lying > lies + _UNDER_M)      # the road's ground is cut
    for i, g, low, on, under_deck in zip(cuts, lies.tolist(), down.tolist(), run.tolist(),
                                         lid.tolist(), strict=True):
        v = vids[int(i)]
        vx = pm.vertices[v]
        pt = Point(vx.xy)
        bore = gen_tn is not None and gen_tn.contains(pt)
        cut = min(g, float(t[i]))
        inside = own.contains(pt)
        if not inside and pack_tn is not None and pack_tn.contains(pt):
            continue            # a pack deck's own cut keeps its floor (19s (4))
        refs = [str(pm.faces[f].ref) for f in vx.incident_faces]
        mine = inside or bore or any(r.startswith(_MINTED) for r in refs)
        ring_of = next((r for r in rings if r[0].contains(pt)), None)
        # straight past an end is what the deck lands on, also where the road
        # under it runs askew (MEASURED KDFW 06: his pads there cut 6 m)
        if v in walled or shipped and ((not inside and not in_cut[i]) or (ring_of is None and any(
                not 0.0 <= s_ <= 1.0 and 0.0 <= t_ <= 1.0
                for s_, t_ in (r[1].st(*vx.xy) for r in rings)))):
            open_ = _CUT_GROUND | road_roles if bore or on else _CUT_GROUND
            if not mine or any(pm.faces[f].role not in open_ for f in vx.incident_faces):
                # the ground the pack ships, its pavement and roads -- but a road between
                # a bridge and the next ground of its way runs on (MEASURED KPHX, 1.8 m up
                # onto the pad beside it and down again; 1.4 m down between two bridges)
                continue
            # the cut's own ground is the ground that lies there (MEASURED KDFW: left out,
            # banks 22 m under it; KPHX: the survey has the road at the floor and
            # its banks, which a trench as wide as the floor cut 4 m into) -- but
            # a bore's own ground reads its corridor, no survey: there the floor
            # (MEASURED KPHX: the road between two bridges raised 1.1 m)
            if not bore:
                cut = g
        # the trench's floor never lands; its banks past an end line do (they
        # ran out to the daylight line beyond it: KPHX o4gen_566de1cd, 1.9 m
        # under its end 0.6 m past it)
        trench = any(r.startswith(CARVE_REF + ":") and r.split(":")[2].split("#")[0] == "floor"
                     for r in refs)
        flats = [] if strict[i] or trench else [
            q for q in (_flat_landing(rings, vx.xy, landing, margin),
                        _road_flat(road_ends, vx.xy, landing, margin) if road_ends else None)
            if q is not None]
        # a road vertex on the floor by its flare only lands where a deck
        # end's landing reaches it (KPHX ``-301``: its approach ribbon at the
        # road deck's end, 5 m off the floor band, sank 7 m to the floor)
        fv = bool(floor_v[i]) and not flats
        flat = max(flats) if flats else None
        land = -math.inf if fv or trench else max(
            _landing(rings, vx.xy, bank, landing),
            _road_landing(road_ends, vx.xy, bank, landing) if road_ends else -math.inf)
        if v in kept and flat is None and land == -math.inf:
            continue
        if not (mine or low or cut < g - _UNDER_M or land > cut + _UNDER_M or flat is not None
                or under_deck < cut):
            continue
        if ring_of is not None:
            # UNDER THE DECK THE FLOOR RULE IS ABSOLUTE (owner 2026-11-20T00:30Z):
            # on the floor its deck's floor; off it the abutment's embankment
            # from the nearer end line down to that floor, never over it, and behind a
            # wall the ground there, just under the deck; under a bridge on supports the
            # floor is the ground there (:class:`_Below`)
            _r, top, fl = ring_of
            fl = max(float(floor_at[i]) if fl is None else fl, float(under[i]))
            sp, tp = top.st(*vx.xy)
            run = min(sp, 1.0 - sp) * _hyp(top.u)
            ab = top.z_st(0.0 if sp < 0.5 else 1.0, min(1.0, max(0.0, tp))) - bank * run
            if v in walled and shipped:
                ab = max(ab, min(g, top.z_st(min(1.0, max(0.0, sp)), min(1.0, max(0.0, tp)))
                                 - float(law.tables.structures.walled_plate.under_clearance_m)))
            cut = min(cut, fl) if fv else max(fl, ab)
            out[v] = round(cut, 4)
            continue
        if flat is not None:
            # the deck end's own landing: at the end's level, up or down
            n_land += 1
            cut = flat
        if kerb is not None and not fv:
            # the bank never undercuts the airside: over the deck's opened
            # pavement it rises to it; beyond, never over the ground.  A
            # road's floor is never raised: where the road needs it, the
            # bank is a wall
            tree, kz = kerb
            d, j = tree.query(vx.xy, k=min(_KERB_K, len(kz)))
            lo = max((h for h, k in zip((np.atleast_1d(kz[j]) - bank * np.atleast_1d(d)).tolist(),
                                        np.atleast_1d(j).tolist(), strict=True)
                      if h > cut and not crosses(vx.xy, tree.data[k], h)), default=-math.inf)
            if lo > cut:
                n_fill += 1
                cut = lo if inside else min(g, lo)
        if land > cut:
            # the end's landing: graded up over the survey (module doc)
            n_land += 1
            cut = land
        out[v] = round(min(cut, under_deck), 4)
    for r in rep.values():
        r["bank_slope"] = round(bank, 3)
    rep["_vertices"] = {"levelled": len(out), "abutment_raised": n_fill, "end_landing": n_land}
    return out, rep

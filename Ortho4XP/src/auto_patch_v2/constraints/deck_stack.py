"""THE DECK STACK'S ROWS (#1971; spec ``interchange-levels-20261113.md``
§3.7, §3.8, amended by ``interchange-levels-v2-20261113.md`` §3.3).  The
floor itself is an object floor (``constraints/object_floor`` pins it, at
no clearance: v2 §3.1); this generator states the rest of a stack
(``Airport.deck_stacks``, ``model/deck_stack``) on the map's vertices and
on the stack's own ground (``planar/stack_ground``), every row under the
hard-deck bridge's ONE ruling head (``edge_deck.RIGID``: one zero, flush at
both end lines — RULINGS 2026-10-30a):

* R1 each END EDGE: the end-line road vertices (``airport/deck_ends.
  end_road_vertices``, the ONE selection the road ramp is seeded from) and
  every stack-ground vertex on a deck's end line or on its approach slab
  (``airport/deck_ends.ground_footprint``'s apron slab, one sample
  step beyond it) stand in ``[P - deck_flush_m, P]``, ``P`` the PLATE'S OWN
  height at the vertex (zero + the plate's floor there, ``deck_flush_m``
  lower inside the deck's ring; the end's one top where the plate gives
  none; a trench end's top) — the ground and the road never stand over the
  plate's end, and an end edge with a cross-fall is met along it (#2091 R3);
* R2 the WALLS' TOP and the CAPS: every cap vertex, every vertex of the
  floor's void band's outer ring along a wall line and every stack-ground
  vertex across the stand-off gap from it stand in ``[crest - visual_m /
  2, crest - deck_flush_m]`` (both sides of the gap at the top);
* R3 UNDER A DECK: a vertex inside a deck's ring (or on its own ground's
  rectangle) and off the floor stays under the plate there (``zero +
  plate y - deck_flush_m``) — no ground through a deck.

Where two rows cannot both hold the senior one stays: R3 over R1 of
another deck, R1 over R2, R3 over R2.  The toe (R4) is
``constraints/fill_bank``'s; the target (R5) the ground datum.  With no
stack the generator returns ``[]``.

A FREE or KEPT stack (#2065 A3 rule 5, :func:`_bridge_rows`): no floor, no
walls.  R1 at its ROWED ends (``DeckStack.rowed_ends``: a free bridge's every
land end not held or listed, a kept bridge's GRADED ends: each end's slab
less its own deck at the plate's own height, one band per vertex and end,
two ends on one vertex intersected or refused); R3 under the
plate for a FREE stack only (inside the deck rings); and R6 THE PROFILE:
every vertex in a GRADED end's corridor (``geom/deck_ground.end_corridor``:
the path's and the path's from the end line's middle) at path distance
``s`` that no road
ramp owns (no road ribbon, no airside, no structure, no slab) stands in
``[P(s) - deck_flush_m, P(s)]``, ``P(s) = zero + top - grade (s - step)``,
dropped where ``P(s) <= DEM + deck_flush_m``, and under the deck's own end
at ``[design] bank_slope`` (:func:`_under_end_rows`): the slab's own R1 band carried
down the ramp at the design grade (#2065 R6 knee, KBNA XB 2026-11-15: a
``visual_m / 2`` floor let the solve drop the whole 0.125 m in the first
metres past the slab -- 7.3-8.5 % over s = 5-10 m against the ruled 5 %,
RULINGS 2026-10-09c (2b); any floor under ``P`` opening past the slab edge
steepens the leaving grade by its depth over its distance).
"""
from __future__ import annotations

import numpy as np

from ..geom.deck_ground import ground_footprint
from ..geom.end_line import polyline_distance
from ..geom.lowest_face import floor_z_at
from ..law import Law
from ..law.tables import snap_margin_m
from ..model.airport import Airport
from ..model.constraints import Band, Row, Source
from ..model.deck_ends import access_road_vertices, end_road_vertices
from ..model.deck_stack import FREE, TRENCH, live_stacks
from ..model.frame import rotated_rectangle
from ..model.planar import STACK_GROUND_PREFIX, PlanarMap
from .edge_deck import RIGID

__all__ = ["GEN", "deck_stack_rows"]

GEN = "deck_stack"


def _xy(planar: PlanarMap, ids) -> np.ndarray:
    return np.array([planar.vertices[v].xy for v in ids], float).reshape(-1, 2)


def _ref_vertices(planar: PlanarMap, pred) -> set[int]:
    out: set[int] = set()
    for f in planar.faces.values():
        if pred(f.ref):
            out.update(planar.ring_vertices(f.ring))
            for h in getattr(f, "holes", ()) or ():
                out.update(planar.ring_vertices(h))
    return out


def _ceilings(planar: PlanarMap, st, d, ids: list[int], flush: float) -> dict[int, float]:
    """R3's ceiling ``zero + plate y - flush`` on each vertex of ``ids``
    (off the plate: its lowest point)."""
    plate = np.asarray(d.plate, float).reshape(-1, 3, 3)
    if not ids:
        return {}
    xy = _xy(planar, ids)
    ys = floor_z_at(plate, xy[:, 0], xy[:, 1], edge_m=0.5)
    lo = float(plate[:, :, 2].min()) if len(plate) else min(d.top_a, d.top_b)
    return {v: float(st.zero_z) + (y if y == y else lo) - flush
            for v, y in zip(ids, ys.tolist(), strict=True)}


def deck_stack_rows(planar: PlanarMap, law: Law, airport: Airport) -> list[Row]:
    """The stacks' R1-R3 rows (module doc)."""
    import shapely
    from shapely.geometry import Polygon
    stacks = tuple(getattr(airport, "deck_stacks", ()) or ())
    if not stacks:
        return []
    br = law.tables.structures.bridge
    flush = float(br.deck_flush_m)
    visual = float(law.tables.emit.cockpit.visual_m)
    thick = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    grid = float(law.tables.emit.identity.min_distinct_spacing_m)
    #: how far from a wall line the stack ground's own edge stands: the void
    #: band, the groundside stand-off past it, the identity grid
    gap = (0.5 * thick + float(law.tables.zones.adjacent_ground.groundside_cutback_m)
           + snap_margin_m(law) + grid)
    stacks = live_stacks(stacks, planar)
    roads = end_road_vertices(planar, law, airport)
    # #2090 B4: the access road between sibling ends, held as R1 holds an
    # end-line vertex (its rows carry the nearer end's stack id)
    for v, rec in access_road_vertices(planar, law, airport).items():
        roads.setdefault(v, rec)
    rows: list[Row] = []
    for st in stacks:
        if st.kind != TRENCH:
            rows += _bridge_rows(planar, law, st, roads)
            continue
        floor_vs = _ref_vertices(planar, lambda r, st=st: r.split("#")[0] == st.floor_ref)
        if not floor_vs:
            continue                    # the floor never entered the map
        z0 = float(st.zero_z)
        mine = STACK_GROUND_PREFIX + st.id + ":"
        ground = sorted(_ref_vertices(planar, lambda r, m=mine: r.startswith(m)) - floor_vs)
        caps = _ref_vertices(planar, lambda r, m=mine + "cap#": r.startswith(m)) - floor_vs
        gxy = _xy(planar, ground)
        # R1: vertex -> (low, high, deck, part)
        r1: dict[int, tuple[float, float, str, str]] = {}
        refused: set[int] = set()
        for v, (z, sid, oid, part, _off) in roads.items():
            if sid == st.id:
                r1[v] = (z - flush, z, oid, part)
        for d, side, top, _apron, slab in ground_footprint(st, law)["aprons"]:
            if slab.is_empty or not len(ground):
                continue
            z = z0 + float(top)
            on = shapely.contains_xy(slab.buffer(grid, join_style="mitre"), gxy[:, 0], gxy[:, 1])
            for k in np.flatnonzero(on).tolist():
                v = ground[k]
                if v in r1 and abs(r1[v][1] - z) > flush:
                    refused.add(v)              # two end lines meet in plan (v1 §4)
                r1.setdefault(v, (z - flush, z, d.object_id,
                                  f"{d.object_id}#{d.piece} end {side}"))
        # R3: vertex -> ceiling (the lowest over every deck above it)
        allv = [v for v in planar.vertices if v not in floor_vs]
        axy = _xy(planar, allv)
        gset = set(ground)
        r3: dict[int, tuple[float, str]] = {}
        for d in st.decks:
            ring = Polygon(d.ring)
            rect = rotated_rectangle(ring).buffer(grid, join_style="mitre")
            inside = shapely.contains_xy(ring, axy[:, 0], axy[:, 1]) if len(allv) else []
            on_rect = shapely.contains_xy(rect, axy[:, 0], axy[:, 1]) if len(allv) else []
            ks = [allv[k] for k in range(len(allv))
                  if (inside[k] or (on_rect[k] and allv[k] in gset))
                  and not (allv[k] in r1 and r1[allv[k]][2] == d.object_id)]
            for v, c in _ceilings(planar, st, d, ks, flush).items():
                if v not in r3 or c < r3[v][0]:
                    r3[v] = (c, f"{d.object_id}#{d.piece} under the deck")
        for v, (lo, hi, oid, part) in sorted(r1.items()):
            if v in refused or (v in r3 and lo > r3[v][0]):
                continue                        # R3 is senior; two ends: refused
            rows.append(Band(v, lo, hi, Source(GEN, RIGID, (st.id, oid, part))))
        # R2: the walls' top and the caps
        crest = z0 + float(st.crest_y)
        band = sorted(_ref_vertices(planar, lambda r, w=st.wall_ref: r.split("#")[0] == w)
                      - floor_vs)
        r2 = set(caps)
        if band and st.rim:
            bxy = _xy(planar, band)
            d_rim = np.min([polyline_distance(bxy, r) for r in st.rim], axis=0)
            r2.update(v for v, dd in zip(band, d_rim.tolist(), strict=True) if dd <= thick)
        if ground and st.rim:
            # the stack ground across the stand-off gap from the void band
            # (a bank where no cap stands): both sides of the gap at the top
            d_rim = np.min([polyline_distance(gxy, r) for r in st.rim], axis=0)
            r2.update(v for v, dd in zip(ground, d_rim.tolist(), strict=True) if dd <= gap)
        lo2, hi2 = crest - 0.5 * visual, crest - flush
        src2 = Source(GEN, RIGID, (st.id, st.walls_id, "the walls' top"))
        rows.extend(Band(v, lo2, hi2, src2) for v in sorted(r2)
                    if v not in r1 and not (v in r3 and lo2 > r3[v][0]))
        for v, (c, part) in sorted(r3.items()):
            rows.append(Band(v, None, c, Source(GEN, RIGID, (st.id, part.split("#")[0], part))))
    return rows


def _road_or_hard(planar: PlanarMap, law: Law, roads: bool = True) -> set[int]:
    """Vertices R6 never takes: a road ribbon's (the road ramp owns it;
    ``roads``), an airside face's, a structure's (rule 5: the airside is
    never altered)."""
    from ..law.tables import is_rigid_role, is_structure_role, rolled_on_roles
    no = set(rolled_on_roles(law)) | ({"service_road", "service_junction"} if roads else set())
    out: set[int] = set()
    for f in planar.faces.values():
        if f.role in no or is_structure_role(law, f.role) or is_rigid_role(law, f.role):
            out.update(planar.ring_vertices(f.ring))
            for h in getattr(f, "holes", ()) or ():
                out.update(planar.ring_vertices(h))
    return out


def _under_end_rows(planar: PlanarMap, law: Law, st, axy, allv, skip) -> list[Row]:
    """R6 under the deck: every vertex of a GRADED end's bank under its own
    deck end (``geom/deck_ground.under_end_bank``) ``t`` metres from the
    end line (its stations) stands in ``[P - deck_flush_m, P]``, ``P = zero + top -
    bank_slope t`` (``[design]``), dropped where ``P <= DEM + deck_flush_m``:
    the ground comes off the end at the bank's slope, never the end's gap
    in one step (owner 2026-12-18 "grading meets bridge ends smoothly")."""
    import shapely
    from shapely.geometry import LineString, Point, Polygon

    from ..geom.deck_ground import under_end_bank
    br = law.tables.structures.bridge
    flush = float(br.deck_flush_m)
    grid = float(law.tables.emit.identity.min_distinct_spacing_m)
    slope = float(law.tables.emit.design.bank_slope)
    decks = {d.object_id: d for d in st.decks if len(d.ring) >= 3}
    best: dict[int, tuple[float, str]] = {}
    for e in st.graded_ends():
        d = decks.get(e.object_id)
        if d is None or getattr(e, "airside_run", 0.0) or len(e.stations) < 1:
            continue
        zone = under_end_bank(e, law, Polygon(d.ring))
        if zone.is_empty:
            continue
        # ``t`` is the run in from the end LINE itself (a skewed end's
        # stations are no square to its tangent: measured along the tangent
        # from their middle, KATL Bridge6's corner stood 1.14 m under the
        # apron 0.5 m away), round its ends on the bank's wings
        end = LineString(e.stations) if len(e.stations) > 1 else Point(e.stations[0])
        inside = shapely.contains_xy(zone.buffer(grid), axy[:, 0], axy[:, 1])
        for k in np.flatnonzero(inside).tolist():
            v = allv[k]
            vx = planar.vertices[v]
            if v in skip or vx.dem_z is None:
                continue
            t = end.distance(Point(vx.xy))
            p = float(st.zero_z) + float(e.top) - slope * t
            if p <= float(vx.dem_z) + flush:
                continue
            if v not in best or p > best[v][0]:
                best[v] = (p, f"{e.object_id} end {e.side} under its end")
    return [Band(v, p - flush, p, Source(GEN, RIGID, (st.id, part.split(" ")[0], part)))
            for v, (p, part) in sorted(best.items())]


def _bridge_rows(planar: PlanarMap, law: Law, st, roads) -> list[Row]:
    """A FREE / KEPT stack's R1, R3 and R6 (module doc)."""
    import shapely
    from shapely.geometry import Point, Polygon

    from ..geom.deck_ground import end_corridor, path_line
    br = law.tables.structures.bridge
    flush, step = float(br.deck_flush_m), float(br.abutment_sample_step_m)
    grid = float(law.tables.emit.identity.min_distinct_spacing_m)
    z0 = float(st.zero_z)
    allv = list(planar.vertices)
    if not allv:
        return []
    axy = _xy(planar, allv)
    r1: dict[int, tuple[float, float, str, str]] = {}
    for v, (z, sid, oid, part, _off) in roads.items():
        if sid == st.id:
            r1[v] = (z - flush, z, oid, part)
    hard = _road_or_hard(planar, law, roads=False)
    # #2091: each rowed end's SLAB less its OWN deck alone, and the end
    # edge's own hair inside the plate.  The footprint's slab is cut by every
    # deck ring of the stack: where a neighbouring deck's ring took it (OTHH
    # Bridge_03's west end) the ground at one corner of the end stood 0.75 m
    # under the plate, the other flush.  Each vertex (the road's own end
    # vertices aside) is held at the PLATE'S OWN HEIGHT there, not the end's
    # one top: an end edge with a cross-fall is no one level (that end's
    # corners stand 8.41 and 8.59, and the uniform top put the low corner's
    # row over R3's ceiling, which dropped it); just under the plate on its
    # own plan; under another deck R3's ceiling still wins.  This block is
    # the ONE R1 source for a slab vertex (#2091 R2): one band per (vertex,
    # end); two ends on one vertex hold their bands' intersection, or
    # neither where they do not meet (refused).
    from ..geom.deck_ground import end_slab
    decks = {d.object_id: d for d in st.decks if len(d.ring) >= 3}
    road_ids = {v for v, (_z, sid, _o, _p, _f) in roads.items() if sid == st.id}
    slab_bands: dict[int, list] = {}
    for e in st.rowed_ends():
        d = decks.get(e.object_id)
        slab = end_slab(e, step)
        if slab.is_empty:
            continue
        ring = Polygon(d.ring) if d is not None else None
        if ring is not None:
            slab = slab.difference(ring)
        zone = slab.buffer(grid, join_style="mitre")
        ks = np.flatnonzero(shapely.contains_xy(zone, axy[:, 0], axy[:, 1])).tolist()
        ks = [k for k in ks if allv[k] not in hard and allv[k] not in road_ids]
        if not ks:
            continue
        plate = np.asarray(d.plate, float).reshape(-1, 3, 3) if d is not None else ()
        if not len(plate):
            ys = np.full(len(ks), np.nan)
        elif getattr(st, "over_floor", ()):
            # #2062 R5: the driven layer, never the plate's underside or piers
            from ..geom.plate_heights import driven_y_at
            ys = driven_y_at(plate, axy[ks, 0], axy[ks, 1], float(e.top), step)
        else:
            ys = floor_z_at(plate, axy[ks, 0], axy[ks, 1], edge_m=step)
        inner = ring
        if ring is not None and getattr(st, "over_floor", ()):
            # #2062 R5: an end-line vertex is the deck's end, flush with it
            inner = ring.buffer(-grid, join_style="mitre")
        under = (shapely.contains_xy(inner, axy[ks, 0], axy[ks, 1])
                 if inner is not None and not inner.is_empty else np.zeros(len(ks), bool))
        for k, y, inside in zip(ks, ys.tolist(), under.tolist(), strict=True):
            hi = z0 + (y if y == y else float(e.top)) - (flush if inside else 0.0)
            slab_bands.setdefault(allv[k], []).append(
                (hi - flush, hi, e.object_id, f"{e.object_id}#{d.piece} end {e.side}"
                 if d is not None else f"{e.object_id} end {e.side}"))
    refused: set[int] = set()
    for v, bands in slab_bands.items():
        lo, hi = max(b[0] for b in bands), min(b[1] for b in bands)
        if lo > hi:
            refused.add(v)
            continue
        oid = bands[0][2]
        r1[v] = (lo, hi, oid, " + ".join(b[3] for b in bands))
    r3: dict[int, tuple[float, str]] = {}
    over = bool(getattr(st, "over_floor", ()))
    if st.kind == FREE or over:
        for d in st.decks:
            ring = Polygon(d.ring)
            inside = shapely.contains_xy(ring, axy[:, 0], axy[:, 1])
            ks = [allv[k] for k in np.flatnonzero(inside).tolist()]
            if over:
                # #2062 R5 E′4: a kept deck over a ramp floor ceils the ground
                # under its plate, never a hard vertex (the floor, its walls)
                # nor a vertex its end line holds (R1: the road meets the
                # deck's top there, the plate's underside is no ceiling)
                ks = [v for v in ks if v not in hard and v not in r1]
            for v, c in _ceilings(planar, st, d, ks, flush).items():
                if v not in r3 or c < r3[v][0]:
                    r3[v] = (c, f"{d.object_id}#{d.piece} under the deck")
    rows: list[Row] = []
    for v, (lo, hi, oid, part) in sorted(r1.items()):
        if v in refused or (v in r3 and lo > r3[v][0]):
            continue
        rows.append(Band(v, lo, hi, Source(GEN, RIGID, (st.id, oid, part))))
    for v, (c, part) in sorted(r3.items()):
        rows.append(Band(v, None, c, Source(GEN, RIGID, (st.id, part.split("#")[0], part))))
    skip = _road_or_hard(planar, law) | set(r1) | set(r3)
    r6: dict[int, tuple[float, str]] = {}
    for e in st.graded_ends():
        line = path_line(e, e.run)
        if line is None:
            continue
        corridor = end_corridor(e, line, e.half_width)
        inside = shapely.contains_xy(corridor.buffer(grid), axy[:, 0], axy[:, 1])
        for k in np.flatnonzero(inside).tolist():
            v = allv[k]
            vx = planar.vertices[v]
            if v in skip or vx.dem_z is None:
                continue
            p = e.profile(z0, line.project(Point(vx.xy)), step)
            if p <= float(vx.dem_z) + flush:
                continue
            if v not in r6 or p > r6[v][0]:
                r6[v] = (p, f"{e.object_id} end {e.side} profile")
    for v, (p, part) in sorted(r6.items()):
        rows.append(Band(v, p - flush, p, Source(GEN, RIGID, (st.id, part.split(" ")[0],
                                                              part))))
    rows += _under_end_rows(planar, law, st, axy, allv, skip | set(r6))
    # #2062 R5: a road run out past an end line over the airside
    from .deck_runout import runout_rows
    rows += runout_rows(planar, law, st, GEN, RIGID, skip | set(r6))
    return rows

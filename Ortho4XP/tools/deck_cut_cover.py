"""LIBRARY of ``tools/deck_probe.py --cut-cover`` (owner 2026-11-17 18:30Z:
"Be sure the cut goes all the way under anywhere we add a bridge"; RULINGS
2026-11-17p: every bridge, pack or generated): THE CUT UNDER EVERY BANKED
DECK AND GENERATED ROAD BRIDGE, off a ``--solved-out`` pickle.

* A BANKED DECK (``PlanarMap.decks`` with no wall under it, ``planar/
  deck_bank.banked``: a generated deck or a wall-less pack deck): under its
  ring (``INSET_M`` inside the edge) the solved ground stands no higher than
  the bank the cut builds -- the end line's solved seat level less
  ``slope`` x the distance from that end line's END EDGE (corner to corner,
  ``geom/deck_end_edge``), at most the end's depth (the
  floor) -- plus ``tol``.  The bank slope is every deck's
  (``model/deck_bank.deck_bank_slope``).
* A GENERATED ROAD BRIDGE (``Airport.road_bridges``): under its span, each
  lower road's carriageway stands at least its clearance
  (``structure_approach.design_clearance_m``: ``[bridge] clearance_minimum_m``
  over a small road, ``[tunnel] clearance_m`` over the rest)
  under the deck line (straight between the ends' levels on their
  embankments, ``planar/road_bridge_clear.deck_at``) less ``tol`` -- the
  cut (``airport/road_bridge_ground``) reached all the way under.

* THE BRIDGES AN AUTHOR DREW (``--his-bridges``, :func:`his_bridges`; KDFW
  2026-12-24): the ground over a deck, its at-grade part between two spans too,
  and a road under one lower than what its walls stand on.

The surface is read at the map's vertices AND along its edges (every
``STEP_M``, linear between the two solved ends): a long edge from a crest
across the floor -- the cut not reaching all the way under -- stands over
the floor between vertices that each pass.  The emitted triangulation adds
diagonals inside faces that this read does not see.  Pure: reads the
pickle's map, ``z`` and airport; writes nothing.
"""
from __future__ import annotations

import math
import typing as _t

__all__ = ["INSET_M", "STEP_M", "deck_cover", "road_bridge_cover", "cut_cover", "his_bridges"]

#: the ring is read this far inside its edge (the seat line and rim stand on it)
INSET_M = 0.5
#: an edge is sampled this often (m)
STEP_M = 2.0


def _samples(pm, z, region) -> _t.Iterator[tuple[float, float, float, str]]:
    """``(x, y, z, where)`` of the map's surface inside ``region``: every
    vertex, then every edge every :data:`STEP_M`."""
    from shapely.geometry import LineString, Point
    from shapely.prepared import prep
    pr = prep(region)
    for v, vx in pm.vertices.items():
        if pr.contains(Point(vx.xy)):
            yield vx.xy[0], vx.xy[1], float(z[v]), f"v{v}"
    x0, y0, x1, y1 = region.bounds
    for e in pm.edges.values():
        (ax, ay), (bx, by) = pm.vertices[e.a].xy, pm.vertices[e.b].xy
        if max(ax, bx) < x0 or min(ax, bx) > x1 or max(ay, by) < y0 or min(ay, by) > y1:
            continue
        if not pr.intersects(LineString([(ax, ay), (bx, by)])):
            continue
        n = max(1, int(math.hypot(bx - ax, by - ay) / STEP_M))
        za, zb = float(z[e.a]), float(z[e.b])
        for k in range(1, n):
            f = k / n
            p = (ax + f * (bx - ax), ay + f * (by - ay))
            if pr.contains(Point(p)):
                yield p[0], p[1], za + f * (zb - za), f"e{e.id}@{f:.2f}"


def _end_level(pm, z, deck, end: str) -> "float | None":
    """The end line's solved seat level: its anchor's stations, else the
    map's vertices within :data:`INSET_M` of the seat line (a generated
    deck's end lines carry no anchor)."""
    import numpy as np
    from shapely.geometry import LineString, Point
    for x in getattr(pm, "deck_anchors", ()) or ():
        # a pack deck's anchors name their ends "A" / "B"
        if x.object_id == deck.object_id and str(x.end).lower() == end and x.stations:
            return float(np.median([z[v] for v in x.stations]))
    seats = deck.seats_a if end == "a" else deck.seats_b
    if len(seats) < 2:
        return None
    line = LineString(seats)
    on = [float(z[v]) for v, vx in pm.vertices.items()
          if line.distance(Point(vx.xy)) <= INSET_M]
    return float(np.median(on)) if on else None


def deck_cover(pm, z, deck, slope: float, tol: float) -> dict:
    """One banked deck's read (module doc): the worst sample over the
    bank-or-floor ceiling and how many stand over ``tol``."""
    from auto_patch_v2.geom.deck_end_edge import end_edge
    from shapely.geometry import LineString, Point, Polygon
    ring = Polygon(deck.ring).buffer(-INSET_M)
    # the bank falls from the deck's full END EDGE, corner to corner (#2239,
    # ``geom/deck_end_edge``), never from its seat line's run alone
    ends = [(LineString(end_edge(deck.ring, st) or st), lv, float(dp)) for st, lv, dp in
            ((deck.seats_a, _end_level(pm, z, deck, "a"), deck.depth_a),
             (deck.seats_b, _end_level(pm, z, deck, "b"), deck.depth_b))
            if len(st) >= 2 and lv is not None]
    out = {"object": deck.object_id, "kind": "deck", "over": 0, "samples": 0,
           "worst_m": None, "worst_at": None}
    if ring.is_empty or not ends:
        out["note"] = "no ring or no solved end line"
        return out
    for x, y, zz, where in _samples(pm, z, ring):
        p = Point(x, y)
        line, lv, dp = min(ends, key=lambda t: t[0].distance(p))
        ceil = lv - min(dp, slope * line.distance(p))
        d = zz - ceil
        out["samples"] += 1
        out["over"] += d > tol
        if out["worst_m"] is None or d > out["worst_m"]:
            out["worst_m"], out["worst_at"] = round(d, 3), (round(x, 2), round(y, 2), where)
    return out


def road_bridge_cover(pm, z, airport, bridge: _t.Mapping, law, tol: float) -> list[dict]:
    """One generated road bridge's read (module doc), per lower road: under
    the span, its carriageway's solved ground stands at least ``clear`` under
    the deck line (``road_bridge_clear.deck_at`` between the ends' levels)."""
    from auto_patch_v2.planar.structure_approach import carriageway_width_m, design_clearance_m
    from shapely.geometry import LineString, Point, Polygon
    axis = LineString(bridge["axis_xy"])
    lv = bridge["levels"]
    span = Polygon(bridge["span_xy"])
    res = []
    lower = set(bridge.get("over") or ())
    for w in getattr(airport, "osm_ways", ()) or ():
        if str(w.id) not in lower or len(w.points) < 2:
            continue
        half = carriageway_width_m(w.tags, law) / 2.0
        clear = design_clearance_m(w.tags, law)
        region = LineString(w.points).buffer(half, cap_style="flat").intersection(span)
        if region.is_empty:
            continue
        out = {"object": f"road bridge {bridge['id']}", "kind": "road_bridge",
               "lower": str(w.id), "over": 0, "samples": 0, "worst_m": None,
               "worst_at": None}
        for x, y, zz, where in _samples(pm, z, region):
            t = min(1.0, max(0.0, axis.project(Point(x, y)) / max(axis.length, 1e-9)))
            d = zz - (lv[0] + t * (lv[1] - lv[0]) - clear)
            out["samples"] += 1
            out["over"] += d > tol
            if out["worst_m"] is None or d > out["worst_m"]:
                out["worst_m"], out["worst_at"] = round(d, 3), (round(x, 2), round(y, 2), where)
        res.append(out)
        lower.discard(str(w.id))
    return res


def cut_cover(pm, z, airport, law, tol: float) -> list[dict]:
    """Every banked deck's and generated road bridge's read; ``ll`` on each
    worst sample (``(lat, lon)``)."""
    from auto_patch_v2.model.deck_bank import banked, deck_bank_slope
    slope = deck_bank_slope(law)
    out = [deck_cover(pm, z, d, slope, tol) for d in getattr(pm, "decks", ()) or ()
           if banked(d)]
    for b in getattr(airport, "road_bridges", ()) or ():
        if b.get("axis_xy") and b.get("levels"):
            out += road_bridge_cover(pm, z, airport, b, law, tol)
    if airport is not None and getattr(airport, "frame", None) is not None:
        _xy, to_ll = airport.frame.transformers()
        for q in out:
            if q.get("worst_at"):
                la, lo = to_ll(q["worst_at"][0], q["worst_at"][1])
                q["ll"] = (round(la, 7), round(lo, 7))
    return out


def his_bridges(pm, z, tops: _t.Mapping[str, _t.Mapping], law, tol: float) -> list[dict]:
    """Per bridge the author of the pack's ground drew (``Ground.decks``): the worst
    ground ``over_m`` its deck (``tops``: the solve's ``generated_tops``), over its
    whole outline, and ``hang_m``, how far the lowest road under it lies under the
    foot of its walls (``DeckBridge.foot_y``) where he draws no ground of his;
    either over ``tol`` fails."""
    from auto_patch_v2.geom.coons_patch import CoonsPatch
    from auto_patch_v2.geom.walled_trench import deck_polygon
    from auto_patch_v2.law.tables import family
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union
    from shapely.prepared import prep
    ground = getattr(pm, "authored_ground", None)
    roads = set(family(law, "road_cross_section").roles)
    out = []
    for k, whole in enumerate(getattr(ground, "decks", ())):
        spans = [(d, CoonsPatch(*(tops[d.object_id][q] for q in (
            "o", "u", "w", "a", "b", "s0", "s1"))))
                 for d in pm.decks if d.datum and d.object_id in tops
                 and int(d.object_id.split(".")[1]) == k]
        if not spans:
            continue
        rings = [deck_polygon(d) for d, _t in spans]
        his = prep(unary_union([s.polygon for s in ground.ground() if s.n not in ground.added]))
        over, hang = (0.0, None), (0.0, None)
        for x, y, h, where in _samples(pm, z, Polygon(whole.ring).buffer(-INSET_M)):
            at = Point(x, y)
            n = min(range(len(spans)), key=lambda i: rings[i].distance(at))
            (d, top), on = spans[n], rings[n].contains(at)
            level = top.z_st(*(min(1.0, max(0.0, q)) for q in top.st(x, y)))
            over = max(over, (h - level, (x, y)), key=lambda q: q[0])
            if on and where[0] == "v" and not his.contains(at) and roads & {
                    pm.faces[f].role for f in pm.vertices[int(where[1:])].incident_faces}:
                hang = max(hang, (level + d.foot_y - h, (x, y)), key=lambda q: q[0])
        out.append({"object": spans[0][0].object_id.rsplit(".", 1)[0], "spans": len(spans),
                    "over_m": round(over[0], 3), "over_at": over[1], "hang_m": round(hang[0], 3),
                    "hang_at": hang[1], "ok": over[0] <= tol and hang[0] <= tol})
    return out

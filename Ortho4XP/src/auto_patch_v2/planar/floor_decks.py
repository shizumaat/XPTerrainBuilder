"""A DECK OVER THE PACK'S CUT ENDS ON ITS TAXIWAY (#1883 round 3 B2; owner
RULINGS 2026-11-04a (16), 2026-11-03e (4)/(6), 2026-10-26d).

A pack that states its own cut as a concave cut shell (``airport/object_
floor``; a floor object's covers are its own tunnel, walls and roof as one,
and stay whole with it) may carry the airport's pavement across it on a HARD
DECK of the same frame (LGAV ``Trench_00``: two pieces 1.6 km apart over
the motorway shell, their zeros 3.1 m apart).  The cut is the floor's — its
footprint owns the ground under the deck (``planar/object_floor_cells``) —
and the deck is seated by its END LINES:

* THE WITNESS is the airport's pavement running ACROSS a deck piece of the
  frame (``airport/airside_deck_seat.facing_contacts``, read as
  ``planar/deck_bridge`` reads it) — never a name; each piece is its own
  deck with its own zero (:class:`airport.object_floor.FloorDeck`);
* THE STATIONS: each end line's stations seat on the map's nearest
  vertices off the cut (``constraints/deck_lines.floor_end_lines``);
* THE ROWS (``constraints/edge_deck``): every station flush with one zero
  of the piece, both end lines held to it by the deck-top difference, the
  pavement under the piece never through it — the taxiway flattens to the
  deck end, the deck never tilts;
* THE SEAT: the object stage seats each piece flush with what it carries
  at its end lines (``airport/cut_deck_seat``, the floor's footprint ring
  its cut).

Nothing here names a pack, a resource or an airport.
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import shapely
import shapely.affinity
from shapely.ops import unary_union

from ..airport.object_floor import SHELL, FloorDeck, ObjectFloor, has_footprint
from ..geom.parts import polygon_parts_with_area
from ..model.planar import ROAD_ROLES
from .pack_deck_trench import DECK_TRENCH

__all__ = ["floor_decks"]


def floor_decks(floors: _t.Sequence[ObjectFloor], objects, cache, classification, airport,
                law, msl: "_t.Mapping[str, float] | None" = None
                ) -> tuple[list[ObjectFloor], list[str]]:
    """``(floors, notes)``: each shell stating a cut (hidden or not) with the hard-deck
    pieces of its frame the pavement drives across (``ObjectFloor.decks``),
    those placements out of its whole-row seats (they are seated by their
    end lines, module doc).  A PACK-DECK TRENCH (``planar/pack_deck_trench``)
    reads each plate the same way, its end lines its sides along the bores
    where no facing pair stands, every plate graded between its end lines
    at its carried pavement's cap (12-09f), every other member of its
    frame and every row standing on a plate riding it (:func:`_trench_decks`;
    ``msl`` the ``OBJECT_MSL`` rows' elevations)."""
    if not floors or classification is None or not classification.cells:
        return list(floors), []
    import types

    from ..airport.airside_deck_seat import facing_contacts
    from .deck_bridge import CellRoles, _end_pair, _plate, _routes_across, _top_at
    step = float(law.tables.structures.bridge.abutment_sample_step_m)
    on = float(law.tables.structures.deck.on_fraction)
    roles = CellRoles(classification, airport)
    surface = types.SimpleNamespace(roles=roles)
    to_xy, to_ll = airport.frame.transformers()
    by_id = {str(o.id): o for o in objects or ()}
    floor_ids = {f.object_id for f in floors}
    out: list[ObjectFloor] = []
    notes: list[str] = []
    for f in floors:
        if f.kind == DECK_TRENCH and has_footprint(f):
            f, said = _trench_decks(f, by_id, cache, surface, airport, law, objects, msl or {})
            notes.extend(said)
            out.append(f)
            continue
        if f.kind != SHELL or not has_footprint(f):
            # a floor OBJECT's covers are its tunnel (walls and roof as one,
            # EGLL ``2.obj``): written whole with it at its zero
            out.append(f)
            continue
        got: list[FloorDeck] = []
        for pid, _res, zero in f.seats:
            d = by_id.get(pid)
            if (d is None or pid in floor_ids
                    or str(getattr(d, "deck_kind", "") or "") not in ("flag", "signature")
                    or getattr(d, "hard_deck", None) is None or d.hard_deck.is_empty):
                continue
            plate, deck = _plate(cache, [d]), d.hard_deck
            over = [(k, p) for k, p in enumerate(_pieces(deck))
                    if p.intersection(f.footprint).area >= on * p.area]
            if not over or not all(_spans(f, p, plate, zero, law) for _k, p in over):
                # a frame object that also lays the cut's own surfaces
                # (LGAV ``Trench_07`` / ``Trench_08``: the carriageways in the
                # trench and the bridges over them, one file) stays whole at
                # the frame's zero, as its author placed it (B1)
                continue
            for k, piece in over:
                ring_ll = [to_ll(x, y) for x, y in piece.exterior.coords[:-1]]
                # the airport's pavement across it, else a road (the deck
                # carries what drives onto it: ``cut_deck_seat.end_ground``)
                pairs = (facing_contacts(ring_ll, surface, step, every=True)
                         or facing_contacts(ring_ll, surface, step, every=True,
                                            carried=lambda r: r in ROAD_ROLES))
                pair = _end_pair(pairs, None, to_xy,
                                 _routes_across(airport, piece) if pairs and len(pairs) > 1
                                 else ())
                if pair is None:
                    continue
                sa, sb = (tuple(to_xy(lo, la) for la, lo in e) for e in pair)
                reach, top = max(2.0 * step, 3.0), _top(plate, piece)
                got.append(FloorDeck(f"{pid}#{k}", pid, d.path,
                                     tuple(piece.exterior.coords[:-1]), sa, sb,
                                     _top_at(plate, sa, reach, top),
                                     _top_at(plate, sb, reach, top)))
                notes.append(f"{f.id}: deck piece {pid}#{k} {d.path.rsplit('/', 1)[-1]} "
                             f"{piece.area:.0f} m2 over its cut, the pavement across it: seated "
                             f"by its end lines (#1883 r3 B2)")
        if got:
            decked = {g.object_id for g in got}
            riders = _deck_riders(f, got, decked | _stating_cut(floors), by_id, cache,
                                  airport, on)
            notes.extend(f"{f.id}: {pid} stands on a deck piece of its frame: it rides "
                         f"that piece (#1883)" for pid in riders)
            f = _dc.replace(f, decks=tuple(got), riders=riders,
                            seats=tuple(s for s in f.seats if s[0] not in decked))
        out.append(f)
    return out, notes


def _stating_cut(floors: _t.Sequence[ObjectFloor]) -> set[str]:
    """The floors that state a cut -- a footprint, or hidden -- and so never
    ride a deck piece.  A frame shell stating none (A4's shallower shell:
    LGAV ``Trench_01``'s bridges under the deck pieces) rides like any part
    of the frame: its parts on a piece take the piece's zero (#2127)."""
    return {f.object_id for f in floors if f.hidden or has_footprint(f)}


#: how near a deck piece's plan a rider's part stands (m): a rail on its edge
RIDER_REACH_M = 1.0


def _deck_riders(f: ObjectFloor, decks, skip, by_id, cache, airport, on: float
                 ) -> tuple[str, ...]:
    """#1883: the placements of ``f``'s frame (``f.seats``, never a deck or a
    floor stating a cut) with a solid part STANDING ON one of its deck pieces -- at least
    ``on`` of the part's vertices within :data:`RIDER_REACH_M` of the
    piece's plan and its top reaching the piece's deck top (a rail on the
    deck, the bridge's walls under its edge; a carriageway on the trench
    floor 12 m down is no rider).  The object stage seats those parts on
    the piece's own zero (``cut_deck_seat.seat_under``) -- a frame object
    written whole at the frame's zero stood 2.5-9 m off the deck it rides."""
    from ..airport.obj8 import _to_frame, solid_components
    pieces = [(shapely.Polygon(d.ring).buffer(RIDER_REACH_M), min(d.top_a, d.top_b))
              for d in decks]
    out = []
    for pid, _res, _z in f.seats:
        d = by_id.get(pid)
        g = cache.geometry(d.resolved) if d is not None and d.resolved else None
        if pid in skip or g is None:
            continue
        for comp in solid_components(g):
            vs = g.vertices[sorted({int(i) for t in comp.tris for i in t})]
            pts = [_to_frame(d.xy, d.heading_deg, float(v[0]), float(v[2])) for v in vs]
            top = float(vs[:, 1].max())
            if any(top >= t - 0.5 and sum(1 for q in pts if poly.contains(shapely.Point(q)))
                   >= on * len(pts) for poly, t in pieces):
                out.append(pid)
                break
    return tuple(out)


def _spans(f: ObjectFloor, piece, plate, zero: float, law, flat_m: "float | None" = None
           ) -> bool:
    """Is the deck piece a flat plate (its vertices within ``shell_flat_m``)
    SPANNING the cut — its plate (the median of its
    vertices) ``shell_floor_min_m`` or more over the floor under its plan
    (the median over the piece's plan)?  ``flat_m``: the flatness asked
    (default ``shell_flat_m``).  A hard surface lying ON the floor
    (the carriageways in the trench, LGAV ``Trench_07`` / ``Trench_08``) is
    the floor's."""
    import numpy as np

    from ..geom.lowest_face import floor_z_at
    near = piece.buffer(0.5)
    tops = [t for x, y, t in plate if near.contains(shapely.Point(x, y))]
    q = piece.intersection(f.footprint)
    flat = float(law.tables.structures.tunnel.object.shell_flat_m) if flat_m is None else flat_m
    if not tops or q.is_empty or max(tops) - min(tops) >= flat:
        # a DECK is a flat plate (``geom/shape_class.FLAT``); a trough or a
        # ramp of the frame is its furniture
        return False
    x0, y0, x1, y1 = q.bounds
    step = max(1.0, ((x1 - x0) * (y1 - y0) / 400.0) ** 0.5)
    xs, ys = np.meshgrid(np.arange(x0, x1, step), np.arange(y0, y1, step))
    xs, ys = xs.ravel(), ys.ravel()
    inside = shapely.contains_xy(q, xs, ys)
    if not inside.any():
        return False
    z = floor_z_at(f.faces, xs[inside], ys[inside], edge_m=0.5)
    span = float(law.tables.structures.tunnel.object.shell_floor_min_m)
    return bool(np.isfinite(z).any()) and \
        zero + float(np.median(tops)) - float(np.nanmedian(z)) >= span


def _top(plate, piece) -> float:
    """The highest plate vertex of the deck within half a metre of ``piece``."""
    near = piece.buffer(0.5)
    return max((t for x, y, t in plate if near.contains(shapely.Point(x, y))), default=0.0)


def _pieces(deck) -> list:
    """The deck's pieces, those touching within half a metre ONE piece (B2:
    LGAV ``Trench_00``'s ramp plate beside its road deck rides that deck)."""
    grown = unary_union([p.buffer(0.5, join_style="mitre")
                         for p in polygon_parts_with_area(deck, 1.0)])
    return [q for g in polygon_parts_with_area(grown, 1.0)
            for q in polygon_parts_with_area(g.buffer(-0.5, join_style="mitre"), 1.0)]


def _trench_decks(f: ObjectFloor, by_id, cache, surface, airport, law, objects,
                  msl) -> tuple[ObjectFloor, list[str]]:
    """A PACK-DECK TRENCH'S PLATES ARE DECKS OF ITS FLOOR (#2396 E1, RULINGS
    2026-12-08y): each hard-deck piece of the frame spanning the cut is a
    :class:`FloorDeck` whose END LINES are its sides along the bores
    (``pack_deck_trench.side_stations``: the roof's cover rings every
    plate, so no facing pair of contacts stands; the pavement and the roads
    cross from one side to the other), its family the carried route
    (``deck_bridge._routes_across``: a taxi route or runway, else a road),
    seated by its two end lines, each on its own ground, the grade between
    them held to the family's longitudinal cap (``FloorDeck.grade_cap`` =
    that cap, always: RULINGS 2026-12-09f, 11-18i (5)-(7)); a plate whose
    two lines read one zero within the weld stays unwarped
    (``deck_plates._GRADE_MIN_M``).
    Every other member of the frame (the roof over the gaps, its kerbs and
    fences: 12-08x) and every separate row standing on a plate
    (:func:`_row_riders`, 12-08n) rides the plates (``ObjectFloor.riders``)."""
    import math

    from ..geom.rotated_rect import rectangle_axes
    from ..law.tables import role_cap
    from .deck_bridge import _plate, _routes_across, _top_at
    from .pack_deck_trench import _thickness, side_stations
    step = float(law.tables.structures.bridge.abutment_sample_step_m)
    on = float(law.tables.structures.deck.on_fraction)
    taxi_cap = float(law.ruleset.taxi.longitudinal.value(None, None))
    road_cap = float(role_cap(law, "service_road").longitudinal)
    frame = {pid for pid, _r, _z in f.seats}
    got: list[FloorDeck] = []
    notes: list[str] = []
    row_riders: dict[str, float] = {}
    for pid, _res, zero in f.seats:
        d = by_id.get(pid)
        if (d is None or str(getattr(d, "deck_kind", "") or "") not in ("flag", "signature")
                or getattr(d, "hard_deck", None) is None or d.hard_deck.is_empty):
            continue
        plate = _top_plate(_plate(cache, [d]))
        over = [(k, p) for k, p in enumerate(_pieces(d.hard_deck))
                if p.intersection(f.footprint).area >= on * p.area]
        # a trench plate may tilt across the bores (MEASURED YBBN
        # ``YBBN_Tunnel_001a``: its tops 1.46 / 2.47 at its two sides): it
        # GRADES (below), so only its height over the floor is asked
        if not over or not all(_spans(f, p, plate, zero, law, math.inf) for _k, p in over):
            notes.append(f"{f.id}: {pid}'s plates do not all span the cut: no deck")
            continue
        (u, _l, _s) = rectangle_axes(unary_union([p for _k, p in over]))
        thick = _thickness(cache, [d]) or 0.0
        for k, piece in over:
            sa, sb = side_stations(piece, u, step)
            reach, top = max(2.0 * step, 3.0), _top(plate, piece)
            ta, tb = _top_at(plate, sa, reach, top), _top_at(plate, sb, reach, top)
            routes = _routes_across(airport, piece)
            fam, cap = ("taxi", taxi_cap) if routes else ("road", road_cap)
            ma = [sum(q[i] for q in sa) / len(sa) for i in (0, 1)]
            mb = [sum(q[i] for q in sb) / len(sb) for i in (0, 1)]
            run = math.hypot(mb[0] - ma[0], mb[1] - ma[1])
            graded = cap        # every plate rests on its end-line ground (12-09f)
            riders = _row_riders(piece, d, zero, objects, msl, frame, cache, law)
            row_riders.update(riders)
            got.append(FloorDeck(f"{pid}#{k}", pid, d.path, tuple(piece.exterior.coords[:-1]),
                                 sa, sb, ta, tb, graded, tuple(riders), thick))
            notes.append(f"{f.id}: deck plate {pid}#{k} {d.path.rsplit('/', 1)[-1]} "
                         f"{piece.area:.0f} m2, its end lines its sides along the bores, "
                         f"carrying a {fam} ({len(routes)} route(s) across): authored tops "
                         f"{ta:+.2f} / {tb:+.2f} over {run:.1f} m"
                         + f", GRADED at the {fam} cap {cap:g} (RULINGS 2026-12-09f)"
                         + (f"; {len(riders)} row(s) ride it" if riders else ""))
    if not got:
        return f, notes
    decked = {g.object_id for g in got}
    path_of = {o.id: o.path for o in objects or () if o.id in row_riders}
    seats = tuple(s for s in f.seats if s[0] not in decked) + tuple(
        (rid, path_of[rid], z) for rid, z in row_riders.items())
    riders = tuple(s[0] for s in seats)
    return _dc.replace(f, decks=tuple(got), riders=riders, seats=seats), notes


def _top_plate(plate) -> list[tuple[float, float, float]]:
    """The plate's TOP: per plan column (vertices within a decimetre) its
    highest vertex -- a slab's side faces drop to its underside (MEASURED
    YBBN ``YBBN_Tunnel_001a``: 1.0 m), never part of the deck's top."""
    cols: dict[tuple[int, int], tuple[float, float, float]] = {}
    for x, y, t in plate:
        k = (int(round(x * 10.0)), int(round(y * 10.0)))
        if k not in cols or t > cols[k][2]:
            cols[k] = (x, y, t)
    return list(cols.values())


def _row_riders(piece, d, zero: float, objects, msl, frame, cache, law) -> dict[str, float]:
    """#2396 E2 (RULINGS 2026-12-08n, "supported pieces move with their
    support"), each with its zero in the frame: the separate ``OBJECT_MSL``
    placements whose anchor stands over ``piece`` (within
    :data:`RIDER_REACH_M`) and whose authored zero is the piece's authored
    top there within ``[rebake] elevated_base_m`` (the deck-rider contact
    ``frame_riders`` reads), whose geometry the pack carries (a stock row is
    ``placement_write.deck_riders_of_pack``'s).
    MEASURED YBBN: eight crash barriers along the plates' gap-facing
    edges, authored 4.50 against the plate top 4.59 under their anchors.
    And every row laid on the ground ON the piece: our ground there is the
    trench's floor, its author's the deck (YBBN: six lamps, each 8 m over
    its own origin, between the barriers)."""
    from ..airport.below_grade_witness import zero_of
    reach = piece.buffer(RIDER_REACH_M)
    contact = float(law.tables.structures.rebake.elevated_base_m)
    x0, y0, x1, y1 = reach.bounds
    faces = None
    out = {}
    for o in objects or ():
        if (o.id in frame or not (x0 <= o.xy[0] <= x1 and y0 <= o.xy[1] <= y1)
                or not reach.contains(shapely.Point(o.xy))):
            continue
        laid = getattr(o, "kind", "") in ("OBJECT", "OBJECT_AGL")
        if (not piece.contains(shapely.Point(o.xy)) if laid else
                o.id not in msl or not o.resolved or cache.geometry(o.resolved) is None):
            continue
        faces = _deck_faces(cache, d) if faces is None else faces
        top = _deck_top_at(faces, *o.xy)
        if top is None:
            continue
        z = zero + top + float(o.agl_m) if laid else zero_of(o, msl)
        if abs(z - (zero + top)) <= contact:
            out[o.id] = z
    return dict(sorted(out.items()))


def _deck_faces(cache, d):
    """``(n, 3, 3)`` the deck placement's hard-deck triangles in the frame,
    z its authored y."""
    import numpy as np

    from ..airport.obj8 import _to_frame
    g = cache.geometry(d.resolved) if d.resolved else None
    tri = np.asarray(g.hard_deck if g is not None else (), int).reshape(-1, 3)
    out = []
    for t in tri:
        out.append([(*_to_frame(d.xy, d.heading_deg, float(g.vertices[i][0]),
                                float(g.vertices[i][2])), float(g.vertices[i][1])) for i in t])
    return np.asarray(out, float).reshape(-1, 3, 3)


def _deck_top_at(faces, x: float, y: float) -> "float | None":
    """The highest hard-deck face over ``(x, y)`` (its authored y), or ``None``."""
    from ..geom.lowest_face import every_z_at
    zs = every_z_at(faces, [x], [y], edge_m=RIDER_REACH_M)[0]
    return float(zs.max()) if len(zs) else None

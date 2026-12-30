"""THE FREE BRIDGE'S READ (#2065; spec ``2065-bridge-class-A1.md`` §A4
S1 / S2 / S4): the thin ``planar`` caller of the positive witness
(``airport/bridge_witness``), like ``planar/deck_stack_attach``.

* PACK STAGE (:func:`attach_free_bridges`, after ``attach_deck_stacks``):
  every frame (``deck_bridge._frames``: one anchor, one heading) holding a
  ``flag`` / ``signature`` deck is read W1-W7 + W4b; a deck of a deck stack,
  a plate with apt.dat pavement or a runway on it (``deck_stack._Airside``:
  class A's witness) and an all-deck frame (22d / 22p keep it,
  ``placement_family.frame_is_bridge``, or a deck and the structure riding
  it, ``deck_riders``) are read as KEPT bridges.  W1 reads ``highway`` /
  ``railway`` routes and the airport's own apt.dat ground routes
  (``airport/ground_route_ways``, #2062 R3b E: over a ``flag`` deck their
  bridge stretch is the part inside its plate).  The decks the classifier calls ``free_bridge``
  (``airport/bridge_class``) become ``Airport.free_bridges``, one
  :class:`~..model.free_bridge.FreeBridge` per group of touching decks.
  A deck no mapped way carries is a KEPT candidate by its join (#2090 B2,
  all-deck frames) or, in any frame, by its CROSSING (#1718 B1,
  :func:`_overpass_witness`: a road beneath at the overpass clearance and
  the stub witnesses on its own axis; the planar overpass read seats it).
* PLANAR STAGE (:func:`admitted`): the readers ahead of a free bridge in the
  class order that only the planar stage holds take theirs first — a frame
  holding a pack object cut (10-26d), a frame of a hard-deck bridge
  (``PlanarMap.decks``, class A) — and a frame with a body beside a
  building is refused (22n, ``deck_bridge._beside_a_building``, W6's
  building half, which reads the classification): ONE test per bridge
  against the UNION of the rings of every free deck of its frame (A2).
  R3 mints free stacks from ``PlanarMap.free_bridges`` (admitted), never
  ``Airport.free_bridges``.  ``planar/overpass_deck``
  then takes the kept decks as ``taken`` (S4).
* PUBLICATION (``model/free_bridge.published``): each kept deck's route
  ends in ``(lat, lon)`` for the rebake plan (``pipeline/rebake_inputs``).

One note per deck read or refused, with the witness that decided it.
Nothing here names a pack, a resource or an airport.
"""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t

from shapely.geometry import Polygon
from shapely.ops import unary_union

from ..model.free_bridge import FREE_PREFIX, OVERPASS_PREFIX, FreeBridge, FreeDeck, FreeEnd

__all__ = ["bridges_of", "admitted", "plated",
           "planar_stacks"]


def _ring(o) -> Polygon:
    from ..airport.rebake_plan import _deck_ring_xy
    p = Polygon(_deck_ring_xy(o))
    if not p.is_valid:
        p = p.buffer(0)
    if p.geom_type != "Polygon":
        p = max(getattr(p, "geoms", [p]), key=lambda g: g.area)
    return p


def _name(o) -> str:
    return f"{o.id} {str(o.path).rsplit('/', 1)[-1]}"


def _end(e) -> FreeEnd:
    line = tuple((float(x), float(y)) for x, y in (e.line or (e.point,)))
    return FreeEnd(line, float(e.top), (float(e.out[0]), float(e.out[1])), bool(e.land),
                   0.0 if math.isnan(e.run_on) else float(e.run_on))


def bridges_of(rings: _t.Mapping[str, Polygon], witnesses: _t.Mapping[str, _t.Any],
               free: _t.Collection[str], members: _t.Sequence[str], touch_m: float
               ) -> tuple[FreeBridge, ...]:
    """The free decks ``free`` of one frame (their ``rings`` and
    ``witnesses``) as bridges: decks whose rings come within ``touch_m``,
    transitively, are ONE bridge (22o); ``members`` every placement of the
    frame."""
    ids = sorted(free)
    root = {k: k for k in ids}

    def find(k: str) -> str:
        while root[k] != k:
            root[k] = root[root[k]]
            k = root[k]
        return k
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if rings[a].distance(rings[b]) <= touch_m:
                root[find(b)] = find(a)
    groups: dict[str, list[str]] = {}
    for k in ids:
        groups.setdefault(find(k), []).append(k)
    out = []
    for g in groups.values():
        decks = []
        for k in g:
            w = witnesses[k]
            decks.append(FreeDeck(k, tuple((float(x), float(y))
                                           for x, y in rings[k].exterior.coords[:-1]),
                                  tuple(int(x) for x in (w.route.ways if w.route else ())),
                                  tuple(_end(e) for e in w.ends), str(w.joined or "")))
        out.append(FreeBridge(FREE_PREFIX + g[0], tuple(members), tuple(decks)))
    return tuple(out)


@_dc.dataclass(frozen=True)
class _Frame:
    """A frame as ``frame_is_bridge`` reads a plan unit (its members)."""

    members: tuple = ()


def _bridge_frame(frame, cache) -> bool:
    """Does the object stage seat this frame as ONE bridge on its deck's own
    datum: every member a deck (``placement_family.frame_is_bridge``) or a
    deck and the structure riding it (``deck_riders.objects_ride``, #2086)?"""
    from ..airport.deck_riders import objects_ride
    from ..airport.placement_family import frame_is_bridge
    return frame_is_bridge(_Frame(tuple(frame))) or objects_ride(
        frame, [str(getattr(o, "deck_kind", "") or "") for o in frame], cache)


def admitted(bridges: _t.Sequence[FreeBridge], objects, classification, airport,
             decks=(), cut_objects=()) -> tuple[tuple[FreeBridge, ...], list[str]]:
    """``(the free bridges no earlier planar reader takes, notes)`` (module
    doc, planar stage): ``decks`` the hard-deck bridges read
    (``DeckBridge.members``), ``cut_objects`` every pack object cut's
    placement ids."""
    if not bridges:
        return (), []
    from .deck_bridge import CellRoles, _beside_a_building
    roles = CellRoles(classification, airport) if classification is not None else None
    hard = {str(m) for db in decks or () for m in (*db.members, db.object_id)}
    cut = {str(o) for o in cut_objects or ()}
    by_id = {str(o.id): o for o in objects or ()}
    # 22n reads the UNION of every free deck's ring of a frame (A2): in a
    # bridge of several decks each deck's bodies stand "outside" the others
    frame_rings: dict[frozenset, list] = {}
    for fb in bridges:
        frame_rings.setdefault(frozenset(fb.members), []).extend(
            Polygon(d.ring) for d in fb.decks)
    out, notes = [], []
    for fb in bridges:
        mem = set(fb.members)
        why = ""
        if mem & cut:
            why = "its frame holds a pack object cut (10-26d): cut_deck"
        elif mem & hard:
            why = "its frame is a hard-deck bridge's (class A): airside_hard_deck"
        elif roles is not None:
            frame = [by_id[m] for m in fb.members if m in by_id]
            if _beside_a_building(frame, unary_union(frame_rings[frozenset(fb.members)]),
                                  roles):
                why = "W6 free frame: a body stands beside a building (22n): attached_bridge"
        if why:
            notes.append(f"{fb.id}: not a free bridge -- {why}")
            continue
        out.append(fb)
        notes.append(f"{fb.id}: a free bridge of {len(fb.decks)} deck(s) "
                     f"{list(fb.deck_ids())}; its zero at its land ends (RULINGS 2026-10-22m)")
    return tuple(out), notes


def plated(bridges: _t.Sequence[FreeBridge], basins=(), objects=()
           ) -> tuple[tuple[FreeBridge, ...], list[str]]:
    """``(the free bridges no deck of which carries a split-level or walled
    plate, notes)`` (#2065 A3 rule 1: A1's ``plated_deck``, OTHH B05 — listed,
    nothing built, owner Q3 (a); its plate's reader seats it).  Its stack,
    if it had one, is dropped by :func:`planar_stacks`."""
    if not bridges:
        return (), []
    split = {str(m) for b in basins or () if getattr(b, "kind", "") == "split_level"
             for m in (*getattr(b, "member_ids", ()), getattr(b, "witness_id", ""))}
    walled = {str(o.id) for o in objects or () if getattr(o, "walled_plate", None) is not None}
    out, notes = [], []
    for fb in bridges:
        hit = sorted(set(fb.deck_ids()) & (split | walled))
        if hit:
            notes.append(f"{fb.id}: plated_deck {hit} (split-level / walled plate) — listed, "
                         "nothing graded (owner Q3 (a))")
            continue
        out.append(fb)
    return tuple(out), notes


def planar_stacks(stacks, free: _t.Sequence[FreeBridge], overpasses: _t.Collection[str] = (),
                  candidates=(), carried: "_t.Mapping[str, tuple[str, ...]] | None" = None
                  ) -> tuple[tuple, list[str]]:
    """``(the free / kept stacks the planar stage keeps, notes)`` (#2065 A3
    C2 N2, rule 3): a FREE stack only of a bridge in ``free`` (admitted, no
    plated deck); a stack with no graded end is dropped.  A free bridge whose
    stack is dropped here is noted ``free_stack_refused_at_planar``.  A
    graded end's path entering a lot piece is graded like any other (owner
    2026-11-14T18:12Z drops RULINGS 2026-11-14f (4)'s hold: only a standing
    face read at the pack stage holds an end, ``airport/bridge_end_state``).
    A stack KEPT BY ITS CROSSING (#1718 B3) stands only where the planar
    overpass read seats its deck (``overpasses``: the road overpasses'
    placement ids): its zero is that seat.

    #2062 R5 E′2: a KEPT stack -- minted, or one of the pack stage's
    ``candidates`` (``Airport.kept_candidates``) -- whose deck a ramp
    carries a stop under (``carried``: deck object id -> the tunnel ids,
    ``Tunnel.carried``) is kept OVER THE FLOOR (``DeckStack.over_floor``),
    graded end or not."""
    from ..model.deck_stack import FREE, KEPT, TRENCH
    ok = {str(fb.id) for fb in free}
    seated = {str(o) for o in overpasses}
    carried = dict(carried or {})
    out, notes = [], []
    minted = {st.id for st in stacks}
    for st in (*stacks, *(c for c in candidates or () if c.id not in minted)):
        if st.kind == TRENCH:
            continue
        over = tuple(sorted({t for d in st.decks for t in carried.get(str(d.object_id), ())}))
        if st.kind == KEPT and over:
            out.append(_dc.replace(st, over_floor=over))
            notes.append(f"{st.id}: kept over the floor of {list(over)} (#2062 R5 E′2): "
                         f"rows its {[e.side + ' ' + e.state for e in st.ends]} ends")
            continue
        if st.id not in minted:
            continue
        if st.bridge.startswith(OVERPASS_PREFIX) \
                and st.bridge[len(OVERPASS_PREFIX):] not in seated:
            notes.append(f"{st.id}: kept by its crossing, but the planar stage reads no road "
                         "overpass of its deck — no stack (#1718 B3)")
            continue
        if st.kind == FREE and st.bridge not in ok:
            notes.append(f"{st.id}: free_stack_refused_at_planar (its bridge was not admitted "
                         "or carries a plate)")
            continue
        if not st.graded_ends() and not getattr(st, "datum_group", ""):
            notes.append(f"{st.id}: no GRADED end at the planar stage — no stack"
                         + ("; free_stack_refused_at_planar" if st.kind == FREE else ""))
            continue
        out.append(st)
    return tuple(out), notes

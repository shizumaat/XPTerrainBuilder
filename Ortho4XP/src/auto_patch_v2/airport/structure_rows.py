"""THE STRUCTURE ROWS IN THE OUTLINE GROUPS (owner RULINGS 2026-12-18a; spec
``docs/specs/bridge-group-seat-spec-20261218.md`` B1-B4): one authority per
row, read once where the planar stage publishes its seats
(``pipeline/rebake_inputs``) and carried on the published group records.

* B1 A STRUCTURE ROW is a row a structure reader ADMITTED with a seat: a
  plate of a bridge kind (:data:`BRIDGE_PLATES`), a published free or kept
  deck, or a member of such a bridge's record (the frame the chain seats
  with it) -- kind ``bridge``; a portal's cut plate or a portal floor seat
  -- kind ``pit``.  Never a deck signature, never ``elevated_deck``.
* B3 In a group with a non-structure row a structure row is FREE-STANDING
  when the bridge code read its ends and every one is a land end
  (:data:`LAND_ENDS`), or it is a taxiway deck plate (airside is king);
  any other is ATTACHED: it stays rigid with its group, as written today.
* B2 A ``building`` group whose every row is a structure row and none of
  them ATTACHED anywhere takes the structure's class (``bridge`` /
  ``pit``): no group zero; the per-body chain seats each row by its rule.
* B4 A FREE-STANDING row's member in a mixed group takes the relation
  :data:`FREE_RELATION`: G4 routes it to the chain (``group_write._route``)
  and every other row of the group stays as written.
* A RETAINING WALL's row (``retaining_seat``'s plate: its retained line on
  the ground it holds back) is kind ``pit`` and always free-standing: no
  group moves it (``docs/specs/retaining-wall-seat-spec-20261219.md`` §3 O).

Nothing here names an airport, a pack or a resource; no threshold."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

__all__ = ["BRIDGE_PLATES", "LAND_ENDS", "FREE_RELATION", "TAXIWAY_DECK", "kinds", "free_standing",
           "apply", "free_rows", "owned_rows", "bridge_pids", "row_pids",
           "hold_kept"]

#: the plate kinds a bridge reader publishes (``rebake_inputs`` deck,
#: overpass and edge plates, ``cut_portal_seat`` cut bridge, ``free_bridge``)
BRIDGE_PLATES = frozenset({"deck", "overpass", "edge", "cut_bridge", "free"})
#: the plate kinds of a tunnel's mouth: a portal in a cut
#: (``cut_portal_seat.PORTAL_PLATE``) and a hung wedge wall flush with the
#: airside over it (``hung_wall_seat.WALL_TOP_PLATE``); a retaining wall
#: (``retaining_seat.RETAINING_PLATE``)
_PIT_PLATES = frozenset({"portal_cut", "wall_top", "retaining"})
#: the taxiway bridge's plate (``rebake_inputs.DECK_PLATE``): the frame of an
#: airside hard-deck bridge, every row of it
TAXIWAY_DECK = "deck"
#: always free-standing: the taxiway bridge's plate and a retaining wall's
_FREE_PLATES = frozenset({TAXIWAY_DECK, "retaining"})
from ..model.deck_stack import LAND_ENDS  # noqa: E402  (B3's land ends, one reading)
#: a free-standing structure row's relation in a mixed group (B4)
FREE_RELATION = "structure"


def _plate_kind(v: _t.Any) -> str:
    return str(v[3]) if isinstance(v, (tuple, list)) and len(v) > 3 else ""


def kinds(plates: _t.Mapping, free_decks: _t.Iterable, authored: _t.Iterable,
          bridges: _t.Iterable = (), pit_seats: _t.Collection[str] = ()) -> dict[str, str]:
    """B1: ``row -> "bridge" | "pit"`` of every structure row.  ``bridges``:
    the free and kept bridge records (``members``, ``deck_ids()``) whose
    decks ``free_decks`` publishes; ``pit_seats``: the authored seats of a
    portal's floor and an entrance's face (``terrain_shaped.PORTAL_SEAT``,
    ``ENTRANCE_SEAT``).  A trench object's floor is not one: its frame is
    already the chain's (``group_write`` ``chain_frame``)."""
    out: dict[str, str] = {}
    for oid, v in plates.items():
        k = _plate_kind(v)
        if k in BRIDGE_PLATES:
            out[str(oid)] = "bridge"
        elif k in _PIT_PLATES:
            out.setdefault(str(oid), "pit")
    pub = {str(k) for k in free_decks}
    out.update(dict.fromkeys(pub, "bridge"))
    for fb in bridges:
        if pub & {str(i) for i in fb.deck_ids()}:
            out.update(dict.fromkeys((str(m) for m in getattr(fb, "members", ()) or ()),
                                     "bridge"))
    for r in authored:
        if r.get("seat") in pit_seats:
            out.setdefault(str(r.get("id")), "pit")
    return out


def free_standing(plates: _t.Mapping, stacks: _t.Iterable) -> frozenset[str]:
    """B3: the rows of every free or kept bridge stack whose every end the
    bridge code read is a land end (a stub listed past every road is not),
    and every taxiway deck and retaining wall plate.  A row whose ends nobody read is not
    proven free-standing."""
    out = {str(k) for k, v in plates.items() if _plate_kind(v) in _FREE_PLATES}
    for st in stacks:
        if getattr(st, "free_standing", False):
            out |= {str(m[0] if isinstance(m, (tuple, list)) else m)
                    for m in getattr(st, "members", ()) or ()}
            out |= {str(d.object_id) for d in getattr(st, "decks", ()) or ()}
    return frozenset(out)


def apply(records: _t.Sequence, structure: _t.Mapping[str, str],
          free: frozenset[str]) -> tuple[tuple, dict[int, str], tuple[str, ...]]:
    """B2/B4 over the pack stage's group records: ``(records, {gid: new
    class}, free-standing rows routed out of a mixed group)``.  A row read
    ATTACHED in any mixed group keeps every group it stands in as today
    (one authority per row)."""
    mixed = [r for r in records if r.cls == "building"
             and any(str(x) not in structure for x in r.rows)
             and any(str(x) in structure for x in r.rows)]
    mixed_ids = {id(r) for r in mixed}
    attached = {str(x) for r in mixed for x in r.rows
                if str(x) in structure and str(x) not in free}
    classes: dict[int, str] = {}
    routed: set[str] = set()
    out = []
    for r in records:
        rows = {str(x) for x in r.rows}
        if r.cls == "building" and rows and rows <= set(structure) and not rows & attached:
            classes[int(r.gid)] = ("bridge" if any(structure[x] == "bridge" for x in rows)
                                   else "pit")
            out.append(_dc.replace(r, cls=classes[int(r.gid)]))
            continue
        if id(r) in mixed_ids:
            mem = tuple(_dc.replace(m, relation=FREE_RELATION)
                        if str(m.row) in structure and str(m.row) in free else m
                        for m in r.members)
            routed |= {str(m.row) for m in mem if m.relation == FREE_RELATION}
            r = _dc.replace(r, members=mem)
        out.append(r)
    return tuple(out), classes, tuple(sorted(routed))


def free_rows(records: _t.Iterable) -> frozenset[str]:
    """The rows B4 routed out of their mixed group (the published records'
    :data:`FREE_RELATION` members): G4 leaves them to the chain, and the
    chain seats them by their own class, never by that group's zero.
    ``records``: the group records, or their published mappings."""
    def get(o: _t.Any, k: str) -> _t.Any:
        return o.get(k) if isinstance(o, _t.Mapping) else getattr(o, k)
    return frozenset(str(get(m, "row")) for r in records for m in get(r, "members") or ()
                     if get(m, "relation") == FREE_RELATION)


def owned_rows(records: _t.Iterable, seats: _t.Iterable) -> "dict[str, float | None]":
    """THE ROWS A GROUP'S ZERO DOES NOT WRITE (one authority per row), the
    one definition ``group_write._route`` chains by and G3
    (``group_integrity``) reads: a pack cut's frame row at the zero its
    ground was cut to (``terrain_shaped.FRAME_SEAT`` of the plan's
    ``authored_seats``), and a free-standing structure row (B4), the bridge
    code's own (``None``)."""
    from .terrain_shaped import frame_zeros
    return {**dict.fromkeys(free_rows(records)), **frame_zeros(seats or ())}


def bridge_pids(airport: _t.Any, planar: _t.Any = None) -> frozenset[int]:
    """B1 before the rebake inputs (B5's follower clause, census rows 2, 3
    and 5): the part ids of every row of a bridge a reader admitted -- the
    free and kept bridge records' members and decks, and with the planar
    map every hard-deck bridge's frame (``DeckBridge.members``) -- and of
    every retaining wall family (``Airport.wall_rows``).  Never a group's
    root, never a contact of its group's seat: the bridge code, or the
    wall's plate, seats them (one authority per row)."""
    rows = {str(m) for fb in (*(getattr(airport, "free_bridges", ()) or ()),
                              *(getattr(airport, "kept_bridges", ()) or ()))
            for m in (*(getattr(fb, "members", ()) or ()), *fb.deck_ids())}
    rows |= {str(m) for d in getattr(planar, "decks", ()) or ()
             for m in (d.object_id, *(getattr(d, "members", ()) or ()))}
    return row_pids(airport, rows | getattr(airport, "wall_rows", frozenset()))


def row_pids(airport: _t.Any, rows: _t.Collection[str]) -> frozenset[int]:
    """The part ids of the placement ``rows``."""
    part = getattr(airport, "partition", None)
    if not rows or part is None:
        return frozenset()
    mo = getattr(part, "member_object", None) or {}
    return frozenset(int(p.pid) for ui, u in enumerate(part.units)
                     for mi, m in enumerate(u.members)
                     if str(mo.get((ui, mi), (m.id,))[0]) in rows for p in m.parts)


def hold_kept(free_decks: _t.Mapping[str, dict], records: _t.Iterable) -> dict[str, dict]:
    """B4: ``free_decks`` with each KEPT deck routed out of its mixed group
    (:func:`free_rows`) held at its published zero: every route end flagged
    as graded (``rebake_plan.with_kept``), so the object stage reads the
    predicted seat, never the ground the group's pad left at its end line
    (KATL Bridge1, the pad 0.95 m under its kept zero)."""
    out = dict(free_decks)
    for oid in free_rows(records):
        rec = out.get(oid)
        if (rec and rec.get("mode") == "kept" and rec.get("route_mids")
                and rec.get("zero") is not None):
            out[oid] = {**rec, "graded": list(rec["route_mids"])}
    return out

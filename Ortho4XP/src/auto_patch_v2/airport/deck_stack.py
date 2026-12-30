"""THE DECK STACK, DERIVED ONCE (#1971; spec ``interchange-levels-20261113.md``
§3; record ``model/deck_stack``).

A pack may build an interchange from objects standing over one another: a
trench whose walls rise from its floor (``airport/stack_walls``), a road
deck over it, another over that.  Read alone, each object is wrong (the
walls become pads, the lower deck's zero sits on the road it carries, that
road is graded across the trench).  Read as ONE stack:

* LEVEL 0 is the floor between the walls; LEVELS 1..N the members' hard
  decks spanning it, by their plate's height (two within ``[bridge]
  clearance_minimum_m`` are one level);
* MEMBERS are the walls and every ``OBJECT`` placement standing on the floor
  at the walls' own AGL — the author stood them on that floor, so the stack
  has ONE zero, read off every deck end line as a bridge's is (RULINGS
  2026-10-30a; ``deck_anchor.derive``'s mean of ground less top, the ground
  one ``abutment_sample_step_m`` outside the deck, never under it);
* the TERRAIN is the lowest level only: the floor (``floor_level``) through
  under every deck, run out along the under-way at its own law
  (``geom/ramp_profile``); a road a deck carries is a mapped bridge between
  the deck's end lines (``airport/deck_carry.bridge_stretches``).

The stack is published in records the passes already read: the floor is an
``ObjectFloor`` (:func:`stack_floors`), the members' pads leave through
``Airport.stack_shade``.  Nothing here names a pack, a resource or an
airport; every number is a law-table value.
"""
from __future__ import annotations

import typing as _t

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

from ..model.deck_stack import TRENCH, DeckStack
from . import obj8 as _obj8
from .deck_ends import ring_polygon

__all__ = ["stack_floors"]

XY = tuple[float, float]


def _plate_tris(o, cache, piece: Polygon) -> np.ndarray:
    """The deck plate's triangles over ``piece`` as ``(n, 3, 3)`` frame x,
    y, authored y."""
    g = cache.geometry(o.resolved) if o.resolved else None
    if g is None:
        return np.zeros((0, 3, 3))
    tri = g.hard_deck
    v = np.asarray(g.vertices[:, :3], float)
    out = []
    near = piece.buffer(0.5)
    for t in tri:
        pts = [(*_obj8._to_frame(o.xy, o.heading_deg, v[i, 0], v[i, 2]), v[i, 1]) for i in t]
        c = Point(sum(p[0] for p in pts) / 3.0, sum(p[1] for p in pts) / 3.0)
        if near.contains(c):
            out.append(pts)
    return np.asarray(out, float).reshape(-1, 3, 3)


def _faces(ring: tuple[XY, ...], z0: float, z1: float) -> list:
    """The strip's triangles (a ``[left.., ..right]`` station ring), the
    level linear along its stations from ``z0`` to ``z1``."""
    n = len(ring) // 2
    left, right = ring[:n], tuple(reversed(ring[n:]))
    out = []
    for i in range(n - 1):
        za = z0 + (z1 - z0) * i / max(1, n - 1)
        zb = z0 + (z1 - z0) * (i + 1) / max(1, n - 1)
        la, lb, ra, rb = (*left[i], za), (*left[i + 1], zb), (*right[i], za), (*right[i + 1], zb)
        out += [(la, lb, rb), (la, rb, ra)]
    return out


def stack_floors(stacks: _t.Sequence[DeckStack], taken: _t.Iterable[str] = ()
                 ) -> tuple[list, list[str]]:
    """``(ObjectFloor per stack, notes)`` (§3.8): the floor and its
    run-outs as ONE object floor — id ``object_floor:<stack id>``, the
    walls its object, the other members its covers, every member seated
    whole at the stack's zero.  A stack whose member an earlier floor
    reader claimed is left out, with a note."""
    from .object_floor import ObjectFloor
    taken = {str(t) for t in taken}
    out, notes = [], []
    for st in stacks:
        if st.kind != TRENCH:
            continue                    # #2065 A3: a free / kept stack has no floor
        clash = sorted(pid for pid, _r in st.members if pid in taken)
        if clash:
            notes.append(f"{st.id}: member(s) {', '.join(clash)} already a floor's — not cut")
            continue
        fz = st.floor_z
        faces = _faces(st.floor, fz, fz)
        polys = [ring_polygon(st.floor)]
        for ring, z0, z1 in st.runouts:
            faces += _faces(ring, z0, z1)
            polys.append(ring_polygon(ring))
        foot = unary_union([p for p in polys if p is not None])
        if foot.is_empty or not faces:
            notes.append(f"{st.id}: an empty floor — not cut")
            continue
        out.append(ObjectFloor(
            st.floor_ref, st.walls_id, st.walls_resource,
            tuple(pid for pid, _r in st.members if pid != st.walls_id),
            float(st.zero_z), float(fz), foot, np.asarray(faces, float),
            notes=st.notes, seats=tuple((pid, res, float(st.zero_z)) for pid, res in st.members),
            kind="floor", decks=(), clearance_m=0.0))
    return out, notes

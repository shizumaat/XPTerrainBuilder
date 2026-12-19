"""THE ROWS G4 WROTE, AS THE DECK WARP READS A STATION (#2447; RULINGS
2026-12-17b (J), guideway spec rule J "a span's end is the object stage's
group holding the part the verdict names it by").

G4 (``group_write``) writes a rigid group's rows before the per-body chain
(``placement_plan.build_splits``) sees the plan, and the chain is handed
the plan WITHOUT those members (``group_write.rest_of``).  The deck warp
(``deck_profile.warp_decks``) read the chain's bodies only, so a guideway
station G4 wrote -- a whole station building seated on its group's zero --
held no piece, and the span's end named by it gave no node.

:func:`seats` reads every row G4 wrote -- a row seat or an on-ground row
(``GroupWrite.frames``) and a cut row (``GroupWrite.splits``) -- as
``(unit, member, zero, parts)`` per body: the file origin's MSL height the
row is written at and the member's parts the body holds.
:func:`pieces` makes them ``deck_profile._Piece`` records keyed ``(-1, n)``:
READ-ONLY -- a station's seat a span's end reads (``connector_warp.
_end_nodes``), never a body the warp moves.

Nothing here names an airport, a pack or a resource.
"""
from __future__ import annotations

import types as _ty
import typing as _t

__all__ = ["seats", "pieces"]


def seats(plan: _t.Any, gw: _t.Any) -> tuple:
    """``((unit, member, zero, parts), ...)``: each body of each row G4
    wrote (module doc), over ``plan``'s members (the full rebake plan)."""
    from .dsf import row_of
    if gw is None:
        return ()
    by_row: dict[int, tuple] = {}
    for u in getattr(plan, "units", ()) or ():
        for m in u.members:
            tile, idx = row_of(m.id)
            if tile is None and idx is not None:
                by_row[idx] = (u, m)
    out = []
    for rec in tuple(getattr(gw, "frames", ()) or ()) + tuple(getattr(gw, "splits", ()) or ()):
        um = by_row.get(int(rec.placement.index))
        if um is None:
            continue
        u, m = um
        by_comp = {int(p.comp): p for p in m.parts}
        for b in rec.bodies:
            if b.surface_z is None:
                continue
            ps = [by_comp[c] for c in b.components if c in by_comp]
            if ps:
                out.append((u, m, float(b.surface_z) - float(b.y_zero), ps))
    return tuple(out)


def pieces(rows: _t.Sequence[tuple], walled_m: float) -> list:
    """``deck_profile._Piece`` per row body of :func:`seats`, keyed
    ``(-1, n)`` (read-only: never a member of a warp group)."""
    from .deck_profile import _Piece
    out = []
    for n, (u, m, zero, ps) in enumerate(rows):
        body = _ty.SimpleNamespace(body_class="building", merged_into="", body_id=f"g4:{n}",
                                   anchor=_ty.SimpleNamespace(reason="G4"), feet=())
        out.append(_Piece((-1, n), str(u.id), str(m.resource), float(zero), list(ps), False,
                          any(float(p.height_m) >= walled_m and not p.line for p in ps),
                          body, m, (round(float(u.anchor[0]), 7), round(float(u.anchor[1]), 7),
                                    float(getattr(u, "agl_m", 0.0) or 0.0))))
    return out

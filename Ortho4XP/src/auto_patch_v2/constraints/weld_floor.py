"""THE WELD PROJECTION: a frontage weld the solve left a few centimetres off
its datum takes the datum (spec §57 (3) (ii-c)).

The solve holds a hard row within its tolerance and cannot certify more
(``[design] polish_rounds_max``: the residual is the solve's, not the
law's), so a weld can stand a few centimetres off its datum.  A weld row
governs ONE contact against a datum column stage 1 has solved, so its
feasible set is a point and the projection onto it is an assignment — the
zone projection's own argument (RULINGS 2026-09-12ag).  Every weld off its
datum by more than the tolerance and at most ``[design] seal_max_m`` (the
measured residual class) takes the datum and is recorded with its move.  A
runway-family or pinned contact and a contact two blocks hold are left as
the solve gave them.  A weld off by MORE — the feasibility LP released it —
is never sealed: it is the step the build lists.

THE OVER-CAP WELD IS RETIRED (owner RULINGS 2026-12-18e (1), retiring
2026-10-08d (2) "allow the pavement ... to exceed its cap to weld to it"):
the slope limits hold everywhere; no pavement row is widened for a pad.

The census reads the sealed moves back (``platforms[].weld_widened`` — each
contact's coordinates and move; ``tools/check_grade.py``
``weld_widened_nodes``).
"""
from __future__ import annotations

import typing as _t

__all__ = ["seal_welds"]

def seal_welds(welds: _t.Iterable[tuple[int, int, str]], levels: dict, z: _t.Any,
               max_m: float, tol_m: float, skip: _t.AbstractSet[int] = frozenset()
               ) -> dict[int, tuple[str, float]]:
    """THE WELD PROJECTION (module docstring): every ``(contact, datum
    column, block)`` of ``welds`` whose contact stands off its datum by more
    than ``tol_m`` and at most ``max_m`` (``[design] seal_max_m`` — the
    solver's residual class) takes the datum's level, in ``levels`` and in
    ``z``; ``{contact: (block, move)}``.  A contact of ``skip`` (a
    runway-family vertex, a pinned one), one held by two datum columns, or
    one whose column or datum stage 1 did not level is left alone — and so
    is one off by MORE than ``max_m`` (the step the build lists)."""
    out: dict[int, tuple[str, float]] = {}
    for c, (pref, move) in _weld_moves(welds, levels, skip).items():
        if tol_m < abs(move) <= max_m + 1e-9:
            levels[c] = levels[c] + move
            if z is not None:
                z[c] = float(levels[c])
            out[c] = (pref, move)
    return out


def _weld_moves(welds, levels, skip) -> dict[int, tuple[str, float]]:
    """``{contact: (block, datum - contact)}`` over the welds a projection
    may read: one datum column, both levelled, not in ``skip``."""
    by_c: dict[int, set] = {}
    for c, dv, _p in welds:
        by_c.setdefault(int(c), set()).add(int(dv))
    out: dict[int, tuple[str, float]] = {}
    for c, dv, pref in welds:
        c, dv = int(c), int(dv)
        if c in skip or c in out or len(by_c[c]) != 1 or c not in levels or dv not in levels:
            continue
        out[c] = (pref, float(levels[dv]) - float(levels[c]))
    return out

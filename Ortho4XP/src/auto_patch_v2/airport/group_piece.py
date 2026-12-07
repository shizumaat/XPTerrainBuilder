"""PIECES OF A ROW, IN THE AIR, AND THEIR CARRIER (review
``docs/specs/beta12-r2-review-20261207.md`` §4 rule 0, M2a/M2b; owner
RULINGS 2026-11-13y (4)/(5), 2026-12-02a, owner 2026-12-07T20:08Z "split
only if not connected and need their group for seating").

A row's MAIN BODY is the non-excepted group holding most of its parts.  A
PIECE is a group record holding a row whose main body is another group,
and the main body of no row another group holds (a sign, a light, a facade
fin of a terminal's row parted from its main body by a gap: the review's
single-row piece, and its KMCI g57346, one part of the terminal's row and
one of a row of its own).

A piece is IN THE AIR when its lowest touch ``b``, placed with a STANDING
group ``H`` (``z0*_H + b``: one row is one file frame; ``H`` the main body,
with a pre-solve zero, of one of its rows -- the one with most parts),
stands a storey or more off the DEM under it AND a
storey or more off ``H``'s own ground line ``y_H`` (its door line, else its
root): ``|b - y_H|``.  The second reading is the first without the DEM's
relief between ``H`` and the piece: a piece authored on its main body's
ground line far across a slope, or on an apron filled a storey over the
DEM (MEASURED LDSP g3265: 3.9 m off the DEM, 0.15 m off the terminal's
door line, seated on the apron by R2), stands.  A piece with no contact
cell and no footed part is in the air too.  Every other piece STANDS: it
is an ordinary record.

A piece in the air is CARRIED by a standing group within ``reach_m``
(``[placement] rigid_reach_m``, 11-13y (5)'s free-standing reach) of it,
measured between the parts' plan boxes: a group sharing its row first, else
the nearest.  It rides at that group's zero (relation ``rides:<gid>``); its
cells stay out of the carrier's contact map, door line and levels (it is a
record of its own).  A piece in the air with no carrier keeps its authored
height over its own ground (the seat's rule 4).

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import numpy as np

__all__ = ["Probe", "Verdict", "pieces"]


@_dc.dataclass(frozen=True)
class Probe:
    """What the piece rule reads of one group: its placement ``rows``, part
    count, whether it ``takes`` a group zero (non-excepted), its lowest
    touch ``low`` (``None`` unread), the DEM median ``dem`` under it, its
    pre-solve zero ``z0`` (``None`` unread), whether it has a contact cell
    or a footed part (``grounded``), its parts' plan ``boxes`` (frame
    metres, rows ``(e0, n0, e1, n1)``), its ground line ``line`` (its
    door line's ``y``, else its root's; ``None`` unread) and its parts per
    row (``per_row``)."""

    rows: frozenset
    parts: int
    takes: bool
    low: "float | None"
    dem: "float | None"
    z0: "float | None"
    grounded: bool
    boxes: np.ndarray
    line: "float | None" = None
    per_row: _t.Mapping[str, int] = _dc.field(default_factory=dict)


@_dc.dataclass(frozen=True)
class Verdict:
    """``piece``: ``air`` | ``standing``; ``carrier`` the group it rides
    (``None``: none in reach) and ``host`` the row's standing group it was
    placed with (``None``: none read)."""

    piece: str
    carrier: "int | None"
    host: "int | None"


def _gaps(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Per box of ``b`` its least plan gap to any box of ``a`` (0 overlapping)."""
    out = np.full(len(b), np.inf)
    for e0, n0, e1, n1 in np.asarray(a, float).reshape(-1, 4):
        dx = np.maximum(np.maximum(e0 - b[:, 2], b[:, 0] - e1), 0.0)
        dy = np.maximum(np.maximum(n0 - b[:, 3], b[:, 1] - n1), 0.0)
        out = np.minimum(out, np.hypot(dx, dy))
    return out


def _mains(probes: _t.Mapping[int, Probe]) -> tuple[dict[str, int], dict[str, int]]:
    """``(row -> its main body, row -> its holders)`` over the groups that
    take a zero (most parts; ties: the lowest id)."""
    best: dict[str, tuple[int, int]] = {}
    holders: dict[str, int] = {}
    for gid, p in sorted(probes.items()):
        if not p.takes:
            continue
        for r in p.rows:
            k = int(p.per_row.get(r, p.parts))
            holders[r] = holders.get(r, 0) + 1
            if r not in best or k > best[r][0]:
                best[r] = (k, gid)
    return {r: g for r, (_k, g) in best.items()}, holders


def pieces(probes: _t.Mapping[int, Probe], storey: float, reach_m: float
           ) -> dict[int, Verdict]:
    """``gid -> Verdict`` of every PIECE among ``probes`` (module doc)."""
    main, holders = _mains(probes)
    cand: dict[int, set[int]] = {}
    for gid, p in probes.items():
        mains = {main[r] for r in p.rows if r in main} - {gid}
        if p.takes and mains and not any(main.get(r) == gid and holders[r] > 1
                                         for r in p.rows):
            cand[gid] = mains
    air: dict[int, "int | None"] = {}
    out: dict[int, Verdict] = {}
    for gid, mates in sorted(cand.items()):
        p = probes[gid]
        hosts = sorted((h for h in mates if probes[h].z0 is not None and h not in cand),
                       key=lambda h: (-probes[h].parts, h))
        host = hosts[0] if hosts else None
        h = probes[host] if host is not None else None
        up = not p.grounded or (
            h is not None and p.low is not None and p.dem is not None
            and abs(float(h.z0) + p.low - p.dem) >= storey
            and (h.line is None or abs(p.low - h.line) >= storey))
        if up:
            air[gid] = host
        else:
            out[gid] = Verdict("standing", None, host)
    stand = [g for g, p in sorted(probes.items()) if p.takes and g not in air
             and len(p.boxes)]
    if not stand:
        return {**out, **{g: Verdict("air", None, h) for g, h in air.items()}}
    boxes = np.concatenate([np.asarray(probes[g].boxes, float).reshape(-1, 4) for g in stand])
    owner = np.concatenate([np.full(len(probes[g].boxes), g) for g in stand])
    for gid, host in sorted(air.items()):
        d = _gaps(probes[gid].boxes, boxes)
        near: dict[int, float] = {}
        for g, x in zip(owner[d <= reach_m].tolist(), d[d <= reach_m].tolist(), strict=True):
            near[g] = min(near.get(g, x), x)
        best = min(((g not in cand[gid], x, g) for g, x in near.items()), default=None)
        out[gid] = Verdict("air", None if best is None else best[2], host)
    return out

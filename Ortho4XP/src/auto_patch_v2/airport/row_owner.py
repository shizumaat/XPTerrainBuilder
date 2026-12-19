"""ONE OWNER PER ROW of a pack DSF several airports are served by (#25).

Each airport's recorded edits are re-applied whenever another airport (or
a pack choice) writes the same DSF (``dsf_write._sibling_plans``).  Two
airports can claim one row: the KSEA pack's KBFI, KPAE and KRNT lost the
row to a later writer, kept the edit in their record while its body files
were deleted, and every later write of the DSF was refused for naming
them (``dsf_write._refuse_missing_bodies``).

THE RULE.  The airport being written owns every row it edits; among the
recorded ones the latest written comes first.  :func:`owned` takes out of
a recorded plan each edit of a row that has an owner, and each edit whose
file the pack does not hold, and what is left is what the record keeps.
A row taken by another airport is drawn by that airport in the same
write.  A row nobody edits is drawn as the pack authored it until its
airport is written again; the record keeps its number (:data:`YIELDED`),
so a full build knows the airports it has to write (:func:`released`,
``object_stage_reuse.StageReuse.released``).

A row is a placement ordinal (conversion, row seat, split, lifted
``.agp``), a polygon ordinal (lowered facade) or, for a guest row, the
placement of the home tile it was cut from (#1884).  A split also covers
the duplicates of its row, which the edit deletes (§15 (4)).
"""
from __future__ import annotations

import dataclasses as _dc
import os
import typing as _t

from ..model.placement import PlacementPlan
from . import split_guard as _sg
from .body_files import body_path
from .dsf_rows import duplicate_rows

__all__ = ["YIELDED", "claims", "duplicates", "owned", "dropped_line",
           "yielded", "released"]

#: the record field of an airport row: the rows (:func:`claims` keys) whose
#: edit was dropped since that airport was last written (:func:`yielded`)
YIELDED = "yielded"

#: one row: ``("row", ordinal)``, ``("polygon", ordinal)`` or
#: ``("guest", home tile, ordinal)``
Row = tuple


def duplicates(text: str) -> dict[int, list[int]]:
    """``{ordinal: the duplicate rows a split of it deletes}``."""
    return duplicate_rows(text.splitlines(keepends=True))


def claims(plan: PlacementPlan, dups: _t.Mapping[int, _t.Sequence[int]]
           ) -> set[Row]:
    """Every row ``plan`` edits (module doc); ``dups`` is :func:`duplicates`
    of the dump."""
    rows = set(plan.claimed_indices()) | {a.index for a in plan.agp_seats}
    for i in plan.split_indices():
        rows.update(dups.get(i, ()))
    return ({("row", i) for i in rows}
            | {("polygon", f.index) for f in plan.facade_seats}
            | {_guest_row(plan, g) for g in plan.guests})


def _guest_row(plan: PlacementPlan, guest: _t.Any) -> Row:
    return "guest", plan.icao.partition("@")[2], guest.placement.index


def owned(plan: PlacementPlan, taken: _t.Collection[Row],
          dups: _t.Mapping[int, _t.Sequence[int]]
          ) -> tuple[PlacementPlan, set[Row], set[Row]]:
    """``(plan without the edits it does not own, the rows lost to another
    airport, the rows whose file is not in the pack)`` (module doc)."""
    there: dict[str, bool] = {}

    def held(resource: str) -> bool:
        if resource not in there:
            p = body_path(plan.pack_root, resource)
            there[resource] = p is not None and os.path.isfile(p)
        return there[resource]

    lost: set[Row] = set()
    absent: set[Row] = set()

    def keep(row: Row, files: _t.Iterable[str] = (),
             covers: _t.Iterable[int] = ()) -> bool:
        if row in taken or any(("row", i) in taken for i in covers):
            lost.add(row)
        elif not all(held(r) for r in files):
            absent.add(row)
        else:
            return True
        return False

    def split_kept(row: Row, sp: _t.Any, covers: _t.Iterable[int] = ()) -> bool:
        return keep(row, [b.new_resource for b in sp.bodies], covers)

    out = _sg.without_splits(
        plan, {s.placement.index for s in plan.splits
               if not split_kept(("row", s.placement.index), s,
                                 dups.get(s.placement.index, ()))},
        "another airport owns the row, or a body file is missing")
    return _dc.replace(
        out,
        conversions=tuple(c for c in plan.conversions if keep(("row", c.index))),
        msl_seats=tuple(m for m in plan.msl_seats if keep(("row", m.index))),
        agp_seats=tuple(a for a in plan.agp_seats
                        if keep(("row", a.index), [a.new_resource])),
        facade_seats=tuple(f for f in plan.facade_seats
                           if keep(("polygon", f.index), [f.new_resource])),
        guests=tuple(g for g in plan.guests
                     if split_kept(_guest_row(plan, g), g))), lost, absent


def dropped_line(icao: str, lost: _t.Collection[Row],
                 absent: _t.Collection[Row]) -> str:
    """The warning for one airport's dropped edits: how many, which rows
    and what draws them now."""
    def named(rows: _t.Collection[Row]) -> str:
        return ", ".join(f"{r[0]} {r[-1]}" for r in sorted(rows))

    said = []
    if lost:
        said.append(f"{len(lost)} of a row another airport writes now "
                    f"({named(lost)})")
    if absent:
        said.append(f"{len(absent)} naming a file the pack does not hold, "
                    f"drawn as the pack authored it until {icao} is built "
                    f"again ({named(absent)})")
    return (f"WARNING -- {icao}: {len(lost) + len(absent)} recorded edit(s) "
            f"dropped: " + "; ".join(said))


def yielded(row: _t.Mapping[str, _t.Any], dropped: _t.Collection[Row],
            edited: _t.Collection[Row]) -> dict[str, _t.Any]:
    """The :data:`YIELDED` field of ``row`` after a write that dropped
    ``dropped`` and edits ``edited`` in all: every row this airport lost
    since it was last written, and those nobody edits now."""
    before = row.get(YIELDED)
    rows = set(dropped) | {tuple(r) for r in (before or {}).get("rows") or ()}
    if not rows:
        return {}
    return {YIELDED: {"rows": [list(r) for r in sorted(rows)],
                      "unowned": [list(r) for r in sorted(rows - set(edited))]}}


def released(entry: _t.Mapping[str, _t.Any], icao: str) -> int:
    """How many rows ``icao`` lost that NO airport of this DSF's record
    entry edits now: only a new write of ``icao`` seats them again."""
    row = (entry.get("airports") or {}).get(icao) or {}
    return len((row.get(YIELDED) or {}).get("unowned") or ())

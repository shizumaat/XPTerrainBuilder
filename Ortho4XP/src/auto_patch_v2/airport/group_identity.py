"""ONE GROUP IDENTITY FROM BLOCKS AND JOINTS (owner RULINGS 2026-12-18b
(3); review ``docs/specs/group-integrity-architecture-review-20261218.md``
§4.1, stage S2).

The owner, verbatim: "3. Yes. Also confirm a wall or fence does not count as
connecting two buildings into one group."  -- one model (one anchor) lying in
two groups: its connected pieces never part; the two groups become one,
unless the piece between them is a rail or people-mover span, tilted between
its stations with no step at either end.

A BLOCK is a connected piece of one anchor family (a partition ``Unit``):
the family's SOLID parts (``footprint_view.SOLID``) whose plans come within
``[placement] footprint_touch_m`` of each other.  What never makes a block,
so never joins two groups:

* a JOINT body that is a span: a part of a GUIDEWAY cut link's group or of
  a line node (``outline_groups.split_links``; RULINGS 2026-12-17b: the
  span is tilted between its stations, the stations stay apart).  Any
  other cut link of the family (a skybridge, a walkway between two of its
  buildings) CARRIES its pieces: its parts join the piece they touch, so
  the groups at its two ends merge; the link keeps its own group (its cut
  verdict) and rides the merged one;
* a wall or a fence: a part the view reads as a free line (``FREE``: the
  outline nodes' FENCE, ``free_line``), or a part of a line-shaped file
  (``Part.line``, ``line_object``) STANDING on its own ground
  (``free_line.FreeLaw.stands``), however thick or tall its own component
  is -- a line held up off its ground (a rail on its piers, a deck) is a
  piece of its model like any solid;
* a ground sheet and a thin part (``SHEET``, ``THIN``): they link nothing;
* a STRUCTURE ROW (master ruling 2026-12-18 on RULINGS 2026-12-04a (5)/(6)
  and 12-18a: a structure row never joins groups): a bridge's row -- a
  frame whose every member is a deck by the object stage's own verdict
  (``placement_family.frame_is_bridge``, the kept bridge the class reads,
  ``group_record._classes``) -- or a pit's (a walled plate's row,
  ``Airport.walled_plates``).  A building that meets another group only
  through a structure row stays its own group.

:func:`merge` (run at the end of ``split_links``, so on every caller's
view): a block whose parts lie in two or more groups merges them
(union-find), so every block lies in one group.  The view keeps its
contract (part id -> group id) and carries ``blocks``: the block of each
part of a family that spans groups (``unit:<i>.<k>`` for the solid parts of
piece ``k``, ``unit:<i>@g<gid>`` for the rest, which ride their group), for
the records' ``Member.block``, the products gate's G1 unit.  A family in
one group is one block: its frame node (``unit:<i>``).

Nothing here names a pack, an object or an airport; no threshold of its own.
"""
from __future__ import annotations

import collections
import dataclasses as _dc
import typing as _t

from ..geom.union_find import find_root
from .footprint_view import FREE, SOLID

__all__ = ["merge"]


@_dc.dataclass(frozen=True)
class _Merge:
    """What :func:`merge` did: ``gid -> the group it joined`` (absent:
    kept), the parts' blocks (families over several groups only) and, per
    surviving merged group, the families that joined it (``unit:<i>``)."""

    into: _t.Mapping[int, int]
    blocks: _t.Mapping[int, str]
    by: _t.Mapping[int, tuple]

    def counts(self) -> dict:
        """The census line's numbers."""
        fam = {b.split(".")[0].split("@")[0] for b in self.blocks.values()}
        return {"merged_groups": len(self.into), "merged_into": len(set(self.into.values())),
                "multi_group_families": len(fam)}


def _join(up: dict[int, int], a: int, b: int) -> None:
    """``a`` and ``b`` into one set of the forest ``up``: the smallest label
    is its root."""
    ra, rb = find_root(up, up.setdefault(a, a)), find_root(up, up.setdefault(b, b))
    up[max(ra, rb)] = min(ra, rb)


def _pieces(parts: _t.Sequence[_t.Any], touch_m: float) -> list[int]:
    """Each part's piece (0..): parts whose plans
    (``footprint_view._outlines``) come within ``touch_m`` are one piece."""
    import shapely

    from .footprint_view import _outlines
    if len(parts) < 2:
        return [0] * len(parts)
    polys, _r = _outlines(parts, touch_m)
    a, b = shapely.STRtree(polys).query(polys, predicate="dwithin", distance=touch_m)
    up = {i: i for i in range(len(parts))}
    for i, j in zip(a.tolist(), b.tolist(), strict=True):
        _join(up, i, j)
    first: dict[int, int] = {}
    return [first.setdefault(find_root(up, i), len(first)) for i in range(len(parts))]


def _rides(b: str, into: _t.Mapping[int, int]) -> str:
    """A riding part's block after the merge (its group renamed)."""
    fam, g = b.split("@g")
    return f"{fam}@g{into.get(int(g), int(g))}"


def _links(p: _t.Any, kd: int) -> bool:
    """Is the part one a block is made of (module doc)?"""
    from .free_line import free_law
    if getattr(p, "line", False):
        return not free_law().stands(p)
    return int(kd) == SOLID


def _structure(u: _t.Any, m: _t.Any, pits: _t.AbstractSet[str]) -> bool:
    """Is the member a STRUCTURE ROW, which joins no groups (module doc)?"""
    from .placement_family import frame_is_bridge
    return frame_is_bridge(u) or str(getattr(m, "id", "")) in pits


def merge(view: _t.Any, units: _t.Sequence[_t.Any], joints: _t.AbstractSet[int],
          touch_m: float, carriers: _t.AbstractSet[int] = frozenset(),
          pits: _t.AbstractSet[str] = frozenset()) -> _Merge:
    """The groups one block spans, merged (module doc).  ``view`` the split
    footprint view, ``units`` the partition's units in partition order (the
    frame's ``unit:<i>``), ``joints`` the joint bodies' group ids, of which
    ``carriers`` (the non-guideway cut links) carry their pieces; ``pits``
    the walled plates' row ids (structure rows)."""
    at = {int(p): i for i, p in enumerate(view.pids.tolist())}
    gids, kind = view.gids, view.kind
    carry = set(carriers) & set(joints)
    no = (set(joints) - carry) | {FREE}
    up: dict[int, int] = {}
    blocks: dict[int, str] = {}
    by: dict[int, set] = collections.defaultdict(set)
    for ui, un in enumerate(units):
        rows = [p for m in un.members for p in m.parts if int(p.pid) in at]
        g_of = {int(p.pid): int(gids[at[int(p.pid)]]) for p in rows}
        if len(set(g_of.values()) - no - carry) < 2:
            continue
        joins = {int(p.pid) for m in un.members if not _structure(un, m, pits)
                 for p in m.parts}
        solid = [p for p in rows if g_of[int(p.pid)] not in no and int(p.pid) in joins
                 and _links(p, SOLID if g_of[int(p.pid)] in carry else kind[at[int(p.pid)]])]
        seen: dict[int, int] = {}
        for p, k in zip(solid, _pieces(solid, touch_m), strict=True):
            g = g_of[int(p.pid)]
            blocks[int(p.pid)] = f"unit:{ui}.{k}"
            if g in carry:
                continue
            if seen.setdefault(k, g) != g:
                _join(up, seen[k], g)
                by[seen[k]].add(f"unit:{ui}")
                by[g].add(f"unit:{ui}")
        for p in rows:
            blocks.setdefault(int(p.pid), f"unit:{ui}@g{g_of[int(p.pid)]}")
    into = {g: r for g in list(up) if (r := find_root(up, g)) != g}
    merged: dict[int, set] = collections.defaultdict(set)
    for g, fams in by.items():
        merged[find_root(up, g)] |= fams
    blocks = {p: (_rides(b, into) if "@g" in b else b) for p, b in blocks.items()}
    return _Merge(into, blocks, {g: tuple(sorted(v)) for g, v in merged.items()})


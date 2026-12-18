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

* a JOINT body: a part of a cut link's own group or of a line node
  (``outline_groups.split_links``: the guideway span, the long thin link --
  the span is tilted between its stations, the stations stay apart);
* a wall or a fence: a part the view reads as a free line (``FREE``: the
  outline nodes' FENCE, ``free_line``), or a part of a line-shaped file
  (``Part.line``, ``line_object``) STANDING on its own ground
  (``free_line.FreeLaw.stands``), however thick or tall its own component
  is -- a line held up off its ground (a rail on its piers, a deck) is a
  piece of its model like any solid;
* a ground sheet and a thin part (``SHEET``, ``THIN``): they link nothing.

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

import numpy as np

from .footprint_view import FREE, SOLID

__all__ = ["Merge", "merge", "union_masks"]


@_dc.dataclass(frozen=True)
class Merge:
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


class _Union:
    def __init__(self) -> None:
        self.up: dict[int, int] = {}

    def find(self, a: int) -> int:
        self.up.setdefault(a, a)
        while self.up[a] != a:
            self.up[a] = self.up[self.up[a]]
            a = self.up[a]
        return a

    def join(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.up[max(ra, rb)] = min(ra, rb)


def _pieces(parts: _t.Sequence[_t.Any], touch_m: float) -> list[int]:
    """Each part's piece (0..): parts whose plans
    (``footprint_view._outlines``) come within ``touch_m`` are one piece."""
    import shapely

    from .footprint_view import _outlines
    if len(parts) < 2:
        return [0] * len(parts)
    polys, _r = _outlines(parts, touch_m)
    a, b = shapely.STRtree(polys).query(polys, predicate="dwithin", distance=touch_m)
    u = _Union()
    for i, j in zip(a.tolist(), b.tolist(), strict=True):
        u.join(i, j)
    first: dict[int, int] = {}
    return [first.setdefault(u.find(i), len(first)) for i in range(len(parts))]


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


def merge(view: _t.Any, units: _t.Sequence[_t.Any], joints: _t.AbstractSet[int],
          touch_m: float) -> Merge:
    """The groups one block spans, merged (module doc).  ``view`` the split
    footprint view, ``units`` the partition's units in partition order (the
    frame's ``unit:<i>``), ``joints`` the joint bodies' group ids."""
    at = {int(p): i for i, p in enumerate(view.pids.tolist())}
    gids, kind = view.gids, view.kind
    no = set(joints) | {FREE}
    u = _Union()
    blocks: dict[int, str] = {}
    by: dict[int, set] = collections.defaultdict(set)
    for ui, un in enumerate(units):
        rows = [p for m in un.members for p in m.parts if int(p.pid) in at]
        g_of = {int(p.pid): int(gids[at[int(p.pid)]]) for p in rows}
        if len(set(g_of.values()) - no) < 2:
            continue
        solid = [p for p in rows if g_of[int(p.pid)] not in no and _links(p, kind[at[int(p.pid)]])]
        seen: dict[int, int] = {}
        for p, k in zip(solid, _pieces(solid, touch_m), strict=True):
            g = g_of[int(p.pid)]
            blocks[int(p.pid)] = f"unit:{ui}.{k}"
            if seen.setdefault(k, g) != g:
                u.join(seen[k], g)
                by[seen[k]].add(f"unit:{ui}")
                by[g].add(f"unit:{ui}")
        for p in rows:
            blocks.setdefault(int(p.pid), f"unit:{ui}@g{g_of[int(p.pid)]}")
    into = {g: u.find(g) for g in list(u.up) if u.find(g) != g}
    merged: dict[int, set] = collections.defaultdict(set)
    for g, fams in by.items():
        merged[u.find(g)] |= fams
    blocks = {p: (_rides(b, into) if "@g" in b else b) for p, b in blocks.items()}
    return Merge(into, blocks, {g: tuple(sorted(v)) for g, v in merged.items()})


def union_masks(masks: _t.Sequence[tuple]) -> tuple:
    """One ``outline_groups.Outline`` mask ``(r0, c0, h, w, packed bits)``
    of several."""
    r0 = min(m[0] for m in masks)
    c0 = min(m[1] for m in masks)
    r1 = max(m[0] + m[2] for m in masks)
    c1 = max(m[1] + m[3] for m in masks)
    out = np.zeros((r1 - r0, c1 - c0), bool)
    for a, b, h, w, bits in masks:
        m = np.unpackbits(np.frombuffer(bits, np.uint8), count=h * w).reshape(h, w)
        out[a - r0:a - r0 + h, b - c0:b - c0 + w] |= m.astype(bool)
    return r0, c0, out.shape[0], out.shape[1], np.packbits(out.ravel()).tobytes()

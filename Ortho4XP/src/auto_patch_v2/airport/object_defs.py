"""THE 12-07b OBJECT-DEFINITION COUNTER (RULINGS 2026-12-07b; spec
``docs/specs/beta12-seating-core-20261207.md`` §5.3-§5.4, round R3-S0).

Read off a finished placement plan, it changes nothing: how many
``OBJECT_DEF``s the pack AUTHORED, how many the written DSF will declare
(``dsf_write.edit_dump`` keeps every authored definition and appends one
per new body file), how many authored files are still drawn by a row
(``reused``), how many placement rows the DSF will carry, and every new
file (a CUT) with the §5.3 reason it would have under the G4 writer:

* ``multi_group`` -- a placement holding parts of more than one rigid
  group: one file per group, reused across every placement of the same
  resource with the same partition;
* ``excepted_part`` -- a connector, bridge, pit or shell part, and the
  one body the rest of such a placement stays;
* ``warp`` / ``bend`` -- a warped deck, a segmented or bent line;
* ``terrain_differs`` -- a lone (isolated) or soft piece (its zero spread
  listed);
* ``seat_directive`` -- one rewrite per resource whose authored file
  spells a seat-owned directive (``obj8_split.SEAT_OWNED_DIRECTIVES``).

A cut none of them names is ``unmapped`` (the S0 finding, not a failure),
broken down in ``unmapped_by`` (``one_group``: a placement wholly inside
one group cut anyway; ``group_split``: a group's second body in one
placement; ``not_reused``: a repeat of a partition already written;
``no_group``: bodies no group reading reaches).

``non_rigid`` counts the bodies outside every rigid group, by class --
the pieces that still reach the per-body passes once groups are written
whole (§5.5's reader count).
"""
from __future__ import annotations

import collections
import os
import typing as _t

from ..model.placement import HIDDEN
from .dsf import row_of
from .obj8_split import seat_owned_in_file
from .one_zero import tag_of

__all__ = ["REASONS", "count", "group_index", "summary_line"]

#: the five §5.3 reasons (``warp`` / ``bend`` are one row of the table)
REASONS = ("multi_group", "excepted_part", "warp", "bend", "terrain_differs",
           "seat_directive")

#: own-seat tags (``one_zero.CLASSES``) that leave a body as its own part
_EXCEPTED_TAGS = ("long_connector", "bridge", "pit", "shell")


def group_index(rebake_plan: _t.Any) -> tuple[dict, dict, set]:
    """``(members, gid, warped)`` from a rebake plan, model or JSON dict:
    ``{row: {component: [pid]}}``, ``{pid: group id}`` and the rows whose
    member carries a deck warp profile."""
    def get(o, k, d=None):
        return o.get(k, d) if isinstance(o, dict) else getattr(o, k, d)
    members: dict = {}
    warped: set = set()
    for u in get(rebake_plan, "units", ()) or ():
        for m in get(u, "members", ()) or ():
            _tile, row = row_of(get(m, "id", ""))
            if row is None:
                continue
            byc = members.setdefault(row, collections.defaultdict(list))
            for p in get(m, "parts", ()) or ():
                pid, comp = (p[0], p[1]) if isinstance(p, (list, tuple)) else (p.pid, p.comp)
                byc[int(comp)].append(int(pid))
            if get(m, "deck_profile"):
                warped.add(row)
    gid = {int(p): int(g) for p, g in get(rebake_plan, "footprint_groups", ()) or ()}
    return members, gid, warped


def _group_of(body: _t.Any, byc: _t.Mapping, gid: _t.Mapping) -> "int | None":
    """The majority group of the body's components, or ``None``."""
    votes = collections.Counter(gid[q] for c in body.components
                                for q in byc.get(int(c), ()) if q in gid)
    return votes.most_common(1)[0][0] if votes else None


def _excepted(body: _t.Any, warped: bool) -> "str | None":
    """``(reason)`` of a body leaving its group by itself, or ``None``."""
    why = str(body.anchor_reason or "")
    tag = tag_of(why)
    if warped and body.body_class == "deck":
        return "warp"
    if body.body_class == "line_segment" or "line bend" in why:
        return "bend"
    if tag == "soft" or body.isolated_of:
        return "terrain_differs"
    if (tag in _EXCEPTED_TAGS or body.body_class == "basin"
            or body.connector_of or body.bridge_of):
        return "excepted_part"
    return None


def _non_rigid_class(body: _t.Any, reason: "str | None") -> str:
    tag = tag_of(str(body.anchor_reason or ""))
    if reason == "terrain_differs":
        return "soft" if tag == "soft" else "isolated"
    if reason in ("warp", "bend"):
        return "deck_warp" if reason == "warp" else "line"
    return tag or ("pit" if body.body_class == "basin" else
                   "connector" if body.connector_of else "bridge")


def _directive(pack_root: str, resource: str) -> bool:
    path = os.path.join(pack_root, resource)
    for p in (path + ".anchor_bak", path):
        if os.path.isfile(p):
            return bool(seat_owned_in_file(p))
    return False


def _zero(body: _t.Any) -> "float | None":
    """The body's written zero (``drawn_observer.zero_of``'s reading)."""
    if body.msl_z is not None:
        return float(body.msl_z)
    if body.surface_z is None:
        return None
    return float(body.surface_z) - float(body.y_zero) + float(body.lift_m)


class _Tally:
    """The running counts and the cut list (one row per resource+reason)."""

    def __init__(self) -> None:
        self.cut: collections.Counter = collections.Counter()
        self.unmapped_by: collections.Counter = collections.Counter()
        self.non_rigid: collections.Counter = collections.Counter()
        self.rows: dict = {}
        self.seen: set = set()

    def add(self, split: _t.Any, bodies: _t.Sequence, reason: str, why: str = "") -> None:
        files = [b.new_resource for b in bodies if b.new_resource not in self.seen]
        self.seen.update(files)
        if not files:
            return
        self.cut[reason] += len(files)
        if why:
            self.unmapped_by[why] += len(files)
        key = (split.placement.resource, reason, why)
        row = self.rows.get(key)
        if row is None:
            row = self.rows[key] = {"resource": split.placement.resource, "reason": reason,
                                    "bodies": 0, "placements": set(),
                                    "lat": round(split.placement.lat, 7),
                                    "lon": round(split.placement.lon, 7),
                                    **({"why": why} if why else {})}
        row["bodies"] += len(files)
        row["placements"].add(split.placement.index)
        if reason == "terrain_differs":
            zs = row.setdefault("zeros", {}).setdefault(split.placement.index, [])
            zs.extend(z for z in map(_zero, bodies) if z is not None)


def _one_split(t: _Tally, s: _t.Any, members: dict, gid: dict, warped: set,
               directive: _t.Callable[[str], bool], partitions: set,
               directives_done: set) -> None:
    from .group_write import reason_of
    g4 = [reason_of(b.anchor_reason) for b in s.bodies]
    if any(g4):
        # G4 (``group_write``): each body names its row's §5.3 cut
        for b, r in zip(s.bodies, g4, strict=True):
            if r == "terrain_differs" and str(b.anchor_reason).split()[2] == "g-1":
                t.non_rigid["own_ground"] += 1
            t.add(s, [b], r or "unmapped", "" if r else "not_g4")
        return
    byc = members.get(s.placement.index, {})
    rest: dict = collections.defaultdict(list)
    excepted = False
    for b in s.bodies:
        r = _excepted(b, s.placement.index in warped)
        if r is not None:
            excepted = True
            t.non_rigid[_non_rigid_class(b, r)] += 1
            t.add(s, [b], r)
            continue
        g = _group_of(b, byc, gid) if gid else None
        if g is None:
            t.non_rigid["no_group"] += 1
        rest[g].append(b)
    if not rest:
        return
    if None in rest:
        t.add(s, rest.pop(None), "unmapped", "no_group")
        if not rest:
            return
    part = (s.placement.resource,
            frozenset((g, tuple(sorted(c for b in bs for c in b.components)))
                      for g, bs in rest.items()))
    whole = len(rest) == 1 and not excepted
    res = s.placement.resource
    for _g, bs in sorted(rest.items(), key=lambda kv: kv[0]):
        if whole:
            if directive(res) and res not in directives_done:
                directives_done.add(res)
                t.add(s, bs[:1], "seat_directive")
                bs = bs[1:]
            t.add(s, bs, "unmapped", "one_group")
            continue
        if part in partitions:
            t.add(s, bs, "unmapped", "not_reused")
            continue
        t.add(s, bs[:1], "multi_group" if len(rest) > 1 else "excepted_part")
        t.add(s, bs[1:], "unmapped", "group_split")
    partitions.add(part)


def _cut_row(r: dict) -> dict:
    """A listed cut as published: placements counted, a ``terrain_differs``
    cut's measured zero spread (the largest over its placements)."""
    out = {k: v for k, v in r.items() if k != "zeros"}
    out["placements"] = len(r["placements"])
    if "zeros" in r:
        out["spread_m"] = round(max((max(z) - min(z) for z in r["zeros"].values() if z),
                                    default=0.0), 3)
    return out


def _rows(plan: _t.Any, placements: _t.Sequence) -> int:
    """The placement rows the written DSF carries (``dsf_write.edit_dump``:
    a split's row becomes one per body and its exact duplicates go; a
    hidden row seat goes; guests are appended)."""
    spl = {s.placement.index: len(s.bodies) for s in plan.splits}
    first: dict = {}
    drop = 0
    for i, p in enumerate(placements):
        k = (p.def_path, p.lon, p.lat, p.heading_deg)
        if k in first:
            drop += first[k] in spl
        else:
            first[k] = i
    hidden = sum(1 for m in plan.msl_seats if m.why == HIDDEN)
    guests = sum(len(g.bodies) for g in getattr(plan, "guests", ()))
    return (len(placements) - drop - hidden + guests
            + sum(n - 1 for n in spl.values()))


def count(plan: _t.Any, dump: _t.Any, rebake_plan: _t.Any = None,
          pack_root: str = "") -> dict:
    """``object_defs`` for ``plan`` written over ``dump`` (§5.4)."""
    members, gid, warped = group_index(rebake_plan) if rebake_plan is not None else ({}, {}, set())
    authored = tuple(getattr(dump, "object_defs", ()) or ())
    placements = tuple(getattr(dump, "placements", ()) or ())
    t = _Tally()
    known: dict = {}

    def directive(res: str) -> bool:
        if res not in known:
            known[res] = bool(pack_root) and _directive(pack_root, res)
        return known[res]
    partitions: set = set()
    done: set = set()
    for s in tuple(plan.splits) + tuple(getattr(plan, "guests", ())):
        _one_split(t, s, members, gid, warped, directive, partitions, done)
    split_rows = {s.placement.index for s in plan.splits}
    drawn = {p.def_path for i, p in enumerate(placements) if i not in split_rows}
    new = len(plan.new_resources()) + len(plan.new_agps())
    cuts = sorted((_cut_row(r) for r in t.rows.values()),
                  key=lambda r: (-r["bodies"], r["resource"], r["reason"]))
    return {"authored": len(authored), "written": len(authored) + new,
            "reused": sum(1 for d in authored if d in drawn),
            "cut": dict(sorted(t.cut.items())),
            "unmapped_by": dict(sorted(t.unmapped_by.items())),
            "rows": _rows(plan, placements),
            "authored_rows": len(placements),
            "non_rigid": dict(sorted(t.non_rigid.items())),
            "cuts": cuts}


def summary_line(od: _t.Mapping) -> str:
    """One build-log line: ``authored A, written W (x R), reused U, rows N,
    cut {reason: n}``."""
    a, w = int(od.get("authored", 0)), int(od.get("written", 0))
    ratio = f" (x{w / a:.2f})" if a else ""
    cut = ", ".join(f"{k} {v}" for k, v in dict(od.get("cut", {})).items()) or "none"
    nr = sum(dict(od.get("non_rigid", {})).values())
    return (f"object_defs: authored {a}, written {w}{ratio}, reused "
            f"{od.get('reused', 0)}, rows {od.get('authored_rows', 0)} -> "
            f"{od.get('rows', 0)}; cut {cut}; non-rigid bodies {nr}")

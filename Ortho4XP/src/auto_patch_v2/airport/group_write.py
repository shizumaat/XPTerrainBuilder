"""G4: THE OBJECT STAGE WRITES A RIGID GROUP ON ITS ROWS (spec
``docs/specs/beta12-seating-core-20261207.md`` §5; owner RULINGS
2026-12-07b/e; owner 2026-12-07T20:08Z).

Owner, 20:08Z: "The only time we should be splitting objects is if they are
not connected and need their group for seating.  If they already have their
one anchor, then we just realign the anchor with the building and set the
MSL level."  So, for every placement row of the rebake plan, before the
per-body chain (``placement_plan.build_splits``) ever sees it:

* a row wholly inside ONE seated rigid group (record ``cls`` building) keeps
  its authored file, point and heading; only its height changes: it is
  written ``OBJECT_MSL`` at ``z0 + offset`` (``model.placement.MslSeat``),
  ``z0`` the group's published zero and ``offset`` the row's TRUE offset
  over the group's frame (:func:`row_offsets`);
* a row whose parts belong to more than one group is cut, ONE body per group
  (``multi_group``), the file with pristine ``y`` at the authored point --
  named by its partition, so every placement of the resource cut the same
  way reuses it -- and each body's row ``OBJECT_MSL`` at its group's height;
  groups whose heights for this row agree within :data:`RIGID_TOL_M` share
  a body (they do not need their group for seating);
* a non-rigid piece in such a row (a soft or isolated group's parts, parts
  no group reads) RIDES the rigid body its own ground agrees with within
  ``split_tol_m`` (or whose ground does not read); the rest are cut
  (``terrain_differs``), one file per set whose own-ground heights agree
  within ``split_tol_m`` and lie within ``coarsen_reach_m``
  (``own_ground_coarsen.walk``);
* an authored file spelling a seat-owned directive (``TILTED``) is rewritten
  once per resource without it (``seat_directive``);
* a row with no rigid part made only of soft pieces and parts no group reads
  (no line, no excepted class) is ONE ROW SEAT: kept whole as authored, never
  cut (LDSP's approach-light row was 175 files);
* everything else -- rows holding a connector, bridge, pit or shell part, a
  free line with no rigid part, an isolated group alone, or a building group
  with no published zero -- stays with the per-body chain, counted by why.

THE TRUE ROW OFFSET (R2 review "R3 flag").  ``Member.offset_m`` is the
unit's authored lift, not the offset of the row's ``y = 0`` over the group
datum: the group record's maps hold each row in its own file frame
(``unit_underside._Placer``: ``y - zero_y``), so the published ``z0`` is the
height of the map frame's zero of the group's REFERENCE unit (the unit
holding most of its part area), and a row of unit ``u`` stands its map zero
at ``z0 + P_u - P_ref`` with ``P = anchor_z + agl_m`` (the partition's own
frame, the one the group's contacts were read in), its file origin
``zero_y`` lower.  No mesh is read for a rigid group.

Nothing here names a pack, an object or an airport.
"""
from __future__ import annotations

import collections
import dataclasses as _dc
import hashlib
import os
import statistics
import typing as _t

from ..model.group_record import records_of
from ..model.placement import Anchor, Body, Kept, MslSeat, PlacementRef, Split
from .dsf import row_of

__all__ = ["RIGID_TOL_M", "TAG", "MSL_WHY", "GroupWrite", "row_offsets", "write_groups", "rest_of", "without_rows",
           "reason_of"]

#: two groups whose heights for one row agree within this need no cut (the
#: O1_rigidity bar of spec §7 R3: one zero per group, spread 0.01 m)
RIGID_TOL_M = 0.01
#: every G4 body's ``anchor_reason`` starts ``"G4 <reason>"``
TAG = "G4"
#: ``MslSeat.why`` of a row G4 seats whole
MSL_WHY = "group"
#: the classes whose parts keep the per-body chain (their class code)
_CHAIN_CLASSES = frozenset({"long_connector", "bridge", "pit", "shell"})


@_dc.dataclass(frozen=True)
class GroupWrite:
    """What G4 wrote: row seats, cut rows (placement-model ``Split``) and
    their files, the rows kept whole as authored, the dump rows it wrote
    and the plan member ids it took (written or kept), the frame records the
    frame-rider read needs, and its counts and per-row heights (``zeros``:
    row index -> heights)."""

    msl: tuple = ()
    splits: tuple = ()
    files: tuple = ()
    kept: tuple = ()
    #: the dump rows G4 WROTE (a row seat or a cut): settled for the row passes
    taken: frozenset = frozenset()
    taken_ids: frozenset = frozenset()
    frames: tuple = ()
    counts: _t.Mapping[str, int] = _dc.field(default_factory=dict)
    zeros: _t.Mapping[int, tuple] = _dc.field(default_factory=dict)


def reason_of(anchor_reason: str) -> "str | None":
    """The §5.3 reason a G4 body's ``anchor_reason`` names (its row's cut),
    or ``None`` for a body G4 did not write."""
    s = str(anchor_reason or "")
    if not s.startswith(TAG + " "):
        return None
    return s.split()[1]


# ── the frame ─────────────────────────────────────────────────────────

def _p_of(u: _t.Any) -> float:
    """``P_u``: where the partition stood the unit's map zero (module doc);
    the authored lift alone in a plan written before ``Unit.anchor_z``."""
    az = getattr(u, "anchor_z", None)
    return float(u.agl_m) + (float(az) if az is not None else 0.0)


def row_offsets(plan: _t.Any, records: _t.Sequence[_t.Any]) -> dict[tuple[str, int], float]:
    """``(member id, gid) -> offset``: the height of the row's file origin
    over its group's published zero (module doc), for every member holding
    a part of a group in ``records``."""
    gid_of = {int(q): int(r.gid) for r in records for q in r.pids}
    area: dict[int, collections.Counter] = collections.defaultdict(collections.Counter)
    p_of: dict[int, float] = {}
    for ui, u in enumerate(plan.units):
        p_of[ui] = _p_of(u)
        for m in u.members:
            for p in m.parts:
                g = gid_of.get(int(p.pid))
                if g is not None:
                    area[g][ui] += max(float(p.area_m2), 1e-6)
    ref = {g: p_of[c.most_common(1)[0][0]] for g, c in area.items()}
    out: dict[tuple[str, int], float] = {}
    for ui, u in enumerate(plan.units):
        for m in u.members:
            zy = float(getattr(m, "zero_y", 0.0) or 0.0)
            for g in {gid_of[int(p.pid)] for p in m.parts if int(p.pid) in gid_of}:
                out[(m.id, g)] = round(p_of[ui] - ref[g] - zy, 4)
    return out


# ── one row ───────────────────────────────────────────────────────────

@_dc.dataclass
class _Body:
    """One body being formed: its height (file origin, m MSL), parts, the
    reason it exists and the group it seats (``-1``: own ground)."""

    z: float
    parts: list
    reason: str
    gid: int


def _own_ground(parts: _t.Sequence[_t.Any], surface: _t.Callable) -> "float | None":
    """The height the piece's map zero stands at on its own ground: the
    median of ``surface - y`` over its feet; ``None`` with no foot read."""
    vals = []
    for p in parts:
        for la, lo, y in getattr(p, "feet", ()) or ():
            g = surface(float(la), float(lo))
            if g is not None:
                vals.append(float(g) - float(y))
    return statistics.median(vals) if vals else None


def _box(parts: _t.Sequence[_t.Any]) -> tuple:
    bs = [p.box for p in parts]
    return (min(b[0] for b in bs), min(b[1] for b in bs),
            max(b[2] for b in bs), max(b[3] for b in bs))


def _rigid_bodies(by_gid: _t.Mapping[int, list], zg: _t.Mapping[int, float]) -> list[_Body]:
    """One body per group, groups within :data:`RIGID_TOL_M` joined
    (largest group first)."""
    out: list[_Body] = []
    for g in sorted(by_gid, key=lambda k: (-len(by_gid[k]), k)):
        hit = next((b for b in out if abs(b.z - zg[g]) <= RIGID_TOL_M), None)
        if hit is None:
            out.append(_Body(zg[g], list(by_gid[g]), "rigid", g))
        else:
            hit.parts.extend(by_gid[g])
    return out


def _gap(a: tuple, b: tuple) -> float:
    """Plan gap (degrees, either axis) between two ``(lat0, lon0, lat1,
    lon1)`` boxes; 0 where they overlap."""
    return max(0.0, a[0] - b[2], b[0] - a[2]) + max(0.0, a[1] - b[3], b[1] - a[3])


def _rider(bodies: _t.Sequence[_Body], ps: list, z: "float | None", tol_m: float,
           storey_m: float) -> "_Body | None":
    """The rigid body a rest piece RIDES, or ``None`` (it leaves on its own
    ground): one whose height agrees with its own ground within ``tol_m``;
    else, a piece its plan-nearest body would hold a storey or more over
    its own ground is IN THE AIR (R2 review §4: a hanging piece of the
    row, never dropped to the ground) and rides that body; a piece whose
    ground does not read rides the row's largest body."""
    if z is None:
        return bodies[0]
    near = min(bodies, key=lambda b: abs(b.z - z))
    if abs(near.z - z) <= tol_m:
        return near
    box = _box(ps)
    host = min((b for b in bodies if b.gid >= 0), key=lambda b: _gap(_box(b.parts), box))
    if storey_m > 0.0 and z <= host.z - storey_m:
        return host
    return None


def _settle_rest(bodies: list[_Body], pieces: _t.Sequence[list], zy: float,
                 ctx: "_Ctx") -> list[_Body]:
    """The rest pieces ride a rigid body (:func:`_rider`) or leave on their
    own ground, coarsened (module doc)."""
    from .own_ground_coarsen import walk
    tol_m, reach_m = ctx.tol_m, ctx.reach_m
    cand = []
    for ps in pieces:
        z = _own_ground(ps, ctx.surface)
        z = None if z is None else z - zy
        host = _rider(bodies, ps, z, tol_m, ctx.storey_m)
        if host is not None:
            ctx.counts["g4_pieces_carried" if z is not None and abs(host.z - z) > tol_m
                       else "g4_pieces_ride"] += 1
            host.parts.extend(ps)
        else:
            cand.append((ps, z, _box(ps)))
    if not cand:
        return bodies
    cand.sort(key=lambda c: (-len(c[0]), int(c[0][0].pid)))
    out = list(bodies)
    for grp in (walk(cand, tol_m, reach_m) if len(cand) > 1 else [[0]]):
        zs = sorted(cand[k][1] for k in grp)
        out.append(_Body(zs[len(zs) // 2], [p for k in grp for p in cand[k][0]],
                         "terrain_differs", -1))
    return out


def _pieces(parts: _t.Sequence[_t.Any], rec_of: _t.Mapping[int, _t.Any]) -> list[list]:
    """The row's non-rigid parts as pieces: a group's parts together, a
    part no group reads alone."""
    by: dict = collections.defaultdict(list)
    for p in parts:
        r = rec_of.get(int(p.pid))
        by[("g", int(r.gid)) if r is not None else ("p", int(p.pid))].append(p)
    return [by[k] for k in sorted(by)]


# ── naming and cutting ────────────────────────────────────────────────

def _name(resource: str, k: int, partition: _t.Sequence[tuple[int, ...]]) -> str:
    """``<stem>__b<k>_<tag>.obj`` (``obj8_split.is_minted_body``'s spelling),
    the tag hashing the resource's whole partition: every placement of the
    resource cut the same way reuses the same files."""
    stem, _ext = os.path.splitext(resource)
    h = hashlib.blake2s(repr(tuple(tuple(c) for c in partition)).encode(),
                        digest_size=4).hexdigest()
    return f"{stem}__b{k}_{h}.obj"


def _cut(m: _t.Any, comps: _t.Sequence[tuple[int, ...]], names: _t.Sequence[str],
         cache: dict, counts: _t.MutableMapping[str, int]) -> "tuple | None":
    """The files of one partition of member ``m`` (cut once per resource and
    partition, ``cache``); ``None`` where the cut refuses (an ANIM block
    across two bodies, an unparsable file)."""
    from .obj8_split import BodyCut, split_obj8
    from .placement_cut import pristine_path
    key = (m.resource, tuple(tuple(c) for c in comps))
    if key in cache:
        return cache[key]
    res = split_obj8(pristine_path(m), [BodyCut(k, tuple(c)) for k, c in enumerate(comps)],
                     m.resource, allow_single=True)
    if res.kept_whole:
        counts[f"g4_uncut_{res.kept_whole}"] += 1
        cache[key] = None
        return None
    by = {f.body_id: f for f in res.files}
    cache[key] = tuple(_dc.replace(by[k], resource=names[k]) for k in range(len(comps))
                       if k in by)
    return cache[key]


def _directive(m: _t.Any, memo: dict) -> bool:
    """The authored file spells a seat-owned directive (12-03b)."""
    from .obj8_split import seat_owned_in_file
    from .placement_cut import pristine_path
    if m.resource not in memo:
        try:
            memo[m.resource] = bool(seat_owned_in_file(pristine_path(m)))
        except OSError:
            memo[m.resource] = False
    return memo[m.resource]


# ── the walk ──────────────────────────────────────────────────────────

class _Ctx:
    """The read-once state of one :func:`write_groups` call."""

    def __init__(self, plan, records, surface, tol_m, reach_m, storey_m, write):
        self.rec_of = {int(q): r for r in records for q in r.pids}
        self.off = row_offsets(plan, [r for r in records if not r.excepted])
        self.surface, self.tol_m, self.reach_m, self.write = surface, tol_m, reach_m, write
        self.storey_m = storey_m
        self.cuts: dict = {}
        self.directives: dict = {}
        self.counts: collections.Counter = collections.Counter()

    @staticmethod
    def z0(r: _t.Any) -> "float | None":
        s = getattr(r, "seat", None) or {}
        return None if s.get("z0") is None else float(s["z0"])


def _route(m: _t.Any, ctx: _Ctx) -> str:
    """What becomes of member ``m``: ``rigid`` (G4 writes it), ``authored``
    (one row seat, kept whole) or ``chain_<why>`` (the per-body chain)."""
    cls = [(ctx.rec_of.get(int(p.pid)), p) for p in m.parts]
    if not cls:
        return "chain_no_parts"
    if any(r is not None and r.cls in _CHAIN_CLASSES for r, _p in cls):
        return "chain_excepted"
    rigid = [r for r, _p in cls if r is not None and r.cls == "building"]
    if any(ctx.z0(r) is None for r in rigid):
        return "chain_unseated"
    if rigid:
        return "rigid"
    if any(p.line for _r, p in cls) or any(r is not None and r.cls == "isolated"
                                           for r, _p in cls):
        return "chain_line_or_isolated"
    return "authored"


def _row_bodies(m: _t.Any, ctx: _Ctx) -> list[_Body]:
    """The bodies of a rigid row (module doc), largest first."""
    zy = float(getattr(m, "zero_y", 0.0) or 0.0)
    by_gid: dict[int, list] = collections.defaultdict(list)
    rest = []
    for p in m.parts:
        r = ctx.rec_of.get(int(p.pid))
        if r is not None and r.cls == "building":
            by_gid[int(r.gid)].append(p)
        else:
            rest.append(p)
    zg = {g: ctx.z0(ctx.rec_of[int(ps[0].pid)]) + ctx.off[(m.id, g)]
          for g, ps in by_gid.items()}
    bodies = _rigid_bodies(by_gid, zg)
    if rest:
        bodies = _settle_rest(bodies, _pieces(rest, ctx.rec_of), zy, ctx)
    return bodies


def _reasons(bodies: _t.Sequence[_Body]) -> None:
    """Each body of a cut row names why the row is cut (§5.3): several
    groups (``multi_group``), a directive (``seat_directive``), else the
    pieces that left on their own ground (``terrain_differs``)."""
    rigid = [b for b in bodies if b.reason == "rigid"]
    why = ("multi_group" if len(rigid) > 1 else
           "seat_directive" if len(bodies) == 1 else "terrain_differs")
    for b in rigid:
        b.reason = why


def _body(k: int, b: _Body, comps: tuple, name: str, row: _t.Any) -> Body:
    why = b.reason
    return Body(f"b{k}", "building" if b.gid >= 0 else "other", comps,
                Anchor(float(row.lon), float(row.lat), float(row.heading_deg)),
                f"{TAG} {why} g{b.gid} at {b.z:.4f} (RULINGS 2026-12-07e)", name,
                surface_z=round(b.z, 4), plan_box=_box(b.parts),
                feet=sum(len(getattr(p, "feet", ()) or ()) for p in b.parts),
                msl_z=round(b.z, 4))


def _seat(idx: int, row: _t.Any, z: float) -> MslSeat:
    return MslSeat(idx, str(row.def_path), float(row.lon), float(row.lat),
                   float(row.heading_deg), round(z, 4), MSL_WHY)


def _write_row(m: _t.Any, idx: int, row: _t.Any, ctx: _Ctx, out: dict) -> None:
    """One rigid row: a row seat, or a cut (module doc)."""
    bodies = _row_bodies(m, ctx)
    ref = PlacementRef(idx, str(row.def_path), float(row.lon), float(row.lat),
                       float(row.heading_deg))
    out["zeros"][idx] = tuple(round(b.z, 4) for b in bodies)
    if len(bodies) == 1 and not _directive(m, ctx.directives):
        comps = tuple(sorted({int(p.comp) for p in m.parts}))
        out["msl"].append(_seat(idx, row, bodies[0].z))
        out["frames"].append(Split(ref, (_body(0, bodies[0], comps, m.resource, row),)))
        ctx.counts["g4_rows_msl"] += 1
        return
    _reasons(bodies)
    comps = [tuple(sorted({int(p.comp) for p in b.parts})) for b in bodies]
    names = [_name(m.resource, k, comps) for k in range(len(bodies))]
    if ctx.write and _cut(m, comps, names, ctx.cuts, ctx.counts) is None:
        out["msl"].append(_seat(idx, row, bodies[0].z))
        ctx.counts["g4_rows_msl_uncut"] += 1
        return
    out["splits"].append(Split(ref, tuple(_body(k, b, comps[k], names[k], row)
                                          for k, b in enumerate(bodies))))
    ctx.counts["g4_rows_cut"] += 1


def write_groups(plan: _t.Any, dump: _t.Any, surface: _t.Callable, *, tol_m: float,
                 reach_m: float, storey_m: float = 0.0, write: bool = True) -> GroupWrite:
    """G4 over ``plan`` (a rebake plan narrowed to ``dump``'s tile): the
    rows it writes, cuts or keeps whole, and the plan members it took (the
    caller passes the rest to ``placement_plan.build_splits``).  ``tol_m``
    is ``[placement] split_tol_m``, ``reach_m`` ``coarsen_reach_m`` and
    ``storey_m`` the one storey (``law.tables.storey_m``; 0: no piece is
    read as in the air)."""
    records = records_of(plan)
    if not records:
        return GroupWrite(counts={"g4_records": 0})
    rows = list(getattr(dump, "placements", ()) or ())
    ctx = _Ctx(plan, records, surface, tol_m, reach_m, storey_m, write)
    out: dict[str, _t.Any] = {"msl": [], "splits": [], "frames": [], "kept": [], "zeros": {}}
    taken, ids = set(), set()
    for u in plan.units:
        for m in u.members:
            tile, idx = row_of(m.id)
            if tile is not None or idx is None or not 0 <= idx < len(rows):
                ctx.counts["g4_chain_no_row"] += 1
                continue
            how = _route(m, ctx)
            ctx.counts[f"g4_{how}"] += 1
            if how.startswith("chain"):
                continue
            ids.add(m.id)
            if how == "authored":
                out["kept"].append(Kept(idx, m.resource, "g4_row_seat"))
            else:
                taken.add(idx)
                _write_row(m, idx, rows[idx], ctx, out)
    files = tuple(f for fs in ctx.cuts.values() if fs for f in fs)
    ctx.counts["g4_records"] = len(records)
    return GroupWrite(tuple(out["msl"]), tuple(out["splits"]), files, tuple(out["kept"]),
                      frozenset(taken), frozenset(ids), tuple(out["frames"]),
                      dict(sorted(ctx.counts.items())), out["zeros"])


def rest_of(plan: _t.Any, gw: GroupWrite) -> _t.Any:
    """``plan`` without the members G4 took: what the per-body chain reads
    (spec §5.1: a body G4 takes never reaches ``_seat_chain``)."""
    if not gw.taken_ids:
        return plan
    units = []
    for u in plan.units:
        ms = tuple(m for m in u.members if m.id not in gw.taken_ids)
        if ms:
            units.append(_dc.replace(u, members=ms))
    return _dc.replace(plan, units=tuple(units))


def without_rows(gw: GroupWrite, rows: _t.AbstractSet[int]) -> GroupWrite:
    """``gw`` with the dump ``rows`` another seat settles first left out
    (``gantry_seat``: a sunk approach gantry is seated whole by its beam)."""
    if not rows or not (gw.taken & rows or any(k.index in rows for k in gw.kept)):
        return gw
    keep = lambda i: i not in rows                      # noqa: E731
    splits = tuple(s for s in gw.splits if keep(s.placement.index))
    names = {b.new_resource for s in splits for b in s.bodies}
    return _dc.replace(gw, msl=tuple(m for m in gw.msl if keep(m.index)), splits=splits,
                       files=tuple(f for f in gw.files if f.resource in names),
                       kept=tuple(k for k in gw.kept if keep(k.index)),
                       taken=frozenset(i for i in gw.taken if keep(i)),
                       frames=tuple(f for f in gw.frames if keep(f.placement.index)))

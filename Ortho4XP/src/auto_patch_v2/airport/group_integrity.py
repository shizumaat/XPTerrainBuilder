"""THE GROUP-INTEGRITY CHECK (review
``docs/specs/group-integrity-architecture-review-20261218.md`` §4.4, stage
S5; owner RULINGS 2026-12-18b (4), (6)).

One check, two readers: the object stage calls :func:`check` once per tile
in ``placement_write.build_plan`` right after G4 (``group_write``) and
before the per-body chain, and the products gate
(``tools/harness/group_integrity.py``) reads the same line functions off a
build's products.  A GROUP ROW is one (seated record, member row) pair --
:func:`group_rows`; its DISPLACEMENT is ``z0 + offset_m - P_u``, ``P_u =
anchor_z + agl_m`` where the pack itself lands the row's anchor family.

Lines the build reads (the gate adds G0, G4, G6-G8 off its products):

* G1 ATOMIC BLOCK -- a block (``Member.block``, ``group_identity``) whose
  rows stand at more than one displacement (spread over :data:`RIGID_M`);
* G2 RIGID WRITE -- a G4 row seat or G4 body written off ``z0 + offset_m``
  by more than :data:`RIGID_M`, the bar G4 joins a row's bodies within
  (``group_write`` I3): its group fails;
* G3 ONE WRITER -- a row holding a seated group's part left to the chain
  (``GroupWrite.chained``) that no other authority owns
  (``structure_rows.owned_rows``, ``_route``'s own definition), or a pack
  cut's frame row whose zero stands off a group it shares with rows the
  group's zero writes by more than :data:`RIGID_M` (:func:`torn`);
* G5 STOREY BOUND (12-18b (6) as the master applies it, (i)) -- the group's
  seat is a witness: an undecided row (``authored`` / ``none``) whose
  group's seat moved it over a storey is LISTED; a step no witness placed
  standing over a storey off the pack's relation fails.

Owner call 4 ("4. Yes"): in a user's build a group a hard line names is left
exactly as the pack authored it (:func:`hold`) and named in the build log;
in a strict build (``O4_AUTO_PATCH_STRICT``, every harness build: the
integration) the airport's object stage fails (a ``RuntimeError``).

Nothing here names a pack, an object or an airport.
"""
from __future__ import annotations

import collections
import dataclasses as _dc
import typing as _t

__all__ = ["RIGID_M", "PICKED", "group_rows", "g1",
           "g5", "check", "hold", "lines"]

#: review §4.4 G2: the rigid-write bar (the drawn observer's O1 bar)
RIGID_M = 0.01
#: the provenance suffixes the ground witnessed (``group_blocks.WITNESSED``)
PICKED = ("/ground", "/agree")
_BREAKS = (0.1, 0.5)


class _IntegrityError(RuntimeError):
    """A strict build's hard group-integrity line (owner call 4)."""


def _seated(groups: _t.Iterable[_t.Mapping]) -> list:
    from .group_write import _SEATED
    return [g for g in groups
            if g.get("cls") in _SEATED and (g.get("seat") or {}).get("z0") is not None]


def group_rows(groups: _t.Iterable[_t.Mapping], units: _t.Iterable[_t.Mapping]) -> list:
    """``[(gid, row, block, displacement, want, member)]`` of every seated
    group row whose family ``units`` names (record and unit mappings as the
    rebake plan publishes them); ``want = z0 + offset_m``.  A free-standing
    structure row (``structure_rows.free_rows``, owner RULINGS 2026-12-18a
    B4) is no group row: the bridge code seats it, never the group's zero."""
    from .structure_rows import free_rows
    groups = list(groups)
    free = free_rows(groups)
    um = {m["id"]: u for u in units for m in u.get("members", ())}
    out = []
    for g in _seated(groups):
        z0 = float(g["seat"]["z0"])
        for m in g.get("members", ()):
            u = um.get(m["row"])
            if u is None or m["row"] in free:
                continue
            land = float(u["anchor_z"]) + float(u.get("agl_m") or 0.0)
            want = z0 + float(m.get("offset_m") or 0.0)
            out.append((int(g["gid"]), m["row"], str(m.get("block") or u["id"]),
                        want - land, want, m))
    return out


def g1(rows: list, storey: float) -> dict:
    """G1 (module doc): blocks at more than one displacement.  A group's
    ``OBJECT_MSL`` block (``msl:<gid>``) is exact by its files (the frame
    sets its rows' offsets from their authored heights,
    ``group_frame._rows``) and the plan publishes no authored MSL height
    to measure it against (a unit's ``anchor_z`` is not one): not read."""
    by = collections.defaultdict(list)
    for gid, row, block, dz, _w, _m in rows:
        if not block.startswith("msl:"):
            by[block].append((dz, gid, row))
    spread = {b: max(v)[0] - min(v)[0] for b, v in by.items() if len(v) > 1}
    bad = sorted(((s, b) for b, s in spread.items() if s > RIGID_M), reverse=True)
    over = {f"over_{t}": sum(1 for s, _b in bad if s > t) for t in (*_BREAKS, storey)}
    worst = [{"block": b, "spread_m": round(s, 3), "groups": sorted({g for _d, g, _r in by[b]}),
              "lo_hi": [min(by[b])[2], max(by[b])[2]]} for s, b in bad]
    return {"n": len(bad), "measured": True, "blocks": len(by), **over, "worst": worst}


def _bounded(dz: float, m: _t.Mapping, storey: float) -> "str | None":
    """Why group row ``m`` (displacement ``dz``) meets the storey bound
    (module doc, G5): ``undecided`` (listed), ``unwitnessed`` (fails), else
    ``None``.  An older plan's row (no provenance) is bounded whole."""
    p, ex = m.get("provenance"), m.get("excess_m")
    if p is None:
        return "unwitnessed" if abs(dz) > storey else None
    p = str(p)
    if p == "none" or p.startswith("authored"):
        return "undecided" if abs(dz - float(ex or 0.0)) > storey else None
    if p == "root" or p.endswith(PICKED):
        return None
    return "unwitnessed" if ex is not None and abs(float(ex)) > storey else None


def g5(rows: list, storey: float) -> dict:
    """G5 (module doc)."""
    why = [(_bounded(dz, m, storey), abs(dz), row, gid) for gid, row, _b, dz, _w, m in rows]
    bad = sorted(((d, r, g, w) for w, d, r, g in why if w), reverse=True)
    held = sum(1 for _g, _r, _b, _dz, _w, m in rows
               if m.get("excess_m") is not None and abs(float(m["excess_m"])) > storey
               and not str(m.get("provenance", "")).startswith("authored"))
    return {"n": len(bad), "measured": True, "rows": len(rows),
            "over_0.5": sum(1 for r in rows if abs(r[3]) > 0.5),
            "over_2_storeys": sum(1 for d, *_x in bad if d > 2 * storey),
            "by_why": dict(collections.Counter(w for *_x, w in bad)),
            "held_file_steps": held,
            "worst": [{"row": r, "gid": g, "dz_m": round(d, 2), "why": w}
                      for d, r, g, w in bad]}


def torn(rows: list, chained: _t.Iterable, owned: _t.Mapping) -> list:
    """G3 (module doc): ``[(row, route, gids, off_m)]`` of the ``chained``
    ``(row, route)`` pairs ``owned`` does not explain (``off_m`` ``None``),
    and of the owned ones standing apart from their building."""
    want = collections.defaultdict(dict)
    for gid, row, _b, _dz, w, _m in rows:
        want[row][gid] = w
    written = {gid for gid, row, *_x in rows if row not in owned}
    out = []
    for row, route in chained:
        if row not in want:
            continue
        if row not in owned:
            out.append((row, route, sorted(want[row]), None))
            continue
        off = {g: abs(float(owned[row]) - w) for g, w in want[row].items()
               if g in written and owned[row] is not None}
        bad = [g for g, d in off.items() if d > RIGID_M]
        if bad:
            out.append((row, route, sorted(bad), round(max(off[g] for g in bad), 3)))
    return out


# -- the build's check ---------------------------------------------------

def _plan_maps(plan: _t.Any) -> tuple[list, list]:
    from ..model.group_record import records_of
    groups = [r.to_dict() for r in records_of(plan)]
    units = [{"id": str(u.id), "anchor_z": u.anchor_z, "agl_m": u.agl_m,
              "members": [{"id": str(m.id)} for m in u.members]}
             for u in getattr(plan, "units", ()) or () if u.anchor_z is not None]
    return groups, units


def _g2(rows: list, gw: _t.Any) -> dict:
    """G2 (module doc)."""
    from .dsf import row_of
    from .group_write import MSL_WHY, reason_of
    want: dict = collections.defaultdict(dict)
    for gid, row, _b, _dz, w, _m in rows:
        want[row][gid] = w
    by_idx = {row_of(r)[1]: r for r in want if row_of(r)[0] is None}
    bad = []
    for s in getattr(gw, "msl", ()) or ():
        r = by_idx.get(int(s.index))
        if r is not None and s.why == MSL_WHY:
            bad += [(abs(float(s.elevation) - x), r, g) for g, x in want[r].items()
                    if abs(float(s.elevation) - x) > RIGID_M]
    for sp in getattr(gw, "splits", ()) or ():
        r = by_idx.get(int(sp.placement.index))
        for b in sp.bodies if r is not None else ():
            why = reason_of(b.anchor_reason)
            g = int(str(b.anchor_reason).split()[2][1:]) if why else -1
            if g in want[r] and b.msl_z is not None and abs(float(b.msl_z) - want[r][g]) > RIGID_M:
                bad.append((abs(float(b.msl_z) - want[r][g]), r, g))
    bad.sort(reverse=True)
    return {"n": len(bad), "measured": True,
            "worst": [{"row": r, "gid": g, "dz_m": round(d, 3)} for d, r, g in bad],
            "held": sorted({g for _d, _r, g in bad})}


def check(plan: _t.Any, gw: _t.Any, storey_m: float) -> dict:
    """The card of one tile's G4 write (module doc): ``lines`` and the gids
    a hard line names (``failed``)."""
    from .dsf import row_of
    groups, units = _plan_maps(plan)
    here = {str(m.id) for u in getattr(plan, "units", ()) or () for m in u.members
            if row_of(str(m.id))[0] is None}
    rows = [r for r in group_rows(groups, units) if r[1] in here]
    from .structure_rows import owned_rows
    L = {"G1": g1(rows, storey_m), "G2": _g2(rows, gw), "G5": g5(rows, storey_m)}
    chained = torn(rows, getattr(gw, "chained", ()) or (),
                   owned_rows(groups, getattr(plan, "authored_seats", ())))
    L["G3"] = {"n": len(chained), "measured": True,
               "worst": [{"row": r, "route": w, "groups": g, "off_m": d}
                         for r, w, g, d in chained]}
    failed: set = set()
    for w in L["G1"]["worst"]:
        failed |= set(w["groups"])
    failed |= set(L["G2"]["held"])
    failed |= {g for _r, _w, gs, _d in chained for g in gs}
    # an older plan's row (no provenance) is listed, never held
    failed |= {gid for gid, _r, _b, dz, _w, m in rows if storey_m > 0.0
               and m.get("provenance") is not None
               and _bounded(dz, m, storey_m) == "unwitnessed"}
    bare = getattr(gw, "bare", ()) or ()
    return {"lines": L, "failed": sorted(failed), "rows": len(rows),
            # rows with no part (``group_write._bare_rows``): a count, no line
            "bare": {"with_mates": sum(g >= 0 for _i, g, _d in bare),
                     "stay": sum(g < 0 for _i, g, _d in bare),
                     "stay_over_0.5": [f"dsf:obj{i} {d:.2f} m" for i, g, d in bare
                                       if g < 0 and d > _BREAKS[1]]},
            "verdict": "FAIL" if failed else "PASS"}


def hold(plan: _t.Any, gw: _t.Any, card: _t.Mapping) -> _t.Any:
    """Owner call 4 in a user's build: every row of a group the card names
    is left as the pack authored it (``Kept`` ``group_integrity``) and
    stays out of the chain; a strict build raises instead."""
    if not card.get("failed"):
        return gw
    # the ONE strict reader (``O4_Unpatched_Airports.strict``, its env
    # ``O4_AUTO_PATCH_STRICT``): v2 reads no environment itself
    from O4_Unpatched_Airports import strict
    if strict():
        raise _IntegrityError("group integrity: " + "; ".join(lines(card)[1:]))
    from ..model.placement import Kept
    from .dsf import row_of
    from .structure_rows import owned_rows
    bad = set(card["failed"])
    groups, _u = _plan_maps(plan)
    ids = ({m["row"] for g in groups if int(g["gid"]) in bad for m in g.get("members", ())}
           - set(owned_rows(groups, getattr(plan, "authored_seats", ()))))
    res = {str(m.id): m.resource for u in plan.units for m in u.members}
    # a row with no part, or one drawn in it, stands with its building: held with it
    ids |= {f"dsf:obj{i}" for i, g, *_d in (*gw.bare, *gw.guests) if g in bad}
    idx = {row_of(i)[1]: i for i in ids if row_of(i)[0] is None and row_of(i)[1] is not None}
    keep = lambda i: i not in idx                      # noqa: E731
    splits = tuple(s for s in gw.splits if keep(s.placement.index))
    names = {b.new_resource for s in splits for b in s.bodies}
    kept = tuple(k for k in gw.kept if keep(k.index)) + tuple(
        Kept(i, res.get(r, ""), "group_integrity") for i, r in sorted(idx.items()))
    return _dc.replace(gw, msl=tuple(m for m in gw.msl if keep(m.index)), splits=splits,
                       files=tuple(f for f in gw.files if f.resource in names), kept=kept,
                       taken=frozenset(i for i in gw.taken if keep(i)),
                       taken_ids=frozenset(gw.taken_ids | set(idx.values())),
                       frames=tuple(f for f in gw.frames if keep(f.placement.index)),
                       counts={**gw.counts, "g4_held_group_integrity": len(idx)})


def lines(card: _t.Mapping) -> list[str]:
    """The build log's lines of the card (owner call 4: the groups named)."""
    L = card["lines"]
    out = [f"[group integrity] {card['verdict']}: {card['rows']} group row(s); G1 "
           f"{L['G1']['n']} block(s) torn, G2 {L['G2']['n']} row(s) off their zero, G3 "
           f"{L['G3']['n']} row(s) on the chain, G5 {L['G5']['by_why'].get('unwitnessed', 0)} "
           f"unwitnessed, {L['G5']['by_why'].get('undecided', 0)} undecided listed"]
    b = card.get("bare") or {}
    if b.get("with_mates") or b.get("stay"):
        far = b["stay_over_0.5"]
        out.append(f"[group integrity] rows with no part: {b['with_mates']} at their anchor-mates' "
                   f"zero, {b['stay']} as placed, {len(far)} of them over 0.5 m off their mates"
                   + (": " + ", ".join(far[:5]) if far else ""))
    if card["failed"]:
        out.append("[group integrity] left as authored (owner RULINGS 2026-12-18b (4)): "
                   + ", ".join(f"g{g}" for g in card["failed"][:20])
                   + (f" (+{len(card['failed']) - 20})" if len(card["failed"]) > 20 else ""))
    for k in ("G1", "G2", "G3"):
        out += [f"[group integrity]   {k} {w}" for w in L[k]["worst"][:5]]
    return out

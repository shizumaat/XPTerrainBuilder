"""``bridge_census.py --groups`` (owner RULINGS 2026-12-18a; spec
``docs/specs/bridge-group-seat-spec-20261218.md`` S0): one row per
structure row (B1, read off the plan: a bridge-kind ``plate_kind``, a
published zero ``anchor_zero``, a ``free_bridge`` record, or a portal's cut
plate) per outline group it stands in -- the group's class and whether every
row of it is a structure row (``ALL``) or how many are not (``MIXn``), the
member's ``relation`` (``structure``: routed to the chain, B4), the number
of groups the row stands in, and G4's written origin ``z0 + offset_m``
against the structure's own published zero.  Read-only, plans only."""
from __future__ import annotations

import collections
import json

__all__ = ["group_rows", "print_groups"]

_BRIDGE = frozenset({"deck", "overpass", "edge", "cut_bridge", "free"})
_PIT = frozenset({"portal_cut", "wall_top"})
_PIT_SEATS = frozenset({"portal floor", "entrance face"})


def _kind(m: dict, seat: str = "") -> "str | None":
    pk = m.get("plate_kind") or ""
    if pk in _BRIDGE or m.get("anchor_zero") is not None or m.get("free_bridge"):
        return "bridge"
    return "pit" if pk in _PIT or seat in _PIT_SEATS else None


def group_rows(path: str) -> list[dict]:
    """The structure rows of the rebake plan at ``path``, one per group."""
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    by = {m["id"]: m for u in d.get("units", ()) for m in u["members"]}
    seat = {str(r.get("id")): str(r.get("seat")) for r in d.get("authored_seats", ())}
    n_groups = collections.Counter(r for g in d.get("groups", ()) for r in g["rows"])
    out = []
    for g in d.get("groups", ()):
        ks = {r: _kind(by.get(r, {}), seat.get(r, "")) for r in g["rows"]}
        if not any(ks.values()):
            continue
        rest = sum(1 for v in ks.values() if not v)
        z0 = (g.get("seat") or {}).get("z0")
        for mem in g["members"]:
            m = by.get(mem["row"], {})
            if not ks.get(mem["row"]):
                continue
            own = m.get("anchor_zero")
            g4 = None if z0 is None else round(float(z0) + float(mem["offset_m"]), 3)
            out.append({"icao": d.get("icao"), "gid": g["gid"], "cls": g["cls"],
                        "group": "ALL" if not rest else f"MIX{rest}", "row": mem["row"],
                        "kind": ks[mem["row"]], "plate": m.get("plate_kind") or "-",
                        "relation": mem["relation"], "resource": m.get("resource", ""),
                        "groups": n_groups[mem["row"]], "g4": g4, "own_zero": own,
                        "g4_minus_own": None if g4 is None or own is None
                        else round(g4 - float(own), 3), "at": g.get("at")})
    return out


def print_groups(rows: list[dict]) -> None:
    for r in rows:
        print(f"  {r['icao']} g{r['gid']} {r['cls']:<8} {r['group']:<6} {r['row']:<14} "
              f"{r['kind']:<6} {r['plate']:<10} {r['relation']:<9} n{r['groups']:<3} "
              f"G4 {r['g4']} own {r['own_zero']} d {r['g4_minus_own']}  "
              f"{r['resource'].rsplit('/', 1)[-1]}")
    c = collections.Counter((r["icao"], r["cls"], r["group"][:3], r["relation"]) for r in rows)
    for k, v in sorted(c.items()):
        print(f"  {' '.join(k)}: {v}")

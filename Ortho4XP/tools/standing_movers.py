#!/usr/bin/env python3
"""THE STANDING-SURFACE MOVER TABLE (spec ``beta12-g3-review-20261208`` §6
item 1, gate G1): every vertex of a CONTROL solve joined by position to an
arm's solve, and how far it moved, per role.

A vertex is joined to the arm's nearest vertex within ``--join`` metres
(0.05 m); its roles are the roles of the faces it bounds in the control
map (a vertex on two roles counts in both).  Per role: ``vertices``,
``matched``, ``unmatched`` (no arm vertex that near: the standing surface
lost a node), moved over 0.01 / 0.05 / 0.1 / 0.5 m, the largest move and
the top sites (lat, lon, control z, arm z).  The arm's vertices no control
vertex joins are counted per ARM role (``new``): a last stage's own cells.

Both sides are ``--solved-out`` pickles of one capture (``pm``, ``z``,
``airport``); ``tools/v2_solve_replay.py --moved-against CTL`` calls
:func:`mover_table` on the arm it just solved.

    venv/bin/python tools/standing_movers.py ARM_SOLVED.pkl CTL_SOLVED.pkl
        [--join 0.05] [--top 8] [--json OUT]

Nothing here names an airport."""
from __future__ import annotations

import os as _o4os
import sys as _o4sys

_o4sys.path.insert(0, _o4os.path.join(_o4os.path.dirname(_o4os.path.dirname(
    _o4os.path.abspath(__file__))), "src"))

import argparse  # noqa: E402
import json  # noqa: E402
import pickle  # noqa: E402
import typing as _t  # noqa: E402

__all__ = ["mover_table", "table_lines", "BARS"]

#: the move bars (m) the table counts over
BARS = (0.01, 0.05, 0.1, 0.5)


def _roles_of(pm) -> dict[int, tuple[str, ...]]:
    return {int(i): tuple(sorted({str(pm.faces[f].role) for f in v.incident_faces
                                  if f in pm.faces})) or ("(none)",)
            for i, v in pm.vertices.items()}


def mover_table(pm_arm, z_arm, pm_ctl, z_ctl, to_ll: _t.Callable | None = None,
                join_m: float = 0.05, top: int = 8) -> dict:
    """The table (module doc): ``{"roles": {role: row}, "new": {role: n},
    "totals": row}``."""
    import numpy as np
    from scipy.spatial import cKDTree
    a_ids = [int(i) for i in pm_arm.vertices]
    c_ids = [int(i) for i in pm_ctl.vertices]
    tree = cKDTree(np.array([pm_arm.vertices[i].xy for i in a_ids], dtype=float))
    d, k = tree.query(np.array([pm_ctl.vertices[i].xy for i in c_ids], dtype=float),
                      distance_upper_bound=join_m)
    roles = _roles_of(pm_ctl)
    rows: dict[str, dict] = {}
    total = _row()
    hit_arm: set[int] = set()
    for ci, dist, kk in zip(c_ids, d, k, strict=True):
        matched = bool(np.isfinite(dist))
        dz = None
        if matched:
            ai = a_ids[int(kk)]
            hit_arm.add(ai)
            dz = float(z_arm[ai]) - float(z_ctl[ci])
        site = None
        if dz is not None and abs(dz) > BARS[0]:
            ll = to_ll(*pm_ctl.vertices[ci].xy) if to_ll is not None else (None, None)
            site = (abs(dz), round(float(ll[0]), 7) if ll[0] is not None else None,
                    round(float(ll[1]), 7) if ll[1] is not None else None,
                    round(float(z_ctl[ci]), 3), round(float(z_arm[ai]), 3))
        for r in (*roles[ci], None):
            row = total if r is None else rows.setdefault(r, _row())
            _count(row, matched, dz, site, top)
    new: dict[str, int] = {}
    arm_roles = _roles_of(pm_arm)
    for ai in a_ids:
        if ai not in hit_arm:
            for r in arm_roles[ai]:
                new[r] = new.get(r, 0) + 1
    return {"join_m": join_m, "roles": dict(sorted(rows.items())), "new": new,
            "totals": total}


def _row() -> dict:
    return {"vertices": 0, "matched": 0, "unmatched": 0,
            **{f"moved>{b:g}": 0 for b in BARS}, "max": 0.0, "top": []}


def _count(row: dict, matched: bool, dz, site, top: int) -> None:
    row["vertices"] += 1
    if not matched:
        row["unmatched"] += 1
        return
    row["matched"] += 1
    for b in BARS:
        row[f"moved>{b:g}"] += abs(dz) > b
    row["max"] = max(row["max"], round(abs(dz), 4))
    if site is not None:
        row["top"] = sorted([*row["top"], site], key=lambda s: -s[0])[:top]


def table_lines(tab: dict, label: str = "") -> list[str]:
    """The table as text."""
    hd = (f"STANDING-SURFACE MOVERS{(' ' + label) if label else ''} (join "
          f"{tab['join_m']} m; G1: every control vertex matched, moved > 0.01 m: 0)")
    out = [hd, f"  {'role':28s} {'vertices':>8s} {'unmatched':>9s} "
           + " ".join(f"{'>' + format(b, 'g'):>6s}" for b in BARS) + f" {'max':>7s}"]
    for name, r in [*tab["roles"].items(), ("ALL", tab["totals"])]:
        out.append(f"  {name[:28]:28s} {r['vertices']:8d} {r['unmatched']:9d} "
                   + " ".join(f"{r[f'moved>{b:g}']:6d}" for b in BARS) + f" {r['max']:7.3f}")
    worst = tab["totals"]["top"]
    for s in worst:
        out.append(f"      moved {s[4] - s[3]:+.3f} at {s[1]},{s[2]} ({s[3]} -> {s[4]})")
    if tab["new"]:
        out.append("  new arm vertices by role: " + ", ".join(
            f"{k} {v}" for k, v in sorted(tab["new"].items())))
    t = tab["totals"]
    out.append(f"  G1 {'PASS' if t['unmatched'] == 0 and t['moved>0.01'] == 0 else 'FAIL'}: "
               f"{t['unmatched']} unmatched, {t['moved>0.01']} moved > 0.01 m")
    return out


def _load(path: str) -> dict:
    with open(path, "rb") as fh:
        return pickle.load(fh)


def main(argv=None) -> int:
    import O4_Console_Encoding as _o4console
    _o4console.configure_console_streams()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("arm", help="the arm's --solved-out pickle")
    ap.add_argument("control", help="the control's --solved-out pickle")
    ap.add_argument("--join", type=float, default=0.05)
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    arm = _load(a.arm)
    to_ll = arm["airport"].frame.transformers()[1]
    pm_a, z_a = arm["pm"], arm["z"]
    del arm
    ctl = _load(a.control)
    tab = mover_table(pm_a, z_a, ctl["pm"], ctl["z"], to_ll, a.join, a.top)
    print("\n".join(table_lines(tab)))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(tab, fh, indent=1)
    t = tab["totals"]
    return 0 if t["unmatched"] == 0 and t["moved>0.01"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

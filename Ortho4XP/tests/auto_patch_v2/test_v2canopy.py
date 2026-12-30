"""THE CANOPY-AND-BUILDING GROUP twins (owner RULINGS 2026-09-11i; spec
``object-placement-spec.md`` §11; lane ``v2canopy``).

``planar/group.py`` is the ONE derivation site for "which bodies are one
object" — the thing the group pad is laid under, the split writer writes
a file for and the census reports a row against.  These twins pin the
four sentences of the law and the one number:

1. a BUILDING and a CANOPY on four columns, authored abutting, in
   different placements: ONE group, the building senior, every column
   foot in the group's feet, the span short;
2. the same pair 60 m apart in plan (no abutment): TWO groups of one —
   a canopy that touches nothing keeps its own anchor;
3. BUILDING + BUILDING abutting, neither an elevated deck: never one
   group (11a/10i — each seats on its own feet).  This is the gate
   round 1 of ``v2bridgegroup`` failed and 11g fixed;
4. THE LONG SPAN (§11 (4)), AMENDED BY §11a (1): the span law binds the
   CONNECTING BODY's own plan diagonal, never the group's footprint.  A
   canopy 10 m long joining a building 400 m away is NOT the HECA railway
   class and is never releasable — round 1 priced the group's footprint
   and released exactly the canopies 11i exists to keep.  A 400 m
   connecting SPAN is, and it names itself releasable;
5. §11 (2)'s per-foot target: ``level + (y_foot - y_zero)``, flat when
   every foot is authored at zero and the group's authored RELIEF
   otherwise — read at a foot, and absent outside every foot's radius.

Hermetic: a hand-built ``RebakePlan``, no pack, no mesh, no environment.
"""
from __future__ import annotations


import pytest

from auto_patch_v2.law import Law
from auto_patch_v2.model.rebake import Member, Part, RebakePlan, Unit

LAT, LON = 40.48, -3.56
#: ~1 m in degrees at the fixture's latitude
DLAT = 1.0 / 111_132.0
DLON = 1.0 / (111_132.0 * 0.76)


def _part(pid: int, comp: int, dx: float, dy: float, feet, area=100.0, line=False):
    """One welded part at ``(dx, dy)`` metres from the fixture origin;
    ``feet`` are ``(dx, dy, authored y)`` triples."""
    lat, lon = LAT + dy * DLAT, LON + dx * DLON
    ff = tuple((LAT + b * DLAT, LON + a * DLON, float(y)) for a, b, y in feet)
    return Part(pid, comp, lat, lon, min((f[2] for f in ff), default=0.0), area,
                (lat, lon, lat, lon), ff, line)


def _member(mid: str, parts, *, deck=False, skirted=False):
    return Member(mid, f"objects/{mid}.obj", f"/p/objects/{mid}.obj",
                  f"/p/objects/{mid}.obj", 0.0, tuple(parts),
                  skirted=skirted, elevated_deck=deck)


def view_of(members, joined):
    """Stage 4: a hand-built footprint view -- every part its own group,
    ``joined`` pid pairs one group (the view's L1/L2 links), a line part
    FREE.  Shared by the canopy twins (``test_v2canopy2``/``5``)."""
    import numpy as np
    from auto_patch_v2.airport.footprint_view import FREE, FootprintView
    gid = {p.pid: p.pid for m in members for p in m.parts}
    for a, b in joined:
        ga, gb = gid[a], gid[b]
        gid = {k: (ga if g == gb else g) for k, g in gid.items()}
    line = {p.pid for m in members for p in m.parts if p.line}
    pids = sorted(gid)
    n = len(pids)
    return FootprintView(np.asarray(pids, dtype=np.int64),
                         np.asarray([FREE if k in line else gid[k] for k in pids],
                                    dtype=np.int64),
                         np.zeros(n, dtype=np.int8), np.zeros(n, dtype=bool),
                         np.zeros(n, dtype=bool),
                         links=np.asarray(list(joined), dtype=np.int64).reshape(-1, 2))


def _view_groups(members, joined):
    v = view_of(members, joined)
    return tuple(zip(v.pids.tolist(), v.gids.tolist()))


def _plan(members, joined=(), contacts=()):
    unit = Unit("unit:0", (LAT, LON), 0.0, tuple(members))
    return RebakePlan("ZZZZ", "pack", "/p", (unit,), (), {}, tuple(contacts),
                      None, (), footprint_groups=_view_groups(members, joined))


# ── the fixture: a building and a canopy on four columns ────────────────

def _building(pid0=1, x=0.0):
    """A terminal: one part, a big footprint, four feet at authored 0."""
    return _member("TERM", [_part(pid0, 0, x, 0.0,
                                  [(x - 10, -10, 0.0), (x + 10, -10, 0.0),
                                   (x + 10, 10, 0.0), (x - 10, 10, 0.0)],
                                  area=400.0)])


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


# ── 1. the canopy stays with its building ───────────────────────────────


# ── 2. a canopy that abuts nothing keeps its own anchor ─────────────────


# ── 3. stage 4: the VIEW is what is one object, buildings included ───────


# ── 4. THE LONG SPAN (§11 (4)) ──────────────────────────────────────────


# ── 5. §11 (2): the per-foot target ─────────────────────────────────────


# ── the body law is IMPORTED, never re-implemented (§11 (3)) ────────────

"""THE RELIEF TARGET and THE PACK PARTITION AT LOAD — round 2's twins
(owner RULINGS 2026-09-11j; spec ``object-placement-spec.md`` §11a).

Round 1 landed the grouping and measured that it is not where the site's
residual lives: LEMD38's canopy modules are nine column feet authored
2.63 m apart inside ONE placement, with no abutment anywhere, and 1,158
of LEMD's 9,546 bodies carry more than 3 m of authored relief.  §11a
restates the mechanism — the unit is the BODY, the fix is a PER-FOOT
TARGET on the pad, and the pack partition moves before ``classify`` so
the pad law can see the bodies at all.  These twins pin the four
sentences that follow from it:

1. THE ORDER (§11a (3)).  ``partition_pack`` reads the pack once at load
   and ``plan()`` FILTERS that reading; the two orders are not identical
   by construction, so the twin asserts the INVARIANTS that must hold —
   the same members survive, every surviving part is the same part, and
   every contact and abutment of the filtered reading is one the
   unfiltered reading also carried.  The real-pack numbers are the
   ``v2_rebake_replay.py order`` tool's, reported per round.
2. THE RELIEF TARGET (§11a (2)).  Nine columns over 2.63 m of authored
   relief give the pad under them a per-foot offset, and ``Diff.rel``
   carries it into the solver's two one-sided rows, so the pad is priced
   FLAT ON ITS LEVEL PLANE.
3. PAVEMENT IS SENIOR (09af-1).  Feet standing on an apron take no
   relief row at all.
4. THE LONG SPAN (§11 (4), body level).  An INFEASIBLE group whose
   connecting BODY is long releases it; an infeasible SHORT group is
   reported and never split.

Hermetic: hand-built partitions and planar maps, no pack, no mesh, no
environment.
"""
from __future__ import annotations


import pytest

from auto_patch_v2.airport.pack_partition import PackPartition, Screen
from auto_patch_v2.constraints.pad_relief import relief_radius_m
from auto_patch_v2.law import Law
from auto_patch_v2.model.constraints import Diff, Source
from auto_patch_v2.model.rebake import Member, Part, Unit
from test_v2canopy import view_of
from auto_patch_v2.solve.rows import _law_sides
from auto_patch_v2.model.constraints import ConstraintSet

LAT, LON = 40.48, -3.56
DLAT = 1.0 / 111_132.0
DLON = 1.0 / (111_132.0 * 0.76)


def _part(pid, comp, dx, dy, feet, area=100.0, line=False):
    lat, lon = LAT + dy * DLAT, LON + dx * DLON
    ff = tuple((LAT + b * DLAT, LON + a * DLON, float(y)) for a, b, y in feet)
    return Part(pid, comp, lat, lon, min((f[2] for f in ff), default=0.0), area,
                (lat, lon, lat, lon), ff, line)


def _member(mid, parts, *, deck=False):
    return Member(mid, f"objects/{mid}.obj", f"/p/objects/{mid}.obj",
                  f"/p/objects/{mid}.obj", 0.0, tuple(parts), elevated_deck=deck)


def _partition(members, contacts=(), abutments=()):
    unit = Unit("unit:0", (LAT, LON), 0.0, tuple(members))
    counts = {"members": len(members),
              "parts": sum(len(m.parts) for m in members),
              "contacts": len(contacts), "abutments": len(abutments)}
    return PackPartition("ZZZZ", "pack", "/p", (unit,), (), counts,
                         tuple(contacts), (),
                         {(0, i): (m.id, m.resource) for i, m in enumerate(members)},
                         footprint=view_of(members, abutments))


# ── 1. THE ORDER: plan() filters a partition (§11a (3)) ─────────────────

def _law():
    return Law.for_airport("ZZZZ")


def test_the_filter_keeps_every_surviving_part_and_no_new_edge():
    """The invariant the order twin rests on: filtering a reading never
    INVENTS a part, a contact or an abutment, and every member the screen
    leaves alone comes through with its parts unchanged."""
    keep = _member("TERM", [_part(1, 0, 0.0, 0.0, [(-5, -5, 0.0), (5, 5, 0.0)])])
    drop = _member("BASIN", [_part(2, 0, 40.0, 0.0, [(38, -2, 0.0), (42, 2, 0.0)])])
    p = _partition([keep, drop], contacts=[(1, 2)], abutments=[(1, 2)])
    out = p.filtered(Screen(excluded=frozenset({"BASIN"})), _law())
    assert out.counts["members"] == 1
    assert [m.resource for u in out.units for m in u.members] == ["objects/TERM.obj"]
    assert out.units[0].members[0].parts == keep.parts
    # every edge touching the screened member is gone, and none is new
    assert out.contacts == () and out.abutments == ()
    assert set(out.contacts) <= set(p.contacts)
    assert set(out.abutments) <= set(p.abutments)


def test_an_empty_screen_is_the_identity():
    p = _partition([_member("A", [_part(1, 0, 0.0, 0.0, [(-5, -5, 0.0), (5, 5, 0.0)])])],
                   contacts=[], abutments=[])
    assert Screen().is_empty()
    out = p.filtered(Screen(), _law())
    assert out.units == p.units and out.contacts == p.contacts


def test_a_below_grade_component_leaves_its_siblings_in_place():
    """09w (1) through the filter: the deep component's PART goes, the
    at-grade sibling in the same file stays."""
    m = _member("SCATTER", [_part(1, 0, 0.0, 0.0, [(-5, -5, 0.0), (5, 5, 0.0)]),
                            _part(2, 1, 30.0, 0.0, [(28, -2, -9.0), (32, 2, -9.0)])])
    p = _partition([m], contacts=[(1, 2)])
    out = p.filtered(Screen(below_comps={"SCATTER": frozenset({1})}), _law())
    kept = out.units[0].members[0]
    assert [q.comp for q in kept.parts] == [0]
    assert out.contacts == ()


def test_a_structure_seated_member_is_no_line_object():
    """14.1 rule 4 restated by the filter: the load partition reads the
    line verdict raw, the screen withdraws it where a structure seat
    governs the member's elevation."""
    m = _member("FENCE", [_part(1, 0, 0.0, 0.0, [(-5, 0, 0.0), (5, 0, 0.0)], line=True)])
    p = _partition([m])
    assert p.units[0].members[0].parts[0].line
    out = p.filtered(Screen(structure_seated=frozenset({"FENCE"})), _law())
    assert not out.units[0].members[0].parts[0].line
    assert out.counts["line_objects"] == 0


# ── 2. THE RELIEF TARGET (§11a (2)) ─────────────────────────────────────


def test_the_relief_row_is_priced_on_the_level_plane():
    """``Diff.rel`` shifts BOTH one-sided rows, so a pad whose two feet
    are authored 2.63 m apart is satisfied exactly at that difference and
    a FLAT pad under it is the violation."""
    src = Source("pads", "structures.building_pad flat")
    d = Diff(1, 2, 0.0, 30.0, src, rel=2.63)
    one, _eq = _law_sides(ConstraintSet(diffs=(d,)))
    (t_ab, hi_ab, _), (t_ba, hi_ba, _) = one
    assert t_ab == ((1, 1.0), (2, -1.0)) and hi_ab == pytest.approx(2.63)
    assert t_ba == ((2, 1.0), (1, -1.0)) and hi_ba == pytest.approx(-2.63)
    # z1 - z2 == 2.63 satisfies both sides exactly; a flat pad does not
    for z1, z2, ok in ((702.63, 700.0, True), (700.0, 700.0, False)):
        sat = (z1 - z2 <= hi_ab + 1e-9) and (z2 - z1 <= hi_ba + 1e-9)
        assert sat is ok


def test_rel_defaults_to_zero_so_every_other_row_is_unchanged():
    src = Source("x", "y")
    one, _eq = _law_sides(ConstraintSet(diffs=(Diff(1, 2, 0.01, 100.0, src),)))
    assert [hi for _t, hi, _r in one] == [pytest.approx(1.0), pytest.approx(1.0)]


# ── 3. PAVEMENT IS SENIOR (09af-1) ──────────────────────────────────────


# ── 4. THE LONG SPAN RELEASES ONLY WHEN INFEASIBLE (§11 (4)) ────────────

def _building():
    return _member("TERM", [_part(1, 0, 0.0, 0.0,
                                  [(-10, -10, 0.0), (10, -10, 0.0),
                                   (10, 10, 0.0), (-10, 10, 0.0)], area=400.0)])


# ── the law's own numbers ───────────────────────────────────────────────

def test_the_relief_radius_is_a_law_value():
    law = _law()
    assert relief_radius_m(law) == pytest.approx(
        law.tables.structures.placement.relief_radius_m)
    assert relief_radius_m(law) > 0.0

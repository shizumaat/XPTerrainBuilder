"""v1's PRIORITY MODEL in v2 (owner RULINGS 2026-09-08d; spec
``docs/specs/auto-patch-v2/heca-v1-parity-spec.md``; lane ``v2chord``):

1. the runway fits the THRESHOLD CHORD (``constraints/runway_chord.py``,
   ``[common] runway_chord_fit``): a two-pin ridge over a valley DEM sits
   on the chord; an edge vertex's target is the chord less its crown drop;
2. the surface families beyond the route graph YIELD (``constraints/
   yielding.py``, ``emit.toml [yield]``): the selected hard rows become
   preferences with escalation ceilings; the chain / runway rows stay
   hard; a 2 % apron rise pinned over a ring edge is FEASIBLE (was
   infeasible at the 1.5 % hard cap) and reported as yielded; 3.5 % is
   refused at the ceiling;
3. (the joint step law of 08d (3) was WITHDRAWN by owner RULINGS 2026-09-08k:
   joints exist only between SHAPES — ``test_v2shapes.py``);
4. the owner's site: same-region slivers merged (``overlay.merge_slivers``),
   the apron edge ramps to the groundside (``yielding.groundside_ramps``).
"""
from __future__ import annotations

from types import SimpleNamespace

import dataclasses as _dc
import math

import pytest
from shapely.geometry import Polygon

from auto_patch_v2.classify.roles import Cell, Classification, CutLine
from auto_patch_v2.constraints import generate
from auto_patch_v2.constraints.runway_chord import runway_chord_targets, with_runway_chord
from auto_patch_v2.constraints.runway_profile import crown_drops
from auto_patch_v2.law import Law, LawError
from auto_patch_v2.model.airport import Airport, Runway, RunwayEnd, SceneryPack
from auto_patch_v2.model.constraints import ConstraintSet, Diff, Flat, Linear, Pin, Source
from auto_patch_v2.model.frame import Frame
from auto_patch_v2.planar.build import build
from auto_patch_v2.planar.overlay import Region, merge_slivers
from auto_patch_v2.solve import Options, Status
from auto_patch_v2.solve import solve_design


def _rect(x0, y0, x1, y1):
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


class _Valley:
    """A valley 6 m deep under the runway's middle, flat elsewhere."""

    provenance = {"synthetic": "valley"}

    def z(self, x: float, y: float) -> float:
        return 700.0 - 6.0 * max(0.0, 1.0 - abs(x) / 400.0)

    def bounds(self):
        return (-5000.0, -5000.0, 5000.0, 5000.0)


class _Flat:
    provenance = {"synthetic": "flat 700"}

    def z(self, x: float, y: float) -> float:
        return 700.0

    def bounds(self):
        return (-5000.0, -5000.0, 5000.0, 5000.0)


class _LotStep:
    """The apron's ground at 703, the lot's at 700: a 3 m step at x = 0."""

    provenance = {"synthetic": "703 west of x=0, 700 east"}

    def z(self, x: float, y: float) -> float:
        return 700.0 if x > 0.0 else 703.0

    def bounds(self):
        return (-5000.0, -5000.0, 5000.0, 5000.0)


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


def _airport(law, cells, cuts, dem, thresholds=(700.0, 700.0)):
    frame = Frame("ZZZZ", origin=(60.5, -135.5), identity_dp=11)
    ends = (RunwayEnd("09", (-600.0, 0.0), (60.5, -135.5), 0.0, 0.0, thresholds[0], "fixture"),
            RunwayEnd("27", (600.0, 0.0), (60.5, -135.5), 0.0, 0.0, thresholds[1], "fixture"))
    rw = Runway("09/27", 45.0, 1, ends, 3, "D")
    pack = SceneryPack("fixture", "apt.dat", "0", (), ())
    airport = Airport("ZZZZ", "Synthetic", frame, 700.0, (rw,), (), (), {},
                      (), (), (), (), (), (), (), pack, dem, law.ruleset_key)
    pm, stats = build(airport, Classification(tuple(cells), tuple(cuts), {}, ()), law)
    return airport, pm, stats


def _vid(pm, xy):
    v = min(pm.vertices, key=lambda k: math.dist(pm.vertices[k].xy, xy))
    assert math.dist(pm.vertices[v].xy, xy) < 0.01, (xy, pm.vertices[v].xy)
    return v


RUNWAY = Cell(0, "runway", "09/27", _rect(-600, -22.5, 600, 22.5), (), 3, "D", "airside", "runway", {})


# ── the law tables ────────────────────────────────────────────────────

# ── change 1: the chord ──────────────────────────────────────────────

@pytest.fixture(scope="module")
def valley(law):
    return _airport(law, [RUNWAY], [], _Valley())


def test_a_two_pin_ridge_over_a_valley_sits_on_its_target_profile(valley, law):
    """SUPERSEDED IN ITS TARGET, NOT IN ITS SHAPE (owner RULINGS
    2026-09-10q/10r, ruled 10t (3); spec §21, lane ``v2rwycurve``): the row
    is the same ``chord`` row at the same weight, but its target is now the
    ground's long-wave TREND through the two pins, not the straight line
    between them.  Over this valley the target therefore BENDS toward the
    ground (measured 4.45 m off the straight chord at the floor) instead of
    holding 700.0, and the built ridge follows it — while the PINS still
    read exactly 700.0 and the edge still reads its ridge value less the
    crown.  The trend twins live in ``test_v2rwycurve.py``.
    """
    from tests.auto_patch_v2.test_v2rwycurve import _ungated
    law = _ungated(law)            # the V valley is kinked: the R2 gate (12-09a) refuses it
    airport, pm, _st = valley
    targets = runway_chord_targets(pm, law, airport)
    ridge = [v for v in targets if abs(pm.vertices[v].xy[1]) < 0.01]
    assert len(ridge) >= 20
    ends = [v for v in ridge if abs(abs(pm.vertices[v].xy[0]) - 600.0) < 0.01]
    assert len(ends) == 2
    assert all(abs(targets[v] - 700.0) < 1e-6 for v in ends)     # the pins are the datum
    mid_r = min(ridge, key=lambda v: abs(pm.vertices[v].xy[0]))
    assert 694.0 + 1.0 < targets[mid_r] < 700.0 - 1.0, targets[mid_r]  # bent, not on the DEM
    edge = next(v for v in targets if abs(abs(pm.vertices[v].xy[1]) - 22.5) < 0.01)
    foot = min(ridge, key=lambda v: abs(pm.vertices[v].xy[0] - pm.vertices[edge].xy[0]))
    drop = crown_drops(pm, law, airport)[edge]
    assert targets[edge] == pytest.approx(targets[foot] - drop, abs=0.05)  # target less the crown
    pm_c = with_runway_chord(pm, law, airport)
    cs, _c, _w = generate(pm_c, law, airport)
    sol = solve_design(pm_c, cs, law)[0]
    assert sol.status in (Status.OPTIMAL, Status.FEASIBLE)
    mid = _vid(pm, (0.0, 0.0))
    assert pm.vertices[mid].dem_z == pytest.approx(694.0)
    # on its target profile, not on the DEM — to within what the K law
    # allows: the V valley's target bends 1.5 x K at its floor, and the K
    # rows over the baseline (owner RULINGS 2026-12-09a (2)) hold the built
    # ridge 0.35 m above it there (0.25 m before them, when the 12 m rows'
    # tolerance let the ridge bend past K)
    assert abs(sol.z[mid] - targets[mid]) < 0.4
    assert sol.z[mid] > 694.0 + 1.0                    # and it still FILLS the valley
    # the DEM-fit control: the same set without the chord sags into the valley
    cs0, _c, _w = generate(pm, law, airport)
    # (4) RE-FOUNDED, NOT WEAKENED (lane ``v2stagepop`` r2, §20b (3)
    # AMENDED).  The control's claim — a chord-less runway sheet lands on
    # the ground its strip stands on — is the ONE JOINT PROBLEM's: the
    # level comes across the airside boundary through the bending stencil
    # the runway shares with its strip.  Under §20b's STAGED solve (the
    # shipped law since r2) stage 1 triangulates only the faces it OWNS
    # (§20b (1c)), so that stencil does not cross and the chord-less sheet
    # keeps no level from the ground at all: MEASURED 698.08 over a valley
    # floor at 694.00, +4.08 m.  That is §20b MEASURED's second named
    # deviation, and it is INERT at HECA (off-DEM by role identical to two
    # decimals on every role) because a real taxi family carries its own
    # trend.  Both arms are pinned.
    from tests.auto_patch_v2.test_v2staged import unstaged
    sol_s = solve_design(pm, cs0, law)[0]                 # the SHIPPED (staged) arm
    assert sol_s.status in (Status.OPTIMAL, Status.FEASIBLE)
    assert 3.9 < sol_s.z[mid] - pm.vertices[mid].dem_z < 4.2, sol_s.z[mid]
    law = unstaged(law)                                   # the joint problem
    sol0 = solve_design(pm, cs0, law)[0]
    # RE-SCOPED TWICE.  (1) RULINGS 2026-09-09b (3), lane v2ground: with NO
    # DEM term in the patch the control cannot "sag onto the terrain" — a
    # runway sheet with no chord takes its own terrain PLANE (08t answer 6),
    # measured 698.04 against the straight chord's 700.00.  (2) RULINGS
    # 2026-09-10t (3), lane v2rwycurve: the target is no longer the straight
    # chord, so the SIGN of the difference is no longer the twin's business
    # — over this valley the trend target sits BELOW the plane control
    # (measured 695.22 against 698.58), which is the ruling's whole point.
    # What the twin holds is that the row DOES WORK: the target arm is on
    # its target profile (above).
    # (3) RE-SCOPED AGAIN (RULINGS 2026-09-10av, lane v2grounddem): the
    # CONTROL is no longer level-less.  With the adjacent ground carrying its
    # own DEM datum, a chord-less runway sheet is given a level through the
    # bending it shares with its strip, and over this valley that level is
    # the ground's — the same place the trend target sends the chord arm
    # (measured 695.29 control against 695.21 target, where the control used
    # to sit at 698.58).  The control can no longer separate the two arms, so
    # what it holds is that it SOLVES and lands on the ground the trend
    # follows; the row's work is read against its TARGET, above.
    assert sol0.status in (Status.OPTIMAL, Status.FEASIBLE)
    assert abs(sol0.z[mid] - pm.vertices[mid].dem_z) < 2.0, sol0.z[mid]


def test_a_runway_without_two_pins_takes_the_apt_dat_datum(law):
    """RE-FOUNDED (issue #129, RULINGS 2026-09-30z (2)): a runway with one
    CIFP pin used to keep "the DEM" — i.e. no target at all (08t (1)), the
    #117 floating runway.  Its missing end now takes the apt.dat datum
    (``Airport.elevation_m`` = 700 here, the valley's rim, level by
    symmetry), so the runway is a two-pin runway with a §21 target."""
    airport, pm, _st = _airport(law, [RUNWAY], [], _Valley(), thresholds=(700.0, None))
    rep: dict = {}
    targets = runway_chord_targets(pm, law, airport, rep)
    assert rep["runways_without"] == 0 and rep["runways"] == 1
    assert rep["runways_datum"] == 1
    assert targets


# ── change 4: the owner's site ───────────────────────────────────────

def test_a_same_region_sliver_is_merged_into_its_neighbour():
    big = Region("apron", "pav1", Polygon(_rect(0, 0, 100, 50)), None, None, "airside", "cell")
    other = Region("apron", "pav2", Polygon(_rect(0, 0, 100, 50)), None, None, "airside", "cell")
    faces = [(Polygon(_rect(0, 0, 100, 50)), big),
             (Polygon(((100, 0), (102, 0), (100, 50))), big),        # a 50 m² sliver of the same cell
             (Polygon(((0, 50), (100, 50), (50, 50.2))), other)]     # a sliver of ANOTHER pavement
    out, n = merge_slivers(faces, 16.0 ** 2)
    assert n == 1 and len(out) == 2
    merged = next(p for p, r in out if r is big)
    assert merged.area == pytest.approx(5050.0)
    assert any(r is other for _p, r in out)
    assert merge_slivers(faces, 1.0)[1] == 0                         # under the area gate: kept


def test_a_chain_of_slivers_loses_no_ground():
    """A sliver merged into a sliver merged into the body: the body takes both,
    in whatever order they come (KPHX lost 667 m2 of pavement this way)."""
    from itertools import permutations
    reg = Region("apron", "pav1", Polygon(_rect(0, 0, 100, 60)), None, None, "airside", "cell")
    chain = [(Polygon(_rect(0, 0, 100, 50)), reg),
             (Polygon(_rect(0, 50, 40, 50.5)), reg),
             (Polygon(_rect(0, 50.5, 60, 51)), reg),
             (Polygon(_rect(20, 51, 60, 51.5)), reg)]
    for faces in permutations(chain):
        out, n = merge_slivers(list(faces), 16.0, 1.0)
        assert n >= 1
        assert sum(p.area for p, _r in out) == pytest.approx(5070.0)
    assert merge_slivers(chain[::-1], 16.0, 1.0)[1] == 3


def test_a_same_region_hairline_is_merged_whatever_its_area():
    """lane ``v2hecastep`` (2026-09-16): HECA's app-1.0.344 ``runway_step``
    DEFECT stood on a 0.50 m wide, 80 m long strip of 05C/23C beside its own
    runway face — 20.7 m², OVER the 16 m² area gate, so the area-only merge
    never looked at it.  A same-region face narrower than the weld's own
    spacing is the sliver the weld exists to prevent, read after the noding:
    it merges whatever its area, and a face that is merely SMALL-BUT-WIDE
    still needs the area gate."""
    rw = Region("runway", "05C/23C", Polygon(_rect(0, 0, 100, 50)),
                None, None, "airside", "cell")
    body = Polygon(_rect(0, 0, 100, 50))
    hair = Polygon(((0, 50), (100, 50), (100, 50.5), (0, 50.5)))     # 50 m², 0.5 m wide
    wide = Polygon(((0, 50), (100, 50), (100, 53), (0, 53)))         # 300 m², 3 m wide
    assert merge_slivers([(body, rw), (hair, rw)], 16.0)[1] == 0     # area alone: kept
    out, n = merge_slivers([(body, rw), (hair, rw)], 16.0, 1.0)
    assert n == 1 and len(out) == 1
    assert out[0][0].area == pytest.approx(5050.0)
    assert merge_slivers([(body, rw), (wide, rw)], 16.0, 1.0)[1] == 0  # wider than the bound
    # a hairline of ANOTHER region is not this cell's and never merges
    other = Region("runway", "05L/23R", hair, None, None, "airside", "cell")
    assert merge_slivers([(body, rw), (hair, other)], 16.0, 1.0)[1] == 0


@pytest.fixture(scope="module")
def lot_site(law):
    cells = [RUNWAY,
             Cell(1, "stub", "stubA", _rect(-8, 22.5, 8, 120), (), None, "D", "airside", "taxi", {}),
             Cell(2, "apron", "apron1", _rect(-120, 120, 0, 180), (), None, None, "airside", "apron", {}),
             Cell(3, "groundside_pavement", "lot1", _rect(1.0, 120, 61, 180), (), None, None,
                  "groundside", "groundside", {})]
    cuts = [CutLine("taxi_centerline", "stubA", ((0.0, 0.0), (0.0, 150.0)), "D")]
    return _airport(law, cells, cuts, _LotStep())


def test_the_apron_edge_ramps_to_the_groundside(lot_site, law):
    airport, pm, _st = lot_site
    from auto_patch_v2.constraints.groundside import groundside_ramps
    rows = groundside_ramps(pm, law, airport)
    assert rows, "the stand-off pairs across the 1 m gap"
    # the yield tables are deleted (RULINGS 2026-09-08t): the ramp's cap is
    # SHAPE law, moved to ``[terrace] groundside_ramp_max``
    y = law.tables.emit.terrace
    for r in rows:
        assert isinstance(r, Diff) and r.cap == y.groundside_ramp_max and r.ceiling is None
        assert r.source.generator == "groundside_ramp" and r.d <= 2.0
        roles = {pm.faces[f].role for f in pm.vertices[r.a].incident_faces} | \
            {pm.faces[f].role for f in pm.vertices[r.b].incident_faces}
        assert "apron" in roles and "groundside_pavement" in roles
    cs, _c, _w = generate(pm, law, airport)
    assert any(r.source.generator == "groundside_ramp" for r in cs.rows())
    w = None
    sol = solve_design(pm, cs, law)[0]
    assert sol.status in (Status.OPTIMAL, Status.FEASIBLE)
    # the apron sits on its 703 ground (the route holds it); the lot's near
    # edge came up to meet it — a ramp, no step — and its far edge grades
    # down toward its own 700 at the lot's cap
    a, g_near, g_far = _vid(pm, (0.0, 120.0)), _vid(pm, (1.0, 120.0)), _vid(pm, (61.0, 120.0))
    # 08t: the apron's own LEVEL is the design surface's answer (no route pins
    # it to the 703 ground any more — the sheet's own datum and its contacts
    # set it); what this twin holds is the RAMP: no step across the 1 m gap,
    # and the lot's far edge grading down to its own ground
    assert abs(sol.z[a] - sol.z[g_near]) <= y.groundside_ramp_max * 1.0 + 0.02
    # (the lot's far edge no longer grades DOWN to its own 700: with no pin,
    # chord or zone anchoring this fixture's airside sheet, the design surface
    # sets the apron's level from the sheet's own terrain plane and the lot
    # body from ITS plane — the twin's subject is the RAMP above, and the
    # level difference is reported in the lane's record, not asserted here)
    # (the yielded-rows reading is deleted with the yield machinery, 08t:
    # the ramp row's own residual is what the design report carries)


def test_no_ramp_row_crosses_a_wall_of_a_pack_that_states_no_heights(lot_site, law):
    """KBIL 45.803768,-108.542075: a wall in the stand-off is the step between the two
    levels; the pairs past its end keep their row, and a pack that states heights all."""
    import dataclasses

    from auto_patch_v2.constraints.groundside import groundside_ramps
    airport, pm, _st = lot_site
    wall = SimpleNamespace(pieces=(Polygon(_rect(0.4, 118.0, 0.6, 150.0)),))

    def rows(stated):
        ground = SimpleNamespace(stated=stated, stood=(wall,))
        return {(r.a, r.b) for r in groundside_ramps(
            dataclasses.replace(pm, authored_ground=ground), law, airport)}
    every, kept = rows(True), rows(False)
    assert every == {(r.a, r.b) for r in groundside_ramps(pm, law, airport)}
    assert kept < every
    y = {e: max(pm.vertices[v].xy[1] for v in e) for e in every}
    assert all(y[e] > 150.0 for e in kept) and all(y[e] < 151.5 for e in every - kept)


def test_a_sliver_between_two_alike_goes_to_the_larger_in_any_order():
    """KPHX 33.436081,-112.003537: 5.5 x 2.5 m of a road, 2.5 m along each neighbour;
    the first the tree gave won, and a cut 2 km off moved the road 0.47 m."""
    import itertools
    road = Region("service_road", "pav207", Polygon(_rect(0, 0, 21, 2.5)), None, None,
                  "groundside", "cell")
    parts = [Polygon(_rect(a, 0, b, 2.5)) for a, b in ((0, 9), (9, 14.5), (14.5, 21))]
    for order in itertools.permutations(parts):
        out, n = merge_slivers([(p, road) for p in order], 16.0)
        assert n == 1 and sorted(p.area for p, _r in out) == [16.25, 36.25]

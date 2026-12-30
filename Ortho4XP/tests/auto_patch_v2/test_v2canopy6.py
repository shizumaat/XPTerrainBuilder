"""THE FOOT ROWS — round 6's twins (owner RULINGS 2026-09-11q; spec
``object-placement-spec.md`` §11b).

Round 5's bare-ground BODY PAD is withdrawn: a rigid plane cut into
sloping ground steps wherever an unpadded neighbour straddles its edge.
A body on bare ground now takes FOOT ROWS instead — its level is the
least-squares fit of ``dem(foot) - (y_foot - y_zero)`` over its
ground-contact feet, each foot takes one target row priced at ``[design]
ground_datum``, and feasibility is the fit's residual against
``bank_slope`` x the nearest-foot distance.

Four readings, all on the same lawful adjacent ground the ground-datum
twins use (``test_v2grounddem``), so nothing but the foot rows is in
play:

1. a nine-column body whose authored relief MATCHES the ground's fall —
   the rows fire, the solved sheet carries every foot, and NO ``pad_flat``
   row exists (no pad entity was minted);
2. the same body over ground that does NOT fall that way — INFEASIBLE, no
   rows, reported with its residual;
3. two neighbouring bodies — no STEP between them: the sheet's slope
   between their nearest feet stays inside ``bank_slope``;
4. a body standing on the APRON — pavement is senior (09af-1), no rows,
   reported with its role.

ROUND 7 (owner RULINGS 2026-09-11x) adds the four readings of the
all-or-nothing law:

5. ONE off-sheet foot fires NO row for the whole body (11x (1));
6. a PARTIAL profile is impossible — half a body's feet on the sheet is
   still no rows, and ``partial`` is 0;
7. the NEIGHBOUR-PAIR bar (11x (2)) admits a colonnade whose authored
   relief matches the ground's slope and refuses one that fights it —
   round 6's nearest-foot scalar is deleted;
8. a BASIN body (11x (3)) takes no row: §14 owns the pit.
"""
from __future__ import annotations



from auto_patch_v2.classify.roles import Cell
from auto_patch_v2.constraints import foot_rows as FR
from tests.auto_patch_v2.test_crown import HALF_WIDTH, _rect  # noqa: F401
from tests.auto_patch_v2.test_v2grounddem import (_X0, _X1, _Y0, _Y1)
from tests.auto_patch_v2.test_v2smooth import _airport, law  # noqa: F401

#: the colonnade: nine column feet on a line 5 m apart, out on the south
#: strip where the ground is lawful and falls away from the runway edge —
#: inside the strip measured from the CENTRELINE (RULINGS 2026-10-15c (1):
#: the band ends half-width − runway half-width past the edge, 52.5 m here)
_PITCH = 5.0
_FEET_X = -200.0
_FEET_Y0 = _Y0 - 6.0


def _apron_cell(r):
    """a small apron out on the ground, for reading (4)"""
    return Cell(9, "apron", "apronA", _rect(r, 120.0, _Y0 - 70.0, 220.0, _Y0 - 20.0),
                (), None, "D", "airside", "apron", {})


def _cells(r, *, apron: bool = False):
    out = [Cell(0, "runway", "09/27", _rect(r, _X0, _Y0, _X1, _Y1), (), 3, "D",
                "airside", "runway", {})]
    if apron:
        out.append(_apron_cell(r))
    return tuple(out)


# ── (1) the matched colonnade: the rows fire and the feet are carried ──


# ── (2) the same body over ground that does NOT fall that way ─────────


# ── (3) two neighbours: no step between them ───────────────────────────


# ── (4) pavement is senior ─────────────────────────────────────────────


# ── ROUND 7 (owner RULINGS 2026-09-11x): ALL OR NOTHING ────────────────


def test_the_basin_class_is_read_off_the_maps_own_rim(law):        # noqa: F811
    """The wiring, not the predicate: the rims the index reads are the
    ``retaining_wall`` faces whose ref names a BASIN — the same rings
    ``emit/graded`` publishes as ``structure_rim`` and
    ``airport/placement_plan._rim_of`` classes a body by.  A tunnel's
    wall is not a basin's rim."""
    assert FR.WALL_ROLE == "retaining_wall"
    assert FR.BASIN_WALL_REF == "basin_wall:"
    import inspect
    src = inspect.getsource(FR._FaceIndex.__init__)
    assert "faces_of_role((WALL_ROLE,))" in src
    assert "BASIN_WALL_REF" in src


def test_the_face_triangulation_is_one_expression(law):            # noqa: F811
    """11x (4): ``constraints`` may not import ``solve``, so the shared
    routine lives in the LEAF ``geom`` and BOTH read it — there is no
    second copy to drift."""
    import inspect
    from auto_patch_v2.geom import face_triangles
    from auto_patch_v2.solve import rows as _rows
    assert not hasattr(FR, "_triangles")
    assert "face_triangles" in inspect.getsource(FR._FaceIndex.terms_at)
    assert "face_triangles" in inspect.getsource(_rows._face_triangles)
    assert "Delaunay" not in inspect.getsource(_rows)
    assert "Delaunay" not in inspect.getsource(FR)
    assert callable(face_triangles)


# ── ROUND 8 (owner RULINGS 2026-09-11ab): THE PRICE ────────────────────

def test_the_foot_row_price_is_the_pad_s(law):                     # noqa: F811
    """11ab: a foot row IS the pad law's target for a body with no pad
    polygon, so it is priced at ``pad_flat`` (3000) and not at
    ``ground_datum`` (3) — the ADJACENT GROUND's datum price, under
    which the body's own placement was the cheapest row in the sheet.
    ONE register, no new price constant, and the head stays DISTINCT
    from ``pad_flat_rulings`` so the report counts the two apart."""
    from auto_patch_v2.solve.design_roles import (foot_row_rulings,
                                                  pad_flat_rulings)
    d = law.tables.emit.design
    assert d.foot_row_rulings, "the class is the register, and it is ON"
    heads = foot_row_rulings(law)
    assert FR.RULING.split(" (")[0] in {h for h in heads} or any(
        FR.RULING.startswith(h) for h in heads), heads
    # the two classes share the PRICE and not the HEAD
    assert not (set(d.foot_row_rulings) & set(d.pad_flat_rulings))
    assert set(heads).isdisjoint(pad_flat_rulings(law))
    assert d.pad_flat == 3000.0 and d.ground_datum == 3.0

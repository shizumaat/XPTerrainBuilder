"""The graded level reader (``airport/sheet_level``; RULINGS 2026-12-09l
Q1): pieces, their grid's hold under the shade, and the bank-ref class."""
from __future__ import annotations

import numpy as np

from auto_patch_v2.airport.sheet_level import _grid, sheet_pieces
from auto_patch_v2.airport.underside_levels import _Contacts
from auto_patch_v2.model.planar import is_bank_ref, is_sheet_ref

KW = {"split_m": 0.5, "grade_max": 0.33, "min_m2": 50.0, "slope_max": 0.01}


def _cells(h: np.ndarray) -> _Contacts:
    i, j = np.indices(h.shape)
    ok = np.isfinite(h)
    e, n = j[ok] + 0.5, i[ok] + 0.5
    return _Contacts(e.astype(float), n.astype(float), h[ok].astype(float),
                     np.ones(int(ok.sum()), bool), np.ones(int(ok.sum())))


def test_a_sloped_sheet_over_its_root_is_one_graded_piece():
    h = np.tile(np.linspace(0.0, 2.0, 20), (12, 1))       # 10 % ramp, 240 m2
    ps = sheet_pieces(_cells(h), np.arange(h.size), -0.5, KW)
    assert len(ps) == 1 and ps[0].area_m2 == 240.0
    assert ps[0].y_lo == 0.0 and ps[0].y_hi == 2.0


def test_a_flat_floor_and_a_riser_are_no_sheet():
    flat = np.full((12, 12), 1.0)
    assert sheet_pieces(_cells(flat), np.arange(flat.size), 0.0, KW) == []
    h = np.tile(np.linspace(0.0, 2.0, 20), (12, 1))
    h[:, 10:] += 3.0                                     # a riser parts it
    ps = sheet_pieces(_cells(h), np.arange(h.size), -0.5, KW)
    assert sorted(p.area_m2 for p in ps) == [120.0, 120.0]


def test_the_grid_holds_under_the_shade_and_banks_down_beyond():
    e = np.array([0.5, 1.5, 6.5, 7.5])
    n = np.full(4, 0.5)
    h = np.full(4, 2.0)
    shade = (np.array([2.5, 3.5, 4.5, 5.5]), np.full(4, 0.5))   # a wall's 4 m
    held = _grid(e, n, h, 1.0, 0.33, 6, shade)
    open_ = _grid(e, n, h, 1.0, 0.33, 6, None)
    at = (np.array([3.5, 4.0]), np.array([0.5, 0.5]))
    assert np.allclose(held.at(*at), 2.0)
    assert float(open_.at(4.0, 0.5)[0]) < 1.5
    # beyond the piece and the shade it falls at the grade
    assert np.isclose(float(held.at(9.5, 0.5)[0]), 2.0 - 0.33 * 2, atol=1e-6)


def test_the_sheet_is_a_bank_ref():
    assert is_sheet_ref("building1/p2#sheet") and is_bank_ref("building1/p2#sheet")
    assert not is_sheet_ref("building1/p2") and not is_sheet_ref("building1/p2#strip")


def test_graded_levels_only_for_groups_holding_a_walled_pocket(monkeypatch):
    """Lane lgradedwall: ``planar/sheet_cut.walled_gids`` is the set of
    groups a graded level may be cut for -- each group holding a
    wall-enclosed pocket (``airport/walled_apron``), and no other."""
    import types

    from auto_patch_v2.airport import walled_apron as wa_mod
    from auto_patch_v2.planar import sheet_cut

    pockets = (types.SimpleNamespace(gid=61), types.SimpleNamespace(gid=61),
               types.SimpleNamespace(gid=7))
    monkeypatch.setattr(wa_mod, "walled_aprons", lambda airport, law: pockets)
    assert sheet_cut.walled_gids(object(), None) == frozenset({61, 7})
    monkeypatch.setattr(wa_mod, "walled_aprons", lambda airport, law: ())
    assert sheet_cut.walled_gids(object(), None) == frozenset()

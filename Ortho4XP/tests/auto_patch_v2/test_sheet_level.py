"""The graded level reader (``airport/sheet_level``; RULINGS 2026-12-09l
Q1): pieces, their grid's hold under the shade, and the bank-ref class."""
from __future__ import annotations

import numpy as np
import pytest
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
    monkeypatch.setattr(wa_mod, "rising_aprons", lambda airport, law: pockets)
    assert sheet_cut.walled_gids(object(), None) == frozenset({61, 7})
    monkeypatch.setattr(wa_mod, "rising_aprons", lambda airport, law: ())
    assert sheet_cut.walled_gids(object(), None) == frozenset()


def test_the_contour_bands_tile_the_sheet_with_no_crumb():
    """``planar/sheet_cut._bands``: a ramp 0 -> -4 m over 40 m, its region
    turned off the grid's axes and reaching past the grid's cells: the
    bands cover the region exactly, never overlap, and none is under a
    cell (measured KMSO: 0.5 m2 slivers between bands)."""
    from auto_patch_v2.planar.sheet_cut import _bands
    from shapely import affinity
    from shapely.geometry import box
    h = np.tile(np.linspace(-4.0, 0.0, 40), (8, 1))
    g = _grid(*(lambda c: (c.e, c.n, c.h))(_cells(h)), 1.0, 0.33, 2)
    G = affinity.rotate(box(-1.0, 0.5, 41.0, 7.5), 3.0)
    bands = _bands(G, g, -4.0, 0.5)
    assert len(bands) >= 8
    assert abs(sum(p.area for p in bands) - G.area) < 1e-6
    assert all(p.area >= 1.0 for p in bands)
    for i, p in enumerate(bands):
        for q in bands[i + 1:]:
            assert p.intersection(q).area < 1e-6


def test_a_ramp_runs_level_to_level_over_its_walls():
    """``sheet_level.ramp_piece``: a floored ramp 0 -> -4 m over 40 cells,
    read with noise, a wall row along one side read at the upper level:
    the grid meets the lower level at the foot and the upper at the lip
    (no riser either end), runs one grade between, and the wall row stands
    at the floor beside it, never at the wall's top."""
    from auto_patch_v2.airport.sheet_level import ramp_piece
    rng = np.random.default_rng(0)
    h = np.tile(np.linspace(-4.0, 0.0, 40), (8, 1)) + rng.uniform(-0.2, 0.2, (8, 40))
    h[-1, :] = 0.0                                   # the wall row
    c = _cells(h)
    p = ramp_piece(c, np.arange(c.h.size), 0.0, -4.0, KW)
    g = p.grid
    mid = np.array([3.5])
    foot, lip = g.at(np.array([0.5]), mid)[0], g.at(np.array([39.5]), mid)[0]
    assert abs(foot + 4.0) <= 0.1 and abs(lip) <= 0.1
    run = g.at(np.arange(0.5, 40.0), np.full(40, 3.5))
    assert np.all(np.diff(run) >= 0.0) and np.max(np.diff(run)) < 0.15
    wall = g.at(np.array([20.5]), np.array([7.5]))[0]
    assert abs(wall - g.at(np.array([20.5]), mid)[0]) <= 0.05


def test_a_root_under_its_door_has_a_frontage_at_the_door():
    """The storey under a rising walled apron: the part of its pad behind the
    edge facing the airside stands at the door, so the step to the root lies
    behind the facade; a road between them, a door at the root's level and an
    apron that stays each leave none."""
    import types

    from auto_patch_v2.law import Law
    from auto_patch_v2.planar.sheet_cut import Sheets
    from shapely.geometry import box

    law = Law.for_airport("ZZZZ")
    pad, air = box(0, 0, 60, 40), box(-20, 43, 80, 90)
    kw = {"split_m": 1.0, "min_m2": 50.0}

    def front(door_y=3.0, ground=(), rising=True):
        wa = types.SimpleNamespace(gid=61, door_y=door_y, walls=pad.buffer(1.0))
        cut = types.SimpleNamespace(law=law, near=3.0, _near=lambda *_a: list(ground))
        return Sheets({}, [], [], [], kw, rising=[wa] if rising else [])._front(
            cut, 61, pad, air, -2.0, set())
    piece, F = front()
    assert F.area == pytest.approx(60 * 3.0, rel=0.05) and F.bounds[1] == pytest.approx(37.0)
    assert float(piece.grid.at(30.0, 39.0)[0]) == 3.0 and piece.y_join == -2.0
    assert front(door_y=-1.5) == front(rising=False) == (None, None)
    assert front(ground=[box(-20, 40.2, 80, 42.8).buffer(2.0)]) == (None, None)


def test_a_sheet_running_on_below_its_root_is_cut_too():
    """The pad stood over the low end of the sheet (LDSP: 1,200 m2, up to
    0.5 m): from the root's level down is a piece of its own, meeting the root
    at its edge and banking down off nothing."""
    h = np.tile(np.linspace(0.0, -1.0, 21)[1:], (12, 1))
    p, = sheet_pieces(_cells(h), np.arange(h.size), 0.0, KW)
    assert p.y_join == 0.0 and p.y_floor == p.y_lo == -1.0 and p.area_m2 == 240.0
    assert float(p.grid.at(-5.0, 6.0)[0]) == pytest.approx(-0.05)
    assert sheet_pieces(_cells(0.2 * h), np.arange(h.size), 0.0, KW) == []


def test_the_sheet_runs_on_past_the_storey_over_the_feet():
    """``geom.underside_map.sheet_on`` (LDSP's forecourt): the skin joined to
    the plan and near our ground is the same sheet; what a step parts from it,
    what stands clear of the ground and what has a body under it are not."""
    from auto_patch_v2.geom.underside_map import Layers, sheet_on
    top = np.tile(np.linspace(0.0, 6.0, 30), (6, 1))
    top[:, 20:] += 1.0                                   # a step parts the rest
    low = top.copy()
    low[5] = -4.0                                        # a body, no skin
    none = np.full(top.shape, np.nan)
    g = Layers(0.0, 0.0, 1.0, floor=top, foot=none, low=low, top=top, tread=none)
    plan = np.zeros(top.shape, bool)
    plan[:, :10] = True
    on = sheet_on(g, plan, top - 1.0, 3.0)
    assert on[:5, 10:20].all() and on.sum() == 50
    assert not sheet_on(g, plan, top - 4.0, 3.0).any()


def test_the_drawn_ground_lies_under_the_sheet_between_its_vertices():
    """``constraints/sheet_pins._under``: over a hollow no vertex reads the
    face is lowered until it is under the sheet everywhere, what it is lowered
    by runs out round it at the grade, and a vertex of another law stays."""
    import types

    from auto_patch_v2.constraints.sheet_pins import _under
    from auto_patch_v2.geom.terrain_deck import UNDER_M
    h = np.zeros((20, 40))
    h[8:12, 8:12] = -0.4
    c = _cells(h)
    grid = _grid(c.e, c.n, c.h, 1.0, 0.33, 1)
    ring = [(0.0, 0.0), (20.0, 0.0), (40.0, 0.0), (40.0, 20.0), (20.0, 20.0), (0.0, 20.0)]
    pm = types.SimpleNamespace(
        vertices={i: types.SimpleNamespace(xy=q) for i, q in enumerate(ring)},
        ring_vertices=lambda r: r)
    face = types.SimpleNamespace(ring=list(range(6)), holes=())
    y = dict.fromkeys(range(6), -UNDER_M)
    _under(pm, [(face, grid, -9.0)], y, {0, 1, 2, 3, 4}, 0.01)
    from auto_patch_v2.geom.triangulate import face_triangles
    import shapely
    for t in face_triangles(dict(enumerate(ring)), face.ring):
        xy = np.array([ring[v] for v in t])
        on = shapely.contains_xy(shapely.Polygon(xy), c.e, c.n)
        lam = np.linalg.solve(np.vstack([xy.T, np.ones(3)]),
                              np.vstack([c.e[on], c.n[on], np.ones(on.sum())]))
        assert np.all(np.array([y[v] for v in t]) @ lam <= c.h[on] - 0.5 * UNDER_M + 0.01)
    assert y[5] == -UNDER_M and min(y.values()) > -1.5
    far = np.hypot(40.0, 20.0)
    assert y[3] <= y[0] + 0.01 * far + 1e-9

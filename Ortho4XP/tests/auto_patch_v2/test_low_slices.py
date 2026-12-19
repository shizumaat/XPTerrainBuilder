"""Twins of the underside slicer (spec one-seat-b2b C1/C2/C3, RULINGS
2026-12-04f/i/k): a two-floor unit gets one slice; a ramp, scattered
fragments and a routed group none; a raised floor reads the ground line."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
from shapely.ops import unary_union
import pytest
from auto_patch_v2.airport.group_routing import _SeatPlan as SeatPlan
from auto_patch_v2.airport.underside_levels import _Contacts as Contacts
from auto_patch_v2.airport.underside_levels import flat_levels, ground_line
from auto_patch_v2.constraints.group_pads import _level
from auto_patch_v2.geom.underside_map import Layers
from auto_patch_v2.law import Law
from auto_patch_v2.model.registries import Registries
from auto_patch_v2.planar.low_slices import slice_pads
from auto_patch_v2.planar.overlay import Region
from shapely.geometry import box

W, H = 80, 60


@pytest.fixture(scope="module")
def law():
    return Law.load()


def _airport(tread: np.ndarray) -> SimpleNamespace:
    """One unit over the 80 x 60 m pad at the origin, its tread ``tread``."""
    nan = np.full(tread.shape, np.nan)
    layers = Layers(0.0, 0.0, 1.0, np.zeros(tread.shape), nan, nan, nan, tread)
    m = SimpleNamespace(unit="u1", plan=np.isfinite(tread), layers=layers)
    return _framed(SimpleNamespace(undersides={("k",): m},
                                   clusters=[SimpleNamespace(id="u1", pids=(1,))]))


def _framed(airport, zero=(100.0,), ref: float = 100.0):
    """``airport`` with its maps' frames: each map's water zero (``zero`` in
    key order) and group 5's ``P_ref``."""
    airport.water = {k: SimpleNamespace(zero=z) for k, z in zip(
        airport.undersides, list(zero) * len(airport.undersides), strict=False)}
    airport.group_frames = SimpleNamespace(ref={5: ref})
    return airport


def _pad() -> list:
    return [Region("building", "building7", box(0, 0, W, H), None, None, "groundside", "cell")]


def _seat(skip=frozenset()) -> SeatPlan:
    return SeatPlan({1: 5}, frozenset(skip), {}, frozenset(), frozenset())


def _run(tread, law, skip=frozenset()):
    reg = Registries()
    counts: dict = {}
    out = slice_pads(_pad(), [], _airport(tread), law, 0.5, counts, reg=reg, seat=_seat(skip))
    return out, reg, counts


def _grid():
    jj, ii = np.meshgrid(np.arange(W), np.arange(H))
    return jj + 0.5, ii + 0.5


def test_a_two_floor_unit_gets_one_slice(law):
    e, _n = _grid()
    out, reg, counts = _run(np.where(e > 50.0, -4.0, 0.0), law)
    lows = {k: v for k, v in reg.landings.items() if v.get("source") == "underside"}
    assert list(lows) == ["building7/p1"]
    rec = lows["building7/p1"]
    assert rec["kind"] == "low_level" and rec["gid"] == 5 and rec["y_lo"] == -4.0
    refs = {r.ref for r in out}
    assert {"building7", "building7/p1", "building7/p1#strip"} <= refs
    assert "building7/p1" in counts["low_level_underside_list"]


def test_a_ramp_gets_no_level_but_a_graded_sheet(law, monkeypatch):
    # RULINGS 2026-12-09l Q1: a sloped floored sheet is no flat level; the
    # ground follows it as a GRADED LEVEL (``airport/sheet_level``) -- only
    # for a group holding a wall-enclosed pocket (RULINGS 2026-12-09q,
    # ``planar/sheet_cut.walled_gids``): without one, no sheet either
    from auto_patch_v2.planar import sheet_cut
    e, _n = _grid()
    monkeypatch.setattr(sheet_cut, "walled_gids", lambda airport, law: frozenset())
    out, reg, counts = _run(-0.08 * e, law)
    assert not reg.landings and "low_level_sheets" not in counts
    assert not any(r.ref.endswith("#sheet") for r in out)
    monkeypatch.setattr(sheet_cut, "walled_gids", lambda airport, law: frozenset({5}))
    out, reg, counts = _run(-0.08 * e, law)
    assert not [r for r in reg.landings.values() if r.get("kind") != "sheet_level"]
    assert counts["low_level_sheets"] == 1
    assert any(r.ref.endswith("#sheet") for r in out)


def test_scattered_fragments_get_none(law):
    e, n = _grid()
    t = np.zeros(e.shape)
    for x0, y0 in ((10, 10), (30, 40), (60, 15)):          # 4 x 5 = 20 m2 each
        t[(e > x0) & (e < x0 + 4) & (n > y0) & (n < y0 + 5)] = -3.0
    _out, reg, _c = _run(t, law)
    assert not reg.landings


def test_a_routed_group_gets_none(law):
    e, _n = _grid()
    _out, reg, _c = _run(np.where(e > 50.0, -4.0, 0.0), law, skip={5})
    assert not reg.landings


def test_a_raised_floor_reads_the_ground_line(law):
    """12-04i: a floor 0.6 m over the object's zero puts the pad at z0 + 0."""
    assert ground_line(0.6, 3.0) == 0.0 and ground_line(-0.6, 3.0) == -0.6
    assert ground_line(3.5, 3.0) == 3.5
    yk, ev = _level(np.full(80, 0.6), 3.0)
    assert yk == 0.0 and ev == 80                 # evidence counted at the floor read


def test_small_and_sloped_pieces_join_the_lower_level():
    e, n = (a.ravel() for a in _grid())
    h = np.where(e > 50.0, -4.0, 0.0)
    h[(e > 45.0) & (e <= 50.0)] = -2.0 - 0.1 * (e[(e > 45.0) & (e <= 50.0)] - 45.0)
    c = Contacts(e, n, h, np.ones(len(e), bool), np.ones(len(e)))
    lv = flat_levels(c, slope_max=0.01, split_m=0.5)
    assert [round(x.y, 2) for x in lv] == [-4.0, 0.0]
    assert lv[0].area_m2 > 29 * 60                # the ramp joined the -4 level


def test_no_row_spans_two_lower_levels_at_two_floors():
    """Two lower levels of one block at two floors (two underside slices):
    a road row naming both is withdrawn like one across a level's own riser
    (``constraints/riser``); moved from the retired ``low_extent`` twin."""
    import types

    from auto_patch_v2.constraints import riser
    from auto_patch_v2.model.constraints import Diff, Source

    def face(i, ref, role, ring):
        return types.SimpleNamespace(id=i, ref=ref, role=role, ring=ring, holes=())
    faces = {0: face(0, "b", "building", (1, 2)), 1: face(1, "b/p1", "building", (3, 4)),
             2: face(2, "b/p2", "building", (6, 7)), 3: face(3, "b/p1#strip", "building", (2, 3)),
             4: face(4, "r", "service_road", (4, 5, 6))}
    pm = types.SimpleNamespace(
        faces=faces, registries=types.SimpleNamespace(landings={
            "b/p1": {"block": "b", "kind": "low_level", "y_lo": -13.0},
            "b/p2": {"block": "b", "kind": "low_level", "y_lo": -11.5}}),
        ring_vertices=lambda ring: ring)
    src = Source("g", "r")
    rows = [Diff(4, 6, 0.01, 1.0, src),            # level to level: withdrawn
            Diff(6, 7, 0.01, 1.0, src),            # inside the extension: kept
            Diff(4, 5, 0.01, 1.0, src)]            # level to the road off it: kept
    counts: dict = {}
    assert riser.riser_exempt(rows, pm, counts) == rows[1:]
    assert counts["riser_rows_withdrawn"] == 1


def test_a_registered_region_on_the_block_does_not_hold_the_level(law):
    """12-04k (2)/(3), stage S2: the reader is the only level source, so a
    level whose area lies largely on a region a kept job registered on the
    block (here a landing) is still read and cut on the root's own faces."""
    e, _n = _grid()
    reg = Registries()
    reg.landings["building7/p9"] = {"kind": "landing", "block": "building7", "gid": 5}
    pads = [Region("building", "building7", box(0, 0, 60, H), None, None, "groundside", "cell"),
            Region("building", "building7/p9", box(60, 0, W, H), None, None, "groundside",
                   "cell")]
    counts: dict = {}
    slice_pads(pads, [], _airport(np.where(e > 40.0, -4.0, 0.0)), law, 0.5, counts, reg=reg,
               seat=_seat())
    lows = {k: v for k, v in reg.landings.items() if v.get("source") == "underside"}
    assert len(lows) == 1 and next(iter(lows.values()))["y_lo"] == -4.0
    assert "low_level_underside_overlaps" not in counts


def _wide_airport(tread: np.ndarray, extra: "np.ndarray | None" = None) -> SimpleNamespace:
    """One unit over a 140 x 60 m grid at the origin (the pad covers its
    west 80 m); ``extra`` a second map of the same unit's group (a deck
    stacked on the first)."""
    def one(t):
        nan = np.full(t.shape, np.nan)
        return SimpleNamespace(unit="u1", plan=np.isfinite(t),
                               layers=Layers(0.0, 0.0, 1.0, np.zeros(t.shape), nan, nan, nan, t))
    maps = {("k",): one(tread)}
    if extra is not None:
        maps[("k2",)] = one(extra)
    return _framed(SimpleNamespace(undersides=maps,
                                   clusters=[SimpleNamespace(id="u1", pids=(1,))]))


def test_a_slice_takes_no_ground_outside_its_pad(law):
    """One-pad review 2026-12-15 row 33 (RULINGS 2026-12-15b): a lower level
    standing almost wholly outside the pad is no slice reaching out (the
    12-04 reading, KATL Terminal F, -11 m) -- what lies outside is a level
    piece minted with the pad (``classify/level_pieces``); the slicer cuts
    inside the pad alone."""
    jj, ii = np.meshgrid(np.arange(140), np.arange(H))
    e = jj + 0.5
    t = np.where(e < 76.0, 0.0, -11.0)
    reg = Registries()
    counts: dict = {}
    out = slice_pads(_pad(), [], _wide_airport(t), law, 0.5, counts, reg=reg, seat=_seat())
    pad = unary_union([r.polygon for r in _pad()])
    for r in out:
        if r.ref.startswith("building7/p"):
            assert r.polygon.difference(pad.buffer(1e-6)).area < 1e-6, r.ref
    assert all(v.get("beyond_m2", 0.0) == 0.0 for v in reg.landings.values())


def test_a_stacked_deck_stands_on_the_lower_ground():
    """One ground per plan cell: a deck at -8 over a road at -11 on one plan
    (two maps of one group) reads -11 there, -8 only where it is alone."""
    from auto_patch_v2.airport.underside_levels import group_contacts
    jj, _ii = np.meshgrid(np.arange(140), np.arange(H))
    e = jj + 0.5
    low = np.where(e < 100.0, -11.0, np.nan)
    deck = np.full(low.shape, -8.0)
    c = group_contacts(_wide_airport(low, deck), {("k",): 5, ("k2",): 5}, {5: 100.0})[5]
    assert len(c.h) == 140 * H
    assert np.all(c.h[c.e < 100.0] == -11.0) and np.all(c.h[c.e > 100.0] == -8.0)


def test_a_crumb_the_cut_leaves_is_the_grounds():
    """lg3bfix (HECA building5): a cut that runs along a mapped road leaves
    0.2 m2 crumbs of the root between the cut and the road; held at the
    root's level they welded the road 9 m up.  A crumb under the level
    floor goes to the ground; a piece the root already had stays."""
    from auto_patch_v2.planar.low_slices import _root_pieces
    from shapely.geometry import box as _b
    R = _b(0, 0, 80, 60).union(_b(90, 0, 95, 5))           # the root, with a 25 m2 piece
    H = _b(0, 0, 10, 60).union(_b(11, 0, 80, 0.5)).union(_b(11, 59.5, 80, 60)) \
        .union(_b(90, 0, 95, 5))                             # two 34.5 m2 rims along the cut
    kept, crumbs = _root_pieces(R, H)
    areas = sorted(round(q.area, 1) for q in kept)
    assert areas == [25.0, 600.0] and crumbs == 2


# ---------------------------------------------------------------------------
# ONE HEIGHT FRAME (SEATING-CONTRACT 3 and 5; MEASURED KSEA building11): a
# group of two anchors whose zeros stand 8.6 m apart
# ---------------------------------------------------------------------------

UP = 8.6


def _two_anchors(low: np.ndarray, high: np.ndarray, **kw) -> SimpleNamespace:
    """The group's landside block ``low`` (its own zero the group's) and its
    apron block ``high`` (its zero ``UP`` over it), each read in its own
    anchor's frame."""
    ap = _framed(_wide_airport(low, high), (100.0, 100.0 + UP))
    for k, v in kw.items():
        setattr(ap, k, v)
    return ap


def _cut(ap, law):
    reg, counts = Registries(), {}
    out = slice_pads(_pad(), [], ap, law, 0.5, counts, reg=reg, seat=_seat())
    return out, reg.landings, counts


def test_two_floors_that_read_zero_in_their_own_frames_are_two_pad_pieces(law):
    """Both floors read 0 in their own anchor's frame: the apron floor is the
    pad's level, the landside floor its own piece ``UP`` under it."""
    e, _n = _grid()
    ap = _two_anchors(np.where(e < 30.0, 0.0, np.nan), np.where(e >= 30.0, 0.0, np.nan))
    out, lands, _c = _cut(ap, law)
    (ref, rec), = lands.items()
    assert (rec["y_level"], rec["y_root"], rec["y_lo"]) == (0.0, UP, -UP)
    piece = unary_union([r.polygon for r in out if r.ref == ref])
    assert piece.bounds[2] <= 30.5 and piece.area > 0.8 * 30 * H
    # the ground under the apron block stays the root's
    root = unary_union([r.polygon for r in out if r.ref == "building7"])
    assert root.contains(box(40, 5, 75, 55))


def test_a_sheet_is_pinned_in_its_groups_frame(law, monkeypatch):
    """The apron block's sloped sheet, read 0..-2.4 m in its own frame, is
    a graded level over the landside floor at its height in the GROUP
    (MEASURED KSEA building11/p6: pinned 8.585 m under the pack)."""
    from auto_patch_v2.constraints.sheet_pins import _root_yk
    from auto_patch_v2.planar import sheet_cut
    monkeypatch.setattr(sheet_cut, "walled_gids", lambda airport, law: frozenset({5}))
    e, _n = _grid()
    ap = _two_anchors(np.where(e < 50.0, 0.0, np.nan),
                      np.where(e >= 50.0, -0.08 * (e - 50.0), np.nan))
    _out, lands, _c = _cut(ap, law)
    (rec,) = (r for r in lands.values() if r["kind"] == "sheet_level")
    assert rec["y_join"] == 0.0
    assert rec["y_hi"] == pytest.approx(UP, abs=0.1)
    assert rec["y_lo"] == pytest.approx(UP - 2.4, abs=0.1)
    assert float(rec["grid"].at(60.0, 30.0)[0]) == pytest.approx(UP - 0.8, abs=0.1)
    seat = SimpleNamespace(faces=((1, "building7", 0.0),))
    assert _root_yk(seat, rec["block"]) == rec["y_join"]


def test_a_floored_ramp_runs_between_its_levels_in_the_groups_frame(law):
    """The apron block's own lower floor 4 m down and the ramp to it (the
    piece table's level and sheet, the record's heights the group's): the
    floor is cut 4 m under the pad, the ramp from the pad to it."""
    from auto_patch_v2.model.group_record import Piece
    e, _n = _grid()
    t = np.interp(e, (30.0, 70.0), (-4.0, 0.0))
    lo, hi = UP - 4.0, UP

    def ring(x0, x1):
        return ((0.0, x0), (0.0, x1), (float(H), x1), (float(H), x0), (0.0, x0))
    pieces = (Piece("level", lo, lo, 1800.0, (ring(0.0, 30.0),), (0, 0)),
              Piece("sheet", hi, lo, 2400.0, (ring(30.0, 70.0),), (0, 0)))
    rec = SimpleNamespace(gid=5, pieces=pieces, root_y=UP, levels=(), excepted=False,
                          door_line=None)
    low = np.full(e.shape, np.nan)
    ap = _two_anchors(low, t, group_records=(rec,),
                      frame=SimpleNamespace(entry=lambda: (lambda lon, lat: (lon, lat))))
    _out, lands, _c = _cut(ap, law)
    (flat,) = (r for r in lands.values() if r["kind"] == "low_level")
    (ramp,) = (r for r in lands.values() if r["kind"] == "sheet_level")
    assert flat["y_lo"] == pytest.approx(-4.0, abs=0.26)
    assert flat["y_root"] == pytest.approx(UP, abs=0.26)
    assert (ramp["y_join"], ramp["y_floor"]) == (pytest.approx(hi), pytest.approx(lo))
    assert float(ramp["grid"].at(50.0, 30.0)[0]) == pytest.approx(UP - 2.0, abs=0.2)


def test_an_addition_on_the_lower_floor_is_cut_from_that_floor(law):
    """KPHX T4's shape: the group's root pad on the apron block; an outline
    addition whose cells stand on the landside floor is AT that floor (the
    seat's read, ``group_floor``), never a slice ``UP`` under it."""
    e, _n = _grid()
    ap = _two_anchors(np.where(e < 30.0, 0.0, np.nan), np.where(e >= 30.0, 0.0, np.nan))
    pads = [Region("building", "building7", box(30, 0, W, H), None, None, "groundside", "cell"),
            Region("building", "building9", box(0, 0, 30, H), None, None, "groundside", "cell")]
    reg = Registries()
    slice_pads(pads, [], ap, law, 0.5, {}, reg=reg, seat=_seat(), adds={"building9"})
    assert not reg.landings


def test_a_map_with_no_group_frame_is_counted_and_never_read(law):
    e, _n = _grid()
    ap = _two_anchors(np.where(e < 30.0, -4.0, np.nan), np.where(e >= 30.0, 0.0, np.nan))
    ap.water[("k",)].zero = None
    _out, lands, counts = _cut(ap, law)
    assert not lands and counts["low_level_unframed_maps"] == 1
    assert counts["low_level_unframed_list"] == "u1"

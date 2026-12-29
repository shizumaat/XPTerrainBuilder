"""Twin for the wall-face layer (#2356): ``tools/harness/drawn_walls.py`` and
the ``wall_face_step`` family.  A synthetic cut 10 m wide and 4 m deep
between two walls 0.35 m thick, the ground's drop placed inside the wall or
in front of its face."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
import shapely

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "tools" / "harness"), str(HERE.parent / "tools")]

import drawn_site as ds  # noqa: E402
import drawn_walls as DW  # noqa: E402
from check_grade_lib.families import wall_face_step as WF  # noqa: E402
from check_grade_lib.rows import Way  # noqa: E402

LAT, LON, HALF, DEEP, THICK, LONG = 47.0, 8.0, 5.0, 4.0, 0.35, 30.0


def _sheet(profile, n0=-LONG, n1=LONG):
    """Triangles of a (e, z) profile swept north."""
    out = []
    for (ea, za), (eb, zb) in zip(profile, profile[1:], strict=False):
        a, b, c, d = (ea, n0, za), (eb, n0, zb), (eb, n1, zb), (ea, n1, za)
        out += [(a, b, c), (a, c, d)]
    return np.array(out, float)


def _ground(low, high):
    """The drop's foot ``low`` and head ``high`` metres outside the face."""
    return _sheet([(-40, DEEP), (-HALF - high, DEEP), (-HALF - low, 0.0),
                   (HALF + low, 0.0), (HALF + high, DEEP), (40, DEEP)])


def _walls(foot=-0.5, rail=False):
    parts = [_sheet([(s * HALF, foot), (s * HALF, DEEP), (s * (HALF + THICK), DEEP)])
             for s in (-1, 1)]
    if rail:
        parts += [_sheet([(s * (HALF + x), DEEP - 0.3), (s * (HALF + x + 1e-4), DEEP + 1.5)])
                  for s in (-1, 1) for x in (0.12, 0.22)]
    return np.concatenate(parts)


def _rows(ground, solids):
    frame = ds.Frame(LAT, LON)
    ring = [(-HALF, -20.0), (HALF, -20.0), (HALF, 20.0), (-HALF, 20.0), (-HALF, -20.0)]
    rim = [tuple(map(float, frame.leave(e, n))) for e, n in ring]
    return DW.site_rows([rim], frame, 60.0, ground, solids)


@pytest.mark.parametrize("rail", [False, True])
def test_the_drop_in_front_of_the_face_fails_and_is_measured(rail):
    rows = _rows(_ground(-1.0, 0.0), _walls(rail=rail))
    assert len(rows) == 25
    for r in rows:
        assert r["verdict"] == "FAIL"
        assert r["hidden_cm"] == pytest.approx(398, abs=2)
        assert r["reach_m"] == pytest.approx(0.99, abs=0.02)
        assert r["thick_m"] == pytest.approx(THICK, abs=0.01)
        assert r["outside_cm"] == pytest.approx(0, abs=0.1)


def test_the_drop_inside_the_wall_passes():
    rows = _rows(_ground(0.03, THICK), _walls())
    assert rows and all(r["verdict"] == "PASS" for r in rows), rows[0]


def test_a_rise_that_starts_outside_the_wall_is_not_flush():
    rows = _rows(_ground(0.03, THICK + 0.4), _walls())
    assert rows and all(r["fails"] == [f"outside ground {r['outside_cm']:+.0f} cm at the wall"]
                        for r in rows)


def test_a_cut_without_a_wall_face_reports_nothing():
    assert _rows(_ground(-1.0, 1.0), np.zeros((0, 3, 3))) == []
    # a building beside the cut: its foot never reaches the floor
    assert _rows(_ground(-1.0, 1.0), _walls(foot=DEEP - 0.5)) == []
    assert DW.wall_layer([("s", LAT, LON, 50.0)], [], np.zeros((0, 3, 3)), [], None, None) is None


@pytest.mark.parametrize("why, low, high, gap, tight", [
    ("at the back of the wall", 0.03, THICK, None, None), ("in the wall", 0.03, 0.2, None, None),
    ("a gap behind it", THICK + 1.0, THICK + 1.5, 1.35, None),
    ("a thin wall's step needs that", 0.03, 0.5, None, 0.0),
    ("a kerb in front of it", THICK + 1.0, THICK + 1.5, 1.35, None),
    ("a solid as wide as the gap", 0.03, 2.2, None, None),
    ("no wall", 1.0, 1.5, None, None)])
def test_the_upper_ground_reaches_the_back_of_the_wall(why, low, high, gap, tight):
    """KPHX 33.436200,-112.000876: the apron ended 1.5 m behind the wall along the road."""
    solids = np.concatenate([_walls(), *(_sheet([(s * (HALF + THICK), -0.5), (
        s * (HALF + THICK) + 1e-4, DEEP)]) for s in (-1, 1))])
    if why.startswith("a thin"):
        solids = np.concatenate([_sheet([(s * HALF, -0.5), (s * HALF + 1e-4, DEEP)])
                                 for s in (-1, 1)])
    if "kerb" in why:
        solids = np.concatenate([solids, *(_sheet([(s * (HALF - 0.45), 0.0), (
            s * (HALF - 0.45) + 1e-4, 0.4)]) for s in (-1, 1))])
    if "solid" in why:                          # (its back runs on up, a building's)
        solids = np.concatenate([_sheet([(s * (HALF + x), -0.5), (s * (HALF + x) + 1e-4, z)])
                                 for s in (-1, 1) for x, z in ((0.0, DEEP + 1.0), (2.2, 15.0))])
    if why == "no wall":
        solids = solids + (0.0, 0.0, DEEP)
    # (one wall object on each side: x < 0 is the first)
    owner = (solids[:, :, 0].mean(axis=1) > 0).astype(int)
    got = DW.gap_rows(_ground(low, high), solids, owner, ds.Frame(LAT, LON), 20.0,
                      lambda e, n: "plan" if e < 0.0 else "open")
    gaps, tights = got["gaps"], got["tight"]
    assert got["by_high"] == ({} if gap is None else {"plan": gaps[0]["m"], "open": gaps[1]["m"]})
    assert (got["held_m"] > 60) == (why != "no wall")
    assert [g["gap_m"] for g in gaps] == ([] if gap is None else [pytest.approx(gap, abs=0.06)] * 2)
    assert [g["gap_m"] for g in tights] == (
        [] if tight is None else [pytest.approx(tight, abs=0.06)] * 2)
    assert all(g["drop_m"] == pytest.approx(DEEP) and g["m"] > 30 for g in gaps)


@pytest.mark.parametrize("why, faces, low, high, want", [
    ("both ends at the wall", (0.0, 0.35), 0.0, 0.5, ("at", 0.0)),
    ("a thick one", (0.0, 1.2), 0.0, 1.2, ("at", 0.0)),
    ("the low ground a little inside it", (0.0, 1.2), 0.3, 1.2, ("at", 0.0)),
    ("the strip in front of it", (0.0, 0.35), -1.0, 0.35, ("front", 1.0)),
    ("the high ground short of it", (0.0, 0.35), 0.0, 1.5, ("behind", 1.0)),
    ("no wall", (), 0.0, 1.0, ("none", 0.0))])
def test_the_strip_of_the_map_stands_at_the_wall(why, faces, low, high, want):
    solids = np.concatenate([np.zeros((0, 3, 3)), *(
        _sheet([(x, -0.5), (x + 1e-4, DEEP)]) for x in faces)])
    for flip in (False, True):                  # (the strip is named after either side)
        def beside(p, _out, flip=flip):
            return (0.0, "plan", "high" if flip else "low") if p[0] < low else (
                4.0, "cell", "low" if flip else "high")
        rows = DW.strip_rows(shapely.box(low, -10.0, high, 10.0), "low", beside,
                             lambda p, r: (solids, np.zeros(len(solids))))
        rows = [q for q in rows if abs(q[1]) < 9.6]
        assert 19 <= len(rows) <= 20 and {q[4] for q in rows} == {"cell"}
        assert {q[2] for q in rows} == {want[0]}
        assert all(q[3] == pytest.approx(want[1], abs=0.02) for q in rows)


def test_a_patch_s_step_is_the_ground_left_open_between_two_faces():
    """A patch draws no face in a step: it read none of them and passed (KPHX, 2026-12-29)."""
    from types import SimpleNamespace as N
    plans = [shapely.box(-20.0, 0.0, 0.0, 30.0), shapely.box(1.0, 0.0, 20.0, 30.0),
             shapely.box(-20.0, 30.0, 20.0, 40.0)]
    tris = [np.array(t.exterior.coords[:3]) for p in plans for t in shapely.get_parts(
        shapely.constrained_delaunay_triangles(p))]
    level = [0.0, 0.0, 4.0, 4.0, 4.0, 4.0]
    kx = ds.K_LAT * np.cos(np.radians(LAT))
    f = N(tris=np.array(tris), tz=np.repeat(level, 3).reshape(-1, 3), kx=kx,
          faces=[("", "", p) for p in plans])
    got = DW._patch_ground(f, LAT, LON)
    assert len(got) == len(tris) + 2
    e, n = ds.Frame(LAT, LON).enter(got[:, :, 1], got[:, :, 0])
    crests = [p for p, _d in DW._crests(np.stack([e, n, got[:, :, 2]], axis=2), 99.0)]
    assert len(crests) >= 29 and all(p[0] == pytest.approx(1.0, abs=0.1) for p in crests)


def test_moved_compares_with_a_control_that_read_the_layer():
    site = {"site": "s", "verdict": "FAIL", "failed": 3, "hidden_max_cm": 50.0, "reach_max_m": 0.5}
    layer = {"sites": [site]}
    assert DW.moved(layer, None, 0.05) == [] == DW.moved(layer, layer, 0.05)
    assert DW.moved(layer, {"sites": [dict(site, hidden_max_cm=40.0)]}, 0.05)
    more = {"sites": [dict(site, gaps=[{"m": 9}])]}
    assert DW.moved(more, layer, 0.05) and not DW.moved(layer, more, 0.05)


# -- the law family ----------------------------------------------------------

def _line(e):
    f = ds.Frame(LAT, LON)
    return [tuple(map(float, f.leave(e, n))) for n in (-12.0, 12.0)]


def _family(low, high):
    f = ds.Frame(LAT, LON)
    nodes = dict(zip("abcd", _line(HALF + low) + _line(HALF + high), strict=True))
    ways = [Way("1", "tunnel_trench", "", "", ["a", "b"], [0, 0], {})]
    rims = [Way("2", "", "", "", ["c", "d"], [4, 4], {})]
    recs = [{"ref": "basin:0", "face": _line(HALF), "behind": "right",
             "high": _line(HALF + THICK)}]
    return WF.check_wall_face_step(recs, nodes, ways, rims,
                                   lambda la, lo: tuple(map(float, f.enter(la, lo))))


def test_wall_face_step_reads_the_rings_against_the_true_lines():
    assert _family(0.035, THICK) == []
    assert {r.reading for r in _family(-1.0, THICK)} == {"low basin:0"}
    assert {r.reading for r in _family(0.2, THICK)} == {"low basin:0"}
    assert {r.reading for r in _family(0.035, THICK - 0.2)} == {"high basin:0"}


def test_without_wall_lines_the_family_is_not_measured_and_counts_nothing():
    assert WF.check_wall_face_step(None, {}, [], [], None) == []
    assert "NOT MEASURED" in WF.not_measured(None, [object()])
    assert WF.not_measured([], [object()]) is None and WF.not_measured(None, []) is None

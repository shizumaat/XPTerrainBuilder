"""``tools/harness/handover_check.py``: each screen finds its fault in a made-up airport
and stays silent on the same place built right."""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools" / "harness"), str(ROOT / "tools"), str(ROOT / "src")]

import handover_check as HC  # noqa: E402

BOX = (9.999, 49.9994, 10.001, 50.0006)


def _quad(a, b, c, d):
    """Two triangles drawn from the side ``a, b, c, d`` runs clockwise on."""
    return [[a, b, c], [a, c, d]]


def _level(e0, n0, e1, n1, z):
    return _quad((e0, n0, z), (e0, n1, z), (e1, n1, z), (e1, n0, z))


def _box(e0, n0, e1, n1, lo, hi):
    p = [(e0, n0), (e0, n1), (e1, n1), (e1, n0)]
    out = _level(e0, n0, e1, n1, hi)
    for a, b in zip(p, p[1:] + p[:1], strict=True):
        out += _quad((*a, lo), (*b, lo), (*b, hi), (*a, hi))
    return out


def _ground(height):
    """A 1 m grid of ground ``height(e, n)`` over the airport, a cliff inside one cell."""
    x = np.arange(-80.0, 80.1, 1.0)
    e, n = np.meshgrid(x, x)
    z = np.vectorize(height)(e, n).astype(float)
    p = np.stack([e, n, z], -1)
    a, b, c, d = p[:-1, :-1], p[1:, :-1], p[1:, 1:], p[:-1, 1:]
    return np.concatenate([np.stack(t, -2).reshape(-1, 3, 3) for t in ((a, b, c), (a, c, d))])


def _airport(tmp, height, models):
    """The products as :func:`HC.load` leaves them."""
    out = str(tmp)
    tris = [np.asarray(m, float) for m in models.values()] or [np.zeros((0, 3, 3))]
    own = np.repeat(np.arange(len(models)), [len(t) for t in tris[:len(models)]])
    cells = {}
    for name, t in (("ground", _ground(height)), ("solids", np.concatenate(tris))):
        order, cells[name + "_key"], cells[name + "_box"] = HC.in_cells(t)
        np.save(os.path.join(out, f"{name}.npy"), t[order].astype(np.float32))
        if name == "solids":
            np.save(os.path.join(out, "owner.npy"), own[order].astype(np.int32))
    np.savez(os.path.join(out, "cells.npz"), **cells)
    for name, what in (("objects", [{"name": m, "reach": 30.0} for m in models]), ("box", BOX)):
        (tmp / f"{name}.json").write_text(json.dumps(what), encoding="utf-8", newline="\n")
    for k in range(2):
        HC.strip(out, k, 2)
    return HC.Grid(out, 2)


DECK = _box(-20, -8, 20, 8, 109, 110)


def _trench(e, n):
    return 104.0 if abs(e) < 16 else 110.0


@pytest.mark.parametrize("top,faults", [(114.0, 1), (108.0, 0)])
def test_a_wall_up_through_a_deck_is_found_and_one_under_it_is_not(tmp_path, top, faults):
    grid = _airport(tmp_path, _trench, {"deck": DECK, "wall": _box(-1.5, -7, 1.5, 7, 104, top)})
    got = HC.walls_through_decks(grid)
    assert len(got) == faults
    if faults:
        assert got[0]["size"] == pytest.approx(4.0) and "wall stands" in got[0]["what"]


@pytest.mark.parametrize("west,faults", [(107.0, 1), (110.0, 0)])
def test_ground_off_one_end_of_a_deck_is_found(tmp_path, west, faults):
    grid = _airport(tmp_path, lambda e, n: 104.0 if abs(e) < 16 else west if e < 0 else 110.0,
                    {"deck": DECK})
    got = HC.deck_ends_off_the_ground(grid)
    assert len(got) == faults
    if faults:
        assert got[0]["size"] == pytest.approx(3.0)


def test_the_top_of_a_wall_is_no_deck(tmp_path):
    """KPHX 33.436185,-112.001950: a parapet 1 m over the apron behind it."""
    grid = _airport(tmp_path, lambda e, n: 109.0 if abs(n) > 26 or e > 1 else 104.0,
                    {"wall": _box(-1.2, -26, 1.2, 26, 100, 110),
                     "low": _level(-9, -26, -1, 26, 105)})
    assert HC.deck_ends_off_the_ground(grid) == []


def test_two_builds_of_an_airport_are_read_on_one_grid(tmp_path):
    """KPHX 33.436553,-111.987633: a patch half a metre wider moved the grid."""
    box = []
    for k in range(2):
        (tmp_path / f"{k}.osm").write_text("".join(
            f"<node lat='{a}' lon='{b + k * 5e-6}'/>" for a, b in ((33.4217, -112.0471),
                                                                  (33.4449, -111.9773))),
                                           encoding="utf-8", newline="\n")
        box.append(HC.patch_box([tmp_path / f"{k}.osm"]))
    assert box[0] == box[1] == (-112.048, 33.42, -111.976, 33.446)


def test_a_canopy_over_level_ground_is_no_deck(tmp_path):
    grid = _airport(tmp_path, lambda e, n: 107.0, {"canopy": DECK})
    assert HC.deck_ends_off_the_ground(grid) == []


@pytest.mark.parametrize("pad,faults", [(104.0, 1), (100.0, 0)])
def test_a_building_on_a_plateau_of_its_own_is_found(tmp_path, pad, faults):
    grid = _airport(tmp_path, lambda e, n: pad if max(abs(e), abs(n)) < 24 else 100.0,
                    {"hall": _box(-18, -18, 18, 18, pad, pad + 8)})
    got = HC.buildings_off_their_apron(grid)
    assert len(got) == faults
    if faults:
        assert got[0]["size"] == pytest.approx(4.0, abs=0.1) and got[0]["what"].startswith("hall")


def test_ground_over_part_of_a_road_is_found(tmp_path):
    grid = _airport(tmp_path, lambda e, n: 101.0 if 4 <= e <= 12 and abs(n) < 5 else 99.0,
                    {"road": _level(-30, -6, 30, 6, 100.0)})
    got = HC.ground_through_decks(grid)
    assert len(got) == 1 and got[0]["size"] == pytest.approx(1.0)


@pytest.mark.parametrize("back,kinds", [(0.2, {"held"}), (3.2, {"gap"}), (None, {"bare"})])
def test_a_step_is_held_open_or_bare(tmp_path, back, kinds):
    models = {} if back is None else {"wall": _box(back, -40, back + 1.0, 40, 98, 106)}
    _airport(tmp_path, lambda e, n: 105.0 if e <= 0 else 99.0, models)
    port = HC.Airport(str(tmp_path))
    rows = [q for q in HC.steps(str(tmp_path), 0, 1) if abs(q[1]) < 30]
    assert len(rows) > 40 and {q[2] for q in rows} == kinds
    faults = HC._step_faults(rows, port.fr)
    assert {k for k, v in faults.items() if v} == kinds - {"held"}


def test_products_without_objects_are_refused(tmp_path, monkeypatch):
    nav = tmp_path / "t" / "Earth nav data" / "+50+010"
    nav.mkdir(parents=True)
    with pytest.raises(FileNotFoundError):
        HC.read_tile(str(tmp_path), str(tmp_path / "t"), "", BOX)
    (nav / "+50+010.dsf").write_bytes(b"")
    monkeypatch.setattr(HC.DS, "dsftool", lambda: "")
    monkeypatch.setattr(HC.DS, "tile_triangles", lambda *_a: np.ones((1, 3, 3)))
    monkeypatch.setattr(HC.DS, "pack_rows", lambda *_a: [])
    with pytest.raises(ValueError, match="0 objects"):
        HC.read_tile(str(tmp_path), str(tmp_path / "t"), "", BOX)


def test_one_point_over_all_its_neighbours_is_a_spike(tmp_path):
    _airport(tmp_path, lambda e, n: 103.0 if (e, n) == (10.0, 10.0) else 100.0, {})
    got = HC.spikes(str(tmp_path))
    assert [q["size"] for q in got] == [3.0]


def test_patch_edges_crossing_at_two_heights_are_named(tmp_path):
    def ring(first, z, pts):
        ids = [first - k for k in range(4)]
        nodes = "".join(f"<node id='{i}' lat='{50 + n * 1e-5:.7f}' lon='{10 + e * 1e-5:.7f}'>"
                        f"<tag k='alt_abs' v='{z}'/></node>\n"
                        for i, (e, n) in zip(ids, pts, strict=True))
        return nodes, f"<way id='{first - 9}'>" + "".join(
            f"<nd ref='{i}'/>" for i in [*ids, ids[0]]) + "<tag k='role' v='apron'/></way>\n"
    square = [(0, 0), (0, 40), (40, 40), (40, 0)]
    path = tmp_path / "p.osm"
    for z, crosses in ((100.0, 0), (101.0, 2)):
        a, b = ring(-1, 100.0, square), ring(-101, z, [(e + 20, n + 20) for e, n in square])
        path.write_text("<osm>" + a[0] + b[0] + a[1] + b[1] + "</osm>", encoding="utf-8",
                        newline="\n")
        assert len(HC.crossings(str(path))) == crosses


# -- the verdict ---------------------------------------------------------------

def _rows(port, looked, faults=()):
    rows = [{"name": "X", "line": 7, "must": "", "places": [(50.0, 10.0)]},
            {"name": "X", "line": 8, "must": "", "places": []}]
    return [r["verdict"] for r in HC.judge_rows(port, rows, list(faults), looked)]


def test_a_row_passes_only_on_a_look_that_still_holds(tmp_path):
    _airport(tmp_path, lambda e, n: 100.0, {})
    port = HC.Airport(str(tmp_path))
    ok = {"rows": [{"lat": 50.0, "lon": 10.0, "seen": "pass", "why": "", "ground": [100.0] * 3}]}
    fault = {"check": "gap", "what": "slot", "lat": 50.00005, "lon": 10.0}
    assert _rows(port, {}) == ["NOT READ", "NOT READ"]
    assert _rows(port, ok) == ["PASS", "NOT READ"]
    assert _rows(port, ok, [fault])[0] == "FAIL"
    long = dict(fault, lat=50.001, along=[[50.001, 10.0], [50.00005, 10.0]])
    assert _rows(port, ok, [long])[0] == "FAIL"
    moved = {"rows": [dict(ok["rows"][0], ground=[101.0] * 3)]}
    assert _rows(port, moved)[0] == "NOT READ"
    assert _rows(port, {"rows": [dict(ok["rows"][0], seen="fail")]})[0] == "FAIL"


def test_a_fault_found_right_by_eye_stays_right_while_no_worse():
    looked = {"hits": [{"check": "bare", "lat": 50.0, "lon": 10.0, "size": 3.0, "why": "a bank"}]}
    hit = {"lat": 50.0, "lon": 10.0001, "size": 3.1}
    assert HC.seen_fine("bare", hit, looked) == "a bank"
    assert HC.seen_fine("gap", hit, looked) is None
    assert HC.seen_fine("bare", dict(hit, size=4.0), looked) is None


def test_a_check_that_did_not_run_fails():
    assert HC.report("X", [], [], {})[-1].startswith("PASS")
    lines = HC.report("X", [], [], {"walls": "boom"})
    assert "DID NOT RUN: boom" in lines[0] and lines[-1].startswith("FAIL")

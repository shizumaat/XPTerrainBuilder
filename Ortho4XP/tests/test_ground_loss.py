"""``tools/harness/ground_loss.py``: each of its seven checks finds its own made-up loss and
stays silent where nothing was lost; the replay refuses what the app refuses."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools" / "harness"), str(ROOT / "tools"), str(ROOT / "src")]

import drawn_site as DS  # noqa: E402
import ground_loss as GL  # noqa: E402
from auto_patch_v2.airport import authored_ground as AG  # noqa: E402
from auto_patch_v2.emit.ring_fold import FAMILY_RING_FOLD  # noqa: E402
from auto_patch_v2.emit.surface import GradedSurface  # noqa: E402
from auto_patch_v2.geom.authored_ground import Ground, Shape  # noqa: E402

LAT, LON = 40.0, -100.0
FR = DS.Frame(LAT, LON)
FILE = "0123456789abcdef"

#: the airport: a road 5 m under an apron, a wall one metre thick between them, a pad of
#: his behind, a runway beside: ``name: (role, side, box e0 n0 e1 n1, height)``
AIRPORT = {"road": ("service_road", "groundside", (0, 0, 100, 20), 95.0),
           "apron": ("apron", "airside", (0, 21, 100, 60), 100.0),
           "pad": ("object_pad", "airside", (0, 60, 100, 90), 100.0),
           "runway": ("runway", "airside", (0, 90, 100, 120), 100.0)}


def _ring(box):
    """A box's corners and points along it, every ten metres."""
    e0, n0, e1, n1 = box
    out = []
    for a, b in (((e0, n0), (e1, n0)), ((e1, n0), (e1, n1)), ((e1, n1), (e0, n1)),
                 ((e0, n1), (e0, n0))):
        k = max(int(np.hypot(b[0] - a[0], b[1] - a[1]) // 10), 1)
        out += [(a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k) for i in range(k)]
    return out


def _product(tmp_path, name, faces, shift=0.0, **side):
    """The folder of one build: ``faces`` as :data:`AIRPORT`, a height a number or a
    function of the point, a fifth entry the ring itself."""
    folder = tmp_path / name
    folder.mkdir()
    verts, out = [], []
    for i, (ref, (role, where, box, z, *own)) in enumerate(faces.items()):
        ids = []
        for p in own[0] if own else _ring(box):
            la, lo = FR.leave(*p)
            ids.append(len(verts))
            verts.append([len(verts), float(la), float(lo), float(z(*p) if callable(z) else z)])
        out.append({"id": i, "role": role, "ref": ref, "ring": ids, "holes": [], "side": where,
                    "code_number": 4, "code_letter": "E"})
    doc = {"schema": "auto_patch_v2.graded_surface/1", "icao": "KTST", "ruleset": "faa",
           "frame": {"origin": [LAT, LON], "identity_dp": 11,
                     "crs": f"+proj=tmerc +lat_0={LAT} +lon_0={LON} +k=1 +ellps=WGS84 +units=m"},
           "vertices": verts, "faces": out, "breaklines": [], "provenance": {"pack": "none"}}
    if shift is not None:
        side["authored_ground"] = {"file": FILE, "shifts": {"0": shift}}
    (folder / "KTST.graded.json").write_text(json.dumps(doc), encoding="utf-8", newline="")
    (folder / "KTST_auto.patch.osm.axes.json").write_text(
        json.dumps(side), encoding="utf-8", newline="")
    return GL.Product(str(folder), "KTST", FR)


@pytest.fixture
def pair(tmp_path):
    """``pair(road=..., ...)``: the airport, and the same with those faces changed."""
    def make(shift=0.0, **change):
        new = {k: v for k, v in {**AIRPORT, **change}.items() if v is not None}
        return _product(tmp_path, "base", AIRPORT), _product(tmp_path, "new", new, shift)
    return make


def _moved(name, z):
    role, side, box, _z = AIRPORT[name]
    return (role, side, box, z)


def _ll(e, n):
    return [float(v) for v in FR.leave(e, n)]


WALL = {"icao": "KTST", "name": "his wall",
        "at": [[*_ll(e, 20.0), 0.0, 1.0] for e in range(10, 90)]}


def _near(row, e, n, far=8.0):
    return np.hypot(*(np.array(FR.enter(row["lat"], row["lon"])) - (e, n))) <= far


def test_nothing_lost_passes(pair, monkeypatch):
    _his(monkeypatch)
    got = GL.compare(*pair(), [WALL], [_row(50.0, 23.0)], "a pack")
    assert [c.name for c in got if not c.ok] == []
    assert len(got) == 10 and not any(c.differ for c in got)


# -- 1, the places -------------------------------------------------------------

@pytest.mark.parametrize(("change", "said"), [
    ({"apron": _moved("apron", lambda e, n: min(100.0, 95.0 + (n - 21.0) / 4.0))}, "bank"),
    ({"road": None}, "no ground"),
    ({"road": ("service_road", "groundside", (0, 0, 100, 18), 95.0)}, "gap of 1.0 m -> 3.2"),
    ({"apron": _moved("apron", 97.0)}, "the step is 2.0 m, was 5.0"),
    ({"apron": ("apron", "airside", (0, 27, 100, 60), 100.0),
      "ramp": ("service_road", "groundside", (0, 21, 100, 27), lambda e, n: 97.0 + (n - 21) / 2)},
     "the step is 2.0 m of 5.0, the rest a slope"),
])
def test_a_wall_that_lost_its_step(pair, change, said):
    c = GL.at_walls(*pair(**change), [WALL])
    assert not c.ok and said in c.lost[0]["what"] and _near(c.lost[0], 50.0, 20.0)
    assert c.lost[0]["size"] == 80.0


def test_a_short_stretch_of_a_wall_is_a_place_of_its_own(pair):
    """An average would hide it: 10 m of 80."""
    c = GL.at_walls(*pair(road=("service_road", "groundside", None, 95.0, [
        (0, 0), (100, 0), (100, 20), (40, 20), (40, 10), (30, 10), (30, 20), (0, 20)])), [WALL])
    assert [r["size"] for r in c.lost] == [pytest.approx(10.0, abs=2.0)]
    assert _near(c.lost[0], 35.0, 20.0)


def _row(e, n):
    return {"line": 7, "name": "KTST wall", "places": [tuple(_ll(e, n))]}


def test_a_must_pass_row_behind_its_wall_and_one_on_level_ground(pair):
    ramp = {"apron": ("apron", "airside", (0, 29, 100, 60), 100.0), "ramp": (
        "service_road", "groundside", (0, 21, 100, 29), lambda e, n: 97.0 if n < 28 else 100.0)}
    c = GL.at_rows(*pair(**ramp, runway=None,
                         high=("object_pad", "airside", (0, 90, 50, 120), 100.0),
                         low=("object_pad", "airside", (50, 90, 100, 120), 98.0)),
                   [_row(50.0, 24.0), _row(50.2, 105.0)])
    assert [r["what"].split(": ")[1] for r in c.lost] == [
        "the step is 2.0 m of 5.0, the rest a slope",
        "flat -> step of 2.0 m"]


def _his(monkeypatch):
    """His height file: the road's floor and his pad, both at the heights built."""
    def ring(b):
        return tuple((float(x), float(y)) for x, y in
                     ((b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])))
    shapes = (Shape("floor", 0, 0, ring((0, 0, 100, 20)), (95.0,) * 4),
              Shape("pad", 0, 1, ring((0, 21, 100, 90)), (100.0,) * 4))
    monkeypatch.setattr(AG, "read", lambda _root, _xy: Ground("f", FILE, "", shapes, {}))


def test_a_step_the_author_states(pair, monkeypatch):
    _his(monkeypatch)
    base, new = pair(apron=_moved("apron", lambda e, n: 100.0 if e < 50 else 95.1))
    his, his_new, _why = GL.author_ground("a pack", base, new)
    c = GL.at_stated(base, new, his, his_new)
    assert not c.ok and all(r["lon"] > _ll(45.0, 0.0)[1] for r in c.lost)


# -- 2 and 3, the ground -------------------------------------------------------

def test_ground_no_longer_graded(pair):
    c = GL.still_graded(*pair(road=("service_road", "groundside", (0, 0, 70, 20), 95.0)))
    assert [r["size"] for r in c.lost] == [pytest.approx(29.5 * 19.5, rel=0.1)]
    assert _near(c.lost[0], 85.0, 10.0, 15.0)


def test_the_authors_ground_moved_off_his_level(pair, monkeypatch):
    _his(monkeypatch)
    base, new = pair(pad=_moved("pad", 101.0))
    his, his_new, _why = GL.author_ground("a pack", base, new)
    c = GL.author_used(base, new, his, his_new)
    assert len(c.lost) == 1 and "+1.00 m off his level" in c.lost[0]["what"]
    assert _near(c.lost[0], 50.0, 75.0)


def test_the_authors_ground_dropped_altogether(pair, monkeypatch):
    """No record of it: every one of his heights gone fails, whatever the ground reads,
    and it fails where the base had dropped it too."""
    _his(monkeypatch)
    base, new = pair(shift=None)
    assert [c.name for c in GL.compare(base, new, pack="a pack") if not c.ok] == ["author's ground"]
    assert "used none of it" in GL.author_used(base, new, *GL.author_ground("p", base, new)[:2]
                                               ).lost[0]["what"]
    both = {c.name: c for c in GL.compare(new, new, pack="a pack")}
    assert "neither product used it" in both["author's ground"].lost[0]["what"]


# -- 4, 5 and 6, the airport ---------------------------------------------------

def test_aircraft_pavement_moved_and_a_threshold(tmp_path):
    lat, lon = _ll(0.0, 100.0)
    pins = {"runway_end_pins": [{"end": "09", "lat": lat, "lon": lon}]}
    base = _product(tmp_path, "base", AIRPORT, **pins)
    small = _product(tmp_path, "small", {**AIRPORT, "apron": _moved("apron", 100.04)}, **pins)
    new = _product(tmp_path, "new", {**AIRPORT, "runway": _moved(
        "runway", lambda e, n: 100.0 + (0.3 if e == 0 and n == 100 else 0.0))}, **pins)
    assert GL.pavement(base, small).ok
    said = [r["what"] for r in GL.pavement(base, new).lost]
    assert said == ["pavement moved +0.30 m (1 points)", "threshold 09: 100.00 -> 100.30 m"]


def test_new_steep_ground_is_lost_only_off_walls_and_models(tmp_path):
    base = _product(tmp_path, "base", AIRPORT)
    bump = {**AIRPORT, "pad": _moved("pad", lambda e, n: 103.0 if (e, n) == (50, 90) else 100.0)}
    c = GL.steep(base, _product(tmp_path, "new", bump), [])
    assert len(c.lost) == 1 and _near(c.lost[0], 50.0, 90.0)
    ring = [_ll(40, 90), _ll(60, 90)]
    walled = {"retaining_walls": [{"outline_ll": [ring]}]}
    assert GL.steep(_product(tmp_path, "b2", AIRPORT, **walled),
                    _product(tmp_path, "n2", bump, **walled), []).ok
    late = GL.steep(base, _product(tmp_path, "n3", bump, **walled), [])
    assert late.ok and len(late.differ) == 1        # only the candidate has a wall there


def test_a_road_lifted_off_the_survey_on_a_ramp_is_lost_and_a_pad_is_not(tmp_path):
    """HECA 30.111687,31.392762 (2026-12-31): a road junction 8.7 m up with ramps down on
    every side passed all seven checks."""
    def survey(_x, y):
        return np.where(np.asarray(y) < 20.5, 95.0, 100.0)
    base = _product(tmp_path, "base", AIRPORT)
    up = {**AIRPORT, "road": _moved("road", lambda e, n: 95.0 + 8.0 * max(1 - abs(e - 50) / 50, 0)),
          "pad": _moved("pad", 109.0)}
    c = GL.off_survey(base, _product(tmp_path, "new", up), survey)
    assert len(c.lost) == 1 and _near(c.lost[0], 50.0, 10.0, 15.0)
    assert c.lost[0]["what"].startswith("0.0 -> 7.") and "under buildings" in c.said[1]
    assert GL.off_survey(_product(tmp_path, "b2", up), base, survey).ok     # back onto it
    # (what could not be read is no pass)
    assert not GL.off_survey(base, base, "no survey: cold").ok


BOW_TIE = ("object_pad", "airside", None, 100.0, [(0, 60), (100, 90), (100, 60), (0, 90)])


def test_a_defect_the_app_refuses(tmp_path):
    band = {"ground_envelope": [90.0, 110.0]}
    base = _product(tmp_path, "base", AIRPORT, **band)
    bad = {**AIRPORT, "pad": BOW_TIE, "apron": _moved("apron", 0.0)}
    new = _product(tmp_path, "new", bad, **band)
    c = GL.defects(base, new)
    said = " ".join(r["what"] for r in c.lost)
    assert not c.ok and FAMILY_RING_FOLD in said and "sentinel_elevation" in said
    assert GL.defects(new, base).ok


def test_the_replay_says_the_defect_and_exits_non_zero(pair, capsys, monkeypatch, tmp_path):
    """The app refuses an airport on a folded ring while the replay exited 0."""
    import pickle

    import v2_solve_replay as R
    base, new = pair(pad=BOW_TIE)
    good, bad = (R._refused("KTST", GradedSurface.from_dict(p.doc), p.side) for p in (base, new))
    assert good == {} and bad == {FAMILY_RING_FOLD: 1}
    assert "DEFECT ring_fold 1 (the app refuses this airport)" in capsys.readouterr().out

    class Map:
        registries = None
    monkeypatch.setattr(R.pickle, "load", lambda _fh: dict(
        icao="KTST", pm=Map, airport=None, cs=None, z=()))
    monkeypatch.setattr(R, "install_capture_state", lambda *_a, **_k: None)
    (tmp_path / "s.pkl").write_bytes(pickle.dumps(0))
    for fams, rc in ((good, 0), (bad, 1)):
        monkeypatch.setattr(R, "emit_patch", lambda *_a, f=fams: {"surface": None, "defects": f})
        assert R.bank_from(tmp_path / "s.pkl", tmp_path, None) == rc


def test_the_command(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(GL, "survey_of", lambda _base: lambda x, _y: np.full(len(x), 97.5))
    base = _product(tmp_path, "base", AIRPORT)
    new = _product(tmp_path, "new", {k: v for k, v in AIRPORT.items() if k != "road"})
    (tmp_path / "pack").mkdir()
    walls, rows, out = (tmp_path / n for n in ("walls.json", "rows.md", "out.json"))
    walls.write_text(json.dumps({"walls": [WALL]}), encoding="utf-8", newline="")
    rows.write_text("| KTST wall | {:.6f}, {:.6f} | a step | C7 | x |\n".format(*_ll(50.0, 23.0)),
                    encoding="utf-8", newline="")
    args = ["--pack", str(tmp_path / "pack"), "--walls", str(walls), "--rows", str(rows)]
    assert GL.main(["KTST", base.folder, base.folder, *args]) == 0
    assert GL.main(["KTST", new.folder, base.folder, *args, "--json", str(out)]) == 1
    said = capsys.readouterr().out
    assert "FAIL  places: owner's walls" in said and "FAIL  ground graded" in said
    assert "row 1 KTST wall" in said
    assert json.loads(out.read_text(encoding="utf-8"))["ground graded"]["ok"] is False


# -- 7, the edges at a wall ----------------------------------------------------

#: 0.5 m thick on the road's edge, the ground out of each line on its right
HELD = [{"front_ll": [_ll(0, 20), _ll(100, 20)], "back_ll": [_ll(100, 20.5), _ll(0, 20.5)]}]


def _edges(tmp_path, base, new):
    """Check 7 of two products: a road and the ground over it, ending and beginning at."""
    return GL.wall_edges(*(_product(tmp_path, k, {
        "road": ("service_road", "groundside", (0, 0, 100, lo), 95.0),
        "bank": (role, "groundside", (0, hi, 100, 60), 100.0)}, retaining_walls=HELD)
        for k, (role, lo, hi) in (("base", base), ("new", new))))


@pytest.mark.parametrize(("base", "new", "lost", "said"), [
    (("service_road", 19.7, 21.0), ("service_road", 20.0, 20.5), [], "0 -> 100 of 100 m, 100%"),
    (("service_road", 20.0, 20.5), ("service_road", 20.2, 20.5), ["low"], "100 -> 0 of 100 m"),
    (("service_road", 20.0, 20.5), ("service_road", 20.0, 20.9), ["high"], "100 -> 0 of 100 m"),
])
def test_the_ground_is_on_the_lines_of_a_wall(tmp_path, base, new, lost, said):
    c = _edges(tmp_path, base, new)
    assert [r["what"].split()[0] for r in c.lost] == lost, c.lost
    assert any(said in q for q in c.said), c.said
    if not lost:
        assert "gap in the ground, median: 1.30 -> 0.50 m" in c.said and not c.differ


def test_a_point_with_ground_on_both_sides_of_a_wall_is_lost(tmp_path):
    good = {"road": ("service_road", "groundside", (0, 0, 100, 20), 95.0),
            "bank": ("service_road", "groundside", (0, 20.5, 100, 60), 100.0)}
    tooth = {**good, "bank": ("service_road", "groundside", None, 100.0, [
        (0, 20.5), (49, 20.5), (50, 20), (51, 20.5), (100, 20.5), (100, 60), (0, 60)]),
        "road": ("service_road", "groundside", None, 95.0, [
            (0, 0), (100, 0), (100, 20), (50, 20), (0, 20)])}
    base, new = (_product(tmp_path, k, f, retaining_walls=HELD)
                 for k, f in (("base", good), ("new", tooth)))
    # (the fixture gives each face its own points: one point for both here)
    i, j = (np.flatnonzero(np.hypot(*(new.xy - (50.0, 20.0)).T) < 0.01)[k] for k in (0, 1))
    new.rings = [[np.where(r == j, i, r) for r in rs] for rs in new.rings]
    c = GL.wall_edges(base, new)
    assert "points with ground on both sides of a wall: 0 -> 1" in c.said
    assert [_near(r, 50.0, 20.0, 0.5) for r in c.lost if "shared" in r["what"]] == [True]

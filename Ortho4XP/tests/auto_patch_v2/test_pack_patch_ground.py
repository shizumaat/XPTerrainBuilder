"""A pack's own Ortho4XP patch as its author's ground (issue #2465): read as the mesh builder
would lay it, taken to our airport's height, his airfield left to us, his cuts, ramps and
walls kept.  Made up; nothing of a pack."""
from __future__ import annotations

import os

import authored_world as AW
import numpy as np
import pytest
import shapely
from auto_patch_v2.airport import authored_ground as AG
from auto_patch_v2.airport import pack_patch_witness as PW
from test_underside_grid import model

#: his airfield, 150 m over ours: another terrain's
TOP = AW.FIELD + 150.0
FOLDER = ("Ortho4XP", "Patches", "+10+020", "+10+020")
#: half a metre, in degrees: he leaves that for a wall
GAP = 5e-6
FIELD_ = ((19.990, 9.990, 20.016, 10.006), {"altitude": TOP})


def _box(w, s, e, n, d=0.0):
    return [(w - d, s - d), (e + d, s - d), (e + d, n + d), (w - d, n + d)]


def _osm(ways, nodes=()) -> str:
    """A patch of ``ways`` ``((lon, lat) ..., tags)``; ``nodes``: per way the ``alt_abs`` of
    each corner."""
    pts, out = [], []
    for i, (ring, tags) in enumerate(ways):
        own = nodes[i] if nodes else [None] * len(ring)
        ids = range(len(pts), len(pts) + len(ring))
        pts += [f"<node id='-{k + 1}' lat='{la}' lon='{lo}'>" + (
            f"<tag k='alt_abs' v='{z}'/>" if z is not None else "") + "</node>"
            for k, (lo, la), z in zip(ids, ring, own, strict=True)]
        out.append(f"<way id='-{90000 + i}'>" + "".join(
            f"<nd ref='-{k + 1}'/>" for k in (*ids, ids[0])) + "".join(
            f"<tag k='{k}' v='{v}'/>" for k, v in tags.items()) + "</way>")
    return "<osm version='0.6'>" + "".join(pts + out) + "</osm>"


def _walled(box, tags):
    """A level sunk in the airfield: a ring at that one's height half a metre outside it."""
    return [(_box(*box, d=GAP), {"altitude": TOP}), (_box(*box), tags)]


def _put(root, text, folder=FOLDER):
    at = root.joinpath(*folder)
    at.mkdir(parents=True, exist_ok=True)
    (at / "TEST.patch.osm").write_text(text, encoding="utf-8", newline="\n")


def _read(tmp_path, text, ours=lambda at: [True] * len(at)):
    """The shapes of a patch, a degree 100 km."""
    _put(tmp_path, text)
    return PW.ground_shapes(PW.files_in(str(tmp_path)), lambda lo, la: (lo * 1e5, la * 1e5),
                            ours, 1.0)


def _at(shapes, x, y):
    return [round(float(s.at([(x, y)])[0]), 2) for s in shapes
            if s.kind in ("pad", "floor") and s.polygon.contains(shapely.Point(x, y))]


def _m(*box, d=0.0):
    return _box(*(q * 1e-5 for q in box), d=d * 1e-5)


def test_a_cut_is_a_floor_with_upright_walls(tmp_path):
    shapes, said = _read(tmp_path, _osm([
        (_m(0, 0, 200, 200), {"altitude": 50.0}), (_m(50, 50, 90, 90, d=0.5), {"altitude": 50.0}),
        (_m(50, 50, 90, 90), {"altitude": 43.0})]))
    assert _at(shapes, 70, 70) == [43.0] and _at(shapes, 20, 20) == [50.0]
    # (the strip that stood for the wall is ground of the upper side)
    assert _at(shapes, 49.8, 70) == [50.0]
    walls = [s for s in shapes if s.kind == "wall"]
    assert sum(w.line.length for w in walls) == pytest.approx(160.0, abs=0.5)
    assert {*(z for w in walls for z in w.z)} == {50.0} and {
        *(z for w in walls for z in w.z2)} == {43.0}
    for w in walls:
        assert w.low_strip(1.0).intersection(shapely.box(50, 50, 90, 90)).area > 30.0
    assert sum(s.polygon.area for s in shapes if s.kind != "wall") == pytest.approx(4e4, rel=1e-3)
    assert "3 ring(s)" in said[0]


@pytest.mark.parametrize("profile, want", [("plane", 1.25), ("spline", 0.78)])
def test_a_ramp_falls_from_its_fourth_side_to_its_second(tmp_path, profile, want):
    shapes, _said = _read(tmp_path, _osm([([(q[0] * 1e-5, q[1] * 1e-5) for q in (
        (0, 0), (100, 0), (100, 10), (0, 10))], {
            "altitude_high": 20.0, "altitude_low": 15.0, "profile": profile})]))
    got = {x: _at(shapes, x, 5)[0] for x in (1, 25, 50, 99)}
    assert got[1] > 19.8 and got[99] < 15.2 and got[50] == pytest.approx(17.5, abs=0.1)
    assert got[25] == pytest.approx(20.0 - want, abs=0.15)
    assert len({s.key for s in shapes}) == 1


def test_a_mesh_in_one_plane_is_one_shape(tmp_path):
    """Triangles with a height per corner (KLAX's author drew so): two planes, four faces."""
    def t(*pts):
        return [(x * 1e-5, y * 1e-5) for x, y in pts], {}
    shapes, _said = _read(tmp_path, _osm(
        [t((0, 0), (50, 0), (50, 50)), t((0, 0), (50, 50), (0, 50)),
         t((50, 0), (100, 0), (100, 50)), t((50, 0), (100, 50), (50, 50))],
        [(10, 10, 10), (10, 10, 10), (10, 13, 13), (10, 13, 10)]))
    assert sorted((s.kind, round(s.polygon.area)) for s in shapes) == [
        ("floor", 2500), ("pad", 2500)]
    assert _at(shapes, 75, 20) == [pytest.approx(11.5, abs=0.05)]


def test_a_rolling_field_keeps_its_heights(tmp_path):
    """Each triangle within a few centimetres of the next, the whole 2 m high."""
    def h(x):
        return round(10.0 + np.sin(x / 120.0), 3)
    tris, z = [], []
    for i in range(40):
        for t in (((0, 0), (1, 0), (1, 1)), ((0, 0), (1, 1), (0, 1))):
            tris.append(([((i + a) * 20e-5, b * 20e-5) for a, b in t], {}))
            z.append([h((i + a) * 20.0) for a, _b in t])
    shapes, _said = _read(tmp_path, _osm(tris, z))
    assert 5 < len(shapes) < 40
    for x in range(5, 795, 40):
        assert _at(shapes, x, 9.0)[0] == pytest.approx(h(x), abs=0.06)


def test_what_states_no_height_of_his_or_is_another_airports_is_left_out(tmp_path):
    shapes, said = _read(tmp_path, _osm([
        (_m(0, 0, 50, 50), {"altitude": 5.0}), (_m(60, 0, 90, 50), {"cst_alt_rel": 2.0}),
        (_m(900, 0, 950, 50), {"altitude": 9.0}), (_m(100, 0, 150, 50), {"role": "x"})]),
        ours=lambda at: [lo < 0.005 for lo, _la in at])
    assert [s.z[0] for s in shapes] == [5.0]
    assert "1 ring(s) of another airport, 1 at heights over his own terrain" in said[0]


def test_a_patch_is_found_wherever_it_lies_and_ours_is_none(tmp_path):
    _put(tmp_path, "<osm/>", ("Optional", "for Ortho4XP"))
    _put(tmp_path, "<osm/>", ("objects", "x"))
    (tmp_path / "A_auto.patch.osm").write_text("<osm/>", encoding="utf-8", newline="\n")
    assert [p.split("Optional")[-1] for p in PW.files_in(str(tmp_path))] == [
        os.path.join(os.sep, "for Ortho4XP", "TEST.patch.osm")]
    was = AG.digest(str(tmp_path))
    _put(tmp_path, "<osm></osm>", ("Optional", "for Ortho4XP"))
    assert was and AG.digest(str(tmp_path)) != was


#: a terminal's sunken court and a ramp down to it, and an underpass far from any model
COURT, RAMP = (20.0030, 9.9994, 20.0040, 10.0001), (20.0020, 9.9997, 20.00298, 9.9998)
PASS_ = (20.0060, 9.9975, 20.0062, 9.9995)


def _build(tmp_path, monkeypatch, ways, *placed):
    root = AW.pack(tmp_path, None)
    AW.models(root)
    model(root / "objects" / "hall.obj", (-50, 0, 50, 30, 8.0, "walls"), (-50, 0, 50, 30, 0.0),
          (-50, -20, 50, 0, 8.0, -5.0), (-50, -20, 50, 0, -5.0))
    model(root / "objects" / "deck.obj", (-13, -24, 13, 24, 0.0, -1.0),
          (-13, -24, -11, 24, 0.0, -7.0), (11, -24, 13, 24, 0.0, -7.0))
    if ways:
        _put(root, _osm(ways))
    w = AW.build(tmp_path, monkeypatch, doc=None, dem=lambda _to: AW.Dem(), roads=False,
                 placed=placed)
    to = w.airport.frame.transformers()[0]
    at = np.array([(*vx.xy, w.z[v] - AW.FIELD) for v, vx in w.pm.vertices.items()])

    def within(box, off=1.0):
        x0, y0 = to(*box[:2])
        x1, y1 = to(*box[2:])
        q = shapely.box(x0 - off, y0 - off, x1 + off, y1 + off)
        return at[shapely.contains_xy(q, at[:, 0], at[:, 1])][:, 2]
    return w, within


HALL = ("objects/hall.obj", "OBJECT_AGL", 20.0035, 10.00012, 0.0, 0.0)


def test_his_cuts_are_built_at_our_height_and_his_airfield_is_ours(tmp_path, monkeypatch):
    w, within = _build(tmp_path, monkeypatch, [
        (_box(*FIELD_[0]), FIELD_[1]), *_walled(COURT, {"altitude": TOP - 5.0}),
        *_walled(PASS_, {"altitude": TOP - 7.0}),
        *_walled(RAMP, {"altitude_high": TOP, "altitude_low": TOP - 5.0})], HALL)
    g = w.airport.authored_ground
    assert g.stated and g.patch
    # (one height change each: what his terrain stood over ours)
    assert {*w.pm.authored_shift.values()} == {-150.0}
    assert {p.name: p.z for p in g.placed}["hall.obj"] == pytest.approx(TOP, abs=0.01)
    ramp = within(RAMP, -1e-3)
    assert within(COURT).min() == pytest.approx(-5.0, abs=0.01)
    assert within(PASS_).min() == pytest.approx(-7.0, abs=0.01)
    assert ramp.size and ramp.min() > -5.01 and ramp.max() < 0.01
    # (of the 5 km2 he laid level, what lies at his hall is his)
    assert sum(s.polygon.area for s in g.ground() if s.cls == "level pad") < 2e4


def test_a_taxiway_crosses_his_underpass_on_the_packs_bridge(tmp_path, monkeypatch):
    box = (20.0045, 10.0004, 20.0047, 10.0019)
    w, within = _build(tmp_path, monkeypatch, [
        (_box(*FIELD_[0]), FIELD_[1]), *_walled(box, {"altitude": TOP - 7.0})],
        ("objects/deck.obj", "OBJECT_AGL", 20.0046, 10.001175, 7.0, 0.0))
    deck = {p.name: p for p in w.airport.authored_ground.placed}["deck.obj"]
    top = deck.z + w.pm.authored_shift[deck.group] - AW.FIELD
    assert top == pytest.approx(0.0, abs=0.01)
    assert within(box).min() == pytest.approx(-7.0, abs=0.01)
    beside = within((20.0048, 10.00112, 20.0054, 10.00122), 10.0)
    assert beside.size and np.abs(beside - top).max() < 0.4


def test_a_patch_that_only_levels_the_airfield_says_nothing(tmp_path, monkeypatch):
    got = [_build(tmp_path / str(k), monkeypatch, ways, HALL)[0] for k, ways in enumerate((
        [(_box(*FIELD_[0]), FIELD_[1])], None))]
    assert not got[0].airport.authored_ground.stated
    assert sorted(got[0].z) == sorted(got[1].z)

"""Owner 2026-12-25: "We need to add road exclusions just where they would
overlap with pack objects".  An airport pack's written DSF gains
``sim/exclude_net`` boxes where a LOWER pack's road runs into its solids
(``airport/exclusion.road_boxes``), read off the lower DSF's binary
(``airport/dsf_segments``).  A made-up Custom Scenery folder, headless."""
from __future__ import annotations

import os

import numpy as np
import O4_DSF_Header as DSFH
import O4_Overlay_Pack as OP
import O4_UI_Utils as UI
import O4_World_Pack as WP
import pytest
from auto_patch.dsf_reader import _dsftool_path
from auto_patch_v2.airport import dsf_write as W
from auto_patch_v2.airport import exclusion as X
from auto_patch_v2.airport.dsf_segments import read_segments
from auto_patch_v2.model.placement import BACKUP_SUFFIX, PlacementPlan, Provenance

LAT, LON = 47, -123
TOOL = _dsftool_path()
pytestmark = pytest.mark.skipif(TOOL is None, reason="no DSFTool on this machine")
M = 1.0 / 111320.0                                    # a metre of latitude

HEAD = (f"A\n800 written by DSFTool 2.4.0-b1\nDSF2TEXT\n\n"
        f"PROPERTY sim/planet earth\nPROPERTY sim/overlay 1\n"
        f"PROPERTY sim/west {LON}\nPROPERTY sim/east {LON + 1}\n"
        f"PROPERTY sim/north {LAT + 1}\nPROPERTY sim/south {LAT}\n")
#: a building 20 m square and 5 m high, and a lamp's 1 m plate
ROOF, LAMP = 10.0, 0.5


def _road(k: int, lat: float, levels=(0, 0), lon0=-122.51, lon1=-122.49, shape=True) -> str:
    mid = f"SHAPE_POINT {(lon0 + lon1) / 2:.9f} {lat:.9f} 0\n" if shape else ""
    return (f"BEGIN_SEGMENT 0 50 {k} {lon0:.9f} {lat:.9f} {levels[0]}\n{mid}"
            f"END_SEGMENT {k + 1} {lon1:.9f} {lat:.9f} {levels[1]}\n")


def _pack(scenery, name, body, apt=False):
    path = os.path.join(scenery, name, WP.dsf_relpath(LAT, LON))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = os.path.join(scenery, name + ".text")
    with open(text, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(HEAD + body)
    W.encode(text, path, TOOL)
    os.remove(text)
    if apt:
        with open(os.path.join(scenery, name, "Earth nav data", "apt.dat"), "w",
                  encoding="utf-8", newline="\n") as fh:
            fh.write("I\n1200\n99\n")
    return path


def _obj(root, name, quads):
    """An OBJ8 of ``quads``, each four ``(x, y, z)`` corners."""
    os.makedirs(os.path.join(root, "objects"), exist_ok=True)
    n = len(quads)
    with open(os.path.join(root, "objects", name), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"I\n800\nOBJ\n\nPOINT_COUNTS {4 * n} 0 0 {6 * n}\n" + "".join(
            f"VT {x} {y} {z} 0 1 0 0 0\n" for q in quads for x, y, z in q)
            + "".join(f"IDX {4 * k + i}\n" for k in range(n) for i in (0, 1, 2, 0, 2, 3))
            + f"TRIS 0 {6 * n}\n")


def _deck(half, y, z0=None, z1=None):
    z0, z1 = -half if z0 is None else z0, half if z1 is None else z1
    return [(-half, y, z0), (half, y, z0), (half, y, z1), (-half, y, z1)]


def _walls(half, top, foot=0.0):
    c = [(-half, -half), (half, -half), (half, half), (-half, half)]
    return [[(a[0], foot, a[1]), (b[0], foot, b[1]), (b[0], top, b[1]), (a[0], top, a[1])]
            for a, b in zip(c, c[1:] + c[:1], strict=True)]


def _ini(scenery, *rows):
    with open(os.path.join(scenery, "scenery_packs.ini"), "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write("I\n1000 Version\nSCENERY\n\n" + "".join(
            f"SCENERY_PACK{'' if on else '_DISABLED'} Custom Scenery/{n}/\n" for n, on in rows))


AIRPORT = ("OBJECT_DEF objects/roof.obj\nOBJECT_DEF objects/lamp.obj\n"
           "NETWORK_DEF lib/g10/roads.net\n"
           "OBJECT 0 -122.500000000 47.500000000 0.000000\n"
           "OBJECT 1 -122.500000000 47.510000000 0.000000\n" + _road(1, 47.5))


@pytest.fixture
def world(tmp_path, monkeypatch):
    """An airport pack (a roof on its own road, a lamp) over a road pack: a
    road through the roof, one by the lamp, one far from both."""
    import O4_File_Names as FNAMES
    monkeypatch.setattr(FNAMES, "airport_mod_cache_root", lambda: str(tmp_path / "mod"))
    scenery = os.path.join(str(tmp_path), "X-Plane", "Custom Scenery")
    os.makedirs(os.path.join(str(tmp_path), "X-Plane", "Resources", "default scenery"))
    dsf = _pack(scenery, "a airport", AIRPORT, apt=True)
    for name, half in (("roof.obj", ROOF), ("lamp.obj", LAMP)):
        _obj(os.path.join(scenery, "a airport"), name, [_deck(half, 5.0), *_walls(half, 5.0)])
    roads = _pack(scenery, "z roads", "NETWORK_DEF lib/g10/roads.net\n" + _road(1, 47.5)
                  + _road(3, 47.51) + _road(5, 47.52))
    _ini(scenery, ("a airport", True), ("z roads", True))
    return scenery, dsf, roads


def _boxes(scenery, dsf, ground=None):
    text = W.dump(dsf, os.path.join(scenery, "own.text"), TOOL)
    with open(text, encoding="utf-8") as fh:
        return X.road_boxes(os.path.join(scenery, "a airport"), dsf, (LAT, LON), TOOL,
                            os.path.join(scenery, "memo"), fh.read(), ground)


def _ground(path, height):
    """A write's ``ground``: ``height(lat, lon)`` as the mesh at ``path``."""
    def opened(*_box):
        return lambda lats, lons: [(height(a, o), False)
                                   for a, o in zip(lats, lons, strict=True)]
    opened.mesh_path = path
    return opened


def _hides(boxes, dsf) -> list[float]:
    """The latitude of each road of ``dsf`` with a point in a box."""
    return sorted(round(pts[0][1], 4) for _n, _s, pts in read_segments(dsf, (-180, -90, 180, 90))
                  if X.boxed(np.array([q[:2] for q in pts]), boxes).any())


def test_the_binary_reads_segments_levels_and_shape_points(world):
    _scenery, dsf, _roads = world
    (net, sub, pts), = read_segments(dsf, (-122.505, 47.4, -122.503, 47.6))
    assert net == "lib/g10/roads.net" and sub == 50
    assert [q[2] for q in pts] == [0.0, None, 0.0]
    assert pts[1][:2] == pytest.approx((-122.5, 47.5), abs=1e-7)
    assert read_segments(dsf, (-122.3, 47.4, -122.2, 47.6)) == []


def test_only_the_road_in_the_building_is_hidden(world):
    scenery, dsf, roads = world
    boxes = _boxes(scenery, dsf)
    assert _hides(boxes, roads) == [47.5]              # not the lamp's, not the far one
    for w, s, e, n in boxes:                           # and only at the building
        assert -122.5005 < w < e < -122.4995 and 47.4999 < s < n < 47.5001


@pytest.mark.parametrize(("quads", "hidden"), [
    ([_deck(ROOF, 5.0)], False),                                    # a deck passed under
    ([_deck(ROOF, 3.0)], True),                                     # one too low for a road
    ([_deck(ROOF, 5.0), _deck(ROOF, 0.2)], False),                  # a kerb's height is no wall
    ([_deck(ROOF, 5.0), [(0, 0, -1), (0, 0, 1), (0, 5, 1), (0, 5, -1)]], True),   # a pier in it
    ([_deck(ROOF, 5.0), [(0, 0, 8), (0, 0, 9), (0, 5, 9), (0, 5, 8)]], False),    # one beside it
    ([_deck(ROOF, 5.0, 4.5, 20.0), *_walls(4.0, 4.0)[2:3]], False),  # brushed: 4 m off the axis
])
def test_a_road_is_hidden_only_where_a_part_comes_down_into_it(world, quads, hidden):
    scenery, dsf, roads = world
    _obj(os.path.join(scenery, "a airport"), "roof.obj", quads)
    assert _hides(_boxes(scenery, dsf), roads) == ([47.5] if hidden else [])


def test_a_road_inside_a_building_with_no_floor_is_hidden(world):
    """No wall crosses a road that starts and ends inside."""
    scenery, dsf, _roads = world
    _obj(os.path.join(scenery, "a airport"), "roof.obj", [_deck(40.0, 9.0), *_walls(40.0, 9.0)])
    roads = _pack(scenery, "z roads", "NETWORK_DEF lib/g10/roads.net\n"
                  + _road(1, 47.5, lon0=-122.5001, lon1=-122.4999))
    assert _hides(_boxes(scenery, dsf), roads) == [47.5]


def test_the_drawn_ground_says_what_stands_over_a_road(world, tmp_path):
    """The road runs in a cut 5 m under a deck 2 m over its own ground; a
    later write with no ground keeps that answer."""
    scenery, dsf, roads = world
    _obj(os.path.join(scenery, "a airport"), "roof.obj", [_deck(ROOF, 2.0)])
    assert _hides(_boxes(scenery, dsf), roads) == [47.5]
    mesh = tmp_path / "m.mesh"
    mesh.write_text("m", encoding="utf-8", newline="\n")
    pack = _pack(scenery, "a airport", AIRPORT.replace(
        "OBJECT 0 -122.500000000 47.500000000", "OBJECT 0 -122.500000000 47.500050000"), apt=True)
    cut = _ground(str(mesh), lambda lat, _lon: 95.0 if lat < 47.50002 else 100.0)
    assert _boxes(scenery, pack, cut) == []
    assert _boxes(scenery, pack) == []


def test_an_object_on_ground_nobody_read_is_measured_over_it(world, tmp_path):
    """Its anchor is off the mesh (the neighbour tile), the road is on it."""
    scenery, dsf, roads = world
    mesh = tmp_path / "m.mesh"
    mesh.write_text("m", encoding="utf-8", newline="\n")
    dsf = _pack(scenery, "a airport", AIRPORT.replace(
        "OBJECT 0 -122.500000000 47.500000000", "OBJECT 0 -122.500000000 47.500050000"), apt=True)
    half_read = _ground(str(mesh), lambda lat, _lon: 100.0)

    def opened(*box):
        many = half_read(*box)
        return lambda lats, lons: [None if a > 47.50004 else z
                                   for a, z in zip(lats, many(lats, lons), strict=True)]
    opened.mesh_path = str(mesh)
    assert _hides(_boxes(scenery, dsf, opened), roads) == [47.5]


def test_a_road_with_no_point_in_the_building_is_reached_at_a_junction(world):
    scenery, dsf, _roads = world
    roads = _pack(scenery, "z roads", "NETWORK_DEF lib/g10/roads.net\n"
                  + _road(1, 47.5, shape=False))
    assert _hides(_boxes(scenery, dsf), roads) == [47.5]


def test_a_raised_road_goes_down_to_the_ground_at_both_ends(world):
    """Four segments end to end, raised between: the run is the middle two
    and the two ramps; the ground road that follows stays."""
    scenery, dsf, _roads = world
    at = [-122.503, -122.502, -122.4995, -122.498, -122.497, -122.49]
    lev = [0, 1, 1, 1, 0, 0]
    body = "NETWORK_DEF lib/g10/roads.net\n" + "".join(
        f"BEGIN_SEGMENT 0 50 {k + 1} {at[k]:.9f} 47.500000000 {lev[k]}\n"
        f"SHAPE_POINT {(at[k] + at[k + 1]) / 2:.9f} 47.500000000 0\n"
        f"END_SEGMENT {k + 2} {at[k + 1]:.9f} 47.500000000 {lev[k + 1]}\n" for k in range(5))
    roads = _pack(scenery, "z roads", body)
    boxes = _boxes(scenery, dsf)
    got = {round(pts[0][0], 4): bool(X.boxed(np.array([q[:2] for q in pts]), boxes).any())
           for _n, _s, pts in read_segments(roads, (-180, -90, 180, 90))}
    assert got == {-122.503: True, -122.502: True, -122.4995: True, -122.498: True,
                   -122.497: False}


def test_a_disabled_or_already_hidden_road_pack_asks_for_no_box(world):
    scenery, dsf, _roads = world
    _ini(scenery, ("a airport", True), ("z roads", False))
    assert _boxes(scenery, dsf) == []
    _pack(scenery, "m middle", f"PROPERTY sim/exclude_net {LON}/{LAT}/{LON + 1}/{LAT + 1}\n")
    _ini(scenery, ("a airport", True), ("m middle", True), ("z roads", True))
    assert _boxes(scenery, dsf) == []
    _ini(scenery, ("z roads", True), ("a airport", True))        # roads ABOVE the airport
    assert _boxes(scenery, dsf) == []


def _write(scenery, dsf):
    root = os.path.join(scenery, "a airport")
    W.write_pack(root, PlacementPlan("", "a airport", root, dsf, dsf + BACKUP_SUFFIX,
                                     Provenance("", "t", "", {})), TOOL)
    with open(dsf, "rb") as fh:
        return fh.read()


def _net_rows(dsf):
    return OP.exclusion_boxes(DSFH.dsf_property_pairs(dsf), "sim/exclude_net")


def test_the_write_adds_the_boxes_never_twice_and_never_to_the_backup(world):
    scenery, dsf, _roads = world
    with open(dsf, "rb") as fh:
        author = fh.read()
    first = _write(scenery, dsf)
    want = _boxes(scenery, dsf)
    assert want and np.array(_net_rows(dsf)) == pytest.approx(np.array(want))
    assert _write(scenery, dsf) == first
    with open(dsf + BACKUP_SUFFIX, "rb") as fh:
        assert fh.read() == author
    assert len(read_segments(dsf, (-180, -90, 180, 90))) == 1      # its own road is whole
    _ini(scenery, ("a airport", True), ("z roads", False))
    _write(scenery, dsf)
    assert _net_rows(dsf) == []


def test_a_pack_copy_is_read_as_the_installed_pack_of_its_name(world, monkeypatch, tmp_path):
    import shutil

    from auto_patch_v2.airport import deck_skin
    scenery, dsf, _roads = world
    want = _boxes(scenery, dsf)
    copy = shutil.copytree(os.path.join(scenery, "a airport"), tmp_path / "copies" / "a airport")
    monkeypatch.setattr(deck_skin, "install_root", lambda _p: os.path.dirname(scenery))
    there = str(copy / os.path.relpath(dsf, os.path.join(scenery, "a airport")))
    text = W.dump(there, str(tmp_path / "own.text"), TOOL)
    with open(text, encoding="utf-8") as fh:
        got = X.road_boxes(str(copy), there, (LAT, LON), TOOL, str(tmp_path / "memo2"), fh.read())
    assert want and got == want


def test_an_unreadable_road_pack_is_one_warning_and_no_box(world, monkeypatch):
    scenery, dsf, roads = world
    said = []
    monkeypatch.setattr(UI, "vprint", lambda lvl, *a: said.append(" ".join(map(str, a))))
    with open(roads, "r+b") as fh:
        size = fh.seek(0, 2)
        fh.truncate(size // 2)
    _write(scenery, dsf)
    assert _net_rows(dsf) == []
    assert sum("WARNING" in s and "roads" in s for s in said) == 1


def test_a_pack_with_no_airport_gains_no_box(world):
    scenery, dsf, _roads = world
    os.remove(os.path.join(scenery, "a airport", "Earth nav data", "apt.dat"))
    _write(scenery, dsf)
    assert _net_rows(dsf) == []

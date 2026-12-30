"""Twin of ``tools/drawn_deck_trench.py`` (#2396 Stage G, spec
``ybbn-trench-review-20261208.md`` §4.1): a synthetic pack hard deck in two
plates over its own cut, read from DSFTool text -- roles from the geometry
(deck, roof), the T1 / T2 / T3 / T5 rows, the DECK claim of a published
clearance-0 floor, the road layer's deck rings and the replay hook."""
from __future__ import annotations

import math
import sys
import types
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "src", ROOT / "tools", ROOT / "tools" / "harness"):
    sys.path.insert(0, str(_p))

import drawn_check as DC  # noqa: E402
import drawn_deck_trench as DT  # noqa: E402
import drawn_roads as DR  # noqa: E402
from auto_patch_v2.airport import dsf as dsf_text  # noqa: E402
from auto_patch_v2.law import Law  # noqa: E402

LON, LAT = 10.5, 45.5
TILE = "+45+010"
#: two slabs 20 m across (x), z -20..-5 and 5..20, top y 0, 1 m thick
PLATES = ((-20.0, -5.0), (5.0, 20.0))


def _slab_obj():
    vt, idx = [], []
    for z0, z1 in PLATES:
        b = len(vt)
        vt += [(-10, 0, z0), (10, 0, z0), (10, 0, z1), (-10, 0, z1),
               (-10, -1, z0), (-10, -1, z1), (10, -1, z0), (10, -1, z1)]
        idx += [b + i for i in (0, 1, 2, 0, 2, 3, 0, 3, 5, 0, 5, 4, 1, 6, 7, 1, 7, 2)]
    return ("I\n800\nOBJ\n\n" f"POINT_COUNTS {len(vt)} 0 0 {len(idx)}\n"
            + "".join(f"VT {x} {y} {z} 0 1 0 0 0\n" for x, y, z in vt)
            + "".join(f"IDX {i}\n" for i in idx) + f"ATTR_hard_deck\nTRIS 0 {len(idx)}\n")


def _box_obj(x0, x1, y0, y1, z0, z1):
    return "I\n800\nOBJ\n\nPOINT_COUNTS 8 0 0 0\n" + "".join(
        f"VT {x} {y} {z} 0 1 0 0 0\n" for x in (x0, x1) for y in (y0, y1) for z in (z0, z1))


def _ll(x, z):
    """Authored plan (x, z) at heading 0 -> (lat, lon): east = x, north = -z."""
    return LAT - z / DC.M_PER_DEG, LON + x / (DC.M_PER_DEG * math.cos(math.radians(LAT)))


class _Mesh:
    """Ground ``ground`` beside the cut (|x| > 10), the floor ``floor`` in it."""

    def __init__(self, ground=100.0, floor=94.0):
        self.ground, self.floor = ground, floor

    def elevation_at_or_none(self, lat, lon):
        x = (lon - LON) * DC.M_PER_DEG * math.cos(math.radians(LAT))
        return self.floor if abs(x) <= 10.0 else self.ground


def _dump(tmp_path, name, deck, roof, rider):
    rla, rlo = _ll(0.0, -12.0)
    p = tmp_path / name
    p.write_text("OBJECT_DEF objects/deck.obj\nOBJECT_DEF objects/roof.obj\n"
                 "OBJECT_DEF objects/rider.obj\n"
                 f"OBJECT_MSL 0 {LON} {LAT} {deck} 0.0\nOBJECT_MSL 1 {LON} {LAT} {roof} 0.0\n"
                 + (f"OBJECT 2 {rlo} {rla} 0.0\n" if rider is None
                    else f"OBJECT_MSL 2 {rlo} {rla} {rider} 0.0\n"),
                 encoding="utf-8", newline="\n")
    return dsf_text.read_dump(str(p), accept_polygon=lambda _p: False)


def _solid_obj(x0, x1, y0, y1, z0, z1):
    """:func:`_box_obj` with its faces drawn (a member the mesh is read under)."""
    head = _box_obj(x0, x1, y0, y1, z0, z1).replace("POINT_COUNTS 8 0 0 0", "POINT_COUNTS 8 0 0 36")
    tris = (0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 0, 4, 5, 0, 5, 1, 2, 3, 7, 2, 7, 6,
            0, 2, 6, 0, 6, 4, 1, 5, 7, 1, 7, 3)
    return head + "".join(f"IDX {i}\n" for i in tris) + "TRIS 0 36\n"


def _world(tmp_path, deck=100.0, rider=100.0, mesh=None, sidecar_extra=None,
           roof=None):
    root = tmp_path / "pack"
    (root / "objects").mkdir(parents=True, exist_ok=True)
    (root / "objects" / "deck.obj").write_text(_slab_obj(), encoding="utf-8", newline="\n")
    (root / "objects" / "roof.obj").write_text(_box_obj(-10, 10, -0.9, -0.1, -4, 4)
                                               if roof is None else _solid_obj(*roof),
                                               encoding="utf-8", newline="\n")
    (root / "objects" / "rider.obj").write_text(_box_obj(-1, 1, 0, 0.5, -0.1, 0.1),
                                                encoding="utf-8", newline="\n")
    DT._obj.cache_clear()
    pristine = _dump(tmp_path, "pristine.txt", 100.0, 100.0, 100.0)
    written = _dump(tmp_path, "written.txt", deck, deck, rider)
    mesh = mesh or _Mesh()
    rec = {"id": "object_floor:deck.obj@trench", "objects": ["dsf:obj0", "dsf:obj1"],
           "object": "dsf:obj0", "owns_ground": True, "floor_m": 94.0, "clearance_m": 0.0,
           "outline_ll": [[_ll(-10, -30), _ll(10, -30), _ll(10, 30), _ll(-10, 30)]]}
    sidecar = dict({"object_floors": [rec]}, **(sidecar_extra or {}))
    drawn = DC.Drawn(written.placements, str(root), mesh)
    law = Law.for_airport("ZZZZ")
    trenches = DT.deck_trenches(sidecar, drawn, {TILE: pristine}, TILE, law, DC.stem)
    return sidecar, drawn, pristine, trenches, law, mesh


def _row(tmp_path, role=None, **kw):
    sidecar, drawn, pristine, trenches, law, mesh = _world(tmp_path, **kw)
    def role_at(la, lo):
        # the face's role beside the cut; the cut itself is a trench face
        # (#2396 P5 reads AT a station only on the plate's own family)
        x = (lo - LON) * DC.M_PER_DEG * math.cos(math.radians(LAT))
        return role if abs(x) > 10.0 else None
    rd = DT.Reading(drawn, lambda la, lo: DC.mesh_z(mesh, lo, la), role_at,
                    {TILE: pristine}, TILE, law, DC.stem)
    return [DT.trench_row(t, rd) for t in trenches]


def test_roles_come_from_the_geometry_never_a_name(tmp_path):
    _s, _d, _p, trenches, _l, _m = _world(tmp_path)
    (t,) = trenches
    assert t.deck == "dsf:obj0" and t.roof == ["dsf:obj1"] and len(t.plates) == 2
    assert all(len(p.ends) == 2 for p in t.plates)
    assert abs(t.plates[0].thickness - 1.0) < 1e-6
    assert DT.claimed_decks(trenches) == {"dsf:obj0", "dsf:obj1"}


def test_a_seated_deck_trench_passes_t1_t2_t3_t5(tmp_path):
    (r,) = _row(tmp_path)
    assert r["verdict"] == "PASS", r["fails"]
    assert all(r["measured"].values())
    assert [e["state"] for e in r["t5"]] == ["ON"]
    assert abs(r["t1"][0]["off"]) < 1e-6


def test_a_deck_seated_low_fails_t3_and_a_converted_rider_fell_into_the_cut(tmp_path):
    (r,) = _row(tmp_path, deck=99.0, rider=None)
    text = " ".join(r["fails"])
    assert "T3 plate 1/2" in text and "T3 plate 2/2" in text
    assert "T5 1 of 1 riders fell into the cut" in text
    assert not any(f.startswith("T1") for f in r["fails"])     # one frame: roof moved with it
    assert r["t5"][0]["state"] == "FELL"


def test_t3_reads_the_pavement_bar_on_an_airside_pavement_face(tmp_path):
    (r,) = _row(tmp_path, role="apron", mesh=_Mesh(ground=100.1))
    assert any(f.startswith("T3") and "pavement 0.05" in f for f in r["fails"])
    (r,) = _row(tmp_path, mesh=_Mesh(ground=100.1))             # a ground face: 0.5 m bar
    assert not any(f.startswith("T3") for f in r["fails"])


class _Graded(_Mesh):
    """The pavement outside the cut climbs away from its edge at ``g``."""

    def __init__(self, g):
        super().__init__()
        self.g = g

    def elevation_at_or_none(self, lat, lon):
        x = (lon - LON) * DC.M_PER_DEG * math.cos(math.radians(LAT))
        return self.floor if abs(x) <= 10.0 else self.ground + self.g * (abs(x) - 10.0)


def test_t3_reads_a_lawfully_graded_taxiway_at_the_end_line(tmp_path):
    """#2396 Stage E: a taxiway climbing away from a flush deck at its 1.5 %
    cap stands 0.075 m over it one step out -- read back to the line at its
    own grade it is flush; a grade past the cap is still read."""
    (r,) = _row(tmp_path, role="cross_connector", mesh=_Graded(0.015))
    assert not any(f.startswith("T3") for f in r["fails"]), r["fails"]
    (r,) = _row(tmp_path, role="cross_connector", mesh=_Graded(0.05))
    # the extrapolation from outside still reads a grade past the cap ...
    assert any(abs(st[4]) > 0.05 for e in r["t3"] for st in e["stations"])
    # ... but #2396 P5: where the mesh AT the station is the plate's own
    # family's face, that sample is judged (flush here)
    assert all(st[5] == "at" for e in r["t3"] for st in e["stations"])
    assert not any(f.startswith("T3") for f in r["fails"]), r["fails"]


def test_t2_fails_a_shallow_floor_and_ground_through_the_underside(tmp_path):
    (r,) = _row(tmp_path, mesh=_Mesh(floor=97.0))
    assert any("T2 plate" in f and "bar 4.7" in f for f in r["fails"])
    (r,) = _row(tmp_path, mesh=_Mesh(floor=99.5))
    assert any("through its underside" in f for f in r["fails"])


def test_a_rider_off_its_plate_displacement_fails(tmp_path):
    (r,) = _row(tmp_path, rider=100.3)
    assert r["t5"][0]["state"] == "OFF" and any("T5 1 of 1 riders off" in f for f in r["fails"])


def test_a_deck_with_published_end_lines_is_the_deck_families(tmp_path):
    _s, _d, _p, trenches, _l, _m = _world(
        tmp_path, sidecar_extra={"deck_anchors": [{"object": "dsf:obj0", "end": "A"}]})
    assert trenches == []


def test_the_deck_and_roof_take_the_deck_bar_not_cut_or_foot(tmp_path):
    sidecar, _d, pristine, trenches, _l, _m = _world(tmp_path)
    plain = DC.read_claims(sidecar, TILE, {}, {TILE: pristine})
    assert {c.kind for c in plain} == {"object_floor", "frame_member"}
    claims = DC.read_claims(sidecar, TILE, {}, {TILE: pristine}, decks=DT.claimed_decks(trenches))
    assert {c.kind for c in claims} == {DC.DECK_ANCHOR}


def test_a_published_record_reads_its_station_tops_on_the_patch(tmp_path):
    ring = [_ll(-10, -20), _ll(10, -20), _ll(10, -5), _ll(-10, -5)]
    rec = {"id": "f", "owns_ground": True, "floor_m": 94.0, "zero_m": 100.0,
           "objects": ["dsf:obj0"],
           "decks": [{"object": "dsf:obj0", "ring_ll": ring,
                      "ends": [{"stations": [_ll(-10, -20), _ll(-10, -5)],
                                "station_tops": [-1.0, -1.0]}]}]}
    (t,) = DT.deck_trenches({"object_floors": [rec]}, None, {}, "", Law.for_airport("ZZZZ"),
                            DC.stem)
    assert not t.derived and t.plates[0].normals[0][0][0] < 0.0       # faces west
    mesh = _Mesh()
    rd = DT.Reading(None, lambda la, lo: DC.mesh_z(mesh, lo, la), lambda la, lo: None, {}, "",
                    Law.for_airport("ZZZZ"), DC.stem, predict=True)
    r = DT.trench_row(t, rd)
    assert r["mode"] == "PREDICTED" and r["measured"] == {"T1": False, "T2": False,
                                                          "T3": True, "T5": False}
    # #2396 P1: published, not written -- no verdict
    assert r["unwritten"] and r["verdict"] == "INCOMPLETE"
    assert any(f.startswith("T3 plate 1/1") for f in r["fails"])


def test_the_road_layer_never_reads_the_mesh_inside_a_judged_deck_ring(monkeypatch):
    ring = [_ll(-10, -20), _ll(10, -20), _ll(10, -5), _ll(-10, -5)]
    road = [_ll(-30, -12), _ll(30, -12)]
    monkeypatch.setattr(DR, "road_lines", lambda *_a, **_k: [(-7, "service", road, False)])
    mesh = _Mesh()

    def sample(lo, la):
        return DC.mesh_z(mesh, lo, la)
    plain = DR.road_layer([("S", LAT, LON, 60.0)], sample, "")
    assert plain["sites"][0]["verdict"] == "FAIL"                    # reads the cut floor
    deck = DR.road_layer([("S", LAT, LON, 60.0)], sample, "",
                         decks=DT.road_decks([types.SimpleNamespace(
                             plates=[DT.Plate(ring, [[ring[0], ring[3]]], [[(-1.0, 0.0)] * 2])])]))
    assert deck["sites"][0]["verdict"] == "PASS"


def test_the_road_layer_never_reads_the_mesh_inside_a_generated_deck_ring(tmp_path,
                                                                         monkeypatch):
    """#2415 KPHX ``pol284``: a generated deck is no ``object_floors``
    record, so no T3 row carries it; its ring reaches the road layer from
    the design surface beside the patch, with or without a measured pack."""
    import json
    ring = [_ll(-10, -20), _ll(10, -20), _ll(10, -5), _ll(-10, -5)]
    patch = tmp_path / "ABCD_auto.patch.osm"
    patch.write_text("<osm/>", encoding="utf-8", newline="\n")
    assert DT.road_decks((), str(patch)) == []                       # no surface beside it
    (tmp_path / "ABCD.graded.json").write_text(json.dumps({"provenance": {"generated": {
        "decks": [{"object_id": "o4gen_x", "ring": [[lo, la] for la, lo in ring]}]}}}),
        encoding="utf-8", newline="\n")
    assert DT.road_decks((), str(patch)) == [ring]
    road = [_ll(-30, -12), _ll(30, -12)]
    monkeypatch.setattr(DR, "road_lines", lambda *_a, **_k: [(-7, "service", road, False)])
    mesh = _Mesh()

    def sample(lo, la):
        return DC.mesh_z(mesh, lo, la)
    got = DR.road_layer([("S", LAT, LON, 60.0)], sample, "", decks=DT.road_decks((), str(patch)))
    assert got["sites"][0]["verdict"] == "PASS"


def test_the_replay_runs_the_predicted_gate_after_verify(tmp_path, monkeypatch, capsys):
    import drawn_gate
    import v2_solve_replay as R
    (tmp_path / "ABCD_auto.patch.osm").write_text("<osm/>", encoding="utf-8", newline="\n")
    seen = []
    monkeypatch.setattr(drawn_gate, "main", lambda argv: seen.append(argv) or 1)
    a = types.SimpleNamespace(emit=str(tmp_path), verify=True, predict_plan=None,
                              site=["N=1.0,2.0", "3.0,4.0,50"])
    R._predicted_gate(a)
    assert seen == [["ABCD", "--predict", str(tmp_path / "ABCD_auto.patch.osm"),
                     "--site=N=1.0,2.0", "--site=S2=3.0,4.0,50"]]
    a.site = []
    R._predicted_gate(a)
    assert "drawn_gate.py ABCD --predict" in capsys.readouterr().out and len(seen) == 1


class _Ledge(_Mesh):
    """The cut's faces stand 0.6 m inside the plates' sides: a ledge of
    ground beside it (owner RULINGS 2026-12-08y (1))."""

    def elevation_at_or_none(self, lat, lon):
        x = (lon - LON) * DC.M_PER_DEG * math.cos(math.radians(LAT))
        return self.floor if abs(x) <= 9.4 else self.ground


def _roof_fails(tmp_path, x, floor=94.0):
    (r,) = _row(tmp_path, mesh=_Ledge(floor=floor), roof=(-x, x, -0.9, -0.1, -4, 4))
    return [f for f in r["fails"] if f.startswith("T2 roof")]


def test_a_roof_resting_on_the_ledge_by_its_plates_end_lines_is_not_t2s(tmp_path):
    """#2396 R3 / RULINGS 2026-12-09i: a roof member rests where its plates
    rest -- its ends on the ledge, within the plates' rest band (their end
    lines, run on across the gap), are judged as the plates' are (not
    T2's); off the band the ground over its underside still fails."""
    for k in "ab":
        (tmp_path / k).mkdir()
    assert _roof_fails(tmp_path / "a", 9.9) == []
    assert _roof_fails(tmp_path / "b", 7.0, floor=99.5)


# -- the bridge ends (SEATING-CONTRACT C4, owner 2026-12-19T01:17Z) ---------

def _bridge(tmp_path, kind, elevation=None, ground=100.0, role="stub"):
    """A deck 60 m along its end lines (x) and 12 m along the way (z), top y
    5, no hard deck, over a road 5 m down: ``(rows, print)`` of its ends as
    written ``kind``."""
    (tmp_path / "objects").mkdir(exist_ok=True)
    (tmp_path / "objects" / "deck.obj").write_text(
        _solid_obj(-30.0, 30.0, 4.0, 5.0, -6.0, 6.0), encoding="utf-8", newline="\n")
    row = (f"OBJECT 0 {LON} {LAT} 0.0\n" if kind == "OBJECT"
           else f"OBJECT_MSL 0 {LON} {LAT} {elevation} 0.0\n")

    def dump(name, text):
        (tmp_path / name).write_text("OBJECT_DEF objects/deck.obj\n" + text,
                                     encoding="utf-8", newline="\n")
        return dsf_text.read_dump(str(tmp_path / name), accept_polygon=lambda _p: False)

    class Mesh:                              # the cut under the deck, 5.8 m down
        def elevation_at_or_none(self, lat, lon):
            x = (lon - LON) * DC.M_PER_DEG * math.cos(math.radians(LAT))
            return (94.2 if abs(LAT - lat) * DC.M_PER_DEG < 6.0
                    else ground(x) if callable(ground) else ground)
    pristine = {TILE: dump("p.txt", f"OBJECT 0 {LON} {LAT} 0.0\n")}
    drawn = DC.Drawn(dump("w.txt", row).placements, str(tmp_path), Mesh())
    # the published stations crowd one corner of each end line: the axis is
    # the lines' own direction, never the line between the stations' means
    ends = {"A": [_ll(x, -6.0) for x in (-29.0, -28.0, -27.0, 5.0)],
            "B": [_ll(x, 6.0) for x in (29.0, 28.0, 27.0, -5.0)]}
    ring = [list(_ll(x, z)) for x, z in ((-30, -6), (30, -6), (30, 6), (-30, 6))]
    rebake = {"units": [{"members": [{
        "id": "dsf:obj0", "resource": "objects/deck.obj", "plate_kind": "deck", "plate_y": 5.0,
        "deck_rings": [{"ring": ring, "stations": [list(q) for v in ends.values() for q in v],
                        "tops": [0.0] * 8}]}]}]}
    side = {"deck_anchors": [{"object": "dsf:obj0", "end": k, "family": "taxi",
                              "stations": [list(q) for q in v]} for k, v in ends.items()]}
    rd = DT.Reading(drawn, lambda la, lo: DC.mesh_z(drawn.mesh, lo, la),
                    lambda la, lo: role, pristine, TILE, Law.for_airport("XXXX"), DC.stem)
    zero = DC.drawn_members.written_zeros(drawn, pristine, TILE, DC.stem)
    return DT.bridge_end_rows(side, rebake, rd, zero)


def test_c4_passes_a_flush_bridge_deck_and_fails_one_six_centimetres_off(tmp_path):
    flush = _bridge(tmp_path, "OBJECT_MSL", 95.0)
    assert [r["verdict"] for r in flush] == ["PASS", "PASS"]
    # both ends are the LONG sides, 60 m of stations each, N and S
    assert sorted(r["site"].split()[-1] for r in flush) == ["N", "S"]
    assert all(len(r["stations"]) >= 11 for r in flush)
    off = _bridge(tmp_path, "OBJECT_MSL", 95.06)
    assert [r["verdict"] for r in off] == ["FAIL", "FAIL"]       # one bar: 0.05 m, no slack
    assert all(len(r["off"]) == len(r["stations"]) for r in off)
    assert all(r["delta"] == pytest.approx(0.06) for r in off)


def test_c4_a_corner_takes_8_cm_only_where_the_ways_own_slope_proves_it(tmp_path, capsys):
    """RULINGS 2026-12-19b: at a level 60 m end no height of the rigid deck
    serves a way sloping 0.2 % along it; a way one height serves, a deck
    worse than 8 cm and a step in the way all stay on 0.05 m."""
    def ends(tilt, deck):
        return _bridge(tmp_path, "OBJECT_MSL", 95.0 + deck, ground=lambda x: 100.0 + tilt(x))
    proven = ends(lambda x: 0.002 * x, 0.01)                     # 0.06 at best, 0.07 as set
    assert [r["verdict"] for r in proven] == ["PASS", "PASS"]
    assert all(r["delta"] == pytest.approx(0.07) for r in proven)
    assert all(r["slope"]["worst"] == pytest.approx(0.06) and r["slope"]["slope"] == 0.002
               and r["slope"]["shift"] == pytest.approx(-0.01) for r in proven)
    DC.DT.print_row(proven[0])
    assert "slopes 0.20 % along this end" in capsys.readouterr().out
    for tilt, deck in ((lambda x: 0.001 * x, 0.04),              # 0.03 at best: set wrong
                       (lambda x: 0.002 * x, 0.03),              # 0.09 > 8 cm
                       (lambda x: 0.06 if x > 1.0 else -0.06, 0.0)):     # a 12 cm step
        assert [r["verdict"] for r in ends(tilt, deck)] == ["FAIL", "FAIL"]


def test_c4_reads_a_deck_kept_as_authored_as_x_plane_drapes_it(tmp_path, capsys):
    rows = _bridge(tmp_path, "OBJECT")       # draped on the cut floor: 94.2 + 5
    assert all(r["verdict"] == "FAIL" and r["delta"] == pytest.approx(-0.8) for r in rows)
    DC.DT.print_row(rows[0])
    assert "written OBJECT" in capsys.readouterr().out


def test_c4_never_passes_an_end_no_way_meets_on_the_ground_bar(tmp_path):
    rows = _bridge(tmp_path, "OBJECT_MSL", 95.3, role=None)
    assert [r["verdict"] for r in rows] == ["NOT MEASURED"] * 2
    assert all(r["beside"] and not r["stations"] for r in rows)


def test_c4_reads_no_deck_the_bridge_code_did_not_recognise():
    m = {"id": "dsf:obj0", "deck_kind": "signature", "deck_top_y": 5.0, "plate_kind": "",
         "deck_ends": [[[0, 0], [0, 1]], [[1, 0], [1, 1]]], "deck_ring": [[0, 0], [0, 1], [1, 1]]}
    assert DT._published_ends(m, []) == []
    assert len(DT._published_ends({**m, "free_bridge": "fb"}, [])) == 2


def test_c4_end_line_leaves_out_a_stub_on_the_flank():
    """KPHX TaxiwayBridgeC: rail stubs on a deck's flanks face the same way as
    its end; the end line is the end's own."""
    _m, ll = DT._local(33.0, -112.0)
    ring = [ll(*q) for q in ((0, 0), (60, 0), (60, 80), (62, 80), (62, 83), (60, 83), (60, 150),
                             (0, 150), (0, 83), (-2, 83), (-2, 80), (0, 80))]
    ends = {"A": [ll(x, 0) for x in (5, 20, 50)], "B": [ll(x, 150) for x in (5, 30, 50)]}
    m = {"id": "dsf:obj0", "plate_y": 5.0,
         "deck_rings": [{"ring": ring, "stations": [*ends["A"], *ends["B"]]}]}
    got = DT._published_ends(m, [{"end": k, "stations": v, "family": "taxi"}
                                 for k, v in ends.items()])
    to_m, _ll = DT._local(33.0, -112.0)
    for (_r, line, _y, _w), y in zip(got, (0.0, 150.0), strict=True):
        pts = [to_m(*q) for q in (line[0], line[-1])]
        assert all(abs(p[1] - y) < 0.3 for p in pts), pts
        assert abs(abs(pts[0][0] - pts[1][0]) - 60.0) < 0.6


def test_a_bodys_zero_is_read_off_the_file_it_was_written_to(tmp_path):
    """#1102: a member planned against its own zero has it restored in the
    file, so the plan's offset is not the drawn one (KPHX TaxiwayBridgeA)."""
    import drawn_check as DC
    (tmp_path / "a.obj").write_text("I\n800\nOBJ\n# o4 split of x.obj body b0 offset 0 5.749 0\n",
                                    encoding="utf-8", newline="")
    plan = {"pack_root": str(tmp_path), "splits": [{"bodies": [
        {"new_resource": "a.obj", "authored_offset": [0.0, 1.283, 0.0]},
        {"new_resource": "gone.obj", "authored_offset": [0.0, 2.0, 0.0]}]}]}
    assert DC.body_offsets_y([plan]) == {"a.obj": 5.749, "gone.obj": 2.0}


def test_c4_reads_the_ground_at_every_landing_of_a_pack_that_ships_its_own():
    """KPHX's east road bridge: no unit in the plan, so no row said that the ground at its
    south end stood 0.9 m over his pads."""
    ring = [list(_ll(x, z)) for x, z in ((0, 0), (12, 0), (12, 6), (0, 6))]
    side = {"authored_ground": {"landings": [
        {"kind": "landing", "structure": 7, "z": 100.0, "ring_ll": ring}]}}
    flush, = DT.landing_rows(side, lambda la, lo: 100.04)
    assert flush["verdict"] == "PASS" and len(flush["stations"]) > 40
    hump, = DT.landing_rows(side, lambda la, lo: 100.9 if lo > _ll(6, 0)[1] else 100.0)
    assert hump["verdict"] == "FAIL" and hump["delta"] == pytest.approx(-0.9)
    DT.print_row(hump)
    assert DT.landing_rows(side, lambda la, lo: None) == []      # the neighbour tile's


@pytest.mark.parametrize("ground,his,verdict", [
    (99.88, 87.88, "PASS"), (100.0, 87.88, "FAIL"),     # his pad 0.12 m under his deck
    (100.0, math.nan, "PASS"), (100.0, 82.0, "PASS"),   # none of his, or his trench's floor
    (94.0, 82.0, "FAIL")])
def test_c4_at_an_end_on_the_authors_own_pad_is_his_offset(ground, his, verdict):
    ring = [list(_ll(x, z)) for x, z in ((0, 0), (12, 0), (12, 2), (0, 2))]
    side = {"authored_ground": {"shifts": {"7": 12.0}, "landings": [
        {"kind": "end", "structure": 7, "z": 100.0, "ring_ll": ring}]}}
    row, = DT.landing_rows(side, lambda la, lo: ground,
                           (lambda at: np.full(len(at), his), 0.5))
    assert row["verdict"] == verdict

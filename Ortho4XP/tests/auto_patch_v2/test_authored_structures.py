"""THE CONNECTED STRUCTURES of a pack (``msfs_structures.json``; spec
``author-heights-spec-20261221`` part 4): each seated whole at one zero on
the finished ground, every row of the pack named once."""
from __future__ import annotations

import dataclasses
import json

import authored_world as W
import pytest
from auto_patch_v2.airport import authored_ground as AG
from auto_patch_v2.constraints.authored_ground import _terrain, with_shift
from auto_patch_v2.law import Law
from auto_patch_v2.model.rebake import RebakePlan
from auto_patch_v2.model.structures import AUTHORED_MARK, OBJECT_FLOOR_REF
from auto_patch_v2.pipeline import emit_stage as ES
from test_authored_ground import patch  # noqa: F401 -- the module fixture

TILE = "+10+020"
NAME = W.DSF.as_posix()
#: the sample's six rows, as its dump prints them
ROWS = [
    ("m0", "OBJECT", 20.0, 10.0, None), ("m1", "OBJECT_MSL", 20.0, 10.0, 102.000015259),
    ("m2", "OBJECT_MSL", 20.0, 10.0, 102.000015259),
    ("m3", "OBJECT_MSL", 20.0, 10.0, 102.000015259),
    ("m4", "OBJECT_MSL", 20.0, 10.0, 104.000045777),
    ("m5", "OBJECT_AGL", 20.007291249, 10.007232836, 0.994888228)]


def row(i, tile=TILE, **kw):
    obj, kind, lon, lat, value = ROWS[i]
    return {"tile": tile, "object": f"objects/{obj}.obj", "at": [lon, lat], "hdg": 0.0,
            "kind": kind, "value": value, **kw}


def member(name, up, *rows, **kw):
    return {"id": name, "model": name, "rows": list(rows),
            "up": {"value": up, "source": "unknown" if up is None else "author"}, **kw}


def contact(name, at, up, shape=None, foot="up", ground=None):
    return {"member": name, "at": list(at), "up": up, "kind": "stands", "shape": shape,
            "foot": up if foot == "up" else foot, "ground_msl": {"value": ground}}


def structure(sid, members, contacts, tolerance=0.05, **kw):
    return {"id": sid, "kind": "structure", "members": members, "contacts": contacts,
            "tolerance_m": tolerance, **kw}


#: a point of open ground 700 m from the airport (the survey: 100.584)
OPEN = (20.0, 10.0075)
#: a point on the sample's pad 2.1 (authored 102.0), its feature index
PAD, PAD_N = (20.0006, 10.0004), 1
#: a garage on the pad, a car on its roof (a terrain row), one of unknown height
GARAGE = structure("garage", [
    member("g", 0.0, row(1)), member("car", 5.0, row(0)), member("lamp", None, row(2))],
    [contact("g", PAD, 0.0, PAD_N), contact("g", OPEN, 0.0)],
    zero_msl={"value": 102.0, "source": "derived", "evidence": {"buried_up_to_m": 0.95}})


@pytest.fixture(scope="module")
def built(patch, tmp_path_factory):  # noqa: F811
    tmp = tmp_path_factory.mktemp("structures")
    return W.build(tmp, patch, structures=([GARAGE], [row(3), row(4), row(5)]),
                   cache=tmp / "mod")


def plan_of(w):
    return RebakePlan.from_json((w.out / "TEST.rebake.json").read_text(encoding="utf-8"))


def seats_of(w, text=None):
    p = plan_of(w).authored_ground
    text = text or (W.FIX / "+10+020.dsf.fixture.text").read_text(encoding="utf-8")
    return {s.index: s for s in AG.row_seats(
        p["dsfs"][NAME], NAME, text, AG.read_structures(str(w.root)), p["structures"]["zeros"])}


def test_a_garage_and_the_cars_on_its_roof_share_one_zero(built):
    """Every member of a known height stands at the zero plus it, a terrain
    row too; the zero is the author's pad moved by its shift, the contact on
    open ground unread; a member of unknown height and the fixed row of no
    structure keep their height plus their shift; the rest is untouched."""
    shift, plan = built.pm.authored_shift, plan_of(built)
    zero = plan.authored_ground["structures"]["zeros"]["garage"]
    assert zero == pytest.approx(102.0 + shift[2], abs=0.011)
    seats = seats_of(built)
    assert sorted(seats) == [0, 1, 2, 3, 4]
    assert seats[1].elevation == pytest.approx(zero, abs=1e-6)
    assert seats[0].elevation == pytest.approx(zero + 5.0, abs=1e-6)
    assert seats[2].elevation == pytest.approx(102.000015259 + shift[1], abs=1e-3)
    assert seats[4].elevation == pytest.approx(104.000045777 + shift[2], abs=1e-3)
    assert plan.counts["structure_member_unknown"] == 1 and plan.counts["structure_rows"] == 2
    said = built.res.report["warnings"]
    assert any("structure_member_unknown: 1 " in w and "garage/lamp" in w for w in said)
    stamp = AG.recorded_shift(str(built.root.parents[1] / "mod" / "Made up"), "TEST")
    assert stamp == plan.authored_ground["shift"] == AG.shift_digest(shift, {"garage": zero})
    assert f"o4_authored_shift='{stamp}'" in (built.out / "TEST_auto.patch.osm").read_text(
        encoding="utf-8")[:4000]


def test_the_written_dsf_has_the_structure_s_rows(built, monkeypatch, tmp_path):
    """The existing writer turns a terrain row into a fixed one at the
    member's height."""
    from types import SimpleNamespace

    import O4_File_Names as FNAMES
    from auto_patch import object_stage as stage
    from auto_patch_v2.airport.dsf_write import edit_dump
    monkeypatch.setattr(FNAMES, "airport_mod_cache_root", lambda: str(tmp_path / "mod"))
    dump = W.FIX / "+10+020.dsf.fixture.text"
    from auto_patch import dsf_reader
    monkeypatch.setattr(dsf_reader, "ensure_dsf_text_path", lambda *a, **k: str(dump))
    plan = dataclasses.replace(plan_of(built), pack_root=str(built.root))
    tile = SimpleNamespace(lat=10, lon=20, build_dir=str(tmp_path))
    half = stage._authored_half(plan, tile)
    zero = plan.authored_ground["structures"]["zeros"]["garage"]
    out = [ln.split() for ln in edit_dump(dump.read_text(encoding="utf-8"), half.plan).splitlines()
           if ln.startswith("OBJECT") and not ln.startswith("OBJECT_DEF")]
    assert out[0][0] == "OBJECT_MSL" and float(out[0][4]) == pytest.approx(zero + 5.0, abs=1e-3)
    assert out[5][0] == "OBJECT_AGL"
    ag = plan.authored_ground
    other = {**ag, "structures": {**ag["structures"], "file": "0" * 16}}
    with pytest.raises(AG.AuthoredGroundError, match="changed since this tile's patch"):
        stage._authored_half(dataclasses.replace(plan, authored_ground=other), tile)


def _file(*structures, decks=None):
    return AG.Structures(
        "x", {}, {s["id"]: tuple(AG._Contact(
            c["member"], *c["at"], c["up"], c["shape"], c["ground_msl"]["value"], c["foot"],
            c.get("decides", True))
            for c in s["contacts"]) for s in structures},
        {s["id"]: s["tolerance_m"] for s in structures}, {}, (),
        {s["id"]: s.get("buried_up_to_m", 0.0) for s in structures}, decks or {},
        {s["id"]: s["zero"] for s in structures if "zero" in s})


def _zeros(w, *structures):
    """``emit_stage._structure_zeros`` of ``structures`` on the built airport."""
    st = _file(*structures)
    from auto_patch_v2.emit.graded import graded_surface
    law = Law.for_airport("TEST")
    a = w.airport
    surf = graded_surface(w.pm, law, w.res.solution, a.frame.origin, a.frame.crs)
    return ES._structure_zeros(w.pm, law, surf, dataclasses.replace(a, authored_structures=st))


def test_a_track_of_several_piers_takes_the_median_and_disagreement_is_said(built):
    """One zero for the whole track, no tilt: the median over its piers.  A
    pier off the ground by more than the tolerance is said, the worst named;
    within it, not; one under it no deeper than the foundations is none."""
    at = [(20.0, 10.0075 + 0.0002 * k) for k in range(3)]
    ups = (0.0, 0.1, -3.0)
    piers = [contact(f"t{k}", p, u) for k, (p, u) in enumerate(zip(at, ups, strict=True))]
    got = _zeros(built, structure("track", [], piers), structure("level", [], piers[:2], 0.15),
                 structure("none", [], []), structure("deep", [], piers, 0.15,
                                                      buried_up_to_m=3.0))
    assert got["zeros"] == {"track": pytest.approx(W.FIELD, abs=1e-3),
                            "level": pytest.approx(W.FIELD - 0.05, abs=1e-3),
                            "deep": pytest.approx(W.FIELD, abs=1e-3)}
    assert [(*d[:3], d[5]) for d in got["disagree"]] == [
        ("track", 2, "t2", pytest.approx(-3.0, abs=2e-3))]
    assert got["no_ground"] == ["none"]


def test_a_zero_on_the_author_s_ground_is_fixed_and_its_feet_are_measured(built):
    """The author's ground at its shift less the contact's height, whatever
    the solved ground is there; the disagreement is the visible foot's, not
    the contact's, which agrees by construction."""
    shift = built.pm.authored_shift
    got = _zeros(built, structure("s", [], [
        contact("a", PAD, 0.5, PAD_N, foot=0.5), contact("b", PAD, 0.5, PAD_N, foot=2.0),
        contact("c", OPEN, 40.0)]))
    assert got["zeros"] == {"s": pytest.approx(101.5 + shift[2], abs=2e-3)}
    (sid, n, _worst, *_at, off), = got["disagree"]
    assert (sid, n) == ("s", 2) and off == pytest.approx(101.5 + shift[2] + 40 - W.FIELD, abs=2e-3)
    assert got["survey"] == []


def test_a_known_zero_moves_by_the_shift_and_a_pier_decides_nothing(built):
    """A structure the file knows stands at the author's own height plus the
    shift, whatever its contacts say; one it does not know is seated on the
    contacts that decide, and a deep pier is measured only."""
    shift = built.pm.authored_shift
    pier = {**contact("p", (20.0, 10.0077), -11.0), "decides": False}
    got = _zeros(built, structure("known", [], [contact("a", PAD, 9.0, PAD_N), pier], zero=95.0),
                 structure("open", [], [contact("d", (20.0, 10.0075), 0.0), pier, pier, pier]),
                 structure("piers", [], [pier]))
    assert got["zeros"] == {"known": pytest.approx(95.0 + shift[2], abs=2e-3),
                            "open": pytest.approx(W.FIELD, abs=1e-3)}
    assert got["no_ground"] == ["piers"]
    assert {d[0]: d[2] for d in got["disagree"]}["open"] == "p"


@pytest.mark.parametrize("shaped", [True, False])
def test_a_derived_deck_moves_with_the_structure_that_draws_it(built, shaped):
    """Its heights plus the shift every reader adds are the drawn ones moved
    by the structure's own zero less the drawn zero, on the author's ground
    or, with no contact there, on the survey; the author's own shapes stay."""
    g = built.airport.authored_ground
    road = dataclasses.replace(next(s for s in g.shapes if s.kind == "deck"), n=99, derived=True)
    st = _file(structure("road", [], [contact("r", PAD, 0.5, PAD_N) if shaped else
                                      contact("r", OPEN, 0.5)]), decks={99: ("road", 90.0)})
    a = dataclasses.replace(built.airport, authored_structures=st, authored_ground=(
        dataclasses.replace(g, shapes=(*g.shapes, road))))
    shift = built.pm.authored_shift
    zeros, survey = AG.fixed_zeros(a, shift)
    want = 101.5 + shift[2] if shaped else W.FIELD - 0.5
    assert zeros == {"road": pytest.approx(want, abs=2e-3)}
    assert survey == ([] if shaped else ["road"])
    first = AG.placed_decks(a, a.authored_ground, {})
    # the map with an authored floor and a derived one, before the shift
    was = built.pm.object_floors[0]
    k = int(was.id.split(AUTHORED_MARK)[1].split(".")[0])
    drawn = dataclasses.replace(was, id=f"{OBJECT_FLOOR_REF}{AUTHORED_MARK}-1.99")
    pm = with_shift(dataclasses.replace(built.pm, authored_ground=first,
                                        object_floors=(was, drawn)), shift,
                    AG.placed_decks(a, first, shift))
    assert shift[k] != 0.0
    assert pm.object_floors[0].faces[..., 2] == pytest.approx(was.faces[..., 2] + shift[k])
    assert (pm.object_floors[1].faces == drawn.faces).all()
    got = pm.authored_ground
    assert got.shapes[:-1] == g.shapes                  # a reader adds these their shift
    assert got.shapes[-1].z == pytest.approx([z + want - 90.0 for z in road.z], abs=2e-3)
    assert got.shapes[-1].z2 == pytest.approx([z + want - 90.0 for z in road.z2], abs=2e-3)
    assert AG.placed_decks(a, got, shift).shapes == got.shapes
    alone = AG.placed_decks(dataclasses.replace(a, authored_structures=None), first, shift)
    assert alone.shapes[-1].z == pytest.approx([z + shift[road.structure] for z in road.z])
    assert _terrain(a.authored_ground, Law.for_airport("TEST"), a) == _terrain(
        g, Law.for_airport("TEST"), a)


def test_a_wall_s_low_ground_is_the_surface_beside_it():
    """``low_surface`` per stretch where the file has it, the drawn foot where
    it has none; without the key the foot, as ever."""
    def z2(**kw):
        return AG._shape({"geometry": {"type": "LineString", "coordinates": [
            [k, 0.0, 10.0] for k in range(4)]}, "properties": {
                "kind": "wall", "structure": 1, "low": "left", "thickness_m": 0.3,
                "foot": [1.0, 2.0, 3.0, 4.0], **kw}}, 0, lambda x, y: (x, y)).z2
    assert z2() == (1.0, 2.0, 3.0, 4.0)
    assert z2(low_surface=[8.0, 7.0, None]) == (8.0, 7.0, 7.0, 4.0)
    with pytest.raises(ValueError, match="2 heights for 3 stretches"):
        z2(low_surface=[8.0, 7.0])


def test_two_tiles_write_one_zero(tmp_path):
    """A structure over a tile edge: the second tile takes the recorded zero
    though it reads the ground a hair off; its rows stand at the same one.
    Ground that moved further is recorded, and the first tile's stamp is no
    longer the airport's; a pack without the file leaves no zero behind."""
    rec = tmp_path / AG.SHIFT_RECORD.format("TEST")
    rec.write_text('{"key": "k", "shifts": {"1": 0.5}}', encoding="utf-8", newline="\n")
    d = str(tmp_path)
    first = AG.settled_zeros(d, "TEST", "f", {"track": 341.2})
    stamp = AG.recorded_shift(d, "TEST")
    assert stamp == AG.shift_digest({1: 0.5}, first)
    second = AG.settled_zeros(d, "TEST", "f", {"track": 341.23})
    assert second == first and AG.recorded_shift(d, "TEST") == stamp
    ends = [_dump([f"OBJECT 0 {lon:.9f} 10.000000000 0.000000"]) for lon in (20.9, 21.1)]
    st = AG.Structures("f", {}, {"track": ()}, {"track": 0.05}, {
        t: {("objects/m0.obj", "OBJECT", lon, 10.0, 0.0, 0.0): (1, "track", up)}
        for t, lon, up in (("+10+020", 20.9, 6.0), ("+10+021", 21.1, 6.5))}, ())
    z = [AG.row_seats({"rows": 1, "msl_rows": None, "runs": []}, f"{t}.dsf", text, st, second)[0]
         .elevation for t, text in zip(("+10+020", "+10+021"), ends, strict=True)]
    assert z == [347.2, 347.7]
    assert AG.settled_zeros(d, "TEST", "f", {"track": 342.0}) == {"track": 342.0}
    assert AG.recorded_shift(d, "TEST") != stamp
    assert AG.settled_zeros(d, "TEST", "", {}) == {}
    assert AG.recorded_shift(d, "TEST") == AG.shift_digest({1: 0.5})


def _dump(rows):
    return "\n".join(["OBJECT_DEF objects/m0.obj", *rows, ""])


def test_a_row_over_the_ground_becomes_a_fixed_one():
    key = ("objects/m0.obj", "OBJECT_AGL", 20.0, 10.0, 1.5, 90.0)
    st = AG.Structures("f", {}, {"s": ()}, {"s": 0.05}, {TILE: {key: (1, "s", 4.0)}}, ())
    text = _dump(["OBJECT_AGL 0 20.000000000 10.000000000 1.500000 90.000000"])
    seat, = AG.row_seats({"rows": 1, "msl_rows": None, "runs": []}, NAME, text, st, {"s": 100.0})
    assert seat.elevation == 104.0


def test_identical_rows_are_one_entry_with_a_count():
    line = "OBJECT 0 20.000000000 10.000000000 90.000000"
    key = ("objects/m0.obj", "OBJECT", 20.0, 10.0, 0.0, 90.0)

    def st(n):
        return AG.Structures("f", {}, {"s": ()}, {"s": 0.05}, {TILE: {key: (n, "s", 1.0)}}, ())
    assert AG.structure_rows(st(2), NAME, _dump([line] * 2)) == [(0, "s", 1.0), (1, "s", 1.0)]
    with pytest.raises(AG.AuthoredGroundError, match="row 2 of .*as often as the DSF has it"):
        AG.structure_rows(st(2), NAME, _dump([line] * 3))
    with pytest.raises(AG.AuthoredGroundError, match="does not have: OBJECT objects/m0.obj"):
        AG.structure_rows(st(2), NAME, _dump([line]))


def test_a_file_that_is_not_the_pack_s_is_refused(patch, tmp_path):  # noqa: F811
    """A row in neither list or in both, a stale DSF or terrain sha and
    another schema stop the airport, the row named."""
    rest = [row(3), row(4), row(5)]
    with pytest.raises(AG.AuthoredGroundError, match=r"row 5 .*OBJECT_AGL objects/m5.obj at 10"):
        W.build(tmp_path / "neither", patch, structures=([GARAGE], rest[:2]))
    p = W.pack(tmp_path / "both", W.document(), structures=([GARAGE], [*rest, row(0)]))
    with pytest.raises(AG.AuthoredGroundError, match="twice: OBJECT objects/m0.obj at 10"):
        AG.read_structures(str(p))
    p = W.pack(tmp_path / "stale", W.document(), structures=([GARAGE], rest))
    ground, file = AG.read(str(p), lambda lon, lat: (lon, lat)), p / AG.STRUCTURES
    was = json.loads(file.read_text(encoding="utf-8"))

    def write(**kw):
        file.write_text(json.dumps({**was, **kw}), encoding="utf-8", newline="\n")
    AG.check_dsfs(ground, str(p), got := AG.read_structures(str(p), ground))
    assert got.buried_m == {"garage": 0.95}
    stamp = AG.digest(str(p), structures=True)
    write(terrain_sha256="0" * 64)
    assert AG.digest(str(p), structures=True) != stamp
    assert AG.digest(str(p)) == stamp.split("+")[0] == ground.sha256
    with pytest.raises(AG.AuthoredGroundError, match="written for another msfs_terrain"):
        AG.read_structures(str(p), ground)
    write(objects={NAME: {"sha256": "0" * 64, "rows": 6}})
    with pytest.raises(AG.AuthoredGroundError, match="re-export the pack"):
        AG.check_dsfs(ground, str(p), AG.read_structures(str(p), ground))
    write(schema="xptb.structures/2")
    with pytest.raises(AG.AuthoredGroundError, match="xptb.structures/2"):
        AG.read_structures(str(p))


def test_a_derived_surface_is_no_ground_of_the_elevation_mask(tmp_path):
    import O4_Airport_Elevation_Insets as INSETS
    doc = W.document()
    deck = next(f for f in doc["features"] if f["properties"]["kind"] == "deck")
    road = json.loads(json.dumps(deck))
    road["properties"]["source"] = "derived"
    p = W.pack(tmp_path, {**doc, "features": [*doc["features"], road]})
    ground = AG.read(str(p), lambda lon, lat: (lon, lat))
    assert [s.derived for s in ground.shapes if s.kind == "deck"] == [False, True]
    assert len(INSETS._authored_footprints(str(p / W.DSF))) == 5

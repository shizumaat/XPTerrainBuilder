"""The drawn gate's AUTHORED-GROUND layer (owner 2026-12-20): the drawn
ground on a pack's pads and floors against their stated heights plus the
shift the build recorded.  The converter's made-up airport, a drawn ground
of one height.  And the author's-heights checks on tiny made-up scenes: each
fails on its fault and passes without it."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest
import shapely

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "tools" / "harness"), str(HERE.parent / "tools")]
FIX = HERE / "auto_patch_v2" / "fixtures" / "authored2" / "TEST"

import drawn_authored as DA  # noqa: E402
from auto_patch_v2.airport import authored_ground as AG  # noqa: E402
from auto_patch_v2.geom.authored_ground import Ground, Shape  # noqa: E402
from drawn_site import Frame  # noqa: E402


@pytest.fixture
def pack(tmp_path):
    shutil.copyfile(FIX / AG.FILENAME, tmp_path / AG.FILENAME)
    return str(tmp_path)


def _side(tmp_path, pack, **rec):
    p = tmp_path / "x.axes.json"
    rec = {"file": AG.digest(pack), "shifts": {"1": 5.0, "2": 0.0}, **rec}
    p.write_text(json.dumps({"authored_ground": rec}), encoding="utf-8", newline="\n")
    return str(p)


def test_every_shape_is_read_at_its_moved_height(tmp_path, pack):
    """The floor (95 m, moved 5) and one pad (102) stand on a ground of 100 and
    102; the other pad (104) is 2 m over it and is named."""
    floor = AG.read(pack, lambda x, y: (x, y)).of("floor")[0].polygon
    rep = DA.authored_layer(pack, _side(tmp_path, pack),
                            lambda x, y: 100.0 if floor.covers(shapely.Point(x, y)) else 102.0)
    assert rep["verdict"] == "FAIL" and rep["failed"] == 1 and rep["measured"] >= 10
    assert rep["sites"][0]["off_m"] == -2.0 and rep["sites"][0]["shape"].startswith("pad 2.")


def test_no_shift_or_another_file_is_not_measured(tmp_path, pack):
    assert DA.authored_layer(pack, str(tmp_path / "none.json"), lambda x, y: 0.0
                             )["verdict"] == "NOT MEASURED"
    assert DA.authored_layer(pack, _side(tmp_path, pack, file="other"), lambda x, y: 0.0
                             )["verdict"] == "NOT MEASURED"


def test_no_authored_ground_no_layer(tmp_path):
    assert DA.authored_layer(str(tmp_path), "", lambda x, y: 0.0) is None


# -- the author's heights on made-up products ---------------------------------

FRAME = Frame(10.0, 20.0)


def quad(x0, y0, x1, y1, *z):
    """Two triangles over a plan rectangle (heights at its corners from the
    south-west, going round by the south-east), drawn to be seen from above."""
    z = z if len(z) == 4 else z * 4
    a, b, c, d = ((x0, y0, z[0]), (x1, y0, z[1]), (x1, y1, z[2]), (x0, y1, z[3]))
    return np.array([[a, c, b], [a, d, c]], float)


def model(*quads):
    """Those quads as an OBJ's own triangles (x east, y up, z south)."""
    t = np.concatenate(quads)
    return np.stack([t[..., 0], t[..., 2], -t[..., 1]], -1)


def row(name, e, n, base, tile="+10+020"):
    la, lo = FRAME.leave(e, n)
    return DA.Row(tile, f"objects/{name}.obj", "OBJECT_MSL", float(la), float(lo), 0.0, base)


def said(name, e, n, over):
    la, lo = FRAME.leave(e, n)
    return {"model": name, "lat": str(la), "lon": str(lo), "msfs_alt_is_agl": "yes",
            "height_above_ground_m": str(over)}


def scene(mesh, rows=(), models=None, shapes=(), **kw):
    ground = Ground("", "", "", tuple(shapes), {}) if shapes else None
    models = models or {}
    return DA.Scene("TEST", list(rows), FRAME, np.concatenate(mesh), ground=ground,
                    solid=lambda n: models[n.split("/")[-1][:-4]], **kw)


def box(x0, y0, x1, y1):
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def test_the_products_frame_draws_a_model_where_its_row_says():
    s = scene([quad(-50, -50, 50, 50, 7.0)])
    got = s.placed(row("m", 5, 6, 100.0), model(quad(0, 0, 2, 4, 3.0)))
    assert np.allclose(got.reshape(-1, 3).max(0), [7, 10, 103])
    assert len(DA._up(got, DA.LEVEL)) == 2 and not len(DA._up(got[:, ::-1], DA.LEVEL))
    assert s.z([[0.0, 0.0]])[0] == 7.0 and np.isnan(s.z([[90.0, 0.0]])[0])


#: a garage of two decks (4 and 8 m), a car (its foot at its zero)
GARAGE = {"garage": model(quad(-20, -20, 20, 20, 0.0), quad(-20, -20, 20, 20, 4.0),
                          quad(-20, -20, 20, 20, 8.0)), "car": model(quad(-2, -1, 2, 1, 0.0))}


@pytest.mark.parametrize("car,verdict", [(104.1, "PASS"), (104.2, "FAIL"), (99.0, "FAIL")])
def test_floors_a_car_on_its_deck(car, verdict):
    s = scene([quad(-90, -90, 90, 90, 100.0)], [row("garage", 0, 0, 100.0), row("car", 5, 5, car)],
              GARAGE, placements=[said("garage", 0, 0, 0.0), said("car", 5, 5, 4.0)])
    r = DA.floors(s)
    assert (r["verdict"], r["measured"]) == (verdict, 1)
    if verdict == "FAIL":
        assert r["sites"][0]["off_m"] == pytest.approx(car - 104.0, abs=0.01)


def test_on_ground_what_he_stood_on_the_ground_has_its_feet_there():
    """A wall 2.3 m up fails at its place; one on the ground, one at the edge of a drop,
    and one he hung 3 m up do not; a file with nothing solid is not read."""
    wall = model(quad(0, 0, 4, 1, 0))
    rows = [row("up", 10, 10, 102.3), row("on", 30, 10, 100.0), row("edge", 60.2, 10, 105.0),
            row("hung", 40, 30, 103.0), row("none", 10, 30, 100.0)]
    s = scene([quad(0, 0, 60, 60, 100.0), quad(60, 0, 90, 60, 105.0)], rows,
              {**dict.fromkeys(("up", "on", "edge", "hung"), wall), "none": np.zeros((0, 3, 3))},
              placements=[said("up", 10, 10, 0.0), said("on", 30, 10, 0.0),
                          said("edge", 60.2, 10, 0.0), said("hung", 40, 30, 3.0),
                          said("none", 10, 30, 0.0)])
    rep = DA.on_ground(s)
    assert rep["verdict"] == "FAIL" and rep["measured"] == 3
    assert [(q["model"], q["off_m"]) for q in rep["sites"]] == [("up", 2.3)]


def test_floors_cars_over_one_another_are_told_apart_and_a_hidden_deck_is_none():
    cars = [said("car", 5, 5, 4.0), said("car", 5, 5, 8.0)]
    s = scene([quad(-90, -90, 90, 90, 100.0)], [row("garage", 0, 0, 100.0), row("car", 5, 5, 108.0),
              row("car", 5, 5, 104.0)], GARAGE, placements=[said("garage", 0, 0, 0.0), *cars])
    assert (DA.floors(s)["verdict"], DA.floors(s)["measured"]) == ("PASS", 2)
    lid = {**GARAGE,
           "garage": np.concatenate([GARAGE["garage"], model(quad(-20, -20, 20, 20, 4.3))])}
    s = scene([quad(-90, -90, 90, 90, 100.0)], [row("garage", 0, 0, 100.0), row("car", 5, 5, 99.0)],
              lid, placements=[said("garage", 0, 0, 0.0), said("car", 5, 5, 4.0)])
    assert DA.floors(s)["verdict"] == DA.NOTHING


@pytest.mark.parametrize("moved, kind, verdict", [
    (0.5, "OBJECT_MSL", "PASS"), (0.7, "OBJECT_MSL", "FAIL"), (0.5, "OBJECT_AGL", "FAIL"),
    (None, "OBJECT_MSL", "FAIL")])
def test_the_rows_stand_as_delivered_moved_as_one(moved, kind, verdict):
    """Three fixed rows and one over the ground; all moved 0.5 m but the last
    alone, one turned into another kind, one lost."""
    rows = [row(n, e, 0, 100.0 + 0.5) for n, e in (("a", 0), ("b", 10), ("c", 20))]
    rows.append(row("lamp", 30, 0, 102.0))
    own = [(r.tile, r.object, "OBJECT_MSL", r.lat, r.lon, 0.0, 100.0) for r in rows[:3]]
    own.append((rows[3].tile, rows[3].object, "OBJECT_AGL", rows[3].lat, rows[3].lon, 0.0, 2.0))
    for r in rows[:3]:
        r.stated = r.base
    rows[3].kind, rows[3].stated = "OBJECT_AGL", 2.0
    rows[2].kind = kind
    rows[2].stated = 100.0 + (moved or 0.0)
    if moved is None:
        del rows[2]
    s = scene([quad(-90, -90, 90, 90, 100.0)], rows, dict.fromkeys(("a", "b", "c", "lamp"),
              model(quad(-1, -1, 1, 1, 0.0))), delivered=own)
    r = DA.as_delivered(s)
    assert r["verdict"] == verdict and r["measured"] == 4 and r["shift_m"] == pytest.approx(0.5)


@pytest.mark.parametrize("b,lamp,verdict", [(103.0, 105.0, "PASS"), (100.5, 105.0, "FAIL"),
                                            (103.0, 102.6, "FAIL")])
def test_each_group_stands_as_delivered_on_its_own_shift(b, lamp, verdict):
    """Group 0 moved 0.5 m, group 1 with a lamp it holds 2 m over the ground
    3 m: a row left behind by its group, or a lamp left at another height, is
    named."""
    rows = [row("a", 0, 0, 100.5), row("b", 10, 0, b), row("b", 12, 0, 103.0),
            row("b", 14, 0, 103.0), row("lamp", 30, 0, lamp)]
    own = [(r.tile, r.object, "OBJECT_MSL", r.lat, r.lon, 0.0, 100.0) for r in rows[:4]]
    own.append((rows[4].tile, rows[4].object, "OBJECT_AGL", rows[4].lat, rows[4].lon, 0.0, 2.0))
    for r in rows:
        r.stated = r.base
    held = {(round(r.lat, 6), round(r.lon, 6)): [(k, z, over)] for r, k, z, over in zip(
        rows, (0, 1, 1, 1, 1), (100.0, 100.0, 100.0, 100.0, 102.0), (None,) * 4 + (2.0,),
        strict=True)}
    s = scene([quad(-90, -90, 90, 90, 100.0)], rows, dict.fromkeys(("a", "b", "lamp"),
              model(quad(-1, -1, 1, 1, 0.0))), delivered=own, held=held)
    r = DA.as_delivered(s)
    assert r["verdict"] == verdict and r["groups"] == 2


#: a deck at 110 (its underside 109) over a road between two floors at 100
DECK = (Shape("floor", 1, 0, box(-10, -40, 10, -15), (100.0,) * 4),
        Shape("floor", 1, 1, box(-10, 15, 10, 40), (100.0,) * 4),
        Shape("deck", 1, 2, box(-20, -15, 20, 15), (110.0,) * 4, (109.0,) * 4))


@pytest.mark.parametrize("mid,verdict", [(100.05, "PASS"), (103.4, "FAIL")])
def test_under_deck_no_hump_between_the_floors(mid, verdict):
    mesh = [quad(-50, -50, 50, -10, 100.0), quad(-50, -10, 50, 0, 100.0, 100.0, mid, mid),
            quad(-50, 0, 50, 10, mid, mid, 100.0, 100.0), quad(-50, 10, 50, 50, 100.0)]
    r = DA.under_deck(scene(mesh, shapes=DECK))
    assert r["verdict"] == verdict and r["measured"] > 0
    if verdict == "FAIL":
        assert r["sites"][0]["hump_m"] == pytest.approx(3.4, abs=0.1)


def test_under_deck_a_cliff_is_a_step_and_no_deck_is_nothing():
    mesh = [quad(-50, -50, 50, 0, 100.0), quad(-50, 0, 50, 0.2, 100.0, 100.0, 98.0, 98.0),
            quad(-50, 0.2, 50, 50, 98.0)]
    assert DA.under_deck(scene(mesh, shapes=DECK))["sites"][0]["step_in_1m"] == pytest.approx(2.0)
    assert DA.under_deck(scene(mesh, shapes=DECK[:2]))["verdict"] == DA.NOTHING


@pytest.mark.parametrize("floor,role,off,air", [
    (102.0, None, 0, 0), (104.0, None, 640, 0), (104.0, "stub", 0, 1)])
def test_deck_floors_his_floor_under_his_bridge(floor, role, off, air):
    """His bridge from the west to the east pad at 110 over his floor at 100, all of it
    2 m up: our bank on the floor is off, his pads at the deck are its landings."""
    def end(x, out):
        ring = [FRAME.leave(*q) for q in ((x, -16), (x, 16), (x + out, 16), (x + out, -16))]
        return {"kind": "end", "structure": 3, "z": 112.0, "ring_ll": [list(q) for q in ring]}
    his = (Shape("floor", 1, 0, box(-20, -16, 20, 16), (100.0,) * 4),
           Shape("pad", 1, 1, box(-40, -16, -20, 16), (110.0,) * 4))
    s = scene([quad(-90, -90, 0, 90, 102.0), quad(0, -90, 90, 90, floor)], shapes=his,
              ends=[end(-20, -2), end(20, 2)], shifts={"3": 2.0},
              roles=[(role, shapely.box(0, -90, 90, 90))] if role else ())
    r = DA.deck_floors(s)
    assert r["verdict"] == ("FAIL" if off else "PASS") and r["read_m2"] == 1280
    assert r["off_m2"] == off and len(r["airside_sites"]) == air
    s.ends = s.ends[:1]
    assert DA.deck_floors(s)["verdict"] == DA.NOTHING


PAD = Shape("pad", 1, 0, box(-60, -60, -40, -40), (100.0,) * 4)
ROAD = {"road": model(quad(-30, -4, 30, 4, 0.0))}


@pytest.mark.parametrize("road,verdict", [(100.0, "PASS"), (99.0, "FAIL")])
def test_roads_clear_of_the_drawn_ground(road, verdict):
    s = scene([quad(-90, -90, 90, 90, 100.0)], [row("road", 0, 0, road)], ROAD, [PAD])
    r = DA.roads_clear(s)
    assert r["verdict"] == verdict and r["read"] == "faces of the objects"
    if verdict == "FAIL":
        assert r["sites"][0]["over_m"] == 1.0
        assert r["sites"][0]["area_m2"] == pytest.approx(480, rel=.1)
        s.roles, s = [("primary_parallel", shapely.box(-90, -90, 90, 90))], s
        assert DA.roads_clear(s)["verdict"] == "PASS" and DA.roads_clear(s)["airside"] == 1


def test_a_road_under_a_roof_is_not_seen_from_above():
    models = {"road": np.concatenate([ROAD["road"], model(quad(-30, -30, 30, 30, 9.0))])}
    s = scene([quad(-90, -90, 90, 90, 100.0)], [row("road", 0, 0, 99.0)], models, [PAD])
    assert DA.roads_clear(s)["verdict"] == "PASS"


def survey_of(mesh, shapes, roles=(), z=100.0):
    return DA.survey(scene(mesh, shapes=shapes, roles=roles,
                           survey=lambda la, lo: np.full(np.shape(la), z)))


def test_survey_a_raised_field_no_law_forces_has_no_reason():
    """A plateau 4 m over the survey ends in a cliff 20 m from the pad."""
    mesh = [quad(-200, -200, -20, 200, 100.0),
            quad(-20, -200, -19, 200, 100.0, 104.0, 104.0, 100.0),
            quad(-19, -200, 200, 200, 104.0)]
    r = survey_of(mesh, [PAD])
    assert r["verdict"] == "FAIL" and r["sites"][0]["off_m"] == pytest.approx(4.0)
    assert set(r["places"]) == {"none"}
    assert survey_of([quad(-200, -200, 200, 200, 100.5)], [PAD])["verdict"] == "PASS"


def test_survey_the_bank_off_the_authors_pad_is_his_ground():
    """The pad is 5 m over the survey; the ground runs down from it at the
    bank's own slope: forced.  Held level all round it is not."""
    from auto_patch_v2.law import Law
    bank = float(Law.for_airport("TEST").tables.emit.design.bank_slope)
    pad, b = Shape("pad", 1, 0, box(-200, -20, 200, 20), (105.0,) * 4), 20.0 + 5.0 / bank
    mesh = [quad(-200, -20, 200, 20, 105.0), quad(-200, 20, 200, b, 105.0, 105.0, 100.0, 100.0),
            quad(-200, -b, 200, -20, 100.0, 100.0, 105.0, 105.0),
            quad(-200, b, 200, 200, 100.0), quad(-200, -200, 200, -b, 100.0)]
    r = survey_of(mesh, [pad])
    assert r["verdict"] == "PASS" and set(r["places"]) == {"author's ground"}, r["sites"][:3]
    held = r["explained"]["author's ground"][0]["held_by"]
    assert held[2] == pytest.approx(105.0)
    assert survey_of([quad(-200, -200, 200, 200, 105.0)], [pad])["verdict"] == "FAIL"


def test_reasons_a_route_ends_at_a_cliff_and_a_road_only_holds_down():
    z, ground = np.array([[10.0, 9.5, 9.0, 5.0]]), np.zeros((1, 4))
    at = np.array([[True, False, False, False]])
    none = np.zeros((1, 4), bool)
    got = DA.reasons(z, ground, np.full((1, 4), 0.1), {"a": (at, z, False), "down": (at, z, True)},
                     none, 5.0)
    left, by = got["a"]
    assert np.allclose(left[0], [0, 0, 0, 5.0]) and by[0].tolist() == [0, 0, 0, -1]
    assert (got["down"][1] == -1).all()         # over the survey: no road limit forces that


def test_a_check_with_nothing_to_read_does_not_fail_the_command(monkeypatch, tmp_path, capsys):
    s = scene([quad(-90, -90, 90, 90, 100.0)])
    monkeypatch.setattr(DA, "load", lambda *a, **k: s)
    cards = {"a": DA._result([], 3, len), "b": DA._result([], 0, len), "c": DA._unmeasured("x"),
             "d": DA._result([{"lat": 10.0, "lon": 20.0, "off_m": 1.0}], 3, len)}
    monkeypatch.setattr(DA, "CHECKS", {k: lambda _s, k=k: cards[k] for k in cards})
    out = tmp_path / "c.json"
    assert DA.main(["TEST", "--only", "a,b", "--json", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["b"]["verdict"] == DA.NOTHING
    assert DA.main(["TEST", "--only", "a,c"]) == 1
    capsys.readouterr()
    assert DA.main(["TEST", "--only", "d", "--site", "here=10.0,20.0"]) == 1
    assert "d FAIL: 1" in capsys.readouterr().out


@pytest.mark.parametrize("held,verdict", [(False, "PASS"), (True, "FAIL")])
def test_survey_a_taxiways_bank_is_the_law_a_strip_held_over_a_drop_is_not(held, verdict):
    """The survey falls 4 m at a taxiway's edge.  The ground runs down at the
    bank's slope: forced.  A strip that carries the level on is cut back."""
    from auto_patch_v2.law import Law
    w = 4.0 / float(Law.for_airport("TEST").tables.emit.design.bank_slope)
    far = [quad(w, -200, 200, 200, 96.0), quad(0, -200, w, 200, 100.0, 96.0, 96.0, 100.0)]
    s = scene([quad(-200, -200, 0, 200, 100.0),
               *([quad(0, -200, 200, 200, 100.0)] if held else far)],
              shapes=[Shape("pad", 1, 0, box(60, -20, 80, 20), (96.0,) * 4)],
              roles=[("primary_parallel", shapely.box(-200, -200, 0, 200)),
                     *([("graded_strip", shapely.box(0, -200, 200, 200))] if held else [])],
              survey=lambda la, lo: np.where(FRAME.enter(la, lo)[0] < 0, 100.0, 96.0))
    r = DA.survey(s)
    assert r["verdict"] == verdict and ("airside grade law" in r["places"]) is not held


def test_survey_ground_cut_for_a_low_road_is_the_road_limit():
    s = scene([quad(-200, -200, 200, -5, 100.0), quad(-200, 5, 200, 200, 100.0),
               quad(-200, -5, 200, 5, 97.0)], [row("road", 0, 0, 97.0)], ROAD, [PAD],
              survey=lambda la, lo: np.full(np.shape(la), 100.0))
    r = DA.survey(s)
    assert r["places"].get("road limit") and not r["explained"].get("airside grade law")

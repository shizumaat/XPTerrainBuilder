"""Twin for ``tools/harness/drawn_observer.py``: the observer scorecard V0
(RULINGS 2026-12-05g; review 2026-12-05 §1, §7.1 V0) and its no-worse
comparison inside ``drawn_gate`` (audit R7.3 (1)).

A synthetic airport on a flat 100 m surface: one footprint unit of two
placements whose bodies disagree on their zero, a pad under one of them,
an airside perimeter station, and a lone placement with no pre-mesh
seat.  Every line is read on it, then compared against a control."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE.parent / "tools" / "harness"))
sys.path.insert(0, str(HERE.parent / "tools"))

import drawn_gate as DG  # noqa: E402
import drawn_observer as OBS  # noqa: E402


def _body(lat, lon, surface_z, y_zero=0.0, ys=(0.0,), feet=4, cls="building"):
    return {"anchor": {"lat": lat, "lon": lon}, "surface_z": surface_z,
            "y_zero": y_zero, "feet": feet, "class": cls, "anchor_reason": "",
            "components": [0], "geom_pts": [[lat, lon + 1e-4 * k, y]
                                            for k, y in enumerate(ys)]}


def _plans(second_zero=100.0):
    placement = {"icao": "XXXX", "splits": [
        {"placement": {"index": 11, "resource": "objects/terminal.obj"},
         "bodies": [_body(45.0, 10.0, 100.0)]},
        {"placement": {"index": 12, "resource": "objects/terminal.obj"},
         "bodies": [_body(45.0, 10.0001, second_zero, ys=(0.0, 6.0))]},
        {"placement": {"index": 13, "resource": "objects/hangar.obj"},
         "bodies": [_body(45.01, 10.0, 100.0)]}]}
    rebake = {"icao": "XXXX", "units": [
        {"id": "unit:0", "members": [{"id": "dsf:obj11", "parts": [[1, 0]]},
                                     {"id": "dsf:obj12", "parts": [[2, 0]]}]}],
        "perimeters": [{"unit": "unit:0#1", "row": "dsf:obj11", "z0": 99.9,
                        "why": "coherent",
                        "stations": {"lat": [45.0], "lon": [10.0], "lo": [100.3],
                                     "airside": [True]}}]}
    return placement, rebake


def _surface(_lat, _lon):
    return 100.0


def _role(_lat, lon):
    return "building" if lon < 10.00015 else "apron"


def _card(second_zero=100.0):
    p, r = _plans(second_zero)
    return OBS.card(p, r, _surface, _role, label="twin")


def test_groups_are_units_then_rows():
    p, r = _plans()
    g = OBS.groups(p, r)
    assert sorted(g) == ["row:13", "unit:0"]
    assert len(g["unit:0"]) == 2


def test_a_body_no_part_names_is_of_the_group_the_writer_names():
    """CYYZ Terminal 3: two buildings of one unit, 5 cm apart as they should be,
    were read as one that came apart."""
    p, r = _plans(second_zero=101.0)
    p["splits"][1]["bodies"][0]["anchor_reason"] = "G4 multi_group g7 at 101.0000 (RULINGS x)"
    assert sorted(OBS.groups(p, r)) == ["g7", "row:13", "unit:0"]


def test_lines_read_the_synthetic_airport():
    c = _card(second_zero=101.0)
    ln = c["lines"]
    # O1: the unit's two bodies stand 1 m apart; the lone row has one body
    assert ln["O1_rigidity"]["failing"] == ["unit:0"]
    assert ln["O1_rigidity"]["values"]["unit:0"]["v"] == 1.0
    # O3: the second body's contact at y 0 stands 1 m over the pad; its
    # cell at y 6 is no contact
    assert ln["O3_contact_on_pad"]["values"]["unit:0"]["v"] == 1.0
    assert c["pad_cells"] == 3 and c["pad_cells_on"] == 2   # + the hangar
    # O6: the same metre (ground bar 0.5 m off pavement)
    assert ln["O6_foot_residual"]["failing"] == ["unit:0"]
    # unenforced: the hangar has no perimeter row
    assert ln["unenforced"]["failing"] == ["row:13"]
    assert ln["unenforced"]["values"]["unit:0"]["why"] == ["coherent"]
    # seat: pre-mesh 99.9 against written 100.0; O2: lo 100.3 at 99.9
    # moved to 100.0 stands 0.4 over the surface
    assert ln["seat_disagreement"]["values"]["unit:0"]["v"] == 0.1
    assert ln["O2_airside_flush"]["values"]["unit:0"]["v"] == 0.4
    assert set(c["not_measured"]) == {"O4_steps_off_wall", "O8_apron_near_pads"}
    # no group records in this plan: the record lines read nothing
    assert all(not ln[k]["values"] for k in ("O1_connector_end", "O5_post_bottoms",
                                              "O7_ground_through_floor", "O9_roof_levels"))


def test_rigid_group_passes_and_landmark():
    c = _card()
    assert c["lines"]["O1_rigidity"]["failing"] == []
    assert c["lines"]["O1_rigidity"]["values"]["unit:0"]["landmark"] == "terminal.obj"
    assert "O1 0/1" in OBS.counts_line(c)


def test_moved_is_worse_than_control_by_the_bar():
    ctl = _card(second_zero=101.0)
    assert OBS.moved(_card(second_zero=101.04), ctl) == []      # within 0.05
    worse = OBS.moved(_card(second_zero=101.5), ctl)
    assert any(m.startswith("scorecard O1_rigidity unit:0") for m in worse)
    assert OBS.moved(_card(second_zero=100.0), ctl) == []        # better
    assert OBS.moved(_card(), None) == []


def test_new_group_joined_by_place():
    ctl = _card(second_zero=101.0)
    arm = _card(second_zero=101.0)
    vals = arm["lines"]["O1_rigidity"]["values"]
    vals["unit:7"] = vals.pop("unit:0")
    arm["lines"]["O1_rigidity"]["failing"] = ["unit:7"]
    assert OBS.moved(arm, ctl) == []                     # same place, same value
    far = copy.deepcopy(arm)
    far["lines"]["O1_rigidity"]["values"]["unit:7"]["lat"] += 1.0
    assert OBS.moved(far, ctl)                           # no control there: new


def test_gate_judges_the_scorecard_against_its_control():
    def rep(card):
        r = {"icao": "XXXX", "tile": "-", "incomplete": [], "scorecard": card,
             "seconds": 0}
        for layer in ("mesh", "patch_to_drawn", "objects"):
            r[layer] = {"verdict": "NOT JUDGED"}
        return r
    ctl = rep(_card(second_zero=101.0))
    assert DG.judge(rep(_card(second_zero=101.0)), base=ctl)["verdict"] == "PASS"
    bad = DG.judge(rep(_card(second_zero=103.0)), base=ctl)
    assert bad["verdict"] == "FAIL" and bad["moved"]
    assert "scorecard O1 1/1" in DG.summary_line(bad)


def _records():
    """The unit's group record (spec beta12 §2.1) and a connector's: a post
    1 m under the surface, a floor 0.8 m under it, an upper level refused
    as a roof with the ground 1 m over the root under it, and a connector
    whose far end lands on the unit."""
    return [
        {"gid": 1, "cls": "building", "pids": [1, 2], "rows": ["dsf:obj11", "dsf:obj12"],
         "levels": [{"kind": "root", "y": 0.0, "at": [45.0, 10.0]},
                    {"kind": "upper", "y": 6.0, "at": [45.0, 10.0001], "accepted": False},
                    {"kind": "upper", "y": 9.0, "at": [45.0, 10.0001], "accepted": True}],
         "posts": [[45.0, 10.0, -1.0], [45.0, 10.0, 0.1]],
         "floors": [[45.0, 10.0, -0.8], [45.0, 10.0, 0.0]], "ends": None},
        {"gid": 3, "cls": "long_connector", "pids": [3], "rows": ["dsf:obj13"],
         "levels": [], "posts": [], "floors": [],
         "ends": {"a": {"gid": 1, "at": [45.01, 10.0], "y": 0.0},
                  "b": {"gid": -1, "at": [45.02, 10.0], "y": 0.0}}}]


def test_record_lines_read_the_group_records():
    p, r = _plans()
    r["units"].append({"id": "unit:1", "members": [{"id": "dsf:obj13", "parts": [[3, 0]]}]})
    r["groups"] = _records()
    s = {"v": 101.0}
    c = OBS.card(p, r, lambda la, lo: s["v"], _role, label="twin")
    ln = c["lines"]
    # the written zero of g1 is 100 (its two bodies), the surface 101
    assert ln["O5_post_bottoms"]["values"]["g1"]["v"] == -2.0
    assert ln["O7_ground_through_floor"]["values"]["g1"]["v"] == -1.8
    assert ln["O9_roof_levels"]["values"]["g1"]["v"] == 1.0
    assert ln["O9_roof_levels"]["values"]["g1"]["_o9"] == {"accepted": 1, "unwitnessed": 1}
    # the connector (zero 100) against g1 (zero 100): no gap at its end
    assert ln["O1_connector_end"]["values"]["g3"]["v"] == 0.0
    assert set(ln["O5_post_bottoms"]["failing"]) == {"g1"}
    # data only against a control card that carries no such line
    ctl = OBS.card(*_plans(), _surface, _role)
    for k in ("O5_post_bottoms", "O7_ground_through_floor", "O9_roof_levels"):
        ctl["lines"].pop(k)
    assert not [m for m in OBS.moved(c, ctl) if "O5_" in m or "O7_" in m or "O9_" in m]


def test_a_group_new_only_by_its_key_is_counted_apart():
    """Riders review §6 B3: the control card keyed ``unit:N`` (before the
    group records), the new one ``g<gid>``: a failing group with nothing of
    the control's at its place is a new key, not MOVED; a ``g`` key new to
    a control that has ``g`` keys stays MOVED."""
    ctl = _card(second_zero=101.0)
    arm = copy.deepcopy(ctl)
    vals = arm["lines"]["O1_rigidity"]["values"]
    vals["g7"] = vals.pop("unit:0")
    vals["g7"]["lat"] += 1.0
    arm["lines"]["O1_rigidity"]["failing"] = ["g7"]
    assert OBS.moved(arm, ctl) == [] and len(OBS.rekeyed(arm, ctl)) == 1
    gctl = copy.deepcopy(ctl)
    gv = gctl["lines"]["O1_rigidity"]["values"]
    gv["g3"] = gv.pop("unit:0")
    assert len(OBS.moved(arm, gctl)) == 1 and OBS.rekeyed(arm, gctl) == []


def test_a_rail_piece_is_no_foot():
    # master ruling 2026-12-18 (d): a body the object stage warped onto
    # its guideway line, or stood at its authored zero as a line node, is a
    # deliberate rail move -- its deck-only cells are never read as feet
    p, r = _plans()
    deck = _body(45.01, 10.0, 120.0, ys=(8.0, 9.0))         # 28 m over the ground
    p["splits"][2]["bodies"].append(deck)
    assert OBS.card(p, r, _surface, _role)["lines"]["O6_foot_residual"]["failing"] == ["row:13"]
    deck["warp"] = {"d": [0.5, 1.5], "feet": 0}
    assert not OBS.card(p, r, _surface, _role)["lines"]["O6_foot_residual"]["failing"]
    del deck["warp"]
    deck["anchor_reason"] = "line node at its authored zero (guideway rule I) 120.00"
    assert not OBS.card(p, r, _surface, _role)["lines"]["O6_foot_residual"]["failing"]


def test_an_msl_row_stands_its_authored_zero_at_msl_less_its_offset():
    # a cut piece seated by its own zero plane is written less the offset
    # (0, y_zero, 0) on an OBJECT_MSL row at msl_z: its authored y = 0
    # stands at msl_z - y_zero, as a surface row's does (OMDB t1_10 pieces
    # read 2.2 m high before)
    body = _body(45.0, 10.0, 105.0, y_zero=2.0)
    body["msl_z"] = 105.0
    assert OBS.zero_of(body) == 103.0
    assert OBS.zero_of({**body, "msl_z": None}) == 103.0


def test_a_deck_only_piece_has_no_feet():
    # ruling (d): a rail span's deck cut away from its piers is never read
    # as a foot standing over the ground (KPHX row 6121 read +23 m)
    p, r = _plans()
    deck = _body(45.01, 10.0, 100.0, ys=(20.0, 21.0), cls="deck")
    p["splits"][2]["bodies"] = [deck]
    assert not OBS.card(p, r, _surface, _role)["lines"]["O6_foot_residual"]["failing"]
    deck["class"] = "building"                  # a cut piece of a building still reads
    assert OBS.card(p, r, _surface, _role)["lines"]["O6_foot_residual"]["failing"] == ["row:13"]

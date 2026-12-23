"""Twin for ``tools/harness/group_integrity.py``: the group-integrity
products gate (review ``group-integrity-architecture-review-20261218`` §4.4,
§6).  A synthetic two-tile airport: one anchor family torn across two
seated groups, one row written off its group zero, one row left whole to
the per-body chain, a row a storey off its authored landing, a re-baked
row, and a log ``none`` step.  Each hard line fails on it, then passes on
the repaired products."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE.parent / "tools" / "harness"))

import group_integrity as GI  # noqa: E402


def _unit(uid, rows, z, bak=False):
    return {"id": uid, "anchor_z": z, "agl_m": 0.0,
            "members": [{"id": r, "parts": [[i, 0]],
                         "authored_path": "x.obj.anchor_bak" if bak else "x.obj"}
                        for i, r in rows]}


def _group(gid, z0, members, cls="building"):
    return {"gid": gid, "cls": cls, "seat": {"z0": z0},
            "pids": [p for _r, _o, ps in members for p in ps],
            "members": [{"row": r, "offset_m": o, "pids": ps} for r, o, ps in members]}


def _products(tmp: Path, torn=True, off=True, chain=True, far=True, bak=True):
    rebake = {
        "version": 16, "origin_tile": [33, -113],
        "units": [_unit("unit:0", [(0, "dsf:obj1"), (1, "dsf:obj2")], 100.0),
                  _unit("unit:1", [(2, "dsf:obj3@+33-112")], 100.0, bak=bak),
                  _unit("unit:2", [(3, "dsf:obj4")], 100.0)],
        "footprint_groups": [[0, 1], [1, 2 if torn else 1], [2, 1], [3, 1]],
        "groups": [_group(1, 100.0, [("dsf:obj1", 0.0, [0]),
                                     ("dsf:obj3@+33-112", 0.0, [2]),
                                     ("dsf:obj4", 4.0 if far else 0.0, [3])]),
                   _group(2, 101.0 if torn else 100.0, [("dsf:obj2", 0.0, [1])])],
    }
    if not torn:
        rebake["groups"][0]["members"].append(rebake["groups"][1]["members"].pop())
        rebake["groups"].pop()
    t113 = {"msl_seats": [{"index": 1, "why": "group", "elevation": 100.3 if off else 100.0}],
            "splits": []}
    t112 = {"msl_seats": [], "splits": [{"placement": {"index": 3}, "bodies": [
        {"body_id": "b0", "anchor_reason": "welded to the pieces it touches"
         if chain else "G4 multi_group g1 at 100.0 (RULINGS 12-07e)",
         "surface_z": 100.0, "y_zero": 0.0}]}]}
    for tile, plan in (("+33-113", t113), ("+33-112", t112)):
        d = tmp / tile
        d.mkdir(parents=True, exist_ok=True)
        (d / "o4_v2_rebake_XTST.json").write_text(
            json.dumps(rebake), encoding="utf-8", newline="\n")
        (d / "o4_v2_placement_XTST.json").write_text(
            json.dumps(plan), encoding="utf-8", newline="\n")
        (d / "auto_patch_verify_debug.log").write_text(
            "  [XTST] [groups] g1 root pid 0: steps unit 2 none +0.00; unit 1 contents +0.00\n",
            encoding="utf-8", newline="\n")
    return [str(tmp / "+33-112"), str(tmp / "+33-113")]


def test_red_products_fail_every_hard_line(tmp_path):
    c = GI.card(GI.load("XTST", _products(tmp_path)), storey=3.0)
    L = c["lines"]
    assert L["G0"]["measured"] == "proxy" and L["G0"]["n"] == 1
    assert L["G1"]["n"] == 1 and L["G1"]["over_0.5"] == 1           # unit:0 at 0 and +1
    assert L["G2"]["n"] == 1 and L["G2"]["worst"][0]["row"] == "dsf:obj1"
    assert L["G3"]["n"] == 1 and L["G3"]["rows"] == ["dsf:obj3@+33-112"]
    assert L["G5"]["n"] == 1 and L["G5"]["worst"][0]["row"] == "dsf:obj4"
    assert L["G6"]["n"] == 1 and L["G6"]["listed"] == ["g1 unit 2"]
    assert L["G4"]["measured"] is False and L["G7"]["measured"] is False
    # group 1 is written on both tiles, one of its rows by the chain
    assert L["G8"]["n"] == 1 and L["G8"]["worst"][0]["gid"] == 1
    assert c["verdict"] == "FAIL" and set(c["fail"]) == {"G0", "G1", "G2", "G3", "G5", "G8"}


def test_repaired_products_pass(tmp_path):
    c = GI.card(GI.load("XTST", _products(tmp_path, torn=False, off=False, chain=False,
                                          far=False, bak=False)), storey=3.0)
    assert c["verdict"] == "PASS", c["fail"]
    assert c["lines"]["G2"]["written"] == 2                          # the row and the G4 body


def test_witnessed_storey_and_plan_counters(tmp_path):
    dirs = _products(tmp_path, torn=False, off=False, chain=False, bak=False)
    for d in dirs:
        p = Path(d) / "o4_v2_rebake_XTST.json"
        plan = json.loads(p.read_text(encoding="utf-8"))
        # a ground-picked step is witnessed (provenance ``/ground``)
        plan["groups"][0]["members"][2].update(provenance="contact/ground", excess_m=4.0)
        plan["counts"] = {"undrawn_rows": 0, "unlabelled_parts": 2}
        p.write_text(json.dumps(plan), encoding="utf-8", newline="\n")
    c = GI.card(GI.load("XTST", dirs), storey=3.0)
    assert c["lines"]["G5"]["n"] == 0
    assert c["lines"]["G0"]["measured"] is True and c["lines"]["G0"]["n"] == 2
    assert c["fail"] == ["G0"]
    assert GI.card_lines(c)[-1].startswith("  verdict FAIL")


def test_the_group_seat_is_a_witness():
    """RULINGS 2026-12-18b, master's application (i): a decided row moving
    with its group's seat holds; an undecided row fails only where its
    group's seat moved it over a storey; an unwitnessed step over a storey
    off the pack's relation fails; a ground-picked one holds."""
    rows = [(1, "r1", "unit:1", 4.0, 0.0, {"provenance": "contact", "excess_m": 0.5}),
            (1, "r2", "unit:2", 4.0, 0.0, {"provenance": "authored", "excess_m": 0.0}),
            (2, "r3", "unit:3", 4.0, 0.0, {"provenance": "authored/bound", "excess_m": 2.0}),
            (2, "r4", "unit:4", 4.0, 0.0, {"provenance": "contact/margin", "excess_m": 3.5}),
            (2, "r5", "unit:5", 4.0, 0.0, {"provenance": "contact/ground", "excess_m": 3.5}),
            (2, "r6", "unit:6", 4.0, 0.0, {"provenance": "root", "excess_m": 0.0})]
    g5 = GI._gi.g5(rows, 3.0)
    assert g5["by_why"] == {"undecided": 1, "unwitnessed": 1}
    assert sorted(w["row"] for w in g5["worst"]) == ["r2", "r4"]


def test_g8_reads_each_groups_own_offset(tmp_path):
    """Master 2026-12-18 (G8 at RIGID_M): a spanning group written exactly on
    both tiles holds G8 even where one of its rows is shared with another
    group G4 wrote within I3's bar (KPHX g5761: dsf:obj6080 at its own
    height, 0.46 m off g22543's) -- that row is G2's, not the span's."""
    dirs = _products(tmp_path, torn=False, off=False, chain=False, far=False, bak=False)
    for d in dirs:
        p = Path(d) / "o4_v2_rebake_XTST.json"
        plan = json.loads(p.read_text(encoding="utf-8"))
        plan["units"][0]["members"][0]["parts"].append([9, 0])
        plan["footprint_groups"].append([9, 7])
        plan["groups"].append(_group(7, 100.46, [("dsf:obj1", 0.0, [9])]))
        p.write_text(json.dumps(plan), encoding="utf-8", newline="\n")
    L = GI.card(GI.load("XTST", dirs), storey=3.0)["lines"]
    assert L["G8"]["n"] == 0 and L["G8"]["spanning"] == 1
    assert L["G2"]["n"] == 1 and L["G2"]["worst"][0]["dz_m"] == 0.46


def _authored(tmp: Path, joined=True, one=True, cap=0.08, written=None, bend=0.0):
    """Two sections of a track that touch, the first fixed, the second over the
    ground at his height or left on ours, and a ramp of 5 %."""
    dsf = "Earth nav data/+30-120/+33-113.dsf"
    rebake = {"version": 16, "authored_ground": {"file": "f", "shift": "s", "dsfs": {dsf: {
        "sha256": "x", "rows": 3, "msl_rows": 2,
        "runs": [[0, 0, -0.4], [1, 1, -0.4 if one else 0.2]],
        "joined": [[2, 109.6]] if joined else []}}}}
    side = {"file": "f", "shifts": {"0": -0.4}, "height_unknown": [],
            "model_fields": ["name", "lat", "lon", "structure", "how", "size_m", "z", "foot",
                             "over_his", "ours", "ours_at_zero", "agl", "dsf", "rows"],
            "link_fields": ["a", "b", "kind", "lat", "lon", "size", "bend_a", "bend_b"],
            "models": [["fixed.obj", 33.0, -112.0, 0, "fixed", 60.0, 110.0, 0.0, None, 109.5, 104.0,
                        None, dsf, [0, 1]],
                       ["over.obj", 33.0, -112.1, 0, "fit", 60.0, 110.0, -9.0, 1.0, 100.1, 101.2,
                        6.0, dsf, [2]]],
            "links": [[0, 1, "touch", 33.0, -112.05, 9.0, 0.0, bend]],
            "ramps": [{"kind": "ramp", "low": 1, "high": 2, "length": 50.0, "grade": 0.05,
                       "cap": cap, "moved": 0.0, "ll": [33.0, -112.0]},
                      {"kind": "wall", "low": 1, "high": 2, "length": 9.0, "moved": 0.0,
                       "ll": [33.0, -112.0]}]}
    (tmp / "o4_v2_rebake_XTST.json").write_text(json.dumps(rebake), encoding="utf-8", newline="\n")
    (tmp / "XTST_auto.patch.osm.axes.json").write_text(
        json.dumps({"authored_ground": side}), encoding="utf-8", newline="\n")
    if written is not None:
        (tmp / "o4_v2_placement_XTST.json").write_text(json.dumps({"dsf_path": dsf, "msl_seats": [
            {"index": 2, "elevation": written, "why": "authored ground"}]}),
            encoding="utf-8", newline="\n")
    return GI.card(GI.load("XTST", [str(tmp)]), storey=3.0)


def test_g10_every_link_of_the_author_s_stays_as_he_set_it(tmp_path):
    c = _authored(tmp_path)
    g10 = c["lines"]["G10"]
    assert (g10["n"], g10["links"]) == (0, 1) and "G10" not in c["fail"]
    g11 = c["lines"]["G11"]
    # one read, sunk (100.6 - 100.1 - 1.0); the section stands where he shaped no ground
    assert (g11["feet"], g11["not_read"], g11["floating"], g11["sunk"]) == (1, 1, 0, 1)


def test_g11_a_foot_is_read_on_the_ground_the_patch_draws(tmp_path):
    """A retaining wall's foot: the solved map slopes from the rim to the floor
    over it (100.6), the patch draws his level to the wall (99.0)."""
    _authored(tmp_path)
    side = tmp_path / "XTST_auto.patch.osm.axes.json"
    doc = json.loads(side.read_text(encoding="utf-8"))
    ag = doc["authored_ground"]
    ag["model_fields"].append("foot_ll")
    for m, ll in zip(ag["models"], ([33.0, -112.0], [33.0, -112.1]), strict=True):
        m.append(ll)
    side.write_text(json.dumps(doc), encoding="utf-8", newline="\n")
    node = "".join(f'<node id="-{i}" lat="{lat}" lon="{lon}"><tag k="alt_abs" v="99.0"/></node>'
                   for i, (lat, lon) in enumerate(((32.999, -112.101), (32.999, -112.099),
                                                   (33.001, -112.099), (33.001, -112.101)), 1))
    (tmp_path / "XTST_auto.patch.osm").write_text(
        f'<osm>{node}<way id="-9">' + "".join(f'<nd ref="-{i}"/>' for i in (1, 2, 3, 4, 1))
        + '<tag k="shapeID" v="s"/></way></osm>', encoding="utf-8", newline="\n")
    got = GI.load("XTST", [str(tmp_path)]).authored["models"]
    assert [m[9] for m in got] == [109.5, 99.0]                    # (the first: on no face)


@pytest.mark.parametrize("bad,gap", [({"joined": False}, 2.4), ({"one": False}, 0.6),
                                     ({"cap": 0.04}, None), ({"written": 109.7}, -0.1),
                                     ({"bend": 0.3}, -0.3)])
def test_g10_an_open_link_a_torn_model_and_a_steep_ramp_fail(tmp_path, bad, gap):
    """The section left on our ground (101.2 + 6 = 107.2 m), one model's rows
    on two shifts, a ramp over its cap, a row written off the plan, a link bent
    away from what it meets."""
    c = _authored(tmp_path, **bad)
    g = c["lines"]["G10"]
    assert g["n"] == 1 and "G10" in c["fail"] and c["verdict"] == "FAIL"
    assert gap is None or g["worst"][0]["gap_m"] == pytest.approx(gap, abs=1e-6)


def test_g11_a_kerb_that_follows_the_ground_is_read_along_its_length(tmp_path):
    _authored(tmp_path)
    side = tmp_path / "XTST_auto.patch.osm.axes.json"
    doc = json.loads(side.read_text(encoding="utf-8"))
    doc["authored_ground"]["lying"] = [{"n": 0, "models": [1], "moves_mm": [], "cells": [
        [33.0, -112.1, 0.0], [33.01, -112.1, 0.7], [33.02, -112.1, -0.4]]}]
    side.write_text(json.dumps(doc), encoding="utf-8", newline="\n")
    g11 = GI.card(GI.load("XTST", [str(tmp_path)]), storey=3.0)["lines"]["G11"]
    assert g11["listed"] == [(0.7, "over.obj", "33.01,-112.1")] and g11["along"] == 1


def test_g10_a_pack_with_no_ground_of_its_own_is_not_measured(tmp_path):
    c = GI.card(GI.load("XTST", _products(tmp_path)), storey=3.0)
    assert c["lines"]["G10"]["measured"] is False

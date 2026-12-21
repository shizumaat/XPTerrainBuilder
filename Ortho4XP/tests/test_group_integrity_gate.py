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


def _authored(tmp_path, monkeypatch, zeros, have=True):
    """A pack with authored ground: a garage and its car on two tiles."""
    import drawn_site as DS
    from auto_patch_v2.airport import authored_ground as AG
    from types import SimpleNamespace as NS
    dirs = _products(tmp_path, torn=False, off=False, chain=False, far=False, bak=False)
    for d in dirs:
        p = Path(d) / "o4_v2_rebake_XTST.json"
        plan = json.loads(p.read_text(encoding="utf-8"))
        plan["authored_ground"] = {"dsfs": {"a.dsf": {"msl_rows": 7}}}
        p.write_text(json.dumps(plan), encoding="utf-8", newline="\n")
    rows, named = [], {}
    for tile, obj, up, z in (("+33-113", "g.obj", 0.0, zeros[0]),
                             ("+33-112", "c.obj", 5.0, zeros[1])):
        named[tile] = {(obj, "OBJECT", -112.0, 33.5, None, 0.0): (1, "s1", up)}
        rows.append((0, NS(def_path=obj, lon=-112.0, lat=33.5, heading_deg=0.0, elevation=z,
                           kind="OBJECT" if z is None else "OBJECT_MSL"), None, tile))
    st = AG.Structures("", {}, {}, {}, named, ())
    monkeypatch.setattr(AG, "read_structures", lambda *a: st if have else None)
    monkeypatch.setattr(DS, "dsftool", lambda: "")
    monkeypatch.setattr(DS, "pack_rows", lambda *a: rows)
    return GI.card(GI.load("XTST", dirs), storey=3.0)


def test_an_authored_pack_no_longer_passes_empty(tmp_path, monkeypatch):
    """G10: no structures file fails with its fixed rows as unproven; one base
    passes; a car 0.2 m, or a storey, off it fails; so does a row the build
    left on the terrain."""
    c = _authored(tmp_path, monkeypatch, (100.0, 105.0), have=False)
    assert c["fail"] == ["G10"] and c["lines"]["G10"]["n"] == 7
    assert _authored(tmp_path, monkeypatch, (100.0, 105.0))["verdict"] == "PASS"
    c = _authored(tmp_path, monkeypatch, (100.0, 105.2))
    assert c["fail"] == ["G10"] and c["lines"]["G10"]["worst"][0]["off_m"] == 0.2
    lines = _authored(tmp_path, monkeypatch, (100.0, 109.0))["lines"]
    assert lines["G10"]["rows_over_a_storey"] == 1
    assert _authored(tmp_path, monkeypatch, (100.0, None))["lines"]["G10"]["rows_not_fixed"] == 1

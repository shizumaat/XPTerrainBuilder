"""Twin of ``airport/object_defs`` (RULINGS 2026-12-07b; spec beta12 §5.3-§5.4,
round R3-S0): the counter reads a plan and changes nothing."""
from __future__ import annotations

import types

from auto_patch_v2.airport import object_defs as OD
from auto_patch_v2.airport.dsf import DsfPlacement
from auto_patch_v2.model.placement import (
    Anchor,
    Body,
    PlacementPlan,
    PlacementRef,
    Provenance,
    Split,
)


def _body(i, comps, res, cls="building", why="whole"):
    return Body(f"b{i}", cls, tuple(comps), Anchor(0.0, 0.0, 0.0), why,
                f"{res}__b{i}.obj", surface_z=100.0)


def _split(idx, res, bodies):
    return Split(PlacementRef(idx, res, 0.0, 0.0, 0.0), tuple(bodies))


def _fixture():
    pl = [DsfPlacement("a.obj", 0.0, 0.0, 0.0, None),       # 0: one group, cut in 2
          DsfPlacement("b.obj", 1.0, 0.0, 0.0, None),       # 1: two groups
          DsfPlacement("b.obj", 2.0, 0.0, 0.0, None),       # 2: same partition again
          DsfPlacement("c.obj", 3.0, 0.0, 0.0, None),       # 3: not split
          DsfPlacement("a.obj", 0.0, 0.0, 0.0, None),       # 4: duplicate of 0
          DsfPlacement("d.obj", 4.0, 0.0, 0.0, None)]       # 5: a line, segmented
    dump = types.SimpleNamespace(object_defs=("a.obj", "b.obj", "c.obj", "d.obj"),
                                 placements=tuple(pl))
    splits = (_split(0, "a.obj", [_body(0, [0], "a"), _body(1, [1], "a")]),
              _split(1, "b.obj", [_body(2, [0], "b1"), _body(3, [1], "b1")]),
              _split(2, "b.obj", [_body(4, [0], "b2"), _body(5, [1], "b2")]),
              _split(5, "d.obj", [_body(6, [0], "d", "line_segment")]))
    plan = PlacementPlan("TEST", "pack", "", "x.dsf", "x.dsf.anchor_bak",
                         Provenance("", "", "", {}), splits=splits)
    rebake = {"units": [{"members": [
        {"id": "dsf:obj0", "parts": [[10, 0], [11, 1]]},
        {"id": "dsf:obj1", "parts": [[20, 0], [21, 1]]},
        {"id": "dsf:obj2", "parts": [[30, 0], [31, 1]]}]}],
        "footprint_groups": [[10, 1], [11, 1], [20, 2], [21, 3], [30, 2], [31, 3]]}
    return plan, dump, rebake


def test_counts_and_reasons():
    plan, dump, rebake = _fixture()
    od = OD.count(plan, dump, rebake)
    assert od["authored"] == 4 and od["written"] == 4 + 7
    # every authored def but a.obj (both rows split) and d.obj is still drawn
    assert od["reused"] == 2
    # 6 rows - 1 duplicate of a split row + (2-1)+(2-1)+(2-1)+(1-1)
    assert od["authored_rows"] == 6 and od["rows"] == 8
    assert od["cut"] == {"bend": 1, "multi_group": 2, "unmapped": 4}
    assert od["unmapped_by"] == {"not_reused": 2, "one_group": 2}
    assert od["non_rigid"] == {"line": 1}
    assert sum(od["cut"].values()) == od["written"] - od["authored"]
    top = od["cuts"][0]
    assert top["bodies"] == 2 and top["placements"] == 1


def test_rebake_model_and_dict_agree():
    from auto_patch_v2.model.rebake import Member, Part, Unit
    _plan, _dump, rebake = _fixture()
    units = tuple(Unit(f"u{k}", (0.0, 0.0), 0.0, tuple(
        Member(m["id"], "r", "", "", 0.0,
               tuple(Part(p, c, 0.0, 0.0, 0.0, 1.0, (0.0, 0.0, 0.0, 0.0)) for p, c in m["parts"]))
        for m in u["members"])) for k, u in enumerate(rebake["units"]))
    model = types.SimpleNamespace(units=units,
                                  footprint_groups=tuple(map(tuple, rebake["footprint_groups"])))
    assert OD.group_index(model)[:2] == OD.group_index(rebake)[:2]


def test_plan_json_gains_only_the_field():
    plan, dump, rebake = _fixture()
    import dataclasses
    before = plan.to_dict()
    counted = dataclasses.replace(plan, object_defs=OD.count(plan, dump, rebake))
    after = counted.to_dict()
    assert set(after) - set(before) == {"object_defs"}
    assert {k: v for k, v in after.items() if k != "object_defs"} == before
    assert PlacementPlan.from_dict(after).object_defs == after["object_defs"]
    assert "written 11 (x2.75)" in OD.summary_line(after["object_defs"])


def test_scorecard_lines(tmp_path):
    import json
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "harness"))
    import drawn_observer as OBS
    assert "NOT MEASURED" in OBS.object_defs_lines(None)[0]
    plan, dump, rebake = _fixture()
    od = OD.count(plan, dump, rebake)
    (tmp_path / "o4_v2_placement_TEST.json").write_text(
        json.dumps({"object_defs": od}), encoding="utf-8", newline="\n")
    got = OBS.object_defs_of(str(tmp_path), "TEST")
    lines = OBS.object_defs_lines(got)
    assert "authored 4, written 11" in lines[0] and "unmapped:" in lines[1]


def test_terrain_differs_lists_its_spread():
    import dataclasses
    soft = " [own seat: soft (RULINGS 2026-12-04a (6))]"
    a = _body(0, [0], "t", why="tree" + soft)
    b = dataclasses.replace(_body(1, [1], "t", why="tree" + soft), surface_z=100.75)
    plan = PlacementPlan("TEST", "pack", "", "x.dsf", "x.dsf.anchor_bak",
                         Provenance("", "", "", {}), splits=(_split(0, "t.obj", [a, b]),))
    dump = types.SimpleNamespace(object_defs=("t.obj",),
                                 placements=(DsfPlacement("t.obj", 0.0, 0.0, 0.0, None),))
    od = OD.count(plan, dump, None)
    assert od["cut"] == {"terrain_differs": 2} and od["non_rigid"] == {"soft": 2}
    assert od["cuts"][0]["spread_m"] == 0.75 and "zeros" not in od["cuts"][0]

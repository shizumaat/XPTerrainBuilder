"""Twins for G4, THE GROUP WRITER (spec beta12-seating-core-20261207 §5;
RULINGS 2026-12-07b/e; owner 2026-12-07T20:08Z "if they already have their
one anchor, then we just realign the anchor with the building and set the
MSL level"): a row inside one seated group keeps its file and is written
OBJECT_MSL at ``z0 + true row offset``; a row spanning groups is cut once
per partition; a soft-only row is kept whole.  Headless: synthetic plans,
one hand-built OBJ8."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from auto_patch_v2.airport import group_write as G  # noqa: E402
from auto_patch_v2.airport import object_defs as OD  # noqa: E402
from auto_patch_v2.model import group_record as M  # noqa: E402
from auto_patch_v2.model.placement import PlacementPlan, Provenance  # noqa: E402
from auto_patch_v2.model.rebake import Member, Part, RebakePlan, Unit  # noqa: E402
from test_v2objsplit import _box, _write_obj  # noqa: E402

_LL = (43.5, 16.3)


def _part(pid, comp=0, *, area=10.0, line=False, feet=(), dlat=0.0):
    la, lo = _LL[0] + dlat, _LL[1]
    return Part(pid, comp, la, lo, 0.0, area, (la, lo, la + 1e-4, lo + 1e-4),
                feet=feet, line=line)


def _member(row, parts, *, zero_y=0.0, path="/nonexistent/a.obj", res="a.obj"):
    return Member(f"dsf:obj{row}", res, path, path, 0.0, tuple(parts), zero_y=zero_y)


def _rec(gid, pids, cls="building", z0=100.0):
    return M.GroupRecord(gid, cls, tuple(pids), (), seat=None if z0 is None else {"z0": z0})


def _plan(units, recs):
    return RebakePlan(icao="ZZZZ", pack_name="p", pack_root="/p", units=tuple(units),
                      skipped=(), counts={}, groups=tuple(r.to_dict() for r in recs))


def _dump(n, res="a.obj"):
    return SimpleNamespace(placements=[SimpleNamespace(def_path=res, lon=_LL[1], lat=_LL[0],
                                                       heading_deg=0.0) for _ in range(n)])


def _flat(z):
    return lambda la, lo: z


def test_unit_anchor_z_round_trips():
    u = Unit("unit:0", _LL, 8.5, (), anchor_z=302.197)
    plan = _plan([u], [])
    back = RebakePlan.from_json(plan.to_json())
    assert back.units[0].anchor_z == 302.197
    bare = _plan([Unit("unit:0", _LL, 8.5, ())], [])
    assert "anchor_z" not in json.dumps(json.loads(bare.to_json())["units"][0])
    assert RebakePlan.from_json(bare.to_json()).units[0].anchor_z is None


def test_true_row_offset_is_not_the_authored_lift():
    """R2 review R3 flag: the terminal's units stand their map zeros at
    ``anchor_z + agl``; the reference unit holds the most part area."""
    ref = Unit("unit:0", _LL, 8.5, (_member(0, [_part(1, area=90.0)]),), anchor_z=302.2)
    low = Unit("unit:1", _LL, 0.0, (_member(1, [_part(2)], zero_y=0.25),), anchor_z=304.2)
    off = G.row_offsets(_plan([ref, low], []), [_rec(7, (1, 2))])
    assert off[("dsf:obj0", 7)] == 0.0
    assert off[("dsf:obj1", 7)] == round(304.2 - 310.7 - 0.25, 4)
    # a plan written before Unit.anchor_z: the authored lift alone
    old = G.row_offsets(_plan([Unit("unit:0", _LL, 8.5, ref.members),
                               Unit("unit:1", _LL, 0.0, low.members)], []), [_rec(7, (1, 2))])
    assert old[("dsf:obj1", 7)] == -8.75


def test_one_group_row_keeps_its_file_and_takes_its_msl():
    ref = Unit("unit:0", _LL, 8.5, (_member(0, [_part(1, area=90.0), _part(2, 1)]),),
               anchor_z=302.2)
    low = Unit("unit:1", _LL, 0.0, (_member(1, [_part(3)], zero_y=0.5),), anchor_z=304.2)
    plan = _plan([ref, low], [_rec(7, (1, 2, 3), z0=310.69)])
    gw = G.write_groups(plan, _dump(2), _flat(300.0), tol_m=0.25, reach_m=50.0)
    assert not gw.splits and not gw.files and gw.taken == {0, 1}
    seats = {s.index: s for s in gw.msl}
    assert seats[0].elevation == 310.69 and seats[0].why == G.MSL_WHY
    assert seats[0].resource == "a.obj"                  # the authored file, unchanged
    assert seats[1].elevation == round(310.69 + 304.2 - 310.7 - 0.5, 4)
    assert gw.counts["g4_rows_msl"] == 2 and gw.counts["g4_rigid"] == 2
    assert G.rest_of(plan, gw).units == ()


def test_soft_only_row_is_one_row_seat_never_cut():
    """LDSP's approach-light row: one anchor, kept whole as authored."""
    parts = [_part(i, i) for i in range(1, 6)]
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, parts),))],
                 [_rec(9, (1, 2, 3, 4, 5), cls="soft", z0=None)])
    gw = G.write_groups(plan, _dump(1), _flat(20.0), tol_m=0.25, reach_m=50.0)
    assert not gw.splits and not gw.msl and not gw.taken
    assert [(k.index, k.reason) for k in gw.kept] == [(0, "g4_row_seat")]
    assert gw.counts["g4_authored"] == 1 and G.rest_of(plan, gw).units == ()


def test_unseated_line_and_connector_rows_stay_on_the_chain():
    plan = _plan([Unit("unit:0", _LL, 0.0, (
        _member(0, [_part(1)]), _member(1, [_part(2, line=True)]), _member(2, [_part(3)])))],
        [_rec(1, (1,), z0=None), _rec(3, (3,), cls="long_connector", z0=None)])
    gw = G.write_groups(plan, _dump(3), _flat(20.0), tol_m=0.25, reach_m=50.0)
    assert not gw.taken_ids and not gw.msl and not gw.splits
    assert gw.counts["g4_chain_unseated"] == gw.counts["g4_chain_excepted"] == 1
    assert gw.counts["g4_chain_line_or_isolated"] == 1
    assert G.rest_of(plan, gw) is plan


def test_groups_within_tolerance_share_a_body():
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, [_part(1), _part(2, 1)]),))],
                 [_rec(1, (1,), z0=50.0), _rec(2, (2,), z0=50.004)])
    gw = G.write_groups(plan, _dump(1), _flat(0.0), tol_m=0.25, reach_m=50.0)
    assert [s.elevation for s in gw.msl] == [50.0] and not gw.splits


def test_hanging_piece_rides_its_host_ground_piece_leaves():
    """R2 review §4: a piece its host holds a storey or more above its own
    ground is in the air and rides; one standing on lower ground leaves."""
    hang = _part(2, 1, feet=((43.5, 16.3, 0.0),))
    plan = _plan([Unit("unit:0", _LL, 0.0, (_member(0, [_part(1, area=90.0), hang]),))],
                 [_rec(1, (1,), z0=50.0)])
    gw = G.write_groups(plan, _dump(1), _flat(40.0), tol_m=0.25, reach_m=50.0,
                        storey_m=3.0, write=False)
    assert [s.elevation for s in gw.msl] == [50.0] and gw.counts["g4_pieces_carried"] == 1
    gw = G.write_groups(plan, _dump(1), _flat(49.0), tol_m=0.25, reach_m=50.0,
                        storey_m=3.0, write=False)
    (s,) = gw.splits
    assert [b.msl_z for b in s.bodies] == [50.0, 49.0]
    assert [G.reason_of(b.anchor_reason) for b in s.bodies] == ["terrain_differs"] * 2


def test_two_groups_one_file_cut_once_and_reused(tmp_path):
    """A trim sheet spanning two buildings: one file per group, named by
    the partition, shared by every placement cut the same way; the counter
    lists the cut as multi_group."""
    va, ta = _box(0.0, 0.0)
    vb, tb = _box(100.0, 0.0)
    path = _write_obj(tmp_path / "a.obj", va + vb,
                      [("ATTR_LOD\t0 1000", ta + [(a + 8, b + 8, c + 8) for a, b, c in tb])])
    mem = [_member(r, [_part(1 + 2 * r), _part(2 + 2 * r, 1)], path=str(path)) for r in (0, 1)]
    plan = _plan([Unit("unit:0", _LL, 0.0, tuple(mem))],
                 [_rec(1, (1, 3), z0=50.0), _rec(2, (2, 4), z0=53.0)])
    gw = G.write_groups(plan, _dump(2), _flat(0.0), tol_m=0.25, reach_m=50.0)
    assert len(gw.splits) == 2 and len(gw.files) == 2 and not gw.msl
    names = [[b.new_resource for b in s.bodies] for s in gw.splits]
    assert names[0] == names[1] and len(set(names[0])) == 2
    assert [b.msl_z for b in gw.splits[0].bodies] == [50.0, 53.0]
    assert {G.reason_of(b.anchor_reason) for s in gw.splits for b in s.bodies} == {"multi_group"}
    plan_out = PlacementPlan("ZZZZ", "pack", "", "x.dsf", "x.dsf.anchor_bak",
                             Provenance("", "", "", {}), splits=gw.splits)
    dump = SimpleNamespace(object_defs=("a.obj",), placements=tuple(_dump(2).placements))
    od = OD.count(plan_out, dump, plan)
    assert od["written"] == 1 + 2 and od["cut"] == {"multi_group": 2}
    assert od["unmapped_by"] == {}

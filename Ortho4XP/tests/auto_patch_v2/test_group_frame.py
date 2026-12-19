"""ONE HEIGHT FRAME PER GROUP (arch review 2026-12-08 §4 I1/I2),
``airport/group_frame``, and the record's contact reads (I4); the seed /
piece attach order (I6) is ``test_group_attach.py``."""
from __future__ import annotations

import types

import numpy as np
from auto_patch_v2.airport import group_frame as gf


def _unit(anchor_z, agl, pids):
    part = [types.SimpleNamespace(pid=q) for q in pids]
    return types.SimpleNamespace(anchor=(0.0, 0.0), anchor_z=anchor_z, agl_m=agl,
                                 members=[types.SimpleNamespace(id=f"m{pids[0]}", parts=part)])


def test_p_is_the_anchor_ground_plus_the_authored_lift():
    units = [_unit(100.0, 0.0, [1, 2]), _unit(96.0, 1.5, [3])]
    assert gf._unit_p(None, units) == [100.0, 97.5]
    p_of, u_of = gf.pid_p(None, units)
    assert p_of == {1: 100.0, 2: 100.0, 3: 97.5}
    assert u_of == {1: 0, 2: 0, 3: 1}


def test_the_root_part_is_the_first_part_of_the_root_node():
    """With no geometry read every node keeps the pack's own relation to the
    root (rule 5 ``authored``, listed; owner 2026-12-18 call 1: never one
    ground by default); the root part is the root node's first part, and the frame's
    floor is the root node's GROUND (its ``P`` less its ``agl_m``), so a
    raised or buried root keeps its own authored lift."""
    units = [_unit(100.0, 0.0, [1, 2]), _unit(96.0, 1.5, [3])]
    for u, a in zip(units, ({1: 10.0, 2: 10.0}, {3: 30.0}), strict=True):
        for p in u.members[0].parts:
            p.area_m2 = a[p.pid]
            u.members[0].zero_y = 0.0
    fr = gf.frames_of(types.SimpleNamespace(partition=types.SimpleNamespace(units=units)),
                      None, {1: 7, 2: 7, 3: 7})
    assert fr.root[7] == 3 and fr.ref == {7: 96.0}
    # each family on its own ground (100 over the root's 96) and agl_m
    assert fr.lift == {1: 4.0, 2: 4.0, 3: 1.5}
    assert {k: v[:2] for k, v in fr.steps.items()} == {(7, ("unit", 0)): (4.0, "authored")}
    assert fr.block == {1: "unit:0", 2: "unit:0", 3: "unit:1"}
    assert fr.provenance[(7, "unit:0")] == ("authored", 0.0)
    assert fr.provenance[(7, "unit:1")] == ("root", 0.0)


def test_a_seat_contact_is_the_bodys_own_floor_never_a_larger_underside():
    """I4 (MEASURED LDSP g9650, a pipe rack: posts at y 0, deck at 5): the
    root's ground-meeting cells, not the largest contact bin."""
    from auto_patch_v2.airport.group_record import _contact_level
    h = np.array([0.0, 0.0, 5.0, 5.0, 5.0, 5.0, np.nan])
    meets = np.array([True, True, True, True, True, True, False])
    cells, y = _contact_level(types.SimpleNamespace(h=h), meets, 0.3, 0.0)
    assert cells.tolist() == [0, 1] and y is None


def test_the_lowest_geometry_counts_a_scatter_piece_never_a_line():
    """I4 (MEASURED KMCI masts): the pole, a scatter piece, reaches the base."""
    from auto_patch_v2.airport.group_record import _base_y, _part_feet

    def part(pid, y, **kw):
        return types.SimpleNamespace(pid=pid, base_y=y, lat=1.0, lon=2.0,
                                     line=kw.get("line", False), scatter=kw.get("scatter", False))
    parts = [part(1, 17.332), part(2, -15.197, scatter=True), part(3, -20.0, line=True)]
    assert _base_y(parts, lambda q: 0.0) == -15.197
    assert [f[2] for f in _part_feet(parts, 0.5)] == [-15.197]


def test_a_self_placed_family_is_one_row_on_its_own_geometry_at_its_ground_line():
    """Review §3's pack facts (12-08c (1)): X-Plane already stands such a
    row on its feet -- an aircraft alone on its anchor; a row sharing its
    anchor, an MSL conversion, an origin off its geometry or a body
    authored off its ground line is not one."""
    def unit(anchor, base_y, *, rows=1, zero_y=0.0, agl=0.0, pid=1):
        parts = [types.SimpleNamespace(pid=pid, base_y=base_y, line=False)]
        mem = types.SimpleNamespace(parts=parts, zero_y=zero_y)
        return types.SimpleNamespace(anchor=anchor, agl_m=agl, members=[mem] * rows)
    box = {k: (0.0, 0.0, 60.0, 60.0) for k in range(1, 8)}

    def to_xy(lon, lat):
        return np.asarray(lon, float), np.asarray(lat, float)
    units = [unit((30.0, 30.0), -0.12, pid=1),                 # on its wheels
             unit((30.0, 30.0), -0.12, rows=2, pid=2),         # a shared anchor
             unit((30.0, 30.0), -0.12, zero_y=4.0, pid=3),     # an MSL conversion
             unit((70.0, 70.0), -0.12, pid=4),                 # origin off its body
             unit((30.0, 30.0), -3.0, pid=5),                  # authored below its line
             unit((30.0, 61.5), 2.4, agl=-2.5, pid=6)]         # AGL lift, 1.5 m off
    assert gf.self_placed(units, box, to_xy, reach_m=2.0, bar_m=0.5) == {0, 5}


def _fam(anchor_z, agl, pids, zero_y=0.0, floor=False):
    part = [types.SimpleNamespace(pid=q) for q in pids]
    return types.SimpleNamespace(anchor=(0.0, 0.0), anchor_z=anchor_z, agl_m=agl,
                                 members=[types.SimpleNamespace(id=f"m{pids[0]}", parts=part,
                                                                zero_y=zero_y,
                                                                floor_zero=floor)])


def test_one_datum_for_every_row_of_a_node():
    """A row of a family without the floor zero stands its origin where the
    floor-zero rows stand theirs (one datum: before 2026-12-13 it subtracted
    only its own zero and stood 15 m higher); two families on ground 5 m
    apart with nothing read between them keep the pack's own 5 m (listed,
    owner 2026-12-18 call 1)."""
    units = [types.SimpleNamespace(anchor=(0.0, 0.0), anchor_z=100.0, agl_m=0.0, members=[
        types.SimpleNamespace(id="a", parts=[types.SimpleNamespace(pid=1, area_m2=9.0)],
                              zero_y=15.0,
                              floor_zero=True),
        types.SimpleNamespace(id="b", parts=[types.SimpleNamespace(pid=2, area_m2=1.0)], zero_y=0.0,
                              floor_zero=False)])]
    fr = gf.frames_of(types.SimpleNamespace(partition=types.SimpleNamespace(units=units)),
                      None, {1: 7, 2: 7})
    assert fr.lift[1] - 15.0 == fr.lift[2] - 0.0 == -15.0
    units = [_fam(309.0, 0.0, [1]), _fam(304.0, 0.0, [2])]
    fr = gf.frames_of(_part_area(units, {1: 9.0, 2: 1.0}), None, {1: 7, 2: 7})
    assert fr.lift == {1: 0.0, 2: -5.0}


def test_a_guideway_node_is_never_the_root():
    """RULINGS 2026-12-17a AMENDED (7): a node most of whose area the line
    reader flags is never the root, whatever its area."""
    node = {1: ("unit", 0), 2: ("unit", 0), 3: ("unit", 1)}
    area = {1: 50.0, 2: 50.0, 3: 5.0}
    assert gf._never_root([1, 2, 3], node, area, frozenset()) == frozenset()
    assert gf._never_root([1, 2, 3], node, area, frozenset({1, 2})) == {("unit", 0)}
    assert gf._never_root([1, 2, 3], node, area, frozenset({1})) == frozenset()



def test_a_node_made_only_of_walls_is_never_the_root(monkeypatch):
    """KATL Concourse F: the wall beside the basement yard (with its railing
    and cap sheet) was the group's zero.  A node holding a wall AND a block
    is no wall node, and a group made only of walls keeps its root."""
    from auto_patch_v2.airport import wall_class
    units = [_fam(301.0, -20.0, [1, 2, 3]), _fam(299.0, 0.0, [4, 5])]
    ap = _part_area(units, {1: 90.0, 2: 5.0, 3: 40.0, 4: 60.0, 5: 9.0})
    size = {1: (20.0, False), 2: (2.0, True), 3: (0.0, False), 4: (12.0, False), 5: (6.0, False)}
    for u in units:
        for m in u.members:
            for p in m.parts:
                p.height_m, p.line = size[p.pid]
                p.ring, p.lat, p.lon = (), 0.0, 0.0
    walls = set()
    monkeypatch.setattr(wall_class, "retaining_parts",
                        lambda _ap, _cfg, us: frozenset(walls) if len(us) == 2 else None)
    gid = dict.fromkeys(range(1, 6), 7)

    def zero(service="rules"):
        return gf.frames_of(ap, None, gid, service=service).ref[7]
    assert zero() == 301.0                      # the larger node
    walls |= {1, 5}                             # the wall; a wall of the terminal's own
    assert zero() == 299.0 and zero(None) == 301.0
    walls |= {4}                                # nothing but walls: the larger again
    assert zero() == 301.0


def test_the_build_log_names_who_chose_each_step():
    fr = gf.GroupFrames({}, {}, {}, {(4, ("unit", 2)): (6.75, "contact/margin",
                                                        (6.75, 6.75, 3.18, 0.39)),
                                     (4, ("unit", 3)): (0.0, "none", None)}, {4: 11})
    (line,) = gf.step_lines("XXXX", fr)
    assert "unit 2 contact/margin +6.75 (files +6.75 want +3.18 margin 0.39)" in line
    assert "unit 3 none +0.00" in line


def _part_area(units, area):
    for u in units:
        for m in u.members:
            for p in m.parts:
                p.area_m2 = area[p.pid]
    return types.SimpleNamespace(partition=types.SimpleNamespace(units=units))


def test_a_clusters_map_stands_where_its_rows_do():
    """Spec group-relative-heights §5 (S2): a one-family cluster inside a
    several-family group is read in the GROUP's frame -- its map's zero
    less ``P_ref`` is its rows' lift (here the pack's own -4 m: nothing read
    joins the families, owner 2026-12-18 call 1)."""
    units = [_fam(100.0, 0.0, [1, 2]), _fam(96.0, 0.0, [3]), _fam(90.0, 0.0, [4])]
    ap = _part_area(units, {1: 50.0, 2: 50.0, 3: 20.0, 4: 5.0})
    fr = gf.frames_of(ap, None, {1: 7, 2: 7, 3: 7})
    assert fr.ref == {7: 100.0} and fr.lift == {1: 0.0, 2: 0.0, 3: -4.0}
    p_of, u_of = gf.pid_p(ap)
    zeros = gf.member_zeros(units)
    area = {1: 50.0, 2: 50.0, 3: 20.0, 4: 5.0}
    zero, lift, r = gf.cluster_lifts([3], area, p_of, u_of, zeros, fr)
    assert (zero, lift, r) == (96.0, {3: 0.0}, 3)
    assert zero - fr.ref[7] == fr.lift[3]
    # a cluster with an ungrouped part keeps that part on its own ground
    zero, lift, r = gf.cluster_lifts([3, 4], area, p_of, u_of, zeros, fr)
    assert (zero, lift) == (96.0, {3: 0.0, 4: -6.0})
    # a cluster whose reference is in no group keeps its own flat frame
    zero, lift, r = gf.cluster_lifts([4], area, p_of, u_of, zeros, fr)
    assert (zero, lift, r) == (90.0, {4: 0.0}, 4)

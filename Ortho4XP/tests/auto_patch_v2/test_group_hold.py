"""The airside serves a group as one piece (spec ``airside-serves-groups-
20261218`` §3.2; owner RULINGS 2026-12-18e): the held blocks of one object
group are tied at the group's own level differences and pulled together
toward the median of every block's frontage.  Hermetic."""
from __future__ import annotations

from auto_patch_v2.constraints.no_step import _group_pull
from auto_patch_v2.constraints.platform import datum_group_rows
from auto_patch_v2.model.platform import GROUP_TIE_RULING


def test_the_tie_holds_the_members_datum_at_the_groups_own_difference():
    rows = datum_group_rows({"a": [("b", 6.75), ("c", 0.0)]}, {"a": 1, "b": 2, "c": 3})
    assert len(rows) == 4
    assert all(r.source.ruling.startswith(GROUP_TIE_RULING) for r in rows)
    z = {1: 100.0, 2: 106.75, 3: 100.0}
    for r in rows:                      # every one-sided row holds at the tie
        assert sum(c * z[v] for v, c in r.terms) <= r.hi + 1e-12
    z[2] = 106.80
    assert any(sum(c * z[v] for v, c in r.terms) > r.hi + 1e-9 for r in rows)


def test_a_member_on_the_leaders_column_or_without_one_takes_no_row():
    assert datum_group_rows({"a": [("b", 1.0), ("c", 0.0)]}, {"a": 1, "b": 1}) == []
    assert datum_group_rows({"x": [("b", 1.0)]}, {"b": 2}) == []


def test_the_group_pull_is_one_median_shifted_by_each_blocks_level():
    blocks = {"a": {"front_c": [1, 2, 3], "weld": [], "D": 0.0},
              "b": {"front_c": [4, 5], "weld": [], "D": 0.0}}
    z = {1: 100.0, 2: 100.2, 3: 100.4, 4: 107.0, 5: 107.4}
    _group_pull(blocks, "a", [("b", 6.75)], z.__getitem__, set(z))
    # the values less each block's level: 100.0 100.2 100.4 100.25 100.65
    assert abs(blocks["a"]["D"] - 100.25) < 1e-9
    assert abs(blocks["b"]["D"] - 107.0) < 1e-9
    assert blocks["a"]["group"] == blocks["b"]["group"] == "a"


def test_one_datum_per_group_led_by_its_most_welded_block():
    from auto_patch_v2.constraints.platform import datum_groups
    held = {"a": (7, 0.0), "b": (7, 6.75), "c": (9, 0.0), "d": (7, 6.75)}
    got = datum_groups(held, {"a": 5, "b": 40, "c": 3, "d": 12, "e": 9})
    assert got == {"b": [("a", -6.75), ("d", 0.0)], "c": []}


def test_a_door_spot_meets_the_leaders_datum_at_the_door_level():
    from auto_patch_v2.constraints.no_step import _door_rows
    spots = [((1, 0.5), (2, 0.5)), ((2, 1.0),), ((99, 1.0),)]
    rows, used = _door_rows({7: (6.75, spots)}, {7: ("b", 6.75)}, {"b": 10},
                            cols={1, 2, 10}, never=set())
    assert len(rows) == 4 and len(used[7]) == 2              # vertex 99 is no column
    z = {1: 100.0, 2: 100.0, 10: 100.0}
    for r in rows:
        assert abs(sum(c * z[v] for v, c in r.terms) - (r.hi or 0.0)) < 1e-12


def test_a_door_only_group_is_held_level_with_its_first_spot():
    from auto_patch_v2.constraints.no_step import _door_rows
    spots = [((1, 1.0),), ((2, 1.0),), ((3, 0.5), (4, 0.5)), ((5, 1.0),)]
    rows, used = _door_rows({4: (0.0, spots)}, {}, {}, cols={1, 2, 3, 4, 5}, never={5})
    assert len(rows) == 4 and len(used[4]) == 2               # 5 is runway: left out
    assert {frozenset(v for v, _c in r.terms) for r in rows} == {
        frozenset({1, 2}), frozenset({1, 3, 4})}


def test_a_block_a_storey_off_its_groups_level_keeps_its_own_datum():
    """12-07a (4) / 12-18b (6): a held block whose frontage stands more than a
    storey off where the group's level puts it is listed, never tied."""
    from auto_patch_v2.constraints.no_step import _storey_off
    blocks = {"a": {"med": 343.7}, "b": {"med": 343.2}, "c": {"med": 342.6}}
    got, off = _storey_off({"a": [("b", 0.0), ("c", -10.5)]}, blocks, 3.0)
    assert got == {"a": [("b", 0.0)]} and off == [("c", "a", 9.4)]


def test_the_group_tie_ranks_over_the_pad_tier():
    from auto_patch_v2.law import Law
    from auto_patch_v2.law.tables import design
    from auto_patch_v2.model.platform import GROUP_TIE_RULING, HOLD_RULING
    d = design(Law.load())
    tier = {h: t for t, hs in zip(d.hard_conflict_tiers, d.hard_conflict_ranks) for h in hs}
    assert tier[GROUP_TIE_RULING] == "apron" and tier[HOLD_RULING] == "pad"
    assert GROUP_TIE_RULING in d.hard_rulings


def test_a_door_line_is_listed_by_the_pads_of_the_map_its_seat_reads(monkeypatch):
    """The stage-1 map and the full map can give a group different pads; the
    list is decided once, on the full map, and a group that is all bridge
    code's parts has no door row at all (owner RULINGS 2026-12-18a, 12-18e)."""
    from types import SimpleNamespace as NS

    import numpy as np

    from auto_patch_v2.airport import group_record as GR
    from auto_patch_v2.constraints import group_seat as GS
    from auto_patch_v2.constraints.group_pads import _Pad
    from auto_patch_v2.model import planar as MP
    line = NS(y=0.25, length_m=8.0, others=())
    rec = NS(gid=3, pids=(1, 2), adapted_pids=(), excepted=False, door_line=line,
             door_xy=((0.0, 0.0),), under_keys=("k",))
    bridge = NS(**{**vars(rec), "gid": 4, "adapted_pids": (1, 2)})
    f = ((1, "b"),)
    pad = {"own": _Pad("a", f, 0.25, 9, 9, "own"), "full": _Pad("a", f, -1.6, 9, 9, "own")}
    surf = NS(fi=NS(_fids=[7], terms_at=lambda _p: ((5, 1.0),)), air=np.ones(1, bool),
              nearest=lambda e, n, _k, _r: (np.arange(len(e)), np.zeros(len(e), int), e, n))
    monkeypatch.setattr(GR, "with_planar", lambda a, _p, _l: a)
    monkeypatch.setattr(GS, "_Surface", lambda *_a: surf)
    monkeypatch.setattr(GS, "_aloft", lambda *_a: False)
    monkeypatch.setattr(GS, "_owned", lambda pm, *_a: (
        [rec, bridge], frozenset(), None, None, {3: [pad[pm.name]], 4: [pad[pm.name]]}))
    from auto_patch_v2.law import Law
    monkeypatch.setattr(MP, "face_vertex_set", lambda _pm, _f: {9})
    ap, faces = NS(group_records=(rec, bridge)), {1: NS(ref="b")}
    own, full = NS(name="own", faces=faces), NS(name="full", faces=faces)
    held, spots = GS.airside_contacts(own, Law.load(), ap, {"b": 9})
    assert held == {"b": (3, 0.25)} and spots == {3: (0.25, [((5, 1.0),)])}
    # the pad keeps the level of the map it stands on; its names are that map's
    assert GS.airside_contacts(own, Law.load(), ap, {"b": 9}, full) == ({"b": (3, 0.25)}, {})

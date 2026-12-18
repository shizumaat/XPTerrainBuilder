"""The airside serves a group as one piece (spec ``airside-serves-groups-
20261218`` §3.2; owner RULINGS 2026-12-18e): the held blocks of one object
group are tied at the group's own level differences and pulled together
toward the median of every block's frontage.  Hermetic."""
from __future__ import annotations

from auto_patch_v2.constraints.no_step import _group_pull
from auto_patch_v2.constraints.platform import HOLD_RULING, datum_group_rows


def test_the_tie_holds_the_members_datum_at_the_groups_own_difference():
    rows = datum_group_rows({"a": [("b", 6.75), ("c", 0.0)]}, {"a": 1, "b": 2, "c": 3})
    assert len(rows) == 4
    assert all(r.source.ruling.startswith(HOLD_RULING) for r in rows)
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

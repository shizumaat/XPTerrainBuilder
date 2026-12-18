"""#2446 (owner 2026-12-18, CYYZ: "Tunnels and bridges are not being seated
correctly, they're floating over their cuts instead of flush on top"): a
building group made only of rows a structure rule seats after the groups
(a pack deck's plate, a mouth's wings, a portal or entrance record) is
published as that structure's class, with no group seat, so the per-body
chain seats it by its rule (RULINGS 2026-12-04a (5)/(6))."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from auto_patch_v2.model import group_record as M  # noqa: E402
from auto_patch_v2.pipeline import rebake_inputs as RI  # noqa: E402


def _rec(gid, rows, cls="building"):
    return M.GroupRecord(gid=gid, cls=cls, pids=(gid,), rows=tuple(rows))


def test_a_group_of_structure_rows_takes_the_structure_class():
    plates = {"dsf:obj1": (7.5, [], 0.0, RI.DECK_PLATE),
              "dsf:obj2": (7.6, [], 0.0, RI.DECK_PLATE),
              "dsf:obj3": (0.1, [], 0.0, "wall_top")}
    authored = ({"id": "dsf:obj4", "seat": "entrance face"},)
    els = RI._elsewhere(plates, {}, authored)
    recs = (_rec(1, ["dsf:obj1", "dsf:obj2"]),      # a deck and its wings
            _rec(2, ["dsf:obj3", "dsf:obj4"]),      # a tunnel's walls and portal
            _rec(3, ["dsf:obj3", "dsf:obj9"]),      # a wall with a trailer: kept
            _rec(4, ["dsf:obj1"], cls="soft"),      # another class: kept
            _rec(5, ["dsf:obj9"]))                  # no structure row: kept
    assert RI._structure_classes(recs, els, plates) == {1: "bridge", 2: "pit"}

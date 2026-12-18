"""Owner RULINGS 2026-12-18a (spec bridge-group-seat-spec-20261218 B1-B4;
#2446, owner 2026-12-18T06:18Z "We had bridges working pretty well before the
change to object grouping"): a row a structure reader admitted with a seat
keeps its seat inside the outline groups.  A group made only of such rows is
the structure's class (no group zero); a free-standing structure row of a
mixed group is routed to the chain; an attached one (its ends unread, or one
running into something) stays rigid with its group, and so does every group
it stands in."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from auto_patch_v2.airport import structure_rows as SR  # noqa: E402
from auto_patch_v2.model import group_record as M  # noqa: E402


def _rec(gid, rows, cls="building"):
    mem = tuple(M.Member(r, (), "rigid", "exact", 0.0) for r in rows)
    return M.GroupRecord(gid=gid, cls=cls, pids=(gid,), rows=tuple(rows), members=mem)


def _fb(fid, members, decks):
    return NS(id=fid, members=tuple(members), deck_ids=lambda: tuple(decks))


def _end(state, why=""):
    return NS(state=state, why=why)


PLATES = {"deck1": (7.5, [], 0.0, "deck"), "wing1": (7.6, [], 0.0, "deck"),
          "over1": (0.0, [], 0.0, "overpass"), "portal": (0.1, [], 0.0, "portal_cut"),
          "wall": (0.1, [], 0.0, "retaining"), "floor": (0.2, [], 0.0),
          "wedge": (0.0, [], 0.0, "wall_top")}


def test_b1_only_admitted_rows_are_structure_rows():
    kept = _fb("k1", ["kept1", "kept1_rider"], ["kept1"])
    other = _fb("k2", ["x"], ["x"])                    # its deck not published
    k = SR.kinds(PLATES, {"kept1": {}}, ({"id": "mouth", "seat": "portal floor"},
                                         {"id": "face", "seat": "entrance face"},
                                         {"id": "fl", "seat": "object floor"}),
                 (kept, other), ("portal floor", "entrance face"))
    assert k == {"deck1": "bridge", "wing1": "bridge", "over1": "bridge", "portal": "pit",
                 "wedge": "pit", "kept1": "bridge", "kept1_rider": "bridge", "mouth": "pit",
                 "face": "pit"}


def test_b3_free_standing_by_land_ends_and_taxiway_plates():
    stacks = (NS(bridge="k1", ends=(_end("governing"), _end("graded"))),
              NS(bridge="k2", ends=(_end("graded"), _end("listed", "end_beyond_reach"))),
              NS(bridge="k3", ends=(_end("held"),)))
    fbs = (_fb("k1", ["a", "a2"], ["a"]), _fb("k2", ["b"], ["b"]), _fb("k3", ["c"], ["c"]),
           _fb("k4", ["d"], ["d"]))                    # k4: no end read
    assert SR.free_standing(PLATES, stacks, fbs) == {"a", "a2", "deck1", "wing1"}


def test_b2_b4_one_authority_per_row():
    structure = {"deck1": "bridge", "wing1": "bridge", "over1": "bridge", "a": "bridge",
                 "portal": "pit"}
    free = frozenset({"deck1", "wing1", "a"})
    recs = (_rec(1, ["deck1", "wing1"]),               # taxiway bridge + wing: bridge
            _rec(2, ["portal"]),                       # a portal alone: pit
            _rec(3, ["over1"]),                        # attached elsewhere: kept
            _rec(4, ["over1", "terminal"]),            # attached in a mixed group
            _rec(5, ["a", "ramp"]),                    # free-standing in a mixed group
            _rec(6, ["deck1"], cls="soft"))            # another class: kept
    out, classes, routed = SR.apply(recs, structure, free)
    assert classes == {1: "bridge", 2: "pit"} and routed == ("a",)
    by = {r.gid: r for r in out}
    assert by[3].cls == by[4].cls == by[5].cls == "building" and by[6].cls == "soft"
    assert [m.relation for m in by[5].members] == [SR.FREE_RELATION, "rigid"]
    assert [m.relation for m in by[4].members] == ["rigid", "rigid"]

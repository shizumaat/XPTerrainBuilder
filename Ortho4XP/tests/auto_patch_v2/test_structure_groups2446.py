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

import shapely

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
                 "wedge": "pit", "wall": "pit", "kept1": "bridge", "kept1_rider": "bridge",
                 "mouth": "pit", "face": "pit"}


def test_b3_free_standing_by_land_ends_and_taxiway_plates():
    from auto_patch_v2.model.deck_stack import KEPT, DeckStack

    def st(rows, *ends):
        s = NS(members=tuple((r, "") for r in rows), ends=ends, kind=KEPT,
               decks=(NS(object_id=rows[-1]),))
        s.free_standing = DeckStack.free_standing.fget(s)
        return s
    stacks = (st(["a2", "a"], _end("governing"), _end("graded")),
              st(["b"], _end("graded"), _end("listed", "end_beyond_reach")),
              st(["c"], _end("held")), st(["d"]))           # d: no end read
    assert SR.free_standing(PLATES, stacks) == {"a", "a2", "deck1", "wing1", "wall"}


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


def test_a_retaining_walls_row_is_its_own_seats_never_its_groups():
    """Spec retaining-wall-seat-spec-20261219 §6 twin 1: a ``retaining``
    plate's row leaves a mixed group (the building row as written), a group
    made only of walls is class ``pit``; the verdict of a ``walled``,
    ``cut_bridge`` or ``split_level`` plate is what it was."""
    from auto_patch_v2.airport.retaining_seat import RETAINING_PLATE
    plates = {"wall": (19.8, [], 0.0, RETAINING_PLATE), "rail": (19.8, [], 0.0, RETAINING_PLATE),
              "shell": (0.0, [], 0.0, "walled"), "cut": (0.0, [], 0.0, "cut_bridge"),
              "split": (0.0, [], 0.0, "split_level")}
    structure, free = SR.kinds(plates, {}, ()), SR.free_standing(plates, ())
    assert structure == {"wall": "pit", "rail": "pit", "cut": "bridge"}
    assert free == {"wall", "rail"}
    recs = (_rec(1, ["wall", "terminal"]), _rec(2, ["wall", "rail"]), _rec(3, ["cut", "wall"]),
            _rec(4, ["shell", "split"]))
    out, classes, routed = SR.apply(recs, structure, free)
    by = {r.gid: r for r in out}
    assert [m.relation for m in by[1].members] == [SR.FREE_RELATION, "rigid"]
    assert by[1].cls == "building" and classes[2] == by[2].cls == "pit" and "wall" in routed
    assert by[4] is recs[3]


def test_s2_bridge_pids_hold_kept_and_free_bridge_shade():
    """12-18a S2: a bridge row's parts (free / kept records, hard-deck
    frames) are never a root or a seat contact; a routed kept deck keeps its
    published zero; a free-standing stack's deck ring is no pad (B8)."""
    from auto_patch_v2.geom.cluster_outline import pad_shade_extra
    from auto_patch_v2.model.deck_stack import KEPT, DeckStack
    part = NS(units=(NS(members=(NS(id="k", parts=(NS(pid=1), NS(pid=2))),
                                 NS(id="t", parts=(NS(pid=3),)),
                                 NS(id="b", parts=(NS(pid=4),)))),), member_object={})
    kept = NS(members=("k",), deck_ids=lambda: ("k",))
    ap = NS(partition=part, kept_bridges=(kept,), free_bridges=())
    assert SR.bridge_pids(ap) == {1, 2}
    assert SR.bridge_pids(ap, NS(decks=(NS(object_id="t", members=("t",)),))) == {1, 2, 3}
    rec = NS(members=(NS(row="k", relation=SR.FREE_RELATION),))
    fd = {"k": {"mode": "kept", "route_mids": [[1, 2], [3, 4]], "graded": [[3, 4]], "zero": 5.0},
          "x": {"mode": "kept", "route_mids": [[1, 2], [3, 4]], "graded": [], "zero": 1.0}}
    got = SR.hold_kept(fd, (rec,))
    assert got["k"]["graded"] == [[1, 2], [3, 4]] and got["x"]["graded"] == []
    end = lambda st, why="": NS(state=st, why=why)                      # noqa: E731
    ring = ((0.0, 0.0), (10.0, 0.0), (10.0, 4.0), (0.0, 4.0))

    def stack(*ends):
        s = NS(kind=KEPT, ends=ends, decks=(NS(ring=ring),))
        s.free_standing = DeckStack.free_standing.fget(s)
        return s
    shade = pad_shade_extra(NS(deck_stacks=(stack(end("governing"), end("graded")),)))
    assert abs(shade.area - 40.0) < 1e-6
    assert pad_shade_extra(NS(deck_stacks=(stack(end("graded"), end("held")),))) is None


def test_s2_signature_plate_reads_the_deck_plane_stations():
    from auto_patch_v2.planar.deck_bridge import _signature_plate
    d = NS(deck_kind="signature", deck_plate=NS(
        deck_top_y=5.7, surface=None, stations=(((1.0, 2.0), 5.7), ((3.0, 4.0), 5.6))))
    assert _signature_plate([d, NS(deck_kind="flag")]) == [(1.0, 2.0, 5.7), (3.0, 4.0, 5.6)]
    # a kerb standing over the deck plane is no driven top; a graded deck's is
    kerb = NS(deck_kind="signature", deck_plate=NS(
        deck_top_y=5.7, surface=None, stations=(((1.0, 2.0), 5.7), ((1.0, 2.2), 6.45))))
    assert _signature_plate([kerb]) == [(1.0, 2.0, 5.7)]
    kerb.deck_plate.surface = object()
    assert len(_signature_plate([kerb])) == 2


def test_a_floor_beside_an_airside_deck_leaves_the_bridge_to_its_deck():
    """KPHX TaxiwayBridgeC: the portal floor beside the deck gave the bridge's
    walls a second zero; it keeps its own road alone."""
    from auto_patch_v2.airport.object_floor import ObjectFloor
    from auto_patch_v2.model.structures import DeckBridge
    from auto_patch_v2.planar.object_floor_cells import decks_frame_off
    law = NS(tables=NS(structures=NS(tunnel=NS(object=NS(bore_end_tolerance_m=2.0)))))
    ring = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))

    def floor(pid, x, covers=()):
        return ObjectFloor(f"object_floor:{pid}", pid, "r.obj", covers, 1.0, 1.0,
                           shapely.box(x, 0.0, x + 5.0, 10.0), None,
                           seats=((pid, "r.obj", 1.0), (f"{pid}_wall", "w.obj", 1.0)))

    def deck(family):
        return DeckBridge("deck", "d.obj", ("deck", "far_wall", "road_wall"), ring, (), (),
                          5.0, 5.0, 0.0, None, family=family)
    beside = floor("road", 11.0)
    keep = [floor("far", 500.0), floor("other", 11.0), floor("road", 11.0, ("w",))]
    (got, *rest), notes = decks_frame_off([beside, *keep], [deck("taxi")], law)
    assert got.seats == (("road", "r.obj", 1.0),) and got.footprint is beside.footprint
    assert all(a is b for a, b in zip(rest, keep, strict=True)) and len(notes) == 1
    assert decks_frame_off([beside], [deck("road")], law)[0][0] is beside


def test_a_row_in_no_group_with_a_taxiway_decks_plate_follows_the_deck():
    """KPHX's bridge shadow sheets: in no group, they kept their own ground and
    stood up to 4.5 m over the taxiway their deck carries."""
    from auto_patch_v2.airport import group_write as GW
    ctx = NS(rec_of={}, owned={})

    def row(kind, line=False):
        return NS(id="r", plate_kind=kind, parts=(NS(pid=1, line=line),))
    assert GW._route(row("deck"), ctx) == GW._route(row("deck", True), ctx) == "chain_structure"
    assert GW._route(row(""), ctx) == GW._route(row("overpass"), ctx) == "authored"
    assert GW._route(row("", True), ctx) == "chain_line"

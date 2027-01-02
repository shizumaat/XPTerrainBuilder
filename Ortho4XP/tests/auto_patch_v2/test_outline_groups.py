"""OBJECT GROUPS ARE DRAWN FROM ABOVE (owner RULINGS 2026-12-13a, 13d;
spec ``outline-groups-spec-20261213.md`` §7.1 tests 1-5, 7-9): synthetic
packs read through the derivation the pack stage runs
(``outline_groups.labels`` at the partition, ``split_links`` on the DEM)."""
from __future__ import annotations

import dataclasses as _dc
import types

import numpy as np
import pytest
from auto_patch_v2.airport import outline_groups as og
from auto_patch_v2.airport.footprint_view import FREE, SHEET
from auto_patch_v2.airport.obj8 import ResourceCache
from auto_patch_v2.law import Law
from auto_patch_v2.model.airport import DsfObject
from auto_patch_v2.model.frame import Frame
from auto_patch_v2.model.rebake import Member, Part, Unit

LAT0, LON0 = 43.68, -79.63
FACES = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
         (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]


def _obj(path, boxes, lights=()):
    """An OBJ8 of boxes ``(x0, x1, y0, y1, z0, z1)`` (x east, z SOUTH)."""
    vs, ts = [], []
    for x0, x1, y0, y1, z0, z1 in boxes:
        k = len(vs)
        vs += [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        ts += [(a + k, b + k, c + k) for a, b, c in FACES]
    vt = "".join(f"VT {x} {y} {z} 0 1 0 0 0\n" for x, y, z in vs)
    idx = "".join(f"IDX {a} {b} {c}\n" for a, b, c in ts)
    lt = "".join(f"LIGHT_NAMED airplane_beacon {x} {y} {z}\n" for x, y, z in lights)
    tris = f"TRIS 0 {3 * len(ts)}\n" if ts else ""
    path.write_text(f"I\n800\nOBJ\n\nTEXTURE x.png\nPOINT_COUNTS {len(vs)} 0 0 {3 * len(ts)}\n"
                    f"{vt}{idx}{lt}{tris}", encoding="utf-8", newline="\n")
    return str(path)


class _Dem:
    """Ground ``f(x, y)`` in the frame."""

    def __init__(self, f):
        self.f = f

    def z(self, x, y):
        return float(self.f(np.asarray(x), np.asarray(y)))

    def z_many(self, xs, ys):
        return np.asarray(self.f(np.asarray(xs, float), np.asarray(ys, float)), dtype=float)


def _scene(tmp_path, objs, ground=lambda x, y: 0.0 * x, parted=None, decks=(), kind="flag"):
    """``objs``: ``(name, boxes, lights, (east, north) of the anchor)``, each
    one file, one DSF row, one unit; every component of a file with boxes
    a part (``parted`` names the files that are partition members: all by
    default; ``decks`` the files the object stage calls a deck of verdict
    ``kind``, a member with or without parts).  Returns
    ``(airport, units, pid -> (name, box index))``."""
    frame = Frame("TEST", (LAT0, LON0), 7)
    to_xy, to_ll = frame.transformers()
    place_at = frame.placer()
    cache = ResourceCache(0.0)
    rows, units, who = [], [], {}
    pid = 0
    for i, (name, boxes, lights, (e, n)) in enumerate(objs):
        path = _obj(tmp_path / f"{name}.obj", boxes, lights)
        lat, lon = to_ll(e, n)
        rows.append(DsfObject(f"dsf:obj{i}", f"{name}.obj", place_at(lon, lat), 0.0, None,
                              False, None, 0.0, path, "OBJECT"))
        if name in decks and parted is not None and name not in parted:
            units.append(Unit(f"unit:{len(units)}", (lat, lon), 0.0, (Member(
                f"dsf:obj{i}", f"{name}.obj", path, path, 0.0, parts=(), origin=(lat, lon),
                deck_kind=kind),)))
            continue
        if parted is not None and name not in parted or not boxes:
            continue
        comps = cache.components(path)
        ps = []
        for ci, c in enumerate(comps):
            v = cache.geometry(path).vertices[np.unique(np.asarray(c.tris))]
            x0, x1, z0, z1 = v[:, 0].min(), v[:, 0].max(), v[:, 2].min(), v[:, 2].max()
            ring = tuple(to_ll(e + x, n - z) for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1)))
            la, lo = zip(*ring, strict=True)
            ps.append(Part(pid, ci, sum(la) / 4, sum(lo) / 4, float(v[:, 1].min()),
                           float((x1 - x0) * (z1 - z0)),
                           (min(la), min(lo), max(la), max(lo)), (), False, (ring,),
                           float(v[:, 1].max() - v[:, 1].min())))
            who[pid] = (name, int(np.argmin([abs(b[0] - x0) + abs(b[4] - z0) for b in boxes])))
            pid += 1
        m = Member(f"dsf:obj{i}", f"{name}.obj", path, path, 0.0, parts=tuple(ps),
                   origin=(lat, lon), deck_kind=kind if name in decks else "")
        units.append(Unit(f"unit:{len(units)}", (lat, lon), 0.0, (m,)))
    airport = types.SimpleNamespace(frame=frame, dsf_objects=tuple(rows), dem=_Dem(ground))
    return airport, tuple(units), who, cache


def _groups(airport, units, cache, law=None, split=False):
    law = law or Law.load()
    v = og.labels(airport, units, (), cache, law)
    verdicts = ()
    if split:
        v, verdicts = og.split_links(airport, v, law)
    return v, verdicts


def _same(v, a, b):
    g = v.group_of()
    return g[a] == g[b] and g[a] != FREE


BLD = (0.0, 10.0, 0.0, 10.0, -10.0, 0.0)


def test_1_a_deck_over_a_building_is_one_group(tmp_path):
    deck = (5.0, 25.0, 6.0, 7.0, -8.0, -2.0)
    ap, units, _w, cache = _scene(tmp_path, [("bld", [BLD], (), (0, 0)),
                                             ("deck", [deck], (), (0, 0))])
    v, _ = _groups(ap, units, cache)
    assert _same(v, 0, 1)


def test_1b_a_rebaked_pack_read_from_its_backups_is_still_drawn(tmp_path):
    """#2445: a pack a previous build re-baked resolves every row to its
    authored ``<name>.obj.anchor_bak``; those are still ``.obj`` files and
    are drawn (SPJC: no body was, every part its own group)."""
    import shutil
    deck = (5.0, 25.0, 6.0, 7.0, -8.0, -2.0)
    ap, units, _w, cache = _scene(tmp_path, [("bld", [BLD], (), (0, 0)),
                                             ("deck", [deck], (), (0, 0))])
    rows = []
    for o in ap.dsf_objects:
        shutil.copyfile(o.resolved_path, o.resolved_path + ".anchor_bak")
        rows.append(_dc.replace(o, resolved_path=o.resolved_path + ".anchor_bak"))
    ap = types.SimpleNamespace(frame=ap.frame, dsf_objects=tuple(rows), dem=ap.dem)
    v, _ = _groups(ap, units, cache)
    assert _same(v, 0, 1)
    assert v.undrawn_rows == () and v.unlabelled_parts == 0     # G0 accounting


def test_1c_a_solid_row_the_node_reader_skips_is_counted_not_a_group_of_one(tmp_path):
    """G0 ACCOUNTING (review group-integrity-architecture-review-20261218
    §4.1): a row whose geometry the partition read but which drew no node
    (here: resolved to a name the node reader does not draw) is counted in
    ``undrawn_rows``, never silently its own group."""
    import shutil
    ap, units, _w, cache = _scene(tmp_path, [("bld", [BLD], (), (0, 0)),
                                             ("b2", [BLD], (), (60, 0))])
    o = ap.dsf_objects[1]
    shutil.copyfile(o.resolved_path, o.resolved_path + ".old")
    rows = (ap.dsf_objects[0], _dc.replace(o, resolved_path=o.resolved_path + ".old"))
    ap = types.SimpleNamespace(frame=ap.frame, dsf_objects=rows, dem=ap.dem)
    v, _ = _groups(ap, units, cache)
    assert v.undrawn_rows == (str(o.id),)
    assert v.counts()["undrawn_rows"] == 1


def test_2_a_fence_between_two_buildings_links_nothing(tmp_path):
    fence = (10.0, 50.0, 0.0, 2.0, -5.05, -4.95)
    ap, units, _w, cache = _scene(tmp_path, [("a", [BLD], (), (0, 0)),
                                             ("b", [BLD], (), (40, 0)),
                                             ("fence", [fence], (), (0, 0))])
    v, _ = _groups(ap, units, cache)
    g = v.group_of()
    assert g[0] != g[1] and g[2] == FREE


def test_3_a_ground_sheet_between_two_buildings_links_nothing(tmp_path):
    sheet = (10.0, 40.0, 0.0, 0.05, -8.0, -2.0)
    ap, units, _w, cache = _scene(tmp_path, [("a", [BLD], (), (0, 0)),
                                             ("b", [BLD], (), (30, 0)),
                                             ("sheet", [sheet], (), (0, 0))])
    v, _ = _groups(ap, units, cache)
    g = v.group_of()
    assert g[0] != g[1]


def _linked(tmp_path, gap_m, step_m, third=False):
    """Two 40 x 40 m buildings ``gap_m`` apart joined by a 10 m wide link;
    our ground under the second ``step_m`` higher than under the first."""
    a = (0.0, 40.0, 0.0, 10.0, -40.0, 0.0)
    link = (40.0, 40.0 + gap_m, 4.0, 6.0, -25.0, -15.0)
    b = (40.0 + gap_m, 80.0 + gap_m, 0.0, 10.0, -40.0, 0.0)
    objs = [("a", [a], (), (0, 0)), ("link", [link], (), (0, 0)), ("b", [b], (), (0, 0))]
    if third:
        objs.append(("link2", [(40.0, 40.0 + gap_m, 4.0, 6.0, -38.0, -28.0)], (), (0, 0)))
    half = 40.0 + gap_m / 2.0

    def ground(x, y):
        return np.where(x > half, step_m, 0.0)
    return _scene(tmp_path, objs, ground)


def test_4_a_link_splits_two_buildings_a_storey_apart(tmp_path):
    ap, units, _w, cache = _linked(tmp_path, 60.0, 5.0)
    v, verdicts = _groups(ap, units, cache, split=True)
    g = v.group_of()
    assert len({g[0], g[1], g[2]}) == 3
    assert len(verdicts) == 1 and verdicts[0].pids == (1,) and not verdicts[0].solid
    assert not verdicts[0].walled            # a linear structure: no pad


@pytest.mark.parametrize("gap,step,third", [(60.0, 2.0, False), (25.0, 5.0, False)])
def test_4_a_link_joins_within_a_storey_or_a_short_gap(tmp_path, gap, step, third):
    ap, units, _w, cache = _linked(tmp_path, gap, step, third)
    v, verdicts = _groups(ap, units, cache, split=True)
    assert _same(v, 0, 2) and _same(v, 0, 1) and not verdicts


def test_4_a_second_path_keeps_the_buildings_joined(tmp_path):
    # the second path is a SHORT link (a 5 m wide plate between the two
    # cores, 60 m long but under a storey for the half the ground reads)
    ap, units, _w, cache = _linked(tmp_path, 60.0, 5.0, third=True)
    v, _verdicts = _groups(ap, units, cache, split=True)
    assert len(v.outline.links) >= 2


def _decks(tmp_path, law):
    d1 = (0.0, 20.0, 3.0, 4.0, -10.0, 0.0)
    d2 = (20.5, 40.0, 3.0, 4.0, -10.0, 0.0)
    rail = (5.0, 35.0, 4.0, 5.0, -5.05, -4.95)
    ap, units, _w, cache = _scene(tmp_path, [("d1", [d1], (), (0, 0)),
                                             ("d2", [d2], (), (0, 0)),
                                             ("rail", [rail], (), (0, 0))])
    return _groups(ap, units, cache, law)[0]


def test_5_a_railing_across_two_decks_links_nothing_by_default(tmp_path):
    law = Law.load()
    v = _decks(tmp_path, law)
    g = v.group_of()
    assert g[0] != g[1] and g[2] in (g[0], g[1])


def test_5_railing_links_true_reads_the_railing_as_a_body(tmp_path):
    law = Law.load()
    st = law.tables.structures
    law = _dc.replace(law, tables=_dc.replace(law.tables, structures=_dc.replace(
        st, outline_groups=_dc.replace(st.outline_groups, railing_links=True))))
    v = _decks(tmp_path, law)
    assert _same(v, 0, 1) and _same(v, 0, 2)


@pytest.mark.parametrize("side", [2.0, 7.0])
def test_7_a_loose_piece_of_a_file_rides_its_building(tmp_path, side):
    """RULINGS 2026-12-13d (2): everything of a building's own model stays
    together, whatever the loose piece's area (4 and 49 m2 here)."""
    piece = (30.0, 30.0 + side, 0.0, 2.0, -side, 0.0)
    ap, units, _w, cache = _scene(tmp_path, [("bld", [BLD, piece], (), (0, 0))])
    v, _ = _groups(ap, units, cache)
    assert _same(v, 0, 1)


def test_7_a_piece_far_from_its_files_building_is_its_own_group(tmp_path):
    """RULINGS 2026-12-13d (2) keeps a loose piece with its building; one
    file can also place things far apart (LGAV's approach-light file: 120
    bars over 2.9 km in one group, posts +12.5 m over their ground).
    Beyond ``stray_reach_m`` of the file's largest group a piece is its
    own group (13f (2)); two such pieces never join each other either."""
    bar = (20.0, 21.0, 0.0, 1.0, -1.0, 0.0)
    far = [(x, x + 1.0, 0.0, 1.0, -1.0, 0.0) for x in (300.0, 600.0)]
    ap, units, _w, cache = _scene(tmp_path, [("lights", [BLD, bar, *far], (), (0, 0))])
    v, _ = _groups(ap, units, cache)
    g = v.group_of()
    assert g[0] == g[1]                         # 10 m off: rides its building
    assert len({g[0], g[2], g[3]}) == 3


def test_7_the_piers_under_their_files_deck_are_one_group(tmp_path):
    """A bridge file's piers stand a span apart (KATL's road bridge: 33 m,
    beyond ``stray_reach_m``) under the file's own deck, a line over its
    zero (RAILING).  The deck is above every pier (13f (2): not alone) and
    drawn from above it spans them (13a): one group, as 13d (2) keeps it.
    The same piers with the deck in ANOTHER file stay apart."""
    piers = [(x, x + 10.0, 0.0, 15.0, -10.0, 0.0) for x in (0.0, 60.0, 120.0)]
    deck = (-5.0, 135.0, 15.0, 16.0, -5.05, -4.95)
    for files, apart in (([("bridge", [*piers, deck], (), (0, 0))], 1),
                         ([("piers", piers, (), (0, 0)), ("road", [deck], (), (0, 0))], 3)):
        ap, units, who, cache = _scene(tmp_path, files)
        g = _groups(ap, units, cache)[0].group_of()
        assert len({g[p] for p, (n, b) in who.items() if n != "road" and b < 3}) == apart


def test_7_a_loose_file_of_its_own_stays_its_own_group(tmp_path):
    ap, units, _w, cache = _scene(tmp_path, [("bld", [BLD], (), (0, 0)),
                                             ("cone", [(0.0, 1.0, 0.0, 1.0, -1.0, 0.0)], (),
                                              (30, 0))])
    v, _ = _groups(ap, units, cache)
    g = v.group_of()
    assert g[0] != g[1]


def test_8_a_light_object_inside_an_outline_rides_it(tmp_path):
    ap, units, _w, cache = _scene(tmp_path, [("bld", [BLD], (), (0, 0)),
                                             ("lamp", [], [(0.0, 12.0, 0.0)], (5, 5)),
                                             ("far", [], [(0.0, 12.0, 0.0)], (60, 60))])
    v, _ = _groups(ap, units, cache)
    assert v.riders == (("dsf:obj1", int(v.group_of()[0])),)


def test_9_draped_hidden_and_empty_objects_are_no_node(tmp_path):
    (tmp_path / "empty.obj").write_text("I\n800\nOBJ\n\nPOINT_COUNTS 0 0 0 0\n",
                                        encoding="utf-8", newline="\n")
    ap, units, _w, cache = _scene(tmp_path, [("a", [BLD], (), (0, 0)),
                                             ("b", [BLD], (), (12, 0))])
    rows = ap.dsf_objects + (DsfObject("dsf:obj9", "empty.obj", ap.dsf_objects[0].xy, 0.0,
                                       None, False, None, 0.0, str(tmp_path / "empty.obj"),
                                       "OBJECT"),)
    ap = types.SimpleNamespace(**{**vars(ap), "dsf_objects": rows})
    v, _ = _groups(ap, units, cache)
    g = v.group_of()
    assert g[0] != g[1]


def test_the_outline_is_the_groups_plan(tmp_path):
    ap, units, _w, cache = _scene(tmp_path, [("bld", [BLD], (), (0, 0))])
    v, _ = _groups(ap, units, cache)
    poly = v.outline.polygon(int(v.group_of()[0]))
    assert 100.0 <= poly.area <= 150.0


# RULINGS 2026-12-14c as narrowed by the owner 2026-12-14T23:22Z: a long
# elevated deck joins the groups it meets, but a SPAN (a long free run
# between two buildings, a people mover's) is a group of its own
GUIDEWAY = (8.0, 192.0, 8.0, 9.0, -15.0, 5.0)        # 184 m x 20 m, 8 m up
BIG = (0.0, 40.0, 0.0, 10.0, -40.0, 0.0)             # 40 x 40 m: a building


@pytest.mark.parametrize("kind", ["flag", "signature", None])
def test_a_people_mover_deck_does_not_join_two_buildings(tmp_path, kind):
    """The author's hard-deck object spanning 150 m between two buildings
    cuts; a building the signature pass found a deck plate in is a building
    and joins (outline_decks doc)."""
    ap, units, _w, cache = _scene(tmp_path, [("a", [BIG], (), (0, 0)),
                                             ("b", [BIG], (), (190, 0)),
                                             ("apm", [GUIDEWAY], (), (0, 0))],
                                  parted={"a", "b"}, decks={"apm"} if kind else (),
                                  kind=kind or "flag")
    v, _ = _groups(ap, units, cache)
    g = v.group_of()
    assert (g[0] != g[1]) is (kind == "flag")


def test_a_deck_meeting_one_building_rides_it(tmp_path):
    ap, units, _w, cache = _scene(tmp_path, [("a", [BLD], (), (0, 0)),
                                             ("apm", [GUIDEWAY], (), (0, 0))],
                                  decks={"apm"})
    v, _ = _groups(ap, units, cache)
    assert _same(v, 0, 1)


@pytest.mark.parametrize("b_at, deck", [
    (60.0, (30.0, 70.0, 8.0, 9.0, -15.0, 5.0)),      # a platform: free run 20 m < 30 m
    (80.0, (0.0, 85.0, 8.0, 9.0, -15.0, 5.0)),       # free run 40 m, not over its 40 m stretch
])
def test_a_platform_between_two_buildings_joins_them(tmp_path, b_at, deck):
    """No span: the deck joins every group it meets (the owner: the station
    is part of the main terminal group)."""
    ap, units, _w, cache = _scene(tmp_path, [("a", [BIG], (), (0, 0)),
                                             ("b", [BIG], (), (b_at, 0)),
                                             ("apm", [deck], (), (0, 0))],
                                  decks={"apm"})
    v, _ = _groups(ap, units, cache)
    assert _same(v, 0, 1) and _same(v, 0, 2)


def test_a_deck_between_two_small_groups_joins_them(tmp_path):
    """Only groups passing the building test bound a span."""
    ap, units, _w, cache = _scene(tmp_path, [("a", [BLD], (), (0, 0)),
                                             ("b", [BLD], (), (190, 0)),
                                             ("apm", [GUIDEWAY], (), (0, 0))],
                                  decks={"apm"})
    v, _ = _groups(ap, units, cache)
    assert _same(v, 0, 1)


def test_a_span_keeps_its_supports(tmp_path):
    """A post under the span's free run, meeting nothing else, is the
    span's; the span is neither building's."""
    post = (99.0, 101.0, 0.0, 8.0, -6.0, -4.0)
    ap, units, _w, cache = _scene(tmp_path, [("a", [BIG], (), (0, 0)),
                                             ("b", [BIG], (), (190, 0)),
                                             ("apm", [GUIDEWAY], (), (0, 0)),
                                             ("post", [post], (), (0, 0))],
                                  decks={"apm"})
    v, _ = _groups(ap, units, cache)
    g = v.group_of()
    assert _same(v, 2, 3) and g[2] != g[0] and g[2] != g[1] and g[0] != g[1]


def _cells(out, gid):
    r0, c0, m = out.mask(gid)
    r, c = np.nonzero(m)
    return set(zip((r + r0).tolist(), (c + c0).tolist(), strict=True))


def test_4_each_split_piece_keeps_its_mask(tmp_path):
    # spec pack-pads-beyond-gate-20261215 S1: masks_of kept labels > 0 and
    # the split numbers its pieces from -1, so every piece lost its outline
    ap, units, _w, cache = _linked(tmp_path, 60.0, 5.0)
    v, _verdicts = _groups(ap, units, cache, split=True)
    g = v.group_of()
    out = v.outline
    assert g[0] in out.masks and g[2] in out.masks
    parent = next(iter(out.unsplit[2]))
    whole = _cells(_dc.replace(out, masks=out.unsplit[2]), parent)
    a, b = _cells(out, g[0]), _cells(out, g[2])
    assert a and b and not (a & b)
    assert (a | b) < whole                   # the parent less the cut cells
    assert out.area[g[0]] > 0 and out.area[g[2]] > 0
    # the cut link is a group of its own with no outline: no pad on it
    assert g[1] not in (g[0], g[2]) and g[1] not in out.masks


def test_a_sunk_link_is_a_trench_and_keeps_its_buildings_one_group(tmp_path):
    # owner RULINGS 2026-12-12m (1)/(2), 2026-12-15T13:15Z: a link whose
    # level hangs a storey under our ground is a trench shell, dropped
    # before the terrain is shaped: it cuts nothing (the station stays with
    # its terminal) and its cells leave the outline
    a = (0.0, 40.0, 0.0, 10.0, -40.0, 0.0)
    link = (40.0, 100.0, -10.0, -1.0, -25.0, -15.0)
    b = (100.0, 140.0, 0.0, 10.0, -40.0, 0.0)
    ap, units, _w, cache = _scene(tmp_path, [("a", [a], (), (0, 0)), ("link", [link], (), (0, 0)),
                                             ("b", [b], (), (0, 0))],
                                  lambda x, y: np.where(x > 70.0, 5.0, 0.0))
    v, verdicts = _groups(ap, units, cache, split=True)
    g = v.group_of()
    assert _same(v, 0, 2) and g[1] == g[0] and not verdicts
    out = v.outline
    whole = _cells(_dc.replace(out, masks=out.unsplit[2]), next(iter(out.unsplit[2])))
    assert _cells(out, g[0]) < whole           # the trench's cells left the outline


def _short(box, n=3):
    """``box`` authored in ``n`` pieces along x (2 cm apart: no shared
    vertex), each under a link's min gap: no piece is a girder
    (``outline_track``), so the link test reads it."""
    x = np.linspace(box[0], box[1], n + 1)
    return [(float(a), float(b) - 0.02, *box[2:]) for a, b in zip(x[:-1], x[1:], strict=True)]


def _carried(tmp_path, link, foot_y, top_y):
    """Two 40 x 40 m buildings 60 m apart, our ground under the second 5 m
    higher (a storey apart), joined by ``link`` (a box ``(x0, x1, y0, y1,
    z0, z1)``) standing on 1 x 1 m feet down to ``foot_y`` every 5 m in two
    rows: the pack's level under the link is its feet's (pads review
    2026-12-15 §4 stage 1 (1))."""
    a = (0.0, 40.0, 0.0, 10.0, -40.0, 0.0)
    b = (100.0, 140.0, 0.0, 10.0, -40.0, 0.0)
    feet = [(x, x + 1.0, foot_y, top_y, z, z + 1.0)
            for x in np.arange(45.0, 96.0, 5.0) for z in (-8.0, -3.0)]
    return _scene(tmp_path, [("a", [a], (), (0, 0)), ("link", [*_short(link), *feet], (), (0, 0)),
                             ("b", [b], (), (0, 0))],
                  lambda x, y: np.where(x > 70.0, 5.0, 0.0))


def _unsupported(airport, v, law):
    """``v`` split again with the link test blind to what carries a link
    (the rule before the review): which links read sunk then."""
    out = _dc.replace(v.outline, support=())
    if out.split:
        g0, r0, m0, a0 = out.unsplit
        v = _dc.replace(v, gids=g0, riders=r0)
        out = _dc.replace(out, masks=m0, area=a0, links=(), split=False, unsplit=())
    w, _verdicts = og.split_links(airport, _dc.replace(v, outline=out), law)
    return [q for _g, q in w.outline.links]


def test_a_deck_carried_on_piers_over_its_zero_is_no_trench(tmp_path):
    # the OMDB viaduct: its piers hang 10 m under its zero (its lowest
    # bottom reads sunk), its plate 12.5 m over it (elevated_deck, plate
    # over a storey): it stands over our ground and cuts by the storey
    law = Law.load()
    ap, units, _w, cache = _carried(tmp_path, (40.0, 100.0, 2.0, 12.5, -10.0, -1.0), -10.0, 2.0)
    v, verdicts = _groups(ap, units, cache, law, split=True)
    g = v.group_of()
    assert len({g[0], g[1], g[max(g)]}) == 3 and len(verdicts) == 1
    q = next(q for _g, q in v.outline.links if q.split)
    assert q.need > 3.0 and q.body_m2[2] > q.body_m2[0] / 2 and not q.sunk
    assert any(q.sunk for q in _unsupported(ap, v, law))   # the old rule joined it


def test_a_raised_walkway_is_no_trench(tmp_path):
    # the KATL walkway: its bottom 6.7 m over its zero, its posts 4 m under
    law = Law.load()
    ap, units, _w, cache = _carried(tmp_path, (40.0, 100.0, 6.7, 9.0, -10.0, -1.0), -4.0, 6.7)
    v, verdicts = _groups(ap, units, cache, law, split=True)
    g = v.group_of()
    assert len({g[0], g[1], g[max(g)]}) == 3 and len(verdicts) == 1
    q = next(q for _g, q in v.outline.links if q.split)
    assert q.body_m2[1] > q.body_m2[0] / 2 and not q.sunk
    assert any(q.sunk for q in _unsupported(ap, v, law))


def test_a_trench_whose_floor_reads_as_a_deck_is_still_a_trench(tmp_path):
    # the LGAV Trench_08 shape: its floor slab reads as a deck on its posts,
    # the plate within a storey of its zero: not carried, the link is sunk
    law = Law.load()
    ap, units, _w, cache = _carried(tmp_path, (40.0, 100.0, -1.0, 1.0, -10.0, -1.0), -8.0, -1.0)
    v, verdicts = _groups(ap, units, cache, law, split=True)
    g = v.group_of()
    assert _same(v, 0, max(g)) and not verdicts
    assert any(q.sunk for _g, q in v.outline.links)
    out = v.outline
    whole = _cells(_dc.replace(out, masks=out.unsplit[2]), next(iter(out.unsplit[2])))
    assert _cells(out, g[0]) < whole           # the trench's cells left the outline


def test_a_link_at_grade_is_no_trench_on_a_high_airport(tmp_path):
    # a need is our ground (MSL) less a level in the pack's own frame: on an
    # airport 300 m up every need reads ~300.  A link at its buildings'
    # level is no trench (KATL g0 / g4226 read sunk under the absolute test):
    # the buildings join within a storey and the link keeps its cells
    a = (0.0, 40.0, 0.0, 10.0, -40.0, 0.0)
    link = (40.0, 100.0, 0.0, 3.0, -10.0, -1.0)
    b = (100.0, 140.0, 0.0, 10.0, -40.0, 0.0)
    ap, units, _w, cache = _scene(tmp_path, [("a", [a], (), (0, 0)), ("link", [link], (), (0, 0)),
                                             ("b", [b], (), (0, 0))],
                                  lambda x, y: 300.0 + 0.0 * x)
    v, verdicts = _groups(ap, units, cache, split=True)
    assert _same(v, 0, 2) and _same(v, 0, 1) and not verdicts
    assert not any(q.sunk for _g, q in v.outline.links)
    assert all(q.need > 290.0 for _g, q in v.outline.links)


def test_a_line_hanging_under_its_ground_rides_its_group(tmp_path):
    # a fence stands on its ground; a line hanging 8 m under its zero (a
    # sunk station's platform edge) is a member of the group it stands in
    slab = (2.0, 8.0, -8.0, -7.5, -5.05, -4.95)
    ap, units, _w, cache = _scene(tmp_path, [("a", [BLD], (), (0, 0)),
                                             ("slab", [slab], (), (0, 0))])
    v, _ = _groups(ap, units, cache)
    g = v.group_of()
    assert g[1] != FREE and g[0] == g[1]


def _yard(tmp_path, base, on_zero=()):
    """Two sheds ``base`` over their file's zero, a sheet fence of their own
    model (one anchor) at the same foot between them."""
    sheds = [(0.0, 20.0, base, 8.0, -20.0, 0.0), (60.0, 80.0, base, 8.0, -20.0, 0.0)]
    fence = (0.0, 80.0, base, base + 3.0, -10.05, -9.95)
    ap, units, _w, cache = _scene(tmp_path, [("fence", [fence, *on_zero], (), (0, 0)),
                                             ("sheds", sheds, (), (0, 0))])
    return _groups(ap, units, cache)[0].group_of()


def test_a_models_fence_under_a_zero_set_over_its_ground_is_a_fence(tmp_path):
    # HECA 30.1210,31.4181: a converted model's zero stood 2 m over its
    # ground, and its yard fence, read as hanging, made one group of every
    # shed over 1.1 km at the first hangar's level (road -20325 stepped 8 m)
    g = _yard(tmp_path, -2.05)
    assert g[0] == FREE and g[1] != g[2]


@pytest.mark.parametrize("base, on_zero", [
    (-8.0, ()),                                              # a storey and more: a pit
    (-2.05, [(100.0, 160.0, 0.0, 8.0, -20.0, 0.0)])])        # most of it stands at the zero
def test_a_line_under_the_ground_of_its_model_still_hangs(tmp_path, base, on_zero):
    assert _yard(tmp_path, base, on_zero)[0] != FREE


def test_a_line_hanging_beyond_its_files_body_rides_its_files_group(tmp_path):
    # owner 2026-12-15T13:15Z: the station's pad takes its platforms -- a
    # platform slab hanging 8 m under the zero OUTSIDE the hall's cells is in
    # the hall's group, never a group of its own
    far = (0.0, 30.0, -8.0, -7.5, -25.05, -24.95)
    ap, units, _w, cache = _scene(tmp_path, [("hall", [BLD, far], (), (0, 0))])
    v, _ = _groups(ap, units, cache)
    g = v.group_of()
    assert g[1] != FREE and g[0] == g[1]
    assert v.kind[1] != SHEET                  # a line, read as thin: it keeps its floor


def test_a_hanging_line_no_group_takes_is_free(tmp_path):
    far = (0.0, 30.0, -8.0, -7.5, -60.05, -59.95)
    ap, units, _w, cache = _scene(tmp_path, [("a", [BLD], (), (0, 0)), ("slab", [far], (), (0, 0))])
    v, _ = _groups(ap, units, cache)
    assert v.group_of()[1] == FREE


# ── GUIDEWAY SPANS (spec guideway-recognition-20261217 §2, §3 A/B/F; owner
# 2026-12-17T15:38Z "they can only be elevated by a line of piers, and
# their narrow width should be a strong clue") ──────────────────────────

STA_A = (0.0, 40.0, 0.0, 10.0, -40.0, 0.0)
STA_B = (100.0, 140.0, 0.0, 10.0, -40.0, 0.0)


def _stations(tmp_path, track, step_m):
    """Two 40 x 40 m stations 60 m apart, our ground under the second
    ``step_m`` higher; ``track`` the files ``(name, boxes)`` between them,
    each at the stations' anchor (one model split over several files)."""
    objs = [("a", [STA_A], (), (0, 0)), *((n, b, (), (0, 0)) for n, b in track),
            ("b", [STA_B], (), (0, 0))]
    return _scene(tmp_path, objs, lambda x, y: np.where(x > 70.0, step_m, 0.0))


def _piers(y0, y1):
    return [(x, x + 1.0, y0, y1, -21.0, -20.0) for x in np.arange(45.0, 96.0, 10.0)]


def _split(tmp_path, track, step_m):
    ap, units, _w, cache = _stations(tmp_path, track, step_m)
    v, verdicts = _groups(ap, units, cache, split=True)
    g = v.group_of()
    return v, verdicts, g, [q for _g, q in v.outline.links]


def test_a_guideway_on_piers_cuts_between_stations_a_metre_apart(tmp_path):
    # the KPHX SkyTrain shape: the track split over three files at one
    # anchor, its deck clear over the ground on a line of piers whose feet
    # reach 15 m under the ground (the pack's own level there reads a
    # trench).  Two stations a metre apart join by the storey rule; a
    # guideway span never joins two groups (12-14d): cut
    track = [("deck", _short((40.0, 100.0, 9.0, 10.0, -22.0, -18.0))),
             ("beam", _short((40.0, 100.0, 8.0, 9.0, -21.0, -19.0))),
             ("piers", _piers(-15.0, 8.0))]
    v, verdicts, g, links = _split(tmp_path, track, 1.0)
    assert len(verdicts) == 1 and verdicts[0].guideway and not verdicts[0].solid
    q = next(q for q in links if q.split)
    assert q.guideway and not q.sunk and abs(q.dz) < 3.0
    assert q.need - min(q.need_a, q.need_b) > 3.0        # its level reads a trench
    assert q.column[3] >= 2 and q.column[2] <= 0.2       # a line of piers, open under
    assert g[0] != g[max(g)]


def test_a_guideway_anchored_west_of_the_drawn_grid_is_still_read(tmp_path):
    # #2445 (SPJC): every file of the scene anchored 200 m west of its
    # geometry, off the drawn grid -- the anchors' cells under -2 wrapped in
    # the cell key and read their ground 4e9 m away (NaN): the same span
    # reads the same guideway
    shift = 200.0

    def moved(boxes):
        return [(x0 + shift, x1 + shift, *rest) for x0, x1, *rest in boxes]
    objs = [("a", moved([STA_A]), (), (-shift, 0)),
            ("deck", moved([(40.0, 100.0, 9.0, 10.0, -22.0, -18.0)]), (), (-shift, 0)),
            ("piers", moved(_piers(-15.0, 8.0)), (), (-shift, 0)),
            ("b", moved([STA_B]), (), (-shift, 0))]
    # the DEM reads nothing far off the airport (NaN), as the production one
    ap, units, _w, cache = _scene(tmp_path, objs, lambda x, y: np.where(
        np.abs(x) > 1e5, np.nan, np.where(x > 70.0, 1.0, 0.0)))
    v, verdicts = _groups(ap, units, cache, split=True)
    assert len(verdicts) == 1 and verdicts[0].guideway


def test_the_same_track_at_grade_is_no_guideway(tmp_path):
    # §3 rule B / owner call 3: a track on the ground is no guideway; within
    # a storey its stations stay one group
    track = [("deck", [(40.0, 100.0, 0.0, 1.0, -22.0, -18.0)])]
    v, verdicts, g, links = _split(tmp_path, track, 1.0)
    assert not verdicts and not any(q.guideway for q in links)
    assert g[0] == g[max(g)]


def test_a_wall_standing_between_two_cores_a_storey_apart_cuts(tmp_path):
    # the KPHX taxiway bridge wing wall (REG206): its foot hangs under our
    # ground (the pack's level reads a trench) but it stands 9 m over the
    # ground: no trench, the storey rule cuts it; no guideway (no piers).  The
    # file holds a floor too, so it is no wall file (``outline_walls``)
    track = [("wall", [(40.0, 100.0, -10.0, 9.0, -21.0, -17.0),
                       (60.0, 70.0, 0.0, 1.0, -22.0, -16.0)])]
    v, verdicts, g, links = _split(tmp_path, track, 5.0)
    q = next(q for q in links if q.gap_m > 30.0)
    assert q.split and not q.sunk and not q.guideway and q.column[1] > 0.5
    assert len(verdicts) == 1 and not verdicts[0].guideway


def test_a_pierless_high_link_keeps_the_storey_rule(tmp_path):
    # OMDB REG26 (d_6): a link clear over the ground with no support at all
    # is no guideway: within a storey its buildings join
    track = [("deck", [(40.0, 100.0, 10.0, 11.0, -22.0, -18.0)])]
    v, verdicts, g, links = _split(tmp_path, track, 1.0)
    assert not verdicts and not any(q.guideway for q in links)
    assert g[0] == g[max(g)]


def test_a_sky_bridge_on_walls_keeps_the_storey_rule(tmp_path):
    # KPHX REG212 (the T4 sky bridge, supports 0.37): a span whose supports
    # cover more than [bridge] deck_pier_footprint_max of it is no guideway
    walls = [(x, x + 6.0, 0.0, 8.0, -22.0, -18.0) for x in (45.0, 60.0, 75.0, 88.0)]
    track = [("deck", [(40.0, 100.0, 8.0, 9.0, -22.0, -18.0)]), ("walls", walls)]
    v, verdicts, g, links = _split(tmp_path, track, 1.0)
    q = next(q for q in links if q.gap_m > 30.0)
    assert not q.guideway and q.column[2] > 0.2
    assert not verdicts and g[0] == g[max(g)]


def test_a_wide_bridge_deck_is_a_building_core(tmp_path):
    # §3 F: a taxiway bridge (30 m wide, wing walls) fails NARROW: it is a
    # core of its own, abutting both stations at one level -- no link, no
    # guideway, one group
    deck = (40.0, 100.0, 6.0, 7.0, -36.0, -4.0)
    wings = [(40.0, 100.0, 0.0, 6.0, -36.0, -35.0), (40.0, 100.0, 0.0, 6.0, -5.0, -4.0)]
    v, verdicts, g, links = _split(tmp_path, [("bridge", [deck, *wings])], 0.0)
    assert not verdicts and not any(q.guideway for q in links)
    assert g[0] == g[max(g)]


# ── GUIDEWAY RUNS AND LINE NODES (guideway misses spec 2026-12-17 rules H,
# I; RULINGS 2026-12-17b (3) "touches down", 12-17a AMENDED (7)) ──────────

def _line(tmp_path, objs, step_m=1.0, at_x=150.0):
    """``objs`` ``(name, boxes)`` at one anchor; our ground ``step_m``
    higher east of ``at_x``; split."""
    ap, units, _w, cache = _scene(tmp_path, [(n, b, (), (0, 0)) for n, b in objs],
                                  lambda x, y: np.where(x > at_x, step_m, 0.0))
    v, verdicts = _groups(ap, units, cache, split=True)
    return v, verdicts, v.group_of(), [q for _g, q in v.outline.links]


def _pier_row(x0, x1, z=-21.0):
    return [(x, x + 1.0, -15.0, 8.0, z, z + 1.0) for x in np.arange(x0, x1, 10.0)]


def test_h_a_track_touching_down_between_two_runs_cuts(tmp_path):
    # CYVR REG411: the track lands on an at-grade stretch longer than the
    # min gap between two elevated runs; read whole its supports cover
    # more than deck_pier_footprint_max, read per run it is a guideway
    sta_b = (200.0, 240.0, 0.0, 10.0, -40.0, 0.0)
    objs = [("a", [STA_A]), ("deck", _short((40.0, 85.0, 9.0, 10.0, -22.0, -18.0))
                             + _short((120.0, 200.0, 9.0, 10.0, -22.0, -18.0), 4)),
            ("grade", [(84.0, 121.0, 0.0, 10.0, -22.0, -18.0), (84.0, 121.0, 0.0, 0.1, -20.0,
                                                                -19.0)]),
            ("piers", _pier_row(45.0, 85.0) + _pier_row(125.0, 200.0)), ("b", [sta_b])]
    v, verdicts, g, links = _line(tmp_path, objs)
    q = next(q for q in links if q.gap_m > 30.0)
    assert q.column[2] > 0.2                          # whole: not open under
    assert any(run[4] for run in q.column[5])         # a guideway run
    assert q.guideway and q.split and not q.sunk
    assert len(verdicts) == 1 and verdicts[0].guideway


def test_h_a_region_all_ground_stretch_is_no_guideway(tmp_path):
    # rule H: a track at grade end to end is one ground stretch, no run
    track = [("deck", [(40.0, 100.0, 0.0, 1.0, -22.0, -18.0)])]
    v, verdicts, g, links = _split(tmp_path, track, 1.0)
    q = next(q for q in links if q.gap_m > 30.0)
    assert not any(run[4] for run in q.column[5]) and not q.guideway
    assert not verdicts and g[0] == g[max(g)]


def test_h_a_short_run_keeps_the_whole_region_reading():
    # the OR: a region with no ground stretch is read whole (KLAX REG140,
    # KATL REG93, KDFW REG216 keep their verdicts)
    from auto_patch_v2.airport import outline_links as ol
    r = ol.link_rules(Law.load())
    assert ol._guideway((24, 0.0, 0.05, 2, 8.0, ()), r)
    assert not ol._guideway((60, 0.0, 0.4, 2, 8.0, ()), r)
    assert ol._guideway((60, 0.0, 0.4, 2, 8.0, ((40.0, 3, 0.05, 30, True),)), r)


def test_i_a_core_on_piers_between_two_spans_is_a_line_node(tmp_path):
    # KPHX g48491/g48490: a wide track stretch on piers between two cut
    # guideway spans is a LINE NODE: its own group, no outline, a
    # line_node verdict (seated at its authored zero, never a root)
    node = [(100.0, 190.0, 9.0, 10.0, -32.0, -10.0)]
    node_piers = [(x, x + 1.0, -15.0, 8.0, -21.0, -20.0) for x in np.arange(105.0, 190.0, 15.0)]
    sta_b = (250.0, 290.0, 0.0, 10.0, -40.0, 0.0)
    objs = [("a", [STA_A]), ("deck", [(40.0, 100.0, 9.0, 10.0, -22.0, -18.0),
                                      (190.0, 250.0, 9.0, 10.0, -22.0, -18.0)]),
            ("node", node), ("piers", _pier_row(45.0, 100.0) + node_piers
                             + _pier_row(195.0, 250.0)), ("b", [sta_b])]
    v, verdicts, g, links = _line(tmp_path, objs, at_x=220.0)
    spans = [x for x in verdicts if x.guideway]
    nodes = [x for x in verdicts if x.line_node]
    assert len(spans) == 2 and len(nodes) == 1
    from auto_patch_v2.airport.pier_line import guideway_members
    plan = types.SimpleNamespace(connectors=verdicts)
    members = guideway_members(plan)
    assert set(nodes[0].pids) <= members and set(spans[0].pids) <= members
    g_node = int(nodes[0].resource.split(":g")[1])
    assert g_node not in v.outline.masks                                # no outline, no pad


def test_i_a_terminus_on_piers_met_by_one_span_is_no_line_node(tmp_path):
    # master 2026-12-18, mechanism refinement of decision (a): a core on
    # piers met by ONE guideway span (a building met by one sky bridge
    # passes every other rule-I test) is no line node: it keeps its outline
    node = [(100.0, 190.0, 9.0, 10.0, -32.0, -10.0)]
    node_piers = [(x, x + 1.0, -15.0, 8.0, -21.0, -20.0) for x in np.arange(105.0, 190.0, 15.0)]
    objs = [("a", [STA_A]), ("deck", [(40.0, 100.0, 9.0, 10.0, -22.0, -18.0)]),
            ("node", node), ("piers", _pier_row(45.0, 100.0) + node_piers)]
    v, verdicts, g, links = _line(tmp_path, objs, at_x=150.0)
    assert len([x for x in verdicts if x.guideway]) == 1
    assert not any(x.line_node for x in verdicts)


def test_i_a_core_on_piers_beside_a_building_is_no_line_node(tmp_path):
    # rule I (4): within the min gap of a building it is that building's
    # stub, not a piece of the line
    node = [(100.0, 190.0, 9.0, 10.0, -32.0, -10.0)]
    node_piers = [(x, x + 1.0, -15.0, 8.0, -21.0, -20.0) for x in np.arange(105.0, 190.0, 15.0)]
    sta_b = (250.0, 290.0, 0.0, 10.0, -40.0, 0.0)
    shed = (120.0, 160.0, 0.0, 10.0, -80.0, -45.0)     # 13 m off the node ...
    walk = (138.0, 142.0, 9.0, 10.0, -45.0, -32.0)     # ... a walkway to it
    objs = [("a", [STA_A]), ("deck", [(40.0, 100.0, 9.0, 10.0, -22.0, -18.0),
                                      (190.0, 250.0, 9.0, 10.0, -22.0, -18.0)]),
            ("node", node), ("piers", _pier_row(45.0, 100.0) + node_piers
                             + _pier_row(195.0, 250.0)), ("b", [sta_b]), ("shed", [shed]),
            ("walk", [walk])]
    v, verdicts, g, links = _line(tmp_path, objs, at_x=220.0)
    assert not any(x.line_node for x in verdicts)


def _walled(tmp_path, base=0.0):
    """Two buildings 30 m apart with a 2 m thick, 4 m tall wall of a
    line-shaped file between them (``Part.line``), standing on its ground
    on its own feet (``base`` 0) or held up ``base`` m off it."""
    wall = (10.0, 40.0, base, base + 4.0, -6.0, -4.0)
    ap, units, _w, cache = _scene(tmp_path, [("a", [BLD], (), (0, 0)),
                                             ("b", [BLD], (), (40, 0)),
                                             ("wall", [wall], (), (0, 0))])
    u = units[2]
    m = u.members[0]
    ps = tuple(_dc.replace(p, line=True, feet=((p.lat, p.lon, 0.0),)) for p in m.parts)
    units = (*units[:2], _dc.replace(u, members=(_dc.replace(m, parts=ps),)))
    return _groups(ap, units, cache)[0]


def test_a_standing_wall_joins_no_buildings_in_the_labels(tmp_path):
    """RULINGS 2026-12-18b (3): "a wall or fence does not count as
    connecting two buildings into one group" -- in the outline labels as in
    the merge (``group_identity._links``): a line part standing on its own
    ground draws no body however thick its component (it rides a group);
    one held up off its ground is a body of its model."""
    v = _walled(tmp_path)
    g = v.group_of()
    assert g[0] != g[1] and g[2] != FREE          # it rides a group, joins none
    # master ruling 2026-12-18 (c): a wall of a building's own file still
    # gives its plan to that building's outline (so its pad and collar)
    wall = (10.0, 40.0, 0.0, 4.0, -6.0, -4.0)
    ap, units, w, cache = _scene(tmp_path, [("a", [BLD, wall], (), (0, 0)),
                                            ("b", [BLD], (), (40, 0))])
    m = units[0].members[0]
    ps = tuple(_dc.replace(p, line=True, feet=((p.lat, p.lon, 0.0),)) if w[p.pid][1] == 1
               else p for p in m.parts)
    units = (_dc.replace(units[0], members=(_dc.replace(m, parts=ps),)), *units[1:])
    v = _groups(ap, units, cache)[0]
    ga, gb = (v.group_of()[next(p for p, (nm, k) in w.items() if nm == x and k == 0)]
              for x in ("a", "b"))
    assert ga != gb and v.outline.mask(ga)[2].sum() > v.outline.mask(gb)[2].sum()
    v = _walled(tmp_path, base=6.0)
    assert v.group_of()[2] != FREE


@pytest.mark.parametrize("verdict", ["flat_assumed", "follows_terrain"])
def test_a_level_built_packs_piers_reach_the_ground_they_were_drawn_on(tmp_path, verdict):
    # owner RULINGS 2026-12-04c ("the pack expects level ground, but we have
    # a slope"; HECA, issue #2447): the pack stood its piers on its anchor's
    # zero; our ground under the track lies 15 m lower than under the
    # stations, so on our ground every pier floats.  A pack built for a
    # level airport (``flat_assumed``) reads them on the ground it drew them
    # on: a line of piers, a guideway, cut; a pack that follows the terrain
    # does not (its piers would have followed the slope)
    from auto_patch_v2.model.airport import FlatPackVerdict
    track = [("deck", _short((40.0, 100.0, 9.0, 10.0, -22.0, -18.0))),
             ("piers", _piers(0.0, 9.0))]
    objs = [("a", [STA_A], (), (0, 0)), *((n, b, (), (0, 0)) for n, b in track),
            ("b", [STA_B], (), (0, 0))]
    ap, units, _w, cache = _scene(tmp_path, objs,
                                  lambda x, y: np.where((x > 42.0) & (x < 98.0), -15.0, 0.0))
    ap.flat_pack = FlatPackVerdict(verdict, "seats", 0.95, 0.0, 15.0, {})
    v, verdicts = _groups(ap, units, cache, split=True)
    links = [q for _g, q in v.outline.links]
    if verdict == "flat_assumed":
        assert len(verdicts) == 1 and verdicts[0].guideway and not verdicts[0].solid
        q = next(q for q in links if q.split)
        assert q.column[3] >= 2 and q.column[2] <= 0.2       # a line of piers, open under
    else:
        assert not any(q.guideway for q in links)
        assert all(q.column[3] == 0 for q in links if q.column)   # every pier floats


# ── A WALL AND A TRACK JOIN NO GROUPS (owner 2026-12-19T03:17:41Z: "The wall
# should mark the trench edge, and the rail ... not to let it tie objects
# together"; ``outline_walls``, ``outline_track``) ────────────────────────────

def _scene_groups(tmp_path, objs, parted=None, step_m=0.0, at_x=70.0, own=()):
    """``name -> the groups of its parts`` and the verdicts of ``objs``
    ``(name, boxes)`` at one anchor, split, our ground ``step_m`` higher
    east of ``at_x``; ``own``: the objects at an anchor of their own."""
    objs = [(n, [(b[0] - 5.0, b[1] - 5.0, *b[2:]) for b in bs], (), (5.0, 0)) if n in own
            else (n, bs, (), (0, 0)) for n, bs in objs]
    ap, units, w, cache = _scene(tmp_path, objs,
                                 lambda x, y: np.where(x > at_x, step_m, 0.0), parted)
    v, verdicts = _groups(ap, units, cache, split=True)
    g, out = v.group_of(), {}
    for p, (n, k) in w.items():
        out.setdefault(n, {})[k] = g[p]
    return v, verdicts, out


#: a taxiway bridge over a trench, 60 m east of STA_A: a slab on two abutments
BRIDGE = [(100.0, 140.0, 0.0, 1.0, -60.0, 20.0), (100.0, 102.0, -7.0, 0.0, -60.0, 20.0),
          (138.0, 140.0, -7.0, 0.0, -60.0, 20.0)]


def _wall_run(x0, x1, z, n, thick=2.2):
    """``n`` side walls end to end along x (2 cm apart), each a solid slab
    7 m tall."""
    return [(a, a + (x1 - x0) / n - 0.02, -7.0, 0.0, z, z + thick)
            for a in np.linspace(x0, x1, n, endpoint=False).tolist()]


@pytest.mark.parametrize("in_partition", [True, False])
def test_a_side_wall_touching_a_bridge_and_a_building_joins_neither(tmp_path, in_partition):
    """The trench's side walls run from the terminal to the taxiway bridge
    (a solid slab, too thick and tall for a fence): each is a wall, and a
    wall the partition keeps no part of (placed many times) is one too."""
    objs = [("term", [STA_A]), ("bridge", BRIDGE), ("walls", _wall_run(39.0, 101.0, -12.0, 4))]
    _v, verdicts, g = _scene_groups(tmp_path, objs,
                                    None if in_partition else ("term", "bridge"), own=("walls",))
    assert len(set(g["bridge"].values())) == 1 and not verdicts
    assert g["term"][0] != g["bridge"][0]
    if in_partition:
        w = g["walls"]
        assert w[0] == g["term"][0] and w[3] == g["bridge"][0]      # each rides what it touches
        assert w[1] == w[2] and w[1] not in (w[0], w[3])            # between: joins neither


def test_the_facade_panels_of_one_model_hold_its_pieces(tmp_path):
    """A building exported one file per texture: the file of its facade panels
    is all standing slabs, yet a piece of its model, and one model's touching
    pieces never part (RULINGS 2026-12-18b (3)); no other model joins them."""
    objs = [("floors", [STA_A, (100.0, 140.0, 0.0, 10.0, -40.0, 0.0)]),
            ("facade", _wall_run(39.0, 101.0, -12.0, 4)),
            ("next", [(60.0, 80.0, 0.0, 10.0, -9.0, 20.0)])]
    _v, _verdicts, g = _scene_groups(tmp_path, objs, own=("next",))
    assert len({*g["floors"].values(), *g["facade"].values()}) == 1
    assert g["next"][0] != g["floors"][0]


@pytest.mark.parametrize("off", [0.05, 0.15, 0.5])
def test_a_raised_sign_on_its_models_panel_stays_with_the_building(tmp_path, off):
    """Raised signs on the facade panel of their own model, so near the
    building behind it that one link-grid cell holds both (the raster shows
    one group a cell; ``off`` shifts them on the grid): the panel holds them to the
    building, and another model's sign on the same panel to nothing."""
    def sign(x):
        return (x, x + 1.0, 3.6, 5.3, -off - 0.8, -off - 0.75)
    objs = [("floors", [(0.0, 40.0, 0.0, 10.0, -off, 40.0)]),
            ("facade", _wall_run(0.0, 40.0, -off - 0.7, 1, thick=0.7)),
            *((f"sign{x}", [sign(float(x))]) for x in (5, 15, 25)), ("other", [sign(33.0)])]
    _v, _verdicts, g = _scene_groups(tmp_path, objs, own=("other",))
    assert {g[n][0] for n in ("floors", "facade", "sign5", "sign15", "sign25")} == {g["floors"][0]}
    assert g["other"][0] != g["floors"][0]


def test_a_groups_own_retaining_wall_stays_in_it(tmp_path):
    """RULINGS 2026-12-15a: a wall run that meets one group is that group's,
    to its last wall, and its plan is in the group's outline."""
    objs = [("term", [STA_A]), ("walls", _wall_run(39.0, 101.0, -12.0, 4))]
    v, _verdicts, g = _scene_groups(tmp_path, objs)
    assert set(g["walls"].values()) == {g["term"][0]}
    alone, _x, h = _scene_groups(tmp_path, objs[:1])
    assert v.outline.mask(g["term"][0])[2].sum() > alone.outline.mask(h["term"][0])[2].sum()


def test_a_building_with_long_walls_is_still_a_building(tmp_path):
    """A file that holds more than walls is drawn: its long wall joins the
    building it reaches."""
    objs = [("term", [STA_A, *_wall_run(39.0, 101.0, -12.0, 4)]),
            ("hall", [(100.0, 140.0, 0.0, 10.0, -40.0, 0.0)])]
    _v, _verdicts, g = _scene_groups(tmp_path, objs)
    assert g["term"][0] == g["hall"][0]


def _rail(x0, x1, piers, z=-21.0):
    """A track with no hard deck: an 8 m wide girder 8 m up, a rail on it and
    a pier every 10 m at ``piers``."""
    return [(x0, x1, 8.0, 9.0, z - 4.0, z + 4.0), (x0, x1, 9.0, 9.4, z - 0.5, z + 0.5),
            *((float(x), float(x) + 1.0, 0.0, 8.0, z, z + 1.0) for x in piers)]


def test_a_track_over_two_stations_and_a_bridge_ties_none_together(tmp_path):
    """One girder from over the first station, clear over the taxiway bridge,
    to over the second: two stations, a bridge and a line, four groups.  The
    platform under the girder is its station's; the line's verdict names the
    two stations, never the bridge."""
    sta = [(0.0, 40.0, 0.0, 7.5, -40.0, 0.0)]
    far = [(200.0, 240.0, 0.0, 7.5, -40.0, 0.0)]
    # the platform beside and under the girder, on the first station's roof
    platform = [(5.0, 35.0, 7.5, 10.0, -33.0, -9.0)]
    piers = [*range(50, 100, 10), *range(150, 191, 10)]
    v, verdicts, g = _scene_groups(tmp_path, [
        ("a", sta), ("platform", platform), ("bridge", BRIDGE), ("b", far),
        ("rail", _rail(2.0, 238.0, piers))])
    a, b, c = g["a"][0], g["b"][0], g["bridge"][0]
    line = g["rail"][0]
    assert len({a, b, c, line}) == 4 and set(g["bridge"].values()) == {c}
    assert g["platform"][0] == a
    assert set(g["rail"].values()) == {line}                # its piers and rail with it
    assert len(verdicts) == 1 and verdicts[0].guideway and not verdicts[0].solid
    assert {verdicts[0].end_a, verdicts[0].end_b} == {f"g{a}", f"g{b}"}
    assert line not in v.outline.masks                      # no outline, so no pad


def test_the_tracks_pieces_at_a_station_ride_the_station(tmp_path):
    """What of the track's own file stands at a station (a pier in its hall)
    is that station's; the girder is the line's."""
    sta = [(0.0, 40.0, 0.0, 7.5, -40.0, 0.0)]
    rail = _rail(2.0, 140.0, [20, *range(45, 140, 10)])
    _v, verdicts, g = _scene_groups(tmp_path, [("a", sta), ("rail", rail)])
    assert g["rail"][2] == g["a"][0] and g["rail"][0] == g["rail"][5] != g["a"][0]
    assert len(verdicts) == 1 and verdicts[0].end_a == f"g{g['a'][0]}" and not verdicts[0].end_b


def test_a_short_corridor_on_piers_still_joins_its_buildings(tmp_path):
    """A corridor whose free run is within ``link_min_gap_m`` is no track:
    the concourses it joins stay one group (RULINGS 2026-12-13a (3))."""
    hall = [(68.0, 108.0, 0.0, 10.0, -40.0, 0.0)]
    corridor = [(38.0, 70.0, 6.0, 9.0, -22.0, -18.0),
                *((x, x + 1.0, 0.0, 6.0, -21.0, -20.0) for x in (46.0, 60.0))]
    _v, verdicts, g = _scene_groups(tmp_path, [("a", [STA_A]), ("corridor", corridor),
                                               ("b", hall)])
    assert g["a"][0] == g["b"][0] == g["corridor"][0] and not verdicts


def test_a_floor_on_posts_in_a_trench_is_no_track(tmp_path):
    """RULINGS 2026-12-14c: pits and tunnels stay with their group -- a long
    floor under our ground on posts joins the two ends as drawn."""
    trench = [(39.0, 101.0, -5.5, -3.5, -24.0, -16.0),
              *((float(x), x + 1.0, -12.0, -5.5, -21.0, -20.0) for x in range(45, 96, 10))]
    _v, verdicts, g = _scene_groups(tmp_path, [
        ("a", [STA_A]), ("trench", trench), ("b", [STA_B])])
    assert g["a"][0] == g["b"][0] and not any(x.guideway for x in verdicts)


@pytest.mark.parametrize("floor", [[], [(60.0, 120.0, 0.0, 1.0, -36.0, -4.0)],
                                   [(60.0, 120.0, 9.5, 10.0, -36.0, -4.0)]])
def test_a_canopy_on_posts_is_an_ordinary_group(tmp_path, floor):
    """A long roof on a line of posts no building reaches has no station:
    a group of its own, drawn (its outline seats it), with no verdict -- a
    shed too, whose own floor or roof is as large as a building."""
    _v, verdicts, g = _scene_groups(tmp_path, [
        ("a", [STA_A]), ("canopy", [*_rail(60.0, 120.0, range(62, 119, 10)), *floor])])
    line = g["canopy"][0]
    assert set(g["canopy"].values()) == {line} != {g["a"][0]}
    assert line in _v.outline.masks and not verdicts


@pytest.mark.parametrize("pieces", [1, 3])
def test_a_closed_corridor_on_piers_joins_its_concourses(tmp_path, pieces):
    """Owner 2026-12-18T06:28Z "one group, corridors meet the concourses":
    a floor, a storey of room and a roof on a line of piers is a corridor,
    whole (no girder) or in pieces (no guideway link)."""
    deck = [(39.0, 101.0, 4.0, 4.5, -23.0, -18.0), (39.0, 101.0, 10.0, 10.5, -23.0, -18.0)]
    corridor = [p for d in deck for p in _short(d, pieces)]
    corridor += [(float(x), x + 1.0, 0.0, 4.0, -21.0, -20.0) for x in range(45, 96, 10)]
    _v, verdicts, g = _scene_groups(tmp_path, [
        ("a", [STA_A]), ("corridor", corridor), ("b", [STA_B])])
    assert g["a"][0] == g["b"][0] == g["corridor"][0] and not verdicts


def test_a_track_exported_in_files_per_texture_goes_together(tmp_path):
    """The girder in one file, its piers and crossheads in another at the
    same anchor: what reaches the girder in its plan is the line's, so none
    of it is drawn onto the bridge it passes over; a low box under it is
    not."""
    rail = _rail(2.0, 238.0, [*range(50, 100, 10), 120, *range(150, 191, 10)])
    _v, _verdicts, g = _scene_groups(tmp_path, [
        ("a", [(0.0, 40.0, 0.0, 7.5, -40.0, 0.0)]), ("bridge", BRIDGE),
        ("b", [(200.0, 240.0, 0.0, 7.5, -40.0, 0.0)]), ("girder", rail[:1]),
        ("piers", [(x0, x1, max(y0, 1.2), *rest) for x0, x1, y0, *rest in rail[2:]]),
        ("box", [(160.5, 165.0, 0.0, 1.0, -22.0, -20.0)])])
    assert set(g["piers"].values()) == {g["girder"][0]} and g["girder"][0] != g["bridge"][0]
    assert g["box"][0] != g["girder"][0]


def test_a_bridge_the_track_runs_under_and_its_own_piers_are_no_stations(tmp_path):
    """The stations tilt the line, so a doubtful one is none: the wide
    crosshead of the track's own model, and a bridge over the stretch where
    the track runs at our ground."""
    sta = [(0.0, 40.0, 0.0, 7.5, -40.0, 0.0)]
    rail = _rail(2.0, 200.0, [*range(50, 120, 10), *range(160, 200, 10)])
    rail.append((138.0, 146.0, 7.0, 7.9, -30.0, -12.0))         # a crosshead past the plan
    _v, verdicts, g = _scene_groups(tmp_path, [
        ("a", sta), ("rail", rail),
        ("bridge", [(165.0, 185.0, 9.0, 10.0, -60.0, 20.0),
                    (165.0, 185.0, 0.0, 9.0, -60.0, -50.0), (165.0, 185.0, 0.0, 9.0, 10.0, 20.0)])],
        step_m=7.0, at_x=155.0)
    assert g["rail"][len(rail) - 1] == g["rail"][0] != g["a"][0]
    assert len(set(g["bridge"].values())) == 1 and g["bridge"][0] != g["rail"][0]
    assert len(verdicts) == 1 and {verdicts[0].end_a, verdicts[0].end_b} == {f"g{g['a'][0]}", ""}


def test_a_platform_the_line_runs_through_is_a_line_node(tmp_path):
    """RULINGS 2026-12-17a AMENDED (7): a platform on piers with the track
    running on past it both ways is a piece of the line, with no outline."""
    platform = [(85.0, 175.0, 8.0, 10.0, -30.0, -12.0),
                *((float(x), x + 1.0, 0.0, 8.0, -29.0, -28.0) for x in range(90, 175, 10))]
    v, _verdicts, g = _scene_groups(tmp_path, [
        ("platform", platform), ("rail", _rail(2.0, 258.0, range(5, 256, 10)))])
    assert g["platform"][0] in v.outline.line_nodes and g["platform"][0] not in v.outline.masks


def test_a_track_over_a_bridge_with_no_station_is_not_the_bridges(tmp_path):
    """A track no station reaches still ties nothing: passing over a taxiway
    bridge it stays a line of its own, untilted, with no outline."""
    v, verdicts, g = _scene_groups(tmp_path, [
        ("bridge", BRIDGE), ("rail", _rail(40.0, 200.0, [*range(45, 100, 10),
                                                         *range(145, 200, 10)]))],
        own=("bridge",))
    assert g["rail"][0] != g["bridge"][0] and g["rail"][0] not in v.outline.masks
    assert len(verdicts) == 1 and not verdicts[0].end_a and not verdicts[0].end_b


def test_a_platform_its_line_carries_is_the_lines(tmp_path):
    """Two platform strips beside the girder, in the track's own model with
    nothing of their own on the ground: pieces of the line, no station."""
    strips = [(60.0, 150.0, 8.5, 10.0, z, z + 14.0) for z in (-32.0, -16.0)]
    strips += [(200.0, 202.0, 13.0, 14.0, -24.0, -18.0)]              # a sign over the rails
    _v, verdicts, g = _scene_groups(tmp_path, [
        ("far", [(400.0, 440.0, 0.0, 10.0, -40.0, 0.0)]),
        ("rail", [*_rail(2.0, 258.0, range(5, 256, 10)), *strips])])
    assert len(set(g["rail"].values())) == 1
    assert len(verdicts) == 1 and not verdicts[0].end_a and not verdicts[0].end_b

"""#2396 M0 (spec ``ybbn-trench-review-20261209.md`` §3.1): the rows of a
pack-deck trench's frame are ``OBJECT_MSL`` rows built around their origin,
in NO rebake unit, so the write stage seats them by their bands
(``airport/trench_rows``).  The twin runs the REAL chain on one synthetic
frame: ``pack_deck_trench_floors`` -> ``floor_decks._trench_decks`` ->
``object_floor.seat_records`` -> ``trench_rows`` (the pass
``placement_write.build_plan`` calls), its cuts written to a tmp pack."""
from __future__ import annotations

import collections
import types

import numpy as np
import pytest
from auto_patch_v2.airport import obj8 as O
from auto_patch_v2.airport import object_floor as OF
from auto_patch_v2.airport import terrain_shaped as TS
from auto_patch_v2.airport import trench_bands as TB
from auto_patch_v2.airport import trench_rows as TR
from auto_patch_v2.geom.place_matrix import authored_ll, ll_authored
from auto_patch_v2.planar import floor_decks as FD
from auto_patch_v2.planar import pack_deck_trench as PDT
from shapely.geometry import box as _sbox
from shapely.ops import unary_union
from test_hanging_objects1298 import LAW, THICK, _box

ORIGIN = (-27.0, 153.0)
#: four plates 36 m wide along z (authored)
_BANDS = ((0.0, 13.0), (40.0, 100.0), (136.0, 197.0), (224.0, 237.0))
_W = 36.0
#: the deck's authored tops at its two sides (x -18 / +18) and its slab
_TA, _TB, _SLAB = 1.5, 2.47, 1.0
_DECK_Z, _ROOF_Z = 2.6, 4.2


def _to_ll(x, y):
    """Frame (x east, y north) -> (lat, lon): the deck's authored frame
    (heading 0, z south)."""
    return tuple(authored_ll(*ORIGIN, 0.0, x, -y))


def _slab(z0, z1):
    """One plate: its top tilted across the cut, ``_TA`` at x -18 to
    ``_TB`` at x +18, ``_SLAB`` thick."""
    h = _W / 2

    def top(x):
        return _TA + (x + h) / _W * (_TB - _TA)
    v = [(-h, top(-h) - _SLAB, z0), (h, top(h) - _SLAB, z0), (h, top(h) - _SLAB, z1),
         (-h, top(-h) - _SLAB, z1), (-h, top(-h), z0), (h, top(h), z0), (h, top(h), z1),
         (-h, top(-h), z1)]
    faces = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6),
             (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    return [(v[a], v[b], v[c]) for a, b, c in faces]


def _write(path, comps, hard=()):
    verts = [p for comp in comps for tri in comp for p in tri]
    out = ["A", "800", "OBJ", "", f"POINT_COUNTS {len(verts)} 0 0 {len(verts)}"]
    out += [f"VT {v[0]:.4f} {v[1]:.4f} {v[2]:.4f} 0 1 0 0 0" for v in verts]
    out += [f"IDX {i}" for i in range(len(verts))]
    k = 0
    for i, comp in enumerate(comps):
        n = 3 * len(comp)
        if i in hard:
            out.append("ATTR_hard_deck concrete")
        out.append(f"TRIS {k} {n}")
        if i in hard:
            out.append("ATTR_no_hard")
        k += n
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n", encoding="utf-8", newline="")
    return str(path)


def _obj(oid, path, resolved, xy=(0.0, 0.0), heading=0.0, hard=None, top=None):
    return types.SimpleNamespace(
        id=oid, path=path, resolved=resolved, xy=xy, heading_deg=heading,
        kind="OBJECT_MSL", anchor_z=0.0, agl_m=0.0, deck_kind="flag" if hard else "",
        hard_deck=hard, deck_top_z=top, plan_bbox=None if hard is None else hard.envelope)


#: the two riders: (id, frame xy, heading), each inside one plate (2 and 3)
_RIDERS = (("dsf:obj2", (0.0, -70.0), 90.0), ("dsf:obj3", (0.0, -166.0), 180.0))


def _frame(tmp_path):
    """The pack (deck, roof over the gaps, two barrier riders), its objects
    and DSF rows; the rows' ids are ``dsf:obj<i>``."""
    deck = _write(tmp_path / "objects/deck.obj", [_slab(z0, z1) for z0, z1 in _BANDS],
                  hard=set(range(len(_BANDS))))
    gaps = [(13.0, 40.0), (100.0, 136.0), (197.0, 224.0)]
    roof = _write(tmp_path / "objects/roof.obj",
                  [_box(-_W / 2, z0, _W, z1 - z0, 0.3, y0=-0.4) for z0, z1 in gaps])
    bar = _write(tmp_path / "objects/barrier.obj", [_box(-0.2, -5.0, 0.4, 10.0, 0.8)])
    plan = unary_union([_sbox(-_W / 2, -z1, _W / 2, -z0) for z0, z1 in _BANDS])
    objs = [_obj("dsf:obj0", "objects/deck.obj", deck, hard=plan, top=_TB),
            _obj("dsf:obj1", "objects/roof.obj", roof)]
    msl = {"dsf:obj0": _DECK_Z, "dsf:obj1": _ROOF_Z}
    for rid, xy, hd in _RIDERS:
        objs.append(_obj(rid, "objects/barrier.obj", bar, xy=xy, heading=hd))
        # the barrier stands on the deck's authored top at x 0
        msl[rid] = _DECK_Z + 0.5 * (_TA + _TB)
    for o in objs:
        o.anchor_z = msl[o.id]
    rows = [types.SimpleNamespace(def_path=o.path, kind="OBJECT_MSL",
                                  lat=_to_ll(*o.xy)[0], lon=_to_ll(*o.xy)[1],
                                  heading_deg=o.heading_deg, elevation=msl[o.id])
            for o in objs]
    return objs, msl, types.SimpleNamespace(placements=rows)


def _plate_of(z):
    """The plate (0-based) at authored z, else None."""
    return next((k for k, (a, b) in enumerate(_BANDS) if a - 1.0 <= z <= b + 1.0), None)


def _ground(la, lo):
    """Plates 1 and 4 (k 0, 3): the ground follows the authored tilt (one
    zero, no warp); plates 2 and 3: flat ground (each end line on its own,
    graded); 1.1 elsewhere."""
    x, z = ll_authored(*ORIGIN, 0.0, la, lo)
    k = _plate_of(z)
    if k in (0, 3):
        return 0.4 + (_TB - _TA if x > 0 else 0.0)
    return 1.1


def _bore():
    return types.SimpleNamespace(id=-1, points=[(0.0, 0.0), (0.0, -237.0)],
                                 tags={"highway": "unclassified", "tunnel": "yes"})


def _records(tmp_path):
    objs, msl, dump = _frame(tmp_path)
    cache = O.ResourceCache(THICK)
    floors, notes = PDT.pack_deck_trench_floors(objs, cache, LAW, lambda _x, _y: 1.1, [_bore()],
                                                msl=msl)
    assert len(floors) == 1, notes
    ap = types.SimpleNamespace(runways=(), pavements=(), taxi_nodes={}, taxi_edges=())
    f, said = FD._trench_decks(floors[0], {o.id: o for o in objs}, cache,
                               types.SimpleNamespace(roles=None), ap, LAW, objs, msl)
    assert len(f.decks) == 4, said
    return OF.seat_records([f], _to_ll), f, dump


def _run(tmp_path, ground=_ground):
    recs, f, dump = _records(tmp_path)
    reach = float(LAW.tables.structures.placement.rigid_reach_m)
    tr = TR.trench_rows(dump, recs, ground, str(tmp_path), reach)
    for sf in tr.files:
        (tmp_path / sf.resource).write_text(sf.text, encoding="utf-8", newline="\n")
    return recs, f, dump, tr


def _row_bodies(tr, i):
    s = next((s for s in tr.splits if s.placement.index == i), None)
    return () if s is None else s.bodies


def test_every_frame_row_is_banded_and_none_left_authored(tmp_path):
    recs, f, dump, tr = _run(tmp_path)
    # (i) the frame's rows reach the write stage in no unit (``written``
    # empty: the partition's Q54 skip), every one seated here
    assert tr.rows == frozenset(range(len(dump.placements)))
    # (ii) the DECK's record carries the bands too (D1), at the bands' zero
    deck = next(r for r in recs if r["id"] == "dsf:obj0")
    assert deck["seat"] == OF.FRAME_SEAT and deck.get(OF.BANDS_KEY)
    assert abs(deck["elevation"] - deck[OF.BANDS_KEY]["zero"]) < 1e-3
    assert all(r.get(OF.BANDS_KEY) for r in recs)
    # (iii) no frame row seated whole at its authored zero, nor by row_seats
    assert TS.row_seats(dump, recs) == ()
    for m in tr.msl:
        assert m.why == TR.BAND_WHY and abs(m.elevation - dump.placements[m.index].elevation) > 0.05
    assert tr.counts["trench_rows_whole"] == 0 and tr.counts["trench_rows_unseated"] == 0
    assert tr.counts["trench_bands_refused"] == 0
    # the deck and the roof are cut into their bands (the roof spans the
    # three gaps: its pieces' halves stand in every band)
    assert len(_row_bodies(tr, 0)) == 4 and len(_row_bodies(tr, 1)) >= 3


def _tops_at(tmp_path, body, xs):
    """The written top of a deck band file at authored x = ``xs``."""
    g = O.parse_obj8(str(tmp_path / body.new_resource))
    v = np.asarray(g.vertices, float)[:, :3]
    return [float(body.msl_z) + float(v[np.abs(v[:, 0] - x) < 1e-3][:, 1].max()) for x in xs]


def _band_of_body(tmp_path, b):
    g = O.parse_obj8(str(tmp_path / b.new_resource))
    return _plate_of(float(np.asarray(g.vertices, float)[:, 2].mean()))


def test_each_band_top_meets_its_end_lines_published_top(tmp_path):
    """(iv) per plate and end line the WRITTEN top equals the line's
    published top (``trench_publication._tops`` over its ground) within
    0.05; (v) a band whose two lines read one zero is unwarped, the others
    are warped."""
    from auto_patch_v2.pipeline.trench_publication import _tops
    _recs, f, _dump, tr = _run(tmp_path)
    h = _W / 2
    by_k = {_band_of_body(tmp_path, b): b for b in _row_bodies(tr, 0)}
    assert sorted(by_k) == [0, 1, 2, 3]
    for d in f.decks:
        kk = _plate_of(-float(np.mean([q[1] for q in d.ring])))
        es, z = [], {}
        for e, st, top in (("a", d.seats_a, d.top_a), ("b", d.seats_b, d.top_b)):
            for i, (x, y) in enumerate(st):
                z[(e, i)] = _ground(*_to_ll(x, y))
            es.append(types.SimpleNamespace(terms=tuple(((e, i), 1.0 / len(st))
                                                        for i in range(len(st))),
                                            depth=float(top), deck=d, line=st))
        pub = _tops(es, z)
        xa = float(np.mean([x for x, _y in d.seats_a]))
        got = _tops_at(tmp_path, by_k[kk], [np.sign(xa) * h, -np.sign(xa) * h])
        assert abs(got[0] - pub[0]) <= 0.05 and abs(got[1] - pub[1]) <= 0.05, (kk, got, pub)
        graded = "graded" in by_k[kk].anchor_reason
        assert graded == (kk in (1, 2)), (kk, by_k[kk].anchor_reason)


def _curved_ground(la, lo):
    """:func:`_ground`, the pavement along the second plate's end lines 0.3 m higher in
    their middle."""
    z = ll_authored(*ORIGIN, 0.0, la, lo)[1]
    return _ground(la, lo) + (0.3 * np.sin(np.pi * (z - 40.0) / 60.0) if 40.0 <= z <= 100.0
                              else 0.0)


def _faces(path):
    """A written file's triangles ``(n, 3, 5)``: x, y, z, u, v of each corner."""
    t = [q.split() for q in path.read_text(encoding="utf-8").splitlines()]
    v = np.array([[float(q[k]) for k in (1, 2, 3, 7, 8)] for q in t if q[:1] == ["VT"]])
    idx = [int(k) for q in t if q[:1] in (["IDX"], ["IDX10"]) for k in q[1:]]
    return v[idx].reshape(-1, 3, 5)


def test_a_plate_along_curved_pavement_is_cut_and_meets_it_at_every_station(tmp_path):
    """Owner 2027-01-01: a plate drawn with four corners cannot follow a curved end line
    (MEASURED YBBN: 0.20 m off at its edge, 0.11 m in the wheel tracks)."""
    from auto_patch_v2.airport import obj8_memo
    from auto_patch_v2.airport.obj8_split import BodyCut, split_obj8
    from auto_patch_v2.geom.lowest_face import every_z_at
    flat = _run(tmp_path / "flat")[3]
    recs, f, dump = _records(tmp_path)
    deck = tmp_path / "objects/deck.obj"        # (its texture laid flat over its plan)
    deck.write_text("\n".join(
        " ".join([*q.split()[:7], f"{float(q.split()[1]) / 100:.6f}",
                  f"{float(q.split()[3]) / 300:.6f}"]) if q.startswith("VT ") else q
        for q in deck.read_text(encoding="utf-8").splitlines()) + "\n",
        encoding="utf-8", newline="\n")
    tr = TR.trench_rows(dump, recs, _curved_ground, str(tmp_path),
                        float(LAW.tables.structures.placement.rigid_reach_m))
    for sf in tr.files:
        (tmp_path / sf.resource).write_text(sf.text, encoding="utf-8", newline="\n")
    by_k = {_band_of_body(tmp_path, b): b for b in _row_bodies(tr, 0)}
    q = _faces(tmp_path / by_k[1].new_resource)
    d = next(d for d in f.decks if _plate_of(-float(np.mean([p[1] for p in d.ring]))) == 1)
    for st in (d.seats_a, d.seats_b):
        x, z = np.array(st).T * [[1.0], [-1.0]]
        assert len(x) >= 8 and np.ptp([_curved_ground(*_to_ll(*p)) for p in st]) > 0.2
        # (a hair inside the plate, whose sides the stations stand on)
        tops = [max(h) + by_k[1].msl_z for h in every_z_at(q[:, :, [0, 2, 1]], x * 0.999, z)]
        assert max(abs(t - _curved_ground(*_to_ll(*p)))
                   for t, p in zip(tops, st, strict=True)) <= 0.05
    # no crack: of the closed plate every edge is still two faces'
    edges = collections.Counter(
        tuple(sorted((tuple(t[i, :3].round(3)), tuple(t[(i + 1) % 3, :3].round(3)))))
        for t in q for i in range(3))
    assert len(q) > 12 and set(edges.values()) == {2}
    assert np.abs(q[:, :, 3:] - q[:, :, [0, 2]] / [100.0, 300.0]).max() < 1e-4
    # the plates on straight pavement: the same files (but for the texture)
    was = {_band_of_body(tmp_path / "flat", b): b for b in _row_bodies(flat, 0)}
    for k in (0, 2, 3):
        assert by_k[k].new_resource == was[k].new_resource
        assert np.array_equal(_faces(tmp_path / by_k[k].new_resource)[:, :, :3],
                              _faces(tmp_path / "flat" / was[k].new_resource)[:, :, :3])
    # a rail's grid is no plate's: bent as it is, not cut
    comps = tuple(range(len(obj8_memo.components(obj8_memo.parse(str(deck))))))
    grid = ("grid", (-50.0, -50.0, 20.0), tuple(
        (i, j, 10 * (j % 3) ** 2) for i in range(6) for j in range(16)),
        (0.0, 0.0, 1.0, 0.0, 0.0, 1.0), 0.0)
    (one,) = split_obj8(str(deck), [BodyCut(0, comps, warp=(grid,))], "objects/deck.obj",
                        allow_single=True).files
    assert one.warped and one.tris == 12 * len(_BANDS)


def test_each_rider_stands_on_its_bands_zero(tmp_path):
    """(vi) a rider wholly inside one band rides that band's zero off its
    own authored zero (its row elevation + the band's dk)."""
    _recs, _f, dump, tr = _run(tmp_path)
    dk = {_band_of_body(tmp_path, b): b.msl_z - _DECK_Z for b in _row_bodies(tr, 0)}
    for i, (_rid, xy, _hd) in enumerate(_RIDERS, start=2):
        k = _plate_of(-xy[1])
        bodies = _row_bodies(tr, i)
        seats = [m for m in tr.msl if m.index == i]
        z = [b.msl_z for b in bodies] or [m.elevation for m in seats]
        assert len(z) == 1, (i, bodies, seats)
        assert abs(z[0] - (dump.placements[i].elevation + dk[k])) < 1e-3


def test_a_refused_cut_is_written_whole_at_the_frames_one_zero(tmp_path):
    """(vii) a cut ``split_obj8`` refuses (an unreadable file): the row is
    written WHOLE at the frame's one zero, counted, never authored."""
    recs, _f, dump = _records(tmp_path)
    (tmp_path / "objects/roof.obj").write_text("not an obj\n", encoding="utf-8", newline="\n")
    reach = float(LAW.tables.structures.placement.rigid_reach_m)
    tr = TR.trench_rows(dump, recs, _ground, str(tmp_path), reach)
    assert tr.counts["trench_rows_whole"] == 1
    roof = next(m for m in tr.msl if m.index == 1)
    bands = next(r for r in recs if r["id"] == "dsf:obj1")[OF.BANDS_KEY]
    z0 = TR._frame_zero(bands, _ground)
    assert roof.why == TR.WHOLE_WHY
    assert abs(roof.elevation - (_ROOF_Z + z0 - bands["zero"])) < 1e-3


def test_a_frame_reading_no_ground_stays_authored_and_counted(tmp_path):
    recs, _f, dump = _records(tmp_path)
    reach = float(LAW.tables.structures.placement.rigid_reach_m)
    tr = TR.trench_rows(dump, recs, lambda _la, _lo: None, str(tmp_path), reach)
    assert tr.counts["trench_rows_unseated"] == len(dump.placements)
    assert all(m.why == TR.UNSEATED_WHY and m.elevation == dump.placements[m.index].elevation
               for m in tr.msl)


@pytest.mark.parametrize("landed", [True, None, False])
def test_d2_a_banded_member_never_lands_on_its_authored_seat(landed):
    """D2: a unit member whose record carries trench bands is CUT, never
    kept whole as "authored_seat_lands" (its landed verdict was read at the
    authored zero, before the bands)."""
    fp = object()
    assert TB.member_frame(fp, None, landed) == (fp, False)
    assert TB.member_frame(None, None, landed) == (None, landed)


def test_d3_trench_bands_win_over_frame_plates():
    """D3: a flag deck carrying both ``deck_end_stations`` (#2112's relative
    ``frame_plates``) and the trench's bands is cut by the trench's."""
    trench, plates = object(), object()
    assert TB.member_frame(trench, plates, True)[0] is trench
    assert TB.member_frame(None, plates, True) == (plates, True)

"""CONNECTIVITY ON FULL GEOMETRY (owner RULINGS 2026-12-08n (1), 12-08l,
12-07a (6); ``airport/full_links``): a component the partition leaves out
(thin, animated, below grade) is a BRIDGE -- it joins the groups it touches
by the padded-box gap test, in plan AND height; a ground sheet links
nothing."""
from __future__ import annotations

import dataclasses as _dc
import types

import numpy as np
from auto_patch_v2.airport import full_links as fl
from auto_patch_v2.airport.footprint_view import FootprintView
from auto_patch_v2.airport.obj8 import ResourceCache
from auto_patch_v2.law import Law
from auto_patch_v2.model.frame import Frame
from auto_patch_v2.model.rebake import Member, Part, Unit

LAT0, LON0 = 43.68, -79.63


@_dc.dataclass(frozen=True)
class _Partition:
    units: tuple
    footprint: FootprintView


def _box(x0, x1, y0, y1, z0, z1, k):
    v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    f = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
         (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    return v, [(a + k, b + k, c + k) for a, b, c in f]


def _obj(path, boxes):
    vs, ts = [], []
    for b in boxes:
        v, t = _box(*b, len(vs))
        vs += v
        ts += t
    vt = "".join(f"VT {x} {y} {z} 0 1 0 0 0\n" for x, y, z in vs)
    idx = "".join(f"IDX {a} {b} {c}\n" for a, b, c in ts)
    path.write_text(f"I\n800\nOBJ\n\nTEXTURE x.png\nPOINT_COUNTS {len(vs)} 0 0 {3 * len(ts)}\n"
                    f"{vt}{idx}TRIS 0 {3 * len(ts)}\n", encoding="utf-8", newline="\n")
    return str(path)


def _airport(tmp_path, bridge):
    """Two buildings 3 m apart (two groups) and a third component between
    them, ``bridge`` ``(y0, y1)``: what the partition left out."""
    a = (0.0, 10.0, 0.0, 5.0, -10.0, 0.0)
    c = (13.0, 20.0, 0.0, 5.0, -10.0, 0.0)
    b = (9.95, 13.05, bridge[0], bridge[1], -10.0, 0.0)
    path = _obj(tmp_path / "x.obj", [a, b, c])
    frame = Frame("TEST", (LAT0, LON0), 7)
    to_ll = frame.transformers()[1]

    def part(pid, comp, x0, x1, z0, z1):
        ring = tuple(to_ll(x, -z) for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1)))
        la, lo = zip(*ring, strict=True)
        return Part(pid, comp, sum(la) / 4, sum(lo) / 4, 0.0, 100.0,
                    (min(la), min(lo), max(la), max(lo)), (), False, (ring,), 5.0)
    cache = ResourceCache(0.3)
    comps = cache.components(path)
    order = sorted(range(len(comps)), key=lambda i: comps[i].cx)
    ps = (part(0, order[0], 0.0, 10.0, -10.0, 0.0), part(1, order[2], 13.0, 20.0, -10.0, 0.0))
    m = Member("m", "x.obj", path, path, 0.0, parts=ps, origin=(LAT0, LON0))
    fv = FootprintView(np.array([0, 1]), np.array([0, 1]), np.array([0, 0], np.int8),
                       np.zeros(2, bool), np.zeros(2, bool))
    part_ = _Partition((Unit("u", (LAT0, LON0), 0.0, (m,)),), fv)
    return types.SimpleNamespace(partition=part_, frame=frame, dem=None), cache


def test_a_raised_plate_joins_the_two_buildings_it_touches(tmp_path):
    ap, cache = _airport(tmp_path, (4.9, 5.0))
    got, st = fl._joined(ap, Law.load(), cache)
    assert got == {1: 0} and st["bridge_low"] == {0: 4.9}
    part, _s = fl.stamp(ap, Law.load(), cache)
    assert part.footprint.bridged and part.footprint.gids.tolist() == [0, 0]
    again = types.SimpleNamespace(**{**vars(ap), "partition": part})
    assert fl.stamp(again, Law.load(), cache)[0] is part       # once


def test_a_bridge_a_clear_gap_above_links_nothing(tmp_path):
    ap, cache = _airport(tmp_path, (20.0, 20.1))
    assert fl._joined(ap, Law.load(), cache)[0] == {}


def test_a_ground_sheet_links_nothing(tmp_path):
    """12-02a (1): paint between two buildings never makes them one."""
    ap, cache = _airport(tmp_path, (0.0, 0.01))
    assert fl._joined(ap, Law.load(), cache)[0] == {}


def _scene(tmp_path, comps):
    """One placement of ``comps`` ``(box x0 x1 y0 y1 z0 z1, view kind,
    view gid)`` -- every component a part -- on ground 0."""
    path = _obj(tmp_path / "s.obj", [c[0] for c in comps])
    frame = Frame("TEST", (LAT0, LON0), 7)
    to_ll = frame.transformers()[1]
    cache = ResourceCache(0.0)
    got = cache.components(path)
    by_box = {(round(min(v[0] for v in cache.geometry(path).vertices[np.unique(np.asarray(
        c.tris))]), 3)): i for i, c in enumerate(got)}
    ps = []
    for pid, ((x0, x1, y0, _y1, z0, z1), k, _g) in enumerate(comps):
        ring = tuple(to_ll(x, -z) for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1)))
        la, lo = zip(*ring, strict=True)
        ps.append(Part(pid, by_box[round(x0, 3)], sum(la) / 4, sum(lo) / 4, y0, 1.0,
                       (min(la), min(lo), max(la), max(lo)), (), k == 3, (ring,), 1.0))
    m = Member("m", "s.obj", path, path, 0.0, parts=tuple(ps), origin=(LAT0, LON0))
    n = len(comps)
    fv = FootprintView(np.arange(n), np.array([c[2] for c in comps]),
                       np.array([c[1] for c in comps], np.int8), np.zeros(n, bool),
                       np.zeros(n, bool))
    part_ = _Partition((Unit("u", (LAT0, LON0), 0.0, (m,), anchor_z=0.0),), fv)
    return types.SimpleNamespace(partition=part_, frame=frame, dem=None), cache


def test_a_raised_piece_rests_on_the_deck_it_touches(tmp_path):
    """12-08p (C): a lamp post standing on a raised road deck (a sheet the
    view links nothing by) is no separate object; a post standing on its
    ground beside a painted sheet is (12-02a (1))."""
    deck = ((0.0, 30.0, 4.9, 5.0, -10.0, 0.0), 2, 0)
    post = ((10.0, 10.2, 5.0, 11.0, -5.0, -4.8), 0, 1)
    paint = ((40.0, 50.0, 0.0, 0.01, -10.0, 0.0), 2, 2)
    lamp = ((45.0, 45.2, 0.0, 6.0, -5.0, -4.8), 0, 3)
    ap, cache = _scene(tmp_path, [deck, post, paint, lamp])
    got, st = fl._joined(ap, Law.load(), cache)
    assert got == {1: 0} and st["resting"] >= 1


def test_a_raised_piece_on_a_free_line_takes_the_line_into_its_group(tmp_path):
    """A sign board held 1.5 m up on a railing (a free line, in no group)
    and the railing are one object; a railing alone stays a line."""
    rail = ((0.0, 20.0, 0.0, 1.6, -0.1, 0.0), 3, -1)
    sign = ((5.0, 7.0, 1.5, 2.5, -0.15, -0.1), 1, 1)
    other = ((40.0, 60.0, 0.0, 1.6, -0.1, 0.0), 3, -1)
    ap, cache = _scene(tmp_path, [rail, sign, other])
    part, st = fl.stamp(ap, Law.load(), cache)
    assert part.footprint.gids.tolist() == [1, 1, -1] and st["lines"] == 1
    assert part.footprint.kind.tolist()[0] != 3 and part.footprint.kind.tolist()[2] == 3

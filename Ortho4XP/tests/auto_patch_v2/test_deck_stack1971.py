"""#1971 twins (spec ``docs/specs/interchange-levels-20261113.md`` §7): a
pack interchange — a trench whose walls rise from its floor, a road deck
over it, another over that — read as ONE deck stack: one zero off the
decks' end lines, the floor at the walls' feet through under every deck,
the roads the decks carry mapped bridges between their end lines.

The base fixture is the spec's 3-level X: walls W 12 m apart along frame y
(y -100..100, 3.5 m high, a 6 m crest plate outside each, a pier to y 12),
a lower deck L (60 x 24 m, arched 4.0 at its ends, 5.0 at the crown) at 50
degrees to the corridor, an upper deck U (100 x 21 m, flat at 12.0) at 135
degrees; a rail in the corridor, a road along L, a bridge along U stopping
18 m short of U's ends.  The DEM: the trench 101, a plug 107 under the
decks, the ground 107.5, the road ends 108 (L) and 116 (U) — zero 104.
"""
from __future__ import annotations

import dataclasses as dc
import math
import types

import pytest
from auto_patch_v2.airport import deck_ends as DE
from auto_patch_v2.airport.object_floor import FLOOR_REF, FLOOR_WALL_REF
from auto_patch_v2.constraints.deck_stack import deck_stack_rows
from auto_patch_v2.law import Law
from auto_patch_v2.model.airport import OsmWay
from auto_patch_v2.model.frame import Frame

LAW = Law.for_airport("")
FRAME = Frame("ZZZZ", origin=(36.0, -86.0), identity_dp=11)
L_XY, L_H = (1.0, 2.0), 50.0
U_XY, U_H = (-1.0, -3.0), 135.0


@dc.dataclass(frozen=True)
class _Airport:
    frame: object
    osm_ways: tuple
    dem: object
    pavements: tuple = ()
    runways: tuple = ()
    deck_stacks: tuple = ()
    stack_shade: object = None
    osm_ways_mapped: tuple | None = None
    sunken_ramps: object = None
    entrance_shade: object = None


def _axis(h):
    r = math.radians(h)
    return (-math.sin(r), -math.cos(r))


def _at(xy, h, t):
    d = _axis(h)
    return (round(xy[0] + d[0] * t, 6), round(xy[1] + d[1] * t, 6))


class _Dem:
    def __init__(self, u_end=116.0):
        self.u_end = u_end

    def z(self, x, y):
        for xy, h, half, w, end in ((L_XY, L_H, 30.0, 12.5, 108.0),
                                    (U_XY, U_H, 50.0, 11.0, self.u_end)):
            d = _axis(h)
            a = (x - xy[0]) * d[0] + (y - xy[1]) * d[1]
            c = abs(-(x - xy[0]) * d[1] + (y - xy[1]) * d[0])
            if half <= abs(a) <= half + 15.0 and c <= w:
                return end
        if abs(x) < 6.0:
            return 107.0 if abs(y) < 25.0 else 101.0
        return 107.5


def _way(i, pts, **tags):
    return OsmWay(i, "big_roads", tuple(pts), False, dict(tags))


def _ways(rail=True, l_layer=None):
    out = []
    if rail:
        out += [_way(-1, [(0, -40), (0, 0), (0, 40)], railway="rail", tunnel="yes", layer="-1"),
                _way(-2, [(0, -500), (0, -40)], railway="rail"),
                _way(-3, [(0, 40), (0, 500)], railway="rail")]
    lt = {"layer": l_layer} if l_layer else {}
    out.append(_way(-10, [_at(L_XY, L_H, t) for t in (-150, -60, 0, 60, 150)],
                    highway="primary", **lt))
    out += [_way(-21, [_at(U_XY, U_H, t) for t in (-200, -32)], highway="primary"),
            _way(-20, [_at(U_XY, U_H, t) for t in (-32, 0, 32)], highway="primary",
                 bridge="yes", layer="1"),
            _way(-22, [_at(U_XY, U_H, t) for t in (32, 200)], highway="primary")]
    return tuple(out)


# ── S1: the readers ──────────────────────────────────────────────────────


# ── S2: the derivation and the attach ────────────────────────────────────


# ── S3: the floor and the rows ───────────────────────────────────────────


def test_t15_no_stack_no_rows():
    a0 = _Airport(FRAME, _ways(), _Dem())
    assert deck_stack_rows(types.SimpleNamespace(faces={}, vertices={}), LAW, a0) == []


# ── S4: the sidecar ──────────────────────────────────────────────────────


def test_the_stack_floor_refs_are_the_object_floors():
    """The stack floor IS an object floor: its face and void-band refs are
    ``airport/object_floor``'s prefixes (the model holds them so the
    constraints do not import the floor reader)."""
    from auto_patch_v2.model import deck_stack as MDS
    assert (MDS.FLOOR_FACE_PREFIX, MDS.FLOOR_WALL_PREFIX) == (FLOOR_REF, FLOOR_WALL_REF)


# ── v2 (spec interchange-levels-v2-20261113.md §7): the stack's ground ──


# ── lkden3: the residuals of round 2's predicted check ──

def test_t25_a_road_ribbon_carries_a_vertex_every_step_on_an_apron():
    """``chords.densify_within``: a 60 m chord crossing a 20 m apron gains
    vertices at the apron's two edges and every <= 5 m between; outside it
    nothing changes, and every new vertex lies on the chord."""
    from auto_patch_v2.planar.chords import densify_within
    from shapely.geometry import box
    pts = [(0.0, 0.0), (60.0, 0.0), (60.0, 10.0)]
    out = densify_within(pts, box(10.0, -5.0, 30.0, 5.0), 5.0)
    xs = [x for x, y in out if y == 0.0]
    assert out[0] == pts[0] and out[-2:] == pts[1:]
    assert [x for x in xs if 10.0 - 1e-9 <= x <= 30.0 + 1e-9] == pytest.approx(
        [10.0, 15.0, 20.0, 25.0, 30.0])
    assert not [x for x in xs if 0.0 < x < 10.0 - 1e-9 or 30.0 + 1e-9 < x < 60.0]
    assert densify_within(pts, box(100.0, 100.0, 110.0, 110.0), 5.0) == pts


def test_t26_a_written_row_is_stored_at_its_nearest_quantum():
    """``dsf_heights.nearest_row_elevations``: ``--text2dsf`` floors a row's
    height to its quantum (measured: 1626.56 -> 1626.53125, 1626.5312 ->
    1626.5 at ``HEIGHTS 0.03125 0.0``); a row it would floor to a lower
    quantum is written mid-quantum of its nearest, an on-grid row and a
    text without ``HEIGHTS`` are left byte for byte."""
    import math as _m

    from auto_patch_v2.airport.dsf_heights import nearest_row_elevations
    text = ("HEIGHTS 0.03125 0.0  # max encodeable 2047.96875\n"
            "OBJECT_MSL 0 -104.5 39.5 1626.56 0\n"
            "OBJECT_MSL 0 -104.5 39.5 1626.5312 0\n"
            "OBJECT_MSL 0 -104.5 39.5 1626.531250000 0.000000\n"
            "OBJECT 0 -104.5 39.5 0\n")
    out = nearest_row_elevations(text).splitlines()
    stored = [_m.floor(float(line.split()[4]) / 0.03125) * 0.03125 for line in out[1:4]]
    assert stored == [1626.5625, 1626.53125, 1626.53125]
    assert out[3] == text.splitlines()[3] and out[4] == text.splitlines()[4]
    assert nearest_row_elevations(text.split("\n", 1)[1]) == text.split("\n", 1)[1]


# ── #2090 spec B4: the access road between two sibling deck ends ─────────


# ── #2090 amendment B′ B4b: a deck on the held access road rides the line ──


def test_b4c_an_access_vertex_seeds_with_no_hold(monkeypatch):
    """B4c: an access-road vertex is seeded ``(z, H)`` (no slab beyond it,
    so ``road_ramp_targets`` adds no hold); an end-line vertex keeps its
    own offset."""
    H = float(LAW.tables.structures.bridge.abutment_sample_step_m)
    monkeypatch.setattr(DE, "end_road_vertices",
                        lambda *a: {1: (1633.0, "stack:a", "o", "o#0 end a", 1.5)})
    monkeypatch.setattr(DE, "access_road_vertices",
                        lambda *a: {1: (1633.5, "stack:a", "o", "x", 0.0),
                                    2: (1633.2, "stack:b", "o", "x", 0.0)})
    monkeypatch.setattr(DE, "_crossing_vertices", lambda *a: {})
    stacks: dict = {}
    got = DE.deck_end_seeds(None, LAW, None, stacks)
    assert got == {1: (1633.0, 1.5), 2: (1633.2, H)}
    assert stacks == {1: "stack:a", 2: "stack:b"}

"""Twin of 2120-WF3 (``sim-review/2120-WF3.md`` §4): a mapped way split at the retaining
pieces (W-B), a road leaving a seeded frame's level running out from it
(F6), a portal in a cut seated by its cover slab on the pavement it carries
(P1).  Synthetic: no airport, no pack."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from shapely.geometry import box

def test_wb_a_way_mapped_into_a_piece_is_two_parts_ending_on_its_faces():
    """W-B: the way loses its run inside the piece (one helper for the cut
    lines and the mapped ways)"""
    from auto_patch_v2.airport.wall_sides import split_at_walls
    wall = box(0.0, 0.0, 20.0, 100.0)
    x0, y0, x1, y1 = wall.bounds
    xm = 0.5 * (x0 + x1)
    parts, dropped = split_at_walls([(xm, y0 - 30.0), (xm, y1 + 30.0)], [wall])
    assert len(parts) == 2 and dropped == pytest.approx(y1 - y0, abs=0.01)
    assert parts[0][-1][1] == pytest.approx(y0, abs=0.01)
    assert parts[1][0][1] == pytest.approx(y1, abs=0.01)
    assert split_at_walls([(x0 - 50.0, y0 - 30.0), (x1 + 50.0, y0 - 30.0)], [wall]) is None

# ── F6: a road leaving a seeded frame's level runs out from it ────────────


# ── P1: the portal's datum is its cover slab on the pavement ──────────────

def test_p1_the_portal_seats_its_slab_on_the_pavement_stations():
    from auto_patch_v2.airport import cut_portal_seat as CPS
    plan = box(0.0, 0.0, 40.0, 30.0)
    st = tuple((float(x), 31.0) for x in range(0, 40, 2)) + \
        tuple((float(x), -1.0) for x in range(0, 40, 2))
    paved = [box(-5.0, 30.5, 45.0, 60.0)]                     # the taxiway over the north side
    got = CPS._on_pavement(st, paved)
    assert len(got) == 20 and all(y == 31.0 for _x, y in got)
    assert CPS._on_pavement(st, [box(0.0, 30.5, 1.0, 60.0)]) == st   # too few: today's set
    assert len(CPS._on_pavement(st, [box(-1.0, 30.5, 7.0, 60.0)])) == 4  # a tenth of them
    assert CPS._on_pavement(st, None) == st

    class _Cache:
        pass
    portal = NS(plan=plan, top_y=20.0)
    import auto_patch_v2.airport.deck_signature as DS
    orig = DS.dominant_plate
    try:
        DS.dominant_plate = lambda cache, path, law, hard_only=True: (19.5, 900.0)
        assert CPS._slab_y(portal, "x.obj", _Cache(), object()) == 19.5
        DS.dominant_plate = lambda cache, path, law, hard_only=True: (19.5, 500.0)
        assert CPS._slab_y(portal, "x.obj", _Cache(), object()) is None   # under half the plan
        DS.dominant_plate = lambda cache, path, law, hard_only=True: (20.5, 1200.0)
        assert CPS._slab_y(portal, "x.obj", _Cache(), object()) is None   # over its top
    finally:
        DS.dominant_plate = orig
    assert CPS._slab_y(portal, None, None, None) is None


# ── S1: a lead plate leads its own frame, riders too, never another ───────

def test_s1_every_member_of_a_cut_bridge_frame_rides_its_plate_out_of_every_unit(monkeypatch):
    from auto_patch_v2.airport import cut_bridge as CB
    from auto_patch_v2.airport.cut_portal_seat import CUT_BRIDGE_PLATE
    from auto_patch_v2.airport.open_frame_seat import UNIT_FREE_PLATES, plate_led
    from auto_patch_v2.law import Law
    from auto_patch_v2.pipeline import rebake_inputs as RI
    rec = NS(plated=("dsf:obj1",), members=("dsf:obj1", "dsf:obj2"), top_y=19.32,
             stations=((0.0, 0.0),), portal="dsf:obj9", resource="objects/deck.obj")
    monkeypatch.setattr(CB, "cut_bridges", lambda *a, **k: (rec,))
    got = RI._cut_bridge_plates(Law.for_airport("ZZZZ"), NS(icao="ZZZZ"), (), (), set())
    assert set(got) == {"dsf:obj1", "dsf:obj2"}                  # the rider too
    assert all(v[3] == CUT_BRIDGE_PLATE for v in got.values())
    assert CUT_BRIDGE_PLATE in UNIT_FREE_PLATES                  # out of every §16g unit
    assert plate_led(NS(plate_kind=CUT_BRIDGE_PLATE))

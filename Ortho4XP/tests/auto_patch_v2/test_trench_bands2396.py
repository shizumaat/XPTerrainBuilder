"""#2396 E3 (owner RULINGS 2026-12-08y): a pack-deck trench's deck and its
riders are cut into one band per plate, each seated ABSOLUTELY on its own
end lines and graded between them (``airport/trench_bands``)."""
from __future__ import annotations

import types

from auto_patch_v2.airport import deck_plates as DP
from auto_patch_v2.airport import trench_bands as TB
from auto_patch_v2.airport.object_floor import BANDS_KEY
from auto_patch_v2.geom.place_matrix import authored_ll

ORIGIN = (-27.0, 153.0)


def _ll(x, z):
    return list(authored_ll(*ORIGIN, 0.0, x, z))


def _plate(z0, z1, top_a, top_b, cap=None, w=18.0):
    """A plate over authored z ``z0..z1``; its end lines its sides x = -w
    (end 0) and x = +w (end 1)."""
    ring = [_ll(-w, z0), _ll(w, z0), _ll(w, z1), _ll(-w, z1)]
    za = [z0 + (z1 - z0) * (j + 0.5) / 4 for j in range(4)]
    st = [_ll(-w, z) for z in za] + [_ll(w, z) for z in za]
    return {"ring": ring, "stations": st, "ends": [0] * 4 + [1] * 4,
            "tops": [top_a] * 4 + [top_b] * 4, "cap": cap}


def _rec(zero, pieces):
    return {"zero": zero, "pieces": pieces}


def _member(mid="dsf:obj1", origin=ORIGIN):
    return types.SimpleNamespace(id=mid, origin=origin, heading_deg=0.0)


def _records(cap=None):
    rec = _rec(2.6, [_plate(0.0, 13.0, 1.5, 1.5),
                                _plate(-100.0, -40.0, 1.5, 2.5, cap)])
    return [{"id": "dsf:obj1", BANDS_KEY: rec}, {"id": "dsf:obj2", BANDS_KEY: rec}]


def _surface(la, lo):
    # the ground rises 1 m east (end 1) and stands 3.0 north of the gap
    from auto_patch_v2.geom.place_matrix import ll_authored
    x, z = ll_authored(*ORIGIN, 0.0, la, lo)
    return 3.0 + (1.0 if x > 0 else 0.0) + (0.5 if z < -20.0 else 0.0)


def test_each_plate_is_a_band_seated_on_its_own_end_lines():
    fp = TB.floor_frame_plates([_member()], _records(), 2.0)
    assert fp is not None and len(fp.plates) == 2 and fp.zero_ref == 2.6
    seats = DP._band_seats(fp, _surface)
    by_band = {fp.plates.band_of(*fp.to_frame(s[1][0], s[1][1])): s for s in seats}
    # band zero = mean(ground - top) - the deck's authored zero: the north
    # plate (ground 3.0 / 4.0, top 1.5) at 2.0 -> 2.0 - 2.6; no grade cap,
    # so no warp
    north = next(s for s in seats if s[1] is not None and s[1][2] in (3.0, 4.0))
    assert abs(north[0] - (2.0 - 2.6)) < 1e-9 and north[2] == ()
    assert len(by_band) == 2


def test_a_graded_plate_warps_between_its_end_lines():
    fp = TB.floor_frame_plates([_member()], _records(cap=0.1), 2.0)
    seats = DP._band_seats(fp, _surface)
    south = next(s for s in seats if s[1] is not None and s[1][2] in (3.5, 4.5))
    # (3.5 - 1.5, 4.5 - 2.5) = (2.0, 2.0): flush already, one zero
    assert south[2] == () and abs(south[0] - (2.0 - 2.6)) < 1e-9
    fp2 = TB.floor_frame_plates([_member()], [
        {"id": "dsf:obj1", BANDS_KEY: _rec(2.6, [
            _plate(0.0, 13.0, 1.5, 1.5), _plate(-100.0, -40.0, 1.5, 1.5, 0.1)])}], 2.0)
    seats = DP._band_seats(fp2, _surface)
    south = next(s for s in seats if s[1] is not None and s[1][2] in (3.5, 4.5))
    # end lines 1 m apart in ground over 36 m (under the cap): the track
    # runs from end 0 (x -18) to end 1 (x +18), each on its own ground
    (kind, ((xa, _za, da), (xb, _zb, db))), = south[2]
    assert kind == "track" and xa < 0 < xb and abs((db - da) - 1.0) < 1e-6


def test_a_rider_in_its_own_frame_rides_the_same_bands():
    """A rider row 10 m east of the deck's origin is cut at the same gap
    (its own frame) and rides the deck's zeros off its own authored zero."""
    m = _member("dsf:obj2", tuple(authored_ll(*ORIGIN, 0.0, 10.0, 0.0)))
    fp = TB.floor_frame_plates([m], _records(), 2.0)
    deck = TB.floor_frame_plates([_member()], _records(), 2.0)
    assert [round(c, 6) for c in fp.plates.cuts] == [round(c, 6) for c in deck.plates.cuts]
    assert abs(fp.plates.band_of(-10.0, 5.0) - deck.plates.band_of(0.0, 5.0)) == 0


def test_no_bands_record_is_no_trench_band():
    assert TB.floor_frame_plates([_member("dsf:obj9")], _records(), 2.0) is None

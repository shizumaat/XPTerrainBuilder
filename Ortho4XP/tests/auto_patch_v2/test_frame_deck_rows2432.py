"""#2432 follow-up (lane l2432b, spec ``frame-deck-rows-l2432b-20261211``):
a pack cut's frame deck row whose unit member holds no parts is seated by
its own deck pieces over the cut (``airport/frame_deck_rows``), never kept
whole at the frame's zero.  ``cut_deck_seat.cut_seats`` and the band writer
are stubbed: what is pinned is which rows are taken and how the seats are
grouped and banded."""
from __future__ import annotations

import types

import pytest
from auto_patch_v2.airport import cut_deck_seat as CDS
from auto_patch_v2.airport import frame_deck_rows as FDR
from auto_patch_v2.airport.object_floor import BANDS_KEY, FRAME_SEAT
from auto_patch_v2.geom.place_matrix import authored_ll

LAT, LON = 37.9, 23.9
RING = ((37.89, 23.89), (37.89, 23.91), (37.91, 23.91), (37.91, 23.89))


def _box(z0, z1):
    """A plan box ``(lat0, lon0, lat1, lon1, slab_y)`` over authored z0..z1."""
    a = authored_ll(LAT, LON, 0.0, -5.0, z0)
    b = authored_ll(LAT, LON, 0.0, 5.0, z1)
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]), -1.0)


def _case(monkeypatch, seats, *, parts=(), extra=None):
    row = types.SimpleNamespace(def_path="T/deck.obj", lat=LAT, lon=LON, heading_deg=0.0)
    dump = types.SimpleNamespace(placements=[row])
    rec = {"id": "dsf:obj0", "resource": "T/deck.obj", "seat": FRAME_SEAT,
           "elevation": 77.35, CDS.CUT_RING: RING, **(extra or {})}
    m = types.SimpleNamespace(id="dsf:obj0", parts=parts, origin=(LAT, LON))
    units = [types.SimpleNamespace(members=(m,), anchor=(LAT, LON))]
    monkeypatch.setattr(CDS, "cut_seats", lambda *a, **k: list(seats))
    calls = []

    def _write(i, r, band, path, elev, counts, out, key, why, cite):
        calls.append(band)
        return True
    monkeypatch.setattr(FDR, "write_bands", _write)
    got = FDR.frame_deck_rows(dump, [rec], units, None, "/nowhere", step_m=2.0,
                              on_fraction=0.5, tol_m=0.3)
    return got, calls


def test_one_seat_is_a_plain_row_seat_at_the_pieces_mean_zero(monkeypatch):
    got, calls = _case(monkeypatch, [(_box(0, 10), 76.2), (_box(12, 20), 76.3)])
    assert not calls and [m.elevation for m in got.msl] == [pytest.approx(76.25)]
    assert got.msl[0].why == "frame_deck_seat" and got.rows == {0}


def test_two_crossings_are_two_bands_cut_in_the_gap(monkeypatch):
    _got, calls = _case(monkeypatch, [(_box(0, 10), 76.25), (_box(1500, 1520), 79.44)])
    (band,) = calls
    assert [z for z, _b, _w in band] == [pytest.approx(76.25), pytest.approx(79.44)]
    (ux, uz, lo0, hi0), (_ux, _uz, lo1, hi1) = band[0][1], band[1][1]
    assert abs(uz) == pytest.approx(1.0, abs=1e-6) and hi0 == lo1
    assert 10.0 < abs(hi0) < 1500.0 and lo0 < -1e6 and hi1 > 1e6


@pytest.mark.parametrize("seats,parts,extra,why", [
    ([(_box(0, 10), 76.0), (_box(5, 15), 79.0)], (), None, "frame_decks_refused"),
    ([], (), None, "frame_decks_unseated"),
    ([(_box(0, 10), 76.0)], ("p",), None, None),
    ([(_box(0, 10), 76.0)], (), {BANDS_KEY: {"pieces": []}}, None),
])
def test_rows_left_at_the_frame_zero(monkeypatch, seats, parts, extra, why):
    got, calls = _case(monkeypatch, seats, parts=parts, extra=extra)
    assert not got.rows and not calls
    assert (got.counts.get(why) == 1) if why else not got.counts

"""#2431 twins: A DECK AN AIRCRAFT PASSES UNDER IS NO AIRSIDE HARD DECK.  KPHX's SkyTrain
(one pack object, its train bridge an ``ATTR_hard_deck`` slab at y +29.5
over the taxiway the aircraft run UNDER it) was claimed as a class-A deck
(RULINGS 2026-10-22n): the taxiway's pavement "runs across" its plan, so
both the planar stage (``planar/deck_bridge``) and the object stage
(``airport/airside_deck_seat.airside_zero``) seated its top flush on the
taxiway at zero 315.25, burying the guideway.  At the zero its author gave
it the deck stands +28.4 / +30.5 m over the ground at its two end lines;
one rule now refuses it at both stages: a deck whose top stands higher than
the tallest aircraft tail (``[common.eat] tail_height_m``, code F 24.4 m)
over both its end lines is one aircraft pass under, never one they drive
onto.  Not a storey: the DEM blurs a road cut under a real taxiway deck by
metres (LFPG ``H17``-``H19``: +7.0 / +7.3 m over it at their authored
zeros), and those stay class A."""
from __future__ import annotations

import types

import test_deck_bridge1671 as T
from auto_patch_v2.airport import airside_deck_seat as ADS
from auto_patch_v2.airport import obj8 as O
from auto_patch_v2.law import Law
from auto_patch_v2.planar import deck_bridge as DB

LAW = Law.for_airport("")


def test_the_number_is_the_laws_tallest_tail():
    tails = LAW.tables.common.eat.tail_height_m.by_letter
    assert ADS.aircraft_tail_max_m() == max(tails.values()) == 24.4


def _airport(ground):
    """The bridge world's airport with a flat design ground ``ground``."""
    dem = types.SimpleNamespace(z_many=lambda xs, ys: [ground] * len(xs),
                                z=lambda x, y: ground)
    return types.SimpleNamespace(frame=T.FRAME, dem=dem)


def _planar(tmp_path, ground):
    o = T._placed(T._deck(tmp_path), "dsf:obj7")         # zero 100, deck top y 6
    return DB.deck_bridges([o], O.ResourceCache(T.THICK), T._classification(),
                           _airport(ground), LAW)


def test_planar_a_deck_meeting_the_taxiway_at_its_end_lines_is_a_bridge(tmp_path):
    """The taxiway at the deck's top (106) at both end lines: a bridge; a
    deck over a DEM that blurs the cut under it (100: +6 m, LFPG's taxiway
    decks read +7 m) is still one -- no aircraft passes under 6 m."""
    (db,), notes = _planar(tmp_path, 106.0)
    assert not any("ELEVATED" in n for n in notes) and db.family == "taxi"
    (tmp_path / "b").mkdir()
    (db,), notes = _planar(tmp_path / "b", 100.0)
    assert db.object_id == "dsf:obj7" and not any("ELEVATED" in n for n in notes)


def test_planar_a_deck_over_the_tallest_tail_is_refused(tmp_path):
    """The taxiway 20 m under the deck's zero (80): its top stands +26 m
    over both end lines at the zero its author gave it, over the tallest
    tail (24.4) -- aircraft pass under it, none drives onto it.  No
    DeckBridge, so no plate, no deck anchors, no end-line rows and no cut
    under it."""
    got, notes = _planar(tmp_path, 80.0)
    assert got == ()
    assert any("an ELEVATED deck" in n and "+26.00 / +26.00" in n and "#2431" in n
               for n in notes)


def test_planar_without_a_dem_nothing_is_refused(tmp_path):
    (db,), _n = T._read(tmp_path)
    assert db.object_id == "dsf:obj7"


RING = ((40.0, -3.0), (40.0, -2.9998), (40.0002, -2.9998), (40.0002, -3.0))


def _surface(taxi_z):
    """The taxiway runs north-south across the deck ring at ``taxi_z``, the
    ground under the ring at 96.2."""
    class Roles:
        def roles_many(self, la, lo):
            return ["primary_parallel" if (a <= 40.0 + 1e-9 or a >= 40.0002 - 1e-9)
                    else "service_road" for a in la]

    def surface(la, lo):
        return taxi_z if (la <= 40.0 + 1e-9 or la >= 40.0002 - 1e-9) else 96.2
    surface.roles = Roles()
    return surface


def _deck_member():
    return types.SimpleNamespace(deck_kind="flag", deck_top_y=29.5, deck_datum_z=99.7,
                                 deck_ring=RING, resource="objects/train.obj", zero_y=0.0)


def test_object_stage_a_deck_over_the_tallest_tail_is_not_class_a():
    """The witness path (a flag deck over airside, no plate): at its
    authored zero 100 the top (+29.5) stands 29.5 m over the taxiway at both
    end lines -> no class-A zero, counted; the class-A zero it was given
    (100 - 29.5 = 70.5, the guideway buried) is gone."""
    counts: dict = {}
    m = _deck_member()
    assert ADS.airside_zero(m, (), _surface(100.0), 2.0, None, counts,
                            authored_zero=100.0) is None
    assert counts == {"airside_deck_elevated": 1}
    # the control: without the authored zero (a plan before Unit.anchor_z)
    got = ADS.airside_zero(m, (), _surface(100.0), 2.0, None, {})
    assert got is not None and abs(got[0] - 70.5) < 1e-9


def test_object_stage_a_deck_flush_with_its_end_lines_stays_class_a():
    """Authored with its top at the taxiway (zero 70.5 + 29.5 = 100): the
    deck meets the ground at both end lines, so it is class A as before;
    the frame call carries the authored zero through."""
    counts: dict = {}
    got = ADS.airside_zero(_deck_member(), (), _surface(100.0), 2.0, None, counts,
                           authored_zero=72.0)              # +1.5 m: under any tail
    assert got is not None and abs(got[0] - 70.5) < 1e-9 and not counts
    st = types.SimpleNamespace(m=_deck_member(), bridge=["objects/train.obj"])
    assert ADS.airside_frame([st], (), _surface(100.0), {}, 2.0, authored_zero=72.0)
    frame_counts: dict = {}
    assert ADS.airside_frame([st], (), _surface(100.0), frame_counts, 2.0,
                             authored_zero=100.0) is None
    assert frame_counts == {"airside_deck_elevated": 1}


def test_a_plated_deck_is_the_planar_stages_decision():
    """A deck the planar stage published a plate for (it met the ground at
    its end lines there) is read off the plate alone: the object stage does
    not judge it a second time."""
    m = types.SimpleNamespace(plate_kind="deck", plate_y=29.5,
                              plate_stations=((40.0, -3.0), (40.0002, -3.0)))
    zero, _where, _seat = ADS.airside_zero(m, (), lambda la, lo: 100.0,
                                           authored_zero=100.0)
    assert abs(zero - 70.5) < 1e-9

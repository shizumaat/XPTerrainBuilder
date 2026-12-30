"""#2156 / #2363 (owner 2026-11-18T03:30Z, 2026-12-01T17:06Z): a pack's hard
plate over the water -- a runway pier, a taxiway bridge between two islands --
is a deck: no ground under it, every trend blind in it, the pavement meeting
it held at its top, and a threshold standing on it a witness.  Synthetic
island-deck-island, no corpus."""
import os
import sys
import types

from shapely.geometry import LineString, Point

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from auto_patch_v2.constraints import water_deck as CW  # noqa: E402
from auto_patch_v2.constraints.deck_anchor import blind, deck_holes  # noqa: E402
from auto_patch_v2.law import Law  # noqa: E402
from auto_patch_v2.model.water_deck import DeckLandfall, WaterDeck  # noqa: E402

LAW = Law.load()


def _quad(x0, x1, y0, y1, z0, z1):
    """Two hard triangles over the plan box (frame x east, y north; authored
    z is south), the top running ``z0`` -> ``z1`` along x."""
    a, b = (x0, z0, -y0), (x1, z1, -y0)
    c, d = (x0, z0, -y1), (x1, z1, -y1)
    return [[a, b, c], [b, d, c]]


_DECK = _quad(-2.0, 302.0, -25.0, 25.0, 7.0, 11.0)


def test_the_landfall_holds_the_pavement_at_the_plate():
    deck = WaterDeck("dsf:obj1", "p.obj", ((0., -25.), (300., -25.), (300., 25.), (0., 25.)), (),
                     (DeckLandfall(((300., -25., 10.), (300., 25., 10.5)), "09/27"),))
    vx = {1: ((300.0, 0.0), (1,)), 2: ((300.0, 20.0), (1,)), 3: ((310.0, 0.0), (1,)),
          4: ((300.0, 24.0), (2,))}
    pm = types.SimpleNamespace(
        water_decks=(deck,), decks=(), structures=(),
        faces={1: types.SimpleNamespace(role="runway", ref="09/27"),
               2: types.SimpleNamespace(role="graded_strip", ref="z")},
        vertices={v: types.SimpleNamespace(xy=xy, incident_faces=f)
                  for v, (xy, f) in vx.items()})
    (a,) = CW.anchors(pm, LAW, {"09/27": [1, 3]})
    assert a.v == 1 and a.stations == (1, 2) and a.absolute and a.family == "runway"
    assert a.station_tops == (10.25, 10.45) and a.z_m == 10.25
    inside = blind(deck_holes(pm))
    assert inside((150.0, 0.0)) and not inside((310.0, 0.0))
    assert LineString([p[:2] for p in deck.landfalls[0].line]).distance(Point(300, 0)) == 0.0

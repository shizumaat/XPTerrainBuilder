"""Twin of ``tools/ground_zone_read.py`` (spec groundside-free-20261210 R0/R1):
a kerb 10 m over flat ground on a straight road joins the floor at
200 m (5 %), 100 m (10 %), 50 m (20 %); a second rigid level 4 m off it
10 m along the route is a conflict at 10 % and 20 %; a deck is walked but
never meets the floor; a kerb is a witness (a landing's edge, a road that
ends at a pad), a node deep inside a landing is no kerb."""
import collections
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import shapely

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ground_zone_read as g  # noqa: E402


def _line(n=80, extra=None, deck=()):
    kind = np.zeros(n, int)
    sfid = np.full(n, -1)
    lvl = np.full(n, np.nan)
    kind[0], sfid[0], lvl[0] = g.KERB, 7, 10.0
    if extra is not None:
        i, z = extra
        kind[i], sfid[i], lvl[i] = g.AIRSIDE, 9, z
    for i in deck:
        kind[i] = g.DECK
    adj = collections.defaultdict(list)
    for i in range(n - 1):
        adj[i].append((i + 1, 5.0))
        adj[i + 1].append((i, 5.0))
    return dict(nxy=np.c_[np.arange(n) * 5.0, np.zeros(n)], inside=np.ones(n, bool),
                kind=kind, sfid=sfid, lvl=lvl, dem=np.zeros(n), adj=adj,
                boundary=np.zeros(n, bool), host=np.array(["ribbon"] * n),
                hostfid=np.full(n, -1))


def test_run_per_cap():
    t = g.kerb_table(_line(), [0], 10.0)
    assert t["5"]["floor_m"] == 200.0
    assert t["10"]["floor_m"] == 100.0
    assert t["20"]["floor_m"] == 50.0
    assert t["10"]["joinable"] and not t["10"]["conflicts"]


def test_rigid_conflict_blocks():
    t = g.kerb_table(_line(extra=(2, 14.0)), [0], 10.0)
    assert t["20"]["conflicts"] == [9] and t["10"]["conflicts"] == [9]
    assert not t["20"]["joinable"]


def test_deck_is_walked_never_the_floor():
    t = g.kerb_table(_line(deck=range(1, 13)), [0], 10.0)
    assert t["deck"] and t["free_route"]
    assert t["20"]["floor_m"] == 65.0            # first free node past the deck
    assert t["5"]["floor_m"] == 200.0


def test_network_from_kerb_only():
    nw = g.network(_line(), 3.0)
    assert nw["source_faces"] == 1
    assert 180.0 <= nw["network_m"] <= 200.0
    assert g.network(_line(), 12.0)["network_m"] == 0
    G = _line(extra=(40, 30.0))                  # an airside contact seeds nothing
    G["kind"][0], G["sfid"][0] = g.FREE, -1
    assert g.network(G, 3.0)["source_faces"] == 0


def test_pad_is_not_airside():
    F = collections.namedtuple("F", "side role")
    assert g.is_airside(F("airside", "apron"))
    assert not g.is_airside(F("airside", "building"))


def test_kerb_is_a_witness():
    """Landing 0..40 x 0..40 (face 1), block 100..140 (face 2); road A runs
    across the landing; road B ends 2 m short of the block; road C passes
    2 m from the block and goes on (no witness: free)."""
    pm = NS(faces={1: NS(ref="b5/landing0", ring=(1, 2, 3, 4)),
                   2: NS(ref="b5", ring=(5, 6, 7, 8))})
    poly = {1: shapely.box(0, 0, 40, 40), 2: shapely.box(100, 0, 140, 40)}
    rig = {1: "held_landing", 2: "held_block"}
    a = [(x, 20.0) for x in range(-10, 51, 5)]
    b = [(80.0, 20.0), (90.0, 20.0), (98.0, 20.0)]
    c = [(90.0, 42.0), (120.0, 42.0), (150.0, 42.0)]
    nxy = np.array(a + b + c, float)
    ia, ib = list(range(len(a))), list(range(len(a), len(a) + 3))
    ic = list(range(len(a) + 3, len(nxy)))
    ways = {1: ia, 2: ib, 3: ic}
    ends = [(w[0], k) for k, w in ways.items()] + [(w[-1], k) for k, w in ways.items()]
    face, wit = g.kerb_witness(pm, nxy, ends, ways, rig, poly, 3.5)
    assert wit[ia.index(2)] == "landing" and face[ia.index(2)] == 1      # x = 0
    assert wit[ia.index(6)] == "on_landing"                                # x = 20
    assert wit[ib[-1]] == "end" and face[ib[-1]] == 2
    assert wit[ib[0]] == ""
    assert all(wit[i] == "" for i in ic)

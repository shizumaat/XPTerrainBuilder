"""Twin of ``tools/ground_zone_read.py`` (spec groundside-free-20261210 R0):
a kerb 10 m over flat ground on a straight road joins the floor at
200 m (5 %), 100 m (10 %), 50 m (20 %); a second rigid level 4 m off it
10 m along the route is a conflict at 10 % and 20 %."""
import collections
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ground_zone_read as g  # noqa: E402


def _line(n=80, extra=None):
    kind = np.zeros(n, int)
    sfid = np.full(n, -1)
    lvl = np.full(n, np.nan)
    kind[0], sfid[0], lvl[0] = 1, 7, 10.0
    if extra is not None:
        i, z = extra
        kind[i], sfid[i], lvl[i] = 2, 9, z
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


def test_network_from_kerb():
    nw = g.network(_line(), 3.0, kerb_only=True)
    assert nw["source_faces"] == 1
    assert 180.0 <= nw["network_m"] <= 200.0
    assert g.network(_line(), 12.0)["network_m"] == 0


def test_pad_is_not_airside():
    F = collections.namedtuple("F", "side role")
    assert g.is_airside(F("airside", "apron"))
    assert not g.is_airside(F("airside", "building"))

"""The feet rows of a pad under a sloped building read the pad's own plane
(#2274), and the ``.agp`` file's draped rows."""
from __future__ import annotations

import math

import pytest
from auto_patch_v2.airport import agp_pieces as AP
from auto_patch_v2.constraints import pads
from auto_patch_v2.geom import pad_base_slope as PBS
from auto_patch_v2.model.constraints import Source

# ── the placed body and the pad ──────────────────────────────────────────


def test_the_feet_rows_read_the_pads_own_plane():
    xy = {1: (-20.0, 0.0), 2: (20.0, 0.0), 3: (0.0, 10.0), 4: (0.0, -30.0)}
    field = PBS.SlopeField(-0.02, 0.0, 0.0, 0.0, 0.02, 0.02, "t",
                           ((-10.0, 5.0, 0.15, 0.7), (10.0, 5.0, -0.25, math.inf)))
    rows = pads._feet_rows(xy, [1, 2, 3, 4], [1, 2, 3], field, Source("t", "r", ()), 0.02)
    z = {v: 100.0 - 0.02 * x + 0.01 * y for v, (x, y) in xy.items()}
    got = [(sum(k * z[v] for v, k in r.terms), r.hi) for r in rows]
    assert [v for v, _ in got] == pytest.approx([-0.25, 0.25, 0.15])
    assert [h for _, h in got] == pytest.approx([-0.17, 0.68, 0.23])
    assert all(v != 4 for r in rows for v, _k in r.terms)      # the airside rim's plane


# ── the .agp read ────────────────────────────────────────────────────────

AGP = ("A\n1000\nAG_POINT\n\nTEXTURE t.dds\nTEXTURE_SCALE 256 256\nTEXTURE_WIDTH 256\n"
       "OBJECT a.obj\nOBJECT b.obj\nTILE 0 0 256 256\nANCHOR_PT 128 64\n"
       "OBJ_DRAPED 128 64 0 1\nOBJ_DELTA 130 64 90 2.5 0\nOBJ_DRAPED 128 74 90 0\n")


def test_the_draped_rows_are_read_and_never_placed(tmp_path):
    p = tmp_path / "t.agp"
    p.write_text(AGP, encoding="utf-8", newline="\n")
    agp = AP.read_agp(str(p))
    assert agp.draped == ((128.0, 64.0, 0.0, 1), (128.0, 74.0, 90.0, 0))
    assert agp.deltas == ((130.0, 64.0, 90.0, 2.5, 0),)
    assert [q.height for q in AP.placed_pieces(agp, 10.0, 0.0, 30.0)] == [2.5]
    assert "OBJ_DRAPED 128 64 0 1" in AP.lifted_text(AGP, 1.0, "# note")

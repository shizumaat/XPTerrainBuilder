"""Twins for the G3b group pad mint (``classify/group_pad_mint``; spec
beta12-seating-core §4.2 G3b, RULINGS 2026-12-08o/p/q): a seated group no
pad holds gets its root footprint; never on the airside's frontage, never
on another pad, never under the one minimum floor area, never an excepted
class or a sloped base.  Headless: a synthetic airport namespace."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

from shapely.geometry import box

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from auto_patch_v2.classify import group_pad_mint as GM  # noqa: E402
from auto_patch_v2.law import Law  # noqa: E402
from auto_patch_v2.model import group_record as M  # noqa: E402

#: 1 m in degrees of latitude / longitude at the synthetic frame (identity)
_D = 1.0


def _rec(gid, x0, y0, w, h, cls="building", sloped=False):
    ring = ((y0, x0), (y0, x0 + w), (y0 + h, x0 + w), (y0 + h, x0), (y0, x0))
    root = M.Level("root", 0.0, w * h, 1, (ring,), 0.0, 0.0, 0.0, "none", True, "root:own",
                   None, (y0, x0))
    return M.GroupRecord(gid, cls, (gid,), (f"dsf:obj{gid}",), (), levels=(root,),
                         sloped_base=sloped, at=(y0, x0))


def _airport(recs):
    frame = SimpleNamespace(entry=lambda: (lambda lon, lat: (lon, lat)))
    return SimpleNamespace(group_records=tuple(recs), frame=frame)


def test_a_group_with_no_pad_gets_its_root_footprint():
    got = GM.group_pad_pieces(_airport([_rec(1, 0, 0, 20, 20)]), Law.load(), [], None)
    assert [g for g, _p in got] == [1] and abs(got[0][1].area - 400.0) < 1e-6
    assert GM.GROUP_PADS["minted"] == 1


def test_the_mint_keeps_off_the_airside_other_pads_and_small_and_excepted():
    recs = [_rec(1, 0, 0, 20, 20),            # 1 m off the apron: fronting
            _rec(2, 100, 0, 20, 20),          # under an existing pad: has one
            _rec(3, 200, 0, 5, 5),            # 25 m2: under the minimum
            _rec(4, 300, 0, 20, 20, cls="soft"),
            _rec(5, 400, 0, 20, 20, sloped=True),
            _rec(6, 500, 0, 20, 20)]          # minted
    apron = box(-10, -10, -1, 30)
    got = GM.group_pad_pieces(_airport(recs), Law.load(), [box(95, -5, 125, 25)], apron)
    assert [g for g, _p in got] == [6]
    n = GM.GROUP_PADS
    assert (n["fronting"], n["has_pad"], n["sloped"], n["minted"]) == (1, 1, 1, 1)
    assert n["groups"] == 5                   # the soft group is excepted

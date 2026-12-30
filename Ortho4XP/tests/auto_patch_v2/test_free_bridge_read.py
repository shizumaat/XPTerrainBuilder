"""#2065 R2 twins (spec ``2065-bridge-class-A1.md`` §A4 S1 / S2 / S4): the
pack-stage read of a free bridge (``planar/free_bridge``) on a synthetic
pack, the planar stage's precedence (``admitted``), the publication of its
route ends on the rebake plan member (``published`` ->
``rebake_plan.with_free``) and the plan's round trip."""
from __future__ import annotations

import types

from auto_patch_v2.planar import free_bridge as FBR
from shapely.geometry import Polygon
from shapely.geometry import box as _box


def _two_deck_bridge(tmp_path):
    """Two free decks of ONE frame (one bridge) and a lamp standing on deck
    B; deck A's own ring does not hold the lamp."""
    from auto_patch_v2.model.free_bridge import FreeBridge, FreeDeck
    a = FreeDeck("dsf:a", ((-30.0, -6.0), (0.0, -6.0), (0.0, 6.0), (-30.0, 6.0)), (2,), ())
    b = FreeDeck("dsf:b", ((0.0, -6.0), (30.0, -6.0), (30.0, 6.0), (0.0, 6.0)), (2,), ())
    fb = FreeBridge("free:dsf:a", ("dsf:a", "dsf:b", "dsf:lamp"), (a, b))
    lamp = types.SimpleNamespace(id="dsf:lamp", plan_bbox=_box(10.0, 1.0, 11.0, 2.0))
    deck = [types.SimpleNamespace(id=d.object_id, plan_bbox=_box(*Polygon(d.ring).bounds))
            for d in (a, b)]
    return fb, deck + [lamp]


class _Roles:
    """Every cell under the lamp reads ``building`` (22n's witness)."""

    def at_xy(self, xy):
        return "building" if 9.0 < xy[0] < 12.0 else "apron"


def test_22n_reads_the_union_of_the_frames_free_decks(tmp_path, monkeypatch):
    """A2: a lamp on deck B of a two-deck bridge is inside the bridge."""
    from auto_patch_v2.planar import deck_bridge as DB
    fb, objs = _two_deck_bridge(tmp_path)
    monkeypatch.setattr(DB, "CellRoles", lambda _c, _a: _Roles())
    kept, notes = FBR.admitted((fb,), objs, object(), None)
    assert kept == (fb,), notes

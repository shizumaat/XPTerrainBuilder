"""Guideway rule I: a line node stands LEVEL at its unit's authored zero."""
import dataclasses as dc
from types import SimpleNamespace as NS

from auto_patch_v2.airport import line_node_seat as L
from auto_patch_v2.airport import open_frame_seat, placement_file


@dc.dataclass(frozen=True)
class _A:
    surface_z: float | None
    y_zero: float
    offset: tuple
    reason: str


@dc.dataclass(frozen=True)
class _B:
    body_id: int
    anchor: _A


@dc.dataclass(frozen=True)
class _R:
    bodies: tuple


def test_i_unit_zero_is_the_ground_at_the_anchor_plus_the_lift():
    u = NS(anchor=(47.0, -122.0), agl_m=0.12)
    assert L.unit_zero(u, lambda la, lo: 339.0) == 339.12
    assert L.unit_zero(u, None) is None
    assert L.unit_zero(u, lambda la, lo: None) is None


def test_i_line_node_bodies_stand_level_at_one_zero(monkeypatch):
    monkeypatch.setattr(placement_file, "named_body",
                        lambda m, b, **kw: dc.replace(b, **kw))
    # two bodies of one node on ground 2 m apart, seated by their piers
    a = _B(0, _A(339.0, -13.23, (0.0, -13.23, 0.0), "group zero"))
    b = _B(1, _A(341.0, -13.23, (0.0, -13.23, 0.0), "group zero"))
    other = _B(2, _A(339.0, -13.23, (0.0, -13.23, 0.0), "group zero"))
    out = open_frame_seat.at_zero(_R((a, b, other)), None, 339.12,
                                  lambda x: x.body_id < 2, L.REASON)
    za = [x.anchor.surface_z - x.anchor.y_zero for x in out.bodies[:2]]
    assert za == [339.12, 339.12]
    assert out.bodies[0].anchor.reason.startswith(L.REASON)
    assert out.bodies[2] == other

"""Guideway rule I: a line node stands at its authored zero (line_node_seat)."""
import dataclasses as dc

from auto_patch_v2.airport import line_node_seat as L
from auto_patch_v2.airport import placement_file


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


def test_i_a_line_node_body_stands_at_its_authored_zero(monkeypatch):
    monkeypatch.setattr(placement_file, "named_body",
                        lambda m, b, **kw: dc.replace(b, **kw))
    # a pier authored 13.23 m under the unit's zero, seated by its feet
    pier = _B(0, _A(339.0, -13.23, (0.0, -13.23, 0.0), "group zero"))
    other = _B(1, _A(339.0, -13.23, (0.0, -13.23, 0.0), "group zero"))
    out = L.seat_at_authored(_R((pier, other)), None, lambda b: b.body_id == 0, 0.12)
    a0, a1 = out.bodies[0].anchor, out.bodies[1].anchor
    assert a0.y_zero == -0.12 and a0.offset[1] == -0.12
    assert a0.reason.startswith(L.REASON)
    assert a1 == other.anchor


def test_i_a_body_with_no_surface_is_left_alone(monkeypatch):
    monkeypatch.setattr(placement_file, "named_body",
                        lambda m, b, **kw: dc.replace(b, **kw))
    b = _B(0, _A(None, -13.23, (0.0, -13.23, 0.0), "x"))
    assert L.seat_at_authored(_R((b,)), None, lambda _b: True, 0.0).bodies == (b,)

"""THE WALL LINES UNDER A HARD DECK, as plan numbers (owner RULINGS
2026-10-30f (3)): the face lines a frame's vertical faces stand on across
the road, and which of them is the INNER face on each side of the deck's
middle.  ``planar/deck_walls`` reads the faces off the frame's geometry;
this leaf holds the pure arithmetic on them, so ``model/deck_bank`` (read
by ``constraints``, which may not import ``planar``) and the planar cut
(``planar/deck_bridge._walled_trench``) answer "walled or banked" with ONE
derivation.  Pure numbers; nothing here names a pack or an airport.
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

__all__ = ["CutFace", "Face", "Floor", "inner_faces", "project_span", "stretch_pair", "wall_lines"]

#: face lines closer than this across the road are one line (metres)
_LINE_BIN_M = 0.5
#: a face line is a wall when it covers this share of the stretch asked
_COVER_MIN = 0.5

#: one wall face: ``(u across the road, s0, s1 along it)`` (frame metres)
Face = tuple[float, float, float]
#: one near-horizontal solid at the frame's bottom (K2,
#: kord-trench-frame-spec): ``(u_lo, u_hi, s0, s1)`` (frame metres)
Floor = tuple[float, float, float, float]
#: a plan point / direction (metres)
XY = tuple[float, float]


@_dc.dataclass(frozen=True)
class CutFace:
    """A stretch of a cut's outline along which the pack draws a face (#2356;
    ``geom/cut_lines``): the outline places ``t0`` .. ``t1`` of its first
    and last station (counter-clockwise; past the start when ``t1 < t0``),
    ``closed`` the whole way round; the lines ``face``, ``low`` and ``high``
    (frame metres, the wall on their RIGHT; a closed line repeats its first
    point); the wall's least and median thickness (0 a single face), and how
    far its top stops under the ground at worst."""

    t0: float
    t1: float
    closed: bool
    face: tuple[XY, ...]
    low: tuple[XY, ...]
    high: tuple[XY, ...]
    thickness_min_m: float = 0.0
    thickness_m: float = 0.0
    uncovered_m: float = 0.0
    #: a walled cut's: the parts of ``high`` along which the wall's top reaches
    #: the ground, ``(t0, t1, line)`` each; the rim goes onto no other part
    flush: tuple[tuple[float, float, tuple[XY, ...]], ...] | None = None
    #: the wall's outer top edge, ``(x, y, z)`` in order; none where a station
    #: has none (a solid) or a building's rim stays
    crest: tuple[tuple[float, float, float], ...] = ()


def _covered(faces: _t.Sequence[Face], s0: float, s1: float) -> float:
    """The share of ``[s0, s1]`` the faces' along-road spans cover."""
    iv = sorted((max(s0, a), min(s1, b)) for _u, a, b in faces if b > s0 and a < s1)
    got, end = 0.0, s0
    for a, b in iv:
        if b > end:
            got += b - max(a, end)
            end = b
    return got / (s1 - s0) if s1 > s0 else 0.0


def _floor_extent(floor: "_t.Sequence[Floor] | None", s0: float, s1: float
                 ) -> "tuple[float, float] | None":
    """``(f_lo, f_hi)``: the extent across the road of the frame's floor
    solids standing on ``[s0, s1]`` (K2), or ``None`` where it models none."""
    got = [(a, b) for a, b, t0, t1 in floor or () if t1 > s0 and t0 < s1]
    if not got:
        return None
    return min(a for a, _b in got), max(b for _a, b in got)


def _at_floor_edge(walls: _t.Sequence[float], ext: "tuple[float, float]"
                   ) -> tuple["float | None", "float | None"]:
    """K2: the wall line standing at each edge of the floor ``ext`` -- the
    least line ``>= f_lo - bin`` and the greatest ``<= f_hi + bin``."""
    a = [u for u in walls if u >= ext[0] - _LINE_BIN_M]
    b = [u for u in walls if u <= ext[1] + _LINE_BIN_M]
    ua, ub = (min(a) if a else None), (max(b) if b else None)
    return (ua, ub) if ua is not None and ub is not None and ua < ub else (None, None)


def _wall_parts(walls: _t.Sequence[float], ext: "tuple[float, float] | None"
               ) -> tuple[list[float], list[float]]:
    """``(walls, dividers)`` of the wall lines (K2): a line with the frame's
    floor ``ext`` on both sides of it is a DIVIDER (a pier standing in the
    trench), never a wall; with no floor every line is a wall."""
    if ext is None:
        return list(walls), []
    lo, hi = ext[0] + _LINE_BIN_M, ext[1] - _LINE_BIN_M
    return ([u for u in walls if not lo < u < hi], [u for u in walls if lo < u < hi])


def inner_faces(faces: _t.Sequence[Face], s0: float, s1: float, u_mid: float,
                reach: "tuple[float, float] | None" = None,
                floor: "_t.Sequence[Floor] | None" = None
                ) -> tuple["float | None", "float | None"]:
    """``(u_a, u_b)``: the inner face on each side of ``u_mid`` over the
    stretch ``[s0, s1]`` -- the face line nearest the middle covering
    :data:`_COVER_MIN` of it -- or ``None`` on a side with none.

    #2157 R2 (a deck's floor is under the deck): with ``reach`` (the ring's
    own ``(u_lo, u_hi)``) only faces within :data:`_LINE_BIN_M` of it are
    this deck's walls (a frame's wall under ANOTHER span is not), and the
    cover is measured against the stretch those faces occupy -- the walls'
    own length, never the slopes of the plan past them.  A line that misses
    the cover in its own bin is taken with its neighbour bins (a wall a few
    centimetres out of straight is one wall); a bin that passes alone keeps
    its own line exactly.  Both only ADD walls.

    K2 (kord-trench-frame-spec): with ``floor`` (the frame's near-horizontal
    bottom solids, :data:`Floor`) modelling a floor across the stretch, the
    pair is the wall line at each EDGE of that floor (:func:`_floor_extent`);
    a line with the floor on both sides is a pier, never the trench's wall.
    A frame modelling no floor there keeps the nearest-the-middle pair."""
    if reach is not None:
        lo, hi = reach[0] - _LINE_BIN_M, reach[1] + _LINE_BIN_M
        faces = [f for f in faces if lo <= f[0] <= hi]
        span = _occupied(faces, s0, s1)
        if span is None:
            return None, None
        s0, s1 = span
    walls = _lines(faces, s0, s1, reach is not None)
    ext = _floor_extent(floor, s0, s1)
    if ext is not None:
        ua, ub = _at_floor_edge(walls, ext)
        if ua is not None:
            return ua, ub
    a = [u for u in walls if u < u_mid]
    b = [u for u in walls if u > u_mid]
    return (max(a) if a else None), (min(b) if b else None)


def stretch_pair(faces: _t.Sequence[Face], s0: float, s1: float,
                 own: tuple[float, float], other: tuple[float, float],
                 floor: "_t.Sequence[Floor] | None" = None
                 ) -> tuple["float | None", "float | None"]:
    """The wall pair along the OPEN STRETCH ``[s0, s1]`` between two spans
    of one frame whose own pairs are ``own`` and ``other``, where no single
    line covers it (:func:`inner_faces` read ``None`` on a side).  On each
    side the line is the INNER of the two spans' own lines (the floor never
    runs under a wall top) when either (a) the faces standing between those
    lines (one bin either way) together cover :data:`_COVER_MIN` of the
    stretch -- a wall skewing from one span's line to the other's -- or
    (b) the frame's FLOOR (K2, ``floor``) runs across the stretch out to
    that line: the trench the frame models goes on between the spans
    though it draws no wall there (MEASURED KORD I-190: no wall face on one
    side across the 48.9 m stretch, the road bed's floor out to
    1102.3 m, the two spans' lines 1099.2 / 1102.3 m).  ``None`` on a side
    neither reads."""
    ext = _floor_extent(floor, s0, s1)

    def side(a: float, b: float, inner: float) -> bool:
        lo, hi = min(a, b) - _LINE_BIN_M, max(a, b) + _LINE_BIN_M
        if _covered([f for f in faces if lo <= f[0] <= hi], s0, s1) >= _COVER_MIN:
            return True
        return ext is not None and ext[0] - _LINE_BIN_M <= inner <= ext[1] + _LINE_BIN_M
    ia, ib = max(own[0], other[0]), min(own[1], other[1])
    ua = ia if side(own[0], other[0], ia) else None
    ub = ib if side(own[1], other[1], ib) else None
    return (ua, ub) if ua is None or ub is None or ua < ub else (None, None)


def wall_lines(faces: _t.Sequence[Face], s0: float, s1: float,
               floor: "_t.Sequence[Floor] | None" = None) -> list[float]:
    """Every wall line ``u`` of ``faces`` over ``[s0, s1]``, ascending: a
    line (adjacent bins merged, :func:`inner_faces`) covering
    :data:`_COVER_MIN` of the stretch the faces themselves occupy there
    (#2157 R3, ``planar/deck_span_cut``: a frame's facing wall pairs).
    K2: with ``floor`` the DIVIDERS (:func:`_wall_parts`) are left out --
    a pier is never an end of a wall-pair span."""
    span = _occupied(faces, s0, s1)
    if span is None:
        return []
    lines = sorted(_lines(faces, span[0], span[1], True))
    return _wall_parts(lines, _floor_extent(floor, s0, s1))[0]


def _lines(faces: _t.Sequence[Face], s0: float, s1: float, merge: bool) -> list[float]:
    """The wall lines' ``u`` (:func:`inner_faces`): each bin covering
    :data:`_COVER_MIN` of ``[s0, s1]``, and with ``merge`` each run of weak
    adjacent bins that covers it together."""
    lines: dict[int, list[Face]] = {}
    for f in faces:
        lines.setdefault(int(round(f[0] / _LINE_BIN_M)), []).append(f)
    walls = [_mean_u(fs) for fs in lines.values() if _covered(fs, s0, s1) >= _COVER_MIN]
    if merge:
        walls += [_mean_u(fs) for fs in _merged_runs(lines, s0, s1)
                  if _covered(fs, s0, s1) >= _COVER_MIN]
    return walls


def _mean_u(fs: _t.Sequence[Face]) -> float:
    return sum(f[0] for f in fs) / len(fs)


def _occupied(faces: _t.Sequence[Face], s0: float, s1: float
              ) -> "tuple[float, float] | None":
    """The stretch of ``[s0, s1]`` the faces occupy (least start to
    greatest end, clipped), or ``None`` where none stands on it."""
    iv = [(max(s0, a), min(s1, b)) for _u, a, b in faces if b > s0 and a < s1]
    if not iv:
        return None
    lo, hi = min(a for a, _b in iv), max(b for _a, b in iv)
    return (lo, hi) if hi > lo else None


def _merged_runs(lines: "dict[int, list[Face]]", s0: float, s1: float) -> list:
    """The faces of each run of adjacent bins none of which covers
    :data:`_COVER_MIN` of ``[s0, s1]`` alone (:func:`inner_faces`)."""
    weak = sorted(k for k, fs in lines.items() if _covered(fs, s0, s1) < _COVER_MIN)
    runs: list[list[int]] = []
    for k in weak:
        if runs and k == runs[-1][-1] + 1:
            runs[-1].append(k)
        else:
            runs.append([k])
    return [[f for k in run for f in lines[k]] for run in runs if len(run) > 1]


def project_span(ring, r: XY) -> tuple[float, float]:
    """``(least, greatest)`` of the ring's points projected on ``r``."""
    vals = [q[0] * r[0] + q[1] * r[1] for q in ring]
    return min(vals), max(vals)

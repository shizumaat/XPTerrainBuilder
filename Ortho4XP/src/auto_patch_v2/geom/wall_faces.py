"""A RETAINING WALL'S TWO FACES AND WHAT RUNS ACROSS IT: the plan geometry of
``airport/wall_sides`` (which holds the walls and re-exports both), here for
``constraints``, which import no ``airport``."""
from __future__ import annotations

import math
import typing as _t

from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient

__all__ = ["_wall_faces", "crosses_wall"]


def _wall_faces(poly: Polygon) -> tuple[LineString, LineString] | None:
    """The two long faces of a thin footprint: its ring split at the pair
    of edges no longer than a few widths that halves it best (the ends),
    each face oriented with the footprint on its LEFT.  ``None`` for a
    footprint with no such pair (not thin)."""
    if poly is None or poly.is_empty or poly.geom_type != "Polygon" or poly.length <= 0:
        return None
    g = orient(poly, 1.0)
    cs = list(g.exterior.coords)[:-1]
    n = len(cs)
    if n < 4:
        return None
    wide = 2.0 * g.area / g.length
    lens = [math.dist(cs[i], cs[(i + 1) % n]) for i in range(n)]
    short = [i for i in range(n) if lens[i] <= max(3.0 * wide, wide + 2.0)]
    total = sum(lens)
    best = None
    for a in range(len(short)):
        for b in range(a + 1, len(short)):
            i, j = short[a], short[b]
            if j - i < 2 or (i + n) - j < 2:
                continue
            c1 = sum(lens[i + 1:j])
            c2 = total - c1 - lens[i] - lens[j]
            score = abs(c1 - c2) + lens[i] + lens[j]
            if best is None or score < best[0]:
                best = (score, i, j)
    if best is None:
        return None
    _s, i, j = best
    one = [cs[k % n] for k in range(i + 1, j + 1)]
    two = [cs[k % n] for k in range(j + 1, i + n + 1)]
    if len(one) < 2 or len(two) < 2:
        return None
    return LineString(one), LineString(two)


def crosses_wall(a, b, walls: _t.Sequence[_t.Any], boxes=None) -> bool:
    """The segment ``a``-``b`` runs ACROSS (or into) a wall: it reaches the
    footprint's core (``airport/wall_sides.WallSides.core``) — a vertex on the wall's face
    and its own side's way never do.  ``boxes``: the cores' bounds, row for
    wall, where the caller holds them (#2176); the segment's box is its end
    points', and the line is made only for a wall whose core's box it
    meets."""
    if not walls:
        return False
    ax, ay, bx, by = float(a[0]), float(a[1]), float(b[0]), float(b[1])
    x0, x1, y0, y1 = min(ax, bx), max(ax, bx), min(ay, by), max(ay, by)
    seg = None
    for i, w in enumerate(walls):
        if w.core is None:
            continue
        bx0, by0, bx1, by1 = w.core.bounds if boxes is None else boxes[i]
        if x0 > bx1 or x1 < bx0 or y0 > by1 or y1 < by0:
            continue
        if seg is None:
            seg = LineString([tuple(a), tuple(b)]) if math.dist(a, b) > 1e-9 else Point(a)
        if seg.intersects(w.core):
            return True
    return False

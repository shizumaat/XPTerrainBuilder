"""Small geometry kit: a local east/north metre frame, polygons, distances.

Everything is numpy; points are ``(..., 2)`` arrays of ``(e, n)`` metres
in a :class:`Frame` about a reference lat/lon (equirectangular, exact to
centimetres over an airport).
"""

from __future__ import annotations

import math

import numpy as np

R_EARTH = 6371008.8
M_PER_DEG_LAT = math.pi * R_EARTH / 180.0
FT = 0.3048


class Frame:
    """Local tangent frame at ``(lat0, lon0)``: ``e`` east, ``n`` north, metres."""

    def __init__(self, lat0: float, lon0: float):
        self.lat0, self.lon0 = float(lat0), float(lon0)
        self.kx = M_PER_DEG_LAT * math.cos(math.radians(self.lat0))

    def en(self, lat, lon) -> np.ndarray:
        lat, lon = np.asarray(lat, float), np.asarray(lon, float)
        return np.stack([(lon - self.lon0) * self.kx, (lat - self.lat0) * M_PER_DEG_LAT], -1)

    def ll(self, e, n):
        """``(lat, lon)`` of local points."""
        e, n = np.asarray(e, float), np.asarray(n, float)
        return self.lat0 + n / M_PER_DEG_LAT, self.lon0 + e / self.kx


def bearing_vec(heading_deg: float) -> np.ndarray:
    """Unit ``(e, n)`` of a true heading (clockwise from north)."""
    h = math.radians(heading_deg)
    return np.array([math.sin(h), math.cos(h)])


def heading_of(v) -> float:
    return math.degrees(math.atan2(v[0], v[1])) % 360.0


def ang_diff(a: float, b: float) -> float:
    """Smallest absolute difference of two headings, degrees."""
    return abs((a - b + 180.0) % 360.0 - 180.0)


def rotate_cw(e, n, heading_deg: float):
    """Rotate local points clockwise by ``heading_deg`` (X-Plane heading)."""
    h = math.radians(heading_deg)
    c, s = math.cos(h), math.sin(h)
    e, n = np.asarray(e, float), np.asarray(n, float)
    return e * c + n * s, -e * s + n * c


def flatten_nodes(nodes, closed: bool, steps: int = 8) -> list[tuple]:
    """Flatten apt.dat nodes ``(lat, lon, ctl_lat|None, ctl_lon|None, *rest)``
    to plain ``(lat, lon, *rest)`` points.  A bezier node's control point is
    the forward handle; the backward handle mirrors it (apt.dat rule)."""
    out = []
    n = len(nodes)
    seg_count = n if closed else n - 1
    for i in range(max(seg_count, 0)):
        a, b = nodes[i], nodes[(i + 1) % n]
        p0, p3 = np.array(a[:2], float), np.array(b[:2], float)
        rest = tuple(a[4:])
        if a[2] is None and b[2] is None:
            out.append((p0[0], p0[1], *rest))
            continue
        c1 = np.array(a[2:4], float) if a[2] is not None else p0
        c2 = 2 * p3 - np.array(b[2:4], float) if b[2] is not None else p3
        for k in range(steps):
            t = k / steps
            p = (
                ((1 - t) ** 3) * p0
                + 3 * ((1 - t) ** 2) * t * c1
                + 3 * (1 - t) * t * t * c2
                + t**3 * p3
            )
            out.append((p[0], p[1], *rest))
    if not closed and n:
        out.append((nodes[-1][0], nodes[-1][1], *nodes[-1][4:]))
    return out


def point_in_poly(pts, poly: np.ndarray) -> np.ndarray:
    """Even-odd test of ``pts (m, 2)`` against ring ``poly (k, 2)``."""
    pts = np.asarray(pts, float).reshape(-1, 2)
    inside = np.zeros(len(pts), dtype=bool)
    if len(poly) < 3 or not len(pts):
        return inside
    lo, hi = poly.min(0), poly.max(0)
    box = (pts >= lo).all(1) & (pts <= hi).all(1)
    if not box.any():
        return inside
    q = pts[box]
    x, y = q[:, 0:1], q[:, 1:2]
    a, b = poly, np.roll(poly, -1, axis=0)
    cond = (a[:, 1] > y) != (b[:, 1] > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        xin = (b[:, 0] - a[:, 0]) * (y - a[:, 1]) / (b[:, 1] - a[:, 1]) + a[:, 0]
    inside[box] = ((cond & (x < xin)).sum(1) % 2) == 1
    return inside


def in_rings(pts, rings: list) -> np.ndarray:
    """Inside the outer ring (first) and outside every hole."""
    pts = np.asarray(pts, float).reshape(-1, 2)
    if not rings:
        return np.zeros(len(pts), dtype=bool)
    out = point_in_poly(pts, rings[0])
    for h in rings[1:]:
        if out.any():
            out &= ~point_in_poly(pts, h)
    return out


def seg_dist(pts, a: np.ndarray, b: np.ndarray):
    """Distance of ``pts (m, 2)`` to every segment ``a, b (k, 2)``:
    ``(dist (m, k), t (m, k))`` with ``t`` the 0..1 position along it."""
    pts = np.asarray(pts, float).reshape(-1, 2)
    d = b - a
    L2 = (d * d).sum(1)
    L2 = np.where(L2 > 0, L2, 1e-12)
    rel = pts[:, None, :] - a[None]
    t = np.clip((rel * d[None]).sum(2) / L2[None], 0, 1)
    proj = a[None] + t[..., None] * d[None]
    return np.linalg.norm(pts[:, None, :] - proj, axis=2), t


def dist_to_polyline(pts, line: np.ndarray, closed: bool = False) -> np.ndarray:
    pts = np.asarray(pts, float).reshape(-1, 2)
    if len(line) < 2:
        return np.linalg.norm(pts - line[:1], axis=1)
    a = line if closed else line[:-1]
    b = np.roll(line, -1, axis=0) if closed else line[1:]
    return seg_dist(pts, a, b)[0].min(1)


def poly_area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def rect(center, axis, half_len: float, half_w: float, back: float | None = None) -> np.ndarray:
    """Oriented rectangle ring: ``axis`` unit along, ``half_len`` forward,
    ``back`` (default ``half_len``) backward, ``half_w`` each side."""
    back = half_len if back is None else back
    axis = np.asarray(axis, float)
    perp = np.array([-axis[1], axis[0]])
    c = np.asarray(center, float)
    return np.array(
        [
            c - axis * back - perp * half_w,
            c + axis * half_len - perp * half_w,
            c + axis * half_len + perp * half_w,
            c - axis * back + perp * half_w,
        ]
    )


def overlap_area(a: np.ndarray, b: np.ndarray, grid: float = 0.5) -> float:
    """Approximate overlap area of two rings by sampling (adequate for
    footprints up to a few thousand square metres)."""
    lo, hi = np.maximum(a.min(0), b.min(0)), np.minimum(a.max(0), b.max(0))
    if (hi <= lo).any():
        return 0.0
    n = np.ceil((hi - lo) / grid).astype(int).clip(1, 120)
    xs = lo[0] + (np.arange(n[0]) + 0.5) * (hi[0] - lo[0]) / n[0]
    ys = lo[1] + (np.arange(n[1]) + 0.5) * (hi[1] - lo[1]) / n[1]
    P = np.stack(np.meshgrid(xs, ys), -1).reshape(-1, 2)
    both = point_in_poly(P, a) & point_in_poly(P, b)
    return float(both.sum() * ((hi - lo) / n).prod())

"""LIBRARY of ``tools/harness/critic.py``: a small software renderer.

Draws a site's scene -- the DRAWN base mesh draped with the orthophoto and
the placed OBJ8 solids, untextured -- from a camera, with a z-buffer,
Lambert shading and sun shadows, in numpy alone (the venv carries no GL).
Every view also keeps the WORLD POINT under each pixel, so a region the
vision model names in an image maps back to metres (and lat/lon) exactly,
oblique views included.

Frame: ``(e, n, z)`` metres, east / north / up, about the site.
"""
from __future__ import annotations

import dataclasses as dc
import math

import numpy as np

#: fragments per rasterisation chunk (memory bound: ~20 arrays each)
CHUNK_FRAGMENTS = 2_000_000
#: the sun: from the south-east, 45 degrees up (an azimuth from north)
SUN_AZ_DEG, SUN_EL_DEG = 135.0, 45.0
AMBIENT, DIFFUSE, SHADOW = 0.42, 0.58, 0.55
#: shadow-map depth bias, metres
SHADOW_BIAS_M = 0.35
#: the shadow map is drawn no finer than this (a close-up needs no more)
SHADOW_CELL_M = 0.14
SKY = (196, 214, 232)


@dc.dataclass
class Camera:
    """``kind`` ``"ortho"`` (``mpp`` metres per pixel) or ``"persp"``
    (``fov_deg`` horizontal), at ``eye`` looking along unit ``fwd``,
    ``W`` x ``H`` pixels."""

    kind: str
    eye: np.ndarray
    fwd: np.ndarray
    W: int
    H: int
    mpp: float = 1.0
    fov_deg: float = 50.0

    def basis(self) -> tuple[np.ndarray, np.ndarray]:
        up = np.array([0.0, 1.0, 0.0]) if abs(self.fwd[2]) > 0.99 else np.array([0.0, 0.0, 1.0])
        right = np.cross(self.fwd, up)
        right /= np.linalg.norm(right)
        return right, np.cross(right, self.fwd)

    def project(self, P: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """``(xy, key, q)`` of points ``P (..., 3)``: screen pixels, the
        screen-linear depth key (LARGER is nearer) and the perspective
        weight ``1/d`` (1 for ortho)."""
        right, up = self.basis()
        rel = P - self.eye
        x, y, d = rel @ right, rel @ up, rel @ self.fwd
        if self.kind == "ortho":
            xy = np.stack([self.W / 2 + x / self.mpp, self.H / 2 - y / self.mpp], -1)
            return xy, -d, np.ones_like(d)
        f = (self.W / 2) / math.tan(math.radians(self.fov_deg) / 2)
        dd = np.where(d > 1e-3, d, np.nan)
        xy = np.stack([self.W / 2 + f * x / dd, self.H / 2 - f * y / dd], -1)
        return xy, 1.0 / dd, 1.0 / dd


def top_camera(radius_m: float, size: int) -> Camera:
    """Straight down over the site, the square ``±radius_m`` filling it."""
    return Camera("ortho", np.array([0.0, 0.0, 5000.0]), np.array([0.0, 0.0, -1.0]),
                  size, size, mpp=2.0 * radius_m / size)


def orbit_camera(radius_m: float, az_deg: float, el_deg: float, W: int, H: int,
                 z_look: float, fov_deg: float = 50.0) -> Camera:
    """From azimuth ``az_deg`` (where the camera stands, clockwise from
    north), ``el_deg`` up, looking at the site centre at ``z_look``, far
    enough back that the ``radius_m`` disc fills the frame."""
    dist = 1.15 * radius_m / math.tan(math.radians(fov_deg) / 2)
    a, e = math.radians(az_deg), math.radians(el_deg)
    eye = np.array([dist * math.cos(e) * math.sin(a), dist * math.cos(e) * math.cos(a),
                    z_look + dist * math.sin(e)])
    fwd = np.array([0.0, 0.0, z_look]) - eye
    return Camera("persp", eye, fwd / np.linalg.norm(fwd), W, H, fov_deg=fov_deg)


def sun_vector() -> np.ndarray:
    a, e = math.radians(SUN_AZ_DEG), math.radians(SUN_EL_DEG)
    return np.array([math.cos(e) * math.sin(a), math.cos(e) * math.cos(a), math.sin(e)])


def rasterise(xy: np.ndarray, key: np.ndarray, W: int, H: int):
    """Z-buffer the screen triangles ``xy (N, 3, 2)`` with per-corner
    ``key (N, 3)`` (larger nearer).  Returns ``(ids, lam)``: the nearest
    triangle per pixel (``-1`` none) and its screen barycentrics."""
    zbuf = np.full(W * H, -np.inf)
    ids = np.full(W * H, -1, dtype=np.int64)
    lam = np.zeros((W * H, 3), dtype=np.float32)
    a, b, c = xy[:, 0], xy[:, 1], xy[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    ok = np.isfinite(xy).all(axis=(1, 2)) & np.isfinite(key).all(axis=1) & (np.abs(area) > 1e-9)
    xs, ys = np.where(ok[:, None], xy[..., 0], 0.0), np.where(ok[:, None], xy[..., 1], 0.0)
    ok &= (xs.max(1) >= 0) & (xs.min(1) <= W) & (ys.max(1) >= 0) & (ys.min(1) <= H)
    tri = np.flatnonzero(ok)
    if tri.size:
        x0 = np.floor(xs.min(1)[tri]).clip(0, W - 1).astype(np.int64)
        y0 = np.floor(ys.min(1)[tri]).clip(0, H - 1).astype(np.int64)
        w = np.ceil(xs.max(1)[tri]).clip(0, W - 1).astype(np.int64) - x0 + 1
        n = w * (np.ceil(ys.max(1)[tri]).clip(0, H - 1).astype(np.int64) - y0 + 1)
        ends = np.cumsum(n)
        start = 0
        while start < tri.size:
            base = ends[start - 1] if start else 0
            stop = max(int(np.searchsorted(ends, base + CHUNK_FRAGMENTS, side="right")), start + 1)
            sl = slice(start, stop)
            frags = _fragments(tri[sl], x0[sl], y0[sl], w[sl], n[sl], xy, key, area, W)
            if frags is not None:
                pix, kk, g, L = frags
                win = kk > zbuf[pix]
                pix = pix[win]
                zbuf[pix], ids[pix], lam[pix] = kk[win], g[win], L[win]
            start = stop
    return ids.reshape(H, W), lam.reshape(H, W, 3)


def _fragments(tri, x0, y0, w, n, xy, key, area, W):
    """Every bbox pixel of the triangles ``tri`` that lies inside one,
    the nearest per pixel: ``(pixel, key, triangle, barycentrics)``."""
    t = np.repeat(np.arange(tri.size), n)
    k = np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n)
    px = x0[t] + k % w[t]
    py = y0[t] + k // w[t]
    g = tri[t]
    cx, cy = px + 0.5, py + 0.5
    a, b, c = xy[g, 0], xy[g, 1], xy[g, 2]
    l1 = ((cx - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (cy - a[:, 1])) / area[g]
    l2 = ((b[:, 0] - a[:, 0]) * (cy - a[:, 1]) - (cx - a[:, 0]) * (b[:, 1] - a[:, 1])) / area[g]
    l0 = 1.0 - l1 - l2
    inside = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
    if not inside.any():
        return None
    g = g[inside]
    L = np.stack([l0[inside], l1[inside], l2[inside]], 1)
    kk = (L * key[g]).sum(1)
    pix = py[inside] * W + px[inside]
    order = np.lexsort((-kk, pix))
    pix, kk, g, L = pix[order], kk[order], g[order], L[order]
    first = np.ones(pix.size, dtype=bool)
    first[1:] = pix[1:] != pix[:-1]
    return pix[first], kk[first], g[first], L[first]


def world_points(tris: np.ndarray, cam: Camera, ids: np.ndarray, lam: np.ndarray) -> np.ndarray:
    """The world point under every pixel (``nan`` where no triangle):
    perspective-correct barycentrics over the winning triangle."""
    out = np.full(ids.shape + (3,), np.nan, dtype=np.float32)
    hit = ids >= 0
    if hit.any():
        g = ids[hit]
        q = cam.project(tris[g])[2]
        wq = lam[hit] * q
        wq /= wq.sum(1, keepdims=True)
        out[hit] = (wq[..., None] * tris[g]).sum(1)
    return out


def normals(tris: np.ndarray) -> np.ndarray:
    nrm = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    return nrm / np.where(ln > 0, ln, 1.0)


class ShadowMap:
    """The scene's depth seen from the sun (an ortho view along it)."""

    def __init__(self, tris: np.ndarray, radius_m: float):
        s, size = sun_vector(), min(1400, int(3.2 * radius_m / SHADOW_CELL_M))
        self.cam = Camera("ortho", s * 5000.0, -s, size, size, mpp=3.2 * radius_m / size)
        xy, key, _q = self.cam.project(tris)
        ids, lam = rasterise(xy, key, size, size)
        self.depth = np.full(ids.shape, -np.inf)
        hit = ids >= 0
        self.depth[hit] = (lam[hit] * key[ids[hit]]).sum(1)

    def lit(self, P: np.ndarray) -> np.ndarray:
        """Whether each world point ``P (m, 3)`` sees the sun."""
        xy, key, _q = self.cam.project(P)
        ix = np.clip(xy[:, 0].astype(np.int64), 0, self.cam.W - 1)
        iy = np.clip(xy[:, 1].astype(np.int64), 0, self.cam.H - 1)
        return key >= self.depth[iy, ix] - SHADOW_BIAS_M


@dc.dataclass
class View:
    """One rendered image and the world point under each pixel."""

    name: str
    rgb: np.ndarray
    world: np.ndarray
    cam: Camera


def render(name: str, cam: Camera, tris: np.ndarray, colour: np.ndarray,
           ground: np.ndarray, photo, shadow: ShadowMap | None) -> View:
    """Draw ``tris (N, 3, 3)``: ground triangles (mask ``ground``) take
    ``photo(e, n) -> (m, 3)`` at each pixel's world point (``colour``
    when ``photo`` is ``None``), the rest their ``colour (N, 3)``."""
    xy, key, _q = cam.project(tris)
    ids, lam = rasterise(xy, key, cam.W, cam.H)
    world = world_points(tris, cam, ids, lam)
    rgb = np.empty((cam.H, cam.W, 3), dtype=np.float32)
    rgb[:] = SKY
    hit = ids >= 0
    if hit.any():
        g = ids[hit]
        P = world[hit].astype(float)
        base = colour[g].astype(np.float32)
        on_ground = ground[g]
        if photo is not None and on_ground.any():
            base[on_ground] = photo(P[on_ground, 0], P[on_ground, 1])
        nrm = normals(tris)[g]
        to_eye = (cam.eye - P) if cam.kind == "persp" else -cam.fwd
        nrm *= np.where((nrm * to_eye).sum(1) < 0, -1.0, 1.0)[:, None]
        lamb = np.clip(nrm @ sun_vector(), 0.0, 1.0)
        if shadow is not None:
            lamb = lamb * np.where(shadow.lit(P), 1.0, SHADOW)
        rgb[hit] = base * (AMBIENT + DIFFUSE * lamb)[:, None]
    return View(name, np.clip(rgb, 0, 255).astype(np.uint8), world, cam)


def view_point(view: View, box) -> np.ndarray | None:
    """The world point a normalised ``box`` (x0, y0, x1, y1 in 0..1 of the
    image) points at: the median of its pixels' world points; ``None``
    over sky alone."""
    H, W = view.world.shape[:2]
    x0, y0, x1, y1 = box
    i0, i1 = (int(np.clip(v * H, 0, H - 1)) for v in sorted((y0, y1)))
    j0, j1 = (int(np.clip(v * W, 0, W - 1)) for v in sorted((x0, x1)))
    pts = view.world[i0:i1 + 1, j0:j1 + 1].reshape(-1, 3)
    pts = pts[np.isfinite(pts).all(1)]
    return np.median(pts, axis=0) if len(pts) else None

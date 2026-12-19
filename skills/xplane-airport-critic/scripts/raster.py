"""A numpy software rasteriser: z-buffered triangles, Lambert + sun shadow,
and the world point under every pixel (so an image box maps back to
metres and lat/lon exactly, oblique views included).

Frame: ``(e, n, z)`` metres east / north / up about the site.
"""

from __future__ import annotations

import dataclasses as dc
import math

import numpy as np

CHUNK_FRAGMENTS = 2_000_000
SUN_AZ_DEG, SUN_EL_DEG = 135.0, 45.0
AMBIENT, DIFFUSE, SHADOW = 0.42, 0.58, 0.55
SHADOW_BIAS_M = 0.35
SKY = (196, 214, 232)


@dc.dataclass
class Camera:
    kind: str  # "ortho" | "persp"
    eye: np.ndarray
    fwd: np.ndarray
    W: int
    H: int
    mpp: float = 1.0
    fov_deg: float = 50.0

    def basis(self):
        up = np.array([0.0, 1.0, 0.0]) if abs(self.fwd[2]) > 0.99 else np.array([0.0, 0.0, 1.0])
        right = np.cross(self.fwd, up)
        right /= np.linalg.norm(right)
        return right, np.cross(right, self.fwd)

    def project(self, P):
        """``(xy, key, q)``: screen pixels, depth key (larger = nearer),
        perspective weight."""
        right, up = self.basis()
        rel = P - self.eye
        x, y, d = rel @ right, rel @ up, rel @ self.fwd
        if self.kind == "ortho":
            return (
                np.stack([self.W / 2 + x / self.mpp, self.H / 2 - y / self.mpp], -1),
                -d,
                np.ones_like(d),
            )
        f = (self.W / 2) / math.tan(math.radians(self.fov_deg) / 2)
        dd = np.where(d > 1e-3, d, np.nan)
        return np.stack([self.W / 2 + f * x / dd, self.H / 2 - f * y / dd], -1), 1.0 / dd, 1.0 / dd


def top_camera(half_m: float, size: int) -> Camera:
    return Camera(
        "ortho",
        np.array([0.0, 0.0, 5000.0]),
        np.array([0.0, 0.0, -1.0]),
        size,
        size,
        mpp=2.0 * half_m / size,
    )


def orbit_camera(radius_m, az_deg, el_deg, W, H, z_look, fov_deg=50.0) -> Camera:
    dist = 1.15 * radius_m / math.tan(math.radians(fov_deg) / 2)
    a, e = math.radians(az_deg), math.radians(el_deg)
    eye = np.array(
        [
            dist * math.cos(e) * math.sin(a),
            dist * math.cos(e) * math.cos(a),
            z_look + dist * math.sin(e),
        ]
    )
    fwd = np.array([0.0, 0.0, z_look]) - eye
    return Camera("persp", eye, fwd / np.linalg.norm(fwd), W, H, fov_deg=fov_deg)


def sun_vector():
    a, e = math.radians(SUN_AZ_DEG), math.radians(SUN_EL_DEG)
    return np.array([math.cos(e) * math.sin(a), math.cos(e) * math.cos(a), math.sin(e)])


def rasterise(xy, key, W, H):
    """Nearest triangle per pixel (``-1`` none) and its screen barycentrics."""
    zbuf = np.full(W * H, -np.inf)
    ids = np.full(W * H, -1, dtype=np.int64)
    lam = np.zeros((W * H, 3), dtype=np.float32)
    a, b, c = xy[:, 0], xy[:, 1], xy[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    ok = np.isfinite(xy).all(axis=(1, 2)) & np.isfinite(key).all(axis=1) & (np.abs(area) > 1e-9)
    xs = np.where(ok[:, None], xy[..., 0], 0.0)
    ys = np.where(ok[:, None], xy[..., 1], 0.0)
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
            fr = _fragments(tri[sl], x0[sl], y0[sl], w[sl], n[sl], xy, key, area, W)
            if fr is not None:
                pix, kk, g, L = fr
                win = kk > zbuf[pix]
                pix = pix[win]
                zbuf[pix], ids[pix], lam[pix] = kk[win], g[win], L[win]
            start = stop
    return ids.reshape(H, W), lam.reshape(H, W, 3)


def _fragments(tri, x0, y0, w, n, xy, key, area, W):
    t = np.repeat(np.arange(tri.size), n)
    k = np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n)
    px, py = x0[t] + k % w[t], y0[t] + k // w[t]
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


def world_points(tris, cam, ids, lam):
    out = np.full(ids.shape + (3,), np.nan, dtype=np.float32)
    hit = ids >= 0
    if hit.any():
        g = ids[hit]
        q = cam.project(tris[g])[2]
        wq = lam[hit] * q
        wq /= wq.sum(1, keepdims=True)
        out[hit] = (wq[..., None] * tris[g]).sum(1)
    return out


def normals(tris):
    nrm = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    return nrm / np.where(ln > 0, ln, 1.0)


class ShadowMap:
    def __init__(self, tris, radius_m, size=1400):
        s = sun_vector()
        self.cam = Camera("ortho", s * 5000.0, -s, size, size, mpp=3.2 * radius_m / size)
        self.bias = max(SHADOW_BIAS_M, 1.5 * self.cam.mpp)  # no acne on gentle slopes
        xy, key, _q = self.cam.project(tris)
        ids, lam = rasterise(xy, key, size, size)
        self.depth = np.full(ids.shape, -np.inf)
        hit = ids >= 0
        self.depth[hit] = (lam[hit] * key[ids[hit]]).sum(1)

    def lit(self, P):
        xy, key, _q = self.cam.project(P)
        ix = np.clip(xy[:, 0].astype(np.int64), 0, self.cam.W - 1)
        iy = np.clip(xy[:, 1].astype(np.int64), 0, self.cam.H - 1)
        return key >= self.depth[iy, ix] - self.bias


@dc.dataclass
class View:
    name: str
    rgb: np.ndarray
    world: np.ndarray
    cam: Camera


def render(name, cam, tris, colour, ground, photo, shadow) -> View:
    """Ground triangles (mask ``ground``) take ``photo(e, n) -> (m, 3)``
    (NaN rows fall back to ``colour``); the rest their ``colour``."""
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
            ph = photo(P[on_ground, 0], P[on_ground, 1])
            ok = np.isfinite(ph).all(1)
            sub = base[on_ground]
            sub[ok] = ph[ok]
            base[on_ground] = sub
        nrm = normals(tris)[g]
        to_eye = (cam.eye - P) if cam.kind == "persp" else -cam.fwd
        nrm *= np.where((nrm * to_eye).sum(1) < 0, -1.0, 1.0)[:, None]
        lamb = np.clip(nrm @ sun_vector(), 0.0, 1.0)
        if shadow is not None:
            lamb = lamb * np.where(shadow.lit(P), 1.0, SHADOW)
        rgb[hit] = base * (AMBIENT + DIFFUSE * lamb)[:, None]
    return View(name, np.clip(rgb, 0, 255).astype(np.uint8), world, cam)


def heightmap(tris, west_south, size_px, mpp):
    """Ground height grid of local triangles (top-down ortho raster):
    ``z (H, W)`` NaN where no triangle; pixel ``(i, j)`` centre is at
    ``e = west + (j + .5) * mpp``, ``n = north - (i + .5) * mpp``."""
    W, H = size_px
    e0, n0 = west_south
    cx, cy = e0 + W * mpp / 2, n0 + H * mpp / 2
    cam = Camera("ortho", np.array([cx, cy, 9000.0]), np.array([0.0, 0.0, -1.0]), W, H, mpp=mpp)
    xy, key, _q = cam.project(tris)
    ids, lam = rasterise(xy, key, W, H)
    z = np.full((H, W), np.nan, np.float32)
    hit = ids >= 0
    z[hit] = (lam[hit] * tris[ids[hit]][..., 2]).sum(1)
    return z

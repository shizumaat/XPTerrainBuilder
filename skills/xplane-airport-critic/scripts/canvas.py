"""Plan-view drawing in numpy: a north-up image over a local metre box,
with polylines, polygons, dots, circles and (when Pillow is present) text.
PNG output uses Pillow when available, else a stdlib zlib writer.
"""

from __future__ import annotations

import struct
import zlib

import numpy as np

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover
    Image = ImageDraw = None


class Canvas:
    """``size`` px square over the local box centred at ``c (e, n)`` with
    half-width ``half_m``."""

    def __init__(self, c, half_m: float, size: int, bg=(40, 44, 40)):
        self.c = np.asarray(c, float)
        self.half = float(half_m)
        self.size = int(size)
        self.mpp = 2 * self.half / self.size
        self.img = np.empty((size, size, 3), np.float32)
        self.img[:] = bg
        self.labels: list = []

    # -- coordinates ---------------------------------------------------
    def px(self, en) -> np.ndarray:
        en = np.asarray(en, float).reshape(-1, 2)
        x = (en[:, 0] - self.c[0] + self.half) / self.mpp
        y = (self.c[1] + self.half - en[:, 1]) / self.mpp
        return np.stack([x, y], 1)

    def pixel_en(self) -> np.ndarray:
        """``(size*size, 2)`` local coordinates of every pixel centre (row-major)."""
        j, i = np.meshgrid(np.arange(self.size) + 0.5, np.arange(self.size) + 0.5)
        e = self.c[0] - self.half + j * self.mpp
        n = self.c[1] + self.half - i * self.mpp
        return np.stack([e.ravel(), n.ravel()], 1)

    def box_to_en(self, box1000) -> np.ndarray:
        """Centre ``(e, n)`` of a 0..1000 image box."""
        x0, y0, x1, y1 = box1000
        x, y = (x0 + x1) / 2000.0 * self.size, (y0 + y1) / 2000.0 * self.size
        return np.array(
            [self.c[0] - self.half + x * self.mpp, self.c[1] + self.half - y * self.mpp]
        )

    # -- drawing -------------------------------------------------------
    def background(self, rgb: np.ndarray, dim: float = 1.0):
        ok = np.isfinite(rgb).all(1)
        flat = self.img.reshape(-1, 3)
        flat[ok] = rgb[ok] * dim

    def polyline(self, en, colour, width_px: float = 2.0, closed=False, dash=None, alpha=1.0):
        P = self.px(en)
        if closed and len(P) > 2:
            P = np.vstack([P, P[:1]])
        for k in range(len(P) - 1):
            if dash:
                a, b = P[k], P[k + 1]
                L = np.linalg.norm(b - a)
                on, off = dash
                s = 0.0
                while s < L:
                    e = min(s + on, L)
                    self.segment(a + (b - a) * s / L, a + (b - a) * e / L, colour, width_px, alpha)
                    s = e + off
            else:
                self.segment(P[k], P[k + 1], colour, width_px, alpha)

    def segment(self, a, b, colour, width_px, alpha=1.0):
        r = width_px / 2.0
        lo = np.floor(np.minimum(a, b) - r - 1).astype(int)
        hi = np.ceil(np.maximum(a, b) + r + 1).astype(int)
        lo = np.clip(lo, 0, self.size - 1)
        hi = np.clip(hi, 0, self.size - 1)
        if (hi < lo).any() or (hi - lo).prod() > 4_000_000:
            return
        ys, xs = np.mgrid[lo[1] : hi[1] + 1, lo[0] : hi[0] + 1]
        P = np.stack([xs + 0.5, ys + 0.5], -1)
        d = b - a
        L2 = max(float(d @ d), 1e-9)
        t = np.clip(((P - a) @ d) / L2, 0, 1)
        dist = np.linalg.norm(P - (a + t[..., None] * d), axis=-1)
        cov = np.clip(r + 0.5 - dist, 0, 1) * alpha
        if not cov.any():
            return
        sub = self.img[lo[1] : hi[1] + 1, lo[0] : hi[0] + 1]
        sub += (np.array(colour, np.float32) - sub) * cov[..., None]

    def fill(self, en_rings, colour, alpha=0.35):
        """Even-odd scanline fill of rings (outer + holes)."""
        rings = [self.px(r) for r in en_rings if len(r) >= 3]
        if not rings:
            return
        allp = np.vstack(rings)
        y0 = int(np.clip(np.floor(allp[:, 1].min()), 0, self.size - 1))
        y1 = int(np.clip(np.ceil(allp[:, 1].max()), 0, self.size - 1))
        A = np.vstack([r for r in rings])
        B = np.vstack([np.roll(r, -1, 0) for r in rings])
        ys = np.arange(y0, y1 + 1) + 0.5
        cond = (A[None, :, 1] > ys[:, None]) != (B[None, :, 1] > ys[:, None])
        with np.errstate(divide="ignore", invalid="ignore"):
            xi = A[None, :, 0] + (ys[:, None] - A[None, :, 1]) * (B[None, :, 0] - A[None, :, 0]) / (
                B[None, :, 1] - A[None, :, 1]
            )
        col = np.array(colour, np.float32)
        for k, y in enumerate(range(y0, y1 + 1)):
            xs = np.sort(xi[k][cond[k]])
            for s, e in zip(xs[0::2], xs[1::2], strict=False):
                s, e = int(max(0, round(s))), int(min(self.size, round(e)))
                if e > s:
                    row = self.img[y, s:e]
                    row += (col - row) * alpha

    def dots(self, en, colour, r_px=3.0):
        for p in self.px(en):
            self.segment(p, p, colour, 2 * r_px)

    def circle(self, en, radius_m, colour, width_px=1.5, dash=None):
        t = np.linspace(0, 2 * np.pi, 48)
        c = np.asarray(en, float)
        self.polyline(
            np.stack([c[0] + radius_m * np.sin(t), c[1] + radius_m * np.cos(t)], 1),
            colour,
            width_px,
            dash=dash,
        )

    def text(self, en, s: str, colour=(255, 255, 255)):
        self.labels.append((self.px(en)[0], s, colour))

    # -- output --------------------------------------------------------
    def rgb(self) -> np.ndarray:
        return np.clip(self.img, 0, 255).astype(np.uint8)

    def save(self, path: str):
        write_png(path, self.rgb(), self.labels)


def write_png(path: str, rgb: np.ndarray, labels=()):
    if Image is not None:
        im = Image.fromarray(rgb)
        if labels:
            dr = ImageDraw.Draw(im)
            for (x, y), s, col in labels:
                dr.text((x + 1, y + 1), s, fill=(0, 0, 0))
                dr.text((x, y), s, fill=tuple(int(v) for v in col))
        im.save(path)
        return
    h, w = rgb.shape[:2]
    raw = b"".join(b"\x00" + rgb[i].tobytes() for i in range(h))

    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    with open(path, "wb") as fh:
        fh.write(
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6))
            + chunk(b"IEND", b"")
        )

"""Orthophoto witness: sample real-world imagery at lat/lon.

Sources (``--ortho DIR``, searched recursively; never downloads):
1. Web-mercator chunk images named ``{tile_y}_{tile_x}_{prov}{zl}.jpg``
   (Ortho4XP's cache layout: 16 x 16 slippy tiles of 256 px per image,
   ``tile_y``/``tile_x`` the top-left slippy tile).
2. Any ``.jpg/.jpeg/.png/.tif`` with a world file (``.jgw .pgw .tfw .wld``)
   in WGS84 degrees or EPSG:3857 metres (detected by magnitude).
Reading JPEG/PNG needs Pillow; without it the photo is absent and every
check that needs it says so.
"""

from __future__ import annotations

import math
import os
import re

import numpy as np

try:
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
except ImportError:  # pragma: no cover
    Image = None

CHUNK = re.compile(r"^(\d+)_(\d+)_([A-Za-z0-9]*?)(\d{1,2})\.(jpe?g|png)$", re.I)
WORLD_EXT = {".jpg": ".jgw", ".jpeg": ".jgw", ".png": ".pgw", ".tif": ".tfw", ".tiff": ".tfw"}
WM = 20037508.342789244


def _mercator_px(lat, lon, zl):
    """Global web-mercator pixel ``(x, y)`` at zoom ``zl`` (256 px tiles)."""
    lat = np.clip(np.asarray(lat, float), -85.05, 85.05)
    n = 256.0 * 2**zl
    x = (np.asarray(lon, float) + 180.0) / 360.0 * n
    s = np.sin(np.radians(lat))
    y = (0.5 - np.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x, y


class Photo:
    def __init__(self, root: str | None):
        self.root = root
        self.chunks: dict[tuple, list] = {}  # (prov, zl) -> [(x0px, y0px, path)]
        self.world: list = []  # (path, affine, crs)
        self._img: dict[str, np.ndarray] = {}
        self.note = ""
        if not root:
            self.note = "no orthophoto given"
            return
        if Image is None:
            self.note = "Pillow not installed: orthophoto unavailable"
            return
        for d, _s, files in os.walk(root):
            for f in files:
                m = CHUNK.match(f)
                if m:
                    ty, tx, prov, zl = int(m.group(1)), int(m.group(2)), m.group(3), int(m.group(4))
                    self.chunks.setdefault((prov, zl), []).append(
                        (tx * 256, ty * 256, os.path.join(d, f))
                    )
                    continue
                base, ext = os.path.splitext(f)
                if ext.lower() in WORLD_EXT:
                    for wext in (WORLD_EXT[ext.lower()], ".wld"):
                        wp = os.path.join(d, base + wext)
                        if os.path.isfile(wp):
                            self.world.append(_world(os.path.join(d, f), wp))
                            break
        if not self.chunks and not self.world:
            self.note = f"no usable imagery under {root}"

    @property
    def available(self) -> bool:
        return bool(self.chunks or self.world)

    def _load(self, path: str) -> np.ndarray:
        if path not in self._img:
            if len(self._img) > 24:
                self._img.pop(next(iter(self._img)))
            with Image.open(path) as im:
                self._img[path] = np.asarray(im.convert("RGB"))
        return self._img[path]

    def best_source(self, lat: float, lon: float):
        """Finest chunk set covering the point: ``(prov, zl)`` or ``None``."""
        for prov, zl in sorted(self.chunks, key=lambda k: (-k[1], "low" in k[0])):
            x, y = _mercator_px(lat, lon, zl)
            for x0, y0, _p in self.chunks[(prov, zl)]:
                if x0 <= x < x0 + 4096 and y0 <= y < y0 + 4096:
                    return prov, zl
        return None

    def sample(self, lat, lon, prefer=None) -> np.ndarray:
        """RGB ``(m, 3)`` float at the points; NaN where nothing covers them."""
        lat, lon = np.asarray(lat, float).ravel(), np.asarray(lon, float).ravel()
        out = np.full((len(lat), 3), np.nan, np.float32)
        if not len(lat):
            return out
        keys = sorted(self.chunks, key=lambda k: (-k[1], "low" in k[0]))
        if prefer in self.chunks:
            keys.remove(prefer)
            keys.insert(0, prefer)
        for key in keys:
            todo = np.isnan(out[:, 0])
            if not todo.any():
                break
            x, y = _mercator_px(lat[todo], lon[todo], key[1])
            idx = np.flatnonzero(todo)
            for x0, y0, path in self.chunks[key]:
                m = (x >= x0) & (x < x0 + 4096) & (y >= y0) & (y < y0 + 4096)
                if not m.any():
                    continue
                img = self._load(path)
                h, w = img.shape[:2]
                sx, sy = w / 4096.0, h / 4096.0
                ix = np.clip(((x[m] - x0) * sx).astype(int), 0, w - 1)
                iy = np.clip(((y[m] - y0) * sy).astype(int), 0, h - 1)
                out[idx[m]] = img[iy, ix]
        for path, aff, crs in self.world:
            todo = np.isnan(out[:, 0])
            if not todo.any():
                break
            if crs == "3857":
                X = np.radians(lon[todo]) * 6378137.0
                Y = np.log(np.tan(math.pi / 4 + np.radians(lat[todo]) / 2)) * 6378137.0
            else:
                X, Y = lon[todo], lat[todo]
            a, d, b, e, c, f = aff
            det = a * e - b * d
            col = (e * (X - c) - b * (Y - f)) / det
            row = (-d * (X - c) + a * (Y - f)) / det
            img = self._load(path)
            h, w = img.shape[:2]
            m = (col >= 0) & (col < w) & (row >= 0) & (row < h)
            if m.any():
                idx = np.flatnonzero(todo)[m]
                out[idx] = img[row[m].astype(int), col[m].astype(int)]
        return out

    def mpp(self, lat: float, lon: float) -> float:
        """Ground metres per photo pixel at the point (0 = no photo)."""
        src = self.best_source(lat, lon)
        if src:
            return 156543.03392 * math.cos(math.radians(lat)) / 2 ** src[1]
        return 1.0 if self.world else 0.0


def _world(img: str, wf: str):
    with open(wf, encoding="latin-1") as fh:
        v = [float(x) for x in fh.read().split()[:6]]
    a, d, b, e, c, f = v
    crs = "4326" if abs(c) <= 360 and abs(f) <= 90 else "3857"
    # world files give the centre of the top-left pixel; shift to its corner
    return img, (a, d, b, e, c - a / 2 - b / 2, f - d / 2 - e / 2), crs

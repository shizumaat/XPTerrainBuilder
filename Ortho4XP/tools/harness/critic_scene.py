"""LIBRARY of ``tools/harness/critic.py``: one site's scene, read from
the products X-Plane draws.

The ground is the tile DSF's physical triangles (``drawn_site`` /
``auto_patch_v2.airport.dsf_mesh``), the objects are the pack's WRITTEN
rows placed the way X-Plane places them (``drawn_site.select`` /
``drawn_site.seat``: OBJ8 at rest, ``.agp`` rows as their pieces), and the
orthophoto is the build's own imagery cache (``O4_File_Names`` names, the
``wgs84_to_orthogrid`` grid).  Nothing here reads an engine record.
"""
from __future__ import annotations

import dataclasses as dc
import functools
import glob
import math
import os

import drawn_site as DS
import numpy as np

#: an object whose OBJ8 reaches less than this from its anchor is a
#: person, a vehicle or a piece of equipment: drawn in its own colour
SMALL_REACH_M = 4.0
STRUCTURE = (214, 214, 220)
SMALL = (238, 120, 30)
NO_PHOTO = (150, 150, 140)
#: objects are kept when their plan box reaches this many radii of the site
KEEP_RADII = 1.6
#: the ground (and its photo) reaches this many radii, so the oblique
#: views see terrain to their far edge
GROUND_RADII = 3.0
#: an orthophoto chunk is 16 x 16 web-mercator tiles of 256 px
CHUNK_PX = 4096


@dc.dataclass
class Scene:
    """Triangles ``(N, 3, 3)`` in the site frame (``z`` above ``z0``),
    their colour and ground mask, and the photo lookup."""

    site: DS.Site
    tris: np.ndarray
    colour: np.ndarray
    ground: np.ndarray
    photo: object
    z0: float
    objects: int
    small: int
    photo_src: str


class Products:
    """A built tile (its base-mesh DSF) and the written pack(s), read once
    for every site of a run."""

    def __init__(self, tile_dir: str, packs: list[str], sites: list[DS.Site],
                 custom_scenery: str, mod_cache: str, work: str, imagery_dir: str,
                 max_zl: int):
        self.tool = DS.dsftool()
        self.tile_dirs = [tile_dir]
        self.work = work
        self.imagery_dir = imagery_dir
        self.max_zl = max_zl
        self.res = DS.Resources(os.path.dirname(custom_scenery.rstrip("/")), mod_cache)
        tiles = {os.path.basename(f)[:-4] for f in
                 glob.glob(os.path.join(tile_dir, "Earth nav data", "*", "*.dsf"))}
        tiles |= {DS.tile_of(s.lat + dla, s.lon + dlo) for s in sites
                  for dla in (-0.02, 0.0, 0.02) for dlo in (-0.03, 0.0, 0.03)}
        self.rows = []
        for pack in packs:
            self.rows += DS.pack_rows(pack, tiles, work, self.tool)
        self._tiles: dict[str, np.ndarray] = {}

    def anchors(self) -> np.ndarray:
        """``(m, 2)`` lat/lon of every written row (the airport's extent)."""
        return np.array([(p.lat, p.lon) for _r, p, _root, _t in self.rows]).reshape(-1, 2)

    def scene(self, site: DS.Site) -> Scene:
        fr = DS.Frame(site.lat, site.lon)
        r = site.radius_m
        g = GROUND_RADII * r
        box = (site.lon - g / fr.kx, site.lat - g / DS.K_LAT,
               site.lon + g / fr.kx, site.lat + g / DS.K_LAT)
        picked = DS.select(self.rows, [site], [], {site: fr}, self.res, 3000.0)
        mbox = DS.mesh_box([site], picked)
        mesh = DS.DrawnMesh.of_triangles(self.within(mbox), mbox)
        z0 = float(mesh.z([site.lat], [site.lon])[0])
        z0 = 0.0 if not math.isfinite(z0) else z0
        parts, cols, n_obj, n_small = [self._ground(box, fr, z0)], [], 0, 0
        cols.append(np.tile(NO_PHOTO, (len(parts[0]), 1)))
        for q in picked:
            pl = DS.seat(q, fr, mesh)
            t = pl["V"][q["g"].solid]
            t[..., 2] -= z0
            c = t[..., :2].mean(1)
            t = t[(np.abs(c) <= KEEP_RADII * r).all(1)]
            if not len(t):
                continue
            small = q["reach"] < SMALL_REACH_M
            n_obj, n_small = n_obj + 1, n_small + small
            parts.append(t)
            cols.append(np.tile(SMALL if small else STRUCTURE, (len(t), 1)))
        tris = np.concatenate(parts)
        ground = np.zeros(len(tris), dtype=bool)
        ground[:len(parts[0])] = True
        photo, src = orthophoto(box, fr, self.imagery_dir, self.max_zl)
        return Scene(site, tris, np.concatenate(cols).astype(np.uint8), ground, photo, z0,
                     n_obj, n_small, src)

    def within(self, box) -> dict[str, np.ndarray]:
        """``{tile: triangles with a corner in box}`` of the drawn mesh;
        each tile DSF is streamed once per run."""
        w, s, e, n = box
        out = {}
        for tile in sorted({DS.tile_of(la, lo) for la in (s, n) for lo in (w, e)}):
            if tile not in self._tiles:
                path = DS.tile_dsf("", tile, self.tile_dirs)
                la, lo = int(tile[:3]), int(tile[3:])
                c = (DS.tile_triangles(path, (lo - 0.01, la - 0.01, lo + 1.01, la + 1.01),
                                       self.tool, None) if path else np.zeros((0, 3, 3)))
                self._tiles[tile] = c[(c[..., 2] > -1000.0).all(1)]
            c = self._tiles[tile]
            inside = ((c[..., 0] >= w) & (c[..., 0] <= e) & (c[..., 1] >= s)
                      & (c[..., 1] <= n)).any(1)
            out[tile] = c[inside]
        return out

    def _ground(self, box, fr: DS.Frame, z0: float) -> np.ndarray:
        """The drawn mesh's physical triangles over ``box``, in the frame."""
        c = np.concatenate(list(self.within(box).values()) or [np.zeros((0, 3, 3))])
        ee, nn = fr.enter(c[..., 1], c[..., 0])
        return np.stack([ee, nn, c[..., 2] - z0], -1)


class Photo:
    """An orthophoto mosaic over a lat/lon box, looked up at frame points."""

    def __init__(self, img: np.ndarray, west: float, north: float, east: float,
                 south: float, fr: DS.Frame):
        self.img, self.fr = img, fr
        self.west, self.north, self.east, self.south = west, north, east, south

    def __call__(self, e: np.ndarray, n: np.ndarray) -> np.ndarray:
        lat, lon = self.fr.leave(e, n)
        H, W = self.img.shape[:2]
        j = ((lon - self.west) / (self.east - self.west) * W).astype(np.int64).clip(0, W - 1)
        i = ((self.north - lat) / (self.north - self.south) * H).astype(np.int64).clip(0, H - 1)
        return self.img[i, j]


def orthophoto(box, fr: DS.Frame, imagery_dir: str, max_zl: int):
    """``(Photo or None, description)``: the finest provider/zoom (up to
    ``max_zl``) of the imagery cache covering ``box`` whole."""
    import O4_File_Names as FNAMES
    import O4_Geo_Utils as GEO
    w, s, e, n = box
    tiles = {DS.tile_of(la, lo) for la in (s, n) for lo in (w, e)}
    dirs: dict[tuple[str, int], list[str]] = {}
    for t in tiles:
        for d in glob.glob(os.path.join(imagery_dir, "*", t, "*_*")):
            prov, _, zl = os.path.basename(d).rpartition("_")
            if zl.isdigit() and int(zl) <= max_zl:
                dirs.setdefault((prov, int(zl)), []).append(d)
    for (prov, zl), where in sorted(dirs.items(), key=lambda kv: -kv[0][1]):
        px0, py0 = GEO.wgs84_to_pix(n, w, zl)
        px1, py1 = GEO.wgs84_to_pix(s, e, zl)
        img = np.zeros((py1 - py0 + 1, px1 - px0 + 1, 3), dtype=np.uint8)
        whole = True
        for cy in range(py0 // CHUNK_PX, py1 // CHUNK_PX + 1):
            for cx in range(px0 // CHUNK_PX, px1 // CHUNK_PX + 1):
                name = FNAMES.jpeg_file_name_from_attributes(cx * 16, cy * 16, zl, prov)
                path = next((os.path.join(d, name) for d in where
                             if os.path.isfile(os.path.join(d, name))), None)
                if path is None:
                    whole = False
                    break
                _paste(img, path, cx * CHUNK_PX, cy * CHUNK_PX, px0, py0)
            if not whole:
                break
        if whole:
            north, west = GEO.pix_to_wgs84(px0, py0, zl)
            south, east = GEO.pix_to_wgs84(px1 + 1, py1 + 1, zl)
            return Photo(img, west, north, east, south, fr), f"{prov} ZL{zl}"
    return None, "no cached orthophoto covers the site"


def _paste(img: np.ndarray, path: str, ox: int, oy: int, px0: int, py0: int) -> None:
    """Copy the part of the 4096 px chunk at ``(ox, oy)`` that overlaps
    the mosaic (origin ``(px0, py0)``) into ``img``."""
    H, W = img.shape[:2]
    x0, y0 = max(ox, px0), max(oy, py0)
    x1, y1 = min(ox + CHUNK_PX, px0 + W), min(oy + CHUNK_PX, py0 + H)
    img[y0 - py0:y1 - py0, x0 - px0:x1 - px0] = _chunk(path)[y0 - oy:y1 - oy, x0 - ox:x1 - ox]


@functools.lru_cache(maxsize=4)
def _chunk(path: str) -> np.ndarray:
    """One 4096 px chunk decoded: sites side by side lie on the same one."""
    from PIL import Image
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"))

"""THE HANDOVER CHECK (owner 2026-12-29): one airport's FINISHED tiles, checked before
the owner gets an app.  One command, one list, PASS or FAIL::

    venv/bin/python tools/harness/handover_check.py ICAO \\
        --tile TILE_DIR PACK PATCH_DIR [--tile ...] --out DIR [--looked LOOKED.json]

Every bar is absolute; no other build is read.  The checks, each side by side:

* ``rows`` -- every coordinate of the airport's rows in ``docs/SEATING-REGRESSIONS.md``.
  A row passes when someone looked at its picture and said so (``--looked``), the drawn
  ground there still reads what he saw, and no screen below has a fault beside it.
* ``walls`` a wall or support up through a deck; ``ground`` over a deck or a road;
  ``buildings`` on a plateau or in a pit of their own; ``deck_ends`` level ground off a
  deck's end; ``gap`` an open slot behind a wall; ``bare`` a cliff with no wall.
* ``spikes`` lone points of the drawn ground; ``crossings`` patch edges that cross at two
  heights; ``group_integrity`` (its own tool, on the patches' plans).

A check that did not run FAILS.  A fault someone looked at and found right stays in
``--looked`` (default ``docs/handover-looked/ICAO.json``) and passes while it is no worse.
Writes ``OUT/faults.json``, ``OUT/list.txt`` and a picture of each fault in ``OUT/img``.
NOT SEEN: textures, objects under ``LOOSE``/4 m reach, things hanging in the air, and
anything only wrong from inside a building.
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import re
import sys
import tempfile
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(ROOT, "src"), os.path.join(ROOT, "tools"), HERE]

import auto_patch_v2  # noqa: E402,F401
import drawn_site as DS  # noqa: E402
import numpy as np  # noqa: E402

#: the airport is its patch and this much round it
MARGIN_M = 150.0
#: processes that place the pack
PLACERS = 6
#: the placed triangles are kept in squares of this size
CELL_M = 32.0
#: the airport's box ends on whole steps of this (degrees), so two builds of it are read
#: on one grid: a grid that moved half a metre found faults the ground did not have
BOX_DEG = 0.002


# -- the products, read once and shared --------------------------------------

def patch_box(patches):
    """``(west, south, east, north)`` of the airport's patches, out to :data:`BOX_DEG`."""
    lo, hi = np.full(2, np.inf), np.full(2, -np.inf)
    for path in patches:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for k, key in enumerate(("lon", "lat")):
            v = np.array(re.findall(rf"\b{key}=['\"]([-\d.]+)", text), float)
            lo[k], hi[k] = min(lo[k], v.min()), max(hi[k], v.max())
    return tuple(float(v) for v in np.round(
        [*np.floor(lo / BOX_DEG) * BOX_DEG, *np.ceil(hi / BOX_DEG) * BOX_DEG], 6))


def read_tile(out, tile_dir, pack, box):
    """``out/ground_TILE.npy`` (frame metres) and ``out/rows_TILE.pkl``."""
    nav = os.path.join(tile_dir, "Earth nav data")
    dsf = next((os.path.join(d, f) for d, _s, fs in os.walk(nav)
                for f in fs if f.endswith(".dsf")), None)
    if dsf is None:
        raise FileNotFoundError(f"no finished tile (Earth nav data/*.dsf) in {tile_dir}")
    tile, tool = os.path.basename(dsf)[:-4], DS.dsftool()
    pad = 1.0 / DS.K_LAT
    far = (box[0] - 400 * pad, box[1] - 400 * pad, box[2] + 400 * pad, box[3] + 400 * pad)
    c = DS.tile_triangles(dsf, far, tool, None)
    c = c[(c[..., 2] > -1000.0).all(1)]
    np.save(os.path.join(out, f"ground_{tile}.npy"), c)
    with tempfile.TemporaryDirectory() as work:
        rows = DS.pack_rows(pack, {tile}, work, tool)
    with open(os.path.join(out, f"rows_{tile}.pkl"), "wb") as fh:
        pickle.dump(rows, fh)
    if not len(c) or not rows:
        raise ValueError(f"{len(c)} triangles of ground in {tile_dir} and {len(rows)} objects "
                         f"in {pack}: these are not an airport's finished products")
    return tile


def _frame(box):
    return DS.Frame((box[1] + box[3]) / 2, (box[0] + box[2]) / 2)


def place(out, tiles, box, part, parts):
    """The solids of the ``part``-th of ``parts`` shares of the pack's resources, placed as
    X-Plane places them: ``solids_PART.npy``, ``owner_PART.npy``, ``objects_PART.json``."""
    import O4_Config_Utils  # noqa: F401
    import O4_File_Names as FN
    from auto_patch_v2.planar.__main__ import _cfg_value
    custom = _cfg_value("custom_scenery_dir") or os.path.expanduser("~/X-Plane 12/Custom Scenery")
    res = DS.Resources(os.path.dirname(custom.rstrip("/")), FN.airport_mod_cache_root())
    fr = _frame(box)
    half = np.array(fr.enter(box[3], box[2])) + MARGIN_M
    site = DS.Site("airport", fr.lat0, fr.lon0, float(np.hypot(*half)))
    picked = []
    for t in tiles:
        with open(os.path.join(out, f"rows_{t}.pkl"), "rb") as fh:
            rows = [r for r in pickle.load(fh)
                    if zlib.crc32(r[1].def_path.encode()) % parts == part]
        picked += DS.select(rows, [site], [], {site: fr}, res, 2 * site.radius_m)
    at = np.array([(getattr(q["p"], "ground_lat", q["p"].lat),
                    getattr(q["p"], "ground_lon", q["p"].lon)) for q in picked]).reshape(-1, 2)
    z = heights(np.load(os.path.join(out, "ground.npy")), np.column_stack(fr.enter(*at.T)))
    tris, own, objs = [np.zeros((0, 3, 3), np.float32)], [np.zeros(0, np.int32)], []
    for q, g0 in zip(picked, z, strict=True):
        p, base = q["p"], DS.row_base(q["p"], float(g0))
        e, n = fr.enter(p.lat, p.lon)
        v = DS.placed_vertices(q["g"], float(e), float(n), p.heading_deg, base)[q["g"].solid]
        v = v[(np.abs(v[..., :2].mean(1)) <= half).all(1)]
        if not len(v) or not np.isfinite(v).all():
            continue
        tris.append(v.astype(np.float32))
        own.append(np.full(len(v), len(objs), np.int32))
        objs.append({"name": os.path.basename(p.def_path), "reach": round(q["reach"], 2),
                     "tile": q["tile"], "row": q["row"], "lat": p.lat, "lon": p.lon,
                     "base": round(base, 3)})
    np.save(os.path.join(out, f"solids_{part}.npy"), np.concatenate(tris))
    np.save(os.path.join(out, f"owner_{part}.npy"), np.concatenate(own))
    return objs


def in_cells(tris):
    """``(order, first, boxes)``: the triangles sorted by the ``CELL_M`` square they lie in
    (the large ones apart), where each square's begin, and the plan box of each square."""
    if not len(tris):
        return np.zeros(0, np.int64), np.zeros(1, np.int64), np.zeros((0, 4))
    lo, hi = tris[..., :2].min(1), tris[..., :2].max(1)
    c = np.floor((lo + hi) / (2 * CELL_M)).astype(np.int64)
    key = (c[:, 0] * 100003 + c[:, 1]) * 2 + ((hi - lo).max(1) > CELL_M)
    order = np.argsort(key, kind="stable")
    key = key[order]
    first = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    boxes = np.column_stack([np.minimum.reduceat(lo[order], first),
                             np.maximum.reduceat(hi[order], first)])
    return order, np.r_[first, len(key)], boxes


def load(out, products, icao, pool):
    """The products of every tile read once into ``out`` (:class:`Airport` opens them)."""
    box = patch_box([os.path.join(d, f"{icao}_auto.patch.osm") for _t, _p, d in products])
    tiles = list(pool.map(read_tile, *zip(*[(out, t, p, box) for t, p, _d in products],
                                          strict=True)))
    fr = _frame(box)
    g = np.concatenate([np.load(os.path.join(out, f"ground_{t}.npy")) for t in tiles])
    np.save(os.path.join(out, "ground.npy"),
            np.stack([*fr.enter(g[..., 1], g[..., 0]), g[..., 2]], -1))
    parts = PLACERS
    objs = list(pool.map(place, *zip(*[(out, tiles, box, k, parts) for k in range(parts)],
                                     strict=True)))
    first = np.cumsum([0] + [len(o) for o in objs])
    tris, own = (np.concatenate([np.load(os.path.join(out, f"{name}_{k}.npy"))
                                 + (first[k] if name == "owner" else 0) for k in range(parts)])
                 for name in ("solids", "owner"))
    cells = {}
    for name, t in (("ground", np.load(os.path.join(out, "ground.npy"))), ("solids", tris)):
        order, cells[name + "_key"], cells[name + "_box"] = in_cells(t)
        np.save(os.path.join(out, f"{name}.npy"), t[order])
        if name == "solids":
            np.save(os.path.join(out, "owner.npy"), own[order].astype(np.int32))
    np.savez(os.path.join(out, "cells.npz"), **cells)
    for name, what in (("objects", sum(objs, [])), ("box", box)):
        with open(os.path.join(out, f"{name}.json"), "w", encoding="utf-8") as fh:
            json.dump(what, fh)
    for f in os.listdir(out):
        if re.match(r"(solids|owner|ground|rows)_", f):
            os.remove(os.path.join(out, f))
    return tiles


class Airport:
    """The placed airport: ``ground (n, 3, 3)`` and ``solids (m, 3, 3)`` in one frame."""

    def __init__(self, out):
        with open(os.path.join(out, "box.json"), encoding="utf-8") as fh:
            self.box = json.load(fh)
        self.fr = _frame(self.box)
        self.ground = np.load(os.path.join(out, "ground.npy"), mmap_mode="r")
        self.solids = np.load(os.path.join(out, "solids.npy"), mmap_mode="r")
        self.owner = np.load(os.path.join(out, "owner.npy"), mmap_mode="r")
        with open(os.path.join(out, "objects.json"), encoding="utf-8") as fh:
            self.objects = json.load(fh)
        with np.load(os.path.join(out, "cells.npz")) as z:
            self._cells = {k: (z[k + "_key"], z[k + "_box"]) for k in ("ground", "solids")}

    def near(self, kind, p, r):
        """The indices of the ``kind`` triangles whose box reaches the square ``p`` +- ``r``."""
        first, box = self._cells[kind]
        rx, ry = np.broadcast_to(r, 2)
        c = np.flatnonzero((box[:, 0] <= p[0] + rx) & (box[:, 2] >= p[0] - rx)
                           & (box[:, 1] <= p[1] + ry) & (box[:, 3] >= p[1] - ry))
        if not len(c):
            return np.zeros(0, np.int64)
        i = np.concatenate([np.arange(first[k], first[k + 1]) for k in c])
        t = np.asarray(getattr(self, kind)[i][..., :2])
        r = np.array([rx, ry])
        return i[((t.min(1) <= p + r) & (t.max(1) >= p - r)).all(1)]

    def scene(self, site):
        """``critic.run_site``'s scene of ``site``, a red pole at the place itself."""
        import critic_scene as CS
        p = np.array(self.fr.enter(site.lat, site.lon), float)
        r, fr = site.radius_m, DS.Frame(site.lat, site.lon)
        shift = np.array([*p, 0.0])
        g = np.asarray(self.ground[self.near("ground", p, CS.GROUND_RADII * r)], float) - shift
        i = self.near("solids", p, CS.KEEP_RADII * r)
        s, own = np.asarray(self.solids[i], float) - shift, np.asarray(self.owner[i])
        z0 = float(np.nan_to_num(heights(g, np.zeros((1, 2)))[0]))
        small = np.array([self.objects[k]["reach"] < CS.SMALL_REACH_M for k in own], bool)
        pole = _pole(z0)
        tris = np.concatenate([g, s, pole])
        tris[..., 2] -= z0
        colour = np.empty((len(tris), 3), np.uint8)
        colour[:len(g)] = CS.NO_PHOTO
        colour[len(g):len(g) + len(s)] = np.where(small[:, None], CS.SMALL, CS.STRUCTURE)
        colour[len(g) + len(s):] = (235, 0, 0)
        mask = np.arange(len(tris)) < len(g)
        d = CS.GROUND_RADII * r
        box = (site.lon - d / fr.kx, site.lat - d / DS.K_LAT,
               site.lon + d / fr.kx, site.lat + d / DS.K_LAT)
        import O4_File_Names as FN
        photo, src = CS.orthophoto(box, fr, FN.Imagery_dir, 18)
        return CS.Scene(site, tris, colour, mask, photo, z0, len(np.unique(own)),
                        len(np.unique(own[small])), src)


def _pole(z, w=0.12, h=5.0):
    c = np.array([(-w, -w), (w, -w), (w, w), (-w, w)])
    q = []
    for a, b in zip(c, np.roll(c, -1, axis=0), strict=True):
        q += [[(*a, z), (*b, z), (*b, z + h)], [(*a, z), (*b, z + h), (*a, z + h)]]
    return np.array(q)


def heights(tris, xy, top=True):
    """The highest (``top``) or lowest of ``tris`` at each plan point ``xy``, nan off them."""
    import shapely
    out = np.full(len(xy), np.nan)
    if not len(tris) or not len(xy):
        return out
    i, j = shapely.STRtree(shapely.polygons(tris[..., :2])).query(
        shapely.points(xy), predicate="intersects")
    a, u, v = tris[j, 0], tris[j, 1] - tris[j, 0], tris[j, 2] - tris[j, 0]
    q = xy[i] - a[:, :2]
    d = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    ok = np.abs(d) > 1e-9
    i, a, u, v, q, d = i[ok], a[ok], u[ok], v[ok], q[ok], d[ok]
    z = a[:, 2] + (q[:, 0] * v[:, 1] - q[:, 1] * v[:, 0]) / d * u[:, 2] \
        + (u[:, 0] * q[:, 1] - u[:, 1] * q[:, 0]) / d * v[:, 2]
    o = np.argsort(z if top else -z)
    out[i[o]] = z[o]
    return out


# -- the rows ----------------------------------------------------------------

PLACE = re.compile(r"(-?\d{1,2}\.\d{3,}), ?(-?\d{1,3}\.\d{3,})")


def read_rows(path, icao, box):
    """``[{line, name, must, places: [(lat, lon)]}]`` of the airport's must-pass rows."""
    out = []
    with open(path, encoding="utf-8") as fh:
        for k, text in enumerate(fh, 1):
            cell = [c.strip() for c in text.strip().strip("|").split("|")]
            if len(cell) < 5 or not cell[0].startswith(icao):
                continue
            seen = []
            for la, lo in PLACE.findall(" ".join(cell[1:3])):
                p = float(la), float(lo)
                if box[1] <= p[0] <= box[3] and box[0] <= p[1] <= box[2] and all(
                        np.hypot(*DS.Frame(*q).enter(*p)) > 3.0 for q in seen):
                    seen.append(p)
            out.append({"line": k, "name": cell[0], "must": cell[2], "places": seen})
    return out


# -- pictures ----------------------------------------------------------------

def pictures(out, places, views=("lo_sw", "ne", "bare_ne"), size=700):
    """One strip of ``views`` per place ``(name, lat, lon, r)`` in ``out/img``."""
    import argparse as _a

    import critic
    from PIL import Image, ImageDraw
    port, args = Airport(out), _a.Namespace(views=list(views), size=size)
    for sub in ("img", "world"):
        os.makedirs(os.path.join(out, sub), exist_ok=True)
    done = []
    for name, lat, lon, r in places:
        rec = critic.run_site(port, DS.Site(name, lat, lon, r), args, out)
        W = Image.new("RGB", (size * len(views), int(size * 0.625)))
        for i, v in enumerate(views):
            path = os.path.join(out, rec["images"][v])
            with Image.open(path) as im:
                im = im.convert("RGB")
                im.thumbnail((size, W.height))
                W.paste(im, (size * i, 0))
            os.remove(path)
        ImageDraw.Draw(W).text((4, 2), f"{name}  {lat:.6f},{lon:.6f}  r {r:.0f} m  ground "
                               f"{rec['z0']:.2f}", fill="yellow", stroke_width=2,
                               stroke_fill="black")
        to = os.path.join(out, "img", f"{name}.jpg")
        W.save(to, quality=85)
        done.append(to)
    return done


def reading(port, lat, lon):
    """The drawn ground at a place and round it, and the models drawn at it."""
    p = np.array(port.fr.enter(lat, lon), float)
    a = np.arange(16) * np.pi / 8
    ring = [p + r * np.column_stack([np.cos(a), np.sin(a)]) for r in (2.0, 6.0, 12.0)]
    g = np.asarray(port.ground[port.near("ground", p, 14.0)], float)
    z = heights(g, np.vstack([p[None], *ring]))
    i = port.near("solids", p, 0.5)
    s, own = np.asarray(port.solids[i], float), np.asarray(port.owner[i])
    models = []
    for k in np.unique(own):
        t = s[own == k]
        lo, hi = heights(t, p[None], False)[0], heights(t, p[None])[0]
        if np.isfinite(hi):
            models.append((port.objects[k]["name"][:34], round(float(lo), 2), round(float(hi), 2)))
    return {"ground": round(float(z[0]), 2),
            "round": [(round(float(np.nanmin(q)), 2), round(float(np.nanmax(q)), 2))
                      for q in (z[1:17], z[17:33], z[33:])],
            "models": sorted(models, key=lambda m: m[1])}


# -- the whole airport on a 1 m grid ------------------------------------------

#: things that move or grow: no wall, no deck, no building
LOOSE = re.compile("vehicle|trolley|people|loader|truck|pickup|cart|airunit|tree|plant|grass|"
                   "car_|bus|tug|dolly|stair|aircraft|plane|jetway|static|sam_", re.I)


#: hits this close are one fault
SAME_M = 20.0
#: a pack model cut into one file per texture: ``<model>_<md5>_<texture>``
_PART = re.compile(r"^(.+?)_[0-9a-f]{32}")


def _models(port):
    """The name of each object's model (the parts of one model are one)."""
    return [(_PART.match(o["name"]) or [None, o["name"].rsplit(".", 1)[0]])[1]
            for o in port.objects]


def _fixed(port):
    """Which objects are structures."""
    return np.array([o["reach"] >= 4.0 and not LOOSE.search(o["name"]) for o in port.objects],
                    bool)


def grid_shape(port):
    e, n = port.fr.enter(port.box[3], port.box[2])
    return np.array([float(e), float(n)]) + 60.0


def _drawn(tris, x0, half, nx, ny):
    """The highest of ``tris`` at each cell centre of a strip and which triangle it is."""
    import critic_render as CR
    if not len(tris):
        return np.full((ny, nx), np.nan, np.float32), np.full((ny, nx), -1)
    xy = tris[..., :2] - np.array([x0, -half[1]])
    ids, lam = CR.rasterise(xy, tris[..., 2], nx, ny)
    z = np.full(ids.shape, np.nan, np.float32)
    hit = ids >= 0
    z[hit] = (lam[hit] * tris[ids[hit], :, 2]).sum(1)
    return z, ids


def strip(out, k, n):
    """The ``k``-th of ``n`` west-east strips of the grid: the drawn ground, the highest
    level face of a structure and its object, and the upright faces' samples."""
    port = Airport(out)
    half = grid_shape(port)
    edges = np.linspace(-half[0], half[0], n + 1).round()
    x0, nx, ny = edges[k], int(edges[k + 1] - edges[k]), int(2 * half[1])
    mid, r = np.array([x0 + nx / 2, 0.0]), np.array([nx / 2, half[1]])
    g = np.asarray(port.ground[port.near("ground", mid, r)], float)
    ground, _ = _drawn(g, x0, half, nx, ny)
    i = port.near("solids", mid, r)
    i = i[_fixed(port)[port.owner[i]]]
    t, own = np.asarray(port.solids[i], float), np.asarray(port.owner[i])
    nrm = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    area = np.linalg.norm(nrm, axis=1) / 2
    level = nrm[:, 2] < -1.9 * area         # OBJ8 winding: a face drawn from above
    top, ids = _drawn(t[level], x0, half, nx, ny)
    who = np.full(ids.shape, -1, np.int32)
    who[ids >= 0] = own[level][ids[ids >= 0]]
    w = (np.abs(nrm[:, 2]) < 0.4 * area) & (area > 0.2)
    lo = t[w].min(1)
    a, b = _long_side(t[w])
    m = np.clip(np.ceil(np.linalg.norm((b - a)[:, :2], axis=1)).astype(int), 1, 300)
    j = np.repeat(np.arange(len(m)), m)
    f = (np.arange(m.sum()) - np.repeat(np.cumsum(m) - m, m) + 0.5) / np.repeat(m, m)
    p = a[j] + (b - a)[j] * f[:, None]
    unit = nrm[w][:, :2] / np.linalg.norm(nrm[w][:, :2], axis=1)[:, None]
    walls = np.column_stack([p[:, :2], lo[j, 2], t[w].max(1)[j, 2], unit[j], own[w][j]])
    np.savez(os.path.join(out, f"strip_{k}.npz"), ground=ground, top=top, who=who,
             walls=walls.astype(np.float32))


def _long_side(t):
    """The ends of each upright triangle's longest side in plan."""
    d = np.linalg.norm(np.roll(t, -1, axis=1)[..., :2] - t[..., :2], axis=2)
    k, i = d.argmax(1), np.arange(len(t))
    return t[i, k], t[i, (k + 1) % 3]


class Grid:
    """The strips side by side: ``ground``, ``top``, ``who`` ``(north, east)`` and ``walls``."""

    def __init__(self, out, n):
        self.port = Airport(out)
        z = [np.load(os.path.join(out, f"strip_{k}.npz")) for k in range(n)]
        self.half = grid_shape(self.port)
        for name in ("ground", "top", "who"):
            setattr(self, name, np.concatenate([q[name] for q in z], axis=1))
        self.walls = np.concatenate([q["walls"] for q in z]).astype(float)
        self.models = _models(self.port)
        self.names, num = [], {}
        for m in sorted(set(self.models)):      # ``x_FAR_1`` is another view of ``x``
            if not (self.names and m.startswith(self.names[-1] + "_")):
                self.names.append(m)
            num[m] = len(self.names) - 1
        part = np.array([*(num[m] for m in self.models), -1])
        self.who = part[self.who]
        self.walls[:, 6] = part[self.walls[:, 6].astype(int)]

    def cell(self, xy):
        """``(row, column)`` of plan points, inside the grid."""
        c = np.floor(np.asarray(xy) + self.half).astype(int)
        return (np.clip(c[..., 1], 0, self.ground.shape[0] - 1),
                np.clip(c[..., 0], 0, self.ground.shape[1] - 1))

    def place(self, row, col):
        lat, lon = self.port.fr.leave(col + 0.5 - self.half[0], row + 0.5 - self.half[1])
        return round(float(lat), 6), round(float(lon), 6)

    def name(self, k):
        return self.names[int(k)]


def _hits(grid, mask, size, least, say):
    """The connected groups of ``mask`` of ``least`` cells or more, as findings."""
    from scipy import ndimage as nd
    lab, n = nd.label(mask, np.ones((3, 3)))
    out = []
    for k, box in enumerate(nd.find_objects(lab), 1):
        r, c = np.nonzero(lab[box] == k)
        if len(r) < least:
            continue
        r, c = r + box[0].start, c + box[1].start
        v = size[r, c]
        j = int(np.argsort(np.abs(v))[-max(1, len(v) // 10)])
        lat, lon = grid.place(r[j], c[j])
        out.append({"lat": lat, "lon": lon, "size": round(float(np.abs(v[j])), 2),
                    "m2": len(r), "what": say(r[j], c[j], len(r), v[j])})
    return _one_each(grid, sorted(out, key=lambda h: -h["size"] * h["m2"] ** 0.5))


def _one_each(grid, hits):
    """``hits`` without those within ``SAME_M`` of a worse one."""
    kept, at = [], []
    for h in hits:
        p = np.array(grid.port.fr.enter(h["lat"], h["lon"]))
        if not any(np.hypot(*(p - q)) < SAME_M for q in at):
            kept.append(h)
            at.append(p)
    return kept


def walls_through_decks(grid):
    """An upright face that runs from under a deck of another model to over it, the same
    deck drawn on both sides of it: a wall or a support standing up through a road."""
    w = grid.walls
    z, k = [], []
    for s in (1, -1):
        zs, ks = np.full(len(w), np.nan), np.full(len(w), -1)
        for m in (4.6, 3.6, 2.6, 1.6):           # past the wall's own thickness
            c = grid.cell(w[:, :2] + s * m * w[:, 4:6])
            other = (grid.who[c] >= 0) & (grid.who[c] != w[:, 6])
            zs[other], ks[other] = grid.top[c][other], grid.who[c][other]
        z.append(zs)
        k.append(ks)
    hit = ((k[0] == k[1]) & (k[0] >= 0) & (np.abs(z[0] - z[1]) < 0.3)
           & (w[:, 2] < z[0] - 0.5) & (w[:, 3] > z[0] + 0.7))
    over, mask, whose = np.zeros(grid.top.shape), np.zeros(grid.top.shape, bool), {}
    for (r, c), h, a, b in zip(np.array(grid.cell(w[hit, :2])).T, (w[:, 3] - z[0])[hit],
                               w[hit, 6], k[0][hit], strict=True):
        mask[r, c], over[r, c] = True, max(over[r, c], h)
        whose[r, c] = (a, b)
    return _hits(grid, mask, over, 2, lambda r, c, n, v: (
        f"{grid.name(whose[r, c][0])} stands {v:.1f} m up through the deck of "
        f"{grid.name(whose[r, c][1])}, about {n} m of it"))


def ground_through_decks(grid):
    """Ground drawn over part of a level face that is seen beside it."""
    from scipy import ndimage as nd
    over = grid.ground - grid.top
    mask = (over > 0.1) & (over < 4.0)
    seen = (over < 0.0) & (grid.who >= 0)
    out = []
    for h in _hits(grid, mask, np.where(mask, over, 0.0), 4, lambda r, c, n, v: (r, c, n, v)):
        r, c, n, v = h["what"]
        win = (slice(max(r - 12, 0), r + 13), slice(max(c - 12, 0), c + 13))
        near = nd.binary_dilation(mask[win], iterations=2) & seen[win] \
            & (grid.who[win] == grid.who[r, c]) & (np.abs(grid.top[win] - grid.top[r, c]) < 0.6)
        if near.sum() >= 4 and v > 0.2:
            out.append(dict(h, what=f"{n} m2 of ground up to {v:.1f} m over "
                                    f"{grid.name(grid.who[r, c])}"))
    return out


def buildings_off_their_apron(grid):
    """A building whose ground ends in a step the same way on most sides: a plateau or a pit."""
    out = []
    cells = np.flatnonzero(grid.who.ravel() >= 0)
    who = grid.who.ravel()[cells]
    order = np.argsort(who, kind="stable")
    ids, first = np.unique(who[order], return_index=True)
    a = np.arange(24) * np.pi / 12
    ray = np.stack([np.cos(a), np.sin(a)], 1)[:, None] * np.arange(0.0, 150.0)[None, :, None]
    for k, c in zip(ids, np.split(cells[order], first[1:]), strict=True):
        r, q = np.unravel_index(c, grid.who.shape)
        rise = grid.top[r, q] - grid.ground[r, q]
        if len(c) < 60 or np.nanmedian(rise) < 2.5:
            continue
        own = float(np.nanmedian(grid.ground[r, q]))
        if np.nanpercentile(np.abs(grid.ground[r, q] - own), 80) > 0.4:
            continue
        mid = np.array([np.median(q) + 0.5 - grid.half[0], np.median(r) + 0.5 - grid.half[1]])
        rr, qq = grid.cell(mid + ray)
        inside = grid.who[rr, qq] == k
        z, off = grid.ground[rr, qq] - own, []
        for i in range(len(a)):
            last = np.flatnonzero(inside[i])
            s = (last[-1] if len(last) else 0)
            line = z[i, s:s + 50]
            step = np.flatnonzero(np.abs(line) > 0.5)
            if len(step) and step[0] + 6 < len(line) and np.isfinite(line).all():
                j = step[0]
                after, before = np.median(line[j + 2:j + 6]), line[max(j - 3, 0)]
                off.append(after if abs(after) > 0.5 and abs(after - before) > 0.4 else 0.0)
            else:
                off.append(0.0)
        off = np.array(off)
        for sign in (1, -1):
            if (off * sign > 0).mean() >= 0.6:
                v = float(np.median(off[off * sign > 0]))
                lat, lon = grid.port.fr.leave(*mid)
                out.append({"lat": round(float(lat), 6), "lon": round(float(lon), 6),
                            "size": round(abs(v), 2), "m2": len(c),
                            "what": f"{grid.name(k)}: its ground {own:.1f} m ends in a step "
                                    f"{v:+.1f} m on {int((off * sign > 0).mean() * 100)} % of "
                                    f"its sides"})
    return sorted(out, key=lambda h: -h["size"])


#: a deck's slab is this thick at most; less room than this under a deck lets nothing by
SLAB_M, PASS_M = 1.0, 3.5
#: narrower than this, without a step of this, it is the top of a wall, no way across
WAY_M, STEP_M = 4, 0.5


def deck_ends_off_the_ground(grid):
    """A deck that meets level ground at one side (its slab at least) and, straight across
    it, stands off level ground at the other by less than anything could pass under,
    over lower ground between: a way across, not a canopy, a slab or the top of a wall."""
    from scipy import ndimage as nd
    deck = (grid.who >= 0) & (grid.top - grid.ground > -0.1)
    even = nd.maximum_filter(grid.top, WAY_M) - nd.minimum_filter(grid.top, WAY_M) < STEP_M
    way = nd.binary_dilation(nd.binary_erosion(deck, np.ones((WAY_M, WAY_M))) & even,
                             np.ones((WAY_M, WAY_M)))
    calm = _calm(grid.ground)
    bad, size = np.zeros(deck.shape, bool), np.zeros(deck.shape)
    for a in np.arange(16) * np.pi / 8:
        d = np.array([np.sin(a), np.cos(a)])
        r, c, off = _edge(grid, deck, calm, d)
        r2, c2, off2 = _edge(grid, deck, calm, -d)
        flush = np.zeros(deck.shape, bool)
        met2 = np.abs(off2) < SLAB_M
        flush[r2[met2], c2[met2]] = True
        go = np.flatnonzero((np.abs(off) > 0.3) & (np.abs(off) < PASS_M))
        on, low = np.ones(len(go), bool), np.full(len(go), np.inf)
        beside = grid.top[r[go], c[go]] + off[go]
        for s in range(1, 81):
            q = np.round(np.stack([r[go], c[go]], 1) - s * d).astype(int)
            on &= ((q >= 0) & (q < deck.shape)).all(1)
            q = np.clip(q, 0, np.array(deck.shape) - 1)
            on &= deck[q[:, 0], q[:, 1]]
            low = np.where(on, np.fmin(low, grid.ground[q[:, 0], q[:, 1]]), low)
            met = on & flush[q[:, 0], q[:, 1]] & (s >= 4) & (low < beside - 1.0)
            bad[r[go][met], c[go][met]], size[r[go][met], c[go][met]] = True, off[go][met]
            on &= ~met
    return _hits(grid, bad & way, size, 3, lambda r, c, n, v: (
        f"level ground {v:+.1f} m off the end of {grid.name(grid.who[r, c])}, {n} m2 of its "
        f"edge, while the side across meets the ground"))


def _calm(z):
    from scipy import ndimage as nd
    return nd.maximum_filter(z, 3) - nd.minimum_filter(z, 3) < 0.25


def _edge(grid, deck, calm, d):
    """The cells where ``deck`` ends along ``d`` on level ground, and how far that ground
    is over the deck there."""
    r, c = np.nonzero(deck)
    q = [np.round(np.stack([r, c], 1) + s * d).astype(int) for s in (1, 2, 3)]
    ok = np.all([((p >= 0) & (p < deck.shape)).all(1) for p in q], axis=0)
    r, c, q = r[ok], c[ok], [p[ok] for p in q]
    free = np.all([~deck[p[:, 0], p[:, 1]] for p in q[:2]], axis=0) \
        & calm[q[2][:, 0], q[2][:, 1]]
    r, c, p = r[free], c[free], q[2][free]
    return r, c, grid.ground[p[:, 0], p[:, 1]] - grid.top[r, c]


def steps(out, k, n):
    """The ``k``-th of ``n`` shares of the steps of the drawn ground (``drawn_walls``)."""
    import drawn_walls as W
    port, got = Airport(out), []
    crests = sorted(W._crests(np.asarray(port.ground, float), 1e9), key=lambda q: tuple(q[0]))
    for p, d in crests[k::n]:
        g = np.asarray(port.ground[port.near("ground", p, W.AHEAD_M + 1.0)], float)
        i = port.near("solids", p, W.AHEAD_M)
        r = W.step_at(p, d, g, np.asarray(port.solids[i], float), np.asarray(port.owner[i]))
        if r:
            got.append((*p, *r))
    return got


def spikes(out):
    """Points of the airport's ground over ``SPIKE_M`` above, or below, all their neighbours
    and steeply so (``SPIKE_SLOPE`` to the farthest): not the top of a rise."""
    port = Airport(out)
    half = grid_shape(port)
    fine = np.array([0.05, 0.05, 0.02])
    q = np.round(np.asarray(port.ground, float).reshape(-1, 3) / fine).astype(np.int64)
    u, at = np.unique(q, axis=0, return_inverse=True)
    at, pts = at.reshape(-1, 3), u * fine
    hi, lo = np.full(len(pts), -np.inf), np.full(len(pts), np.inf)
    far, n = np.zeros(len(pts)), np.zeros(len(pts), int)
    for a, b in ((0, 1), (0, 2), (1, 0), (1, 2), (2, 0), (2, 1)):
        i, j = at[:, a], at[:, b]
        np.maximum.at(hi, i, pts[j, 2])
        np.minimum.at(lo, i, pts[j, 2])
        np.maximum.at(far, i, np.hypot(*(pts[i] - pts[j])[:, :2].T))
        np.add.at(n, i, 1)
    _xy, back, count = np.unique(u[:, :2], axis=0, return_inverse=True, return_counts=True)
    lone = (count[back.ravel()] == 1) & (n >= 6) & (np.abs(pts[:, :2]) < half).all(1)
    out = []
    for d, word in ((pts[:, 2] - hi, "above"), (lo - pts[:, 2], "below")):
        for i in np.flatnonzero(lone & (d > SPIKE_M) & (d > SPIKE_SLOPE * far)):
            lat, lon = port.fr.leave(*pts[i, :2])
            out.append({"lat": round(float(lat), 6), "lon": round(float(lon), 6),
                        "size": round(float(d[i]), 2), "m2": 1,
                        "what": f"one point of the ground {d[i]:.1f} m {word} all round it"})
    return sorted(out, key=lambda h: -h["size"])


def crossings(patch):
    """Edges of a patch that cross in plan at two heights: the mesh gets a point between."""
    from pathlib import Path

    import check_grade as CG
    import shapely
    lines = {}
    nodes, ways = CG._parse_osm(Path(patch), lines)
    edges = {}
    for w in [*ways, *(w for v in lines.values() for w in v)]:
        for a, b, za, zb in zip(w.nids, w.nids[1:], w.elevs, w.elevs[1:], strict=False):
            if a != b and za is not None and zb is not None:
                edges.setdefault((min(a, b), max(a, b)), (a, b, za, zb))
    fr = DS.Frame(*np.mean(list(nodes.values()), axis=0))
    ends = np.array([[nodes[a], nodes[b]] for a, b, _y, _z in edges.values()])
    xy = np.stack(fr.enter(ends[..., 0], ends[..., 1]), -1)
    z = np.array([e[2:] for e in edges.values()], float)
    ls = shapely.linestrings(xy)
    i, j = shapely.STRtree(ls).query(ls, predicate="intersects")
    i, j = i[i < j], j[i < j]
    p = shapely.get_coordinates(shapely.centroid(shapely.intersection(ls[i], ls[j])))

    def level(k):
        d = xy[k, 1] - xy[k, 0]
        t = ((p - xy[k, 0]) * d).sum(1) / np.maximum((d * d).sum(1), 1e-9)
        return z[k, 0] + np.clip(t, 0, 1) * (z[k, 1] - z[k, 0])
    off, out = np.abs(level(i) - level(j)), []
    for k in np.flatnonzero(off > CROSS_M):
        lat, lon = fr.leave(*p[k])
        out.append({"lat": round(float(lat), 6), "lon": round(float(lon), 6),
                    "size": round(float(off[k]), 2), "m2": 1,
                    "what": f"two edges of the patch cross {off[k]:.2f} m apart in height"})
    return out


# -- the command --------------------------------------------------------------

SPIKE_M, SPIKE_SLOPE, CROSS_M = 0.4, 0.15, 0.3
#: a fault this near a row's place is that row's
BESIDE_M = 12.0
#: a place looked at still reads the same within this (m)
SAME_READING_M = 0.15
SCREENS = (("walls", walls_through_decks), ("ground", ground_through_decks),
           ("buildings", buildings_off_their_apron), ("deck_ends", deck_ends_off_the_ground))
STEP_SHARES = 24


def _step_faults(rows, frame):
    """The ``gap`` and ``bare`` runs of the steps of :func:`steps`."""
    import drawn_walls as W
    out = {}
    for kind in ("gap", "bare"):
        runs = W.step_runs([(*q[:2], *q[3:]) for q in rows if q[2] == kind], frame)
        out[kind] = [{"lat": r["lat"], "lon": r["lon"], "m2": r["m"], "along": r["along"],
                      "size": r["gap_m"] if kind == "gap" else r["drop_m"], "what": (
                          f"open slot {r['gap_m']:.1f} m wide and {r['drop_m']:.1f} m deep "
                          f"behind a wall for {r['m']} m" if kind == "gap" else
                          f"cliff of ground {r['drop_m']:.1f} m high with no wall for {r['m']} m")}
                     for r in runs]
    return out


def _groups(icao, dirs):
    """``group_integrity``'s hard lines on the patches' plans."""
    import subprocess
    r = subprocess.run([sys.executable, os.path.join(HERE, "group_integrity.py"), icao, *dirs],
                       capture_output=True, text=True, encoding="utf-8", check=False)
    if r.returncode == 0:
        return []
    tail = [q for q in (r.stdout + r.stderr).splitlines() if "FAIL" in q] or [r.stderr[-300:]]
    return [{"lat": None, "lon": None, "size": 0.0, "m2": 0, "what": q.strip()} for q in tail]


def screens(out, icao, products, pool):
    """``({check: faults}, {check: why it did not run})``."""
    dirs = [d for _t, _p, d in products]
    jobs = {"spikes": pool.submit(spikes, out), "group_integrity": pool.submit(_groups, icao, dirs)}
    cross = [pool.submit(crossings, os.path.join(d, f"{icao}_auto.patch.osm")) for d in dirs]
    walk = [pool.submit(steps, out, k, STEP_SHARES) for k in range(STEP_SHARES)]
    found, dead = {}, {}

    def attempt(names, do):
        try:
            found.update(do())
        except Exception as exc:  # noqa: BLE001 -- a check that did not run is a FAIL
            dead.update({n: f"{type(exc).__name__}: {exc}" for n in names})
    grid = []
    attempt([n for n, _f in SCREENS], lambda: grid.append(
        list(pool.map(strip, [out] * PLACERS, range(PLACERS), [PLACERS] * PLACERS))
        and Grid(out, PLACERS)) or {})
    for name, find in SCREENS if grid else ():
        attempt([name], lambda name=name, find=find: {name: find(grid[0])})
    attempt(["gap", "bare"], lambda: _step_faults(
        [q for w in walk for q in w.result()], Airport(out).fr))
    attempt(["crossings"], lambda: {"crossings": [q for c in cross for q in c.result()]})
    for name, job in jobs.items():
        attempt([name], lambda name=name, job=job: {name: job.result()})
    return found, dead


def _metres(a, b):
    return float(np.hypot(*DS.Frame(*a).enter(*b)))


def seen_fine(check, hit, looked):
    """Why the fault is none, by someone who looked at it when it was as bad as now."""
    for q in looked.get("hits", ()):
        if q["check"] == check and hit["lat"] is not None and hit["size"] <= q["size"] + 0.3 \
                and _metres((q["lat"], q["lon"]), (hit["lat"], hit["lon"])) < SAME_M:
            return q["why"]
    return None


def judge_rows(port, rows, faults, looked):
    """One verdict per place of each row, ``PASS``, ``FAIL`` or ``NOT READ``, and why."""
    out = []
    for row in rows:
        if not row["places"]:
            out.append({"row": row["name"], "line": row["line"], "lat": None, "lon": None,
                        "verdict": "NOT READ", "why": "the row gives no place in the airport"})
        for lat, lon in row["places"]:
            now = reading(port, lat, lon)
            was = next((q for q in looked.get("rows", ())
                        if _metres((q["lat"], q["lon"]), (lat, lon)) < 1.0), None)
            beside = [f for f in faults if f["lat"] is not None and min(
                _metres((lat, lon), q) for q in f.get("along", [(f["lat"], f["lon"])])) < BESIDE_M]
            if was and was["seen"] != "pass":
                v, why = "FAIL", was["why"]
            elif beside:
                v, why = "FAIL", f"{beside[0]['check']}: {beside[0]['what']}"
            elif was is None:
                v, why = "NOT READ", "nobody looked at its picture"
            elif not np.allclose([now["ground"], *now["round"][0]], was["ground"],
                                 atol=SAME_READING_M):
                v, why = "NOT READ", "the ground changed since its picture was looked at"
            else:
                v, why = "PASS", was.get("why", "")
            out.append({"row": row["name"], "line": row["line"], "lat": lat, "lon": lon,
                        "verdict": v, "why": why,
                        "ground": [now["ground"], *now["round"][0]]})
    return out


def report(icao, rows, faults, dead):
    """The list as lines, the verdict last."""
    lines = [f"{f['check']:<16} {_where(f)}  {f['what']}  {f.get('picture', '')}" for f in faults]
    lines += [f"{'row ' + str(r['line']):<16} {_where(r)}  {r['verdict']}: {r['why']}  "
              f"{r.get('picture', '')}" for r in rows if r["verdict"] != "PASS"]
    lines += [f"{name:<16} DID NOT RUN: {why}" for name, why in dead.items()]
    good = not lines
    n = sum(r["verdict"] == "PASS" for r in rows)
    lines.append(f"{'PASS' if good else 'FAIL'} {icao}: {len(faults)} faults, {n} of {len(rows)} "
                 f"row places pass, {len(dead)} checks did not run")
    return lines


def _where(q):
    return "-" if q["lat"] is None else f"{q['lat']:.6f},{q['lon']:.6f}"


def _read_json(path):
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main(argv=None):
    # the console is UTF-8 before anything prints (#171, #125)
    import O4_Console_Encoding as _o4console
    _o4console.configure_console_streams()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("icao")
    ap.add_argument("--tile", nargs=3, action="append", required=True,
                    metavar=("TILE_DIR", "PACK", "PATCH_DIR"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--looked", help="verdicts by eye (default docs/handover-looked/ICAO.json)")
    ap.add_argument("--rows", default=os.path.join(ROOT, "docs", "SEATING-REGRESSIONS.md"))
    ap.add_argument("--no-pictures", action="store_true")
    args = ap.parse_args(argv)
    from concurrent.futures import ProcessPoolExecutor
    began = time.time()
    os.makedirs(args.out, exist_ok=True)
    looked = _read_json(args.looked or os.path.join(ROOT, "docs", "handover-looked",
                                                    f"{args.icao}.json"))
    with ProcessPoolExecutor(PLACERS) as pool:
        load(args.out, args.tile, args.icao, pool)
        found, dead = screens(args.out, args.icao, args.tile, pool)
        port = Airport(args.out)
        every = [dict(h, check=c) for c, hits in found.items() for h in hits]
        faults = [h for h in every if not seen_fine(h["check"], h, looked)]
        rows = read_rows(args.rows, args.icao, port.box)
        if not rows:
            dead["rows"] = f"no row of {args.icao} in {args.rows}"
        rows = judge_rows(port, rows, faults, looked)
        ask = [(q, f"{q.get('check') or 'row' + str(q['line'])}_{k:03d}")
               for k, q in enumerate([*faults, *(r for r in rows if r["verdict"] != "PASS")])
               if q["lat"] is not None]
        if not args.no_pictures:
            jobs = [(name, q["lat"], q["lon"], 45.0 if q.get("check") == "buildings" else 9.0)
                    for q, name in ask]
            n = 4 * PLACERS
            list(pool.map(pictures, [args.out] * n, [jobs[k::n] for k in range(n)],
                          [("ne", "sw", "top")] * n, [420] * n))
            for q, name in ask:
                q["picture"] = os.path.join(args.out, "img", name + ".jpg")
    lines = report(args.icao, rows, faults, dead)
    for name, text in (("faults.json", json.dumps({"faults": faults, "rows": rows, "dead": dead},
                                                  indent=1)), ("list.txt", "\n".join(lines))):
        with open(os.path.join(args.out, name), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text + "\n")
    print("\n".join(lines))
    print(f"{len(every) - len(faults)} more were looked at and found right; "
          f"{time.time() - began:.0f} s; {os.path.join(args.out, 'list.txt')}")
    return 0 if lines[-1].startswith("PASS") else 1


if __name__ == "__main__":
    raise SystemExit(main())

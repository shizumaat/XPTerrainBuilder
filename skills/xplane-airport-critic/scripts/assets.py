"""Scenery assets: library.txt resolution, OBJ8 meshes, .agp pieces.

``Library(xplane_root)`` maps virtual paths (``lib/airport/...``) to files
through every ``library.txt`` EXPORT row (default scenery first, then
Custom Scenery, so a custom pack wins).  ``Assets`` resolves a DSF
definition name for one pack (pack-relative first, then the library) and
caches parsed OBJ8 / AGP files.
"""

from __future__ import annotations

import dataclasses as dc
import json
import os
import re

import geo
import numpy as np

#: name fragments of things allowed in a runway safety area / near
#: pavement (fixed-by-function, frangible): lights, signs, navaids
FRANGIBLE = (
    "light",
    "lite",
    "sign",
    "papi",
    "vasi",
    "ils",
    "loc",
    "glide",
    "gs_",
    "antenna",
    "windsock",
    "wind_sock",
    "beacon",
    "approach",
    "als",
    "reil",
    "marker",
    "edge",
    "taxi_sign",
    "taxisign",
    "/signs/",
    "runway_",
    "rwy_",
    "hold",
    "stopbar",
    "guard",
)
#: name fragments of vehicles, people and ground equipment
SMALL_HINT = (
    "vehicle",
    "car_",
    "cars/",
    "truck",
    "tug",
    "people",
    "person",
    "pax",
    "crew",
    "staff",
    "baggage",
    "cart",
    "loader",
    "pushback",
    "gpu",
    "fuel",
    "bus",
    "van",
    "dolly",
    "catering",
    "stairs",
    "cone",
    "follow_me",
    "pedestrian",
    "human",
    "worker",
)
CIVIL_HINT = (
    "bridge",
    "tunnel",
    "wall",
    "deck",
    "ramp",
    "abutment",
    "retaining",
    "portal",
    "overpass",
    "underpass",
    "viaduct",
    "embank",
)
JETWAY_HINT = ("jetway", "jet_way", "jetbridge", "boarding_bridge", "airbridge", "pbb")
SMALL_REACH_M = 4.0
_NUM = re.compile(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?")


class Library:
    def __init__(self, xplane_root: str | None, cache_path: str | None = None):
        self.index: dict[str, str] = {}
        if not xplane_root:
            return
        if cache_path and os.path.isfile(cache_path):
            try:
                with open(cache_path, encoding="utf-8") as fh:
                    d = json.load(fh)
                if d.get("root") == xplane_root:
                    self.index = d["index"]
                    return
            except (OSError, ValueError, KeyError):
                pass
        roots = []
        default = os.path.join(xplane_root, "Resources", "default scenery")
        if os.path.isdir(default):
            roots += [os.path.join(default, d) for d in sorted(os.listdir(default))]
        custom = os.path.join(xplane_root, "Custom Scenery")
        order = _ini_order(custom)
        roots += list(reversed(order))  # top of scenery_packs.ini wins: read it last
        for r in roots:
            lib = os.path.join(r, "library.txt")
            if os.path.isfile(lib):
                _parse_library(lib, self.index)
        if cache_path:
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            with open(cache_path, "w", encoding="utf-8") as fh:
                json.dump({"root": xplane_root, "index": self.index}, fh)

    def get(self, vpath: str) -> str | None:
        return self.index.get(vpath)


def _ini_order(custom: str) -> list[str]:
    ini = os.path.join(custom, "scenery_packs.ini")
    out = []
    if os.path.isfile(ini):
        with open(ini, encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                if ln.startswith("SCENERY_PACK ") and not ln.startswith("SCENERY_PACK_DISABLED"):
                    p = ln.split(" ", 1)[1].strip()
                    if p.startswith("*GLOBAL_AIRPORTS*"):
                        continue
                    p = p if os.path.isabs(p) else os.path.join(os.path.dirname(custom), p)
                    out.append(p.rstrip("/"))
    elif os.path.isdir(custom):
        out = [os.path.join(custom, d) for d in sorted(os.listdir(custom))]
    return out


def _parse_library(lib: str, index: dict) -> None:
    base = os.path.dirname(lib)
    with open(lib, encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            t = ln.split()
            if len(t) < 3:
                continue
            if t[0] in ("EXPORT", "EXPORT_EXTEND"):
                v = t[1]
            elif t[0] == "EXPORT_RATIO" and len(t) >= 4:
                v = t[2]
            elif t[0] == "EXPORT_BACKUP":
                v = t[1]
                if v in index:
                    continue
            else:
                continue
            phys = ln.split(v, 1)[1].strip().replace("\\", "/").replace(":", "/")
            full = os.path.normpath(os.path.join(base, phys))
            if os.path.isfile(full) or v not in index:
                index[v] = full


@dc.dataclass
class Mesh:
    """An OBJ8's LOD-0 triangles, local ``(x east, y up, z south)`` metres."""

    tris: np.ndarray
    xmin: float
    xmax: float
    ymin: float
    ymax: float
    zmin: float
    zmax: float
    draped: bool = False
    hull: np.ndarray | None = None  # plan convex hull, (k, 2) local (east=x, north=-z)

    @property
    def reach(self) -> float:
        return float(max(abs(self.xmin), abs(self.xmax), abs(self.zmin), abs(self.zmax)))


def read_obj8(path: str) -> Mesh | None:
    try:
        with open(path, encoding="latin-1", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return None
    vt, idx, tris_cmds = [], [], []
    lod = 0
    draped = False
    for ln in lines:
        s = ln.lstrip()
        if s.startswith("ATTR_draped") or s.startswith("ATTR_layer_group_draped"):
            draped = True
        if s.startswith("VT"):
            vt.append(s[2:])
        elif s.startswith("IDX"):
            idx.append(s[5:] if s.startswith("IDX10") else s[3:])
        elif s.startswith("ATTR_LOD"):
            lod += 1
        elif s.startswith("TRIS") and lod <= 1:
            t = s.split()
            try:
                tris_cmds.append((int(t[1]), int(t[2])))
            except (IndexError, ValueError):
                pass
    if not vt:
        return None
    V = _numbers(vt, 3, float)
    ind = _numbers(idx, 0, np.int64)
    sel = [ind[o : o + c] for o, c in tris_cmds if o + c <= len(ind)]
    T = np.zeros((0, 3, 3))
    if sel:
        ii = np.concatenate(sel)
        ii = ii[(ii >= 0) & (ii < len(V))]
        ii = ii[: len(ii) // 3 * 3]
        T = V[ii].reshape(-1, 3, 3)
    P = T.reshape(-1, 3) if len(T) else V
    lo, hi = P.min(0), P.max(0)
    return Mesh(
        T,
        float(lo[0]),
        float(hi[0]),
        float(lo[1]),
        float(hi[1]),
        float(lo[2]),
        float(hi[2]),
        draped,
        convex_hull(np.stack([P[:, 0], -P[:, 2]], 1)),
    )


def convex_hull(P: np.ndarray, k: int = 48) -> np.ndarray:
    """Plan hull of points as the extreme point in ``k`` directions
    (counter-clockwise; exact for boxes, within a few cm for curves)."""
    if len(P) < 3:
        return P
    t = np.linspace(0, 2 * np.pi, k, endpoint=False)
    D = np.stack([np.cos(t), np.sin(t)], 1)
    idx = np.argmax(P @ D.T, axis=0)
    idx = idx[np.concatenate([[True], idx[1:] != idx[:-1]])]
    while len(idx) > 1 and idx[-1] == idx[0]:
        idx = idx[:-1]
    return P[idx]


def _numbers(rows: list, keep: int, dtype) -> np.ndarray:
    """Parse whitespace rows in one go; ``keep`` leading columns (0 = all,
    flattened).  A malformed row falls back to a per-row parse."""
    try:
        if keep:
            a = np.array(" ".join(rows).split(), dtype=float)
            n = len(a) // len(rows)
            return a.reshape(len(rows), n)[:, :keep].astype(dtype)
        return np.array(" ".join(rows).split(), dtype=float).astype(dtype)
    except ValueError:
        out = []
        for r in rows:
            vals = []
            for t in r.split():
                m = _NUM.match(t)
                vals.append(float(m.group(0)) if m else 0.0)
            if keep:
                out.append((vals + [0.0] * keep)[:keep])
            else:
                out.extend(vals)
        return np.array(out, dtype=float).astype(dtype)


@dc.dataclass
class Agp:
    path: str
    objects: list
    pieces: list  # (e, n, rot, height, obj_index, draped)
    tile: np.ndarray  # footprint ring, local metres about the anchor


def read_agp(path: str) -> Agp | None:
    try:
        with open(path, encoding="latin-1", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return None
    base = os.path.dirname(path)
    objects, raw, tile = [], [], None
    anchor = (0.0, 0.0)
    sc = width = height = None
    rotation = 0.0
    for ln in lines:
        t = ln.split()
        if not t:
            continue
        k = t[0]
        try:
            if k == "OBJECT" and len(t) >= 2:
                objects.append(os.path.join(base, ln.split(None, 1)[1].strip().replace("\\", "/")))
            elif k == "OBJ_DELTA" and len(t) >= 6:
                raw.append((float(t[1]), float(t[2]), float(t[3]), float(t[4]), int(t[5]), False))
            elif k in ("OBJ_DRAPED", "OBJ_GRADED") and len(t) >= 5:
                raw.append((float(t[1]), float(t[2]), float(t[3]), 0.0, int(t[4]), True))
            elif k == "ANCHOR_PT" and len(t) >= 3:
                anchor = (float(t[1]), float(t[2]))
            elif k == "TEXTURE_SCALE" and len(t) >= 2:
                sc = (float(t[1]), float(t[2]) if len(t) > 2 else float(t[1]))
            elif k == "TEXTURE_WIDTH":
                width = float(t[1])
            elif k == "TEXTURE_HEIGHT":
                height = float(t[1])
            elif k == "ROTATION":
                rotation = float(t[1])
            elif k == "TILE" and len(t) >= 5:
                tile = [float(x) for x in t[1:5]]
        except ValueError:
            continue
    if not sc or width is None:
        return None
    mpp = (width / sc[0], (height or width) / sc[1])

    def loc(s, t):
        e, n = (s - anchor[0]) * mpp[0], (t - anchor[1]) * mpp[1]
        return geo.rotate_cw(e, n, rotation)

    pieces = []
    for s, t, rot, h, i, draped in raw:
        e, n = loc(s, t)
        pieces.append((float(e), float(n), rot + rotation, h, i, draped))
    ring = None
    if tile:
        s1, t1, s2, t2 = tile
        c = np.array([loc(s1, t1), loc(s2, t1), loc(s2, t2), loc(s1, t2)], float)
        ring = c
    return Agp(path, objects, pieces, ring)


class Assets:
    """Resolve and cache the definitions of one scenery pack."""

    def __init__(self, library: Library):
        self.lib = library
        self._obj: dict[str, Mesh | None] = {}
        self._agp: dict[str, Agp | None] = {}

    def resolve(self, pack: str, vpath: str) -> str | None:
        local = os.path.join(pack, vpath.replace("\\", "/"))
        if os.path.isfile(local):
            return local
        return self.lib.get(vpath)

    def obj(self, path: str | None) -> Mesh | None:
        if not path:
            return None
        if path not in self._obj:
            self._obj[path] = read_obj8(path)
        return self._obj[path]

    def agp(self, path: str | None) -> Agp | None:
        if not path:
            return None
        if path not in self._agp:
            self._agp[path] = read_agp(path)
        return self._agp[path]


def classify(name: str, reach: float | None, mesh: Mesh | None = None) -> str:
    """``ground`` | ``jetway`` | ``civil`` | ``frangible`` | ``small`` | ``structure``: from the
    definition name and, when parsed, the OBJ8 (draped or under 1 m tall and
    wider than a vehicle = ground paint / pavement piece)."""
    low = name.lower()
    if mesh is not None and (
        mesh.draped or (mesh.ymax - mesh.ymin < 1.0 and mesh.reach > SMALL_REACH_M)
    ):
        return "ground"
    if any(h in low for h in JETWAY_HINT):
        return "jetway"
    if any(h in low for h in CIVIL_HINT):
        return "civil"
    if any(h in low for h in FRANGIBLE):
        return "frangible"
    if any(h in low for h in SMALL_HINT) or (reach is not None and reach < SMALL_REACH_M):
        return "small"
    return "structure"


def footprint(mesh: Mesh, heading: float) -> np.ndarray:
    """Plan footprint (convex hull, else the box) of an OBJ8 placed at
    heading, local ``(e, n)`` about its anchor."""
    if mesh.hull is not None and len(mesh.hull) >= 3:
        xs, ns = mesh.hull[:, 0], mesh.hull[:, 1]
    else:
        xs = np.array([mesh.xmin, mesh.xmax, mesh.xmax, mesh.xmin])
        ns = np.array([-mesh.zmin, -mesh.zmin, -mesh.zmax, -mesh.zmax])
    e, n = geo.rotate_cw(xs, ns, heading)
    return np.stack([e, n], 1)


def placed_tris(mesh: Mesh, heading: float) -> np.ndarray:
    """OBJ8 triangles turned to ``(e, n, up)`` about the anchor."""
    T = mesh.tris
    e, n = geo.rotate_cw(T[..., 0], -T[..., 2], heading)
    return np.stack([e, n, T[..., 1]], -1)


__all__ = [
    "Library",
    "Assets",
    "Mesh",
    "Agp",
    "read_obj8",
    "read_agp",
    "classify",
    "footprint",
    "placed_tris",
    "FRANGIBLE",
]

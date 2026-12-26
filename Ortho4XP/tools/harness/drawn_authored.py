"""The drawn gate's AUTHORED-GROUND layer (owner 2026-12-20): does the drawn
ground stand at the heights the pack's file states, moved with its
structures?

A pack that ships its authored ground (``auto_patch_v2.airport.
authored_ground``, schema 2) has every fixed object moved by its structure's
one shift, so the only thing that can float or bury one is the ground.  Each
pad with a height and each floor is read at points :data:`IN_M` inside its
edge (the edge itself is a wall or a step) and at one point in its middle:
the drawn mesh against the stated height plus the shift the build recorded
(the sidecar's ``authored_ground.shifts``).

THE AUTHOR'S HEIGHTS, one command for an airport (goal card and spec
``author-heights-20261221`` part 6): the pack's WRITTEN DSF rows and OBJ
files, the tile DSFs' drawn mesh, the patch's roles and the survey raster,
never the engine's plan.  Bars are absolute:

* ``floors`` -- every object the author stood on a building's floor or roof
  (his heights, ``msfs2xp_placements.csv``: his ground is one level under
  both) stands within :data:`FLOOR_M` of that surface as installed.  A face
  with another floor within :data:`HIDDEN_M` over it is no floor.
* ``as_delivered`` -- every row at a fixed height stands at the pack's own
  height plus the one shift of its group (RULINGS 2026-12-22b), so does every
  row over the ground that a group holds (the patch sidecar's ``models``),
  every other row is the pack's own, none is lost (RULINGS 2026-12-21b); a model
  of which no point comes near the drawn ground
  is LISTED.
* ``on_ground`` -- every model the author stood on the ground (a row on the ground, or
  one the pack's list states no height for) has its feet, what of it is within
  :data:`FOOT_M` of its zero, within :data:`GROUND_M` of the drawn mesh.
* ``under_deck`` -- between the author's floors on either side of a pack deck
  the drawn ground stays within :data:`HUMP_M` over the straight line and has
  no step over ``drawn_roads.ROAD_STEP_M``.
* ``deck_floors`` -- under a bridge he drew as a model, and :data:`FACE_M` round it,
  each flat shape of his is drawn within :data:`FLAT_OFF_M` of his height plus the
  bridge's structure's shift (owner RULINGS 2026-12-25a); one at the deck's height
  is its landing, a place the airside pavement covers is LISTED.
* ``roads_clear`` -- the drawn mesh is over no pack road by more than
  :data:`BAR_M`: the level faces of the pack's big models seen from
  above, off the author's shapes.  Airside places are LISTED apart.
* ``survey`` -- every place within :data:`NEAR_AUTHOR_M` of the author's shapes
  over :data:`OFF_M` off the survey, with the reason that FORCES it, a height no
  route from a fixed one can miss at the law's own slopes (:func:`reasons`):
  ``airside grade law``, ``author's ground``, ``road limit``; ``none`` fails.
* ``groups`` -- ``group_integrity``'s card of the same products (C1, C2).

    venv/bin/python tools/harness/drawn_authored.py ICAO [--pack DIR]
        [--patches DIR] [--custom-scenery DIR] [--tile-dir DIR ...]
        [--only floors,survey] [--json OUT]

Exit 0 only when no check fails; one that could not be measured fails, one
that has nothing to read at this airport is named so and does not.  Read-only.
Twin ``tests/test_drawn_authored.py``.
"""
from __future__ import annotations

import argparse
import collections
import csv
import dataclasses
import glob
import json
import math
import os
import sys
import tempfile
import time
import typing as _t

import numpy as np
import shapely

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.dirname(_HERE), os.path.join(_HERE, "..", "..", "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

__all__ = ["BAR_M", "IN_M", "FLOOR_M", "HUMP_M", "OFF_M", "authored_layer", "Scene", "load",
           "floors", "as_delivered", "on_ground", "under_deck", "deck_floors", "roads_clear",
           "survey", "reasons",
           "CHECKS", "main"]

#: the format's own step (``terrain_contract.STEP_M``): heights this close
#: are one height
BAR_M = 0.05
#: how far inside a shape's edge it is read (m)
IN_M = 2.0
#: at most this many points of one shape
_POINTS = 40
#: an object the author stood on a floor stands this near it (goal card)
FLOOR_M = 0.15
#: a model's feet: its lowest point in each :data:`FOOT_CELL_M` square of its plan
#: that is this near its zero; how far off the drawn ground one may stand; and round it
#: the ground that is nearest to it counts (it may stand at the edge of a wall)
FOOT_M, FOOT_CELL_M, GROUND_M, ROUND_M = 0.3, 4.0, 0.5, 0.6
#: a floor face with another so near over it is hidden: nothing stands between
HIDDEN_M = 0.5
#: a BUILDING model: wider and taller than this; what stands ON one is smaller
#: than :data:`SMALL_M` and at least :data:`RAISED_M` over the author's ground
BUILDING_M, STOREY_M, SMALL_M, RAISED_M = 25.0, 2.5, 12.0, 1.0
#: a big model (a deck, a road, a building)
BIG_M = 16.0
#: a level face: its normal this near the vertical (a road climbs 8 % or so)
LEVEL = 0.985
#: the ground under a deck may stand this far over the line between the floors
#: on its two sides (the owner's pavement step, twice: the mesh's own chords)
HUMP_M = 0.1
#: the rows at a fixed height move as one within this (m)
SHIFT_M = 0.01
#: a passage: its two floors face each other across no more than this, and
#: each starts within :data:`FACE_M` of the deck
PASSAGE_M, FACE_M = 150.0, 20.0
#: and both lie at least this far under it (a floor at the deck is its abutment)
HEADROOM_M = 2.0
#: a shape of his this level is flat; drawn off its height past this it is not his
#: floor; read on a grid of this (m)
FLAT_M, FLAT_OFF_M, FLAT_CELL_M = 0.15, 0.5, 2.0
#: places smaller than this are not listed (a road a car's length long)
AREA_M2 = 20.0
#: the survey check: how near the author's shapes, how far off is a place, and
#: how much of it a forced height may leave unexplained
NEAR_AUTHOR_M, OFF_M, EXPLAIN_M = 60.0, 1.0, 0.5
#: the survey check's grid (m), and what the drawn ground may break a slope by
#: between two cells before it is a step
CELL_M, STEP_LEFT_M = 5.0, 0.25


def _frame(lat0: float) -> _t.Callable[[float, float], tuple[float, float]]:
    """Local metres from lon/lat, good over one airport."""
    kx = 111_320.0 * math.cos(math.radians(lat0))
    return lambda lon, lat: (lon * kx, lat * 111_320.0)


def _points(shape) -> np.ndarray:
    p = shape.polygon
    inner = p.buffer(-IN_M)
    mid = p.representative_point()
    if inner.is_empty:
        return np.array([[mid.x, mid.y]])
    ring = shapely.get_coordinates(inner)
    return np.vstack([[mid.x, mid.y], ring[::max(1, len(ring) // _POINTS)]])


def authored_layer(pack_root: str, sidecar: str, mesh_z: _t.Callable[[float, float], float],
                   top: int = 25) -> dict | None:
    """The layer for the pack at ``pack_root`` (``None``: it ships no
    authored ground, no layer).  ``mesh_z(lon, lat)`` the drawn ground."""
    from auto_patch_v2.airport import authored_ground as AG
    path = AG.path_in(pack_root)
    if not path or AG.refused("", pack_root):
        return None
    with open(path, encoding="utf-8") as fh:
        first = json.load(fh)["features"][0]["geometry"]["coordinates"]
    while isinstance(first[0], list):
        first = first[0]
    to_xy = _frame(float(first[1]))
    ground = AG.read(pack_root, to_xy)
    try:
        with open(sidecar, encoding="utf-8") as fh:
            rec = json.load(fh)["authored_ground"]
    except (OSError, ValueError, KeyError):
        return {"verdict": "NOT MEASURED", "why": "the build recorded no shifts"}
    if rec["file"] != ground.sha256:
        return {"verdict": "NOT MEASURED", "why": "the build read another version of the file"}
    if len(set(rec["shifts"].values())) > 1 and rec.get("models"):
        return {"verdict": "NOT MEASURED", "why": "his ground holds at his objects only and moves "
                "in groups of ours: ``group_integrity.py`` G10 and G11 read it"}
    sites, n = [], 0
    for s in ground.of("pad", "floor"):
        if not s.z:
            continue
        xy = _points(s)
        want = s.at(xy) + float(rec["shifts"][str(s.structure)])
        ll = xy / np.array(to_xy(1.0, 1.0))
        off = np.array([mesh_z(float(x), float(y)) for x, y in ll]) - want
        n += int(np.isfinite(off).sum())
        if np.isfinite(off).any():
            k = int(np.nanargmax(np.abs(off)))
            if abs(off[k]) > BAR_M:
                sites.append({"shape": f"{s.kind} {s.structure}.{s.n}",
                              "lat": round(float(ll[k][1]), 7), "lon": round(float(ll[k][0]), 7),
                              "want_m": round(float(want[k]), 2), "off_m": round(float(off[k]), 2)})
    sites.sort(key=lambda r: -abs(r["off_m"]))
    return {"verdict": "FAIL" if sites else ("PASS" if n else "NOT MEASURED"), "bar_m": BAR_M,
            "measured": n, "failed": len(sites), "sites": sites[:top]}


# -- the products of one airport ----------------------------------------------

@dataclasses.dataclass
class Row:
    """One written object row: ``base`` is where the row puts the model's own
    zero as X-Plane draws it."""

    tile: str
    object: str
    kind: str
    lat: float
    lon: float
    hdg: float
    base: float
    #: the height the row itself states (0 for one on the ground)
    stated: float = 0.0


class Scene:
    """What X-Plane draws at one airport and what the author stated."""

    def __init__(self, icao: str, rows: list, frame, corners: np.ndarray, *, pack_root: str = "",
                 ground=None, delivered=(), placements=(), roles=(), survey=None,
                 solid: "_t.Callable | None" = None, held: "_t.Mapping | None" = None,
                 ends=(), shifts: "_t.Mapping | None" = None):
        self.icao, self.rows, self.frame, self.pack_root = icao, rows, frame, pack_root
        self.ground = ground
        self.delivered = delivered          # (tile, object, kind, lat, lon, heading, height)
        self.held = held or {}              # (lat, lon) -> [(group, his height, over ground)]
        self.ends = ends                    # the sidecar's ``landings`` of kind ``end``
        self.shifts = shifts or {}          # structure -> how far it moved
        self.placements = placements        # msfs2xp_placements.csv's rows
        self.roles = roles                  # [(role, polygon in the frame)] of the patches
        self.survey = survey                # survey(lats, lons) -> z
        self.corners = corners              # the drawn mesh's triangles (n, 3, 3) in the frame
        self.solid = solid or self._solid
        self._models: dict = {}
        self._tree = shapely.STRtree(shapely.polygons(corners[:, :, :2]))

    def _solid(self, name: str) -> np.ndarray:
        """The solid triangles ``(n, 3, 3)`` of one model as it is drawn from
        near by: a stand-in for afar (every ``ATTR_LOD`` that has any
        triangles starts farther out) is none."""
        from auto_patch_v2.airport.obj8 import parse_obj8
        path = os.path.join(self.pack_root, *name.split("/"))
        try:
            near, lods = 0.0, set()
            with open(path, "rb") as fh:
                for ln in fh:
                    w = ln.split() if ln.lstrip()[:4] in (b"ATTR", b"TRIS") else ()
                    if w and w[0] == b"ATTR_LOD":
                        near = float(w[1])
                    elif w and w[0] == b"TRIS":
                        lods.add(near)
            g = parse_obj8(path, at_rest=True) if 0.0 in lods else None
        except (OSError, ValueError, IndexError):
            g = None
        if g is None:
            return np.zeros((0, 3, 3))
        t = g.solid[~g.under_terrain] if len(g.under_terrain) else g.solid
        return g.vertices[t].reshape(-1, 3, 3)

    def model(self, name: str) -> tuple:
        """``(triangles, width, height, lowest)`` of a model."""
        if name not in self._models:
            t = self.solid(name) if name.lower().endswith(".obj") else np.zeros((0, 3, 3))
            if not len(t):
                self._models[name] = (t, 0.0, 0.0, 0.0)
            else:
                lo, hi = t.reshape(-1, 3).min(0), t.reshape(-1, 3).max(0)
                e = hi - lo
                self._models[name] = (t, float(max(e[0], e[2])), float(e[1]), float(lo[1]))
        return self._models[name]

    def placed(self, r: Row, tris: np.ndarray) -> np.ndarray:
        """Model triangles ``(n, 3, 3)`` as the row draws them: (east, north, z)."""
        e, n = self.frame.enter(r.lat, r.lon)
        h = math.radians(r.hdg)
        x, y, z = tris[..., 0], tris[..., 1], tris[..., 2]
        return np.stack([e + x * math.cos(h) - z * math.sin(h),
                         n - x * math.sin(h) - z * math.cos(h), r.base + y], axis=-1)

    def z(self, xy) -> np.ndarray:
        """The drawn mesh at points of the frame (nan off it)."""
        xy = np.asarray(xy, float).reshape(-1, 2)
        i, j = self._tree.query(shapely.points(xy), predicate="intersects")
        out = np.full(len(xy), -np.inf)
        np.maximum.at(out, i, _on(self.corners[j], xy[i]))
        return np.where(np.isfinite(out), out, np.nan)

    def ll(self, xy) -> list:
        la, lo = self.frame.leave(*np.asarray(xy, float))
        return [round(float(la), 7), round(float(lo), 7)]


def _on(tris: np.ndarray, xy: np.ndarray) -> np.ndarray:
    """The height of triangle ``k`` at point ``k`` (-inf on an upright one)."""
    a, u, v = tris[:, 0], tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    d = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    w = xy - a[:, :2]
    ok = np.abs(d) > 1e-9
    d = np.where(ok, d, 1.0)
    z = a[:, 2] + (w[:, 0] * v[:, 1] - w[:, 1] * v[:, 0]) / d * u[:, 2] \
        + (u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]) / d * v[:, 2]
    return np.where(ok, z, -np.inf)


def _up(tris: np.ndarray, least: float) -> np.ndarray:
    """The placed triangles seen from above (X-Plane draws a face whose
    corners run clockwise) and no steeper than ``least`` allows."""
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    a = np.linalg.norm(n, axis=1)
    return tris[(-n[:, 2] > least * a) & (a > 1e-3)]


#: the airport has nothing a check reads: no pass, and no fault either
NOTHING = "NOTHING TO READ"


def _result(sites: list, measured: int, worst: _t.Callable, **more) -> dict:
    """A check's card, its failing ``sites`` worst first."""
    sites = sorted(sites, key=worst, reverse=True)
    return {"verdict": "FAIL" if sites else "PASS" if measured else NOTHING, "measured": measured,
            "failed": len(sites), "sites": sites, **more}


def _unmeasured(why: str) -> dict:
    return {"verdict": "NOT MEASURED", "why": why, "measured": 0, "failed": 0, "sites": []}


# -- objects on floors ---------------------------------------------------------

def _authored(scene: Scene) -> dict:
    """``{row number: (model, height over the author's ground)}`` of the rows
    the converter's own list states a height over the ground for."""
    from scipy.spatial import cKDTree
    said = [c for c in scene.placements if c["msfs_alt_is_agl"] == "yes"]
    if not said:
        return {}
    at = [scene.frame.enter(float(c["lat"]), float(c["lon"])) for c in said]
    have = [scene.frame.enter(r.lat, r.lon) for r in scene.rows]
    out, alike = {}, collections.defaultdict(list)
    # a model may be drawn from other models' files: its row names them
    parts = [{p.rsplit("@", 1)[0] for p in (c.get("final_parts") or "").split()} for c in said]
    for k, near in enumerate(cKDTree(at).query_ball_point(have, 0.6)):
        name = scene.rows[k].object.rsplit("/", 1)[-1]
        own = sorted((math.dist(at[n], have[k]), n) for n in near
                     if name.startswith(said[n]["model"]) or name[:-4] in parts[n])
        if own:
            alike[name, tuple(sorted(n for d, n in own if d < own[0][0] + 0.05))].append(k)
    for (_name, own), ks in alike.items():      # one over another: in the order of their heights
        own = sorted(own, key=lambda n: float(said[n]["height_above_ground_m"]))
        for i, k in enumerate(sorted(ks, key=lambda k: scene.rows[k].base)):
            n = own[min(i, len(own) - 1) if len(ks) >= len(own) else i * len(own) // len(ks)]
            out[k] = (said[n]["model"], float(said[n]["height_above_ground_m"]))
    return out


def floors(scene: Scene) -> dict:
    """Objects the author stood on a building's floor or roof, as installed."""
    said = _authored(scene)
    if not said:
        return _unmeasured("the pack states no height over the author's ground")
    small, faces, of = {}, [], []
    for k, (model, over) in said.items():
        r = scene.rows[k]
        tris, wide, tall, low = scene.model(r.object)
        if wide > BUILDING_M and tall > STOREY_M:
            up = _up(scene.placed(r, tris), LEVEL)
            faces.append(up)
            of.append(np.full(len(up), k))
        elif len(tris) and over >= RAISED_M and wide < SMALL_M:
            key = (model, round(r.lon, 6), round(r.lat, 6), round(over, 1))
            if key not in small or low < scene.model(scene.rows[small[key]].object)[3]:
                small[key] = k          # a model of several parts stands on its lowest
    ks = np.array(sorted(small.values()), int)
    if not len(ks) or not sum(map(len, faces)):
        return _result([], 0, len, raised=len(ks))
    face, of = np.concatenate(faces), np.concatenate(of)
    pts = np.array([scene.frame.enter(scene.rows[k].lat, scene.rows[k].lon) for k in ks], float)
    i, j = shapely.STRtree(shapely.polygons(face[:, :, :2])).query(
        shapely.points(pts), predicate="intersects")
    z, host = _on(face[j], pts[i]), of[j]
    base, over = np.array([r.base for r in scene.rows]), np.zeros(len(scene.rows))
    over[list(said)] = [v[1] for v in said.values()]
    foot = np.array([scene.model(scene.rows[k].object)[3] for k in ks])
    said_z = z - base[host] + over[host]            # the face over the author's ground
    same = np.hypot(*(pts[i] - np.array([scene.frame.enter(
        scene.rows[h].lat, scene.rows[h].lon) for h in host])).T) < 0.1
    sites, n = [], 0
    for a in np.unique(i):
        m = i == a
        cover = said_z[m]
        gaps = over[ks[a]] + foot[a] - cover
        lid = (cover[None] > cover[:, None] + BAR_M) & (cover[None] <= cover[:, None] + HIDDEN_M)
        ok = (np.abs(gaps) < FLOOR_M) & ~lid.any(1) & ~same[m]
        if not ok.any():
            continue
        n += 1
        b = np.flatnonzero(ok)[np.argmin(np.abs(gaps[ok]))]
        off = float(base[ks[a]] + foot[a] - z[m][b])
        if abs(off) > FLOOR_M:
            sites.append((scene.rows[host[m][b]], off, scene.rows[ks[a]]))
    by = collections.defaultdict(list)
    for h, off, r in sites:
        by[h.object.rsplit("/", 1)[-1].rsplit("_", 1)[0],
           round(h.lat, 5), round(h.lon, 5)].append((off, r))
    out = []
    for (name, _la, _lo), v in by.items():
        off, r = max(v, key=lambda x: abs(x[0]))
        out.append({"lat": round(r.lat, 7), "lon": round(r.lon, 7), "off_m": round(off, 2),
                    "floor": name, "objects": len(v),
                    "median_m": round(float(np.median([x[0] for x in v])), 2)})
    return _result(out, n, lambda s: abs(s["off_m"]), bar_m=FLOOR_M, raised=len(ks)) | {
        "failed": len(sites), "floors_with_faults": len(out)}


# -- one base per structure ------------------------------------------------------

def as_delivered(scene: Scene) -> dict:
    """The written rows against the pack's own (:attr:`Scene.delivered`)."""
    if not scene.delivered:
        return _unmeasured("the pack's own rows were not read")
    have = collections.defaultdict(list)
    for r in scene.rows:
        have[r.tile, r.object, round(r.lat, 6), round(r.lon, 6), round(r.hdg % 360.0, 1)].append(r)
    off, sites = collections.defaultdict(list), []
    for tile, obj, kind, lat, lon, hdg, height in scene.delivered:
        got = have.get((tile, obj, round(lat, 6), round(lon, 6), round(hdg % 360.0, 1)), [])
        # (one a group holds is written at his height, whatever kind it was)
        group, height, kind = next(((g, z, "OBJECT_MSL") for g, z, over in scene.held.get(
            (round(lat, 6), round(lon, 6)), ()) if (over is None) == (kind == "OBJECT_MSL")
            and abs((z if over is None else over) - height) < 0.002), (0, height, kind))
        r = min(got, key=lambda r: (r.kind != kind, abs(r.stated - height)), default=None)
        if r is not None:
            got.remove(r)
        where = {"object": obj, "lat": lat, "lon": lon}
        if r is None or r.kind != kind or (kind != "OBJECT_MSL" and abs(r.stated - height) > 0.001):
            sites.append(where | {"off_m": math.inf, "why": "lost" if r is None else "rewritten"})
        elif kind == "OBJECT_MSL":
            off[group].append((r.stated - height, where))
    shifts = {g: float(np.median([d for d, _w in v])) for g, v in off.items()}
    sites += [w | {"off_m": round(d - shifts[g], 3), "why": "moved alone"} for g, v in off.items()
              for d, w in v if abs(d - shifts[g]) > SHIFT_M]
    return _result(sites, len(scene.delivered), lambda s: abs(s["off_m"]), bar_m=SHIFT_M,
                   shift_m=round(float(np.median([*shifts.values(), *[0.0][len(shifts):]])), 3),
                   groups=len(shifts), fixed_rows=sum(map(len, off.values())),
                   floating=_off_ground(scene))


def _lowest(tris: np.ndarray) -> np.ndarray:
    """The lowest corner of the placed ``tris`` in each :data:`FOOT_CELL_M` square."""
    v = np.unique(np.round(tris.reshape(-1, 3), 2), axis=0)
    cell = np.floor(v[:, :2] / FOOT_CELL_M).astype(np.int64)
    o = np.lexsort((v[:, 2], cell[:, 1], cell[:, 0]))
    return v[o][np.r_[True, (np.diff(cell[o], axis=0) != 0).any(1)]]


def on_ground(scene: Scene) -> dict:
    """The feet of what the author stood on the ground against the drawn mesh, a site
    per model (its files together) at the foot that is farthest off."""
    said, feet, of = _authored(scene), [], []
    for k, r in enumerate(scene.rows):
        over = said[k][1] if k in said else None if r.kind == "OBJECT_MSL" else r.stated
        tris = scene.model(r.object)[0]
        if over is None or abs(over) > BAR_M or not len(tris):
            continue
        v = _lowest(scene.placed(r, tris))
        v = v[np.abs(v[:, 2] - r.base) <= FOOT_M]
        feet.append(v)
        of.append(np.full(len(v), k))
    if not feet:
        return _result([], 0, len)
    v, of = np.concatenate(feet), np.concatenate(of)
    gaps = np.stack([v[:, 2] - scene.z(v[:, :2] + ROUND_M * np.array(d)) for d in (
        (0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))])
    gap = gaps[np.nan_to_num(np.abs(gaps), nan=np.inf).argmin(0), np.arange(len(v))]
    v, of, gap = (a[np.isfinite(gap)] for a in (v, of, gap))
    models: dict = collections.defaultdict(list)
    for q in np.split(np.arange(len(of)), np.flatnonzero(np.diff(of)) + 1) if len(of) else ():
        r = scene.rows[of[q[0]]]
        models[said.get(of[q[0]], (r.object.rsplit("/", 1)[-1],))[0],
               round(r.lat, 5), round(r.lon, 5)].append(q)
    sites = []
    for (name, _la, _lo), q in models.items():
        q = np.concatenate(q)
        w = q[np.argmax(np.abs(gap[q]))]
        if abs(gap[w]) > GROUND_M:
            la, lo = scene.ll(v[w, :2])
            sites.append({"lat": la, "lon": lo, "off_m": round(float(gap[w]), 2), "model": name,
                          "median_m": round(float(np.median(gap[q])), 2), "feet": len(q),
                          "off": int((np.abs(gap[q]) > GROUND_M).sum()),
                          "row": scene.rows[of[w]].kind})
    return _result(sites, len(models), lambda s: abs(s["off_m"]), bar_m=GROUND_M)


def _off_ground(scene: Scene) -> list:
    """The big models of which no point comes near the drawn ground, for a
    pack that states no structure (LISTED: a bridge between two buildings
    hangs as its author drew it)."""
    low: dict = {}
    for r in scene.rows:
        tris, wide, _tall, _low = scene.model(r.object)
        if wide < BIG_M:
            continue
        v = _lowest(scene.placed(r, tris))
        gap = v[:, 2] - scene.z(v[:, :2])
        if np.isfinite(gap).any():
            key = (round(r.lat, 5), round(r.lon, 5), round(r.base, 1))
            low[key] = min(low.get(key, (math.inf, ""))[:2],
                           (float(np.nanmin(gap)), r.object.rsplit("/", 1)[-1]))
    return [{"model": name, "lat": la, "lon": lo, "floats_m": round(g, 2)}
            for (la, lo, _b), (g, name) in sorted(low.items(), key=lambda e: -e[1][0]) if g > OFF_M]


# -- the ground under a deck and beside the pack's roads -------------------------

def under_deck(scene: Scene) -> dict:
    """The drawn ground of each passage under a pack deck, over the straight
    line between the author's floors on its two sides."""
    from drawn_roads import ROAD_STEP_M
    if scene.ground is None:
        return _unmeasured("the pack ships no authored ground")
    decks = scene.ground.of("deck")
    plans = [s.polygon for s in scene.ground.ground()]
    walls = shapely.union_all([s.line for s in scene.ground.of("wall")])
    tree = shapely.STRtree(plans)
    own = shapely.union_all([p.buffer(-0.3) for p in plans])
    for g in (walls, own):
        shapely.prepare(g)
    sites, open_, n = [], [], 0
    # a deck the file states in several polygons is one
    parts = shapely.get_parts(shapely.union_all([d.polygon.buffer(0.2) for d in decks]))
    for deck in parts:
        of = [d for d in decks if d.polygon.intersects(deck)]
        under = min(min(d.z2) for d in of) + _shift(scene, of[0])
        near = [int(k) for k in tree.query(deck, predicate="dwithin", distance=FACE_M)]
        found = []
        for a in near:
            edge = plans[a].boundary.intersection(deck.buffer(FACE_M))
            for p in shapely.points(shapely.get_coordinates(shapely.segmentize(edge, 2.0))):
                for b in near:
                    if a < b:
                        got = _passage(scene, shapely.shortest_line(p, plans[b]), deck, walls, own)
                        if got is not None and max(got[1][0], got[1][-1]) < under - HEADROOM_M:
                            found.append(got)
        n += len(found)
        bad = []
        for at, z in found:
            line = np.linspace(z[0], z[-1], len(z))
            over, step = z - line, np.abs(z[2:] - z[:-2])
            k, m = int(over.argmax()), int(step.argmax())
            if over[k] > HUMP_M or step[m] > ROAD_STEP_M:
                bad.append((float(over[k]), float(step[m]), at[k], z[0], z[-1], z[k]))
        if bad:
            w = max(bad, key=lambda f: max(f[0], f[1]))
            la, lo = scene.ll(w[2])
            sites.append({"deck": f"{of[0].structure}.{of[0].n}", "lat": la, "lon": lo,
                          "hump_m": round(max(f[0] for f in bad), 2),
                          "step_in_1m": round(max(f[1] for f in bad), 2),
                          "ground_m": round(float(w[5]), 2),
                          "floors_m": [round(float(w[3]), 2), round(float(w[4]), 2)],
                          "lines": len(bad), "read": len(found)})
        elif not found:
            la, lo = scene.ll(deck.representative_point().coords[0])
            open_.append({"deck": f"{of[0].structure}.{of[0].n}", "lat": la, "lon": lo})
    return _result(sites, n, lambda s: max(s["hump_m"], s["step_in_1m"]), bar_m=HUMP_M,
                   decks=len(parts), no_passage=open_)


def _passage(scene: Scene, ln, deck, walls, own) -> "tuple | None":
    """``(points, drawn heights)`` every half metre along the line ``ln`` from
    one floor of the author to another, both a metre inside, where it is a way
    under ``deck`` with no floor or wall of his on it; else ``None``."""
    length = ln.length
    if not 4.0 <= length <= PASSAGE_M:
        return None
    part = ln.intersection(deck)
    if part.length < 0.5 * length or shapely.distance(deck, shapely.Point(ln.coords[1])) > FACE_M:
        return None
    if ln.intersection(own).length > 0.5 or shapely.intersects(walls, shapely.LineString(
            [ln.interpolate(0.6), ln.interpolate(length - 0.6)])):
        return None
    (x0, y0), (x1, y1) = ln.coords
    t = np.r_[np.arange(-1.0, length + 1.0, 0.5), length + 1.0]
    at = np.column_stack([x0 + (x1 - x0) * t / length, y0 + (y1 - y0) * t / length])
    z = scene.z(at)
    return (at, z) if np.isfinite(z).all() else None


def _bridges(scene: Scene) -> list:
    """``(structure, plan, its height)`` of every bridge the author drew as a model:
    two ends of one structure that face away from each other, each the other's
    nearest across the deck."""
    at = []
    for r in scene.ends:
        q = np.array([scene.frame.enter(*p) for p in r["ring_ll"]])
        line, out = q[:len(q) // 2], q[-1] - q[0]
        at.append((r, line, out / np.hypot(*out)))

    def over(a, b) -> float:
        d = b[1].mean(0) - a[1].mean(0)
        if a[0]["structure"] != b[0]["structure"] or a[2] @ b[2] > -0.9 or d @ a[2] >= 0.0:
            return math.inf
        return float(np.hypot(*d) + 9.0 * abs(d[0] * a[2][1] - d[1] * a[2][0]))
    other = [min(range(len(at)), key=lambda k, a=a: over(a, at[k])) for a in at]
    return [(at[i][0]["structure"], shapely.MultiPoint(np.vstack([at[i][1], at[j][1]])).convex_hull,
             min(at[i][0]["z"], at[j][0]["z"])) for i, j in enumerate(other)
            if i < j and other[j] == i and math.isfinite(over(at[i], at[j]))]


def deck_floors(scene: Scene) -> dict:
    """The author's flat shapes under his own bridges, as drawn."""
    if scene.ground is None:
        return _unmeasured("the pack ships no authored ground")
    flat = [s for s in scene.ground.of("pad", "floor") if s.z and np.ptp(s.z) <= FLAT_M]
    cells: dict = {}
    for k, plan, z in _bridges(scene):
        shift = float(scene.shifts[str(k)])
        for s in flat:
            part = s.polygon.intersection(plan.buffer(FACE_M))
            if part.area < AREA_M2 or s.z[0] + shift > z - HEADROOM_M:
                continue
            lo, hi = np.floor(np.array(part.bounds).reshape(2, 2) / FLAT_CELL_M).astype(int)
            ij = np.stack(np.meshgrid(*map(np.arange, lo, hi + 1)), -1).reshape(-1, 2)
            xy = (ij + 0.5) * FLAT_CELL_M
            on = shapely.contains_xy(part, xy)
            cells.update((tuple(c), (float(d), s.n)) for c, d in zip(
                ij[on].tolist(), scene.z(xy[on]) - s.at(xy[on]) - shift, strict=True)
                if np.isfinite(d))
    bad = [c for c, v in cells.items() if abs(v[0]) > FLAT_OFF_M]
    paved = _role_at(scene, (np.array(bad) + 0.5) * FLAT_CELL_M, "airside", paved=True)
    lists: list = []
    for of in (~paved, paved):
        lists.append([])
        if not of.any():
            continue
        mine = np.array(bad)[of]
        mask = np.zeros(np.ptp(mine, axis=0) + 1, bool)
        mask[tuple((mine - mine.min(0)).T)] = True
        for place in _places(mask):
            at = (place + mine.min(0)).tolist()
            w = max(map(tuple, at), key=lambda c: abs(cells[c][0]))
            la, lo = scene.ll((np.array(w) + 0.5) * FLAT_CELL_M)
            lists[-1].append({"lat": la, "lon": lo, "off_m": round(cells[w][0], 2),
                              "area_m2": round(len(at) * FLAT_CELL_M ** 2), "shape": cells[w][1]})
    return _result(lists[0], len(cells), lambda s: s["area_m2"], bar_m=FLAT_OFF_M,
                   read_m2=round(len(cells) * FLAT_CELL_M ** 2),
                   off_m2=sum(s["area_m2"] for s in lists[0]), airside_sites=lists[1])


def _raster(tris: np.ndarray, box: tuple, step: float) -> "np.ndarray":
    """The highest of the triangles at every cell centre of ``box``'s grid
    (nan where none is)."""
    from auto_patch_v2.geom.shape_class import rasterise
    x0, y0, x1, y1 = box
    c = tris[:, :, :2]
    tris = tris[(c.min(1) >= [x0, y0]).all(1) & (c.max(1) <= [x1, y1]).all(1)]
    # two points without an area hold the grid to the box
    pins = np.array([[[x0, y0, 0.0]] * 3, [[x1, y1, 0.0]] * 3])
    return rasterise(np.concatenate([pins, tris]), max_cells=10 ** 9, min_step=step).top


def _centres(box, step, ij) -> np.ndarray:
    return np.column_stack([box[0] + (ij[:, 1] + 0.5) * step, box[1] + (ij[:, 0] + 0.5) * step])


def _roads(scene: Scene) -> "tuple | None":
    """``(heights, box, step, which)``: the pack's road surfaces our ground
    stays under, on a grid (module doc, ``roads_clear``)."""
    if hasattr(scene, "_road_grid"):
        return scene._road_grid
    if scene.ground is None or not scene.ground.shapes:
        return None
    near = shapely.buffer(scene.ground.plan, 2 * NEAR_AUTHOR_M).bounds
    level, seen = [], []
    for r in scene.rows:
        tris, wide, _tall, _low = scene.model(r.object)
        if wide < BIG_M:
            continue
        t = scene.placed(r, tris)
        c = t[:, 0, :2]
        t = _up(t[(c >= near[:2]).all(1) & (c <= near[2:]).all(1)], 0.1)
        seen.append(t)
        level.append(_up(t, LEVEL))
    level, seen = np.concatenate(level or [np.zeros((0, 3, 3))]), np.concatenate(
        seen or [np.zeros((0, 3, 3))])
    if not len(level):
        return None
    c = level.reshape(-1, 3)
    box = (*(c[:, :2].min(0) - 2.0), *(c[:, :2].max(0) + 2.0))
    step = max(1.0, math.sqrt((box[2] - box[0]) * (box[3] - box[1]) / 4e7))
    z = _raster(level, box, step)
    z[_raster(seen, box, step) > z + BAR_M] = np.nan       # only what is seen from above
    ij = np.argwhere(np.isfinite(z))
    own = scene.ground.plan
    shapely.prepare(own)
    inside = shapely.contains_xy(own, _centres(box, step, ij))
    z[tuple(ij[inside].T)] = np.nan
    scene._road_grid = (z, box, step, "faces of the objects")
    return scene._road_grid


def _places(mask: np.ndarray) -> list:
    """The connected cells of a grid: ``[(n, 2) index arrays]``."""
    from scipy import ndimage
    lab, n = ndimage.label(mask, np.ones((3, 3), int))
    ij = np.argwhere(lab)
    o = np.argsort(lab[tuple(ij.T)], kind="stable")
    ij = ij[o]
    if not n:
        return []
    return np.split(ij, np.cumsum(np.bincount(lab[tuple(ij.T)], minlength=n + 1)[1:-1]))


def _role_at(scene: Scene, xy: np.ndarray, side: str, paved: bool = False) -> np.ndarray:
    """Whether each point lies on a patch face of ``side`` (``paved``: a pavement)."""
    law = _law(scene)
    polys = [p for r, p in scene.roles if law[r][0] == side and (law[r][2] or not paved)]
    out = np.zeros(len(xy), bool)
    if polys and len(xy):
        out[shapely.STRtree(polys).query(shapely.points(xy), predicate="intersects")[0]] = True
    return out


def roads_clear(scene: Scene) -> dict:
    """Where the drawn mesh stands over a road surface of the pack."""
    got = _roads(scene)
    if got is None:
        return _unmeasured("the pack ships no authored ground or draws no road")
    z, box, step, which = got
    ij = np.argwhere(np.isfinite(z))
    xy = _centres(box, step, ij)
    over = np.full(z.shape, np.nan)
    over[tuple(ij.T)] = scene.z(xy) - z[tuple(ij.T)]
    sites, airside = [], []
    for cells in _places(over > BAR_M):
        area = len(cells) * step * step
        if area < AREA_M2:
            continue
        d = over[tuple(cells.T)]
        k = int(d.argmax())
        at = _centres(box, step, cells)
        held = _role_at(scene, at, "airside")
        la, lo = scene.ll(at[k])
        (airside if held.mean() > 0.5 else sites).append(
            {"lat": la, "lon": lo, "over_m": round(float(d[k]), 2), "area_m2": round(area),
             "median_m": round(float(np.median(d)), 2),
             "road_m": round(float(z[tuple(cells[k])]), 2)})
    key = lambda s: s["area_m2"] * s["median_m"]  # noqa: E731
    return _result(sites, round(len(ij) * step * step), key, bar_m=BAR_M, read=which,
                   area_m2=sum(s["area_m2"] for s in sites), airside=len(airside),
                   airside_sites=sorted(airside, key=key, reverse=True))


# -- the ground against the survey ------------------------------------------------

def _law(scene: Scene) -> dict:
    """``{role: (side, the steepest it may lie, whether a pavement)}``."""
    if hasattr(scene, "_law_of"):
        return scene._law_of
    from auto_patch_v2.law import Law
    from auto_patch_v2.law.tables import (
        pavement_roles,
        role_cap,
        role_side,
        zone2_half_width_m,
        zone_bounds,
    )
    law = Law.for_airport(scene.icao)
    paved, bank = set(pavement_roles(law)), float(law.tables.emit.design.bank_slope)
    strip = max(-zone_bounds(law, r, d, 4, "E")[0] / d for r in ("runway", "primary_parallel")
                if (d := min(25.0, zone2_half_width_m(law, r, 4, "E") or 0.0)))
    out = {}
    for role in law.tables.precedence.roles:
        cap = role_cap(law, role, 4, "E")
        out[role] = (role_side(law, role), strip if role == "graded_strip" else
                     bank if cap is None else float(cap.longitudinal), role in paved)
    out[""] = ("", bank, False)
    scene._law_of = out
    scene._edge_drop = float(law.tables.emit.design.edge_min_drop_m)
    return out


def reasons(z: np.ndarray, ground: np.ndarray, slope: np.ndarray, anchors: dict, fixed: np.ndarray,
            step: float, edge: "np.ndarray | None" = None,
            walled: "_t.Callable | None" = None) -> dict:
    """What each kind of ``anchors`` ``{kind: (mask, heights, down only)}``
    FORCES on a grid: ``{kind: (left, source)}``, ``left`` what stays
    unexplained of ``z`` off the survey ``ground`` and ``source`` the cell of
    the anchor that forces it (-1: none does).

    From an anchor the ground may fall or climb no faster than ``slope`` (per
    cell) along any way over the grid, so no cell can stand lower than the
    highest anchor less that, nor higher than the lowest plus it: where the
    survey lies outside, the height nearest to it that is allowed is forced.
    A way ends at a step the drawn ground itself makes (a wall, a cliff), so
    nothing is forced across one; the first step off a ``fixed`` cell may be
    one where it leads toward the survey (a bank steeper than the law's).
    ``fixed`` cells are no way for anything else; ``edge`` is how far a cell
    lies from the fixed ones, and ``walled(p, q)`` tells which steps from fixed
    cells ``p`` cross a wall."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    use = np.isfinite(z)
    number = np.full(z.shape, -1)
    number[use] = np.arange(use.sum())
    n, frm, to, cost = int(use.sum()), [], [], []
    rows, cols = z.shape
    zz, gg, own, cells = z[use], ground[use], fixed[use], np.argwhere(use)
    for di, dj in ((1, 0), (0, 1), (1, 1), (1, -1), (1, 2), (2, 1), (1, -2), (2, -1)):
        a = np.s_[:rows - di, max(0, -dj):cols - max(0, dj)]
        b = np.s_[di:, max(0, dj):cols - max(0, -dj)]
        m = use[a] & use[b]
        length, mean = math.hypot(di, dj) * step, (slope[a][m] + slope[b][m]) / 2
        for p, q, s in ((number[a][m], number[b][m], slope[b][m]),
                        (number[b][m], number[a][m], slope[a][m])):
            c = np.where(own[p], s * (length if edge is None else np.minimum(edge[use][q], length)),
                         length * mean)
            rise = np.abs(zz[p] - zz[q])
            home = own[p] & (np.minimum(zz[p], gg[q]) <= zz[q]) & (
                zz[q] <= np.maximum(zz[p], gg[q]))
            ok = ~own[q] & (home | (rise <= c + STEP_LEFT_M))
            if walled is not None:
                k = np.flatnonzero(ok & own[p])
                ok[k[walled(cells[p[k]], cells[q[k]])]] = False
            frm.append(p[ok])
            to.append(q[ok])
            cost.append(np.where(home, c, np.maximum(c, rise))[ok])
    frm, to, cost = map(np.concatenate, (frm, to, cost))
    out, flat = {}, np.flatnonzero(use)
    for kind, (mask, heights, down_only) in anchors.items():
        src, h = np.flatnonzero(mask[use]), heights[use][mask[use]]
        left, source = np.abs(zz - gg), np.full(n, -1)
        for sign in (-1.0,) if down_only else (1.0, -1.0):      # over the survey, under it
            if not len(src):
                break
            top = (sign * h).max() + 1.0
            g = coo_matrix((np.r_[cost, top - sign * h], (np.r_[frm, np.full(len(src), n)],
                                                         np.r_[to, src])), shape=(n + 1, n + 1))
            dist, back = dijkstra(g.tocsr(), indices=n, return_predecessors=True)
            forced = sign * (top - dist[:n])
            held = (sign * (zz - gg) > 0) & (sign * (forced - gg) > 0)
            left[held] = np.maximum(sign * (zz - forced), 0.0)[held]
            # the anchor a forced cell hangs on: the first cell of its way
            root = np.where((back[:n] == n) | (back[:n] < 0), np.arange(n), back[:n])
            while not np.array_equal(root, root[root]):
                root = root[root]
            source[held] = root[held]
        rest, by = np.full(z.shape, np.inf), np.full(z.shape, -1)
        rest[use], by[use] = left, np.where(source >= 0, flat[source], -1)
        out[kind] = (rest, by)
    return out


def _shift(scene: Scene, shape) -> float:
    """How far the drawn ground of the author stands off his heights: the
    median over his level pads (every structure of the file moves as one)."""
    if not hasattr(scene, "_shifts"):
        by = collections.defaultdict(list)
        for s in scene.ground.of("pad", "floor"):
            if s.z:
                p = s.polygon.representative_point().coords[0]
                by[s.structure].append(float(scene.z([p])[0] - s.at([p])[0]))
        scene._shifts = {k: float(np.nanmedian(v)) for k, v in by.items() if np.isfinite(v).any()}
    return scene._shifts.get(shape.structure, 0.0)


def survey(scene: Scene) -> dict:
    """The ground that is ours near the author's shapes, against the survey."""
    if scene.ground is None or scene.survey is None:
        return _unmeasured("the pack ships no authored ground" if scene.ground is None
                           else "no survey raster is cached")
    from scipy import ndimage
    law = _law(scene)
    author = shapely.union_all([s.polygon for s in scene.ground.of("pad", "floor", "deck")])
    near = author.buffer(NEAR_AUTHOR_M)
    paved = [p for r, p in scene.roles if law[r][0] == "airside" and law[r][2]]
    b = shapely.total_bounds(np.array([near, *paved], dtype=object))
    box = (b[0] - CELL_M, b[1] - CELL_M, b[2] + CELL_M, b[3] + CELL_M)
    shape = tuple(int(math.ceil((box[k + 2] - box[k]) / CELL_M)) for k in (1, 0))
    z = scene.z(_centres(box, CELL_M, np.argwhere(np.ones(shape, bool)))).reshape(shape)
    ij = np.argwhere(np.isfinite(z))
    xy = _centres(box, CELL_M, ij)
    cell = tuple(ij.T)

    def grid(values, fill):
        g = np.full(z.shape, fill, dtype=np.asarray(values).dtype)
        g[cell] = values
        return g
    pts, slope, side = shapely.points(xy), np.full(len(xy), law[""][1]), np.zeros(len(xy), int)
    # later wins: a strip, then the groundside, then the airside pavement
    rank = lambda r: (law[r][2], law[r][0] == "airside")  # noqa: E731
    for role in sorted({r for r, _p in scene.roles}, key=rank):
        polys = [p for r, p in scene.roles if r == role]
        k = np.unique(shapely.STRtree(polys).query(pts, predicate="intersects")[0])
        slope[k] = law[role][1]
        side[k] = 2 if law[role][0] == "airside" and law[role][2] else (
            1 if role == "graded_strip" else 0)
    his = shapely.contains_xy(author, xy) if not shapely.prepare(author) else None
    beside = shapely.dwithin(author, pts, 1.0)
    shapely.prepare(near)
    ground = grid(scene.survey(*scene.frame.leave(xy[:, 0], xy[:, 1])), np.nan)
    z = np.where(np.isfinite(ground), z, np.nan)
    use = np.isfinite(z)
    side, his, slope = grid(side, 0), grid(his, False) & use, grid(slope, 1.0)
    off = z - ground
    # his ground as drawn, and the ground his walls hold at their tops
    held = his.copy()
    walls = [w for w in scene.ground.of("wall") if w.z]
    for w in walls:
        at = shapely.get_coordinates(shapely.segmentize(w.line.offset_curve(
            -CELL_M / 2 if w.low == "left" else CELL_M / 2), CELL_M))
        if len(at):
            c = ((at - box[:2]) // CELL_M).astype(int)[:, ::-1]
            c = c[((c >= 0) & (c < z.shape)).all(1)]
            c = c[(use & ~his)[tuple(c.T)] & (np.abs(z[tuple(c.T)] - w.at(_centres(
                box, CELL_M, c)) - _shift(scene, w)) <= EXPLAIN_M)]
            held[tuple(c.T)] = True
    lines = shapely.union_all([w.line for w in walls])
    shapely.prepare(lines)
    anchors = {
        "airside grade law": ((side == 2) & (np.abs(off) <= EXPLAIN_M) & ~his & use, z, False),
        "author's ground": (held, z, False)}
    roads = _roads(scene)
    if roads is not None:
        rz, rbox, rstep, _which = roads
        lim = np.full(z.shape, np.inf)
        r = np.argwhere(np.isfinite(rz))
        c = ((_centres(rbox, rstep, r) - box[:2]) // CELL_M).astype(int)
        ok = ((c >= 0) & (c < [z.shape[1], z.shape[0]])).all(1)
        np.minimum.at(lim, (c[ok, 1], c[ok, 0]), rz[tuple(r[ok].T)])
        anchors["road limit"] = (use & np.isfinite(lim) & (lim < ground) & (z <= lim + EXPLAIN_M),
                                 np.where(np.isfinite(lim), lim, 0.0), True)
    why = reasons(z, ground, slope, anchors, his, CELL_M,
                  grid(shapely.distance(author, pts), 0.0), lambda p, q: shapely.intersects(
                      lines, shapely.linestrings(np.stack([_centres(box, CELL_M, p),
                                                           _centres(box, CELL_M, q)], 1))))
    # a strip ends where the survey falls away from it faster than a bank, cut
    # back to where it stands no more than the edge's own drop over the survey
    away = np.maximum(ndimage.distance_transform_edt(side != 2) - 0.5, 0.0) * CELL_M
    for cells in _places((side == 1) & (off > scene._edge_drop)):
        c = tuple(cells.T)
        if (off[c] > law[""][1] * away[c]).any():
            why["airside grade law"][0][c] = np.inf
    mine = use & grid(shapely.contains_xy(near, xy) & ~beside, False) & (np.abs(off) > OFF_M)
    said = np.full(z.shape, "", dtype=object)
    said[mine] = "none"
    for kind in reversed(list(anchors)):
        said[mine & (why[kind][0] <= EXPLAIN_M)] = kind
    scene.survey_grid = (off, said, box)
    sites, by = [], collections.Counter()
    listed: dict = collections.defaultdict(list)
    for kind in (*anchors, "none"):
        for up in (True, False):
            for cells in _places((said == kind) & ((off > 0) == up)):
                d = off[tuple(cells.T)]
                k = int(np.abs(d).argmax())
                at = tuple(cells[k])
                la, lo = scene.ll(_centres(box, CELL_M, cells[k:k + 1])[0])
                rec = {"lat": la, "lon": lo, "off_m": round(float(d[k]), 2),
                       "area_m2": round(len(cells) * CELL_M ** 2), "reason": kind,
                       "ground_m": round(float(z[at]), 2)}
                if kind != "none":
                    src = np.unravel_index(why[kind][1][at], z.shape)
                    rec["held_by"] = [*scene.ll(_centres(box, CELL_M, np.array([src]))[0]),
                                      round(float(anchors[kind][1][src]), 2)]
                by[kind] += 1
                (sites if kind == "none" else listed[kind]).append(rec)
    return _result(sites, int((use & grid(shapely.contains_xy(near, xy) & ~beside, False)).sum()),
                   lambda s: abs(s["off_m"]), bar_m=OFF_M, places=dict(by),
                   area_none_m2=sum(s["area_m2"] for s in sites),
                   explained={k: sorted(v, key=lambda s: -abs(s["off_m"]))
                              for k, v in listed.items()})


def groups(scene: Scene) -> dict:
    """``group_integrity``'s card of the same products (contract C1, C2)."""
    import group_integrity as GI
    pr = GI.load(scene.icao, scene.patch_dirs)
    pr.pack_root = scene.pack_root
    c = GI.card(pr)
    return {"verdict": c["verdict"], "measured": len(GI.LINES), "failed": len(c["fail"]),
            "lines": c["fail"], "sites": c["lines"]["G10"].get("worst", [])[:10]}


#: the checks the command runs, in order
CHECKS = {"floors": floors, "as_delivered": as_delivered, "on_ground": on_ground,
          "under_deck": under_deck, "deck_floors": deck_floors,
          "roads_clear": roads_clear, "survey": survey, "groups": groups}


# -- the drawn mesh and the product files --------------------------------------

def load(icao: str, *, pack: str = "", patches: str = "", custom_scenery: str = "",
         tile_dirs=(), cache: "str | None" = None, work: str = "") -> Scene:
    """The scene of an airport from its products (module doc)."""
    import xml.etree.ElementTree as ET

    import drawn_site as DS
    from auto_patch_v2.airport import authored_ground as AG
    from drawn_gate import _custom_scenery
    from drawn_lidar import Lidar, inset_path
    custom_scenery = _custom_scenery(custom_scenery or None)
    dirs = [d for d in sorted(glob.glob(os.path.join(patches, "*", "*")))
            if os.path.isfile(os.path.join(d, f"{icao}_auto.patch.osm"))]
    if not dirs:
        raise SystemExit(f"NOT MEASURED: no {icao}_auto.patch.osm under {patches}")
    if not pack:
        with open(os.path.join(dirs[0], f"o4_v2_rebake_{icao}.json"), encoding="utf-8") as fh:
            pack = json.load(fh)["pack_root"]
    tiles = {os.path.basename(p)[:-4] for p in glob.glob(
        os.path.join(pack, "Earth nav data", "*", "*.dsf"))}
    tool = DS.dsftool()
    got = [(p, t) for _i, p, _r, t in DS.pack_rows(pack, tiles, work, tool)]
    if not got:
        raise SystemExit(f"NOT MEASURED: no object row in {pack}")
    la, lo = np.array([(p.lat, p.lon) for p, _t in got]).T
    frame = DS.Frame(float(np.median(la)), float(np.median(lo)))
    m = 0.004
    box = (lo.min() - m, la.min() - m, lo.max() + m, la.max() + m)
    parts = [DS.tile_triangles(path, box, tool, cache) for t in sorted(tiles)
             if (path := DS.tile_dsf(custom_scenery, t, tile_dirs))]
    c = np.concatenate(parts) if parts else np.zeros((0, 3, 3))
    if not len(c):
        raise SystemExit(f"NOT MEASURED: no drawn tile of {sorted(tiles)} in {custom_scenery}")
    e, n = frame.enter(c[:, :, 1], c[:, :, 0])
    corners = np.stack([e, n, c[:, :, 2]], axis=-1)
    roles = []
    for d in dirs:
        root = ET.parse(os.path.join(d, f"{icao}_auto.patch.osm")).getroot()
        nodes = {k.get("id"): (float(k.get("lat")), float(k.get("lon"))) for k in root.iter("node")}
        for w in root.iter("way"):
            tags = {t.get("k"): t.get("v") for t in w.iter("tag")}
            refs = [k.get("ref") for k in w.iter("nd")]
            if "role" in tags and len(refs) > 3 and refs[0] == refs[-1]:
                ring = np.array([nodes[r] for r in refs])
                roles.append((tags["role"], shapely.make_valid(shapely.Polygon(
                    np.column_stack(frame.enter(ring[:, 0], ring[:, 1]))))))
    to_xy = lambda lon, lat: tuple(float(v) for v in frame.enter(lat, lon))  # noqa: E731
    ground = AG.read(pack, to_xy)
    listed = os.path.join(pack, "msfs2xp_placements.csv")
    said = []
    if os.path.isfile(listed):
        with open(listed, encoding="utf-8", newline="") as fh:
            said = list(csv.DictReader(fh))
    insets = [Lidar(p) for t in sorted(tiles) if (p := inset_path(icao, int(t[:3]), int(t[3:])))]

    def survey_z(lats, lons):
        z = np.full(np.shape(lats), np.nan)
        for s in insets:
            z = np.where(np.isnan(z), s.z(lats, lons), z)
        return z
    rec = _recorded(dirs, icao)
    scene = Scene(icao, [], frame, corners, pack_root=pack, ground=ground,
                  delivered=_delivered(pack, tiles, work, tool), placements=said, roles=roles,
                  survey=survey_z if insets else None, held=_held(rec),
                  ends=[r for r in rec.get("landings", ()) if r["kind"] == "end"],
                  shifts=rec.get("shifts"))
    at = scene.z(np.column_stack(frame.enter(la, lo)))
    scene.rows = [Row(t, p.def_path, p.kind, p.lat, p.lon, p.heading_deg, DS.row_base(p, float(z)),
                      float(p.elevation or 0.0))
                  for (p, t), z in zip(got, at, strict=True)
                  if p.kind == "OBJECT_MSL" or np.isfinite(z)]
    scene.patch_dirs = dirs
    return scene


def _recorded(dirs, icao: str) -> dict:
    """What the build recorded of the author's ground: the first patch sidecar's
    ``authored_ground`` that has one."""
    for d in dirs:
        path = os.path.join(d, f"{icao}_auto.patch.osm.axes.json")
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                if a := json.load(fh).get("authored_ground"):
                    return a
    return {}


def _held(a: _t.Mapping) -> dict:
    """The models the build moved in a group (:func:`_recorded`)."""
    out = collections.defaultdict(list)
    for m in a.get("models", ()):
        m = dict(zip(a["model_fields"], m, strict=True))
        out[round(m["lat"], 6), round(m["lon"], 6)].append((m["structure"], m["z"], m["agl"]))
    return out


def _delivered(pack: str, tiles, work: str, tool: str) -> list:
    """The pack's own rows, off the DSFs our build moved aside."""
    from auto_patch_v2.airport.backup_state import pristine_dsf_path
    from auto_patch_v2.airport.dsf import read_dump
    from auto_patch_v2.airport.dsf_write import dump
    out = []
    for tile in sorted(tiles):
        for dsf in glob.glob(os.path.join(pack, "Earth nav data", "*", f"{tile}.dsf")):
            text = os.path.join(work, f"delivered{tile}.txt")
            dump(pristine_dsf_path(dsf), text, tool)
            out += [(tile, p.def_path, p.kind, p.lat, p.lon, p.heading_deg,
                     float(p.elevation or 0.0))
                    for p in read_dump(text, accept_polygon=lambda _p: False).placements]
    return out


def report(name: str, r: dict) -> list:
    """A check's card in lines."""
    more = {k: v for k, v in r.items() if k not in ("verdict", "measured", "failed", "sites",
                                                    "floating", "airside_sites",
                                                    "explained", "no_passage")}
    out = [f"{name}: {r['verdict']}  {r['failed']} of {r['measured']}  {json.dumps(more)}"]
    out += [f"    {json.dumps(s)}" for s in r["sites"][:10]]
    for title, rows in (("floating feet (listed)", r.get("floating")),
                        ("airside places (listed)", r.get("airside_sites")),
                        *((f"{k} (listed)", v) for k, v in (r.get("explained") or {}).items())):
        if rows:
            out += [f"  {title}:", *(f"    {json.dumps(s)}" for s in rows[:3])]
    return out


def site_lines(scene: Scene, cards: dict, text: str) -> list:
    """What each check lists within the radius of a named place."""
    name, at = text.split("=", 1)
    la, lo, r = (*map(float, at.split(",")), 60.0)[:3]
    here, out = scene.frame.enter(la, lo), [f"site {name} {la},{lo} within {r:.0f} m:"]
    for check, c in cards.items():
        lists = [("FAIL", c["sites"]), ("listed", c.get("floating")),
                 ("airside", c.get("airside_sites")), ("no passage", c.get("no_passage")),
                 *(c.get("explained") or {}).items()]
        for tag, rows in lists:
            near = [s for s in rows or ()
                    if math.dist(here, scene.frame.enter(s["lat"], s["lon"])) <= r]
            out += [f"    {check} {tag}: {len(near)}, worst {json.dumps(near[0])}"] if near else []
    if hasattr(scene, "survey_grid"):
        off, said, box = scene.survey_grid
        j, i = (int(v) for v in (np.array(here) - box[:2]) // CELL_M)
        if 0 <= i < off.shape[0] and 0 <= j < off.shape[1] and np.isfinite(off[i, j]):
            out.append(f"    the ground here: {off[i, j]:+.2f} m off the survey"
                       + (f", {said[i, j]}" if said[i, j] else ""))
    return out if len(out) > 1 else [*out, "    nothing"]


def main(argv=None) -> int:
    import O4_Console_Encoding as _o4console
    _o4console.configure_console_streams()
    ap = argparse.ArgumentParser(description="the author's heights on an airport's products")
    ap.add_argument("icao")
    ap.add_argument("--pack", default="", help="the pack folder (default: the build's own)")
    ap.add_argument("--patches", default=os.path.join(_HERE, "..", "..", "Patches"),
                    help="the Patches folder of the build")
    ap.add_argument("--custom-scenery", default="", help="where the drawn tiles are installed")
    ap.add_argument("--tile-dir", action="append", default=[],
                    help="a built tile folder read before the installed ones; repeat")
    ap.add_argument("--only", default=",".join(CHECKS), help="checks, comma-separated")
    ap.add_argument("--cache", default=os.path.join(_HERE, "..", "..", "tmp", "drawn_authored"),
                    help="keeps the tiles' drawn triangles between runs")
    ap.add_argument("--site", action="append", default=[], metavar="NAME=LAT,LON[,R]",
                    help="also print what each check lists within R (60 m) of here; repeat")
    ap.add_argument("--json", help="write the cards here, every site in them")
    a = ap.parse_args(argv)
    t0, cards = time.time(), {}
    with tempfile.TemporaryDirectory() as work:
        scene = load(a.icao.upper(), pack=a.pack, patches=a.patches, tile_dirs=a.tile_dir,
                     custom_scenery=a.custom_scenery, cache=a.cache, work=work)
    print(f"{scene.icao}: {len(scene.rows)} rows of {scene.pack_root}, "
          f"{len(scene.corners)} drawn triangles, {time.time() - t0:.0f} s", flush=True)
    for name in a.only.split(","):
        t1 = time.time()
        cards[name] = CHECKS[name](scene)
        print("\n".join(report(name, cards[name])) + f"\n  ({time.time() - t1:.0f} s)", flush=True)
    for text in a.site:
        print("\n".join(site_lines(scene, cards, text)))
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(cards, fh, indent=1)
    bad = [n for n, c in cards.items() if c["verdict"] not in ("PASS", NOTHING)]
    print(f"{scene.icao}: {'FAIL (' + ', '.join(bad) + ')' if bad else 'PASS'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

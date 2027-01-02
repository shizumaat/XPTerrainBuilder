#!/usr/bin/env python3
"""WHAT A COMMIT CHANGES AT EVERY TEST AIRPORT, without one full solve (owner
2027-01-01: a fix made for one airport may not quietly change another).  Run
before every merge, from ``Ortho4XP/``::

    venv/bin/python tools/harness/quick_compare.py --base SHA|TREE \\
        --candidate SHA|TREE [ICAO ...] [--fast] [--keep DIR] [--jobs 4] [--top 6]

A side is a worktree that EXISTS at that commit (a sha is looked up among them;
none is made).  Each airport is LOADED AFRESH on each side by that tree's own
``v2_solve_replay.capture`` -- mapped ways, pavement, survey, the author's ground,
pads, walls, bridges, classify, planar, road heights, shapes: everything up to the
first constraint -- so no step is taken from a stored capture.  What comes out is
kept as LAYERS of pieces with their places and heights under ``--keep/<commit>/``;
a commit's airport is computed once (a tree with edits is keyed by them too) and
again only when what it read (pack, maps, survey) has changed since.

``--fast`` runs on the candidate ONLY the derivation of the author's ground (``airport/
authored_links.derived``: the models' heights, complexes, levels, pads, walls, bridge ends)
on what the base's own load handed it, the maps' uncut ways too; the base keeps those
inputs with its side.  What it does not run (:data:`NOT_RUN`) it says.  The full load is
the truth.  Without ``--candidate`` the base alone is computed and kept.

The two sides are compared BY PLACE: in every layer the ground that is on one side
only, more than ``EDGE_M`` from the other side's, and the heights that differ by more
than ``FLOOR_M`` where both have it.  One line an airport -- SAME, CHANGED, FAILED (a
crash on either side) or NOT COVERED (over ``--limit`` minutes) -- then the largest
changes with their place, before and after.  A change is a REPORT, never a pass or a
fail of the engine; the exit code is 1 when anything changed, failed or was not
covered.  Beside it, for both sides, the rows of ``docs/SEATING-CONTRACT.md`` that
can be read before the solve: C6 (levels of a complex), C10 (the owner's walls) and
where a place of ``docs/SEATING-REGRESSIONS.md`` (C7) has a change.

NOT SEEN: everything the solve makes -- solved heights and grades (C5), feet on
their ground (C3), deck ends against their road (C4), smooth touch points (C8), steps
along a road (C9), a group moved apart (C1, C2) -- and the tile mesh.  The full solve
of the touched airport stays (``--judge``, ``ground_loss.py``).
"""
from __future__ import annotations

import os as _o4os
import sys as _o4sys

_HERE = _o4os.path.dirname(_o4os.path.abspath(__file__))
_ROOT = _o4os.path.dirname(_o4os.path.dirname(_HERE))
# (a worker runs the code of the tree it is given, never this tool's own)
_TREE = _o4sys.argv[_o4sys.argv.index("--worker") + 2] if "--worker" in _o4sys.argv else _ROOT
_o4sys.path[:0] = [_o4os.path.join(_TREE, *p) for p in (("src",), ("tools",), ("tools", "harness"))]
import O4_Console_Encoding as _o4console  # noqa: E402  (UTF-8 before anything prints)

_o4console.configure_console_streams()

import argparse  # noqa: E402
import collections  # noqa: E402
import dataclasses as dc  # noqa: E402
import glob  # noqa: E402
import hashlib  # noqa: E402
import importlib  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import pickle  # noqa: E402
import re  # noqa: E402
import signal  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
import shapely  # noqa: E402

#: the kept form; a new one computes every commit again
FORM = 2
#: a height that moved by no more is the same
FLOOR_M = 0.05
#: an edge that moved by no more is the same
EDGE_M = 0.5
#: the lattice every piece is read on (m), and the fewest of its points that are a change
CELL_M, LEAST = 2.0, 5
#: a line (a bridge's end, a mapped way) is read as a strip this wide either side
STRIP_M = 1.5
#: a wall of the owner's is there where one is found this near
WALL_M = 2.0
#: a level's area that changed by less is the same (m2), and how many of a list are printed
LEVEL_M2, LISTED = 5.0, 12
#: what the machine's watch writes where it ends a job, and how often one is started
WATCH, TRIES = "Machine watch: this job is being ended", 4
#: how the fast sides' files end
FAST = ".fast.pkl"
#: the folder of a commit's second run, for the comparison with itself
AGAIN = ".again"
#: what the fast comparison takes from the base's load, or has not at all
NOT_RUN = ("the pack's file and models as read, the maps, the pavement and the survey are the "
           "BASE's; classify, the planar map (bridge cuts, ground roles, walls on the map), road "
           "heights, shapes, C10 and the shift of each complex are NOT run")
#: a change this near a must-hold place, or another change, is at it
AT_M, SAME_PLACE_M = 25.0, 8.0


# -- one side, in the tree's own code ------------------------------------------

class Layer:
    """The pieces of one kind of one side: their plans, and per piece the lattice
    points in it with the heights there (``z`` None: a plan alone)."""

    def __init__(self) -> None:
        self.geom, self.cells, self.z, self.mean = [], [], [], []

    def add(self, geom, z=None) -> None:
        """``z``: a height, or ``xy -> heights``."""
        if geom is None or geom.is_empty:
            return
        if not geom.is_valid:
            geom = geom.buffer(0.0)
        xy = None
        if z is None:
            mean = np.nan
        else:
            xy = lattice(geom)
            at = z if callable(z) else lambda q, level=float(z): np.full(len(q), level)
            z = np.asarray(at(xy), np.float32) if len(xy) else np.zeros(0, np.float32)
            mean = float(z.mean()) if len(z) else float(
                at(shapely.get_coordinates(geom.representative_point()))[0])
        self.geom.append(geom)
        self.cells.append(xy)
        self.z.append(z)
        self.mean.append(mean)


def lattice(geom) -> np.ndarray:
    """The lattice points in a plan, ``(n, 2)`` metres (off the whole metres, where
    the engine's own grids have their edges)."""
    x0, y0, x1, y1 = geom.bounds
    off = np.array([0.37, 0.61])
    lo = np.ceil((np.array([x0, y0]) - off) / CELL_M).astype(int)
    hi = np.floor((np.array([x1, y1]) - off) / CELL_M).astype(int)
    if (hi < lo).any():
        return np.zeros((0, 2))
    shapely.prepare(geom)
    out = []
    for i in range(lo[0], hi[0] + 1, 512):          # (a strip at a time: an airport wide)
        g = np.stack(np.meshgrid(np.arange(i, min(i + 512, hi[0] + 1)),
                                 np.arange(lo[1], hi[1] + 1), indexing="ij"), -1).reshape(-1, 2)
        q = g * CELL_M + off
        out.append(q[shapely.intersects_xy(geom, q[:, 0], q[:, 1])])
    return np.concatenate(out)


def _plan(points):
    """The plan of a ring, a region with holes, or a line; a geometry is itself."""
    if points is None or hasattr(points, "geom_type"):
        return points
    if not len(points):
        return None
    if not np.isscalar(points[0][0]):
        return shapely.union_all([p for p in map(_plan, points) if p is not None])
    p = np.array([q[:2] for q in points], float)
    if len(p) < 3:
        return shapely.LineString(p).buffer(STRIP_M) if len(p) == 2 else None
    return shapely.Polygon(p)


#: what of a structure of the map is its plan, and its level
PLANS = ("footprint", "outline", "ring", "region", "axis")
LEVELS = ("floor_z", "mouth_z", "deck_z")
#: the map's own structures: field -> what it is called
MAP_LAYERS = {"object_floors": "floor", "structures": "tunnel", "basins": "basin",
              "walled_cuts": "cut with walls", "overpasses": "overpass",
              "free_bridges": "free bridge", "decks": "bridge deck", "channels": "channel",
              "bridge_stacks": "bridge stack", "water_decks": "deck over water",
              "wing_cuts": "cut at a wing wall", "survey_cuts": "cut in the survey"}
#: the marks of the author's ground: field -> what a piece with it is
MARKS = {"added": "pad of ours", "levels": "level piece", "roads": "road piece",
         "landings": "ground at a bridge's end", "between": "ground between walls",
         "railed": "cut under a track"}

LOADED = " as loaded"


def ground_layers(g, layers) -> None:
    """The author's ground, stated or read off his models."""
    by_n = {s.n: s for s in g.shapes}
    for s in g.shapes:
        if s.kind in ("pad", "floor", "deck"):
            plan = s.polygon
        else:
            plan = s.line.buffer(STRIP_M)
        names = ["author's " + s.kind + (f" at {s.meets}" if s.meets else "")]
        names += [what for field, what in MARKS.items() if s.n in getattr(g, field, ())]
        z = s.at if len(s.z) else None
        for name in names:
            layers[name].add(plan, z)
    for s in getattr(g, "bridge_ends", ()):
        by_n[s.n] = s
        layers["bridge end"].add(s.line.buffer(STRIP_M), s.at)
    for d in getattr(g, "decks", ()):
        ends = [float(np.median(by_n[n].z)) for n in d.ends if n in by_n]
        layers["author's bridge deck"].add(_plan(d.ring), np.mean(ends) if ends else None)
    for s in getattr(g, "banks", ()):
        layers["author's bank"].add(s.polygon if s.kind in ("pad", "floor", "deck")
                               else s.line.buffer(STRIP_M), s.at if len(s.z) else None)
    for w in getattr(g, "retaining", ()):
        for name, field in (("wall, its top", "top_profile"), ("wall, its foot", "foot_profile")):
            z = [p[1] for p in getattr(w, field, None) or () if p[1] is not None]
            # (a wall is thinner than the lattice)
            layers[name].add(w.poly.buffer(STRIP_M), np.median(z) if z else None)
    for w in getattr(g, "stood", ()):
        for p in w.pieces:
            layers["standing wall"].add(p.buffer(STRIP_M))
    for t in getattr(g, "tracks", ()):
        at, half = np.asarray(t.at_xy), 0.5 * t.cell_m
        layers["rail track"].add(shapely.union_all(shapely.box(*(at - half).T, *(at + half).T)))


def map_layers(pm, airport, layers) -> None:
    """The planar map: what every place is, and its structures."""
    from auto_patch_v2.planar.index import face_polygon
    for n, f in pm.faces.items():
        layers["ground: " + f.role].add(face_polygon(pm, n))
    for field, name in MAP_LAYERS.items():
        for s in getattr(pm, field, None) or ():
            plan = next((p for p in (getattr(s, a, None) for a in PLANS)
                         if p is not None and (hasattr(p, "geom_type") or len(p))), None)
            if plan is None or (not hasattr(plan, "geom_type") and len(plan) < 2):
                layers[name + " (no plan)"].add(shapely.Point(0.0, 0.0).buffer(1.0))
                continue
            if plan is getattr(s, "axis", None):
                plan = shapely.LineString(plan).buffer(getattr(s, "half_width_m", STRIP_M))
            z = next((v for v in (getattr(s, a, None) for a in LEVELS) if v is not None), None)
            layers[name].add(_plan(plan), z)
    for w in airport.osm_ways:
        if len(w.points) > 1:
            tags = sorted({"bridge", "tunnel"} & {k for k, v in w.tags.items() if v != "no"})
            layers[" ".join(["mapped", *tags, "way"])].add(
                shapely.LineString(w.points).buffer(STRIP_M))


def models_of(g) -> tuple[list, list, list, list]:
    placed = getattr(g, "placed", ()) or ()
    return ([p.name for p in placed], [p.xy for p in placed], [p.z for p in placed],
            [(p.how, p.group) for p in placed])


def parts_of(g) -> list[tuple]:
    """``(name, place, complex)`` of every model and shape."""
    return [*((p.name, tuple(map(float, p.xy)), p.group) for p in g.placed),
            *((s.kind, tuple(map(float, s.pts[0][:2])), s.structure) for s in g.shapes)]


def points_of(pm, airport) -> dict:
    """What is compared as points: ``{kind: (names, xy, z, more)}``."""
    g = pm.authored_ground or airport.authored_ground
    road = [(pm.vertices[v].xy, z) for v, z in pm.preferred_z.items() if v in pm.vertices]
    ends = [(f"{r.id} {e.name}", e.xy, e.threshold_elev_m) for r in airport.runways for e in r.ends]
    return {
        "model": models_of(g),
        "height wanted of a road": ([""] * len(road), [q for q, _z in road],
                                    [z for _q, z in road], None),
        "runway threshold": ([e[0] for e in ends], [e[1] for e in ends],
                             [np.nan if e[2] is None else e[2] for e in ends], None)}


def complexes(ground) -> dict[int, int]:
    """C6: how many levels the pads of ours have, per complex."""
    out = collections.defaultdict(set)
    for s in getattr(ground, "shapes", ()):
        if s.n in ground.added and len(s.z):
            out[s.structure].add(round(float(np.median(s.z)), 1))
    return {k: len(v) for k, v in out.items()}


def levels_of(ground) -> dict[tuple, tuple]:
    """``{(complex, level): (m2, where the largest is)}`` of the level pieces as loaded."""
    out = collections.defaultdict(list)
    for s in getattr(ground, "shapes", ()):
        if s.n in ground.levels and len(s.z):
            out[s.structure, round(float(np.median(s.z)), 2)].append(s.polygon)
    return {k: (sum(p.area for p in got), _inside(max(got, key=lambda p: p.area)))
            for k, got in out.items()}


def _inside(geom) -> tuple[float, float]:
    q = geom.representative_point()
    return q.x, q.y


def shifts_of(cap: dict) -> tuple[list, list, list, list]:
    """The metres each complex moves by, as a build finds them before it solves
    (``constraints/authored_ground.shifts``), at every model and shape of it: points, the
    number of the complex with each (a commit may number them anew)."""
    from auto_patch_v2.constraints import authored_ground
    from auto_patch_v2.law import Law
    g, out = cap["pm"].authored_ground, ([], [], [], [])
    if g is None:
        return out
    of = authored_ground.shifts(cap["pm"], Law.for_airport(cap["icao"]), cap["airport"]).of
    for name, xy, k in parts_of(g):
        if k in of:
            for to, v in zip(out, (name, xy, float(of[k]), k), strict=True):
                to.append(v)
    return out


def marked(loaded) -> tuple[dict, dict]:
    """The pads, levels and roads of the author's ground as loaded (the map's stage cuts and
    adds to them): their layers, and how many with their area."""
    layers = collections.defaultdict(Layer)
    for s in getattr(loaded, "shapes", ()):
        for field, what in MARKS.items():
            if s.n in getattr(loaded, field, ()):
                layers[what + LOADED].add(s.polygon if s.kind in ("pad", "floor", "deck")
                                          else s.line.buffer(STRIP_M), s.at if len(s.z) else None)
    counts = {}
    for what in MARKS.values():
        got = vars(layers[what + LOADED])["geom"] if what + LOADED in layers else ()
        counts[what + LOADED] = f"{len(got)} ({sum(g.area for g in got):.0f} m2)"
    return layers, counts


def _side(icao: str, frame, read: dict, g, loaded, layers, counts, points, shifts) -> dict:
    return {"form": FORM, "icao": icao, "frame": frame.origin, "read": read,
            "layers": {k: vars(v) for k, v in layers.items()}, "points": points,
            "complexes": complexes(g), "counts": counts, "levels": levels_of(loaded),
            "shifts": shifts,
            "ground": "none" if g is None else "stated" if g.stated else "read off the models"}


def side_of(cap: dict, read: dict) -> dict:
    """One captured airport as its layers."""
    airport, pm = cap["airport"], cap["pm"]
    g = pm.authored_ground or airport.authored_ground
    layers, counts = marked(airport.authored_ground)
    if g is not None:
        ground_layers(g, layers)
    map_layers(pm, airport, layers)
    # (what the planar stage could not give as it is stated: a note each, counted)
    counts.update(collections.Counter("note " + n.partition(":")[0]
                                      for n in getattr(g, "notes", ()) or ()
                                      if re.match(r"\w+: ", n)))
    return _side(cap["icao"], airport.frame, read, g, airport.authored_ground, layers, counts,
                 points_of(pm, airport), shifts_of(cap))


def side_of_ground(icao: str, frame, g, read: dict) -> dict:
    """The author's ground alone as its layers, as derived (``--fast``)."""
    layers, points, parts = collections.defaultdict(Layer), {"model": ([], [], [], [])}, []
    if g is not None:
        ground_layers(g, layers)
        points["model"] = models_of(g)
        parts = parts_of(g)
    # (no shift is found: the parts alone say which complex is which)
    shifts = ([n for n, _q, _k in parts], [q for _n, q, _k in parts], [0.0] * len(parts),
              [k for _n, _q, k in parts])
    return _side(icao, frame, read, g, g, layers, marked(g)[1], points, shifts)


def what_was_read(airport, rep) -> dict:
    """The pack, the maps and the survey of a load, to tell two loads' inputs apart."""
    maps = {}
    for p in rep.osm_sources:
        s = os.stat(p) if os.path.isfile(p) else None
        maps[os.path.basename(p)] = (s.st_size, int(s.st_mtime)) if s else None
    p = airport.pack
    # (each tree reads the survey through its own mount)
    dem = re.sub(r"/[^'\" ,]*/Ortho4XP/", "", repr(sorted(rep.dem_provenance.items(), key=str)))
    return {"pack": (p.name, p.apt_dat_sha256, p.dsf_sha256, p.borrowed_block_sha256),
            "maps": maps, "survey": hashlib.sha256(dem.encode()).hexdigest()[:16]}


def _write(what, path: str) -> None:
    part = f"{path}.{os.getpid()}.part"
    with open(part, "wb") as fh:
        pickle.dump(what, fh, protocol=5)
    os.replace(part, path)


def inputs_to(path: str, kept):
    """``kept`` (``airport/load``'s), writing first what the derivation is given: the maps'
    ways uncut, and no function of the frame (:func:`derive_again` makes it)."""
    def keep(stage, pack, dem, digests, derive):
        args = list(derive.args)
        args[TO_XY] = None
        _write((args, dict(derive.keywords), dem), path)
        return kept(stage, pack, dem, digests, derive)
    return keep


#: the place of the frame's function among the derivation's arguments
TO_XY = 4


def derive_again(icao: str, path: str) -> tuple:
    """``(the author's ground, the frame, what the base read)`` by this tree's derivation on
    the inputs ``path`` and its law."""
    from auto_patch_v2.airport import authored_links
    from auto_patch_v2.law import Law
    with open(path + ".frame", "rb") as fh:
        frame, read = pickle.load(fh)
    if not os.path.exists(path):            # (a pack without any)
        return None, frame, read
    with open(path, "rb") as fh:
        args, more, dem = pickle.load(fh)
    args[TO_XY] = importlib.import_module("auto_patch_v2.airport.load")._vector_to_xy(frame)
    g, said = authored_links.derived(*args, Law.for_airport(icao), dem, **more)
    print("\n".join(f"[authored-ground] {icao}: {ln}" for ln in said))
    return g, frame, read


def worker(icao: str, tree: str, out: str, inputs: str = "") -> int:
    """One airport on one tree: load to shapes, then its layers into ``out``.  What the
    engine's own stage cache holds for this very code and these inputs is served, as a
    build's is, but for a commit compared with itself.  ``inputs``: where what the
    derivation of the author's ground is given is kept, and what it gave beside it; of a
    fast side (``out`` says) where it is read."""
    fast = out.endswith(FAST)
    records = not Path(out).parent.name.endswith(AGAIN)
    os.chdir(tree)
    import build_airport as builds
    import O4_Machine_Jobs as jobs
    import v2_solve_replay as replay
    from auto_patch.engine_v2 import speed_cuts_off
    from auto_patch_v2.model import clocks, speed_cuts
    speed_cuts.install(speed_cuts_off())
    # (the derivation's memory is a record of its own; before its first, as a library job's)
    jobs.DEFAULT_GB.setdefault("derive", jobs.DEFAULT_GB["library"])
    with jobs.admit("derive" if fast else "capture", icao):
        began = time.time()
        print(f"[quick] {icao} begins", flush=True)
        # (the engine's caches in the tree this tool stands in, never in the one it reads)
        guard, _ = builds.arm_shared_repo_protection(
            _ROOT, Path(out).parent / "work", f"q_{icao}",
            write_guard=builds.SharedRepoWriteGuard(
                set(), replay.ROOT, install_roots=builds.xplane_install_roots(),
                owner_roots=builds.owner_install_roots()))
        L = importlib.import_module("auto_patch_v2.airport.load")
        from auto_patch_v2.pipeline.front_cache import LoadRecords
        whole, read = L.load_with_report, {}

        def load(name, like, law):
            kept = LoadRecords(name, law, enabled=records, mod_cache_root=like.mod_cache_root)
            derived = []

            def keep(*a):
                got = (inputs_to(inputs, kept) if inputs else kept)(*a)
                derived.append(got[0])
                return got
            airport, rep = whole(name, like, law, kept=keep)
            print(f"[quick] records {({k: v.get('state') for k, v in kept.stages.items()})}")
            read.update(what_was_read(airport, rep))
            if inputs:
                _write((airport.frame, read), inputs + ".frame")
                _write({**side_of_ground(icao, airport.frame, derived[0] if derived else None,
                                         read), "seconds": 0.0}, out.removesuffix(".pkl") + FAST)
            laps = clocks.take("load")
            if laps is not None:
                print(f"[quick] load {laps.line(20)}")
            return airport, rep
        L.load_with_report = load
        with guard:
            if fast:
                g, frame, read = derive_again(icao, inputs)
                side = side_of_ground(icao, frame, g, read)
            else:
                cap = replay.capture(icao, None, stage_cache="write" if records else "off")
                laps = clocks.take("classify")
                if laps is not None:
                    print(f"[quick] classify {laps.line(12)}")
                side = side_of(cap, read)
        side["seconds"] = round(time.time() - began, 1)
        _write(side, out)
        print(f"[quick] {icao} done in {side['seconds']:.0f} s")
    return 0


# -- the two sides -------------------------------------------------------------

def _prints(layer: dict) -> list[bytes]:
    """Per piece what it is, to a millimetre."""
    out = []
    for g, z in zip(shapely.set_precision(np.array(layer["geom"], object), 0.001, mode="pointwise")
                    if layer["geom"] else (), layer["z"], strict=True):
        h = hashlib.blake2b(g.normalize().wkb, digest_size=16)
        if z is not None:
            h.update((np.round(np.asarray(z, float), 3) + 0.0).tobytes())
        out.append(h.digest())
    return out


def _off(a: dict, only: list[int], tree) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(points, heights, piece)`` of the pieces ``only`` of ``a``: their lattice points
    further than :data:`EDGE_M` from every piece of ``tree``."""
    xy, z, of = [], [], []
    for k in only:
        q = a["cells"][k] if a["cells"][k] is not None else lattice(a["geom"][k])
        h = a["z"][k] if a["z"][k] is not None else np.full(len(q), np.nan)
        if not len(q):                      # smaller than the lattice: where it is
            q = shapely.get_coordinates(a["geom"][k].representative_point())
            h = np.array([a["mean"][k]])
        xy.append(q)
        z.append(h)
        of.append(np.full(len(q), k))
    if not xy:
        return np.zeros((0, 2)), np.zeros(0), np.zeros(0, int)
    xy, z, of = np.concatenate(xy), np.concatenate(z), np.concatenate(of)
    there = np.zeros(len(xy), bool)
    if tree is not None:
        there[tree.query(shapely.points(xy), predicate="dwithin", distance=EDGE_M)[0]] = True
    return xy[~there], z[~there], of[~there]


def _groups(xy: np.ndarray, reach: float) -> list[np.ndarray]:
    import ground_loss
    return ground_loss._groups(xy, reach)


def _row(kind: str, what: str, xy, size: float, unit: str, before, after, weight: float) -> dict:
    return {"kind": kind, "what": what, "xy": [float(v) for v in xy], "size": round(float(size), 1),
            "unit": unit, "before": before, "after": after, "weight": float(weight)}


def _level(z: np.ndarray) -> str:
    z = z[np.isfinite(z)]
    if not len(z):
        return "there"
    lo, hi = float(z.min()), float(z.max())
    return f"{lo:.2f} m" if hi - lo < 0.1 else f"{lo:.2f} to {hi:.2f} m"


def compare_layer(kind: str, a: dict, b: dict) -> list[dict]:
    """The changes of one layer: gone, new, and where both are, at another height."""
    pa, pb = _prints(a), _prints(b)
    na, nb = collections.Counter(pa), collections.Counter(pb)
    only_a = [k for k, p in enumerate(pa) if p not in nb]
    only_b = [k for k, p in enumerate(pb) if p not in na]
    if not only_a and not only_b:
        return []
    ta, tb = (shapely.STRtree(s["geom"]) if s["geom"] else None for s in (a, b))
    rows = []
    for what, s, only, tree in (("gone", a, only_a, tb), ("new", b, only_b, ta)):
        xy, z, of = _off(s, only, tree)
        for k in _groups(xy, 1.5 * CELL_M):
            pieces = np.unique(of[k])
            # (a whole piece that is gone counts however small it is)
            small = all(s["cells"][i] is not None and len(s["cells"][i]) <= (of[k] == i).sum()
                        for i in pieces)
            if len(k) < LEAST and not small:
                continue
            m2 = len(k) * CELL_M ** 2
            said = _level(z[k])
            rows.append(_row(kind, what, _middle(xy[k]), m2, "m2",
                             *((said, "none") if what == "gone" else ("none", said)), m2 ** 0.5))
    return rows + _moved(kind, a, b, only_a, only_b)


def _middle(xy: np.ndarray) -> np.ndarray:
    return xy[np.hypot(*(xy - xy.mean(axis=0)).T).argmin()]


def _moved(kind: str, a: dict, b: dict, only_a: list[int], only_b: list[int]) -> list[dict]:
    """Where both sides have a piece of the layer and the nearest of the other side's
    heights at that very point is over :data:`FLOOR_M` off.  (A piece that is the same on
    both sides is no candidate for ``a``'s changed ones, and answers them all the same.)"""
    from scipy.spatial import cKDTree
    def flat(s, only):
        ks = [k for k in only if s["z"][k] is not None and len(s["z"][k])]
        if not ks:
            return np.zeros((0, 2)), np.zeros(0)
        return np.concatenate([s["cells"][k] for k in ks]), np.concatenate(
            [s["z"][k] for k in ks]).astype(float)
    every = range(len(b["geom"])), range(len(a["geom"]))
    out = []
    for s, only, t, all_t, back in ((a, only_a, b, every[0], False),
                                    (b, only_b, a, every[1], True)):
        xy, z = flat(s, only)
        if not len(xy):
            continue
        box = shapely.box(*xy.min(axis=0), *xy.max(axis=0))
        near = np.flatnonzero(shapely.intersects(np.array(t["geom"], object), box)) \
            if t["geom"] else ()
        xt, zt = flat(t, [k for k in near if k in all_t])
        d, other = nearest_height(xy, z, xt, zt)
        off = np.flatnonzero(np.abs(d) > FLOOR_M + 1e-3)
        out.append((xy[off], z[off], other[off], back))
    rows, seen = [], []
    for xy, z, other, back in out:
        for k in _groups(xy, 1.5 * CELL_M):
            if len(k) < 2:
                continue
            w = k[np.abs(other[k] - z[k]).argmax()]
            if back and any(len(s) and cKDTree(s).query(xy[k])[0].min() < CELL_M for s in seen):
                continue                    # (the same change, met from the other side)
            if not back:
                seen.append(xy[k])
            was, now = (other[w], z[w]) if back else (z[w], other[w])
            rows.append(_row(kind, "height", xy[w], len(k) * CELL_M ** 2, "m2",
                             f"{was:.2f} m", f"{now:.2f} m",
                             10.0 * abs(now - was) * min(len(k) * CELL_M ** 2, 400.0) ** 0.25))
    return rows


def nearest_height(xy, z, xt, zt) -> tuple[np.ndarray, np.ndarray]:
    """``(other - z, other)`` at each point: of the other side's heights at the same lattice
    point the nearest (nan: none there)."""
    def key(q):
        g = np.round((q - [0.37, 0.61]) / CELL_M).astype(np.int64) + 2 ** 20
        return g[:, 0] * 2 ** 21 + g[:, 1]
    other = np.full(len(xy), np.nan)
    if len(xt):
        k, kt = key(xy), key(xt)
        o = np.lexsort((zt, kt))
        kt, zt = kt[o], zt[o]
        lo, hi = np.searchsorted(kt, k, "left"), np.searchsorted(kt, k, "right")
        for i in range(int((hi - lo).max(initial=0))):
            j = np.flatnonzero(lo + i < hi)
            c = zt[lo[j] + i]
            better = ~(np.abs(other[j] - z[j]) <= np.abs(c - z[j]))
            other[j[better]] = c[better]
    return other - z, other


def compare_ground(a: dict, b: dict) -> list[dict]:
    """What every place of the map is (``ground: <role>``), by place."""
    sides = [{k[8:]: v for k, v in s["layers"].items() if k.startswith("ground: ")}
             for s in (a, b)]
    empty = vars(Layer())
    rows = []

    def there(side):
        names = [r for r, v in side.items() for _g in v["geom"]]
        tree = shapely.STRtree([g for v in side.values() for g in v["geom"]])

        def what(xy):
            q, k = tree.query(shapely.points(xy), predicate="intersects")
            got = np.full(len(xy), "ungraded", object)
            got[q] = np.array(names, object)[k]
            return got
        return what
    now, was = there(sides[1]), there(sides[0])
    for role in sorted({*sides[0], *sides[1]}):
        s, t = (x.get(role, empty) for x in sides)
        for src, dst, other, new in ((s, t, now, False), (t, s, was, True)):
            gone = set(_prints(dst))
            only = [k for k, p in enumerate(_prints(src)) if p not in gone]
            xy, _z, _of = _off(src, only, shapely.STRtree(dst["geom"]) if dst["geom"] else None)
            if not len(xy):
                continue
            to = other(xy)
            for r in set(to) - {role}:
                if new and r != "ungraded":
                    continue                # (told from the role it had)
                q = xy[to == r]
                for k in _groups(q, 1.5 * CELL_M):
                    if len(k) >= LEAST:
                        m2 = len(k) * CELL_M ** 2
                        rows.append(_row("what the ground is", "role", _middle(q[k]), m2, "m2",
                                         *((r, role) if new else (role, r)), m2 ** 0.5))
    return rows


def matched(a, b) -> tuple[list, list, list]:
    """``(pairs, the base's without one, the candidate's without one)`` of two sets of
    points, by name within a metre; of several there (a stack of one model) those whose
    heights are nearest, each once."""
    from scipy.spatial import cKDTree
    pairs, gone, new = [], [], []

    def by_name(s):
        out = collections.defaultdict(list)
        for i, n in enumerate(s[0]):
            out[n].append(i)
        return out
    ia, ib = by_name(a), by_name(b)
    xa, xb = (np.array(s[1], float).reshape(-1, 2) for s in (a, b))
    za, zb = (np.nan_to_num(np.array(s[2], float)) for s in (a, b))
    for n in sorted({*ia, *ib}):
        i, j = ia.get(n, []), ib.get(n, [])
        near = cKDTree(xb[j]).query_ball_point(xa[i], 1.0) if i and j else [[]] * len(i)
        both = sorted((abs(zb[j[q]] - za[p]), float(np.hypot(*(xb[j[q]] - xa[p]))), p, j[q])
                      for p, got in zip(i, near, strict=True) for q in got)
        left, over = set(i), set(j)
        for _dz, _d, p, q in both:
            if p in left and q in over:
                left.discard(p)
                over.discard(q)
                pairs.append((p, q))
        if n:                               # (an unnamed point is told by its ground)
            gone += sorted(left)
            new += sorted(over)
    return pairs, gone, new


def compare_points(kind: str, a, b) -> list[dict]:
    """Points matched by name and place: gone, new, at another height."""
    pairs, gone, new = matched(a, b)
    xa, xb = (np.array(s[1], float).reshape(-1, 2) for s in (a, b))
    za, zb = (np.array(s[2], float) for s in (a, b))
    rows = [_row(kind, "gone", xa[q], 1, a[0][q], f"{za[q]:.2f} m", "none", 6.0) for q in gone]
    rows += [_row(kind, "new", xb[q], 1, b[0][q], "none", f"{zb[q]:.2f} m", 6.0) for q in new]
    moved = []
    for i, j in pairs:
        if abs(zb[j] - za[i]) > FLOOR_M + 1e-3:
            moved.append((i, j))
    if moved:
        m = np.array(moved)
        for k in _groups(xa[m[:, 0]], 15.0):
            d = zb[m[k, 1]] - za[m[k, 0]]
            w = m[k[np.abs(d).argmax()]]
            rows.append(_row(kind, "height", xa[w[0]], len(k), a[0][w[0]] or "points",
                             f"{za[w[0]]:.2f} m", f"{zb[w[1]]:.2f} m",
                             10.0 * abs(d).max() * min(len(k), 30) ** 0.25))
    return rows + _apart(kind, a, b, pairs, xa)


def _apart(kind: str, a, b, pairs, xa) -> list[dict]:
    """The models of one complex in the base that are in several in the candidate (C1)."""
    if a[3] is None or b[3] is None:
        return []
    by = collections.defaultdict(list)
    for i, j in pairs:
        by[a[3][i][1]].append((i, b[3][j][1]))
    rows = []
    for got in by.values():
        most = collections.Counter(g for _i, g in got).most_common(1)[0][0]
        off = [i for i, g in got if g != most]
        for k in _groups(xa[off], 30.0) if off else ():
            i = off[k[0]]
            rows.append(_row("complex", "left its complex", xa[i], len(k), a[0][i],
                             f"with {len(got) - 1} others", "apart from them",
                             4.0 * len(k) ** 0.5))
    return rows


def compare_shifts(a, b) -> tuple[list[dict], dict[int, int]]:
    """The complexes that move by another height, and the base's number of each of the
    candidate's: two are one where they hold the same models and shapes."""
    by = collections.defaultdict(list)
    for i, j in matched(a, b)[0]:
        by[a[3][i], b[3][j]].append((i, j))
    rows, of = [], {}
    for (ka, kb), got in sorted(by.items(), key=lambda q: -len(q[1])):
        of.setdefault(kb, ka)
        i, j = got[0]
        if abs(b[2][j] - a[2][i]) > FLOOR_M + 1e-3:
            rows.append(_row("complex", "shift", a[1][i], len(got), f"parts of complex {ka}",
                             f"{a[2][i]:+.2f} m", f"{b[2][j]:+.2f} m",
                             10.0 * abs(b[2][j] - a[2][i])))
    return rows, of


def named_changes(a: dict, b: dict, ll) -> dict[str, list[str]]:
    """What is listed by name, each list the largest first: the models at another seat
    height, the levels of each complex, the shift of each complex.  ``ll``: a place's words."""
    out = {}
    sa, sb = a["points"]["model"], b["points"]["model"]
    got = [(sa[2][i], sb[2][j], i, j) for i, j in matched(sa, sb)[0]
           if abs(sb[2][j] - sa[2][i]) > FLOOR_M + 1e-3]
    out["models at another seat height"] = [
        f"{sa[0][i]} at {ll(sa[1][i])}: {za:.2f} m ({sa[3][i][0]}) -> {zb:.2f} m ({sb[3][j][0]})"
        for za, zb, i, j in sorted(got, key=lambda g: (-abs(g[1] - g[0]), sa[0][g[2]]))]
    shifts, of = compare_shifts(a["shifts"], b["shifts"])
    la, lb = a["levels"], {}
    for (k, z), (m2, at) in b["levels"].items():
        was = lb.get((of.get(k, f"new {k}"), z), (0.0, at))
        lb[of.get(k, f"new {k}"), z] = (was[0] + m2, was[1])
    got = [(la.get(k, (0.0,))[0], lb.get(k, (0.0,))[0], k) for k in {*la, *lb}]
    out["levels of a complex, by area"] = [
        f"complex {k[0]} level {k[1]:.2f} m at {ll((la.get(k) or lb.get(k))[1])}: "
        f"{ma:.0f} -> {mb:.0f} m2"
        for ma, mb, k in sorted(got, key=lambda g: (-abs(g[1] - g[0]), str(g[2])))
        if abs(mb - ma) >= LEVEL_M2]
    out["complexes with another shift"] = [
        f"{r['size']:g} {r['unit']} at {ll(r['xy'])}: {r['before']} -> {r['after']}"
        for r in sorted(shifts, key=lambda r: -r["weight"])]
    return {k: v for k, v in out.items() if v}


def compare_sides(a: dict, b: dict) -> list[dict]:
    """Every change of an airport, the largest first, one row a place."""
    if tuple(a["frame"]) != tuple(b["frame"]):
        raise ValueError(f"the two sides measure from two origins: {a['frame']}, {b['frame']}")
    empty = vars(Layer())
    rows = compare_ground(a, b)
    for k in sorted({*a["layers"], *b["layers"]}):
        if not k.startswith("ground: "):
            rows += compare_layer(k, a["layers"].get(k, empty), b["layers"].get(k, empty))
    for name, field, other in (("gone", "after", b), ("new", "before", a)):
        trees = {k: shapely.STRtree(v["geom"]) for k, v in other["layers"].items()
                 if k in ("author's pad", "author's floor") and v["geom"]}
        for r in rows:                      # a piece that only lost, or got, its mark
            if r["what"] == name and r["kind"].removesuffix(LOADED) in MARKS.values():
                p = shapely.Point(r["xy"])
                still = [k for k, t in trees.items() if len(t.query(p, predicate="intersects"))]
                if still:
                    r[field] = f"none (the {still[0]} there)"
    for k in a["points"]:
        rows += compare_points(k, a["points"][k], b["points"][k])
    rows += compare_shifts(a["shifts"], b["shifts"])[0]
    return one_a_place(rows)


def one_a_place(rows: list[dict]) -> list[dict]:
    """The rows, largest first; one within :data:`SAME_PLACE_M` of a larger one of another
    kind is named in that one's ``also``."""
    from scipy.spatial import cKDTree
    rows = sorted(rows, key=lambda r: (-r["weight"], r["kind"], r["xy"]))
    if not rows:
        return rows
    near = cKDTree([r["xy"] for r in rows]).query_ball_point([r["xy"] for r in rows], SAME_PLACE_M)
    kept, out = set(), []
    for i, r in enumerate(rows):
        host = next((j for j in sorted(near[i]) if j < i and j in kept
                     and rows[j]["kind"] != r["kind"]), None)
        if host is None:
            kept.add(i)
            r["also"] = []
            out.append(r)
        else:
            rows[host]["also"].append(f"{r['kind']} {r['what']} ({r['before']} -> {r['after']})")
    return out


# -- the contract's rows that can be read before the solve ---------------------

def contract_rows(a: dict, b: dict, rows: list[dict], walls: list, places: list, fr) -> list[str]:
    """C6 and C10 of both sides, and the must-hold places (C7) with a change at them."""
    out = []
    many = [s["complexes"] for s in (a, b)]
    if any(many):
        over = [sum(n > 5 for n in m.values()) for m in many]
        out.append(f"C6 complexes with over 5 pad levels: {over[0]} -> {over[1]} "
                   f"(most {max(many[0].values(), default=0)} -> "
                   f"{max(many[1].values(), default=0)})")
    for w in walls:
        s = np.array(w["at"], float)
        at = shapely.points(np.c_[fr.enter(s[:, 0], s[:, 1])])
        has = []
        for side in (a, b):
            g = [p for k in ("wall, its top", "author's wall", "ground: retaining_wall") for p in
                 side["layers"].get(k, {"geom": []})["geom"]]
            has.append(len(np.unique(shapely.STRtree(g).query(
                at, predicate="dwithin", distance=max(WALL_M - STRIP_M, 0.0))[0])) if g else 0)
        out.append(f"C10 wall {w['name']}: {has[0]} -> {has[1]} of {len(at)} m found")
    xy = np.array([r["xy"] for r in rows], float).reshape(-1, 2)
    at_rows = collections.defaultdict(list)
    for p in places:
        for q in p["places"]:
            d = np.hypot(*(xy - np.array(fr.enter(*q), float).ravel()).T)
            k = np.flatnonzero(d <= AT_M)
            if len(k):
                at_rows[p["line"], p["name"]].append((q, rows[k[0]], len(k)))
    n = sum(bool(p["places"]) for p in places)
    if n:
        out.append(f"C7 must-hold rows with a change within {AT_M:.0f} m: {len(at_rows)} of {n}")
    for (line, name), got in at_rows.items():
        q, r, _n = max(got, key=lambda g: g[1]["weight"])
        out.append(f"C7 row {line} {name[:45]}, {sum(g[2] for g in got)} at {len(got)} place(s); "
                   f"at {q[0]:.6f},{q[1]:.6f} {r['kind']} {r['what']} "
                   f"{r['before']} -> {r['after']}")
    return out


def lat_lon(fr, xy) -> str:
    return "{:.6f},{:.6f}".format(*(float(v) for v in np.ravel(fr.leave(*np.array(xy)))))


def said(r: dict, fr) -> str:
    also = f"; also {', '.join(r['also'][:3])}" if r.get("also") else ""
    return (f"{r['kind']}: {r['what']} at {lat_lon(fr, r["xy"])}: {r['before']} -> {r['after']} "
            f"({r['size']:g} {r['unit']}){also}")


# -- trees, runs, report -------------------------------------------------------

def _git(tree, *args) -> str:
    return subprocess.run(["git", "-C", str(tree), *args], capture_output=True, text=True,
                          check=True).stdout


def find_tree(name: str, keep: "Path | None" = None) -> "tuple[Path | None, str]":
    """``(its Ortho4XP folder, the key of its code)`` of a tree, or of the worktree that
    stands at a commit; one with edits of the engine is keyed by them too.
    A commit no worktree stands at any more has what ``keep`` holds of it."""
    p = Path(name)
    if p.is_dir():
        top = Path(_git(p, "rev-parse", "--show-toplevel").strip())
    else:
        sha = _git(_ROOT, "rev-parse", "--verify", f"{name}^{{commit}}").strip()
        tops, at = [], None
        for ln in _git(_ROOT, "worktree", "list", "--porcelain").splitlines():
            at = ln[9:] if ln.startswith("worktree ") else at
            if ln == f"HEAD {sha}" and os.path.isdir(os.path.join(at, "Ortho4XP", "OSM_data")):
                tops.append(Path(at))
        if not tops and keep is not None and (keep / sha[:9]).is_dir():
            return None, sha[:9]
        if not tops:
            raise SystemExit(f"no worktree with its data mounted stands at {name}: name a tree "
                             "that does (this tool makes none)")
        top = min(tops, key=lambda t: len(edits(t)))
    dirt = edits(top)
    key = _git(top, "rev-parse", "--short=9", "HEAD").strip()
    return top / "Ortho4XP", key + (f"+{hashlib.sha256(dirt).hexdigest()[:8]}" if dirt else "")


def edits(top: Path) -> bytes:
    """What the engine's code of a tree has that its commit has not."""
    where = ("Ortho4XP/src", "Ortho4XP/tools/v2_solve_replay.py",
             "Ortho4XP/tools/replay_stage_cache.py")
    out = _git(top, "diff", "HEAD", "--", *where).encode()
    for f in _git(top, "ls-files", "-o", "--exclude-standard", "--", "Ortho4XP/src").splitlines():
        out += f.encode() + (top / f).read_bytes()
    return out


def airports_with_captures(folders: list[str]) -> list[str]:
    """Every airport a capture was ever taken of and kept."""
    found = set()
    for d in folders:
        for depth in ("*", "*/*", "*/*/*"):
            found |= {os.path.basename(p)[:-4] for p in glob.glob(os.path.join(d, depth + ".pkl"))
                      if os.path.exists(p + ".code.json")}
    return sorted(n for n in found if re.fullmatch(r"[A-Z0-9]{3,4}", n))


@dc.dataclass
class Job:
    """One airport on one side."""

    icao: str
    tree: "Path | None"
    folder: Path
    #: the tree's commit (and edits) as it was asked for
    key: str = ""
    #: a fast side; the inputs it reads, or a full one keeps
    fast: bool = False
    inputs: "Path | None" = None
    proc: "subprocess.Popen | None" = None
    began: float = 0.0
    end: str = ""
    tries: int = 0

    @property
    def out(self) -> Path:
        return self.folder / (self.icao + (FAST if self.fast else ".pkl"))

    @property
    def log_file(self) -> Path:
        return self.out.with_suffix(".log")

    def start(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        self.end = ""
        env = {**os.environ, "PYTHONHASHSEED": "0", "PYTHONDONTWRITEBYTECODE": "1"}
        with open(self.log_file, "w", encoding="utf-8") as log:
            self.proc = subprocess.Popen(
                [str(self.tree / "venv" / "bin" / "python"), "-B", os.path.abspath(__file__),
                 "--worker", self.icao, str(self.tree), str(self.out),
                 *([str(self.inputs)] if self.inputs else [])], cwd=self.tree, env=env,
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        self.began = time.time()

    def log(self) -> str:
        p = self.log_file
        return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""

    def done(self, limit_s: float) -> bool:
        """Whether it ended; one over its time is stopped (the wait for memory is not it)."""
        if self.proc.poll() is None:
            if "[quick] " + self.icao + " begins" not in self.log()[:20000]:
                self.began = time.time()
            if time.time() - self.began <= limit_s:
                return False
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait()
            self.end = f"NOT COVERED over {limit_s / 60:.0f} minutes"
        elif self.proc.returncode or not self.out.exists():
            last = [ln for ln in self.log().splitlines() if ln.strip()][-1:] or ["nothing said"]
            self.end = f"FAILED {last[0].strip()[:200]}"
            if WATCH in self.log():         # (the machine was short of memory: not the code)
                self.end, self.tries = "NOT COVERED the machine ran out of memory", self.tries + 1
        elif self.key and find_tree(str(self.tree))[1] != self.key:
            self.out.unlink()
            self.end = f"FAILED {self.tree.parent.name} moved to another commit while it was read"
        import shutil
        shutil.rmtree(self.folder / "work" / f"q_{self.icao}.engine_caches", ignore_errors=True)
        return True


def load_side(path: Path) -> "dict | None":
    try:
        with open(path, "rb") as fh:
            side = pickle.load(fh)
    except (OSError, EOFError, pickle.UnpicklingError):
        return None
    return side if side.get("form") == FORM else None


def stale(job: Job, base: "Job | None") -> bool:
    """Whether a side is to be computed: none is kept, or (``base``: a fast one) it was
    derived from other inputs than the base's."""
    side = load_side(job.out)
    return side is None or (base is not None and side["read"] != load_side(base.out)["read"])


def run_jobs(todo: list[Job], jobs: int, limit_s: float, poll_s: float = 1.0) -> None:
    """At most ``jobs`` airports at once; each waits for its memory on the machine's own
    ledger (``O4_Machine_Jobs.admit``)."""
    todo, going = list(todo), []
    signal.signal(signal.SIGTERM, lambda *_a: sys.exit(143))     # (its workers end with it)
    try:
        while todo or going:
            while todo and len(going) < jobs:
                if todo[0].tree is None:
                    j = todo.pop(0)
                    j.end = f"FAILED no worktree stands at {j.key} and this airport is not kept"
                    continue
                going.append(todo.pop(0))
                going[-1].start()
            time.sleep(poll_s)
            for j in [j for j in going if j.done(limit_s)]:
                going.remove(j)
                print(f"  .. {j.icao} on {j.folder.name}: {j.end or 'done'} "
                      f"({time.time() - j.began:.0f} s)", flush=True)
                if j.end and 0 < j.tries < TRIES:   # (what it finished is kept: the rest again)
                    todo.append(j)
    finally:
        for j in going:
            if j.proc.poll() is None:
                os.killpg(j.proc.pid, signal.SIGKILL)


def report(icao: str, base: Job, new: Job, top: int, walls: list, rows_file: str) -> dict:
    """The airport's lines and its changes."""
    for side, j in (("base", base), ("candidate", new)):
        if j.end:
            word, _sp, why = j.end.partition(" ")
            if word == "NOT":
                word, why = "NOT COVERED", why[len("COVERED "):]
            return {"word": word, "lines": [f"{icao}  {word}  the {side}: {why}"]}
    a, b = load_side(base.out), load_side(new.out)
    if a is None or b is None:
        return {"word": "FAILED", "lines": [
            f"{icao}  FAILED  the {'base' if a is None else 'candidate'}'s kept side is gone"]}
    try:
        import drawn_site
        from handover_check import read_rows
        changes = compare_sides(a, b)
        fr = drawn_site.Frame(*a["frame"])
        la, lo = a["frame"]
        by_name = named_changes(a, b, lambda xy: lat_lon(fr, xy))
        lines = contract_rows(a, b, changes, [w for w in walls if w["icao"] == icao],
                              read_rows(rows_file, icao, (lo - .2, la - .2, lo + .2, la + .2)), fr)
    except Exception as exc:                # (a comparison that breaks is a failure told)
        return {"word": "FAILED", "lines": [f"{icao}  FAILED  the comparison: {exc!r}"]}
    counts = [f"{k} {a['counts'].get(k, 0)} -> {b['counts'].get(k, 0)}"
              for k in {**a["counts"], **b["counts"]}
              if a["counts"].get(k, 0) != b["counts"].get(k, 0)]
    word = "CHANGED" if changes else "SAME"
    if new.fast and a["ground"] == b["ground"] == "none":
        return {"word": "NOT COVERED", "lines": [f"{icao}  NOT COVERED  no author's ground to "
                                                 "derive: the full comparison sees the rest"]}
    kinds = collections.Counter(r["kind"] for r in changes)
    head = f"{icao}  {word}"
    if changes:
        most = ", ".join(f"{k} {n}" for k, n in kinds.most_common(6))
        head += f"  {len(changes)} place(s): {most}"
    return {"word": word, "changes": changes, "contract": lines, "by_name": by_name,
            "seconds": b["seconds"],
            "lines": [head, *(f"    {said(r, fr)}" for r in changes[:top]),
                      *([f"    ... and {len(changes) - top} more (--json has all)"]
                        if len(changes) > top else []),
                      *(f"    {ln}" for k, v in by_name.items() for ln in (
                          f"{k}: {len(v)}", *(f"  {q}" for q in v[:LISTED]))),
                      *([f"    counts {'; '.join(counts)}"] if counts else []),
                      *(f"    {ln}" for ln in lines)]}


def main(argv=None) -> int:
    from shared_repo_guard import DATA_REPO
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("icao", nargs="*", type=str.upper)
    ap.add_argument("--base")
    ap.add_argument("--candidate")
    ap.add_argument("--keep", type=Path, default=Path(DATA_REPO) / "tmp" / "quick_compare",
                    help="where the sides are kept (default: the data repo's tmp/quick_compare)")
    ap.add_argument("--captures", nargs="+", default=[str(Path(DATA_REPO) / "tmp")],
                    help="the folders whose captures name the airports")
    ap.add_argument("--jobs", type=int, default=4, choices=range(1, 5))
    ap.add_argument("--limit", type=float, default=30.0, help="minutes for one airport's side")
    ap.add_argument("--fresh", action="store_true", help="compute the candidate again")
    ap.add_argument("--top", type=int, default=6)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--fast", action="store_true",
                    help="only the author's ground, on the base's inputs (see above)")
    ap.add_argument("--worker", nargs="+", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.worker:
        return worker(*a.worker)
    if not a.base:
        ap.error("--base")
    began = time.time()
    a.keep = a.keep.resolve()
    (bt, bk), (ct, ck) = (find_tree(x, a.keep) for x in (a.base, a.candidate or a.base))
    names = a.icao or airports_with_captures(a.captures)
    if not names:
        ap.error(f"no capture under {', '.join(a.captures)}: name the airports")
    times = a.keep / "seconds.json"
    took = json.loads(times.read_text(encoding="utf-8")) if times.exists() else {}
    names = sorted(names, key=lambda n: -took.get(n, 300.0))
    print(f"quick compare{' (FAST)' if a.fast else ''}: {len(names)} airport(s), base {bk}, "
          f"candidate {ck if a.candidate else 'none'}; kept in {a.keep}")
    if a.fast:
        print(f"FAST: {NOT_RUN}")
    base = {n: Job(n, bt, a.keep / bk, bk, inputs=a.keep / bk / f"{n}.inputs") for n in names}
    # (the same commit against itself is run twice: what differs then is chance)
    new = {n: Job(n, ct, a.keep / (ck if ck != bk else ck + AGAIN), ck, a.fast,
                  base[n].inputs if a.fast else None) for n in names}
    limit = a.limit * 60.0
    def lacks(j: Job) -> bool:
        """Whether the base is to be computed (a fast comparison reads its fast side alone)."""
        whole = not a.fast and load_side(j.out) is None
        return whole or ((a.fast or not a.candidate)
                         and load_side(dc.replace(j, fast=True).out) is None)
    bare = [base[n] for n in names if lacks(base[n])]
    if not a.candidate:
        run_jobs(bare, a.jobs, limit)
        for j in bare:
            print(f"{j.icao}  {j.end or 'kept'}")
        took.update({n: side["seconds"] for n in names if (side := load_side(base[n].out))})
        times.write_text(json.dumps(took, indent=1, sort_keys=True), encoding="utf-8")
        print(f"{len(names) - sum(bool(j.end) for j in bare)} of {len(names)} kept; "
              f"{(time.time() - began) / 60:.1f} minutes, {len(bare)} side(s) computed")
        return int(any(j.end for j in bare))
    if a.fast:                              # (the base's inputs come first)
        run_jobs(bare, a.jobs, limit)
        base = {n: dc.replace(j, fast=True) for n, j in base.items()}
        for j in base.values():             # (a base that fell later gave its ground already)
            if load_side(j.out) is not None:
                j.end = ""
    todo = [j for n in names for j in (base[n], new[n]) if not base[n].end and (
        j is new[n] and (a.fresh or stale(j, base[n] if a.fast else None))
        or j in bare)]
    run_jobs(todo, a.jobs, limit)
    todo = todo + bare if a.fast else todo
    # both sides read the same: a kept one that read something older is computed again
    again = []
    for n in names:
        if not base[n].end and not new[n].end:
            x, y = load_side(base[n].out), load_side(new[n].out)
            if x and y and x["read"] != y["read"]:
                print(f"  .. {n}: what the two sides read differs "
                      f"({', '.join(k for k in x['read'] if x['read'][k] != y['read'][k])}); "
                      "the older one again")
                again.append(min((base[n], new[n]), key=lambda j: j.out.stat().st_mtime))
    run_jobs(again, a.jobs, limit)
    with open(os.path.join(_HERE, "owner_walls.json"), encoding="utf-8") as fh:
        walls = json.load(fh)["walls"]
    if a.fast:                              # (C10 is read on the map's walls)
        walls = []
    got = {n: report(n, base[n], new[n], a.top, walls,
                     os.path.join(_ROOT, "docs", "SEATING-REGRESSIONS.md")) for n in sorted(names)}
    for n, g in got.items():
        print("\n".join(g["lines"]))
        if "seconds" in g:
            took[n] = g["seconds"]
    times.write_text(json.dumps(took, indent=1, sort_keys=True), encoding="utf-8")
    tally = collections.Counter(g["word"] for g in got.values())
    print(f"{', '.join(f'{k} {v}' for k, v in tally.most_common())}; "
          f"{(time.time() - began) / 60:.1f} minutes, {len(todo) + len(again)} side(s) computed")
    if a.fast:
        print(f"FAST: {NOT_RUN}")
    print("NOT SEEN before the solve: C1/C2 a group moved apart by it, C3 feet, C4 deck ends, "
          "C5 grades, C8 touch points, C9 steps along roads, the mesh")
    if a.json:
        a.json.write_text(json.dumps(got, indent=1, default=str), encoding="utf-8")
    return int(set(tally) != {"SAME"})


if __name__ == "__main__":
    sys.exit(main())

"""CAN EVERY MAPPED ROAD BE DRIVEN from end to end, over our ground AND the pack's models,
before any tile (1-3 minutes)::

    venv/bin/python tools/harness/road_drive.py ICAO PRODUCT_DIR CAPTURE.pkl \\
        [--box S,W,N,E] [--all] [--against BASE.json] [--json OUT] [--top 60]

PRODUCT_DIR is a replay's (``v2_solve_replay.py --emit``) or a build's folder with
``ICAO.graded.json``, the patch's ``.axes.json`` and ``o4_v2_rebake_ICAO.json``; the capture is
the one it was solved from.  ``roadstep.py`` reads the patch alone and leaves out what lies on
or under a bridge; this one drives over the bridges too.

Every 2 m along a road stand the surfaces a car can be on: our ground (off it the survey THE
ENGINE GRADED ON, the capture's ``airport.dem``, never a finer raster: KDFW read 0.3 to 2.2 m
of step there that the build has not) and each near level face of a model at the height the
products seat it at, with what is free above it.  The car takes the way with the fewest
jumps and the fewest low places, on through the next way that goes straight on.  Listed, per
30 m the worst:

- ``step``: the road jumps by ``STEP_M`` or more;
- ``low``: less than ``FREE_M`` free above it, and ``CAR_M`` or more;
- ``steep``: over ``STEEP`` for 20 m, with no step in it.

``--all`` drives the minor roads too; ``--against`` an earlier ``--json`` names what is new and
what is gone (exit 1: something new; else 0).  A report, no pass: a step may be the author's own.
NOT SEEN: the tile's mesh beside our ground, the tilt of a rail track, other airports' ground.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import pickle
import sys
import typing as _t

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (os.path.join(HERE, "..", "..", "src"), HERE) if p not in sys.path]

# UTF-8 before anything prints (#171, #125; tests/test_console_encoding.py)
import O4_Console_Encoding as _o4console  # noqa: E402

_o4console.configure_console_streams()

import ground_loss as GL  # noqa: E402  (the engine's paths too)
import numpy as np  # noqa: E402
import shapely  # noqa: E402

#: between two samples; a jump; a car's room; a slope, over so many samples
SAMPLE_M, STEP_M, FREE_M, STEEP, STEEP_RUN = 2.0, 0.5, 3.5, 0.10, 10
#: no car goes under what is lower than this: it goes over it, and the lip is a step
CAR_M = 1.5
#: two faces nearer than this are one surface (a road's shade, a kerb)
ONE_M = 0.35
#: the flattest a face is that a car stands on (its normal's upright part)
LEVEL = 0.8
#: places nearer than this are one; a way goes on in one that starts this near its end
PLACE_M, JOINT_M = 30.0, 3.5
MAIN = frozenset({"motorway", "trunk", "primary", "secondary", "motorway_link", "trunk_link"})
GROUND = "ground"


class Way(_t.NamedTuple):
    id: object
    kind: str
    bridge: bool
    xy: np.ndarray          # every ``SAMPLE_M``


class At(_t.NamedTuple):
    """A surface at a sample: its height, what it is of, the room above it."""
    z: float
    on: str
    free: float


def surfaces(ground: float, faces: _t.Iterable[tuple[float, str]]) -> list[At]:
    """What a car can stand on at a sample: our ``ground`` and the model ``faces``
    (height, name) not under it, each with the room up to the next: none with less than a
    car's height (the end of a deck 0.45 m over the road before it is no low bridge:
    KDFW 32.883396,-97.041092)."""
    every = sorted([(float(ground), GROUND), *faces])
    z = np.array([h for h, _n in every])
    out = []
    for h, name in every:
        over = z[z > h + ONE_M]
        free = float(over.min() - h) if len(over) else float("inf")
        if free >= CAR_M and h >= ground - ONE_M:
            out.append(At(h, name, free))
    return out


def drive(along: _t.Sequence[_t.Sequence[At]]) -> list[At]:
    """The way along the samples with the fewest jumps, then the fewest low places, then
    the least up and down."""
    low = [np.array([2.0 * (q.free < FREE_M) for q in at]) for at in along]
    cost, back = low[0], []
    for a, b, l_ in zip(along, along[1:], low[1:], strict=False):
        rise = np.abs(np.subtract.outer([q.z for q in b], [q.z for q in a]))
        total = cost[None] + np.where(rise >= STEP_M, 10.0 + rise, 0.5 * rise) + l_[:, None]
        back.append(total.argmin(1))
        cost = total.min(1)
    way = [int(cost.argmin())]
    for k in reversed(back):
        way.append(int(k[way[-1]]))
    return [at[k] for at, k in zip(along, reversed(way), strict=True)]


def faults(path: _t.Sequence[At], own: int) -> list[tuple[str, int, float]]:
    """``(what, sample, how much)`` of a driven ``path`` whose first ``own`` samples are the
    way's (the rest: the start of the next)."""
    z = np.array([q.z for q in path])
    d = np.diff(z)
    out = [("step", int(k), float(d[k])) for k in np.flatnonzero(np.abs(d) >= STEP_M)]
    out += [("low", k, q.free) for k, q in enumerate(path[:own]) if q.free < FREE_M]
    for k in range(min(own, len(z) - STEEP_RUN)):
        g = (z[k + STEEP_RUN] - z[k]) / (STEEP_RUN * SAMPLE_M)
        if abs(g) > STEEP and np.abs(d[k:k + STEEP_RUN]).max() < STEP_M:
            out.append(("steep", k, float(g)))
    return out


def onward(ways: _t.Sequence[Way]) -> list["int | None"]:
    """Per way the one that starts at its end and goes the straightest on."""
    tree = shapely.STRtree(shapely.points([w.xy[0] for w in ways]))
    out: list = []
    for k, w in enumerate(ways):
        d, best = w.xy[-1] - w.xy[-2], (0.8, None)
        for j in tree.query(shapely.Point(w.xy[-1]), "dwithin", distance=JOINT_M).tolist():
            e = ways[j].xy[1] - ways[j].xy[0]
            c = float(d @ e / (np.linalg.norm(d) * np.linalg.norm(e)))
            if j != k and c > best[0]:
                best = (c, j)
        out.append(best[1])
    return out


def mapped(osm_root: str, fr, box, every: bool) -> list[Way]:
    """The mapped roads in ``box`` (S, W, N, E), cut to it."""
    from auto_patch_v2.airport.deck_signature import is_bridge_way
    from auto_patch_v2.airport.osm import ROAD_FEEDS, load_feed
    from auto_patch_v2.classify.rules import load_rules
    kinds = MAIN | (set(load_rules().osm_roads.ribbon_highways) if every else set())
    s, w_, n, e = box
    out, seen = [], set()
    for feed in ROAD_FEEDS:
        for w in load_feed(osm_root, feed, (s + n) / 2, (w_ + e) / 2, max(n - s, e - w_)).ways:
            tags = dict(w.tags or {})
            if w.id in seen or tags.get("highway") not in kinds or len(w.points) < 2:
                continue
            seen.add(w.id)
            ll = np.array(w.points, float)
            line = shapely.LineString(np.c_[fr.enter(ll[:, 0], ll[:, 1])])
            xy = shapely.get_coordinates(shapely.line_interpolate_point(
                line, np.arange(0.0, line.length, SAMPLE_M)))
            la, lo = fr.leave(*xy.T)
            on = (la > s) & (la < n) & (lo > w_) & (lo < e)
            cut = np.flatnonzero(np.diff(on.astype(int))) + 1
            out += [Way(w.id, tags["highway"], is_bridge_way(tags), q) for q, k in zip(
                np.split(xy, cut), np.split(on, cut), strict=True) if k[0] and len(q) > 1]
    return out


class World:
    """Our finished ground, the engine's survey and the pack's models where they stand."""

    def __init__(self, icao: str, folder: str, capture: str):
        self.p = GL.Product(folder, icao)
        with open(capture, "rb") as fh:
            cap = pickle.load(fh)
        self.airport, self._dumps = cap["airport"], cap["inputs"].dsf_dump_path
        self.seats: dict = {}
        path = os.path.join(folder, f"o4_v2_rebake_{icao}.json")
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                self.seats = (json.load(fh).get("authored_ground") or {}).get("dsfs", {})

    def ground(self, xy: np.ndarray) -> np.ndarray:
        z = self.p.at(xy)[0]
        off = np.isnan(z)
        if off.any():
            from pyproj import Transformer
            la, lo = self.p.fr.leave(*xy[off].T)
            z[off] = self.airport.dem.z_many(*Transformer.from_crs(
                "EPSG:4326", self.airport.frame.crs, always_xy=True).transform(lo, la))
        return z

    def over(self, xy: np.ndarray) -> list[list[tuple[float, str]]]:
        """Per point the level faces of the models over and under it: (height, name)."""
        from auto_patch_v2.airport.authored_ground import KIND_MSL, KIND_ON_GROUND, Models
        out: list[list] = [[] for _q in xy]
        g = self.airport.authored_ground
        if g is None:
            print("  no ground of the author's own: our ground alone is driven on")
            return out
        root = self.airport.pack.apt_dat_path.rsplit("/Earth nav data/", 1)[0]
        texts = {}
        for name in g.objects:
            text = next(v for k, v in self._dumps.items() if "%+03d%+04d" % k in name)
            with open(text, encoding="utf-8", errors="surrogateescape") as fh:
                texts[name] = fh.read()
        enter = self.p.fr.enter
        models = Models(g, root, texts, lambda lon, lat: tuple(
            float(np.ravel(v)[0]) for v in enter(np.array([lat]), np.array([lon]))))
        models.read((dsf, tuple(models.rows(dsf))) for dsf in texts)
        tree, lo, hi = shapely.STRtree(shapely.points(xy)), xy.min(0), xy.max(0)
        for dsf in texts:
            seat = self.seats.get(dsf, {})
            joined = {int(r): float(h) for r, h in seat.get("joined") or ()}
            runs = seat.get("runs") or ()
            for row, t in models.rows(dsf).items():
                z0 = joined.get(row)
                if z0 is None and t[0] == KIND_MSL:
                    z0 = float(t[4]) + sum(s for a, b, s in runs if a <= row <= b)
                elif z0 is None:
                    z0 = float(self.ground(np.c_[enter(
                        np.array([float(t[3])]), np.array([float(t[2])]))])[0]) + (
                            0.0 if t[0] == KIND_ON_GROUND else float(t[4]))
                v, f = models.faces(dsf, row, z0)
                q = v[f]
                q = q[((q[:, :, :2].min(1) < hi) & (q[:, :, :2].max(1) > lo)).all(1)]
                n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])
                level = np.abs(n[:, 2]) > LEVEL * np.linalg.norm(n, axis=1)
                q, n = q[level], n[level]
                k, at = tree.query(shapely.polygons(q[:, :, :2]), "intersects")
                z = q[k, 0, 2] - ((xy[at] - q[k, 0, :2]) * n[k, :2]).sum(1) / n[k, 2]
                name = os.path.basename(models._dump(dsf)[0][int(t[1])])
                for i, h in zip(at.tolist(), z.tolist(), strict=True):
                    out[i].append((h, name))
        return out


def read(world: World, ways: _t.Sequence[Way]) -> list[dict]:
    """Every fault of the ``ways``, the worst of each ``PLACE_M``, kind by kind."""
    xy = np.concatenate([w.xy for w in ways])
    own, faces = world.ground(xy), world.over(xy)
    at = [surfaces(g, f) for g, f in zip(own, faces, strict=True)]
    start = np.cumsum([0, *(len(w.xy) for w in ways)])
    found = collections.defaultdict(list)
    for k, j in enumerate(onward(ways)):
        idx = [*range(start[k], start[k + 1]), *(
            range(start[j], min(start[j] + 6, start[j + 1])) if j is not None else ())]
        path = drive([at[i] for i in idx])
        for what, n, much in faults(path, len(ways[k].xy)):
            last = path[min(n + {"step": 1, "low": 0, "steep": STEEP_RUN}[what], len(path) - 1)]
            found[what].append((much, idx[n], ways[k], path[n], last))
    out = []
    for what, rows in sorted(found.items()):
        rows.sort(key=lambda r: r[0] if what == "low" else -abs(r[0]))
        kept: list[np.ndarray] = []
        for much, i, w, a, b in rows:
            if any(np.hypot(*(xy[i] - q)) < PLACE_M for q in kept):
                continue
            kept.append(xy[i])
            la, lo = world.p.fr.leave(*xy[i])
            out.append({"what": what, "lat": round(float(la), 6), "lon": round(float(lo), 6),
                        "much": round(much, 2), "way": w.id, "highway": w.kind,
                        "bridge": w.bridge, "ground": round(float(own[i]), 2),
                        "from": [round(a.z, 2), a.on], "to": [round(b.z, 2), b.on]})
    return out


def new_ones(rows: _t.Sequence[dict], base: _t.Sequence[dict], fr) -> list[dict]:
    """The ``rows`` with no place of their kind in ``base`` within ``PLACE_M``."""
    def xy(q):
        return np.array([fr.enter(r["lat"], r["lon"]) for r in q], float).reshape(-1, 2)
    at, was = xy(rows), xy(base)
    return [r for r, p in zip(rows, at, strict=True) if not any(
        b["what"] == r["what"] and np.hypot(*(p - q)) < PLACE_M
        for b, q in zip(base, was, strict=True))]


def line(r: dict) -> str:
    return (f"  {r['what']:5s} {r['lat']:.6f},{r['lon']:.6f} {r['much']:+6.2f}  way {r['way']} "
            f"({r['highway']}{', bridge' if r['bridge'] else ''}) ground {r['ground']:.2f}; "
            f"{r['from'][0]:.2f} {r['from'][1][:28]} -> {r['to'][0]:.2f} {r['to'][1][:28]}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("icao", type=str.upper)
    ap.add_argument("product")
    ap.add_argument("capture")
    ap.add_argument("--box", help="S,W,N,E (default: all our ground)")
    ap.add_argument("--all", action="store_true", help="the minor roads too")
    ap.add_argument("--against", help="an earlier --json")
    ap.add_argument("--json")
    ap.add_argument("--osm-root")
    ap.add_argument("--top", type=int, default=60)
    a = ap.parse_args(argv)
    if a.osm_root is None:
        import O4_File_Names as FNAMES
        a.osm_root = FNAMES.OSM_dir
    world = World(a.icao, a.product, a.capture)
    box = tuple(map(float, a.box.split(","))) if a.box else (
        *world.p.ll.min(axis=0), *world.p.ll.max(axis=0))
    ways = mapped(a.osm_root, world.p.fr, box, a.all)
    if not ways:
        ap.error(f"no mapped road there (feeds under {a.osm_root})")
    rows = read(world, ways)
    steps = [abs(r["much"]) for r in rows if r["what"] == "step"]
    print(f"{a.icao}: {sum(len(w.xy) for w in ways) * SAMPLE_M / 1000:.1f} km of road; "
          f"{len(steps)} step(s) of {STEP_M} m or more, {sum(s >= 1.0 for s in steps)} of 1 m; "
          + ", ".join(f"{sum(r['what'] == w for r in rows)} {w}" for w in ("low", "steep")))
    for what in ("step", "low", "steep"):
        print("\n".join(line(r) for r in [r for r in rows if r["what"] == what][:a.top]))
    new = []
    if a.against:
        with open(a.against, encoding="utf-8") as fh:
            base = json.load(fh)
        new = new_ones(rows, base, world.p.fr)
        for word, q in (("NEW", new), ("GONE", new_ones(base, rows, world.p.fr))):
            print(f"{word}: {len(q)}\n" + "\n".join(map(line, q)))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(rows, fh, indent=1)
    return int(bool(new))


if __name__ == "__main__":
    sys.exit(main())

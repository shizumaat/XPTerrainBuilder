#!/usr/bin/env python3
"""THE AUTHORED MAP CHECK: is any point of the map asked for two levels, before a solve?

    venv/bin/python tools/authored_map_check.py CAP.pkl [--out LEVELS.json] [--against LEVELS.json]
        [--src DIR] [--top N]

Builds the authored ground's map of a capture (``v2_solve_replay.py --capture``) twice, stage
1's form and the full one (``planar/build._author_floors``, about a minute at KPHX), and reads
per point of the map's grid the level each face there asks for: a face of the pack's ground its
own height, the deck of one of its bridges its own (stage 1 fills it with pavement), our
pavement the survey.  A point is ASKED TWICE where two of his (or one of his and a deck) lie
more than ``shell_rim_ground_m`` apart, or one of his and our pavement a storey; so are two
points nearer than the grid's diagonal with no wall strip between them.  ``--against``: the
list of a control; exit 1 where this map asks twice at a place that one does not.  ``--src``
reads another tree's engine (a control's, beside its own ``law``)."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import pickle
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: a point this near a face's edge is on it (m): the map's grid is far coarser
ON_M = 0.02


def asked_twice(faces, strips, grid: float, near_m: float, limit) -> list[dict]:
    """``faces`` ``(name, kind, polygon, height at points)`` of one map on its ``grid``: the
    points two of them ask for two levels, and the pairs of points nearer than ``near_m``
    with none of the ``strips`` between; ``limit(kind, kind)``: how far apart is two."""
    import numpy as np
    import shapely

    def snap(p):
        q = shapely.transform(p, lambda c: np.round(c / grid) * grid)
        return q if q.is_valid else shapely.make_valid(q)
    plans = [snap(p) for _n, _k, p, _z in faces]
    own = [np.unique(shapely.get_coordinates(p), axis=0) for p in plans]
    of = np.repeat(np.arange(len(own)), [len(q) for q in own])
    xy = np.concatenate(own) if own else np.zeros((0, 2))
    pts = shapely.points(xy)
    # (two strips side by side are one)
    walls = shapely.STRtree(shapely.get_parts(shapely.union_all(
        [snap(p).buffer(ON_M, join_style="mitre") for p in strips]).buffer(
            -2.0 * ON_M, join_style="mitre")))
    best: dict[tuple, dict] = {}
    k, j = shapely.STRtree(plans).query(pts, predicate="dwithin", distance=near_m - ON_M)
    other = of[k] != j
    k, j = k[other], j[other]
    if not len(k):
        return []
    foot = shapely.get_coordinates(shapely.shortest_line(
        pts[k], np.array(plans)[j])).reshape(-1, 2, 2)
    za, zb = np.zeros(len(k)), np.zeros(len(k))
    for f in np.unique(of[k]):
        m = of[k] == f
        za[m] = faces[f][3](xy[k[m]])
    for f in np.unique(j):
        zb[j == f] = faces[f][3](foot[j == f, 1])
    far = np.hypot(*(foot[:, 0] - foot[:, 1]).T)
    for q in np.flatnonzero(abs(za - zb) > np.array([
            limit(faces[a][1], faces[b][1]) for a, b in zip(of[k], j, strict=True)])):
        a, b = int(of[k[q]]), int(j[q])
        if far[q] > ON_M and len(walls.query(shapely.LineString(foot[q]), predicate="intersects")):
            continue
        at = tuple(np.round(xy[k[q]], 2).tolist())
        row = dict(xy=at, apart=round(float(abs(za[q] - zb[q])), 2), off=round(float(far[q]), 2),
                   faces=sorted((f"{faces[a][0]} {za[q]:.2f}", f"{faces[b][0]} {zb[q]:.2f}")))
        if at not in best or (row["off"] > ON_M, -row["apart"]) < (
                best[at]["off"] > ON_M, -best[at]["apart"]):
            best[at] = row
    return sorted(best.values(), key=lambda r: -r["apart"])


def levels(cap: dict, stage: int, walls: list) -> tuple[list[dict], list[str]]:
    """:func:`asked_twice` of the capture ``cap`` on stage ``stage``'s map, and the notes of
    the pass that drew it.  ``walls`` takes the full map's strips: stage 1's map is empty
    there."""
    import importlib

    import shapely
    from auto_patch_v2.law import Law
    from auto_patch_v2.law.tables import is_rigid_role, role_side, storey_m
    from auto_patch_v2.model.stage_one import stage_one
    from auto_patch_v2.planar.deck_bridge import deck_polygon
    from auto_patch_v2.planar.object_floor_cells import lies_over
    build = importlib.import_module("auto_patch_v2.planar.build")
    law, airport = Law.for_airport(cap["icao"]), cap["airport"]
    decks = build.author_decks(airport, law)[0]
    with stage_one() if stage == 1 else contextlib.nullcontext(), \
            contextlib.redirect_stdout(io.StringIO()):
        airport, cl, floors, _walled, notes = build._author_floors(airport, cap["cl"], law, decks)
    lies = lies_over(airport, airport.authored_ground, law)
    shapes = {f"ag{s.structure}.{s.n}": s for s in airport.authored_ground.ground()}
    grid = float(law.tables.emit.identity.min_distinct_spacing_m)
    rim, storey = float(law.tables.structures.tunnel.object.shell_rim_ground_m), storey_m(law)

    def his(s):
        up = lies.get(s.structure, 0.0)
        return lambda xy: s.at(xy) + up

    def survey(xy):
        return airport.dem.z_many(xy[:, 0], xy[:, 1])
    faces, strips = [], walls
    for c in cl.cells:
        p = shapely.make_valid(shapely.Polygon(c.ring, c.holes))
        name = c.ref.split("#")[0]
        s = shapes.get(".".join(name.partition(":")[2].split(".")[:2]))
        if c.role == "retaining_wall":
            strips.append(p)
        elif name.startswith("object_floor:") and s is not None:
            faces.append((name, "his", p, his(s)))
        elif name.startswith("object_floor:"):
            continue        # (under a road the pack draws: graded, it asks for no level)
        elif c.role == "groundside_pavement" or (
                role_side(law, c.role) == "airside" and not is_rigid_role(law, c.role)):
            faces.append((c.ref, "ours", p, survey))
    for d in decks if stage == 1 else ():
        up = d.datum[0] + lies.get(d.datum[1], 0.0)
        faces.append((f"deck {d.object_id}", "his", deck_polygon(d),
                      lambda xy, up=up: up + 0.0 * xy[:, 0]))

    def limit(a, b):
        return math.inf if a == b == "ours" else rim if a == b else storey
    rows = asked_twice(faces, strips, grid, grid * 2.0 ** 0.5, limit)
    to_ll = airport.frame.transformers()[1]
    for r in rows:
        r["ll"] = [round(float(v), 6) for v in to_ll(*r["xy"])]
    return rows, notes


def new_rows(rows: list[dict], control: list[dict], near_m: float) -> list[dict]:
    """The ``rows`` at no place of the ``control``'s."""
    had = [r["xy"] for r in control]
    return [r for r in rows if not any(math.dist(r["xy"], q) < near_m for q in had)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("capture", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--against", type=Path)
    ap.add_argument("--src", type=Path, default=ROOT / "src")
    ap.add_argument("--top", type=int, default=20)
    a = ap.parse_args(argv)
    sys.path[:0] = [str(a.src)]
    with a.capture.open("rb") as fh:
        cap = pickle.load(fh)
    had = json.loads(a.against.read_text(encoding="utf-8")) if a.against else None
    out, bad, walls = {}, 0, []
    for stage in (2, 1):
        rows, notes = levels(cap, stage, walls)
        out[f"stage{stage}"] = rows
        print(f"{cap['icao']} stage {stage}: {len(rows)} point(s) asked for two levels, "
              f"{sum(r['off'] <= ON_M for r in rows)} of them one point of the map")
        for n in notes:
            if n.startswith("authored_step_in"):
                print(f"  {n}")
        shown = rows
        if had is not None:
            shown = new_rows(rows, had[f"stage{stage}"], 1.0)
            gone = new_rows(had[f"stage{stage}"], rows, 1.0)
            bad += len(shown)
            print(f"  against the control's {len(had[f'stage{stage}'])}: {len(shown)} new, "
                  f"{len(gone)} gone")
        for r in shown[:a.top]:
            print(f"  {r['ll'][0]:.6f},{r['ll'][1]:.6f} {r['apart']:.2f} m apart, {r['off']:.2f} m "
                  f"off: {' | '.join(r['faces'])}")
    if a.out:
        a.out.write_text(json.dumps(out), encoding="utf-8")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())

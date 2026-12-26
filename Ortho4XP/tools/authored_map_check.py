#!/usr/bin/env python3
"""THE AUTHORED MAP CHECK: what did a change do to the map, before (and just after) a solve?

    venv/bin/python tools/authored_map_check.py CAP.pkl [--out LEVELS.json] [--against LEVELS.json]
        [--map-out MAP.pkl] [--map-against MAP.pkl [--at LAT,LON ...]] [--src DIR] [--top N]

``CAP.pkl`` is a capture (``v2_solve_replay.py --capture``), a solved replay (``--solved-out``)
or a ``MAP.pkl`` of this tool; each check runs where the file holds what it reads.

LEVELS (a capture, about a minute at KPHX).  Builds the authored ground's map twice, stage 1's
form and the full one (``planar/build._author_floors``), and reads per point of the map's grid
the level each face there asks for: a face of the pack's ground its own height, the deck of one
of its bridges its own (stage 1 fills it with pavement), our pavement the survey.  A point is
ASKED TWICE where two of his (or one of his and a deck) lie more than ``shell_rim_ground_m``
apart, or one of his and our pavement a storey; so are two points nearer than the grid's
diagonal with no wall strip between them.  ``--against``: the list of a control; exit 1 where
this map asks twice at a place that one does not (one point of the control excuses one here).

``--map-against``: stage 1's cells against a control's (both a capture's or both a solved
replay's: the planar map cuts a capture's cells further).  PLAN: airside pavement gained and
lost, m2 by place.  CONTACT: metres of edge the pack's faces and our pads share with airside
pavement, lost and new, by the edge's place, never by a face's number.  FAR (``--at``, the
places of the change): cells of another plan or role more than :data:`FAR_M` from them.  Exit 1
where one of the three differs.

ROWS (a solved replay): the rows whose vertices lie on both sides of a wall line, per
generator.  ``--src`` reads another tree's engine (a control's, beside its own ``law``)."""
from __future__ import annotations

import argparse
import collections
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
#: a cell this far from the places of a change is not of it
FAR_M = 50.0
#: two edges this near are one contact
TOUCH_M = 0.05
#: a change of plan (m2) or contact (m) this small is the grid's
LEAST = 1.0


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


def levels(cap: dict, stage: int, walls: list) -> tuple[list[dict], list[str], object]:
    """:func:`asked_twice` of the capture ``cap`` on stage ``stage``'s map, the notes of the
    pass that drew it and its classification.  ``walls`` takes the full map's strips:
    stage 1's map is empty there."""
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
    return rows, notes, cl


def new_rows(rows: list[dict], control: list[dict], near_m: float) -> list[dict]:
    """The ``rows`` at no place of the ``control``'s: each point of that one excuses one here,
    the nearest first."""
    pairs = sorted((d, i, j) for i, r in enumerate(rows) for j, c in enumerate(control)
                   if (d := math.dist(r["xy"], c["xy"])) < near_m)
    here, there = set(), set()
    for _d, i, j in pairs:
        if i not in here and j not in there:
            here.add(i)
            there.add(j)
    return [r for i, r in enumerate(rows) if i not in here]


def plan_of(faces, airside, his: bool = False) -> list:
    """``(role, polygon)`` of the ``faces`` ``(role, ref, ring, holes)`` of stage 1's map: our
    airside pavement (roles ``airside``), or (``his``) the pack's faces and our pads."""
    import shapely
    pick = [(r, a, h) for r, ref, a, h in faces if len(a) > 2 and (
        (ref.startswith("object_floor:") or r == "building") if his else
        (r in airside and not ref.startswith("object_floor")))]
    return [(r, shapely.make_valid(shapely.Polygon(a, [q for q in h if len(q) > 2])))
            for r, a, h in pick]


def plan_changes(new, control) -> dict[str, list[tuple[float, tuple]]]:
    """``gained`` and ``lost``: ``(m2, a point)`` per piece of the plan ``new`` covers and
    ``control`` does not, and the other way."""
    import shapely
    n, c = (shapely.union_all([p for _r, p in q]) for q in (new, control))
    return {k: sorted(((float(p.area), p.representative_point().coords[0])
                       for p in shapely.get_parts(a.difference(b)) if p.area > LEAST),
                      reverse=True) for k, a, b in (("gained", n, c), ("lost", c, n))}


def contacts(his, ours) -> list:
    """The edges of the faces ``his`` that lie on one of ``ours``: one line per face."""
    import shapely
    tree = shapely.STRtree([p for _r, p in ours])
    out = []
    for _r, p in his:
        near = tree.query(p, predicate="dwithin", distance=TOUCH_M)
        if len(near):
            ln = p.boundary.intersection(shapely.union_all(tree.geometries[near]).buffer(TOUCH_M))
            if ln.length > LEAST:
                out.append(ln)
    return out


def contact_changes(new, control) -> dict[str, list[tuple[float, float, tuple]]]:
    """``lost`` and ``new``: ``(metres with no such contact on the other side, metres in all,
    a point)`` per line of :func:`contacts`, by its place."""
    import shapely
    out = {}
    for k, a, b in (("lost", control, new), ("new", new, control)):
        wide = shapely.STRtree([q.buffer(5.0 * TOUCH_M) for q in b])
        rows = []
        for ln in a:
            near = wide.query(ln, predicate="intersects")
            off = ln.difference(shapely.union_all(wide.geometries[near])) if len(near) else ln
            if off.length > LEAST:
                rows.append((float(off.length), float(ln.length),
                             off.representative_point().coords[0]))
        out[k] = sorted(rows, reverse=True)
    return out


def far_cells(new, control, at) -> list[tuple]:
    """``(metres off, role, ref, m2 that differ, a point)`` of the faces of one map that no
    face of its role in the other has the plan of, farther than :data:`FAR_M` from every point
    of ``at``; a vertex more on an edge is no other plan."""
    import shapely
    places = shapely.MultiPoint(list(at))

    def polys(faces):
        return [(r, ref, shapely.make_valid(shapely.Polygon(a, [q for q in h if len(q) > 2])))
                for r, ref, a, h in faces if len(a) > 2]
    a, b = polys(new), polys(control)
    out = []
    for one, other in (a, b), (b, a):
        tree = shapely.STRtree([p for _r, _f, p in other])
        for r, ref, p in one:
            off = float(p.distance(places))
            if off <= FAR_M:
                continue
            same = [p.symmetric_difference(other[i][2]).area
                    for i in tree.query(p, predicate="intersects") if other[i][0] == r]
            if (least := min(same, default=p.area)) > LEAST:
                c = p.representative_point().coords[0]
                out.append((off, r, ref, float(least), c))
    return sorted(out, key=lambda q: -q[3])


def rows_across(pairs, xy, walls) -> list[int]:
    """The indices of the ``pairs`` ``(a, b)`` of vertices (``xy`` by number) that lie on both
    sides of one of the lines ``walls``; one that stands on the line is on neither."""
    import numpy as np
    import shapely
    if not len(pairs) or not len(walls):
        return []
    p = np.asarray(pairs)
    seg = shapely.linestrings(xy[p])
    tree = shapely.STRtree(walls)
    i, w = tree.query(seg, predicate="crosses")
    ln = tree.geometries[w]
    ends = [shapely.distance(shapely.points(xy[p[i, k]]), ln) > TOUCH_M for k in (0, 1)]
    return np.unique(i[ends[0] & ends[1]]).tolist()


def stage_one_faces(cap: dict, drawn=None) -> list[tuple]:
    """``(role, ref, ring, holes)`` per face of stage 1's map in ``cap``: a map of this tool's,
    a solved replay's, else the classification ``drawn`` (:func:`levels`)."""
    if "R" in cap:
        return list(cap["R"][1])
    if (pm := cap.get("pm_s1")) is not None:
        def ring(r):
            return tuple(pm.vertices[v].xy for v in pm.ring_vertices(r))
        return [(f.role, f.ref, ring(f.ring), tuple(ring(h) for h in f.holes))
                for f in pm.faces.values()]
    return [(c.role, c.ref, c.ring, c.holes) for c in (drawn.cells if drawn else ())]


def say_map(faces, control, airside, at, to_ll, top: int) -> int:
    """The three readings of stage 1's map against a control's, printed; how many places
    differ."""
    def place(p):
        return "{:.6f},{:.6f}".format(*to_ll(*p)[:2])
    bad = 0
    new, old = plan_of(faces, airside), plan_of(control, airside)
    for k, rows in plan_changes(new, old).items():
        bad += len(rows)
        print(f"stage 1 airside plan {k}: {sum(m for m, _p in rows):.1f} m2 "
              f"in {len(rows)} place(s)")
        for m, p in rows[:top]:
            print(f"  {m:.1f} m2 at {place(p)}")
    got = contact_changes(contacts(plan_of(faces, airside, his=True), new),
                          contacts(plan_of(control, airside, his=True), old))
    for k, rows in got.items():
        bad += len(rows)
        print(f"stage 1 contact with airside {k}: {sum(m for m, _a, _p in rows):.1f} m in "
              f"{len(rows)} face(s)")
        for m, whole, p in rows[:top]:
            print(f"  {m:.1f} of {whole:.1f} m at {place(p)}")
    if at:
        rows = far_cells(faces, control, at)
        bad += len(rows)
        print(f"stage 1 cells that differ more than {FAR_M:.0f} m from the change: {len(rows)}")
        for off, role, ref, m, p in rows[:top]:
            print(f"  {m:.1f} m2 of {role} {ref}, {off:.0f} m off, at {place(p)}")
    return bad


def say_rows(airport, pm, cs, of: str, to_ll, top: int) -> None:
    """The rows ``cs`` of the map ``pm`` across the walls of the authored ground, printed."""
    import numpy as np
    walls = [s.line for s in airport.authored_ground.of("wall")] + [
        w.upper_face for w in airport.retaining_walls]
    xy = np.full((max(pm.vertices) + 1, 2), np.nan)
    for v, x in pm.vertices.items():
        xy[v] = x.xy
    pairs, whose = [], []
    for r in (*cs.diffs, *cs.offsets, *cs.flats, *cs.linears):
        vs = [t[0] for t in r.terms] if hasattr(r, "terms") else getattr(
            r, "group", None) or (r.a, r.b)
        pairs += [(vs[0], v) for v in vs[1:] if v != vs[0]]
        whose += [r.source.generator] * (len(pairs) - len(whose))
    hit = rows_across(pairs, xy, walls)
    n = collections.Counter(whose[i] for i in hit)
    print(f"{of}: {len(hit)} of {len(pairs)} row pair(s) lie on both sides of one of {len(walls)} "
          "wall line(s): " + ", ".join(f"{k} {m}" for k, m in n.most_common()))
    at = collections.Counter((whose[i], tuple(np.round(xy[list(pairs[i])].mean(0), -1).tolist()))
                             for i in hit)
    for (k, p), m in at.most_common(top):
        print(f"  {m} of {k} near " + "{:.6f},{:.6f}".format(*to_ll(*p)[:2]))


def main(argv: list[str] | None = None) -> int:
    sys.path[:0] = [str(ROOT / "src")]
    import O4_Console_Encoding
    O4_Console_Encoding.configure_console_streams()
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("capture", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--against", type=Path)
    ap.add_argument("--map-out", type=Path)
    ap.add_argument("--map-against", type=Path)
    ap.add_argument("--at", action="append", default=[], metavar="LAT,LON")
    ap.add_argument("--src", type=Path, default=ROOT / "src")
    ap.add_argument("--top", type=int, default=20)
    a = ap.parse_args(argv)
    sys.path[:0] = [str(a.src)]
    with a.capture.open("rb") as fh:
        cap = pickle.load(fh)
    had = json.loads(a.against.read_text(encoding="utf-8")) if a.against else None
    out, bad, walls = {}, 0, []
    drawn = None
    for stage in (2, 1) if "cl" in cap else ():
        rows, notes, drawn = levels(cap, stage, walls)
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
    from auto_patch_v2.law import Law
    from auto_patch_v2.law.tables import is_rigid_role, role_side
    to = (cap["frame"] if "frame" in cap else cap["airport"].frame).transformers()
    faces = stage_one_faces(cap, drawn)
    if a.map_out:
        with a.map_out.open("wb") as fh:
            pickle.dump(dict(R={1: faces}, frame=cap["airport"].frame), fh)
    if a.map_against:
        with a.map_against.open("rb") as fh:
            control = stage_one_faces(pickle.load(fh))
        law = Law.load()
        airside = {r for r in {q[0] for q in (*faces, *control)}
                   if role_side(law, r) == "airside" and not is_rigid_role(law, r)
                   and r != "graded_strip"}
        at = [to[0](*map(float, reversed(q.split(",")))) for q in a.at]
        bad += say_map(faces, control, airside, at, to[1], a.top)
    for of, k in ("stage 1", "_s1"), ("full map", ""):
        if cap.get("cs" + k) is not None:
            say_rows(cap["airport"], cap["pm" + k], cap["cs" + k], of, to[1], a.top)
    if a.out and out:
        a.out.write_text(json.dumps(out), encoding="utf-8")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())

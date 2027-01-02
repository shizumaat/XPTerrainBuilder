"""AUTHORED GROUND: the ground a converted pack's objects need, shipped with
the pack as ``msfs_terrain.geojson`` (schema :data:`SCHEMA`; spec
``docs/specs/msfs-terrain-schema2-20261220.md``, owner 2026-12-20).

The file says what belongs together (a STRUCTURE: a building complex with
its ground, cuts and bridges), which ground it needs and where pavement has
to meet it.  Each structure moves up or down by ONE height; its objects,
ground, cuts and bridges move with it.

With the file an airport's objects are never read or seated: this one value
(``Airport.authored_ground``) is the switch of every pass that would.  A pack
without it, or with a file of another schema, builds as any pack
(:func:`refused` states the one log line that asks for a new export).

The rule reads the FILE only (RULINGS 05e -- no names, no airport table).
"""
from __future__ import annotations

import copy
import dataclasses as _dc
import functools
import hashlib
import itertools
import json
import math
import os
import typing as _t
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import shapely
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from shapely.ops import substring

from ..geom.authored_ground import (
    NEAR_M,
    RAISED,
    ROADWAY_END,
    SLOPE,
    SQUARE,
    STEP_M,
    STEP_RISE_M,
    Deck,
    DsfRows,
    Ground,
    Shape,
    end_asks,
    ground_fit,
    on_triangles,
    outward,
)
from ..geom.carve_profile import merged
from ..geom.deck_end_edge import end_edge
from ..geom.deck_plan import prolonged
from ..geom.fixed_overlay import canonical_union, fixed_intersection
from ..geom.parts import areal_part, hole_free_parts, polygon_parts_with_area
from ..geom.place_matrix import anchor_at, place
from ..geom.plane_groups import inside, plan_of, plane_parts
from ..geom.rotated_rect import rectangle_axes
from ..law.tables import (
    ground_fit_figures,
    groundside_ramp_max,
    road_terrain_cap,
    snap_margin_m,
    storey_m,
)
from ..model.airport import Building
from ..model.placement import (
    HIDDEN,
    KIND_MSL,
    KIND_ON_GROUND,
    Anchor,
    Body,
    MslSeat,
    PlacementRef,
    Split,
)
from . import pack_patch_witness as _patch
from .backup_state import pristine_dsf_path
from .deck_signature import bridge_lines, bridge_plans, is_bridge_way
from .dsf_rows import placement_rows
from .file_hash import sha256_file
from .pool import map_files
from .road_ways import low_roads, road_ways

__all__ = ["FILENAME", "SCHEMA", "AuthoredGroundError", "read", "refused", "path_in",
           "digest", "buildings", "modelled", "check_dsfs", "other_file", "seat_rows",
           "row_seats", "bent_splits", "moves_of", "log_line", "shift_digest", "SHIFT_RECORD",
           "paved", "recorded_shift", "named", "cut_to_objects", "standing", "walled",
           "between_walls", "Models", "outlined", "stood_on", "outline_rises", "shapes_line",
           "bridged", "roadways", "taxi_size_sources", "patched"]

#: the file a pack ships its authored ground in, at its root
FILENAME = "msfs_terrain.geojson"
#: an airport's recorded shifts in its pack's mod-cache folder (written by
#: ``pipeline/prefix.authored_shifts``)
SHIFT_RECORD = "o4_authored_shift_{}.json"
#: the schema the reader accepts
SCHEMA = "xptb.authored_ground/2"
#: the file that lists the ground of some of a pack's models over their own zero, and
#: its schema (:func:`modelled`)
LISTED_NAME = "authored_ground.geojson"
LISTED_SCHEMA = "xptb.authored_ground/3"
#: a placement this near the one a file lists is it (degrees: 1 m; of heading: a tenth)
_SAME_DEG, _SAME_HDG = 1e-5, 0.11
#: the key of a shape's second height, per kind
_SECOND = {"wall": "foot", "portal": "roof", "deck": "under"}
#: the footprint source of a pad with no height (a building pad as any:
#: ``rules.buildings.sources`` admits the ``dsf:object`` family)
FREE_PAD = "dsf:object:authored"
_KINDS = ("pad", "floor", "deck", "wall", "portal", "contact")
#: the grid the lowest faces of a deck are read on (m)
_CELL_M = 1.0
#: threads the plans of the pack's models are read on
_PLAN_THREADS = 4


class AuthoredGroundError(ValueError):
    """The file contradicts itself or its pack: the airport stops."""


def path_in(pack_root: str | None) -> str:
    """The authored-ground file of a pack (``""`` without one)."""
    p = os.path.join(pack_root, FILENAME) if pack_root else ""
    return p if p and os.path.isfile(p) else ""


def _document(path: str) -> tuple[bytes, _t.Any]:
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
        return raw, json.loads(raw.decode("utf-8"))
    except (OSError, ValueError):
        return b"", None


def _is_schema(doc, schema: str = SCHEMA) -> bool:
    return isinstance(doc, dict) and doc.get("schema") == schema


def _listed_in(pack_root: str | None) -> tuple[str, bytes, _t.Any]:
    """The file :data:`LISTED_NAME` of a pack: its path, bytes and document (``""``:
    none of its schema)."""
    path = os.path.join(pack_root, LISTED_NAME) if pack_root else ""
    raw, doc = _document(path) if path and os.path.isfile(path) else (b"", None)
    return (path, raw, doc) if _is_schema(doc, LISTED_SCHEMA) else ("", b"", None)


def digest(pack_root: str | None) -> str:
    """The sha256 of the pack's file (16 hex), ``""`` without one of this
    schema: the patch freshness stamp's witness that the file changed."""
    raw, doc = _document(path_in(pack_root)) if path_in(pack_root) else (b"", None)
    if _is_schema(doc):
        return hashlib.sha256(raw).hexdigest()[:16]
    raw = _listed_in(pack_root)[1] + _patch.digest(pack_root).encode()
    return hashlib.sha256(raw).hexdigest()[:16] if raw else ""


def taxi_size_sources(pack_root: str | None) -> dict[frozenset, str] | None:
    """Where the converter took each taxi route's size letter from
    (``taxi_routes``' ``size_from``), by the route's two ends as ``(lon,
    lat)`` at the apt.dat's 8 decimals; ``None`` where the pack's file
    carries no such list."""
    path = path_in(pack_root)
    doc = _document(path)[1] if path else None
    routes = doc.get("taxi_routes") if _is_schema(doc) else None
    if not isinstance(routes, list):
        return None
    return {frozenset((round(float(x), 8), round(float(y), 8)) for x, y in r["line"]):
            str(r["size_from"]) for r in routes}


def shift_digest(shifts: _t.Mapping[int, float] | None) -> str:
    """The digest (16 hex) of one set of structure shifts, ``""`` without
    one: the patch's ``o4_authored_shift`` stamp and the plan's."""
    return hashlib.sha256(json.dumps(sorted(
        (int(k), float(v)) for k, v in shifts.items())).encode()).hexdigest()[:16] if shifts else ""


def recorded_shift(folder: str, icao: str) -> str:
    """:func:`shift_digest` of the recorded shifts (``""``: no record)."""
    try:
        with open(os.path.join(folder, SHIFT_RECORD.format(icao)), encoding="utf-8") as fh:
            return shift_digest({int(k): v for k, v in json.load(fh)["shifts"].items()})
    except (OSError, ValueError, KeyError):
        return ""


def refused(icao: str, pack_root: str | None) -> str:
    """The log line of a pack whose file is of another schema (``""``: no
    file, or one this reader takes)."""
    path = path_in(pack_root)
    if not path:
        return ""
    doc = _document(path)[1]
    if _is_schema(doc):
        return ""
    got = doc.get("schema") if isinstance(doc, dict) else "unreadable"
    return (f"[authored-ground] {icao}: {FILENAME} is {got!r}, not {SCHEMA!r}: built as a pack "
            f"without it; export the pack again with the current converter")


def read(pack_root: str | None, to_xy: _t.Callable[[float, float], tuple[float, float]]
         ) -> Ground | None:
    """The pack's authored ground in the frame of ``to_xy(lon, lat)``, or
    ``None`` without a file of this schema.  Raises
    :class:`AuthoredGroundError` where two airside contact points of one
    structure state two heights at one place."""
    path = path_in(pack_root)
    raw, doc = _document(path) if path else (b"", None)
    if not _is_schema(doc):
        return None
    try:
        shapes = tuple(_shape(f, i, to_xy) for i, f in enumerate(doc["features"]))
        objects = {str(name): DsfRows(
            str(d["sha256"]), int(d["rows"]), int(d["msl_rows"]),
            {int(k): tuple((int(a), int(b)) for a, b in runs)
             for k, runs in d["fixed"].items()},
            over={int(r): float(h) for r, h in d.get("stated_over_ground", {}).items()})
            for name, d in (doc.get("objects") or {}).items()}
        rings = [(p, (str(m["tile"]), tuple(map(int, m["rows"]))))
                 for m in doc.get("model_outlines", ()) for ring in m["outline"]
                 if not (p := shapely.make_valid(shapely.Polygon(
                     [to_xy(*c[:2]) for c in ring]))).is_empty]
        outlines = None if "model_outlines" not in doc else tuple(p for p, _r in rings)
        bare = _bare(doc, to_xy) if "pavement" in doc else None
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise AuthoredGroundError(f"{FILENAME}: a feature is not in the format ({exc!r})") from exc
    ground = Ground(path, hashlib.sha256(raw).hexdigest()[:16], str(doc.get("converter", "")),
                    shapes, objects, outlines=outlines,
                    outline_rows=tuple(r for _p, r in rings), bare=bare)
    _one_height_per_place(ground, doc["features"])
    return ground


def _sha256(path: "str | None") -> str:
    return sha256_file(path) if path and os.path.isfile(path) else "missing"


def modelled(pack_root: str, texts: _t.Mapping[str, str],
             to_xy: _t.Callable[[float, float], tuple[float, float]],
             ours: _t.Callable = lambda lonlat: [True] * len(lonlat)) -> tuple[Ground, list[str]]:
    """``(ground, warnings)`` of a pack that ships none: the rows of its pristine DSF
    dumps ``texts`` and no ground of the author's (``Ground.stated``); every level is
    read off his models (``airport/authored_links``), but of the ones the pack's
    :data:`LISTED_NAME` lists: their shapes are its, heights over the model's own
    zero, whatever lies under its origin.  ``ours`` says of placements at ``(lon, lat)``
    which are this airport's (MEASURED KSEA, a pack of five airports: 5,400 pads of ours
    at Renton and Paine Field)."""
    objects, at = {}, {}
    for name, text in sorted(texts.items()):
        lines = text.splitlines()
        defs = [ln.split(None, 1)[1].strip() for ln in lines if ln.startswith("OBJECT_DEF ")]
        rows = list(placement_rows(lines))
        for i, _l, t in rows:
            if t[0] != KIND_MSL:
                hdg = float(t[4 if t[0] == KIND_ON_GROUND else 5])
                at.setdefault(defs[int(t[1])], []).append(
                    (name, i, float(t[3]), float(t[2]), hdg))
        path = pristine_dsf_path(os.path.join(pack_root, *name.split("/")))
        # (a row at a height of the author's stays at it)
        objects[name] = DsfRows(_sha256(path), len(rows),
                                sum(t[0] == KIND_MSL for _i, _l, t in rows), {}, others=tuple(
                                    i for (i, _l, _t), ok in zip(rows, ours([(
                                        float(t[2]), float(t[3])) for _i, _l, t in rows]),
                                        strict=True) if not ok))
    path, raw, doc = _listed_in(pack_root)
    said = hashlib.sha256(raw + "".join(
        [d.sha256 for d in objects.values()] + [t for _n, t in sorted(texts.items())]).encode())
    shapes, listed, warn = (), {}, []
    for s in doc["structures"] if doc else ():
        got = [r for f in s["objects"] for r in at.get(f, ()) if max(
            abs(r[2] - s["lat"]), abs(r[3] - s["lon"])) <= _SAME_DEG and abs(
            (r[4] - s["heading"] + 180.0) % 360.0 - 180.0) <= _SAME_HDG]
        if len({r[0] for r in got}) == 1:
            listed[int(s["id"])] = got[0][0], tuple(sorted(r[1] for r in got))
        else:
            warn.append(f"{LISTED_NAME}: {s.get('name', s['id'])} at {s['lat']:.6f},"
                        f"{s['lon']:.6f} is not placed in the pack: skipped")
    if doc:
        try:
            shapes = tuple(q for i, f in enumerate(doc["features"])
                           for q in [_shape(f, i, to_xy)] if q.structure in listed)
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            raise AuthoredGroundError(
                f"{LISTED_NAME}: a feature is not in the format ({exc!r})") from exc
    return Ground(path, said.hexdigest()[:16], str((doc or {}).get("converter", "")), shapes,
                  objects, stated=False, listed=listed, outlines=()), warn


def patched(ground: Ground, pack_root: str, to_xy, ours: _t.Callable, runways: _t.Sequence,
            pages: _t.Iterable, step: float) -> tuple[Ground, list[str]]:
    """``(ground, log lines)``: ``ground`` of a pack that ships no height file
    (:func:`modelled`), on what its own Ortho4XP patch shapes, where it ships one: the
    author's ground as that file states it (``Ground.stated``), his models on it where the
    pack places them.  A patch that only levels the airfield (``runways``, their
    centrelines; the pavement ``pages``) says nothing of his ground: the airside is ours, and
    the pack is read off its models."""
    shapes, said = _patch.ground_shapes(_patch.files_in(pack_root), to_xy, ours, step)
    if not shapes:
        return ground, said
    sha = hashlib.sha256((ground.sha256 + _patch.digest(pack_root)).encode()).hexdigest()[:16]
    his = _dc.replace(ground, sha256=sha, shapes=shapes, listed={}, stated=True, patch=True)
    field, paved_ = his.airfield(runways), shapely.union_all([shapely.make_valid(
        shapely.Polygon(p.outer, p.holes)) for p in pages if len(p.outer) > 2])
    if his.of("wall") or any(2.0 * s.polygon.intersection(paved_).area < s.polygon.area
                             for s in his.ground() if s.n not in field):
        return his, said
    return ground, [*said, "it only levels the airfield, which is ours: the ground is read off "
                           "the pack's models"]


#: ground this far beside a path aircraft use is pavement whatever the record
#: under it says (m): three of KMRY's soil records lie under taxi paths
_PATH_M = 15.0
#: a face nearer level than this lies flat (the least upward part of its normal)
_FLAT = 0.9
#: a piece of a page smaller than this is none (m2)
_PIECE_M2 = 25.0
#: the kinds of recorded path aircraft use
_AIRCRAFT_PATHS = ("taxi", "path", "parking", "runway", "closed")


def _bare(doc: _t.Mapping, to_xy):
    """Where the package records soil or a decal, no pavement over it, and no
    aircraft path beside: the converter writes every record as an apt.dat page
    (MEASURED KMRY: 697,000 of 1,974,503 m2 of its pages)."""
    def area(paved: bool):
        rings = [[to_xy(*c[:2]) for c in ring] for p in doc["pavement"]
                 if (p["class"] == "pavement") == paved for ring in p["outlines"] if len(ring) > 3]
        return shapely.union_all([shapely.make_valid(shapely.Polygon(q)) for q in rings])
    paths = [shapely.LineString([to_xy(*c[:2]) for c in p["line"]]) for p in doc.get("paths", ())
             if p["type"] in _AIRCRAFT_PATHS and len(p["line"]) > 1]
    return area(False).difference(area(True)).difference(
        shapely.union_all(paths).buffer(_PATH_M))


def paved(ground: Ground, pages: _t.Iterable) -> tuple:
    """The pavement ``pages`` without what the package records as bare ground
    (:attr:`Ground.bare`)."""
    if ground.bare is None or ground.bare.is_empty:
        return tuple(pages)
    shapely.prepare(ground.bare)
    out = []
    for p in pages:
        if len(p.outer) < 3:    # a two-point sheet of the DSF covers no ground
            out.append(p)
            continue
        q = shapely.make_valid(shapely.Polygon(p.outer, p.holes))
        if not q.intersects(ground.bare):
            out.append(p)
            continue
        parts = [g for g in polygon_parts_with_area(q.difference(ground.bare))
                 if g.area >= _PIECE_M2]
        out += [_dc.replace(p, id=p.id + (f"~{k}" if k else ""),
                            outer=tuple(g.exterior.coords[:-1]),
                            holes=tuple(tuple(h.coords[:-1]) for h in g.interiors))
                for k, g in enumerate(sorted(parts, key=lambda g: -g.area))]
    return tuple(out)


def _shape(f: _t.Mapping, n: int, to_xy) -> Shape:
    props, geom = f["properties"], f["geometry"]
    kind = str(props["kind"])
    if kind not in _KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    pts = geom["coordinates"][0][:-1] if geom["type"] == "Polygon" else geom["coordinates"]
    if kind == "pad":
        z = () if props.get("z") is None else (float(props["z"]),) * len(pts)
    else:
        z = tuple(float(p[2]) for p in pts)
    second = tuple(float(v) for v in props.get(_SECOND.get(kind, ""), ())[:len(pts)])
    if not all(math.isfinite(v) for v in (*z, *second)) or (
            kind in _SECOND and len(second) != len(pts)):
        raise ValueError(f"feature {n} ({kind}): a height is missing")
    return Shape(kind, int(props["structure"]), n,
                 tuple(tuple(map(float, to_xy(p[0], p[1]))) for p in pts), z, second,
                 str(props.get("low", "")), float(props.get("thickness_m") or 0.0),
                 bool(props.get("flush", False)), str(props.get("meets", "")),
                 model=props.get("source") == "model", tool=str(props.get("shape") or ""),
                 author_shape=props.get("author_shape"),
                 blend_m=(props.get("flags") or {}).get("FlattenFalloff"))


#: a piece of his ground smaller than this, left at the edge of his objects'
#: reach, is none (m2)
_SPECK_M2 = 1.0


#: what of his ground runs on from one of his pads to the next (owner RULINGS
#: 2026-12-22b): his ramps, roads, banks and cuts
_WHOLE = ("ramp", "road strip", "bank", "cut")
#: a drawn ramp (:func:`on_ramps`): the least upward part of its faces, and over what
#: they are level; its least plan (m2); how near two heights are one edge (m); and the
#: share of a plan a surface covers that is drawn over it, its kerbs aside
_RAMP, _EVEN, _RAMP_M2, _EDGE_M, _COVER = 0.97, 0.9998, 100.0, 0.15, 0.9


def named(ground: Ground, survey, ways: _t.Iterable, law) -> Ground:
    """``ground`` with what each of its shapes is (:meth:`Ground.classes`),
    against the ``survey`` and the mapped roads."""
    cls = ground.classes(survey, [ln for _w, ln in road_ways(ways)], law)
    return _across(_dc.replace(ground, shapes=tuple(
        _dc.replace(s, cls=cls[s.key][0], grade=cls[s.key][1])
        if s.kind in ("pad", "floor") and s.z and not s.derived else s
        for s in ground.shapes)), law)


def _across(ground: Ground, law) -> Ground:
    """``ground`` with the strips he left open between two of his ramps, roads,
    banks and cuts: one no wider than the object pads of both, along both as a
    road is along its width, its two edges at one height along most of it, is
    ramp too, his heights drawn straight across
    (MEASURED KMRY: 7.3 m between the halves of the car park he drew over the
    terminal's lower level; our road stood in it up to 5 m over his ground on
    both sides, a wall along each)."""
    reach = float(law.tables.structures.building_pad.author_object_pad_m)
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    level = float(law.tables.emit.terrace.pad_terrace_floor_m)
    long = float(law.tables.structures.building_pad.author_road_min_aspect)
    whole = [v for v in ground.drawn().values() if v[0].cls in _WHOLE]
    plans = np.array([canonical_union([s.polygon for s in v], 0.01)
                      for v in whole], object)
    his = canonical_union([s.polygon for s in ground.ground()], 0.01)
    n, new = max((s.n for s in ground.shapes), default=-1), []
    for i, j in shapely.STRtree(plans).query(plans, "dwithin", distance=2.0 * reach).T:
        if i >= j:
            continue
        gap = shapely.union(plans[i], plans[j]).buffer(reach, join_style="mitre").buffer(
            -reach, join_style="mitre").difference(his)
        for q in hole_free_parts(gap, _SPECK_M2):
            xy = shapely.get_coordinates(shapely.segmentize(q.exterior, step))[:-1]
            far = shapely.distance(plans[[i, j]][:, None], shapely.points(xy))
            if q.buffer(-0.5 * NEAR_M).is_empty or far.min(axis=1).max() > STEP_M:
                continue
            on = far.min(axis=0) <= STEP_M
            # (the two edges' length against the strip's mean width)
            side = q.length * on.mean() / 2.0
            if side * side < long * q.area:
                continue
            z = np.array([_nearest_z(whole[k], xy) for k in (i, j)])
            if 2 * np.count_nonzero(np.abs(z[0] - z[1])[on] <= level) < np.count_nonzero(on):
                continue
            # (its open ends run from one edge to the other)
            s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
            ring = np.interp(s, s[on], np.where(far[0] <= far[1], *z)[on], period=q.length)
            n += 1
            new.append(_dc.replace(whole[i][0], kind="floor", n=n, z=tuple(ring.tolist()),
                                   pts=tuple(map(tuple, xy.tolist()))))
            his = his.union(q)
    return _dc.replace(ground, shapes=(*ground.shapes, *new))


def _nearest_z(pieces: _t.Sequence[Shape], xy: np.ndarray) -> np.ndarray:
    """The height at each point of the nearest of ``pieces``."""
    near = shapely.STRtree([s.polygon for s in pieces]).nearest(shapely.points(xy))
    z = np.empty(len(xy))
    for k in np.unique(near):
        z[near == k] = pieces[k].at(xy[near == k])
    return z


def standing(ground: Ground, faces: _t.Sequence = (), aside: _t.Container[int] = ()
             ) -> tuple[Ground, str]:
    """``(ground, its log line)``: HIS GROUND WHEREVER HE SHAPED IT (owner RULINGS
    2026-12-25a; the airside is ours, ``planar/author_pads``), with the outlines of
    his standing objects alone.  A model with most of one of ``faces`` in its outline
    (:func:`derived <auto_patch_v2.airport.authored_links.derived>`: his terrace
    models) is none; nor is an outline ``aside``:
    pavement furniture (:func:`outline_rises`: kerbs, slabs), a car, a fence or a
    free wall (``airport/authored_links``).  A file that states no outlines is as it
    is.  An EMPTY list says he stands no model at a height (MEASURED: LPPT, KPDX and
    KSLC): all of them ride on the ground they are given, so there is no complex of his
    and the ground is ours, and the line says so."""
    if ground.outlines is None:
        return ground, ""
    tree = shapely.STRtree(faces)
    keep = [k for k, o in enumerate(ground.outlines) if k not in aside and not any(
        2.0 * o.intersection(faces[int(i)]).area > faces[int(i)].area
        for i in tree.query(o, predicate="intersects"))]
    out_of = sum(k in aside for k in range(len(ground.outlines)))
    shapes, his = ground.shapes, {s.n: s.polygon.area for s in ground.ground()}
    area = sum(his.values())
    if his and not keep:
        at_height = sum(d.msl_rows for d in ground.objects.values())
        line = (f"WARNING authored_ground_all_ours: none of his {area:.0f} m2 of ground is "
                f"kept, {len(ground.outlines)} model(s) outlined and {at_height} row(s) at a "
                f"height of their own: his objects stand on our ground")
        shapes = tuple(s for s in shapes if s.n not in his)
    else:
        line = (f"{area:.0f} m2 of his ground, {len(keep)} standing object(s); {len(faces)} "
                f"face(s) of terrace models shape nothing; "
                f"{len(ground.outlines) - len(keep) - out_of} model(s) the pack draws as ground "
                f"and {out_of} outline(s) of pavement furniture, cars, fences and free walls are "
                f"no standing object")
    return _dc.replace(
        ground, shapes=shapes, outlines=tuple(ground.outlines[k] for k in keep),
        outline_rows=tuple(ground.outline_rows[k] for k in keep) if ground.outline_rows else ()
    ), line


def cut_to_objects(ground: Ground, which: _t.Container[int], reach: float, step: float,
                   field: _t.Container[int] = ()) -> Ground:
    """``ground`` with each piece of ``which`` only at his standing objects and
    ``reach`` round them: a plain several complexes stand on is none of theirs (owner
    RULINGS 2026-12-24c).  Where the cut crosses it its new points carry his own
    heights, ``step`` apart.  The one it was given where nothing of them is at one; a piece
    of his airfield (``field``) at no object is ours."""
    tree = shapely.STRtree(ground.outlines or ())
    n, out, cut = max((s.n for s in ground.shapes), default=-1), [], False
    for s in ground.shapes:
        near = tree.query(s.polygon, "dwithin", distance=reach) if s.n in which else ()
        if not len(near):
            cut |= s.n in field
            out += [s] if s.n not in field else []
            continue
        cut = True
        for k, q in enumerate(hole_free_parts(s.polygon.intersection(shapely.union_all(
                [ground.outlines[i] for i in near]).buffer(reach, quad_segs=4)), _SPECK_M2)):
            xy = shapely.get_coordinates(shapely.segmentize(q.exterior, step))[:-1]
            n += bool(k)
            out.append(_dc.replace(s, n=n if k else s.n, pts=tuple(map(tuple, xy.tolist())),
                                   z=tuple(s.at(xy).tolist())))
    return _dc.replace(ground, shapes=tuple(out)) if cut else ground


def walled(ground: Ground, models: "Models | None", survey, law) -> Ground:
    """``ground`` with the walls he built where ours lies outside his shape
    (owner RULINGS 2026-12-22e, 22b; :meth:`Ground.rim`), in the file's own
    form: a line at the wall's top with its foot and the side it is low on.
    An edge he blends over a bank's width or more is a bank as wide as that
    (``planar/pit_bank``) and no wall, however steep, but where a wall of his
    ``models`` holds half the drop (owner RULINGS 2026-12-25a; MEASURED KMRY
    36.58676,-121.85042: a blend of 5 m drawn as a cliff of 8 m behind a fence)."""
    ob = law.tables.structures.tunnel.object
    narrow = float(law.tables.emit.design.bank_min_width_m)
    stated = shapely.union_all([s.line for s in ground.of("wall")])
    faces = models.walls(((p.dsf, r, p.z) for p in ground.placed for r in p.rows),
                         float(law.tables.structures.outline_groups.wall_min_h_m)
                         ) if models is not None else np.zeros((0, 6))
    held = shapely.STRtree(shapely.linestrings(faces[:, :4].reshape(-1, 2, 2)))
    n = max((s.n for s in ground.shapes), default=-1)
    new = []
    for pieces in ground.drawn().values():
        e = ground.rim(pieces, survey, law)
        mid = shapely.points(e.ends.mean(axis=1))
        on = e.wall & (e.who == 0) & ~shapely.dwithin(stated, mid, 0.1)
        if (pieces[0].blend_m or 0.0) >= narrow:
            low = e.his + np.minimum(e.rise, 0.0)
            i, k = held.query(mid, "dwithin", distance=float(ob.wall_face_max_thickness_m))
            up = np.minimum(faces[k, 5], (low + abs(e.rise))[i]) - np.maximum(faces[k, 4], low[i])
            by = np.zeros(len(mid), bool)
            by[i[up >= 0.5 * abs(e.rise[i])]] = True
            on &= by
        side = np.where(on, np.sign(e.rise), 0.0)
        for i, j in _runs(side, e.ends):
            pts = np.r_[e.ends[i:j + 1, 0], e.ends[j:j + 1, 1]]
            near = np.r_[i:j + 1, j]
            his, far = e.his[near], e.his[near] + e.rise[near]
            d = e.ends[i, 1] - e.ends[i, 0]
            left = float(d[0] * e.out[i, 1] - d[1] * e.out[i, 0]) > 0.0     # (outside)
            n += 1
            up = side[i] > 0.0
            new.append(Shape("wall", pieces[0].structure, n, tuple(map(tuple, pts.tolist())),
                             tuple((far if up else his).tolist()),
                             tuple((his if up else far).tolist()),
                             low="left" if left != up else "right"))
    return _dc.replace(ground, shapes=(*ground.shapes, *new))


def outlined(ground: Ground, models: "Models") -> Ground:
    """``ground`` with an outline for every model the pack stands at a height of
    its own on his ground and the file states none for: its own plan (MEASURED
    KMRY: 67 of them, the brick walls that hold the hill back from his front
    road among them; the level at their feet was dropped and 4.3 m of ours lay
    over it).  A file that states no outlines is as it is."""
    if ground.outlines is None:
        return ground
    has = {(name, r) for name, rows in ground.outline_rows for r in rows}
    own = []
    for name in sorted(ground.objects):
        alone: dict[tuple, list[int]] = {}      # (the converter split a model's file)
        others = ground.objects[name].unread
        for r, t in models.rows(name).items():
            if (t[0] == KIND_MSL or ground.patch) and r not in others and (name, r) not in has:
                alone.setdefault(tuple(t[2:]), []).append(r)
        own += [(name, tuple(rows)) for rows in alone.values()]
    # (the plan of one that is nowhere near his ground is never joined: MEASURED KDFW, 3,298
    # models of two million triangles, and none of them near it)
    models.read(own)
    own = [of for of in own if models.near(*of)]
    new = [(p, of) for p, of in zip(models.plans(own), own, strict=True)
           if not p.is_empty and np.isfinite(models.his(shapely.get_coordinates(p))).any()]
    return _dc.replace(ground, outlines=(*ground.outlines, *(p for p, _r in new)),
                       outline_rows=(*ground.outline_rows, *(r for _p, r in new)))


def stood_on(ground: Ground, models: "Models", survey, ways: _t.Iterable, law
             ) -> tuple[Ground, str]:
    """``(ground, its log line)``: the outlines cut to where the object STANDS on
    his ground (owner RULINGS 2026-12-22e, 23g).  A deck on columns that go down
    to the surveyed ground, a storey or more under his, needs none of his under
    it: the survey is its ground.  What lies on his ground, or would hang over the
    survey with no column down to it, keeps his; so does a roof, and a wall that
    goes down (no column: ``support_max_extent_m``) is a building's.  The survey
    is read at his level: by the middle of their differences where a taxi line of
    ``ways`` runs on his ground; with no such place nothing is cut.
    MEASURED KPHX (33.43520,-112.03460): one flat sheet 8 m over the survey, under
    a train on columns that crosses a street there.  Asked only where a
    plain is nobody's (:func:`cut_to_objects`): a complex keeps its ground whole."""
    build = law.tables.structures.building_pad
    storey = float(build.low_level_min_step_m)
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    span = math.ceil(float(build.support_max_extent_m) / _CELL_M) + 1
    outlines = list(ground.outlines or ())
    at = shapely.get_coordinates(shapely.segmentize(list(ways), 10.0 * _CELL_M))
    off = models.his(at) - np.asarray(survey.z_many(*at.T), float)
    if not np.isfinite(off).any():
        return ground, ""
    off, lost, n = float(np.nanmedian(off)), 0.0, 0
    models.read(ground.outline_rows)

    def place_of(name: str, r: int) -> tuple:
        t = models.rows(name)[r]
        return t[0], *t[2:]
    whole: dict[str, dict[tuple, list[int]]] = {}
    for name in ground.objects:
        whole[name] = {}
        for r in models.rows(name):
            whole[name].setdefault(place_of(name, r), []).append(r)
    for k, (o, (name, rows)) in enumerate(zip(outlines, ground.outline_rows, strict=True)):
        if o.is_empty:
            continue
        # (a model is all the rows at one place: the converter split its file)
        v = [models.faces(name, r) for key in {place_of(name, r) for r in rows}
             for r in whole[name][key]]
        p = np.concatenate([np.zeros((0, 3)), *(q for q, _f in v)])
        at = shapely.get_coordinates(o.segmentize(STEP_M))
        ground_z = np.asarray(survey.z_many(*at.T), float) + off
        if not len(p) or not (models.his(at) - ground_z >= storey).any():
            continue
        # (does any corner of it come down to the survey under his ground?)
        p = p[p[:, 2] <= np.nanmax(ground_z) + level]
        real = np.asarray(survey.z_many(*p[:, :2].T), float) + off
        if not ((p[:, 2] <= real + level) & (models.his(p[:, :2]) - real >= storey)).any():
            continue
        t = np.concatenate([q[f] for q, f in v])
        room = shapely.box(*o.bounds)
        t = t[shapely.intersects(shapely.box(*t[..., :2].min(1).T, *t[..., :2].max(1).T), room)]
        # (its edges, then the middle of every cell under a face)
        a, d = t.reshape(-1, 3), (np.roll(t, -1, axis=1) - t).reshape(-1, 3)
        m = np.ceil(np.hypot(*d[:, :2].T) / _CELL_M).astype(int) + 1
        u = (np.arange(m.sum()) - np.repeat(np.cumsum(m) - m, m)) / np.repeat(
            np.maximum(m - 1, 1), m)
        p = np.concatenate([a, np.repeat(a, m, axis=0) + u[:, None] * np.repeat(d, m, axis=0)])
        corner = np.floor(np.array(o.bounds[:2]) / _CELL_M).astype(int) - 1
        low = np.full(np.ceil(np.array(o.bounds[2:]) / _CELL_M).astype(int) - corner + 2, np.inf)
        cell = np.floor(p[:, :2] / _CELL_M).astype(int) - corner
        ok = ((cell >= 0) & (cell < low.shape)).all(axis=1)
        np.minimum.at(low, tuple(cell[ok].T), p[ok, 2])
        mid = np.argwhere(np.ones(low.shape, bool))
        low = np.fmin(low, -_tops(t * [1.0, 1.0, -1.0], (mid + corner + 0.5) * _CELL_M).reshape(
            low.shape))
        low[~shapely.contains_xy(o.buffer(_CELL_M), *((mid + corner + 0.5) * _CELL_M).T).reshape(
            low.shape)] = np.inf
        on = np.argwhere(np.isfinite(low))
        if not len(on):
            continue
        xy = (on + corner + 0.5) * _CELL_M
        his, real = models.his(xy), np.asarray(survey.z_many(*xy.T), float) + off
        z, deep = low[tuple(on.T)], his - real >= storey
        down, over = np.zeros(low.shape, bool), np.zeros(low.shape, bool)
        down[tuple(on.T)] = deep & (z <= real + level)
        over[tuple(on.T)] = deep & (z > his + level)
        lab, _n = ndimage.label(down, np.ones((3, 3)))
        for i, box in enumerate(ndimage.find_objects(lab), 1):
            if max(q.stop - q.start for q in box) > span:
                down[lab == i] = False
        lab, _n = ndimage.label(down | over, np.ones((3, 3)))
        clear = np.isin(lab, np.unique(lab[down])) & (lab > 0)
        if not clear.any():
            continue
        # (a gap in the model is of what lies nearest to it)
        i, j = ndimage.distance_transform_edt(~np.isfinite(low), return_distances=False,
                                              return_indices=True)
        clear = clear[i, j]
        lo = (np.argwhere(clear) + corner) * _CELL_M
        got = o.difference(shapely.union_all(shapely.box(*lo.T, *(lo + _CELL_M).T)))
        lost, n = lost + o.area - got.area, n + 1
        outlines[k] = shapely.MultiPolygon(hole_free_parts(got, _SPECK_M2))
    return _dc.replace(ground, outlines=tuple(outlines)), (
        f"authored_deck_on_columns: {n} object(s) stand on columns down to the survey over "
        f"{lost:.0f} m2 of his ground, which is ours there" if n else "")


def outline_rises(ground: Ground, models: "Models") -> np.ndarray:
    """Per outline of ``ground``, how far its model rises over his ground
    within it (m): its solid faces drawn over the terrain, placed by its rows,
    less his pads' and floors' heights under them.  What lies below his ground
    (a skirt into the slope) is not its height.  ``inf``: an outline none of
    whose model stands over his ground, or whose model cannot be read."""
    models.read(ground.outline_rows)
    placed: dict[tuple, np.ndarray] = {}
    out = np.full(len(ground.outlines or ()), np.inf)
    for k, (o, (name, rows)) in enumerate(zip(ground.outlines or (), ground.outline_rows,
                                              strict=True)):
        if (name, rows) not in placed:
            placed[(name, rows)] = np.concatenate([
                np.zeros((0, 3)), *(models.points(name, r) for r in rows)])
        p, room = placed[(name, rows)], o.buffer(NEAR_M)
        x0, y0, x1, y1 = room.bounds
        p = p[(p[:, 0] >= x0) & (p[:, 0] <= x1) & (p[:, 1] >= y0) & (p[:, 1] <= y1)]
        p = p[shapely.contains_xy(room, p[:, 0], p[:, 1])]
        r = p[:, 2] - models.his(p[:, :2])
        if np.isfinite(r).any():
            out[k] = float(np.nanmax(r))
    return out


class Models:
    """The pack's models as its pristine DSF dumps ``texts`` (by the file's DSF
    name) place them on ``ground``: each file read once."""

    def __init__(self, ground: Ground, pack_root: str, texts: _t.Mapping[str, str], to_xy):
        self._root, self._texts, self._to_xy = pack_root, texts, to_xy
        self._set(ground)
        self._file = ground.file
        self._dumps: dict[str, tuple] = {}
        self._files: dict[str, "tuple | None"] = {}
        self._upright: dict[str, np.ndarray] = {}
        self._plans: dict[str, _t.Any] = {}         # (of a file's solid faces)

    def _set(self, ground: Ground) -> None:
        self._own = [s for s in ground.ground() if not s.derived]
        self._tree = shapely.STRtree([s.polygon for s in self._own])

    def on(self, ground: Ground) -> "Models":
        """The same models on another ``ground``: what was read of their files is theirs too."""
        new = copy.copy(self)
        new._set(ground)
        return new

    def his(self, xy: np.ndarray) -> np.ndarray:
        """His ground at ``xy`` (nan: none), the highest where two lie."""
        z = np.full(len(xy), np.nan)
        at, on = self._tree.query(shapely.points(xy), predicate="intersects")
        for k in np.unique(on):
            i = at[on == k]
            z[i] = np.fmax(z[i], self._own[int(k)].at(xy[i]))
        return z

    def near(self, dsf: str, rows: _t.Iterable[int]) -> bool:
        """Does the box round the model of ``rows``, and round a plan of it
        (:func:`_file_plan`), meet that of any of his ground?"""
        p = np.concatenate([self.points(dsf, r) for r in rows])[:, :2]
        room = _MITRE * STEP_M
        return len(p) > 0 and len(self._tree.query(
            shapely.box(*(p.min(0) - room), *(p.max(0) + room)))) > 0

    def read(self, of: _t.Iterable[tuple[str, tuple[int, ...]]], fn: "_t.Callable | None" = None,
             into: "dict | None" = None) -> None:
        """``fn`` of the files that ``(DSF, rows)`` place (their solid faces), in the
        pool, those ``into`` does not hold yet."""
        fn, into = fn or _solid, self._files if into is None else into
        files = sorted({self._dump(dsf)[0][int(t[1])] for dsf, rows in of for r in rows
                        for t in [self.rows(dsf).get(r)] if t is not None} - into.keys())
        into.update(zip(files, map_files(fn, [self._file(self._root, f) for f in files],
            what="authored ground: what his shapes are"), strict=True))

    def rows(self, dsf: str) -> dict[int, list]:
        """The placement rows of ``dsf``, by number."""
        return self._dump(dsf)[1]

    def _dump(self, dsf: str) -> tuple:
        if dsf not in self._dumps:
            lines = self._texts.get(dsf, "").splitlines()
            self._dumps[dsf] = ([ln.split(None, 1)[1].strip() for ln in lines
                                 if ln.startswith("OBJECT_DEF ")],
                                {i: t for i, _l, t in placement_rows(lines)})
        return self._dumps[dsf]

    def _at(self, dsf: str, row: int) -> "tuple | None":
        """``(file, east, north, heading, row)`` of a placement whose model can
        be read."""
        defs, at_row = self._dump(dsf)
        t = at_row.get(row)
        if t is None:
            return None
        obj = defs[int(t[1])]
        if obj not in self._files:
            self._files[obj] = _solid(None, self._file(self._root, obj))
        if self._files[obj] is None:
            return None
        return obj, anchor_at(self._to_xy, float(t[3]), float(t[2])), float(
            t[4 if t[0] == KIND_ON_GROUND else 5]), t

    def points(self, dsf: str, row: int) -> np.ndarray:
        """The corners ``(east, north, up)`` of a row's solid faces."""
        v, f = self.faces(dsf, row)
        used = np.zeros(len(v), bool)
        used[f] = True
        return v[used]

    def faces(self, dsf: str, row: int, zero: "float | None" = None
              ) -> tuple[np.ndarray, np.ndarray]:
        """``(corners, triangles)`` of a row's solid faces as it is placed, its
        model's zero at ``zero`` where that was found."""
        got = self._at(dsf, row)
        if got is None:
            return np.zeros((0, 3)), np.zeros((0, 3), int)
        obj, xy, heading, t = got
        v, f, _hard = self._files[obj]
        base = 0.0 if t[0] == KIND_ON_GROUND else float(t[4])
        if t[0] != KIND_MSL:
            base += self.his(np.array([xy]))[0]
        base = base if zero is None else zero
        e, n = place(xy, heading, v[:, 0], v[:, 2])
        return np.c_[e, n, base + v[:, 1]], f

    def plans(self, of: _t.Sequence[tuple[str, tuple[int, ...]]]) -> list:
        """Per ``(DSF, rows)`` the plan of the rows' solid faces, a wall's its
        thickness; on threads (GEOS runs outside the interpreter's lock)."""
        self.read(of, _file_plan, self._plans)
        plans = self._plans
        placed = [[got for got in (self._at(dsf, r) for r in rows) if got] for dsf, rows in of]
        with ThreadPoolExecutor(_PLAN_THREADS) as pool:
            return list(pool.map(lambda at: shapely.union_all([shapely.transform(
                plans[obj], lambda q, xy=xy, h=heading: np.c_[place(xy, h, q[:, 0], q[:, 1])])
                for obj, xy, heading, _t0 in at]), placed))

    def walls(self, of: _t.Iterable[tuple[str, int, float]], tall: float) -> np.ndarray:
        """``(n, 6)``: the upright solid faces, ``tall`` or more, of the rows ``of``
        (its DSF, its number, the height of its model's zero): the two ends of
        each in plan, its lowest and its highest point."""
        out = [np.zeros((0, 6))]
        for dsf, row, zero in of:
            got = self._at(dsf, row)
            if got is None:
                continue
            obj, xy, heading, _t0 = got
            if obj not in self._upright:
                self._upright[obj] = _upright(*self._files[obj][:2])
            q = self._upright[obj]
            q = q[q[:, 5] - q[:, 4] >= tall]
            if len(q):
                (a, b), (c, d) = (place(xy, heading, q[:, k], q[:, k + 1]) for k in (0, 2))
                # (a needle's two ends are one point once placed: no wall)
                wide = (a != c) | (b != d)
                out.append(np.c_[a, b, c, d, zero + q[:, 4:]][wide])
        return np.concatenate(out)

    def driven(self, dsf: str, rows: _t.Sequence[int], drawn: bool = False) -> np.ndarray:
        """``(n, 3, 3)``: the faces of the model placed by ``rows`` its author
        made hard to drive on (``drawn``: all of them) and that lie flat, at heights
        over its zero."""
        out = [np.zeros((0, 3, 3))]
        for obj, xy, heading, _t0 in filter(None, (self._at(dsf, r) for r in rows)):
            v, f, hard = self._files[obj]
            q = v[f if drawn else hard]
            e, n = place(xy, heading, q[:, :, 0].ravel(), q[:, :, 2].ravel())
            q = np.c_[e, n, q[:, :, 1].ravel()].reshape(-1, 3, 3)
            up = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])
            out.append(q[np.abs(up[:, 2]) > _FLAT * np.linalg.norm(up, axis=1)])
        return np.concatenate(out)


def with_walls(ground: Ground, models: "Models", law) -> tuple[Ground, str]:
    """``(ground, its log line)`` with the upright faces of his models that stand where a
    level of the ground ends (:attr:`Ground.walls`): what a step between two levels is
    drawn at (``emit/wall_rim_out``).  ``stood`` holds the models that are one straight
    wall as a whole; MEASURED KPHX: 95 % of the ground drawn in front of a wall we had no
    record of stood at a face inside a terminal, a garage or a bridge."""
    steep = float(law.tables.structures.walled_plate.wall_normal_y_max)
    reach = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    # (edge by edge: a height map's thousand pieces have a hundred points each)
    xy, of = shapely.get_coordinates(shapely.get_parts(shapely.segmentize([
        s.polygon.boundary for s in ground.ground()], 10.0 * reach)), return_index=True)
    edges = shapely.STRtree(shapely.linestrings(np.stack([xy[:-1], xy[1:]], axis=1)[
        of[:-1] == of[1:]]))
    models.read((p.dsf, p.rows) for p in ground.placed)
    tris, who = [np.zeros((0, 3, 3))], [np.zeros(0, int)]
    for p in ground.placed:
        for row in p.rows:
            v, f = models.faces(p.dsf, row, p.z)
            t = v[f]
            up = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            t = t[(np.abs(up[:, 2]) < steep * np.linalg.norm(up, axis=1))
                  & (np.ptp(t[..., 2], axis=1) > STEP_RISE_M)]
            if not len(t) or not len(edges.query(shapely.box(
                    *t[..., :2].min((0, 1)), *t[..., :2].max((0, 1))), "dwithin", distance=reach)):
                continue
            box = shapely.box(*t[..., :2].min(1).T, *t[..., :2].max(1).T)
            t = t[np.unique(edges.query(box, "dwithin", distance=reach)[0])]
            tris.append(t)
            who.append(ground.parts_of(p.group, t[..., :2].mean(axis=1)))
    got = np.concatenate(tris).astype(np.float32), np.concatenate(who)
    return _dc.replace(ground, walls=got), (
        f"{len(got[0])} upright faces of {len(tris) - 1} model(s) stand where a level of the "
        "ground ends")


def deck_ends(models: "Models", routes: _t.Iterable, law) -> _t.Callable:
    """Of a model ``(DSF, rows, its place, its size)``: per end of the decks he
    made hard to drive on that a line of ``routes`` runs over from one side to
    another, ``(its lower side, points along the whole edge, the deck's heights
    there over the model's zero, the deck's outline)``."""
    routes = shapely.MultiLineString(list(routes))
    shapely.prepare(routes)

    def ends(dsf: str, rows: _t.Sequence[int], xy, size: float) -> list:
        return _deck_ends(models.driven(dsf, rows), routes, law, leans=True) if routes.dwithin(
            shapely.Point(xy), size) else []
    return ends


def road_bridges(osm_ways) -> list:
    """The lines of the mapped road bridges."""
    return [ln for _w, ln in bridge_lines(
        osm_ways, lambda tags: "highway" in tags and is_bridge_way(tags))]


def road_ends(models: "Models", osm_ways, law) -> _t.Callable:
    """:func:`deck_ends` of a model a mapped ROAD BRIDGE lies on: its line, with the
    roads that go on from its two ends.  Any other road there runs under it
    (MEASURED KDFW: 75 false ends along the sides of bridges).  A model with nothing
    hard under that line has a deck there where one of its surfaces ends where the
    bridge does (MEASURED KPHX 33.434638,-112.006162: a slab over a garage's ramp; the
    garages' own floors run on past the line), and where one carries most of it an end at
    each side a road goes on from (33.436079,-112.008003: a deck out of a terminal, mapped
    to the middle of the road it ends on, 6.6 m further; never where another bridge does:
    33.435878,-111.993806, a viaduct 4 m over his roads).
    A model that is a BRIDGE ALONE has its ends in its own deck (:func:`_own_ends`), the
    map only says that it is one."""
    spans = road_bridges(osm_ways)
    on = [ln for _w, ln in road_ways(osm_ways)]
    at, tree = shapely.STRtree(spans), shapely.STRtree([ln.boundary for ln in on])
    roads = shapely.STRtree(on)
    thick = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    rails = shapely.STRtree([ln for _w, ln in bridge_lines(
        osm_ways, lambda tags: "railway" in tags and is_bridge_way(tags))])

    # (kept: his height of a model, that height read again and the ends of its deck all ask)
    @functools.cache
    def of(dsf: str, rows: tuple[int, ...], xy, size: float) -> list:
        near, under, track = ([tree.geometries[i] for i in tree.query(
            shapely.Point(xy), "dwithin", distance=size)] for tree in (at, roads, rails))
        t = models.driven(dsf, rows) if near or under else ()
        own = _own_ends(
            models.driven(dsf, rows, drawn=True), near, under, track, law) if len(t) else []
        if own or not near:
            return own
        plans = shapely.STRtree(shapely.polygons(t[:, :, :2])) if len(t) else None
        over = [ln for ln in near if plans and len(plans.query(ln, "intersects"))]

        out = _deck_ends(t, shapely.MultiLineString([*over, *(on[i] for i in np.unique(
            tree.query([ln.boundary for ln in over], "dwithin", distance=STEP_M)[1]))]),
            law) if over else []
        # (a bridge that comes back to where it began has no ends: MEASURED KSEA)
        rest = [ln for ln in near if not ln.is_closed and not any(ln is q for q in over)]
        t = models.driven(dsf, rows, drawn=True) if rest else ()
        plans = shapely.STRtree(shapely.polygons(t[:, :, :2])) if len(t) else None
        for ln in rest if plans else ():
            decks: dict[tuple, list] = {}
            for e in _deck_ends(t[np.sort(plans.query(ln, "intersects"))],
                                shapely.LineString(prolonged(ln.coords, thick)), law, 1):
                decks.setdefault(e[3], []).append(e)
            a, b = shapely.get_parts(ln.boundary)
            for ring, got in decks.items():
                edges, deck = [shapely.LineString(e[1]) for e in got], shapely.Polygon(ring)
                if len(edges) != 2 or not any(a.dwithin(p, thick) and b.dwithin(q, thick)
                                              for p, q in (edges, edges[::-1])):
                    most = 2.0 * ln.intersection(deck).length > ln.length
                    tips = [q for q in (a, b) if most and not q.intersects(deck)
                            and len(roads.query(q, "dwithin", distance=STEP_M))]
                    got = [e for e, edge in zip(got, edges, strict=True) if any(shapely.LineString(
                        [q, deck.centroid]).intersects(edge) for q in tips)]
                # (one deck once: the map may hold its way twice)
                if ring not in {e[3] for e in out}:
                    out += got
        return out
    return lambda dsf, rows, xy, size: of(dsf, tuple(rows), tuple(xy), size)


def of_bridges(models: "Models", ends: _t.Callable, law) -> _t.Callable:
    """The ``ends`` (:func:`road_ends`) of the models that are bridges: one with a roof or a
    floor a storey over its road is a building drawn as one with the road to it, and stands
    by itself (MEASURED KPHX 33.437129,-112.013832: a garage of 4 ha stood on the ends of
    its 400 m2 of ramps)."""
    def of(dsf: str, rows: _t.Sequence[int], xy, size: float) -> list:
        if not (got := ends(dsf, rows, xy, size)):
            return got
        t, hard = models.driven(dsf, rows, drawn=True), models.driven(dsf, rows)
        # (a deck climbs to its middle: what stands over it is over it there)
        top = _tops(hard, t.mean(1)[:, :2]) if len(hard) else max(
            float(z.max()) for _low, _xy, z, _ring in got)
        return [] if (t[:, :, 2].min(1) > top + storey_m(law)).any() else got
    return of


def _deck_ends(t: np.ndarray, routes, law, least: int = 2, leans: bool = False
               ) -> list[tuple[str, np.ndarray, np.ndarray, tuple]]:
    """:func:`deck_ends` of the faces ``t`` (:meth:`Models.driven`), of a deck with
    ``least`` of them; ``leans``: one may fall off sideways from the way over it
    (MEASURED CYYZ 43.666851,-79.624777: 1 m over the 67 m of a taxiway's width; of
    1,200 m2 of deck a wedge of 400 was found, and the rest made pads over the road)."""
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    thick = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    plans, out = shapely.polygons(t[:, :, :2]), []
    on = shapely.intersects(routes, plans)
    if not on.any():
        return out
    # (what stands on the deck, a kerb or a rail, is not the way over it)
    way = shapely.get_coordinates(shapely.segmentize(routes.intersection(
        shapely.box(*shapely.total_bounds(plans[on]))), step))
    z, top = _top_faces(t, way)
    way, z, top = (q[np.isfinite(z)] for q in (way, z, top))
    if not len(way):
        return out
    # (corner by corner: a deck's long faces slope.  MEASURED KDFW 32.873452,-97.041172:
    # of 110 m of deck only the 3 m slabs at its two ends were found)
    near = cKDTree(way).query(t[:, :, :2].reshape(-1, 2))[1].reshape(-1, 3)
    off = np.abs(t[:, :, 2] - z[near])
    if leans:
        q = t[top[near]]                        # (the face under the way there, run on)
        n = np.cross(q[:, :, 1] - q[:, :, 0], q[:, :, 2] - q[:, :, 0])
        own = q[:, :, 0, 2] - ((t[:, :, :2] - q[:, :, 0, :2]) * n[:, :, :2]).sum(2) / n[:, :, 2]
        off = np.minimum(off, np.abs(t[:, :, 2] - own))
    t = t[(off <= level).all(axis=1)]
    for q in _outlined(t, thick):
        ring = shapely.get_coordinates(q.exterior.simplify(2.0 * STEP_M))
        met = shapely.get_coordinates(routes.intersection(shapely.LineString(ring)))
        ends = {tuple(map(tuple, end_edge(ring, [c]))) for c in met.tolist()}
        for e in sorted(ends) if len(ends) >= least else ():
            xy = shapely.get_coordinates(shapely.segmentize(shapely.LineString(e), step))
            out.append(("left" if shapely.Polygon(ring).exterior.is_ccw else "right", xy,
                        _driven_on(xy, _tops(t, xy, NEAR_M), met), tuple(map(tuple, ring[:-1]))))
    return out


def _outlined(t: np.ndarray, thick: float) -> list:
    """The parts of the plan of the faces ``t``, each its outline alone, less the rails and
    walls that run on past it."""
    plan = shapely.union_all(shapely.buffer(shapely.polygons(t[:, :, :2]), STEP_M,
                                            join_style="mitre"))
    return polygon_parts_with_area(shapely.union_all([shapely.Polygon(
        q.exterior) for q in polygon_parts_with_area(plan)]).buffer(
            -STEP_M - 0.5 * thick, join_style="mitre").buffer(0.5 * thick, join_style="mitre"))


def _own_ends(t: np.ndarray, spans: _t.Sequence, under: _t.Sequence, rails: _t.Sequence, law
              ) -> list[tuple[str, np.ndarray, np.ndarray, tuple]]:
    """:func:`deck_ends` of a model that is a bridge alone, by its own deck: the sides its
    outline (of all it draws flat, ``t``) is longer behind than they are wide, between two
    corners that stand out (``[]``: no such model; decks that go round a hole are a net of
    roads).  That it is a bridge the map says: one of the mapped ``spans`` lies on it, or a
    road (``under``) runs below it from side to side and none of the ``rails`` along it.
    MEASURED KPHX: no way is mapped over
    33.436166,-111.983526, and the one over 33.437226,-111.984596 ends 50 m short of the
    deck."""
    obj = law.tables.structures.tunnel.object
    thick, step = float(obj.wall_face_max_thickness_m), float(obj.wall_sample_m)
    if any(shapely.Polygon(h).buffer(-thick).area for q in polygon_parts_with_area(
            plan_of(t)) for h in q.interiors):
        return []
    plans, out = _outlined(t, thick), []
    mapped, track = bridge_plans(plans, spans), bridge_plans(plans, rails)
    for k, q in enumerate(plans):
        q = shapely.orient_polygons(q.simplify(0.5 * thick))
        ring, lines = shapely.get_coordinates(q.exterior)[:-1], []
        sides = [end_edge(ring, [tuple(0.5 * (a + b))]) for a, b in itertools.pairwise(
            [*ring, ring[0]])]
        # (of two that share a piece of the outline the narrower)
        for e in sorted((e for e in sides if len(e) > 1), key=lambda e: math.dist(e[0], e[-1])):
            ln = shapely.LineString(e)
            if all(ln.intersection(o).length < STEP_M for o in lines) and _stands_out(
                    ring, e, q, thick):
                lines.append(ln)
        met = [shapely.get_parts(ln.intersection(q.exterior)) for ln in under
               if ln.intersects(q)] if k not in mapped | track else []
        if len(lines) < 2 or k not in mapped and not any(len(c) > 1 and not any(
                ln.dwithin(p, thick) for p in c for ln in lines) for c in met):
            continue
        for e in lines:
            xy = shapely.get_coordinates(shapely.segmentize(e, step))
            out.append(("left", xy, _driven_on(xy, _tops(t, xy, thick), xy[len(xy) // 2:][:1]),
                        tuple(map(tuple, ring))))
    return out


def _stands_out(ring: np.ndarray, edge: _t.Sequence, deck, thick: float) -> bool:
    """Is the side ``edge`` of the outline ``ring`` (to the left: the ``deck``) an end of it
    (:func:`_own_ends`)?  How far the deck runs back is measured along its two sides."""
    i, j = (int(np.hypot(*(ring - p).T).argmin()) for p in (edge[0], edge[-1]))
    n, a, b = len(ring), ring[i], ring[j]
    back = [ring[i - 1] - a, ring[(j + 1) % n] - b]
    wide, across = float(np.hypot(*(b - a))), b - a
    if wide <= thick or any(across[0] * v[1] - across[1] * v[0] <= 0.0 for v in back) or (
            ring[(i + 1) % n] - a) @ across <= 0.0:
        return False
    way = sum(v / np.hypot(*v) for v in back)
    way = way / np.hypot(*way) * math.hypot(*np.ptp(ring, axis=0))
    far = [shapely.LineString([p, p + way]).intersection(deck.buffer(STEP_M)) for p in (
        a + f * across for f in (0.25, 0.5, 0.75))]
    return max(shapely.get_parts(g)[0].length for g in far) > wide


def _landed(got: list, zero: float, drawn: Ground, dem, law,
            onward: _t.Callable = lambda *_end: None,
            last: _t.Callable = lambda *_end: False) -> list:
    """Those of the ends ``got`` (:func:`road_ends`) of one deck, its model's zero at
    ``zero``, that come down to the ground: on his (``drawn``) at the deck's height,
    or, where he drew none, as far off the survey as one that does (none comes down
    on his: as far as each other, less than a storey).  Where the bridge itself
    ends (``last``: its lower side, points) the survey may be off by up to a storey
    more: the road climbs or falls to it there, where a viaduct's next piece would go on
    at the deck's height.  On both
    sides of its middle, else none: a viaduct's end in the air is no end (MEASURED
    KDFW: 39 of the terminals' roads, 5 to 8 m up).  One whose road goes ``onward``
    to his ground at the deck's height is on it whatever the other does
    (:func:`road_onward`)."""
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    his = [drawn.height(xy) - zero - z for _low, xy, z, _ring in got]
    his = [float(np.nanmedian(h)) if np.isfinite(h).mean() > 0.5 else math.nan for h in his]
    ours = [float(np.median(dem.z_many(*xy.T) - z)) for _low, xy, z, _ring in got]
    on = [z for h, z in zip(his, ours, strict=True) if abs(h) <= level]
    storey = storey_m(law)
    # (his ground a storey under a deck is what the bridge passes over)
    if ours and all(math.isnan(h) or h < -storey for h in his) and abs(
            np.median(ours) - zero) < storey:
        his, on = [math.nan] * len(his), [float(np.median(ours))]
    out = [e for e, h, z in zip(got, his, ours, strict=True) if abs(h) <= level or (
        math.isnan(h) and min((abs(z - q) for q in on), default=math.inf) <= (
            storey if last(e[0], e[1]) else level))]
    off = [xy.mean(0) - shapely.get_coordinates(shapely.Polygon(ring).centroid)[0]
           for _low, xy, _z, ring in out]
    return out if any(a @ b < 0.0 for a in off for b in off) else [
        e for e, h in zip(got, his, strict=True) if math.isnan(h)
        and onward(e[0], e[1], zero + e[2])]


class Onward(_t.NamedTuple):
    """The way from the end of his deck to his ground (:func:`road_onward`)."""

    line: shapely.LineString
    #: how far along it the bridge ends, and his ground there: its height, itself
    tip: float
    z: float
    of: Shape


def road_onward(drawn: Ground, osm_ways, dem, law) -> _t.Callable:
    """Of a deck's end (its lower side, points, heights): the way of the mapped road its
    bridge ends on, as far as his ground at that height (:class:`Onward`; ``None``: it
    comes to none, or could leave the level and come back before it at
    ``groundside_ramp_max``: :func:`~..geom.carve_profile.merged`, the rule of
    ``planar/author_pads._landings``).  MEASURED KPHX 33.436079,-112.008003: his road
    27 m on, 0.13 m over the deck, and between them ours 1.1 to 1.5 m under it."""
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    spans = road_bridges(osm_ways)
    roads = shapely.STRtree([ln for _w, ln in road_ways(osm_ways)])
    his = [s for s in drawn.ground() if s.n not in drawn.added]
    on = shapely.STRtree([s.polygon.buffer(NEAR_M) for s in his])
    cap = groundside_ramp_max(law)

    def onward(low: str, xy, z) -> "Onward | None":
        edge, top = shapely.LineString(xy), float(np.median(z))
        for ln in (q for q in spans if q.intersects(edge)):
            tip = max(shapely.points([ln.coords[0], ln.coords[-1]]), key=lambda q: outward(
                xy, low) @ (shapely.get_coordinates(q)[0] - np.mean(xy, axis=0)))
            off = substring(ln, *(ln.project(q) for q in (ln.intersection(edge).centroid, tip)))
            for road in roads.geometries[roads.query(tip, "dwithin", distance=STEP_M)]:
                met = [(shapely.shortest_line(q, tip), his[k])
                       for k in on.query(road, "intersects")
                       for q in [road.intersection(on.geometries[k])]]
                if not met:
                    continue
                at, of = min(met, key=lambda q: q[0].length)
                way = substring(road, *(road.project(q) for q in (
                    tip, shapely.Point(at.coords[0]))))
                line = shapely.LineString([*off.coords, *way.coords[1:]])
                z_ = float(of.at(at.coords[:1])[0])
                far = np.abs(dem.z_many(*shapely.get_coordinates(line.segmentize(1.0)).T) - top)
                if abs(z_ - top) <= min(level, cap * line.length) and merged(
                        line.length, 0.0, 0.0, float(far.max()), cap):
                    return Onward(line, off.length, z_, of)
        return None
    return onward


def landed(ends: _t.Callable, drawn: Ground, osm_ways, dem, law,
           models: "Models | None" = None) -> _t.Callable:
    """Of a placed model (:class:`Placed`) the ``ends`` (:func:`road_ends`) of each
    of its decks that come down to the ground (:func:`_landed`): the bridge ends there
    where none is mapped across the far side of the landing laid at such an end.  One alone,
    over none of his ground, that ends at one of them has them all: they seat it
    (``geom/authored_ground.ground_fit``), wherever its height puts it now (MEASURED KPHX
    33.435988,-111.986669 and 33.436270,-111.978931: 5.8 m under the one end, 7 m over
    both, so they had none).  One the pack states no height for stands on the ground as
    placed, and is a road's only where a road bridge is mapped on its deck: a road below says
    as much of a railway (MEASURED KLAX 33.944346,-118.402268: 3 km of people mover on columns
    had three ends 14 to 20 m up).  No end is where the map carries the bridge on and one of
    the ``models`` its deck, at its height, its own too: what is hard to drive on stops there,
    the viaduct does not, however near the survey is (MEASURED KPHX 33.435877,-111.993804 and
    33.435547,-111.993257: Terminal 4's, 5.3 m over the roads, got two blocks of ground)."""
    onward = road_onward(drawn, osm_ways, dem, law)
    spans = shapely.STRtree(road_bridges(osm_ways))
    obj = law.tables.structures.tunnel.object
    thick, level = float(obj.wall_face_max_thickness_m), float(obj.shell_rim_ground_m)
    at_ = shapely.STRtree([shapely.Point(p.xy) for p in drawn.placed])
    far = max((p.size for p in drawn.placed), default=0.0)
    landing = float(law.tables.structures.deck_gen.end_landing_m)
    of_models = Counter(p.group for p in drawn.placed)
    free = {k for k, n in of_models.items() if n == 1} - {s.structure for s in drawn.ground()}

    def last(low: str, xy) -> bool:
        return not len(spans.query(shapely.LineString(
            xy + landing * outward(xy, low)), "intersects"))

    def joint(p, low: str, xy, z) -> bool:
        if models is None or last(low, xy):
            return False
        on, top = xy + thick * outward(xy, low), np.full(len(xy), -np.inf)
        for q in (drawn.placed[k] for k in at_.query(shapely.LineString(on), "dwithin",
                                                     distance=far)):
            if shapely.LineString(on).dwithin(shapely.Point(q.xy), q.size) and len(
                    t := models.driven(q.dsf, q.rows, drawn=True)):
                t = t[np.abs(t[:, :, 2].mean(1) + q.z - p.z - np.median(z)) < storey_m(law)]
                top = np.fmax(top, _tops(t, on) + q.z) if len(t) else top
        return 2 * np.count_nonzero(np.abs(top - p.z - z) <= level) > len(xy)

    def of(p) -> list:
        decks: dict[tuple, list] = {}
        for e in ends(p.dsf, p.rows, p.xy, p.size):
            decks.setdefault(e[3], []).append(e)
        if decks and p.how == "our ground":
            at, rings = [*map(shapely.Polygon, decks)], [*decks]
            decks = {rings[k]: decks[rings[k]] for k in sorted(bridge_plans(
                at, spans.geometries[np.unique(spans.query(at, "intersects")[1])]))}
        return [e for got in decks.values() for e in (
            got if p.group in free and len(got) > 1 and any(last(*e[:2]) for e in got) else
            [e for e in _landed(got, p.z, drawn, dem, law, onward, last)
             if not joint(p, *e[:3])])]
    return of


def _as_far_as_level(t: np.ndarray, ln, tip, law) -> "shapely.LineString | None":
    """The bridge ``ln`` from its end ``tip`` on as far as the surface of ``t`` it first runs
    on goes on without a step: the roof over the building's end of a roadway is none of it,
    and held against its height the whole deck was no way."""
    obj = law.tables.structures.tunnel.object
    ln = ln if tip.equals(shapely.Point(ln.coords[0])) else ln.reverse()
    # (its end may be mapped on the very edge of the deck)
    xy = shapely.get_coordinates(shapely.LineString(prolonged(ln.coords, float(
        obj.wall_face_max_thickness_m))).segmentize(float(obj.wall_sample_m)))
    z, far = _tops(t, xy), np.r_[0.0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
    even = np.abs(np.diff(z)) <= STEP_M + groundside_ramp_max(law) * np.diff(far)
    for run in np.split(np.arange(len(z)), np.flatnonzero(~even) + 1):
        if len(run) > 1:
            return shapely.LineString(xy[:run[-1] + 1])
    return None


def roadways(ground: Ground, models: "Models", osm_ways, dem, law) -> tuple[Ground, str]:
    """``(ground, its log line)`` with the FREE ENDS OF THE ROADWAYS JOINED TO A BUILDING
    among its :attr:`Ground.bridge_ends` (kind :data:`ROADWAY_END`; owner RULINGS
    2027-01-01a): the building keeps the height of both, and the ground comes to the end as
    to a road bridge's.  The bridge mapped there leads into the building, so one end of it
    is no end of the deck (:func:`road_ends` has none) or not on the ground (:func:`landed`
    has neither).  An end is where the deck stands out (:func:`_stands_out`) and a road goes
    on, with no standing object and no ground of his or of ours in its landing and the survey less than a storey off: a viaduct's in the air is none, nor a
    deck's between two floors of a terminal (MEASURED KPHX: five of them, 2 to 7 m over the
    pads of Terminals 3 and 4).

    They seat nothing, and come after what tells the floors of a building by the ends of a
    bridge (``airport/underside_grid.on_roads``)."""
    thick = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    landing = float(law.tables.structures.deck_gen.end_landing_m)
    spans = shapely.STRtree(road_bridges(osm_ways))
    roads = shapely.STRtree([ln for _w, ln in road_ways(osm_ways)])
    things = shapely.STRtree([*(ground.outlines or ()), *(s.polygon for s in ground.ground())])
    of_models, own = Counter(p.group for p in ground.placed), {
        s.structure for s in ground.ground()}
    have, new = [e.line for e in ground.bridge_ends], []
    n = max((s.n for s in (*ground.shapes, *ground.bridge_ends)), default=-1)

    def sill(t: np.ndarray, before, z: float):
        # (what a deck is set back on is its own model's, lower, and open to the sky)
        plans = shapely.polygons(t[:, :, :2])
        near = shapely.intersects(plans, before)
        up = t[near][:, :, 2].max(axis=1) >= z - STEP_M
        return shapely.union_all(plans[near][~up]).difference(shapely.union_all(plans[near][up]))

    def free(low: str, xy: np.ndarray, zero: np.ndarray, ring, t: np.ndarray,
             z: float) -> bool:
        edge, deck = shapely.LineString(xy), shapely.Polygon(ring).simplify(0.5 * thick)
        before = shapely.Polygon([*xy, *(xy + landing * outward(xy, low))[::-1]])
        return not any(edge.dwithin(q, thick) for q in have) and _stands_out(
            shapely.get_coordinates(shapely.orient_polygons(deck).exterior)[:-1],
            xy if low == "left" else xy[::-1], deck, thick) and (
            2.0 * shapely.union_all(things.geometries[things.query(before, "intersects")]
                                    ).intersection(before).difference(
                sill(t, before, z)).area < before.area) and abs(
            np.median(dem.z_many(*xy.T) - zero)) < storey_m(law)

    # (one model lies on many bridges: read once for all of them)
    @functools.lru_cache(maxsize=2)
    def faces(dsf: str, rows: tuple[int, ...], drawn: bool):
        t = models.driven(dsf, rows, drawn=drawn)
        return t, shapely.STRtree(shapely.polygons(t[:, :, :2]))

    for p in ground.placed:
        if p.group < 0 or p.group in ground.bridges or (
                of_models[p.group] < 2 and p.group not in own):
            continue
        for ln in spans.geometries[spans.query(shapely.Point(p.xy), "dwithin", distance=p.size)]:
            for tip in shapely.get_parts(ln.boundary):
                on = roads.geometries[roads.query(tip, "dwithin", distance=STEP_M)]
                t, under = next(((t, k) for d in (False, True) for t, plans in [
                    faces(p.dsf, p.rows, d)] for k in [plans.query(ln, "intersects")] if len(k)),
                                ((), ())) if len(on) else ((), ())
                way = _as_far_as_level(t[under], ln, tip, law) if len(under) else None
                met = () if way is None else _deck_ends(
                    t, shapely.MultiLineString([way, *on]), law, 1)
                # (the end the road goes on from, and not the far one)
                low, xy, z, ring = min(met, key=lambda e, q=tip: q.distance(
                    shapely.LineString(e[1])), default=("", (), (), ()))
                if ring and 2.0 * tip.distance(shapely.LineString(xy)) <= ln.length and free(
                        low, xy, p.z + z, ring, t, float(np.mean(z))):
                    n += 1
                    new.append(Shape(ROADWAY_END, int(ground.parts_of(p.group, xy[:1])[0]), n,
                                     tuple(map(tuple, xy.tolist())), tuple((p.z + z).tolist()),
                                     low=low, meets="road"))
                    have.append(new[-1].line)
    return _dc.replace(ground, bridge_ends=(*ground.bridge_ends, *new)), (
        "authored_roadway_end: the ground comes to the free end of the roadway joined to a "
        "building: " + "; ".join(f"{np.mean(e.z):.2f} at {e.line.centroid.x:.0f},"
                                 f"{e.line.centroid.y:.0f}" for e in new) if new else "")


def bridged(ground: Ground, models: "Models", ends: _t.Callable, law,
            roads: _t.Callable = lambda *_model: (), osm_ways=()) -> Ground:
    """``ground`` with the ends of the bridges he drew as MODELS (contract C4;
    :attr:`Ground.bridge_ends`): the surface of a model that moves with a
    structure, made hard to drive on, that a taxi route runs over
    from one side to another (``ends``: :func:`deck_ends`).  Per side it leaves by the whole
    edge, corner to
    corner (``geom/deck_end_edge``), at the height of the surface there.  The file
    states no deck nor contact for one, so the pavement at its ends stood where
    the survey or the pad under it took it (MEASURED KPHX: 0.6 to 5.4 m off
    three taxiway bridges).
    With them the decks between them and what stands under each
    (:attr:`Ground.decks`): the ground under a bridge is cut to its supports.
    Of a model no taxi route runs over the ends its road comes to (``roads``:
    :func:`landed`; ``meets`` ``road``), with no cut: they hold
    the ground there, and the road meets them; the ground between them stays under the
    deck of one alone, as under the drivable ones of a model at a height of the file, which
    ``airport/underside_grid`` leaves out (:func:`_under_deck`; ``osm_ways``: and under
    the rest of a mapped bridge that is drivable in one part, :func:`_drawn_on`).  A road's
    bridge that its ends seat is under the survey no more: what was laid there as its
    underside (:func:`_unseated`), over half of it in its plan, goes for that
    (KPHX BridgeEast5: the pad at its end was held under the deck it no longer has)."""
    n, new, decks, driven = max((s.n for s in ground.shapes), default=-1), [], [], []
    for p in ground.placed:
        met: dict[tuple, list[Shape]] = {}
        for low, xy, z, ring in ends(p.dsf, p.rows, p.xy, p.size) if p.group >= 0 else ():
            n += 1
            new.append(Shape("bridge end", int(ground.parts_of(p.group, xy[:1])[0]), n, tuple(
                map(tuple, xy.tolist())), tuple((p.z + z).tolist()), low=low,
                cls=RAISED if p.fixed and p.how == "its ends" else ""))
            met.setdefault(ring, []).append(new[-1])
        first, rings = len(new), set()
        for low, xy, z, ring in roads(p) if p.group >= 0 and not met else ():
            n += 1
            new.append(Shape("bridge end", int(ground.parts_of(p.group, xy[:1])[0]), n, tuple(
                map(tuple, xy.tolist())), tuple((p.z + z).tolist()), low=low, meets="road"))
            rings.add(ring)
        if p.group >= 0 and not met and (p.fixed or p.how == "its ends" or len(new) > first):
            driven.append((p, new[first:], rings))
        for ring, at in met.items():
            a, b = max(itertools.combinations(at, 2),
                       key=lambda q: q[0].line.centroid.distance(q[1].line.centroid))
            decks.append(Deck((a.n, b.n), ring, _feet(
                [models.faces(p.dsf, r, p.z) for r in p.rows], ring,
                float(law.tables.structures.tunnel.object.wall_sample_m))))
    ground = _dc.replace(ground, bridge_ends=tuple(new), decks=tuple(decks))
    his = [s.polygon for s in ground.ground() if s.n not in ground.added]
    tree = shapely.STRtree(his)
    spans = shapely.STRtree(road_bridges(osm_ways))
    limits, unseated = [], _unseated(ground)
    for p, at, rings in driven:
        was = [s for s in unseated if p.how == "its ends" or p.group in ground.bridges]
        if was:
            plan = plan_of(models.driven(p.dsf, p.rows, drawn=True))
            was = [s for s in was if 2.0 * s.polygon.intersection(plan).area > s.polygon.area]
            unseated = [s for s in unseated if s not in was]
        if not (p.fixed or was or p.group in ground.bridges):
            continue
        places = [*map(shapely.Polygon, rings), *_drawn_on(models, p, spans.geometries[spans.query(
            shapely.Point(p.xy), "dwithin", distance=p.size)], law)]
        t = np.concatenate([models.driven(p.dsf, p.rows), *(
            _deck_in(models, p.dsf, p.rows, q) for q in places)])
        limits += _under_deck(
            ground, p, t[np.sort(np.unique(t, axis=0, return_index=True)[1])], at,
            lambda q: shapely.union_all([his[i] for i in tree.query(
                q, predicate="intersects")]), law)
    gone = {s.n for s in _unseated(ground)} - {s.n for s in unseated}
    return _dc.replace(ground, shapes=(*(s for s in ground.shapes if s.n not in gone), *(
        _dc.replace(s, n=n + k) for k, s in enumerate(limits, 1))))


def grounded(ground: Ground, dem, law) -> tuple[Ground, str]:
    """``(ground, its log line)`` with the ends of the decks aircraft cross that the one
    height of their model leaves a storey or more off the ground there no ends at all
    (:attr:`Ground.aloft`), as a road's are none (:func:`landed`, :func:`roadways`): airside
    is solved first, and an end holds the pavement as a threshold does.  Of the ends of one
    rigid model that cannot all be met the one farther from the survey is wrong (owner
    RULINGS 2026-12-23n); the taxiway there keeps its ground, and nothing is cut under it
    (``planar/deck_generated.author_decks``).  MEASURED KRDU 35.867962,-78.795524: one model
    of two bridges 700 m apart where the ground differs by 9 m; seated by the one, it took
    the taxiway at the other 8.5 m down."""
    fit, cap = ground_fit(ground, dem, **(q := ground_fit_figures(law))), q["cap"]
    off = {e.n: d for e in ground.bridge_ends
           if e.meets != "road" and e.structure in ground.bridges
           for d in [fit[e.structure][0] - end_asks(e, dem, cap)] if abs(d) >= q["storey"]}
    if not off:
        return ground, ""
    return _dc.replace(
        ground, bridge_ends=tuple(e for e in ground.bridge_ends if e.n not in off),
        aloft=tuple(e for e in ground.bridge_ends if e.n in off)), (
        f"authored_bridge_end_off: {len(off)} end(s) of decks aircraft cross stand off "
        "the ground there at their model's one height, so hold no pavement and get no cut: "
        + "; ".join(f"{d:+.2f} m at {e.line.centroid.x:.0f},{e.line.centroid.y:.0f}"
                    for e in ground.bridge_ends for d in [off.get(e.n)] if d is not None))


def _unseated(ground: Ground) -> list[Shape]:
    """The undersides of models that have a height, laid without it: one that stands on no
    patch is read where the survey at its origin puts it, and moves with no structure
    (``airport/underside_grid.with_pads``).  Not those of a model that has none, which does
    stand there (:attr:`Ground.assumed`)."""
    there = {n for *_m, limits in ground.assumed for n in limits}
    return [s for s in ground.limits() if s.structure < 0 and s.n not in there]


def deck_faces(models: "Models", ends: _t.Callable) -> _t.Callable:
    """Of a model as :func:`deck_ends` (``ends``) takes it: per deck a taxi route runs over,
    its outline and what is driven on there.  A road mapped as a bridge takes none out of the
    pads (MEASURED LFLL: 243,450 m2 of them, its terminals')."""
    def faces(dsf: str, rows: _t.Sequence[int], xy, size: float) -> list:
        decks = [shapely.Polygon(r) for r in dict.fromkeys(e[3] for e in ends(dsf, rows, xy, size))]
        return [(q, t) for q in decks for t in [_deck_in(models, dsf, rows, q)] if len(t)]
    return faces


def _deck_in(models: "Models", dsf: str, rows: _t.Sequence[int], place) -> np.ndarray:
    """What of a model is driven on in one ``place``, over its zero: what its author made
    hard there, and where nothing of it is, the highest of the surfaces he drew.  Face by
    face: a model of many bridges is hard on some of them, and on a part of one."""
    hard, t = (models.driven(dsf, rows, drawn=d) for d in (False, True))
    t = t[shapely.covered_by(shapely.polygons(t[:, :, :2]), place.buffer(NEAR_M))]
    at = t[:, :, :2].mean(axis=1)
    t = t[(t[:, :, 2].mean(1) >= _tops(t, at) - STEP_M) & np.isnan(_tops(hard, at))]
    return np.concatenate([hard[shapely.contains_xy(place, hard.mean(axis=1)[:, :2])], t])


def _drawn_on(models: "Models", p, spans: _t.Iterable, law) -> list:
    """Where the model ``p`` only draws the deck of a mapped road bridge (``spans``) that it
    makes hard in another part, the two level where they meet.  MEASURED KDFW
    32.896177,-97.039380: 24 m of 76, with the survey up to 2 m through them.  A floor or a
    track that a mapped bridge crosses is hard in no part of it."""
    hard, out, cap = models.driven(p.dsf, p.rows), [], groundside_ramp_max(law)
    for ln in spans if len(hard) else ():
        xy = shapely.get_coordinates(ln.segmentize(
            float(law.tables.structures.tunnel.object.wall_sample_m)))
        z = _tops(hard, xy)
        on = np.isfinite(z)
        if on.all() or not on.any():
            continue
        t = models.driven(p.dsf, p.rows, drawn=True)
        z = np.where(on, z, _tops(t, xy))
        run = np.cumsum(np.r_[False, ~(np.abs(np.diff(z)) <= STEP_M + cap * np.hypot(
            *np.diff(xy, axis=0).T))])
        far = ~on & np.isfinite(z) & np.isin(run, run[on])
        xy, z = xy[far], z[far]
        tree = shapely.STRtree(shapely.polygons(t[:, :, :2]))
        at, of = tree.query(shapely.points(xy), "intersects")
        # (the deck itself, never its soffit)
        out.append(shapely.union_all([tree.geometries[k] for k in np.unique(of) if (on_triangles(
            t[[k]], xy[at[of == k]]) >= z[at[of == k]] - STEP_M).any()]))
    return [q for q in out if not q.is_empty]


def _under_deck(ground: Ground, p, faces: np.ndarray, ends: _t.Sequence[Shape],
                his: _t.Callable, law) -> list[Shape]:
    """What our ground stays under (:meth:`Ground.limits`) where the model ``p`` is driven
    on (its ``faces`` over its zero), past the face that falls away under each of its
    ``ends`` and off ``his`` ground: each surface that hangs together, at its own heights.
    It moves with the model, and the survey ran on through the deck where it lies over it: at
    the higher end of a bridge that stands at the middle of its two, and MEASURED KDFW along
    2.6 km of viaduct, 32.904373,-97.041383, through 23,000 m2 of it, up to 3 m."""
    thick = float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    off = shapely.union_all([e.line.buffer(thick) for e in ends])
    out = []
    for t in _joined(faces + (0.0, 0.0, p.z)):
        plan = plan_of(t)
        for q in hole_free_parts(plan.difference(off).difference(his(plan)), _SPECK_M2):
            s = _on_faces(Shape("deck", int(ground.parts_of(p.group, q.exterior.coords[:1])[0]),
                                -1, (), (), derived=True), q, t, law)
            out.append(_dc.replace(s, z2=s.z))
    return out


def _feet(faces, ring, step: float) -> np.ndarray:
    """The lowest point of the edges of ``faces`` (:meth:`Models.faces`) in each
    square of ``step`` under ``ring`` (its edge too: an end wall stands on it)."""
    e = np.concatenate([v[f[:, [0, 1, 1, 2, 2, 0]]].reshape(-1, 2, 3) for v, f in faces])
    n = np.ceil(np.hypot(*(e[:, 1] - e[:, 0])[:, :2].T) / step).astype(int) + 1
    of = np.repeat(np.arange(len(e)), n + 1)
    t = (np.arange(len(of)) - np.repeat(np.cumsum(n + 1) - n - 1, n + 1)) / n[of]
    q = e[of, 0] + t[:, None] * (e[of, 1] - e[of, 0])
    ring = shapely.Polygon(ring).buffer(NEAR_M)
    q = q[shapely.contains_xy(ring, q[:, 0], q[:, 1])]
    q = q[np.argsort(q[:, 2], kind="stable")]
    return q[np.unique(np.floor(q[:, :2] / step), axis=0, return_index=True)[1]]


def _driven_on(xy: np.ndarray, z: np.ndarray, met: np.ndarray) -> np.ndarray:
    """The heights ``z`` along a deck's end, from where a route crosses it
    (``met``) to both corners, less the kerbs on it: what steps off the last
    height by more than ``SLOPE`` keeps that one."""
    z, start = z.copy(), int(cKDTree(met).query(xy)[0].argmin())
    for way in (range(start + 1, len(z)), range(start - 1, -1, -1)):
        last = start
        for k in way:
            if abs(z[k] - z[last]) <= STEP_M + SLOPE * math.dist(xy[k], xy[last]):
                last = k
            else:
                z[k] = z[last]
    return z


def _tops(t: np.ndarray, xy: np.ndarray, reach: float = 0.0) -> np.ndarray:
    """The highest of the faces ``t`` over each point, or within ``reach`` of it
    (nan: none)."""
    return _top_faces(t, xy, reach)[0]


def _top_faces(t: np.ndarray, xy: np.ndarray, reach: float = 0.0
               ) -> tuple[np.ndarray, np.ndarray]:
    """:func:`_tops`, and which of ``t`` that is."""
    z, of = np.full(len(xy), np.nan), np.zeros(len(xy), int)
    at, on = shapely.STRtree(shapely.polygons(t[:, :, :2])).query(
        shapely.points(xy), predicate="dwithin", distance=reach)
    for k in np.unique(on):
        i = at[on == k]
        got = on_triangles(t[[k]], xy[i])
        up = np.isfinite(got) & ~(z[i] >= got)
        z[i[up]], of[i[up]] = got[up], k
    return z, of


#: a corner grown by a buffer lies at most so many times its width out (GEOS's own limit is 5)
_MITRE = 6.0


def _file_plan(_state, path: str):
    """The plan of a model's solid faces, a wall's its thickness (``None``: none)."""
    got = _solid(None, path)
    if got is None:
        return None
    v, f, _hard = got
    return shapely.union_all(shapely.buffer(shapely.convex_hull(
        shapely.multipoints(v[f][:, :, [0, 2]])), STEP_M, join_style="mitre"))


def _solid(_state, path: str) -> "tuple[np.ndarray, np.ndarray, np.ndarray] | None":
    """``(corners, triangles, hard ones)`` of a model's solid faces drawn over
    the terrain."""
    from .underside_grid import ground_model
    if (g := ground_model(path, afar=True)) is None:
        return None
    over = ~g.under_terrain if len(g.under_terrain) else np.ones(len(g.solid), bool)
    f = g.solid if over.all() else g.solid[over]
    return (g.vertices, f, g.solid[over & (g.hardness > 0)]) if len(f) else None


def _upright(v: np.ndarray, f: np.ndarray) -> np.ndarray:
    """:meth:`Models.walls` of one model's own corners and triangles."""
    t = v[f]
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    t = t[np.abs(n[:, 1]) < math.sqrt(1.0 - _FLAT ** 2) * np.linalg.norm(n, axis=1)]
    side = np.hypot(*(t - np.roll(t, 1, axis=1))[:, :, [0, 2]].transpose(2, 0, 1))
    k, a = side.argmax(axis=1), np.arange(len(t))
    return np.c_[t[a, k][:, [0, 2]], t[a, k - 1][:, [0, 2]], t[:, :, 1].min(1), t[:, :, 1].max(1)]


def between_walls(ground: Ground, models: "Models", law) -> frozenset[int]:
    """His ramps, roads, banks and cuts (:attr:`Shape.key`) that lie BETWEEN THE WALLS of
    his models, a wall ``wall_min_h_m`` high on most of their edge, at most half a wall's
    thickness off it: the models ride on the ground, so the file outlines none, and it
    is his ramp that they stand to (owner RULINGS 2026-12-24b, 22b.  MEASURED KPHX
    33.434554,-112.006729: a ramp between a garage's walls was dropped and the apron
    lay flat over it; five stand so, 0.58 to 0.96 of their edge walled.  What has a wall
    on one side or some way off has 0.33 at most: a pit under KMRY's terraces)."""
    pad = law.tables.structures.building_pad
    ob, share = law.tables.structures.tunnel.object, float(pad.author_walled_min_share)
    reach = 0.5 * float(ob.wall_face_max_thickness_m)
    whole = {k: shapely.union_all([s.polygon for s in v]).boundary
             for k, v in ground.drawn().items() if v[0].cls in _WHOLE}
    if not whole:
        return frozenset()
    near = shapely.union_all(list(whole.values())).buffer(reach)
    shapely.prepare(near)
    models.read((name, tuple(models.rows(name))) for name in ground.objects)
    q = models.walls(((name, r, 0.0) for name in sorted(ground.objects)
                      for r in models.rows(name)),
                     float(law.tables.structures.outline_groups.wall_min_h_m))
    lines = shapely.linestrings(q[:, :4].reshape(-1, 2, 2))
    tree = shapely.STRtree(lines[shapely.intersects(near, lines)])
    out = []
    for k, edge in whole.items():
        at = shapely.points(shapely.get_coordinates(shapely.segmentize(edge, reach)))
        by = np.unique(tree.query(at, "dwithin", distance=reach)[0])
        if len(by) > share * len(at):
            out.append(k)
    return frozenset(out)


def on_ramps(ground: Ground, models: "Models", osm_ways, law) -> tuple[Ground, str]:
    """``(ground, its log line)``: OUR GROUND UNDER A DOUBLE RAMP THE PACK DRAWS TO A
    GARAGE is that surface, ``STEP_M`` under it (the owner on KPHX, 2026-12-23 and 24:
    "crest at the garage's ground level, ramps down both ways", "should be graded to
    the bridge deck of the garage"): two ramps of one model that come down to the ground,
    walls of his models along more than ``author_walled_min_share`` of their edge, and
    the landing they share, the plan between their top edges.  It is a floor of its own
    over the pads of ours there, which lay 1 to 5.6 m under it (MEASURED KPHX: Terminal 3
    on both sides, no other; none at KMRY and KDFW).

    Never where a way passes below: a mapped road across it on no bridge, or a floor he
    drew a storey under its landing.  A ramp up to a storey over a road has no such
    landing and stays a limit (:meth:`Ground.limits`).  ONE ramp that lies whole in a cut
    he dug for it is that cut's floor (:func:`_in_cuts`)."""
    models.read((p.dsf, p.rows) for p in ground.placed)
    doubles: list[tuple] = []
    alone: list[np.ndarray] = []
    good = _ramp_test(ground, models, law)
    band = 0.5 * float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    roads = [ln for ln, _w in low_roads(osm_ways, law)]
    for p in ground.placed:
        t, up = _drawn(models, p)
        up = np.abs(up)
        t, tilted = t[up > _RAMP], (up < _EVEN)[up > _RAMP]
        ramps = [(q, ok) for q in _joined(t[tilted]) if (ok := good(q))]
        alone += [q for q, _ok in ramps]
        ramps = [q for q, (_walled, stands) in ramps if stands]
        doubles += [(int(ground.parts_of(p.group, a[0, :1, :2])[0]), *q)
                    for a, b in itertools.combinations(ramps, 2)
                    if (q := _double(a, b, t[~tilted], roads, law))]
    new, whole, n = [], [], max((s.n for s in ground.shapes), default=0)
    for of, plan, faces in sorted(doubles, key=lambda q: -q[1].area):
        # (of his lanes side by side with one landing the widest is the ramp)
        if any(plan.intersects(q) for q in whole):
            continue
        whole.append(plan)
        for q in hole_free_parts(plan, 1.0):
            for floor in hole_free_parts(_off_low_ground(q, faces, ground.ground(), band), 1.0):
                n += 1
                new.append(_on_faces(Shape("floor", of, n, (), cls="ramp"), floor, faces, law))
    ground, floors = _in_cuts(ground, alone, law)
    said = [f"authored_cut_under_ramp: his cut {k} is {deep:.2f} m under the ramp drawn in it at "
            "most, our ground there at the ramp" for k, deep in floors]
    if not new:
        return ground, "; ".join(said)
    over = shapely.union_all(whole).buffer(STEP_M)
    shapes = []
    for s in ground.shapes:
        if not (s.kind == "deck" and s.derived and s.polygon.intersects(over)):
            shapes.append(s)
            continue
        # (its surface is our ground there, no limit any more)
        for q in hole_free_parts(shapely.difference(s.polygon, over), 1.0):
            n += 1
            pts = tuple(map(tuple, shapely.get_coordinates(q.exterior)[:-1].tolist()))
            shapes.append(_dc.replace(s, n=n, pts=pts, z=s.z[:1] * len(pts),
                                      z2=s.z2[:1] * len(pts)))
    return _dc.replace(ground, shapes=(*new, *shapes),
                       between=ground.between | {s.key for s in new}), "; ".join([
        f"{sum(s.polygon.area for s in new):.0f} m2 of our ground are at the {len(whole)} double "
        "ramp(s) with their landing the pack draws to its garages", *said])


def _in_cuts(ground: Ground, ramps: _t.Sequence[np.ndarray], law
             ) -> tuple[Ground, list[tuple]]:
    """``(ground, per cut its number and how deep under its ramp it was)``: a cut of his
    that one of the drawn ``ramps`` lies whole in, and that is no more than that ramp and
    the walls along it, has the ramp for its floor, ``STEP_M`` under it where he dug it
    deeper (MEASURED KPHX 33.436303,-111.998064 and 33.434572,-111.998061: the garage
    ramps of Terminal 4, his cut 1.5 m under their foot; none at KMRY and KDFW)."""
    cuts = [s for s in ground.ground() if s.cls == "cut" and s.n not in ground.added]
    if not cuts or not ramps:
        return ground, []
    tree, floors, deep = shapely.STRtree([s.polygon for s in cuts]), {}, []
    for q in ramps:
        plan = plan_of(q)
        for i in tree.query(plan, "intersects"):
            s = cuts[int(i)]
            both = plan.intersection(s.polygon).area
            if both < _COVER * plan.area or 2.0 * both < s.polygon.area:
                continue
            new, last = _on_faces(s, s.polygon, q, law), floors.get(s.n)
            # (one ramp drawn twice: the lower)
            if last is None or sum(new.z) < sum(last[0].z):
                on = shapely.MultiPoint(q[:, :, :2].reshape(-1, 2)).convex_hull
                floors[s.n] = new, _on_faces(s, on, q, law)
    for s in cuts:
        if s.n in floors:
            new, own = floors[s.n]
            at, z = np.c_[np.asarray(own.pts) - own.pts[0], np.ones(len(own.pts))], np.array(own.z)
            slope = np.linalg.lstsq(at, z, rcond=None)[0]
            if np.abs(at @ slope - z).max() <= 0.1 * STEP_M:
                # (the ramp is one plane: that plane to the ends of his cut, which go on
                # past the ramp's, on his own points: no more of them on the airside)
                on = np.c_[np.asarray(s.pts) - own.pts[0], np.ones(len(s.pts))] @ slope
                new = _dc.replace(s, z=tuple(on.round(3).tolist()))
            z, his = np.array(new.z), s.at(new.pts)
            if (his > z + 2.0 * STEP_M).any() or (z - his).max() <= STEP_M:  # (over it, or at it)
                del floors[s.n]
                continue
            floors[s.n] = new
            deep.append((s.n, float((z - his).max()) + STEP_M))
    return _dc.replace(ground, shapes=tuple(floors.get(s.n, s) for s in ground.shapes)), deep


def on_banks(ground: Ground, models: "Models", dem, law) -> tuple[Ground, str]:
    """``(ground, its log line)``: A SLOPING SOLID OF A COMPLEX THAT LIES ON GROUND IS A
    BANK OF HIS (the owner on KPHX, 2026-12-25: "below grade with a sort of box around it
    and embankments on either side"): joined faces of one model open to the sky, with no
    underside (a deck has one; a slope inside a garage has a floor over it), whose upper
    edge lies on the survey at the height the complex will stand at and whose foot does
    not: the side of a cut. Our ground there is that surface, ``STEP_M`` under it, but
    where he shaped it himself, and ends at the wall his model has at the foot
    (:func:`_foot_walls`). A heap or a roof has no such edge, and what he draws as a road
    (:meth:`Ground.limits`) is that where it is no steeper than one can be
    (``road_terrain_cap``; MEASURED KPHX 33.435120,-111.991720: the 47 % side of a cut
    west of the east bridge was one, our ground up to 2 m over it). MEASURED KPHX
    33.435580,-112.026070: with no ground of his under it, the lot ran down over the bank
    to the road in the trench, 3.26 m under it."""
    his = [s for s in ground.ground() if s.n not in ground.added]
    fit = {k: d for k, (d, spread) in ground_fit(ground, dem, **ground_fit_figures(
        law)).items() if k in {s.structure for s in his} and np.isfinite(spread)}
    own, laid = canonical_union([s.polygon for s in his]), shapely.Polygon()
    roads = canonical_union([s.polygon for s in ground.limits()])
    gentle = math.cos(math.atan(road_terrain_cap(law)))
    ob = law.tables.structures.tunnel.object
    level, band = float(ob.shell_rim_ground_m), 0.5 * float(ob.wall_face_max_thickness_m)
    tall = float(law.tables.structures.outline_groups.wall_min_h_m)
    models.read((p.dsf, p.rows) for p in ground.placed)
    new: list[Shape] = []
    for p in (p for p in ground.placed if p.group in fit):
        def survey(xy, up=fit[p.group]):
            return dem.z_many(*xy.T) - up
        t, up = _drawn(models, p)
        faces = _Faces(t[abs(up) > SQUARE], up[abs(up) > SQUARE])
        for q in _joined(t[(up > SQUARE) & (up < _EVEN)]):
            if np.ptp(q[..., 0]) * np.ptp(q[..., 1]) < _RAMP_M2 or not _is_bank(
                    q, plan := plan_of(q), faces, survey, level) or 2.0 * plan_of(
                        q[abs(_normals(q)[:, 2]) >= gentle]).intersection(roads).area > plan.area:
                continue
            # (his ground no farther in than a wall is wide runs on under its foot alone)
            under = areal_part(plan.intersection(own)).buffer(-0.5 * band).buffer(0.5 * band)
            walls = models.walls(((p.dsf, r, p.z) for r in p.rows), tall)
            # (without the points that stand out where the seams of its faces are closed)
            even = plan.buffer(-2.0 * STEP_M).buffer(2.0 * STEP_M, join_style="mitre").simplify(
                STEP_M)
            for part in hole_free_parts(even.difference(shapely.union(under, laid)), 1.0):
                if part.buffer(-0.5 * band).is_empty:
                    continue
                bank = _on_faces(Shape("floor", p.group, 0, (), cls="bank"), part, q, law)
                ours, his_ = inside(bank, q)
                new += [_on_faces(bank, piece, q, law) for piece in plane_parts(
                    part, q, float(ob.crease_deg), STEP_M, 1.0)[0]] if (
                        ours > his_ - STEP_M).any() else [bank]
                new += _foot_walls(bank, q, walls, own, survey, level, band)
            laid = canonical_union([laid, plan])
    if not new:
        return ground, ""
    floors, foot = ([s for s in new if s.kind == k] for k in ("floor", "wall"))
    return _dc.replace(ground, banks=tuple(new)), (
        f"authored_bank: {sum(s.polygon.area for s in floors):.0f} m2 of our ground lie under "
        f"the banks his models draw, in {len(floors)} piece(s), "
        f"{sum(s.line.length for s in foot):.0f} m of their foot at a wall of his")


def _foot_walls(bank: Shape, q: np.ndarray, walls: np.ndarray, own, survey: _t.Callable,
                level: float, band: float) -> list[Shape]:
    """The walls at the foot of ``bank``, laid under the faces ``q``: its lower edge where
    an upright face of its model (``walls``, :meth:`Models.walls`) within ``band`` of it
    goes down from it by more than ``level``, in the file's own form; apart where his
    ground (``own``) lies before it, whose edge then takes the step, and where ours does."""
    a, b, out = _rim(bank.polygon)
    mid = 0.5 * (a + b)
    z, held = bank.at(mid), np.zeros(len(mid), bool)
    i, k = shapely.STRtree(shapely.linestrings(walls[:, :4].reshape(-1, 2, 2))).query(
        shapely.points(mid), "dwithin", distance=band)
    held[i[(walls[k, 4] < z[i] - level) & (walls[k, 5] > z[i] - level)]] = True
    before = shapely.intersects(own, shapely.points(mid + 0.5 * band * out))
    side = np.where(held & (_climbs(q, mid, out) < -SQUARE), 1 + before, 0)
    new = []
    for i, j in _runs(side, np.stack([a, b], axis=1)):
        pts = np.r_[a[i:j + 1], b[j:j + 1]]
        top, below = bank.at(pts), survey(pts)
        # (ground that meets it at the same level just joins)
        if shapely.LineString(pts).length <= band or not (abs(top - below) > level).any():
            continue
        new.append(Shape("wall", bank.structure, 0, tuple(map(tuple, pts.tolist())),
                         tuple(top.tolist()), tuple(np.fmin(top, below).tolist()),
                         low="right"))          # (the outer edge runs with its inside left)
    return new


class _Faces:
    """Faces ``t`` of one model, how far each looks ``up``, and the tree of their plans."""

    def __init__(self, t: np.ndarray, up: np.ndarray) -> None:
        self.t, self.up = t, up

    @functools.cached_property
    def tree(self) -> shapely.STRtree:
        return shapely.STRtree(shapely.polygons(self.t[:, :, :2]))


def _is_bank(q: np.ndarray, plan, faces: _Faces, survey: _t.Callable, level: float) -> bool:
    """Whether the joined faces ``q`` (their ``plan``) are a bank of :func:`on_banks`: of
    the ``faces`` of their model none over the most of them and
    none seen from below under it (MEASURED KPHX 33.436179,-111.991890: the end of the east
    bridge covers 12 % of the bank beside it), an upper edge along the most of their length
    within ``level`` of the ``survey``, and a foot that is not: of our ground there, which
    lies up to ``STEP_M`` under the faces (MEASURED KPHX, that bank: 50.4 % of its edge, and
    49.7 % with its complex 1 cm lower, no bank)."""
    if plan.area < _RAMP_M2:
        return False
    a, b, out = _rim(plan)
    mid, long = 0.5 * (a + b), np.hypot(*(b - a).T)
    rises = _climbs(q, mid, out)
    on = abs(survey(mid) - on_triangles(q, mid)) <= level + STEP_M
    top, foot = rises > SQUARE, rises < -SQUARE
    if not (2.0 * long[top].sum() > rectangle_axes(plan)[1]
            and 2.0 * long[top & on].sum() > long[top].sum()
            and 2.0 * long[foot & on].sum() < long[foot].sum()):
        return False
    # (last, of the few that are left: the faces over it take the longest to join)
    near = np.sort(faces.tree.query(plan, "intersects"))
    faces, up = faces.t[near], faces.up[near]
    over = faces[:, :, 2].mean(1) - on_triangles(q, faces[:, :, :2].mean(1))
    hides = faces[(over > _EDGE_M) | (up < 0.0) & (over <= STEP_M)]
    return bool(2.0 * plan_of(hides).intersection(plan).area <= plan.area)


def _climbs(q: np.ndarray, xy: np.ndarray, way: np.ndarray) -> np.ndarray:
    """How straight the faces ``q`` climb the ``way`` at each of ``xy``: 1 up it, -1 down."""
    n = _normals(q)[shapely.STRtree(shapely.polygons(q[:, :, :2])).nearest(shapely.points(xy))]
    return -(np.sign(n[:, 2:]) * n[:, :2] * way).sum(1) / np.maximum(np.hypot(*n[:, :2].T), 1e-9)


def _runs(side: np.ndarray, ends: np.ndarray) -> list[tuple[int, int]]:
    """``(first, last)`` of the edges ``ends`` that follow one another on one ``side``
    (0: none)."""
    next_ = np.r_[(side[1:] == side[:-1]) & (np.hypot(
        *(ends[1:, 0] - ends[:-1, 1]).T) < 1e-6), False]
    first = np.flatnonzero((side != 0) & ~np.r_[False, next_[:-1]])
    last = np.flatnonzero((side != 0) & ~next_)
    return list(zip(first.tolist(), last.tolist(), strict=True))


def _drawn(models: "Models", p) -> tuple[np.ndarray, np.ndarray]:
    """``(faces, how far each looks up)`` of the model ``p`` as placed: 1 level and seen
    from above, -1 from below (a face drawn runs clockwise seen from its front)."""
    got = [v[f] for v, f in (models.faces(p.dsf, r, p.z) for r in p.rows) if len(f)]
    t = np.concatenate(got) if got else np.zeros((0, 3, 3))
    return t, -_normals(t)[:, 2]


def _normals(t: np.ndarray) -> np.ndarray:
    """The unit normals of the faces ``t``."""
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    return n / np.maximum(np.linalg.norm(n, axis=1), 1e-9)[:, None]


def _rim(plan) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(from, to, outward)`` of the outer edge of ``plan``, a metre at a time."""
    xy = [shapely.get_coordinates(shapely.segmentize(shapely.geometry.polygon.orient(
        q).exterior, 1.0)) for q in shapely.get_parts(plan)]
    a, b = np.concatenate([q[:-1] for q in xy]), np.concatenate([q[1:] for q in xy])
    d = b - a
    return a, b, np.c_[d[:, 1], -d[:, 0]] / np.hypot(*d.T)[:, None]


def _ramp_test(ground: Ground, models: "Models", law) -> _t.Callable:
    """Of the joined faces of one surface whether they are a ramp of :func:`on_ramps`, a
    storey high with walls of his models along it: ``()`` no, else ``(True, whether its
    foot is on the ground)``."""
    ob, tall = law.tables.structures.tunnel.object, float(
        law.tables.structures.outline_groups.wall_min_h_m)
    reach, level = 0.5 * float(ob.wall_face_max_thickness_m), float(ob.shell_rim_ground_m)
    share = float(law.tables.structures.building_pad.author_walled_min_share)
    here = ground.ground()
    tree = shapely.STRtree([s.polygon for s in here])
    walls = models.walls(((p.dsf, r, p.z) for p in ground.placed for r in p.rows), tall)
    lines = shapely.STRtree(shapely.linestrings(walls[:, :4].reshape(-1, 2, 2)))

    def good(q: np.ndarray) -> tuple:
        p = q.reshape(-1, 3)
        low = p[p[:, 2] < p[:, 2].min() + _EDGE_M]
        if np.ptp(p[:, 2]) < storey_m(law) or plan_of(q).area < _RAMP_M2:
            return ()
        i, j = tree.query(shapely.points(low[:, :2]), "dwithin", distance=2.0 * reach)
        stands = any(abs(low[a, 2] - here[b].at(low[a, :2])[0]) <= level
                     for a, b in zip(i, j, strict=True))
        at = shapely.get_coordinates(shapely.segmentize(plan_of(q).boundary, reach))
        z = p[cKDTree(p[:, :2]).query(at)[1], 2] - level
        i, j = lines.query(shapely.points(at), "dwithin", distance=reach)
        walled = len(np.unique(i[(walls[j, 5] >= z[i]) & (walls[j, 4] <= z[i])]))
        return (True, stands) if walled > share * len(at) else ()
    return good


def _double(a: np.ndarray, b: np.ndarray, flat: np.ndarray, roads, law) -> "tuple | None":
    """``(plan, faces)`` of the ramps ``a`` and ``b`` with the landing they share, of the
    level faces ``flat`` of their model (``None``: they share none, or a way passes
    below)."""
    top = a[..., 2].max()
    if abs(top - b[..., 2].max()) > _EDGE_M:
        return None
    land = shapely.MultiPoint(np.concatenate([
        q[q[:, 2] > top - _EDGE_M, :2]
        for q in (a.reshape(-1, 3), b.reshape(-1, 3))])).convex_hull
    deck = flat[(np.abs(flat[:, :, 2] - top) <= _EDGE_M).all(axis=1)]
    deck = deck[shapely.intersects(land, shapely.polygons(deck[:, :, :2]))]
    below = flat[flat[:, :, 2].max(axis=1) < top - storey_m(law)]
    if not land.area or plan_of(deck).intersection(land).area < _COVER * land.area or \
            plan_of(below).intersection(land).area > (1.0 - _COVER) * land.area:
        return None
    plan = shapely.union_all([land, plan_of(a), plan_of(b)]).buffer(STEP_M).buffer(-STEP_M)
    along, _long, wide = rectangle_axes(plan)
    for ln in roads:
        for q in shapely.get_parts(shapely.intersection(ln, plan)):
            c = shapely.get_coordinates(q)
            if len(c) and abs((c[-1] - c[0]) @ (-along[1], along[0])) > 0.5 * wide:
                return None
    return plan, np.concatenate([a, b, deck])


def _off_low_ground(plan, faces: np.ndarray, here, band: float):
    """``plan`` less ``band`` along ground (the shapes ``here``) that lies lower than its
    surface ``faces``: a step between two levels is cut into the lower one, so it
    stands under the drawn ramp there and not in front of its wall."""
    a, b, out = _rim(plan)
    mid = 0.5 * (a + b)
    past = mid + 0.5 * band * out
    at, on = shapely.STRtree([s.polygon for s in here]).query(shapely.points(past), "within")
    z, beside = on_triangles(faces, mid), np.full(len(mid), np.inf)
    for k in np.unique(on)[::-1]:               # (the first of them is the ground there)
        i = at[on == k]
        beside[i] = here[k].at(past[i])
    low = beside < z - _EDGE_M
    return shapely.difference(plan, shapely.union_all(shapely.buffer(shapely.linestrings(
        np.stack([a, b], axis=1)[low]), band, cap_style="square", join_style="mitre")))


def _joined(t: np.ndarray) -> list[np.ndarray]:
    """The faces ``t`` by what hangs together at its corners."""
    if not len(t):
        return []
    k = np.unique(np.round(t.reshape(-1, 3) / (2.0 * STEP_M)), axis=0,
                  return_inverse=True)[1].reshape(-1, 3)
    of = connected_components(coo_matrix((np.ones(2 * len(k)), (
        k[:, [0, 1]].T.ravel(), k[:, [1, 2]].T.ravel())), shape=(k.max() + 1,) * 2),
        False)[1][k[:, 0]]
    order = np.argsort(of, kind="stable")
    return np.split(t[order], np.flatnonzero(np.diff(of[order])) + 1)


def _on_faces(s: Shape, plan, faces: np.ndarray, law) -> Shape:
    """The floor ``s`` with the outline ``plan``, a height every two metres, out of sight
    under ``faces``: ``STEP_M`` under each there (his road has a shade drawn 2 cm over it:
    MEASURED KPHX, Terminal 3's ramps had our ground through them) and as much more as it
    falls over the plan the map's grid may move a corner by (``snap_margin_m``; MEASURED
    KPHX 33.435120,-111.991720: 0.19 m on a 76 % face)."""
    xy = shapely.get_coordinates(shapely.segmentize(plan.exterior, 2.0))[:-1]
    pts, plans = shapely.points(xy), shapely.polygons(faces[:, :, :2])
    tree = shapely.STRtree(plans)
    at, on = tree.query(pts, "dwithin", distance=STEP_M + shapely.distance(
        pts, plans[tree.nearest(pts)]))
    z, up = np.full(len(xy), np.inf), np.abs(_normals(faces)[:, 2])
    room = STEP_M + snap_margin_m(law) * np.sqrt(1.0 - up ** 2) / np.maximum(up, 1e-9)
    for k in np.unique(on):
        i = at[on == k]
        z[i] = np.minimum(z[i], on_triangles(faces[[k]], xy[i]) - room[k])
    return _dc.replace(s, pts=tuple(map(tuple, xy.tolist())),
                       z=tuple(z.round(3).tolist()))


def _one_height_per_place(ground: Ground, features) -> None:
    """Two airside contact points of one structure within ``NEAR_M`` whose
    heights differ by more than ``STEP_M`` and ``SLOPE`` of their distance
    (the format checker's own rule; spec §2, refused at read)."""
    from scipy.spatial import cKDTree
    by: dict[int, list] = {}
    for s in ground.of("contact"):
        if s.meets == "airside":
            by.setdefault(s.structure, []).extend(
                (x, y, z, *features[s.n]["geometry"]["coordinates"][i][:2])
                for i, ((x, y), z) in enumerate(zip(s.pts, s.z, strict=True)))
    for k, rows in sorted(by.items()):
        a = np.asarray(rows, float)
        for i, j in sorted(cKDTree(a[:, :2]).query_pairs(NEAR_M)):
            if abs(a[i, 2] - a[j, 2]) > STEP_M + SLOPE * math.dist(a[i, :2], a[j, :2]):
                p, q = a[i], a[j]
                raise AuthoredGroundError(
                    f"{FILENAME}: structure {k} meets airside pavement at two heights at one "
                    f"place: {p[2]:.2f} m at {p[4]:.6f},{p[3]:.6f} and {q[2]:.2f} m at "
                    f"{q[4]:.6f},{q[3]:.6f}; re-export the pack")


def buildings(ground: Ground, have: _t.Iterable[Building]) -> list[Building]:
    """``have`` without the footprints standing mostly on the file's own
    ground (it states the level there), and the file's pads whose level is
    ours to pick, as the building footprints they are."""
    plan = ground.plan
    shapely.prepare(plan)

    def ours(b: Building) -> bool:
        p = shapely.make_valid(shapely.Polygon(b.outer))
        return 2.0 * fixed_intersection(p, plan).area <= p.area
    return [b for b in have if ours(b)] + [
        Building(f"authored:{s.structure}.{s.n}", s.pts, (), FREE_PAD, None, None)
        for s in ground.of("pad") if not s.z]


def other_file(name: str, why: str) -> str:
    """The line of a pack whose DSF is not the one the file numbers."""
    return (f"{name} is not the file {FILENAME} was written for; re-export the pack ({why}); "
            f"the airport is left as it was")


def check_dsfs(ground: Ground, pack_root: str) -> None:
    """Every DSF the file describes is the pristine DSF of the pack (its
    backup where the live file carries our rows), byte for byte; else the
    airport stops (spec §4)."""
    for name, d in sorted(ground.objects.items()):
        have = _sha256(pristine_dsf_path(os.path.join(pack_root, *name.split("/"))))
        if have != d.sha256:
            raise AuthoredGroundError(other_file(
                name, f"sha256 {have[:12]}, the file names {d.sha256[:12]}"))


def seat_rows(ground: Ground, shifts: _t.Mapping[int, float],
              alone: "_t.Mapping[int, float] | None" = None,
              tracks: _t.Sequence[_t.Mapping] = (),
              assumed: _t.Iterable[_t.Sequence] = ()) -> dict:
    """What the rebake plan carries (``model/rebake.RebakePlan.
    authored_ground``): per DSF its sha256, its row counts, the runs of rows
    at a fixed height that move, each with its structure's shift, and the rows
    over the ground that move with one, each at its height (``joined``).
    ``alone``: the structures of models alone that stand on our solved ground,
    in place of ``shifts`` (``constraints/authored_ground.record``).  ``bends``: per
    rail track that tilts (``tracks``: that record's, its move per cell) the grid of its
    move, its rows and its axes there; such a row, and that of what stands on it, moves
    as the lowest point of the model does, the rest is in its file
    (:func:`bent_splits`).  ``moves``, with such a track: how far each row of ``joined``
    stands off its author's height (:func:`moves_of`).  ``assumed``: the rows that state
    no height, each at the one we took for it (that record's), among ``joined`` where no
    structure moves it."""
    said, shifts = shift_digest(shifts), {**shifts, **(alone or {})}
    # (dsf, row) -> its own move; per DSF the grids
    of: dict[tuple[str, int], float] = {}
    bends: dict[str, list] = {}
    for b, q in ((ground.tracks[q["n"]], q) for q in tracks):
        moves = np.array(q["moves_mm"]) / 1000.0
        for k in (b.model, *b.riders):
            p = ground.placed[k]
            of |= dict.fromkeys(((p.dsf, r) for r in p.rows),
                                round(float(b.at([p.foot_xy], moves)[0]), 3))
        p = ground.placed[b.model]
        bends.setdefault(p.dsf, []).append({
            "corner": list(b.corner), "cell_m": b.cell_m, "cells": np.c_[
                b.cells, q["moves_mm"]].tolist(), "rows": list(p.rows),
            "own": of[p.dsf, p.rows[0]], "axes": [round(v, 6) for v in b.axes],
            **({"parted": True} if b.parts is not None else {})})

    def joined(name: str, d) -> list[tuple[int, float, float]]:
        """``(row, height, its move)`` of the rows over the ground that get a height."""
        out = {r: (h, 0.0) for dsf, r, h in assumed if dsf == name}
        for k, rows in d.joined.items():
            for r, h in rows:
                move = of.get((name, r), float(shifts[k]))
                out[r] = round(h + move, 4), move
        return sorted((r, *q) for r, q in out.items())

    def runs(name: str, k: int, a: int, b: int):
        """The rows ``a`` to ``b`` by the shift of the structure ``k``, but
        those with a move of their own."""
        for own, rs in itertools.groupby(range(a, b + 1), lambda r: of.get((name, r))):
            r = list(rs)
            yield [r[0], r[-1], float(shifts[k]) if own is None else own]
    return {"file": ground.sha256, "shift": said, "dsfs": {
        name: {"sha256": d.sha256, "rows": d.rows, "msl_rows": d.msl_rows,
               "runs": sorted(q for k, rs in d.fixed.items() for a, b in rs
                              for q in runs(name, k, a, b)),
               "joined": [[r, h] for r, h, _move in joined(name, d)],
               **({"hidden": list(d.shells)} if d.shells else {}),
               **({"sheets": [[r, list(q)] for r, _f, q in d.sheets]} if d.sheets else {}),
               **({"moves": [[r, move] for r, _h, move in joined(name, d)]} if tracks else {}),
               **({"bends": bends[name]} if name in bends else {})}
        for name, d in sorted(ground.objects.items())}}


def moves_of(dsf: _t.Mapping[str, _t.Any]) -> dict[int, float]:
    """How far each row that moves stands off its author's height (``dsf``: its entry of
    :func:`seat_rows`, of an airport with a rail track that tilts)."""
    return {int(r): s for r, s in dsf["moves"]} | {
        r: s for a, b, s in dsf["runs"] for r in range(int(a), int(b) + 1)}


def bent_splits(dsf: _t.Mapping[str, _t.Any], seats: _t.Sequence[MslSeat], pack_root: str
                ) -> tuple[tuple[MslSeat, ...], tuple[Split, ...], tuple, list[str]]:
    """``(the seats left, the rows of tracks that tilt, their files, the files that
    cannot be bent)``: each such row (``dsf``: :func:`seat_rows`' ``bends``) draws a
    copy of its file bent with its plan (``airport/obj8_warp``), at its seat.  A track
    with a file that does not parse keeps its seats, whole.  And each row with parts that
    only stand in for a trench (``sheets``, :attr:`DsfRows.sheets`), bent or not, draws one
    without them."""
    from . import obj8_memo
    from .obj8_split import BodyCut, split_obj8
    from .pack import authored_source
    at = {m.index: m for m in seats}
    splits, files, stiff = [], {}, []
    less = {int(r): tuple(q) for r, q in dsf.get("sheets", ())}
    bends = dsf.get("bends", ())
    bent = {int(r) for g in bends for r in g["rows"]}
    for g in (*bends, *({"rows": [r], "whole": True} for r in sorted(
            less.keys() & at.keys() - bent))):
        warp = () if g.get("whole") else ((
            "parts" if g.get("parted") else "grid", (*g["corner"], g["cell_m"]),
            tuple(map(tuple, g["cells"])), tuple(g["axes"]), g["own"]),)
        drawn = []
        for m in (at[int(r)] for r in g["rows"]):
            path = authored_source(os.path.join(pack_root, *m.resource.split("/")))[0]
            geom = obj8_memo.parse(path) if path and os.path.isfile(path) else None
            off = less.get(m.index, ())
            comps = tuple(k for k in range(len(obj8_memo.components(geom))) if k not in off
                          ) if geom is not None else ()
            # (what is left out is a body too, and its file is not written)
            got = split_obj8(path, [BodyCut(0, comps, warp=warp), *(
                [BodyCut(1, off)] if off else [])], m.resource,
                             allow_single=True) if geom is not None else None
            if got is None or len(got.files) != 1 + bool(off) or (
                    warp and not got.counts.get("warped")):
                stiff.append(m.resource)
                break
            drawn.append((m, comps, next(f for f in got.files if f.body_id == 0)))
        for m, comps, f in drawn if len(drawn) == len(g["rows"]) else ():
            files.setdefault(f.resource, f)
            splits.append(Split(PlacementRef(
                m.index, m.resource, m.lon, m.lat, m.heading_deg), (Body(
                    "b0", "other", comps, Anchor(m.lon, m.lat, m.heading_deg), "without the parts "
                    "that stand in for a trench (RULINGS 2026-12-12m)" if not warp else
                    "a rail track that tilts between two complexes (RULINGS 2026-12-25b)" if not
                    g.get("parted") else "several complexes, each on its own ground (RULINGS "
                    "2026-12-24a)", f.resource,
                    surface_z=m.elevation, msl_z=m.elevation),)))
            del at[m.index]
    return tuple(at.values()), tuple(splits), tuple(files.values()), stiff


def row_seats(dsf: _t.Mapping[str, _t.Any], name: str, text: str) -> tuple[MslSeat, ...]:
    """The rows of the pristine dump ``text`` of the DSF ``name`` that move
    with a structure: the fixed ones each at its authored elevation plus its
    structure's shift, those over the ground, and a fixed one whose height was found
    anew (``authored_links``, (6)), at the height stated for them
    (``dsf``: its entry of :func:`seat_rows`), and its ``hidden`` ones, which the writer
    leaves out.  Raises :class:`AuthoredGroundError` where the dump
    is not the one the file numbers."""
    lines = text.splitlines()
    rows = [toks for _o, _i, toks in placement_rows(lines)]
    defs = [ln.split(None, 1)[1].strip() for ln in lines if ln.startswith("OBJECT_DEF ")]
    n_msl = sum(t[0] == KIND_MSL for t in rows)
    runs = [(int(a), int(b), float(s)) for a, b, s in dsf["runs"]]
    at = {i: float(rows[i][4]) + s for a, b, s in runs for i in range(a, b + 1)
          if i < len(rows) and rows[i][0] == KIND_MSL}
    over = {int(i): float(h) for i, h in dsf.get("joined", ()) if int(i) < len(rows)
            and int(i) not in at}
    if (len(rows), n_msl) != (dsf["rows"], dsf["msl_rows"]) or len(at) != sum(
            b - a + 1 for a, b, _s in runs) or len(over) != len(dsf.get("joined", ())):
        raise AuthoredGroundError(other_file(
            name, f"{len(rows)} object rows, {n_msl} at a fixed elevation; the file numbers "
                  f"{dsf['rows']} and {dsf['msl_rows']}"))

    def heading(t: list) -> float:
        k = 4 if t[0] == KIND_ON_GROUND else 5
        return float(t[k]) if len(t) > k else 0.0
    return tuple(MslSeat(i, defs[int(rows[i][1])], float(rows[i][2]), float(rows[i][3]),
                         heading(rows[i]), round(h, 4), why)
                 for i, h, why in (
                     *((i, h, "authored ground") for i, h in (*at.items(), *over.items())),
                     *((int(i), 0.0, HIDDEN) for i in dsf.get("hidden", ()))))


def shapes_line(ground: Ground) -> str:
    """The build log's line on what his shapes are (:func:`named`)."""
    what: dict[str, list] = {}
    for pieces in ground.drawn().values():
        got = what.setdefault(pieces[0].cls, [0, 0.0])
        got[0] += 1
        got[1] += sum(s.polygon.area for s in pieces)
    return ("his ground is " + ", ".join(f"{n} {c} ({m:.0f} m2)"
                                         for c, (n, m) in sorted(what.items()))
            + f"; {sum(s.line.length for s in ground.of('wall')):.0f} m of wall to our ground")


def log_line(icao: str, ground: Ground) -> str:
    """The build log's one line on an airport's authored ground."""
    kinds: dict[str, int] = {}
    for s in ground.shapes:
        kinds[s.kind] = kinds.get(s.kind, 0) + 1
    rows = sum(b - a + 1 for d in ground.objects.values()
               for runs in d.fixed.values() for a, b in runs)
    if not ground.stated:
        return (f"[authored-ground] {icao}: the pack ships no {FILENAME}: its ground is read off "
                f"its models ({sum(d.rows for d in ground.objects.values())} placement(s) in "
                f"{len(ground.objects)} DSF(s)); {LISTED_NAME} lists {len(ground.listed)} of them")
    return (f"[authored-ground] {icao}: {len(ground.moving())} structure(s) with "
            + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items()))
            + f"; {rows} fixed row(s) in {len(ground.objects)} DSF(s); "
            + (f"the pack's patch, sha {ground.sha256}" if ground.patch else
               f"{FILENAME} sha {ground.sha256}, converter {ground.converter}: no object is "
               f"read or seated"))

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

import dataclasses as _dc
import hashlib
import json
import math
import os
import typing as _t

import numpy as np
import shapely

from ..geom.authored_ground import NEAR_M, SLOPE, STEP_M, DsfRows, Ground, Shape
from ..geom.parts import hole_free_parts, polygon_parts_with_area
from ..geom.place_matrix import anchor_at, place
from ..model.airport import Building
from ..model.placement import KIND_MSL, KIND_ON_GROUND, MslSeat
from .backup_state import pristine_dsf_path
from .file_hash import sha256_file

__all__ = ["FILENAME", "SCHEMA", "AuthoredGroundError", "read", "refused", "path_in",
           "digest", "buildings", "check_dsfs",
           "other_file", "seat_rows", "row_seats", "log_line", "shift_digest", "SHIFT_RECORD",
           "paved", "recorded_shift", "at_standing_objects", "outline_rises"]

#: the file a pack ships its authored ground in, at its root
FILENAME = "msfs_terrain.geojson"
#: an airport's recorded shifts in its pack's mod-cache folder (written by
#: ``pipeline/prefix.authored_shifts``)
SHIFT_RECORD = "o4_authored_shift_{}.json"
#: the schema the reader accepts
SCHEMA = "xptb.authored_ground/2"
#: the key of a shape's second height, per kind
_SECOND = {"wall": "foot", "portal": "roof", "deck": "under"}
#: the footprint source of a pad with no height (a building pad as any:
#: ``rules.buildings.sources`` admits the ``dsf:object`` family)
FREE_PAD = "dsf:object:authored"
_KINDS = ("pad", "floor", "deck", "wall", "portal", "contact")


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


def _is_schema(doc) -> bool:
    return isinstance(doc, dict) and doc.get("schema") == SCHEMA


def digest(pack_root: str | None) -> str:
    """The sha256 of the pack's file (16 hex), ``""`` without one of this
    schema: the patch freshness stamp's witness that the file changed."""
    raw, doc = _document(path_in(pack_root)) if path_in(pack_root) else (b"", None)
    return hashlib.sha256(raw).hexdigest()[:16] if _is_schema(doc) else ""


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
             for k, runs in d["fixed"].items()})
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


#: ground this far beside a path aircraft use is pavement whatever the record
#: under it says (m): three of KMRY's soil records lie under taxi paths
_PATH_M = 15.0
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
                 model=props.get("source") == "model")


#: a piece of his ground smaller than this, left at the edge of his objects'
#: reach, is none (m2)
_SPECK_M2 = 1.0


def at_standing_objects(ground: Ground, reach: float, step: float, low: float = -math.inf,
                        rises: _t.Sequence[float] = ()) -> tuple[Ground, str]:
    """``(ground, its log line)``: THE AUTHOR'S GROUND ONLY AT HIS STANDING
    OBJECTS (owner RULINGS 2026-12-21d).  His pads and floors with a height --
    heightmaps, flattens, the converter's terrace-model floors -- are cut to
    the outlines of his standing objects and ``reach`` round them; beyond, the
    ground is ours.  A model the converter took ground from (most of a
    terrace-model floor within its outline) is that ground, no standing
    object; an outline its model rises less than ``low`` over his ground in
    (``rises``, per outline: :func:`outline_rises`) is pavement furniture
    -- kerbs, slabs -- that sits on whatever ground is there, no standing
    object either.  Where the cut crosses a shape, its new points carry his
    own heights, ``step`` apart.  A file that states no outlines is as it is."""
    if ground.outlines is None:
        return ground, ""
    taken = [s.polygon for s in ground.shapes if s.model]
    tree = shapely.STRtree(taken)
    low_at = {k for k, r in enumerate(rises) if r < low}
    keep = [k for k, o in enumerate(ground.outlines) if k not in low_at and not any(
        2.0 * o.intersection(taken[int(i)]).area > taken[int(i)].area
        for i in tree.query(o, predicate="intersects"))]
    standing = tuple(ground.outlines[k] for k in keep)
    zone = shapely.union_all(standing).buffer(reach, quad_segs=4)
    shapely.prepare(zone)
    n = max((s.n for s in ground.shapes), default=-1)
    out, was, kept = [], 0.0, 0.0
    for s in ground.shapes:
        if s.kind not in ("pad", "floor") or not s.z or s.derived:
            out.append(s)
            continue
        was += s.polygon.area
        if zone.covers(s.polygon):
            out.append(s)
            kept += s.polygon.area
            continue
        for k, q in enumerate(hole_free_parts(zone.intersection(s.polygon), _SPECK_M2)):
            xy = shapely.get_coordinates(shapely.segmentize(q.exterior, step))[:-1]
            n += bool(k)
            out.append(_dc.replace(s, n=n if k else s.n, pts=tuple(map(tuple, xy.tolist())),
                                   z=tuple(s.at(xy).tolist())))
            kept += q.area
    rows = tuple(ground.outline_rows[k] for k in keep) if ground.outline_rows else ()
    return _dc.replace(ground, shapes=tuple(out), outlines=standing, outline_rows=rows), (
        f"his ground held at {len(standing)} standing object(s) and {reach:.0f} m round them: "
        f"{kept:.0f} of {was:.0f} m2, the rest ours; "
        f"{len(ground.outlines) - len(standing) - len(low_at)} model(s) the pack draws as "
        f"ground and {len(low_at)} outline(s) of pavement furniture (under {low:.1f} m over "
        f"his ground) are no standing object")


def outline_rises(ground: Ground, pack_root: str, texts: _t.Mapping[str, str], to_xy
                  ) -> np.ndarray:
    """Per outline of ``ground``, how far its model rises over his ground
    within it (m): its solid faces drawn over the terrain, placed by its rows
    of the pristine DSF dumps ``texts`` (by the file's DSF name), less his
    pads' and floors' heights under them.  What lies below his ground (a
    skirt into the slope) is not its height.  ``inf``: an outline none of
    whose model stands over his ground, or whose model cannot be read."""
    from .dsf_rows import placement_rows
    own = [s for s in ground.ground() if not s.derived]
    tree = shapely.STRtree([s.polygon for s in own])

    def his(xy: np.ndarray) -> np.ndarray:
        z = np.full(len(xy), np.nan)
        at, on = tree.query(shapely.points(xy), predicate="intersects")
        for k in np.unique(on):
            i = at[on == k]
            z[i] = np.fmax(z[i], own[int(k)].at(xy[i]))
        return z

    dumps: dict[str, tuple] = {}
    models: dict[str, "np.ndarray | None"] = {}
    placed: dict[tuple, np.ndarray] = {}
    out = np.full(len(ground.outlines or ()), np.inf)
    for k, (o, (name, rows)) in enumerate(zip(ground.outlines or (), ground.outline_rows,
                                              strict=True)):
        if (name, rows) not in placed:
            if name not in dumps:
                lines = texts.get(name, "").splitlines()
                dumps[name] = ([ln.split(None, 1)[1].strip() for ln in lines
                                if ln.startswith("OBJECT_DEF ")],
                               {i: t for i, _l, t in placement_rows(lines)})
            defs, at_row = dumps[name]
            pts = [np.zeros((0, 3))]
            for r in rows:
                t = at_row.get(r)
                if t is None:
                    continue
                obj = defs[int(t[1])]
                if obj not in models:
                    models[obj] = _solid_points(os.path.join(pack_root, *obj.split("/")))
                v = models[obj]
                if v is None:
                    continue
                xy = anchor_at(to_xy, float(t[3]), float(t[2]))
                hdg, base = (t[4], 0.0) if t[0] == KIND_ON_GROUND else (t[5], float(t[4]))
                if t[0] != KIND_MSL:
                    base += his(np.array([xy]))[0]
                e, n = place(xy, float(hdg), v[:, 0], v[:, 2])
                pts.append(np.c_[e, n, base + v[:, 1]])
            placed[(name, rows)] = np.concatenate(pts)
        p = placed[(name, rows)]
        p = p[shapely.contains_xy(o.buffer(NEAR_M), p[:, 0], p[:, 1])]
        r = p[:, 2] - his(p[:, :2])
        if np.isfinite(r).any():
            out[k] = float(np.nanmax(r))
    return out


def _solid_points(path: str) -> "np.ndarray | None":
    """The corners of a model's solid faces drawn over the terrain."""
    from .obj8 import parse_obj8
    try:
        g = parse_obj8(path, at_rest=True)
    except (OSError, ValueError, IndexError):
        return None
    f = g.solid[~g.under_terrain] if len(g.under_terrain) else g.solid
    return g.vertices[np.unique(f)] if len(f) else None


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
        return 2.0 * p.intersection(plan).area <= p.area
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
        path = pristine_dsf_path(os.path.join(pack_root, *name.split("/")))
        have = sha256_file(path) if path and os.path.isfile(path) else "missing"
        if have != d.sha256:
            raise AuthoredGroundError(other_file(
                name, f"sha256 {have[:12]}, the file names {d.sha256[:12]}"))


def seat_rows(ground: Ground, shifts: _t.Mapping[int, float]) -> dict:
    """What the rebake plan carries (``model/rebake.RebakePlan.
    authored_ground``): per DSF its sha256, its row counts and the runs of
    rows that move, each with its structure's shift."""
    return {"file": ground.sha256, "shift": shift_digest(shifts), "dsfs": {
        name: {"sha256": d.sha256, "rows": d.rows, "msl_rows": d.msl_rows,
               "runs": sorted([a, b, float(shifts[k])] for k, runs in d.fixed.items()
                              for a, b in runs)}
        for name, d in sorted(ground.objects.items())}}


def row_seats(dsf: _t.Mapping[str, _t.Any], name: str, text: str) -> tuple[MslSeat, ...]:
    """The fixed rows of the pristine dump ``text`` of the DSF ``name``, each
    at its authored elevation plus its structure's shift (``dsf``: its entry
    of :func:`seat_rows`).  Raises :class:`AuthoredGroundError` where the dump
    is not the one the file numbers."""
    from .dsf_rows import placement_rows
    lines = text.splitlines()
    rows = [toks for _o, _i, toks in placement_rows(lines)]
    defs = [ln.split(None, 1)[1].strip() for ln in lines if ln.startswith("OBJECT_DEF ")]
    n_msl = sum(t[0] == KIND_MSL for t in rows)
    runs = [(int(a), int(b), float(s)) for a, b, s in dsf["runs"]]
    at = [i for a, b, _s in runs for i in range(a, b + 1)]
    if (len(rows), n_msl) != (dsf["rows"], dsf["msl_rows"]) or len(set(at)) != len(at) or any(
            i >= len(rows) or rows[i][0] != KIND_MSL for i in at):
        raise AuthoredGroundError(other_file(
            name, f"{len(rows)} object rows, {n_msl} at a fixed elevation; the file numbers "
                  f"{dsf['rows']} and {dsf['msl_rows']}"))
    return tuple(MslSeat(i, defs[int(rows[i][1])], float(rows[i][2]), float(rows[i][3]),
                         float(rows[i][5]) if len(rows[i]) > 5 else 0.0,
                         round(float(rows[i][4]) + s, 4), "authored ground")
                 for a, b, s in runs for i in range(a, b + 1))


def log_line(icao: str, ground: Ground) -> str:
    """The build log's one line on an airport's authored ground."""
    kinds: dict[str, int] = {}
    for s in ground.shapes:
        kinds[s.kind] = kinds.get(s.kind, 0) + 1
    rows = sum(b - a + 1 for d in ground.objects.values()
               for runs in d.fixed.values() for a, b in runs)
    return (f"[authored-ground] {icao}: {len(ground.moving())} structure(s) with "
            + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items()))
            + f"; {rows} fixed row(s) in {len(ground.objects)} DSF(s); {FILENAME} sha "
              f"{ground.sha256}, converter {ground.converter}: no object is read or seated")

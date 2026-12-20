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

import hashlib
import json
import math
import os
import typing as _t

import numpy as np
import shapely

from ..geom.authored_ground import NEAR_M, STEP_M, DsfRows, Ground, Shape
from ..model.airport import Building
from .backup_state import pristine_dsf_path
from .file_hash import sha256_file

__all__ = ["FILENAME", "SCHEMA", "AuthoredGroundError", "read", "refused", "path_in",
           "digest", "buildings", "check_dsfs", "log_line"]

#: the file a pack ships its authored ground in, at its root
FILENAME = "msfs_terrain.geojson"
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
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise AuthoredGroundError(f"{FILENAME}: a feature is not in the format ({exc!r})") from exc
    ground = Ground(path, hashlib.sha256(raw).hexdigest()[:16], str(doc.get("converter", "")),
                    shapes, objects)
    _one_height_per_place(ground, doc["features"])
    return ground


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
                 bool(props.get("flush", False)), str(props.get("meets", "")))


def _one_height_per_place(ground: Ground, features) -> None:
    """Two airside contact points of one structure within ``NEAR_M`` whose
    heights differ by more than ``STEP_M`` (spec §2, refused at read)."""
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
            if abs(a[i, 2] - a[j, 2]) > STEP_M:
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


def check_dsfs(ground: Ground, pack_root: str) -> None:
    """Every DSF the file describes is the pristine DSF of the pack (its
    backup where the live file carries our rows), byte for byte; else the
    airport stops (spec §4)."""
    for name, d in sorted(ground.objects.items()):
        path = pristine_dsf_path(os.path.join(pack_root, *name.split("/")))
        have = sha256_file(path) if path and os.path.isfile(path) else "missing"
        if have != d.sha256:
            raise AuthoredGroundError(
                f"{name} is not the file {FILENAME} was written for; re-export the pack "
                f"(sha256 {have[:12]}, the file names {d.sha256[:12]})")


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

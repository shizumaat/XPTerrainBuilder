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

BESIDE IT ``msfs_structures.json`` (schema :data:`STRUCTURES_SCHEMA`; spec
``docs/specs/author-heights-spec-20261221.md`` part 4) names every object row
once: a member of a CONNECTED STRUCTURE at a height over the structure's zero,
or one that follows the ground.  A structure is seated whole at one zero:
fixed before the solve where the author's ground or a road surface our ground
stays under hangs on it (:func:`fixed_zeros`), else on the finished ground
(``pipeline/emit_stage``); a pack without the file has its fixed rows moved by
their shifts alone.

The rule reads the FILES only (RULINGS 05e -- no names, no airport table).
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
from ..model.airport import Building
from ..model.placement import KIND_MSL, KIND_ON_GROUND, MslSeat
from .backup_state import pristine_dsf_path
from .file_hash import sha256_file

__all__ = ["FILENAME", "SCHEMA", "AuthoredGroundError", "read", "refused", "path_in",
           "digest", "buildings", "check_dsfs",
           "other_file", "seat_rows", "row_seats", "log_line", "shift_digest", "SHIFT_RECORD",
           "recorded_shift", "STRUCTURES", "STRUCTURES_SCHEMA", "Structures",
           "read_structures", "structure_rows", "settled_zeros", "fixed_zeros", "placed_decks"]

#: the file a pack ships its authored ground in, at its root
FILENAME = "msfs_terrain.geojson"
#: an airport's recorded shifts in its pack's mod-cache folder (written by
#: ``pipeline/prefix.authored_shifts``)
SHIFT_RECORD = "o4_authored_shift_{}.json"
#: the schema the reader accepts
SCHEMA = "xptb.authored_ground/2"
#: the file of the connected structures, beside :data:`FILENAME`, and its schema
STRUCTURES = "msfs_structures.json"
STRUCTURES_SCHEMA = "xptb.structures/1"
#: the key of a shape's second height, per kind
_SECOND = {"wall": "foot", "portal": "roof", "deck": "under"}
#: the footprint source of a pad with no height (a building pad as any:
#: ``rules.buildings.sources`` admits the ``dsf:object`` family)
FREE_PAD = "dsf:object:authored"
_KINDS = ("pad", "floor", "deck", "wall", "portal", "contact")


class AuthoredGroundError(ValueError):
    """The file contradicts itself or its pack: the airport stops."""


class _Contact(_t.NamedTuple):
    """One place a structure stands on or meets the ground: its member, where,
    the ground's height over the structure's zero, the terrain file's shape
    there, the author's ground (MSL) and the visible foot's height over the
    zero, where the file states them."""

    member: str
    lon: float
    lat: float
    up: float
    shape: "int | None"
    ground: "float | None" = None
    foot: "float | None" = None
    #: whether it says where the ground is meant to be (a pier or a deep wall
    #: under the ground does not: it is measured, never seated on)
    decides: bool = True


@_dc.dataclass(frozen=True)
class Structures:
    """A pack's connected structures (:data:`STRUCTURES`)."""

    sha256: str
    #: per DSF its sha256 and how many placement rows its dump has
    objects: _t.Mapping[str, tuple[str, int]]
    #: per structure its contacts of a known height, and its joint tolerance
    contacts: _t.Mapping[str, tuple[_Contact, ...]]
    tolerance_m: _t.Mapping[str, float]
    #: per tile (``+33-112``) every row (:func:`_row_key`): how many rows are
    #: it, its structure (``None``: it follows the ground) and its height over
    #: the structure's zero (``None``: unknown)
    rows: _t.Mapping[str, _t.Mapping[tuple, tuple[int, "str | None", "float | None"]]]
    #: ``structure/member`` of the members with rows and no known height
    unknown: tuple[str, ...]
    #: per structure how deep under the ground its feet may stand as built
    buried_m: _t.Mapping[str, float] = _dc.field(default_factory=dict)
    #: per derived deck of the terrain file (its feature) the structure that
    #: draws it and the zero its heights were drawn at
    decks: _t.Mapping[int, tuple[str, float]] = _dc.field(default_factory=dict)
    #: per structure its zero (MSL) in the author's own heights, where known
    known: _t.Mapping[str, float] = _dc.field(default_factory=dict)


def path_in(pack_root: str | None, name: str = FILENAME) -> str:
    """The authored-ground file of a pack (``""`` without one)."""
    p = os.path.join(pack_root, name) if pack_root else ""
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


def digest(pack_root: str | None, structures: bool = False) -> str:
    """The sha256 of the pack's file (16 hex), ``""`` without one of this
    schema: the witness that the file changed.  ``structures``: the
    :data:`STRUCTURES` file's after it where the pack has one (the patch
    freshness stamp, whose plan names that file)."""
    raw, doc = _document(path_in(pack_root)) if path_in(pack_root) else (b"", None)
    if not _is_schema(doc):
        return ""
    beside = path_in(pack_root, STRUCTURES) if structures else ""
    return hashlib.sha256(raw).hexdigest()[:16] + (f"+{sha256_file(beside)[:16]}" if beside else "")


def shift_digest(shifts: _t.Mapping[int, float] | None,
                 zeros: _t.Mapping[str, float] | None = None) -> str:
    """The digest (16 hex) of one set of shifts, ``""`` without one, and of
    the connected structures' ``zeros`` where the pack has them: the patch's
    ``o4_authored_shift`` stamp and the plan's."""
    of = sorted((int(k), float(v)) for k, v in (shifts or {}).items())
    at = sorted((str(k), float(v)) for k, v in (zeros or {}).items())
    return hashlib.sha256(json.dumps([of, at] if at else of).encode()
                          ).hexdigest()[:16] if of or at else ""


def recorded_shift(folder: str, icao: str) -> str:
    """:func:`shift_digest` of the recorded shifts and zeros (``""``: no
    record)."""
    try:
        with open(os.path.join(folder, SHIFT_RECORD.format(icao)), encoding="utf-8") as fh:
            have = json.load(fh)
        return shift_digest({int(k): v for k, v in have["shifts"].items()},
                            (have.get("structures") or {}).get("zeros"))
    except (OSError, ValueError, KeyError):
        return ""


def settled_zeros(folder: "str | None", icao: str, file: str, zeros: _t.Mapping[str, float]
                  ) -> dict[str, float]:
    """The structures' zeros every tile of the airport writes: the record's
    beside its shifts where it has them of this very ``file`` and each lies
    within the format's step of the ones read here (``zeros``), else these,
    recorded.  The record then stands on other zeros and the other tiles are
    built again (:func:`recorded_shift`).  With no ``file`` the record keeps
    none."""
    path = os.path.join(folder, SHIFT_RECORD.format(icao)) if folder else ""
    if not path or not os.path.isfile(path):
        return dict(zeros)
    import O4_File_Lock as _lock
    with _lock.hold_file_lock(path):
        with open(path, encoding="utf-8") as fh:
            rec = json.load(fh)
        have = rec.pop("structures", None) or {}
        was = have.get("zeros") or {}
        if file and have.get("file") == file and set(was) == set(zeros) and all(
                abs(was[k] - z) <= STEP_M for k, z in zeros.items()):
            return {k: float(v) for k, v in was.items()}
        if file or have:
            if file:
                rec["structures"] = {"file": file, "zeros": dict(sorted(zeros.items()))}
            with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
                json.dump(rec, fh, indent=1)
            os.replace(path + ".tmp", path)
    return dict(zeros)


def refused(icao: str, pack_root: str | None) -> str:
    """The log line of a pack whose file is of another schema (``""``: no
    file, or one this reader takes)."""
    path = path_in(pack_root)
    if not path:
        return (f"[authored-ground] {icao}: {STRUCTURES} without {FILENAME} is not read; export "
                "the pack again") if path_in(pack_root, STRUCTURES) else ""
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
        outlines = None if "model_outlines" not in doc else tuple(
            p for m in doc["model_outlines"] for ring in m["outline"]
            if not (p := shapely.make_valid(shapely.Polygon(
                [to_xy(*c[:2]) for c in ring]))).is_empty)
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise AuthoredGroundError(f"{FILENAME}: a feature is not in the format ({exc!r})") from exc
    ground = Ground(path, hashlib.sha256(raw).hexdigest()[:16], str(doc.get("converter", "")),
                    shapes, objects, outlines=outlines)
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
    if kind == "wall" and props.get("low_surface"):
        second = _low_side(props["low_surface"], second)
    return Shape(kind, int(props["structure"]), n,
                 tuple(tuple(map(float, to_xy(p[0], p[1]))) for p in pts), z, second,
                 str(props.get("low", "")), float(props.get("thickness_m") or 0.0),
                 bool(props.get("flush", False)), str(props.get("meets", "")),
                 props.get("source") == "derived")


def _low_side(surface, foot: tuple[float, ...]) -> tuple[float, ...]:
    """A wall's low ground at each of its points: the lower of the surfaces
    drawn beside the stretches that meet there (``surface``: one per stretch,
    ``None`` where none is), its ``foot`` -- how deep the wall itself is drawn
    -- only where neither has one."""
    if len(surface) != len(foot) - 1:
        raise ValueError(f"low_surface has {len(surface)} heights for {len(foot) - 1} stretches")
    out = []
    for i, z in enumerate(foot):
        beside = [float(v) for v in surface[max(i - 1, 0):i + 1] if v is not None]
        out.append(min(beside, default=z))
    return tuple(out)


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


def _row_key(obj, kind, lon, lat, value, hdg) -> tuple:
    """One object row as a file or a dump states it (a terrain row has no
    height)."""
    return (str(obj), str(kind), float(lon), float(lat),
            0.0 if kind == KIND_ON_GROUND else float(value), float(hdg or 0.0))


def _said_row(tile: str, key: tuple) -> str:
    return (f"{key[1]} {key[0]} at {key[3]:.9f},{key[2]:.9f} height {key[4]} heading {key[5]} "
            f"({tile})")


def read_structures(pack_root: str | None, ground: "Ground | None" = None) -> "Structures | None":
    """The pack's connected structures, ``None`` without the file.  Raises
    :class:`AuthoredGroundError` where the file is of another schema, was
    written for another terrain file than ``ground`` or names a row twice."""
    path = path_in(pack_root, STRUCTURES)
    if not path:
        return None
    raw, doc = _document(path)
    got = doc.get("schema") if isinstance(doc, dict) else "unreadable"
    if got != STRUCTURES_SCHEMA:
        raise AuthoredGroundError(f"{STRUCTURES} is {got!r}, not {STRUCTURES_SCHEMA!r}; "
                                  "re-export the pack")
    rows: dict[str, dict] = {}

    def add(row, of: "str | None", up: "float | None") -> None:
        key = _row_key(*(row.get(k) for k in ("object", "kind")), *row["at"],
                       row.get("value"), row.get("hdg"))
        tile = rows.setdefault(str(row["tile"]), {})
        if key in tile:
            raise AuthoredGroundError(f"{STRUCTURES} names a row twice: "
                                      f"{_said_row(row['tile'], key)}; re-export the pack")
        tile[key] = (int(row.get("count", 1)), of, up)
    contacts, tolerance, unknown, buried, decks, known = {}, {}, [], {}, {}, {}
    try:
        objects = {str(n): (str(d["sha256"]), int(d["rows"])) for n, d in doc["objects"].items()}
        for s in doc["structures"]:
            sid = str(s["id"])
            if sid in contacts:
                raise ValueError(f"two structures {sid!r}")
            for m in s["members"]:
                up = m["up"]["value"]
                if up is None and m["rows"]:
                    unknown.append(f"{sid}/{m['id']}")
                for r in m["rows"]:
                    add(r, sid, None if up is None else float(up))
            contacts[sid] = tuple(_Contact(
                str(c.get("member", "")), float(c["at"][0]), float(c["at"][1]), float(c["up"]),
                None if c.get("shape") is None else int(c["shape"]),
                (c.get("ground_msl") or {}).get("value"), c.get("foot"),
                bool(c.get("decides", True)))
                for c in s["contacts"] if c["up"] is not None)
            tolerance[sid] = float(s["tolerance_m"])
            zero = s.get("zero_msl") or {}
            buried[sid] = float((zero.get("evidence") or {}).get("buried_up_to_m") or 0.0)
            if zero.get("value") is not None:
                known[sid] = float(zero["value"])
        for m in doc["follow"]:
            for r in m["rows"]:
                add(r, None, None)
        if ground is not None:
            terrain = str(doc["terrain_sha256"])
            if terrain[:16] != ground.sha256:
                raise AuthoredGroundError(
                    f"{STRUCTURES} was written for another {FILENAME} (sha256 {terrain[:12]}, the "
                    f"pack's is {ground.sha256[:12]}); re-export the pack")
            n = {s.n for s in ground.shapes}
            for sid, cs in contacts.items():
                for c in cs:
                    if c.shape is not None and c.shape not in n:
                        raise ValueError(f"structure {sid!r} stands on shape {c.shape}")
            features = _document(ground.path)[1]["features"]
            decks = {s.n: (str(features[s.n]["properties"]["of"]),
                           float(features[s.n]["properties"]["zero"]))
                     for s in ground.shapes if s.derived}
            for n, (sid, _zero) in decks.items():
                if sid not in contacts:
                    raise ValueError(f"feature {n} is drawn by structure {sid!r}")
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as exc:
        if isinstance(exc, AuthoredGroundError):
            raise
        raise AuthoredGroundError(f"{STRUCTURES}: not in the format ({exc!r})") from exc
    return Structures(hashlib.sha256(raw).hexdigest()[:16], objects, contacts, tolerance, rows,
                      tuple(unknown), buried, decks, known)


def fixed_zeros(airport, shifts: _t.Mapping[int, float]) -> tuple[dict[str, float], list[str]]:
    """``(zeros, from_survey)``: the zero of every connected structure the
    solve may not move (master 2026-12-21): one the file knows in the author's
    heights, at the shift (``shifts``) of his ground there; else, with a
    contact on a shape of the author's, the median of his ground there at its
    shift less the contact's height; else, where a derived deck is drawn by
    it, the median of the survey less the contact's height (``from_survey``
    names these).  Only contacts that decide are read.  Every other structure
    stands on the finished ground (``pipeline/emit_stage``)."""
    import statistics

    from .dem import dem_z_many
    st, to_xy = airport.authored_structures, airport.frame.transformers()[0]
    shape = {s.n: s for s in airport.authored_ground.shapes}
    drawn = {sid for sid, _zero in st.decks.values()}
    zeros, from_survey = {}, []
    for sid, every in sorted(st.contacts.items()):
        contacts, got = [c for c in every if c.decides], []
        if sid in st.known:
            zeros[sid] = round(st.known[sid] + _shift_at(every, shape, shifts, to_xy), 3)
            continue
        for c in contacts:
            s = shape.get(c.shape)
            z = None if s is None else float(s.at([to_xy(c.lon, c.lat)])[0]) if s.z else c.ground
            if z is not None:
                got.append(z + shifts.get(s.structure, 0.0) - c.up)
        if not got and sid in drawn and contacts:
            xy = np.array([to_xy(c.lon, c.lat) for c in contacts], float)
            z = dem_z_many(airport.dem, xy[:, 0], xy[:, 1]) - [c.up for c in contacts]
            got = z[np.isfinite(z)].tolist()
            from_survey += [sid] if got else []
        if got:
            zeros[sid] = round(statistics.median(got), 3)
    return zeros, from_survey


def _shift_at(contacts, shape: _t.Mapping[int, Shape], shifts: _t.Mapping[int, float], to_xy
              ) -> float:
    """The shift of the author's ground a structure belongs to: of the shapes
    its contacts are on, else of the shape nearest one of them."""
    import statistics
    on = [shifts.get(shape[c.shape].structure, 0.0) for c in contacts if c.shape in shape]
    if on:
        return statistics.median_low(on)
    pts = np.array([to_xy(c.lon, c.lat) for c in contacts], float)
    near = [(float(np.min(np.hypot(*(pts[:, None] - np.array(s.pts, float)[None]).T))),
             s.structure) for s in shape.values() if not s.derived] if len(pts) else []
    return shifts.get(min(near)[1], 0.0) if near else 0.0


def placed_decks(airport, ground: Ground, shifts: _t.Mapping[int, float]) -> Ground:
    """``ground`` with every derived deck at its FINAL heights: those
    ``airport``'s file draws, moved by the fixed zero of the structure that
    draws it less the zero they were drawn at; with no such zero its rows move
    by the airport's shift, and it with them.  No reader adds a shift to a
    derived shape."""
    raw = {s.n: s for s in airport.authored_ground.shapes if s.derived}
    if not raw:
        return ground
    st = airport.authored_structures
    zeros = {} if st is None else fixed_zeros(airport, shifts)[0]

    def placed(s: Shape) -> Shape:
        if s.n not in raw:
            return s
        sid, drawn = ("", 0.0) if st is None else st.decks.get(s.n, ("", 0.0))
        d = zeros[sid] - drawn if sid in zeros else shifts.get(s.structure, 0.0)
        return _dc.replace(s, z=tuple(z + d for z in raw[s.n].z),
                           z2=tuple(z + d for z in raw[s.n].z2))
    return _dc.replace(ground, shapes=tuple(map(placed, ground.shapes)))


def structure_rows(structures: Structures, name: str, text: str
                   ) -> list[tuple[int, str, "float | None"]]:
    """``(row number, structure, height over its zero)`` of every row of the
    dump ``text`` of the DSF ``name`` that a structure holds.  Raises
    :class:`AuthoredGroundError` naming the first row the file does not name,
    or names and the DSF has not (as often)."""
    from .dsf_rows import placement_rows
    lines = text.splitlines()
    rows = [toks for _o, _i, toks in placement_rows(lines)]
    defs = [ln.split(None, 1)[1].strip() for ln in lines if ln.startswith("OBJECT_DEF ")]
    tile = os.path.splitext(os.path.basename(name))[0]
    want = structures.rows.get(tile, {})
    left = {k: n for k, (n, _of, _up) in want.items()}
    if name in structures.objects and structures.objects[name][1] != len(rows):
        raise AuthoredGroundError(other_file(
            name, f"{len(rows)} object rows, {STRUCTURES} numbers {structures.objects[name][1]}"))
    out = []
    for i, t in enumerate(rows):
        flat = t[0] == KIND_ON_GROUND
        key = _row_key(defs[int(t[1])], t[0], t[2], t[3], 0.0 if flat else t[4],
                       t[4] if flat and len(t) > 4 else t[5] if len(t) > 5 else 0.0)
        if not left.get(key):
            raise AuthoredGroundError(
                f"{STRUCTURES}: row {i} of {name} is in no structure and not in `follow`"
                f"{' as often as the DSF has it' if key in left else ''}: "
                f"{_said_row(tile, key)}; re-export the pack")
        left[key] -= 1
        if want[key][1] is not None:
            out.append((i, want[key][1], want[key][2]))
    gone = next((k for k, n in left.items() if n), None)
    if gone is not None:
        raise AuthoredGroundError(f"{STRUCTURES} names a row {name} does not have: "
                                  f"{_said_row(tile, gone)}; re-export the pack")
    return out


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


def check_dsfs(ground: Ground, pack_root: str, structures: "Structures | None" = None) -> None:
    """Every DSF the files describe is the pristine DSF of the pack (its
    backup where the live file carries our rows), byte for byte; else the
    airport stops (spec §4)."""
    named = [(n, d.sha256) for n, d in ground.objects.items()] + [
        (n, sha) for n, (sha, _rows) in (structures.objects.items() if structures else ())]
    for name, want in sorted(named):
        path = pristine_dsf_path(os.path.join(pack_root, *name.split("/")))
        have = sha256_file(path) if path and os.path.isfile(path) else "missing"
        if have != want:
            raise AuthoredGroundError(other_file(
                name, f"sha256 {have[:12]}, the file names {want[:12]}"))


def seat_rows(ground: Ground, shifts: _t.Mapping[int, float],
              structures: "Structures | None" = None,
              zeros: _t.Mapping[str, float] | None = None) -> dict:
    """What the rebake plan carries (``model/rebake.RebakePlan.
    authored_ground``): per DSF its sha256, its row counts and the runs of
    rows that move, each with its structure's shift; and the connected
    structures' file and their ``zeros``, whose rows :func:`row_seats` takes
    from that file."""
    dsfs = {name: {"sha256": d.sha256, "rows": d.rows, "msl_rows": d.msl_rows,
                   "runs": sorted([a, b, float(shifts[k])] for k, runs in d.fixed.items()
                                  for a, b in runs)}
            for name, d in sorted(ground.objects.items())}
    out = {"file": ground.sha256, "shift": shift_digest(shifts, zeros), "dsfs": dsfs}
    if structures is not None:
        for name, (sha, rows) in sorted(structures.objects.items()):
            dsfs.setdefault(name, {"sha256": sha, "rows": rows, "msl_rows": None, "runs": []})
        out["structures"] = {"file": structures.sha256, "zeros": dict(zeros or {})}
    return out


def row_seats(dsf: _t.Mapping[str, _t.Any], name: str, text: str,
              structures: "Structures | None" = None,
              zeros: _t.Mapping[str, float] | None = None) -> tuple[MslSeat, ...]:
    """The fixed rows of the pristine dump ``text`` of the DSF ``name``, each
    at its authored elevation plus its structure's shift (``dsf``: its entry
    of :func:`seat_rows`); every row, fixed or not, of a connected structure
    with a zero at that zero plus its own height over it.  Raises
    :class:`AuthoredGroundError` where the dump is not the one the file
    numbers."""
    from .dsf_rows import placement_rows
    lines = text.splitlines()
    rows = [toks for _o, _i, toks in placement_rows(lines)]
    defs = [ln.split(None, 1)[1].strip() for ln in lines if ln.startswith("OBJECT_DEF ")]
    n_msl = sum(t[0] == KIND_MSL for t in rows)
    runs = [(int(a), int(b), float(s)) for a, b, s in dsf["runs"]]
    at = [i for a, b, _s in runs for i in range(a, b + 1)]
    if len(rows) != dsf["rows"] or dsf["msl_rows"] not in (None, n_msl) or (
            len(set(at)) != len(at)) or any(i >= len(rows) or rows[i][0] != KIND_MSL for i in at):
        raise AuthoredGroundError(other_file(
            name, f"{len(rows)} object rows, {n_msl} at a fixed elevation; the file numbers "
                  f"{dsf['rows']} and {dsf['msl_rows']}"))

    def seat(i: int, z: float, why: str) -> MslSeat:
        t = rows[i]
        h = 4 if t[0] == KIND_ON_GROUND else 5
        return MslSeat(i, defs[int(t[1])], float(t[2]), float(t[3]),
                       float(t[h]) if len(t) > h else 0.0, round(z, 4), why)
    whole = {} if structures is None else {
        i: float(zeros[k]) + up for i, k, up in structure_rows(structures, name, text)
        if up is not None and k in (zeros or {})}
    return tuple(seat(i, whole[i], "authored structure") if i in whole else
                 seat(i, float(rows[i][4]) + s, "authored ground")
                 for i, s in sorted({**dict.fromkeys(whole, 0.0), **{
                     i: s for a, b, s in runs for i in range(a, b + 1)}}.items()))


def log_line(icao: str, ground: Ground, structures: "Structures | None" = None) -> str:
    """The build log's one line on an airport's authored ground."""
    kinds: dict[str, int] = {}
    for s in ground.shapes:
        kinds[s.kind] = kinds.get(s.kind, 0) + 1
    rows = sum(b - a + 1 for d in ground.objects.values()
               for runs in d.fixed.values() for a, b in runs)
    return (f"[authored-ground] {icao}: {len(ground.moving())} structure(s) with "
            + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items()))
            + f"; {rows} fixed row(s) in {len(ground.objects)} DSF(s); {FILENAME} sha "
              f"{ground.sha256}, converter {ground.converter}: no object is read or seated"
            + ("" if structures is None else
               f"; {len(structures.contacts)} connected structure(s) of {STRUCTURES} sha "
               f"{structures.sha256} are seated whole"))

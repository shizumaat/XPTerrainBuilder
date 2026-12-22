"""CIFP runway thresholds (ARINC 424 ``RWY:`` records) — the ABSOLUTE
runway-end pins (RULINGS :511-516; CIFP thresholds absolute).

Record grammar::

    RWY:RW14R,+0432,      ,02277, ,    , ,   ;N60431814,W135043590,0000;

Before the first ``;`` (comma fields): designator, runway GRADIENT
(signed, hundredths of a percent: ``+0432`` is +0.432 %, ARINC 424 5.212;
not a bearing, and nothing here reads it), reserved, threshold elevation
FEET, reserved, ILS ident, ILS category.
After it: latitude ``N60431814`` (DDMMSSss), longitude ``W135043590``
(DDDMMSSss), displaced-threshold distance in feet.

Tile selection, the flat-site S1 consensus and DEM prep read this file too
(owner 2026-10-18, #911 Q1: they read below-sea-level thresholds, as the
airport load does): :func:`read_threshold_dicts` is their shape, and the
install-layout helpers below (:func:`xplane_root_from_cifp_path`,
:func:`discover_cifp_airports`, :func:`airport_in_tile`) came here with the
retired v1 ``cifp_reader`` module.
"""
from __future__ import annotations

import dataclasses as _dc
import logging
import os
import re

import O4_Disk_Memo
import O4_Scenery_Packs as _scenery_packs

from ..law.reference_code import APV, LPV, NPA, stronger_class

FT_TO_M = 0.3048

__all__ = ["CifpRunway", "read_cifp_runways", "read_cifp_approach_runways",
           "parse_lat", "parse_lon", "match_designator", "match_threshold",
           "read_threshold_dicts", "xplane_root_from_cifp_path",
           "xplane_root_from_config",
           "discover_cifp_airports", "airport_in_tile"]

_log = logging.getLogger(__name__)


@_dc.dataclass(frozen=True)
class CifpRunway:
    """One threshold record.  ``designator`` is the bare runway id
    (``14R``), i.e. the ``RW`` prefix stripped and blanks trimmed."""

    designator: str
    lat: float
    lon: float
    elevation_m: float
    displaced_m: float
    source: str


def parse_lat(s: str) -> float:
    """``N60431814`` -> 60.7217 (DD MM SS.ss)."""
    hem, deg, mins, secs = s[0], int(s[1:3]), int(s[3:5]), int(s[5:9]) / 100
    v = deg + mins / 60 + secs / 3600
    return -v if hem in "Ss" else v


def parse_lon(s: str) -> float:
    """``W135043590`` -> -135.0766 (DDD MM SS.ss)."""
    hem, deg, mins, secs = s[0], int(s[1:4]), int(s[4:6]), int(s[6:10]) / 100
    v = deg + mins / 60 + secs / 3600
    return -v if hem in "Ww" else v


def read_cifp_runways(path: str) -> dict[str, CifpRunway]:
    """Every ``RWY:`` record of one airport's CIFP file, keyed by bare
    designator.  A record without a numeric elevation or a parsable
    coordinate is skipped (the end then has no pin — never an invented
    one, plan §2)."""
    out: dict[str, CifpRunway] = {}
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.strip()
            if not line.startswith("RWY:"):
                continue
            parts = line[4:].split(";")
            if len(parts) < 2:
                continue
            fields = parts[0].split(",")
            coords = parts[1].split(",")
            if len(fields) < 4 or len(coords) < 3:
                continue
            desig = fields[0].strip()
            if not desig.startswith("RW"):
                continue
            elev = fields[3].strip()
            lat_s, lon_s = coords[0].strip(), coords[1].strip()
            if not elev.lstrip("-").isdigit() or len(lat_s) < 9 or len(lon_s) < 10:
                continue
            try:
                lat, lon = parse_lat(lat_s), parse_lon(lon_s)
            except (ValueError, IndexError):
                continue
            disp = coords[2].strip().rstrip(";")
            key = desig[2:].strip()
            out[key] = CifpRunway(
                key, lat, lon, int(elev) * FT_TO_M,
                int(disp) * FT_TO_M if disp.isdigit() else 0.0, path)
    return out


#: ``{path: ((mtime_ns, size), thresholds)}`` -- tile selection reads
#: EVERY CIFP file of the install (~11,000) to find a tile's airports, and
#: the build, the Airports card and the boundary preflight each run it, the
#: last two while a build holds the CPU (#1414 card, the Queue press).  A
#: file is re-read when its stat identity moves, so the answer is the
#: file's, never a stale copy.
_THRESHOLDS: dict[str, tuple[tuple[int, int], dict[str, dict]]] = {}


def _kept_thresholds(path: str, identity: tuple[int, int]) -> dict[str, dict]:
    """The file's thresholds.  Inside a ``listing_snapshot`` block (the
    Airports card) they are kept on disk across engine runs while the file's
    size and date stand, as ``apt_dat._airport_keys`` keeps the packs'
    idents: the first card after each launch read all 11,900 files.  A build
    is outside such a block and keeps them in memory only."""
    if not _scenery_packs.in_snapshot():
        return _file_thresholds(path)
    import O4_File_Names as FNAMES
    memo = O4_Disk_Memo.at(os.path.join(FNAMES.current_data_root(), "Library",
                                        "cifp_thresholds.json"), 40000)
    hit = memo.get(path)
    if isinstance(hit, list) and len(hit) == 3 and tuple(hit[:2]) == identity:
        return hit[2]
    thresholds = _file_thresholds(path)
    memo.put(path, [identity[0], identity[1], thresholds])
    return thresholds


def _file_thresholds(path: str) -> dict[str, dict]:
    return {"RW" + key: {"lat": r.lat, "lon": r.lon,
                         "elevation_m": r.elevation_m,
                         "displaced_m": r.displaced_m}
            for key, r in read_cifp_runways(path).items()}


def read_threshold_dicts(path: str) -> dict[str, dict]:
    """:func:`read_cifp_runways` in the shape tile selection and the
    object-anchor worklist consume: ``{"RW16L": {lat, lon, elevation_m,
    displaced_m}}`` (``build_support.pair_runways`` pairs ``RW`` keys).

    An UNREADABLE file is no runways (``{}``, one log line), never an
    exception: a CIFP file that vanished or cannot be decoded skips that
    airport and must not fail the tile's whole selection.

    Parsed once per file identity (``_THRESHOLDS``); every call returns
    fresh dicts, so a caller's edit never reaches the next caller."""
    try:
        st = os.stat(path)
        identity = (st.st_mtime_ns, st.st_size)
    except OSError:
        identity = None
    cached = _THRESHOLDS.get(path) if identity is not None else None
    if cached is None or cached[0] != identity:
        try:
            thresholds = (_file_thresholds(path) if identity is None
                          else _kept_thresholds(path, identity))
        except (OSError, ValueError) as exc:
            _log.warning("could not read CIFP file %s: %s", path, exc)
            return {}
        cached = (identity, thresholds)
        if identity is not None:
            _THRESHOLDS[path] = cached
    return {key: dict(value) for key, value in cached[1].items()}


def xplane_root_from_cifp_path(cifp_path: str) -> str | None:
    """The X-Plane install root two levels above a CIFP directory
    (``<X-Plane>/Custom Data/CIFP``), or ``None`` when the derived root
    holds neither ``Custom Scenery`` nor ``Resources``."""
    if not cifp_path:
        return None
    try:
        root = os.path.dirname(os.path.dirname(os.path.normpath(cifp_path)))
        if (os.path.isdir(os.path.join(root, "Custom Scenery"))
                or os.path.isdir(os.path.join(root, "Resources"))):
            return root
    except OSError:
        pass
    return None


def xplane_root_from_config(configuration) -> str | None:
    """The X-Plane install the app's settings name: the configured CIFP
    folder's install (:func:`xplane_root_from_cifp_path`), then the parent
    of the configured Custom Scenery folder; ``None`` when neither
    resolves.  ``configuration`` is the ``O4_Config_Utils`` module (or any
    object carrying ``cifp_data_path`` / ``custom_scenery_dir``)."""
    root = xplane_root_from_cifp_path(getattr(configuration, "cifp_data_path", "") or "")
    if root:
        return root
    custom_scenery = getattr(configuration, "custom_scenery_dir", "") or ""
    if custom_scenery:
        root = os.path.dirname(os.path.normpath(custom_scenery))
        if os.path.isdir(root):
            return root
    return None


def discover_cifp_airports(cifp_path: str) -> dict[str, str]:
    """``{ICAO: file path}`` for every ``.dat`` file of a CIFP directory
    whose stem is a 2-4 character alphanumeric code (``-`` allowed)."""
    airports: dict[str, str] = {}
    if not cifp_path or not os.path.isdir(cifp_path):
        return airports
    try:
        identity = os.stat(cifp_path).st_mtime_ns
    except OSError:
        identity = None
    cached = _DIRECTORY.get(cifp_path)
    if identity is not None and cached is not None and cached[0] == identity:
        return dict(cached[1])
    for fname in os.listdir(cifp_path):
        if fname.lower().endswith(".dat"):
            icao = fname[:-4].upper()
            if 2 <= len(icao) <= 4 and icao.replace("-", "").isalnum():
                airports[icao] = os.path.join(cifp_path, fname)
    if identity is not None:
        _DIRECTORY[cifp_path] = (identity, dict(airports))
    return airports


#: ``{cifp dir: (dir mtime_ns, {ICAO: path})}`` -- the directory listing,
#: re-read when a file is added, removed or renamed there.
_DIRECTORY: dict[str, tuple[int, dict[str, str]]] = {}


def airport_in_tile(runways: dict, tile_lat: int, tile_lon: int) -> bool:
    """Whether any threshold of ``runways`` (:func:`read_threshold_dicts`
    shape) lies in the 1x1 degree tile whose SW corner is
    ``(tile_lat, tile_lon)``; the tile is half-open on its N and E edges."""
    return any(tile_lat <= d["lat"] < tile_lat + 1
               and tile_lon <= d["lon"] < tile_lon + 1
               for d in runways.values())


#: an ``APPCH:`` procedure identifier naming its runway: one type letter
#: (``I`` ILS, ``R`` RNAV, ``L`` LOC, ``N`` NDB, ``V`` VOR, ``D`` VOR/DME …),
#: the runway number and side, then an optional multiple-approach suffix
#: (``I32LY``, ``R14L``, ``N25``).  A circling procedure (``VOR-A``) names
#: no runway and witnesses none.
_APPROACH_RUNWAY = re.compile(r"^([A-Z])(\d{2}[LRC]?)(?:[A-Z-]?|-[A-Z])$")
#: THE ARINC 424 ROUTE TYPE (the ident's first letter) -> approach class
#: (regulation-conformance spec §3.4; owner RULINGS 2026-10-15m (2)):
#: ILS (I), GLS (J), MLS (M / W / Y) are PRECISION; RNAV (R) and RNP (H)
#: carry vertical guidance (APV); every other procedure is non-precision.
_ROUTE_TYPE_CLASS = {"I": "pa", "J": "pa", "M": "pa", "W": "pa", "Y": "pa",
                     "R": "apv", "H": "apv"}


def read_cifp_approach_runways(path: str) -> dict[str, str]:
    """THE CIFP HALF OF THE APPROACH WITNESS (owner RULINGS 2026-10-15k
    (3), 15m (2)): ``{bare designator: approach class}`` (``RWY:`` keys of
    :func:`read_cifp_runways`) for every runway some ``APPCH:`` procedure
    of this airport's CIFP file is flown TO, the strongest class of its
    procedures (``pa`` > ``lpv`` > ``apv`` > ``npa``; ``law.reference_code``).
    An RNAV / RNP procedure whose path-point record (``PRDAT:``, the line
    after one of its legs) lists ``LPV`` minima reads ``lpv`` (owner
    RULINGS 2026-12-10b).  A runway absent from it has no procedure.  An
    unreadable file witnesses nothing (an empty mapping)."""
    out: dict[str, str] = {}
    try:
        fh = open(path, "r", encoding="utf-8", errors="replace")
    except OSError:
        return {}
    rwy = cls = None
    with fh:
        for raw in fh:
            if raw.startswith("PRDAT:"):
                if rwy is not None and cls == APV and _lists_lpv(raw):
                    out[rwy] = stronger_class(out.get(rwy), LPV)
                continue
            if not raw.startswith("APPCH:"):
                continue
            fields = raw[6:].split(",")
            m = _APPROACH_RUNWAY.match(fields[2].strip()) if len(fields) >= 3 else None
            rwy = m.group(2) if m else None
            cls = _ROUTE_TYPE_CLASS.get(m.group(1), NPA) if m else None
            if m:
                out[rwy] = stronger_class(out.get(rwy), cls)
    return out


def _lists_lpv(prdat: str) -> bool:
    """A CIFP ``PRDAT:`` record (the SBAS final-approach path point) whose
    level-of-service names include ``LPV``."""
    return any(f.strip() == "LPV" for f in prdat[6:].split(","))


def match_designator(apt_desig: str, cifp: dict[str, CifpRunway]
                     ) -> CifpRunway | None:
    """Join an apt.dat end designator to its CIFP record: exact, then
    zero-padded (``02`` vs ``2``), then the bare number."""
    d = apt_desig.strip().upper()
    m = re.match(r"^(\d+)([A-Z]*)$", d)
    cands = [d]
    if m:
        cands.append(m.group(1).zfill(2) + m.group(2))
        cands.append(m.group(1).lstrip("0") + m.group(2))
    for cand in cands:
        if cand in cifp:
            return cifp[cand]
    return None


def match_threshold(xy: tuple[float, float],
                    cifp_xy: dict[str, tuple[float, float]], tol_m: float,
                    ) -> tuple[str | None, str, float]:
    """THE COORDINATE FALLBACK (issue #119) for an end whose designator
    matched nothing: ``(designator, verdict, distance)`` of the ONE CIFP
    record whose landing threshold (``cifp_xy``, in the caller's metric
    frame, already stripped of records other ends joined by name) lies
    within ``tol_m`` of ``xy`` — the apt.dat end advanced by its displaced
    distance.  ``verdict`` is ``joined``, ``ambiguous`` (two or more within
    the radius: refused, never a guess) or ``none`` (the nearest is
    farther); the designator is ``None`` unless joined, and the distance is
    the nearest record's (``inf`` with no record)."""
    by = sorted((((xy[0] - x) ** 2 + (xy[1] - y) ** 2) ** 0.5, k)
                for k, (x, y) in cifp_xy.items())
    if not by:
        return None, "none", float("inf")
    d0, k0 = by[0]
    if d0 > tol_m:
        return None, "none", d0
    if len(by) > 1 and by[1][0] <= tol_m:
        return None, "ambiguous", d0
    return k0, "joined", d0

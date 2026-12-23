"""THE airport-selection predicates: ONE spelling of the mode filter.

Spec: ``docs/specs/insets-follow-patch-set-spec.md`` §A (rev 2), ruled by
``docs/RULINGS.md`` 2026-09-18b (insets entry) as amended by 18c and 18e.

Two independent settings select two independent populations, and both use
the SAME three-valued mode vocabulary:

* ``auto_patch``               → which airports get an auto-patch
* ``airport_elevation_insets`` → which airports get a lidar elevation inset

Before this module the mode filter was spelled inline in three places
(``driver.generate_auto_patches``, ``O4_Vector_Map.include_patches``) and
the inset set consulted nothing at all — which is how tile +38-010 spent
~3 h fetching ~190 MB insets for 17 name-keyed private strips of a tile
nobody was building (RULINGS 2026-09-18b).

PURITY: module level imports stdlib only.  Core modules
(``O4_Settings_Model``, ``O4_Cfg_Vars`` consumers, the insets module) import
the normalisers, so nothing here may drag the auto-patch pipeline in;
``auto_patch/__init__`` resolves ``generate_auto_patches`` lazily so that
``import auto_patch.selection`` does not import ``driver``.
"""
from __future__ import annotations

import functools
import os
from dataclasses import dataclass, field

# THE MODE PREDICATES live in the CORE (``O4_Airport_Modes``, #59): the v2
# engine reads them too and may import nothing of ``auto_patch`` (v1).  They
# are re-exported here so every ``auto_patch.selection.<name>`` reader — and
# every test that monkeypatches one on this module — is unchanged.
from O4_Airport_Modes import (DEFAULT_MODE, GRADED_HELIPORT,  # noqa: F401
                              LEGACY_FALSE, LEGACY_TRUE, MODE_RANK, MODES,
                              _ui_warn, detail_airports, grades_heliport,
                              inset_admits, inset_keys, mode_admits,
                              normalize_mode, patched_heliports,
                              resolved_auto_patch_mode, resolved_inset_mode,
                              tile_admits, tile_icao_keys, tile_inset_keys)


# ══════════════════════════════════════════════════════════════════════
# SELECTION 1 — the PATCH set (spec §A.3)
# ══════════════════════════════════════════════════════════════════════
@dataclass(frozen=True)
class PatchCandidate:
    """One CIFP airport and what this tile build will do with it.

    ``disposition``:

    ``"patch"``
        this build will BUILD or REUSE an auto-patch (which of the two is
        the driver's up-to-date gate, not this selector's business);
    ``"manual"``
        a hand-written patch already covers the airport;
    ``"no_apt_dat"``
        CIFP lists it, no ENABLED apt.dat in the install defines it —
        skipped, never queued, never expected by the manifest (H1);
    ``"no_xplane_root"``
        the X-Plane root cannot be resolved from the CIFP path;
    ``"boundary_skipped"``
        its patch reaches into a 1° tile this build is not building and
        the boundary policy is "skip" (spec §C.3);
    ``"apt_dat_elsewhere"``
        the apt.dat block of that code lies nowhere near this tile — the
        CIFP and the apt.dat name two different facilities by one code
        (:func:`apt_dat_elsewhere`, #1355 / #1356); skipped, never queued;
    ``"heliport_not_chosen"``
        a heliport without CIFP the ``auto_patch_heliports`` picker leaves
        out (RULINGS 2026-12-07f): never built, and a file an earlier
        build left is never applied (:func:`auto_patch_admitted`).

    Airports the MODE does not admit are not candidates at all; nor,
    when the tile names its airports to build in detail
    (``detail_airports``, #2397), is an airport it does not list.
    """

    icao: str
    cifp_file: str
    runways: dict = field(default_factory=dict)
    disposition: str = "patch"
    reason: str = ""
    #: The apt.dat this build WOULD read, resolved once here so the driver
    #: and its freshness gate never re-run the (apt.dat-scanning) selector.
    #: ADDITIVE to the spec's field list; nothing outside the engine sees it.
    apt_dat: str = ""


def select_patch_airports(tile, cifp_path: str, mode: str, *,
                          manual_icaos=(), boundary=None,
                          helipad_heliports=()) -> list:
    """THE patch set for this tile: the driver loop's head, lifted whole.

    Same ORDER and same RESULT as the inline filter chain that lived in
    ``driver.generate_auto_patches`` (mode → manual → CIFP parse →
    in-tile → runway pairing → X-Plane root → apt.dat selection); the
    up-to-date REUSE decision deliberately stays in the driver, because
    reuse is about what is on disk in *this* tile's Patches dir, not about
    which airports this tile owns.

    ``mode == "None"`` returns ``[]`` WITHOUT touching the CIFP directory.

    *boundary*, when given, is ``callable(icao, runways) -> str | None``
    returning a reason when the airport's patch reaches a tile this build
    is not building (spec §C.3); the candidate is then
    ``"boundary_skipped"``.

    After the CIFP airports, the tile's apt.dat-only HELIPORTS
    (:func:`_heliport_candidates`, #2400): *helipad_heliports* are the codes
    the tile's airport dictionary seeded by an OSM helipad
    (``O4_Airport_Apt_Identity.helipad_heliports``).  Which of them are
    patched is the tile's ``auto_patch_heliports`` picker
    (:func:`resolved_heliport_mode`), whatever their code and *mode*.

    Pure apart from reading the CIFP files and the install's apt.dat: it
    downloads nothing, writes nothing and logs nothing (the driver owns
    the user-facing lines, so running the selector twice — the preflight
    and the build — never doubles the log).
    """
    mode = normalize_mode(mode, "auto_patch", warn=_ui_warn)
    if mode == "None":
        return []

    from auto_patch_v2.airport import cifp as _cifp

    from . import build_support as _bs

    (airport_in_tile, discover_cifp_airports, read_threshold_dicts,
     xplane_root_from_cifp_path) = (
        _cifp.airport_in_tile, _cifp.discover_cifp_airports,
        _cifp.read_threshold_dicts, _cifp.xplane_root_from_cifp_path)
    pair_runways = _bs.pair_runways

    manual = {str(code).upper() for code in (manual_icaos or ())}
    tile_lat = int(getattr(tile, "lat"))
    tile_lon = int(getattr(tile, "lon"))

    out: list = []
    for (icao, filepath) in sorted(discover_cifp_airports(cifp_path).items()):
        if not tile_admits(tile, icao, mode):     # "Only these" too (#2397)
            continue
        if icao in manual:
            out.append(PatchCandidate(icao, filepath, {}, "manual",
                                      "a manual patch covers this airport"))
            continue
        runways = read_threshold_dicts(filepath)
        if not runways:
            continue
        if not airport_in_tile(runways, tile_lat, tile_lon):
            continue
        if not pair_runways(runways):
            continue
        xp_root = xplane_root_from_cifp_path(cifp_path)
        if xp_root is None:
            out.append(PatchCandidate(
                icao, filepath, runways, "no_xplane_root",
                "cannot resolve X-Plane root from CIFP path"))
            continue
        apt_dat = _bs._pick_best_apt_dat_against_osm(xp_root, icao)
        if apt_dat is None:
            out.append(PatchCandidate(
                icao, filepath, runways, "no_apt_dat",
                "no enabled scenery pack defines this airport"))
            continue
        elsewhere = apt_dat_elsewhere(apt_dat, icao, tile_lat, tile_lon)
        if elsewhere:
            out.append(PatchCandidate(icao, filepath, runways,
                                      "apt_dat_elsewhere", elsewhere,
                                      apt_dat))
            continue
        candidate = PatchCandidate(icao, filepath, runways, "patch", "",
                                   apt_dat)
        reason = _ask_boundary(boundary, icao, runways, candidate)
        if reason:
            out.append(PatchCandidate(icao, filepath, runways,
                                      "boundary_skipped", reason,
                                      apt_dat))
            continue
        out.append(candidate)
    xp_root = xplane_root_from_cifp_path(cifp_path)
    if xp_root is not None:
        taken = set(discover_cifp_airports(cifp_path))
        out.extend(_heliport_candidates(
            tile_lat, tile_lon, xp_root, resolved_heliport_mode(tile),
            manual=manual, taken=taken,
            helipad_heliports=helipad_heliports, boundary=boundary,
            only=detail_airports(tile)))
    return out


#: ``auto_patch_heliports`` values (RULINGS 2026-12-07f), weakest first:
#: none; the pack-provided (flatten 1) heliports; those plus every heliport
#: OSM shows by a helipad.
HELIPORT_MODES = ("Off", "Installed", "Mapped")
HELIPORT_DEFAULT = "Installed"


def resolved_heliport_mode(tile) -> str:
    """``tile.auto_patch_heliports`` as one of :data:`HELIPORT_MODES`
    (absent or unreadable: :data:`HELIPORT_DEFAULT`)."""
    text = str(getattr(tile, "auto_patch_heliports", "") or "").strip()
    return text if text in HELIPORT_MODES else HELIPORT_DEFAULT


#: The designator prefix of a heliport candidate's helipad "thresholds"
#: (never an ``RW`` key, so ``pair_runways`` pairs none of them).
_HELIPAD_PREFIX = "H:"


def _heliport_candidates(tile_lat: int, tile_lon: int, xp_root: str,
                        heliport_mode: str, *, manual=(), taken=(),
                        helipad_heliports=(), boundary=None,
                        only=None) -> list:
    """The patch candidates of the tile's apt.dat HELIPORTS (row 17) with no
    CIFP file (#2400): CIFP lists no heliport of that kind, so the CIFP loop
    never sees one.  Admitted by *heliport_mode* (RULINGS 2026-12-07f,
    whatever the code) when

    * ``"Installed"`` or ``"Mapped"``: the enabled Custom Scenery pack that
      provides it says the ground is its own (``1302 flatten 1`` as
      shipped) -- a pack heliport without the flag may stand on a roof,
      and is never ground-patched;
    * ``"Mapped"``: OSM shows it: its code is in *helipad_heliports* (the
      airport dictionary seeded it by an ``aeroway=helipad`` in its
      extent).

    One the picker leaves out is a ``"heliport_not_chosen"`` candidate.
    With *only* (the tile's ``detail_airports``, #2397) a heliport it does
    not list is no candidate at all.

    Its ``runways`` are its row-102 helipads (``H:<name>``: lat, lon, no
    CIFP elevation), which every runway-keyed consumer of a candidate
    (tile membership, the claim, the boundary ask) reads as points.  The
    datum must lie in the tile (half-open, as ``airport_in_tile``)."""
    import O4_Airport_Apt_Identity as APT_IDENTITY
    from auto_patch_v2.airport import apt_dat as _apt

    from . import build_support as _bs

    out: list = []
    chosen = {str(code).upper() for code in (helipad_heliports or ())}
    skip = {str(code).upper() for code in (taken or ())}
    for entry in APT_IDENTITY.tile_apt_dat_airports(tile_lat, tile_lon):
        code = entry.code.upper()
        if (entry.category != "heliport" or code in skip
                or (only is not None and code not in only)
                or not (tile_lat <= entry.lat < tile_lat + 1
                        and tile_lon <= entry.lon < tile_lon + 1)):
            continue
        if code in manual:
            out.append(PatchCandidate(code, "", {}, "manual",
                                      "a manual patch covers this airport"))
            continue
        apt_dat = _bs._pick_best_apt_dat_against_osm(xp_root, code)
        airport = _heliport_block(_apt, apt_dat, code)
        if airport is None or not airport.helipads:
            continue
        runways = {_HELIPAD_PREFIX + (pad.name or str(k)):
                   {"lat": pad.lat, "lon": pad.lon, "elevation_m": None,
                    "displaced_m": 0.0}
                   for (k, pad) in enumerate(airport.helipads, start=1)}
        installed = (airport.metadata.get("flatten", "").strip() == "1"
                     and apt_dat not in _apt.global_candidates(xp_root))
        if not ((installed and heliport_mode != "Off")
                or (code in chosen and heliport_mode == "Mapped")):
            if installed or code in chosen:
                out.append(PatchCandidate(
                    code, "", runways, "heliport_not_chosen",
                    "auto_patch_heliports=%s" % heliport_mode, apt_dat))
            continue
        candidate = PatchCandidate(code, "", runways, "patch", "", apt_dat)
        reason = _ask_boundary(boundary, code, runways, candidate)
        if reason:
            candidate = PatchCandidate(code, "", runways, "boundary_skipped",
                                       reason, apt_dat)
        out.append(candidate)
    return out


def _heliport_block(_apt, apt_dat, code):
    """``code``'s parsed row-17 block in *apt_dat*, or ``None``."""
    if not apt_dat:
        return None
    try:
        block = _apt.read_airport_block(apt_dat, code)
        if not block or block[0].split()[:1] != ["17"]:
            return None
        return _apt.parse_airport_block(block, code)
    except (OSError, ValueError):
        return None


def _ask_boundary(boundary, icao, runways, candidate):
    """Call a ``boundary=`` callback, tolerating the 2-argument form.

    The decider the engine installs (:func:`boundary_skipper`) needs the
    CANDIDATE, because the ask geometry is read from its ``apt_dat``; a
    lab/test callback that only wants ``(icao, runways)`` still works.
    """
    if boundary is None:
        return None
    try:
        return boundary(icao, runways, candidate)
    except TypeError:
        return boundary(icao, runways)


def patch_set(selection) -> set:
    """The ICAOs a selection says this build patches (builds OR reuses)."""
    return {c.icao for c in (selection or []) if c.disposition == "patch"}


# ══════════════════════════════════════════════════════════════════════
# THE AIRSIDE CLAIM and the class S / M decision (spec §C.1, rev 3;
# RULINGS 2026-09-18h ruled the far-side leak ACCEPTED for class M,
# 2026-09-18i confirmed class S ALWAYS prompts)
# ══════════════════════════════════════════════════════════════════════
#: Default reach when no law table is at hand (tools, unit fixtures).  The
#: LAW value is ``law.tables.emit.seam.ask_reach_m`` and wins wherever a
#: Law object exists; this constant exists so the geometry helpers stay
#: pure and importable without the law tables.
ASK_REACH_M_DEFAULT = 150.0


@functools.lru_cache(maxsize=1)
def _default_law():
    """The checked-in law, read once per process: tile selection asks its
    reach for every airport, and each read parses all the tables."""
    from auto_patch_v2.law import tables as _tables

    return _tables.load_default()


def ask_reach_m(law=None) -> float:
    """The law's ``emit.seam.ask_reach_m``, else the module default."""
    if law is None:
        try:
            law = _default_law()
        except Exception:                                # pragma: no cover
            return ASK_REACH_M_DEFAULT
    try:
        return float(law.tables.emit.seam.ask_reach_m)
    except Exception:                                    # pragma: no cover
        return ASK_REACH_M_DEFAULT


def airside_claim(apt_dat: str, icao: str):
    """THE ask geometry: the airport's OWN AIRSIDE, in ``(lon, lat)``.

    Union of apt.dat **row 100** runway rectangles and **row 110** airside
    pavement outer rings, read through v2's own apt.dat reader (never a
    second parser — spec §C.2).  ``None`` when the file carries no such
    geometry.

    DELIBERATELY EXCLUDED, and this is the whole point of rev 3:

    * **row 130 boundary** — a fence line around grass is not "the
      airport crossing"; with no pavement across the line there is no
      half-built airside.
    * **all OSM geometry** — it is absent on exactly the never-built
      tiles where the question matters, and it would make the preflight
      and the build-time check disagree.
    * the **groundside tail** (service roads, parking, access roads,
      tunnel ramps) — measured at 1,110-1,494 m past the airport at CYXY
      and HECA, with no meaningful bound.  It is what refuted rev 2's
      single scalar ``R_patch``.

    UNBUFFERED: callers buffer by :func:`ask_reach_m` (``R_air``).
    """
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    from auto_patch_v2.airport.apt_dat import (parse_airport_block,
                                               read_airport_block)

    block = read_airport_block(apt_dat, icao)
    if not block:
        return None
    parsed = parse_airport_block(block)
    parts = []
    for runway in parsed.runways:
        ((_da, lat_a, lon_a, _xa, _oa), (_db, lat_b, lon_b, _xb, _ob)) = \
            runway.ends
        half = float(runway.width_m or 60.0) / 2.0
        # Rectangle in DEGREES, widened by the runway half-width converted
        # at this runway's own latitude — the claim is compared against
        # integer lat/lon lines, so degrees are the natural space.
        (dlat, dlon) = _degrees_per_metre(0.5 * (lat_a + lat_b))
        (dx, dy) = (lon_b - lon_a, lat_b - lat_a)
        length = (dx * dx + dy * dy) ** 0.5 or 1.0
        (nx, ny) = (-dy / length * half * dlon, dx / length * half * dlat)
        parts.append(Polygon([
            (lon_a + nx, lat_a + ny), (lon_b + nx, lat_b + ny),
            (lon_b - nx, lat_b - ny), (lon_a - nx, lat_a - ny)]))
    for pavement in parsed.pavements:
        if not pavement.rings or len(pavement.rings[0]) < 3:
            continue
        polygon = Polygon(list(pavement.rings[0]))       # already (lon, lat)
        parts.append(polygon if polygon.is_valid else polygon.buffer(0))
    if not parts:
        return None
    claim = unary_union(parts)
    return claim if not claim.is_empty else None


def apt_dat_elsewhere(apt_dat: str, icao: str, tile_lat: int, tile_lon: int,
                      reach_m: float | None = None) -> str:
    """Why the apt.dat block of ``icao`` is NOT the airport CIFP places in
    tile ``(tile_lat, tile_lon)``, or ``""`` when it is.

    The selector admits an airport by its CIFP thresholds and then reads
    the apt.dat block of the same code; the two sources do not always mean
    the same facility.  MEASURED #1355 / #1356: CIFP ``OR01`` and ``ID31``
    are runway strips in tiles +45-117 / +44-117, while Global Airports'
    ``OR01`` / ``ID31`` are hospital heliports 600 km and 70 km away.  The
    patch is cut to the tile being built, so a block whose geometry lies
    outside it builds nothing here and patches the wrong place.

    The witness is the block's own geometry — its airside claim
    (:func:`airside_claim`), or its reference point when it has none (a
    heliport) — buffered by the seam ask reach (:func:`ask_reach_m`, no
    new number), against the home 1° cell."""
    import math

    from auto_patch_v2.airport.apt_dat import parse_airport_block, read_airport_block

    claim = airside_claim(apt_dat, icao)
    if claim is not None:
        (west, south, east, north) = claim.bounds
    else:
        block = read_airport_block(apt_dat, icao)
        if not block:
            return ""
        try:
            (lat, lon) = parse_airport_block(block).reference_point()
        except ValueError:
            return ("its apt.dat block carries no geometry at all — "
                    "skipped, not built")
        (west, south, east, north) = (lon, lat, lon, lat)
    reach = ask_reach_m() if reach_m is None else float(reach_m)
    (dlat, dlon) = _degrees_per_metre(0.5 * (south + north))
    gap_lat = max(tile_lat - (north + reach * dlat),
                  (south - reach * dlat) - (tile_lat + 1), 0.0)
    gap_lon = max(tile_lon - (east + reach * dlon),
                  (west - reach * dlon) - (tile_lon + 1), 0.0)
    if gap_lat <= 0.0 and gap_lon <= 0.0:
        return ""
    km = math.hypot(gap_lat / dlat, gap_lon / dlon) / 1000.0
    return ("its apt.dat block (%s) lies %.0f km outside tile %+03d%+04d, "
            "where CIFP places its runways — the two name different "
            "facilities by one code; skipped, not built"
            % (os.path.basename(os.path.dirname(os.path.dirname(apt_dat)))
               or apt_dat, km, tile_lat, tile_lon))


def _degrees_per_metre(latitude: float):
    """``(degrees of latitude, degrees of longitude)`` per metre."""
    import math

    lat_m = 111132.0
    lon_m = max(111320.0 * math.cos(math.radians(latitude)), 1.0)
    return (1.0 / lat_m, 1.0 / lon_m)


def crossing_cells(claim, home_lat: int, home_lon: int,
                   reach_m: float = ASK_REACH_M_DEFAULT) -> list:
    """Which OTHER 1° cells the claim, buffered by *reach_m*, touches.

    Returns ``[((lat, lon), crossing_m), …]`` sorted, where ``crossing_m``
    is how far past the shared graticule line the buffered claim reaches,
    in metres.

    The cell edges are straight lines at integer lat/lon, so "does the
    buffered claim reach past this line" is decided EXACTLY by the claim's
    bounds — no polygon buffering, and no projection, is needed.
    """
    if claim is None or claim.is_empty:
        return []
    (west, south, east, north) = claim.bounds
    (dlat, dlon) = _degrees_per_metre(0.5 * (south + north))
    (margin_lat, margin_lon) = (reach_m * dlat, reach_m * dlon)
    (west, south) = (west - margin_lon, south - margin_lat)
    (east, north) = (east + margin_lon, north + margin_lat)
    import math

    out = {}
    for lat in range(int(math.floor(south)), int(math.floor(north)) + 1):
        for lon in range(int(math.floor(west)), int(math.floor(east)) + 1):
            if (lat, lon) == (home_lat, home_lon):
                continue
            # How far past the line shared with the home cell this cell is
            # reached into: the overlap of the buffered box with the cell.
            over_lat = min(north, lat + 1.0) - max(south, float(lat))
            over_lon = min(east, lon + 1.0) - max(west, float(lon))
            if over_lat <= 0.0 or over_lon <= 0.0:
                continue
            metres = max(
                0.0 if lat == home_lat else over_lat / dlat,
                0.0 if lon == home_lon else over_lon / dlon,
            )
            out[(lat, lon)] = round(metres, 1)
    return sorted(out.items())


def airport_boundary_class(candidate, home_lat: int, home_lon: int, *,
                           reach_m: float = ASK_REACH_M_DEFAULT) -> tuple:
    """``(cls, [(lat, lon), …], crossing_m)`` for ONE patch candidate.

    ``cls`` is ``"S"`` when the buffered airside claim touches another 1°
    cell (spec §C.1) and ``"M"`` otherwise — including an airport whose
    groundside roads, parking, inset box or DEM window cross the line.

    THE ONE FUNCTION the preflight (§C.2) and the build-time check (§C.3)
    both call, on the SAME apt.dat (``PatchCandidate.apt_dat``, chosen by
    the 17a selector), so they agree by construction.  A candidate with no
    apt.dat gets no patch and therefore never asks.
    """
    if not getattr(candidate, "apt_dat", ""):
        return ("M", [], 0.0)
    claim = airside_claim(candidate.apt_dat, candidate.icao)
    if claim is None:
        return ("M", [], 0.0)
    crossings = crossing_cells(claim, home_lat, home_lon, reach_m)
    if not crossings:
        return ("M", [], 0.0)
    return ("S", [cell for (cell, _m) in crossings],
            max(m for (_cell, m) in crossings))


def boundary_skipper(home_lat: int, home_lon: int, *, is_cold,
                     reach_m: float = ASK_REACH_M_DEFAULT,
                     record=None):
    """The ``boundary=`` callback :func:`select_patch_airports` takes.

    Returns a reason (⇒ disposition ``"boundary_skipped"``) for a CLASS S
    airport at least one of whose neighbour cells is COLD; ``None``
    otherwise.  *is_cold* is ``callable((lat, lon)) -> bool`` — an
    already-built neighbour asks nothing.  *record*, when given, is
    appended ``(icao, cls, cold_neighbours, crossing_m)`` per candidate,
    which is how the preflight reuses this same pass to BUILD the dialog's
    list instead of skipping anything.
    """
    def decide(icao, runways, candidate=None):
        if candidate is None:
            return None
        (cls, cells, crossing_m) = airport_boundary_class(
            candidate, home_lat, home_lon, reach_m=reach_m)
        cold = [cell for cell in cells if is_cold(cell)] if cls == "S" else []
        if record is not None:
            record.append((icao, cls, list(cold), crossing_m))
        if not cold:
            return None
        names = ", ".join("%+03d%+04d" % cell for cell in cold)
        return ("crosses into tile %s (not built) — patch SKIPPED by your "
                "boundary choice; build %s with this tile to patch it"
                % (names, names))

    return decide


# ══════════════════════════════════════════════════════════════════════
# THE ADMISSION TEST — is an auto patch in this tile's mesh?
# (moved from ``O4_Vector_Map``, #836: the mesh step's object stage
# reads it, and must not import the vector step to do so)
# ══════════════════════════════════════════════════════════════════════
def manual_patch_files_for(patch_dir, icao):
    """The manual ``<ICAO>[_x].patch.osm`` files in *patch_dir* that cover
    *icao* AND that the build applies — the same prefix rule
    ``include_patches`` and the selector apply (the part before the first
    ``_``); a custom patch whose airport uses "Our auto patch" is not one
    (``O4_Custom_Patch_Use.applied_manual_files``, #2179)."""
    import O4_Custom_Patch_Use as CUSTOM_USE
    import O4_File_Names as FNAMES

    return [f for f in CUSTOM_USE.applied_manual_files(patch_dir)
            if FNAMES.patch_file_icao(f) == icao.upper()]


def auto_patch_admitted(tile, code) -> bool:
    """Do the tile's two patch settings admit *code*'s auto patch?

    THE load-side filter (``include_patches``, the bank annulus,
    :func:`auto_patch_not_applied`): the ``auto_patch`` mode's code filter,
    except that a CIFP-less heliport is the ``auto_patch_heliports``
    picker's (RULINGS 2026-12-07f) -- admitted when the tile grades it
    (``grades_heliport``: picked, or an applied edited/custom patch covers
    it, 12-08f), refused when the picker left it out, whatever its code.
    (A manual patch still replaces the auto file in the mesh; the
    admission lets the object stage re-place an edited heliport's pack.)
    Without a derived selection, the mode filter alone."""
    mode = resolved_auto_patch_mode(tile)
    if mode == "None":
        return False
    code = str(code).upper()
    for candidate in (getattr(tile, "auto_patch_selection", None) or ()):
        if candidate.icao == code and not candidate.cifp_file:
            if grades_heliport(candidate):
                return True
            if candidate.disposition == "heliport_not_chosen":
                return False
    return tile_admits(tile, code, mode)


def auto_patch_not_applied(tile, icao, patch_dir=None, *, edited_ok=False):
    """Why ``<ICAO>_auto.patch.osm`` is NOT part of this tile's mesh, or
    ``None`` when it is.

    THE ONE ADMISSION TEST (lane ``othhjunction``, issues #13/#15): the
    patch ingest (``O4_Vector_Map.include_patches``) and the post-mesh object stage
    (``auto_patch.object_stage.rebake_after_mesh``) must agree on which auto
    patches the mesh carries.  Before this the object stage placed EVERY
    ``o4_v2_rebake_<ICAO>.json`` plan in the patch dir — at OTHH (build
    350, 2026-09-18) a manual ``OTHH.patch.osm`` overrode the auto patch in
    the mesh while the placement stage still split 726 bodies into 2,222
    files and rewrote the pack DSF against the auto patch's design surface,
    a surface the mesh did not have.

    Reasons, in ``include_patches``'s order: the auto patch file is absent,
    the ``auto_patch`` mode does not admit the code, this build's boundary
    choice skipped it, or a manual patch covers it.

    ``edited_ok`` — the object stage's question (owner RULINGS 2026-11-03e,
    #1637): a manual (edited) patch that covers the airport is the
    airport's patch IN this mesh, so the pack's objects are re-placed
    against it; only the other three reasons stand the placement down."""
    import O4_File_Names as FNAMES

    icao = str(icao).upper()
    if patch_dir is None:
        patch_dir = FNAMES.patch_dir(tile.lat, tile.lon)
    if not os.path.isfile(os.path.join(patch_dir, icao + "_auto.patch.osm")):
        return "no %s_auto.patch.osm in the tile's Patches" % icao
    if not auto_patch_admitted(tile, icao):
        mode = resolved_auto_patch_mode(tile)
        if mode == "None":  # all patching off, the heliport picker too (12-07f)
            return "auto_patch=None"
        only = detail_airports(tile)
        if only is not None and icao not in only:
            return "detail_airports=%s" % ",".join(sorted(only))
        return "auto_patch=%s, auto_patch_heliports=%s" % (
            mode, resolved_heliport_mode(tile))
    if icao in {
        candidate.icao
        for candidate in (getattr(tile, "auto_patch_selection", None) or ())
        if candidate.disposition == "boundary_skipped"
    }:
        return "boundary choice: skipped"
    manual = () if edited_ok else manual_patch_files_for(patch_dir, icao)
    if manual:
        return "manual patch %s is used instead" % ", ".join(manual)
    return None


# ══════════════════════════════════════════════════════════════════════
# THE ROAD LEVEL (moved from ``O4_Vector_Map``, #836)
# ══════════════════════════════════════════════════════════════════════
def resolved_road_level(tile):
    """``(numeric_level, auto)`` for the tile's ``road_level`` setting.

    "auto" (the default since 2026-07-27, owner ruling — same pattern as
    the elevation/imagery auto modes) means: level 1 tile-wide (major
    roads + railways) PLUS full level-5 roads and rails inside each
    airport's elevation-inset neighbourhood (see ``build_roads``).
    Numeric strings and legacy ints resolve to the historical tile-wide
    levels.  Unparseable values read as "auto" rather than crashing a
    build over a config typo."""
    raw = getattr(tile, "road_level", "auto")
    if isinstance(raw, str) and raw.strip().lower() == "auto":
        return 1, True
    try:
        return int(raw), False
    except (TypeError, ValueError):
        return 1, True

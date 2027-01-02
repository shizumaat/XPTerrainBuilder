"""EVERY PUBLISHED BAND ROW IS SEATED (#2396 M0, spec
``docs/specs/ybbn-trench-review-20261209.md`` §3.1 1c): the write-stage
half of ``trench_bands`` for the rows of a pack-deck trench's frame that
are in NO rebake unit.

A pack-deck trench's frame is ``OBJECT_MSL`` rows built around their
origin; the load partition keeps such rows out of every unit (owner Q54
#1102), so the unit loop of ``placement_plan`` -- the only caller of
``trench_bands.floor_frame_plates`` -- never cuts them.  Their
``FRAME_SEAT`` records (``object_floor.seat_records``) carry the trench's
bands (:data:`object_floor.BANDS_KEY`), and this pass writes them:

* the bands are built in the ROW's own authored frame
  (``trench_bands._bands``) and seated (``deck_plates._band_seats``): band
  ``k``'s zero off the deck's authored zero is ``dk``, its warp the grade
  between its two end lines (none on a rigid band);
* the row is written as one body per band that holds any of its geometry,
  the authored file cut to the band with the band's warp
  (``obj8_split.split_obj8``), each body ``OBJECT_MSL`` at the placement's
  own point and heading (owner 12-08c/e: nothing moves horizontally) at
  the record's elevation ``+ dk`` -- the row's authored zero rides the
  deck's;
* a row lying in ONE band with no warp is a plain row seat there, no file;
* refusals are seated, counted and named, never left authored: bands that
  do not band, a cut ``split_obj8`` refuses, or a band with no station on
  ground write the row WHOLE at the frame's one zero (the mean over every
  station of ground less top; ``trench_rows_whole``); only a frame none of
  whose stations reads ground keeps its authored elevation
  (``trench_rows_unseated``).

Nothing here names a pack, a resource or an airport."""
from __future__ import annotations

import collections
import dataclasses as _dc
import os
import typing as _t

from ..model.placement import Anchor, Body, MslSeat, PlacementRef, Split
from .dsf import row_of
from .object_floor import BANDS_KEY, FRAME_SEAT

__all__ = ["BAND_WHY", "WHOLE_WHY", "UNSEATED_WHY", "TrenchRows", "stations_box", "trench_rows",
           "write_bands"]

#: the ``MslSeat.why`` of a band row (one band, no warp) and of a cut body
BAND_WHY = "trench_band_seat"
#: a refused row written whole at the frame's one zero
WHOLE_WHY = "trench_frame_whole"
#: a frame none of whose stations reads ground: its authored elevation
UNSEATED_WHY = "trench_frame_unseated"


@_dc.dataclass(frozen=True)
class TrenchRows:
    """What :func:`trench_rows` wrote: the cut rows (``Split``), the row
    seats (``MslSeat``), the band files and the counts."""

    splits: tuple = ()
    msl: tuple = ()
    files: tuple = ()
    counts: _t.Mapping[str, int] = _dc.field(default_factory=dict)

    @property
    def rows(self) -> frozenset[int]:
        """Every row index this pass settled."""
        return frozenset([s.placement.index for s in self.splits]
                         + [m.index for m in self.msl])


def _row(dump: _t.Any, rec: _t.Mapping, written: _t.AbstractSet[int]) -> "tuple[int, _t.Any]":
    rows = list(getattr(dump, "placements", ()) or ())
    tile, i = row_of(str(rec.get("id", "")))
    if tile is not None or i is None or i in written or not 0 <= i < len(rows) \
            or str(rows[i].def_path) != str(rec.get("resource")):
        return -1, None
    return i, rows[i]


def stations_box(records: _t.Iterable[_t.Mapping]) -> "tuple[float, float, float, float] | None":
    """``(min_lon, min_lat, max_lon, max_lat)`` of the ground the ``records``' bands are
    seated on, ``None`` with none."""
    at = [q for r in records if r.get(BANDS_KEY) for p in r[BANDS_KEY]["pieces"]
          for q in p["stations"]]
    if not at:
        return None
    lats, lons = zip(*at, strict=True)
    return min(lons), min(lats), max(lons), max(lats)


def _frame_zero(bands: _t.Mapping, surface: _t.Callable) -> "float | None":
    """The frame's ONE zero: the mean over every station of ground less the
    deck's top there; ``None`` where no station reads ground."""
    got = []
    for p in bands.get("pieces") or ():
        for (la, lo), t in zip(p["stations"], p["tops"], strict=True):
            z = surface(float(la), float(lo))
            if z is not None and z == z:
                got.append(float(z) - float(t))
    return sum(got) / len(got) if got else None


def _seat(i: int, row: _t.Any, z: float, why: str) -> MslSeat:
    return MslSeat(i, str(row.def_path), float(row.lon), float(row.lat),
                   float(row.heading_deg), round(float(z), 4), why)


def _name(resource: str, k: int, band: tuple, warp: tuple) -> str:
    """``<stem>__b<k>_<tag>.obj`` (``obj8_split.is_minted_body``'s spelling),
    the tag hashing what the file keeps (its band) and bakes (its warp):
    two placements of one resource cut in two frames get two files."""
    from .group_write import _name as _gw_name
    return _gw_name(resource, k, ((*band, repr(warp)),))


def _lamps(path: str) -> bool:
    """A file with nothing to cut: of lamps alone, or the library's."""
    from .obj8_memo import components, parse
    from .outline_nodes import _lights
    if not os.path.isfile(path):
        return True
    try:
        if components(parse(path)):
            return False
        with open(path, "rb") as fh:
            return len(_lights(fh.read())) > 0
    except (OSError, ValueError):       # (refused by the cut, and counted)
        return False


def _cut(row: _t.Any, path: str, seats: list, counts: dict) -> "tuple | None":
    """``[(k, elevation, warp, SplitFile)]`` of every band holding the row's
    geometry, or ``None`` where ``split_obj8`` refuses the cut."""
    from .obj8_memo import components, parse
    from .obj8_split import BodyCut, split_obj8
    try:
        comps = tuple(range(len(components(parse(path)))))
        cuts = [BodyCut(k, comps, (0.0, 0.0, 0.0), (), (0.0, 0.0), band, warp)
                for k, (_z, band, warp) in enumerate(seats)]
        res = split_obj8(path, cuts, str(row.def_path), allow_single=True)
    except (OSError, ValueError, IndexError):
        counts["trench_cut_refused"] += 1
        return None
    if res.kept_whole or not res.files:
        counts["trench_cut_refused"] += 1
        return None
    return tuple((f.body_id, seats[f.body_id][0], seats[f.body_id][2], f) for f in res.files)


def _write(i: int, row: _t.Any, rec: _t.Mapping, fp: _t.Any, surface: _t.Callable,
           pack_root: str, counts: dict, out: dict) -> bool:
    """Row ``i`` cut into its bands (module doc); ``False`` where it is not
    (the caller writes it whole)."""
    from .deck_plates import _band_seats, _pristine
    got = _band_seats(fp, surface, counts)
    if got is None:
        return False
    elev = float(rec["elevation"])
    seats = [(elev + dk, fp.plates.band(k), tuple(warp)) for k, (dk, _s, warp) in enumerate(got)]
    path = _pristine(os.path.join(pack_root, str(row.def_path)))
    if _lamps(path):        # whole, with the plate under it
        out["msl"].append(_seat(i, row, seats[fp.plates.band_of(0.0, 0.0)][0], BAND_WHY))
        counts["trench_rows_one_band"] += 1
        return True
    return write_bands(i, row, seats, path, elev, counts, out, "trench_rows", BAND_WHY, "#2396")


def write_bands(i: int, row: _t.Any, seats: list, path: str, elev: float, counts: dict,
                out: dict, key: str, why: str, cite: str) -> bool:
    """Row ``i`` cut into ``seats`` ``[(zero, band, warp)]`` (each band's
    body ``OBJECT_MSL`` at the row's own point and heading, at its zero;
    one band with no warp a plain row seat) into ``out``; ``False`` where
    ``split_obj8`` refuses the cut.  ``key`` prefixes the counts, ``why``
    the seats' and bodies' reasons."""
    bands = _cut(row, path, seats, counts)
    if bands is None:
        return False
    if len(bands) == 1 and not bands[0][2]:
        out["msl"].append(_seat(i, row, bands[0][1], why))
        counts[f"{key}_one_band"] += 1
        return True
    ref = PlacementRef(i, str(row.def_path), float(row.lon), float(row.lat),
                       float(row.heading_deg))
    bodies = []
    for k, z, warp, f in bands:
        name = _name(str(row.def_path), k, seats[k][1], warp)
        out["files"].append(_dc.replace(f, resource=name))
        bodies.append(Body(
            f"b{k}", "other", (), Anchor(float(row.lon), float(row.lat), float(row.heading_deg)),
            f"{why} band {k + 1}/{len(seats)} at {z:.3f} ({z - elev:+.3f} off its authored "
            f"zero{'; graded between its end lines' if warp else ''}; {cite})", name,
            surface_z=round(z, 4), msl_z=round(z, 4)))
    out["splits"].append(Split(ref, tuple(bodies)))
    counts[f"{key}_cut"] += 1
    counts[f"{key.split('_')[0]}_band_files"] += len(bands)
    return True


def trench_rows(dump: _t.Any, records: _t.Iterable[_t.Mapping], surface: _t.Callable,
                pack_root: str, reach_m: float, written: _t.AbstractSet[int] = frozenset(),
                *, write: bool = True) -> TrenchRows:
    """Every ``FRAME_SEAT`` record carrying :data:`BANDS_KEY` whose row the
    plan did not already write (``written``), seated by its bands (module
    doc).  ``write`` False plans the cut and returns no files."""
    from .trench_bands import _bands
    counts: collections.Counter = collections.Counter()
    out: dict = {"splits": [], "msl": [], "files": []}
    for rec in records or ():
        if not hasattr(rec, "get") or rec.get("seat") != FRAME_SEAT or not rec.get(BANDS_KEY):
            continue
        i, row = _row(dump, rec, written)
        if row is None:
            continue
        bands = rec[BANDS_KEY]
        fp = _bands(bands, (float(row.lat), float(row.lon)),
                    float(getattr(row, "heading_deg", 0.0) or 0.0), reach_m, counts)
        if fp is not None and _write(i, row, rec, fp, surface, pack_root, counts, out):
            continue
        z0 = _frame_zero(bands, surface)
        if z0 is None:
            out["msl"].append(_seat(i, row, float(rec["elevation"]), UNSEATED_WHY))
            counts["trench_rows_unseated"] += 1
            continue
        out["msl"].append(_seat(i, row, float(rec["elevation"]) + z0 - float(bands["zero"]),
                                WHOLE_WHY))
        counts["trench_rows_whole"] += 1
    for k in ("trench_rows_whole", "trench_rows_unseated", "trench_bands_refused"):
        counts.setdefault(k, 0)
    return TrenchRows(tuple(out["splits"]), tuple(out["msl"]),
                      tuple(out["files"]) if write else (), dict(counts))

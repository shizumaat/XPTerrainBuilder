"""THE RUNWAY WITNESSES — the aerodrome reference code of a runway and
the approach class of each of its ends (spec
``docs/specs/regulation-conformance-20261015.md`` §3; owner RULINGS
2026-10-15k/l/m/n).

ONE classifier for the code NUMBER (Annex 14 Table 1-1, runway length as
the reference-field-length proxy) and ONE for the code LETTER (the DESIGN
letter, owner RULINGS 2026-11-07a: the apt.dat markings cap it, the largest
1301 ramp-start size class lifts it, runway width — the wingspan / AAC-ADG
proxy — breaks the tie), both read from ``rulesets.toml``
``[common.reference_code]``.  The loader stamps them on ``Runway`` once;
everything else — the generators, verify, the census (from the sidecar) —
reads the stamped value.

The approach-class VOCABULARY lives here too, with the one end filter the
RAOA reads (:func:`raoa_applies`, Annex 14 §3.8.1).  The witness that
assigns an end its class is ``airport/approach.py``.  Values live in the
TOML; no numeric value appears here.
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from .model_types import CodeTable

if _t.TYPE_CHECKING:  # pragma: no cover
    from .model import Law

__all__ = ["ReferenceCode", "APPROACH_CLASSES", "VISUAL", "NPA", "APV", "LPV", "PA",
           "runway_code_number", "runway_code_letter", "largest_ramp_class",
           "taxi_code_letter", "is_instrument",
           "is_precision", "stronger_class", "raoa_class", "raoa_applies",
           "NON_INSTRUMENT", "INSTRUMENT", "PRECISION", "status_of_classes",
           "runway_status", "status_by_ref", "ref_status", "low_minima_class"]

#: An end's APPROACH CLASS, weakest first (spec §3.4; RULINGS 15m (2), 15n):
#: no approach, non-precision, approach with vertical guidance (CIFP
#: RNAV/RNP), an RNAV/RNP approach publishing LPV minima (owner RULINGS
#: 2026-12-10b: the CIFP path-point record ``PRDAT`` lists ``LPV``),
#: precision (ILS/GLS/MLS, or apt.dat precision markings).
VISUAL, NPA, APV, LPV, PA = "visual", "npa", "apv", "lpv", "pa"
APPROACH_CLASSES: tuple[str, ...] = (VISUAL, NPA, APV, LPV, PA)
#: The classes whose runway reads the FAA "lower than 3/4 mile" visibility
#: column (AC 150/5300-13B App. G; :data:`PRECISION` status): precision,
#: and LPV (owner RULINGS 2026-12-10b — the LPV line of the approach plate
#: is the one minimum below 3/4 mile an RNAV approach publishes).
_LOW_MINIMA_CLASSES = frozenset((LPV, PA))
#: The classes the RAOA binds before (Annex 14 §3.8.1: precision approach
#: runways only — audit row 8).
_RAOA_CLASSES = frozenset((PA,))
#: A RUNWAY's INSTRUMENT STATUS, the key of every law table the standard
#: states by status (#811; :func:`status_of_classes`).  ``True`` / ``False``
#: read as 1 / 0, the instrument flag before the precision step.
#: :data:`PRECISION` is the FAA "lower than 3/4 mile" column: a precision
#: end, or an LPV end (12-10b); ICAO reads instrument / not only.
NON_INSTRUMENT, INSTRUMENT, PRECISION = 0, 1, 2


@_dc.dataclass(frozen=True)
class ReferenceCode:
    """``[common.reference_code]``: the code NUMBER by the runway length it
    starts at (``by_code``), the code LETTER by the widest runway it
    covers (``by_letter``, the unit tolerance included), and the letter of
    a runway wider than every bound."""

    number_min_length_m: CodeTable
    letter_max_width_m: CodeTable
    widest_letter: str
    #: the unit tolerance a measured TAXIWAY width is read with against its
    #: authority's ``taxi.width_m`` table (:func:`taxi_code_letter`) — the
    #: same 0.5 m the runway bounds above carry
    taxi_width_tolerance_m: float = 0.5
    #: THE DESIGN-LETTER WITNESSES (owner RULINGS 2026-11-07a): the letter a
    #: runway with no precision-marked end is capped at, and the letter the
    #: airport's largest 1301 ramp-start ICAO size class lifts a runway to,
    #: never above its width letter (12-09r; a class not listed lifts nothing)
    non_precision_cap_letter: str = "B"
    ramp_lift_letter: _t.Mapping[str, str] = _dc.field(default_factory=dict)
    #: THE WIDE-RUNWAY FLOOR (master 2026-11-07, proposed to the owner for
    #: 11-07a (b)): a runway at least ``wide_runway_floor_width_m`` wide
    #: never reads below ``wide_runway_floor_letter`` whatever its markings
    #: and ramp classes (FAA builds 150 ft runways for ADG III and above)
    wide_runway_floor: bool = False
    wide_runway_floor_width_m: float = 45.0
    wide_runway_floor_letter: str = "C"


def runway_code_number(law: "Law", length_m: float) -> int:
    """The ICAO code NUMBER of a runway ``length_m`` long: the highest code
    whose minimum length it reaches (code 1 below every bound)."""
    table = law.tables.common.reference_code.number_min_length_m.by_code or {}
    code = 1
    for c, lim in sorted(table.items(), key=lambda kv: kv[1]):
        if float(length_m) >= float(lim):
            code = int(c)
    return code


def _first_covering(bounds: _t.Mapping[str, float], width_m: float,
                    tolerance_m: float, widest: str) -> str:
    """THE LETTER-BY-WIDTH READING both classifiers share: the first letter
    (narrowest bound, then alphabetical) whose bound plus ``tolerance_m``
    covers ``width_m``; ``widest`` above every bound."""
    for letter, lim in sorted(bounds.items(), key=lambda kv: (float(kv[1]), kv[0])):
        if float(width_m or 0.0) <= float(lim) + tolerance_m:
            return str(letter)
    return str(widest)


def _width_letter(law: "Law", width_m: float) -> str:
    """The letter a runway ``width_m`` wide reads by its pavement alone:
    the first letter whose bound covers it, the widest above every bound
    (the tie-breaker of :func:`runway_code_letter`)."""
    rc = law.tables.common.reference_code
    return _first_covering(rc.letter_max_width_m.by_letter or {}, width_m, 0.0,
                           rc.widest_letter)


def runway_code_letter(law: "Law", width_m: float, precision: bool | None = None,
                       ramp_class: str | None = None) -> str:
    """THE RUNWAY DESIGN LETTER (owner RULINGS 2026-11-07a): the width
    letter (:func:`_width_letter`), capped at
    ``non_precision_cap_letter`` where no end carries precision markings
    (``precision`` False — visual / non-precision), then lifted to the
    ``ramp_lift_letter`` of ``ramp_class``, the airport's largest 1301
    ramp-start size class, but never above the width letter (owner RULINGS
    2026-12-09r: a runway too narrow for the ramp's class is not built
    for it).  A runway ``wide_runway_floor_width_m`` wide or
    wider never reads below ``wide_runway_floor_letter`` where
    ``wide_runway_floor`` is on.  ``precision=None`` states no marking
    witness and reads the width letter uncapped."""
    rc = law.tables.common.reference_code
    width_letter = letter = _width_letter(law, width_m)
    if precision is False:
        letter = min(letter, str(rc.non_precision_cap_letter))
    if rc.wide_runway_floor and float(width_m or 0.0) >= float(rc.wide_runway_floor_width_m):
        letter = max(letter, min(width_letter, str(rc.wide_runway_floor_letter)))
    lift = (rc.ramp_lift_letter or {}).get(str(ramp_class or "").upper())
    return max(letter, min(str(lift), width_letter)) if lift else letter


def largest_ramp_class(classes: _t.Iterable[str | None]) -> str | None:
    """The largest ICAO size class (``A``-``F``) among an airport's ramp
    starts; ``None`` where none states one."""
    return max((str(c).upper() for c in classes if c), default=None)


def taxi_code_letter(law: "Law", width_m: float) -> str | None:
    """The code LETTER of a TAXIWAY pavement ``width_m`` wide, where the
    apt.dat 1202 route states no width class (master 2026-10-16, regL3
    round 2: a witness, not a default): the first letter whose taxiway
    width under the airport's authority (``rulesets.<authority>.taxi
    .width_m`` — Annex 14 §3.9.3, AC 150/5300-13B by ADG through the letter
    proxy) plus ``taxi_width_tolerance_m`` covers it; the widest letter
    above every bound.  ``None`` where the authority states no width."""
    tbl = law.ruleset.taxi.width_m
    bounds = (tbl.by_letter or {}) if tbl is not None else {}
    if not bounds:
        return None
    widest = max(bounds.items(), key=lambda kv: (float(kv[1]), kv[0]))[0]
    tol = float(law.tables.common.reference_code.taxi_width_tolerance_m)
    return _first_covering(bounds, width_m, tol, widest)


def _rank(cls: str | None) -> int:
    try:
        return APPROACH_CLASSES.index(str(cls or VISUAL))
    except ValueError:
        return 0


def stronger_class(a: str | None, b: str | None) -> str:
    """The stronger of two approach classes (an unknown name reads visual)."""
    return APPROACH_CLASSES[max(_rank(a), _rank(b))]


def is_instrument(cls: str | None) -> bool:
    """An end with any approach (RULINGS 2026-10-15n)."""
    return _rank(cls) > 0


def is_precision(cls: str | None) -> bool:
    """A precision approach end (RULINGS 2026-10-15m (2))."""
    return str(cls) == PA


def low_minima_class(cls: str | None) -> bool:
    """A class whose approach can reach the FAA "lower than 3/4 mile"
    column (precision, or LPV — RULINGS 2026-12-10b); whether the end DOES
    is ``airport/approach.end_low_minima`` (its approach lights, #2434)."""
    return str(cls) in _LOW_MINIMA_CLASSES


def status_of_classes(classes: _t.Iterable[str | None], instrument: bool = False,
                      low_minima: _t.Iterable[bool | None] | None = None) -> int:
    """THE RUNWAY'S INSTRUMENT STATUS from its ends' approach classes
    (#811; owner RULINGS 2026-10-15k): :data:`PRECISION` where an end is
    precision, :data:`INSTRUMENT` where an end has any approach (or the
    caller's ``instrument`` flag says so), else :data:`NON_INSTRUMENT`.
    The law tables stated by status read it (``tables._by_status``); a
    ``bool`` instrument flag is the same number (``True`` = 1).  An LPV end
    reads :data:`PRECISION` too (owner RULINGS 2026-12-10b: the FAA "lower
    than 3/4 mile" column) though it is not a precision approach.

    ``low_minima`` (owner 2026-12-11, #2434): each end's visibility witness
    (``airport/approach.end_low_minima``: a full approach light system),
    aligned with ``classes``; a ``pa`` / ``lpv`` end whose witness is
    ``False`` reads :data:`INSTRUMENT` (the 3/4-mile-and-above column).
    ``None`` (or no sequence: a record written before the witness) reads
    the class alone."""
    status = INSTRUMENT if instrument else NON_INSTRUMENT
    classes = tuple(classes)
    lows = tuple(low_minima) if low_minima is not None else ()
    for k, c in enumerate(classes):
        low = lows[k] if k < len(lows) else None
        if low_minima_class(c) and (low is None or bool(low)):
            return PRECISION
        if is_instrument(c):
            status = INSTRUMENT
    return status


def runway_status(rw) -> int:
    """:func:`status_of_classes` of a ``model.airport.Runway`` — its ends'
    ``approach``, its stamped ``instrument`` flag and each end's
    ``low_minima`` witness (#2434)."""
    ends = tuple(getattr(rw, "ends", ()) or ())
    return status_of_classes((getattr(e, "approach", None) for e in ends),
                             bool(getattr(rw, "instrument", False)),
                             tuple(getattr(e, "low_minima", None) for e in ends))


def status_by_ref(runways) -> dict[str, int]:
    """``{runway id: status}`` for a reader that meets a runway by its ref
    (a cell, a face); read it through :func:`ref_status`."""
    return {str(rw.id): runway_status(rw) for rw in runways or ()}


def ref_status(status_of: _t.Mapping[str, int] | None, ref: str | None) -> int:
    """The status of the runway ``ref`` names; a crossing piece (``a+b``)
    is pavement of both runways and reads the stronger.  A ref the map
    does not list reads non-instrument."""
    if not status_of or ref is None:
        return NON_INSTRUMENT
    return max((int(status_of.get(r, NON_INSTRUMENT)) for r in str(ref).split("+")),
               default=NON_INSTRUMENT)


def raoa_class(cls: str | None) -> bool:
    """THE RAOA END FILTER (Annex 14 §3.8.1): the class binds the radio
    altimeter operating area before its threshold.  The engine reads it
    through :func:`raoa_applies`, the census through ``grade_law.
    raoa_applies`` — one predicate."""
    return str(cls) in _RAOA_CLASSES


def raoa_applies(law: "Law", cls: str | None) -> bool:
    """The RAOA binds before an end of class ``cls`` under ``law``: the
    ruleset states one (ICAO) and the end is precision."""
    ra = law.ruleset.raoa
    return bool(ra is not None and ra.length_m and ra.half_width_m
                and raoa_class(cls))

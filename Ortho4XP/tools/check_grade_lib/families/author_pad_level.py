"""THE PADS OF OURS WHERE THE AUTHOR SHAPED NO GROUND families
``author_pad_level`` (hard) and ``author_pad_off_survey`` (report) (spec
``padlevel-1221`` §4; owner RULINGS 2026-12-21b/21c), and THE AIRSIDE TOUCH
POINTS family ``airside_touch_point`` (docs/SEATING-CONTRACT.md C8: every one
smooth, <= 0.05 m), SIDECAR-DECLARED from
``authored_ground`` (``constraints/authored_ground.record``: its ``pads``, as
``airport/underside_grid.with_pads`` found their levels, and its ``notes``)."""
from __future__ import annotations

import re
from typing import List, Tuple

from check_grade_lib.rows import Violation, Way

LAW_FAMILY_ROWS: Tuple[Tuple[str, str, str], ...] = (
    # a: a structure with a shift the file does not state; b: two of our pads
    # over one place more than :data:`_ON_LEVEL_M` apart; c: a level outside his
    # heights at its contact; d: a pad the planar stage took back.  Each 0.
    ("author_pad_level",
     "PAD OF OURS off the author's ground: a shift of its own, two levels over "
     "one place, a level off his heights at its contact, or taken back",
     "within"),
    # REPORT: a level more than a storey off the survey at its origins, or one
    # fewer than a third of its contact agree on
    ("author_pad_off_survey",
     "PAD OF OURS a storey off the survey, or a level few of its contact agree on",
     "within"),
    ("airside_touch_point",
     "AIRSIDE TOUCH POINT off the height the author's model needs there (SEATING-CONTRACT C8)",
     "within"),
)

_AT = re.compile(r"at (-?\d+\.\d+),(-?\d+\.\d+)")
#: two heights this near are one level (``airport/underside_grid.ON_LEVEL_M``)
_ON_LEVEL_M = 0.3


def check_airside_touch_point(rec) -> List[Violation]:
    """One row per airside contact vertex off its height by more than the
    file's step (``unmet``; one on a tile's edge keeps the edge's height and is
    no row)."""
    out: List[Violation] = []
    for name, lat, lon, off in (rec or {}).get("unmet") or ():
        way = Way(f"contact:{name}", "apron", f"contact:{name}", "", [], [], {"role": "apron"})
        v = Violation(grade_pct=0.0, excess_pct=0.0, distance_m=0.0, de_m=abs(float(off)),
                      way_a=way, way_b=way, pt_a=(0.0, 0.0), pt_b=(0.0, 0.0), elev_a=0.0,
                      elev_b=float(off))
        v.lat, v.lon = float(lat), float(lon)
        out.append(v)
    return out


def check_author_pad_level(rec, hard: bool) -> List[Violation]:
    """One row per fault of the sidecar's ``authored_ground`` record ``rec``
    (``None``: a patch with no such file, nothing).  ``hard``: the four
    counts, ``reading`` a / b / c / d and ``de`` how far; else the report,
    ``reading`` ``off_survey`` (``de`` = level minus survey) or ``few_agree``
    (``de`` = the share)."""
    out: List[Violation] = []
    if not isinstance(rec, dict):
        return out
    kind = "author_pad_level" if hard else "author_pad_off_survey"
    storey = float(rec.get("storey_m", 3.0))

    def row(ll, de: float, reading: str, z: float = 0.0) -> None:
        way = Way(kind, "building", f"{kind}:{reading}", "", [], [], {"role": "building"})
        v = Violation(grade_pct=0.0, excess_pct=0.0, distance_m=0.0, de_m=float(de),
                      way_a=way, way_b=way, pt_a=(0.0, 0.0), pt_b=(0.0, 0.0),
                      elev_a=z, elev_b=z)
        v.lat, v.lon = float(ll[0]), float(ll[1])
        v.reading = reading
        out.append(v)
    for p in rec.get("pads") or ():
        z = p.get("level")
        if z is None:
            continue
        # a pad no object of the author's touches has no contact to judge
        share, _n, lo, hi = p["contact"] or (1.0, 0, z, z)
        if hard:
            if p.get("own_shift"):
                row(p["ll"], 0.0, "a", z)
            if float(p.get("clash", 0.0)) > _ON_LEVEL_M:
                row(p["ll"], p["clash"], "b", z)
            if not lo <= z <= hi:
                row(p["ll"], max(lo - z, z - hi), "c", z)
        else:
            if abs(z - float(p["survey"])) > storey:
                row(p["ll"], z - float(p["survey"]), "off_survey", z)
            if share < 1.0 / 3.0:
                row(p["ll"], share, "few_agree", z)
    if hard:
        for note in rec.get("notes") or ():
            if "authored_ground_no_pad" in note and "no flat pad there" in note:
                m = _AT.search(note)
                row((float(m[1]), float(m[2])) if m else (0.0, 0.0), 0.0, "d")
    return out

"""NO STEP ALONG A ROAD OR A RAIL family ``way_step`` (docs/SEATING-CONTRACT.md
check C9, bar 0), SIDECAR-DECLARED.

The sidecar ``way_step`` names every place a mapped at-grade road or railway
steps on the solved surface (``auto_patch_v2/verify/way_step.way_steps``:
``{"kind", "way", "class", "rise_m", "over_m", "z", "lat", "lon"}``).  Every
record is one row at its height over the grade; a patch with no key reports
nothing, which is every patch built before the family."""
from __future__ import annotations

from typing import List, Tuple

from check_grade_lib.rows import Violation, Way

LAW_FAMILY_ROWS: Tuple[Tuple[str, str, str], ...] = (
    ("way_step", "STEP ALONG A MAPPED ROAD OR RAIL (SEATING-CONTRACT C9)", "within"),
)


def check_way_step(records) -> List[Violation]:
    """The family's rows (module doc)."""
    out: List[Violation] = []
    for rec in records or ():
        w = Way(f"osm:{rec.get('way')}", str(rec.get("kind")), str(rec.get("class")), "", [], [],
                {})
        z = float(rec["z"])
        v = Violation(grade_pct=0.0, excess_pct=0.0, distance_m=1.0, de_m=float(rec["over_m"]),
                      way_a=w, way_b=w, pt_a=(0.0, 0.0), pt_b=(0.0, 0.0), elev_a=z,
                      elev_b=z + float(rec["rise_m"]))
        v.lat, v.lon = float(rec["lat"]), float(rec["lon"])
        out.append(v)
    return out

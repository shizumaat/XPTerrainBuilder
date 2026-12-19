"""The finding record every check emits, and the per-category score."""

from __future__ import annotations

import math

SEVERITIES = ("minor", "major", "critical")
CATEGORIES = ("terrain", "objects", "pavement", "markings", "real_world")
WEIGHT = {"minor": 1, "major": 5, "critical": 20}
#: findings of one check kept per airport; the rest are counted
CAP_PER_CHECK = 40


def finding(
    scene,
    category: str,
    check: str,
    severity: str,
    e: float,
    n: float,
    message: str,
    regulation: str = "",
    value=None,
    limit=None,
    confidence: float = 1.0,
    **extra,
) -> dict:
    lat, lon = scene.frame.ll(e, n)
    f = {
        "category": category,
        "check": check,
        "severity": severity,
        "lat": round(float(lat), 7),
        "lon": round(float(lon), 7),
        "e": round(float(e), 1),
        "n": round(float(n), 1),
        "message": message,
        "regulation": regulation,
        "confidence": round(float(confidence), 2),
        "source": "measured",
    }
    if value is not None:
        f["value"] = _num(value)
    if limit is not None:
        f["limit"] = _num(limit)
    f.update({k: _num(v) for k, v in extra.items()})
    return f


def _num(v):
    """JSON-safe: numpy scalars to rounded floats, everything else as is."""
    try:
        import numbers

        if isinstance(v, numbers.Real) and not isinstance(v, bool):
            return round(float(v), 2)
    except (TypeError, ValueError):
        pass
    return v


def cap(findings: list) -> tuple[list, dict]:
    """Keep the worst ``CAP_PER_CHECK`` of each check; count the rest."""
    by: dict = {}
    for f in findings:
        by.setdefault(f["check"], []).append(f)
    kept, dropped = [], {}
    for chk, lst in by.items():
        lst.sort(key=lambda f: (-SEVERITIES.index(f["severity"]), -f.get("confidence", 1)))
        kept += lst[:CAP_PER_CHECK]
        if len(lst) > CAP_PER_CHECK:
            dropped[chk] = len(lst) - CAP_PER_CHECK
    return kept, dropped


def score(findings: list, dropped: dict | None = None) -> dict:
    """Per-category 0..100 score.  Each CHECK costs the weight of its worst
    finding, growing with the log of how often it fired (beyond-cap counts
    included), scaled by mean confidence: many copies of one problem are one
    problem with a wide reach, not hundreds of problems."""
    dropped = dropped or {}
    out = {}
    for cat in CATEGORIES:
        fs = [f for f in findings if f["category"] == cat]
        by: dict = {}
        for f in fs:
            by.setdefault(f["check"], []).append(f)
        pen = 0.0
        for chk, lst in by.items():
            worst = max(WEIGHT[f["severity"]] for f in lst)
            n = len(lst) + dropped.get(chk, 0)
            conf = sum(f.get("confidence", 1.0) for f in lst) / len(lst)
            pen += worst * (1.0 + math.log(n)) * conf
        counts = {s: sum(f["severity"] == s for f in fs) for s in SEVERITIES}
        out[cat] = {"score": int(round(100 * math.exp(-pen / 80.0))), **counts}
    return out

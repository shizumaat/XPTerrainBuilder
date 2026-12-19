"""THE ROW-FRAME CENSUS: every written body drawn in its placement's own
frame (issue #2405; owner 2026-12-07T20:08Z: a seat moves an object
vertically only, never horizontally; ``drawn_anchor``).

It reads the WRITTEN files (``placement_seams``' frame) and asks, per body
of every written split:

* is the body's row anchored at its placement's own point (the source
  row's ``lat, lon``; the heading is the placement's by construction)?
* is every written vertex's ``(x, z)`` -- with the authored offset the
  plan says the cut subtracted added back -- an AUTHORED vertex of the
  resource's pristine file, to the millimetre (the weld key)?

Both hold exactly when every vertex stands where the authored row put it
in plan: same anchor, same heading, same ``x, z``.  A body failing either
is an EXCEPTION (bar 0), listed with its plan distance from the row and
its worst vertex.  A body whose file carries an ANIM block is read the
same way (its offset is 0 in ``x, z`` once on the row, so the block's
compensation is nil).

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import math
import os
import typing as _t

__all__ = ["census_row_frame", "census_row_frame_lines"]

#: a body anchor within this of its placement's point is on it (m)
ON_ROW_M = 0.01


def _vts(path: str) -> "list[tuple[float, float]] | None":
    """``(x, z)`` of every ``VT`` row of one OBJ8 (``None``: unreadable)."""
    out = []
    try:
        fh = open(path, encoding="latin-1", errors="replace")
    except OSError:
        return None
    with fh:
        for line in fh:
            if not line.startswith("VT"):
                continue
            t = line.split()
            try:
                out.append((float(t[1]), float(t[3])))
            except (ValueError, IndexError):
                continue
    return out


def _pristine(root: str, resource: str, memo: dict) -> "set | None":
    """The authored ``(x, z)`` keys (mm) of ``resource`` in the pack copy:
    its ``.anchor_bak`` original where v1 left one, else the file."""
    if resource not in memo:
        path = os.path.join(root, resource)
        bak = path + ".anchor_bak"
        got = _vts(bak if os.path.isfile(bak) else path)
        memo[resource] = (None if got is None else
                          {(round(x, 3), round(z, 3)) for x, z in got})
    return memo[resource]


def _plan_m(lat0: float, lon0: float, lat1: float, lon1: float) -> float:
    return math.hypot((lat1 - lat0) * 111_195.0,
                      (lon1 - lon0) * 111_195.0 * math.cos(math.radians(lat0)))


def census_row_frame(splits: _t.Sequence[_t.Mapping[str, _t.Any]], pack_root: str,
                     *, worst: int = 12) -> dict:
    """The census over the plan's written ``splits`` (module doc)."""
    memo: dict = {}
    bodies = files = missing = 0
    rows: list[tuple[float, float, str, str]] = []
    for s in splits:
        p = s.get("placement") or {}
        if p.get("lat") is None or p.get("lon") is None:
            continue
        plat, plon = float(p["lat"]), float(p["lon"])
        authored = _pristine(pack_root, str(p.get("resource") or ""), memo)
        for b in s.get("bodies", ()) or ():
            bodies += 1
            a = b.get("anchor") or {}
            d_anchor = _plan_m(plat, plon, float(a.get("lat", plat)), float(a.get("lon", plon)))
            off = b.get("authored_offset") or (0.0, 0.0, 0.0)
            path = os.path.join(pack_root, str(b.get("new_resource") or ""))
            got = _vts(path) if os.path.isfile(path) else None
            if got is None or authored is None:
                missing += 1
                if d_anchor > ON_ROW_M:
                    rows.append((d_anchor, float("nan"), str(b.get("new_resource")),
                                 str(b.get("anchor_reason") or "")))
                continue
            files += 1
            off_vts = sum(1 for x, z in got
                          if (round(x + float(off[0]), 3), round(z + float(off[2]), 3))
                          not in authored)
            if d_anchor > ON_ROW_M or off_vts:
                rows.append((d_anchor, float(off_vts), str(b.get("new_resource")),
                             str(b.get("anchor_reason") or "")))
    rows.sort(key=lambda r: (-r[0], -(r[1] if r[1] == r[1] else 0.0)))
    return {"bodies": bodies, "files_read": files, "files_missing": missing,
            "exceptions": len(rows),
            "off_row": sum(1 for r in rows if r[0] > ON_ROW_M),
            "off_vertices": sum(1 for r in rows if r[1] == r[1] and r[1] > 0),
            "worst": [(round(d, 3), (None if n != n else int(n)), res, why[:70])
                      for d, n, res, why in rows[:worst]]}


def census_row_frame_lines(c: _t.Mapping[str, _t.Any]) -> list[str]:
    """:func:`census_row_frame`'s bar as printed lines."""
    n = int(c.get("exceptions", 0))
    out = [f"   #2405 ROW FRAME ({c['bodies']} body(ies), {c['files_read']} file(s) read"
           + (f", {c['files_missing']} not readable" if c.get("files_missing") else "")
           + f"): bodies off their placement's anchor {c.get('off_row', 0)}, with a "
           f"vertex off the authored x, z {c.get('off_vertices', 0)} -- exceptions "
           f"{n} (bar 0)" + ("" if not n else "   *** #2405 VIOLATED ***")]
    for d, k, res, why in c.get("worst", ()):
        out.append(f"      {d:9.3f} m  {k if k is not None else '?'} vertex(es)  {res}  {why}")
    return out

"""OUR OUTPUT, RE-SAVED BY ANOTHER PROGRAM — a DSF that names the split
bodies this writer minted is mapped back to their source objects before it
may become the pack's original (issue #2367).

THE FAILURE.  A user opens a pack this app wrote in WED and saves it: the
new DSF names our ``<stem>__b<k>_<tag>.obj`` bodies as if they were the
pack's own objects (WED imports every placed object, and drops our
ownership mark).  The next build adopted that file as the pack's original
(row D5) and its write then removed the bodies the original now named —
KSEZ, 2026-11-22: 88 missing definitions, X-Plane refused the pack, and
"restore originals" would have put the same broken file back.

THE RULE, general to every pack: **the original never names our bodies.**
Wherever a DSF is about to serve as the original — the user's re-save
(``backup_state`` row D9) or a backup already adopted from one — every
body row is first put back on the object it was cut from:

* the SOURCE is the body's name without its suffix (``obj8_split``'s
  naming, ``pack_trees.body_base``);
* the PLACEMENT is the source row of the older original the body came
  from (``reference``: the backup the re-save replaced, or the newest
  retired backup that names no body), copied verbatim, so the object
  stands exactly as its author placed it.  The body's anchor offset is
  read from its file's head (``obj8_split.head_offset``) when the file
  is still there, else solved from the reference: every row of one body
  NAME carries one offset (the name is keyed on it);
* a body whose source row is not in the reference (the user moved it in
  WED) but whose file gives the offset is placed at the anchor that
  offset implies; every other body row is left as it is and counted —
  the pack's missing-art check then names it, never a silent drop;
* every body of one source placement becomes ONE row of the source.

Everything else the user changed is kept byte for byte.  The re-save is
kept beside the DSF as ``<name>.resaved-<UTC>``; the backup it supersedes
as ``.anchor_bak.superseded-<UTC>`` (owner Q1: never deleted).
"""
from __future__ import annotations

import dataclasses as _dc
import glob
import math
import os
import shutil
import tempfile
import typing as _t

from ..geom.place_matrix import authored_ll, xplane_m_per_deg
from ..model.placement import BACKUP_SUFFIX, KIND_MSL, KIND_ON_GROUND
from . import backup_state as _bs
from .dsf_additions import def_insert_at
from .dsf_rows import placement_rows
from .obj8_split import head_offset, is_minted_body
from .pack_art import declared_definitions, omit_definitions, unused_definitions
from .pack_trees import body_base

__all__ = ["mend"]

#: a reference row within this of the anchor a body implies is its source
TOL_M = 0.5
#: ... plus this share of the offset's length: the head prints the offset
#: to the millimetre and the frame's scale drifts with latitude, so a
#: body 236 m from its anchor reads back 0.6-0.8 m off (KRDU, MEASURED
#: 2026-12-08: 65 of 149 rows, every one at 0.3 % of its offset)
REL_TOL = 0.005
#: ... at a heading within this (WED keeps six decimals of a degree)
HDG_TOL_DEG = 0.05
#: the farthest a body's anchor may stand from its source's when the
#: source file cannot be read for its own extent
FALLBACK_RADIUS_M = 300.0


@_dc.dataclass(frozen=True)
class _Unsplit:
    """What :func:`_unsplit_text` did."""

    #: body rows put back on their source
    mapped: int = 0
    #: ... of them, at the reference's own row
    from_reference: int = 0
    #: source rows written (the bodies of one placement collapse to one)
    sources: int = 0
    #: body rows left as they were: no reference row, no file to read
    unresolved: tuple[str, ...] = ()
    #: body definitions the text no longer declares
    defs_dropped: int = 0

    @property
    def changed(self) -> bool:
        return bool(self.mapped)


@_dc.dataclass(frozen=True)
class _Mended:
    """What :func:`mend` did to one DSF."""

    dsf_path: str
    #: "resaved" (the live DSF was the re-save) | "backup" (the backup was)
    which: str
    unsplit: _Unsplit
    superseded: str = ""
    preserved: str = ""

    def line(self) -> str:
        """One sentence for the build log."""
        name = os.path.basename(self.dsf_path)
        u = self.unsplit
        what = ("was re-saved in another program from this app's output"
                if self.which == "resaved" else
                "had been kept as the original from a re-save of this "
                "app's output")
        out = (f"{name} {what} and named {u.mapped + len(u.unresolved)} of "
               f"its split object files; {u.mapped} were put back on the "
               f"{u.sources} original object(s) they came from, so the "
               f"scenery file names only installed objects")
        if u.unresolved:
            out += (f"; {len(u.unresolved)} could not be traced back "
                    f"(first: {u.unresolved[0]})")
        if self.preserved:
            out += f"; your file was kept as {os.path.basename(self.preserved)}"
        return out


# ── the text ────────────────────────────────────────────────────────────

class _Row(_t.NamedTuple):
    line: int
    lon: float
    lat: float
    hdg: float
    toks: tuple[str, ...]


def _rows_by_def(lines: _t.Sequence[str]) -> dict[int, list[_Row]]:
    out: dict[int, list[_Row]] = {}
    for _o, i, toks in placement_rows(lines):
        hi = 4 if toks[0] == KIND_ON_GROUND else 5
        hdg = float(toks[hi]) if len(toks) > hi else 0.0
        out.setdefault(int(toks[1]), []).append(
            _Row(i, float(toks[2]), float(toks[3]), hdg, tuple(toks)))
    return out


def _metres(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    ml, mo = xplane_m_per_deg(a_lat)
    return math.hypot((b_lat - a_lat) * ml, (b_lon - a_lon) * mo)


def _hdg_close(a: float, b: float) -> bool:
    return abs((a - b + 180.0) % 360.0 - 180.0) <= HDG_TOL_DEG


def _source_anchor(r: _Row, off: _t.Sequence[float]) -> tuple[float, float]:
    """The ``(lat, lon)`` whose placement puts the authored point ``off``
    at the body's anchor: ``authored_ll`` inverted by iteration."""
    lat, lon = r.lat, r.lon
    for _ in range(3):
        la, lo = authored_ll(lat, lon, r.hdg, off[0], off[2])
        lat, lon = lat + r.lat - la, lon + r.lon - lo
    return lat, lon


def _offset_from(src: _Row, body: _Row) -> tuple[float, float, float]:
    """The authored offset that puts ``body``'s anchor at ``src``'s
    (``placement_file.authored_offset``'s map: east = x cos h - z sin h,
    north = -(x sin h + z cos h), inverted)."""
    ml, mo = xplane_m_per_deg(src.lat)
    e, n = (body.lon - src.lon) * mo, (body.lat - src.lat) * ml
    h = math.radians(body.hdg)
    return (e * math.cos(h) - n * math.sin(h), 0.0,
            -e * math.sin(h) - n * math.cos(h))


def _radius(pack_root: str, source: str) -> float:
    """The source object's horizontal extent (its farthest vertex): the
    farthest a body's anchor can stand from its own."""
    best = 0.0
    try:
        with open(os.path.join(pack_root, source), "r", encoding="utf-8",
                  errors="replace") as fh:
            for raw in fh:
                if raw.startswith("VT"):
                    t = raw.split()
                    try:
                        best = max(best, math.hypot(float(t[1]), float(t[3])))
                    except (ValueError, IndexError):
                        continue
    except OSError:
        return FALLBACK_RADIUS_M
    return best + 2.0 * TOL_M if best else FALLBACK_RADIUS_M


def _tol(off: _t.Sequence[float]) -> float:
    return TOL_M + REL_TOL * math.hypot(off[0], off[2])


def _match(refs: _t.Sequence[_Row], lat: float, lon: float, hdg: float,
           tol: float = TOL_M) -> "int | None":
    """The reference row standing at ``(lat, lon, hdg)``, or ``None``."""
    best, at = tol, None
    for j, s in enumerate(refs):
        if _hdg_close(s.hdg, hdg):
            d = _metres(lat, lon, s.lat, s.lon)
            if d <= best:
                best, at = d, j
    return at


def _solve_offset(rows: _t.Sequence[_Row], refs: _t.Sequence[_Row],
                  radius: float) -> "tuple[float, float, float] | None":
    """The one offset that puts the most of ``rows`` (every row of one body
    NAME) on a reference row of their source; ties go to the shortest."""
    first = rows[0]
    best: tuple | None = None
    for s in refs:
        if not _hdg_close(s.hdg, first.hdg) or \
                _metres(s.lat, s.lon, first.lat, first.lon) > radius:
            continue
        off = _offset_from(s, first)
        fits = sum(1 for r in rows
                   if _match(refs, *_source_anchor(r, off), r.hdg,
                             _tol(off)) is not None)
        key = (fits, -math.hypot(off[0], off[2]))
        if best is None or key > best[0]:
            best = (key, off)
    return best[1] if best else None


def _computed(r: _Row, lat: float, lon: float, off: _t.Sequence[float],
              idx: int) -> str:
    """A body row put back on its source at the anchor ``off`` implies."""
    t = list(r.toks)
    t[1], t[2], t[3] = str(idx), f"{lon:.9f}", f"{lat:.9f}"
    if t[0] == KIND_MSL:
        t[4] = f"{float(t[4]) - float(off[1]):.4f}"
    return " ".join(t)


def _eol(line: str) -> str:
    return line[len(line.rstrip("\r\n")):] or "\n"


def _minted(defs: _t.Sequence[str], pack_root: str) -> dict[int, str]:
    """The object definitions naming a body this writer minted: the name,
    and the file is gone or carries the writer's ``CUT_MARK``."""
    out = {}
    for i, p in enumerate(defs):
        path = os.path.join(pack_root, p)
        if body_base(p) != p and (not os.path.isfile(path)
                                  or is_minted_body(path)):
            out[i] = p
    return out


def _refs_by_source(reference: str | None) -> dict[str, list[_Row]]:
    lines = reference.splitlines() if reference else []
    if not lines:
        return {}
    defs = declared_definitions(lines)["object"]
    out: dict[str, list[_Row]] = {}
    for j, rows in _rows_by_def(lines).items():
        out.setdefault(defs[j], []).extend(rows)
    return out


def _unsplit_text(text: str, pack_root: str, reference: str | None = None
                 ) -> tuple[str, _Unsplit]:
    """THE MAPPING (pure but for reading the pack's object files): ``text``
    with every row of a body this writer minted put back on its source
    object (module doc).  ``reference`` is the dump text of the original
    the bodies were cut from, or ``None``."""
    lines = text.splitlines(keepends=True)
    defs = declared_definitions(lines)["object"]
    minted = _minted(defs, pack_root)
    if not minted:
        return text, _Unsplit()
    by_def = _rows_by_def(lines)
    refs = _refs_by_source(reference)
    index = {p: i for i, p in enumerate(defs)}
    added: list[str] = []
    # the source placements standing in the text, so none is written twice
    placed = {p: [(r.lat, r.lon, r.hdg) for r in by_def.get(i, [])]
              for i, p in enumerate(defs) if i not in minted}
    replace: dict[int, str] = {}
    drop: set[int] = set()
    mapped = from_ref = sources = 0
    unresolved: list[str] = []
    for i, name in minted.items():
        rows = by_def.get(i, [])
        source = body_base(name)
        src_refs = refs.get(source, [])
        off = head_offset(os.path.join(pack_root, name))
        from_file = off is not None
        if off is None and rows and src_refs:
            off = _solve_offset(rows, src_refs, _radius(pack_root, source))
        for r in rows:
            j = None
            if off is not None:
                lat, lon = _source_anchor(r, off)
                j = _match(src_refs, lat, lon, r.hdg, _tol(off))
            if j is None and not from_file:
                unresolved.append(name)
                continue
            if j is not None:
                lat, lon = src_refs[j].lat, src_refs[j].lon
            mapped += 1
            from_ref += j is not None
            if any(_metres(lat, lon, a, b) <= TOL_M and _hdg_close(h, r.hdg)
                   for a, b, h in placed.get(source, [])):
                drop.add(r.line)           # its source row is there already
                continue
            if source not in index:
                index[source] = len(defs) + len(added)
                added.append(source)
            n = index[source]
            if j is not None:
                t = src_refs[j].toks
                replace[r.line] = " ".join((t[0], str(n)) + t[2:])
            else:
                replace[r.line] = _computed(r, lat, lon, off, n)
            placed.setdefault(source, []).append((lat, lon, r.hdg))
            sources += 1
    if not mapped:
        return text, _Unsplit(unresolved=tuple(unresolved))
    out = [(replace[k] + _eol(ln)) if k in replace else ln
           for k, ln in enumerate(lines) if k not in drop]
    if added:
        at = def_insert_at(out, "OBJECT_DEF")
        out[at:at] = [f"OBJECT_DEF {p}\n" for p in added]
    new = "".join(out)
    keep = set(defs) - set(minted.values())
    new, counts = omit_definitions(new, unused_definitions(new, keep=keep))
    return new, _Unsplit(mapped, from_ref, sources, tuple(unresolved),
                        counts.get("object_defs", 0))


# ── the files ───────────────────────────────────────────────────────────

def _reference_backup(dsf_path: str, exclude: str = "") -> str:
    """The newest original of ``dsf_path`` that names no body of ours: the
    backup itself, else the newest retired one (``.superseded-<UTC>``);
    ``""`` when there is none.  ``exclude`` is never the answer."""
    backup = dsf_path + BACKUP_SUFFIX
    retired = sorted(glob.glob(glob.escape(backup) + _bs.SUPERSEDED_INFIX + "*"),
                     reverse=True)
    for p in [backup] + retired:
        if p != exclude and os.path.isfile(p) and not _bs.names_body_files(p):
            return p
    return ""


def _read_dump(dsf: str, text_path: str, tool: str) -> str:
    from .dsf_dump import dump
    dump(dsf, text_path, tool)
    with open(text_path, "r", encoding="utf-8", errors="surrogateescape") as fh:
        return fh.read()


def _unsplit_file(src: str, pack_root: str, reference: str, tool: str,
                  work: str) -> tuple[str, _Unsplit]:
    """``src`` mapped back and encoded to a DSF in ``work``; ``("", u)``
    when nothing changed."""
    from .dsf_write import encode
    text = _read_dump(src, os.path.join(work, "src.text"), tool)
    ref = (_read_dump(reference, os.path.join(work, "ref.text"), tool)
           if reference else None)
    new, u = _unsplit_text(text, pack_root, ref)
    if not u.changed:
        return "", u
    out_text = os.path.join(work, "mapped.text")
    with open(out_text, "w", encoding="utf-8", errors="surrogateescape",
              newline="\n") as fh:
        fh.write(new)
    return encode(out_text, os.path.join(work, "mapped.dsf"), tool), u


def _replace(src: str, dest: str) -> None:
    tmp = dest + ".o4tmp"
    shutil.copy2(src, tmp)
    os.replace(tmp, dest)


def mend(pack_root: str, dsf_path: str, tool: str) -> _Mended | None:
    """THE RULE for one DSF (module doc); ``None`` when there is nothing
    to mend or the mapping changes nothing.  The caller holds the pack's
    write lock.  Raises what DSFTool raises."""
    if not dsf_path or not os.path.isfile(dsf_path) or not tool:
        return None
    v = _bs.classify_dsf(dsf_path)
    backup = dsf_path + BACKUP_SUFFIX
    if v.state is _bs.State.DERIVED:
        which, src = "resaved", dsf_path
        reference = _reference_backup(dsf_path)
    elif _bs.names_body_files(backup):
        which, src = "backup", backup
        reference = _reference_backup(dsf_path, exclude=backup)
    else:
        return None
    work = tempfile.mkdtemp(prefix="o4_unsplit_")
    try:
        mapped, u = _unsplit_file(src, pack_root, reference, tool, work)
        if not mapped:
            return None
        preserved = superseded = ""
        if which == "resaved":
            preserved = _bs.preserve_live_copy(v, infix=_bs.RESAVED_INFIX)
        if os.path.isfile(backup):
            superseded = _bs.adopt(_dc.replace(v, backup=backup),
                                   original=mapped)
        else:
            _replace(mapped, backup)
        if which == "resaved" or v.state is _bs.State.PRISTINE:
            # the live file IS the mapped original now (row D3): it loads,
            # and the next write starts from it
            _replace(mapped, dsf_path)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    _bs.invalidate_memo()
    return _Mended(dsf_path, which, u, superseded, preserved)

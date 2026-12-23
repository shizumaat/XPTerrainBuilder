"""§44 THE PAVEMENT BORROW — a custom pack whose apt.dat authored (next
to) no pavement borrows the Global Airports block's pavement, and its
boundary when it has none (owner RULINGS 2026-09-15f; spec §44).

THE DEFECT (LGAV, the owner's tile build 2026-09-14).  The FlyTampa LGAV
pack authors its pavement as IMAGERY — 41 draped ``Ground_*.obj`` pages
declared ``ATTR_layer_group_draped markings -2``, which §42's gate
rightly refuses — and its apt.dat carries just two row-110 polygons,
both runway-length strips (369,545 m²).  The engine's precedence rule
("a Custom Scenery pack carrying the airport WITH row-110 pavement
wins") saw pavement, and LGAV was graded with ZERO taxiways and ZERO
aprons: every apron object on raw 30 m DEM.  The Global Airports block
for LGAV carries 63 pavement polygons (2,409,902 m² as a union) and one
row-130 boundary; the custom block's pavement covers 1.3 % of it.

THE LAW, in two halves:

* :func:`decide` — THE TRIGGER, called from the ONE derivation site
  (``pack.select_pack``; §44 (5)).  ``coverage = area(custom ∩ global) /
  area(global)`` of the two row-110 unions, measured in the airport frame
  (metres) built from the CUSTOM block's reference point — the borrow
  never moves the frame.  Under ``law.structures.load
  .pavement_borrow_coverage_max`` (0.25) the pack BORROWS.  A custom
  block with no row-110 rows has coverage 0 and borrows; no Global block
  → nothing borrowed; the key at 0 never borrows, at 1 always does when a
  Global block exists.
* :func:`compose` — THE COMPOSITION, called from the ONE parse site
  (``load.load_with_report``).  The Global block's row-110 polygons are
  parsed by the SAME parser and APPENDED to the custom block's own
  (borrowing ADDS, never removes: LGAV's two strips are real pavement and
  §40 classifies them as the runway's; overlaps are the planar
  partition's business, as they already are among Global's own 63), and
  the Global row-130 boundary is taken ONLY when the custom block has
  none.  NOT borrowed: runways, lines, the taxi network, startups,
  metadata, the DSF — the pack stays the pack (§44 (1), (3)).
* :func:`yield_to_scenery` — THE SCENERY STAGE of the same decision
  (owner RULINGS 2026-10-20al (1), #1160), called from the ONE place the
  pack's scenery is read (``load.load_with_report``, after the DSF pages
  and the §42 object bodies).  The pack's own pavement is its row-110
  polygons ∪ the draped pavement SOURCES its scenery supplies (never a
  §60 gap sheet, 20bb); at or above the same key the borrow is
  WITHDRAWN.  KATL: 0 row-110 rows, 223 ``.pol`` pages covering 85 % of
  Global's union — the borrowed polygons made classify drop those pages
  as overlays (``classify/evidence._dsf_pavements``) and Global governed.

The Global apt.dat is 383 MB and both halves need its block, so the
block read is memoised on ``(path, icao, size, mtime)`` — one scan per
build, the one ``find_apt_dat`` no longer pays for a custom pack that
wins outright.
"""
from __future__ import annotations

import dataclasses as _dc
import functools
import os
import typing as _t

from ..model.airport import Surface
from ..model.frame import Frame
from . import apt_dat as _apt

__all__ = ["BorrowDecision", "BorrowResult", "decide", "compose",
           "yield_to_scenery", "taxi_sizes", "size_stamp", "global_block", "find_global_block",
           "BORROWED_SOURCE", "counts_as_pavement"]

#: what a borrowed :class:`~..model.airport.Pavement` /
#: :class:`~..model.airport.Boundary` says of itself (§44 (3))
BORROWED_SOURCE = "global_airports"


@_dc.dataclass(frozen=True)
class BorrowDecision:
    """What ``select_pack`` decided.  ``apt_dat_path`` is ``""`` when
    nothing is borrowed — the only field a consumer needs to test."""

    apt_dat_path: str = ""
    block_sha256: str = ""
    #: ``"coverage"`` when the borrow fired, else why it did not
    reason: str = ""
    coverage: float = 0.0
    custom_pavements: int = 0
    global_pavements: int = 0
    coverage_max: float = 0.0
    #: #1160: the draped pavement sources the pack's SCENERY supplied and
    #: the coverage with them counted (``None`` until the scenery stage
    #: measured it — it measures only a borrow stage 1 decided)
    scenery_pavements: int = 0
    scenery_coverage: float | None = None


@_dc.dataclass(frozen=True)
class BorrowResult:
    """What ``compose`` did: the airport block with the borrowed records
    appended, and the census §44 (4) reports."""

    airport: _apt.AptAirport
    custom_pavements: int = 0
    borrowed_pavements: int = 0
    borrowed_boundary: bool = False
    decision: BorrowDecision = _dc.field(default_factory=BorrowDecision)

    @property
    def borrowed(self) -> bool:
        return bool(self.decision.apt_dat_path)

    @property
    def withdrawn(self) -> bool:
        """The scenery stage WITHDREW the borrowed pavement (#1160): the
        pack's own draped pavement covers Global's at or above the key.
        A borrowed BOUNDARY can outlive it (:func:`yield_to_scenery`)."""
        d = self.decision
        return (self.borrowed_pavements == 0 and d.scenery_coverage is not None
                and d.scenery_coverage >= d.coverage_max)

    def record(self, pack_name: str) -> dict[str, _t.Any]:
        """``report.load.pavement_source`` (§44 (4))."""
        d = self.decision
        return {"pack": pack_name,
                "borrowed_from": d.apt_dat_path or None,
                "coverage": round(d.coverage, 6),
                "custom_pavements": self.custom_pavements,
                "borrowed_pavements": self.borrowed_pavements,
                "borrowed_boundary": self.borrowed_boundary,
                "reason": d.reason,
                "coverage_max": d.coverage_max,
                "scenery_pavements": d.scenery_pavements,
                "scenery_coverage": (None if d.scenery_coverage is None
                                     else round(d.scenery_coverage, 6))}

    def line(self, icao: str) -> str:
        """THE ONE log line (§44 (4)); ``""`` when nothing was borrowed
        and the scenery stage did not withdraw a borrow (#1160)."""
        d = self.decision
        if self.withdrawn:
            tail = (f"only the row-130 BOUNDARY is BORROWED from {d.apt_dat_path} "
                    "(the pack authors none; §44 (3), #1671)"
                    if self.borrowed_boundary else "nothing BORROWED (§44, #1160)")
            return (f"{icao}: the pack's apt.dat carries {self.custom_pavements} "
                    f"pavement(s) covering {100 * d.coverage:.1f} % of Global "
                    f"Airports' {d.global_pavements}, but its scenery's "
                    f"{d.scenery_pavements} draped pavement(s) bring it to "
                    f"{100 * d.scenery_coverage:.1f} % (>= "
                    f"{100 * d.coverage_max:.0f} %): the pack's own pavement "
                    f"stands, {tail}")
        if not self.borrowed:
            return ""
        what = "pavement + boundary" if self.borrowed_boundary else "pavement"
        return (f"{icao}: the pack's apt.dat carries {self.custom_pavements} "
                f"pavement(s) covering {100 * d.coverage:.1f} % of Global "
                f"Airports' {d.global_pavements} "
                f"(< {100 * d.coverage_max:.0f} %): {what} BORROWED from "
                f"{d.apt_dat_path} (§44)")


# ── the block read, memoised ─────────────────────────────────────────────

def _stamp(path: str) -> tuple[int, float]:
    st = os.stat(path)
    return (st.st_size, st.st_mtime)


@functools.lru_cache(maxsize=8)
def _block_cached(path: str, icao: str,
                  _stamp_: tuple[int, float]) -> tuple[str, ...] | None:
    lines = _apt.read_airport_block(path, icao)
    return tuple(lines) if lines else None


def global_block(path: str, icao: str) -> list[str] | None:
    """``icao``'s block in the Global Airports file, read once per build
    (the file is 383 MB; both halves of §44 need the same block)."""
    try:
        lines = _block_cached(path, icao.upper(), _stamp(path))
    except OSError:
        return None
    return list(lines) if lines else None


def find_global_block(xplane_root: str, icao: str,
                      exclude: str = "") -> tuple[str, list[str] | None]:
    """``(path, block)`` of the first Global Airports candidate carrying
    ``icao`` (``apt_dat.global_candidates`` order), ``("", None)`` when
    none does.  The has-check and the read are the SAME walk — asking
    twice would scan 383 MB twice (single-pass principle)."""
    for p in _apt.global_candidates(xplane_root):
        if not os.path.isfile(p):
            continue
        if exclude and os.path.realpath(p) == os.path.realpath(exclude):
            continue
        b = global_block(p, icao)
        if b:
            return p, b
    return "", None


# ── (2) the trigger ──────────────────────────────────────────────────────

def _to_xy(frame: Frame) -> _t.Callable[[float, float], tuple[float, float]]:
    """§46 (9) census row 2: apt.dat row-110 rings are INPUT — the ENTRY
    projection, never the exact one."""
    return frame.entry()


def _union_xy(rings: _t.Iterable[tuple[_t.Sequence, _t.Sequence]]):
    """The union of ``(outer, holes)`` rings already in metres, or
    ``None`` when empty."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    polys = []
    for ext, holes in rings:
        if len(ext) < 3:
            continue
        poly = Polygon(ext, [h for h in holes if len(h) >= 3])
        if not poly.is_valid:
            poly = poly.buffer(0)
        if not poly.is_empty:
            polys.append(poly)
    if not polys:
        return None
    u = unary_union(polys)
    return None if u.is_empty else u


def counts_as_pavement(surface: int) -> bool:
    """Whether a row-110 polygon of this surface code is pavement the pack
    supplies (issue #1687): a TRANSPARENT polygon (code 15) paints and
    grades nothing — classify drops it — so it covers nothing either.
    KIND (DominicDesignTeam) authors every row-110 polygon transparent and
    read 0.966 coverage, so the borrow never fired."""
    return int(surface) != int(Surface.TRANSPARENT)


def _union(pavements: _t.Sequence[_apt.AptPavement],
           to_xy: _t.Callable[[float, float], tuple[float, float]]):
    """The row-110 union in the airport frame, or ``None`` when empty;
    transparent polygons are not counted (:func:`counts_as_pavement`)."""
    return _union_xy(
        ([to_xy(lo, la) for lo, la in p.rings[0]],
         [[to_xy(lo, la) for lo, la in r] for r in p.rings[1:]])
        for p in pavements if counts_as_pavement(p.surface))


def _covered(own, gu) -> float:
    """``area(own ∩ gu) / area(gu)``; ``1.0`` for a degenerate ``gu``,
    ``0.0`` for no ``own``."""
    if gu is None or gu.area <= 0.0:
        return 1.0
    if own is None:
        return 0.0
    try:
        inter = own.intersection(gu)
    except Exception:                       # GEOS on a pathological ring
        inter = own.buffer(0).intersection(gu.buffer(0))
    return float(inter.area) / float(gu.area)


def coverage_of(custom: _apt.AptAirport, glob: _apt.AptAirport,
                frame: Frame) -> float:
    """``area(custom ∩ global) / area(global)`` in ``frame``'s metres.
    ``0.0`` when the custom block has no pavement; ``1.0`` when the
    Global union is degenerate (nothing to borrow against)."""
    to_xy = _to_xy(frame)
    return _covered(_union(custom.pavements, to_xy),
                    _union(glob.pavements, to_xy))


def decide(xplane_root: str, icao: str, custom_apt_path: str,
           law) -> BorrowDecision:
    """§44 (2), at the ONE derivation site.  ``law`` is the airport's
    :class:`~...law.Law`; ``custom_apt_path`` the selected custom pack's
    apt.dat.  Never raises: a block that cannot be read or projected
    borrows nothing."""
    cmax = float(law.tables.structures.load.pavement_borrow_coverage_max)
    if cmax <= 0.0:
        return BorrowDecision(reason="coverage_max 0: the borrow is off",
                              coverage_max=cmax)
    gpath, gblock = find_global_block(xplane_root, icao,
                                      exclude=custom_apt_path)
    if not gblock:
        return BorrowDecision(reason="no Global Airports block",
                              coverage_max=cmax)
    cblock = _apt.read_airport_block(custom_apt_path, icao)
    if not cblock:
        return BorrowDecision(reason="no custom block", coverage_max=cmax)
    try:
        custom = _apt.parse_airport_block(cblock)
        glob = _apt.parse_airport_block(gblock)
        from ..law.tables import identity_dp, input_quantum_m
        # THE CUSTOM BLOCK'S FRAME — the borrow does not move it (§44 (2))
        frame = Frame(icao.upper(), custom.reference_point(), identity_dp(law),
                      input_quantum_m=input_quantum_m(law))
        cov = coverage_of(custom, glob, frame)
    except Exception as exc:                # a block v2 cannot project
        return BorrowDecision(reason=f"not measurable: {exc}",
                              coverage_max=cmax)
    common = dict(coverage=cov, custom_pavements=len(custom.pavements),
                  global_pavements=len(glob.pavements), coverage_max=cmax)
    if cov >= cmax:
        return BorrowDecision(reason="coverage at or above the key", **common)
    return BorrowDecision(apt_dat_path=gpath,
                          block_sha256=_apt.block_sha256(gblock),
                          reason="coverage", **common)


# ── (3) the composition ──────────────────────────────────────────────────

def compose(decision: BorrowDecision, icao: str,
            apt: _apt.AptAirport) -> BorrowResult:
    """§44 (3), at the ONE parse site.  The Global block's row-110
    polygons appended to ``apt``'s own (re-indexed so every id stays
    unique) and its row-130 boundary taken ONLY when ``apt`` has none.
    Nothing else of the Global block is read."""
    n_custom = len(apt.pavements)
    if not decision.apt_dat_path:
        return BorrowResult(apt, n_custom, 0, False, decision)
    gblock = global_block(decision.apt_dat_path, icao)
    if not gblock:
        return BorrowResult(apt, n_custom, 0, False,
                            _dc.replace(decision, apt_dat_path="",
                                        block_sha256="",
                                        reason="the Global block vanished"))
    glob = _apt.parse_airport_block(gblock)
    borrowed = tuple(_dc.replace(p, index=n_custom + k)
                     for k, p in enumerate(glob.pavements))
    boundaries = apt.boundaries
    took_boundary = False
    if not boundaries and glob.boundaries:
        boundaries = (_dc.replace(glob.boundaries[0], index=0),)
        took_boundary = True
    return BorrowResult(
        _dc.replace(apt, pavements=apt.pavements + borrowed,
                    boundaries=boundaries),
        n_custom, len(borrowed), took_boundary, decision)


# ── the taxiway sizes (owner RULINGS 2026-12-23l) ───────────────────────

#: a pack taxi segment is X-Plane's own where the two centrelines lie this
#: near (two parallel taxiways never stand so close) ...
_SAME_TAXIWAY_M = 12.0
#: ... and run within this angle of each other,
_SAME_HEADING_DEG = 30.0
#: read at this spacing along it, on at least this share of its length
_MATCH_STATION_M = 10.0
_MATCH_SHARE_MIN = 0.5


#: ``taxi_routes``' ``size_from`` of a size the converter only guessed
_GUESSED_SIZES = frozenset(("neighbour", "default"))


def _states_size(apt: _apt.AptAirport, apt_path: str,
                 sources: _t.Callable[[], dict | None]) -> _t.Callable[[_apt.AptTaxiEdge], bool]:
    """Whether a taxi segment's size letter is STATED (owner RULINGS
    2026-12-23l) -- THE ONE TEST.  In an msfs2xp pack, told by the
    generator line (the apt.dat's second), it is where the pack's own file
    says (``sources``) what the size was taken from and that is no guess: MSFS has no
    taxiway size, and a converter that says nothing took it from the path
    width.  Any other pack's letters are its author's."""
    try:
        with open(apt_path, "r", encoding="utf-8", errors="replace") as fh:
            fh.readline()
            generator = fh.readline()
    except OSError:
        generator = ""
    if "generated by msfs2xp" not in generator.lower():
        return lambda e: True
    said = sources()
    if said is None:
        return lambda e: False
    at = {n.id: (round(n.lon, 8), round(n.lat, 8)) for n in apt.taxi_nodes.values()}
    return lambda e: said.get(frozenset((at.get(e.a), at.get(e.b))), "default") \
        not in _GUESSED_SIZES


def _taxi_letter_of(edge: _apt.AptTaxiEdge) -> str:
    return edge.kind.split("_", 1)[1] if edge.kind.startswith("taxiway_") else ""


def _edge_ends(apt: _apt.AptAirport, edges: _t.Sequence[_apt.AptTaxiEdge], to_xy):
    """``(n, 2, 2)`` metres: the two ends of every edge."""
    import numpy as np
    xy = {n.id: to_xy(n.lon, n.lat) for n in apt.taxi_nodes.values()}
    return np.asarray([[xy[e.a], xy[e.b]] for e in edges], dtype=float).reshape(-1, 2, 2)


def taxi_sizes(apt: _apt.AptAirport, apt_path: str, xplane_root: str,
               frame: Frame, sources: _t.Callable[[], dict | None] = lambda: None
               ) -> _apt.AptAirport:
    """``apt`` with each taxi segment's size letter from EVIDENCE: the row's
    own where it is stated (:func:`_states_size`), else the
    letter X-Plane's own version of the airport gives the same taxiway --
    matched by position (the constants above), the letter most of the
    segment's length reads.  A segment neither letters is left without one
    (``classify/taxi_letter`` then continues the connected taxiway's, else
    reads the pavement width).  ``sources``: the pack's own word on where its
    sizes are from (``authored_ground.taxi_size_sources``)."""
    import numpy as np
    import shapely
    from shapely.strtree import STRtree

    stated = _states_size(apt, apt_path, sources)
    edges = [e if e.kind == "runway" or stated(e) else _dc.replace(e, kind="taxiway")
             for e in apt.taxi_edges]
    need = [i for i, e in enumerate(edges)
            if e.kind != "runway" and not _taxi_letter_of(e)
            and e.a in apt.taxi_nodes and e.b in apt.taxi_nodes]
    block = find_global_block(xplane_root, apt.icao, exclude=apt_path)[1] if need else None
    if block:
        glob = _apt.parse_airport_block(block)
        theirs = [e for e in glob.taxi_edges if _taxi_letter_of(e)
                  and e.a in glob.taxi_nodes and e.b in glob.taxi_nodes]
        to_xy = _to_xy(frame)
        ours = _edge_ends(apt, [edges[i] for i in need], to_xy)
        ends = _edge_ends(glob, theirs, to_xy)
        tree = STRtree(shapely.linestrings(ends))
        d, dg = ours[:, 1] - ours[:, 0], ends[:, 1] - ends[:, 0]
        length, lg = np.hypot(*d.T), np.hypot(*dg.T)
        n = np.maximum(1, np.ceil(length / _MATCH_STATION_M).astype(int))
        who = np.repeat(np.arange(len(need)), n)
        t = np.concatenate([(np.arange(k) + 0.5) / k for k in n])
        pts = shapely.points(ours[who, 0] + t[:, None] * d[who])
        p, g = tree.query(pts, predicate="dwithin", distance=_SAME_TAXIWAY_M)
        cos = np.abs((d[who[p]] * dg[g]).sum(axis=1)) / np.maximum(
            length[who[p]] * lg[g], 1e-9)
        ok = cos >= np.cos(np.radians(_SAME_HEADING_DEG))
        p, g = p[ok], g[ok]
        order = np.lexsort((shapely.distance(pts[p], tree.geometries[g]), p))
        first = order[np.unique(p[order], return_index=True)[1]]
        votes: dict[int, dict[str, int]] = {}
        for k in first:
            box = votes.setdefault(int(who[p[k]]), {})
            letter = _taxi_letter_of(theirs[int(g[k])])
            box[letter] = box.get(letter, 0) + 1
        for j, box in votes.items():
            if sum(box.values()) >= _MATCH_SHARE_MIN * n[j]:
                letter = max(box, key=lambda x: (box[x], x))
                edges[need[j]] = _dc.replace(edges[need[j]], kind=f"taxiway_{letter}",
                                             size_source="global")
    return _dc.replace(apt, taxi_edges=tuple(edges))


def size_stamp(xplane_root: str, icao: str, apt_path: str, was: str = "") -> str:
    """What :func:`taxi_sizes` read of X-Plane's own version of ``icao``, as
    ``<the files' dates>|<digest of its taxi rows>`` (no digest: it has none).
    ``was``, a stamp of the same dates, stands unread."""
    dates = ",".join(f"{os.path.getmtime(p):.0f}" for p in _apt.global_candidates(xplane_root)
                     if os.path.isfile(p))
    if was.partition("|")[0] == dates:
        return was
    rows = [ln for ln in find_global_block(xplane_root, icao, exclude=apt_path)[1] or ()
            if ln.lstrip().startswith(("1201 ", "1202 "))]
    return f"{dates}|{_apt.block_sha256(rows)[:16] if rows else ''}"


# ── (2) the scenery stage (#1160, RULINGS 2026-10-20al (1)) ──────────────

def yield_to_scenery(result: BorrowResult, own: _t.Sequence[tuple],
                     borrowed: _t.Sequence[tuple],
                     scenery_count: int) -> BorrowResult:
    """The borrow stage 1 decided, re-measured with the pack's SCENERY
    counted.  ``own`` is the pack's own pavement as ``(outer, holes)``
    rings in metres — its row-110 polygons and every draped pavement
    SOURCE its DSF supplied (``.pol`` pages, §42 object bodies; never a
    §60 gap sheet, 20bb); ``borrowed`` the Global polygons stage 1
    appended, in the same frame; ``scenery_count`` how many of ``own``
    the scenery supplied.  At or above the key the borrow is WITHDRAWN:
    the returned result borrows no pavement (``airport`` is the custom
    block again, plus the Global boundary when §44 (3) took one: 20al
    rules on pavement, and a pack with no row-130 boundary still has
    none — #1671) and its decision says why.  A result that borrowed
    nothing is returned unchanged — the scenery can only withdraw a
    borrow."""
    d = result.decision
    if not result.borrowed or scenery_count <= 0:
        return result
    try:
        cov = _covered(_union_xy(own), _union_xy(borrowed))
    except Exception:                       # unmeasurable: the borrow stands
        return result
    if cov < d.coverage_max:
        return _dc.replace(result, decision=_dc.replace(
            d, scenery_pavements=scenery_count, scenery_coverage=cov))
    apt = result.airport
    kept = apt.pavements[:result.custom_pavements]
    why = "the pack's scenery pavement at or above the key"
    if result.borrowed_boundary:
        # 20al withdraws the borrowed PAVEMENT; the row-130 BOUNDARY §44 (3)
        # took because the pack authors none stays, and so does the path
        # it came from (the header and the freshness gate name it).  #1671:
        # withdrawing it too shrank the field to the pack's pavement, so the
        # roads beside a pack's taxiway bridges left the patch and a pad by
        # a tunnel portal rose 9.4 m, dragging its road up with it.
        return BorrowResult(
            _dc.replace(apt, pavements=kept), result.custom_pavements, 0, True,
            _dc.replace(d, reason=why + "; the boundary stays (the pack has none)",
                        scenery_pavements=scenery_count, scenery_coverage=cov))
    return BorrowResult(
        _dc.replace(apt, pavements=kept), result.custom_pavements, 0, False,
        _dc.replace(d, apt_dat_path="", block_sha256="", reason=why,
                    scenery_pavements=scenery_count, scenery_coverage=cov))

"""THE DECK-TRENCH ROWS (#2396 Stage G, spec ``ybbn-trench-review-20261208.md``
§4.1 G2-G4): what ``tools/drawn_check.py`` reads of a pack hard deck laid
over the pack's own cut -- a floor (sidecar ``object_floors``) whose frame
carries DECK PLATES the airport drives across -- on the drawn tile and on a
predicted patch alike (``drawn_check.member_rows``).

ROLES, FROM THE RECORD, NEVER FROM A NAME (G2).  A record publishing
``decks`` (each ``{"object", "ring_ll", "ends": [{"stations",
"station_tops"}], "thickness_m"}``), ``roof`` (member ids) and ``riders``
(pristine ``dsf:objN`` ids) is read as published.  A record that owns
ground and publishes none (the l2396c sidecar) is read off its frame's own
geometry: the member whose file carries ``ATTR_hard_deck`` plates standing
at least ``[tunnel.object] shell_floor_min_m`` over the record's floor is
the DECK (plates: the hard-deck triangles' plan union chained within
``[placement] rigid_reach_m``, ``airport/deck_plates``); a member with no
written part within ``shell_floor_min_m`` of the floor is ROOF (it hangs
with the deck); a member with feet at the floor stays a frame member.  A
deck publishing ``deck_anchors`` end lines is the deck families'
(``verify/deck_flush``) and is not read here.  Each plate's END LINES are
its ring sides whose outward normal lies ACROSS the plates' axis (the
banding axis, else the floor outline's long axis: the bores run along it),
stationed every ``[bridge] abutment_sample_step_m``.

THE ROWS (G3), one ``deck_trench <record id>`` row per floor:

* T1 ONE FRAME -- each roof member's written zero less the written zero of
  the deck row anchored nearest it equals the authored difference, bar
  :data:`T1_BAR_M`.
* T2 CLEARANCE -- under every plate on a :data:`GRID_M` grid, the
  underside as written (plate top less the slab's own thickness) less the
  mesh is at least ``[tunnel] clearance_m`` - :data:`T2_SLACK_M` farther
  than ``[tunnel] wall_gap_m`` from an end line (nearer, the slab rests on
  its rim); the mesh never stands over a plate's or a roof member's
  underside by more than :data:`THROUGH_M` (stack D4).
* T3 END LINES -- every station of both end lines of every plate: the
  plate top as drawn (the written file, warp included; predicted with no
  written pack, the published ``station_tops`` else the patch at the
  station) against the mesh AT the end line, read one and two
  ``abutment_sample_step_m`` outside and extrapolated back at its own
  grade held to the face's lawful grade (#2396 Stage E: read one step out
  as is, a lawfully graded 1.5 % taxiway stood 0.075 m off a flush deck,
  over the pavement bar; :func:`_at_line`): bar
  0.05 m where the patch face there is an airside pavement role, 0.3 m on
  a road face, 0.5 m else (stack D3r / D3g precedent).
* T5 RIDERS -- every PRISTINE ``OBJECT_MSL`` row standing on a plate
  (``airport/frame_riders._stands_on``'s witness on the authored rows,
  within ``[rebake] elevated_base_m``) is written at the plate's
  displacement under its anchor, bar :data:`T1_BAR_M`; a rider written as
  a plain ``OBJECT`` / ``OBJECT_AGL`` FAILs "fell into the cut".

BRIDGE ENDS (SEATING-CONTRACT C4, owner 2026-12-19T01:17Z "the bridge
decks have to be flush with taxiway"): :func:`bridge_end_rows`, one
``bridge_end <object> <side>`` row per end of every RECOGNISED bridge deck
of the rebake plan (a bridge plate with its sidecar ``deck_anchors``, a cut
bridge, a free or a kept deck), read by T3 on the object's row AS WRITTEN --
or, the row left as authored, as X-Plane drapes it -- with the way's bar the
contract's 0.05 m on a road too (ground where no way meets the end: 0.5 m).
A pack that ships its own ground has no unit in the plan: every end of its bridges
and every level laid at a road bridge's end is read off the sidecar
(:func:`landing_rows`), the mesh on a grid before the end against the deck's height.

ROADS (G4): :func:`road_decks` gives the gate's road layer each judged
plate's ring: a road sample inside is not read (the mesh there is the cut
floor under the deck), and the crossing is judged at the ring by T3.

Nothing here names a pack, a resource or an airport.
"""
from __future__ import annotations

import dataclasses
import functools
import json
import math
import os
import sys

import numpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

__all__ = ["T1_BAR_M", "T2_SLACK_M", "THROUGH_M", "GRID_M", "Plate", "DeckTrench", "Reading",
           "deck_trenches", "claimed_decks", "trench_row", "road_decks",
           "bridge_end_rows", "landing_rows", "print_row"]

M_PER_DEG = 111320.0
#: T1 / T5: a member or rider off its deck's displacement by more than this
T1_BAR_M = 0.05
#: T2: the underside may stand this much under ``[tunnel] clearance_m``
T2_SLACK_M = 0.3
#: T2: the mesh may stand this much over an underside (stack D4)
THROUGH_M = 0.05
#: T2: the grid under every plate
GRID_M = 2.0
#: the ground at a bridge's end is read this often (m)
LANDING_GRID_M = 1.0
#: a residual under this is reported, never failed (``drawn_check``)
_MATERIALITY_M = 0.01
#: a plate top is read this far inside its ring
_INSIDE_M = 0.1
#: a written row of the frame stands within this of the record's deck
_FRAME_REACH_M = 400.0
#: a slab's side-face vertices within this in plan are one column
_COLUMN_M = 0.1
#: a plate's ring is simplified to this before its end lines are stationed
_SIMPLIFY_M = 0.05
#: a rider's written row stands within this of its pristine anchor
_RIDER_MATCH_M = 1.0
#: two rows stand at one point within this (degrees, ~1 cm: a DSF's
#: coordinate quantum)
_SAME_POINT_DEG = 1e-7


# -- geometry --------------------------------------------------------------

@functools.lru_cache(maxsize=64)
def _obj(path: str, solid: bool = False):
    """``(vertices (n, 3), hard-deck triangles (m, 3))`` of the OBJ at
    ``path`` (``solid``: every solid triangle), or ``None``."""
    from auto_patch.obj8_reader import load_object_file
    if not path.lower().endswith(".obj") or not os.path.isfile(path):
        return None
    g = load_object_file(path)
    if not g.vertices:
        return None
    return (numpy.array(g.vertices, dtype=float)[:, :3],
            numpy.array(list(g.solid_triangles) if solid else g.hard_deck_solid_triangles(),
                        dtype=numpy.int64).reshape(-1, 3))


def _ll(row, x: float, z: float) -> tuple[float, float]:
    """``(lat, lon)`` of the authored plan point ``(x, z)`` of ``row``
    (``drawn_check.Drawn.vertices``' placement)."""
    h = math.radians(row.heading_deg)
    kx = M_PER_DEG * math.cos(math.radians(row.lat))
    east = x * math.cos(h) - z * math.sin(h)
    north = -x * math.sin(h) - z * math.cos(h)
    return row.lat + north / M_PER_DEG, row.lon + east / kx


def _xz(row, lat: float, lon: float) -> tuple[float, float]:
    """The inverse of :func:`_ll`."""
    h = math.radians(row.heading_deg)
    kx = M_PER_DEG * math.cos(math.radians(row.lat))
    e, n = (lon - row.lon) * kx, (lat - row.lat) * M_PER_DEG
    return e * math.cos(h) - n * math.sin(h), -e * math.sin(h) - n * math.cos(h)


def _en(row, n) -> tuple[float, float]:
    """The authored plan direction ``n`` as ``(east, north)``."""
    h = math.radians(row.heading_deg)
    return (n[0] * math.cos(h) - n[1] * math.sin(h), -n[0] * math.sin(h) - n[1] * math.cos(h))


def _step(lat, lon, en, d):
    """``(lat, lon)`` ``d`` metres from ``(lat, lon)`` along ``en``."""
    kx = M_PER_DEG * math.cos(math.radians(lat))
    return lat + en[1] * d / M_PER_DEG, lon + en[0] * d / kx


class _Tops:
    """The highest of a set of placed triangles over a plan point: a deck
    surface as X-Plane draws it; with ``driven`` (m MSL) the face nearest it
    (``geom.plate_heights.driven_y_at``: never a railing or an underside)."""

    driven: "float | None" = None

    def __init__(self, origin: tuple[float, float]):
        self.lat0, self.lon0 = origin
        self.kx = M_PER_DEG * math.cos(math.radians(self.lat0))
        self.tris = numpy.zeros((0, 3, 3))

    def add(self, lon, lat, z, tris) -> None:
        if not len(tris):
            return
        p = numpy.stack([(numpy.asarray(lon, float) - self.lon0) * self.kx,
                         (numpy.asarray(lat, float) - self.lat0) * M_PER_DEG,
                         numpy.asarray(z, float)], 1)
        self.tris = numpy.concatenate([self.tris, p[tris]])

    def at(self, lat: float, lon: float) -> float:
        """The highest surface over ``(lat, lon)``; nan off every triangle."""
        if not len(self.tris):
            return float("nan")
        x, y = (lon - self.lon0) * self.kx, (lat - self.lat0) * M_PER_DEG
        if self.driven is not None:
            from auto_patch_v2.geom.plate_heights import driven_y_at
            return float(driven_y_at(self.tris, [x], [y], self.driven, _COLUMN_M)[0])
        a, b, c = self.tris[:, 0], self.tris[:, 1], self.tris[:, 2]
        det = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
        ok = numpy.abs(det) > 1e-9
        d = numpy.where(ok, det, 1.0)
        u = ((x - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (y - a[:, 1])) / d
        v = ((b[:, 0] - a[:, 0]) * (y - a[:, 1]) - (x - a[:, 0]) * (b[:, 1] - a[:, 1])) / d
        inside = ok & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
        if not inside.any():
            return float("nan")
        z = a[:, 2] + u * (b[:, 2] - a[:, 2]) + v * (c[:, 2] - a[:, 2])
        return float(z[inside].max())


@dataclasses.dataclass
class Plate:
    """One deck plate: its ring ``(lat, lon)``, its end lines (lists of
    ``(lat, lon)`` stations) with each station's outward ``(east, north)``
    unit normal, the slab's thickness and -- published -- each end line's
    predicted ``station_tops`` and the kinds of its own ``way``."""

    ring_ll: list
    ends: list
    normals: list
    thickness: float = 0.0
    station_tops: "list | None" = None
    way: tuple = ()


@dataclasses.dataclass
class DeckTrench:
    """One floor read as a deck trench (module doc): the record, the deck
    member's id, its plates (in order along the axis), the roof and rider
    ids, the written plate surface (``tops``; ``None`` with no written
    pack) and the authored one (``authored``)."""

    rec: dict
    deck: str
    plates: list
    roof: list
    riders: list
    tops: "_Tops | None" = None
    authored: "_Tops | None" = None
    derived: bool = True


# -- reading the record ----------------------------------------------------

def _pristine_row(pristine, tile, pid):
    """Placement ``pid``'s pristine row: ``dsf:objN`` of ``tile``'s DSF,
    ``dsf:objN@TILE`` of the tile it names."""
    n, _at, own = str(pid).partition("@")
    try:
        i = int(n.split("obj", 1)[1])
    except (IndexError, ValueError):
        return None
    dump = pristine.get(own or tile)
    return dump.placements[i] if dump is not None and i < len(dump.placements) else None


def _written_row(drawn, prow, stem, reach=_FRAME_REACH_M):
    """The written row of ``prow``'s stem anchored nearest it, or ``None``."""
    kx = M_PER_DEG * math.cos(math.radians(prow.lat))
    best, d0 = None, reach
    for i, p in enumerate(drawn.rows):
        if stem(p.def_path) != stem(prow.def_path):
            continue
        d = math.hypot((p.lon - prow.lon) * kx, (p.lat - prow.lat) * M_PER_DEG)
        if d <= d0:
            best, d0 = i, d
    return best


def _plates_plan(v, hd, reach_m):
    """The plate polygons ``(x, z)`` of a deck file (``airport/deck_plates``'
    reading) and their banding axis (``None`` when they do not band)."""
    from auto_patch_v2.airport.deck_plates import _pieces
    from auto_patch_v2.geom.plate_bands import plate_bands, plate_clusters
    from shapely.ops import unary_union
    polys = _pieces(v, hd)
    plates = [unary_union([polys[i] for i in g]) for g in plate_clusters(polys, reach_m)]
    plates = [p if p.geom_type == "Polygon" else p.convex_hull for p in plates]
    bands = plate_bands([numpy.asarray(p.exterior.coords) for p in plates],
                        reach_m) if len(plates) >= 2 else None
    return plates, (bands.axis if bands is not None else None)


def _long_axis(ring_xz) -> tuple[float, float]:
    """The unit long axis of a plan ring's minimum rotated rectangle."""
    from auto_patch_v2.geom.rotated_rect import rotated_rectangle
    from shapely.geometry import Polygon
    r = numpy.asarray(rotated_rectangle(Polygon(ring_xz)).exterior.coords)
    a, b = r[1] - r[0], r[2] - r[1]
    u = a if numpy.hypot(*a) >= numpy.hypot(*b) else b
    return tuple(u / (numpy.hypot(*u) or 1.0))


def _end_lines(poly, axis, step):
    """The END LINES of plate ``poly`` (plan ``(x, z)``): its ring sides
    whose outward normal lies across ``axis``, stationed every ``step``;
    ``[(stations, normals)]``, one per side of the axis."""
    poly = poly.simplify(_SIMPLIFY_M)
    ring = numpy.asarray(poly.exterior.coords)
    ccw = poly.exterior.is_ccw
    ax = numpy.asarray(axis, float)
    perp = numpy.array([-ax[1], ax[0]])
    sides: dict = {1: ([], []), -1: ([], [])}
    for p, q in zip(ring[:-1], ring[1:], strict=True):
        t = q - p
        L = float(numpy.hypot(*t))
        if L < 1e-6:
            continue
        n = (numpy.array([t[1], -t[0]]) if ccw else numpy.array([-t[1], t[0]])) / L
        if abs(float(n @ ax)) > math.sqrt(0.5):
            continue                      # faces along the bores: a gap, a portal
        side = 1 if float(n @ perp) > 0.0 else -1
        k = max(1, int(math.ceil(L / step)))
        for j in range(k + 1):
            sides[side][0].append(tuple(p + t * (j / k)))
            sides[side][1].append(tuple(n))
    return [sides[s] for s in (1, -1) if sides[s][0]]


def _thickness(v, hd, poly) -> float:
    """The slab's thickness under plate ``poly``: the median vertical extent
    of its hard-deck vertices within :data:`_COLUMN_M` of one another in
    plan (a side face's foot may stand a few cm off its top; 0 for a
    sheet)."""
    import shapely
    q = v[numpy.unique(hd)]
    q = q[shapely.contains_xy(poly.buffer(0.2), q[:, 0], q[:, 2])]
    ext = []
    for x, _y, z in q:
        col = q[numpy.hypot(q[:, 0] - x, q[:, 2] - z) <= _COLUMN_M][:, 1]
        if col.max() - col.min() > 0.01:
            ext.append(float(col.max() - col.min()))
    return float(numpy.median(ext)) if ext else 0.0


def _written_tops(drawn, deck_stem, near_ll, stem, solid=False, tops=None):
    """The written plate surface: the hard-deck triangles (``solid``: every
    solid one, a deck drawn with no hard deck) of every written
    row of the deck's stem within :data:`_FRAME_REACH_M` (bands, warped
    copies), placed as X-Plane places them (added to ``tops``, given)."""
    tops = _Tops(near_ll) if tops is None else tops
    kx = M_PER_DEG * math.cos(math.radians(near_ll[0]))
    for i, p in enumerate(drawn.rows):
        if stem(p.def_path) != deck_stem or math.hypot(
                (p.lon - near_ll[1]) * kx, (p.lat - near_ll[0]) * M_PER_DEG) > _FRAME_REACH_M:
            continue
        g = _obj(os.path.join(drawn.root, p.def_path), solid)
        w = drawn.vertices(i)
        if g is not None and w is not None:
            tops.add(w[0], w[1], w[2], g[1])
    return tops


def _authored_tops(row, v, hd):
    """The pristine row's plate surface (its authored zero)."""
    tops = _Tops((row.lat, row.lon))
    ll = numpy.array([_ll(row, x, z) for x, _y, z in v]).reshape(-1, 2)
    tops.add(ll[:, 1], ll[:, 0], float(row.elevation or 0.0) + v[:, 1], hd)
    return tops


def _published(rec) -> DeckTrench:
    """A record publishing ``decks`` / ``roof`` / ``riders`` (G2)."""
    plates = []
    for d in rec["decks"]:
        ring = [tuple(q) for q in d.get("ring_ll", ())]
        ends = [[tuple(s) for s in e["stations"]] for e in d.get("ends", ())]
        plates.append(Plate(ring, ends, [_normals(s, ring) for s in ends],
                            float(d.get("thickness_m", 0.0) or 0.0),
                            [list(e.get("station_tops", ())) for e in d.get("ends", ())]))
    return DeckTrench(rec, rec["decks"][0]["object"] if rec["decks"] else "", plates,
                      list(rec.get("roof", ())), list(rec.get("riders", ())), derived=False)


def _normals(stations, ring):
    """Each station's outward ``(east, north)`` normal: across the line,
    away from the ring's centre."""
    if len(stations) < 2 or len(ring) < 3:
        return [(0.0, 0.0)] * len(stations)
    lat0 = stations[0][0]
    kx = M_PER_DEG * math.cos(math.radians(lat0))
    c = numpy.mean([((lo - stations[0][1]) * kx, (la - lat0) * M_PER_DEG) for la, lo in ring], 0)
    (a0, o0), (a1, o1) = stations[0], stations[-1]
    t = numpy.array([(o1 - o0) * kx, (a1 - a0) * M_PER_DEG])
    n = numpy.array([t[1], -t[0]]) / (numpy.hypot(*t) or 1.0)
    if float(n @ (c - t / 2.0)) > 0.0:
        n = -n
    return [tuple(n)] * len(stations)


def deck_trenches(sidecar: dict, drawn, pristine: dict, tile: str, law, stem) -> list:
    """Every floor of ``sidecar`` read as a deck trench (module doc);
    ``drawn`` the written rows (``drawn_check.Drawn``) or ``None``,
    ``pristine`` tile -> pristine ``DsfDump``."""
    anchored = {str(r.get("object", "")) for r in sidecar.get("deck_anchors", []) or ()}
    st = law.tables.structures
    laws = (float(st.tunnel.object.shell_floor_min_m), float(st.bridge.abutment_sample_step_m),
            float(st.placement.rigid_reach_m))
    out = []
    for rec in sidecar.get("object_floors", []) or ():
        if rec.get("stack"):
            continue
        if rec.get("decks"):
            t = _published(rec)
            row = _pristine_row(pristine, tile, t.deck)
            if drawn is not None and row is not None:
                t.tops = _written_tops(drawn, stem(row.def_path), (row.lat, row.lon), stem)
                g = _obj(os.path.join(drawn.root, row.def_path))
                t.authored = None if g is None else _authored_tops(row, *g)
            out.append(t)
        elif rec.get("owns_ground") and drawn is not None:
            t = _derived(rec, drawn, pristine, tile, stem, laws, anchored)
            if t is not None:
                out.append(t)
    return out


def _deck_member(rec, drawn, pristine, tile, stem, span, reach, anchored):
    """``(pid, pristine row, geometry, plates, axis, written tops)`` of the
    record's member whose hard-deck plates stand ``span`` over its floor."""
    floor = float(rec.get("floor_m", float("nan")))
    for pid in rec.get("objects", ()):
        row = _pristine_row(pristine, tile, pid)
        g = None if row is None else _obj(os.path.join(drawn.root, row.def_path))
        if g is None or not len(g[1]) or pid in anchored:
            continue
        plates, axis = _plates_plan(g[0], g[1], reach)
        if not plates:
            continue
        tops = _written_tops(drawn, stem(row.def_path), (row.lat, row.lon), stem)
        z = [tops.at(*_ll(row, *p.representative_point().coords[0])) for p in plates]
        if all(math.isfinite(q) and q - floor >= span for q in z):
            return pid, row, g, plates, axis, tops
    return None


def _derived(rec, drawn, pristine, tile, stem, laws, anchored):
    """A record with no published decks, read off its frame (module doc)."""
    span, step, reach = laws
    got = _deck_member(rec, drawn, pristine, tile, stem, span, reach, anchored)
    if got is None:
        return None
    pid, row, (v, hd), plates, axis, tops = got
    if axis is None:
        ol = [_xz(row, la, lo) for la, lo in ((rec.get("outline_ll") or [[]])[0] or ())]
        axis = _long_axis(ol) if len(ol) >= 3 else (0.0, 1.0)
    plates = sorted(plates, key=lambda p: float(numpy.dot(p.centroid.coords[0], axis)))
    out = []
    for p in plates:
        lines = _end_lines(p, axis, step)
        out.append(Plate([_ll(row, x, z) for x, z in p.exterior.coords],
                         [[_ll(row, x, z) for x, z in s] for s, _n in lines],
                         [[_en(row, n) for n in ns] for _s, ns in lines],
                         _thickness(v, hd, p)))
    floor = float(rec.get("floor_m", float("nan")))
    roof = [m for m in rec.get("objects", ()) if m != pid
            and _hangs(drawn, _pristine_row(pristine, tile, m), floor, span, stem)]
    return DeckTrench(rec, pid, out, roof, [], tops, _authored_tops(row, v, hd))


def _hangs(drawn, prow, floor, span, stem) -> bool:
    """The member ``prow`` has no written part within ``span`` of the floor."""
    j = None if prow is None else _written_row(drawn, prow, stem)
    w = None if j is None else drawn.vertices(j)
    return w is not None and float(numpy.nanmin(w[2])) - floor > span


def claimed_decks(trenches) -> set:
    """The member ids a deck trench claims with the DECK bar (its deck and
    its roof): ``drawn_check.read_claims``' ``decks``."""
    return {m for t in trenches for m in [t.deck, *t.roof] if m}


def road_decks(trenches, patch: "str | None" = None) -> list:
    """``[[(lat, lon), ...]]``: the ring of every plate a T3 row judges --
    the road layer's decks (G4) -- and, given the build's ``patch``, the
    ring of every GENERATED deck its design surface published
    (:func:`_generated_rings`)."""
    return [list(p.ring_ll) for t in trenches for p in t.plates
            if p.ends and len(p.ring_ll) >= 3] + _generated_rings(patch)


def _generated_rings(patch: "str | None") -> list:
    """``[[(lat, lon), ...]]``: the ring of every generated deck (spec 2123)
    in ``provenance.generated.decks`` of the ``<ICAO>.graded.json`` beside
    ``patch`` (``<ICAO>_auto.patch.osm``; a tile build and a replay's
    ``--emit`` both write it).  A generated deck is no ``object_floors``
    record, so no T3 row reads it: its end lines publish ``deck_anchors``
    and are the deck families' (``verify/deck_flush``).  The mesh inside its
    ring is the carved cut under the slab X-Plane draws, never a road, in
    the drawn tile as in the prediction -- read whether or not the objects
    layer measured a pack (KPHX ``pol284``, #2415: a service road's first
    metres under ``o4gen_d6f59e04``'s north end read as a 1.44 m step)."""
    if not patch:
        return []
    icao = os.path.basename(patch).split("_auto.patch.osm")[0]
    path = os.path.join(os.path.dirname(patch), f"{icao}.graded.json")
    try:
        with open(path, encoding="utf-8") as fh:
            gen = (json.load(fh).get("provenance") or {}).get("generated") or {}
    except (OSError, ValueError):
        return []
    return [[(float(la), float(lo)) for lo, la in d["ring"]]
            for d in gen.get("decks") or () if len(d.get("ring") or ()) >= 3]


# -- the rows --------------------------------------------------------------

@dataclasses.dataclass
class Reading:
    """What the rows read: the written rows (``drawn_check.Drawn`` or
    ``None``), ``sample(lat, lon)`` the mesh (drawn, or the predicted
    patch; nan off it), ``role_at(lat, lon)`` the patch face's role there
    (or ``None``), the pristine dumps, the law and the file stem."""

    drawn: object
    sample: object
    role_at: object
    pristine: dict
    tile: str
    law: object
    stem: object
    lifts: dict = dataclasses.field(default_factory=dict)
    predict: bool = False


def _compass(en) -> str:
    a = math.degrees(math.atan2(en[0], en[1])) % 360.0
    return ("N", "NE", "E", "SE", "S", "SW", "W", "NW")[int((a + 22.5) // 45.0) % 8]


def _bar(role, law) -> tuple[float, str]:
    """T3's bar for the patch face ``role`` outside a station."""
    from auto_patch_v2.law.tables import pavement_roles, role_side
    from drawn_check import ROAD_ROLES
    from drawn_site import GROUND_BAR_M, PAVEMENT_BAR_M
    if role is not None and role in pavement_roles(law) and role_side(law, role) == "airside":
        return PAVEMENT_BAR_M, "pavement"
    if role in ROAD_ROLES:
        return 0.3, "road"
    return GROUND_BAR_M, "ground"


def _lawful_grade(role, law) -> float:
    """The steepest grade the patch face ``role`` may take (its role caps,
    ``law.tables.role_cap``); 0 for a role with none."""
    from auto_patch_v2.law.tables import role_cap
    try:
        c = role_cap(law, role) if role is not None else None
    except (KeyError, AttributeError):
        c = None
    return 0.0 if c is None else max(float(c.longitudinal), float(c.transverse))


def _at_line(rd, la, lo, n, step, role) -> float:
    """The mesh AT the end line, read outside it (#2396 Stage E): the
    samples ``step`` and ``2 step`` outside extrapolated back to the line
    at their own grade, held to the face's lawful grade (:func:`
    _lawful_grade`) -- a lawfully graded taxiway reads its own level at the
    line, never ``step`` x its grade off it (0.075 m on a 1.5 % taxiway
    over a 0.05 m bar); a step in the mesh beyond the lawful grade is
    still read whole.  A face with no cap reads the sample ``step``
    outside."""
    z1 = rd.sample(*_step(la, lo, n, step))
    cap = _lawful_grade(role, rd.law)
    if cap <= 0.0 or not math.isfinite(z1):
        return z1
    z2 = rd.sample(*_step(la, lo, n, 2.0 * step))
    if not math.isfinite(z2):
        return z1
    g = max(-cap, min(cap, (z1 - z2) / step))
    return z1 + g * step


def _on_family(rd, la, lo, kind) -> "float | None":
    """#2396 P5: the mesh AT station ``(la, lo)`` where the patch face there
    is of the plate's own family ``kind`` (pavement / road, the face the
    end line seats on), else ``None``."""
    if kind == "ground":
        return None
    role = rd.role_at(la, lo)
    if role is None or _bar(role, rd.law)[1] != kind:
        return None
    z = rd.sample(la, lo)
    return z if math.isfinite(z) else None


def _published_top(t, p, j, s) -> float:
    """The published top of plate ``p``'s end line ``j`` station ``s``
    (``zero_m + station_tops``), nan where none is published."""
    if not p.station_tops or j >= len(p.station_tops) or s >= len(p.station_tops[j]):
        return float("nan")
    return float(t.rec.get("zero_m", 0.0)) + float(p.station_tops[j][s])


def _corner_slope(way, bar) -> "dict | None":
    """RULINGS 2026-12-19b: the proof that the WAY'S OWN SLOPE along one
    rigid deck end puts its corners off.  ``way``: per station of the end in
    order ``(point, deck top - way, the way's lawful grade)``.  ``None``
    where one height of the deck brings every station within ``bar``, or
    where the way leaves the deck's line between two stations more steeply
    than its own lawful grade (a step or a dip, no slope); else that best
    height (``shift`` from the one drawn), its worst station and the way's
    slope against the deck between the two extremes."""
    if len(way) < 2:
        return None
    d = [q[1] for q in way]
    best = 0.5 * (max(d) - min(d))
    if best <= bar:
        return None
    to_m, _ll = _local(*way[0][0])
    at = [numpy.array(to_m(*q[0])) for q in way]
    for a, b, p, q in zip(way, way[1:], at, at[1:], strict=False):
        if abs(b[1] - a[1]) > min(a[2], b[2]) * float(numpy.hypot(*(q - p))):
            return None
    lo, hi = d.index(min(d)), d.index(max(d))
    run = float(numpy.hypot(*(at[hi] - at[lo])))
    return {"shift": round(-0.5 * (max(d) + min(d)), 3), "worst": round(best, 3),
            "at": list(way[hi][0]), "slope": round(2.0 * best / run, 4)}


def _t3(t, rd, step, way_bar=None) -> tuple[list, list]:
    """T3 rows and fails: each end line's stations, plate top against the
    mesh ``step`` outside; ``way_bar``: the bar on every way (pavement and
    road alike), judged where the plate's own way (``p.way``; any way, none
    named) meets the end -- the rest of the line is listed ``beside``, and
    a line no way meets has no station (never a pass on the ground bar).
    Only an end :func:`_corner_slope` proves takes ``DECK_CORNER_BAR_M``."""
    from drawn_site import DECK_CORNER_BAR_M
    rows, fails = [], []
    for k, p in enumerate(t.plates):
        for j, (line, normals) in enumerate(zip(p.ends, p.normals, strict=True)):
            got, worst, bad, bar_of, raw, cap, slope = [], 0.0, 0, {}, {}, {}, None
            for s, (la, lo) in enumerate(line):
                n = normals[s]
                ia, io = _step(la, lo, n, -_INSIDE_M)
                if t.tops is not None:
                    top = t.tops.at(ia, io)
                elif p.station_tops and p.station_tops[j]:
                    top = float(t.rec.get("zero_m", 0.0)) + float(p.station_tops[j][s])
                else:
                    top = rd.sample(ia, io)
                oa, oo = _step(la, lo, n, step)
                role = rd.role_at(oa, oo)
                z = _at_line(rd, la, lo, n, step, role)
                if not (math.isfinite(top) and math.isfinite(z)):
                    continue
                bar, kind = _bar(role, rd.law)
                # #2396 P5: AT the station, on a face of the plate's own
                # family, the mesh there is judged; the extrapolation is
                # kept where it is not (a wall, a trench face, no face)
                z_at = _on_family(rd, la, lo, kind)
                d_out = top - z
                d = d_out if z_at is None else top - z_at
                got.append([round(la, 7), round(lo, 7), round(d, 2), kind,
                            round(d_out, 2), "at" if z_at is not None else "outside"])
                bar_of[kind] = bar
                raw[(got[-1][0], got[-1][1])] = d
                cap[(got[-1][0], got[-1][1])] = _lawful_grade(role, rd.law)
                if abs(d) > bar + _MATERIALITY_M:
                    bad += 1
                if abs(d) > abs(worst):
                    worst = d
            beside, way = [], p.way or ("pavement", "road")
            if way_bar is not None:
                beside = [g for g in got if g[3] not in way]
                got = [g for g in got if g[3] in way]
            if way_bar is not None:
                # one bar, no slack: |step| <= way_bar on the read itself
                slope = _corner_slope([(tuple(g[:2]), raw[tuple(g[:2])], cap[tuple(g[:2])])
                                       for g in got], way_bar)
                bar_of = {g[3]: DECK_CORNER_BAR_M if slope else way_bar for g in got}
                bad = sum(abs(raw[tuple(g[:2])]) > bar_of[g[3]] for g in got)
                worst = max((raw[tuple(g[:2])] for g in got), key=abs, default=0.0)
            side = _compass(normals[0]) if normals else "?"
            rows.append({"plate": k, "end": side, "stations": got, "over_bar": bad,
                         "worst": round(worst, 2 if way_bar is None else 3), "beside": beside,
                         **({} if way_bar is None else {"slope": slope, "off": [
                             [*g[:2], round(raw[tuple(g[:2])], 3)] for g in got
                             if abs(raw[tuple(g[:2])]) > bar_of[g[3]]]})})
            if bad:
                fails.append(f"T3 plate {k + 1}/{len(t.plates)} {side} end: {bad} of {len(got)} "
                             f"stations off the plate top, worst {worst:+.2f} (bars "
                             + ", ".join(f"{b} {v}" for b, v in sorted(bar_of.items())) + ")")
    return rows, fails


def _local(lat0, lon0):
    kx = M_PER_DEG * math.cos(math.radians(lat0))
    return (lambda la, lo: ((lo - lon0) * kx, (la - lat0) * M_PER_DEG),
            lambda x, y: (lat0 + y / M_PER_DEG, lon0 + x / kx))


def _rest_band(ring, p, to_m, rest_m):
    """#2396 P4: the plate's REST BAND -- within ``rest_m`` (``wall_gap_m``
    + ``wall_face_max_thickness_m``) of the ring SIDES that carry its end
    lines, full length (the line through each end line's stations, clipped
    to the ring), never the stations' own polyline, which stops a station
    short of the corners.  ``ring`` may be the plates' hull: the band run
    on across the gaps (a roof member's, #2396 R3)."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union
    x0, y0, x1, y1 = ring.bounds
    far = 4.0 * math.hypot(x1 - x0, y1 - y0)
    out = []
    for e in p.ends:
        if len(e) < 2:
            continue
        a, b = numpy.asarray(to_m(*e[0]), float), numpy.asarray(to_m(*e[-1]), float)
        u = (b - a) / (numpy.hypot(*(b - a)) or 1.0)
        out.append(LineString([tuple(a - far * u), tuple(b + far * u)]).buffer(rest_m))
    return unary_union(out).intersection(ring) if out else None


def _under(t, p, rd, to_m, to_ll, rest_m):
    """``(least clearance off the rest band, where; least off it, through
    read, where)`` of the underside of plate ``p`` over the mesh on the
    grid: both bars are judged OFF the rest band only (#2396 P4); on it the
    slab rests on its end-line ground (RULINGS 2026-12-08y (1)), the ground
    up to the slab's thickness over its underside, and over its top is T3's."""
    from shapely.geometry import Point, Polygon
    ring = Polygon([to_m(la, lo) for la, lo in p.ring_ll])
    band = _rest_band(ring, p, to_m, rest_m)
    off, every = (math.inf, None), (math.inf, None)
    x0, y0, x1, y1 = ring.bounds
    for gx in numpy.arange(x0 + GRID_M / 2, x1, GRID_M):
        for gy in numpy.arange(y0 + GRID_M / 2, y1, GRID_M):
            if not ring.contains(Point(gx, gy)):
                continue
            la, lo = to_ll(gx, gy)
            c = t.tops.at(la, lo) - p.thickness - rd.sample(la, lo)
            if not math.isfinite(c):
                continue
            at = [round(float(la), 7), round(float(lo), 7)]
            if band is not None and band.contains(Point(gx, gy)):
                continue
            if c < every[0]:
                every = (c, at)
            if c < off[0]:
                off = (c, at)
    return off, every


def _t2(t, rd, clearance, rest_m) -> tuple[list, list]:
    """T2 rows and fails: the underside over the mesh on a grid under every
    plate; the mesh through a roof member's underside."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    if t.tops is None:
        return [], []
    rows, fails = [], []
    lat0, lon0 = t.plates[0].ring_ll[0]
    to_m, to_ll = _local(lat0, lon0)
    for k, p in enumerate(t.plates):
        (least, at), (low, low_at) = _under(t, p, rd, to_m, to_ll, rest_m)
        if not math.isfinite(low):
            continue
        rows.append({"plate": k, "least": round(least, 2) if math.isfinite(least) else None,
                     "at": at, "through_least": round(low, 2), "through_at": low_at,
                     "thickness": round(p.thickness, 2)})
        if low < -THROUGH_M - _MATERIALITY_M:
            fails.append(f"T2 plate {k + 1}/{len(t.plates)}: the ground stands {-low:.2f} m "
                         f"through its underside at {low_at}")
        if least < clearance - T2_SLACK_M - _MATERIALITY_M:
            fails.append(f"T2 plate {k + 1}/{len(t.plates)}: underside {least:.2f} m over the "
                         f"ground at {at} (bar {clearance - T2_SLACK_M:g})")
    rings = [Polygon([to_m(la, lo) for la, lo in p.ring_ll]) for p in t.plates]
    hull = unary_union(rings).convex_hull
    # #2396 R3 / owner RULINGS 2026-12-09i: a roof member over the cut rests
    # where its plates rest -- the plates' rest band, run on across the
    # gaps, is not T2's (as :func:`_under`: the ground there stands up to
    # the deck top, and over it is T3's); off it "never over its underside"
    bands = [b for p in t.plates if (b := _rest_band(hull, p, to_m, rest_m)) is not None]
    band = unary_union(bands) if bands else None
    for pid in t.roof:
        n, worst = _through(rd, _pristine_row(rd.pristine, rd.tile, pid), hull, to_m, band)
        rows.append({"roof": pid, "through": n, "worst": round(worst, 2)})
        if n:
            fails.append(f"T2 roof {pid}: the ground stands over {n} of its vertices over the "
                         f"plates, worst {worst:+.2f}")
    return rows, fails


def _through(rd, prow, hull, to_m, band=None) -> tuple[int, float]:
    """``(vertices the mesh stands over by more than THROUGH_M, the worst)``
    of the written member ``prow`` within ``hull`` (local metres) and off
    ``band`` (the plates' rest band, #2396 R3: there the member rests on
    the ground its plates rest on), each plan point at its lowest vertex."""
    import shapely
    if prow is None or rd.drawn is None:
        return 0, 0.0
    # #2396 P6: every band row written at the member's point
    js = _written_rows(rd.drawn, prow, rd.stem, _RIDER_MATCH_M)
    if not js:
        j = _written_row(rd.drawn, prow, rd.stem)
        js = [] if j is None else [j]
    ws = [w for w in (rd.drawn.vertices(j) for j in js) if w is not None]
    if not ws:
        return 0, 0.0
    w = tuple(numpy.concatenate([q[k] for q in ws]) for k in range(3))
    xy = numpy.array([to_m(la, lo) for lo, la in zip(w[0], w[1], strict=True)])
    keep = shapely.contains_xy(hull, xy[:, 0], xy[:, 1])
    if band is not None:
        keep &= ~shapely.contains_xy(band, xy[:, 0], xy[:, 1])
    low: dict = {}
    for (x, y), z, la, lo in zip(xy[keep], w[2][keep], w[1][keep], w[0][keep], strict=True):
        key = (round(x * 2), round(y * 2))
        if key not in low or z < low[key][0]:
            low[key] = (z, la, lo)
    over = [rd.sample(la, lo) - z for z, la, lo in low.values()]
    over = [o for o in over if math.isfinite(o)]
    bad = [o for o in over if o > THROUGH_M + _MATERIALITY_M]
    return len(bad), max(over, default=0.0)


def _zero(rd, i) -> float:
    from drawn_check import _base
    return _base(rd.drawn, i) - rd.lifts.get(rd.drawn.rows[i].def_path, 0.0)


def _centre(rd, i) -> tuple[float, float]:
    """#2396 P6: the plan centre ``(lat, lon)`` of written row ``i``'s
    geometry (its band), else its anchor: a frame row cut into bands is
    several written rows at ONE point, told apart only by what they hold."""
    w = rd.drawn.vertices(i)
    if w is None or not len(w[0]):
        p = rd.drawn.rows[i]
        return p.lat, p.lon
    return float(numpy.mean(w[1])), float(numpy.mean(w[0]))


def _t1(t, rd) -> tuple[list, list]:
    """T1 rows and fails: every written body of a roof member against the
    deck body nearest it -- band for band, by the plan centre of what each
    written row holds (#2396 P6)."""
    deck = _pristine_row(rd.pristine, rd.tile, t.deck)
    if rd.drawn is None or deck is None or deck.elevation is None:
        return [], []
    dstem = rd.stem(deck.def_path)
    near = _local(deck.lat, deck.lon)[0]
    decks = [i for i, p in enumerate(rd.drawn.rows) if rd.stem(p.def_path) == dstem
             and math.hypot(*near(p.lat, p.lon)) <= _FRAME_REACH_M]
    rows, fails = [], []
    for pid in t.roof:
        prow = _pristine_row(rd.pristine, rd.tile, pid)
        if prow is None or prow.elevation is None or not decks:
            continue
        want = float(prow.elevation) - float(deck.elevation)
        for i, p in enumerate(rd.drawn.rows):
            if rd.stem(p.def_path) != rd.stem(prow.def_path) or math.hypot(
                    *near(p.lat, p.lon)) > _FRAME_REACH_M:
                continue
            c = near(*_centre(rd, i))
            j = min(decks, key=lambda d: math.hypot(*numpy.subtract(near(*_centre(rd, d)), c)))
            d = _zero(rd, i) - _zero(rd, j) - want
            rows.append({"roof": pid, "row": i, "deck_row": j, "off": round(d, 3)})
            if abs(d) > T1_BAR_M + _MATERIALITY_M:
                fails.append(f"T1 roof {pid} row {i}: {d:+.2f} off its deck row {j}'s "
                             f"displacement (bar {T1_BAR_M})")
    return rows, fails


def _riders(t, rd, contact) -> list:
    """The pristine ``OBJECT_MSL`` rows standing on a plate (published, else
    the authored witness)."""
    dump = rd.pristine.get(rd.tile)
    if dump is None:
        return []
    if t.riders:
        return [(pid, _pristine_row(rd.pristine, rd.tile, pid)) for pid in t.riders]
    if t.authored is None:
        return []
    mine = set(t.rec.get("objects", ()))
    near = _local(t.authored.lat0, t.authored.lon0)[0]
    out = []
    for i, p in enumerate(dump.placements):
        if p.kind != "OBJECT_MSL" or p.elevation is None or f"dsf:obj{i}" in mine:
            continue
        if math.hypot(*near(p.lat, p.lon)) > _FRAME_REACH_M:
            continue
        top = t.authored.at(p.lat, p.lon)
        if math.isfinite(top) and abs(float(p.elevation) - top) <= contact:
            out.append((f"dsf:obj{i}", p))
    return out


def _written_rows(drawn, prow, stem, reach) -> list:
    """Every written row of ``prow``'s stem anchored within ``reach``."""
    kx = M_PER_DEG * math.cos(math.radians(prow.lat))
    return [i for i, p in enumerate(drawn.rows) if stem(p.def_path) == stem(prow.def_path)
            and math.hypot((p.lon - prow.lon) * kx, (p.lat - prow.lat) * M_PER_DEG) <= reach]


def _rider_state(rd, j, rec, want, fell, off) -> tuple[int, int]:
    """``rec``'s state for written row ``j`` (``None``: no row)."""
    from drawn_check import _base
    if j is None:
        rec["state"] = "NO ROW"
        return fell + 1, off
    w = rd.drawn.rows[j]
    rec.update(kind=w.kind, drawn=round(_base(rd.drawn, j), 2),
               off=round(_base(rd.drawn, j) - want, 2))
    if w.kind != "OBJECT_MSL":
        rec["state"] = "FELL"
        return fell + 1, off
    if math.isfinite(rec["off"]) and abs(rec["off"]) > T1_BAR_M + _MATERIALITY_M:
        rec["state"] = "OFF"
        return fell, off + 1
    rec["state"] = "ON"
    return fell, off


def _t5(t, rd, contact) -> tuple[list, list]:
    """T5 rows and fails: each rider written at its plate's displacement."""
    if rd.drawn is None or t.tops is None:
        return [], []
    rows, fell, off = [], 0, 0
    riders = [(pid, p) for pid, p in _riders(t, rd, contact) if p is not None]
    for pid, p in riders:
        js = _written_rows(rd.drawn, p, rd.stem, _RIDER_MATCH_M) or [None]
        for j in js:
            # #2396 P6: each written band row against the plate under ITS
            # geometry, read where its pristine row stood (one row: its anchor)
            la, lo = (p.lat, p.lon) if j is None or len(js) == 1 else _centre(rd, j)
            auth = t.authored.at(la, lo) if t.authored is not None else float("nan")
            want = float(p.elevation) + (t.tops.at(la, lo) - auth)
            rec = {"rider": pid, "resource": p.def_path, "lat": round(p.lat, 7),
                   "lon": round(p.lon, 7), "want": round(want, 2)}
            fell, off = _rider_state(rd, j, rec, want, fell, off)
            rows.append(rec)
    fails = []
    if fell:
        fails.append(f"T5 {fell} of {len(riders)} riders fell into the cut (written as a "
                     f"ground row or not written)")
    if off:
        fails.append(f"T5 {off} of {len(riders)} riders off their plate's displacement "
                     f"(bar {T1_BAR_M})")
    return rows, fails


def _unseated(t, rd, ids, tol) -> list:
    """The frame rows among ``ids`` written as their PRISTINE row (same
    resource, point and elevation)."""
    out = []
    for pid in ids:
        prow = _pristine_row(rd.pristine, rd.tile, pid)
        if prow is None or prow.elevation is None:
            continue
        if any(p.def_path == prow.def_path and p.kind == prow.kind
               and abs(p.lat - prow.lat) < _SAME_POINT_DEG
               and abs(p.lon - prow.lon) < _SAME_POINT_DEG
               and p.elevation is not None and abs(float(p.elevation) - float(prow.elevation))
               <= tol for p in rd.drawn.rows):
            out.append(f"{pid} {os.path.basename(prow.def_path)}")
    return out


def _parity(t, rd, bar) -> tuple[list, list]:
    """#2396 P2 SEAT PARITY: per plate and end line, the WRITTEN top (the
    written band rows' geometry) less the PUBLISHED top (``zero_m +
    station_tops``), bar ``authored_keep_tol_m``; and FAIL "frame row
    written unseated" for every deck / roof / rider row written as its
    pristine row while the published tops stand over the bar off the
    authored ones."""
    if t.tops is None or rd.drawn is None:
        return [], []
    rows, fails, moved = [], [], False
    for k, p in enumerate(t.plates):
        for j, (line, normals) in enumerate(zip(p.ends, p.normals, strict=True)):
            ds, da = [], []
            for s, (la, lo) in enumerate(line):
                ia, io = _step(la, lo, normals[s], -_INSIDE_M)
                pub = _published_top(t, p, j, s)
                w = t.tops.at(ia, io)
                if math.isfinite(pub) and math.isfinite(w):
                    ds.append(w - pub)
                a = t.authored.at(ia, io) if t.authored is not None else float("nan")
                if math.isfinite(pub) and math.isfinite(a):
                    da.append(pub - a)
            if not ds:
                continue
            moved = moved or any(abs(q) > bar for q in da)
            side = _compass(normals[0]) if normals else "?"
            lo_, hi_ = min(ds), max(ds)
            rows.append({"plate": k, "end": side, "lo": round(lo_, 3), "hi": round(hi_, 3),
                         "stations": len(ds)})
            if max(abs(lo_), abs(hi_)) > bar + _MATERIALITY_M:
                fails.append(f"P2 plate {k + 1}/{len(t.plates)} {side} end: written top "
                             f"{lo_:+.2f}..{hi_:+.2f} off the published (bar {bar})")
    if moved:
        bad = _unseated(t, rd, [t.deck, *t.roof, *t.riders], _MATERIALITY_M)
        if bad:
            fails.append(f"P2 frame row written unseated: {len(bad)} row(s) at their authored "
                         f"zero ({'; '.join(bad)})")
            rows.append({"unseated": bad})
    return rows, fails


def trench_row(t: DeckTrench, rd: Reading) -> dict:
    """The ``deck_trench <record id>`` row of one deck trench (module doc)."""
    st = rd.law.tables.structures
    step = float(st.bridge.abutment_sample_step_m)
    lat = float(numpy.mean([la for p in t.plates for la, _lo in p.ring_ll] or [0.0]))
    lon = float(numpy.mean([lo for p in t.plates for _la, lo in p.ring_ll] or [0.0]))
    unwritten = bool(rd.predict and t.tops is None)
    t3, f3 = _t3(t, rd, step)
    t2, f2 = _t2(t, rd, float(st.tunnel.clearance_m),
                 float(st.tunnel.wall_gap_m) + float(st.tunnel.object.wall_face_max_thickness_m))
    t1, f1 = _t1(t, rd)
    t5, f5 = _t5(t, rd, float(st.rebake.elevated_base_m))
    tp, fp = _parity(t, rd, float(st.placement.authored_keep_tol_m))
    fails = f1 + f2 + f3 + f5 + fp
    worst = max((r["worst"] for r in t3), key=abs, default=None)
    measured = {k: bool(v) for k, v in (("T1", t1), ("T2", t2), ("T3", t3), ("T5", t5))}
    if not t.derived and t.tops is not None:
        measured["P2"] = bool(tp)        # #2396 P2: a published record's parity
    return {"site": f"deck_trench {t.rec.get('id')}", "role": "DECK_TRENCH",
            "mode": "PREDICTED" if rd.predict else "DRAWN", "lat": round(lat, 6),
            "lon": round(lon, 6), "deck": t.deck, "roof": list(t.roof),
            "roles_from": "geometry (no published decks)" if t.derived else "record",
            "plates": len(t.plates), "t1": t1, "t2": t2, "t3": t3, "t5": t5, "parity": tp,
            "measured": measured, "fails": fails, "objects": [], "relief": None,
            "lowest_any": None, "delta": worst,
            # #2396 P1: a sidecar-only read publishes, it never judges
            "unwritten": unwritten,
            "verdict": ("INCOMPLETE" if unwritten else "FAIL" if fails
                        else "PASS" if t3 else "-")}


# -- the bridge ends (C4) --------------------------------------------------

def _published_ends(m: dict, anchors: list) -> list:
    """``[(ring, line, authored top y, way)]`` (``(lat, lon)`` points; ``way``
    the kinds the published ``family`` names, () none) per end the bridge
    code published for plan member ``m``: the ring side its sidecar
    ``deck_anchors`` records stand at (tops over the plate), else its
    ``deck_ends`` lines (a free or a kept deck) or a cut bridge's
    ``plate_stations`` (its pieces' axis boxes end inside it); ``[]`` for a deck no
    reader recognised as a bridge."""
    from auto_patch_v2.airport.structure_rows import BRIDGE_PLATES

    def mid(pts):
        return numpy.mean([[float(q[0]), float(q[1])] for q in pts], axis=0)
    plate = float(m["plate_y"]) if m.get("plate_y") is not None else None
    out = []
    if anchors and plate is not None:
        way = ("pavement",) if anchors[0].get("family") in ("taxi", "runway") else ()
        for p in m.get("deck_rings") or ():
            own = {tuple(numpy.round(q, 7)): float(t) for q, t in
                   zip(p["stations"], p.get("tops") or [0.0] * len(p["stations"]), strict=True)}
            ends = {}
            for a in anchors:
                tops = [own.get(tuple(numpy.round(q, 7))) for q in a["stations"]]
                if tops and None not in tops:
                    ends[a["end"]] = (a["stations"], plate + float(numpy.mean(tops)))
            if len(ends) != 2:
                continue
            # the way crosses the end LINES, which need not be the deck's
            # short sides (a deck wider than it is long) nor evenly
            # stationed: their own direction, never the line between means
            to_m, to_ll = _local(*p["ring"][0][:2])
            pts = [numpy.array([to_m(*q[:2]) for q in st]) for st, _y in ends.values()]
            dev = numpy.concatenate([q - q.mean(0) for q in pts])
            across = numpy.linalg.svd(dev)[2][0]
            sides = _end_lines(_polygon(p["ring"], to_m), across, math.inf)
            off = numpy.array([-across[1], across[0]])
            for q, (_st, y) in zip(pts, ends.values(), strict=True):
                side = min((numpy.array(sd) for sd, _n in sides), key=lambda sd, q=q: abs(
                    float(numpy.median(q @ off) - numpy.median(sd @ off))))
                # the side's own line: a rail's stub on the deck's flank faces
                # the same way
                a, b = max(zip(side[::2], side[1::2], strict=True),
                           key=lambda e: float(numpy.hypot(*(e[1] - e[0]))))
                t = (b - a) / numpy.hypot(*(b - a))
                side = side[abs((side - a) @ numpy.array([-t[1], t[0]])) <= _INSIDE_M]
                side = side[numpy.argsort(side @ across)]
                out.append((p["ring"], [to_ll(*side[0]), to_ll(*side[-1])], y, way))
        return out
    lines, ring = m.get("deck_ends") or (), m.get("deck_ring") or ()
    if len(lines) != 2 or len(ring) < 3 or not (
            m.get("free_bridge") or m.get("deck_end_graded")
            or m.get("plate_kind") in BRIDGE_PLATES):
        return []
    prof = m.get("deck_profile") or ()
    tops = m.get("deck_end_tops") or ((prof[0][1], prof[-1][1]) if prof
                                      else (m["deck_top_y"],) * 2)
    st = m.get("plate_stations") or ()
    if len(st) > 1 and plate is not None:
        c = mid(st)
        a = max(st, key=lambda q: float(numpy.hypot(*(numpy.array(q[:2]) - c))))
        b = max(st, key=lambda q: float(numpy.hypot(*numpy.subtract(q[:2], a[:2]))))
        return [(ring, [a[:2], b[:2]], plate, ())]
    return [(ring, ln, float(y), ()) for ln, y in zip(lines, tops, strict=True)]


def _polygon(ring_ll, to_m):
    """The plan polygon (its largest piece) of a ``(lat, lon)`` ring."""
    from shapely.geometry import Polygon
    poly = Polygon([to_m(la, lo) for la, lo in ring_ll]).buffer(0)
    return max(getattr(poly, "geoms", [poly]), key=lambda g: g.area)


def bridge_end_rows(sidecar: dict, rebake: dict, rd: Reading, zero) -> list:
    """One gate row per END of every recognised bridge deck (module doc,
    BRIDGE ENDS) whose placement stands on this tile; ``zero(pid, at)`` the
    written row's authored zero (``drawn_members.written_zeros``).  A line
    the drawn deck (its own rows and its unit's recognised decks) runs on
    across is a joint between two pieces, no end."""
    from drawn_site import PAVEMENT_BAR_M
    step = float(rd.law.tables.structures.bridge.abutment_sample_step_m)
    anchors: dict = {}
    for a in sidecar.get("deck_anchors", ()) or ():
        anchors.setdefault(str(a.get("object")), []).append(a)
    rows: dict = {}
    for u in rebake.get("units", ()):
        # an airport over two tiles: a neighbour tile's id is this DSF's row
        # only where it names the member's own object
        decks = [(m, prow, ends) for m in u.get("members", ())
                 for prow in [_pristine_row(rd.pristine, rd.tile, m["id"])]
                 if prow is not None and prow.def_path == m["resource"]
                 for ends in [_published_ends(m, anchors.get(m["id"], []))] if ends]
        tops = _Tops((decks[0][1].lat, decks[0][1].lon)) if decks else None
        for prow in {rd.stem(q.def_path): q for _m, q, _e in decks}.values():
            hard = _obj(os.path.join(rd.drawn.root, prow.def_path))
            _written_tops(rd.drawn, rd.stem(prow.def_path), (prow.lat, prow.lon), rd.stem,
                          solid=hard is None or not len(hard[1]), tops=tops)
        for m, prow, ends in decks:
            for ring, (p0, *_mid, p1), y, way in ends:
                to_m, to_ll = _local(*p0)
                a, b = numpy.zeros(2), numpy.asarray(to_m(*p1))
                n = numpy.array([b[1], -b[0]]) / (numpy.hypot(*b) or 1.0)
                if float(n @ (numpy.array(_polygon(ring, to_m).centroid.coords[0]) - b / 2)) > 0:
                    n = -n
                k = max(1, math.ceil(float(numpy.hypot(*b)) / step))
                line = [to_ll(*(a + (b - a) * (j / k))) for j in range(k + 1)]
                at = line[len(line) // 2]
                z = zero(m["id"], at)
                tops.driven = None if z is None else z + y
                if z is not None and sum(math.isfinite(tops.at(*_step(*q, n, step)))
                                         for q in line) * 2 > len(line):
                    continue                                    # a joint
                t = DeckTrench({}, m["id"], [Plate(ring, [line], [[tuple(n)] * len(line)],
                                                   way=way)], [], [], tops)
                t3, fails = _t3(t, rd, step, PAVEMENT_BAR_M) if z is not None else ([], [])
                read = t3 and t3[0]["stations"]
                row = _written_row(rd.drawn, prow, rd.stem)
                where = (round(at[0], 6), round(at[1], 6))
                rows.setdefault(where, {
                    "site": f"bridge_end {m['id']} {_compass(tuple(n))}", "role": "BRIDGE_END",
                    "lat": where[0], "lon": where[1], "resource": m["resource"], "deck": m["id"],
                    "written": None if row is None else rd.drawn.rows[row].kind,
                    "delta": t3[0]["worst"] if read else None,
                    "median": round(float(numpy.median([q[2] for q in read])), 3) if read else None,
                    "stations": read or [], "beside": t3[0]["beside"] if t3 else [],
                    "off": t3[0]["off"] if t3 else [],
                    "slope": t3[0]["slope"] if t3 else None,
                    "objects": [], "relief": None, "lowest_any": None,
                    "fails": [f"C4 {f[3:]}" for f in fails] if read
                    else [],
                    "verdict": "FAIL" if fails else "PASS" if read else "NOT MEASURED"})
    return [*rows.values(), *landing_rows(sidecar, rd.sample, _his_ground(sidecar, rd))]


def _his_ground(sidecar: dict, rd: Reading):
    """``[(lat, lon), ...] -> `` the pack's own ground there as its file states it, nan
    where the author drew none, and how near a deck's height it is the deck's own
    landing (``shell_rim_ground_m``, as ``airport/authored_ground.landed`` reads one)."""
    from auto_patch_v2.airport.authored_ground import read
    ends = (sidecar.get("authored_ground") or {}).get("landings")
    if not ends:
        return None
    to_m, _to_ll = _local(*ends[0]["ring_ll"][0])
    g = read(rd.drawn.root, lambda lon, lat: to_m(lat, lon))
    if g is None:
        return None
    near = float(rd.law.tables.structures.tunnel.object.shell_rim_ground_m)
    return (lambda at: g.height([to_m(*q) for q in at])), near


def landing_rows(sidecar: dict, sample, his=None) -> list:
    """One BRIDGE END row per ``authored_ground.landings`` record of ``sidecar``
    (``constraints/authored_ground.record``): ``sample(lat, lon)``, the ground,
    every :data:`LANDING_GRID_M` over the record's plan, off its edge, against the
    height it should have, on the contract's one bar; a plan ``sample`` has nothing
    of is the neighbour tile's.  Where the author's own shape lies at an END's height
    (``his``: :func:`_his_ground`) the ground should stand as far off the deck as HE
    drew it: KPHX's freeway bridge is his pads 0.12 m under its deck."""
    import shapely
    from drawn_site import PAVEMENT_BAR_M
    rows, own = [], sidecar.get("authored_ground") or {}
    for rec in own.get("landings", ()):
        to_m, to_ll = _local(*rec["ring_ll"][0])
        plan = shapely.Polygon([to_m(*q) for q in rec["ring_ll"]]).buffer(0)
        inner = plan.buffer(-0.5 * LANDING_GRID_M)
        x0, y0, x1, y1 = plan.bounds
        at = [(float(x), float(y)) for x in numpy.arange(x0, x1, LANDING_GRID_M)
              for y in numpy.arange(y0, y1, LANDING_GRID_M) if inner.covers(shapely.Point(x, y))]
        at = at or [inner.representative_point().coords[0]] if not inner.is_empty else []
        at = [to_ll(*q) for q in at]
        want = numpy.full(len(at), float(rec["z"]))
        if his is not None and rec["kind"] == "end":
            there = his[0](at) + float(own["shifts"][str(rec["structure"])])
            want = numpy.where(numpy.abs(there - want) <= his[1], there, want)
        off = [(round(la, 6), round(lo, 6), round(float(w) - z, 3))
               for (la, lo), w in zip(at, want, strict=True)
               for z in [sample(la, lo)] if z is not None and math.isfinite(z)]
        if not off:
            continue
        bad = [q for q in off if abs(q[2]) > PAVEMENT_BAR_M]
        worst = max(off, key=lambda q: abs(q[2]))
        mid = to_ll(*plan.representative_point().coords[0])
        rows.append({
            "site": f"bridge_{rec['kind']} structure {rec['structure']}", "role": "BRIDGE_END",
            "lat": round(mid[0], 6), "lon": round(mid[1], 6), "resource": "", "deck": None,
            "written": None, "delta": worst[2],
            "median": round(float(numpy.median([q[2] for q in off])), 3),
            "stations": [(*q, "level") for q in off], "beside": [], "off": bad[:12], "slope": None,
            "objects": [], "relief": None, "lowest_any": None,
            "fails": [f"C4 {len(bad)} of {len(off)} points over {PAVEMENT_BAR_M} m, the worst "
                      f"{worst[2]:+.3f} @{worst[0]},{worst[1]}"] if bad else [],
            "verdict": "FAIL" if bad else "PASS"})
    return rows


def print_row(r) -> None:
    """``drawn_check.print_report``'s lines for one deck-trench row (or a
    BRIDGE END's)."""
    if r["role"] == "BRIDGE_END":
        print(f"{r['verdict']:4s} {r['site']} @{r['lat']},{r['lon']} {r['resource']} written "
              f"{r['written']}: deck top - way worst {r['delta']} median {r['median']} "
              f"({len(r['stations'])} stations, "
              f"{'/'.join(sorted({q[3] for q in r['stations']})) or '-'})")
        for f in r["fails"]:
            print(f"       FAIL {f}")
        if r["off"]:
            print("       over the bar: " + ", ".join(f"{d:+.3f} @{la},{lo}"
                                                       for la, lo, d in r["off"]))
        if r.get("slope"):
            e = r["slope"]
            print(f"       the way slopes {100 * e['slope']:.2f} % along this end against the "
                  f"deck: at its best height ({e['shift']:+.3f}) the worst station is still "
                  f"{e['worst']:.3f} off @{e['at'][0]},{e['at'][1]} "
                  "(corner bar, RULINGS 2026-12-19b)")
        if r["beside"]:
            print(f"       not this deck's way, not judged: {len(r['beside'])} stations ("
                  f"{'/'.join(sorted({q[3] for q in r['beside']}))}) deck top - surface "
                  f"{min(q[2] for q in r['beside']):+.2f}..{max(q[2] for q in r['beside']):+.2f}")
        return
    print(f"{r['verdict']:4s} {r['site']} [{r['mode']}] @{r['lat']},{r['lon']} deck {r['deck']} "
          f"roof {r['roof']} ({r['roles_from']}); {r['plates']} plates; measured "
          + ", ".join(k for k, v in r["measured"].items() if v))
    if r.get("unwritten"):
        print("       T3 below is PUBLISHED, NOT WRITTEN (no --plan): no verdict (#2396 P1)")
    for e in r["t3"]:
        ds = [s[2] for s in e["stations"]]
        dx = [s[4] for s in e["stations"] if len(s) > 4]
        at = sum(1 for s in e["stations"] if len(s) > 5 and s[5] == "at")
        print(f"       T3 plate {e['plate'] + 1} {e['end']} end: {len(ds)} stations, "
              f"{e['over_bar']} over, top - mesh {min(ds, default=0):+.2f}.."
              f"{max(ds, default=0):+.2f} ({at} read at the line; extrapolated from outside "
              f"{min(dx, default=0):+.2f}..{max(dx, default=0):+.2f})")
    for e in r.get("parity", ()):
        if "plate" in e:
            print(f"       P2 plate {e['plate'] + 1} {e['end']} end: written - published "
                  f"{e['lo']:+.3f}..{e['hi']:+.3f} ({e['stations']} stations)")
    for e in r["t2"]:
        if "plate" in e:
            print(f"       T2 plate {e['plate'] + 1}: least underside clearance {e['least']} "
                  f"at {e['at']} off the rest band ({e['through_least']} anywhere; slab "
                  f"{e['thickness']} m)")
    for e in r["t1"]:
        print(f"       T1 roof {e['roof']} row {e['row']} on deck row {e['deck_row']}: "
              f"{e['off']:+.3f} off the authored difference")
    for e in r["t2"]:
        if "roof" in e:
            print(f"       T2 roof {e['roof']}: ground over {e['through']} vertices "
                  f"(worst {e['worst']:+.2f})")
    for e in r["t5"]:
        print(f"       T5 {e['rider']} {os.path.basename(e['resource'])} {e['state']}"
              + (f" written {e['kind']} drawn {e['drawn']} want {e['want']} ({e['off']:+.2f})"
                 if "kind" in e else ""))
    for f in r["fails"]:
        print(f"       FAIL {f}")

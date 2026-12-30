"""AIRCRAFT REACHABILITY DECIDES THE SIDE (owner RULINGS 2026-10-19ag,
issue #808; refines §27 (2026-09-12c) within one author polygon).

The owner: "the strongest indication is whether aircraft have enough
room to maneuver around a building, if the pavement on either side is too
narrow, than any amount of pavement on the other side is unreachable by
aircraft and thus must be groundside."  RULED: pavement aircraft can reach
only through a passage too narrow to manoeuvre is groundside, however much
of it lies beyond; a building with taxiable pavement around it divides
nothing.

THE READING, pure geometry over the scored faces (``roles.classify``'s
``final``), run ONCE after §27's airside-edge flip:

* the AIRCRAFT an apron face is judged for is the one the taxiway serving
  it is built for: the code letter of the NEAREST taxi-family face, and
  its pavement width (``rulesets.<authority>.taxi.width_m`` through
  ``law.tables.taxi_half_width_m``; an unlettered taxiway reads the law's
  default).  No new number: "too narrow" is narrower than that taxiway;
* where it can STAND is the airside pavement, closed by the identity weld
  (``emit.identity.weld_spacing_m``: a seam between two pages is no kerb)
  and eroded by that half-width — a building, a hole or a pavement edge
  closer than it leaves no room.  Each connected piece of that room is
  REACHABLE when the area it sweeps (the piece dilated back by the
  half-width) meets a taxi-family face or a runway: an aircraft taxis in;
* an APRON face with room, none of it reachable, is groundside
  (``open_default.unclassified_groundside_role`` names the role — the one
  derivation site of that verdict) — when it is joined to the taxi
  network by pavement at all (a detached island is the touch-chain
  ladder's to judge, save an apron §27 made by its edge: that ladder ran
  before §27, #2279) and it is a LOT: at least half of it
  is room for the law's default taxiway (a road network one page draws as
  apron, wide only at a junction or two, is passages).  A face with no
  room at all (a strip
  narrower than the aircraft) keeps its role: it is a passage or a fringe,
  never "beyond" anything.  A face carrying an apt.dat startup is never
  demoted: a stand IS evidence aircraft get there.

OSM parking areas and fences are confirmation only (19ag) and are not read.

THE AIRCRAFT IS THE AIRPORT'S SMALLEST (owner RULINGS 2026-12-02b (1),
PHLI #2279: "a small parking lot on the groundside of a hangar, has a
driveway connecting between it and the apron ... too narrow for
aircraft"): the passage is read for the smallest code letter the
airport's taxi faces carry (:func:`smallest_half_width`), the existing
taxiway width law; and (2) ONE pavement shape holding both is SLICED: the
part an aircraft sweeps from its reachable room stays apron, the rest
beyond a narrower passage goes groundside (:func:`split_by_reach`) -- the
slice runs where the sweep stops, at the building's airside frontage line
or across the narrowest passage.  §27 asks the same question of a lot it
would make apron (:class:`Access`, ``airside_edge``).
"""
from __future__ import annotations

import math
import typing as _t

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import linemerge, unary_union
from shapely.strtree import STRtree

from ..geom.capped_plane import capped_plane, plane_at
from ..geom.fixed_overlay import canonical_union
from ..geom.parts import line_parts
from ..geom.valid_area import valid_area
from ..law import Law
from ..law.tables import role_side, taxi_half_width_m
from ..model.planar import BEYOND
from .evidence import polygon_parts
from .open_default import unclassified_groundside_role
from .rules import Rules

__all__ = ["Access", "ACCESS_KEY", "Bounds", "SERVICE_LANE_KEY",
           "smallest_half_width", "split_by_reach", "unreachable_aprons"]

#: 12-02b: the evidence key of a face the aircraft-access rule judged: the
#: passage width (m) an aircraft of the airport's smallest code needs
ACCESS_KEY = "apron_access_passage_m"
#: a car park smaller than this stays the apron it touches (m2)
LEAST_LOT_M2 = 500.0
#: 12-02b (3): an airside SERVICE LANE along a building or its retaining
#: wall (baggage carts under the terminal) -- graded at apron level, not
#: apron and not groundside (``storey_edge.knife_storeys`` marks it)
SERVICE_LANE_KEY = "airside_service_lane"

#: 12-02c (owner: "Let's try code B"): the access passage is never narrower
#: than this code letter's taxiway, whatever smaller code the airport has
_ACCESS_FLOOR_CODE = "B"

#: the faces an aircraft taxis on to reach an apron (``roles.TAXI_FAMILY``;
#: the runways are handed in beside them)
_TAXI_ROLES = frozenset(("primary_parallel", "secondary_parallel", "stub",
                         "cross_connector", "junction"))


def smallest_half_width(law: Law, letters: _t.Iterable[str | None]) -> float | None:
    """RULINGS 2026-12-02b (1): half the taxiway pavement width
    (``taxi_half_width_m``) of the SMALLEST code letter among ``letters``
    -- the airport's taxi faces -- or the law's default where none is
    lettered.  "Too narrow for aircraft" is narrower than that taxiway.
    RULINGS 2026-12-02c: never narrower than code B's (:data:`_ACCESS_FLOOR_CODE`)."""
    ws = [w for w in (taxi_half_width_m(law, x) for x in set(letters) if x)
          if w and w > 0.0]
    r = min(ws) if ws else taxi_half_width_m(law, None)
    # 12-02c ("Let's try code B"): never narrower than code B's taxiway
    floor = taxi_half_width_m(law, _ACCESS_FLOOR_CODE)
    return r if r is None or not floor else max(r, floor)


def _sweep(pieces, r: float):
    """The pavement the room ``pieces`` sweep (each grown back by ``r``)."""
    return unary_union([p.buffer(r) for p in pieces]) if pieces else Polygon()


def _to_frontage(f, far_u, r: float):
    """``far_u`` grown to the FRONTAGE LINE: where the sweep stops in a
    passage's mouth it bulges in as an arc whose ends are the building
    corners (the last disc touches both); the arc's cap, cut off by its
    chord, goes beyond -- the slice runs straight across the mouth."""
    air = valid_area(f.difference(far_u))
    cut = linemerge(line_parts(far_u.boundary.intersection(air.boundary)))
    caps = []
    for seg in line_parts(cut):
        c = list(seg.coords)
        chord = LineString([c[0], c[-1]])
        if len(c) < 3 or chord.length <= 0.0 or not chord.within(f.buffer(0.05)):
            continue
        cap = valid_area(Polygon(c)).intersection(air)
        if 0.0 < cap.area <= r * chord.length:
            caps.append(cap)
    return valid_area(unary_union([far_u, *caps])) if caps else far_u


def split_by_reach(face, swept, r: float, floor: float) -> tuple[list, list]:
    """12-02b (2) ``(aircraft side, beyond)`` of ``face``, as lists of
    polygons that tile it, given the pavement an aircraft sweeps,
    ``swept``.  What it does not sweep is BEYOND only where it runs farther
    than ``r`` from the sweep (a driveway, the lot behind it); a fringe
    within ``r`` -- a kerb strip the wing overhangs -- stays on the
    aircraft side, and an aircraft-side sliver under ``floor`` m2 joins the
    beyond side.  ``([face], [])`` where nothing lies beyond."""
    f = valid_area(face)
    sw = valid_area(swept)
    reach = sw.buffer(r)
    far = [p for p in polygon_parts(f.difference(sw)) if p.difference(reach).area >= floor]
    if not far:
        return [f], []
    far_u = _to_frontage(f, valid_area(unary_union(far)), r)
    air = polygon_parts(valid_area(f.difference(far_u)))
    big = [p for p in air if p.area >= floor]
    if not big:
        return [], [f]
    tiny = [p for p in air if p.area < floor]
    return big, polygon_parts(valid_area(unary_union([far_u, *tiny])))


class Access:
    """THE AIRCRAFT-ACCESS READ of §27 (RULINGS 2026-12-02b (1)): which part
    of a lot an aircraft of half-width ``r`` reaches from the taxiways,
    runways and stands (``seeds``) over this round's airside pavement.
    :meth:`round` reads the airport's reachable room once per §27 round;
    :meth:`reached` then reads one face over its own neighbourhood (the
    face joined to the airside near it, closed by the identity weld), and
    keeps the room that meets the round's reachable room.  ``barrier``
    (the fences, as thin polygons) is no pavement: "airside never crosses
    a fence" (RULINGS 2026-11-13s (2))."""

    def __init__(self, r: float, weld: float, barrier=None, ground=None):
        self.r = float(r)
        self.weld = float(weld)
        self.barrier = barrier
        #: the ground a piece stands on (``storey_edge.OwnGround``)
        self.ground = ground
        self.tree: STRtree | None = None
        #: no taxi face, runway or stand to start from: access is not read
        self.blind = False

    def _room(self, area) -> list:
        g = area.buffer(self.weld)
        if self.barrier is not None:
            g = g.difference(self.barrier)
        return [p for p in polygon_parts(g.buffer(-(self.r + self.weld))) if p.area > 0.0]

    def round(self, air: _t.Sequence, seeds: _t.Sequence) -> None:
        """The reachable room of this round's airside pavement ``air``."""
        self.blind = not seeds
        seed = unary_union([valid_area(g) for g in seeds])
        pieces = self._room(unary_union([valid_area(g) for g in air]))
        reach = [p for p in pieces if p.buffer(self.r).intersects(seed)]
        self.tree = STRtree(reach) if reach else None

    def reached(self, face, near: _t.Sequence):
        """The part of ``face`` an aircraft sweeps, read with the airside
        faces ``near`` it (empty when none; all of it when the airport
        has nothing to start from, ``blind``)."""
        if self.blind:
            return valid_area(face)
        if self.tree is None:
            return Polygon()
        f = valid_area(face)
        win = f.buffer(3.0 * self.r + 2.0 * self.weld)
        local = unary_union([f, *[valid_area(g).intersection(win) for g in near]])
        keep = [p for p in self._room(local) if p.distance(f) < self.r
                and len(self.tree.query(p, predicate="intersects"))]
        return _sweep(keep, self.r).intersection(f)


class _Room:
    """The room an aircraft of one half-width has, and which of it is
    reachable from the taxi network (module docstring)."""

    def __init__(self, air, taxi, r: float, weld: float):
        room = air.buffer(weld).buffer(-(r + weld))
        self.r = float(r)
        self.pieces = [p for p in getattr(room, "geoms", [room]) if not p.is_empty]
        self.tree = STRtree(self.pieces) if self.pieces else None
        self.reach = {i for i, p in enumerate(self.pieces)
                      if p.buffer(r).intersects(taxi)}

    def mine(self, face) -> list[int]:
        """The room pieces standing in ``face``."""
        if self.tree is None:
            return []
        return [int(j) for j in self.tree.query(face, predicate="intersects")
                if self.pieces[int(j)].intersection(face).area > 0.0]

    def verdict(self, face) -> str:
        """``"none"`` (no room in the face), ``"reach"`` or ``"beyond"``."""
        mine = self.mine(face)
        if not mine:
            return "none"
        return "reach" if any(j in self.reach for j in mine) else "beyond"

    def mixed(self, face) -> bool:
        """``face`` holds room aircraft reach AND room beyond a passage."""
        mine = self.mine(face)
        return any(j in self.reach for j in mine) and any(j not in self.reach for j in mine)

    def reach_sweep(self, face):
        """The part of ``face`` the REACHABLE room near it sweeps."""
        if self.tree is None:
            return Polygon()
        near = [int(j) for j in self.tree.query(face.buffer(self.r), predicate="intersects")
                if int(j) in self.reach]
        return _sweep([self.pieces[j] for j in near], self.r).intersection(valid_area(face))

    def swept(self, face) -> float:
        """The share of ``face`` the room in it sweeps."""
        mine = self.mine(face)
        if not mine or face.area <= 0.0:
            return 0.0
        return unary_union([self.pieces[j].buffer(self.r) for j in mine]
                           ).intersection(face).area / face.area


def cell_pieces(parts, grid: float) -> list:
    """``parts`` snapped to the cells' noding grid, one POLYGON each (a cell
    carries no MultiPolygon, ``fence_division.split_at_fences``)."""
    return sorted((q for p in parts for q in polygon_parts(shapely.set_precision(p, grid))
                   if q.area > 0.0), key=lambda q: -q.area)


def _slice_beyond(final: list[list], i: int, room: "_Room", lot_room: "_Room",
                  rules: Rules, r: float, extra: list) -> float:
    """12-02b (2): cut apron face ``final[i]`` at the edge of what aircraft
    sweep; each piece beyond that is a LOT by the 19ag test goes groundside
    (``open_default.unclassified_groundside_role``), appended to ``extra``
    as ``<ref>#reach<k>``.  Returns the m2 sent groundside."""
    f = final[i]
    floor = 2.0 * r * r
    air, far = split_by_reach(f[2], room.reach_sweep(f[2]), r, floor)
    lots = [p for p in far if lot_room.swept(p) * 2.0 >= 1.0]
    if not lots or not air:
        return 0.0
    grid = float(rules.cells.snap_grid_m)
    keep = cell_pieces([valid_area(f[2].difference(unary_union(lots)))], grid)
    lots = cell_pieces(lots, grid)
    if not keep or not lots:
        return 0.0
    final[i] = [f[0], f[1], keep[0], *f[3:]]
    extra.extend([f[0], f"{f[1]}#reach{k}", p, *f[3:]] for k, p in enumerate(keep[1:], 1))
    for k, p in enumerate(lots, len(keep)):
        role, evid = unclassified_groundside_role(p, rules, road_reached=False)
        extra.append([role, f"{f[1]}#reach{k}", p, None,
                      {**dict(f[4]), **evid, "kind": role, ACCESS_KEY: round(2.0 * r, 2),
                       "unreachable_by_aircraft_half_width_m": float(r)}, *f[5:]])
    return float(sum(p.area for p in lots))


class Bounds(_t.NamedTuple):
    """What bounds the pavement aircraft stand on (RULINGS 2026-12-23o): the
    mapped roads and parking aisles (centrelines), the mapped car parks, the
    buildings and the fences (areas)."""

    roads: _t.Sequence
    aisles: _t.Sequence = ()
    car_parks: _t.Sequence = ()
    buildings: _t.Sequence = ()
    fences: _t.Sequence = ()


def _out_to_its_bounds(ground, slabs: _t.Sequence, taxi, bounds: Bounds, r: float,
                      law: Law, rules: Rules, surface=None):
    """``ground`` and the pavement continuous with it (owner RULINGS
    2026-12-23o: pavement continuous with a taxiway or apron and at its level
    is apron, whether or not aircraft are kept off it today, out to the road
    that bounds it): what an aircraft of half-width ``r`` reaches over
    ``slabs`` from ``taxi`` without crossing one of ``bounds``.  A part along a
    mapped car park or parking aisle is car park, and one whose ground
    (``surface``, ``storey_edge.OwnGround``) is no pavement's -- it departs so
    that it shows (``[cockpit] visual_m``) from the plane nearest it a
    pavement may take -- is not at that level: neither is given back."""
    half = 0.5 * float(rules.service.road_width_m)
    weld = float(law.tables.emit.identity.weld_spacing_m)
    parked = [*[ln.buffer(half) for ln in bounds.aisles], *bounds.car_parks]
    # (in full precision GEOS refused this union, or gave it back with one outline in another:
    # MEASURED LFMN, LGAV, a road and one outline of a map of fences)
    divided = valid_area(canonical_union([*[ln.buffer(half) for ln in bounds.roads], *parked,
                                          *bounds.buildings, *bounds.fences]))
    pavement = unary_union([*slabs, taxi]).buffer(weld)
    room = _Room(pavement.difference(divided), taxi, r, 0.0)
    sides = polygon_parts(pavement.difference(divided))
    tree = STRtree(sides)
    # (only a ring that crosses itself is mended: ``valid_area`` also takes the grid off,
    # and an apron's reach moved with it.  MEASURED KUAO one ring; KPHX 33.4232,-112.0190
    # none, and a 0.5 m ridge when all were mended)
    around = {j: room.pieces[j].buffer(2.0 * r) for j in room.reach}
    around = {j: a if a.is_valid else valid_area(a) for j, a in around.items()}
    grown = [around[j].intersection(sides[int(k)])
             for j in sorted(room.reach)
             for k in tree.query(room.pieces[j], predicate="intersects")]
    cars = STRtree(parked)
    more = [q for q in polygon_parts(valid_area(unary_union(grown).difference(ground)))
            if q.area >= float(rules.cells.min_area_m2)
            and not len(cars.query(q, predicate="dwithin", distance=weld))
            and is_level(q, surface, law)]
    out = unary_union([ground, *more])
    # (a building with apron all round it stands on the apron, a road with
    # apron on both sides runs on it)
    out = unary_union([out, *[b for b in bounds.buildings if b.buffer(weld).difference(b)
                              .difference(out).area < float(rules.cells.min_area_m2)]])
    shut = half + weld
    both = valid_area(out.buffer(shut, join_style="mitre").buffer(-shut, join_style="mitre"))
    return valid_area(unary_union([out, both.intersection(divided)]))


def _road_along(face: Polygon, edge, roads: _t.Sequence, rules: Rules):
    """The ground in ``face`` of the ``roads`` that run along ``edge``, with
    the sliver between; empty where none runs a road's length."""
    half, reach = 0.5 * float(rules.service.road_width_m), float(rules.lot.narrow_road_width_m)
    # (a face cut on the snap grid carries its precision into the overlay, which GEOS refused:
    # MEASURED KPHX, "side location conflict"; its edge into its buffer, which came back
    # crossing itself: MEASURED LDSP)
    edge = shapely.set_precision(edge, 0.0)
    side = valid_area(face).intersection(edge.buffer(reach))
    on = line_parts(unary_union(roads).intersection(side)) if roads and not side.is_empty else []
    if sum(ln.length for ln in on) < max(float(rules.service.min_run_m), reach):
        return Polygon()
    run = unary_union(on)
    shut = unary_union([edge.buffer(rules.cells.on_tol_m).intersection(run.buffer(2.0 * reach)),
                        run.buffer(half)]).buffer(half, join_style="mitre").buffer(
                            -half, join_style="mitre")
    return face.intersection(shut).intersection(run.buffer(reach))


def _name_bounding_roads(final: list[list], cut: _t.Sequence[int], bounds: Bounds | None,
                         stands: STRtree | None, law: Law, rules: Rules) -> None:
    """A mapped road that runs along an apron and bounds it (RULINGS
    2026-12-23o) is a road, on the apron's own page too (KPHX ``pav202``,
    1,391 m of it): cut out of the lots ``cut`` (indices of ``final``: parts
    the slice took off an apron), and, the road being one, out of the airside
    face it runs on along, on that face's side away from the airside.  Ground
    with a stand on it (``stands``) is no road, and what the roads cut off from
    all the airside is a lot past them (KPHX 33.43620, -112.01229: car park)."""
    if bounds is None or not len(bounds.roads):
        return
    roads, grid = STRtree(list(bounds.roads)), float(rules.cells.snap_grid_m)
    weld = float(law.tables.emit.identity.weld_spacing_m)
    bounding: set[int] = set()

    def take(f: list, edge, which: _t.Sequence[int], tag: str) -> bool:
        road = _road_along(f[2], edge, [roads.geometries[k] for k in which], rules)
        parts = [] if road.is_empty else [
            q for q in cell_pieces([valid_area(road)], grid)
            if stands is None or not len(stands.query(q, predicate="contains"))]
        rest = cell_pieces([valid_area(f[2].difference(unary_union(parts)))], grid) \
            if parts else []
        if not rest:
            return False
        f[2] = rest[0]
        final.extend([*f[:2], q, *f[3:]] for q in rest[1:])
        final.extend(["service_road", f"{f[1]}{tag}{k}", q, None,
                      {"kind": "service_road", "bounding_road": 1.0}, *f[5:]]
                     for k, q in enumerate(parts))
        return True

    air = [f for f in final if role_side(law, f[0]) == "airside"]
    tree = STRtree([f[2] for f in air])
    aprons = unary_union([f[2] for f in air if f[0] == "apron"])
    for f in [final[i] for i in cut]:
        which = [int(k) for k in roads.query(f[2], predicate="intersects")]
        if take(f, aprons.intersection(f[2].buffer(float(rules.lot.narrow_road_width_m))),
                which, "#road"):
            bounding.update(which)
    if not bounding:
        return
    pieces: list[list] = []
    for f in air:
        which = [int(k) for k in roads.query(f[2], predicate="intersects") if int(k) in bounding]
        if which:
            near = [air[int(k)][2] for k in tree.query(f[2].buffer(weld))
                    if air[int(k)] is not f]
            n = len(final)
            if take(f, f[2].boundary.difference(unary_union(near).buffer(weld)), which, "#road"):
                pieces.extend([f, *(q for q in final[n:] if q[0] == f[0])])
    air = [f for f in final if role_side(law, f[0]) == "airside"]
    tree = STRtree([f[2] for f in air])
    for f in pieces:
        if f[0] == "apron" and len(tree.query(f[2], predicate="dwithin", distance=weld)) < 2 \
                and (stands is None or not len(stands.query(f[2], predicate="contains"))):
            f[0], evid = unclassified_groundside_role(f[2], rules, road_reached=True)
            f[3], f[4] = None, {**dict(f[4]), **evid, "kind": f[0]}


def is_level(area, surface, law: Law) -> bool:
    """Whether the ground under ``area`` is a pavement's
    (:func:`_out_to_its_bounds`); ground that cannot be read is."""
    if surface is None or getattr(surface.airport, "dem", None) is None:
        return True
    x0, y0, x1, y1 = area.bounds
    step = max(math.sqrt(area.area) / 20.0, 1.0)
    x, y = (g.ravel() for g in np.meshgrid(np.arange(x0, x1, step), np.arange(y0, y1, step)))
    on = shapely.contains_xy(area, x, y)
    x, y = x[on], y[on]
    z = np.asarray(surface.z_many(x, y), dtype=float)
    ok = np.isfinite(z)
    if ok.sum() < 6:
        return True
    plane = capped_plane(np.column_stack([x[ok], y[ok]]), z[ok],
                         float(law.tables.common.pavement_max_grade))
    off = z[ok] - plane_at(plane, x[ok], y[ok])
    return bool(np.sqrt(np.mean(off ** 2)) <= float(law.tables.emit.cockpit.visual_m))


def _airside_round(face: Polygon, air, weld: float) -> bool:
    """Whether airside pavement (``air``) runs along half ``face``'s boundary."""
    around = air.intersection(face.buffer(2.0 * weld)).difference(face)
    return 2.0 * face.boundary.intersection(around.buffer(weld)).length >= face.length


def unreachable_aprons(final: list[list], runways, law: Law, rules: Rules,
                       startups: _t.Sequence[tuple[float, float]] = (),
                       bridge=None, helipads: _t.Sequence = (),
                       slice_beyond: bool = False, fixed: _t.Sequence[tuple] = (),
                       letters: _t.Sequence = (), ground=None, bounds: Bounds | None = None,
                       surface=None) -> dict[str, float]:
    """Demote every apron face of ``final`` aircraft cannot reach (module
    docstring), in place.  ``runways`` are the runway polygons, ``startups``
    the apt.dat 1300 positions in the frame.  ``bridge`` -- the building
    pads cut out of the pavement (``planar/reach_after_pads``) -- joins
    the pavement for the "joined to the taxi network" read only: the room
    never crosses it.  ``helipads`` -- the row-102 pad rings (#2324): a
    face a pad touches is never beyond (a helicopter reaches its pad, and
    the apron the pad fronts, by air).  ``slice_beyond`` (12-02b (2), the
    classify call): a face holding room aircraft reach AND a lot beyond a
    narrower passage is sliced (``_slice_beyond``; pieces appended to
    ``final``).  ``fixed`` -- ``(polygon, role)`` of the airside cells
    classify minted before ``final`` -- is airside pavement too, read as
    §27's access read reads it (a taxi or runway cell is a start), and
    ``letters`` the code letters of those taxi cells.  ``ground`` -- the only
    ground aircraft use (``sources.aircraft_ground``; ``None``: not stated) --
    takes the aprons' parts beyond it off, where together they are
    :data:`LEAST_LOT_M2` and more; with ``bounds`` it runs on over the
    pavement continuous with it (:func:`_out_to_its_bounds`, the levels read
    on ``surface``).  Returns the report counters."""
    out = {"reach_demoted": 0, "reach_demoted_m2": 0.0, "reach_kept_passage": 0,
           "reach_sliced": 0, "reach_sliced_m2": 0.0}
    aprons = [f for f in final if f[0] == "apron" and not f[4].get(SERVICE_LANE_KEY)]
    # (a neck no taxi centreline, named or not, touches is taxi family on no
    # evidence, §43 (1): where the ground aircraft use is known it is judged as
    # the apron it was -- KPHX ``pav73``, a truck yard 381 m from any route; so
    # is what a page's routes leave, taxi family on its width alone)
    loose = [f for f in final if ground is not None and f[0] == "junction"
             and (f[4].get("neck_cut") and not float(f[4].get("n_taxi") or 0.0)
                  and not float(f[4].get("n_taxi_unnamed") or 0.0)
                  or f[4].get("q3_taxiway") and f[4].get("near_route") == 0.0)]
    taxis = [f for f in final if f[0] in _TAXI_ROLES and not any(f is q for q in loose)]
    if not aprons or not (taxis or runways):
        return out
    air = unary_union([f[2] for f in final if role_side(law, f[0]) == "airside"]
                      + [g for g, _r in fixed])
    starts = _TAXI_ROLES | frozenset(law.tables.precedence.runway_family.members)
    taxi = unary_union([f[2] for f in taxis] + list(runways)
                       + [g for g, r in fixed if r in starts])
    weld = float(law.tables.emit.identity.weld_spacing_m)
    stands = [Point(xy) for xy in startups]
    stree = STRtree(stands) if stands else None
    pad_polys = [Polygon(r) for r in helipads]
    ptree = STRtree(pad_polys) if pad_polys else None
    # only pavement JOINED to the taxi network can lie beyond a passage: a
    # detached island is the touch-chain ladder's (``roles.classify``)
    closed = (air if bridge is None or bridge.is_empty
              else unary_union([air, bridge])).buffer(weld)
    joined = unary_union([g for g in getattr(closed, "geoms", [closed])
                          if g.intersects(taxi)])
    r0 = taxi_half_width_m(law, None)
    # 12-02b (1): the aircraft is the airport's SMALLEST
    r = smallest_half_width(law, [f[3] for f in taxis] + list(letters))
    if not r0 or r0 <= 0.0 or not r or r <= 0.0:
        return out
    lot_room = _Room(air, taxi, float(r0), weld)
    room = lot_room if float(r) == float(r0) else _Room(air, taxi, float(r), weld)
    extra: list[list] = []
    for i, f in enumerate(final):
        if f[0] != "apron" or f[4].get(SERVICE_LANE_KEY):
            continue
        face = f[2]
        # a detached island is the touch-chain ladder's -- which ran before
        # §27: an apron §27 made by its edge alone is judged here wherever
        # it lies (#2279 PHLI ``pav57``: its only path to the taxiways was
        # a lot §27 no longer makes apron)
        if not face.intersects(joined) and not f[4].get("airside_edge_flip"):
            continue
        if stree is not None and len(stree.query(face, predicate="contains")):
            continue
        if ptree is not None and len(ptree.query(face.buffer(weld), predicate="intersects")):
            continue
        verdict = room.verdict(face)
        if verdict == "reach" and slice_beyond and room.mixed(face):
            m2 = _slice_beyond(final, i, room, lot_room, rules, float(r), extra)
            if m2 > 0.0:
                out["reach_sliced"] += 1
                out["reach_sliced_m2"] += m2
            continue
        if verdict != "beyond":
            continue
        # A LOT, NOT A ROAD NETWORK: most of the face must be wide pavement
        # for the law's default taxiway (``taxi_half_width_m(law, None)``) —
        # HECA ``dsf:objpav1``'s perimeter roads, one page drawn as apron,
        # have 16-58 m2 of room at their junctions and are passages
        if lot_room.swept(face) * 2.0 < 1.0:
            out["reach_kept_passage"] += 1
            continue
        role, evid = unclassified_groundside_role(face, rules, road_reached=False)
        f[0] = role
        f[4] = {**dict(f[4]), **evid, "unreachable_by_aircraft_half_width_m": float(r),
                ACCESS_KEY: round(2.0 * float(r), 2)}
        out["reach_demoted"] += 1
        out["reach_demoted_m2"] += float(face.area)
    final.extend(extra)
    grid = float(rules.cells.snap_grid_m)
    slabs = [f for f in final if ground is not None and f[0] == "apron"] + loose
    if slabs and bounds is not None:
        ground = _out_to_its_bounds(ground, [f[2] for f in slabs], unary_union(
            [taxi, *[p.buffer(weld) for p in stands]]), bounds, float(r),
                                   law, rules, surface)
    # (measured across the pages: a street is drawn as many)
    beyond = unary_union([q for q in polygon_parts(unary_union(
        [valid_area(f[2].difference(ground)).buffer(weld) for f in slabs]))
        if q.area >= LEAST_LOT_M2])
    cut: list[int] = []
    for f in slabs:
        lots = cell_pieces([valid_area(f[2].difference(ground).intersection(beyond))], grid)
        if f[4].get("q3_taxiway"):   # (a fire station's yard has the airside round it)
            lots = [q for q in lots if not _airside_round(q, air, weld)]
        if not lots:
            continue
        rows = [[*f[:2], q, *f[3:]] for q in cell_pieces(
            [valid_area(f[2].difference(unary_union(lots)))], grid)]
        for q in lots:
            role, evid = unclassified_groundside_role(q, rules, road_reached=False)
            rows.append([role, f[1], q, None, {**dict(f[4]), **evid, "kind": role}, *f[5:]])
        f[:] = rows[0]
        if f[0] != "apron":
            cut.append(next(i for i, q in enumerate(final) if q is f))
        cut.extend(len(final) + k for k, r in enumerate(rows[1:]) if r[0] != "apron")
        # (the mark says a lot: an apron's other parts do not carry it)
        final.extend([r[0], f"{r[1]}{'#air' if r[0] == 'apron' else BEYOND}{k}", *r[2:]]
                     for k, r in enumerate(rows[1:], 1))
        out["reach_sliced"] += 1
        out["reach_sliced_m2"] += float(sum(q.area for q in lots))
    _name_bounding_roads(final, cut, bounds, stree, law, rules)
    return out

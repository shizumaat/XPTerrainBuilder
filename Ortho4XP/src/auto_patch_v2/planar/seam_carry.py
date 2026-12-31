"""THE SOLVED SURFACE CARRIED THROUGH THE TILE-SEAM BAND — structure cuts
(owner RULINGS 2026-12-11, amends §38 (1)/(4)) and airside pavement (#1645);
spec ``docs/specs/seam-cut-carry-20261211.md``.

§38 cuts a band ``[emit.seam] half_width_m`` each side of a graticule line out
of the map: the mesh drapes the DEM there and every band-edge vertex is a DEM
``Pin``.  Across a STRUCTURE CUT that drape is a dam — KPHX's tunnel ramp
floor at 334.39 m met band pins at 340.37 / 341.47 m.  Owner 2026-12-11:
"Yes … ideally it would be great if we could perfectly match the two edges
and keep the terrain we want".  So:

* a face whose claiming region is a structure cut or airside pavement
  (:func:`carry_roles`) is KEPT in the band (``planar/ribbons._faces_of``);
* the graticule line, clipped to the carried regions in the band, is a noding
  line (:func:`centre_lines`), and no sliver merge joins two faces across it
  (``planar/overlay.merge_slivers``), so no carried face straddles the tile
  line;
* a carried face's vertices are free, never seam pins
  (:func:`carried_vertices`, read by ``planar/build._seam_vertices``);
* a carried vertex on the line takes the line's exact value, and one at a
  mesh edge station the station's (:func:`exact_keys`), so both tile pieces
  write the same text the mesh's edge reads (``emit/seam_stations`` adds the
  stations no planar vertex stands at).

AIRSIDE PAVEMENT (#1645).  KPHX's apron crosses lon −112 where the DEM climbs
1.27 m in 13 m: no apron limit can be met beside pins on that ground.  So the
pavement aircraft roll on is carried as a structure cut is.  THE RUNWAY IS
NOT: its law READS the pins — the chord takes them as knots and a CIFP
threshold yields to them (``constraints/runway_chord``, ``threshold_seam``;
RULINGS 2026-10-26b) — so the band across a runway stays the DEM's, and a
vertex a runway face shares with carried pavement stays a pin.

THE PADS THE AIRSIDE HOLDS (#1645) are carried with it (:func:`carries`).  A
held block is one flat level its apron frontage sets; band pins on its rim are
that level's equals in the same solve.  MEASURED KPHX Terminal 4: 38 pins on
its pad at the ground 4 m under the apron seated the terminal 2.4 m low and
pulled the apron round it down.  The building's other parts (its ramp
landings, lower levels, strips and collars) state their levels from the block,
so they are carried too; a pad no airside holds keeps its pins.

A ROAD OR LOT A STRUCTURE HOLDS on both sides of the line is carried too
(:func:`held_ways`; master 2026-12-23 from RULINGS 2026-12-11).  His ground and the
pads of ours cross the line at their level, and pavement between them pinned at
the survey is a hump or a dip across it.  MEASURED KPHX: the roads under
Terminal 4 at 337.5 on both sides, pinned at 340.3 to 341.3 between
(33.435149, -112.000076); the lots on its upper level, 343.3, pinned at 342.0 on a
line between two survey points 54 m apart (33.434787, -112.000045).

SO IS ONE THAT RUNS ONTO WHAT IS CARRIED (coordinator 2026-12-24): the airside, a
block it holds or the pack's ground crosses the line at its own level, and a road
or lot that joins it in the band, at once or through another, pinned there at the
survey is a step beside it.  MEASURED KPHX: 344.8 on a taxiway and 341.97 four
metres on (33.43627, -112.000); 344.87 at a terminal and 342.1 one metre on
(33.43476, -112.000).  Read off the plans alone, no survey: each tile's own run
frees the same.  Not at a structure cut: its road meets the survey at the top.

``[emit.seam] carry_structure_cuts = false`` turns every function here into
a no-op (:func:`carry_roles` is empty): §38's drape everywhere.
"""
from __future__ import annotations

import math
import typing as _t

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from ..law import Law
from ..law.tables import identity_dp

__all__ = ["carry_roles", "carries", "held_ways", "joined_ways", "graticule_xy", "centre_lines",
           "carried_vertices", "exact_keys"]

#: metres per degree of latitude (the census's and the emitter's figure)
_M_PER_DEG_LAT = 110540.0
_M_PER_DEG_LON_EQ = 111320.0
#: two plans this near one another meet (m; the snap grid closes it)
_JOIN_M = 0.1


def carry_roles(law: Law) -> frozenset[str]:
    """The STRUCTURE CUTS — every value role that is a structure
    (``precedence.toml`` ``value = true, structure = true``: the tunnel,
    door, wall-corridor and garage ramps) — and the AIRSIDE PAVEMENT but the
    runway family (``law.tables.rolled_on_roles``: apron and taxi family;
    module doc).  Empty when the law's ``carry_structure_cuts`` is off."""
    if not law.tables.emit.seam.carry_structure_cuts:
        return frozenset()
    from ..law.tables import is_structure_role, is_value_role, rolled_on_roles
    cuts = {r for r in law.tables.precedence.roles
            if is_value_role(law, r) and is_structure_role(law, r)}
    return frozenset(cuts | rolled_on_roles(law)) - _runway_roles(law)


def joined_ways(bands: _t.Sequence[Polygon], cells: _t.Iterable, carried: _t.Callable,
                law: Law):
    """The plan in the ``bands`` of the roads and lots of ``cells`` that join there,
    at once or through one another, a level that is ``carried`` (:func:`carries`)
    across the tile line (module doc)."""
    from ..law.tables import LOT_ROLES, is_structure_role
    from ..model.planar import PIT_BANK_PREFIX, ROAD_ROLES
    ways, held = [], []
    zone = unary_union(bands)
    for c in cells if carry_roles(law) and not zone.is_empty else ():
        plan = c.polygon if hasattr(c, "polygon") else Polygon(c.ring, c.holes)
        if not plan.intersects(zone):
            continue
        plan = shapely.make_valid(plan).intersection(zone)
        if carried(c):
            if not (is_structure_role(law, c.role) or
                    (c.ref or "").startswith(PIT_BANK_PREFIX)):
                held.append(plan)
        elif c.role in (*ROAD_ROLES, *LOT_ROLES):
            ways.append(plan)
    held = unary_union(held)
    return unary_union([p for p in shapely.get_parts(unary_union([w.buffer(_JOIN_M) for w in ways]))
                        if p.dwithin(held, _JOIN_M)]).intersection(zone)


def held_ways(airport, bands: _t.Sequence[Polygon], lots: _t.Iterable[Polygon], law: Law):
    """The plan in the ``bands`` of the mapped roads on the ground and of the
    ``lots`` that a structure of the pack's ground HOLDS at the tile line (module
    doc): on both sides of it the pavement, or what it runs into, comes onto
    ground of one structure at one level, too near for its steepest grade to
    reach the survey between."""
    g = getattr(airport, "authored_ground", None)
    ground = g.ground() if g is not None and bands and carry_roles(law) else ()
    if not ground:
        return Polygon()
    from ..airport.road_ways import low_roads
    from .object_floor_cells import lies_over
    rides = lies_over(airport, g, law)
    paving = [(ln.buffer(half, cap_style="flat"), float(law.tables.common.road_max_grade))
              for ln, half in low_roads(airport.osm_ways, law)]
    paving += [(p, float(law.tables.common.pavement_max_grade)) for p in lots]
    on, met = shapely.STRtree([p for p, _c in paving]), shapely.STRtree(
        [s.polygon for s in ground])
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)
    # (one segment of the tile's edge: as far as a pin's line reads the survey)
    reach, to_ll = _M_PER_DEG_LAT / law.tables.emit.seam.edge_segments, \
        airport.frame.transformers()[1]
    out = []
    for band in bands:
        axis, line = _band_line(band, to_ll)
        for i in on.query(band, predicate="intersects").tolist():
            plan, cap = paving[i]
            for part in shapely.get_parts(plan.intersection(band)):
                if part.area <= 0.0:
                    continue
                survey = float(airport.dem.z(part.centroid.x, part.centroid.y))
                window = part.buffer(reach)
                net = unary_union([p for p in shapely.get_parts(unary_union(
                    [paving[k][0] for k in on.query(window, predicate="intersects")])
                    .intersection(window)) if p.intersects(part)])
                sides: tuple[list, list] = ([], [])
                for s in (ground[k] for k in met.query(net, predicate="intersects")):
                    beyond = net.intersection(s.polygon).difference(band)
                    # (nothing beyond the band is ONE part, an empty polygon)
                    for q in () if beyond.is_empty else shapely.get_parts(beyond):
                        way = shapely.shortest_line(q, part)
                        z = float(s.at(shapely.get_coordinates(way)[:1])[0]) + rides.get(
                            s.structure, 0.0)
                        if abs(z - survey) > cap * way.length:
                            at = to_ll(*q.representative_point().coords[0])
                            sides[at[axis == "lon"] > line].append((s.structure, z))
                if any(a == b and abs(y - z) <= level for a, y in sides[0] for b, z in sides[1]):
                    out.append(part)
    return unary_union(out)


def carries(law: Law, held: _t.Iterable[str], ways=None) -> _t.Callable[..., bool]:
    """``(region, a point of its face) -> bool``: is the face carried through the band?  A region of
    a carried role (:func:`carry_roles`), or any part of a building with a
    pad the airside HOLDS (``held``: the refs of ``Registries.held``), or a
    face of the pack's authored ground (one height per structure, the tile
    line through it or not) or of ours under a road it draws, with the bank at
    its open edge, or a road's or a lot's there in ``ways`` (:func:`held_ways`,
    :func:`joined_ways`)."""
    from ..law.tables import LOT_ROLES, is_rigid_role
    from ..model.structures import on_pack_ground
    from ..model.planar import PIT_BANK_PREFIX, ROAD_ROLES, pad_block
    roles = carry_roles(law)
    blocks = frozenset(pad_block(r) for r in held) if roles else frozenset()
    return lambda r, at=None: (r.role in roles
                      or is_rigid_role(law, r.role) and pad_block(r.ref) in blocks
                      or bool(roles) and on_pack_ground((r.ref or "").removeprefix(PIT_BANK_PREFIX))
                      or at is not None and ways is not None
                      and r.role in (*ROAD_ROLES, *LOT_ROLES) and ways.contains(at))


def _runway_roles(law: Law) -> frozenset[str]:
    """The roles whose law reads the seam pins (module doc)."""
    return frozenset(law.tables.precedence.runway_family.members)


def graticule_xy(to_xy, to_ll, lon: float, lat: float) -> tuple[float, float]:
    """The frame point that COMES BACK as ``(lat, lon)``: one Newton step
    against the frame's round trip, which is not the identity (13an: the
    meridian round-trips 0.0237 m east at SPLP)."""
    x, y = to_xy(lon, lat)
    la2, lo2 = to_ll(x, y)
    return to_xy(lon - (lo2 - lon), lat - (la2 - lat))


def _band_line(band: Polygon, to_ll) -> tuple[str, int]:
    """``("lon", L)`` for a meridian band, ``("lat", L)`` for a parallel."""
    c = band.representative_point()
    lat, lon = to_ll(c.x, c.y)
    d_lon = abs(lon - round(lon)) * _M_PER_DEG_LON_EQ * math.cos(math.radians(lat))
    d_lat = abs(lat - round(lat)) * _M_PER_DEG_LAT
    return ("lon", int(round(lon))) if d_lon <= d_lat else ("lat", int(round(lat)))


def _stations(lo: float, hi: float, n: int, step: float) -> list[float]:
    """Every edge station ``k / n`` in ``[lo, hi]``, the two ends, and
    points ``step`` apart between them (degrees along the line)."""
    out = {lo, hi}
    out.update(k / n for k in range(math.ceil(lo * n), math.floor(hi * n) + 1))
    m = max(1, int(math.ceil((hi - lo) / step)))
    out.update(lo + (hi - lo) * i / m for i in range(1, m))
    return sorted(out)


def centre_lines(airport, bands: _t.Sequence[Polygon],
                 cut_polys: _t.Sequence[Polygon], law: Law) -> list[LineString]:
    """The graticule line of each band, clipped to the carried regions
    standing in it — the noding line that splits a carried face at the tile
    line.  ``cut_polys``: the polygons of the regions :func:`carries`
    names."""
    if not bands or not cut_polys or not carry_roles(law):
        return []
    from ..law.tables import chord_cap_m
    to_xy, to_ll = airport.frame.transformers()
    n = int(law.tables.emit.seam.edge_segments)
    step_m = min(chord_cap_m(law, r) for r in carry_roles(law))
    out: list[LineString] = []
    for band in bands:
        cuts = [p for p in cut_polys if p.intersects(band)]
        if not cuts:
            continue
        zone = unary_union(cuts).intersection(band)
        if zone.is_empty:
            continue
        axis, line = _band_line(band, to_ll)
        x0, y0, x1, y1 = zone.bounds
        corners = [to_ll(x, y) for x in (x0, x1) for y in (y0, y1)]
        along = [c[0] for c in corners] if axis == "lon" else [c[1] for c in corners]
        pad = 1.0e-5
        lo, hi = min(along) - pad, max(along) + pad
        m_along = _M_PER_DEG_LAT if axis == "lon" else \
            _M_PER_DEG_LON_EQ * math.cos(math.radians(line))
        pts = [graticule_xy(to_xy, to_ll, float(line), s) if axis == "lon"
               else graticule_xy(to_xy, to_ll, s, float(line))
               for s in _stations(lo, hi, n, step_m / m_along)]
        cut = LineString(pts).intersection(zone)
        out.extend(g for g in shapely.get_parts(cut)
                   if isinstance(g, LineString) and g.length > 0.0)
    return out


def _carried_faces(faces: _t.Sequence[tuple[Polygon, _t.Any]],
                  bands: _t.Sequence[Polygon], tol: float) -> list[Polygon]:
    """The faces reaching into a band by more than ``tol`` — every one there
    is carried, the others were dropped (``planar/ribbons._faces_of``); a
    pad's one face runs on past the band (``merge_platform_faces``)."""
    if not bands:
        return []
    inner = unary_union([b.buffer(-2.0 * tol) for b in bands])
    shapely.prepare(inner)
    return [p for p, _r in faces if inner.intersects(p)]


def carried_vertices(faces: _t.Sequence[tuple[Polygon, _t.Any]],
                     bands: _t.Sequence[Polygon],
                     vxy: _t.Sequence[tuple[float, float]], tol: float,
                     law: Law) -> frozenset[int]:
    """The vertices (indices into ``vxy``) within ``tol`` of a carried face:
    free vertices of their own law, never seam pins — but for one a RUNWAY
    face holds too, which stays the runway's pin (module doc)."""
    polys = _carried_faces(faces, bands, tol)
    if not polys or not len(vxy):
        return frozenset()
    pts = shapely.points(np.asarray(vxy, dtype=float))

    def near(ps: _t.Iterable[Polygon]) -> np.ndarray:
        hit = np.zeros(len(vxy), dtype=bool)
        for p in ps:
            hit |= shapely.dwithin(pts, p, tol)
        return hit

    runway = _runway_roles(law)
    kept = near(p for p, r in faces if getattr(r, "role", None) in runway
                and any(shapely.dwithin(p, b, tol) for b in bands))
    return frozenset(int(i) for i in np.flatnonzero(near(polys) & ~kept))


def exact_keys(carried: _t.Iterable[int], lat, lon, law: Law, tol_m: float,
               edges: _t.Iterable[tuple[int, int]] = (),
               rings: _t.Iterable[_t.Sequence[int]] = ()) -> dict[int, tuple[float, float]]:
    """``{vertex: (lat, lon)}`` for the carried vertices on a graticule
    line: the line's exact value, and at a mesh edge station (``k /
    edge_segments`` degrees, within ``tol_m``) the station's — the nearest
    vertex takes a station, so no two vertices share one key.

    NO TWO ``edges`` MAY LIE ON EACH OTHER: of two neighbours of one vertex
    moved onto the line on the same side of it, the one that stood nearer the
    line keeps it and the other keeps its own place.  MEASURED KPHX
    (33.430545, -112): a taxiway's corner just beside the line came onto it
    0.5 m along an edge already there, and the face folded back on itself.

    NOR MAY ONE OF ``rings`` FOLD (the faces' own): the farthest vertex of it whose
    own place keeps it simple keeps that.  MEASURED LOWS (47.7940012, 13): a strip of
    a lot 0.5 m wide, one side on the line, and a vertex of the other, 0.26 m beside
    it, came over to the first: a bow-tie, and verify refused the airport."""
    n = int(law.tables.emit.seam.edge_segments)
    out: dict[int, tuple[float, float]] = {}
    station_of: dict[tuple[int, float], tuple[float, int]] = {}
    for v in sorted(carried):
        la, lo = float(lat[v]), float(lon[v])
        m_lon = _M_PER_DEG_LON_EQ * max(math.cos(math.radians(la)), 1.0e-6)
        if abs(lo - round(lo)) * m_lon <= tol_m:
            lo = float(round(lo))
            d = abs(la * n - round(la * n)) / n * _M_PER_DEG_LAT
            if d <= tol_m:
                key = (0, round(la * n) / n)
                if d < station_of.get(key, (math.inf, -1))[0]:
                    station_of[key] = (d, v)
            out[v] = (la, lo)
        elif abs(la - round(la)) * _M_PER_DEG_LAT <= tol_m:
            la = float(round(la))
            d = abs(lo * n - round(lo * n)) / n * m_lon
            if d <= tol_m:
                key = (1, round(lo * n) / n)
                if d < station_of.get(key, (math.inf, -1))[0]:
                    station_of[key] = (d, v)
            out[v] = (la, lo)
    for (axis, s), (_d, v) in station_of.items():
        la, lo = out[v]
        out[v] = (s, lo) if axis == 0 else (la, s)
    best: dict[tuple[int, int, bool], tuple[float, int]] = {}
    off: set[int] = set()
    for a, b in edges:
        if a not in out or b not in out:
            continue
        for axis in (0, 1):
            if not out[a][axis] == out[b][axis] == round(out[a][axis]):
                continue
            for v, w in ((a, b), (b, a)):
                side = (v, axis, out[w][1 - axis] > out[v][1 - axis])
                mine = (abs(float((lat, lon)[axis][w]) - out[w][axis]), w)
                near = best.setdefault(side, mine)
                best[side] = min(near, mine)
                if near != mine:
                    off.add(max(near, mine)[1])
    out = {v: k for v, k in out.items() if v not in off}
    dp = identity_dp(law)

    def simple(ring: _t.Sequence[int], keys: _t.Mapping[int, tuple[float, float]]) -> bool:
        return Polygon([[round(float(c), dp) for c in keys.get(v, (lat[v], lon[v]))]
                        for v in ring]).is_valid
    whole = [r for r in rings if not out.keys().isdisjoint(r) and simple(r, {})]
    while folded := next((r for r in whole if not simple(r, out)), None):
        moved = sorted(out.keys() & set(folded), key=lambda v: (-math.hypot(
            out[v][0] - lat[v], out[v][1] - lon[v]), v))
        back = next(([v] for v in moved if simple(
            folded, {w: k for w, k in out.items() if w != v})), moved)
        for v in back:
            del out[v]
    return out

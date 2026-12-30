"""A WALLED PIT'S OPEN EDGE TAKES A BANK (#1949 R3; spec
``sim-review/1949-R2.md`` §3; owner RULINGS 2026-11-16l: "retaining walls
should pretty much never be perfectly flush at the top ... plan for about a
1m of wall to rise above the high side ground").

Where a walled pit's wall stands lower than the ground behind it, the pit
states its rim on that OPEN EDGE (``airport/floor_rim.open_edge_tops``,
``ObjectFloor.rim_banks``): ``retaining_parapet_m`` under the wall's top,
eased from the DEM at the run's ends.  The ground behind must come down to
it, so each run of those rim samples mints ``graded_strip`` pieces under
``model/planar.PIT_BANK_PREFIX`` (a zone region's family, no zone class --
the form of ``planar/agp_ground``):

* ``pit_bank:<floor>:<run>#k`` -- outside the floor's void band (its outer
  ring is the bank's CREST, the rim vertices ``constraints/object_floor``
  pins), ``planar/bank_cut.bank_width`` of the run's largest rise (DEM over
  the crest) wide, its TOE pinned on the DEM (``constraints/fill_bank``).

A pack's AUTHORED GROUND takes the same bank at an edge where it has no wall
and nothing but open ground lies beyond (goal card author-heights 2026-12-21;
``object_floor_cells._open_edges``): its crest is the edge itself, with no
band, and the ground may lie under it as well as over it.  His banks that meet are
one slope, and a runway's strip, as it is graded, has none in it.

Inside a gore both arms are crest and no toe is left: the solve grades the
island between them.  Each piece welds to the zone bands, yields to the
airside cells, and stands off every other cell, road ribbon and keep-out --
the pit's own cells and keep-out excepted (the bank meets them); a bank a
road ribbon cuts short is listed ``pit_bank_clipped`` with its grade.  No
airport is named (RULINGS 2026-10-05e)."""
from __future__ import annotations

import typing as _t

import numpy as np
import shapely
import shapely.prepared
from shapely.geometry import LineString, Point

from ..airport.runway_strip import strip_band
from ..geom.fixed_overlay import (
    canonical_union,
    fixed_difference,
    fixed_intersection,
    is_hairline,
)
from ..law.tables import storey_m
from ..model.end_area import end_area_lengths
from ..model.floor_ground import banked_floors, crest_band_m
from ..model.planar import PIT_BANK_PREFIX
from ..model.structures import AUTHORED, UNDER_ROAD
from .bank_cut import bank_width, knives, pieces
from .stack_ground import _areal

SQUARE_M = 200.0        #: the airport's knife is cut out in squares of it

__all__ = ["pit_bank_pieces", "banked_floors"]


def _runs(T: np.ndarray, step: float) -> list[np.ndarray]:
    """``T``'s rows (rim samples in ring order) split where two neighbours
    stand more than one and a half samples apart; the last run joins the
    first across the ring's start."""
    if not len(T):
        return []
    gap = np.hypot(*np.diff(T[:, :2], axis=0).T) > 1.5 * step
    runs = np.split(np.arange(len(T)), np.flatnonzero(gap) + 1)
    if len(runs) > 1 and np.hypot(*(T[0, :2] - T[-1, :2])) <= 1.5 * step:
        runs = [np.concatenate([runs[-1], runs[0]]), *runs[1:-1]]
    return runs


def pit_bank_pieces(floors: _t.Sequence, airport, taken: _t.Sequence, apart: _t.Sequence,
                    cut_m: float, hairline_m: float, vertex_m: float, law, airside=(),
                    ribbons: _t.Sequence = (), notes: "list | None" = None,
                    streets: _t.Sequence = (), claims: _t.Sequence = ()
                    ) -> list[tuple[str, _t.Any]]:
    """``(ref, polygon)`` per pit-bank piece (module doc): ``taken`` the
    zone bands (welded), ``apart`` every other cell / ribbon
    (stood off by ``cut_m``), ``claims`` the keep-outs, likewise, ``airside``
    the airside cells, ``ribbons`` the road ribbons (a bank they cut is
    listed); any of them inside a banked floor's void band is the pit's own
    and is met, not stood off.
    ``streets``: the mapped roads on the ground, drawn or not: one beside a bank
    of a storey stays at its foot, the bank as far off it as off a drawn one, and
    where none is left the edge is a wall (MEASURED KPHX 33.434351,-112.036367: a
    road 9.5 m off a track 8.7 m up ran 4 m up its bank)."""
    from ..airport.dem import dem_z_many
    banked = banked_floors(floors)
    if not banked:
        return []
    step = float(law.tables.structures.tunnel.object.wall_sample_m)
    own = shapely.union_all([f.footprint.buffer(crest_band_m(f, law), join_style="mitre")
                             for f in banked])
    # (a keep-out mostly in it is the one round his ground, all of it his: the
    # strips of his walls, the slots between his pads)
    his_own = [g for g in claims if 2.0 * g.intersection(own).area > g.area]
    apart = [*apart, *(g for g in claims if not any(g is q for q in his_own))]
    own = shapely.union_all([own, *his_own])
    mine = shapely.prepared.prep(own)

    def _not_own(gs) -> list:
        # inside a banked pit's void band everything is the pit's own (its
        # trench faces are airside; its keep-out, a frame's claim) and the
        # bank meets it; only what stands outside the band is stood off, and
        # the rounding of a cell of the pit's own along its edge is not (MEASURED
        # KPHX 33.4335,-112.0360: a line of no width kept the bank of a track
        # 8 m up 14 m off it, ground dropped straight between them)
        out = []
        for g in gs:
            if g is None or g.is_empty or not mine.intersects(g):
                out.append(g)
            elif rest := [q for q in shapely.get_parts(_areal(g.difference(own)))
                          if not is_hairline(q, hairline_m)]:
                out.append(shapely.union_all(rest))
        return out
    plan, kinds, rims = [], [], []
    for n, f in enumerate(banked):
        T = np.asarray(f.rim_tops, float)
        dem = getattr(airport, "dem", None)
        g = dem_z_many(dem, T[:, 0], T[:, 1]) if dem is not None else np.full(len(T), np.nan)
        crest = f.zero_z + T[:, 2]
        rims.append(np.c_[T[:, :2], crest, np.full(len(T), n)])
        for k, r in enumerate(_runs(T, step)):
            # (the ground may lie under the author's edge as well as over it)
            rise = np.nanmax(abs(g[r] - crest[r]) if f.kind == AUTHORED else g[r] - crest[r]) \
                if np.isfinite(g[r]).any() else 0.0
            # (as wide as its author says (owner RULINGS 2026-12-25a), a bank's
            # least width at least and no wider than a toe is sought)
            asks = w = bank_width(max(0.0, float(rise)), law)
            if f.bank_m:
                w = min(max(f.bank_m, bank_width(0.0, law)),
                        float(law.tables.zones.adjacent_ground.fall_skirt_max_run_m))
            # ... and an aircraft strip or a road beside it, on its own
            # height, stands half the bank's width off it at least: the width its
            # rise asks, where he blends it wider (MEASURED KMRY 36.5863,-121.8478: 17 m
            # from his car park's edge to an apron, 20 m of blend, and no bank)
            least = 0.5 * min(w, asks) if f.kind in (AUTHORED, UNDER_ROAD) else 0.0
            axis = LineString(T[r, :2]) if len(r) > 1 else Point(T[r[0], :2])
            kinds.append(f.kind)
            plan.append((f"{PIT_BANK_PREFIX}{f.id}:{k}", axis, w, float(rise), least))
    reach = shapely.union_all([a.buffer(w + least) for _r, a, w, _z, least in plan])
    knife, rib = knives(reach, _not_own(taken), _not_own(apart), _not_own(airside),
                        _not_own(ribbons), cut_m, law)
    foot = shapely.STRtree(list(streets))
    ways = {base for (base, *_p), kind in zip(plan, kinds, strict=True) if kind == UNDER_ROAD}
    # a runway's strip keeps the runway's own law, zoned there or not: his
    # edge inside one takes no bank.  The strip as it is graded: past the top
    # of a drop beyond an end the ground is no strip (RULINGS 2026-10-15g (C);
    # KMRY 28L, his edges 1-17 m past it stood as walls)
    ends = end_area_lengths(airport, law) if getattr(airport, "runways", ()) else {}
    strips = shapely.union_all([b for w in getattr(airport, "runways", ())
                                if (b := strip_band(w, law, ends=ends.get(w.id))) is not None])
    rims = np.concatenate(rims)
    at = shapely.STRtree(shapely.points(rims[:, :2]))
    level = float(law.tables.structures.tunnel.object.shell_rim_ground_m)

    def _joins(q) -> bool:
        # two of his floors on one level, with the slot ``q`` between them
        r = rims[at.query(q, predicate="dwithin", distance=step)]
        return len(set(r[:, 3])) > 1 and float(np.ptp(r[:, 2])) <= level
    squares: dict[tuple[int, int], _t.Any] = {}

    def _knife_in(here):
        # (cut out of the square it lies in: out of the whole airport's per run it took
        # half an hour for SBRJ's)
        x0, y0, x1, y1 = here.bounds
        if max(x1 - x0, y1 - y0) > SQUARE_M:
            return knife.intersection(here)
        i, j = int(x0 // SQUARE_M), int(y0 // SQUARE_M)
        if (i, j) not in squares:
            squares[i, j] = knife.intersection(shapely.box(
                i * SQUARE_M, j * SQUARE_M, (i + 2) * SQUARE_M, (j + 2) * SQUARE_M))
        return squares[i, j].intersection(here)
    out: list[tuple[str, _t.Any]] = []
    his: list[tuple[str, float, _t.Any]] = []
    high: list[bool] = []
    claimed = own
    for base, axis, w, rise, least in sorted(plan, key=lambda p: p[4] > 0.0):
        # round at the run's ends: the bank wraps a convex corner (a gore's
        # nose) and meets the rim just past the run, which eases to the DEM
        bank = axis.buffer(w, cap_style="round", join_style="mitre",
                           mitre_limit=2.0).difference(claimed)
        if least:
            # (against what is near it: an offset of the whole airport's knife
            # per run took 250 s for KPHX's 299 pieces)
            reach = w + 2.0 * least + 1.0
            x0, y0, x1, y1 = axis.bounds
            here = shapely.box(x0 - reach, y0 - reach, x1 + reach, y1 + reach)
            by = [q for i in foot.query(here) for q in shapely.get_parts(
                foot.geometries[i].intersection(here))]
            # (the way on out of a road he draws is that road's own: it runs
            # out to the survey at a road's grade, never over a bank)
            near = [_areal(q.difference(own)) for q in by] if base in ways else [
                q for q in by if not mine.intersects(q)] if rise >= storey_m(law) else []
            bank = fixed_difference(fixed_difference(bank, strips), _areal(shapely.union_all(
                [_knife_in(here), *near])).buffer(
                    least, join_style="mitre", mitre_limit=2.0))
        bank = _areal(bank)
        if bank.is_empty:
            continue
        if notes is not None and not rib.is_empty and bank.intersects(rib):
            gap = float(axis.distance(rib))
            if gap < w:
                notes.append(f"pit_bank_clipped: {base} {gap:.1f} m wide against {w:.1f} m "
                             f"(rise {rise:.2f} m, grade {rise / max(gap, 0.1):.2f})")
        if least:
            his.append((base, 0.5 * w, bank))
            high.append(rise >= storey_m(law))
            continue
        claimed = claimed.union(bank)
        out.extend((f"{base}#{j}", q) for j, q in enumerate(pieces(bank, knife, hairline_m,
                                                                    vertex_m)))
    # his banks that meet are one slope, under the name of the first of them: a
    # line between two would be a step of its own to every later reader
    whole = []
    near = shapely.STRtree([b for _r, _w, b in his])
    for (_r, _w, bank), tall in zip(his, high, strict=True):
        # ... and no slot narrower than half the narrowest of them is left
        # between two of his edges on two levels; between edges on one level
        # the ground runs from the one to the other (KMRY: a trench 4 m wide
        # between two pads).  Beside the edge of a level a storey up that is no
        # slot: a road stands off it, and nearer yet the edge is a wall
        # (``planar/wall_bodies``; MEASURED KPHX 33.434050,
        # -112.035970: 73 m of a pad 7.9 m up had neither)
        meet = near.query(bank, predicate="intersects")
        half = 0.5 * min(his[j][1] for j in meet)
        wide = _areal(fixed_intersection(bank, canonical_union([his[j][2] for j in meet]).buffer(
            -half, join_style="mitre").buffer(half, join_style="mitre", mitre_limit=2.0)))
        whole += [wide, *(q for q in shapely.get_parts(_areal(fixed_difference(bank, wide)))
                          if _joins(q) or tall and sum(his[j][2].intersection(q).area
                                                       for j in meet) < 1.5 * q.area)]
    for q in pieces(canonical_union(whole), shapely.Polygon(), hairline_m, vertex_m):
        base = next(r for r, _w, b in his if b.intersection(q).area > 0.0)
        out.append((f"{base}#{sum(r.startswith(base + '#') for r, _q in out)}", q))
    return out

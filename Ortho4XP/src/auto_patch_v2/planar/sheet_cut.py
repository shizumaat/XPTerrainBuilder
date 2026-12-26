"""THE GRADED LEVELS CUT FROM THEIR ROOT PAD (owner RULINGS 2026-12-09l Q1;
spec ``docs/specs/ldsp-wall-foot-review-20261209.md`` §4.2-4.3).

The slicer (``planar/low_slices``) cuts a root pad at its group's LOWER
levels; this is its second cut, of the same root and by the same cutter
(``low_slices._Cut.root``: ``low_level.level_cut`` inside the root, its
never outside it, one-pad review 2026-12-15 row 33), at the group's GRADED LEVELS
(``airport/sheet_level.sheet_pieces``: the sloped ground sheet the group
draws as its own ground, over the root's level ``y_join``).

A graded level is minted ``<root>/p<k>#sheet`` (``model.planar.
SHEET_SUFFIX``: a bank-class face, never a flat pad -- the 1 % pad law,
its verifier and the seat's pad pins never read it), its riser strips
``<root>/p<k>#strip``, and registered in ``registries.landings`` as kind
``airport/sheet_level.SHEET_KIND`` with its height grid; the seat pins its
vertices at the sheet's heights (``constraints/sheet_pins``).

THE FRONTAGE OF A ROOT UNDER ITS DOOR.  Where a wall-enclosed apron rises
to the group's door, the root pad is the storey under it and its edge is
the facade line: the ground fell from the apron to the root in front of the
wall (MEASURED LDSP, 43.535443,16.297877: 5 m within 4 m, the wall's foot
in the air).  The root's part under the group's standing walls that faces
the airside (:meth:`Sheets._front`) is a graded level of one height, the
door's, and the step to the root lies behind the facade.

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import numpy as np

from ..geom.parts import nonempty_polygon_parts
from ..model.planar import SHEET_SUFFIX, STRIP_SUFFIX, plane_ref

__all__ = ["Sheets", "sheet_register", "sheet_counts", "walled_gids"]


def walled_gids(airport: _t.Any, law: _t.Any) -> frozenset:
    """The groups a GRADED LEVEL may be cut for: those whose wall-enclosed
    apron rises to their door (``airport/walled_apron.rising_aprons``; one
    that stays has its root at the apron: MEASURED KATL ``building27``, nine
    sheets under an apron that stays put 30 steps of up to 4.4 m in the
    terminal's own roads).  RULINGS 2026-12-09l Q1 answers the pack's shelf and
    bank at its retaining wall's foot (LDSP); a sloped skin of a group with
    no retaining wall over the airside -- HECA's terminal curb drive, the
    roads running 8-10 m under it -- is no ground of ours (lane
    lgradedwall)."""
    from ..airport.walled_apron import rising_aprons
    return frozenset(int(wa.gid) for wa in rising_aprons(airport, law))


class Sheets:
    """The plan cells of every root's owner, over the roots and beyond
    them (``low_slices``' own reading of a root's cells, on the plan)."""

    def __init__(self, plan: _t.Mapping[int, _t.Any], full: _t.Sequence, taken: _t.Sequence,
                 owners: _t.Sequence["int | None"], kw: _t.Mapping,
                 shade: "_t.Mapping[int, _t.Any] | None" = None,
                 rising: _t.Sequence = ()) -> None:
        from .low_slices import _cells_over
        self.plan, self.kw, self.shade = plan, kw, shade or {}
        self.rising = {int(wa.gid): wa for wa in rising}
        # a graded level stays in its group's pad as a slice does (one-pad
        # review 2026-12-15 row 33): the cells over the pad alone
        self.over = _cells_over(list(full), plan) if plan else {}

    def cut(self, cut: _t.Any, i: int, key: str, regs: list, P, H, mine: list, gid: int,
            y_join: float, refused: list) -> tuple[_t.Any, list]:
        """``(H, [(piece, L, S, E, SE)])``: root ``i``'s block ``H`` (what
        its lower levels ``mine`` left) less its owner ``gid``'s graded
        levels over ``y_join``, each cut as a level."""
        from ..airport.sheet_level import sheet_pieces
        from ..model.stage_one import deriving
        from .low_slices import _cell_area
        c = self.plan.get(gid)
        # STAGE 1 NEVER SEES A GRADED LEVEL (lane lldspB): the airside problem
        # is the uncut root's, so a sheet re-nodes no stage-1 rim (measured,
        # BIKF building49/p1, 331 m2: apron moved up to 0.65 m when it did)
        if c is None or deriving():
            return H, []
        ix0 = np.zeros(0, dtype=np.int64)
        ix = np.unique(self.over.get(i, {}).get(gid, ix0))
        ix = _off_ramps(cut.airport, c, ix)
        pieces = sheet_pieces(c, ix, y_join, self.kw, self.shade.get(gid)) if len(ix) else []
        air = cut._air(P.buffer(50.0))
        front, F = self._front(cut, gid, P, air, y_join, {id(r) for r in regs})
        if not pieces and front is None:
            return H, []
        # (one under its root takes the pad's rim beyond the cells with it: left
        # to the ground, that rim fell away from the sheet's edge)
        area0 = {id(p): _cell_area(c, p.cells).buffer(cut.near, join_style=2)
                 if p.y_floor is not None else
                 _to_airside(_cell_area(c, p.cells), air, cut.near + cut.w) for p in pieces}
        if front is not None:
            pieces, area0[id(front)] = [*pieces, front], F
        prior = [g for m in mine for g in m[1:]]
        return cut.root(key, regs, P, pieces, area0, refused, H0=H, prior=prior, air_off=0.0)

    def _front(self, cut: _t.Any, gid: int, P, air, y_join: float, own: set
               ) -> tuple[_t.Any, _t.Any]:
        """``(piece, its area)``: the frontage of the root ``P`` lying more
        than ``split_m`` under the door of its rising apron (module doc):
        ``pad_frontage_m`` deep behind the edges that face the airside
        (:func:`_facing`); ``(None, None)`` without one.  It is cut last
        (no read area): the group's own sheets lie first."""
        from ..airport.sheet_level import SheetGrid, SheetPiece
        from ..geom.valid_area import valid_area
        from ..law.tables import design
        wa = self.rising.get(int(gid))
        if wa is None or air.is_empty or wa.door_y - y_join <= self.kw["split_m"]:
            return None, None
        reach = float(design(cut.law).pad_fronting_reach_m)
        edges = _facing(P, air, reach, cut.near, cut._near(P.buffer(reach), own, P))
        F = valid_area(edges.buffer(cut.near, join_style=2).intersection(P)
                       .intersection(wa.walls))
        if F.area < self.kw["min_m2"]:
            return None, None
        y, (x0, y0, x1, y1) = round(float(wa.door_y), 3), F.bounds
        grid = SheetGrid(x0, y0, max(x1 - x0, y1 - y0), np.full((2, 2), y, dtype=np.float32))
        return SheetPiece(np.zeros(0, dtype=np.int64), 0.0, y, y, y,
                          round(float(y_join), 3), grid), F


def _facing(P, air, reach: float, step: float, ground: _t.Sequence):
    """The edges of ``P`` that FACE the airside: the way from an edge's
    middle to the nearest airside within ``reach`` leaves within 45 degrees
    of the edge's outward normal and crosses neither ``P`` nor another
    region of ``ground`` (a road between them has its own level).  Read on
    the outline simplified by half of ``step``, in pieces of ``step``."""
    import shapely
    from shapely.geometry.polygon import orient
    ends = []
    for q in nonempty_polygon_parts(P.simplify(0.5 * step)):
        q = orient(q)
        for r in (q.exterior, *q.interiors):
            c = shapely.get_coordinates(shapely.segmentize(r, step))
            ends.append(np.stack([c[:-1], c[1:]], axis=1))
    if not ends:
        return shapely.MultiLineString()
    e = np.concatenate(ends)
    mid, d = e.mean(axis=1), e[:, 1] - e[:, 0]
    way = shapely.shortest_line(shapely.points(mid), air)
    u = shapely.get_coordinates(way).reshape(-1, 2, 2)
    u = u[:, 1] - u[:, 0]
    far = np.hypot(*u.T)
    out = u[:, 0] * d[:, 1] - u[:, 1] * d[:, 0]
    ok = (far > 0.0) & (far <= reach) & (out >= np.sqrt(0.5) * far * np.hypot(*d.T))
    clear = shapely.union_all([P, *(g for g in ground if not g.is_empty)]).difference(
        air).buffer(-0.5 * step)
    shapely.prepare(clear)
    ok &= ~shapely.intersects(clear, way)
    return shapely.multilinestrings(shapely.linestrings(e[ok]))


def _off_ramps(airport: _t.Any, c: _t.Any, ix: np.ndarray) -> np.ndarray:
    """The cells ``ix`` off every SUNKEN RAMP's shade (``Airport.
    sunken_ramps``, ``airport/sunken_ramp``): a member's sloped road deck
    rising through the ground is read there first -- one reading per
    surface (spec §4.5), and a deck standing over the ground is no ground
    sheet."""
    sr = getattr(airport, "sunken_ramps", None)
    if sr is None or sr.is_empty or not len(ix):
        return ix
    import shapely
    return ix[~shapely.contains_xy(sr, c.e[ix], c.n[ix])]


def _to_airside(L0, air, reach: float):
    """A graded level MEETS THE AIRSIDE IT BORDERS (spec §6): its read
    ``L0`` grown up to the airside within ``reach`` (the frontage and a
    riser: under the group's own walls and walkways the author's ground is
    the sheet's, its step to the apron at the apron's edge), never onto it.
    The root's frontage band would stand at the root's level, a storey
    under the apron, between the two."""
    from shapely.ops import unary_union

    from ..geom.valid_area import valid_area
    if air.is_empty:
        return L0
    band = valid_area(L0.buffer(reach, join_style=2).intersection(
        air.buffer(reach, join_style=2))).difference(air)
    return valid_area(unary_union([L0, valid_area(band)]))


def _bands(G, grid: _t.Any, y_join: float, bar: float) -> list:
    """THE SHEET IS DRAWN BY ITS CONTOURS: the region ``G`` cut at every
    ``bar`` of the sheet's height over ``y_join`` (``[cockpit] visual_m``):
    a patch face is drawn as a plane through its ring, so each band's ring
    carries the contours either side of it and the face between them
    departs from the sheet by under the bar.

    The bands TILE ``G``: band ``b`` is the region under contour ``b + 1``
    (every grid cell of a band ``<= b``, simplified by a cell) less the
    region under contour ``b``, the last band what ``G`` has left -- each
    contour is one line both its bands share, and no ground of ``G`` is
    left out where the grid's cells stop short of it (MEASURED KMSO
    ``building16/p2#sheet``: bands simplified one by one overlapped and
    left gaps, 0.5 m2 slivers and their hairline and crossing rows).  A
    part of a band under one cell is the simplification's, not a contour:
    it joins the band it shares the longest edge with."""
    import shapely

    from ..geom.valid_area import valid_area
    if G.is_empty:
        return []
    h = np.maximum(np.asarray(grid.h, float), y_join)
    k = np.floor((h - y_join) / bar).astype(np.int64)
    s = float(grid.step)
    ks = np.unique(k)
    out: list = []
    prev = None
    for n, b in enumerate(ks):
        if n == len(ks) - 1:
            R = G
        else:
            ii, jj = np.nonzero(k <= b)
            x0, y0 = grid.e0 + jj * s, grid.n0 + ii * s
            cells = shapely.coverage_union_all(shapely.box(x0, y0, x0 + s, y0 + s))
            R = valid_area(valid_area(cells.simplify(s, preserve_topology=True)).intersection(G))
            if prev is not None:
                R = valid_area(shapely.union(R, prev))
        band = R if prev is None else valid_area(R.difference(prev))
        out.append([p for p in nonempty_polygon_parts(band) if p.area > 1e-6])
        prev = R
    return _merge_crumbs(out, s * s)


def _merge_crumbs(bands: list, least: float) -> list:
    """Each band's parts (:func:`_bands`) with every part under ``least``
    joined to the part of another band it shares the longest edge with
    (kept where it touches none)."""
    from shapely.ops import unary_union

    from ..geom.valid_area import valid_area
    flat = [(b, p) for b, ps in enumerate(bands) for p in ps]
    big = [[b, p] for b, p in flat if p.area >= least]
    for b, p in flat:
        if p.area >= least:
            continue
        edge = p.buffer(1e-3, join_style=2)
        best = max(((edge.intersection(q[1]).area, i) for i, q in enumerate(big)
                    ), default=(0.0, -1))
        if best[0] <= 0.0:
            big.append([b, p])
            continue
        q = big[best[1]]
        q[1] = valid_area(unary_union([q[1], p]))
    return [q for _b, p in big for q in nonempty_polygon_parts(p) if q.area > 1e-6]


def sheet_register(lands: dict, graded: _t.Sequence, key: str, tmpl: _t.Any, k0: int,
                   gid: int, y_root: float, bar: float) -> list:
    """The regions of the graded levels ``graded`` of root ``key`` (from
    plane ``k0``), each cut in its contour bands (``bar``) and registered in
    ``lands`` (module doc)."""
    from ..airport.sheet_level import SHEET_KIND, SOURCE
    regs: list = []
    for n, (p, L, S, E, SE) in enumerate(graded):
        ref = plane_ref(key, k0 + n)
        base = p.y_join if p.y_floor is None else p.y_floor
        regs += [_dc.replace(tmpl, ref=ref + SHEET_SUFFIX, polygon=q) for g in (L, E)
                 for q in _bands(g, p.grid, base, bar)]
        regs += [_dc.replace(tmpl, ref=ref + STRIP_SUFFIX, polygon=q) for g in (S, SE)
                 for q in nonempty_polygon_parts(g)]
        lands[ref] = {"block": key, "y": round(p.y_hi - y_root, 3), "deck": None,
                      "kind": SHEET_KIND, "source": SOURCE, "gid": int(gid),
                      "y_join": p.y_join, "y_lo": p.y_lo, "y_hi": p.y_hi, "y_root": y_root,
                      "y_floor": p.y_floor,
                      "area_m2": round(float(L.area + E.area), 1),
                      "beyond_m2": round(float(E.area), 1), "read_m2": p.area_m2,
                      "grid": p.grid}
    return regs


def sheet_counts(lands: _t.Mapping[str, dict]) -> dict:
    """The arrangement's counts of the graded levels (``sheet_levels``,
    ``sheet_levels_list``)."""
    from ..airport.sheet_level import SHEET_KIND
    mine = sorted((k, v) for k, v in lands.items() if v.get("kind") == SHEET_KIND)
    if not mine:
        return {}
    return {"low_level_sheets": len(mine), "low_level_sheets_list": "; ".join(
        f"{k} on {v['block']} g{v['gid']} y {v['y_lo']:+.2f}..{v['y_hi']:+.2f} over "
        f"{v['y_join']:+.2f}, {v['area_m2']:g} m2 ({v['read_m2']:g} read"
        + (f", {v['beyond_m2']:g} beyond the pad)" if v.get("beyond_m2") else ")")
        for k, v in mine)}

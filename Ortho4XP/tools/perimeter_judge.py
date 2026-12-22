"""THE PERIMETER JUDGE (owner RULINGS 2026-11-25m (2)/(3); spec
``docs/specs/underside-height-map-20261125.md`` §3 G4, §7 step 3) -- the
library ``tools/underside_census.py --perimeter`` reads.

On one SOLVED replay (``v2_solve_replay --solved-out``: the map, ``z``,
the airport with its underside maps): every graded group's perimeter (the
build's own records, a rebake plan's ``perimeters``: they grade at the group
seats, spec beta12-seating-core R2) judged on the drawn surface --

* IN THE PATCH: each station on a map face reads the solved surface there
  (each face triangulated on its own ring, the way the mesh takes it); its
  offset from the station's interval, by the face's role; ``airside`` and
  ``building`` stations apart (airside is never pulled: 25n (2) lists them);
* OUTSIDE (FREE): the tile raster the build grades -- the airport's DEM at
  the tile posting (:data:`POSTING_DEG`), the patch's faces frozen --
  before and after ``airport/perimeter_grade.perimeter_grade``, judged by
  ``perimeter_grade.judge`` (free / boundary / far / over, the interiors
  left uncut).

Reads only; writes nothing."""
from __future__ import annotations

import typing as _t

import numpy as np

__all__ = ["POSTING_DEG", "GROUNDSIDE", "surface_at", "patch_sampler",
           "in_patch", "free_raster", "judge_solved"]

#: the tile raster's posting (degrees; Ortho4XP's 1 m-class DEM grid)
POSTING_DEG = 1.0 / 11016.0


def patch_sampler(pm, z) -> _t.Callable:
    """``f(xs, ys) -> (zs, roles)``: ``geom.triangulate.surface_at`` bound to one map."""
    from auto_patch_v2.geom.triangulate import surface_at
    return lambda xs, ys: surface_at(pm, z, xs, ys)


def in_patch(pers, sample) -> list[dict[str, _t.Any]]:
    """Per perimeter its in-patch stations' offsets by role (module doc):
    ``{role: [stations, over, p50 offset]}``, and the groundside total."""
    from auto_patch_v2.airport.unit_perimeter import GAP_M, off_interval
    out = []
    for p in pers:
        zs, role = sample(p.e, p.n)
        off = off_interval(zs, p.lo, p.hi)
        inside = np.isfinite(zs) & ~p.far
        by: dict[str, list] = {}
        for r in sorted({str(x) for x in role[inside]}):
            k = inside & (role == r)
            by[r] = [int(k.sum()), int(np.sum(k & (np.abs(off) > GAP_M))),
                     round(float(np.median(off[k])), 2)]
        ground = inside & np.isin(role.astype(str), list(GROUNDSIDE))
        out.append({"unit": p.unit, "row": p.row, "why": p.why, "z0": round(p.z0, 3),
                    "in_patch": int(inside.sum()), "by_role": by,
                    "groundside": int(ground.sum()),
                    "groundside_over": int(np.sum(ground & (np.abs(off) > GAP_M)))})
    return out


#: the groundside pavement roles the in-patch bar counts (spec §7 step 3:
#: lots and roads; ``law/precedence.toml`` side ``groundside``, no structure)
GROUNDSIDE = ("parking_lot", "service_road", "service_junction", "groundside_pavement")


def free_raster(airport, pm, pers):
    """``(raster, to_xy, to_ll)``: the tile raster round ``pers`` (the
    airport DEM at :data:`POSTING_DEG`, the patch's faces frozen) and its
    frame's projector in ``terrain_fill``'s convention."""
    import shapely
    from auto_patch_v2.airport import terrain_fill as _tf
    from auto_patch_v2.airport.underside_composite import dem_many
    from auto_patch_v2.airport.unit_perimeter import projector
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    to_xy, to_ll = projector(airport.frame)
    xs = np.concatenate([np.r_[p.e, p.plan_e] for p in pers])
    ys = np.concatenate([np.r_[p.n, p.plan_n] for p in pers])
    pad = 2.0 * 60.0
    lo, la = to_ll(np.r_[xs.min() - pad, xs.max() + pad], np.r_[ys.min() - pad, ys.max() + pad])
    c0, c1 = np.floor(lo.min() / POSTING_DEG), np.ceil(lo.max() / POSTING_DEG)
    r0, r1 = np.floor(la.min() / POSTING_DEG), np.ceil(la.max() / POSTING_DEG)
    lons = np.arange(c0, c1 + 1) * POSTING_DEG
    lats = np.arange(r1, r0 - 1, -1) * POSTING_DEG
    LO, LA = np.meshgrid(lons, lats)
    X, Y = to_xy(LO.ravel(), LA.ravel())
    alt = np.asarray(dem_many(airport.dem)(X, Y), float).reshape(LO.shape)
    faces = []
    for f in pm.faces.values():
        ring = [pm.vertices[v].xy for v in pm.ring_vertices(f.ring)]
        if len(ring) >= 3:
            g = Polygon(ring)
            faces.append(g if g.is_valid else g.buffer(0.0))
    patch = unary_union(faces)
    shapely.prepare(patch)

    def frozen(rows, cols, lons_, lats_):
        x, y = to_xy(lons_, lats_)
        return shapely.contains_xy(patch, x, y)
    return _tf.Raster(alt, float(lons[0]), float(lats[0]), POSTING_DEG, POSTING_DEG,
                      frozen), to_xy, to_ll


def judge_solved(solved: _t.Mapping[str, _t.Any], law,
                 records: "_t.Sequence[_t.Mapping[str, _t.Any]] | None" = None
                 ) -> dict[str, _t.Any]:
    """The whole judge (module doc) of one ``--solved-out`` pickle's dict;
    ``records``: the build's own perimeter records (a rebake plan's
    ``perimeters``, ``RebakePlan.perimeters``; none without them)."""
    from auto_patch_v2.airport import perimeter_grade as _pg
    from auto_patch_v2.airport import unit_perimeter as _up
    pm, z, airport = solved["pm"], solved["z"], solved["airport"]
    # spec beta12-seating-core R2: the perimeters grade at the group seats,
    # which only the build's own records carry -- none are read again here
    to_xy = _up.projector(airport.frame)[0]
    pers = [_up.from_dict(r, to_xy) for r in records or ()]
    if not pers:
        return {"perimeters": [], "in_patch": [], "free_before": [], "free_after": []}
    patch = in_patch(pers, patch_sampler(pm, z))
    raster, to_xy, to_ll = free_raster(airport, pm, pers)
    before = _pg.judge(raster, to_xy, to_ll, pers)
    grade = _pg.perimeter_grade(raster, to_xy, to_ll, pers)
    after = _pg.judge(raster, to_xy, to_ll, pers)
    part = getattr(airport, "partition", None)
    res = {str(m.id): str(m.resource).rsplit("/", 1)[-1]
           for u in (getattr(part, "units", ()) or ()) for m in u.members}
    return {"perimeters": [{"unit": p.unit, "row": p.row, "res": res.get(p.row, ""),
                            "why": p.why, "z0": round(p.z0, 3),
                            "stations": int(len(p.e)), "far": int(p.far.sum())}
                           for p in pers],
            "in_patch": patch, "free_before": before, "free_after": after, "grade": grade}

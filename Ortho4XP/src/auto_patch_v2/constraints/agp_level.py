"""THE AGP GROUP'S DATUM, READ ONCE BETWEEN THE STAGES (#2090; spec
``2090-agp-group-groundside-spec.md`` A4 / A5).

The pack stage predicts a group's datum on the DEM (``model/agp_group.
AgpGroup.zero_pred``: the DEM at the governor's ground point plus the chain
step).  That prediction fixes GEOMETRY only — where a plate stands, which
floor a deck joins.  The exact datum is the design surface's: between the
two stages (bound last in ``road_ramp.reach_seed_rewrite``, the one stage-2
rewrite every caller binds) :func:`datum_rewrite` reads ``z_gov``, stage 1's
triangle under the governor's ground point (``face_index.FaceIndex.
terms_at``, as ``group_level.witness_terms``), and ``delta = z_gov - DEM``.
Every row a group's geometry minted — ``Source.inputs`` holding the group
id ``agp:<row>``, or the id of a deck stack whose ``datum_group`` is the
group — has its bounds moved by ``delta``.  Where the triangle is not all
stage 1's, ``delta = 0`` (noted ``agp_datum_unread``).  No second solve.

:func:`restand` does the same for the buildings of a pack that ships no ground:
nobody states their height, so each goes to the airside as solved, and after the
stage it comes down to the ground that had to yield round it (:func:`hung`).

AFTER THE SOLVE :func:`final_zero` is the only reader of a group's datum or
a joined stack's zero (the graded surface's ``agp_groups``, the bridge
rows, the rebake plan's kept decks).
"""
from __future__ import annotations

import dataclasses as _dc
import math
import typing as _t

import numpy as np

from ..law import Law
from ..model.agp_group import AgpGroup, group_of_input
from ..model.planar import PlanarMap
from ..model.structures import (
    AUTHORED_LEVEL,
    MODELS_CONTACT,
    structure_said,
    with_structures_moved,
)

__all__ = ["REPORT_KEY", "datum_rewrite", "final_zero", "hung", "pad_deltas", "published_groups",
           "restand", "sloped_to_pavement", "stack_zero"]

#: a building this near the airside as solved is on it (m)
_ON_IT_M = 0.05

#: a building's edge is read every so far along, this far out: past the band of the
#: wall that takes a step at it (m); the share of it that hangs at most
_EDGE_M, _PAST_M, _HANGS_PCT = 1.0, 1.5, 97.0

#: the stage-2 report's key (``DesignReport.reach_seed[REPORT_KEY]``)
REPORT_KEY = "agp_level"


def _read(fi, levels: _t.Mapping[int, float], xy) -> float | None:
    """The design surface's z at ``xy`` on stage 1's ``levels``: its
    triangle's barycentric row, every corner stage 1's; ``None`` else."""
    terms = fi.terms_at((float(xy[0]), float(xy[1])))
    if not terms or any(int(v) not in levels for v, _w in terms):
        return None
    tot = sum(float(w) for _v, w in terms)
    if tot <= 0.0:
        return None
    return sum(float(w) * float(levels[int(v)]) for v, w in terms) / tot


def _tagged(row, gid_of_stack: _t.Mapping[str, str]) -> str | None:
    """The group a row names (its inputs: the group id, or a joined
    stack's id), or ``None``."""
    for t in getattr(row.source, "inputs", ()) or ():
        g = group_of_input(t) or gid_of_stack.get(str(t))
        if g is not None:
            return g
    return None


def datum_rewrite(planar: PlanarMap, law: Law, cs: _t.Any,
                  levels: _t.Mapping[int, float]) -> "tuple[_t.Any, dict]":
    """``(cs with every group-tagged Band / Pin moved by its delta,
    report)`` (module doc).  The report is ``{"groups": {gid: {"z_gov",
    "delta", "unread", "stage1": [member rows on stage 1's faces],
    "moved": n}}}``."""
    groups = [g for g in getattr(planar, "agp_groups", ()) or () if g.governor]
    rep: dict[str, dict] = {}
    delta: dict[str, float] = pad_deltas(planar, law, levels, rep)
    if not groups:
        linears, bands = _ramp_rewrite(planar, law, cs.linears, cs.bands, delta, rep)
        if not any(v.get("ramp_moved") for v in rep.values()):
            return cs, {"groups": rep}
        return _dc.replace(cs, bands=bands, linears=linears), {"groups": rep}
    from .face_index import FaceIndex
    fi = FaceIndex(planar, law)
    for g in groups:
        gm = g.member(g.governor)
        z = _read(fi, levels, gm.ground_xy)
        unread = z is None or g.dem_gov is None
        d = 0.0 if unread else float(z) - float(g.dem_gov)
        delta[g.id] = d
        rep[g.id] = {"z_gov": None if unread else round(float(z), 4),
                     "dem_gov": None if g.dem_gov is None else round(float(g.dem_gov), 4),
                     "delta": round(d, 4), "unread": bool(unread),
                     "why": "agp_datum_unread: the governor's triangle is not all stage 1's"
                     if unread else "",
                     "stage1": sorted(m.row for m in g.members if m.row != g.governor
                                      and _read(fi, levels, m.ground_xy) is not None),
                     "moved": 0}
    stacks = {str(st.id): str(st.datum_group)
              for st in getattr(planar, "bridge_stacks", None) or ()
              if getattr(st, "datum_group", None)}

    def _move(rows, shift):
        out = []
        for r in rows:
            g = _tagged(r, stacks)
            if g is None or g not in delta or delta[g] == 0.0:
                out.append(r)
                continue
            rep[g]["moved"] += 1
            out.append(shift(r, delta[g]))
        return tuple(out)
    bands = _move(cs.bands, lambda r, d: _dc.replace(
        r, lo=None if r.lo is None else r.lo + d, hi=None if r.hi is None else r.hi + d))
    pins = _move(cs.pins, lambda r, d: _dc.replace(r, z=r.z + d))
    linears, bands = _ramp_rewrite(planar, law, cs.linears, bands, delta, rep)
    if not any(v.get("moved") or v.get("ramp_moved") for v in rep.values()):
        return cs, {"groups": rep}
    return _dc.replace(cs, bands=bands, pins=pins, linears=linears), {"groups": rep}


def _to_lead(pm: PlanarMap, g, cs: _t.Any, levels: _t.Mapping[int, float]
             ) -> dict[int, list[float]]:
    """``{structure: [metres to the level of the pad it follows]}``, by the corners of
    that pad's triangle ``levels`` holds (it is flat)."""
    from ..geom.triangulate import carried_by
    led = [(p["lead"], p["n"][0]) for p in getattr(g, "pads", ()) if "lead" in p]
    if not led:
        return {}
    of = {s.n: s.structure for s in g.ground()}
    at = {structure_said(r): float(r.z) for r in cs.pins}
    on, tri, _w, _role = carried_by(pm, *np.array([q for q, _n in led], float).T)
    out: dict[int, list[float]] = {}
    for i, t in zip(on.tolist(), tri.tolist(), strict=True):
        k, z = of.get(led[i][1]), [float(levels[v]) for v in t if v in levels]
        if k in at and z:
            out[k] = [float(np.median(z)) - at[k]]
    return out


def _airside_at(stage1, xy, law: Law) -> np.ndarray:
    """The aircraft pavement as solved on its own map (``stage1``) at points, nan off it."""
    from ..geom.triangulate import stage_surface
    from ..law.tables import airside_stage_roles
    from ..model.deck_withheld import FILL_MARK
    paved = airside_stage_roles(law)
    return stage_surface(stage1, xy, lambda f: f.role in paved and FILL_MARK not in f.ref,
                         float(law.tables.emit.identity.weld_spacing_m))


def _to_airside(pm: PlanarMap, stage1, law: Law) -> dict[int, tuple[float, float]]:
    """``{structure: (metres, their spread)}`` from where it stands to the aircraft
    pavement as solved, at a pack whose file outlines no model: nothing of his is on the
    map that was solved on, so the pavement is at no height of his
    (``geom/authored_ground.airside_fit``)."""
    from ..geom.authored_ground import airside_fit
    from ..law.tables import ground_fit_figures
    fit = airside_fit(pm.authored_ground, lambda xy: _airside_at(stage1, xy, law),
                      **ground_fit_figures(law))
    return {k: (m - pm.authored_shift.get(k, 0.0), wide) for k, (m, wide) in fit.items()}


def restand(pm: PlanarMap, cs: _t.Any, levels: _t.Mapping[int, float], law: "Law | None" = None,
            stage1: _t.Any = None, wide: "dict[int, float] | None" = None
            ) -> "tuple[_t.Any, dict[int, float]]":
    """A BUILDING MEETS THE AIRSIDE AS SOLVED (between the stages): each structure of a
    pack that ships no ground moved by what the locked airside (``levels``) keeps off
    its contacts, the median over them, with every level it states; each of one whose file
    outlines no model by what the map solved first (``stage1``) keeps off his ground's edge
    or his models there (:func:`_to_airside`; ``wide`` takes the structures that spread
    over ``pad_terrace_floor_m``: one change of height each, so the rest of it is off);
    and of any pack each pad that follows another (``airport/underside_grid.with_lead``)
    to that one's level."""
    if (g := getattr(pm, "authored_ground", None)) is None:
        return cs, {}
    off = _to_lead(pm, g, cs, levels)
    for r in cs.bands if not g.stated else ():
        if r.source.ruling == MODELS_CONTACT and r.v in levels:
            z = float(levels[r.v])
            off.setdefault(structure_said(r), []).append(z - min(max(
                z, -math.inf if r.lo is None else r.lo), math.inf if r.hi is None else r.hi))
    if stage1 is not None and g.all_ride:
        for k, (m, spread) in _to_airside(pm, stage1, law).items():
            off[k] = [m]
            if wide is not None and spread > float(law.tables.emit.terrace.pad_terrace_floor_m):
                wide[k] = round(spread, 3)
    by = {k: round(m, 3) for k, v in off.items() if abs(m := float(np.median(v))) > _ON_IT_M}
    return _dc.replace(cs, pins=with_structures_moved(cs.pins, by),
                       bands=with_structures_moved(cs.bands, by)) if by else cs, by


def sloped_to_pavement(pm: PlanarMap, cs: _t.Any, levels: _t.Mapping[int, float], law: Law,
                       stage1: _t.Any = None) -> tuple[_t.Any, frozenset[int]]:
    """HIS GROUND COMES DOWN, OR UP, TO OUR PAVEMENT ON A BANK (after :func:`restand`):
    ``(cs, vertices that gave way)`` with each level the file states, at a pack whose
    file outlines no model, no farther off the locked airside's edge (``levels``; ``stage1``
    where his ground cut a side of it anew) than ``[design] bank_slope`` reaches from it.
    Such a structure has one change of height and the pavement none of his, so what is left
    between the two has to slope (MEASURED EFHK 60.313817,24.974022: 2.3 m up within 2 m of
    the apron, 370 m of such edges).  Never his cut, ramp or road (:meth:`Ground.on_road`:
    walls hold those), nor ground a storey off, another floor."""
    if (g := getattr(pm, "authored_ground", None)) is None or not g.all_ride:
        return cs, frozenset()
    import shapely

    from ..law.tables import airside_paved_roles, storey_m
    from .object_floor import _shape_n
    level = {s.n for s in g.ground() if s.cls == "sloped lot" or not g.on_road(s)}
    paved, sides, rim = airside_paved_roles(law), set(), set()
    for f in pm.faces.values():
        if f.role in paved:
            for ring in (f.ring, *f.holes):
                vs = pm.ring_vertices(ring)
                for e in zip(vs, (*vs[1:], vs[0]), strict=True):
                    side = frozenset(e)
                    (rim.remove if side in sides else rim.add)(side)
                    sides.add(side)
    ends = {v for e in rim for v in e}
    if stage1 is not None and (new := sorted(ends - levels.keys())):
        on = _airside_at(stage1, [pm.vertices[v].xy for v in new], law).tolist()
        levels = {**levels, **{v: z for v, z in zip(new, on, strict=True) if z == z}}
    rim = [tuple(e) for e in rim if len(e) == 2 and e <= levels.keys()]
    his = [k for k, r in enumerate(cs.pins) if r.source.ruling == AUTHORED_LEVEL
           and len(r.source.inputs) > 1 and r.v not in levels
           and _shape_n(r.source.inputs[0]) in level]
    if not rim or not his:
        return cs, frozenset()
    lines = shapely.linestrings([[pm.vertices[v].xy for v in e] for e in rim])
    at = shapely.points([pm.vertices[cs.pins[k].v].xy for k in his])
    i, k = shapely.STRtree(lines).query_nearest(at, all_matches=False)
    a, b = np.array([[levels[v] for v in e] for e in rim])[k].T
    edge = a + (b - a) * shapely.line_locate_point(lines[k], at[i], normalized=True)
    far = shapely.distance(lines[k], at[i]) * float(law.tables.emit.design.bank_slope)
    pins, gave = list(cs.pins), set()
    for j, z, room in zip(np.array(his)[i].tolist(), edge.tolist(), far.tolist(), strict=True):
        r = pins[j]
        if room < abs(r.z - z) < storey_m(law):
            pins[j] = _dc.replace(r, z=z + math.copysign(room, r.z - z))
            gave.add(r.v)
    return _dc.replace(cs, pins=tuple(pins)), frozenset(gave)


def hung(pm: PlanarMap, cs: _t.Any, z: _t.Sequence[float], by: _t.Mapping[int, float],
         law: Law, dem) -> dict[int, float]:
    """A BUILDING COMES DOWN TO THE GROUND THAT YIELDED (after stage 2, ``by`` what
    :func:`restand` moved): each one-floor structure of a pack that ships no ground,
    minus what its edge hangs over the ground as solved (``z``; ``dem`` past the map)
    beyond ``[building_pad] native_hang_m``, half its edge never deeper than that in the
    ground (a door on the apron stays one).  A pad's own edge is at its level and a
    wall band takes the step, so no contact says it; where the ground runs to the
    building's own edge it goes down with it, and nothing hangs.  One of several floors keeps its
    height, the ground shaped to it (owner RULINGS 2026-12-24a).  MEASURED KRDM
    44.259545,-121.146648: 1.4 m of a taxiway's strip under a side wall."""
    if (g := getattr(pm, "authored_ground", None)) is None or g.stated:
        return {}
    import shapely

    from ..geom.triangulate import carried_by
    from ..model.platform import stage_air_vertices
    air = stage_air_vertices(pm, law)
    edge: dict[int, set[int]] = {}
    for r in cs.pins:
        if (k := structure_said(r)) is not None and r.v not in air:
            edge.setdefault(k, set()).add(int(r.v))
    d, most = law.tables.emit.design, float(law.tables.structures.building_pad.native_hang_m)
    floors: dict[int, list] = {}
    for s in g.ground():
        if s.n in g.added and s.z:
            floors.setdefault(s.structure, []).append(s)
    out = {}
    for k, own in sorted(floors.items()):
        zs = [q for s in own for q in s.z]
        if max(zs) - min(zs) > float(d.level_give_m[d.level_tiers.index("pad")]):
            continue
        plan = shapely.union_all([s.polygon for s in own]).buffer(_PAST_M, join_style="mitre")
        at = np.concatenate([shapely.get_coordinates(shapely.line_interpolate_point(
            r, np.arange(0.0, r.length, _EDGE_M))) for r in shapely.get_exterior_ring(
                shapely.get_parts(plan))])
        foot = np.full(len(at), np.inf)
        for s in own:
            near = shapely.dwithin(s.polygon, shapely.points(at), 2.0 * _PAST_M)
            foot[near] = np.minimum(foot[near], s.at(shapely.get_coordinates(
                shapely.shortest_line(s.polygon, shapely.points(at[near])))[::2],
                second=bool(s.z2)))
        ground = np.asarray(dem.z_many(*at.T), float)
        on, tri, w, _role = carried_by(pm, *at.T)
        if len(on):
            ground[on] = (w * np.asarray(z, float)[tri]).sum(1)
        gap = foot + pm.authored_shift.get(k, 0.0) + by.get(k, 0.0) - ground
        meets = np.zeros(len(at), bool)
        meets[on] = np.isin(tri, list(edge.get(k, ()))).any(1)
        hangs = np.where(meets, np.minimum(gap, 0.0), gap)
        if (gap := gap[np.isfinite(gap)]).size and (over := min(
                float(np.nanpercentile(hangs, _HANGS_PCT)) - most,
                float(np.median(gap)) + most)) > _ON_IT_M:
            out[k] = -round(over, 3)
    return out


def pad_deltas(planar, law, levels: _t.Mapping[int, float], rep: dict) -> dict[str, float]:
    """RULINGS 2026-12-11c (1): ``{pad seed id: delta}`` of every pad of
    record's block (``model/level_pads``) -- its stage-1 level at its datum
    column less its ``datum_pred`` (the level its exits' ramps were seeded
    from).  A block whose column stage 1 does not solve reads 0."""
    from ..model.level_pads import level_pads, pad_seed_id
    from ..model.platform import datum_vertices
    blocks = {p.block for p in level_pads(planar)}
    if not blocks:
        return {}
    dv = datum_vertices(planar, law)
    held = planar.registries.held
    out: dict[str, float] = {}
    for b in sorted(blocks):
        v = dv.get(b)
        d = (float(levels[v]) - float(held[b]["datum_pred"])
             if v is not None and v in levels else 0.0)
        out[pad_seed_id(b)] = d
        rep[pad_seed_id(b)] = {"delta": round(d, 4), "unread": v is None or v not in levels}
    return out


def _ramp_rewrite(planar, law, linears, bands, delta: _t.Mapping[str, float], rep: dict):
    """#2090 B8 (census row 13): ``(linears, bands)`` with the §37 (6)
    target of every vertex of ``PlanarMap.road_ramp_group`` moved to
    ``max(floor, t + delta)`` and its hard ceiling to that plus ``[cockpit]
    visual_m``.  For ``delta > 0`` the ramp's foot is short by at most
    ``delta`` (listed ``agp_ramp_foot_m``)."""
    from .road_ramp import GEN, RULING, RULING_CEILING
    grp = getattr(planar, "road_ramp_group", None) or {}
    if not grp:
        return linears, bands
    vis = float(law.tables.emit.cockpit.visual_m)

    def _vertex(r, ruling: str) -> "int | None":
        if r.source.generator != GEN or r.source.ruling != ruling or not r.source.inputs:
            return None
        tag = str(r.source.inputs[0])
        return int(tag[7:]) if tag.startswith("vertex:") and int(tag[7:]) in grp else None
    new_t: dict[int, float] = {}
    out_l = []
    for r in linears:
        v = _vertex(r, RULING)
        g = grp[v][0] if v is not None else None
        if g is None or not delta.get(g) or r.lo is None:
            out_l.append(r)
            continue
        t = max(float(grp[v][1]), float(r.lo) + float(delta[g]))
        new_t[v] = t
        out_l.append(_dc.replace(r, lo=t, hi=t))
        rep[g]["ramp_moved"] = rep[g].get("ramp_moved", 0) + 1
        if delta[g] > 0.0:
            rep[g]["agp_ramp_foot_m"] = round(float(delta[g]), 4)
    out_b = [(_dc.replace(r, hi=new_t[v] + vis) if (v := _vertex(r, RULING_CEILING)) in new_t
              else r) for r in bands]
    return tuple(out_l), tuple(out_b)


def final_zero(group: AgpGroup, report: "_t.Mapping | None") -> dict[str, _t.Any]:
    """AFTER THE SOLVE, the one reader of a group's datum (A5): ``{"z_gov",
    "delta", "unread", "datum": {row: z}}`` — each member's datum is its
    predicted zero plus the group's delta.  An unpredicted group (no
    governor) reads ``None`` throughout."""
    r = ((report or {}).get("groups") or {}).get(group.id) or {}
    d = float(r.get("delta") or 0.0)
    datum = {}
    for m in group.members:
        z = group.zero_pred(m.row)
        datum[m.row] = None if z is None else round(z + d, 4)
    z_gov = r.get("z_gov")
    if z_gov is None and group.governor is not None:
        z_gov = datum.get(group.governor)
    return {"z_gov": z_gov, "delta": round(d, 4), "unread": bool(r.get("unread", True)),
            "datum": datum, "stage1": list(r.get("stage1") or ())}


def stack_zero(st: _t.Any, groups: _t.Sequence[AgpGroup], report: "_t.Mapping | None"
               ) -> float:
    """A joined deck stack's final zero (its predicted zero plus its
    group's delta, A5); any other stack's own zero."""
    gid = getattr(st, "datum_group", None)
    g = next((g for g in groups if g.id == gid), None) if gid else None
    if g is None:
        return float(st.zero_z)
    return float(st.zero_z) + float(final_zero(g, report)["delta"])


def published_groups(groups: _t.Sequence[AgpGroup], report: "_t.Mapping | None"
                     ) -> list[dict[str, _t.Any]]:
    """The graded surface's ``agp_groups`` (A5): per group its id, governor,
    ``z_gov``, ``delta``, per member its row, index, resource, ground point,
    datum and whether it reads as airside or stands on stage 1's faces
    (A7: never moved), the joins with their votes, the deck joins and the
    plates."""
    out = []
    for g in groups:
        fz = final_zero(g, report)
        out.append({
            "id": g.id, "governor": g.governor, "why": g.why,
            "z_gov": fz["z_gov"], "delta": fz["delta"], "unread": fz["unread"],
            "members": [{"row": m.row, "index": m.index, "resource": m.resource,
                         "ground": [m.ground_ll[0], m.ground_ll[1]],
                         "step": m.step, "datum": fz["datum"].get(m.row),
                         "airside": m.row in g.airside,
                         "stage1": m.row in fz["stage1"],
                         "airside_m": None if not math.isfinite(m.airside_m)
                         else m.airside_m} for m in g.members],
            "joins": [{"a": j.a, "b": j.b, "step": j.step, "votes": j.votes,
                       "rival": j.rival, "contact": list(j.contact_ll)} for j in g.joins],
            "deck_joins": [dict(d) if isinstance(d, _t.Mapping) else _record(d, fz)
                           for d in g.deck_joins],
            "plates": [dict(p) if isinstance(p, _t.Mapping) else _record(p, fz)
                       for p in g.plates]})
    return out


def _record(x: _t.Any, fz: _t.Mapping) -> dict:
    """A deck join's / plate's published record (its own ``published``)."""
    pub = getattr(x, "published", None)
    return pub(float(fz["delta"])) if callable(pub) else {}

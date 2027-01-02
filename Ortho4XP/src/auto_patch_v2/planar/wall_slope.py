"""THE WALL SLOPE: THE HILL OVER A RETAINING WALL GRADES TO ITS TOP (issue
#1661; owner RULINGS 2026-10-29a Q299 (a): "the top of a retaining wall,
which the hill grades down to, is the wall object's top edge as it sits.
The grass embankment above it is graded ground, and the back of the wall
is buried").

A retaining wall's upper band (``airport/wall_sides``: ``smear`` wide beside
its upper face) is where the lidar DEM smears the step, so ground left to
the mesh there falls away from the wall's top (KATL ``muro_27R.obj``,
capture on f82de7dfe: 0.2-8.1 m under its top along 479 m).  The band a
runway or taxiway grades stops short of it (spec §3 (2),
``wall_sides.band_setbacks``), and most of it lies past any band at all
(71 % at ``muro_27R``).  So that band is graded ground of its own: one
``graded_strip`` piece per part of it no other region holds, its ref under
``model/wall_reach.WALL_SLOPE_REF_PREFIX`` (a zone region's family, no zone
class — the zone law binds no foot to it).  Its outer ring meets the band or the mesh at their
level; its ring on the upper face is held at the wall's top
(``constraints/wall_zone.face_top``, ``constraints/road_ramp.wall_release``).

THE FOOT, the mirror (issue #1662): the LOWER band (``WallSides.lower``) of
a wall whose foot is read (``foot_profile``) is graded ground the same way,
its ring on the lower face held at the wall's bottom edge
(``constraints/wall_zone.face_foot``; owner RULINGS 2026-10-03c "terrain
should be flattened out to the bottom of the wall").  MEASURED KATL
``muro_concreto`` (capture on f82de7dfe): the strip between pad
``building46/p5`` (289.29 m) and the foot (289.5 m) was left to a slumped
mesh at 296-301 m, and pavement draped there showed through the wall.
THE FILL (issue #1600): a retaining wall's FOOTPRINT, left to the mesh, read
the lidar's smeared step, and a wall drawn as two sheets with no top (KATL
``muro_concreto5``: two faces 3.4 m apart, open between them) showed it as
a hole behind the wall.  The back of the wall is buried (Q299 (a)): the
footprint is graded ground too, one more piece of the family, less the
:data:`~..model.wall_reach.FILL_SLOT_M` strip along the lower face (the
mesh makes the step from top to foot there, behind the lower face); its
vertices off the faces are held at the wall's top
(``constraints/wall_zone.fill_top``).
Geometry only; no airport is named (RULINGS 2026-10-05e)."""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

import shapely
from shapely.ops import substring

from ..geom.fixed_overlay import canonical_union, fixed_difference, is_hairline
from ..geom.parts import densified_parts
from ..model.wall_reach import (
    FILL_SLOT_M,
    ON_GROUND,
    WALL_FILL_MARK,
    WALL_SLOPE_REF_PREFIX,
    is_wall_slope_ref,
)

__all__ = ["wall_slopes", "slope_sides", "SLOPE_VERTEX_M"]

#: the longest ring edge of a wall-slope piece: its face edge carries a
#: vertex at least this often, so the ground follows the wall's top / foot
#: profile between them (#1662, measured KATL ``muro_concreto``: one face
#: edge 56 m long ran straight across the foot's 8 m fall at the wall's end)
SLOPE_VERTEX_M = 5.0


def wall_slopes(walls: _t.Sequence, taken: _t.Sequence, apart: _t.Sequence,
                cut_m: float, hairline_m: float, weld: _t.Sequence = (),
                step_m: float = FILL_SLOT_M
                ) -> list[tuple[str, _t.Any]]:
    """``(ref, polygon)`` per wall-slope piece: every retaining wall's upper
    band (``WallSides.upper``; a re-seated wall's ``retained`` band, #2099
    F2 P4c) whose top is read (``top_profile``) and its
    lower band (``WallSides.lower``) whose foot is read (``foot_profile``,
    #1662), less
    its footprint, and the fill of its footprint (#1600, :func:`_fill`);
    each less every polygon in ``taken`` (the zone bands: the slope
    welds to their edge) and every polygon in ``apart`` grown by ``cut_m``
    (the cells — pavement, pads, roads —, the late road ribbons and the
    structure keep-outs, at the zones' groundside stand-off): a slope
    shares no vertex with a cell, whose level is its own law — a road or a
    pad past the wall's end stands at the lower level, and the gap
    terraces (measured KATL replay: a slope vertex shared with a road past
    ``muro_concreto``'s end held it 11.7 m over its own run).  A groundside cell
    ON THE OTHER SIDE of the wall stands off nothing here (:func:`_stand_off`).  The FILL
    stands off the zone bands too and welds to the cells of ``apart`` that
    are also in ``weld`` (the airside cells, by identity): the pavement on
    a retaining wall's upper face is its upper level, and a fill line under
    the zones' weld spacing of an airside rim is the rim's own
    (``planar/zone_pass``) — stood off, a fill between two airside rims lost
    both its edges and no face (measured KATL replay, ``muro_concreto5``).
    A wall read by the ground beside it (``ON_GROUND``: every cell there is cut
    at the wall) has its bands WELDED to that ground: it goes on to the face; off an
    airside cell across the wall they stand ``step_m``."""
    live = [(w, band, other) for w in walls for band, other, read in
            ((getattr(w, "retained", None) or w.upper, getattr(w, "lower", None),
              getattr(w, "top_profile", None)),
             (getattr(w, "lower", None), w.upper, getattr(w, "foot_profile", None)))
            if read and band is not None and not band.is_empty]
    fills = [(w, f) for w in walls for f in (_fill(w),) if f is not None and not f.is_empty]
    if not live and not fills:
        return []
    zones = [g for g in taken if g is not None and not g.is_empty]
    cells = [g for g in apart if g is not None and not g.is_empty]
    welded = {id(g) for g in weld}
    off = _stand_off(zones, cells, cut_m, welded, step_m,
                     any(w.low_side == ON_GROUND for w, _band, _other in live))
    # the fill stands off a zone band crossing the footprint or meeting its
    # end, at its own level (measured KATL replay: welded, a zone vertex 4 m
    # from the held top stood 6.6 m under it), and welds to the airside
    held_fill = canonical_union([g.buffer(cut_m, join_style="mitre", mitre_limit=2.0)
                                 for g in zones] + [
        g.buffer(cut_m, join_style="mitre", mitre_limit=2.0)
        for g in cells if id(g) not in welded])
    live = [(w, fixed_difference(band, w.poly),
             off(w, band, other), "#")
            for w, band, other in live] \
        + [(w, f, held_fill, WALL_FILL_MARK) for w, f in fills]
    out: list[tuple[str, _t.Any]] = []
    k = 0
    for w, g, keep_off, mark in live:
        if keep_off is not None and not keep_off.is_empty:
            g = fixed_difference(g, keep_off)
        if out:     # two walls' bands meet: the first piece holds the overlap
            g = fixed_difference(g, canonical_union([p for _r, p in out]))
        for part in shapely.get_parts(g):
            if part.geom_type != "Polygon" or part.area < 1.0 \
                    or is_hairline(part, hairline_m):
                continue
            for d in densified_parts(part, SLOPE_VERTEX_M):
                out.append((f"{WALL_SLOPE_REF_PREFIX}{w.resource}{mark}{k}", d))
                k += 1
    return out


def _stand_off(zones: _t.Sequence, cells: _t.Sequence, cut_m: float, held: _t.Container[int],
               step_m: float, ground: bool):
    """``(wall, band, the band across it) -> what the band's slope keeps off``:
    the ``zones`` themselves and every cell grown by ``cut_m``, less what of a
    groundside cell stands across the wall (its footprint, its other band): the
    wall is the step between them.  MEASURED KBIL ``KBIL_Wall_F7`` (0.5 m thick,
    3.8 m tall, a road along its top): the road's stand-off reached 1.5 m over
    the wall's foot, and the ground there stood 1.6 m up its face.  An airside
    cell (``held``, by identity) is never cut at a wall, and the ground within
    the zones' weld spacing of it is joined to its rim (``planar/zone_pass``):
    across the wall the slope stands off :data:`FILL_SLOT_M` (``KBIL_Wall_G2``,
    a taxiway under the wall: joined, the slope behind the wall solved 6 m over the ground).
    Behind a wall read by the ground beside it (``ON_GROUND``), welded to every cell on its own
    side, it is ``step_m``, the least that shares no point after the snap: a thin wall's
    ground begins that far behind its front, a thicker one's at its back (owner 2026-12-31;
    MEASURED KBIL 45.801626,-108.522017: 0.4 m thick, 2.5 m of step drawn as a slope 3.5 m long)."""
    tree = shapely.STRtree(cells)
    flush = canonical_union(zones + cells) if ground else None

    def off(w, band, other):
        across = canonical_union([w.poly, *([other] if other is not None else [])])
        welded = w.low_side == ON_GROUND
        slot = step_m if welded else FILL_SLOT_M
        # (a pad of the low side that runs on into the wall has its upright band there already)
        front = other if welded and other is not None else across
        # (a mitred corner reaches twice the stand-off)
        near = [cells[int(i)] for i in tree.query(band, predicate="dwithin",
                                                  distance=2.0 * max(cut_m, FILL_SLOT_M))]
        grown = [flush] if welded else [*zones, *(fixed_difference(g, across).buffer(
            cut_m, join_style="mitre", mitre_limit=2.0) for g in near)]
        grown += [shapely.intersection(g, front).buffer(
            slot, join_style="mitre", mitre_limit=2.0) for g in near if id(g) in held]
        return canonical_union([g for g in grown if g is not None and not g.is_empty])
    return off


def _retaining_runs(profile) -> list[tuple[float, float]]:
    """``(s0, s1)`` per run of consecutive stations of ``profile`` that
    retain a hill (``z`` not None), half a station spacing out either way."""
    st = list(profile or ())
    half = 0.5 * (st[1][0] - st[0][0]) if len(st) > 1 else 0.0
    runs: list[tuple[float, float]] = []
    for s_, z in st:
        if z is None:
            continue
        if runs and s_ - runs[-1][1] <= 2.0 * half + 1e-9:
            runs[-1] = (runs[-1][0], s_ + half)
        else:
            runs.append((s_ - half, s_ + half))
    return runs


def _fill(w):
    """THE FILL (module doc): the footprint across the stretches of the
    upper face whose top retains a hill (a stretch that retains none is the
    lower level wrapping round the wall, ``wall_sides._retaining_stations``),
    less the :data:`FILL_SLOT_M` strip along its lower face; ``None`` when
    unread, retaining nowhere, or thinner than two slots (measured KATL
    ``muro_ladrillo``, 1.5 m thick: a solid wall whose top covers it)."""
    face, up = getattr(w, "lower_face", None), getattr(w, "upper_face", None)
    runs = _retaining_runs(getattr(w, "top_profile", None))
    if face is None or up is None or not runs or w.poly is None or w.poly.is_empty:
        return None
    wide = 2.0 * w.poly.area / w.poly.length
    if wide < 2.0 * FILL_SLOT_M:
        return None     # a thin wall: its own top covers its footprint
    reach = 2.0 * wide + FILL_SLOT_M
    across = canonical_union([
        substring(up, max(0.0, s0), min(up.length, s1)).buffer(
            reach, cap_style="flat", join_style="mitre", mitre_limit=2.0)
        for s0, s1 in runs if min(up.length, s1) > max(0.0, s0)])
    if across is None or across.is_empty:
        return None
    slot = face.buffer(FILL_SLOT_M, cap_style="flat", join_style="mitre", mitre_limit=2.0)
    return fixed_difference(fixed_difference(w.poly, slot), fixed_difference(w.poly, across))


def slope_sides(faces: _t.Mapping[int, _t.Any],
                incident: _t.Mapping[int, _t.Iterable[int]]) -> dict:
    """``faces`` with every wall-slope piece on THE SIDE OF THE GROUND IT
    GRADES (#1777).  A piece welded (a shared vertex) to an airside face —
    a zone band, the apron or a pad it is graded with — directly or through
    the pieces it is welded to, is airside ground (airside is king); a piece
    welded to no airside face is ground of its own past the airside's
    adjacent ground, so groundside (KCLT ``paredes_10_charlotte``: welded to
    nothing, 6 m from the nearest road).  ``incident`` is every vertex's
    face ids.  The role stays ``graded_strip``: only the census partition
    moves."""
    slope = {fid for fid, f in faces.items() if is_wall_slope_ref(f.ref)}
    if not slope:
        return dict(faces)
    welded: dict[int, set[int]] = {fid: set() for fid in slope}
    for fids in incident.values():
        for fid in slope.intersection(fids):
            welded[fid].update(fids)
    out = dict(faces)
    seen: set[int] = set()
    for start in sorted(slope):
        if start in seen:
            continue
        comp, stack = set(), [start]
        while stack:
            fid = stack.pop()
            if fid not in comp:
                comp.add(fid)
                stack.extend(welded[fid] & slope)
        seen |= comp
        side = "airside" if any(faces[o].side == "airside" for fid in comp
                                for o in welded[fid] - slope) else "groundside"
        for fid in comp:
            if faces[fid].side != side:
                out[fid] = _dc.replace(faces[fid], side=side)
    return out

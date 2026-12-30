"""AIRCRAFT REACHABILITY, READ AGAIN ONCE THE BUILDINGS STAND (#1302; owner
RULINGS 2026-10-19ag, 2026-10-27h).

19ag: "pavement aircraft can reach only through a passage too narrow to
manoeuvre is groundside", and a building divides when aircraft cannot get
around it.  ``classify/reachability`` reads it on the pavement pages, BEFORE
the building pads are cut out of them -- a page drawn under a terminal is
room there.  MEASURED LFPG T2: ``dsf:pol459`` (507,378 m2) runs from the
stands under the halls into the 43,482 m2 central corridor between 2E and
2F; read whole it is reachable, so the corridor stayed apron, solved at
103.2-104.1 m between lower levels held at 97.8 m.

HERE, after ``pad_cut.apron_cut_to_pads`` (the apron cut back to every pad
it carries), the same read (``reachability.unreachable_aprons``, the one
derivation) runs on each connected piece of every apron region the pads
cut apart: a piece whose room is all beyond, a lot by that read's own
test, with no startup on it, while another piece of the same page stays
reachable, is GROUNDSIDE -- ``<ref>#beyond<k>`` with the role
``open_default.unclassified_groundside_role`` names.  A page wholly beyond
is classify's to judge, as it judged it.  The pads join the
pavement for the "joined to the taxi network" read only (``bridge``): a
piece the pads enclose is pavement among buildings, never a detached
island.  The pieces aircraft reach keep the region whole.

THE UNIT JUDGED IS WHAT THE REACHABLE SWEEP LEAVES (#1935; owner RULINGS
2026-11-10a (5): "Those coordinates are on the groundside of the terminal,
on a road, there should not be taxiway or apron on that side of the
terminal").  A page piece is one polygon however thin the pavement that
joins it: MEASURED EFHK, ``dsf:pol201`` runs past the pier's land side as a
1-2 m strip round its south-east end, so the 25-30 m lot between the pier
and the kerb road (room aircraft never reach) was one piece with the stands
and stayed apron -- 395 of the terminal pad's 3,307 frontage contacts
stood on its land side, their ground down to 41.98 m against a pad at
47.63 m.
:func:`_beyond_passages` reads each piece the pads leave against the sweep of
the REACHABLE room (dilated back to the pavement edge, the weld included):
a part of it outside that sweep that holds unreachable room, carries no
startup and is a lot by the 19ag test is groundside, with the passages too
narrow to manoeuvre that lead to it up to their mouth -- an aircraft gets
into neither.
"""
from __future__ import annotations

import dataclasses as _dc
import typing as _t

from shapely.geometry import Point, Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree

from ..geom.parts import nonempty_polygon_parts
from ..geom.valid_area import valid_area
from ..law.tables import role_side, taxi_half_width_m
from ..model.helipad import helipad_rings

__all__ = ["BEYOND", "NO_PAD", "cut_off_at_decks", "unreachable_after_pads",
           "without_aircraft", "zone_cells"]

from ..model.planar import BEYOND  # noqa: E402  (re-exported)

#: the evidence of a building's cell with no pad of ours on it (it stands on
#: the author's ground, ``object_floor_cells``): it parts the pavement still
NO_PAD = "building_without_pad"


def unreachable_after_pads(base_regions: list, pad_regions: _t.Sequence, law, airport,
                           *, level_b: float | None = None, cells: _t.Sequence = (),
                           unborne: _t.Sequence = ()) -> "tuple[list, dict]":
    """``(base_regions, counts)``: the regions with every apron piece aircraft
    cannot reach once the pads stand made groundside (module docstring), and
    then -- where the airport's objects state a level B (``level_b``, the
    depth its lower level takes the covered pavement to) -- every covered
    part once the road bridges stand too (``planar/reach_under_covers``,
    #1717).  ``cells``: the classified cells, for the buildings with no pad
    (:data:`NO_PAD`).  ``unborne``: the full map's pads stage 1's does not
    carry (:func:`_as_the_full_map`)."""
    out, counts = _after_pads(base_regions, pad_regions, law, airport,
                              [Polygon(c.ring, c.holes) for c in cells
                               if c.evidence.get(NO_PAD)])
    out, passed = _beyond_passages(out, law, airport, pad_regions)
    counts = {**counts, **passed}
    out, alone = _author_islands(out, law, airport, pad_regions)
    counts = {**counts, **alone}
    if unborne:
        out, full = _as_the_full_map(out, pad_regions, [
            valid_area(Polygon(c.ring, c.holes)) for c in unborne], law, airport)
        counts = {**counts, **full}
    if level_b is None:
        return out, counts
    from .reach_under_covers import covered_beyond
    out, cov = covered_beyond(out, law, airport)
    return out, {**counts, **cov}


def _as_the_full_map(regions: list, pad_regions: _t.Sequence, unborne: _t.Sequence, law,
                     airport) -> "tuple[list, dict]":
    """STAGE 1'S MAP READS A PAGE AS THE FULL MAP DOES: the parts of an apron
    the ``unborne`` pads (those only the full map carries) close to aircraft
    are groundside here too.  MEASURED CYYZ 43.6763,-79.6282: the car park
    behind a hangar, closed off by two such pads, was apron to stage 1 and
    groundside to stage 2, its levels handed on as the airside's lock."""
    from types import SimpleNamespace

    from .reach_under_covers import split_beyond
    pads = [*pad_regions, *(SimpleNamespace(polygon=p) for p in unborne)]
    stand = unary_union(unborne)
    known = {str(r.ref) for r in regions}
    aprons = [i for i, r in enumerate(regions) if r.role == "apron" and r.source == "cell"
              and r.polygon is not None and not r.polygon.is_empty]
    read = list(regions)
    for i in aprons:
        read[i] = _dc.replace(read[i], polygon=valid_area(read[i].polygon).difference(stand))
    read, _n = _after_pads(read, pads, law, airport)
    read, _n = _beyond_passages(read, law, airport, pads)
    beyond = [r.polygon for r in read if BEYOND in str(r.ref) and str(r.ref) not in known]
    if not beyond:
        return regions, {"beyond_unborne_pads": 0}
    ground = unary_union(beyond)
    open_ = unary_union([r.polygon for r in read if r.role == "apron"])
    lost: dict[int, list] = {}
    for i in aprons:
        q = valid_area(regions[i].polygon)
        if q.intersection(ground).area <= 0.0:
            continue
        # a pad's own footprint with no apron left beside it goes with them
        part = unary_union([ground.intersection(q), *(
            g for g in nonempty_polygon_parts(q.difference(ground)) if not g.intersects(open_))])
        lost[i] = nonempty_polygon_parts(valid_area(part))
    return split_beyond(regions, lost, law, "beyond_unborne_pads")


def _after_pads(base_regions: list, pad_regions: _t.Sequence, law, airport,
                buildings: _t.Sequence = ()) -> "tuple[list, dict]":
    """The pads' half of :func:`unreachable_after_pads`."""
    from ..classify.reachability import unreachable_aprons
    from ..classify.rules import load_rules
    cells = [(i, r) for i, r in enumerate(base_regions)
             if r.source == "cell" and r.polygon is not None and not r.polygon.is_empty]
    if not any(r.role == "apron" for _i, r in cells):
        return base_regions, {}
    entries: list[list] = []
    owner: list[int] = []
    for i, r in cells:
        if r.role == "apron":
            for q in nonempty_polygon_parts(r.polygon):
                entries.append([r.role, r.ref, q, r.code_letter, {}, r.role])
                owner.append(i)
        elif role_side(law, r.role) == "airside":
            entries.append([r.role, r.ref, r.polygon, r.code_letter, {}, r.role])
            owner.append(i)
    runways = [r.polygon for _i, r in cells if r.role in ("runway", "runway_crossing")]
    pads = unary_union([r.polygon for r in pad_regions
                        if r.polygon is not None and not r.polygon.is_empty] + [*buildings])
    starts = [s.xy for s in getattr(airport, "startups", ()) or ()]
    rep = unreachable_aprons(entries, runways, law, load_rules(), starts, bridge=pads,
                             helipads=helipad_rings(airport))
    if not rep.get("reach_demoted"):
        return base_regions, {"reach_after_pads": 0}
    kept: dict[int, list] = {}
    lost: dict[int, list] = {}
    for (role, _ref, q, _l, _e, _k), i in zip(entries, owner, strict=True):
        if base_regions[i].role != "apron":
            continue
        (kept if role == "apron" else lost).setdefault(i, []).append((role, q))
    # a page wholly beyond is classify's verdict to give
    # (``classify/reachability``), never this split's: only a page the pads
    # cut into pieces aircraft reach and pieces they do not is split
    reached = {str(base_regions[i].ref) for i in kept}
    out: list = []
    n, m2 = 0, 0.0
    for i, r in enumerate(base_regions):
        if i not in lost or str(r.ref) not in reached:
            out.append(r)
            continue
        if kept.get(i):
            out.append(_dc.replace(r, polygon=unary_union([q for _r, q in kept[i]])))
        for k, (role, q) in enumerate(lost[i], 1):
            out.append(_dc.replace(r, role=role, ref=f"{r.ref}{BEYOND}{k}", polygon=q,
                                   side=role_side(law, role)))
            n += 1
            m2 += float(q.area)
    return out, {"reach_after_pads": n, "reach_after_pads_m2": round(m2, 1)}


def _beyond_passages(regions: list, law, airport, pad_regions: _t.Sequence = ()
                    ) -> "tuple[list, dict]":
    """``(regions, counts)``: every apron part the REACHABLE sweep leaves that
    aircraft cannot use made groundside ``<ref>#beyond<k>`` (module
    docstring, #1935).  Only a page piece the sweep enters is read: a piece
    it never enters is the per-piece read's (:func:`_after_pads`) or
    classify's to judge.

    THE LAND SIDE STEPS DOWN FROM THE PAD (owner RULINGS 2026-11-10a (5):
    "there could be a step there allowing the apron and terminal to stay
    within grade law"; 10a (2) for a lot at a wall's foot).  A piece read
    groundside here stands back from every pad by the groundside set-back
    knife (``structures.building_pad.groundside_cutback_m`` + the snap
    margin, ``classify/roles._cut_back_groundside``'s), so the two share no
    vertex: the lot keeps its own ground and the pad's edge is the kerb or
    wall between (``constraints/pad_frontage_gs`` holds the pair as a
    terrace).  MEASURED EFHK: welded, the 8 m lot between the pier and the
    kerb road climbed to the pad (47.46 m) and lifted the road's edge --
    29 more ``road_cross_section`` rows."""
    from .reach_under_covers import room_pieces, split_beyond
    r0 = taxi_half_width_m(law, None)
    aprons = [i for i, r in enumerate(regions) if r.role == "apron" and r.source == "cell"
              and r.polygon is not None and not r.polygon.is_empty]
    if not aprons or not r0 or r0 <= 0.0:
        return regions, {}
    reach, unreach = room_pieces(regions, None, float(r0), law)
    if not reach or not unreach:
        return regions, {"beyond_passages": 0}
    weld = float(law.tables.emit.identity.weld_spacing_m)
    sweep = unary_union([p.buffer(float(r0) + weld) for p in reach])
    stands = [Point(s.xy) for s in getattr(airport, "startups", ()) or ()]
    pmin = float(law.tables.structures.building_pad.min_area_m2)
    utree = STRtree(unreach)
    lost: dict[int, list] = {}
    for i in aprons:
        for piece in nonempty_polygon_parts(valid_area(regions[i].polygon)):
            if not len(utree.query(piece, predicate="intersects")) \
                    or not piece.intersects(sweep):
                continue
            for q in nonempty_polygon_parts(piece.difference(sweep)):
                if q.area >= pmin and _is_beyond_lot(q, unreach, float(r0), stands):
                    lost.setdefault(i, []).append(q)
    if not lost:
        return regions, {"beyond_passages": 0}
    return split_beyond(regions, lost, law, "beyond_passages", _keep_off(pad_regions, law))


def _keep_off(pad_regions, law):
    """The ground a groundside piece stands back from: every pad, by the
    groundside set-back knife; ``None`` without a pad."""
    from ..law.tables import snap_margin_m
    pads = [r.polygon for r in pad_regions if r.polygon is not None and not r.polygon.is_empty]
    knife = law.tables.structures.building_pad.groundside_cutback_m + snap_margin_m(law)
    # (a mitred outline can cross itself: HECA's cut the pages with "side location conflict")
    return (valid_area(unary_union(pads).buffer(knife, join_style="mitre", mitre_limit=2.0))
            if pads and knife > 0.0 else None)


def _author_islands(regions: list, law, airport, pad_regions: _t.Sequence
                    ) -> "tuple[list, dict]":
    """READ ONCE MORE WHERE A PACK'S AUTHORED GROUND STANDS (schema 2; owner
    RULINGS 2026-12-02b (1): "pavement is apron only where an aircraft can
    reach it", 2026-09-12c: groundside has no connection to airside but a
    service road).  The author's ground is cut out of the pavement after
    classify's read, and leaves pieces of a page no aircraft gets to; and a
    page apart from every taxi route was taxi network to itself by its own
    necks (MEASURED KDFW: 9,358 m2 between a garage and the parkway, solved
    as apron between roads 8 m apart in height).  A connected body of rolled
    pavement with no runway, taxi route, stand or helipad on it and no
    airside contact of the file is groundside, set back from the pads as
    :func:`_beyond_passages`' pieces are.  So is a scrap the cut leaves behind the
    ground, the walls or the lots that part it from its page (MEASURED KPHX
    33.434795,-112.002121: 10 m2 at the apron's 344.5 m, 1.1 m from it, up through the
    track he draws at 340); on the full map alone: his low ground is on no other, and
    the first solve keeps its aircraft pavement."""
    from ..model.stage_one import deriving
    from .reach_under_covers import _TAXI_ROLES, split_beyond
    if getattr(airport, "authored_ground", None) is None:
        return regions, {}
    cells = [(i, q) for i, r in enumerate(regions)
             if r.source == "cell" and (r.role == "apron" or r.role in _TAXI_ROLES)
             and r.polygon is not None and not r.polygon.is_empty
             for q in nonempty_polygon_parts(valid_area(r.polygon))]
    if not cells:
        return regions, {}
    read = {i for i, _q in cells}
    alone = without_aircraft([q for _i, q in cells], [
        q for i, q in cells if regions[i].role in ("runway", "runway_crossing")], airport, law,
        [] if deriving() else [
         valid_area(r.polygon) for i, r in enumerate(regions) if r.source == "cell"
         and i not in read and r.polygon is not None and not r.polygon.is_empty])
    lost: dict[int, list] = {}
    for (i, q), gone in zip(cells, alone, strict=True):
        if gone:
            lost.setdefault(i, []).append(q)
    if not lost:
        return regions, {"author_islands": 0}
    return split_beyond(regions, lost, law, "author_islands", _keep_off(pad_regions, law))


def zone_cells(cells: tuple, airport, law) -> tuple:
    """The cells the zones are derived from: at a pack that ships its ground,
    rolled pavement with no aircraft on its body (:func:`without_aircraft`) is
    already the groundside :func:`_author_islands` makes of it, so it carries
    no taxi strip (MEASURED KMRY 36.582242,-121.833863: a strip from two
    scraps of 0.9 and 11.3 m2, 46 m from the taxiway, stood 10 m over the
    slope between two terrace walls)."""
    from .reach_under_covers import _TAXI_ROLES
    if getattr(airport, "authored_ground", None) is None:
        return cells
    rolled = [(i, q) for i, c in enumerate(cells) if c.role == "apron" or c.role in _TAXI_ROLES
              for q in nonempty_polygon_parts(valid_area(Polygon(c.ring, c.holes)))]
    if not rolled:
        return cells
    alone = without_aircraft([q for _i, q in rolled], [
        q for i, q in rolled if cells[i].role in ("runway", "runway_crossing")], airport, law)
    served = {i for (i, _q), gone in zip(rolled, alone, strict=True) if not gone}
    lost = {i for i, _q in rolled} - served
    lot = "groundside_pavement"
    return tuple(_dc.replace(c, role=lot, side=role_side(law, lot)) if i in lost else c
                 for i, c in enumerate(cells))


def without_aircraft(pavement: _t.Sequence, runway: list, airport, law,
                     parting: _t.Sequence = ()) -> list[bool]:
    """Per part of ``pavement`` whether the connected body it belongs to has no
    ``runway``, taxi route, stand or helipad on it and no airside contact of
    the authored file.  A body runs on across a gap the map welds, but over none of the
    ground ``parting``."""
    weld = float(law.tables.emit.identity.weld_spacing_m)
    paved = unary_union(list(pavement))
    bodies = nonempty_polygon_parts(unary_union(
        [paved, paved.buffer(weld).difference(unary_union(list(parting)))]))
    served, tree = _aircraft(runway, airport), STRtree(bodies)
    alone = [not len(served.query(b, predicate="intersects")) for b in bodies]
    return [alone[int(tree.nearest(q.representative_point()))] for q in pavement]


def _aircraft(runway: list, airport) -> STRtree:
    """Where aircraft are: the ``runway``, the taxi routes, the stands, the helipads
    and the airside contacts of the authored file."""
    from ..classify.sources import taxi_routes
    return STRtree([
        *runway, *taxi_routes(airport).geoms,
        *(Point(s.xy) for s in getattr(airport, "startups", ()) or ()),
        *(Polygon(r) for r in helipad_rings(airport)),
        *(s.line for s in airport.authored_ground.of("contact") if s.meets == "airside")])


def cut_off_at_decks(pavement, runway: list, airport, ends: _t.Sequence, law) -> tuple:
    """``(the cut-off ground, the ends on it)``: the rolled ``pavement`` a ROAD bridge of
    the pack ends on (``ends``) that aircraft reach only through a passage narrower than
    the narrowest taxiway, or not at all (:attr:`Ground.cut_off`; ``None``: none).
    MEASURED KPHX 33.434638,-112.006162: the ground at both ends of a small bridge,
    joined to the apron at two corners and by an opening of 4.3 m, solved as apron 3.1
    and 0.9 m under the deck.  Only pavement at such an end is asked: a stand's own pad
    may hang on by less."""
    half = taxi_half_width_m(law, "A")
    near = float(law.tables.structures.building_pad.author_object_pad_m)
    ends = [e for e in ends if e.meets == "road" and e.line.dwithin(pavement, near)]
    if not ends or not half:
        return None, ()
    weld = 0.5 * float(law.tables.emit.identity.weld_spacing_m)
    paved = valid_area(valid_area(pavement).buffer(weld, join_style="mitre").buffer(
        -weld, join_style="mitre"))
    served = _aircraft(runway, airport)
    rooms = [r.buffer(half, join_style="mitre") for r in nonempty_polygon_parts(
        paved.buffer(-half, join_style="mitre"))]
    swept = unary_union([r for r in rooms if len(served.query(r, predicate="intersects"))])
    ends = tuple(e for e in ends if not e.line.dwithin(swept, near))
    off = [q for q in nonempty_polygon_parts(valid_area(paved.difference(swept)))
           if any(e.line.dwithin(q, near) for e in ends)]
    return (unary_union(off), ends) if off else (None, ())


def _is_beyond_lot(q, unreach: list, r0: float, stands: list) -> bool:
    """``q`` holds unreachable room, no startup, and is a LOT by 19ag's test
    (``classify/reachability``: at least half of it is swept by that room --
    a road network one page draws as apron is passages, never a lot)."""
    own = [p for p in unreach if p.intersects(q) and p.intersection(q).area > 0.0]
    if not own or any(q.contains(s) for s in stands):
        return False
    return 2.0 * unary_union([p.buffer(r0) for p in own]).intersection(q).area >= q.area

"""THE CUTS THE PACK'S WALLS LINE (#2356 L4; spec ``wall-cut-20261201.md``
section 3, owner RULINGS 2026-12-01b): the true lines (``planar/cut_lines``)
of every cut that is no basin -- a trench object's floor (#2237), and a
tunnel whose corridor a pack object states (#2239's deck shell) or whose bore
runs between faces the pack draws (``planar/bore_walls``, #2238).  Read once
the structures are final; the arrangement keeps its rings (the object
floor's fixed band, the bore's gap + band: topology), ``emit/wall_weld``
puts the emitted ones on the lines.

A tunnel under a deck WE generate is ours, and keeps its own bank; so is a
tunnel with no ``outline``.  Nothing here names a pack, a resource or an
airport.

A LOWER LEVEL OF A PAD (``planar/low_slices``) between its own group's walls is
such a cut (:class:`LevelWalls`, read as the slicer cuts it: the level's plan
runs to the walls' LOW, :func:`on_walls`; owner 2026-12-01 "the outside of the
wall terrain stays flat and flush to the wall, while the inside cuts terrain all
the way down inside the wall object").
"""
from __future__ import annotations

import math
import typing as _t

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree

from ..airport.object_floor import FLOOR_REF, FLOOR_WALL_REF, floor_z_at, owns_ground
from ..geom.deck_plan import safe_band
from ..geom.dsf_cell import cell_diagonal_m
from ..geom.parts import line_parts, polygon_parts_with_area
from ..model.structures import CutFace, WalledCut, is_carved, profile_z
from .cut_lines import cut_faces, note

__all__ = ["Near", "walled_cuts", "authored_cuts", "bore_faces", "LevelWalls", "on_walls"]


#: a wall of the authored file runs on a face's edge within this (m)
ON_M = 0.1


class Near:
    """The placements with solids, by plan."""

    def __init__(self, objects: _t.Sequence):
        self.objects = [o for o in objects or () if o.resolved and o.plan_bbox is not None]
        self.tree = STRtree([o.plan_bbox for o in self.objects])

    def at(self, region) -> list:
        return [self.objects[int(i)] for i in np.sort(self.tree.query(region))]


def _zeros(decks: _t.Iterable) -> dict[str, float]:
    """The rendered zero, as the map estimates it, of every placement of the
    pack decks' frames, and of their mouth groups' wings (the deck's zero
    plus the wing's lift, ``DeckBridge.wings``: where the object stage seats
    them, never their authored rows; #2239 W5)."""
    zero = [(db, float(db.deck_z) - 0.5 * (float(db.top_a) + float(db.top_b))) for db in decks]
    wings = {str(w): z + float(lift) for db, z in zero for w, lift in db.wings}
    return {**wings, **{str(i): z for db, z in zero for i in (db.object_id, *db.members)}}


def _decks_over(decks: _t.Sequence, tn) -> list:
    """The pack decks tunnel ``tn`` runs under."""
    mine = {str(i) for i in getattr(tn, "objects", ()) or ()}
    bridge = str(getattr(tn, "deck_bridge", "") or "")
    return [db for db in decks or () if not is_carved(db) and (
        str(db.object_id) == bridge or mine & {str(db.object_id), *map(str, db.members)})]


def _side(db):
    """A deck's plan, its sides' own walls in."""
    return Polygon(db.ring).buffer(0.0).buffer(1.0)


def _ground_over(airport, decks: _t.Sequence) -> _t.Callable[[float, float], float]:
    """The outside ground beside a cut: the DEM, and at a pack deck's own
    sides never under its top (the DEM there may read the cut)."""
    rings = [(_side(db), float(db.deck_z)) for db in decks]

    def at(x: float, y: float) -> float:
        z = float(airport.dem.z(x, y))
        return max([z, *(top for ring, top in rings if ring.contains(Point(x, y)))])
    return at


def _tunnel_floor(tn, decks: _t.Sequence = ()) -> _t.Callable[[float, float], float]:
    """The planned floor of ``tn`` under a plan point: its own deck's zero
    plus its bottom where the corridor hangs from the pack deck of its frame
    (``constraints/edge_floor._own_deck_seat``; ``decks``), its profile, else
    the mouth's level to the climb and the design grade from there."""
    if tn.source == "object" and decks:
        z = min(float(db.deck_z) - 0.5 * (float(db.top_a) + float(db.top_b))
                + float(db.bottom_y) for db in decks)
        s0, l0, s1, l1 = tn.feet or (0.0, 0.0, 1.0, 0.0)
        axis = LineString(tn.axis)
        return lambda x, y: z + l0 + (l1 - l0) * min(1.0, max(0.0, (
            axis.project(Point(x, y)) - s0) / (s1 - s0)))
    axis = LineString(tn.axis)

    def at(x: float, y: float) -> float:
        s = float(axis.project(Point(x, y)))
        if tn.profile:
            return profile_z(tn.profile, s)
        return float(tn.mouth_z) + max(0.0, s - float(tn.climb_from_s)) * float(tn.design_grade)
    return at


def bore_faces(airport, near: Near, cache, law, axis: LineString, inward, s_top: float,
               half: float, mouth_z: float, climb_from: float, grade: float, deck, band: float,
               lone: bool):
    """The faces along a mapped bore's corridor (``planar/bore_walls``) --
    under pack ``deck`` as its cut takes them -- or ``None``.  ``lone``: the
    corridor cuts the whole deck (``planar/deck_lone``), so the faces are
    read on behind the mouth, to the deck's far side."""
    from shapely.ops import substring

    from . import bore_walls
    from .deck_bridge import across_dir
    run = substring(axis, 0.0, min(s_top, axis.length))
    if run.geom_type != "LineString" or run.length <= 0.0:
        return None
    over = [] if deck is None else [deck]
    ring = Polygon(deck.ring).buffer(0.0) if deck is not None else None
    size = math.hypot(*inward) or 1.0
    u = (inward[0] / size, inward[1] / size)
    back = 0.0
    if ring is not None and not ring.is_empty:
        far = [(x - run.coords[0][0]) * u[0] + (y - run.coords[0][1]) * u[1]
               for x, y in ring.exterior.coords]
        # (past the deck's far edge to where the cut beyond it starts)
        back = max(0.0, max(far)) + 2.0 * float(
            law.tables.structures.tunnel.object.wall_face_max_thickness_m) if lone else 0.0

    def floor(x: float, y: float) -> float:
        return mouth_z + max(0.0, run.project(Point(x, y)) - climb_from) * grade
    reach = half + 4.0 * float(law.tables.structures.tunnel.object.wall_face_max_thickness_m) \
        + (0.0 if ring is None else math.sqrt(ring.area))
    here = LineString([(run.coords[0][0] + u[0] * back, run.coords[0][1] + u[1] * back),
                       *run.coords]).buffer(reach) if back > 0.0 else run.buffer(reach)
    got = bore_walls.read(near.at(here), cache, law, run, u, back, half, floor,
                          _ground_over(airport, over), band, _zeros(over), ring)
    return got if got is None or deck is None else bore_walls.under_deck(
        got, deck, across_dir(deck), band, (-u[0], -u[1]))


def _bare_m(law) -> float:
    """A wall's top this far under its outside ground reaches it (the step an
    aircraft feels, RULINGS 12y)."""
    return float(law.tables.emit.cockpit.motion_step_m)


def _cut(law, cid: str, floor_ref: str, wall_ref: str, outline, faces
         ) -> list[tuple[WalledCut | None, str]]:
    """The cut with its stretches of a wall's length (``[tunnel.object]
    hull_min_length_m``: a pier, a post, a wall's end is none), and
    its note; none without one."""
    ob = law.tables.structures.tunnel.object
    long = [k for k, f in enumerate(faces)
            if LineString(f.face).length >= float(ob.hull_min_length_m)]
    # (lines further apart than two walls are no wall's)
    wide = {k: w for k in long if (w := max(LineString(faces[k].low).distance(Point(q))
                                            for q in faces[k].high))
            > 2.0 * float(ob.wall_face_max_thickness_m)}
    on = [k for k in long if k not in wide]
    own = tuple(faces[k] for k in on)
    notes = [f"its two lines stand {w:.2f} m apart along {LineString(faces[k].face).length:.0f} m "
             f"of the outline: no wall of the cut, not welded" for k, w in wide.items()]
    if not own:
        return [(None, f"{cid}: {n}") for n in notes]
    return [(WalledCut(cid, floor_ref, wall_ref, outline, own), "; ".join(
        [note(own), *notes]))]


def _object_floor_cuts(airport, near: Near, cache, law, floors, refused: list
                       ) -> list[tuple[WalledCut | None, str]]:
    ob = law.tables.structures.tunnel.object
    band = 0.5 * float(ob.wall_face_max_thickness_m)
    # the floor's own edge is the wall's foot: what stands further in stands ON it
    inside = band + 2.0 * cell_diagonal_m(float(airport.frame.origin[0]))
    out = []
    for fl in floors:
        if not owns_ground(fl):
            continue

        def floor(x, y, fl=fl):
            return float(floor_z_at(fl.faces, [x], [y], edge_m=2.0 * band)[0])
        zeros = {str(i): float(z) for i, _r, z in fl.seats}
        for k, part in enumerate(polygon_parts_with_area(
                unary_union(fl.footprint).buffer(band, join_style="mitre"), 0.25)):
            solid = Polygon(part.exterior)
            wrong: list = []
            got = cut_faces(airport, solid, near.at(solid.buffer(2.0 * band)), cache,
                            law, floor, zeros=zeros, inside_m=inside,
                            least_m=float(ob.wall_sample_m),
                            # (a walled pit's rim is a building's: it stays)
                            bare_m=-math.inf if fl.authored else _bare_m(law),
                            own=(band, inside - band), wrong=wrong)
            if wrong:
                lat, lon = airport.frame.transformers()[1](*wrong[0])
                refused.append(f"{fl.id}: {len(wrong)} station(s) read a face outside its floor "
                               f"that no drawn floor runs to, first at {lat:.7f},{lon:.7f}: no "
                               f"wall of the cut, not welded")
            out += _cut(law, fl.id + (f"#{k}" if k else ""), fl.id,
                        (FLOOR_WALL_REF + fl.id[len(FLOOR_REF):]).split("@")[0], *got)
    return out


def _tunnel_cuts(airport, near: Near, cache, law, tunnels, decks
                 ) -> list[tuple[WalledCut | None, str]]:
    reach = 2.0 * float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    out = []
    for tn in tunnels:
        if len(getattr(tn, "outline", ())) < 3 or not tn.ramp_refs:
            continue
        region = Polygon(tn.outline).buffer(0.0)
        if region.geom_type != "Polygon":
            continue
        over = _decks_over(decks, tn)
        roof = unary_union([_side(db) for db in over])
        got = cut_faces(airport, region, near.at(region.buffer(reach)), cache, law,
                        _tunnel_floor(tn, over), ground=_ground_over(airport, over),
                        zeros=_zeros(over), depth_m=None if tn.faced else safe_band(law),
                        within=not tn.faced, drawn_floor=False, bare_m=_bare_m(law), roof=roof,
                        least_m=float(law.tables.structures.tunnel.object.wall_sample_m))
        out += _cut(law, tn.id, tn.ramp_refs[0], tn.wall_ref, *got)
    return out


def authored_cuts(airport, law, ground, plans: _t.Sequence, floors: _t.Sequence
                  ) -> tuple[tuple[WalledCut, ...], list[str]]:
    """``(the cuts of a pack's authored ground, their notes)``: per face of
    ``plans`` (``planar/object_floor_cells``: shape, part, polygon; ``floors``
    in the same order) the file's walls whose low side it is -- HIGH the
    file's own line, LOW that line the wall's thickness (one DSF cell at
    least) to its low side.  The file says what is a wall, so none is too
    short."""
    thin = cell_diagonal_m(float(airport.frame.origin[0]))
    band = 0.5 * float(law.tables.structures.tunnel.object.wall_face_max_thickness_m)
    walls = ground.of("wall")
    tree = STRtree([s.low_strip(band) for s in walls])
    out, done, folded = [], set(), []
    for (_s, _k, q), fl in zip(plans, floors, strict=False):
        ccw = LineString(shapely.orient_polygons(Polygon(q.exterior)).exterior)
        faces = []
        for i in sorted(int(i) for i in tree.query(q, predicate="intersects")):
            if tree.geometries[i].intersection(q).area <= band * band:
                continue
            s, own = walls[i], walls[i].line.intersection(q.buffer(ON_M))
            at = [s.line.project(Point(c)) for ln in line_parts(own) for c in ln.coords]
            if not at or max(at) - min(at) <= s.thickness_m:
                continue
            high = shapely.ops.substring(s.line, min(at), max(at))
            done.add(i)
            if s.low != "left":
                high = high.reverse()
            pts = tuple(high.coords)
            low = next((ln[0] for join in ("mitre", "bevel") if len(ln := line_parts(
                high.offset_curve(max(s.thickness_m, thin), join_style=join))) == 1), None)
            if low is None or low.length <= s.thickness_m:
                lat, lon = airport.frame.transformers()[1](*pts[len(pts) // 2])
                folded.append(f"authored_wall_folded: {high.length:.1f} m of wall of structure "
                              f"{s.structure} at {lat:.6f},{lon:.6f} turns back on itself within "
                              f"its own thickness: drawn as the floor's edge, not as a wall")
                continue
            t0, t1 = (float(ccw.project(Point(p))) for p in (pts[0], pts[-1]))
            faces.append(CutFace(t0, t1, pts[0] == pts[-1], pts, tuple(low.coords), pts,
                                 s.thickness_m, s.thickness_m, crest=tuple(
                                     (x, y, float(z)) for (x, y), z in zip(
                                         pts, s.at(pts), strict=True))))
        if faces:
            out.append(WalledCut(fl.id, fl.id, FLOOR_WALL_REF + fl.id[len(FLOOR_REF):],
                                 tuple(ccw.coords)[:-1], tuple(faces)))
    left = [s for i, s in enumerate(walls) if i not in done]
    notes = [f"{len(done)} wall(s) on {len(out)} face(s)"] + (
        [f"{len(left)} wall(s) whose low side is our ground"] if left else []) + folded
    return tuple(out), notes


class LevelWalls:
    """The reader of the walls round a pad's lower levels (module doc): each
    group's own placements, in its authored frame (a member's ``y`` over its
    zero, as the underside maps read it)."""

    def __init__(self, airport, objects: _t.Sequence, cache, law):
        self.airport, self.near, self.cache, self.law = airport, Near(objects), cache, law
        self._zeros: dict[int, dict[str, float]] | None = None

    def _members(self, groups: _t.Mapping[int, int], gid: int) -> dict[str, float]:
        if self._zeros is None:
            self._zeros = {}
            for u in getattr(getattr(self.airport, "partition", None), "units", ()):
                for m in u.members:
                    for g in {groups[p.pid] for p in m.parts if p.pid in groups}:
                        self._zeros.setdefault(g, {})[str(m.id)] = -float(m.zero_y or 0.0)
        return self._zeros.get(gid, {})

    def read(self, region, groups: _t.Mapping[int, int], gid: int,
             floor: _t.Callable[[float, float], float], ground: float) -> list[WalledCut]:
        """The parts of a level's plan ``region`` that group ``gid``'s walls
        bound, one cut each (its refs the slicer's to give): ``floor`` the
        level's height at a point, ``ground`` the pad's own over it."""
        zeros = self._members(groups, gid)
        ob = self.law.tables.structures.tunnel.object
        out = []
        for part in polygon_parts_with_area(region, 0.25):
            solid = Polygon(part.exterior)
            objs = [o for o in self.near.at(solid.buffer(2.0 * float(
                ob.wall_face_max_thickness_m))) if str(o.id) in zeros]
            if not objs:
                continue
            got = cut_faces(self.airport, solid, objs, self.cache, self.law, floor,
                            ground=lambda x, y: ground, zeros=zeros,
                            least_m=float(ob.wall_sample_m), bare_m=_bare_m(self.law))
            out += [c for c, _n in _cut(self.law, "", "", "", *got) if c is not None]
        return out


def on_walls(region, cuts: _t.Sequence[WalledCut], least_m: float):
    """The plan ``region`` with its outline on LOW along every walled stretch
    of ``cuts`` (:meth:`LevelWalls.read` of it): up to a wall it stopped short
    of, back from one it ran past.  Two walls that end within ``least_m`` of
    each other along it (the stations' step) meet there."""
    from ..geom.valid_area import valid_area
    for c in cuts:
        was, ring = valid_area(Polygon(c.outline)), LineString([*c.outline, c.outline[0]])
        holes = valid_area(was.difference(region))
        faces = sorted(c.faces, key=lambda f: f.t0)
        at = [(float(ring.project(Point(q))), q) for q in c.outline]
        pts: list = []
        for f, g in zip(faces, [*faces[1:], faces[0]], strict=True):
            pts += f.low
            gap = (g.t0 - f.t1) % ring.length
            if f.closed or (len(faces) > 1 and (gap <= least_m or (g.t0 - f.t0) % ring.length
                                                < (f.t1 - f.t0) % ring.length)):
                continue
            pts += [ring.interpolate(f.t1).coords[0],
                    *(q for d, q in sorted(((t - f.t1) % ring.length, q) for t, q in at)
                      if 0.0 < d < gap),
                    ring.interpolate(g.t0).coords[0]]
        now = valid_area(valid_area(Polygon(pts)).difference(holes))
        region = valid_area(unary_union([valid_area(region.difference(was)), now]))
    return region


def walled_cuts(airport, objects, cache, law, tunnels, floors, decks
                ) -> tuple[tuple[WalledCut, ...], list[str]]:
    """``(the cuts with faces, one note each)`` (module doc)."""
    if not objects or cache is None or getattr(airport, "dem", None) is None:
        return (), []
    near = Near(objects)
    refused: list[str] = []
    got = _object_floor_cuts(airport, near, cache, law, floors, refused) \
        + _tunnel_cuts(airport, near, cache, law, tunnels, decks)
    return tuple(c for c, _n in got if c), [f"{c.id}: {n}" if c else n for c, n in got] + refused

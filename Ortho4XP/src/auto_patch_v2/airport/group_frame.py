"""ONE HEIGHT FRAME FOR EVERY GROUP (architecture review
``docs/specs/beta12-seating-arch-review-20261208.md`` §4 I1/I2; owner
RULINGS 2026-12-08c).

A placement row's authored ``y`` is a height over ITS OWN anchor: X-Plane
stands the row's ``y = 0`` at ``P = anchor_z + agl_m`` (``anchor_z`` the
ground under the row's anchor point, ``agl_m`` its authored lift; a
converted ``OBJECT_MSL`` row is read on the ground at its anchor with its
own zero lifted, ``Member.zero_y``, so the same ``P`` holds for the frame
the partition read it in).  Rows on one anchor point -- an ANCHOR FAMILY,
the partition's ``Unit`` -- share ``P`` and are exact to each other; rows
of two families are related only through the two grounds.

THE FRAME of a group is the family holding most of its part area (its
REFERENCE, ``P_ref``).  Every height the group record reads -- the water
and underside cells, its levels, door line, contacts -- is ``W - P_ref``
with ``W = P + y`` the height the cell stands at when every row sits where
X-Plane puts it: one frame, never a row's file ``y`` (I1).  A group's seat
is then ONE DISPLACEMENT ``dz = z0 - P_ref`` (I2): every row ``u`` of the
group stands its ``y = 0`` at ``P_u + dz`` -- rigid by construction, the
same on both sides of a tile edge.

``P`` is read from ``Unit.anchor_z`` where the plan carries it, else the
DEM at the unit's anchor (the reader's own ``anchor_z`` is that DEM read:
measured KMCI 42 / LDSP 6 units, within 0.5 mm of the plan's).

A SELF-PLACED family (:func:`self_placed`; review §3's pack facts, owner
RULINGS 2026-12-08c (1)) is one X-Plane already stands right on our
ground: ONE row on its anchor point, not an ``OBJECT_MSL`` conversion,
its anchor on its own geometry and its lowest geometry at its ground
line (``y`` within the ground bar of ``-agl_m``).  An object of such
families with no floor of its own (aircraft, vehicles, stairs on their
wheels or feet) is left on the ground as authored, whatever pavement it
stands on (lane lb12r2d: KMCI's 772 at 12.9 m off the routed apron took
a fuselage door line and sank 5.45 m).

THE STEPS INSIDE A GROUP (owner RULINGS 2026-12-17a as amended 20:38Z;
spec ``group-relative-heights-architecture-20261217.md`` Addendum A;
owner 2026-12-17T22:02Z; :func:`frames_of`): inside a group the heights
are the PACK'S -- our ground never sets one.  A family's rows stand at
their own authored lift over their NODE's declared ground (an anchor
family, or the group's ``OBJECT_MSL`` rows together at their MSL
differences), and the step between two nodes' grounds is chosen once
(``airport/group_blocks``) from the levels the FILES offer: the same road,
the same apron (a split frame's ``{0, D}``), an airside block's ground
line on a landside block's main upper floor.  The ground only PICKS
between those levels, and only on a credible lidar DEM
(``law.inset_class.lidar_credible``, :func:`_credible_dem`); elsewhere
the files choose.  The frame's zero is the ROOT's (its lowest node that reaches
the ground, never one on piers): ``P_ref`` is the root part's ``P``, and
the group then moves by one displacement.

Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import collections
import dataclasses as _dc
import typing as _t

import numpy as np

__all__ = ["pid_p", "self_placed", "member_zeros", "GroupFrames", "frames_of",
           "cluster_lifts", "step_lines"]


def _dem_at(airport: _t.Any, lat: float, lon: float) -> "float | None":
    dem = getattr(airport, "dem", None)
    if dem is None:
        return None
    x, y = airport.frame.transformers()[0](float(lon), float(lat))
    try:
        z = dem.z(float(x), float(y))
    except Exception:
        return None
    return None if z is None or z != z else float(z)


def _unit_p(airport: _t.Any, units: "_t.Sequence[_t.Any] | None" = None) -> list[float]:
    """``P`` per unit of the partition (or of ``units``), in their order
    (module doc); ``agl_m`` alone where neither anchor_z nor the DEM reads."""
    if units is None:
        units = getattr(getattr(airport, "partition", None), "units", ()) or ()
    out = []
    for u in units:
        az = getattr(u, "anchor_z", None)
        if az is None and airport is not None:
            az = _dem_at(airport, u.anchor[0], u.anchor[1])
        out.append(float(az or 0.0) + float(getattr(u, "agl_m", 0.0) or 0.0))
    return out


def pid_p(airport: _t.Any, units: "_t.Sequence[_t.Any] | None" = None
          ) -> tuple[dict[int, float], dict[int, int]]:
    """``(pid -> P, pid -> unit index)`` of every part (module doc)."""
    if units is None:
        units = getattr(getattr(airport, "partition", None), "units", ()) or ()
    ps = _unit_p(airport, units)
    p_of: dict[int, float] = {}
    u_of: dict[int, int] = {}
    for ui, u in enumerate(units):
        for m in u.members:
            for p in m.parts:
                p_of[int(p.pid)] = ps[ui]
                u_of[int(p.pid)] = ui
    return p_of, u_of


def _reference_part(pids: _t.Iterable[int], area: _t.Mapping[int, float],
                    u_of: _t.Mapping[int, int]) -> "int | None":
    """A part of the family holding most of ``pids``' part area (ties: the
    lowest unit index): that family's first part; ``None`` with no part
    placed."""
    by: collections.Counter = collections.Counter()
    first: dict[int, int] = {}
    for q in pids:
        q = int(q)
        if q in u_of:
            by[u_of[q]] += max(float(area.get(q, 0.0)), 1e-6)
            first.setdefault(u_of[q], q)
    if not by:
        return None
    top = max(by.values())
    return first[min(k for k, v in by.items() if v == top)]


def member_zeros(units: _t.Sequence[_t.Any]) -> dict[int, tuple[float, float, bool]]:
    """``pid -> (its unit's agl_m, its member's zero_y, floor_zero)``."""
    out: dict[int, tuple[float, float, bool]] = {}
    for u in units:
        agl = float(getattr(u, "agl_m", 0.0) or 0.0)
        for m in u.members:
            z = (agl, float(getattr(m, "zero_y", 0.0) or 0.0),
                 bool(getattr(m, "floor_zero", False)))
            for p in m.parts:
                out[int(p.pid)] = z
    return out




def _msl_of(airport: _t.Any) -> dict[str, float]:
    """``member id -> MSL height of its origin`` of every ``OBJECT_MSL`` row."""
    return {str(o.id): float(o.y_offset_m) for o in getattr(airport, "dsf_objects", ()) or ()
            if getattr(o, "kind", "") == "OBJECT_MSL"}


def _rows(qs: _t.Sequence[int], where: _t.Mapping[int, tuple], area: _t.Mapping[int, float],
          msl: _t.Mapping[str, float], gid: "int | None") -> tuple[dict, dict, dict]:
    """``(node -> rows, pid -> node, pid -> zero)`` of one group's parts
    (``group_blocks.nodes_of``'s rows): a part's NODE is its anchor family,
    or the group's ``OBJECT_MSL`` rows together; its ZERO the height its
    member's zero stands over its node's declared ground (an AGL row: its
    ``agl_m`` plus ``zero_y``; an MSL row: its origin over the origin of the
    node's largest row, plus ``zero_y``)."""
    big: dict[str, float] = collections.defaultdict(float)
    for q in qs:
        ui, m, _p, _agl = where[q]
        if str(m.id) in msl:
            big[str(m.id)] += float(area.get(q, 0.0))
    msl0 = msl[max(big, key=lambda i: (big[i], i))] if big else 0.0
    rows: dict = collections.defaultdict(list)
    node: dict[int, tuple] = {}
    zero: dict[int, float] = {}
    for q in sorted(qs):
        ui, m, p, agl = where[q]
        zy = float(getattr(m, "zero_y", 0.0) or 0.0)
        if str(m.id) in msl:
            k, z = ("msl", -1 if gid is None else int(gid)), msl[str(m.id)] - msl0 + zy
        else:
            k, z = ("unit", int(ui)), agl + zy
        node[q], zero[q] = k, z
        rows[k].append(((m, p), z, float(area.get(q, 0.0)),
                        z if bool(getattr(m, "floor_zero", False)) else None))
    return rows, node, zero


def _group_lifts(qs: _t.Sequence[int], rows: _t.Mapping, node: _t.Mapping[int, tuple],
                 zero: _t.Mapping[int, float], area: _t.Mapping[int, float],
                 where: _t.Mapping[int, tuple], found: "tuple | None", r: _t.Any,
                 never: "frozenset[int]" = frozenset(),
                 land: "_t.Mapping | None" = None,
                 walls: frozenset = frozenset()) -> tuple[dict[int, float], int, _t.Any]:
    """``(pid -> lift, root part, _Choice)`` of one group: every part's member
    zero at its node's step plus its own zero, less the root part's
    (``group_blocks.choose``; ``found`` its ``(nodes, touches, contents)``,
    ``None`` with no geometry read: every node on one ground; ``never``
    the part ids no root may hold, :func:`_never_root`; ``walls`` the nodes
    made only of walls, :func:`_wall_nodes`)."""
    from . import group_blocks as _gb
    if found is None:
        found = ({k: _gb.Node(k, sum(a for _h, _z, a, _d in v)) for k, v in rows.items()},
                 set(), {})
    if land:
        found = ({k: _dc.replace(n, land=land.get(k)) for k, n in found[0].items()},
                 *found[1:])
    ch = _gb.choose(*found, r, never_root=_never_root(qs, node, area, never) | walls)
    # the root part: the root node's FIRST part.  THE FRAME'S FLOOR is the
    # root node's GROUND plus its floor datum (:func:`_over`): every row
    # keeps its own authored lift over it, so a buried or raised root family
    # (an AGL wall, a sunk tunnel) or a converted MSL row's zero_y never
    # moves the rest of the group
    rp = next(q for q in qs if node.get(q) == ch.root)
    base = ch.offset[ch.root] + _over(qs, node, area, where, ch.root)
    return ({q: ch.offset[node[q]] + zero[q] - base for q in qs if q in node}, rp, ch)


def _root_agl(rp: int, node: _t.Mapping[int, tuple], where: _t.Mapping[int, tuple]) -> float:
    """The authored lift of the root part's family (``0.0`` for the MSL node,
    whose zeros are origins over its largest row)."""
    return float(where[rp][3]) if node[rp][0] == "unit" else 0.0


def _over(qs: _t.Sequence[int], node: _t.Mapping[int, tuple], area: _t.Mapping[int, float],
          where: _t.Mapping[int, tuple], root: _t.Hashable) -> float:
    """THE FRAME'S ZERO OVER THE ROOT NODE'S GROUND (``GroupFrames.over``,
    read by ``airport/author_ground``): the floor datum of the root node's
    largest part (its member's ``zero_y`` where that is a floor zero, else
    0; the flat frame's ``reference_lift`` less the reference's ``agl_m``)."""
    q = max((q for q in qs if node.get(q) == root), key=lambda q: (area.get(q, 0.0), -q))
    m = where[q][1]
    return float(getattr(m, "zero_y", 0.0) or 0.0) if bool(getattr(m, "floor_zero", False)) else 0.0


def _never_root(qs: _t.Sequence[int], node: _t.Mapping[int, tuple],
                area: _t.Mapping[int, float], never: "frozenset[int]") -> frozenset:
    """The nodes most of whose part area the line reader flags as guideway
    members or LINE NODES (RULINGS 2026-12-17a AMENDED (7): never a root;
    ``never`` from :func:`_line_members`).  The ONE switch point."""
    if not never:
        return frozenset()
    tot: collections.Counter = collections.Counter()
    on: collections.Counter = collections.Counter()
    for q in qs:
        if q in node:
            tot[node[q]] += float(area.get(q, 0.0))
            on[node[q]] += float(area.get(q, 0.0)) if q in never else 0.0
    return frozenset(k for k, a in tot.items() if on[k] > 0.5 * a)


def _wall_nodes(airport: _t.Any, service: _t.Any,
                node_of: _t.Mapping[int, _t.Mapping[int, tuple]],
                where: _t.Mapping[int, tuple]) -> dict[int, frozenset]:
    """gid -> its nodes made only of RETAINING WALLS, where the group
    (``node_of``: gid -> pid -> node) has another node: a wall holds the
    ground beside a building, so its zero is never the group's.  Such a
    node's every part ``[placement] chain_min_height_m`` tall that is no
    line is a wall that retains its height (``wall_class.retaining_parts``);
    its railing (a line) and its cap sheet (flat) ride it."""
    from .free_line import free_law
    from .wall_class import retaining_parts
    many = {g: n for g, n in node_of.items() if len(set(n.values())) > 1}
    if service is None or not many:
        return {}
    units = airport.partition.units
    walls = retaining_parts(airport, service, [units[i] for i in sorted(
        {where[q][0] for n in many.values() for q in n})])
    tall_m = free_law().walled_m
    out = {}
    for g, n in many.items():
        tall = {q for q in n if not getattr(where[q][2], "line", False)
                and float(getattr(where[q][2], "height_m", 0.0) or 0.0) >= tall_m}
        got = {n[q] for q in tall & walls} - {n[q] for q in tall - walls}
        if got and got != set(n.values()):
            out[g] = frozenset(got)
    return out


def _line_members(airport: _t.Any) -> frozenset[int]:
    """The part ids of every guideway span and LINE NODE stamped on the
    airport's partition (``pier_line.guideway_members``, lane lguideway3,
    spec ``guideway-misses-spec-20261217`` rule I)."""
    from .pier_line import guideway_members
    return guideway_members(getattr(airport, "partition", None))


def _credible_dem(airport: _t.Any, law: _t.Any) -> "_t.Callable | None":
    """``dem(e, n) -> MSL`` for THE GROUND'S PICK (``group_blocks``) where
    the airport's DEM is credible lidar (``law.inset_class.lidar_credible``),
    else ``None``: the files choose."""
    dem = getattr(airport, "dem", None)
    if law is None or dem is None:
        return None
    from ..law.inset_class import lidar_credible
    if not lidar_credible(airport, law):
        return None
    many = getattr(dem, "z_many", None)
    if callable(many):
        return lambda e, n: np.asarray(many(np.asarray(e, float), np.asarray(n, float)), float)
    return lambda e, n: np.array([dem.z(float(x), float(y)) for x, y in zip(e, n, strict=True)])


def _geometry(airport: _t.Any, law: _t.Any) -> "_t.Callable | None":
    """``(member, part) -> placed triangles`` (``unit_underside._Placer``)."""
    if law is None or getattr(airport, "frame", None) is None:
        return None
    from . import frame_entry as _fe
    from .obj8 import ResourceCache
    from .unit_underside import _law, _Placer
    ny, band, _s, _w = _law(law)
    placer = _Placer(ResourceCache(law.tables.structures.basin.min_solid_thickness_m,
                                   _fe.quantum(law)), airport.frame.entry(), ny, band)

    def geometry(h):
        got = placer.placed(*h)
        return None if got is None else got[0]
    return geometry


def _plan(airport: _t.Any) -> "tuple[_t.Callable | None, _t.Callable | None]":
    """``(outline(member, part), near(e, n))``: a part's plan in the frame
    and the airside test (``group_perimeter.airside_near``), or ``None``."""
    if not getattr(getattr(airport, "frame", None), "crs", None):
        return None, None
    import shapely

    from .group_blocks import AIRSIDE_REACH_M
    from .group_perimeter import airside_near
    from .unit_perimeter import projector
    to_xy = projector(airport.frame)[0]

    def outline(h):
        polys = []
        for ring in getattr(h[1], "rings", ()) or ():
            a = np.asarray(ring, dtype=float)
            if len(a) >= 3:
                g = shapely.Polygon(np.column_stack(to_xy(a[:, 1], a[:, 0])))
                polys.append(g if g.is_valid else g.buffer(0.0))
        return shapely.union_all(polys) if polys else None
    try:
        near = airside_near(airport, AIRSIDE_REACH_M)
    except Exception:
        near = None
    return outline, near


def self_placed(units: _t.Sequence[_t.Any], box: _t.Mapping[int, tuple],
                to_xy: _t.Callable, *, reach_m: float, bar_m: float) -> frozenset:
    """The indices of the SELF-PLACED units (module doc): one row, no
    ``zero_y``, the anchor within ``reach_m`` of its parts' plan boxes
    (``box``: pid -> ``(e0, n0, e1, n1)`` in the frame of ``to_xy(lon,
    lat)``) and the lowest solid part's ``base_y`` within ``bar_m`` of
    ``-agl_m``."""
    out = set()
    for ui, u in enumerate(units):
        if len(u.members) != 1:
            continue
        m = u.members[0]
        parts = list(m.parts)
        if not parts or float(getattr(m, "zero_y", 0.0) or 0.0) != 0.0:
            continue
        solid = [p for p in parts if not getattr(p, "line", False)] or parts
        low = min(float(p.base_y) for p in solid)
        if abs(low + float(getattr(u, "agl_m", 0.0) or 0.0)) > bar_m:
            continue
        bs = [box[int(p.pid)] for p in parts if int(p.pid) in box]
        if not bs:
            continue
        x, y = (float(np.ravel(v)[0]) for v in to_xy(np.array([float(u.anchor[1])]),
                                                    np.array([float(u.anchor[0])])))
        gap = min(max(b[0] - x, 0.0, x - b[2]) ** 2 + max(b[1] - y, 0.0, y - b[3]) ** 2
                  for b in bs) ** 0.5
        if gap <= reach_m:
            out.add(ui)
    return frozenset(out)


@_dc.dataclass(frozen=True)
class GroupFrames:
    """THE FRAME OF EVERY GROUP, read ONCE (spec
    ``group-relative-heights-architecture-20261217.md`` §5): ``lift`` (pid
    -> the move of the part's ``y`` over its member's ``zero_y`` into its
    group's frame), ``ref`` (gid -> ``P_ref``, the ROOT part's ``P``),
    ``gid`` (pid -> its seat group), ``steps`` (``(gid, node)`` -> ``(step,
    rule, the ground's pick or None)`` of every node placed off the root's
    ground, picked by the ground or listed undecided,
    ``group_blocks.choose``), ``root`` (gid -> root part),
    ``over`` (gid -> the frame's zero over the root's declared ground: the
    pack author's ground, ``airport/author_ground``) and ``msl`` (pid ->
    the MSL height of its member's origin, an ``OBJECT_MSL`` row's, for a
    cluster outside every group).  The rows (``group_record``) and the cluster maps
    (``unit_underside``) read this one record, so a family's map stands
    where its rows do."""

    lift: _t.Mapping[int, float]
    ref: _t.Mapping[int, float]
    gid: _t.Mapping[int, int]
    steps: _t.Mapping[tuple, tuple]
    root: _t.Mapping[int, int] = _dc.field(default_factory=dict)
    over: _t.Mapping[int, float] = _dc.field(default_factory=dict)
    msl: _t.Mapping[int, float] = _dc.field(default_factory=dict)
    #: pid -> its BLOCK, the node it stands in (``unit:<i>`` an anchor
    #: family, ``msl:<gid>`` the group's MSL rows; review
    #: group-integrity-architecture-review-20261218 §4.1/§4.2)
    block: _t.Mapping[int, str] = _dc.field(default_factory=dict)
    #: ``(gid, block)`` -> ``(rule, excess)``: who placed the node
    #: (``group_blocks.choose``: ``root``, a files' rule, ``/ground``,
    #: ``authored``, ``authored/bound``) and its offset less its authored
    #: relation to the root (m; ``None`` unread)
    provenance: _t.Mapping[tuple, tuple] = _dc.field(default_factory=dict)

    def base(self, q: int, p_of: _t.Mapping[int, float]) -> float:
        """The height the zero of part ``q``'s member stands at: its
        group's ``P_ref`` plus its lift, else (no group) its own ``P``."""
        g = self.gid.get(q)
        if g is None or g not in self.ref:
            return float(p_of[q])
        return float(self.ref[g]) + float(self.lift.get(q, 0.0))


def _by_group(groups: _t.Mapping[int, int]) -> dict[int, list[int]]:
    out: dict[int, list[int]] = collections.defaultdict(list)
    for q, g in groups.items():
        out[int(g)].append(int(q))
    return out


def frames_of(airport: _t.Any, law: _t.Any,
              groups: "_t.Mapping[int, int] | None" = None,
              geometry: "_t.Callable | None" = None,
              service: _t.Any = None) -> GroupFrames:
    """:class:`GroupFrames` of ``airport``'s seat groups
    (``group_routing.seat_groups``, or ``groups``: pid -> gid); the steps
    between a group's nodes read on ``geometry(member, part)`` (placed
    triangles; default: the pack's files through ``unit_underside``);
    ``service`` the wall classifier's ``[service]`` rules (the caller's:
    ``airport`` reads no ``classify``), without which no node is read as
    walls (:func:`_wall_nodes`)."""
    from . import group_blocks as _gb
    part = getattr(airport, "partition", None)
    units = getattr(part, "units", ()) or ()
    if groups is None:
        from .group_routing import seat_groups
        groups = seat_groups(airport, law)[0]
    p_of, _u_of = pid_p(airport, units)
    area = {int(p.pid): float(p.area_m2) for u in units for m in u.members for p in m.parts}
    where = {int(p.pid): (ui, m, p, float(getattr(u, "agl_m", 0.0) or 0.0))
             for ui, u in enumerate(units) for m in u.members for p in m.parts}
    msl = _msl_of(airport)
    r = _gb.rules_of(law)
    geometry = geometry if geometry is not None else _geometry(airport, law)
    outline, near = _plan(airport) if geometry is not None else (None, None)
    dem = _credible_dem(airport, law) if geometry is not None else None
    # owner RULINGS 2026-12-18a B5 (12-17a (7)): a bridge row is never a root
    from .structure_rows import bridge_pids
    never = _line_members(airport) | bridge_pids(airport)
    lift: dict[int, float] = {}
    ref, root, over, steps = {}, {}, {}, {}
    block: dict[int, str] = {}
    prov: dict[tuple, tuple] = {}
    held = {g: [q for q in v if q in where] for g, v in sorted(_by_group(groups).items())}
    read = {g: _rows(qs, where, area, msl, g) for g, qs in held.items() if qs}
    walls = _wall_nodes(airport, service, {g: n for g, (_r, n, _z) in read.items()}, where)
    for g, (rows, node, z) in read.items():
        qs = held[g]
        found = (_gb.nodes_of(rows, geometry, near, outline, r, dem)
                 if len(rows) > 1 and geometry is not None else None)
        lf, rp, ch = _group_lifts(qs, rows, node, z, area, where, found, r, never,
                                  _lands(qs, node, where, p_of, msl, area),
                                  walls.get(g, frozenset()))
        lift.update(lf)
        ref[g], root[g] = p_of[rp] - _root_agl(rp, node, where), rp
        over[g] = _over(qs, node, area, where, ch.root)
        steps.update({(g, k): (ch.offset[k], ch.rule[k], ch.picks.get(k)) for k in ch.offset
                      if ch.rule.get(k) == "none" or ch.rule.get(k, "").startswith("authored")
                      or abs(ch.offset[k]) > 1e-6 or k in ch.picks})
        block.update({q: f"{node[q][0]}:{node[q][1]}" for q in qs if q in node})
        prov.update({(g, f"{k[0]}:{k[1]}"): (ch.rule.get(k, "none"), ch.excess.get(k))
                     for k in ch.offset})
    return GroupFrames(lift, ref, {int(q): int(g) for q, g in groups.items()}, steps,
                       root, over, {q: msl[str(w[1].id)] for q, w in where.items()
                                    if str(w[1].id) in msl}, block, prov)


def _lands(qs: _t.Sequence[int], node: _t.Mapping[int, tuple], where: _t.Mapping[int, tuple],
           p_of: _t.Mapping[int, float], msl: _t.Mapping[str, float],
           area: _t.Mapping[int, float]) -> dict:
    """node -> its DECLARED GROUND in MSL where the pack lands it
    (``group_blocks.Node.land``): an anchor family's ``P - agl_m`` (its
    ``anchor_z``), the MSL node's largest row's origin (:func:`_rows`' ``msl0``)."""
    out: dict = {}
    big: dict = collections.defaultdict(lambda: collections.defaultdict(float))
    for q in qs:
        k = node.get(q)
        if k is None:
            continue
        _ui, m, _p, agl = where[q]
        if k[0] == "msl":
            big[k][str(m.id)] += float(area.get(q, 0.0))
        elif q in p_of:
            out.setdefault(k, float(p_of[q]) - float(agl))
    for k, by in big.items():
        out[k] = float(msl[max(by, key=lambda i: (by[i], i))])
    return out


def step_lines(icao: str, frames: "GroupFrames | None") -> list[str]:
    """The build log's lines on the group steps (RULINGS 2026-12-17a (2)
    as amended: every pair the files decided, with its rule; every pair
    the ground picked or was asked to, with the files' step, its want and
    margin; every pair nothing decided, LISTED), one per group with any."""
    if frames is None:
        return []
    by: dict[int, list] = collections.defaultdict(list)
    for (g, k), (s, rule, pick) in sorted(frames.steps.items(), key=str):
        why = ("" if pick is None else
               f" (files {pick[0]:+.2f} want {pick[2]:+.2f} margin {pick[3]:.2f})")
        by[g].append(f"{k[0]} {k[1]} {rule} {s:+.2f}{why}")
    return [f"[{icao}] [groups] g{g} root pid {frames.root.get(g)}: steps "
            + "; ".join(v[:12]) + (f" (+{len(v) - 12} more)" if len(v) > 12 else "")
            for g, v in sorted(by.items())]


def cluster_lifts(qs: _t.Sequence[int], area: _t.Mapping[int, float],
                  p_of: _t.Mapping[int, float], u_of: _t.Mapping[int, int],
                  zeros: _t.Mapping[int, tuple[float, float, bool]],
                  frames: "GroupFrames | None") -> tuple[float, dict[int, float], "int | None"]:
    """``(zero, pid -> lift, reference part)`` of one cluster's map (spec §5):
    the map is read in its reference part's group frame, its zero the height
    that part's member zero stands at (:meth:`GroupFrames.base`), every part
    moved by its own base less that zero -- so ``zero - P_ref`` plus a
    part's in-map lift is its row's lift, the frame the rows are written in.
    A cluster whose reference stands in no group keeps its parts on one
    ground, the reference's (:func:`_own_zeros`)."""
    r = _reference_part(qs, area, u_of)
    if r is None:
        return 0.0, {}, None
    if frames is None or r not in frames.gid:
        z = _own_zeros([int(q) for q in qs if int(q) in u_of], area, zeros,
                       getattr(frames, "msl", None) or {})
        return float(p_of[r]), {q: z[q] - z[r] for q in z}, r
    zero = frames.base(r, p_of)
    return zero, {int(q): frames.base(int(q), p_of) - zero for q in qs if int(q) in p_of}, r


def _own_zeros(qs: _t.Sequence[int], area: _t.Mapping[int, float],
               zeros: _t.Mapping[int, tuple[float, float, bool]],
               msl: _t.Mapping[int, float]) -> dict[int, float]:
    """``pid -> its member zero over its node's declared ground`` (:func:`_rows`'
    zero) of parts outside every group: ``agl_m`` plus ``zero_y``; an MSL
    row's origin over the origin of the cluster's largest MSL row, plus
    ``zero_y``."""
    ms = [q for q in qs if q in msl]
    m0 = msl[max(ms, key=lambda q: (area.get(q, 0.0), -q))] if ms else 0.0
    out = {}
    for q in qs:
        agl, zy, _fl = zeros.get(q, (0.0, 0.0, False))
        out[q] = (float(msl[q]) - m0 if q in msl else float(agl)) + float(zy)
    return out

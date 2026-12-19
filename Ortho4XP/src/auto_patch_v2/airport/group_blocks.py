"""THE FILES CHOOSE THE STEP BETWEEN THE NODES OF A GROUP (owner RULINGS
2026-12-17a as AMENDED 20:38Z; spec
``docs/specs/group-relative-heights-architecture-20261217.md`` Addendum A).

A seat group is a rigid assembly of NODES: an anchor family (the
partition's ``Unit``: its rows are exact to each other) or the group's
``OBJECT_MSL`` rows (exact to each other by their MSL heights).  Every node
carries its own heights ``h`` over its DECLARED GROUND: an AGL row's
``y = 0`` stands ``agl_m`` over it, an MSL node's ground is the origin of
its largest row.  Between two nodes the step is chosen ONCE, from the
models' own levels: the FILES offer the candidate steps (0, the same
ground, or the levels below), and the ground only PICKS between them, where
the elevation data is credible lidar (owner 2026-12-17T22:02Z, RULINGS
2026-12-17a AMENDED (2')): see THE GROUND'S PICK.  Elsewhere the files
choose, so a coarse DEM, or none, gives the files' steps.

THE CLASS of a node (:func:`_kind`), read on its own geometry:

* ``split``: a frame the airside-floor reader re-zeroed (``floor_zero``,
  spec 2120-F R1): its road at its ground and its apron at its floor ``D``;
* ``elevated``: no more than ``[bridge] deck_pier_footprint_max`` of its
  plan cells have their lowest surface within a storey
  (``[building_pad] low_level_min_step_m``) of its ground -- it stands on
  piers or over other things and reaches no ground of its own (amendment
  (7): never a root);
* else by its PLAN EDGE: ``airside`` when more than
  :data:`AIRSIDE_EDGE_MIN` of its outline's boundary lies within
  :data:`AIRSIDE_REACH_M` of the routed airside pavement
  (``group_perimeter.airside_near``: a concourse ringed by apron),
  ``landside`` else (a terminal, garage or curb building with the road on
  its other faces; a flat pack's terminal is one).

THE STEP (:func:`choose`; ``s`` lifts the child's ground over the
parent's), in this order of trust:

1. ``road``: two touching nodes with a road level (landside, split)
   stand on the same ground, 0;
2. ``apron``: two touching nodes with an apron level (airside, split)
   stand on the same apron; next to a split frame, the candidate of
   ``{0, D}`` nearest to where the child's own airside level (its lowest
   level lying mostly near the apron: a wall's top) meets the split's
   floor;
3. ``contact``: the group's road (its largest landside component) and
   its apron components (ONE apron per group) -- the airside ground line
   on the MAIN UPPER FLOOR of the landside nodes the airside ones touch:
   the level of most horizontal face a storey or more over their ground
   line with a level a storey over it (a floor, never the roof), pooled;
   no such floor: 0, listed;
4. ``contents`` / ``elevated``: an elevated node lying inside a grounded
   node's plan stands with it; the rest join their elevated neighbours and
   stand on the ground of the class most of their touches meet
   (landside, else airside or split);
5. ``authored``: nothing decides (no touch, no level): the node keeps the
   relation the PACK gives it when X-Plane draws it unaided -- its own
   declared ground (``Node.land``) against the root's -- moved with the
   group and LISTED in the log; never step 0 on the root's ground (review
   ``group-integrity-architecture-review-20261218`` §4.2 (4), owner call 1
   as recommended).  ``none`` (0, listed) only where a node's ground is
   unread.

A level the files DECIDE holds, and the ground is shaped to it (owner
2026-12-18T07:01Z, RULINGS 2026-12-18b (2): "hold and cut"), within THE
STOREY BOUND (RULINGS 2026-12-07a (2); owner call 6, 12-18b (6)): a node
whose step stands it more than one storey (``low_level_min_step_m``) off
its authored relation to the root, with no second witness (the ground's
pick: ``/ground``, or the files' step the ground confirmed: ``/agree``),
refuses that step and takes its authored relation: ``authored/bound``,
listed.  MEASURED KPHX T4 (capture lkphxlvl, replay lgroupint A_KPHX): the
concourses' +6.75 (contact/apron) stands within 2.9 m of their authored
relation and holds; the corridors' ``contents`` / ``elevated`` step 0 stood
them 4.4-6.0 m under it (7.5-9.4 m under their landing) and is refused.
Every node's offset less its authored relation is published
(``_Choice.excess``) for the products gate.

THE GROUND'S PICK (:func:`_pick`).  A step with more than one candidate
(next to a split frame ``{0, D}``; the contact ``{0, upper floor}``) is
picked by the ground only where the caller handed the nodes their ground
samples (``Node.own_z`` / ``apron_z``: the caller samples only a credible
lidar DEM): ``want`` = the ground under the child's own cells less the
ground under the parent's (an airside node reads the apron at its airside
contacts, the design surface's ground), and the candidate nearest ``want``
wins when it beats the runner-up by ``[building_pad] group_step_margin_m``
AND lies itself within that margin of ``want`` (review §4.2 (3): a pick
needs a NEAR candidate, not merely a nearer one: ``/far`` else); otherwise
the files' choice stands.  The contact is ONE pick for
the group's whole apron (every airside node pooled: one apron, one level).

THE ROOT (amendment (7)): the group's lowest node that reaches the ground,
ties to an AGL node over MSL rows, then the most grounded share, then the
most part area; with no grounded node, the node of most part
area.  Nothing here names a pack, an object or an airport."""
from __future__ import annotations

import collections
import dataclasses as _dc
import typing as _t

import numpy as np

__all__ = ["Node", "rules_of", "choose", "nodes_of", "WITNESSED"]

#: the rule suffixes that carry a second witness (THE STOREY BOUND)
WITNESSED = ("/ground", "/agree")

#: at most this many ground samples per node (a deterministic stride)
SAMPLES_MAX = 4000

#: the levels' bin (m): ``underside_levels.LEVEL_DZ``
LEVEL_DZ = 0.25
#: a face is HORIZONTAL when its unit normal's vertical part is at least this
HORIZONTAL_NY = 0.97
#: a ground line with at most this share of its face near the airside meets
#: no apron (``landside``); MEASURED by lane lgroupheights2 on every
#: several-node group of its nine replay airports (KPHX T4 central 0.00)
AIRSIDE_EDGE_MIN = 0.5
#: the airside reach of a face (m): the Addendum's 1 m
AIRSIDE_REACH_M = 1.0


@_dc.dataclass(frozen=True)
class Node:
    """One node of a group (module doc): ``levels`` (``h`` bin -> horizontal
    face area), ``near`` (bin -> that area within reach of the airside),
    ``grounded`` (the share of its plan cells whose lowest surface is
    within a storey of its ground; ``None`` with no geometry read),
    ``split`` (``D`` of a floor-zero frame, else ``None``), ``area`` (its
    parts' area), ``outline`` (its plan, a shapely geometry, or ``None``)
    ``edge`` (the share of that plan's boundary within
    :data:`AIRSIDE_REACH_M` of the routed airside pavement) and ``cover``
    (level -> the share of its face under a surface a storey or more over
    it: a floor under a roof); ``own_z`` the ground (MSL) under its plan
    cells that reach its ground and ``apron_z`` the ground at its airside
    contacts, both empty unless the caller sampled a credible DEM."""

    key: _t.Hashable
    area: float
    levels: _t.Mapping[float, float] = _dc.field(default_factory=dict)
    near: _t.Mapping[float, float] = _dc.field(default_factory=dict)
    grounded: "float | None" = None
    split: "float | None" = None
    outline: _t.Any = None
    edge: float = 0.0
    cover: _t.Mapping[float, float] = _dc.field(default_factory=dict)
    own_z: tuple = ()
    apron_z: tuple = ()
    #: the node's DECLARED GROUND (MSL) where the pack lands it: an anchor
    #: family's ``anchor_z``, the MSL node's largest row's origin; ``None``
    #: unread (rule 5's ``authored`` relation)
    land: "float | None" = None


@_dc.dataclass(frozen=True)
class _Rules:
    """The law's numbers the chooser reads (:func:`rules_of`)."""

    min_m2: float = 50.0
    storey: float = 3.0
    touch_m: float = 0.5
    band: float = 0.6
    margin: float = 1.0


def rules_of(law: _t.Any) -> _Rules:
    """:class:`_Rules` from the law (module doc's keys); defaults without one."""
    if law is None:
        return _Rules()
    from ..law.tables import footprint_touch_m
    s = law.tables.structures
    bp = s.building_pad
    return _Rules(float(bp.level_min_m2), float(bp.low_level_min_step_m),
                 footprint_touch_m(law), float(s.basin.contact_band_m),
                 float(bp.group_step_margin_m))


def _ground_line(n: Node, r: _Rules) -> "float | None":
    """The node's ground line: its lowest level of at least ``min_m2``."""
    got = [h for h, a in n.levels.items() if a >= r.min_m2]
    return min(got) if got else None


def _kind(n: Node, r: _Rules) -> str:
    """The node's class (module doc)."""
    if n.split is not None:
        return "split"
    g = _ground_line(n, r)
    if g is None or g > r.storey:
        return "elevated"
    return "airside" if n.edge > AIRSIDE_EDGE_MIN else "landside"


def _apron_of(n: Node, r: _Rules) -> float:
    """The node's own airside level: its lowest level whose face lies mostly
    near the airside (a wall's top, a deck), else its ground line, else 0."""
    for h in sorted(n.levels):
        a = float(n.levels[h])
        if a > 0 and float(n.near.get(h, 0.0)) > 0.5 * a:
            return float(h)
    g = _ground_line(n, r)
    return 0.0 if g is None else float(g)


def _upper(nodes: _t.Sequence[Node], r: _Rules) -> "float | None":
    """THE MAIN UPPER FLOOR of landside nodes (module doc, rule 3), pooled:
    the level of most face a storey or more over their ground line, read
    over that ground line, with a level a storey or more over it (a floor
    under a roof, never the roof itself)."""
    pool: collections.Counter = collections.Counter()
    for n in nodes:
        g = _ground_line(n, r) or 0.0
        for h, a in n.levels.items():
            if h - g >= r.storey:
                pool[float(h)] += float(a)
    floors = sorted(h for h, a in pool.items() if a >= r.min_m2)
    got = [(pool[h], -h) for h in floors if floors[-1] - h >= r.storey]
    return -max(got)[1] if got else None


@_dc.dataclass(frozen=True)
class _Choice:
    """The files' choice for one group: ``offset`` (node -> the height of its
    ground in the group's frame, the root's ground 0), ``rule`` (node -> the
    rule that placed it, ``root`` for the root), ``root``, ``kinds`` and ``picks`` (node
    -> ``(files' step, chosen step, want, margin)`` of every step the
    ground was asked to pick, :func:`_pick`)."""

    offset: _t.Mapping[_t.Hashable, float]
    rule: _t.Mapping[_t.Hashable, str]
    root: _t.Hashable
    kinds: _t.Mapping[_t.Hashable, str]
    picks: _t.Mapping[_t.Hashable, tuple] = _dc.field(default_factory=dict)
    #: node -> its offset less its AUTHORED relation to the root (the pack's
    #: own grounds), ``None`` where a ground is unread
    excess: _t.Mapping[_t.Hashable, "float | None"] = _dc.field(default_factory=dict)

    def listed(self) -> list:
        """The nodes the files could not decide (rules ``none``,
        ``authored``, ``authored/bound``)."""
        return sorted((k for k, v in self.rule.items() if v == "none" or v.startswith("authored")),
                      key=str)


class _Comps:
    """Components of nodes with each node's ground offset in its component."""

    def __init__(self, keys: _t.Iterable[_t.Hashable]) -> None:
        self.of = {k: k for k in keys}
        self.off = {k: 0.0 for k in self.of}
        self.members = {k: [k] for k in self.of}
        self.rule: dict = {}
        self.edges: list = []
        self.picks: dict = {}

    def join(self, a: _t.Hashable, b: _t.Hashable, s: float, rule: str) -> bool:
        """Move ``b``'s component so that ``b``'s ground stands ``s`` over
        ``a``'s; ``False`` when they are one component already."""
        ca, cb = self.of[a], self.of[b]
        if ca == cb:
            return False
        shift = self.off[a] + s - self.off[b]
        for k in self.members[cb]:
            self.of[k] = ca
            self.off[k] += shift
        self.members[ca].extend(self.members.pop(cb))
        self.rule[b] = rule
        self.edges.append((a, b, rule))
        return True

    def rules_from(self, root: _t.Hashable) -> dict:
        """node -> the rule of the edge that reaches it from ``root``."""
        nb: dict = collections.defaultdict(list)
        for a, b, rule in self.edges:
            nb[a].append((b, rule))
            nb[b].append((a, rule))
        out = {root: "root"}
        todo = [root]
        while todo:
            a = todo.pop()
            for b, rule in nb[a]:
                if b not in out:
                    out[b] = rule
                    todo.append(b)
        return out


def _same(a: Node, ka: str, b: Node, kb: str, r: _Rules
          ) -> "tuple[float, str, frozenset] | None":
    """_Rules 1-2 (module doc) for a touching pair: ``(the files' step, rule,
    the candidates)``, or ``None``.  Next to a split frame the candidates
    are its ``{0, D}`` (the road, or its floor); else only 0."""
    road = {"landside", "split"}
    apron = {"airside", "split"}
    da = float(a.split) if ka == "split" else 0.0
    db = float(b.split) if kb == "split" else 0.0
    cands = frozenset({0.0, da, -db, da - db})
    if ka in road and kb in road:
        return 0.0, "road", cands
    if ka not in apron or kb not in apron:
        return None
    if "split" not in (ka, kb):
        return 0.0, "apron", cands
    want = (da if ka == "split" else _apron_of(a, r)) - (db if kb == "split" else _apron_of(b, r))
    return min(cands, key=lambda c: (abs(want - c), abs(c))), "apron", cands


def _ground_of(keys: _t.Iterable[_t.Hashable], nodes: _t.Mapping, kinds: _t.Mapping,
               c: "_Comps") -> "float | None":
    """The ground under ``keys`` (grounded nodes only), read at their
    component's zero: the median of every sample less its node's offset;
    an airside node's samples are the apron at its contacts.  ``None``
    with no sample."""
    got = []
    for k in keys:
        if kinds[k] == "elevated":
            continue
        n = nodes[k]
        z = n.apron_z if kinds[k] == "airside" and len(n.apron_z) else n.own_z
        if len(z):
            got.append(np.asarray(z, dtype=float) - c.off[k])
    return float(np.median(np.concatenate(got))) if got else None


def _pick(files: float, cands: _t.Iterable[float], want: "float | None",
          r: _Rules) -> tuple[float, "float | None"]:
    """THE GROUND'S PICK (module doc): ``(step, margin)`` -- the candidate
    nearest ``want`` when it beats the runner-up by ``r.margin``, else the
    files' step; ``margin`` ``None`` where the ground was not asked (one
    candidate, or no ground read)."""
    cs = sorted({round(float(x), 6) for x in cands} | {round(float(files), 6)})
    if want is None or len(cs) < 2:
        return files, None
    d = sorted((abs(want - x), abs(x), x) for x in cs)
    margin = d[1][0] - d[0][0]
    near = d[0][0] <= r.margin
    return (d[0][2] if margin >= r.margin and near else files), round(margin, 3)


def _decide(c: "_Comps", a: _t.Hashable, b: _t.Hashable, files: float, cands: _t.Iterable[float],
            rule: str, want: "float | None", r: _Rules) -> bool:
    """Join ``b`` over ``a`` at the files' step or the ground's pick
    (:func:`_pick`); the rule says who chose: ``rule/ground`` (the ground,
    off the files' step), ``rule/margin`` (the ground inside the margin:
    the files' step stands), else ``rule``."""
    if c.of[a] == c.of[b]:
        return False
    s, margin = _pick(files, cands, want, r)
    if margin is not None:
        far = min(abs(float(want) - float(x)) for x in {*cands, files}) > r.margin
        rule = rule + ("/ground" if s != files else "/margin" if margin < r.margin
                       else "/far" if far else "/agree")
        c.picks[b] = (files, s, round(float(want), 3), margin)
    return c.join(a, b, s, rule)


def choose(nodes: _t.Mapping[_t.Hashable, Node], touches: _t.Iterable[tuple],
           contents: _t.Mapping[_t.Hashable, _t.Hashable], r: _Rules,
           never_root: _t.Container = frozenset()) -> _Choice:
    """THE STEP between the nodes of one group and its ROOT (module doc);
    ``touches`` the touching node pairs, ``contents`` elevated node -> the
    grounded node whose plan holds it, ``never_root`` the nodes the line
    reader flags (guideway members, line nodes: 12-17a AMENDED (7)) and the
    nodes made only of retaining walls (``group_frame._wall_nodes``)."""
    keys = sorted(nodes, key=str)
    kinds = {k: _kind(nodes[k], r) for k in keys}
    pairs = sorted({tuple(sorted(p, key=str)) for p in touches if p[0] != p[1]
                    and p[0] in nodes and p[1] in nodes}, key=str)
    nb: dict = collections.defaultdict(set)
    for a, b in pairs:
        nb[a].add(b)
        nb[b].add(a)
    c = _Comps(keys)
    for a, b in pairs:                                     # rules 1-2
        got = _same(nodes[a], kinds[a], nodes[b], kinds[b], r)
        if got is not None:
            ga, gb = (_ground_of([k], nodes, kinds, c) for k in (a, b))
            want = None if ga is None or gb is None else (gb + c.off[b]) - (ga + c.off[a])
            _decide(c, a, b, got[0], got[2], got[1], want, r)
    _contact(nodes, kinds, nb, c, r)                       # rule 3
    _elevated(kinds, nb, contents, c)                      # rule 4
    root = _root(nodes, kinds, c, never_root)
    _authored(nodes, keys, root, c)                        # rule 5
    rule = c.rules_from(root)
    _bound(nodes, keys, root, c, rule, r)                  # THE STOREY BOUND
    base = c.off[root]
    lr = nodes[root].land
    excess = {k: (None if lr is None or nodes[k].land is None else
                  round(c.off[k] - base - (float(nodes[k].land) - float(lr)), 6))
              for k in keys}
    return _Choice({k: round(c.off[k] - base, 6) for k in keys}, rule, root, kinds,
                  dict(c.picks), excess)


def _authored(nodes, keys, root, c: _Comps) -> None:
    """Rule 5 (module doc): every component nothing joined to the root's
    keeps the pack's own relation -- its largest node's declared ground
    over the root's -- else (a ground unread) 0, ``none``."""
    lr = nodes[root].land
    for comp in sorted({c.of[k] for k in keys} - {c.of[root]}, key=str):
        k = max(c.members[comp], key=lambda q: (nodes[q].land is not None, nodes[q].area,
                                                str(q)))
        if lr is None or nodes[k].land is None:
            c.join(root, k, 0.0, "none")
        else:
            c.join(root, k, float(nodes[k].land) - float(lr), "authored")


def _bound(nodes, keys, root, c: _Comps, rule: dict, r: _Rules) -> None:
    """THE STOREY BOUND (module doc): a node standing more than a storey
    off its authored relation with no second witness takes that relation."""
    lr = nodes[root].land
    if lr is None:
        return
    for k in keys:
        if k == root or nodes[k].land is None or rule.get(k, "").endswith(WITNESSED):
            continue
        auth = c.off[root] + float(nodes[k].land) - float(lr)
        if abs(c.off[k] - auth) > r.storey:
            c.off[k] = auth
            rule[k] = "authored/bound"


def _contact(nodes, kinds, nb, c: _Comps, r: _Rules) -> None:
    """Rule 3: the group's road and apron.  Every pure-landside component
    stands on the road (the largest one's ground), every pure-airside one on
    the apron: the main upper floor of the landside nodes the airside nodes
    touch (else of the landside node nearest to them; the outline joined
    them).  A component holding both levels already (a split frame) lends
    its own road and apron."""
    def cls(comp):
        ks = {kinds[k] for k in c.members[comp]} - {"elevated"}
        return "land" if ks == {"landside"} else "air" if ks == {"airside"} else (
            "both" if ks else "none")
    comps = {m: cls(m) for m in c.members}
    land = [m for m, v in comps.items() if v == "land"]
    air = [m for m, v in comps.items() if v == "air"]
    both = sorted((m for m, v in comps.items() if v == "both"),
                  key=lambda m: (-sum(nodes[k].area for k in c.members[m]), str(m)))
    if both:
        hold = both[0]
        rd = next((k for k in sorted(c.members[hold], key=str)
                   if kinds[k] in ("landside", "split")), None)
        ap = next((k for k in sorted(c.members[hold], key=str) if kinds[k] in ("airside", "split")),
                  None)
        for m in land:
            if rd is not None:
                c.join(rd, m, 0.0 if kinds[rd] != "split" else 0.0, "road")
        d = float(nodes[ap].split or 0.0) if ap is not None and kinds[ap] == "split" else 0.0
        for m in air:
            if ap is not None:
                ga = _ground_of([ap], nodes, kinds, c)
                gb = _ground_of(c.members[m], nodes, kinds, c)
                want = None if ga is None or gb is None else gb - (ga + c.off[ap])
                _decide(c, ap, m, d, {0.0, d}, "apron", want, r)
        return
    if not land:
        for m in air[1:]:
            c.join(air[0], m, 0.0, "apron")
        return
    land.sort(key=lambda m: (-sum(nodes[k].area for k in c.members[m]), str(m)))
    for m in land[1:]:
        c.join(land[0], m, 0.0, "road")
    if not air:
        return
    an = [k for m in air for k in c.members[m] if kinds[k] == "airside"]
    ln = [k for k in c.members[land[0]] if kinds[k] == "landside"]
    touch = sorted({b for a in an for b in nb[a] if b in ln}, key=str)
    u = _upper([nodes[b] for b in touch], r) if touch else None
    met = {c.of[a] for a in an if any(b in ln for b in nb[a])}
    # ONE apron, one level: the ground's pick is read once, on every
    # airside node pooled, against the landside nodes they touch
    gl = _ground_of(touch or ln, nodes, kinds, c)
    ga = _ground_of(an, nodes, kinds, c)
    want = None if gl is None or ga is None else ga - gl
    files = 0.0 if u is None else u
    for m in sorted(air, key=lambda m: (m not in met, str(m))):
        rule = "none" if u is None else "contact" if m in met else "apron"
        _decide(c, land[0], m, files, {0.0, files}, rule, want, r)


def _elevated(kinds, nb, contents, c: _Comps) -> None:
    """Rule 4 (module doc)."""
    for k, host in sorted(contents.items(), key=str):
        if kinds.get(k) == "elevated" and kinds.get(host) not in (None, "elevated"):
            c.join(host, k, 0.0, "contents")
    free = [k for k in sorted(kinds, key=str)
            if kinds[k] == "elevated" and c.rule.get(k) != "contents"]
    for a in free:
        for b in sorted(nb[a], key=str):
            if b in free:
                c.join(a, b, 0.0, "elevated")
    for comp in sorted({c.of[k] for k in free}, key=str):
        if comp not in c.members or any(k not in free for k in c.members[comp]):
            continue
        touch = sorted((str(b), str(a), a, b) for a in c.members[comp] for b in nb[a]
                       if c.of[b] != comp and kinds[b] != "elevated")
        if not touch:
            continue
        road = [t for t in touch if kinds[t[3]] == "landside"]
        apron = [t for t in touch if kinds[t[3]] != "landside"]
        _sb, _sa, a, b = (road if len(road) > len(apron) else apron)[0]
        c.join(b, a, 0.0, "elevated")


def _root(nodes, kinds, c: _Comps, never_root: _t.Container = frozenset()) -> _t.Hashable:
    """THE ROOT (module doc), in the component of the most part area among
    those holding a node ``never_root`` does not name."""
    comp = max(c.members, key=lambda m: (any(k not in never_root for k in c.members[m]),
                                         sum(nodes[k].area for k in c.members[m]), str(m)))
    ks = c.members[comp]
    grounded = [k for k in ks if kinds[k] != "elevated" and k not in never_root]
    if not grounded:
        return max(ks, key=lambda k: (k not in never_root, nodes[k].area, str(k)))
    low = min(c.off[k] for k in grounded)
    return max((k for k in grounded if c.off[k] <= low + 0.01),
               key=lambda k: (k[0] != "msl" if isinstance(k, tuple) else True,
                              round(nodes[k].grounded or 0.0, 2), nodes[k].area, str(k)))


def nodes_of(members: _t.Mapping[_t.Hashable, _t.Sequence[tuple]],
             geometry: "_t.Callable | None", near: "_t.Callable | None",
             outline: "_t.Callable | None", r: _Rules,
             dem: "_t.Callable | None" = None) -> tuple[dict, set, dict]:
    """``(nodes, touches, contents)`` of one group (module doc):
    ``members`` node -> rows ``(member, lift, area, split D or None)``, the
    lift taking the member's ``y`` (over its zero) to the node's ``h``;
    ``geometry(member)`` its placed triangles ``(n, 3, 3)`` east / north /
    ``y`` over its zero (``unit_underside._Placer``) or ``None``;
    ``near(e, n)`` the airside test; ``outline(member)`` its plan;
    ``dem(e, n)`` the ground the pick reads (MSL arrays), passed only on a
    credible lidar DEM (THE GROUND'S PICK), else ``None``."""
    import shapely
    nodes: dict = {}
    for key, rows in members.items():
        area = float(sum(a for _m, _h, a, _d in rows))
        split = next((d for _m, _h, _a, d in rows if d is not None), None)
        tris = []
        for m, lift, _a, _d in rows:
            got = geometry(m) if geometry is not None else None
            if got is not None and len(got):
                t = np.array(got, dtype=float)
                t[:, :, 2] += lift
                tris.append(t)
        shp = [g for m, _h, _a, _d in rows if outline is not None
               and (g := outline(m)) is not None]
        ol = shapely.union_all(shp) if shp else None
        edge, at = _edge(ol, near)
        apron = _sample(dem, at)
        if not tris:
            nodes[key] = Node(key, area, split=split, outline=ol, edge=edge, apron_z=apron)
            continue
        lv, nr, grounded, cover, cells = _read(np.concatenate(tris), near, r)
        nodes[key] = Node(key, area, lv, nr, grounded, split, ol, edge, cover,
                          _sample(dem, cells), apron)
    return nodes, *_touches(nodes, r)


def _touches(nodes: _t.Mapping, r: _Rules) -> tuple[set, dict]:
    """``(touching node pairs, contents)`` on the nodes' plans (module doc)."""
    import shapely
    ks = [k for k in sorted(nodes, key=str)
          if nodes[k].outline is not None and not nodes[k].outline.is_empty]
    touches = {(a, b) for i, a in enumerate(ks) for b in ks[i + 1:]
               if shapely.dwithin(nodes[a].outline, nodes[b].outline, r.touch_m)}
    contents: dict = {}
    for a in ks:
        if _kind(nodes[a], r) != "elevated":
            continue
        oa = nodes[a].outline
        best = max(((float(shapely.area(shapely.intersection(oa, nodes[b].outline))), str(b), b)
                    for b in ks if b != a and _kind(nodes[b], r) != "elevated"), default=None)
        if best is not None and best[0] >= 0.5 * max(float(shapely.area(oa)), 1e-9):
            contents[a] = best[2]
    return touches, contents


def _edge(outline: _t.Any, near: "_t.Callable | None") -> tuple[float, np.ndarray]:
    """``(share, points)``: the share of ``outline``'s boundary (sampled
    every metre) within the airside reach (``near``), and those boundary
    points (its airside contacts); 0 and none without either."""
    import shapely
    if outline is None or near is None or outline.is_empty:
        return 0.0, np.zeros((0, 2))
    b = outline.boundary
    n = max(int(b.length), 1)
    pts = shapely.get_coordinates(shapely.line_interpolate_point(b, np.linspace(0.0, 1.0, n),
                                                                 normalized=True))
    ok = np.asarray(near(pts[:, 0], pts[:, 1]), dtype=bool)
    return round(float(np.mean(ok)), 4), pts[ok]


def _sample(dem: "_t.Callable | None", pts: np.ndarray) -> tuple:
    """The finite ground ``dem`` reads at ``pts`` (at most
    :data:`SAMPLES_MAX`, a deterministic stride); ``()`` without a DEM."""
    if dem is None or not len(pts):
        return ()
    pts = pts[::max(1, -(-len(pts) // SAMPLES_MAX))]
    z = np.asarray(dem(pts[:, 0], pts[:, 1]), dtype=float)
    return tuple(round(float(v), 3) for v in z[np.isfinite(z)])


def _read(t: np.ndarray, near: "_t.Callable | None", r: _Rules
          ) -> tuple[dict, dict, float, dict, np.ndarray]:
    """``(levels, near levels, grounded share, cover, grounded cell
    centres)`` of triangles ``t``."""
    from ..geom import underside_map as _um
    d1, d2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    n = np.cross(d1, d2)
    a2 = np.linalg.norm(n, axis=1)
    hz = (a2 > 1e-9) & (np.abs(n[:, 2]) >= HORIZONTAL_NY * np.maximum(a2, 1e-12))
    h = np.round(t[hz, :, 2].mean(axis=1) / LEVEL_DZ) * LEVEL_DZ
    ar = a2[hz] / 2.0
    lv: collections.Counter = collections.Counter()
    nr: collections.Counter = collections.Counter()
    for y, a in zip(h.tolist(), ar.tolist(), strict=True):
        lv[float(y)] += a
    if near is not None and len(ar):
        cen = t[hz, :, :2].mean(axis=1)
        ok = np.asarray(near(cen[:, 0], cen[:, 1]), dtype=bool)
        for y, a in zip(h[ok].tolist(), ar[ok].tolist(), strict=True):
            nr[float(y)] += a
    g = _um.rasterise_layers(t, np.ones(len(t), dtype=bool), np.full(len(t), -np.inf))
    low = np.asarray(g.low, dtype=float) if g is not None else np.zeros((0, 0))
    fin = np.isfinite(low)
    grounded = float(np.mean(low[fin] <= r.storey)) if fin.any() else 0.0
    ii, jj = np.nonzero(fin & (np.where(fin, low, np.inf) <= r.storey))
    cells = (np.column_stack([g.e0 + (jj + 0.5) * g.step, g.n0 + (ii + 0.5) * g.step])
             if len(ii) else np.zeros((0, 2)))
    return ({k: round(v, 3) for k, v in lv.items()}, {k: round(v, 3) for k, v in nr.items()},
            round(grounded, 4), _cover(g, t[hz, :, :2].mean(axis=1), h, ar, r), cells)


def _cover(g: _t.Any, cen: np.ndarray, h: np.ndarray, ar: np.ndarray, r: _Rules) -> dict:
    """level -> the share of its faces (by area) whose plan cell in ``g``
    rises a storey or more over it."""
    if g is None or not len(h):
        return {}
    top = np.nan_to_num(np.asarray(g.top, dtype=float), nan=-np.inf)
    nrow, ncol = top.shape
    jj = np.clip(np.floor((cen[:, 0] - g.e0) / g.step).astype(np.int64), 0, ncol - 1)
    ii = np.clip(np.floor((cen[:, 1] - g.n0) / g.step).astype(np.int64), 0, nrow - 1)
    over = top[ii, jj] >= h + r.storey
    tot: collections.Counter = collections.Counter()
    cov: collections.Counter = collections.Counter()
    for y, a, o in zip(h.tolist(), ar.tolist(), over.tolist(), strict=True):
        tot[float(y)] += a
        cov[float(y)] += a if o else 0.0
    return {k: round(cov[k] / v, 3) for k, v in tot.items() if v > 0}

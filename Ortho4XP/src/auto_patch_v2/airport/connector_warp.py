"""A CONNECTOR BETWEEN TWO SEPARATELY SEATED BUILDINGS IS WARPED TO MEET
BOTH (owner RULINGS 2026-11-18h (3), #2129).

Owner 2026-11-18T18:09Z: "Can we use the same code we used for rails, to
keep vertical components vertical, and put the slope into connecting decks,
sky bridges, etc, so that individual buildings still seat straight, and
groups maintain their connecting pieces".  Rule (3): a connector between
two separately seated buildings at different heights -- a sky bridge, a
walkway, a connecting deck: a body whose ends touch two bodies of
different groups or seats -- is WARPED to meet both with the #2144 deck
warp (``deck_profile``: ``y' = y + D(x, z)``, piers and walls stay
vertical), capped at ``[deck] shear_max_grade`` (10 %, §49 (5)).  Above the
cap it keeps today's seat and is listed.

WHO (:func:`bridges`, read by the touch pass over its FINAL zeros): a
touch-graph node that is a CONNECTOR (footless) or a deck body (class
``deck`` / ``elevated``),
TOUCHING at least two BUILDING nodes whose final zeros differ by more than
the materiality tolerance (a carrier it does not touch is no end: EDDH
``luft_08__b12``, carried on a host 45 m from it, touches one building).

NODES (:func:`connector_groups`): ``deck_profile._nodes`` per SEAT (a
building's bodies at one zero; a placement split over two zeros is two
seats), and the connector's own CARRIER as a node at its zero where the
connector stands over it in plan (a walkway resting on its host's roof
line reads no drawn-height contact with it, yet it is held there).  Fewer
than two nodes, or nodes within ``float_tol_m`` of each other: nothing.

A GUIDEWAY SPAN (guideway spec 2026-12-17 rule D; owner 2026-12-17T15:04Z
"we 'slice' the rails at the edges of each station so the stations stay
where they need to be and we then allow the rail to be tilted, and the
piers skewed to follow the terrain"): a CUT connector the link law read as
a guideway (``outline_links``; the verdict's ``guideway``) is one warp
group (:func:`guideway_groups`): its bodies (the object stage's own group
of the cut link, its supports with it, ``connector_track``) and what rides
them.  Its NODES are the bodies of the two groups the verdict names at its
ends (each station keeps its own zero, flat inside it, 12-14d) that share
the span's anchor -- the authored relation of the two, as the deck warp
reads it -- touching it in plan with their AUTHORED height spans within
``touch_graph.VETO_M`` (the two were seated apart, so their drawn spans may
step); one node per seat at its FINAL zero.  The rail cap, the bend and the
pier feet are the deck warp's (``[tunnel] rail_ramp_max_grade``, 17t);
over the cap the span keeps its seat and is listed with its end steps
(owner 2026-12-17 call 2).

ANOTHER ANCHOR (RULINGS 2026-12-18f, owner 2026-12-18T17:44Z "Yes",
amending 12-17b (K)): on a pack drawn for a LEVEL airport (the verdicts'
``level_built``, ``flat_pack.drawn_level``) the heights of different
anchors are exact to each other: an end group's pieces of another anchor
give its node, and an end that gives none takes it from the seat of
another anchor (a unit other than the span's) the span touches most,
outside every end group -- the terminal the span runs into
(:func:`_foreign_node`).  On every other pack (K) is unchanged.

Nothing here names an airport, a pack or a resource.
"""
from __future__ import annotations

import typing as _t

import numpy as np

__all__ = ["bridges", "connector_groups", "guideway_spans", "guideway_groups", "guideway_lines"]


def _is_deck(b: _t.Any) -> bool:
    return b.body_class == "deck" or bool(getattr(b, "elevated", False))


def bridges(nodes: _t.Sequence[_t.Any], pairs: _t.Iterable[tuple[int, int]],
            body: _t.Callable[[_t.Any], _t.Any], final: _t.Callable[[int], float],
            *, tol_m: float, building: str,
            connector: str) -> list[tuple[int, str]]:
    """``[(record, body id)]`` of every connector between two seats (WHO in
    the module doc); ``final(node)`` its final zero."""
    touch: dict[int, set[int]] = {}
    for i, j in pairs:
        touch.setdefault(i, set()).add(j)
        touch.setdefault(j, set()).add(i)
    out = []
    for c, n in enumerate(nodes):
        b = body(n)
        if n.fixed or not (n.kind == connector or _is_deck(b)):
            continue
        ends = {k for k in touch.get(c, ()) if nodes[k].kind == building}
        zs = [final(k) for k in ends]
        if len(zs) >= 2 and max(zs) - min(zs) > tol_m:
            out.append((n.key[0], str(b.body_id)))
    return out


def _carrier_node(pieces: _t.Sequence[_t.Any], k: int, xy: _t.Callable,
                  law: _t.Any, z0: float) -> "tuple | None":
    """The connector's carrier as a node ``(D, contact, piece)``: where the
    connector stands over it in plan, ``reach_m`` around; None with no
    carrier, a carrier of another anchor or no plan overlap."""
    from shapely.ops import unary_union

    from .deck_profile import _polys_of
    pc = pieces[k]
    name = str(getattr(pc.body, "merged_into", "") or "")
    host = [c for c, q in enumerate(pieces)
            if q.frame == pc.frame and q.name == name and q.datum[:2] == pc.datum[:2]]
    if not host:
        return None
    mine = unary_union([g for g, _p in _polys_of(pc, xy)])
    theirs = unary_union([g for c in host for g, _p in _polys_of(pieces[c], xy)])
    at = mine.intersection(theirs.buffer(law.reach_m))
    if at.is_empty:
        return None
    return (pieces[host[0]].zero - pieces[host[0]].datum[2] - (z0 - pc.datum[2]), at, host[0])


def connector_groups(pieces: _t.Sequence[_t.Any], keys: _t.Iterable[tuple[int, str]],
                     xy: _t.Callable, law: _t.Any, skip: _t.AbstractSet[int]
                     ) -> _t.Iterator[tuple]:
    """``(group id, [piece], nodes, riders, zero)`` of every connector of
    ``keys`` (``(record, body id)``) not already in a deck group
    (``skip``) whose nodes stand more than ``law.float_tol_m`` apart."""
    from .deck_profile import _nodes
    at = {(pc.key[0], str(pc.body.body_id)): k for k, pc in enumerate(pieces)}
    for key in sorted(set(keys)):
        k = at.get((int(key[0]), str(key[1])))
        if k is None or k in skip:
            continue
        pc = pieces[k]
        z0 = float(pc.zero)
        nodes, riders = _nodes(pieces, [k], xy, law, per_seat=True)
        host = _carrier_node(pieces, k, xy, law, z0)
        if host is not None and not any(abs(d - host[0]) <= 1e-3 and
                                        pieces[c].key[0] == pieces[host[2]].key[0]
                                        for d, _g, c in nodes):
            nodes = nodes + [host]
        ds = [d for d, _g, _c in nodes]
        if len(ds) < 2 or float(np.ptp(ds)) <= law.float_tol_m:
            continue
        yield f"{pc.frame}|connector:{pc.name}", [k], nodes, riders, z0


def guideway_spans(plan: _t.Any, groups: _t.Mapping[int, int]) -> list[tuple]:
    """``[(name, span pids, (end pids, ...))]``: every cut GUIDEWAY span
    stamped on ``plan`` (module doc), its parts the object stage's group of
    the cut link (``groups``: ``footprint_view.cut_view``'s, the link with
    its supports) and each end the parts of the group a verdict names
    there.  A link region meeting more than two stations is cut once per
    pair of them, all into ONE group: that group is one span with every
    station those verdicts name as its ends (rule J: one node per station,
    never the first pair's alone)."""
    from .footprint_connector import verdicts_of
    by: dict[int, set[int]] = {}
    for p, g in groups.items():
        by.setdefault(int(g), set()).add(int(p))
    out: list[tuple] = []
    at: dict[int, int] = {}
    for v in verdicts_of(plan) or ():
        if v.solid or not getattr(v, "guideway", False) or not v.pids:
            continue
        own = groups.get(int(v.pids[0]))
        ends = []
        for e in (v.end_a, v.end_b):
            # an end is named by its first part (``outline_groups``): the
            # object stage's group holding that part, a line node parted
            # out on its own included (rule J)
            # (a group is named by its first part's pid: read the name as
            # the group first -- a first part the plan does not hold still
            # names its group -- then as a part)
            try:
                n = int(str(e).lstrip("g"))
            except ValueError:
                n = None
            g = n if n in by else (groups.get(n) if n is not None else None)
            ends.append(frozenset(by.get(g, ())) if g is not None else frozenset())
        if own is None:
            continue
        if own in at:
            name, span, had = out[at[own]]
            out[at[own]] = (name, span, had + tuple(e for e in ends if e not in had))
            continue
        at[own] = len(out)
        out.append((f"guideway:g{own}", frozenset(by.get(own, ())), tuple(ends)))
    return out


def guideway_lines(spans: _t.Sequence[tuple]) -> list[int]:
    """The LINE of each span of ``spans`` (:func:`guideway_spans`), in
    order: spans that meet at one end group (a station or a line node) are
    one line (rule J); a span is its own line otherwise."""
    root = list(range(len(spans)))

    def find(i: int) -> int:
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i
    at: dict[frozenset, int] = {}
    for i, (_n, _s, ends) in enumerate(spans):
        for e in ends:
            if e:
                j = at.setdefault(e, i)
                root[find(i)] = find(j)
    return [find(i) for i in range(len(spans))]


def _pids(pc: _t.Any) -> set[int]:
    return ({int(p.pid) for p in pc.parts} or
            {int(p) for p in getattr(pc.body, "pids", ()) or ()})


def _end_nodes(pieces: _t.Sequence[_t.Any], ks: _t.Sequence[int], end: _t.AbstractSet[int],
               xy: _t.Callable, law: _t.Any, level: bool = False) -> list:
    """The nodes one end group gives a span (module doc): ``(D, contact,
    piece)`` per seat of its bodies at the span's anchor touching it
    (``level``: of any anchor, RULINGS 2026-12-18f)."""
    datum = pieces[ks[0]].datum if ks else None
    return _seat_node(pieces, ks, xy, law, lambda c, pc: bool(_pids(pc) & end) and (
        level or pc.datum[:2] == datum[:2]))


def _foreign_node(pieces: _t.Sequence[_t.Any], ks: _t.Sequence[int],
                  ends: _t.Sequence[_t.AbstractSet[int]], xy: _t.Callable, law: _t.Any) -> list:
    """The node another anchor gives a span on a level-built pack (module
    doc, RULINGS 2026-12-18f): the seat of a unit other than the span's,
    in no end group, the span touches most."""
    frame = pieces[ks[0]].frame
    return _seat_node(pieces, ks, xy, law, lambda c, pc: pc.frame != frame and not any(
        _pids(pc) & e for e in ends))


def _seat_node(pieces: _t.Sequence[_t.Any], ks: _t.Sequence[int], xy: _t.Callable, law: _t.Any,
               admit: _t.Callable) -> list:
    """``[(D, contact, piece)]``: ONE node (rule J) from the seats of the
    pieces ``admit`` takes that touch the span ``ks`` (authored spans)."""
    from shapely.ops import unary_union
    from shapely.strtree import STRtree

    from .deck_profile import _contact, _polys_of
    deck = [(g, p, k) for k in ks for g, p in _polys_of(pieces[k], xy)]
    if not deck:
        return []
    tree = STRtree([g for g, _p, _k in deck])
    z0 = float(np.median([pieces[k].zero for k in ks]))
    datum = pieces[ks[0]].datum
    seats: dict[float, list] = {}
    for c, pc in enumerate(pieces):
        if c in ks or pc.body.body_class in ("basin", "line_segment") or not admit(c, pc):
            continue
        at = _contact(pc, _polys_of(pc, xy), tree, deck, pieces, law.reach_m, authored=True)
        if at:
            seats.setdefault(round(pc.zero, 3), []).append((c, at))
    if not seats:
        return []
    # rule J: ONE node per station -- the seat holding a stub of the
    # line's own file, else the seat the span touches most
    files = {_file(pieces[k]) for k in ks}

    def rank(hits: list) -> tuple:
        at = unary_union([g for _c, a in hits for g in a])
        return (any(_file(pieces[c]) in files for c, _a in hits), at.area), at
    best = max(seats.values(), key=lambda h: rank(h)[0])
    cs = [c for c, _a in best]
    d = (float(np.median([pieces[c].zero - pieces[c].datum[2] for c in cs]))
         - (z0 - datum[2]))
    return [(d, rank(best)[1], cs[0])]


def _file(pc: _t.Any) -> str:
    """The pack file a piece was cut from."""
    return str(getattr(pc.member, "resource", "") or getattr(pc.member, "path", "") or pc.name)


def guideway_groups(pieces: _t.Sequence[_t.Any], spans: _t.Sequence[tuple], xy: _t.Callable,
                    law: _t.Any, skip: _t.AbstractSet[int], level: bool = False
                    ) -> _t.Iterator[tuple]:
    """``(group id, [piece], nodes, riders, zero)`` of every guideway span
    of ``spans`` (:func:`guideway_spans`) not already in a deck group
    (``skip``), whatever its nodes (the caller lists a span with fewer
    than two: rule E).  A span with no body of its own here (its file
    kept whole, or its bodies in a deck group) yields ``ks`` empty and
    ``zero`` the count of bodies touching it, so the caller lists it.
    ``level``: the pack was drawn for a level airport (module doc,
    ANOTHER ANCHOR)."""
    for name, span, ends in spans:
        # a read-only piece (key ``(-1, n)``: a row G4 wrote,
        # ``written_pieces``) is a station, never a body of the span
        ks = [k for k, pc in enumerate(pieces)
              if k not in skip and pc.key[0] >= 0 and _pids(pc) and _pids(pc) <= span]
        if not ks:
            yield (name, [], [], [], float(sum(1 for pc in pieces if _pids(pc) & span)))
            continue
        files = {(pieces[k].frame, pieces[k].name) for k in ks}
        riders = [k for k, pc in enumerate(pieces) if k not in skip and k not in ks
                  and pc.key[0] >= 0
                  and (pc.frame, str(getattr(pc.body, "merged_into", "") or "")) in files]
        per = [_end_nodes(pieces, ks, e, xy, law, level) for e in ends]
        nodes = [n for got in per for n in got]
        if level and not all(per):
            nodes += _foreign_node(pieces, ks, ends, xy, law)
        yield (f"{pieces[ks[0]].frame}|{name}", ks, nodes, riders,
               float(np.median([pieces[k].zero for k in ks])))

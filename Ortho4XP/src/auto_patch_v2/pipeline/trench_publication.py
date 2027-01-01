"""WHAT A PACK-DECK TRENCH PUBLISHES (#2396 E5, owner RULINGS 2026-12-08y):
the sidecar half of ``planar/floor_decks._trench_decks``.

* ``deck_anchors`` (:func:`anchor_records`): every end line of every plate
  (``ObjectFloor.decks`` of a :data:`DECK_TRENCH` floor), its stations the
  seat vertices beside them (``constraints/deck_lines.
  floor_end_lines``), its top the deck's authored top there, its plate the
  piece's index; a GRADED plate (``FloorDeck.grade_cap``) one zero per end
  line (``verify/deck_flush``: the key carries the end).
* the floor record's ``decks`` / ``roof`` / ``riders`` (:func:`floor_keys`),
  the schema the Stage G reader reads as published (``tools/
  drawn_deck_trench._published``): per plate its ring and its two end
  lines' stations with their PREDICTED tops (off the record's ``zero_m``:
  the seat the object stage gives them, ``airport/trench_bands``, read on
  the solved surface at the line's seat vertices), the slab's thickness
  and the clearance under it (the lowest end line's top less the slab less
  the floor); ``roof`` the frame's other rows, ``riders`` the separate rows
  standing on a plate (``FloorDeck.riders``).

Nothing here names a pack, a resource or an airport."""
from __future__ import annotations

import math
import typing as _t

from ..airport.object_floor import DECK_TRENCH

__all__ = ["REPORT_KEY", "anchor_records", "clearances", "floor_keys", "short_lines"]

#: the stage-2 report's key (``DesignReport.reach_seed[REPORT_KEY]``)
REPORT_KEY = "trench_clearance"


def _trench_lines(planar, law) -> dict:
    """Deck piece id -> ``(floor, piece index, its two end lines)``."""
    floors = [f for f in getattr(planar, "object_floors", ()) or ()
              if f.kind == DECK_TRENCH and f.decks]
    if not floors:
        return {}
    from ..constraints.deck_lines import floor_end_lines
    lines = floor_end_lines(planar, law)
    return {d.id: (f, k, lines[d.id]) for f in floors for k, d in enumerate(f.decks)
            if d.id in lines}


def _ll(planar, v: int) -> list[float]:
    return [float(planar.vertices[v].key[0]), float(planar.vertices[v].key[1])]


def anchor_records(planar, law) -> list[dict]:
    """The trench plates' ``deck_anchors`` records (module doc)."""
    out = []
    for _pid, (_f, k, es) in sorted(_trench_lines(planar, law).items()):
        for j, e in enumerate(es):
            out.append({"object": e.deck.object_id, "end": f"{'AB'[j]}/p{k}", "plate": k,
                        "top_y": round(float(e.depth), 3), "family": "trench_plate",
                        "pinned": False, "yielding": False, "witness": "floor_deck",
                        **({"graded": True} if e.deck.grade_cap is not None else {}),
                        "stations": [_ll(planar, v) for v, _w in e.terms]})
    return out


def clearances(planar, law, stage1) -> dict[str, dict]:
    """Per deck-trench floor the clearance under its plates, READ: the lowest
    end line's mean on ``stage1``'s surface less the slab less the floor --
    nothing holds the airside to it (RULINGS 2026-11-19s) -- and what it is
    SHORT of ``[tunnel] clearance_m`` less the flush tolerance (0: none),
    which stops a harness build (``strict``) and is warned of on any other."""
    from ..geom.triangulate import stage_surface
    st = law.tables.structures
    out = {}
    for f in getattr(planar, "object_floors", ()) or ():
        if f.kind != DECK_TRENCH or not f.decks or stage1 is None:
            continue
        got = []
        for d in f.decks:
            for line in (d.seats_a, d.seats_b):
                z = [h for h in stage_surface(stage1, line) if h == h]
                if z:
                    got.append(float(sum(z) / len(z)) - float(d.thickness_m) - float(f.floor_z))
        if not got:     # (no pavement over it: the survey its floor was sized on)
            continue
        low = min(got)
        need = float(st.tunnel.clearance_m) - float(st.bridge.deck_flush_m)
        out[f.id] = {"ends": len(got), "clearance_m": round(low, 3),
                     "short_m": round(max(0.0, need - low), 3)}
    from O4_Unpatched_Airports import strict
    if strict() and (said := short_lines(out)):
        raise ValueError("; ".join(said))
    return out


def short_lines(report: _t.Mapping[str, _t.Mapping] | None) -> list[str]:
    """The floors of :func:`clearances` under their clearance, in the one line
    each the user is warned with."""
    return [f"the road under {fid} has {r['clearance_m']:.2f} m under the lowest deck, "
            f"{r['short_m']:.2f} m short" for fid, r in sorted((report or {}).items())
            if r["short_m"] > 0.0]


def _line_z(e, z) -> float:
    return sum(float(z[v]) * w for v, w in e.terms)


def _tops(es, z) -> tuple[float, float]:
    """The two end lines' predicted plate tops (``trench_bands``): one zero
    for a rigid plate (the mean of ``z - top`` over its seats), each line
    on its own ground for a graded one, its rise held to the cap about the
    middle (``deck_plates._span_grade``)."""
    za, zb = _line_z(es[0], z), _line_z(es[1], z)
    d = es[0].deck
    if d.grade_cap is None:
        zero = 0.5 * ((za - es[0].depth) + (zb - es[1].depth))
        return zero + es[0].depth, zero + es[1].depth
    ma = [sum(q[i] for q in es[0].line) / len(es[0].line) for i in (0, 1)]
    mb = [sum(q[i] for q in es[1].line) / len(es[1].line) for i in (0, 1)]
    run = math.hypot(mb[0] - ma[0], mb[1] - ma[1])
    if abs(zb - za) > d.grade_cap * run:
        m, rise = 0.5 * (za + zb), math.copysign(d.grade_cap * run, zb - za)
        return m - 0.5 * rise, m + 0.5 * rise
    return za, zb


def floor_keys(f, planar, law, z, to_ll) -> dict[str, _t.Any]:
    """The ``decks`` / ``roof`` / ``riders`` keys of a deck-trench floor's
    record (module doc); ``{}`` for any other floor or without a surface."""
    if f.kind != DECK_TRENCH or not f.decks or z is None or to_ll is None:
        return {}
    lines = {pid: es for pid, (g, _k, es) in _trench_lines(planar, law).items() if g is f}

    def ll(pts):
        return [[round(la, 9), round(lo, 9)] for la, lo in (to_ll(x, y) for x, y in pts)]
    decks = []
    for d in f.decks:
        es = lines.get(d.id)
        if es is None:
            continue
        tops = _tops(es, z)
        ends = [{"stations": ll(e.line),
                 "station_tops": [round(t - float(f.zero_z), 3)] * len(e.line)}
                for e, t in zip(es, tops, strict=True)]
        decks.append({"object": d.object_id, "plate": d.id, "ring_ll": ll(d.ring),
                      "ends": ends, "thickness_m": round(float(d.thickness_m), 3),
                      "clearance_m": round(min(tops) - float(d.thickness_m) - float(f.floor_z), 3),
                      **({"grade_cap": d.grade_cap} if d.grade_cap is not None else {})})
    riders = sorted({r for d in f.decks for r in d.riders})
    return {"decks": decks, "roof": [r for r in f.riders if r not in set(riders)],
            "riders": riders} if decks else {}

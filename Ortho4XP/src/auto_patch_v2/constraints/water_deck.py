"""THE PAVEMENT MEETS A DECK OVER WATER FLUSH (#2156, #2363; owner
2026-12-01T17:06Z: the ground at the deck's ends "staying flat and welding to
the ends").

Every airside vertex standing on a landfall of a deck over water
(``PlanarMap.water_decks``, ``airport/water_deck``) is held at the plate's
own top there: the plate's seat is MSL and stated before the solve, so its
edge is an anchor as a CIFP threshold is -- published with the pack decks'
end lines (``PlanarMap.deck_anchors``, ``DeckAnchor.absolute``), which gives
it the one channel of them all: the pins (``deck_anchor.deck_anchor_pins``),
the chord's knots, the crown's stand-down and the ``deck_end_flush`` census.

AN AIRSIDE CONTACT of a pack's authored ground (owner 2026-12-20, schema 2;
``PlanarMap.authored_ground``) is the same thing: a line at a stated height
the pavement outside meets.  It is read once the structures' shifts are on
the map (``authored_shift``) and holds as a runway's threshold does; the
runway takes none.
"""
from __future__ import annotations

import typing as _t

import numpy as np

from ..geom import exact
from ..law import Law
from ..law.tables import road_family_roles, rolled_on_roles
from ..model.planar import PlanarMap
from ..model.structures import OBJECT_FLOOR_REF, DeckAnchor
from .geometry import project_to_chain

__all__ = ["anchors"]

#: a vertex stands on the landfall within this (m): the arrangement's grid
_ON_LINE_M = 0.6
#: aircraft pavement this far past a wall's front lies over it
_OVER_WALL_M = 0.2
_RUNWAY = ("runway", "runway_crossing")


def _top(line, xy) -> float:
    """The height of ``line`` nearest ``xy``."""
    pts = [p[:2] for p in line]
    run = [0.0]
    for a, b in zip(pts, pts[1:], strict=False):
        run.append(run[-1] + exact.hypot(b[0] - a[0], b[1] - a[1]))
    return float(np.interp(project_to_chain(xy, pts)[3], run, [p[2] for p in line]))


def _runway_of(pm: PlanarMap, v: int) -> str:
    return next((str(pm.faces[f].ref) for f in pm.vertices[v].incident_faces
                 if pm.faces[f].role in _RUNWAY), "")


def anchors(pm: PlanarMap, law: Law, ridge: _t.Mapping[str, _t.Iterable[int]],
            meets: tuple[str, ...] = ("airside",)) -> tuple[DeckAnchor, ...]:
    """One :class:`DeckAnchor` per landfall and per family on it (module
    doc): the runway's stations (``ridge``: runway id -> its ridge's
    vertices, the pinned one the ridge's own) and the others'."""
    lines = [(d.object_id, f"W{k}", fall.line, False) for d in
             getattr(pm, "water_decks", ()) or () for k, fall in enumerate(d.landfalls)]
    lines += _contact_lines(pm, meets)
    if not lines:
        return ()
    air = rolled_on_roles(law) | set(_RUNWAY)
    vs_, xy = _air_vertices(pm, air)
    # a pack's own deck may end at a road: it meets the deck as a taxiway does
    # (at a pad or floor the author's own ground is the fixed end)
    paved = _air_vertices(pm, air | set(road_family_roles(law)), off=OBJECT_FLOOR_REF) \
        if any(own for *_l, own in lines) else (vs_, xy)
    out: list[DeckAnchor] = []
    for oid, name, line, authored in lines:
        got: dict[str, list[int]] = {}
        on = _on_line(line, vs_, xy)
        if authored:
            on = sorted({*on, *_on_line(line, *paved)})
        for v in on:
            got.setdefault(_runway_of(pm, v), []).append(v)
        if authored:                    # the runway keeps its own profile
            got = {k: v for k, v in got.items() if not k}
        for ref, vs in sorted(got.items()):
            top_of = {v: round(_top(line, pm.vertices[v].xy), 3) for v in sorted(vs)}
            if authored and pm.walls is not None:
                # (KPHX 33.434706,-112.004325: his pad at the foot of a wall meets the
                # pavement in his file; the taxiway's edge above it stood 5.7 m down)
                half = pm.walls.half_way(pm, [pm.vertices[v].xy for v in top_of], _OVER_WALL_M)
                top_of = {v: z for (v, z), h in zip(top_of.items(), half, strict=True)
                          if not z < h}
            if not top_of:
                continue
            vs, tops = list(top_of), tuple(top_of.values())
            own = set(ridge.get(ref, ()))
            i = next((j for j, v in enumerate(vs) if v in own), 0)
            out.append(DeckAnchor(
                oid, name + (f"/{ref}" if ref else ""), vs[i], tuple(vs),
                tops[i], tops[i], round(tops[i] - tops[0], 6),
                "runway" if ref else "taxi", ref, tops[i], cut="none",
                note="an airside contact of the pack's authored ground" if authored else
                "a deck over water: its plate's own level (#2156)",
                line=tuple(p[:2] for p in line), absolute=True, station_tops=tops))
    return tuple(out)


def _contact_lines(pm: PlanarMap, meets: tuple[str, ...]) -> list[tuple[str, str, tuple, bool]]:
    """``(structure, contact, line, True)`` per airside contact of the pack's
    authored ground, its line at its shifted heights; none before the shift
    is on the map."""
    g, shift = getattr(pm, "authored_ground", None), getattr(pm, "authored_shift", None)
    if g is None or shift is None:
        return []
    return [(f"ag{s.structure}", f"C{s.n}", tuple(
        (x, y, z + shift[s.structure]) for (x, y), z in zip(s.pts, s.z, strict=True)), True)
        for s in g.of("contact") if s.meets in meets]


def _air_vertices(pm: PlanarMap, roles, off: str = "") -> tuple[list[int], np.ndarray]:
    """The vertices a face of ``roles`` carries (``off``: and none whose ref
    begins so), and their places."""
    vs = [v for v, vx in pm.vertices.items()
          if any(pm.faces[f].role in roles for f in vx.incident_faces if f in pm.faces)
          and not (off and any(str(pm.faces[f].ref).startswith(off) for f in vx.incident_faces
                               if f in pm.faces))]
    return vs, np.array([pm.vertices[v].xy for v in vs], float).reshape(-1, 2)


def _on_line(line, vs: list[int], xy: np.ndarray) -> list[int]:
    """The vertices of ``vs`` standing on ``line``."""
    pts = [p[:2] for p in line]
    lo = np.min(pts, axis=0) - 1.0
    hi = np.max(pts, axis=0) + 1.0
    return [vs[k] for k in np.flatnonzero(((xy >= lo) & (xy <= hi)).all(axis=1))
            if project_to_chain(tuple(xy[k]), pts)[0] <= _ON_LINE_M]

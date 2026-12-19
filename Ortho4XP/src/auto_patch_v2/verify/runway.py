"""``runway_crown``, ``runway_transverse`` and ``runway_vertical_curve`` over
the emitted rings.

THE POPULATION (lane ``rwyholes``, the RULINGS 2026-09-13dd chip): both
readers below price EVERY vertex of a runway-family face — its outer ring
AND its hole rings, ``Shape.vertex_ids`` = ``model.planar.face_vertex_ids``,
the accessor the generator's ``View.face_vertices`` reads through — so the
verifier and the generator count one vertex set (v2roles HECA: 490 hole
vertices on 8 of 33 runway faces were declared nothing and read by nobody).

Crown (RULINGS 2026-08-05; v1 ``_check_runway_crown``): every
runway-family face vertex carrying a published drop must sit at least
that far below the nearest ``crown_spine`` feature (interpolated along
it), less the instrument envelope; with nothing declared the ruleset's
crown minimum (``runway.transverse_min``) binds on runways against the
law's own axis.  Rows at a ``runway_crossing`` (or a node welded to one)
are OUT OF SCOPE (Annex 14 §3.1.19 "except at intersections").

Transverse maximum (RULINGS 2026-09-05o): a ``runway`` ring vertex
whose built fall under the nearest ``crown_spine`` exceeds
``runway.transverse_max × d`` by more than the instrument envelope — or
which rises above the spine by more than that — is a DEFECT row
(``reading = "transverse_max"``, family ``runway_transverse``, a
``verify.census.DEFECT_KEYS`` member): the hard generator states the
band, so a row can only come from a solver / emit defect.  Rows at a
``runway_crossing`` (or a node welded to one) are out of scope (§3.1.19)
and are not minted.

Crown floor (issue #1742): the same vertex whose built fall is SHORT of
``law.tables.runway_crown_floor`` (``crown × d`` within the half-width) by more than
the envelope — an edge risen toward a neighbour, the crown flattened or
inverted — is a DEFECT row of the same family (``reading =
"crown_floor"``, ``magnitude_m`` the shortfall, no cap: the excess IS the
shortfall).  The generator states the floor as the band's lower side.
``runway_crown`` above could not see it: it judges each vertex against
the drop the sidecar DECLARES, and the sidecar declares the BUILT drop
(``constraints.runway_profile.crown_drops`` with the solved ``z``) — an
inverted edge declares a negative drop and requires nothing.  A shoulder
vertex beyond the half-width takes its own slope from the edge either
way, as the upper side prices it.  A published tile-seam pin keeps no
floor (§38: the seam is the DEM and outranks everything, RULINGS
2026-10-26b), as in the generator.

Vertical curve (RULINGS 2026-09-06b law 1): along each ``crown_spine``
feature (a runway's profile chain), the grade change between
consecutive chords over ``tables.runway_vertical_curve_bound`` by more
than the rate readers' quantum (``coarse_noise_m × (1/d₁ + 1/d₂)``) is a
DEFECT row (``reading = "vertical_curve"``, family
``runway_vertical_curve``, a ``DEFECT_KEYS`` member): the generator
states the same bound as a hard runway-tier row.  Stations are the
generator's own (``constraints.runway_profile.curve_stations``: the
identity floor drops slivers).  The law is ALSO read over ``[design]
runway_curve_baseline_m`` (owner RULINGS 2026-12-09a (2): "make the
verify read K per 100 m"), the generator's own baseline stations
(``constraints.runway_curve_span``), forgiving the ridge's per-node
rounding (``noise_m`` of the runway role) rather than the coarse rate
quantum, which at 12 m hid everything under ~14 pp per 100 m (KMSO 12/30
built at 2.1 read 0; ``reading = "vertical_curve_baseline"``).

End skirt: ``verify/strips.runway_end_skirt`` — the ground beyond the
end as v2 emits it (owner RULINGS 2026-10-12q (1) (d)); the reader of a
``runway_end_skirt`` ring v2 never emitted left this module.
"""
from __future__ import annotations

import math

from ..constraints.geometry import principal_axis, project_to_chain
from ..constraints.runway_curve_span import baseline_triples, baseline_yields
from ..constraints.runway_profile import curve_stations
from ..law.tables import (
    cliff_grade,
    runway_crown_floor,
    runway_shoulder_cap,
    runway_transverse_bound,
    runway_vertical_curve_bound,
)
from .deck_flush import deck_edge_vertices
from .frame import Patch, Row, noise_m, row
from .pins import seam_pin_vertices
from .steps import _edges, _step_rows
from .within import crown_by_vertex

__all__ = ["runway_crown", "runway_transverse", "runway_vertical_curve",
           "crossed_shoulder_caps_of",
           "runway_step"]

FAMILY_TRANSVERSE = "runway_transverse"
FAMILY_VERTICAL_CURVE = "runway_vertical_curve"

RUNWAY_FAMILY = ("runway", "runway_crossing")


def _nearest_ridge(px: float, py: float, spines):
    """The vertex's PERPENDICULAR foot on its ridge chain and the lateral
    distance to it — INTERIOR feet only.  A vertex beyond a chain's end
    has no lateral distance: clamping it to the end point measures its
    ALONG-AXIS offset and reads the runway's longitudinal fall as a
    transverse one (SPLP, app 1.0.307–1.0.310: 29 "transverse" DEFECT rows
    at d = 229–340 m on a 45 m runway, every one −1.5156 % — the end
    zone's longitudinal grade — the first build whose runway followed the
    ground's trend instead of a straight chord; RULINGS 2026-09-10au).
    Such a vertex is the longitudinal / end-zone readers' business and
    is skipped here (``None``)."""
    best_d, best_z, best_pt = float("inf"), None, None
    for pts in spines:
        for i in range(len(pts) - 1):
            ax, ay, az = pts[i]
            bx, by, bz = pts[i + 1]
            vx, vy = bx - ax, by - ay
            l2 = vx * vx + vy * vy
            if l2 < 1e-12:
                continue
            t = ((px - ax) * vx + (py - ay) * vy) / l2
            if t < 0.0 or t > 1.0:
                continue                      # no perpendicular foot on this segment
            qx, qy = ax + t * vx, ay + t * vy
            d = math.hypot(px - qx, py - qy)
            if d < best_d:
                best_d, best_z, best_pt = d, az + t * (bz - az), (qx, qy)
    return best_d, best_z, best_pt


def runway_crown(p: Patch) -> list[Row]:
    law = p.law
    drops = crown_by_vertex(p)
    spines = [list(sh.closed_ring) for sh in p.features if sh.feature == "crown_spine"]
    xing: set[int] = set()
    for sh in p.shapes:
        if sh.role == "runway_crossing":
            xing.update(sh.vertex_ids)
    axis_pts: dict[str, list] = {}
    for sh in p.shapes:
        if sh.role in RUNWAY_FAMILY:
            axis_pts.setdefault(sh.ref, []).extend(sh.xy)
    axes = {ref: principal_axis(pts) for ref, pts in axis_pts.items()}
    floor = law.ruleset.runway.transverse_min
    out: list[Row] = []
    for sh in p.shapes:
        if sh.role not in RUNWAY_FAMILY:
            continue
        # THE FACE'S VERTEX SET (lane ``rwyholes``): outer AND hole rings,
        # the population the generator's ``crown_drops`` declares
        declared = any(v in drops for v in sh.vertex_ids)
        noise = noise_m(law, sh.role)
        for v in sh.vertex_ids:
            x, y = p.xy[v]
            z = p.z[v]
            dist, ridge_z, foot = _nearest_ridge(x, y, spines)
            if ridge_z is None:
                ax = axes.get(sh.ref)
                if ax:
                    (ax0, ay0), (ax1, ay1) = ax[0], ax[1]
                    vx, vy = ax1 - ax0, ay1 - ay0
                    l2 = vx * vx + vy * vy
                    t = ((x - ax0) * vx + (y - ay0) * vy) / l2 if l2 > 1e-12 else 0.0
                    foot = (ax0 + t * vx, ay0 + t * vy)
                    dist = math.hypot(x - foot[0], y - foot[1])
                else:
                    dist, foot = 0.0, (x, y)
                ridge_z, realised = z, 0.0
            else:
                realised = ridge_z - z
            required = float(drops.get(v, 0.0)) if declared else float(floor) * dist
            if required <= 0.0:
                continue
            short = required - realised - noise
            if short <= 0.0:
                continue
            span = max(dist, law.tables.emit.identity.min_distinct_spacing_m)
            out.append(row("runway_crown", (sh.role, sh.role), p.side(sh.role),
                           abs(realised), 100 * realised / span, None, dist,
                           (x, y), foot, sh.key, sh.key,
                           "runway_intersection" if (sh.role == "runway_crossing"
                                                     or v in xing) else None))
    return out


def runway_transverse(p: Patch) -> list[Row]:
    """The transverse MAXIMUM read on the built surface (module docstring):
    ``|z_spine(foot) − z_v| > cap × d + noise`` on a ``runway`` ring
    vertex off any crossing is one DEFECT row."""
    law = p.law
    spines = [list(sh.closed_ring) for sh in p.features if sh.feature == "crown_spine"]
    if not spines:
        return []
    # THE ROW IS AGAINST THE VERTEX'S OWN RUNWAY (RULINGS 2026-09-05o, spec
    # ``runway-transverse-max-spec.md`` §3: "at lateral distance d on its OWN
    # ridge chain" — the generator's scope).  Reading the NEAREST spine of any
    # runway measured a 14L/32R edge against 14R/32L's crown 196 m away and
    # called the cross-fall between two runways a transverse defect (CYXY,
    # measured 2026-09-08: 2 of 2 DEFECT rows, up to 1.15 m, on pairs the
    # solve never states — the two instruments were not twins).  The nearest
    # spine remains the fallback where a runway ships no crown spine of its own.
    # EVERY spine of the runway, as the generator reads every ridge chain
    # (``ridge_chains``): a chain split at a tile seam emits two features,
    # and reading only the first priced the second piece's ridge vertices
    # against the first piece's seam stub (#1819: KPHX 08/26 15.5 m east of
    # the -112 seam, a 0.135 m ``crown_floor`` DEFECT on its own crown).
    own: dict[str, list] = {}
    for sh in p.features:
        if sh.feature == "crown_spine":
            own.setdefault(sh.ref, []).append(list(sh.closed_ring))
    xing: set[int] = set()
    for sh in p.shapes:
        if sh.role == "runway_crossing":
            xing.update(sh.vertex_ids)
    out: list[Row] = []
    seen: set[int] = set()
    # §40 (2) as amended (owner RULINGS 2026-09-13dd): each runway's own
    # half width, published by the solve (``pipeline.publication``'s
    # ``runway_axes``) — the distance beyond it is priced at the SHOULDER's
    # cap, through the ONE continuous bound the generator prices at
    # (``law.tables.runway_transverse_bound``, RULINGS 2026-09-30ak; the
    # row's reported cap is that bound over d).  A patch predating §40
    # carries no key: every vertex then reads
    # the runway cap, exactly as before.
    half_of = {str(r[0]): float(r[5])
               for r in (p.publication.get("runway_axes") or []) if len(r) >= 6}
    crossed = crossed_shoulder_caps_of(p)       # RULINGS 2026-10-16a (i)
    owner = _transverse_owners(p, own, spines, half_of)
    # §38: the seam outranks the crown — and a runway deck's edge is a seam
    # (owner 2026-11-04T07:09Z; ``constraints/runway_profile._deck_edge``)
    seam = seam_pin_vertices(p) | deck_edge_vertices(p)
    for sh in p.shapes:
        if sh.role != "runway":
            continue
        half = half_of.get(sh.ref, 0.0)
        noise = noise_m(law, sh.role)
        ridge = own.get(sh.ref, spines)
        # outer AND hole rings — the generator's population (``rwyholes``)
        for v in sh.vertex_ids:
            if v in xing or v in seen or owner.get(v, sh.ref) != sh.ref:
                continue
            seen.add(v)
            x, y = p.xy[v]
            dist, ridge_z, foot = _nearest_ridge(x, y, ridge)
            if ridge_z is None or dist <= 0.0:
                continue
            bound = runway_transverse_bound(law, dist, half, sh.code_letter,
                                            sh.code_number, crossed.get(v))
            if bound is None:
                continue
            cap = bound / dist
            fall = ridge_z - p.z[v]
            over = abs(fall) - bound - noise
            if over > 0.0:
                r = row(FAMILY_TRANSVERSE, (sh.role, sh.role), p.side(sh.role),
                        abs(fall), 100 * fall / dist, 100 * cap, dist,
                        (x, y), foot, sh.key, sh.key)
                r.update({"reading": "transverse_max", "face": sh.key,
                          "direction": "fall" if fall > 0.0 else "rise"})
                out.append(r)
                continue
            if v in seam:
                continue
            short = min(bound, runway_crown_floor(law, dist, half, sh.code_letter,
                                                  sh.code_number, crossed.get(v))) - fall
            if short - noise <= 0.0:
                continue
            r = row(FAMILY_TRANSVERSE, (sh.role, sh.role), p.side(sh.role),
                    short, 100 * fall / dist, None, dist,
                    (x, y), foot, sh.key, sh.key)
            r.update({"reading": "crown_floor", "face": sh.key,
                      "direction": "rise" if fall < 0.0 else "flat"})
            out.append(r)
    return out


def _transverse_owners(p: Patch, own: dict, spines, half_of: dict
                       ) -> dict[int, str]:
    """The generator's ownership (``constraints.runway_profile.
    _transverse_owners``, #1149): a vertex on the rings of TWO runways is
    read against the runway whose own edge it lies on — the one it lies
    least far beyond the half-width of.

    The distance is the GENERATOR's — the nearest point of the ridge chain,
    clamped at its ends (``geometry.project_to_chain``, the generator's
    ``_foot``) — never the reading's interior-only foot.  A runway's END
    corner has no interior foot on its own ridge; read that way the corner
    lost its own runway and fell to the neighbour's shoulder face, whose
    cross-fall the generator never states on it (#1363, PAAQ: 16S/34S's
    end corners read against 16/34's crown 21.5 m away, 5.03 %).  Owned by
    its own runway, the corner is then skipped by the reading — it is the
    longitudinal / end-zone readers' business (RULINGS 2026-09-10au)."""
    best: dict[int, tuple[float, str]] = {}
    refs: dict[int, set[str]] = {}
    for sh in p.shapes:
        if sh.role != "runway":
            continue
        chains = [[(x, y) for x, y, _z in pts] for pts in own.get(sh.ref, spines)]
        half = half_of.get(sh.ref, 0.0)
        for v in sh.vertex_ids:
            dist = min((project_to_chain(p.xy[v], ch)[0] for ch in chains
                        if len(ch) >= 2), default=None)
            if dist is None:
                continue
            refs.setdefault(v, set()).add(sh.ref)
            if v not in best or dist - half < best[v][0]:
                best[v] = (dist - half, sh.ref)
    return {v: best[v][1] for v, r in refs.items() if len(r) > 1}


def crossed_shoulder_caps_of(p: Patch) -> dict[int, float]:
    """Vertex id -> the taxiway cap governing a shoulder vertex a taxi
    route crosses: the published ``shoulder_taxi_crossings`` (owner RULINGS
    2026-10-16a (i); ``constraints/shoulder_crossing``), joined at the
    canonical lat/lon identity."""
    recs = p.publication.get("shoulder_taxi_crossings") or ()
    if not recs:
        return {}
    dp = int(p.law.tables.emit.identity.coordinate_dp)
    want = {(round(float(a), dp), round(float(b), dp)): float(c) for a, b, c in recs}
    return {v: want[k] for v, (la, lo) in p.ll.items()
            if (k := (round(la, dp), round(lo, dp))) in want}


def runway_vertical_curve(p: Patch) -> list[Row]:
    """The vertical-curve law read on the built ridge (module docstring):
    per interior station the change of grade against the bound at the
    mean spacing; a breach beyond the quantum is one DEFECT row."""
    law = p.law
    q = law.tables.emit.instrument.coarse_noise_m
    q_base = noise_m(law, "runway")
    base = float(law.tables.emit.design.runway_curve_baseline_m)
    min_d = law.tables.emit.identity.min_distinct_spacing_m
    code: dict[str, tuple[int | None, str | None]] = {}
    for sh in p.shapes:
        if sh.role == "runway" and sh.ref not in code:
            code[sh.ref] = (sh.code_number, sh.code_letter)
    out: list[Row] = []
    for sh in p.features:
        if sh.feature != "crown_spine" or len(sh.ids) < 3:
            continue
        cn, cl = code.get(sh.ref, (None, None))
        st = curve_stations(sh.xy, [list(range(len(sh.ids)))], lambda i: float(i), min_d)
        near = [(a, b, c, math.dist(sh.xy[a], sh.xy[b]), math.dist(sh.xy[b], sh.xy[c]))
                for a, b, c in zip(st, st[1:], st[2:])]
        yk = p.runway_curve_k(sh.ref)
        far = ([] if baseline_yields(p.runway_pin_bend(sh.ref), runway_vertical_curve_bound(
            law, base, cn, cl, yield_k_m=yk), base)    # the K yields to the pins
               else baseline_triples(st, lambda i, j: math.dist(sh.xy[i], sh.xy[j]), base))
        for reading, triples, quantum in (
                ("vertical_curve", near, q),
                ("vertical_curve_baseline", far, q_base)):
            for a, b, c, d1, d2 in triples:
                if d1 <= 0.0 or d2 <= 0.0:
                    continue
                bound = runway_vertical_curve_bound(law, 0.5 * (d1 + d2), cn, cl,
                                                    # RULINGS 2026-10-26n: the K a
                                                    # steep runway's curves yielded to
                                                    yield_k_m=yk)
                if bound is None:
                    continue
                change = (sh.z[c] - sh.z[b]) / d2 - (sh.z[b] - sh.z[a]) / d1
                if abs(change) <= bound + quantum * (1.0 / d1 + 1.0 / d2):
                    continue
                span = 0.5 * (d1 + d2)
                r = row(FAMILY_VERTICAL_CURVE, ("runway", "runway"), p.side("runway"),
                        (abs(change) - bound) * span, 100 * change, 100 * bound, span,
                        sh.xy[a], sh.xy[c], sh.key, sh.key)
                r.update({"reading": reading, "face": sh.ref,
                          "station": [round(v, 3) for v in sh.xy[b]]})
                out.append(r)
    return out


def runway_step(p: Patch) -> list[Row]:
    """§40 (5) (4) A STEP BETWEEN TWO FACES OF THE RUNWAY FAMILY IS A
    DEFECT (Fable 2026-09-15; owner RULINGS 2026-09-15az) — family
    ``runway_step``, a ``verify.census.DEFECT_KEYS`` member.

    THE HOLE IT CLOSES.  ``runway_transverse`` is the CROWN reading: it
    judges a vertex against the runway's own AXIS at its lateral offset,
    so a pair of vertices 490 m off-axis is not a crown pair and the
    family never sees it.  No other DEFECT family prices a step between
    two faces of ONE role.  MEASURED (lane ``v2lemdstruct2`` r5): LEMD
    40.4613609,-3.5446852 steps **0.950 m over 1 m** between two faces of
    the same ``runway`` role, on rolled-on pavement, and the census saw
    it only as ``mid_edge_step`` — a REPORT family with no axis notion —
    while every DEFECT family read ZERO.

    THE READING is the step readers' own (:func:`steps._step_rows`, with
    its ``roles`` and ``allow_of`` options, never a second copy): each
    ring vertex and each edge midpoint of a runway-family face against
    the nearest edge of ANOTHER runway-family face inside the contact
    tolerance.  THE ALLOWANCE is the runway's own law over the geometry
    between them — ``runway_shoulder_cap x d`` (the table cap, RULINGS
    2026-09-30ak: this allowance is NOT the transverse bound) —
    floored at ``materiality.runway_step_m`` (0.10 m), because a WELDED
    pair has d ~ 0 and a cap over zero metres forgives everything.  The
    cap beyond the runway's own half width is the SHOULDER's (§40 (2)),
    which is exactly the pair this family exists for.

    Declared terrace joints are forgiven as in every step reader; a pair
    at a ``runway_crossing`` is NOT exempt here (Annex 14 §3.1.19 exempts
    the CROSS-FALL at an intersection, not a step in the surface).

    THE SPAN RULE AND THE CLIFF ESCAPE (owner RULINGS 2026-09-12ad /
    12af, ruled for this family 2026-09-16; lane ``v2hecastep``).  This
    family prices a WALL between runway-role faces, and its floor exists
    because a WELDED pair has d ~ 0.  A pair with a SPAN — d > 0 — whose
    implied grade ``|dz| / d`` is under the ruleset's own cliff line
    (:func:`law.tables.cliff_grade`, the design surface's 1:3 bank,
    imported and never re-spelled) is a SLOPE, not a discontinuity: it
    stays a census row and is REPORTED, never a DEFECT.  At or over the
    cliff line it is a cut or a rise and stays a DEFECT whatever d.
    The reading is published on the row itself, in the terms the gate
    already prices (``verify.census.defect_excess_m``): a SLOPE row
    states its own grade against the cliff line as its cap, so its
    excess is zero and ``defect_gate`` files it under the floor; a CLIFF
    row states neither, so its whole magnitude is the excess, exactly as
    before.  MEASURED at HECA (app 1.0.344's four rows): the three face
    37 rows read 187 % / 126 % / 188 % and stay DEFECTs; the survivor at
    30.1076486,-31.4083338 reads 17 % over 0.992 m between two faces
    that SHARE vertex 1748 — a continuous surface — and becomes REPORT.
    §40 (5) (3)'s band LEVEL rows are NOT minted (v2shoulderband r3/r4
    measured that hardening a runway row set over-determines the sheet)."""
    law = p.law
    floor = float(law.tables.emit.materiality.runway_step_m)
    ins = law.tables.emit.instrument
    half_of: dict[str, float] = {}
    for sh in p.shapes:
        if sh.role in RUNWAY_FAMILY:
            half_of.setdefault(sh.ref, 0.0)
    # the runway's own half width, read off the emitted rings' principal
    # axis (the census frame has no apt.dat): the largest perpendicular
    # offset of a ``runway`` face's vertices from its own axis
    for sh in p.shapes:
        if sh.role != "runway" or not sh.xy:
            continue
        ax = principal_axis(list(sh.xy))
        if not ax:
            continue
        (ox, oy), (ux, uy) = ax[0], ax[1]
        far = max(abs(-(x - ox) * uy + (y - oy) * ux) for x, y in sh.xy)
        half_of[sh.ref] = max(half_of.get(sh.ref, 0.0), far)
    letter = {sh.ref: sh.code_letter for sh in p.shapes if sh.role in RUNWAY_FAMILY}
    number = {sh.ref: sh.code_number for sh in p.shapes if sh.role in RUNWAY_FAMILY}
    half = max(half_of.values(), default=0.0)
    ref = max(half_of, key=lambda r: half_of[r], default=None) if half_of else None
    cap = runway_shoulder_cap(law, letter.get(ref), number.get(ref)) if ref else None

    def allow_of(d: float) -> float:
        return max(floor, (cap or 0.0) * d)

    edges = _edges(p)
    probes = [(sh, sh.xy[k], sh.z[k]) for sh in p.shapes
              if sh.role in RUNWAY_FAMILY for k in range(len(sh.ids))]
    probes += [(sh, (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1])), 0.5 * (za + zb))
               for sh, a, b, za, zb in edges if sh.role in RUNWAY_FAMILY]
    rows = _step_rows(p, "runway_step", probes, edges, ins.edge_search_m,
                      ins.step_contact_tol_m, floor, roles=RUNWAY_FAMILY,
                      allow_of=allow_of)
    return [_span_rule(r, cliff_grade(law)) for r in rows]


def _span_rule(r: Row, cliff: float) -> Row:
    """The 12ad / 12af reading of one ``runway_step`` row (see
    :func:`runway_step`): a SPANNED pair under the cliff line is a
    SLOPE — it states its grade and the cliff line as its cap, so the
    gate prices zero excess and REPORTS it; anything else is a CLIFF and
    keeps its magnitude as its excess."""
    d = float(r.get("distance_m") or 0.0)
    mag = abs(float(r.get("magnitude_m") or 0.0))
    if d > 0.0 and cliff > 0.0 and mag / d < cliff:
        r.update({"reading": "slope", "grade_pct": 100.0 * mag / d,
                  "cap_pct": 100.0 * cliff})
    else:
        r["reading"] = "cliff"
    return r

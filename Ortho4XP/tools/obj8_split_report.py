#!/usr/bin/env python3
"""THE OBJ8 SPLIT, DRY-RUN (spec ``object-placement-spec.md`` §4 / §6 / §7).

What a pack's object stage would look like after the switch to AGL
placement with split objects and placed anchors — computed from a build's
own two products and NOTHING ELSE: the re-seat plan
(``<ICAO>.rebake.json`` — the pack read once, its welded parts and the
ε-contact graph) and the emitted DESIGN SURFACE
(``<ICAO>.graded.json``), which is the terrain X-Plane will drape onto.

    venv/bin/python tools/obj8_split_report.py PLAN.json --graded SURFACE.json
        [--write-into DIR] [--json OUT.json] [--top N] [--filter SUBSTR]
        [--rows SUBSTR,SUBSTR] [--rows-near LAT,LON[,R]]
        [--no-cut] [--split-tol M]
    venv/bin/python tools/obj8_split_report.py PLAN.json --graded SURFACE.json
        --write-pack PACK_COPY [--patch-dir DIR] [--dsftool BIN]

``--write-pack`` runs THE WHOLE WRITE HALF (owner RULINGS 2026-09-11e (3),
``airport/placement_write.apply_plan``) into a pack COPY: the cut files
into its ``objects/``, the DSF edited / encoded / VERIFIED with its
``.anchor_bak`` backup and provenance, the text-dump cache refreshed and
``o4_v2_placement_<ICAO>.json`` written into ``--patch-dir``.  It REFUSES
a pack under a live X-Plane install — a lane copies the pack, and only
the app writes the real one.

Per placement it reports the bodies, their §6 CLASSES, each body's anchor
and authored offset, the files that would be written, and the
placements KEPT WHOLE with the reason (§2 ``kept``).  With
``--write-into`` the cut files are written into a scratch directory and
each is parsed back through ``airport/obj8.parse_obj8`` — the proof that
what the writer emits is an OBJ8 the readers accept.  THE PACK IS NEVER
TOUCHED: nothing here opens a file for writing inside the scenery pack,
and the DSF is not read at all (§3 is the other lane's half).

It also prints §7's CENSUS from the plan: per body, the design surface at
its ANCHOR against the surface under every ground-contact FOOT, which is
what the placement law makes of the float —

    float(foot) = surface(foot) - (surface(anchor) + y_foot - y_zero)

— the same |Δ| histogram ``seat_feet_census.py`` prints from a mesh and a
seat RESULT, read instead from the plan and the design surface, so the
bars of §7 (LEMD feet > 0.3 m 284 -> <= 60) are comparable.  A foot or an
anchor standing outside every graded face reads NO surface and is counted
as ``off-sheet`` (§15 (5)), never guessed at: the DEM governs there, and this
tool does not open the DEM.

The design surface is sampled by linear interpolation over the emitted
surface's own vertices (``scipy.spatial.Delaunay`` over the graded
vertices, ``None`` outside their hull) — the surface as a continuous
field, which is what a drape reads.  ONLY ON THE SURFACE (#737): a point
standing on no graded face (beyond :data:`FACE_REACH_M` of every one)
reads ``None`` — off-sheet — and is never interpolated across the
ungraded ground between faces, whose triangles reach to vertices far
away and are re-drawn by any face added near them (HECA: 8 Seasonal
Terminal bodies read up to 2.5 m worse from slab pieces the app mesh
seats 0 bodies differently for).
"""
from __future__ import annotations

# The console is UTF-8 before anything prints (#171, #125): ONE derivation
# site, ``src/O4_Console_Encoding.py``.  Self-contained and ahead of every
# other import because a tool's own ``--help`` carries the house spelling
# (``Δ``, ``ε``, ``≥``, ``→``) and a Windows console RAISES on those
# rather than mangling them.  Twin: ``tests/test_console_encoding.py``.
import os as _o4os, sys as _o4sys                                    # noqa: E402
_o4sys.path.insert(0, _o4os.path.join(_o4os.path.dirname(_o4os.path.dirname(
    _o4os.path.abspath(__file__))), "src"))
import O4_Console_Encoding as _o4console                             # noqa: E402
_o4console.configure_console_streams()

import argparse
import collections
import dataclasses as _dc
import json
import os
import sys
import time
import typing as _t

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))
# THE SHARED-REPO WRITE LAW (CLAUDE.md; owner ruling e9daef5), ONE
# implementation — ``tools/harness/shared_repo_guard.py``, the same module
# ``harness/build_airport.py`` and ``run_tile_mesh_only.py`` arm.  A lane
# replay of a plan is a MEASUREMENT: it must cost the shared corpus zero
# writes, and until 2026-09-12 this entry armed nothing — an OTHH
# ``--admit-skipped`` run created
# ``Airport_mod_cache/Global Airports/+25+051.dsf.e0518fe0.text`` (3.25 MB)
# and rewrote ``o4_dsf_object_positions_+25+051.cache`` in the shared repo
# with BOTH lane-local cache env vars exported (measured, lane v2atom
# round 2; RULINGS 2026-09-12j).
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "harness"))

import numpy as np                                             # noqa: E402

from auto_patch_v2.airport import anchor_rule as _ar           # noqa: E402
from auto_patch_v2.airport import frame_entry as _fe           # noqa: E402
from auto_patch_v2.airport import obj8                         # noqa: E402
from auto_patch_v2.airport import placement_boxes as PB        # noqa: E402
from auto_patch_v2.airport import placement_plan as PP         # noqa: E402


class GradedInterpolator:
    """The design surface's linear interpolator, LOCAL (issue #660).

    ``scipy``'s Delaunay over RAW ``(lat, lon)`` is not local: Qhull lifts
    every point onto ``lat² + lon²`` (≈ 3,300 at OTHH), the metre detail
    of the field (1e-5 deg) drowns in that magnitude, and every
    near-cocircular or near-duplicate decision then follows Qhull's
    PROCESSING ORDER — which any vertex added anywhere changes.  Measured
    on OTHH's sw24 surface: adding the two Emiri slab plates (800 m away)
    changed 687 simplices more than 300 m from them, the surface under
    ``TerminalRoads_03_003`` by up to 0.60 m, and with it the bodies of
    unit:24 (``03_003`` b0 −1.62 m).  Worse, the raw frame is simply
    WRONG at metre scale: the triangle it served under ``03_003``
    (2 m edges, a door-ramp vertex 1.7 m below its neighbours) fails the
    empty-circumcircle test in exact arithmetic (relative margin 0.58 —
    no tie), and the translated frame returns the true Delaunay.

    The triangulation is therefore built in a frame TRANSLATED to the
    surface's own centre — a translation, so it is the same Delaunay in
    exact arithmetic, only computed where the coordinates are small.  The
    origin is the centre of the vertices' bounding box ROUNDED to
    ``ORIGIN_QUANTUM_DEG``, so a vertex added inside the surface's extent
    (a slab piece, a repaired face) cannot move it: OTHH 0 simplices more
    than 300 m from the plates change.  Queries are translated alike.

    LIMIT: an EXACT tie — four exactly cocircular
    vertices with a non-planar z — has no unique Delaunay in any frame;
    Qhull still breaks it by processing order."""

    #: the origin's quantum, degrees (~1.1 km): coarse enough that no
    #: vertex added inside the extent moves it, fine enough that every
    #: coordinate in the frame stays within a few hundredths of a degree
    ORIGIN_QUANTUM_DEG = 0.01

    def __init__(self, pts, zs):
        from scipy.interpolate import LinearNDInterpolator
        pts = np.asarray(pts, dtype=float).reshape(-1, 2)
        q = self.ORIGIN_QUANTUM_DEG
        self.origin = (np.round((pts.min(axis=0) + pts.max(axis=0))
                                / (2.0 * q)) * q
                       if len(pts) else np.zeros(2))
        self._f = LinearNDInterpolator(pts - self.origin,
                                       np.asarray(zs, dtype=float))
        self.tri = getattr(self._f, "tri", None)

    def local(self, las, los):
        """``(n, 2)`` query points in the interpolator's own frame."""
        return np.column_stack((np.asarray(las, dtype=float).reshape(-1),
                                np.asarray(los, dtype=float).reshape(-1))
                               ) - self.origin

    def __call__(self, las, los):
        return self._f(self.local(las, los))

    def find_simplex(self, las, los):
        return self.tri.find_simplex(self.local(las, los))


#: THE SEAM REACH, metres (#737): a point this close to a graded face
#: reads the surface there.  The emitted faces do not TILE the field — a
#: graded strip stops where the next begins and the mesh carries the
#: join — so a reading in the seam between two abutting faces is still a
#: reading of the surface; beyond it the point stands on ungraded ground.
#: An INSTRUMENT parameter (what this replay counts as on the sheet),
#: never a law value.
FACE_REACH_M = 0.5


class GradedFaceMask:
    """Which query points stand ON the graded surface (#737).

    The interpolator answers everywhere inside the vertices' hull, and
    between faces its triangles span ungraded ground from one face's
    vertices to another's, tens or hundreds of metres apart; adding a
    face (a slab piece) anywhere near re-draws them and moves the
    reading.  The surface states nothing there, so this mask says so:
    a point farther than ``reach_m`` from every face (its ring less its
    holes) is OFF THE SURFACE.  Faces are indexed in a local
    equirectangular metre frame about ``origin`` (a tolerance test, not
    a measurement).  A document with no faces states no extent, and
    every point reads as on it (the pre-#737 reading)."""

    def __init__(self, doc: _t.Mapping[str, _t.Any], origin) -> None:
        import math

        from shapely.geometry import Polygon
        from shapely.strtree import STRtree
        self._la0, self._lo0 = float(origin[0]), float(origin[1])
        r = 6_378_137.0 * math.pi / 180.0
        self._kla, self._klo = r, r * math.cos(math.radians(self._la0))
        by = {v[0]: (v[1], v[2]) for v in doc["vertices"]}
        self._vxy = {i: self._xy(*by[i]) for i in by}
        self._vz = {v[0]: float(v[3]) for v in doc["vertices"]}
        polys, self._ids, self._tris = [], [], {}
        for f in doc.get("faces", ()) or ():
            ring = [self._xy(*by[i]) for i in f["ring"] if i in by]
            if len(ring) < 3:
                continue
            holes = [h for h in ([self._xy(*by[i]) for i in hh if i in by]
                                 for hh in f.get("holes", ()) or ())
                     if len(h) >= 3]
            poly = Polygon(ring, holes)
            if not poly.is_valid:
                poly = poly.buffer(0)
            if not poly.is_empty:
                polys.append(poly)
                self._ids.append((tuple(f["ring"]), tuple(tuple(h) for h in
                                                          f.get("holes", ()) or ())))
        self.n_faces = len(polys)
        self._polys = polys
        self._tree = STRtree(polys) if polys else None

    def _xy(self, la: float, lo: float) -> tuple[float, float]:
        return ((float(lo) - self._lo0) * self._klo,
                (float(la) - self._la0) * self._kla)

    def on_surface(self, las, los, reach_m: float = FACE_REACH_M):
        """A bool array: each point within ``reach_m`` of some face."""
        import shapely
        la = np.asarray(las, dtype=float).reshape(-1)
        lo = np.asarray(los, dtype=float).reshape(-1)
        if self._tree is None:
            return np.ones(la.shape, dtype=bool)
        pts = shapely.points((lo - self._lo0) * self._klo,
                             (la - self._la0) * self._kla)
        hit = self._tree.query(pts, predicate="dwithin", distance=reach_m)
        out = np.zeros(la.shape, dtype=bool)
        out[np.asarray(hit[0], dtype=np.int64)] = True
        return out

    def face_z(self, las, los):
        """The height of the FACE under each point, read in that face's own
        constrained triangulation (``geom.face_triangles``: the mesh the
        face is emitted as, and ``constraints/group_publish``'s reading);
        NaN on no face.  #2405 obj 5: KMCI's g14429 stands on a sloped
        groundside face where a Delaunay across a hole ring read one
        vertex 0.5 m off the face's own plane."""
        import shapely

        from auto_patch_v2.geom import face_triangles
        la = np.asarray(las, dtype=float).reshape(-1)
        lo = np.asarray(los, dtype=float).reshape(-1)
        out = np.full(la.shape, np.nan)
        if self._tree is None or not la.size:
            return out
        pts = shapely.points((lo - self._lo0) * self._klo, (la - self._la0) * self._kla)
        hit = self._tree.query(pts, predicate="intersects")
        for i, k in zip(hit[0].tolist(), hit[1].tolist(), strict=True):
            if np.isfinite(out[i]):
                continue
            tris = self._tris.get(k)
            if tris is None:
                ring, holes = self._ids[k]
                tris = self._tris[k] = face_triangles(self._vxy, ring, holes)
            p = (float(pts[i].x), float(pts[i].y))
            for a, b, c in tris:
                w = _bary_xy(p, self._vxy[a], self._vxy[b], self._vxy[c])
                if w is not None:
                    out[i] = w[0] * self._vz[a] + w[1] * self._vz[b] + w[2] * self._vz[c]
                    break
        return out

    def mask(self, las, los, z):
        """``z`` with every point off the surface read as NaN (off-sheet)."""
        z = np.asarray(z, dtype=float).reshape(-1)
        return np.where(self.on_surface(las, los), z, np.nan)


def _bary_xy(p, a, b, c, eps: float = 1e-9):
    """``p``'s barycentric weights in triangle ``abc``, ``None`` outside it."""
    v0x, v0y, v1x, v1y = b[0] - a[0], b[1] - a[1], c[0] - a[0], c[1] - a[1]
    den = v0x * v1y - v1x * v0y
    if den == 0.0:
        return None
    px, py = p[0] - a[0], p[1] - a[1]
    wb = (px * v1y - v1x * py) / den
    wc = (v0x * py - px * v0y) / den
    wa = 1.0 - wb - wc
    return None if min(wa, wb, wc) < -eps else (wa, wb, wc)


def surface_from_graded(path: str, split_tol_m: float = 0.3):
    """``(sampler, pads, rims)`` from an emitted ``<ICAO>.graded.json``."""
    d = json.loads(open(path, encoding="utf-8").read())
    vs = d["vertices"]
    pts = np.asarray([[v[1], v[2]] for v in vs], dtype=float)
    zs = np.asarray([v[3] for v in vs], dtype=float)
    interp = GradedInterpolator(pts, zs)
    # #737: a point on no graded face reads off-sheet, never across the
    # ungraded ground between faces
    faces = GradedFaceMask(d, interp.origin)

    # §17 (owner RULINGS 2026-09-12am (2)): THE FACE ROLE UNDER A POINT,
    # off the SAME parsed document — the sampler answers how HIGH the
    # design surface is there and this answers WHAT IT IS, which is what
    # says whether a foot standing on it is judged at the motion
    # threshold or the visual one.  Carried on the sampler beside
    # ``many`` so no caller's tuple changes.
    from auto_patch_v2.law import tables as _T
    _law = _T.load_default()
    roles = PB.graded_roles_from_doc(
        d, rank=lambda r: _T.authority_rank(_law, r))

    # (E), owner RULINGS 2026-09-12ap: THE SAMPLER HONOURS GRADED HOLES.
    # The design surface is a set of FACES, and a face with a HOLE is
    # saying, in the document itself, that the ground inside that ring is
    # not its own.  LEMD's apron ``pav16`` is cut by such a ring standing
    # at 597.7-599.5 with the ``tunnel_trench`` floor (590.8-594.5)
    # inside it.  A Delaunay over the emitted VERTICES knows none of
    # that: it spans the ring with triangles reaching from an apron
    # vertex to a trench vertex, and the design surface then reads
    # **592.22 m at a point whose ROLE is apron** — 6.4 m of cliff served
    # as a ramp, six metres OUTSIDE the hole, which is where 12ap's two
    # worst pavement feet came from (`LEMDblast__b1`'s own anchor sat in
    # one of those triangles).
    #
    # A SIMPLEX THAT CROSSES A HOLE RING IS THEREFORE STRUCK, and the
    # points inside it read OFF-SHEET (§15 (5)) — never a height nothing
    # published.  Crossing is read on the VERTICES (one inside the ring,
    # one outside), because that is what "interpolated across the hole"
    # means; a triangle wholly inside the trench, or wholly out on the
    # apron, is untouched.
    #
    # TWO NARROWINGS THE MEASUREMENT FORCED, both on this frame:
    #   * "centroid on NO FACE" instead of the ring test struck 8,689 of
    #     LEMD's 47,287 simplices and took the pack from 2,107 written
    #     files to 1,686 with 435 bodies off-sheet — the emitted faces do
    #     not TILE the field (a graded strip stops where the next begins
    #     and the mesh carries the join), so "on no face" is not "no
    #     ground";
    #   * a crossing whose z-span is within ``[placement] split_tol_m``
    #     is a hole ring and its filler drawn at the SAME height with a
    #     seam of triangles between them (451 of LEMD's first 1,085):
    #     no cliff to invent, and no reading worth losing.
    # The shipped plan samples the MESH, which has the wall in it; this
    # is the replay instrument's own repair.
    _tri = getattr(interp, "tri", None)
    _bad = None
    _holes = [h for f in d.get("faces", ()) or ()
              for h in (f.get("holes", ()) or ())]
    if _tri is not None and _holes and len(getattr(_tri, "simplices", ())):
        _by = {v[0]: (v[1], v[2]) for v in vs}
        _hr = [(str(k), "", r, ()) for k, r in enumerate(
            tuple(_by[i] for i in hh if i in _by) for hh in _holes)
            if len(r) >= 3]
        _in = PB.GradedRoles(_hr).roles_many(
            pts[:, 0].tolist(), pts[:, 1].tolist())
        _hid = np.asarray([-1 if q is None else int(q) for q in _in],
                          dtype=np.int64)
        _sim = np.asarray(_tri.simplices)
        _h3 = _hid[_sim]
        _cross = (_h3.max(axis=1) != _h3.min(axis=1))
        _span = (zs[_sim].max(axis=1) - zs[_sim].min(axis=1)
                 > float(split_tol_m))
        _bad = _cross & _span
        if not _bad.any():
            _bad = None
        else:
            _hrx = PB.GradedRoles(_hr)

    def _mask(las, los, z):
        """``z``, with every reading taken ACROSS a hole ring replaced.

        A point in a struck simplex is not interpolated at all: it reads
        the nearest of that simplex's vertices standing on ITS OWN SIDE
        of the ring — the trench floor for a point in the trench, the
        apron for a point on the apron — and OFF-SHEET when the simplex
        has no vertex on its side.  Nothing is invented: every value is a
        vertex the surface published."""
        if _bad is None:
            return z
        la = np.asarray(las, dtype=float)
        lo = np.asarray(los, dtype=float)
        s = interp.find_simplex(la, lo)
        out = np.asarray(z, dtype=float).copy()
        hit = np.nonzero((s >= 0) & _bad[np.maximum(s, 0)])[0]
        if not hit.size:
            return out
        vi = np.asarray(_tri.simplices)[s[hit]]                   # (n, 3)
        q = np.column_stack((la[hit], lo[hit]))
        side = np.asarray(
            [-1 if r is None else int(r) for r in
             _hrx.roles_many(q[:, 0].tolist(), q[:, 1].tolist())],
            dtype=np.int64)
        same = _hid[vi] == side[:, None]
        dv = np.hypot(*( (pts[vi] - q[:, None, :]).T ))           # (3, n)
        dv = np.where(same.T, dv, np.inf).T
        j = dv.argmin(axis=1)
        ok = np.isfinite(dv[np.arange(hit.size), j])
        near = np.where(ok, zs[vi[np.arange(hit.size), j]], np.nan)
        # a point ON a graded face reads that face's own plane (#2405
        # obj 5); the nearest vertex only where no face covers it
        fz = faces.face_z(la[hit], lo[hit])
        out[hit] = np.where(np.isfinite(fz), fz, near)
        return out

    def sampler(lat: float, lon: float):
        z = _mask([lat], [lon], np.asarray(interp([lat], [lon])).reshape(-1))
        z = float(faces.mask([lat], [lon], z)[0])
        return None if not np.isfinite(z) else z

    def many(las, los):
        """§16b: the VECTORISED read (``placement_cut.surface_many``).
        The cut and the census both read a body's whole written geometry,
        and a Delaunay interpolator's per-call overhead dwarfs the
        interpolation — one call per body instead of one per point."""
        z = np.asarray(interp(np.asarray(las, dtype=float),
                              np.asarray(los, dtype=float))).reshape(-1)
        z = faces.mask(las, los, _mask(las, los, z))
        return [None if not np.isfinite(q) else float(q) for q in z]

    sampler.many = many                       # type: ignore[attr-defined]
    sampler.face_z = faces.face_z             # type: ignore[attr-defined]
    sampler.roles = roles                     # type: ignore[attr-defined]
    sampler.rolled_on = frozenset(_T.rolled_on_roles(_law))   # type: ignore[attr-defined]
    sampler.holes_struck = (0 if _bad is None      # type: ignore[attr-defined]
                            else int(_bad.sum()))
    sampler.faces = faces                     # type: ignore[attr-defined]

    # ONE derivation site for pads/rims (lane v2planfix): the shipped
    # engine path calls the same function, so the tool and the build
    # cannot classify differently.
    pads, rims = PP.pads_rims_from_graded_doc(d)
    # §49: the deck faces ride on the sampler (the triple is a public
    # signature with four callers)
    sampler.decks = PP.decks_from_graded_doc(d)   # type: ignore[attr-defined]
    return sampler, pads, rims


def surface_from_mesh(mesh_path: str, bounds, graded_sampler):
    """The BUILT MESH as the placement surface (``--mesh``): the app's
    own adapter (``auto_patch.engine_v2.mesh_placement_sampler`` wrapped
    by its ``_placement_surface`` memo, exactly the callable
    ``_place_objects`` hands ``build_plan``), carrying the graded
    document's ``roles`` / ``rolled_on`` / ``decks`` from
    ``graded_sampler`` so §17 and §49 read as they do in the app.
    ``bounds`` is the plan's ``(min_lon, min_lat, max_lon, max_lat)``."""
    from auto_patch.object_stage import (_placement_surface,
                                         mesh_placement_sampler)
    s = _placement_surface(mesh_placement_sampler(mesh_path, bounds))
    for k in ("roles", "rolled_on", "decks"):
        setattr(s, k, getattr(graded_sampler, k, None))
    s.holes_struck = 0                        # type: ignore[attr-defined]
    s.mesh = mesh_path                        # type: ignore[attr-defined]
    return s


def _near_m(lat0: float, lon0: float, lat: float, lon: float) -> float:
    """Plan distance in metres at this latitude — the same small-angle
    frame every per-site read in this tool uses."""
    import math
    return math.hypot((lat - lat0) * 110_540.0,
                      (lon - lon0) * 111_320.0 * math.cos(math.radians(lat0)))



def contact_pairs_near(plan, ss: PP.SplitSet,
                       near: "tuple[float, float, float]",
                       step_m: float = 0.5, pads=(),
                       margin_m: float = 0.0) -> dict:
    """§16g's CROSS-BODY CONTACT CENSUS, BY PLACE — the instrument the
    scout ``hecat3split`` used to name HECA Terminal 3's defect (RULINGS
    2026-09-17s) and the bar owner RULINGS 2026-09-17x (1) states the
    airside floor in, promoted here on its SECOND use (RULINGS
    `7e90032`).

    The pack welds parts at ``[placement] contact_eps_m`` (2 mm); the cut
    may put two welded parts in DIFFERENT bodies, and each body is
    written at its own zero.  Every such pair is a seam the eye reads.
    This is a PROJECTION of the same split: it reads the plan's own
    ε-contact graph (``RebakePlan.contacts``, ``(pid, pid)``) and the
    bodies' published ``pids`` — nothing is re-derived and no geometry is
    re-parsed.  Restricted to pairs whose own parts stand within
    ``near[2]`` metres of ``near[:2]``, because an owner names a defect
    by coordinate.

    ``{"pairs", "over", "worst", "rows", "declared", "stop"}``: the pairs
    inside the radius, how many are written more than ``step_m`` apart,
    the worst step and the named rows.  FLAT-PAD §7 (spec-author RULINGS
    2026-09-30u): with ``pads`` a stepped pair whose two parts stand on
    DIFFERENT blocks of one cut unit and whose step equals that block
    difference ``|D_i - D_j|`` within ``margin_m``
    (``[building_pad] frontage_hold_margin_m``) is a DECLARED neck step
    (reported); every other stepped pair is a STOP — a body on the wrong
    block (``kind`` per row).  Bodies whose zero is OFF-SHEET are excluded — this
    tool never guesses a surface (§15 (5))."""
    import math as _m
    lat0, lon0, rad = near
    ml, mo = _ar._m_per_deg(lat0)
    part = {}
    for u in plan.units:
        for m in u.members:
            for q in m.parts:
                part[q.pid] = (m.resource, float(q.lat), float(q.lon))

    def _d(pid):
        r = part.get(pid)
        if r is None:
            return None
        return _m.hypot((r[1] - lat0) * ml, (r[2] - lon0) * mo)

    zero_of, name_of = {}, {}
    for sp in tuple(ss.all):
        for b in sp.bodies:
            if b.anchor.surface_z is None:
                continue
            z = float(b.anchor.surface_z) - float(b.anchor.y_zero)
            nm = f"{os.path.basename(sp.resource)} b{b.body_id}"
            for q in (b.pids or ()):
                zero_of[q] = z
                name_of[q] = nm
    from auto_patch_v2.airport.pad_block_seat import part_blocks
    from auto_patch_v2.model.planar import block_of
    blk = part_blocks(plan, pads) if pads else {}
    dat: dict = {}
    for p in pads or ():
        bb = block_of(p.ref)
        if bb is not None and p.z:
            dat.setdefault(bb, []).extend(float(v) for v in p.z)
    dat = {k: sorted(v)[len(v) // 2] for k, v in dat.items()}
    rows, n, worst = [], 0, 0.0
    n_decl = n_stop = 0
    for a, b in getattr(plan, "contacts", ()):
        if a not in zero_of or b not in zero_of:
            continue
        if name_of[a] == name_of[b]:
            continue
        da, db = _d(a), _d(b)
        if da is None or db is None or min(da, db) > rad:
            continue
        step = abs(zero_of[a] - zero_of[b])
        worst = max(worst, step)
        if step > step_m:
            n += 1
            ba, bb_ = blk.get(a), blk.get(b)
            kind = "STOP"
            if (ba is not None and bb_ is not None and ba[0] == bb_[0]
                    and ba[1] != bb_[1] and ba in dat and bb_ in dat
                    and abs(step - abs(dat[ba] - dat[bb_])) <= margin_m):
                kind = "declared"
            n_decl += kind == "declared"
            n_stop += kind == "STOP"
            rows.append({"a": name_of[a], "b": name_of[b],
                         "step_m": round(step, 3),
                         "site_m": round(min(da, db), 1), "kind": kind,
                         "blocks": [ba, bb_]})
        else:
            rows.append(None)
    pairs = sum(1 for r in rows if r is not None) + rows.count(None)
    rows = sorted((r for r in rows if r is not None),
                  key=lambda r: -r["step_m"])
    return {"pairs": pairs, "over": n, "worst": round(worst, 3),
            "rows": rows, "declared": n_decl, "stop": n_stop}


def census(ss: PP.SplitSet, sampler, band_m: float,
           rows_of: tuple[str, ...] = (),
           near: "tuple[float, float, float] | None" = None) -> dict:
    """§7: the float per ground-contact foot under the placement law.

    §15 (5) THE INSTRUMENT: this tool samples the GRADED SURFACE; the
    shipped plan samples the MESH.  An anchor or a foot standing on no
    graded face is marked OFF-SHEET and excluded from every comparison
    and every bar — it reads no surface here, the DEM governs there, and
    this tool does not open the DEM.  A body's dry-run number is evidence
    only on-sheet.

    A foot counts when it is a ground-contact foot OF THE BODY: within
    ``band_m`` (``[basin] contact_band_m``, the same band the plan itself
    picks a PART's feet with) of the body's own lowest foot.  The plan's
    ground verdict was taken per part against its contact STRUCTURE, and
    a structure is not a body — at LEMD ``Munoza-LEMD79`` body 0 carries
    a part founded at -1.36 and one at +26.9, and counting the upper
    one's feet censused a rooftop 28 m "off its ground".  Re-judging at
    body level is 10i's own rule one level up, with 10i's own band.

    Every body counts — the bodies of a placement that would be SPLIT and
    the single body of one that stays whole alike, because the law is the
    same for both: the placement is AGL, its origin lands on the surface
    at its anchor, and the foot floats by whatever the surface does
    between the two points.

    ``rows_of`` names placements (resource substrings — the owner's three
    LEMD rows, ``OldTerminal_FSX-LEMD38`` and friends) whose PER-BODY
    rows come back under ``"rows"``: the body's anchor, the feet counted,
    the worst foot signed and |Δ|, and the 0.3 m verdict.  They are read
    off THIS SAME pass — a second instrument over the same population is
    the census-wrapper defect (CLAUDE.md).

    ``near`` — ``(lat, lon, radius_m)`` — selects the SAME rows BY PLACE
    instead of by resource (lane ``v2padcluster``, 2026-09-14, promoted
    from the `v2heca331` scout's scratchpad `site.py` on its second use:
    the 14g attribution, then §16g (10)'s per-site bars).  The owner
    names a defect by coordinate, never by resource, and the resource a
    coordinate belongs to is exactly what an attribution does not know
    yet; the shapeIDs in a report go stale between builds while a
    coordinate does not.  The distance is the body's ANCHOR to the point
    (the anchor IS what the seat is written at), and the rows come back
    nearest first.  ``osm_site --at/--contains`` answers the other half
    of the same question — which emitted FACES cover the point — and is
    not re-spelled here."""
    bins: collections.Counter = collections.Counter()
    worst: list[tuple[float, str, float, float]] = []
    per_placement: collections.Counter = collections.Counter()
    by_class: dict[str, collections.Counter] = collections.defaultdict(
        collections.Counter)
    rows: list[dict] = []
    foot_floats: list[tuple] = []
    for s in ss.all:
        by_name = any(n in s.resource for n in rows_of)
        for b in s.bodies:
            named = by_name or (
                near is not None
                and _near_m(near[0], near[1], b.anchor.lat, b.anchor.lon)
                <= near[2])
            za = b.anchor.surface_z
            if not b.feet:
                if named:
                    rows.append({"resource": s.resource, "body": b.body_id,
                                 "body_class": b.body_class,
                                 "anchor": (b.anchor.lat, b.anchor.lon),
                                 "anchor_z": za, "y_zero": b.anchor.y_zero,
                                 "reason": b.anchor.reason, "feet": 0,
                                 "off_sheet": 0, "worst": None,
                                 "worst_abs": None, "within_0_3": None})
                continue
            row = {"resource": s.resource, "body": b.body_id,
                   "body_class": b.body_class,
                   "anchor": (b.anchor.lat, b.anchor.lon),
                   "anchor_z": za, "y_zero": b.anchor.y_zero,
                   "reason": b.anchor.reason, "feet": 0, "off_sheet": 0,
                   "worst": None, "worst_abs": None, "within_0_3": None}
            floor = min(f[2] for f in b.feet)
            for lat, lon, y in [f for f in b.feet if f[2] - floor <= band_m]:
                row["feet"] += 1
                if za is None:
                    bins["off-sheet"] += 1
                    by_class[b.body_class]["off-sheet"] += 1
                    row["off_sheet"] += 1
                    continue
                zf = sampler(lat, lon)
                if zf is None:
                    bins["off-sheet"] += 1
                    by_class[b.body_class]["off-sheet"] += 1
                    row["off_sheet"] += 1
                    continue
                signed = zf - (za + y - b.anchor.y_zero)
                foot_floats.append((s.resource, b.body_id, lat, lon, signed))
                d = abs(signed)
                key = ("<0.3" if d < 0.3 else "0.3-1" if d < 1.0
                       else "1-3" if d < 3.0 else ">3")
                bins[key] += 1
                # THE DIRECTION IS THE READ (memory band-lawful-displacement /
                # the skirt law): a foot the ground stands OVER is BURIED —
                # lawful, invisible; a foot ABOVE its ground FLOATS, and that
                # is the defect the eye reads.  The low-side anchor of 11e (2)
                # trades float for burial by construction, so a census that
                # only takes |Δ| cannot tell the two arms apart.
                if d >= 0.3:
                    bins["buried" if signed > 0 else "floating"] += 1
                by_class[b.body_class][key] += 1
                if d >= 0.3:
                    per_placement[s.resource] += 1
                worst.append((d, f"{s.resource} b{b.body_id} [{b.body_class}]", lat, lon))
                if row["worst_abs"] is None or d > row["worst_abs"]:
                    row["worst_abs"] = d
                    row["worst"] = signed
            if named:
                if row["worst_abs"] is not None:
                    row["within_0_3"] = row["worst_abs"] < 0.3
                rows.append(row)
    worst.sort(reverse=True)
    if near is not None:
        for r in rows:
            r["site_m"] = round(_near_m(near[0], near[1], *r["anchor"]), 2)
        rows.sort(key=lambda r: (r["site_m"], r["resource"], r["body"]))
    else:
        rows.sort(key=lambda r: (r["resource"], r["body"]))
    return {"bins": dict(bins), "worst": worst[:20], "rows": rows,
            "foot_floats": foot_floats,
            "feet": sum(v for k, v in bins.items()
                        if k not in ("buried", "floating")),
            "placements_over_0_3": len(per_placement),
            "by_class": {k: dict(v) for k, v in by_class.items()}}


def feet_in_unit(foot_floats, graded_doc: dict, unit: str,
                 site: "tuple[float, float, float] | None" = None) -> dict:
    """THE FEET AT A PAD (flat-pad spec v2 §6 A5, RULINGS 2026-09-30ae —
    lane ``hardhold128``'s scratchpad ``feet_site.py`` / ``feet_agg.py``
    promoted on their THIRD use, 7e90032): a PROJECTION of §7's own census
    pass (``census(...)["foot_floats"]``, the signed float of every judged
    ground-contact foot), never a second instrument.  Selects the feet
    standing inside the union of the emitted ``building`` faces of UNIT
    (``model.planar.unit_ref_of`` of the face ref — every block / piece of
    one footprint) and, with ``site = (lat, lon, radius_m)``, the feet
    within the radius of the coordinate.  Each selection: feet, within
    0.3 m, floating (≤ −0.3), buried (≥ +0.3), bodies within / sunk /
    floating (a body is within when every judged foot is), the worst
    foot signed with its coordinate and resource."""
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union
    from auto_patch_v2.model.planar import unit_ref_of
    V = {v[0]: (v[2], v[1]) for v in graded_doc["vertices"]}
    polys = [Polygon([V[i] for i in f["ring"]]).buffer(0)
             for f in graded_doc["faces"]
             if f.get("role") == "building" and len(f["ring"]) >= 3
             and unit_ref_of(str(f.get("ref", ""))) == unit]
    P = unary_union(polys) if polys else None

    def stat(sel):
        bodies: dict = collections.defaultdict(list)
        for r in sel:
            bodies[(r[0], r[1])].append(r[4])
        bw = sum(1 for v in bodies.values() if max(abs(x) for x in v) < 0.3)
        bs = sum(1 for v in bodies.values()
                 if min(v) >= 0.3 or (max(abs(x) for x in v) >= 0.3
                                      and sorted(v)[len(v) // 2] > 0))
        w = max(sel, key=lambda r: abs(r[4])) if sel else None
        return {"feet": len(sel),
                "within_0_3": sum(1 for r in sel if abs(r[4]) < 0.3),
                "floating": sum(1 for r in sel if r[4] <= -0.3),
                "buried": sum(1 for r in sel if r[4] >= 0.3),
                "bodies": len(bodies), "bodies_within": bw,
                "bodies_sunk": bs, "bodies_floating": len(bodies) - bw - bs,
                "worst": (None if w is None else
                          {"float": round(w[4], 3), "lat": w[2], "lon": w[3],
                           "resource": w[0]})}
    out = {"unit": unit, "pad_faces": len(polys),
           "pad": stat([r for r in foot_floats
                        if P is not None and P.contains(Point(r[3], r[2]))])}
    if site is not None:
        out["site"] = {"lat": site[0], "lon": site[1], "radius_m": site[2],
                       **stat([r for r in foot_floats
                               if _near_m(site[0], site[1], r[2], r[3]) <= site[2]])}
    return out


def seat_rows(b: _t.Any, pad: str = "        ") -> list[str]:
    """THE SEAT ROW (owner RULINGS 2026-10-01k Q1; issue #162) — one line
    per body the seat looked at, or none.

    It reads the body's own ``seat`` record and derives nothing: what the
    plan decided is what prints, so this report cannot disagree with the
    geometry the writer baked."""
    seat = getattr(b, "seat", None)
    if seat is None:
        return []
    verb = "BAKED" if seat.applied else "reported, NOT applied"
    out = [f"{pad}seat {verb}: tilt {seat.total_deg:.3f} deg "
           f"(pitch {seat.tilt_deg:+.3f}, roll {seat.roll_deg:+.3f}) over "
           f"{seat.feet} feet; worst foot {seat.residual_before_m:+.2f} -> "
           f"{seat.residual_max_m:+.2f} m"
           + ("  OVER TOLERANCE" if seat.over_tolerance else "")]
    out.append(f"{pad}  {seat.reason}")
    return out


def seat_tilt_lines(ss: _t.Any, *, cap_deg: float, tol_m: float,
                    top: int = 5) -> list[str]:
    """§8a Q1's own census: every body the seat looked at, what it did and
    what is left over — the block a reader checks the ruling against."""
    seats = [(b, b.seat) for s in ss.all for b in s.bodies
             if getattr(b, "seat", None) is not None]
    if not seats:
        return []
    applied = [q for q in seats if q[1].applied]
    over = [q for q in seats if q[1].over_tolerance]
    capped = [q for q in seats if not q[1].applied and q[1].over_tolerance]
    out = [f"\nSEAT TILT (10-01k Q1, cap {cap_deg:g} deg, foot tolerance "
           f"{tol_m:g} m): {len(seats)} post-feet bodies looked at, "
           f"{len(applied)} TILTED, {len(capped)} over the cap (reported), "
           f"{len(over) - len(capped)} tilted but still over tolerance "
           f"(reported, no block cut)"]
    if applied:
        worst_before = max(q[1].residual_before_m for q in applied)
        worst_after = max(q[1].residual_max_m for q in applied)
        out.append(f"    worst foot over the tilted bodies "
                   f"{worst_before:.2f} -> {worst_after:.2f} m; "
                   f"steepest tilt {max(q[1].total_deg for q in applied):.3f} deg")
    for b, st in sorted(seats, key=lambda q: -q[1].residual_before_m)[:top]:
        out.append(f"    {st.total_deg:6.3f} deg  "
                   f"{st.residual_before_m:+7.2f} -> {st.residual_max_m:+6.2f} m  "
                   f"{b.new_resource.split('/')[-1][:44]}")
    out.extend(tilted_kept_whole_rows(ss, top=top))
    return out


def tilted_kept_whole_rows(ss, *, top: int = 5) -> list[str]:
    """#232, REPORTED NOT DECIDED: the KEPT-WHOLE placements whose
    AUTHORED file carries ``TILTED`` / ``SLOPE_LIMIT``.

    Every file the stage WRITES loses both (``obj8_split``'s
    :data:`~auto_patch_v2.airport.obj8_split.SEAT_OWNED_DIRECTIVES`) --
    the stage owns the seat of what it writes.  A placement kept whole is
    NOT written, so X-Plane still seats it to the terrain normal under
    its anchor, which on a graded pad is the surface the stage just
    solved.  Whether it should is the owner's rule (#232); this prints
    the census the rule would be read off."""
    rows = getattr(ss, "tilted_kept_whole", ())
    if not rows:
        return []
    out = [f"\nTILTED KEPT WHOLE (#232, REPORTED — the owner rules this "
           f"case): {len(rows)} of {ss.counts.get('kept', 0)} kept-whole "
           f"placements carry a seat directive the stage did not write and "
           f"so did not strip"]
    for index, resource, directives in rows[:top]:
        out.append(f"    #{index} {resource.split('/')[-1][:44]}  "
                   f"{' '.join(directives)}")
    if len(rows) > top:
        out.append(f"    ... {len(rows) - top} more")
    return out


def feet_in_unit_lines(rep: dict) -> list[str]:
    def fmt(d):
        w = d["worst"]
        return (f"feet {d['feet']}: within0.3 {d['within_0_3']} floating "
                f"{d['floating']} buried {d['buried']} | bodies {d['bodies']}: "
                f"within {d['bodies_within']} sunk {d['bodies_sunk']} floating "
                f"{d['bodies_floating']}"
                + ("" if w is None else
                   f" | worst {w['float']:+.2f} @{w['lat']:.7f},{w['lon']:.7f} "
                   f"{os.path.basename(w['resource'])}"))
    out = [f"  {rep['unit']} pad ({rep['pad_faces']} face(s)) {fmt(rep['pad'])}"]
    if "site" in rep:
        s = rep["site"]
        out.append(f"    site {s['radius_m']:.0f} m of {s['lat']:.7f},{s['lon']:.7f} {fmt(s)}")
    return out


def base_profile_report(plan, *, pad_terrace_floor_m: float,
                        pad_frontage_m: float,
                        roof_support_fraction: float = 0.0,
                        contact_band_m: float = 0.0,
                        min_distinct_spacing_m: float = 0.0,
                        input_quantum_m: float = 0.0,
                        filter_sub: str = "") -> dict:
    """§1 (4) / §7 step 3 THE BASE-PROFILE READ, off the PLAN — the
    ``--base-profile`` report (spec §3 C21).

    IT RE-DERIVES NOTHING.  Every profile printed here is the record the
    pack read already published on ``Member.base_profile``
    (``obj8.ResourceCache.base_profile`` -> ``obj8_grade.profile_to_json``),
    decoded through the SAME codec the planar stage decodes with.  §6's
    STOP list names the alternative outright — *"any ``--base-profile``
    read that disagrees with the planar stage's published planes (two
    readers of one law)"* — and a second derivation here is the
    census-wrapper defect (RULINGS 2026-08-30l) in a reporting tool.  A
    plan written before the read (version < 11) therefore reports FEET
    with no plane and SAYS SO, rather than quietly reading the OBJ again.

    The two thresholds the roll-up needs are PASSED IN from their own
    existing law keys by the caller (``[terrace] pad_terrace_floor_m``
    the riser weld floor, ``[seam] pad_frontage_m`` the adjacency
    reach) — this tool holds no copy of a law number, as
    ``obj8_grade.base_profile`` holds none.

    THE UNIT ROLL-UP IS THE COMPOSED READ WHERE THE PLAN CAN CARRY IT,
    and the VERTICAL-ONLY UPPER BOUND where it cannot — ``composition``
    says which, per unit and for the report as a whole, and nothing
    guesses.

    §1 (3) folds the members of ONE §16g unit into one frame by each
    member's HEADING and PLAN TRANSLATION and re-runs the roof test there
    against the unit's own lower geometry.  A plan of version 12 or later
    carries ``Member.origin``, so this report composes exactly as the
    planar stage does — ONE implementation,
    ``placement_family.cluster_base_profile`` (§6's STOP: "any
    ``--base-profile`` read that disagrees with the planar stage's
    published planes (two readers of one law)").  An OLDER plan carries no
    origin; the roll-up is then each member's authored floor alone, which
    is the PER-MEMBER UPPER BOUND §1 (3) and §0 fact 10 name as "what a
    dry report reads" — a one-member unit is exact, a multi-member unit
    may read a plane the composed unit calls a ROOF (the HECA T3 risk §5
    A5 pre-registers, measured at 113 planes on ``unit:43``).
    """
    import sys as _sys
    _sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "src"))
    from auto_patch_v2.airport import obj8_grade as _bg

    units: list[dict] = []
    tally: dict[str, int] = {}
    for u in plan.units:
        mems = []
        for m in u.members:
            if filter_sub and filter_sub not in str(m.resource):
                continue
            prof = _bg.profile_from_json(m.base_profile)
            tally[prof.verdict] = tally.get(prof.verdict, 0) + 1
            mems.append({
                "id": m.id, "resource": m.resource,
                "heading_deg": float(m.heading_deg),
                "verdict": prof.verdict, "line": prof.line(),
                "planes": [{"y": float(pl.y), "area_m2": float(pl.area_m2),
                            "support_fraction": float(pl.support_fraction),
                            "trimmed_m2": float(pl.trimmed_m2)}
                           for pl in prof.planes],
                "offsets": [float(o) for o in prof.offsets],
                "risers": [[r.a, r.b, float(r.dy)] for r in prof.risers],
                "slope": [float(prof.slope[0]), float(prof.slope[1])],
                "residual_rms_m": float(prof.residual_rms_m),
                "feet": int(prof.feet), "feet_y": float(prof.feet_y),
                "floor_fraction": float(prof.floor_fraction),
                "published": bool(m.base_profile),
                "why": prof.why})
        if not mems:
            continue
        keep = [i for i, mm in enumerate(u.members)
                if not filter_sub or filter_sub in str(mm.resource)]
        how = ""
        if roof_support_fraction > 0.0:
            # §1 (3) THE COMPOSED READ, through the planar stage's OWN
            # implementation — never a second one here.
            from auto_patch_v2.airport.placement_family import (
                ProfileLaw, cluster_base_profile)
            rec, how = cluster_base_profile(
                u, keep,
                ProfileLaw(pad_terrace_floor_m=float(pad_terrace_floor_m),
                           pad_frontage_m=float(pad_frontage_m),
                           roof_support_fraction=float(roof_support_fraction),
                           contact_band_m=float(contact_band_m),
                           min_distinct_spacing_m=float(min_distinct_spacing_m),
                           input_quantum_m=float(input_quantum_m)))
            comp = _bg.profile_from_json(rec) if rec else None
        else:
            comp = None
        if comp is None:
            # the VERTICAL-ONLY roll-up: each member's authored floor is its
            # Delta-y stand-in into the unit (the same reading
            # PlanCluster.floors takes, §16g (10) (1)), and nothing else is
            # applied.
            # ``how`` "" = the composed read had NO base plane to compose
            # (§1 (3)'s "keeps today's law exactly"), which is the same
            # answer the dry roll-up gives: labelled so, never as a bound.
            how = how or ("no_base_plane" if roof_support_fraction > 0.0
                          else "vertical_only")
            floors = [min((pt.base_y for pt in u.members[i].parts), default=0.0)
                      for i in keep]
            y0 = min(floors) if floors else 0.0
            parts = [(_bg.profile_from_json(u.members[i].base_profile),
                      (0.0, float(min((pt.base_y for pt in u.members[i].parts),
                                      default=0.0) - y0), 0.0))
                     for i in keep]
            comp = _bg.compose_profiles(
                parts, pad_terrace_floor_m=float(pad_terrace_floor_m),
                pad_frontage_m=float(pad_frontage_m))
        units.append({
            "unit": u.id, "members": mems,
            "composition": how,
            "exact": how in ("composed", "no_base_plane") or len(mems) == 1,
            "verdict": comp.verdict, "line": comp.line(),
            "planes": [{"y": float(pl.y), "area_m2": float(pl.area_m2)}
                       for pl in comp.planes],
            "offsets": [float(o) for o in comp.offsets],
            "risers": [[r.a, r.b, float(r.dy)] for r in comp.risers]})
    hows = sorted({x["composition"] for x in units if x["composition"]})
    composed = bool(units) and all(
        x["composition"] in ("composed", "no_base_plane") for x in units)
    return {"units": units, "verdicts": tally,
            "plane_pads_expected": sum(max(0, len(x["planes"])) for x in units),
            "composition": ("composed" if composed
                            else "/".join(hows) or "vertical_only"),
            "note": ("every unit composed by heading + plan translation with "
                     "the roof test re-run (spec SS1 (3))" if composed else
                     "at least one unit read the PER-MEMBER UPPER BOUND (spec "
                     "SS1 (3)): no heading, no plan translation, no "
                     "lower_pts, so the roof test is NOT re-run on the "
                     "composed unit -- a one-member unit is exact")}


def base_profile_lines(rep: dict, top: int = 15) -> list[str]:
    """The printed form.  A unit is shown with its roll-up line and every
    member under it; ``~`` marks a roll-up that is NOT exact (more than
    one member, so the composition is owed to the planar stage)."""
    tally = ", ".join(f"{k} {v}" for k, v in sorted(rep["verdicts"].items()))
    out = [f"  base profile: {tally or '(no member read)'}",
           f"  roll-up: {rep['composition']} ({rep['note']})"]
    stepped = [u for u in rep["units"] if u["verdict"] == "stepped"]
    sloped = [u for u in rep["units"] if u["verdict"] == "sloped"]
    out.append(f"  units {len(rep['units'])}  stepped {len(stepped)}  "
               f"sloped {len(sloped)}  planes total {rep['plane_pads_expected']}")
    order = sorted(rep["units"],
                   key=lambda u: (-len(u["planes"]), -max(
                       (p["area_m2"] for p in u["planes"]), default=0.0)))
    for u in order[:top]:
        mark = " " if u["exact"] else "~"
        out.append(f"  {mark}{u['unit']}: {u['line']}"
                   + (f"  offsets {['%+.2f' % o for o in u['offsets']]}"
                      if len(u["offsets"]) > 1 else ""))
        for m in u["members"]:
            flag = "" if m["published"] else "  (plan predates the base read)"
            out.append(f"      {os.path.basename(m['resource'])}: "
                       f"{m['line']}{flag}")
    return out


def admit_skipped(plan, pack_root: str, dsftool: str | None,
                  elevated_base_m: float, foot_band_m: float,
                  thickness_m: float, input_quantum_m: float):
    """§16 (1) OFFLINE: put the resources the plan SKIPPED for the seat-era
    thickness gate back into the population, so a dry run can measure the
    switch the engine makes at LOAD.

    The engine needs nothing like this — ``pack_partition._build_member``
    admits the member when ``[rebake] placement = "agl"``, and the plan a
    build writes already carries it.  But a plan ALREADY WRITTEN (the
    app's ``o4_v2_rebake_<ICAO>.json``) dropped those resources before the
    units were built, and no replay can invent what the partition never
    read.  So the rows are read back from the pack's own DSF and each
    resource's components become a member's parts — one part per
    component, the plan's own frame, no contact graph (these resources
    touch nothing: that is why the gate caught them).  The CONTACT-based
    carrier path is therefore unavailable to them here and the plan
    OVERLAP path, which §15 (1) ranks first, is not.

    Returns ``(plan, rows admitted, resources admitted)``."""
    import dataclasses as dcls
    import tempfile

    from auto_patch.dsf_reader import _dsftool_path
    from auto_patch_v2.airport import dsf as _dsf
    from auto_patch_v2.airport import dsf_write as _dw
    from auto_patch_v2.airport import line_object as _lo
    from auto_patch_v2.airport import placement_carrier as PC
    from auto_patch_v2.law import Law as _Law
    from auto_patch_v2.model.rebake import Member, Part, Unit
    _rb = _lo.line_law(_Law.load())

    want = {res for res, why in plan.skipped if why.startswith(PC.THICKNESS_SKIP)}
    if not want:
        return plan, 0, 0
    import glob
    dsfs = sorted(glob.glob(os.path.join(pack_root, "Earth nav data", "*", "*.dsf"))
                  + glob.glob(os.path.join(pack_root, "Earth nav data", "*.dsf")))
    if not dsfs:
        raise SystemExit(f"--admit-skipped: no DSF under {pack_root}/Earth nav data")
    work = tempfile.mkdtemp(prefix="o4_admit_")
    text = os.path.join(work, "pristine.text")
    _dw.dump(_dw.pristine_dsf_path(dsfs[0]), text, dsftool or _dsftool_path())
    dump = _dsf.read_dump(text)
    # §51 (6) / RULINGS 2026-10-02v (4) (issue #222): the quantum the BUILD
    # reads the pack under, handed down from the caller's law through
    # ``frame_entry.quantum`` — a dry run that measures the engine's switch
    # must read the same snapped geometry the engine does.
    cache = obj8.ResourceCache(thickness_m, input_quantum_m)
    units = {(round(u.anchor[0], 9), round(u.anchor[1], 9)): [ui, list(u.members)]
             for ui, u in enumerate(plan.units)}
    extra: dict[tuple, list] = {}
    pid = 10_000_000
    rows = res_n = 0
    seen: set[tuple] = set()
    for row_ix, q in enumerate(dump.placements):
        if q.def_path not in want:
            continue
        rows += 1
        key = (round(q.lat, 9), round(q.lon, 9))
        if (key, q.def_path) in seen:
            continue                    # one bake per resource per anchor
        seen.add((key, q.def_path))
        path = os.path.join(pack_root, q.def_path.replace("\\", "/"))
        if not os.path.isfile(path):
            continue
        try:
            geom = obj8.parse_obj8(path)
            comps = cache.components(path)
        except (OSError, ValueError):
            continue
        if not comps:
            continue
        v = geom.vertices
        parts = []
        for ci, comp in enumerate(comps):
            ids = np.unique(np.asarray(comp.tris).reshape(-1))
            xs, ys, zs = v[ids, 0], v[ids, 1], v[ids, 2]
            lls = [PP.authored_latlon(float(x), float(z), q.lat, q.lon,
                                      q.heading_deg) for x, z in zip(xs, zs)]
            las = [c[0] for c in lls]
            los = [c[1] for c in lls]
            cla, clo = PP.authored_latlon(float(comp.cx), float(comp.cz),
                                          q.lat, q.lon, q.heading_deg)
            lo_y = float(ys.min())
            # §16 (1): these resources have NO genuine solid, so they are
            # FOOTLESS by construction — their thin panels are not ground
            # contacts (the engine strips the same feet at load)
            feet: tuple = ()
            pid += 1
            # 10bb's LINE verdict, per component — the partition runs it
            # at load and the admission must too, or a 50 m VOR marker
            # pole reads as a solid body with three feet 50 m down
            try:
                is_line = _lo.is_line_shaped(geom, comp, _rb)
            except Exception:
                is_line = False
            parts.append(Part(pid=pid, comp=ci, line=is_line,
                              lat=cla, lon=clo, base_y=lo_y,
                              area_m2=PC.box_area_m2((min(las), min(los),
                                                      max(las), max(los))),
                              box=(min(las), min(los), max(las), max(los)),
                              feet=feet))
        if not parts:
            continue
        res_n += 1
        # the member id IS the DSF ROW INDEX (``placement_plan._index_of``
        # reads it, and the writer matches the plan's index against the
        # dump's row): a synthetic id collides with a real placement and
        # the DSF edit refuses
        m = Member(id=f"dsf:obj{row_ix}", resource=q.def_path, authored_path=path,
                   live_path=path, heading_deg=q.heading_deg, parts=tuple(parts))
        if key in units:
            units[key][1].append(m)
        else:
            extra.setdefault(key, []).append(m)
    new_units = []
    for ui, u in enumerate(plan.units):
        key = (round(u.anchor[0], 9), round(u.anchor[1], 9))
        ms = units.get(key, [ui, list(u.members)])[1] if key in units else list(u.members)
        new_units.append(dcls.replace(u, members=tuple(ms)))
    for key, ms in sorted(extra.items()):
        new_units.append(Unit(f"unit:{len(new_units)}", key, 0.0, tuple(ms)))
    admitted = {r for r, _w in plan.skipped if r in want and r in
                {m.resource for u in new_units for m in u.members}}
    skipped = tuple((r, w) for r, w in plan.skipped if r not in admitted)
    return dcls.replace(plan, units=tuple(new_units),
                        skipped=skipped), rows, res_n


def msl_census_rows(dump, plan, ss, sampler, tol_m: float):
    """§16g (5) as amended (owner RULINGS 2026-09-14bo), read DRY: the
    per-placement ``OBJECT_MSL`` seats the writer would emit, and how far
    each one stands off the DESIGN SURFACE AT ITS OWN FEET.

    Returns ``(seats, counts, offs)`` — ``offs`` being ``elevation −
    surface(lat, lon)`` per seat, which is the number 14bo's bar is stated
    in (677 rows over 0.5 m at LEMD 1.0.336).  It is NOT zero by
    construction even under the amended law: a row standing on the unit's
    pad, on a deck, or carrying an authored offset is lawfully off its own
    feet by exactly that offset."""
    from auto_patch_v2.airport import footprint_unit as _fu
    from auto_patch_v2.law import Law as _L2
    _flat = getattr(plan, "flat", None)
    counts: dict = {}
    seats = _fu.msl_seats_for_dump(
        dump, plan, ss.unit_seats, sampler, "", frozenset(),
        tol_m=tol_m, authored_ground=(None if _flat is None else _flat.z0_m),
        counts=counts)
    offs = []
    for m in seats:
        z = sampler(m.lat, m.lon)
        offs.append(None if z is None else float(m.elevation) - float(z))
    counts.update(_fu.multi_anchor_census(dump, plan, seats, frozenset(),
                                          ss.unit_seats))
    return seats, counts, offs


def _rider_census(a, dump, sampler, tol: float) -> None:
    """Issue #31: the RIDERS the writer seats, from the SAME
    ``riders.riders_for_dump`` call (through ``tools/jetway_rider_census``,
    the promoted instrument — never a second census), and with
    ``--rows-near`` the riders standing within R of the site (default
    60 m): which are left on their own ground, which carry an
    ``OBJECT_MSL`` row, and each one's terrain against its pad datum."""
    import jetway_rider_census as _JRC
    from auto_patch_v2.law import Law as _L2
    with open(a.graded, encoding="utf-8") as fh:
        doc = json.loads(fh.read())
    law = _L2.load()
    rep = _JRC.census(doc, dump, sampler, tol_m=tol, names="",
                      gate_m=float(law.tables.emit.design.jetway_strip_m))
    near = None
    if a.rows_near:
        q = [float(v) for v in a.rows_near.split(",")]
        near = (q[0], q[1], q[2] if len(q) == 3 else 60.0)
    print("\nRIDERS (jetway-strip spec §4, issue #31)")
    _JRC.print_report(rep, names="", strip=False, near=near)


def _msl_census(a, plan, ss, sampler) -> None:
    from auto_patch_v2.airport import dsf as _dsf
    from auto_patch_v2.law import Law as _L2
    dump = _dsf.read_dump(a.dsf_dump)
    tol = float(_L2.load().tables.emit.design.hard_tol_m)
    _rider_census(a, dump, sampler, tol)
    seats, counts, offs = msl_census_rows(dump, plan, ss, sampler, tol)
    print("\n§16g (5) PER-PLACEMENT OBJECT_MSL (RULINGS 2026-09-14bo), "
          f"from {os.path.basename(a.dsf_dump)}")
    print(f"  rows written: {len(seats)}")
    for k in sorted(counts):
        print(f"    {k}: {counts[k]}")
    have = [o for o in offs if o is not None]
    if have:
        over = [(abs(o), s) for o, s in zip(offs, seats) if o is not None
                and abs(o) > 0.5]
        over.sort(key=lambda t: -t[0])
        print(f"  |elevation − the surface at its own feet| > 0.5 m: "
              f"{len(over)} of {len(have)} (> 1 m: "
              f"{sum(1 for o in have if abs(o) > 1.0)})")
        for d, s in over[:15]:
            print(f"    {d:+7.2f} m  {s.resource.split('/')[-1][:46]:46s} "
                  f"{s.lat:.7f},{s.lon:.7f}  why={s.why}")
    for line in authored_rows_lines(dump, plan, ss, sampler,
                                    getattr(plan, "pack_root", "") or ""):
        print(line)


def authored_rows_lines(dump, plan, ss, sampler, pack_root: str = "") -> list[str]:
    """§18 (3) (b) ON THE DSF: the rows an AUTHORED-TO-THE-CUT seat keeps,
    read off the SAME ``placement_write.dump_rows`` call the writer makes —
    one line per kept row with the elevation column it keeps, and what the
    writer would do to it (nothing).  Module-level so the twin reads the
    lines the report prints."""
    from auto_patch_v2.airport import authored_seat as _as
    from auto_patch_v2.airport import ground_frame_riders as _gfr
    from auto_patch_v2.airport import placement_write as PW
    from auto_patch_v2.law import Law as _L2
    splits, _kept = PP.to_placement_records(ss)
    conv, msl, riders, counts = PW.dump_rows(
        dump, plan, ss, splits, sampler, pack_root,
        tol_m=float(_L2.load().tables.emit.design.hard_tol_m),
        keep_tol_m=float(_L2.load().tables.structures.placement
                         .authored_keep_tol_m),
        feet_tol_m=float(_L2.load().tables.structures.placement.split_tol_m),
        elevated_m=float(_L2.load().tables.structures.rebake.elevated_base_m),
        ground_rider_law=_gfr.law_of(_L2.load().tables.structures.placement))
    kept = sorted(_as.kept_rows(getattr(plan, "authored_seats", ()) or ()))
    touched = ({c.index: "CONVERTED to on-ground" for c in conv}
               | {m.index: f"SEATED at OBJECT_MSL {m.elevation:+.3f}" for m in msl}
               | {r.index: "seated as a RIDER" for r in riders})
    out = [f"\nAUTHORED ROWS (spec §18 (3) (b)): {len(kept)} row(s) keep the author's "
           f"seat ({counts.get('authored_rows_kept', 0)} carry an elevation column); "
           f"{counts.get('conversions', 0)} other row(s) convert to on-ground"]
    for i in kept:
        if not 0 <= i < len(dump.placements):
            out.append(f"  row {i}: NOT IN THE DUMP")
            continue
        p = dump.placements[i]
        elev = "" if p.elevation is None else f" {p.elevation:+.3f}"
        out.append(f"  row {i}: {p.kind}{elev}  {p.def_path}  -> "
                   f"{touched.get(i, 'kept as authored')}")
    feet = [m for m in msl if m.why == "geometry_feet"]
    out.append(f"FEET SEATS (owner answer 48, #1102): {len(feet)} converted "
               f"OBJECT_MSL row(s) seated by their geometry's feet")
    for m in feet:
        z = sampler(m.lat, m.lon)
        lift = "" if z is None else f" (drape at origin {float(z):.3f}, {m.elevation - float(z):+.2f})"
        out.append(f"  row {m.index}: OBJECT_MSL {m.elevation:.3f}{lift}  {m.resource}")
    return out


def print_footless(c: _t.Mapping[str, _t.Any]) -> None:
    """§13 (3) / §14 (1) / §16 (3) / §16g (11): the FOOTLESS classes of one
    plan's counts.

    A module-level printer so the twins can read the exact lines the
    report prints (``tests/auto_patch_v2/test_v2jetways31.py``) instead
    of re-deriving them, which is the census-wrapper defect CLAUDE.md
    names."""
    print(f"  footless placements: {c.get('footless', 0)} "
          f"({c.get('footless_carried', 0)} carried by a footed body of their "
          f"unit, {c.get('footless_no_carrier', 0)} with no footed body in the "
          f"unit at all, {c.get('footless_carrier_kept_whole', 0)} onto a "
          f"carrier still on its authored row); plan-overlap bound "
          f"{c.get('bodies_plan_bound', 0)} "
          f"body group(s), {c.get('basin_bodies_bound', 0)} basin resource(s) "
          f"made one file (§14)")
    # issue #31 (§16g (11)): the footless pieces THE UNIT carries — no
    # footed body of the plan would (a terminal on its pad is refused by
    # §16a (2)), and §16 (3) wrote them at the ground under their own
    # footprint, which is the jetway separating from its terminal.
    print(f"  §16g (11) footless pieces carried by their UNIT's datum "
          f"(issue #31): {c.get('footless_carried_by_unit', 0)} "
          f"({c.get('footless_unit_carry_by_pid', 0)} by part id, "
          f"{c.get('footless_unit_carry_within', 0)} within the unit's "
          f"footprint, {c.get('footless_unit_carry_frontage', 0)} on its "
          f"frontage)")


def _plan_dsf(dsfs: list, plan) -> str:
    """The pack DSF of the tile the plan's units stand in (a pack serving
    several tiles — LFPG's +48+002 / +49+002 — wrote the FIRST one, and
    the airport's own DSF went unwritten; #1214 round 3)."""
    import math
    lats = sorted(float(u.anchor[0]) for u in plan.units)
    lons = sorted(float(u.anchor[1]) for u in plan.units)
    if lats:
        la, lo = math.floor(lats[len(lats) // 2]), math.floor(lons[len(lons) // 2])
        name = f"{la:+03d}{lo:+04d}.dsf"
        for d in dsfs:
            if os.path.basename(d) == name:
                return d
    return dsfs[0]


def _write_pack(a, plan, ss, sampler) -> None:
    """THE WRITE HALF into a pack COPY (11e (3)) — the same order the
    engine runs (``airport/placement_write.apply_plan``), never a second
    one."""
    import glob
    import tempfile

    from auto_patch.dsf_reader import _dsftool_path
    from auto_patch_v2.airport import dsf as _dsf
    from auto_patch_v2.airport import dsf_write as _dw
    from auto_patch_v2.airport import placement_carrier as PC
    from auto_patch_v2.airport import placement_write as PW
    from auto_patch_v2.law.tables import law_tables_digest

    root = os.path.abspath(a.write_pack)
    dsfs = sorted(glob.glob(os.path.join(root, "Earth nav data", "*", "*.dsf"))
                  + glob.glob(os.path.join(root, "Earth nav data", "*.dsf")))
    if not dsfs:
        raise SystemExit(f"no DSF under {root}/Earth nav data")
    dsf_path = _plan_dsf(dsfs, plan)
    tool = a.dsftool or _dsftool_path()
    work = tempfile.mkdtemp(prefix="o4_split_write_")
    src = _dw.pristine_dsf_path(dsf_path)          # the ONE resolver (11m)
    dump_text = os.path.join(work, os.path.basename(dsf_path) + ".text")
    _dw.dump(src, dump_text, tool)
    dump = _dsf.read_dump(dump_text)
    splits, kept = PP.to_placement_records(ss)
    from auto_patch_v2.model.placement import PlacementPlan, Provenance
    # THE ROW HALF — conversions, §16g (5) rows, riders, and the rows an
    # AUTHORED-TO-THE-CUT seat keeps (§18) — through the SAME
    # ``placement_write.dump_rows`` the engine's ``build_plan`` calls: this
    # tool once carried its own copy and silently dropped the §16g (5)
    # rows ("0 rows still carry an elevation" on a run that owed 4,846),
    # then the riders (issue #31, lane ridercensus).
    from auto_patch_v2.law import Law as _L2
    _law2 = _L2.load()
    with open(a.graded, encoding="utf-8") as _fh:
        _gd = json.loads(_fh.read())
    from auto_patch_v2.airport.placement_read import pads_rims_from_graded_doc
    _pads, _ = pads_rims_from_graded_doc(_gd)
    _strips = tuple((_gd.get("provenance") or {}).get("jetway_strips") or ())
    conversions, msl, riders, _rows = PW.dump_rows(
        dump, plan, ss, splits, sampler, root,
        tol_m=float(_law2.tables.emit.design.hard_tol_m), pads=_pads,
        jetway_strips=_strips,
        gate_m=float(_law2.tables.emit.design.jetway_strip_m),
        keep_tol_m=float(_law2.tables.structures.placement.authored_keep_tol_m),
        feet_tol_m=float(_law2.tables.structures.placement.split_tol_m),
        # RULINGS 2026-11-10i (#1977): approach-light sets off runway ends
        runway_ends=tuple((_gd.get("provenance") or {}).get("runway_ends") or ()),
        approach_reach_m=float(_law2.tables.runway_ends.approach_reach_m),
        approach_heading_deg=float(_law2.tables.runway_ends.peer_parallel_deg))
    counts = dict(ss.counts)
    counts.update(_rows)
    pl = PlacementPlan(icao=plan.icao, pack_name=os.path.basename(root),
                       pack_root=root, dsf_path=dsf_path,
                       dsf_backup_path=dsf_path + ".anchor_bak",
                       provenance=Provenance("", "", str(
                           law_tables_digest().get("sha256") or ""), counts),
                       conversions=conversions, splits=splits, kept=kept,
                       msl_seats=msl, riders=riders,
                       jetway_strips=tuple(dict(j) for j in _strips))
    files = tuple(f for s in ss.splits for f in s.files)
    res = PW.apply_plan(pl, files, tool, patch_dir=a.patch_dir or root,
                        work_dir=work)
    print(f"\nWRITE HALF into {root}:")
    print(f"  {len(res.files_written)} cut file(s) written; DSF rewritten "
          f"(backup {'created' if res.dsf.backup_created else 'reused'}: "
          f"{os.path.basename(res.dsf.backup_path)}); round trip "
          f"{'OK' if res.dsf.report.ok else 'FAILED: ' + '; '.join(res.dsf.report.findings[:3])}")
    print(f"  plan -> {res.plan_path}")
    # §16c (5): THE BAR INSTRUMENT IS THE WRITTEN FRAME — the same
    # census ``--torn-seams`` prints, on the pack this call just wrote.
    _torn = PC.census_torn_seams([q.to_dict() for q in splits], root)
    for line in PC.cockpit_block_lines(PC.cockpit_block(
            splits=[q.to_dict() for q in splits], torn=_torn)):
        print(line)
    for line in PC.census_torn_seams_lines(_torn):
        print(line)
    # §16d (1): AND THE OTHER WRITTEN-FRAME BAR — is every written
    # triangle inside the box the plan published for its body?
    for line in PC.census_outside_box_lines(
            PC.census_outside_box([q.to_dict() for q in splits], root)):
        print(line)
    # THE READ-BACK: the written DSF dumped again must carry every new
    # placement, on its own new OBJECT_DEF
    back = os.path.join(work, "readback.text")
    _dw.dump(dsf_path, back, tool)
    d2 = _dsf.read_dump(back)
    want = set(pl.new_resources())
    have = set(d2.object_defs)
    rows = sum(1 for q in d2.placements if q.def_path in want)
    # §15 (4): the DUPLICATE ROWS.  A resource whose pristine DSF carries
    # two identical rows is ONE placement to the split; before this lane
    # one of them survived, drawing the whole un-split object at the
    # datum (LEMD: 19 `Airport_Cargo` resources).  Read on the WRITTEN
    # DSF, against the pristine rows the plan replaced.
    with open(dump_text, encoding="latin-1", errors="replace") as fh:
        pri = fh.read().splitlines(keepends=True)
    dups = _dw.duplicate_rows(pri, {s.placement.index for s in splits})
    n_before = sum(len(v) for v in dups.values())
    want_gone = {(s.placement.resource, round(s.placement.lon, 7),
                  round(s.placement.lat, 7)) for s in splits}
    survive = sum(1 for q in d2.placements
                  if (q.def_path, round(q.lon, 7), round(q.lat, 7)) in want_gone)
    print(f"  §15 (4) duplicate rows of a SPLIT placement: {n_before} in the "
          f"pristine DSF; surviving after the write: {survive} (bar 0)"
          + ("" if not survive else "   *** §15 (4) VIOLATED ***"))
    print(f"  read back: {len(d2.placements)} placement(s), "
          f"{len(want & have)}/{len(want)} new OBJECT_DEF(s) present, "
          f"{rows} row(s) on them; "
          f"{sum(1 for q in d2.placements if q.kind != 'OBJECT')} row(s) carry an "
          f"elevation ({len(pl.msl_seats)} of them written by §16g (5) — a "
          f"placement whose unit datum is not the terrain at its anchor; the "
          f"rest are a defect)")


def main() -> int:
    """The entry, under the SHARED-REPO WRITE GUARD (see the import
    block): nothing this tool does is authorised to write the shared
    data repo, so the guard refuses at the call site and the before /
    after snapshot backstops what no Python-level guard can see."""
    from shared_repo_guard import (SharedRepoWriteGuard,  # noqa: E402
                                   report_unauthorised_writes,
                                   require_no_unauthorised_writes,
                                   shared_repo_snapshot, snapshot_diff)
    before = shared_repo_snapshot()
    guard = SharedRepoWriteGuard(set(), os.getcwd())
    try:
        with guard:
            rc = _main()
    finally:
        # the audit runs even when the run raised: a replay that died
        # halfway has still changed the corpus every other lane reads
        changes = snapshot_diff(before, shared_repo_snapshot())
        offenders = report_unauthorised_writes(changes, set(), None)
    if guard.blocked:
        print(f"\n  shared-repo writes REFUSED at the call site: "
              f"{len(guard.blocked)}")
        for b in list(guard.blocked)[:10]:
            print(f"    {b}")
    require_no_unauthorised_writes(offenders, entry="obj8_split_report")
    return rc


def _main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan", help="<ICAO>.rebake.json (or o4_v2_rebake_<ICAO>.json)")
    ap.add_argument("--graded", default="", help="<ICAO>.graded.json "
                    "(required unless --torn-seams)")
    ap.add_argument("--mesh", default="", metavar="Data+XX-YYY.mesh",
                    help="sample the BUILT MESH instead of the graded "
                         "surface's Delaunay — the terrain the app's own "
                         "placement stage seated on (engine_v2."
                         "mesh_placement_sampler, the same adapter); the "
                         "graded document still supplies the pads, rims, "
                         "decks and face roles.  A body of one building on "
                         "ground that slopes under it (#625) is visible "
                         "only here")
    ap.add_argument("--write-into", default="", help="write the cut files here and "
                                                     "parse each back (scratch only)")
    ap.add_argument("--json", default="", help="write the whole report here")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--filter", default="", help="only placements whose resource "
                                                 "contains this")
    ap.add_argument("--airside-floor", action="store_true",
                    help="arm §16g (2) as amended by owner RULINGS "
                         "2026-09-17x (1) — the graded airside surface as "
                         "a FLOOR under every unit member ([placement] "
                         "airside_floor, which ships false)")
    ap.add_argument("--contact-pairs", default="", metavar="LAT,LON[,R]",
                    help="the CROSS-BODY CONTACT census by place: pack "
                         "contacts (2 mm) whose two parts landed in "
                         "different bodies, and how far apart the two "
                         "bodies are written (17s's instrument, 17x's bar)")
    ap.add_argument("--rows-near", default="", metavar="LAT,LON[,R]",
                    help="the SAME per-body rows as --rows, selected by "
                         "PLACE: every body whose ANCHOR is within R "
                         "metres (default 40) of LAT,LON, nearest first. "
                         "The owner names a site by coordinate and the "
                         "shapeIDs go stale between builds")
    ap.add_argument("--rows", default="", help="comma-separated resource "
                    "substrings whose PER-BODY census rows are printed by "
                    "name (anchor, feet, worst foot, the 0.3 m verdict) — "
                    "the owner's named sites, e.g. "
                    "'OldTerminal_FSX-LEMD38,OldTerminal_FSX-LEMD84'")
    ap.add_argument("--split-tol", type=float, default=None,
                    help="override [placement] split_tol_m (the body-coarsening "
                         "and anchor-admission tolerance, 11e)")
    ap.add_argument("--write-pack", default="", help="a pack COPY to apply the whole "
                                                     "write half into (11e (3))")
    ap.add_argument("--patch-dir", default="", help="where o4_v2_placement_<ICAO>.json "
                                                    "lands (default: --write-pack)")
    ap.add_argument("--dsftool", default=None, help="DSFTool binary (default: the "
                                                    "bundled one v1 resolves)")
    ap.add_argument("--line-segment", type=float, default=None,
                    help="override [placement] line_segment_m (the line-object "
                         "segment station span, 11f (2); 0 disarms the cut)")
    ap.add_argument("--admit-skipped", default="", help="a pack ROOT: put the "
                    "resources this plan skipped for the SEAT-era thickness "
                    "gate back into the population (§16 (1)) by reading their "
                    "rows from the pack's own DSF — what a build's plan now "
                    "carries by itself, for a plan written before §16")
    ap.add_argument("--contents-min-fraction", type=float, default=None,
                    help="S6 (#30/#10): override [placement] "
                         "contents_min_fraction (0 = the pre-S6 arm)")
    ap.add_argument("--coarsen-reach", type=float, default=None,
                    help="override [placement] coarsen_reach_m (§16b (1)'s "
                         "PLAN CONTIGUITY: two bodies of one placement join "
                         "one file only within this; 0 disarms it)")
    ap.add_argument("--torn-seams", default="", help="a pack ROOT whose "
                    "WRITTEN files this plan describes: print §16c (5)'s "
                    "TORN-SEAM CENSUS over them and exit.  The plan "
                    "argument is then the WRITTEN plan "
                    "(o4_v2_placement_<ICAO>.json), not the rebake plan, "
                    "and --graded is not read")
    ap.add_argument("--contact-eps", type=float, default=None,
                    help="override [placement] contact_eps_m (§16c (6): "
                         "components of one resource within this bind into "
                         "ONE rigid body; 0 disarms the distance test)")
    ap.add_argument("--rigid-reach", type=float, default=None,
                    help="override [placement] rigid_reach_m (§16c (7): "
                         "SOLID components of one resource within this chain "
                         "into ONE rigid cluster; 0 disarms the reach)")
    ap.add_argument("--motion-rows", default="", help="write §17's per-body "
                    "projection here as JSON ((E), RULINGS 2026-09-12ap): one "
                    "row per WRITTEN body with its anchor, class, anchor "
                    "reason and every ground-contact foot (lat/lon/authored "
                    "y/surface z/face role/on-pavement/float) — the rows "
                    "``census_motion`` itself reads, never a second census")
    ap.add_argument("--dsf-dump", default="", help="an EXISTING DSFTool text "
                    "dump of the pack's DSF: print §16g (5)'s per-placement "
                    "OBJECT_MSL census (RULINGS 2026-09-14bo) from the same "
                    "``footprint_unit.msl_seats_for_dump`` call the writer "
                    "makes — where each row's base came from and how far its "
                    "elevation stands off the design surface at its own feet. "
                    "READ-ONLY: nothing is written and no DSF is decoded")
    ap.add_argument("--feet-in", action="append", default=[],
                    metavar="UNIT[@LAT,LON[,R]]",
                    help="flat-pad spec v2 §6 A5: the §7 feet standing inside "
                    "the emitted building faces of UNIT (every block of one "
                    "footprint), and with @LAT,LON[,R] (R default 60 m) the "
                    "feet within R of the site — a projection of the SAME "
                    "census pass (repeatable)")
    ap.add_argument("--no-seat-tilt", action="store_true",
                    help="disarm the SEAT TILT (owner RULINGS 2026-10-01k Q1, "
                    "issue #162: a FEET-verdict post base over a graded apron "
                    "is seated by baking a pitch/roll into its body mesh) and "
                    "report the pre-tilt bodies — the matched arm for "
                    "measuring what the seat changed")
    ap.add_argument("--base-profile", action="store_true",
                    help="building-base-profile spec §1 (4) / §7 step 3 (C21): "
                    "per unit and per member the BASE PROFILE the pack read "
                    "published — the verdict (flat/stepped/sloped/feet), the "
                    "base planes with their areas and offsets, the risers, and "
                    "a sloped base's own gradient. Re-derives NOTHING: it "
                    "decodes Member.base_profile through the same codec the "
                    "planar stage decodes with (§6's STOP: two readers of one "
                    "law). The unit roll-up is the VERTICAL-ONLY dry read — "
                    "the per-member upper bound §1 (3) names — so a unit of "
                    "one member is exact and a multi-member unit may lose a "
                    "plane to the roof test once the planar stage composes it")
    ap.add_argument("--drape", action="store_true",
                    help="owner RULINGS 2026-10-14d (1): read the base slabs "
                         "over sloping ground on --graded (airport/slab_drape) "
                         "and cut them DRAPED, as the shipped stage does; with "
                         "--write-into the draped files parse back draped")
    ap.add_argument("--no-cut", action="store_true",
                    help="body counts only — do not cut any OBJ8")
    ap.add_argument("--foreign", nargs="*", default=None, metavar="PLAN",
                    help="§9a (#2063 round 3): the airport's SIBLING rebake "
                         "plans (main + companions) whose parts block an "
                         "isolated share, as the app passes them; without it "
                         "the isolation is read within this plan only")
    ap.add_argument("--zero-diff", metavar="BASE.json",
                    help="§9a census: this run's --json against a BASE run's "
                         "--json (another src) — every body whose zero moves "
                         "more than 0.1 m, per component, with its resource "
                         "and anchor, and the file-count change")
    ap.add_argument("--zero-diff-move", type=float, default=0.1, metavar="M",
                    help="§9a A1: the move --zero-diff lists (default 0.1 m; "
                         "0.01 is the frozen-election bar for a body no share "
                         "holds)")
    ap.add_argument("--units-with", metavar="SUBSTR",
                    help="PARTIAL PLAN (lane basins526, 2026-10-10): keep only "
                    "the plan units holding a member whose resource contains "
                    "SUBSTR before the plan stage runs — seconds instead of "
                    "the whole pack's ten minutes when iterating one unit's "
                    "body formation or anchors. The plan-wide counts and the "
                    "census are then PARTIAL and say so; cross-unit contacts "
                    "to dropped units are dropped with them")
    a = ap.parse_args()

    if a.torn_seams:
        from auto_patch_v2.airport import placement_carrier as PC
        # §16c (5): the WRITTEN frame, read on the files themselves —
        # no surface, no cut, no law: the pack and the plan that wrote it.
        written = json.loads(open(a.plan, encoding="utf-8").read())
        root = os.path.abspath(a.torn_seams)
        c = PC.census_torn_seams(written.get("splits", ()), root)
        ob = PC.census_outside_box(written.get("splits", ()), root)
        print(f"written-frame census of {written.get('icao', '?')} over {root}")
        for line in PC.cockpit_block_lines(PC.cockpit_block(
                splits=written.get("splits", ()), torn=c)):
            print(line)
        for line in PC.census_torn_seams_lines(c):
            print(line)
        for line in PC.census_outside_box_lines(ob):
            print(line)
        from row_frame_census import (census_row_frame,
                                      census_row_frame_lines)
        rf = census_row_frame(written.get("splits", ()), root)
        for line in census_row_frame_lines(rf):
            print(line)
        if a.json:
            with open(a.json, "w", encoding="utf-8") as fh:
                json.dump({"torn": c, "outside_box": ob, "row_frame": rf}, fh, indent=1)
        return 0

    from auto_patch_v2.law import Law
    _law = Law.load()
    band_m = _law.tables.structures.basin.contact_band_m
    rb0 = _law.tables.structures.rebake
    tol_m = _law.tables.structures.placement.split_tol_m if a.split_tol is None \
        else a.split_tol
    if not a.graded:
        ap.error("--graded is required")
    plan, abut = PP.read_plan(a.plan)
    if a.units_with:
        plan, abut = PP.plan_units_with(plan, abut, a.units_with)
        print(f"PARTIAL PLAN: --units-with {a.units_with!r} kept "
              f"{len(plan.units)} unit(s) — every plan-wide count below is "
              f"of this subset only")
    bp_rep = None
    if a.base_profile:
        # §1 (4) / §7 step 3: the PLAN's own published read.  Nothing is
        # cut, no surface is sampled, no OBJ is re-read — so this runs
        # before the census and works on a plan alone.
        bp_rep = base_profile_report(
            plan,
            pad_terrace_floor_m=_law.tables.emit.terrace.pad_terrace_floor_m,
            pad_frontage_m=_law.tables.emit.design.pad_frontage_m,
            roof_support_fraction=(
                _law.tables.structures.base_profile.roof_support_fraction),
            contact_band_m=_law.tables.structures.basin.contact_band_m,
            min_distinct_spacing_m=(
                _law.tables.emit.identity.min_distinct_spacing_m),
            input_quantum_m=_law.tables.emit.identity.input_quantum_m,
            filter_sub=a.filter)
        print("\nBASE PROFILE (base-profile spec §1 (4), the plan's own "
              "published read — §7 step 3's control):")
        for line in base_profile_lines(bp_rep, top=a.top):
            print(line)
    sampler, pads, rims = surface_from_graded(a.graded, tol_m)
    if a.mesh:
        # RULINGS 2026-11-10i (#1977): the sampler reaches the runway ends
        from auto_patch_v2.airport.centreline_seat import bounds_with_ends
        with open(a.graded, encoding="utf-8") as _fh:
            _ends = (json.load(_fh).get("provenance") or {}).get("runway_ends") or ()
        sampler = surface_from_mesh(a.mesh, bounds_with_ends(plan.bounds(), _ends),
                                    sampler)
        print(f"  surface: the BUILT MESH {os.path.basename(a.mesh)} "
              f"(the app's own placement ground); pads, rims, decks and "
              f"face roles from {os.path.basename(a.graded)}")
    if a.admit_skipped:
        plan, n_rows, n_res = admit_skipped(
            plan, os.path.abspath(a.admit_skipped), a.dsftool,
            rb0.elevated_base_m, band_m,
            _law.tables.structures.basin.min_solid_thickness_m,
            _fe.quantum(_law))
        print(f"  §16 (1) ADMITTED {n_res} resource(s) the plan skipped for the "
              f"thickness gate ({n_rows} DSF row(s)) — the population a build's "
              f"own plan now carries")
    print(f"plan {plan.icao}  pack {plan.pack_name}\n"
          f"  units {len(plan.units)}  members {sum(len(u.members) for u in plan.units)}"
          f"  parts {plan.counts.get('parts')}  contacts {len(plan.contacts)}"
          f"  abutments {len(abut)}\n"
          f"  surface: {len(pads)} object pads, {len(rims)} structure rims")
    print(f"  coarsening: [placement] split_tol_m {tol_m:g} m")
    # spec §18 (6): the seat per wall / pit placement the plan publishes
    from auto_patch_v2.pipeline.authored_seats import seat_lines
    for ln in seat_lines(getattr(plan, "authored_seats", ())):
        print(ln)
    rb = _law.tables.structures.rebake
    seg_m = (_law.tables.structures.placement.line_segment_m
             if a.line_segment is None else a.line_segment)
    print(f"  line segments: [placement] line_segment_m {seg_m:g} m "
          f"(cap {rb.line_object_stations_max} stations)")
    # §16g (2) AMENDED (17x (1)); SHIPS FALSE.  Passed only when ARMED,
    # so this instrument still drives a `src` that predates the key —
    # the SIG-DIFF discipline `v2_rebake_replay` already carries, and
    # without it a base arm cut from an older sha cannot be read by the
    # same instrument as the lane arm (which is the whole point of a
    # matched pair).
    _floor = bool(a.airside_floor
                  or getattr(_law.tables.structures.placement,
                             "airside_floor", False))
    _extra = {"airside_floor": True} if _floor else {}
    if a.drape:
        from auto_patch_v2.airport import slab_drape as _sd
        with open(a.graded, encoding="utf-8") as _fh:
            _gdoc = json.load(_fh)
        _dr, _dl, _drows = _sd.drape_for_graded(plan, _gdoc, _law, sampler)
        print(f"\nBASE SLABS (14d): {len(_drows)} piece(s), "
              f"{sum(1 for r in _drows if r.drape)} over sloping ground drape "
              f"(relief > 2 x split_tol_m)")
        for r in _drows:
            print(f"  {'DRAPE' if r.drape else 'rigid'}  {r.resource} c{r.comp}  "
                  f"{r.open_m2:7,.0f} m2  relief {r.relief_m:5.2f} m  "
                  f"{r.lat:.6f}, {r.lon:.6f}" + ("" if r.touches else "  (no wall)")
                  + ("  (elevated deck)" if getattr(r, "elevated", False) else ""))
        _extra.update(drape=_dr, drape_law=_dl)
    _t0 = time.perf_counter()
    # 14g (3): the split is judged against the pack's own rows where the
    # dump is given (the engine passes the dump it writes)
    _rows = None
    if a.dsf_dump:
        from auto_patch_v2.airport import dsf as _dsf_rows
        _rows = _dsf_rows.read_dump(a.dsf_dump).placements
    ss = PP.build_splits(plan, sampler, pads, rims, write=not a.no_cut,
                         **_extra,
                         rows=_rows,
                         authored_keep_tol_m=float(
                             _law.tables.structures.placement
                             .authored_keep_tol_m),
                         # §49: the deck-face datum, off the same document
                         decks=getattr(sampler, "decks", ()),
                         deck_on_fraction=_law.tables.structures.deck.on_fraction,
                         deck_edge_m=_law.tables.structures.deck.edge_m,
                         deck_under_m=_law.tables.structures.deck.under_m,
                         # 10-01k Q1 (#162): the SEAT TILT cap
                         seat_tilt_max_deg=(
                             0.0 if a.no_seat_tilt else
                             float(_law.tables.structures.placement
                                   .seat_tilt_max_deg)),
                         split_tol_m=tol_m,
                         elevated_base_m=rb.elevated_base_m,
                         line_segment_m=seg_m,
                         line_stations_max=rb.line_object_stations_max,
                         line_ratio=rb.line_object_ratio,
                         line_max_h=rb.line_object_max_h,
                         foot_band_m=band_m, abutments=abut,
                         # §16g (10) (4): only a WALLED body links a unit
                         chain_min_height_m=(_law.tables.structures.placement
                                             .chain_min_height_m),
                         # S6 CONTENTS (#30 / #10)
                         contents_min_fraction=(
                             _law.tables.structures.placement
                             .contents_min_fraction
                             if a.contents_min_fraction is None
                             else a.contents_min_fraction),
                         # §16g (10) (4) AMENDED (RULINGS 27a (1), #69)
                         **({"sheet_chain_min_fraction": float(
                             _law.tables.structures.placement
                             .sheet_chain_min_fraction)}
                            if hasattr(_law.tables.structures.placement,
                                       "sheet_chain_min_fraction") else {}),
                         coarsen_reach_m=(_law.tables.structures.placement
                                          .coarsen_reach_m
                                          if a.coarsen_reach is None
                                          else a.coarsen_reach),
                         contact_eps_m=(_law.tables.structures.placement
                                        .contact_eps_m
                                        if a.contact_eps is None
                                        else a.contact_eps),
                         rigid_reach_m=(_law.tables.structures.placement
                                        .rigid_reach_m
                                        if a.rigid_reach is None
                                        else a.rigid_reach),
                         # (A), RULINGS 2026-09-12ap
                         bind_ground_m=_law.tables.emit.cockpit.visual_m,
                         roof_bind_m=_law.tables.emit.terrace.pad_terrace_floor_m,
                         cluster_min_m2=_law.tables.structures.placement
                         .cluster_pad_min_m2,
                         touch_m=_law.tables.structures.placement
                         .footprint_touch_m,
                         connector_span_m=_law.tables.structures.placement
                         .connector_span_m,
                         # §9a (#2063 round 3): the isolated seat
                         **_isolated_kwargs(_law, a.foreign))
    # THE PLAN STAGE, timed where the shipped engine's own call is: this
    # is the number the round budgets quote, and it must not include the
    # graded parse, the Delaunay or the census the tool wraps it in.
    print(f"  plan stage: {time.perf_counter() - _t0:.2f} s"
          + ("" if a.no_cut else " (with the OBJ8 cut)"))
    c = ss.counts
    for line in isolated_lines(c):
        print(line)
    print(f"  #2405 bodies put back on their placement's anchor "
          f"{c.get('row_anchor_bodies', 0)}, left (old height unknown) "
          f"{c.get('row_anchor_unread', 0)}")
    print(f"\nSPLIT  placements {c['placements']}  split {c['split']} into "
          f"{c['files']} files  kept whole {c['kept']}")
    print(f"  bodies {c['bodies']} (uncoarsened {c.get('bodies_uncoarsened')}; "
          f"{c.get('placements_coarsened', 0)} placement(s) coarsened); anchors: "
          f"{c.get('anchor_residual', 0)} low-side with a residual, "
          f"{c.get('anchor_off_surface', 0)} off-sheet; "
          f"{c.get('bodies_elevated', 0)} elevated bodies joined a ground group; "
          f"files per placement {c['files'] / max(1, c['placements']):.2f}")
    # §13 (3): the two classes the owner's 11r read turns on.  The first
    # bar is ZERO — a file whose whole content is elevated is the defect
    # (a roof, a deck, a tower part set on the ground); the second is the
    # lawful answer for a placement that has no ground body at all.
    own = c.get("elevated_own_files", 0)
    print_footless(c)
    # (A), owner RULINGS 2026-09-12ap: the binds the ground REFUSED.
    print(f"  §16c (7) bound by contact: "
          f"{c.get('bodies_bound_by_unit_contact', 0)} footed body(ies) "
          f"re-anchored, {c.get('bodies_bound_to_cluster_by_contact', 0)} "
          f"elevated body group(s) ridden; bound refused for ground "
          f"{c.get('bind_refused_for_ground', 0)} (worst own-ground "
          f"disagreement refused {c.get('bind_refused_worst_m', 0.0):.2f} m; "
          f"widest retained cluster zero-plane span "
          f"{c.get('bind_zero_span_worst_m', 0.0):.2f} m)")
    if c.get("line_bodies_segmented"):
        print(f"  §10 (2) line bodies segmented: {c['line_bodies_segmented']} "
              f"into {c.get('line_segments', 0)} file(s)")
    print(f"  elevated bodies as own files: {own}"
          f"{'' if own == 0 else '   *** §13 (1) VIOLATED (bar 0) ***'}; "
          f"footless placements on their OWN ground (§16 (3), no carrier "
          f"the law accepts and no unit that admits them): "
          f"{c.get('footless_no_carrier', 0)}; "
          f"elevated bodies carried by a ground body's file: "
          f"{c.get('bodies_elevated_carried', 0)}")
    # §14 (4): ONE implementation of the four bars, shared with
    # ``seat_feet_census --placement-plan`` (a second reading of the same
    # population is the census-wrapper defect, CLAUDE.md).
    from auto_patch_v2.airport import placement_carrier as PC
    _sp, _kp = PP.to_placement_records(ss)
    _wh, _ = PP.to_placement_records(_dc.replace(ss, splits=ss.whole))
    v14 = PC.census_v14([q.to_dict() for q in _sp], [q.to_dict() for q in _kp],
                        elevated_base_m=rb.elevated_base_m, split_tol_m=tol_m,
                        rims=rims, arc_cap=rb.line_object_stations_max,
                        counts=ss.counts)
    # §15 (3) / §16b (4) are computed HERE, before anything is printed, so
    # the COCKPIT block can be printed FIRST (§31 (6): "Every spec's
    # MEASURED block from now on quotes the cockpit block first").  Their
    # own lines still print below, in their own order and unchanged.
    _plan_rows = [q.to_dict() for q in _sp] + [q.to_dict() for q in _wh]
    v15 = PC.census_v15(_plan_rows, ground_tol_m=tol_m)
    v16b = PC.census_v16b(_plan_rows, sampler, split_tol_m=tol_m)
    # §17's MOTION reading (owner RULINGS 2026-09-12am (2)): every
    # WRITTEN body's ground-contact feet, the graded face ROLE under each
    # of them, and §7's own float there — read on the SplitSet, which is
    # where the feet are (the plan publishes their COUNT, not their
    # points).  The projection is the record's own fields; the reading is
    # the library's.
    # the MOTION reading is ``placement_census``'s own (the census front
    # door); ``PC`` above is the carrier module's re-export surface, which
    # this lane does not extend.
    from auto_patch_v2.airport import placement_census as PCM
    motion = PCM.census_motion(
        [{"res": b.new_resource or s.resource, "cls": b.body_class,
          "anchor_lat": b.anchor.lat, "anchor_lon": b.anchor.lon,
          "anchor_z": b.anchor.surface_z, "y_zero": b.anchor.y_zero,
          "reason": b.anchor.reason, "feet": b.feet}
         for s in ss.all for b in s.bodies],
        sampler, sampler.roles, rolled_on=sampler.rolled_on,
        motion_step_m=_law.tables.emit.cockpit.motion_step_m,
        visual_m=_law.tables.emit.cockpit.visual_m,
        band_m=band_m, contact_tol_m=tol_m,
        want_rows=bool(a.motion_rows),
        exempt_classes=frozenset({_ar.BASIN}))
    # (E)/12ap: the per-body projection of §17's population, promoted out
    # of the scout's scratchpad on its SECOND use (CLAUDE.md tool
    # discipline).  ONE reading — the rows come out of ``census_motion``
    # itself, so the projection and the printed census cannot be two
    # populations.
    if a.motion_rows:
        with open(a.motion_rows, "w", encoding="utf-8") as fh:
            json.dump({"ruling": "2026-09-12ap", "icao": plan.icao,
                       "band_m": motion["band_m"],
                       "contact_tol_m": motion["contact_tol_m"],
                       "rolled_on": list(motion["rolled_on"]),
                       "rows": list(motion["rows"])}, fh)
        print(f"   §17 motion rows -> {a.motion_rows} "
              f"({len(motion['rows'])} body(ies))")
    for line in PC.cockpit_block_lines(PC.cockpit_block(
            splits=_plan_rows, v15=v15, v16b=v16b, motion=motion,
            units=ss.counts)):
        print(line)
    for line in PCM.census_motion_lines(motion):
        print(line)
    for line in PC.census_v14_lines(v14, elevated_base_m=rb.elevated_base_m,
                                    split_tol_m=tol_m):
        print(line)
    # §14a (2): the members the ring sent to the FLOOR (the plan's own count)
    if ss.counts.get("basin_floor_members") or ss.counts.get("basin_bodies_arc_cut"):
        print(f"   §14a basin FLOOR members (inside the ring, on the ground "
              f"under their own footprint, never on the rim): "
              f"{ss.counts.get('basin_floor_members', 0)}; basin bodies cut by "
              f"the ring's ARCS: {ss.counts.get('basin_bodies_arc_cut', 0)} "
              f"into {ss.counts.get('basin_arc_pieces', 0)} piece(s)")
    # §15 (3): the residual the EYE reads — a carried body has no feet and
    # a body on its own low-side foot reads every foot of its own as
    # lawful, so neither bar above can see a roof standing 6 m over the
    # walls it belongs to.
    for line in PC.census_v15_lines(v15):
        print(line)
    # §16f (3): THE OBJECT FAMILY (RULINGS 2026-09-13af) — the derived
    # relation the plan publishes per body (``family_of``), its one zero
    # plane, its spread and the members cut apart.  The same call
    # ``seat_feet_census`` makes over the same plan shape.
    for line in PC.census_families_lines(PC.census_families(
            [q.to_dict() for q in _sp] + [q.to_dict() for q in _wh],
            sampler)):
        print(line)
    # issue #10: the CONTENTS-APART census — every body whose parts are a
    # §16g unit's, against the unit's datum, by the rule that seated it
    import contents_census as CC
    unit_levels = CC.census_unit_levels(
        ss, visual_m=_law.tables.emit.cockpit.visual_m, top=a.top)
    for line in CC.census_unit_levels_lines(unit_levels):
        print(line)
    # §16 (1): THE POPULATION — every OBJECT row of the pack is in the
    # plan; the seat-era thickness skip is not applied under ``agl``.
    for line in PC.census_population_lines(PC.census_population(plan.skipped)):
        print(line)
    # §16 (2): the float read on the body's OWN GEOMETRY, which is the
    # only reading that sees a body standing over no body at all.
    v16 = PC.census_v16([q.to_dict() for q in _sp] + [q.to_dict() for q in _wh],
                        sampler)
    for line in PC.census_v16_lines(v16):
        print(line)
    # §16b (4): the two bars read on the WRITTEN GEOMETRY — never on
    # ``geom_box``, which for a carried body the cut left whole is the
    # patch its CARRIER covers (11ap).
    for line in PC.census_v16b_lines(v16b):
        print(line)
    print(f"  §16 re-cut by terrain: {c.get('bodies_re_cut_by_terrain', 0)} "
          f"body(ies) into {c.get('terrain_body_groups', 0)} terrain group(s), "
          f"by TRIANGLE {c.get('bodies_re_cut_by_triangle', 0)} into "
          f"{c.get('terrain_triangle_groups', 0)}, by FOOT (11ak (2)) "
          f"{c.get('bodies_re_cut_by_foot', 0)} into "
          f"{c.get('terrain_foot_groups', 0)}; "
          f"§16a carried bodies left uncut by the ground "
          f"{c.get('carried_bodies_uncut', 0)}, cut by their CARRIER "
          f"{c.get('carried_bodies_cut_by_carrier', 0)} into "
          f"{c.get('carrier_pieces', 0)} piece(s); "
          f"own-ground files {c.get('footless_own_ground', 0)}; carriers "
          f"refused: " + (", ".join(f"{k[16:]} {v}" for k, v in sorted(c.items())
                                    if k.startswith("carrier_refused_")) or "none"))
    if c.get("line_segments"):
        print(f"  line segments: {c['line_segments']} from "
              f"{c.get('line_bodies_segmented', 0)} one-line bodies (11f (2))")
    print("  kept-whole reasons: " + ", ".join(
        f"{k} {v}" for k, v in sorted(collections.Counter(
            k.reason for k in ss.kept).items(), key=lambda kv: -kv[1])))
    print("  body classes: " + ", ".join(f"{k[6:]} {v}" for k, v in sorted(c.items())
                                         if k.startswith("class_")))

    # THE KEPT-WHOLE PLACEMENTS (11e): they keep their AUTHORED anchor, so
    # what the drape puts on the ground is their authored y = 0 — the
    # generic rule's y_zero for their single body says how far that is
    # from the body's own zero, and that IS their residual class.
    wh = [(b.anchor.y_zero, s.resource) for s in ss.whole for b in s.bodies]
    if wh:
        ok = sum(1 for y, _r in wh if abs(y) <= tol_m)
        wh.sort(key=lambda q: -abs(q[0]))
        print(f"\nKEPT WHOLE {len(wh)}: {ok} whose authored origin is within "
              f"{tol_m:g} m of the body's own zero; worst: "
              + ", ".join(f"{os.path.basename(r)[:34]} {y:+.1f}" for y, r in wh[:5]))

    rows = [s for s in ss.splits if a.filter in s.resource]
    rows.sort(key=lambda s: -len(s.bodies))
    print(f"\nthe {min(a.top, len(rows))} placements with the most bodies:")
    for s in rows[:a.top]:
        print(f"  #{s.index} {s.resource}  {len(s.bodies)} bodies -> "
              f"{len(s.files)} files")
        for b in s.bodies[:6]:
            print(f"      b{b.body_id} [{b.body_class}] {b.anchor.lat:.7f},"
                  f"{b.anchor.lon:.7f}  y0 {b.anchor.y_zero:+.2f}  "
                  f"offset {b.anchor.offset[0]:+.1f},{b.anchor.offset[1]:+.1f},"
                  f"{b.anchor.offset[2]:+.1f}  {b.anchor.reason}")
            for line in seat_rows(b):
                print(line)
        if len(s.bodies) > 6:
            print(f"      ... {len(s.bodies) - 6} more")

    wrote = parsed = draped_n = 0
    if a.write_into:
        os.makedirs(a.write_into, exist_ok=True)
        for s in ss.splits:
            for f in s.files:
                p = os.path.join(a.write_into, f.resource.replace("/", "__"))
                with open(p, "w", encoding="latin-1") as fh:
                    fh.write(f.text)
                wrote += 1
                g = obj8.parse_obj8(p)
                draped_n += int(g.draped.shape[0])
                if g.solid.shape[0] + g.draped.shape[0] == f.tris:
                    parsed += 1
                else:
                    print(f"  MISMATCH {f.resource}: wrote {f.tris} tris, "
                          f"parse_obj8 reads {g.solid.shape[0] + g.draped.shape[0]}")
        print(f"\nwrote {wrote} files into {a.write_into}; "
              f"{parsed} parse back with the written triangle count"
              + (f"; {draped_n} draped triangles read back" if draped_n else ""))

    if a.write_pack:
        _write_pack(a, plan, ss, sampler)

    if a.dsf_dump:
        _msl_census(a, plan, ss, sampler)

    rows_of = tuple(n.strip() for n in a.rows.split(",") if n.strip())
    near = None
    if a.rows_near:
        q = [float(v) for v in a.rows_near.split(",")]
        if len(q) not in (2, 3):
            raise SystemExit("--rows-near takes LAT,LON or LAT,LON,RADIUS_M")
        near = (q[0], q[1], q[2] if len(q) == 3 else 40.0)
    cen = census(ss, sampler, band_m, rows_of=rows_of, near=near)
    if a.feet_in:
        with open(a.graded, encoding="utf-8") as _fh:
            _gdoc = json.loads(_fh.read())
        print("\nFEET AT PADS (flat-pad spec v2 §6 A5, a projection of §7):")
        _fr = []
        for spec_ in a.feet_in:
            unit, _, st = spec_.partition("@")
            site = None
            if st:
                q = [float(v) for v in st.split(",")]
                site = (q[0], q[1], q[2] if len(q) == 3 else 60.0)
            rep = feet_in_unit(cen["foot_floats"], _gdoc, unit, site)
            _fr.append(rep)
            for line in feet_in_unit_lines(rep):
                print(line)
        cen["feet_in"] = _fr
    if rows_of or near:
        what = (f"within {near[2]:.0f} m of {near[0]:.7f},{near[1]:.7f}"
                if near else ", ".join(rows_of))
        print(f"\nNAMED ROWS ({what}): {len(cen['rows'])} bodies")
        for r in cen["rows"]:
            az = "OFF-SHEET" if r["anchor_z"] is None else f"{r['anchor_z']:.2f}"
            w = ("no foot" if r["worst_abs"] is None
                 else f"{r['worst']:+.2f} (|{r['worst_abs']:.2f}|)")
            v = ("-" if r["within_0_3"] is None
                 else "WITHIN 0.3" if r["within_0_3"] else "OVER 0.3")
            print(f"  {os.path.basename(r['resource'])[:40]:<40} b{r['body']} "
                  f"[{r['body_class']}] anchor {r['anchor'][0]:.7f},"
                  f"{r['anchor'][1]:.7f} z {az} y0 {r['y_zero']:+.2f} "
                  f"({r['reason']})  feet {r['feet']} "
                  f"(off-sheet {r['off_sheet']})  worst {w}  {v}"
                  + (f"  site {r['site_m']:.1f} m" if "site_m" in r else ""))
    print(f"\nCENSUS (§7) over {cen['feet']} ground-contact feet of "
          f"{sum(len(s.bodies) for s in ss.all)} bodies:")
    print("  " + "  ".join(f"{k} {v}" for k, v in sorted(cen["bins"].items())))
    print(f"  placements with any foot > 0.3 m: {cen['placements_over_0_3']}")
    for k, v in sorted(cen["by_class"].items()):
        print(f"    {k:<13} " + "  ".join(f"{kk} {vv}" for kk, vv in sorted(v.items())))
    print("  worst feet:")
    for d, who, lat, lon in cen["worst"][:8]:
        print(f"    {d:7.2f} m  {who}  {lat:.6f},{lon:.6f}")

    cp = None
    if a.contact_pairs:
        q = [float(v) for v in a.contact_pairs.split(",")]
        if len(q) not in (2, 3):
            raise SystemExit("--contact-pairs takes LAT,LON or LAT,LON,RADIUS_M")
        cp = contact_pairs_near(
            plan, ss, (q[0], q[1], q[2] if len(q) == 3 else 60.0), pads=pads,
            margin_m=float(_law.tables.structures.building_pad
                           .frontage_hold_margin_m))
        print(f"\nCROSS-BODY CONTACT PAIRS within "
              f"{q[2] if len(q) == 3 else 60.0:.0f} m of {q[0]:.7f},{q[1]:.7f}: "
              f"{cp['pairs']} pack contacts across two bodies, "
              f"{cp['over']} written more than 0.5 m apart, worst "
              f"{cp['worst']:.3f} m; flat-pad §7: {cp['declared']} DECLARED "
              f"neck step(s) (= |D_i - D_j|), {cp['stop']} STOP")
        for r in cp["rows"][:10]:
            print(f"    {r['step_m']:7.3f} m  {r['a']} <-> {r['b']}"
                  f"  site {r['site_m']:.1f} m  {r['kind']} {r['blocks']}")
        # issue #126: a body or file welded across a block boundary with
        # no strict majority on one block — flat-pad §7's STOP class, named
        from auto_patch_v2.airport.pad_block_seat import STRADDLE_KEY
        _st = sorted((k[len(STRADDLE_KEY):], v) for k, v in ss.counts.items()
                     if str(k).startswith(STRADDLE_KEY))
        print(f"  block straddlers (welded across a block boundary, no strict "
              f"majority; plan-wide): {sum(v for _, v in _st)}"
              + "".join(f"\n    {n} x{v}" for n, v in _st[:10]))

    # 10-01k Q1 (#162): the SEAT TILT census, read off the plan's own
    # ``seat`` records (nothing re-derived here)
    for line in seat_tilt_lines(
            ss, cap_deg=(0.0 if a.no_seat_tilt else
                         float(_law.tables.structures.placement
                               .seat_tilt_max_deg)),
            tol_m=tol_m):
        print(line)

    if a.json:
        out = ss.to_dict()
        out["wrote"] = wrote
        out["parsed"] = parsed
        out["census"] = {"bins": cen["bins"], "feet": cen["feet"],
                         "placements_over_0_3": cen["placements_over_0_3"],
                         "rows": cen["rows"]}
        if cen.get("feet_in"):
            out["feet_in"] = cen["feet_in"]
        if cp is not None:
            out["contact_pairs"] = cp
        if bp_rep is not None:
            out["base_profile"] = bp_rep
        out["unit_levels"] = unit_levels
        json.dump(out, open(a.json, "w", encoding="utf-8"))
        print(f"report -> {a.json}")
    if a.zero_diff:
        with open(a.zero_diff, encoding="utf-8") as fh:
            base = json.load(fh)
        for line in zero_diff_lines(base, ss.to_dict(), a.zero_diff_move):
            print(line)
    return 0


def _isolated_kwargs(law, foreign: "list[str] | None") -> dict:
    """§9a: ``build_splits``' isolated-seat keys from the law, and the
    sibling plans' outlines (``--foreign``); without them the isolation is
    read within this plan only, and the tool says so."""
    import inspect

    from auto_patch_v2.airport import isolated_seat as _iso
    if "motion_step_m" not in inspect.signature(PP.build_splits).parameters:
        return {}
    out: list = []
    for p in foreign or ():
        out.extend(_iso.outlines(PP.read_plan(p)[0]))
    print("  isolation read within this plan only (no --foreign)" if foreign is None
          else f"  isolation read against {len(foreign)} sibling plan(s), "
               f"{len(out)} outline(s)")
    return {"motion_step_m": float(law.tables.emit.cockpit.motion_step_m),
            "isolated_span_max_m": float(law.tables.structures.placement
                                         .group_span_max_m),
            "isolated_foreign": tuple(out),
            # A1: the WALLED-BASE witness (I7/I8) beside chain_min_height_m
            "isolated_base_min_fraction": float(
                law.tables.structures.placement.isolated_base_min_fraction),
            # #2074 I9: a ground sheet keeps today's seat
            "isolated_sheet_max_aspect": float(
                law.tables.structures.placement.isolated_sheet_max_aspect)}


def isolated_lines(counts: dict) -> list[str]:
    """§9a's ISOLATED block: the shares seated on their lowest contact
    feet and every refusal by reason (``isolated_seat.REFUSALS``)."""
    from auto_patch_v2.airport import isolated_seat as _iso
    n = int(counts.get("isolated_shares", 0))
    refused = {r: int(counts.get(f"isolated_refused_{r}", 0)) for r in _iso.REFUSALS}
    return [f"\nISOLATED (§9a, RULINGS 2026-11-13y (5))  shares seated {n}  "
            f"bodies {int(counts.get('isolated_bodies', 0))}  clusters "
            f"{int(counts.get('isolated_clusters', 0))}  parts within reach of a "
            f"structure {int(counts.get('isolated_parts_by_structure', 0))}",
            "  refused: " + (", ".join(f"{k} {v}" for k, v in refused.items() if v)
                             or "none"),
            # A1 §3.4: what the frozen election handed over before the cut
            f"  vacated (A1 §3.4): today's raws {int(counts.get('isolated_raws_vacated', 0))}"
            f", bodies gone {int(counts.get('isolated_bodies_vacated', 0))}"
            f", re-formed on their frozen anchor "
            f"{int(counts.get('isolated_bodies_reformed', 0))}"] + (
        ["  DISARMED: no part of this plan carries a solid height "
         "(Part.height_m), so the walled-base witness (A1 I8) cannot be "
         "asked — every object keeps today's seat"]
        if counts.get("isolated_disarmed_no_height") else [])


def zero_diff_lines(base: dict, now: dict, move_m: float = 0.1) -> list[str]:
    """§9a's census: per placement COMPONENT, its body's zero (``surface_z
    - y_zero``) in ``base`` and ``now`` (two ``SplitSet.to_dict``
    documents of one plan); every body of ``now`` whose components moved
    more than ``move_m`` is listed with its resource, anchor and the two
    zeros, worst first, and the body / file counts are compared.  A
    component several bodies share (a line's segments) is compared with
    its NEAREST base zero — a lower bound, never a false move; a component
    written in only one run is counted, not guessed."""
    def zeros(doc):
        out: dict = {}
        for sp in doc.get("splits", ()):
            pl = sp["placement"]
            for b in sp["bodies"]:
                if b.get("surface_z") is None:
                    continue
                z = float(b["surface_z"]) - float(b["y_zero"])
                for c in b.get("components", ()):
                    out.setdefault((pl["index"], c), []).append(z)
        return out
    zb = zeros(base)
    rows, only_now = [], 0
    for sp in now.get("splits", ()):
        pl = sp["placement"]
        for b in sp["bodies"]:
            if b.get("surface_z") is None:
                continue
            z = float(b["surface_z"]) - float(b["y_zero"])
            was = [min(zb[(pl["index"], c)], key=lambda w: abs(z - w))
                   for c in b.get("components", ()) if (pl["index"], c) in zb]
            only_now += len(b.get("components", ())) - len(was)
            if not was:
                continue
            worst = max(was, key=lambda w: abs(z - w))
            if abs(z - worst) > move_m:
                rows.append((z - worst, pl["resource"], b["body_id"],
                             b["anchor"]["lat"], b["anchor"]["lon"], worst, z,
                             b.get("isolated_of") or ""))
    rows.sort(key=lambda r: -abs(r[0]))
    nb = sum(len(sp["bodies"]) for sp in base.get("splits", ()))
    nn = sum(len(sp["bodies"]) for sp in now.get("splits", ()))
    n_iso = sum(1 for r in rows if r[7])
    out = [f"\nZERO DIFF (§9a census): bodies {nb} -> {nn}, kept "
           f"{len(base.get('kept', ()))} -> {len(now.get('kept', ()))}, "
           f"{len(rows)} body(ies) whose zero moved > {move_m:g} m"
           f"{f', {only_now} component(s) written only now' if only_now else ''}",
           f"  moved: isolated {n_iso}, NOT isolated {len(rows) - n_iso}"
           " (A1 §3.4 bar: NOT isolated 0)"]
    out += [f"  {d:+.3f}  {res}  {bid}  at {la:.6f}, {lo:.6f}  {w:.3f} -> {z:.3f}"
            + (f"  [{iso}]" if iso else "")
            for d, res, bid, la, lo, w, z, iso in rows]
    return out


if __name__ == "__main__":
    raise SystemExit(main())

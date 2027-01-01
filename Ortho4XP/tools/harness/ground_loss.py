"""WHAT WORKED AND IS LOST: the finished ground of a candidate against the last
handed-over app's, one airport, 1-2 minutes, before every app (owner 2026-12-30,
"we have been going in circles for months")::

    venv/bin/python tools/harness/ground_loss.py ICAO CANDIDATE_DIR BASE_DIR \\
        [--pack PACK_DIR] [--json OUT] [--top 8]

Each DIR holds a build's or a replay's (``v2_solve_replay.py --emit``)
``ICAO.graded.json`` and the patch's ``.axes.json``.  Eight checks, PASS or FAIL each:

1. ``places`` -- step / part / gap / bank / flat / no ground at every metre of the
   owner's walls (``owner_walls.json``), of every step the author's height file states,
   and at the airport's rows of ``docs/SEATING-REGRESSIONS.md``.
2. ``graded`` -- ground the base grades and the candidate leaves to the survey mesh.
3. ``author`` -- the author's ground: how much is used, how much within 0.5 m of it.
4. ``pavement`` -- aircraft pavement at the points both hold, and the thresholds.
5. ``steep`` -- new ground rising over 1 m in under 2 m, at no wall and no model.
6. ``defects`` -- the verify DEFECT families the app refuses an airport for, through the
   engine's own gate (``verify.census.defect_gate``, ``pipeline.verify_stage.with_folds``).
7. ``edges`` -- at every metre with a step of the walls that hold ground, how far the ground
   on either side ends from the wall's own lines (owner 2026-12-30: exact, no point shared
   across a wall); what is off them is listed with what holds it there.
8. ``survey`` -- ground both grade, off building pads, that came over 0.5 m further from the
   survey it was graded on: a road lifted 8 m on a ramp is not
   steep (MEASURED HECA 30.111687,31.392762, 2026-12-31: only this check sees it).

A FAIL is a PLACE that passed in the base and fails now (6 is absolute); an average is
printed and never judged, and what is only different is listed as such.
NOT SEEN: the tile mesh where a product holds no ground, objects, whether a loss was
meant, a fault both products have, and a wall that is in none of the three lists.
"""
from __future__ import annotations

import argparse
import dataclasses as dc
import json
import math
import os
import sys
import time
import typing as _t

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [p for p in (os.path.join(ROOT, "src"), os.path.join(ROOT, "tools"), HERE)
                if p not in sys.path]

# UTF-8 before anything prints (#171, #125; tests/test_console_encoding.py)
import O4_Console_Encoding as _o4console  # noqa: E402

_o4console.configure_console_streams()

import auto_patch_v2  # noqa: E402,F401
import drawn_site as DS  # noqa: E402
import numpy as np  # noqa: E402
import shapely  # noqa: E402
from scipy.sparse import coo_matrix  # noqa: E402
from scipy.sparse.csgraph import connected_components  # noqa: E402
from scipy.spatial import cKDTree  # noqa: E402

#: a step, and how near the author's level counts as his (the owner's half metre)
STEP_M = 0.5
#: aircraft pavement's visibility bar
PAVEMENT_M = 0.05
#: the states with a step in them
STEPS = ("step", "part", "gap")
#: a gap no wider than this, or than the wall and the step, is the wall's own room
GAP_M = 1.5
#: the side cut: from in front of the wall to behind it, and its spacing
CUT = np.arange(-6.0, 8.01, 0.25)
#: the thickest wall
WALL_M = 3.25
#: a loss shorter than this along a wall, or smaller than this in plan, is noise
LEAST_M, LEAST_M2 = 2.0, 20.0
#: steep: this much rise in under this run, further than this from a wall or model
RISE_M, RUN_M, CLEAR_M = 1.0, 2.0, 3.0
#: the grid the author's ground is read on
CELL_M = 2.0
#: the grid all ground is read against the survey on, and the faces a building stands on
SURVEY_CELL_M = 4.0
BUILDING = ("object_pad", "building")
#: airside faces that are no aircraft pavement
NO_PAVEMENT = frozenset({"graded_strip", "object_pad", "building", "tunnel_trench",
                         "tunnel_ramp", "service_road", "groundside_pavement", "parking_lot"})
#: two products' points this near are one point
SAME_M = 0.02
#: ground this near the line it is drawn to is on it
ON_M = 0.01
#: how far in from its line the ground of one side is read: under the narrowest step
IN_M = 0.45
#: what the drawer moves for no wall, or drew by another rule (``emit/wall_rim_out``)
HELD = ("aircraft pavement", "a strip beside a runway or a taxiway",
        "a floor that goes on in the wall", "a step drawn at a model's own face")


# -- one product ---------------------------------------------------------------

class Product:
    """The finished ground of one folder, in metres of ``frame``."""

    def __init__(self, folder: str, icao: str, frame=None):
        self.folder, self.icao = folder, icao
        with open(os.path.join(folder, f"{icao}.graded.json"), encoding="utf-8") as fh:
            self.doc = json.load(fh)
        with open(os.path.join(folder, f"{icao}_auto.patch.osm.axes.json"),
                  encoding="utf-8") as fh:
            self.side = json.load(fh)
        self.fr = frame or DS.Frame(*self.doc["frame"]["origin"])
        v = np.array(self.doc["vertices"], float)
        self.xy, self.z = np.c_[self.fr.enter(v[:, 1], v[:, 2])], v[:, 3]
        self.ll = v[:, 1:3]
        row = {int(i): k for k, i in enumerate(v[:, 0])}
        self.role, self.paved, self.rings, plans = [], [], [], []
        for f in self.doc["faces"]:
            rings = [np.array([row[i] for i in r]) for r in (f["ring"], *f["holes"]) if len(r) >= 3]
            if not rings or len(f["ring"]) < 3:
                continue
            p = shapely.Polygon(self.xy[rings[0]], [self.xy[r] for r in rings[1:]])
            plans.append(p if p.is_valid else p.buffer(0.0))
            self.rings.append(rings)
            self.role.append(f["role"])
            self.paved.append(f["side"] == "airside" and f["role"] not in NO_PAVEMENT)
        self.plans, self.paved = np.array(plans, object), np.array(self.paved, bool)
        self._triangles()

    def _triangles(self) -> None:
        """Every face's own triangles at its own points' heights, the largest face first."""
        parts, face = shapely.get_parts(shapely.constrained_delaunay_triangles(self.plans),
                                        return_index=True)
        ok = shapely.get_num_coordinates(parts) == 4
        parts, face = parts[ok], face[ok]
        c = shapely.get_coordinates(parts).reshape(-1, 4, 2)[:, :3]
        own = np.concatenate([np.concatenate(r) for r in self.rings])
        of = np.repeat(np.arange(len(self.rings)), [sum(map(len, r)) for r in self.rings])
        # (a face apart: two faces may stand at two heights on one point; a corner a repair
        # made has no height of its own and takes the nearest of its face)
        far = 1e6
        tree = cKDTree(np.c_[self.xy[own], of * far])
        z = self.z[own[tree.query(np.c_[c.reshape(-1, 2), np.repeat(face, 3) * far])[1]]]
        order = np.argsort(-shapely.area(self.plans)[face], kind="stable")
        self._tri, self._face = np.dstack([c, z.reshape(-1, 3)])[order], face[order]
        self._tree = shapely.STRtree(parts[order])

    def at(self, xy) -> tuple[np.ndarray, np.ndarray]:
        """``(height, face)`` of the ground at points, of the smallest face there (nan, -1)."""
        q = np.asarray(xy, float).reshape(-1, 2)
        z, who = np.full(len(q), np.nan), np.full(len(q), -1)
        i, k = self._tree.query(shapely.points(q), predicate="intersects")
        if not len(i):
            return z, who
        o = np.lexsort((k, i))
        i, k = i[o], k[o]
        last = np.r_[i[1:] != i[:-1], True]
        i, k = i[last], k[last]
        a, b, c = (self._tri[k, j] for j in range(3))
        u, v, w = b - a, c - a, q[i] - a[:, :2]
        det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
        det = np.where(det == 0.0, np.inf, det)
        z[i] = a[:, 2] + (w[:, 0] * v[:, 1] - w[:, 1] * v[:, 0]) / det * u[:, 2] \
            + (u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]) / det * v[:, 2]
        who[i] = self._face[k]
        return z, who

    def plan(self, which=None):
        """The union of the faces (``which``: of those)."""
        return shapely.union_all(self.plans if which is None else self.plans[which],
                                 grid_size=0.001)

    def walls_and_models(self) -> list[np.ndarray]:
        """The lines of every wall and model the product records."""
        own = _record(self)
        got = [r.get("outline_ll") for k in ("retaining_walls", "object_floors", "portal_cuts")
               for r in self.side.get(k) or ()]
        got += [r.get("face") for r in self.side.get("wall_lines") or ()]
        field = list(own.get("model_fields") or ())
        if "foot_ll" in field:
            got += [m[field.index("foot_ll")] for m in own.get("models") or ()]
        lines = [ln for g in got for ln in _lines(g)]
        lines += [self.ll[r] for rs, role in zip(self.rings, self.role, strict=True)
                  if role == "building" for r in rs]
        return [_dense(np.c_[self.fr.enter(ln[:, 0], ln[:, 1])]) for ln in lines]


def _lines(ll) -> list[np.ndarray]:
    """The ``(n, 2)`` lines in a nested list of ``[lat, lon]`` (one alone: a point)."""
    if not isinstance(ll, (list, tuple)) or not ll:
        return []
    if isinstance(ll[0], (int, float)):
        return [np.array([ll[:2]], float)]
    if isinstance(ll[0], (list, tuple)) and ll[0] and isinstance(ll[0][0], (int, float)):
        return [np.array([p[:2] for p in ll], float)]
    return [ln for part in ll for ln in _lines(part)]


def _dense(xy: np.ndarray, step: float = 1.0) -> np.ndarray:
    """A line's points and points along it every ``step`` (none without a place or twice)."""
    xy = xy[np.isfinite(xy).all(axis=1)]
    xy = xy[np.r_[True, (np.diff(xy, axis=0) != 0.0).any(axis=1)][:len(xy)]]
    if len(xy) < 2:
        return xy
    return shapely.get_coordinates(shapely.segmentize(shapely.LineString(xy), step))


# -- places --------------------------------------------------------------------

@dc.dataclass
class Check:
    """One check's answer: its lines and the places that fail it."""

    name: str
    said: list
    lost: list = dc.field(default_factory=list)
    #: listed, never judged
    differ: list = dc.field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.lost


def _groups(xy: np.ndarray, reach: float) -> list[np.ndarray]:
    """The indices of points chained within ``reach``."""
    if not len(xy):
        return []
    pair = cKDTree(xy).query_pairs(reach, output_type="ndarray")
    n, lab = connected_components(coo_matrix(
        (np.ones(len(pair)), pair.T), shape=(len(xy), len(xy))), directed=False)
    return np.split(np.argsort(lab, kind="stable"), np.cumsum(np.bincount(lab, minlength=n))[:-1])


def _place(fr, xy, what: str, size: float) -> dict:
    la, lo = fr.leave(*np.asarray(xy, float))
    return {"lat": round(float(la), 6), "lon": round(float(lo), 6), "what": what,
            "size": round(float(size), 2)}


def _middle(xy: np.ndarray) -> np.ndarray:
    """The point of ``xy`` nearest its middle."""
    return xy[np.hypot(*(xy - xy.mean(axis=0)).T).argmin()]


@dc.dataclass(frozen=True)
class Cut:
    """The ground along one side cut: what it is, the levels at its step, the gap in plan
    there, and how much further the ground goes the same way beyond it."""

    state: str
    low: float = math.nan
    high: float = math.nan
    gap: float = 0.0
    beyond: float = 0.0


def _jump(z: np.ndarray, face: np.ndarray, first: float, last: float) -> "tuple[int, int] | None":
    """The samples of :data:`CUT` either side of the highest rise of :data:`STEP_M` or more
    from one face to another between ``first`` and ``last``, over at most 4 m of bare ground."""
    k = np.flatnonzero(np.isfinite(z))
    a, b = k[:-1], k[1:]
    rise = np.where((CUT[a] >= first) & (CUT[b] <= last) & (CUT[b] - CUT[a] <= 4.0)
                    & (face[a] != face[b]), z[b] - z[a], 0.0)
    if not len(rise) or rise.max() < STEP_M:
        return None
    return int(a[rise.argmax()]), int(b[rise.argmax()])


def read_cut(z: np.ndarray, face: np.ndarray, wall_m: float) -> Cut:
    """What the ground does along :data:`CUT` across a wall ``wall_m`` thick at 0:
    ``step`` two levels, each reaching the wall; ``part`` a step with half a metre more to
    climb behind it or to fall in front of it; ``gap`` a step with bare ground wider than
    the wall; ``bank`` / ``flat`` no step; ``no ground`` one side is not graded."""
    on = np.isfinite(z)
    if on[CUT <= -0.5].sum() < 3 or on[CUT >= wall_m + 0.5].sum() < 3:
        return Cut("no ground")
    k, at = np.flatnonzero(on), _jump(z, face, -3.0, wall_m + 4.0)
    if at is None:
        low, high = np.nanmedian(z[CUT <= -2.0]) if on[CUT <= -2.0].any() else z[k[0]], \
            np.nanmedian(z[CUT >= wall_m + 4.0]) if on[CUT >= wall_m + 4.0].any() else z[k[-1]]
        return Cut("bank" if high - low >= STEP_M else "flat", float(low), float(high))
    a, b = at
    low, high, wide = float(z[a]), float(z[b]), float(CUT[b] - CUT[a])
    beyond = float(max(np.nanmax(z[b:]) - high, low - np.nanmin(z[:a + 1])))
    state = "gap" if wide > max(GAP_M, wall_m + 0.5) else "part" if beyond >= STEP_M else "step"
    return Cut(state, low, high, wide, beyond)


def cuts(p: Product, at: np.ndarray, to: np.ndarray, wall: np.ndarray) -> list[Cut]:
    """:func:`read_cut` at each station ``at`` toward its high side ``to``."""
    q = at[:, None] + CUT[None, :, None] * to[:, None]
    z, face = (a.reshape(len(at), -1) for a in p.at(q.reshape(-1, 2)))
    return [read_cut(*r) for r in zip(z, face, wall, strict=True)]


def step_lost(b: Cut, c: Cut) -> bool:
    """A step of the base the candidate has not, or has half a metre lower, with a gap
    half a metre wider, or with half a metre more of its rise in a slope beside it."""
    if b.state not in STEPS:
        return False
    return c.state not in STEPS or (b.high - b.low) - (c.high - c.low) >= STEP_M \
        or (c.state == "gap" and c.gap - b.gap >= STEP_M) \
        or (c.state != "step" and c.beyond - b.beyond >= STEP_M)


def _stretches(fr, name, at, lost, why, spacing) -> list[dict]:
    """The stretches of lost stations, a place each."""
    i = np.flatnonzero(lost)
    out = []
    for g in _groups(at[i], 2.5):
        if len(g) * spacing >= LEAST_M:
            said = [why[k] for k in i[g]]
            top = max(dict.fromkeys(said), key=said.count)
            out.append(_place(fr, _middle(at[i[g]]), f"{name}: {len(g) * spacing:.0f} m, {top}",
                              len(g) * spacing))
    return out


def _became(b: Cut, c: Cut) -> str:
    if c.state in STEPS and c.state != "step" and c.beyond - b.beyond >= STEP_M:
        return f"the step is {c.high - c.low:.1f} m of {b.high - b.low:.1f}, the rest a slope"
    if c.state in STEPS and (b.high - b.low) - (c.high - c.low) >= STEP_M:
        return f"the step is {c.high - c.low:.1f} m, was {b.high - b.low:.1f}"
    if c.state == "gap":
        return f"gap of {b.gap:.1f} m -> {c.gap:.1f}"
    return f"{b.state} -> {c.state}"


def _shares(cs: list[Cut]) -> str:
    return " ".join(f"{s} {100 * sum(c.state == s for c in cs) / max(len(cs), 1):.0f}%"
                    for s in ("step", "part", "gap", "bank", "flat", "no ground")
                    if any(c.state == s for c in cs))


def at_walls(base: Product, new: Product, walls: list) -> Check:
    """Check 1 at the owner's walls (``owner_walls.json``)."""
    out = Check("places: owner's walls", [])
    for w in walls:
        s = np.array(w["at"], float)
        at = np.c_[base.fr.enter(s[:, 0], s[:, 1])]
        to = np.c_[np.sin(np.radians(s[:, 2])), np.cos(np.radians(s[:, 2]))]
        b, c = (cuts(p, at, to, s[:, 3]) for p in (base, new))
        lost = np.array([step_lost(*k) for k in zip(b, c, strict=True)])
        out.said.append(f"{w['name']} ({len(at)} m): {_shares(b)} -> {_shares(c)}")
        out.lost += _stretches(base.fr, w["name"], at, lost,
                               [_became(*k) for k in zip(b, c, strict=True)], 1.0)
    return out


def _own_steps(p: Product, at: np.ndarray) -> list:
    """Per place ``(foot, way up, width)`` of the highest step of ``p`` within 6 to 8 m of
    it, read in 16 directions (of the ways across that one, the straightest), or None."""
    turn = np.radians(np.arange(0.0, 360.0, 22.5))
    ways = np.c_[np.sin(turn), np.cos(turn)]
    z, face = (v.reshape(len(at), len(ways), -1) for v in p.at(
        (at[:, None, None] + CUT[None, None, :, None] * ways[None, :, None]).reshape(-1, 2)))
    out = []
    for i in range(len(at)):
        got = [(round(z[i, j, k[1]] - z[i, j, k[0]], 1), CUT[k[0]] - CUT[k[1]],
                -abs(CUT[k[0]]), j, k) for j in range(len(ways))
               if (k := _jump(z[i, j], face[i, j], CUT[0], CUT[-1])) is not None]
        *_best, j, (k0, k1) = max(got) if got else (0, (0, 0))
        out.append((at[i] + CUT[k0] * ways[j], ways[j], CUT[k1] - CUT[k0]) if got else None)
    return out


def at_rows(base: Product, new: Product, rows: list) -> Check:
    """Check 1 at the places of the must-pass rows, read across the base's own step there,
    else across the candidate's: a step kept a step, and no step where the base had none."""
    named = [(r["line"], r["name"], q) for r in rows for q in r["places"]]
    out = Check("places: must-pass rows", [f"{len(named)} places of {len(rows)} rows"])
    if not named:
        return out
    at = np.c_[base.fr.enter(*np.array([q for *_n, q in named], float).T)]
    foot, to, wall = (np.array(v) for v in zip(*(
        b or c or (q, (0.0, 1.0), 0.5)
        for q, b, c in zip(at, _own_steps(base, at), _own_steps(new, at), strict=True)),
        strict=True))
    b, c = (cuts(p, foot, to, wall) for p in (base, new))
    zb, zc = base.at(at)[0], new.at(at)[0]
    for i, (line, name, _q) in enumerate(named):
        said = f"row {line} {name}"
        new_step = b[i].state in ("flat", "bank") and c[i].state in STEPS
        if step_lost(b[i], c[i]):
            out.lost.append(_place(base.fr, at[i], f"{said}: {_became(b[i], c[i])}", 1.0))
        elif new_step or (b[i].state in ("flat", "bank") and c[i].state == "no ground"):
            high = f" of {c[i].high - c[i].low:.1f} m" if new_step else ""
            out.lost.append(_place(base.fr, at[i], f"{said}: {b[i].state} -> {c[i].state}{high}",
                                   1.0))
        elif abs(zb[i] - zc[i]) > STEP_M:
            out.differ.append(_place(base.fr, at[i], f"{said}: ground {zc[i] - zb[i]:+.2f} m",
                                     abs(zb[i] - zc[i])))
    out.said[0] += f"; base {_shares(b)} -> {_shares(c)}"
    return out


# -- the author's ground -------------------------------------------------------

def _record(p: Product) -> dict:
    return p.side.get("authored_ground") or {}


def _structures(p: Product) -> dict:
    """``{(model, lat, lon): structure}``: two builds may number his structures apart."""
    field = list(_record(p).get("model_fields") or ())
    if "structure" not in field:
        return {}
    k = field.index("structure")
    return {tuple(m[:3]): str(m[k]) for m in _record(p).get("models") or ()}


def author_ground(pack: str, base: Product, new: Product):
    """``(his ground as the base built it, as the candidate did, why not)``: the pack's
    height file, each of his shapes moved by the height change its build recorded.  The
    file does not say which structure a shape went to, and the record not either: it is
    the one whose change brings the shape nearest the base's own ground."""
    from auto_patch_v2.airport import authored_ground as AG
    ground = AG.read(pack, lambda lon, lat: tuple(float(v) for v in base.fr.enter(lat, lon)))
    if ground is None:
        return None, None, "the pack ships no height file"
    ref = base if _record(base).get("shifts") else new
    moves = {k: float(v) for k, v in (_record(ref).get("shifts") or {}).items()}
    if not moves:
        return None, None, "the pack ships a height file and neither product used it"
    if _record(ref).get("file") != ground.sha256:
        return None, None, "the pack's height file is not the one these products were built from"
    # (what the converter read from a model is no ground he stated)
    own = [s for s in ground.ground() if not s.derived and not s.model]
    q, of = [], []
    for i, s in enumerate(own):
        x0, y0, x1, y1 = s.polygon.bounds
        d = max(CELL_M / 2.0, math.sqrt(s.polygon.area) / 10.0)
        g = np.stack(np.meshgrid(np.arange(x0 + d / 2, x1, d), np.arange(y0 + d / 2, y1, d)),
                     axis=-1).reshape(-1, 2)
        g = g[shapely.contains_xy(s.polygon, g[:, 0], g[:, 1])]
        q.append(g)
        of.append(np.full(len(g), i))
    q, of = np.concatenate(q), np.concatenate(of)
    z = ref.at(q)[0]
    name, much = list(moves), np.array(list(moves.values()))
    theirs = _structures(new)
    same = {k: theirs[m] for m, k in _structures(ref).items() if m in theirs}
    here, there = [], []
    for i, s in enumerate(own):
        off = z[of == i] - s.at(q[of == i])
        if not np.isfinite(off).any():
            continue
        k = name[np.abs(much - np.nanmedian(off)).argmin()]
        for out, by in ((here, moves[k]),
                        (there, (_record(new).get("shifts") or {}).get(same.get(k, k), moves[k]))):
            out.append(dc.replace(s, z=tuple(h + float(by) for h in s.z)))
    return *(dc.replace(ground, shapes=tuple(x)) for x in (here, there)), ""


def stated_steps(ground) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """``(at, to, levels, across)`` of every metre of an outline of his where the next
    ground he states, ``across`` a wall's room from it, stands half a metre higher: once,
    from the low side."""
    a, b = [np.zeros((0, 2))], [np.zeros((0, 2))]
    for s in ground.ground():
        for p in shapely.get_parts(s.polygon):
            for r in getattr(p, "interiors", ()) and (p.exterior, *p.interiors) or (p.exterior,):
                q = shapely.get_coordinates(shapely.segmentize(r, 1.0))
                a.append(q[:-1])
                b.append(q[1:])
    a, b = np.concatenate(a), np.concatenate(b)
    long = np.hypot(*(b - a).T) > 0.3
    mid, d = ((a + b) / 2.0)[long], (b - a)[long]
    n = np.c_[d[:, 1], -d[:, 0]] / np.hypot(*d.T)[:, None]
    at, to = np.concatenate([mid, mid]), np.concatenate([n, -n])
    low = ground.height(at - 0.3 * to)
    high, across = np.full(len(at), np.nan), np.zeros(len(at))
    for r in np.arange(0.25, WALL_M + 0.01, 0.25):
        gone = np.isnan(high)
        high[gone], across[gone] = ground.height(at[gone] + r * to[gone]), r
    ok = high - low >= STEP_M
    at, to, z, across = at[ok], to[ok], np.c_[low, high][ok], across[ok]
    # (two of his shapes share the outline: one station a metre)
    cell = np.unique(np.c_[np.floor(at), np.round(to)], axis=0, return_index=True)[1]
    return at[cell], to[cell], z[cell], across[cell]


def at_stated(base: Product, new: Product, his, his_new) -> Check:
    """Check 1 at every step the author states: a step, each side within half a metre."""
    at, to, z, wall = stated_steps(his)
    out = Check("places: steps the author states", [])
    if not len(at):
        out.said.append("none")
        return out
    b, c = (cuts(p, at, to, wall) for p in (base, new))
    move = np.nan_to_num(his_new.height(at - 0.3 * to) - z[:, 0])

    def held(k: Cut, i: int, d: float) -> bool:
        return abs(k.low - z[i, 0] - d) <= STEP_M and abs(k.high - z[i, 1] - d) <= STEP_M
    level = np.array([b[i].state == c[i].state == "step" and held(b[i], i, 0.0)
                      and not held(c[i], i, 0.0) and not held(c[i], i, float(move[i]))
                      for i in range(len(at))])
    lost = level | np.array([step_lost(*k) for k in zip(b, c, strict=True)])
    why = ["the step is off his levels" if level[i] else _became(b[i], c[i])
           for i in range(len(at))]
    out.said.append(f"{len(at)} m: {_shares(b)} -> {_shares(c)}")
    out.lost = _stretches(base.fr, "his step", at, lost, why, 1.0)
    return out


def _off_his(ground, q: np.ndarray, z: np.ndarray) -> np.ndarray:
    """How far heights ``z`` stand off his ground at ``q``: of the nearest of his shapes
    there, for where two lie either may be the one that shows (nan: none, or no height)."""
    off = np.full(len(q), np.nan)
    own = ground.ground()
    i, k = shapely.STRtree([s.polygon for s in own]).query(shapely.points(q),
                                                           predicate="intersects")
    for n in np.unique(k):
        at = i[k == n]
        d = z[at] - own[n].at(q[at])
        off[at] = np.where(np.isnan(off[at]) | (np.abs(d) < np.abs(off[at])), d, off[at])
    return off


def author_used(base: Product, new: Product, his, his_new) -> Check:
    """Check 3: his ground on a grid, where each product has it within half a metre."""
    out = Check("author's ground", [])
    plan = shapely.union_all([s.polygon for s in his.ground()], grid_size=0.01)
    shapely.prepare(plan)
    x0, y0, x1, y1 = plan.bounds
    q = np.stack(np.meshgrid(np.arange(x0, x1, CELL_M), np.arange(y0, y1, CELL_M)),
                 axis=-1).reshape(-1, 2)
    q = q[shapely.contains_xy(plan, q[:, 0], q[:, 1])]
    zb, zc = base.at(q)[0], new.at(q)[0]
    db, dn = _off_his(his, q, zb), _off_his(his_new, q, zc)
    # (nor is ground lost that stands where it stood, however his structures are numbered)
    ok_b = np.abs(db) <= STEP_M
    ok_c = (np.abs(dn) <= STEP_M) | (np.abs(_off_his(his, q, zc)) <= STEP_M)
    for name, z, ok in (("base", zb, ok_b), ("candidate", zc, ok_c)):
        used = np.isfinite(z)
        out.said.append(f"{name}: ground of ours on {100 * used.mean():.0f}% of his "
                        f"{len(q) * CELL_M ** 2:,.0f} m2, {100 * ok.mean():.0f}% within 0.5 m")
    if not _record(new).get("shifts"):
        out.lost.append(_place(base.fr, _middle(q), "the pack ships a height file and the "
                               "candidate used none of it", len(q) * CELL_M ** 2))
    i = np.flatnonzero(ok_b & ~ok_c)
    for g in _groups(q[i], 1.5 * CELL_M):
        k = i[g]
        if len(k) * CELL_M ** 2 >= LEAST_M2:
            gone = np.isnan(zc[k]).mean() > 0.5
            off = 0.0 if gone else float(np.nanmedian(dn[k]))
            out.lost.append(_place(base.fr, _middle(q[k]), f"{len(k) * CELL_M ** 2:,.0f} m2 "
                                   + ("not graded" if gone else f"{off:+.2f} m off his level"),
                                   len(k) * CELL_M ** 2))
    return out


# -- the whole airport ---------------------------------------------------------

def still_graded(base: Product, new: Product) -> Check:
    """Check 2: plan of the base the candidate does not grade, slivers left out."""
    b, c = base.plan(), new.plan()
    lost, more = (shapely.get_parts(k.buffer(-0.5)) for k in (b.difference(c), c.difference(b)))
    big = [p for p in lost if p.area >= LEAST_M2]
    out = Check("ground graded", [
        f"base {b.area:,.0f} m2, candidate {c.area:,.0f}; no longer graded "
        f"{shapely.area(lost).sum():,.0f} m2, new {shapely.area(more).sum():,.0f}"])
    out.lost = [_place(base.fr, p.representative_point().coords[0],
                       f"{p.area:,.0f} m2 no longer graded", p.area) for p in big]
    return out


def pavement(base: Product, new: Product) -> Check:
    """Check 4: aircraft pavement at the points both products hold; the thresholds."""
    mine, theirs = (np.unique(np.concatenate([np.concatenate(p.rings[k]) for k in
                                              np.flatnonzero(p.paved)] or [[]])).astype(int)
                    for p in (base, new))
    out = Check("aircraft pavement", [])
    if not len(mine) or not len(theirs):
        out.said.append("no aircraft pavement in "
                        + " nor ".join(n for n, k in (("the base", mine), ("the candidate", theirs))
                                       if not len(k)))
        if len(mine):
            out.lost.append(_place(base.fr, _middle(base.xy[mine]), "all of it is gone", len(mine)))
        return out
    d, j = cKDTree(new.xy[theirs]).query(base.xy[mine])
    same = d <= SAME_M
    k, dz = mine[same], (new.z[theirs[j]] - base.z[mine])[same]
    # (a point the candidate drew anew is read inside its pavement, not judged: the two
    # maps' triangles differ there)
    off = np.abs(dz) > PAVEMENT_M + 1e-9
    out.said.append(f"{same.sum()} of {len(mine)} points in both; {off.sum()} differ by over "
                    f"{PAVEMENT_M} m, largest {np.abs(dz).max(initial=0.0):.2f} m")
    for g in _groups(base.xy[k[off]], 40.0):
        at, by = base.xy[k[off]][g], dz[off][g]
        w = np.abs(by).argmax()
        out.lost.append(_place(base.fr, at[w], f"pavement moved {by[w]:+.2f} m ({len(g)} points)",
                               abs(by[w])))
    gone = shapely.get_parts(base.plan(base.paved).difference(new.plan(new.paved)).buffer(-0.5))
    out.differ = [_place(base.fr, p.representative_point().coords[0],
                         f"{p.area:,.0f} m2 no longer aircraft pavement", p.area)
                  for p in gone if p.area >= LEAST_M2]
    pins = base.side.get("runway_end_pins") or []
    bad = 0
    for r in pins:
        q = np.array(base.fr.enter(r["lat"], r["lon"]), float)
        z = [p.z[t[np.hypot(*(p.xy[t] - q).T).argmin()]] if np.hypot(*(p.xy[t] - q).T).min() <= 0.5
             else math.nan for p, t in ((base, mine), (new, theirs))]
        if math.isfinite(z[0]) and not abs(z[1] - z[0]) <= PAVEMENT_M + 1e-9:
            bad += 1
            out.lost.append(_place(base.fr, q, f"threshold {r['end']}: {z[0]:.2f} -> {z[1]:.2f} m",
                                   abs(np.nan_to_num(z[1] - z[0], nan=99.0))))
    out.said.append(f"{len(pins)} thresholds, {bad} moved")
    return out


def _steep(p: Product) -> tuple[np.ndarray, np.ndarray]:
    """``(middle, rise)`` of every pair of the product's edge points under :data:`RUN_M`
    apart that rise over :data:`RISE_M`."""
    a = np.concatenate([r for rs in p.rings for r in rs])
    b = np.concatenate([np.roll(r, -1) for rs in p.rings for r in rs])
    a, b = np.unique(np.sort(np.c_[a, b], axis=1), axis=0).T
    n = np.maximum(np.ceil(np.hypot(*(p.xy[b] - p.xy[a]).T) / RUN_M), 1).astype(int)
    e = np.repeat(np.arange(len(a)), n)
    f = ((np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)) / n[e])[:, None]
    q = np.c_[p.xy, p.z]
    q = np.unique(np.concatenate([q[a], q[b], q[a][e] + f * (q[b] - q[a])[e]]).round(3), axis=0)
    k = cKDTree(q[:, :2]).query_pairs(RUN_M, output_type="ndarray")
    rise = np.abs(q[k[:, 0], 2] - q[k[:, 1], 2])
    k, rise = k[rise > RISE_M], rise[rise > RISE_M]
    return (q[k[:, 0], :2] + q[k[:, 1], :2]) / 2.0, rise


def steep(base: Product, new: Product, known: list[np.ndarray]) -> Check:
    """Check 5: steep ground of the candidate the base has not, off the base's walls and
    models and the ``known`` ones; beside a wall only the candidate records it is listed."""
    (was, _r), (at, rise) = _steep(base), _steep(new)
    out = Check("steep ground", [])

    def off(xy, lines):
        pts = [ln for ln in lines if len(ln)]
        return np.ones(len(xy), bool) if not pts or not len(xy) else \
            cKDTree(np.concatenate(pts)).query(xy)[0] > CLEAR_M
    fresh = off(at, [was]) & off(at, [*base.walls_and_models(), *known])
    bare = off(at, new.walls_and_models())
    for where, which in ((out.lost, fresh & bare), (out.differ, fresh & ~bare)):
        for g in _groups(at[which], CLEAR_M):
            w = rise[which][g].argmax()
            where.append(_place(base.fr, at[which][g][w], f"rises {rise[which][g][w]:.1f} m in "
                                f"under {RUN_M:.0f} m", rise[which][g][w]))
    out.said.append(f"{len(out.lost)} new places at no wall or model, {len(out.differ)} beside "
                    "a wall only the candidate records")
    return out


def product_defects(surf, side: dict, icao: str) -> tuple[dict, dict]:
    """``(families, rows)`` the app would refuse this product for: the engine's readers,
    gate and ring check on the ``GradedSurface`` and the publication as written (also
    ``v2_solve_replay.py --emit``'s, which exits non-zero on one)."""
    from auto_patch_v2.emit.ring_fold import ring_folds
    from auto_patch_v2.law import Law
    from auto_patch_v2.pipeline.verify_stage import with_folds
    from auto_patch_v2.verify.census import DEFECT_KEYS, census_frame, defect_gate
    law = Law.for_airport(icao)
    rows = census_frame(surf, law, side, only=DEFECT_KEYS)[1]
    return with_folds(defect_gate(law, rows)[0], rows, ring_folds(surf))


def defects(base: Product, new: Product) -> Check:
    """Check 6: absolute, for the app refuses the airport."""
    from auto_patch_v2.emit.surface import GradedSurface
    out = Check("verify DEFECT", [])
    for name, p in (("base", base), ("candidate", new)):
        fams, rows = product_defects(GradedSurface.from_dict(p.doc), p.side, p.icao)
        out.said.append(f"{name}: " + (", ".join(f"{k} {n}" for k, n in fams.items()) or "none"))
        if p is new:
            for k in fams:
                for r in rows[k]:
                    ll = r.get("site_ll") or [p.fr.leave(0.0, 0.0)]
                    what = f"{k}: {r.get('way_a')} {r.get('reading') or ''}"
                    out.lost.append(_place(p.fr, p.fr.enter(*ll[0]), what,
                                           r.get("magnitude_m") or 0.0))
    return out


# -- the edges at a wall -------------------------------------------------------

@dc.dataclass
class Edges:
    """The ground at every metre of one side of the walls: how far out of the line (``-``:
    in the wall) it begins, its face, and the metre's place and way out."""

    at: np.ndarray
    out: np.ndarray
    off: np.ndarray
    face: np.ndarray


def _metres(line) -> tuple[np.ndarray, np.ndarray]:
    """``(place, way out: right of the line)`` at every metre of it."""
    s = np.arange(0.5, max(line.length, 0.51), 1.0)
    at, a, b = (shapely.get_coordinates(shapely.line_interpolate_point(line, np.clip(
        s + d, 0.0, line.length))) for d in (0.0, -ON_M, ON_M))
    d = (b - a) / np.hypot(*(b - a).T)[:, None]
    return at, np.c_[d[:, 1], -d[:, 0]]


def _edges(p: Product, tree, at: np.ndarray, out: np.ndarray) -> Edges:
    """Where the ground of ``p`` that lies out of each metre begins (nan: none in 2 m)."""
    rays = shapely.linestrings(np.stack([at - IN_M * out, at + 2.0 * out], axis=1))
    front = shapely.linestrings(np.stack([at + 0.05 * out, at + 2.0 * out], axis=1))
    i, f = tree.query(front, predicate="intersects")
    keep = shapely.length(shapely.intersection(front[i], p.plans[f])) > 0.05
    i, f = i[keep], f[keep]
    on, k = shapely.get_coordinates(shapely.intersection(rays[i], p.plans[f]), return_index=True)
    d = ((on - at[i[k]]) * out[i[k]]).sum(axis=1)
    off, face = np.full(len(at), np.nan), np.full(len(at), -1)
    for q in np.argsort(-d, kind="stable"):
        off[i[k[q]]], face[i[k[q]]] = d[q], f[k[q]]
    return Edges(at, out, off, face)


def _shared(p: Product, rooms: list) -> np.ndarray:
    """The points of ``p`` by a wall, off its ends, with faces on both sides of it."""
    pts = shapely.STRtree(shapely.points(p.xy))
    of: dict[int, set] = {}
    for f, rings in enumerate(p.rings):
        for r in rings:
            for i in r.tolist():
                of.setdefault(i, set()).add(f)
    got = set()
    for front, back, room in rooms:
        near = pts.query(room, predicate="dwithin", distance=SAME_M)
        s = shapely.line_locate_point(front, pts.geometries[near])
        for i in near[(s > STEP_M) & (s < front.length - STEP_M)].tolist():
            about = pts.geometries[i].buffer(GAP_M)
            # (what of a face is there without the point is no ground of it)
            here = shapely.union_all([q for f in of.get(i, ()) for q in shapely.get_parts(
                p.plans[f].intersection(about)) if q.dwithin(pts.geometries[i], SAME_M)])
            sides = {k for k, q in enumerate((front, back)) if here.intersection(
                shapely.make_valid(q.buffer(-GAP_M, single_sided=True))).difference(
                    room).area > SAME_M}
            if len(sides) > 1:
                got.add(i)
    return p.xy[sorted(got)].reshape(-1, 2)


def _held_by(p: Product, e: Edges) -> np.ndarray:
    """What keeps the ground off its line at each metre."""
    refs = np.array([str(f["ref"]) for f in p.doc["faces"] if len(f["ring"]) >= 3] + [""])
    strip = np.array([r == "graded_strip" for r in p.role] + [False]) & ~np.char.startswith(
        refs, "adjacent_ground:wall:")
    models = [_dense(np.c_[p.fr.enter(*np.array(r["face"], float).T)])
              for r in p.side.get("wall_lines") or ()]
    by_model = cKDTree(np.concatenate(models)).query(e.at)[0] < WALL_M if models else \
        np.zeros(len(e.at), bool)
    floor = np.char.startswith(refs[e.face].astype(str), "object_floor") & (e.off < 0.0)
    return np.select([e.face < 0, np.append(p.paved, False)[e.face], strip[e.face], floor,
                      by_model], ["no ground", *HELD], "nothing known")


def wall_edges(base: Product, new: Product) -> Check:
    """Check 7: both products at the lines the candidate records."""
    out = Check("edges at the walls", [])
    rows = [r for r in new.side.get("retaining_walls") or () if r.get("back_ll")]
    if not rows:
        out.said.append("no wall that holds ground is recorded")
        return out
    lines = [[shapely.LineString(np.c_[base.fr.enter(*np.array(r[k], float).T)])
              for k in ("front_ll", "back_ll")] for r in rows]
    rooms = [(a, b, shapely.make_valid(shapely.Polygon([*a.coords, *b.coords])))
             for a, b in lines]
    inner = shapely.union_all([q for *_l, q in rooms]).buffer(-2.0 * ON_M)
    trees = [shapely.STRtree(p.plans) for p in (base, new)]
    for k, name in enumerate(("low", "high")):
        at, way = (np.concatenate(v) for v in zip(*(_metres(q[k]) for q in lines), strict=True))
        other = shapely.STRtree([q[1 - k] for q in lines])
        across = shapely.get_coordinates(shapely.get_point(shapely.shortest_line(
            shapely.points(at), other.geometries[other.nearest(shapely.points(at))]), 1))
        z = [new.at(q)[0] for q in (at + way, across - way)]
        # (a wall in or against another: the step is at the outer line of the two)
        use = (np.abs(z[0] - z[1]) >= STEP_M) & ~shapely.intersects(inner, shapely.points(at))
        at, way, across = at[use], way[use], across[use]
        b, c = (_edges(p, t, at, way) for p, t in zip((base, new), trees, strict=True))
        on = [np.abs(e.off) <= ON_M for e in (b, c)]
        why = _held_by(new, c)
        free = ~np.isin(why, HELD) | on[1]
        out.said += [f"{name} edge within 1 cm: {on[0].sum()} -> {on[1].sum()} of {len(at)} m, "
                       f"{100.0 * on[1][free].mean() if free.any() else 100.0:.0f}% of the "
                       f"{free.sum()} m nothing holds off", *(
                           f"{name} edge off at {w}: {n} m" for w, n in zip(
                               *np.unique(why[~on[1]], return_counts=True), strict=True))]
        out.lost += _stretches(base.fr, f"{name} edge", at, on[0] & ~on[1], why, 1.0)
        out.differ += _stretches(base.fr, f"{name} edge off its line", at, ~on[1], [
            f"{w}, {d:+.2f} m" for w, d in zip(why, c.off, strict=True)], 1.0)
        if k == 0:
            far = np.hypot(*(across - at).T)
            gap = [np.nanmedian(far + e.off + _edges(p, t, across, -way).off) if len(at)
                   else math.nan for e, p, t in zip((b, c), (base, new), trees, strict=True)]
    out.said.append(f"gap in the ground, median: {gap[0]:.2f} -> {gap[1]:.2f} m")
    was, now = (_shared(p, rooms) for p in (base, new))
    out.said.append(f"points with ground on both sides of a wall: {len(was)} -> {len(now)}")
    for q in now:
        row = _place(base.fr, q, "a point shared across a wall", 1.0)
        (out.differ if len(was) and cKDTree(was).query(q)[0] <= STEP_M else out.lost).append(row)
    return out


# -- one airport ---------------------------------------------------------------

def off_survey(base: Product, new: Product, survey) -> Check:
    """Check 8: where the candidate's ground is further from the ``survey`` (``(x, y)`` in
    metres of the frame -> heights) than the base's; a building's pad stands off it on
    purpose, and is counted alone."""
    out = Check("ground off the survey", [])
    if not callable(survey):        # (why there is none: what could not be read is no pass)
        out.said.append(survey or "no survey given")
        out.lost = [_place(base.fr, _middle(base.xy), survey, 1.0)] if survey else []
        return out
    x, y = (np.arange(a, b, SURVEY_CELL_M) for a, b in zip(
        base.xy.min(axis=0), base.xy.max(axis=0), strict=True))
    q = np.stack(np.meshgrid(x, y), axis=-1).reshape(-1, 2)
    got = [p.at(q) for p in (base, new)]
    both = np.isfinite(got[0][0]) & np.isfinite(got[1][0])
    q = q[both]
    s = np.asarray(survey(q[:, 0], q[:, 1]), float)
    pad = np.zeros(len(q), bool)
    off = []
    for p, (z, k) in zip((base, new), got, strict=True):
        pad |= np.isin(np.array(p.role, object)[k[both]], BUILDING)
        off.append(np.abs(z[both] - s))
    ha = SURVEY_CELL_M ** 2 / 1e4
    for word, which in (("open ground", ~pad), ("under buildings", pad)):
        b, c = (d[which & np.isfinite(s)] for d in off)
        out.said.append(f"{word} {len(b) * ha:.1f} ha: mean {b.mean():.2f} -> {c.mean():.2f} m, "
                        f"over 3 m {(b > 3.0).sum() * ha:.1f} -> {(c > 3.0).sum() * ha:.1f} ha"
                        if len(b) else f"{word}: none in both")
    worse = off[1] - off[0]
    at = np.flatnonzero(~pad & (worse > STEP_M))
    for g in _groups(q[at], 2.0 * SURVEY_CELL_M):
        w = at[g[worse[at[g]].argmax()]]
        if len(g) * SURVEY_CELL_M ** 2 >= LEAST_M2:
            out.lost.append(_place(
                base.fr, q[w], f"{off[0][w]:.1f} -> {off[1][w]:.1f} m off the survey, "
                f"{len(g) * SURVEY_CELL_M ** 2:,.0f} m2", worse[w] * len(g)))
    return out


def survey_of(base: Product):
    """The survey the engine itself graded the product's airport on, in metres of its frame;
    the reason where it cannot be read."""
    from auto_patch_v2.airport.dem_production import ColdDemFrame, load_production_dem
    from auto_patch_v2.model.frame import Frame
    from auto_patch_v2.planar.__main__ import default_inputs
    from pyproj import Transformer
    made, at = base.doc["frame"], default_inputs()
    frame = Frame(base.icao, tuple(made["origin"]), made["identity_dp"])
    try:
        dem = load_production_dem(frame, base.icao, at.elevation_root, at.osm_root,
                                  at.xplane_root, out=lambda _m: None)
    except (ColdDemFrame, OSError, ValueError) as e:
        return f"no survey: {type(e).__name__}: {e}"
    # (the frame's own ``transformers`` take a point at a time)
    to_xy = Transformer.from_crs("EPSG:4326", frame.crs, always_xy=True).transform

    def read(x, y) -> np.ndarray:
        la, lo = base.fr.leave(x, y)
        return np.asarray(dem.z_many(*to_xy(lo, la)), float)
    return read


def compare(base: Product, new: Product, walls=(), rows=(), pack: str = "",
            survey: "_t.Callable | str | None" = None) -> list[Check]:
    """The eight checks, in their order."""
    out = [at_walls(base, new, list(walls))]
    his, his_new, why = author_ground(pack, base, new) if pack else (None, None, "no pack folder")
    known = [np.c_[base.fr.enter(*np.array(w["at"], float)[:, :2].T)] for w in walls]
    if his is not None:
        out.append(at_stated(base, new, his, his_new))
        known.append(stated_steps(his)[0])
    out += [at_rows(base, new, list(rows)), still_graded(base, new)]
    out.append(author_used(base, new, his, his_new) if his is not None else
               Check("author's ground", [why], [] if "no " in why else
                     [_place(base.fr, base.xy.mean(axis=0), why, 1.0)]))
    return [*out, pavement(base, new), steep(base, new, known), defects(base, new),
            wall_edges(base, new), off_survey(base, new, survey)]


def report(icao: str, checks: list[Check], top: int) -> list[str]:
    """The table, then the places, the largest of each check first."""
    out = [f"{icao}: ground lost against the base: "
           f"{'PASS' if all(c.ok for c in checks) else 'FAIL'}"]
    for c in checks:
        out.append(f"  {'PASS' if c.ok else 'FAIL'}  {c.name:32s} lost {len(c.lost):3d}  "
                   f"different {len(c.differ):3d}  " + "; ".join(c.said[:2] if len(c.said) < 3
                                                                 else [f"{len(c.said)} lines"]))
    for c in checks:
        if len(c.said) > 2:
            out += [f"  -- {c.name}", *(f"       {s}" for s in c.said)]
        for word, rows in (("LOST", c.lost), ("different", c.differ)):
            rows = sorted(rows, key=lambda r: -r["size"])
            out += [f"  {word} {c.name}: {r['lat']:.6f},{r['lon']:.6f}  {r['what']}"
                    for r in rows[:top]]
            if len(rows) > top:
                out.append(f"  ... and {len(rows) - top} more {word} ({c.name}; --json has all)")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("icao", type=str.upper)
    ap.add_argument("candidate")
    ap.add_argument("base")
    ap.add_argument("--pack", help="the airport's pack folder (default: the base's, installed)")
    ap.add_argument("--walls", default=os.path.join(HERE, "owner_walls.json"))
    ap.add_argument("--rows", default=os.path.join(ROOT, "docs", "SEATING-REGRESSIONS.md"))
    ap.add_argument("--json")
    ap.add_argument("--top", type=int, default=8)
    a = ap.parse_args(argv)
    began = time.time()
    base = Product(a.base, a.icao)
    new = Product(a.candidate, a.icao, base.fr)
    if a.pack is None:
        from drawn_gate import _custom_scenery
        a.pack = os.path.join(_custom_scenery(None), base.doc["provenance"].get("pack") or "?")
    if not os.path.isdir(a.pack):
        ap.error(f"no pack folder {a.pack}: name it with --pack")
    from handover_check import read_rows
    (la0, lo0), (la1, lo1) = base.ll.min(axis=0), base.ll.max(axis=0)
    with open(a.walls, encoding="utf-8") as fh:
        walls = [w for w in json.load(fh)["walls"] if w["icao"] == a.icao]
    got = compare(base, new, walls, read_rows(a.rows, a.icao, (lo0, la0, lo1, la1)), a.pack,
                  survey_of(base))
    print("\n".join(report(a.icao, got, a.top)))
    print(f"  {time.time() - began:.0f} s; candidate {a.candidate}; base {a.base}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump({c.name: dict(dc.asdict(c), ok=c.ok) for c in got}, fh, indent=1)
    return int(not all(c.ok for c in got))


if __name__ == "__main__":
    sys.exit(main())

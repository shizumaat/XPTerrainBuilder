"""THE JUDGE READ (issue #2440; owner 2026-12-15T22:33Z: "the groundside
solve ... should not be needed to judge pads and object group seating").

``tools/v2_solve_replay.py --replay PKL --from classify --judge`` re-runs the
capture's front half (classify and the planar maps served from the stage
cache when their code keys hold, :func:`judge_cache`), solves stage 0 and
stage 1 (the airside), seats every object group between the stages
(``constraints/group_seat``) and STOPS before the stage-2 groundside solve:
the build's own stage-2 rewrite runs, then :class:`StageOneDone` carries its
levels and report out of ``solve_design`` (:func:`stopping`) -- the solver
is not touched.

WHAT IS VALID WITHOUT STAGE 2 (:data:`VALID`) and what needs the full
replay (:data:`NEEDS_FULL`) are printed with every judge read.  The rule:
a number is the judge's when everything it reads is decided before stage 2
-- the arrangement (classify, planar), stage 1's airside levels (stage 2's
constants), and the seats chosen between the stages from them.

``--judge-against DIR`` (a full replay's ``--emit`` folder) is the equality
check: the seats against its rebake plan's ``group_seats``
(:func:`compare_seats`), the airside surface against its graded surface
(:func:`compare_surface`), and the airside census on the same faces at the
two surfaces' heights (:func:`airside_census`).

THE PRELUDE RECORD (:func:`prelude_load` / :func:`prelude_save`): the
capture read and every re-derivation before classify (outline groups,
connectors, the pack read, clusters, underside maps, group records) kept
as one pickle in the judge's cache folder, keyed on the capture file, the
arms and the hash seed, and witnessed by the code it ran (every engine
module imported by then and every law table, by content:
:func:`code_witness`) and the pack resources' stamps; its log lines are
said again on a hit.  The OSM and mod-cache files the re-derivations read are
not witnessed: delete the folder after changing them.

Twin: ``tests/test_replay_judge.py`` (synthetic)."""
from __future__ import annotations

import dataclasses as _dc
import json
import typing as _t
from pathlib import Path

__all__ = ["VALID", "NEEDS_FULL", "StageOneDone", "stopping", "without_clocks", "judge_cache",
           "seat_table", "seat_lines", "compare_seats", "known_heights",
           "airside_surface", "with_heights", "compare_surface", "airside_census",
           "census_diff", "solver_rows", "census_sites", "site_lines",
           "validity_lines", "load_full", "judge_read", "said", "prelude_key",
           "code_witness", "prelude_load", "prelude_save", "PRODUCTS", "PAD_LEVELS_MAX",
           "final_seats", "pad_levels", "compare_products", "stage2_read"]

#: what the judge read publishes, each with WHY it needs no stage-2 solve
VALID: tuple[tuple[str, str], ...] = (
    ("pad read", "the arrangement's pad/airside publication (re-node, weld, cluster "
                 "mismatch, nested pads): the planar stage, before any solve"),
    ("links", "the connector link table (outline groups): read on the partition"),
    ("seat part sets, class and source", "chosen between the stages "
                                         "(constraints/group_seat)"),
    ("seat z0, sources airside / held / airside-by-contact", "read off stage 1's airside "
                                                             "levels, never moved by stage 2"),
    ("airside surface", "every vertex stage 1 levels is a stage-2 constant"),
    ("airside census", "the verify census families on the airside faces whose every vertex "
                       "stage 1 levelled, at stage 1's heights, with the publication's keys "
                       "that read no solved height"),
)

#: what only the full replay (or the build) can say
NEEDS_FULL: tuple[str, ...] = (
    "seat z0 of a groundside / ground group with pads (stage 2 places it: its datum)",
    "seat z0 of a pad-less or isolated group (read on the solved surface at publication)",
    "every census row reading a groundside height: the groundside and mixed rows, "
    "hard_conflict (stage 2's relaxations), the harness census lawtrue totals",
    "the publication keys that read solved heights (crown drops, cluster pads, "
    "platforms, landings, terrace joints) and the census rows they exempt or price",
    "the emitted patch, the rebake plan and the drawn-gate prediction",
)


class StageOneDone(Exception):
    """Raised out of ``solve_design`` by :func:`stopping` once the stage-2
    rewrite has run: ``levels`` stage 1's levels (the jetway strips
    projected), ``report`` the rewrite's report (the group seats under
    ``group_seat``, ``stage2_fixed`` / ``stage2_free``)."""

    def __init__(self, levels: _t.Mapping[int, float], report: _t.Mapping[str, _t.Any]):
        super().__init__("stage 1 solved; the judge stops before stage 2")
        self.levels = dict(levels)
        self.report = dict(report)


def stopping(rewrite: _t.Callable) -> _t.Callable:
    """The build's stage-2 rewrite, then :class:`StageOneDone` -- stage 2
    is never assembled."""
    def _rewrite(levels):
        _cs2, rep = rewrite(levels)
        raise StageOneDone(levels, rep)
    return _rewrite


def without_clocks(airport: _t.Any) -> _t.Any:
    """``airport`` with its partition's outline-group clock (``footprint.
    seconds``, how long the labels took) at zero: a capture's partition has
    no reading digest, so the stage cache names it by VALUE, and a clock
    would name every run's airport anew."""
    part = getattr(airport, "partition", None)
    fp = getattr(part, "footprint", None)
    if not (_dc.is_dataclass(fp) and hasattr(fp, "seconds") and _dc.is_dataclass(part)):
        return airport
    return _dc.replace(airport, partition=_dc.replace(part, footprint=_dc.replace(fp, seconds=0.0)))


def judge_cache(icao: str, airport: _t.Any, law: _t.Any, root: "str | Path",
                objects: _t.Any, report: _t.Any, pack: "str | None" = None) -> _t.Any:
    """The judge's ``FrontCache`` (``pipeline/front_cache``, the ONE
    writer): classify and the planar maps keyed on their code and inputs
    exactly as the build keys them, written to ``root`` (the judge's own
    folder, never the pack's mod cache), so a repeat judge on unchanged
    code serves them.  ``pack``: the reading's name as the prelude record
    kept it (:func:`prelude_save`), never re-taken off a revived reading."""
    from auto_patch_v2.pipeline import front_cache as _front
    Path(root).mkdir(parents=True, exist_ok=True)
    fc = _front.FrontCache(icao, airport, law, enabled=True, mod_cache_root=str(root),
                           pack=(objects, report), write=True)
    if pack is not None and fc.pack is not None:
        fc.pack = pack
    return fc


def seat_table(seats: _t.Iterable[_t.Mapping[str, _t.Any]]) -> list[dict]:
    """One row per seat the rewrite chose: ``gid``, ``source``,
    ``stations``, ``pids`` (sorted) and ``stage`` -- 1 when its ``z0`` is
    final now, 2 when stage 2 places it (a ``datum``) or publication reads
    it (a ``read``); ``z0`` is ``None`` for a stage-2 seat (``estimate``
    keeps the rewrite's number); ``read``: publication reads the seat (and
    may name its source anew, ``constraints/group_publish``)."""
    out = []
    for r in seats or ():
        late = "datum" in r or bool(r.get("read"))
        out.append({"gid": int(r["gid"]), "source": str(r["source"]), "read": bool(r.get("read")),
                    "stations": int(r.get("stations") or 0),
                    "pids": sorted(int(p) for p in r.get("pids") or ()),
                    "stage": 2 if late else 1,
                    "z0": None if late else round(float(r["z0"]), 3),
                    "estimate": None if r.get("z0") is None else round(float(r["z0"]), 3)})
    return sorted(out, key=lambda s: s["gid"])


def seat_lines(icao: str, table: _t.Sequence[dict]) -> list[str]:
    """The seat table's summary and its stage-1 seats, one line each."""
    by: dict[tuple[str, int], int] = {}
    for s in table:
        by[(s["source"], s["stage"])] = by.get((s["source"], s["stage"]), 0) + 1
    out = [f"[{icao}] [judge] seats {len(table)}: " + ", ".join(
        f"{src} {n} (stage {st})" for (src, st), n in sorted(by.items()))]
    out += [f"[{icao}] [judge]   g{s['gid']} {s['source']} z0 {s['z0']} "
            f"stations {s['stations']} parts {len(s['pids'])}" for s in table if s["stage"] == 1]
    return out


def compare_seats(table: _t.Sequence[dict], plan: _t.Sequence[_t.Mapping[str, _t.Any]],
                  tol_m: float = 0.0005) -> dict[str, _t.Any]:
    """The judge's seats against a full replay's rebake plan
    ``group_seats``: groups on one side only, part sets, sources and
    stations that differ, and the stage-1 ``z0`` MOVERS (``|dz| > tol_m``:
    the plan rounds to the millimetre); stage-2 seats are counted, never
    compared by height unless the table gives their ``z0``
    (:func:`final_seats`), and a seat publication reads keeps the source
    publication names (``republished``: counted, not a difference)."""
    full = {int(s["gid"]): s for s in plan or ()}
    mine = {s["gid"]: s for s in table}
    rep: dict[str, _t.Any] = {
        "judge": len(mine), "full": len(full),
        "only_judge": sorted(set(mine) - set(full)), "only_full": sorted(set(full) - set(mine)),
        "parts": [], "source": [], "stations": [], "movers": [], "stage1": 0, "stage2": 0,
        "republished": []}
    for gid in sorted(set(mine) & set(full)):
        a, b = mine[gid], full[gid]
        if a["pids"] != sorted(int(p) for p in b.get("pids") or ()):
            rep["parts"].append(gid)
        if a["source"] != b.get("source"):
            rep["republished" if a.get("read") else "source"].append(
                [gid, a["source"], b.get("source")])
        if a["stations"] != int(b.get("stations") or 0):
            rep["stations"].append([gid, a["stations"], b.get("stations")])
        rep["stage2" if a["stage"] == 2 else "stage1"] += 1
        if a["z0"] is None:
            continue
        dz = float(b["z0"]) - a["z0"]
        if abs(dz) > tol_m:
            rep["movers"].append([gid, a["z0"], float(b["z0"]), round(dz, 3)])
    rep["identical"] = not any(rep[k] for k in ("only_judge", "only_full", "parts", "source",
                                                "stations", "movers"))
    return rep


def known_heights(levels: _t.Mapping[int, float],
                  report: _t.Mapping[str, _t.Any]) -> dict[int, float]:
    """Every height decided before stage 2: stage 1's levels, less the
    vertices the rewrite hands to stage 2 (``stage2_free``), plus the ones
    it fixes (``stage2_fixed``: a walled apron's rise, a generated deck's
    no-bridge airside) -- exactly ``solve/design``'s stage-2 constants."""
    free = {int(v) for v in report.get("stage2_free") or ()}
    out = {int(v): float(z) for v, z in levels.items() if int(v) not in free}
    out.update({int(v): float(z) for v, z in (report.get("stage2_fixed") or {}).items()})
    return out


def airside_surface(surface: _t.Any, known: _t.Container[int]) -> _t.Any:
    """``surface`` cut to its AIRSIDE faces whose every vertex is ``known``
    (and the breaklines over known vertices alone): the part of the
    product stage 2 cannot move."""
    faces = [f for f in surface.faces if f.side == "airside"
             and all(v in known for v in f.ring)
             and all(v in known for h in f.holes for v in h)]
    bls = [b for b in surface.breaklines if b.vertices and all(v in known for v in b.vertices)]
    used = ({v for f in faces for v in f.ring} | {v for f in faces for h in f.holes for v in h}
            | {v for b in bls for v in b.vertices})
    return _dc.replace(surface, faces=tuple(faces), breaklines=tuple(bls),
                       vertices=tuple(v for v in surface.vertices if v.id in used))


def with_heights(surface: _t.Any, z: _t.Mapping[int, float]) -> _t.Any:
    """``surface`` with each vertex's ``z`` read from ``z`` (by id)."""
    return _dc.replace(surface, vertices=tuple(_dc.replace(v, z=float(z[v.id]))
                                               for v in surface.vertices))


def compare_surface(judge: _t.Any, graded: _t.Any, tol_m: float = 0.0005) -> dict[str, _t.Any]:
    """The judge's airside surface against a full replay's graded surface,
    vertex by vertex (by id, the identity lat/lon checked): how many were
    read, missing, off their key, moved past ``tol_m`` (both carry
    centimetres: any change is a move), and the worst."""
    full = {v.id: v for v in graded.vertices}
    rep: dict[str, _t.Any] = {"vertices": len(judge.vertices), "missing": 0, "off_key": 0,
                              "moved": 0, "worst_m": 0.0, "worst": None}
    for v in judge.vertices:
        w = full.get(v.id)
        if w is None:
            rep["missing"] += 1
            continue
        if max(abs(v.ll[0] - w.ll[0]), abs(v.ll[1] - w.ll[1])) > 1e-7:
            rep["off_key"] += 1
            continue
        dz = float(w.z) - float(v.z)
        if abs(dz) > tol_m:
            rep["moved"] += 1
        if abs(dz) > abs(rep["worst_m"]):
            rep["worst_m"] = round(dz, 3)
            rep["worst"] = [v.id, round(v.ll[0], 7), round(v.ll[1], 7)]
    rep["identical"] = rep["missing"] == rep["off_key"] == rep["moved"] == 0
    return rep


def airside_census(surface: _t.Any, law: _t.Any, publication: _t.Mapping[str, _t.Any],
                   say: _t.Callable[[str], None] = lambda m: None, caps: _t.Any = None,
                   lifts: _t.Any = None, detail: "dict | None" = None) -> dict[str, int]:
    """The verify census (``verify/census``, the build's reader) over an
    :func:`airside_surface`: rows per family, the families with none left
    out.  ``caps`` / ``lifts``: the road-law caps and lifts the build's
    verify passes (``--judge-stage2``); ``detail`` takes the ``patch`` read
    and its ``rows`` (:func:`census_sites`)."""
    from auto_patch_v2.verify.census import census_frame
    patch, rows = census_frame(surface, law, publication, caps, lifts, say=say)
    if detail is not None:
        detail.update(patch=patch, rows={k: list(v) for k, v in rows.items() if v})
    return {k: len(v) for k, v in sorted(rows.items()) if v}


def solver_rows(pairs: _t.Container[tuple[int, int]], pm: _t.Any, law: _t.Any,
                cs: _t.Any) -> dict[tuple[int, int], list[dict]]:
    """The solver's pair rows (``Diff``) on each wanted vertex pair (ids
    ascending): the ruling's head, its cap and how the solve prices it, by
    ``solve/design_assemble``'s own registers -- ``hard``, ``hard if
    fronting`` (hard only where pass 1a held the row) or ``priced``."""
    from auto_patch_v2.law.tables import design
    from auto_patch_v2.solve.design_roles import hard_rulings, ruling_head
    from auto_patch_v2.solve.feasibility import apron_hard_rows
    hard, front = hard_rulings(law), frozenset(design(law).fronting_hard_rulings)
    apron = apron_hard_rows(pm, law)
    out: dict[tuple[int, int], list[dict]] = {}
    for d in cs.diffs:
        key = (d.a, d.b) if d.a < d.b else (d.b, d.a)
        if key not in pairs:
            continue
        head = ruling_head(d)
        how = ("hard" if head in hard or apron(d)
               else "hard if fronting" if head in front else "priced")
        rec = {"how": how, "ruling": head, "cap_pct": round(100.0 * d.cap, 4)}
        if rec not in out.setdefault(key, []):
            out[key].append(rec)
    return out


def census_sites(rows: _t.Mapping[str, _t.Sequence[dict]], patch: _t.Any, pm: _t.Any,
                 law: _t.Any, cs: _t.Any = None) -> dict[str, list[dict]]:
    """Each family's rows grouped by SITE (no row added or dropped).
    Worst row first, a row joins the worst site whose LEAD row has one of
    its endpoint vertices, else it leads a site of its own: no two sites'
    leads share a vertex, and a site never chains down a taxiway (sharing
    any vertex transitively read 4.7 km of HECA as one site).  A site
    carries its lead, the worst row: the
    size over the limit in metres (``verify/census.defect_excess_m``) and
    in grade, roles, lat/lon, and the solver's pair rows on its two
    vertices (:func:`solver_rows`; empty: no such row in ``cs``; ``None``:
    no ``cs`` given).  ``limit`` False: the row states no cap it breaks, so
    ``over_m`` is its whole magnitude, not an excess; a capped row leads its
    site before one of these.  Worst first."""
    import math

    from auto_patch_v2.verify.census import RELAXED_KEY, YIELDED_KEY, defect_excess_m
    # a row's ``site_m`` is its vertices' census xy at 2 dp (``verify/frame.row``)
    vid = {(round(x, 2), round(y, 2)): v for v, (x, y) in patch.xy.items()}

    def over(r: dict) -> tuple[bool, float]:
        g, c = r.get("grade_pct"), r.get("cap_pct")
        capped = g is not None and c is not None and abs(float(g)) > float(c)
        return capped, defect_excess_m(r) if capped else abs(float(r["magnitude_m"]))
    out: dict[str, list[dict]] = {}
    worst_pair: list[tuple[dict, tuple]] = []
    for fam, fam_rows in rows.items():
        ends = [[tuple(p) for p in r.get("site_m") or ()] or [("row", i)]
                for i, r in enumerate(fam_rows)]
        lead: dict[_t.Any, int] = {}        # an endpoint of a lead row -> its site
        groups: list[list[int]] = []
        for i in sorted(range(len(fam_rows)), key=lambda j, fr=fam_rows: over(fr[j]),
                        reverse=True):
            near = [lead[p] for p in ends[i] if p in lead]
            if near:
                groups[min(near)].append(i)
                continue
            lead.update((p, len(groups)) for p in ends[i])
            groups.append([i])
        sites = []
        for idx in groups:
            i = idx[0]
            r, pts = fam_rows[i], {p for j in idx for p in ends[j] if p[0] != "row"}
            (capped, size), g, c = over(r), r.get("grade_pct"), r.get("cap_pct")
            at = patch.to_ll(*ends[i][0]) if pts and ends[i][0] in pts else (r["lat"], r["lon"])
            xs, ys = [p[0] for p in pts] or [0.0], [p[1] for p in pts] or [0.0]
            site = {"over_m": round(size, 4), "limit": capped,
                    "over_grade_pct": round(abs(float(g)) - float(c), 4) if capped else None,
                    "magnitude_m": r["magnitude_m"], "grade_pct": g, "cap_pct": c,
                    "distance_m": r.get("distance_m"), "roles": r["roles"],
                    "lat": None if at[0] is None else round(float(at[0]), 7),
                    "lon": None if at[1] is None else round(float(at[1]), 7),
                    "rows": len(idx), "vertices": len(pts),
                    "extent_m": round(math.hypot(max(xs) - min(xs), max(ys) - min(ys)), 1),
                    "relaxed": r.get(RELAXED_KEY) or r.get(YIELDED_KEY),
                    "solver": None if cs is None else []}
            a, b = vid.get(ends[i][0]), vid.get(ends[i][-1])
            if a is not None and b is not None and a != b:
                worst_pair.append((site, (min(a, b), max(a, b))))
            sites.append(site)
        out[fam] = sites
    if cs is not None and worst_pair:
        found = solver_rows({k for _s, k in worst_pair}, pm, law, cs)
        for site, key in worst_pair:
            site["solver"] = found.get(key, [])
    return out


def site_lines(icao: str, tag: str, sites: _t.Mapping[str, _t.Sequence[dict]],
               top: int = 5) -> list[str]:
    """Per family the row count beside the site count, then its ``top``
    worst sites (``--json`` carries them all)."""
    out = []
    for fam, ss in sorted(sites.items()):
        out.append(f"[{icao}] [{tag}]   {fam}: {sum(s['rows'] for s in ss)} rows at "
                   f"{len(ss)} sites")
        for s in ss[:top]:
            over = (f"over by {s['over_m']:.3f} m" if s["limit"]
                    else f"{s['over_m']:.3f} m magnitude, not an excess (no cap)")
            if s["over_grade_pct"] is not None:
                over += (f" / {s['over_grade_pct']:+.2f} % ({abs(s['grade_pct']):.2f} against "
                         f"{s['cap_pct']:.2f} over {s['distance_m']} m)")
            how = "not read" if s["solver"] is None else "; ".join(
                f"{q['how']} {q['cap_pct']:g} % [{q['ruling'][:60]}]"
                for q in s["solver"]) or "no pair row found"
            out.append(f"[{icao}] [{tag}]     {over} {s['roles']} at {s['lat']}, {s['lon']}; "
                       f"{s['rows']} rows, {s['vertices']} vertices, extent {s['extent_m']} m; "
                       f"solver: {how}" + (f"; relaxed {s['relaxed']}" if s["relaxed"] else ""))
    return out


def census_diff(a: _t.Mapping[str, int], b: _t.Mapping[str, int]) -> dict[str, list[int]]:
    """The families whose counts differ: ``{family: [a, b]}``."""
    return {k: [a.get(k, 0), b.get(k, 0)] for k in sorted(set(a) | set(b))
            if a.get(k, 0) != b.get(k, 0)}


def validity_lines(icao: str) -> list[str]:
    """What the judge read publishes, and what it does not."""
    out = [f"[{icao}] [judge] VALID WITHOUT STAGE 2:"]
    out += [f"[{icao}] [judge]   {what}: {why}" for what, why in VALID]
    out.append(f"[{icao}] [judge] NEEDS THE FULL REPLAY:")
    out += [f"[{icao}] [judge]   {what}" for what in NEEDS_FULL]
    return out


def load_full(folder: "str | Path", icao: str) -> tuple[list[dict], _t.Any]:
    """A full replay's ``--emit`` folder: its rebake plan's ``group_seats``
    and its graded surface."""
    from auto_patch_v2.emit.surface import GradedSurface
    folder = Path(folder)
    plan = json.loads((folder / f"o4_v2_rebake_{icao}.json").read_text())
    graded = GradedSurface.from_json((folder / f"{icao}.graded.json").read_text())
    return list(plan.get("group_seats") or ()), graded


#: the published precision of a height (``GradedSurface.to_json``'s
#: ``z_dp``: the graded surface and the patch carry centimetres)
Z_DP = 2


def _surface(pm: _t.Any, law: _t.Any, airport: _t.Any, z: _t.Mapping[int, float]) -> _t.Any:
    """The graded surface of ``pm`` at ``z`` (by vertex id; a vertex ``z``
    does not hold stands at its DEM sample: cut away by
    :func:`airside_surface`), every height at the published precision
    (:data:`Z_DP`), so the census reads what the patch carries."""
    import types

    from auto_patch_v2.emit.graded import graded_surface
    full = {vid: round(float(z.get(vid, v.dem_z if v.dem_z is not None else 0.0)), Z_DP)
            for vid, v in pm.vertices.items()}
    sol = types.SimpleNamespace(z=full, iterations=0, residual=None,
                                status=types.SimpleNamespace(value="stage1"))
    return graded_surface(pm, law, sol, airport.frame.origin, airport.frame.crs), full


def judge_read(icao: str, pm: _t.Any, law: _t.Any, airport: _t.Any, done: StageOneDone, *,
               cs: _t.Any = None, strips: _t.Any = None, cache: _t.Any = None,
               against: "Path | None" = None, json_out: "Path | None" = None,
               say: _t.Callable[[str], None] = print) -> dict[str, _t.Any]:
    """THE JUDGE'S REPORT once stage 1 has solved and the groups are seated
    (``done``): the stage cache's states, the seat table, the airside
    surface and its census, what is valid and what needs the full replay;
    with ``against`` (a full replay's ``--emit`` folder) the equality
    check.  Returns the report (``json_out`` takes it)."""
    import time

    from auto_patch_v2.pipeline.publication import publication
    out: dict[str, _t.Any] = {"icao": icao}
    if cache is not None:
        rep = cache.finish()
        out["stage_cache"] = {k: v.get("state") for k, v in rep.get("stages", {}).items()}
        say(f"[{icao}] [judge] stage cache: " + ", ".join(
            f"{k} {v}" for k, v in out["stage_cache"].items()))
    seats = seat_table((done.report.get("group_seat") or {}).get("seats"))
    out["seats"] = seats
    for ln in seat_lines(icao, seats):
        say(ln)
    t = time.perf_counter()
    known = known_heights(done.levels, done.report)
    surf, z = _surface(pm, law, airport, known)
    air = airside_surface(surf, known)
    # the publication's z-free keys: those that read solved heights (crown
    # drops, cluster pads, platforms, landings, terrace joints) read pads and
    # ground stage 2 solves, so the judge publishes them unsolved
    pub = publication(pm, law, airport, None, cs, strips=strips)
    det: dict = {}
    fams = airside_census(air, law, pub, detail=det)
    sites = census_sites(det["rows"], det["patch"], pm, law, cs)
    out["airside"] = {"vertices": len(air.vertices), "faces": len(air.faces),
                      "census": fams, "sites": sites,
                      "census_s": round(time.perf_counter() - t, 1)}
    say(f"[{icao}] [judge] airside surface: {len(air.faces)} faces, {len(air.vertices)} "
        f"vertices at stage 1's heights; census ({out['airside']['census_s']} s): "
        + (", ".join(f"{k} {n} at {len(sites[k])} sites" for k, n in fams.items())
           or "no rows"))
    for ln in site_lines(icao, "judge", sites):
        say(ln)
    for ln in validity_lines(icao):
        say(ln)
    if against is not None:
        plan, graded = load_full(against, icao)
        cmp_s = compare_seats(seats, plan)
        full_z = {v.id: float(v.z) for v in graded.vertices}
        cmp_z = compare_surface(air, graded)
        fams_full = {}
        if not (cmp_z["missing"] or cmp_z["off_key"]):
            _sf, zf = _surface(pm, law, airport, {**z, **full_z})
            fams_full = airside_census(with_heights(air, zf), law, pub)
        out["against"] = {"folder": str(against), "seats": cmp_s, "surface": cmp_z,
                          "census_full": fams_full, "census_diff": census_diff(fams, fams_full)}
        say(f"[{icao}] [judge] AGAINST {against}:")
        say(f"[{icao}] [judge]   seats: judge {cmp_s['judge']} / full {cmp_s['full']}; stage-1 "
            f"z0 compared {cmp_s['stage1']}, movers {len(cmp_s['movers'])} "
            f"{cmp_s['movers'][:10]}; stage-2 seats {cmp_s['stage2']} (part sets and sources "
            f"compared, z0 not); part sets differ {cmp_s['parts'][:10]}; sources differ "
            f"{cmp_s['source'][:10]} (re-sourced at publication, stage 2: "
            f"{len(cmp_s['republished'])}); stations differ {cmp_s['stations'][:10]}; only judge "
            f"{cmp_s['only_judge'][:10]}; only full {cmp_s['only_full'][:10]} -> "
            + ("IDENTICAL" if cmp_s["identical"] else "DIFFER"))
        say(f"[{icao}] [judge]   airside surface: {cmp_z['vertices']} vertices, missing "
            f"{cmp_z['missing']}, off key {cmp_z['off_key']}, moved {cmp_z['moved']} "
            f"(worst {cmp_z['worst_m']} m at {cmp_z['worst']}) -> "
            + ("IDENTICAL" if cmp_z["identical"] else "DIFFER"))
        say(f"[{icao}] [judge]   airside census at the full replay's heights: "
            + (", ".join(f"{k} {n}" for k, n in fams_full.items()) or "no rows")
            + f"; differ {out['against']['census_diff'] or 'none'} -> "
            + ("IDENTICAL" if not out["against"]["census_diff"] else "DIFFER"))
    if json_out is not None:
        Path(json_out).write_text(json.dumps(out, indent=1, default=str))
    return out


# ── --judge-stage2: the read once every stage has solved ────────────────
#: what ``--judge-stage2`` writes (the full replay's ``--emit --rebake-plan``
#: products, which C1 / C2 / C3 / C6's instruments read) and
#: :func:`compare_products` holds to a full replay's, byte for byte
PRODUCTS = ("o4_v2_rebake_{icao}.json", "{icao}.graded.json", "{icao}_auto.patch.osm",
            "{icao}.authored_seats.json", "{icao}.plate_seats.json")

#: SEATING-CONTRACT C6: pad levels per group over this are listed
PAD_LEVELS_MAX = 5


def final_seats(plan_seats: _t.Iterable[_t.Mapping[str, _t.Any]]) -> list[dict]:
    """:func:`seat_table`'s rows off a rebake plan's ``group_seats`` once
    stage 2 has solved: every ``z0`` final (``stage`` 1: "final now")."""
    return sorted(({"gid": int(r["gid"]), "source": str(r.get("source")), "read": False,
                    "stations": int(r.get("stations") or 0),
                    "pids": sorted(int(p) for p in r.get("pids") or ()), "stage": 1,
                    "z0": None if r.get("z0") is None else round(float(r["z0"]), 3),
                    "estimate": None} for r in plan_seats or ()), key=lambda s: s["gid"])


def pad_levels(plan_seats: _t.Iterable[_t.Mapping[str, _t.Any]],
               most: int = PAD_LEVELS_MAX) -> dict[int, int]:
    """C6: the groups whose pad pieces (``faces``: ``[face, ref, y_k]``)
    stand at more than ``most`` distinct levels, ``{gid: levels}``."""
    out = {}
    for r in plan_seats or ():
        n = len({round(float(f[2]), 3) for f in r.get("faces") or ()})
        if n > most:
            out[int(r["gid"])] = n
    return out


def compare_products(mine: "str | Path", full: "str | Path", icao: str) -> dict[str, str]:
    """Each of :data:`PRODUCTS` in ``mine`` against ``full``, by sha256:
    ``identical``, ``differ`` or ``missing`` (on either side)."""
    import hashlib

    def sha(p: Path) -> "str | None":
        return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
    out = {}
    for name in (n.format(icao=icao) for n in PRODUCTS):
        a, b = sha(Path(mine) / name), sha(Path(full) / name)
        out[name] = "missing" if a is None or b is None else "identical" if a == b else "differ"
    return out


def stage2_read(icao: str, folder: "str | Path", surf: _t.Any, law: _t.Any,
                pub: _t.Mapping[str, _t.Any], caps: _t.Any = None, lifts: _t.Any = None, *,
                pm: _t.Any = None, cs: _t.Any = None, cache: _t.Any = None,
                against: "Path | None" = None,
                json_out: "Path | None" = None,
                say: _t.Callable[[str], None] = print) -> dict[str, _t.Any]:
    """THE ``--judge-stage2`` REPORT once every stage has solved and the
    products are written to ``folder``: the stage cache's states, the seat
    table off the rebake plan (every ``z0`` final), C6 (pad levels per
    group), C5 (the airside and mixed rows of the build's verify census
    over the solved graded surface ``surf``, with the build's publication
    ``pub`` and caps, grouped by site: :func:`census_sites`); with ``against``
    (a full replay's ``--emit`` folder) the seats and
    :func:`compare_products`.  C1 / C2 / C3's instruments read the
    products (named, not run)."""
    import time
    folder = Path(folder)
    out: dict[str, _t.Any] = {"icao": icao, "folder": str(folder)}
    if cache is not None:
        rep = cache.finish()
        out["stage_cache"] = {k: v.get("state") for k, v in rep.get("stages", {}).items()}
        say(f"[{icao}] [judge2] stage cache: " + ", ".join(
            f"{k} {v}" for k, v in out["stage_cache"].items()))
    plan = json.loads((folder / PRODUCTS[0].format(icao=icao)).read_text())
    seats = final_seats(plan.get("group_seats"))
    out["seats"] = seats
    by: dict[str, int] = {}
    for s in seats:
        by[s["source"]] = by.get(s["source"], 0) + 1
    say(f"[{icao}] [judge2] seats {len(seats)} (every z0 final): "
        + ", ".join(f"{k} {n}" for k, n in sorted(by.items())))
    out["pad_levels_over"] = pad_levels(plan.get("group_seats"))
    say(f"[{icao}] [judge2] C6 pad levels per group > {PAD_LEVELS_MAX}: "
        + (", ".join(f"g{g} {n}" for g, n in sorted(out["pad_levels_over"].items()))
           or "none"))
    t = time.perf_counter()
    # the WHOLE surface is read and the rows kept by side: cut to its airside
    # faces, the surface counts other rows (KATL strip_longitudinal 223
    # against 214), because a family reads a face's neighbours
    det: dict = {}
    whole = airside_census(surf, law, pub, caps=caps, lifts=lifts, detail=det)
    rows = {k: kept for k, v in det["rows"].items()
            if (kept := [r for r in v if r["side"] != "groundside"])}
    fams = {k: len(v) for k, v in sorted(rows.items())}
    mixed = sum(r["side"] == "mixed" for v in rows.values() for r in v)
    sites = census_sites(rows, det["patch"], pm, law, cs)
    out["airside"] = {"census": fams, "census_whole": whole, "mixed": mixed, "rows": rows,
                      "sites": sites, "census_s": round(time.perf_counter() - t, 1)}
    say(f"[{icao}] [judge2] C5 the build's verify census, its airside and mixed rows "
        f"({mixed} mixed; {out['airside']['census_s']} s): "
        + (", ".join(f"{k} {n} at {len(sites[k])} sites" for k, n in fams.items())
           or "no rows"))
    for ln in site_lines(icao, "judge2", sites):
        say(ln)
    if against is not None:
        full = json.loads((Path(against) / PRODUCTS[0].format(icao=icao)).read_text())
        cmp_s = compare_seats(seats, full.get("group_seats") or ())
        prods = compare_products(folder, against, icao)
        out["against"] = {"folder": str(against), "seats": cmp_s, "products": prods}
        say(f"[{icao}] [judge2] AGAINST {against}: seats {cmp_s['judge']} / {cmp_s['full']}, "
            f"z0 movers {len(cmp_s['movers'])} {cmp_s['movers'][:10]}, part sets differ "
            f"{cmp_s['parts'][:10]}, sources differ {cmp_s['source'][:10]} -> "
            + ("IDENTICAL" if cmp_s["identical"] else "DIFFER"))
        say(f"[{icao}] [judge2]   products: " + ", ".join(f"{k} {v}" for k, v in prods.items()))
    say(f"[{icao}] [judge2] C1 / C2 / C3 read these products as they read a full replay's: "
        f"plan {folder / PRODUCTS[0].format(icao=icao)}, graded "
        f"{folder / PRODUCTS[1].format(icao=icao)}, patch {folder / PRODUCTS[2].format(icao=icao)} "
        "(tools/v2_rebake_replay.py plan -> harness/group_integrity.py; harness/drawn_gate.py "
        "--predict PATCH --site)")
    if json_out is not None:
        Path(json_out).write_text(json.dumps(out, indent=1, default=str))
    return out


# ── the prelude record ──────────────────────────────────────────────────
#: the judge's prelude records: one per capture, the newest kept
_PRELUDE = "o4_judge_prelude_"
_ENGINE = Path(__file__).resolve().parents[1]


class said:
    """Every line printed inside the ``with`` (still printed), kept in
    ``lines``: a served prelude says them again."""

    def __enter__(self) -> list[str]:
        import contextlib
        import io
        import sys

        class _Tee(io.TextIOBase):
            def __init__(self, out, keep):
                self.out, self.keep = out, keep

            def write(self, s):
                self.keep.append(s)
                return self.out.write(s)

            def flush(self):
                self.out.flush()
        self.lines: list[str] = []
        self._cm = contextlib.redirect_stdout(_Tee(sys.stdout, self.lines))
        self._cm.__enter__()
        return self.lines

    def __exit__(self, *exc) -> None:
        self._cm.__exit__(*exc)


def _stamps(airport: _t.Any) -> str:
    """The pack resources the prelude read, by path, size and mtime
    (``pipeline/front_cache``'s own witness)."""
    from auto_patch_v2.pipeline.front_cache import _resource_stamps
    return _resource_stamps(airport)


def prelude_key(pkl: "str | Path", extra: _t.Mapping[str, _t.Any]) -> str:
    """The prelude's key: the capture file (path, size, mtime), the arms
    (``extra``) and the hash seed.  The CODE is the record's witness
    (:func:`code_witness`), never its key."""
    import hashlib
    import os
    st = os.stat(pkl)
    return hashlib.sha256(json.dumps(
        [str(Path(pkl).resolve()), st.st_size, st.st_mtime_ns, dict(extra),
         os.environ.get("PYTHONHASHSEED")], sort_keys=True, default=str).encode()).hexdigest()


def code_witness() -> dict[str, str]:
    """Every engine module this process has imported (``src`` and
    ``tools``) and every law / rules table under ``src``, by content --
    what a prelude ran on: the modules are imported lazily, so a module a
    later stage alone reads (the group seat) is not among them."""
    import hashlib
    import sys
    files = {Path(m.__file__).resolve() for m in list(sys.modules.values())
             if getattr(m, "__file__", None)}
    files = {f for f in files if _ENGINE in f.parents and f.suffix == ".py"}
    files |= {f.resolve() for f in (_ENGINE / "src").rglob("*.toml")}
    return {f.relative_to(_ENGINE).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(files) if f.exists()}


def _witness_holds(witness: _t.Mapping[str, str]) -> "str | None":
    """``None`` when every witnessed file reads as recorded, else the first
    that does not."""
    import hashlib
    for rel, sha in witness.items():
        f = _ENGINE / rel
        if not f.exists() or hashlib.sha256(f.read_bytes()).hexdigest() != sha:
            return rel
    return None


def _prelude_path(root: "str | Path", pkl: "str | Path", key: str) -> Path:
    return Path(root) / f"{_PRELUDE}{Path(pkl).stem}_{key[:16]}.pkl"


def prelude_load(root: "str | Path", pkl: "str | Path", extra: _t.Mapping[str, _t.Any],
                 say: _t.Callable[[str], None] = print) -> "dict | None":
    """The prelude :func:`prelude_save` recorded under this key, its lines
    said again and ``t0`` restarted -- or ``None`` (no record, or a pack
    resource changed since: the stamps are re-read)."""
    import pickle
    import time
    key = prelude_key(pkl, extra)
    path = _prelude_path(root, pkl, key)
    if not path.exists():
        say(f"[judge] prelude record: miss ({path.name})")
        return None
    t = time.perf_counter()
    with path.open("rb") as fh:
        rec = pickle.load(fh)
    changed = _witness_holds(rec.get("code") or {"<none>": ""})
    if changed:
        say(f"[judge] prelude record: refused ({changed} changed): {path.name}")
        return None
    if rec.get("stamps") != _stamps(rec["value"]["airport"]):
        say(f"[judge] prelude record: refused (a pack resource changed): {path.name}")
        return None
    value = dict(rec["value"])
    if value.get("law") is None:
        # the law is read again, never unpickled: a revived Law digests
        # apart (``FrontCache.law_digest``), and every record keyed on it
        # would miss
        from auto_patch_v2.law import Law
        value["law"] = Law.for_airport(value["icao"])
    for ln in rec.get("lines") or ():
        print(ln, end="")
    say(f"[judge] prelude record: hit ({path.name}, {time.perf_counter() - t:.1f} s)")
    return {**value, "t0": time.perf_counter()}


def prelude_save(root: "str | Path", pkl: "str | Path", extra: _t.Mapping[str, _t.Any],
                 value: _t.Mapping[str, _t.Any], lines: _t.Sequence[str],
                 before: _t.Mapping[str, str] | None = None,
                 say: _t.Callable[[str], None] = print) -> None:
    """Record ``value`` (the capture's map, classification and shape stage
    left out: ``--from classify`` re-derives all three; the law left out:
    :func:`prelude_load` reads it again) under the prelude key, older
    records of this capture removed.  ``before`` (:func:`code_witness`
    taken before the prelude ran): a file that changed since is no record."""
    import pickle
    code = code_witness()
    moved = sorted(k for k, v in (before or {}).items() if code.get(k) != v)
    if moved:
        say(f"[judge] prelude record: not written ({moved[0]} changed while it ran)")
        return
    key = prelude_key(pkl, extra)
    path = _prelude_path(root, pkl, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    for old in path.parent.glob(f"{_PRELUDE}{Path(pkl).stem}_*.pkl"):
        old.unlink(missing_ok=True)
    from auto_patch_v2.pipeline.front_cache import pack_name
    keep = {**value, "cl": None, "pm": None, "stage": None, "law": None,
            # named HERE, off the reading as read: a revived one pickles
            # apart and the classify record would miss (KATL, #2440)
            "pack_name": pack_name((value.get("objs"), value.get("orep")), value["airport"])}
    tmp = path.with_suffix(".tmp")
    with tmp.open("wb") as fh:
        pickle.dump({"value": keep, "lines": list(lines), "stamps": _stamps(value["airport"]),
                     "code": code}, fh, protocol=5)
    tmp.replace(path)

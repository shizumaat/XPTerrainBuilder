"""ONE AIRPORT, ONE SOLVE ACROSS TWO TILES (issue #1645; spec §38 (4),
RULINGS 2026-09-13am "ONE AIRPORT, ONE SOLVE, PER-TILE PIECES").

A synthetic airport straddling the 24°E seam: its pack has a DSF on each
side.  Both tile builds must read the SAME inputs — every tile's dump, the
origin's first, the same ids, the same cache keys — and each tile's object
stage must write only its own rows.  Before #1645 each tile build read its
own tile's dump only (KPHX: 18 pavements / 2,072 objects in one build, 47 /
4,594 in the other, the same vertex 7.31 m apart).

And ONE READ (issue #2487): the inputs being the same, the build of the second
tile derives nothing the first did.  KPHX, December 2026: a reader added to the
load stage, before the build's records, read 6,980 models twice, 582 s and
457 s.
"""
from __future__ import annotations

import dataclasses as _dc
import functools
import json
import multiprocessing
import re
import shutil
import sys
from pathlib import Path

import authored_world as AW
import pytest
from auto_patch_v2.airport import authored_ground as AG
from auto_patch_v2.airport import authored_links as AL
from auto_patch_v2.airport import dsf as S
from auto_patch_v2.airport import partition_cache as PC
from auto_patch_v2.airport.load import Inputs, LoadReport, load_with_report, tiles_of
from auto_patch_v2.airport.tile_rows import for_tile
from auto_patch_v2.law import Law
from auto_patch_v2.model.airport import OsmWay
from auto_patch_v2.model.frame import Frame
from auto_patch_v2.model.rebake import Member, RebakePlan, Unit
from auto_patch_v2.pipeline import stage_code as SCODE
from auto_patch_v2.pipeline.front_cache import LoadRecords
from shapely.geometry import LineString

ICAO = "ZZTT"
LA = 37.90
#: the runway runs from 23.995 to 24.003: the reference point (its mean)
#: lies WEST of the seam, so the origin tile is +37+023
W, E = 23.995, 24.003
ORIGIN, EAST = (37, 23), (37, 24)


def _pav(lo: float) -> str:
    d = 0.0006
    return ("110 1 0.25 0 pav\n"
            f"111 {LA:.6f} {lo:.6f}\n111 {LA:.6f} {lo + d:.6f}\n"
            f"111 {LA + d:.6f} {lo + d:.6f}\n113 {LA + d:.6f} {lo:.6f}\n")


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "XP"
    apt = root / "Custom Scenery" / "Seam Pack" / "Earth nav data" / "apt.dat"
    apt.parent.mkdir(parents=True)
    rw = (f"100 45.00 1 0 0.25 0 0 0 09 {LA:.6f} {W:.6f} 0 0 3 0 0 0 "
          f"27 {LA:.6f} {E:.6f} 0 0 3 0 0 0\n")
    apt.write_text("I\n1100 Generated\n" f"1 100 0 0 {ICAO} Seam Fixture\n"
                   + rw + _pav(23.996) + _pav(24.001) + "99\n",
                   encoding="utf-8", newline="")
    return root


def _dump(path: Path, lo: float) -> str:
    """A tile dump: one material page and two objects near ``lo``."""
    d = 0.0004
    pts = [(lo, LA), (lo + d, LA), (lo + d, LA + d), (lo, LA + d)]
    rows = (["POLYGON_DEF g/concrete_a.pol", "OBJECT_DEF o/hut.obj",
             "BEGIN_POLYGON 0 65535 2", "BEGIN_WINDING"]
            + [f"POLYGON_POINT {x:.9f} {y:.9f}" for x, y in pts]
            + ["END_WINDING", "END_POLYGON",
               f"OBJECT 0 {lo:.9f} {LA + 0.0002:.9f} 0",
               f"OBJECT 0 {lo + 0.0003:.9f} {LA + 0.0002:.9f} 90"])
    path.write_text("\n".join(rows + [""]), encoding="utf-8", newline="")
    return str(path)


def _inputs(root: Path, dumps) -> Inputs:
    return Inputs(xplane_root=str(root), cifp_dir="", osm_root="",
                  elevation_root="", mod_cache_root="", dsf_dump_path=dumps)


def test_row_of_reads_the_origin_and_a_neighbour_tile():
    assert S.on_tile("dsf:obj7", None) == "dsf:obj7"
    assert S.on_tile("dsf:obj7", (33, -112)) == "dsf:obj7@+33-112"
    assert S.row_of("dsf:obj7") == (None, 7)
    assert S.row_of("dsf:obj7@+33-112") == ((33, -112), 7)
    assert S.row_of("dsf:object7") == (None, None)
    assert S.row_of("dsf:pol3") == (None, None)


def test_both_tile_builds_read_every_tile_origin_first(tmp_path):
    """The tile set is the airport's, never the build tile's; the loads of
    the two tile builds are the same airport, id for id."""
    root = _root(tmp_path)
    assert tiles_of(ICAO, str(root)) == [ORIGIN, EAST]
    from auto_patch.engine_v2 import airport_tiles
    assert (airport_tiles(str(root), ICAO, *ORIGIN)
            == airport_tiles(str(root), ICAO, *EAST) == [ORIGIN, EAST])
    dumps = {ORIGIN: _dump(tmp_path / "+37+023.dsf.t.text", 23.9962),
             EAST: _dump(tmp_path / "+37+024.dsf.t.text", 24.0012)}
    law = AW.old_path(Law.for_airport(ICAO))
    a1, r1 = load_with_report(ICAO, _inputs(root, dumps), law)
    a2, r2 = load_with_report(ICAO, _inputs(root, dict(reversed(dumps.items()))), law)
    ids = [o.id for o in a1.dsf_objects]
    assert ids == ["dsf:obj0", "dsf:obj1", "dsf:obj0@+37+024", "dsf:obj1@+37+024"]
    assert [p.id for p in a1.pavements if p.id.startswith("dsf:")] == [
        "dsf:pol0", "dsf:pol0@+37+024"]
    assert a1.dsf_objects == a2.dsf_objects and a1.pavements == a2.pavements
    assert r1.dsf_dump_path == r2.dsf_dump_path == dumps[ORIGIN]
    assert r1.dsf_dump_paths == r2.dsf_dump_paths == (
        (ORIGIN, dumps[ORIGIN]), (EAST, dumps[EAST]))


def test_a_single_tile_airport_keeps_its_bare_ids(tmp_path):
    root = _root(tmp_path)
    one = _dump(tmp_path / "+37+023.dsf.t.text", 23.9962)
    a, rep = load_with_report(ICAO, _inputs(root, one), AW.old_path(Law.for_airport(ICAO)))
    assert [o.id for o in a.dsf_objects] == ["dsf:obj0", "dsf:obj1"]
    assert rep.dsf_dump_paths == ((ORIGIN, one),)


def test_the_partition_key_names_the_full_dump_set(tmp_path):
    a = tmp_path / "+37+023.dsf.t.text"
    b = tmp_path / "+37+024.dsf.t.text"
    for f, body in ((a, "A\n"), (b, "B\n")):
        f.write_text(body, encoding="utf-8", newline="")
    assert PC.dump_digest(str(a)) is not None
    # the cache file is named by the origin's dump in both tile builds
    air = type("Air", (), {"pack": type("P", (), {"name": "Seam Pack"})(),
                           "icao": ICAO})()
    assert PC.cache_path(air, str(tmp_path), str(a)).endswith(
        "o4_v2_partition_+37+023_ZZTT.cache")


def _member(oid: str) -> Member:
    return Member(oid, "o/hut.obj", "", "", 0.0)


def test_each_tile_writes_only_its_own_rows():
    plan = RebakePlan(ICAO, "Seam Pack", "/p", (
        Unit("unit:0", (LA, 24.0), 0.0, (_member("dsf:obj0"), _member("dsf:obj0@+37+024"))),
        Unit("unit:1", (LA, 24.0), 0.0, (_member("dsf:obj1@+37+024"),))),
        (), {}, authored_seats=({"id": "dsf:obj1@+37+024", "seat": "x"},
                                {"id": "dsf:obj1", "seat": "x"}),
        origin_tile=ORIGIN)
    strips = ({"riders": [[LA, 23.99, "o/j.obj", 0.0, 1, "", 0.0],
                          [LA, 24.01, "o/j.obj", 0.0, 1, "", 0.0, [37, 24]]]},)
    west, ws = for_tile(plan, strips, ORIGIN)
    east, es = for_tile(plan, strips, EAST)
    assert [[m.id for m in u.members] for u in west.units] == [["dsf:obj0"]]
    assert [[m.id for m in u.members] for u in east.units] == [["dsf:obj0"], ["dsf:obj1"]]
    assert [r["id"] for r in west.authored_seats] == ["dsf:obj1"]
    assert [r["id"] for r in east.authored_seats] == ["dsf:obj1"]
    assert [r[4] for r in ws[0]["riders"]] == [1, None]
    assert [r[4] for r in es[0]["riders"]] == [None, 1]
    # a localised plan is the dump's own: a second call changes nothing
    assert for_tile(east, es, EAST) == (east, es)
    # a plan written before #1645 (no origin tile) is left as it was
    old = _dc.replace(plan, origin_tile=None)
    assert for_tile(old, strips, EAST) == (old, strips)
    assert RebakePlan.from_json(plan.to_json()).origin_tile == ORIGIN


# ── one read (#2487) ─────────────────────────────────────────────────────

#: WHAT THE LOAD OF AN AIRPORT'S SECOND TILE MAY RUN, by module (``None``: all of
#: it): the readers of its small text files, the digests and the record.  A module
#: that is not here ran again for a tile whose airport was read: store what it
#: derives (``airport/load``'s ``kept``), or name it here if it is as light as these.
LIGHT: dict[str, "frozenset[str] | None"] = {
    **dict.fromkeys((
        *(f"airport/{m}.py" for m in (
            "approach", "apt_dat", "apt_flatten", "backup_state", "borrow", "cifp", "dem_record",
            "dem_witness", "dsf", "end_pins", "file_hash", "file_witness", "junction_witness",
            "load", "neighbour_ground", "network_pages", "object_pavement", "old_dem_fill", "osm",
            "osm_content", "pack", "partition_cache", "runway_end_witness", "runway_peers",
            "runway_ref_ourairports", "runway_refs", "stage_cache")),
        *(f"geom/{m}.py" for m in ("deg_metres", "geos_memo", "grid_pickle", "place_matrix",
                                   "trend")),
        *(f"law/{m}.py" for m in ("inset_class", "model", "reference_code", "runway_ends_schema",
                                  "tables", "units", "witness")),
        "model/airport.py", "model/clocks.py", "model/frame.py", "model/pulse.py",
        *(f"pipeline/{m}.py" for m in ("front_cache", "stage_code", "xplat")))),
    # (the file, never the models)
    "airport/authored_ground.py": frozenset((
        "_document", "_is_schema", "_one_height_per_place", "_sha256", "_shape", "buildings",
        "check_dsfs",
        "log_line", "path_in", "paved", "read", "refused")),
    "airport/authored_links.py": frozenset(("reads", "_objects")),
    "airport/file_readings.py": frozenset(("file_shas", "_file_sha")),
    "airport/obj8.py": frozenset(("library_index_path", "read_library_index")),
    # (the mapped ways ended at his ground, MEASURED KPHX: 0.2 s over 9,713 ways)
    "airport/road_ways.py": frozenset(("off_ground",)),
    "airport/underside_grid.py": frozenset(("ways_off",)),
    "geom/authored_ground.py": frozenset((
        "Ground.__getstate__", "Ground.ground", "Ground.moving", "Ground.of", "Ground.on_road",
        "Ground.plan", "Shape.__getstate__", "Shape.key", "Shape.line", "Shape.polygon",
        "_fields_of")),
}


def _tile(tmp: str, out: str) -> None:
    """One tile's build in a process of its own, as the app runs it: what it ran in
    ``load``, the models it opened outside the hash, its records' states and the
    first field in which one it had to make differs from the one there is."""
    from auto_patch_v2.airport import dem as D
    from auto_patch_v2.constraints import authored_ground as own
    from auto_patch_v2.pipeline.front_cache import FrontCache
    D.DemSampler = lambda frame, *a, **kw: AW.Dem(AW.box(frame.transformers()[0]))
    ran: set[tuple[str, str]] = set()
    opened: set[str] = set()

    def audit(event, args):
        if event == "open" and str(args[0]).endswith(".obj"):
            by = sys._getframe(1)
            if by.f_code.co_name != "sha256_file":
                opened.add(f"{Path(str(args[0])).name} by {by.f_code.co_qualname}")
    sys.addaudithook(audit)

    def called(frame, event, _arg):
        at = frame.f_code.co_filename.replace("\\", "/").rpartition("src/auto_patch_v2/")[2]
        if event == "call" and at != frame.f_code.co_filename.replace("\\", "/"):
            ran.add((at, frame.f_code.co_qualname))
    shifts, finish, real, why = own.shifts, FrontCache.finish, load_with_report, {}

    def corrected(pm, law, airport):
        """(what a build corrects of his is an input of every stage after it)"""
        got, c = shifts(pm, law, airport), pm.authored_ground.of("contact")[0]
        return _dc.replace(got, facts={**got.facts, "corrected": (
            (c.n, tuple((*q, 0.01) for q in c.pts[:2])),)})

    def finished(self):
        why.update({s: [f for _name, f in self.why_miss(s)] for s, r in
                    self.report["stages"].items() if r["state"] != "hit"
                    and hasattr(self, "why_miss")})
        return finish(self)
    own.shifts, FrontCache.finish = corrected, finished

    def loaded(*args, **kw):
        sys.setprofile(called)
        try:
            return real(*args, **kw)
        finally:
            sys.setprofile(None)
    AW.load_with_report = loaded
    with pytest.MonkeyPatch.context() as mp:
        w = AW.build(Path(tmp), mp, doc=AW.outlined(), records=True)
    Path(out).write_text(json.dumps({
        "ran": sorted(ran), "opened": sorted(opened),
        "why": why,
        "states": [(s, r["state"]) for s, r in w.res.report["cache"]["stages"].items()]}),
        encoding="utf-8", newline="\n")


def test_the_second_tile_of_an_authored_airport_derives_nothing(tmp_path):
    """Every record the first tile's build wrote serves the second's, load to emit."""
    AW.models(AW.pack(tmp_path, AW.outlined()))
    got = []
    for k in range(2):
        out = tmp_path / f"{k}.json"
        p = multiprocessing.get_context("spawn").Process(
            target=_tile, args=(str(tmp_path), str(out)))
        p.start()
        p.join(300)
        assert p.exitcode == 0
        got.append(json.loads(out.read_text(encoding="utf-8")))
    first, second = got
    assert dict(first["states"])["authored_ground"] == "miss" and [
        "airport/authored_links.py", "derived"] in first["ran"]
    made = [(s, state, second["why"].get(s)) for s, state in second["states"] if state != "hit"]
    assert not made, f"the first stage the second tile made again, and what differs: {made[0]}"
    assert second["opened"] == []
    again = [f"{at}: {fn}" for at, fn in second["ran"] if at not in LIGHT or LIGHT[at] is not None
             and fn.partition(".<locals>")[0] not in LIGHT[at]]
    assert again == [], "derived again for the airport's second tile (LIGHT)"


def _keep(root: Path, **changed) -> str:
    """The state of the record of the authored ground of the pack in ``root`` with one
    input ``changed``: ``hit``, or that it was derived."""
    p = root / "Custom Scenery" / "Made up"
    frame = changed.get("frame", Frame("TEST", (10.0, 20.0), 9))
    to_xy = frame.transformers()[0]
    dem = AW.Dem(AW.box(to_xy), tilt=changed.get("tilt", (0.0, 0.0)))
    texts = {AW.DSF.as_posix(): (root / "dump").read_text(encoding="utf-8")}
    ways, taxi = changed.get("ways", ()), changed.get("taxi", ())
    ground = AG.read(str(p), to_xy)
    law = Law.for_airport("TEST")
    if "pad" in changed:
        st = law.tables.structures
        law = _dc.replace(law, tables=_dc.replace(law.tables, structures=_dc.replace(
            st, building_pad=_dc.replace(st.building_pad, author_object_pad_m=changed["pad"]))))
    keep = LoadRecords("TEST", law, enabled=True, mod_cache_root=str(root / "mod"))
    pack = type("P", (), {"name": "Made up", "root": str(p)})
    keep("authored_ground", pack, dem,
         lambda: AL.reads(ground, str(p), texts, frame, ways, taxi, changed.get("paved", ())),
         functools.partial(AL.derived, "TEST", ground, str(p), texts, to_xy, ways, taxi,
                           changed.get("paved", ())))
    return keep.stages["authored_ground"]["state"]


def _edited(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")


ROAD = OsmWay(-1, "airport_small_roads", ((0.0, 0.0), (50.0, 0.0)), False, {"highway": "service"})


@pytest.mark.parametrize("change", [
    "the terrain file", "the dsf", "a model", "a model gone", "a row of the law", "the survey",
    "the mapped roads", "the taxi lines", "the frame", "the code"])
def test_a_changed_input_derives_the_authored_ground_again(tmp_path, monkeypatch, change):
    """#2487: a wrong hit is worse than a miss."""
    root, p = tmp_path, AW.pack(tmp_path, AW.outlined())
    AW.models(p)
    shutil.copyfile(AW.FIX / "+10+020.dsf.fixture.text", root / "dump")
    assert _keep(root) == "miss" and _keep(root) == "hit"
    how = {}
    if change == "the terrain file":
        _edited(p / "msfs_terrain.geojson", "102.0", "102.1")
    elif change == "the dsf":
        _edited(root / "dump", "OBJECT 0 20.000000000", "OBJECT 0 20.000010000")
    elif change == "a model":
        _edited(p / "objects" / "m2.obj", "8.0", "8.5")
    elif change == "a model gone":
        (p / "objects" / "m2.obj").unlink()
    elif change == "the code":
        real = SCODE.runtime_digests()
        monkeypatch.setattr(SCODE, "runtime_digests",
                            lambda: {**real, "authored_ground": "0" * 64})
    else:
        how = {"a row of the law": {"pad": 6.0}, "the survey": {"tilt": (0.01, 0.0)},
               "the mapped roads": {"ways": (ROAD,)},
               "the taxi lines": {"taxi": (LineString([(0.0, 0.0), (9.0, 0.0)]),)},
               "the frame": {"frame": Frame("TEST", (10.0, 20.00001), 9)}}[change]
    assert _keep(root, **how) != "hit"


def test_what_the_machine_measured_is_no_input(tmp_path, monkeypatch):
    """A pool reads the peaks its jobs measured, and every job rewrites them: a record
    whose stage used one was refused at every airport large enough to start a pool."""
    import O4_Machine_Jobs as jobs
    peaks = tmp_path / "job_peaks.json"
    monkeypatch.setenv(jobs.ENV_PEAKS, str(peaks))
    pack = type("P", (), {"name": "Made up", "root": str(tmp_path)})
    for state in ("miss", "hit"):
        peaks.write_text(json.dumps({"pool": len(state)}), encoding="utf-8", newline="\n")
        keep = LoadRecords("TEST", Law.for_airport("TEST"), enabled=True,
                           mod_cache_root=str(tmp_path / "mod"))
        keep("authored_ground", pack, None, lambda: {"a": 1},
             lambda _law, _dem: (jobs._read_peaks(), []))
        assert keep.stages["authored_ground"]["state"] == state


# ── the shifts and the target channels (lrecords 2026-12-24) ──────────────

class _Asked(Exception):
    """The build got as far as its prefix."""


@pytest.fixture(scope="module")
def asked(tmp_path_factory):
    """What a build of the made-up airport hands its prefix: ``(airport, with its own
    survey; classification; inputs; pack)``."""
    from auto_patch_v2.pipeline.build import build as run_build
    tmp = tmp_path_factory.mktemp("asked")
    AW.models(AW.pack(tmp, AW.outlined()))

    def stop(airport, cl, _law, inputs, pack, *_a, **_kw):
        raise _Asked(airport, cl, inputs, pack)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sys.modules[run_build.__module__], "run_prefix", stop)
        with pytest.raises(_Asked) as got:
            AW.build(tmp, mp, doc=AW.outlined())
    return got.value.args


def _prefix(asked, root: Path, *, law=None, **changed) -> dict:
    """The prefix on the records in ``root``, the airport's fields ``changed``."""
    from auto_patch_v2.airport.stage_cache import content_digest
    from auto_patch_v2.pipeline.front_cache import FrontCache
    from auto_patch_v2.pipeline.prefix import run_prefix
    airport, cl, inputs, pack = asked
    law = law or Law.for_airport("TEST")
    airport = _dc.replace(airport, **changed)
    fc = FrontCache("TEST", airport, law, enabled=True, mod_cache_root=str(root))
    airport = fc.airport(airport)
    fc.window(True)
    lines: list[str] = []
    pre = run_prefix(airport, cl, law, _dc.replace(inputs, mod_cache_root=str(root)), pack, fc,
                     common=fc.common_inputs(None, None), cl_digest=fc.digest(cl),
                     lrep=LoadReport(), out=lines.append)
    fc.finish()

    def clockless(v):
        return {k: clockless(w) for k, w in v.items() if not str(k).endswith("_s")} \
            if isinstance(v, dict) else v
    return {"states": {s: r["state"] for s, r in fc.report["stages"].items()},
            "shift": dict(pre.pm.authored_shift), "lines": lines,
            "same": [content_digest([getattr(pre.pm, f.name) for f in _dc.fields(pre.pm)]),
                     content_digest(tuple(pre.cs.rows())),
                     content_digest(clockless(pre.reports)), content_digest(pre.yield_records)]}


@pytest.fixture(scope="module")
def first_tile(asked, tmp_path_factory):
    """``(the records of the first tile's prefix, what it made)``."""
    root = tmp_path_factory.mktemp("first")
    return root, _prefix(asked, root)


@pytest.fixture
def kept(first_tile, tmp_path):
    """A copy of those records for one test, and what the prefix made."""
    shutil.copytree(first_tile[0], tmp_path / "kept")
    return tmp_path / "kept", first_tile[1]


def _never(*_a, **_kw):
    raise AssertionError("computed again")


def test_the_second_tile_solves_no_shift_and_computes_no_channel(asked, kept, monkeypatch):
    """KPHX, December 2026: every record served the second tile, and 95 s of shifts and
    channels were computed beside them and thrown away."""
    from auto_patch_v2.constraints import authored_ground as own
    from auto_patch_v2.pipeline import prefix
    root, first = kept
    assert (first["states"]["channels"], first["states"]["shapes"]) == ("miss", "miss")
    monkeypatch.setattr(own, "shifts", _never)
    monkeypatch.setattr(prefix, "_channels", _never)
    second = _prefix(asked, root)
    assert set(second["states"].values()) == {"hit"}
    assert second["same"] == first["same"] and second["shift"] == first["shift"]

    def said(run):               # (the clocks and the state of the shifts' own file)
        return [re.sub(r"\d+\.\d+ s\b|\[shifts \w+\]", "T", ln) for ln in run["lines"]]
    assert said(second) == said(first)
    assert any("runway profile" in ln for ln in second["lines"])


def _law_with(at: str, value) -> Law:
    """The airport's law with the figure at the dotted path ``at`` of its tables."""
    def put(node, path):
        return value(node) if not path else _dc.replace(
            node, **{path[0]: put(getattr(node, path[0]), path[1:])})
    law = Law.for_airport("TEST")
    return _dc.replace(law, tables=put(law.tables, at.split(".")))


@pytest.mark.parametrize("change", [
    "a threshold", "the survey under a runway", "a law value of the shifts",
    "a law value of the channels", "one shift", "the code"])
def test_a_changed_input_solves_the_shifts_or_the_channels_again(asked, kept, tmp_path,
                                                                 monkeypatch, change):
    """A wrong hit is worse than a miss, and no record made before serves the change."""
    from auto_patch_v2.constraints import authored_ground as own
    (root, first), how, both = kept, {}, True
    airport = asked[0]
    if change == "a threshold":
        rw = airport.runways[0]
        how = {"runways": (_dc.replace(rw, ends=(_dc.replace(
            rw.ends[0], threshold_elev_m=AW.FIELD + 0.2), rw.ends[1])),
            *airport.runways[1:])}
    elif change == "the survey under a runway":
        (x0, y0), (x1, y1) = (e.xy for e in airport.runways[0].ends)
        x, y = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        how = {"dem": AW.Dem((*airport.dem.boxes, (x - 15.0, y - 15.0, x + 15.0, y + 15.0, 0.5)))}
    elif change == "a law value of the shifts":
        how = {"law": _law_with("emit.design.runway_profile_window_m", lambda v: v + 1.0)}
    elif change == "a law value of the channels":
        how = {"law": _law_with("emit.design.taxi_trend_face_reach_m", lambda v: v + 1.0)}
        both = False
    elif change == "one shift":
        real = own.shifts

        def moved(*args):
            got = real(*args)
            k = min(got.of)
            return _dc.replace(got, of={**got.of, k: got.of[k] + 0.05})
        monkeypatch.setattr(own, "shifts", moved)
        for f in (*root.rglob("o4_*channels*"), *root.rglob("o4_authored_shift_*")):
            f.unlink()
    else:
        real = SCODE.runtime_digests()
        monkeypatch.setattr(SCODE, "runtime_digests", lambda: {**real, "channels": "0" * 64})
    got = _prefix(asked, root, **how)
    assert got["states"]["shapes"] != "hit"
    assert (got["states"]["channels"] != "hit") is both
    # what it made is what no record at all gives
    clean = _prefix(asked, tmp_path / "clean", **how)
    assert got["same"] == clean["same"] and got["shift"] == clean["shift"]
    if change == "one shift":
        assert got["shift"] != first["shift"] and got["same"] != first["same"]


@pytest.mark.parametrize("stage", ["channels", "shapes"])
def test_a_broken_record_is_made_again(asked, kept, stage):
    root, first = kept
    (path,) = root.rglob(f"o4_stage_TEST_{stage}_*.cache")
    raw = path.read_bytes()
    path.write_bytes(raw[:-40] + b"\0" * 40)
    got = _prefix(asked, root)
    assert got["states"][stage].startswith("refused: ")
    assert got["same"] == first["same"] and got["shift"] == first["shift"]
    assert set(_prefix(asked, root)["states"].values()) == {"hit"}


def test_all_that_derives_the_authored_ground_is_in_its_record_s_key(tmp_path, monkeypatch):
    """2026-12-31: the passes after ``authored_links.derived`` were called from
    ``airport/load``, which the record does not key on: an edit there served the
    ground of before."""
    from auto_patch_v2.airport import dem as D
    AW.models(AW.pack(tmp_path, AW.outlined()))
    dump = tmp_path / "dump"
    shutil.copyfile(AW.FIX / "+10+020.dsf.fixture.text", dump)
    monkeypatch.setattr(D, "DemSampler",
                        lambda frame, *a, **kw: AW.Dem(AW.box(frame.transformers()[0])))
    ran: set[str] = set()

    def called(frame, event, _arg):
        name = frame.f_globals.get("__name__", "")
        if event == "call" and name.startswith("auto_patch_v2."):
            ran.add(name)

    def kept(_stage, _pack, dem, _inputs, fn):
        sys.setprofile(called)
        try:
            return fn(Law.for_airport("TEST"), dem)
        finally:
            sys.setprofile(None)
    load_with_report("TEST", Inputs(
        xplane_root=str(tmp_path), cifp_dir="", osm_root="", elevation_root="",
        mod_cache_root=str(tmp_path / "mod"), dem_frame="authored",
        dsf_dump_path={(10, 20): str(dump)}), kept=kept)
    assert "auto_patch_v2.airport.authored_links" in ran
    assert ran - set(SCODE.CODE_MODULES["authored_ground"]) == set()


def test_a_model_s_file_is_parsed_once_and_an_equal_one_with_it(tmp_path, monkeypatch):
    """2026-12-31, KDFW: its files were parsed two and three times over, by whoever asked
    for their faces next; and two files of one content are one model."""
    from auto_patch_v2.airport import underside_grid
    AW.models(AW.pack(tmp_path, AW.outlined()))
    shutil.copyfile(AW.FIX / "+10+020.dsf.fixture.text", tmp_path / "dump")
    objects = tmp_path / "Custom Scenery" / "Made up" / "objects"
    whole = {f.name for f in objects.iterdir()}
    _edited(objects / "m3.obj", "8.0", "8.5")       # (the others are equal to m0)
    parsed: list[str] = []
    real = underside_grid.parse_obj8
    monkeypatch.setattr(underside_grid, "parse_obj8", lambda path, **how: (
        parsed.append(Path(path).name), real(path, **how))[1])
    assert _keep(tmp_path) == "miss"
    assert len(whole) == 6 and len(parsed) == 2 and "m3.obj" in parsed

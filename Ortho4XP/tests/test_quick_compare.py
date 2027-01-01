"""``tools/harness/quick_compare.py``: made-up sides; what moved is found at its place, what
did not (another order, an edge or a height under the bar) is not, and a crash is told."""
import dataclasses
import functools
import os
import subprocess
import sys

import numpy as np
import pytest
import shapely

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, *p) for p in (("src",), ("tools",), ("tools", "harness"))]

import quick_compare as QC  # noqa: E402


def layer(*pieces):
    out = QC.Layer()
    for geom, z in pieces:
        out.add(geom, z)
    return vars(out)


def side(layers=None, models=(), **more):
    """A side; ``models``: ``(name, x, y, z, complex)``."""
    named = ([m[0] for m in models], [m[1:3] for m in models], [m[3] for m in models],
             [("1", m[4]) for m in models])
    return {"form": QC.FORM, "frame": (10.0, 20.0), "layers": layers or {},
            "points": {"model": named}, "complexes": {}, "levels": {},
            "shifts": ([], [], [], []), "counts": {}, "seconds": 1.0, **more}


PAD, OTHER = shapely.box(0, 0, 40, 20), shapely.box(100, 0, 140, 20)


def changes(a, b):
    return QC.compare_sides(side(**a), side(**b))


def test_the_same_pieces_in_another_order_are_the_same():
    one = {"layers": {"pad of ours": layer((PAD, 5.0), (OTHER, 7.0))}}
    two = {"layers": {"pad of ours": layer((OTHER, 7.0), (PAD, 5.0))}}
    assert changes(one, two) == []


@pytest.mark.parametrize("dz, n", [(0.04, 0), (-0.5, 1)])
def test_a_level_that_moved(dz, n):
    got = changes({"layers": {"floor": layer((PAD, 5.0), (OTHER, 7.0))}},
                  {"layers": {"floor": layer((PAD, 5.0 + dz), (OTHER, 7.0))}})
    assert len(got) == n
    for r in got:
        assert (r["what"], r["before"], r["after"]) == ("height", "5.00 m", "4.50 m")
        assert PAD.contains(shapely.Point(r["xy"]))


def test_over_another_piece_the_nearest_height_answers():
    """A deck over a floor in one layer: each is compared with itself."""
    over = shapely.box(10, 0, 20, 20)
    got = changes({"layers": {"deck": layer((PAD, 5.0), (over, 11.0))}},
                  {"layers": {"deck": layer((PAD, 5.0), (over, 11.3))}})
    assert [(r["what"], r["before"], r["after"]) for r in got] == [("height", "11.00 m", "11.30 m")]


@pytest.mark.parametrize("wider, n", [(0.3, 0), (4.0, 1)])
def test_an_edge_that_moved(wider, n):
    got = changes({"layers": {"floor": layer((PAD, 5.0))}},
                  {"layers": {"floor": layer((shapely.box(0, 0, 40 + wider, 20), 5.0))}})
    assert [r["what"] for r in got] == ["new"] * n
    assert all(r["xy"][0] > 40.0 for r in got)


def test_a_piece_smaller_than_the_lattice_is_missed_when_gone():
    tiny = shapely.box(60.5, 5.0, 60.8, 5.2)
    got = changes({"layers": {"floor": layer((PAD, 5.0), (tiny, 3.0))}},
                  {"layers": {"floor": layer((PAD, 5.0))}})
    assert [(r["what"], r["before"]) for r in got] == [("gone", "3.00 m")]


def test_a_piece_that_only_lost_its_mark():
    pad = {"author's pad": layer((PAD, 5.0))}
    got = changes({"layers": {**pad, "level piece": layer((PAD, 5.0))}}, {"layers": pad})
    assert [(r["kind"], r["after"]) for r in got] == [("level piece",
                                                      "none (the author's pad there)")]


def test_what_the_ground_is_is_told_once_from_what_it_was():
    got = changes({"layers": {"ground: apron": layer((PAD, None)),
                              "ground: service_road": layer((OTHER, None))}},
                  {"layers": {"ground: apron": layer((OTHER, None), (PAD, None))}})
    assert [(r["before"], r["after"]) for r in got] == [("service_road", "apron")]
    got = changes({"layers": {"ground: apron": layer((PAD, None))}}, {"layers": {}})
    assert [(r["before"], r["after"]) for r in got] == [("apron", "ungraded")]


def test_models_by_name_and_place():
    base = [("a.obj", 0, 0, 5.0, 1), ("a.obj", 50, 0, 5.0, 1), ("b.obj", 90, 0, 5.0, 1)]
    new = [("b.obj", 90, 0, 5.0, 2), ("a.obj", 50, 0, 6.0, 4), ("a.obj", 0, 0, 5.0, 4)]
    got = {(r["kind"], r["what"]): r for r in changes({"models": base}, {"models": new})}
    assert set(got) == {("model", "height"), ("complex", "left its complex")}
    assert got["model", "height"]["xy"] == [50.0, 0.0]
    assert got["complex", "left its complex"]["unit"] == "b.obj"


def test_a_stack_of_one_model_is_matched_by_height():
    a = side(models=[("rung.obj", 0, 0, z, 1) for z in (5.0, 7.0, 9.0)])
    b = side(models=[("rung.obj", 0, 0, z, 1) for z in (9.0, 5.0, 7.5)])
    assert [(r["before"], r["after"]) for r in QC.compare_sides(a, b)] == [("7.00 m", "7.50 m")]


def test_what_is_listed_by_name():
    """The complexes are matched by what they hold, not by their number."""
    a = side(models=[("a.obj", 0, 0, 5.0, 1)],
             levels={(1, 5.0): (100.0, (1, 2)), (2, 7.0): (50.0, (3, 4))},
             shifts=(["a.obj", "pad"], [(0, 0), (90, 4)], [0.5, 0.1], [1, 2]))
    b = side(models=[("a.obj", 0, 0, 3.2, 2)],
             levels={(2, 5.0): (20.0, (1, 2)), (1, 7.0): (51.0, (3, 4))},
             shifts=(["pad", "a.obj"], [(90, 4), (0, 0)], [0.1, -0.5], [1, 2]))
    got = QC.named_changes(a, b, lambda xy: f"{xy[0]:g},{xy[1]:g}")
    assert list(got.values()) == [["a.obj at 0,0: 5.00 m (1) -> 3.20 m (1)"],
                                  ["complex 1 level 5.00 m at 1,2: 100 -> 20 m2"],
                                  ["1 parts of complex 1 at 0,0: +0.50 m -> -0.50 m"]]
    assert "complex" in str(QC.compare_sides(a, b))


def test_rows_at_one_place_are_one():
    got = changes({"layers": {"floor": layer((PAD, 5.0)), "author's pad": layer((PAD, 5.0))}},
                  {"layers": {"floor": layer((PAD, 6.0)), "author's pad": layer((PAD, 6.0))}})
    assert len(got) == 1 and len(got[0]["also"]) == 1


def test_a_crash_is_a_failed_line(tmp_path):
    job = QC.Job("KAAA", tmp_path, tmp_path)
    (tmp_path / "KAAA.log").write_text("[quick] KAAA begins\nIndexError: 7\n",
                                       encoding="utf-8", newline="\n")
    job.proc = subprocess.Popen([sys.executable, "-c", "raise SystemExit(1)"])
    job.proc.wait()
    assert job.done(60.0)
    got = QC.report("KAAA", job, job, 5, [], "")
    assert got["word"] == "FAILED" and "IndexError: 7" in got["lines"][0]


def test_one_the_machine_ended_is_started_again(tmp_path, monkeypatch):
    job, runs = QC.Job("KAAA", tmp_path, tmp_path), []

    def start(self):
        runs.append(self)
        self.end, self.began = "", QC.time.time()
        (tmp_path / "KAAA.log").write_text(f"[quick] KAAA begins\n{QC.WATCH} (SIGTERM)\n",
                                           encoding="utf-8", newline="\n")
        if len(runs) == 2:
            self.out.write_bytes(b"")
        self.proc = subprocess.Popen([sys.executable, "-c", f"raise SystemExit({2 - len(runs)})"])
    monkeypatch.setattr(QC.Job, "start", start)
    QC.run_jobs([job], 1, 60.0, poll_s=0.05)
    assert len(runs) == 2 and job.end == ""


def test_over_its_time_is_not_covered():
    job = QC.Job("KAAA", QC.Path("."), QC.Path("."), end="NOT COVERED over 30 minutes")
    assert QC.report("KAAA", job, job, 5, [], "")["lines"] == [
        "KAAA  NOT COVERED  the base: over 30 minutes"]


def test_the_airports_are_those_with_captures(tmp_path):
    (tmp_path / "x").mkdir()
    for name in ("KAAA.pkl", "KAAA.solved.pkl", "KBBB.pkl"):
        (tmp_path / "x" / name).write_bytes(b"")
    (tmp_path / "x" / "KAAA.pkl.code.json").write_text("{}", encoding="utf-8", newline="\n")
    assert QC.airports_with_captures([str(tmp_path)]) == ["KAAA"]


def test_the_lattice_is_one_for_both_sides():
    a, b = QC.lattice(PAD), QC.lattice(shapely.box(0, 0, 60, 30))
    assert len(a) == 200 and {tuple(q) for q in np.round(a, 6)} <= {
        tuple(q) for q in np.round(b, 6)}


def test_the_fast_side_gets_what_the_base_was_given(tmp_path, monkeypatch):
    """The derivation's inputs are kept as the loader hands them over, and given again with
    the frame's function put back and this tree's law."""
    from auto_patch_v2.airport import authored_links
    path = str(tmp_path / "KAAA.inputs")
    keep = QC.inputs_to(path, lambda *a: ("ground", ["said"]))
    given = ["KAAA", "file", "root", {}, len, ["an uncut way"], [], []]
    assert keep("authored_ground", None, "survey", dict,
                functools.partial(print, *given, own=1, runways=[]))[0] == "ground"
    QC._write((Frame(), {"pack": 1}), path + ".frame")
    seen = []
    monkeypatch.setattr(authored_links, "derived", lambda *a, **k: (
        seen.append((a, k)), ("g", []))[1])
    assert QC.derive_again("KAAA", path)[0] == "g"
    (got, more), = seen
    assert got[:4] == tuple(given[:4]) and got[4](3, 1) == (6, 1) and got[5] == ["an uncut way"]
    assert got[-1] == "survey" and more == {"own": 1, "runways": []}


class Frame:
    """The entry projection is the loader's; the exact one is not it."""

    def entry(self):
        return lambda lon, lat: (2 * lon, lat)


def test_a_fast_side_of_other_inputs_is_stale(tmp_path):
    base = QC.Job("KAAA", tmp_path, tmp_path / "a", fast=True)
    new = dataclasses.replace(base, folder=tmp_path / "b")
    for j, read in ((base, 1), (new, 1)):
        j.folder.mkdir()
        QC._write(side(read=read), str(j.out))
    assert not QC.stale(new, base)
    QC._write(side(read=2), str(base.out))
    assert QC.stale(new, base)

"""THE BUILD GOES ON WITH THE AIRPORT THE UNDERSIDE STAGE RETURNED.

``pipeline/build.pack_stage`` and ``tools/v2_solve_replay.py --capture`` both
read the pack's undersides through ``unit_underside.attach_undersides``.  The
build once took two fields off its result by hand, so the third it sets
(``group_frames``) reached every capture and no build: each block of a
stepped building was read at its own zero (MEASURED KPHX Terminal 4: two pads
3.65 m apart, 422 rows refused a height).  Here the real ``pack_stage`` runs
on a synthetic airport with a synthetic pack, and EVERY ``Airport`` field the
underside stage set is compared with what the stage hands on.
"""
from __future__ import annotations

import dataclasses as dc
import importlib
from types import SimpleNamespace as NS

from auto_patch_v2.airport import unit_underside as U
from auto_patch_v2.law import Law
from auto_patch_v2.model.airport import Airport, Runway, RunwayEnd, SceneryPack
from auto_patch_v2.model.frame import Frame
from auto_patch_v2.planar import basins as B

from test_parpack import _placement
from test_v2packscatter import _box, _write_obj

PB = importlib.import_module("auto_patch_v2.pipeline.build")


class _Dem:
    provenance = {"synthetic": "level"}

    def z(self, x, y):
        return 100.0

    def bounds(self):
        return (-5000.0, -5000.0, 5000.0, 5000.0)


def _airport(root, law):
    frame = Frame("ZZZZ", origin=(60.5, -135.5), identity_dp=11)
    ends = (RunwayEnd("09", (-600.0, 0.0), (60.5, -135.5), 0.0, 0.0, 100.0, "fixture"),
            RunwayEnd("27", (600.0, 0.0), (60.5, -135.5), 0.0, 0.0, 100.0, "fixture"))
    apt = root / "Earth nav data" / "apt.dat"
    apt.parent.mkdir(parents=True)
    apt.write_text("I\n1100\n", encoding="utf-8", newline="")
    return Airport("ZZZZ", "Synthetic", frame, 100.0,
                   (Runway("09/27", 45.0, 1, ends, 3, "D"),), (), (), {}, (), (), (), (),
                   (), (), (), SceneryPack("pack", str(apt), "0", (), ()), _Dem(),
                   law.ruleset_key)


def test_every_field_the_underside_stage_sets_reaches_the_build(tmp_path, monkeypatch):
    law = Law.for_airport("ZZZZ")
    root = tmp_path / "pack"
    airport = _airport(root, law)
    _write_obj(root / "hall.obj", [_box(0, 0, 60, 40, 12)])
    _write_obj(root / "wing.obj", [_box(0, 0, 40, 30, 18)])
    objs = [_placement(root, "dsf:obj0", "hall.obj", (0.0, 200.0)),
            _placement(root, "dsf:obj1", "wing.obj", (60.0, 200.0))]
    monkeypatch.setattr(B, "read_objects", lambda *_a, **_k: (list(objs), NS()))
    seen: dict = {}
    real = U.attach_undersides

    def attach(ap, *a, **k):
        got = real(ap, *a, **k)
        seen.update(before=ap, after=got[0])
        return got
    monkeypatch.setattr(U, "attach_undersides", attach)
    inputs = NS(mod_cache_root="", radius_deg=0.1, osm_root="", pack_pristine=None)
    got = PB.pack_stage("ZZZZ", airport, law, inputs, NS(dsf_dump_path="", dsf_dump_paths=()),
                        out=lambda _m: None, write_cache=False)["airport"]
    mine = [f.name for f in dc.fields(Airport)
            if getattr(seen["before"], f.name) is not getattr(seen["after"], f.name)]
    assert {"undersides", "water", "group_frames"} <= set(mine)
    assert seen["after"].group_frames is not None and seen["after"].group_frames.ref
    lost = [n for n in mine if getattr(got, n) is not getattr(seen["after"], n)]
    assert not lost, f"the build drops {lost} of the underside stage's airport"

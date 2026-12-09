"""Lane lldspB: a graded level's faces (``planar/sheet_cut``) are banks,
never the pad's plane -- the jetway strip neither hosts a rider at them
nor reads their airside contacts as the pad's frontage
(``constraints/jetway_strip._graded_faces``).  Headless."""
from __future__ import annotations

import types

from auto_patch_v2.airport.sheet_level import SHEET_KIND
from auto_patch_v2.constraints.jetway_strip import _graded_faces
from auto_patch_v2.model.planar import SHEET_SUFFIX, STRIP_SUFFIX


def test_the_graded_faces_are_the_sheet_landings_sheets_and_strips():
    reg = types.SimpleNamespace(landings={
        "building1/p2": {"kind": SHEET_KIND}, "building1/p9": {"kind": "landing"}})
    got = _graded_faces(types.SimpleNamespace(registries=reg))
    assert got == {"building1/p2" + SHEET_SUFFIX, "building1/p2" + STRIP_SUFFIX}


def test_no_landings_no_graded_faces():
    assert _graded_faces(types.SimpleNamespace(registries=types.SimpleNamespace())) == frozenset()

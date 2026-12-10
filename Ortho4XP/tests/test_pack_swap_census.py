"""TWIN for ``tools/pack_swap_census.py`` (#2421): it counts the
placements of each swapped definition and diffs two runs; the match
itself is the engine's (``tests/test_pack_optimise_swap.py``)."""
from __future__ import annotations

import importlib.util
import os
import sys

_TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")


def _load():
    sys.path.insert(0, _TOOLS)
    spec = importlib.util.spec_from_file_location(
        "pack_swap_census", os.path.join(_TOOLS, "pack_swap_census.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Swap:
    @staticmethod
    def plan_swaps(pack, defs, uses, exports_of):
        return {defs[0]: {"to": "lib/van.obj"}}


def test_the_placements_of_each_swapped_definition():
    rows = [(0, 0, ["OBJECT", "0"]), (0, 1, ["OBJECT", "0"]),
            (0, 2, ["OBJECT", "1"])]
    got = _load().tile_swaps("P", [], None, lambda _l: rows,
                             lambda _l: {"object": ["o/van.obj", "o/tree.obj"]},
                             _Swap)
    assert got == {"o/van.obj": 2}


def test_the_diff_names_new_swaps(capsys):
    before = {"P|+21-158": {"swapped": 0, "placements": 0, "paths": {}}}
    after = {"P|+21-158": {"swapped": 1, "placements": 509,
                           "paths": {"o/white_van.obj": 509}}}
    _load().diff(before, after)
    out = capsys.readouterr().out
    assert "+ o/white_van.obj ×509" in out
    assert "swapped definitions 0→1, placements 0→509" in out

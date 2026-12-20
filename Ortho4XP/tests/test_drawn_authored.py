"""The drawn gate's AUTHORED-GROUND layer (owner 2026-12-20): the drawn
ground on a pack's pads and floors against their stated heights plus the
shift the build recorded.  The converter's made-up airport, a drawn ground
of one height."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest
import shapely

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "tools" / "harness"), str(HERE.parent / "tools")]
FIX = HERE / "auto_patch_v2" / "fixtures" / "authored2" / "TEST"

import drawn_authored as DA  # noqa: E402
from auto_patch_v2.airport import authored_ground as AG  # noqa: E402


@pytest.fixture
def pack(tmp_path):
    shutil.copyfile(FIX / AG.FILENAME, tmp_path / AG.FILENAME)
    return str(tmp_path)


def _side(tmp_path, pack, **rec):
    p = tmp_path / "x.axes.json"
    rec = {"file": AG.digest(pack), "shifts": {"1": 5.0, "2": 0.0}, **rec}
    p.write_text(json.dumps({"authored_ground": rec}), encoding="utf-8", newline="\n")
    return str(p)


def test_every_shape_is_read_at_its_moved_height(tmp_path, pack):
    """The floor (95 m, moved 5) and one pad (102) stand on a ground of 100 and
    102; the other pad (104) is 2 m over it and is named."""
    floor = AG.read(pack, lambda x, y: (x, y)).of("floor")[0].polygon
    rep = DA.authored_layer(pack, _side(tmp_path, pack),
                            lambda x, y: 100.0 if floor.covers(shapely.Point(x, y)) else 102.0)
    assert rep["verdict"] == "FAIL" and rep["failed"] == 1 and rep["measured"] >= 10
    assert rep["sites"][0]["off_m"] == -2.0 and rep["sites"][0]["shape"].startswith("pad 2.")


def test_no_shift_or_another_file_is_not_measured(tmp_path, pack):
    assert DA.authored_layer(pack, str(tmp_path / "none.json"), lambda x, y: 0.0
                             )["verdict"] == "NOT MEASURED"
    assert DA.authored_layer(pack, _side(tmp_path, pack, file="other"), lambda x, y: 0.0
                             )["verdict"] == "NOT MEASURED"


def test_no_authored_ground_no_layer(tmp_path):
    assert DA.authored_layer(str(tmp_path), "", lambda x, y: 0.0) is None

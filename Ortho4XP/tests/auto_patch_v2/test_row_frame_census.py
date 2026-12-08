"""#2405: the row-frame census (``tools/row_frame_census.py``) reads the
written files and counts every body not drawn in its placement's own
frame: off the placement's anchor, or with a vertex whose ``x, z`` is not
an authored one."""
from __future__ import annotations

import importlib.util
import os

_P = os.path.join(os.path.dirname(__file__), "..", "..", "tools", "row_frame_census.py")
_SPEC = importlib.util.spec_from_file_location("_row_frame_census_twin", _P)
R = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(R)


def _obj(path, vts):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="latin-1", newline="\n") as fh:
        fh.write("I\n800\nOBJ\n")
        for x, y, z in vts:
            fh.write(f"VT {x} {y} {z} 0 1 0 0 0\n")


def _split(body):
    return {"placement": {"lat": 40.0, "lon": -90.0, "heading": 10.0,
                          "resource": "o/x.obj"}, "bodies": [body]}


def test_a_body_on_its_row_with_authored_vertices_passes(tmp_path):
    root = str(tmp_path)
    _obj(os.path.join(root, "o/x.obj"), [(1.0, 0.0, 2.0), (5.0, 3.0, -4.0)])
    _obj(os.path.join(root, "o/x__b0.obj"), [(5.0, 1.0, -4.0)])        # y moved only
    c = R.census_row_frame([_split({"anchor": {"lat": 40.0, "lon": -90.0},
                                    "authored_offset": [0.0, 2.0, 0.0],
                                    "new_resource": "o/x__b0.obj"})], root)
    assert c["exceptions"] == 0 and c["files_read"] == 1
    assert "exceptions 0 (bar 0)" in R.census_row_frame_lines(c)[0]


def test_a_reanchored_body_and_a_moved_vertex_are_exceptions(tmp_path):
    root = str(tmp_path)
    _obj(os.path.join(root, "o/x.obj.anchor_bak"), [(1.0, 0.0, 2.0), (5.0, 3.0, -4.0)])
    _obj(os.path.join(root, "o/x.obj"), [(9.0, 0.0, 9.0)])             # v1-baked: not read
    _obj(os.path.join(root, "o/x__b0.obj"), [(-3.0, 0.0, 7.0)])         # offset (4, 0, -5)
    _obj(os.path.join(root, "o/x__b1.obj"), [(1.0, 0.0, 2.3)])          # z moved 0.3 m
    c = R.census_row_frame([
        _split({"anchor": {"lat": 40.0001, "lon": -90.0}, "authored_offset": [4.0, 0.0, -5.0],
                "new_resource": "o/x__b0.obj"}),
        _split({"anchor": {"lat": 40.0, "lon": -90.0}, "authored_offset": [0.0, 0.0, 0.0],
                "new_resource": "o/x__b1.obj"})], root)
    assert c["exceptions"] == 2 and c["off_row"] == 1 and c["off_vertices"] == 1
    assert c["worst"][0][0] > 11.0                       # 0.0001 deg of latitude

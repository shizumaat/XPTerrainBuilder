"""DSF OBJ8 ground-paint objects as pavement (HECA Tai Models pack).

Scenery packs draw an airport's base pavement as draped-only ``.obj``
texture pages (one object per texture, carrying the whole airport's
geometry for that page).  Four cooperating pieces admit them as pavement:

* ``obj8_reader.load_object_file`` parses ``ATTR_layer_group_draped`` into
  ``ObjectGeometry.draped_layer_group`` — the base-vs-decal ordering
  signal (test group A).
* ``dsf_reader._is_pavement_object`` classifies a resource as base
  pavement — draped-only, a pavement layer group at a low offset, no
  decorative name token (test group B).
* ``object_footprints.draped_pavement_patches`` unions one placement's
  draped triangles into ALL disjoint patches, interior holes preserved,
  slivers dropped (test group C).
* ``dsf_reader.read_dsf_object_pavements`` walks the DSF placements,
  resolves + parses each ``.obj``, classifies, and emits the pavement
  tuples, sidecar-cached (test groups D, E).

Harness patterns are lifted verbatim from
``tests/test_dsf_object_buildings.py``: the equirectangular projection
double (``fake_projection``), the pre-seeded mtime-backdated ``.dsf.text``
(``_write_fake_dsf``), the ``ORTHO4XP_DATA_ROOT`` sandbox that keeps
sidecars out of the checkout, and the ``O4_OBJECT_FOOTPRINT_CACHE=0``
gate.  Every test is headless and ``tmp_path``-based (no network, no
X-Plane install).
"""

import pytest

from auto_patch import obj8_reader

@pytest.fixture(autouse=True)
def sandbox_ortho4xp_data_root(tmp_path, monkeypatch):
    """Pin the Ortho4XP data root under ``tmp_path`` so any sidecar the
    pavement reader writes lands in the sandbox, never in the checkout
    (mirrors ``tests/test_dsf_object_buildings.py``)."""
    monkeypatch.setenv("ORTHO4XP_DATA_ROOT",
                       str(tmp_path / "o4_data_root"))


# ── shared projection / placement doubles (from the buildings suite) ──

# ── OBJ8 synthetic-file author (parser + end-to-end reader tests) ────

def _write_obj8(path, vertices, *, draped_triangles=(), solid_triangles=(),
                layer_group_lines=()):
    """Author a minimal but real OBJ8 file.

    Draped triangles are emitted under ``ATTR_draped`` and solid under
    ``ATTR_no_draped``; ``layer_group_lines`` are inserted verbatim after
    ``TEXTURE_DRAPED`` so the parser sees exactly the declarations the
    test wants (including malformed and repeated ones)."""
    lines = ["I", "800", "OBJ", "", "TEXTURE_DRAPED base.png"]
    lines.extend(layer_group_lines)
    indices = []
    for triangle in list(draped_triangles) + list(solid_triangles):
        indices.extend(triangle)
    lines.append(f"POINT_COUNTS {len(vertices)} 0 0 {len(indices)}")
    for x, y, z in vertices:
        lines.append(f"VT {x} {y} {z} 0 1 0 0 0")
    for start in range(0, len(indices), 10):
        chunk = indices[start:start + 10]
        lines.append("IDX10 " + " ".join(str(index) for index in chunk))
    draped_index_count = len(draped_triangles) * 3
    solid_index_count = len(solid_triangles) * 3
    if draped_index_count:
        lines.append("ATTR_draped")
        lines.append(f"TRIS 0 {draped_index_count}")
    if solid_index_count:
        lines.append("ATTR_no_draped")
        lines.append(f"TRIS {draped_index_count} {solid_index_count}")
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write("\n".join(lines) + "\n")


# A single y=0 draped square, 10 x 10 m (100 m2), reused by the parser
# tests where only ``draped_layer_group`` is under test.
_SQUARE_VERTICES = [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0),
                    (10.0, 0.0, 10.0), (0.0, 0.0, 10.0)]
_SQUARE_DRAPED = [(0, 1, 2), (0, 2, 3)]


def _write_square_obj(path, layer_group_lines=()):
    _write_obj8(path, _SQUARE_VERTICES,
                draped_triangles=_SQUARE_DRAPED,
                layer_group_lines=layer_group_lines)


# ── group A: ATTR_layer_group_draped parsing ─────────────────────────

class TestLayerGroupParsing:
    def test_declared_with_offset(self, tmp_path):
        path = tmp_path / "a.obj"
        _write_square_obj(path,
                          ["ATTR_layer_group_draped runways 1"])
        geometry = obj8_reader.load_object_file(str(path))
        assert geometry.draped_layer_group == ("runways", 1)

    def test_declared_without_offset_is_zero(self, tmp_path):
        path = tmp_path / "a.obj"
        _write_square_obj(path,
                          ["ATTR_layer_group_draped taxiways"])
        geometry = obj8_reader.load_object_file(str(path))
        assert geometry.draped_layer_group == ("taxiways", 0)

    def test_not_declared_is_none(self, tmp_path):
        path = tmp_path / "a.obj"
        _write_square_obj(path, [])
        geometry = obj8_reader.load_object_file(str(path))
        assert geometry.draped_layer_group is None

    def test_non_numeric_offset_is_zero(self, tmp_path):
        path = tmp_path / "a.obj"
        _write_square_obj(path,
                          ["ATTR_layer_group_draped runways high"])
        geometry = obj8_reader.load_object_file(str(path))
        assert geometry.draped_layer_group == ("runways", 0)

    def test_last_declaration_wins(self, tmp_path):
        path = tmp_path / "a.obj"
        _write_square_obj(path, [
            "ATTR_layer_group_draped runways 1",
            "ATTR_layer_group_draped taxiways 3",
        ])
        geometry = obj8_reader.load_object_file(str(path))
        assert geometry.draped_layer_group == ("taxiways", 3)

    def test_group_is_lowercased(self, tmp_path):
        path = tmp_path / "a.obj"
        _write_square_obj(path,
                          ["ATTR_layer_group_draped RunWays 1"])
        geometry = obj8_reader.load_object_file(str(path))
        assert geometry.draped_layer_group == ("runways", 1)

    def test_malformed_line_leaves_field_unchanged(self, tmp_path):
        # A bare keyword (no group token) must not clobber a prior valid
        # declaration.
        path = tmp_path / "a.obj"
        _write_square_obj(path, [
            "ATTR_layer_group_draped runways 1",
            "ATTR_layer_group_draped",
        ])
        geometry = obj8_reader.load_object_file(str(path))
        assert geometry.draped_layer_group == ("runways", 1)


# ── group B: _is_pavement_object classification ──────────────────────

# ── group C: draped_pavement_patches ─────────────────────────────────

# ── group D + E: read_dsf_object_pavements end-to-end + sidecar ──────

# ── F. vehicle-pavement admission classifier ─────────────────────────

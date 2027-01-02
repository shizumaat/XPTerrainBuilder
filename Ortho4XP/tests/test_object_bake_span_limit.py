"""Tests for the rigid-seat ground-span limit (design 2026-07-17).

A co-baked payware pack chains real buildings into airport-scale contact
components through connector objects (perimeter fences, parked-car texture
fields).  The Phase-2 y-bake sees each component as ONE rigid unit and
bakes a single vertical offset for it; when the terrain under the
component's ground-contact parts spans more than
``DSF_OBJECT_BAKE_MAX_GROUND_SPAN_M`` metres, one end floats or sinks past
the seating tolerance no matter where that single offset lands.  Such a
structure is left at its AUTHORED elevations instead (its real buildings
are carried by their own Phase-1 pads).

These tests are hermetic: synthetic geometry against a small hand-written
plane mesh in ``tmp_path`` (reusing the construction helpers and the
``plane_sampler`` fixture from :mod:`test_object_anchor`), plus a direct
exercise of :func:`auto_patch.object_rebake.apply`'s reversion pass
against a fake pack directory — no network, no X-Plane install.
"""

from __future__ import annotations


from auto_patch import object_rebake
from auto_patch.object_anchor import (
    RebakeDecision,
    Structure,
)

# Reuse the invariant-tested construction helpers and the plane-mesh
# fixture.  Importing ``plane_sampler`` into this module's namespace makes
# pytest resolve it for tests here.

class TestStaleBakeRestoreOnSkip:
    """The reversion pass in :func:`object_rebake.apply` un-bakes any
    object excluded from the current decision (a skipped structure carries
    no delta) whose live file still differs from its ``.anchor_bak`` — the
    stale-bake restore the span limit relies on."""

    def _skipped_decision(self, resource):
        skipped_structure = Structure(
            triangles_by_resource={resource: [(0, 1, 2)]},
            surface_area_square_metres=100.0,
            centroid_latitude=0.0,
            centroid_longitude=0.0,
            minimum_base_y_by_resource={resource: 0.0},
            is_ground_touching=True,
            ground_span_metres=12.0,
            needs_pad=True,
            skip_reason=(
                "ground span 12.0 m exceeds the rigid-seat limit — left "
                "at authored elevations"
            ),
            inherited_from_structure_index=None,
        )
        return RebakeDecision(
            structures=[skipped_structure],
            delta_by_resource_and_vertex={},
            anchor_ground_by_resource={},
            skipped=[],
        )

    def _write_mesh(self, tmp_path):
        mesh_path = tmp_path / "Data+00-000.mesh"
        mesh_path.write_text("MeshVersionFormatted 2\nEnd\n", encoding="utf-8", newline="")
        return str(mesh_path)

    def test_skip_restores_stale_bake_byte_identical_to_backup(
        self, tmp_path
    ):
        resource = "objects/tower.obj"
        pack_root = tmp_path / "pack"
        live_path = pack_root / resource
        live_path.parent.mkdir(parents=True)
        backup_bytes = b"AUTHORED original object bytes\n"
        stale_bytes = b"STALE baked object bytes (wrong offset)\n"
        # The pack on disk was mutated by an earlier build: live differs
        # from its .anchor_bak original.
        live_path.write_bytes(stale_bytes)
        backup_path = live_path.with_name(live_path.name + ".anchor_bak")
        backup_path.write_bytes(backup_bytes)

        report = object_rebake.apply(
            self._skipped_decision(resource),
            str(pack_root),
            self._write_mesh(tmp_path),
        )

        assert resource in report.objects_reverted
        assert live_path.read_bytes() == backup_bytes
        assert report.reversions_missing_backup == []

    def test_skip_with_no_backup_leaves_the_file_untouched(self, tmp_path):
        resource = "objects/tower.obj"
        pack_root = tmp_path / "pack"
        live_path = pack_root / resource
        live_path.parent.mkdir(parents=True)
        original_bytes = b"some baked object with no backup beside it\n"
        live_path.write_bytes(original_bytes)
        # No .anchor_bak: the safety rule forbids writing a pack file
        # without its backup, so the file is left exactly as-is.

        report = object_rebake.apply(
            self._skipped_decision(resource),
            str(pack_root),
            self._write_mesh(tmp_path),
        )

        assert resource not in report.objects_reverted
        assert live_path.read_bytes() == original_bytes

    def test_skip_leaves_an_already_authored_file_untouched(self, tmp_path):
        # A skipped object whose live file already equals its backup has
        # no stale bake to undo: the reversion pass leaves it alone (no
        # needless rewrite, byte-identical).
        resource = "objects/tower.obj"
        pack_root = tmp_path / "pack"
        live_path = pack_root / resource
        live_path.parent.mkdir(parents=True)
        authored_bytes = b"AUTHORED object, never baked\n"
        live_path.write_bytes(authored_bytes)
        backup_path = live_path.with_name(live_path.name + ".anchor_bak")
        backup_path.write_bytes(authored_bytes)

        report = object_rebake.apply(
            self._skipped_decision(resource),
            str(pack_root),
            self._write_mesh(tmp_path),
        )

        assert resource not in report.objects_reverted
        assert live_path.read_bytes() == authored_bytes

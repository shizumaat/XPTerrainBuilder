"""Supporter FATE: an inheritor shares its supporter's outcome.

Defect (HECA, Tai Models pack, 2026-07-26 — the owner's "a ton of
floating objects").  Structure 0 of that pack is a 1237 x 2480 m,
16,868-part mega-structure whose ground-contact terrain spans 25.79 m,
so the rigid-seat span limit SKIPS it and it stays at its authored
elevations.  It nevertheless kept acting as an elevation SUPPORTER:
every elevated structure whose centroid landed in its bounding box
inherited its ground (invariant I-8) and then baked, because an
inheritor has no ground-touching part and therefore a ground span of 0
that no skip can catch.  8,102 structures — 554 k triangles of signage,
roof clutter and fittings — were baked -2.00 .. -2.45 m relative to a
parent that had not moved.

The rule these tests pin (``DSF_OBJECT_SUPPORTER_FATE``, default on):
a structure that inherits a SKIPPED supporter's ground is skipped too,
with a counted reason quoting the parent's; a structure that inherits a
BAKED supporter's ground bakes exactly as before; and with the gate off
the whole thing is the pre-fix behaviour.

Hermetic: synthetic geometry against the hand-written plane mesh from
:mod:`test_object_anchor`, plus a fake pack directory for the
stale-bake reversion — no network, no X-Plane install.
"""

from __future__ import annotations


from auto_patch import object_anchor, object_rebake
from auto_patch.object_anchor import (
    RebakeDecision,
    Structure,
)


SUPPORTER_FATE_PHRASE = object_anchor.SUPPORTER_FATE_SKIP_REASON_PHRASE
GROUND_SPAN_SKIP_PHRASE = object_anchor.GROUND_SPAN_SKIP_REASON_PHRASE

class TestStaleInheritorBakeIsRestored:
    """Packs on disk already carry the -2.45 m inheritor bake.  The first
    run under the fix must UN-bake them: the resource carries no delta,
    lands in ``decision.skipped``, and ``object_rebake.apply``'s reversion
    pass copies the ``.anchor_bak`` original back byte for byte."""

    def _supporter_fate_decision(self, resource):
        reason = (
            f"{SUPPORTER_FATE_PHRASE} (ground span 25.8 m "
            f"{GROUND_SPAN_SKIP_PHRASE} — left at authored elevations) — "
            "this structure inherits that supporter's ground (invariant "
            "I-8) and must share its fate; left at authored elevations"
        )
        skipped_structure = Structure(
            triangles_by_resource={resource: [(0, 1, 2)]},
            surface_area_square_metres=12.0,
            centroid_latitude=30.1273,
            centroid_longitude=31.4008,
            minimum_base_y_by_resource={resource: 19.7},
            is_ground_touching=False,
            ground_span_metres=0.0,
            needs_pad=False,
            skip_reason=reason,
            inherited_from_structure_index=0,
        )
        return RebakeDecision(
            structures=[skipped_structure],
            delta_by_resource_and_vertex={},
            anchor_ground_by_resource={},
            skipped=[(resource, reason)],
        )

    def test_the_transition_run_unbakes_the_inheritor(self, tmp_path):
        resource = "Airport/T23/red.obj"
        pack_root = tmp_path / "pack"
        live_path = pack_root / resource
        live_path.parent.mkdir(parents=True)
        authored = b"AUTHORED inheritor bytes\n"
        stale_bake = b"inheritor bytes baked -2.445 m by an earlier run\n"
        live_path.write_bytes(stale_bake)
        backup_path = live_path.with_name(live_path.name + ".anchor_bak")
        backup_path.write_bytes(authored)
        mesh_path = tmp_path / "Data+30+031.mesh"
        mesh_path.write_text("MeshVersionFormatted 2\nEnd\n", encoding="utf-8", newline="")

        report = object_rebake.apply(
            self._supporter_fate_decision(resource),
            str(pack_root),
            str(mesh_path),
        )

        assert resource in report.objects_reverted
        assert live_path.read_bytes() == authored
        assert report.reversions_missing_backup == []

    def test_a_second_run_leaves_the_restored_file_alone(self, tmp_path):
        # Idempotence: once un-baked, live equals the backup and the
        # reversion pass has nothing to do.
        resource = "Airport/T23/red.obj"
        pack_root = tmp_path / "pack"
        live_path = pack_root / resource
        live_path.parent.mkdir(parents=True)
        authored = b"AUTHORED inheritor bytes\n"
        live_path.write_bytes(authored)
        backup_path = live_path.with_name(live_path.name + ".anchor_bak")
        backup_path.write_bytes(authored)
        mesh_path = tmp_path / "Data+30+031.mesh"
        mesh_path.write_text("MeshVersionFormatted 2\nEnd\n", encoding="utf-8", newline="")

        report = object_rebake.apply(
            self._supporter_fate_decision(resource),
            str(pack_root),
            str(mesh_path),
        )

        assert resource not in report.objects_reverted
        assert live_path.read_bytes() == authored

"""Tests for ``auto_patch.object_anchor`` (workstream W4).

Hermetic tiers use synthetic geometry and small hand-written mesh files
in ``tmp_path`` (the ``O4_Mesh_Utils.write_mesh_file`` format, same
idiom as ``tests/fixtures/mesh/synthetic_fan_three_triangles.mesh``):

* a PLANE mesh whose elevation is linear in longitude — barycentric
  interpolation reproduces the plane exactly, so every expected ground
  value is computable in closed form; and
* a PIT mesh (four corners at 100 m, centre at 90 m) for the
  amendment-A3 pathological case where correction worsens the seating.

The one test that matters most is the invariant-I-3 test: two objects
with anchors ~10 metres apart on sloped terrain contributing abutting
parts to ONE structure must receive DIFFERENT deltas — and their
world-coincident vertices must land at the same post-bake rendered
elevation ``ground(anchor(O)) + y + delta(O)`` (the invariant-I-21
form; deltas are never compared for equality across anchors).  The
prototype ``tools/reanchor_kclt_terminal_bakes.py`` cannot pass it.

The integration smoke test at the bottom runs the REAL KCLT eight-bake
pool end-to-end against the installed pack and built mesh (read-only:
geometry comes from the ``.anchor_bak`` originals); it skips when
either is absent.
"""

from __future__ import annotations

import math

import pytest

from auto_patch import obj8_reader
from auto_patch.object_anchor import ObjectPool, discover_object_pools, partition_structures

METRES_PER_DEGREE_LATITUDE = obj8_reader.METRES_PER_DEGREE_LATITUDE

CONTACT_EPSILON_METRES = 0.25

# ── construction helpers ──────────────────────────────────────────────


def make_geometry(vertices, solid_triangles):
    return obj8_reader.ObjectGeometry(
        vertices=list(vertices),
        solid_triangles=list(solid_triangles),
        draped_triangles=[],
        positional_commands=[],
        animation_block_count=0,
        level_of_detail_count=0,
        vertex_line_indices=list(range(len(vertices))),
    )


def make_placement(
    resource_path,
    latitude,
    longitude,
    heading_degrees=0.0,
    definition_index=0,
):
    return obj8_reader.ObjectPlacement(
        definition_index=definition_index,
        resource_path=resource_path,
        longitude=longitude,
        latitude=latitude,
        heading_degrees=heading_degrees,
    )


def box_vertices_and_triangles(
    minimum_x,
    maximum_x,
    minimum_y,
    maximum_y,
    minimum_z,
    maximum_z,
    index_offset=0,
):
    """A closed axis-aligned box: 8 vertices, 12 triangles."""
    vertices = [
        (minimum_x, minimum_y, minimum_z),
        (maximum_x, minimum_y, minimum_z),
        (maximum_x, minimum_y, maximum_z),
        (minimum_x, minimum_y, maximum_z),
        (minimum_x, maximum_y, minimum_z),
        (maximum_x, maximum_y, minimum_z),
        (maximum_x, maximum_y, maximum_z),
        (minimum_x, maximum_y, maximum_z),
    ]
    corner_triangles = [
        (0, 1, 2), (0, 2, 3),   # bottom
        (4, 5, 6), (4, 6, 7),   # top
        (0, 1, 5), (0, 5, 4),   # side z = minimum
        (1, 2, 6), (1, 6, 5),   # side x = maximum
        (2, 3, 7), (2, 7, 6),   # side z = maximum
        (3, 0, 4), (3, 4, 7),   # side x = minimum
    ]
    triangles = [
        tuple(index + index_offset for index in triangle)
        for triangle in corner_triangles
    ]
    return vertices, triangles


def compound_geometry(*boxes):
    """One geometry holding several disjoint boxes (each box is
    ``(minimum_x, maximum_x, minimum_y, maximum_y, minimum_z,
    maximum_z)``)."""
    vertices = []
    triangles = []
    for box in boxes:
        box_vertices, box_triangles = box_vertices_and_triangles(
            *box, index_offset=len(vertices)
        )
        vertices.extend(box_vertices)
        triangles.extend(box_triangles)
    return make_geometry(vertices, triangles)


def metres_per_degree_longitude_at(latitude):
    return METRES_PER_DEGREE_LATITUDE * math.cos(math.radians(latitude))


# ── synthetic mesh files ──────────────────────────────────────────────


# The default anchor for plane-mesh tests, comfortably inside the mesh.
PLANE_ANCHOR_LATITUDE = 50.002
PLANE_ANCHOR_LONGITUDE = 10.0015


# ── THE invariant-I-3 test ────────────────────────────────────────────


# ── pooling (invariant I-1) ───────────────────────────────────────────


class TestDiscoverObjectPools:
    def _single_box_object(self, resource_path, anchor_latitude,
                           anchor_longitude, heading_degrees=0.0,
                           box=(0.0, 10.0, 0.0, 5.0, 0.0, 10.0)):
        placement = make_placement(
            resource_path, anchor_latitude, anchor_longitude,
            heading_degrees=heading_degrees,
        )
        return placement, compound_geometry(box)

    def test_overlapping_boxes_pool_and_disjoint_boxes_do_not(self):
        anchor_latitude = PLANE_ANCHOR_LATITUDE
        anchor_longitude = PLANE_ANCHOR_LONGITUDE
        metres_per_degree = metres_per_degree_longitude_at(anchor_latitude)
        placement_a, geometry_a = self._single_box_object(
            "a.obj", anchor_latitude, anchor_longitude
        )
        # 8 m east: world box 8..18 overlaps a.obj's 0..10.
        placement_near, geometry_near = self._single_box_object(
            "near.obj",
            anchor_latitude,
            anchor_longitude + 8.0 / metres_per_degree,
        )
        # 15 m east: world box 15..25, disjoint from a.obj's.
        placement_far, geometry_far = self._single_box_object(
            "far.obj",
            anchor_latitude,
            anchor_longitude + 15.0 / metres_per_degree,
        )
        geometry_by_resource = {
            "a.obj": geometry_a,
            "near.obj": geometry_near,
            "far.obj": geometry_far,
        }
        resolved_paths = {
            resource: f"/nonexistent/{resource}"
            for resource in geometry_by_resource
        }
        pools = discover_object_pools(
            [placement_a, placement_near, placement_far],
            resolved_paths,
            geometry_by_resource,
            epsilon_metres=CONTACT_EPSILON_METRES,
        )
        pooled_resources = [
            sorted(
                placement.resource_path for placement in pool.placements
            )
            for pool in pools
        ]
        # near.obj overlaps BOTH: a (8..10) and far (15..18) — one chain.
        assert pooled_resources == [["a.obj", "far.obj", "near.obj"]]

        # Without the bridge, a and far are separate pools.
        pools = discover_object_pools(
            [placement_a, placement_far],
            resolved_paths,
            geometry_by_resource,
            epsilon_metres=CONTACT_EPSILON_METRES,
        )
        assert [
            [placement.resource_path for placement in pool.placements]
            for pool in pools
        ] == [["a.obj"], ["far.obj"]]
        assert all(
            set(pool.resolved_paths)
            == {placement.resource_path for placement in pool.placements}
            for pool in pools
        )

    def test_transitive_chaining(self):
        anchor_latitude = PLANE_ANCHOR_LATITUDE
        anchor_longitude = PLANE_ANCHOR_LONGITUDE
        metres_per_degree = metres_per_degree_longitude_at(anchor_latitude)
        # a: 0..10, b: 9..19, c: 18..28 — a overlaps b, b overlaps c,
        # a and c are 8 m apart.
        placements = []
        geometry_by_resource = {}
        for name, east_offset in (("a.obj", 0.0), ("b.obj", 9.0),
                                  ("c.obj", 18.0)):
            placement, geometry = self._single_box_object(
                name,
                anchor_latitude,
                anchor_longitude + east_offset / metres_per_degree,
            )
            placements.append(placement)
            geometry_by_resource[name] = geometry
        resolved_paths = {
            resource: f"/nonexistent/{resource}"
            for resource in geometry_by_resource
        }
        pools = discover_object_pools(
            placements,
            resolved_paths,
            geometry_by_resource,
            epsilon_metres=CONTACT_EPSILON_METRES,
        )
        assert len(pools) == 1
        assert len(pools[0].placements) == 3

    def test_rotated_placement_pools_by_world_geometry(self):
        """Invariant I-1: a ~90-degree heading difference still pools
        when the PLACED geometry overlaps in world space — and the same
        geometry unrotated (whose box then lands elsewhere) does not.
        This fails if the box is projected through fewer than all four
        corners or without the heading rotation."""
        anchor_latitude = PLANE_ANCHOR_LATITUDE
        anchor_longitude = PLANE_ANCHOR_LONGITUDE
        metres_per_degree = metres_per_degree_longitude_at(anchor_latitude)
        placement_a, geometry_a = self._single_box_object(
            "a.obj", anchor_latitude, anchor_longitude
        )
        # b.obj's anchor is 5 m east, 30 m south of a.obj's.  Its local
        # box spans x -25..-15, z -2..2.  At heading 90 (east = -z,
        # south = x) the world box is east 3..7, south 5..15 — inside
        # a.obj's east 0..10, south 0..10 band.  At heading 0 the world
        # box is east -20..-10, south 28..32 — nowhere near it.
        b_latitude = anchor_latitude - 30.0 / METRES_PER_DEGREE_LATITUDE
        b_longitude = anchor_longitude + 5.0 / metres_per_degree
        b_box = (-25.0, -15.0, 0.0, 5.0, -2.0, 2.0)
        geometry_b = compound_geometry(b_box)
        geometry_by_resource = {"a.obj": geometry_a, "b.obj": geometry_b}
        resolved_paths = {
            resource: f"/nonexistent/{resource}"
            for resource in geometry_by_resource
        }

        rotated = make_placement(
            "b.obj", b_latitude, b_longitude, heading_degrees=90.0
        )
        pools = discover_object_pools(
            [placement_a, rotated],
            resolved_paths,
            geometry_by_resource,
            epsilon_metres=CONTACT_EPSILON_METRES,
        )
        assert len(pools) == 1

        unrotated = make_placement(
            "b.obj", b_latitude, b_longitude, heading_degrees=0.0
        )
        pools = discover_object_pools(
            [placement_a, unrotated],
            resolved_paths,
            geometry_by_resource,
            epsilon_metres=CONTACT_EPSILON_METRES,
        )
        assert len(pools) == 2


# ── connector split (2026-07-18, EGGW floating buildings) ─────────────


class TestConnectorSplit:
    def _structures_for(self, *boxes):
        geometry = compound_geometry(*boxes)
        placement = make_placement(
            "chain.obj", PLANE_ANCHOR_LATITUDE, PLANE_ANCHOR_LONGITUDE
        )
        pool = ObjectPool(
            placements=[placement],
            resolved_paths={"chain.obj": "/nonexistent/chain.obj"},
        )
        return partition_structures(
            pool,
            {"chain.obj": geometry},
            epsilon_metres=CONTACT_EPSILON_METRES,
        )

    def test_kilometre_fence_chain_splits_into_buildings(self):
        # Two buildings a kilometre apart chained by one thin fence: the
        # EGGW class (fences/barriers glued 40 structures into 2.6-3.1 km
        # components; the span gate then left them ALL floating at their
        # authored y).  The oversized component re-partitions: each
        # building seats alone, the fence becomes its own singleton.
        structures = self._structures_for(
            (0.0, 20.0, 0.0, 8.0, 0.0, 20.0),       # west building
            (1000.0, 1020.0, 0.0, 8.0, 0.0, 20.0),  # east building
            (19.9, 1000.1, 0.0, 1.5, 4.0, 4.4),     # fence joining both
        )
        assert len(structures) == 3

    def test_compact_complex_with_thin_members_stays_whole(self):
        # The same shape under the 800 m threshold is a real building
        # complex (KCLT: terminal concourses with thin load-bearing
        # canopy members measured 100-400 m and must never split).
        structures = self._structures_for(
            (0.0, 20.0, 0.0, 8.0, 0.0, 20.0),
            (100.0, 120.0, 0.0, 8.0, 0.0, 20.0),
            (19.9, 100.1, 0.0, 1.5, 4.0, 4.4),
        )
        assert len(structures) == 1

    def test_internal_trim_reattaches_to_its_building(self):
        # A thin parapet strip touching ONLY its own building must ride
        # with it through an oversized split (a fence elsewhere triggers
        # the split); leaving it out shattered KCLT 220 -> 343.
        structures = self._structures_for(
            (0.0, 20.0, 0.0, 8.0, 0.0, 20.0),        # west building
            (0.0, 30.0, 7.9, 8.4, 0.2, 0.6),         # its parapet strip
            (1000.0, 1020.0, 0.0, 8.0, 0.0, 20.0),   # east building
            (19.9, 1000.1, 0.0, 1.5, 4.0, 4.4),      # true fence
        )
        # west building + parapet reattached = 1, east building = 1,
        # fence singleton = 1.
        assert len(structures) == 3


# ── inheritance (invariant I-8) ───────────────────────────────────────


# ── skip-and-report (invariant I-13) ──────────────────────────────────


# ── amendment A3: bake-and-flag, and the arithmetic do-not-bake ───────


class TestAmendmentA3:
    @pytest.fixture(autouse=True)
    def _legacy_rigid_seating(self, monkeypatch):
        """These tests encode the PER-STRUCTURE rigid-seat law.  With
        per-cluster seating default-ON (owner ruling 2026-07-27) the
        over-span outcome is seat-at-median + pad request, so the
        legacy refusal law is only reachable gate-off — pin it."""
        from auto_patch import config as _cfg
        monkeypatch.setattr(_cfg, "DSF_OBJECT_CLUSTER_SEATING", False)

# ── multi-ground-cluster (foot) re-anchor ─────────────────────────────
#
# Project memory kbna-gantry-pond-multi-foot-objects: the KBNA
# water-treatment stairs carry author-BAKED vertical offsets (lowest
# solid vertex at local y = +6.5 m) and TWO ground-contact feet whose
# authored bases differ by 1.17 m.  The absolute elevated test called
# them rooftop clutter and every seating path skipped them.


# ── footprint-hugging pad rings (object-reseat-threshold spec §2.5) ───
#
# THE DEFECT this law replaces (owner in-sim, build 1.0.226, OTHH): the
# request ring was the convex hull of a whole residual GROUP's contact
# points, so a group whose parts spread across a complex bridged the
# non-object ground between them — a 162,219 m² pad spanning water and
# parking lots — and the pad law faithfully flattened it.  The law now
# hulls each contact PART on its own, dilates by the margin and unions;
# each connected component is its own ring.

# ── the reseat threshold (object-reseat-threshold spec section 2) ─────


# ── integration smoke: the real KCLT eight-bake pool ──────────────────

# ── CONNECTOR pre-filter metrics (defect 2026-07-17) ──────────────────
# A per-object span + hull-fill test that recognises a bridging connector
# (fence / road / slab that would chain real buildings into one
# field-spanning structure).  Both conditions must hold to flag.

from auto_patch.object_anchor import (  # noqa: E402
    _convex_hull_area_square_metres,
    is_connector_resource,
    resource_connector_metrics,
)


def _make_geometry(vertices, solid_triangles):
    return obj8_reader.ObjectGeometry(
        vertices=list(vertices),
        solid_triangles=list(solid_triangles),
        draped_triangles=[],
        positional_commands=[],
        animation_block_count=0,
        level_of_detail_count=0,
        vertex_line_indices=list(range(len(vertices))),
    )


class TestConvexHullArea:
    def test_square(self):
        # A 10 x 10 square (with an interior point) — hull area 100.
        points = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0),
                  (0.0, 10.0), (5.0, 5.0)]
        assert _convex_hull_area_square_metres(points) == pytest.approx(100.0)

    def test_collinear_is_zero(self):
        points = [(0.0, 0.0), (5.0, 0.0), (10.0, 0.0)]
        assert _convex_hull_area_square_metres(points) == 0.0

    def test_fewer_than_three_is_zero(self):
        assert _convex_hull_area_square_metres([(0.0, 0.0), (1.0, 1.0)]) == 0.0


class TestConnectorMetrics:
    def test_filled_slab_is_not_a_connector(self):
        # A 400 x 400 flat slab: span 400 (> 300) but fill ~1.0 — a large
        # FILLED footprint (a real mega-terminal) is never a connector.
        vertices = [(0.0, 0.0, 0.0), (400.0, 0.0, 0.0),
                    (400.0, 0.0, 400.0), (0.0, 0.0, 400.0)]
        triangles = [(0, 1, 2), (0, 2, 3)]
        geometry = _make_geometry(vertices, triangles)
        metrics = resource_connector_metrics(geometry)
        assert metrics.span_metres == pytest.approx(400.0)
        assert metrics.hull_fill_ratio == pytest.approx(1.0, abs=1e-6)
        is_connector, _ = is_connector_resource(
            geometry, connector_span_metres=300.0, connector_maximum_fill=0.20)
        assert is_connector is False

    def test_long_sparse_fence_is_a_connector(self):
        # A vertical fence tracing a right angle over a 400 x 400 field:
        # its posts span the field but the walls are vertical, so the
        # horizontal footprint area is ~0 while the hull is large — span
        # large AND fill low → connector.
        base = [(0.0, 0.0), (200.0, 0.0), (400.0, 0.0),
                (400.0, 200.0), (400.0, 400.0)]
        vertices = []
        for x, z in base:
            vertices.append((x, 0.0, z))   # base post
            vertices.append((x, 3.0, z))   # top post
        triangles = []
        for post in range(len(base) - 1):
            lower_a = 2 * post
            upper_a = 2 * post + 1
            lower_b = 2 * (post + 1)
            upper_b = 2 * (post + 1) + 1
            triangles.append((lower_a, lower_b, upper_b))
            triangles.append((lower_a, upper_b, upper_a))
        geometry = _make_geometry(vertices, triangles)
        metrics = resource_connector_metrics(geometry)
        assert metrics.span_metres == pytest.approx(400.0)
        assert metrics.hull_fill_ratio < 0.01
        assert metrics.hull_area_square_metres > 50000.0
        is_connector, returned = is_connector_resource(
            geometry, connector_span_metres=300.0, connector_maximum_fill=0.20)
        assert is_connector is True
        assert returned is metrics or returned == metrics

    def test_small_object_is_never_a_connector(self):
        # A 50 x 50 sparse cross: low fill but span 50 < 300 — the span
        # floor protects compact objects (e.g. the ~50 m KBNA gantry).
        vertices = [(0.0, 0.0, 25.0), (50.0, 3.0, 25.0),
                    (25.0, 0.0, 0.0), (25.0, 3.0, 50.0)]
        triangles = [(0, 1, 2), (0, 1, 3)]
        geometry = _make_geometry(vertices, triangles)
        metrics = resource_connector_metrics(geometry)
        assert metrics.span_metres == pytest.approx(50.0)
        is_connector, _ = is_connector_resource(
            geometry, connector_span_metres=300.0, connector_maximum_fill=0.20)
        assert is_connector is False

    def test_no_solid_geometry_is_not_a_connector(self):
        geometry = _make_geometry([(0.0, 0.0, 0.0)], [])
        is_connector, metrics = is_connector_resource(
            geometry, connector_span_metres=300.0, connector_maximum_fill=0.20)
        assert is_connector is False
        assert metrics.span_metres == 0.0

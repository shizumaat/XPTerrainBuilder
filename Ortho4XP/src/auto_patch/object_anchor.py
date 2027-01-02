"""Object pooling, structure partitioning and per-structure offsets.

Contract frozen by workstream W1 (``docs/dsf_object_integration_spec.md``
section 3.3, as amended by A1/A3/A10); implemented in workstream W4.
This module is the heart of the correction and the single most likely
place for a subtle bug — read spec section 2.4 and
``docs/obj8_structure_partition.md`` before writing a line.

The rule that must never be collapsed (spec section 2.4, invariant I-3):

    A structure's ground elevation is a property of the STRUCTURE.
    The y offset applied to a vertex is a property of the
    (structure, object) PAIR, because X-Plane puts each object's
    ``y = 0`` plane at the terrain under THAT object's own anchor::

        delta(S, O) = ground_under(centroid(S)) - ground_under(anchor(O))

When two objects contribute geometry to one structure — the KCLT case,
where walls and roof of one building live in different texture-page
bakes — they receive DIFFERENT deltas, and the walls still meet the roof,
because each delta is measured from its own object's ``y = 0`` plane.
A single per-structure delta is correct only when all contributing
objects share an anchor, and silently tears geometry when they do not.

The pool frame (invariant I-2, partition document section 3 step 1).
All cross-object geometry work happens in ONE local east-north-up frame
per pool, in AUTHORED space:

* Origin: the arithmetic mean of the pool's placement latitudes and
  longitudes.  Axes UNROTATED — the frame is exactly a synthetic
  heading-0 placement at that origin, so
  ``obj8_reader.lonlat_to_local_offset(origin_latitude,
  origin_longitude, 0.0, ...)`` and its inverse ARE the frame maps
  (frame ``x`` = metres east of the origin, frame ``z`` = metres south,
  matching the OBJ8 local convention at heading 0).  A fixed unrotated
  frame is required because workstream W2's audit found axis-aligned
  bounding-box results are not rotation invariant: every pool member
  must be measured against the same axes.
* Horizontal position: each vertex is projected to world
  latitude/longitude through ITS OWN placement
  (``local_offset_to_lonlat``), then into the pool frame.  Two nearby
  world points keep their true separation to well under the weld and
  contact tolerances, whatever their anchors.
* Vertical position: the AUTHORED ``v.y`` — never
  ``terrain(anchor) + v.y``.  The author assembled the parts against a
  common assumed-flat plane; authored space is the frame in which they
  fit.
* Mapping back: a pool-frame centroid ``(x, z)`` returns to
  latitude/longitude through ``local_offset_to_lonlat(origin_latitude,
  origin_longitude, 0.0, x, z)`` — the exact inverse of the frame map.

Everything here is pure: geometry and a sampler in, numbers out, no file
input/output (that is ``object_rebake``'s job).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field as dataclass_field

from . import obj8_partition, obj8_reader
from .obj8_reader import ObjectGeometry, ObjectPlacement

Triangle = tuple[int, int, int]

# Stable phrase carried in the ``skip_reason`` of a structure left at its
# authored elevations because its ground-contact terrain span exceeds
# ``DSF_OBJECT_BAKE_MAX_GROUND_SPAN_M``.  ``post_mesh`` matches on it to
# count the per-airport "left at authored elevations" summary, so the
# reason text and this phrase must stay in lockstep.
GROUND_SPAN_SKIP_REASON_PHRASE = "exceeds the rigid-seat limit"

# Stable phrase opening the ``skip_reason`` of a structure left at its
# authored elevations because the SUPPORTER whose ground it inherits was
# itself skipped (``DSF_OBJECT_SUPPORTER_FATE``, config.py — the HECA
# 2026-07-26 tear diagnosis).  ``post_mesh`` matches on it for the
# per-airport summary count, so the phrase and the reason text built in
# :func:`structure_deltas` must stay in lockstep.
SUPPORTER_FATE_SKIP_REASON_PHRASE = "supporter skipped"

# Stable phrase carried in the ``skip_reason`` of a seating unit left at
# its authored elevations because its required correction never reached
# ``DSF_OBJECT_BAKE_MIN_DELTA_M`` (docs/specs/object-reseat-threshold-
# spec.md section 2.1).  This is NOT a refusal: the unit is fine where
# the author put it, the pack is deliberately not modified, and the
# terrain adapts to it instead (section 2.2's pad requests).
# ``post_mesh`` matches on this phrase for the per-airport summary count,
# so the phrase and the reason text built below must stay in lockstep.
BELOW_BAKE_THRESHOLD_SKIP_REASON_PHRASE = "below_bake_threshold"

# The same phrase TAGGED with the unit it decided about.  A structure all
# of whose clusters fall below the threshold echoes its first cluster's
# reason (that is how supporter fate reaches its inheritors), so the
# per-airport summary would count one unit twice if it matched the bare
# phrase on both.  The plain-structure path carries this tag and the
# cluster path does not, so the two populations add up exactly once.
BELOW_BAKE_THRESHOLD_STRUCTURE_TAG = "below_bake_threshold[structure]"


@dataclass(frozen=True)
class ObjectPool:
    """Objects whose geometry must be partitioned together because their
    placed world footprints interact — a structure may span several of
    them.

    Pooling is by world axis-aligned-bounding-box overlap (transitively,
    with an epsilon margin), NOT by anchor proximity: contact is a
    world-geometry property, and the 41 KCLT terminal-layer objects share
    buildings across anchors 10 metres apart (invariant I-1, amendment
    A10).  Exactly one placement per resource — multi-placement
    definitions are Phase-2-refused upstream (invariant I-4).
    """

    placements: list[ObjectPlacement]
    resolved_paths: dict[str, str]  # resource_path -> file on disk


@dataclass(frozen=True)
class Structure:
    """One rigid unit: a connected component of the contact graph over the
    pooled parts, possibly spanning several objects."""

    triangles_by_resource: dict[str, list[Triangle]]
    surface_area_square_metres: float
    centroid_latitude: float
    centroid_longitude: float
    minimum_base_y_by_resource: dict[str, float]
    is_ground_touching: bool
    # None until Phase 2 has a mesh to sample (footprints never need it).
    ground_span_metres: float | None
    # Amendment A3: large ground span is bake-and-flag, never refuse/split.
    needs_pad: bool
    skip_reason: str | None
    # Set only for structures with no ground-touching part that inherit a
    # supporter's offset (invariant I-8).
    inherited_from_structure_index: int | None
    # The epsilon-contact edges AMONG this structure's parts, as pairs of
    # PART KEYS (a part's key is the lowest pool-frame shared vertex index
    # it touches — see ``object_clusters``).  ``partition_structures``
    # computes the contact graph once and used to throw it away; per-cluster
    # seating (docs/specs/per-cluster-object-seating-spec.md section 3.1)
    # needs those edges again in ``structure_deltas``, and recomputing the
    # narrow phase there would be the one way that phase could breach the
    # build-time budget.  EMPTY means "not available" (a hand-built
    # structure, a pre-clustering partition cache, or a group whose edges
    # could not be verified spanning after the connector split): seating
    # then falls back to the per-STRUCTURE rigid seat, never to a shredded
    # cluster set.
    contact_edges: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class FootCluster:
    """One ground-contact FOOT of a structure: a cluster of solid
    vertices at the structure's own lowest band (project memory
    kbna-gantry-pond-multi-foot-objects).

    Detected in the pool frame by :func:`detect_foot_clusters`;
    ``structure_deltas`` fills the world/mesh fields
    (``latitude``/``longitude``/``ground_metres``/``kept_for_fit``/
    ``residual_metres``) via ``dataclasses.replace`` when the structure
    is foot-anchored."""

    centroid_x: float  # pool frame metres east
    centroid_z: float  # pool frame metres south
    base_y: float  # authored y of the cluster's lowest solid vertex
    base_resource: str  # resource owning that lowest vertex
    contact_points: tuple[tuple[float, float], ...]  # frame (x, z)
    latitude: float | None = None
    longitude: float | None = None
    ground_metres: float | None = None
    # False when the foot's seat target fell more than
    # DSF_OBJECT_FOOT_CONTACT_TOLERANCE_M below the topmost target and
    # was excluded from the rigid fit.
    kept_for_fit: bool = True
    # ``rendered base − ground`` after the fitted rigid offset
    # (positive floats, negative sinks); None until fitted.
    residual_metres: float | None = None


@dataclass(frozen=True)
class FootPadRequest:
    """A per-foot terrain-pad request: after the best rigid offset this
    foot still misses the mesh by more than
    ``DSF_OBJECT_FOOT_PAD_RESIDUAL_M`` — a rigid body cannot seat it,
    only terrain shaped to ``target_ground_metres`` under the foot can.
    Recorded on the decision and written to the post-mesh sidecar; the
    ring itself is built downstream by
    ``object_footprints.foot_pad_rings`` from
    ``contact_parts_lonlat``.
    """

    structure_index: int
    resource_path: str
    latitude: float
    longitude: float
    base_y: float
    residual_metres: float
    target_ground_metres: float
    contact_points_lonlat: tuple[tuple[float, float], ...]  # (lon, lat)
    # The same points GROUPED BY CONTACT PART — the ring builder's real
    # input under the footprint-hugging law (object-reseat-threshold-spec
    # §2.5).  A foot is ONE contact part, so this is a one-element tuple
    # and the foot ring is unchanged; empty means "not grouped" and the
    # builder falls back to the flat point list as a single part.
    contact_parts_lonlat: tuple[tuple[tuple[float, float], ...], ...] = ()


@dataclass(frozen=True)
class ClusterPadRequest:
    """A per-CLUSTER terrain-pad request — the sibling of
    :class:`FootPadRequest` (per-cluster seating spec section 5.3).

    Raised for every maximal connected group of a baked cluster's ground
    parts whose post-seat residual ``|cluster_ground + base_y −
    ground_under(part)|`` exceeds ``DSF_OBJECT_FOOT_PAD_RESIDUAL_M``:
    the rigid seat took the whole cluster as far as one offset can, and
    what is left is terrain's share of the work.  Grouping CONNECTED
    residual parts (rather than one request per part) keeps a sloping
    terminal end as a handful of coherent pads instead of hundreds of
    confetti rings.

    ``over_relief_cap`` marks a group whose required relief exceeds
    ``DSF_OBJECT_PAD_MAX_RELIEF_M``: the pad is inadmissible as-is (spec
    section 5.1 clause 1) and the request is kept as a FINDING carrying
    the measured numbers — the cluster still bakes, the residual is not
    hidden.
    """

    structure_index: int
    cluster_id: int
    resource_path: str
    latitude: float
    longitude: float
    base_y: float
    residual_metres: float
    target_ground_metres: float
    contact_points_lonlat: tuple[tuple[float, float], ...]  # (lon, lat)
    part_count: int = 1
    over_relief_cap: bool = False
    # THE RING LAW's input (object-reseat-threshold-spec §2.5 v2b): the
    # group's GROUND-CONTACT GEOMETRY, one tuple per contact-band
    # TRIANGLE of each part.  Read instead of the flattened list, which
    # is the plan-box audit trail: hulling the whole group bridged water
    # and parking lots between spread-out parts (v2), and hulling each
    # part's plan box left the mega-part rectangles untouched (v2b).
    # Empty means "not grouped" (a hand-built request); the builder then
    # treats the flat list as one part, i.e. the retired hull.
    contact_parts_lonlat: tuple[tuple[tuple[float, float], ...], ...] = ()


@dataclass(frozen=True)
class ClusterSeam:
    """One reported seam of the per-cluster tear audit (spec section
    4.5), in two classes.

    ``kind="cut"`` — a ground-to-ground contact edge the cut law severed:
    ``ground_step_metres`` is the measured ``g(e)`` that justified it and
    ``seam_metres`` the rendered displacement between the two cluster
    seats.  ``kind="bridge"`` — an elevated component contacting several
    clusters (spec section 4.2a): it joined its majority-contact cluster
    and ``seam_metres`` is the residual toward the cluster it left.
    Reported, counted, never averaged across.
    """

    kind: str  # "cut" | "bridge"
    structure_index: int
    cluster_id: int
    other_cluster_id: int
    seam_metres: float
    ground_step_metres: float | None = None
    part_count: int = 0


@dataclass(frozen=True)
class RebakeDecision:
    """Everything ``object_rebake.apply`` needs, and nothing it must
    compute: per-resource, per-vertex y offsets plus the audit trail."""

    structures: list[Structure]
    delta_by_resource_and_vertex: dict[str, dict[int, float]]
    anchor_ground_by_resource: dict[str, float]
    # (resource_path, reason) for resources that must not be baked AT
    # ALL: ``object_rebake.apply`` refuses every resource listed here.
    # A resource where only SOME structures were skipped is not listed —
    # its passing structures' deltas are in
    # ``delta_by_resource_and_vertex`` and bake normally (amendment
    # A21); the skipped structures keep their ``skip_reason`` in
    # ``structures``, which is where per-structure detail comes from.
    skipped: list[tuple[str, str]]
    # Amendment A13: (latitude, longitude, heading_degrees) per resource,
    # so the provenance sidecar can record each object's anchor on fresh
    # bakes (workstream W5's escalation: ``apply`` has no placements).
    anchor_by_resource: dict[str, tuple[float, float, float]] = (
        dataclass_field(default_factory=dict))
    # Per-resource seat NOTE for the provenance sidecar (v2, RULINGS
    # 2026-09-06b law 3: a member seated apart records the family's
    # coalition delta beside its own).  Empty for every other decision.
    seat_note_by_resource: dict[str, str] = (
        dataclass_field(default_factory=dict))
    # Foot re-anchor audit trail: every foot-anchored structure's
    # detected feet (world/mesh fields filled), keyed by index into
    # ``structures``.  Present even when the structure was later
    # A3-skipped, so the seating audit is never blind to a
    # baked-offset object again.
    foot_clusters_by_structure_index: dict[int, tuple[FootCluster, ...]] = (
        dataclass_field(default_factory=dict))
    # Feet the rigid offset could not seat (see FootPadRequest).
    foot_pad_requests: list[FootPadRequest] = (
        dataclass_field(default_factory=list))
    # Per-cluster seating (DSF_OBJECT_CLUSTER_SEATING; all empty when the
    # gate is off).  ``cluster_pad_requests`` is the ClusterPadRequest
    # sibling of the foot requests; ``cluster_seams`` is the tear audit's
    # reported cut/bridge seams; ``cluster_counts`` carries the run
    # record's reporting numbers (clusters, clusters_baked,
    # clusters_refused, cut_edges, bridge_seams).
    cluster_pad_requests: list[ClusterPadRequest] = (
        dataclass_field(default_factory=list))
    cluster_seams: list[ClusterSeam] = (
        dataclass_field(default_factory=list))
    cluster_counts: dict[str, int] = (
        dataclass_field(default_factory=dict))
    # WHICH LAW seated each resource, for the provenance sidecar
    # (docs/specs/basin-rim-flush-seating-spec.md section 2.2 item 5:
    # "decision kind recorded in provenance").  Absent for the generic
    # seating law — a resource with no entry was seated by the
    # median/A3/threshold arithmetic in :func:`structure_deltas`, which
    # is what every entry-less provenance record already means.  The one
    # value in use today is
    # ``object_terrain_assembly.BASIN_RIM_FLUSH_DECISION_KIND``.
    decision_kind_by_resource: dict[str, str] = (
        dataclass_field(default_factory=dict))
    # THE SEAT DATUM ``G`` each resource was seated onto, for the
    # provenance sidecar (docs/specs/basin-group-seat-spec.md §2.5, trap
    # T6: "today no delta survives a restore — the LEMD offsets are
    # already unrecoverable").  Set only by a law that seats a GROUP onto
    # one datum plane (the basin group seat); with it recorded beside the
    # applied delta, a restored pack can still answer what the run
    # decided and whether every member landed on one plane.  Empty for
    # the generic seating law, which has no group datum to name.
    seat_datum_by_resource: dict[str, float] = (
        dataclass_field(default_factory=dict))


@dataclass(frozen=True)
class _PoolFrame:
    """The shared authored-space frame for one pool (module docstring,
    "the pool frame").  ``shared_vertices`` concatenates every included
    object's vertices, each projected through its own placement into the
    unrotated frame with ``y`` = authored ``v.y``;
    ``base_offset_by_resource`` gives each object's slice start, so
    shared index = original index + base offset (the prototype's shared
    index-space idiom)."""

    origin_latitude: float
    origin_longitude: float
    shared_vertices: list[tuple[float, float, float]]
    base_offset_by_resource: dict[str, int]
    resource_of_shared_vertex: list[str]
    included_resources: list[str]
    excluded_resources: list[tuple[str, str]]  # (resource_path, reason)


def _placements_mean_origin(
    placements: list[ObjectPlacement],
) -> tuple[float, float]:
    origin_latitude = sum(
        placement.latitude for placement in placements
    ) / len(placements)
    origin_longitude = sum(
        placement.longitude for placement in placements
    ) / len(placements)
    return origin_latitude, origin_longitude


def _world_point_to_pool_frame(
    origin_latitude: float,
    origin_longitude: float,
    latitude: float,
    longitude: float,
) -> tuple[float, float]:
    """Map a world position into the unrotated pool frame: ``x`` = metres
    east of the origin, ``z`` = metres south (a synthetic heading-0
    placement at the pool origin)."""
    return obj8_reader.lonlat_to_local_offset(
        origin_latitude, origin_longitude, 0.0, latitude, longitude
    )


def _pool_frame_to_world_point(
    origin_latitude: float,
    origin_longitude: float,
    frame_x: float,
    frame_z: float,
) -> tuple[float, float]:
    """Inverse of :func:`_world_point_to_pool_frame`: pool-frame metres
    back to ``(latitude, longitude)``."""
    return obj8_reader.local_offset_to_lonlat(
        origin_latitude, origin_longitude, 0.0, frame_x, frame_z
    )


@dataclass(frozen=True)
class ConnectorMetrics:
    """Footprint metrics that recognise a CONNECTOR object.

    Defect 2026-07-17 (UK payware co-baked airports): scenery packs bake
    a whole airport as many ``.obj`` files sharing one anchor, and among
    them are CONNECTOR meshes — perimeter fences, road/rail networks,
    whole-complex ground slabs — whose base geometry physically touches
    (within the contact epsilon) every real building.  Left in the pool
    they chain all the buildings into one connected structure whose
    convex hull fills the field, burying the real buildings and the
    below-grade tunnels under one airport-sized pad (EGGW building1 was
    2,814,841 m²; EGLL's T5 web 537,939 m²).

    A connector is long AND sparse: a fence or branching road covers only
    a thin sliver of the convex hull it stretches across; a solid terminal
    slab, however large, fills most of its hull.  Both must hold to flag,
    so a genuine large filled terminal is never mistaken for a connector.

    * ``span_metres`` — the larger side of the solid footprint's
      axis-aligned bounding box (the object's own authored horizontal
      frame; span is invariant to translation and, for the elongated
      connectors this targets, dominated by the long axis regardless of
      heading — measuring in the tight authored frame is the conservative
      choice against false positives on a rotated compact building).
    * ``hull_fill_ratio`` — horizontal solid-triangle area ÷ convex-hull
      area of the footprint (0 when the hull is degenerate).
    """

    span_metres: float
    hull_fill_ratio: float
    footprint_area_square_metres: float
    hull_area_square_metres: float


def _convex_hull_area_square_metres(
    points: list[tuple[float, float]],
) -> float:
    """Area of the convex hull of 2-D ``points`` (Andrew's monotone chain
    followed by the shoelace formula).  Zero when the points do not span
    a two-dimensional area (fewer than three, or all collinear)."""
    unique_points = sorted(set(points))
    if len(unique_points) < 3:
        return 0.0

    def cross(
        origin: tuple[float, float],
        first: tuple[float, float],
        second: tuple[float, float],
    ) -> float:
        return (first[0] - origin[0]) * (second[1] - origin[1]) - (
            first[1] - origin[1]
        ) * (second[0] - origin[0])

    lower: list[tuple[float, float]] = []
    for point in unique_points:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0.0:
            lower.pop()
        lower.append(point)
    upper: list[tuple[float, float]] = []
    for point in reversed(unique_points):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0.0:
            upper.pop()
        upper.append(point)
    hull = lower[:-1] + upper[:-1]
    if len(hull) < 3:
        return 0.0
    twice_area = 0.0
    for index in range(len(hull)):
        x1, y1 = hull[index]
        x2, y2 = hull[(index + 1) % len(hull)]
        twice_area += x1 * y2 - x2 * y1
    return abs(twice_area) / 2.0


def resource_connector_metrics(
    geometry: ObjectGeometry,
) -> ConnectorMetrics:
    """Measure one object's solid footprint span and hull-fill ratio.

    Pure: geometry in, numbers out (see :class:`ConnectorMetrics` for the
    defect and the metric definitions).  Works on the object's own
    authored ``(x, z)`` horizontal coordinates — both the footprint area
    and the hull area are rotation-invariant, and the bounding-box span is
    measured in the tight authored frame."""
    solid_triangles = geometry.solid_triangles
    if not solid_triangles:
        return ConnectorMetrics(0.0, 0.0, 0.0, 0.0)
    used_indices = {
        index for triangle in solid_triangles for index in triangle
    }
    x_values = [geometry.vertices[index][0] for index in used_indices]
    z_values = [geometry.vertices[index][2] for index in used_indices]
    span_metres = max(
        max(x_values) - min(x_values), max(z_values) - min(z_values)
    )
    footprint_area = 0.0
    for first, second, third in solid_triangles:
        ax, az = geometry.vertices[first][0], geometry.vertices[first][2]
        bx, bz = geometry.vertices[second][0], geometry.vertices[second][2]
        cx, cz = geometry.vertices[third][0], geometry.vertices[third][2]
        footprint_area += abs(
            (bx - ax) * (cz - az) - (cx - ax) * (bz - az)
        ) / 2.0
    hull_area = _convex_hull_area_square_metres(
        [
            (geometry.vertices[index][0], geometry.vertices[index][2])
            for index in used_indices
        ]
    )
    hull_fill_ratio = (
        footprint_area / hull_area if hull_area > 0.0 else 0.0
    )
    return ConnectorMetrics(
        span_metres=span_metres,
        hull_fill_ratio=hull_fill_ratio,
        footprint_area_square_metres=footprint_area,
        hull_area_square_metres=hull_area,
    )


def is_connector_resource(
    geometry: ObjectGeometry,
    *,
    connector_span_metres: float,
    connector_maximum_fill: float,
) -> tuple[bool, ConnectorMetrics]:
    """Return ``(is_connector, metrics)`` for one object.

    A resource is a CONNECTOR — excluded from building pooling and
    partitioning before weld/contact so it cannot chain real buildings
    into one field-spanning structure — only when BOTH conditions hold:
    its footprint span exceeds ``connector_span_metres`` AND its hull-fill
    ratio is below ``connector_maximum_fill``.  A large but FILLED
    footprint (a real mega-terminal) fails the fill test and is kept."""
    metrics = resource_connector_metrics(geometry)
    is_connector = (
        metrics.span_metres > connector_span_metres
        and metrics.hull_fill_ratio < connector_maximum_fill
    )
    return is_connector, metrics


def _build_pool_frame(
    pool: ObjectPool,
    geometry_by_resource: dict[str, ObjectGeometry],
) -> _PoolFrame:
    """Project every usable object's vertices into the pool frame.

    An object is EXCLUDED (with a reason) when its geometry is missing,
    has no solid triangles, or shares vertices between draped and solid
    triangles — the un-correctable case of invariant I-9.
    ``partition_structures`` simply leaves excluded objects out;
    ``structure_deltas`` records the invariant-I-9 exclusions in
    ``RebakeDecision.skipped``.
    """
    origin_latitude, origin_longitude = _placements_mean_origin(
        pool.placements
    )
    shared_vertices: list[tuple[float, float, float]] = []
    base_offset_by_resource: dict[str, int] = {}
    resource_of_shared_vertex: list[str] = []
    included_resources: list[str] = []
    excluded_resources: list[tuple[str, str]] = []

    for placement in pool.placements:
        resource_path = placement.resource_path
        geometry = geometry_by_resource.get(resource_path)
        if geometry is None:
            excluded_resources.append(
                (resource_path, "no parsed geometry available")
            )
            continue
        if not geometry.solid_triangles:
            excluded_resources.append(
                (resource_path, "no solid triangles")
            )
            continue
        # ``getattr`` keeps this duck-type friendly for test doubles that
        # expose only ``vertices`` / ``solid_triangles``.
        if getattr(geometry, "has_mixed_draped_solid_vertices", False):
            excluded_resources.append(
                (
                    resource_path,
                    "vertices shared between draped and solid triangles "
                    "— un-correctable, refused (invariant I-9)",
                )
            )
            continue
        base_offset_by_resource[resource_path] = len(shared_vertices)
        for local_x, authored_y, local_z in geometry.vertices:
            world_latitude, world_longitude = (
                obj8_reader.local_offset_to_lonlat(
                    placement.latitude,
                    placement.longitude,
                    placement.heading_degrees,
                    local_x,
                    local_z,
                )
            )
            frame_x, frame_z = _world_point_to_pool_frame(
                origin_latitude,
                origin_longitude,
                world_latitude,
                world_longitude,
            )
            shared_vertices.append((frame_x, authored_y, frame_z))
        resource_of_shared_vertex.extend(
            [resource_path] * len(geometry.vertices)
        )
        included_resources.append(resource_path)

    return _PoolFrame(
        origin_latitude=origin_latitude,
        origin_longitude=origin_longitude,
        shared_vertices=shared_vertices,
        base_offset_by_resource=base_offset_by_resource,
        resource_of_shared_vertex=resource_of_shared_vertex,
        included_resources=included_resources,
        excluded_resources=excluded_resources,
    )


def discover_object_pools(
    placements: list[ObjectPlacement],
    resolved_paths: dict[str, str],
    geometry_by_resource: dict[str, ObjectGeometry],
    *,
    epsilon_metres: float,
) -> list[ObjectPool]:
    """Group correction-candidate placements whose placed world
    axis-aligned bounding boxes overlap (transitively, expanded by
    ``epsilon_metres``).

    Candidates only: small, correctly anchored objects — a light mast
    beside a terminal wall — must never be pooled; X-Plane already places
    them right, and correcting the terminal moves it towards the mast,
    not away (partition document, section 3 step 0).  Callers pass only
    correction candidates; reach is NOT re-filtered here.

    The world box of each placement is the horizontal bounding box of
    its SOLID triangles, projected through its own placement.  Because
    the heading rotates the box, all FOUR corners are projected — two
    opposite corners under-cover any rotated box.  Overlap is tested on
    the horizontal (east/south) plane only: an elevated clutter object
    hovering over a ground object must pool with it so the inheritance
    rule (invariant I-8) can see its supporter.

    Pooling coarseness is harmless: parts that never come within the
    contact epsilon stay separate structures regardless of how large
    their pool is.
    """
    if not placements:
        return []
    origin_latitude, origin_longitude = _placements_mean_origin(placements)

    expanded_boxes: list[tuple[float, float, float, float]] = []
    for placement in placements:
        geometry = geometry_by_resource.get(placement.resource_path)
        if geometry is not None and geometry.solid_triangles:
            minimum_x, maximum_x, minimum_z, maximum_z = (
                obj8_reader.horizontal_bounding_box(
                    geometry.vertices, geometry.solid_triangles
                )
            )
            corner_offsets = [
                (minimum_x, minimum_z),
                (minimum_x, maximum_z),
                (maximum_x, minimum_z),
                (maximum_x, maximum_z),
            ]
        else:
            # Degenerate: no solid footprint — a point box at the anchor.
            corner_offsets = [(0.0, 0.0)]
        frame_corner_points = []
        for local_x, local_z in corner_offsets:
            world_latitude, world_longitude = (
                obj8_reader.local_offset_to_lonlat(
                    placement.latitude,
                    placement.longitude,
                    placement.heading_degrees,
                    local_x,
                    local_z,
                )
            )
            frame_corner_points.append(
                _world_point_to_pool_frame(
                    origin_latitude,
                    origin_longitude,
                    world_latitude,
                    world_longitude,
                )
            )
        corner_x_values = [point[0] for point in frame_corner_points]
        corner_z_values = [point[1] for point in frame_corner_points]
        expanded_boxes.append(
            (
                min(corner_x_values) - epsilon_metres,
                max(corner_x_values) + epsilon_metres,
                min(corner_z_values) - epsilon_metres,
                max(corner_z_values) + epsilon_metres,
            )
        )

    parent = list(range(len(placements)))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[left_root] = right_root

    for first_index in range(len(placements)):
        first_box = expanded_boxes[first_index]
        for second_index in range(first_index + 1, len(placements)):
            second_box = expanded_boxes[second_index]
            boxes_overlap = (
                first_box[0] <= second_box[1]
                and second_box[0] <= first_box[1]
                and first_box[2] <= second_box[3]
                and second_box[2] <= first_box[3]
            )
            if boxes_overlap:
                union(first_index, second_index)

    members_by_root: dict[int, list[int]] = defaultdict(list)
    for placement_index in range(len(placements)):
        members_by_root[find(placement_index)].append(placement_index)

    pools: list[ObjectPool] = []
    # Deterministic pool order: by each group's first placement in the
    # caller's input order.
    for members in sorted(members_by_root.values(), key=lambda group: group[0]):
        pool_placements = [placements[index] for index in members]
        pool_resolved_paths = {
            placement.resource_path: resolved_paths[placement.resource_path]
            for placement in pool_placements
            if placement.resource_path in resolved_paths
        }
        pools.append(
            ObjectPool(
                placements=pool_placements,
                resolved_paths=pool_resolved_paths,
            )
        )
    return pools


def _edges_span_group(
    part_indices: list[int],
    group_edges: tuple[tuple[int, int], ...],
    part_key_by_index: list[int],
) -> bool:
    """True when ``group_edges`` is a spanning tree of the group.

    The contact graph is a spanning SUBSET, so a component of ``k``
    parts carries exactly ``k − 1`` of its edges and they connect it.
    Anything else means the group was re-partitioned after the graph was
    built (the connector split) and its restricted edges no longer
    describe its connectivity — per-cluster seating must not cut on
    them (see ``Structure.contact_edges``).
    """
    if len(part_indices) <= 1:
        return not group_edges
    if len(group_edges) != len(part_indices) - 1:
        return False
    index_of_key = {
        part_key_by_index[part_index]: position
        for position, part_index in enumerate(part_indices)
    }
    parent = list(range(len(part_indices)))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for left_key, right_key in group_edges:
        left, right = index_of_key.get(left_key), index_of_key.get(right_key)
        if left is None or right is None:
            return False
        left_root, right_root = find(left), find(right)
        if left_root == right_root:
            return False  # a cycle: cannot be the spanning subset
        parent[left_root] = right_root
    return len({find(node) for node in range(len(part_indices))}) == 1


def partition_structures(
    pool: ObjectPool,
    geometry_by_resource: dict[str, ObjectGeometry],
    *,
    epsilon_metres: float,
) -> list[Structure]:
    """Partition a pool's solid geometry into structures.

    Thin composition over ``obj8_partition`` (amendment A1 — Phases 1 and
    2 MUST share this partition): project every object's vertices into
    the pool frame using its own placement (module docstring, "the pool
    frame"), offset each object's vertex indices into one shared index
    space, ``weld_parts`` → ``contact_graph`` → ``connected_structures``,
    then map back per-object.  Draped triangles are discarded before
    partitioning (invariant I-9); an object with vertices shared between
    draped and solid triangles is excluded entirely (``structure_deltas``
    records it in ``RebakeDecision.skipped``).

    Per-resource triangles carry the ORIGINAL per-object vertex indices
    — downstream, ``object_footprints.structure_ring`` and the rebake
    writer index into each object's own ``geometry.vertices``.

    ``ATTR_LOD`` copies are spatially coincident, so the contact graph
    merges them into one structure by itself; being coincident copies,
    they do not displace the area-weighted centroid either (invariant
    I-12).  Positional commands and ``ANIM`` handling are workstream
    W5's concern.

    Phase 2 fields (``ground_span_metres``, ``needs_pad``,
    ``skip_reason``, ``inherited_from_structure_index``) are left at
    their pre-mesh defaults here; ``structure_deltas`` fills them via
    ``dataclasses.replace``.
    """
    from .config import DSF_OBJECT_ELEVATED_BASE_M

    frame = _build_pool_frame(pool, geometry_by_resource)

    shared_triangles: list[Triangle] = []
    for resource_path in frame.included_resources:
        base_offset = frame.base_offset_by_resource[resource_path]
        geometry = geometry_by_resource[resource_path]
        shared_triangles.extend(
            (
                first_index + base_offset,
                second_index + base_offset,
                third_index + base_offset,
            )
            for first_index, second_index, third_index in (
                geometry.solid_triangles
            )
        )
    if not shared_triangles:
        return []

    parts = obj8_partition.weld_parts(frame.shared_vertices, shared_triangles)
    # ONE vertex array and ONE set of part geometries for the whole
    # partition (perf P3 lane G).  The contact graph, the connector
    # split's re-derivation and the split's reattachment broad phase
    # each used to rebuild both from the raw Python vertex list — the
    # HECA pool's list is ~8 M tuples, and the parts' cached corner
    # arrays, boxes, k-d trees and cell indexes were rebuilt with it.
    # Pure derived data: sharing it changes nothing but who pays.
    import numpy as _numpy

    shared_vertex_array = _numpy.asarray(
        frame.shared_vertices, dtype=_numpy.float64
    )
    part_geometries = [
        obj8_partition._PartGeometry(shared_vertex_array, part)
        for part in parts
    ]
    contact_edges = obj8_partition.contact_graph(
        frame.shared_vertices, parts, epsilon_metres,
        vertex_array=shared_vertex_array,
        part_geometries=part_geometries,
    )
    part_index_groups = obj8_partition.connected_structures(
        len(parts), contact_edges
    )
    # Connector split (2026-07-18, EGGW floating buildings): an
    # airport-scale chained component can never be seated by one rigid
    # offset — re-partition it at its linear connectors so each real
    # building bakes on its own (see the CONNECTOR_SPLIT constants in
    # obj8_partition for the design and the accepted fence-joint cost).
    # ``..._with_edges`` because a split group's connectivity is NOT the
    # pool graph restricted to it — the split re-derives it, and seating
    # needs the re-derived edges (per-cluster seating spec section 3.1;
    # at HECA the split re-partitions exactly the mega-structure the
    # whole spec is about).
    part_index_groups, connector_splits, split_edges_by_group = (
        obj8_partition.split_oversized_components_with_edges(
            frame.shared_vertices, parts, part_index_groups, epsilon_metres,
            vertex_array=shared_vertex_array,
            part_geometries=part_geometries,
        )
    )
    if connector_splits:
        import O4_UI_Utils as UI

        UI.vprint(
            1,
            f"   [object-anchor] connector split: {connector_splits} "
            "oversized chained component(s) re-partitioned at their "
            "linear connectors (fences/barriers) so member buildings "
            "seat individually",
        )

    # Thread the contact edges through to seating (per-cluster seating
    # spec section 3.1): a part's KEY is the lowest shared vertex index it
    # touches, which ``structure_deltas`` reproduces exactly when it
    # re-welds the structure (welding is intra-part), so keys — not the
    # pool's part indices — are what survives the trip.
    part_key_by_index = [
        min(shared_index for triangle in part for shared_index in triangle)
        for part in parts
    ]
    group_of_part: dict[int, int] = {
        part_index: group_index
        for group_index, part_indices in enumerate(part_index_groups)
        for part_index in part_indices
    }
    edges_by_group: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for left, right in sorted(contact_edges):
        left_group = group_of_part.get(left)
        if left_group is not None and left_group == group_of_part.get(right):
            edges_by_group[left_group].append(
                (part_key_by_index[left], part_key_by_index[right])
            )

    structures: list[Structure] = []
    for group_index, part_indices in enumerate(part_index_groups):
        # A component's share of the spanning contact subset is exactly
        # ``len(parts) - 1`` edges AND connects it.  A group the connector
        # split BUILT carries its own re-derived edges instead (the pool
        # graph restricted to it would describe the wrong connectivity).
        # Either way the set is VERIFIED spanning before seating may cut
        # on it; a set that fails becomes empty, and seating falls back
        # to the per-structure rigid seat rather than mis-cutting.
        split_edges = split_edges_by_group[group_index]
        group_edges = tuple(
            (part_key_by_index[left], part_key_by_index[right])
            for left, right in split_edges
        ) if split_edges is not None else tuple(
            edges_by_group.get(group_index, ())
        )
        if not _edges_span_group(part_indices, group_edges, part_key_by_index):
            group_edges = ()
        structure_shared_triangles = [
            triangle
            for part_index in part_indices
            for triangle in parts[part_index]
        ]
        surface_area_square_metres, centroid_x, centroid_z = (
            obj8_reader.area_weighted_centroid(
                frame.shared_vertices, structure_shared_triangles
            )
        )
        centroid_latitude, centroid_longitude = _pool_frame_to_world_point(
            frame.origin_latitude,
            frame.origin_longitude,
            centroid_x,
            centroid_z,
        )

        triangles_by_resource: dict[str, list[Triangle]] = defaultdict(list)
        minimum_base_y_by_resource: dict[str, float] = {}
        for shared_triangle in structure_shared_triangles:
            # All three indices of one triangle come from one object —
            # index offsets are applied per object.
            resource_path = frame.resource_of_shared_vertex[
                shared_triangle[0]
            ]
            base_offset = frame.base_offset_by_resource[resource_path]
            triangles_by_resource[resource_path].append(
                (
                    shared_triangle[0] - base_offset,
                    shared_triangle[1] - base_offset,
                    shared_triangle[2] - base_offset,
                )
            )
            for shared_index in shared_triangle:
                authored_y = frame.shared_vertices[shared_index][1]
                known_minimum = minimum_base_y_by_resource.get(resource_path)
                if known_minimum is None or authored_y < known_minimum:
                    minimum_base_y_by_resource[resource_path] = authored_y

        is_ground_touching = (
            min(minimum_base_y_by_resource.values())
            <= DSF_OBJECT_ELEVATED_BASE_M
        )
        structures.append(
            Structure(
                triangles_by_resource=dict(triangles_by_resource),
                surface_area_square_metres=surface_area_square_metres,
                centroid_latitude=centroid_latitude,
                centroid_longitude=centroid_longitude,
                minimum_base_y_by_resource=minimum_base_y_by_resource,
                is_ground_touching=is_ground_touching,
                ground_span_metres=None,
                needs_pad=False,
                skip_reason=None,
                inherited_from_structure_index=None,
                contact_edges=group_edges,
            )
        )
    return structures

"""The classification rule table (``rules.toml``) as a typed record.

Loaded with ``tomllib`` and checked strictly — an unknown key, a missing
key or a non-numeric threshold refuses, the same discipline as
``law/model.py`` (owner 2026-09-03e: data files that fail loudly).
"""
from __future__ import annotations

import dataclasses as _dc
import tomllib
import typing as _t
from pathlib import Path

__all__ = ["Rules", "RulesError", "load_rules", "DEFAULT_RULES_PATH"]

DEFAULT_RULES_PATH: Path = Path(__file__).resolve().parent / "rules.toml"


class RulesError(ValueError):
    """A rules table failed validation; the message names the key."""


@_dc.dataclass(frozen=True)
class Cells:
    snap_grid_m: float
    min_area_m2: float
    on_tol_m: float
    min_shared_m: float
    opening_grid_m: float


@_dc.dataclass(frozen=True)
class Keyhole:
    deadend_boundary_tol_m: float
    join_tol_m: float
    max_spur_m: float


@_dc.dataclass(frozen=True)
class Corridor:
    max_width_m: float
    runway_shoulder_shared_m: float
    runway_shoulder_max_depth_m: float
    runway_shoulder_max_wrap: float
    runway_shoulder_band: bool
    runway_shoulder_band_end_cap: bool
    taxi_shoulder: bool = True


@_dc.dataclass(frozen=True)
class Junction:
    max_area_m2: float
    route_territory_half_width_m: float
    route_territory_min_fraction: float


@_dc.dataclass(frozen=True)
class Apron:
    route_proximity_m: float
    through_join_tol_m: float
    through_min_len_m: float
    neck_length_m: float
    arm_min_aspect: float
    arm_mouth_max_factor: float
    arm_reread_factor: float
    arm_road_max_width_m: float


@_dc.dataclass(frozen=True)
class OsmTaxiways:
    enabled: bool
    dedup_m: float
    min_len_m: float


@_dc.dataclass(frozen=True)
class Service:
    road_width_m: float
    free_max_width_m: float
    sample_step_m: float
    min_run_m: float
    #: §47 ADDENDUM (owner RULINGS 2026-09-27a (8)): the WALL-CLASS test
    #: and the along-the-road test of ``classify/retaining_wall``.
    retaining_wall_min_height_m: float = 2.0
    retaining_wall_min_length_m: float = 10.0
    retaining_wall_max_width_m: float = 1.0
    retaining_wall_along_fraction: float = 0.8
    retaining_wall_reach_m: float = 8.0
    #: #715 / RULINGS 2026-10-15a (2) A WALL THAT RETAINS ITS OWN HEIGHT
    #: (``airport/wall_class``): slender for its height, and the ground
    #: stepping across it by it — a declared terrace (``airport/road_ramp``).
    retaining_wall_thick_width_per_height: float = 0.5
    retaining_wall_step_min_fraction: float = 0.75
    retaining_wall_step_max_fraction: float = 1.25
    retaining_wall_step_ring_m: float = 3.0
    #: RULINGS 2026-10-20ba (#1158): a retaining wall taller than this cuts
    #: the pavement it crosses (``classify/wall_clip``)
    retaining_wall_clear_step_m: float = 2.0
    #: RULINGS 2026-12-23b: a wall's two sides are two levels past this
    retaining_wall_level_m: float = 0.5
    #: #2054 WHAT A LINE OBJECT IS, by its geometry and texture
    #: (``airport/line_solidity.kind_of``): read by the wall classifier
    #: (a buried solid wall retains, whatever its name) and the edge-line
    #: mint (the rest stand on the upper level)
    line_wire_max_solid_m: float = 0.3
    line_low_barrier_max_solid_m: float = 1.5
    line_retaining_buried_min_m: float = 1.0
    line_elevated_base_m: float = 0.5


@_dc.dataclass(frozen=True)
class OsmRoads:
    enabled: bool
    highways: tuple[str, ...]
    dedup_m: float
    min_len_m: float
    ribbon_highways: tuple[str, ...]
    road_gap_bridge_m: float
    boundary_reach_m: float
    #: #1548: the ``railway=*`` values a source page's rail rung reads
    railways: tuple[str, ...]


@_dc.dataclass(frozen=True)
class Lot:
    min_road_fraction: float
    narrow_road_width_m: float
    min_lot_width_m: float
    max_road_pieces_per_100m: float
    apron_name_tokens: tuple[str, ...]
    through_min_fraction: float
    parking_cover_fraction: float
    apron_cover_fraction: float
    flank_car_park_cover: float
    airside_edge_min_m: float
    mouth_width_factor: float
    road_airside_edge_frac: float


@_dc.dataclass(frozen=True)
class TaxiName:
    tokens: tuple[str, ...]
    unauthored_names: tuple[str, ...]
    designator_max_len: int


@_dc.dataclass(frozen=True)
class Groundside:
    touch_tol_m: float
    requires_terminal: bool
    default_open_role: str
    unclassified_role: str
    road_ribbon_min_aspect: float


@_dc.dataclass(frozen=True)
class TaxiSubrole:
    parallel_max_angle_deg: float
    parallel_min_overlap_frac: float
    primary_max_offset_m: float
    runway_touch_m: float


@_dc.dataclass(frozen=True)
class Leadin:
    ramp_start_trim_m: float
    max_len_m: float


@_dc.dataclass(frozen=True)
class DsfPavement:
    boundary_buffer_m: float
    overlay_fraction: float
    remainder_min_m2: float
    min_area_m2: float


@_dc.dataclass(frozen=True)
class Surfaces:
    graded_codes: tuple[int, ...]


@_dc.dataclass(frozen=True)
class Buildings:
    sources: tuple[str, ...]
    #: §52 (RULINGS 2026-10-04d (3) (b)): a facade wall's attachment must
    #: reach at least this far for its strip to be graded
    facade_strip_min_reach_m: float = 5.0
    #: issue #336 (RULINGS 2026-10-04e (2)): a pad piece wholly outside the
    #: boundary gate is admitted within this distance of it
    pad_gate_near_m: float = 1.0


@_dc.dataclass(frozen=True)
class EdgeLines:
    """#2054: where a pack line object marks a paved level's true edge
    (``classify/edge_line_mint``); what it IS is ``[service]``'s
    (``airport/line_solidity.kind_of``)."""

    host_reach_m: float = 8.0
    station_m: float = 2.0
    step_probe_m: float = 3.0
    step_min_m: float = 0.5
    min_run_m: float = 6.0
    yard_piece_min_m2: float = 50.0
    yard_piece_min_width_m: float = 3.0


@_dc.dataclass(frozen=True)
class CarLots:
    """Owner RULINGS 2026-11-16p (#2114): parked cars mark a lot
    (``classify/car_lot``)."""

    min_cars: int = 3
    link_m: float = 10.0
    car_half_m: float = 2.5
    margin_m: float = 3.0
    road_side_m: float = 3.0
    ground_m: float = 1.0


@_dc.dataclass(frozen=True)
class Rules:
    """Every threshold the scorer reads."""

    cells: Cells
    keyhole: Keyhole
    corridor: Corridor
    junction: Junction
    apron: Apron
    osm_taxiways: OsmTaxiways
    service: Service
    osm_roads: OsmRoads
    lot: Lot
    taxi_name: TaxiName
    groundside: Groundside
    taxi_subrole: TaxiSubrole
    leadin: Leadin
    dsf_pavement: DsfPavement
    surfaces: Surfaces
    buildings: Buildings
    edge_lines: EdgeLines
    car_lots: CarLots


def _build(cls: type, data: _t.Mapping[str, _t.Any], where: str) -> _t.Any:
    fields = {f.name: f for f in _dc.fields(cls)}
    unknown = set(data) - set(fields)
    if unknown:
        raise RulesError(f"{where}: unknown key(s) {sorted(unknown)}")
    kw: dict[str, _t.Any] = {}
    for name, f in fields.items():
        if name not in data:
            raise RulesError(f"{where}.{name}: missing")
        v = data[name]
        t = f.type
        if t == "float" or t is float:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise RulesError(f"{where}.{name}: not a number ({v!r})")
            if v < 0:
                raise RulesError(f"{where}.{name}: negative")
            kw[name] = float(v)
        elif t == "int" or t is int:
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise RulesError(f"{where}.{name}: not a non-negative int ({v!r})")
            kw[name] = v
        elif t == "bool" or t is bool:
            if not isinstance(v, bool):
                raise RulesError(f"{where}.{name}: not a bool ({v!r})")
            kw[name] = v
        elif t == "str" or t is str:
            if not isinstance(v, str) or not v:
                raise RulesError(f"{where}.{name}: not a non-empty string ({v!r})")
            kw[name] = v
        elif t.startswith("tuple[int") if isinstance(t, str) else False:
            if not isinstance(v, list) or not all(isinstance(i, int) for i in v):
                raise RulesError(f"{where}.{name}: not a list of ints")
            kw[name] = tuple(v)
        elif t.startswith("tuple[str") if isinstance(t, str) else False:
            if not isinstance(v, list) or not all(isinstance(i, str) for i in v):
                raise RulesError(f"{where}.{name}: not a list of strings")
            kw[name] = tuple(v)
        else:
            kw[name] = v
    return cls(**kw)


def load_rules(path: str | Path | None = None) -> Rules:
    """Read and validate the table (default: the checked-in one)."""
    p = Path(path) if path else DEFAULT_RULES_PATH
    with open(p, "rb") as fh:
        data = tomllib.load(fh)
    sections = {f.name: f.type for f in _dc.fields(Rules)}
    unknown = set(data) - set(sections)
    if unknown:
        raise RulesError(f"rules.toml: unknown section(s) {sorted(unknown)}")
    kw = {}
    types = {"cells": Cells, "keyhole": Keyhole, "corridor": Corridor,
             "junction": Junction, "apron": Apron,
             "osm_taxiways": OsmTaxiways, "service": Service,
             "osm_roads": OsmRoads, "lot": Lot, "taxi_name": TaxiName,
             "groundside": Groundside, "taxi_subrole": TaxiSubrole,
             "leadin": Leadin, "dsf_pavement": DsfPavement,
             "surfaces": Surfaces, "buildings": Buildings,
             "edge_lines": EdgeLines, "car_lots": CarLots}
    for name, cls in types.items():
        if name not in data:
            raise RulesError(f"rules.toml: missing section [{name}]")
        kw[name] = _build(cls, data[name], name)
    return Rules(**kw)

"""A survey's DEM out of 7.5-minute quad zips, chosen by an inventory.

The ``quad_zip_members`` access strategy (:class:`QuadZipMembersStrategy`,
#2229).  The Montana State Library publishes every lidar survey of the
state -- 112 with a bare-earth DEM, many of them nowhere in USGS 3DEP
(KMSO: USGS lists 1 m tiles over the field that hold no data; the 2019
Missoula survey, QL1, covers it whole) -- as one zip per USGS
7.5-minute quadrangle (``46114h1.zip``), one folder per survey inside
(``<survey>/HFDEM/<quad>_HFDEM.tif``), and an ArcGIS inventory of the
surveys' footprints, quality levels and years.

* **Which survey.**  The inventory (``project_index_url_template``, a
  GeoJSON query over the airport box) lists the surveys whose footprint
  reaches it; a survey counts when its bare-earth DEM is published
  (``project_ready_field`` starts with ``project_ready_prefix``).  The
  surveys covering the airport core (the aerodrome boundary buffered by
  ``footprint_buffer_m``, else the box) at least ``min_project_cover``
  compete, the NEWEST acquisition first (RULINGS 2026-11-19g), the
  better quality level breaking a tie; with none covering, the one that
  covers most (the ladder fills the rest).
* **Which quads.**  The quads of the survey's footprint over the core,
  by arithmetic (the quadrangle code is the grid).
* **What is downloaded.**  Only the survey's DEM member of each quad zip
  (:mod:`elevation_access.remote_zip`: a byte-range read of the zip's
  directory, then of the member), kept in
  ``Elevation_data/_native_tiles/<CODE>/<survey>/`` for every later
  build (:mod:`elevation_access.kept_tiles`).  A download at least
  :data:`~elevation_access.large_download_ask.LARGE_DOWNLOAD_BYTES` is
  ASKED about first (:mod:`elevation_access.large_download_ask`); the
  answer "coarser" declines like a cap.

The kept members are warped by the shared warp, heights in the unit the
``.elv`` declares and the files confirm (``vertical_unit``).
"""

import datetime
import math
import os

import O4_UI_Utils as UI

from elevation_access.base import ProviderUnavailable
from elevation_access.definitions import (
    _coverage_bbox_intersects,
    _parse_float,
)
from elevation_access.discovery import (
    discovery_json_payload,
    raise_transient_discovery_failure,
)
from elevation_access.failures import cap_exceeded_unavailable
from elevation_access.gdal_support import has_gdal
from elevation_access.kept_tiles import kept_tile_if_held, obtain_kept_tile
from elevation_access.large_download_ask import download_allowed
from elevation_access.las_tiles import _las_airport_label, las_core_geometry
from elevation_access.registry import register_access_strategy
from elevation_access.remote_zip import member_entry, member_validator
from elevation_access.vertical_units import _raster_vertical_unit
from elevation_access.warp import (
    _geotiff_has_valid_data,
    warp_vsicurl_sources_to_geotiff,
)

__all__ = [
    "QuadZipMembersStrategy",
]

#: Degrees per side of one 7.5-minute quadrangle.
QUAD_DEGREES = 0.125


def _quad_codes(geometry):
    """The USGS 7.5-minute quadrangle codes (``46114h1``: the 1-degree
    block's south-east corner latitude and west longitude, the row
    ``a``-``h`` counted from the south, the column ``1``-``8`` from the
    east) of every quad ``geometry`` (EPSG:4326, western hemisphere,
    north latitudes) has area in, sorted."""
    (west, south, east, north) = geometry.bounds
    from shapely.geometry import box

    codes = set()
    row = math.floor(south / QUAD_DEGREES)
    while row * QUAD_DEGREES < north:
        column = math.floor(-east / QUAD_DEGREES)
        while column * QUAD_DEGREES < -west:
            cell = box(-(column + 1) * QUAD_DEGREES, row * QUAD_DEGREES,
                       -column * QUAD_DEGREES, (row + 1) * QUAD_DEGREES)
            if geometry.intersection(cell).area > 0.0:
                codes.add("%02d%03d%s%d" % (
                    row // 8, column // 8, "abcdefgh"[row % 8],
                    column % 8 + 1))
            column += 1
        row += 1
    return sorted(codes)


def _survey_rows(definition, payload, core):
    """``[(share, year, quality, name, geometry)]`` of the inventory's
    published surveys reaching ``core``."""
    from shapely.geometry import shape

    name_field = definition.get("project_name_field", "ProjectName")
    year_field = definition.get("project_year_field", "Year_Collected")
    quality_field = definition.get("project_quality_field", "QualityLevel")
    ready_field = definition.get("project_ready_field", "BeDEM")
    ready_prefix = str(definition.get("project_ready_prefix", "Available"))
    rows = []
    for feature in payload.get("features") or ():
        properties = feature.get("properties") or {}
        if not str(properties.get(ready_field) or "").startswith(
                ready_prefix) or not properties.get(name_field):
            continue
        try:
            geometry = shape(feature.get("geometry")).buffer(0)
        except Exception:
            continue
        share = geometry.intersection(core).area / core.area
        if share > 0.0:
            rows.append((share, int(properties.get(year_field) or 0),
                         int(properties.get(quality_field) or 99),
                         str(properties[name_field]), geometry))
    return rows


def _best_survey(definition, rows):
    """The survey the airport takes (module docstring), or ``None``."""
    floor = _parse_float(definition.get("min_project_cover"), default=0.95)
    covering = [row for row in rows if row[0] >= floor]
    if covering:
        return min(covering, key=lambda row: (-row[1], row[2], row[3]))
    return max(rows, key=lambda row: (row[0], row[1])) if rows else None


@register_access_strategy("quad_zip_members")
class QuadZipMembersStrategy:
    """A survey's DEM out of quadrangle zips, chosen by an inventory."""

    # Whole-member downloads: asked for airport boxes, never ring cells.
    supports_wide_area = False

    def _core(self, definition, bounding_box_wgs84):
        from shapely.geometry import box

        core = las_core_geometry(definition)
        return core if core is not None else box(*bounding_box_wgs84)

    def _inventory(self, definition, bounding_box_wgs84):
        import requests

        (west, south, east, north) = bounding_box_wgs84
        url = definition["project_index_url_template"].format(
            west=west, south=south, east=east, north=north)
        description = "%s survey inventory" % definition.get("code")
        try:
            response = requests.get(url, timeout=60)
        except Exception as error:
            raise_transient_discovery_failure(description + " request",
                                              error)
        payload = discovery_json_payload(response, description)
        if isinstance(payload, dict) and payload.get("error"):
            raise_transient_discovery_failure(description,
                                              payload["error"],
                                              answered=True)
        return payload if isinstance(payload, dict) else None

    def discover(self, definition, bounding_box_wgs84):
        if not _coverage_bbox_intersects(definition, bounding_box_wgs84):
            return None
        payload = self._inventory(definition, bounding_box_wgs84)
        if payload is None:
            return None
        core = self._core(definition, bounding_box_wgs84)
        best = _best_survey(definition, _survey_rows(definition, payload,
                                                     core))
        if best is None:
            return None
        (share, year, quality, name, geometry) = best
        return [{"source_id": "%s:%s" % (name, quad), "survey": name,
                 "quad": quad, "year": year, "quality_level": quality,
                 "core_share": round(share, 4)}
                for quad in _quad_codes(geometry.intersection(core))]

    def _members(self, definition, sources):
        """``[(source, url, entry, file_name)]`` of the listed members
        the zips hold (a quad without the survey's member is skipped)."""
        members = []
        for source in sources:
            fields = {"quad": source["quad"], "project": source["survey"]}
            url = definition["quad_zip_url_template"].format(**fields)
            member = definition["quad_member_template"].format(**fields)
            entry = member_entry(url, member)
            if entry is not None:
                members.append((source, url + "#" + member, entry,
                                "%s/%s" % (source["survey"],
                                           os.path.basename(member))))
        return members

    def _allowed(self, definition, members, destination_path):
        """Price the members not kept yet; cap and ask (module docs)."""
        code = definition.get("code")
        needs = sum(entry["compressed_size"]
                    for (_source, _url, entry, name) in members
                    if kept_tile_if_held(definition, name) is None)
        cap = _parse_float(definition.get("max_bytes_per_airport"),
                           default=0.0)
        if cap and needs > cap:
            raise cap_exceeded_unavailable(
                definition, "%.1f GB" % (needs / 1e9), "%.1f GB"
                % (cap / 1e9), "max_bytes_per_airport", destination_path)
        source = members[0][0]
        better = "%s, %s lidar, QL%s, %s m" % (
            source["survey"], source["year"], source["quality_level"],
            definition.get("native_resolution_m", "?"))
        if not download_allowed(code, needs,
                                _las_airport_label(destination_path),
                                better, "coarser elevation"):
            error = ProviderUnavailable(
                "%s: %.0f MB download declined (use coarser data) - "
                "recorded unavailable, not no-coverage"
                % (code, needs / 1e6))
            error.declined_by_cap = True
            error.declined_by_user = True
            raise error

    def fetch(self, definition, bounding_box_wgs84, target_resolution_m,
              destination_path):
        if not has_gdal:
            return None
        sources = self.discover(definition, bounding_box_wgs84)
        members = self._members(definition, sources or ())
        if not members:
            return None
        self._allowed(definition, members, destination_path)
        paths = []
        for (_source, url, entry, name) in members:
            path = obtain_kept_tile(
                definition, url, name, validate=member_validator(entry),
                label=_las_airport_label(destination_path),
                source_extra={"byte_range": (entry["data_offset"],
                                             entry["compressed_size"]),
                              "inflate": entry["inflate"]})
            if path is not None:
                paths.append(path)
        if not paths or not warp_vsicurl_sources_to_geotiff(
                paths, bounding_box_wgs84, target_resolution_m,
                destination_path,
                value_floor_m=float(definition.get("value_floor_m",
                                                   -600.0)),
                vertical_unit=_raster_vertical_unit(definition),
                provider_code=definition.get("code")):
            return None
        if not _geotiff_has_valid_data(destination_path):
            os.remove(destination_path)
            return None
        UI.vprint(2, "   [inset] %s: %s from %d quad member(s)"
                  % (definition.get("code"), members[0][0]["survey"],
                     len(paths)))
        return {
            "provider": definition.get("code"),
            "access_strategy": definition.get("access_strategy"),
            "source_urls": [url for (_s, url, _e, _n) in members],
            "survey": members[0][0]["survey"],
            "survey_year": members[0][0]["year"],
            "quality_level": members[0][0]["quality_level"],
            "native_resolution_m": definition.get("native_resolution_m"),
            "license": definition.get("license"),
            "attribution": definition.get("attribution"),
            "vertical_datum": definition.get("vertical_datum"),
            "fetch_date": datetime.date.today().isoformat(),
            "bounding_box_wgs84": list(bounding_box_wgs84),
            "resolution_m": target_resolution_m,
        }

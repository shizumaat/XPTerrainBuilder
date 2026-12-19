# Environment Agency LIDAR Composite Digital Terrain Model, 1 metre.
#
# Bare-earth lidar composite covering ~99% of England (Scotland, Wales
# and Northern Ireland run separate programmes and are NOT included),
# published twice on the Defra data platform: as 5 km bulk tiles (one
# zip per Ordnance Survey square, a 1 m LZW GeoTIFF in EPSG:27700) and
# as an OGC Web Coverage Service.  The WCS rate limits a client per
# quota -- HTTP 429 on every GetCoverage for hours once tripped (#2394,
# measured 2026-12-07) -- so the tiles come first: each one is
# downloaded ONCE into Elevation_data/_native_tiles/ENGLAND1M/ and every
# inset, ring and band window is read from there.  The WCS answers only
# when the tiles cannot (a box past the tile cap, a failed or
# rate-limited download).

# Detail tier: meter-class data fetched only inside airport bounding
# boxes.
role=airport_inset

# THE COUNTRY RULE (owner RULINGS 2026-10-20bc): ISO 3166-1 alpha-3 codes of
# the airports this provider may serve (apt.dat 1302 country), or GLOBAL.
country=GBR

access_strategy=tile_grid_http

# THE BULK TILES: 5 km squares named by the kilometre reference of their
# south-west corner (SK2530 = E425000 N330000, served as SK23se_DTM_1m.tif
# inside the zip; verified live 2026-12-07).  A square with no data
# answers 404 and is skipped.
tile_url_template=https://environment.data.gov.uk/tiles/collections/survey/lidar_composite_dtm/2022/1/{os_grid_ref}
source_epsg=27700
tile_size_km=5
probe_mode=none
fetch_mode=keep
download_suffix=.zip
zip_member_glob=_dtm_1m.tif
# 16 tiles (~650 MB; a 0.1 degree ring or band cell needs at most 12);
# a wider box (a whole-tile overlay) is asked of the WCS instead.
max_tiles_per_airport=16
fallback_access_strategy=wcs

# THE FALLBACK: the service endpoint, protocol version and coverage
# identifier as published in the WCS GetCapabilities (verified live
# 2026-07-15).
wcs_service_url=https://environment.data.gov.uk/spatialdata/lidar-composite-digital-terrain-model-dtm-1m/wcs
wcs_version=2.0.1
wcs_coverage=13787b9a-26a4-4775-8523-806d13af58fc__Lidar_Composite_Elevation_DTM_1m

# Native ground resolution of the source raster, in metres.
# The Settings picker's name for it (#2395).
display_name=England lidar
native_resolution_m=1

# Cheap pre-filter: England including the Isles of Scilly, stopping at
# the Scottish border.  Airports inside this box but outside the
# English data (the Welsh borders, southern Scotland) come back as
# all-nodata windows (or 404 tiles), recorded as no-coverage.
coverage_bbox=-6.5,49.8,1.9,55.9

# Ordnance Datum Newlyn, the British mainland height datum.
vertical_datum=ODN
license=Open Government Licence v3 (attribution required)
attribution=Environment Agency, LIDAR Composite DTM 1m, Crown copyright

# Never overlaps the North-American inset providers; the value only
# documents intent alongside USGS3DEP (100) and HRDEM (90).
priority=80

enabled=True

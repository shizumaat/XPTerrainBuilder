# Montana State Library lidar (Montana Spatial Data Infrastructure): every
# lidar survey of the state with a published bare-earth DEM.  Issue #2229
# (owner 2026-11-21, 2026-12-09: "Montana has a lot of interesting
# terrain, we want the best available elevation data").
#
# Why this source: USGS 3DEP leaves 84,000 km2 of Montana without a
# published 1 m DEM that MSL's surveys cover (census 2026-12-09, lane
# l2229): at KMSO the USGS 1 m tiles (MT_Statewide_Phase3_2021_B21) are
# listed but hold no data over the field, and the build fell back to the
# 1/3 arc-second DEM of a 1961 survey; the 2019 Missoula survey (QL1,
# 8 pt/m2, 6.4 cm NVA) covers the airport whole.  Also KGFA, KHVR, KGGW
# (void 1 m tiles) and KGTF, KBHK, KMLS, KGDV, KCII, KRED (no 1 m).
#
# Declarative inset provider, parsed by
# src/O4_Airport_Elevation_Insets.py:initialize_elevation_providers_dict.
role=airport_inset

# THE COUNTRY RULE (owner RULINGS 2026-10-20bc).
country=USA

# Strategy: the MSL inventory picks the survey (newest acquisition that
# covers the airport, quality level breaking a tie); its DEM is ONE member
# of each 7.5-minute quad zip, fetched by byte range (KMSO: 207 MB of the
# 2.1 GB quad 46114h1.zip, against 10.4 GB for the survey's mosaic zip)
# and kept in Elevation_data/_native_tiles/MTMSL1M/<survey>/.
access_strategy=quad_zip_members

# The MSL Lidar Inventory, layer 2 "Lidar Projects" (ArcGIS MapServer
# GEOINFO/LidarInventory through MSL's ArcGIS Online proxy, measured
# 2026-12-09): footprints with holes as GeoJSON, ~180 KB at KMSO.
project_index_url_template=https://utility.arcgis.com/usrsvcs/servers/d6a585cb115b48f8a8449a1592909428/rest/services/GEOINFO/LidarInventory/MapServer/2/query?geometry={west},{south},{east},{north}&geometryType=esriGeometryEnvelope&inSR=4326&spatialRel=esriSpatialRelIntersects&outFields=ProjectName,QualityLevel,BeDEM,Year_Collected&returnGeometry=true&outSR=4326&maxAllowableOffset=0.00005&geometryPrecision=6&f=geojson
project_name_field=ProjectName
project_year_field=Year_Collected
project_quality_field=QualityLevel
# A survey counts when its bare-earth DEM is published ("Available for
# Download"); "In Progress" surveys (MT_Statewide_Phase6_D24) carry none.
project_ready_field=BeDEM
project_ready_prefix=Available
# The share of the airport core a survey must cover to compete.
min_project_cover=0.95

# The quad zips and the DEM member inside (hydro-flattened bare earth).
quad_zip_url_template=https://ftpgeoinfo.msl.mt.gov/Data/Spatial/MSDI/Elevation/Lidar/Quads/{quad}.zip
quad_member_template={project}/HFDEM/{quad}_HFDEM.tif

# THE SURGICAL CORE: only the quads of the aerodrome boundary buffered by
# this many metres are fetched; the rest of the inset box is the next
# ladder rung (USGS 1/9" / 1/3"), assembled around it.
footprint_buffer_m=300

# The quad members are re-gridded by MSL to NAD83(2011) / Montana State
# Plane, METRES, NAVD88 metres (46114h1_HFDEM.tif.xml: VERTCS NAVD_1988,
# UNIT Meter; values 939-1186 over the Missoula quad), whatever the
# survey's native units (MISSOULA_2019: US feet).  A member whose CRS
# declares another vertical unit is refused by the shared warp.
vertical_unit=m
vertical_datum=NAVD88
native_resolution_m=1

# Per-airport cap on the members to download (compressed); over it the
# provider is SKIPPED and recorded unavailable, never no-coverage.  Below
# it, a download of 100 MB or more is ASKED about first (#2229).
max_bytes_per_airport=2000000000

# Montana, with the quads that straddle its borders.
coverage_bbox=-116.10,44.35,-104.00,49.05

publication_date=2025-04
license=Montana State Library public data (no use restriction published)
license_note=Public download, no use restriction published; not charged for, not redistributed as data (owner RULINGS 2026-09-30aw)
attribution=Montana State Library, Montana Lidar Inventory (survey vendors per project)

# A GLOBAL LADDER MEMBER (spec us-holder-providers §1): a rung of the
# USGS3DEP ladder over Montana, after USGS 1 m and its OPR / point-cloud
# rungs at the same resolution (priority 90 < 100) and before the USGS
# 1/9" (3 m) and 1/3" (10 m) layers.  A ladder-delivered inset re-asks
# the finer USGS rungs on the build-time re-check, so USGS 3DEP Phase 6
# (in progress over KMSO, 2026-12) takes over when it publishes.
ladder_member=True
priority=90
enabled=True

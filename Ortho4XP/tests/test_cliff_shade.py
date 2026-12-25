"""Cliff overlay over the photo's shadow (#2102), on a synthetic photo.

A flat plain with a north-south wall in the middle; the photo is one ZL16
texture whose pixels the test paints: lit everywhere, or with a shadow band
at the wall's west foot, or a dark patch far from it."""
import dataclasses
import math

import numpy
import O4_Cliff_Faces as FACES
import O4_Cliff_Photos as PHOTOS
import O4_Cliff_Shade as SHADE
import O4_Geo_Utils as GEO
import pytest

LAT0, LON0 = 38.0, 13.0
ZL = 16
LOOSE = dataclasses.replace(FACES.CliffParams(), min_area_m2=100.0,
                            slope_lo=58.0, slope_hi=68.0)
CELL = 30.0
N = 40                      # cells a side: 1200 m
WALL = 20                   # the wall is cell column WALL


def _mesh(height=200.0):
    xs = numpy.arange(N + 1) * CELL
    gx, gy = numpy.meshgrid(xs, xs)
    z = numpy.where(gx > xs[WALL], height, 0.0)
    xyz = numpy.stack((gx.ravel(), gy.ravel(), z.ravel()), 1)
    tris = []
    for j in range(N):
        for i in range(N):
            a = j * (N + 1) + i
            tris += [(a, a + 1, a + N + 2), (a, a + N + 2, a + N + 1)]
    k = math.radians(1) * FACES.EARTH_RADIUS_M
    lon = LON0 + 0.3 + xyz[:, 0] / (k * math.cos(math.radians(LAT0 + 0.5)))
    lat = LAT0 + 0.3 + xyz[:, 1] / k
    return xyz, numpy.array(tris), numpy.stack((lon, lat), 1)


XYZ, TRIS, LONLAT = _mesh()
LAND = numpy.ones(len(TRIS), bool)
ATTRS = (*GEO.wgs84_to_orthogrid(LAT0 + 0.3, LON0 + 0.3, ZL), ZL, "BI")
LAYOUT = FACES.find_cliff_layout(XYZ, TRIS, LAND, LOOSE)
PX = 256


def _photo(dark_x=None, value=150.0, dark=20.0):
    """A PX square photo, ``value`` grey; ``dark`` grey where the plain's
    x (m) is in ``dark_x`` = (lo, hi), across the whole y range."""
    img = numpy.full((PX, PX, 3), value)
    if dark_x is not None:
        k = math.radians(1) * FACES.EARTH_RADIUS_M
        cos = math.cos(math.radians(LAT0 + 0.5))
        pts = numpy.array([[LON0 + 0.3 + x / (k * cos), LAT0 + 0.3]
                           for x in dark_x])
        c0, c1 = PHOTOS.photo_pixel_coords(pts, ATTRS, PX)[:, 0]
        img[:, int(round(c0)):int(round(c1)) + 1] = dark
    return img.astype(numpy.uint8)


def _run(img, layout=LAYOUT):
    return SHADE.shadow_alpha(layout, XYZ, LONLAT, TRIS, LAND,
                              lambda pts: [ATTRS] * len(pts),
                              lambda attrs: img)


def _x_of_alpha(extra):
    """The plain's x (m) of nodes with extra opacity."""
    return XYZ[extra > 0, 0]


def test_photo_covers_the_mesh():
    px = PHOTOS.photo_pixel_coords(LONLAT, ATTRS, PX)
    assert px.min() > 0 and px.max() < PX


def test_lit_photo_changes_nothing():
    extra, stats = _run(_photo())
    assert extra is None and stats.extension_m == []
    assert stats.median == pytest.approx(150, abs=1)


def test_shadow_at_the_wall_foot_carries_the_overlay_and_ramps_out():
    wall_x = WALL * CELL
    extra, stats = _run(_photo(dark_x=(wall_x - 240, wall_x)))
    assert extra is not None and len(stats.extension_m) == 1
    reach = stats.extension_m[0]
    assert 240 <= reach <= 240 + SHADE.RAMP_M + CELL
    xs = XYZ[:, 0]
    inside = (xs > wall_x - 200) & (xs < wall_x - 40)
    assert extra[inside].min() == pytest.approx(1.0)
    assert _x_of_alpha(extra).min() >= wall_x - 240 - SHADE.RAMP_M - 1
    # the soft end: some nodes between 0 and 1 just past the dark band
    edge = (xs < wall_x - 240) & (extra > 0)
    assert edge.any() and extra[edge].max() < 1.0
    lay = FACES.find_cliff_layout(XYZ, TRIS, LAND, LOOSE, extra_alpha=extra)
    assert len(lay.tris) > len(LAYOUT.tris)
    assert set(LAYOUT.tris.tolist()) <= set(lay.tris.tolist())
    assert len(lay.region_tris) == len(LAYOUT.region_tris)


def test_dark_is_relative_to_the_tile():
    wall_x = WALL * CELL
    bright = _run(_photo(dark_x=(wall_x - 240, wall_x)))[0]
    dim = _run(_photo(dark_x=(wall_x - 240, wall_x), value=60, dark=8))[0]
    numpy.testing.assert_allclose(bright, dim, atol=1e-9)
    # 60 grey is "dark" against nothing: a uniformly dim tile is lit
    assert _run(_photo(value=60))[0] is None


def test_dark_patch_away_from_the_wall_is_left_alone():
    extra, _stats = _run(_photo(dark_x=(30, 200)))
    assert extra is None


def test_dark_ground_on_top_of_the_cliff_is_not_its_shadow():
    # dark land ABOVE the rim (a bluff's vegetation, an airfield on top):
    # the plain east of the wall is 200 m up; nothing is carried there
    wall_x = WALL * CELL
    extra, _stats = _run(_photo(dark_x=(wall_x, wall_x + 300)))
    top = XYZ[:, 2] > 100
    assert extra is None or extra[top].max() == 0


def test_reach_is_capped():
    wall_x = WALL * CELL
    extra, stats = _run(_photo(dark_x=(0, wall_x)))
    assert stats.extension_m[0] <= SHADE.REACH_M + SHADE.RAMP_M
    assert extra[XYZ[:, 0] < wall_x - SHADE.REACH_M - SHADE.RAMP_M].max() == 0
    assert extra[XYZ[:, 0] == wall_x - 300].min() == pytest.approx(1.0)


def test_no_photo_no_extension():
    extra, stats = SHADE.shadow_alpha(LAYOUT, XYZ, LONLAT, TRIS, LAND,
                                      lambda pts: [ATTRS] * len(pts),
                                      lambda attrs: None)
    assert extra is None and stats.photos == 0


def _with_sun(monkeypatch, east, north):
    import O4_Cliff_Sun as SUN
    monkeypatch.setattr(SUN, "sun_direction",
                        lambda *a: numpy.array((east, north), float))


def test_dark_wall_facing_the_sun_is_rock_not_shadow(monkeypatch):
    # the wall climbs eastward, so its face looks WEST; a sun in the west
    # lights it, and its darkness is its material (LPPD 2026-11-18)
    _with_sun(monkeypatch, -1.0, 0.0)
    wall_x = WALL * CELL
    extra, stats = _run(_photo(dark_x=(wall_x - 240, wall_x + CELL)))
    assert extra is None
    assert stats.rock_regions == [0]
    assert stats.sun_azimuth == pytest.approx(270.0)
    assert "dark rock" in stats.line()


def test_dark_wall_turned_from_the_sun_is_still_its_shadow(monkeypatch):
    _with_sun(monkeypatch, 1.0, 0.0)
    wall_x = WALL * CELL
    extra, stats = _run(_photo(dark_x=(wall_x - 240, wall_x + CELL)))
    assert extra is not None and stats.rock_regions == []
    assert extra[(XYZ[:, 0] > wall_x - 200) & (XYZ[:, 0] < wall_x - 40)
                 ].min() == pytest.approx(1.0)


def test_lit_wall_facing_the_sun_keeps_its_overlay(monkeypatch):
    _with_sun(monkeypatch, -1.0, 0.0)
    _extra, stats = _run(_photo())
    assert stats.rock_regions == []


def test_flat_plain_reads_no_sun():
    wall_x = WALL * CELL
    _extra, stats = _run(_photo(dark_x=(wall_x - 240, wall_x)))
    assert not math.isfinite(stats.sun_azimuth)
    assert "no sun" in stats.line()


def _hides(xyz, carried):
    """The verdict on the one cliff of ``xyz``, ``carried`` (n,) in shadow."""
    extra = carried.astype(float)
    layout = FACES.find_cliff_layout(xyz, TRIS, LAND, LOOSE,
                                     extra_alpha=numpy.ones(len(xyz)))
    assert len(layout.region_tris) == 1
    return SHADE.hides_smooth_ground(layout, xyz, TRIS, extra,
                                     LOOSE.slope_lo).tolist()


def _graded(share, ribs=0.0):
    """Steep on the first ``share`` of the rows, a smooth slope beyond;
    ``ribs`` metres of rib along the slope."""
    xyz = XYZ.copy()
    row = numpy.arange(len(XYZ)) // (N + 1)
    step = numpy.ptp(XYZ[:, 1]) / N
    wall = int(share * N)
    xyz[:, 2] = step * (4.0 * numpy.minimum(row, wall)
                        + 0.4 * numpy.maximum(row - wall, 0))
    xyz[:, 2] += ribs * (numpy.arange(len(XYZ)) % (N + 1) % 4 < 2)
    return xyz, row >= wall


def test_a_shadow_hides_smooth_ground_but_draws_ribs():
    assert _hides(*_graded(0.4)) == [True]
    assert _hides(*_graded(0.4, ribs=60.0)) == [False]


def test_a_shadow_must_be_the_size_a_cliff_casts():
    (xyz, foot) = _graded(0.4)
    assert _hides(xyz, 0 * foot) == [False]
    assert _hides(*_graded(0.05)) == [False]

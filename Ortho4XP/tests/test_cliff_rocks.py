"""The rocks the photo does not show (#2358): the photo is compared with
the sea round the ring, and only a rock it cannot tell is drawn."""
import functools
import os

import numpy
import O4_Cliff_DSF as CLIFF
import O4_Cliff_Faces as FACES
import O4_Cliff_Photos as PHOTOS
import O4_Cliff_Rocks as ROCKS
import O4_DDS_Encode as ENC
import O4_Geo_Utils as GEO
import pytest
import shapely

LAT, LON, ZL, PX = 38, 13, 16, 4096
ATTRS = (*GEO.wgs84_to_orthogrid(LAT + 0.3, LON + 0.3, ZL), ZL, "BI")
RING = shapely.box(0.3, 0.3, 0.3004, 0.3004)
WATER = numpy.array([[(0.28, 0.28), (0.32, 0.28), (0.32, 0.32)],
                     [(0.28, 0.28), (0.32, 0.32), (0.28, 0.32)]])
TILE = type("Tile", (), {"lat": LAT, "lon": LON, "mesh_zl": ZL})


def _photo(sea, rock):
    """A photo of ``sea`` luma, ``rock`` inside the ring (two values: the
    ring's west and east halves)."""
    rng = numpy.random.default_rng(1)
    image = rng.choice(numpy.atleast_1d(sea), (PX, PX)).astype(numpy.uint8)
    (west, south, east, north) = RING.bounds
    corners = numpy.array([(west + LON, north + LAT), (east + LON, south + LAT)])
    (c0, r0), (c1, r1) = PHOTOS.photo_pixel_coords(
        corners, ATTRS, PX).astype(int)
    middle = (c0 + c1) // 2
    image[r0 - 1:r1 + 2, c0 - 1:middle] = rock[0]
    image[r0 - 1:r1 + 2, middle:c1 + 2] = rock[-1]
    return image


def _taken(image, rings=(RING,), shelf=None):
    product = {"rings": list(rings), "to_land": shelf or shapely.Polygon()}
    water = WATER if shelf is None else WATER[:0]
    return ROCKS.photoless_rocks(
        TILE, product, water,
        {GEO.wgs84_to_orthogrid(LAT + 0.3, LON + 0.3, ZL): ATTRS}, ZL,
        lambda attrs: image)


@pytest.mark.parametrize("sea, rock, taken", [
    ((46, 48), (47,), True),         # plain sea over the rock
    ((36, 60), (38,), True),         # the cliff's shadow over both
    ((46, 48), (120,), False),       # a pale rock
    ((30, 48), (47, 60), False),     # a lit side brighter than the sea
    ((90, 230), (40, 110), False),   # a dark rock in surf, lit and dark
])
def test_only_a_rock_the_photo_cannot_tell_is_taken(sea, rock, taken):
    assert bool(_taken(_photo(sea, rock))) is taken


def test_the_shelf_drawn_as_land_is_the_sea_round_the_rock():
    shelf = shapely.box(0.28, 0.28, 0.32, 0.32)
    assert _taken(_photo((46, 48), (47,)), shelf=shelf) == [RING]


def test_a_rock_whose_photo_is_not_held_is_named(capsys):
    assert _taken(None) == []
    assert "38.3002,13.3002 (photo not held)" in capsys.readouterr().out


def test_the_opacity_fades_from_the_ring_to_the_waterline():
    xy = numpy.array([(0.3002, 0.3002), (0.3005, 0.3002), (0.3002, 0.3005),
                      (0.3006, 0.3006)])
    tri_idx = numpy.array([(0, 1, 2), (1, 3, 2)])
    alpha, tris = ROCKS.rock_alpha([RING], xy, numpy.array(
        (3.0, 1.25, 0.0, 2.0)), tri_idx)
    assert alpha.tolist() == [1.0, 0.5, 0.0, 0.0]
    assert tris.tolist() == [True, False]


def _dome(height):
    """A (7 x 7) grid over the ring, ``height`` inside it, 0 outside."""
    step = numpy.linspace(0.2998, 0.3006, 7)
    (x, y) = numpy.meshgrid(step, step)
    nodes = numpy.zeros((49, 5))
    nodes[:, 0], nodes[:, 1] = x.ravel() + LON, y.ravel() + LAT
    nodes[ROCKS.inside_ring(RING, nodes[:, :2] - (LON, LAT)), 2] = height
    tris = [t for j in range(6) for i in range(6) for a in (7 * j + i,)
            for t in ((a, a + 1, a + 8), (a, a + 8, a + 7))]
    return nodes, numpy.array(tris)


def _layout(monkeypatch, rings, image):
    (nodes, tris) = _dome(3.0)
    tile = TILE()
    tile._lidar_shoreline = {"rings": rings, "to_land": shapely.Polygon()}
    monkeypatch.setattr(PHOTOS, "luma_reader", lambda t: lambda attrs: image)
    tri_idx = numpy.concatenate((tris, [(49, 50, 51), (49, 51, 52)]))
    sea = numpy.zeros((4, 5))
    sea[:, :2] = numpy.array([(0.28, 0.28), (0.32, 0.28), (0.32, 0.32),
                              (0.28, 0.32)]) + (LON, LAT)
    nodes = numpy.concatenate((nodes, sea))
    land = numpy.arange(len(tri_idx)) < len(tris)
    xyz = FACES.local_metres(*nodes[:, :3].T, LAT, LON)
    on_rock = CLIFF._on_rock(tile, nodes, tri_idx)
    if on_rock is None:
        return None
    (alpha, whole) = CLIFF._over_rocks(
        tile, nodes, tri_idx, land,
        {GEO.wgs84_to_orthogrid(LAT + 0.3, LON + 0.3, ZL): ATTRS})
    if alpha is None:
        return None
    return FACES.find_cliff_layout(xyz, tri_idx, land & whole,
                                   extra_alpha=alpha, on_rock=on_rock,
                                   whole=whole)


def test_a_gentle_rock_is_drawn_whole(monkeypatch):
    run = functools.partial(_layout, monkeypatch)
    layout = run([RING], _photo((46, 48), (47,)))
    assert len(layout.region_tris) == 1 and layout.alpha.max() == 1.0
    assert run([RING], _photo((46, 48), (120,))) is None
    assert run([], _photo((46, 48), (47,))) is None


def test_the_full_photo_is_read_and_a_placeholder_never_is(tmp_path,
                                                           monkeypatch):
    import O4_Imagery_Placeholder as PLACEHOLDER
    from PIL import Image
    Image.new("RGB", (64, 64), (90, 90, 90)).save(tmp_path / "full.jpg")
    asked = []

    def jpeg(tile, attrs, drop=None):
        asked.append(drop)
        return str(tmp_path / attrs)
    monkeypatch.setattr(PHOTOS, "_jpeg_path", jpeg)
    monkeypatch.setattr(PHOTOS, "_downloads_on", lambda: True)
    monkeypatch.setattr(PLACEHOLDER, "drop", lambda tile: 3)
    read = PHOTOS.luma_reader(TILE())
    assert read("full.jpg").shape == (64, 64)
    assert read("absent.jpg") is None and asked == [0, 0]


class _Tile:
    def __init__(self, build_dir):
        self.build_dir = build_dir


def test_reader_reads_the_jpeg_whatever_the_folder_holds(tmp_path,
                                                          monkeypatch):
    # #2308: a rebuilt folder holds the converted texture; the first build
    # of a fresh folder does not.  Both read the same pixels: the JPEG.
    import O4_File_Names as FNAMES
    from PIL import Image
    jpeg = tmp_path / "photo.jpg"
    Image.fromarray(numpy.full((4096, 4096, 3), 90, numpy.uint8)).save(jpeg)
    monkeypatch.setattr(PHOTOS, "_jpeg_path", lambda tile, attrs: str(jpeg))
    fresh = PHOTOS.photo_reader(_Tile(str(tmp_path)), fetch=False)(ATTRS)
    os.makedirs(tmp_path / "textures")
    ENC.encode_file(numpy.full((1024, 1024, 3), 200, numpy.uint8), "bc1",
                    str(tmp_path / "textures" /
                        FNAMES.dds_file_name_from_attributes(*ATTRS)))
    rebuilt = PHOTOS.photo_reader(_Tile(str(tmp_path)), fetch=False)(ATTRS)
    assert fresh.shape == (PHOTOS.SAMPLE_PX, PHOTOS.SAMPLE_PX, 3)
    assert numpy.array_equal(fresh, rebuilt)
    monkeypatch.setattr(PHOTOS, "_jpeg_path",
                        lambda tile, attrs: str(tmp_path / "absent.jpg"))
    assert PHOTOS.photo_reader(_Tile(str(tmp_path)), fetch=False)(ATTRS) \
        is None


def test_reader_falls_back_to_the_jpeg_and_never_fetches_when_told(
        tmp_path, monkeypatch):
    from PIL import Image
    jpeg = tmp_path / "photo.jpg"
    Image.fromarray(numpy.full((4096, 4096, 3), 90, numpy.uint8)).save(jpeg)
    monkeypatch.setattr(PHOTOS, "_jpeg_path", lambda tile, attrs: str(jpeg))
    read = PHOTOS.photo_reader(_Tile(str(tmp_path)), fetch=False)
    got = read(ATTRS)
    assert got.shape == (PHOTOS.SAMPLE_PX, PHOTOS.SAMPLE_PX, 3)
    assert abs(int(got.mean()) - 90) <= 2
    import O4_Imagery_Utils as IMG

    def _no_fetch(*_a, **_k):
        raise AssertionError("fetched")
    monkeypatch.setattr(IMG, "build_jpeg_ortho", _no_fetch)
    monkeypatch.setattr(PHOTOS, "_jpeg_path",
                        lambda tile, attrs: str(tmp_path / "absent.jpg"))
    assert read(ATTRS) is None


def test_a_point_reads_the_photos_colour_round_it():
    photo = numpy.zeros((256, 256, 3), numpy.uint8)
    photo[:, 128:] = (200, 100, 50)
    reads = []
    colours = PHOTOS.PhotoColours(
        lambda points: [ATTRS] * (len(points) - 1) + [None],
        lambda attrs: reads.append(attrs) or photo)
    (lat, lon) = GEO.gtile_to_wgs84(*ATTRS[:3])
    wide = 16 * 360 / 2 ** ZL
    got = colours.at(numpy.array([(lon + wide * part, lat - wide / 3)
                                  for part in (0.1, 0.5, 0.9, 0.9)]))
    assert got[0].max() < 1 and got[2].tolist() == pytest.approx(
        [200, 100, 50], abs=1)
    assert 60 < got[1, 0] < 140 and numpy.isnan(got[3]).all()
    assert reads == [ATTRS]

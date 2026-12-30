"""Cliff faces (#2096): the layout, the texture algorithms, the DSF band.

Synthetic meshes only: a flat grid with one column of cells raised into a
near-vertical wall."""
import array
import dataclasses
import struct

import numpy
import O4_Cliff_DSF as CLIFF
import O4_Cliff_Faces as FACES
import O4_Cliff_Geology as GEOLOGY  # noqa: E402
import O4_Cliff_Photos as PHOTOS
import O4_Cliff_Texture as TEX
import O4_DSF_Pools as POOLS
import pytest

LOOSE = dataclasses.replace(FACES.CliffParams(), min_area_m2=100.0)


def _wall_mesh(height=200.0, n=12, cell=30.0):
    """``n`` x ``n`` cells; the east half is ``height`` m higher, so the
    middle column of cells is a ~80 degree wall for 30 m cells."""
    xs = numpy.arange(n + 1) * cell
    gx, gy = numpy.meshgrid(xs, xs)
    z = numpy.where(gx > xs[n // 2], height, 0.0)
    xyz = numpy.stack((gx.ravel(), gy.ravel(), z.ravel()), 1)
    tris = []
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            tris += [(a, a + 1, a + n + 2), (a, a + n + 2, a + n + 1)]
    return xyz, numpy.array(tris)


def _steep(xyz, tris, above=60.0):
    return set(numpy.nonzero(FACES.triangle_slopes(xyz, tris)[0] > above)[0]
               .tolist())


def test_wall_is_one_region_with_one_face_chart():
    xyz, tris = _wall_mesh()
    lay = FACES.find_cliff_layout(xyz, tris, numpy.ones(len(tris), bool),
                                  LOOSE)
    assert len(lay.region_area) == 1
    steep = _steep(xyz, tris)
    assert steep <= set(lay.tris.tolist())
    face = {int(c) for t, c in zip(lay.tris, lay.chart, strict=True)
            if t in steep}
    assert len(face) == 1
    u, v = lay.chart_axes[face.pop()]
    assert abs(abs(u[1]) - 1) < 1e-6      # along the wall (north)
    assert v[2] > 0.1                     # up the wall
    assert lay.alpha[tris[min(steep)]].min() == pytest.approx(1.0)
    assert lay.alpha[0] == 0.0            # far from it: photo only


def test_face_chart_keeps_lengths():
    xyz, tris = _wall_mesh()
    lay = FACES.find_cliff_layout(xyz, tris, numpy.ones(len(tris), bool),
                                  LOOSE)
    t = min(_steep(xyz, tris))
    chart = int(lay.chart[list(lay.tris).index(t)])
    p = xyz[tris[t]]
    uv = lay.chart_uv(chart, p, 1.0)
    for i, j in ((0, 1), (1, 2), (2, 0)):
        assert numpy.linalg.norm(uv[i] - uv[j]) == pytest.approx(
            numpy.linalg.norm(p[i] - p[j]), rel=1e-6)


def test_gentle_mesh_and_water_have_no_overlay():
    xyz, tris = _wall_mesh(height=20.0)
    lay = FACES.find_cliff_layout(xyz, tris, numpy.ones(len(tris), bool))
    assert len(lay.tris) == 0 and not lay.alpha.any()
    xyz, tris = _wall_mesh()
    lay = FACES.find_cliff_layout(xyz, tris, numpy.zeros(len(tris), bool),
                                  LOOSE)
    assert len(lay.tris) == 0


def test_small_regions_stay_photo():
    xyz, tris = _wall_mesh()
    lay = FACES.find_cliff_layout(
        xyz, tris, numpy.ones(len(tris), bool),
        dataclasses.replace(LOOSE, min_area_m2=1e9))
    assert len(lay.tris) == 0 and lay.dropped_regions == 1


def test_a_broken_rim_counts_as_one_cliff():
    (xyz, tris) = _wall_mesh()
    for row in (4, 8):                  # two gullies: the wall in 3 pieces
        xyz[row * 13:row * 13 + 13, 2] = 0.0
        xyz[row * 13 + 7:row * 13 + 13, 2] = numpy.linspace(10.0, 60.0, 6)
    land = numpy.ones(len(tris), bool)
    centre = xyz[tris].mean(axis=1)
    land &= (abs(centre[:, 1] - 120) > 30) & (abs(centre[:, 1] - 240) > 30)
    (params, pick) = (dataclasses.replace(LOOSE, min_area_m2=0.0),
                      lambda p: FACES.find_cliff_layout(xyz, tris, land, p))
    pieces = pick(params).region_area
    assert len(pieces) == 3
    floor = dataclasses.replace(params, min_area_m2=0.9 * sum(pieces))
    assert not pick(floor).region_area                       # each too small
    assert not pick(dataclasses.replace(floor, join_m=30.0)).region_area
    assert pick(dataclasses.replace(floor, join_m=100.0)).region_area \
        == pieces


def test_lab_round_trip():
    rgb = numpy.random.default_rng(1).integers(0, 256, (50, 3)).astype(
        numpy.uint8)
    back = TEX._lab_to_srgb(TEX._srgb_to_lab(rgb))
    assert numpy.abs(back.astype(int) - rgb).max() <= 1


def test_match_lab_moves_the_statistics():
    rgb = numpy.random.default_rng(2).integers(60, 200, (64, 64, 3)).astype(
        numpy.uint8)
    out = TEX._match_lab(rgb, (55.0, 5.0, 12.0), (8.0, 2.0, 3.0))
    lab = TEX._srgb_to_lab(out).reshape(-1, 3)
    assert numpy.allclose(lab.mean(0), (55, 5, 12), atol=1.0)
    assert numpy.allclose(lab.std(0), (8, 2, 3), atol=1.0)


def test_a_dark_crack_is_a_groove():
    """Its left wall faces right, its lower wall up; flat rock faces out."""
    rock = numpy.full((64, 64, 3), 150, numpy.uint8)
    rock[:, 30:33] = 60
    normal = TEX.bumps(rock)[32].astype(int)
    assert normal[29, 0] > 140 and normal[33, 0] < 115
    assert (normal[:, 1] == 128).all() and normal[31, 2] > 250
    turned = TEX.bumps(rock.transpose(1, 0, 2))[:, 32].astype(int)
    assert turned[29, 1] < 115 and turned[33, 1] > 140
    assert (TEX.bumps(numpy.full((8, 8, 3), 90, numpy.uint8))
            == (128, 128, 255)).all()


def test_blend_ramp_reads_the_same_either_way_up():
    ramp = TEX.blend_ramp(64, 2)[:, 0].astype(int)
    assert (ramp == ramp[::-1]).all()
    assert ramp[0] <= 4 and ramp[31] >= 250


def test_cliff_arm_values():
    import O4_Cfg_Vars as CFGVARS
    # The prototypes are retired from the option (owner 2026-11-29): a cfg
    # still holding one builds as xpface.
    for retired in (True, "True", "synth", "xplane", "xpface"):
        assert CLIFF._cliff_arm(retired) == "xpface"
    assert CFGVARS.cfg_vars["cliff_textures"]["values"] == ["xpface",
                                                           "False"]
    assert CFGVARS.cfg_vars["cliff_textures"]["value_labels"]["False"] == (
        "Ortho Imagery")
    assert CLIFF._cliff_arm(False) is CLIFF._cliff_arm("False") is None


def _wall_nodes(xyz):
    k = 111319.49
    return numpy.stack((13.0 + xyz[:, 0] / (k * numpy.cos(numpy.radians(
        38.5))), 38.0 + xyz[:, 1] / k, xyz[:, 2], numpy.zeros(len(xyz)),
        numpy.zeros(len(xyz))), 1)


class _OnePhoto(dict):
    def get(self, key, default=None):
        return (0, 0, 17, "BI")


def _emit(tmp_path, monkeypatch, colour, patch=None, climates=("dry.dds",),
          kind=GEOLOGY.OTHER):
    """The wall's overlay over a photo of one ``colour`` (None: no photo),
    a wall for each of ``climates`` (none: a landclass without a cliff)."""
    import O4_Cliff_Library as LIBRARY
    xyz, tris = _wall_mesh()
    if len(climates) > 1:
        tris = numpy.vstack((tris, tris + len(xyz)))
        xyz = numpy.vstack((xyz, xyz + (3000.0, 0.0, 0.0)))
    planes, base = CLIFF.add_cliff_band(7 * numpy.ones(3, "int"), 1)
    assert base == 3 and planes[3] == 9
    pools = POOLS.DsfPointPools(1, planes)
    pool_param = {0: (1, 13, 1, 38, 771, 0, 2, -1, 2, -1, 1, 0, 1, 0,
                      1, 0, 1, 0)}
    (tmp_path / "textures").mkdir()
    tile = type("Tile", (), {"lat": 38, "lon": 13, "mesh_zl": 18,
                             "build_dir": str(tmp_path),
                             "terrain_staging": str(tmp_path)})
    rock = numpy.random.default_rng(1).integers(
        60, 140, (64, 64, 3)).astype(numpy.uint8)
    asked = []
    monkeypatch.setattr(LIBRARY, "region_cliff_textures", (
        lambda tile, lonlat, regions: [LIBRARY._CliffTexture(
            climates[i % len(climates)], 1.0, 1.0) if climates else None
            for i in range(len(regions))]))
    monkeypatch.setattr(GEOLOGY, "rock_kinds", lambda tile, lonlat:
                        numpy.full(len(lonlat), kind))
    monkeypatch.setattr(LIBRARY, "picture",
                        lambda dds: asked.append(dds) or rock)
    monkeypatch.setattr(CLIFF.LIDAR_SHORE, "_load_product", lambda tile: None)
    monkeypatch.setattr(PHOTOS, "photo_reader", lambda tile, fetch=True: (
        lambda attrs: None if colour is None
        else numpy.full((256, 256, 3), colour, numpy.uint8)))
    dico, textured, overlays = {"terrain_Water": 0}, {0: {}}, set()
    tert = CLIFF.emit_cliff_overlays(
        tile, _wall_nodes(xyz), tris, numpy.zeros(len(tris), int),
        array.array("H", [0] * (5 * len(xyz))),
        {i: 0 for i in range(len(xyz))}, pool_param, pools, base, 1,
        _OnePhoto(), textured, dico, overlays, patch)
    return tert, pools, base, textured, overlays, asked, pool_param


def test_a_wall_is_drawn_in_rock_of_the_photos_colour(tmp_path, monkeypatch):
    from PIL import Image
    (tert, pools, base, textured, overlays, asked, pool_param) = _emit(
        tmp_path, monkeypatch, (150, 100, 70))
    assert tert == b"terrain/cliff_rock_0_0.ter\0"    # one colour, one class
    assert overlays == {1} and textured[1] and asked == ["dry.dds"]
    assert pool_param[pools.geometric[base]][10:14] == (
        CLIFF.UV_RANGE, 0, CLIFF.UV_RANGE, 0)
    pts = numpy.frombuffer(pools.points[base], numpy.uint16).reshape(-1, 9)
    assert (pts[:, 7] == 32768).all()
    assert pts[:, 8].max() == 32768       # alpha 1 -> t2 = 0.5
    ter = (tmp_path / "cliff_rock_0_0.ter").read_text(encoding="utf-8")
    assert "BASE_TEX ../textures/cliff_rock_0_0.dds" in ter
    assert "BORDER_TEX ../textures/_shared/cliff_blend.png" in ter
    assert "NORMAL_TEX 1.0 ../textures/cliff_rock_0_NML.png\nSPECULAR 0" in ter
    with Image.open(tmp_path / "textures" / "cliff_rock_0_NML.png") as image:
        assert (image.size, image.mode) == ((64, 64), "RGB")
    assert (tmp_path / "textures" / "_shared" / "cliff_blend.png").is_file()
    with Image.open(tmp_path / "textures" / "cliff_rock_0_0.dds") as image:
        drawn = numpy.asarray(image.convert("RGB")).reshape(-1, 3).mean(0)
    assert drawn[0] > drawn[1] > drawn[2]              # brown, as the photo


def test_the_flat_top_and_the_foot_are_not_rock(tmp_path, monkeypatch):
    """Table Rock: a flat triangle that meets the rim stays photo."""
    (xyz, tris) = _wall_mesh()
    (_tert, pools, base, textured, *_rest) = _emit(
        tmp_path, monkeypatch, (150, 100, 70))
    drawn = sum(len(part) // (6 if key == "cross-pool" else 3)
                for (key, part) in textured[1].items())
    assert drawn == len(_steep(xyz, tris)) > 0
    pts = numpy.frombuffer(pools.points[base], numpy.uint16).reshape(-1, 9)
    assert (pts[:, 8] == 32768).all()     # full rock up to the rim


def test_each_cliff_takes_the_rock_of_its_own_climate(tmp_path, monkeypatch):
    """Smith Rock: the trees of the tile put moss on a dry wall."""
    (tert, _pools, _base, textured, _overlays, asked, _params) = _emit(
        tmp_path, monkeypatch, (70, 110, 50), climates=("dry.dds", "wet.dds"))
    assert asked == ["dry.dds", "wet.dds"]
    assert tert == (b"terrain/cliff_rock_0_0.ter\0"
                    b"terrain/cliff_rock_1_0.ter\0")
    assert textured[1] and textured[2]


def test_a_lava_cliff_is_drawn_in_columns(tmp_path, monkeypatch):
    from PIL import Image
    monkeypatch.setattr(GEOLOGY, "relief", lambda kind: numpy.sin(
        numpy.arange(64) * numpy.pi / 8) * numpy.ones((64, 1)))
    (tert, _pools, _base, textured, _overlays, asked, _params) = _emit(
        tmp_path, monkeypatch, (190, 170, 165), kind=GEOLOGY.COLUMNS,
        climates=())
    assert tert == b"terrain/cliff_rock_0_0.ter\0" and textured[1]
    assert asked == []                     # X-Plane's picture is not read
    with Image.open(tmp_path / "textures" / "cliff_rock_0_0.dds") as image:
        drawn = numpy.asarray(image.convert("L"))
    assert drawn.mean() < 135               # lava is darker than its dust
    assert drawn.std(axis=1).mean() > 4 * drawn.std(axis=0).mean()


def _bare(kind, colour, monkeypatch, tilt=1.0, asked=None):
    """The opacity of bare rock by slope on a wall whose photo is
    ``colour``, ``tilt`` of its height."""
    (xyz, tris) = _wall_mesh()
    xyz = xyz * (1.0, 1.0, tilt)
    monkeypatch.setattr(GEOLOGY, "rock_kinds", lambda tile, lonlat: (
        asked.append(len(lonlat)) if asked is not None else None,
        numpy.full(len(lonlat), kind))[1])
    land = numpy.ones(len(tris), bool)
    return CLIFF._bare_rock(None, xyz, _wall_nodes(xyz), tris, land,
                            lambda ids: numpy.tile(
                                numpy.array(colour, float), (len(ids), 1)))[1]


def test_bare_rock_of_a_named_kind_only(monkeypatch):
    brown = (150, 120, 100)
    for kind in (GEOLOGY.COLUMNS, GEOLOGY.BEDS, GEOLOGY.BROKEN):
        assert _bare(kind, brown, monkeypatch).max() == 1.0
        assert _bare(kind, (60, 95, 50), monkeypatch).max() == 0.0   # plants
        assert _bare(kind, (numpy.nan,) * 3, monkeypatch).max() == 0.0
    assert _bare(GEOLOGY.OTHER, brown, monkeypatch).max() == 0.0


def test_a_tile_without_a_wall_never_asks_the_map(monkeypatch):
    asked = []
    assert _bare(GEOLOGY.COLUMNS, (150, 120, 100), monkeypatch, 0.02,
                 asked) is None
    assert asked == []


def test_a_cliff_without_a_climates_rock_stays_photo(tmp_path, monkeypatch):
    (tert, pools, base, *_rest) = _emit(tmp_path, monkeypatch, (150, 100, 70),
                                        climates=())
    assert tert == b"" and not len(pools.points[base])


def test_a_wall_without_a_photo_is_left_alone(tmp_path, monkeypatch):
    (tert, pools, base, *_rest) = _emit(tmp_path, monkeypatch, None)
    assert tert == b"" and not len(pools.points[base])


def test_airport_ground_is_never_rock(tmp_path, monkeypatch):
    patch = numpy.ones(len(_wall_mesh()[1]), bool)
    assert _emit(tmp_path, monkeypatch, (150, 100, 70), patch)[0] == b""


def test_each_colour_class_shows_on_its_own_faces():
    lab = numpy.array([(25.0, 0, 0)] * 50 + [(45.0, -10, 10)] * 50
                      + [(65.0, 5, 12)] * 50)
    centres = TEX.colour_classes(lab)
    assert numpy.allclose(centres, lab[[0, 50, 100]])
    opacity = TEX.class_opacity(lab, centres)
    top = opacity[:, 2]
    middle = opacity[:, 1] * (1 - top)
    assert numpy.allclose(top, [0] * 100 + [1] * 50, atol=1e-6)
    assert numpy.allclose(middle, [0] * 50 + [1] * 50 + [0] * 50, atol=1e-6)


def test_a_few_lit_faces_keep_their_class():
    lab = numpy.array([(22.0, 0, 0)] * 90 + [(36.0, -12, 12)] * 4
                      + [(40.0, 4, 10)] * 6)
    assert numpy.allclose(TEX.colour_classes(lab), lab[[0, 90, 94]])


def test_a_face_in_shadow_loses_the_skys_blue():
    lab = TEX.face_colours(numpy.array([(150.0, 110, 80), (25, 32, 48)]))
    assert lab[0, 2] > 5
    assert numpy.allclose(lab[1], (TEX.DARKEST, 0, 0))


def test_a_face_without_a_photo_takes_the_others_colour():
    rgb = numpy.array([(120.0, 120, 120), (numpy.nan,) * 3])
    lab = TEX.face_colours(rgb)
    assert numpy.allclose(lab[0], lab[1])
    assert TEX.face_colours(rgb[1:]) is None


def test_xpface_charts_are_unstretched_per_axis():
    """W m of face per repeat along the contour (s), H m down the fall
    line (t): the 2048 x 1024 px art of 2160 x 1080 m has square pixels
    on the face, where one W on both axes stretched t x 2."""
    xyz, tris = _wall_mesh()
    layout = FACES.find_cliff_layout(xyz, tris, numpy.ones(len(tris), bool),
                                     LOOSE)
    chart = int(numpy.argmax([v[2] for _u, v in layout.chart_axes]))
    sub = layout.tris[layout.chart == chart]

    def span(repeat):
        st = numpy.array(list(CLIFF._chart_points(
            layout, chart, sub, xyz, tris, repeat).values()), float)
        return (st.max(0) - st.min(0)) / 65535 * CLIFF.UV_RANGE

    one, both = span(2160.0), span((2160.0, 1080.0))
    assert both[0] == pytest.approx(one[0], abs=1e-4)
    assert both[1] == pytest.approx(2 * one[1], abs=1e-3)
    # the 202 m face (30 m run, 200 m rise) in repeats of 1080 m
    assert both[1] == pytest.approx(numpy.hypot(30, 200) / 1080, abs=0.01)


def test_world_library_reads_generic_summer_rows(tmp_path):
    import O4_Cliff_Library as LIBRARY
    root = tmp_path / "Resources" / "default scenery" / "1000 world terrain"
    (root / "terrain10").mkdir(parents=True)
    (root / "library.txt").write_text(
        "A\n800\nLIBRARY\n"
        "REGION terrain10_VLC/\n"
        "EXPORT_EXCLUDE\tlib/g10/terrain10/r.ter\tterrain10_VLC/r.ter\n"
        "REGION all\n"
        "EXPORT_EXCLUDE_SEASON fal,win\tlib/g10/terrain10/r.ter\tterrain10/fal/r.ter\n"
        "EXPORT_EXCLUDE_SEASON spr,sum\tlib/g10/terrain10/r.ter\tterrain10/r.ter\n",
        encoding="utf-8", newline="\n")
    lib = LIBRARY._world_library(str(tmp_path))
    assert lib["lib/g10/terrain10/r.ter"] == str(root / "terrain10" / "r.ter")
    (root / "textures10").mkdir()
    (root / "textures10" / "c.dds").write_bytes(b"x")  # no header: H
    (root / "terrain10" / "r.ter").write_text(
        "A\n800\nTERRAIN\nPROJECTED 10 10\nSUPER_ROUGHNESS 0.5\n"
        "NORMAL_TEX 20 ../textures10/n.png\n"
        "AUTO_SLOPE_CLIFF 2160 1080 57 62 ../textures10/c.dds\n"
        "DECAL_LIB lib/g10/decals/stony_dirt_1.dcl\n",
        encoding="utf-8", newline="\n")
    tex = LIBRARY._cliff_texture(lib["lib/g10/terrain10/r.ter"])
    assert (tex.width_m, tex.height_m) == (2160.0, 1080.0)
    assert tex.dds.endswith("c.dds")
    assert tex.material == ("SUPER_ROUGHNESS 0.5",
                            "DECAL_LIB lib/g10/decals/stony_dirt_1.dcl")
    # a readable header decides: 2048 x 512 px -> square pixels on the face
    (root / "textures10" / "c.dds").write_bytes(
        b"DDS " + struct.pack("<IIII", 124, 0, 512, 2048))
    tex = LIBRARY._cliff_texture(lib["lib/g10/terrain10/r.ter"])
    assert (tex.width_m, tex.height_m) == (2160.0, 540.0)


def test_xplane_texture_goes_through_the_world_packs_one_file(tmp_path,
                                                             monkeypatch):
    """With the World pack as the tiles' home, the pack's own
    ``textures/_shared/`` file is placed first and every build links to the
    same source: one file per pack, whatever the number of tiles."""
    import O4_Cliff_Library as LIBRARY
    import O4_File_Names as FNAMES
    src = (tmp_path / "X" / "Resources" / "default scenery"
           / "1000 world terrain" / "textures10" / "soil" / "c.dds")
    src.parent.mkdir(parents=True)
    src.write_bytes(b"DDS ")
    world = tmp_path / "World"
    monkeypatch.setattr(FNAMES, "world_home", lambda: str(world))
    for t in ("a", "b"):
        tile = type("Tile", (), {"build_dir": str(tmp_path / t)})
        ref, how = LIBRARY.install_texture(
            tile, LIBRARY._CliffTexture(str(src), 2160.0, 1080.0))
        assert ref == "_shared/xp_textures10_soil_c.dds" and how == "symlink"
        assert (tmp_path / t / "textures" / ref).resolve() == src.resolve()
    home = world / "textures" / "_shared" / "xp_textures10_soil_c.dds"
    assert home.is_symlink() and home.resolve() == src.resolve()


def test_xpface_is_the_default_and_the_old_default_is_raised():
    """#2096 (owner 2026-11-15: "used on all tiles going forward"): a new
    cfg reads xpface; an existing global cfg's stored old default False is
    raised once; False still turns the arm off."""
    import O4_Cfg_Vars as CFGVARS
    assert CFGVARS.cfg_vars["cliff_textures"]["default"] == "xpface"
    assert CFGVARS.CHANGED_DEFAULTS["cliff_textures"] == ("False", "xpface")
    assert CLIFF._cliff_arm("xpface") == "xpface"
    assert CLIFF._cliff_arm("False") is None


def test_tile_without_default_scenery_builds_as_off(monkeypatch, capsys):
    """No X-Plane default DSF for the tile: no band, one line, no error."""
    import O4_Overlay_Utils as OVL
    monkeypatch.setattr(OVL, "source_dsf", lambda lat, lon, d: None)
    tile = type("Tile", (), {"lat": 46, "lon": 7, "cliff_textures": "xpface"})
    assert CLIFF.tile_arm(tile, "full_ortho") is None
    out = capsys.readouterr().out
    assert out.count("Cliff faces: off for this tile") == 1
    assert "ERROR" not in out and "WARNING" not in out
    assert CLIFF.tile_arm(tile, "airport_ortho") is None
    monkeypatch.setattr(OVL, "source_dsf", lambda lat, lon, d: "x.dsf")
    assert CLIFF.tile_arm(tile, "full_ortho") == "xpface"
    tile.cliff_textures = "False"
    assert CLIFF.tile_arm(tile, "full_ortho") is None


def test_unplaceable_or_unreadable_textures_leave_regions_to_the_photo(
        tmp_path, monkeypatch):
    """A texture that cannot be placed, or an install that cannot be read,
    leaves those regions undrawn (the photo, as off) -- never a failure."""
    import O4_Cliff_Library as LIBRARY
    tile = type("Tile", (), {"build_dir": str(tmp_path)})
    regions = [[0], [1], [2]]
    monkeypatch.setattr(LIBRARY, "region_cliff_textures",
                        lambda *a: [LIBRARY._CliffTexture("a.dds", 1.0, 1.0),
                                    None,
                                    LIBRARY._CliffTexture("b.dds", 2.0, 1.0)])

    def install(tile, cliff):
        if cliff[0] == "b.dds":
            raise PermissionError("read-only")
        return ("_shared/a.dds", "copy")
    monkeypatch.setattr(LIBRARY, "install_texture", install)
    textures, placed = CLIFF._placed_face_textures(tile, None, regions)
    assert textures == [("a.dds", 1.0, 1.0, ()), None, None]
    assert list(placed) == ["a.dds"]

    def broken(*a):
        raise RuntimeError("no library")
    monkeypatch.setattr(LIBRARY, "region_cliff_textures", broken)
    assert CLIFF._placed_face_textures(tile, None, regions) == (
        [None, None, None], {})


def test_blend_ramp_is_written_once_in_shared(tmp_path):
    tile = type("Tile", (), {"build_dir": str(tmp_path)})
    CLIFF._write_blend(tile)
    path = tmp_path / "textures" / "_shared" / CLIFF.BLEND_TEXTURE
    first = path.stat().st_mtime_ns
    CLIFF._write_blend(tile)
    assert path.stat().st_mtime_ns == first
    assert not (tmp_path / "textures" / CLIFF.BLEND_TEXTURE).exists()


def test_a_region_without_a_cliff_landclass_takes_the_nearest(monkeypatch):
    """The landclass under most of a region has no cliff texture (water, a
    flat class): the nearest of the tile's that has one, the lowest index
    of equally near ones; a region that has one keeps its own."""
    import O4_Cliff_Library as LIBRARY
    import O4_Default_Terrain_Map as DEFTER
    paths = ["terrain_Water", "flat.ter", "far.ter", "near_b.ter",
             "near_a.ter", "bare_water.ter"]

    def cell(x):
        return ((x, 38.0), (x + 0.1, 38.0), (x, 38.1))
    terrain_map = DEFTER.DefaultTerrainMap(
        paths, [cell(13.0), cell(13.2), cell(13.4), cell(13.2), cell(13.2)],
        [1, 4, 2, 3, 0])
    terrain_map._xplane_root = "xplane"
    monkeypatch.setattr(DEFTER.DefaultTerrainMap, "from_tile",
                        classmethod(lambda cls, lat, lon, d="": terrain_map))
    monkeypatch.setattr(terrain_map, "is_projected", lambda i: True)
    monkeypatch.setattr(LIBRARY, "_world_library",
                        lambda root: {p: "/" + p for p in paths[1:]})
    monkeypatch.setattr(
        LIBRARY, "_cliff_texture", lambda ter: None if ter == "/flat.ter"
        else LIBRARY._CliffTexture(ter + ".dds", 1.0, 1.0))
    tile = type("Tile", (), {"lat": 38, "lon": 13})
    lonlat = numpy.array([[(x, 38.01), (x + 0.01, 38.01), (x, 38.02)]
                          for x in (13.02, 13.42)])
    regions = [numpy.array([0]), numpy.array([1])]
    assert [t.dds for t in LIBRARY.region_cliff_textures(
        tile, lonlat, regions)] == ["/near_b.ter.dds", "/far.ter.dds"]
    monkeypatch.setattr(LIBRARY, "_cliff_texture", lambda ter: None)
    assert LIBRARY.region_cliff_textures(tile, lonlat, regions) == [None] * 2
    assert terrain_map.nearest_terrain_indices([13.0], [38.0], []) == [-1]


def test_a_rock_in_the_sea_needs_the_rock_rules_own_area():
    import O4_Coast_Rocks as ROCKS
    params = FACES.CliffParams()
    assert params.rock_min_area_m2 == ROCKS.MIN_M2
    xyz, tris = _wall_mesh(height=20.0, n=4, cell=10.0)
    land = numpy.ones(len(tris), bool)
    rock = xyz[:, 0].max() / 2 < xyz[tris][:, :, 0].max(1)
    assert FACES.triangle_slopes(xyz, tris)[0].max() > 62
    for on_rock, kept in ((None, 0), (~land, 0), (rock, 1)):
        layout = FACES.find_cliff_layout(xyz, tris, land, params,
                                         on_rock=on_rock)
        assert len(layout.region_area) == kept


def test_on_rock_reads_the_rings_of_the_product():
    import shapely
    nodes = numpy.zeros((4, 5))
    nodes[:, :2] = (13.1, 38.1), (13.3, 38.1), (13.1, 38.3), (13.3, 38.3)
    tris = numpy.array([(0, 1, 2), (1, 3, 2)])
    tile = type("Tile", (), {"lat": 38, "lon": 13})()
    assert CLIFF._on_rock(tile, nodes, tris) is None
    tile._lidar_shoreline = {"rings": []}
    assert CLIFF._on_rock(tile, nodes, tris) is None
    tile._lidar_shoreline = {"rings": [shapely.box(0.05, 0.05, 0.2, 0.2)]}
    assert CLIFF._on_rock(tile, nodes, tris).tolist() == [True, False]


def test_airport_ground_is_marked_from_the_mesh():
    marked = CLIFF.patch_tris(numpy.array([8 | 64, 1]))
    assert CLIFF._on_patch(marked, 3).tolist() == [True, False, False]

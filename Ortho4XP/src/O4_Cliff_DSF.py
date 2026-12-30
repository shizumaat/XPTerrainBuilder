"""The cliff overlay in the DSF (#2096, build option ``cliff_textures``).

A photo taken from above has almost nothing of a near-vertical wall and is
smeared down it.  On top of the orthophoto base, such faces of the tile's mesh
(``O4_Cliff_Faces``) are drawn again as OVERLAY terrain patches (flag 2)
whose texture is unstretched on the face and fades into the photo:

* the texture is the cliff picture X-Plane has for the climate there (its
  landclass's own, ``O4_Cliff_Library.region_cliff_textures``) in the colours
  of the photo (``O4_Cliff_Texture``): one terrain and one texture per picture
  and colour class, ``cliff_rock_<picture>_<class>``, blended on each face;
* a cliff of lava rock or sandstone on the geologic map takes a picture of
  columns or beds instead (``O4_Cliff_Geology``, owner 2026-12-30);
* only near-vertical faces (:data:`SLOPES`), and never airport ground: the
  photo keeps every slope it still shows (owner 2026-12-24); round them, bare
  rock of a kind the map names is drawn from :data:`BARE_SLOPES` on; the
  flat top and the foot of a cliff are never drawn as rock (owner
  2026-12-30), however wide the triangle that meets the wall there;
* a cliff whose photo shadow lies on smooth ground is drawn in the
  landclass's own textures by slope, carried across the shadow
  (``O4_Cliff_Shade``; LICJ, #2102); on ribbed ground the shadow stays;
* a rock in the sea whose photo shows only water (``O4_Cliff_Rocks``) is
  drawn whole, in the same textures (``O4_Cliff_Bands``,
  ``O4_Cliff_Library``);
* the points live in their own 9-plane band of the point pools --
  ``(lon, lat, elev, nx, ny, s, t, s2, t2)``: ``(s, t)`` are face-space
  coordinates in repeats of a WRAPPING texture (``BASE_TEX``, so the band's
  scale for them is :data:`UV_RANGE`, not the photo's 0..1), ``(s2, t2)``
  = ``(0.5, alpha / 2)`` read the blend ramp (``BORDER_TEX``), which turns
  each node's alpha into the patch's opacity.

A per-vertex texture coordinate is what makes this possible: a PROJECTED
terrain is projected from above, exactly like the photo, and stretches the
same way.  Nothing here runs when the option is off, so the DSF is the same
bytes as without this module.
"""
from __future__ import annotations

import array
import hashlib
import os
from collections import Counter

import numpy
import O4_Cliff_Bands as BANDS
import O4_Cliff_Faces as FACES
import O4_Cliff_Geology as GEOLOGY
import O4_Cliff_Library as LIBRARY
import O4_Cliff_Photos as PHOTOS
import O4_Cliff_Rocks as ROCKS
import O4_Cliff_Shade as SHADE
import O4_Cliff_Texture as TEXTURE
import O4_DDS_Encode as ENC
import O4_DDS_File as DDS
import O4_Lidar_Shoreline as LIDAR_SHORE
import O4_Overlay_Utils as OVL
import O4_Tile_Staging as STAGING
import O4_UI_Utils as UI
import O4_Vector_Utils as VECT
import O4_World_Pack as WP
from scipy.spatial import cKDTree

__all__ = ["BLEND_TEXTURE", "UV_RANGE", "add_cliff_band",
           "tile_arm", "emit_cliff_overlays", "patch_tris"]

#: The rock's alpha ramp (degrees), the steep area (m2) a cliff needs, how
#: near (m) steep ground belongs to the same cliff, and the metres of wall the
#: width of a cliff picture covers.
SLOPES = (70.0, 78.0)
MIN_AREA_M2 = 4000.0
JOIN_M = 60.0
REPEAT_M = 600.0
#: The ramp on bare rock within :data:`JOIN_M` of a near-vertical face.
BARE_SLOPES = (50.0, 62.0)
#: The ramp of a landclass's own textures: where X-Plane's landclasses switch
#: to their cliff texture (``AUTO_SLOPE_CLIFF .. 57 62``).
LANDCLASS_SLOPES = (58.0, 68.0)
#: Face coordinates are stored in 0 .. UV_RANGE repeats (65,535 steps: a
#: 480 m repeat is quantised to 0.47 m).
UV_RANGE = 64.0
#: The alpha ramp every cliff terrain's ``BORDER_TEX`` reads: one file per
#: pack in ``textures/_shared/`` (``O4_World_Pack.SHARED_DIR``), like the
#: X-Plane textures -- it is the same bytes on every tile.
BLEND_TEXTURE = "cliff_blend.png"


def _cliff_arm(value):
    """The arm a ``cliff_textures`` value selects, or None (off).  Only
    ``xpface`` and ``False`` are offered (owner 2026-11-29); a cfg still
    holding a retired prototype (``synth``, ``xplane``, or ``True``) is
    drawn as ``xpface``."""
    value = str(value).strip().lower()
    if value in ("true", "synth", "xplane", "xpface"):
        return "xpface"
    return None


def tile_arm(tile, texture_mode):
    """The arm this tile's DSF draws, or None: the option's arm on a
    ``full_ortho`` tile, except that with no default Global Scenery DSF to
    read (no X-Plane install set, or the tile not in it) it is off for the
    tile -- one line says so, never an error, and the DSF
    is the bytes the option off writes."""
    arm = _cliff_arm(getattr(tile, "cliff_textures", False))
    if arm is None or texture_mode != "full_ortho":
        return None
    if OVL.source_dsf(
            tile.lat, tile.lon, LIBRARY.scenery_dir()) is None:
        UI.vprint(1, "-> Cliff faces: off for this tile (0 region(s)): no "
                     "X-Plane default scenery found for it (Settings: the "
                     "Global Scenery folder).")
        return None
    return arm


def add_cliff_band(planes, pool_nbr):
    """``planes`` with the cliff band appended (9 planes per geometric
    pool) and the band's first dsf-pool index."""
    return numpy.concatenate(
        (planes, 9 * numpy.ones(pool_nbr, "int"))), len(planes)


def _cliff_pool_params(point_pools, pool_param, base, pool_nbr):
    """Point the cliff band's pools at scale/offset records of their own:
    their geometric pool's, with the face coordinates on 0..UV_RANGE."""
    for i in range(pool_nbr):
        key = ("cliff", i)
        record = list(pool_param[i])
        record[10:12] = [UV_RANGE, 0]
        record[12:14] = [UV_RANGE, 0]
        pool_param[key] = tuple(record)
        point_pools.geometric[base + i] = key


def _terrain_file(tile, name, texture=None, material=()):
    """Write ``terrain/<name>.ter``; ``texture`` is its ``BASE_TEX`` path
    under ``textures/`` (default ``<name>.dds``), ``material`` the source
    landclass's lines it carries (``O4_Cliff_Library.MATERIAL_KEYS``)."""
    path = os.path.join(STAGING.terrain_dir(tile), name + ".ter")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("A\n800\nTERRAIN\n\n")
        f.write("BASE_TEX ../textures/" + (texture or name + ".dds") + "\n")
        f.write("BORDER_TEX ../textures/" + _BLEND_REL + "\n")
        f.write("NO_ALPHA\nNO_SHADOW\n")
        f.writelines(line + "\n" for line in material)
    return name + ".ter"


_BLEND_REL = WP.SHARED_DIR + "/" + BLEND_TEXTURE


def _write_blend(tile):
    """The ramp in the build's ``textures/_shared/``, once."""
    if not os.path.isfile(os.path.join(tile.build_dir, "textures",
                                       _BLEND_REL)):
        _write_image(tile, _BLEND_REL, TEXTURE.blend_ramp())


def _write_image(tile, rel, pixels):
    """``pixels`` as the PNG ``textures/<rel>``."""
    from PIL import Image
    path = os.path.join(tile.build_dir, "textures", rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.fromarray(pixels).save(path)


def _relief_lines(rel):
    """The ``.ter`` lines of a normal map laid as its texture is, on dry
    rock: a normal map without ``SPECULAR`` shines."""
    return ("NORMAL_TEX 1.0 ../textures/" + rel, "SPECULAR 0.0")


def _write_texture(tile, name, rgb):
    path = os.path.join(tile.build_dir, "textures", name + ".dds")
    partial = DDS.partial_name(path)
    ENC.encode_file(numpy.ascontiguousarray(rgb), "bc1", partial)
    DDS.land(partial, path)


def emit_cliff_overlays(tile, nodes, tri_idx, tri_types, node_icoords,
                        idx_node_to_idx_pool, pool_param, point_pools,
                        band_base, pool_nbr, dico_customzl, textured_tris,
                        dico_terrains, overlay_terrains, patch=None):
    """Add the cliff overlay patches; return their ``bTERT`` bytes.

    ``patch`` marks the mesh's airport triangles (:func:`patch_tris`).
    ``nodes`` is the (n, 5) node array (lon, lat, elev, nx, ny) the DSF is
    built from, ``tri_idx`` (m, 3), ``tri_types`` (m,) with 0 = land."""
    xyz = FACES.local_metres(nodes[:, 0], nodes[:, 1], nodes[:, 2],
                             tile.lat, tile.lon)
    land = numpy.asarray(tri_types) == 0
    on_patch = _on_patch(patch, len(tri_idx))
    terrains = (dico_terrains, overlay_terrains, textured_tris)
    try:
        on_rock = _on_rock(tile, nodes, tri_idx)
        (sea_rocks, whole) = (None, None) if on_rock is None else _over_rocks(
            tile, nodes, tri_idx, land, dico_customzl)
        open_land = land if on_patch is None else land & ~on_patch
        if whole is not None:
            open_land = open_land & ~whole
        (shaded, shade) = _over_shadow(tile, xyz, nodes, tri_idx, open_land,
                                       dico_customzl)
        colours = _node_colours(tile, nodes, dico_customzl)
        (kinds, bare) = _bare_rock(tile, xyz, nodes, tri_idx,
                                   open_land & ~shaded, colours)
        layout: FACES.CliffLayout = FACES.find_cliff_layout(
            xyz, tri_idx, open_land & ~shaded,
            FACES.CliffParams(max_regions=10 ** 9, slope_lo=SLOPES[0],
                              slope_hi=SLOPES[1], min_area_m2=MIN_AREA_M2,
                              join_m=JOIN_M),
            extra_alpha=bare, on_rock=on_rock)
    except Exception as error:      # nothing added yet: the tile as off
        UI.vprint(1, "-> Cliff faces: off for this tile (0 region(s)): "
                     "the face search failed (%s)." % (error,))
        return b""
    UI.vprint(1, "-> Cliff faces: %d region(s), %d overlay triangle(s), "
                 "%d chart(s); %d small region(s) left to the photo."
              % (len(layout.region_area), len(layout.tris),
                 len(layout.chart_axes), layout.dropped_regions))
    if not len(layout.tris) and sea_rocks is None and not shaded.any():
        return b""
    _cliff_pool_params(point_pools, pool_param, band_base, pool_nbr)
    _write_blend(tile)
    mesh = (xyz, tri_idx, node_icoords, idx_node_to_idx_pool, point_pools,
            band_base)
    bTERT = b""
    if len(layout.tris):
        bTERT += _emit_rock(tile, layout, mesh, nodes, colours, kinds,
                            terrains)
    if shaded.any():
        bTERT += _emit_landclass(tile, mesh, nodes, shaded, shade, terrains)
    if sea_rocks is not None:
        bTERT += _emit_landclass(tile, mesh, nodes, land & whole, sea_rocks,
                                 terrains, on_rock, whole)
    return bTERT


def _region_textures(tile, lonlat_all, region_tris):
    """Per region its landclass's ``_CliffTexture``, or None (left to the
    photo).  Never raises: with an install that cannot be read, all None."""
    try:
        textures = LIBRARY.region_cliff_textures(tile, lonlat_all,
                                                 region_tris)
    except Exception as error:
        UI.vprint(1, "-> Cliff faces: X-Plane's cliff textures could not "
                     "be read (%s); the regions are left to the photo."
                  % (error,))
        textures = []
    return list(textures) + [None] * (len(region_tris) - len(textures))


def _landclass_params():
    return FACES.CliffParams(max_regions=10 ** 9,
                             slope_lo=LANDCLASS_SLOPES[0],
                             slope_hi=LANDCLASS_SLOPES[1])


def _over_shadow(tile, xyz, nodes, tri_idx, land, dico_customzl):
    """``((m,) bool, (n,))``: the triangles of the cliffs whose photo shadow
    hides smooth ground, shadow included, and the opacity they are drawn at
    there (``O4_Cliff_Shade``); none when the photos cannot be read."""
    shaded = numpy.zeros(len(tri_idx), dtype=bool)
    params = _landclass_params()
    layout = FACES.find_cliff_layout(xyz, tri_idx, land, params)
    if not len(layout.tris):
        return shaded, None
    try:
        extra, stats = SHADE.shadow_alpha(
            layout, xyz, nodes[:, :2], tri_idx, land,
            PHOTOS.photo_lookup(dico_customzl, tile.mesh_zl),
            PHOTOS.photo_reader(tile), PHOTOS.photo_reader(tile, fetch=False))
    except Exception as error:
        UI.vprint(1, "-> Cliff faces over shadow: not read (%s)." % (error,))
        return shaded, None
    if extra is None:
        return shaded, None
    rest = numpy.array(land, dtype=bool)
    for r in stats.rock_regions:        # dark rock in sunlight, not shadow
        rest[layout.region_tris[r]] = False
    layout = FACES.find_cliff_layout(xyz, tri_idx, rest, params,
                                     extra_alpha=extra)
    smooth = SHADE.hides_smooth_ground(layout, xyz, tri_idx, extra,
                                       params.slope_lo)
    for r in numpy.flatnonzero(smooth):
        shaded[layout.region_tris[r]] = True
    UI.vprint(1, "-> Cliff faces over shadow: %d cliff(s) whose shadow hides"
                 " smooth ground; %s" % (smooth.sum(), stats.line()))
    return shaded, extra


def _node_colours(tile, nodes, dico_customzl):
    """``colours(ids)``: the photo's colour at mesh nodes, each asked once."""
    photo = PHOTOS.PhotoColours(PHOTOS.photo_lookup(dico_customzl,
                                                    tile.mesh_zl),
                                PHOTOS.photo_reader(tile))
    known = numpy.full((len(nodes), 3), numpy.nan)
    asked = numpy.zeros(len(nodes), dtype=bool)

    def colours(ids):
        new = ids[~asked[ids]]
        if len(new):
            known[new] = photo.at(nodes[new, :2])
            asked[new] = True
        return known[ids]
    return colours


def _bare_rock(tile, xyz, nodes, tri_idx, land, colours):
    """``((n,) kind of rock, (n,) opacity or None)``: the bare rock of a kind
    the geologic map names, round the near-vertical faces."""
    kinds = numpy.full(len(nodes), GEOLOGY.OTHER)
    steepest = FACES.node_steepest(tri_idx, FACES.triangle_slopes(
        xyz, tri_idx)[0], land, len(nodes))
    walls = numpy.flatnonzero(steepest > SLOPES[0])
    if not len(walls):
        return kinds, None
    near = numpy.flatnonzero(steepest > BARE_SLOPES[0])
    near = near[numpy.isfinite(cKDTree(xyz[walls]).query(
        xyz[near], distance_upper_bound=JOIN_M)[0])]
    kinds[near] = GEOLOGY.rock_kinds(tile, nodes[near, :2])
    near = near[kinds[near] != GEOLOGY.OTHER]
    opacity = numpy.zeros(len(nodes))
    if len(near):
        opacity[near] = TEXTURE.bare(colours(near)) * FACES.slope_ramp(
            steepest[near], *BARE_SLOPES)
    return kinds, opacity


def _region_pictures(tile, layout, nodes, tri_idx, kinds):
    """Per region what it is drawn in: the kind of rock most of it is, when
    that has a picture, else X-Plane's picture (its DDS) or None."""
    own = [t and t.dds for t in _region_textures(
        tile, nodes[:, :2][tri_idx], layout.region_tris)]
    for (r, tris) in enumerate(layout.region_tris):
        kind = int(numpy.bincount(kinds[tri_idx[tris]].ravel()).argmax())
        if kind in (GEOLOGY.COLUMNS, GEOLOGY.BEDS):
            own[r] = kind
    return own


def _rock_picture(key):
    """``(rgb, normal map, metres its width covers)`` of a region's picture
    (:func:`_region_pictures`)."""
    if isinstance(key, str):
        rock = LIBRARY.picture(key)
        return rock, TEXTURE.bumps(rock), REPEAT_M
    wall = GEOLOGY.relief(key)
    return (*TEXTURE.painted(wall, len(wall) / GEOLOGY.WALL_M),
            GEOLOGY.WALL_M)


def _emit_rock(tile, layout, mesh, nodes, colours, kinds, terrains):
    """The steep faces of ``layout``, each cliff in the picture of its rock
    or its climate, coloured from the photo; nothing when no photo can be
    read."""
    (tri_idx, bTERT) = (mesh[1], b"")
    (dico_terrains, overlay_terrains, textured_tris) = terrains
    drawn = numpy.unique(tri_idx[layout.tris])
    try:
        lab = TEXTURE.face_colours(colours(drawn))
        if lab is None:
            raise OSError("no photo of them")
    except OSError as error:
        UI.vprint(1, "-> Cliff faces: left to the photo (%s)." % (error,))
        return b""
    centres = TEXTURE.colour_classes(lab)
    opacity = numpy.zeros((len(nodes), len(centres)))
    opacity[drawn] = TEXTURE.class_opacity(lab, centres)
    pictures = _region_pictures(tile, layout, nodes, tri_idx, kinds)
    for (p, key) in enumerate(sorted(set(filter(None, pictures)), key=str)):
        (rock, normals, width) = _rock_picture(key)
        relief = "cliff_rock_%d_NML.png" % p
        _write_image(tile, relief, normals)
        repeat = (width, width * rock.shape[0] / rock.shape[1])
        for (k, centre) in enumerate(centres):
            name = "cliff_rock_%d_%d" % (p, k)
            _write_texture(tile, name, TEXTURE.tinted(
                rock, TEXTURE.lava_colours(centre)
                if key == GEOLOGY.COLUMNS else centre))
            terrain_idx = len(dico_terrains)
            dico_terrains[("cliff", name)] = terrain_idx
            overlay_terrains.add(terrain_idx)
            textured_tris[terrain_idx] = {}
            bTERT += bytes("terrain/" + _terrain_file(
                tile, name, material=_relief_lines(relief)) + "\0", "ascii")
            _emit_charts(layout, *mesh, [terrain_idx if own == key else None
                                         for own in pictures], textured_tris,
                         [repeat] * len(pictures),
                         alpha=layout.alpha * opacity[:, k], faces_only=True)
    UI.vprint(1, "-> Cliff faces: %s, in %d colour(s) of the photo: %s."
              % (", ".join("%s on %d region(s)" % (
                  _picture_name(key), count)
                  for (key, count) in Counter(pictures).most_common()),
                 len(centres), ", ".join(
                  "Lab %.0f %.0f %.0f" % tuple(c) for c in centres)))
    return bTERT


def _picture_name(key):
    names = {None: "the photo", GEOLOGY.COLUMNS: "lava columns",
             GEOLOGY.BEDS: "sandstone beds"}
    return names.get(key) or os.path.basename(key)


def _emit_landclass(tile, mesh, nodes, land, alpha, terrains, on_rock=None,
                    whole=None):
    """The faces of ``land`` in the landclass's textures by slope, carried
    over all of it at the node opacity ``alpha``: the cliffs over smooth
    shadow, and the rocks in the sea the photo does not show (kept
    ``whole``)."""
    (xyz, tri_idx) = mesh[:2]
    params = _landclass_params()
    layout = FACES.find_cliff_layout(xyz, tri_idx, land, params,
                                     extra_alpha=alpha, on_rock=on_rock,
                                     whole=whole)
    if not len(layout.tris):
        return b""
    lonlat_all = nodes[:, :2][tri_idx]
    slope = FACES.triangle_slopes(xyz, tri_idx)[0]
    (bTERT, cliff_alpha) = _slope_band_layers(
        tile, (layout, *mesh), lonlat_all, slope, land, params, alpha,
        terrains)
    (tert, region_terrain, repeats) = _xplane_face_terrains(
        tile, layout, lonlat_all, *terrains)
    _emit_charts(layout, *mesh, region_terrain, terrains[2], repeats,
                 alpha=cliff_alpha)
    return bTERT + tert


def patch_tris(tri_attributes):
    """(m,) bool: airport ground -- an airport patch or a levelled way
    values the triangle (the mesh's ``INTERP_ALT`` marker), or it is marked
    as pavement or hangar; read from the mesh file's own attributes, before
    they become land / water."""
    marks = VECT.Vector_Map.dico_attributes
    ground = sum(marks[name] for name in (
        "INTERP_ALT", "RUNWAY", "TAXIWAY", "APRON", "HANGAR"))
    return (numpy.asarray(tri_attributes) & ground) > 0


def _on_patch(tris, count):
    """``tris`` (:func:`patch_tris`) for the ``count`` triangles the water
    recut left: it cuts no land triangle, and what it adds comes last."""
    return None if tris is None else numpy.pad(
        tris, (0, max(0, count - len(tris))))[:count]


def _on_rock(tile, nodes, tri_idx):
    """(m,) bool: the triangle has a node inside a rock in the sea (a ring
    of this build's shoreline product, spec lidar-shoreline section 6: the
    rock itself, whether or not a flat shelf joins it to the mainland's
    mesh); None on a tile without one."""
    product = LIDAR_SHORE._load_product(tile)
    if product is None or not product["rings"]:
        return None
    xy = nodes[:, :2] - (tile.lon, tile.lat)
    inside = numpy.zeros(len(xy), dtype=bool)
    for ring in product["rings"]:
        inside |= ROCKS.inside_ring(ring, xy)
    return inside[tri_idx].any(axis=1)


def _over_rocks(tile, nodes, tri_idx, land, dico_customzl):
    """``(alpha, tris)`` (``O4_Cliff_Rocks.rock_alpha``) of the rocks in
    the sea whose photo shows only water; ``(None, None)`` without one."""
    product = LIDAR_SHORE._load_product(tile)
    xy = nodes[:, :2] - (tile.lon, tile.lat)
    try:
        rings = ROCKS.photoless_rocks(
            tile, product, xy[tri_idx[~land]], dico_customzl, tile.mesh_zl,
            PHOTOS.luma_reader(tile))
    except Exception as error:
        UI.vprint(1, "-> Rocks the photo does not show: not read (%s); all "
                     "of them keep the photo." % (error,))
        rings = []
    if not rings:
        return None, None
    return ROCKS.rock_alpha(rings, xy, nodes[:, 2], tri_idx)


def _xplane_face_terrains(tile, layout, lonlat_all, dico_terrains,
                          overlay_terrains, textured_tris):
    """One terrain per X-Plane cliff texture and landclass
    material; per region its terrain index (None: its landclass has no
    cliff texture) and ``(contour, fall line)`` metres per repeat."""
    textures, placed = _placed_face_textures(tile, lonlat_all,
                                             layout.region_tris)
    bTERT, region_terrain, repeats = _face_terrains(
        tile, textures, placed, "cliff_", dico_terrains, overlay_terrains,
        textured_tris)
    used = Counter("%s %gx%g m%s" % (
        placed[t.dds][0], t.width_m, t.height_m,
        " + " + "; ".join(t.material) if t.material else "")
        for t in textures if t)
    UI.vprint(1, "-> Cliffs in the landclass's own textures: %s; %d region(s)"
                 " without one (left to the photo); placed as %s." % (
                     dict(used), sum(t is None for t in textures),
                     sorted({how for _t, how in placed.values()})))
    return bTERT, region_terrain, repeats


def _face_terrains(tile, textures, placed, prefix, dico_terrains,
                   overlay_terrains, textured_tris):
    """``(bTERT, region_terrain, repeats)``: one overlay terrain per
    (texture, material) of ``textures`` (per region a placed
    ``_CliffTexture`` or None), named with ``prefix``; per region its
    terrain index (None: not drawn) and ``(W, H)`` metres per repeat."""
    bTERT, region_terrain, repeats = b"", [], []
    for tex in textures:
        if tex is None:
            region_terrain.append(None)
            repeats.append(0.0)
            continue
        texture = placed[tex.dds][0]
        name = _face_terrain_name(texture, tex.material, prefix)
        if ("cliff", name) not in dico_terrains:
            terrain_idx = len(dico_terrains)
            dico_terrains[("cliff", name)] = terrain_idx
            overlay_terrains.add(terrain_idx)
            textured_tris[terrain_idx] = {}
            bTERT += bytes("terrain/" + _terrain_file(
                tile, name, texture, tex.material) + "\0", "ascii")
        region_terrain.append(dico_terrains[("cliff", name)])
        repeats.append((tex.width_m, tex.height_m))
    return bTERT, region_terrain, repeats


def _slope_band_layers(tile, emit, lonlat_all, slope, land, params, extra,
                       terrains):
    """Over the carried part of the overlay, the landclass's base and hill
    textures under its cliff texture, faded in by slope
    (``O4_Cliff_Bands``); returns the base and hill terrains' ``bTERT``
    (registered and drawn BEFORE the cliff layer, so under it) and the
    cliff layer's node opacity.  A region whose landclass gives no bands
    draws the cliff layer only, at the default bands."""
    layout, xyz, tri_idx = emit[:3]
    n = len(xyz)
    try:
        bands = LIBRARY.region_slope_bands(tile, lonlat_all,
                                           layout.region_tris)
    except Exception as error:
        UI.vprint(1, "-> Cliff faces: slope bands not read (%s)." % (error,))
        bands = []
    bands = list(bands) + [None] * (len(layout.region_tris) - len(bands))
    steepest = FACES.node_steepest(tri_idx, slope, land, n)
    alphas = BANDS.band_alphas(
        steepest, FACES.slope_ramp(steepest, params.slope_lo,
                                   params.slope_hi), extra,
        BANDS.node_bands(layout, tri_idx, [
            b and (*b.hill_band, *b.cliff_band) for b in bands], n))
    hill = [b and b.hill for b in bands]
    base = [b and b.base for b in bands]
    placed = _place_textures(tile, [t for t in hill + base if t])
    bTERT = b""
    for layer, textures in (("base", base), ("hill", hill)):
        textures = [t if t and t.dds in placed else None for t in textures]
        tert, region_terrain, repeats = _face_terrains(
            tile, textures, placed, "cliff_%s_" % layer, *terrains)
        bTERT += tert
        if layer == "base":
            _emit_charts(*emit, region_terrain, terrains[2], repeats,
                         alpha=alphas["base"], plan_only=True)
        else:
            _emit_charts(*emit, region_terrain, terrains[2], repeats,
                         alpha=alphas["hill"], plan_repeats=[
                             b.hill_projected if b else 0.0 for b in bands])
    _report_bands(layout, tri_idx, extra, alphas, bands)
    return bTERT, alphas["cliff"]


def _report_bands(layout, tri_idx, extra, alphas, bands):
    carried = layout.tris[extra[tri_idx[layout.tris]].max(1) > 0]
    top = numpy.bincount(BANDS.dominant_layers(tri_idx, carried, alphas),
                         minlength=3)
    no_rock = int((alphas["cliff"][tri_idx[carried]].max(1) <= 0).sum())
    UI.vprint(1, "-> Cliffs in the landclass's own textures, by slope:"
                 " %d carried triangle(s) of %d;"
                 " shown as base %d, hill %d, cliff %d; %d with no cliff "
                 "texture at all; %d of %d region(s) with landclass bands."
              % (len(carried), len(layout.tris), *top.tolist(), no_rock,
                 sum(b is not None for b in bands), len(bands)))


def _face_terrain_name(texture, material, prefix="cliff_"):
    """``cliff_<texture>[_<material hash>]``: one terrain per (texture,
    landclass material), so two landclasses sharing a rock texture but not
    a decal never share a ``.ter``; ``prefix`` keeps the slope layers'
    terrains apart from the cliff layer's."""
    name = prefix + texture.rsplit("/", 1)[-1][: -len(".dds")]
    if material:
        name += "_" + hashlib.sha1("\n".join(material).encode(
            "utf-8")).hexdigest()[:8]
    return name


def _placed_face_textures(tile, lonlat_all, region_tris):
    """Per region the X-Plane cliff texture (``_CliffTexture``) its
    terrain is drawn with, or None -- no landclass cliff texture, a DDS
    the install lacks, or one that could not be placed in
    ``textures/_shared``: that region is left to the photo, as with the
    option off.  Also ``{dds: (relative path, how placed)}``.  Never
    raises: a failure to read the install leaves every region None."""
    textures = _region_textures(tile, lonlat_all, region_tris)
    placed = _place_textures(tile, [t for t in textures if t])
    return [t if t and t[0] in placed else None for t in textures], placed


def _place_textures(tile, textures):
    """``{dds: (relative path, how placed)}`` of the ``_CliffTexture``s
    placed in ``textures/_shared``; one that cannot be is left out."""
    placed = {}
    for tex in {t[0]: t for t in textures}.values():
        try:
            placed[tex[0]] = LIBRARY.install_texture(tile, tex)
        except OSError as error:
            UI.vprint(1, "-> Cliff faces: could not place", tex[0],
                      "(%s); its regions are left to the photo." % (error,))
    return placed


def _chart_points(layout, chart_id, tris, xyz, tri_idx, repeat_m):
    """``{node: (s, t)}`` quantised face coordinates of one chart;
    ``repeat_m`` is metres of face per repeat, one number or ``(along the
    contour, down the fall line)``."""
    nodes = numpy.unique(tri_idx[tris])
    uv = layout.chart_uv(chart_id, xyz[nodes], numpy.asarray(repeat_m,
                                                             float))
    uv -= numpy.floor(uv.min(0))
    if uv.max() > UV_RANGE:
        UI.vprint(2, "     cliff chart", chart_id, "wider than the UV range;"
                     " clamped.")
    q = numpy.round(numpy.clip(uv / UV_RANGE, 0.0, 1.0) * 65535).astype(int)
    return dict(zip(nodes.tolist(), map(tuple, q.tolist()), strict=True))


def _emit_charts(layout, xyz, tri_idx, node_icoords, idx_node_to_idx_pool,
                 point_pools, band_base, region_terrain, textured_tris,
                 repeats, alpha=None, plan_repeats=None, plan_only=False,
                 faces_only=False):
    """``repeats[r]``: metres of face per texture repeat in region r (one
    number, or per axis as :func:`_chart_points` takes it); a
    region whose terrain is None is not drawn.  ``alpha`` (n,) node
    opacity (default the layout's; a triangle with none is not drawn),
    ``plan_repeats[r]`` the repeats on region r's plan chart (default
    ``repeats``), ``plan_only``: every triangle in its plan chart,
    ``faces_only``: the gentle triangles (the plan charts) are not drawn."""
    alpha = layout.alpha if alpha is None else alpha
    plan = layout.plan_charts()
    by_chart = {}
    for t, c in zip(layout.tris.tolist(), layout.chart.tolist(), strict=True):
        if plan_only:
            c = plan[layout.chart_region[c]]
        by_chart.setdefault(c, []).append(t)
    for chart_id, tris in by_chart.items():
        region = layout.chart_region[chart_id]
        if region_terrain[region] is None or (
                faces_only and chart_id == plan[region]):
            continue
        tris = [t for t in tris if alpha[tri_idx[t]].max() > 0]
        if not tris:
            continue
        terrain = textured_tris[region_terrain[region]]
        st = _chart_points(layout, chart_id, tris, xyz, tri_idx,
                           plan_repeats[region] if plan_repeats is not None
                           and chart_id == plan[region] else repeats[region])
        slots = {}
        for t in tris:
            n1, n2, n3 = tri_idx[t].tolist()
            tri_p = array.array("H")
            for n in (n1, n3, n2):  # X-Plane's winding, as the base mesh
                if n not in slots:
                    pool, pos = point_pools.slot(idx_node_to_idx_pool[n]
                                                 + band_base)
                    point_pools.points[pool].extend(
                        node_icoords[5 * n: 5 * n + 5])
                    a = float(alpha[n])
                    point_pools.points[pool].extend(
                        (*st[n], 32768, int(round(a / 2 * 65535))))
                    slots[n] = (pool, pos)
                tri_p.extend(slots[n])
            if (tri_p[:2] == tri_p[2:4] or tri_p[2:4] == tri_p[4:]
                    or tri_p[4:] == tri_p[:2]):
                continue
            if tri_p[0] == tri_p[2] == tri_p[4]:
                terrain.setdefault(tri_p[0], array.array("H")).extend(
                    (tri_p[1], tri_p[3], tri_p[5]))
            else:
                terrain.setdefault("cross-pool", array.array("H")).extend(tri_p)

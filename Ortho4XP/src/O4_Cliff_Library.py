"""X-Plane's own rock for the cliff overlay (#2096).

* :func:`rock_picture` -- a picture of steep rock, planted or bare, that the
  overlay draws on the tile's steep faces in the photo's colours;
* the landclass textures the rocks in the sea are drawn in
  (``O4_Cliff_Rocks``): the ``.ter`` X-Plane's DEFAULT mesh puts at that spot
  (the default Global Scenery DSF, ``O4_Default_Terrain_Map``) names a
  texture for flat, hilly (``AUTO_SLOPE_HILL``) and cliff
  (``AUTO_SLOPE_CLIFF``) ground.  X-Plane projects them from above; the
  overlay lays them W x H metres on the face (:class:`_CliffTexture`).
"""
from __future__ import annotations

import os
import struct
from collections import Counter
from typing import NamedTuple

import numpy
import O4_Default_Terrain_Map as DEFTER
import O4_UI_Utils as UI

__all__ = ["MATERIAL_KEYS", "install_texture", "region_cliff_textures",
           "region_slope_bands", "rock_picture", "scenery_dir"]

def scenery_dir():
    """The Custom Scenery folder set in the app (``custom_scenery_dir``):
    with no ``custom_overlay_src``, the default DSF is read from the
    ``Global Scenery`` beside it, as the overlay step does."""
    import O4_Config_Utils as CFG
    return getattr(CFG, "custom_scenery_dir", "") or ""


def _triangle_terrains(terrain_map, lonlat):
    """Library path per triangle (``lonlat`` (k, 3, 2)); a water or
    unprojected landclass takes its region's running majority, as the
    default-land path does."""
    paths = terrain_map.terrain_paths
    out, majority = [], Counter()
    centroids = lonlat.mean(1)
    for i in terrain_map.terrain_indices_at(centroids[:, 0], centroids[:, 1]):
        path = paths[i] if 0 <= i < len(paths) else ""
        if (not path or DEFTER.is_water_terrain(path)
                or terrain_map.is_projected(i) is False):
            path = majority.most_common(1)[0][0] if majority else ""
        else:
            majority[path] += 1
        out.append(path)
    fallback = majority.most_common(1)[0][0] if majority else ""
    return [p or fallback for p in out]


# ── X-Plane's textures ─────────────────────────────────────────────────

#: The scenery pack whose library.txt carries the landclass terrains.
_WORLD_TERRAIN = os.path.join("Resources", "default scenery",
                              "1000 world terrain")


def _world_library(xplane_root):
    """``{virtual path: physical .ter}`` of the generic (``REGION all``),
    summer entries of the world-terrain library.  The shared resolver
    (``auto_patch.agp_reader``) reads ``EXPORT`` only, and every landclass
    terrain is an ``EXPORT_EXCLUDE`` / ``EXPORT_EXCLUDE_SEASON`` row."""
    root = os.path.join(xplane_root, _WORLD_TERRAIN)
    out, region = {}, None
    try:
        lines = open(os.path.join(root, "library.txt"), encoding="utf-8",
                     errors="replace").read().splitlines()
    except OSError:
        return out
    for line in lines:
        f = line.split()
        if f[:1] == ["REGION"]:
            region = f[1] if len(f) > 1 else None
        elif region == "all" and f and f[0].startswith("EXPORT"):
            if f[0].endswith("_SEASON"):
                if "sum" not in f[1].split(","):
                    continue
                f = f[1:]
            if len(f) >= 3:
                out.setdefault(f[1], os.path.normpath(
                    os.path.join(root, f[2])))
    return out


#: Pictures of steep rock with plants on it, and bare.
_ROCKS = {True: "rock_tmp_wet_steep_d.dds", False: "rock_cld_dry_steep_d.dds"}


def rock_picture(tile, planted):
    """X-Plane's picture of steep rock as (h, w, 3) uint8 RGB; an OSError
    when the X-Plane install or the file cannot be found."""
    import O4_Overlay_Utils as OVL
    from PIL import Image
    root = DEFTER.xplane_root_of(OVL.source_dsf(tile.lat, tile.lon,
                                                scenery_dir()))
    if not root:
        raise FileNotFoundError("no X-Plane install")
    with Image.open(os.path.join(root, _WORLD_TERRAIN, "textures10", "soil",
                                 _ROCKS[planted])) as image:
        return numpy.asarray(image.convert("RGB"))


#: ``.ter`` lines of the landclass that are carried into the cliff terrain:
#: its detail decals (``DECAL_LIB``, X-Plane's fine detail layer; projected
#: or keyed on the texture, so they need no extra point planes) and its
#: material roughness.  ``NORMAL_TEX`` is left out: in the landclasses it
#: is a turf normal map scaled on the BASE texture, not on the rock.
MATERIAL_KEYS = ("DECAL_LIB", "SUPER_ROUGHNESS")


class _CliffTexture(NamedTuple):
    """A landclass's ``AUTO_SLOPE_CLIFF`` texture: the DDS, the metres of
    face one repeat covers along the contour (``width_m``) and down the
    fall line (``height_m``), and the landclass's :data:`MATERIAL_KEYS`
    lines."""
    dds: str
    width_m: float
    height_m: float
    material: tuple = ()


def _ter_lines(ter_path):
    """``(lines, material)`` of a ``.ter`` file (``material``: its
    :data:`MATERIAL_KEYS` lines), or None when it cannot be read."""
    try:
        lines = open(ter_path, encoding="utf-8", errors="replace").read(
        ).splitlines()
    except OSError:
        return None
    material = tuple(" ".join(f) for f in map(str.split, lines)
                     if f[:1] and f[0] in MATERIAL_KEYS)
    return lines, material


def _face_texture(ter_path, row, material):
    """The :class:`_CliffTexture` of an ``AUTO_SLOPE_* W H lo hi dds`` row
    (split), or None when its DDS is missing: W m along the contour and
    ``W * rows / columns`` m down the fall line (H when the DDS header
    cannot be read)."""
    dds = os.path.normpath(os.path.join(os.path.dirname(ter_path), row[5]))
    if not os.path.isfile(dds):
        return None
    width = float(row[1])
    size = _dds_size(dds)
    height = width * size[1] / size[0] if size else float(row[2])
    return _CliffTexture(dds, width, height, material)


def _cliff_texture(ter_path):
    """The :class:`_CliffTexture` of a ``.ter`` file, or None.

    ``AUTO_SLOPE_CLIFF W H lo hi dds``: the art is a face-on photo of
    rock, so it is unstretched on the face when its pixels are square
    there: W m along the contour and ``W * rows / columns`` m down the fall
    line (2048 x 512 px -> 2840 x 710 m).  That is the ``.ter``'s own H on
    most rows, but not all (``cliff_tmp_wet``, 2048 x 512 px, is also
    listed at 2160 x 1080 m), so the pixels decide; H only when the DDS
    header cannot be read.  (#2096 follow-up: one W on both axes
    stretched the fall line x4 here, the owner's vertical streaks.)"""
    read = _ter_lines(ter_path)
    if read is None:
        return None
    lines, material = read
    for line in lines:
        f = line.split()
        if f[:1] == ["AUTO_SLOPE_CLIFF"] and len(f) >= 6:
            found = _face_texture(ter_path, f, material)
            if found:
                return found
    return None


class _SlopeBands(NamedTuple):
    """What a landclass draws by slope, below its cliff texture (#2102
    follow-up): ``hill`` its ``AUTO_SLOPE_HILL`` texture laid on a face
    (a :class:`_CliffTexture`) and ``hill_projected`` its ``(W, H)`` metres
    projected from above; ``base`` its ``BASE_TEX`` at its ``PROJECTED``
    size; ``hill_band`` / ``cliff_band`` the ``(lo, hi)`` degrees over
    which X-Plane fades the hill and the cliff texture in.  ``hill`` or
    ``base`` is None when its DDS is missing."""
    hill: object
    hill_projected: tuple
    base: object
    hill_band: tuple
    cliff_band: tuple


def _slope_bands(ter_path):
    """The :class:`_SlopeBands` of a ``.ter`` file, or None when it has no
    ``AUTO_SLOPE_HILL`` and ``AUTO_SLOPE_CLIFF`` rows."""
    read = _ter_lines(ter_path)
    if read is None:
        return None
    lines, material = read
    rows = {}
    for line in lines:
        f = line.split()
        if f[:1] and f[0] not in rows:
            rows[f[0]] = f
    hill, cliff = rows.get("AUTO_SLOPE_HILL"), rows.get("AUTO_SLOPE_CLIFF")
    if not (hill and cliff and len(hill) >= 6 and len(cliff) >= 6):
        return None
    base = None
    tex, size = rows.get("BASE_TEX"), rows.get("PROJECTED")
    if tex and size and len(tex) >= 2 and len(size) >= 3:
        dds = os.path.normpath(os.path.join(os.path.dirname(ter_path),
                                            tex[1]))
        if os.path.isfile(dds):
            base = _CliffTexture(dds, float(size[1]), float(size[2]),
                                 material)
    return _SlopeBands(_face_texture(ter_path, hill, material),
                       (float(hill[1]), float(hill[2])), base,
                       (float(hill[3]), float(hill[4])),
                       (float(cliff[3]), float(cliff[4])))


def _dds_size(path):
    """``(columns, rows)`` of a DDS file from its header, or None."""
    try:
        with open(path, "rb") as f:
            head = f.read(20)
    except OSError:
        return None
    if len(head) < 20 or head[:4] != b"DDS ":
        return None
    rows, columns = struct.unpack("<II", head[12:20])
    return (columns, rows) if rows and columns else None


def _region_landclasses(tile, lonlat, region_tris, warn):
    """Per region, the physical ``.ter`` of the landclass the default DSF
    has under most of its triangles, or, when that one has no cliff
    texture (water, a flat class), of the nearest landclass of the tile
    that has one (None when none has); an empty list when the default
    DSF or the X-Plane install cannot be read (``warn`` then names what
    needed it)."""
    terrain_map = DEFTER.DefaultTerrainMap.from_tile(tile.lat, tile.lon,
                                                     scenery_dir())
    root = getattr(terrain_map, "_xplane_root", None)
    if terrain_map is None or not root:
        UI.lvprint(1, "WARNING: %s needs the default Global Scenery DSF and"
                      " the X-Plane install; no cliff overlay." % warn)
        return []
    library = _world_library(root)
    out = []
    for tris in region_tris:
        paths = [p for p in _triangle_terrains(terrain_map, lonlat[tris])
                 if p]
        path = Counter(paths).most_common(1)[0][0] if paths else ""
        out.append(library.get(path))
    bare = [r for r, texture in enumerate(_per_landclass(out, _cliff_texture))
            if texture is None]
    for r, ter in zip(bare, _nearest_cliff_landclasses(
            terrain_map, library, [lonlat[region_tris[r]] for r in bare]),
            strict=True):
        out[r] = ter or out[r]
    return out


def _nearest_cliff_landclasses(terrain_map, library, regions):
    """Per region (its triangles' (k, 3, 2) lon, lat), the ``.ter`` of the
    land class with a cliff texture nearest its middle, or None."""
    if not regions:
        return []
    paths = terrain_map.terrain_paths
    ters = [library.get(path) for path in paths]
    wanted = [i for i, texture in enumerate(
        _per_landclass(ters, _cliff_texture))
        if texture is not None and not DEFTER.is_water_terrain(paths[i])
        and terrain_map.is_projected(i) is not False]
    middles = numpy.array([lonlat.mean((0, 1)) for lonlat in regions])
    return [ters[i] if i >= 0 else None
            for i in terrain_map.nearest_terrain_indices(
                middles[:, 0], middles[:, 1], wanted)]


def _per_landclass(ters, read):
    seen = {}
    for ter in ters:
        if ter not in seen:
            seen[ter] = read(ter) if ter else None
    return [seen[ter] for ter in ters]


def region_cliff_textures(tile, lonlat, region_tris):
    """Per region, the cliff texture of its landclass
    (:func:`_region_landclasses`; None when it has none); ``lonlat`` is
    every mesh triangle's (3, 2) lon, lat.  An empty list when the default
    DSF or the X-Plane install cannot be read."""
    return _per_landclass(_region_landclasses(
        tile, lonlat, region_tris, "cliff_textures=xpface"),
        _cliff_texture)


def region_slope_bands(tile, lonlat, region_tris):
    """Per region, the :class:`_SlopeBands` of the same landclass as
    :func:`region_cliff_textures` (None when it has none)."""
    return _per_landclass(_region_landclasses(
        tile, lonlat, region_tris, "the cliff overlay's slope bands"),
        _slope_bands)


def _shared_name(dds_path):
    """``xp_textures10_soil_cliff_wrm_dry.dds``: the texture's path under
    the world-terrain pack, flattened (two seasons share base names)."""
    path = dds_path.replace("\\", "/")
    marker = _WORLD_TERRAIN.replace("\\", "/").rsplit("/", 1)[-1] + "/"
    rest = path.split(marker, 1)[1] if marker in path else (
        path.rsplit("/", 1)[-1])
    return "xp_" + rest.replace("/", "_")


def install_texture(tile, cliff_texture):
    """Place X-Plane's texture ONCE per pack, never copied per tile (owner
    2026-11-15): in the build's ``textures/_shared/`` as a link to the
    user's own install (``O4_World_Pack.share_file``: symbolic link, else
    hard link, else a copy).  When the tiles' home is the World pack, the
    pack's own ``textures/_shared/`` file is placed first and the build's
    is linked to it, so even a copy is made once.  Returns the texture's
    path relative to ``textures/`` (what the ``.ter`` names) and how the
    build's file was placed."""
    import O4_File_Names as FNAMES
    import O4_World_Pack as WP
    name = _shared_name(cliff_texture[0])
    source = cliff_texture[0]
    world = FNAMES.world_home()
    if world:
        home = os.path.join(world, "textures", WP.SHARED_DIR, name)
        WP.share_file(source, home, symlink=True)
        source = home
    how = WP.share_file(source, os.path.join(
        tile.build_dir, "textures", WP.SHARED_DIR, name), symlink=True)
    return WP.SHARED_DIR + "/" + name, how

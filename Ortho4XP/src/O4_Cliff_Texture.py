"""The colour of the cliff overlay's rock (#2096).

X-Plane ships good pictures of rock, in the wrong colour for most cliffs;
the photo has the right colour, smeared down the face.  So the overlay draws
X-Plane's rock in the colours the photo has round the tile's own steep faces:

* the faces' colours are sorted into at most :data:`CLASSES` classes
  (:func:`colour_classes`), each one copy of the rock picture with its CIE
  Lab mean and spread moved there (:func:`tinted`);
* a face blends the classes near its own colour (:func:`class_opacity`);
* the picture's own cracks are shaded as relief (:func:`bumps`): they are finer
  than any elevation of a face seen from above.

``_srgb_to_lab`` / ``_lab_to_srgb`` are the D65 sRGB <-> CIE L*a*b*
formulas.
"""
from __future__ import annotations

import numpy

__all__ = ["CLASSES", "blend_ramp", "bumps", "class_opacity", "colour_classes",
           "face_colours", "tinted"]

#: Copies of the rock picture a tile may have.
CLASSES = 3
#: The photo's shadow is drawn no darker than this (L*), and a cast of the
#: whole photo no stronger than this (a*, b*).
DARKEST = 20.0
STRONGEST = 14.0
#: Below this L* a face is in shadow, whose cast is the sky's, not the rock's:
#: from here to :data:`DARKEST` it fades to grey.
SHADED = 32.0
#: Greenness (Lab, minus a) from which a photo shows some and only plants.
PLANT_GREEN = (1.0, 4.0)
#: What :func:`lava_colours` draws the photo's colours towards.
LAVA = (24.0, 0.5, 5.5)
#: Two colours this far apart (Lab) share little of a face, and a class with
#: less than the least share is not drawn there.
BLEND_LAB = 6.0
LEAST_SHARE = 0.12
#: The relief of the rock picture: what is darker than its surroundings (texels)
#: lies deeper, its slopes this steep (degrees, rms).
RELIEF_TEXELS = 12.0
RELIEF_DEG = 20.0

_M = numpy.array([[0.4124564, 0.3575761, 0.1804375],
                  [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
_WHITE = numpy.array([0.95047, 1.0, 1.08883])


def _srgb_to_lab(rgb):
    """(..., 3) uint8 sRGB -> float CIE Lab (D65)."""
    c = numpy.asarray(rgb, dtype=float) / 255.0
    c = numpy.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = c @ _M.T / _WHITE
    f = numpy.where(xyz > (6 / 29) ** 3, numpy.cbrt(xyz),
                    xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return numpy.stack((116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]),
                        200 * (f[..., 1] - f[..., 2])), -1)


def _lab_to_srgb(lab):
    """float CIE Lab (D65) -> (..., 3) uint8 sRGB."""
    lab = numpy.asarray(lab, dtype=float)
    fy = (lab[..., 0] + 16) / 116
    f = numpy.stack((fy + lab[..., 1] / 500, fy, fy - lab[..., 2] / 200), -1)
    xyz = numpy.where(f > 6 / 29, f ** 3, 3 * (6 / 29) ** 2 * (f - 4 / 29))
    c = (xyz * _WHITE) @ numpy.linalg.inv(_M).T
    c = numpy.clip(c, 0.0, 1.0)
    c = numpy.where(c <= 0.0031308, 12.92 * c,
                    1.055 * c ** (1 / 2.4) - 0.055)
    return numpy.round(c * 255).astype(numpy.uint8)


def _match_lab(rgb, mean, std):
    """``rgb`` with its Lab mean and per-channel spread moved to ``mean`` /
    ``std`` (Reinhard-style transfer in Lab)."""
    lab = _srgb_to_lab(rgb)
    flat = lab.reshape(-1, 3)
    src_mean, src_std = flat.mean(0), flat.std(0) + 1e-6
    out = (lab - src_mean) * (numpy.asarray(std) / src_std) + mean
    return _lab_to_srgb(out)


def blend_ramp(height=64, width=4):
    """The border texture of the cliff terrain: grey ``1 - |2t - 1|`` down
    its rows, so a vertex whose second texture pair is ``(0.5, alpha / 2)``
    draws the cliff texture at opacity ``alpha`` whichever way up X-Plane
    reads rows.  (h, w) uint8."""
    t = (numpy.arange(height) + 0.5) / height
    col = numpy.round(255 * (1 - numpy.abs(2 * t - 1))).astype(numpy.uint8)
    return numpy.repeat(col[:, None], width, 1)


def face_colours(rgb):
    """The (n, 3) Lab colours to draw faces in whose photo reads ``rgb``
    ((n, 3), NaN where there is none: those take the others' mean).  None
    when no face has a photo."""
    known = numpy.isfinite(rgb).all(axis=1)
    if not known.any():
        return None
    lab = numpy.empty(rgb.shape)
    lab[known] = _srgb_to_lab(numpy.clip(rgb[known], 0, 255))
    lab[known, 0] = numpy.maximum(lab[known, 0], DARKEST)
    lab[known, 1:] = numpy.clip(lab[known, 1:], -STRONGEST, STRONGEST)
    lab[known, 1:] *= numpy.clip(
        (lab[known, :1] - DARKEST) / (SHADED - DARKEST), 0, 1)
    lab[~known] = lab[known].mean(axis=0)
    return lab


def colour_classes(lab):
    """(k, 3) mean Lab colours of at most :data:`CLASSES` classes of the
    colours ``lab``, darkest first: one of the faces in shadow, the others of
    the lit ones, however few those are."""
    shaded = lab[:, 0] < SHADED
    if shaded.all() or not shaded.any():
        return _means(lab, CLASSES)
    return numpy.vstack((lab[shaded].mean(axis=0),
                         _means(lab[~shaded], CLASSES - 1)))


def _means(lab, count):
    """At most ``count`` k-means centres of ``lab``, darkest first, from
    fixed quantiles, so the same faces always give the same classes."""
    sample = lab[:: max(1, len(lab) // 30000)]
    order = numpy.argsort(sample[:, 0], kind="stable")
    first = ((2 * numpy.arange(count) + 1) * len(order)) // (2 * count)
    centres = numpy.unique(sample[order[first]], axis=0)
    for _round in range(20):
        nearest = ((sample[:, None] - centres) ** 2).sum(axis=2).argmin(axis=1)
        centres = numpy.array([
            sample[nearest == k].mean(axis=0) if (nearest == k).any()
            else centres[k] for k in range(len(centres))])
    return centres[numpy.argsort(centres[:, 0], kind="stable")]


def class_opacity(lab, centres):
    """(n, k) opacity of each class's layer on faces of colour ``lab``, the
    layers drawn in order: together they show each class by its nearness."""
    away = numpy.sqrt(((lab[:, None] - centres) ** 2).sum(axis=2))
    near = numpy.exp(-((away - away.min(axis=1, keepdims=True))
                       / BLEND_LAB) ** 2)
    share = near / near.sum(axis=1, keepdims=True)
    share[share < LEAST_SHARE] = 0.0
    return share / numpy.cumsum(share, axis=1).clip(1e-9)


def tinted(rock, centre):
    """The picture ``rock`` in the colour ``centre``: a dark class with less
    contrast, as a face in shadow has."""
    spread = _srgb_to_lab(rock[::4, ::4]).reshape(-1, 3).std(axis=0)
    return _match_lab(rock, centre, spread * (
        min(1.0, 0.35 + centre[0] / 60.0), 0.8, 0.8))


def bare(rgb):
    """(n,) how surely the photo colours ``rgb`` (NaN: none) are bare rock
    and not plants: 0 where they are green, 1 where they are not."""
    known = numpy.isfinite(rgb).all(axis=1)
    out = numpy.zeros(len(rgb))
    green = -_srgb_to_lab(numpy.clip(rgb[known], 0, 255))[:, 1]
    out[known] = numpy.clip((PLANT_GREEN[1] - green)
                            / (PLANT_GREEN[1] - PLANT_GREEN[0]), 0, 1)
    return out


def lava_colours(lab):
    """The photo's colours ``lab`` as dark lava shows them on a wall: a
    photo from above has it sunlit and dusty, or black in shadow."""
    return numpy.asarray(lab) * (0.36, 0.45, 0.4) + LAVA


def _normal_map(right, up):
    """The (h, w, 3) uint8 tangent-space normal map of the two slopes."""
    normal = numpy.dstack((-right, -up, numpy.ones_like(right)))
    normal /= numpy.linalg.norm(normal, axis=2, keepdims=True)
    return numpy.round((normal + 1.0) * 127.5).astype(numpy.uint8)


def painted(wall, metre):
    """``(picture, normal map)`` of a wall that stands out ``wall`` metres
    at ``metre`` texels each: its clefts dark, its faces lit by the sim."""
    from scipy.ndimage import gaussian_filter

    def sunk(metres, depth):
        return (gaussian_filter(wall, metres * metre, mode="wrap")
                - wall) / depth
    shade = (1 - 0.42 * numpy.clip(sunk(0.7, 0.55), -0.5, 1.3)
             - 0.25 * numpy.clip(sunk(2.6, 1.1), -0.6, 1.2))
    grey = numpy.clip(118 * numpy.clip(shade, 0.25, 1.4), 0, 255)
    right = (numpy.roll(wall, -1, 1) - numpy.roll(wall, 1, 1)) * metre / 2
    up = (numpy.roll(wall, 1, 0) - numpy.roll(wall, -1, 0)) * metre / 2
    return (numpy.repeat(grey.astype(numpy.uint8)[..., None], 3, 2),
            _normal_map(0.75 * right, 0.75 * up))


def bumps(rock):
    """The picture ``rock`` as a tangent-space normal map, (h, w, 3) uint8,
    green up the face: its dark cracks lie deep.  It wraps as the picture."""
    from scipy.ndimage import gaussian_filter
    light = rock[..., :3].astype(float) @ (0.3, 0.59, 0.11)
    depth = (gaussian_filter(light, 0.7, mode="wrap")
             - gaussian_filter(light, RELIEF_TEXELS, mode="wrap"))
    right = (numpy.roll(depth, -1, 1) - numpy.roll(depth, 1, 1)) / 2
    up = (numpy.roll(depth, 1, 0) - numpy.roll(depth, -1, 0)) / 2
    steep = (numpy.tan(numpy.radians(RELIEF_DEG))
             / max(1e-9, numpy.sqrt((right ** 2 + up ** 2).mean())))
    return _normal_map(right * steep, up * steep)

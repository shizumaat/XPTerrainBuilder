"""Ordnance Survey National Grid square names (EPSG:27700), both ways.

Great Britain's lidar programmes name their tiles by OS grid square:
Scotland's bucket (``os_grid_bucket``) by ``NS16`` / ``NS16NE`` /
``NR5712``, the Environment Agency's bulk download (``tile_grid_http``
with ``{os_grid_ref}``) by the kilometre reference of the tile's
south-west corner, ``SK2530``.  The two 100 km letters follow the
national grid's 5 x 5 lettering without ``I``.
"""

__all__ = [
    "OS_GRID_LETTERS",
    "ordnance_survey_reference",
    "ordnance_survey_square_extent",
]

OS_GRID_LETTERS = "ABCDEFGHJKLMNOPQRSTUVWXYZ"  # no I, the OS way


def ordnance_survey_square_extent(square_name):
    """The (x0, y0, x1, y1) EPSG:27700 extent of an OS grid square name.

    Handles three forms: two letters + two digits (10 km, ``NS16``), the
    same + a quadrant (5 km, ``NS16NE``), and two letters + four digits
    (1 km, ``NR5712``).  Returns ``None`` for anything else.
    """
    name = square_name.upper()
    if (
        len(name) < 4
        or name[0] not in OS_GRID_LETTERS
        or name[1] not in OS_GRID_LETTERS
    ):
        return None
    first = OS_GRID_LETTERS.index(name[0])
    second = OS_GRID_LETTERS.index(name[1])
    easting_100km = ((first - 2) % 5) * 500000 + (second % 5) * 100000
    northing_100km = (19 - (first // 5) * 5) * 100000 - (
        second // 5
    ) * 100000
    rest = name[2:]
    if len(rest) == 4 and rest.isdigit():
        x0 = easting_100km + int(rest[:2]) * 1000
        y0 = northing_100km + int(rest[2:]) * 1000
        return (x0, y0, x0 + 1000, y0 + 1000)
    if len(rest) >= 2 and rest[:2].isdigit():
        x0 = easting_100km + int(rest[0]) * 10000
        y0 = northing_100km + int(rest[1]) * 10000
        quadrant = rest[2:4]
        if quadrant in ("NE", "NW", "SE", "SW"):
            if quadrant[1] == "E":
                x0 += 5000
            if quadrant[0] == "N":
                y0 += 5000
            return (x0, y0, x0 + 5000, y0 + 5000)
        if not rest[2:]:
            return (x0, y0, x0 + 10000, y0 + 10000)
    return None


def ordnance_survey_reference(easting_m, northing_m):
    """The kilometre reference of the 1 km square holding a point:
    ``(425000, 330000) -> "SK2530"``; ``None`` off the national grid
    (0 <= easting < 700 km, 0 <= northing < 1300 km)."""
    easting_m = int(easting_m)
    northing_m = int(northing_m)
    if not (0 <= easting_m < 700000 and 0 <= northing_m < 1300000):
        return None
    east_100km = easting_m // 100000
    north_100km = northing_m // 100000
    first = (19 - north_100km) - (19 - north_100km) % 5 + (
        east_100km + 10) // 5
    second = (19 - north_100km) * 5 % 25 + east_100km % 5
    return "%s%s%02d%02d" % (
        OS_GRID_LETTERS[first], OS_GRID_LETTERS[second],
        easting_m % 100000 // 1000, northing_m % 100000 // 1000)

"""Twins for :mod:`O4_Airport_Apt_Identity`: a tile's airports take their
code and extent from apt.dat (the offline airport index), OSM aerodromes
the fallback.  Synthetic index entries and dictionaries only."""
from shapely import geometry

import O4_Airport_Apt_Identity as ID
import O4_Airport_Index as AIRPORT_INDEX


def _entry(code, lat, lon, extent, category="icao_airport", runway_m=3000,
           name="Synthetic"):
    return AIRPORT_INDEX.AirportEntry(
        code=code, name=name, city="", country="", lat=lat, lon=lon,
        category=category, extent=extent, runway_m=runway_m)


def _osm(key_type, name, boundary=None, repr_node=(0.0, 0.0)):
    return {"key_type": key_type, "name": name, "repr_node": repr_node,
            "boundary": boundary, "runway": [], "runway_as_rel": [],
            "taxiway": [], "apron": [], "hangar": []}


BIG = _entry("ZZZZ", 33.94, -118.41, (33.93, -118.44, 33.95, -118.38))


def test_airport_without_aerodrome_is_seeded_under_its_code():
    dico = {}
    assert ID.adopt_apt_dat_identities(dico, [BIG]) == 1
    seed = dico["ZZZZ"]
    assert seed["key_type"] == "icao" and seed[ID.SEED_FLAG]
    assert seed["boundary"].bounds == (-118.44, 33.93, -118.38, 33.95)
    assert seed["repr_node"] == (-118.41, 33.94)


def test_seed_kept_only_when_a_surface_attached():
    dico = {}
    ID.adopt_apt_dat_identities(dico, [BIG])
    assert ID.drop_unclaimed_seeds(dico) == [] and dico == {}
    ID.adopt_apt_dat_identities(dico, [BIG])
    dico["ZZZZ"]["runway"].append(-7)
    assert ID.drop_unclaimed_seeds(dico) == ["ZZZZ"]
    assert ID.SEED_FLAG not in dico["ZZZZ"]


def test_uncoded_aerodrome_takes_the_apt_dat_code_it_overlaps_most():
    small = _entry("YYYY", 33.94, -118.43, (33.939, -118.431, 33.941, -118.429))
    dico = {"Some Airfield": _osm(
        "name", "Some Airfield",
        geometry.box(-118.44, 33.93, -118.38, 33.95), (-118.41, 33.94))}
    assert ID.adopt_apt_dat_identities(dico, [small, BIG]) == 1
    assert dico["ZZZZ"]["name"] == "Some Airfield"
    assert dico["ZZZZ"]["key_type"] == "icao"
    assert "YYYY" in dico and dico["YYYY"][ID.SEED_FLAG]


def test_osm_icao_tag_is_kept_and_claims_the_overlapped_airport():
    dico = {"QQQQ": _osm("icao", "Tagged",
                         geometry.box(-118.44, 33.93, -118.38, 33.95))}
    assert ID.adopt_apt_dat_identities(dico, [BIG]) == 0
    assert set(dico) == {"QQQQ"}


def test_osm_code_known_to_apt_dat_keeps_its_key():
    dico = {"ZZZZ": _osm("icao", "Same",
                         geometry.box(-118.44, 33.93, -118.38, 33.95))}
    assert ID.adopt_apt_dat_identities(dico, [BIG]) == 0
    assert set(dico) == {"ZZZZ"} and dico["ZZZZ"]["key_type"] == "icao"


def test_implausible_extent_is_the_datum_only():
    # A stray boundary node half a world away (a real Global Airports row).
    stray = _entry("WT01", 33.86, -118.28, (0.74, -118.28, 33.86, 110.1),
                   category="airport", runway_m=450)
    dico = {"Blimp Base": _osm(
        "name", "Blimp Base", geometry.box(-118.29, 33.85, -118.27, 33.87),
        (-118.28, 33.86))}
    assert ID.adopt_apt_dat_identities(dico, [stray]) == 0
    # The datum lies inside the aerodrome: it is that airport, by point.
    assert set(dico) == {"WT01"} and dico["WT01"]["key_type"] == "local_ref"


def test_tile_selection_and_missing_index(tmp_path):
    cache = tmp_path / "index.tsv"
    assert ID.tile_apt_dat_airports(33, -119, str(cache), xplane_root="") == []
    cache.write_text(
        "O4AIRPORTIDX 6 3\n"
        "ZZZZ\tBig\t\t\t33.94\t-118.41\ticao_airport\t33.93\t-118.44\t33.95\t-118.38\t3000\t0\n"
        "HHHH\tPad\t\t\t33.5\t-118.5\theliport\t33.5\t-118.5\t33.5\t-118.5\t0\t9\n"
        "FARR\tFar\t\t\t40.0\t-100.0\ticao_airport\t39.9\t-100.1\t40.1\t-99.9\t2000\t2\n",
        encoding="utf-8", newline="\n")
    codes = [e.code for e in
             ID.tile_apt_dat_airports(33, -119, str(cache), xplane_root="")]
    # heliports are listed for the helipad pass (#2400); FARR is off-tile
    assert codes == ["ZZZZ", "HHHH"]


# ── closed [X] fields (owner 2026-10-19): no seed, no inset, unless a
#    Custom Scenery pack provides the airport ─────────────────────────────
import O4_Airport_Modes as MODES  # noqa: E402

CLOSED = _entry("XXXX", 33.94, -118.41, (33.93, -118.44, 33.95, -118.38),
                name="[X] Closed Field")


def test_closed_field_without_custom_pack_is_not_seeded():
    dico = {}
    assert ID.adopt_apt_dat_identities(
        dico, [CLOSED], custom_serves=lambda code: False) == 0
    assert dico == {}


def test_closed_field_osm_identity_gets_no_inset():
    dico = {"XXXX": _osm("icao", "Tagged",
                         geometry.box(-118.44, 33.93, -118.38, 33.95)),
            "Named": _osm("name", "Other",
                          geometry.box(-118.0, 33.5, -117.9, 33.6))}
    ID.adopt_apt_dat_identities(dico, [CLOSED],
                                custom_serves=lambda code: False)
    assert set(dico) == {"XXXX", "Named"}
    assert dico["XXXX"][MODES.INSET_EXCLUDED]
    assert MODES.inset_keys(dico, "All") == ["Named"]


def test_closed_field_with_custom_pack_is_seeded_and_inset():
    dico = {}
    assert ID.adopt_apt_dat_identities(
        dico, [CLOSED], custom_serves=lambda code: code == "XXXX") == 1
    assert MODES.INSET_EXCLUDED not in dico["XXXX"]
    assert MODES.inset_keys(dico, "ICAO") == ["XXXX"]


def _apt_dat(path, code):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("I\n1100 Version\n\n1 100 0 0 %s [X] Closed Field\n"
                    "100 30 1 0 0.25 0 2 0 09 33.94 -118.44 0 0 2 0 0 0 "
                    "27 33.94 -118.38 0 0 2 0 0 0\n\n99\n" % code,
                    encoding="utf-8", newline="\n")


def test_custom_pack_serves_reads_auto_patch_selection(tmp_path):
    root = tmp_path / "X-Plane"
    _apt_dat(root / "Global Scenery" / "Global Airports" / "Earth nav data"
             / "apt.dat", "XXXX")
    assert not ID.custom_pack_serves("XXXX", str(root))
    _apt_dat(root / "Custom Scenery" / "Some Pack" / "Earth nav data"
             / "apt.dat", "XXXX")
    assert ID.custom_pack_serves("XXXX", str(root))
    assert not ID.custom_pack_serves("XXXX", "")


# ── #2400: a heliport OSM shows only by an aeroway=helipad ──────────────
HELI = _entry("XHEL", 10.5, 20.5, (10.499, 20.499, 10.501, 20.501),
              category="heliport", runway_m=0)


class _Layer:
    """The OSM layer fields the helipad pass reads (absolute degrees)."""

    def __init__(self, pad_nodes=(), pad_ways=()):
        self.dicosmn, self.dicosmw = {}, {}
        self.dicosmtags = {"n": {}, "w": {}, "r": {}}
        for (osmid, lon_lat) in enumerate(pad_nodes, start=1):
            self.dicosmn[osmid] = lon_lat
            self.dicosmtags["n"][osmid] = {"aeroway": "helipad"}
        for (wayid, ring) in enumerate(pad_ways, start=-1):
            ids = []
            for lon_lat in ring:
                ids.append(1000 + len(self.dicosmn))
                self.dicosmn[ids[-1]] = lon_lat
            self.dicosmw[wayid] = ids
            self.dicosmtags["w"][wayid] = {"aeroway": "helipad"}


def test_heliport_never_takes_part_in_land_airport_seeding():
    dico = {}
    assert ID.adopt_apt_dat_identities(dico, [HELI]) == 0 and dico == {}


def test_heliport_seeded_by_a_helipad_node_inside_its_extent():
    dico = {}
    seeded = ID.seed_heliports_by_helipad(
        _Layer(pad_nodes=[(20.5002, 10.5001)]), dico, [HELI])
    assert seeded == ["XHEL"]
    record = dico["XHEL"]
    assert record[ID.HELIPAD_KEY] == [("n", 1)]
    assert record["key_type"] == "local_ref" and ID.SEED_FLAG not in record
    assert record["boundary"].bounds == (20.499, 10.499, 20.501, 10.501)


def test_heliport_seeded_by_a_helipad_way_crossing_its_extent():
    ring = [(20.5005, 10.5005), (20.502, 10.5005), (20.502, 10.502),
            (20.5005, 10.5005)]
    dico = {}
    assert ID.seed_heliports_by_helipad(
        _Layer(pad_ways=[ring]), dico, [HELI]) == ["XHEL"]
    assert dico["XHEL"][ID.HELIPAD_KEY] == [("w", -1)]


def test_heliport_without_a_helipad_or_under_an_airport_is_not_seeded():
    far = _Layer(pad_nodes=[(20.6, 10.6)])
    assert ID.seed_heliports_by_helipad(far, {}, [HELI]) == []
    near = _Layer(pad_nodes=[(20.5, 10.5)])
    covered = {"Field": _osm("name", "Field",
                             geometry.box(20.49, 10.49, 20.51, 10.51))}
    assert ID.seed_heliports_by_helipad(near, covered, [HELI]) == []
    assert set(covered) == {"Field"}
    tagged = {"XHEL": _osm("icao", "Tagged")}
    assert ID.seed_heliports_by_helipad(near, tagged, [HELI]) == []


def test_closed_heliport_seeded_only_when_a_custom_pack_provides_it():
    closed = _entry("XHEL", 10.5, 20.5, HELI.extent, category="heliport",
                    runway_m=0, name="[X] Closed pad")
    layer = _Layer(pad_nodes=[(20.5, 10.5)])
    assert ID.seed_heliports_by_helipad(
        layer, {}, [closed], custom_serves=lambda code: False) == []
    assert ID.seed_heliports_by_helipad(
        layer, {}, [closed], custom_serves=lambda code: True) == ["XHEL"]

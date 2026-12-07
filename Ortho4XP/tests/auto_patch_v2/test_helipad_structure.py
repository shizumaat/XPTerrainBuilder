"""#2400 twins: a helipad the pack carries on a structure mints no pad
(``airport/helipad_structure``).  Synthetic OBJ8 boxes in ``tmp_path``, read
through the production reader (``obj8.read_placed_objects``) on a sloping
DEM: a rooftop pad (a 12 m building), a raised deck on a slope (a plate 4 m
over the ground), and a ground pad (a 0.3 m slab inside the contact band).
Law values are read from the tables, never retyped."""
from __future__ import annotations

import dataclasses as _dc
import types

import pytest

from auto_patch_v2.airport import helipad_structure as HS
from auto_patch_v2.airport import obj8
from auto_patch_v2.law import Law
from auto_patch_v2.model.helipad import HELIPAD_PREFIX, helipad_ring


class _SlopeDem:
    def z(self, x: float, y: float) -> float:
        return 100.0 + 0.08 * x                 # an 8 % hillside


def _lidded_box(path, half, top, bottom=0.0):
    """Four walls from ``bottom`` to ``top`` round a ``2*half`` square, a lid
    at ``top`` and a floor at ``bottom``: solid and welded."""
    corners = [(-half, -half), (half, -half), (half, half), (-half, half)]
    vt = [v for x, z in corners for v in ((x, top, z), (x, bottom, z))]
    tris = []
    for i in range(4):
        a, b = 2 * i, 2 * ((i + 1) % 4)
        tris += [(a, a + 1, b), (a + 1, b + 1, b)]
    tris += [(1, 3, 5), (1, 5, 7), (0, 2, 4), (0, 4, 6)]
    idx = [i for t in tris for i in t]
    lines = ["A", "800", "OBJ", "", "TEXTURE none",
             f"POINT_COUNTS {len(vt)} 0 0 {len(idx)}"]
    lines += [f"VT {x:.3f} {y:.3f} {z:.3f} 0 1 0 0 0" for x, y, z in vt]
    lines += ["IDX " + " ".join(str(i) for i in idx[k:k + 10]) if len(idx[k:k + 10]) < 10
              else "IDX10 " + " ".join(str(i) for i in idx[k:k + 10])
              for k in range(0, len(idx), 10)]
    lines += [f"TRIS 0 {len(idx)}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return str(path)


@pytest.fixture(scope="module")
def law():
    return Law.for_airport("ZZZZ")


def _carrier(tmp_path, law, name, top):
    bl = law.tables.structures.basin
    obj = _lidded_box(tmp_path / f"{name}.obj", 15.0, top)
    dem = _SlopeDem()
    cache = obj8.ResourceCache(bl.min_solid_thickness_m)
    rows = [(name, f"objects/{name}.obj", (0.0, 0.0), 0.0, None, "OBJECT")]
    placed, _rep = obj8.read_placed_objects(
        rows, None, {f"objects/{name}.obj": obj}, dem.z, bl.admission_depth_m,
        bl.min_solid_thickness_m, bl.contact_band_m, cache,
        floor_plate_normal_y_min=bl.floor_plate_normal_y_min)
    pad = helipad_ring((0.0, 0.0), 30.0, 12.0, 12.0)
    return HS._on_structure_of(pad, placed, cache, dem.z, bl.contact_band_m)


def test_rooftop_pad_is_on_a_structure(tmp_path, law):
    assert _carrier(tmp_path, law, "building", 12.0) == "building"


def test_raised_deck_on_a_slope_is_on_a_structure(tmp_path, law):
    assert _carrier(tmp_path, law, "deck", 4.0) == "deck"


def test_ground_pad_slab_is_on_the_ground(tmp_path, law):
    assert _carrier(tmp_path, law, "slab", 0.3) == ""


def test_split_takes_out_only_the_carried_pads(law):
    pad = types.SimpleNamespace(id=HELIPAD_PREFIX + "H1",
                                outer=helipad_ring((0.0, 0.0), 0.0, 10.0, 10.0))
    far = types.SimpleNamespace(id=HELIPAD_PREFIX + "H2",
                                outer=helipad_ring((500.0, 0.0), 0.0, 10.0, 10.0))
    apron = types.SimpleNamespace(id="apron0", outer=pad.outer)
    roof = types.SimpleNamespace(id="dsf:fac3", source="dsf:fac:building",
                                 outer=((-20.0, -20.0), (20.0, -20.0), (20.0, 20.0),
                                        (-20.0, 20.0)))

    @_dc.dataclass(frozen=True)
    class _Apt:
        pavements: tuple
        buildings: tuple
        dem: object

    apt = _Apt((pad, far, apron), (roof,), _SlopeDem())
    got, taken = HS.split(apt, (), None, law)
    assert taken == [(pad.id, "dsf:fac3")]
    assert [p.id for p in got.pavements] == [far.id, "apron0"]
    assert "1 pad(s) on a structure" in HS.log_line("ZZZZ", taken)
    assert HS.split(_Apt((far,), (roof,), _SlopeDem()), (), None, law)[1] == []

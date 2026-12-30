"""#1718 B (spec ``docs/specs/1718-kbna-xb-r2-spec.md``): a pack hard deck no
mapped way carries, over a mapped road beneath — KBNA's crossing bridge — is
a KEPT candidate by its CROSSING at the pack stage
(``planar/free_bridge._overpass_witness``): the pack-stage half of the
road-overpass witness (``planar/overpass_deck.road_crossings``) and the stub
witnesses on its own axis (``bridge_witness.axis_witness``).  Its zero is the
overpass seat predicted on the DEM (``airport/bridge_stack._overpass_one``),
its axis ends graded to it; the overpass read still seats the deck
(``pipeline/rebake_inputs._kept_published`` never publishes it) and the
planar stage keeps its stack only where that read seats it.  Synthetic,
headless."""
from __future__ import annotations


import numpy as np
from auto_patch_v2.airport import obj8 as O
from auto_patch_v2.law import Law

LAW = Law.for_airport("")
BR = LAW.tables.structures.bridge
THICK = LAW.tables.structures.basin.min_solid_thickness_m


def _box(x, z, w, d, h, y0=0.0):
    x1, z1, y1 = x + w, z + d, y0 + h
    v = [(x, y0, z), (x1, y0, z), (x1, y0, z1), (x, y0, z1),
         (x, y1, z), (x1, y1, z), (x1, y1, z1), (x, y1, z1)]
    faces = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7),
             (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5),
             (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    return [(v[a], v[b], v[c]) for a, b, c in faces]


def _write(path, top, roof=False):
    """A 16 x 50 m hard deck 0.3 m thick at ``top`` on two abutment blocks
    (``planar/overpass_deck`` twins' crossing), their feet 10 m under the
    zero (further under the deck than W4b reads); ``roof``: a canopy 2 m
    over the deck (the axis witness fails)."""
    comps = [_box(-8.0, -25.0, 16.0, 50.0, 0.3, y0=top - 0.3),
             _box(-8.0, -25.0, 16.0, 13.0, top + 10.0, y0=-10.0),
             _box(-8.0, 12.0, 16.0, 13.0, top + 10.0, y0=-10.0)]
    if roof:
        comps.append(_box(-8.0, -25.0, 16.0, 50.0, 0.3, y0=top + 2.0))
    verts = [p for comp in comps for tri in comp for p in tri]
    out = ["A", "800", "OBJ", "", f"POINT_COUNTS {len(verts)} 0 0 {len(verts)}"]
    out += [f"VT {v[0]:.4f} {v[1]:.4f} {v[2]:.4f} 0 1 0 0 0" for v in verts]
    out += [f"IDX {i}" for i in range(len(verts))]
    n0 = 3 * len(comps[0])
    out += ["ATTR_hard_deck concrete", f"TRIS 0 {n0}", "ATTR_no_hard",
            f"TRIS {n0} {len(verts) - n0}"]
    path.write_text("\n".join(out) + "\n", encoding="utf-8", newline="")
    return str(path)


def test_w4b_never_places_a_placement_its_reach_keeps_off_the_box(tmp_path):
    """``bridge_frame.Under``: a placement with no plan bounds is skipped by
    its geometry's plan reach (exact) — the faces returned are the same, the
    far placement is never placed (KBNA: 6,076 placements, 9 s)."""
    from auto_patch_v2.airport import bridge_frame as BF
    g = O.ResourceCache(THICK).geometry(_write(tmp_path / "u.obj", 7.5))
    placed = [("near", g, (0.0, 0.0), 0.0), ("far", g, (5000.0, 0.0), 0.0)]
    under = BF.Under(placed, lambda u: (0.0, True), float(BR.deck_plate_normal_y_min))
    got = under.for_unit("near", {"near"})((-10.0, -10.0, 10.0, 10.0))
    assert len(got) and 1 not in under._faces and 0 in under._faces
    every = BF.Under(placed, lambda u: (0.0, True), float(BR.deck_plate_normal_y_min))
    every._misses = lambda k, b: False
    assert np.array_equal(got, every.for_unit("near", {"near"})((-10.0, -10.0, 10.0, 10.0)))

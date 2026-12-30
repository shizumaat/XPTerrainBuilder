"""Issue #516 twin: A RAMP END THAT SINKS INTO THE GROUND leaves the pad.

A unit's pad is the union of its members' footprints; a sloped road deck
whose low end, at the unit's level, stands under the natural ground used
to take its whole footprint into the flat pad, cutting the ground away
under it (SPJC −12.0318118, −77.1134626: the ramp end 3.9 m under the
DEM).  ``airport/sunken_ramp`` returns that ground as a shade; a flat roof
in the same cut is a building and keeps its pad.
"""
from __future__ import annotations



from auto_patch_v2.airport.rebake_plan import _mpd

LAT0, LON0 = 10.0, 20.0
ML, MO = _mpd(LAT0)


def ll(e, n):
    return (LAT0 + n / ML, LON0 + e / MO)


def _obj(path, quads, skirt=True):
    """An OBJ8 of flat-shaded quads ``[(x0, x1, z0, z1, y0, y1)]`` whose
    ``y`` runs from ``y0`` at ``z0`` to ``y1`` at ``z1``."""
    vt, idx = [], []
    for x0, x1, z0, z1, y0, y1 in quads:
        b = len(vt)
        vt += [(x0, y0, z0), (x1, y0, z0), (x1, y1, z1), (x0, y1, z1)]
        idx += [b, b + 1, b + 2, b, b + 2, b + 3]
    if skirt:   # the walls the pack runs under the zero ("sink into the ground")
        x0, x1, z0, z1 = quads[0][:4]
        b = len(vt)
        vt += [(x0, -3.0, z0), (x1, -3.0, z0), (x1, 0.0, z0), (x0, 0.0, z0)]
        idx += [b, b + 1, b + 2, b, b + 2, b + 3]
    lines = ["I", "800", "OBJ", f"POINT_COUNTS {len(vt)} 0 0 {len(idx)}"]
    lines += [f"VT {x} {y} {z} 0 1 0 0 0" for x, y, z in vt]
    lines += [f"IDX {i}" for i in idx]
    lines += [f"TRIS 0 {len(idx)}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return str(path)


def test_the_top_surface_tool_reads_the_engines_raster(tmp_path):
    """``tools/obj8_top_surface.py`` (its INDEX row): the deck's top over
    the fixture ramp — its low end at its zero, climbing north."""
    import importlib.util
    import math as _m
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "obj8_top_surface",
        Path(__file__).resolve().parents[2] / "tools" / "obj8_top_surface.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    obj = _obj(tmp_path / "ramp.obj", [(0, 8, 0, -100, 0.0, 5.6)], skirt=False)
    ys, xs, T = mod.top_grid(obj, LAT0, LON0, 0.0, *ll(4.0, 50.0), 60.0, 4.0)
    col = int(_m.floor((0.0 - xs[0]) / 4.0))
    south = T[int((-46.0 - ys[0]) // 4.0), col]
    north = T[int((46.0 - ys[0]) // 4.0), col]
    assert 0.0 <= south < 0.5 and 5.0 < north <= 5.6
    assert _m.isnan(T[0, 0])
    assert "the site is the centre" in mod.render(ys, xs, T)[0]

"""Issue #382: the ground a cached pack reading stood on is part of it.

D3 the witness answers as the DEM does and records the scalar and the
batched question alike; a NaN (outside the raster) must be a NaN again.
D5 the content digest the object-plan sidecar is held to moves.  D6 the reading
asks the DEM through ``.z`` / ``.z_many`` and nothing else.
"""
from __future__ import annotations

import ast
import dataclasses as dc
import importlib
from pathlib import Path

import numpy as np
from auto_patch_v2.airport import dem_witness as DW
from auto_patch_v2.airport import partition_code as PCODE


class _Flat:
    """A DEM that answers ``level`` everywhere."""

    def __init__(self, level: float) -> None:
        self.level = level

    def z(self, x: float, y: float) -> float:
        return self.level


class _Step(_Flat):
    """``level`` west of ``x = edge``, ``level + step`` east of it."""

    def __init__(self, level, edge, step):
        super().__init__(level)
        self.edge, self.step = edge, step

    def z(self, x, y):
        return self.level + (self.step if x > self.edge else 0.0)


class _Raster:
    """A DEM with both question forms and a hole (NaN) west of x = 0."""

    def __init__(self, tilt: float) -> None:
        self.tilt = tilt
        self.extra = "the DEM's own attribute"

    def z_many(self, xs, ys):
        xs = np.asarray(xs, dtype=float)
        return np.where(xs < 0.0, np.nan, 50.0 + self.tilt * xs + 0.25 * np.asarray(ys))

    def z(self, x, y):
        return float(self.z_many(np.array([x]), np.array([y]))[0])


def test_d3_the_witness_answers_as_the_dem_and_records_every_question():
    dem = _Raster(0.1)
    w = DW.DemWitness(dem)
    assert w.z(3.0, 4.0) == dem.z(3.0, 4.0) and np.isnan(w.z(-1.0, 0.0))
    assert np.array_equal(w.z_many([1.0, 2.0], [0.0, 8.0]), dem.z_many([1.0, 2.0], [0.0, 8.0]))
    assert w.extra == dem.extra
    rec = w.record()
    assert rec["xy"].tolist() == [[3.0, 4.0], [-1.0, 0.0], [1.0, 0.0], [2.0, 8.0]]
    assert rec["z"].shape == (4,) and np.isnan(rec["z"][1])
    assert DW.holds(dem, rec) and DW.holds(_Raster(0.1), rec)
    assert not DW.holds(_Raster(0.1000001), rec)             # one bit of ground
    assert not DW.holds(None, rec) and not DW.holds(dem, {"xy": rec["xy"]})
    filled = _Raster(0.1)
    filled.z_many = lambda xs, ys: 50.0 + 0.1 * np.asarray(xs) + 0.25 * np.asarray(ys)
    assert not DW.holds(filled, rec)                         # the hole was filled
    # a reading that asked nothing, or recorded none, holds on any ground
    assert DW.holds(None, None) and DW.holds(None, DW.DemWitness(dem).record())
    # a DEM with the scalar form only is asked the way the reading asked
    assert DW.holds(_Step(51.0, 1e9, 0.0), {"xy": np.array([[1.0, 2.0]]), "z": np.array([51.0])})


def test_d5_the_sidecar_digest_follows_the_ground(tmp_path, monkeypatch):
    from auto_patch_v2.airport import extension_cache as EC
    from test_v2partextend import _ext_world
    w = _ext_world(tmp_path, monkeypatch)
    # the SAME pack re-read on ground 7 m higher: one base placement's anchor_z
    r0 = w.part.geom.members.recipes[0]
    lifted = type(r0.obj)(**{**vars(r0.obj), "anchor_z": r0.obj.anchor_z + 7.0})
    reread = dc.replace(w.part, geom=dc.replace(
        w.part.geom, members=w.PP.MemberGeometries([dc.replace(r0, obj=lifted)])))
    assert EC.base_digest(reread) != EC.base_digest(w.part)  # rebake_screen's partition_digest


def test_d6_the_reading_asks_the_dem_through_z_alone():
    """The witness records ``z`` / ``z_many``; a module of the cached
    reading that asked the DEM anything else would read ground the cache
    file cannot vouch for."""
    asked: dict[str, set[str]] = {}
    for mod in PCODE.CODE_MODULES:
        path = importlib.import_module(mod).__file__
        for node in ast.walk(ast.parse(Path(path).read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute)
                    and node.value.attr == "dem"):
                asked.setdefault(node.attr, set()).add(mod)
    assert set(asked) <= {"z", "z_many"}, asked

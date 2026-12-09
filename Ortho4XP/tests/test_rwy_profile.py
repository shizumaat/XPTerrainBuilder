"""``tools/rwy_profile.py``: a STALE pack dump no longer kills the runway
read (#2233 — the read needs the runways and the DEM, never the pack's
objects), and ``--capture`` reads the build's own runways."""
from __future__ import annotations

import dataclasses as _dc
import os
import pickle
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "tools"))

import rwy_profile  # noqa: E402
from auto_patch_v2.airport.load import PackDumpStale  # noqa: E402


@_dc.dataclass(frozen=True)
class _Inputs:
    """The one field the fallback touches."""

    mod_cache_root: str = "/cache"


def test_a_stale_pack_dump_rereads_without_the_pack_cache(monkeypatch, capsys):
    seen = []

    def fake(icao, inputs, law):
        seen.append(inputs.mod_cache_root)
        if inputs.mod_cache_root:
            raise PackDumpStale("pack", f"{icao}: the scenery pack file cannot be read")
        return "AIRPORT", None
    monkeypatch.setattr(rwy_profile, "load_with_report", fake)
    monkeypatch.setattr(rwy_profile, "default_inputs", _Inputs)
    assert rwy_profile._airport("ZZZZ", None, None) == "AIRPORT"
    assert seen == ["/cache", ""]
    assert "WITHOUT the pack cache" in capsys.readouterr().out


def test_the_capture_is_read_instead_of_the_loader(monkeypatch, tmp_path):
    def refuse(*_a):
        raise AssertionError("the loader was read")
    monkeypatch.setattr(rwy_profile, "load_with_report", refuse)
    p = tmp_path / "C.pkl"
    p.write_bytes(pickle.dumps({"airport": "CAPTURED", "pm": None}))
    assert rwy_profile._airport("ZZZZ", None, p) == "CAPTURED"
